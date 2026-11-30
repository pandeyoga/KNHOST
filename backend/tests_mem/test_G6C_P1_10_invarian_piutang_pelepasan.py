"""G6-C putaran perbaikan 1, butir 10 (Important T13, D2) — invarian piutang pelepasan aset di
`scripts/verify_data_integrity.py` `layer_fixed_asset_invariants`:
  * FA-6  — saldo akun `aset.piutang_pelepasan` (pemetaan + riwayat + potret `disposal.receivable_account`) =
            Σ `disposal.receivable_outstanding` aset yang dilepas secara piutang;
  * FA-6b — per aset: `disposal.received` = Σ `disposal.receipts[].amount` dan sisa = piutang − diterima.

FIXTURE (basis data tiruan TERPISAH): Mesin P dilepas secara piutang 7.000.000 (akun 1-1295), dilunasi 3.000.000 →
sisa 4.000.000. GL 1-1295: Dr 7.000.000 (jurnal pelepasan) · Cr 3.000.000 (jurnal kas pelunasan) → net 4.000.000.
"""
import importlib
import re
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

pytestmark = pytest.mark.anyio
ROOT = Path(__file__).resolve().parents[2]


def _je(*baris):
    return {"status": "posted", "lines": [{"account_code": k, "debit": float(d), "credit": float(c)} for k, d, c in baris]}


def _aset(**disposal):
    return {"id": "fa_p", "number": "FA-P", "status": "disposed", "acquisition_cost": 10e6,
            "accumulated_depreciation": 4e6, "book_value": 0, "gl_account_asset": "1-2100",
            "gl_account_acc_dep": "1-2900",
            "disposal": {"payment": "piutang", "receivable_account": "1-1295", "receivable": 7e6, "received": 3e6,
                         "receivable_outstanding": 4e6,
                         "receipts": [{"no": 1, "amount": 3e6, "cash_txn_id": "cash_1"}], **disposal}}


async def _jalankan(capsys, aset, jurnal):
    db = AsyncMongoMockClient()["uji_g6c_p110"]
    await db.fin_fixed_assets.insert_many(aset)
    await db.gl_account_mappings.insert_one({"key": "aset.piutang_pelepasan", "entity_id": "ent_x",
                                             "account_code": "1-1295"})
    await db.journal_entries.insert_many([
        _je(("1-2100", 10e6, 0), ("2-1120", 0, 10e6)),
        _je(("6-6000", 4e6, 0), ("1-2900", 0, 4e6)),
        _je(("1-2900", 4e6, 0), ("1-1295", 7e6, 0), ("1-2100", 0, 10e6), ("4-9100", 0, 1e6)),
        *jurnal])
    await db.fin_depreciation_entries.insert_one({"id": "depe_p", "asset_id": "fa_p", "period": "2026-01",
                                                  "amount": 4e6, "gl_status": "posted"})
    sys.path.insert(0, str(ROOT / "scripts"))
    vdi = importlib.import_module("verify_data_integrity")
    capsys.readouterr()
    await vdi.layer_fixed_asset_invariants(db)
    keluar = re.sub(r"\x1b\[[0-9;]*m", "", capsys.readouterr().out)
    return {k: [ln.strip() for ln in keluar.splitlines() if f"{k}:" in ln] for k in ("FA-6", "FA-6b")}, keluar


async def test_G6C_P1_10_U1_piutang_pelepasan_seimbang_lulus(capsys):
    hasil, keluar = await _jalankan(capsys, [_aset()], [_je(("1-1100", 3e6, 0), ("1-1295", 0, 3e6))])
    for k in ("FA-6", "FA-6b"):
        assert hasil[k] and all(b.startswith("[PASS]") for b in hasil[k]), (k, keluar)


async def test_G6C_P1_10_U2_saldo_akun_beda_gagal(capsys):
    # pelunasan tercatat di register, jurnal kasnya tidak ada → akun 1-1295 masih 7 jt ≠ sisa 4 jt
    hasil, keluar = await _jalankan(capsys, [_aset()], [])
    assert hasil["FA-6"] and hasil["FA-6"][0].startswith("[FAIL]"), keluar
    assert "7000000" in hasil["FA-6"][0] and "4000000" in hasil["FA-6"][0], keluar


async def test_G6C_P1_10_U3_received_beda_receipts_gagal(capsys):
    hasil, keluar = await _jalankan(capsys, [_aset(received=5e6, receivable_outstanding=2e6)],
                                    [_je(("1-1100", 3e6, 0), ("1-1295", 0, 3e6))])
    assert hasil["FA-6b"] and hasil["FA-6b"][0].startswith("[FAIL]") and "FA-P" in hasil["FA-6b"][0], keluar
