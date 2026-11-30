"""G5-A putaran perbaikan 2 — data lama (keputusan lead): titipan yang ada sebelum dua ember = SIAP (perilaku hari ini,
tanpa menulis); skrip `titipan_per_pt.py --cek` MELAPORKAN titipan lama yang asalnya belum pasti menurut keadaan kwitansi
hari ini (perkiraan baca-saja, H3; tidak ada `--apply` untuk ini).

Hitung tangan: pelanggan L (PT `ent_ksc`) bertitipan lama 100.000 dari kwitansi giro lama yang belum pernah dicocokkan
bank (kelebihan 100.000) → rincian siap 100.000 / menunggu 0; `lapor()` → `asal_belum_pasti` memuat L, PT ent_ksc,
perkiraan 100.000 (giro belum cair, kwitansi itu). Pelanggan M bertitipan dari kwitansi transfer (dasar `tercatat`) → tidak
dilaporkan. Tidak ada dokumen yang berubah.

    python -m pytest backend/tests_mem/test_G5A_R2_data_lama.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
REPO = Path(__file__).resolve().parents[2]


def _id(awal: str) -> str:
    return f"{awal}_g5r2l_{uuid.uuid4().hex[:8]}"


async def test_G5A_R2_L1_titipan_lama_siap_dan_dilaporkan_bila_asalnya_belum_pasti(db, aplikasi):
    sys.path.insert(0, str(REPO / "backend" / "scripts"))
    import titipan_per_pt as skrip
    from services import customer_deposit_service as cds
    L, M = _id("cus"), _id("cus")
    rl, rm = _id("arc"), _id("arc")
    await db.customers.insert_many([
        {"id": L, "name": "Toko Lama L", "entity_id": KSC, "status": "active", "deposit_balance": 100_000.0},
        {"id": M, "name": "Toko Lama M", "entity_id": KSC, "status": "active", "deposit_balance": 50_000.0}])  # FIXTURE
    await db.ar_receipts.insert_many([                                                                # FIXTURE lama
        {"id": rl, "number": "KSC/AR-LAMA-L", "customer_id": L, "entity_id": KSC, "status": "posted", "method": "giro",
         "payment_method_code": "giro", "amount": 300_000.0, "applied_total": 200_000.0, "unapplied_amount": 100_000.0,
         "bank_verified": False, "cash_holding_id": "", "receipt_date": "2026-10-01", "effects_done": True},
        {"id": rm, "number": "KSC/AR-LAMA-M", "customer_id": M, "entity_id": KSC, "status": "posted",
         "method": "transfer", "payment_method_code": "transfer", "amount": 50_000.0, "applied_total": 0.0,
         "unapplied_amount": 50_000.0, "bank_verified": False, "cash_holding_id": "", "receipt_date": "2026-10-01",
         "effects_done": True}])
    sebelum = await db.customers.find_one({"id": L}, {"_id": 0})
    r = await cds.rincian(L, KSC)
    assert (r["saldo"], r["siap"], r["menunggu"]) == (100_000, 100_000, 0)
    lap = await skrip.lapor()
    baris = {(x["customer_id"], x["entity_id"]): x for x in lap["asal_belum_pasti"]}
    assert (L, KSC) in baris and (M, KSC) not in baris
    x = baris[(L, KSC)]
    assert x["perkiraan"] == 100_000 and x["kwitansi"] == [{"number": "KSC/AR-LAMA-L", "sebab": cds.SEBAB_GIRO,
                                                            "amount": 100_000}]
    assert lap["ringkas"]["asal_belum_pasti"] >= 1
    assert await db.customers.find_one({"id": L}, {"_id": 0}) == sebelum                  # baca-saja
