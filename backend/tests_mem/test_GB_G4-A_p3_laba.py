"""G4-A putaran 3 dan 4 — laba per pesanan dikurangi ongkir yang ditanggung KN, termasuk yang seharusnya ditanggung pelanggan tetapi
belum ditagihkan (biaya KN sampai ditagih).

Hitungan tangan: 50 m x Rp 10.000 = Rp 500.000 sebelum PPN, HPP 50 m x Rp 4.000 = Rp 200.000, jadi laba Rp 300.000 (150% dari HPP).
Ongkir Rp 150.000 ditanggung KN → laba Rp 150.000 (75%)."""
from __future__ import annotations

import pytest

from pembantu_g1h import buat_dunia, pesanan, warna
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import barang, pesan, so_kini

pytestmark = pytest.mark.anyio
OK = "/api/logistics/ongkir"
TANPA = {"revenue": 500_000, "cogs": 200_000, "profit": 300_000, "pct": 150.0}


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return {**await pk.buat_dunia(db, akun, sesi, kepala_admin), "khusus": await buat_dunia(db, harga_bahan=20000)}


@pytest.fixture
async def tagih_nyala(d):
    await pk.atur("sales.ongkir_tagih_aktif", True)
    yield
    await pk.atur("sales.ongkir_tagih_aktif", False)


async def _dua_layar(klien, db, d, so):
    """Pesanan khusus yang pesanan penjualannya `so` → pembaca laba nyatanya."""
    od = await pesanan(db, d["khusus"], await warna(db, d["khusus"]))
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"linked_sales_order_id": so["id"]}})
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "shipped"}})

    async def laba(h=None):
        r = await klien.get(f"/api/special-orders/{od['id']}/pricing", headers=h or d["adm"])
        assert r.status_code == 200, r.text
        return r.json().get("actual_profit")
    return laba


async def test_ongkir_ditanggung_kn_mengurangi_laba(klien, db, d):
    so, lain = [await pesan(klien, db, d, [(await barang(db, d, n), 50)]) for n in ("Laba Satu", "Laba Dua")]
    p = await pk.kirim(klien, db, d, so, lain)
    laba, laba_lain = await _dua_layar(klien, db, d, so), await _dua_layar(klien, db, d, lain)
    assert await laba() == TANPA and await laba_lain() == TANPA            # ongkirnya belum dicatat
    rincian = (await klien.get(f"{OK}/rancang", headers=d["h_log"], params={"jenis": "perjalanan", "sumber_id": p["id"]})).json()["baris"]
    bagi = [{"id": x["id"], "amount": 150_000 if x["order_id"] == so["id"] else 50_000, "ditanggung": "kn"} for x in rincian]
    catatan, = await pk.catat(klien, d, p, 200_000, bagi=bagi)
    assert await laba() == {**TANPA, "ongkir": 150_000, "profit": 150_000, "pct": 75.0}
    assert await laba_lain() == {**TANPA, "ongkir": 50_000, "profit": 250_000, "pct": 125.0}       # bagiannya sendiri saja
    assert await laba(d["h_sales"]) is None                                                        # tidak berhak melihat laba
    x = await klien.post(f"{OK}/{catatan['id']}/batal", headers=d["h_log"], json={"alasan": "Salah baca nota"})
    assert x.status_code == 200, x.text
    assert await laba() == TANPA


async def test_ongkir_pelanggan_biaya_kita_sampai_ditagih(klien, db, d, tagih_nyala):
    """KN membayar ekspedisi dulu. Belum ditagihkan: mengurangi laba, dengan keterangannya. Sesudah ditagih: diganti pelanggan. Tagihannya
    ditarik lagi: kembali menjadi biaya."""
    so = await pesan(klien, db, d, [(await barang(db, d, "Laba Pelanggan"), 50)])
    p = await pk.kirim(klien, db, d, so, ditanggung="pelanggan", i=1)
    laba = await _dua_layar(klien, db, d, so)
    catatan, = await pk.catat(klien, d, p, 120_000)
    belum = {**TANPA, "ongkir": 120_000, "ongkir_belum_ditagih": 120_000, "profit": 180_000, "pct": 90.0}
    assert catatan["ditanggung_pelanggan"] == 120_000 and await laba() == belum
    isi = {"baris_id": catatan["rincian"][0]["id"]}
    r = await klien.post(f"{OK}/{catatan['id']}/tagih", headers=d["adm"], json=isi)
    assert r.status_code == 200 and (await so_kini(db, so["id"]))["extra_billing_lines"][0]["gross"] == 120_000, r.text
    assert await laba() == TANPA
    r = await klien.post(f"{OK}/{catatan['id']}/tagih/batal", headers=d["adm"], json={**isi, "alasan": "Salah tagih toko"})
    assert r.status_code == 200 and await laba() == belum, r.text


async def test_ditagih_sebagian_sisanya_tetap_biaya_kita(klien, db, d, tagih_nyala):
    so = await pesan(klien, db, d, [(await barang(db, d, "Laba Sebagian"), 50)])
    p = await pk.kirim(klien, db, d, so, ditanggung="pelanggan")
    laba = await _dua_layar(klien, db, d, so)
    catatan, = await pk.catat(klien, d, p, 120_000)
    r = await klien.post(f"{OK}/{catatan['id']}/tagih", headers=d["adm"], json={"baris_id": catatan["rincian"][0]["id"], "amount": 100_000})
    assert r.status_code == 200, r.text
    assert await laba() == {**TANPA, "ongkir": 20_000, "ongkir_belum_ditagih": 20_000, "profit": 280_000, "pct": 140.0}
