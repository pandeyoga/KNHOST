"""OPNAME-LILYSA — langkah 2 (Finance: setujui nilai & jurnal) sesi KANDA/REG-00001 ATAS PERINTAH TERTULIS PEMILIK
di percakapan 18 Des 2026 ("tolong setujui semua anda bisa kan"), dijalankan asisten (Claude) dengan akun admin lewat
endpoint resmi `POST /api/registration/sessions/{sid}/approve` (sesi sementara, tanpa sandi).

Catatan audit jujur: langkah 1 dan langkah 2 sesi ini sama-sama dijalankan asisten atas perintah pemilik — kontrol dua
orang sesi ini dilepas oleh pemilik untuk opname ini saja; alasan persetujuan menyebutnya.

    docker exec -w /app/backend kn-backend python scripts/opname_awal/setujui_nilai_atas_perintah.py            # cek
    docker exec -w /app/backend kn-backend python scripts/opname_awal/setujui_nilai_atas_perintah.py --terapkan
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lilysa_umum as U  # noqa: E402

ALASAN = ("Opname LILYSA LOKAL 2/HITAM 48 roll (berkas Opname_Gudang_Woven_dan_Woven_Print _batch1.xlsx). Disetujui "
          "asisten (Claude) atas perintah tertulis pemilik 18 Des 2026 — langkah 1 & 2 dijalankan asisten atas perintah "
          "pemilik (kontrol dua orang dilepas pemilik untuk opname ini).")
ALASAN_BIAYA_NOL = ("HPP LILYSA LOKAL belum diketahui; kode TMP sementara — nilai menyusul saat kode & harga pokok "
                    "direvisi (perintah pemilik 18 Des 2026).")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--terapkan", action="store_true")
    ap.add_argument("--api", default=U.API_BAWAAN)
    a = ap.parse_args()
    s = await U.cari_sesi()
    if not s:
        raise SystemExit("Sesi opname LILYSA tidak ditemukan.")
    ca = (s.get("registration") or {}).get("count_approval") or {}
    print(f"sesi {s.get('number')} {s['id']} · status {s.get('status')} · langkah 1 oleh {ca.get('by') or '-'}")
    if s.get("status") != "pending_approval" or not ca:
        raise SystemExit("Sesi tidak sedang menunggu langkah 2 — berhenti.")
    if not a.terapkan:
        print("Mode cek — ulangi dengan --terapkan.")
        return 0
    k = U.Klien(a.api, "setujui_nilai_atas_perintah")
    try:
        await k.bersihkan_basi()
        admin = await U.cari_akun("admin@kainnusantara.id")
        await k.masuk(admin)
        out = await k.call("POST", f"/registration/sessions/{s['id']}/approve", user=admin, json={
            "group_keys": [], "reason": ALASAN, "zero_cost_reason": ALASAN_BIAYA_NOL, "accept_exceptions": False})
        ses = out.get("session") or {}
        print(f"OK disetujui · lengkap {out.get('complete')} · status sesi {ses.get('status')} · kelompok "
              f"{list((out.get('results') or {}).keys())}")
        return 0
    finally:
        await k.tutup()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
