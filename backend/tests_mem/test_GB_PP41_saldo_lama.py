"""PP-41 (PG-1141) — pembatalan kas yang sudah ada sebelum tombol Batalkan: saldo kas bulan lalu tidak berubah dan sama geraknya dengan buku besar."""
from datetime import date, timedelta

import pytest
from pembantu_g7t3 import dunia_uang, jalan, ku, serempak  # noqa: F401

pytestmark = pytest.mark.anyio
KSC = ku.KSC
LALU = (date.fromisoformat(ku.hari()).replace(day=1) - timedelta(days=1)).isoformat()


async def _saldo(db, sampai):
    """(buku kas semua rekening, buku besar akun kas dan bank) sampai tanggal itu."""
    from services import bank_service as bs
    kas = besar = 0.0
    async for a in db.bank_accounts.find({"entity_id": KSC}, {"_id": 0, "id": 1}):
        kas += sum(t["amount"] * (1 if t["direction"] == "in" else -1) for t in (await bs.account_ledger(a["id"]))["transactions"] if str(t["txn_date"])[:10] <= sampai)
    async for je in db.journal_entries.find({"entity_id": KSC, "status": {"$ne": "void"}}):
        if str(je["date"])[:10] <= sampai:
            besar += sum(float(x.get("debit") or 0) - float(x.get("credit") or 0) for x in je["lines"] if x["account_code"] in ("1-1100", "1-1110", "1-1120", "1-1130") or x.get("bank_account_id"))
    return round(kas, 2), round(besar, 2)


@pytest.mark.parametrize("nama", ["batal_bayar_hutang", "batal_bayar_kontrabon", "pindah_dana_batal", "opname_batal", "biaya_kampanye_batal", "titipan_batal", "kwitansi_batal_uang_titipan"])
async def test_saldo_bulan_lalu_tetap(nama, klien, kepala_admin, db, dunia_uang):  # noqa: F811
    siap, aksi, *_ = ku.S[nama]
    lama = {c: [x["id"] async for x in db[c].find({}, {"_id": 0, "id": 1})] for c in ("cash_transactions", "journal_entries")}
    c = await jalan(klien, kepala_admin, siap(serempak(db), dunia_uang))
    for coll, kolom in (("cash_transactions", "txn_date"), ("journal_entries", "date")):
        await db[coll].update_many({"id": {"$nin": lama[coll]}}, {"$set": {kolom: LALU}})
    kas = [k["id"] async for k in db.cash_transactions.find({"id": {"$nin": lama["cash_transactions"]}, "status": {"$ne": "void"}})]
    lalu, kini = await _saldo(db, LALU), await _saldo(db, ku.hari())
    jalur, isi, *_ = aksi(c)
    r = await klien.post("/api" + jalur, headers={**kepala_admin, "X-Entity-Id": KSC}, json=isi)
    assert r.status_code == 200, r.text
    batal = [k async for k in db.cash_transactions.find({"id": {"$in": kas}, "status": "void"})]
    assert batal and all(k["void_date"] == ku.hari() for k in batal), batal
    assert await _saldo(db, LALU) == lalu, "saldo bulan lalu berubah"
    akhir = await _saldo(db, ku.hari())
    assert round(akhir[0] - kini[0], 2) == round(akhir[1] - kini[1], 2), (kini, akhir)
