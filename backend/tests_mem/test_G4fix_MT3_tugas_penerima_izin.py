"""Perbaikan tinjauan akhir G4 — Tugas I-3 (+ M-10): penerima tugas wajib memegang izin Lihat tugas (`task.view`, dari izin,
bukan nama peran); pemilih orang dan pemeriksa penerima memakai SATU aturan (`todo_service.alasan_bukan_penerima`).

Dulu (probe peninjau `probe-mt/test_probe_tugas.py::test_penerima_tanpa_task_view_…`): peran kustom tanpa `task.*` tampil
di pemilih orang, penugasan 200 + notifikasi, tetapi daftar & rincian tugasnya 403 → tugas tak pernah bisa diselesaikan;
templat berulang ber-target akun melahirkannya tiap periode. Pemilih orang memakai `allowed_entity_ids or [home]` sedangkan
pemeriksa memakai `allowed_entities_for` (peran lintas PT) → akun sah tidak muncul di pemilih (M-10).

  U1  pemilih tidak menampilkan akun tanpa `task.view`; buat tugas untuknya → 422 berpesan, tanpa tugas & notifikasi.
  U2  tugaskan ulang ke akun itu → 422, pelaksana lama tetap. (Pemberi tanpa `task.view` tidak bisa dibentuk: editor
      peran menambahkan "Lihat" bila aksi lain modul dipegang; jalur diri sendiri tetap lewat aturan yang sama.)
  U3  M-10: akun peran lintas PT (finance) yang `allowed_entity_ids`-nya hanya KANDA = penerima sah di KSC → tampil di
      pemilih KSC dan diterima; setiap orang di pemilih diterima, akun PT lain ditolak.
  U4  templat ber-target akun tanpa `task.view` ditolak saat disimpan (422); templat ber-target izin melewati pemegang
      izin tanpa `task.view` dan mencatatnya di templat (`penerima_dilewati`: nama + alasan); penerima lain tetap lahir.
"""
from __future__ import annotations

import datetime as _dt

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
SENIN = _dt.date(2026, 11, 30)


@pytest.fixture(scope="module")
async def o(akun, sesi, peran_tanpa_acuan):
    d = {"staf": await akun(await peran_tanpa_acuan({"order": ["view"]}, label="G4fix MT3 tanpa tugas"))}
    d["mgr"] = await akun("manager", entitas=(KSC,))
    d["hm"] = await sesi(d["mgr"], entitas=KSC)
    d["ani"] = await akun("sales")
    return d


async def test_MT3_U1_pemilih_dan_buat_tugas(klien, db, o):
    orang = (await klien.get("/api/todo/people", headers=o["hm"])).json()["items"]
    ids = {x["id"] for x in orang}
    assert o["staf"]["id"] not in ids and o["ani"]["id"] in ids
    n0 = await db.todo_tasks.count_documents({})
    r = await klien.post("/api/todo/tasks", headers=o["hm"], json={"title": "Kirim laporan", "assignee_id": o["staf"]["id"]})
    assert r.status_code == 422 and "izin Lihat tugas" in r.json()["detail"] and o["staf"]["name"] in r.json()["detail"], r.text
    assert await db.todo_tasks.count_documents({}) == n0
    assert not await db.notifications.find_one({"type": "todo_assigned", "recipient_user": o["staf"]["id"]})


async def test_MT3_U2_tugaskan_ulang(klien, db, o):
    r = await klien.post("/api/todo/tasks", headers=o["hm"], json={"title": "Rapikan rak", "assignee_id": o["ani"]["id"]})
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    r = await klien.post(f"/api/todo/tasks/{tid}/tugaskan", headers=o["hm"], json={"assignee_id": o["staf"]["id"]})
    assert r.status_code == 422 and "izin Lihat tugas" in r.json()["detail"], r.text
    assert (await db.todo_tasks.find_one({"id": tid}))["assignee_id"] == o["ani"]["id"]


async def test_MT3_U3_satu_aturan_pemilih_dan_pemeriksa(klien, o, akun):
    fin = await akun("finance", entitas=(KANDA,))           # peran lintas PT: sah di semua PT aktif
    lain = await akun("sales", entitas=(KANDA,))
    orang = (await klien.get("/api/todo/people", headers=o["hm"])).json()["items"]
    ids = {x["id"] for x in orang}
    assert fin["id"] in ids and lain["id"] not in ids
    for x in orang:
        if x["id"] in (fin["id"], o["ani"]["id"]):
            r = await klien.post("/api/todo/tasks", headers=o["hm"], json={"title": f"Cek {x['name']}", "assignee_id": x["id"]})
            assert r.status_code == 200, (x, r.text)
    r = await klien.post("/api/todo/tasks", headers=o["hm"], json={"title": "PT lain", "assignee_id": lain["id"]})
    assert r.status_code == 422 and "PT" in r.json()["detail"]


async def test_MT3_U4_templat_tolak_akun_dan_lewati_pemegang_izin(klien, db, o):
    body = {"title": "Laporan harian", "jadwal": {"jenis": "harian"}, "target": {"jenis": "akun", "user_ids": [o["staf"]["id"]]}}
    r = await klien.post("/api/todo/templates", headers=o["hm"], json=body)
    assert r.status_code == 422 and "izin Lihat tugas" in r.json()["detail"], r.text
    # target izin `order.view`: staf kustom memegangnya tetapi tanpa `task.view` → dilewati + dicatat; pemegang lain lahir
    r = await klien.post("/api/todo/templates", headers=o["hm"], json={**body, "title": "Cek pesanan pagi",
                                                                       "target": {"jenis": "izin", "resource": "order",
                                                                                  "action": "view"}})
    assert r.status_code == 200, r.text
    tpl = r.json()["id"]
    from services import todo_berulang_service as ber
    await ber.lahirkan_berulang(SENIN)
    lahir = {t["assignee_id"] for t in await db.todo_tasks.find({"template_id": tpl}, {"_id": 0}).to_list(500)}
    assert o["ani"]["id"] in lahir and o["staf"]["id"] not in lahir
    t = await db.todo_templates.find_one({"id": tpl}, {"_id": 0})
    dilewati = {x["user_id"]: x for x in t["penerima_dilewati"]}
    assert dilewati[o["staf"]["id"]]["alasan"] == "tanpa izin Lihat tugas"
    assert dilewati[o["staf"]["id"]]["name"] == o["staf"]["name"]
    j = (await klien.get("/api/todo/templates", headers=o["hm"])).json()
    assert any(x["id"] == tpl and x["penerima_dilewati"] for x in j["items"])
