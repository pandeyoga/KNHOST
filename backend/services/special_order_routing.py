"""
special_order_routing.py — Fase 1 Special Order (OD) terstruktur:
intake tipe permintaan + spesifikasi + referensi pelanggan, lalu ROUTING otomatis saat disetujui:
  printing → Permintaan Desain (Desainer) [+ sample proofing dibuat MD setelah desain ACC]
  labdip / handfeel → Permintaan Sample R&D dengan spesifikasi diwarisi.
Isi yang dibawa ke penerima (catatan, spesifikasi, warna, jumlah, tenggat, foto) disusun SATU pintu: `special_order_brief`.
Rantai dokumen (OD ↔ Permintaan Desain ↔ Sample ↔ SKU ↔ PR/PO ↔ SO) dibaca lewat `chain_of`.
"""
from __future__ import annotations
import logging

from typing import Any, Dict, List, Optional

from db import db
from services import pintu_status
from core_utils import new_id, now_iso
from services import storage_service as storage
from services import design_request_service as dreq
from services import rnd_sample_service as smp
from services import rnd_spec_service as spec_svc
from services import special_order_brief as brief_svc
logger = logging.getLogger(__name__)


REQUEST_TYPES = ("printing", "labdip", "handfeel", "proofing")
PHASES = [
    ("draft", "Draf"), ("pending_approval", "Menunggu persetujuan"), ("approved", "Disetujui"),
    ("design", "Desain berjalan"), ("sampling", "Sampling berjalan"), ("sample_ready", "Sample siap"),
    ("customer_review", "Menunggu ACC pelanggan"), ("pricing", "Harga final"), ("confirmed", "Terkonfirmasi"),
    ("in_production", "Produksi"), ("ready", "Siap"), ("shipped", "Dikirim"), ("done", "Selesai"),
]


_label = brief_svc.label_pesanan


async def add_reference(od: Dict[str, Any], actor: str, filename: str, content_type: str,
                        data: bytes, caption: str = "", item_id: str = "") -> Dict[str, Any]:
    """Foto/berkas referensi pesanan; `item_id` = milik satu item saja (kosong = berlaku untuk semua item)."""
    if item_id and all(i.get("id") != item_id for i in od.get("items") or []):
        raise ValueError("Item untuk foto ini tidak ada di pesanan.")
    ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    path = storage.build_path("special_orders", storage.ext_of(filename))
    await storage.put_object(path, data, ct)
    meta = {"id": new_id("odref"), "filename": filename, "content_type": ct, "size": len(data), "path": path,
            "caption": caption, "item_id": item_id, "uploaded_by": actor, "uploaded_at": now_iso()}
    await db.special_orders.update_one({"id": od["id"]}, {"$push": {"references": meta}, "$set": {"updated_at": now_iso()}})
    # referensi menyusul → ikut ke SEMUA dokumen turunan yang sudah lahir (G1-A; dulu hanya permintaan desain pertama)
    try:
        await brief_svc.sebarkan_foto(od["id"], {"name": actor})
    except Exception as exc:  # noqa: BLE001 — referensi OD tetap tersimpan walau penerusannya gagal
        logger.warning("[add_reference] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return meta


def foto_ubah_motif(od: Dict[str, Any], item_id: str, item_baru: str) -> List[Dict[str, Any]]:
    """G6-A — foto pesanan asal untuk pesanan ubah motif: foto pesanan + foto barang yang diubah. Berkasnya sama (rujukan),
    id fotonya baru karena milik pesanan lain."""
    return [{**f, "id": new_id("odref"), "item_id": item_baru if f.get("item_id") else ""}
            for f in od.get("references") or [] if not f.get("item_id") or f["item_id"] == item_id]


async def reference_bytes(od: Dict[str, Any], file_id: str):
    meta = next((r for r in od.get("references") or [] if r.get("id") == file_id), None)
    if not meta:
        raise ValueError("Referensi tidak ditemukan.")
    data = await storage.get_object(meta["path"])
    if isinstance(data, tuple):
        data = data[0]
    return data, meta.get("content_type", "application/octet-stream"), meta.get("filename", file_id)


async def spec_dari_pesanan(od: Dict[str, Any], types: List[str], item: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Badan spesifikasi R&D dari pesanan (per item, atau seluruh pesanan lama). Isi catatan & warna dari `susun_brief`."""
    butir = item if item is not None else (od.get("custom_item") or {})
    sp = brief_svc.spek_butir(od, butir)
    isi = await brief_svc.susun_brief(od, item)
    judul = od.get("title") or butir.get("description") or od.get("number")
    if item is not None:
        judul = f"{item.get('description') or judul} — {od.get('number')} item {item.get('line_no')}"
    return {
        "title": judul, "base_unit": butir.get("unit") or "meter", "customer_id": od.get("customer_id", ""),
        "template_id": butir.get("source_template_id") or sp.get("template_id") or "", "sku_hint": sp.get("sku_hint") or "",
        "sample_type_hint": types[0] if types else "labdip",
        "target": {"fabric_type": sp.get("fabric_type") or "woven", "gramasi": sp.get("gramasi"), "lebar": sp.get("lebar")},
        "color_target": isi["colors"][0] if isi["colors"] else {},
        "target_price": butir.get("target_price") or 0,
        "notes": brief_svc.teks_brief(isi, "Sumber:"),
        "exclusive_customer_id": od.get("customer_id", ""),
    }


async def _categories(od: Dict[str, Any]) -> tuple:
    from services import design_studio_service as _studio
    cat = (od.get("pattern_category_code") or "").strip().upper()
    dcat = (od.get("design_category_code") or "").strip().upper()
    if not cat:
        rows = await _studio.list_categories("pattern")
        cat = (rows[0] or {}).get("code", "") if rows else ""
    if not dcat:
        rows = await _studio.list_categories("design")
        dcat = (rows[0] or {}).get("code", "") if rows else ""
    return cat, dcat


async def buat_sample(od: Dict[str, Any], item: Optional[Dict[str, Any]], isi_sample: Dict[str, Any], *, entity_id: str,
                      actor: str, awalan: str = "", cap: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Satu pintu sample R&D dari pesanan khusus: brief, warna, potret isi, foto, dan cap pesanannya selalu lengkap.
    Targetnya = lama tahap sample (dulu tenggat kirim ke pelanggan, sehingga tidak pernah tampak terlambat)."""
    from services.special_order_perkiraan import tenggat_tahap
    isi = await brief_svc.susun_brief(od, item)
    butir = item if item is not None else (od.get("custom_item") or {})
    sample = await smp.create_sample({
        "brief": brief_svc.teks_brief(isi, awalan), "color_target": isi["colors"][0] if isi["colors"] else {},
        "customer_id": od.get("customer_id", ""), "special_order_id": od["id"], "special_order_number": od.get("number", ""),
        "target_date": await tenggat_tahap(od, "sample" if "proofing" in (isi_sample.get("sample_types") or []) else "labdip", entity_id),
        "qty_requested": 3, "unit": butir.get("unit") or "meter",
        **isi_sample}, entity_id=entity_id, actor=actor)
    await pintu_status.tulis("md_samples", {"id": sample["id"]}, {"$set": {
        "special_order_id": od["id"], "special_order_number": od.get("number", ""),
        "special_order_item_id": (item or {}).get("id", ""), "customer_name": od.get("customer_name", ""),
        "exclusive_customer_id": od.get("customer_id", ""), "order_briefs": [isi], **(cap or {})}})
    if item is not None:
        from services import special_order_items as soi
        await soi.set_item_links(od["id"], item["id"], sample_id=sample["id"])
    return sample


async def _buat_permintaan_desain(od: Dict[str, Any], item: Optional[Dict[str, Any]], actor: Dict[str, Any],
                                  entity_id: str) -> Dict[str, Any]:
    """Permintaan desain dari pesanan khusus (per item atau seluruh pesanan lama) dengan isi & foto yang utuh."""
    cat, dcat = await _categories(od)
    isi = await brief_svc.susun_brief(od, item)
    awalan = ""
    if (item or {}).get("source_type") == "redesign":
        awalan = f"REDESIGN dari {item.get('source_design_code') or ''} ({(od.get('redesign_of') or {}).get('number', '')})."
    req = await dreq.create({"source": "customer", "customer_id": od.get("customer_id", ""),
                             "category_code": cat, "design_category_code": dcat, "brief": brief_svc.teks_brief(isi, awalan),
                             "due_date": await _design_due(od, entity_id), "submit_now": True,
                             "color_targets": isi["colors"]}, actor, entity_id)
    await db.design_requests.update_one({"id": req["id"]}, {"$set": {
        "special_order_id": od["id"], "special_order_number": od.get("number", ""),
        "exclusive_customer_id": od.get("customer_id", ""), "exclusive_customer_name": od.get("customer_name", ""),
        **({"special_order_item_id": item["id"], "origin": od.get("origin") or "special_order",
            "parent_design_id": item.get("source_design_id", ""), "parent_design_code": item.get("source_design_code", "")}
           if item is not None else {})}})
    await dreq.tempel_referensi(req["id"], isi["references"], actor)
    return req


async def _route_item(od: Dict[str, Any], item: Dict[str, Any], actor: Dict[str, Any], entity_id: str,
                      links: Dict[str, Any]) -> None:
    """L03 LN-030 — dokumen turunan per item; setiap dokumen membawa `special_order_item_id`."""
    from services import special_order_items as soi
    types = item.get("request_types") or []
    tag = f"item {item.get('line_no')}"
    if "printing" in types and item.get("source_type") != "approved_artwork" and not item.get("design_request_id"):
        try:
            req = await _buat_permintaan_desain(od, item, actor, entity_id)
            await soi.set_item_links(od["id"], item["id"], design_request_id=req["id"])
            links.setdefault("design_request_ids", []).append(req["id"])
            links.setdefault("design_request_id", req["id"])
            links.setdefault("design_request_number", req.get("number", ""))
        except Exception as exc:  # noqa: BLE001
            links.setdefault("routing_errors", []).append(f"Permintaan desain {tag}: {exc}")
    if "printing" in types and item.get("source_type") == "approved_artwork" and not item.get("proofing_sample_id"):
        try:
            await soi.assert_artwork_usable(item["source_design_id"], entity_id)
            spec_doc = await spec_svc.create_spec(await spec_dari_pesanan(od, ["proofing"], item), entity_id=entity_id, actor=actor.get("name", ""))
            sample = await buat_sample(od, item, {
                "spec_id": spec_doc["id"], "sample_types": ["proofing"], "design_id": item["source_design_id"],
                "title": f"Proofing {item.get('source_design_code') or ''} — {od.get('customer_name', '')} ({tag})"},
                entity_id=entity_id, actor=actor.get("name", ""),
                awalan=f"Artwork ACC {item.get('source_design_code')} dipakai tanpa master produk.")
            await db.special_orders.update_one({"id": od["id"], "items.id": item["id"]},
                                               {"$set": {"items.$.proofing_sample_id": sample["id"]}})
            links.setdefault("sample_ids", []).append(sample["id"])
            links.setdefault("sample_numbers", []).append(sample.get("number", ""))
        except Exception as exc:  # noqa: BLE001
            links.setdefault("routing_errors", []).append(f"Proofing {tag}: {exc}")
    rnd_types = [t for t in types if t in ("labdip", "handfeel")]
    if rnd_types and not item.get("rnd_sample_id"):
        try:
            spec_doc = await spec_svc.create_spec(await spec_dari_pesanan(od, rnd_types, item), entity_id=entity_id, actor=actor.get("name", ""))
            sample = await buat_sample(od, item, {
                "spec_id": spec_doc["id"], "sample_types": rnd_types,
                "title": f"{item.get('description') or 'Sample'} — {od.get('customer_name', '')} ({tag})"},
                entity_id=entity_id, actor=actor.get("name", ""))
            await db.special_orders.update_one({"id": od["id"], "items.id": item["id"]},
                                               {"$set": {"items.$.rnd_sample_id": sample["id"], "items.$.spec_id": spec_doc["id"]}})
            links.setdefault("sample_ids", []).append(sample["id"])
            links.setdefault("sample_numbers", []).append(sample.get("number", ""))
            links.setdefault("spec_id", spec_doc["id"])
        except Exception as exc:  # noqa: BLE001
            links.setdefault("routing_errors", []).append(f"Permintaan sample {tag}: {exc}")


async def _design_due(od: Dict[str, Any], entity_id: str) -> str:
    """Tenggat bawaan permintaan desain OD = hari ini (WIB) + lama bawaan tahap desain (G6-A; Pengaturan), tidak
    melewati tenggat kirim OD. 23 Okt — dulu SAMA dengan tenggat kirim ke pelanggan, padahal sesudah desain masih
    ada proofing, ACC pelanggan, pengadaan & penerimaan."""
    from services.special_order_perkiraan import tenggat_tahap
    return await tenggat_tahap(od, "desain", entity_id)


async def _requester(od: Dict[str, Any], fallback: Dict[str, Any]) -> Dict[str, Any]:
    """Peminta dokumen turunan = pembuat OD (Sales), bukan penyetuju.

    Cek UI UAT v3 (S13) — DSR & sample R&D dulu tercatat "diminta oleh" Manajer yang menyetujui OD, sehingga
    aturan pemisahan tugas melarang Manajer itu memutus ACC sample-nya sendiri (hanya tersisa Admin).
    """
    key = (od.get("created_by_id") or "").strip()
    email = (od.get("created_by") or "").strip()
    q = {"id": key} if key else ({"email": email} if "@" in email else None)
    u = await db.users.find_one(q, {"_id": 0, "id": 1, "name": 1, "email": 1, "role": 1}) if q else None
    return u or fallback


async def route_on_approve(od: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """Dipanggil sekali saat OD disetujui penuh. Idempoten (tidak menggandakan dokumen turunan)."""
    links = await _rutekan(od, actor, entity_id)
    if od.get("routing_errors") and not links.get("routing_errors"):   # rute ulang berhasil → galat lama tidak lagi tampil
        await db.special_orders.update_one({"id": od["id"]}, {"$set": {"routing_errors": []}})
    # G1-A — foto yang diunggah selagi rute berjalan, atau yang belum sampai di dokumen lama (rute ulang), disusulkan.
    try:
        await brief_svc.sebarkan_foto(od["id"], actor)
    except Exception as exc:  # noqa: BLE001 — dokumen turunan sudah lahir; foto bisa disusulkan lagi
        logger.warning("[route_on_approve] efek samping gagal diabaikan: %s", exc)  # KN-C10
    from services.special_order_perkiraan import segarkan
    await segarkan(od["id"])   # G6-A — rencana tiap tahap dibuat sekali di sini
    return links


async def _rutekan(od: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    actor = await _requester(od, actor)
    # UAT 24 Okt (P1.6, P1-K3) — artwork KN yang dipakai OD menjadi customer label pemesan sejak OD disetujui.
    from services import design_ownership_service as _own
    for it in od.get("items") or []:
        if it.get("source_design_id") and it.get("status") != "cancelled":
            await _own.on_special_order_design(it["source_design_id"], od["id"], actor)
    if od.get("items"):
        links: Dict[str, Any] = {}
        for item in od["items"]:
            if item.get("status") == "cancelled":   # FE-01 lanjutan — item batal tidak dirutekan ke desain/R&D
                continue
            await _route_item(od, item, actor, entity_id, links)
        if links:
            links["routed_at"] = now_iso()
            push = {k: {"$each": links.pop(k)} for k in ("sample_ids", "sample_numbers", "design_request_ids") if k in links}
            await db.special_orders.update_one({"id": od["id"]}, {"$set": links, **({"$push": push} if push else {})})
        return links
    types = [t for t in (od.get("request_types") or []) if t in REQUEST_TYPES]
    links: Dict[str, Any] = {}
    if "printing" in types and not od.get("design_request_id"):
        try:
            req = await _buat_permintaan_desain(od, None, actor, entity_id)
            links["design_request_id"] = req["id"]
            links["design_request_number"] = req.get("number", "")
        except Exception as exc:  # noqa: BLE001
            links["routing_errors"] = (links.get("routing_errors") or []) + [f"Permintaan desain: {exc}"]
    rnd_types = [t for t in types if t in ("labdip", "handfeel")]
    if rnd_types and not od.get("sample_ids"):
        try:
            spec_doc = await spec_svc.create_spec(await spec_dari_pesanan(od, rnd_types), entity_id=entity_id, actor=actor.get("name", ""))
            sample = await buat_sample(od, None, {
                "spec_id": spec_doc["id"], "sample_types": rnd_types,
                "title": f"{od.get('title') or (od.get('custom_item') or {}).get('description') or 'Sample'} — {od.get('customer_name', '')}"},
                entity_id=entity_id, actor=actor.get("name", ""))
            links["sample_ids"] = [sample["id"]]
            links["sample_numbers"] = [sample.get("number", "")]
            links["spec_id"] = spec_doc["id"]
        except Exception as exc:  # noqa: BLE001
            links["routing_errors"] = (links.get("routing_errors") or []) + [f"Permintaan sample: {exc}"]
    if links:
        links["routed_at"] = now_iso()
        await db.special_orders.update_one({"id": od["id"]}, {"$set": links})
    return links


async def chain_of(od: Dict[str, Any]) -> Dict[str, Any]:
    """Rantai dokumen untuk rincian OD + fase turunan."""
    out: Dict[str, Any] = {"design_request": None, "design": None, "samples": [], "products": [], "pr": None, "po": [], "so": None}
    if od.get("design_request_id"):
        req = await db.design_requests.find_one({"id": od["design_request_id"]}, {"_id": 0, "id": 1, "number": 1, "status": 1, "design_id": 1, "assigned_name": 1, "created_at": 1})   # M14 — tanggal tahap desain
        if req:
            # 23 Okt — label status SAMA dengan modul Desainer ("Menunggu penugasan", bukan "Diajukan").
            from services.design_request_service import STATUS_LABEL as _DR_LABEL
            req["status_label"] = _DR_LABEL.get(req.get("status"), req.get("status"))
        out["design_request"] = req
        if req and req.get("design_id"):
            out["design"] = await db.design_gallery.find_one({"id": req["design_id"]}, {"_id": 0, "id": 1, "code": 1, "title": 1, "status": 1, "version": 1})
    if od.get("sample_ids"):
        out["samples"] = await db.md_samples.find({"id": {"$in": od["sample_ids"]}},
                                                  {"_id": 0, "id": 1, "number": 1, "title": 1, "status": 1, "sample_types": 1,
                                                   "decision.supplier_name": 1, "decision.product_sku": 1, "decision.product_id": 1, "decision.price": 1,
                                                   "revision_of_sample_id": 1, "design_code": 1, "created_at": 1,
                                                   "finished_at": 1, "delivered_to": 1, "delivered_at": 1}).to_list(20)
        out["samples"].sort(key=lambda s: s.get("created_at") or "")
        revised = {d.get("sample_id") for d in od.get("customer_decisions") or [] if d.get("decision") == "revisi"}
        for s in out["samples"]:
            s["customer_revised"] = s.get("id") in revised
        pids = [((s.get("decision") or {}).get("product_id")) for s in out["samples"] if (s.get("decision") or {}).get("product_id")]
        if pids:
            out["products"] = await db.products.find({"id": {"$in": pids}}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "lifecycle": 1, "color_ref": 1, "supplier_colors": 1, "rnd_supplier": 1, "exclusive_customer_name": 1, "price": 1}).to_list(20)
    if od.get("pr_id"):
        out["pr"] = await db.purchase_requisitions.find_one({"id": od["pr_id"]}, {"_id": 0, "id": 1, "number": 1, "status": 1})
    if od.get("so_id") or od.get("sales_order_id"):
        out["so"] = await db.sales_orders.find_one({"id": od.get("so_id") or od.get("sales_order_id")}, {"_id": 0, "id": 1, "order_number": 1, "number": 1, "status": 1})
    if od.get("linked_pr_id") and not out["pr"]:
        out["pr"] = await db.purchase_requisitions.find_one({"id": od["linked_pr_id"]}, {"_id": 0, "id": 1, "number": 1, "status": 1})
    if od.get("linked_sales_order_id") and not out["so"]:
        out["so"] = await db.sales_orders.find_one({"id": od["linked_sales_order_id"]}, {"_id": 0, "id": 1, "order_number": 1, "number": 1, "status": 1})
    if od.get("linked_po_id"):
        out["po"] = await db.purchase_orders.find(
            {"id": od["linked_po_id"]}, {"_id": 0, "id": 1, "po_number": 1, "status": 1, "supplier_name": 1, "expected_delivery_date": 1, "grand_total": 1}).to_list(1)
    # 23 Okt — OD multi-item: PR/PO lahir PER ITEM (fulfillment.<item>.docs); dulu rantai hanya menyebut PR/PO item
    # pertama (linked_pr_id/linked_po_id) sehingga PO item kedua tak terlihat di rincian OD.
    ful = od.get("fulfillment") or {}
    po_ids = [d.get("id") for st in ful.values() if isinstance(st, dict)
              for d in st.get("docs") or [] if d.get("type") == "po" and d.get("id")]
    pr_ids = [st.get("pr_id") for st in ful.values() if isinstance(st, dict) and st.get("pr_id")]
    if po_ids:
        out["po"] = await db.purchase_orders.find(
            {"id": {"$in": po_ids}}, {"_id": 0, "id": 1, "po_number": 1, "status": 1, "supplier_name": 1,
                                       "expected_delivery_date": 1, "grand_total": 1}).to_list(20)
    if pr_ids:
        out["prs"] = await db.purchase_requisitions.find({"id": {"$in": pr_ids}}, {"_id": 0, "id": 1, "number": 1, "status": 1}).to_list(20)
        out["pr"] = out["pr"] or (out["prs"][0] if out["prs"] else None)
    if od.get("linked_product_id") and not out["products"]:
        p = await db.products.find_one({"id": od["linked_product_id"]}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "lifecycle": 1, "color_ref": 1, "supplier_colors": 1, "rnd_supplier": 1, "exclusive_customer_name": 1})
        out["products"] = [p] if p else []
    from services import special_order_phase2 as p2
    out["review"] = await p2.review_ready(od)
    out["pricing"] = await p2.pricing_preview(od)
    out["phase"] = _phase(od, out)
    # Tahap yang IKUT berjalan bersamaan dengan fase utama (mis. sample labdip selagi desain printing dikerjakan).
    out["phase_parallel"] = (["sampling"] if out["phase"] == "design"
                             and any(s.get("status") not in ("cancelled", "decided") for s in out["samples"]) else [])
    if od.get("linked_sales_order_id"):
        out["outbound_tasks"] = await db.wms_tasks.find({"order_id": od["linked_sales_order_id"], "flow_type": "outbound"},
                                                        {"_id": 0, "id": 1, "status": 1, "quantity": 1, "shipped_qty": 1, "warehouse_name": 1,
                                                         "product_name": 1, "product_sku": 1, "sku": 1, "unit": 1}).to_list(20)
        out["shipments"] = await db.shipments.find({"order_id": od["linked_sales_order_id"]}, {"_id": 0, "id": 1, "shipment_no": 1, "status": 1, "logistics_status": 1, "created_at": 1}).to_list(20)
    if od.get("items"):
        from services import special_order_items as soi
        out["items"] = await soi.item_chain(od)
    types = od.get("request_types") or []
    out["phases"] = [p for p in PHASES if p[0] != "design" or "printing" in types]
    return out


def _phase(od: Dict[str, Any], chain: Dict[str, Any]) -> str:
    st = od.get("status", "draft")
    if st in ("draft", "pending_approval", "cancelled"):
        return st
    if st in ("in_production", "ready", "shipped", "done"):
        return st
    if (od.get("pricing") or {}).get("locked"):
        return "confirmed"
    if od.get("customer_decision") == "acc":
        return "pricing"
    samples = chain.get("samples") or []
    live = [s for s in samples if s.get("status") != "cancelled"]
    # 23 Okt — OD printing+labdip: desain & sample labdip berjalan PARALEL. Dulu sample labdip yang hidup langsung
    # menjadikan fase "Sampling" sehingga lini masa mencentang "Desain berjalan" SELESAI padahal desain belum
    # dikerjakan. Fase kini = tahap paling awal yang belum selesai (desain belum ACC → "design").
    dr = chain.get("design_request")
    if dr and dr.get("status") not in ("approved", "done", "closed", "cancelled"):
        return "design"
    if live and all(s.get("status") == "decided" for s in live):
        return "customer_review" if any(s.get("delivered_at") for s in live) else "sample_ready"
    if live:
        return "sampling"
    if chain.get("design") and chain["design"].get("status") in ("approved", "final_submitted", "active"):
        return "customer_review"
    return "approved" if st in ("approved", "confirmed") else st
