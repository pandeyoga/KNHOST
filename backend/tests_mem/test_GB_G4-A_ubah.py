"""G4-A langkah A — mengubah rencana kirim: sales sampai gudang mulai menyiapkan, logistik sampai truk berangkat (termasuk
kirim ↔ ambil sendiri, dengan alasan dan kabar ke sales)."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, abc, ambil_semua, barang, hari, pesan, so_kini, tugas

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _ubah(klien, h, oid, versi, rencana, **kw):
    return await klien.put(f"/api/sales-orders/{oid}/rencana-kirim", headers=h, json={"versi": versi, "rencana": rencana, **kw})


def _isi(r, **kw):
    """Kiriman yang dibaca layar → isian yang dikirim balik."""
    return {**{k: r[k] for k in ("id", "cara", "address_id", "lokasi_ambil", "tanggal", "kurir", "ongkir")},
            "baris": [{"line_id": b["line_id"], "qty": b["qty"]} for b in r["baris"]], **kw}


async def _tetapkan(klien, d, oid, r, h=None, **isi):
    return await klien.post(f"/api/logistics/rencana/{oid}/{r['id']}/tetapkan", headers=h or d["h_log"], json={"versi": r["versi"], **isi})


async def test_sales_memecah_pesanan_yang_sudah_dikonfirmasi(klien, db, d):
    a, b = await barang(db, d, "Rayon A"), await barang(db, d, "Rayon B")
    so = await pesan(klien, db, d, [(a, 100), (b, 50)])
    lihat = await pk.rencana(klien, d, so["id"])
    assert lihat["dipecah"] is False and len(lihat["rencana"]) == 1
    satu = lihat["rencana"][0]
    t = d["toko"][KSC]
    r = await _ubah(klien, d["h_sales"], so["id"], lihat["versi"], [
        _isi(satu, baris=[{"line_id": a, "qty": 50}], tanggal=hari(1)),
        {"baris": [{"line_id": a, "qty": 50}, {"line_id": b, "qty": 50}], "cara": "kirim", "address_id": t["b"], "tanggal": hari(4)}])
    assert r.status_code == 200, r.text
    isi = r.json()
    assert isi["dipecah"] and [(x["ke"], x["tanggal"], x["kota"]) for x in isi["rencana"]] == [(1, hari(1), satu["kota"]), (2, hari(4), "Cimahi")]
    ts = await tugas(db, so["id"])
    assert sorted((x["rencana_id"] == isi["rencana"][0]["id"], x["product_id"] == a, x["quantity"]) for x in ts) == [
        (False, False, 50), (False, True, 50), (True, True, 50)]
    # menggabung lagi: kembali satu kiriman, jumlah yang dicadangkan tetap
    r = await _ubah(klien, d["h_sales"], so["id"], isi["versi"], [_isi(satu)])
    assert r.status_code == 200 and not r.json()["dipecah"], r.text
    assert sum(x["quantity"] for x in await tugas(db, so["id"])) == 150


async def test_jumlah_kiriman_harus_sama_dengan_pesanan(klien, db, d):
    a = await barang(db, d, "Rayon Jumlah")
    so = await pesan(klien, db, d, [(a, 100)])
    lihat = await pk.rencana(klien, d, so["id"])
    r = await _ubah(klien, d["h_sales"], so["id"], lihat["versi"], [_isi(lihat["rencana"][0], baris=[{"line_id": a, "qty": 60}])])
    assert r.status_code == 400 and "40" in r.json()["detail"]["message"], r.text


async def test_gudang_sudah_mulai_kiriman_itu_terkunci_yang_lain_masih_bisa(klien, db, d):
    a, b, c = [await barang(db, d, f"Katun {x}") for x in "ABC"]
    so = await pesan(klien, db, d, [(a, 50), (b, 50), (c, 50)], rencana=abc(d, a, b, c))
    lihat = await pk.rencana(klien, d, so["id"])
    satu, dua, tiga = lihat["rencana"]
    await ambil_semua(klien, db, d, so["id"], rencana_id=satu["id"])
    baru = [_isi(satu, tanggal=hari(9)), _isi(dua), _isi(tiga)]
    r = await _ubah(klien, d["h_sales"], so["id"], lihat["versi"], baru)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "GUDANG_MULAI", r.text
    r = await _ubah(klien, d["h_sales"], so["id"], lihat["versi"], [_isi(satu), _isi(dua, tanggal=hari(9)), _isi(tiga)])
    assert r.status_code == 200, r.text
    assert [(x["tanggal"], x["boleh_diubah"]) for x in r.json()["rencana"]] == [(hari(1), False), (hari(9), True), (hari(0), True)]
    # layar lama menimpa: ditolak, tidak ada yang berubah
    r = await _ubah(klien, d["h_sales"], so["id"], lihat["versi"], baru)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "STATE_CHANGED"


async def test_sales_lain_tidak_bisa_mengubah(klien, db, d):
    a = await barang(db, d, "Katun Milik")
    so = await pesan(klien, db, d, [(a, 50)])
    lihat = await pk.rencana(klien, d, so["id"])
    r = await _ubah(klien, d["h_sales2"], so["id"], lihat["versi"], [_isi(lihat["rencana"][0], tanggal=hari(5))])
    assert r.status_code == 403, r.text


async def test_logistik_menetapkan_sesuai_rencana_tanpa_alasan(klien, db, d):
    a = await barang(db, d, "Katun Tetap")
    so = await pesan(klien, db, d, [(a, 50)], delivery_date=hari(2))
    satu = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    r = await _tetapkan(klien, d, so["id"], satu, kurir={"jenis": "armada"})
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["tanggal"], r.json()["kurir_label"]) == ("final", hari(2), "Armada sendiri")
    # orang kedua dengan layar lama: 409, tidak menimpa
    r = await _tetapkan(klien, d, so["id"], satu, h=d["h_log2"], tanggal=hari(6), alasan="Truk penuh")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "STATE_CHANGED", r.text
    assert (await so_kini(db, so["id"]))["delivery_date"] == hari(2)


async def test_logistik_mengubah_kirim_jadi_ambil_dengan_alasan(klien, db, d):
    a = await barang(db, d, "Katun Ambil")
    so = await pesan(klien, db, d, [(a, 50)], delivery_date=hari(2))
    await ambil_semua(klien, db, d, so["id"])           # gudang sudah menyiapkan: sales tidak bisa lagi, logistik masih bisa
    satu = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    r = await _tetapkan(klien, d, so["id"], satu, cara="ambil", lokasi_ambil=d["situs"])
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ALASAN_WAJIB", r.text
    r = await _tetapkan(klien, d, so["id"], satu, cara="ambil", lokasi_ambil=d["situs"], alasan="Toko datang sendiri sore ini")
    assert r.status_code == 200, r.text
    kini = await so_kini(db, so["id"])
    assert (kini["fulfillment_method"], kini["fulfillment_site_id"], r.json()["cara"]) == ("ambil", d["situs"], "ambil")
    kabar = await db.notifications.find_one({"recipient_user": d["sales"]["id"], "title": {"$regex": so["number"]}}, {"_id": 0}, sort=[("created_at", -1)])
    assert kabar and "Toko datang sendiri sore ini" in str(kabar)
    # dan kembali: ambil → kirim
    satu = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    r = await _tetapkan(klien, d, so["id"], satu, cara="kirim", address_id=d["toko"][KSC]["b"], alasan="Toko minta dikirim saja")
    assert r.status_code == 200 and (await so_kini(db, so["id"]))["shipping_address_id"] == d["toko"][KSC]["b"], r.text


async def test_sales_mengubah_sesudah_ditetapkan_logistik_diberi_tahu(klien, db, d):
    a = await barang(db, d, "Katun Ulang")
    so = await pesan(klien, db, d, [(a, 50)], delivery_date=hari(2))
    satu = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p = await pk.perjalanan(klien, d, pk.armada(d, tanggal=hari(2)), [{"order_id": so["id"], "rencana_id": satu["id"], "versi": satu["versi"]}])
    lihat = await pk.rencana(klien, d, so["id"])
    assert lihat["rencana"][0]["status"] == "final" and lihat["rencana"][0]["perjalanan"][0]["number"] == p["number"]
    r = await _ubah(klien, d["h_sales"], so["id"], lihat["versi"], [_isi(lihat["rencana"][0], address_id=d["toko"][KSC]["b"])], alasan="Toko pindah gudang")
    assert r.status_code == 200, r.text
    assert (r.json()["rencana"][0]["status"], r.json()["rencana"][0]["perjalanan"]) == ("rencana", [])
    assert (await db.perjalanan_kirim.find_one({"id": p["id"]}))["muatan"] == []
    assert await db.notifications.find_one({"type": "rencana_kirim_berubah", "title": {"$regex": so["number"]}})


async def test_papan_rencana_terlihat_sebelum_barang_diambil(klien, db, d):
    a, b, c = [await barang(db, d, f"Papan {x}") for x in "ABC"]
    so = await pesan(klien, db, d, [(a, 50), (b, 50), (c, 50)], rencana=abc(d, a, b, c))

    async def papan(**q):
        r = await klien.get("/api/logistics/rencana", headers=d["h_log"], params={"q": so["number"], **q})
        assert r.status_code == 200, r.text
        return r.json()
    isi = await papan()
    assert [(x["cara"], x["tanggal"], x["kota"], x["keadaan"]) for x in isi["items"]] == [
        ("ambil", hari(0), "Bandung", "rencana"), ("kirim", hari(1), isi["items"][1]["kota"], "rencana"), ("kirim", hari(3), "Cimahi", "rencana")]
    assert isi["counts"]["perlu"] == 3 and isi["total"] == 3
    assert [x["ke"] for x in (await papan(kota="Cimahi"))["items"]] == [2]
    assert [x["ke"] for x in (await papan(kurir="armada"))["items"]] == [1]
    assert [x["ke"] for x in (await papan(kapan="hari_ini"))["items"]] == [3]
    assert (await papan(kelompok="jalan"))["total"] == 0
    # sopir dan sales tidak melihat papan orang lain
    r = await klien.get("/api/logistics/rencana", headers=d["h_sales2"], params={"q": so["number"]})
    assert r.status_code == 403 or r.json()["total"] == 0


async def test_tugas_gudang_membawa_tanggal_dan_kota_kirimannya(klien, db, d):
    a, b, c = [await barang(db, d, f"Tugas {x}") for x in "ABC"]
    so = await pesan(klien, db, d, [(a, 50), (b, 50), (c, 50)], rencana=abc(d, a, b, c))
    from services import saringan_gudang as sg
    ts = {t["product_id"]: t for t in await sg.lengkapi_kirim(await tugas(db, so["id"]))}
    assert [(ts[x]["cara_kirim"], ts[x]["tanggal_kirim"], ts[x]["kota_tujuan"]) for x in (b, c)] == [
        ("kirim", hari(3), "Cimahi"), ("ambil", hari(0), "")]
    ids = await sg.saring_kirim({"order_id": so["id"]}, sg.SaringKirim(kota="Cimahi"))
    assert ids == [ts[b]["id"]]
