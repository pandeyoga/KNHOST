"""G5-A T6 (keputusan pemilik E5, konflik 1 "satu kartu pemasok") — POSISI BERSIH kepala kartu per PT.

Kepala kartu = BUKU PEMBANTU (angka yang sudah dipakai layar lain); rekening koran = buku besar. Pada data bersih
keduanya sama (invarian uji: posisi bersih kepala = saldo akhir rekening koran).

* Pelanggan `GET /customers/{id}/net-position`: Piutang (`customer_balances.ar_delivered`) − (uang muka pesanan PT itu +
  titipan PT itu + saldo kredit PT itu) = Posisi bersih. Komponen titipan & saldo kredit hanya bagi pemegang
  `ar_receipt.view` (K-18 per komponen; selain itu penanda "••••", kolom tetap ada). Semua PT = baris per PT berlabel.
* Pemasok `GET /suppliers/{id}/net-position`: Hutang (tagihan bersisa) − (nota debit belum dipotong + uang muka pemasok)
  = Posisi bersih; lewat jatuh tempo ikut.
* Satu kartu pemasok: `vendor_kind` (bawaan `produk`); `non_produk` tidak menampilkan bagian khusus barang (retur, PO &
  biaya masuk, penerimaan). Bagian baru `rekening_koran` (`vendor_bill.view`).

Hitung tangan pelanggan (PT `ent_ksc`): SO1 1.000.000 — DP 300.000, kirim (reklas), kwitansi 400.000, Terima titipan
200.000, pakai titipan 100.000 → piutang 200.000, titipan 100.000. SO2 500.000 belum dikirim, DP 150.000 → uang muka
pesanan 150.000. Posisi bersih = 200.000 − (150.000 + 100.000 + 0) = −50.000; rekening koran gabungan: piutang 200.000,
titipan & kredit 250.000 (2-1400: 150.000 uang muka SO2 + 100.000 titipan) → bersih −50.000.
Hitung tangan pemasok: tagihan 1.000.000 dibayar 1.200.000 (uang muka 200.000) + tagihan 300.000 belum dibayar → hutang
300.000 − uang muka 200.000 = 100.000 = saldo akhir rekening koran pemasok.

    python -m pytest backend/tests_mem/test_G5A_T6_posisi_bersih.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
HARI_INI = tanggal_buku()
MASK = "••••"
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g5a6_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, sesi, kepala_admin):
    from services import amendment_service
    from services import gl_service as gl
    await amendment_service.ensure_reasons()
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G5A6",
        "account_number": "556-000-0001", "holder_name": "PT Uji", "entity_id": KSC})
    assert r.status_code == 200, r.text
    G = _id("cus")
    await db.customers.insert_one({"id": G, "name": "Toko G5A6", "entity_id": KSC, "status": "active"})   # FIXTURE
    await db.bank_accounts.insert_one({"id": "rek_g5a6", "name": "Bank G5A6", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0,
                                       "created_at": "2000-01-01T00:00:00"})
    S = "sup_g5a6"
    await db.suppliers.insert_one({"id": S, "name": "Pemasok G5A6", "code": "SG5A6", "entity_id": KSC,
                                   "status": "active", "advance_balance": 0.0, "payment_term_code": "NET30"})
    for bid, total in (("vb_g5a6_1", 1_000_000), ("vb_g5a6_2", 300_000)):
        b = {"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "supplier_id": S, "supplier_name": "Pemasok G5A6",
             "status": "posted", "grand_total": float(total), "subtotal": float(total), "amount_paid": 0.0,
             "payments": [], "timeline": [], "po_id": None, "bill_date": HARI_INI, "due_date": HARI_INI,
             "created_at": now_iso()}                                                                  # FIXTURE
        await db.vendor_bills.insert_one(dict(b))
        assert await gl.post_vendor_bill(b)
    return {"h": kepala_admin, "G": G, "S": S}


def _so(cid: str, total: float) -> dict:
    return {"id": _id("so"), "number": f"SO-G5A6-{next(_n)}", "entity_id": KSC, "customer_id": cid,
            "customer_name": "Toko G5A6", "status": "confirmed", "grand_total": float(total), "ppn_amount": 0.0,
            "payments": [], "paid_total": 0, "payment_status": "unpaid", "payment_term_code": "DP30", "items": [],
            "created_at": now_iso()}


async def _kw(klien, h, cid, amount, **lain):
    r = await klien.post("/api/ar-receipts", headers=h, json={
        "customer_id": cid, "amount": amount, "method": "transfer", "entity_id": KSC,
        "reference_no": f"TRF-G5A6-{next(_n)}", **lain})
    assert r.status_code == 200, r.text


async def test_G5A_T6_U0_alur(klien, db, siap):
    from services import gl_service as gl
    G, h = siap["G"], siap["h"]
    so1, so2 = _so(G, 1_000_000), _so(G, 500_000)
    await db.sales_orders.insert_many([dict(so1), dict(so2)])                                         # FIXTURE
    await _kw(klien, h, G, 300_000, allocations=[{"order_id": so1["id"], "amount": 300_000}])
    await db.sales_orders.update_one({"id": so1["id"]}, {"$set": {"status": "shipped"}})              # FIXTURE kirim
    await gl.post_order_revenue_and_cogs(so1["id"])
    await _kw(klien, h, G, 400_000, allocations=[{"order_id": so1["id"], "amount": 400_000}])
    await _kw(klien, h, G, 200_000, jadikan_titipan=True)
    await _kw(klien, h, G, 0, use_deposit_amount=100_000, allocations=[{"order_id": so1["id"], "amount": 100_000}])
    await _kw(klien, h, G, 150_000, allocations=[{"order_id": so2["id"], "amount": 150_000}])
    r = await klien.post("/api/vendor-bills/vb_g5a6_1/pay", headers={**h, "Idempotency-Key": "g5a6-vb1"}, json={
        "amount": 1_200_000, "paid_at": HARI_INI, "bank_account_id": "rek_g5a6",
        "variance": {"kind": "ap_advance", "reason_code": "supplier_advance", "note": "uji G5-A T6"}})
    assert r.status_code == 200, r.text


async def test_G5A_T6_U1_posisi_bersih_pelanggan_sama_dengan_rekening_koran(klien, siap):
    r = await klien.get(f"/api/customers/{siap['G']}/net-position", headers=siap["h"], params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["single_entity"] is True and len(j["by_entity"]) == 1
    p = j["by_entity"][0]
    assert (p["piutang"], p["uang_muka_pesanan"], p["titipan"], p["saldo_kredit"], p["titipan_total"], p["bersih"]) == (
        200_000, 150_000, 100_000, 0, 250_000, -50_000), p
    assert p["kalimat"] == "Titipan pelanggan lebih besar Rp 50.000."
    rk = await klien.get(f"/api/customers/{siap['G']}/statement/combined", headers=siap["h"],
                         params={"entity_id": KSC, "from": HARI_INI, "to": HARI_INI})
    assert rk.json()["closing"] == {"piutang": 200_000, "titipan": 250_000, "bersih": -50_000}
    assert rk.json()["closing"]["bersih"] == p["bersih"]                          # invarian: kepala = rekening koran


async def test_G5A_T6_U2_semua_PT_baris_per_PT_tanpa_jumlah(klien, sesi, siap):
    hk = await sesi("admin@kainnusantara.id", entitas=KANDA)
    r = await klien.post("/api/bank-accounts", headers=hk, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G5A6 K",
        "account_number": "556-000-0002", "holder_name": "CV Uji", "entity_id": KANDA})
    assert r.status_code == 200, r.text
    r = await klien.post("/api/ar-receipts", headers=hk, json={
        "customer_id": siap["G"], "amount": 70_000, "method": "transfer", "entity_id": KANDA,
        "reference_no": "TRF-G5A6-K", "jadikan_titipan": True})
    assert r.status_code == 200, r.text
    semua = await sesi("admin@kainnusantara.id", entitas="all")
    j = (await klien.get(f"/api/customers/{siap['G']}/net-position", headers=semua)).json()
    assert j["single_entity"] is False and j["entity_id"] == "all"
    per = {x["entity_id"]: x["bersih"] for x in j["by_entity"]}
    assert per[KSC] == -50_000 and per[KANDA] == -70_000
    assert "bersih" not in j                                                       # tidak dijumlah lintas PT (N3)


async def test_G5A_T6_U3_tanpa_izin_kwitansi_komponen_titipan_tersamar(klien, akun, sesi, peran_tanpa_acuan,
                                                                        peran_manajer_kosong, siap):
    peran = await peran_tanpa_acuan({"payment_plan": ["view"]})
    j = (await klien.get(f"/api/customers/{siap['G']}/net-position", headers=await sesi(await akun(peran)),
                         params={"entity_id": KSC})).json()
    p = j["by_entity"][0]
    assert p["piutang"] == 200_000
    assert {p[k] for k in ("uang_muka_pesanan", "titipan", "saldo_kredit", "titipan_total", "bersih")} == {MASK}
    r = await klien.get(f"/api/customers/{siap['G']}/net-position", headers=await sesi(await akun(
        await peran_manajer_kosong())), params={"entity_id": KSC})
    assert r.status_code == 403, r.text


async def test_G5A_T6_U4_posisi_bersih_pemasok_sama_dengan_rekening_koran(klien, siap):
    r = await klien.get(f"/api/suppliers/{siap['S']}/net-position", headers=siap["h"], params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    p = r.json()["by_entity"][0]
    assert (p["hutang"], p["nota_debit"], p["uang_muka"], p["potongan"], p["bersih"]) == (
        300_000, 0, 200_000, 200_000, 100_000), p
    assert p["kalimat"] == "Kita masih harus membayar Rp 100.000."
    rk = await klien.get(f"/api/suppliers/{siap['S']}/statement", headers=siap["h"],
                         params={"entity_id": KSC, "from": HARI_INI, "to": HARI_INI})
    assert rk.json()["closing"]["bersih"] == p["bersih"]


async def test_G5A_T6_U5_satu_kartu_pemasok_menurut_jenis_vendor(klien, db, siap):
    r = await klien.get(f"/api/suppliers/{siap['S']}/360", headers=siap["h"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["vendor_kind"] == "produk"
    assert {"rekening_koran", "retur", "po_biaya", "penerimaan"} <= set(j["sections_allowed"])
    await db.suppliers.update_one({"id": siap["S"]}, {"$set": {"vendor_kind": "non_produk"}})          # FIXTURE jenis
    j = (await klien.get(f"/api/suppliers/{siap['S']}/360", headers=siap["h"])).json()
    assert j["vendor_kind"] == "non_produk"
    assert not ({"retur", "po_biaya", "penerimaan"} & set(j["sections_allowed"]))
    assert {"ringkasan", "tagihan", "pembayaran", "rekening_koran"} <= set(j["sections_allowed"])
