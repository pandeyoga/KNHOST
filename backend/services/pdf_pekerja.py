"""Proses pekerja PDF: menerima HTML dari `cetak_pdf`, menjawab berkas PDF, satu per satu sampai jalurnya ditutup.

    python -m services.pdf_pekerja            (dinyalakan `cetak_pdf`, bukan dengan tangan)

Tidak menyentuh database, pengaturan, atau pelaku permintaan: semuanya sudah menjadi HTML di server.
Bentuk pesan: masuk = panjang (8 byte) + HTML; keluar = status, tanda "saya berhenti", panjang (8 byte), isi.
"""
from __future__ import annotations

import os
import signal
import struct
import sys

KEPALA_MASUK, KEPALA_KELUAR = struct.Struct(">Q"), struct.Struct(">BBQ")
BERES, GALAT = 0, 1
#: Sesudah dokumen besar memorinya tidak kembali ke sistem; lewat batas ini prosesnya berhenti dan yang baru dinyalakan nanti.
BATAS_MEMORI = 250 * 1024 * 1024


def _memori() -> int:
    """Memori yang dipakai sekarang. Bukan `ru_maxrss`: angka itu mewarisi puncak memori server yang menyalakannya."""
    try:
        with open("/proc/self/statm", encoding="ascii") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except OSError:   # bukan Linux
        return 0


def layani(buat) -> None:
    masuk = sys.stdin.buffer
    keluar = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)                                  # tulisan pustaka ke layar tidak boleh tercampur dengan jawaban
    signal.signal(signal.SIGINT, signal.SIG_IGN)   # Ctrl+C di terminal: server yang menutup, proses ini ikut selesai
    try:
        os.nice(5)                                 # mesin sibuk: permintaan orang didahulukan daripada PDF
    except OSError:
        pass
    while True:
        kepala = masuk.read(KEPALA_MASUK.size)
        if len(kepala) < KEPALA_MASUK.size:
            return
        (n,) = KEPALA_MASUK.unpack(kepala)
        isi = masuk.read(n)
        if len(isi) < n:
            return
        try:
            status, hasil = BERES, buat(isi.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 — sebabnya dikirim balik ke pemanggil
            status, hasil = GALAT, (str(exc) or type(exc).__name__).encode("utf-8", "replace")
        berhenti = _memori() > BATAS_MEMORI
        keluar.write(KEPALA_KELUAR.pack(status, berhenti, len(hasil)))
        keluar.write(hasil)
        keluar.flush()
        if berhenti:
            return


if __name__ == "__main__":
    from services.pdf_engine import render_pdf
    layani(lambda html: render_pdf(html)[0])
