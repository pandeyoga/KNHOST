"""U1 (rancangan tampilan Des 2026, layar Retur Pelanggan: "Nilai tampil sebelum disetujui") — daftar retur membawa
`estimated_value` untuk retur yang belum bernota kredit, dihitung sama dengan jendela rinciannya; pembaca Gudang/QC tetap
tanpa angka uang.

Hitung tangan: pesanan 100 yard @ 20.000, diskon pesanan 10% → harga bersih 18.000/yard; diretur 7 yard → 126.000.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _baris(j, rid):
    return next(x for x in j["items"] if x["id"] == rid)


@pytest.fixture(scope="module")
async def retur(db):
    await db.sales_orders.insert_one({
        "id": "so_u1", "number": "KSC/SO-U1", "entity_id": KSC, "customer_id": "cus_u1", "status": "shipped",
        "order_discount_percent": 10, "grand_total": 1_800_000,
        "items": [{"product_id": "prd_u1", "sku": "U1", "product_name": "Kain U1", "quantity": 100, "base_quantity": 100,
                   "unit": "yard", "base_unit": "yard", "price": 20_000, "line_total": 2_000_000}]})
    dasar = {"order_id": "so_u1", "order_number": "KSC/SO-U1", "entity_id": KSC, "customer_name": "Toko U1", "return_type": "",
             "items": [{"product_id": "prd_u1", "product_name": "Kain U1", "quantity_returned": 7, "unit": "yard"}]}
    await db.sales_returns.insert_many([
        {**dasar, "id": "sret_u1_jalan", "number": "SRET-U1A", "status": "inspecting", "created_at": "2026-12-02T03:00:00+00:00"},
        {**dasar, "id": "sret_u1_tuntas", "number": "SRET-U1B", "status": "credit_settled", "credit_note_amount": 120_000,
         "credit_note_number": "CN-U1", "created_at": "2026-12-01T03:00:00+00:00"},
        {**dasar, "id": "sret_u1_yatim", "order_id": "so_tidak_ada", "number": "SRET-U1C", "status": "received",
         "created_at": "2026-12-01T03:00:00+00:00"},
        {**dasar, "id": "sret_u1_tolak", "number": "SRET-U1D", "status": "rejected", "created_at": "2026-12-01T03:00:00+00:00"}])


async def test_daftar_membawa_perkiraan_nilai_sama_dengan_rincian(klien, kepala_admin, retur):
    for alamat in ("/api/sales-returns", "/api/sales-returns?page=1&page_size=20"):
        r = await klien.get(alamat, headers=kepala_admin)
        assert r.status_code == 200, r.text
        assert _baris(r.json(), "sret_u1_jalan")["estimated_value"] == 126_000
        # Sudah bernota kredit → angka resminya yang dipakai; pesanannya tidak ditemukan → kosong, bukan Rp 0.
        assert "estimated_value" not in _baris(r.json(), "sret_u1_tuntas")
        assert "estimated_value" not in _baris(r.json(), "sret_u1_yatim")
        assert "estimated_value" not in _baris(r.json(), "sret_u1_tolak")
    rinci = await klien.get("/api/sales-returns/sret_u1_jalan", headers=kepala_admin)
    assert rinci.json()["estimated_value"] == 126_000


async def test_pembaca_gudang_tetap_tanpa_nilai(klien, sesi, retur):
    kepala = await sesi("warehouse@kainnusantara.id")
    r = await klien.get("/api/sales-returns?page=1&page_size=20", headers=kepala)
    assert r.status_code == 200, r.text
    baris = [x for x in r.json()["items"] if x["id"].startswith("sret_u1_")]
    assert baris and all("estimated_value" not in x and "credit_note_amount" not in x for x in baris)
