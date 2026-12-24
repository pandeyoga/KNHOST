"""G1-I putaran 2 (K4) — kunci penjadwal: tepat satu proses yang mendapatkannya, dan proses yang kehilangan kunci berhenti.

Uji ini menjalin langkah dua proses secara pasti (keduanya membaca sebelum salah satunya menulis). Perlombaan
sungguhan antar proses dijalankan berulang di MongoDB asli (lihat laporan G1-I).
"""
from __future__ import annotations

import asyncio
import types

import pytest

pytestmark = pytest.mark.anyio


@pytest.fixture
async def sch(aplikasi, db, monkeypatch):
    from services import scheduler_service as s
    lama = await db.system_settings.find({"scope": s.SETTINGS_SCOPE}).to_list(None)
    await db.system_settings.delete_many({"scope": s.SETTINGS_SCOPE})
    monkeypatch.setattr(s, "_owner_alive", lambda owner: True)
    monkeypatch.setattr(s, "_scheduler", None)
    monkeypatch.setattr(s, "_owns_lock", False)
    yield s
    await db.system_settings.delete_many({"scope": s.SETTINGS_SCOPE})
    if lama:
        await db.system_settings.insert_many(lama)


async def _berdua(sch) -> dict:
    """Dua proses (salinan `_try_acquire_lock` dengan pemiliknya sendiri) membaca kunci yang SAMA, baru keduanya
    menulis → `{pemilik: dapat?}`."""
    asli, gerbang, baca = sch.db.system_settings, asyncio.Event(), []

    class Koleksi:
        async def find_one(self, *a, **k):
            d = await asli.find_one(*a, **k)
            baca.append(1)
            if len(baca) == 2:
                gerbang.set()
            await gerbang.wait()
            return d

        def __getattr__(self, nama):
            return getattr(asli, nama)
    f = sch._try_acquire_lock   # noqa: SLF001

    def _proses(nama):
        g = {**f.__globals__, "_OWNER": nama, "db": types.SimpleNamespace(system_settings=Koleksi())}
        return types.FunctionType(f.__code__, g, f.__name__, f.__defaults__, f.__closure__)()
    pemilik = ("proses-a:1", "proses-b:2")
    return dict(zip(pemilik, await asyncio.gather(*(_proses(n) for n in pemilik))))


@pytest.mark.parametrize("awal", ["kosong", "tanpa_kunci", "basi"])
async def test_K4_U1_dua_proses_satu_kunci(sch, db, awal):
    if awal != "kosong":
        await db.system_settings.insert_one({"id": "set_uji", "scope": sch.SETTINGS_SCOPE, "wa": {"enabled": False}, **(
            {"lock": {"owner": "proses-mati:9", "heartbeat": 1.0, "since": "2026-01-01"}} if awal == "basi" else {})})
    hasil = await _berdua(sch)
    assert sorted(hasil.values()) == [False, True], hasil
    (d,) = await db.system_settings.find({"scope": sch.SETTINGS_SCOPE}).to_list(None)
    assert hasil[d["lock"]["owner"]] is True
    if awal != "kosong":
        assert d["wa"] == {"enabled": False}


async def test_K4_U2_kunci_hidup_tidak_direbut_dan_milik_sendiri_diperpanjang(sch, db, monkeypatch):
    assert await sch._try_acquire_lock() is True
    assert await sch._try_acquire_lock() is True            # milik sendiri boleh diambil lagi (muat ulang)
    awal = (await db.system_settings.find_one({"scope": sch.SETTINGS_SCOPE}))["lock"]
    monkeypatch.setattr(sch, "_epoch", lambda: awal["heartbeat"] + 60)
    await sch._heartbeat()
    kini = (await db.system_settings.find_one({"scope": sch.SETTINGS_SCOPE}))["lock"]
    assert (kini["owner"], kini["heartbeat"]) == (awal["owner"], awal["heartbeat"] + 60)
    monkeypatch.setattr(sch, "_OWNER", "proses-lain:7")
    assert await sch._try_acquire_lock() is False


async def test_K4_U3_kunci_pindah_proses_lama_berhenti(sch, db, monkeypatch):
    """Proses membeku lebih lama dari masa kunci; proses lain mengambil alih. Detak proses lama tidak merebut balik."""
    class Jadwal:
        running, dijeda = True, False

        def pause(self):
            self.dijeda = True
    j, antre = Jadwal(), []

    async def _antre():
        antre.append(1)
    assert await sch._try_acquire_lock() is True
    monkeypatch.setattr(sch, "_scheduler", j)
    monkeypatch.setattr(sch, "_owns_lock", True)
    monkeypatch.setattr(sch, "_lock_retry_loop", _antre)
    await db.system_settings.update_one({"scope": sch.SETTINGS_SCOPE}, {"$set": {"lock.owner": "proses-baru:3"}})
    await sch._heartbeat()
    await asyncio.sleep(0)
    d = await db.system_settings.find_one({"scope": sch.SETTINGS_SCOPE})
    assert d["lock"]["owner"] == "proses-baru:3"
    assert (sch._scheduler, sch._owns_lock, j.dijeda, antre) == (None, False, True, [1])


@pytest.mark.parametrize("pemegang,trigger,jalan", [
    ("proses-baru:3", "schedule", 0), ("proses-baru:3", "manual", 1), (None, "schedule", 1)],
    ids=["terjadwal_kunci_milik_lain", "manual_tetap_jalan", "terjadwal_kunci_sendiri"])
async def test_K4_U4_tugas_terjadwal_memeriksa_pemegang_kunci(sch, db, monkeypatch, pemegang, trigger, jalan):
    """Putaran 3 butir 6 — proses yang bangun sesudah membeku tidak menjalankan tugas jatuh tempo sebelum detaknya."""
    n = []

    async def tugas():
        n.append(1)
        return {"created": 0, "scanned": 0, "detail": ""}
    assert await sch._try_acquire_lock() is True
    if pemegang:
        await db.system_settings.update_one({"scope": sch.SETTINGS_SCOPE}, {"$set": {"lock.owner": pemegang}})
    monkeypatch.setitem(sch.JOB_MAP, "config_apply_due", {**sch.JOB_MAP["config_apply_due"], "fn": tugas})
    sebelum = await db.sys_scheduler_runs.count_documents({"job_id": "config_apply_due"})
    r = await sch.run_job("config_apply_due", trigger=trigger, actor="uji")
    assert (len(n), r["status"]) == (jalan, "success" if jalan else "dilewati")
    assert await db.sys_scheduler_runs.count_documents({"job_id": "config_apply_due"}) == sebelum + jalan
