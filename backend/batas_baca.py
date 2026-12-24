"""Penjaga batas baca (G5-D) — bacaan yang terpotong tidak boleh diam-diam dipakai seolah-olah lengkap.

Ratusan tempat membaca `find(...).to_list(500)`. Di data kecil itu "semua"; di data besar baris ke-501 hilang tanpa tanda,
lalu ikut dijumlah menjadi angka yang salah. Modul ini memasang satu penjaga di pembaca MongoDB (dipanggil `db.py`):

1. `to_list(n)` yang berhenti di n PADAHAL masih ada baris berikutnya → dicatat di log beserta tempatnya, dan jawaban
   permintaannya diberi kepala `X-Data-Terpotong` (layar menampilkan peringatan, `apiClient.js`).
   Tidak dihitung: `to_list(None)`, kueri yang memang meminta sekian baris lewat `.limit(n)` (halaman daftar, "100 terbaru"),
   dan n ≤ `SEDIKIT`: tidak ada kode yang meminta "semua" dengan angka sekecil itu, itu selalu "8 terbaru" atau satu dokumen.
2. Server tidak lagi menyiapkan ribuan dokumen yang tidak diambil: ukuran kirimannya disamakan dengan yang diminta.
3. `lengkap(kursor, batas, apa)` untuk pembaca yang MENJUMLAH di memori: lewat batas = berhenti dengan pesan, bukan angka
   yang kurang. (Hitungan atas seluruh data tanpa menahannya di memori: `services.muat_data.per_kelompok`.)
"""
from __future__ import annotations

import logging
import sys
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

logger = logging.getLogger("batas_baca")
KEPALA = "X-Data-Terpotong"
_AKAR = str(Path(__file__).resolve().parent)
_SENDIRI = str(Path(__file__).resolve())
SEDIKIT = 50
JEDA_LOG = 3600.0   # detik; satu tempat dicatat paling banyak sekali per jam
_catatan: ContextVar[Optional[List[str]]] = ContextVar("batas_baca", default=None)
_terakhir: Dict[str, float] = {}


def _tempat() -> str:
    """Berkas:baris kode aplikasi yang membaca (bingkai pertama di folder backend, bukan pustaka)."""
    f = sys._getframe(1)
    while f is not None:
        nama = f.f_code.co_filename
        if nama.startswith(_AKAR) and nama != _SENDIRI:
            return f"{nama[len(_AKAR) + 1:]}:{f.f_lineno}"
        f = f.f_back
    return "?"


def tersentuh(tempat: str, koleksi: str, batas: int) -> None:
    """Catat satu bacaan yang terpotong: penanda permintaan ini + log."""
    kini = _catatan.get()
    if kini is not None:
        kini.append(f"{koleksi}:{batas}")
    detik = time.monotonic()
    if detik - _terakhir.get(tempat, -JEDA_LOG) >= JEDA_LOG:
        _terakhir[tempat] = detik
        logger.warning("Bacaan terpotong: %s hanya membaca %s baris pertama dari %s", tempat, batas, koleksi)


def pasang() -> None:
    """Pasang penjaga pada kursor Motor (sekali per proses)."""
    from motor.core import AgnosticBaseCursor
    if getattr(AgnosticBaseCursor, "_penjaga_batas", False):
        return
    asli = AgnosticBaseCursor.to_list

    def to_list(self, length):
        if not length or length <= SEDIKIT:
            return asli(self, length)
        try:
            if not self.started:
                # n+1: kelebihan satu baris itulah tanda "masih ada"; tanpa ini server menyiapkan sampai 16 MB sekali kirim.
                self.delegate.batch_size(length + 1)
        except Exception:  # noqa: BLE001 — jenis kursor tanpa ukuran kiriman (perintah): baca seperti biasa
            pass
        tempat = _tempat()
        hasil = asli(self, length)

        def periksa(f):
            if not f.cancelled() and f.exception() is None and len(f.result()) >= length and self.alive:
                tersentuh(tempat, getattr(self.collection, "name", "?"), length)
        hasil.add_done_callback(periksa)
        return hasil

    AgnosticBaseCursor.to_list = to_list
    AgnosticBaseCursor._penjaga_batas = True


async def lengkap(kursor: Any, batas: int, apa: str) -> List[Dict[str, Any]]:
    """Semua baris, atau berhenti dengan pesan bila lebih dari `batas` — untuk pembaca yang menjumlah."""
    out: List[Dict[str, Any]] = []
    async for d in kursor:
        if len(out) >= batas:
            angka = f"{batas:,}".replace(",", ".")
            raise HTTPException(status_code=422, detail=(
                f"{apa} memuat lebih dari {angka} baris, jadi hitungannya dihentikan supaya angkanya tidak keliru. "
                "Persempit tanggalnya atau pilih satu PT."))
        out.append(d)
    return out


class PenandaTerpotong:
    """Lapisan ASGI: jawaban yang memakai bacaan terpotong diberi kepala `X-Data-Terpotong: 1`."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        kini: List[str] = []
        tanda = _catatan.set(kini)

        async def kirim(pesan):
            if pesan["type"] == "http.response.start" and kini:
                pesan = {**pesan, "headers": [*pesan.get("headers", []), (KEPALA.lower().encode(), b"1")]}
            await send(pesan)
        try:
            await self.app(scope, receive, kirim)
        finally:
            _catatan.reset(tanda)
