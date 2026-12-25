"""P1-F — uang yang batal atau tidak bisa diteruskan: kwitansi yang uangnya sudah menjadi titipan bisa dibatalkan, kontrabon tidak
berjalan dengan tagihan yang sudah dibayar, pembayaran terhenti yang akhirnya batal dikabarkan, faktur yang sudah diganti."""
from __future__ import annotations

import pytest

from pembantu_g7t3 import dunia_uang, jalan, ku, mati_tiap_titik, serempak  # noqa: F401
from test_GB_G7T_titik_mati import mesin  # noqa: F401

pytestmark = pytest.mark.anyio
KSC = ku.KSC
ALASAN = "uji batal uang"


async def _kirim(klien, h, jalur, isi=None):
    return await klien.post("/api" + jalur, headers={**h, "X-Entity-Id": KSC}, json=isi or {})


async def _buku(db):
    out = {}
    async for j in db.journal_entries.find({"status": {"$ne": "void"}}):
        for x in j["lines"]:
            out[x["account_code"]] = round(out.get(x["account_code"], 0) + (x.get("debit") or 0) - (x.get("credit") or 0), 2)
    return out


def _beda(awal, kini):
    return {a: v for a in sorted({*awal, *kini}) if (v := round(kini.get(a, 0) - awal.get(a, 0), 2))}


# ── kwitansi yang uangnya sudah menjadi titipan pelanggan (giro ditolak sesudah pesanannya batal) ──
async def test_kwitansi_batal_menarik_lagi_titipannya(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    awal = await _buku(db)
    c = await jalan(klien, kepala_admin, ku.siap_kwitansi_uang_titipan(serempak(db), dunia_uang))
    assert (await db.customers.find_one({"id": c["cus"]}))["deposit_balance"] == 600_000
    r = await _kirim(klien, kepala_admin, f"/ar-receipts/{c['rc']}/void", {"reason": ALASAN})
    assert r.status_code == 200, r.text
    assert (await db.customers.find_one({"id": c["cus"]}))["deposit_balance"] == 0
    o = await db.sales_orders.find_one({"id": c["so"][0]})
    assert (o["status"], round(o["paid_total"], 2), round(sum(p["amount"] for p in o["payments"]), 2)) == ("cancelled", 0, 0)
    beda = _beda(awal, await _buku(db))
    assert not {a: v for a, v in beda.items() if a in ("1-1200", "2-1400")}, beda


async def test_kwitansi_batal_ditolak_bila_titipannya_sudah_dipakai(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    c = await jalan(klien, kepala_admin, ku.siap_kwitansi_uang_titipan(serempak(db), dunia_uang))
    await db.customers.update_one({"id": c["cus"]}, {"$set": {"deposit_balance": 100_000.0, f"titipan_per_pt.{KSC}": 100_000.0}})
    r = await _kirim(klien, kepala_admin, f"/ar-receipts/{c['rc']}/void", {"reason": ALASAN})
    assert r.status_code == 409 and "titipannya sudah dipakai" in r.text, r.text
    rc = await db.ar_receipts.find_one({"id": c["rc"]})
    assert rc["status"] != "void" and not rc.get("void_intent") and "saga_lock" not in rc
    assert (await db.customers.find_one({"id": c["cus"]}))["deposit_balance"] == 100_000


async def test_kwitansi_batal_mati_di_tiap_tulisan(klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik("kwitansi_batal_uang_titipan", klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)


# ── rekening uang keluar yang dipilih orangnya sampai ke keputusan ──
async def test_rekening_pengembalian_ikut_terkirim(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    c = await jalan(klien, kepala_admin, ku.siap_kasus_kwitansi(serempak(db), dunia_uang))
    r = await _kirim(klien, kepala_admin, "/ar-receipts", {
        "customer_id": c["cus"], "entity_id": KSC, "amount": 50_000, "method": "transfer", "account_id": dunia_uang["BANK"], "reference_no": ku.uid("R")})
    assert r.status_code == 200, r.text
    r2 = await _kirim(klien, kepala_admin, f"/payment-variances/receipt/{r.json()['id']}/decide", {
        "kind": "refund", "reason_code": "customer_refund_request", "method": "transfer", "account_id": dunia_uang["BANK2"], "amount": 50_000,
        "note": ALASAN})
    assert r2.status_code == 200, r2.text
    kas = await db.cash_transactions.find_one({"ref_type": "ar_refund", "customer_id": c["cus"]}) or await db.cash_transactions.find_one(
        {"ref_type": "ar_refund", "amount": 50_000, "account_id": dunia_uang["BANK2"]})
    assert kas and kas["account_id"] == dunia_uang["BANK2"]


# ── kontrabon × bayar langsung ──
async def _kontrabon(klien, h, db, w):
    m = serempak(db)
    b = ku._tagihan(m, w)
    r = await _kirim(klien, h, "/contra-bons", {"supplier_id": w["sup"], "entity_id": KSC, "bills": [{"bill_id": b}]})
    assert r.status_code == 200, r.text
    return b, r.json()["id"]


@pytest.mark.parametrize("tahap,jalur", [("draft", "submit"), ("submitted", "verify"), ("verified", "approve")])
async def test_kontrabon_menolak_tagihan_yang_sudah_dibayar(tahap, jalur, klien, kepala_admin, db, dunia_uang):  # noqa: F811
    b, cb = await _kontrabon(klien, kepala_admin, db, dunia_uang)
    await db.contra_bons.update_one({"id": cb}, {"$set": {"status": tahap}})
    await db.vendor_bills.update_one({"id": b}, {"$set": {"amount_paid": 1_000_000, "status": "paid"}})
    r = await _kirim(klien, kepala_admin, f"/contra-bons/{cb}/{jalur}")
    assert r.status_code == 409 and "Sisa hutang" in r.text, r.text
    assert (await db.contra_bons.find_one({"id": cb}))["status"] == tahap
    assert (await _kirim(klien, kepala_admin, f"/contra-bons/{cb}/cancel", {"note": ALASAN})).status_code == 200


@pytest.mark.parametrize("duluan", ["bayar", "kontrabon"])
async def test_bayar_langsung_dan_kontrabon_bersamaan(duluan, klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    """Keduanya lolos pemeriksaan awal; yang belakangan melihat yang duluan, jadi tagihannya tidak pernah dipegang dua-duanya."""
    from services import atomic_claim, contra_bon_service as cbs
    m, w, hasil = serempak(db), dunia_uang, {}
    b = ku._tagihan(m, w)
    bayar = lambda: _kirim(klien, kepala_admin, f"/vendor-bills/{b}/pay", ku._bayar_isi(w, 1_000_000))  # noqa: E731
    kontrabon = lambda: _kirim(klien, kepala_admin, "/contra-bons", {"supplier_id": w["sup"], "entity_id": KSC, "bills": [{"bill_id": b}]})  # noqa: E731
    if duluan == "bayar":        # dibayar sesudah kontrabon memeriksa, sebelum kontrabon tersimpan
        asli = cbs._mundur_bila_bentrok

        async def sela(doc, actor):
            hasil["bayar"] = await bayar() if not hasil else None
            return await asli(doc, actor)
        await db.contra_bons.delete_many({"bills.bill_id": b})
        monkeypatch.setattr(cbs, "active_holder_of", lambda _i: _kosong())
        monkeypatch.setattr(cbs, "_mundur_bila_bentrok", sela)
        r = await kontrabon()
        assert hasil["bayar"].status_code == 200, hasil["bayar"].text
        assert r.status_code in (400, 409), r.text
        assert (await db.contra_bons.find_one({"bills.bill_id": b}))["status"] == "cancelled"
        return
    klaim = atomic_claim.claim

    async def sela_klaim(coll, *a, **k):
        if coll == "vendor_bills" and not hasil:
            hasil["kontrabon"] = await kontrabon()
        return await klaim(coll, *a, **k)
    monkeypatch.setattr(atomic_claim, "claim", sela_klaim)
    r = await bayar()
    assert hasil["kontrabon"].status_code == 200 and r.status_code == 409 and "kontrabon" in r.text, r.text
    t = await db.vendor_bills.find_one({"id": b})
    assert (t["amount_paid"], "saga_lock" in t) == (0, False)
    assert not await db.cash_transactions.find_one({"ref_id": b})


async def _kosong():
    return None


class ProsesMati(BaseException):
    pass


# ── pembayaran terhenti yang akhirnya dibatalkan sistem dikabarkan ke Finance ──
async def test_pembayaran_terhenti_yang_batal_dikabarkan(klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    from services import ar_receipt_service as ars, niat
    from services.gl_service import ClosedPeriodError
    c = await jalan(klien, kepala_admin, ku.siap_kasus_kwitansi(serempak(db), dunia_uang))

    async def mati(*_a, **_k):
        raise ProsesMati

    async def ditutup(*_a, **_k):
        raise ClosedPeriodError("Bulan November 2026 sudah ditutup")
    monkeypatch.setattr(ars, "_create_receipt_after_reserve", mati)
    monkeypatch.setattr(niat, "tutup", mati)
    with pytest.raises(BaseException):  # noqa: B017 — proses mati di tengah
        await _kirim(klien, kepala_admin, "/ar-receipts", {
            "customer_id": c["cus"], "entity_id": KSC, "amount": 75_000, "method": "transfer", "account_id": dunia_uang["BANK"],
            "reference_no": ku.uid("R")})
    monkeypatch.undo()
    n = await db.niat_transaksi.find_one({"isi.customer_id": c["cus"], "gl_status": {"$ne": "posted"}}, {"_id": 0})
    assert n
    if n["langkah"].get("batal"):
        await db.niat_transaksi.update_one({"id": n["id"]}, {"$unset": {"langkah.batal": ""}})
        n["langkah"].pop("batal")
    monkeypatch.setattr(ars, "_create_receipt_after_reserve", ditutup)
    with pytest.raises(ClosedPeriodError):
        await ars.lanjutkan_kwitansi(n, {})
    kabar = await db.notifications.find({"type": ars.NOTIF_KWITANSI_BATAL}).to_list(None)
    assert kabar and all(n["number"] in k["title"] and "75.000" in k["body"] and "ditutup" in k["body"] for k in kabar)


# ── faktur pajak yang sudah diganti ──
async def test_faktur_yang_sudah_diganti_tidak_bisa_dibatalkan_sendiri(db):
    from fastapi import HTTPException
    from services import tax_invoice_service as tis
    a, b = ku.uid("fkt"), ku.uid("fkt")
    umum = {"entity_id": KSC, "order_id": ku.uid("so"), "faktur_date": ku.kini(), "doc_kind": "faktur", "trigger": "pesanan", "created_at": ku.kini()}
    await db.tax_invoices.insert_many([
        {**umum, "id": a, "number": a.upper(), "status": "diganti", "status_before_replaced": "normal", "replaced_by_id": b, "replaces_id": None},
        {**umum, "id": b, "number": b.upper(), "status": "pengganti", "replaces_id": a, "replaced_by_id": None}])
    with pytest.raises(HTTPException) as e:
        await tis.cancel_tax_invoice(a, ALASAN, "Finance")
    assert e.value.status_code == 409 and b.upper() in e.value.detail
    assert (await db.tax_invoices.find_one({"id": a}))["status"] == "diganti"
    await tis.cancel_tax_invoice(b, ALASAN, "Finance")
    await tis.cancel_tax_invoice(a, ALASAN, "Finance")
    assert [(await db.tax_invoices.find_one({"id": i}))["status"] for i in (a, b)] == ["batal", "batal"]
