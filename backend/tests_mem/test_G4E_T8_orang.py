"""G4-E T8 (N5-1) — daftar orang yang boleh diberi tugas (`GET /api/todo/people`): pemegang `task.assign`, akun aktif di PT aktif,
hanya id & nama (tanpa email/peran), tanpa dirinya, urut nama; tanpa izin 403."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio


async def test_daftar_orang_untuk_penugasan(klien, db, akun, sesi):
    mgr, ani = await akun("manager"), await akun("sales")
    lain_pt = await akun("sales", entitas=("ent_kanda",))
    nonaktif = await akun("sales")
    await db.users.update_one({"id": nonaktif["id"]}, {"$set": {"status": "inactive"}})
    r = await klien.get("/api/todo/people", headers=await sesi(mgr))
    assert r.status_code == 200, r.text
    ids = {x["id"] for x in r.json()["items"]}
    assert ani["id"] in ids and mgr["id"] not in ids
    assert lain_pt["id"] not in ids and nonaktif["id"] not in ids
    assert set(r.json()["items"][0]) == {"id", "name"}
    nama = [x["name"].lower() for x in r.json()["items"]]
    assert nama == sorted(nama)
    r = await klien.get("/api/todo/people", headers=await sesi(ani))
    assert r.status_code == 403
