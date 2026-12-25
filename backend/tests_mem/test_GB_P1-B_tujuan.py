"""P1-B (G-2, A-1) — dua kiriman satu pesanan bisa dibedakan: alamat, penerima, tanggal, dan kurirnya disebut di tugas gudang, daftar ambil
(layar dan cetakan), Surat Pengambilan Barang, dan jendela periksa Admin Sales."""
from __future__ import annotations

import json

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import abc, barang, buat, hari, pesan, so_kini

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("tujuan"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


@pytest.fixture(scope="module")
async def terbagi(klien, db, d):
    """Pesanan tiga kiriman: alamat A (armada), Gudang Cimahi/Pak Dadang (kurir pelanggan), dan diambil sendiri."""
    a, b, c = [await barang(db, d, f"Katun {x}", rol=(50,)) for x in "ABC"]
    so = await pesan(klien, db, d, [(a, 50), (b, 50), (c, 50)], rencana=abc(d, a, b, c))
    return so, (a, b, c), [r["id"] for r in so["rencana_kirim"]]


async def test_tugas_gudang_menyebut_tujuan_kirimannya(klien, d, terbagi):
    so, (a, b, c), _ = terbagi
    r = await klien.get("/api/wms/tasks", headers=d["h_gdg"], params={"jenis": "keluar"})
    assert r.status_code == 200, r.text
    per = {t["product_id"]: t for t in r.json() if t.get("order_id") == so["id"]}
    assert (per[b]["alamat_tujuan"], per[b]["penerima"], per[b]["tanggal_kirim"], per[b]["kurir_rencana"]) == (
        "Gudang Cimahi, Jl. Cimahi No. 9, Cimahi", "Pak Dadang", hari(3), "Kurir pelanggan")
    assert per[a]["alamat_tujuan"] != per[b]["alamat_tujuan"] and per[a]["kurir_rencana"] == "Armada sendiri"
    assert (per[c]["alamat_tujuan"], per[c]["penerima"], per[c]["kurir_rencana"], per[c]["cara_kirim"]) == ("", "", "", "ambil")
    # daftar di komputer memakai keterangan yang sama
    k = {t["product_id"]: t for t in (await klien.get("/api/outbound/tasks", headers=d["h_gdg"])).json() if t.get("order_id") == so["id"]}
    assert k[b]["alamat_tujuan"] == per[b]["alamat_tujuan"] and k[b]["kiriman_ke"] == 2


async def test_pesanan_satu_kiriman_juga_menyebut_alamatnya(klien, db, d):
    a = await barang(db, d, "Katun Tunggal", rol=(50,))
    so = await pesan(klien, db, d, [(a, 50)], delivery_date=hari(2))
    t = next(t for t in (await klien.get("/api/wms/tasks", headers=d["h_gdg"], params={"jenis": "keluar"})).json() if t.get("order_id") == so["id"])
    assert t["alamat_tujuan"] and t["penerima"] and t["tanggal_kirim"] == hari(2) and "kiriman_ke" not in t


async def test_daftar_ambil_gabungan_dan_cetakannya_per_kiriman(klien, d, terbagi):
    so, (a, b, c), ids = terbagi
    pilih = {"kiriman": [{"order_id": so["id"], "rencana_id": r} for r in ids[:2]]}
    x = (await klien.post("/api/logistics/trip/picking-list", headers=d["h_log"], json=pilih)).json()
    assert [(k["rencana_id"], k["kiriman_ke"], k["penerima"], k["tanggal"]) for k in x["kiriman"]][1] == (ids[1], 2, "Pak Dadang", hari(3))
    assert {r["product_id"]: r["kiriman_ke"] for w in x["warehouses"] for r in w["rolls"]} == {a: 1, b: 2}
    cek = {r["rencana_id"]: r for r in (await klien.post("/api/logistics/trip/check", headers=d["h_log"], json=pilih)).json()["rows"]}
    assert cek[ids[1]]["alamat_tujuan"].startswith("Gudang Cimahi") and cek[ids[1]]["kurir"] == "Kurir pelanggan"
    from services.trip_service import dokumen_ambil
    teks = json.dumps(dokumen_ambil(x), ensure_ascii=False)
    assert "Gudang Cimahi, Jl. Cimahi No. 9, Cimahi" in teks and "Pak Dadang" in teks and "kiriman 2" in teks
    assert hari(3) not in teks, "tanggal di cetakan ditulis biasa"


async def test_surat_pengambilan_barang_menyebut_kirimannya(db, terbagi):
    so, _, _ = terbagi
    from services.pdf_resolvers import resolve_picking_list
    teks = json.dumps(await resolve_picking_list(await so_kini(db, so["id"]), db), ensure_ascii=False, default=str)
    assert "Gudang Cimahi, Jl. Cimahi No. 9, Cimahi" in teks and "Pak Dadang" in teks and "Diambil sendiri" in teks


async def test_jendela_periksa_menampilkan_semua_kiriman(klien, db, d):
    a, b, c = [await barang(db, d, f"Katun Periksa {x}", rol=(50,)) for x in "ABC"]
    r = await buat(klien, d, [(a, 50), (b, 50), (c, 50)], rencana=abc(d, a, b, c))
    assert r.status_code == 200, r.text
    oid = r.json()["id"]
    x = (await klien.get(f"/api/sales-orders/{oid}/verification", headers=d["adm"])).json()
    k = x["order_preview"]["kiriman"]
    assert [(i["kiriman_ke"], i["cara"], i["penerima"], i["tanggal"]) for i in k][1:] == [(2, "kirim", "Pak Dadang", hari(3)), (3, "ambil", "", hari(0))]
    assert k[1]["alamat_tujuan"].startswith("Gudang Cimahi") and k[1]["telepon"] and k[1]["kurir"] == "Kurir pelanggan"
    assert k[1]["baris"] == [{"product_name": "Katun Periksa B", "qty": 50, "unit": "meter"}] and k[2]["alamat_tujuan"] == ""
    alamat = next(c for c in x["checks"] if c["id"] == "alamat")
    assert alamat["ok"], alamat
    # alamat kiriman kedua yang kurang ikut menahan, dan disebut kirimannya
    await db.sales_orders.update_one({"id": oid}, {"$set": {"rencana_kirim.1.alamat.recipient_name": "", "rencana_kirim.1.alamat.phone": ""}})
    x = (await klien.get(f"/api/sales-orders/{oid}/verification", headers=d["adm"])).json()
    alamat = next(c for c in x["checks"] if c["id"] == "alamat")
    assert not alamat["ok"] and "kiriman 2" in alamat["detail"].lower(), alamat
    assert "Alamat & penerima lengkap" in x["blocking_gaps"]
