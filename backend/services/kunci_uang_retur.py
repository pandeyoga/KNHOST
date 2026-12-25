"""G6-C — uang satu retur jual dikerjakan di bawah kunci PESANAN asalnya (`kunci_pesanan`).

Dua retur dari satu pesanan memotong sisa tagihan yang sama. Kunci di dokumen retur saja tidak cukup: keduanya membaca sisa
tagihan yang sama, lalu yang kedua memotong lebih banyak dari yang tersisa. Karena itu semua pintu uang retur (proses,
lengkapi, pembalikan, cara baru maupun lama) memakai `uang_retur_terkunci`; retur, sisa tagihan, rencana, nota, refund,
dan saldonya dibaca serta ditulis di dalam satu giliran.

Urutan kunci: pesanan (paling luar) → klaim dokumen retur (beserta niatnya) → saldo pelanggan.

Server mati di tengah: klaim di dokumen retur tertinggal dan menyimpan niatnya (`services/niat.py`). Diteruskan oleh
penyapu, tombol Lanjutkan, atau orangnya menekan tombol yang sama lagi (`klaim_uang`).
"""
import functools
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, Iterable, List, Optional

from fastapi import HTTPException

from db import db
from services import pegangan
from services.kunci_pesanan import dipegang
from services.pesanan_tuntas import kunci_pesanan   # G6-B — koreksi harga yang terhenti dituntaskan dulu

AKSI = "proses uang retur"
COLL = "sales_returns"


def uang_retur_terkunci(fn):
    """`fn(return_id, …)` berjalan sesudah pesanan asal retur itu dipegang. Hanya nomor pesanannya yang dibaca di luar
    kunci (tidak pernah berubah); isi retur dibaca `fn` sendiri di dalamnya."""
    @functools.wraps(fn)
    async def jalan(return_id: str, *args, **kwargs):
        ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0, "order_id": 1}) or {}
        async with kunci_pesanan(ret.get("order_id") or "", AKSI):
            hasil = await fn(return_id, *args, **kwargs)
            from services.koreksi_sesudah_retur import susulkan_aman   # G6-B — retur batal: koreksi harganya menyusul
            await susulkan_aman(ret.get("order_id") or "")
            return hasil
    return jalan


def terputus(ret: Dict[str, Any], aksi: Iterable[str]) -> bool:
    """Kunci yang menempel di retur ini milik salah satu `aksi` dan prosesnya sudah mati. Semua proses uang retur wajib
    memegang kunci pesanan asalnya selama bekerja; bila kunci itu sedang KITA pegang, pemilik klaimnya sudah tidak ada."""
    from services.atomic_claim import LOCK, terhenti
    kunci = ret.get(LOCK) or {}
    return kunci.get("action") in tuple(aksi) and (dipegang(ret.get("order_id") or "") or terhenti(kunci))


async def klaim_uang(return_id: str, aksi: str, *, niat: Dict[str, Any], actor: str, penerus_dari: Iterable[str] = (),
                     precondition: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Klaim dokumen retur dengan niatnya. Klaim tinggalan proses mati yang aksinya ada di `penerus_dari` (bawaan: aksi yang
    sama) diganti di tempat, jadi tidak ada sela tanpa kunci; selain itu `atomic_claim.claim` biasa (409 bila terkunci)."""
    from services import atomic_claim as saga
    ret = await db[COLL].find_one({"id": return_id}, {"_id": 0, "id": 1, "order_id": 1, saga.LOCK: 1}) or {}
    if terputus(ret, penerus_dari or (aksi,)):
        lama = ret[saga.LOCK]
        doc = await db[COLL].find_one_and_update(
            {"id": return_id, f"{saga.LOCK}.token": lama.get("token"), **(precondition or {})},
            {"$set": {saga.LOCK: {**saga.kunci_baru(aksi, actor, niat), "sejak": lama.get("sejak") or lama.get("started_at")}}},
            projection={"_id": 0}, return_document=True)
        if doc:
            pegangan.pegang_kunci(COLL, doc)
            return doc
    return await saga.claim(COLL, return_id, aksi, precondition=precondition, actor=actor, niat=niat)


@asynccontextmanager
async def kas_retur_ditahan(return_id: str, ref_ids: List[str], token: str) -> AsyncIterator[List[str]]:
    """P1-F — jurnal retur (`ref_ids`) dibalik di dalam blok ini, kas pengembalian uangnya ditahan sejak sebelumnya
    (`kas_void_klaim.selama_dibalik`). Kasnya sudah dicocokkan dengan mutasi bank → klaim returnya dilepas, 409, tidak ada yang
    berubah; pembatalan yang diteruskan dan jurnalnya sudah terbalik tetap memegang klaimnya."""
    from services import atomic_claim as saga
    from services import kas_void_klaim as kvk
    try:
        async with kvk.selama_dibalik("sales_return", ref_ids, pemilik=return_id, dokumen=COLL) as kas:
            yield kas
    except kvk.KasTidakDibatalkan as exc:
        if not exc.terlanjur:
            await saga.release(COLL, return_id, token)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
