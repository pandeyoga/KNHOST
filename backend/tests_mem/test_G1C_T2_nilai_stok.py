"""G1-C T2 (07-G1) — nilai persediaan (dari harga pokok roll) hanya untuk pemegang `costing.view`.

Hitungan tangan: satu roll `available` 100 yard; `unit_cost` 5.000 (biaya penuh), `base_unit_cost` 4.000.
  nilai = 100 × 5.000 = 500.000 · dasar = 100 × 4.000 = 400.000 · landed = 100.000.
Pemegang `product.view` tanpa `costing.view` tetap menerima kelas, qty, dan umur — tanpa kunci nilai sama sekali.
"""
from __future__ import annotations

import json
import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
NILAI_KEYS = {"value", "value_base", "value_landed", "total_on_hand_value", "total_base_value", "total_landed_value",
              "dead_value"}


def _kunci(obj, ke=None):
    ke = set() if ke is None else ke
    if isinstance(obj, dict):
        for k, v in obj.items():
            ke.add(k)
            _kunci(v, ke)
    elif isinstance(obj, list):
        for v in obj:
            _kunci(v, ke)
    return ke


@pytest.fixture(scope="module")
async def stok_bernilai(aplikasi, db):
    pid = f"prd_g1c_t2_{uuid.uuid4().hex[:6]}"
    await db.products.insert_one({"id": pid, "sku": "G1C-T2", "name": "Kain Nilai Uji", "status": "active",
                                  "base_unit": "yard", "unit": "yard", "category": "uji", "entity_id": KSC})
    await db.inventory_balances.insert_one({"id": f"bal_{pid}", "product_id": pid, "warehouse_id": "wh_g1c_t2",
                                            "owner_entity_id": KSC, "on_hand_qty": 100, "available_qty": 100,
                                            "reserved_qty": 0})
    await db.inventory_rolls.insert_one({"id": f"roll_{pid}", "roll_no": "G1C-R1", "product_id": pid,
                                         "warehouse_id": "wh_g1c_t2", "owner_entity_id": KSC, "status": "available",
                                         "length": 100.0, "length_remaining": 100.0, "unit": "yard",
                                         "unit_cost": 5000.0, "base_unit_cost": 4000.0,
                                         "created_at": "2026-10-01T00:00:00+00:00"})
    return pid


async def test_sales_tidak_menerima_nilai_persediaan(klien, sesi, akun, stok_bernilai):
    u = await akun("sales")
    r = await klien.get("/api/inventory/stock-analytics", headers=await sesi(u))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["rows"], "baris SKU tetap tampil (kelas, qty, umur)"
    assert not (_kunci(j) & NILAI_KEYS), sorted(_kunci(j) & NILAI_KEYS)
    assert "500000" not in json.dumps(j) and "400000" not in json.dumps(j)
    assert j["summary"]["value_hidden"] is True
    # G3-C (G1 parkir M3) — baris dicari per produk: tanpa izin nilai, urutan tidak lagi "nilai terbesar" dulu (urutan itu
    # sendiri membocorkan peringkat nilai), jadi baris pertama bukan lagi produk bernilai ini.
    assert next(x for x in j["rows"] if x["product_id"] == stok_bernilai)["on_hand_qty"] == 100.0


async def test_admin_menerima_nilai_persediaan(klien, kepala_admin, stok_bernilai):
    r = await klien.get("/api/inventory/stock-analytics", headers=kepala_admin)
    assert r.status_code == 200, r.text
    j = r.json()
    baris = next(x for x in j["rows"] if x["product_id"] == stok_bernilai)
    assert baris["value"] == 500000.0 and baris["value_base"] == 400000.0 and baris["value_landed"] == 100000.0
    assert not j["summary"].get("value_hidden")


async def test_peran_kustom_menurut_izin_costing_view(klien, sesi, akun, peran_tanpa_acuan, stok_bernilai):
    tanpa = await peran_tanpa_acuan({"product": ["view"]})
    # G3-C (M41 b) — izin lihat HPP berlaku bersama kelompok nominal harga pokok (peran kustom baru diberi eksplisit).
    dengan = await peran_tanpa_acuan({"product": ["view"], "costing": ["view"], "nominal": ["harga_pokok"]})
    r1 = await klien.get("/api/inventory/stock-analytics", headers=await sesi(await akun(tanpa)))
    r2 = await klien.get("/api/inventory/stock-analytics", headers=await sesi(await akun(dengan)))
    assert r1.status_code == 200 and r2.status_code == 200
    assert not (_kunci(r1.json()) & NILAI_KEYS)
    assert {"value", "total_on_hand_value"} <= _kunci(r2.json())
