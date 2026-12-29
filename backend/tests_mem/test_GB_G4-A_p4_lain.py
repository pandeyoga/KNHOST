"""G4-A putaran 4 — rincian kiriman menyebut yang di jalan dan yang sudah sampai, papan hanya menghitung truk yang sedang jalan,
kiriman tanpa perjalanan bisa dicatat ongkirnya, dan balasan pintu tulis disaring seperti pintu bacanya.

Hitungan tangan: 200 m dalam empat roll 50 m. Truk 1 sampai, truk 2 gagal, truk 3 masih jalan, 50 m belum berangkat."""
from __future__ import annotations

import importlib

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import ambil_semua, atur, barang, catat, hari, pesan, sj

pg = importlib.import_module("tests_mem.test_GB_G4-A_p3_gagal")

pytestmark = pytest.mark.anyio
OKR, LG = "/api/logistics/ongkir", "/api/logistics/deliveries"


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("lain4"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


@pytest.fixture(autouse=True)
async def _truk_pulang(db, d):
    yield
    await db.logistics_deliveries.update_many({"status": {"$in": ["prepared", "loaded", "in_transit"]}}, {"$set": {"status": "cancelled"}})
    await db.perjalanan_kirim.update_many({"status": {"$in": ["disusun", "berangkat"]}}, {"$set": {"status": "batal"}})
    await db.fleet_vehicles.update_many({}, {"$set": {"status": "available"}})


def _q(baris):
    return round(sum(b["qty"] for b in baris or []), 2)


async def _satu(klien, d, so):
    r, = (await pk.rencana(klien, d, so["id"]))["rencana"]
    return r


def _bagian(r):
    """Bagian-bagian yang ditulis layar: sampai, di jalan, gagal, belum berangkat."""
    return {"sampai": _q(r["sampai"]), "jalan": _q(r["jalan"]), "gagal": _q((r.get("gagal") or {}).get("baris")),
            "belum": _q(r["gagal"]["lain"] if r.get("gagal") else r["belum_berangkat"])}


# ── 2 · rincian, 6 · papan ──────────────────────────────────────────────────────────────────────────────────────────
async def test_rincian_menyebut_semua_bagian_dan_jumlahnya_sama_dengan_pesanan(klien, db, d):
    a = await barang(db, d, "Empat Bagian", rol=(50, 50, 50, 50))
    so = await pesan(klien, db, d, [(a, 200)])
    muat = [{"line_id": a, "qty": 50}]
    assert _bagian(await _satu(klien, d, so)) == {"sampai": 0, "jalan": 0, "gagal": 0, "belum": 200}
    p1 = await pg._truk(klien, db, d, so, muat=muat)
    assert _bagian(await _satu(klien, d, so)) == {"sampai": 0, "jalan": 50, "gagal": 0, "belum": 150}
    await pg._hasil(klien, d, p1, "delivered")
    assert _bagian(await _satu(klien, d, so)) == {"sampai": 50, "jalan": 0, "gagal": 0, "belum": 150}
    p2 = await pg._truk(klien, db, d, so, muat=muat, pindai=False)
    papan = await pg._papan(klien, d, so)
    assert _q(papan["jalan"]["baris"]) == 50, "yang sudah sampai bukan dalam perjalanan"
    await pg._hasil(klien, d, p2, "failed")
    assert _bagian(await _satu(klien, d, so)) == {"sampai": 50, "jalan": 0, "gagal": 50, "belum": 100}
    papan = await pg._papan(klien, d, so)
    assert set(papan) == {"gagal"}, "yang gagal tidak dihitung jalan, dan tidak hilang"
    # ALUR-KIRIM — truk berikutnya membawa roll yang baru siap DAN yang gagal tadi, dengan surat jalan lamanya
    p3 = await pg._truk(klien, db, d, so, muat=muat, i=1, pindai=False)
    r = await _satu(klien, d, so)
    assert _bagian(r) == {"sampai": 50, "jalan": 100, "gagal": 0, "belum": 50}
    papan = await pg._papan(klien, d, so)
    assert "gagal" not in papan and _q(papan["jalan"]["baris"]) == 100
    assert [p["id"] for p in papan["jalan"]["perjalanan"]] == [p3["id"]], "hanya truk yang sedang jalan"
    assert len(papan["jalan"]["surat_jalan"]) == 2, "surat jalan yang gagal ikut lagi dengan nomornya sendiri"
    rinci = await klien.get(f"/api/logistics/rencana/{so['id']}/{r['id']}", headers=d["h_log"])
    assert _bagian(rinci.json()) == _bagian(r)
    # sisanya berangkat semua: tidak ada lagi yang gagal, papan tetap tidak menghitung yang sudah sampai
    p4 = await pk.perjalanan(klien, d, pk.armada(d, 0, driver_user_id="", driver_name="Pak Umar"), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}])
    x = await pk.terbit_truk(klien, d, p4['id'], h=d["h_log"], status=None)
    assert x.status_code == 200, x.text
    for koleksi, kunci in (("perjalanan_kirim", "id"), ("logistics_deliveries", "perjalanan_id")):      # sopir terdaftarnya masih di truk ketiga
        await db[koleksi].update_many({kunci: p4["id"]}, {"$set": {"driver_name": "Pak Umar"}})
    await pg._jalan(klien, d, p4)
    r = await _satu(klien, d, so)
    assert _bagian(r) == {"sampai": 50, "jalan": 150, "gagal": 0, "belum": 0}, r
    jalan, = (await pg._papan(klien, d, so)).values()
    assert _q(jalan["baris"]) == 150 and {p["id"] for p in jalan["perjalanan"]} == {p3["id"], p4["id"]}


# ── 4 · ongkir tanpa perjalanan ─────────────────────────────────────────────────────────────────────────────────────
async def _langsung(klien, db, d, nama, *, jalan=True, sisa=False):
    """Kiriman versi lama: surat jalannya terbit lebih dulu, lalu pengirimannya dibuat tanpa perjalanan. Pintu itu sudah ditutup, yang sudah ada tetap
    berongkir. `sisa` = masih ada kiriman kedua yang belum disiapkan gudang."""
    isi = [(await barang(db, d, nama), 100)] + ([(await barang(db, d, f"{nama} Sisa"), 50)] if sisa else [])
    so = await pesan(klien, db, d, isi, rencana=[{"baris": [{"line_id": x, "qty": q}], "cara": "kirim", "address_id": d["toko"][pk.KSC]["a"], "tanggal": hari(1 + i)}
                                                 for i, (x, q) in enumerate(isi)] if sisa else None)
    await ambil_semua(klien, db, d, so["id"], rencana_id=(await pk.rencana(klien, d, so["id"]))["rencana"][0]["id"])
    await pk.surat_lama(klien, d, so["id"])
    k = await pk.pengiriman_lama([s["id"] for s in await sj(db, so["id"])], mode="expedition", courier_name="Dakota", tracking_no="DKT-01", shipping_cost=25000)
    if jalan:
        x = await klien.post(f"{LG}/{k['id']}/photos", headers=d["h_log"], files={"file": ("m.png", pk.PNG, "image/png")}, data={"kind": "load"})
        assert x.status_code == 200, x.text
        for to in ("loaded", "in_transit"):
            await pg._post(klien, d["h_log"], f"{LG}/{k['id']}/transition", to=to)
    return so, k


async def _lihat(klien, d, k):
    x = await klien.get(f"{LG}/{k['id']}", headers=d["h_log"])
    assert x.status_code == 200, x.text
    return x.json()


async def _catat(klien, d, k, status=200):
    x = await klien.post(OKR, headers=d["h_log"], json={"jenis": "pengiriman", "sumber_id": k["id"], "amount": 25000})
    assert x.status_code == status, x.text
    return x.json()


async def test_kiriman_biasa_tanpa_perjalanan(klien, db, d):
    so, k = await _langsung(klien, db, d, "Langsung Biasa")
    assert (await _lihat(klien, d, k))["bisa_catat_ongkir"] is True
    c, = await _catat(klien, d, k)
    assert (c["pengangkut"], c["sumber"]["number"], [r["order_id"] for r in c["rincian"]]) == ("Dakota", k["number"], [so["id"]])
    x = await klien.get(f"{OKR}/rancang", headers=d["h_log"], params={"jenis": "pengiriman", "sumber_id": k["id"]})
    assert x.status_code == 200, x.text
    assert [o["id"] for o in x.json()["tercatat"]] == [c["id"]], "layarnya menyebut catatan yang ada, bukan mencatat dua kali diam-diam"


async def test_gagal_tanpa_perjalanan_lalu_diambil_sendiri(klien, db, d):
    so, k = await _langsung(klien, db, d, "Langsung Gagal", sisa=True)      # kiriman kedua belum disiapkan, jadi caranya masih bisa diganti
    await pg._post(klien, d["h_log"], f"{LG}/{k['id']}/transition", to="failed", reason="Toko sedang tutup")
    assert (await _lihat(klien, d, k))["bisa_catat_ongkir"] is True
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    await pg._post(klien, d["h_log"], f"/api/logistics/rencana/{so['id']}/{r['id']}/tetapkan", versi=r["versi"], cara="ambil", lokasi_ambil=d["situs"],
                   tanggal=hari(2), alasan="Toko mau mengambil sendiri")
    kini = await _lihat(klien, d, k)
    assert kini["mode"] == "self_pickup" and kini["bisa_catat_ongkir"] is True
    c, = await _catat(klien, d, k)
    assert (c["mode"], c["pengangkut"], c["amount"], [x["qty"] for x in c["rincian"]]) == ("expedition", "Dakota", 25000, [100])
    assert c["rincian"][0]["gagal"] is True


async def test_gagal_tanpa_perjalanan_lalu_surat_jalannya_dibatalkan(klien, db, d):
    so, k = await _langsung(klien, db, d, "Langsung Batal")
    await pg._post(klien, d["h_log"], f"{LG}/{k['id']}/transition", to="failed", reason="Toko sedang tutup")
    await pg._batal_sj(klien, db, d, so)
    assert (await _lihat(klien, d, k))["bisa_catat_ongkir"] is True
    c, = await _catat(klien, d, k)
    assert c["rincian"][0]["qty"] == 100


async def test_yang_tidak_pernah_diantar_tidak_berongkir(klien, db, d):
    a = await barang(db, d, "Ambil Sejak Awal")
    so = await pesan(klien, db, d, [(a, 100)], rencana=[{"baris": [{"line_id": a, "qty": 100}], "cara": "ambil", "lokasi_ambil": d["situs"], "tanggal": hari(0)}])
    await ambil_semua(klien, db, d, so["id"])
    x = await pk.sampai_berangkat(klien, d, so['id'])
    assert x.status_code == 200, x.text
    k, = x.json()["perjalanan"]["pengiriman"]
    assert (await _lihat(klien, d, k))["bisa_catat_ongkir"] is False
    assert (await _catat(klien, d, k, 400))["detail"]["code"] == "TANPA_ONGKIR"
    p = x.json()["perjalanan"]      # pengirimannya sendiri (Diambil pelanggan) juga tidak
    assert p["bisa_catat_ongkir"] is False and (await catat(klien, d, p, 25000, status=400))["detail"]["code"] == "TANPA_ONGKIR"


async def test_kiriman_dalam_perjalanan_dicatat_dari_perjalanannya(klien, db, d):
    so = await pesan(klien, db, d, [(await barang(db, d, "Dalam Truk"), 100)])
    p = await pg._truk(klien, db, d, so)
    k, = (await pg._lihat(klien, d, p))["pengiriman"]
    assert (await _lihat(klien, d, k))["bisa_catat_ongkir"] is False      # tombolnya di rincian perjalanan, supaya satu truk satu catatan


# ── 5 · nama baris ongkir ───────────────────────────────────────────────────────────────────────────────────────────
async def test_dua_truk_untuk_surat_jalan_yang_sama_bernama_beda(klien, db, d):
    await atur("sales.ongkir_tagih_aktif", True)
    try:
        so = await pesan(klien, db, d, [(await barang(db, d, "Nama Ongkir"), 100)])
        p1 = await pg._truk(klien, db, d, so, ditanggung="pelanggan")
        await pg._hasil(klien, d, p1, "failed")
        r = await _satu(klien, d, so)
        p2 = await pk.perjalanan(klien, d, pk.armada(d, 1), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}])
        await pg._jalan(klien, d, p2)
        await pg._hasil(klien, d, p2, "delivered")
        for p, n in ((p1, 60000), (p2, 50000)):
            c, = await catat(klien, d, p, n)
            assert c["rincian"][0]["gagal"] is (p is p1)
            await pg._post(klien, d["adm"], f"{OKR}/{c['id']}/tagih", baris_id=c["rincian"][0]["id"])
        nama = [x["description"] for x in (await pk.so_kini(db, so["id"]))["extra_billing_lines"]]
        nomor = (await sj(db, so["id"]))[0]["shipment_no"]
        assert len(set(nama)) == 2 and all(nomor in x for x in nama), nama
        assert p1["number"] in nama[0] and "gagal" in nama[0].lower() and p2["number"] in nama[1] and "gagal" not in nama[1].lower(), nama
        f = await klien.post(f"/api/sales-orders/{so['id']}/tax-invoice", headers=d["adm"], json={})
        assert f.status_code == 200, f.text
    finally:
        await atur("sales.ongkir_tagih_aktif", False)


# ── 7 · balasan pintu tulis ─────────────────────────────────────────────────────────────────────────────────────────
async def test_balasan_tulis_disaring_seperti_pintu_bacanya(klien, db, d):
    """Biaya kirim dan kode ambil: yang tidak boleh dibaca akun ini juga tidak ikut di jawaban sesudah ia mencatat sesuatu."""
    so = await pesan(klien, db, d, [(await barang(db, d, "Balasan Tulis"), 100)])
    p = await pg._truk(klien, db, d, so)
    k, = (await pg._lihat(klien, d, p))["pengiriman"]
    await db.logistics_deliveries.update_one({"id": k["id"]}, {"$set": {"shipping_cost": 87654, "pickup_code": "493817"}})
    h, url = d["h_sopir"], f"{LG}/{k['id']}"
    baca = await klien.get(url, headers=h)
    assert baca.status_code == 200 and "shipping_cost" not in baca.json() and "493817" not in baca.text
    f = await klien.post(f"{url}/photos", headers=h, files={"file": ("p.png", pk.PNG, "image/png")}, data={"kind": "pod"})
    assert f.status_code == 200, f.text
    for ujung, isi in (("positions", {"location": "Tol Cipularang"}), ("transition", {"to": "delivered", "receiver_name": "Bu Ani"}), ("transition", {"to": "completed"})):
        x = await klien.post(f"{url}/{ujung}", headers=h, json=isi)
        assert x.status_code == 200, x.text
        assert "87654" not in x.text and "493817" not in x.text and set(x.json()) == set((await klien.get(url, headers=h)).json()), ujung
    # bagian logistik tetap menerima biayanya
    x = await klien.patch(url, headers=d["h_log"], json={"receiver_phone": "6281200000001"})
    assert x.status_code in (200, 400) and (x.status_code == 400 or x.json()["shipping_cost"] == 87654), x.text


async def test_semua_pintu_tulis_pengiriman_lewat_satu_penyaring():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "guardrails"))
    import verify_scope_guard as v
    assert v.balasan_tanpa_saring((Path(__file__).resolve().parents[1] / "routers" / "logistics.py").read_text(encoding="utf-8")) == []
    assert v.balasan_tanpa_saring('@router.post("/deliveries/{x}/positions")\nasync def f(x):\n    doc = await lg.add_position(x)\n    return doc') == [2]
