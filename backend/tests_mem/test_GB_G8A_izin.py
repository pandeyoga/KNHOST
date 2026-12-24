"""G8-A — izin `ekatalog.*`, modul akses, kunci pengaturan, dan harga jual yang tersamar."""
from __future__ import annotations

import pytest

from pembantu_ekatalog import KSC, isian, siapkan

pytestmark = pytest.mark.anyio

IZIN = {"ekatalog": ["view", "create", "update"], "customer": ["view"]}


@pytest.fixture(scope="module")
async def data(db, akun):
    return await siapkan(db, akun)


def test_izin_bawaan():
    from permissions_config import DEFAULT_PERMISSIONS as dp
    for peran in ("admin", "manager", "finance", "sales", "sales_admin"):
        assert set(dp[peran]["ekatalog"]) == {"view", "create", "update"}, peran
    for peran in ("warehouse", "driver", "qc", "designer"):
        assert not dp[peran].get("ekatalog"), peran


def test_modul_label_dan_menu():
    import access_modules as am
    mod = am.MODULE_BY_ID["ekatalog"]
    assert mod["resources"] == ["ekatalog"] and "ekatalog" in mod["nav"]
    assert am.VIEW_RESOURCE_OVERRIDES["ekatalog"] == ["ekatalog"]
    assert am.RESOURCE_LABEL["ekatalog"]
    for a in ("view", "create", "update"):
        assert am.ACTION_LABEL[f"ekatalog.{a}"], a


def test_kunci_pengaturan():
    import config_registry as cr
    for kunci, bawaan in {"ekatalog.berlaku_hari": 30, "ekatalog.maks_artikel": 60, "ekatalog.batas_buka_per_menit": 60}.items():
        d = cr.require(kunci)
        assert d["default"] == bawaan and {"permission", "scopes", "bertanggal"} <= cr.eksplisit(kunci), kunci


async def test_pintu_per_izin(klien, sesi, akun, data, peran_tanpa_acuan, peran_manajer_kosong):
    boleh = await akun(await peran_tanpa_acuan(IZIN | {"nominal": ["harga_jual"]}))
    kosong = await akun(await peran_manajer_kosong())
    baca = await akun(await peran_tanpa_acuan({"ekatalog": ["view"]}))
    hb, hk, hv = await sesi(boleh), await sesi(kosong), await sesi(baca)
    r = await klien.post("/api/ekatalog", headers=hb, json=isian())
    assert r.status_code == 200, r.text
    kid = r.json()["id"]
    for m, p in (("GET", ""), ("GET", "/pilihan"), ("GET", "/barang"), ("GET", f"/{kid}"), ("GET", f"/{kid}/pdf"),
                 ("POST", f"/{kid}/perbarui"), ("POST", f"/{kid}/cabut")):
        r = await klien.request(m, "/api/ekatalog" + p, headers=hk)
        assert r.status_code == 403, (m, p, r.status_code)
        assert (await klien.request(m, "/api/ekatalog" + p)).status_code == 401, (m, p)
    assert (await klien.post("/api/ekatalog", headers=hk, json=isian())).status_code == 403
    assert (await klien.post("/api/ekatalog", headers=hv, json=isian())).status_code == 403
    assert (await klien.get("/api/ekatalog", headers=hv)).status_code == 200


async def test_tanpa_izin_harga_jual(klien, sesi, akun, data, peran_tanpa_acuan):
    """Akun yang tidak boleh melihat harga jual tidak bisa menyusun, membuka tautan, atau mengunduh katalog berharga."""
    hs = await sesi(data["ani"])
    j = (await klien.post("/api/ekatalog", headers=hs, json=isian(customer_id="cus_g8a_tujuan", dengan_harga=True))).json()
    u = await akun(await peran_tanpa_acuan(IZIN))
    h = await sesi(u)
    r = await klien.post("/api/ekatalog", headers=h, json=isian(customer_id="cus_g8a_tujuan", dengan_harga=True))
    assert r.status_code == 403 and "harga jual" in r.json()["detail"]
    assert (await klien.get("/api/ekatalog/pilihan", headers=h)).json()["boleh_harga"] is False
    r = await klien.get(f"/api/ekatalog/{j['id']}", headers=h)
    if r.status_code == 200:   # cakupan data peran kustom ini "semua"
        assert "47.500" not in r.text and "52.000" not in r.text and r.json()["tautan"] == ""
        assert (await klien.get(f"/api/ekatalog/{j['id']}/pdf", headers=h)).status_code == 403
        assert (await klien.post(f"/api/ekatalog/{j['id']}/perbarui", headers=h)).status_code == 403
    assert KSC
