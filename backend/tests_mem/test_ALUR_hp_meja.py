"""ALUR-KIRIM — angka menu HP, antrean Meja Gudang, dan alat C5 membaca alur yang sama: yang lewat Transit dimuat di Transit, bukan di gudangnya."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests_mem import pembantu_alur as pa
from tests_mem.pembantu_alur import ambil, barang, bawa, siap, tiba
from tests_mem.pembantu_kirim import KANDA, KSC, pesan

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pa.buat_dunia(db, akun, sesi, kepala_admin)


async def _ringkas(klien, d, siapa):
    r = await klien.get("/api/wms/hp/ringkas", headers=d["h"][siapa])
    assert r.status_code == 200, r.text
    return {k: r.json()["jumlah"].get(k) for k in ("outbound", "pengiriman", "transfer")}


async def _c5(d, jenis, *gudang):
    from services import handheld_tasks as ht
    ctx = SimpleNamespace(entity_ids=[KSC, KANDA], pt_tugas=[KSC], warehouse_ids=[d["w"][g] for g in gudang], warehouses=[], wh_name=lambda w: w, user={"id": "u_uji"}, device={"id": "dev_uji"})
    return await ht.list_tasks(ctx, jenis)


async def test_angka_hp_c5_dan_meja_mengikuti_barangnya(klien, db, d):
    a, b = await barang(db, d, "Angka Woven", "woven"), await barang(db, d, "Angka Knit", "knitting", rol=(30,))
    so = await pesan(klien, db, d, [(a, 100), (b, 30)])
    assert await _ringkas(klien, d, "woven") == {"outbound": 1, "pengiriman": 0, "transfer": 0}
    assert (await _ringkas(klien, d, "transit"))["pengiriman"] == 0
    ids = await ambil(klien, d, "woven", so)
    assert not await _c5(d, "outbound_so", "woven")      # sudah diambil, tetapi dimuatnya di Transit
    y = await bawa(klien, d, "woven", so, ids)
    assert (await _ringkas(klien, d, "woven"))["outbound"] == 0, "yang sedang dibawa bukan lagi pekerjaan gudang asal"
    di = await _ringkas(klien, d, "transit")
    assert di["pengiriman"] == 1 and not di["transfer"]      # satu bawaan yang ditunggu, bukan di Pindah Gudang
    x = await _c5(d, "transfer_in", "transit")
    assert len(x) == 1 and so["number"] in x[0]["subtitle"]
    roll = await db.inventory_rolls.find_one({"id": ids[0]})
    kartu = await klien.get("/api/wms/hp/kartu-roll", params={"code": roll["roll_no"]}, headers=d["h"]["transit"])
    assert kartu.status_code == 200 and "terima_bawaan" in {t["key"] for t in kartu.json()["tindakan"]}, kartu.text
    await tiba(klien, d, y)
    assert (await _ringkas(klien, d, "transit"))["pengiriman"] == len(await siap(klien, d, so)) == 1
    assert [t["order_id"] for t in await _c5(d, "outbound_so", "transit")] == [so["id"]]
    m = await klien.get("/api/warehouse-admin/desk", headers=d["h_log"])
    assert m.status_code == 200, m.text
    q = {q["id"]: q for q in m.json()["queues"]}
    baris = [r for r in q["sj_belum_diangkut"]["rows"] if r["number"] == so["number"]]
    assert len(baris) == 1 and baris[0]["action_kind"] == "open" and "Gudang Knitting" in baris[0]["subtitle"]
    assert {r["title"] for r in q["outbound"]["rows"] if r["number"] == so["number"]} == {(await db.products.find_one({"id": b}))["name"]}      # tinggal yang masih harus diambil
    # sesudah berangkat tidak ada yang tertinggal di antrean mana pun
    k = (await siap(klien, d, so))[0]
    p = await pa.buat_pengiriman(klien, d, [pa.muat(k)], db=db)
    assert (await _ringkas(klien, d, "transit"))["pengiriman"] == 1, "sudah dibuatkan pengiriman, truknya belum jalan"
    await pa.tekan(klien, d, p["id"], tahap="berangkat")
    assert (await _ringkas(klien, d, "transit"))["pengiriman"] == 0
    m = {q["id"]: q for q in (await klien.get("/api/warehouse-admin/desk", headers=d["h_log"])).json()["queues"]}
    assert not [r for r in m["sj_belum_diangkut"]["rows"] if so["number"] in r["number"]]


async def test_soreang_dimuat_di_gudangnya(klien, db, d):
    a = await barang(db, d, "Angka Soreang", "soreang")
    so = await pesan(klien, db, d, [(a, 100)])
    await ambil(klien, d, "soreang", so)
    assert [t["order_id"] for t in await _c5(d, "outbound_so", "soreang")] == [so["id"]]
    assert (await _ringkas(klien, d, "soreang"))["pengiriman"] == 1
    for siapa, transit in (("transit", True), ("soreang", False), ("dua", False)):
        assert (await klien.get("/api/wms/hp/ringkas", headers=d["h"][siapa])).json()["di_transit"] is transit


async def test_gudang_bergerbang_tanpa_alat_diberi_peringatan(klien, db, d, kepala_admin):
    """Gudangnya dinyatakan bergerbang tetapi alat pintu keluarnya belum diisi: surat jalan terbit saat Berangkat, dan layarnya mengatakannya."""
    a = await barang(db, d, "Gerbang Kosong", "soreang")
    so = await pesan(klien, db, d, [(a, 100)])
    await ambil(klien, d, "soreang", so)
    w = await db.warehouses.find_one({"id": d["w"]["soreang"]})

    async def efektif():
        return {x["id"]: x for x in (await klien.get("/api/warehouses?scope=all", headers=kepala_admin)).json()}[w["id"]]["jalur_kirim_efektif"]
    assert (await efektif())["lewat_gerbang"] and not (await efektif())["peringatan"]
    await db.warehouses.update_one({"id": w["id"]}, {"$set": {"gate_config.pairs": []}})
    try:
        x = await efektif()
        assert not x["lewat_gerbang"] and "Gudang Soreang belum punya alat" in x["peringatan"] and "terbit saat Berangkat" in x["peringatan"]
        k, = await siap(klien, d, so)
        p = await pa.buat_pengiriman(klien, d, [pa.muat(k)], tempat="soreang", db=db)
        assert p["peringatan_gerbang"] == x["peringatan"] and p["tombol"]["aksi"] == "berangkat"
        p = await pa.tekan(klien, d, p["id"], tahap="berangkat")
        assert p["status"] == "berangkat" and not p["peringatan_gerbang"]
    finally:
        await db.warehouses.update_one({"id": w["id"]}, {"$set": {"gate_config": w["gate_config"]}})
