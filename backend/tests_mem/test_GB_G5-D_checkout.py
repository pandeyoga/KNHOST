"""G5-D — checkout banyak barang: pengaturan dan gudang dibaca sekali, bukan sekali per barang; pembagian barangnya sama.

Hitungan tangan per barang (stok bebas 50, PO Januari 400): dipesan 70 → 50 dipegang, 20 dari kedatangan, 0 belum ada pasokan.

    python -m pytest "backend/tests_mem/test_GB_G5-D_checkout.py" -n 0 -q
"""
from __future__ import annotations

from collections import Counter
from importlib import import_module

import pytest

from core_utils import now_iso
from g5d_catat import catat
from pembantu_bsk import gudang, pemasok, uid
from test_GB_G1D_lot import KSC, _kain, _toko

_j = import_module("test_GB_G5-B_janji")
_po = _j._po
pytestmark = pytest.mark.anyio
PENGATURAN = ("system_settings", "config_values")
GUDANG = ("warehouses", "warehouse_sites")


@pytest.fixture
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


@pytest.fixture
async def barang(db, aplikasi):
    """6 barang: satu roll 50 dan satu PO 400 masing-masing, plus toko yang menunggu lebih dulu tidak ada."""
    dasar = {"sup": await pemasok(db, KSC), "wh": await gudang(db, KSC)}
    isi = []
    for _ in range(6):
        s = {**dasar, "pid": await _kain(db)}
        rid = uid("rol")
        await db.inventory_rolls.insert_one({
            "id": rid, "roll_no": rid, "product_id": s["pid"], "warehouse_id": s["wh"], "owner_entity_id": KSC, "status": "available",
            "length_initial": 50, "length_remaining": 50, "unit": "yard", "lot": "L1", "dye_lot": "L1", "grade": "A",
            "received_at": now_iso(), "created_at": now_iso()})
        await _po(db, s, 400, "2027-01-05")
        isi.append(s["pid"])
    return isi


async def _checkout(klien, h, toko, barang):
    r = await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": toko["id"], "shipping_address_id": f"addr_{toko['id']}", "entity_id": KSC, "allow_backorder": True,
        "items": [{"product_id": p, "quantity": 70, "unit": "yard", "base_quantity": 70} for p in barang]})
    assert r.status_code == 200, r.text
    return r.json()


async def test_pengaturan_dan_gudang_tidak_dibaca_ulang_per_barang(klien, db, h, barang, monkeypatch):
    toko = await _toko(db, "allow_mixed")
    per = {}
    for n in (1, 5):
        with catat(monkeypatch, db) as c:
            so = await _checkout(klien, h, toko, barang[:1] if n == 1 else barang[1:])
        per[n] = Counter(b.koleksi for b in c.semua)
        assert [(i["reserved_qty"], i["backorder_qty"]) for i in so["items"]] == [(50, 20)] * n
        assert [(p["dari_kedatangan"], p["belum_ada_pasokan"]) for p in so["pasokan"]] == [(20, 0)] * n
    for nama in (*PENGATURAN, *GUDANG, "business_entities", "payment_terms"):
        assert per[5][nama] <= per[1][nama] + 4, (nama, per[1][nama], per[5][nama])
    assert sum(per[5][k] for k in PENGATURAN) <= 40 and sum(per[5][k] for k in GUDANG) <= 12, per[5].most_common(12)
    lebih = (sum(per[5].values()) - sum(per[1].values())) / 4
    assert lebih <= 40, f"{lebih} bacaan per barang tambahan: {(per[5] - per[1]).most_common(14)}"


async def test_di_luar_pekerjaan_selalu_segar(db, aplikasi):
    from services import baca_sekali as bs
    k = uid("scp")
    await db.system_settings.insert_one({"scope": k, "a": {"b": 1}})
    baca = lambda: bs.satu("system_settings", {"scope": k})  # noqa: E731
    assert (await baca())["a"]["b"] == 1
    await db.system_settings.update_one({"scope": k}, {"$set": {"a.b": 2}})
    assert (await baca())["a"]["b"] == 2
    async with bs.selama():
        d = await baca()
        d["a"]["b"] = 99                                   # salinan: tidak mengotori bacaan berikutnya
        await db.system_settings.update_one({"scope": k}, {"$set": {"a.b": 3}})
        assert (await baca())["a"]["b"] == 2
        bs.lupakan()
        assert (await baca())["a"]["b"] == 3
    await db.system_settings.update_one({"scope": k}, {"$set": {"a.b": 4}})
    assert (await baca())["a"]["b"] == 4


async def test_pekerjaan_panjang_membaca_ulang(db, aplikasi, monkeypatch):
    from services import baca_sekali as bs
    k = uid("scp")
    await db.system_settings.insert_one({"scope": k, "a": 1})
    async with bs.selama():
        assert (await bs.satu("system_settings", {"scope": k}))["a"] == 1
        await db.system_settings.update_one({"scope": k}, {"$set": {"a": 2}})
        monkeypatch.setattr(bs, "UMUR", -1.0)
        assert (await bs.satu("system_settings", {"scope": k}))["a"] == 2


async def test_stok_dan_pesanan_tidak_boleh_diingat(db, aplikasi):
    from services import baca_sekali as bs
    for nama in ("inventory_rolls", "sales_orders", "purchase_orders", "customers", "products", "journal_entries"):
        with pytest.raises(ValueError):
            await bs.semua(nama, {})


async def test_pengaturan_yang_diubah_di_tengah_pekerjaan_langsung_terbaca(db, aplikasi):
    from services import baca_sekali as bs, config_resolver as cr
    kunci = "inventory.min_cut_qty"
    lama = await cr.value_of(kunci, {})
    async with bs.selama():
        assert await cr.value_of(kunci, {}) == lama
        await cr.set_value(kunci, float(lama or 0) + 1, scope_type="global", reason="uji baca segar", actor="Uji")
        assert float(await cr.value_of(kunci, {})) == float(lama or 0) + 1
        await cr.set_value(kunci, lama, scope_type="global", reason="uji dikembalikan", actor="Uji")
    assert await cr.value_of(kunci, {}) == lama
