"""Tinjauan akhir G6 kursi makloon M-2 — ongkos jasa langkah yang hasilnya datang per kiriman (G6-B O9-4).

`receive_step` menyimpan `steps[].tariff` = jasa bagian akhir saja (tarif kumulatif − jasa kiriman), padahal kartu
"Ongkos jasa" Order Makloon (`costing.service_cost`), lencana "Ongkos" langkah, dan skor mitra (`total_service_cost`)
membacanya sebagai ongkos jasa langkah. Kerangka G6-B T5: kiriman 2.000 yd (jasa 2.000.000) lalu akhir 2.900 yd (jasa
2.900.000) → ongkos jasa langkah Rp 4.900.000 (dulu tampil 2.900.000).
"""
from __future__ import annotations

import pytest

from test_G6B_T5_kiriman_sebagian import akhir, kiriman, mode, spk  # noqa: F401
from test_MK0_makloon_cepat import _filter_larik, rantai  # noqa: F401

pytestmark = pytest.mark.anyio


async def test_M2_ongkos_jasa_langkah_memuat_jasa_kiriman(klien, kepala_admin, db, rantai):
    from services.makloon_service import compute_makloon_scorecard
    d = rantai
    skor_awal = (await compute_makloon_scorecard(d["mA"]))["metrics"]["total_service_cost"]
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 2_000)
    o = await akhir(db, mko, 2_900)
    s = o["steps"][0]
    assert (s["tariff"], s["service_value"]) == (2_900_000.0, 4_900_000.0)   # penyimpanan tidak berubah
    assert o["costing"]["service_cost"] == 4_900_000.0
    r = await klien.get(f"/api/makloon-orders/{mko}", headers=kepala_admin)
    assert r.status_code == 200, r.text
    st = r.json()["steps"][0]
    assert (st["tariff"], st["tariff_total"]) == (2_900_000.0, 4_900_000.0)
    assert r.json()["costing"]["service_cost"] == 4_900_000.0
    skor = (await compute_makloon_scorecard(d["mA"]))["metrics"]["total_service_cost"]
    assert round(skor - skor_awal, 2) == 4_900_000.0


async def test_M2_tanpa_kiriman_per_kiriman_tidak_berubah(klien, kepala_admin, db, rantai):
    d = rantai
    mko = await spk(klien, kepala_admin, db, d)
    o = await akhir(db, mko, 4_900)
    assert (o["steps"][0]["tariff"], o["costing"]["service_cost"]) == (4_900_000.0, 4_900_000.0)
    r = await klien.get(f"/api/makloon-orders/{mko}", headers=kepala_admin)
    assert r.json()["steps"][0]["tariff_total"] == 4_900_000.0
