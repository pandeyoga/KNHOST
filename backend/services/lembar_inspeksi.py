"""LN-051 — identitas tiap roll di lembar pemeriksaan, seperti di kertasnya: barang, kode, warna KN, warna pemasok, dan jumlah stoknya.

Dulu lembar dan cetakannya hanya menulis nomor roll, dan artikel roll pertama untuk semuanya: SPK berisi beberapa warna tidak bisa dibaca dari
kertasnya. Hanya membaca; hasil pemeriksaannya tetap di `inspection_service`.
"""
from __future__ import annotations

from typing import Any, Dict, List

from db import db


def _gabung(*bagian: Any) -> str:
    return " ".join(dict.fromkeys(str(x).strip() for x in bagian if str(x or "").strip()))


async def _pemasok_roll(doc: Dict[str, Any], rolls: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """{roll: pemasoknya}: pemasok SPK penerimaan, selain itu pemasok PO asal rollnya."""
    if doc.get("supplier_id"):
        return dict.fromkeys(rolls, doc["supplier_id"])
    po = {r["po_id"] for r in rolls.values() if r.get("po_id")}
    asal = {p["id"]: p.get("supplier_id") or "" async for p in db.purchase_orders.find({"id": {"$in": sorted(po)}}, {"_id": 0, "id": 1, "supplier_id": 1})} if po else {}
    return {k: asal.get(r.get("po_id") or "", "") for k, r in rolls.items()}


async def identitas(doc: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """{baris: {article, sku, color, supplier_color, quantity, unit}} untuk baris yang punya roll."""
    baris: List[Dict[str, Any]] = [x for x in doc.get("lines") or [] if x.get("roll_id")]
    pids = sorted({x.get("product_id") or "" for x in baris} - {""})
    rolls = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": [x["roll_id"] for x in baris]}}, {
        "_id": 0, "id": 1, "po_id": 1, "length_remaining": 1, "unit": 1})} if baris else {}
    produk = {p["id"]: p async for p in db.products.find({"id": {"$in": pids}}, {
        "_id": 0, "id": 1, "name": 1, "sku": 1, "color": 1, "color_code": 1})} if pids else {}
    pemasok = await _pemasok_roll(doc, rolls)
    warna: Dict[tuple, str] = {}
    async for s in db.supplier_items.find({"product_id": {"$in": pids}, "supplier_id": {"$in": sorted(set(pemasok.values()) - {""})}, "status": {"$ne": "inactive"}},
                                          {"_id": 0, "product_id": 1, "supplier_id": 1, "supplier_color": 1, "supplier_color_code": 1}):
        warna.setdefault((s["product_id"], s["supplier_id"]), _gabung(s.get("supplier_color_code"), s.get("supplier_color")))
    out = {}
    for x in baris:
        p, r = produk.get(x.get("product_id")) or {}, rolls.get(x["roll_id"]) or {}
        ada = r.get("length_remaining")
        out[x["id"]] = {"article": p.get("name") or x.get("article") or "", "sku": p.get("sku") or x.get("sku") or "",
                        "color": _gabung(p.get("color_code") or x.get("color_code"), p.get("color")),
                        "supplier_color": warna.get((x.get("product_id"), pemasok.get(x["roll_id"], "")), ""),
                        "quantity": float(x.get("quantity") or 0) if ada is None else float(ada), "unit": r.get("unit") or x.get("unit") or ""}
    return out
