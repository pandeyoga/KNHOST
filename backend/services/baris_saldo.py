"""P2-B — baris saldo stok: satu baris per barang × gudang × PT.

Saldo hanya turunan roll (`roll_service.rebuild_balance`), jadi baris dobel tidak menghapus barang, tetapi semua layar yang
menjumlahkan saldo menampilkan stok dua kali, dan hitung ulang berikutnya hanya membetulkan salah satunya. Tidak ada indeks unik
baru (data lama bisa sudah dobel). Sebagai gantinya:

* baris lahir dengan `_id` tetap dari barang + gudang + PT; proses yang kalah melahirkannya mengulang dan memakai baris pemenang;
* baris dobel disatukan setiap kali segmennya dihitung ulang, dan sekali saat aplikasi menyala (`satukan_saldo_dobel`).
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core_utils import new_id
from db import db

logger = logging.getLogger(__name__)
ULANG = 5


async def tiket(seg: Dict[str, Any]) -> Dict[str, Any]:
    """Nomor antre hitung ulang (GN-13) pada satu-satunya baris segmen ini; barisnya dilahirkan bila belum ada."""
    tetap = "bal_{product_id}_{warehouse_id}_{owner_entity_id}".format(**seg)
    for i in range(ULANG):
        lahir = {"_id": tetap, "id": tetap} if i < ULANG - 1 else {"id": new_id("bal")}   # id-nya dipakai baris segmen lain (data dipindah tangan)
        try:
            tk = await db.inventory_balances.find_one_and_update(
                seg, {"$inc": {"rebuild_ticket": 1}, "$setOnInsert": lahir},
                upsert=True, projection={"_id": 0, "rebuild_ticket": 1, "available_qty": 1}, return_document=ReturnDocument.AFTER)
        except DuplicateKeyError:   # proses lain baru saja melahirkan baris yang sama
            continue
        if not await _satukan(seg):
            return tk
        # nomor antre tadi mungkin milik baris yang baru dihapus: ambil lagi di baris yang tersisa
    raise RuntimeError(f"Baris saldo {tetap} tidak bisa disiapkan.")


async def _satukan(seg: Dict[str, Any]) -> int:
    """Hapus baris kembar segmen ini. Semua proses memilih baris yang sama, dan nomor antrenya naik di atas semua kembarannya,
    supaya hitungan dari kembaran tidak menimpa hitungan yang lebih baru."""
    baris = await db.inventory_balances.find(seg, {"rebuild_ticket": 1}).to_list(None)
    if len(baris) < 2:
        return 0
    baris.sort(key=lambda b: str(b["_id"]))
    await db.inventory_balances.update_one({"_id": baris[0]["_id"]}, {"$max": {"rebuild_ticket": max(int(b.get("rebuild_ticket") or 0) for b in baris)}})
    n = (await db.inventory_balances.delete_many({"_id": {"$in": [b["_id"] for b in baris[1:]]}})).deleted_count
    logger.warning("[baris_saldo] %d baris dobel disatukan: %s", len(baris) - 1, seg)
    return n or 1


async def satukan_saldo_dobel() -> int:
    """Sekali saat aplikasi menyala: segmen yang barisnya dobel dihitung ulang dari rollnya. → jumlah segmen yang disatukan.

    Saldo lama tanpa satu roll pun tidak bisa dihitung ulang, jadi tidak dinolkan: bila hanya satu baris yang berisi, baris itu yang
    tinggal; bila angkanya berbeda-beda, dibiarkan dan dicatat (tidak ditebak)."""
    from services.roll_service import rebuild_balance
    kunci = ("product_id", "warehouse_id", "owner_entity_id")
    dobel = await db.inventory_balances.aggregate([
        {"$group": {"_id": {k: f"${k}" for k in kunci}, "n": {"$sum": 1}}}, {"$match": {"n": {"$gt": 1}}}]).to_list(None)
    beres = 0
    for d in dobel:
        seg = {k: d["_id"].get(k) for k in kunci}
        if await db.inventory_rolls.find_one(seg, {"_id": 1}):
            await rebuild_balance(*seg.values())
        else:
            baris = await db.inventory_balances.find(seg).to_list(None)
            isi = [b for b in baris if any(float(b.get(k) or 0) for k in b if k.endswith("_qty"))] or baris[:1]
            if len(isi) > 1:
                logger.error("[baris_saldo] saldo dobel tanpa roll, angkanya berbeda, tidak disentuh: %s", seg)
                continue
            await db.inventory_balances.delete_many({"_id": {"$in": [b["_id"] for b in baris if b["_id"] != isi[0]["_id"]]}})
        beres += 1
    return beres
