"""GUDANG-2 (T-37) — Perkiraan Hasil Jadi terbuka berisi: order makloon yang sedang berjalan, dan alat hitung bahan dua arah.

Rantai uji `g5d_bantu`: benang (kg) → tenun (aturan 3 %) → greige (yard) → PFD (kontrak 2 %) → celup (kontrak 4 %) → jadi (yard).
Faktor ke jadi: benang 0,97 ÷ 0,164592 × 0,98 × 0,96 = 5,544512 yard per kg · greige 0,9408 · PFD 0,96.

* K1  mau 1.000 yard: PFD 1.041,67 yard, greige 1.062,93 yard, benang 180,36 kg; sama dengan bahan yang diisikan ke SPK, dan dibalik cukup.
* K2  stok yang ada dan kurangnya ditulis di tiap tingkat.
* K3  belum ada rute: memakai urutan order terakhir; draf tidak dipakai.
* K4  belum ada rute dan order: tidak ditebak; bahan bisa dipilih bila tepat satu proses.
* K5  gramasi kosong: diberi tahu apa yang kurang, bukan 1 banding 1.
* K6  jumlah kosong, nol, atau minus ditolak.
* B1  order berjalan: dikirim, perkiraan, kembali, sisa; draf dan batal tidak ikut.
* B2  hasil kurang di luar toleransi ditandai beserta selisihnya.
* B3  PT lain dan orang tanpa izin order makloon tidak melihatnya; tidak ada angka uang.
"""
import json

import pytest

from core_utils import now_iso
from g5d_bantu import KSC, KSC2, KG_YD, aturan, buat_rantai, buat_spk, dekat, langkah_tenun, roll, rute_jadi, uid

F_BENANG = 0.97 / KG_YD * 0.98 * 0.96


async def _barang_polos(db, d, **isi):
    pid = uid("prod")
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Barang {pid[-4:]}", "stage": "finished", "fabric_type": "woven", "gramasi": 120,
                                  "lebar": 1.5, "base_unit": "yard", "status": "active", "lifecycle": "produksi", "created_at": now_iso(), **isi})
    return pid


@pytest.fixture(scope="module")
async def rantai(db, klien, kepala_admin):
    d = await buat_rantai(db)
    await rute_jadi(klien, kepala_admin, d)
    await aturan(klien, kepala_admin, stage_code="tenun", susut_pct=3)
    await roll(db, d, d["y"], 100, unit_cost=40_000)
    await roll(db, d, d["g"], 500, unit="yard", unit_cost=12_000)
    return d


async def _butuh(klien, h, pid, qty, **p):
    r = await klien.get("/api/makloon-perkiraan/kebutuhan", headers=h, params={"product_id": pid, "qty": qty, **p})
    assert r.status_code == 200, r.text
    return r.json()


async def test_K1_K2_seribu_yard_butuh_berapa(klien, kepala_admin, rantai):
    d = rantai
    j = await _butuh(klien, kepala_admin, d["v"], 1000)
    assert j["ready"] and j["asal"]["jenis"] == "rute"
    barang = [x for x in j["rantai"] if x["jenis"] == "barang"]
    assert [x["product_id"] for x in barang] == [d["v"], d["p"], d["g"], d["y"]]
    assert [x["satuan"] for x in barang] == ["yard", "yard", "yard", "kg"]
    assert [x["butuh"] for x in barang[:3]] == [1000, 1041.67, 1062.93]
    assert dekat(barang[3]["butuh"], 1000 / F_BENANG, 0.02)
    assert [(x["ada"], x["kurang"]) for x in barang[1:3]] == [(0, 1041.67), (500, 562.93)]
    assert barang[3]["ada"] == 100 and dekat(barang[3]["kurang"], barang[3]["butuh"] - 100)
    proses = [x for x in j["rantai"] if x["jenis"] == "proses"]
    assert [x["susut_pct"] for x in proses] == [4, 2, 3] and proses[0]["mitra"] == "Pencelup G5D"
    # Satu rumus: bahan yang sama dengan rencana SPK dari rute, dan dibalik lewat jalan "jadinya berapa" cukup untuk 1.000 yard.
    r = await klien.get("/api/makloon-orders/plan-from-route", headers=kepala_admin, params={"product_id": d["v"], "qty": 1000})
    assert r.json()["payload"]["material_qty"] == j["bahan"]["butuh"]
    r = await klien.get("/api/makloon-perkiraan/dari-bahan", headers=kepala_admin, params={"product_id": d["y"], "qty": j["bahan"]["butuh"]})
    hasil = {x["product_id"]: x for x in r.json()["items"]}[d["v"]]["estimasi_jadi"]
    assert 1000 <= round(hasil, 1) < 1000.2 and j["hasil_bahan"] >= 1000


async def test_K3_tanpa_rute_memakai_order_terakhir(klien, db, kepala_admin, rantai):
    d = rantai
    pid = await _barang_polos(db, d)
    langkah = [{"stage_code": "celup", "process_type": "celup", "makloon_id": d["mC"], "output_product_id": pid}]
    spk = await buat_spk(klien, kepala_admin, d, material=d["p"], qty=200, unit="yard", steps=langkah)
    j = await _butuh(klien, kepala_admin, pid, 960)
    assert not j["ready"] and j["bisa_pilih"], "order yang masih draf belum menjadi contoh"
    r = await klien.post(f"/api/makloon-orders/{spk['id']}/issue", headers=kepala_admin, json={"step_seq": 1, "from_warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    j = await _butuh(klien, kepala_admin, pid, 960)
    assert j["ready"] and j["asal"] == {"jenis": "order", "id": spk["id"], "nama": f"Order {spk['mko_number']}"}
    assert (j["bahan"]["product_id"], j["bahan"]["satuan"]) == (d["p"], "yard") and dekat(j["bahan"]["butuh"], 1000, 0.011)
    r = await klien.get("/api/makloon-perkiraan/dari-bahan", headers=kepala_admin, params={"product_id": d["p"], "qty": 100})
    assert {x["product_id"]: x["estimasi_jadi"] for x in r.json()["items"]}[pid] == 96
    r = await klien.get("/api/makloon-perkiraan", headers=kepala_admin, params={"product_id": pid})
    assert r.json()["ready"] and r.json()["sumber"]["di_mitra"][0]["estimasi_jadi"] == 192


async def test_K4_K5_tidak_ditebak(klien, db, kepala_admin, rantai):
    d = rantai
    pid = await _barang_polos(db, d)
    j = await _butuh(klien, kepala_admin, pid, 1000)
    assert not j["ready"] and j["bisa_pilih"] and "rute" in j["reason"]
    satu = await _butuh(klien, kepala_admin, pid, 960, bahan_id=d["p"])
    assert satu["ready"] and satu["asal"]["jenis"] == "pilihan" and [x["jenis"] for x in satu["rantai"]] == ["barang", "proses", "barang"]
    dua = await _butuh(klien, kepala_admin, pid, 1000, bahan_id=d["y"])
    assert not dua["ready"] and "lebih dari satu proses" in dua["reason"] and dua["bisa_pilih"]
    greige = await _butuh(klien, kepala_admin, d["g2"], 1000, bahan_id=d["y"])
    assert greige["ready"] and dekat(greige["bahan"]["butuh"], 1000 * KG_YD / 0.97, 0.02) and greige["bahan"]["satuan"] == "kg"
    kosong = await _barang_polos(db, d, gramasi=0, lebar=0, stage="grey")
    j = await _butuh(klien, kepala_admin, kosong, 1000, bahan_id=d["y"])
    assert not j["ready"] and "gramasi" in j["reason"] and j["rincian"]


async def test_K7_susut_seratus_persen(klien, db, kepala_admin, rantai):
    """Susut 100% berarti tidak ada hasil: sebabnya disebut, bukan gramasi yang kosong."""
    d = rantai
    await db.makloon_yield_rules.update_many({"stage_code": "tenun"}, {"$set": {"susut_pct": 100}})
    try:
        j = await _butuh(klien, kepala_admin, d["v"], 1000)
        assert not j["ready"] and "susut" in j["reason"] and "100%" in j["reason"] and "gramasi" not in j["reason"], j
        b = await klien.get("/api/makloon-perkiraan/dari-bahan", headers=kepala_admin, params={"product_id": d["y"], "qty": 100})
        baris = next(x for x in b.json()["items"] if x["product_id"] == d["v"])
        assert baris["estimasi_jadi"] is None and baris["sebab"] == "susutnya 100%"
        k = (await klien.get("/api/makloon-perkiraan", headers=kepala_admin, params={"product_id": d["v"]})).json()
        assert any("susutnya 100%" in x["catatan_faktor"] for x in k["sumber"]["stok"])
    finally:
        await db.makloon_yield_rules.update_many({"stage_code": "tenun"}, {"$set": {"susut_pct": 3}})   # dipakai uji berikutnya


async def test_K6_jumlah_tidak_sah(klien, kepala_admin, rantai):
    for qty in ("0", "-5", "nan", "inf", "abc", ""):
        r = await klien.get("/api/makloon-perkiraan/kebutuhan", headers=kepala_admin, params={"product_id": rantai["v"], "qty": qty})
        assert r.status_code in (400, 422), (qty, r.text)


async def _jalan(klien, h, **p):
    r = await klien.get("/api/makloon-perkiraan/berjalan", headers=h, params=p)
    assert r.status_code == 200, r.text
    return r.json()


async def test_B1_B2_order_berjalan(klien, db, kepala_admin, rantai):
    d = rantai
    draf = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=50, steps=[langkah_tenun(d)])
    jalan = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100, steps=[langkah_tenun(d), {
        "stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": d["mB"], "contract_id": d["kB"], "output_product_id": d["p"]}])
    r = await klien.post(f"/api/makloon-orders/{jalan['id']}/issue", headers=kepala_admin, json={"step_seq": 1, "from_warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    baris = {x["mko_id"]: x for x in (await _jalan(klien, kepala_admin))["items"]}
    assert draf["id"] not in baris
    b = baris[jalan["id"]]
    kira = round(100 * 0.97 / KG_YD, 2)
    assert (b["dikirim"], b["satuan_bahan"], b["satuan_hasil"], b["keadaan"]) == (100, "kg", "yard", "di_mitra")
    assert dekat(b["perkiraan"], kira) and b["kembali"] == 0 and dekat(b["sisa"], kira) and b["selisih"] is None
    assert b["seq"] == 1 and b["jumlah_langkah"] == 2 and dekat(b["perkiraan_akhir"], 100 * 0.97 / KG_YD * 0.98, 0.02)
    # Hasilnya kembali 400 dari 589 yard: di luar toleransi.
    await db.makloon_orders.update_one({"id": jalan["id"]}, {"$set": {"steps.0.status": "received", "steps.0.actual_output_qty": 400.0,
                                                                      "steps.0.variance": None, "status": "partially_received"}})
    j = await _jalan(klien, kepala_admin, saring="kurang")
    b = {x["mko_id"]: x for x in j["items"]}[jalan["id"]]
    assert b["keadaan"] == "kurang" and b["kembali"] == 400 and dekat(b["selisih"], 400 - 100 * 0.97 / KG_YD, 0.02) and b["sisa"] == 0
    assert "Pretreat" in b["berikut"] and j["jumlah"]["kurang"] >= 1
    await db.makloon_orders.update_one({"id": jalan["id"]}, {"$set": {"status": "cancelled"}})
    assert jalan["id"] not in {x["mko_id"] for x in (await _jalan(klien, kepala_admin))["items"]}


async def test_B3_hak_lihat_dan_tanpa_uang(klien, db, kepala_admin, akun, sesi, peran_tanpa_acuan, rantai):
    d = rantai
    spk = await buat_spk(klien, kepala_admin, d, material=d["g"], qty=77, unit="yard", steps=[{
        "stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": d["mB"], "contract_id": d["kB"], "output_product_id": d["p"]}])
    r = await klien.post(f"/api/makloon-orders/{spk['id']}/issue", headers=kepala_admin, json={"step_seq": 1, "from_warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    admin = await _jalan(klien, kepala_admin)
    assert spk["id"] in {x["mko_id"] for x in admin["items"]}
    assert not any(k in json.dumps(admin) for k in ("tariff", "value", "nilai", "harga", "cost"))
    lain = {**await sesi(await akun("manager", entitas=(KSC2,))), "X-Entity-Id": KSC2}
    assert spk["id"] not in {x["mko_id"] for x in (await _jalan(klien, lain))["items"]}
    hitung = await peran_tanpa_acuan({"makloon_estimate": ["view"], "product": ["view"]})
    h = {**await sesi(await akun(hitung, entitas=(KSC,))), "X-Entity-Id": KSC}
    assert (await klien.get("/api/makloon-perkiraan/berjalan", headers=h)).status_code == 403
    j = await _butuh(klien, h, d["v"], 100)
    j.pop("_nominal_hidden", None)   # catatan penyamar: kelompok yang disembunyikan dari orang ini
    assert j["ready"] and not any(k in json.dumps(j) for k in ("nilai", "hpp", "harga", "cost"))
    tanpa = await peran_tanpa_acuan({"product": ["view"]})
    h = {**await sesi(await akun(tanpa, entitas=(KSC,))), "X-Entity-Id": KSC}
    assert (await klien.get("/api/makloon-perkiraan/kebutuhan", headers=h, params={"product_id": d["v"], "qty": 1})).status_code == 403
