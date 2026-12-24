"""G7-L5 — daftar SDM berhalaman dari server (hanya tampilan): karyawan, kehadiran + belum absen, cuti + sisa cuti, lembur,
proses gaji, dan slip gaji.

Yang dijaga: tanpa `page` jawabannya tetap array; jumlah per status (`counts`) sama dengan isi daftarnya; cakupan PT berlaku;
data pribadi yang disembunyikan menurut izin tetap tersembunyi, termasuk lewat kotak cari.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
TGL = "2026-11-10"            # Selasa, hari kerja biasa


def _orang(i: int, nama: str, entity: str = KSC, **beda):
    return {"id": f"emp_gl5_{entity}_{i}", "code": f"GL5-{i:03d}", "name": nama, "entity_id": entity, "status": "active",
            "nik": f"32010{i:011d}", "phone": f"0812000{i}", "bank_acc_no": f"77{i:08d}", "base_salary": 5_000_000 + i, "join_date": "2026-01-01",
            "created_at": f"2026-01-0{i}T00:00:00+00:00", **beda}


@pytest.fixture(scope="module")
async def siap(db):
    await db.hr_employees.delete_many({})
    await db.hr_attendance.delete_many({})
    await db.hr_holidays.delete_many({})
    await db.hr_employees.insert_many([
        _orang(1, "Citra Dewi"), _orang(2, "Andi Wijaya"), _orang(3, "Budi Utomo", status="resigned"),
        _orang(4, "Dina Sari"), _orang(5, "Eka Putra", join_date="2026-12-01"), _orang(6, "Fajar", entity=KANDA)])


async def test_karyawan_berhalaman_dan_data_pribadi_tersembunyi(klien, db, kepala_admin, siap, akun, sesi, peran_tanpa_acuan):
    kepala = {**kepala_admin, "X-Entity-Id": KSC}
    polos = (await klien.get("/api/hr/employees", headers=kepala)).json()
    assert isinstance(polos, list) and len(polos) == 5
    r = (await klien.get("/api/hr/employees", headers=kepala, params={"page": 1, "page_size": 3})).json()
    assert [e["name"] for e in r["items"]] == ["Andi Wijaya", "Budi Utomo", "Citra Dewi"]
    assert r["total"] == 5 and r["counts"] == {"active": 4, "resigned": 1}
    r = (await klien.get("/api/hr/employees", headers=kepala, params={"page": 1, "status": "resigned"})).json()
    assert [e["name"] for e in r["items"]] == ["Budi Utomo"] and r["counts"]["active"] == 4
    nik = _orang(2, "")["nik"]
    r = (await klien.get("/api/hr/employees", headers=kepala, params={"page": 1, "q": nik})).json()
    assert [e["name"] for e in r["items"]] == ["Andi Wijaya"]

    lihat = await sesi(await akun(await peran_tanpa_acuan({"hr": ["view"]}, label="SDM lihat G7L5")))
    r = (await klien.get("/api/hr/employees", headers=lihat, params={"page": 1, "q": "andi"})).json()
    assert r["total"] == 1 and r["items"][0]["pii_redacted"] is True
    assert r["items"][0]["base_salary"] is None and r["items"][0]["bank_acc_no"] is None
    r = (await klien.get("/api/hr/employees", headers=lihat, params={"page": 1, "q": _orang(2, "")["bank_acc_no"]})).json()
    assert r["total"] == 0
    # NIK ikut disembunyikan server (layar sejak dulu menulis "•••"), di daftar, rincian, dan kedua kotak cari
    r = (await klien.get("/api/hr/employees", headers=lihat, params={"page": 1, "q": nik})).json()
    assert r["total"] == 0
    assert (await klien.get("/api/hr/employees", headers=lihat, params={"search": nik})).json() == []
    assert [e["name"] for e in (await klien.get("/api/hr/employees", headers=lihat, params={"search": "andi"})).json()] == ["Andi Wijaya"]
    assert len((await klien.get("/api/hr/employees", headers=kepala, params={"search": nik})).json()) == 1
    rinci = (await klien.get(f"/api/hr/employees/emp_gl5_{KSC}_2", headers=lihat)).json()
    assert rinci["nik"] is None and rinci["phone"] == "08120002"


async def test_kehadiran_belum_absen(klien, db, kepala_admin, siap):
    kepala = {**kepala_admin, "X-Entity-Id": KSC}
    await db.hr_attendance.insert_one({"id": "att_gl5_1", "employee_id": f"emp_gl5_{KSC}_1", "employee_name": "Citra Dewi",
                                       "employee_code": "GL5-001", "entity_id": KSC, "date": TGL, "status": "hadir"})
    await db.hr_leave_requests.insert_one({"id": "lv_gl5_c", "employee_id": f"emp_gl5_{KSC}_4", "employee_name": "Dina Sari",
                                           "entity_id": KSC, "status": "approved", "leave_type": "cuti_tahunan", "days": 1,
                                           "date_from": TGL, "date_to": TGL, "created_at": "2026-11-01T00:00:00+00:00"})
    p = {"page": 1, "date_from": TGL, "date_to": TGL, "belum_absen": 1}
    r = (await klien.get("/api/hr/attendance", headers=kepala, params=p)).json()
    assert r["total"] == 1 and r["counts"] == {"hadir": 1}
    # Andi saja: Budi sudah keluar, Dina cuti, Eka belum masuk kerja, Fajar di PT lain
    assert [x["employee_name"] for x in r["belum_absen"]["items"]] == ["Andi Wijaya"]
    assert r["belum_absen"]["total"] == 1 and r["belum_absen"]["cuti"] == 1 and r["belum_absen"]["libur"] == ""
    assert not {"base_salary", "nik", "phone"} & set(r["belum_absen"]["items"][0])
    assert "belum_absen" not in (await klien.get("/api/hr/attendance", headers=kepala, params={"page": 1, "date_from": TGL, "date_to": TGL})).json()
    assert isinstance((await klien.get("/api/hr/attendance", headers=kepala, params={"date_from": TGL, "date_to": TGL})).json(), list)

    await db.hr_holidays.insert_one({"id": "hol_gl5", "entity_id": KSC, "date": TGL, "name": "Cuti bersama"})
    r = (await klien.get("/api/hr/attendance", headers=kepala, params=p)).json()
    assert r["belum_absen"]["total"] == 0 and r["belum_absen"]["libur"] == "Cuti bersama"


async def test_cuti_membawa_sisa_dan_lembur_berhalaman(klien, db, kepala_admin, siap):
    kepala = {**kepala_admin, "X-Entity-Id": KSC}
    eid = f"emp_gl5_{KSC}_2"
    await db.hr_leave_balances.insert_one({"id": "bal_gl5", "employee_id": eid, "entity_id": KSC, "year": 2026,
                                           "entitlement": 12, "used": 2, "pending": 3, "remaining": 10})
    await db.hr_leave_requests.insert_many([
        {"id": f"lv_gl5_{i}", "employee_id": eid, "employee_name": "Andi Wijaya", "entity_id": KSC, "status": st, "leave_type": "cuti_tahunan",
         "days": 3, "reason": alasan, "date_from": f"2026-11-1{i}", "date_to": f"2026-11-1{i}", "created_at": f"2026-11-0{i}T00:00:00+00:00"}
        for i, st, alasan in ((1, "pending", "Pulang kampung"), (2, "rejected", "Acara keluarga"))])
    r = (await klien.get("/api/hr/leave-requests", headers=kepala, params={"page": 1, "q": "kampung"})).json()
    assert r["total"] == 1 and r["counts"] == {"pending": 1}
    baris = r["items"][0]
    assert baris["memotong_cuti"] is True
    assert (baris["saldo"]["remaining"], baris["saldo"]["sesudah"]) == (10, 7)
    assert isinstance((await klien.get("/api/hr/leave-requests", headers=kepala)).json(), list)

    await db.hr_overtime.insert_many([
        {"id": f"ot_gl5_{i}", "employee_id": eid, "employee_name": "Andi Wijaya", "entity_id": KSC, "status": st, "hours": 2,
         "period": "2026-11", "date": f"2026-11-0{i}", "reason": "Kejar kirim"} for i, st in ((1, "pending"), (2, "approved"))])
    r = (await klien.get("/api/hr/overtime", headers=kepala, params={"page": 1})).json()
    assert r["counts"] == {"pending": 1, "approved": 1} and r["items"][0]["id"] == "ot_gl5_2"


async def test_proses_gaji_dan_slip_berhalaman(klien, db, kepala_admin, siap):
    kepala = {**kepala_admin, "X-Entity-Id": KSC}
    await db.hr_payroll_runs.insert_many([
        {"id": f"run_gl5_{i}", "number": f"KSC/PAY-GL5-{i}", "entity_id": ent, "period": f"2026-0{i}", "status": st,
         "created_at": f"2026-11-0{i}T00:00:00+00:00"}
        for i, ent, st in ((1, KSC, "paid"), (2, KSC, "draft"), (3, KANDA, "draft"))])
    await db.hr_payslips.insert_many([
        {"id": f"slip_gl5_{i}", "run_id": f"run_gl5_{i}", "number": f"SLIP-GL5-{i}", "employee_id": f"emp_gl5_{KSC}_2",
         "employee_name": "Andi Wijaya", "entity_id": ent, "period": f"2026-0{i}", "status": "draft"}
        for i, ent in ((1, KSC), (2, KSC), (3, KANDA))])
    r = (await klien.get("/api/hr/payroll/runs", headers=kepala, params={"page": 1})).json()
    assert [x["id"] for x in r["items"]] == ["run_gl5_2", "run_gl5_1"] and r["counts"] == {"paid": 1, "draft": 1}
    r = (await klien.get("/api/hr/payslips", headers=kepala, params={"page": 1, "q": "andi", "period": "2026-01"})).json()
    assert [x["id"] for x in r["items"]] == ["slip_gl5_1"]
    assert len((await klien.get("/api/hr/payslips", headers=kepala)).json()) == 2


async def test_simpan_tanpa_izin_data_pribadi_tidak_mengosongkan_yang_tersembunyi(klien, db, siap, akun, sesi, peran_tanpa_acuan):
    """Formulir mengirim balik isian yang disembunyikan sebagai kosong; nilai yang tersimpan harus tetap utuh."""
    eid = f"emp_gl5_{KSC}_4"
    await db.hr_employees.update_one({"id": eid}, {"$set": {"npwp": "123", "bank_name": "Bank Uji"}})
    ubah = await sesi(await akun(await peran_tanpa_acuan({"hr": ["view", "update"]}, label="SDM ubah G7L5")))
    sebelum = await db.hr_employees.find_one({"id": eid}, {"_id": 0})
    lihat = (await klien.get(f"/api/hr/employees/{eid}", headers=ubah)).json()
    r = await klien.patch(f"/api/hr/employees/{eid}", headers=ubah, json={"data": {
        **{k: lihat.get(k) for k in ("nik", "npwp", "bank_name", "bank_acc_no")}, "phone": "0899"}})
    assert r.status_code == 200, r.text
    sesudah = await db.hr_employees.find_one({"id": eid}, {"_id": 0})
    assert sesudah["phone"] == "0899"
    assert all(sesudah[k] == sebelum[k] for k in ("nik", "npwp", "bank_name", "bank_acc_no"))
    # nilai baru yang memang diketik tetap tersimpan
    await klien.patch(f"/api/hr/employees/{eid}", headers=ubah, json={"data": {"bank_name": "Bank Baru"}})
    assert (await db.hr_employees.find_one({"id": eid}))["bank_name"] == "Bank Baru"
