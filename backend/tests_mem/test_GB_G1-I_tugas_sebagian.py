"""G1-I (temuan X1-15) — tugas terjadwal yang sebagian butirnya gagal tampil "sebagian", bukan berhasil.

Contoh: peringatan anggaran memeriksa 3 PT, satu gagal dihitung → status sebagian, gagal 1; dua PT lain tetap diperiksa.
"""
import uuid

import pytest

pytestmark = pytest.mark.anyio


@pytest.fixture
async def jalankan(aplikasi, db):
    from services import scheduler_service as sch
    ids = []

    async def _run(job_id):
        r = await sch.run_job(job_id, trigger="manual", actor="Uji G1-I")
        ids.append(r["id"])
        return r
    yield _run
    await db.sys_scheduler_runs.delete_many({"id": {"$in": ids}})


def test_U1_hitungan_gagal():
    from services.scheduler_service import jumlah_gagal
    assert jumlah_gagal({"created": 3}) == 0
    assert jumlah_gagal({"gagal": 2}) == 2
    assert jumlah_gagal({"gagal": ["ent_a"], "errors": []}) == 1
    assert jumlah_gagal({"failed": [{"id": 1}, {"id": 2}], "errors": None}) == 2


async def test_U2_anggaran_satu_pt_gagal(jalankan, db, monkeypatch):
    from services import alert_service, budget_service, scheduler_service

    async def _pt():
        return ["ent_ksc", "ent_kanda", "ent_uji_rusak"]
    diperiksa = []

    async def _hitung(scope, year, ent):
        if ent == "ent_uji_rusak":
            raise RuntimeError("data anggaran rusak")
        diperiksa.append(ent)
        return {"alerts": []}
    monkeypatch.setattr(alert_service, "_active_entities", _pt)
    monkeypatch.setattr(budget_service, "budget_vs_actual", _hitung)
    sebelum = (await scheduler_service.summary())["partial_today"]
    r = await jalankan("budget_alert")
    assert (r["status"], r["gagal"], diperiksa) == ("sebagian", 1, ["ent_ksc", "ent_kanda"])
    assert "1 PT gagal dihitung" in r["detail"]
    s = await scheduler_service.summary()
    assert s["partial_today"] == sebelum + 1
    baris = next(j for j in (await scheduler_service.jobs_status())["jobs"] if j["id"] == "budget_alert")
    assert (baris["last_status"], baris["last_gagal"]) == ("sebagian", 1)


async def test_U3_draf_faktur_pajak_gagal_terlihat(jalankan, db, monkeypatch):
    from services import tax_invoice_service as tis
    cid = f"cn_g1i15_{uuid.uuid4().hex[:8]}"
    await db.credit_notes.insert_one({"id": cid, "kind": "credit_note", "number": cid, "status": "posted",
                                      "journal_entry_id": "je_uji", "entity_id": "ent_ksc"})

    async def _rusak(cn):
        raise RuntimeError("uji")
    monkeypatch.setattr(tis, "_draf_retur", _rusak)
    r = await jalankan("tax_draft_backfill")
    await db.credit_notes.delete_one({"id": cid})
    assert r["status"] == "sebagian" and r["gagal"] >= 1 and "gagal dibuat" in r["detail"]


async def test_U4_saldo_pelanggan_gagal_terlihat(jalankan, db, monkeypatch):
    from services import customer_balance_service as cbs
    cid = f"cust_g1i15_{uuid.uuid4().hex[:8]}"
    await db[cbs.COLL].insert_one({"id": cid, "customer_id": cid, "entity_id": "ent_ksc", "stale": True})
    asli = cbs.compute

    async def _compute(c, e, today=None):
        if c == cid:
            raise RuntimeError("uji")
        return await asli(c, e, today)
    monkeypatch.setattr(cbs, "compute", _compute)
    r = await jalankan("customer_balance_overdue")
    await db[cbs.COLL].delete_one({"id": cid})
    assert r["status"] == "sebagian" and r["gagal"] == 1 and r["scanned"] >= 1


async def test_U5_reservasi_dilepas_terbaca(jalankan, monkeypatch):
    from services import inventory_service

    async def _tujuh():
        return 7
    monkeypatch.setattr(inventory_service, "expire_old_reservations", _tujuh)
    r = await jalankan("reservation_expiry")
    assert (r["status"], r["created"], r["scanned"]) == ("success", 7, 7) and "7 pesanan" in r["detail"]


async def test_U6_ekspor_terjadwal_ditolak_terlihat(jalankan, db, monkeypatch):
    from fastapi import HTTPException

    from services import export_schedule as es
    tid = f"xt_g1i15_{uuid.uuid4().hex[:8]}"
    await db.export_templates.insert_one({
        "id": tid, "name": "Stok Harian Uji", "user_id": "u_uji", "spec": {}, "format": "xlsx",
        "schedule": {"active": True, "frequency": "daily", "time": "07:00", "next_run_at": "2020-01-01T00:00:00+00:00"}})

    async def _tolak(t, trigger="schedule"):
        raise HTTPException(409, {"code": "SCHEDULE_FAILED", "message": "uji"})
    monkeypatch.setattr(es, "run_template", _tolak)
    r = await jalankan("export_schedule_dispatch")
    await db.export_templates.delete_one({"id": tid})
    assert r["status"] == "sebagian" and "Stok Harian Uji" in r["detail"]


async def test_U7_riwayat_sebagian_disimpan_selama_riwayat_gagal(aplikasi):
    from services.log_retention import RULES
    r = {x["key"]: x["where"]["status"] for x in RULES if x["key"].startswith("scheduler_runs")}
    assert r == {"scheduler_runs": {"$nin": ["failed", "sebagian"]},
                 "scheduler_runs_failed": {"$in": ["failed", "sebagian"]}}
