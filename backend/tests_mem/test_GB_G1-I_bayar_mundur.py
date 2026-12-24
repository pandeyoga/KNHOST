"""G1-I (temuan X1-08) — pembayaran tagihan dan pemakaian uang muka tidak boleh bertanggal sebelum hutang / uang mukanya ada.

Dulu hanya tagihan biaya yang dinilai (G6-A T2). Tagihan barang yang dibukukan hari ini bisa dibayar bertanggal tiga bulan
lalu, dan uang muka yang baru dibayar bulan lalu bisa dipotongkan dengan tanggal sebelum uangnya keluar. Akibatnya Hutang
Usaha / Uang Muka Pemasok bersaldo terbalik di bulan-bulan itu.

Aturan: tanggal bayar >= tanggal jurnal yang melahirkan hutangnya (WIB), dan >= tanggal bayar uang muka yang dipakai.
Hitungan (H = hari ini WIB; tagihan 1.500.000 dibukukan H-10; uang muka 1.000.000 dibayar H-2):
* bayar H-11 → ditolak; tidak ada niat, kas, atau jurnal.
* bayar H-5 kas 1.500.000 → uang muka belum ada pada H-5: potongan 0, kas 1.500.000 (Dr 2-1100 1.500.000).
* bayar H-5 dengan isian potongan 1.000.000 → ditolak, menyebut nomor uang muka dan tanggalnya.
* bayar H kas 500.000 → potongan otomatis 1.000.000 (Dr 2-1100 / Cr uang muka) + kas 500.000 = lunas.
"""
import datetime
import itertools

import pytest

from pembantu import jumlah
from services import gl_service as gl
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
JT = 1_000_000
REK = "rek_g1i_08"
_n = itertools.count(1)


def _hari(delta: int = 0) -> str:
    return (datetime.date.fromisoformat(tanggal_buku()) + datetime.timedelta(days=delta)).isoformat()


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import contra_bon_service as cbs
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank G1I", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    await cbs.reasons()
    h = {**kepala_admin, "X-Entity-Id": KSC}

    async def pemasok(sid, koleksi="suppliers"):
        await db[koleksi].insert_one({"id": sid, "code": sid.upper(), "name": f"Pihak {sid}", "entity_id": KSC,
                                      "status": "active"})
        return sid

    async def tagihan(sup, total=1_500_000.0, dibukukan=0, **lain):
        """Tagihan barang terposting + jurnalnya (Dr GR/IR / Cr 2-1100) bertanggal `posted_at`."""
        bid = f"vb_g1i_{next(_n)}"
        doc = {"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted", "supplier_id": sup,
               "supplier_name": f"Pihak {sup}", "net_amount": total, "grand_total": total, "amount_paid": 0.0,
               "payments": [], "po_id": "", "bill_type": "", "bill_date": _hari(dibukukan - 30),
               "posted_at": f"{_hari(dibukukan)}T03:00:00+00:00", "created_at": f"{_hari(dibukukan)}T03:00:00+00:00", **lain}
        await db.vendor_bills.insert_one(doc)
        if doc["status"] == "posted":
            assert (await gl.post_vendor_bill(doc))["date"] == _hari(dibukukan)
        return bid

    async def ump(sup, amount=JT, dibayar=0, **lain):
        r = await klien.post("/api/supplier-prepayments", headers=h, json={
            "pihak_id": sup, "amount": amount, "alasan": "DP benang pesanan musim", **lain})
        assert r.status_code == 200, r.text
        uid = r.json()["id"]
        for aksi, isi in (("submit", None), ("approve", None), ("pay", {"account_id": REK, "txn_date": _hari(dibayar)})):
            r = await klien.post(f"/api/supplier-prepayments/{uid}/{aksi}", headers=h, json=isi)
            assert r.status_code == 200, r.text
        return (await db.supplier_prepayments.find_one({"id": uid}, {"_id": 0}))
    return {"h": h, "pemasok": pemasok, "tagihan": tagihan, "ump": ump}


async def _bayar(klien, h, bid, amount, tgl, **lain):
    return await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**h, "Idempotency-Key": f"g1i-{bid}-{next(_n)}"},
                            json={"amount": amount, "paid_at": tgl, "bank_account_id": REK, "method": "transfer", **lain})


async def test_U1_tagihan_barang_tidak_dibayar_sebelum_dibukukan(klien, db, siap):
    sup = await siap["pemasok"]("sup_g1i_a")
    bid = await siap["tagihan"](sup, dibukukan=-10)
    r = await _bayar(klien, siap["h"], bid, 1_500_000, _hari(-11))
    assert r.status_code == 409, r.text
    pesan = str(r.json()["detail"])
    assert "mendahului hutangnya" in pesan and _hari(-10) in pesan and "Uang Muka Pemasok" in pesan, pesan
    assert await jumlah("ap_payment_intents", {"target_id": bid}) == 0
    assert await jumlah("cash_transactions", {"ref_id": bid}) == 0
    vb = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert vb["amount_paid"] == 0 and "saga_lock" not in vb
    # pada tanggal hutangnya: boleh, dan jurnal kas bertanggal sama
    r = await _bayar(klien, siap["h"], bid, 1_500_000, _hari(-10))
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"ref_type": "vendor_bill", "ref_id": bid}, {"_id": 0})
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    assert je["date"] == _hari(-10)
    assert ("2-1100", 1_500_000, 0) in {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]}


async def test_U2_lewat_kontrabon_juga_dinilai(klien, db, siap):
    sup = await siap["pemasok"]("sup_g1i_b")
    bid = await siap["tagihan"](sup, dibukukan=-3)
    r = await klien.post("/api/contra-bons", headers=siap["h"], json={
        "supplier_id": sup, "entity_id": KSC, "bills": [{"bill_id": bid}]})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    await db.contra_bons.update_one({"id": cid}, {"$set": {"status": "approved"}})
    isi = {"amount": 1_500_000, "paid_at": _hari(-4), "bank_account_id": REK, "method": "transfer"}
    r = await klien.post(f"/api/contra-bons/{cid}/pay", headers={**siap["h"], "Idempotency-Key": "g1i-cb-1"}, json=isi)
    assert r.status_code == 409 and "mendahului hutangnya" in r.text, r.text
    assert await jumlah("cash_transactions", {"ref_id": cid}) == 0
    r = await klien.post(f"/api/contra-bons/{cid}/pay", headers={**siap["h"], "Idempotency-Key": "g1i-cb-2"},
                         json={**isi, "paid_at": _hari(-3)})
    assert r.status_code == 200, r.text


async def test_U3_uang_muka_belum_ada_pada_tanggal_bayar(klien, db, siap):
    sup = await siap["pemasok"]("sup_g1i_c")
    um = await siap["ump"](sup, dibayar=-2)
    a = await siap["tagihan"](sup, dibukukan=-10)
    # pratinjau form bayar mengikuti tanggal bayar
    r = await klien.get("/api/supplier-prepayments/tersedia", headers=siap["h"], params={"bill_id": a, "tanggal": _hari(-5)})
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["tersedia"], d["usulan"]) == (0, 0), d
    assert [(x["nomor"], x["tanggal"]) for x in d["belum_berlaku"]] == [(um["number"], _hari(-2))]
    r = await klien.get("/api/supplier-prepayments/tersedia", headers=siap["h"], params={"bill_id": a, "tanggal": _hari(-2)})
    assert (r.json()["tersedia"], r.json()["usulan"], r.json()["belum_berlaku"]) == (JT, JT, [])
    # isian potongan yang mendahului uang mukanya ditolak dengan nomor & tanggalnya
    r = await _bayar(klien, siap["h"], a, 500_000, _hari(-5), potongan_uang_muka=JT)
    assert r.status_code == 400, r.text
    assert um["number"] in r.text and _hari(-2) in r.text, r.text
    assert await jumlah("uang_muka_pemakaian", {"dokumen_id": a}) == 0
    # tanpa isian: usulan otomatis tidak memakai uang muka yang belum dibayar
    r = await _bayar(klien, siap["h"], a, 1_500_000, _hari(-5))
    assert r.status_code == 200, r.text
    assert await jumlah("uang_muka_pemakaian", {"dokumen_id": a}) == 0
    assert (await db.vendor_bills.find_one({"id": a}))["status"] == "paid"
    # hari ini: dipotong otomatis seperti biasa
    b = await siap["tagihan"](sup, dibukukan=-10)
    r = await _bayar(klien, siap["h"], b, 500_000, _hari())
    assert r.status_code == 200, r.text
    p = await db.uang_muka_pemakaian.find_one({"dokumen_id": b}, {"_id": 0})
    assert p["nominal"] == JT and (await db.vendor_bills.find_one({"id": b}))["status"] == "paid"


async def test_U4_potongan_uang_muka_di_kontrabon_tidak_mendahului(klien, db, siap):
    sup = await siap["pemasok"]("sup_g1i_d")
    um = await siap["ump"](sup, amount=400_000, dibayar=-1)
    bid = await siap["tagihan"](sup, dibukukan=-10)
    r = await klien.post("/api/contra-bons", headers=siap["h"], json={
        "supplier_id": sup, "entity_id": KSC, "bills": [{"bill_id": bid}]})
    cid = r.json()["id"]
    r = await klien.post(f"/api/contra-bons/{cid}/deductions", headers=siap["h"], json={
        "kind": "supplier_advance", "ref_id": um["id"], "amount": 400_000})
    assert r.status_code == 200, r.text
    await db.contra_bons.update_one({"id": cid}, {"$set": {"status": "approved"}})
    isi = {"amount": 1_100_000, "paid_at": _hari(-5), "bank_account_id": REK, "method": "transfer"}
    r = await klien.post(f"/api/contra-bons/{cid}/pay", headers={**siap["h"], "Idempotency-Key": "g1i-cb-3"}, json=isi)
    assert r.status_code == 409 and um["number"] in r.text and _hari(-1) in r.text, r.text
    assert await jumlah("journal_entries", {"source_type": "contra_bon_deduction", "source_id": {"$regex": cid}}) == 0
    r = await klien.post(f"/api/contra-bons/{cid}/pay", headers={**siap["h"], "Idempotency-Key": "g1i-cb-4"},
                         json={**isi, "paid_at": _hari()})
    assert r.status_code == 200, r.text


async def test_U5_jasa_makloon_dinilai_dari_jurnal_fakturnya(klien, db, siap):
    """Tagihan jasa: hutang lahir saat faktur mitra dicocokkan (hari ini), bukan saat barang diterima."""
    mk = await siap["pemasok"]("mk_g1i", "makloons")
    um = await siap["ump"](mk, amount=300_000, dibayar=0, pihak_jenis="makloon")
    bid = await siap["tagihan"](mk, total=700_000.0, dibukukan=-20, bill_type="makloon_service", ap_mode="saat_faktur",
                                invoice_matched_at=f"{_hari()}T03:00:00+00:00", invoice_date=_hari(-15),
                                status="awaiting_invoice")
    await gl.post_subcon_service(bill_id=bid, mko_id="mko_g1i", step_seq=1, entity_id=KSC, net_amount=700_000, ppn=0,
                                 grand_total=700_000, ap_mode="saat_faktur", date=_hari(-20))
    await gl.post_subcon_service_invoice(bill_id=bid, entity_id=KSC, net_amount=700_000, invoice_no="INV-1", mko_id="mko_g1i")
    await db.vendor_bills.update_one({"id": bid}, {"$set": {"status": "posted"}})
    r = await _bayar(klien, siap["h"], bid, 700_000, _hari(-15))
    assert r.status_code == 409 and "mendahului hutangnya" in r.text, r.text
    # potongan otomatis saat faktur: tanggalnya tidak mendahului hutang maupun uang mukanya (faktur bertanggal H-15)
    from services import ap_payment_service as aps
    p = await aps.potong_saat_faktur(bid, {"name": "Uji"})
    assert p["nominal"] == 300_000 and p["sumber"][0]["id"] == um["id"]
    je = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian", "source_id": p["id"]}, {"_id": 0})
    assert je["date"] == _hari()
