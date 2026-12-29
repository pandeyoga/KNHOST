"""ALUR-KIRIM (C2) — contoh pemilik: satu pesanan woven dan knitting di Rancamalang. Satu picking list per gudang, dibawa ke Transit dengan
dokumennya sendiri-sendiri, dan Transit melihat kelengkapan per gudang asal. Server mati dan dua orang bersamaan: `scripts/uji_mati/kirim_transit.py`."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_alur as pa
from tests_mem.pembantu_alur import ambil, barang, bawa, buka, gerbang, ke_transit, rolls, siap, tiba
from tests_mem.pembantu_kirim import KANDA, KSC, pesan, so_kini

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pa.buat_dunia(db, akun, sesi, kepala_admin)      # pengaturan pagar gudang dibiarkan bawaannya


async def _dua_gudang(klien, db, d, nama, *, woven=(50, 51, 52), knit=(30, 31)):
    a, b = await barang(db, d, f"{nama} Woven", "woven", rol=woven), await barang(db, d, f"{nama} Knit", "knitting", rol=knit)
    so = await pesan(klien, db, d, [(a, sum(woven)), (b, sum(knit))])
    return so, a, b


async def _stok(db, *pids):
    """Jumlah fisik dan dipesan per barang di semua gudang: tidak boleh berubah karena dibawa."""
    out = {}
    async for r in db.inventory_rolls.find({"product_id": {"$in": list(pids)}}, {"_id": 0, "owner_entity_id": 1, "length_remaining": 1, "reserved_ref": 1}):
        k = (r["owner_entity_id"], bool(r.get("reserved_ref")))
        out[k] = round(out.get(k, 0) + r["length_remaining"], 2)
    return out


async def test_satu_picking_list_per_gudang_dan_staf_hanya_melihat_miliknya(klien, db, d):
    so, a, _b = await _dua_gudang(klien, db, d, "Terpisah")
    r = await klien.get("/api/picking-list", headers=d["h"]["woven"])
    assert r.status_code == 200 and {g["warehouse_id"] for g in r.json()["gudang"]} == {d["w"]["woven"]}, r.text
    x = next(x for x in r.json()["gudang"][0]["picking_list"] if x["order_id"] == so["id"])
    assert x["roll"] == {"total": 3, "diambil": 0, "dibawa": 0, "tiba": 0} and x["status"] == "belum_diambil" and x["menunggu_lain"] == ["Gudang Knitting"] and len(x["task_ids"]) == 1
    # yang memegang dua gudang: dua kelompok, tidak pernah satu daftar campur
    r = (await klien.get("/api/picking-list", headers=d["h"]["dua"])).json()["gudang"]
    assert [g["gudang"] for g in r] == ["Gudang Knitting", "Gudang Woven"] and all(g["jalur"]["transit_nama"] == "Gedung Transit" for g in r)
    # staf woven: tidak bisa membuka, memindai, atau membawa milik knitting
    await buka(klien, d, "knitting", so, siapa="woven", status=403)
    roll = (await rolls(db, _b))[0]
    p = await buka(klien, d, "knitting", so)
    satu = next(y for y in p["rolls"] if y["roll_id"] == roll["id"])
    epc = (await db.rfid_tags.find_one({"roll_id": roll["id"]}))["epc"]
    assert satu["epc"] == epc and satu["task_id"] and satu["roll_no"] == roll["roll_no"], "layarnya mencocokkan label atau tag"
    x = await klien.post(f"/api/outbound/tasks/{satu['task_id']}/scan-pick", headers=d["h"]["woven"], params={"roll_id": roll["roll_no"]})
    assert x.status_code in (403, 404) and (await rolls(db, _b))[0]["status"] != "picked"
    await bawa(klien, d, "knitting", so, [roll["id"]], siapa="woven", status=403)
    # roll woven dipindai di picking list knitting oleh staf knitting: ditolak dan disebut
    x = await klien.post(f"/api/outbound/tasks/{satu['task_id']}/scan-pick", headers=d["h"]["knitting"], params={"roll_id": (await rolls(db, a))[0]["roll_no"]})
    assert x.status_code == 400 and "bukan Terpisah Knit" in x.text and "gudang lain" in x.text and "Kembalikan ke raknya" in x.text, x.text
    x = await klien.post(f"/api/outbound/tasks/{satu['task_id']}/scan-pick", headers=d["h"]["knitting"], params={"roll_id": epc})
    assert x.status_code == 200, x.text


async def test_staf_gudang_tidak_membuka_pesanan_yang_barangnya_di_gudang_lain(klien, db, d):
    """W5 — dipisah per gudang, juga saat membaca: pesanan yang seluruh barangnya di Knitting tidak terbuka untuk staf Woven; yang isinya di dua gudang
    hanya memperlihatkan bagian gudangnya di picking list, cek muat, dan cetakannya."""
    b = await barang(db, d, "Milik Knitting", "knitting", rol=(30,))
    lain = await pesan(klien, db, d, [(b, 30)])
    nomor = (await rolls(db, b))[0]["roll_no"]
    baca = [f"/api/sales-orders/{lain['id']}", f"/api/outbound/so/{lain['id']}/loading-check", f"/api/pdf/render/picking_list/{lain['id']}?format=html", f"/api/pdf/render/sales_order/{lain['id']}?format=html"]
    for url in baca:
        r = await klien.get(url, headers=d["h"]["woven"], params={"warehouse_id": d["w"]["knitting"]} if "loading" in url else None)
        assert r.status_code == 403 and "Gudang Knitting" in r.text and nomor not in r.text, (url, r.status_code, r.text[:200])
    for url in ("/api/desks/so-tracker", "/api/sales-orders"):
        r = await klien.get(url, headers=d["h"]["woven"])
        assert r.status_code in (200, 403) and lain["id"] not in r.text, (url, r.text[:200])
    # semua jalan membaca satu pesanan memakai aturan yang sama: obrolan, linimasa, jejak, dan pencarian nomornya
    for url in (f"/api/kerja/obrolan/sales_order/{lain['id']}", f"/api/documents/kejadian/sales_order/{lain['id']}", f"/api/documents/trace/sales_order/{lain['id']}",
                f"/api/documents/refs/sales_order/{lain['id']}", f"/api/documents/relations/sales_order/{lain['id']}"):
        kode = [(await klien.get(url, headers=d["h"][g])).status_code for g in ("woven", "knitting")]
        assert kode == [403, 200], (url, kode)
    for url, isi in (("/api/documents/resolve", {"number": lain["number"]}), ("/api/documents/trace-search", {"q": lain["number"]})):
        r = [(await klien.get(url, headers=d["h"][g], params=isi)).text for g in ("woven", "knitting")]
        assert lain["id"] not in r[0] and lain["id"] in r[1], (url, r)
    assert (await klien.get(baca[0], headers=d["h"]["knitting"])).status_code == 200 and (await klien.get(baca[0], headers=d["h_log"])).status_code == 200
    so, x, y = await _dua_gudang(klien, db, d, "Dibaca Berdua")
    assert (await klien.get(f"/api/sales-orders/{so['id']}", headers=d["h"]["woven"])).status_code == 200
    r = await klien.get(f"/api/pdf/render/picking_list/{so['id']}?format=html", headers=d["h"]["woven"])
    assert r.status_code == 200 and all(z["roll_no"] in r.text for z in await rolls(db, x)) and not any(f">{z['roll_no']}<" in r.text for z in await rolls(db, y)), "hanya rollnya sendiri"
    r = await klien.get(f"/api/outbound/so/{so['id']}/loading-check", headers=d["h"]["woven"])
    assert r.status_code == 200 and not {z["id"] for z in await rolls(db, y)} & {z["id"] for z in r.json().get("rolls") or []}
    # begitu dibawa ke Transit, petugas Transit boleh membukanya, dan gudang asalnya tetap
    await bawa(klien, d, "woven", so, await ambil(klien, d, "woven", so))
    assert [(await klien.get(f"/api/sales-orders/{so['id']}", headers=d["h"][g])).status_code for g in ("transit", "woven")] == [200, 200]


async def test_staf_satu_pt_mengerjakan_pesanan_pt_lain_di_gudangnya(klien, db, d, akun, sesi):
    """Gudang bukan milik satu PT: staf yang ditugaskan di satu PT tetap membuka, memindai, dan membawa pesanan PT lain yang barangnya di gudangnya."""
    u = await akun("warehouse", entitas=(KSC,))
    await db.users.update_one({"id": u["id"]}, {"$set": {"location_warehouse_ids": [d["w"]["woven"]]}})
    satu = {**d, "h": {**d["h"], "satu": await sesi(u)}}
    a = await barang(db, d, "PT Lain", "woven", rol=(50,), ent=KANDA)
    so = await pesan(klien, db, d, [(a, 50)], ent=KANDA)
    p = await buka(klien, satu, "woven", so, siapa="satu")
    r = await klien.post(f"/api/outbound/tasks/{p['rolls'][0]['task_id']}/scan-pick", headers=satu["h"]["satu"], params={"roll_id": p["rolls"][0]["roll_no"]})
    assert r.status_code == 200, r.text
    y = await bawa(klien, satu, "woven", so, [p["rolls"][0]["roll_id"]], siapa="satu")
    assert y["status"] == "dibawa" and (await klien.get(f"/api/sales-orders/{so['id']}", headers=satu["h"]["satu"])).status_code == 200


async def test_akun_tanpa_gudang_tugas_dan_penugasan_per_lokasi(klien, db, d, akun, sesi):
    """W5 — yang punya gudang tugas selalu dipagari. Yang belum punya tetap bekerja sampai `wms.location_scope_enforced` dinyalakan."""
    so, _a, _b = await _dua_gudang(klien, db, d, "Tanpa Tugas")
    baru = await akun("warehouse", entitas=("ent_ksc", "ent_kanda"))
    d["h"]["baru"] = await sesi(baru)
    await buka(klien, d, "woven", so, siapa="baru")
    await buka(klien, d, "knitting", so, siapa="baru")
    # ditugaskan ke lokasi tanpa menyebut gudang: semua gudang di lokasi itu, tetap terpisah per gudang
    lokasi = (await db.warehouses.find_one({"id": d["w"]["woven"]}))["site_id"]
    await db.users.update_one({"id": baru["id"]}, {"$set": {"location_site_ids": [lokasi]}})
    g = (await klien.get("/api/picking-list", headers=d["h"]["baru"])).json()["gudang"]
    assert [x["gudang"] for x in g] == ["Gudang Knitting", "Gudang Woven"]
    a = await barang(db, d, "Di Soreang", "soreang")
    lain = await pesan(klien, db, d, [(a, 100)])
    await buka(klien, d, "soreang", lain, siapa="baru", status=403)
    await db.users.update_one({"id": baru["id"]}, {"$set": {"location_site_ids": []}})
    async with pa.pagar_gudang():
        await buka(klien, d, "woven", so, siapa="baru", status=403)
        await buka(klien, d, "woven", so)
    await buka(klien, d, "woven", so, siapa="baru")


async def test_contoh_pemilik_dua_gudang_ke_transit(klien, db, d):
    so, a, b = await _dua_gudang(klien, db, d, "Contoh")
    semula = await _stok(db, a, b)
    ids = await ambil(klien, d, "woven", so)
    p = await buka(klien, d, "woven", so)
    assert p["status"] == "diambil" and p["aksi"]["bawa"] == {"boleh": True, "sebab": "", "roll": 3, "roll_ids": p["aksi"]["bawa"]["roll_ids"]} and set(p["aksi"]["bawa"]["roll_ids"]) == set(ids)
    assert await gerbang(db, d, "woven", ids[0]) != "hijau", "belum ada dokumen bawanya"
    w = await bawa(klien, d, "woven", so, ids)
    assert w["roll"] == {"total": 3, "tiba": 0, "di_jalan": 3, "kendala": 0} and w["asal"]["nama"] == "Gudang Woven" and w["tujuan"]["nama"] == "Gedung Transit"
    assert [await gerbang(db, d, "woven", i) for i in ids] == ["hijau"] * 3 and await gerbang(db, d, "knitting", ids[0]) == "WRONG_WAREHOUSE"
    p = await buka(klien, d, "woven", so)
    assert p["roll"] == {"total": 3, "diambil": 0, "dibawa": 3, "tiba": 0} and p["status"] == "dibawa" and {x["keadaan"] for x in p["rolls"]} == {"dibawa"}
    assert (await bawa(klien, d, "woven", so, ids))["id"] == w["id"], "ditekan dua kali: dokumen yang sama"
    # Transit melihat keduanya; woven sudah dibawa, knitting belum
    masuk = (await klien.get("/api/bawaan", headers=d["h"]["transit"], params={"arah": "masuk"})).json()["items"]
    assert w["id"] in {x["id"] for x in masuk} and next(x for x in masuk if x["id"] == w["id"])["aksi"] == {"tiba": True, "batal": False, "kembali": False}
    assert not (await klien.get("/api/bawaan", headers=d["h"]["knitting"])).json()["items"], "staf knitting tidak melihat bawaan woven"
    assert (await tiba(klien, d, w, jumlah=2, status=409))["code"] == "JUMLAH_BEDA"
    t = await tiba(klien, d, w)
    assert t["status"] == "selesai" and t["roll"]["tiba"] == 3 and (await tiba(klien, d, w, jumlah=3))["status"] == "selesai"
    assert await _stok(db, a, b) == semula
    k, = await siap(klien, d, so)
    assert k["tempat"]["gudang"] == "Gedung Transit" and k["siap"]["roll"] == 3 and k["boleh"] and not k["lengkap"] and k["ditunggu"] == "2 roll dari Gudang Knitting"
    assert {x["gudang"]: (x["tiba"], x["total"]) for x in k["asal"]} == {"Gudang Woven": (3, 3), "Gudang Knitting": (0, 2)}
    await ke_transit(klien, d, "knitting", so)
    k, = await siap(klien, d, so)
    assert k["lengkap"] and k["ditunggu"] == "" and k["siap"]["roll"] == 5 and {r["asal"] for r in k["rolls"]} == {"Gudang Woven", "Gudang Knitting"}
    # tugas gudang asal selesai, tugasnya satu per barang di Transit, jumlahnya utuh
    t = await db.wms_tasks.find({"order_id": so["id"]}, {"_id": 0}).to_list(None)
    assert sorted((x["warehouse_id"], x["status"], x["quantity"], x["picked_qty"]) for x in t if x["status"] != "cancelled") == sorted([(d["w"]["transit"], "packing", 153, 153), (d["w"]["transit"], "packing", 61, 61)])
    assert {x["warehouse_id"]: x["quantity"] for x in (await so_kini(db, so["id"]))["allocations"]}.keys() == {d["w"]["transit"]}
    assert (await so_kini(db, so["id"]))["status"] == "picked" and await _stok(db, a, b) == semula
    bal = {x["warehouse_id"]: x["on_hand_qty"] async for x in db.inventory_balances.find({"product_id": a, "owner_entity_id": "ent_ksc"})}
    assert bal.get(d["w"]["transit"]) == 153 and not bal.get(d["w"]["woven"])


async def test_dibawa_bertahap_satu_tugas_di_transit(klien, db, d):
    so, a, _b = await _dua_gudang(klien, db, d, "Bertahap")
    satu = await ambil(klien, d, "woven", so, banyak=1)
    w1 = await bawa(klien, d, "woven", so, satu)
    p = await buka(klien, d, "woven", so)
    assert p["roll"] == {"total": 3, "diambil": 0, "dibawa": 1, "tiba": 0} and p["status"] == "belum_diambil"
    await tiba(klien, d, w1)
    lain = await ambil(klien, d, "woven", so)
    assert len(lain) == 2 and [await gerbang(db, d, "woven", i) for i in lain] != ["hijau"] * 2
    w2 = await bawa(klien, d, "woven", so, lain)
    assert w2["id"] != w1["id"] and [await gerbang(db, d, "woven", i) for i in lain] == ["hijau"] * 2
    await tiba(klien, d, w2, roll_ids=lain[:1])
    assert (await siap(klien, d, so))[0]["ditunggu"].startswith("2 roll dari Gudang Knitting dan 1 roll dari Gudang Woven")
    # yang satu lagi tidak ada saat dihitung: kendala, lalu ternyata masih di gudang asal
    x = await tiba(klien, d, w2, roll_ids=[lain[0]], sisanya_tidak_ada=True)
    assert x["roll"]["kendala"] == 1 and x["status"] == "dibawa"
    r = await klien.post(f"/api/bawaan/{w2['id']}/kembali", headers=d["h"]["woven"], json={"roll_ids": [lain[1]]})
    assert r.status_code == 200 and r.json()["roll"] == {"total": 2, "tiba": 1, "di_jalan": 0, "kendala": 0}, r.text
    p = await buka(klien, d, "woven", so)
    assert p["roll"] == {"total": 3, "diambil": 1, "dibawa": 0, "tiba": 2} and p["aksi"]["bawa"]["roll_ids"] == [lain[1]]
    transit = [t async for t in db.wms_tasks.find({"order_id": so["id"], "warehouse_id": d["w"]["transit"], "status": {"$ne": "cancelled"}})]
    assert len(transit) == 1 and len({e["roll_id"] for e in transit[0]["scan_log"]}) == 2


async def test_batal_bawa_dan_batal_pesanan_selagi_dibawa(klien, db, d):
    so, a, b = await _dua_gudang(klien, db, d, "Batal")
    ids = await ambil(klien, d, "woven", so)
    w = await bawa(klien, d, "woven", so, ids)
    r = await klien.post(f"/api/bawaan/{w['id']}/batal", headers=d["h"]["knitting"], json={"alasan": "Salah gudang"})
    assert r.status_code == 403
    r = await klien.post(f"/api/bawaan/{w['id']}/batal", headers=d["h"]["woven"], json={"alasan": "Truk internal mogok"})
    assert r.status_code == 200 and r.json()["status"] == "kembali" and await gerbang(db, d, "woven", ids[0]) != "hijau", r.text
    assert (await tiba(klien, d, w, jumlah=3, status=409))["code"] == "TIDAK_DIBAWA"
    r = await klien.post(f"/api/bawaan/{w['id']}/kembali", headers=d["h"]["woven"], json={"jumlah": 3})
    assert r.status_code == 200 and r.json()["status"] == "batal", r.text
    p = await buka(klien, d, "woven", so)
    assert p["roll"]["diambil"] == 3 and p["aksi"]["bawa"]["roll"] == 3, "tetap terambil di picking listnya"
    # dibawa lagi, lalu pesanannya dibatalkan di tengah jalan
    w = await bawa(klien, d, "woven", so, ids)
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=d["adm"], json={"reason": "Toko tutup mendadak"}, params={"reason": "Toko tutup mendadak"})
    assert r.status_code == 200, r.text
    w = (await klien.get(f"/api/bawaan/{w['id']}", headers=d["h"]["woven"])).json()
    assert w["status"] == "kembali" and w["aksi"]["kembali"] and await gerbang(db, d, "woven", ids[0]) != "hijau"
    r = await klien.post(f"/api/bawaan/{w['id']}/kembali", headers=d["h"]["woven"], json={"jumlah": 3})
    assert r.status_code == 200, r.text
    rows = await rolls(db, a) + await rolls(db, b)
    assert {(x["status"], bool(x.get("reserved_ref"))) for x in rows} == {("available", False)} and all(x["return_to_rack"]["order_id"] == so["id"] for x in await rolls(db, a))


async def test_batal_pindai_di_transit_ditolak_dengan_jalannya(klien, db, d):
    """Roll yang sudah tiba tidak punya picking list di Transit: membatalkan pindaiannya membuatnya hilang dari semua daftar, jadi ditolak."""
    so, a, _b = await _dua_gudang(klien, db, d, "Batal Pindai")
    ids = await ke_transit(klien, d, "woven", so)
    k, = await siap(klien, d, so)
    t = await db.wms_tasks.find_one({"order_id": so["id"], "warehouse_id": d["w"]["transit"], "product_id": a})
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick/batal", headers=d["h"]["transit"], json={"roll_id": ids[0], "alasan": "Salah pindai tadi"})
    assert r.status_code == 409 and "Ganti roll" in r.text and "Siap dimuat" in r.text, r.text
    assert (await siap(klien, d, so))[0]["rolls"] == k["rolls"] and (await db.wms_tasks.find_one({"id": t["id"]}))["picked_qty"] == t["picked_qty"]


async def test_soreang_langsung_tidak_lewat_transit(klien, db, d):
    a = await barang(db, d, "Soreang Woven", "soreang", rol=(40, 41))
    b = await barang(db, d, "Soreang Knit", "soreang", rol=(20,))
    so = await pesan(klien, db, d, [(a, 81), (b, 20)])
    p = await buka(klien, d, "soreang", so)
    assert p["roll"]["total"] == 3 and len(p["barang"]) == 2 and p["aksi"]["bawa"] is None and p["jalur"]["cara"] == "langsung" and p["jalur"]["lewat_gerbang"]
    ids = await ambil(klien, d, "soreang", so)
    assert (await bawa(klien, d, "soreang", so, ids, status=409))["code"] == "BUKAN_TRANSIT"
    k, = await siap(klien, d, so)
    assert k["tempat"]["gudang"] == "Gudang Soreang" and k["tempat"]["lewat_gerbang"] and k["lengkap"] and k["siap"]["roll"] == 3
    r = (await klien.get("/api/picking-list", headers=d["h"]["soreang"])).json()["gudang"]
    assert next(x for x in r[0]["picking_list"] if x["order_id"] == so["id"])["status_label"] == "Siap dimuat"


async def test_pengaturan_jalur_kirim_dan_pintu_pindah_gudang(klien, db, d):
    from services import jalur_kirim
    wid = d["w"]["soreang"]
    r = await klien.patch(f"/api/warehouses/{wid}", headers=d["adm"], json={"data": {"jalur_kirim": "transit"}})
    assert (await jalur_kirim.satu(wid))["cara"] == "langsung" if r.status_code == 200 else r.status_code == 400
    r = await klien.patch(f"/api/warehouses/{wid}", headers=d["adm"], json={"data": {"jalur_kirim": "transit", "gudang_transit_id": d["w"]["transit"]}})
    assert r.status_code == 200 and (await jalur_kirim.satu(wid))["transit_id"] == d["w"]["transit"], r.text
    r = await klien.patch(f"/api/warehouses/{wid}", headers=d["adm"], json={"data": {"jalur_kirim": "", "gudang_transit_id": ""}})
    assert r.status_code == 200 and (await jalur_kirim.satu(wid))["cara"] == "langsung"
    r = await klien.patch(f"/api/warehouses/{wid}", headers=d["adm"], json={"data": {"gudang_transit_id": d["w"]["woven"]}})
    assert r.status_code == 400
    # dokumen bawa tidak tampil di Pindah Gudang dan tidak bisa diurus dari sana
    so, _a, _b = await _dua_gudang(klien, db, d, "Bukan Pindah")
    w = await bawa(klien, d, "woven", so, await ambil(klien, d, "woven", so))
    r = await klien.get("/api/transfers", headers=d["adm"], params={"sales_order_id": so["id"]})
    assert r.status_code == 200 and r.json() == []
    r = await klien.delete(f"/api/transfers/{w['id']}", headers=d["adm"], params={"reason": "coba dari pintu lama"})
    assert r.status_code == 409 and "Picking list" in r.text
    # Pindah Gudang bukan jalan kedua ke Transit; ke gudang lain tetap bisa
    so, a, _b = await _dua_gudang(klien, db, d, "Jalan Kedua")
    isi = {"source_warehouse_id": d["w"]["woven"], "sales_order_id": so["id"], "items": [{"product_id": a, "qty": 0, "roll_ids": [x["id"] for x in await rolls(db, a)]}]}
    r = await klien.post("/api/transfers", headers=d["adm"], json={**isi, "dest_warehouse_id": d["w"]["transit"]})
    assert r.status_code == 409 and "picking list" in r.text and "Bawa ke Transit" in r.text and not await db.warehouse_transfers.count_documents({"sales_order_id": so["id"]}), r.text
    r = await klien.post("/api/transfers", headers=d["adm"], json={**isi, "dest_warehouse_id": d["w"]["soreang"]})
    assert r.status_code == 200, r.text


async def test_laporan_akun_gudang_tanpa_tugas_tanpa_data_pribadi(db, d, akun):
    import importlib.util
    from pathlib import Path
    spek = importlib.util.spec_from_file_location("lapor", Path(__file__).resolve().parents[2] / "scripts" / "lapor_akun_gudang_tanpa_tugas.py")
    m = importlib.util.module_from_spec(spek)
    spek.loader.exec_module(m)
    u = await akun("warehouse")
    h = await m.kumpulkan()
    assert u["name"] in {x["nama"] for x in h["tanpa"]} and d["staf"]["woven"]["name"] not in {x["nama"] for x in h["tanpa"]} and h["punya"] >= 5
    assert u["name"] in m.kalimat(h) and "@" not in m.kalimat(h) and u["id"] not in m.kalimat(h)


async def test_roll_yang_dibawa_tidak_dianggap_tertahan(klien, db, d):
    """PINDAH-1: daftar "roll tertahan tanpa pindahan" tidak menyebut roll pesanan yang dibawa, sudah tiba, sudah kembali, atau yang dokumennya
    belum sempat jadi karena servernya mati."""
    from services import niat, pindah_gudang
    so, a, _b = await _dua_gudang(klien, db, d, "Tertahan", woven=(50, 51, 52))
    punya = {r["id"] for r in await rolls(db, a)}

    async def tertahan():
        return sorted({x["id"] for x in await pindah_gudang.cari_tertahan()} & punya)
    ids = await ambil(klien, d, "woven", so)
    y = await bawa(klien, d, "woven", so, ids[:1])
    assert await tertahan() == [], "sedang dibawa"
    await tiba(klien, d, y)
    assert await tertahan() == [], "sudah tiba, dokumennya selesai"
    y = await bawa(klien, d, "woven", so, ids[1:])
    r = await klien.post(f"/api/bawaan/{y['id']}/batal", headers=d["h"]["woven"], json={"alasan": "Salah ambil barang"})
    assert r.status_code == 200 and await tertahan() == [], "sedang kembali"
    r = await klien.post(f"/api/bawaan/{y['id']}/kembali", headers=d["h"]["woven"], json={"jumlah": 2})
    assert r.status_code == 200 and await tertahan() == [], "sudah kembali"
    # server mati sesudah rollnya ditandai, sebelum dokumennya ada; tandanya sudah lama
    n = await niat.mulai("bawa_transit", "trn_belum_jadi", entity_id="ent_ksc", number="TRF-X", isi={"order_id": so["id"]}, actor={"name": "uji"})
    await db.inventory_rolls.update_one({"id": ids[1]}, {"$set": {"transfer_ref": {"type": "wh_transfer", "id": "trn_belum_jadi", "so_id": so["id"]}, "updated_at": "2026-01-01T00:00:00+00:00"}})
    assert await tertahan() == [], "masih akan diteruskan penyapu"
    await db.niat_transaksi.delete_one({"id": n["id"]})
    assert await tertahan() == [ids[1]], "yang benar-benar yatim tetap terdaftar"
    await db.inventory_rolls.update_one({"id": ids[1]}, {"$set": {"transfer_ref": None}})


async def test_fungsi_gudang_tanpa_staging_dan_inspeksi_sekaligus_retur(klien, db, d, kepala_admin):
    """Pemilik 29 Des 2026: "Staging" dihapus dari fungsi gudang (data lama dibaca sebagai Transit), dan satu gedung boleh Inspeksi sekaligus Retur."""
    from services import jalur_kirim
    lokasi = (await db.warehouses.find_one({"id": d["w"]["woven"]}))["site_id"]
    await db.warehouses.update_one({"id": d["w"]["transit"]}, {"$set": {"roles": ["staging"]}})      # data lama
    try:
        assert (await jalur_kirim.satu(d["w"]["woven"]))["transit_id"] == d["w"]["transit"]
        w = {w["id"]: w for w in (await klien.get("/api/warehouses?scope=all", headers=kepala_admin)).json()}
        assert w[d["w"]["transit"]]["roles"] == ["transit"]
    finally:
        await db.warehouses.update_one({"id": d["w"]["transit"]}, {"$set": {"roles": ["transit"]}})
    r = await klien.patch(f"/api/warehouses/{d['w']['soreang']}", headers=kepala_admin, json={"data": {"roles": ["inspection", "return", "storage", "staging"]}})
    assert r.status_code == 200, r.text
    assert (await db.warehouses.find_one({"id": d["w"]["soreang"]}))["roles"] == ["inspection", "return", "storage", "transit"]
    r = await klien.patch(f"/api/warehouses/{d['w']['soreang']}", headers=kepala_admin, json={"data": {"roles": ["storage"]}})
    assert r.status_code == 200 and lokasi, r.text
