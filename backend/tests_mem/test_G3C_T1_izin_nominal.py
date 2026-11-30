"""G3-C T1 — izin visibilitas nominal per kelompok + pemberian awal tanpa perubahan perilaku (M40, 12-DP-07).

Hitungan tangan preset (sumber = izin yang hari ini membuka angka kelompok itu, `nominal_registry.SUMBER`):
* harga_jual  ← `order.view` / `sample_order.view` / `price_approval.view` / `customer.view` / `sales_force.view` /
  `manager_home.view` / izin antrean meja bernilai harga jual. Admin, Manajer, Finance, Admin Sales, Sales, Gudang,
  Admin Gudang, MD, Admin Sample memegang `order.view` → ya; MD Quality memegang `sales_return.view` (antrean "Retur
  menunggu ACC") → ya; Desainer, Sopir, QC → tidak.
* harga_pokok ← `costing.view` / `od_pricing.view_cost` / `ai.view_margin` / `ai.view_stock_value` /
  `incentive.view_margin`: Admin, Manajer, Finance (costing), Admin Sales & MD (biaya OD) → ya; lainnya tidak.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio


def test_G3C_T1_U1_preset_sama_dengan_aturan_sumber():
    from permissions_config import DEFAULT_PERMISSIONS
    import nominal_registry as nr
    for rid, perms in DEFAULT_PERMISSIONS.items():
        harap = {k for k in nr.AKTIF if nr.sumber_terpenuhi(perms, k)}
        assert set(perms.get("nominal") or []) == harap, rid
    nom = {r: set(p.get("nominal") or []) for r, p in DEFAULT_PERMISSIONS.items()}
    assert nom["admin"] == {"harga_jual", "harga_pokok"}          # 12-DP-07 — Admin eksplisit
    assert nom["sales_admin"] == {"harga_jual", "harga_pokok"}    # biaya OD hari ini (od_pricing.view_cost)
    assert nom["sales"] == {"harga_jual"} and nom["warehouse"] == {"harga_jual"}   # M40 (a)(b)
    assert nom["designer"] == set() and nom["driver"] == set() and nom["qc"] == set()


def test_G3C_T1_U2_setiap_jalur_antrean_harga_jual_tercakup_sumber():
    """Setiap antrean meja bernilai harga jual: semua alternatif izinnya ada di SUMBER (preset & migrasi lengkap)."""
    import nominal_registry as nr
    for (meja, qid), kel in nr.ANTREAN.items():
        if kel and "harga_jual" in kel:
            for alt in nr._alternatif_antrean(meja, qid):   # noqa: SLF001
                assert alt in nr.SUMBER["harga_jual"], (meja, qid, alt)


def test_G3C_T1_U3_katalog_modul_sakelar_sensitif_berlabel():
    import access_modules as am
    m = am.MODULE_BY_ID["nominal"]
    assert m["resources"] == ["nominal"] and m["nav"] == [] and m.get("sensitive") is True
    assert am.levels_available("nominal") == ["none", "manage"]          # sakelar Mati/Nyala
    assert am.full_actions("nominal") == ["harga_jual", "harga_pokok"]
    assert am.ACTION_LABEL["nominal.harga_jual"] == "Lihat harga jual & nilai penjualan"
    assert ("nominal", "harga_pokok") in am.SENSITIVE_ACTIONS


def test_G3C_T1_U4_izin_diperiksa_server():
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    out = subprocess.run([sys.executable, str(root / "scripts/guardrails/verify_permission_checked.py")],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout[-2000:]


def test_G3C_T1_U5_tersembunyi_dari_izin():
    from services.nominal import tersembunyi
    assert tersembunyi({"nominal": ["harga_jual", "harga_pokok"]}) == frozenset()
    assert tersembunyi({"order": ["view"]}) == frozenset({"harga_jual", "harga_pokok"})
    assert tersembunyi({"nominal": ["*"]}) == frozenset()
    assert tersembunyi(None) == frozenset()   # pemanggil sistem


async def test_G3C_T1_U6_migrasi_peran_kustom_dan_bawaan(klien, db, kepala_admin, peran_tanpa_acuan):
    from services import custom_role_service as crs
    from permissions_config import DEFAULT_PERMISSIONS
    berpesanan = await peran_tanpa_acuan({"order": ["view"]}, label="Nominal Pesanan Uji")
    berbiaya = await peran_tanpa_acuan({"costing": ["view"], "order": ["view"]}, label="Nominal Biaya Uji")
    tanpa = await peran_tanpa_acuan({"design_request": ["view"]}, label="Nominal Kosong Uji")
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Finance Turunan Uji", "base_role": "finance", "description": "peran uji"})
    assert r.status_code == 200, r.text
    turunan = (r.json().get("role") or r.json())["id"]
    # keadaan instalasi lama: matriks tersimpan tanpa `nominal` (peran bawaan & kustom), migrasi belum tercatat
    rec = await db.permission_settings.find_one({"id": "default"})
    matrix = rec["matrix"]
    for rid in matrix:
        matrix[rid].pop("nominal", None)
    # Admin mencabut `order.view` & `purchase_return.view` (antrean retur campuran) dari Gudang → hari ini tidak ada
    # jalur yang memperlihatkan harga jual kepadanya
    matrix["warehouse"].pop("order", None)
    matrix["warehouse"].pop("purchase_return", None)
    await db.permission_settings.update_one({"id": "default"}, {
        "$set": {"matrix": matrix}, "$pull": {"migrations_applied": crs.G3C_NOMINAL_MIGRATION_ID}})
    hasil = (await crs.migrate_nominal_permission())["diberi"]
    m = (await db.permission_settings.find_one({"id": "default"}))["matrix"]
    assert m[berpesanan]["nominal"] == ["harga_jual"]
    assert set(m[berbiaya]["nominal"]) == {"harga_jual", "harga_pokok"}
    assert "nominal" not in m[tanpa]
    assert set(m[turunan]["nominal"]) == {"harga_jual", "harga_pokok"}
    assert set(m["admin"]["nominal"]) == {"harga_jual", "harga_pokok"}
    assert set(m["sales"]["nominal"]) == {"harga_jual"}
    assert "nominal" not in m["warehouse"], "tanpa izin sumber hari ini → tidak diberi"
    assert set(hasil) >= {berpesanan, berbiaya, turunan, "admin", "sales"}
    # sekali jalan; sinkron bawaan tidak menghidupkan pasangan yang memang tak diberi (dicatat diterapkan)
    assert (await crs.migrate_nominal_permission())["diberi"] == {}
    rec = await db.permission_settings.find_one({"id": "default"})
    assert set(rec["defaults_applied"]["warehouse"]["nominal"]) == set(DEFAULT_PERMISSIONS["warehouse"]["nominal"])
    from bootstrap import sync_permission_modules
    await sync_permission_modules()
    m = (await db.permission_settings.find_one({"id": "default"}))["matrix"]
    assert "nominal" not in m["warehouse"]
    # pulihkan matriks bawaan untuk uji lain di modul ini
    for rid, perms in DEFAULT_PERMISSIONS.items():
        m[rid] = {k: list(v) for k, v in perms.items()}
    await db.permission_settings.update_one({"id": "default"}, {"$set": {"matrix": m}})
    from services.field_visibility import invalidate
    invalidate()


async def test_G3C_T1_U7_editor_peran_menerima_kelompok(klien, kepala_admin, peran_tanpa_acuan):
    """Peran kustom Tanpa Acuan bisa diberi satu kelompok saja; aksi tak dikenal ditolak 400."""
    rid = await peran_tanpa_acuan({"order": ["view"], "nominal": ["harga_pokok"]}, label="Nominal Pokok Saja")
    r = await klien.get("/api/access/roles", headers=kepala_admin)
    assert r.status_code == 200
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Nominal Salah Uji", "base_role": "", "permissions": {"nominal": ["harga_khayalan"]},
        "description": "peran uji"})
    assert r.status_code == 400, r.text
    assert rid
