"""PP-03 — satu truk, satu daftar roll, satu surat jalan (keputusan A08).

Roll di surat jalan sama persis dengan roll yang dimuat ke truk itu; truk lain tidak ikut terbit; satu barang belum boleh jalan → tidak
ada satu roll pun yang keluar. Dua orang bersamaan, server mati di MongoDB asli: `scripts/uji_mati/kirim_transit.py`."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import ambil_semua, barang, hari, pesan, pilih_roll, sj, so_kini, tugas

pytestmark = pytest.mark.anyio
IZIN = "Alat baca label sedang rusak"


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("truk"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin, gerbang=False)


def _roll(s):
    return {x["roll_id"] for x in s["rolls"]}


async def _truk(klien, d, so, r, a, *jumlah, tgl=()):
    """Kiriman `r` dibagi ke beberapa truk menurut jumlahnya. → id perjalanannya."""
    out = []
    for i, q in enumerate(jumlah):
        r = next(x for x in await pk.kiriman(klien, d, so["id"]) if x["id"] == r["id"])
        p = await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": a, "qty": q}], **({"tanggal": tgl[i]} if tgl else {}))
        out.append(p["id"])
    return out


async def _tiga_truk(klien, db, d, nama="Rayon Tiga Truk"):
    """Satu pesanan 12 roll yang panjangnya berbeda-beda, dibagi tiga truk; semua rollnya sudah diambil."""
    a = await barang(db, d, nama, rol=[40 + i for i in range(12)])
    so = await pesan(klien, db, d, [(a, sum(40 + i for i in range(12)))])
    r, = await pk.kiriman(klien, d, so["id"])
    truk = await _truk(klien, d, so, r, a, 180, 180, 186, tgl=(hari(0), hari(0), hari(1)))
    await ambil_semua(klien, db, d, so["id"])
    rolls = [x["id"] async for x in db.inventory_rolls.find({"product_id": a}).sort("length_remaining", 1)]
    return a, so, truk, rolls


async def test_tiga_truk_roll_surat_jalan_sama_dengan_yang_dimuat(klien, db, d):
    a, so, (t1, t2, t3), rolls = await _tiga_truk(klien, db, d)
    # belum ada yang memilih: sistem tidak menebak, dan truk mana pun belum bisa terbit
    lihat = await pk.layar_muat(klien, d, so["id"], pj=t1)
    assert (lihat["sumber"], lihat["rolls"], len(lihat["calon"])) == ("belum_dipilih", [], 12) and [x["perjalanan_id"] for x in lihat["truk"]] == [t1, t2, t3]
    x = await pk.berangkatkan(klien, d, t1)
    assert x.status_code == 409 and "belum ada barang yang dimuat" in x.text, x.text
    satu, dua, tiga = [rolls[i] for i in (0, 5, 7, 2)], [rolls[i] for i in (1, 4, 6, 8)], [rolls[i] for i in (3, 9, 10, 11)]
    nomor = {x["id"]: x["roll_no"] async for x in db.inventory_rolls.find({"product_id": a})}
    h = await pilih_roll(klien, d, so["id"], t1, tambah=[nomor[i] for i in satu], cara="pindai")
    assert sorted(h["ditambah"]) == sorted(nomor[i] for i in satu) and h["ditolak"] == []
    # roll yang sudah di truk 1 ditolak di truk 2, dan disebut truknya
    h = await pilih_roll(klien, d, so["id"], t2, tambah=[nomor[satu[0]], *(nomor[i] for i in dua), "R-TIDAK-ADA"])
    assert sorted(h["ditambah"]) == sorted(nomor[i] for i in dua)
    assert len(h["ditolak"]) == 2 and "sudah di truk" in h["ditolak"][0]["sebab"] and "tidak dikenal" in h["ditolak"][1]["sebab"]
    x = await pk.kirim_muatan(klien, d, so["id"], pj=t1)
    assert x.status_code == 200, x.text
    s1, = await sj(db, so["id"])
    assert (_roll(s1), s1["perjalanan_id"], s1["qty"]) == (set(satu), t1, 40 + 45 + 47 + 42), "truk 2 dan truk besok tidak ikut terbit"
    k, = await pk.siap_dimuat(klien, d, so["id"])
    assert {x["roll_id"] for x in k["rolls"]} == set(tiga), "yang belum naik truk mana pun"
    x = await pk.isi_pengiriman(klien, d, t3, roll={so["id"]: [*tiga, dua[0]]})
    assert x.status_code == 409 and x.json()["detail"]["code"] == "SUDAH_DIMUAT", x.text
    assert (await pk.kirim_muatan(klien, d, so["id"], pj=t3, roll_ids=tiga)).status_code == 200
    assert (await pk.kirim_muatan(klien, d, so["id"], pj=t2)).status_code == 200
    per = {s["perjalanan_id"]: s for s in await sj(db, so["id"])}
    assert {k: _roll(v) for k, v in per.items()} == {t1: set(satu), t2: set(dua), t3: set(tiga)}
    assert len({s["shipment_no"] for s in per.values()}) == 3 and (await so_kini(db, so["id"]))["status"] == "shipped"
    keluar = {m["roll_id"] async for m in db.inventory_movements.find({"source_document": so["id"], "movement_type": "outbound_ship"})}
    assert keluar == set(rolls)
    # cetakan surat jalan dan daftar kemasannya memuat roll yang sama
    from services.pdf_resolvers import resolve_shipment
    cetak = await resolve_shipment(per[t2], db)
    assert {x["roll"] for lampiran in cetak["appendix"] for x in lampiran["items"]} == {nomor[i] for i in dua}


async def test_isi_truk_dipilih_gudang_lalu_berangkat(klien, db, d):
    """Rollnya dipilih atau dipindai gudang ke truk yang direncanakan logistik: nomor suratnya lahir saat itu juga berangkat."""
    a, so, (t1, t2, t3), rolls = await _tiga_truk(klien, db, d, "Rayon Perjalanan")
    x = await pk.berangkatkan(klien, d, t1)
    assert x.status_code == 409 and await sj(db, so["id"]) == [], x.text
    await pilih_roll(klien, d, so["id"], t1, tambah=rolls[:4])
    await db.perjalanan_kirim.update_one({"id": t1}, {"$set": {"photos": [{"id": "f1", "kind": "load", "filename": "a.jpg", "at": "2026-01-01", "by": "uji", "path": "x"}]}})
    x = await pk.berangkatkan(klien, d, t1)
    assert x.status_code == 200 and {n for s in await sj(db, so["id"]) for n in _roll(s)} == set(rolls[:4]), x.text
    k, = await pk.siap_dimuat(klien, d, so["id"])
    assert len(k["rolls"]) == 8 and x.json()["perjalanan"]["status"] == "berangkat"


async def test_roll_yang_diambil_rekan_tidak_ikut(klien, db, d):
    """PG-979 — layar menulis 2 roll; rekan mengambil roll lain sebelum permintaannya sampai: surat jalannya tetap 2 roll."""
    a = await barang(db, d, "Katun Rekan", rol=(50, 40, 30))
    so = await pesan(klien, db, d, [(a, 120)])
    t, = await tugas(db, so["id"])
    rolls = [x["id"] async for x in db.inventory_rolls.find({"product_id": a}).sort("length_remaining", -1)]
    for i in rolls[:2]:
        assert (await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": i})).status_code == 200
    r, = await pk.kiriman(klien, d, so["id"])
    p = await pk.susun_truk(klien, d, so["id"], r)
    lihat = await pk.layar_muat(klien, d, so["id"], pj=p["id"])
    assert (await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": rolls[2]})).status_code == 200
    x = await pk.kirim_muatan(klien, d, so["id"], pj=p["id"], roll_ids=[z["id"] for z in lihat["rolls"]])
    assert x.status_code == 200, x.text
    s, = await sj(db, so["id"])
    k, = await pk.siap_dimuat(klien, d, so["id"])
    assert _roll(s) == set(rolls[:2]) and [z["roll_id"] for z in k["rolls"]] == [rolls[2]], "yang tertinggal tetap siap dimuat"
    assert (await db.inventory_rolls.find_one({"id": rolls[2]}))["status"] in ("reserved", "committed")
    # satu truk satu surat jalan: yang tertinggal tidak menyusul dengan nomor kedua
    x = await pk.kirim_muatan(klien, d, so["id"], pj=p["id"], roll_ids=[rolls[2]])
    assert x.status_code == 409 and x.json()["detail"]["code"] == "SUDAH_BERANGKAT", x.text


async def test_daftar_yang_berubah_diminta_diperiksa_lagi(klien, db, d):
    a, so, (t1, t2, t3), rolls = await _tiga_truk(klien, db, d, "Rayon Berubah")
    await pilih_roll(klien, d, so["id"], t1, tambah=rolls[:3])
    await pilih_roll(klien, d, so["id"], t1, tambah=[rolls[3]], h=d["h_log"])      # rekan menambah satu roll
    x = await pk.berangkatkan(klien, d, t1, roll_ids=rolls[:3])
    assert x.status_code == 409 and x.json()["detail"]["code"] == "DAFTAR_BERUBAH" and "baru ditambah" in x.text, x.text
    await pilih_roll(klien, d, so["id"], t1, lepas=[rolls[0]])
    x = await pk.berangkatkan(klien, d, t1, roll_ids=rolls[:4])
    assert x.status_code == 409 and "tidak lagi di sini" in x.text, x.text
    assert await sj(db, so["id"]) == []


async def test_jatah_truk_menjadi_pengaman(klien, db, d):
    a, so, (t1, t2, t3), rolls = await _tiga_truk(klien, db, d, "Rayon Jatah")
    x = await pilih_roll(klien, d, so["id"], t1, tambah=rolls[:6], status=409)      # 40..45 = 255, jatahnya 180
    assert x["detail"]["code"] == "LEBIH_JATAH", x
    assert (await pk.layar_muat(klien, d, so["id"], pj=t1))["rolls"] == []
    x = await pilih_roll(klien, d, so["id"], t1, semua=True, status=409)
    assert x["detail"]["code"] == "LEBIH_JATAH", x
    await pilih_roll(klien, d, so["id"], t1, tambah=rolls[8:12])      # 48+49+50+51 = 198: lewat 18, kurang dari satu roll
    assert len((await pk.layar_muat(klien, d, so["id"], pj=t1))["rolls"]) == 4


async def test_satu_barang_belum_boleh_jalan_tidak_ada_yang_keluar(klien, db, d):
    """PG-981 — potongan belum dicek labelnya: dulu barang lain sudah telanjur keluar dan dibukukan."""
    from services import gl_service as gl
    a, b = await barang(db, d, "Katun Utuh"), await barang(db, d, "Katun Potong", rol=(30,))
    so = await pesan(klien, db, d, [(a, 100), (b, 30)])
    await ambil_semua(klien, db, d, so["id"])
    anak = await db.inventory_rolls.find_one({"product_id": b})
    await db.inventory_rolls.update_one({"id": anak["id"]}, {"$set": {"cut": {"identity_verified": False}}})      # FIXTURE: hasil potong HP yang labelnya belum dicek
    r, = await pk.kiriman(klien, d, so["id"])
    p = await pk.susun_truk(klien, d, so["id"], r)
    # layar kesiapan menyebut sebab yang sama
    siap = (await klien.post("/api/logistics/trip/check", headers=d["h_log"], json={"kiriman": [{"order_id": so["id"], "rencana_id": r["id"], "perjalanan_id": p["id"]}]})).json()
    assert not siap["ready"] and "belum dicek labelnya" in siap["rows"][0]["reason"], siap
    x = await pk.kirim_muatan(klien, d, so["id"], pj=p["id"])
    assert x.status_code == 409 and "belum dicek labelnya" in x.text, x.text
    assert await sj(db, so["id"]) == [] and await db.inventory_movements.count_documents({"source_document": so["id"], "movement_type": "outbound_ship"}) == 0
    assert await db.inventory_rolls.count_documents({"product_id": {"$in": [a, b]}, "status": "in_transit_sales"}) == 0
    assert (await gl.order_revenue_recognized(so["id"]))["revenue"] == 0
    assert await db.niat_transaksi.count_documents({"jenis": "terbit_sj", "isi.order_ids": so["id"], "gl_status": {"$in": ["pending", "failed"]}}) == 0
    # sesudah dibereskan: satu nomor, dua barang
    await db.inventory_rolls.update_one({"id": anak["id"]}, {"$set": {"cut.identity_verified": True}})
    assert (await pk.kirim_muatan(klien, d, so["id"], pj=p["id"])).status_code == 200
    assert len(await sj(db, so["id"])) == 2 and len({s["shipment_no"] for s in await sj(db, so["id"])}) == 1


async def test_roll_berubah_di_tengah_semuanya_kembali(klien, db, d, monkeypatch):
    """Roll barang kedua diambil proses lain tepat saat rollnya digerakkan: roll barang pertama kembali ke status semula."""
    from services import roll_service as rs
    a, b = await barang(db, d, "Balik A"), await barang(db, d, "Balik B")
    so = await pesan(klien, db, d, [(a, 100), (b, 100)])
    await ambil_semua(klien, db, d, so["id"])
    sebelum = {r["id"]: r["status"] async for r in db.inventory_rolls.find({"product_id": {"$in": [a, b]}})}
    korban = await db.inventory_rolls.find_one({"product_id": b})
    asli = rs._berangkatkan

    async def sela(oid, plan):
        await db.inventory_rolls.update_one({"id": korban["id"]}, {"$set": {"tahanan_rev": "orang-lain"}})
        return await asli(oid, plan)
    monkeypatch.setattr(rs, "_berangkatkan", sela)
    x = await pk.kirim_muatan(klien, d, so["id"])
    assert x.status_code == 409 and korban["roll_no"] in x.text, x.text
    assert {r["id"]: r["status"] async for r in db.inventory_rolls.find({"product_id": {"$in": [a, b]}})} == sebelum
    assert await sj(db, so["id"]) == [] and await db.niat_transaksi.count_documents({"jenis": "terbit_sj", "isi.order_ids": so["id"], "gl_status": {"$in": ["pending", "failed"]}}) == 0


async def test_tiap_kiriman_punya_pengirimannya_sendiri(klien, db, d):
    """Diantar truk kita, dibawa kurir pelanggan, dan diambil sendiri (boleh dua kali, satu roll sekali ambil): masing-masing pengirimannya."""
    a, b, c = [await barang(db, d, f"Katun {x}") for x in "ABC"]
    so = await pesan(klien, db, d, [(a, 50), (b, 50), (c, 100)], rencana=[
        *pk.abc(d, a, b, c)[:2], {**pk.abc(d, a, b, c)[2], "baris": [{"line_id": c, "qty": 100}]}])
    await ambil_semua(klien, db, d, so["id"])
    ra, rb, rc = await pk.kiriman(klien, d, so["id"])
    roll = {p: [x["id"] async for x in db.inventory_rolls.find({"product_id": p, "reserved_ref.id": so["id"]})] for p in (a, b, c)}
    assert len(await pk.siap_dimuat(klien, d, so["id"])) == 3
    x = await pk.kirim_muatan(klien, d, so["id"], rid=ra["id"], roll_ids=roll[b])
    assert x.status_code == 409 and x.json()["detail"]["code"] == "ROLL_BERUBAH", x.text      # roll kiriman lain
    x = await pk.kirim_muatan(klien, d, so["id"], rid=rb["id"])      # dibawa kurir pelanggan: diserahkan dengan kode, tanpa truk kita
    assert x.status_code == 200 and x.json()["perjalanan"]["mode"] == "diambil", x.text
    for i in roll[c]:
        x = await pk.kirim_muatan(klien, d, so["id"], rid=rc["id"], roll_ids=[i])
        assert x.status_code == 200, x.text
    rows = [s for s in await sj(db, so["id"]) if s["product_id"] == c]
    assert [_roll(s) for s in rows] == [{i} for i in roll[c]] and len({s["shipment_no"] for s in rows}) == 2


async def test_dua_barang_dua_truk_tidak_perlu_dipilih(klien, db, d):
    """PG-1426 — Rayon naik truk 1, Hanami naik truk 2: tiap barang punya satu truk, dan HP menyebut truk yang benar."""
    a, b = await barang(db, d, "Rayon Dua"), await barang(db, d, "Hanami Dua")
    so = await pesan(klien, db, d, [(a, 100), (b, 100)])
    r, = await pk.kiriman(klien, d, so["id"])
    p1 = await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": a, "qty": 100}], vehicle_id=d["mobil"][0])
    r, = await pk.kiriman(klien, d, so["id"])
    p2 = await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": b, "qty": 100}], vehicle_id=d["mobil"][1])
    await ambil_semua(klien, db, d, so["id"])
    rows = (await klien.get("/api/wms/tasks", headers=d["h_gdg"], params={"jenis": "keluar", "cari": so["number"]})).json()
    rows = [t for t in (rows if isinstance(rows, list) else rows["items"]) if t["order_id"] == so["id"]]
    per = {t["product_id"]: t for t in rows}
    assert [x["perjalanan_id"] for x in per[a]["truk"]] == [p1["id"]] and [x["perjalanan_id"] for x in per[b]["truk"]] == [p2["id"]]
    assert p1["vehicle_plate"] in per[a]["pengantar"] and p2["vehicle_plate"] in per[b]["pengantar"] and p2["vehicle_plate"] not in per[a]["pengantar"]
    for p, barang_ in ((p2, b), (p1, a)):
        assert (await pk.kirim_muatan(klien, d, so["id"], pj=p["id"])).status_code == 200
        s = next(x for x in await sj(db, so["id"]) if x["perjalanan_id"] == p["id"])
        assert s["product_id"] == barang_ and len(s["rolls"]) == 2


async def test_cek_muat_alat_satu_truk(klien, db, d):
    """PG-359 — alat pindai mengecek satu truk: yang terbaca menjadi daftar truknya, truk lain tidak tersentuh."""
    a, so, (t1, t2, t3), rolls = await _tiga_truk(klien, db, d, "Rayon Alat")
    dasar = f"/api/outbound/so/{so['id']}/loading-check"
    r = await klien.post(f"{dasar}/start", headers=d["h_gdg"], params={"warehouse_id": d["wid"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PILIH_TRUK", r.text
    s1 = (await klien.post(f"{dasar}/start", headers=d["h_gdg"], params={"warehouse_id": d["wid"], "perjalanan_id": t1})).json()
    assert s1["terbuka"] and len(s1["expected"]) == 12
    epc = {e["roll_id"]: e["epc"] for e in s1["expected"]}
    await db.rfid_verify_sessions.update_one({"id": s1["id"]}, {"$set": {"scanned_epcs": [epc[i] for i in rolls[:4]], "proof_epcs": [epc[i] for i in rolls[:4]], "scan_sources": ["device"]}})
    # cek truk 1 yang masih berjalan tidak menahan truk 2
    await pilih_roll(klien, d, so["id"], t2, tambah=rolls[4:8])
    assert (await pk.kirim_muatan(klien, d, so["id"], pj=t2)).status_code == 200
    x = await pk.berangkatkan(klien, d, t1)
    assert x.status_code == 409 and x.json()["detail"]["code"] == "ISI_KOSONG", "ceknya belum selesai, jadi isi truknya belum ada"
    h = (await klien.post(f"/api/outbound/loading-check/{s1['id']}/complete", headers=d["h_gdg"])).json()
    assert h["result"] == "clean" and len(h["tidak_dimuat"]) == 4, h
    lihat = await pk.layar_muat(klien, d, so["id"], pj=t1)
    assert lihat["sumber"] == "dipilih" and {x["id"] for x in lihat["rolls"]} == set(rolls[:4]) and lihat["last_result"]["result"] == "clean"
    assert (await pk.layar_muat(klien, d, so["id"], pj=t3))["last_result"] is None, "hasil truk 1 bukan hasil truk 3"
    assert (await pk.kirim_muatan(klien, d, so["id"], pj=t1)).status_code == 200
    # gerbang membaca hasil per kiriman: roll truk 1 tetap terhitung sudah dicek walau truk lain dicek sesudahnya
    so_ = await so_kini(db, so["id"])
    from services.loading_check_service import hasil_muat
    assert {m["roll_id"] for m in hasil_muat(so_, d["wid"])["manifest"]} >= set(rolls[:4])


async def test_bacaan_truk_sebelah_ketahuan_dari_jatahnya(klien, db, d):
    a, so, (t1, t2, t3), rolls = await _tiga_truk(klien, db, d, "Rayon Nyasar")
    dasar = f"/api/outbound/so/{so['id']}/loading-check"
    s1 = (await klien.post(f"{dasar}/start", headers=d["h_gdg"], params={"warehouse_id": d["wid"], "perjalanan_id": t1})).json()
    semua = [e["epc"] for e in s1["expected"]]
    await db.rfid_verify_sessions.update_one({"id": s1["id"]}, {"$set": {"scanned_epcs": semua, "proof_epcs": semua, "scan_sources": ["device"]}})
    h = (await klien.post(f"/api/outbound/loading-check/{s1['id']}/complete", headers=d["h_gdg"])).json()
    assert h["result"] == "with_issues" and "dijatah" in h["lebih_jatah"], h
    x = await pk.kirim_muatan(klien, d, so["id"], pj=t1, roll_ids=rolls[:4])
    assert x.status_code == 409 and "dijatah" in x.text, x.text
    assert await sj(db, so["id"]) == []


async def test_dua_petugas_menekan_cek_bersamaan(klien, db, d):
    """PG-986 — yang kedua masuk ke cek yang sama. Balapannya di MongoDB asli: `scripts/uji_mati/truk.py`."""
    a = await barang(db, d, "Katun Cek Kembar")
    so = await pesan(klien, db, d, [(a, 100)])
    await ambil_semua(klien, db, d, so["id"])
    dasar = f"/api/outbound/so/{so['id']}/loading-check"
    ids = {(await klien.post(f"{dasar}/start", headers=h, params={"warehouse_id": d["wid"]})).json()["id"] for h in (d["h_gdg"], d["h_log"])}
    assert len(ids) == 1
    # "Selesai" tanpa satu bacaan pun = tidak jadi: hasil bersih sebelumnya tidak tertimpa
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {f"loading_checks.{d['wid']}": {"result": "clean", "manifest": [], "checked_at": "2026-01-01T00:00:00+00:00"}}})
    r = await klien.post(f"/api/outbound/loading-check/{ids.pop()}/complete", headers=d["h_gdg"])
    assert r.status_code == 200 and (r.json()["status"], r.json()["result"]) == ("cancelled", "batal"), r.text
    assert (await so_kini(db, so["id"]))["loading_checks"][d["wid"]]["result"] == "clean"


async def test_izin_satu_truk_tidak_membebaskan_truk_lain(klien, db, d):
    a = await barang(db, d, "Rayon Tanpa Tag", rol=(50,) * 4)
    await db.inventory_rolls.update_many({"product_id": a}, {"$set": {"rfid_tag_id": None}})
    so = await pesan(klien, db, d, [(a, 200)])
    r, = await pk.kiriman(klien, d, so["id"])
    t1, t2 = await _truk(klien, d, so, r, a, 100, 100)
    await ambil_semua(klien, db, d, so["id"])
    rolls = [x["id"] async for x in db.inventory_rolls.find({"product_id": a})]
    for t, isi in ((t1, rolls[:2]), (t2, rolls[2:])):
        await pilih_roll(klien, d, so["id"], t, tambah=isi)
    x = await klien.post(f"/api/outbound/so/{so['id']}/loading-check/override", headers=d["h_log"],
                         json={"reason": IZIN, "warehouse_id": d["wid"], "perjalanan_id": t1, "roll_ids": rolls[:2]})
    assert x.status_code == 200 and len(x.json()["manifest"]) == 2, x.text
    x = await pk.kirim_muatan(klien, d, so["id"], pj=t2)
    assert x.status_code == 409 and "2 roll belum bertag" in x.text, x.text
    assert (await pk.kirim_muatan(klien, d, so["id"], pj=t1)).status_code == 200


async def test_pesanan_separuh_jalan_saat_versi_dipasang(klien, db, d):
    """Sudah diambil, dan satu surat jalannya sudah terbit dengan cara lama tetapi belum diangkut: keduanya bisa diteruskan."""
    a = await barang(db, d, "Katun Separuh", rol=(50,) * 6)
    so = await pesan(klien, db, d, [(a, 300)])
    await ambil_semua(klien, db, d, so["id"])
    rolls = [x["id"] async for x in db.inventory_rolls.find({"product_id": a})]
    r, = await pk.kiriman(klien, d, so["id"])
    p = await pk.susun_truk(klien, d, so["id"], r, roll_ids=rolls[:2])
    assert (await pk.kirim_muatan(klien, d, so["id"], pj=p["id"])).status_code == 200
    await db.shipments.update_many({"order_id": so["id"]}, {"$unset": {"daftar_truk": "", "perjalanan_id": "", "logistics_id": "", "logistics_status": "", "delivery_id": ""}})
    await db.logistics_deliveries.delete_many({"perjalanan_id": p["id"]})
    await db.perjalanan_kirim.delete_one({"id": p["id"]})
    x = await pk.kirim_muatan(klien, d, so["id"])
    assert x.status_code == 200, x.text
    assert sorted(len(s["rolls"]) for s in await sj(db, so["id"])) == [2, 4] and (await so_kini(db, so["id"]))["status"] == "shipped"


async def test_truk_sewaan_tanpa_akun_sopir(klien, db, d):
    """A07/A08 — perjalanan wajib ada, jadi truk sewaan harus bisa disusun: nomor polisi dan sopirnya diketik."""
    a = await barang(db, d, "Katun Sewa")
    so = await pesan(klien, db, d, [(a, 100)])
    r, = await pk.kiriman(klien, d, so["id"])
    p = await pk.susun_truk(klien, d, so["id"], r, vehicle_plate="b 9999 xyz", driver_name="Pak Ujang")
    assert (p["vehicle_plate"], p["driver_name"], p["vehicle_id"]) == ("B 9999 XYZ", "Pak Ujang", "")
    await ambil_semua(klien, db, d, so["id"])
    x = await pk.terbit_truk(klien, d, p["id"])
    assert x.json()["perjalanan"]["pengiriman"][0]["vehicle_plate"] == "B 9999 XYZ", x.text
