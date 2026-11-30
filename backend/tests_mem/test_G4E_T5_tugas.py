"""G4-E T5 (N5-1) — tugas manual: buat, tugaskan, tenggat, selesai, batal, komentar, pagar IDOR.

* buat untuk diri sendiri = `task.create`; menugaskan orang lain = `task.assign` (tanpa izin 403, tidak ada tulisan);
* penerima harus akun aktif yang ditugaskan di PT tugas (selain itu 422);
* hanya pelaksana menyelesaikan; tugas `perlu_periksa` menunggu pemberi (setujui/kembalikan);
* pagar IDOR: orang di luar pelaksana/pemberi mendapat 404; `task.view_team` membuka tugas anggota dalam cakupan data;
* tenggat bawaan dari pengaturan `tugas.tenggat_bawaan_hari`; kunci klien sama = tugas yang sama; PT lain tidak terlihat.
"""
from __future__ import annotations

import datetime as _dt
import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
KANDA = "ent_kanda"


def _tgl(n: int) -> str:
    from services.book_date import tanggal_buku
    return (_dt.date.fromisoformat(tanggal_buku()) + _dt.timedelta(days=n)).isoformat()


@pytest.fixture(scope="module")
async def o(db, akun, sesi):
    d = {}
    for nama, peran in (("ani", "sales"), ("budi", "sales"), ("cici", "warehouse"), ("mgr", "manager")):
        u = await akun(peran)
        d[nama] = u
        d[f"h_{nama}"] = await sesi(u)
    d["lain_pt"] = await akun("sales", entitas=(KANDA,))
    return d


async def _post(klien, h, jalur, **body):
    return await klien.post(f"/api/todo/{jalur}", headers=h, json=body)


async def test_buat_untuk_diri_sendiri(klien, o):
    r = await _post(klien, o["h_ani"], "tasks", title="Telepon Toko A", due_date=_tgl(2), priority="tinggi")
    assert r.status_code == 200, r.text
    t = r.json()
    assert (t["assignee_id"], t["created_by_id"], t["status"]) == (o["ani"]["id"], o["ani"]["id"], "terbuka")
    assert t["lewat_tenggat"] is False and t["entity_id"] == KSC and t["source"] == "manual"
    o["t_ani"] = t["id"]


async def test_validasi_isian(klien, o, db):
    h = o["h_ani"]
    n0 = await db.todo_tasks.count_documents({})
    for body in ({"title": "  "}, {"title": "x", "due_date": "bukan-tanggal"}, {"title": "x", "priority": "darurat"},
                 {"title": "x" * 201}):
        r = await _post(klien, h, "tasks", **body)
        assert r.status_code == 422, (body, r.text)
    assert await db.todo_tasks.count_documents({}) == n0


async def test_menugaskan_orang_lain_butuh_izin_assign(klien, o, db):
    n0 = await db.todo_tasks.count_documents({})
    r = await _post(klien, o["h_ani"], "tasks", title="Tugas untuk Budi", assignee_id=o["budi"]["id"])
    assert r.status_code == 403, r.text
    assert await db.todo_tasks.count_documents({}) == n0
    r = await _post(klien, o["h_mgr"], "tasks", title="Cek stok pajangan", assignee_id=o["budi"]["id"], perlu_periksa=True,
                    due_date=_tgl(-1))
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["assignee_id"] == o["budi"]["id"] and t["created_by_id"] == o["mgr"]["id"] and t["perlu_periksa"] is True
    assert t["lewat_tenggat"] is True
    o["t_budi"] = t["id"]
    pesan = await db.notifications.find_one({"type": "todo_assigned", "recipient_user": o["budi"]["id"]})
    assert pesan and "Cek stok pajangan" in pesan["title"]


async def test_penerima_harus_aktif_dan_di_pt_yang_sama(klien, o, db):
    r = await _post(klien, o["h_mgr"], "tasks", title="x", assignee_id=o["lain_pt"]["id"])
    assert r.status_code == 422 and "PT" in r.json()["detail"]
    r = await _post(klien, o["h_mgr"], "tasks", title="x", assignee_id="usr_tidak_ada")
    assert r.status_code == 422
    nonaktif = await db.users.find_one({"id": o["cici"]["id"]})
    await db.users.update_one({"id": nonaktif["id"]}, {"$set": {"status": "inactive"}})
    r = await _post(klien, o["h_mgr"], "tasks", title="x", assignee_id=o["cici"]["id"])
    assert r.status_code == 422
    await db.users.update_one({"id": nonaktif["id"]}, {"$set": {"status": "active"}})


async def test_daftar_saya_dibuat_dan_urut_tenggat(klien, o):
    r = await klien.get("/api/todo/tasks", headers=o["h_budi"])
    j = r.json()
    assert r.status_code == 200 and [x["id"] for x in j["items"]] == [o["t_budi"]] and j["items"][0]["lewat_tenggat"] is True
    r = await klien.get("/api/todo/tasks", headers=o["h_mgr"], params={"tampil": "dibuat"})
    assert [x["id"] for x in r.json()["items"]] == [o["t_budi"]]
    await _post(klien, o["h_ani"], "tasks", title="Tanpa tenggat")
    await _post(klien, o["h_ani"], "tasks", title="Tenggat dekat", due_date=_tgl(1))
    j = (await klien.get("/api/todo/tasks", headers=o["h_ani"])).json()
    assert [x["title"] for x in j["items"]] == ["Tenggat dekat", "Telepon Toko A", "Tanpa tenggat"], j["items"]
    j = (await klien.get("/api/todo/tasks", headers=o["h_ani"], params={"sort": "-title"})).json()
    assert j["items"][0]["title"] == "Tenggat dekat" and j["sort"] == "-title"
    j = (await klien.get("/api/todo/tasks", headers=o["h_ani"], params={"q": "toko"})).json()
    assert {x["title"] for x in j["items"]} == {"Telepon Toko A"}


async def test_pagar_idor(klien, o):
    r = await klien.get(f"/api/todo/tasks/{o['t_budi']}", headers=o["h_ani"])
    assert r.status_code == 404
    assert (await klien.get(f"/api/todo/tasks/{o['t_budi']}", headers=o["h_budi"])).status_code == 200      # pelaksana
    assert (await klien.get(f"/api/todo/tasks/{o['t_budi']}", headers=o["h_mgr"])).status_code == 200       # pemberi
    for jalur in ("selesai", "komentar", "buka-lagi"):
        assert (await _post(klien, o["h_ani"], f"tasks/{o['t_budi']}/{jalur}", text="x")).status_code == 404, jalur
    assert (await klien.get("/api/todo/tasks", headers=o["h_ani"], params={"tampil": "tim"})).status_code == 403


async def test_tampil_tim_dengan_izin_view_team(klien, o):
    r = await klien.get("/api/todo/tasks", headers=o["h_mgr"], params={"tampil": "tim"})
    assert r.status_code == 200
    ids = {x["id"] for x in r.json()["items"]}
    assert {o["t_ani"], o["t_budi"]} <= ids                       # manajer (cakupan semua) melihat tugas orang lain
    assert (await klien.get(f"/api/todo/tasks/{o['t_ani']}", headers=o["h_mgr"])).status_code == 200


async def test_selesai_hanya_pelaksana_dan_perlu_periksa(klien, o):
    t = o["t_budi"]
    assert (await _post(klien, o["h_mgr"], f"tasks/{t}/selesai")).status_code == 403      # pemberi bukan pelaksana
    r = await _post(klien, o["h_budi"], f"tasks/{t}/selesai")
    assert r.status_code == 200 and r.json()["status"] == "menunggu_periksa"
    assert (await _post(klien, o["h_budi"], f"tasks/{t}/selesai")).status_code == 409
    assert (await _post(klien, o["h_budi"], f"tasks/{t}/setujui")).status_code == 403      # pelaksana tak menyetujui sendiri
    r = await _post(klien, o["h_mgr"], f"tasks/{t}/kembalikan", alasan="Foto pajangan belum ada")
    assert r.status_code == 200 and r.json()["status"] == "terbuka"
    assert r.json()["comments"][-1]["text"].startswith("Dikembalikan: Foto pajangan")
    assert (await _post(klien, o["h_mgr"], f"tasks/{t}/kembalikan", alasan="")).status_code in (409, 422)
    await _post(klien, o["h_budi"], f"tasks/{t}/selesai")
    r = await _post(klien, o["h_mgr"], f"tasks/{t}/setujui")
    assert r.status_code == 200 and r.json()["status"] == "selesai" and r.json()["done_at"]


async def test_selesai_langsung_tanpa_periksa_dan_buka_lagi(klien, o):
    t = o["t_ani"]
    r = await _post(klien, o["h_ani"], f"tasks/{t}/selesai")
    assert r.status_code == 200 and r.json()["status"] == "selesai"
    assert (await _post(klien, o["h_budi"], f"tasks/{t}/buka-lagi")).status_code == 404
    r = await _post(klien, o["h_ani"], f"tasks/{t}/buka-lagi")
    assert r.status_code == 200 and r.json()["status"] == "terbuka"
    assert (await _post(klien, o["h_ani"], f"tasks/{t}/buka-lagi")).status_code == 409


async def test_komentar_dan_batal(klien, o):
    t = o["t_ani"]
    r = await _post(klien, o["h_ani"], f"tasks/{t}/komentar", text="Sudah ditelepon, besok balik")
    assert r.status_code == 200 and r.json()["comments"][-1]["by_id"] == o["ani"]["id"] and r.json()["jumlah_komentar"] == 1
    assert (await _post(klien, o["h_ani"], f"tasks/{t}/komentar", text=" ")).status_code == 422
    r = await _post(klien, o["h_ani"], f"tasks/{t}/batal", alasan="Tidak jadi")
    assert r.status_code == 200 and r.json()["status"] == "batal"
    assert (await _post(klien, o["h_ani"], f"tasks/{t}/komentar", text="x")).status_code == 409
    assert (await _post(klien, o["h_ani"], f"tasks/{t}/batal")).status_code == 409


async def test_tugaskan_ulang_butuh_assign(klien, o):
    r = await _post(klien, o["h_mgr"], "tasks", title="Cek gudang", assignee_id=o["budi"]["id"])
    t = r.json()["id"]
    assert (await _post(klien, o["h_budi"], f"tasks/{t}/tugaskan", assignee_id=o["ani"]["id"])).status_code == 403
    r = await _post(klien, o["h_mgr"], f"tasks/{t}/tugaskan", assignee_id=o["ani"]["id"])
    assert r.status_code == 200 and r.json()["assignee_id"] == o["ani"]["id"]


async def test_kunci_klien_idempoten_dan_pt_lain(klien, o, db, sesi):
    a = await _post(klien, o["h_ani"], "tasks", title="Sekali saja", client_key="k-1")
    b = await _post(klien, o["h_ani"], "tasks", title="Sekali saja", client_key="k-1")
    assert a.json()["id"] == b.json()["id"] and await db.todo_tasks.count_documents({"title": "Sekali saja"}) == 1
    h_lain = await sesi(o["lain_pt"], entitas=KANDA)
    j = (await klien.get("/api/todo/tasks", headers=h_lain)).json()
    assert j["total"] == 0                       # tugas PT lain tidak terlihat
    r = await klien.get(f"/api/todo/tasks/{a.json()['id']}", headers=h_lain)
    assert r.status_code == 404


async def test_tenggat_bawaan_dari_pengaturan(klien, o, kepala_admin):
    put = lambda v: klien.put("/api/config/values", headers=kepala_admin, json={"items": [  # noqa: E731
        {"key": "tugas.tenggat_bawaan_hari", "value": v, "scope_type": "entity", "scope_id": KSC, "reason": "uji G4-E"}]})
    r = await put(3)
    assert r.status_code == 200, r.text
    t = (await _post(klien, o["h_ani"], "tasks", title="Tenggat otomatis")).json()
    assert t["due_date"] == _tgl(3)
    t = (await _post(klien, o["h_ani"], "tasks", title="Tenggat diisi", due_date=_tgl(10))).json()
    assert t["due_date"] == _tgl(10)
    assert (await put(0)).status_code == 200
    t = (await _post(klien, o["h_ani"], "tasks", title="Tanpa tenggat lagi")).json()
    assert t["due_date"] == ""
