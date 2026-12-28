"""PP-03, tinjauan pertama — sisa pesanan bebas disusun sesudah truk pertama, memilih dimulai dari kosong, satu tombol Kirim, dan pembatal
yang datang selagi surat jalannya terhenti. Titik mati di MongoDB asli: `scripts/uji_mati/truk.py pembatal`."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, ambil_semua, barang, hari, pesan, pilih_roll, sj, so_kini, tugas

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("kirim"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


def _roll(s):
    return {x["roll_id"] for x in s["rolls"]}


async def _ids(db, pid):
    return [x["id"] async for x in db.inventory_rolls.find({"product_id": pid}).sort("length_remaining", 1)]


async def _pindai(klien, db, d, oid, ids):
    per = {t["product_id"]: t["id"] for t in await tugas(db, oid)}
    for i in ids:
        p = (await db.inventory_rolls.find_one({"id": i}))["product_id"]
        r = await klien.post(f"/api/outbound/tasks/{per[p]}/scan-pick", headers=d["h_gdg"], params={"roll_id": i})
        assert r.status_code == 200, r.text


async def _kirim(klien, d, oid, rolls, *, pj="", wid="", h=None, truk=None):
    return await klien.post(f"/api/outbound/so/{oid}/dispatch-batch", headers=h or d["h_log"], json={"roll_ids": rolls, **({"truk": truk} if truk else {})},
                            params={"warehouse_id": wid or d["wid"], **({"perjalanan_id": pj} if pj else {})})


TRUK = {"mode": "own_fleet", "vehicle_plate": "d 7788 uj", "driver_name": "Pak Uji"}


# ── butir 1: sisa sesudah truk pertama ────────────────────────────────────────────────────────────────────────────────
async def test_sisa_bebas_disusun_sesudah_surat_jalan_pertama(klien, db, d):
    a = await barang(db, d, "Sisa Bebas", rol=(50, 51, 52, 53))
    so = await pesan(klien, db, d, [(a, 206)])
    ids = await _ids(db, a)
    r, = await pk.kiriman(klien, d, so["id"])
    await _pindai(klien, db, d, so["id"], ids[:2])
    t1 = (await pk.susun_truk(klien, d, so["id"], r))["id"]
    assert (await _kirim(klien, d, so["id"], ids[:2], pj=t1)).status_code == 200
    await _pindai(klien, db, d, so["id"], ids[2:])
    # layar tidak lagi memilihkan truk yang surat jalannya sudah terbit
    lihat = await pk.layar_muat(klien, d, so["id"])
    assert (lihat["perjalanan_id"], lihat["perlu_truk"], [x["id"] for x in lihat["rolls"]]) == ("", True, ids[2:])
    papan = (await klien.get("/api/logistics/rencana", headers=d["h_log"], params={"q": so["number"], "bebas": True})).json()["items"]
    assert [x["order_id"] for x in papan] == [so["id"]], "sisanya tampil di papan sebagai kiriman yang belum bertruk"
    r, = await pk.kiriman(klien, d, so["id"])
    t2 = await pk.susun_truk(klien, d, so["id"], r)
    assert t2["muatan"][0]["baris"] == []
    # truk pertama tetap bisa diganti sopirnya, tetapi tidak bisa merebut isi truk kedua
    p = (await klien.get(f"/api/logistics/perjalanan/{t1}", headers=d["h_log"])).json()
    isi = {"mode": "own_fleet", "tanggal": p["tanggal"], "vehicle_plate": "D 1 X", "driver_name": "Sopir Baru", "versi": p["versi"]}
    m = {"id": p["muatan"][0]["id"], "order_id": so["id"], "rencana_id": r["id"], "versi": p["muatan"][0]["versi"]}
    p = await pk.perjalanan(klien, d, isi, [m], pid=t1)
    assert p["driver_name"] == "Sopir Baru"
    x = await pk.perjalanan(klien, d, {**isi, "versi": p["versi"]}, [{**m, "baris": [{"line_id": a, "qty": 150}]}], pid=t1, status=409)
    assert x["detail"]["code"] == "SUDAH_DIMUAT" or "MUATAN" in x["detail"]["code"], x
    assert (await _kirim(klien, d, so["id"], ids[2:], pj=t2["id"])).status_code == 200
    assert (await so_kini(db, so["id"]))["status"] == "shipped" and [_roll(s) for s in await sj(db, so["id"])] == [set(ids[:2]), set(ids[2:])]
    # berangkat truk pertama tidak menagih barang yang sudah naik truk kedua
    from services import muat_truk, perjalanan_service
    assert await muat_truk.kurang((await perjalanan_service.ambil(t1))["muatan"][0], t1) == []


async def test_barang_di_truk_berikutnya_bukan_barang_tertinggal(klien, db, d):
    a = await barang(db, d, "Kurang Berikutnya", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(a, 150)])
    await ambil_semua(klien, db, d, so["id"])
    ids = await _ids(db, a)
    r, = await pk.kiriman(klien, d, so["id"])
    t1 = (await pk.susun_truk(klien, d, so["id"], r))["id"]
    assert (await _kirim(klien, d, so["id"], ids[:1], pj=t1)).status_code == 200
    from services import muat_truk, perjalanan_service
    kurang = await muat_truk.kurang((await perjalanan_service.ambil(t1))["muatan"][0], t1)
    assert [x["qty"] for x in kurang] == [100], "belum disusun ke mana pun: tetap disebut tertinggal"
    r, = await pk.kiriman(klien, d, so["id"])
    await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": a, "qty": 50}])
    assert [x["qty"] for x in await muat_truk.kurang((await perjalanan_service.ambil(t1))["muatan"][0], t1)] == [50]


async def test_berangkat_dari_kartu_pengiriman_menutup_perjalanannya(klien, db, d):
    a, b = await barang(db, d, "Tutup A", rol=(50,)), await barang(db, d, "Tutup B", rol=(50,))
    s1, s2 = await pesan(klien, db, d, [(a, 50)]), await pesan(klien, db, d, [(b, 50)])
    muatan = []
    for s in (s1, s2):
        await ambil_semua(klien, db, d, s["id"])
        r, = await pk.kiriman(klien, d, s["id"])
        muatan.append({"order_id": s["id"], "rencana_id": r["id"], "versi": r["versi"]})
    p = await pk.perjalanan(klien, d, {"mode": "own_fleet", "tanggal": hari(1), "alasan": "Satu truk", "vehicle_plate": "D 9 T", "driver_name": "Pak Tutup"}, muatan)
    await pk.terbit_truk(klien, d, p["id"])
    kirim = [x async for x in db.logistics_deliveries.find({"perjalanan_id": p["id"]})]
    await db.logistics_deliveries.update_many({"perjalanan_id": p["id"]}, {"$set": {"photos": [{"id": "f1", "kind": "load"}, {"id": "f2", "kind": "pod"}]}})

    async def ke(x, to, **kw):
        r = await klien.post(f"/api/logistics/deliveries/{x['id']}/transition", headers=d["h_log"], json={"to": to, **kw})
        assert r.status_code == 200, r.text
        return (await db.perjalanan_kirim.find_one({"id": p["id"]}))["status"]
    assert await ke(kirim[0], "loaded") == "disusun" and await ke(kirim[0], "in_transit") == "disusun", "kiriman kedua belum jalan"
    assert await ke(kirim[1], "loaded") == "disusun" and await ke(kirim[1], "in_transit") == "berangkat"
    assert await ke(kirim[0], "delivered", receiver_name="Bu Toko") == "berangkat" and await ke(kirim[1], "delivered", receiver_name="Bu Toko") == "selesai"


# ── butir 2: memilih dimulai dari kosong ──────────────────────────────────────────────────────────────────────────────
async def test_memindai_satu_roll_tidak_menaikkan_barang_lain(klien, db, d):
    a, b = await barang(db, d, "Dibagi Dua", rol=(50, 50, 50, 50)), await barang(db, d, "Ikut Truk Satu", rol=(30, 30, 30))
    so = await pesan(klien, db, d, [(a, 200), (b, 90)])
    await ambil_semua(klien, db, d, so["id"])
    ra, rb = await _ids(db, a), await _ids(db, b)
    r, = await pk.kiriman(klien, d, so["id"])
    t1 = (await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": a, "qty": 100}, {"line_id": b, "qty": 90}]))["id"]
    r, = await pk.kiriman(klien, d, so["id"])
    await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": a, "qty": 100}])
    lihat = await pk.layar_muat(klien, d, so["id"], pj=t1)
    assert (lihat["sumber"], lihat["rolls"], lihat["centang"], len(lihat["calon"])) == ("belum_dipilih", [], [], 7)
    m = (await pilih_roll(klien, d, so["id"], t1, tambah=[ra[0]], cara="pindai"))["muatan"]
    assert [x["id"] for x in m["rolls"]] == [ra[0]], "roll barang B tidak ikut diam-diam"
    m = (await pilih_roll(klien, d, so["id"], t1, tambah=[rb[0], rb[1]], cara="pindai"))["muatan"]
    assert {x["id"] for x in m["rolls"]} == {ra[0], rb[0], rb[1]}
    assert (await _kirim(klien, d, so["id"], [ra[0], rb[0], rb[1]], pj=t1)).status_code == 200
    assert set().union(*(_roll(s) for s in await sj(db, so["id"]))) == {ra[0], rb[0], rb[1]}


async def test_satu_truk_dipindai_hanya_yang_dipindai_dilepas_satu_sisanya_tetap(klien, db, d):
    a = await barang(db, d, "Satu Truk Pindai", rol=(50, 51, 52))
    so = await pesan(klien, db, d, [(a, 153)])
    await ambil_semua(klien, db, d, so["id"])
    ids = await _ids(db, a)
    r, = await pk.kiriman(klien, d, so["id"])
    t = (await pk.susun_truk(klien, d, so["id"], r))["id"]
    lihat = await pk.layar_muat(klien, d, so["id"], pj=t)
    assert lihat["sumber"] == "semua" and set(lihat["centang"]) == set(ids)
    m = (await pilih_roll(klien, d, so["id"], t, lepas=[ids[0]]))["muatan"]      # yang tampil tercentang dilepas satu: sisanya memang dilihatnya
    assert {x["id"] for x in m["rolls"]} == set(ids[1:])
    await db.perjalanan_kirim.update_one({"id": t}, {"$unset": {"muatan.0.roll": ""}})
    m = (await pilih_roll(klien, d, so["id"], t, tambah=[ids[2]], cara="pindai"))["muatan"]
    assert [x["id"] for x in m["rolls"]] == [ids[2]]


# ── butir 3: pembatal selagi surat jalannya terhenti ──────────────────────────────────────────────────────────────────
async def _mati(monkeypatch, titik):
    """Server mati: niat dan kuncinya tertinggal, tidak ada pembersih yang jalan."""
    from services import niat, roll_service, terbit_sj

    class Mati(BaseException):
        pass

    async def putus(*_a, **_k):
        raise Mati()
    if titik == "sebelum_roll":
        monkeypatch.setattr(roll_service, "_berangkatkan", putus)
    else:
        monkeypatch.setattr(terbit_sj, "_satu_baris", putus)
    monkeypatch.setattr(niat, "gagal", putus)
    return Mati


@pytest.mark.parametrize("titik", ["sebelum_roll", "sesudah_roll"])
@pytest.mark.parametrize("pembatal", ["pesanan", "pindaian", "sisa", "truk"])
async def test_pembatal_menuntaskan_surat_jalan_yang_terhenti(klien, db, d, monkeypatch, titik, pembatal):
    from services import terbit_sj
    a = await barang(db, d, f"Terhenti {titik} {pembatal}", rol=(50, 51))
    so = await pesan(klien, db, d, [(a, 101)])
    await ambil_semua(klien, db, d, so["id"])
    ids, (t,) = await _ids(db, a), await tugas(db, so["id"])
    r, = await pk.kiriman(klien, d, so["id"])
    pj = (await pk.susun_truk(klien, d, so["id"], r))["id"]
    with monkeypatch.context() as mp:
        mati = await _mati(mp, titik)
        with pytest.raises(mati):
            await terbit_sj.terbitkan(so["id"], d["wid"], d["gdg"], perjalanan_id=pj, roll_ids=ids, cek_muat=True)
    await db.order_work_locks.delete_many({})
    assert (await db.wms_tasks.find_one({"id": t["id"]}))["saga_lock"]["action"] == "dispatch", "tugasnya terkunci sebelum roll pertama keluar"
    lihat = await pk.layar_muat(klien, d, so["id"], pj=pj)
    if titik == "sesudah_roll":
        assert lihat["terhenti"]["roll_ids"] == ids and len(lihat["terhenti"]["rolls"]) == 2, "layarnya menyebut yang terhenti, bukan 0 roll"
    else:
        assert lihat["terhenti"] is None and len(lihat["rolls"]) == 2
    x = await {"pesanan": lambda: klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=d["adm"], json={"reason": "toko batal beli"}),
               "pindaian": lambda: klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick/batal", headers=d["h_gdg"], json={"roll_id": ids[0], "alasan": "salah ambil"}),
               "sisa": lambda: klien.post(f"/api/sales-orders/{so['id']}/close-remaining", headers=d["adm"], json={"reason": "sisanya tidak jadi"}),
               "truk": lambda: klien.post(f"/api/logistics/perjalanan/{pj}/batal", headers=d["h_log"], json={"alasan": "truknya mogok"})}[pembatal]()
    rows = await sj(db, so["id"])
    keluar = {z["id"] async for z in db.inventory_rolls.find({"product_id": a, "status": "in_transit_sales"})}
    assert keluar == set().union(set(), *(_roll(s) for s in rows)), "tidak ada roll keluar tanpa surat jalan"
    if titik == "sesudah_roll":
        assert len(rows) == 1 and x.status_code in (400, 409), x.text
    else:
        assert rows == [] and (x.status_code == 200 or pembatal == "sisa"), x.text
    assert not await db.niat_transaksi.count_documents({"isi.order_id": so["id"], "gl_status": {"$in": ["pending", "failed"]}})
    assert "saga_lock" not in await db.wms_tasks.find_one({"id": t["id"]})


async def test_tombolnya_melanjutkan_yang_terhenti(klien, db, d, monkeypatch):
    from services import terbit_sj
    a = await barang(db, d, "Lanjutkan", rol=(50, 51))
    so = await pesan(klien, db, d, [(a, 101)])
    await ambil_semua(klien, db, d, so["id"])
    ids = await _ids(db, a)
    r, = await pk.kiriman(klien, d, so["id"])
    pj = (await pk.susun_truk(klien, d, so["id"], r))["id"]
    with monkeypatch.context() as mp:
        mati = await _mati(mp, "sesudah_roll")
        with pytest.raises(mati):
            await terbit_sj.terbitkan(so["id"], d["wid"], d["gdg"], perjalanan_id=pj, roll_ids=ids, cek_muat=True)
    await db.order_work_locks.delete_many({})
    m, = (await klien.get(f"/api/logistics/perjalanan/{pj}", headers=d["h_log"])).json()["muatan"]
    assert [(g["sumber"], len(g["rolls"])) for g in m["isi_truk"]] == [("terhenti", 2)], "rincian perjalanannya juga menyebutnya"
    lihat = await pk.layar_muat(klien, d, so["id"], pj=pj)
    x = await _kirim(klien, d, so["id"], lihat["terhenti"]["roll_ids"], pj=lihat["terhenti"]["perjalanan_id"])
    assert x.status_code == 200 and x.json()["lines"] == 1, x.text      # seketika, tanpa menunggu 10 menit
    s, = await sj(db, so["id"])
    assert _roll(s) == set(ids) and s["gl_status"] == "posted" and (await pk.layar_muat(klien, d, so["id"], pj=pj))["terhenti"] is None


# ── butir 5: sebab QC sebelum rollnya dipilih ─────────────────────────────────────────────────────────────────────────
async def test_sebab_qc_tampil_sebelum_roll_dipilih(klien, db, d):
    a = await barang(db, d, "Minta QC", rol=(50, 50))
    so = await pesan(klien, db, d, [(a, 100)])
    await ambil_semua(klien, db, d, so["id"])
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"qc_request": {"mode": "full", "status": "required"}}})
    r, = await pk.kiriman(klien, d, so["id"])
    t1 = (await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": a, "qty": 50}]))["id"]
    r, = await pk.kiriman(klien, d, so["id"])
    await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": a, "qty": 50}])
    lihat = await pk.layar_muat(klien, d, so["id"], pj=t1)
    assert lihat["sumber"] == "belum_dipilih" and "meminta QC" in lihat["qc"]["sebab"]


# ── butir 6: satu tombol ──────────────────────────────────────────────────────────────────────────────────────────────
async def test_satu_tekanan_menyusun_truk_dan_menerbitkan(klien, db, d):
    a, b = await barang(db, d, "Satu Tekan A", rol=(50, 51)), await barang(db, d, "Satu Tekan B", rol=(30,))
    so = await pesan(klien, db, d, [(a, 101), (b, 30)])
    await ambil_semua(klien, db, d, so["id"])
    lihat = await pk.layar_muat(klien, d, so["id"])
    assert lihat["perlu_truk"] and lihat["susun"]["hari_ini"] == hari(0) and set(lihat["centang"]) == {*await _ids(db, a), *await _ids(db, b)}
    x = await _kirim(klien, d, so["id"], lihat["centang"], truk=TRUK)
    assert x.status_code == 200, x.text
    s1, s2 = await sj(db, so["id"])
    p, = [z async for z in db.perjalanan_kirim.find({"muatan.order_id": so["id"]})]
    assert (p["vehicle_plate"], p["driver_name"], p["status"], p["tanggal"], p["warehouse_id"]) == ("D 7788 UJ", "Pak Uji", "disusun", hari(0), d["wid"]) and p["muatan"][0]["baris"] == []
    assert s1["perjalanan_id"] == s2["perjalanan_id"] == p["id"] and s1["shipment_no"] == s2["shipment_no"]
    assert {z["roll_id"] for z in p["muatan"][0]["roll"][d["wid"]]} == _roll(s1) | _roll(s2) == set(lihat["centang"])
    assert await db.logistics_deliveries.count_documents({"perjalanan_id": p["id"]}) == 1
    # klik kedua: tidak ada perjalanan atau surat jalan kedua
    x = await _kirim(klien, d, so["id"], lihat["centang"], truk=TRUK)
    assert x.status_code in (400, 409) and await db.perjalanan_kirim.count_documents({"muatan.order_id": so["id"]}) == 1, x.text
    # pesanan berikutnya dari gudang ini: truk dan sopirnya sudah terisi
    c = await barang(db, d, "Satu Tekan C", rol=(40,))
    so2 = await pesan(klien, db, d, [(c, 40)])
    await ambil_semua(klien, db, d, so2["id"])
    akhir = (await pk.layar_muat(klien, d, so2["id"]))["susun"]["terakhir"]
    assert (akhir["vehicle_plate"], akhir["driver_name"], akhir["halangan"]) == ("D 7788 UJ", "Pak Uji", "")


async def test_roll_yang_dilepas_tetap_bebas_untuk_truk_berikutnya(klien, db, d):
    a = await barang(db, d, "Dilepas Satu", rol=(50, 51, 52))
    so = await pesan(klien, db, d, [(a, 153)])
    await ambil_semua(klien, db, d, so["id"])
    ids = await _ids(db, a)
    x = await _kirim(klien, d, so["id"], ids[:2], truk={**TRUK, "vehicle_plate": "D 1 KE"})
    assert x.status_code == 200 and [z["roll_id"] for z in x.json()["sisa"]] == [ids[2]], x.text
    p = await db.perjalanan_kirim.find_one({"muatan.order_id": so["id"]})
    assert p["muatan"][0]["baris"] == [{"line_id": a, "qty": 101}], "perjalanannya mencatat yang dibawa"
    lihat = await pk.layar_muat(klien, d, so["id"])
    assert lihat["perlu_truk"] and lihat["centang"] == [ids[2]] and [t["terbit"] for t in lihat["truk"]] == [True]
    assert (await _kirim(klien, d, so["id"], [ids[2]], truk={**TRUK, "vehicle_plate": "D 2 KE"})).status_code == 200
    assert (await so_kini(db, so["id"]))["status"] == "shipped" and await db.perjalanan_kirim.count_documents({"muatan.order_id": so["id"]}) == 2


async def test_dikirim_di_luar_tanggal_rencana_sales_diberi_tahu(klien, db, d):
    """Petugas gudang tidak diminta mengetik alasan: sistem menulisnya, dan salesnya tahu barangnya berangkat hari ini."""
    a = await barang(db, d, "Lebih Awal", rol=(50,))
    so = await pesan(klien, db, d, [(a, 50)], rencana=[{"baris": [{"line_id": a, "qty": 50}], "cara": "kirim", "address_id": d["toko"][KSC]["a"], "tanggal": hari(3), "kurir": {"jenis": "armada"}}])
    await ambil_semua(klien, db, d, so["id"])
    lihat = await pk.layar_muat(klien, d, so["id"])
    assert lihat["susun"]["tanggal"] == hari(3)
    assert (await _kirim(klien, d, so["id"], await _ids(db, a), truk=TRUK)).status_code == 200
    r, = await pk.kiriman(klien, d, so["id"])
    assert r["tanggal"] == hari(0) and "berangkat lebih awal" in r["final"]["alasan"]
    assert await db.notifications.count_documents({"recipient_user": d["sales"]["id"], "title": {"$regex": f"{so['number']} diubah logistik"}}) == 1


async def test_perjalanan_logistik_dipakai_dan_tidak_diganti_diam_diam(klien, db, d):
    a = await barang(db, d, "Sudah Disusun", rol=(50,))
    so = await pesan(klien, db, d, [(a, 50)])
    await ambil_semua(klien, db, d, so["id"])
    ids = await _ids(db, a)
    r, = await pk.kiriman(klien, d, so["id"])
    p = await pk.susun_truk(klien, d, so["id"], r)
    x = await _kirim(klien, d, so["id"], ids, truk=TRUK)      # layarnya dibuka sebelum logistik menyusun
    assert x.status_code == 409 and x.json()["detail"]["code"] == "TRUK_BERUBAH" and p["number"] in x.text and await sj(db, so["id"]) == []
    lihat = await pk.layar_muat(klien, d, so["id"])
    assert (lihat["perjalanan_id"], lihat["susun"]) == (p["id"], None)
    assert (await _kirim(klien, d, so["id"], ids, pj=p["id"], truk=TRUK)).status_code == 200
    assert await db.perjalanan_kirim.count_documents({"muatan.order_id": so["id"]}) == 1


async def test_satu_barang_belum_boleh_tidak_meninggalkan_perjalanan(klien, db, d, monkeypatch):
    """Ditolak sebelum apa pun ditulis; dan bila rollnya berubah sesudah perjalanannya tersusun, perjalanannya ikut batal."""
    from fastapi import HTTPException

    from services import roll_service
    truk = {**TRUK, "vehicle_plate": "D 3 TH"}
    a, b = await barang(db, d, "Boleh", rol=(50,)), await barang(db, d, "Ditahan", rol=(50,))
    so = await pesan(klien, db, d, [(a, 50), (b, 50)])
    await ambil_semua(klien, db, d, so["id"])
    ids = [*await _ids(db, a), *await _ids(db, b)]
    tag = (await db.inventory_rolls.find_one({"id": ids[1]}))["rfid_tag_id"]
    await db.rfid_tags.update_one({"id": tag}, {"$set": {"status": "retired"}})
    x = await _kirim(klien, d, so["id"], ids, truk=truk)
    assert x.status_code == 400 and "belum bertag" in x.text and not await db.perjalanan_kirim.count_documents({"muatan.order_id": so["id"]})
    await db.rfid_tags.update_one({"id": tag}, {"$set": {"status": "active"}})

    async def berubah(*_a, **_k):
        raise HTTPException(status_code=409, detail="Roll berubah saat dikirim")
    with monkeypatch.context() as mp:
        mp.setattr(roll_service, "_berangkatkan", berubah)
        assert (await _kirim(klien, d, so["id"], ids, truk=truk)).status_code == 409
    assert [p["status"] async for p in db.perjalanan_kirim.find({"muatan.order_id": so["id"]})] == ["batal"]
    assert await sj(db, so["id"]) == [] and not await db.wms_tasks.count_documents({"order_id": so["id"], "saga_lock": {"$exists": True}})
    assert (await _kirim(klien, d, so["id"], ids, truk=truk)).status_code == 200


async def test_gudang_wajib_cek_muat_tercentang_dari_pindaian_bukan_pengambilan(klien, db, d):
    a = await barang(db, d, "Wajib Cek", rol=(50, 51))
    so = await pesan(klien, db, d, [(a, 101)])
    await ambil_semua(klien, db, d, so["id"])
    ids = await _ids(db, a)
    await db.warehouses.update_one({"id": d["wid"]}, {"$set": {"loading_check_policy": "required"}})
    try:
        lihat = await pk.layar_muat(klien, d, so["id"])
        assert lihat["wajib_cek"] and lihat["centang"] == [] and len(lihat["rolls"]) == 2
        x = await _kirim(klien, d, so["id"], ids, truk=TRUK)
        assert x.status_code == 400 and "mewajibkan" in x.text and not await db.perjalanan_kirim.count_documents({"muatan.order_id": so["id"]})
        s = (await klien.post(f"/api/outbound/so/{so['id']}/loading-check/start", headers=d["h_gdg"], params={"warehouse_id": d["wid"]})).json()
        assert s["terbuka"], "yang dipindai saat memuat itulah isi truknya"
        epc = {z["roll_id"]: z["epc"] async for z in db.rfid_tags.find({"roll_id": {"$in": ids}})}
        await db.rfid_verify_sessions.update_one({"id": s["id"]}, {"$set": {"scanned_epcs": [epc[ids[0]]], "proof_epcs": [epc[ids[0]]], "scan_sources": ["device"]}})
        h = await klien.post(f"/api/outbound/loading-check/{s['id']}/complete", headers=d["h_gdg"])
        assert h.status_code == 200 and h.json()["result"] == "clean", h.text
        lihat = await pk.layar_muat(klien, d, so["id"])
        assert lihat["centang"] == [ids[0]]
        assert (await _kirim(klien, d, so["id"], ids, truk=TRUK)).status_code == 400, "roll yang tidak dipindai tidak ikut"
        assert (await _kirim(klien, d, so["id"], [ids[0]], truk=TRUK)).status_code == 200
    finally:
        await db.warehouses.update_one({"id": d["wid"]}, {"$unset": {"loading_check_policy": ""}})


async def test_tanpa_wewenang_menyusun_logistik_dikabari_sekali(klien, db, d, akun, sesi):
    a = await barang(db, d, "Kabar Siap", rol=(50, 51))
    so = await pesan(klien, db, d, [(a, 101)])
    ids = await _ids(db, a)
    await _pindai(klien, db, d, so["id"], ids[:1])
    h = await sesi(await akun("manager", entitas=(KSC,)))
    x = await _kirim(klien, d, so["id"], ids[:1], h=h, truk=TRUK)
    assert x.status_code == 403 and await sj(db, so["id"]) == [], "menyusun perjalanan tetap wewenang logistik"

    async def kabari():
        r = await klien.post(f"/api/outbound/so/{so['id']}/kabari-logistik", headers=h, json={"warehouse_id": d["wid"]})
        assert r.status_code == 200, r.text
        return r.json()
    q = {"ref": {"$regex": f"^{so['id']}:.*:siap:"}}
    satu = await kabari()
    n = await db.notifications.count_documents(q)
    assert satu["roll"] == 1 and satu["penerima"] == n > 0 and await db.notifications.count_documents({**q, "recipient_user": d["log"]["id"]}) == 1
    assert await kabari() == satu and await db.notifications.count_documents(q) == n, "membuka layar lagi tidak mengirim kabar kedua"
    assert (await pk.layar_muat(klien, d, so["id"], h=h))["susun"]["kabar"] == satu, "orang gudang melihat kabarnya sudah terkirim"
    await _pindai(klien, db, d, so["id"], ids[1:])
    assert (await kabari())["roll"] == 2 and await db.notifications.count_documents(q) > n


# ── butir 9: jatah truk dihitung dari semua gudang ────────────────────────────────────────────────────────────────────
async def test_kelebihan_dari_dua_gudang_ketahuan_saat_menyusun(klien, db, d):
    a = await barang(db, d, "Dua Gudang", rol=(50, 50, 50, 50))
    ids = await _ids(db, a)
    so = await pesan(klien, db, d, [(a, 200)])
    # FIXTURE: dua roll dan tugasnya di gudang kedua pada situs yang sama
    w2 = pk.uid("wh")
    await db.warehouses.insert_one({**{k: v for k, v in (await db.warehouses.find_one({"id": d["wid"]})).items() if k != "_id"}, "id": w2, "name": "Gudang Kopo B"})
    t, = await tugas(db, so["id"])
    await db.inventory_rolls.update_many({"id": {"$in": ids[2:]}}, {"$set": {"warehouse_id": w2}})
    await db.wms_tasks.update_one({"id": t["id"]}, {"$set": {"quantity": 100}})
    await db.wms_tasks.insert_one({**{k: v for k, v in t.items() if k != "_id"}, "id": pk.uid("tsk"), "warehouse_id": w2, "quantity": 100})
    for x in await tugas(db, so["id"]):
        for i in ids[:2] if x["warehouse_id"] == d["wid"] else ids[2:]:
            r = await klien.post(f"/api/outbound/tasks/{x['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": i})
            assert r.status_code == 200, r.text
    r, = await pk.kiriman(klien, d, so["id"])
    t1 = (await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": a, "qty": 100}]))["id"]
    await pilih_roll(klien, d, so["id"], t1, tambah=ids[:2])
    x = await pilih_roll(klien, d, so["id"], t1, wid=w2, tambah=ids[2:3], status=409)
    assert x["detail"]["code"] == "LEBIH_JATAH" and "gudang lain" in x["detail"]["message"]
    assert (await pk.layar_muat(klien, d, so["id"], pj=t1, wid=w2))["sumber"] == "belum_dipilih", "gudang kedua tidak mengisinya diam-diam"
