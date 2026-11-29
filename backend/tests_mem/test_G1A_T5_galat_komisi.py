"""G1-A T5 — PY-07a / 11-D-31: galat mesin komisi saat membuat/menghitung ulang slip gaji dulu ditelan
(`hr_payroll_service._commission_for`: `except Exception: return {}`) sehingga komisi jadi 0 tanpa tanda. Kini galat
dicatat di slip (`commission_error`) dan di proses (`commission_errors`) dengan pesan jelas, dan proses tidak bisa
diajukan, disahkan, atau diposting sampai dihitung ulang tanpa galat.

Rencana `docs/superpowers/plans/2026-11-29-g1-a-uang-cepat.md` Task 5. Bagian "penerima komisi = kategori peran sales"
BUKAN lingkup (paket G2-B).

Persiapan (FIXTURE): PT uji `G1A5` (bagan akun baku); satu karyawan aktif gaji pokok Rp 5.000.000, TK0, BPJS mati,
tertaut akun berperan `sales` (mesin komisi dipanggil). Mesin komisi `sales_force_service.compute_commission` diganti
tiruan: galat (U1–U3, U5) atau Rp 0 (U4). Proses gaji lewat ALUR HTTP.
"""
from __future__ import annotations

import logging

import pytest

from pembantu import pt_uji
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio

RUNS = "/api/hr/payroll/runs"


@pytest.fixture(scope="module")
async def f5(db, akun, kepala_admin):
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await pt_uji("G1A5")
    invalidate_status_cache()
    u = await akun("sales", entitas=(eid,))
    await db.users.update_one({"id": u["id"]}, {"$set": {"name": "Sari Sales G1A5"}})
    await db.hr_employees.insert_one({
        "id": "emp_g1a5", "code": "EMP-G1A5", "name": "Sari Sales G1A5", "entity_id": eid, "user_id": u["id"],
        "status": "active", "base_salary": 5_000_000, "allowances": [], "ptkp_status": "TK0",
        "bpjs_kes_enabled": False, "bpjs_tk_enabled": False, "join_date": "2025-01-01",
        "created_at": "2025-01-01T00:00:00+00:00"})
    return {"eid": eid, "h": {**kepala_admin, "X-Entity-Id": eid}, "period": tanggal_buku()[:7]}


@pytest.fixture
def mesin_rusak(monkeypatch):
    from services import sales_force_service as sf

    async def _rusak(uid, period, entity_id=None):
        raise RuntimeError("uji: data komisi tidak terbaca")
    monkeypatch.setattr(sf, "compute_commission", _rusak)
    return monkeypatch


@pytest.fixture
def mesin_pulih(monkeypatch):
    from services import sales_force_service as sf

    async def _nol(uid, period, entity_id=None):
        return {"total_incentive": 0.0, "commission_raw": 0.0, "carry_in": 0.0, "carry_out": 0.0}
    monkeypatch.setattr(sf, "compute_commission", _nol)
    return monkeypatch


SIMPAN: dict = {}


async def test_G1A_T5_U5_pratinjau_menyebut_galat(klien, f5, mesin_rusak):
    r = await klien.post(f"{RUNS}/preview", headers=f5["h"], json={"entity_id": f5["eid"], "period": f5["period"]})
    assert r.status_code == 200, r.text
    slip = next(s for s in r.json()["payslips"] if s["employee_id"] == "emp_g1a5")
    assert "Komisi gagal dihitung" in slip["commission_error"], slip.get("commission_error")
    assert r.json()["commission_errors"][0]["employee_name"] == "Sari Sales G1A5"


async def test_G1A_T5_U1_galat_tercatat_di_slip_dan_proses(klien, db, f5, mesin_rusak, caplog):
    with caplog.at_level(logging.ERROR):
        r = await klien.post(RUNS, headers=f5["h"], json={"entity_id": f5["eid"], "period": f5["period"]})
    assert r.status_code == 200, r.text
    run = r.json()
    SIMPAN["run"] = run
    slip = next(s for s in run["payslips"] if s["employee_id"] == "emp_g1a5")
    assert slip["commission"] == 0
    assert "Komisi gagal dihitung" in slip["commission_error"] and "data komisi tidak terbaca" in slip["commission_error"]
    assert [(e["employee_id"], e["employee_name"]) for e in run["commission_errors"]] == [
        ("emp_g1a5", "Sari Sales G1A5")]
    assert any("komisi" in rec.getMessage().lower() for rec in caplog.records), [r.getMessage() for r in caplog.records]


async def test_G1A_T5_U2_ajukan_ditolak_menyebut_karyawan(klien, db, f5):
    run = SIMPAN["run"]
    r = await klien.post(f"{RUNS}/{run['id']}/submit", headers=f5["h"], json={})
    assert r.status_code == 409, r.text
    assert "Sari Sales G1A5" in r.json()["detail"] and "hitung ulang" in r.json()["detail"].lower(), r.text
    assert (await db.hr_payroll_runs.find_one({"id": run["id"]}, {"_id": 0}))["status"] == "draft"


async def test_G1A_T5_U3_sahkan_dan_posting_ditolak_tanpa_jurnal(klien, db, f5):
    """Data lama / jalan pintas: proses bertanda galat yang sudah di tahap berikutnya tetap tidak bisa disahkan atau
    diposting (FIXTURE status ditulis langsung)."""
    run = SIMPAN["run"]
    await db.hr_payroll_runs.update_one({"id": run["id"]}, {"$set": {"status": "pending_approval"}})
    r = await klien.post(f"{RUNS}/{run['id']}/approve", headers=f5["h"], json={})
    assert r.status_code == 409 and "Sari Sales G1A5" in r.json()["detail"], r.text
    await db.hr_payroll_runs.update_one({"id": run["id"]}, {"$set": {"status": "approved"}})
    r = await klien.post(f"{RUNS}/{run['id']}/post-gl", headers=f5["h"], json={})
    assert r.status_code == 409 and "Sari Sales G1A5" in r.json()["detail"], r.text
    assert await db.journal_entries.count_documents({"source_type": "payroll_run", "entity_id": f5["eid"]}) == 0
    assert (await db.hr_payroll_runs.find_one({"id": run["id"]}, {"_id": 0}))["status"] == "approved"
    await db.hr_payroll_runs.update_one({"id": run["id"]}, {"$set": {"status": "draft"}})
    await db.hr_payslips.update_many({"run_id": run["id"]}, {"$set": {"status": "draft"}})


def test_G1A_T5_U3b_pesan_jalan_keluar_sesuai_status():
    """Perbaikan putaran 1 — kalimat penahan menunjuk jalan yang benar-benar ada di status proses: draf → hitung ulang;
    diajukan → kembalikan ke draf lalu hitung ulang; disahkan → hanya Batalkan, lalu buat penggajian baru."""
    from services import hr_payroll_service as pay
    galat = [{"employee_id": "e1", "employee_name": "Sari", "message": "Komisi gagal dihitung: x."}]

    def _pesan(status, langkah):
        with pytest.raises(pay.PayrollConflict) as ei:
            pay.tahan_bila_galat_komisi({"number": "PAY-1", "status": status, "commission_errors": galat}, langkah)
        return str(ei.value)
    assert _pesan("draft", "ajukan").endswith("lalu hitung ulang.")
    assert "kembalikan ke draf lalu hitung ulang" in _pesan("pending_approval", "sahkan")
    disahkan = _pesan("approved", "posting")
    assert "kembalikan ke draf" not in disahkan and "batalkan penggajian ini lalu buat penggajian baru" in disahkan, \
        disahkan


async def test_G1A_T5_U4_hitung_ulang_berhasil_lalu_posting_sekali(klien, db, f5, mesin_pulih):
    run = SIMPAN["run"]
    r = await klien.post(f"{RUNS}/{run['id']}/recalculate", headers=f5["h"], json={})
    assert r.status_code == 200, r.text
    j = r.json()
    assert not j.get("commission_errors"), j.get("commission_errors")
    assert all(not s.get("commission_error") for s in j["payslips"])
    for langkah in ("submit", "approve", "post-gl"):
        r = await klien.post(f"{RUNS}/{run['id']}/{langkah}", headers=f5["h"], json={})
        assert r.status_code == 200, (langkah, r.text)
    assert r.json()["status"] == "posted"
    n = await db.journal_entries.count_documents({"source_type": "payroll_run", "entity_id": f5["eid"],
                                                  "status": {"$ne": "void"}})
    assert n == 1
    r = await klien.post(f"{RUNS}/{run['id']}/post-gl", headers=f5["h"], json={})
    assert r.status_code in (400, 409), r.text                     # posting ulang tidak menggandakan
    assert await db.journal_entries.count_documents({"source_type": "payroll_run", "entity_id": f5["eid"],
                                                     "status": {"$ne": "void"}}) == 1
