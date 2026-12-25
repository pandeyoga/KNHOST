"""G2-fix (tinjauan akhir G2, makloon I3) — rincian nilai di mitra: bahan vs jasa yang MELEKAT pada porsi di mitra.

Dulu `jasa_diterima` = jasa SEMUA langkah sebelumnya yang diterima di SPK ini (utuh, tidak sebanding dengan roll yang
benar-benar dikirim) dan 0 untuk rantai SPK terpisah; `nilai_bahan_dikirim` = `material_value` yang sudah memuat jasa
(menyimpang dari rencana T3 "bahan + jasa"). Kini per roll di mitra: bagian jasa = nilai roll × pecahan jasa langkah
asalnya (jasa langkah itu + jasa yang terbawa bahannya, ditelusuri lewat mutasi kirim dan asal roll — juga lintas SPK);
`nilai_bahan_dikirim` = nilai di mitra − jasa. Total `nilai_di_mitra` tetap Σ nilai roll (sejalan jurnal 1-1350).

Fixture & alur = `test_G2F_stok_wip_mitra` (benang 1.000 kg @ Rp40.000, tarif tenun Rp1.000/yd hasil).
"""
import pytest

from pembantu_batas import order_tanpa_batas
from tests_mem.test_G2F_stok_wip_mitra import (  # noqa: F401 — fixture modul ikut terdaftar di sini
    KSC, baris_spk, buat_spk, filter_larik, kirim, langkah_celup, langkah_ke, langkah_pfd, langkah_tenun, posisi,
    rantai, terima, tiga_langkah)


def dekat(a, b, tol=0.011):
    return abs(float(a) - float(b)) <= tol


async def test_G2fix_M_I3a_kiriman_sebagian_jasa_sebanding(klien, kepala_admin, db, rantai):
    """Langkah 1 diterima 5.000 yd dalam 2 roll @ 2.500 yd; nilai hasil = bahan 40.000.000 + jasa 5.000 × 1.000 =
    45.000.000 → Rp9.000/yd, tiap roll Rp22.500.000, pecahan jasa 5/45. Langkah 2 hanya mengirim 1 roll → nilai di mitra
    Rp22.500.000 = bahan Rp20.000.000 + jasa Rp2.500.000 (dulu "termasuk jasa Rp5.000.000")."""
    from services.makloon_order_service import receive_step
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000.0, steps=tiga_langkah(d))
    await kirim(klien, kepala_admin, d, o["id"], 1)
    with filter_larik():
        await receive_step(o["id"], 1, {"actual_output_qty": 5000.0, "output_warehouse_id": d["wh"],
                                        "rolls": [{"lot": "PA", "length": 2500.0, "grade": "A"},
                                                  {"lot": "PB", "length": 2500.0, "grade": "A"}]},
                           actor_name="uji G2-fix")
    o = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    s1 = langkah_ke(o, 1)
    assert (s1["material_value"], s1["service_value"], s1["output_value"]) == (40_000_000.0, 5_000_000.0, 45_000_000.0)
    # GRG — 1 roll 2.500 dari 5.000 (−50 %) di luar toleransi kirim 3 %: Admin (pemegang izin) setuju beralasan.
    await kirim(klien, kepala_admin, d, o["id"], 2, roll_ids=[s1["lots"][0]["roll_id"]],
                deviation_reason="kirim sebagian")
    (b,) = baris_spk(await posisi(klien, kepala_admin, q=o["mko_number"]), o["id"], 2)
    assert dekat(b["nilai_di_mitra"], 22_500_000.0), b
    assert dekat(b["jasa_diterima"], 2_500_000.0), b
    assert dekat(b["nilai_bahan_dikirim"], 20_000_000.0), b
    assert dekat(b["nilai_bahan_dikirim"] + b["jasa_diterima"], b["nilai_di_mitra"], 0.001)


async def test_G2fix_M_I3b_rantai_spk_terpisah_membawa_jasa_spk_induk(klien, kepala_admin, db, rantai):
    """O10-3: SPK A (tenun) diterima 5.893 yd → nilai hasil 40.000.000 + 5.893.000 = Rp45.893.000, pecahan jasa
    5.893.000 ÷ 45.893.000. Roll greige disimpan berbiaya Rp7.787,7142/yd (4 desimal) → nilai roll 5.893 × 7.787,7142 =
    Rp45.892.999,78 (= jurnal kirim SPK B, Dr 1-1350). SPK B mengirim roll itu ke Pretreat → baris B langkah 1: nilai di
    mitra Rp45.892.999,78 = jasa SPK A 45.892.999,78 × 5.893.000 ÷ 45.893.000 = Rp5.892.999,97 + bahan Rp39.999.999,81
    (dulu jasa 0 dan "bahan" 45,89 jt)."""
    from services.roll_service import rebuild_balance
    d = rantai
    a = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=[langkah_tenun(d)])
    await kirim(klien, kepala_admin, d, a["id"], 1)
    a = await terima(db, a["id"], 1, 5893)
    roll_a = [x["roll_id"] for x in langkah_ke(a, 1)["lots"]]
    await db.inventory_rolls.update_many({"id": {"$in": roll_a}}, {"$set": {"status": "available"}})   # fixture: QC lolos
    await rebuild_balance(d["g"], d["wh"], KSC)
    await order_tanpa_batas()
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json={
        "mode": "process_only", "material_product_id": d["g"], "material_qty": 5893, "material_unit": "yard",
        "from_warehouse_id": d["wh"], "target_warehouse_id": d["wh"], "manual_material_reason": "uji G2-fix rantai",
        "purpose": {"kind": "stok"}, "steps": [langkah_pfd(d), langkah_celup(d)]})
    assert r.status_code == 200, r.text
    bspk = r.json()
    await kirim(klien, kepala_admin, d, bspk["id"], 1, roll_ids=roll_a)
    (b,) = baris_spk(await posisi(klien, kepala_admin, q=bspk["mko_number"]), bspk["id"], 1)
    assert dekat(b["nilai_di_mitra"], 45_892_999.78), b
    assert dekat(b["jasa_diterima"], 5_892_999.97), b
    assert dekat(b["nilai_bahan_dikirim"], 39_999_999.81), b


async def test_G2fix_M_I3c_bahan_mentah_tanpa_jasa(klien, kepala_admin, db, rantai):
    """Langkah 1 (benang dari gudang) → jasa 0, bahan = nilai di mitra = 1.000 × 40.000."""
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000.0, steps=tiga_langkah(d))
    await kirim(klien, kepala_admin, d, o["id"], 1)
    (b,) = baris_spk(await posisi(klien, kepala_admin, q=o["mko_number"]), o["id"], 1)
    assert (b["nilai_di_mitra"], b["nilai_bahan_dikirim"], b["jasa_diterima"]) == (40_000_000.0, 40_000_000.0, 0.0), b
