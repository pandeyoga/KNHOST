"""G5 perbaikan akhir — butir 6 (minor uang muka yang murah): `retry_balik` merapikan penanda gagal bila jurnal potongan
sudah terbalik lewat jalur lain (ledger G5-B), dan M7-1 — pengembalian / jaminan hangus tidak boleh bertanggal sebelum
uang mukanya dibayar.

  * U1 — UMP 1.000.000 dibayar; tagihan 600.000 dibayar kas 0 → potong 600.000; potongan dibatalkan (pembalik terbit).
         Penanda `balik_gl_status=failed` tertinggal (mis. pembalik terbit lewat jalur lain sesudah percobaan gagal) →
         ulang dari Posting Gagal: tidak ada yang perlu dibalik → `posted` + id pembaliknya; baris keluar dari Posting
         Gagal. Pemakaian batal tanpa jurnal sama sekali → `not_required`.
  * U2 — UMP dibayar hari ini: Catat pengembalian bertanggal kemarin → 400 berkalimat, tanpa kas; jaminan hangus
         bertanggal kemarin → 400, tanpa pemakaian. Bertanggal hari ini tetap bisa.

    python -m pytest backend/tests_mem/test_G5F_6_uang_muka_murah.py -n 0 -q -p no:cacheprovider
"""
import datetime as dt

import pytest

from core_utils import now_iso
from services import config_resolver as resolver
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
HARI_INI = tanggal_buku()
KEMARIN = (dt.date.fromisoformat(HARI_INI) - dt.timedelta(days=1)).isoformat()
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import amendment_service
    await amendment_service.ensure_reasons()
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5F6")
    await db.bank_accounts.insert_one({"id": "rek_g5f6", "name": "Bank G5F6", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    await db.suppliers.insert_one({"id": "sup_g5f6", "code": "SUP-G5F6", "name": "Pabrik G5F6", "entity_id": KSC,
                                   "status": "active", "advance_balance": 0.0})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa G5F6"})).json()["id"]

    async def ump(pihak, amount, jenis="uang_muka"):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": pihak, "amount": amount, "jenis": jenis, "alasan": "uji minor uang muka"})
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": "rek_g5f6", "txn_date": HARI_INI})
        assert r.status_code == 200, r.text
        return uid
    return {"vid": vid, "ump": ump}


async def test_G5F_6_U1_retry_balik_merapikan_penanda_bila_sudah_terbalik(klien, kepala_admin, db, siap):
    from services import posting_registry as preg
    from services import uang_muka_pemakaian_service as ump
    await siap["ump"]("sup_g5f6", JT)
    await db.vendor_bills.insert_one({"id": "vb_g5f6", "bill_number": "VB-G5F6", "entity_id": KSC, "status": "posted",
                                      "supplier_id": "sup_g5f6", "supplier_name": "Pabrik G5F6", "grand_total": 600_000.0,
                                      "amount_paid": 0.0, "payments": [], "po_id": "", "bill_date": HARI_INI,
                                      "bill_type": "", "created_at": now_iso(), "timeline": []})
    r = await klien.post("/api/vendor-bills/vb_g5f6/pay", headers={**kepala_admin, "Idempotency-Key": "g5f6-1"},
                         json={"amount": 0, "paid_at": HARI_INI, "bank_account_id": "rek_g5f6"})
    assert r.status_code == 200, r.text
    bill = await db.vendor_bills.find_one({"id": "vb_g5f6"}, {"_id": 0})
    pay = next(p for p in bill["payments"] if p.get("method") == "uang_muka:deduction")
    r = await klien.post(f"/api/vendor-bills/vb_g5f6/payments/{pay['id']}/void", headers=kepala_admin,
                         json={"notes": "salah pilih uang muka"})
    assert r.status_code == 200, r.text
    pid = pay["pemakaian_id"]
    rev = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian_reversal", "source_id": pid}, {"_id": 0})
    assert rev, "pembalik harus sudah terbit"
    await db.uang_muka_pemakaian.update_one({"id": pid}, {"$set": {"balik_gl_status": "failed", "balik_gl_error": "x"}})
    spec = preg.KINDS["uang_muka_pemakaian_balik"]
    assert await db.uang_muka_pemakaian.count_documents({**spec["failed_query"], "id": pid}) == 1
    await ump.retry_balik(await ump.ambil(pid), {"name": "Finance"})
    p = await ump.ambil(pid)
    assert (p["balik_gl_status"], p["balik_gl_error"], p["balik_journal_entry_id"]) == ("posted", "", rev["id"]), p
    assert await db.uang_muka_pemakaian.count_documents({**spec["failed_query"], "id": pid}) == 0
    assert await db.journal_entries.count_documents({"source_type": "uang_muka_pemakaian_reversal", "source_id": pid}) == 1
    # pemakaian batal tanpa jurnal sama sekali → not_required
    await db.uang_muka_pemakaian.insert_one({"id": "ump_g5f6_tanpa", "entity_id": KSC, "pihak_id": "sup_g5f6",
                                             "ledger": "usaha", "pintu": "bayar_tagihan", "status": "batal",
                                             "nominal": 1.0, "balik_gl_status": "failed", "dokumen_nomor": "X"})
    await ump.retry_balik(await ump.ambil("ump_g5f6_tanpa"), None)
    assert (await ump.ambil("ump_g5f6_tanpa"))["balik_gl_status"] == "not_required"


async def test_G5F_6_U2_kembali_dan_hangus_tidak_sebelum_ump_dibayar(klien, kepala_admin, db, siap):
    uid = await siap["ump"](siap["vid"], JT, "jaminan")
    r = await klien.post(f"/api/supplier-prepayments/{uid}/return", headers={**kepala_admin, "Idempotency-Key": "g5f6-k"},
                         json={"amount": 100_000, "account_id": "rek_g5f6", "txn_date": KEMARIN})
    assert r.status_code == 400 and "sebelum uang muka" in r.json()["detail"], r.text
    assert await db.cash_transactions.count_documents({"ref_type": "supplier_prepayment_return",
                                                       "counterparty_name": "Sewa G5F6"}) == 0
    r = await klien.post(f"/api/supplier-prepayments/{uid}/forfeit", headers=kepala_admin,
                         json={"amount": 100_000, "akun_beban": "6-4100", "alasan": "pemilik gedung menahan",
                               "tanggal": KEMARIN})
    assert r.status_code == 400 and "sebelum uang muka" in r.json()["detail"], r.text
    assert await db.uang_muka_pemakaian.count_documents({"dokumen_id": uid}) == 0
    r = await klien.post(f"/api/supplier-prepayments/{uid}/return", headers={**kepala_admin, "Idempotency-Key": "g5f6-k2"},
                         json={"amount": 100_000, "account_id": "rek_g5f6", "txn_date": HARI_INI})
    assert r.status_code == 200, r.text
