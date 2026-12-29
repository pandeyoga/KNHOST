"""Pesanan yang sudah dilepas ke gudang tetapi tugas ambilnya tidak pernah lahir (data lama): disebut `scripts/lapor_pesanan_terjebak.py
--tanpa-tugas` beserta cara melengkapinya, dan caranya memang berhasil. Skripnya tidak menulis apa pun."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from core_utils import now_iso
from pembantu_prn import larik_tapis
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, ambil_semua, barang, pesan, so_kini, tugas

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import lapor_pesanan_terjebak as skrip  # noqa: E402

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _dua_barang(klien, db, d, nama):
    a, b = await barang(db, d, f"{nama} A", rol=(50, 50)), await barang(db, d, f"{nama} B", rol=(50, 50))
    return a, b, await pesan(klien, db, d, [(a, 100), (b, 100)])


async def _hapus_tugas(db, so, pid=None):
    await db.wms_tasks.delete_many({"order_id": so["id"], **({"product_id": pid} if pid else {})})


async def test_yang_disebut_dan_yang_tidak(klien, db, d):
    a, b, semua = await _dua_barang(klien, db, d, "Tanpa Tugas")
    await _hapus_tugas(db, semua)
    _a, b2, sebagian = await _dua_barang(klien, db, d, "Kurang Satu")
    await _hapus_tugas(db, sebagian, b2)
    _a, _b, tertahan = await _dua_barang(klien, db, d, "Tertahan Bayar")
    await _hapus_tugas(db, tertahan)
    await db.sales_orders.update_one({"id": tertahan["id"]}, {"$set": {"tugas_tertahan": {"sejak": now_iso(), "sebab": ["bayar"], "alokasi": [], "lengkap": True}}})
    _a, _b, jalan = await _dua_barang(klien, db, d, "Sedang Diteruskan")
    await _hapus_tugas(db, jalan)
    await db.sales_orders.update_one({"id": jalan["id"]}, {"$set": {"lepas_lanjut": {"sejak": now_iso(), "sebab": "uji"}}})
    _a, _b, sehat = await _dua_barang(klien, db, d, "Sehat")
    a3, b3, terlanjur = await _dua_barang(klien, db, d, "Terlanjur")
    await _hapus_tugas(db, terlanjur, b3)
    await db.sales_orders.update_one({"id": terlanjur["id"]}, {"$set": {"status": "shipped"}})
    _a, _b, lama = await _dua_barang(klien, db, d, "Keluar Tanpa Tugas")      # barangnya memang sudah tidak di gudang
    await _hapus_tugas(db, lama)
    await db.inventory_rolls.update_many({"reserved_ref.id": lama["id"]}, {"$set": {"status": "delivered"}})
    await db.sales_orders.update_one({"id": lama["id"]}, {"$set": {"status": "shipped"}})
    batal = await pesan(klien, db, d, [(await barang(db, d, "Belum Disetujui", rol=(50,)), 50)], jadi=False)
    sebelum = {k: [x async for x in db[k].find({}, {"_id": 0})] for k in ("sales_orders", "wms_tasks", "inventory_rolls")}
    rows = {r["id"]: r for r in await skrip.lapor(KSC, tanpa_tugas=True)}
    assert set(rows) == {semua["id"], sebagian["id"], jalan["id"], terlanjur["id"]} and not {sehat["id"], tertahan["id"], lama["id"], batal["id"]} & set(rows)
    x = rows[semua["id"]]
    assert (x["sebab"], x["terkunci"], x["jalan_keluar"]) == (skrip.TANPA_TUGAS, 200, skrip.UBAH) and "Tanpa Tugas A 100 meter, Tanpa Tugas B 100 meter" == x["barang"]
    assert rows[sebagian["id"]]["barang"] == "Kurang Satu B 100 meter" and rows[jalan["id"]]["jalan_keluar"] == skrip.DITERUSKAN
    assert (rows[terlanjur["id"]]["sebab"], rows[terlanjur["id"]]["jalan_keluar"]) == (skrip.TERLANJUR, skrip.LEWAT_LAMA)
    assert {r["id"] for r in await skrip.lapor(KSC)} >= set(rows), "tanpa pilihan itu, daftarnya tetap lengkap"
    assert {k: [x async for x in db[k].find({}, {"_id": 0})] for k in sebelum} == sebelum


async def _setuju(klien, d, oid, pid, jumlah):
    r = await klien.post(f"/api/sales-orders/{oid}/changes", headers=d["adm"], json={"lines": [{"product_id": pid, "quantity": jumlah}], "note": "melengkapi tugas ambil"})
    assert r.status_code == 200, r.text
    if r.json()["status"] == "pending_approval":
        r = await klien.post(f"/api/amendments/{r.json()['id']}/decision", headers=d["adm"], json={"action": "approve", "note": "ok"})
        assert r.status_code == 200, r.text


async def test_ubah_pesanan_melahirkan_tugasnya(klien, db, d):
    """Cara yang ditulis skripnya untuk pesanan yang masih berjalan."""
    a, b, so = await _dua_barang(klien, db, d, "Dilengkapi")
    await _hapus_tugas(db, so, b)
    for jumlah in (50, 100):
        await _setuju(klien, d, so["id"], b, jumlah)
    assert sorted((t["product_id"], t["quantity"], t["status"]) for t in await tugas(db, so["id"])) == sorted([(a, 100, "created"), (b, 100, "created")])
    assert so["id"] not in {r["id"] for r in await skrip.lapor(KSC, tanpa_tugas=True)}
    await ambil_semua(klien, db, d, so["id"])
    assert (await so_kini(db, so["id"]))["status"] == "picked"
