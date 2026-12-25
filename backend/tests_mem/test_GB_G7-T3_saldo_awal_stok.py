"""G7-T3 butir 3 — barang yang rollnya sudah masuk tetapi jurnalnya belum terbit tidak ikut terhitung di saldo awal
persediaan (dulu: masuk saldo awal, lalu dijurnal lagi oleh penerimaannya, jadi nilainya dua kali di buku).

* U1  saldo awal dicatat tepat di antara roll dan jurnal penerimaan → ditolak dan menyebut dokumennya; sesudah
      penerimaannya selesai berhasil, buku = stok.
* U2  penerimaan yang terhenti (server mati) atau jurnalnya gagal menahan saldo awal sampai dituntaskan.
* U3  penerimaan yang mulai selagi saldo awal dihitung menunggu sampai selesai, lalu berjalan.
* U4  PT lain tidak terganggu.
"""
from __future__ import annotations

import asyncio
import itertools
from typing import Any, Dict

import pytest

from core_utils import now_iso
from pembantu import pt_uji
from pembantu_bsk import roll, uid

pytestmark = pytest.mark.anyio
_no = itertools.count(1)
AWAL, TERIMA = 1_000_000.0, 1_000_000.0          # satu roll lama 50 yd × 20.000; terima 100 m × 10.000


async def _pt(db) -> str:
    from services.entity_lifecycle_service import invalidate_status_cache
    e = await pt_uji(f"G7T3S{next(_no)}")
    invalidate_status_cache()
    await roll(db, e, length=50)
    return e


async def _tugas(db, ent: str) -> Dict[str, Any]:
    pid, wid, tid, po = uid("prd"), uid("wh"), uid("tsk"), uid("po")
    await db.products.insert_one({"id": pid, "name": "Kain Uji", "sku": f"SKU-{pid}", "base_unit": "meter",
                                  "harga_pokok": 10_000, "price": 15_000, "is_active": True})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Uji", "entity_id": ent, "is_active": True})
    await db.purchase_orders.insert_one({
        "id": po, "po_number": f"PO/{po[-6:]}", "entity_id": ent, "status": "approved", "supplier_id": "s", "supplier_name": "S",
        "warehouse_id": wid, "tax_mode": "non_ppn", "total_amount": TERIMA, "grand_total": TERIMA, "created_at": now_iso(),
        "items": [{"line_id": "L1", "product_id": pid, "unit": "meter", "quantity": 100.0, "price": 10_000,
                   "line_total": TERIMA, "received_qty": 0.0}]})
    await db.wms_tasks.insert_one({
        "id": tid, "flow_type": "inbound", "status": "qc_check", "po_id": po, "po_number": f"PO/{po[-6:]}", "product_id": pid,
        "warehouse_id": wid, "entity_id": ent, "quantity": 100.0, "received_qty": 100.0, "unit": "meter",
        "legacy_in_flight": True, "supplier_dn_number": f"SJ-{tid[-6:]}", "created_at": now_iso()})
    return {"id": tid, "nomor": f"PO/{po[-6:]}"}


async def _catat(klien, kepala):
    return await klien.post("/api/gl/inventory-opening-balance", headers=kepala, params={"reason": "mulai keuangan"})


async def _rekon(ent: str) -> Dict[str, Any]:
    from services import gl_service as gl
    return (await gl.inventory_reconciliation([ent]))["rows"][0]


async def test_G7T3_A3_U1_saldo_awal_di_tengah_penerimaan(klien, db, sesi, monkeypatch):
    from services import gl_service as gl
    ent = await _pt(db)
    kepala, tugas = await sesi("admin@kainnusantara.id", entitas=ent), await _tugas(db, ent)
    asli, hasil = gl.post_goods_receipt, []

    async def sela(*a, **k):           # rollnya sudah masuk, jurnalnya belum
        hasil.append(await _catat(klien, kepala))
        return await asli(*a, **k)
    monkeypatch.setattr(gl, "post_goods_receipt", sela)
    r = await klien.post(f"/api/inbound/tasks/{tugas['id']}/complete", headers=kepala, json={})
    assert r.status_code == 200, r.text
    b = await _rekon(ent)
    assert b["gl_balance"] <= b["subledger_value"], f"nilai penerimaan dua kali di buku: {b['gl_balance']}"
    assert hasil[0].status_code == 409 and tugas["nomor"] in hasil[0].json()["detail"], hasil[0].text


async def test_G7T3_A3_U2_terhenti_atau_gagal_menahan(db):
    from services import gl_service as gl
    ent = await _pt(db)
    tugas = await _tugas(db, ent)

    async def catat() -> int:
        return (await gl.post_inventory_opening_balance("uji", reason="mulai keuangan", entity_ids=[ent]))["count"]
    await db.wms_tasks.update_one({"id": tugas["id"]}, {"$set": {"saga_lock": {
        "action": "inbound_complete", "started_at": "2020-01-01T00:00:00+00:00", "token": "x", "niat": {}}}})
    with pytest.raises(gl.TrueupNotAllowed) as e:
        await catat()
    assert tugas["nomor"] in str(e.value) and "Kunci Saga" in str(e.value)
    await db.wms_tasks.update_one({"id": tugas["id"]}, {"$unset": {"saga_lock": ""}, "$set": {
        "gl_posting": {"status": "failed", "entity_id": ent, "amount": 1}}})
    with pytest.raises(gl.TrueupNotAllowed):
        await catat()
    await db.wms_tasks.update_one({"id": tugas["id"]}, {"$set": {"gl_posting.status": "posted"}})
    assert await catat() == 1 and (await _rekon(ent))["difference"] == 0


async def test_G7T3_A3_U3_penerimaan_menunggu_saldo_awal(klien, db, sesi, monkeypatch):
    from services import gl_service as gl
    ent = await _pt(db)
    lain = await _pt(db)
    kepala, tugas = await sesi("admin@kainnusantara.id", entitas=ent), await _tugas(db, ent)
    kepala_lain, tugas_lain = await sesi("admin@kainnusantara.id", entitas=lain), await _tugas(db, lain)
    membaca, lanjut, asli = asyncio.Event(), asyncio.Event(), gl.inventory_reconciliation

    async def lambat(*a, **k):
        h = await asli(*a, **k)
        membaca.set()
        await asyncio.wait_for(lanjut.wait(), 30)
        return h
    monkeypatch.setattr(gl, "inventory_reconciliation", lambat)
    satu = asyncio.create_task(gl.post_inventory_opening_balance("uji", reason="mulai", entity_ids=[ent]))
    await asyncio.wait_for(membaca.wait(), 20)
    dua = asyncio.create_task(klien.post(f"/api/inbound/tasks/{tugas['id']}/complete", headers=kepala, json={}))
    r = await klien.post(f"/api/inbound/tasks/{tugas_lain['id']}/complete", headers=kepala_lain, json={})   # U4
    assert r.status_code == 200, r.text
    await asyncio.sleep(0.5)
    assert await db.inventory_rolls.count_documents({"grn_task_id": tugas["id"]}) == 0      # belum menyentuh stok
    lanjut.set()
    assert (await satu)["posted"][0]["amount"] == AWAL
    assert (await dua).status_code == 200
    monkeypatch.setattr(gl, "inventory_reconciliation", asli)
    b = await _rekon(ent)
    assert (b["gl_balance"], b["difference"]) == (AWAL + TERIMA, 0)


async def test_G7T3_A3_U3b_menunggu_terlalu_lama_kuncinya_lepas(klien, db, sesi, monkeypatch):
    from services import persediaan_berjalan as pb
    ent = await _pt(db)
    kepala, tugas = await sesi("admin@kainnusantara.id", entitas=ent), await _tugas(db, ent)
    monkeypatch.setattr(pb, "TUNGGU", 0.3)
    await db.order_work_locks.insert_one({"_id": f"saldo_awal_persediaan:{ent}", "token": "a", "sampai": "2999-01-01"})
    r = await klien.post(f"/api/inbound/tasks/{tugas['id']}/complete", headers=kepala, json={})
    assert r.status_code == 409 and "Saldo awal persediaan" in r.json()["detail"]["message"], r.text
    d = await db.wms_tasks.find_one({"id": tugas["id"]})
    assert "saga_lock" not in d and await db.inventory_rolls.count_documents({"grn_task_id": tugas["id"]}) == 0
    await db.order_work_locks.delete_many({})
    assert (await klien.post(f"/api/inbound/tasks/{tugas['id']}/complete", headers=kepala, json={})).status_code == 200
