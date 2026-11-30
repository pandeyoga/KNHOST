"""G1-C T1 (12-CC-01) — harga kontrak (HPP) pesanan khusus tidak boleh tertulis di subjudul Meja Admin Sales untuk
peran tanpa `od_pricing.view_cost`.

Hitungan tangan: kontrak Rp 48.000/m, final Rp 62.400/m (margin 30%). Pemegang `od_pricing.view_cost` melihat
"kontrak Rp 48,000 → final Rp 62,400/meter"; peran lain hanya melihat "1 item · harga per item di rincian OD".
"""
from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


@pytest.fixture
def od_kunci_harga(monkeypatch):
    from services import special_order_phase2 as p2

    baris = {"id": "od_g1c_t1", "number": "OD-G1C-1", "customer_name": "Toko Biaya", "entity_id": KSC,
             "status": "approved", "updated_at": "2026-11-20T00:00:00+00:00",
             "pricing_preview": {"cost_price": 48000, "final_unit_price": 62400, "unit": "meter", "total": 624000}}

    async def _desk_rows(scope):
        return {"acc_pelanggan": [], "kunci_harga": [baris], "siap_kirim": []}
    monkeypatch.setattr(p2, "desk_rows", _desk_rows)


def _subjudul(desk):
    q = next(q for q in desk["queues"] if q["id"] == "od_kunci_harga")
    return q["rows"][0]["subtitle"]


async def test_peran_tanpa_view_cost_tidak_melihat_biaya_kontrak(klien, sesi, akun, peran_tanpa_acuan, od_kunci_harga):
    # pintu meja + antrean kunci harga ada (G2-C2: antrean `od_kunci_harga` = `order.confirm` + `od_pricing.lock`),
    # `od_pricing.view_cost` tidak
    peran = await peran_tanpa_acuan({"order": ["view", "confirm"], "od_pricing": ["lock"]})
    u = await akun(peran)
    r = await klien.get("/api/sales-admin/desk", headers=await sesi(u))
    assert r.status_code == 200, r.text
    teks = _subjudul(r.json())
    assert "kontrak" not in teks.lower()
    assert not re.search(r"48[.,]?000", r.text)    # tidak ada di bagian JSON mana pun


async def test_pemegang_view_cost_melihat_biaya_kontrak(klien, kepala_admin, od_kunci_harga):
    r = await klien.get("/api/sales-admin/desk", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert "kontrak Rp 48,000" in _subjudul(r.json())


async def test_peran_kustom_diberi_view_cost_melihat(klien, sesi, akun, peran_tanpa_acuan, od_kunci_harga):
    # G3-C — peran kustom BARU melihat angka hanya dengan kelompok nominalnya (subjudul ini memuat biaya kontrak =
    # harga pokok dan harga final = harga jual; M41 b: biaya OD = `view_cost` + `nominal.harga_pokok`).
    peran = await peran_tanpa_acuan({"order": ["view", "confirm"], "od_pricing": ["lock", "view_cost"],
                                     "nominal": ["harga_jual", "harga_pokok"]})
    u = await akun(peran)
    r = await klien.get("/api/sales-admin/desk", headers=await sesi(u))
    assert "kontrak Rp 48,000" in _subjudul(r.json())
