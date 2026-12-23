"""KODE perbaikan (pembersihan produksi 22 Des, permintaan koordinator) — benih data CONTOH bisnis saat start hanya mode
demo (`bootstrap._contoh_on`): produksi (demo MATI) tidak mengisi ulang koleksi bisnis yang dikosongkan; demo NYALA =
perilaku lama. Benih konfigurasi (satuan, kategori, izin, PT, bagan akun) tetap.

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_KODE9_seed_demo.py
"""
import pytest

BISNIS = ("warehouses", "products", "inventory_balances", "inventory_movements", "inventory_rolls", "customers",
          "suppliers", "cash_transactions", "purchase_requisitions", "hr_employees", "hr_attendance", "hr_devices")


async def _kosongkan(db):
    for c in (*BISNIS, "journal_entries"):
        await db[c].delete_many({})


async def test_demo_mati_tidak_mengisi_ulang_koleksi_bisnis(db, monkeypatch):
    import bootstrap
    monkeypatch.setenv("KN_DEMO_DATA", "false")
    monkeypatch.setenv("KN_SEED_FIXTURE_UJI", "false")
    assert bootstrap._contoh_on() is False
    await _kosongkan(db)
    await bootstrap.run_bootstrap()                                    # start ulang di atas salinan yang dikosongkan
    # bukan contoh (tetap disemai): jenis BS kiloan bawaan (`bs_kiloan`) & cermin PT grup sebagai pemasok (`group_entity_id`)
    saring = {"products": {"bs_kiloan": {"$ne": True}}, "suppliers": {"group_entity_id": {"$in": [None, ""]}}}
    isi = {c: await db[c].count_documents(saring.get(c, {})) for c in BISNIS}
    assert isi == {c: 0 for c in BISNIS}, isi
    assert await db.journal_entries.count_documents({}) == 0          # tanpa kas contoh → tanpa jurnal "Setoran modal"
    # benih konfigurasi tetap ada
    assert await db.uoms.count_documents({}) > 0 and await db.business_entities.count_documents({}) > 0
    assert await db.users.count_documents({}) > 0 and await db.permission_settings.count_documents({}) > 0


async def test_demo_nyala_perilaku_lama(db, monkeypatch):
    import bootstrap
    monkeypatch.setenv("KN_DEMO_DATA", "true")
    monkeypatch.setenv("KN_SEED_FIXTURE_UJI", "false")
    await _kosongkan(db)
    await bootstrap.seed_data()
    await bootstrap.ensure_inventory_rolls()
    await bootstrap.seed_procurement()
    await bootstrap.seed_hr_foundation()
    await bootstrap.seed_hr_attendance_foundation()
    isi = {c: await db[c].count_documents({}) for c in BISNIS}
    assert all(isi.values()), isi
    assert await db.customers.count_documents({"created_by": "seed"}) == 3
    assert await db.cash_transactions.count_documents({"description": {"$regex": "^Setoran modal awal"}}) == 1
    assert await db.purchase_requisitions.count_documents({}) == 2


def test_fixture_uji_hanya_di_database_tiruan(monkeypatch):
    import bootstrap

    import db as dbmod
    monkeypatch.setenv("KN_DEMO_DATA", "false")
    monkeypatch.setenv("KN_SEED_FIXTURE_UJI", "true")
    assert bootstrap._fixture_uji_on() is True                         # kerangka uji (mongomock)
    monkeypatch.setattr(dbmod, "client", object())                     # klien MongoDB sungguhan
    assert bootstrap._fixture_uji_on() is False and bootstrap._contoh_on() is False   # tidak berlaku
