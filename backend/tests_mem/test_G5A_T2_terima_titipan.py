"""G5-A T2 (keputusan pemilik E6 + B3 + D1, 29 Nov) — tombol "Terima titipan" di kartu pelanggan.

`POST /ar-receipts` + `jadikan_titipan: true` = seluruh uang menjadi titipan pelanggan di PT kwitansi: tanpa alokasi FIFO
(walau pelanggan berpesanan terbuka), tanpa pakai titipan lama, tanpa keputusan selisih. Semua aturan kwitansi tetap
(rekening PT, cara bayar, tunai D1 → "titipan sampai disetor", kunci idempotensi). B3 (audit 10-DP-08): transfer yang
dicatat orang tanpa izin memutus laporan bayar tidak langsung berjurnal — jalannya "Lapor titipan" (laporan bayar tanpa
pesanan) yang diterima Finance lewat pintu Terima yang sama.

Persiapan: PT `ent_ksc`; rekening transfer T + Kas Kecil K (tunai) = ALUR `POST /api/bank-accounts`; pelanggan P dengan
satu pesanan terkirim bersisa Rp 1.000.000 (FIXTURE + `gl_service.post_sales_order`); akun Finance (pemutus
`payment_report.decide`, pemegang `cash.create`) dan Sales (`payment_report.create`, `ar_receipt.create`, tanpa keduanya);
`pembayaran.sales_terima_tunai = titipan` untuk PT itu (ALUR `PUT /api/config/values`).

Hitung tangan:
  U1  Finance: titipan transfer Rp 300.000 → kwitansi alokasi [] · tak teralokasi 300.000 · titipan P 0 → 300.000 ·
      sisa pesanan tetap 1.000.000 · jurnal kas Dr rekening T 300.000 / Cr 2-1400 300.000 (jurnal kwitansi yang ada).
  U4  Sales: tunai Rp 150.000 (mode titipan) → titipan tunai sales TTP 150.000 `dipegang`, tanpa kas; titipan
      pelanggan +150.000 (= 450.000). Daftar kwitansi: "belum disetor"; sesudah setoran diterima: "sudah disetor".
  U5  Sales: transfer Rp 200.000 → 409 `lapor_titipan`, tanpa kwitansi.
  U6–U7 Sales: Lapor titipan Rp 200.000 + bukti → antrean `lapor_bayar` Meja Keuangan; Finance Terima → kwitansi
      `jadikan_titipan`, titipan 450.000 → 650.000.
  U9  batal kwitansi U1 → titipan 650.000 − 300.000 = 350.000.

    python -m pytest backend/tests_mem/test_G5A_T2_terima_titipan.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
TGL = "2026-11-25"
PDF = b"%PDF-1.4\n" + b"0" * 2048
_n = itertools.count(1)
SIMPAN: dict = {}


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g5a_t2"))
    yield
    mp.undo()


def _id(awal: str) -> str:
    return f"{awal}_g5a2_{uuid.uuid4().hex[:8]}"


async def _rekening(klien, h, **isi) -> str:
    body = {"account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
            "payment_method_codes": ["transfer"], "holder_name": "PT Kain Suka Cita", "entity_id": KSC, **isi}
    r = await klien.post("/api/bank-accounts", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    from services import gl_service as gl
    T = await _rekening(klien, kepala_admin, name="BCA G5A2", account_number="552-000-0001",
                        default_receiving_methods=["transfer"])
    K = await _rekening(klien, kepala_admin, name="Kas Kecil G5A2", account_type="cash", bank_name="",
                        payment_method_codes=["cash"], default_receiving_methods=["cash"])
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": "Toko G5A2", "entity_id": KSC, "status": "active"})   # FIXTURE
    so = {"id": _id("so"), "number": "SO-G5A2-1", "entity_id": KSC, "customer_id": P, "customer_name": "Toko G5A2",
          "status": "shipped", "grand_total": 1_000_000.0, "ppn_amount": 0.0, "payments": [], "paid_total": 0,
          "payment_status": "unpaid", "payment_term_code": "NET30", "items": [], "created_at": now_iso(),
          "payment_method_code": "", "receiving_account_id": "", "receiving_account": {}}             # FIXTURE
    await db.sales_orders.insert_one(dict(so))
    assert await gl.post_sales_order(so)
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "pembayaran.sales_terima_tunai", "value": "titipan", "scope_type": "entity", "scope_id": KSC,
        "reason": "uji G5-A T2"}]})
    assert r.status_code == 200, r.text
    fin = await akun("finance")
    sls = await akun("sales")
    await db.customers.update_one({"id": P}, {"$set": {"assigned_sales_id": sls["id"]}})              # FIXTURE
    return {"h": kepala_admin, "T": T, "K": K, "P": P, "so": so, "fin": fin, "sls": sls,
            "h_fin": await sesi(fin), "h_sls": await sesi(sls)}


def _isi(siap, amount: float, method: str = "transfer", **lain) -> dict:
    return {"customer_id": siap["P"], "amount": amount, "method": method, "entity_id": KSC,
            "reference_no": f"TRF-G5A2-{next(_n)}", "notes": "uji G5-A T2", "jadikan_titipan": True, **lain}


async def _titipan(db, cid: str) -> float:
    from services import customer_deposit_service as cds
    return cds.saldo_dari(await db.customers.find_one({"id": cid}, {"_id": 0}), KSC)


async def _sisa(db, so) -> float:
    o = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    return round(float(o["grand_total"]) - sum(float(p.get("amount") or 0) for p in o.get("payments") or []), 2)


async def test_G5A_T2_U1_titipan_tanpa_FIFO_walau_ada_pesanan_terbuka(klien, db, siap):
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_isi(siap, 300_000))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["allocations"] == [] and j["unapplied_amount"] == 300_000 and j["jadikan_titipan"] is True
    assert j["variance"]["needs_decision"] is False
    assert await _sisa(db, siap["so"]) == 1_000_000
    assert await _titipan(db, siap["P"]) == 300_000
    kas = await db.cash_transactions.find_one({"ref_type": "ar_receipt", "ref_id": j["id"]}, {"_id": 0})
    assert kas and kas["amount"] == 300_000 and kas["account_id"] == siap["T"]
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    kredit = {ln["account_code"]: ln["credit"] for ln in je["lines"] if ln.get("credit")}
    assert kredit == {"2-1400": 300_000}, je["lines"]
    SIMPAN["u1"] = j


async def test_G5A_T2_U2_titipan_menolak_alokasi_pakai_titipan_dan_selisih(klien, db, siap):
    for lain, kata in (({"allocations": [{"order_id": siap["so"]["id"], "amount": 100_000}]}, "pesanan"),
                       ({"use_deposit_amount": 50_000}, "titipan lama"),
                       ({"variance": {"kind": "deposit"}}, "selisih")):
        r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_isi(siap, 100_000, **lain))
        assert r.status_code == 400, r.text
        assert kata in r.json()["detail"], r.json()
    assert await _titipan(db, siap["P"]) == 300_000


async def test_G5A_T2_U3_kunci_idempotensi_sama_satu_kwitansi(klien, db, siap):
    body = _isi(siap, 10_000)
    hdr = {**siap["h_fin"], "Idempotency-Key": f"g5a2-{uuid.uuid4().hex}"}
    a = await klien.post("/api/ar-receipts", headers=hdr, json=body)
    b = await klien.post("/api/ar-receipts", headers=hdr, json=body)
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    assert a.json()["id"] == b.json()["id"]
    assert await db.ar_receipts.count_documents({"reference_no": body["reference_no"]}) == 1
    r = await klien.post(f"/api/ar-receipts/{a.json()['id']}/void", headers=siap["h_fin"], params={"reason": "uji"})
    assert r.status_code == 200, r.text
    assert await _titipan(db, siap["P"]) == 300_000


async def test_G5A_T2_U4_tunai_sales_titipan_sampai_disetor(klien, db, siap):
    n_kas = await db.cash_transactions.count_documents({})
    r = await klien.post("/api/ar-receipts", headers=siap["h_sls"], json=_isi(siap, 150_000, method="cash"))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j.get("cash_holding_id") and j["allocations"] == []
    assert await db.cash_transactions.count_documents({}) == n_kas
    th = await db.cash_holdings.find_one({"id": j["cash_holding_id"]}, {"_id": 0})
    assert (th["amount"], th["status"], th["holder_user_id"]) == (150_000, "dipegang", siap["sls"]["id"])
    assert await _titipan(db, siap["P"]) == 450_000                    # dua "titipan": pelanggan + tunai di sales
    r = await klien.get("/api/ar-receipts", headers=siap["h_fin"],
                        params={"customer_id": siap["P"], "page": 1, "page_size": 20})
    row = next(x for x in r.json()["items"] if x["id"] == j["id"])
    assert (row["setor"], row["jadikan_titipan"]) == ("belum_disetor", True)
    SIMPAN["u4"] = j


async def test_G5A_T2_U5_transfer_oleh_bukan_pemutus_wajib_lapor_titipan(klien, db, siap):
    n = await db.ar_receipts.count_documents({"customer_id": siap["P"]})
    r = await klien.post("/api/ar-receipts", headers=siap["h_sls"], json=_isi(siap, 200_000))
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "lapor_titipan"
    assert await db.ar_receipts.count_documents({"customer_id": siap["P"]}) == n
    assert await _titipan(db, siap["P"]) == 450_000


async def _lapor_titipan(klien, siap, amount: float) -> dict:
    r = await klien.post(f"/api/customers/{siap['P']}/payment-reports", headers=siap["h_sls"], json={
        "amount": amount, "transfer_date": TGL, "account_id": siap["T"], "method": "transfer",
        "reference_no": f"TRF-LT-{next(_n)}", "note": "pelanggan titip uang"})
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=siap["h_sls"],
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return rep


async def test_G5A_T2_U6_lapor_titipan_tampil_di_antrean_lapor_bayar(klien, db, siap):
    rep = await _lapor_titipan(klien, siap, 200_000)
    assert (rep["jenis"], rep["order_id"], rep["status"], rep["customer_id"]) == ("titipan", "", "menunggu", siap["P"])
    r = await klien.get(f"/api/customers/{siap['P']}/payment-reports", headers=siap["h_fin"])
    assert r.status_code == 200, r.text
    assert any(x["id"] == rep["id"] for x in r.json()["items"]) and r.json()["bisa_putuskan"] is True
    r = await klien.get("/api/finance/desk", headers=siap["h_fin"])
    assert r.status_code == 200, r.text
    q = next(x for x in r.json()["queues"] if x["id"] == "lapor_bayar")
    row = next(x for x in q["rows"] if x["ref_id"] == rep["id"])
    assert row["jenis"] == "titipan" and row["customer_id"] == siap["P"] and row["order_id"] == ""
    assert "Titipan" in row["subtitle"]
    SIMPAN["rep"] = rep


async def test_G5A_T2_U7_Finance_terima_lapor_titipan_jadi_kwitansi_titipan(klien, db, siap):
    rep = SIMPAN["rep"]
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 200, r.text
    out = r.json()
    kw = await db.ar_receipts.find_one({"payment_report_id": rep["id"]}, {"_id": 0})
    assert kw["jadikan_titipan"] is True and kw["allocations"] == [] and kw["amount"] == 200_000
    assert out["receipt_number"] == kw["number"] and out["report"]["status"] == "diterima"
    assert await _titipan(db, siap["P"]) == 650_000
    assert await _sisa(db, siap["so"]) == 1_000_000
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 409                                          # diputus sekali


async def test_G5A_T2_U8_tolak_lapor_titipan_tanpa_uang(klien, db, siap):
    rep = await _lapor_titipan(klien, siap, 75_000)
    r = await klien.post(f"/api/payment-reports/{rep['id']}/tolak", headers=siap["h_fin"],
                         json={"reason": "bukti tidak terbaca"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ditolak"
    assert not await db.ar_receipts.find_one({"payment_report_id": rep["id"]}, {"_id": 1})
    assert await _titipan(db, siap["P"]) == 650_000


async def test_G5A_T2_U9_batal_kwitansi_titipan_menarik_titipan(klien, db, siap):
    r = await klien.post(f"/api/ar-receipts/{SIMPAN['u1']['id']}/void", headers=siap["h_fin"],
                         params={"reason": "uji G5-A T2"})
    assert r.status_code == 200, r.text
    assert await _titipan(db, siap["P"]) == 350_000


async def test_G5A_T2_U10_kwitansi_titipan_tunai_sudah_disetor(klien, db, siap):
    r = await klien.post("/api/cash-deposits", headers=siap["h_sls"], json={"amount": 150_000, "note": "setor"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/cash-deposits/{r.json()['id']}/receive", headers=siap["h_fin"],
                         json={"account_id": siap["K"]})
    assert r.status_code == 200, r.text
    r = await klien.get("/api/ar-receipts", headers=siap["h_fin"],
                        params={"customer_id": siap["P"], "page": 1, "page_size": 20})
    row = next(x for x in r.json()["items"] if x["id"] == SIMPAN["u4"]["id"])
    assert row["setor"] == "sudah_disetor"
    biasa = next(x for x in r.json()["items"] if x["id"] == SIMPAN["u1"]["id"])
    assert biasa["setor"] == ""                                          # tanpa titipan tunai: tanpa tanda setor


async def test_G5A_T2_U11_lapor_titipan_pelanggan_di_luar_cakupan_ditolak(klien, db, siap, akun, sesi):
    lain = await akun("sales")
    r = await klien.post(f"/api/customers/{siap['P']}/payment-reports", headers=await sesi(lain), json={
        "amount": 10_000, "transfer_date": TGL, "account_id": siap["T"], "method": "transfer"})
    assert r.status_code == 403, r.text
