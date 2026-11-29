"""G2-C1 T1 — izin "putus sendiri" per aksi kontrol dua orang + izin memutus per aksi.

Keputusan pemilik M7 (b) (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`): hak "boleh menyetujui buatan
sendiri" berupa IZIN PER AKSI, bawaan di peran Admin, bisa ditambahkan ke peran lain. O0-1: jumlah pemegang izin memutus
per PT menentukan apakah orang kedua wajib — karena itu tiap aksi kontrol menyebut izin memutusnya (`izin`).
Rencana: `docs/superpowers/plans/2026-11-29-g2-c1-putus-sendiri.md` Tugas 1.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio


def test_G2C1_T1_U1_daftar_aksi_izin_sama_dengan_aksi_kontrol():
    from config_catalog_kontrol import KONTROL_AKSI
    from permissions_config import PUTUS_SENDIRI_AKSI
    assert list(PUTUS_SENDIRI_AKSI) == [a["aksi"] for a in KONTROL_AKSI]


def test_G2C1_T1_U2_bawaan_hanya_admin():
    # Admin memegang semua aksi; peran bawaan lain tidak satu pun — Finance tidak ikut lewat K-FIN-01 (Manajer tidak punya).
    from permissions_config import DEFAULT_PERMISSIONS, PUTUS_SENDIRI_AKSI
    assert DEFAULT_PERMISSIONS["admin"]["putus_sendiri"] == list(PUTUS_SENDIRI_AKSI)
    assert [r for r, m in DEFAULT_PERMISSIONS.items() if r != "admin" and m.get("putus_sendiri")] == []


def test_G2C1_T1_U3_izin_memutus_tiap_aksi_ada_dan_dikenal():
    from config_catalog_kontrol import AKSI_BY_ID, KONTROL_AKSI, izin_putus
    from permissions_config import DEFAULT_PERMISSIONS
    for a in KONTROL_AKSI:
        pairs = izin_putus(a["aksi"])
        assert pairs and pairs == AKSI_BY_ID[a["aksi"]]["izin"], a["aksi"]
        for res, act in pairs:
            assert any(act in (m.get(res) or []) for m in DEFAULT_PERMISSIONS.values()), (a["aksi"], res, act)
    # contoh yang dihitung tangan dari pintu endpoint-nya
    assert izin_putus("setujui_po") == (("purchase_order", "approve"),)
    assert izin_putus("kas_keluar_manual") == (("cash", "approve"),)
    assert izin_putus("selisih_kas") == (("cash", "approve"),)
    assert izin_putus("pindah_saldo_kas") == (("accounting", "manage"),)
    assert set(izin_putus("pengurang_piutang")) == {("payment_variance", "decide"), ("penalty", "waive"),
                                                     ("finance_case", "resolve")}
    with pytest.raises(KeyError):
        izin_putus("aksi_tak_ada")


def test_G2C1_T1_U4_modul_katalog_label_sensitif():
    from access_modules import (ACTION_LABEL, MODULE_CATALOG, RESOURCE_LABEL, levels_available, module_label_of,
                                sensitive_actions_of)
    from config_catalog_kontrol import KONTROL_AKSI
    mods = [m for m in MODULE_CATALOG if "putus_sendiri" in m["resources"]]
    assert len(mods) == 1 and mods[0]["resources"] == ["putus_sendiri"]
    mid = mods[0]["id"]
    assert mods[0]["group"] == "Organisasi" and mods[0].get("sensitive") is True
    assert levels_available(mid) == ["none", "manage"]          # tanpa aksi lihat → sakelar Mati/Nyala + atur rinci
    assert RESOURCE_LABEL["putus_sendiri"] == "Memutuskan Dokumen Sendiri"
    assert module_label_of("putus_sendiri") == "Memutuskan Dokumen Sendiri"
    sens = sensitive_actions_of(mid)["putus_sendiri"]
    for a in KONTROL_AKSI:
        assert ACTION_LABEL[f"putus_sendiri.{a['aksi']}"] == a["label"]
        assert a["aksi"] in sens


async def test_G2C1_T1_U5_peran_tanpa_acuan_diberi_izin_per_aksi(klien, akun, sesi, peran_tanpa_acuan, kepala_admin):
    rid = await peran_tanpa_acuan({"purchase_order": ["view", "approve"], "putus_sendiri": ["setujui_po"]},
                                  label="Tanpa Acuan Putus Sendiri PO")
    h = await sesi(await akun(rid))
    me = (await klien.get("/api/auth/me", headers=h)).json()
    assert me["permissions"]["putus_sendiri"] == ["setujui_po"]
    # aksi tak dikenal ditolak penjaga katalog (bukan dibuang diam-diam)
    r = await klien.post("/api/access/roles", headers=kepala_admin,
                         json={"label": "Tanpa Acuan Aksi Palsu", "base_role": "", "description": "peran uji",
                               "permissions": {"putus_sendiri": ["aksi_palsu"]}})
    assert r.status_code == 400, r.text
