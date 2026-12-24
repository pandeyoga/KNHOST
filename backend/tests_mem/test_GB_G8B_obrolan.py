"""G8-B — obrolan dokumen, tugas, dan kanal: ikut pagar ruangnya, sebut hanya yang boleh membuka, berkas sah dan berpagar."""
from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


@pytest.fixture(scope="module")
async def o(db, akun, sesi, tmp_path_factory):
    from pathlib import Path

    from services import storage_service
    lama = storage_service.STORAGE_DIR
    storage_service.STORAGE_DIR = Path(tmp_path_factory.mktemp("berkas"))
    d = {}
    for nama, peran, ent in (("ani", "sales", KSC), ("budi", "sales", KSC), ("gudang", "warehouse", KSC), ("mgr", "manager", KSC),
                             ("kanda", "sales_admin", KANDA), ("desain", "designer", KSC)):
        d[nama] = await akun(peran, entitas=(ent,))
        d[f"h_{nama}"] = await sesi(d[nama], entitas=ent)
    await db.customers.insert_one({"id": "cust_ani", "name": "Toko Ani", "entity_id": KSC, "assigned_sales_id": d["ani"]["id"]})
    await db.sales_orders.insert_one({"id": "so_ani", "number": "KSC/SO-00901", "status": "confirmed", "entity_id": KSC,
                                      "customer_id": "cust_ani", "customer_name": "Toko Ani", "sales_id": d["ani"]["id"]})
    yield d
    storage_service.STORAGE_DIR = lama


async def _kirim(klien, h, ruang, teks="", sebut=(), berkas=()):
    return await klien.post(f"/api/kerja/obrolan/{ruang}", headers=h, data={"teks": teks, "sebut": json.dumps(list(sebut))},
                            files=[("berkas", b) for b in berkas] or None)


async def test_obrolan_dokumen_ikut_pagar_dokumennya(klien, o):
    ruang = "sales_order/so_ani"
    r = await _kirim(klien, o["h_ani"], ruang, "Pelanggan minta dikirim pagi")
    assert r.status_code == 200, r.text
    j = (await klien.get(f"/api/kerja/obrolan/{ruang}", headers=o["h_mgr"])).json()
    assert [x["teks"] for x in j["items"]] == ["Pelanggan minta dikirim pagi"] and j["judul"] == "Pesanan KSC/SO-00901"
    assert j["items"][0]["milik_saya"] is False
    assert (await klien.get(f"/api/kerja/obrolan/{ruang}", headers=o["h_budi"])).status_code == 403     # pesanan sales lain
    assert (await klien.get(f"/api/kerja/obrolan/{ruang}", headers=o["h_kanda"])).status_code == 404    # PT lain
    assert (await _kirim(klien, o["h_budi"], ruang, "x")).status_code == 403
    assert (await klien.get("/api/kerja/obrolan/jenis_ngawur/so_ani", headers=o["h_mgr"])).status_code == 404


async def test_menyebut_hanya_yang_boleh_membuka(klien, o, db):
    ruang = "sales_order/so_ani"
    r = await _kirim(klien, o["h_mgr"], ruang, "tolong cek", [o["budi"]["id"]])
    assert r.status_code == 422 and "tidak bisa disebut" in r.json()["detail"]
    r = await _kirim(klien, o["h_mgr"], ruang, "tolong cek harganya", [o["ani"]["id"]])
    assert r.status_code == 200 and r.json()["sebut"] == [{"id": o["ani"]["id"], "name": o["ani"]["name"]}]
    n = await db.notifications.find_one({"type": "obrolan_sebut", "recipient_user": o["ani"]["id"]})
    assert (n["doc_type"], n["doc_id"]) == ("sales_order", "so_ani")
    assert "harganya" not in n["title"] + n["body"], "isi pesan tidak disalin ke notifikasi"
    ids = [x["id"] for x in (await klien.get(f"/api/kerja/obrolan/{ruang}/orang", headers=o["h_mgr"], params={"q": "uji"})).json()["items"]]
    assert o["ani"]["id"] in ids and not {o["budi"]["id"], o["kanda"]["id"], o["mgr"]["id"]} & set(ids)


async def test_obrolan_tugas_menyatu_dengan_komentar_lama(klien, o, db):
    t = (await klien.post("/api/todo/tasks", headers=o["h_mgr"], json={"title": "Cek stok", "assignee_id": o["gudang"]["id"]})).json()
    await klien.post(f"/api/todo/tasks/{t['id']}/komentar", headers=o["h_mgr"], json={"text": "komentar lama"})
    ruang = f"tugas/{t['id']}"
    r = await _kirim(klien, o["h_gudang"], ruang, "Sudah saya hitung", berkas=[("foto.png", PNG, "image/png")])
    assert r.status_code == 200, r.text
    j = (await klien.get(f"/api/kerja/obrolan/{ruang}", headers=o["h_mgr"])).json()
    assert [x["teks"] for x in j["items"]] == ["komentar lama", "Sudah saya hitung"]
    d = (await klien.get(f"/api/todo/tasks/{t['id']}", headers=o["h_mgr"])).json()
    assert d["jumlah_komentar"] == 2
    assert await db.notifications.count_documents({"type": "todo_kabar", "recipient_user": o["mgr"]["id"]}) == 1
    # yang tidak ada urusannya tidak bisa membuka; yang disebut ikut memantau
    assert (await klien.get(f"/api/kerja/obrolan/{ruang}", headers=o["h_ani"])).status_code == 404
    assert (await _kirim(klien, o["h_mgr"], ruang, "Ani ikut ya", [o["ani"]["id"]])).status_code == 200
    assert (await klien.get(f"/api/kerja/obrolan/{ruang}", headers=o["h_ani"])).status_code == 200
    assert t["id"] not in [x["id"] for x in (await klien.get("/api/todo/tasks", headers=o["h_ani"])).json()["items"]]
    o["ruang"], o["pesan"] = ruang, r.json()


async def test_berkas_berpagar_dan_diperiksa(klien, o):
    p, b = o["pesan"], o["pesan"]["berkas"][0]
    assert "path" not in b
    r = await klien.get(f"/api/kerja/berkas/{p['id']}/{b['id']}", headers=o["h_mgr"])
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert (await klien.get(f"/api/kerja/berkas/{p['id']}/{b['id']}", headers=o["h_budi"])).status_code == 404
    for nama, isi, jenis in (("a.exe", b"MZ", "application/octet-stream"), ("palsu.png", b"bukan gambar", "image/png"),
                             ("besar.png", PNG + b"0" * (10 * 1024 * 1024), "image/png")):
        r = await _kirim(klien, o["h_gudang"], o["ruang"], "x", berkas=[(nama, isi, jenis)])
        assert r.status_code == 422, (nama, r.text)
    assert (await _kirim(klien, o["h_gudang"], o["ruang"], "  ")).status_code == 422
    assert (await _kirim(klien, o["h_gudang"], o["ruang"], "x" * 2001)).status_code == 422


async def test_hapus_pesan_sendiri(klien, o):
    p = o["pesan"]
    assert (await klien.post(f"/api/kerja/pesan/{p['id']}/hapus", headers=o["h_mgr"])).status_code == 403
    r = await klien.post(f"/api/kerja/pesan/{p['id']}/hapus", headers=o["h_gudang"])
    assert r.status_code == 200 and (r.json()["dihapus"], r.json()["teks"], r.json()["berkas"]) == (True, "", [])
    b = p["berkas"][0]["id"]
    assert (await klien.get(f"/api/kerja/berkas/{p['id']}/{b}", headers=o["h_gudang"])).status_code == 404


async def test_halaman_pesan_lama(klien, o, db):
    await db.kerja_pesan.insert_many([{"id": f"kps_{i:03d}", "ruang_tipe": "sales_order", "ruang_id": "so_ani", "teks": f"p{i}",
                                       "at": f"2026-01-01T00:{i:02d}:00", "by_id": "x", "by_name": "X"} for i in range(55)])
    j = (await klien.get("/api/kerja/obrolan/sales_order/so_ani", headers=o["h_mgr"])).json()
    assert len(j["items"]) == 50 and j["masih_ada"] is True
    j2 = (await klien.get("/api/kerja/obrolan/sales_order/so_ani", headers=o["h_mgr"], params={"sebelum": j["items"][0]["at"]})).json()
    assert j2["masih_ada"] is False and not {x["id"] for x in j["items"]} & {x["id"] for x in j2["items"]}


async def test_kanal_menurut_lokasi_dan_orang(klien, o, db):
    await db.warehouse_sites.insert_one({"id": "site_uji", "name": "Rancamalang Uji"})
    await db.users.update_one({"id": o["gudang"]["id"]}, {"$set": {"location_site_ids": ["site_uji"]}})
    isi = {"nama": "Gudang Rancamalang", "cakupan": "lokasi", "lokasi_ids": ["site_uji"]}
    assert (await klien.post("/api/kerja/kanal", headers=o["h_ani"], json=isi)).status_code == 403
    r = await klien.post("/api/kerja/kanal", headers=o["h_mgr"], json=isi)
    assert r.status_code == 200, r.text
    k = r.json()["id"]
    assert (await klien.post("/api/kerja/kanal", headers=o["h_mgr"], json=isi)).status_code == 409
    assert (await klien.post("/api/kerja/kanal", headers=o["h_mgr"], json={"nama": "Kosong", "cakupan": "orang"})).status_code == 422
    assert (await _kirim(klien, o["h_mgr"], f"kanal/{k}", "Kontainer datang jam 2")).status_code == 200
    kanal = (await klien.get("/api/kerja/kanal", headers=o["h_gudang"])).json()
    assert [(x["nama"], x["belum_dibaca"]) for x in kanal["items"]] == [("Gudang Rancamalang", True)] and not kanal["boleh_kelola"]
    assert (await klien.get(f"/api/kerja/obrolan/kanal/{k}", headers=o["h_gudang"])).json()["items"][0]["teks"] == "Kontainer datang jam 2"
    assert (await klien.get("/api/kerja/kanal", headers=o["h_gudang"])).json()["items"][0]["belum_dibaca"] is False
    assert (await klien.get("/api/kerja/kanal", headers=o["h_ani"])).json()["items"] == []
    assert (await klien.get(f"/api/kerja/obrolan/kanal/{k}", headers=o["h_ani"])).status_code == 404
    r = await klien.patch(f"/api/kerja/kanal/{k}", headers=o["h_mgr"], json={"cakupan": "orang", "anggota_ids": [o["ani"]["id"]]})
    assert r.status_code == 200, r.text
    assert (await klien.get(f"/api/kerja/obrolan/kanal/{k}", headers=o["h_ani"])).status_code == 200
    assert (await klien.get(f"/api/kerja/obrolan/kanal/{k}", headers=o["h_gudang"])).status_code == 404
