"""G4-B — satu retur dari toko sampai diperiksa: dijemput sopir, tiba di gudang, dipindah, diperiksa. Sales, gudang, dan sopir
membaca posisi yang sama, dan kabarnya hanya sampai ke yang menunggu atau harus bertindak."""
import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import armada
from pembantu_rqc import ambil, buat_kiriman, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, pindai, proses_uang, setujui
from pembantu_rqc_nasib import terapkan
from pembantu_rqc_qc import isi_baris, spk_retur, tugaskan, tutup_spk

pytestmark = pytest.mark.anyio
PJ, SR = "/api/logistics/perjalanan", "/api/sales-returns"
BAG = {}


@pytest.fixture(scope="module", autouse=True)
async def _siap(db, akun, sesi, kepala_admin, tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("jemput"))
    await nyalakan_qc2()
    BAG.update(w=await dunia_rqc(db), d=await pk.buat_dunia(db, akun, sesi, kepala_admin))
    BAG["h_sales"] = await sesi(BAG["w"]["sales"])
    with larik_bertapis():   # penyelesaian uang & baris SPK memakai `array_filters` (belum ada di DB tiruan)
        yield
    mp.undo()


async def _retur(klien, db, h, *kode, cara="dijemput", toko="sari", **plan):
    """Retur dua tahap disetujui, minta dijemput."""
    ret = (await buat_qc2(klien, BAG["h_sales"] if toko == "sari" else h, BAG["w"], [{"kode": k} for k in kode], toko=toko))[0]
    await db.sales_returns.update_one({"id": ret["id"]}, {"$set": {"return_plan": {"cara": cara, "date": pk.hari(1), "address": {"city": "Bandung"}, **plan}}})
    await setujui(klien, h, ret["id"])
    return ret["id"], ret["number"]


async def _berangkat(klien, rid, gudang):
    d = BAG["d"]
    p = await pk.perjalanan(klien, d, {**armada(d), "warehouse_id": gudang, "jemput": [rid]}, [])
    x = await klien.post(f"{PJ}/{p['id']}/berangkat", headers=d["h_sopir"])
    assert x.status_code == 200, x.text
    return p


async def _dibawa(klien, p, rid, hasil="dibawa", **kw):
    r = await klien.post(f"{PJ}/{p['id']}/jemput/{rid}", headers=BAG["d"]["h_sopir"], data={"hasil": hasil, "catatan": kw.get("catatan", "")},
                         files=None if hasil == "gagal" else {"file": ("retur.png", pk.PNG, "image/png")})
    assert r.status_code == 200, r.text
    return r.json()


async def _posisi(klien, h, rid):
    r = await klien.get(f"{SR}/{rid}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["posisi"]


async def _kabar(db, nomor, user):
    return [n["title"] async for n in db.notifications.find({"type": "posisi_retur", "recipient_user": user["id"], "title": {"$regex": nomor}}, {"_id": 0, "title": 1}).sort("created_at", 1)]


async def test_dari_toko_sampai_diperiksa(klien, db, kepala_admin, akun, sesi):
    w, d = BAG["w"], BAG["d"]
    gudang = await db.warehouses.find_one({"id": w["gdj"]}, {"_id": 0})
    rcm = await db.warehouses.find_one({"id": w["rcm"]}, {"_id": 0})
    kode = w["rolls"]["R1"]["roll_no"]
    keuangan = await akun("finance", entitas=("ent_ksc",))
    rid, nomor = await _retur(klien, db, kepala_admin, "R1")
    p0 = await _posisi(klien, BAG["h_sales"], rid)
    assert (p0["kunci"], p0["pemegang"], p0["tiba"]["tanggal"]) == ("pelanggan", "Toko Sari", pk.hari(1))
    assert [x["teks"] for x in p0["langkah"]] == ["Jadwalkan penjemputan", "Proses uang pelanggan"]
    assert await _kabar(db, nomor, d["log"]) == [f"Jadwalkan jemput barang retur {nomor}"]

    p = await _berangkat(klien, rid, w["gdj"])
    p0 = await _posisi(klien, BAG["h_sales"], rid)
    assert p0["langkah"][0]["teks"] == f"Jemput barang ({p['number']})" and d["sopir"]["name"] in p0["langkah"][0]["oleh"]
    assert (await klien.get(f"{SR}/{rid}", headers=d["h_gdg"])).status_code == 403      # barangnya masih di toko

    await _dibawa(klien, p, rid)
    ret = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert ret["goods_stage"] == "with_holder" and ret["journey_events"][-1]["doc_ref"] == p["number"]
    for h in (BAG["h_sales"], d["h_gdg"]):     # sales dan gudang membaca kalimat yang sama
        x = await _posisi(klien, h, rid)
        assert x["teks"] == f"Dibawa sopir {d['sopir']['name']} ke {gudang['name']}" and x["tujuan"] == gudang["name"], x
    assert all(x["jalur"] != "uang" for x in (await _posisi(klien, d["h_gdg"], rid))["langkah"])
    assert await _kabar(db, nomor, w["sales"]) == [f"Barang retur {nomor} dibawa sopir {d['sopir']['name']}"]
    assert await _kabar(db, nomor, d["gdg"]) == [f"Jadwalkan jemput barang retur {nomor}",      # petugas gudang juga pengatur pengiriman
                                                 f"Barang retur {nomor} dibawa sopir {d['sopir']['name']}"]
    assert await _kabar(db, nomor, d["sopir"]) == []       # yang membawa tidak dikabari
    assert await _kabar(db, nomor, keuangan) == []         # boleh memindai, tetapi bukan petugas gudangnya

    async def di_hp_sopir():       # perjalanannya sudah selesai, barangnya masih di truk
        rows = (await klien.get(PJ, headers=d["h_sopir"], params={"page_size": 50})).json()["items"]
        x = next(y for y in rows if y["id"] == p["id"])
        return x["status"], x["jemput"][0]["posisi"]["kunci"]
    assert await di_hp_sopir() == ("selesai", "jalan")
    await pindai(klien, kepala_admin, rid, "received", kode, w["gdj"])
    assert (await _posisi(klien, BAG["h_sales"], rid))["teks"] == f"Di {gudang['name']}"
    assert await di_hp_sopir() == ("selesai", "gudang")
    sopir = (await klien.get(f"{PJ}/{p['id']}", headers=d["h_sopir"])).json()["jemput"][0]["posisi"]
    assert sopir["teks"] == f"Di {gudang['name']}" and all(x["jalur"] != "uang" for x in sopir["langkah"])

    m = await buat_kiriman(klien, kepala_admin, w, ["R1"])
    r = await klien.post(f"/api/sales-returns-manifests/{m['id']}/dispatch", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    x = await _posisi(klien, BAG["h_sales"], rid)
    assert (x["kunci"], x["teks"], x["pemegang"], x["tiba"]["tanggal"]) == ("jalan", f"Menuju {rcm['name']}", "Ekspedisi JNE", pk.hari(3)), x
    daftar = (await klien.get(SR, headers=BAG["h_sales"], params={"posisi": "jalan", "page": 1, "page_size": 50})).json()["items"]
    assert rid in {y["id"] for y in daftar} and all(y["posisi"]["kunci"] == "jalan" for y in daftar)
    hitung = (await klien.get(f"{SR}/status-counts", headers=BAG["h_sales"], params={"posisi": "jalan"})).json()
    assert hitung["all"] == len(daftar)

    await pindai(klien, kepala_admin, rid, "arrived", kode, w["rcm"])
    assert (await _posisi(klien, BAG["h_sales"], rid))["teks"] == f"Di {rcm['name']}, menunggu diperiksa"
    assert (await _kabar(db, nomor, w["sales"]))[1:] == [f"Barang retur {nomor} tiba di {gudang['name']}", f"Barang retur {nomor} menuju {rcm['name']}",
                                                        f"Barang retur {nomor} tiba di {rcm['name']}"]

    t = (await klien.get(f"{SR}/{rid}/timeline", headers=BAG["h_sales"])).json()
    assert [(y["kunci"], y["keadaan"]) for y in t["tahap"]] == [("diajukan", "selesai"), ("disetujui", "selesai"), ("dibawa", "selesai"), ("tiba", "selesai"),
                                                                ("diperiksa", "sekarang"), ("keputusan", "nanti"), ("hasil", "nanti")]
    assert next(y["label"] for y in t["tahap"] if y["kunci"] == "tiba") == f"Tiba di {gudang['name']}"
    assert next(y["catatan"] for y in t["tahap"] if y["kunci"] == "tiba") == f"lalu tiba di {rcm['name']}"
    judul = [e["title"] for e in t["events"]]
    assert judul.index("Penjemputan dijadwalkan") < judul.index("Sopir berangkat") < judul.index("Diambil dari pelanggan") < judul.index("Diterima di gudang")
    assert judul.count("Diambil dari pelanggan") == 1 and "Dibawa sopir" not in judul       # satu kejadian, satu baris
    assert t["posisi"]["kunci"] == "periksa"
    g = (await klien.get(f"{SR}/{rid}/timeline", headers=d["h_gdg"])).json()
    assert "hasil" not in {y["kunci"] for y in g["tahap"]} and all(e["lane"] != "settlement" for e in g["events"])


async def test_diperiksa_lalu_diputus_kabarnya_ke_pemutus_dan_sales(klien, db, kepala_admin, akun):
    w = BAG["w"]
    pemutus, roll = await akun("manager"), w["rolls"]["R1"]
    ret = await db.sales_returns.find_one({"items.roll_ids": roll["id"], "roll_locations." + roll["id"] + ".stage": "arrived"}, {"_id": 0})
    rid, nomor = ret["id"], ret["number"]                                                   # retur uji pertama, sudah di tempat periksa
    r = await proses_uang(klien, kepala_admin, rid, {roll["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    spk = await spk_retur(rid)
    await tugaskan(klien, kepala_admin, spk["id"])
    r = await isi_baris(klien, kepala_admin, spk["id"], roll["id"], grade="B", actual_qty=roll.get("length_remaining") or 100, fate="stok", cause="pemasok")
    assert r.status_code == 200, r.text
    assert f"Putuskan tujuan barang retur {nomor}" not in await _kabar(db, nomor, pemutus)
    r = await tutup_spk(klien, kepala_admin, spk["id"])
    assert r.status_code == 200, r.text
    assert (await _kabar(db, nomor, pemutus))[-1] == f"Putuskan tujuan barang retur {nomor}"
    assert (await _kabar(db, nomor, w["sales"]))[-1] == f"Barang retur {nomor} sudah diperiksa"
    r = await terapkan(klien, kepala_admin, rid, roll["id"])
    assert r.status_code == 200, r.text
    x = await _posisi(klien, BAG["h_sales"], rid)
    assert x["kunci"] == "tuntas" and x["langkah"] == []
    assert (await _kabar(db, nomor, w["sales"]))[-1] == f"Barang retur {nomor} selesai"
    t = (await klien.get(f"{SR}/{rid}/timeline", headers=BAG["h_sales"])).json()
    assert {y["keadaan"] for y in t["tahap"]} == {"selesai"}


async def test_tidak_terambil_kembali_ke_pengatur_pengiriman(klien, db, kepala_admin):
    d = BAG["d"]
    rid, nomor = await _retur(klien, db, kepala_admin, "R2")
    p = await _berangkat(klien, rid, BAG["w"]["gdj"])
    await _dibawa(klien, p, rid, "gagal", catatan="Toko tutup")
    x = await _posisi(klien, BAG["h_sales"], rid)
    assert x["kunci"] == "pelanggan" and x["langkah"][0]["teks"] == "Jadwalkan jemput ulang"
    assert (await _kabar(db, nomor, d["log"]))[-1] == f"Jadwalkan ulang jemput barang retur {nomor}"
    t = (await klien.get(f"{SR}/{rid}/timeline", headers=BAG["h_sales"])).json()
    gagal = next(e for e in t["events"] if e["title"] == "Barang tidak terambil")
    assert gagal["detail"] == "Toko tutup" and gagal["tahap"] == "dibawa" and gagal["doc_no"] == p["number"]


async def test_dipindai_satu_per_satu_kabarnya_sekali(klien, db, kepala_admin):
    w = BAG["w"]
    rid, nomor = await _retur(klien, db, kepala_admin, "B1", "B2", cara="diantar_sales")
    h = BAG["h_sales"]
    for k in ("B1", "B2"):
        await ambil(klien, h, rid, w["rolls"][k]["roll_no"])
        await pindai(klien, kepala_admin, rid, "received", w["rolls"][k]["roll_no"], w["gdj"])
    assert len([j for j in await _kabar(db, nomor, w["sales"]) if "tiba di" in j]) == 1
    assert not [j for j in await _kabar(db, nomor, w["sales"]) if "dibawa" in j]             # salesnya sendiri yang membawa


async def test_uang_selesai_lebih_dulu_barangnya_tetap_bisa_dijadwalkan(klien, db, kepala_admin):
    d = BAG["d"]
    rid, _ = await _retur(klien, db, kepala_admin, "RX", toko="lain")
    await db.sales_returns.update_one({"id": rid}, {"$set": {"status": "credit_settled"}})
    siap = {x["return_id"] for x in (await klien.get("/api/logistics/retur-jemput", headers=d["h_log"])).json()}
    assert rid in siap
