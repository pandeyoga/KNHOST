"""L03 LN-033 — rute pemenuhan per item Pesanan Khusus: supplier (PR→PO) atau makloon (PR→MKO).

Satu layanan routing dipakai create-pr manual, auto-procure saat kunci harga, dan retry.
Status disimpan di `special_orders.fulfillment.<item_key>`; field lama `linked_pr_id`/`linked_po_id`
tetap diisi untuk kompatibilitas pembacaan. Tidak ada ledger reservasi lokal: bahan memakai
`material_reservation_service`; dokumen memakai PR/PO/MKO existing.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

import penjaga_isian
from db import db
from core_utils import new_id, now_iso, rupiah
from services import uom_rules_service as uomr
from services.od_biaya_service import JALUR_PEMENANG, biaya_barang, harga_beli, jenis_pemenang, lewat_makloon, samakan_dengan_jalur

logger = logging.getLogger(__name__)

LEGACY_KEY = "main"
ROUTES = ("purchase", "makloon")
ROUTE_LABEL = {"purchase": "Supplier (PR → PO)", "makloon": "Makloon (PR → MKO)"}
MODE_TO_ROUTE = {"supplier": "purchase", "makloon": "makloon"}
LOCK_TTL_S = 120
PO_DEAD = ("cancelled", "rejected")
MKO_DEAD = ("cancelled",)


class FulfillmentError(ValueError):
    pass


class FulfillmentConflict(FulfillmentError):
    pass


def _label(od: Dict[str, Any]) -> str:
    return f"Pesanan Khusus {od.get('number') or od.get('id')}"


# ─── Kebutuhan per item ──────────────────────────────────────────────────────
async def _item_decision(od: Dict[str, Any], item_id: str) -> Dict[str, Any]:
    q: Dict[str, Any] = {"special_order_id": od["id"], "status": "decided"}
    if item_id:
        q["special_order_item_id"] = item_id
    rows = await db.md_samples.find(q, {"_id": 0, "number": 1, "decision": 1, "created_at": 1}).to_list(50)
    rows = [r for r in rows if (r.get("decision") or {}).get("product_id")]
    rows.sort(key=lambda r: r.get("created_at") or "")
    return ({**rows[-1]["decision"], "sample_number": rows[-1].get("number", "")}) if rows else {}


async def _default_route(product: Dict[str, Any]) -> Dict[str, Any]:
    tpl = await db.product_templates.find_one({"id": product.get("template_id") or "__none__"},
                                              {"_id": 0, "id": 1, "name": 1, "restock_source": 1}) or {}
    mode = (tpl.get("restock_source") or {}).get("mode") or ""
    return {"source_mode": mode or "unmapped", "default_route": MODE_TO_ROUTE.get(mode, ""),
            "template_id": tpl.get("id", ""), "article": tpl.get("name", "")}


async def needs(od: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Kebutuhan pemenuhan: satu per item (OD multi-item) atau satu `main` (OD lama)."""
    pricing = od.get("pricing") or {}
    harga_kunci = (pricing.get("cost_at_lock") or pricing).get("cost_price")   # harga pemenang, bukan biaya jalur pengganti
    all_items = list(od.get("items") or [])
    # FE-01 lanjutan — item yang dibatalkan tidak lagi dipenuhi/dihargai.
    items = [it for it in all_items if it.get("status") != "cancelled"]
    raw: List[Dict[str, Any]] = []
    if all_items:
        for it in items:
            dec = await _item_decision(od, it["id"])
            if not dec and len(all_items) == 1:
                dec = {k: pricing.get(k) for k in ("product_id", "product_sku", "supplier_id", "supplier_name", "contract_number", "sample_number")}
                dec["price"] = harga_kunci
            raw.append({"key": it["id"], "item_id": it["id"], "line_no": it.get("line_no"), "description": it.get("description", ""),
                        "quantity": float(it.get("quantity") or 0), "unit": it.get("unit") or "meter", "decision": dec or {}})
    else:
        ci = od.get("custom_item") or {}
        dec = {k: pricing.get(k) for k in ("product_id", "product_sku", "supplier_id", "supplier_name", "contract_number", "sample_number")}
        dec["price"] = harga_kunci
        if not dec.get("product_id"):
            dec["product_id"] = od.get("linked_product_id") or ""
        raw.append({"key": LEGACY_KEY, "item_id": "", "line_no": 1, "description": od.get("title") or ci.get("description", ""),
                    "quantity": float(pricing.get("quantity") or ci.get("quantity") or 0),
                    "unit": pricing.get("unit") or ci.get("unit") or "meter", "decision": dec})
    state_all = od.get("fulfillment") or {}
    out, mesin = [], None
    for n in raw:
        dec = n.pop("decision")
        pid = dec.get("product_id") or ""
        prod = await db.products.find_one({"id": pid}, {"_id": 0}) if pid else None
        # G1-H (X1-03) — jumlah dalam satuan dasar barang: pembanding estimasi hasil makloon dan stok.
        dasar = (prod or {}).get("base_unit") or n["unit"]
        jml_dasar: Optional[float] = n["quantity"]
        if prod and dasar != n["unit"]:
            mesin = mesin or await uomr.load_engine(od.get("entity_id") or "")
            try:
                jml_dasar = await uomr.jumlah_dasar(n, prod, engine=mesin)
            except uomr.UomRuleError:
                jml_dasar = None   # aturan satuan belum ada: tidak ditebak 1:1
        dflt = await _default_route(prod) if prod else {"source_mode": "unmapped", "default_route": "", "template_id": "", "article": ""}
        # G1-H — bawaan barang ini = jalur pemenang sample-nya bila berbeda dari bawaan artikel: satu artikel bisa punya
        # warna yang dimenangkan pemasok dan warna yang dimenangkan pencelup. Artikel "keduanya"/belum diatur tetap dipilih.
        jenis = await jenis_pemenang(dec)
        menang = JALUR_PEMENANG.get(jenis, "")
        ikut_pemenang = bool(menang and dflt["default_route"] and menang != dflt["default_route"])
        dflt = {**dflt, "route_from": "pemenang" if ikut_pemenang else "artikel",
                **({"default_route": menang} if ikut_pemenang else {})}
        st = dict(state_all.get(n["key"]) or {})
        if not st and n["key"] == LEGACY_KEY and od.get("linked_po_id"):
            st = {"route": "purchase", "legacy": True, "pr_id": od.get("linked_pr_id", ""), "pr_number": od.get("linked_pr_number", ""),
                  "docs": [{"type": "po", "id": od["linked_po_id"], "number": od.get("linked_po_number", "")}]}
        route = st.get("route") or ""
        out.append({**n, "quantity_base": jml_dasar, "base_unit": dasar, "product_id": pid, "product_sku": (prod or {}).get("sku") or dec.get("product_sku", ""),
                    "product_name": (prod or {}).get("name", ""), "product_lifecycle": (prod or {}).get("lifecycle", ""),
                    "spec_id": (prod or {}).get("spec_id", ""), "sku_khusus": (prod or {}).get("special_order_id", ""),
                    "supplier_id": dec.get("supplier_id", ""), "supplier_name": dec.get("supplier_name", ""),
                    "cost_price": float(dec.get("price") or 0), "contract_number": dec.get("contract_number", ""),
                    "contract_id": dec.get("contract_id", ""), "partner_kind": jenis,
                    "moq_note": await _kurang_dari_moq(dec, prod, n) if jenis != "makloon" and (route or dflt["default_route"]) == "purchase" else "",
                    "sample_number": dec.get("sample_number", ""), **dflt,
                    "route": route, "effective_route": route or dflt["default_route"], "state": st})
    return out


async def _kurang_dari_moq(dec: Dict[str, Any], prod: Optional[Dict[str, Any]], n: Dict[str, Any]) -> str:
    """PP-07 — kebutuhan di bawah pesanan paling sedikit di kontrak pemenang: disebut sebelum dibeli, bukan sesudah pemasok menolak PO-nya."""
    from services.harga_beli import _jumlah_di
    k = await db.supplier_contracts.find_one({"id": dec.get("contract_id") or ""}, {"_id": 0, "moq": 1, "tariff_basis": 1}) or {}
    paling = float(k.get("moq") or 0)
    if paling <= 0 or not prod:
        return ""
    per = k.get("tariff_basis") or prod.get("base_unit") or ""
    if await _jumlah_di(prod, float(n.get("quantity") or 0), n.get("unit") or "", per) >= paling - 0.001:
        return ""
    return (f"Kebutuhannya {float(n.get('quantity') or 0):g} {n.get('unit') or ''}, sedangkan {dec.get('supplier_name') or 'pemasok ini'} melayani paling sedikit "
            f"{paling:g} {per}. Pastikan dulu ke pemasoknya sebelum dibeli.")


def _need(rows: List[Dict[str, Any]], key: str) -> Dict[str, Any]:
    n = next((r for r in rows if r["key"] == key), None)
    if not n:
        raise FulfillmentError("Item pemenuhan tidak ditemukan pada Pesanan Khusus ini.")
    return n


# ─── Status dokumen ──────────────────────────────────────────────────────────
async def _doc_status(d: Dict[str, Any]) -> Dict[str, Any]:
    if d.get("type") == "po":
        po = await db.purchase_orders.find_one({"id": d["id"]}, {"_id": 0, "po_number": 1, "status": 1, "items": 1, "supplier_name": 1, "over_need": 1}) or {}
        lebih = [x for x in po.get("over_need") or [] if x.get("product_id") == d.get("product_id")]
        d = {**d, **({"over_need": lebih} if lebih else {})}   # G7-T3 — alasan membeli lebih yang ditulis di PO-nya
        baris = [i for i in po.get("items") or [] if i.get("product_id") == d.get("product_id")]
        recv = sum(float(i.get("received_qty") or 0) for i in baris)
        # G6-A — PO yang dikurangi atau ditutup kurang: yang dihitung hanya jumlah yang masih berlaku (data lama ikut benar).
        if d.get("quantity") is not None and all((i.get("unit") or "") == (d.get("unit") or "") for i in baris):
            from services.pr_sourcing_service import jumlah_berlaku
            d = {**d, "berlaku": round(sum(jumlah_berlaku(po, i) for i in baris), 3)}
            d["quantity"] = min(float(d["quantity"] or 0), d["berlaku"])
        return {**d, "status": po.get("status", "missing"), "partner_name": po.get("supplier_name", ""),
                "received_qty": round(recv, 3), "active": bool(po) and po.get("status") not in PO_DEAD,
                "issued": recv > 0}
    if d.get("type") == "mko":
        mk = await db.makloon_orders.find_one({"id": d["id"]}, {"_id": 0, "mko_number": 1, "status": 1, "steps": 1,
                                                                 "forecast": 1}) or {}
        steps = mk.get("steps") or []
        # Hasil makloon tercatat di LANGKAH, bukan di induknya; hasil pesanan = langkah terakhir yang sudah kembali.
        akhir = max(steps, key=lambda s: s.get("seq") or 0, default={})
        issued = any(s.get("status") in ("issued", "received", "returned") for s in steps)
        res = await db.material_reservations.find_one({"ref_id": d["id"], "status": {"$in": ["active", "consumed"]}},
                                                      {"_id": 0, "required_qty": 1, "qty": 1, "shortage_qty": 1}) or {}
        return {**d, "status": mk.get("status", "missing"), "active": bool(mk) and mk.get("status") not in MKO_DEAD,
                "issued": issued, "partner_name": next((s.get("makloon_name") for s in steps if s.get("makloon_name")), ""),
                "expected_output_qty": float((mk.get("forecast") or {}).get("expected_finished_qty") or 0),
                "received_qty": float(akhir.get("actual_output_qty") or 0),
                "material_required": float(res.get("required_qty") or 0), "material_reserved": float(res.get("qty") or 0),
                "material_shortage": float(res.get("shortage_qty") or 0)}
    return {**d, "active": False}


async def isi_dokumen(od: Dict[str, Any], rows: List[Dict[str, Any]]) -> None:
    """Isi `docs` dan `active_docs` tiap barang, termasuk bagian PO yang ditolak QC dan belum ada penggantinya (`ditolak`)."""
    for n in rows:
        n["docs"] = [await _doc_status(d) for d in n["state"].get("docs") or []]
        n["active_docs"] = [d for d in n["docs"] if d.get("active")]
    ids = [d["id"] for n in rows for d in n["active_docs"]]
    if not ids:
        return
    tolak: Dict[tuple, float] = {}
    async for t in db.wms_tasks.find({"flow_type": "inbound", "qc_reject_qty": {"$gt": 0}, "$or": [{"po_id": {"$in": ids}}, {"mko_id": {"$in": ids}}]},
                                     {"_id": 0, "po_id": 1, "mko_id": 1, "product_id": 1, "qc_reject_qty": 1}):
        kunci = (t.get("mko_id") if t.get("mko_id") in ids else t.get("po_id"), t.get("product_id"))
        tolak[kunci] = tolak.get(kunci, 0.0) + float(t["qc_reject_qty"])
    if not tolak:
        return
    retur: Dict[tuple, List[Dict[str, Any]]] = {}
    async for x in db.purchase_returns.find({"po_id": {"$in": ids}, "source": "qc_reject", "status": {"$nin": ["cancelled", "rejected"]}},
                                            {"_id": 0, "po_id": 1, "number": 1, "status": 1, "remedy": 1, "items": 1}):
        for it in (x.get("items") or [])[:1]:
            retur.setdefault((x["po_id"], it.get("product_id")), []).append({**x, "qty": float(it.get("qty_base") or it.get("quantity") or 0)})
    from services.config_service import get_effective_settings
    atur = (await get_effective_settings(od.get("entity_id"))).get("purchasing") or {}
    toleransi = float(atur.get("receive_tolerance_percent", 2.0) or 0) / 100   # sama dengan syarat "Siap" (`belum_cukup`)
    for n in rows:
        per = n["quantity"] / n["quantity_base"] if n.get("quantity_base") else 1.0
        for d in n["active_docs"]:
            jumlah = tolak.get((d["id"], n["product_id"]), 0.0)
            milik = retur.get((d["id"], n["product_id"]), [])
            ganti = [x for x in milik if (x.get("remedy") or {}).get("choice") == "replace"]
            # Potong tagihan yang sudah berlaku sudah mengurangi jumlah PO-nya (`returned_qty`).
            potong = sum(x["qty"] for x in milik if (x.get("remedy") or {}).get("choice") == "bill_cut" and x["remedy"].get("po_applied"))
            d["ditolak"] = round(max(jumlah - potong - sum(x["qty"] for x in ganti), 0.0) * per, 3) if d.get("type") == "po" else 0.0
            d["ditolak_mitra"] = round(jumlah * per, 3) if d.get("type") == "mko" else 0.0
            tunggu = [x for x in ganti if x.get("status") == "pending_approval" or d.get("received_qty", 0) < float(d.get("quantity") or 0) - 0.01]
            d["ganti_pemasok"] = {"jumlah": round(sum(x["qty"] for x in tunggu) * per, 3), "retur": [x.get("number", "") for x in tunggu]} if tunggu else {}
        if sum(float(d.get("ditolak") or 0) for d in n["active_docs"]) <= n["quantity"] * toleransi + 0.01:
            for d in n["active_docs"]:
                d["ditolak"] = 0.0


async def progress(od: Dict[str, Any], *, periksa_makloon: bool = True) -> Dict[str, Any]:
    """`periksa_makloon=False` (daftar kerja banyak pesanan): kelengkapan data makloon tidak dihitung ulang."""
    from services import rnd_revalidation_service as _rv
    from services import special_order_makloon as mkl
    from services import special_order_permintaan as minta
    from services.special_order_beli import BELUM_RILIS
    rows = await minta.nilai(od)
    di_mitra = await mkl.bahan_di_mitra(od)
    for n in rows:
        st = n["state"]
        n["history_docs"] = st.get("history_docs") or []
        n["route_history"] = st.get("history") or []
        if st.get("pr_id"):
            pr = next((p for p, _b in n["prs_dok"] if p["id"] == st["pr_id"]), None) or await db.purchase_requisitions.find_one(
                {"id": st["pr_id"]}, {"_id": 0, "number": 1, "status": 1})
            n["pr"] = {"id": st["pr_id"], "number": (pr or {}).get("number", st.get("pr_number", "")), "status": (pr or {}).get("status", "missing")}
        elif n["prs"]:
            n["pr"] = {k: n["prs"][0][k] for k in ("id", "number", "status")}
        n["blockers"] = await _blockers(od, n)
        n["can_create_pr"] = bool(n["belum_diminta"] and od.get("status") in ("confirmed", "in_production")
                                  and (not needs_release(n) or (n["effective_route"] == "purchase" and n["product_lifecycle"] in BELUM_RILIS))
                                  and not await _blockers(od, n, untuk_pr=True))
        n["butuh_alasan_jalur"], tetap = await minta.cek_jalur(od, n, n["effective_route"]) if n["belum_diminta"] else ("", "")
        if tetap and not n["active_docs"]:
            n["blockers"].append(tetap)
        n["revalidation"] = await _rv.latest_for(n["product_id"], (_pemasok_lain(n) or n)["supplier_id"])
        n["warnings"] = _warnings(n) + di_mitra.get(n["key"], [])
        n.update(await mkl.kurang(od, n) if periksa_makloon and not n["blockers"] else {"data_kurang": "", "tawarkan_rute": False})
        if n["can_create_pr"] and periksa_makloon:   # nilai PR-nya baru bisa dihitung sesudah datanya lengkap
            n["can_create_pr"] = not (n["data_kurang"] or await mkl.halangan_pr(od, n))
        # Yang kurang dinilai dari data sekarang; catatan lama gugur begitu datanya dilengkapi.
        n["error"] = n["data_kurang"] or ("" if periksa_makloon and st.get("status") == "needs_data" else _galat_berlaku(n))
        n["status"] = _need_status(n)
    for n in rows:
        n.pop("prs_dok")
    agg = "realized" if rows and all(r["status"] in ("realized", "waiting_material") for r in rows) else (
        "partial" if any(r["active_docs"] for r in rows) else "not_started")
    return {"special_order_id": od["id"], "number": od.get("number", ""), "aggregate": agg, "items": rows,
            "routes": [{"value": k, "label": v} for k, v in ROUTE_LABEL.items()]}


def _galat_berlaku(n: Dict[str, Any]) -> str:
    """Galat pengadaan yang masih perlu ditampilkan. Galat dari tombol sudah dibaca orang yang menekannya: jejaknya disimpan,
    tetapi tidak tampil lagi sesudah dimuat ulang. Galat pengadaan otomatis tampil sampai PR-nya berubah atau diulang."""
    st = n["state"]
    berubah = max([str(p.get("updated_at") or "") for p, _b in n["prs_dok"]], default="")
    return st.get("error", "") if st.get("error_auto") and berubah <= str(st.get("error_at") or "") else ""


def _pemasok_lain(n: Dict[str, Any]) -> Dict[str, Any]:
    """Catatan pemasok yang bukan pemenang di PO terakhir yang masih hidup (`special_order_beli.tautkan_po`)."""
    return next((d["supplier_deviation"] for d in reversed(n.get("active_docs") or []) if d.get("supplier_deviation")), {})


def _warnings(n: Dict[str, Any]) -> List[str]:
    """Forecast makloon < kebutuhan → sisa kebutuhan terlihat (tindak lanjut lewat amandemen/permintaan tambahan)."""
    from services.special_order_permintaan import kalimat_lebih
    from services.special_order_status import angka
    out = [x for x in [kalimat_lebih(n), n.get("moq_note") or ""] if x]
    if n.get("pengganti"):
        nomor = ", ".join(d["number"] for d in n["active_docs"] if d.get("ditolak"))
        out.append(f"{angka(n['pengganti'])} {n['unit']} ditolak QC ({nomor}) dan belum ada barang penggantinya. "
                   + ("Permintaan penggantinya sudah dibuat, tinggal dijadikan PO." if n.get("diminta") else "Beli penggantinya di sini."))
    out += [f"{angka(d['ganti_pemasok']['jumlah'])} {n['unit']} dari {d['number']} ditolak QC. Penggantinya dikirim pemasok "
            f"(retur {', '.join(d['ganti_pemasok']['retur'])}), jadi tidak perlu dibeli lagi." for d in n["active_docs"] if d.get("ganti_pemasok")]
    out += [f"{angka(d['ditolak_mitra'])} {n['unit']} hasil {d['number']} ditolak QC. Tindak lanjutnya lewat Klaim Makloon."
            for d in n["active_docs"] if d.get("ditolak_mitra")]
    lain = _pemasok_lain(n)
    out += [f"{d['number']} memakai pemasok yang bukan pemenang sample. Alasan: {d['supplier_deviation']['reason']}"
            for d in n["active_docs"] if d.get("supplier_deviation")]
    if (n.get("state") or {}).get("eta_warning") and n.get("active_docs"):
        out.append(n["state"]["eta_warning"])
    rv = n.get("revalidation") or {}
    if (rv.get("state") or "").startswith("fail"):
        out.append(f"Uji ulang terbaru {n['product_sku']} × {lain.get('supplier_name') or n['supplier_name']} ({rv.get('number')}): {rv.get('state_label')} — "
                   "bukan bukti lulus untuk pengadaan baru; pekerjaan existing tidak dihentikan otomatis.")
    # G1-H (X1-03) — estimasi hasil order makloon = satuan dasar; kebutuhan dibandingkan di satuan yang sama.
    butuh, sat = n.get("quantity_base"), n.get("base_unit") or n["unit"]
    for d in n["active_docs"]:
        exp = float(d.get("expected_output_qty") or 0)
        if d.get("type") == "mko" and butuh and 0 < exp < butuh - (0.001 if sat == n["unit"] else 0.01):
            asal = "" if sat == n["unit"] else f" ({n['quantity']:g} {n['unit']})"
            out.append(f"Estimasi hasil {d['number']} {exp:g} {sat} < kebutuhan {butuh:g} {sat}{asal} — sisa "
                       f"{round(butuh - exp, 3):g} {sat} belum tercakup; periksa resep/satuan bahan atau ajukan tambahan.")
    return out


def _sisa_beli(od: Dict[str, Any], n: Dict[str, Any]) -> float:
    """G6-A — kebutuhan jalur beli yang belum tercakup PO yang masih berlaku (PO-nya dikurangi, ditutup kurang, atau barangnya
    ditolak QC tanpa pengganti). Hanya untuk barang yang sudah punya PO; order makloon tetap dianggap memenuhi, kekurangannya
    diperingatkan `_warnings`."""
    docs = n["active_docs"]
    ditutup = any(ln.get("item_id") in ("", None, n["item_id"]) for ln in (od.get("closed_short") or {}).get("lines") or [])
    if not docs or ditutup or od.get("status") in ("cancelled", "shipped", "done") \
            or any(d.get("type") != "po" or d.get("quantity") is None for d in docs):
        return 0.0
    sisa = round(n["quantity"] - sum(float(d["quantity"] or 0) - float(d.get("ditolak") or 0) for d in docs), 3)
    return sisa if sisa > 0.01 else 0.0


def _need_status(n: Dict[str, Any]) -> str:
    if n["active_docs"]:
        if any(d.get("material_shortage", 0) > 0 for d in n["active_docs"]):
            return "waiting_material"
        return "replacement" if n.get("pengganti") else "partial" if n.get("sisa_beli") else "realized"
    if n["data_kurang"]:
        return "needs_data"
    if n["error"]:
        return "error"
    if n["blockers"]:
        return "blocked"
    return "ready"


async def _blockers(od: Dict[str, Any], n: Dict[str, Any], *, untuk_pr: bool = False) -> List[str]:
    """`untuk_pr`: penghalang membuat PR; pemasoknya memang baru dipilih sesudah PR ada."""
    out: List[str] = []
    if not (od.get("pricing") or {}).get("locked"):
        out.append("Harga final belum dikunci (ACC pelanggan + margin).")
    if not n["product_id"]:
        out.append("SKU hasil belum lahir — selesaikan uji & ACC spesifikasi pada keputusan sample item ini.")
    if not n["effective_route"]:
        out.append("Jalur pemenuhan belum dipilih" + (" — sumber restock artikel belum diatur di master."
                                                      if n["source_mode"] == "unmapped" else " — artikel bisa supplier atau makloon."))
    if not untuk_pr and n["effective_route"] == "purchase" and (not n["supplier_id"] or n.get("partner_kind") == "makloon"):
        pr = next((p for p in n["prs"] if p["jalur"] == "purchase"), None)
        out.append(("Pemenang sample item ini mitra makloon, belum ada pemasok barang jadinya. " if n["supplier_id"] else "Pemasok pemenang belum diketahui. ")
                   + (f"Pilih pemasoknya di PR {pr['number']}" if pr else "Tekan Buat PR di item ini, lalu pilih pemasoknya di Permintaan Pembelian")
                   + (", atau pilih jalur makloon." if n["supplier_id"] else "."))
    from services import od_pricing_service as odp
    nego = await odp.nego_block(od)   # UAT 24 Okt (P2.4) — nego harga SO tertaut diputus dulu, baru PO/MKO
    if nego:
        out.append(nego)
    return out


# ─── Izin ────────────────────────────────────────────────────────────────────
async def _can(user: Dict[str, Any], action: str) -> bool:
    from dependencies import has_permission
    return await has_permission(user, "od_fulfillment", action)


async def _require(user: Dict[str, Any], action: str, what: str) -> None:
    if not await _can(user, action):
        from dependencies import denied_message   # PR-T6 (Z6) — kalimat tanpa kode izin
        raise PermissionError(denied_message([("od_fulfillment", action)]))


def denied_for(action: str):
    """PR-T6 (Z6) — 403 baku (kalimat + header `X-Permission-Denied`) untuk aksi `od_fulfillment.<action>`."""
    from dependencies import denied
    return denied([("od_fulfillment", action)])


# ─── Pilih / ubah jalur ──────────────────────────────────────────────────────
def _alasan_bawaan(n: Dict[str, Any], route: str) -> str:
    """Jalur pemenang yang berbeda dari bawaan artikel: alasannya sudah ada (keputusan sample), tidak perlu diketik lagi.
    Nama mitranya tidak ditulis: teks ini dibaca juga oleh yang nama pemasoknya disamarkan."""
    if n.get("route_from") != "pemenang" or route != n["default_route"]:
        return ""
    return f"Mengikuti pemenang sample {n.get('sample_number') or ''}".strip()


async def set_route(od: Dict[str, Any], key: str, route: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import special_order_permintaan as minta
    await _require(actor, "choose_route", "memilih jalur pemenuhan")
    if route not in ROUTES:
        raise FulfillmentError("Jalur harus 'purchase' (supplier) atau 'makloon'.")
    if od.get("status") in ("cancelled", "done", "shipped"):
        raise FulfillmentError("Pesanan Khusus sudah selesai/batal — jalur tidak bisa diubah.")
    _need(await needs(od), key)
    async with minta.terkunci([(od["id"], key)], actor.get("name", "")):
        return await _set_route(await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}), key, route, (reason or "").strip(), actor)


async def _set_route(od: Dict[str, Any], key: str, route: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import special_order_permintaan as minta
    n = _need(await minta.nilai(od), key)
    deviation = bool(n["default_route"]) and route != n["default_route"]
    if deviation:
        await _require(actor, "override_default", "menyimpang dari sumber default master")
        if not reason:
            asal = ("Jalur pemenang sample item ini" if n["route_from"] == "pemenang"
                    else f"Default master artikel {n['article'] or n['product_sku']} adalah")
            raise FulfillmentError(f"{asal} {ROUTE_LABEL[n['default_route']]} — tulis alasan memilih {ROUTE_LABEL[route]}.")
    diketik = reason
    if n["source_mode"] in ("both", "unmapped") and not reason:
        reason = f"Dipilih {actor.get('name', '')} (sumber master: {n['source_mode']})"
    reason = reason or _alasan_bawaan(n, route)
    if not reason:   # rute utama artikelnya bisa berbeda dari sumber bawaannya: diminta di sini, bukan saat PR dibuat
        perlu, _ = await minta.cek_jalur(od, n, route)
        if perlu:
            raise FulfillmentError(perlu)
    st = dict(n["state"])
    if st.get("route") == route:
        if diketik and diketik != st.get("reason") or reason and not st.get("reason"):   # jalurnya tetap, alasannya dilengkapi
            await _simpan_alasan(od, n, route, reason, actor)
        return (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0, "fulfillment": 1}))["fulfillment"][key]
    docs = n["docs"]
    live = n["active_docs"]
    if live:
        nums = ", ".join(d.get("number") or d["id"] for d in live)
        extra = " Bahan sudah di-issue ke mitra — selesaikan retur/rekonsiliasi bahan dulu." if any(d.get("issued") for d in live) else ""
        raise FulfillmentConflict(f"Dokumen pengadaan {nums} masih aktif — batalkan/amandemen lewat modul PO/Order Makloon "
                                  f"sebelum mengganti jalur.{extra}")
    jalan = [p["number"] for p in n["prs"] if p["lain"] and p["jalur"] != route]
    if jalan:
        raise FulfillmentConflict(f"Permintaan {', '.join(jalan)} sudah menjadi dokumen pembelian yang masih berjalan. Batalkan dokumennya dulu "
                                  "sebelum mengganti jalur.")
    # Permintaan jalur lama dilepas SEBELUM jalurnya berganti: proses yang mati di antaranya tidak meninggalkan PR tanpa pemilik.
    # PR yang sudah memakai jalur baru tetap dipakai.
    arsip = await minta.lepaskan(od, n, actor.get("name", ""), f"Jalur {_label(od)} item {n['line_no']} diganti ke {ROUTE_LABEL[route]}", kecuali_jalur=route)
    tetap = next((p for p in n["prs"] if p["jalur"] == route), None)
    ver = int(st.get("version") or 0) + 1
    hist = {"at": now_iso(), "by": actor.get("name", ""), "before": st.get("route") or n["default_route"] or "",
            "after": route, "reason": reason, "deviation": deviation, "version": ver}
    upd = {f"fulfillment.{key}.route": route, f"fulfillment.{key}.default_route": n["default_route"],
           f"fulfillment.{key}.source_mode": n["source_mode"], f"fulfillment.{key}.reason": reason,
           f"fulfillment.{key}.deviation": deviation, f"fulfillment.{key}.version": ver,
           f"fulfillment.{key}.decided_by": actor.get("name", ""), f"fulfillment.{key}.decided_at": hist["at"],
           f"fulfillment.{key}.error": "", f"fulfillment.{key}.status": "planned", "updated_at": now_iso(),
           f"fulfillment.{key}.pr_id": (tetap or {}).get("id", ""), f"fulfillment.{key}.pr_number": (tetap or {}).get("number", "")}
    if docs:   # dokumen lama yang sudah batal tetap auditable
        upd[f"fulfillment.{key}.docs"] = []
    dilepas = ", ".join(x["number"] for x in arsip if x.get("number"))
    push: Dict[str, Any] = {f"fulfillment.{key}.history": hist,
                            "status_history": {"status": od.get("status"), "timestamp": hist["at"], "user": actor.get("email", ""),
                                               "note": f"Jalur pemenuhan {n['description'] or n['product_sku']}: {ROUTE_LABEL[route]}"
                                                       + (f" (menyimpang dari default; {reason})" if deviation else "")
                                                       + (f". Permintaan yang dibatalkan: {dilepas}" if dilepas else "")}}
    if docs or arsip:
        push[f"fulfillment.{key}.history_docs"] = {"$each": [*({**d, "archived_at": hist["at"]} for d in docs), *arsip]}
    with penjaga_isian.boleh(GALAT_SELESAI):
        res = await db.special_orders.update_one({"id": od["id"], f"fulfillment.{key}.version": st.get("version") if st.get("version") else {"$exists": False}},
                                                 {"$set": upd, "$push": push})
    if res.matched_count == 0:
        raise FulfillmentConflict("Jalur baru saja diubah pengguna lain — muat ulang.")
    if tetap:   # PR manual yang sudah menunggu di jalur ini kini membawa isi pesanannya
        from services.special_order_beli import tautkan_pr
        await tautkan_pr(await db.purchase_requisitions.find_one({"id": tetap["id"]}, {"_id": 0}))
    await samakan_dengan_jalur(od["id"], key, route, actor)
    return (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0, "fulfillment": 1}))["fulfillment"][key]


async def _simpan_alasan(od: Dict[str, Any], n: Dict[str, Any], route: str, alasan: str, actor: Dict[str, Any]) -> None:
    """Alasan jalur yang diketik di tempat tombolnya (jalurnya sendiri tidak berubah)."""
    st, stamp = n["state"], now_iso()
    isi = {"route": route, "reason": alasan, "decided_by": actor.get("name", ""), "decided_at": stamp, "error": "",
           "default_route": n["default_route"], "source_mode": n["source_mode"], "version": int(st.get("version") or 0) + 1,
           "deviation": bool(n["default_route"]) and route != n["default_route"], "status": st.get("status") or "planned"}
    await _save(od["id"], n["key"], isi)
    await db.special_orders.update_one({"id": od["id"]}, {"$push": {f"fulfillment.{n['key']}.history": {
        "at": stamp, "by": actor.get("name", ""), "before": st.get("route") or route, "after": route, "reason": alasan,
        "deviation": isi["deviation"], "version": isi["version"]}}})
    n["state"], n["route"], n["effective_route"] = {**st, **isi}, route, route


async def pastikan_alasan(od: Dict[str, Any], n: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> None:
    """Sebelum Buat PR/Realisasi: jalur yang butuh alasan ditolak dengan kalimatnya, alasan yang baru diketik disimpan."""
    from services import special_order_permintaan as minta
    alasan = (alasan or "").strip()
    if alasan and alasan != n["state"].get("reason"):
        await _simpan_alasan(od, n, n["effective_route"], alasan, actor)
    perlu, tetap = await minta.cek_jalur(od, n, n["effective_route"])
    if perlu or tetap:
        raise FulfillmentError(perlu or tetap)


# ─── Kunci operasi per item ──────────────────────────────────────────────────
async def _claim(od_id: str, key: str, actor: str) -> str:
    """Kunci realisasi per item ber-LEASE (LOCK_TTL_S). AUD-SO-01 — kunci membawa TOKEN pemegang: proses
    yang lease-nya sudah kedaluwarsa tidak bisa lagi melepas/memperpanjang kunci milik proses baru."""
    stale = (datetime.now(timezone.utc) - timedelta(seconds=LOCK_TTL_S)).isoformat()
    path = f"fulfillment_locks.{key}"
    token = new_id("flk")
    res = await db.special_orders.update_one(
        {"id": od_id, "$or": [{path: {"$exists": False}}, {f"{path}.at": {"$lt": stale}}]},
        {"$set": {path: {"at": now_iso(), "by": actor, "token": token}}})
    if res.matched_count == 0:
        raise FulfillmentConflict("Realisasi item ini sedang diproses pengguna lain — tunggu sebentar lalu muat ulang.")
    return token


async def _renew(od_id: str, key: str, token: str) -> None:
    """Perpanjang lease HANYA bila kunci masih milik token ini; kalau sudah diambil proses lain, hentikan
    sebelum dokumen pengadaan dibuat (mencegah PR/PO/MKO ganda)."""
    path = f"fulfillment_locks.{key}"
    res = await db.special_orders.update_one({"id": od_id, f"{path}.token": token}, {"$set": {f"{path}.at": now_iso()}})
    if res.matched_count == 0:
        raise FulfillmentConflict("Kunci realisasi item ini sudah diambil proses lain (proses ini terlalu lama) — "
                                  "muat ulang dan periksa dokumen yang terbentuk.")


async def _release(od_id: str, key: str, token: str) -> None:
    """Lepas kunci HANYA bila masih milik token ini (bukan kunci proses lain yang mengambil alih)."""
    path = f"fulfillment_locks.{key}"
    await db.special_orders.update_one({"id": od_id, f"{path}.token": token}, {"$unset": {path: ""}})


#: Kalimat galat bisa memuat nilai yang disamarkan bagi pelakunya; hilangnya memang ditulis server (`penjaga_isian`).
GALAT_SELESAI = "kalimat galat lama hilang begitu langkahnya diulang atau diganti"


async def _save(od_id: str, key: str, fields: Dict[str, Any]) -> None:
    with penjaga_isian.boleh(GALAT_SELESAI):
        await db.special_orders.update_one({"id": od_id}, {"$set": {**{f"fulfillment.{key}.{k}": v for k, v in fields.items()},
                                                                   "updated_at": now_iso()}})


# ─── Rilis master (tanpa fallback lifecycle) ─────────────────────────────────
def needs_release(n: Dict[str, Any]) -> bool:
    return n.get("product_lifecycle") not in ("", None, "produksi")


async def can_release(actor: Dict[str, Any], entity_id: str) -> bool:
    """Peran pelaku boleh merilis SKU baru ke produksi — KP-T4: Aturan Persetujuan jenis `rnd_spec.rilis` (sama dengan
    `rnd_spec_service.release_product`; dulu kunci `rnd.spec_approval_roles`)."""
    from services import approval_policy_service as _aps
    return (await _aps.can_decide("rnd_spec.rilis", entity_id or None, 0, actor or {},
                                  check_permission=False))["allowed"]


async def ensure_released(n: Dict[str, Any], actor: Dict[str, Any], od: Dict[str, Any]) -> None:
    if n["product_lifecycle"] in ("", None, "produksi"):
        return
    if not n["spec_id"]:
        raise FulfillmentError(f"SKU {n['product_sku']} belum dirilis dan tidak punya spesifikasi — rilis lewat R&D dulu.")
    from services import rnd_spec_service as spec_svc
    try:
        await spec_svc.release_product(n["spec_id"], actor, note=f"Pemenuhan {_label(od)}")
    except Exception as exc:  # noqa: BLE001 — guard uji/spesifikasi tidak boleh dilewati
        detail = getattr(exc, "detail", None) or str(exc)
        raise FulfillmentError(f"Rilis master SKU {n['product_sku']} ditolak: {detail}") from exc


# ─── PR (create-pr manual & otomatis memakai jalur yang sama) ────────────────
async def butuh_pr(od: Dict[str, Any], key: str = "") -> List[Dict[str, Any]]:
    """Barang yang kebutuhannya belum tercakup PR maupun PO/order makloon berjalan (`key` = hanya barang itu)."""
    from services import special_order_permintaan as minta
    return [n for n in await minta.nilai(od) if (not key or n["key"] == key) and n["belum_diminta"]]


async def ensure_pr(od: Dict[str, Any], n: Dict[str, Any], route: str, actor: Dict[str, Any], warehouse_id: str,
                    *, submit_now: bool = True, est_price: float = 0, notes: str = "", needed_by: str = "",
                    susulan: bool = False) -> Dict[str, Any]:
    """PR yang masih terbuka untuk barang ini; tidak ada → PR baru sebesar yang belum diminta. `susulan` (tombol Buat PR): yang
    belum diminta dibuatkan PR baru walau masih ada PR lain yang terbuka."""
    from services import special_order_permintaan as minta
    await samakan_dengan_jalur(od["id"], n["key"], route, actor)   # bawaan yang baru dipastikan di sini ikut diperiksa
    kini = _need(await minta.nilai(od), n["key"])
    terbuka = [(p, r) for (p, _b), r in zip(kini["prs_dok"], kini["prs"]) if r["terbuka"]]
    sesuai = [] if susulan and kini["belum_diminta"] else [p for p, r in terbuka if r["jalur"] == route]
    pr = next((p for p in sesuai if p["id"] == n["state"].get("pr_id")), sesuai[0] if sesuai else None)
    from services import special_order_brief as brief_svc
    # G1-A — isi pesanan (catatan, spesifikasi, warna, foto) ikut ke PR; PO & order makloon mewarisinya dari PR.
    item = next((i for i in od.get("items") or [] if i.get("id") == n["item_id"]), None) if n["item_id"] else None
    if pr:
        if not pr.get("order_briefs"):   # PR lama dilengkapi, bukan dibuat ganda
            pr["order_briefs"] = [await brief_svc.susun_brief(od, item)]
            await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"order_briefs": pr["order_briefs"]}})
        await _save(od["id"], n["key"], {"pr_id": pr["id"], "pr_number": pr.get("number", ""), "route": route})
        return pr
    lain = next((r for _p, r in terbuka if r["jalur"] != route), None)
    if lain:
        raise FulfillmentError(f"{lain['number']} meminta barang ini lewat jalur {ROUTE_LABEL[lain['jalur']]}. Ganti jalur item ini ke sana, atau "
                               "batalkan PR itu dulu.")
    if not kini["belum_diminta"]:
        raise FulfillmentError("Seluruh kebutuhan barang ini sudah diminta. Muat ulang halamannya.")
    from services import purchase_requisition_service as pr_svc
    from schemas import PurchaseRequisitionCreate, PurchaseRequisitionItem
    reason = n["state"].get("reason") or _alasan_bawaan(n, route)
    # Audit pola Lurik (22 Okt) — harga kontrak pemenang = per SATUAN DASAR produk; estimasi PR per SATUAN ITEM OD.
    est = float(est_price or 0) or round(await _cost_in_unit({**n, "route": route}, n["unit"], od.get("entity_id", "")), 2)
    sebab = "barang pengganti yang ditolak QC" if kini["pengganti"] else "sisa kebutuhan" if kini["belum_diminta"] < n["quantity"] else ""
    pr = await pr_svc.create_requisition(PurchaseRequisitionCreate(
        items=[PurchaseRequisitionItem(product_id=n["product_id"], description=n["description"], quantity=kini["belum_diminta"],
                                       unit=n["unit"], est_price=est, fulfillment_mode=route,
                                       note=f"Kontrak {n['contract_number'] or '-'} · sample {n['sample_number'] or '-'}")],
        warehouse_id=warehouse_id, entity_id=od.get("entity_id", ""), route_reason=reason,
        reason=f"Pemenuhan {_label(od)} item {n['line_no']} — {ROUTE_LABEL[route]}" + (f" ({sebab})" if sebab else ""),
        needed_by_date=needed_by or od.get("expected_delivery", ""), source="special_order", source_ref_id=od["id"],
        notes=notes, submit_now=submit_now), sumber_harga="input" if est_price else "biaya_pesanan", created_by=actor.get("name", "Sistem (OD)"), tambahan={   # lahir sudah menyebut barangnya
            "source_item_key": n["key"], "special_order_item_id": n["item_id"], "order_briefs": [await brief_svc.susun_brief(od, item)]})
    await _save(od["id"], n["key"], {"pr_id": pr["id"], "pr_number": pr["number"], "route": route})
    legacy = {} if od.get("linked_pr_id") else {"linked_pr_id": pr["id"], "linked_pr_number": pr["number"], "pr_id": pr["id"]}
    if legacy:
        await db.special_orders.update_one({"id": od["id"]}, {"$set": legacy})
    return pr


# ─── Realisasi ───────────────────────────────────────────────────────────────
def _sudah_cukup(n: Dict[str, Any], beli_sisa: bool) -> bool:
    """Barang ini sudah punya dokumen aktif dan (kecuali `beli_sisa`) sisanya tidak dibeli otomatis."""
    return bool(n["active_docs"]) and not (beli_sisa and n["sisa_beli"])


async def _setujui(od: Dict[str, Any], n: Dict[str, Any], pr: Dict[str, Any], actor: Dict[str, Any], *, otomatis: bool = False) -> Dict[str, Any]:
    """PR yang belum disetujui: hanya baris barang ini yang disetujui dari pesanannya, lewat pintu persetujuan PR; barang lain
    di PR itu tetap menunggu. Yang belum boleh disetujui pelakunya ditolak SEBELUM PR-nya dipisah."""
    from services import pr_persetujuan as pintu
    from services import special_order_permintaan as minta
    if pr.get("status") not in pintu.MENUNGGU:
        return pr
    halangan = await pintu.halangan_langsung_setuju(pr, actor, otomatis=otomatis)
    if halangan:
        raise FulfillmentError(halangan)
    pr = await minta.khusus_barang(od, n, pr, actor.get("name", ""))
    await _save(od["id"], n["key"], {"pr_id": pr["id"], "pr_number": pr.get("number", "")})
    try:
        return await pintu.setujui(pr["id"], actor, f"Lewat realisasi {_label(od)}")
    except ValueError as exc:
        raise FulfillmentError(f"{pr.get('number')} belum disetujui. {exc}") from exc


async def realize(od: Dict[str, Any], key: str, actor: Dict[str, Any], warehouse_id: str = "",
                  *, check_perm: bool = True, beli_sisa: bool = False, route_reason: str = "") -> Dict[str, Any]:
    """Lahirkan PO/order makloon satu barang. `beli_sisa` (tombol di pesanan): barang yang PO-nya dikurangi, ditutup kurang,
    atau ditolak QC dibeli lagi sebesar sisanya; pengulangan otomatis tidak, karena sisanya bisa memang tidak jadi dibeli."""
    from services import special_order_makloon as mkl
    from services import special_order_permintaan as minta
    if check_perm:
        await _require(actor, "realize", "merealisasi pengadaan")
    n = _need(await minta.nilai(od), key)
    if _sudah_cukup(n, beli_sisa):
        return {"key": key, "skipped": "sudah terealisasi", "docs": n["state"]["docs"]}
    blockers = await _blockers(od, n)
    if blockers:
        raise FulfillmentError(" ".join(blockers))
    token = await _claim(od["id"], key, actor.get("name", ""))
    try:
        # AUD-SO-01 — validasi ulang SESUDAH kunci diperoleh: proses lain bisa saja sudah merealisasi item ini
        # selagi kita menunggu/menyiapkan.
        od = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}) or od
        n = _need(await minta.nilai(od), key)
        if _sudah_cukup(n, beli_sisa):
            return {"key": key, "skipped": "sudah terealisasi", "docs": n["state"]["docs"]}
        route = n["effective_route"]
        await mkl.pastikan_siap(od, n, actor)   # sebelum jalur dicatat, SKU dirilis, dan PR dibuat
        await pastikan_alasan(od, n, route_reason, actor)
        if not n["route"]:   # default master (atau jalur pemenang) dipakai — dicatat eksplisit
            alasan = _alasan_bawaan(n, route)
            await _save(od["id"], key, {"route": route, "default_route": n["default_route"], "source_mode": n["source_mode"],
                                        "reason": alasan, "deviation": False, "version": 1, "decided_by": actor.get("name", ""),
                                        "decided_at": now_iso(), "status": "planned"})
            n["state"] = {**n["state"], "route": route, "version": 1, "reason": alasan}
        await ensure_released(n, actor, od)
        await _renew(od["id"], key, token)
        from services import special_order_phase2 as p2
        wh = warehouse_id or od.get("procurement_warehouse_id") or await p2.default_warehouse_id(od.get("entity_id", ""))
        if not wh:
            raise FulfillmentError("Tidak ada gudang aktif untuk badan usaha ini — pilih gudang tujuan.")
        from services import warehouse_scope_service as whs
        await whs.assert_usable(wh, od.get("entity_id", ""), action="menerima barang di sini", field_label="Gudang tujuan")
        await _renew(od["id"], key, token)
        pr = await ensure_pr(od, n, route, actor, wh)
        if route == "makloon":   # yang disetujui di bawah ini = nilai order yang akan lahir, bukan taksiran lama PR-nya
            from services import pr_sourcing_service as srcg
            try:
                pr = await srcg.nilai_ulang_makloon(pr, int(_baris_mko(pr, n).get("line_no") or 1), actor)
            except srcg.SourcingError as exc:
                raise FulfillmentError(str(exc)) from exc
        pr = await _setujui(od, n, pr, actor, otomatis=not check_perm)
        await _renew(od["id"], key, token)
        doc = await (_realize_po(od, n, pr["id"], wh, actor) if route == "purchase" else _realize_mko(od, n, pr["id"], actor))
        from services import rnd_revalidation_service as _rv   # L03 LN-034 — referensi hasil uji per produk/supplier/versi
        doc["revalidation_ref"] = await _rv.latest_for(n["product_id"], n["supplier_id"])
        await _catat_dokumen(od["id"], n, doc, pr.get("number", ""), route, actor, warehouse_id=wh)
        return {"key": key, "pr_id": pr["id"], "pr_number": pr.get("number"), "doc": doc, "warehouse_id": wh}
    except Exception as exc:
        pesan = getattr(exc, "detail", None) or str(exc)
        if isinstance(pesan, dict):   # 409 "sedang diproses": pihak lain yang mengerjakannya, bukan kegagalan item ini
            raise
        await _save(od["id"], key, {"error": pesan, "error_at": now_iso(), "error_auto": not check_perm, **({"status": "needs_data"} if isinstance(exc, mkl.DataKurang) else {})})
        raise
    finally:
        await _release(od["id"], key, token)


async def _catat_dokumen(od_id: str, n: Dict[str, Any], doc: Dict[str, Any], pr_number: str, route: str,
                         actor: Dict[str, Any], *, warehouse_id: str = "") -> None:
    """Catat PO/order makloon satu item di pesanan khususnya, lalu status pesanan bergerak ke Produksi. Dokumen yang sudah
    tercatat tidak ditulis dua kali (tombol realisasi dan halaman PR memakai fungsi yang sama)."""
    key, stamp = n["key"], now_iso()
    od = await db.special_orders.find_one({"id": od_id}, {"_id": 0, "status": 1, f"linked_{doc['type']}_id": 1}) or {}
    utama = od.get(f"linked_{doc['type']}_id")   # tautan utama = dokumen pertama yang masih hidup
    if utama and await (db.makloon_orders if doc["type"] == "mko" else db.purchase_orders).find_one(
            {"id": utama, "status": {"$in": ["cancelled", "rejected"]}}, {"_id": 1}):
        utama = ""
    await db.special_orders.update_one({"id": od_id, f"fulfillment.{key}.docs.id": {"$ne": doc["id"]}}, {
        "$push": {f"fulfillment.{key}.docs": doc,
                  "status_history": {"status": od.get("status"), "timestamp": stamp, "user": actor.get("email", ""),
                                     "note": f"Item {n['line_no']}: {f'PR {pr_number} → ' if pr_number else ''}{doc['type'].upper()} {doc['number']} "
                                             f"({ROUTE_LABEL[route]})"}}})
    if doc.get("revalidation_ref") is not None:
        await db.special_orders.update_one({"id": od_id, f"fulfillment.{key}.docs.id": doc["id"]},
                                           {"$set": {f"fulfillment.{key}.docs.$.revalidation_ref": doc["revalidation_ref"]}})
    with penjaga_isian.boleh(GALAT_SELESAI):
        await db.special_orders.update_one({"id": od_id}, {"$set": {
            f"fulfillment.{key}.status": "realized", f"fulfillment.{key}.error": "", "procurement_error": "",
            "procurement_note": "", "updated_at": stamp,
            **({"procurement_warehouse_id": warehouse_id} if warehouse_id else {}),
            **({f"linked_{doc['type']}_id": doc["id"], f"linked_{doc['type']}_number": doc["number"]}
               if not utama else {})}})
    if od.get("status") == "confirmed":
        from services.special_order_service import transition_special_order_status
        try:
            await transition_special_order_status(od_id, "in_production", actor.get("email", ""))
        except (ValueError, HTTPException) as exc:   # sudah digerakkan proses lain
            logger.warning("[fulfillment] transisi status diabaikan: %s", exc)
    from services.special_order_perkiraan import segarkan
    await segarkan(od_id)   # G6-A — tahap bahan/makloon kini memakai tanggal dokumennya


async def _pesanan_dari_pr(pr: Dict[str, Any]) -> tuple:
    """(pesanan khusus, kunci item) asal PR; (None, "") bila PR bukan dari pesanan khusus atau sudah dipensiunkan."""
    if (pr or {}).get("source") != "special_order" or not pr.get("source_ref_id"):
        return None, ""
    od = await db.special_orders.find_one({"id": pr["source_ref_id"]}, {"_id": 0})
    key = pr.get("source_item_key") or ""
    if not od or key.endswith("#retired"):
        return None, ""
    if not key:   # PR lama tanpa kunci item: hanya pasti bila pesanannya satu item
        items = od.get("items") or []
        key = items[0]["id"] if len(items) == 1 else (LEGACY_KEY if not items else "")
    return (od, key) if key else (None, "")


async def _pesanan_makloon(pr: Dict[str, Any], line_no: Any) -> tuple:
    """G7-T3 — `_pesanan_dari_pr`, ditambah PR manual: baris makloonnya SKU khusus sebuah pesanan yang masih berjalan dan jalur
    barang itu memang makloon (aturan yang sama dengan PR manual jalur beli, `special_order_beli.barang_dari_pr`)."""
    if (pr or {}).get("source") == "special_order":
        return await _pesanan_dari_pr(pr)
    from services.special_order_beli import BERJALAN
    it = next((x for x in pr.get("items") or [] if int(x.get("line_no") or 0) == int(line_no or 0)), {})
    prod = await db.products.find_one({"id": it.get("product_id") or "-"}, {"_id": 0, "special_order_id": 1}) or {}
    od = await db.special_orders.find_one({"id": prod.get("special_order_id") or "-", "status": {"$in": list(BERJALAN)}}, {"_id": 0})
    n = next((r for r in await needs(od) if r["product_id"] == it["product_id"] and r["effective_route"] == "makloon"), None) if od else None
    return (od, n["key"]) if n else (None, "")


async def tautan_dari_pr(pr: Dict[str, Any], line_no: Any) -> Dict[str, Any]:
    """G1-H (X1-01) — isian `special_order_*` untuk order makloon yang lahir dari satu baris PR."""
    od, key = await _pesanan_makloon(pr, line_no)
    if not od:
        return {}
    return {"special_order_id": od["id"], "special_order_number": od.get("number", ""), "special_order_item_key": key,
            "special_order_item_id": "" if key == LEGACY_KEY else key}


async def kontrak_pemenang(pr: Dict[str, Any], line_no: Any) -> str:
    """G1-H (X1-02) — kontrak makloon pemenang sample untuk item pesanan khusus asal PR ini ("" = tidak ada)."""
    od, key = await _pesanan_makloon(pr, line_no)
    n = next((r for r in await needs(od) if r["key"] == key), None) if od else None
    return (n or {}).get("contract_id") or ""


async def _dok_mko(mko: Dict[str, Any], pr: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Catatan order makloon di pesanan khusus; jumlahnya = baris PR-nya (bisa hanya sisa kebutuhan)."""
    from services.special_order_permintaan import ke_satuan
    baris = [it for it in pr.get("items") or [] if it.get("product_id") == n["product_id"]]
    lain = [sum(float(r.get("qty") or 0) for r in it.get("realizations") or [] if not r.get("voided") and r.get("ref_id") != mko["id"]) for it in baris]
    jumlah = sum([await ke_satuan(n, it, float(it.get("quantity") or 0) - x) or 0.0 for it, x in zip(baris, lain)])
    return {"type": "mko", "id": mko["id"], "number": mko.get("mko_number", ""), "pr_id": pr.get("id", ""),
            "product_id": n["product_id"], "quantity": round(jumlah, 3) or n["quantity"], "unit": n["unit"], "created_at": now_iso()}


async def catat_mko_dari_pr(pr: Dict[str, Any], mko: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G1-H (X1-01) — order makloon yang lahir dari PR pesanan khusus tercatat di pesanannya, dari pintu mana pun. Dulu
    hanya tombol realisasi di pesanan yang mencatatnya; lewat halaman PR pesanannya tetap "Terkonfirmasi" selamanya."""
    od, key = await _pesanan_makloon(pr, mko.get("pr_line_no"))
    n = next((r for r in await needs(od) if r["key"] == key), None) if od else None
    if n:
        await samakan_dengan_jalur(od["id"], key, "makloon", actor)
        if not n["state"].get("pr_id"):
            await _save(od["id"], key, {"pr_id": pr["id"], "pr_number": pr.get("number", "")})
        await _catat_dokumen(od["id"], n, await _dok_mko(mko, pr, n), pr.get("number", ""), "makloon", actor)


async def _terbeli(pr: Dict[str, Any], po_id: str, n: Dict[str, Any]) -> Optional[float]:
    """Jumlah satu barang pesanan yang tercatat dibeli lewat satu PO di PR-nya, dalam satuan barang itu (PR manual bisa memuat
    barang lain dan memakai satuan lain). None = satuannya tidak bisa disamakan, tidak ditebak 1:1."""
    from services.pr_sourcing_service import jumlah_tercatat
    from services.special_order_permintaan import ke_satuan
    total = 0.0
    for it in pr.get("items") or []:
        q = await ke_satuan(n, it, jumlah_tercatat({"items": [it]}, po_id) if it.get("product_id") == n["product_id"] else 0.0)
        if q is None:
            return None
        total += q
    return round(total, 3)


async def _terbeli_po(od: Dict[str, Any], n: Dict[str, Any], pr: Dict[str, Any], po_id: str,
                      dipegang: Optional[Dict[str, Dict[str, Any]]] = None) -> Optional[float]:
    """G1-H — jumlah barang ini lewat satu PO dari SEMUA PR-nya: PO gabungan bisa memuat beberapa PR untuk barang yang sama.
    `dipegang` = PR lain yang sedang ditulis bersama `pr`, belum tersimpan."""
    from services.special_order_permintaan import baris_barang, di_luar_pr
    timpa, total = {**(dipegang or {}), pr["id"]: pr}, await _terbeli(pr, po_id, n)
    lain = {p["id"]: p for p in await db.purchase_requisitions.find({"items.realizations.ref_id": po_id}, {"_id": 0}).to_list(None)}
    for p in {**lain, **timpa}.values():
        if total is None:
            return None
        if p["id"] != pr["id"] and baris_barang(od, n, p):
            q = await _terbeli(p, po_id, n)
            total = None if q is None else round(total + q, 3)
    return total if total is None else round(total + await di_luar_pr(od, n, po_id, total), 3)   # G7-T3 — PO dinaikkan di atas PR-nya


async def _dok_po(od: Dict[str, Any], po: Dict[str, Any], pr: Dict[str, Any], n: Dict[str, Any],
                  dipegang: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Catatan PO di pesanan khusus; jumlahnya = yang tercatat dibeli lewat PO itu di PR-nya, bukan seluruh kebutuhan."""
    jumlah = await _terbeli_po(od, n, pr, po["id"], dipegang)
    return {"type": "po", "id": po["id"], "number": po.get("po_number", ""), "pr_id": pr.get("id", ""),
            "product_id": n["product_id"], "quantity": n["quantity"] if jumlah == 0 else jumlah, "unit": n["unit"],
            "created_at": now_iso()}


async def samakan_dokumen_po(pr: Dict[str, Any], po_id: str, catatan: str, actor_name: str) -> None:
    """G6-A — jumlah satu PO berubah (`pr_sourcing_service.samakan_realisasi_po`) → catatan dokumennya di pesanan khusus ikut,
    dengan jejak di riwayat pesanan. G1-H — termasuk pesanan yang barangnya dibeli lewat PR manual."""
    from services.special_order_beli import barang_dari_pr, sesudah_po_berubah
    try:
        for od, n, _it, _pr in await barang_dari_pr(pr):
            lama = next((d for d in n["state"].get("docs") or [] if d.get("type") == "po" and d.get("id") == po_id), None)
            jumlah = await _terbeli_po(od, n, pr, po_id) if lama else None
            if jumlah is None or abs(float(lama.get("quantity") or 0) - jumlah) <= 0.01:
                continue
            await db.special_orders.update_one({"id": od["id"], f"fulfillment.{n['key']}.docs.id": po_id}, {
                "$set": {f"fulfillment.{n['key']}.docs.$.quantity": jumlah, "updated_at": now_iso()},
                "$push": {"status_history": {"status": od.get("status"), "timestamp": now_iso(), "user": actor_name, "note": catatan}}})
            await sesudah_po_berubah([od["id"]], {"name": actor_name, "email": ""})
    except Exception as exc:  # noqa: BLE001 — catatan turunan; panel membaca jumlah PO yang berlaku saat ditampilkan
        logger.warning("[fulfillment] catatan PO %s di pesanan belum disamakan: %s", po_id, exc)


async def tautan_po_dari_pr(prs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """G6-A — isian `special_order_*` untuk PO yang lahir dari PR pesanan khusus. PO gabungan beberapa pesanan menyimpan
    semuanya di `special_order_ids`; pelanggan eksklusif hanya ditulis bila semua barangnya milik satu pelanggan."""
    pasangan = [x for x in [await _pesanan_dari_pr(p) for p in prs] if x[0]]
    if not pasangan:
        return {}
    ods = {od["id"]: od for od, _ in pasangan}
    utama, kunci = pasangan[0]
    kunci_semua = [k for _, k in pasangan]
    ids = ["" if k == LEGACY_KEY else k for k in kunci_semua]
    milik = {(od.get("customer_id", ""), od.get("customer_name", "")) for od in ods.values()}
    pelanggan = next(iter(milik)) if len(milik) == 1 and len(pasangan) == len(prs) else ("", "")
    return {"special_order_id": utama["id"], "special_order_number": utama.get("number", ""), "special_order_ids": list(ods),
            "special_order_item_key": kunci, "special_order_item_id": ids[0],
            **({"special_order_item_keys": kunci_semua, "special_order_item_ids": ids} if len(pasangan) > 1 else {}),
            "exclusive_customer_id": pelanggan[0], "exclusive_customer_name": pelanggan[1]}


async def catat_po_dari_pr(od: Dict[str, Any], n: Dict[str, Any], pr: Dict[str, Any], po: Dict[str, Any], actor: Dict[str, Any],
                           *, dipegang: Optional[Dict[str, Dict[str, Any]]] = None, **tambahan: Any) -> Dict[str, Any]:
    """G6-A — PO yang lahir dari PR tercatat di barang pesanan khususnya, dengan jumlah yang tercatat di PR-nya. Dipanggil
    `special_order_beli.tautkan_po`, satu-satunya jalan menautkan PO dari pintu mana pun."""
    await samakan_dengan_jalur(od["id"], n["key"], "purchase", actor)
    doc = {**await _dok_po(od, po, pr, n, dipegang), **tambahan}
    await _catat_dokumen(od["id"], n, doc, pr.get("number", ""), "purchase", actor)
    # Sudah tercatat dari PR lain di PO yang sama (atau diteruskan sesudah server mati): jumlahnya menjadi jumlah semua PR-nya.
    await db.special_orders.update_one({"id": od["id"], f"fulfillment.{n['key']}.docs.id": po["id"]},
                                       {"$set": {f"fulfillment.{n['key']}.docs.$.quantity": doc["quantity"]}})
    return doc


def milik_pesanan(od_id: str) -> Dict[str, Any]:
    """Penyaring PO/order makloon milik satu pesanan khusus, termasuk PO gabungan beberapa pesanan."""
    return {"$or": [{"special_order_id": od_id}, {"special_order_ids": od_id}]}


def pesanan_khusus_po(po: Dict[str, Any]) -> List[str]:
    """Semua pesanan khusus yang dilayani satu PO (PO gabungan bisa lebih dari satu)."""
    return [x for x in dict.fromkeys([po.get("special_order_id"), *(po.get("special_order_ids") or [])]) if x]


async def _po_eta(od: Dict[str, Any], n: Dict[str, Any]) -> tuple:
    """Perkiraan tiba PO OD = hari ini (WIB) + lead time kontrak pemenang (atau lead time supplier).

    23 Okt — dulu SELALU = tenggat kirim ke pelanggan (barang dijadwalkan tiba di hari yang sama dengan harus dikirim).
    Tanpa lead time tercatat → tetap tenggat kirim. Melewati tenggat → peringatan di panel pemenuhan."""
    from datetime import date
    from services.logistics_service import today_wib
    deadline = str(od.get("expected_delivery") or "")[:10]
    lead = 0
    if n.get("contract_id"):
        c = await db.supplier_contracts.find_one({"id": n["contract_id"]}, {"_id": 0, "lead_time_days": 1})
        lead = int((c or {}).get("lead_time_days") or 0)
    if not lead and n.get("supplier_id"):
        s = await db.suppliers.find_one({"id": n["supplier_id"]}, {"_id": 0, "lead_time_days": 1})
        lead = int((s or {}).get("lead_time_days") or 0)
    if lead <= 0:
        return deadline, ""
    eta = (date.fromisoformat(today_wib()) + timedelta(days=lead)).isoformat()
    warn = (f"Perkiraan tiba PO {eta} (lead time {lead} hari) melewati tenggat kirim pelanggan {deadline} — "
            "majukan pengadaan atau rundingkan tenggat.") if deadline and eta > deadline else ""
    return eta, warn


def _baris_barang(pr: Dict[str, Any], n: Dict[str, Any]) -> List[int]:
    """Baris PR milik barang ini. PR manual bisa memuat barang lain, yang tidak ikut dibeli dari pemenang barang ini.
    Kosong = semua barisnya (PR lama yang barisnya belum berkode)."""
    return [int(it["line_no"]) for it in pr.get("items") or [] if it.get("product_id") == n["product_id"] and it.get("line_no")]


async def _realize_po(od, n, pr_id, wh, actor) -> Dict[str, Any]:
    from services import pr_sourcing_service as srcg
    pr = await srcg.segarkan_realisasi(pr_id)   # PO yang dikurangi sebelum tercatat: sisanya terbuka lagi di PR yang sama
    hidup = {"_id": 0, "id": 1, "po_number": 1, "special_order_id": 1, "special_order_ids": 1}
    # PO yang sudah tercatat di barang ini tidak dipakai lagi: yang dicari PO yang lahir tetapi belum sempat tercatat.
    baru = {"status": {"$nin": list(PO_DEAD)}, "id": {"$nin": [d.get("id") for d in n["state"].get("docs") or []]}}
    po = await db.purchase_orders.find_one(   # P15.4 / G6-A — termasuk PO gabungan (beberapa item atau pesanan)
        {**baru, "$and": [milik_pesanan(od["id"]), {"$or": [
            {"special_order_item_key": n["key"]}, {"special_order_item_keys": n["key"]}]}]}, hidup)
    if not po:
        # UAT 24 Okt (P15) — `_record` menulis kunci "type" (bukan "kind"): dulu PO lama hasil realisasi PR tak pernah ketemu
        # sehingga pengulangan bisa melahirkan PO ganda.
        rz = [r.get("ref_id") for it in pr.get("items") or [] for r in it.get("realizations") or []
              if (r.get("type") or r.get("kind")) in ("po", "purchase_order") and not r.get("voided")]
        po = await db.purchase_orders.find_one({"$and": [baru, {"id": {"$in": rz}}]}, hidup) if rz else None
    if po and not srcg.jumlah_tercatat(pr, po["id"]):   # PO-nya baru lahir (mis. RFQ dimenangkan bersamaan)
        pr = await srcg.dengan_po_belum_tercatat(pr, po["id"])
    if not po:
        eta, eta_warn = await _po_eta(od, n)
        await _save(od["id"], n["key"], {"eta_warning": eta_warn})
        try:
            res = await srcg.realize_to_po(pr_id, supplier_id=n["supplier_id"], actor=actor, warehouse_id=wh, line_nos=_baris_barang(pr, n),
                                             expected_delivery_date=eta,
                                             notes=f"Otomatis dari {_label(od)} · kontrak {n['contract_number'] or '-'}", dari_pesanan=True)
        except ValueError as exc:
            raise FulfillmentError(str(exc)) from exc
        po, pr = res.get("po") or {}, res.get("pr") or pr   # tertaut dan berharga kontrak pemenang (`special_order_beli.tautkan_po`)
    if od["id"] not in pesanan_khusus_po(po):   # PO lama yang lahir sebelum tertaut; PO baru tertaut sejak dibuat
        await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
            "special_order_id": od["id"], "special_order_number": od.get("number", ""), "special_order_item_key": n["key"],
            "special_order_item_id": n["item_id"], "exclusive_customer_id": od.get("customer_id", ""),
            "exclusive_customer_name": od.get("customer_name", "")}})
    return await _dok_po(od, po, pr, n)


async def _cost_in_unit(n: Dict[str, Any], unit: str, entity_id: str) -> float:
    """Biaya barang per `unit` baris dokumen. Jalur beli: harga kontrak langsung ke satuan dokumen (satuannya sama → angka
    kontrak persis). Jalur makloon (G1-H X1-04): bahan + jasa rencana makloon per satuan dasar, dikonversi ke `unit`."""
    if float(n.get("cost_price") or 0) <= 0 or not n.get("product_id"):
        return float(n.get("cost_price") or 0)
    prod = await db.products.find_one({"id": n["product_id"]}, {"_id": 0}) or {}
    if not lewat_makloon(n):
        return (await harga_beli(n, prod, unit))[0] or 0.0
    cost = float((await biaya_barang(n, prod, entity_id))["cost_price"] or 0)
    from services.harga_beli import ke_satuan
    return await ke_satuan(prod, cost, (prod.get("base_unit") or "").lower(), (unit or "").lower())


def _baris_mko(pr: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    milik = _baris_barang(pr, n)   # PR bisa memuat barang lain
    return next((it for it in pr.get("items") or [] if it.get("line_no") in milik), (pr.get("items") or [{}])[0])


async def _realize_mko(od, n, pr_id, actor) -> Dict[str, Any]:
    from services import pr_sourcing_service as srcg
    pr = await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0, "id": 1, "items": 1, "number": 1}) or {}
    line = _baris_mko(pr, n)
    # G1-H (X1-01) — catatan realisasi ditulis dengan kunci "type" (`pr_sourcing_service._record`); dulu dibaca "kind"
    # sehingga order yang sudah ada tidak pernah ketemu dan realisasi ulang ditolak "sudah terealisasi penuh".
    rz = [r for r in line.get("realizations") or []
          if (r.get("type") or r.get("kind")) == "makloon_order" and not r.get("voided")]
    mko = None
    for r in reversed(rz):
        m = await db.makloon_orders.find_one({"id": r["ref_id"]}, {"_id": 0, "id": 1, "mko_number": 1, "status": 1})
        if m and m.get("status") not in MKO_DEAD:
            mko = m
            break
        await srcg.release_mko_realizations(r["ref_id"], actor_name=actor.get("name", ""),
                                            reason="order makloon sudah batal")   # order batal sebelum aturan pelepasan ada
    if not mko:
        try:
            res = await srcg.realize_to_makloon(pr_id, int(line.get("line_no") or 1), {}, actor)
        except srcg.SourcingError as exc:
            raise FulfillmentError(str(exc)) from exc
        mko = res["makloon_order"]
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {   # order lama yang lahir sebelum tertaut
        "special_order_id": od["id"], "special_order_number": od.get("number", ""),
        "special_order_item_key": n["key"], "special_order_item_id": n["item_id"]}})
    return await _dok_mko(mko, pr, n)


async def _merge_groups(od: Dict[str, Any], may_release: bool) -> List[List[Dict[str, Any]]]:
    """UAT 24 Okt (P15.4) — kelompok item SATU OD yang bisa digabung ke satu PO: jalur supplier, supplier sama,
    belum punya dokumen aktif, tanpa penghalang, SKU berbeda (satu produk = satu baris PO, harga kontrak per item)."""
    from services import special_order_permintaan as minta
    by_sup: Dict[str, List[Dict[str, Any]]] = {}
    for n in await minta.nilai(od):
        if n.get("effective_route") != "purchase" or not n.get("supplier_id") or not n.get("product_id"):
            continue
        if n["active_docs"] or await _blockers(od, n) or any(await minta.cek_jalur(od, n, "purchase")):
            continue
        if needs_release(n) and not may_release:
            continue
        grp = by_sup.setdefault(n["supplier_id"], [])
        if all(g["product_id"] != n["product_id"] for g in grp):
            grp.append(n)
    return [g for g in by_sup.values() if len(g) >= 2]


async def _realize_group(od: Dict[str, Any], group: List[Dict[str, Any]], actor: Dict[str, Any],
                         warehouse_id: str = "") -> List[Dict[str, Any]]:
    """Realisasi beberapa item OD ber-supplier sama → PR per item (jejak per item tetap) → SATU PO gabungan
    (`pr_sourcing_service.realize_many_to_po`). PO membawa `special_order_item_keys[]`; harga tiap baris = kontrak
    pemenang item itu; Siap/QC tetap membaca `special_order_id` PO."""
    tokens: Dict[str, str] = {}
    try:
        for n in group:
            tokens[n["key"]] = await _claim(od["id"], n["key"], actor.get("name", ""))
        from services import special_order_permintaan as minta
        od = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}) or od
        kini = {n["key"]: n for n in await minta.nilai(od)}
        group = [kini[n["key"]] for n in group]
        if any(n["active_docs"] for n in group):   # dibeli orang lain selagi menunggu kunci: sisanya dikerjakan satu per satu
            raise FulfillmentConflict("Sebagian barang baru saja direalisasi.")
        from services import special_order_phase2 as p2
        wh = warehouse_id or od.get("procurement_warehouse_id") or await p2.default_warehouse_id(od.get("entity_id", ""))
        if not wh:
            raise FulfillmentError("Tidak ada gudang aktif untuk badan usaha ini — pilih gudang tujuan.")
        from services import warehouse_scope_service as whs
        await whs.assert_usable(wh, od.get("entity_id", ""), action="menerima barang di sini", field_label="Gudang tujuan")
        prs: Dict[str, Dict[str, Any]] = {}
        etas = []
        for n in group:
            if not n["route"]:
                await _save(od["id"], n["key"], {"route": "purchase", "default_route": n["default_route"], "deviation": False,
                                                 "source_mode": n["source_mode"], "reason": _alasan_bawaan(n, "purchase"),
                                                 "version": 1, "decided_by": actor.get("name", ""),
                                                 "decided_at": now_iso(), "status": "planned"})
            await ensure_released(n, actor, od)
            await _renew(od["id"], n["key"], tokens[n["key"]])
            prs[n["key"]] = pr = await _setujui(od, n, await ensure_pr(od, n, "purchase", actor, wh), actor, otomatis=True)
            eta, warn = await _po_eta(od, n)
            await _save(od["id"], n["key"], {"eta_warning": warn})
            if eta:
                etas.append(eta)
        from services import pr_sourcing_service as srcg
        baris: Dict[str, List[int]] = {}
        for n in group:   # dua barang bisa berada di satu PR manual
            baris.setdefault(prs[n["key"]]["id"], []).extend(_baris_barang(prs[n["key"]], n))
        res = await srcg.realize_many_to_po(
            [{"pr_id": k, "line_nos": v} for k, v in baris.items()], supplier_id=group[0]["supplier_id"], actor=actor,
            warehouse_id=wh, expected_delivery_date=min(etas) if etas else "",
            notes=f"Otomatis dari {_label(od)} · gabungan {len(group)} item · kontrak "
                  + ", ".join(sorted({n['contract_number'] or '-' for n in group})), dari_pesanan=True)
        # Tautan, harga kontrak pemenang, dan catatan dokumen per item sudah ditulis `realize_many_to_po` selagi PR-nya terkunci
        # (`special_order_beli.tautkan_po`); di sini hanya keterangan gabungan dan gudang pengadaannya.
        po, dibeli = res.get("po") or {}, {p["id"]: p for p in res.get("prs") or []}
        keys = [n["key"] for n in group]
        out = []
        from services import rnd_revalidation_service as _rv
        for n in group:
            pr = prs[n["key"]]
            doc = {**await _dok_po(od, po, dibeli.get(pr["id"]) or pr, n), "merged_item_keys": keys,
                   "revalidation_ref": await _rv.latest_for(n["product_id"], n["supplier_id"])}
            await _catat_dokumen(od["id"], n, doc, pr.get("number", ""), "purchase", actor, warehouse_id=wh)
            await db.special_orders.update_one({"id": od["id"], f"fulfillment.{n['key']}.docs.id": po["id"]},
                                               {"$set": {f"fulfillment.{n['key']}.docs.$.merged_item_keys": keys}})
            out.append({"key": n["key"], "pr_id": pr["id"], "pr_number": pr.get("number"), "doc": doc,
                        "warehouse_id": wh, "merged": True})
        return out
    finally:
        for k, t in tokens.items():
            await _release(od["id"], k, t)


async def realize_all(od: Dict[str, Any], actor: Dict[str, Any], warehouse_id: str = "") -> Dict[str, Any]:
    """Dipakai auto-procure (kunci harga / retry): realisasikan setiap item yang jalurnya sudah jelas."""
    out: Dict[str, Any] = {"items": [], "errors": [], "pending": []}
    may_release = await can_release(actor, od.get("entity_id", ""))
    # UAT 24 Okt (P15.4) — item jalur supplier dengan supplier sama → SATU PO (bukan satu PO per item).
    merged: set = set()
    for group in await _merge_groups(od, may_release):
        fresh = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
        try:
            r = await _realize_group(fresh, group, actor, warehouse_id)
            out["items"] += r
            merged |= {n["key"] for n in group}
        except Exception as exc:  # noqa: BLE001 — gagal gabung → item dicoba satu per satu (jalur lama)
            logger.warning("[fulfillment.realize_all] gabung PO gagal, lanjut per item: %s", exc)
    from services import special_order_permintaan as minta
    for n in await minta.nilai(od):
        if n["key"] in merged:
            continue
        # 23 Okt — SKU baru yang belum dirilis & pelaku tidak berwenang merilis (mis. Admin Sales saat kunci harga):
        # bukan GALAT — memang menunggu Manajer (rilis = wewenang Manajer saat realisasi). Dulu dicoba lalu dicatat
        # "Gagal — bisa diulang" + pesan peran mentah di tiap item.
        if needs_release(n) and not may_release and not n["active_docs"]:
            out["pending"].append(f"Item {n['line_no']}: SKU baru {n['product_sku']}")
            continue
        fresh = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
        try:
            r = await realize(fresh, n["key"], actor, warehouse_id, check_perm=False)
            out["items"].append(r)
        except Exception as exc:  # noqa: BLE001 — satu item gagal tidak menghentikan item lain; error tersimpan per item
            out["errors"].append(f"Item {n['line_no']}: {getattr(exc, 'detail', None) or exc}")
    docs = [i.get("doc") or {} for i in out["items"]]
    po = next((d for d in docs if d.get("type") == "po"), {})
    out.update({"pr_number": next((i.get("pr_number") for i in out["items"] if i.get("pr_number")), ""),
                "po_id": po.get("id", ""), "po_number": po.get("number", "")})
    note = (f"Menunggu Manajer: rilis SKU baru ke produksi & realisasi pengadaan ({'; '.join(out['pending'])})."
            if out["pending"] else "")
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"procurement_note": note}})
    if out["errors"]:
        await db.special_orders.update_one({"id": od["id"]}, {"$set": {"procurement_error": " · ".join(out["errors"])}})
        if not out["items"]:
            raise FulfillmentError(" · ".join(out["errors"]))
    return out


def summary_note(n: Dict[str, Any]) -> str:
    return f"{n['product_sku']} {n['quantity']:g} {n['unit']} @ {rupiah(n['cost_price'])}"
