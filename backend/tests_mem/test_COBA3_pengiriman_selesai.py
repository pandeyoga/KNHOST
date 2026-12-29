"""COBA-3 — pengiriman yang sudah selesai ditemukan di tab Selesai dengan nomor pengirimannya (JLN), juga di unduhannya; pengiriman yang isinya
hanya surat jalan lama bisa dibatalkan, dan surat jalan lamanya tetap berlaku."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_alur as pa
from tests_mem.pembantu_alur import barang, buat_pengiriman, ke_transit, muat, siap, tekan
from tests_mem.pembantu_kirim import KSC, pesan, sj

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pa.buat_dunia(db, akun, sesi, kepala_admin)


async def _siap(klien, db, d, nama):
    a = await barang(db, d, nama, "woven", rol=(50,), ent=KSC)
    so = await pesan(klien, db, d, [(a, 50)], ent=KSC)
    await ke_transit(klien, d, "woven", so)
    k, = await siap(klien, d, so)
    return so, k


async def test_selesai_menyebut_dan_mencari_nomor_pengiriman(klien, db, d):
    so, k = await _siap(klien, db, d, "Selesai Dicari")
    p = await buat_pengiriman(klien, d, [muat(k)], mode="diambil", vehicle_plate="", driver_name="", foto=False)
    kode = (await db.perjalanan_kirim.find_one({"id": p["id"]}))["kode_ambil"]
    assert (await tekan(klien, d, p["id"], aksi="serahkan", kode=kode, nama_pengambil="Pak Joko"))["status"] == "selesai"
    krm = await db.logistics_deliveries.find_one({"perjalanan_id": p["id"]})

    async def cari(kata):
        r = await klien.get("/api/logistics/history", headers=d["h_log"], params={"q": kata})
        assert r.status_code == 200, r.text
        return [(x["number"], x["perjalanan_id"], x["perjalanan_number"]) for x in r.json()["rows"]]
    baris = (krm["number"], p["id"], p["number"])
    assert await cari(p["number"]) == [baris] and baris in await cari(so["number"]) and baris in await cari("")
    assert await cari("JLN-99999") == []
    from services.export_engine import DATASET_BY_ID, _search_clause
    klausa, _ = await _search_clause(DATASET_BY_ID["logistics_deliveries"], p["number"])
    assert [x["number"] async for x in db.logistics_deliveries.find(klausa)] == [krm["number"]]


async def test_pengiriman_berisi_surat_jalan_lama_saja_bisa_dibatalkan(klien, db, d):
    from services.shipment_service import dispatch_task
    so, _k = await _siap(klien, db, d, "Lama Saja")
    await dispatch_task(await db.wms_tasks.find_one({"order_id": so["id"], "status": {"$ne": "cancelled"}}, {"_id": 0}), None, "versi lama")      # FIXTURE: terbit sebelum alur ini
    lama, = await siap(klien, d, so)
    p = await buat_pengiriman(klien, d, [muat(lama)], db=db)
    assert p["muatan"][0]["surat"]["lama"] and p["muatan"][0]["surat"]["berlaku"]
    r = await klien.post(f"/api/logistics/perjalanan/{p['id']}/batal", headers=d["h_log"], json={"alasan": "Truknya rusak"})
    assert r.status_code == 200 and r.json()["status"] == "batal", r.text
    lagi, = await siap(klien, d, so)
    assert lagi["surat_lama"]["shipment_no"] == lama["surat_lama"]["shipment_no"] and [x["status"] for x in await sj(db, so["id"])][0] not in ("cancelled", "void")
