"""G5-B T5 (E7; keputusan E7 "dipotong otomatis saat bayar tagihan berikutnya", M10) — potong uang muka pemasok saat
membayar tagihan.

Alur lewat API (UMP dibuat → diajukan → disetujui → dibayar; tagihan dibayar lewat `/api/vendor-bills/{id}/pay`). Fixture
disisipkan langsung (dicatat sebagai fixture): pemasok produk `sup_g5b5`, rekening `rek_g5b5`, tagihan terposting
`vb_g5b5_*` (tanpa jurnal tagihan; hanya pelunasan yang diuji).
Hitungan tangan (PT KSC belum pindah saldo → akun uang muka pemasok 1-1400):
* UMP-1 Rp 2.000.000 dibayar → Dr 1-1400 2.000.000 / Cr kas.
* Tagihan A Rp 1.500.000 dibayar kas 0 tanpa isian potongan → potongan otomatis min(2.000.000, 1.500.000 − 0)
  = 1.500.000 → Dr 2-1100 1.500.000 / Cr 1-1400 1.500.000; tagihan lunas tanpa kas; sisa uang muka 500.000.
* Tagihan B Rp 1.000.000 dibayar kas 500.000 tanpa isian → potongan min(500.000, 1.000.000 − 500.000) = 500.000;
  kas 500.000; lunas; sisa uang muka 0. Buku pembantu: dari_ump 2.000.000 − dipotong_tagihan 2.000.000 = 0.
* UMP-2 Rp 1.000.000; tagihan C Rp 800.000 dibayar kas 300.000: usulan 500.000; potongan 100.000 tanpa alasan → 400;
  dengan alasan → kas 300.000 + potongan 100.000; sisa tagihan 400.000; sisa uang muka 900.000.
"""
import pytest

from core_utils import now_iso
from pembantu import jumlah
from services import config_resolver as resolver

KSC = "ent_ksc"
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await db.suppliers.insert_one({"id": "sup_g5b5", "code": "SUP-G5B5", "name": "Pabrik Benang G5B5",
                                   "entity_id": KSC, "status": "active"})
    await db.suppliers.insert_one({"id": "sup_g5b5_lain", "code": "SUP-G5B5L", "name": "Pabrik Lain G5B5",
                                   "entity_id": KSC, "status": "active"})
    for rid, ent in (("rek_g5b5", KSC), ("rek_g5b5_kanda", "ent_kanda")):
        await db.bank_accounts.insert_one({"id": rid, "name": f"Bank {rid}", "entity_id": ent, "account_type": "bank",
                                           "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})

    async def ump(amount, pihak="sup_g5b5"):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": pihak, "amount": amount, "alasan": "DP benang pesanan musim"})
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": "rek_g5b5", "txn_date": now_iso()[:10]})
        assert r.status_code == 200, r.text
        return uid

    async def tagihan(bid, total, ent=KSC, sup="sup_g5b5"):
        await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": ent, "status": "posted",
                                          "supplier_id": sup, "supplier_name": "Pabrik Benang G5B5",
                                          "grand_total": total, "amount_paid": 0, "payments": [], "po_id": "",
                                          "bill_date": now_iso()[:10], "bill_type": "", "created_at": now_iso()})
        return bid
    return {"ump": ump, "tagihan": tagihan, "ump1": await ump(2 * JT)}


def _bayar(amount, rek="rek_g5b5", **kw):
    return {"amount": amount, "paid_at": now_iso()[:10], "bank_account_id": rek, **kw}


async def _tersedia(sup="sup_g5b5", ent=KSC):
    from services import supplier_advance_service as sas
    return (await sas.uang_muka_tersedia(ent, sup, "usaha"))["tersedia"]


async def test_G5B_T5_U1_pratinjau_dan_potong_saja_tanpa_kas(klien, kepala_admin, db, siap):
    a = await siap["tagihan"]("vb_g5b5_a", 1_500_000)
    r = await klien.get("/api/supplier-prepayments/tersedia", headers=kepala_admin, params={"bill_id": a})
    assert r.status_code == 200, r.text
    assert (r.json()["tersedia"], r.json()["usulan"], r.json()["aktif"]) == (2 * JT, 1_500_000, True)
    assert r.json()["sumber"][0]["id"] == siap["ump1"]
    r = await klien.post(f"/api/vendor-bills/{a}/pay", headers={**kepala_admin, "Idempotency-Key": "g5b5-a"},
                         json=_bayar(0))
    assert r.status_code == 200, r.text
    bill = await db.vendor_bills.find_one({"id": a}, {"_id": 0})
    assert bill["status"] == "paid" and bill["amount_paid"] == 1_500_000
    assert [p["method"] for p in bill["payments"]] == ["uang_muka:deduction"]
    assert await jumlah("cash_transactions", {"ref_id": a}) == 0
    p = await db.uang_muka_pemakaian.find_one({"dokumen_id": a}, {"_id": 0})
    assert (p["status"], p["gl_status"], p["nominal"]) == ("diterapkan", "posted", 1_500_000)
    assert p["sumber"] == [{"jenis": "ump", "id": siap["ump1"], "nomor": p["sumber"][0]["nomor"], "nominal": 1_500_000}]
    je = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian", "source_id": p["id"]}, {"_id": 0})
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]} == {
        ("2-1100", 1_500_000, 0), ("1-1400", 0, 1_500_000)}
    assert await _tersedia() == 500_000
    # kirim ulang kunci sama → satu pemakaian, satu jurnal
    r = await klien.post(f"/api/vendor-bills/{a}/pay", headers={**kepala_admin, "Idempotency-Key": "g5b5-a"},
                         json=_bayar(0))
    assert r.status_code == 200, r.text
    assert await jumlah("uang_muka_pemakaian", {"dokumen_id": a}) == 1
    assert await jumlah("journal_entries", {"source_type": "uang_muka_pemakaian"}) == 1


async def test_G5B_T5_U2_kas_tetap_potongan_mengisi_sisa(klien, kepala_admin, db, siap):
    from services import supplier_advance_service as sas
    b = await siap["tagihan"]("vb_g5b5_b", JT)
    r = await klien.post(f"/api/vendor-bills/{b}/pay", headers=kepala_admin, json=_bayar(500_000))
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"ref_type": "vendor_bill", "ref_id": b}, {"_id": 0})
    assert kas["amount"] == 500_000                                      # kas = yang diminta pembayar
    bill = await db.vendor_bills.find_one({"id": b}, {"_id": 0})
    assert bill["status"] == "paid" and sorted(p["amount"] for p in bill["payments"]) == [500_000, 500_000]
    assert await _tersedia() == 0
    baris = next(x for x in (await sas.subledger(KSC))["baris"] if x["supplier_id"] == "sup_g5b5")
    assert (baris["dari_ump"], baris["dipotong_tagihan"], baris["sisa"]) == (2 * JT, 2 * JT, 0)


async def test_G5B_T5_U3_turunkan_potongan_wajib_alasan(klien, kepala_admin, db, siap):
    await siap["ump"](JT)
    c = await siap["tagihan"]("vb_g5b5_c", 800_000)
    r = await klien.post(f"/api/vendor-bills/{c}/pay", headers=kepala_admin,
                         json=_bayar(300_000, potongan_uang_muka=100_000))
    assert r.status_code == 400 and "tulis alasannya" in r.text, r.text
    assert await jumlah("cash_transactions", {"ref_id": c}) == 0
    r = await klien.post(f"/api/vendor-bills/{c}/pay", headers=kepala_admin,
                         json=_bayar(300_000, potongan_uang_muka=600_000))
    assert r.status_code == 400 and "melebihi yang bisa dipakai" in r.text, r.text
    r = await klien.post(f"/api/vendor-bills/{c}/pay", headers=kepala_admin,
                         json=_bayar(300_000, potongan_uang_muka=100_000, alasan_potongan="sisa DP untuk order lain"))
    assert r.status_code == 200, r.text
    bill = await db.vendor_bills.find_one({"id": c}, {"_id": 0})
    assert bill["amount_paid"] == 400_000 and bill["status"] == "posted"
    p = await db.uang_muka_pemakaian.find_one({"dokumen_id": c}, {"_id": 0})
    assert p["nominal"] == 100_000 and p["alasan"] == "sisa DP untuk order lain"
    assert any("potongan diturunkan" in x.get("notes", "") for x in bill["payments"])
    assert await _tersedia() == 900_000


async def test_G5B_T5_U4_pengaturan_mati_pihak_lain_pt_lain(klien, kepala_admin, db, siap):
    c = "vb_g5b5_c"
    await resolver.set_value("finance.potong_uang_muka_pemasok", False, scope_type="entity", scope_id=KSC,
                             reason="uji G5-B T5")
    try:
        r = await klien.get("/api/supplier-prepayments/tersedia", headers=kepala_admin, params={"bill_id": c})
        assert (r.json()["aktif"], r.json()["usulan"], r.json()["tersedia"]) == (False, 0, 900_000)
        r = await klien.post(f"/api/vendor-bills/{c}/pay", headers=kepala_admin, json=_bayar(100_000))
        assert r.status_code == 200, r.text
        assert await jumlah("uang_muka_pemakaian", {"dokumen_id": c}) == 1        # tidak ada potongan baru
    finally:
        await resolver.clear_layer("finance.potong_uang_muka_pemasok", scope_type="entity", scope_id=KSC,
                                   reason="uji G5-B T5 selesai")
    lain = await siap["tagihan"]("vb_g5b5_lain", 300_000, sup="sup_g5b5_lain")
    r = await klien.get("/api/supplier-prepayments/tersedia", headers=kepala_admin, params={"bill_id": lain})
    assert r.json()["tersedia"] == 0
    kanda = await siap["tagihan"]("vb_g5b5_kanda", 300_000, ent="ent_kanda")
    r = await klien.get("/api/supplier-prepayments/tersedia", headers={**kepala_admin, "X-Entity-Id": "ent_kanda"},
                        params={"bill_id": kanda})
    assert r.status_code == 200 and r.json()["tersedia"] == 0, r.text


async def test_G5B_T5_U5_kunci_kolam_berubah_tanpa_uang_bergerak(klien, kepala_admin, db, siap, monkeypatch):
    """G5-B putaran 1 (butir 1) — balapan NYATA, tanpa menambal `naikkan_versi` (tambalan lama menutupi cacat penulis
    pertama): tagihan D menilai (versi kolam dibaca), tagihan D2 dipotong 50.000 di sela, D melanjutkan → 409."""
    from services import ap_payment_service as aps
    d = await siap["tagihan"]("vb_g5b5_d", 200_000)
    d2 = await siap["tagihan"]("vb_g5b5_d2", 50_000)
    asli = aps._plan_vendor_bill
    sela = {}

    async def _plan_lalu_sela(bill, *a, **kw):
        plan = await asli(bill, *a, **kw)
        if bill["id"] == d and "d2" not in sela:
            sela["d2"] = await aps.pay_payable(kind="vendor_bill", target_id=d2, actor={"id": "u_t5", "name": "Uji D2"},
                                               amount=0, paid_at=now_iso()[:10], bank_account_id="",
                                               idempotency_key="t5-u5-d2")
        return plan
    monkeypatch.setattr(aps, "_plan_vendor_bill", _plan_lalu_sela)
    r = await klien.post(f"/api/vendor-bills/{d}/pay", headers=kepala_admin, json=_bayar(0))
    monkeypatch.undo()
    assert r.status_code == 409 and "Muat ulang" in r.text, r.text
    bill = await db.vendor_bills.find_one({"id": d}, {"_id": 0})
    assert bill["amount_paid"] == 0 and "saga_lock" not in bill
    assert await jumlah("cash_transactions", {"ref_id": d}) == 0
    assert (await db.uang_muka_pemakaian.find_one({"dokumen_id": d}))["status"] == "batal"
    assert await jumlah("ap_payment_intents", {"target_id": d}) == 0
    assert (await db.vendor_bills.find_one({"id": d2}, {"_id": 0}))["amount_paid"] == 50_000
    assert await _tersedia() == 850_000


async def test_G5B_T5_U6_jurnal_potongan_gagal_lalu_ulang(klien, kepala_admin, db, siap, paksa_jurnal_gagal):
    e = await siap["tagihan"]("vb_g5b5_e", 250_000)
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="uang_muka_pemakaian"):
        r = await klien.post(f"/api/vendor-bills/{e}/pay", headers=kepala_admin, json=_bayar(0))
    assert r.status_code == 200 and "Posting Gagal" in r.json().get("warning", ""), r.text
    p = await db.uang_muka_pemakaian.find_one({"dokumen_id": e}, {"_id": 0})
    assert (p["status"], p["gl_status"]) == ("diterapkan", "failed")
    r = await klien.get("/api/finance/posting-failures", headers=kepala_admin, params={"kind": "uang_muka_pemakaian"})
    assert r.status_code == 200 and any(x.get("id") == p["id"] or x.get("doc_id") == p["id"]
                                        for x in r.json().get("items", [])), r.text
    r = await klien.post(f"/api/finance/posting-failures/uang_muka_pemakaian/{p['id']}/retry", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert (await db.uang_muka_pemakaian.find_one({"id": p["id"]}))["gl_status"] == "posted"
    assert await jumlah("journal_entries", {"source_type": "uang_muka_pemakaian", "source_id": p["id"]}) == 1


async def test_G5B_T5_U7_periode_tertutup_tanpa_tulisan(klien, kepala_admin, db, siap, paksa_jurnal_gagal):
    f = await siap["tagihan"]("vb_g5b5_f", 100_000)
    async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=now_iso()[:7]):
        r = await klien.post(f"/api/vendor-bills/{f}/pay", headers=kepala_admin, json=_bayar(0))
    assert r.status_code == 409, r.text
    assert await jumlah("uang_muka_pemakaian", {"dokumen_id": f}) == 0
    assert (await db.vendor_bills.find_one({"id": f}))["amount_paid"] == 0
