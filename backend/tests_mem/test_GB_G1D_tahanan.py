"""G1-D (gelombang besar, tinjauan) — roll yang ditahan menunggu persetujuan toko dilepas begitu kekurangannya hilang.

Aturan: tahanan lot hanya selama pesanan masih kurang barang itu, dan tidak lebih banyak dari kekurangannya. Semua jalan
yang mengecilkan atau menghapus kekurangan lewat satu pintu (`alokasi_pesanan.simpan_pesanan`).

Hitungan tangan tiap uji: toko "wajib satu lot", pesan 150; lot A 100 dicadangkan, kurang 50; roll lot B (30 + 20 yard)
datang khusus pesanan ini → ditahan 50. Kurang jadi 25 → roll 30 cukup, yang 20 dilepas. Kurang jadi 0 → semua lepas.

    python -m pytest backend/tests_mem/test_GB_G1D_tahanan.py -n 0 -q
"""
from __future__ import annotations

from typing import Any, Dict

import pytest

from test_GB_G1D_lot import SETUJU, KSC, _kain, _masuk, _pegang, _pesan, _so, _toko

pytestmark = pytest.mark.anyio
PELAKU = {"id": "u", "name": "Uji", "role": "admin"}


@pytest.fixture
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


@pytest.fixture
async def siap(klien, db, h):
    """Pesanan dua barang; barang pertama punya tahanan lot B 30 + 20."""
    from services.backorder_service import _fill_order
    pid, lain = await _kain(db, A=100), await _kain(db, Z=50)
    r = await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": (cus := await _toko(db))["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC,
        "allow_backorder": True, "items": [{"product_id": pid, "quantity": 150, "unit": "yard"},
                                           {"product_id": lain, "quantity": 20, "unit": "yard"}]})
    so = await _so(db, r)
    b30, b20 = await _masuk(db, pid, "B", 30), await _masuk(db, pid, "B", 20)
    await _fill_order(so, pid, KSC, roll_ids=[b30["id"], b20["id"]], saring_lot=True)

    async def ditahan() -> list:
        return sorted([r["length_remaining"] async for r in db.inventory_rolls.find({"earmarked_for.id": so["id"]}, {"_id": 0})])
    assert await ditahan() == [20, 30]
    return {"pid": pid, "lain": lain, "id": so["id"], "ditahan": ditahan}


async def _ubah(siap, **baris: Any) -> None:
    from services import so_override_service as ov
    await ov.apply(siap["id"], {"lines": [{"product_id": siap["pid"], **baris}], "note": "toko mengubah pesanan"}, PELAKU)


async def test_baris_dihapus_lewat_ubah_pesanan(siap):
    await _ubah(siap, remove=True)
    assert await siap["ditahan"]() == []


async def test_jumlah_turun_hanya_menahan_sebanyak_yang_masih_kurang(siap):
    await _ubah(siap, quantity=125)
    assert await siap["ditahan"]() == [30]                          # kurang 25: roll 20 saja tidak cukup
    await _ubah(siap, quantity=100)
    assert await siap["ditahan"]() == []


async def test_ganti_roll_menutup_kekurangan(klien, db, h, siap):
    c = await _masuk(db, siap["pid"], "C", 150)
    r = await klien.post(f"/api/sales-orders/{siap['id']}/items/{siap['pid']}/reallocate", headers=h,
                         json={"roll_lines": [{"roll_id": c["id"], "take_qty": 150}]})
    assert r.status_code == 200, r.text
    assert await _pegang(db, siap["id"]) == {"C": 150, "Z": 20} and await siap["ditahan"]() == []


async def test_koreksi_jumlah_lewat_amandemen(db, siap):
    from services.amendment_service import _apply_re_derive
    await _apply_re_derive({"id": "amd1", "number": "AMD-1", "doc_id": siap["id"], "payload": {}, "reason_label": "salah jumlah",
                            "impact": {"amount_before": 0, "amount_after": 0},
                            "changes": [{"product_id": siap["pid"], "field": "quantity", "to": 100}]}, PELAKU)
    so = await db.sales_orders.find_one({"id": siap["id"]}, {"_id": 0})
    assert so["has_backorder"] is False and await siap["ditahan"]() == []


async def test_baris_batal_dari_pesanan_khusus(db, siap):
    from services import so_line_cancel_service as slc
    await db.sales_orders.update_one({"id": siap["id"], "items.product_id": siap["pid"]},
                                     {"$set": {"items.$.special_order_item_id": "odi_1"}})
    so = await db.sales_orders.find_one({"id": siap["id"]}, {"_id": 0})
    await slc.cancel_line(so, "odi_1", "toko membatalkan barang ini", PELAKU)
    assert await siap["ditahan"]() == []


@pytest.mark.parametrize("cara", ["batal", "tutup_sisa"])
async def test_perubahan_status_yang_menghapus_kekurangan(db, siap, cara):
    """Tutup sisa, batal, dan kedaluwarsa menulis lewat perpindahan status pesanan."""
    from services.sales_order_helpers import so_transition
    from services.so_close_remaining_service import _backorder_ditutup
    so = await db.sales_orders.find_one({"id": siap["id"]}, {"_id": 0})
    if cara == "batal":
        await so_transition(siap["id"], ["reserved"], "cancelled", "Uji", "order_cancelled", {"cancel_reason": "uji"})
    else:
        await so_transition(siap["id"], ["reserved"], "shipped", "Uji", "so_close_remaining",
                            {"backorders": _backorder_ditutup(so, "2026-12-24T00:00:00+00:00"), "has_backorder": False})
    assert await siap["ditahan"]() == []


async def test_penyisihan_oleh_orang_tidak_ikut_dilepas(db, siap):
    d = await _masuk(db, siap["pid"], "D", 10)
    await db.inventory_rolls.update_one({"id": d["id"]}, {"$set": {"earmarked_for": {"type": "order", "id": siap["id"], "source": "manual"}}})
    await _ubah(siap, remove=True)
    assert await siap["ditahan"]() == [10]


def test_penjaga_menolak_tulisan_kekurangan_di_luar_pintunya():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/guardrails"))
    import verify_alokasi_pesanan as v
    salah = 'async def f(o, patch):\n    patch["backorders"] = []\n    await db.sales_orders.update_one({"id": o}, {"$set": patch})\n'
    assert v.periksa_kekurangan(salah, "x.py")
    benar = salah.replace("db.sales_orders.update_one(", "ap.simpan_pesanan(")
    lain = 'async def f(o):\n    p = {"backorders": []}\n    await db.sales_orders.update_one({"id": o}, {"$set": {"a": 1}})\n'
    baca = 'async def f(o, s):\n    await db.sales_orders.find_one({"id": o}, {"backorders": 1})\n    await db.sales_orders.update_one({"id": o}, s)\n'
    assert not v.periksa_kekurangan(benar, "x.py") and not v.periksa_kekurangan(lain, "x.py") and not v.periksa_kekurangan(baca, "x.py")
    assert v.periksa() == []
