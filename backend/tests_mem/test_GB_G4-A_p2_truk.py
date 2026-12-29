"""G4-A putaran 2 — truk tidak boleh terkunci: kiriman tanpa barang bisa dikeluarkan, gagal kirim bisa ganti truk, berangkat
kurang muat menyebut sisanya, dan dua gudang bisa mengisi satu truk."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KANDA, KSC, ambil_semua, armada, barang, hari, pesan, sj, so_kini, uid

pytestmark = pytest.mark.anyio
OK = "/api/logistics/perjalanan"


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("truk"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


def _muat(so, r, **kw):
    return {"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"], **kw}


async def _kiriman(klien, d, so):
    return (await pk.rencana(klien, d, so["id"]))["rencana"]


async def _terbit(klien, d, pid, h=None):
    r = await pk.terbit_truk(klien, d, pid, h=h or d["h_log"], status=None)
    assert r.status_code == 200, r.text
    return r.json()


async def _berangkat(klien, d, pid, *, foto=True, **isi):
    if foto:
        f = await klien.post(f"{OK}/{pid}/foto", headers=d["h_log"], files={"file": ("muat.png", pk.PNG, "image/png")})
        assert f.status_code == 200, f.text
    return await klien.post(f"{OK}/{pid}/berangkat", headers=d["h_log"], **({"json": isi} if isi else {}))


async def _lihat(klien, d, pid, h=None):
    r = await klien.get(f"{OK}/{pid}", headers=h or d["h_log"])
    assert r.status_code == 200, r.text
    return r.json()


async def _status(klien, d, did, **isi):
    if isi["to"] == "delivered":
        await klien.post(f"/api/logistics/deliveries/{did}/photos", headers=d["h_log"], files={"file": ("p.png", pk.PNG, "image/png")}, data={"kind": "pod"})
    return await klien.post(f"/api/logistics/deliveries/{did}/transition", headers=d["h_log"], json=isi)


async def _papan(klien, d, so, **p):
    r = await klien.get("/api/logistics/rencana", headers=d["h_log"], params={"q": so["number"], **p})
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def _buku(db, oid):
    """Potret buku & stok pesanan ini: jurnal, mutasi, dan surat jalan hidup."""
    ids = [s["id"] async for s in db.shipments.find({"order_id": oid})]
    return (await db.journal_entries.count_documents({"source_id": {"$in": [oid, *ids]}}),
            await db.inventory_movements.count_documents({"source_document": oid}), sorted(s["shipment_no"] for s in await sj(db, oid)))


def _dua_kiriman(d, a, b, t="kirim"):
    k = d["toko"][KSC]
    return [{"baris": [{"line_id": a, "qty": 50}], "cara": "kirim", "address_id": k["a"], "tanggal": hari(1), "kurir": {"jenis": "armada"}},
            {"baris": [{"line_id": b, "qty": 50}], "cara": "kirim", "address_id": k["b"], "tanggal": hari(1), "kurir": {"jenis": "armada"}}]


# ── 1 · dua kiriman satu pesanan di truk yang sama ──────────────────────────────────────────────────────────────────
async def test_kiriman_tanpa_barang_bisa_dikeluarkan_dan_truk_berangkat(klien, db, d):
    a, b = await barang(db, d, "Kunci A"), await barang(db, d, "Kunci B")
    so = await pesan(klien, db, d, [(a, 50), (b, 50)], rencana=_dua_kiriman(d, a, b))
    r1, r2 = await _kiriman(klien, d, so)
    p = await pk.perjalanan(klien, d, armada(d), [_muat(so, r1), _muat(so, r2)])
    await ambil_semua(klien, db, d, so["id"], rencana_id=r1["id"])
    x = await pk.terbit_truk(klien, d, p["id"], status=409)
    assert x.json()["detail"]["code"] == "ISI_KOSONG" and await sj(db, so["id"]) == [], x.text
    r1, r2 = await _kiriman(klien, d, so)
    p = await _lihat(klien, d, p["id"])
    kini = await pk.perjalanan(klien, d, {**armada(d), "versi": p["versi"]}, [_muat(so, r1)], pid=p["id"])
    assert [m["rencana_id"] for m in kini["muatan"]] == [r1["id"]]
    hasil = await _terbit(klien, d, p["id"])
    assert len(hasil["terbit"]) == 1 and hasil["perjalanan"]["siap_berangkat"]
    # yang surat jalannya sudah terbit tidak boleh dikeluarkan begitu saja
    r1, r2 = await _kiriman(klien, d, so)
    x = await pk.perjalanan(klien, d, {**armada(d), "versi": hasil["perjalanan"]["versi"]}, [_muat(so, r2)], pid=p["id"], status=409)
    assert x["detail"]["code"] == "SJ_SUDAH_TERBIT", x
    x = await _berangkat(klien, d, p["id"], foto=False)
    assert x.status_code == 200, x.text
    await _status(klien, d, x.json()["pengiriman"][0]["id"], to="failed", reason="Toko sedang tutup")


# ── 2 · gagal kirim → truk lain ─────────────────────────────────────────────────────────────────────────────────────
async def _gagal(klien, db, d, nama, i=0):
    a = await barang(db, d, nama)
    so = await pesan(klien, db, d, [(a, 100)])
    r = (await _kiriman(klien, d, so))[0]
    p = await pk.perjalanan(klien, d, armada(d, i), [_muat(so, r)])
    await ambil_semua(klien, db, d, so["id"])
    await _terbit(klien, d, p["id"])
    x = await _berangkat(klien, d, p["id"])
    assert x.status_code == 200, x.text
    did = x.json()["pengiriman"][0]["id"]
    x = await _status(klien, d, did, to="failed", reason="Toko sedang tutup")
    assert x.status_code == 200, x.text
    return so, r, p, did


async def test_gagal_kirim_dikirim_ulang_truk_lain_surat_jalan_sama(klien, db, d):
    so, _r, p1, lama = await _gagal(klien, db, d, "Gagal Ulang")
    semula = await _buku(db, so["id"])
    baris, = await _papan(klien, d, so)
    assert (baris["keadaan"], baris["bisa_dimuat"]) == ("gagal", True), baris
    r = (await _kiriman(klien, d, so))[0]
    p2 = await pk.perjalanan(klien, d, armada(d, 1, tanggal=hari(2)), [_muat(so, r)])
    m, = p2["muatan"]
    nomor = semula[2][0]
    assert [x["shipment_no"] for x in m["surat_jalan"]] == [nomor] and m["surat_jalan"][0]["dikirim_ulang"] and p2["tombol"]["aksi"] == "berangkat" and p2["tombol"]["sebab"] == "Ambil foto muat dulu."
    # berangkat di hari lain walau semua barangnya sudah keluar gudang: tanggalnya ikut berganti, tugas gudang dan pesanannya tidak
    r = (await _kiriman(klien, d, so))[0]
    assert (r["tanggal"], r["riwayat"][-1]["alasan"], (await so_kini(db, so["id"]))["status"]) == (hari(2), "Ikut jadwal truk", "shipped")
    assert {t["status"] for t in await pk.tugas(db, so["id"])} == {"dispatched"}
    # truk ketiga tidak bisa ikut mengambil barang yang sama
    x = await pk.perjalanan(klien, d, armada(d, 0), [_muat(so, r)], status=409)
    assert x["detail"]["code"] == "SUDAH_DIMUAT", x
    x = await _berangkat(klien, d, p2["id"])
    assert x.status_code == 200, x.text
    baru, = x.json()["pengiriman"]
    assert (baru["status"], baru["vehicle_id"], baru["fail_reason"]) == ("in_transit", d["mobil"][1], "") and baru["id"] != lama
    s = await sj(db, so["id"])
    assert {(z["logistics_id"], z["logistics_status"], z["perjalanan_id"]) for z in s} == {(baru["id"], "in_transit", p2["id"])}
    assert await _buku(db, so["id"]) == semula, "ganti truk tidak menyentuh jurnal, stok, atau nomor surat jalan"
    # riwayat truk pertama tidak berubah menjadi berhasil
    lama_kini = await _lihat(klien, d, p1["id"])
    assert lama_kini["status"] == "selesai" and lama_kini["muatan"][0]["keadaan"] == "gagal"
    assert [k["id"] for k in lama_kini["pengiriman"]] == [lama] and p2["number"] in str(lama_kini["muatan"][0]["hasil"])
    assert lama_kini["muatan"][0]["surat_jalan"][0]["shipment_no"] == nomor
    # pengiriman yang sudah digantikan tidak bisa dijalankan lagi
    x = await _status(klien, d, lama, to="prepared")
    assert x.status_code == 400 and baru["number"] in x.text, x.text
    x = await _status(klien, d, baru["id"], to="delivered", receiver_name="Bu Ani")
    assert x.status_code == 200, x.text
    assert (await _lihat(klien, d, p1["id"]))["muatan"][0]["keadaan"] == "gagal"
    assert (await _lihat(klien, d, p2["id"]))["muatan"][0]["keadaan"] == "selesai"
    assert (await so_kini(db, so["id"]))["status"] in ("delivered", "done", "completed")
    assert await _papan(klien, d, so) == []


async def test_dikeluarkan_dari_truk_baru_kembali_menunggu_dikirim_ulang(klien, db, d):
    so, _r, _p1, lama = await _gagal(klien, db, d, "Gagal Lepas")
    r = (await _kiriman(klien, d, so))[0]
    p2 = await pk.perjalanan(klien, d, armada(d, 1), [_muat(so, r)])
    x = await klien.post(f"{OK}/{p2['id']}/batal", headers=d["h_log"], json={"alasan": "Truknya rusak"})
    assert x.status_code == 200, x.text
    s = (await sj(db, so["id"]))[0]
    assert (s["logistics_id"], s["logistics_status"]) == (lama, "failed")
    baris, = await _papan(klien, d, so, bebas=True)
    assert baris["keadaan"] == "gagal" and baris["bisa_dimuat"]


async def test_gagal_kirim_barang_pulang_surat_jalan_dibatalkan(klien, db, d):
    so, _r, p1, _did = await _gagal(klien, db, d, "Gagal Pulang")
    lama = (await sj(db, so["id"]))[0]
    x = await klien.post(f"/api/logistics/surat-jalan/{lama['id']}/batal", headers=d["h_log"], json={"alasan": "Barang kembali ke gudang"})
    assert x.status_code == 200, x.text
    assert (await _lihat(klien, d, p1["id"]))["muatan"][0]["keadaan"] == "gagal"
    r = (await _kiriman(klien, d, so))[0]
    p2 = await pk.perjalanan(klien, d, armada(d, 1), [_muat(so, r)])
    assert len((await _terbit(klien, d, p2["id"]))["terbit"]) == 1
    baru = (await sj(db, so["id"]))[0]
    assert baru["shipment_no"] != lama["shipment_no"] and baru["menggantikan"]["id"] == lama["id"]
    x = await _berangkat(klien, d, p2["id"])
    assert x.status_code == 200, x.text
    await _status(klien, d, x.json()["pengiriman"][0]["id"], to="delivered", receiver_name="Bu Ani")
    # truk pertama tetap tercatat gagal walau truk lain yang mengantarnya
    assert (await _lihat(klien, d, p1["id"]))["muatan"][0]["keadaan"] == "gagal"


async def test_server_mati_saat_ganti_truk_diteruskan(klien, db, d, monkeypatch):
    from services import logistics_service as lg
    so, _r, _p1, lama = await _gagal(klien, db, d, "Gagal Putus")
    r = (await _kiriman(klien, d, so))[0]
    p2 = await pk.perjalanan(klien, d, armada(d, 1), [_muat(so, r)])
    asli = lg.transition

    async def putus(*_a, **_k):
        raise RuntimeError("server mati")
    monkeypatch.setattr(lg, "transition", putus)
    assert (await _berangkat(klien, d, p2["id"])).status_code == 500
    monkeypatch.setattr(lg, "transition", asli)
    x = await _berangkat(klien, d, p2["id"], foto=False)
    assert x.status_code == 200, x.text
    hidup = await db.logistics_deliveries.find({"shipment_ids": (await sj(db, so["id"]))[0]["id"], "status": {"$ne": "cancelled"}}, {"_id": 0}).to_list(9)
    assert sorted((k["status"], k["id"] == lama) for k in hidup) == [("failed", True), ("in_transit", False)]
    await _status(klien, d, next(k["id"] for k in hidup if k["id"] != lama), to="failed", reason="Toko sedang tutup")


# ── 3 · berangkat kurang muat ───────────────────────────────────────────────────────────────────────────────────────
async def test_server_mati_sesudah_pengiriman_berangkat_surat_jalannya_menyusul(klien, db, d):
    """Pengirimannya sudah tercatat berangkat, surat jalan dan kendaraannya belum: Berangkat sekali lagi menuntaskan keduanya."""
    so, _r, _p1, _lama = await _gagal(klien, db, d, "Gagal Tanggung")
    r = (await _kiriman(klien, d, so))[0]
    p2 = await pk.perjalanan(klien, d, armada(d, 1), [_muat(so, r)])
    assert (await _berangkat(klien, d, p2["id"])).status_code == 200
    semula = await _buku(db, so["id"])
    await db.shipments.update_many({"order_id": so["id"]}, {"$set": {"logistics_status": "loaded"}})
    await db.fleet_vehicles.update_many({"id": d["mobil"][1]}, {"$set": {"status": "available", "current_delivery_id": ""}})
    assert (await _lihat(klien, d, p2["id"]))["belum_tuntas"], "layar menawarkan Berangkat sekali lagi"
    x = await _berangkat(klien, d, p2["id"], foto=False)
    assert x.status_code == 200 and not x.json()["belum_tuntas"], x.text
    assert {z["logistics_status"] for z in await sj(db, so["id"])} == {"in_transit"}
    assert (await db.fleet_vehicles.find_one({"id": d["mobil"][1]}))["status"] == "on_trip"
    assert await _buku(db, so["id"]) == semula
    assert (await _status(klien, d, x.json()["pengiriman"][0]["id"], to="delivered", receiver_name="Bu Ani")).status_code == 200
    assert (await db.fleet_vehicles.find_one({"id": d["mobil"][1]}))["status"] == "available"


async def test_berangkat_kurang_muat_disebut_dan_sisanya_kembali_ke_papan(klien, db, d):
    from tests_mem.pembantu_kirim import tugas
    a = await barang(db, d, "Katun Kurang", rol=(50, 40, 35))
    so = await pesan(klien, db, d, [(a, 125)])
    r = (await _kiriman(klien, d, so))[0]
    p = await pk.perjalanan(klien, d, armada(d), [_muat(so, r)])
    t, = await tugas(db, so["id"])
    alok = next(x for x in so["allocations"] if x["id"] == t["allocation_id"])["rolls"]
    rolls = {x["id"]: x async for x in db.inventory_rolls.find({"id": {"$in": [e["roll_id"] for e in alok]}}, {"_id": 0})}
    tinggal = next(x for x in rolls.values() if x["length_remaining"] == 50)
    for rid in rolls:
        if rid != tinggal["id"]:
            x = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": rid})
            assert x.status_code == 200, x.text
    # rollnya dimuat gudang ke truk yang direncanakan membawa semuanya
    await pk.pilih_roll(klien, d, so["id"], p["id"], tambah=[rid for rid in rolls if rid != tinggal["id"]])
    hasil = (await pk.berangkatkan(klien, d, p["id"], terbit=True)).json()
    assert sum(s["qty"] for s in await sj(db, so["id"])) == 75
    k, = hasil["perjalanan"]["muatan"][0]["kurang"]
    assert (k["product_name"], k["qty"], k["unit"], [z["roll_no"] for z in k["rolls"]]) == ("Katun Kurang", 50, "meter", [tinggal["roll_no"]]), k
    x = await _berangkat(klien, d, p["id"])
    assert x.status_code == 409 and x.json()["detail"]["code"] == "KURANG_MUAT", x.text
    detail = x.json()["detail"]
    assert "50" in detail["message"] and detail["kurang"][0]["order_number"] == so["number"]
    assert detail["kurang"][0]["rolls"][0]["roll_no"] == tinggal["roll_no"] and detail["kurang"][0]["rolls"][0]["diambil"] is False
    x = await _berangkat(klien, d, p["id"], foto=False, setuju_kurang=True)
    assert x.status_code == 200, x.text
    assert x.json()["muatan"][0]["kurang"][0]["qty"] == 50 and any("50" in (e.get("isi") or "") for e in x.json()["timeline"])
    jalan, sisa = sorted(await _papan(klien, d, so), key=lambda z: bool(z.get("sisa")))
    assert (jalan["keadaan"], jalan["bisa_dimuat"]) == ("jalan", False) and jalan["id"] != sisa["id"]
    assert sisa["sisa"] and sisa["bisa_dimuat"] and [b["qty"] for b in sisa["baris"]] == [50] and sisa["keadaan"] in ("final", "disiapkan")
    assert not any(z["id"] == p["id"] for z in sisa["perjalanan"])
    r = (await _kiriman(klien, d, so))[0]
    assert (r["sisa"]["qty"], [b["qty"] for b in r["sisa"]["baris"]]) == (50, [50]), "jumlah barang bukan nominal: tidak disamarkan"
    p2 = await pk.perjalanan(klien, d, armada(d, 1, driver_user_id="", tanggal=hari(2)), [_muat(so, r)])
    x = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": tinggal["id"]})
    assert x.status_code == 200, x.text
    hasil = await _terbit(klien, d, p2["id"])
    assert hasil["perjalanan"]["muatan"][0]["kurang"] == [] and hasil["perjalanan"]["siap_berangkat"]
    assert sorted(s["qty"] for s in await sj(db, so["id"])) == [50, 75]
    jalan, sisa = sorted(await _papan(klien, d, so), key=lambda z: bool(z.get("sisa")))
    assert (sisa["keadaan"], len(sisa["surat_jalan"]), len(jalan["surat_jalan"])) == ("sj", 1, 1)
    did = (await _lihat(klien, d, p["id"]))["pengiriman"][0]["id"]
    await _status(klien, d, did, to="delivered", receiver_name="Bu Ani")
    satu, = await _papan(klien, d, so)
    assert [b["qty"] for b in satu["baris"]] == [50], satu


async def test_muat_lengkap_tidak_ditanya(klien, db, d):
    a = await barang(db, d, "Katun Lengkap", rol=(40, 40, 20))
    so = await pesan(klien, db, d, [(a, 100)])
    r = (await _kiriman(klien, d, so))[0]
    p = await pk.perjalanan(klien, d, armada(d, 1, driver_user_id=""), [_muat(so, r, baris=[{"line_id": a, "qty": 60}])])
    await ambil_semua(klien, db, d, so["id"])
    assert (await _terbit(klien, d, p["id"]))["perjalanan"]["muatan"][0]["kurang"] == []


# ── 4 · dua gudang satu truk ────────────────────────────────────────────────────────────────────────────────────────
async def test_satu_truk_dimuat_di_satu_tempat(klien, db, d, akun, sesi):
    """ALUR-KIRIM: barang dua gudang yang sama-sama mengirim langsung tidak lagi mengisi satu truk; di satu lokasi, keduanya bertemu di Transit
    (`test_ALUR_bawa_transit.py::test_contoh_pemilik_dua_gudang_ke_transit`). Tiap gudang mengirim miliknya, oleh petugasnya sendiri."""
    from core_utils import now_iso
    a = await barang(db, d, "Gudang Satu")
    so1 = await pesan(klien, db, d, [(a, 50)])
    wid2 = uid("wh")
    await db.warehouses.insert_one({"id": wid2, "name": "Gudang Rancaekek", "entity_id": KANDA, "city": "Bandung", "site_id": uid("site"),
                                    "is_active": True, "created_at": now_iso()})
    b = await barang(db, {**d, "wid": wid2}, "Gudang Dua", ent=KANDA)
    so2 = await pesan(klien, db, d, [(b, 50)], ent=KANDA)
    orang = {}
    for w, s in ((d["wid"], so1), (wid2, so2)):
        await ambil_semua(klien, db, d, s["id"])
        u = await akun("warehouse", entitas=(KSC,))
        await db.users.update_one({"id": u["id"]}, {"$set": {"location_warehouse_ids": [w]}})
        orang[w] = await sesi(u)
    k1, k2 = (await pk.siap_dimuat(klien, d, so1["id"]))[0], (await pk.siap_dimuat(klien, d, so2["id"]))[0]
    isi = [{"order_id": k["order_id"], "rencana_id": k["rencana_id"], "versi": k["versi"], "roll_ids": [r["roll_id"] for r in k["rolls"]]} for k in (k1, k2)]
    x = await pk.perjalanan(klien, d, armada(d, warehouse_id=d["wid"]), isi, status=409)
    assert x["detail"]["code"] == "ROLL_BERUBAH" and not await db.perjalanan_kirim.count_documents({"muatan.order_id": so1["id"]}), x
    for w, s, i, lain in ((d["wid"], so1, isi[0], wid2), (wid2, so2, isi[1], d["wid"])):
        p = await pk.perjalanan(klien, d, {"mode": "own_fleet", "vehicle_plate": f"D 77 {w[-3:]}", "driver_name": f"Pak {w[-3:]}", "tanggal": hari(1), "alasan": "Ikut truk", "warehouse_id": w}, [i])
        assert (await pk.berangkatkan(klien, d, p["id"], h=orang[lain], terbit=True)).status_code == 403
        await klien.post(f"{OK}/{p['id']}/foto", headers=d["h_log"], files={"file": ("muat.png", pk.PNG, "image/png")})
        x = await pk.berangkatkan(klien, d, p["id"], h=orang[w], terbit=True)
        assert x.status_code == 200 and len(await sj(db, s["id"])) == 1, x.text
        assert [(await klien.get(OK, headers=orang[z], params={"q": p["number"]})).json()["total"] for z in (w, lain)] == [1, 0]


# ── kecil ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_pesanan_yang_belum_disahkan_tidak_bisa_dimuat(klien, db, d):
    a = await barang(db, d, "Katun Keep")
    so = await pesan(klien, db, d, [(a, 50)], jadi=False)
    r = (await _kiriman(klien, d, so))[0]
    x = await pk.perjalanan(klien, d, armada(d), [_muat(so, r)], status=409)
    assert x["detail"]["code"] == "PESANAN_BELUM_SAH", x
    assert not await db.perjalanan_kirim.find_one({"muatan.order_id": so["id"]})


async def test_surat_jalan_pengganti_hanya_bila_rollnya_sama(klien, db, d):
    from services.batal_sj import tanda_batal
    from services.shipment_load_service import loads_for_order, seq_of
    a = await barang(db, d, "Katun Ganti", rol=(60, 40))
    so = await pesan(klien, db, d, [(a, 100)])
    r = (await _kiriman(klien, d, so))[0]
    p1 = await pk.perjalanan(klien, d, armada(d), [_muat(so, r, baris=[{"line_id": a, "qty": 60}])])
    r = (await _kiriman(klien, d, so))[0]
    p2 = await pk.perjalanan(klien, d, armada(d, 1, driver_user_id=""), [_muat(so, r, baris=[{"line_id": a, "qty": 40}])])
    await ambil_semua(klien, db, d, so["id"])
    await pk.muat_truk(klien, d, so["id"], {p1["id"]: [60], p2["id"]: [40]})
    await _terbit(klien, d, p1["id"])
    satu = (await sj(db, so["id"]))[0]
    x = await klien.post(f"/api/logistics/surat-jalan/{satu['id']}/batal", headers=d["h_log"], json={"alasan": "Salah muat barang"})
    assert x.status_code == 200, x.text
    await _terbit(klien, d, p2["id"])
    dua = next(s for s in await sj(db, so["id"]) if s["perjalanan_id"] == p2["id"])
    batal = await db.shipments.find_one({"id": satu["id"]}, {"_id": 0})
    assert not dua.get("menggantikan") and "Diganti" not in tanda_batal(batal), (dua.get("menggantikan"), tanda_batal(batal))
    await _terbit(klien, d, p1["id"])
    tiga = next(s for s in await sj(db, so["id"]) if s["perjalanan_id"] == p1["id"])
    batal = await db.shipments.find_one({"id": satu["id"]}, {"_id": 0})
    assert tiga["menggantikan"]["id"] == satu["id"] and tanda_batal(batal).endswith(f"Diganti {tiga['shipment_no']}")
    # "Pengiriman ke-n" tidak menghitung surat jalan batal
    assert [await seq_of(x) for x in (dua, tiga)] == [1, 2]
    assert [x["seq"] for x in await loads_for_order(so["id"]) if x["shipment_no"] in (dua["shipment_no"], tiga["shipment_no"])] == [1, 2]


async def test_kop_rekap_truk_dua_pt(klien, db, d):
    from services.pdf_service import build_document
    a, b = await barang(db, d, "Kop KSC"), await barang(db, d, "Kop Kanda", ent=KANDA)
    so1, so2 = await pesan(klien, db, d, [(a, 50)]), await pesan(klien, db, d, [(b, 50)], ent=KANDA)
    r1, r2 = (await _kiriman(klien, d, so1))[0], (await _kiriman(klien, d, so2))[0]
    dua = await pk.perjalanan(klien, d, armada(d), [_muat(so1, r1), _muat(so2, r2)])
    nama = {e["id"]: e.get("print_name") or e.get("legal_name") or e.get("short_name") async for e in db.business_entities.find({"id": {"$in": [KSC, KANDA]}})}
    kop = (await build_document("trip_recap", dua["id"], None))["branding"]["company_name"]
    assert nama[KSC] in kop and nama[KANDA] in kop, kop
