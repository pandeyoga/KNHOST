"""G3-B T5 — aturan lembur bertanggal (jalur gaji; rencana `docs/superpowers/plans/2026-11-29-g3-b-bertanggal-lokasi.md`;
audit 29 Nov 05 §D "denda/lembur periode lalu berubah saat dihitung ulang").

Kunci lembur `hr.overtime.*` (6; tanpa `hitung_absensi`) bertanggal, nilai lama dokumen HR = nilai awal. Pengali
TIDAK diubah (H4): uji memakai 2,0 sebagai pengali SINTETIS.

Fixture: karyawan `emp_g3b_t5` (ent_ksc, gaji pokok Rp 5.000.000) + pengajuan lembur disetujui 2 jam pada 10 Des 2026
dan 7 Jan 2027 (disisipkan langsung). Alur (API): `PUT /api/config/values`, `POST /api/hr/payroll/runs/preview`.
"Hari ini" dibekukan 15 Jan 2027 (pola PK-46 U5).

Hitungan tangan (cara hitung flat, pembagi 173, dasar lembur = gaji pokok):
  upah sejam = 5.000.000 ÷ 173 = 28.901,734…
  pengali 1,5 (bawaan): 2 jam × 1,5 = 3 jam-upah × 28.901,734 = 86.705,20
  pengali sintetis 2,0 mulai 1 Jan 2027: 2 × 2,0 = 4 × 28.901,734 = 115.606,94 (hanya periode 2027-01)
"""
from __future__ import annotations

import datetime as _dt
from datetime import timezone

import pytest

import config_registry as registry
from services import config_resolver as resolver
from services import hr_pay_rules

pytestmark = pytest.mark.anyio

KSC, EMP = "ent_ksc", "emp_g3b_t5"
LEMBUR = ("hr.overtime.multiplier", "hr.overtime.hours_divisor", "hr.overtime.sumber", "hr.overtime.ambang_menit",
          "hr.overtime.mode", "hr.overtime.work_days_per_week")


@pytest.fixture(scope="module")
async def karyawan(db):
    await db.hr_employees.insert_one({
        "id": EMP, "code": "EMP-G3BT5", "name": "Karyawan Uji G3-B T5", "entity_id": KSC, "status": "active",
        "base_salary": 5_000_000, "allowances": [], "ptkp_status": "TK0", "jkk_risk_class": "II",
        "join_date": "2025-01-01", "created_at": "2025-01-01T00:00:00+00:00"})
    for period, tgl in (("2026-12", "2026-12-10"), ("2027-01", "2027-01-07")):
        await db.hr_overtime.insert_one({"id": f"ot_g3b_{period}", "employee_id": EMP, "entity_id": KSC,
                                         "status": "approved", "period": period, "date": tgl, "minutes": 120,
                                         "rate_basis": "normal", "number": f"OT-G3B-{period}"})
    return EMP


@pytest.fixture
def jam_2027(monkeypatch):
    from services import book_date
    monkeypatch.setattr(book_date, "_sekarang", lambda: _dt.datetime(2027, 1, 15, 3, 0, tzinfo=timezone.utc))


async def _bersihkan(db) -> None:
    await db.config_values.delete_many({"key": {"$in": list(LEMBUR)}})


async def _put(klien, h, key, value, effective_from):
    r = await klien.put("/api/config/values", headers=h, json={"items": [{
        "key": key, "value": value, "scope_type": "global", "scope_id": "", "reason": "uji G3-B lembur sintetis",
        "effective_from": effective_from}]})
    assert r.status_code == 200, r.text


def test_G3B_T5_U0_kunci_lembur_bertanggal():
    for k in LEMBUR:
        e = registry.require(k)
        assert e["bertanggal"] is True and e["awal_dari_lama"] is True, k
        assert {"permission", "scopes", "bertanggal"} <= registry.eksplisit(k), k
    assert registry.default_of("hr.overtime.multiplier") == 1.5                     # H4
    # kunci aturan hitung gaji lain (prorata, potongan) TIDAK bertanggal; cara hitung menit lembur absensi juga tidak:
    # berlaku untuk absensi yang DICATAT sesudah diubah (PY-T3 U15), bukan menurut tanggal absensinya.
    assert registry.require("hr.prorata_masuk_keluar")["bertanggal"] is False
    assert registry.require("hr.overtime.hitung_absensi")["bertanggal"] is False


async def test_G3B_T5_U1_aturan_menurut_tanggal(aplikasi, db, monkeypatch):
    await _bersihkan(db)
    try:
        sekarang = await hr_pay_rules.rules(KSC)
        assert (sekarang["lembur_pengali"], sekarang["lembur_mode"]) == (1.5, "bertingkat")
        await resolver.set_value("hr.overtime.multiplier", 2.0, reason="uji G3-B", effective_from="2027-01-01")
        assert (await hr_pay_rules.rules(KSC, "2026-12-31"))["lembur_pengali"] == 1.5
        assert (await hr_pay_rules.rules(KSC, "2027-01-31"))["lembur_pengali"] == 2.0

        class _Jam(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return _dt.datetime(2027, 2, 1, tzinfo=timezone.utc)

        monkeypatch.setattr(resolver, "datetime", _Jam)
        await resolver.apply_due_values()
        monkeypatch.setattr(resolver, "datetime", _dt.datetime)
        assert (await hr_pay_rules.rules(KSC, "2026-12-31"))["lembur_pengali"] == 1.5
    finally:
        await _bersihkan(db)


async def test_G3B_T5_U2_slip_memakai_pengali_periodenya(klien, kepala_admin, karyawan, db, jam_2027):
    await _bersihkan(db)
    try:
        await _put(klien, kepala_admin, "hr.overtime.mode", "flat", "2020-01-01")
        await _put(klien, kepala_admin, "hr.overtime.multiplier", 2.0, "2027-01-01")

        async def _slip(period):
            r = await klien.post("/api/hr/payroll/runs/preview", headers=kepala_admin,
                                 json={"entity_id": KSC, "period": period})
            assert r.status_code == 200, r.text
            return next(s for s in r.json()["payslips"] if s["employee_id"] == EMP)

        des, jan = await _slip("2026-12"), await _slip("2027-01")
        assert (des["overtime_min"], des["overtime"]) == (120, 86_705.2)
        assert (jan["overtime_min"], jan["overtime"]) == (120, 115_606.94)
        assert (des["pay_rules"]["lembur_pengali"], jan["pay_rules"]["lembur_pengali"]) == (1.5, 2.0)
    finally:
        await _bersihkan(db)


# ── U3 (perbaikan putaran 1, catatan peninjau) — nilai lembur lama di dokumen HR tetap terbaca ──────────────────────
# Fixture: dokumen HR lama (sebelum kunci bertanggal, tanpa layar) `overtime.mode = "flat"`, `overtime.multiplier = 2.5`,
# `overtime.work_days_per_week = 6`. Hari ini dan periode lampau membaca nilai itu (nilai awal); jadwal pengali 3,0 mulai
# 1 Jan 2027 hanya mengubah periode sejak tanggal itu.
async def test_G3B_T5_U3_nilai_lama_dokumen_hr_terbaca(aplikasi, db):
    await _bersihkan(db)
    lama = {"overtime.mode": "flat", "overtime.multiplier": 2.5, "overtime.work_days_per_week": 6}
    await db.system_settings.update_one({"scope": "hr"}, {"$set": lama})
    try:
        for tanggal in (None, "2026-06-30"):
            rl = await hr_pay_rules.rules(KSC, tanggal)
            assert (rl["lembur_mode"], rl["lembur_pengali"], rl["six_day"]) == ("flat", 2.5, True), tanggal
        await resolver.set_value("hr.overtime.multiplier", 3.0, reason="uji G3-B", effective_from="2027-01-01")
        assert (await hr_pay_rules.rules(KSC, "2026-12-31"))["lembur_pengali"] == 2.5
        assert (await hr_pay_rules.rules(KSC, "2027-01-31"))["lembur_pengali"] == 3.0
        with pytest.raises(ValueError):   # tanggal salah tidak ditelan menjadi bawaan registry
            await hr_pay_rules.rules(KSC, "bukan tanggal")
    finally:
        await _bersihkan(db)
        await db.system_settings.update_one({"scope": "hr"}, {"$unset": {"overtime.mode": "",
                                                                       "overtime.work_days_per_week": ""},
                                                            "$set": {"overtime.multiplier": 1.5}})
