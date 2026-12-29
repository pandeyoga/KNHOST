"""ALUR-KIRIM × PP-27 — pesanan diubah selagi barangnya dibawa ke Transit, sudah tiba, atau sudah di pengiriman yang disiapkan; dan kendala ambil yang
diputus selagi sebagian rollnya di jalan. Yang sudah disiapkan tidak bisa dikurangi, selebihnya bisa, dan tidak ada roll yang dipegang lebih."""
from __future__ import annotations

import importlib

import pytest

from tests_mem import pembantu_alur as pa
from tests_mem.pembantu_alur import ambil, barang, bawa, buka, gerbang, ke_transit, siap, tiba
from tests_mem.pembantu_kirim import KSC, pesan, so_kini, tugas

g6b = importlib.import_module("tests_mem.test_GB_G6-B_permintaan")
pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    d = await pa.buat_dunia(db, akun, sesi, kepala_admin)
    d["h_man"] = await sesi(await akun("manager", entitas=(KSC,)))
    return d


async def _pesanan(klien, db, d, nama, cadang=0):
    a, b = await barang(db, d, f"{nama} Woven", "woven", rol=(50, 51, *([50] if cadang else []))), await barang(db, d, f"{nama} Knit", "knitting", rol=(30, 31))
    return await pesan(klien, db, d, [(a, 101), (b, 61)]), a, b


async def _ubah(klien, d, so, *baris, status=200):
    r = await g6b.ajukan(klien, d["h_sales"], so["id"], {"lines": list(baris)})
    if status != 200:
        assert r.status_code == status, r.text
        return r.json()["detail"]
    assert r.status_code == 200, r.text
    x = await g6b.putus(klien, d["h_man"], r.json()["id"])
    assert x.status_code == 200, x.text
    return r.json()


async def _dipegang(db, so, pid):
    return round(sum([float(r["length_remaining"]) async for r in db.inventory_rolls.find({"reserved_ref.id": so["id"], "product_id": pid}, {"_id": 0, "length_remaining": 1})]), 2)


async def test_diubah_selagi_dibawa_dan_sesudah_tiba(klien, db, d):
    so, a, b = await _pesanan(klien, db, d, "Ubah Jalan", cadang=1)
    ids = await ambil(klien, d, "woven", so)
    y = await bawa(klien, d, "woven", so, ids)
    x = await _ubah(klien, d, so, {"product_id": a, "quantity": 50}, status=409)      # yang dibawa sudah disiapkan
    assert "sudah disiapkan gudang" in str(x)
    await _ubah(klien, d, so, {"product_id": a, "quantity": 151})      # ditambah selagi rollnya di jalan: tugas baru di gudang asalnya
    assert await _dipegang(db, so, a) == 151
    await tiba(klien, d, y)
    k, = await siap(klien, d, so)
    assert k["siap"]["roll"] == 2 and "1 roll dari Gudang Woven" in k["ditunggu"], k["ditunggu"]
    await _ubah(klien, d, so, {"product_id": b, "remove": True})      # sudah tiba; barang knitting yang belum disentuh dihapus
    k, = await siap(klien, d, so)
    assert "Knitting" not in k["ditunggu"] and await _dipegang(db, so, b) == 0
    await buka(klien, d, "knitting", so, status=404)
    await ke_transit(klien, d, "woven", so)
    k, = await siap(klien, d, so)
    assert k["lengkap"] and k["siap"]["roll"] == 3, k["ditunggu"]
    p = await pa.buat_pengiriman(klien, d, [pa.muat(k)], db=db)
    await pa.tekan(klien, d, p["id"], tahap="berangkat")
    assert (await so_kini(db, so["id"]))["status"] == "shipped" and sum(s["qty"] for s in await db.shipments.find({"order_id": so["id"]}).to_list(None)) == 151


async def test_diubah_sesudah_di_pengiriman_yang_disiapkan(klien, db, d):
    so, a, b = await _pesanan(klien, db, d, "Ubah Siap", cadang=1)
    ids = await ke_transit(klien, d, "woven", so)
    k, = await siap(klien, d, so)
    p = await pa.buat_pengiriman(klien, d, [pa.muat(k)], db=db)
    nomor = p["muatan"][0]["surat"]["nomor"]
    assert "sudah disiapkan gudang" in str(await _ubah(klien, d, so, {"product_id": a, "quantity": 51}, status=409))
    await _ubah(klien, d, so, {"product_id": a, "quantity": 151}, {"product_id": b, "quantity": 31})
    p = (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"])).json()
    m, = p["muatan"]
    assert m["surat"]["nomor"] == nomor and {r["roll_id"] for r in m["rolls"]} == set(ids) and p["tombol"]["boleh"], "suratnya tetap menyebut roll yang memang dimuat"
    assert (await _dipegang(db, so, a), await _dipegang(db, so, b)) == (151, 31)
    # tambahannya disiapkan gudangnya lalu ikut pengiriman yang sama: nomornya tetap, cetakannya yang kedua
    baru = [*await ke_transit(klien, d, "woven", so), *await ke_transit(klien, d, "knitting", so)]
    p2 = await pa.buat_pengiriman(klien, d, [{"id": m["id"], "order_id": so["id"], "rencana_id": m["rencana_id"], "versi": (await siap(klien, d, so))[0]["versi"], "roll_ids": [*ids, *baru]}],
                                  pid=p["id"], db=db, versi=p["versi"])
    assert p2["muatan"][0]["surat"] | {"cetak": ""} == {**p2["muatan"][0]["surat"], "nomor": nomor, "cetakan": 2, "cetak": ""}
    await pa.tekan(klien, d, p["id"], tahap="berangkat")
    assert (await so_kini(db, so["id"]))["status"] == "shipped" and not [t for t in await tugas(db, so["id"]) if t["status"] not in ("dispatched", "cancelled")]


async def test_menunggu_persetujuan_perubahan_tampil_di_picking_list(klien, db, d):
    so, a, _b = await _pesanan(klien, db, d, "Ubah Tahan")
    r = await g6b.ajukan(klien, d["h_sales"], so["id"], {"lines": [{"product_id": a, "quantity": 50}]})
    assert r.status_code == 200, r.text
    p = await buka(klien, d, "woven", so)
    assert p["tahan"]["kode"] == "perubahan" and p["tahan"]["barang"] == ["Ubah Tahan Woven"] and "Jangan diambil dulu" in p["tahan"]["kalimat"], p["tahan"]
    x = await klien.post(f"/api/outbound/tasks/{p['rolls'][0]['task_id']}/scan-pick", headers=d["h"]["woven"], params={"roll_id": p["rolls"][0]["roll_no"]})
    assert x.status_code == 409 and x.json()["detail"]["code"] == "menunggu_perubahan", x.text
    assert (await buka(klien, d, "knitting", so))["tahan"] is None, "barang lain boleh dilanjutkan"
    assert (await g6b.putus(klien, d["h_man"], r.json()["id"])).status_code == 200
    p = await buka(klien, d, "woven", so)
    assert p["tahan"] is None and p["roll"]["total"] == 1
    await ambil(klien, d, "knitting", so, banyak=1)
    r = (await klien.get("/api/picking-list", headers=d["h"]["knitting"])).json()["gudang"][0]["picking_list"]
    x = next(x for x in r if x["order_id"] == so["id"])
    assert x["status"] == "sebagian" and x["terakhir"]["oleh"] == d["staf"]["knitting"]["name"] and x["terakhir"]["pada"], x["terakhir"]


async def test_kendala_dikurangi_selagi_rollnya_di_jalan(klien, db, d):
    """Satu roll pesanan ini sedang dipindahkan antar gudang. "Jumlah dikurangi" sampai di bawahnya ditolak: rollnya tidak bisa dilepas di jalan,
    jadi pesanannya akan tetap memegang lebih dari yang dipesan. Sesudah diterima, putusannya berlaku."""
    a = await barang(db, d, "Kendala Jalan", "soreang")
    so = await pesan(klien, db, d, [(a, 100)])
    t, = await tugas(db, so["id"])
    satu = await db.inventory_rolls.find_one({"product_id": a})
    await db.inventory_rolls.update_one({"id": satu["id"]}, {"$set": {"status": "in_transit_transfer", "transfer_ref": {"type": "wh_transfer", "id": "trf_uji_k", "so_id": so["id"]}}})
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/escalate", headers=d["adm"], params={"reason": "Dua roll tidak ketemu di rak"})
    assert r.status_code == 200, r.text
    putus = lambda n: klien.post(f"/api/outbound/tasks/{t['id']}/resolve-escalation", headers=d["adm"], params={"resolution_notes": "rollnya memang kurang", "adjusted_qty": n})  # noqa: E731
    r = await putus(20)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "roll_di_jalan" and "di jalan antar gudang" in r.text, r.text
    assert (await so_kini(db, so["id"]))["items"][0]["quantity"] == 100 and (await db.wms_tasks.find_one({"id": t["id"]}))["status"] == "escalated", "tidak ada yang berubah"
    await db.inventory_rolls.update_one({"id": satu["id"]}, {"$set": {"status": "committed", "transfer_ref": None}})      # sudah diterima
    r = await putus(50)
    assert r.status_code == 200 and await _dipegang(db, so, a) == 50 == (await so_kini(db, so["id"]))["items"][0]["quantity"], r.text


async def test_ambil_alih_menyebut_yang_mengerjakan(klien, db, d, akun, sesi):
    so, _a, _b = await _pesanan(klien, db, d, "Ambil Alih")
    p = await buka(klien, d, "woven", so)
    assert p["dikerjakan_oleh"] == ""
    admin = await akun("warehouse_admin", entitas=(KSC,))
    r = await klien.post(f"/api/wms/tasks/{p['rolls'][0]['task_id']}/takeover", headers=await sesi(admin), json={"reason": "Stafnya sakit hari ini"})
    assert r.status_code == 200, r.text
    assert (await buka(klien, d, "woven", so))["dikerjakan_oleh"] == admin["name"]
    r = await klien.get("/api/picking-list", headers=d["h"]["woven"])
    assert [x["dikerjakan_oleh"] for g in r.json()["gudang"] for x in g["picking_list"] if x["order_id"] == so["id"]] == [admin["name"]]


async def test_diajukan_batal_tampil_di_picking_list(klien, db, d):
    so, _a, _b = await _pesanan(klien, db, d, "Ajukan Batal")
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"cancel_request": {"status": "pending", "reason": "toko ragu"}}})
    p = await buka(klien, d, "woven", so)
    assert p["tahan"]["kode"] == "batal" and "diajukan batal atau tutup sisa" in p["tahan"]["kalimat"], p["tahan"]
    x = await klien.post(f"/api/outbound/tasks/{p['rolls'][0]['task_id']}/scan-pick", headers=d["h"]["woven"], params={"roll_id": p["rolls"][0]["roll_no"]})
    assert x.status_code == 409, "pindaiannya memang ditolak"
    await db.sales_orders.update_one({"id": so["id"]}, {"$unset": {"cancel_request": ""}})
    assert (await buka(klien, d, "woven", so))["tahan"] is None


@pytest.mark.parametrize("tahap", ["di_transit", "di_pengiriman", "dibawa"])
async def test_roll_rusak_diganti_sesudah_dibawa(klien, db, d, tahap):
    """Roll yang ketahuan rusak di Transit diganti roll lain dari gudang asalnya: rollnya keluar dari pesanan dan dari truknya, gantinya menjadi
    pekerjaan baru di gudang asal, dan kelengkapannya menyebut yang ditunggu. Selagi dibawa belum bisa: tunggu sampai diterima."""
    so, a, _b = await _pesanan(klien, db, d, f"Rusak {tahap}", cadang=1)
    ids = await ambil(klien, d, "woven", so)
    ids.sort(key={r["id"]: r["length_remaining"] async for r in db.inventory_rolls.find({"id": {"$in": ids}})}.get)      # yang rusak roll 50, gantinya juga 50
    y = await bawa(klien, d, "woven", so, ids)
    p = None
    if tahap != "dibawa":
        await tiba(klien, d, y)
    if tahap == "di_pengiriman":
        k, = await siap(klien, d, so)
        p = await pa.buat_pengiriman(klien, d, [pa.muat(k)], db=db)
    r = await klien.post(f"/api/outbound/so/{so['id']}/roll/{ids[0]}/ganti", headers=d["h"]["transit"], json={"rusak": "Kainnya sobek panjang sekali"})
    if tahap == "dibawa":
        assert r.status_code in (400, 403, 404, 409), r.text
        assert (await db.inventory_rolls.find_one({"id": ids[0]}))["status"] == "in_transit_transfer" and await _dipegang(db, so, a) == 101
        return
    assert r.status_code == 200, r.text
    lama = await db.inventory_rolls.find_one({"id": ids[0]})
    assert (lama.get("reserved_ref") or {}).get("id") != so["id"], lama["status"]
    baru = [x async for x in db.inventory_rolls.find({"reserved_ref.id": so["id"], "product_id": a, "id": {"$nin": ids}})]
    assert [x["warehouse_id"] for x in baru] == [d["w"]["woven"]] and await _dipegang(db, so, a) >= 101 - 0.01
    if p:
        p = (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"])).json()
        assert ids[0] not in {x["roll_id"] for x in p["muatan"][0]["rolls"] if x["dimuat"]}, "tidak ikut truk"
        assert p["muatan"][0]["surat"]["cetakan"] == 2 and p["tombol"]["boleh"], "suratnya mungkin sudah dicetak"
    tr = [t for t in await tugas(db, so["id"]) if t["warehouse_id"] == d["w"]["transit"] and t["product_id"] == a]
    assert [(round(t["quantity"], 2), round(t["picked_qty"], 2)) for t in tr] == [(51, 51)], tr
    lagi = await ke_transit(klien, d, "woven", so)
    assert lagi == [baru[0]["id"]]
    k = (await siap(klien, d, so))
    assert not k or "Gudang Woven" not in k[0]["ditunggu"]


# ── pesanannya tidak lagi memegang barang yang sedang dibawa ────────────────────────────────────────────────────────
async def _draf_simpan(db, ids) -> set:
    return {x["roll_id"] async for p in db.putaway_orders.find({"status": {"$nin": ["cancelled"]}, "items.roll_id": {"$in": ids}}, {"_id": 0, "items": 1}) for x in p["items"] if x["roll_id"] in ids}


@pytest.mark.parametrize("cara", ["batal", "tutup_sisa", "tutup_sisa_belum_tiba"])
async def test_batal_atau_tutup_sisa_selagi_sebagian_dibawa(klien, db, d, cara):
    """Yang masih di jalan pulang ke gudang asalnya (gerbang menolak, gudang asal dikabari); yang sudah berdiri di Transit langsung mendapat draf Perintah simpan."""
    a = await barang(db, d, f"Lepas {cara}", "woven", rol=(50, 51, 52, 53))
    so = await pesan(klien, db, d, [(a, 206)])
    if cara != "batal":      # tutup sisa hanya untuk pesanan yang sebagian sudah dikirim
        satu = (await ambil(klien, d, "woven", so))[0]
        await tiba(klien, d, await bawa(klien, d, "woven", so, [satu]))
        k, = await siap(klien, d, so)
        await pa.tekan(klien, d, (await pa.buat_pengiriman(klien, d, [pa.muat(k)], db=db))["id"])
    p = await buka(klien, d, "woven", so)
    ids = [x["roll_id"] for x in p["rolls"] if x["keadaan"] == "diambil"] or await ambil(klien, d, "woven", so)
    y = await bawa(klien, d, "woven", so, ids)
    di_transit = ids[:1] if cara != "tutup_sisa_belum_tiba" else []
    if di_transit:
        y = await tiba(klien, d, y, roll_ids=di_transit)
    jalan = [i for i in ids if i not in di_transit]
    assert await gerbang(db, d, "woven", jalan[0]) == "hijau"
    url, isi = (f"/api/sales-orders/{so['id']}/cancel", {"reason": "Toko tutup mendadak"}) if cara == "batal" else (f"/api/sales-orders/{so['id']}/close-remaining", {"reason": "Toko cukup segini saja"})
    r = await klien.post(url, headers=d["adm"], json=isi, params=isi)
    assert r.status_code == 200, r.text
    y = (await klien.get(f"/api/bawaan/{y['id']}", headers=d["h"]["woven"])).json()
    assert y["status"] == "kembali" and y["aksi"]["kembali"] and await gerbang(db, d, "woven", jalan[0]) != "hijau", y
    assert await db.notifications.count_documents({"recipient_user": d["staf"]["woven"]["id"], "type": "bawaan_kembali", "title": {"$regex": so["number"]}}) == 1
    assert await _draf_simpan(db, ids) == set(di_transit), "yang sudah di Transit"
    r = await klien.post(f"/api/bawaan/{y['id']}/kembali", headers=d["h"]["woven"], json={"jumlah": len(jalan)})
    assert r.status_code == 200 and r.json()["roll"]["di_jalan"] == 0, r.text
    for x in [z async for z in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0})]:
        assert (x["status"], bool(x.get("reserved_ref")), x["warehouse_id"]) == ("available", False, d["w"]["woven" if x["id"] in jalan else "transit"]) and x["return_to_rack"]["order_id"] == so["id"], x


async def test_satu_barang_dilepas_selagi_dibawa_bersama_barang_lain(klien, db, d):
    """Satu dokumen bawa berisi dua barang, satu barangnya dibatalkan: bawaannya jalan terus, dan yang tidak dipesan lagi masuk draf Perintah simpan begitu tiba."""
    from services import roll_service
    a, b = await barang(db, d, "Tetap Ikut", "woven", rol=(50, 51)), await barang(db, d, "Tidak Jadi", "woven", rol=(30, 31))
    so = await pesan(klien, db, d, [(a, 101), (b, 61)])
    ids = await ambil(klien, d, "woven", so)
    y = await bawa(klien, d, "woven", so, ids)
    lepas = [r["id"] async for r in db.inventory_rolls.find({"id": {"$in": ids}, "product_id": b}, {"_id": 0, "id": 1})]
    await roll_service.release_order_rolls(so["id"], return_to_rack_ids=lepas, why="Barangnya tidak jadi", product_id=b)
    kini = (await klien.get(f"/api/bawaan/{y['id']}", headers=d["h"]["woven"])).json()
    assert kini["status"] == "dibawa" and await gerbang(db, d, "woven", ids[0]) == "hijau" and not await _draf_simpan(db, ids)
    await tiba(klien, d, y)
    assert await _draf_simpan(db, ids) == set(lepas) and await _dipegang(db, so, b) == 0 and await _dipegang(db, so, a) == 101
    k, = await siap(klien, d, so)
    assert {x["roll_id"] for x in k["rolls"]} == set(ids) - set(lepas)
