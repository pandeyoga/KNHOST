"""Perbaikan tinjauan akhir G4 — Makloon R-1 (permintaan pemilik 29 Nov: WIP di pemasok bisa dilacak & dipantau): kartu mitra
makloon menampilkan ringkas "Barang kita di mitra ini" dari agregat `mitra` `agregat_posisi` — qty/roll, UMUR TERTUA, lewat
tenggat — lewat pintu yang SAMA dengan layar Stok di Mitra (`GET /api/makloon-wip?makloon_id=…`: izin `makloon_order.view`,
cakupan PT & lini sesi, nilai hanya untuk `costing.view` + registri nominal jalur `^/api/makloon-wip`).

Hitung tangan: mitra X memegang SPK A (300 kg, dikirim 9 hari lalu, lewat tenggat) dan SPK B (200 kg, 3 hari lalu) →
spk 2, sisa 500 kg, 2 roll, umur tertua 9, lewat 1. Mitra lain tidak ikut.
"""
import pytest

pytestmark = pytest.mark.anyio

from test_G2F_stok_wip_mitra import KSC, hari_ini, rantai, tambah_hari  # noqa: F401,E402
from test_G4D_pemantauan_makloon import spk_fix  # noqa: E402


async def test_MT6_U1_agregat_mitra_memuat_umur_tertua():
    from services.makloon_wip_service import agregat_posisi
    baris = [{"mko_id": "a", "makloon_id": "m1", "makloon_name": "M1", "input_unit": "kg", "sisa_qty": 1, "umur_hari": 4},
             {"mko_id": "b", "makloon_id": "m1", "makloon_name": "M1", "input_unit": "kg", "sisa_qty": 1, "umur_hari": 11},
             {"mko_id": "c", "makloon_id": "m2", "makloon_name": "M2", "input_unit": "kg", "sisa_qty": 1, "umur_hari": None}]
    m = {x["makloon_id"]: x for x in agregat_posisi(baris, "mitra")}
    assert (m["m1"]["umur_tertua"], m["m2"]["umur_tertua"]) == (11, None)


async def test_MT6_U2_ringkas_per_mitra_lewat_pintu_stok_di_mitra(klien, kepala_admin, db, rantai, akun, sesi,  # noqa: F811
                                                                  peran_tanpa_acuan):
    d = rantai
    t = d["t"]
    mx, my = f"mX_g4mt6_{t}", f"mY_g4mt6_{t}"
    await spk_fix(db, d, nomor=f"G4MT6A-{t}", mitra=mx, nama_mitra=f"Mitra X {t}", artikel=d["v"], nama_artikel="V",
                  produk_bahan=d["y"], qty=300.0, kirim_hari_lalu=9, tenggat=tambah_hari(hari_ini(), -2))
    await spk_fix(db, d, nomor=f"G4MT6B-{t}", mitra=mx, nama_mitra=f"Mitra X {t}", artikel=d["v"], nama_artikel="V",
                  produk_bahan=d["y"], qty=200.0, kirim_hari_lalu=3)
    await spk_fix(db, d, nomor=f"G4MT6C-{t}", mitra=my, nama_mitra=f"Mitra Y {t}", artikel=d["v"], nama_artikel="V",
                  produk_bahan=d["y"], qty=50.0)
    r = await klien.get("/api/makloon-wip", headers=kepala_admin, params={"makloon_id": mx})
    assert r.status_code == 200, r.text
    (m,) = r.json()["per_mitra"]
    assert (m["makloon_id"], m["spk"], m["sisa"], m["sisa_roll"], m["umur_tertua"], m["lewat"]) == (
        mx, 2, [{"unit": "kg", "qty": 500.0}], 2, 9, 1), m
    assert m["nilai_di_mitra"] == 500_000.0                     # admin memegang costing.view
    # tanpa izin lihat HPP: ringkas qty/roll/umur tetap, nilai tidak dikirim
    rid = await peran_tanpa_acuan({"makloon": ["view"], "makloon_order": ["view"]}, label="G4fix MT6 tanpa HPP")
    h = await sesi(await akun(rid))
    (m2,) = (await klien.get("/api/makloon-wip", headers=h, params={"makloon_id": mx})).json()["per_mitra"]
    assert (m2["spk"], m2["umur_tertua"], m2["nilai_di_mitra"]) == (2, 9, None)
    # izin sama dengan layar Stok di Mitra: tanpa `makloon_order.view` → 403 (kartu tidak menampilkan bagian ini)
    rid0 = await peran_tanpa_acuan({"makloon": ["view"]}, label="G4fix MT6 kartu saja")
    r0 = await klien.get("/api/makloon-wip", headers=await sesi(await akun(rid0)), params={"makloon_id": mx})
    assert r0.status_code == 403
