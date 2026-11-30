"""
special_order_routing.py — Fase 1 Special Order (OD) terstruktur:
intake tipe permintaan + spesifikasi + referensi pelanggan, lalu ROUTING otomatis saat disetujui:
  printing → Permintaan Desain (Desainer) [+ sample proofing dibuat MD setelah desain ACC]
  labdip / handfeel → Permintaan Sample R&D dengan spesifikasi diwarisi.
Rantai dokumen (OD ↔ Permintaan Desain ↔ Sample ↔ SKU ↔ PR/PO ↔ SO) dibaca lewat `chain_of`.
"""
from __future__ import annotations
import logging

from typing import Any, Dict, List, Optional

from db import db
from core_utils import new_id, now_iso
from services import storage_service as storage
from services import design_request_service as dreq
from services import rnd_sample_service as smp
from services import rnd_spec_service as spec_svc
logger = logging.getLogger(__name__)


REQUEST_TYPES = ("printing", "labdip", "handfeel", "proofing")
PHASES = [
    ("draft", "Draf"), ("pending_approval", "Menunggu persetujuan"), ("approved", "Disetujui"),
    ("design", "Desain berjalan"), ("sampling", "Sampling berjalan"), ("sample_ready", "Sample siap"),
    ("customer_review", "Menunggu ACC pelanggan"), ("pricing", "Harga final"), ("confirmed", "Terkonfirmasi"),
    ("in_production", "Produksi"), ("ready", "Siap"), ("shipped", "Dikirim"), ("done", "Selesai"),
]


def _label(od: Dict[str, Any]) -> str:
    return f"Pesanan khusus {od.get('number')} · {od.get('customer_name', '')}"


async def add_reference(od: Dict[str, Any], actor: str, filename: str, content_type: str,
                        data: bytes, caption: str = "") -> Dict[str, Any]:
    ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    path = storage.build_path("special_orders", storage.ext_of(filename))
    await storage.put_object(path, data, ct)
    meta = {"id": new_id("odref"), "filename": filename, "content_type": ct, "size": len(data),
            "path": path, "caption": caption, "uploaded_by": actor, "uploaded_at": now_iso()}
    await db.special_orders.update_one({"id": od["id"]}, {"$push": {"references": meta}, "$set": {"updated_at": now_iso()}})
    # referensi menyusul → ikut ke permintaan desain yang sudah lahir
    if od.get("design_request_id"):
        try:
            await dreq.add_reference(od["design_request_id"], {"name": actor}, filename, ct, data, caption or _label(od))
        except Exception as exc:  # noqa: BLE001 — referensi OD tetap tersimpan walau salin gagal
            logger.warning("[add_reference] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return meta


async def reference_bytes(od: Dict[str, Any], file_id: str):
    meta = next((r for r in od.get("references") or [] if r.get("id") == file_id), None)
    if not meta:
        raise ValueError("Referensi tidak ditemukan.")
    data = await storage.get_object(meta["path"])
    if isinstance(data, tuple):
        data = data[0]
    return data, meta.get("content_type", "application/octet-stream"), meta.get("filename", file_id)


def _spec_from_od(od: Dict[str, Any], types: List[str]) -> Dict[str, Any]:
    sp = od.get("spec") or {}
    item = od.get("custom_item") or {}
    body = {
        "title": od.get("title") or item.get("description") or od.get("number"),
        "base_unit": item.get("unit") or "meter", "customer_id": od.get("customer_id", ""),
        "template_id": sp.get("template_id") or "", "sku_hint": sp.get("sku_hint") or "",
        "sample_type_hint": types[0] if types else "labdip",
        "target": {"fabric_type": sp.get("fabric_type") or "woven", "gramasi": sp.get("gramasi"), "lebar": sp.get("lebar")},
        "color_target": {"color_id": sp["color_id"]} if sp.get("color_id") else {},
        "target_price": item.get("target_price") or 0,
        "notes": " · ".join(x for x in [sp.get("color_new_note"), sp.get("notes"), f"Sumber: {_label(od)}"] if x),
        "exclusive_customer_id": od.get("customer_id", ""),
    }
    return body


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


def _spec_from_item(od: Dict[str, Any], item: Dict[str, Any], types: List[str]) -> Dict[str, Any]:
    body = _spec_from_od(od, types)
    body["title"] = f"{item.get('description') or body['title']} — {od.get('number')} item {item.get('line_no')}"
    body["base_unit"] = item.get("unit") or body["base_unit"]
    body["target_price"] = item.get("target_price") or 0
    if item.get("source_template_id"):
        body["template_id"] = item["source_template_id"]
    if item.get("color_id"):
        body["color_target"] = {"color_id": item["color_id"]}
    body["notes"] = " · ".join(x for x in [item.get("source_label"), item.get("notes"), f"Sumber: {_label(od)} item {item.get('line_no')}"] if x)
    return body


async def _stamp_sample(sample: Dict[str, Any], od: Dict[str, Any], item: Dict[str, Any]) -> None:
    from services import special_order_items as soi
    await db.md_samples.update_one({"id": sample["id"]}, {"$set": {
        "special_order_id": od["id"], "special_order_number": od.get("number", ""),
        "special_order_item_id": item["id"], "customer_name": od.get("customer_name", ""),
        "exclusive_customer_id": od.get("customer_id", "")}})
    await soi.set_item_links(od["id"], item["id"], sample_id=sample["id"])


async def _route_item(od: Dict[str, Any], item: Dict[str, Any], actor: Dict[str, Any], entity_id: str,
                      links: Dict[str, Any]) -> None:
    """L03 LN-030 — dokumen turunan per item; setiap dokumen membawa `special_order_item_id`."""
    from services import special_order_items as soi
    types = item.get("request_types") or []
    tag = f"item {item.get('line_no')}"
    if "printing" in types and item.get("source_type") != "approved_artwork" and not item.get("design_request_id"):
        cat, dcat = await _categories(od)
        brief = f"{_label(od)} · {tag}: {item.get('description', '')}\n{od.get('reference_notes') or ''}\n{item.get('notes') or ''}".strip()
        if item.get("source_type") == "redesign":
            brief = f"REDESIGN dari {item.get('source_design_code') or ''} ({(od.get('redesign_of') or {}).get('number', '')}). {brief}"
        try:
            req = await dreq.create({"source": "customer", "customer_id": od.get("customer_id", ""),
                                     "category_code": cat, "design_category_code": dcat, "brief": brief,
                                     "due_date": await _design_due(od, entity_id), "submit_now": True,
                                     "color_targets": [{"color_id": item["color_id"]}] if item.get("color_id") else []},
                                    actor, entity_id)
            await db.design_requests.update_one({"id": req["id"]}, {"$set": {
                "special_order_id": od["id"], "special_order_number": od.get("number", ""),
                "special_order_item_id": item["id"], "origin": od.get("origin") or "special_order",
                "parent_design_id": item.get("source_design_id", ""), "parent_design_code": item.get("source_design_code", ""),
                "exclusive_customer_id": od.get("customer_id", ""), "exclusive_customer_name": od.get("customer_name", "")}})
            await soi.set_item_links(od["id"], item["id"], design_request_id=req["id"])
            links.setdefault("design_request_ids", []).append(req["id"])
            links.setdefault("design_request_id", req["id"])
            links.setdefault("design_request_number", req.get("number", ""))
        except Exception as exc:  # noqa: BLE001
            links.setdefault("routing_errors", []).append(f"Permintaan desain {tag}: {exc}")
    if "printing" in types and item.get("source_type") == "approved_artwork" and not item.get("proofing_sample_id"):
        try:
            await soi.assert_artwork_usable(item["source_design_id"], entity_id)
            spec_doc = await spec_svc.create_spec(_spec_from_item(od, item, ["proofing"]), entity_id=entity_id, actor=actor.get("name", ""))
            sample = await smp.create_sample({
                "spec_id": spec_doc["id"], "sample_types": ["proofing"], "design_id": item["source_design_id"],
                "title": f"Proofing {item.get('source_design_code') or ''} — {od.get('customer_name', '')} ({tag})",
                "brief": f"Artwork ACC {item.get('source_design_code')} dipakai tanpa master produk. {_label(od)}.",
                "customer_id": od.get("customer_id", ""), "target_date": od.get("expected_delivery", ""),
                "qty_requested": 3, "unit": item.get("unit") or "meter"}, entity_id=entity_id, actor=actor.get("name", ""))
            await _stamp_sample(sample, od, item)
            await db.special_orders.update_one({"id": od["id"], "items.id": item["id"]},
                                               {"$set": {"items.$.proofing_sample_id": sample["id"]}})
            links.setdefault("sample_ids", []).append(sample["id"])
            links.setdefault("sample_numbers", []).append(sample.get("number", ""))
        except Exception as exc:  # noqa: BLE001
            links.setdefault("routing_errors", []).append(f"Proofing {tag}: {exc}")
    rnd_types = [t for t in types if t in ("labdip", "handfeel")]
    if rnd_types and not item.get("rnd_sample_id"):
        try:
            spec_doc = await spec_svc.create_spec(_spec_from_item(od, item, rnd_types), entity_id=entity_id, actor=actor.get("name", ""))
            sample = await smp.create_sample({
                "spec_id": spec_doc["id"], "sample_types": rnd_types,
                "title": f"{item.get('description') or 'Sample'} — {od.get('customer_name', '')} ({tag})",
                "brief": f"{_label(od)} · {tag}. {item.get('source_label') or ''} {item.get('notes') or ''}".strip(),
                "color_target": {"color_id": item["color_id"]} if item.get("color_id") else {},
                "customer_id": od.get("customer_id", ""), "special_order_id": od["id"], "special_order_number": od.get("number", ""),
                "target_date": od.get("expected_delivery", ""), "qty_requested": 3, "unit": item.get("unit") or "meter",
            }, entity_id=entity_id, actor=actor.get("name", ""))
            await _stamp_sample(sample, od, item)
            await db.special_orders.update_one({"id": od["id"], "items.id": item["id"]},
                                               {"$set": {"items.$.rnd_sample_id": sample["id"], "items.$.spec_id": spec_doc["id"]}})
            links.setdefault("sample_ids", []).append(sample["id"])
            links.setdefault("sample_numbers", []).append(sample.get("number", ""))
            links.setdefault("spec_id", spec_doc["id"])
        except Exception as exc:  # noqa: BLE001
            links.setdefault("routing_errors", []).append(f"Permintaan sample {tag}: {exc}")


async def _design_due(od: Dict[str, Any], entity_id: str) -> str:
    """Tenggat bawaan permintaan desain OD = hari ini (WIB) + SLA satu ronde R&D (`rnd.round_sla_days`), tidak
    melewati tenggat kirim OD. 23 Okt — dulu SAMA dengan tenggat kirim ke pelanggan, padahal sesudah desain masih
    ada proofing, ACC pelanggan, pengadaan & penerimaan."""
    from datetime import date, timedelta
    from services import rnd_gate
    from services.logistics_service import today_wib
    deadline = str(od.get("expected_delivery") or "")[:10]
    from config_registry import default_of   # G2-D (05-A5-3) — cadangan kode = bawaan registry (`02` §2.2)
    try:
        sla = int((await rnd_gate.policy(entity_id)).get("round_sla_days") or default_of("rnd.round_sla_days"))
    except (TypeError, ValueError):
        sla = int(default_of("rnd.round_sla_days"))
    due = (date.fromisoformat(today_wib()) + timedelta(days=max(1, sla))).isoformat()
    return min(due, deadline) if deadline else due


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
        sp = od.get("spec") or {}
        from services import design_studio_service as _studio
        cat = (od.get("pattern_category_code") or "").strip().upper()
        dcat = (od.get("design_category_code") or "").strip().upper()
        if not cat:
            rows = await _studio.list_categories("pattern")
            cat = (rows[0] or {}).get("code", "") if rows else ""
        if not dcat:
            rows = await _studio.list_categories("design")
            dcat = (rows[0] or {}).get("code", "") if rows else ""
        payload = {"source": "customer", "customer_id": od.get("customer_id", ""),
                   "category_code": cat, "design_category_code": dcat,
                   "brief": f"{_label(od)}\n{od.get('reference_notes') or ''}\n{(od.get('custom_item') or {}).get('description', '')}".strip(),
                   "due_date": await _design_due(od, entity_id), "submit_now": True,
                   "color_targets": [{"color_id": sp["color_id"]}] if sp.get("color_id") else [],
                   "special_order_id": od["id"], "special_order_number": od.get("number", "")}
        try:
            req = await dreq.create(payload, actor, entity_id)
            await db.design_requests.update_one({"id": req["id"]}, {"$set": {
                "special_order_id": od["id"], "special_order_number": od.get("number", ""),
                "exclusive_customer_id": od.get("customer_id", ""), "exclusive_customer_name": od.get("customer_name", "")}})
            links["design_request_id"] = req["id"]
            links["design_request_number"] = req.get("number", "")
            for r in od.get("references") or []:
                try:
                    data = await storage.get_object(r["path"])
                    if isinstance(data, tuple):
                        data = data[0]
                    await dreq.add_reference(req["id"], actor, r["filename"], r["content_type"], data, r.get("caption") or _label(od))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("[route_on_approve] efek samping gagal diabaikan: %s", exc)  # KN-C10
        except Exception as exc:  # noqa: BLE001
            links["routing_errors"] = (links.get("routing_errors") or []) + [f"Permintaan desain: {exc}"]
    rnd_types = [t for t in types if t in ("labdip", "handfeel")]
    if rnd_types and not od.get("sample_ids"):
        try:
            spec_doc = await spec_svc.create_spec(_spec_from_od(od, rnd_types), entity_id=entity_id, actor=actor.get("name", ""))
            item = od.get("custom_item") or {}
            sample = await smp.create_sample({
                "spec_id": spec_doc["id"], "sample_types": rnd_types,
                "title": f"{od.get('title') or item.get('description') or 'Sample'} — {od.get('customer_name', '')}",
                "brief": f"{_label(od)}. {od.get('reference_notes') or ''} {item.get('notes') or ''}".strip(),
                "color_target": {"color_id": (od.get("spec") or {}).get("color_id")} if (od.get("spec") or {}).get("color_id") else {},
                "customer_id": od.get("customer_id", ""), "special_order_id": od["id"], "special_order_number": od.get("number", ""),
                "target_date": od.get("expected_delivery", ""), "qty_requested": 3, "unit": item.get("unit") or "meter",
            }, entity_id=entity_id, actor=actor.get("name", ""))
            await db.md_samples.update_one({"id": sample["id"]}, {"$set": {
                "special_order_id": od["id"], "special_order_number": od.get("number", ""),
                "customer_name": od.get("customer_name", ""), "exclusive_customer_id": od.get("customer_id", "")}})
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
        req = await db.design_requests.find_one({"id": od["design_request_id"]}, {"_id": 0, "id": 1, "number": 1, "status": 1, "design_id": 1, "assigned_to_name": 1, "created_at": 1})   # M14 — tanggal tahap desain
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
