"""ALUR-KIRIM (C1, C3) — Buat pengiriman memberi nomor surat jalan yang belum mencatat apa pun; stok, penjualan, dan tagihan baru tercatat saat
Berangkat, Diserahkan ke kurir, atau Serahkan dengan kode. Server mati dan dua orang bersamaan: `scripts/uji_mati/kirim_transit.py`."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_alur as pa, pembantu_kirim as pk
from tests_mem.pembantu_alur import ambil, barang, buat_pengiriman, gerbang, ke_transit, muat, siap, tekan
from tests_mem.pembantu_kirim import KANDA, KSC, hari, pesan, sj, so_kini

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("alur"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pa.buat_dunia(db, akun, sesi, kepala_admin)


async def _siap(klien, db, d, nama, *rol, gudang="woven", ent=KSC, **kw):
    """Pesanan satu barang yang semua rollnya sudah di tempat muatnya → (pesanan, baris Siap dimuat)."""
    a = await barang(db, d, nama, gudang, rol=rol or (50, 51), ent=ent)
    so = await pesan(klien, db, d, [(a, sum(rol or (50, 51)))], ent=ent, **kw)
    if gudang == "soreang":
        await ambil(klien, d, gudang, so)
    else:
        await ke_transit(klien, d, gudang, so)
    k, = await siap(klien, d, so)
    return so, k


async def _jurnal(db, *orders):
    ids = [s["id"] async for s in db.shipments.find({"order_id": {"$in": [o["id"] for o in orders]}}, {"_id": 0, "id": 1})]
    return await db.journal_entries.count_documents({"source_id": {"$in": ids}, "status": {"$ne": "void"}})


async def _status_roll(db, k):
    return {r["status"] async for r in db.inventory_rolls.find({"id": {"$in": [x["roll_id"] for x in k["rolls"]]}}, {"_id": 0, "status": 1})}


async def test_nomor_surat_dulu_catatan_saat_berangkat_dua_pesanan_dua_pt(klien, db, d):
    so1, k1 = await _siap(klien, db, d, "Dua PT Satu")
    so2, k2 = await _siap(klien, db, d, "Dua PT Dua", 30, 31, 32, gudang="knitting", ent=KANDA)
    p = await buat_pengiriman(klien, d, [muat(k1), muat(k2)], foto=False)
    nomor = [m["surat"]["nomor"] for m in p["muatan"]]
    assert p["status"] == "disusun" and len(set(nomor)) == 2 and all(m["surat"]["berlaku"] is False and m["surat"]["cetakan"] == 1 for m in p["muatan"]) and [m["surat"]["roll"] for m in p["muatan"]] == [2, 3]
    assert p["tombol"] == {"aksi": "berangkat", "label": "Berangkat", "boleh": False, "sebab": "Ambil foto muat dulu."}
    assert await sj(db, so1["id"]) == [] and await _jurnal(db, so1, so2) == 0 and await _status_roll(db, k1) == {"committed"} and (await so_kini(db, so1["id"]))["status"] == "picked"
    assert await siap(klien, d, so1) == [], "yang sudah masuk pengiriman tidak ditawarkan lagi"
    assert (await tekan(klien, d, p["id"], status=400))["code"] == "FOTO_MUAT_KOSONG"
    await db.perjalanan_kirim.update_one({"id": p["id"]}, {"$set": {"photos": [pa.FOTO]}})
    assert (await tekan(klien, d, p["id"], siapa=d["h_sopir"], status=403)), "bukan tombol sopir"
    p = await tekan(klien, d, p["id"])
    assert p["status"] == "berangkat" and all(m["surat"]["berlaku"] for m in p["muatan"]) and p["tombol"]["aksi"] == ""
    s1, = await sj(db, so1["id"])
    s2, = await sj(db, so2["id"])
    assert [s1["shipment_no"], s2["shipment_no"]] == nomor and (s1["entity_id"], s2["entity_id"]) == (KSC, KANDA) and (s1["qty"], s2["qty"]) == (101, 93) and s1["warehouse_id"] == d["w"]["transit"]
    assert await _status_roll(db, k1) == {"in_transit_sales"} and (await so_kini(db, so1["id"]))["status"] == "shipped" and await _jurnal(db, so1) >= 2 and await _jurnal(db, so2) >= 2
    kirim = [x async for x in db.logistics_deliveries.find({"perjalanan_id": p["id"]}, {"_id": 0})]
    assert len(kirim) == 2 and {x["status"] for x in kirim} == {"in_transit"} and all(x["photos"] for x in kirim)
    n = await _jurnal(db, so1, so2)
    assert (await tekan(klien, d, p["id"]))["status"] == "berangkat" and await _jurnal(db, so1, so2) == n and len(await sj(db, so1["id"])) == 1, "ditekan lagi tidak mencatat dua kali"


async def test_sebagian_roll_dulu_sisanya_tetap_siap_dimuat(klien, db, d):
    so, k = await _siap(klien, db, d, "Sebagian", 40, 41, 42)
    dua = [r["roll_id"] for r in k["rolls"][:2]]
    p = await buat_pengiriman(klien, d, [muat(k, dua)], db=db)
    sisa, = await siap(klien, d, so)
    assert sisa["siap"]["roll"] == 1 and sisa["rolls"][0]["roll_id"] == k["rolls"][2]["roll_id"]
    assert (await buat_pengiriman(klien, d, [muat(k, dua)], vehicle_plate="D 1 LAIN", status=409))["code"] == "SUDAH_DIMUAT"
    await tekan(klien, d, p["id"])
    s, = await sj(db, so["id"])
    assert {x["roll_id"] for x in s["rolls"]} == set(dua) and (await so_kini(db, so["id"]))["status"] == "partially_shipped"
    p2 = await buat_pengiriman(klien, d, [muat((await siap(klien, d, so))[0])], db=db)
    await tekan(klien, d, p2["id"])
    assert len(await sj(db, so["id"])) == 2 and (await so_kini(db, so["id"]))["status"] == "shipped"


async def test_isi_diganti_cetakan_kedua_dan_dikeluarkan_nomornya_batal(klien, db, d):
    so1, k1 = await _siap(klien, db, d, "Ganti Satu", 40, 41, 42)
    so2, k2 = await _siap(klien, db, d, "Ganti Dua")
    p = await buat_pengiriman(klien, d, [muat(k1), muat(k2)], db=db)
    no = p["muatan"][0]["surat"]["nomor"]
    dua = [r["roll_id"] for r in k1["rolls"][:2]]
    p = await buat_pengiriman(klien, d, [{**muat(k1, dua), "versi": None}, {**muat(k2), "versi": None}], pid=p["id"], versi=p["versi"])
    assert (p["muatan"][0]["surat"]["nomor"], p["muatan"][0]["surat"]["cetakan"], p["muatan"][1]["surat"]["cetakan"]) == (no, 2, 1)
    r = await klien.post(f"/api/logistics/perjalanan/{p['id']}/muatan/{p['muatan'][0]['id']}/keluarkan", headers=d["h"]["transit"], json={"alasan": "Rollnya basah"})
    assert r.status_code == 200, r.text
    p = r.json()
    assert [x["nomor"] for x in p["surat_batal"]] == [no] and p["surat_batal"][0]["sebab"] == "Rollnya basah" and len(p["muatan"]) == 1 and (await siap(klien, d, so1))[0]["siap"]["roll"] == 3
    r = await klien.post(f"/api/logistics/perjalanan/{p['id']}/batal", headers=d["h_log"], json={"alasan": "Truknya mogok"})
    assert r.status_code == 200 and len(r.json()["surat_batal"]) == 2 and (await siap(klien, d, so2))[0]["siap"]["roll"] == 2, r.text
    assert await sj(db, so1["id"]) == [] and await sj(db, so2["id"]) == []


async def test_ditahan_syarat_bayar_menahan_truk_dan_disebut_yang_mana(klien, db, d):
    so1, k1 = await _siap(klien, db, d, "Boleh Jalan")
    so2, k2 = await _siap(klien, db, d, "Belum Bayar")
    p = await buat_pengiriman(klien, d, [muat(k1), muat(k2)], db=db)
    await db.sales_orders.update_one({"id": so2["id"]}, {"$set": {"payment_term_code": "CBD", "payment_term": "CBD", "payment_terms": "CBD"}})
    x = await tekan(klien, d, p["id"], status=409)
    assert x["code"] == "KIRIMAN_DITAHAN" and [m["order_number"] for m in x["muatan"]] == [so2["number"]] and await sj(db, so1["id"]) == [] and await _status_roll(db, k1) == {"committed"}, x
    p = (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"])).json()
    assert p["muatan"][1]["tahan"]["kode"] == "bayar" and not p["tombol"]["boleh"] and so2["number"] in p["tombol"]["sebab"]
    r = await klien.post(f"/api/logistics/perjalanan/{p['id']}/muatan/{p['muatan'][1]['id']}/keluarkan", headers=d["h_log"], json={"alasan": "Belum dibayar"})
    assert r.status_code == 200 and (await tekan(klien, d, p["id"]))["status"] == "berangkat" and len(await sj(db, so1["id"])) == 1
    b, = await siap(klien, d, so2)
    assert not b["boleh"] and b["tahan"]["minta_izin"] == "keuangan" and b["tahan"]["diminta_pada"] == ""
    assert (await buat_pengiriman(klien, d, [muat(b)], status=409))["code"] == "KIRIMAN_DITAHAN"
    r = await klien.post("/api/logistics/siap-dimuat/minta-izin", headers=d["h_log"], json={"order_id": so2["id"], "rencana_id": b["rencana_id"], "warehouse_id": d["w"]["transit"]})
    assert r.status_code == 200 and r.json()["pada"] and (await siap(klien, d, so2))[0]["tahan"]["diminta_pada"] == r.json()["pada"], r.text


@pytest.mark.parametrize("cara", ["soreang", "soreang_diambil", "kirim_ulang"])
async def test_syarat_bayar_dinilai_lagi_walau_suratnya_sudah_berlaku(klien, db, d, kepala_admin, cara):
    """Uangnya hilang sesudah surat jalannya berlaku (gudang bergerbang), atau sesudah kirimannya gagal: barangnya tetap tidak jalan sebelum dibayar atau diizinkan."""
    gudang = "woven" if cara == "kirim_ulang" else "soreang"
    tempat = "transit" if cara == "kirim_ulang" else "soreang"
    so, k = await _siap(klien, db, d, f"Bayar Lagi {cara}", 40, 41, gudang=gudang)
    lain, k2 = await _siap(klien, db, d, f"Teman Truk {cara}", 30, gudang=gudang)
    kw = {"mode": "diambil", "vehicle_plate": "", "driver_name": ""} if cara == "soreang_diambil" else {}
    p = await buat_pengiriman(klien, d, [muat(k), *([] if kw else [muat(k2)])], tempat=tempat, db=db, **kw)
    if cara == "kirim_ulang":
        await tekan(klien, d, p["id"])
        lg_ = (await sj(db, so["id"]))[0]["logistics_id"]
        r = await klien.post(f"/api/logistics/deliveries/{lg_}/transition", headers=d["h_log"], json={"to": "failed", "reason": "Toko sedang tutup"})
        assert r.status_code == 200, r.text
        r, = await pk.kiriman(klien, d, so["id"])
        p = await pk.perjalanan(klien, d, pk.armada(d, 0, driver_user_id="", driver_name="Pak Umar", warehouse_id=d["w"]["transit"]), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}])
        await db.perjalanan_kirim.update_one({"id": p["id"]}, {"$set": {"photos": [{"id": "f1", "kind": "load", "filename": "muat.jpg", "at": "2026-12-29", "by": "uji", "path": "x"}]}})
    else:
        await tekan(klien, d, p["id"], tahap="surat_jalan", aksi="serahkan" if cara == "soreang_diambil" else "berangkat")
    n, stok = await _jurnal(db, so, lain), await _status_roll(db, k)
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"payment_term_code": "CBD", "payment_term": "CBD", "payment_terms": "CBD"}})
    isi = {"aksi": "serahkan", "kode": p["kode_ambil"], "nama_pengambil": "Pak Joko"} if cara == "soreang_diambil" else {}
    x = await tekan(klien, d, p["id"], status=409, **isi)
    assert x["code"] == "KIRIMAN_DITAHAN" and [m["order_number"] for m in x["muatan"]] == [so["number"]] and "Rp" not in x["message"], x
    kini = (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"])).json()
    assert kini["status"] == "disusun" and kini["muatan"][0]["tahan"]["kode"] == "bayar" and not kini["tombol"]["boleh"] and so["number"] in kini["tombol"]["sebab"], kini["tombol"]
    assert (await _jurnal(db, so, lain), await _status_roll(db, k)) == (n, stok)
    r = await klien.post(f"/api/sales-orders/{so['id']}/dispatch-payment-release", headers=kepala_admin, json={"reason": "Manajer sudah bicara dengan toko"})
    assert r.status_code == 200, r.text
    p = await tekan(klien, d, p["id"], **isi)
    assert p["status"] in ("berangkat", "selesai") and await _jurnal(db, so, lain) == n


async def test_soreang_dua_tahap_gerbang_hijau_sesudah_surat_berlaku(klien, db, d):
    so, k = await _siap(klien, db, d, "Soreang Kirim", 40, 41, gudang="soreang")
    p = await buat_pengiriman(klien, d, [muat(k)], tempat="soreang", db=db)
    ids = [r["roll_id"] for r in k["rolls"]]
    assert p["lewat_gerbang"] and p["tombol"]["aksi"] == "surat_jalan" and p["tombol"]["label"] == "Terbitkan surat jalan" and await gerbang(db, d, "soreang", ids[0]) != "hijau"
    assert (await tekan(klien, d, p["id"], status=409))["code"] == "SURAT_BELUM_BERLAKU"
    p = await tekan(klien, d, p["id"], tahap="surat_jalan")
    assert p["status"] == "disusun" and p["muatan"][0]["surat"]["berlaku"] and p["tombol"]["aksi"] == "berangkat" and [await gerbang(db, d, "soreang", i) for i in ids] == ["hijau"] * 2
    assert len(await sj(db, so["id"])) == 1 and (await so_kini(db, so["id"]))["status"] == "shipped"
    p = await tekan(klien, d, p["id"], tahap="surat_jalan")      # ditekan lagi: keadaannya sama, tidak ada surat kedua
    assert p["tombol"]["aksi"] == "berangkat" and len(await sj(db, so["id"])) == 1
    lihat = p["muatan"][0]["rolls"]
    assert all(r["dimuat"] and r["terkunci"] for r in lihat)
    p = await tekan(klien, d, p["id"], roll_ids=[r["roll_id"] for r in lihat if r["dimuat"]])      # yang tampil di layarnya sendiri tidak ditolak
    assert p["status"] == "berangkat" and len(await sj(db, so["id"])) == 1
    # surat yang sudah berlaku dibatalkan sebelum truknya berangkat: nomornya batal, penggantinya nomor baru
    so2, k2 = await _siap(klien, db, d, "Soreang Batal", 30, 31, gudang="soreang")
    p = await buat_pengiriman(klien, d, [muat(k2)], tempat="soreang", db=db, vehicle_plate="D 8801 AK")
    p = await tekan(klien, d, p["id"], tahap="surat_jalan")
    lama, = await sj(db, so2["id"])
    r = await klien.post(f"/api/logistics/surat-jalan/{lama['id']}/batal", headers=d["h_log"], json={"alasan": "Salah truk"})
    assert r.status_code == 200, r.text
    p = (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"])).json()
    assert p["muatan"][0]["surat"]["nomor"] != lama["shipment_no"] and not p["muatan"][0]["surat"]["berlaku"] and [x["nomor"] for x in p["surat_batal"]] == [lama["shipment_no"]] and p["tombol"]["aksi"] == "surat_jalan"
    p = await tekan(klien, d, p["id"], tahap="surat_jalan")
    assert (await sj(db, so2["id"]))[0]["shipment_no"] == p["muatan"][0]["surat"]["nomor"]


async def test_diserahkan_ke_ekspedisi_resi_dan_foto_menyusul(klien, db, d):
    so, k = await _siap(klien, db, d, "Ekspedisi")
    assert (await buat_pengiriman(klien, d, [muat(k)], mode="expedition", vehicle_plate="", driver_name="", status=400))["code"] == "EKSPEDISI_KOSONG"
    x = await klien.post("/api/logistics/ekspedisi", headers=d["h_log"], json={"nama": "Indah Cargo Uji", "layanan": [{"nama": "Reguler"}]})
    assert x.status_code == 200, x.text
    p = await buat_pengiriman(klien, d, [muat(k)], mode="expedition", ekspedisi_id=x.json()["id"], service_level="Reguler", vehicle_plate="", driver_name="", foto=False)
    assert p["tombol"] == {"aksi": "berangkat", "label": "Diserahkan ke kurir", "boleh": True, "sebab": ""}
    p = await tekan(klien, d, p["id"])
    kirim, = [x async for x in db.logistics_deliveries.find({"perjalanan_id": p["id"]}, {"_id": 0})]
    assert p["status"] == "berangkat" and kirim["status"] == "in_transit" and kirim["mode"] == "expedition" and not kirim["tracking_no"] and len(await sj(db, so["id"])) == 1


async def test_diambil_pelanggan_dengan_kode(klien, db, d):
    so, k = await _siap(klien, db, d, "Diambil")
    p = await buat_pengiriman(klien, d, [muat(k)], mode="diambil", vehicle_plate="", driver_name="", foto=False)
    kode = (await db.perjalanan_kirim.find_one({"id": p["id"]}))["kode_ambil"]
    assert p["mode_label"] == "Diambil pelanggan" and p["tombol"]["aksi"] == "serahkan" and len(kode) >= 4 and (p["kode_ambil"] == kode or p["kode_ambil_tersembunyi"])
    assert (await tekan(klien, d, p["id"], status=409))["code"] == "CARA_BEDA"
    x = await tekan(klien, d, p["id"], aksi="serahkan", kode="SALAH1", nama_pengambil="Pak Joko", status=400)
    assert x["code"] == "KODE_SALAH" and await sj(db, so["id"]) == []
    assert (await tekan(klien, d, p["id"], aksi="serahkan", kode=kode, nama_pengambil="", status=400))["code"] == "PENGAMBIL_KOSONG"
    p = await tekan(klien, d, p["id"], aksi="serahkan", kode=f" {kode[:3].lower()}-{kode[3:]}", nama_pengambil="Pak Joko", siapa=d["h"]["transit"])
    kirim, = [x async for x in db.logistics_deliveries.find({"perjalanan_id": p["id"]}, {"_id": 0})]
    assert p["status"] == "selesai" and kirim["status"] == "delivered" and kirim["pod"]["receiver_name"] == "Pak Joko" and len(await sj(db, so["id"])) == 1, p["status"]
    assert (await tekan(klien, d, p["id"], aksi="serahkan", kode=kode, nama_pengambil="Pak Joko"))["status"] == "selesai" and len(await sj(db, so["id"])) == 1


@pytest.mark.parametrize("cara", ["berangkat", "surat_jalan", "serahkan"])
async def test_belum_dibayar_ditolak_dengan_kalimat_yang_sama(klien, db, d, cara):
    """Syarat bayarnya gugur sesudah pengirimannya dibuat. Yang menekan orang gudang: kalimatnya sama dengan di Siap dimuat, tanpa angka uang."""
    tempat = "soreang" if cara == "surat_jalan" else "transit"
    so, k = await _siap(klien, db, d, f"Belum Bayar {cara}", gudang="soreang" if cara == "surat_jalan" else "woven")
    p = await buat_pengiriman(klien, d, [muat(k)], tempat=tempat, db=db, **({"mode": "diambil", "vehicle_plate": "", "driver_name": "", "foto": False} if cara == "serahkan" else {}))
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"payment_term_code": "CBD", "payment_term_name": "CBD", "payment_term_days": 0}})
    isi = {"aksi": "serahkan", "kode": (await db.perjalanan_kirim.find_one({"id": p["id"]}))["kode_ambil"], "nama_pengambil": "Pak Joko"} if cara == "serahkan" else {
        "tahap": cara}
    x = await tekan(klien, d, p["id"], siapa=d["h"][tempat], status=409, **isi)
    assert x["code"] == "KIRIMAN_DITAHAN" and "belum dibayar sesuai syarat bayarnya" in x["message"] and "Rp" not in str(x), x
    assert x["muatan"][0]["order_id"] == so["id"] and "belum dibayar sesuai syarat bayarnya" in x["muatan"][0]["sebab"]
    assert await sj(db, so["id"]) == [] and await _status_roll(db, k) == {"committed"} and (await db.perjalanan_kirim.find_one({"id": p["id"]}))["status"] == "disusun"


async def test_roll_berubah_sesudah_dimuat_menahan_seluruh_truk(klien, db, d):
    so1, k1 = await _siap(klien, db, d, "Utuh")
    so2, k2 = await _siap(klien, db, d, "Ditahan Mutu")
    p = await buat_pengiriman(klien, d, [muat(k1), muat(k2)], db=db)
    rid = k2["rolls"][0]["roll_id"]
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"status": "blocked", "hold": {"held": True, "prev_status": "committed", "reason": "Kotor"}}})
    x = await tekan(klien, d, p["id"], status=409)
    assert x["code"] in ("ROLL_BERUBAH", "KIRIMAN_DITAHAN") and k2["rolls"][0]["roll_no"] in x["message"] and await _status_roll(db, k1) == {"committed"} and await sj(db, so1["id"]) == [], x


async def test_surat_jalan_lama_ikut_truk_tanpa_dicatat_dua_kali(klien, db, d):
    from services.shipment_service import dispatch_task
    so1, _k = await _siap(klien, db, d, "Versi Lama", 60)
    t = await db.wms_tasks.find_one({"order_id": so1["id"], "status": {"$ne": "cancelled"}}, {"_id": 0})
    await dispatch_task(t, None, "versi lama")      # FIXTURE: terbit sebelum alur ini, belum dibuatkan pengiriman
    lama, = await siap(klien, d, so1)
    assert lama["surat_lama"]["shipment_no"] == (await sj(db, so1["id"]))[0]["shipment_no"] and lama["siap"]["roll"] == 1 and lama["boleh"]
    so2, k2 = await _siap(klien, db, d, "Versi Baru")
    p = await buat_pengiriman(klien, d, [muat(lama), muat(k2)], db=db)
    assert p["muatan"][0]["surat"] == {**p["muatan"][0]["surat"], "lama": True, "berlaku": True, "nomor": lama["surat_lama"]["shipment_no"]} and await siap(klien, d, so1) == []
    n = await _jurnal(db, so1)
    p = await tekan(klien, d, p["id"])
    assert p["status"] == "berangkat" and len(await sj(db, so1["id"])) == 1 and await _jurnal(db, so1) == n and (await sj(db, so1["id"]))[0]["logistics_status"] == "in_transit"
    assert {x["status"] async for x in db.logistics_deliveries.find({"perjalanan_id": p["id"]})} == {"in_transit"} and len(await sj(db, so2["id"])) == 1


async def test_pintu_lama_ditutup_dan_menyebut_jalan_barunya(klien, d):
    for alamat in ("/api/outbound/so/x/dispatch-batch", "/api/logistics/perjalanan/x/surat-jalan", "/api/logistics/surat-jalan/x/terbit", "/api/logistics/deliveries", "/api/outbound/so/x/kabari-logistik"):
        r = await klien.post(alamat, headers=d["h_log"], json={})
        assert r.status_code == 410 and "Siap dimuat" in r.text, (alamat, r.text)


async def test_batal_pesanan_sesudah_dibuatkan_pengiriman(klien, db, d):
    so, k = await _siap(klien, db, d, "Batal Di Transit")
    p = await buat_pengiriman(klien, d, [muat(k)], db=db)
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=d["adm"], json={"reason": "Toko tidak jadi"}, params={"reason": "Toko tidak jadi"})
    assert r.status_code == 200, r.text
    x = (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"])).json()
    assert [y["nomor"] for y in x["surat_batal"]] == [p["muatan"][0]["surat"]["nomor"]] and x["muatan"] == [], x["muatan"]
    assert await _status_roll(db, k) == {"available"}
    draf = await db.putaway_orders.find_one({"items.roll_id": k["rolls"][0]["roll_id"]}, {"_id": 0, "status": 1})
    assert draf and draf["status"] == "draft", draf
    assert hari(0)


async def test_surat_jalan_dicetak_sebelum_berangkat(klien, db, d):
    so, k = await _siap(klien, db, d, "Dicetak", 40, 41, 42)
    p = await buat_pengiriman(klien, d, [muat(k)], db=db)
    m = p["muatan"][0]
    r = await klien.get(m["surat"]["cetak"], headers=d["h_log"], params={"format": "html", "download": False})
    assert r.status_code == 200 and m["surat"]["nomor"] in r.text and "D 8800 AK" in r.text and all(x["roll_no"] in r.text for x in k["rolls"]) and "menggantikan cetakan" not in r.text, r.text[:300]
    r = await klien.get(m["surat"]["cetak"], headers=d["h"]["woven"], params={"format": "html"})
    assert r.status_code in (403, 404), "gudang lain tidak mencetaknya"
    p = await buat_pengiriman(klien, d, [{**muat(k, [x["roll_id"] for x in k["rolls"][:2]]), "versi": None}], pid=p["id"], versi=p["versi"])
    r = await klien.get(m["surat"]["cetak"], headers=d["h_log"], params={"format": "html"})
    assert r.status_code == 200 and "ke-2, menggantikan cetakan sebelumnya" in r.text and k["rolls"][2]["roll_no"] not in r.text
    await tekan(klien, d, p["id"])
    r = await klien.get(m["surat"]["cetak"], headers=d["h_log"], params={"format": "html"})
    assert r.status_code == 200 and m["surat"]["nomor"] in r.text and "Pengiriman ke-1" in r.text
