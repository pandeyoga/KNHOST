"""G7-T — saldo gudang dan lot yang tertinggal karena prosesnya putus.

Setiap alur stok menulis ROLL dulu, lalu menghitung ulang turunannya (`rebuild_balance`: saldo segmen, lalu lot). Proses yang
mati atau beku di antara keduanya meninggalkan turunan lama, dan pelanjutnya tidak menghitung lagi karena rollnya sudah
beres. Akibatnya barang yang sudah bebas tetap terbaca dipesan sampai ada gerakan berikutnya di gudang itu.

Maka setiap pengambilalihan (`atomic_claim`, `niat`, `doc_posting_claim`) dan pelepasan kunci oleh Admin mencocokkan lebih
dulu, di satu tempat ini: hanya barang yang tersentuh sejak proses pertama mulai, dan hanya yang benar berbeda yang ditulis.
Selisih lama pada barang lain tidak disentuh; itu urusan pemeriksa data. Proses biasa tidak pernah lewat sini.

PP-06 — pekerjaan yang hanya satu tulisan (tahan, lepas, hapus BS) tidak punya kunci atau niat, jadi tidak ada yang mengambil alihnya. Penyapu
berkala (`sapu`) mencocokkan barang yang rollnya tersentuh sejak putaran sebelumnya, juga putaran sebelum servernya mati.
"""
from __future__ import annotations

import collections
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from db import db

logger = logging.getLogger(__name__)
PUTARAN, PUTARAN_MENIT, TERJAUH_HARI = "saga_lock_watch", 15, 7   # penyapunya jalan tiap 10 menit
EPS = 0.02   # saldo dibulatkan dua desimal per ember
Segmen = Tuple[str, str, str]


async def sapu() -> int:
    """Dipanggil `niat.sapu`, saat server menyala dan tiap putaran penyapu. Mulai dari putaran terakhir yang selesai, mundur `PUTARAN_MENIT` supaya
    yang tertulis selagi putaran itu berjalan ikut. → jumlah saldo dan lot yang dibetulkan."""
    kini = datetime.now(timezone.utc)
    batas = (kini - timedelta(days=TERJAUH_HARI)).isoformat()
    lalu = await db.sys_scheduler_runs.find_one({"job_id": PUTARAN, "status": "success", "started_at": {"$gt": batas}}, {"_id": 0, "started_at": 1},
                                                sort=[("started_at", -1)])
    sejak = (datetime.fromisoformat(lalu["started_at"]) - timedelta(minutes=PUTARAN_MENIT)).isoformat() if lalu else batas
    return await cocokkan(max(sejak, batas))


async def cocokkan(sejak: Optional[str]) -> int:
    """Hitung ulang saldo dan lot yang tertinggal sejak `sejak`. → jumlah yang dibetulkan. Tidak pernah menggagalkan pelanjut."""
    if not sejak:
        return 0
    try:
        return await _cocokkan(str(sejak))
    except Exception as exc:  # noqa: BLE001 — dokumennya tetap diteruskan; saldo dihitung lagi pada gerakan berikutnya
        logger.error("[saldo_tertinggal] gagal dicocokkan: %s", exc)
        return 0


async def _cocokkan(sejak: str) -> int:
    from services import lot_service
    from services.roll_service import rebuild_balance
    baru = {"updated_at": {"$gte": sejak}}
    produk = {p for p in [*await db.inventory_rolls.distinct("product_id", baru),
                          *await db.inventory_movements.distinct("product_id", {"timestamp": {"$gte": sejak}})] if p}
    if not produk:
        return 0
    beda = await segmen_beda(sorted(produk))
    for p, w, o in beda:
        await rebuild_balance(p, w, o)
    lot = {x for x in await db.inventory_rolls.distinct("lot_id", baru) if x}
    lot = set(await lot_service.lot_tidak_cocok(sorted(lot))) if lot else lot
    await lot_service.recompute_many(sorted(lot))
    if beda or lot:
        logger.warning("[saldo_tertinggal] %d saldo dan %d lot dihitung ulang sesudah proses terputus", len(beda), len(lot))
    return len(beda) + len(lot)


async def segmen_beda(produk: List[str]) -> List[Segmen]:
    """Segmen (barang, gudang, PT) yang saldonya tidak sama dengan rollnya; pembagian embernya = `rebuild_balance`."""
    from services.roll_service import (ALL_BUCKETS, OFFSITE_OWNED_STATUS_TO_BUCKET, PHYSICAL_STATUS_TO_BUCKET,
                                       TRANSIT_STATUS_TO_BUCKET)
    ember = {**OFFSITE_OWNED_STATUS_TO_BUCKET, **TRANSIT_STATUS_TO_BUCKET, **PHYSICAL_STATUS_TO_BUCKET}
    jumlah: Dict[Segmen, Dict[str, float]] = collections.defaultdict(lambda: collections.defaultdict(float))
    async for r in db.inventory_rolls.find(
            {"product_id": {"$in": produk}, "status": {"$in": list(ember)}},
            {"_id": 0, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1, "status": 1, "length_remaining": 1,
             "length_reserved": 1, "length_reservations": 1, "active_movement.id": 1}):
        isi, sisa = jumlah[_segmen(r)], float(r.get("length_remaining") or 0)
        e = ember[r["status"]]
        if e == "available_qty" and (r.get("active_movement") or {}).get("id"):
            e = "hold_qty"
        if e == "available_qty" and float(r.get("length_reserved") or 0) > 0 and sisa > 0:
            for x in r.get("length_reservations") or []:
                q = float(x.get("qty") or 0)
                isi[PHYSICAL_STATUS_TO_BUCKET.get(x.get("status") or "reserved", "reserved_qty")] += q
                sisa -= q
        isi[e] += sisa
    saldo = {_segmen(b): b async for b in db.inventory_balances.find({"product_id": {"$in": produk}}, {
        "_id": 0, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1, **{e: 1 for e in ALL_BUCKETS}})}
    return sorted(s for s in {*jumlah, *saldo} if all(s) and any(
        abs(jumlah.get(s, {}).get(e, 0.0) - float(saldo.get(s, {}).get(e) or 0)) > EPS for e in ALL_BUCKETS))


def _segmen(d: Dict[str, Any]) -> Segmen:
    return d.get("product_id") or "", d.get("warehouse_id") or "", d.get("owner_entity_id") or ""
