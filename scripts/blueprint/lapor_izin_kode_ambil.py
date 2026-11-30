"""G2-fix (tinjauan akhir izin Important 4) — izin baru G2-C1 `logistics.view_pickup_code` untuk peran TERSIMPAN.

    python scripts/blueprint/lapor_izin_kode_ambil.py        # lapor saja: tidak menulis apa pun

Sebelum G2-C1 kode ambil terlihat oleh setiap peran yang membuka logistik (`logistics.view`) kecuali peran Gudang & Sopir
dan peran kustom beracuan keduanya (dulu `logistics_service.PICKUP_CODE_HIDDEN_ROLES` lewat nama peran). Sesudah G2-C1
kode ambil hanya untuk pemegang izin `logistics.view_pickup_code`. Peran bawaan & peran kustom yang mengikuti modul peran
dasarnya menerimanya lewat bawaan; peran kustom Tanpa Acuan atau yang modul Logistiknya diubah menerimanya lewat migrasi
sekali jalan `custom_role_service.migrate_pickup_code_permission` (penanda `g2c1:izin-lihat-kode-ambil`) yang berjalan
saat backend menyala.

Skrip ini melaporkan peran yang AKAN diberi izin oleh migrasi (bila belum berjalan) atau yang SUDAH diberi (jejak audit
`role_pickup_code_migrated`). Menjalankan migrasi pada data nyata = titik henti H3: keputusan pemilik saat deploy.
Dijalankan di dalam container backend (butuh `backend/.env`).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


async def lapor() -> Dict[str, Any]:
    """→ `{"sudah_berjalan": bool, "akan_diberi": [...], "sudah_diberi": [...], "label": {id: label}}`. Tanpa tulisan."""
    from db import db
    import role_registry as reg
    from services import custom_role_service as crs
    await crs.sync_registry()
    record = await db.permission_settings.find_one({"id": "default"}, {"_id": 0}) or {}
    sudah = crs.KODE_AMBIL_MIGRATION_ID in (record.get("migrations_applied") or [])
    akan = [] if sudah else await crs.rencana_izin_kode_ambil(record)
    diberi: list = []
    async for a in db.audit_logs.find({"action": "role_pickup_code_migrated"}, {"_id": 0}):
        for ids in (a.get("after") or {}).values():
            diberi += [i for i in ids or [] if i not in diberi]
    ids = sorted(set(akan) | set(diberi))
    return {"sudah_berjalan": sudah, "akan_diberi": akan, "sudah_diberi": diberi,
            "label": {i: reg.role_label(i) for i in ids}}


async def jalankan(argv=None) -> int:
    argparse.ArgumentParser(description="Izin lihat kode ambil untuk peran tersimpan (lapor saja).").parse_args(argv)
    h = await lapor()
    if h["sudah_berjalan"]:
        print(f"Migrasi sudah berjalan. Peran yang diberi izin lihat kode ambil: "
              f"{', '.join(h['label'][i] for i in h['sudah_diberi']) or '(tidak ada)'}.")
    else:
        print(f"Migrasi belum berjalan. Saat backend menyala, izin lihat kode ambil diberikan ke "
              f"{len(h['akan_diberi'])} peran: {', '.join(h['label'][i] for i in h['akan_diberi']) or '(tidak ada)'}.")
    print("Mode lapor: tidak ada yang ditulis.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(jalankan()))
