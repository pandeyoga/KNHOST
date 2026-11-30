"""Perbaikan G4 putaran susulan NB-3 (Minor) — `void_payment` memeriksa ulang kas SESUDAH klaim saga kontrabon.

Status cocok-mutasi kas (`reconciled_amount`) dulu hanya dibaca sebelum klaim; pencocokan mutasi bank tidak memakai kunci
saga kontrabon, jadi di sela pemeriksaan dan klaim kas bisa tercocok lalu tetap di-void (mutasi bank menunjuk kas void).
Sekarang dibaca ulang di bawah klaim: tercocok → kunci dilepas, 409, tidak ada yang berubah.
"""
import pytest

from g4fix_kontrabon_bantu import batal_bayar, kontrabon_biaya_lunas, siapkan

SIMPAN: dict = {}


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin):
    SIMPAN.clear()
    SIMPAN.update(await siapkan(klien, db, kepala_admin, "NB3"))
    return SIMPAN


async def test_G4fix_NB3_kas_tercocok_di_sela_periksa_dan_klaim(klien, db, siap, monkeypatch):
    from services import contra_bon_service as cbs
    cb, ids, pay = await kontrabon_biaya_lunas(klien, db, siap)
    asli = cbs._periksa_pembalik_kas

    async def _cocok_di_sela(txn, entity_id, tgl):   # langkah PERIKSA terakhir sebelum klaim
        await asli(txn, entity_id, tgl)
        await db.cash_transactions.update_one({"id": txn["id"]}, {"$set": {"reconciled_amount": 1_400_000}})
    monkeypatch.setattr(cbs, "_periksa_pembalik_kas", _cocok_di_sela)
    r = await batal_bayar(klien, siap["h"], cb["id"], pay["id"])
    assert r.status_code == 409 and "mutasi bank" in r.json()["detail"], r.text
    kas = await db.cash_transactions.find_one({"id": pay["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] != "void"
    assert not await db.journal_entries.find_one({"source_type": "cash_transaction_void", "source_id": kas["id"]})
    c = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    assert c["status"] == "paid" and "saga_lock" not in c and not c["payments"][0].get("voided")
    for i in ids:
        assert (await db.vendor_bills.find_one({"id": i}, {"_id": 0}))["amount_paid"] == 700_000
