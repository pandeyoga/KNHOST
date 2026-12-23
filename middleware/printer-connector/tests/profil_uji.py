"""Profil konfigurasi uji 0.2.2-cepat (PRN-CEPAT, 23 Des 2026).

  · `lama`  — semua kunci 0.2.2 dikembalikan ke perilaku ≤ 0.2.1 (start & hasil per label, baca 0,4/0,3 dtk, cek awal
              tiap label, telemetri "siap" segera, tanpa keep-alive). Uji lama (test_worker_sim, test_kesiapan_cp30,
              test_paket_a_cepat) dijalankan di profil ini = bukti (g) "config lama berperilaku seperti sebelumnya".
  · `cetak` — sisi printer cepat (B1 baca 0,12/0,1 dtk, B5, telemetri "siap" ditunda, keep-alive) tetapi ERP per label
              (K=1, N=1): semua asersi uji lama (yang menghitung start/hasil per label) tetap harus berlaku.
  · `cepat` — bawaan 0.2.2 (K=3, N=10, T=3 dtk) — diuji di test_prn_cepat.py dan test_tinjauan_p1.py.
"""
from typing import Any, Dict, Tuple

LAMA_CC: Dict[str, Any] = {"start_batch": 1, "report_every_labels": 1, "report_every_s": 0.0, "http_keepalive": False}
LAMA_PC: Dict[str, Any] = {"outcome_poll_s": 0.4, "outcome_tail_s": 0.3, "ready_reuse_s": 0.0,
                           "telemetry_defer_ready": False}

PROFIL: Dict[str, Tuple[Dict[str, Any], Dict[str, Any]]] = {
    "lama": (LAMA_CC, LAMA_PC),
    "cetak": ({"start_batch": 1, "report_every_labels": 1}, {}),
    "cepat": ({}, {}),
}

AKTIF = {"nama": "lama"}     # diisi fixture autouse ber-parameter di modul uji lama


def kw(nama: str = "") -> Tuple[Dict[str, Any], Dict[str, Any]]:
    cc, pc = PROFIL[nama or AKTIF["nama"]]
    return dict(cc), dict(pc)
