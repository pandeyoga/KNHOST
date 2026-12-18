"""OPNAME-LILYSA — daftarkan handheld C5 untuk verifikasi label di ERP produksi (permintaan pemilik 18 Des 2026:
"saya juga ingin uji di handheld hasilnya").

Lewat endpoint resmi `POST /api/handheld/devices` (izin `rfid_device.configure`) dengan sesi sementara akun admin
(tanpa sandi, sama seperti `daftar_lilysa.py`). Isi QR provisioning (memuat device key) HANYA ditulis ke berkas
`--qr-ke <path>` (0600) — tidak pernah dicetak. Jalan ulang: perangkat dengan kode yang sama dipakai lagi; key hanya
diputar bila `--putar-kunci` (key lama langsung ditolak).

    docker exec -w /app/backend kn-backend python scripts/opname_awal/daftar_handheld.py                 # cek
    docker exec -w /app/backend kn-backend python scripts/opname_awal/daftar_handheld.py --terapkan --qr-ke /root/kn-c5.qr
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lilysa_umum as U  # noqa: E402
from lilysa_umum import db  # noqa: E402

KODE = "C5-RCM-WOVEN-1"
NAMA = "Handheld C5 Rancamalang Gudang Woven 1"
URL_PRODUKSI = "https://kainnusantara.cloud"


def _tulis_rahasia(path: str, isi: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(isi)
    os.chmod(path, 0o600)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--terapkan", action="store_true")
    ap.add_argument("--qr-ke", default="")
    ap.add_argument("--putar-kunci", action="store_true")
    ap.add_argument("--url", default=URL_PRODUKSI)
    ap.add_argument("--api", default=U.API_BAWAAN)
    a = ap.parse_args()
    wh = await U.gudang()
    ada = await db.rfid_devices.find_one({"code": KODE, "type": "handheld"}, {"_id": 0, "id": 1, "enabled": 1})
    print(f"DB {os.environ.get('DB_NAME')} · gudang {wh.get('code')} {wh['id']} · handheld {KODE}: "
          f"{'ADA ' + ada['id'] if ada else 'belum ada'} · url QR {a.url}")
    if not a.terapkan:
        print("Mode cek — tidak ada yang ditulis. Ulangi dengan --terapkan --qr-ke <berkas>.")
        return 0
    if not a.qr_ke:
        raise SystemExit("--qr-ke wajib (isi QR memuat device key, hanya ditulis ke berkas).")
    if ada and not a.putar_kunci:
        print("Handheld sudah terdaftar; key tidak diputar (pakai --putar-kunci bila QR lama hilang).")
        return 0
    k = U.Klien(a.api, "daftar_handheld")
    try:
        await k.bersihkan_basi()
        admin = await U.cari_akun("")
        await k.masuk(admin)
        if not k.boleh(admin, "rfid_device", "configure"):
            raise SystemExit(f"Akun {admin.get('email')} tidak punya izin rfid_device.configure.")
        if ada:
            out = await k.call("POST", f"/handheld/devices/{ada['id']}/rotate-key", user=admin, params={"base_url": a.url})
        else:
            out = await k.call("POST", "/handheld/devices", user=admin, json={
                "code": KODE, "name": NAMA, "warehouse_id": wh["id"], "scope_level": "site", "base_url": a.url,
                "location": "Rancamalang · Gudang Woven — verifikasi label opname LILYSA (OPNAME-LILYSA-2026-12-18)"})
        qr = (out.get("provisioning") or {}).get("qr_text") or ""
        if '"kn":"c72"' not in qr:
            raise SystemExit("Jawaban ERP tidak memuat QR provisioning yang dikenal — berhenti (key tidak dicetak).")
        _tulis_rahasia(a.qr_ke, qr)
        dev = out.get("device") or {}
        print(f"OK handheld {dev.get('code')} ({dev.get('id')}) · isi QR provisioning ditulis ke {a.qr_ke} (0600)")
        return 0
    finally:
        await k.tutup()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
