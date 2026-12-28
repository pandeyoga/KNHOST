"""PP-03, tinjauan kedua — isi roll berubah selagi terbit, kiriman ikut perjalanan truk yang sama, pilihan truk/ekspedisi/diambil pelanggan, dan
izin kirim yang diminta dari gudang. Titik mati dan dua server: `scripts/uji_mati/truk.py berubah` dan `truk.py ikut`."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, ambil_semua, barang, hari, pesan, sj, so_kini
from tests_mem.test_PP03_satu_tombol_kirim import TRUK, _ids, _kirim, _pindai, _roll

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


def _truk(plat, **kw):
    return {**TRUK, "vehicle_plate": plat, **kw}


def _armada(d, a, qty):
    return [{"baris": [{"line_id": a, "qty": qty}], "cara": "kirim", "address_id": d["toko"][KSC]["a"], "tanggal": hari(0), "kurir": {"jenis": "armada"}}]


async def _siap(klien, db, d, nama, *rol):
    """Pesanan satu barang yang semua rollnya sudah diambil, direncanakan sales dengan armada sendiri hari ini → (pesanan, id roll)."""
    a = await barang(db, d, nama, rol=rol)
    so = await pesan(klien, db, d, [(a, sum(rol))], rencana=_armada(d, a, sum(rol)))
    await ambil_semua(klien, db, d, so["id"])
    return so, await _ids(db, a)


FOTO = {"$set": {"photos": [{"id": "f", "kind": "load", "filename": "muat.jpg", "at": hari(0), "by": "uji", "path": "x"}]}}


async def _jalan(db, oid):
    return [p async for p in db.perjalanan_kirim.find({"muatan.order_id": oid}).sort("number", 1)]


# ── butir 1: isi roll berubah selagi surat jalannya dibuat ────────────────────────────────────────────────────────────
async def test_roll_memendek_sesudah_dibaca_menghentikan_kirim_tanpa_sisa(klien, db, d, monkeypatch):
    from services import roll_service
    so, ids = await _siap(klien, db, d, "Dipotong Opname", 50, 52)
    asli = roll_service._berangkatkan

    async def opname_dulu(order_id, plan):
        await db.inventory_rolls.update_one({"id": ids[0]}, {"$set": {"length_remaining": 45.0}})
        return await asli(order_id, plan)
    with monkeypatch.context() as mp:
        mp.setattr(roll_service, "_berangkatkan", opname_dulu)
        x = await _kirim(klien, d, so["id"], ids, truk=_truk("D 10 OP"))
    assert x.status_code == 409 and "berubah panjang" in x.text and "belum ada yang dikirim" in x.text, x.text
    assert await db.inventory_rolls.count_documents({"id": {"$in": ids}, "status": "in_transit_sales"}) == 0 and await sj(db, so["id"]) == []
    x = await _kirim(klien, d, so["id"], ids, truk=_truk("D 10 OP"))
    s, = await sj(db, so["id"])
    assert x.status_code == 200 and s["qty"] == 97 and {r["length"] for r in s["rolls"]} == {45, 52}


async def _terhenti(klien, db, d, monkeypatch, so, ids, plat):
    """Server mati sesudah roll pertama keluar: roll keduanya dalam kelompok tulisan berikutnya."""
    from services import roll_service

    class Mati(BaseException):
        pass
    asli, n = roll_service._rs.transition, []

    async def mati_kedua(*a, **k):
        if k.get("action") == "ship":
            n.append(1)
            if len(n) > 1:
                raise Mati
        return await asli(*a, **k)
    with monkeypatch.context() as mp:
        mp.setattr(roll_service, "SEKALI_ANGKAT", 1)
        mp.setattr(roll_service._rs, "transition", mati_kedua)
        with pytest.raises(BaseException):
            await _kirim(klien, d, so["id"], ids, truk=_truk(plat))
    await db.order_work_locks.delete_many({})
    assert await db.inventory_rolls.count_documents({"id": {"$in": ids}, "status": "in_transit_sales"}) == 1


@pytest.mark.parametrize("lalu", ["lanjutkan", "batal"])
async def test_isi_roll_berubah_selagi_terhenti_dikembalikan_bukan_buntu(klien, db, d, monkeypatch, lalu):
    so, ids = await _siap(klien, db, d, f"Terhenti {lalu}", 50, 52)
    await _terhenti(klien, db, d, monkeypatch, so, ids, "D 11 TH")
    diam = await db.inventory_rolls.find_one({"id": {"$in": ids}, "status": {"$ne": "in_transit_sales"}})
    await db.inventory_rolls.update_one({"id": diam["id"]}, {"$set": {"length_remaining": diam["length_remaining"] - 5}})
    lihat = await pk.layar_muat(klien, d, so["id"])
    assert set(lihat["terhenti"]["roll_ids"]) == set(ids)
    if lalu == "batal":
        r = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=d["adm"], json={"reason": "toko batal beli"})
        assert r.status_code == 200, r.text
    else:
        x = await _kirim(klien, d, so["id"], ids, pj=lihat["terhenti"]["perjalanan_id"])
        assert x.status_code == 409 and x.json()["detail"]["code"] == "ROLL_DIKEMBALIKAN" and "kembali di gudang" in x.text, x.text
        lihat = await pk.layar_muat(klien, d, so["id"])
        assert not lihat["terhenti"] and lihat["perlu_truk"] and set(lihat["centang"]) == set(ids)
        assert (await _kirim(klien, d, so["id"], ids, truk=_truk("D 11 TH"))).status_code == 200
        assert (await sj(db, so["id"]))[0]["qty"] == 97
    assert await db.inventory_rolls.count_documents({"id": {"$in": ids}, "ship_ref": {"$exists": True}}) == (0 if lalu == "batal" else 2)
    assert not await db.wms_tasks.count_documents({"order_id": so["id"], "saga_lock": {"$exists": True}})
    assert not await db.niat_transaksi.count_documents({"isi.order_id": so["id"], "gl_status": {"$in": ["pending", "failed"]}})


async def test_roll_diukur_lebih_panjang_menyebut_jalan_keluarnya(klien, db, d):
    so, ids = await _siap(klien, db, d, "Memanjang", 50, 52)
    await db.inventory_rolls.update_one({"id": ids[0]}, {"$set": {"length_remaining": 51.5}})
    x = await _kirim(klien, d, so["id"], ids, truk=_truk("D 12 MJ"))
    assert x.status_code == 409 and x.json()["detail"]["code"] == "ROLL_MEMANJANG" and "kini 51,5" in x.text and "Lepas centangnya" in x.text, x.text
    assert (await _kirim(klien, d, so["id"], ids[1:], truk=_truk("D 12 MJ"))).status_code == 200


# ── butir 2: truk dan sopir yang sama = satu perjalanan ───────────────────────────────────────────────────────────────
async def test_pesanan_kedua_ikut_perjalanan_truk_yang_sama(klien, db, d):
    s1, i1 = await _siap(klien, db, d, "Satu Truk A", 50)
    s2, i2 = await _siap(klien, db, d, "Satu Truk B", 40)
    x = await _kirim(klien, d, s1["id"], i1, truk=_truk("b 9123 knt", driver_name="Pak Kurniawan"))
    assert x.status_code == 200 and x.json()["surat_jalan"][0]["ikut"] == 0, x.text
    lihat = await pk.layar_muat(klien, d, s2["id"])
    ada = next(p for p in lihat["susun"]["perjalanan"] if p["vehicle_plate"] == "B 9123 KNT")
    assert (ada["driver_name"], ada["pesanan"], ada["pesanan_ini"]) == ("Pak Kurniawan", 1, False)
    # layarnya menyebut perjalanan itu, dan jawabannya menyebut bahwa ia ikut
    x = await _kirim(klien, d, s2["id"], i2, truk=_truk("B9123KNT", driver_name="pak kurniawan", ikut=ada["id"]))
    assert x.status_code == 200 and x.json()["surat_jalan"][0]["ikut"] == 1, x.text
    p, = await _jalan(db, s2["id"])
    assert p["id"] == ada["id"] and [m["order_id"] for m in p["muatan"]] == [s1["id"], s2["id"]] and [m["urut"] for m in p["muatan"]] == [1, 2]
    assert await db.logistics_deliveries.count_documents({"perjalanan_id": p["id"]}) == 2
    # satu kali Berangkat untuk keduanya
    await db.perjalanan_kirim.update_one({"id": p["id"]}, FOTO)
    r = await klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", headers=d["h_log"], json={})
    assert r.status_code == 200 and {x["status"] async for x in db.logistics_deliveries.find({"perjalanan_id": p["id"]})} == {"in_transit"}, r.text
    # sudah berangkat: tidak ditawarkan lagi, dan layar yang masih menyebutnya diminta memuat ulang
    s3, i3 = await _siap(klien, db, d, "Satu Truk C", 30)
    x = await _kirim(klien, d, s3["id"], i3, truk=_truk("B 9123 KNT", driver_name="Pak Kurniawan", ikut=ada["id"]))
    assert x.status_code == 409 and x.json()["detail"]["code"] == "TRUK_BERUBAH" and await _jalan(db, s3["id"]) == []


async def test_perjalanan_baru_sopir_lain_dan_ekspedisi_tidak_ikut(klien, db, d):
    s1, i1 = await _siap(klien, db, d, "Tidak Ikut A", 50)
    assert (await _kirim(klien, d, s1["id"], i1, truk=_truk("D 20 A"))).status_code == 200
    for nama, truk in (("diminta baru", _truk("D 20 A", baru=True)), ("sopir lain", _truk("D 20 A", driver_name="Pak Lain")), ("truk lain", _truk("D 20 B"))):
        s, i = await _siap(klien, db, d, f"Tidak Ikut {nama}", 40)
        assert (await _kirim(klien, d, s["id"], i, truk=truk)).status_code == 200
        p, = await _jalan(db, s["id"])
        assert [m["order_id"] for m in p["muatan"]] == [s["id"]], nama


async def test_susulan_pesanan_yang_sama_ikut_truknya_dengan_surat_jalan_sendiri(klien, db, d):
    a = await barang(db, d, "Susulan", rol=(50, 51, 52))
    so = await pesan(klien, db, d, [(a, 153)])
    ids = await _ids(db, a)
    await _pindai(klien, db, d, so["id"], ids[:2])
    truk = _truk("D 30 SS")
    assert (await _kirim(klien, d, so["id"], [ids[0]], truk=truk)).status_code == 200
    await _pindai(klien, db, d, so["id"], ids[2:])
    lihat = await pk.layar_muat(klien, d, so["id"])
    assert lihat["perlu_truk"] and next(p for p in lihat["susun"]["perjalanan"] if p["vehicle_plate"] == "D 30 SS")["pesanan_ini"]
    x = await _kirim(klien, d, so["id"], ids[1:], truk=truk)
    assert x.status_code == 200, x.text
    p, = await _jalan(db, so["id"])
    m, = p["muatan"]
    assert m["baris"] == [] and {r["roll_id"] for r in m["roll"][d["wid"]]} == set(ids)
    s1, s2 = await sj(db, so["id"])
    assert s1["shipment_no"] != s2["shipment_no"] and {s1["perjalanan_id"], s2["perjalanan_id"]} == {p["id"]} and _roll(s2) == set(ids[1:])
    # surat jalan pertama dibatalkan selagi susulannya berlaku: rollnya bebas dan bisa ikut lagi
    r = await klien.post(f"/api/logistics/surat-jalan/{s1['id']}/batal", headers=d["h_log"], json={"alasan": "salah muat"})
    assert r.status_code == 200, r.text
    lihat = await pk.layar_muat(klien, d, so["id"])
    assert lihat["perlu_truk"] and lihat["centang"] == [ids[0]]
    assert (await _kirim(klien, d, so["id"], [ids[0]], truk=truk)).status_code == 200
    p, = await _jalan(db, so["id"])
    assert p["muatan"][0]["baris"] == [] and (await so_kini(db, so["id"]))["status"] == "shipped"
    await db.perjalanan_kirim.update_one({"id": p["id"]}, FOTO)
    r = await klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", headers=d["h_log"], json={})
    assert r.status_code == 200, r.text


async def test_yang_ikut_lalu_gagal_tidak_meninggalkan_jejak_di_truknya(klien, db, d, monkeypatch):
    from fastapi import HTTPException

    from services import roll_service
    s1, i1 = await _siap(klien, db, d, "Tuan Rumah", 50)
    assert (await _kirim(klien, d, s1["id"], i1, truk=_truk("D 40 TR"))).status_code == 200
    s2, i2 = await _siap(klien, db, d, "Gagal Ikut", 40)
    semula, = await _jalan(db, s1["id"])

    async def berubah(*_a, **_k):
        raise HTTPException(status_code=409, detail="Roll berubah saat dikirim")
    with monkeypatch.context() as mp:
        mp.setattr(roll_service, "_berangkatkan", berubah)
        assert (await _kirim(klien, d, s2["id"], i2, truk=_truk("D 40 TR"))).status_code == 409
    kini, = await _jalan(db, s1["id"])
    assert (kini["muatan"], kini["status"], kini["entity_ids"], kini["gudang_ids"]) == (semula["muatan"], "disusun", semula["entity_ids"], semula["gudang_ids"])
    assert await _jalan(db, s2["id"]) == []
    assert (await _kirim(klien, d, s2["id"], i2, truk=_truk("D 40 TR"))).status_code == 200 and len((await _jalan(db, s2["id"]))[0]["muatan"]) == 2


# ── butir 3: truk sendiri, ekspedisi, atau diambil pelanggan ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("truk, kode, kata", [
    ({"mode": "own_fleet"}, "TRUK_KOSONG", "Truknya belum dipilih"), ({"mode": "own_fleet", "vehicle_plate": "D 1 X"}, "SOPIR_KOSONG", "Sopirnya belum diisi"),
    ({"mode": "own_fleet", "vehicle_plate": "  ", "driver_name": "Pak Uji"}, "TRUK_KOSONG", "Truknya belum dipilih"), ({"mode": "expedition"}, "EKSPEDISI_KOSONG", "Ekspedisinya belum dipilih")])
async def test_kirim_yang_kurang_isiannya_ditolak_dengan_kalimat(klien, db, d, truk, kode, kata):
    so, ids = await _siap(klien, db, d, f"Kurang {kode} {len(truk)}", 50)
    x = await _kirim(klien, d, so["id"], ids, truk=truk)
    assert x.status_code == 400 and x.json()["detail"]["code"] == kode and kata in x.text, x.text
    assert await sj(db, so["id"]) == [] and await _jalan(db, so["id"]) == [] and not await db.niat_transaksi.count_documents({"isi.order_id": so["id"]})


async def test_ekspedisi_dipilih_di_kirim_walau_sales_merencanakan_armada(klien, db, d):
    r = await klien.post("/api/logistics/ekspedisi", headers=d["h_log"], json={"nama": "Indah Cargo Uji"})
    assert r.status_code == 200, r.text
    eks = r.json()["id"]
    for i in (1, 2):      # tiap kiriman punya resinya sendiri: tidak digabung
        so, ids = await _siap(klien, db, d, f"Ekspedisi {i}", 50)
        assert (await pk.layar_muat(klien, d, so["id"]))["susun"]
        x = await _kirim(klien, d, so["id"], ids, truk={"mode": "expedition", "ekspedisi_id": eks})
        assert x.status_code == 200 and x.json()["surat_jalan"][0]["cara"] == "expedition", x.text
        p, = await _jalan(db, so["id"])
        assert (p["mode"], p["courier_name"], p["vehicle_plate"], p["driver_name"], len(p["muatan"])) == ("expedition", "Indah Cargo Uji", "", "", 1)
        k, = await pk.kiriman(klien, d, so["id"])
        assert k["kurir"]["jenis"] == "ekspedisi" and "ekspedisi" in k["final"]["alasan"]


async def test_diambil_pelanggan_tanpa_truk_dan_bisa_kembali_ke_truk(klien, db, d):
    a = await barang(db, d, "Diambil", rol=(50, 51))
    so = await pesan(klien, db, d, [(a, 101)], rencana=_armada(d, a, 101))
    await ambil_semua(klien, db, d, so["id"])
    ids = await _ids(db, a)
    x = await _kirim(klien, d, so["id"], ids[:1], truk={"mode": "diambil"})
    assert x.status_code == 200 and x.json()["surat_jalan"][0]["perjalanan_id"] == "", x.text
    k, = await pk.kiriman(klien, d, so["id"])
    assert k["kurir"]["jenis"] == "kurir_pelanggan" and k["final"]["alasan"] == "Diambil pelanggan di gudang" and await _jalan(db, so["id"]) == []
    # sisanya ternyata diantar: truk tetap bisa dipilih
    lihat = await pk.layar_muat(klien, d, so["id"])
    assert not lihat["perlu_truk"] and lihat["susun"]["kurir"]["jenis"] == "kurir_pelanggan"
    x = await _kirim(klien, d, so["id"], ids[1:], truk=_truk("D 50 KM"))
    assert x.status_code == 200 and x.json()["surat_jalan"][0]["perjalanan_nomor"], x.text


# ── butir 7: izin kirim diminta dari gudang dan diberikan dari notifikasi ─────────────────────────────────────────────
async def test_izin_kirim_diminta_lalu_diberikan_dari_notifikasi(klien, db, d, akun, sesi):
    so, ids = await _siap(klien, db, d, "Minta Izin", 50, 52)
    tag = (await db.inventory_rolls.find_one({"id": ids[0]}))["rfid_tag_id"]
    await db.rfid_tags.update_one({"id": tag}, {"$set": {"status": "retired"}})
    nomor = (await db.inventory_rolls.find_one({"id": ids[0]}))["roll_no"]
    x = await _kirim(klien, d, so["id"], ids, truk=_truk("D 60 IZ"))
    assert x.status_code == 400 and nomor in x.text and "minta izin kirim" in x.text and "Loading Check" not in x.text and "override" not in x.text
    url = f"/api/outbound/so/{so['id']}/loading-check"
    isi = {"warehouse_id": d["wid"], "roll_ids": ids}
    r = await klien.post(f"{url}/override", headers=d["h_gdg"], json={**isi, "reason": "dicek manual"})
    assert r.status_code == 403, "petugas gudang tidak mengizinkan sendiri"
    r = await klien.post(f"{url}/minta-izin", headers=d["h_gdg"], json=isi)
    assert r.status_code == 200 and r.json()["penerima"] >= 1, r.text
    kabar = [n async for n in db.notifications.find({"type": "izin_muat", "doc_id": so["id"]})]
    assert kabar and all(n["action_type"] == "izin_muat" and nomor in n["body"] and "1 di antaranya belum bertag" in n["body"] for n in kabar)
    assert d["gdg"]["id"] not in {n["recipient_user"] for n in kabar}
    # ditekan lagi sebelum dibaca: tidak menumpuk
    assert (await klien.post(f"{url}/minta-izin", headers=d["h_gdg"], json=isi)).json()["penerima"] == r.json()["penerima"]
    assert await db.notifications.count_documents({"type": "izin_muat", "doc_id": so["id"]}) == len(kabar)
    # yang berwenang memberi izin dari notifikasinya: rollnya dibaca dari muatan yang disebut notifikasi itu
    oid, wid, rid, pj = kabar[0]["action_id"].split(":")
    lihat = await pk.layar_muat(klien, d, oid)
    assert {z["id"] for z in lihat["minta_izin"]["rolls"]} == set(ids) and lihat["minta_izin"]["oleh"]
    r = await klien.post(f"{url}/override", headers=d["adm"], json={"warehouse_id": wid, "rencana_id": rid, "perjalanan_id": pj, "roll_ids": [z["id"] for z in lihat["minta_izin"]["rolls"]], "reason": "labelnya menyusul"})
    assert r.status_code == 200, r.text
    assert (await pk.layar_muat(klien, d, oid))["minta_izin"] is None and not await db.notifications.count_documents({"type": "izin_muat", "doc_id": so["id"], "read": False})
    jawab = await db.notifications.find_one({"type": "izin_muat_diberikan", "recipient_user": d["gdg"]["id"]})
    assert so["number"] in jawab["title"] and "2 roll" in jawab["body"] and "labelnya menyusul" in jawab["body"]
    assert (await _kirim(klien, d, so["id"], ids, truk=_truk("D 60 IZ"))).status_code == 200


async def test_minta_izin_untuk_roll_yang_bukan_muatannya_ditolak(klien, db, d):
    so, ids = await _siap(klien, db, d, "Izin Salah", 50)
    r = await klien.post(f"/api/outbound/so/{so['id']}/loading-check/minta-izin", headers=d["h_gdg"], json={"warehouse_id": d["wid"], "roll_ids": [*ids, "roll_entah"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "DAFTAR_BERUBAH" and not await db.notifications.count_documents({"type": "izin_muat", "doc_id": so["id"]})


# ── ikut truk selagi truknya diubah, dibatalkan, atau diberangkatkan orang lain ───────────────────────────────────────
@pytest.mark.parametrize("apa", ["ubah", "batal", "berangkat"])
async def test_kiriman_yang_baru_ikut_tidak_hilang_oleh_perubahan_truknya(klien, db, d, monkeypatch, apa):
    """Orang lain sudah membuka truknya, lalu kiriman kedua ikut tepat sebelum perubahannya ditulis."""
    from services import perjalanan_service as ps
    from services import terbit_sj
    s1, i1 = await _siap(klien, db, d, f"Balapan {apa}", 50)
    truk = _truk(f"D 7 {apa.upper()}")
    if apa == "batal":      # truk yang belum bersurat jalan
        r, = await pk.kiriman(klien, d, s1["id"])
        p = await pk.perjalanan(klien, d, {"mode": "own_fleet", "tanggal": hari(0), "alasan": "Satu truk", "vehicle_plate": truk["vehicle_plate"], "driver_name": truk["driver_name"], "warehouse_id": d["wid"]},
                                [{"order_id": s1["id"], "rencana_id": r["id"], "versi": r["versi"]}])
    else:
        assert (await _kirim(klien, d, s1["id"], i1, truk=truk)).status_code == 200
        await db.perjalanan_kirim.update_one({"muatan.order_id": s1["id"]}, FOTO)
        p, = await _jalan(db, s1["id"])
    s2, i2 = await _siap(klien, db, d, f"Menyusul {apa}", 40)
    asli, sudah = terbit_sj.pastikan_tuntas if apa != "berangkat" else ps._tidak_melebihi_jatah, []

    async def disela(*a):
        await asli(*a)
        if not sudah:
            sudah.append(1)
            sudah.append(await _kirim(klien, d, s2["id"], i2, truk=truk))
    with monkeypatch.context() as mp:
        mp.setattr(*((terbit_sj, "pastikan_tuntas") if apa != "berangkat" else (ps, "_tidak_melebihi_jatah")), disela)
        if apa == "ubah":
            m = p["muatan"][0]
            x = await klien.put(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"], json={"mode": "own_fleet", "tanggal": p["tanggal"], "vehicle_plate": "D 8 LAIN", "driver_name": "Pak Lain", "versi": p["versi"],
                                                                                                  "muatan": [{"id": m["id"], "order_id": m["order_id"], "rencana_id": m["rencana_id"]}]})
        elif apa == "batal":
            x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/batal", headers=d["h_log"], json={"alasan": "truknya mogok"})
        else:
            x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", headers=d["h_log"], json={})
    assert x.status_code == 409 and sudah[1].status_code == 200, (x.text, sudah[1].text)
    kini, = await _jalan(db, s2["id"])
    assert (kini["id"], kini["status"], len(kini["muatan"])) == (p["id"], "disusun", 2)


async def test_truk_bisa_dibatalkan_walau_kiriman_yang_sedang_ikut_mati_di_tengah(klien, db, d, monkeypatch):
    """Niatnya sudah menunjuk truk itu, tetapi kirimannya belum tercatat di muatannya: pembatalnya menuntaskan dulu, bukan tertahan."""
    from services import perjalanan_service as ps
    s1, _ = await _siap(klien, db, d, "Truk Dibatalkan", 50)
    r, = await pk.kiriman(klien, d, s1["id"])
    p = await pk.perjalanan(klien, d, {"mode": "own_fleet", "tanggal": hari(0), "alasan": "Satu truk", "vehicle_plate": "D 9 MATI", "driver_name": "Pak Uji", "warehouse_id": d["wid"]},
                            [{"order_id": s1["id"], "rencana_id": r["id"], "versi": r["versi"]}])
    s2, i2 = await _siap(klien, db, d, "Mati Selagi Ikut", 40)

    class Mati(BaseException):
        pass

    async def mati(*_a, **_k):
        raise Mati
    with monkeypatch.context() as mp:
        mp.setattr(ps, "ikutkan", mati)
        with pytest.raises(BaseException):
            await _kirim(klien, d, s2["id"], i2, truk=_truk("D 9 MATI"))
    await db.order_work_locks.delete_many({})
    x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/batal", headers=d["h_log"], json={"alasan": "truknya mogok"})
    assert x.status_code == 200, x.text
    assert not await db.niat_transaksi.count_documents({"isi.order_id": s2["id"], "gl_status": {"$in": ["pending", "failed"]}})
    assert (await _kirim(klien, d, s2["id"], i2, truk=_truk("D 9 MATI"))).status_code == 200
