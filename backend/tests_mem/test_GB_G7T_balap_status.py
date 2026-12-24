"""G7-T — dua orang memutus dokumen yang sama bersamaan, dan pembatalan yang prosesnya mati di tengah jalan.

SKM-01: pesanan yang sedang dibatalkan tidak dihidupkan lagi oleh pindai-ambil, dan statusnya berganti sebelum rollnya
dilepas. SKM-02: tagihan pemasok disetujui dan ditolak bersamaan → satu keputusan. KB-13: keputusan "Potong" hanya
tersimpan bila potongannya diterima. KB-12: retur tolak QC yang barangnya tidak keluar tidak bisa disetujui."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
AKTOR = {"id": "user_admin_01", "name": "Budi Santoso", "role": "admin"}


def _lalu(menit):
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


async def _pesanan(db, **k):
    x = uuid.uuid4().hex[:8]
    so = {"id": f"so_{x}", "number": f"SO-{x}", "entity_id": KSC, "customer_id": f"cus_{x}", "customer_name": "Toko Uji",
          "status": "confirmed", "grand_total": 1_000_000.0, "payments": [], "items": [], "created_at": now_iso(), **k}
    await db.sales_orders.insert_one(dict(so))
    await db.inventory_rolls.insert_one({
        "id": f"roll_{x}", "roll_no": f"R-{x}", "product_id": f"prd_{x}", "warehouse_id": "wh_uji", "owner_entity_id": KSC,
        "status": "committed", "length_remaining": 10.0, "unit": "meter", "bin_id": "bin_a",
        "reserved_ref": {"type": "sales_order", "id": so["id"]}, "created_at": now_iso()})
    await db.wms_tasks.insert_one({
        "id": f"wms_{x}", "flow_type": "outbound", "entity_id": KSC, "order_id": so["id"], "product_id": f"prd_{x}",
        "warehouse_id": "wh_uji", "quantity": 10.0, "picked_qty": 0.0, "shipped_qty": 0.0, "status": "picking",
        "scan_log": [], "created_at": now_iso(), "updated_at": now_iso()})
    return so, f"roll_{x}", f"wms_{x}"


async def test_SKM01_pindai_ambil_di_sela_pembatalan(aplikasi, db, monkeypatch):
    from services import roll_service, so_cancel_service as sc
    from services.fulfillment_status import recompute_so_status
    so, roll, tugas = await _pesanan(db)
    asli = roll_service.release_order_rolls

    async def di_sela(order_id, **k):
        await db.wms_tasks.update_one({"id": tugas, "status": {"$ne": "cancelled"}}, {"$set": {"picked_qty": 10.0}})
        await recompute_so_status(order_id)   # petugas gudang memindai tepat saat roll dilepas
        return await asli(order_id, **k)
    monkeypatch.setattr(roll_service, "release_order_rolls", di_sela)
    hasil = await sc.execute_cancel(so["id"], AKTOR, "pelanggan membatalkan")
    kini = await db.sales_orders.find_one({"id": so["id"]})
    r = await db.inventory_rolls.find_one({"id": roll})
    assert (hasil["status"], kini["status"], r["status"], r["reserved_ref"]) == ("cancelled", "cancelled", "available", None)
    assert "saga_lock" not in kini and "saga_lock" not in hasil
    assert (await db.wms_tasks.find_one({"id": tugas}))["status"] == "cancelled"


async def test_SKM01_hitung_status_tidak_menimpa_status_yang_baru_berganti(aplikasi, db, monkeypatch):
    from services import fulfillment_status as fs
    so, _, tugas = await _pesanan(db)
    await db.wms_tasks.update_one({"id": tugas}, {"$set": {"picked_qty": 10.0}})

    class Sela:   # pesanan dibatalkan sesudah dibaca, sebelum statusnya ditulis
        sales_orders = db.sales_orders
        wms_tasks = property(lambda self: self)

        def find(self, *a, **k):
            self.cari = db.wms_tasks.find(*a, **k)
            return self

        async def to_list(self, n):
            await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "cancelled"}})
            return await self.cari.to_list(n)
    monkeypatch.setattr(fs, "db", Sela())
    assert await fs.recompute_so_status(so["id"]) == "cancelled"
    assert (await db.sales_orders.find_one({"id": so["id"]}))["status"] == "cancelled"


async def test_SKM01_pembatalan_yang_mati_diteruskan(aplikasi, db):
    from services import niat
    so, roll, tugas = await _pesanan(db, status="cancelled", cancel_reason="batal", cancel_request_id="r1",
                                     cancel_request={"id": "r1", "status": "pending", "action": "cancel", "reason": "batal"},
                                     saga_lock={"action": "order_cancel", "token": "t", "started_at": _lalu(12), "by": "Budi",
                                                "niat": {"dari": "confirmed", "reason": "batal", "request_id": "r1", "pelaku": AKTOR}})
    await niat.sapu()
    kini = await db.sales_orders.find_one({"id": so["id"]})
    assert "saga_lock" not in kini and not kini.get("cancel_request") and kini["cancel_requests"][0]["status"] == "approved"
    assert (await db.inventory_rolls.find_one({"id": roll}))["status"] == "available"
    assert (await db.wms_tasks.find_one({"id": tugas}))["status"] == "cancelled"


async def test_SKM01_barang_sedang_dikirim_tidak_bisa_dibatalkan(aplikasi, db):
    from fastapi import HTTPException
    from services import so_cancel_service as sc
    so, roll, tugas = await _pesanan(db)
    await db.wms_tasks.update_one({"id": tugas}, {"$set": {"saga_lock": {"action": "dispatch", "token": "x", "started_at": now_iso()}}})
    with pytest.raises(HTTPException) as g:
        await sc.execute_cancel(so["id"], AKTOR, "batal")
    kini = await db.sales_orders.find_one({"id": so["id"]})
    assert g.value.status_code == 409 and kini["status"] == "confirmed" and "saga_lock" not in kini
    assert (await db.inventory_rolls.find_one({"id": roll}))["status"] == "committed"


async def test_SKM02_ditolak_saat_baru_saja_disetujui(klien, kepala_admin, db, monkeypatch):
    from services import approval_policy_service as aps
    b = {"id": f"vb_{uuid.uuid4().hex[:8]}", "bill_number": "VB-G7T", "entity_id": KSC, "status": "pending_approval",
         "supplier_id": "sup_x", "supplier_name": "Pemasok", "grand_total": 1000.0, "subtotal": 1000.0, "created_at": now_iso()}
    await db.vendor_bills.insert_one(dict(b))

    async def disetujui_orang_lain(*a, **k):
        await db.vendor_bills.update_one({"id": b["id"]}, {"$set": {"status": "posted", "approval_status": "approved"}})
    monkeypatch.setattr(aps, "assert_can_decide", disetujui_orang_lain)
    r = await klien.post(f"/api/vendor-bills/{b['id']}/reject", json={"notes": "salah harga"}, headers=kepala_admin)
    assert r.status_code == 409, r.text
    assert (await db.vendor_bills.find_one({"id": b["id"]}))["status"] == "posted"


async def test_KB13_keputusan_potong_ditolak_bila_potongannya_ditolak(aplikasi, db):
    from services import contra_bon_service as cbs
    alasan = (await cbs.reasons())[0]["code"]
    x = uuid.uuid4().hex[:8]
    await db.contra_bons.insert_one({
        "id": f"cb_{x}", "number": f"CB-{x}", "entity_id": KSC, "supplier_id": "sup_x", "supplier_name": "Pemasok",
        "status": "draft", "version": 1, "created_at": now_iso(), "decisions": [], "deductions": [], "payments": [],
        "timeline": [], "bills": [{"bill_id": "vb_x", "bill_number": "VB-X", "applied_amount": 1000.0, "match": {
            "status": "variance", "exceptions": [{"key": "k1", "bill_id": "vb_x", "amount": 200.0, "detail": "harga lebih"}]}}]})
    isi = {"exception_key": "k1", "action": "deduct", "reason_code": alasan}
    with pytest.raises(cbs.ContraBonError):
        await cbs.decide(f"cb_{x}", {**isi, "amount": 5000}, AKTOR, [KSC])
    kini = await db.contra_bons.find_one({"id": f"cb_{x}"})
    assert kini["decisions"] == [] and kini["deductions"] == []
    await cbs.decide(f"cb_{x}", isi, AKTOR, [KSC])
    kini = await db.contra_bons.find_one({"id": f"cb_{x}"})
    assert [d["action"] for d in kini["decisions"]] == ["deduct"] and kini["totals"]["net_payable"] == 800.0


async def test_KB12_retur_qc_tanpa_barang_keluar_tidak_bisa_disetujui(aplikasi, db):
    from services import purchase_return_service as prs
    rid = f"pret_{uuid.uuid4().hex[:8]}"
    await db.purchase_returns.insert_one({
        "id": rid, "number": "PR-G7T", "status": "pending_approval", "source": "qc_reject", "stock_adjusted": True,
        "entity_id": KSC, "warehouse_id": "wh_uji", "supplier_id": "sup_x", "items": [{"product_id": "p", "quantity": 30, "qty_base": 30.0}],
        "total_amount": 1000.0, "ppn_amount": 0, "grand_total": 1000.0, "created_at": now_iso()})
    with pytest.raises(ValueError, match="tidak lengkap"):
        await prs.approve_and_adjust_stock(rid, "Budi")
    assert (await db.purchase_returns.find_one({"id": rid}))["status"] == "pending_approval"
