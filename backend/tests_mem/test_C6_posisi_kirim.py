"""C6 — pesanan yang dikirim bertahap: dipesan, terkirim, dan sisanya dari satu perhitungan (`services/posisi_kirim.py`), sama di semua tempat."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_alur as pa
from tests_mem.pembantu_alur import ambil, barang, bawa, buat_pengiriman, ke_transit, muat, siap, tekan, tiba
from tests_mem.pembantu_kirim import pesan, so_kini

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pa.buat_dunia(db, akun, sesi, kepala_admin)


async def posisi(db, so):
    from services import posisi_kirim
    return (await posisi_kirim.banyak([await so_kini(db, so["id"])]))[so["id"]]


def isi(p):
    return {b["kunci"]: (b["roll"], [j["qty"] for j in b["jumlah"]]) for b in p["bagian"]}


def kepala(p):
    return tuple(p[k]["roll"] for k in ("dipesan", "terkirim", "belum_terkirim"))


async def _pesanan(klien, db, d, nama, woven=(50, 51, 52), knit=(30, 31)):
    a, b = await barang(db, d, f"{nama} Woven", "woven", rol=woven), await barang(db, d, f"{nama} Knit", "knitting", rol=knit)
    return await pesan(klien, db, d, [(a, sum(woven)), (b, sum(knit))]), a, b


async def test_dua_gudang_berangkat_sebagian_dari_ambil_sampai_diterima(klien, db, d):
    so, a, b = await _pesanan(klien, db, d, "Bertahap")
    assert isi(await posisi(db, so)) == {"gudang": (5, [214])} and kepala(await posisi(db, so)) == (5, 0, 5)
    woven = await ambil(klien, d, "woven", so)
    assert isi(await posisi(db, so)) == {"gudang": (5, [214])}, "diambil di gudang penyimpanan belum sampai di tempat muatnya"
    y = await bawa(klien, d, "woven", so, woven)
    assert isi(await posisi(db, so)) == {"dibawa": (3, [153]), "gudang": (2, [61])}
    await tiba(klien, d, y)
    assert isi(await posisi(db, so)) == {"dimuat": (3, [153]), "gudang": (2, [61])}
    k = (await siap(klien, d, so))[0]
    dua = [r["roll_id"] for r in sorted(k["rolls"], key=lambda r: r["panjang"])[:2]]      # 50 dan 51: truknya baru membawa dua roll
    p = await buat_pengiriman(klien, d, [muat(k, dua)], db=db)
    assert kepala(await posisi(db, so)) == (5, 0, 5), "sudah dimasukkan pengiriman tetapi truknya belum jalan"
    await tekan(klien, d, p["id"], roll_ids=dua)
    x = await posisi(db, so)
    assert isi(x) == {"jalan": (2, [101]), "dimuat": (1, [52]), "gudang": (2, [61])} and kepala(x) == (5, 2, 3)
    assert {r["product_id"]: kepala(r) for r in x["barang"]} == {a: (3, 2, 1), b: (2, 0, 2)}

    # semua tempat menjawab sama
    r = (await klien.get(f"/api/sales-orders/{so['id']}/rencana-kirim", headers=d["h_log"])).json()["posisi"]
    assert {k: r[k] for k in x} == x and [(z["ke"], z["roll"], z["label"]) for z in r["kiriman"]] == [(1, 2, "Di jalan")]
    j = (await klien.get(f"/api/sales-orders/{so['id']}/journey", headers=d["h_log"])).json()
    assert j["posisi"]["bagian"] == x["bagian"] and "Terkirim 2 roll, sisa 3 roll" in next(s for s in j["steps"] if s["key"] == "dikirim")["detail"] and next(s for s in j["steps"] if s["key"] == "disiapkan")["detail"] == "2 roll masih disiapkan"
    baris = next(o for o in (await klien.get("/api/sales-orders", headers=d["h_log"], params={"page": 1, "page_size": 50})).json()["items"] if o["id"] == so["id"])
    assert baris["posisi"] == {k: x[k] for k in ("dipesan", "terkirim", "belum_terkirim", "bagian")}
    r = (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"])).json()
    assert r["muatan"][0]["posisi"]["bagian"] == x["bagian"]

    # sampai di toko, lalu sisanya menyusul
    kirim = await db.logistics_deliveries.find_one({"perjalanan_id": p["id"]})
    r = (await klien.get(f"/api/logistics/deliveries/{kirim['id']}", headers=d["h_log"])).json()
    assert r["posisi"] == [{"order_id": so["id"], "order_number": so["number"], **{k: x[k] for k in ("dipesan", "terkirim", "belum_terkirim", "bagian")}}]
    await db.shipments.update_many({"order_id": so["id"]}, {"$set": {"logistics_status": "delivered"}})
    assert isi(await posisi(db, so)) == {"diterima": (2, [101]), "dimuat": (1, [52]), "gudang": (2, [61])}
    await db.shipments.update_many({"order_id": so["id"]}, {"$set": {"logistics_status": "failed"}})
    x = await posisi(db, so)
    assert isi(x)["gagal"] == (2, [101]) and kepala(x) == (5, 0, 5), "yang gagal diantar masih harus dikirim lagi"


async def test_angkanya_sama_dengan_status_pesanan_dan_papan_logistik(klien, db, d):
    """Tiga hitungan lama (`fulfillment` pesanan, papan rencana kirim, surat jalan) menjawab sama selama suratnya terbit saat truknya berangkat."""
    from services import rencana_keadaan
    so, *_ = await _pesanan(klien, db, d, "Sama")
    await ke_transit(klien, d, "woven", so)
    k = (await siap(klien, d, so))[0]
    p = await buat_pengiriman(klien, d, [muat(k)], db=db)
    await tekan(klien, d, p["id"], roll_ids=[r["roll_id"] for r in k["rolls"]])
    x, kini = await posisi(db, so), await so_kini(db, so["id"])
    terkirim, sisa = (sum(j["qty"] for j in x[k]["jumlah"]) for k in ("terkirim", "belum_terkirim"))
    assert (terkirim, sisa) == (kini["fulfillment"]["shipped_qty"], kini["fulfillment"]["remaining_qty"]) == (153, 61)
    r = (await rencana_keadaan.satu_pesanan(kini))[0]
    assert terkirim == sum(b["qty_dasar"] for b in [*r["sampai"], *r["jalan"]]) and sisa == sum(b["qty_dasar"] for b in r["belum_berangkat"])


async def test_soreang_surat_terbit_sebelum_truk_jalan_belum_terkirim(klien, db, d):
    a = await barang(db, d, "Soreang Posisi", "soreang", rol=(40, 41))
    so = await pesan(klien, db, d, [(a, 81)])
    await ambil(klien, d, "soreang", so)
    assert isi(await posisi(db, so)) == {"dimuat": (2, [81])}, "satu gudang tanpa Transit: yang diambil sudah di tempat muatnya"
    k = (await siap(klien, d, so))[0]
    p = await buat_pengiriman(klien, d, [muat(k)], tempat="soreang", db=db)
    await tekan(klien, d, p["id"], tahap="surat_jalan")
    assert isi(await posisi(db, so)) == {"dimuat": (2, [81])} and kepala(await posisi(db, so)) == (2, 0, 2)
    await tekan(klien, d, p["id"])
    assert isi(await posisi(db, so)) == {"jalan": (2, [81])}
    j = (await klien.get(f"/api/sales-orders/{so['id']}/journey", headers=d["h_log"])).json()
    assert {x["key"]: x["detail"] for x in j["steps"]}["disiapkan"] == "Semua barangnya sudah disiapkan"


def _so(**k):
    return {"id": "so", "status": "partially_shipped", "allocations": [], **k}


def _hitung(so, tugas=(), sj=(), retur=(), dibawa=(), jalur=None):
    from services import posisi_kirim as pk
    h = pk._Hitung()
    pk._surat(h, so, list(sj), list(retur))
    pk._tugas(h, so, list(tugas), jalur or {}, set(dibawa))
    pk._pesanan(h, so, list(tugas))
    return pk._susun(so, h, pk._dipesan(h, so))


def _sj(i, rolls, **k):
    return {"id": i, "product_id": "p", "qty": sum(n for _r, n in rolls), "rolls": [{"roll_id": r, "length": n} for r, n in rolls], "status": "dispatched", "logistics_status": "delivered", **k}


def test_retur_menunggu_stok_dan_sisa_ditutup():
    barang = {"product_id": "p", "product_name": "Katun", "quantity": 300, "base_quantity": 300, "unit": "yard", "base_unit": "yard"}
    sj = _sj("s1", [("r1", 50), ("r2", 50), ("r3", 50)])
    # satu roll kembali utuh, satu kembali sebagian: yang sebagian tetap satu roll di toko
    retur = {"items": [{"product_id": "p", "roll_ids": ["r1", "r2"], "roll_qtys": {"r1": 50, "r2": 10}}]}
    x = _hitung(_so(items=[barang], backorders=[{"product_id": "p", "backorder_qty": 150, "status": "open"}]), sj=[sj], retur=[retur])
    assert isi(x) == {"diterima": (2, [90]), "diretur": (1, [60]), "stok": (None, [150])}
    assert x["dipesan"] == {"roll": None, "jumlah": [{"qty": 300, "unit": "yard"}]} and x["terkirim"]["roll"] == 3 and x["belum_terkirim"] == {"roll": None, "jumlah": [{"qty": 150, "unit": "yard"}]}
    # surat lama yang diterimanya tidak pernah dicatat: yang kembali tetap terbaca, juga retur lama yang tidak menyebut rollnya
    x = _hitung(_so(items=[barang]), sj=[{**sj, "logistics_status": ""}], retur=[retur, {"items": [{"product_id": "p", "quantity_returned": 5}]}])
    assert isi(x) == {"diretur": (1, [65]), "keluar": (2, [85])}
    # tokonya menyebut 6 roll: tiga yang belum ada = yang menunggu stok
    x = _hitung(_so(items=[{**barang, "qty_rolls": 6}], backorders=[{"product_id": "p", "backorder_qty": 150, "status": "open"}]), sj=[sj])
    assert kepala(x) == (6, 3, 3) and isi(x)["stok"] == (3, [150])
    # sisanya ditutup: yang dipesan tetap jumlah semula
    x = _hitung(_so(items=[{**barang, "base_quantity": 150, "quantity": 150, "base_quantity_ordered_original": 300, "quantity_ordered_original": 300, "qty_rolls": 3, "qty_rolls_ordered_original": 6}],
                    closed_short={"at": "x"}, closed_lines=[{"product_id": "q", "product_name": "Linen", "quantity": 40, "base_quantity": 40, "unit": "yard", "qty_rolls": 1}]), sj=[sj])
    assert isi(x) == {"diterima": (3, [150]), "ditutup": (4, [190])} and kepala(x) == (7, 3, 0)


def test_surat_lama_tanpa_perjalanan_dan_tugas_yang_sudah_ditutup():
    """Data sebelum ALUR-KIRIM: suratnya terbit, truknya tidak pernah dicatat → tetap terkirim (sama dengan status pesanan). Tugas yang ditutup ke jumlah
    terkirimnya tidak menyisakan barang, walau pindaiannya lebih banyak."""
    barang = {"product_id": "p", "product_name": "Katun", "quantity": 50, "base_quantity": 50, "base_quantity_ordered_original": 100, "unit": "yard", "base_unit": "yard"}
    sj, pindai = _sj("s1", [("r1", 50)], logistics_status=""), [{"scan_type": "pick", "roll_id": r, "actual_qty": 50} for r in ("r1", "r2")] + [{"scan_type": "dispatch", "rolls": ["r1"]}]
    tugas = {"id": "t", "product_id": "p", "warehouse_id": "w", "status": "dispatched", "quantity": 50, "picked_qty": 100, "shipped_qty": 50, "scan_log": pindai, "allocation_id": "a"}
    x = _hitung(_so(status="shipped", items=[barang], closed_short={"at": "x"}), sj=[sj], tugas=[tugas])
    assert isi(x) == {"keluar": (1, [50]), "ditutup": (None, [50])} and x["belum_terkirim"] == {"roll": 0, "jumlah": []}


def test_satuan_berbeda_tidak_dijumlahkan_dan_roll_di_dua_tugas_dihitung_sekali():
    dua = [{"product_id": "p", "quantity": 100, "base_quantity": 100, "unit": "yard"}, {"product_id": "k", "quantity": 20, "base_quantity": 20, "unit": "kg"}]
    pindai = [{"scan_type": "pick", "roll_id": "r1", "actual_qty": 50}]
    x = _hitung(_so(items=dua), jalur={"w": {"cara": "transit"}}, tugas=[
        {"id": "t1", "product_id": "p", "warehouse_id": "tr", "status": "picked", "quantity": 50, "picked_qty": 50, "scan_log": pindai, "allocation_id": "a"},
        {"id": "t2", "product_id": "k", "warehouse_id": "w", "status": "created", "quantity": 20, "picked_qty": 0, "scan_log": [], "allocation_id": "b"}], dibawa=[])
    assert x["belum_terkirim"] == {"roll": None, "jumlah": [{"qty": 50, "unit": "yard"}, {"qty": 20, "unit": "kg"}]} and isi(x)["dimuat"] == (1, [50])
