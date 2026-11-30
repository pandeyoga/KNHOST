"""Perbaikan tinjauan akhir G5 (I-1 kursi kas kecil + I-2 kursi uang muka) — gate INV-HOME-01 invarian F.

Tiga antrean Pusat Persetujuan baru G5 (`petty_expense`, `reimbursement` dari G5-C; `supplier_prepayment` dari G5-B) tidak
punya pasangan hitung-ulang di `scripts/guardrails/verify_home_kpi.EXPECT` → gate runtime memerah ("tidak punya pasangan
hitung-ulang") dan KPI beranda tiga jenis itu tidak pernah diperiksa terhadap isi database.

Statik (tanpa server, tanpa MongoDB): `EXPECT` diurai dari berkas penjaga; `QUEUES` dibaca dari layanan. Pasangan di penjaga
ditulis ULANG (opini kedua) — uji ini memeriksa (a) setiap baris antrean punya pasangan, (b) isi tiga pasangan baru sesuai
arti status masing-masing dokumen (literal di sini = opini ketiga), (c) hari ini keduanya sepakat dengan `QUEUES`, dan
(d) penjaga tidak mengimpor `QUEUES` untuk mengisi `EXPECT` (cermin bukan opini kedua).
"""
from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PENJAGA = ROOT / "scripts" / "guardrails" / "verify_home_kpi.py"

#: Arti status dokumen (dibaca dari layanannya, bukan dari `QUEUES`):
#: - `petty_expenses`: pengeluaran di atas batas lokasi menunggu orang kedua = `menunggu_persetujuan`
#:   (`petty_expense_service.MENUNGGU`; pintu Setujui berprasyarat status itu).
#: - `reimbursement_claims`: klaim yang diajukan karyawan = `diajukan` (`reimbursement_service.DIAJUKAN`; Setujui
#:   berprasyarat status itu).
#: - `supplier_prepayments`: UMP yang diajukan = `submitted` (`supplier_prepayment_service` — Setujui/Tolak berprasyarat
#:   `status: submitted`).
HARAP = {
    "petty_expense": ("petty_expenses", {"status": "menunggu_persetujuan"}),
    "reimbursement": ("reimbursement_claims", {"status": "diajukan"}),
    "supplier_prepayment": ("supplier_prepayments", {"status": "submitted"}),
}


def _penjaga():
    spec = importlib.util.spec_from_file_location("verify_home_kpi_g5fix_kk", PENJAGA)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(PENJAGA.parent))
    spec.loader.exec_module(mod)
    return mod


def test_I1_setiap_antrean_punya_pasangan_hitung_ulang():
    from services import approval_backlog_service as abl
    expect = _penjaga().EXPECT
    tanpa = sorted(q[0] for q in abl.QUEUES if q[0] not in expect)
    assert tanpa == [], f"antrean tanpa pasangan EXPECT (gate invarian F merah): {tanpa}"


def test_I1_tiga_pasangan_baru_sesuai_arti_status():
    from services import approval_backlog_service as abl
    from services import petty_expense_service as pes
    from services import reimbursement_service as rs
    expect = _penjaga().EXPECT
    baris = {q[0]: (q[3], q[4]) for q in abl.QUEUES}
    assert HARAP["petty_expense"][1]["status"] == pes.MENUNGGU and HARAP["petty_expense"][0] == pes.COLL
    assert HARAP["reimbursement"][1]["status"] == rs.DIAJUKAN and HARAP["reimbursement"][0] == rs.COLL
    for kunci, pasangan in HARAP.items():
        assert expect.get(kunci) == pasangan, (kunci, expect.get(kunci))
        assert baris[kunci] == pasangan, f"{kunci}: QUEUES {baris[kunci]} ≠ arti status {pasangan}"


def test_I1_expect_ditulis_ulang_bukan_cermin_queues():
    pohon = ast.parse(PENJAGA.read_text(encoding="utf-8"))
    nilai = next(n.value for n in pohon.body
                 if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "EXPECT" for t in n.targets))
    assert isinstance(nilai, ast.Dict), "EXPECT wajib literal dict (opini kedua), bukan dibangun dari QUEUES"
    for k, v in zip(nilai.keys, nilai.values):
        assert isinstance(k, ast.Constant), "kunci EXPECT wajib literal"
        assert isinstance(v, ast.Tuple) and isinstance(v.elts[0], ast.Constant), f"pasangan {k.value} wajib literal"
