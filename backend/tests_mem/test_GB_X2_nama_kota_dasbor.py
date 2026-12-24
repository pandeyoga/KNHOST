"""Satu kota = satu baris di dasbor dan Tanya KN, apa pun cara nama kota itu ditulis di alamat."""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio


async def test_nama_kota_seragam_di_fakta_penjualan():
    from services.analytics_facts import kota_pesanan
    assert {kota_pesanan({"shipping_city": k}, {}) for k in
            ("Jakarta", "Jakarta Pusat", "Kota Administrasi Jakarta Barat")} == {"Jakarta"}
    assert kota_pesanan({"customer_city": "Kota Bandung"}, {}) == kota_pesanan({}, {"city": "Bandung"}) == "Bandung"
    assert kota_pesanan({}, {}) == ""


async def test_saringan_kota_tanya_kn_menemukan_semua_tulisan(db):
    from services.ai_tools import kota_pelanggan
    tanda = uuid.uuid4().hex[:8]
    for i, k in enumerate(("Kota Surabaya", "Surabaya", "Kota Malang")):
        await db.customers.insert_one({"id": f"c_{tanda}_{i}", "name": f"Toko {tanda} {i}", "city": k, "entity_id": "ent_ksc"})
    isi = await kota_pelanggan(["Surabaya"])
    assert {"Kota Surabaya", "Surabaya"} <= set(isi) and "Kota Malang" not in isi
