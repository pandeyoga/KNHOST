"""G2-C1 — paket "longgar" M7 (a) untuk isian TERSIMPAN daftar "Aksi yang selalu dua orang".

    python scripts/blueprint/lapor_kontrol_longgar.py              # lapor saja (bawaan): tidak menulis apa pun
    python scripts/blueprint/lapor_kontrol_longgar.py --terapkan   # tulis (data nyata = titik henti H3, keputusan pemilik)

Keputusan pemilik M7 (a), 29 Nov: "longgar untuk kas keluar, pengecualian retur, E7, tagihan biaya, dan D3. Pindah saldo
(sekali per PT) tetap dua orang. B8/B11 diganti jawaban ini." Bawaan kode (`config_catalog_kontrol.
ADMIN_TETAP_DUA_ORANG_AWAL`) sudah tanpa `kas_keluar_manual` dan `pengecualian_retur`, tetapi bawaan hanya berlaku bila
lapisan itu tidak punya isian tersimpan. Di VPS daftar `kontrol.admin_tetap_dua_orang` tersimpan (kueri Kas & Bank 1–4
menambahkan aksinya), jadi tanpa skrip ini Admin tetap tidak bisa memutus sendiri kedua aksi itu.

Skrip ini membaca isian tersimpan di lapisan grup dan tiap PT, lalu melaporkan daftar sesudah kedua aksi dikeluarkan.
`--terapkan` menulis daftar baru lewat `config_resolver.set_value` (riwayat & alasan tercatat, append-only). Aksi lain di
daftar tidak disentuh. Dijalankan di dalam container backend (butuh `backend/.env`).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

KUNCI = "kontrol.admin_tetap_dua_orang"
#: M7 (a) — aksi yang dikeluarkan dari daftar selalu-dua-orang (yang sudah dibangun).
DIKELUARKAN = ("pengecualian_retur", "kas_keluar_manual")
ALASAN = "G2-C1 paket longgar M7 (a): kas keluar manual dan pengecualian retur boleh diputus sendiri oleh pemegang izin"
PELAKU = "Sistem (G2-C1 paket longgar)"
_TERSIMPAN = {"global": ("global", "legacy_global"), "entity": ("entity", "legacy_entity")}


def _daftar(v: Any) -> List[str]:
    return [str(x).strip() for x in (v if isinstance(v, list) else []) if str(x).strip()]


async def lapor(terapkan: bool = False) -> Dict[str, Any]:
    """→ `{"baris": [{scope_type, scope_id, sebelum, sesudah, dikeluarkan}], "ditulis": n}`. Hanya lapisan yang
    menyimpan isian sendiri DAN memuat salah satu aksi `DIKELUARKAN`."""
    from db import db
    from services import config_resolver as resolver
    lapisan = [("global", "", {})]
    for e in await db.business_entities.find({}, {"_id": 0, "id": 1}).to_list(1000):
        eid = e.get("id") or ""
        if eid and eid != "all":
            lapisan.append(("entity", eid, {"entity_id": eid}))
    baris: List[Dict[str, Any]] = []
    ditulis = 0
    for scope_type, scope_id, ctx in lapisan:
        r = await resolver.resolve(KUNCI, ctx)
        if r.get("source_layer") not in _TERSIMPAN[scope_type]:
            continue
        sebelum = _daftar(r.get("value"))
        keluar = [a for a in sebelum if a in DIKELUARKAN]
        if not keluar:
            continue
        sesudah = [a for a in sebelum if a not in DIKELUARKAN]
        baris.append({"scope_type": scope_type, "scope_id": scope_id, "sebelum": sebelum, "sesudah": sesudah,
                      "dikeluarkan": keluar})
        if terapkan:
            await resolver.set_value(KUNCI, sesudah, scope_type=scope_type, scope_id=scope_id, actor=PELAKU,
                                     reason=ALASAN)
            ditulis += 1
    return {"baris": baris, "ditulis": ditulis}


async def jalankan(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Paket longgar M7 untuk daftar 'Aksi yang selalu dua orang' (lapor bawaan).")
    ap.add_argument("--terapkan", action="store_true", help="tulis daftar baru (data nyata = H3, keputusan pemilik)")
    args = ap.parse_args(argv)
    hasil = await lapor(terapkan=args.terapkan)
    for b in hasil["baris"]:
        nama = "Semua PT" if b["scope_type"] == "global" else b["scope_id"]
        print(f"{nama}: keluarkan {', '.join(b['dikeluarkan'])} → {', '.join(b['sesudah']) or '(kosong)'}")
    if not hasil["baris"]:
        print("Tidak ada isian tersimpan yang memuat kas keluar manual / pengecualian retur — bawaan kode berlaku.")
    if not args.terapkan:
        print(f"Mode lapor: {len(hasil['baris'])} lapisan akan diubah, tidak ada yang ditulis. "
              "Pakai --terapkan untuk menulis (data nyata = keputusan pemilik).")
    else:
        print(f"Selesai: {hasil['ditulis']} lapisan ditulis.")
    return 0


def main(argv=None) -> int:
    return asyncio.run(jalankan(argv))


if __name__ == "__main__":
    sys.exit(main())
