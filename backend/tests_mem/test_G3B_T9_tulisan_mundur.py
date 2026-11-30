"""G3-B — perbaikan tinjauan akhir G3 (B-I1): tulisan "berlaku sejak X" ke tanggal SEBELUM baris bertanggal lain yang
sudah ada di lapisan yang sama hanya berlaku X sampai sebelum baris itu. Layar dan riwayat harus jujur soal itu.

Probe peninjau (`g3fin/probe-bertanggal/test_probe_bertanggal.py` P1) diangkat menjadi uji resmi. Alur lewat API
(`PUT /api/config/values`, `GET /api/config/explain`, `GET /api/config/history`); nilai awal penyimpanan lama disisipkan
langsung (fixture).

Hitungan tangan (kunci bertanggal `hr.bpjs.kes_rate_employee`, lapisan grup):
- nilai lama 1,0 (penyimpanan lama `system_settings.hr`); tulisan 1 = 2,0 berlaku H-10; tulisan 2 (koreksi) = 2,5 berlaku
  H-20.
- Sesudah tulisan 2: H-21 → 1,0 · H-15 → 2,5 · H-5 → 2,0 · sekarang → 2,0. Jadi tulisan 2 hanya berlaku H-20 … H-11.
- Pratinjau tulisan 2 sebelum disimpan: "dari" pada H-20 = 1,0 (bukan 2,0 nilai sekarang); tertutup sesudahnya: 2,0
  sejak H-10. Respons simpan & riwayat: berlaku sampai H-10 (nilai 2,0); "nilai pada tanggal" = 1,0; `prev_value` tetap
  2,0 (arti lama, dipakai `_nilai_awal` C1).
- "Berlakukan juga sejak H-10": dua baris (H-20 dan H-10, sama-sama 2,5) dalam satu PUT → sekarang 2,5, rentang terbuka.
"""
from __future__ import annotations

import datetime as _dt
from datetime import timedelta, timezone

import pytest

from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
WIB = timezone(timedelta(hours=7))
KES = "hr.bpjs.kes_rate_employee"


def _hari(n: int) -> str:
    return (_dt.datetime.now(WIB).date() - timedelta(days=n)).isoformat()


async def _awal(db):
    await db.config_values.delete_many({"key": KES})
    await db.system_settings.update_one({"scope": "hr"}, {"$set": {"bpjs.kes_rate_employee": 1.0}}, upsert=True)


async def _tulis(klien, h, *baris):
    r = await klien.put("/api/config/values", headers=h, json={"items": [
        {"key": KES, "value": v, "scope_type": "global", "scope_id": "", "reason": "uji tulisan mundur",
         "effective_from": t} for v, t in baris]})
    assert r.status_code == 200, r.text
    return r.json()["saved"]


async def test_G3B_T9_U1_pratinjau_dari_pada_tanggal_dan_tertutup_sesudah(aplikasi, db, klien, kepala_admin):
    await _awal(db)
    await _tulis(klien, kepala_admin, (2.0, _hari(10)))
    r = await klien.get("/api/config/explain", headers=kepala_admin, params={
        "key": KES, "at": _hari(20), "scope_type": "global", "scope_id": ""})
    assert r.status_code == 200, r.text
    p = r.json()["pratinjau_tulisan"]
    assert p["dari"] == 1.0                                   # nilai pada H-20, bukan nilai sekarang (2,0)
    assert [(t["value"], t["effective_from"][:10], t["terjadwal"]) for t in p["tertutup_sesudah"]] == \
        [(2.0, _hari(10), False)]
    # tanggal sesudah baris itu: tidak ada yang menutup; "dari" = 2,0
    r = await klien.get("/api/config/explain", headers=kepala_admin, params={
        "key": KES, "at": _hari(5), "scope_type": "global", "scope_id": ""})
    p = r.json()["pratinjau_tulisan"]
    assert p["dari"] == 2.0 and p["tertutup_sesudah"] == []
    # tanpa `at` jawaban explain tidak berubah (tanpa pratinjau)
    r = await klien.get("/api/config/explain", headers=kepala_admin, params={"key": KES})
    assert "pratinjau_tulisan" not in r.json()
    await db.config_values.delete_many({"key": KES})


async def test_G3B_T9_U2_simpan_mundur_menyebut_rentang_sebenarnya(aplikasi, db, klien, kepala_admin):
    await _awal(db)
    await _tulis(klien, kepala_admin, (2.0, _hari(10)))
    saved = (await _tulis(klien, kepala_admin, (2.5, _hari(20))))[0]
    # yang sebenarnya terjadi (probe P1): koreksi hanya berlaku H-20 … H-11; sejak H-10 tetap 2,0
    assert await resolver.nilai_pada(KES, {}, _hari(21)) == 1.0
    assert await resolver.nilai_pada(KES, {}, _hari(15)) == 2.5
    assert await resolver.nilai_pada(KES, {}, _hari(5)) == 2.0
    assert await resolver.nilai_pada(KES, {}, None) == 2.0
    # respons simpan jujur: berlaku sampai baris H-10 (2,0); nilai pada tanggal = 1,0; prev_value arti lama (2,0)
    assert saved["berlaku_sampai"]["value"] == 2.0 and saved["berlaku_sampai"]["effective_from"][:10] == _hari(10)
    assert saved["nilai_pada_tanggal"] == 1.0
    assert saved["prev_value"] == 2.0
    # riwayat: baris koreksi membawa rentang dan nilai pada tanggal; baris H-10 terbuka
    r = await klien.get("/api/config/history", headers=kepala_admin, params={"key": KES})
    rows = {round(x["value"], 1): x for x in r.json()["rows"]}
    assert rows[2.5]["bertanggal"] is True and rows[2.5]["nilai_pada_tanggal"] == 1.0
    assert rows[2.5]["berlaku_sampai"]["effective_from"][:10] == _hari(10) and rows[2.5]["berlaku_sampai"]["value"] == 2.0
    assert rows[2.0]["berlaku_sampai"] is None
    # kartu membawa tanggal berlaku nilai yang sedang menang (lapisan grup: H-10)
    eff = (await klien.get("/api/config/effective", headers=kepala_admin, params={"q": "kes_rate_employee"})).json()
    kartu = [it for it in eff["items"] if it["key"] == KES][0]
    assert kartu["value"] == 2.0 and kartu["effective_from"][:10] == _hari(10)
    await db.config_values.delete_many({"key": KES})


async def test_G3B_T9_U3_berlakukan_juga_sejak_baris_sesudahnya(aplikasi, db, klien, kepala_admin):
    await _awal(db)
    t10 = (await _tulis(klien, kepala_admin, (2.0, _hari(10))))[0]["effective_from"]
    saved = await _tulis(klien, kepala_admin, (2.5, _hari(20)), (2.5, t10))
    assert await resolver.nilai_pada(KES, {}, _hari(15)) == 2.5
    assert await resolver.nilai_pada(KES, {}, _hari(5)) == 2.5
    assert await resolver.nilai_pada(KES, {}, None) == 2.5
    # baris pertama tidak lagi tertutup nilai lain (baris kedua bernilai sama pada H-10)
    assert saved[0]["berlaku_sampai"] is None and saved[1]["berlaku_sampai"] is None
    assert [round(t["value"], 1) for t in saved[0]["tertutup_sesudah"]] == [2.5]
    await db.config_values.delete_many({"key": KES})
