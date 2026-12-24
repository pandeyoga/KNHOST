"""G1-I (temuan X1-13) — "hari ini" mulai pukul 00.00 WIB, bukan 07.00 WIB (tanggal UTC).

Jam dibekukan pada 24 Desember 2026 pukul 08.00 WIB (01.00 UTC). Tugas gagal pukul 02.30 WIB 24 Des = 19.30 UTC 23 Des:
dulu tidak terhitung (batas "2026-12-24" UTC), sekarang terhitung; yang gagal pukul 23.30 WIB 23 Des tetap tidak.
"""
import uuid
from datetime import datetime, timezone

import pytest

from services import book_date

pytestmark = pytest.mark.anyio
PUKUL_8 = datetime(2026, 12, 24, 1, 0, tzinfo=timezone.utc)      # 08.00 WIB 24 Des
PUKUL_2 = datetime(2026, 12, 23, 19, 0, tzinfo=timezone.utc)     # 02.00 WIB 24 Des
DINI, KEMARIN = "2026-12-23T19:30:00.000001+00:00", "2026-12-23T16:30:00+00:00"


def test_U1_awal_hari_wib(monkeypatch):
    monkeypatch.setattr(book_date, "_sekarang", lambda: PUKUL_8)
    assert book_date.awal_hari() == "2026-12-23T17:00:00+00:00"
    assert book_date.awal_hari("2026-12-01") == "2026-11-30T17:00:00+00:00"
    assert KEMARIN < book_date.awal_hari() < DINI


async def test_U2_kartu_gagal_hari_ini(aplikasi, db, monkeypatch):
    from services import escalation_service, scheduler_service, wa_alert_service
    monkeypatch.setattr(book_date, "_sekarang", lambda: PUKUL_8)

    async def _angka():
        s = await scheduler_service.summary()
        return (s["runs_today"], s["failed_today"], s["notifications_today"], s["wa"]["today"],
                (await escalation_service.escalation_stats())["today"])
    awal = await _angka()
    ids = []
    for at in (DINI, KEMARIN):
        i = f"g1i13_{uuid.uuid4().hex[:8]}"
        ids.append(i)
        await db.sys_scheduler_runs.insert_one({"id": i, "job_id": "incentive_fact_nightly", "started_at": at,
                                                "status": "failed", "error": "uji"})
        await db.notifications.insert_one({"id": i, "type": "escalation", "created_at": at, "read": False})
        await db.sys_wa_outbox.insert_one({"id": i, "status": "sent", "created_at": at, "dedupe_key": i})
    assert await _angka() == tuple(x + 1 for x in awal)
    assert await wa_alert_service.outbox_stats()
    for k in ("sys_scheduler_runs", "notifications", "sys_wa_outbox"):
        await db[k].delete_many({"id": {"$in": ids}})


async def test_U3_sekali_sehari_dihitung_per_hari_wib(aplikasi, db, monkeypatch):
    """Pemberitahuan pukul 02.00 WIB dan 08.00 WIB hari yang sama = satu; keesokan harinya baru lahir lagi."""
    from services.notification_service import create_notification
    ref = f"g1i13:{uuid.uuid4().hex[:8]}"

    async def _buat(jam):
        monkeypatch.setattr(book_date, "_sekarang", lambda: jam)
        return await create_notification(notif_type="uji_g1i13", title="Uji", body="Uji", ref=ref, dedupe_scope="day")
    assert await _buat(PUKUL_2)
    assert not await _buat(PUKUL_8)
    assert await _buat(datetime(2026, 12, 24, 17, 30, tzinfo=timezone.utc))      # 00.30 WIB 25 Des
    assert await db.notifications.count_documents({"ref": ref}) == 2


async def test_U4_po_terlambat_dan_kontrak_habis_menurut_tanggal_wib(klien, kepala_admin, db, monkeypatch):
    """Pukul 02.00 WIB 24 Des: PO berjanji 23 Des sudah terlambat (dulu belum, tanggal UTC masih 23 Des)."""
    monkeypatch.setattr(book_date, "_sekarang", lambda: PUKUL_2)
    pid = f"po_g1i13_{uuid.uuid4().hex[:8]}"
    await db.purchase_orders.insert_one({"id": pid, "po_number": pid, "entity_id": "ent_ksc", "status": "pending",
                                         "supplier_id": "", "items": [], "expected_delivery_date": "2026-12-23",
                                         "created_at": DINI})
    r = await klien.get("/api/purchase-orders", headers={**kepala_admin, "X-Entity-Id": "ent_ksc"}, params={"late": "1"})
    assert r.status_code == 200, r.text
    baris = r.json()["items"] if isinstance(r.json(), dict) else r.json()
    assert pid in [x["id"] for x in baris]
    await db.purchase_orders.delete_one({"id": pid})
