"""Satu pintu pembuatan PDF: `buat(html)` untuk semua dokumen, `buat_kecil(fungsi, …)` untuk cetakan reportlab.

Menata PDF adalah hitungan murni (±12 detik untuk 1.000 baris). Bila dikerjakan di alur utama, server berhenti melayani
semua orang selama itu; di utas, permintaan lain masih terasa berat karena berebut penerjemah Python yang sama. Karena itu
satu proses pekerja (`pdf_pekerja`) yang menatanya, satu PDF sekaligus, menurut urutan datang.

Yang dikirim ke sana hanya HTML jadi. Izin, PT aktif, penyamaran nominal, dan bacaan database selesai lebih dulu di pemanggil.
G5-D — `buat` sendiri menampilkan kode dan nama barang seperti terlihat pencetaknya (`samar_berkas.html_terlihat`) sebelum masuk
antrean, jadi cetakan baru ikut dengan sendirinya: PDF tidak bisa disamarkan sesudah jadi.
Penjaganya: `tests_mem/test_GB_G3-A_p6_cetak_pdf.py` dan `scripts/guardrails/verify_samar_berkas.py`.
"""
from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import HTTPException

from services.pdf_pekerja import BERES, KEPALA_KELUAR, KEPALA_MASUK

logger = logging.getLogger("cetak_pdf")

AKAR = Path(__file__).resolve().parents[1]
PERINTAH = [sys.executable, "-m", "services.pdf_pekerja"]
#: Antre + dibuat (detik). Harus di bawah batas baca gerbang (300 detik, `deploy/Caddyfile`): lewat dari itu sambungannya
#: putus tanpa pesan.
BATAS_TUNGGU = float(os.environ.get("KN_PDF_BATAS_TUNGGU") or 240)
#: Satu PDF saja (detik): dokumen yang macet tidak menahan antrean lebih lama dari ini.
BATAS_BUAT = float(os.environ.get("KN_PDF_BATAS_BUAT") or 180)

PESAN_ANTRE = "Server masih membuat PDF lain, jadi PDF ini belum sempat dibuat. Coba lagi beberapa menit lagi."
PESAN_LAMA = "PDF ini terlalu lama dibuat, jadi dihentikan. Persempit isinya, misalnya rentang tanggalnya, lalu coba lagi."
PESAN_TERHENTI = "PDF belum jadi karena pembuatannya terhenti di server. Coba lagi."


class PdfTertunda(HTTPException):
    """PDF tidak jadi pada waktunya. Diteruskan apa adanya ke pengguna sebagai 503 dengan kalimatnya."""

    def __init__(self, pesan: str):
        super().__init__(status_code=503, detail=pesan)

    def __str__(self) -> str:
        return str(self.detail)


_ANTRE = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pdf")           # satu utas = satu PDF sekaligus, urut datang
_KECIL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pdf_kecil")     # daftar huruf reportlab dipakai bersama
_GEMBOK = threading.Lock()
_proses: Optional[subprocess.Popen] = None


def hentikan() -> None:
    """Matikan proses pekerja (dinyalakan lagi saat PDF berikutnya diminta)."""
    global _proses
    with _GEMBOK:
        p, _proses = _proses, None
    if p:
        p.kill()
        p.wait()
        for f in (p.stdin, p.stdout):
            try:
                f.close()
            except OSError:
                pass


def _nyala() -> subprocess.Popen:
    global _proses
    if _proses and _proses.poll() is None:
        return _proses
    hentikan()
    p = subprocess.Popen(PERINTAH, cwd=AKAR, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    with _GEMBOK:
        _proses = p
    return p


def _kirim(isi: bytes) -> subprocess.Popen:
    for ke in (1, 2):   # proses yang mati saat menganggur baru ketahuan ketika dikirimi: nyalakan yang baru, ulang sekali
        p = _nyala()
        try:
            p.stdin.write(KEPALA_MASUK.pack(len(isi)))
            p.stdin.write(isi)
            p.stdin.flush()
            return p
        except OSError:
            hentikan()
            if ke == 2:
                raise


def _kerjakan(html: str, batas: float) -> bytes:
    """Satu PDF di utas antrean. `batas` = saat pemintanya berhenti menunggu (jam monoton)."""
    sisa = min(BATAS_BUAT, batas - time.monotonic())
    if sisa <= 0:
        raise PdfTertunda(PESAN_ANTRE)
    lewat = threading.Event()

    def _habis():
        lewat.set()
        if _proses:
            _proses.kill()
    jam = threading.Timer(sisa, _habis)
    jam.daemon = True
    jam.start()
    try:
        p = _kirim(html.encode("utf-8"))
        kepala = p.stdout.read(KEPALA_KELUAR.size)
        status, berhenti, n = KEPALA_KELUAR.unpack(kepala)
        isi = p.stdout.read(n)
        if len(isi) < n:
            raise EOFError
    except Exception as exc:  # noqa: BLE001 — jalur ke pekerja putus: habis waktunya, atau prosesnya mati
        hentikan()
        if lewat.is_set():
            logger.warning("[cetak_pdf] dihentikan: lebih dari %.0f detik (%d KB HTML)", sisa, len(html) // 1024)
            raise PdfTertunda(PESAN_LAMA) from None
        logger.error("[cetak_pdf] proses pekerja terhenti: %r (%d KB HTML)", exc, len(html) // 1024)
        raise PdfTertunda(PESAN_TERHENTI) from None
    finally:
        jam.cancel()
        jam.join()   # jam yang terlanjur berbunyi tidak boleh mengenai PDF berikutnya
    if berhenti or lewat.is_set():
        hentikan()
    if status != BERES:
        from services.pdf_engine import TANPA_MESIN
        sebab = isi.decode("utf-8", "replace")
        raise PdfTertunda(sebab) if sebab == TANPA_MESIN else RuntimeError(sebab)
    return isi


def antrekan(html: str, batas: float) -> Future:
    """Masukkan satu PDF ke antrean (`batas` = lihat `_kerjakan`)."""
    return _ANTRE.submit(_kerjakan, html, batas)


async def buat(html: str) -> bytes:
    """PDF dari HTML jadi. `PdfTertunda` (503) bila tidak selesai pada waktunya; galat mesin cetak = `RuntimeError`."""
    from services.samar_berkas import html_terlihat
    html = await html_terlihat(html)
    giliran = antrekan(html, time.monotonic() + BATAS_TUNGGU)
    try:
        return await asyncio.wait_for(asyncio.wrap_future(giliran), BATAS_TUNGGU)
    except asyncio.TimeoutError:   # belum mendapat giliran = dicoret dari antrean; sudah dimulai = dihentikan `_kerjakan`
        raise PdfTertunda(PESAN_ANTRE if giliran.cancel() else PESAN_LAMA) from None


async def buat_kecil(fungsi: Callable[..., Any], *isi: Any, **nama: Any) -> Any:
    """Cetakan reportlab (slip gaji, laporan KPI): beberapa milidetik, jadi cukup di utas sendiri, satu per satu."""
    jalan = partial(contextvars.copy_context().run, partial(fungsi, *isi, **nama))
    return await asyncio.get_running_loop().run_in_executor(_KECIL, jalan)
