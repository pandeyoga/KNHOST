"""Penjaga batas baca (G5-D, PP-05) — satu aturan untuk semua `to_list(n)`: yang menghitung atau memutus membaca SEMUA baris.

Ratusan tempat membaca `find(...).to_list(500)`. Di data kecil itu "semua"; di data besar baris ke-501 hilang tanpa tanda, lalu
100 roll lolos dari pemeriksaan atau saldo antar-PT berhenti bertambah. Arti `to_list(n)` kini ditetapkan di sini, sekali:

| Yang ditulis | Artinya |
|---|---|
| `find(q).to_list(n)` tanpa urutan dan tanpa `.limit()` | SEMUA barisnya; `n` hanya perkiraan. Tidak ada urutan berarti tidak ada "n yang pertama", jadi memotongnya selalu salah. Diteruskan sampai habis |
| `find(q).to_list(None)` | Semua barisnya (bentuk yang dianjurkan) |
| `await lengkap(kursor, batas, "Buku bank")` | Semua, atau berhenti dengan pesan bila lewat `batas` |
| `find(q).sort(...).to_list(n)` | Daftar untuk dilihat: `n` baris teratas. Terpotong → jawabannya menyebut "n dari M" (kepala `X-Data-Terpotong`) |
| `find(q).limit(n).to_list(n)` | Memang sekian baris: satu halaman, contoh, "20 terbaru" |

Bacaan "semua" berhenti dengan pesan di `PAGAR` baris, supaya satu kueri tidak menghabiskan memori server. Hitungan atas data
sebesar itu dijumlah di database, atau dibaca per kelompok (`services.muat_data.per_kelompok`).
Daftar berurutan yang DIPAKAI MENGHITUNG tidak bisa dikenali saat berjalan; itu dijaga `scripts/guardrails/verify_bacaan_lengkap.py`.

Dipasang `db.py` pada pembaca MongoDB. Ukuran kirimannya disamakan dengan yang diminta: tanpa itu server menyiapkan ribuan dokumen
yang tidak diambil.
"""
from __future__ import annotations

import asyncio
import logging
import sys
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

logger = logging.getLogger("batas_baca")
KEPALA = "X-Data-Terpotong"
_AKAR = str(Path(__file__).resolve().parent)
_SENDIRI = str(Path(__file__).resolve())
CALON = 10          # `to_list(5)` tanpa urutan = beberapa calon (mis. memeriksa ada tidaknya kembaran), bukan "semua"
SEDIKIT = 50        # daftar berurutan sependek ini memang cuplikan ("8 terbaru"): terpotongnya tidak ditandai
KIRIMAN = 5_000     # baris sekali kirim saat bacaan "semua" diteruskan melewati perkiraannya
PAGAR = 100_000     # bacaan "semua" di atas ini berhenti dengan pesan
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


def tersentuh(tempat: str, koleksi: str, batas: int, jumlah: Optional[int] = None) -> None:
    """Catat satu daftar yang terpotong: penanda permintaan ini (berapa dari berapa) + log."""
    kini = _catatan.get()
    if kini is not None:
        kini.append(f"{batas}/{jumlah}" if jumlah else "1")
    _log(tempat, "Bacaan terpotong: %s hanya membaca %s baris pertama dari %s", tempat, batas, koleksi)


def _log(tempat: str, pesan: str, *isi: Any) -> None:
    detik = time.monotonic()
    if detik - _terakhir.get(tempat, -JEDA_LOG) >= JEDA_LOG:
        _terakhir[tempat] = detik
        logger.warning(pesan, *isi)


def _terlalu_banyak(apa: str, batas: int) -> HTTPException:
    angka = f"{batas:,}".replace(",", ".")
    return HTTPException(status_code=422, detail=(
        f"{apa} memuat lebih dari {angka} baris, jadi hitungannya dihentikan supaya angkanya tidak keliru. "
        "Persempit tanggalnya atau pilih satu PT."))


def _sifat(kursor: Any) -> Tuple[bool, bool]:
    """(tanpa urutan & tanpa `.limit()` = "semua", bisa dihitung jumlahnya). Kursor agregasi tidak menyimpan urutannya → (False, False)."""
    isi = getattr(kursor.delegate, "__dict__", None) or {}
    if "_Cursor__spec" not in isi:
        return False, False
    return not isi.get("_Cursor__ordering") and not isi.get("_Cursor__limit"), not isi.get("_Cursor__limit")


async def _jumlah(kursor: Any) -> Optional[int]:
    """Banyaknya baris yang cocok, untuk kalimat "n dari M". Tidak terjawab dalam 2 detik → None (penandanya tetap ada)."""
    try:
        return await kursor.collection.count_documents(kursor.delegate.__dict__["_Cursor__spec"] or {}, maxTimeMS=2000)
    except Exception:  # noqa: BLE001 — hanya untuk kalimatnya
        return None


async def _baca(kursor: Any, asli: Any, n: int, tempat: str) -> List[Dict[str, Any]]:
    hasil = await asli(kursor, n)
    if len(hasil) < n or not kursor.alive:
        return hasil
    koleksi = getattr(kursor.collection, "name", "?")
    semua, terhitung = _sifat(kursor)
    if not semua:
        ada = _catatan.get() is not None and terhitung
        tersentuh(tempat, koleksi, n, await _jumlah(kursor) if ada else None)
        return hasil
    # Kiriman berikutnya dibesarkan: dengan ukuran perkiraannya (`to_list(20)`), 20.000 baris berarti seribu kali bolak-balik ke basis data.
    # Kursor yang sudah berjalan menolak `batch_size()`, padahal ukuran itu dibaca lagi di setiap permintaan lanjutannya.
    kursor.delegate.__dict__["_Cursor__batch_size"] = max(KIRIMAN, n)
    hasil += await asli(kursor, max(PAGAR - n, 0) + 1)
    if len(hasil) > max(PAGAR, n):
        logger.error("Bacaan dihentikan: %s melewati %s baris dari %s", tempat, PAGAR, koleksi)
        raise _terlalu_banyak("Data yang dihitung", PAGAR)
    _log(tempat, "Bacaan %s melewati perkiraannya (%s baris) dan diteruskan sampai lengkap: %s baris dari %s", tempat, n, len(hasil), koleksi)
    return hasil


def pasang() -> None:
    """Pasang aturan di atas pada kursor Motor (sekali per proses)."""
    from motor.core import AgnosticBaseCursor
    if getattr(AgnosticBaseCursor, "_penjaga_batas", False):
        return
    asli = AgnosticBaseCursor.to_list

    def to_list(self, length):
        if not length or length <= (CALON if _sifat(self)[0] else SEDIKIT):
            return asli(self, length)
        try:
            if not self.started:
                # n+1: kelebihan satu baris itulah tanda "masih ada"; tanpa ini server menyiapkan sampai 16 MB sekali kirim.
                self.delegate.batch_size(length + 1)
        except Exception:  # noqa: BLE001 — jenis kursor tanpa ukuran kiriman (perintah): baca seperti biasa
            pass
        return asyncio.ensure_future(_baca(self, asli, length, _tempat()))

    AgnosticBaseCursor.to_list = to_list
    AgnosticBaseCursor._penjaga_batas = True


async def lengkap(kursor: Any, batas: int, apa: str) -> List[Dict[str, Any]]:
    """Semua baris, atau berhenti dengan pesan bila lebih dari `batas` — untuk pembaca yang menjumlah."""
    out: List[Dict[str, Any]] = []
    async for d in kursor:
        if len(out) >= batas:
            raise _terlalu_banyak(apa, batas)
        out.append(d)
    return out


def _isi_kepala(kini: List[str]) -> bytes:
    return (kini[0] if len(set(kini)) == 1 else "1").encode()


class PenandaTerpotong:
    """Lapisan ASGI: jawaban yang memakai daftar terpotong diberi kepala `X-Data-Terpotong`: `500/1234` (500 dari 1.234 baris) bila
    hanya satu daftarnya yang terpotong dan jumlahnya diketahui, selain itu `1`."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        kini: List[str] = []
        tanda = _catatan.set(kini)

        async def kirim(pesan):
            if pesan["type"] == "http.response.start" and kini:
                pesan = {**pesan, "headers": [*pesan.get("headers", []), (KEPALA.lower().encode(), _isi_kepala(kini))]}
            await send(pesan)
        try:
            await self.app(scope, receive, kirim)
        finally:
            _catatan.reset(tanda)
