"""P1-F — pintu batal melihat uang yang sudah bergerak: kas yang sudah dicocokkan dengan mutasi bank tidak bisa dibatalkan lewat
dokumen mana pun (juga bila pencocokannya datang sesudah pemeriksaan), kas yang sedang dibatalkan tidak bisa dicocokkan, dan
titipan bank yang uangnya sudah keluar tidak bisa dibatalkan."""
from __future__ import annotations

import pytest

from pembantu_g7t3 import dunia_uang, jalan, ku, serempak  # noqa: F401

pytestmark = pytest.mark.anyio
KSC = ku.KSC


async def _kirim(klien, h, jalur, isi=None):
    return await klien.post("/api" + jalur, headers={**h, "X-Entity-Id": KSC}, json=isi or {})


async def _cocokkan(db, kas_id, nilai=None):
    k = await db.cash_transactions.find_one({"id": kas_id})
    await db.cash_transactions.update_one({"id": kas_id}, {"$set": {
        "reconciled": True, "reconciled_amount": nilai or k["amount"], "matched_line_ids": ["stl_lain"], "matched_line_id": "stl_lain"}})


def _dicocokkan_di_sela(monkeypatch, db, *nama):
    """Kasnya dicocokkan orang lain sesudah semua pemeriksaan pemanggil, tepat sebelum pintu batal dipanggil."""
    from services import kas_void_klaim as kvk
    for n in nama:
        asli = getattr(kvk, n)

        async def _bungkus(sasaran, *a, _asli=asli, **k):
            for i in ([sasaran] if isinstance(sasaran, str) else sasaran):
                if i and await db.cash_transactions.find_one({"id": i}):
                    await _cocokkan(db, i)
            return await _asli(sasaran, *a, **k)
        monkeypatch.setattr(kvk, n, _bungkus)


async def _utuh(db, ref_id):
    kas = await db.cash_transactions.find({"ref_id": ref_id}, {"_id": 0}).to_list(None)
    assert kas and all(k["status"] != "void" and not k.get("voiding") for k in kas), kas
    ids = [k["id"] for k in kas]
    assert await db.journal_entries.count_documents({"source_id": {"$in": ids}, "source_type": {"$in": [
        "cash_transaction_void", "cash_transaction_reversal"]}, "status": {"$ne": "void"}}) == 0


@pytest.mark.parametrize("nama,koleksi", [("opname_batal", "cash_counts"), ("pindah_dana_batal", "fund_transfers"),
                                          ("biaya_kampanye_batal", "mkt_campaign_costs")])
async def test_dicocokkan_di_sela_dokumen_kas(nama, koleksi, klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    siap, aksi, _ = ku.S[nama]
    c = await jalan(klien, kepala_admin, siap(serempak(db), dunia_uang))
    _dicocokkan_di_sela(monkeypatch, db, "batal_kas" if koleksi == "mkt_campaign_costs" else "tahan")
    jalur, isi, *_ = aksi(c)
    r = await _kirim(klien, kepala_admin, jalur, isi)
    assert r.status_code != 200 or "cocok" in r.text, r.text
    await _utuh(db, c["id"])
    d = await db[koleksi].find_one({"id": c["id"]})
    assert not str(d["status"]).startswith(("void", "batal")) and "saga_lock" not in d, d["status"]


async def _kwitansi(klien, h, db, w):
    c = await jalan(klien, h, ku.siap_kasus_kwitansi(serempak(db), w))
    return c, (await db.cash_transactions.find_one({"ref_type": "ar_receipt", "ref_id": c["rc"]}))["id"]


async def test_kwitansi_dicocokkan_di_sela(klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    c, kas = await _kwitansi(klien, kepala_admin, db, dunia_uang)
    _dicocokkan_di_sela(monkeypatch, db, "tahan")
    r = await _kirim(klien, kepala_admin, f"/ar-receipts/{c['rc']}/void", {"reason": "uji batal"})
    assert r.status_code == 409 and "mutasi bank" in r.text, r.text
    await _utuh(db, c["rc"])
    assert (await db.sales_orders.find_one({"id": c["so"][0]}))["paid_total"] == 600_000
    rc = await db.ar_receipts.find_one({"id": c["rc"]})
    assert rc["status"] != "void" and "saga_lock" not in rc


async def test_kas_sedang_dibatalkan_tidak_bisa_dicocokkan(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    from services import kas_void_klaim as kvk
    c, kas = await _kwitansi(klien, kepala_admin, db, dunia_uang)
    stl = ku._mutasi(serempak(db), dunia_uang, 600_000)
    assert await kvk.tahan([kas], pemilik=c["rc"], dokumen="ar_receipts") == [kas]
    r = await _kirim(klien, kepala_admin, f"/bank-reconciliation/lines/{stl}/match", {"txn_id": kas})
    assert r.status_code in (400, 409) and "dibatalkan" in r.text, r.text
    with pytest.raises(kvk.KasTidakDibatalkan):   # pembatalan lain tidak bisa menyerobot
        await kvk.tahan([kas], pemilik="lain", dokumen="x")
    await kvk.lepas([kas], pemilik=c["rc"])
    r = await _kirim(klien, kepala_admin, f"/bank-reconciliation/lines/{stl}/match", {"txn_id": kas})
    assert r.status_code == 200, r.text
    r = await _kirim(klien, kepala_admin, f"/ar-receipts/{c['rc']}/void", {"reason": "uji batal"})
    assert r.status_code == 409, r.text


async def test_putusan_kembalikan_uang_sudah_cocok_tidak_bisa_dibalik(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    from services import payment_variance_service as pvs
    cus = ku._toko(serempak(db), deposit_balance=0.0, titipan_per_pt={KSC: 0.0}, titipan_rev=1)
    did, kas = ku.uid("pvd"), ku.uid("cash")
    await db.cash_transactions.insert_one({"id": kas, "number": kas, "entity_id": KSC, "direction": "out", "amount": 50_000.0, "status": "posted",
                                           "ref_type": "ar_refund", "ref_id": did, "created_at": ku.kini()})
    await db.payment_variance_decisions.insert_one({
        "id": did, "number": did, "kind": "refund", "status": "done", "amount": 50_000.0, "customer_id": cus, "entity_id": KSC,
        "effect": {"refund": {"cash_txn_id": kas, "deposit_taken": True}}, "created_at": ku.kini()})
    await _cocokkan(db, kas)
    with pytest.raises(pvs.VarianceConflict, match="mutasi bank"):
        await pvs.reverse_decision(did, "salah putus", {"id": "u", "name": "Manajer"})
    d = await db.payment_variance_decisions.find_one({"id": did})
    assert d["status"] == "done" and "saga_lock" not in d
    assert (await db.cash_transactions.find_one({"id": kas}))["status"] == "posted"
    assert (await db.customers.find_one({"id": cus}))["deposit_balance"] == 0


async def test_titipan_bank_yang_uangnya_sudah_keluar_tidak_bisa_dibatalkan(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    siap, aksi, _ = ku.S["kasus_titipan_kembali"]
    c = await jalan(klien, kepala_admin, siap(serempak(db), dunia_uang))
    jalur, isi, *_ = aksi(c)
    r = await _kirim(klien, kepala_admin, jalur, isi)
    assert r.status_code == 200, r.text
    r = await _kirim(klien, kepala_admin, f"/bank-reconciliation/lines/{c['stl']}/holding/cancel")
    assert r.status_code == 400 and "Rp 700.000" in r.text, r.text
    ln = await db.bank_statement_lines.find_one({"id": c["stl"]})
    assert (ln["status"], ln["holding_remaining"]) == ("holding", 300_000) and "saga_lock" not in ln
    assert (await db.cash_transactions.find_one({"id": ln["holding"]["cash_txn_id"]}))["status"] == "posted"


async def test_titipan_bank_berkurang_di_sela_pembatalan(klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    from services import atomic_claim as saga
    c = await jalan(klien, kepala_admin, ku.siap_titip_batal(serempak(db), dunia_uang))
    asli = saga.claim

    async def _claim(koleksi, i, aksi, **k):
        if aksi == "cancel_holding":   # orang lain mengembalikan sebagian uangnya sesudah pembatalan ini memeriksa
            await db.bank_statement_lines.update_one({"id": i}, {"$set": {"holding_remaining": 300_000.0}})
        return await asli(koleksi, i, aksi, **k)
    monkeypatch.setattr(saga, "claim", _claim)
    r = await _kirim(klien, kepala_admin, f"/bank-reconciliation/lines/{c['id']}/holding/cancel")
    assert r.status_code == 409, r.text
    ln = await db.bank_statement_lines.find_one({"id": c["id"]})
    assert ln["status"] == "holding" and (await db.cash_transactions.find_one({"id": ln["holding"]["cash_txn_id"]}))["status"] == "posted"


async def test_titipan_bank_utuh_tetap_bisa_dibatalkan(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    c = await jalan(klien, kepala_admin, ku.siap_titip_batal(serempak(db), dunia_uang))
    r = await _kirim(klien, kepala_admin, f"/bank-reconciliation/lines/{c['id']}/holding/cancel")
    assert r.status_code == 200, r.text
    assert (await db.bank_statement_lines.find_one({"id": c["id"]}))["status"] == "unmatched"
    assert {k["status"] async for k in db.cash_transactions.find({"ref_id": c["id"]})} == {"void"}
