"""G5-B putaran perbaikan 2 — butir 3 (NB-R2a): batal potongan uang muka memutuskan "tanpa jurnal" SESUDAH klaim, dan
balapan dengan ulang Posting Gagal tidak meninggalkan jurnal potongan tanpa pembalik.

* U1 (probe-b3 P2): jurnal potongan gagal saat bayar; ulang Posting Gagal berjalan di sela PERIKSA dan klaim → batal
  melihat jurnal yang baru terbit sesudah klaim dan membaliknya; `gl_status` tidak ditimpa `not_required`.
* U2: ulang Posting Gagal yang SUDAH membaca pemakaian `diterapkan` menyisip jurnalnya sesudah batal selesai → pintu
  jurnal melihat pemakaian sudah batal dan langsung membalik jurnalnya (sisi mana pun yang menulis belakangan membalik).

Fixture disisipkan langsung: pemasok `sup_r23*`, rekening `rek_r23`, tagihan terposting `vb_r23*`. UMP lewat API.
Hitungan tangan: UMP 1.000.000; tagihan 250.000 dibayar kas 0 → potongan 250.000 (jurnalnya dipaksa gagal); batal →
pemakaian batal, jurnal potongan 1 + pembalik 1 (Dr 1-1400 / Cr 2-1100 250.000), tersedia 1.000.000.
"""
import pytest

from core_utils import now_iso

KSC = "ent_ksc"
REK = "rek_r23"
ADMIN = {"id": "u_r23", "name": "Admin R23", "role": "admin"}


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank R23", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})

    async def potongan_gagal(sup, bid, paksa_jurnal_gagal):
        await db.suppliers.insert_one({"id": sup, "code": sup.upper(), "name": f"Pemasok {sup}", "entity_id": KSC,
                                       "status": "active"})
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": sup, "amount": 1_000_000, "alasan": "uji balapan batal potongan"})
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": REK, "txn_date": now_iso()[:10]})
        assert r.status_code == 200, r.text
        await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted",
                                          "supplier_id": sup, "supplier_name": f"Pemasok {sup}", "grand_total": 250_000,
                                          "amount_paid": 0, "payments": [], "po_id": "", "bill_date": now_iso()[:10],
                                          "bill_type": "", "created_at": now_iso()})
        async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="uang_muka_pemakaian"):
            r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**kepala_admin, "Idempotency-Key": bid},
                                 json={"amount": 0, "paid_at": now_iso()[:10], "bank_account_id": REK})
        assert r.status_code == 200, r.text
        bill = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
        pay = next(x for x in bill["payments"] if x.get("method") == "uang_muka:deduction")
        assert (await db.uang_muka_pemakaian.find_one({"id": pay["pemakaian_id"]}))["gl_status"] == "failed"
        return pay
    return {"potongan_gagal": potongan_gagal}


async def _akhir(db, pid, sup):
    from services import supplier_advance_service as sas
    p = await db.uang_muka_pemakaian.find_one({"id": pid}, {"_id": 0})
    hidup = await db.journal_entries.count_documents({"source_type": "uang_muka_pemakaian", "source_id": pid,
                                                      "status": {"$ne": "void"}})
    balik = await db.journal_entries.count_documents({"source_type": "uang_muka_pemakaian_reversal", "source_id": pid,
                                                      "status": {"$ne": "void"}})
    return p, hidup, balik, (await sas.uang_muka_tersedia(KSC, sup, "usaha"))["tersedia"]


async def test_G5B_R2_3_U1_jurnal_terbit_di_sela_periksa_dan_klaim_dibalik(klien, kepala_admin, db, siap,
                                                                           paksa_jurnal_gagal, monkeypatch):
    from services import posting_registry as pr
    from services import uang_muka_pemakaian_service as ump
    pay = await siap["potongan_gagal"]("sup_r23a", "vb_r23_a", paksa_jurnal_gagal)
    asli = ump._periksa_balik

    async def _sela(p):
        je = await asli(p)                                   # PERIKSA: jurnal asal belum ada
        doc = await db.uang_muka_pemakaian.find_one({"id": p["id"]}, {"_id": 0})
        await pr.KINDS["uang_muka_pemakaian"]["retry"](doc, ADMIN)   # Posting Gagal diulang di sela
        monkeypatch.setattr(ump, "_periksa_balik", asli)
        return je
    monkeypatch.setattr(ump, "_periksa_balik", _sela)
    r = await klien.post(f"/api/vendor-bills/vb_r23_a/payments/{pay['id']}/void", headers=kepala_admin,
                         json={"notes": "uji balapan batal potongan"})
    monkeypatch.undo()
    assert r.status_code == 200, r.text
    p, hidup, balik, tersedia = await _akhir(db, pay["pemakaian_id"], "sup_r23a")
    assert (p["status"], hidup, balik) == ("batal", 1, 1), (p["status"], p.get("gl_status"), hidup, balik)
    assert p["gl_status"] == "posted" and p.get("balik_gl_status") == "posted"
    assert tersedia == 1_000_000


async def test_G5B_R2_3_U2_ulang_jurnal_yang_terlambat_membalik_sendiri(klien, kepala_admin, db, siap,
                                                                        paksa_jurnal_gagal, monkeypatch):
    from services import gl_service as gl
    from services import uang_muka_pemakaian_service as ump
    pay = await siap["potongan_gagal"]("sup_r23b", "vb_r23_b", paksa_jurnal_gagal)
    asli = gl.post_uang_muka_pemakaian
    sela = {}

    async def _batal_dulu(p, *a, **kw):
        if not kw.get("dry_run") and "void" not in sela:   # ulang sudah membaca `diterapkan`; batal selesai di sela
            r = await klien.post(f"/api/vendor-bills/vb_r23_b/payments/{pay['id']}/void", headers=kepala_admin,
                                 json={"notes": "uji balapan ulang jurnal"})
            sela["void"] = (r.status_code, r.text[:200])
        return await asli(p, *a, **kw)
    monkeypatch.setattr(gl, "post_uang_muka_pemakaian", _batal_dulu)
    await ump.jurnal(pay["pemakaian_id"])
    monkeypatch.undo()
    assert sela["void"][0] == 200, sela
    p, hidup, balik, tersedia = await _akhir(db, pay["pemakaian_id"], "sup_r23b")
    assert (p["status"], hidup, balik) == ("batal", 1, 1), (p["status"], p.get("gl_status"), hidup, balik)
    assert tersedia == 1_000_000
