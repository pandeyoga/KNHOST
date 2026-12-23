"""G1-E — harga modal (HPP) hanya untuk pemegang kelompok nominal "harga pokok" (O3-4), di SEMUA respons.

Satu lapisan di middleware respons (`nominal.buang_hpp`), berdasar izin, bukan peran. Pemegang izin (Admin Sales, MD, dan
lainnya) tidak berubah. IA-03: papan antrean kontrabon di beranda keuangan memakai aturan nominal layar Kontrabon.
"""
from __future__ import annotations

import pytest

import nominal_registry as reg
from core_utils import now_iso
from pembantu_plg import pelanggan

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
HPP = 43_219.0
TANPA = frozenset({"harga_pokok"})
KUNCI = {"hpp", "hpp_ref", "harga_pokok", "unit_cost", "base_unit_cost", "avg_unit_cost", "cost_price", "extended_cost", "landed_unit_cost",
         "landed_per_unit", "old_unit_cost", "new_unit_cost", "previous_unit_cost", "delta_value"}


@pytest.fixture(scope="module")
async def uji(db, akun, sesi):
    await db.products.insert_one({"id": "p_hpp", "sku": "HPP1", "name": "Kain HPP", "price": 60_000, "harga_pokok": HPP,
                                  "base_unit": "meter", "status": "active", "created_at": now_iso()})
    # harga jual di bawah modal: batas bawah harga berasal dari HPP
    await db.products.insert_one({"id": "p_rugi", "sku": "HPP2", "name": "Kain Rugi", "price": 40_000, "harga_pokok": HPP,
                                  "base_unit": "meter", "status": "active", "created_at": now_iso()})
    await db.inventory_rolls.insert_one({"id": "roll_hpp", "roll_no": "RL-HPP", "product_id": "p_hpp", "owner_entity_id": KSC,
                                         "entity_id": KSC, "status": "available", "length_remaining": 10, "length_initial": 10,
                                         "unit": "meter", "unit_cost": HPP, "base_unit_cost": HPP, "warehouse_id": "wh_jakarta",
                                         "previous_unit_cost": HPP, "created_at": now_iso()})
    await db.roll_cost_history.insert_one({"id": "rch1", "roll_id": "roll_hpp", "old_unit_cost": HPP, "new_unit_cost": HPP + 1,
                                           "delta_value": 10, "reason": "uji", "at": now_iso(), "entity_id": KSC})
    sales = await akun("sales")
    toko = await pelanggan(db, nama="Toko HPP", sales_id=sales["id"])
    out = {"toko": toko["id"], "sales": await sesi(sales)}
    for peran in ("sales_admin", "md", "manager", "warehouse", "qc", "designer", "finance"):
        out[peran] = await sesi(await akun(peran))
    return out


PINTU = ["/api/pricelist", "/api/customer-prices?customer_id={toko}", "/api/customer-prices/floor?product_id=p_hpp",
         "/api/customer-prices/floor?product_id=p_rugi&price=41000", "/api/inventory/rolls/roll_hpp/cost-history",
         "/api/inventory/rolls", "/api/products", "/api/products/p_hpp", "/api/shipments", "/api/pegging/rolls",
         "/api/purchase-returns/source-rolls?product_id=p_hpp", "/api/dashboard"]


def _bocor(o, jalur="") -> list:
    """Kunci HPP atau angka HPP (43219) di mana pun dalam badan."""
    out = []
    if isinstance(o, dict):
        for k, v in o.items():
            if k in KUNCI and isinstance(v, (int, float)):
                out.append(f"{jalur}.{k}={v}")
            out += _bocor(v, f"{jalur}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            out += _bocor(v, f"{jalur}[{i}]")
    elif isinstance(o, (int, float)) and not isinstance(o, bool) and o == HPP:
        out.append(f"{jalur}={o}")
    elif isinstance(o, str) and "43.219" in o:
        out.append(f"{jalur}={o}")
    return out


@pytest.mark.parametrize("pintu", PINTU)
@pytest.mark.parametrize("peran", ["sales", "warehouse", "qc", "designer"])
async def test_tanpa_izin_tidak_menerima_hpp(klien, uji, pintu, peran):
    r = await klien.get(pintu.format(**uji), headers=uji[peran])
    if r.status_code == 403:
        return   # peran ini memang tidak memegang izin pintunya
    assert r.status_code == 200, r.text[:300]
    assert not _bocor(r.json()), _bocor(r.json())[:5]


async def test_pemegang_harga_pokok_tidak_berubah(klien, uji):
    """Admin Sales & MD memegang kelompok harga pokok tanpa `costing.view`: peringatan "di bawah HPP" mereka tetap hidup."""
    for peran in ("sales_admin", "md", "manager"):
        r = await klien.get("/api/customer-prices/floor?product_id=p_rugi&price=41000", headers=uji[peran])
        if r.status_code == 403:
            continue
        j = r.json()
        assert j["hpp"] == HPP and j["floor"] == HPP and "biaya pokok" in " ".join(j["reasons"]), (peran, j)
    r = await klien.get("/api/pricelist", headers=uji["md"])
    assert r.status_code == 200 and any(b == HPP for b in _angka(r.json(), "hpp_ref")), "acuan HPP MD hilang"
    r = await klien.get("/api/inventory/rolls/roll_hpp/cost-history", headers=uji["finance"])
    assert r.status_code == 200 and r.json()["unit_cost"] == HPP


def _angka(o, kunci) -> list:
    if isinstance(o, dict):
        return [v for k, v in o.items() if k == kunci] + [x for v in o.values() for x in _angka(v, kunci)]
    return [x for v in o for x in _angka(v, kunci)] if isinstance(o, list) else []


async def test_keputusan_harga_tetap_sampai_ke_sales(klien, uji):
    """Yang disembunyikan angkanya, bukan keputusannya: sales tetap tahu harganya butuh persetujuan."""
    r = await klien.get("/api/customer-prices/floor?product_id=p_rugi&price=41000", headers=uji["sales"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["below_floor"] is True and j["reasons"] == ["Harga berada di bawah batas perusahaan."], j
    assert "floor" not in j and "gap" not in j and "Rp" not in j["summary"], j


def test_batas_dari_harga_jual_tidak_disentuh():
    from services.price_guard_service import tanpa_hpp
    info = {"floor_from": "entity_price", "floor": 60_000, "threshold": 60_000, "gap": 1, "hpp": HPP, "margin_pct": 2,
            "reasons": ["Rp 50.000/meter berada 16,7% di bawah harga PT Rp 60.000/meter."], "summary": "Harga di bawah batas",
            "below_floor": True, "needs_approval": True}
    out = tanpa_hpp(info)
    assert out["floor"] == 60_000 and out["reasons"] == info["reasons"] and out["summary"] == info["summary"]
    assert "hpp" not in out and "margin_pct" not in out and info["hpp"] == HPP, "masukan tidak boleh berubah"


def test_aturan_buang():
    from services import nominal
    b = nominal.buang_hpp({"unit_cost": 5, "margin_pct": "Nilai jual dikurangi biaya", "margin": {"atas": 3}, "cost_basis":
                           {"source": "x", "previous_unit_cost": 9}, "hpp_source": "wac", "landed_cost_refs": [{"id": 1}],
                           "price": 7, "note": "di bawah HPP Rp 5.000/meter", "rows": [{"hpp": None, "qty": 2}]})
    assert b == {"margin_pct": "Nilai jual dikurangi biaya", "margin": {"atas": 3}, "cost_basis": {"source": "x"}, "price": 7,
                 "note": "di bawah HPP Rp ••••/meter", "rows": [{"qty": 2}]}
    assert nominal.saring_hpp("/api/apa-saja/yang-baru", TANPA), "jalur baru tertutup sejak lahir"
    assert not nominal.saring_hpp("/api/apa-saja", frozenset())
    assert not nominal.saring_hpp("/api/production/work-orders", TANPA)
    assert len(reg.HPP_BELUM_DISARING) <= 3, "daftar jalur yang belum disaring hanya boleh menyusut (keputusan pemilik)"


# ─── IA-03 — papan kontrabon di beranda keuangan ─────────────────────────────────────────────────────────────────────
async def test_papan_kontrabon_memakai_aturan_layar_kontrabon(klien, uji, db):
    await db.contra_bons.insert_one({
        "id": "cb_g1e", "number": "KSC/CB-G1E", "entity_id": KSC, "supplier_id": "s", "supplier_name": "Pemasok",
        "status": "submitted", "submitted_at": now_iso(), "bills": [], "deductions": [], "payments": [], "timeline": [],
        "notes": "senilai Rp 12.345.678", "totals": {"net_payable": 12_345_678, "bills_total": 12_345_678},
        "created_at": now_iso(), "updated_at": now_iso()})

    async def baris(peran):
        r = await klien.get("/api/home/finance", headers=uji[peran])
        assert r.status_code == 200, r.text[:300]
        return next(x for b in r.json()["waiting_boards"] for x in b["rows"] if x["id"] == "cb_g1e"), r.text

    b, teks = await baris("warehouse")
    assert b["amount"] == reg.MASK and b["amount_hidden"] is True and b["number"] == "KSC/CB-G1E", b
    assert "12345678" not in teks and "12.345.678" not in teks
    b, _ = await baris("finance")
    assert b["amount"] == 12_345_678 and "amount_hidden" not in b, b
