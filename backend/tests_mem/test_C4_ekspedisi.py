"""C4 — ekspedisi berbeda dari armada sendiri: kurir dan layanan dari pilihan sales, resi per surat jalan yang menyusul, ditandai sampai tanpa foto,
tiga penanggung ongkir, dan pengingatnya. Dua orang mengisi resi yang sama: `tests/test_bp_C4_ekspedisi_mongo.py`; server mati di tengah mencatat
ongkir: `scripts/uji_mati/ongkir_catat.py`."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tests_mem import pembantu_alur as pa, pembantu_kirim as pk
from tests_mem.pembantu_alur import barang, buat_pengiriman, ke_transit, muat, siap, tekan
from tests_mem.pembantu_kirim import KANDA, KSC, atur, buat, catat, hari, kiriman, pesan, sj, so_kini

pytestmark = pytest.mark.anyio
KE = "/api/logistics/kiriman-ekspedisi"
OK = "/api/logistics/ongkir"
KURIR = {"mode": "expedition", "vehicle_plate": "", "driver_name": "", "foto": False}


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("c4"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin, klien):
    d = await pa.buat_dunia(db, akun, sesi, kepala_admin)
    for kunci, nama, layanan in (("eks", "Ekspedisi Contoh", [{"nama": "Reguler", "perkiraan_hari": "2 sampai 3 hari"}, {"nama": "Kilat", "perkiraan_hari": "1 hari"}]),
                                 ("lain", "Cargo Lain", [{"nama": "Darat"}]), ("polos", "Angkutan Polos", [])):
        d[kunci] = (await kirim(klien, d, "/api/logistics/ekspedisi", {"nama": f"{nama} {pk.uid('c4')[-4:]}", "layanan": layanan}))["id"]
    return d


async def kirim(klien, d, url, isi, *, h=None, status=200):
    r = await klien.post(url, headers=h or d["h_log"], json=isi)
    assert r.status_code == status, r.text
    return r.json() if status == 200 else r.json()["detail"]


def minta(d, pid, q, *, eks="eks", layanan="Reguler", ditanggung="kn", jenis="ekspedisi", ent=KSC):
    kurir = {"jenis": jenis, **({"ekspedisi_id": d[eks] if eks else "", "layanan": layanan} if jenis == "ekspedisi" else {})}
    return [{"cara": "kirim", "address_id": d["toko"][ent]["a"], "tanggal": hari(0), "kurir": kurir, "ongkir": {"ditanggung": ditanggung}, "baris": [{"line_id": pid, "qty": q}]}]


async def _siap(klien, db, d, nama, rol=(50,), *, gudang="woven", ent=KSC, **kw):
    """Pesanan lewat ekspedisi yang barangnya sudah di Transit → (pesanan, baris Siap dimuat)."""
    a = await barang(db, d, nama, gudang, rol=rol, ent=ent)
    so = await pesan(klien, db, d, [(a, sum(rol))], ent=ent, rencana=minta(d, a, sum(rol), ent=ent, **kw))
    await ke_transit(klien, d, gudang, so)
    k, = await siap(klien, d, so)
    return so, k


async def _diserahkan(klien, db, d, *ks, eks="eks", **isi):
    p = await buat_pengiriman(klien, d, [x if "roll_ids" in x else muat(x) for x in ks], ekspedisi_id=d[eks], **{**KURIR, "alasan": "", **isi})
    return await tekan(klien, d, p["id"])


async def antar(db, pid):
    return [x async for x in db.logistics_deliveries.find({"perjalanan_id": pid}, {"_id": 0}).sort("number", 1)]


async def _mundur(db, pid, hari_):
    """FIXTURE: barangnya sudah diserahkan ke kurir sekian hari yang lalu."""
    pada = (datetime.now(timezone.utc) - timedelta(days=hari_)).isoformat()
    await db.logistics_deliveries.update_many({"perjalanan_id": pid}, {"$set": {"departed_at": pada}})


async def lihat(klien, d, *, h=None, **saring):
    r = await klien.get(KE, headers=h or d["h_log"], params=saring)
    assert r.status_code == 200, r.text
    return r.json()


# ── pilihan sales ───────────────────────────────────────────────────────────────────────────────────────────────────
async def test_sales_memilih_ekspedisi_beserta_layanan_dan_penanggungnya(klien, db, d):
    a = await barang(db, d, "Pilihan Sales", "woven")

    async def tolak(kode, **kw):
        r = await buat(klien, d, [(a, 50)], rencana=minta(d, a, 50, **kw))
        assert r.status_code == 400 and r.json()["detail"]["code"] == kode, r.text
    await tolak("EKSPEDISI_KOSONG", eks="", layanan="")
    await tolak("LAYANAN_KOSONG", layanan="")
    await tolak("LAYANAN_TIDAK_ADA", layanan="Terbang")
    await tolak("ONGKIR_LANGSUNG", jenis="armada", ditanggung="pelanggan_langsung")
    await tolak("ONGKIR_LANGSUNG", jenis="", ditanggung="pelanggan_langsung")
    so = await pesan(klien, db, d, [(a, 50)], rencana=minta(d, a, 50, eks="polos", layanan="", ditanggung="pelanggan_langsung"))      # ekspedisi tanpa daftar layanan
    assert so["rencana_kirim"][0]["ongkir"]["ditanggung"] == "pelanggan_langsung" and so["rencana_kirim"][0]["kurir"]["ekspedisi_nama"].startswith("Angkutan Polos")


async def test_pesanan_lama_tanpa_nama_ekspedisi_tetap_bisa_diubah(klien, db, d):
    """Dulu "Ekspedisi" boleh dipilih tanpa namanya. Mengubah tanggalnya tidak menagih nama yang memang belum ada; melengkapinya bukan mengganti pilihan sales."""
    a = await barang(db, d, "Ekspedisi Lama", "woven")
    so = await pesan(klien, db, d, [(a, 50)], rencana=minta(d, a, 50))
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"rencana_kirim.0.kurir": {"jenis": "ekspedisi", "ekspedisi_id": "", "ekspedisi_nama": "", "layanan": ""}}})
    r, = await kiriman(klien, d, so["id"])
    isi = {**minta(d, a, 50, eks="", layanan="")[0], "id": r["id"], "tanggal": hari(2)}
    x = await klien.put(f"/api/sales-orders/{so['id']}/rencana-kirim", headers=d["h_sales"], json={"versi": (await so_kini(db, so["id"])).get("rencana_versi", 0), "rencana": [isi], "alasan": "Toko minta mundur"})
    assert x.status_code == 200, x.text
    r, = await kiriman(klien, d, so["id"])
    x = await kirim(klien, d, f"/api/logistics/rencana/{so['id']}/{r['id']}/tetapkan", {"versi": r["versi"], "kurir": {"jenis": "ekspedisi", "ekspedisi_id": d["eks"], "layanan": "Kilat"}})
    assert x["kurir"]["layanan"] == "Kilat"


# ── buat pengiriman ─────────────────────────────────────────────────────────────────────────────────────────────────
async def test_layanan_tiap_surat_jalan_ikut_pilihan_sales_dan_diganti_dengan_alasan(klien, db, d):
    so1, k1 = await _siap(klien, db, d, "Layanan Satu")
    so2, k2 = await _siap(klien, db, d, "Layanan Dua", layanan="Kilat")
    # tidak menyebut layanan apa pun: tiap surat jalan memakai pilihan salesnya sendiri, dan tidak ada yang perlu dialaskan
    p = await buat_pengiriman(klien, d, [muat(k1), muat(k2)], ekspedisi_id=d["eks"], **{**KURIR, "alasan": ""})
    assert [m["layanan"] for m in p["muatan"]] == ["Reguler", "Kilat"]
    # layanan salah satunya diganti: beralasan, dan salesnya diberi tahu
    isi = [{**muat(k1), "id": p["muatan"][0]["id"], "versi": None, "layanan": "Kilat"}, {**muat(k2), "id": p["muatan"][1]["id"], "versi": None}]
    ubah = {"pid": p["id"], "versi": p["versi"], "ekspedisi_id": d["eks"], **KURIR}
    assert (await buat_pengiriman(klien, d, isi, **ubah, alasan="", status=400))["code"] == "ALASAN_WAJIB"
    assert (await buat_pengiriman(klien, d, [{**isi[0], "layanan": "Terbang"}, isi[1]], **ubah, status=400))["code"] == "LAYANAN_TIDAK_ADA"
    p = await buat_pengiriman(klien, d, isi, **ubah, alasan="Reguler sedang penuh")
    assert [m["layanan"] for m in p["muatan"]] == ["Kilat", "Kilat"]
    assert "Reguler sedang penuh" in str([x async for x in db.notifications.find({"recipient_user": d["sales"]["id"]}, {"_id": 0, "body": 1})])
    p = await tekan(klien, d, p["id"])
    assert [(x["service_level"], x["eta"]) for x in await antar(db, p["id"])] == [("Kilat", hari(1))] * 2 and p["status_label"] == "Dibawa kurir"
    # ekspedisinya diganti: layanan pilihan sales tidak berlaku lagi, dan alasannya wajib
    so3, k3 = await _siap(klien, db, d, "Ekspedisi Diganti")
    assert (await buat_pengiriman(klien, d, [muat(k3)], ekspedisi_id=d["lain"], **{**KURIR, "alasan": ""}, status=400))["code"] == "ALASAN_WAJIB"
    p = await buat_pengiriman(klien, d, [{**muat(k3), "layanan": "Darat"}], ekspedisi_id=d["lain"], **KURIR, alasan="Ekspedisi pilihan tutup")
    assert p["muatan"][0]["layanan"] == "Darat" and (await so_kini(db, so3["id"]))["rencana_kirim"][0]["kurir"]["layanan"] == "Darat"


async def test_naik_truk_sendiri_pelanggan_tidak_lagi_membayar_kurir(klien, db, d):
    so, k = await _siap(klien, db, d, "Jadi Armada", ditanggung="pelanggan_langsung")
    p = await buat_pengiriman(klien, d, [muat(k)], alasan="Sekalian truk kita ke sana", db=db)
    r = (await so_kini(db, so["id"]))["rencana_kirim"][0]
    assert p["mode"] == "own_fleet" and r["ongkir"]["ditanggung"] == "kn" and r["kurir"]["jenis"] == "armada"
    kabar = [x["body"] async for x in db.notifications.find({"recipient_user": d["sales"]["id"], "title": {"$regex": so["number"]}}, {"_id": 0, "body": 1})]
    assert any("Ditanggung perusahaan" in x for x in kabar), kabar


# ── resi per surat jalan ────────────────────────────────────────────────────────────────────────────────────────────
async def test_resi_per_surat_jalan_satu_atau_sekaligus(klien, db, d):
    so1, k1 = await _siap(klien, db, d, "Resi Satu")
    so2, k2 = await _siap(klien, db, d, "Resi Dua", layanan="Kilat")
    p = await _diserahkan(klien, db, d, k1, k2)
    a, b = await antar(db, p["id"])
    assert not a["tracking_no"] and not b["tracking_no"]
    x = await kirim(klien, d, f"{KE}/resi", {"isian": [{"id": a["id"], "resi": "  CONTOH-778812 ", "dilihat": ""}]})
    assert x["tersimpan"] == [a["id"]] and x["gagal"] == []
    # yang sudah terisi tidak tertimpa layar yang masih kosong; yang lain di kiriman yang sama tetap tersimpan
    x = await kirim(klien, d, f"{KE}/resi", {"isian": [{"id": a["id"], "resi": "SALAH", "dilihat": ""}, {"id": b["id"], "resi": "CONTOH-2", "dilihat": ""}]})
    assert x["tersimpan"] == [b["id"]] and x["gagal"][0]["id"] == a["id"] and "CONTOH-778812" in x["gagal"][0]["pesan"]
    assert [y["tracking_no"] for y in await antar(db, p["id"])] == ["CONTOH-778812", "CONTOH-2"]
    await kirim(klien, d, f"{KE}/resi", {"isian": [{"id": a["id"], "resi": "CONTOH-778813", "dilihat": "CONTOH-778812"}]})      # dibetulkan
    baris = {m["order_id"]: m["surat_jalan"][0]["kirim"] for m in (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"])).json()["muatan"]}
    assert baris[so1["id"]]["tracking_no"] == "CONTOH-778813" and baris[so2["id"]]["tracking_no"] == "CONTOH-2"
    r = await klien.get("/api/logistics/perjalanan", headers=d["h_log"], params={"q": "CONTOH-778813"})
    assert [x["id"] for x in r.json()["items"]] == [p["id"]], "dicari dari resi surat jalannya"
    # hak: yang memegang izin atur pengiriman
    for h in (d["h_sales"], d["h_sopir"]):
        await kirim(klien, d, f"{KE}/resi", {"isian": [{"id": a["id"], "resi": "X", "dilihat": "CONTOH-778813"}]}, h=h, status=403)
    # pintu lama ditutup
    r = await klien.patch(f"/api/logistics/deliveries/{a['id']}", headers=d["h_log"], json={"tracking_no": "LEWAT-PINTU-LAMA"})
    assert r.status_code == 400 and "resi" in r.text.lower(), r.text
    assert (await antar(db, p["id"]))[0]["tracking_no"] == "CONTOH-778813"


# ── sampai ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_ditandai_sampai_tanpa_foto_beberapa_sekaligus(klien, db, d):
    so1, k1 = await _siap(klien, db, d, "Sampai Satu")
    so2, k2 = await _siap(klien, db, d, "Sampai Dua")
    p = await _diserahkan(klien, db, d, k1, k2)
    await _mundur(db, p["id"], 3)
    ids = [x["id"] for x in await antar(db, p["id"])]
    # lewat pintu armada ditolak: di sana wajib foto dan nama penerima
    r = await klien.post(f"/api/logistics/deliveries/{ids[0]}/transition", headers=d["h_log"], json={"to": "delivered", "receiver_name": "Bu Ani"})
    assert r.status_code == 409 and "Tandai sampai" in r.text, r.text
    await kirim(klien, d, f"{KE}/sampai", {"ids": ids, "tanggal": hari(0)}, h=d["h_sales"], status=403)
    x = await kirim(klien, d, f"{KE}/sampai", {"ids": ids, "tanggal": hari(-9)})
    assert x["tersimpan"] == [] and "sebelum" in x["gagal"][0]["pesan"], x
    x = await kirim(klien, d, f"{KE}/sampai", {"ids": ids, "tanggal": hari(1)})
    assert x["tersimpan"] == [] and len(x["gagal"]) == 2
    x = await kirim(klien, d, f"{KE}/sampai", {"ids": ids, "tanggal": hari(-1)})
    assert x == {"tersimpan": ids, "gagal": []}
    for y in await antar(db, p["id"]):
        assert y["status"] == "delivered" and y["pod"]["received_at"][:10] == hari(-1) and y["pod"]["receiver_name"] == "" and y["photos"] == []
    assert (await so_kini(db, so1["id"]))["status"] == "done" and (await db.perjalanan_kirim.find_one({"id": p["id"]}))["status"] == "selesai"
    x = await kirim(klien, d, f"{KE}/sampai", {"ids": ids, "tanggal": hari(0)})      # ditekan lagi, atau orang kedua
    assert x == {"tersimpan": ids, "gagal": []} and (await antar(db, p["id"]))[0]["pod"]["received_at"][:10] == hari(-1)


async def test_sampainya_ekspedisi_terbaca_di_posisi_pesanan(klien, db, d):
    """Satu pesanan, dua serahan ke kurir. "Di jalan" dan "Sudah diterima" di rincian pesanan (C6) mengikuti tanda sampai, tanpa hitungan sendiri di sini."""
    so, k = await _siap(klien, db, d, "Posisi Ekspedisi", (50, 51))
    rolls = [r["roll_id"] for r in sorted(k["rolls"], key=lambda r: r["panjang"])]

    async def posisi():
        r = await klien.get(f"/api/sales-orders/{so['id']}/rencana-kirim", headers=d["h_log"])
        return {b["kunci"]: (b["roll"], [j["qty"] for j in b["jumlah"]]) for b in r.json()["posisi"]["bagian"]}
    p1 = await _diserahkan(klien, db, d, muat(k, rolls[:1]))
    assert await posisi() == {"jalan": (1, [50]), "dimuat": (1, [51])}
    p2 = await _diserahkan(klien, db, d, *(await siap(klien, d, so)))
    a, b = (await antar(db, p1["id"]))[0], (await antar(db, p2["id"]))[0]
    assert await posisi() == {"jalan": (2, [101])}
    await kirim(klien, d, f"{KE}/sampai", {"ids": [a["id"]], "tanggal": hari(0)})
    assert await posisi() == {"diterima": (1, [50]), "jalan": (1, [51])} and (await so_kini(db, so["id"]))["status"] == "shipped"
    m, = (await klien.get(f"/api/logistics/perjalanan/{p2['id']}", headers=d["h_log"])).json()["muatan"]
    assert {x["kunci"] for x in m["posisi"]["bagian"]} == {"diterima", "jalan"}, "rincian pengirimannya membaca angka yang sama"
    await kirim(klien, d, f"{KE}/sampai", {"ids": [b["id"]], "tanggal": hari(0)})
    assert await posisi() == {"diterima": (2, [101])} and (await so_kini(db, so["id"]))["status"] == "done"


async def test_armada_sendiri_tetap_wajib_foto_dan_nama_penerima(klien, db, d):
    so, k = await _siap(klien, db, d, "Armada Tetap", jenis="armada")
    p = await tekan(klien, d, (await buat_pengiriman(klien, d, [muat(k)], alasan="", db=db))["id"])
    a, = await antar(db, p["id"])
    x = await kirim(klien, d, f"{KE}/sampai", {"ids": [a["id"]], "tanggal": hari(0)})
    assert x["tersimpan"] == [] and "armada sendiri" in x["gagal"][0]["pesan"].lower()
    r = await klien.post(f"/api/logistics/deliveries/{a['id']}/transition", headers=d["h_log"], json={"to": "delivered", "receiver_name": "Bu Ani"})
    assert r.status_code == 400 and "FOTO" in r.text
    x = await kirim(klien, d, f"{KE}/resi", {"isian": [{"id": a["id"], "resi": "X-1", "dilihat": ""}]})
    assert x["tersimpan"] == [] and (await antar(db, p["id"]))[0]["tracking_no"] == ""


# ── tiga penanggung ongkir ──────────────────────────────────────────────────────────────────────────────────────────
async def test_pelanggan_bayar_langsung_tidak_dicatat_dan_tidak_ditagih(klien, db, d):
    """Rp 90.000 untuk serahan tiga surat jalan 50, 50, dan 50 meter: yang satu dibayar pelanggan ke kurir, jadi kita mencatat dua yang lain, 45.000 masing-masing."""
    kita, k1 = await _siap(klien, db, d, "Ongkir Kita")
    talang, k2 = await _siap(klien, db, d, "Ongkir Talangi", ditanggung="pelanggan")
    langsung, k3 = await _siap(klien, db, d, "Ongkir Langsung", ditanggung="pelanggan_langsung")
    p = await _diserahkan(klien, db, d, k1, k2, k3)
    r = (await klien.get(f"{OK}/rancang", headers=d["h_log"], params={"jenis": "perjalanan", "sumber_id": p["id"], "amount": 90000})).json()
    assert {x["order_id"]: (x["ditanggung"], x["amount"]) for x in r["baris"]} == {
        kita["id"]: ("kn", 45000), talang["id"]: ("pelanggan", 45000), langsung["id"]: ("pelanggan_langsung", 0)}
    # nominal pada kiriman yang dibayar langsung ditolak
    bagi = [{"id": x["id"], "amount": 30000, "ditanggung": x["ditanggung"]} for x in r["baris"]]
    assert (await catat(klien, d, p, 90000, status=400, bagi=bagi))["detail"]["code"] == "ONGKIR_LANGSUNG"
    assert p["ongkir"] == "belum"
    c, = await catat(klien, d, p, 90000, bagi=[{**b, "amount": 45000 if b["ditanggung"] != "pelanggan_langsung" else 0} for b in bagi])
    assert c["amount"] == 90000 and {x["order_id"]: x["amount"] for x in c["rincian"]} == {kita["id"]: 45000, talang["id"]: 45000}
    assert (c["ditanggung_kn"], c["ditanggung_pelanggan"]) == (45000, 45000)
    assert {x["id"] for x in await catat(klien, d, p, 90000)} == {c["id"]}, "dibagi server: isinya sama, tidak ada catatan kedua"
    assert (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"])).json()["ongkir"] == "tercatat"
    from services import ongkir_service
    biaya = await ongkir_service.per_pesanan([kita["id"], talang["id"], langsung["id"]])
    assert biaya == {kita["id"]: {"ongkir": 45000, "belum_ditagih": 0}, talang["id"]: {"ongkir": 45000, "belum_ditagih": 45000}}
    await atur("sales.ongkir_tagih_aktif", True)
    try:
        x = await klien.post(f"{OK}/{c['id']}/tagih", headers=d["adm"], json={"baris_id": next(b["id"] for b in r["baris"] if b["order_id"] == langsung["id"])})
        assert x.status_code == 404 and not await db.credit_notes.find_one({"order_id": langsung["id"]}), x.text
    finally:
        await atur("sales.ongkir_tagih_aktif", False)


async def test_semua_dibayar_langsung_tidak_ada_yang_dicatat_kecuali_ternyata_kita_yang_membayar(klien, db, d):
    so, k = await _siap(klien, db, d, "Langsung Semua", ditanggung="pelanggan_langsung")
    p = await _diserahkan(klien, db, d, k)
    assert (await catat(klien, d, p, 40000, status=409))["detail"]["code"] == "ONGKIR_LANGSUNG" and p["ongkir"] == "langsung"
    assert await db.biaya_kirim.count_documents({"sumber.id": p["id"]}) == 0
    b, = (await klien.get(f"{OK}/rancang", headers=d["h_log"], params={"jenis": "perjalanan", "sumber_id": p["id"]})).json()["baris"]
    c, = await catat(klien, d, p, 40000, bagi=[{"id": b["id"], "amount": 40000, "ditanggung": "kn"}])      # tokonya menolak membayar, jadi kita yang bayar
    assert c["amount"] == 40000 and c["rincian"][0]["ditanggung"] == "kn"


async def test_surat_jalan_menulis_ongkir_dibayar_penerima(klien, db, d):
    from services import pdf_resolvers as pr
    for nama, siapa, tertulis in (("Cetak Langsung", "pelanggan_langsung", True), ("Cetak Kita", "kn", False)):
        so, k = await _siap(klien, db, d, nama, ditanggung=siapa)
        p = await buat_pengiriman(klien, d, [muat(k)], ekspedisi_id=d["eks"], **{**KURIR, "alasan": ""})
        siap_ = await pr.resolve_surat_siap(await pr._surat_siap(p["muatan"][0]["id"]), db)
        p = await tekan(klien, d, p["id"])
        jadi = await pr.resolve_shipment((await sj(db, so["id"]))[0], db)
        for x in (siap_, jadi):
            ongkir = next((m["value"] for m in x["meta"] if m["label"] == "Ongkos kirim"), "")
            assert (ongkir == "Dibayar penerima ke ekspedisi") is tertulis, x["meta"]
            assert "Reguler" in next(m["value"] for m in x["meta"] if m["label"] == "Kendaraan / Pengangkut")
        a, = await antar(db, p["id"])
        await kirim(klien, d, f"{KE}/resi", {"isian": [{"id": a["id"], "resi": f"R-{siapa}", "dilihat": ""}]})
        rekap = await pr.resolve_trip_recap(await db.perjalanan_kirim.find_one({"id": p["id"]}, {"_id": 0}), db)
        assert [(x["layanan"], x["resi"]) for x in rekap["items"]] == [("Reguler", f"R-{siapa}")] and any(k["label"] == "No. Resi" for k in rekap["columns"])


async def test_isian_biaya_kirim_lama_ditutup(klien, db, d):
    """Riwayat membaca biayanya dari catatan ongkir (`per_pengiriman`); jawaban layarnya sendiri diuji di MongoDB asli."""
    from services import ongkir_service
    so, k = await _siap(klien, db, d, "Biaya Lama")
    p = await _diserahkan(klien, db, d, k)
    a, = await antar(db, p["id"])
    r = await klien.patch(f"/api/logistics/deliveries/{a['id']}", headers=d["h_log"], json={"shipping_cost": 12345})
    assert r.status_code == 400 and "Catat ongkir" in r.text, r.text
    await catat(klien, d, p, 77000)
    assert await ongkir_service.per_pengiriman([a["id"]]) == {a["id"]: 77000}


# ── tidak lancar ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_gagal_lalu_kirim_ulang_mendapat_resi_sendiri(klien, db, d):
    so, k = await _siap(klien, db, d, "Gagal Ekspedisi")
    p = await _diserahkan(klien, db, d, k)
    a, = await antar(db, p["id"])
    await kirim(klien, d, f"{KE}/resi", {"isian": [{"id": a["id"], "resi": "PERTAMA", "dilihat": ""}]})
    x = await klien.post(f"/api/logistics/deliveries/{a['id']}/transition", headers=d["h_log"], json={"to": "failed", "reason": "Toko tutup lama"})
    assert x.status_code == 200, x.text
    r, = await kiriman(klien, d, so["id"])
    p2 = await buat_pengiriman(klien, d, [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"], "layanan": "Kilat"}], ekspedisi_id=d["eks"], **KURIR, alasan="Kirim ulang, dipercepat")
    await tekan(klien, d, p2["id"])
    b, = await antar(db, p2["id"])
    assert b["mengulang"]["id"] == a["id"] and not b["tracking_no"] and b["service_level"] == "Kilat" and (await antar(db, p["id"]))[0]["tracking_no"] == "PERTAMA"
    x = await kirim(klien, d, f"{KE}/resi", {"isian": [{"id": a["id"], "resi": "KE-YANG-LAMA", "dilihat": "PERTAMA"}, {"id": b["id"], "resi": "KEDUA", "dilihat": ""}]})
    assert x["tersimpan"] == [b["id"]] and p2["number"] in x["gagal"][0]["pesan"]
    assert len(await sj(db, so["id"])) == 1


async def test_surat_jalan_dibatalkan_tidak_menerima_resi_dan_tidak_diingatkan(klien, db, d):
    so, k = await _siap(klien, db, d, "Batal Ekspedisi")
    p = await _diserahkan(klien, db, d, k)
    a, = await antar(db, p["id"])
    await klien.post(f"/api/logistics/deliveries/{a['id']}/transition", headers=d["h_log"], json={"to": "failed", "reason": "Alamat salah"})
    await kirim(klien, d, f"/api/logistics/surat-jalan/{(await sj(db, so['id']))[0]['id']}/batal", {"alasan": "Barang kembali ke gudang"})
    x = await kirim(klien, d, f"{KE}/resi", {"isian": [{"id": a["id"], "resi": "TELAT", "dilihat": ""}]})
    assert x["tersimpan"] == [] and "dibatalkan" in x["gagal"][0]["pesan"]
    assert a["id"] not in [r["id"] for r in (await lihat(klien, d, page_size=100))["items"]]


# ── daftar dan pengingat ────────────────────────────────────────────────────────────────────────────────────────────
async def test_daftar_dan_pengingat_menurut_hari_tiap_pt(klien, db, d):
    from services import kirim_ekspedisi as ke
    so1, k1 = await _siap(klien, db, d, "Ingat Reguler")                                         # perkiraan 2 sampai 3 hari
    so2, k2 = await _siap(klien, db, d, "Ingat Kanda", gudang="knitting", ent=KANDA, layanan="Kilat", ditanggung="pelanggan_langsung")
    p1, p2 = await _diserahkan(klien, db, d, k1), await _diserahkan(klien, db, d, k2)
    (a,), (b,) = await antar(db, p1["id"]), await antar(db, p2["id"])
    ids = {a["id"], b["id"]}

    async def isi(kelompok):
        return {x["id"]: x for x in (await lihat(klien, d, kelompok=kelompok, page_size=100))["items"] if x["id"] in ids}

    async def kabar():
        await ke.job_pengingat()
        return [x["body"] async for x in db.notifications.find({"type": "ekspedisi_belum_lengkap", "recipient_user": d["log"]["id"]}, {"_id": 0, "body": 1})]
    assert set(await isi("resi")) == ids and not await isi("telat") and not any(a["shipment_nos"][0] in x for x in await kabar()), "baru hari ini: belum diingatkan"
    await _mundur(db, p1["id"], 3)
    await _mundur(db, p2["id"], 3)
    x = await isi("resi")
    assert x[a["id"]]["perkiraan_sampai"] == hari(0) and set(await isi("telat")) == {b["id"]}, "Kilat 1 hari sudah lewat, Reguler 3 hari jatuh hari ini"
    k = await kabar()
    assert any(a["shipment_nos"][0] in y and "resi" in y.lower() for y in k) and any(b["shipment_nos"][0] in y and "sampai" in y.lower() for y in k), k
    n = len(k)
    assert len(await kabar()) == n, "satu kali sehari"
    # 8 hari: biaya yang belum diisi ikut diingatkan, kecuali yang dibayar pelanggan langsung
    await _mundur(db, p1["id"], 8)
    await _mundur(db, p2["id"], 8)
    assert set(await isi("biaya")) == {a["id"]}
    await catat(klien, d, p1, 55000)
    assert not await isi("biaya")
    # lamanya pengaturan tiap PT: 0 = tidak diingatkan
    await atur("logistik.ingatkan_resi_hari", 0)
    await db.notifications.delete_many({"type": "ekspedisi_belum_lengkap"})
    try:
        k = await kabar()
        assert not any("resi" in y.lower() and a["shipment_nos"][0] in y for y in k) and any(b["shipment_nos"][0] in y and "resi" in y.lower() for y in k), k
    finally:
        await atur("logistik.ingatkan_resi_hari", 1)
    # pagar: gudang dan PT penekannya
    semua = await lihat(klien, d, page_size=100)
    assert ids <= {x["id"] for x in semua["items"]} and semua["counts"]["resi"] >= 2
    assert (await klien.get(KE, headers=d["h_sopir"])).status_code == 403
