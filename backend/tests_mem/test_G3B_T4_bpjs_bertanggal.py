"""G3-B T4 — tarif & plafon BPJS bertanggal (jalur gaji; rencana `docs/superpowers/plans/2026-11-29-g3-b-bertanggal-
lokasi.md`; audit 29 Nov 05 §D "hitung ulang slip lama memakai tarif baru").

Kunci `hr.bpjs.*` (9) dan `hr.jkk_classes` bertanggal, nilai lama dokumen HR = nilai awal. Tarif TIDAK diubah (H4): uji
memakai 2 % sebagai tarif SINTETIS BPJS Kesehatan karyawan.

Fixture: karyawan `emp_g3b_t4` (ent_ksc, gaji pokok Rp 5.000.000, TK0, JKK kelas II) disisipkan langsung. Alur (API):
`POST /api/hr/payroll/runs/preview` (hitung ulang tiap panggilan), `PUT /api/config/values`, `PUT /api/hr/settings`.
"Hari ini" dibekukan 15 Jan 2027 (pola PK-46 U5) supaya periode 2027-01 boleh dihitung.

Hitungan tangan (dasar BPJS = gaji pokok Rp 5.000.000, di bawah kedua plafon):
- bawaan: Kesehatan karyawan 1 % = 50.000 · JHT 2 % = 100.000 · JP 1 % = 50.000 → potongan karyawan 200.000;
  perusahaan: Kesehatan 4 % 200.000 + JHT 3,7 % 185.000 + JP 2 % 100.000 + JKK II 0,54 % 27.000 + JKM 0,3 % 15.000
  = 527.000
- nilai lama dokumen HR Kesehatan karyawan 1,5 % → 75.000 (potongan karyawan 225.000)
- tarif sintetis 2 % mulai 1 Jan 2027 → periode 2027-01: 100.000; periode 2026-12 tetap 50.000, juga dihitung ulang
"""
from __future__ import annotations

import datetime as _dt
from datetime import timezone

import pytest

import config_registry as registry
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio

KSC, EMP = "ent_ksc", "emp_g3b_t4"
KES = "hr.bpjs.kes_rate_employee"
BPJS = tuple(f"hr.bpjs.{f}" for f in ("kes_rate_employee", "kes_rate_employer", "kes_ceiling", "jht_rate_employee",
                                       "jht_rate_employer", "jp_rate_employee", "jp_rate_employer", "jp_ceiling",
                                       "jkm_rate_employer")) + ("hr.jkk_classes",)


@pytest.fixture(scope="module")
async def karyawan(db):
    await db.hr_employees.insert_one({
        "id": EMP, "code": "EMP-G3BT4", "name": "Karyawan Uji G3-B T4", "entity_id": KSC, "status": "active",
        "base_salary": 5_000_000, "allowances": [], "ptkp_status": "TK0", "jkk_risk_class": "II",
        "join_date": "2025-01-01", "created_at": "2025-01-01T00:00:00+00:00"})
    return EMP


@pytest.fixture
def jam_2027(monkeypatch):
    from services import book_date
    monkeypatch.setattr(book_date, "_sekarang", lambda: _dt.datetime(2027, 1, 15, 3, 0, tzinfo=timezone.utc))


async def _slip(klien, h, period: str) -> dict:
    r = await klien.post("/api/hr/payroll/runs/preview", headers=h, json={"entity_id": KSC, "period": period})
    assert r.status_code == 200, r.text
    return next(s for s in r.json()["payslips"] if s["employee_id"] == EMP)


async def _bersihkan(db) -> None:
    await db.config_values.delete_many({"key": {"$in": list(BPJS)}})
    await db.system_settings.update_one({"scope": "hr"}, {"$set": {"bpjs.kes_rate_employee": 1.0}})


def test_G3B_T4_U0_kunci_bpjs_bertanggal():
    for k in BPJS:
        e = registry.require(k)
        assert e["bertanggal"] is True and e["awal_dari_lama"] is True, k
        assert {"permission", "scopes", "bertanggal"} <= registry.eksplisit(k), k
    assert registry.default_of(KES) == 1.0 and registry.default_of("hr.bpjs.kes_ceiling") == 12_000_000   # H4


async def test_G3B_T4_U1_slip_hari_ini_sama(klien, kepala_admin, karyawan, db, jam_2027):
    await _bersihkan(db)
    try:
        s = await _slip(klien, kepala_admin, "2026-11")
        assert s["bpjs_emp"] == {"kesehatan": 50_000.0, "jht": 100_000.0, "jp": 50_000.0}
        assert (s["bpjs_emp_total"], s["bpjs_er_total"]) == (200_000.0, 527_000.0)
        # nilai lama dokumen HR (diubah lewat editor lama sebelum kunci bertanggal) tetap dipakai
        await db.system_settings.update_one({"scope": "hr"}, {"$set": {"bpjs.kes_rate_employee": 1.5}})
        s2 = await _slip(klien, kepala_admin, "2026-11")
        assert (s2["bpjs_emp"]["kesehatan"], s2["bpjs_emp_total"]) == (75_000.0, 225_000.0)
    finally:
        await _bersihkan(db)


async def test_G3B_T4_U2_periode_sebelum_tarif_baru_tetap_tarif_lama(klien, kepala_admin, karyawan, db, jam_2027,
                                                                     monkeypatch):
    await _bersihkan(db)
    try:
        r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
            "key": KES, "value": 2.0, "scope_type": "global", "scope_id": "", "reason": "uji G3-B tarif sintetis",
            "effective_from": "2027-01-01"}]})
        assert r.status_code == 200, r.text
        des = await _slip(klien, kepala_admin, "2026-12")
        jan = await _slip(klien, kepala_admin, "2027-01")
        assert des["bpjs_emp"]["kesehatan"] == 50_000.0
        assert jan["bpjs_emp"]["kesehatan"] == 100_000.0

        class _Jam(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return _dt.datetime(2027, 2, 1, tzinfo=timezone.utc)

        monkeypatch.setattr(resolver, "datetime", _Jam)
        await resolver.apply_due_values()
        monkeypatch.setattr(resolver, "datetime", _dt.datetime)
        ulang = await _slip(klien, kepala_admin, "2026-12")     # hitung ulang sesudah tarif baru diterapkan
        assert ulang["bpjs_emp"]["kesehatan"] == 50_000.0
        assert ulang["bpjs_emp_total"] == des["bpjs_emp_total"]
        hr = await db.system_settings.find_one({"scope": "hr"}, {"_id": 0})
        assert hr["bpjs"]["kes_rate_employee"] == 1.0           # tidak diproyeksikan
    finally:
        await _bersihkan(db)


async def test_G3B_T4_U3_editor_lama_menolak_kunci_bertanggal(klien, kepala_admin, db):
    sebelum = await db.system_settings.find_one({"scope": "hr"}, {"_id": 0})
    for isian in ({"bpjs": {"kes_rate_employee": 3.0}}, {"jkk_classes": [{"class": "I", "rate": 1.0}]},
                  {"ptkp_table": {"TK0": 1}}):
        r = await klien.put("/api/hr/settings", headers=kepala_admin, json=isian)
        assert r.status_code == 400, r.text
        assert "Pusat Pengaturan" in r.json()["detail"]
    sesudah = await db.system_settings.find_one({"scope": "hr"}, {"_id": 0})
    assert sesudah.get("bpjs") == sebelum.get("bpjs") and sesudah.get("ptkp_table") == sebelum.get("ptkp_table")
    r = await klien.put("/api/hr/settings", headers=kepala_admin, json={"ter_enabled": True})
    assert r.status_code == 200, r.text
