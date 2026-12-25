"""P1-B G-5 — armada sendiri: rencana boleh tanpa kendaraan dan sopir, jalannya tidak; akun sopir dan kendaraan bisa diganti sesudahnya;
yang sedang di jalan boleh dipakai untuk tanggal lain, dengan aturan yang sama bagi keduanya."""
from __future__ import annotations

import pytest

from tests_mem.pembantu_kirim import PNG, ambil_semua, armada, barang, buat_dunia, hari, pesan, perjalanan, rencana, sj, uid

LG = "/api/logistics/deliveries"


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("armada"))
    yield
    mp.undo()


@pytest.fixture
async def d(db, akun, sesi, kepala_admin):
    await db.logistics_deliveries.update_many({"status": {"$in": ["prepared", "loaded", "in_transit"]}}, {"$set": {"status": "cancelled"}})
    d = await buat_dunia(db, akun, sesi, kepala_admin)
    d["sopir2"] = await akun("driver", entitas=("ent_ksc",))
    d["h_sopir2"] = await sesi(d["sopir2"])
    return d


async def surat_jalan(klien, db, d):
    so = await pesan(klien, db, d, [(await barang(db, d, "Katun Jalan", rol=(50,)), 50)])
    await ambil_semua(klien, db, d, so["id"])
    r = await klien.post(f"/api/outbound/so/{so['id']}/dispatch-batch", headers=d["h_gdg"], params={"warehouse_id": d["wid"]})
    assert r.status_code == 200, r.text
    return (await sj(db, so["id"]))[0]["id"]


async def buat(klien, db, d, *, status=200, **isi):
    r = await klien.post(LG, headers=d["h_log"], json={"shipment_ids": [await surat_jalan(klien, db, d)], "mode": "own_fleet", **isi})
    assert r.status_code == status, r.text
    return r.json()


async def ubah(klien, d, k, isi, status=200):
    r = await klien.patch(f"{LG}/{k['id']}", headers=d["h_log"], json=isi)
    assert r.status_code == status, r.text
    return r.json()


async def ke(klien, d, k, *langkah, status=200):
    r = None
    for to in langkah:
        if to == "loaded":
            await klien.post(f"{LG}/{k['id']}/photos", headers=d["h_log"], files={"file": ("a.png", PNG, "image/png")}, data={"kind": "load"})
        r = await klien.post(f"{LG}/{k['id']}/transition", headers=d["h_log"], json={"to": to})
        assert r.status_code == (status if to == langkah[-1] else 200), r.text
    return r.json()


async def di_jalan(klien, db, d, **isi):
    k = await buat(klien, db, d, **{"vehicle_id": d["mobil"][0], "driver_user_id": d["sopir"]["id"], "eta": hari(0), **isi})
    await ke(klien, d, k, "loaded", "in_transit")
    return k


async def mobil(db, vid):
    v = await db.fleet_vehicles.find_one({"id": vid}, {"_id": 0})
    return v["status"], v.get("current_delivery_id") or ""


async def test_rencana_kosong_boleh_jalan_tidak(klien, db, d):
    k = await buat(klien, db, d)
    assert (k["status"], k["vehicle_plate"], k["driver_name"]) == ("prepared", "", "")
    pesan_ = (await ke(klien, d, k, "loaded", "in_transit", status=400))["detail"]
    assert "kendaraan" in pesan_.lower() and "sopir" in pesan_.lower()
    # sopir berakun dan kendaraan terdaftar dipilih sesudahnya: nama dan platnya mengikuti, kirimannya muncul di HP sopirnya
    jadi = await ubah(klien, d, k, {"vehicle_id": d["mobil"][0], "driver_user_id": d["sopir"]["id"]})
    assert jadi["driver_name"] == d["sopir"]["name"] and jadi["vehicle_plate"].startswith("D 1234 AA")
    milik = await klien.get(LG, headers=d["h_sopir"], params={"mine": True})
    assert k["id"] in [x["id"] for x in milik.json()]
    await ke(klien, d, k, "in_transit")
    for kosong in ({"vehicle_id": "", "vehicle_plate": ""}, {"driver_user_id": "", "driver_name": ""}):   # yang sudah jalan tidak bisa dikosongkan
        assert "di jalan" in (await ubah(klien, d, k, kosong, 400))["detail"]


async def test_nama_dan_plat_yang_diketik_melepas_akun_dan_kendaraannya(klien, db, d):
    k = await buat(klien, db, d, vehicle_id=d["mobil"][0], driver_user_id=d["sopir"]["id"])
    assert k["driver_name"] == d["sopir"]["name"], "nama selalu dari akunnya"
    k = await ubah(klien, d, k, {"driver_name": "Kurniawan"})
    assert (k["driver_name"], k["driver_user_id"], k["vehicle_id"]) == ("Kurniawan", "", d["mobil"][0])
    k = await ubah(klien, d, k, {"vehicle_plate": "d 77 zz"})
    assert (k["vehicle_plate"], k["vehicle_id"]) == ("D 77 ZZ", "")
    k = await ubah(klien, d, k, {"driver_user_id": d["sopir2"]["id"]})
    assert (k["driver_name"], k["driver_user_id"]) == (d["sopir2"]["name"], d["sopir2"]["id"])
    k = await ubah(klien, d, k, {"driver_user_id": ""})
    assert (k["driver_name"], k["driver_user_id"]) == ("", ""), "akunnya dilepas tanpa pengganti"


async def test_kendaraan_di_jalan_boleh_untuk_tanggal_lain(klien, db, d):
    await _tanggal_lain(klien, db, d, "vehicle_id")


async def test_sopir_di_jalan_boleh_untuk_tanggal_lain(klien, db, d):
    await _tanggal_lain(klien, db, d, "driver_user_id")


async def _tanggal_lain(klien, db, d, isian):
    pertama = await di_jalan(klien, db, d, eta=hari(1))          # baru sampai besok
    nilai = {"vehicle_id": d["mobil"][0], "driver_user_id": d["sopir"]["id"]}[isian]
    for tgl in (hari(0), hari(1), ""):      # bertabrakan, atau belum bertanggal
        pesan_ = (await buat(klien, db, d, status=400, **{isian: nilai, "eta": tgl}))["detail"]
        assert "di jalan" in pesan_ and pertama["number"] in pesan_
    k = await buat(klien, db, d, **{isian: nilai, "eta": hari(2)})
    assert k[isian] == nilai
    lain = await buat(klien, db, d, eta=hari(1))
    assert "di jalan" in (await ubah(klien, d, lain, {isian: nilai}, 400))["detail"]
    assert (await ubah(klien, d, lain, {isian: nilai, "eta": hari(2)}))[isian] == nilai
    # tanggalnya tiba tetapi yang pertama belum pulang: berangkatnya tetap ditahan
    await ubah(klien, d, k, {"vehicle_plate": "D 9 ZZ"} if isian == "driver_user_id" else {"driver_name": "Kurniawan"})
    assert "di jalan" in (await ke(klien, d, k, "loaded", "in_transit", status=400))["detail"]


async def test_perjalanan_memakai_aturan_yang_sama_untuk_kendaraan(klien, db, d):
    await _perjalanan(klien, db, d, "vehicle_id")


async def test_perjalanan_memakai_aturan_yang_sama_untuk_sopir(klien, db, d):
    await _perjalanan(klien, db, d, "driver_user_id")


async def _perjalanan(klien, db, d, isian):
    await di_jalan(klien, db, d)
    so = await pesan(klien, db, d, [(await barang(db, d, "Katun Truk", rol=(50,)), 50)])
    r = (await rencana(klien, d, so["id"]))["rencana"][0]
    muatan = [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}]
    lain = {"vehicle_id": "driver_user_id", "driver_user_id": "vehicle_id"}[isian]
    assert "di jalan" in str((await perjalanan(klien, d, armada(d, tanggal=hari(0), **{lain: ""}), muatan, status=400))["detail"])
    p = await perjalanan(klien, d, armada(d, tanggal=hari(1), **{lain: ""}), muatan)
    # catatannya boleh diubah walau armadanya masih di jalan; memajukan tanggalnya ke hari ini tidak
    versi = {**muatan[0], "versi": (await rencana(klien, d, so["id"]))["rencana"][0]["versi"]}
    p = await perjalanan(klien, d, armada(d, tanggal=hari(1), catatan="Bawa troli", versi=p["versi"], **{lain: ""}), [versi], pid=p["id"])
    await perjalanan(klien, d, armada(d, tanggal=hari(0), versi=p["versi"], **{lain: ""}), [versi], pid=p["id"], status=400)


async def test_ganti_di_tengah_jalan_kendaraannya_ikut_berpindah(klien, db, d):
    k = await di_jalan(klien, db, d)
    assert await mobil(db, d["mobil"][0]) == ("on_trip", k["id"])
    await ubah(klien, d, k, {"vehicle_id": d["mobil"][1], "driver_user_id": d["sopir2"]["id"]})
    assert await mobil(db, d["mobil"][0]) == ("available", ""), "truk yang diganti tidak tertinggal 'dalam perjalanan'"
    assert await mobil(db, d["mobil"][1]) == ("on_trip", k["id"])
    lain = await buat(klien, db, d, vehicle_id=d["mobil"][0], driver_user_id=d["sopir"]["id"], eta=hari(0))
    assert "di jalan" in (await ubah(klien, d, lain, {"driver_user_id": d["sopir2"]["id"]}, 400))["detail"]
    await klien.post(f"{LG}/{k['id']}/photos", headers=d["h_log"], files={"file": ("a.png", PNG, "image/png")}, data={"kind": "pod"})
    r = await klien.post(f"{LG}/{k['id']}/transition", headers=d["h_log"], json={"to": "delivered", "receiver_name": "Bu Rina"})
    assert r.status_code == 200 and await mobil(db, d["mobil"][1]) == ("available", "")


async def test_server_mati_sesudah_kendaraan_diganti(klien, db, d, monkeypatch):
    """Yang tersimpan baru catatannya: kendaraan lama dan baru dibetulkan saat pengirimannya sampai atau disimpan lagi."""
    from services import fleet_service

    async def mati(*a, **k):
        raise RuntimeError("server mati")
    k = await di_jalan(klien, db, d)
    with monkeypatch.context() as m:
        m.setattr(fleet_service, "samakan_jalan", mati)
        r = await klien.patch(f"{LG}/{k['id']}", headers=d["h_log"], json={"vehicle_id": d["mobil"][1]})
        assert r.status_code == 500
    assert (await db.logistics_deliveries.find_one({"id": k["id"]}))["vehicle_id"] == d["mobil"][1]
    await ke(klien, d, k, "failed", status=400)      # tanpa alasan: tidak jadi
    r = await klien.post(f"{LG}/{k['id']}/transition", headers=d["h_log"], json={"to": "failed", "reason": "toko tutup sampai lusa"})
    assert r.status_code == 200, r.text
    assert [await mobil(db, m) for m in d["mobil"]] == [("available", ""), ("available", "")]


async def test_daftar_armada_menyebut_siapa_yang_di_jalan_sampai_kapan(klien, db, d):
    k = await di_jalan(klien, db, d, eta=hari(1))
    dimuat = await buat(klien, db, d, vehicle_id=d["mobil"][1], driver_user_id=d["sopir2"]["id"])
    await ke(klien, d, dimuat, "loaded")
    r = (await klien.get("/api/logistics/fleet/availability", headers=d["h_log"])).json()
    sopir = {x["id"]: x for x in r["drivers"]}
    kend = {x["id"]: x for x in r["vehicles"]}
    assert (sopir[d["sopir"]["id"]]["status"], sopir[d["sopir"]["id"]]["jalan_sampai"], sopir[d["sopir"]["id"]]["current_delivery_no"]) == ("on_trip", hari(1), k["number"])
    assert (kend[d["mobil"][0]]["status"], kend[d["mobil"][0]]["jalan_sampai"]) == ("on_trip", hari(1))
    # baru dimuat = belum berangkat, bagi sopir maupun kendaraannya
    assert sopir[d["sopir2"]["id"]]["status"] == kend[d["mobil"][1]]["status"] == "available"


async def test_kendaraan_dari_daftar_aset_memakai_aturan_yang_sama(klien, db, d):
    vid = uid("ast")
    await db.vehicles.insert_one({"id": vid, "entity_id": "ent_ksc", "no_polisi": f"D {vid[-4:]} AS", "nama": "Mobil aset", "jenis": "pickup", "active": True})
    await di_jalan(klien, db, d, vehicle_id=vid)
    assert "di jalan" in (await buat(klien, db, d, status=400, vehicle_id=vid, eta=hari(0)))["detail"]
    assert (await buat(klien, db, d, vehicle_id=vid, eta=hari(1)))["vehicle_id"] == vid
