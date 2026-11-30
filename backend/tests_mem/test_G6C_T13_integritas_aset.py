"""G6-C T13 (`02` §5 D2; peta dampak AT-2) — invarian integritas aset tetap mengenal siklus aset G6-C.

`scripts/verify_data_integrity.py` `layer_fixed_asset_invariants`:
  * aset `cancelled` (tagihan asalnya batal, jurnal dibalik) dan `in_progress` (ADP) bukan "aset aktif" FA-2/FA-3/FA-4;
  * FA-1 mengurangkan akumulasi yang keluar lewat pelepasan sebagian (`disposals[].accumulated`);
  * FA-5 baru: saldo akun aset dalam penyelesaian = Σ biaya ADP yang masih berjalan.

FIXTURE (sisip langsung ke basis data tiruan TERPISAH, supaya data modul lain tidak memengaruhi angka):
  Mesin A: biaya awal 12.000.000, tersusut 3 × 1.000.000, lalu 50 % dilepas → register biaya 6.000.000, akumulasi
           1.500.000, nilai buku 4.500.000; entri penyusutan Σ 3.000.000; disposals[0].accumulated 1.500.000.
           GL: 1-2100 Dr 12.000.000 Cr 6.000.000 (net 6.000.000) · 1-2900 Cr 3.000.000 Dr 1.500.000 (net −1.500.000).
  ADP Gudang: in_progress biaya 50.000.000, akun ADP 1-2950 Dr 50.000.000.
  Mobil batal: cancelled biaya 12.000.000, nilai buku 0; GL 1-2200 Dr 12.000.000 Cr 12.000.000 (dibalik).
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


async def test_G6C_T13_U1_invarian_fa_mengenal_siklus_aset(capsys):
    db = AsyncMongoMockClient()["uji_g6c_t13"]
    await db.fin_fixed_assets.insert_many([
        {"id": "fa_a", "number": "FA-A", "status": "active", "acquisition_cost": 6e6, "accumulated_depreciation": 1.5e6,
         "book_value": 4.5e6, "gl_account_asset": "1-2100", "gl_account_acc_dep": "1-2900",
         "disposals": [{"accumulated": 1.5e6, "cost": 6e6, "portion_pct": 50}]},
        {"id": "fa_adp", "number": "FA-ADP", "status": "in_progress", "acquisition_cost": 50e6,
         "accumulated_depreciation": 0, "book_value": 50e6, "gl_account_asset": "1-2400",
         "funding_source": "aset_dalam_penyelesaian", "funding_account": "1-2950"},
        {"id": "fa_batal", "number": "FA-BATAL", "status": "cancelled", "acquisition_cost": 12e6,
         "accumulated_depreciation": 0, "book_value": 0, "gl_account_asset": "1-2200"}])
    await db.fin_depreciation_entries.insert_many(
        [{"id": f"depe_a_{m}", "asset_id": "fa_a", "period": f"2026-0{m}", "amount": 1e6, "gl_status": "posted"}
         for m in (1, 2, 3)])
    await db.journal_entries.insert_many([
        _je(("1-2100", 12e6, 0), ("2-1120", 0, 12e6)),
        _je(("6-6000", 3e6, 0), ("1-2900", 0, 3e6)),
        _je(("1-2900", 1.5e6, 0), ("1-1100", 4e6, 0), ("6-9500", 0.5e6, 0), ("1-2100", 0, 6e6)),
        _je(("1-2950", 50e6, 0), ("2-1120", 0, 50e6)),
        _je(("1-2200", 12e6, 0), ("2-1120", 0, 12e6)),
        _je(("2-1120", 12e6, 0), ("1-2200", 0, 12e6))])
    sys.path.insert(0, str(ROOT / "scripts"))
    vdi = importlib.import_module("verify_data_integrity")
    capsys.readouterr()
    await vdi.layer_fixed_asset_invariants(db)
    keluar = re.sub(r"\x1b\[[0-9;]*m", "", capsys.readouterr().out)
    for k in ("FA-1", "FA-2", "FA-3", "FA-4", "FA-5"):
        baris = [ln.strip() for ln in keluar.splitlines() if f"{k}:" in ln]
        assert baris and all(b.startswith("[PASS]") for b in baris), (k, keluar)
