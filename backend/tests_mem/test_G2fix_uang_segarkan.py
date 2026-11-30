"""G2-fix (tinjauan akhir G2, jalur uang M-2 dan M-5).

M-2 — pintu yang mengubah nilai pesanan tanpa menyegarkan kode bayar: harga khusus disetujui
(`routers/so_approvals._recompute_so_totals`), qty disesuaikan eskalasi gudang (`routers/outbound_picking`), warna soft
catalogue (`cutting_service`), panjang sample saat potong (`sample_sale_service._reprice_order_line`). Sesudahnya
`billing_schedule_service.on_order_changed` (kait aman) → `payment_code_service.segarkan`: nominal kode tersimpan ikut.
Diuji lewat dua pintu yang bisa dipanggil langsung (harga khusus, panjang sample); dua lainnya memakai kait yang sama.

M-5 — `ar_receipt_service.list_open_orders` (sumber FIFO kwitansi, saldo kredit, target selisih) tidak memotong
diam-diam (`02_STANDAR` D4): dibaca berhalaman sampai habis, pesanan mati disaring di kueri.

Persiapan = alur API `test_G2A_T4_uang_diajukan_batal._pesan` (CBD 100 m × Rp10.000, tanpa PPN → kode Rp1.000.000).
Hitung tangan: harga Rp8.000 × 100 m = Rp800.000; sample 80 m × Rp10.000 = Rp800.000.
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso
from tests_mem.test_G2A_T4_uang_diajukan_batal import KSC, _pesan, _so, _unggahan_sementara, siap  # noqa: F401

pytestmark = pytest.mark.anyio


async def _kode(db, oid):
    return await db.payment_codes.find_one({"order_id": oid, "status": {"$ne": "batal"}}, {"_id": 0})


async def test_G2fix_U_M2a_harga_khusus_disetujui_menyegarkan_kode(klien, db, siap):
    from routers.so_approvals import _recompute_so_totals
    so = await _pesan(klien, db, siap)
    assert (await _kode(db, so["id"]))["amount"] == 1_000_000
    items = [dict(i) for i in so["items"]]
    items[0]["price"] = 8_000.0   # FIXTURE: harga yang disetujui (efek samping yang ditulis `_apply_decision`)
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"items": items}})
    cur = await _so(db, so["id"])
    await _recompute_so_totals(cur, {"id": siap["fin"]["id"], "name": siap["fin"]["name"]})
    assert round(float((await _so(db, so["id"]))["grand_total"]), 2) == 800_000
    assert (await _kode(db, so["id"]))["amount"] == 800_000


async def test_G2fix_U_M2b_panjang_sample_menyegarkan_kode(klien, db, siap):
    from services.sample_sale_service import _reprice_order_line
    so = await _pesan(klien, db, siap)
    items = [dict(i, is_sample=True) for i in so["items"]]   # FIXTURE: baris sample
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"items": items}})
    cur = await _so(db, so["id"])
    await _reprice_order_line(cur, siap["prd"], 80.0, "Uji Potong", "uji G2-fix")
    assert round(float((await _so(db, so["id"]))["grand_total"]), 2) == 800_000
    assert (await _kode(db, so["id"]))["amount"] == 800_000


async def test_G2fix_U_M5_daftar_pesanan_terbuka_tidak_terpotong(db, monkeypatch):
    """Halaman baca diperkecil menjadi 2 → 5 pesanan terbuka pelanggan tetap terbaca semua, urut tertua dulu; pesanan
    batal tidak ikut."""
    from services import ar_receipt_service as ars
    monkeypatch.setattr(ars, "HALAMAN_PESANAN", 2)
    cus = f"cus_g2fxm5_{uuid.uuid4().hex[:6]}"
    ids = []
    for i in range(6):
        oid = f"so_g2fxm5_{uuid.uuid4().hex[:6]}"
        await db.sales_orders.insert_one({
            "id": oid, "number": f"SO-M5-{i}", "entity_id": KSC, "customer_id": cus,
            "status": "cancelled" if i == 3 else "approved", "payment_term_code": "NET30",
            "payment_method_code": "transfer", "grand_total": 100_000.0, "total_amount": 100_000.0,
            "payments": [], "paid_total": 0.0, "created_at": f"2026-11-0{i + 1}T03:00:00+00:00"})
        if i != 3:
            ids.append(oid)
    rows = await ars.list_open_orders(cus, entity_id=KSC)
    assert [r["order_id"] for r in rows] == ids, rows
    assert now_iso()
