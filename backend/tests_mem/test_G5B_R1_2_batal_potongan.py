"""G5-B putaran perbaikan 1 — butir 2 (tinjauan T5 Critical + T8 C8-1): batal pembayaran `uang_muka:deduction`.

Ruling pemimpin: membatalkan potongan uang muka dari satu tagihan BOLEH dan membalik semuanya — klaim tagihan dulu, jurnal
potongan (Dr hutang / Cr uang muka) dibalik lewat `post_durable` (tanggal tidak sebelum jurnal asal), pemakaian ditandai
batal dan dikembalikan ke kolam (kunci kolam berversi naik), tagihan terbuka lagi. Buku pembantu hutang = saldo akun, uang
muka tersedia kembali. Potongan faktur jasa makloon (T8) dibalik dengan cara yang sama (pintu batal pembayaran tagihan).

Fixture disisipkan langsung: pemasok `sup_r12*`, mitra makloon `mk_r12`, rekening `rek_r12`, tagihan terposting
`vb_r12_*` (tanpa jurnal tagihan), order makloon `mko_r12`. UMP lewat API.
Hitungan tangan U1: UMP 1.000.000 (Dr 1-1400 / Cr kas); tagihan 600.000 dibayar kas 0 → potongan 600.000 (Dr 2-1100 /
Cr 1-1400); batal → pembalik Dr 1-1400 600.000 / Cr 2-1100 600.000; tagihan terbuka 600.000; tersedia 1.000.000; buku
pembantu pemasok sisa 1.000.000. Bayar ulang kas 0 → potongan baru 600.000; tersedia 400.000.
"""
import datetime

import pytest

from core_utils import now_iso
from pembantu import jumlah

KSC = "ent_ksc"
JT = 1_000_000
REK = "rek_r12"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import amendment_service as ams
    await ams.ensure_reasons()
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank R12", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})

    async def pemasok(sid):
        await db.suppliers.insert_one({"id": sid, "code": sid.upper(), "name": f"Pemasok {sid}", "entity_id": KSC,
                                       "status": "active"})

    async def ump(pihak, amount, pihak_jenis=None):
        isi = {"pihak_id": pihak, "amount": amount, "alasan": "uji batal potongan uang muka"}
        if pihak_jenis:
            isi["pihak_jenis"] = pihak_jenis
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json=isi)
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": REK, "txn_date": now_iso()[:10]})
        assert r.status_code == 200, r.text
        return uid

    async def tagihan(bid, total, sup):
        await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted",
                                          "supplier_id": sup, "supplier_name": f"Pemasok {sup}", "grand_total": total,
                                          "amount_paid": 0, "payments": [], "po_id": "", "bill_date": now_iso()[:10],
                                          "bill_type": "", "created_at": now_iso()})
        return bid
    return {"pemasok": pemasok, "ump": ump, "tagihan": tagihan}


async def _bayar(klien, h, bid, amount=0, kunci="", tanggal=""):
    hdr = {**h, **({"Idempotency-Key": kunci} if kunci else {})}
    return await klien.post(f"/api/vendor-bills/{bid}/pay", headers=hdr, json={
        "amount": amount, "paid_at": tanggal or now_iso()[:10], "bank_account_id": REK})


async def _potongan(db, bid):
    bill = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    return next(p for p in bill["payments"] if p.get("method") == "uang_muka:deduction" and not p.get("voided"))


async def _batal(klien, h, bid, pid, alasan="salah potong uang muka"):
    return await klien.post(f"/api/vendor-bills/{bid}/payments/{pid}/void", headers=h, json={"notes": alasan})


async def _tersedia(sup):
    from services import supplier_advance_service as sas
    return (await sas.uang_muka_tersedia(KSC, sup, "usaha"))["tersedia"]


async def test_G5B_R1_2_U1_batal_potongan_membalik_semuanya(klien, kepala_admin, db, siap):
    from services import supplier_advance_service as sas
    await siap["pemasok"]("sup_r12")
    await siap["ump"]("sup_r12", JT)
    b = await siap["tagihan"]("vb_r12_a", 600_000, "sup_r12")
    assert (await _bayar(klien, kepala_admin, b, kunci="r12-a")).status_code == 200
    pay = await _potongan(db, b)
    p = await db.uang_muka_pemakaian.find_one({"id": pay["pemakaian_id"]}, {"_id": 0})
    asal = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian", "source_id": p["id"]}, {"_id": 0})
    versi = await sas.versi_kolam(KSC, "sup_r12", "usaha")
    assert await _tersedia("sup_r12") == 400_000

    r = await _batal(klien, kepala_admin, b, pay["id"])
    assert r.status_code == 200, r.text
    bill = await db.vendor_bills.find_one({"id": b}, {"_id": 0})
    assert (bill["status"], bill["amount_paid"]) == ("posted", 0) and "saga_lock" not in bill
    assert next(x for x in bill["payments"] if x["id"] == pay["id"])["voided"] is True
    p = await db.uang_muka_pemakaian.find_one({"id": p["id"]}, {"_id": 0})
    assert p["status"] == "batal" and p.get("balik_gl_status") == "posted"
    balik = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian_reversal", "source_id": p["id"]},
                                              {"_id": 0})
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in balik["lines"]} == {
        ("1-1400", 600_000, 0), ("2-1100", 0, 600_000)}
    assert balik["date"][:10] >= asal["date"][:10]
    assert (await db.journal_entries.find_one({"id": asal["id"]}, {"_id": 0}))["reversed_by_entry_id"] == balik["id"]
    assert await _tersedia("sup_r12") == JT
    assert await sas.versi_kolam(KSC, "sup_r12", "usaha") == versi + 1
    baris = next(x for x in (await sas.subledger(KSC))["baris"] if x["supplier_id"] == "sup_r12")
    assert (baris["dipotong_tagihan"], baris["sisa"]) == (0, JT)
    # batal kedua → 409 tanpa tulisan
    r = await _batal(klien, kepala_admin, b, pay["id"])
    assert r.status_code == 409, r.text
    assert await jumlah("journal_entries", {"source_type": "uang_muka_pemakaian_reversal", "source_id": p["id"]}) == 1
    # tagihan terbuka lagi bisa dibayar lagi dengan potongan baru
    assert (await _bayar(klien, kepala_admin, b, kunci="r12-a2")).status_code == 200
    assert (await db.vendor_bills.find_one({"id": b}))["amount_paid"] == 600_000
    assert await _tersedia("sup_r12") == 400_000


async def test_G5B_R1_2_U2_tanggal_pembalik_tidak_sebelum_jurnal_asal(klien, kepala_admin, db, siap):
    from services.book_date import tanggal_buku
    await siap["pemasok"]("sup_r12b")
    await siap["ump"]("sup_r12b", JT)
    b = await siap["tagihan"]("vb_r12_b", 300_000, "sup_r12b")
    maju = (datetime.date.fromisoformat(tanggal_buku()) + datetime.timedelta(days=3)).isoformat()
    assert (await _bayar(klien, kepala_admin, b, kunci="r12-b", tanggal=maju)).status_code == 200
    pay = await _potongan(db, b)
    r = await _batal(klien, kepala_admin, b, pay["id"])
    assert r.status_code == 200, r.text
    balik = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian_reversal",
                                               "source_id": pay["pemakaian_id"]}, {"_id": 0})
    assert balik["date"][:10] == maju


async def test_G5B_R1_2_U3_periode_tertutup_dan_jurnal_gagal_tanpa_tulisan(klien, kepala_admin, db, siap,
                                                                            paksa_jurnal_gagal):
    await siap["pemasok"]("sup_r12c")
    await siap["ump"]("sup_r12c", JT)
    b = await siap["tagihan"]("vb_r12_c", 200_000, "sup_r12c")
    assert (await _bayar(klien, kepala_admin, b, kunci="r12-c")).status_code == 200
    pay = await _potongan(db, b)

    async def utuh():
        bill = await db.vendor_bills.find_one({"id": b}, {"_id": 0})
        p = await db.uang_muka_pemakaian.find_one({"id": pay["pemakaian_id"]}, {"_id": 0})
        assert (bill["status"], bill["amount_paid"], p["status"]) == ("paid", 200_000, "diterapkan")
        assert "saga_lock" not in bill and not any(x.get("voided") for x in bill["payments"])
        assert await jumlah("journal_entries", {"source_type": "uang_muka_pemakaian_reversal",
                                                "source_id": p["id"]}) == 0
        assert await _tersedia("sup_r12c") == 800_000
    from services.book_date import tanggal_buku
    # Tinjauan akhir G6 I-1 — pembalik potongan bertanggal `tanggal_buku()` (WIB): bulan yang ditutup = bulan WIB, bukan
    # bulan UTC (pukul 00.00–07.00 WIB tanggal 1 keduanya berbeda bulan).
    async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=tanggal_buku()[:7]):
        r = await _batal(klien, kepala_admin, b, pay["id"])
    assert r.status_code == 409, r.text
    await utuh()
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="uang_muka_pemakaian_reversal"):
        r = await _batal(klien, kepala_admin, b, pay["id"])
    assert r.status_code == 409 and "Tidak ada yang berubah" in r.text, r.text
    await utuh()
    r = await _batal(klien, kepala_admin, b, pay["id"])   # penyebab hilang → batal bisa diulang
    assert r.status_code == 200, r.text
    assert await _tersedia("sup_r12c") == JT


async def test_G5B_R1_2_U4_potongan_yang_jurnalnya_gagal_dibatalkan_tanpa_pembalik(klien, kepala_admin, db, siap,
                                                                                   paksa_jurnal_gagal):
    await siap["pemasok"]("sup_r12d")
    await siap["ump"]("sup_r12d", JT)
    b = await siap["tagihan"]("vb_r12_d", 250_000, "sup_r12d")
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="uang_muka_pemakaian"):
        assert (await _bayar(klien, kepala_admin, b, kunci="r12-d")).status_code == 200
    pay = await _potongan(db, b)
    r = await _batal(klien, kepala_admin, b, pay["id"])
    assert r.status_code == 200, r.text
    p = await db.uang_muka_pemakaian.find_one({"id": pay["pemakaian_id"]}, {"_id": 0})
    assert (p["status"], p["gl_status"]) == ("batal", "not_required")
    assert await jumlah("journal_entries", {"source_id": p["id"]}) == 0
    r = await klien.get("/api/finance/posting-failures", headers=kepala_admin, params={"kind": "uang_muka_pemakaian"})
    assert not any(p["id"] in (x.get("id"), x.get("doc_id")) for x in r.json().get("items", [])), r.text
    assert await _tersedia("sup_r12d") == JT


async def test_G5B_R1_2_U5_potongan_faktur_makloon_dibalik_cara_sama(klien, kepala_admin, db, siap):
    await db.makloons.insert_one({"id": "mk_r12", "code": "MAK-R12", "name": "Celup R12", "entity_id": KSC,
                                  "status": "active"})
    await siap["ump"]("mk_r12", JT, pihak_jenis="makloon")
    mko, bill = "mko_r12", "vb_r12_mk"
    await db.vendor_bills.insert_one({"id": bill, "bill_number": "VBM-R12", "bill_type": "makloon_service",
                                      "entity_id": KSC, "status": "awaiting_invoice", "ap_mode": "saat_faktur",
                                      "supplier_id": "mk_r12", "supplier_name": "Celup R12", "makloon_id": "mk_r12",
                                      "net_amount": 600_000.0, "grand_total": 600_000.0, "ppn_amount": 0.0,
                                      "amount_paid": 0.0, "payments": [], "makloon_order_id": mko, "step_seq": 1})
    await db.makloon_orders.insert_one({"id": mko, "mko_number": "KSC/MKO-R12", "entity_id": KSC,
                                        "status": "partially_received", "timeline": [], "created_at": now_iso(),
                                        "steps": [{"seq": 1, "status": "received", "makloon_id": "mk_r12",
                                                   "makloon_name": "Celup R12", "output_unit": "yard",
                                                   "service_bill_id": bill, "lots": []}]})
    r = await klien.post(f"/api/makloon-orders/{mko}/steps/1/service-invoice", headers=kepala_admin,
                         json={"supplier_invoice_no": "INV-R12", "net_amount": 600_000, "ppn_amount": 66_000})
    assert r.status_code == 200 and r.json()["potongan_uang_muka"]["nominal"] == 666_000, r.text
    assert await _tersedia("mk_r12") == 334_000
    pay = await _potongan(db, bill)
    r = await _batal(klien, kepala_admin, bill, pay["id"], alasan="salah potong uang muka mitra")
    assert r.status_code == 200, r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert (vb["status"], vb["amount_paid"]) == ("posted", 0)
    p = await db.uang_muka_pemakaian.find_one({"id": f"umf_{bill}"}, {"_id": 0})
    assert p["status"] == "batal"
    assert await jumlah("journal_entries", {"source_type": "uang_muka_pemakaian_reversal", "source_id": p["id"]}) == 1
    assert await _tersedia("mk_r12") == JT
