"""P1-B G-5 — armada sendiri: rencana boleh tanpa kendaraan dan sopir, jalannya tidak; akun sopir dan kendaraan bisa diganti sesudahnya;
yang sedang di jalan boleh dipakai untuk tanggal lain, dengan aturan yang sama bagi keduanya.

ALUR-KIRIM — kiriman yang berdiri sendiri (tanpa pengiriman) hanya tersisa dari surat jalan versi lama. Pintu membuatnya sudah ditutup, tetapi yang
sudah ada tetap diubah dan diberangkatkan lewat pintu yang sama, jadi aturannya tetap diuji. Pintu barunya (Buat pengiriman, Berangkat) dituntut
aturan yang sama."""
from __future__ import annotations

import pytest

from tests_mem.pembantu_kirim import PNG, ambil_semua, armada, barang, buat_dunia, hari, kirim_muatan, pengiriman_lama, perjalanan, pesan, rencana, sj, surat_lama, uid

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
    await surat_lama(klien, d, so["id"])
    return (await sj(db, so["id"]))[0]["id"]


async def buat(klien, db, d, *, status=200, **isi):
    """Kiriman versi lama untuk satu surat jalan; `status` 400 = aturannya menolak, isinya kalimat tolakannya."""
    try:
        k = await pengiriman_lama([await surat_jalan(klien, db, d)], **isi)
    except ValueError as exc:
        assert status == 400, exc
        return {"detail": str(exc)}
    assert status == 200, k
    return k


async def siap_berangkat(klien, db, d, **isi):
    """Pengiriman lewat pintu baru: rollnya dipilih dan surat jalannya sudah berlaku, tinggal menekan Berangkat."""
    so = await pesan(klien, db, d, [(await barang(db, d, "Katun Truk Siap", rol=(50,)), 50)])
    await ambil_semua(klien, db, d, so["id"])
    p = await perjalanan(klien, d, armada(d, **{"tanggal": hari(0), **isi}), [{"order_id": so["id"], "rencana_id": (await rencana(klien, d, so["id"]))["rencana"][0]["id"]}])
    x = await kirim_muatan(klien, d, so["id"], pj=p["id"])
    assert x.status_code == 200 and x.json()["perjalanan"]["status"] == "disusun", x.text
    return p


def berangkat(klien, d, p):
    return klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", headers=d["h_log"], json={"tahap": "berangkat"})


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


def _bersamaan(monkeypatch):
    """Dua orang menekan pada detik yang sama: keduanya sempat membaca "tidak ada yang di jalan" sebelum salah satunya menulis."""
    import asyncio
    from services import kendaraan_service as ks
    asli = ks.di_jalan

    async def lambat(*a, **k):
        hasil = await asli(*a, **k)
        await asyncio.sleep(0.2)
        return hasil
    monkeypatch.setattr(ks, "di_jalan", lambat)
    return asyncio.gather


async def _berangkat_berdua(klien, db, d, monkeypatch, sama, nilai):
    a = await buat(klien, db, d, vehicle_id=d["mobil"][0], driver_user_id=d["sopir"]["id"], eta=hari(0))
    b = await buat(klien, db, d, eta=hari(0), **{"vehicle_plate": "D 7 BRS", "driver_name": "Sopir lepas", sama: nilai})
    for k in (a, b):
        await ke(klien, d, k, "loaded")
    with monkeypatch.context() as m:
        r = await _bersamaan(m)(*[klien.post(f"{LG}/{k['id']}/transition", headers=d["h_log"], json={"to": "in_transit"}) for k in (a, b)])
    assert sorted(x.status_code for x in r) == [200, 400], [x.text for x in r]
    assert "masih di jalan" in next(x.text for x in r if x.status_code == 400)
    assert await db.logistics_deliveries.count_documents({sama: nilai, "status": "in_transit"}) == 1


async def _pengiriman_berdua(klien, db, d, monkeypatch, sama, nilai):
    a = await siap_berangkat(klien, db, d)
    b = await siap_berangkat(klien, db, d, **{"vehicle_id": "", "vehicle_plate": "D 7 BRS", "driver_user_id": "", "driver_name": "Sopir lepas", sama: nilai})
    with monkeypatch.context() as m:
        r = await _bersamaan(m)(berangkat(klien, d, a), berangkat(klien, d, b))
    assert sorted(x.status_code for x in r) == [200, 409], [x.text for x in r]
    assert "masih di jalan" in next(x.text for x in r if x.status_code == 409)
    assert await db.logistics_deliveries.count_documents({sama: nilai, "status": "in_transit"}) == 1
    assert sorted([p["status"] async for p in db.perjalanan_kirim.find({"id": {"$in": [a["id"], b["id"]]}})]) == ["berangkat", "disusun"]


async def test_dua_pengiriman_bersamaan_memakai_satu_truk(klien, db, d, monkeypatch):
    await _pengiriman_berdua(klien, db, d, monkeypatch, "vehicle_id", d["mobil"][0])


async def test_dua_pengiriman_bersamaan_memakai_satu_sopir(klien, db, d, monkeypatch):
    await _pengiriman_berdua(klien, db, d, monkeypatch, "driver_user_id", d["sopir"]["id"])


async def test_dua_keberangkatan_bersamaan_memakai_satu_truk(klien, db, d, monkeypatch):
    await _berangkat_berdua(klien, db, d, monkeypatch, "vehicle_id", d["mobil"][0])


async def test_dua_keberangkatan_bersamaan_memakai_satu_sopir(klien, db, d, monkeypatch):
    await _berangkat_berdua(klien, db, d, monkeypatch, "driver_user_id", d["sopir"]["id"])


async def test_ganti_sopir_kiriman_yang_jalan_bersamaan_dengan_keberangkatannya(klien, db, d, monkeypatch):
    """Sopir yang sedang diberangkatkan di kiriman lain tidak ikut dipasang di kiriman yang sudah jalan."""
    a = await di_jalan(klien, db, d)
    b = await buat(klien, db, d, vehicle_plate="D 8 BRS", driver_user_id=d["sopir2"]["id"], eta=hari(0))
    await ke(klien, d, b, "loaded")
    r = await _bersamaan(monkeypatch)(klien.post(f"{LG}/{b['id']}/transition", headers=d["h_log"], json={"to": "in_transit"}),
                                      klien.patch(f"{LG}/{a['id']}", headers=d["h_log"], json={"driver_user_id": d["sopir2"]["id"]}))
    assert sorted(x.status_code for x in r) == [200, 400], [x.text for x in r]
    assert await db.logistics_deliveries.count_documents({"driver_user_id": d["sopir2"]["id"], "status": "in_transit"}) == 1


async def test_perjalanan_dan_kiriman_bersamaan_memakai_truk_yang_sama(klien, db, d, monkeypatch):
    b = await buat(klien, db, d, vehicle_id=d["mobil"][0], driver_user_id=d["sopir2"]["id"], eta=hari(0))
    await ke(klien, d, b, "loaded")
    p = await siap_berangkat(klien, db, d)
    r = await _bersamaan(monkeypatch)(berangkat(klien, d, p), klien.post(f"{LG}/{b['id']}/transition", headers=d["h_log"], json={"to": "in_transit"}))
    assert sorted(x.status_code for x in r) in ([200, 400], [200, 409]), [x.text for x in r]
    assert await db.logistics_deliveries.count_documents({"vehicle_id": d["mobil"][0], "status": "in_transit"}) == 1
