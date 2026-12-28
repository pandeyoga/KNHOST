"""Pembantu uji HTTP: isi ulang jurnal yang belum terbit (`POST /gl/sync` ditutup PP-02), lewat layanan yang dipanggil saat aplikasi
dinyalakan, pada basis data yang sama dengan servernya. Dijalankan di proses sendiri supaya sambungan basis datanya tidak bercampur
dengan milik uji."""
import json
import os
import subprocess
import sys

_KODE = ("import asyncio, json; from services import gl_service; "
         "print('HASIL' + json.dumps(asyncio.run(gl_service.backfill_journals()), default=str))")


def isi_ulang() -> dict:
    akar = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = subprocess.run([sys.executable, "-c", _KODE], cwd=akar, capture_output=True, text=True, timeout=600)
    baris = [b for b in p.stdout.splitlines() if b.startswith("HASIL")]
    assert p.returncode == 0 and baris, (p.stdout + p.stderr)[-800:]
    return json.loads(baris[-1][5:])
