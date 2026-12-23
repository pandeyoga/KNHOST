"""G1-F (SSOT-08, SSOT-11) — angka mengikuti Pemetaan Akun: memindahkan akun tidak menggandakan komisi dan tidak
menghilangkan angka dari laporan.

Hitung tangan: komisi Desember 47.660. Akun hutang insentif dipindah 2-1500 → 2-1510, akrual ditekan 3×: beban tetap
47.660 (dulu klik kedua "koreksi" 47.660 lagi → 95.320).
"""
from __future__ import annotations

import re
import uuid
from pathlib import Path

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
AKTOR = {"id": "user_admin_01", "name": "Budi Santoso"}


async def _akun(db, kode, jenis, eid=KSC):
    if not await db.gl_accounts.find_one({"code": kode, "entity_id": eid}):
        await db.gl_accounts.insert_one({"id": f"acc_{uuid.uuid4().hex[:8]}", "code": kode, "name": f"Akun uji {kode}",
                                         "type": jenis, "parent_code": "", "is_postable": True, "is_active": True,
                                         "entity_id": eid, "created_at": now_iso()})


async def _petakan(db, kunci, kode, jenis, eid=KSC):
    from services import gl_mapping_service as glm
    from services import gl_service
    await gl_service.seed_default_coa()
    await _akun(db, kode, jenis, eid)
    await glm.set_mapping(kunci, eid, kode, "uji G1-F", AKTOR)


async def _kembalikan(kunci, eid=KSC):
    from services import gl_mapping_service as glm
    await glm.reset_mapping(kunci, eid, "uji G1-F selesai", AKTOR)


async def _saldo(db, kode, src):
    tot = 0.0
    async for je in db.journal_entries.find({"entity_id": KSC, "status": {"$ne": "void"},
                                             "source_id": {"$regex": f"^{src}"}}):
        tot += sum(ln["debit"] - ln["credit"] for ln in je["lines"] if ln["account_code"] == kode)
    return round(tot, 2)


async def test_SSOT08_akrual_diulang_sesudah_akun_dipindah_tidak_berlipat(aplikasi, db):
    from services import gl_service as gl
    bulan = "2026-12"
    await _petakan(db, "penjualan.hutang_insentif", "2-1510", "liability")
    try:
        for _ in range(3):
            await gl.post_incentive_accrual(KSC, bulan, "uji", total=47_660, date="2026-12-23")
        assert await _saldo(db, "6-5000", f"{KSC}:{bulan}") == 47_660
        assert await _saldo(db, "2-1510", f"{KSC}:{bulan}") == -47_660
        assert (await gl.incentive_accrual_status(KSC, bulan, dengan_dikeluarkan=False))["amount"] == 47_660
        # komisi naik → koreksi selisihnya saja, ke akun baru
        await gl.post_incentive_accrual(KSC, bulan, "uji", total=50_000, date="2026-12-24")
        assert await _saldo(db, "6-5000", f"{KSC}:{bulan}") == 50_000
    finally:
        await _kembalikan("penjualan.hutang_insentif")


async def test_SSOT08_akun_dipindah_di_tengah_bulan_lama_dan_baru_terhitung(aplikasi, db):
    from services import gl_service as gl
    bulan = "2026-10"
    await gl.post_incentive_accrual(KSC, bulan, "uji", total=100_000, date="2026-10-31")   # akun bawaan 2-1500
    await _petakan(db, "penjualan.hutang_insentif", "2-1510", "liability")
    try:
        assert await gl.post_incentive_accrual(KSC, bulan, "uji", total=100_000, date="2026-10-31") is None
        assert await _saldo(db, "6-5000", f"{KSC}:{bulan}") == 100_000
    finally:
        await _kembalikan("penjualan.hutang_insentif")


async def test_SSOT08_koreksi_yang_kembali_ke_angka_lama_tidak_tertelan(aplikasi, db):
    """100 → 150 → 100 → 150: koreksi terakhir dulu hilang karena kuncinya (saldo 100) sudah pernah dipakai."""
    from services import gl_service as gl
    bulan = "2026-09"
    for total in (100_000, 150_000, 100_000, 150_000, 100_000):
        await gl.post_incentive_accrual(KSC, bulan, "uji", total=total, date="2026-09-30")
        assert await _saldo(db, "6-5000", f"{KSC}:{bulan}") == total


async def test_SSOT11_rekap_pph21_ikut_akun_pemetaan(aplikasi, db):
    from services import gl_service as gl, tax_center_service as tcs
    rid = "run_g1f"
    await _petakan(db, "sdm.hutang_pph21", "2-1810", "liability")
    try:
        await db.hr_payroll_runs.insert_one({"id": rid, "entity_id": KSC, "period": "2026-08", "status": "posted"})
        await db.hr_payslips.insert_one({"id": "slip_g1f", "run_id": rid, "tax_gross": 10_000_000, "pph21": 133_071})
        await gl._insert_entry(lines=[{"account_code": "6-1000", "debit": 133_071, "credit": 0},
                                      {"account_code": "2-1800", "debit": 0, "credit": 133_071}],
                               description="gaji uji", date="2026-08-31", source_type="payroll_run", source_id=rid,
                               entity_id=KSC, created_by="uji", source_label="uji")
        for eid in (KSC, None):
            r = await tcs._period_pph21(eid, "2026-08")
            assert (r["amount"], r["gl_amount"], r["selisih"]) == (133_071, 133_071, 0)
    finally:
        await _kembalikan("sdm.hutang_pph21")


async def _jual(kredit, nilai, eid=KSC, tgl="2026-07-10T03:00:00+00:00"):
    from services import gl_service as gl
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": nilai, "credit": 0},
                                  {"account_code": kredit, "debit": 0, "credit": nilai}],
                           description="jual uji", date=tgl, source_type="shipment_revenue",
                           source_id=f"shp_{uuid.uuid4().hex[:8]}", entity_id=eid, created_by="uji", source_label="SJ-UJI")


async def test_SSOT11_pendapatan_diakui_tanya_kn_ikut_pemetaan(aplikasi, db):
    """1.000.000 (akun bawaan) + 250.000 (akun pemetaan) + 40.000 (Penjualan BS) = 1.290.000. Kode akun yang sama di PT
    lain tidak ikut: 4-1010 hanya pendapatan di KSC."""
    from types import SimpleNamespace
    from services import analytics_engine as engine
    from services.analytics_time import period_from_args
    await _jual("4-1000", 1_000_000)
    await _petakan(db, "penjualan.pendapatan", "4-1010", "income")
    await _akun(db, "4-1010", "income", KANDA)
    try:
        await _jual("4-1000", 250_000)          # dialihkan ke 4-1010 oleh pemetaan
        await _jual("4-1100", 40_000)
        await _jual("4-1010", 9_999, KANDA)     # akun biasa di KANDA
        u = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
        sc = await engine.build_scope(u, SimpleNamespace(allowed_entity_ids=[KSC, KANDA], scope_ids=[KSC, KANDA],
                                                         active_entity_id="all", is_cross_entity=True))
        sc.entity_ids = [KSC, KANDA]
        p = period_from_args({"preset": "custom", "from": "2026-07-01", "to": "2026-07-31"})
        res = await engine._src_journal(["recognized_revenue"], [], None, p, [], sc, [], None)
        assert round(sum(r["recognized_revenue"] for r in res.values()), 2) == 1_290_000
    finally:
        await _kembalikan("penjualan.pendapatan")


async def test_SSOT11_ringkasan_grup_ikut_pemetaan(aplikasi, db):
    from services import gl_service as gl
    sebelum = await gl._entity_financials(KSC)
    await _petakan(db, "penjualan.piutang", "1-1210", "asset")
    try:
        await _jual("4-1000", 500_000)
        sesudah = await gl._entity_financials(KSC)
        assert round(sesudah["ar"] - sebelum["ar"], 2) == 500_000
    finally:
        await _kembalikan("penjualan.piutang")


async def test_SSOT11_saldo_kredit_lama_terbaca_di_akun_pemetaan(aplikasi, db):
    from services import gl_service as gl, store_credit_service as sc
    await _petakan(db, "retur.store_credit", "2-1455", "liability")
    try:
        await gl._insert_entry(lines=[{"account_code": "4-1000", "debit": 70_000, "credit": 0},
                                      {"account_code": "2-1450", "debit": 0, "credit": 70_000}],
                               description="CN uji", date="2026-06-10", source_type="sales_return", source_id="ret_g1f_cn",
                               entity_id=KSC, created_by="uji", source_label="CN-UJI")
        await db.credit_notes.insert_one({"id": "cn_g1f", "number": "CN-G1F", "settlement": "store_credit",
                                          "gross_amount": 70_000, "customer_id": "cus_g1f_cn", "entity_id": KSC,
                                          "return_id": "ret_g1f_cn"})
        await sc.backfill_from_credit_notes()
        assert await sc.balance("cus_g1f_cn", KSC) == 70_000
    finally:
        await _kembalikan("retur.store_credit")


# Penjaga statik: pembaca jurnal tidak boleh membandingkan kode akun tetap (pakai `gl_mapping_service.known_codes`).
_POLA = re.compile(r"""account_code["']?\]?\)?\s*(==|!=)\s*(\w+\.)?(ACC_|["'][1-9]-\d{4})"""
                   r"""|["']lines\.account_code["']\s*:\s*((\w+\.)?ACC_|["'][1-9]-\d{4})""")
_BOLEH = {   # berkas → potongan baris: baris jurnal yang BELUM dialihkan (dirakit di fungsi yang sama), bukan pembaca saldo
    "services/gl_service.py": ['stok = [ln for ln in lines if ln.get("account_code") == ACC_PERSEDIAAN'],
}


def test_SSOT11_penjaga_tidak_ada_pembaca_kode_akun_tetap():
    akar = Path(__file__).resolve().parents[1]
    langgar = []
    for f in sorted([*akar.glob("services/**/*.py"), *akar.glob("routers/**/*.py")]):
        rel = f.relative_to(akar).as_posix()
        for i, baris in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if _POLA.search(baris) and not any(b in baris for b in _BOLEH.get(rel, [])):
                langgar.append(f"{rel}:{i}: {baris.strip()}")
    assert not langgar, "\n".join(langgar)
