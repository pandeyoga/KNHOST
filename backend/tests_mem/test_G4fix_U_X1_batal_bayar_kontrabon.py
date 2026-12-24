"""Perbaikan tinjauan akhir G4 (kursi uang) X-1 (pra-ada sejak P18 APAR-01) — batal pembayaran yang berasal dari KONTRABON.

Dulu "Batalkan" satu pembayaran tagihan yang dilunasi lewat kontrabon me-void kas kontrabon UTUH (semua tagihannya) dan
hanya membuka sisa tagihan itu: kontrabon 2 × Rp 700.000 dibayar Rp 1.400.000; batal tagihan 1 → kas 1.400.000 void,
tagihan 2 tetap lunas → buku besar hutang naik 1.400.000, buku pembantu naik 700.000.

Ruling pemimpin: batal bayar PER TAGIHAN untuk pembayaran dari kontrabon → 409 "Pembayaran ini bagian dari kontrabon
<nomor>; batalkan pembayaran kontrabon itu." Pembatalan di tingkat kontrabon (`POST /contra-bons/{id}/payments/{pid}/void`)
membuka kembali SEMUA tagihannya: PERIKSA (alasan, izin per jenis, kas belum dicocokkan, periode tanggal pembalik) →
klaim saga kontrabon → pembalik kas lewat `post_durable(raise_on_fail)` → pelunasan tiap tagihan dibatalkan → kontrabon
kembali bisa dibayar.

Hitungan: Hutang Biaya (2-1120) sesudah dua tagihan = 1.400.000; sesudah bayar kontrabon = 0; sesudah batal di tingkat
kontrabon = 1.400.000 = Σ sisa dua tagihan (700.000 + 700.000) → selisih rekonsiliasi biaya 0.
"""
import pytest

from pembantu import saldo_akun, tutup_periode
from services import config_resolver as resolver
from services.book_date import tanggal_buku

KSC = "ent_ksc"
REK = "rek_x1"
BARIS = [{"description": "Sewa ruang rapat", "expense_account_code": "6-4100", "amount": 700000}]
SIMPAN: dict = {}


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    if SIMPAN:
        return SIMPAN
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-fix X-1")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa X1"})
    assert r.status_code == 200, r.text
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank X1", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    SIMPAN.update(vid=r.json()["id"], h={**kepala_admin, "X-Entity-Id": KSC}, n=0)
    return SIMPAN


async def _kontrabon_lunas(klien, db, s):
    """Dua tagihan biaya × 700.000 dalam satu kontrabon (disetujui), dibayar 1.400.000 → (cb, [id tagihan], pembayaran)."""
    ids = []
    for _ in range(2):
        s["n"] += 1
        r = await klien.post("/api/expense-bills", headers=s["h"], json={
            "vendor_id": s["vid"], "supplier_invoice_no": f"INV-X1-{s['n']}", "bill_date": tanggal_buku(),
            "lines": BARIS, "tax_mode": "non_ppn"})
        assert r.status_code == 200, r.text
        r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=s["h"])
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
        ids.append(r.json()["id"])
    r = await klien.post("/api/contra-bons", headers=s["h"], json={
        "supplier_id": s["vid"], "entity_id": KSC, "bills": [{"bill_id": i} for i in ids]})
    assert r.status_code == 200, r.text
    cb = r.json()
    await db.contra_bons.update_one({"id": cb["id"]}, {"$set": {"status": "approved"}})
    r = await klien.post(f"/api/contra-bons/{cb['id']}/pay", headers={**s["h"], "Idempotency-Key": f"x1-{cb['id']}"},
                         json={"amount": 1400000, "paid_at": tanggal_buku(), "bank_account_id": REK,
                               "method": "transfer"})
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    cb = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    return cb, ids, cb["payments"][0]


async def _rekon_biaya(klien, h):
    r = await klien.get("/api/vendor-bills/payables/summary", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["reconciliation_by_ledger"]["biaya"]


async def test_G4fix_X1_batal_per_tagihan_ditolak_tanpa_tulisan(klien, db, siap):
    cb, ids, bayar = await _kontrabon_lunas(klien, db, siap)
    b1 = await db.vendor_bills.find_one({"id": ids[0]}, {"_id": 0})
    entri = b1["payments"][0]
    assert entri["contra_bon_id"] == cb["id"]
    r = await klien.post(f"/api/vendor-bills/{ids[0]}/payments/{entri['id']}/void", headers=siap["h"],
                         json={"notes": "salah rekening bayar"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == (f"Pembayaran ini bagian dari kontrabon {cb['number']}; batalkan pembayaran kontrabon "
                                  "itu.")
    kas = await db.cash_transactions.find_one({"id": bayar["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] != "void"
    for i in ids:
        b = await db.vendor_bills.find_one({"id": i}, {"_id": 0})
        assert (b["status"], b["amount_paid"]) == ("paid", 700000) and not any(p.get("voided") for p in b["payments"])


async def test_G4fix_X1_batal_di_tingkat_kontrabon_membuka_semua_tagihan(klien, db, siap):
    hutang_awal = await saldo_akun("2-1120", KSC)
    cb, ids, bayar = await _kontrabon_lunas(klien, db, siap)
    assert await saldo_akun("2-1120", KSC) == hutang_awal   # +1.400.000 tagihan − 1.400.000 bayar
    r = await klien.post(f"/api/contra-bons/{cb['id']}/payments/{bayar['id']}/void", headers=siap["h"],
                         json={"note": "salah rekening bayar"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "approved" and out["totals"]["paid_total"] == 0 and out["totals"]["outstanding"] == 1400000
    p = next(x for x in out["payments"] if x["id"] == bayar["id"])
    assert p["voided"] is True and p["void_reason"] == "salah rekening bayar"
    assert all(b["settled_amount"] == 0 for b in out["bills"])
    # Kas void + jurnal pembalik kebalikan persis jurnal kas asal, bertanggal hari ini.
    kas = await db.cash_transactions.find_one({"id": bayar["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] == "void" and kas["void_gl_status"] == "posted"
    asal = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    rev = await db.journal_entries.find_one({"source_type": "cash_transaction_void", "source_id": kas["id"]}, {"_id": 0})
    assert {(ln["account_code"], ln["credit"], ln["debit"]) for ln in asal["lines"]} == \
        {(ln["account_code"], ln["debit"], ln["credit"]) for ln in rev["lines"]}
    # SEMUA tagihan terbuka lagi; buku besar = buku pembantu.
    for i in ids:
        b = await db.vendor_bills.find_one({"id": i}, {"_id": 0})
        assert (b["status"], b["amount_paid"]) == ("posted", 0), (b["status"], b["amount_paid"])
        assert all(x.get("voided") for x in b["payments"])
    assert await saldo_akun("2-1120", KSC) == hutang_awal + 1400000
    assert (await _rekon_biaya(klien, siap["h"]))["unexplained"] == 0
    # Kontrabon bisa dibayar lagi (kunci saga lepas; pembayaran batal tidak dihitung).
    assert "saga_lock" not in await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    r = await klien.post(f"/api/contra-bons/{cb['id']}/pay", headers={**siap["h"], "Idempotency-Key": f"x1b-{cb['id']}"},
                         json={"amount": 1400000, "paid_at": tanggal_buku(), "bank_account_id": REK,
                               "method": "transfer"})
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    assert await saldo_akun("2-1120", KSC) == hutang_awal
    assert (await _rekon_biaya(klien, siap["h"]))["unexplained"] == 0


async def test_G4fix_X1_periksa_tanpa_tulisan(klien, db, siap, akun, sesi, peran_tanpa_acuan):
    cb, ids, bayar = await _kontrabon_lunas(klien, db, siap)
    url = f"/api/contra-bons/{cb['id']}/payments/{bayar['id']}/void"

    async def utuh():
        kas = await db.cash_transactions.find_one({"id": bayar["cash_txn_id"]}, {"_id": 0})
        c = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
        assert kas["status"] != "void" and c["status"] == "paid" and "saga_lock" not in c
        assert not await db.journal_entries.find_one({"source_type": "cash_transaction_void", "source_id": kas["id"]})
        for i in ids:
            assert (await db.vendor_bills.find_one({"id": i}, {"_id": 0}))["amount_paid"] == 700000

    r = await klien.post(url, headers=siap["h"], json={"note": "x"})
    assert r.status_code == 400 and "Alasan" in r.json()["detail"], r.text
    await utuh()
    r = await klien.post(f"/api/contra-bons/{cb['id']}/payments/tidak_ada/void", headers=siap["h"],
                         json={"note": "salah rekening bayar"})
    assert r.status_code == 409, r.text
    # Izin per jenis: kontrabon Hutang Biaya → pemegang `contra_bon.pay` tanpa `expense_bill.pay` ditolak (sama dengan bayar).
    rid = await peran_tanpa_acuan({"contra_bon": ["view", "pay"]}, label="X1 bayar kontrabon saja")
    h = {**(await sesi(await akun(rid, entitas=(KSC,)))), "X-Entity-Id": KSC}
    r = await klien.post(url, headers=h, json={"note": "salah rekening bayar"})
    assert r.status_code == 403, r.text
    await utuh()
    # Kas sudah dicocokkan dengan mutasi bank → lepaskan dulu.
    await db.cash_transactions.update_one({"id": bayar["cash_txn_id"]}, {"$set": {"reconciled_amount": 1400000}})
    r = await klien.post(url, headers=siap["h"], json={"note": "salah rekening bayar"})
    assert r.status_code == 409 and "mutasi bank" in r.json()["detail"], r.text
    await db.cash_transactions.update_one({"id": bayar["cash_txn_id"]}, {"$set": {"reconciled_amount": 0}})
    await utuh()
    # Periode tanggal pembalik (hari ini) ditutup → 409, tanpa klaim.
    bulan = tanggal_buku()[:7]   # bulan WIB, sama dengan tanggal pembaliknya
    await tutup_periode(KSC, bulan)
    r = await klien.post(url, headers=siap["h"], json={"note": "salah rekening bayar"})
    assert r.status_code == 409, r.text
    await db.period_closings.delete_many({"entity_id": KSC, "period_key": bulan})
    await utuh()
    # Sesudah semua penolakan, batal sungguhan berhasil; ulangi → 409 (sudah dibatalkan).
    r = await klien.post(url, headers=siap["h"], json={"note": "salah rekening bayar"})
    assert r.status_code == 200, r.text
    r = await klien.post(url, headers=siap["h"], json={"note": "salah rekening bayar"})
    assert r.status_code == 409, r.text


async def test_G4fix_X1_rapikan_data_cacat_lama(klien, db, siap):
    """Data yang terkena cacat lama: kas kontrabon sudah di-void lewat batal tagihan 1 (pembalik terbit, tagihan 1
    terbuka), tagihan 2 & kontrabon masih "lunas". Batal di tingkat kontrabon tidak membalik kas lagi (satu pembalik),
    membuka tagihan 2 dan kontrabon → buku pembantu kembali = buku besar."""
    from services import gl_service as gl
    hutang_awal = await saldo_akun("2-1120", KSC)
    cb, ids, bayar = await _kontrabon_lunas(klien, db, siap)
    kas_id = bayar["cash_txn_id"]
    # Tiru jalur lama `POST /vendor-bills/{id}/payments/{pid}/void` (sebelum X-1): kas utuh dibalik, tagihan 1 saja dibuka.
    await gl.post_cash_void(kas_id, label="cacat lama", created_by="uji")
    await db.cash_transactions.update_one({"id": kas_id}, {"$set": {"status": "void"}})
    b1 = await db.vendor_bills.find_one({"id": ids[0]}, {"_id": 0})
    await db.vendor_bills.update_one({"id": ids[0], "payments.id": b1["payments"][0]["id"]},
                                     {"$set": {"payments.$.voided": True, "status": "posted"},
                                      "$inc": {"amount_paid": -700000}})
    assert await saldo_akun("2-1120", KSC) == hutang_awal + 1400000          # buku besar: dua tagihan terbuka
    r = await klien.post(f"/api/contra-bons/{cb['id']}/payments/{bayar['id']}/void", headers=siap["h"],
                         json={"note": "rapikan cacat batal per tagihan"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved" and r.json()["totals"]["outstanding"] == 1400000
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction_void", "source_id": kas_id}) == 1
    for i in ids:
        assert (await db.vendor_bills.find_one({"id": i}, {"_id": 0}))["amount_paid"] == 0
    assert await saldo_akun("2-1120", KSC) == hutang_awal + 1400000
    assert (await _rekon_biaya(klien, siap["h"]))["unexplained"] == 0
