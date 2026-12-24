"""G5-D — proses awal: hanya lot yang berbeda dihitung ulang, pesanan riwayat tidak ikut dijurnal, dokumen baru tetap."""
import pytest

from core_utils import new_id, now_iso


async def _pesanan(db, oid, **lain):
    await db.sales_orders.insert_one({
        "id": oid, "number": oid.upper(), "entity_id": "ent_ksc", "customer_id": "cust_g5d", "customer_name": "Toko Riwayat",
        "status": "done", "created_at": now_iso(), "updated_at": now_iso(),
        "items": [{"product_id": "prd_x", "quantity": 1, "unit": "yard", "price": 1000000, "category": "Katun", "unit_cost": 1}],
        "subtotal": 1000000, "total": 1000000, "grand_total": 1110000, "tax_amount": 110000, **lain})


async def _jurnal(db, oid):
    return await db.journal_entries.count_documents({"$or": [{"source_id": oid}, {"ref.order_id": oid}]})


async def test_hanya_lot_yang_berbeda_dihitung_ulang(aplikasi, db, monkeypatch):
    from services import lot_migration, lot_service
    await lot_migration.recompute_all()
    assert await lot_service.lot_tidak_cocok() == []
    lot = await db.inventory_lots.find_one({"active_roll_count": {"$gt": 0}})
    benar = {k: lot.get(k) for k in ("roll_count", "qty_remaining", "qty_available", "status_breakdown")}
    await db.inventory_lots.update_one({"id": lot["id"]}, {"$set": {"qty_remaining": 1, "status_breakdown": {"available": 1}}})
    dihitung = []
    asli = lot_service.recompute

    async def _catat(lid, *a, **k):
        dihitung.append(lid)
        return await asli(lid, *a, **k)
    monkeypatch.setattr(lot_service, "recompute", _catat)
    await lot_migration.recompute_all()
    sesudah = await db.inventory_lots.find_one({"id": lot["id"]})
    assert dihitung == [lot["id"]]
    assert {k: sesudah.get(k) for k in benar} == benar


async def test_pesanan_riwayat_tidak_dijurnal_saat_menyala(aplikasi, db):
    import bootstrap
    await _pesanan(db, "so_g5d_riwayat")                         # selesai, tanpa surat jalan
    await _pesanan(db, "so_g5d_impor", riwayat_impor=True)
    await bootstrap.isi_ulang_jurnal()
    assert await _jurnal(db, "so_g5d_riwayat") == 0 and await _jurnal(db, "so_g5d_impor") == 0


async def test_sinkron_penuh_tetap_menjurnal_kecuali_riwayat_impor(aplikasi, db):
    from services import gl_service
    hasil = await gl_service.backfill_journals()
    assert hasil["errors"] == []
    assert await _jurnal(db, "so_g5d_riwayat") >= 1 and await _jurnal(db, "so_g5d_impor") == 0
    ulang = await gl_service.backfill_journals()
    assert ulang["total"] == 0                                    # aman diulang


async def test_kas_yang_jurnalnya_belum_terbit_tetap_dijaring(aplikasi, db):
    import bootstrap
    contoh = await db.cash_transactions.find_one({"status": {"$ne": "void"}, "gl_posted": {"$ne": True}}, {"_id": 0})
    if not contoh:
        pytest.skip("tidak ada kas contoh")
    kas = {**contoh, "id": new_id("cash"), "number": "KAS-G5D", "created_at": now_iso(), "amount": 12345}
    await db.cash_transactions.insert_one(dict(kas))
    await bootstrap.isi_ulang_jurnal()
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction", "source_id": kas["id"]}) == 1


async def test_pengisian_lama_hanya_sekali(aplikasi, db):
    import bootstrap
    kali = []

    async def _hitung():
        kali.append(1)
    await bootstrap._sekali("uji:sekali", _hitung)
    await bootstrap._sekali("uji:sekali", _hitung)
    assert kali == [1]
    tanda = {m["id"] async for m in db.migrations.find({}, {"_id": 0, "id": 1})}
    assert {"g5d:kas_kwitansi_lama", "g5d:taut_pr_po_lama", "gl_isi_ulang"} <= tanda
