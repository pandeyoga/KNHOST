"""Satu kunci pendek untuk semua yang mengubah nilai, barang, faktur, atau uang SATU pesanan.

Sebabnya: satu pesanan dulu dijaga tiga kunci yang tidak saling melihat (klaim saga di `sales_orders`, `credit_note_lock`,
`return_create_locks`), sedangkan faktur, uang masuk, dan pindai roll tidak melihat satu pun. Dua orang yang bekerja di
pesanan yang sama bisa sama-sama membaca angka lama lalu saling menimpa.

Pakai:
    async with kunci_pesanan(order_id, "terbit faktur"):
        order = await db.sales_orders.find_one(...)      # SELALU baca ulang di dalam kunci
        ...

* Penunggu menunggu sampai `tunggu` detik, lalu 409 `SAGA_IN_PROGRESS` (jawaban sementara: antrean HP mencoba lagi sendiri).
* Boleh bersarang: fungsi di dalam yang meminta pesanan yang sama langsung lanjut, juga di dalam `asyncio.gather`.
  Pekerjaan belakang yang masih berjalan sesudah bloknya selesai dianggap tidak memegang lagi dan harus meminta sendiri.
* Beberapa pesanan sekaligus (satu uang masuk untuk banyak pesanan) → kirim semuanya dalam satu panggilan; urutannya
  dirapikan di sini supaya dua orang tidak saling menunggu.
* URUTAN: kunci ini SELALU diambil lebih dulu, baru klaim saga (`atomic_claim`) dan niatnya, dan dilepas paling akhir.
  Tidak boleh memegang klaim saga satu dokumen lalu menunggu kunci pesanan: dua orang bisa saling menunggu. Pelanjut
  proses terhenti (`services/niat.py`) mengambil kunci pesanan yang sama sebelum melanjutkan.
* Kunci diperpanjang selama pemiliknya hidup dan lepas sendiri `UMUR` detik sesudah servernya mati. Pemulihan pekerjaan
  yang putus di tengah tetap urusan klaim saga; kunci ini hanya memastikan satu orang pada satu waktu.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, Optional, Union

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, now_iso
from db import db

logger = logging.getLogger(__name__)

KOLEKSI = "order_work_locks"
UMUR = 60          # detik; lebih lama dari jeda perpanjangan supaya server yang lambat tidak kehilangan kuncinya
PERPANJANG = 15
TUNGGU = 8.0
JEDA = 0.1


class _Pegangan:
    """Pesanan yang dipegang satu blok. `aktif` padam saat blok selesai, jadi tugas belakang yang menyalin konteks ini
    tidak terus mengira memegang."""

    def __init__(self, milik: Dict[str, str], luar: Optional["_Pegangan"]):
        self.milik, self.luar, self.aktif = milik, luar, True

    def punya(self, order_id: str) -> bool:
        return (self.aktif and order_id in self.milik) or bool(self.luar and self.luar.punya(order_id))


_dipegang: ContextVar[Optional[_Pegangan]] = ContextVar("kunci_pesanan", default=None)


def _sampai() -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=UMUR)).isoformat()


def dipegang(order_id: str) -> bool:
    """Pemanggil sedang memegang kunci pesanan itu (untuk pemeriksaan di fungsi dalam)."""
    isi = _dipegang.get()
    return bool(isi and isi.punya(order_id))


async def _coba(order_id: str, token: str, aksi: str) -> bool:
    isi = {"token": token, "aksi": aksi, "sejak": now_iso(), "sampai": _sampai()}
    try:
        res = await db[KOLEKSI].update_one({"_id": order_id, "sampai": {"$lt": now_iso()}}, {"$set": isi}, upsert=True)
    except DuplicateKeyError:      # barisnya ada dan belum kedaluwarsa → dipegang orang lain
        return False
    return bool(res.modified_count or res.upserted_id is not None)


async def _ambil(order_id: str, token: str, aksi: str, tunggu: float, sebutan: str) -> None:
    batas = asyncio.get_running_loop().time() + tunggu
    while not await _coba(order_id, token, aksi):
        if asyncio.get_running_loop().time() >= batas:
            lain = await db[KOLEKSI].find_one({"_id": order_id}) or {}
            raise HTTPException(status_code=409, detail={
                "code": "SAGA_IN_PROGRESS",
                "message": f"{sebutan} sedang dikerjakan orang lain ({lain.get('aksi') or 'proses lain'}). "
                           "Tunggu sebentar lalu coba lagi."})
        await asyncio.sleep(JEDA)


async def _jaga(milik: Dict[str, str]) -> None:
    while True:
        await asyncio.sleep(PERPANJANG)
        for oid, token in milik.items():
            try:
                res = await db[KOLEKSI].update_one({"_id": oid, "token": token}, {"$set": {"sampai": _sampai()}})
                if not res.matched_count:
                    logger.error("[kunci_pesanan] kunci pesanan %s sudah berpindah selagi dipakai", oid)
            except Exception as exc:  # noqa: BLE001 — dicoba lagi pada putaran berikutnya; UMUR memberi tiga kesempatan
                logger.warning("[kunci_pesanan] perpanjangan %s gagal: %s", oid, exc)


@asynccontextmanager
async def kunci_pesanan(order_ids: Union[str, Iterable[str]], aksi: str, *, tunggu: Optional[float] = None,
                        sebutan: str = "Pesanan ini"):
    """Pegang satu atau beberapa pesanan selama blok berjalan. `aksi` = kata kerja yang dibaca orang yang menunggu.
    Selain pesanan (saldo awal persediaan satu PT, saldo awal rekening): id berawalan jenisnya, dan `sebutan` mengganti
    kata "Pesanan ini" di kalimat penolakannya."""
    tunggu = TUNGGU if tunggu is None else tunggu
    diminta = [order_ids] if isinstance(order_ids, str) else list(order_ids)
    baru = sorted({o for o in diminta if o and not dipegang(o)})
    if not baru:
        yield
        return
    token = new_id("okl")
    milik: Dict[str, str] = {}
    penjaga = None
    try:
        for oid in baru:
            await _ambil(oid, token, aksi, tunggu, sebutan)
            milik[oid] = token
        penjaga = asyncio.create_task(_jaga(milik))
        pegangan = _Pegangan(milik, _dipegang.get())
        tanda = _dipegang.set(pegangan)
        try:
            yield
        finally:
            pegangan.aktif = False
            _dipegang.reset(tanda)
    finally:
        if penjaga:
            penjaga.cancel()
        if milik:
            await db[KOLEKSI].delete_many({"_id": {"$in": list(milik)}, "token": token})
            await _lanjutkan(milik)


async def _lanjutkan(order_ids: Iterable[str]) -> None:
    """G5-B — barang yang tiba selagi pesanannya dikunci diisikan begitu kuncinya lepas. Tidak pernah menggagalkan aksinya."""
    from services.backorder_service import isi_yang_dilepas
    from services.qc_pesanan import susulkan
    from services.roll_ditolak_pesanan import yang_tertunda
    try:
        await yang_tertunda(order_ids)   # G3-C — roll pesanan ini yang ditolak selagi terkunci
        await isi_yang_dilepas(order_ids)
        await susulkan(order_ids)        # GQ-1 — SPK QC mengikuti roll yang dipegang pesanannya sekarang
    except Exception as exc:  # noqa: BLE001 — job "Barang Pending Siap" mengulang
        logger.warning("[kunci_pesanan] pengisian yang tertunda belum jalan: %s", exc)
