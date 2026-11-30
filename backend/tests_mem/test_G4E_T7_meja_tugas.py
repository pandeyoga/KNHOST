"""G4-E T7 (N5-1) — antrean "Tugas saya" di Meja Saya (sumber `tugas`).

* pemegang `task.view` yang sudah punya Meja Saya melihat tugas TERBUKA yang ditugaskan kepadanya (lewat tenggat lebih dulu,
  lencana "Lewat tenggat"), dan tugas yang menunggu pemeriksaannya sebagai pemberi tugas; tugas orang lain tidak ikut;
* selesai/batal tidak tampil; PT lain tidak tampil;
* antrean tidak membuat meja baru bagi peran yang tidak punya meja (KERJA_ME tidak berubah); peran kustom yang SUDAH punya meja
  rakitan mendapatkannya; tanpa `task.view` antrean tidak dikirim (gagal-tertutup);
* baris membawa `ref_type=todo_task` dan tanpa nominal.
"""
from __future__ import annotations

import datetime as _dt

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


def _tgl(n: int) -> str:
    from services.book_date import tanggal_buku
    return (_dt.date.fromisoformat(tanggal_buku()) + _dt.timedelta(days=n)).isoformat()


async def _meja(klien, h):
    r = await klien.get("/api/desks/me", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _antrean(d, qid="tugas_saya"):
    return next((q for q in d["queues"] if q["id"] == qid), None)


@pytest.fixture(scope="module")
async def o(db, akun, sesi, klien):
    d = {}
    for nama, peran in (("ani", "sales"), ("budi", "sales"), ("mgr", "manager")):
        u = await akun(peran)
        d[nama] = u
        d[f"h_{nama}"] = await sesi(u)

    async def tugas(judul, pelaksana, pemberi, due="", **x):
        r = await klien.post("/api/todo/tasks", headers=d[f"h_{pemberi}"], json={
            "title": judul, "assignee_id": d[pelaksana]["id"], "due_date": due, **x})
        assert r.status_code == 200, r.text
        return r.json()["id"]

    d["lewat"] = await tugas("Telepon Toko Lewat", "ani", "mgr", _tgl(-2), priority="tinggi")
    d["dekat"] = await tugas("Cek stok pajangan", "ani", "mgr", _tgl(3))
    d["tanpa"] = await tugas("Tanpa tenggat", "ani", "ani")
    d["milik_budi"] = await tugas("Punya Budi", "budi", "mgr", _tgl(1))
    d["selesai"] = await tugas("Sudah selesai", "ani", "mgr", _tgl(1))
    d["periksa"] = await tugas("Laporan minggu", "budi", "mgr", _tgl(1), perlu_periksa=True)
    await klien.post(f"/api/todo/tasks/{d['selesai']}/selesai", headers=d["h_ani"])
    await klien.post(f"/api/todo/tasks/{d['periksa']}/selesai", headers=d["h_budi"])
    return d


async def test_antrean_tugas_saya_milik_pelaksana(klien, o):
    m = await _meja(klien, o["h_ani"])
    q = _antrean(m)
    assert q is not None
    ids = [r["ref_id"] for r in q["rows"]]
    assert ids[:2] == [o["lewat"], o["dekat"]] and o["tanpa"] in ids          # tenggat terdekat dulu, tanpa tenggat di akhir
    assert o["milik_budi"] not in ids and o["selesai"] not in ids
    assert o["periksa"] not in ids                                              # bukan pemberinya
    baris = {r["ref_id"]: r for r in q["rows"]}
    assert baris[o["lewat"]]["ref_type"] == "todo_task" and baris[o["lewat"]]["badge"] == "Lewat tenggat"
    assert baris[o["lewat"]]["age_days"] == 2 and baris[o["lewat"]]["age_kind"] == "overdue"
    assert baris[o["dekat"]]["badge"] != "Lewat tenggat"
    assert q["count"] == 3 and q["value_kind"] == "count" and q["total_value"] == 0.0
    assert all(r["value"] == 0.0 for r in q["rows"])
    assert "Telepon Toko Lewat" in baris[o["lewat"]]["title"]


async def test_orang_lain_tidak_melihat(klien, o):
    q = _antrean(await _meja(klien, o["h_budi"]))
    assert [r["ref_id"] for r in q["rows"]] == [o["milik_budi"]]


async def test_pemberi_melihat_tugas_menunggu_pemeriksaannya(klien, o):
    q = _antrean(await _meja(klien, o["h_mgr"]))
    ids = [r["ref_id"] for r in q["rows"]]
    assert ids == [o["periksa"]]                                    # tugas orang lain (Ani/Budi terbuka) tidak ikut
    (b,) = q["rows"]
    assert b["badge"] == "Perlu diperiksa" and b["action"] == "Periksa" and "dikerjakan" in b["subtitle"]


async def test_tabel_antrean_terdaftar_dan_tidak_membuat_meja_baru():
    from services import desk_queue_access as dqa
    assert dqa.boleh_antrean("me", "tugas_saya", {"task": ["view"]})
    assert not dqa.boleh_antrean("me", "tugas_saya", {"task": ["create"]})
    assert not dqa.boleh_antrean("me", "tugas_saya", {})
    assert "tugas_saya" not in dqa.KERJA_ME
    assert dqa.boleh_rakit({"task": ["view", "create"]}) is False        # tugas saja tidak membuat Meja Saya


async def test_peran_kustom_dengan_meja_rakitan_mendapat_antrean(klien, db, akun, sesi, peran_tanpa_acuan, o):
    rid = await peran_tanpa_acuan({"order": ["view", "create"], "task": ["view", "create"]}, label="Kerja + tugas G4E")
    u = await akun(rid)
    h = await sesi(u)
    await klien.post("/api/todo/tasks", headers=h, json={"title": "Tugasku sendiri"})
    m = await _meja(klien, h)
    q = _antrean(m)
    assert q is not None and [r["title"] for r in q["rows"]] == ["Tugasku sendiri"]
    # tanpa task.view: antrean tidak dikirim (gagal-tertutup), meja tetap ada
    rid2 = await peran_tanpa_acuan({"order": ["view", "create"]}, label="Kerja tanpa tugas G4E")
    m2 = await _meja(klien, await sesi(await akun(rid2)))
    assert _antrean(m2) is None


async def test_peran_hanya_tugas_tidak_punya_meja(klien, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"task": ["view", "create"]}, label="Hanya tugas G4E")
    r = await klien.get("/api/desks/me", headers=await sesi(await akun(rid)))
    assert r.status_code in (403, 404), r.text


async def test_pt_lain_tidak_tampil(klien, db, o):
    await db.todo_tasks.insert_one({
        "id": "tdo_g4e_pt_lain", "entity_id": "ent_kanda", "title": "PT lain", "due_date": "", "due_sort": "9999-12-31",
        "priority": "normal", "priority_rank": 1, "assignee_id": o["ani"]["id"], "assignee_name": "Ani",
        "created_by_id": o["mgr"]["id"], "created_by_name": "M", "status": "terbuka", "comments": [], "source": "manual",
        "created_at": "2026-11-29T00:00:00+00:00", "updated_at": "2026-11-29T00:00:00+00:00"})
    q = _antrean(await _meja(klien, o["h_ani"]))
    assert "tdo_g4e_pt_lain" not in [r["ref_id"] for r in q["rows"]]
