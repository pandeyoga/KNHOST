"""G5-B T8 (O9-3 "mitra dibayar di muka → dicatat uang muka, dipotong saat faktur"; telusur N9-07) — Uang Muka Pemasok
ke mitra makloon (pihak `makloons`, jenis hutang usaha) dipotong saat faktur jasa dicocokkan.

Alur lewat API (UMP mitra dibuat → diajukan → disetujui → dibayar; faktur jasa dicocokkan lewat
`/api/makloon-orders/{id}/steps/1/service-invoice`). Fixture disisipkan langsung (dicatat sebagai fixture): mitra
`mk_g5b8`, rekening, SPK satu langkah dengan tagihan jasa menunggu faktur (pola `test_MPT4b_jurnal_makloon._spk_klaim`).
Hitungan tangan (PT KSC belum pindah saldo → 1-1400):
* UMP mitra Rp 1.000.000 dibayar → Dr 1-1400 1.000.000 / Cr kas.
* Faktur jasa 600.000 + PPN 66.000 = 666.000 dicocokkan → jurnal faktur Dr 2-1150 600.000 + Dr 1-1500 66.000 / Cr 2-1100
  666.000; potongan otomatis min(1.000.000, 666.000) = 666.000 → Dr 2-1100 666.000 / Cr 1-1400 666.000; tagihan lunas;
  sisa uang muka mitra 334.000.
"""
import uuid

import pytest

from core_utils import now_iso
from pembantu import jumlah
from services import config_resolver as resolver

KSC = "ent_ksc"
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await db.makloons.insert_one({"id": "mk_g5b8", "code": "MAK-G5B8", "name": "Celup Mitra G5B8", "entity_id": KSC,
                                  "status": "active"})
    await db.makloons.insert_one({"id": "mk_g5b8_lain", "code": "MAK-G5B8L", "name": "Mitra Lain G5B8",
                                  "entity_id": KSC, "status": "active"})
    await db.bank_accounts.insert_one({"id": "rek_g5b8", "name": "Bank G5B8", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_jenis": "makloon", "pihak_id": "mk_g5b8", "amount": JT, "alasan": "DP jasa celup order besar"})
    assert r.status_code == 200, r.text
    uid = r.json()["id"]
    await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                         json={"account_id": "rek_g5b8", "txn_date": now_iso()[:10]})
    assert r.status_code == 200, r.text
    return {"ump": uid}


async def _spk(db, mitra="mk_g5b8", net=600_000.0):
    t = uuid.uuid4().hex[:8]
    mko, bill = f"mko_g5b8_{t}", f"vb_g5b8_{t}"
    await db.vendor_bills.insert_one({"id": bill, "bill_number": f"VBM-G5B8-{t[:12]}", "bill_type": "makloon_service",
                                      "entity_id": KSC, "status": "awaiting_invoice", "ap_mode": "saat_faktur",
                                      "supplier_id": mitra, "supplier_name": "Celup Mitra G5B8", "makloon_id": mitra,
                                      "net_amount": net, "grand_total": net, "ppn_amount": 0.0, "amount_paid": 0.0,
                                      "payments": [], "makloon_order_id": mko, "step_seq": 1})
    step = {"seq": 1, "status": "received", "makloon_id": mitra, "makloon_name": "Celup Mitra G5B8",
            "output_unit": "yard", "service_bill_id": bill, "lots": []}
    await db.makloon_orders.insert_one({"id": mko, "mko_number": f"KSC/MKO-G5B8{t[:4]}", "entity_id": KSC,
                                        "status": "partially_received", "steps": [step], "timeline": [],
                                        "created_at": now_iso()})
    return mko, bill


async def _cocokkan(klien, h, mko, net, ppn):
    return await klien.post(f"/api/makloon-orders/{mko}/steps/1/service-invoice", headers=h,
                            json={"supplier_invoice_no": f"INV-{mko[-6:]}", "net_amount": net, "ppn_amount": ppn})


async def test_G5B_T8_U1_potong_saat_faktur_jasa(klien, kepala_admin, db, siap):
    from services import supplier_advance_service as sas
    mko, bill = await _spk(db)
    r = await _cocokkan(klien, kepala_admin, mko, 600_000, 66_000)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paid" and r.json()["potongan_uang_muka"]["nominal"] == 666_000
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["amount_paid"] == 666_000 and [p["method"] for p in vb["payments"]] == ["uang_muka:deduction"]
    p = await db.uang_muka_pemakaian.find_one({"id": f"umf_{bill}"}, {"_id": 0})
    assert (p["pintu"], p["status"], p["gl_status"]) == ("faktur_makloon", "diterapkan", "posted")
    je = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian", "source_id": p["id"]}, {"_id": 0})
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]} == {
        ("2-1100", 666_000, 0), ("1-1400", 0, 666_000)}
    assert (await sas.uang_muka_tersedia(KSC, "mk_g5b8", "usaha"))["tersedia"] == 334_000
    baris = next(x for x in (await sas.subledger(KSC))["baris"] if x["supplier_id"] == "mk_g5b8")
    assert (baris["dari_ump"], baris["dipotong_tagihan"], baris["sisa"]) == (JT, 666_000, 334_000)
    # panggilan ulang = satu pemakaian, satu jurnal
    from services import ap_payment_service as aps
    await aps.potong_saat_faktur(bill, {"name": "Uji"})
    assert await jumlah("uang_muka_pemakaian", {"dokumen_id": bill}) == 1
    assert await jumlah("journal_entries", {"source_type": "uang_muka_pemakaian", "source_id": p["id"]}) == 1


async def test_G5B_T8_U2_sisa_dipotong_sebagian_dan_mitra_lain_tidak(klien, kepala_admin, db, siap):
    mko, bill = await _spk(db, net=500_000)
    r = await _cocokkan(klien, kepala_admin, mko, 500_000, 0)
    assert r.status_code == 200, r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["amount_paid"] == 334_000 and vb["status"] == "posted"      # sisa uang muka habis, sisa tagihan 166.000
    mko2, bill2 = await _spk(db, mitra="mk_g5b8_lain", net=100_000)
    r = await _cocokkan(klien, kepala_admin, mko2, 100_000, 0)
    assert r.status_code == 200 and r.json()["potongan_uang_muka"] is None, r.text
    assert (await db.vendor_bills.find_one({"id": bill2}))["amount_paid"] == 0


async def test_G5B_T8_U3_pengaturan_mati_tanpa_potongan(klien, kepala_admin, db, siap):
    from services import supplier_advance_service as sas
    # beri uang muka lagi supaya ada yang bisa dipotong
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_jenis": "makloon", "pihak_id": "mk_g5b8", "amount": 200_000, "alasan": "DP jasa celup tambahan"})
    uid = r.json()["id"]
    await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                     json={"account_id": "rek_g5b8", "txn_date": now_iso()[:10]})
    await resolver.set_value("finance.potong_uang_muka_pemasok", False, scope_type="entity", scope_id=KSC,
                             reason="uji G5-B T8")
    try:
        mko, bill = await _spk(db, net=150_000)
        r = await _cocokkan(klien, kepala_admin, mko, 150_000, 0)
        assert r.status_code == 200 and r.json()["potongan_uang_muka"] is None, r.text
        assert (await sas.uang_muka_tersedia(KSC, "mk_g5b8", "usaha"))["tersedia"] == 200_000
    finally:
        await resolver.clear_layer("finance.potong_uang_muka_pemasok", scope_type="entity", scope_id=KSC,
                                   reason="uji G5-B T8 selesai")


async def test_G5B_T8_U4_periode_tertutup_dilewati_tanpa_menggagalkan_faktur(klien, kepala_admin, db, siap,
                                                                            paksa_jurnal_gagal):
    # G1-I (X1-08) — potongan bertanggal tidak sebelum uang mukanya dibayar (hari ini), bukan lagi tanggal faktur yang lebih
    # awal → periode yang ditutup di uji ini = periode hari ini (dulu 2026-01 mengikuti `invoice_date`).
    from services.book_date import periode_buku
    mko, bill = await _spk(db, net=50_000)
    from services import ap_payment_service as aps
    await db.vendor_bills.update_one({"id": bill}, {"$set": {"status": "posted", "grand_total": 50_000,
                                                             "invoice_date": "2026-01-15"}})
    async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=periode_buku()):
        hasil = await aps.potong_saat_faktur(bill, {"name": "Uji"})
    assert "dilewati" in hasil and "diusulkan lagi saat tagihan ini dibayar" in hasil["dilewati"]
    assert await jumlah("uang_muka_pemakaian", {"dokumen_id": bill}) == 0
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["amount_paid"] == 0 and "saga_lock" not in vb
