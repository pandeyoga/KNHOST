"""G5-B T7 (VB-4 §5.3 baris "Jaminan kembali" & "Jaminan hangus/dipakai"; E7 pengembalian) — kembali (kas masuk) dan
hangus (jaminan → beban pilihan) dari dokumen Uang Muka Pemasok.

Alur lewat API. Fixture disisipkan langsung (dicatat sebagai fixture): pemasok produk `sup_g5b7`, rekening `rek_g5b7`.
Hitungan tangan (PT KSC; tagihan biaya aktif):
* Jaminan sewa Rp 3.000.000 dibayar (Dr 1-1420 / Cr kas). Kembali Rp 1.000.000 → kas masuk Dr kas 1.000.000 / Cr 1-1420
  1.000.000; sisa 2.000.000. Hangus Rp 2.000.000 ke 6-4100 → Dr 6-4100 2.000.000 / Cr 1-1420 2.000.000; sisa 0 (Habis).
  Buku pembantu kolam biaya: dari_ump 3.000.000 − kembali_hangus 3.000.000 = 0 = saldo 1-1420 dari jurnal ini.
* Uang muka produk Rp 500.000 dibayar, dikembalikan Rp 200.000 → Dr kas / Cr 1-1400 200.000; sisa 300.000.
"""
import pytest

from core_utils import now_iso
from pembantu import jumlah
from services import config_resolver as resolver

KSC = "ent_ksc"
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5-B T7")
    await db.suppliers.insert_one({"id": "sup_g5b7", "code": "SUP-G5B7", "name": "Pabrik Benang G5B7",
                                   "entity_id": KSC, "status": "active", "advance_balance": 0})
    await db.bank_accounts.insert_one({"id": "rek_g5b7", "name": "Bank G5B7", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Gudang G5B7"})).json()["id"]

    async def ump(pihak, amount, jenis="uang_muka", h=None):
        h = h or kepala_admin
        r = await klien.post("/api/supplier-prepayments", headers=h, json={
            "pihak_id": pihak, "amount": amount, "jenis": jenis, "alasan": "jaminan sewa gudang"})
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=h)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": "rek_g5b7", "txn_date": now_iso()[:10]})
        assert r.status_code == 200, r.text
        return uid
    return {"vid": vid, "ump": ump}


async def _saldo(db, kode):
    debit = credit = 0.0
    async for je in db.journal_entries.find({"entity_id": KSC, "status": {"$ne": "void"}}, {"_id": 0, "lines": 1}):
        for ln in je["lines"]:
            if ln["account_code"] == kode:
                debit += ln["debit"]
                credit += ln["credit"]
    return debit - credit


async def test_G5B_T7_U1_jaminan_kembali_lalu_hangus(klien, kepala_admin, db, siap):
    from services import supplier_advance_service as sas
    saldo0 = await _saldo(db, "1-1420")
    uid = await siap["ump"](siap["vid"], 3 * JT, "jaminan")
    assert await _saldo(db, "1-1420") - saldo0 == 3 * JT
    h = {**kepala_admin, "Idempotency-Key": "g5b7-kembali-1"}
    r = await klien.post(f"/api/supplier-prepayments/{uid}/return", headers=h,
                         json={"amount": JT, "account_id": "rek_g5b7", "txn_date": now_iso()[:10]})
    assert r.status_code == 200, r.text
    assert r.json()["sisa"] == 2 * JT and "hanguskan" in r.json()["aksi"]
    kas = await db.cash_transactions.find_one({"ref_type": "supplier_prepayment_return"}, {"_id": 0})
    assert kas["direction"] == "in" and kas["amount"] == JT
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    assert ("1-1420", 0, JT) in {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]}
    # kirim ulang kunci sama → satu kas
    r = await klien.post(f"/api/supplier-prepayments/{uid}/return", headers=h,
                         json={"amount": JT, "account_id": "rek_g5b7", "txn_date": now_iso()[:10]})
    assert r.status_code == 200 and await jumlah("cash_transactions", {"ref_type": "supplier_prepayment_return"}) == 1
    # melebihi sisa
    r = await klien.post(f"/api/supplier-prepayments/{uid}/forfeit", headers=kepala_admin,
                         json={"amount": 2_500_000, "akun_beban": "6-4100", "alasan": "pemilik gedung menahan"})
    assert r.status_code == 400 and "melebihi sisa" in r.text, r.text
    # akun bukan beban
    r = await klien.post(f"/api/supplier-prepayments/{uid}/forfeit", headers=kepala_admin,
                         json={"amount": 2 * JT, "akun_beban": "1-1100", "alasan": "pemilik gedung menahan"})
    assert r.status_code == 400 and "bukan akun beban" in r.text, r.text
    r = await klien.post(f"/api/supplier-prepayments/{uid}/forfeit", headers=kepala_admin,
                         json={"amount": 2 * JT, "akun_beban": "6-4100", "alasan": "pemilik gedung menahan"})
    assert r.status_code == 200, r.text
    assert r.json()["sisa"] == 0 and r.json()["status_label"] == "Habis"
    p = r.json()["pemakaian"]
    je = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian", "source_id": p["id"]}, {"_id": 0})
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]} == {
        ("6-4100", 2 * JT, 0), ("1-1420", 0, 2 * JT)}
    assert await _saldo(db, "1-1420") == saldo0
    baris = next(x for x in (await sas.subledger(KSC, "biaya"))["baris"] if x["supplier_id"] == siap["vid"])
    assert (baris["dari_ump"], baris["kembali_hangus"], baris["sisa"]) == (3 * JT, 3 * JT, 0)


async def test_G5B_T7_U2_uang_muka_produk_kembali_dan_hangus_ditolak(klien, kepala_admin, db, siap):
    uid = await siap["ump"]("sup_g5b7", 500_000)
    r = await klien.post(f"/api/supplier-prepayments/{uid}/forfeit", headers=kepala_admin,
                         json={"amount": 100_000, "akun_beban": "6-4100", "alasan": "tidak berlaku uang muka"})
    assert r.status_code == 409 and "jaminan" in r.text, r.text
    r = await klien.post(f"/api/supplier-prepayments/{uid}/return", headers=kepala_admin,
                         json={"amount": 200_000, "account_id": "rek_g5b7", "txn_date": now_iso()[:10]})
    assert r.status_code == 200 and r.json()["sisa"] == 300_000, r.text
    kas = await db.cash_transactions.find_one({"ref_type": "supplier_prepayment_return", "amount": 200_000}, {"_id": 0})
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    assert ("1-1400", 0, 200_000) in {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]}
    assert (await db.suppliers.find_one({"id": "sup_g5b7"}))["advance_balance"] == 300_000


async def test_G5B_T7_U3_periode_tertutup_tanpa_tulisan(klien, kepala_admin, db, siap, paksa_jurnal_gagal):
    uid = await siap["ump"](siap["vid"], 400_000, "jaminan")
    n_kas = await jumlah("cash_transactions", {})
    # Tinjauan akhir G6 I-1 — bulan yang ditutup = bulan tanggal buku WIB (hangus bertanggal `tanggal_buku()`), bukan
    # bulan UTC: pukul 00.00–07.00 WIB tanggal 1 keduanya berbeda bulan.
    from services.book_date import tanggal_buku
    hari = tanggal_buku()
    async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=hari[:7]):
        r = await klien.post(f"/api/supplier-prepayments/{uid}/return", headers=kepala_admin,
                             json={"amount": 100_000, "account_id": "rek_g5b7", "txn_date": hari})
        assert r.status_code == 409, r.text
        r = await klien.post(f"/api/supplier-prepayments/{uid}/forfeit", headers=kepala_admin,
                             json={"amount": 100_000, "akun_beban": "6-4100", "alasan": "uji periode tertutup"})
        assert r.status_code == 409, r.text
    assert await jumlah("cash_transactions", {}) == n_kas
    assert await jumlah("uang_muka_pemakaian", {"dokumen_id": uid}) == 0


async def test_G5B_T7_U4_hangus_dua_orang_di_atas_batas(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db, siap):
    izin = {"expense_bill": ["view", "create", "approve", "pay"]}
    h1 = await sesi(await akun(await peran_tanpa_acuan(izin, label="Keuangan Biaya G5B7")))
    uid = await siap["ump"](siap["vid"], 2 * JT, "jaminan", h=h1)
    # batas tagihan biaya bawaan Rp 1.000.000: hangus 1.500.000 oleh pembuat jaminan → ditolak (ada pemegang lain: Admin)
    r = await klien.post(f"/api/supplier-prepayments/{uid}/forfeit", headers=h1,
                         json={"amount": 1_500_000, "akun_beban": "6-4100", "alasan": "dipakai biaya perbaikan"})
    assert r.status_code == 403, r.text
    r = await klien.post(f"/api/supplier-prepayments/{uid}/forfeit", headers=h1,
                         json={"amount": 500_000, "akun_beban": "6-4100", "alasan": "dipakai biaya perbaikan"})
    assert r.status_code == 200 and r.json()["sisa"] == 1_500_000, r.text
    h_produk = await sesi(await akun(await peran_tanpa_acuan({"supplier_prepayment": ["view", "pay"]}, label="UMP saja")))
    r = await klien.post(f"/api/supplier-prepayments/{uid}/forfeit", headers=h_produk,
                         json={"amount": 100_000, "akun_beban": "6-4100", "alasan": "tidak berizin hangus"})
    assert r.status_code == 403, r.text
