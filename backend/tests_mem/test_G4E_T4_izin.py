"""G4-E T4 (N5-1) — izin `task.*`, modul akses "Tugas Saya", dan tiga kunci pengaturan `tugas.*`.

Aturan yang dikunci:
* semua peran bawaan memegang `task.view` + `task.create` (daftar tugas pribadi tiap staf); hanya Admin, Manajer, dan Finance
  (K-FIN-01) menugaskan orang lain, melihat tugas tim, dan mengelola templat;
* sumber daya `task` masuk SATU modul akses (`tasks`) dengan menu `todo-tasks` dan label Indonesia untuk tiap aksi;
* kunci `tugas.*` terdaftar dengan izin `settings.manage` dan bawaan = perilaku hari ini (tanpa tenggat bawaan, pemberitahuan
  lewat tenggat menyala, harian setiap hari).
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio


def test_izin_bawaan_per_peran():
    from permissions_config import DEFAULT_PERMISSIONS as dp
    for peran, izin in dp.items():
        assert {"view", "create"} <= set(izin.get("task") or []), peran
    pengawas = {"view", "create", "assign", "view_team", "template_manage"}
    for peran in ("admin", "manager", "finance"):
        assert pengawas <= set(dp[peran]["task"]), peran
    for peran, izin in dp.items():
        if peran not in ("admin", "manager", "finance"):
            assert not ({"assign", "view_team", "template_manage"} & set(izin["task"])), peran


def test_modul_akses_dan_label():
    import access_modules as am
    mod = am.MODULE_BY_ID["tasks"]
    assert mod["resources"] == ["task"] and "todo-tasks" in mod["nav"]
    # G8-B — menu Tugas Saya dilebur ke Kotak Kerja (satu daftar pekerjaan); izinnya juga mencakup obrolan & kanal di sana.
    assert am.RESOURCE_LABEL["task"] == "Tugas & Kotak Kerja"
    for aksi in ("view", "create", "assign", "view_team", "template_manage"):
        assert am.ACTION_LABEL[f"task.{aksi}"], aksi


def test_kunci_pengaturan_terdaftar():
    import config_registry as cr
    bawaan = {"tugas.tenggat_bawaan_hari": 0, "tugas.lewat_tenggat_beri_tahu": True, "tugas.berulang_hari_kerja": False}
    for kunci, nilai in bawaan.items():
        d = cr._REGISTRY[kunci]
        assert d["default"] == nilai, kunci
        assert tuple(d["permission"]) == ("settings", "manage"), kunci
        assert d["bertanggal"] is False


async def test_peran_efektif_dari_api(klien, kepala_admin):
    r = await klien.get("/api/access/roles", headers=kepala_admin)
    roles = {x["id"]: x for x in r.json()["roles"]}
    assert set(roles["driver"]["permissions"]["task"]) == {"view", "create"}
    assert {"assign", "view_team", "template_manage"} <= set(roles["manager"]["permissions"]["task"])
    assert {"assign", "view_team", "template_manage"} <= set(roles["finance"]["permissions"]["task"])
