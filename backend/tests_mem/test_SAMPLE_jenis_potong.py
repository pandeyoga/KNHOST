"""Catatan lapangan pemilik no. 11: petugas potong tahu contohnya jenis apa. Jenis, banyak potong, dan ukurannya dibaca dari pesanannya selama belum
dipotong, lalu dibekukan di tugasnya. Satu daftar jenis: `sample_sale_service.SAMPLE_KINDS`."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_alur as pa
from tests_mem.pembantu_kirim import KSC, so_kini

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pa.buat_dunia(db, akun, sesi, kepala_admin)


async def _pesan(klien, db, d, items, **isi):
    r = await klien.post("/api/sales-orders", headers=d["h_sales"], json={
        "customer_id": d["toko"][KSC]["id"], "entity_id": KSC, "payment_term_code": "NET30", "fulfillment_method": "kirim", "shipping_address_id": d["toko"][KSC]["a"], "order_type": "sample",
        "sample_billing": "free", "sample_reason": "Contoh untuk toko", "items": items, **isi})
    assert r.status_code == 200, r.text
    oid = r.json()["id"]
    if r.json()["status"] == "approved":
        x = await klien.post(f"/api/sample-orders/{oid}/confirm", headers=d["adm"], json={})
        assert x.status_code == 200, x.text
    return await so_kini(db, oid)


def _baris(pid, qty, jenis):
    return {"product_id": pid, "quantity": qty, "unit": "meter", "is_sample": True, "sample_kind": jenis}


async def _komputer(klien, d, so):
    r = await klien.get("/api/outbound/tasks", headers=d["h"]["woven"], params={"task_subtype": "sample_cut", "exclude_status": "dispatched,cancelled"})
    assert r.status_code == 200, r.text
    return [t for t in r.json() if t["order_id"] == so["id"]]


async def _hp(klien, d, so):
    r = await klien.get("/api/wms/tasks", headers=d["h"]["woven"], params={"jenis": "sample_cut"})
    assert r.status_code == 200, r.text
    return [t for t in r.json() if t["order_id"] == so["id"]]


def _ringkas(tugas):
    return sorted((t["product_name"], t["sample_potong"]["label"], t["sample_potong"]["teks"]) for t in tugas)


async def test_jenis_dan_ukurannya_tampil_di_komputer_hp_meja_dan_picking_list(klien, db, d):
    a, b = await pa.barang(db, d, "Kain Hanger", "woven", rol=(20,)), await pa.barang(db, d, "Kain Standar", "woven", rol=(20,))
    so = await _pesan(klien, db, d, [_baris(a, 0.4, "hanger"), _baris(b, 2, "standard")])
    harap = [("Kain Hanger", "Hanger", "Hanger, 1 potong 0,4 meter"), ("Kain Standar", "Standar", "Standar, 1 potong 2 meter")]
    assert _ringkas(await _komputer(klien, d, so)) == harap and _ringkas(await _hp(klien, d, so)) == harap
    r = await klien.get("/api/cutting/desk", headers=d["adm"])
    meja = [x for q in r.json()["queues"] for x in q["rows"] if x["order_id"] == so["id"]]
    assert sorted((x["product_name"], x["sample_potong"]["teks"]) for x in meja) == [(n, t) for n, _l, t in harap]
    p = await pa.buka(klien, d, "woven", so)
    assert sorted((x["product_name"], x["sample_potong"]["teks"]) for x in p["barang"]) == [(n, t) for n, _l, t in harap]
    r = await klien.get(f"/api/pdf/render/picking_list/{so['id']}?format=html", headers=d["h"]["woven"])
    assert r.status_code == 200 and "Hanger, 1 potong 0,4 meter" in r.text and "Standar, 1 potong 2 meter" in r.text


async def test_diubah_sales_sebelum_dipotong_ikut_sesudahnya_tidak(klien, db, d):
    """Tugas yang belum dipotong membaca jenisnya dari pesanan (juga tugas lama tanpa jenis); yang sudah dipotong tetap seperti waktu dipotong."""
    a = await pa.barang(db, d, "Kain Diubah", "woven", rol=(20,))
    so = await _pesan(klien, db, d, [_baris(a, 0.4, "standard")])
    t, = await _komputer(klien, d, so)
    await db.wms_tasks.update_one({"id": t["id"]}, {"$unset": {"sample_line": "", "sample_potong": ""}})      # bentuk tugas dari sebelum ini
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"items.0.sample_kind": "hanger"}})
    t, = await _hp(klien, d, so)
    assert t["sample_potong"]["label"] == "Hanger" and "sample_potong" not in await db.wms_tasks.find_one({"id": t["id"]}), "dibaca, tidak ditulis massal"
    roll = (await pa.rolls(db, a))[0]
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/cut-sample", headers=d["h"]["woven"], json={"roll_id": roll["id"], "actual_length": 0.5})
    assert r.status_code == 200 and r.json()["cut"]["sample_potong"]["teks"] == "Hanger, 1 potong 0,5 meter", r.text      # untuk labelnya
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"items.0.sample_kind": "standard"}})
    assert (await _komputer(klien, d, so))[0]["sample_potong"]["teks"] == "Hanger, 1 potong 0,5 meter"
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["length_remaining"] == 19.5
    from services.rfid_print_service import _snapshot
    anak = await db.inventory_rolls.find_one({"parent_roll_id": roll["id"]}, {"_id": 0})
    assert (_snapshot(anak, "Kain", "K", None)["kata"], _snapshot(roll, "Kain", "K", None)["kata"]) == ("Hanger", "Roll"), "label dari printer RFID ikut menyebut jenisnya"


async def test_satu_barang_dua_jenis_tetap_jelas(klien, db, d):
    a = await pa.barang(db, d, "Kain Dua Jenis", "woven", rol=(20,))
    so = await _pesan(klien, db, d, [_baris(a, 0.4, "hanger"), _baris(a, 3, "standard")])
    tugas = await _komputer(klien, d, so)
    assert _ringkas(tugas) == [("Kain Dua Jenis", "Hanger", "Hanger, 1 potong 0,4 meter"), ("Kain Dua Jenis", "Standar", "Standar, 1 potong 3 meter")]
    await db.wms_tasks.update_many({"order_id": so["id"]}, {"$unset": {"sample_line": ""}})      # tugas lama: dikenali dari jumlahnya
    tugas = await _hp(klien, d, so)
    assert sorted(t["sample_potong"]["teks"] for t in tugas) == ["Hanger, 1 potong 0,4 meter", "Standar, 1 potong 3 meter"]
    standar = next(t for t in tugas if t["sample_potong"]["jenis"] == "standard")
    r = await klien.post(f"/api/outbound/tasks/{standar['id']}/cut-sample", headers=d["h"]["woven"], json={"roll_id": (await pa.rolls(db, a))[0]["id"], "actual_length": 2.5})
    assert r.status_code == 200, r.text
    baris = {i["sample_kind"]: i for i in (await so_kini(db, so["id"]))["items"]}
    assert (baris["standard"]["sample_cut_status"], baris["standard"]["quantity"]) == ("cut", 2.5), "yang dipotong yang Standar"
    assert (baris["hanger"]["sample_cut_status"], baris["hanger"]["quantity"]) == ("requested", 0.4)
    hanger = next(t for t in tugas if t["sample_potong"]["jenis"] == "hanger")
    r = await klien.post(f"/api/outbound/tasks/{hanger['id']}/cut-sample", headers=d["h"]["woven"], json={"roll_id": (await pa.rolls(db, a))[0]["id"], "actual_length": 0.4})
    assert r.status_code == 200, r.text
    kini = {i["sample_kind"]: i for i in (await so_kini(db, so["id"]))["items"]}
    assert kini["hanger"]["child_roll_id"] and kini["hanger"]["child_roll_id"] != kini["standard"]["child_roll_id"] == baris["standard"]["child_roll_id"]


async def test_katalog_menyebut_potongan_dasar_dan_soft(klien, db, d):
    from services import sample_sale_service as smp
    order = {"items": [{"product_id": "p1", "is_sample": True, "sample_kind": "catalogue"}, {"product_id": "p2", "is_sample": True, "sample_kind": "catalogue"}],
             "catalogue": {"base": [{"product_id": "p1", "quantity": 1.0}, {"product_id": "p2", "quantity": 1.0}], "soft": {"product_id": "p2", "quantity": 2.0}}}
    t = lambda pid, q: {"task_subtype": "sample_cut", "product_id": pid, "quantity": q, "unit": "yard"}
    assert smp.rincian_potong(order, t("p1", 1.0))["teks"] == "Katalog, 1 potong 1 yard"
    x = smp.rincian_potong(order, t("p2", 3.0))
    assert x["teks"] == "Katalog, 1 potong 1 yard dan 1 potong 2 yard (soft), jumlah 3 yard" and [p["ukuran"] for p in x["potong"]] == [1.0, 2.0]


async def test_hasil_potong_tetap_menyebut_jenisnya_di_daftar_ambil(klien, db, d):
    """Satu dari dua contoh barang yang sama sudah dipotong: hasil potongnya menyebut jenisnya, yang satu lagi tetap tertulis menunggu dipotong."""
    a = await pa.barang(db, d, "Kain Sebagian", "woven", rol=(20,))
    so = await _pesan(klien, db, d, [_baris(a, 0.4, "hanger"), _baris(a, 3, "standard")])
    hanger = next(t for t in await _komputer(klien, d, so) if t["sample_potong"]["jenis"] == "hanger")
    r = await klien.post(f"/api/outbound/tasks/{hanger['id']}/cut-sample", headers=d["h"]["woven"], json={"roll_id": (await pa.rolls(db, a))[0]["id"], "actual_length": 0.4})
    assert r.status_code == 200, r.text
    p = await pa.buka(klien, d, "woven", so)
    assert [x["contoh"] for x in p["rolls"]] == ["Hanger, 1 potong 0,4 meter"] and [x["contoh"] for x in p["tanpa_roll"]] == ["Standar, 1 potong 3 meter"]
    r = await klien.get(f"/api/pdf/render/picking_list/{so['id']}?format=html", headers=d["h"]["woven"])
    assert "Kain Sebagian, Hanger, 1 potong 0,4 meter" in r.text and "Potong contoh: Standar, 1 potong 3 meter" in r.text


async def test_potong_semua_dan_c5_membawa_jenisnya(klien, db, d):
    from services import handheld_tasks
    a, b = await pa.barang(db, d, "Kain Semua A", "woven", rol=(20,)), await pa.barang(db, d, "Kain Semua B", "woven", rol=(20,))
    so = await _pesan(klien, db, d, [_baris(a, 0.3, "hanger"), _baris(b, 1.5, "standard")])

    class C5:
        warehouse_ids, entity_ids = [d["w"]["woven"]], [KSC]

        def warehouse_name(self, _wid):
            return "Gudang"

        def __getattr__(self, _n):
            return lambda *_a: ""
    baris = [t for t in await db.wms_tasks.find({"order_id": so["id"]}, {"_id": 0}).to_list(None)]
    isi = await handheld_tasks._list_cutting(C5(), "cutting", 500)
    judul = {t["title"] for t in isi if t["doc_id"] in {x["id"] for x in baris}}
    assert judul == {"Kain Semua A · Hanger, 1 potong 0,3 meter", "Kain Semua B · Standar, 1 potong 1,5 meter"}
    r = await klien.post(f"/api/outbound/so/{so['id']}/cut-samples", headers=d["h"]["woven"], json={"warehouse_id": d["w"]["woven"]})
    assert r.status_code == 200, r.text
    assert sorted(c["sample_potong"]["teks"] for c in r.json()["cut"]) == ["Hanger, 1 potong 0,3 meter", "Standar, 1 potong 1,5 meter"]
