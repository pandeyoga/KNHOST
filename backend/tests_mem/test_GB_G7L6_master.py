"""G7-L6 — isi baru untuk layar pengaturan: satu hari libur untuk beberapa PT, contoh mutasi yang akan kena aturan bank,
dan jumlah pelanggan yang mensyaratkan sebuah grade (akibat menonaktifkan disebut sebelum tombol ditekan).
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
BA = "ba_g7l6"


async def _h(sesi, pt, email="admin@kainnusantara.id"):
    return await sesi(email, entitas=pt)


async def test_satu_hari_libur_untuk_beberapa_pt(klien, sesi, db):
    h = await _h(sesi, KSC)
    isi = {"date": "2027-08-17", "name": "Hari Kemerdekaan", "kind": "nasional", "entity_ids": [KSC, KANDA]}
    r = await klien.post("/api/hr/holidays", headers=h, json=isi)
    assert r.status_code == 200, r.text
    assert {x["entity_id"] for x in r.json()["dibuat"]} == {KSC, KANDA} and r.json()["dilewati"] == []
    assert await db.hr_holidays.count_documents({"date": "2027-08-17", "entity_id": {"$in": [KSC, KANDA]}}) == 2
    assert await db.audit_logs.count_documents({"action": "hr_holiday_created", "entity_id": {
        "$in": [x["id"] for x in r.json()["dibuat"]]}}) == 2
    # Sebagian PT sudah punya tanggal itu: yang belum tetap dibuat, yang sudah disebut dan tidak digandakan.
    await db.hr_holidays.delete_one({"date": "2027-08-17", "entity_id": KANDA})
    r = await klien.post("/api/hr/holidays", headers=h, json=isi)
    assert r.status_code == 200 and [x["entity_id"] for x in r.json()["dibuat"]] == [KANDA], r.text
    assert [x["entity_id"] for x in r.json()["dilewati"]] == [KSC] and "sudah" in r.json()["dilewati"][0]["alasan"]
    # Semua PT sudah punya: ditolak seperti satu PT.
    assert (await klien.post("/api/hr/holidays", headers=h, json=isi)).status_code == 409


async def test_hari_libur_beberapa_pt_menghormati_cakupan(klien, sesi, db):
    """Tampilan "Semua PT" tetap hanya untuk melihat (409); dari satu PT, PT di luar tugas pelaku menolak seluruhnya."""
    isi = {"date": "2027-08-18", "name": "Cuti bersama", "kind": "cuti_bersama"}
    r = await klien.post("/api/hr/holidays", headers=await _h(sesi, "all"), json={**isi, "entity_ids": [KANDA]})
    assert r.status_code == 409, r.text
    h = await _h(sesi, KSC)
    r = await klien.post("/api/hr/holidays", headers=h, json={**isi, "entity_ids": [KANDA, KANDA]})
    assert r.status_code == 200 and [x["entity_id"] for x in r.json()["dibuat"]] == [KANDA], r.text
    r = await klien.post("/api/hr/holidays", headers=h, json={**isi, "date": "2027-08-19", "entity_ids": [KSC, "ent_tidak_ada"]})
    assert r.status_code == 403, r.text
    assert await db.hr_holidays.count_documents({"date": "2027-08-19"}) == 0


async def test_contoh_mutasi_yang_akan_kena_aturan(klien, sesi, db):
    h = await _h(sesi, KSC)
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA Giro Uji", "account_type": "bank", "cash_type": "bank", "bank_name": "BCA",
                                       "entity_id": KSC, "is_active": True, "status": "active", "opening_balance": 0})
    dasar = {"bank_account_id": BA, "entity_id": KSC, "direction": "in", "desc_key": "toko maju trsf", "status": "unmatched",
             "counterparty": "TOKO MAJU", "description": "TRSF E-BANKING TOKO MAJU", "amount": 1000000.0}
    await db.bank_statement_lines.insert_many([
        {**dasar, "id": "stl_g1", "stmt_date": "2026-11-01"}, {**dasar, "id": "stl_g2", "stmt_date": "2026-11-20"},
        {**dasar, "id": "stl_g3", "stmt_date": "2026-11-10", "status": "matched"},
        {**dasar, "id": "stl_g4", "stmt_date": "2026-11-11", "direction": "out"},
        {**dasar, "id": "stl_g5", "stmt_date": "2026-11-12", "desc_key": "lain"},
        {**dasar, "id": "stl_g6", "stmt_date": "2026-11-13", "entity_id": KANDA},
    ])
    await db.bank_match_rules.insert_one({"id": "bmr_g7l6", "entity_id": KSC, "bank_account_id": BA, "desc_key": "toko maju trsf",
                                          "direction": "in", "status": "suggested", "hits": 3, "counterparty": "TOKO MAJU"})
    r = await klien.get("/api/bank-reconciliation/rules/bmr_g7l6/matches", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["waiting"] == 2 and d["matched"] == 1 and d["account_name"] == "BCA Giro Uji"
    assert [x["id"] for x in d["rows"]] == ["stl_g2", "stl_g1"]          # terbaru dulu, hanya yang belum tercocok
    assert set(d["rows"][0]) >= {"id", "stmt_date", "description", "amount", "direction"}
    # Hanya melihat: status aturan dan mutasi tidak berubah.
    assert (await db.bank_match_rules.find_one({"id": "bmr_g7l6"}))["status"] == "suggested"
    assert (await klien.get("/api/bank-reconciliation/rules/tidak_ada/matches", headers=h)).status_code == 404
    assert (await klien.get("/api/bank-reconciliation/rules/bmr_g7l6/matches", headers=await _h(sesi, KANDA))).status_code == 403


async def test_daftar_grade_menyebut_pelanggan_yang_mensyaratkan(klien, sesi, db):
    h = await _h(sesi, KSC)
    await db.customer_grade_rules.insert_many([{"id": f"cgr_g7l6_{i}", "customer_id": f"c{i}", "min_grade": "A1"} for i in range(2)])
    g = {x["code"]: x for x in (await klien.get("/api/master/grades", headers=h)).json()}
    assert g["A1"]["customers_minimum"] >= 2 and "rolls_using" in g["A1"]


async def test_keadaan_mesin_pengingat_ditulis_jujur(klien, sesi, db):
    """Mesin dianggap hidup bila proses mana pun masih memberi tanda; tanda basi atau tidak ada = tidak berjalan."""
    h = await _h(sesi, KSC)
    import time
    await db.system_settings.update_one({"scope": "alerts"}, {"$set": {"lock": {"owner": "server-lain:1", "heartbeat": time.time()}}}, upsert=True)
    await db.sys_scheduler_runs.insert_many([
        {"id": "srun_g7l6_a", "job_id": "ar_overdue", "trigger": "schedule", "status": "success", "started_at": "2099-01-01T01:00:00+00:00"},
        {"id": "srun_g7l6_b", "job_id": "ar_overdue", "trigger": "manual", "status": "success", "started_at": "2099-01-02T01:00:00+00:00"}])
    d = (await klien.get("/api/scheduler/jobs", headers=h)).json()
    assert d["engine_alive"] is True and d["last_auto_run_at"].startswith("2099-01-01")
    await db.system_settings.update_one({"scope": "alerts"}, {"$set": {"lock.heartbeat": time.time() - 86400}})
    d = (await klien.get("/api/scheduler/jobs", headers=h)).json()
    assert d["engine_alive"] is d["running"] and d["engine_seen_at"]
    await db.sys_scheduler_runs.delete_many({"id": {"$in": ["srun_g7l6_a", "srun_g7l6_b"]}})
    await db.system_settings.update_one({"scope": "alerts"}, {"$unset": {"lock": ""}})
