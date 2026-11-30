"""G5-B putaran perbaikan 2 — butir 4 (NB-R2b): hasil pembalik jurnal potongan uang muka DIPERIKSA.

* U1: jurnal potongan membawa sisa klaim pembalik (`reversed_by_entry_id: "pending"`, proses lain mati di antara klaim
  dan sisip) → `_reverse_once_ex` tidak membalik. Dulu batal tetap selesai diam-diam (`balik_gl_status=not_required`).
  Kini 409 "pembaliknya belum terbit", tidak ada yang berubah; sesudah klaimnya dirapikan, batal bisa diulang.
* U2: pembalik yang dijalankan SESUDAH pemakaian batal (jurnal terbit belakangan, R2.3) gagal → `balik_gl_status=failed`
  tampil di Posting Gagal jenis `uang_muka_pemakaian_balik` dan bisa diulang (satu pembalik).

Fixture disisipkan langsung: pemasok `sup_r24*`, rekening `rek_r24`, tagihan terposting `vb_r24*`; U1 menulis penanda
`reversed_by_entry_id: "pending"` langsung ke jurnal potongan (sisa proses mati buatan). UMP lewat API.
Hitungan tangan: UMP 1.000.000; tagihan 300.000 dibayar kas 0 → potongan 300.000; batal → pembalik 300.000, tersedia
1.000.000.
"""
import pytest

from core_utils import now_iso
from pembantu import jumlah

KSC = "ent_ksc"
REK = "rek_r24"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank R24", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})

    async def potongan(sup, bid, paksa=None):
        await db.suppliers.insert_one({"id": sup, "code": sup.upper(), "name": f"Pemasok {sup}", "entity_id": KSC,
                                       "status": "active"})
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": sup, "amount": 1_000_000, "alasan": "uji pembalik diperiksa"})
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": REK, "txn_date": now_iso()[:10]})
        assert r.status_code == 200, r.text
        await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted",
                                          "supplier_id": sup, "supplier_name": f"Pemasok {sup}", "grand_total": 300_000,
                                          "amount_paid": 0, "payments": [], "po_id": "", "bill_date": now_iso()[:10],
                                          "bill_type": "", "created_at": now_iso()})
        if paksa:
            async with paksa("sisip", entity_id=KSC, source_type="uang_muka_pemakaian"):
                r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**kepala_admin, "Idempotency-Key": bid},
                                     json={"amount": 0, "paid_at": now_iso()[:10], "bank_account_id": REK})
        else:
            r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**kepala_admin, "Idempotency-Key": bid},
                                 json={"amount": 0, "paid_at": now_iso()[:10], "bank_account_id": REK})
        assert r.status_code == 200, r.text
        bill = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
        return next(x for x in bill["payments"] if x.get("method") == "uang_muka:deduction")
    return {"potongan": potongan}


async def test_G5B_R2_4_U1_pembalik_tidak_terbit_batal_ditolak_tanpa_perubahan(klien, kepala_admin, db, siap):
    from services import supplier_advance_service as sas
    pay = await siap["potongan"]("sup_r24a", "vb_r24_a")
    pid = pay["pemakaian_id"]
    await db.journal_entries.update_one({"source_type": "uang_muka_pemakaian", "source_id": pid},
                                        {"$set": {"reversed_by_entry_id": "pending"}})
    r = await klien.post(f"/api/vendor-bills/vb_r24_a/payments/{pay['id']}/void", headers=kepala_admin,
                         json={"notes": "uji pembalik belum terbit"})
    assert r.status_code == 409 and "belum terbit" in r.text, r.text
    bill = await db.vendor_bills.find_one({"id": "vb_r24_a"}, {"_id": 0})
    p = await db.uang_muka_pemakaian.find_one({"id": pid}, {"_id": 0})
    assert (bill["status"], bill["amount_paid"], p["status"]) == ("paid", 300_000, "diterapkan")
    assert "saga_lock" not in bill and p.get("balik_gl_status") != "not_required"
    assert await jumlah("journal_entries", {"source_type": "uang_muka_pemakaian_reversal", "source_id": pid}) == 0
    assert (await sas.uang_muka_tersedia(KSC, "sup_r24a", "usaha"))["tersedia"] == 700_000
    # klaim yang tertinggal dirapikan → batal bisa diulang
    await db.journal_entries.update_one({"source_type": "uang_muka_pemakaian", "source_id": pid},
                                        {"$unset": {"reversed_by_entry_id": ""}})
    r = await klien.post(f"/api/vendor-bills/vb_r24_a/payments/{pay['id']}/void", headers=kepala_admin,
                         json={"notes": "uji pembalik belum terbit"})
    assert r.status_code == 200, r.text
    assert (await db.uang_muka_pemakaian.find_one({"id": pid}))["balik_gl_status"] == "posted"


async def test_G5B_R2_4_U2_pembalik_sesudah_batal_gagal_tampil_di_posting_gagal(klien, kepala_admin, db, siap,
                                                                                 paksa_jurnal_gagal, monkeypatch):
    from services import gl_service as gl
    from services import uang_muka_pemakaian_service as ump
    pay = await siap["potongan"]("sup_r24b", "vb_r24_b", paksa=paksa_jurnal_gagal)
    pid = pay["pemakaian_id"]
    asli = gl.post_uang_muka_pemakaian
    sela = {}

    async def _batal_dulu(p, *a, **kw):
        if not kw.get("dry_run") and "void" not in sela:
            r = await klien.post(f"/api/vendor-bills/vb_r24_b/payments/{pay['id']}/void", headers=kepala_admin,
                                 json={"notes": "uji pembalik gagal sesudah batal"})
            sela["void"] = r.status_code
        return await asli(p, *a, **kw)
    monkeypatch.setattr(gl, "post_uang_muka_pemakaian", _batal_dulu)
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="uang_muka_pemakaian_reversal"):
        await ump.jurnal(pid)
    monkeypatch.undo()
    assert sela["void"] == 200
    p = await db.uang_muka_pemakaian.find_one({"id": pid}, {"_id": 0})
    assert (p["status"], p["balik_gl_status"]) == ("batal", "failed"), p
    r = await klien.get("/api/finance/posting-failures", headers=kepala_admin,
                        params={"kind": "uang_muka_pemakaian_balik"})
    assert r.status_code == 200 and any(pid in (x.get("id"), x.get("doc_id")) for x in r.json().get("items", [])), r.text
    r = await klien.post(f"/api/finance/posting-failures/uang_muka_pemakaian_balik/{pid}/retry", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert (await db.uang_muka_pemakaian.find_one({"id": pid}))["balik_gl_status"] == "posted"
    assert await jumlah("journal_entries", {"source_type": "uang_muka_pemakaian_reversal", "source_id": pid}) == 1
