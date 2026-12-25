"""GRG-T2 — saran roll utuh terdekat jumlah SPK (subset-sum) + `GET …/steps/{seq}/roll-suggestion`
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §5).

Tes murni (U1–U6) memanggil `pilih_roll_utuh` tanpa I/O. Tes DB (U7–U10) memakai `dunia_grg`; tiap kasus membuat produk
greige sendiri (`produk_baru`) supaya roll kasus lain tidak masuk daftar kandidat.

    python -m pytest backend/tests_mem/test_GRG2_saran_roll.py -n 0 -q
"""
import pytest

from pembantu_grg import KANDA, KSC, dunia_grg, produk_baru, roll, spk  # noqa: F401 — `dunia_grg` = fixture modul
from services import makloon_roll_saran as saran

P = 3.0


def _k(*panjang: float):
    """Kandidat murni, urut preferensi (indeks 0 = paling disukai)."""
    return [{"id": f"r{i}", "length": float(x)} for i, x in enumerate(panjang)]


def test_GRG2_U1_kombinasi_tepat():
    """T 600, p 3 → batas 582–618. Jumlah 600 hanya 250+180+170; selisih 0."""
    h = saran.pilih_roll_utuh(_k(250, 240, 180, 170, 130), 600, P)
    assert h["roll_ids"] == ["r0", "r2", "r3"], h
    assert (h["total"], h["status"], h["selisih"]) == (600.0, "pas", 0.0)
    assert (h["bawah"], h["atas"]) == (582.0, 618.0)
    assert h["kandidat_dibatasi"] is False and h["kandidat_dipakai"] == 5


def test_GRG2_U2_seri_ke_atas():
    """T 500: 495 (250+245, −5) dan 505 (260+245, +5) seri → yang ≥ target."""
    h = saran.pilih_roll_utuh(_k(260, 250, 245), 500, P)
    assert h["roll_ids"] == ["r0", "r2"] and h["total"] == 505.0 and h["status"] == "pas", h


def test_GRG2_U3_seri_ke_tertua():
    """T 300, tiga roll 150: dua roll pertama (tertua/paling disukai)."""
    h = saran.pilih_roll_utuh(_k(150, 150, 150), 300, P)
    assert h["roll_ids"] == ["r0", "r1"] and h["total"] == 300.0, h


def test_GRG2_U4_tidak_bisa_masuk_batas():
    """T 100, roll 150 / 160: |150−100| = 50 < |160−100| = 60 → 150, di luar batas 97–103, selisih 50 %."""
    h = saran.pilih_roll_utuh(_k(150, 160), 100, P)
    assert h["roll_ids"] == ["r0"] and h["status"] == "di_luar_toleransi" and h["selisih_pct"] == 50.0, h


def test_GRG2_U5_stok_kurang():
    """T 1.000, hanya 150 + 160 = 310 < bawah 970 → keduanya, `stok_kurang`."""
    h = saran.pilih_roll_utuh(_k(150, 160), 1000, P)
    assert h["roll_ids"] == ["r0", "r1"] and h["total"] == 310.0 and h["status"] == "stok_kurang", h
    assert saran.pilih_roll_utuh([], 600, P)["status"] == "tanpa_kandidat"


def test_GRG2_U6_besar():
    """400 roll 150 + (i mod 7)·0,37 (≈ 60.000 total), T 50.000 → grid 1, jumlah dalam batas 48.500–51.500.
    Kandidat ke-401 dipotong: `kandidat_dibatasi`."""
    ks = _k(*[150 + (i % 7) * 0.37 for i in range(400)])
    h = saran.pilih_roll_utuh(ks, 50_000, P)
    assert h["grid"] == 1.0 and h["status"] == "pas", h
    assert 48_500 <= h["total"] <= 51_500 and h["kandidat_dibatasi"] is False and h["kandidat_dipakai"] == 400
    h2 = saran.pilih_roll_utuh(_k(*[150 + (i % 7) * 0.37 for i in range(401)]), 50_000, P)
    assert h2["kandidat_dibatasi"] is True and h2["kandidat_dipakai"] == 400, h2


async def test_GRG2_U7_endpoint_pilah(db, klien, kepala_admin, dunia_grg):
    """SPK 600. Layak: 250 (A-02), 180 (B-01), 170 (A-01) → total 600, tampil urut rak A-01, A-02, B-01.
    Ditolak: tanpa tag 300, panjang belum terverifikasi 200, satuan meter 100, dipesan SO 240."""
    d = await produk_baru(db, dunia_grg)
    r250 = await roll(db, d, 250, bin_code="A-02", received="2026-11-01")
    r180 = await roll(db, d, 180, bin_code="B-01", received="2026-11-02")
    r170 = await roll(db, d, 170, bin_code="A-01", received="2026-11-03")
    tanpa = await roll(db, d, 300, tag=False)
    belum = await roll(db, d, 200, length_verified=False)
    meter = await roll(db, d, 100, unit="meter")
    so = await roll(db, d, 240)
    await db.inventory_rolls.update_one({"id": so["id"]}, {"$set": {
        "reserved_ref": {"type": "sales_order", "id": "so_grg_x", "number": "SO-GRG-X"}}})
    o = await spk(klien, kepala_admin, d, 600)
    r = await klien.get(f"/api/makloon-orders/{o['id']}/steps/1/roll-suggestion", headers=kepala_admin)
    assert r.status_code == 200, r.text
    j = r.json()
    assert [x["id"] for x in j["rolls"]] == [r170["id"], r250["id"], r180["id"]], j["rolls"]
    assert [x["bin_code"] for x in j["rolls"]] == ["A-01", "A-02", "B-01"]
    assert [x["epc"] for x in j["rolls"]] == [r170["epc"], r250["epc"], r180["epc"]]
    assert (j["total_qty"], j["roll_count"], j["status"], j["selisih_qty"]) == (600.0, 3, "pas", 0.0), j
    assert (j["target_qty"], j["toleransi_pct"], j["bawah"], j["atas"]) == (600.0, 3.0, 582.0, 618.0)
    assert (j["product_id"], j["unit"], j["warehouse_id"], j["seq"]) == (d["g"], "yard", d["wh"], 1)
    assert j["kandidat_total"] == 3 and j["kandidat_dipakai"] == 3 and j["kandidat_dibatasi"] is False
    tdk = {x["roll_id"]: x for x in j["tidak_disarankan"]}
    assert j["tidak_disarankan_total"] == 4 and set(tdk) == {tanpa["id"], belum["id"], meter["id"], so["id"]}, tdk
    assert tdk[tanpa["id"]]["kode"] == "TANPA_TAG"
    assert tdk[tanpa["id"]]["alasan"] == "tanpa tag RFID aktif — cetak atau tulis tag dulu"
    assert tdk[belum["id"]]["kode"] == "PANJANG_BELUM_TERVERIFIKASI"
    assert tdk[belum["id"]]["alasan"] == "panjang belum terverifikasi — ukur dulu"
    assert tdk[meter["id"]]["kode"] == "SATUAN_BERBEDA"
    assert tdk[meter["id"]]["alasan"] == "satuan roll meter berbeda dari satuan bahan yard"
    assert tdk[so["id"]]["kode"] == "TERTAHAN" and "SO-GRG-X" in tdk[so["id"]]["alasan"], tdk[so["id"]]
    # gudang eksplisit sama hasilnya
    r2 = await klien.get(f"/api/makloon-orders/{o['id']}/steps/1/roll-suggestion?warehouse_id={d['wh']}",
                         headers=kepala_admin)
    assert r2.status_code == 200 and r2.json()["total_qty"] == 600.0, r2.text


async def test_GRG2_U7b_panjang_kosong(db, klien, kepala_admin, dunia_grg):
    """Roll berpanjang 0 ikut diperingatkan `PANJANG_KOSONG`, bukan disaring diam-diam."""
    d = await produk_baru(db, dunia_grg)
    await roll(db, d, 100)
    nol = await roll(db, d, 0)
    o = await spk(klien, kepala_admin, d, 100)
    j = (await klien.get(f"/api/makloon-orders/{o['id']}/steps/1/roll-suggestion", headers=kepala_admin)).json()
    assert [x["kode"] for x in j["tidak_disarankan"]] == ["PANJANG_KOSONG"], j
    assert j["tidak_disarankan"][0]["roll_id"] == nol["id"]
    assert j["tidak_disarankan"][0]["alasan"] == "panjang kosong — ukur dulu"


async def test_GRG2_U8_cadangan_sendiri_dulu(db, klien, kepala_admin, dunia_grg):
    """SPK dibuat dulu, roll sesudahnya (cadangan otomatis tidak mengunci apa pun). Roll B (lebih baru) dikunci cadangan
    SPK ini; roll A (lebih tua) bebas. Keduanya 150, T 150 → roll B (cadangan sendiri didahulukan dari FIFO)."""
    d = await produk_baru(db, dunia_grg)
    await db.products.update_one({"id": d["g"]}, {"$set": {"hpp_perkiraan": 10_000}})   # G1-H: bahan tanpa harga ditolak saat order dibuat
    o = await spk(klien, kepala_admin, d, 150)
    assert not [x async for x in db.inventory_rolls.find({"product_id": d["g"]})]
    a = await roll(db, d, 150, received="2026-11-01")
    b = await roll(db, d, 150, received="2026-11-05")
    res = await db.material_reservations.find_one({"ref_id": o["id"], "product_id": d["g"], "status": "active"})
    if not res:
        res = {"id": "mres_grg_u8", "ref_id": o["id"], "product_id": d["g"], "status": "active", "qty": 150.0,
               "mko_id": o["id"], "mko_number": o["mko_number"], "owner_entity_id": KSC}
        await db.material_reservations.insert_one(dict(res))
    kunci = {"id": "rsv_grg_u8", "ref": {"type": "makloon", "id": res["id"], "number": o["mko_number"], "mko_id": o["id"],
                                         "mko_number": o["mko_number"], "pr_id": "", "pr_number": "", "entity_id": KSC},
             "qty": 150.0, "status": "reserved", "created_at": "2026-11-05T03:00:00+00:00"}
    await db.inventory_rolls.update_one({"id": b["id"]}, {"$set": {"length_reservations": [kunci],
                                                                  "length_reserved": 150.0}})
    r = await klien.get(f"/api/makloon-orders/{o['id']}/steps/1/roll-suggestion", headers=kepala_admin)
    assert r.status_code == 200, r.text
    j = r.json()
    assert [x["id"] for x in j["rolls"]] == [b["id"]], j
    assert j["rolls"][0]["cadangan_spk_ini"] is True and j["status"] == "pas" and j["tidak_disarankan_total"] == 0
    assert j["kandidat_total"] == 2
    # tanpa cadangan sendiri: FIFO → roll A
    await db.inventory_rolls.update_one({"id": b["id"]}, {"$set": {"length_reservations": [], "length_reserved": 0}})
    await db.material_reservations.update_one({"id": res["id"]}, {"$set": {"status": "released"}})
    j2 = (await klien.get(f"/api/makloon-orders/{o['id']}/steps/1/roll-suggestion", headers=kepala_admin)).json()
    assert [x["id"] for x in j2["rolls"]] == [a["id"]] and j2["rolls"][0]["cadangan_spk_ini"] is False, j2


async def test_GRG2_U9_jumlah_spk_kosong(db, klien, kepala_admin, dunia_grg):
    d = await produk_baru(db, dunia_grg)
    await roll(db, d, 100)
    o = await spk(klien, kepala_admin, d, 100)
    await db.makloon_orders.update_one({"id": o["id"]}, {"$set": {"steps.0.input_qty": 0}})
    r = await klien.get(f"/api/makloon-orders/{o['id']}/steps/1/roll-suggestion", headers=kepala_admin)
    assert r.status_code == 400, r.text
    det = r.json()["detail"]
    assert det["code"] == "JUMLAH_SPK_KOSONG"
    assert det["message"] == "Jumlah bahan langkah 1 belum diisi — saran roll butuh jumlah SPK.", det
    r = await klien.get(f"/api/makloon-orders/{o['id']}/steps/9/roll-suggestion", headers=kepala_admin)
    assert r.status_code == 404, r.text


async def test_GRG2_U10_izin_pt(db, klien, kepala_admin, dunia_grg, akun, sesi, peran_manajer_kosong):
    d = await produk_baru(db, dunia_grg)
    await roll(db, d, 100)
    o = await spk(klien, kepala_admin, d, 100)
    url = f"/api/makloon-orders/{o['id']}/steps/1/roll-suggestion"
    # G3-A (keputusan pemilik: petugas gudang bekerja per gudang, bukan per PT): penugasan PT admin gudang tidak membatasi;
    # peran gudang yang disetel "per PT" tetap tertutup untuk PT lain.
    kanda = await akun("warehouse_admin", entitas=(KANDA,))
    r = await klien.get(url, headers=await sesi(kanda, entitas=KANDA))
    assert r.status_code == 200 and r.json()["total_qty"] == 100.0, r.text
    peran = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Admin Gudang Satu PT GRG2", "base_role": "warehouse_admin", "description": "peran uji", "traits": {"lingkup_kerja": "pt"}})
    assert peran.status_code == 200, peran.text
    satu_pt = await akun((peran.json().get("role") or peran.json())["id"], entitas=(KANDA,))
    r = await klien.get(url, headers=await sesi(satu_pt, entitas=KANDA))
    assert r.status_code in (403, 404), r.text
    kosong = await akun(await peran_manajer_kosong(), entitas=(KSC,))
    r = await klien.get(url, headers=await sesi(kosong))
    assert r.status_code == 403, r.text
    r = await klien.get(url, headers=kepala_admin)
    assert r.status_code == 200 and r.json()["total_qty"] == 100.0, r.text


async def test_GRG2_U11_bacaan_terpotong_fifo(db, klien, kepala_admin, dunia_grg, monkeypatch):
    """Bacaan roll dibatasi `MAKS_BACA_ROLL` (di sini 2): yang dibaca = dua roll TERTUA menurut `received_date` (bukan
    urutan sisip), `kandidat_dibatasi` menyala. Roll ber-`bin_code` kosong (None) tetap bisa diurutkan untuk tampilan."""
    d = await produk_baru(db, dunia_grg)
    muda = await roll(db, d, 150, received="2026-11-05")    # disisip pertama, tetapi termuda
    tua = await roll(db, d, 150, received="2026-11-01")
    tengah = await roll(db, d, 150, received="2026-11-02")
    await db.inventory_rolls.update_one({"id": tua["id"]}, {"$set": {"bin_code": None}})
    o = await spk(klien, kepala_admin, d, 300)
    monkeypatch.setattr(saran, "MAKS_BACA_ROLL", 2)
    r = await klien.get(f"/api/makloon-orders/{o['id']}/steps/1/roll-suggestion", headers=kepala_admin)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["kandidat_total"] == 2 and j["kandidat_dibatasi"] is True, j
    assert [x["id"] for x in j["rolls"]] == [tua["id"], tengah["id"]], j["rolls"]   # rak "" < "A-01"
    assert muda["id"] not in {x["id"] for x in j["rolls"]} and (j["total_qty"], j["status"]) == (300.0, "pas")
    # stok kurang tidak diakui saat bacaan terpotong: 150 + 150 = 300 < bawah 1.000 × 0,97 = 970
    h = saran.pilih_roll_utuh([{"id": "a", "length": 150.0}, {"id": "b", "length": 150.0}], 1000, P, terpotong=True)
    assert (h["status"], h["kandidat_dibatasi"]) == ("di_luar_toleransi", True), h
