"""BSK (spec §6.2, §13) — daftar Stok BS: semua roll dan karung ber-grade BS yang masih ada fisiknya, dengan keadaannya
(`tersedia` / `dipesan` / `menunggu_hapus` / `klaim` / `lainnya`), asal, umur, dan — hanya bagi pemegang `costing.view` —
nilai buku. Hanya membaca; tidak menulis apa pun."""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional

from db import db
from pagination import envelope
from services.book_date import tanggal_buku

DIPESAN = ["reserved", "committed", "picked", "packed"]
_M = {"status": "hold", "bs_hapus_id": {"$gt": ""}}      # menunggu persetujuan hapus
_K = {"bs_po.keputusan": "klaim"}                          # BS dari PO yang diklaim ke pemasok
_D = {"status": {"$in": DIPESAN}}
KEADAAN = ("tersedia", "dipesan", "menunggu_hapus", "klaim", "lainnya")


def _filter_keadaan(keadaan: str, scope_ids: List[str]) -> Optional[Dict[str, Any]]:
    if keadaan == "tersedia":
        return {"status": "available", "$nor": [_K]}
    if keadaan == "dipesan":
        return {"$and": [_D, {"$nor": [_K]}]}
    if keadaan == "menunggu_hapus":
        return dict(_M)
    if keadaan == "klaim":
        return {"$and": [_K, {"$nor": [_M]}]}
    if keadaan == "lainnya":
        return {"$nor": [_M, _K, _D, {"status": "available"}]}
    if keadaan == "bernilai":
        from services.bs_nilai import saringan_bs_bernilai
        return saringan_bs_bernilai(scope_ids)
    return None


def keadaan_roll(r: Dict[str, Any]) -> str:
    if r.get("status") == "hold" and r.get("bs_hapus_id"):
        return "menunggu_hapus"
    if (r.get("bs_po") or {}).get("keputusan") == "klaim":
        return "klaim"
    if r.get("status") in DIPESAN:
        return "dipesan"
    if r.get("status") == "available":
        return "tersedia"
    return "lainnya"


def _nilai(r: Dict[str, Any]) -> float:
    return round(float(r.get("length_remaining") or 0) * float(r.get("unit_cost") or r.get("base_unit_cost") or 0), 2)


def _umur(r: Dict[str, Any], hari_ini: str) -> int:
    try:
        masuk = tanggal_buku((r.get("acquired") or {}).get("date") or r.get("created_at"))
        return max(0, (date.fromisoformat(hari_ini) - date.fromisoformat(masuk)).days)
    except (ValueError, TypeError):
        return 0


async def daftar(scope_ids: List[str], *, bentuk: str = "", keadaan: str = "", product_id: str = "",
                 warehouse_id: str = "", q: str = "", page: int = 1, page_size: int = 50, lihat_nilai: bool = False,
                 hari_ini: Optional[str] = None, warehouse_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Halaman Stok BS (amplop `pagination.envelope`; `page_size` ≤ 200). `keadaan="bernilai"` = saringan "Masih
    bernilai" (`bs_nilai.saringan_bs_bernilai`). `nilai` terisi hanya bila `lihat_nilai`; `umur_hari` dari `hari_ini`
    (kosong = tanggal buku sekarang). `warehouse_ids` (bukan None) = pagar lokasi kerja pengguna."""
    from services.roll_service import PHYSICAL_ROLL_STATUSES
    import domain_registry as dr
    hari_ini = hari_ini or tanggal_buku()
    page, page_size = max(1, int(page or 1)), min(200, max(1, int(page_size or 50)))
    ands: List[Dict[str, Any]] = [{
        "owner_entity_id": {"$in": [e for e in scope_ids if e]}, "grade": "BS", "length_remaining": {"$gt": 0},
        "status": {"$in": list(PHYSICAL_ROLL_STATUSES) + ["in_transit_transfer"]}}]
    if warehouse_ids is not None:
        ands.append({"warehouse_id": {"$in": list(warehouse_ids)}})
    if bentuk == "karung":
        ands.append({"bentuk": "karung"})
    elif bentuk == "roll":
        ands.append({"bentuk": {"$ne": "karung"}})
    for fld, nilai in (("product_id", product_id), ("warehouse_id", warehouse_id)):
        if nilai:
            ands.append({fld: nilai})
    sk = _filter_keadaan(keadaan, scope_ids)
    if sk:
        ands.append(sk)
    if (q or "").strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        pids = [p["id"] for p in await db.products.find({"$or": [{"name": rx}, {"sku": rx}]},
                                                         {"_id": 0, "id": 1}).to_list(500)]
        ands.append({"$or": [{"roll_no": rx}, {"product_id": {"$in": pids}}]})
    flt = {"$and": ands}
    total = await db.inventory_rolls.count_documents(flt)
    rows = await db.inventory_rolls.find(flt, {"_id": 0}).sort([("created_at", -1), ("id", 1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    pids = list({r.get("product_id") for r in rows})
    wids = list({r.get("warehouse_id") for r in rows})
    prod = {p["id"]: p.get("name", "") for p in await db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(pids) + 1)}
    gud = {w["id"]: w.get("name", "") for w in await db.warehouses.find(
        {"id": {"$in": wids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(wids) + 1)}
    from services.warehouse_scope_service import entity_name_map
    pt = await entity_name_map()
    label = {s["value"]: s["label"] for s in dr.BS_SUMBER}
    items = []
    for r in rows:
        a = r.get("bs_asal") or {}
        nilai = _nilai(r)
        kg = r.get("weight_kg")
        items.append({
            "id": r["id"], "nomor": r.get("roll_no", ""), "bentuk": r.get("bentuk") or "roll",
            "product_id": r.get("product_id"), "produk": prod.get(r.get("product_id"), ""),
            "qty": float(r.get("length_remaining") or 0), "unit": r.get("unit", ""),
            "berat_kg": float(kg) if kg is not None else (float(r.get("length_remaining") or 0)
                                                          if r.get("unit") == "kg" else None),
            "warehouse_id": r.get("warehouse_id"), "gudang": gud.get(r.get("warehouse_id"), ""),
            "owner_entity_id": r.get("owner_entity_id"), "pt": pt.get(r.get("owner_entity_id"), ""),
            "status": r.get("status"), "keadaan": keadaan_roll(r),
            "bernilai": bool(nilai > 0 and not r.get("bs_nilai") and (r.get("bs_po") or {}).get("keputusan") != "klaim"
                             and not r.get("bs_hapus_id")),   # BSK-T10 — sama dengan `saringan_bs_bernilai`
            "nilai": nilai if lihat_nilai else None,
            "asal": {"sumber": a.get("sumber", ""), "label": label.get(a.get("sumber"), ""),
                     "ref_type": a.get("ref_type", ""), "ref_id": a.get("ref_id", ""),
                     "ref_number": a.get("ref_number", "")},
            "umur_hari": _umur(r, hari_ini), "rfid": bool(r.get("rfid_tag_id"))})
    return envelope(items, total, page, page_size)
