"""G4-A — hari kerja sopir: perjalanannya urut, muatan per surat jalan, serah terima, gagal kirim, dan jemput barang retur."""
import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KANDA, KSC, ambil_semua, armada, barang, pesan, sj

pytestmark = pytest.mark.anyio
PJ = "/api/logistics/perjalanan"


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("sopir"))
    yield
    mp.undo()


@pytest.fixture
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _retur(db, d, so, *, status="approved", cara="dijemput", ent=KSC):
    rid = pk.uid("ret")
    await db.sales_returns.insert_one({"id": rid, "number": f"RET-{rid[-5:]}", "entity_id": ent, "order_id": so["id"], "order_number": so["number"],
                                       "customer_name": so["customer_name"], "status": status, "items": [
                                           {"product_name": "Katun Retur", "quantity_returned": 25, "unit": "yard", "roll_ids": ["r1"]}],
                                       "return_plan": {"cara": cara, "date": pk.hari(1), "address": {
                                           "address": "Jl. Braga 1", "city": "Bandung", "recipient_name": "Bu Rina", "phone": "0812"}}})
    return rid


async def _hasil(klien, h, pid, rid, hasil, *, foto=True, catatan=""):
    return await klien.post(f"{PJ}/{pid}/jemput/{rid}", headers=h, data={"hasil": hasil, "catatan": catatan},
                            files={"file": ("retur.png", pk.PNG, "image/png")} if foto else None)


async def test_antar_dan_jemput_retur_dalam_satu_perjalanan(klien, db, d):
    a = await barang(db, d, "Katun Antar")
    so = await pesan(klien, db, d, [(a, 50)])
    lama = await pesan(klien, db, d, [(await barang(db, d, "Katun Lama"), 50)])
    rid = await _retur(db, d, lama)
    siap = (await klien.get("/api/logistics/retur-jemput", headers=d["h_log"])).json()
    satu = next(x for x in siap if x["return_id"] == rid)
    assert (satu["kota"], satu["penerima"], satu["barang"][0]["qty"]) == ("Bandung", "Bu Rina", 25)
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    muat = [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}]
    p = await pk.perjalanan(klien, d, {**armada(d), "jemput": [rid]}, muat)
    assert [j["status"] for j in p["jemput"]] == ["rencana"]
    assert rid not in {x["return_id"] for x in (await klien.get("/api/logistics/retur-jemput", headers=d["h_log"])).json()}
    # dijadwalkan dua truk: ditolak
    dobel = await pk.perjalanan(klien, d, {**armada(d, 1, driver_user_id=""), "jemput": [rid]}, [], status=409)
    assert dobel["detail"]["code"] == "SUDAH_DIJADWALKAN"
    # menyimpan ulang tanpa menyebut jemput tidak menghapusnya
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p = await pk.perjalanan(klien, d, {**armada(d), "versi": p["versi"]}, [{**muat[0], "versi": r["versi"]}], pid=p["id"])
    assert len(p["jemput"]) == 1
    await ambil_semua(klien, db, d, so["id"])
    assert (await pk.terbit_truk(klien, d, p['id'], h=d["h_log"], status=None)).status_code == 200
    h = d["h_sopir"]
    # sopir melihat perjalanannya sendiri, dengan muatan per surat jalan
    daftar = (await klien.get(PJ, headers=h)).json()["items"]
    assert [x["id"] for x in daftar] == [p["id"]]
    rinci = (await klien.get(f"{PJ}/{p['id']}", headers=h)).json()
    assert rinci["muatan"][0]["surat_jalan"][0]["barang"][0]["qty"] == 50 and rinci["siap_berangkat"]
    belum = await _hasil(klien, h, p["id"], rid, "dibawa")
    assert belum.status_code == 409 and belum.json()["detail"]["code"] == "BELUM_BERANGKAT"
    await klien.post(f"{PJ}/{p['id']}/foto", headers=h, files={"file": ("muat.png", pk.PNG, "image/png")})
    x = await klien.post(f"{PJ}/{p['id']}/berangkat", headers=h)
    assert x.status_code == 403 and "petugas gudang atau admin logistik" in x.text, x.text      # berisi barang: stoknya keluar, jadi bukan sopirnya
    assert (await db.perjalanan_kirim.find_one({"id": p["id"]}))["status"] == "disusun"
    x = await klien.post(f"{PJ}/{p['id']}/berangkat", headers=d["h_log"])
    assert x.status_code == 200, x.text
    kirim = x.json()["pengiriman"][0]
    await klien.post(f"/api/logistics/deliveries/{kirim['id']}/photos", headers=h, files={"file": ("pod.png", pk.PNG, "image/png")}, data={"kind": "pod"})
    x = await klien.post(f"/api/logistics/deliveries/{kirim['id']}/transition", headers=h, json={"to": "delivered", "receiver_name": "Bu Ani"})
    assert x.status_code == 200, x.text
    # masih ada jemputan: perjalanan belum selesai dan kendaraannya belum lepas
    assert (await db.perjalanan_kirim.find_one({"id": p["id"]}))["status"] == "berangkat"
    assert (await db.fleet_vehicles.find_one({"id": d["mobil"][0]}))["status"] == "on_trip"
    tanpa = await _hasil(klien, h, p["id"], rid, "dibawa", foto=False)
    assert tanpa.status_code == 400 and tanpa.json()["detail"]["code"] == "FOTO_KOSONG"
    ok = await _hasil(klien, h, p["id"], rid, "dibawa", catatan="1 roll, bungkus sobek")
    assert ok.status_code == 200 and ok.json()["status"] == "selesai" and ok.json()["jemput"][0]["status"] == "dibawa", ok.text
    assert (await _hasil(klien, h, p["id"], rid, "dibawa")).status_code == 409            # klik kedua
    assert (await db.fleet_vehicles.find_one({"id": d["mobil"][0]}))["status"] == "available"
    ret = await db.sales_returns.find_one({"id": rid})
    assert ret["jemput"]["status"] == "dibawa" and ret["status"] == "approved" and not ret.get("goods_arrived_at")   # terima barang tetap di gudang
    assert await db.notifications.find_one({"recipient_user": d["sales"]["id"], "title": {"$regex": ret["number"]}})


async def test_hanya_menjemput_dan_tidak_terambil_bisa_dijadwalkan_lagi(klien, db, d, akun, sesi):
    lama = await pesan(klien, db, d, [(await barang(db, d, "Katun Jemput"), 50)])
    rid = await _retur(db, d, lama)
    kosong = await pk.perjalanan(klien, d, armada(d), [], status=400)
    assert kosong["detail"]["code"] == "MUATAN_KOSONG"
    p = await pk.perjalanan(klien, d, {**armada(d), "jemput": [rid]}, [])
    assert p["siap_berangkat"] and p["entity_ids"] == [KSC]
    x = await klien.post(f"{PJ}/{p['id']}/berangkat", headers=d["h_sopir"])
    assert x.status_code == 200 and x.json()["status"] == "berangkat", x.text
    assert (await db.fleet_vehicles.find_one({"id": d["mobil"][0]}))["status"] == "on_trip"
    lain = await sesi(await akun("driver", entitas=(KSC,)))
    assert (await _hasil(klien, lain, p["id"], rid, "dibawa")).status_code == 403
    pendek = await _hasil(klien, d["h_sopir"], p["id"], rid, "gagal", foto=False)
    assert pendek.status_code == 400, pendek.text
    x = await _hasil(klien, d["h_sopir"], p["id"], rid, "gagal", foto=False, catatan="Toko tutup")
    assert x.status_code == 200 and x.json()["status"] == "selesai", x.text
    assert (await db.fleet_vehicles.find_one({"id": d["mobil"][0]}))["status"] == "available"
    assert rid in {y["return_id"] for y in (await klien.get("/api/logistics/retur-jemput", headers=d["h_log"])).json()}


async def test_yang_tidak_perlu_dijemput_tidak_ditawarkan(klien, db, d):
    lama = await pesan(klien, db, d, [(await barang(db, d, "Katun Lain"), 50)])
    a, b = await _retur(db, d, lama, cara="dikirim_toko"), await _retur(db, d, lama, status="pending_approval")
    ada = {x["return_id"] for x in (await klien.get("/api/logistics/retur-jemput", headers=d["h_log"])).json()}
    assert not ada & {a, b}
    assert (await pk.perjalanan(klien, d, {**armada(d), "jemput": [a]}, [], status=409))["detail"]["code"] == "JEMPUT_BERUBAH"
    assert (await klien.get("/api/logistics/retur-jemput", headers=d["h_sopir"])).status_code == 403


async def test_sopir_melihat_semua_kirimannya_untuk_pt_mana_pun(klien, db, d, akun, sesi):
    """Sopir yang akunnya di KSC mengantar kiriman KSC dan Kanda: keduanya tampil dan bisa diurus. Kiriman orang lain tidak."""
    kirim = {}
    for ent in (KSC, KANDA):
        a = await barang(db, d, f"Katun Antar {ent}", ent=ent)
        so = await pesan(klien, db, d, [(a, 50)], ent=ent)
        await ambil_semua(klien, db, d, so["id"])
        r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
        x = await pk.kirim_muatan(klien, d, so["id"], pj=(await pk.perjalanan(klien, d, armada(d, 1), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}]))["id"])
        assert x.status_code == 200, x.text
        k, = x.json()["perjalanan"]["pengiriman"]
        s, = await sj(db, so["id"])
        kirim[ent] = {**k, "sj": s["id"], "pj": x.json()["perjalanan"]["id"]}
    lain = await sesi(await akun("driver", entitas=(KSC,)))
    for h, tampil in ((d["h_sopir"], True), (lain, False)):
        for mine in (True, False):
            ids = {r["id"] for r in (await klien.get("/api/logistics/deliveries", headers=h, params={"mine": mine})).json()}
            assert (kirim[KANDA]["id"] in ids) is tampil, (mine, tampil)
    semua = (await klien.get("/api/logistics/deliveries", headers=d["h_sopir"], params={"mine": True, "status": "prepared"})).json()
    assert {kirim[KSC]["id"], kirim[KANDA]["id"]} == {r["id"] for r in semua} and all(r["work_entity_name"] for r in semua)
    ids = {r["id"] for r in (await klien.get("/api/logistics/deliveries", headers=d["h_sopir"], params={"entity_id": KSC})).json()}
    assert kirim[KSC]["id"] in ids and kirim[KANDA]["id"] not in ids
    url = f"/api/logistics/deliveries/{kirim[KANDA]['id']}"
    assert (await klien.get(url, headers=d["h_sopir"])).status_code == 200 and (await klien.get(url, headers=lain)).status_code == 404
    x = await klien.post(f"{url}/photos", headers=d["h_sopir"], files={"file": ("muat.png", pk.PNG, "image/png")}, data={"kind": "load"})
    assert x.status_code == 200 and (await klien.get(f"{url}/photos/{x.json()['id']}", headers=d["h_sopir"])).status_code == 200, x.text
    for h, jadi in ((lain, 404), (d["h_sopir"], 409)):      # memuat dan berangkat ditekan di pengirimannya, bukan dari kartu sopir
        x = await klien.post(f"{url}/transition", headers=h, json={"to": "loaded"})
        assert x.status_code == jadi, x.text
    x = await klien.post(f"{PJ}/{kirim[KANDA]['pj']}/berangkat", headers=d["h_log"])
    assert x.status_code == 200, x.text
    x = await klien.post(f"{url}/positions", headers=d["h_sopir"], json={"location": "Tol Cipularang"})
    assert x.status_code == 200, x.text
    x = await klien.post(f"{url}/positions", headers=lain, json={"location": "Tol Cipularang"})
    assert x.status_code == 404, x.text
    # surat jalan yang dibawanya ikut terbuka; surat jalan lain PT itu tidak
    from entity_scope import pastikan_akses
    from types import SimpleNamespace
    ctx = SimpleNamespace(user=d["sopir"], allowed_entity_ids=[KSC], warehouse_ids=None, lintas_pt_gudang=False)
    s = await db.shipments.find_one({"id": kirim[KANDA]["sj"]}, {"_id": 0})
    await pastikan_akses(s, "shipments", ctx)
    with pytest.raises(Exception) as galat:
        await pastikan_akses({**s, "id": "sj_lain"}, "shipments", ctx)
    assert galat.value.status_code == 404
