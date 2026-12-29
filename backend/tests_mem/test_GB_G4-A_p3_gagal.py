"""G4-A putaran 3 — truk yang gagal kirim tetap berongkir walau surat jalannya sudah dibatalkan, dan papan menulis jumlah yang
benar-benar gagal.

Hitungan tangan: truk membawa 100 m (toko KSC) dan 50 m (toko Kanda), ongkir Rp 300.000 → Rp 200.000 dan Rp 100.000. Barang uji
Rp 10.000/m."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KANDA, KSC, ambil_semua, armada, atur, barang, catat, hari, jurnal, pesan, sj

pytestmark = pytest.mark.anyio
OK, OKR = "/api/logistics/perjalanan", "/api/logistics/ongkir"


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("gagal"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


@pytest.fixture(autouse=True)
async def _truk_pulang(db, d):
    """Uji yang putus di tengah tidak meninggalkan truk di jalan untuk uji berikutnya."""
    yield
    await db.logistics_deliveries.update_many({"status": {"$in": ["prepared", "loaded", "in_transit"]}}, {"$set": {"status": "cancelled"}})
    await db.perjalanan_kirim.update_many({"status": {"$in": ["disusun", "berangkat"]}}, {"$set": {"status": "batal"}})


@pytest.fixture
async def tagih_nyala(d):
    for k in ("sales.ongkir_tagih_aktif", "tagihan_biaya.aktif"):
        await atur(k, True)
    yield
    for k in ("sales.ongkir_tagih_aktif", "tagihan_biaya.aktif"):
        await atur(k, False)


async def _post(klien, h, url, status=200, **isi):
    r = await klien.post(url, headers=h, json=isi)
    assert r.status_code == status, r.text
    return r.json()


async def _truk(klien, db, d, *so_barang, ditanggung="kn", i=0, berangkat=True, muat=None, pindai=True, **angkut):
    """Perjalanan bersopir dengan surat jalan; `berangkat` = benar-benar jalan. `muat` = jumlah per barang yang ikut. `pindai=False` =
    rollnya sudah diambil gudang untuk truk sebelumnya."""
    muatan = []
    for so in so_barang:
        r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
        if not r["sudah_berangkat"] and ditanggung != "kn":
            r = await _post(klien, d["h_log"], f"/api/logistics/rencana/{so['id']}/{r['id']}/tetapkan", versi=r["versi"],
                            ongkir={"perkiraan": 0, "ditanggung": ditanggung}, alasan="Sesuai kesepakatan toko")
        muatan.append({"order_id": so["id"], "rencana_id": r.get("id") or r["rencana_id"], "versi": r["versi"], **({"baris": muat} if muat else {})})
    p = await pk.perjalanan(klien, d, armada(d, i, **angkut), muatan)
    for so in so_barang if pindai else ():
        await ambil_semua(klien, db, d, so["id"])
    await pk.isi_sesuai_jatah(klien, d, p["id"])
    x = (await pk.terbit_truk(klien, d, p["id"])).json()
    assert not x["belum"], x
    if berangkat:
        await _jalan(klien, d, p)
    return p


async def _jalan(klien, d, p):
    f = await klien.post(f"{OK}/{p['id']}/foto", headers=d["h_log"], files={"file": ("muat.png", pk.PNG, "image/png")})
    assert f.status_code == 200, f.text
    await _post(klien, d["h_log"], f"{OK}/{p['id']}/berangkat")


async def _hasil(klien, d, p, to):
    for k in (await _lihat(klien, d, p))["pengiriman"]:
        if k["status"] != "in_transit":
            continue
        if to == "delivered":
            await klien.post(f"/api/logistics/deliveries/{k['id']}/photos", headers=d["h_log"], files={"file": ("p.png", pk.PNG, "image/png")}, data={"kind": "pod"})
        await _post(klien, d["h_log"], f"/api/logistics/deliveries/{k['id']}/transition", to=to, reason="Toko sedang tutup", receiver_name="Bu Ani")


async def _batal_sj(klien, db, d, so):
    for s in {x["shipment_no"]: x for x in await sj(db, so["id"])}.values():
        await _post(klien, d["h_log"], f"/api/logistics/surat-jalan/{s['id']}/batal", alasan="Barang kembali ke gudang")


async def _lihat(klien, d, p):
    r = await klien.get(f"{OK}/{p['id']}", headers=d["h_log"])
    assert r.status_code == 200, r.text
    return r.json()


async def _rancang(klien, d, p, status=200):
    r = await klien.get(f"{OKR}/rancang", headers=d["h_log"], params={"jenis": "perjalanan", "sumber_id": p["id"], "amount": 150000})
    assert r.status_code == status, r.text
    return r.json()


async def _uang(klien, db, d, p):
    """Ongkir satu truk sampai ke buku: catatan, tagihan ekspedisi, dan tagihan ke pelanggan beserta jurnalnya."""
    c, = await catat(klien, d, p, 150000)
    v = await _post(klien, d["adm"], "/api/expense-vendors", name=f"Ekspedisi {c['id']}", default_expense_account_code="6-4500")
    dok = (await _post(klien, d["adm"], f"{OKR}/{c['id']}/tagihan-ekspedisi", supplier_id=v["id"]))["dokumen_aktif"]
    bill = await db.vendor_bills.find_one({"id": dok["id"]}, {"_id": 0})
    t = await _post(klien, d["adm"], f"{OKR}/{c['id']}/tagih", baris_id=c["rincian"][0]["id"])
    r, = c["rincian"]
    return {"catatan": (c["amount"], c["entity_id"], c["ditanggung_pelanggan"], c["warehouse_id"]), "baris": (r["qty"], r["ditanggung"], len(r["shipment_nos"])),
            "tagihan": (bill["status"], bill["grand_total"], bill["items"][0]["expense_account_code"]),
            "jurnal": await jurnal(db, source_id=t["rincian"][0]["nota"]["id"])}


# ── 1 · ongkir truk yang gagal ──────────────────────────────────────────────────────────────────────────────────────
async def test_ongkir_truk_gagal_sama_dengan_ongkir_biasa(klien, db, d, tagih_nyala):
    a = await barang(db, d, "Gagal Ongkir", rol=(50, 50, 50, 50))
    biasa = await _truk(klien, db, d, await pesan(klien, db, d, [(a, 100)]), ditanggung="pelanggan")
    await _hasil(klien, d, biasa, "delivered")
    so = await pesan(klien, db, d, [(a, 100)])
    gagal = await _truk(klien, db, d, so, ditanggung="pelanggan", i=1)
    await _hasil(klien, d, gagal, "failed")
    nomor = (await sj(db, so["id"]))[0]["shipment_no"]
    await _batal_sj(klien, db, d, so)
    assert (await _lihat(klien, d, gagal))["bisa_catat_ongkir"]
    r, = (await _rancang(klien, d, gagal))["baris"]
    assert (r["shipment_nos"], r["qty"], r["ditanggung"], r["amount"]) == ([nomor], 100, "pelanggan", 150000)
    x, y = await _uang(klien, db, d, biasa), await _uang(klien, db, d, gagal)
    assert x == y, (x, y)
    assert x["jurnal"] == {"1-1200": 150000, "4-9000": -150000}


async def test_dua_truk_gagal_keduanya_berongkir(klien, db, d):
    """Truk pertama digantikan truk kedua, truk kedua gagal juga lalu surat jalannya dibatalkan: dua-duanya sudah jalan."""
    so = await pesan(klien, db, d, [(await barang(db, d, "Gagal Dua Kali"), 100)])
    p1 = await _truk(klien, db, d, so)
    await _hasil(klien, d, p1, "failed")
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p2 = await pk.perjalanan(klien, d, armada(d, 1), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}])
    await _jalan(klien, d, p2)
    await _hasil(klien, d, p2, "failed")
    await _batal_sj(klien, db, d, so)
    for p in (p1, p2):
        c, = await catat(klien, d, p, 150000)
        assert (c["sumber"]["id"], c["amount"], [x["qty"] for x in c["rincian"]]) == (p["id"], 150000, [100])
    # truk ketiga membawa surat jalan pengganti: ongkirnya sendiri, tidak memuat surat jalan yang batal
    p3 = await _truk(klien, db, d, so, pindai=False, berangkat=False)
    r, = (await _rancang(klien, d, p3))["baris"]
    assert r["shipment_nos"] == [s["shipment_no"] for s in await sj(db, so["id"])][:1] and r["qty"] == 100


async def test_sebagian_surat_jalan_batal_pembagiannya_tidak_bergeser(klien, db, d):
    a, b = await barang(db, d, "Gagal KSC"), await barang(db, d, "Gagal Kanda", ent=KANDA)
    so1, so2 = await pesan(klien, db, d, [(a, 100)]), await pesan(klien, db, d, [(b, 50)], ent=KANDA)
    p = await _truk(klien, db, d, so1, so2)
    await _hasil(klien, d, p, "failed")
    rows = await catat(klien, d, p, 300000)
    assert {x["entity_id"]: x["amount"] for x in rows} == {KSC: 200000, KANDA: 100000}
    await _batal_sj(klien, db, d, so1)
    assert {x["id"] for x in await catat(klien, d, p, 300000)} == {x["id"] for x in rows}, "klik kedua sesudah batal: catatan yang sama"
    assert {x["entity_id"]: x["qty"] for x in (await _rancang(klien, d, p))["baris"]} == {KSC: 100, KANDA: 50}


async def test_gagal_lalu_diambil_sendiri_truknya_tetap_berongkir(klien, db, d):
    a, b = await barang(db, d, "Gagal Ambil"), await barang(db, d, "Belum Dikirim")
    so = await pesan(klien, db, d, [(a, 100), (b, 50)], rencana=[{"baris": [{"line_id": x, "qty": q}], "cara": "kirim", "address_id": d["toko"][KSC]["a"], "tanggal": hari(1 + i)}
                                                                for i, (x, q) in enumerate([(a, 100), (b, 50)])])
    p = await _truk(klien, db, d, so)      # kiriman kedua masih di gudang, jadi yang pertama masih bisa diganti caranya
    await _hasil(klien, d, p, "failed")
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    await _post(klien, d["h_log"], f"/api/logistics/rencana/{so['id']}/{r['id']}/tetapkan", versi=r["versi"], cara="ambil", lokasi_ambil=d["situs"],
                tanggal=hari(2), alasan="Toko mau mengambil sendiri")
    assert (await _lihat(klien, d, p))["bisa_catat_ongkir"]
    c, = await catat(klien, d, p, 150000)
    assert [(x["order_id"], x["qty"]) for x in c["rincian"]] == [(so["id"], 100)]


async def test_truk_yang_tidak_pernah_berangkat_tidak_berongkir(klien, db, d):
    so = await pesan(klien, db, d, [(await barang(db, d, "Tidak Jalan"), 100)])
    p = await _truk(klien, db, d, so, berangkat=False)
    assert (await _lihat(klien, d, p))["bisa_catat_ongkir"]                   # surat jalannya terbit: seperti sebelumnya
    await _batal_sj(klien, db, d, so)
    assert not (await _lihat(klien, d, p))["bisa_catat_ongkir"]
    assert (await _rancang(klien, d, p, status=400))["detail"]["code"] == "SJ_BELUM_TERBIT"
    assert (await catat(klien, d, p, 150000, status=400))["detail"]["code"] == "SJ_BELUM_TERBIT"


# ── 2 · papan: jumlah yang gagal ────────────────────────────────────────────────────────────────────────────────────
async def _papan(klien, d, so, **p):
    r = await klien.get("/api/logistics/rencana", headers=d["h_log"], params={"q": so["number"], **p})
    assert r.status_code == 200, r.text
    return {x["keadaan"]: x for x in r.json()["items"]}


def _qty(baris):
    return [(b["qty"], b["unit"]) for b in baris]


async def test_papan_menyebut_yang_gagal_bukan_seluruh_kiriman(klien, db, d):
    """100 m satu kiriman, 50 m dibawa truk lalu gagal: yang gagal 50 m, 50 m lainnya belum pernah berangkat."""
    a = await barang(db, d, "Gagal Sebagian")
    so = await pesan(klien, db, d, [(a, 100)])
    p = await _truk(klien, db, d, so, muat=[{"line_id": a, "qty": 50}])
    papan = await _papan(klien, d, so)
    assert set(papan) == {"jalan", "siap"} and _qty(papan["jalan"]["baris"]) == _qty(papan["siap"]["baris"]) == [(50, "meter")]
    await _hasil(klien, d, p, "failed")
    r, = (await _papan(klien, d, so)).values()
    assert (r["keadaan"], _qty(r["gagal"]["baris"]), _qty(r["gagal"]["lain"])) == ("gagal", [(50, "meter")], [(50, "meter")]), r
    assert r["bisa_dimuat"] and _qty(r["baris"]) == [(100, "meter")], "truk berikutnya membawa keduanya"
    await _batal_sj(klien, db, d, so)
    r, = (await _papan(klien, d, so)).values()
    assert (r["keadaan"], r["gagal"], _qty(r["baris"])) == ("siap", None, [(100, "meter")])


async def test_satu_truk_gagal_truk_lain_masih_di_jalan(klien, db, d):
    a = await barang(db, d, "Gagal Satu Truk")
    so = await pesan(klien, db, d, [(a, 100)])
    p1 = await _truk(klien, db, d, so, muat=[{"line_id": a, "qty": 50}])
    p2 = await _truk(klien, db, d, so, muat=[{"line_id": a, "qty": 50}], i=1, pindai=False, driver_user_id="", driver_name="Pak Umar")      # dua truk berangkat, lalu truk pertama gagal
    await _hasil(klien, d, p1, "failed")
    papan = await _papan(klien, d, so)
    assert set(papan) == {"jalan", "gagal"} and _qty(papan["jalan"]["baris"]) == [(50, "meter")] and not papan["jalan"]["bisa_dimuat"]
    assert _qty(papan["gagal"]["gagal"]["baris"]) == [(50, "meter")] and papan["gagal"]["gagal"]["lain"] == [] and papan["gagal"]["bisa_dimuat"]
    assert papan["jalan"]["id"] != papan["gagal"]["id"]
    await _hasil(klien, d, p2, "delivered")
    r, = (await _papan(klien, d, so)).values()
    assert (r["keadaan"], _qty(r["gagal"]["baris"]), r["gagal"]["lain"]) == ("gagal", [(50, "meter")], [])


async def test_gagal_seluruhnya_ditulis_seluruhnya(klien, db, d):
    so = await pesan(klien, db, d, [(await barang(db, d, "Gagal Semua"), 100)])
    p = await _truk(klien, db, d, so)
    await _hasil(klien, d, p, "failed")
    r, = (await _papan(klien, d, so)).values()
    assert (_qty(r["gagal"]["baris"]), r["gagal"]["lain"]) == ([(100, "meter")], [])
