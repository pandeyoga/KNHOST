"""G4-E T6 (N5-1) — tugas berulang (templat + job) dan pemberitahuan lewat tenggat.

* templat harian / mingguan / bulanan (tanggal atau akhir bulan) melahirkan draf tugas per penerima; jalan ganda di periode yang
  sama = SATU tugas (id turunan templat + periode + penerima);
* mingguan & bulanan menyusul bila job terlewat di hari jadwalnya (tetap satu per periode);
* target = akun tertentu ATAU semua pemegang izin X di PT (bukan nama peran); akun nonaktif / PT lain dilewati;
* `tugas.berulang_hari_kerja` menyala → templat harian tidak lahir Sabtu-Minggu;
* templat nonaktif tidak lahir; kelola templat butuh `task.template_manage`;
* tugas lewat tenggat diberitahukan ke PEMBERI satu kali (`tugas.lewat_tenggat_beri_tahu`), pelaksana sendiri tidak.
"""
from __future__ import annotations

import datetime as _dt

import pytest

from pembantu import hari_ini_tetap

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
SENIN, SELASA, SABTU = _dt.date(2026, 11, 30), _dt.date(2026, 12, 1), _dt.date(2026, 12, 5)


@pytest.fixture(scope="module", autouse=True)
def _hari_ini():
    """Tugas yang dilahirkan di modul ini bertenggat 30 Nov 2026 – 28 Feb 2027 (tanggal mati). Tanpa hari yang dibekukan
    semuanya jadi lewat tenggat begitu kalender lewat, dan hitungan pemberitahuan lewat tenggat ikut membengkak."""
    with hari_ini_tetap("2026-11-30"):
        yield


@pytest.fixture(scope="module")
async def o(db, akun, sesi):
    d = {}
    for nama, peran in (("mgr", "manager"), ("kasir", "sales"), ("gudang", "warehouse"), ("fin", "finance")):
        u = await akun(peran)
        d[nama] = u
        d[f"h_{nama}"] = await sesi(u)
    d["lain_pt"] = await akun("sales", entitas=("ent_kanda",))
    return d


async def _templat(klien, h, **body):
    base = {"title": "Setor kas sore", "jadwal": {"jenis": "harian"}, "target": {"jenis": "akun", "user_ids": []}}
    r = await klien.post("/api/todo/templates", headers=h, json={**base, **body})
    assert r.status_code == 200, r.text
    return r.json()


async def _lahir(tgl):
    from services import todo_berulang_service as ber
    return await ber.lahirkan_berulang(tgl)


async def _tugas(db, tid):
    return await db.todo_tasks.find({"template_id": tid}, {"_id": 0}).to_list(50)


async def test_kelola_templat_butuh_izin(klien, o):
    body = {"title": "x", "jadwal": {"jenis": "harian"}, "target": {"jenis": "akun", "user_ids": [o["kasir"]["id"]]}}
    assert (await klien.post("/api/todo/templates", headers=o["h_kasir"], json=body)).status_code == 403
    assert (await klien.get("/api/todo/templates", headers=o["h_kasir"])).status_code == 403
    assert (await klien.post("/api/todo/templates", headers=o["h_mgr"], json=body)).status_code == 200


async def test_validasi_jadwal_dan_target(klien, o):
    h = o["h_mgr"]
    salah = [{"jadwal": {"jenis": "tahunan"}}, {"jadwal": {"jenis": "mingguan", "hari_minggu": 9}},
             {"jadwal": {"jenis": "bulanan", "tanggal": 31}}, {"jadwal": {"jenis": "bulanan"}},
             {"target": {"jenis": "izin", "resource": "tidak_ada", "action": "x"}}, {"target": {"jenis": "akun", "user_ids": ["u_tak_ada"]}},
             {"target": {"jenis": "akun", "user_ids": [o["lain_pt"]["id"]]}}, {"title": " "}]
    for b in salah:
        base = {"title": "x", "jadwal": {"jenis": "harian"}, "target": {"jenis": "akun", "user_ids": []}}
        r = await klien.post("/api/todo/templates", headers=h, json={**base, **b})
        assert r.status_code == 422, (b, r.text)


async def test_harian_idempoten_per_periode(klien, o, db):
    t = await _templat(klien, o["h_mgr"], target={"jenis": "akun", "user_ids": [o["kasir"]["id"], o["gudang"]["id"]]},
                       tenggat_hari=0, perlu_periksa=True)
    assert t["jadwal"] == {"jenis": "harian"} and t["active"] is True
    await _lahir(SELASA)
    await _lahir(SELASA)                              # jalan ganda hari yang sama
    rows = await _tugas(db, t["id"])
    assert len(rows) == 2 and {r["assignee_id"] for r in rows} == {o["kasir"]["id"], o["gudang"]["id"]}
    r0 = rows[0]
    assert (r0["source"], r0["period_key"], r0["due_date"], r0["perlu_periksa"], r0["status"]) == \
        ("berulang", "2026-12-01", "2026-12-01", True, "terbuka")
    assert r0["created_by_id"] == o["mgr"]["id"]
    await _lahir(_dt.date(2026, 12, 2))
    assert len(await _tugas(db, t["id"])) == 4
    j = (await klien.get("/api/todo/tasks", headers=o["h_kasir"], params={"sort": "-created_at"})).json()
    assert any(x["template_id"] == t["id"] and x["source"] == "berulang" for x in j["items"])


async def test_mingguan_dan_menyusul(klien, o, db):
    t = await _templat(klien, o["h_mgr"], title="Telepon toko tiap Senin", jadwal={"jenis": "mingguan", "hari_minggu": 0},
                       target={"jenis": "akun", "user_ids": [o["kasir"]["id"]]})
    await _lahir(SENIN)
    assert [r["period_key"] for r in await _tugas(db, t["id"])] == ["2026-W49"]
    await _lahir(_dt.date(2026, 12, 2))               # Rabu minggu yang sama: sudah ada → tetap satu
    assert len(await _tugas(db, t["id"])) == 1
    t2 = await _templat(klien, o["h_mgr"], title="Cek stok pajangan Rabu", jadwal={"jenis": "mingguan", "hari_minggu": 2},
                        target={"jenis": "akun", "user_ids": [o["kasir"]["id"]]})
    await _lahir(_dt.date(2026, 12, 3))               # Kamis: Rabu terlewat → menyusul di minggunya
    assert len(await _tugas(db, t2["id"])) == 1
    await _lahir(_dt.date(2026, 12, 3))
    assert len(await _tugas(db, t2["id"])) == 1


async def test_bulanan_tanggal_dan_akhir_bulan(klien, o, db):
    tt = await _templat(klien, o["h_mgr"], title="Tutup buku tanggal 5", jadwal={"jenis": "bulanan", "tanggal": 5},
                        target={"jenis": "akun", "user_ids": [o["fin"]["id"]]}, tenggat_hari=2)
    ta = await _templat(klien, o["h_mgr"], title="Setor akhir bulan", jadwal={"jenis": "bulanan", "tanggal": "akhir_bulan"},
                        target={"jenis": "akun", "user_ids": [o["fin"]["id"]]})
    await _lahir(_dt.date(2026, 12, 4))
    assert await _tugas(db, tt["id"]) == []           # belum tanggal 5
    await _lahir(_dt.date(2026, 12, 5))
    (r,) = await _tugas(db, tt["id"])
    assert (r["period_key"], r["due_date"]) == ("2026-12", "2026-12-07")
    await _lahir(_dt.date(2026, 12, 20))
    assert len(await _tugas(db, tt["id"])) == 1
    await _lahir(_dt.date(2026, 12, 30))
    assert await _tugas(db, ta["id"]) == []           # bukan akhir bulan (31)
    await _lahir(_dt.date(2026, 12, 31))
    (r,) = await _tugas(db, ta["id"])
    assert r["period_key"] == "2026-12"
    await _lahir(_dt.date(2027, 2, 28))               # Februari: akhir bulan = 28
    assert len(await _tugas(db, ta["id"])) == 2


async def test_target_pemegang_izin_dan_pt(klien, o, db):
    t = await _templat(klien, o["h_mgr"], title="Hitung kas kecil", target={"jenis": "izin", "resource": "cash", "action": "approve"})
    await _lahir(_dt.date(2026, 12, 8))
    rows = await _tugas(db, t["id"])
    ids = {r["assignee_id"] for r in rows}
    assert o["fin"]["id"] in ids and o["mgr"]["id"] in ids and o["kasir"]["id"] not in ids and o["lain_pt"]["id"] not in ids
    assert all(r["entity_id"] == KSC for r in rows)


async def test_nonaktif_dan_hari_kerja(klien, o, db, kepala_admin):
    t = await _templat(klien, o["h_mgr"], title="Harian hari kerja", target={"jenis": "akun", "user_ids": [o["kasir"]["id"]]})
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [
        {"key": "tugas.berulang_hari_kerja", "value": True, "scope_type": "entity", "scope_id": KSC, "reason": "uji G4-E"}]})
    assert r.status_code == 200, r.text
    await _lahir(SABTU)
    assert await _tugas(db, t["id"]) == []
    await _lahir(_dt.date(2026, 12, 7))               # Senin
    assert len(await _tugas(db, t["id"])) == 1
    await klien.put("/api/config/values", headers=kepala_admin, json={"items": [
        {"key": "tugas.berulang_hari_kerja", "value": False, "scope_type": "entity", "scope_id": KSC, "reason": "uji G4-E"}]})
    r = await klien.patch(f"/api/todo/templates/{t['id']}", headers=o["h_mgr"], json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    await _lahir(_dt.date(2026, 12, 9))
    assert len(await _tugas(db, t["id"])) == 1


async def test_ubah_templat_dan_daftar(klien, o):
    t = await _templat(klien, o["h_mgr"], title="Judul awal", target={"jenis": "akun", "user_ids": [o["kasir"]["id"]]})
    r = await klien.patch(f"/api/todo/templates/{t['id']}", headers=o["h_mgr"], json={"title": "Judul baru", "priority": "tinggi"})
    assert r.status_code == 200 and (r.json()["title"], r.json()["priority"]) == ("Judul baru", "tinggi")
    j = (await klien.get("/api/todo/templates", headers=o["h_mgr"])).json()
    assert t["id"] in {x["id"] for x in j["items"]}
    assert (await klien.patch(f"/api/todo/templates/{t['id']}", headers=o["h_kasir"], json={"title": "x"})).status_code == 403


async def test_lewat_tenggat_diberitahukan_ke_pemberi_sekali(klien, o, db):
    from services import todo_berulang_service as svc
    from services.book_date import tanggal_buku
    kemarin = (_dt.date.fromisoformat(tanggal_buku()) - _dt.timedelta(days=1)).isoformat()
    r = await klien.post("/api/todo/tasks", headers=o["h_mgr"], json={
        "title": "Kirim contoh kain", "assignee_id": o["kasir"]["id"], "due_date": kemarin})
    tid = r.json()["id"]
    sendiri = (await klien.post("/api/todo/tasks", headers=o["h_kasir"], json={"title": "Punya sendiri", "due_date": kemarin})).json()["id"]
    hasil = await svc.pindai_lewat_tenggat()
    assert hasil["created"] == 1
    pesan = await db.notifications.find({"type": "todo_overdue", "recipient_user": o["mgr"]["id"]}).to_list(10)
    assert len(pesan) == 1 and "Kirim contoh kain" in pesan[0]["title"]
    assert (await db.todo_tasks.find_one({"id": tid}))["overdue_notified_at"]
    assert not (await db.todo_tasks.find_one({"id": sendiri}))["overdue_notified_at"]       # pelaksana = pemberi: tidak perlu
    assert (await svc.pindai_lewat_tenggat())["created"] == 0                               # sekali saja
    await klien.post(f"/api/todo/tasks/{tid}/selesai", headers=o["h_kasir"])
    assert await db.todo_tasks.count_documents({"id": tid, "status": "selesai"}) == 1


async def test_pemberitahuan_lewat_tenggat_bisa_dimatikan(klien, o, db, kepala_admin):
    from services import todo_berulang_service as svc
    from services.book_date import tanggal_buku
    kemarin = (_dt.date.fromisoformat(tanggal_buku()) - _dt.timedelta(days=1)).isoformat()
    await klien.put("/api/config/values", headers=kepala_admin, json={"items": [
        {"key": "tugas.lewat_tenggat_beri_tahu", "value": False, "scope_type": "entity", "scope_id": KSC, "reason": "uji G4-E"}]})
    await klien.post("/api/todo/tasks", headers=o["h_mgr"], json={
        "title": "Tidak diberitahukan", "assignee_id": o["gudang"]["id"], "due_date": kemarin})
    assert (await svc.pindai_lewat_tenggat())["created"] == 0
    await klien.put("/api/config/values", headers=kepala_admin, json={"items": [
        {"key": "tugas.lewat_tenggat_beri_tahu", "value": True, "scope_type": "entity", "scope_id": KSC, "reason": "uji G4-E"}]})


async def test_job_terdaftar_di_penjadwal():
    from services import scheduler_service as sch
    job = sch.JOB_MAP["todo_recurring"]
    assert job["kind"] == "daily" and job["link"] == "todo-tasks"
    hasil = await job["fn"]()
    assert set(hasil) >= {"created", "scanned"}
