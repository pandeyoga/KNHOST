"""G1-I (temuan X1-14) — ringkasan harian memuat semua alert sejak ringkasan terakhir terkirim ke nomor itu.

Contoh: ringkasan kemarin terkirim 24 jam lalu. Alert A lahir 20 jam lalu, B 1 menit lalu, C 30 jam lalu (sudah masuk
ringkasan kemarin). Ringkasan hari ini = A + B = 2 (dulu hanya yang lahir sesudah pukul 07.00 WIB).

Putaran 2: kiriman yang gagal dihitung gagal dan hanya yang gagal diulang pada hari itu (P2_3); semua alert pada
jendelanya terhitung, tanpa batas 1.000 (K3).
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.anyio
TEL, TEL2 = "6281299001414", "6281299001415"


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


async def _dua_penerima(siap, monkeypatch):
    """Dua nomor; status kirim per nomor diatur lewat kamus yang dikembalikan, kiriman tercatat di daftar kedua."""
    ds = siap[0]
    status, kiriman = {TEL: "sent", TEL2: "sent"}, []
    asli = ds.digest_recipients

    async def _dua(cfg):
        (a,) = await asli(cfg)
        return [a, {**a, "name": "PIC Uji", "phone": TEL2, "user_id": None}]

    async def _kirim(cfg, phone, text, notif):
        kiriman.append(phone)
        return {"status": status[phone], "provider": "simulated", "message_id": "",
                "error": "" if status[phone] == "sent" else "nomor tidak terjangkau"}
    monkeypatch.setattr(ds, "digest_recipients", _dua)
    monkeypatch.setattr(ds.wa, "_dispatch", _kirim)
    return status, kiriman


@pytest.fixture
async def bersih_dua(aplikasi, db):
    yield
    for coll, field in ((db.sys_wa_outbox, "to"), (db.sys_digest_claims, "key")):
        await coll.delete_many({field: {"$regex": TEL2}})
    await db.sys_scheduler_runs.delete_many({"actor": "Uji ringkasan"})


async def test_P2_3_U4_sebagian_gagal_lalu_hanya_yang_gagal_diulang(siap, bersih_dua, db, monkeypatch):
    """Dua penerima, satu gagal: status "sebagian" 1 terkirim 1 gagal. Dijalankan lagi: hanya nomor yang gagal dikirimi,
    barisnya diperbarui (bukan ditambah). Ketiga kalinya: tidak ada yang dikirim."""
    from services import scheduler_service as sch
    status, kiriman = await _dua_penerima(siap, monkeypatch)
    await siap[1](hours=3)
    status[TEL2] = "failed"
    r = await sch.run_job("daily_digest", trigger="manual", actor="Uji ringkasan")
    assert (r["status"], r["created"], r["gagal"]) == ("sebagian", 1, 1), r
    gagal = await db.sys_wa_outbox.find_one({"to": TEL2}, {"_id": 0})
    assert (gagal["status"], gagal["error"], gagal["sent_at"]) == ("failed", "nomor tidak terjangkau", "")
    status[TEL2] = "sent"
    kiriman.clear()
    r = await sch.run_job("daily_digest", trigger="manual", actor="Uji ringkasan")
    assert (kiriman, r["status"], r["created"], r["gagal"]) == ([TEL2], "success", 1, 0), r
    baris = await db.sys_wa_outbox.find({"to": TEL2}, {"_id": 0}).to_list(None)
    assert [(b["id"], b["status"], b["error"], bool(b["sent_at"])) for b in baris] == [(gagal["id"], "sent", "", True)]
    kiriman.clear()
    r = await sch.run_job("daily_digest", trigger="manual", actor="Uji ringkasan")
    assert (kiriman, r["status"], r["created"]) == ([], "success", 0)


async def test_P2_3_U5_semua_gagal_berstatus_gagal(siap, bersih_dua, db, monkeypatch):
    from services import scheduler_service as sch
    status, kiriman = await _dua_penerima(siap, monkeypatch)
    await siap[1](hours=3)
    status.update({TEL: "failed", TEL2: "failed"})
    r = await sch.run_job("daily_digest", trigger="manual", actor="Uji ringkasan")
    assert (r["status"], r["created"], r["gagal"], r["scanned"]) == ("failed", 0, 2, 2) and "2 ringkasan" in r["error"]
    status.update({TEL: "sent", TEL2: "sent"})
    r = await sch.run_job("daily_digest", trigger="manual", actor="Uji ringkasan")
    assert (r["status"], r["created"], sorted(kiriman)) == ("success", 2, sorted([TEL, TEL2] * 2))


async def test_P2_3_U6_galat_satu_penerima_tidak_menghentikan_yang_lain(siap, bersih_dua, db, monkeypatch):
    ds = siap[0]
    _, kiriman = await _dua_penerima(siap, monkeypatch)
    await siap[1](hours=3)
    asli, rusak = ds.summarize_for, {"ya": True}

    async def _isi(user_id, *a, **k):
        if user_id and rusak["ya"]:
            raise RuntimeError("uji")
        return await asli(user_id, *a, **k)
    monkeypatch.setattr(ds, "summarize_for", _isi)
    r = await ds.job_daily_digest()
    assert (r["created"], r["gagal"], kiriman) == (1, 1, [TEL2])
    rusak["ya"] = False
    r = await ds.job_daily_digest()
    assert (r["created"], r["gagal"], kiriman) == (1, 0, [TEL2, TEL])


async def test_P2_K3_semua_alert_terhitung(siap, db):
    """1.205 alert (5 genting, 1.200 peringatan) + 7 info. Batas tingkat "warning" → 1.205, semuanya belum dibaca
    kecuali 3; dulu berhenti di 1.000. Contoh judul = alert terbaru pada tingkat tertinggi."""
    ds = siap[0]
    jenis, uid = f"uji_g1ik3_{uuid.uuid4().hex[:6]}", (await db.users.find_one({"phone": TEL}))["id"]
    tingkat = ["critical"] * 5 + ["warning"] * 1200 + ["info"] * 7
    await db.notifications.insert_many([{
        "id": f"nt_{jenis}_{i}", "type": jenis, "title": f"Judul {i}", "severity": sev, "read": i == 9,
        "read_by": [uid] if i in (7, 8) else [], "recipient_role": "all", "entity_id": None,
        "created_at": _lalu(minutes=i + 1)} for i, sev in enumerate(tingkat)])
    try:
        s = await ds.summarize_for(uid, "admin", _lalu(days=2), 2)
        g = next(x for x in s["groups"] if x["type"] == jenis)
        assert (g["count"], g["severity"], g["rank"], g["sample"]) == (1205, "critical", 3, "Judul 0")
        lain = sum(x["count"] for x in s["groups"] if x["type"] != jenis)
        assert s["total"] == 1205 + lain and s["unread"] >= 1202
        semua = await ds.summarize_for(uid, "admin", _lalu(days=2), 1)
        assert next(x for x in semua["groups"] if x["type"] == jenis)["count"] == 1212
    finally:
        await db.notifications.delete_many({"type": jenis})
