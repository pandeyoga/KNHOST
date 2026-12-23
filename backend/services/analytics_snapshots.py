"""Tanya KN F5 — snapshot harian stok & piutang (23.55 WIB) → posisi `as_of` masa lalu di mesin analitik."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from db import db
from services import analytics_catalog as cat
from services.analytics_time import now_wib

_STOCK_KEYS = ("owner_entity_id", "warehouse_id", "product_id", "grade", "dye_lot", "unit", "fabric_type", "line_code")


async def snapshot_stock(day: str) -> int:
    rem = {"$ifNull": ["$length_remaining", 0]}
    # G3 D4-AI-05 — roll `available` dengan length_reserved (reservasi panjang) dipecah: bagian ter-reservasi
    # masuk reserved, sisanya available (sebelumnya seluruh panjang dihitung available).
    lres = {"$min": [rem, {"$ifNull": ["$length_reserved", 0]}]}
    pipe = [{"$match": {"status": {"$in": list(cat.PHYSICAL_ROLL_STATUSES)}}},
            {"$group": {"_id": {k: f"${k}" for k in _STOCK_KEYS}, "qty": {"$sum": rem}, "rolls": {"$sum": 1},
                        "value": {"$sum": {"$multiply": [rem, {"$ifNull": ["$unit_cost", 0]}]}},
                        "avail": {"$sum": {"$cond": [{"$eq": ["$status", "available"]}, {"$subtract": [rem, lres]}, 0]}},
                        "reserved": {"$sum": {"$cond": [{"$in": ["$status", list(cat.RESERVED_ROLL_STATUSES)]}, rem,
                                                         {"$cond": [{"$eq": ["$status", "available"]}, lres, 0]}]}}}}]
    rows = [{"date": day, **{k: r["_id"].get(k) or "" for k in _STOCK_KEYS},
             **{k: r[k] for k in ("qty", "rolls", "value", "avail", "reserved")}}
            async for r in db.inventory_rolls.aggregate(pipe)]
    await db.fact_stock_daily.delete_many({"date": day})
    if rows:
        await db.fact_stock_daily.insert_many(rows)
    return len(rows)


async def baris_piutang(entity_id: str) -> List[Dict[str, Any]]:
    """PLG-AKHIR (R-T14d, KP-6) — SATU pembantu baris piutang Tanya KN (`fact_ar_daily` dan `_src_ar` jalur langsung):
    per (pelanggan, SALES, kelompok umur) dari piutang PER PESANAN (`ar_aging_service.piutang_per_pesanan`, `kelompok`:
    pemuat, rumus, dan batas kolom `aging_report`) dibagi porsi atribusi pesanan (`atribusi_sales.bagi_porsi`, sama
    dengan KPI). `sales_id` = pemilik angka pesanan (potret / rantai bertanggal), bukan pemegang toko kini; tanpa
    atribusi → "" (Tanpa sales). Σ semua sales per (pelanggan, kelompok) = kolom umur pelanggan di `aging_report`."""
    from core_utils import from_cents
    from services.ar_aging_service import BUCKET_KEYS, piutang_per_pesanan
    from services.atribusi_sales import bagi_porsi
    sen: Dict[Tuple[str, str, str], int] = {}
    for r in await piutang_per_pesanan(entity_id, kelompok=True):
        atr = r.get("atribusi") or [("", 1.0)]
        for b in BUCKET_KEYS:
            for sid, bagian in bagi_porsi(int(r["kelompok"].get(b) or 0), atr).items():
                kunci = (r["customer_id"], sid, b)
                sen[kunci] = sen.get(kunci, 0) + bagian
    return [{"entity_id": entity_id, "customer_id": cid, "sales_id": sid, "aging_bucket": b,
             "ar_outstanding": from_cents(v), "ar_overdue": from_cents(v) if b != "current" else 0.0}
            for (cid, sid, b), v in sen.items() if v]


async def snapshot_ar(day: str) -> int:
    """Potret piutang harian per (PT, pelanggan, sales, kelompok umur) — `baris_piutang`. PLG-AKHIR: potret sebelum
    perubahan ini (sales = pemegang toko kini, dari `aging_report`) TIDAK diisi ulang."""
    from services.entity_context_service import all_active_entity_ids
    rows = []
    for ent in await all_active_entity_ids():
        rows += [{"date": day, **r} for r in await baris_piutang(ent)]
    await db.fact_ar_daily.delete_many({"date": day})
    if rows:
        await db.fact_ar_daily.insert_many(rows)
    return len(rows)


async def job_snapshot_daily() -> Dict[str, Any]:
    day = now_wib().date().isoformat()
    for coll in ("fact_stock_daily", "fact_ar_daily"):
        await db[coll].create_index([("date", 1), ("entity_id" if coll == "fact_ar_daily" else "owner_entity_id", 1)])
    s, a = await snapshot_stock(day), await snapshot_ar(day)
    return {"scanned": s + a, "created": s + a, "detail": f"Snapshot {day}: {s} baris stok, {a} baris piutang"}


async def snapshot_for(coll: str, date_to) -> Optional[str]:
    """Tanggal snapshot terakhir ≤ `date_to` bila periode sudah lewat (sebelum hari ini WIB); selain itu None."""
    if date_to >= now_wib().date():
        return None
    doc = await db[coll].find_one({"date": {"$lte": date_to.isoformat()}}, {"_id": 0, "date": 1}, sort=[("date", -1)])
    return doc["date"] if doc else None


async def status() -> Dict[str, Any]:
    out = {}
    for coll in ("fact_stock_daily", "fact_ar_daily"):
        last = await db[coll].find_one({}, {"_id": 0, "date": 1}, sort=[("date", -1)])
        out[coll] = {"last_date": (last or {}).get("date"), "days": len(await db[coll].distinct("date"))}
    return out
