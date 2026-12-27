"""G4-A putaran 2 — siapa membaca apa (sopir, sales, akun satu PT, cetakannya), dan kemampuan tab lama di papan Rencana kirim:
daftar ambil gabungan, cek siap beserta sebabnya, ambil sendiri sampai serah terima, dan pesanan sample."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KANDA, KSC, ambil_semua, armada, barang, hari, pesan, sj, so_kini

pytestmark = pytest.mark.anyio
LG, PJ = "/api/logistics", "/api/logistics/perjalanan"


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("lain"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _kiriman(klien, d, so):
    return (await pk.rencana(klien, d, so["id"]))["rencana"]


async def _muatan(klien, d, *so):
    out = []
    for s in so:
        r, = await _kiriman(klien, d, s)
        out.append({"order_id": s["id"], "rencana_id": r["id"], "versi": r["versi"]})
    return out


async def _truk(klien, db, d, *so, i=0):
    """Perjalanan berisi pesanan ini, semua surat jalannya sudah terbit."""
    p = await pk.perjalanan(klien, d, armada(d, i), await _muatan(klien, d, *so))
    for s in so:
        await ambil_semua(klien, db, d, s["id"])
    x = await pk.terbit_truk(klien, d, p['id'], h=d["h_log"], status=None)
    assert x.status_code == 200 and not x.json()["belum"], x.text
    return p


async def _html(klien, h, jenis, sid):
    return await klien.get(f"/api/pdf/render/{jenis}/{sid}", headers=h, params={"format": "html"})


@pytest.fixture
async def sopir_dibatasi(d):
    """Pilihan "Sopir hanya melihat tugasnya" menyala; keadaan bawaannya (seluas PT) diuji di `test_GB_G4-A_p3_sopir.py`."""
    await pk.atur("logistik.sopir_hanya_tugasnya", True, semua_pt=True)
    yield
    await pk.atur("logistik.sopir_hanya_tugasnya", False, semua_pt=True)


async def test_sopir_hanya_membaca_kiriman_yang_ditugaskan(klien, db, d, akun, sesi, sopir_dibatasi):
    so = await pesan(klien, db, d, [(await barang(db, d, "Katun Sopir"), 50)])
    await _truk(klien, db, d, so)
    k = await db.logistics_deliveries.find_one({"order_id": so["id"]}, {"_id": 0})
    lain = await sesi(await akun("driver", entitas=(KSC,)))
    for h, tampil in ((d["h_sopir"], True), (lain, False)):
        daftar = (await klien.get(f"{LG}/deliveries", headers=h)).json()
        assert (k["id"] in {x["id"] for x in daftar}) is tampil and (tampil or daftar == [])
        for ujung in ("", "/manifest"):
            x = await klien.get(f"{LG}/deliveries/{k['id']}{ujung}", headers=h)
            assert x.status_code == (200 if tampil else 404), (ujung, x.text)
        for url in ("summary", "dashboard", "history"):
            x = await klien.get(f"{LG}/{url}", headers=h)
            assert x.status_code == 200 and (so["number"] in x.text or k["number"] in x.text or url != "dashboard") is (tampil or url != "dashboard"), (url, x.text)
        ringkas = (await klien.get(f"{LG}/summary", headers=h)).json()
        assert ringkas["counts"]["prepared"] == (1 if tampil else 0), ringkas
    assert (await klien.get(f"{LG}/dashboard", headers=lain)).json()["active"] == []
    assert k["id"] in {x["id"] for x in (await klien.get(f"{LG}/deliveries", headers=d["h_log"])).json()}     # petugas logistik tetap melihat semua


async def test_truk_dua_pt_tidak_memperlihatkan_pt_lain(klien, db, d, akun, sesi):
    a = await pesan(klien, db, d, [(await barang(db, d, "Katun KSC"), 50)])
    b = await pesan(klien, db, d, [(await barang(db, d, "Katun Kanda", ent=KANDA), 50)], ent=KANDA)
    p = await _truk(klien, db, d, a, b)
    h = await sesi(await akun("sales_admin", entitas=(KANDA,)), entitas=KANDA)
    x = await klien.get(f"{PJ}/{p['id']}", headers=h)
    assert x.status_code == 200, x.text
    isi = x.json()
    assert [m["order_number"] for m in isi["muatan"]] == [b["number"]] and isi["jumlah_lain"] == 1 and a["number"] not in x.text
    assert len(isi["pengiriman"]) == 1
    daftar = await klien.get(PJ, headers=h)
    assert b["number"] in daftar.text and a["number"] not in daftar.text
    penuh = (await klien.get(f"{PJ}/{p['id']}", headers=d["h_log"])).json()
    assert len(penuh["muatan"]) == 2 and not penuh.get("jumlah_lain")


async def test_cetakan_rekap_mengikuti_pembacanya(klien, db, d):
    """Sales hanya mencetak pesanannya; petugas logistik dan sopir truk itu mencetak semuanya."""
    a = await pesan(klien, db, d, [(await barang(db, d, "Katun Rekap A"), 50)])
    b = await pesan(klien, db, d, [(await barang(db, d, "Katun Rekap B"), 50)])
    p = await _truk(klien, db, d, a, b)
    dua = (await klien.get("/api/auth/me", headers=d["h_sales2"])).json()
    dua = dua.get("user") or dua
    await db.sales_orders.update_one({"id": b["id"]}, {"$set": {"sales_id": dua["id"], "created_by": dua["id"], "sales_team": []}})
    for h, ada, tidak in ((d["h_sales"], a, b), (d["h_sales2"], b, a)):
        x = await _html(klien, h, "trip_recap", p["id"])
        if x.status_code == 403 and "cetak" in x.text.lower():
            pytest.fail("sales tidak berizin cetak: pakai akun lain untuk uji ini")
        assert x.status_code == 200, x.text
        assert ada["number"] in x.text and tidak["number"] not in x.text and "1 tujuan lain" in x.text
    x = await _html(klien, d["h_log"], "trip_recap", p["id"])
    assert a["number"] in x.text and b["number"] in x.text and "tujuan lain" not in x.text
    c = await pesan(klien, db, d, [(await barang(db, d, "Katun Rekap C"), 50)])
    q = await _truk(klien, db, d, c, i=1)
    assert (await _html(klien, d["h_sales2"], "trip_recap", q["id"])).status_code == 403


async def test_daftar_ambil_gabungan_per_gudang(klien, db, d):
    """Beberapa pesanan sekaligus, satu daftar per gudang; pesanan yang dipecah hanya memuat kiriman yang dipilih."""
    ka, kb = await barang(db, d, "Ambil A", harga=12345), await barang(db, d, "Ambil B", harga=12345)
    t = d["toko"][KSC]
    pecah = await pesan(klien, db, d, [(ka, 50), (kb, 50)], rencana=[
        {"baris": [{"line_id": ka, "qty": 50}], "cara": "kirim", "address_id": t["a"], "tanggal": hari(1), "kurir": {"jenis": "armada"}},
        {"baris": [{"line_id": kb, "qty": 50}], "cara": "kirim", "address_id": t["b"], "tanggal": hari(4), "kurir": {"jenis": "armada"}}])
    utuh = await pesan(klien, db, d, [(await barang(db, d, "Ambil C", harga=12345), 50)])
    r1, r2 = await _kiriman(klien, d, pecah)
    ru, = await _kiriman(klien, d, utuh)
    pilih = {"kiriman": [{"order_id": pecah["id"], "rencana_id": r1["id"]}, {"order_id": utuh["id"], "rencana_id": ru["id"]}]}
    await ambil_semua(klien, db, d, utuh["id"])
    x = await klien.post(f"{LG}/trip/picking-list", headers=d["h_log"], json=pilih)
    assert x.status_code == 200, x.text
    g, = x.json()["warehouses"]
    assert (g["warehouse_id"], g["roll_count"], g["picked_count"]) == (d["wid"], 2, 1)
    assert {(r["order_number"], r["product_name"], r["picked"]) for r in g["rolls"]} == {(pecah["number"], "Ambil A", False), (utuh["number"], "Ambil C", True)}
    semua = (await klien.post(f"{LG}/trip/picking-list", headers=d["h_log"], json={"order_ids": [pecah["id"]]})).json()
    assert {r["product_name"] for w in semua["warehouses"] for r in w["rolls"]} == {"Ambil A", "Ambil B"}
    c = await klien.post(f"{LG}/trip/picking-list/cetak", headers=d["h_log"], json=pilih)
    assert c.status_code == 200 and c.headers["content-type"] == "application/pdf" and c.content[:4] == b"%PDF"
    from services import pdf_service, trip_service
    html, _ = await pdf_service.cetak_lepas(trip_service.dokumen_ambil(x.json()), [KSC], "html")
    assert all(r["roll_no"] in html for r in g["rolls"]) and "Ambil B" not in html and "Sudah" in html and "12.345" not in html
    assert "1 dari 2 roll sudah diambil" in html and "Perusahaan" not in html
    assert (await klien.post(f"{LG}/trip/picking-list", headers=d["h_log"], json={"kiriman": []})).status_code == 400


async def test_cek_siap_menyebut_sebabnya(klien, db, d):
    a = await pesan(klien, db, d, [(await barang(db, d, "Siap A"), 50)])
    b = await pesan(klien, db, d, [(await barang(db, d, "Siap B"), 50)])
    await ambil_semua(klien, db, d, a["id"])
    pilih = {"kiriman": [{"order_id": x["order_id"], "rencana_id": x["rencana_id"]} for x in await _muatan(klien, d, a, b)]}
    x = (await klien.post(f"{LG}/trip/check", headers=d["h_log"], json=pilih)).json()
    per = {r["order_number"]: r for r in x["rows"]}
    assert not x["ready"] and per[a["number"]]["ready"] and per[b["number"]]["reason"] == "Barangnya belum diambil gudang."
    assert (per[a["number"]]["diambil"], per[b["number"]]["diambil"], per[b["number"]]["butuh"]) == (50, 0, 50)
    await db.wms_tasks.update_one({"order_id": b["id"]}, {"$set": {"picked_qty": 20}})
    x = (await klien.post(f"{LG}/trip/check", headers=d["h_log"], json=pilih)).json()
    sebagian = {r["order_number"]: r for r in x["rows"]}[b["number"]]
    assert sebagian["ready"] and sebagian["diambil"] == 20 and "Baru sebagian diambil" in sebagian["reason"], sebagian
    await db.sales_orders.update_one({"id": a["id"]}, {"$set": {"qc_request": {"mode": "full", "status": "pending", "note": "cek warna"}}})
    x = (await klien.post(f"{LG}/trip/check", headers=d["h_log"], json=pilih)).json()
    sebab = {r["order_number"]: r for r in x["rows"]}[a["number"]]
    assert not sebab["ready"] and sebab["reason"], sebab


async def test_ambil_sendiri_dari_papan_sampai_serah_terima(klien, db, d):
    """Papan → terbitkan surat jalan → siapkan pengambilan → serah terima dengan kode: pesanannya selesai diterima."""
    k = await barang(db, d, "Ambil Sendiri")
    so = await pesan(klien, db, d, [(k, 50)], rencana=[{"baris": [{"line_id": k, "qty": 50}], "cara": "ambil", "lokasi_ambil": d["situs"], "tanggal": hari(0)}])
    await ambil_semua(klien, db, d, so["id"])

    async def baris():
        return next(r for r in (await klien.get(f"{LG}/rencana", headers=d["h_log"], params={"q": so["number"], "page_size": 100})).json()["items"]
                    if r["order_id"] == so["id"])
    r = await baris()
    assert r["cara"] == "ambil" and r["keadaan"] == "siap" and r["gudang"][0]["id"] == d["wid"]
    x = await klien.post(f"{LG}/surat-jalan/{so['id']}/terbit", headers=d["h_gdg"], json={
        "warehouse_id": d["wid"], "rencana_id": r["rencana_id"], "roll_ids": [y["id"] for y in (await pk.layar_muat(klien, d, so["id"]))["rolls"]]})
    assert x.status_code == 200, x.text
    r = await baris()
    s, = r["surat_jalan"]
    if not s["logistics_id"]:
        x = await klien.post(f"{LG}/deliveries", headers=d["h_log"], json={"mode": "self_pickup", "shipment_ids": s["shipment_ids"]})
        assert x.status_code == 200, x.text
        s, = (await baris())["surat_jalan"]
    kirim = await db.logistics_deliveries.find_one({"id": s["logistics_id"]}, {"_id": 0})
    assert kirim["mode"] == "self_pickup" and kirim["pickup_code"]
    x = await klien.post(f"{LG}/deliveries/{kirim['id']}/pickup-handover", headers=d["h_log"], json={
        "pickup_code": kirim["pickup_code"], "picker_name": "Bu Rina", "picker_id_no": "3273010101010001"})
    assert x.status_code == 200, x.text
    assert (await _kiriman(klien, d, so))[0]["keadaan"] == "selesai" and (await so_kini(db, so["id"]))["status"] in ("delivered", "done", "completed")


async def test_pesanan_sample_di_papan_dan_dimuat(klien, db, d):
    """Sample tampil di papan sebagai satu kiriman, dipotong gudang, dan ikut truk bersama pesanan biasa."""
    k = await barang(db, d, "Katun Sample", rol=(50,))
    r = await klien.post("/api/sales-orders", headers=d["h_sales"], json={
        "customer_id": d["toko"][KSC]["id"], "shipping_address_id": d["toko"][KSC]["a"], "entity_id": KSC, "payment_term_code": "NET30",
        "order_type": "sample", "sample_billing": "free", "sample_reason": "Contoh untuk toko", "items": [{"product_id": k, "quantity": 1, "unit": "meter", "is_sample": True}]})
    assert r.status_code == 200, r.text
    oid = r.json()["id"]
    so = await so_kini(db, oid)
    if so["status"] == "approved":      # sample gratis: disetujui sejak dibuat, admin sales tetap memeriksa kelengkapannya
        for langkah, isi in (("verify", {"note": "uji"}), ("confirm", {})):
            x = await klien.post(f"/api/sales-orders/{oid}/{langkah}", headers=d["adm"], json=isi)
            assert x.status_code == 200, (langkah, x.text)
    papan = (await klien.get(f"{LG}/rencana", headers=d["h_log"], params={"q": so["number"], "page_size": 100})).json()["items"]
    baris, = [x for x in papan if x["order_id"] == oid]
    assert baris["sample"] and baris["dari"] == 1 and baris["bisa_dimuat"], baris
    p = await pk.perjalanan(klien, d, armada(d), [{"order_id": oid, "rencana_id": baris["rencana_id"], "versi": baris["versi"]}])
    pilih = {"kiriman": [{"order_id": oid, "rencana_id": baris["rencana_id"]}]}
    g, = (await klien.post(f"{LG}/trip/picking-list", headers=d["h_log"], json=pilih)).json()["warehouses"]
    assert [x["product_name"] for x in g["tanpa_roll"]] == ["Katun Sample"] or g["rolls"], g
    t, = await pk.tugas(db, oid)
    roll = await db.inventory_rolls.find_one({"product_id": k}, {"_id": 0, "id": 1})
    x = await klien.post(f"/api/outbound/tasks/{t['id']}/cut-sample", headers=d["h_gdg"], json={"roll_id": roll["id"], "actual_length": 1.0})
    assert x.status_code == 200, x.text
    x = await klien.post(f"/api/cutting/orders/{oid}/receive", headers=d["adm"], json={})
    g, = (await klien.post(f"{LG}/trip/picking-list", headers=d["h_log"], json=pilih)).json()["warehouses"]
    assert g["picked_count"] == 1 and g["tanpa_roll"] == [], g
    await db.rfid_tags.insert_many([{"id": f"tag_{r_['id']}", "epc": f"E{i:023d}", "status": "active", "roll_id": r_["id"], "owner_entity_id": KSC}
                                    async for i, r_ in _nomori(db.inventory_rolls.find({"product_id": k, "is_sample_cut": True}, {"_id": 0, "id": 1}))])
    async for r_ in db.inventory_rolls.find({"product_id": k, "is_sample_cut": True}, {"_id": 0, "id": 1}):
        await db.inventory_rolls.update_one({"id": r_["id"]}, {"$set": {"rfid_tag_id": f"tag_{r_['id']}"}})
    x = await pk.terbit_truk(klien, d, p['id'], h=d["h_log"], status=None)
    assert x.status_code == 200 and not x.json()["belum"] and len(x.json()["terbit"]) == 1, x.text
    assert [round(s["qty"], 2) for s in await sj(db, oid)] == [1.0]


async def _nomori(kursor):
    i = 0
    async for x in kursor:
        i += 1
        yield i, x


async def test_rincian_pesanan_membawa_alamat_pelanggan_untuk_mengubah_kiriman(klien, db, d):
    """Layar Ubah kiriman memilih alamat dari jawaban ini. Alamat yang diarsipkan dan akun yang tidak boleh mengubah tidak menerimanya."""
    a = await pesan(klien, db, d, [(await barang(db, d, "Ubah Alamat"), 50)], jadi=False)
    t = d["toko"][KSC]
    x = (await klien.get(f"/api/sales-orders/{a['id']}/rencana-kirim", headers=d["h_sales"])).json()
    assert x["boleh_diubah"] and x["pelanggan"]["id"] == t["id"] and {k["id"] for k in x["pelanggan"]["addresses"]} == {t["a"], t["b"]}
    await db.customers.update_one({"id": t["id"], "addresses.id": t["b"]}, {"$set": {"addresses.$.archived_at": "2026-01-01"}})
    x = (await klien.get(f"/api/sales-orders/{a['id']}/rencana-kirim", headers=d["h_sales"])).json()
    assert [k["id"] for k in x["pelanggan"]["addresses"]] == [t["a"]]
    x = (await klien.get(f"/api/sales-orders/{a['id']}/rencana-kirim", headers=d["h_gdg"])).json()
    assert not x["boleh_diubah"] and x["pelanggan"] is None
