"""G8-B — tugas: jawaban penerima, tugas tim, daftar periksa, delegasi, dan tautan dokumen yang ikut pagar dokumennya."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"


@pytest.fixture(scope="module")
async def o(db, akun, sesi):
    d = {}
    for nama, peran in (("ani", "sales"), ("budi", "sales"), ("gudang", "warehouse"), ("mgr", "manager"), ("mgr2", "manager")):
        d[nama] = await akun(peran)
        d[f"h_{nama}"] = await sesi(d[nama])
    await db.customers.insert_one({"id": "cust_ani", "name": "Toko Ani", "entity_id": KSC, "assigned_sales_id": d["ani"]["id"]})
    await db.sales_orders.insert_one({"id": "so_ani", "number": "KSC/SO-00901", "status": "confirmed", "entity_id": KSC,
                                      "customer_id": "cust_ani", "customer_name": "Toko Ani", "sales_id": d["ani"]["id"]})
    return d


async def _post(klien, h, jalur, **body):
    return await klien.post(f"/api/todo/{jalur}", headers=h, json=body)


async def _daftar(klien, h, **p):
    r = await klien.get("/api/todo/tasks", headers=h, params=p)
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def _beri(klien, o, kepada, **body):
    r = await _post(klien, o["h_mgr"], "tasks", **{"title": "Foto rak pajangan", "assignee_id": o[kepada]["id"], **body})
    assert r.status_code == 200, r.text
    return r.json()


async def test_tugas_dari_orang_lain_ditanya_diri_sendiri_tidak(klien, o):
    t = await _beri(klien, o, "budi")
    assert t["jawaban"] == "menunggu"
    r = await _post(klien, o["h_budi"], "tasks", title="Catatan sendiri")
    assert r.json()["jawaban"] == ""
    r = await _post(klien, o["h_budi"], f"tasks/{t['id']}/terima")
    assert r.status_code == 200 and r.json()["jawaban"] == "diterima"
    assert (await _post(klien, o["h_budi"], f"tasks/{t['id']}/terima")).status_code == 409     # tidak dijawab dua kali
    r = await _post(klien, o["h_budi"], f"tasks/{t['id']}/tolak", alasan="Tidak jadi")
    assert r.status_code == 409 and "sudah Anda terima" in r.json()["detail"]


async def test_menolak_wajib_alasan_dan_kembali_ke_pemberi(klien, o, db):
    t = await _beri(klien, o, "budi", title="Antar contoh kain")
    assert (await _post(klien, o["h_ani"], f"tasks/{t['id']}/tolak", alasan="x")).status_code == 404   # bukan penerimanya
    assert (await _post(klien, o["h_budi"], f"tasks/{t['id']}/tolak", alasan=" ")).status_code == 422
    r = await _post(klien, o["h_budi"], f"tasks/{t['id']}/tolak", alasan="Sedang di luar kota")
    assert r.status_code == 200 and (r.json()["jawaban"], r.json()["status"]) == ("ditolak", "terbuka")
    assert t["id"] not in [x["id"] for x in await _daftar(klien, o["h_budi"])], "yang sudah ditolak bukan giliran penolaknya"
    minta = {x["id"]: x for x in await _daftar(klien, o["h_mgr"], tampil="dibuat")}
    assert minta[t["id"]]["alasan_tolak"] == "Sedang di luar kota"
    assert await db.notifications.count_documents({"type": "todo_kabar", "recipient_user": o["mgr"]["id"]}) == 1
    r = await _post(klien, o["h_mgr"], f"tasks/{t['id']}/tugaskan", assignee_id=o["ani"]["id"])
    assert r.status_code == 200 and (r.json()["jawaban"], r.json()["alasan_tolak"]) == ("menunggu", "")


async def test_langsung_selesai_sama_dengan_menerima(klien, o):
    t = await _beri(klien, o, "budi", title="Langsung kerja")
    r = await _post(klien, o["h_budi"], f"tasks/{t['id']}/selesai")
    assert r.status_code == 200 and (r.json()["status"], r.json()["jawaban"]) == ("selesai", "diterima")
    assert t["id"] in [x["id"] for x in await _daftar(klien, o["h_budi"], tampil="selesai")]
    assert t["id"] in [x["id"] for x in await _daftar(klien, o["h_mgr"], tampil="selesai")]
    assert t["id"] not in [x["id"] for x in await _daftar(klien, o["h_ani"], tampil="selesai")]


async def test_daftar_periksa(klien, o):
    t = await _beri(klien, o, "budi", title="Siapkan pameran", daftar_periksa=["Meja", " ", "Spanduk"])
    assert [x["teks"] for x in t["daftar_periksa"]] == ["Meja", "Spanduk"] and t["periksa_total"] == 2
    b = t["daftar_periksa"][0]["id"]
    r = await _post(klien, o["h_budi"], f"tasks/{t['id']}/periksa/{b}", selesai=True)
    assert r.status_code == 200 and r.json()["periksa_selesai"] == 1 and r.json()["daftar_periksa"][0]["oleh"]
    assert (await _post(klien, o["h_budi"], f"tasks/{t['id']}/periksa/tidak_ada")).status_code == 404
    baru = [{"id": b, "teks": "Meja 2 buah"}, "Listrik"]
    r = await klien.patch(f"/api/todo/tasks/{t['id']}", headers=o["h_mgr"], json={"daftar_periksa": baru, "due_date": "2027-01-05"})
    j = r.json()
    assert r.status_code == 200 and [(x["teks"], x["selesai"]) for x in j["daftar_periksa"]] == [("Meja 2 buah", True), ("Listrik", False)]
    assert j["due_date"] == "2027-01-05"
    r = await klien.patch(f"/api/todo/tasks/{t['id']}", headers=o["h_budi"], json={"title": "Ganti"})
    assert r.status_code == 403
    r = await _post(klien, o["h_mgr"], "tasks", title="x", daftar_periksa=[f"butir {i}" for i in range(31)])
    assert r.status_code == 422


async def test_yang_meneruskan_tetap_memantau(klien, o):
    r = await _post(klien, o["h_mgr2"], "tasks", title="Rapikan arsip", assignee_id=o["mgr"]["id"])
    t = r.json()
    r = await _post(klien, o["h_mgr"], f"tasks/{t['id']}/tugaskan", assignee_id=o["budi"]["id"])
    assert r.status_code == 200, r.text
    assert t["id"] in [x["id"] for x in await _daftar(klien, o["h_mgr"], tampil="dibuat")]
    assert t["id"] in [x["id"] for x in await _daftar(klien, o["h_mgr2"], tampil="dibuat")]
    assert t["id"] in [x["id"] for x in await _daftar(klien, o["h_budi"])]


async def test_tautan_dokumen_ikut_pagar_dokumennya(klien, o, db):
    so = {"type": "sales_order", "id": "so_ani", "number": "nomor karangan"}
    t = await _beri(klien, o, "ani", title="Hubungi soal pesanan", doc_ref=so)
    assert t["doc_ref"]["number"] == "KSC/SO-00901", "nomor dibaca dari dokumennya, bukan dari kiriman layar"
    r = await _post(klien, o["h_mgr"], "tasks", title="x", assignee_id=o["budi"]["id"], doc_ref=so)
    assert r.status_code == 422 and "tidak bisa membuka dokumen" in r.json()["detail"]
    r = await _post(klien, o["h_budi"], "tasks", title="x", doc_ref=so)
    assert r.status_code == 404
    r = await _post(klien, o["h_mgr"], f"tasks/{t['id']}/tugaskan", assignee_id=o["budi"]["id"])
    assert r.status_code == 422
    assert (await _post(klien, o["h_mgr"], "tasks", title="x", doc_ref={"type": "sales_order", "id": "tidak_ada"})).status_code == 404
    # tautan ke tokonya memakai pagar toko
    toko = {"type": "customer", "id": "cust_ani"}
    assert (await _post(klien, o["h_ani"], "tasks", title="x", doc_ref=toko)).json()["doc_ref"]["number"] == "Toko Ani"
    assert (await _post(klien, o["h_budi"], "tasks", title="x", doc_ref=toko)).status_code == 404
