"""Perbaikan tinjauan akhir G4 — Tugas I-2: rincian, aksi, komentar, dan tugaskan memeriksa cakupan PT sesi pemanggil.

Dulu (`routers/todo._muat`, `tugaskan_tugas` → `todo_service.ambil`) hanya pagar pelaksana/pemberi/`task.view_team`; pemegang
`view_team` bercakupan data "semua" membuka, mengomentari, dan mengalihkan ke dirinya tugas PT lain lewat id, padahal daftar
(`resolve_list_scope`) menyembunyikannya (probe peninjau `probe-mt/test_probe_tugas.py::test_rincian_tugas_pt_lain_…`).

Aturan sekarang = seketat daftarnya (`entity_scope.assert_active_entity_access`): tugas harus milik PT AKTIF sesi; mode
Semua PT (`X-Entity-Id: all`) kembali ke pagar penugasan akun — sama dengan daftar mode Semua PT. Di luar cakupan → 404
"Tugas tidak ditemukan." (keberadaan tidak bocor), tanpa tulisan.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"


@pytest.fixture(scope="module")
async def o(klien, akun, sesi):
    d = {"kanda": await akun("sales", entitas=(KANDA,))}
    hk = await sesi(d["kanda"], entitas=KANDA)
    r = await klien.post("/api/todo/tasks", headers=hk, json={"title": "Rahasia KANDA: cek stok gudang B"})
    assert r.status_code == 200 and r.json()["entity_id"] == KANDA, r.text
    d["tid"] = r.json()["id"]
    d["mgr"] = await akun("manager", entitas=(KSC,))
    d["hm"] = await sesi(d["mgr"], entitas=KSC)
    return d


async def test_MT2_U1_tugas_pt_lain_404_di_semua_pintu_tanpa_tulisan(klien, db, o):
    tid, hm, mgr = o["tid"], o["hm"], o["mgr"]
    sebelum = await db.todo_tasks.find_one({"id": tid}, {"_id": 0})
    daftar = (await klien.get("/api/todo/tasks", headers=hm, params={"tampil": "tim"})).json()
    assert tid not in {x["id"] for x in daftar["items"]}
    rinci = await klien.get(f"/api/todo/tasks/{tid}", headers=hm)
    assert rinci.status_code == 404 and rinci.json()["detail"] == "Tugas tidak ditemukan." and "Rahasia" not in rinci.text
    for jalur, isi in (("komentar", {"text": "dibaca dari KSC"}), ("tugaskan", {"assignee_id": mgr["id"]}),
                       ("selesai", {}), ("batal", {"alasan": "x"}), ("buka-lagi", {}), ("setujui", {}),
                       ("kembalikan", {"alasan": "x"})):
        r = await klien.post(f"/api/todo/tasks/{tid}/{jalur}", headers=hm, json=isi)
        assert r.status_code == 404, (jalur, r.status_code, r.text)
    assert await db.todo_tasks.find_one({"id": tid}, {"_id": 0}) == sebelum


async def test_MT2_U2_mode_semua_pt_sejalan_dengan_daftar(klien, o, sesi):
    """Mode Semua PT: daftar tim memuat tugas PT yang ditugaskan (manajer = peran lintas PT) → rincian juga terbuka."""
    hm_all = await sesi(o["mgr"], entitas="all")
    daftar = await klien.get("/api/todo/tasks", headers=hm_all, params={"tampil": "tim"})
    assert daftar.status_code == 200, daftar.text
    di_daftar = o["tid"] in {x["id"] for x in daftar.json()["items"]}
    rinci = await klien.get(f"/api/todo/tasks/{o['tid']}", headers=hm_all)
    assert di_daftar and rinci.status_code == 200, (di_daftar, rinci.status_code)


async def test_MT2_U3_pelaksana_sendiri_mengikuti_pt_aktif(klien, akun, sesi):
    """Akun dua PT membuat tugas di KANDA: berdiri di KSC → 404 (daftar KSC juga tidak memuatnya); di KANDA → 200."""
    u = await akun("sales", entitas=(KSC, KANDA))
    r = await klien.post("/api/todo/tasks", headers=await sesi(u, entitas=KANDA), json={"title": "Tugas di KANDA"})
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    di_ksc = await klien.get(f"/api/todo/tasks/{tid}", headers=await sesi(u, entitas=KSC))
    di_kanda = await klien.get(f"/api/todo/tasks/{tid}", headers=await sesi(u, entitas=KANDA))
    assert (di_ksc.status_code, di_kanda.status_code) == (404, 200)
