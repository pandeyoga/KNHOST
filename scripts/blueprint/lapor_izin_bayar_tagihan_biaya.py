"""G4-C (VB-2, keputusan pemilik M25 a) — izin baru `expense_bill.pay` untuk peran TERSIMPAN yang membayar tagihan pemasok.

    python scripts/blueprint/lapor_izin_bayar_tagihan_biaya.py        # lapor saja: tidak menulis apa pun

Pemilik 29 Nov (M25 a): membayar tagihan biaya memakai izin terpisah dari tagihan pemasok produk, dan pemegang izin bayar
hari ini otomatis mendapat keduanya. Peran bawaan menerimanya lewat bawaan (`permissions_config` blok G4-C + K-FIN-01);
peran tersimpan lain (peran kustom, peran bawaan yang modulnya diubah) lewat migrasi sekali jalan
`custom_role_service.migrate_expense_pay_permission` (penanda `g4c:izin-bayar-tagihan-biaya`) saat backend menyala.

Skrip ini melaporkan peran yang AKAN diberi izin (bila migrasi belum berjalan) atau yang SUDAH diberi (jejak audit
`role_expense_pay_migrated`). Menjalankan migrasi pada data nyata = titik henti H3: keputusan pemilik saat deploy.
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
    sudah = crs.BAYAR_BIAYA_MIGRATION_ID in (record.get("migrations_applied") or [])
    akan = [] if sudah else await crs.rencana_izin_bayar_biaya(record)
    diberi: list = []
    async for a in db.audit_logs.find({"action": "role_expense_pay_migrated"}, {"_id": 0}):
        for ids in (a.get("after") or {}).values():
            diberi += [i for i in ids or [] if i not in diberi]
    ids = sorted(set(akan) | set(diberi))
    return {"sudah_berjalan": sudah, "akan_diberi": akan, "sudah_diberi": diberi,
            "label": {i: reg.role_label(i) for i in ids}}


async def jalankan(argv=None) -> int:
    argparse.ArgumentParser(description="Izin bayar tagihan biaya untuk peran tersimpan (lapor saja).").parse_args(argv)
    h = await lapor()
    if h["sudah_berjalan"]:
        print(f"Migrasi sudah berjalan. Peran yang diberi izin bayar tagihan biaya: "
              f"{', '.join(h['label'][i] for i in h['sudah_diberi']) or '(tidak ada)'}.")
    else:
        print(f"Migrasi belum berjalan. Saat backend menyala, izin bayar tagihan biaya diberikan ke "
              f"{len(h['akan_diberi'])} peran: {', '.join(h['label'][i] for i in h['akan_diberi']) or '(tidak ada)'}.")
    print("Mode lapor: tidak ada yang ditulis.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(jalankan()))
