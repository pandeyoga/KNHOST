"""G1-I (temuan X1-14) — ringkasan harian memuat semua alert sejak ringkasan terakhir terkirim ke nomor itu.

Contoh: ringkasan kemarin terkirim 24 jam lalu. Alert A lahir 20 jam lalu, B 1 menit lalu, C 30 jam lalu (sudah masuk
ringkasan kemarin). Ringkasan hari ini = A + B = 2 (dulu hanya yang lahir sesudah pukul 07.00 WIB).
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.anyio
TEL = "6281299001414"


def _lalu(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()


@pytest.fixture
async def siap(aplikasi, db, monkeypatch):
    from services import digest_service as ds
    uid = f"u_g1i14_{uuid.uuid4().hex[:6]}"
    await db.users.insert_one({"id": uid, "name": "Admin Ringkasan", "email": f"{uid}@uji.id", "role": "admin",
                               "status": "active", "phone": TEL})

    async def _satu(cfg):
        return [{"name": "Admin Ringkasan", "role": "admin", "phone": TEL, "user_id": uid}]
    monkeypatch.setattr(ds, "digest_recipients", _satu)
    asli = ds.wa.raw_settings

    async def _set():
        st = await asli()
        return {**st, "wa": {**st["wa"], "enabled": True, "min_severity": "critical", "delivery_mode": "digest"}}
    monkeypatch.setattr(ds.wa, "raw_settings", _set)

    async def _kirim(cfg, phone, text, notif):
        return {"status": siap_status["s"], "provider": "simulated", "error": "", "message_id": ""}
    siap_status = {"s": "sent"}
    monkeypatch.setattr(ds.wa, "_dispatch", _kirim)
    jenis = f"uji_g1i14_{uuid.uuid4().hex[:6]}"

    async def _alert(**kw):
        i = f"nt_g1i14_{uuid.uuid4().hex[:8]}"
        await db.notifications.insert_one({"id": i, "type": jenis, "title": i, "severity": "critical", "read": False,
                                           "recipient_role": "all", "entity_id": None, "created_at": _lalu(**kw)})

    async def _isi():
        """Jumlah alert uji di ringkasan terakhir yang dibuat."""
        row = await db.sys_wa_outbox.find_one({"to": TEL}, {"_id": 0}, sort=[("created_at", -1)])
        s = await ds.summarize_for(uid, "admin", row["digest_since"], 1, row["digest_until"])
        return next((g["count"] for g in s["groups"] if g["type"] == jenis), 0), row

    async def _lepas_hari():
        await db.sys_digest_claims.delete_many({"key": {"$regex": TEL}})
        await db.sys_wa_outbox.update_many({"to": TEL}, {"$set": {"dedupe_key": uuid.uuid4().hex}})
    yield ds, _alert, _isi, _lepas_hari, siap_status
    await db.users.delete_one({"id": uid})
    await db.sys_wa_outbox.delete_many({"to": TEL})
    await db.sys_digest_claims.delete_many({"key": {"$regex": TEL}})
    await db.notifications.delete_many({"type": jenis})


async def test_U1_sejak_ringkasan_terakhir(siap, db):
    ds, alert, isi, _, _ = siap
    await db.sys_wa_outbox.insert_one({"id": "wa_g1i14_lama", "to": TEL, "notif_type": "daily_digest", "status": "sent",
                                       "dedupe_key": "g1i14-lama", "created_at": _lalu(hours=24)})
    await alert(hours=20)
    await alert(minutes=1)
    await alert(hours=30)
    r = await ds.job_daily_digest()
    assert r["created"] == 1, r
    n, row = await isi()
    assert n == 2 and row["digest_since"] < _lalu(hours=23) and "Sejak " in row["text"]
    assert (await ds.job_daily_digest())["created"] == 0            # sekali per nomor per hari


async def test_U2_ringkasan_gagal_terkirim_isinya_ikut_lagi(siap, db):
    ds, alert, isi, lepas_hari, status = siap
    await alert(hours=3)
    status["s"] = "failed"
    await ds.job_daily_digest()
    await lepas_hari()
    status["s"] = "sent"
    await alert(minutes=1)
    assert (await ds.job_daily_digest())["created"] == 1
    assert (await isi())[0] == 2
    await lepas_hari()                                                # terkirim → berikutnya tidak mengulang
    await alert(seconds=0)
    assert (await ds.job_daily_digest())["created"] == 1
    assert (await isi())[0] == 1


async def test_U3_ringkasan_lama_sekali_dibatasi_tujuh_hari(siap, db):
    ds, alert, isi, _, _ = siap
    await db.sys_wa_outbox.insert_one({"id": "wa_g1i14_tua", "to": TEL, "notif_type": "daily_digest", "status": "sent",
                                       "dedupe_key": "g1i14-tua", "created_at": _lalu(days=40)})
    await alert(days=10)
    await alert(days=5)
    assert (await ds.job_daily_digest())["created"] == 1
    assert (await isi())[0] == 1
