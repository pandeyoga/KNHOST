"""PP-07 — pemasok yang biasa memasok sebuah barang, untuk mengisi Saran Beli, permintaan, dan kartu Tanya KN.

Satu jawaban untuk ketiganya. Dulu Saran Beli mencocokkan TULISAN nama pemasok di data barang (nama yang diganti tidak ketemu, nama yang
sama di dua PT dianggap satu), sedangkan Tanya KN memakai baris Barang Pemasok pertama. Hanya mengusulkan: orangnya tetap bisa
menggantinya, dan boleh tidaknya membeli dari pemasok itu diputus `po_susun.periksa_barang`.

Urutannya: rute utama artikel yang jalurnya beli → pemasok di data barang → pemasok PO sah terakhir → satu-satunya pemasok di Barang
Pemasok → nama pemasok di data barang, di PT yang sama."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List

from db import db

_KOLOM = {"_id": 0, "id": 1, "name": 1, "lead_time_days": 1, "entity_id": 1, "status": 1, "vendor_kind": 1, "partner_kind": 1, "group_entity_id": 1}


def _bisa_dibeli(s: Dict[str, Any], entity_id: str) -> bool:
    from services.vendor_kind import non_produk
    milik = not entity_id or (s.get("entity_id") or "all") in (entity_id, "all")
    return milik and s.get("status") != "inactive" and not non_produk(s) and not s.get("group_entity_id") and s.get("partner_kind") != "entity"


async def untuk(products: Iterable[Dict[str, Any]], entity_id: str = "") -> Dict[str, Dict[str, Any]]:
    """{id barang: {id, name, lead_time_days, sumber}}; barang yang belum diketahui pemasoknya tidak ada di sana. `entity_id` kosong atau
    "all" = tanpa saringan PT. Tiap barang butuh `id`, `template_id`, `supplier_id`, `supplier`."""
    pt = "" if entity_id in ("", "all", None) else entity_id
    prods = [p for p in products if p.get("id")]
    if not prods:
        return {}
    calon: Dict[str, List[tuple]] = {p["id"]: [] for p in prods}
    ids = list(calon)
    q_pt: Dict[str, Any] = {"entity_id": pt} if pt else {}
    # 1. rute utama artikelnya (pengecualian varian menang)
    rute: Dict[tuple, str] = {}
    async for r in db.product_routes.find({**q_pt, "template_id": {"$in": sorted({p.get("template_id") or "" for p in prods} - {""})}, "status": "active",
                                           "is_primary": True}, {"_id": 0, "template_id": 1, "product_id": 1, "steps": 1}):
        langkah = r.get("steps") or []
        if langkah and all(s.get("kind") == "purchase" for s in langkah):
            rute[(r["template_id"], r.get("product_id") or "")] = langkah[-1].get("partner_id") or ""
    for p in prods:
        calon[p["id"]].append((rute.get((p.get("template_id") or "", p["id"])) or rute.get((p.get("template_id") or "", "")) or "", "rute"))
        calon[p["id"]].append((p.get("supplier_id") or "", "barang"))
    # 3. PO sah terakhir
    async for r in db.purchase_orders.aggregate([
            {"$match": {**q_pt, "items.product_id": {"$in": ids}, "supplier_id": {"$nin": ["", None]}, "po_type": {"$ne": "blanket"},
                        "status": {"$nin": ["cancelled", "rejected", "draft", "waiting_approval"]}}},
            {"$sort": {"created_at": 1}}, {"$unwind": "$items"}, {"$match": {"items.product_id": {"$in": ids}}},
            {"$group": {"_id": "$items.product_id", "sid": {"$last": "$supplier_id"}}}]):
        calon[r["_id"]].append((r["sid"], "po_terakhir"))
    # 4. satu-satunya pemasok di Barang Pemasok
    terdaftar: Dict[str, set] = {}
    async for si in db.supplier_items.find({"product_id": {"$in": ids}, "status": {"$ne": "inactive"}, **({"entity_id": {"$in": [pt, "", None]}} if pt else {})},
                                           {"_id": 0, "product_id": 1, "supplier_id": 1}):
        terdaftar.setdefault(si["product_id"], set()).add(si.get("supplier_id") or "")
    nama = sorted({p["supplier"] for p in prods if p.get("supplier")})
    sids = {s for c in calon.values() for s, _ in c} | {s for v in terdaftar.values() for s in v}
    pemasok = {s["id"]: s async for s in db.suppliers.find({"$or": [{"id": {"$in": sorted(sids - {""})}}, {"name": {"$in": nama}}]}, _KOLOM) if _bisa_dibeli(s, pt)}
    per_nama: Dict[str, List[str]] = {}
    for s in pemasok.values():
        per_nama.setdefault(s.get("name") or "", []).append(s["id"])
    out: Dict[str, Dict[str, Any]] = {}
    for p in prods:
        satu = {s for s in terdaftar.get(p["id"], set()) if s in pemasok}
        senama = per_nama.get(p.get("supplier") or "-") or []
        semua = [*calon[p["id"]], (next(iter(satu)) if len(satu) == 1 else "", "barang_pemasok"), (senama[0] if len(senama) == 1 else "", "nama")]
        sid, sumber = next(((s, k) for s, k in semua if s in pemasok), ("", ""))
        if sid:
            out[p["id"]] = {"id": sid, "name": pemasok[sid].get("name", ""), "lead_time_days": int(pemasok[sid].get("lead_time_days") or 0), "sumber": sumber}
    return out
