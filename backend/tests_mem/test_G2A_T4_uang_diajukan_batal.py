"""G2-A T4 (10-DP-06, keputusan pemilik M4) — uang tidak diterima biasa untuk pesanan yang sedang diajukan batal.

Rencana `docs/superpowers/plans/2026-11-29-g2-a-instruksi-bayar.md` Task 4. Selama `cancel_request.status == "pending"`
(aksi batal atau tutup sisa): satu pagar uang `so_cancel_service.pagar_uang` di `ar_receipt_service.pagar_lapor_bayar`
dan `_pagar_lapor_bayar` (SEMUA pelaku: Finance, tunai baru, mutasi) → 409; Terima laporan bayar → 409 (laporan tetap
`menunggu`); kwitansi otomatis dari mutasi (F1) → kartu `diajukan_batal`. Membuat laporan bayar dan menolaknya tetap
boleh; eksekusi batal/tutup sisa sendiri (uang muka → titipan) tidak lewat pagar.

Persiapan (alur API): rekening transfer A (tampil di dokumen) + kas K; pengaturan `sales.cancel_approval_when = selalu`
untuk PT uji (setiap pembatalan oleh sales menjadi permintaan menunggu); pesanan CBD 100 m × Rp10.000 lewat API + "Periksa
& lepas"; sales pemilik (FIXTURE `sales_id`) mengajukan batal → 202. Pelanggan baru per pesanan, produk, gudang, roll =
FIXTURE; mutasi lewat `bank_recon_service.import_lines`.

Hitung tangan: tagihan CBD Rp1.000.000 = harapan mutasi Rp1.000.000 (cocok sempurna bila tidak ditahan).
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
TGL = "2026-11-28"
PDF = b"%PDF-1.4\n" + b"0" * 2048
TANPA_PPN = {"tax_override": "non_ppn", "tax_override_reason": "uji G2A T4 tanpa PPN"}
KATA = "sedang diajukan"
_n = itertools.count(1)


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g2a_t4"))
    yield
    mp.undo()


def _id(awal: str) -> str:
    return f"{awal}_g2a4_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    from services import config_resolver as resolver
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G2A T4",
        "account_number": "444-555-0004", "holder_name": "PT Kain Suka Cita", "show_on_documents": True,
        "entity_id": KSC})
    assert r.status_code == 200, r.text
    A = r.json()["id"]
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "cash", "name": "Kas G2A T4", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["cash"], "default_receiving_methods": ["cash"], "entity_id": KSC})
    assert r.status_code == 200, r.text
    prd, wid = _id("prd"), _id("wh")
    await db.products.insert_one({"id": prd, "sku": "G2A4-KAIN", "name": "Kain G2A T4", "price": 10000,
                                  "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji"})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang G2A T4", "entity_id": KSC, "city": "Bandung"})
    await resolver.set_value("sales.cancel_approval_when", "selalu", scope_type="entity", scope_id=KSC, actor="uji",
                             reason="uji G2A T4 — setiap pembatalan menjadi permintaan")
    sales, sa, fin = await akun("sales"), await akun("sales_admin"), await akun("finance")
    return {"h": kepala_admin, "A": A, "prd": prd, "wid": wid, "sales": sales, "fin": fin,
            "h_sales": await sesi(sales), "h_sa": await sesi(sa), "h_fin": await sesi(fin)}


async def _so(db, oid: str) -> dict:
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})


async def _pesan(klien, db, siap, pel: tuple = ()) -> dict:
    """Pesanan CBD untuk pelanggan baru (atau pelanggan `pel` = (id, alamat)) → `approved` + `pay_hold` + kode bayar."""
    cus, adr = pel or (_id("cus"), _id("adr"))
    if not pel:
        await db.customers.insert_one({"id": cus, "name": "Toko G2A T4", "entity_id": KSC, "status": "active",
                                       "addresses": [{"id": adr, "label": "Utama", "city": "Bandung",
                                                      "address": "Jl. Uji 4", "recipient_name": "Bu Uji",
                                                      "phone": "081200000004"}]})
    await db.inventory_rolls.insert_one({
        "id": _id("roll"), "roll_no": f"R-G2A4-{next(_n)}", "product_id": siap["prd"], "owner_entity_id": KSC,
        "warehouse_id": siap["wid"], "status": "available", "active_movement": None, "length_remaining": 100.0,
        "lot": "L-G2A4", "created_at": now_iso()})
    r = await klien.post("/api/sales-orders", headers=siap["h"], json={
        "customer_id": cus, "shipping_address_id": adr, "entity_id": KSC, "payment_term_code": "CBD",
        "payment_method_code": "transfer", "receiving_account_id": siap["A"],
        "items": [{"product_id": siap["prd"], "quantity": 100, "unit": "meter"}], **TANPA_PPN})
    assert r.status_code == 200, r.text
    so = r.json()
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"sales_id": siap["sales"]["id"]}})   # FIXTURE
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=siap["h"], json={"note": "uji"})
    assert r.status_code == 200, r.text
    cur = await _so(db, so["id"])
    assert cur["status"] == "approved" and cur["pay_hold"], cur.get("status")
    return cur


async def _ajukan_batal(klien, siap, so) -> dict:
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=siap["h_sales"],
                         json={"reason": "Pelanggan ingin membatalkan"})
    assert r.status_code == 202, r.text
    return r.json()["request"]


async def _tolak_batal(klien, siap, so):
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel-request/decision", headers=siap["h_fin"],
                         json={"decision": "reject", "note": "Pelanggan jadi mengambil barangnya"})
    assert r.status_code == 200, r.text


def _isi_kwitansi(siap, so, jumlah=1_000_000.0, *, alokasi=True, **lain) -> dict:
    body = {"customer_id": so["customer_id"], "amount": jumlah, "method": "transfer", "entity_id": KSC,
            "account_id": siap["A"], "reference_no": f"TRF-G2A4-{next(_n)}", **lain}
    if alokasi:
        body["allocations"] = [{"order_id": so["id"], "amount": jumlah}]
    return body


def _teks(r) -> str:
    d = r.json().get("detail")
    return d if isinstance(d, str) else str(d)


async def _jejak_uang(db, so) -> tuple:
    return (await db.ar_receipts.count_documents({"allocations.order_id": so["id"]}),
            await db.cash_transactions.count_documents({}), (await _so(db, so["id"])).get("paid_total") or 0)


async def test_G2A_T4_U1_kwitansi_finance_ke_pesanan_diajukan_batal_409(klien, db, siap):
    so = await _pesan(klien, db, siap)
    await _ajukan_batal(klien, siap, so)
    sebelum = await _jejak_uang(db, so)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_isi_kwitansi(siap, so))
    assert r.status_code == 409, r.text
    assert so["number"] in _teks(r) and KATA in _teks(r) and "pembatalan" in _teks(r), _teks(r)
    assert await _jejak_uang(db, so) == sebelum, "tanpa kwitansi, kas, maupun pembayaran"
    await _tolak_batal(klien, siap, so)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_isi_kwitansi(siap, so))
    assert r.status_code == 200, r.text


async def test_G2A_T4_U2_kwitansi_fifo_melewati_pesanan_diajukan_batal(klien, db, siap):
    """Perbaikan putaran 1 (I-2, keputusan lead): kwitansi tanpa alokasi (FIFO) tidak ditolak utuh — pesanan yang
    sedang diajukan batal dikeluarkan dari FIFO (pra-periksa dan efek), uang menjadi titipan pelanggan (satu-satunya
    pesanan terbuka). Hitung: titipan naik Rp1.000.000, pesanan tetap terbayar 0."""
    so = await _pesan(klien, db, siap)
    await _ajukan_batal(klien, siap, so)
    awal = round(float((await db.customers.find_one({"id": so["customer_id"]}, {"_id": 0}) or {})
                       .get("deposit_balance") or 0), 2)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_isi_kwitansi(siap, so, alokasi=False))
    assert r.status_code == 200, r.text
    kw = r.json()
    assert [a for a in kw.get("allocations") or [] if a.get("order_id") == so["id"]] == [], kw.get("allocations")
    assert round(float(kw["unapplied_amount"]), 2) == 1_000_000, kw
    assert (await _so(db, so["id"])).get("paid_total") in (0, 0.0, None)
    akhir = (await db.customers.find_one({"id": so["customer_id"]}, {"_id": 0}) or {}).get("deposit_balance") or 0
    assert round(float(akhir), 2) == round(awal + 1_000_000, 2)


async def test_G2A_T4_U2b_kwitansi_fifo_mengalir_ke_pesanan_berikutnya(klien, db, siap):
    """Pesanan lama diajukan batal + pesanan baru pelanggan yang sama → FIFO melewati yang lama, melunasi yang baru."""
    lama = await _pesan(klien, db, siap)
    await _ajukan_batal(klien, siap, lama)
    baru = await _pesan(klien, db, siap, pel=(lama["customer_id"], lama["shipping_address_id"]))
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_isi_kwitansi(siap, baru, alokasi=False))
    assert r.status_code == 200, r.text
    assert [a["order_id"] for a in r.json()["allocations"]] == [baru["id"]], r.json()["allocations"]
    assert (await _so(db, baru["id"]))["paid_total"] == 1_000_000
    assert (await _so(db, lama["id"])).get("paid_total") in (0, 0.0, None)


async def test_G2A_T4_U3_terima_laporan_ditolak_sampai_diputus(klien, db, siap):
    so = await _pesan(klien, db, siap)
    r = await klien.post(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["h_sa"], json={
        "amount": 1_000_000, "transfer_date": TGL, "account_id": siap["A"], "method": "transfer",
        "reference_no": f"TRF-G2A4-{next(_n)}", "note": "uji"})
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=siap["h_sa"],
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    await _ajukan_batal(klien, siap, so)
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 409 and KATA in _teks(r), r.text
    lap = await db.payment_reports.find_one({"id": rep["id"]}, {"_id": 0})
    assert lap["status"] == "menunggu" and await db.ar_receipts.count_documents({"payment_report_id": rep["id"]}) == 0
    await _tolak_batal(klien, siap, so)
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 200, r.text


async def test_G2A_T4_U4_mutasi_berkode_jadi_kartu_diajukan_batal(klien, db, siap):
    from services import bank_recon_service as brs
    from services.bank_auto_receipt_service import KODE_KARTU, nilai_baris
    so = await _pesan(klien, db, siap)
    kode = (await db.payment_codes.find_one({"order_id": so["id"]}, {"_id": 0}))["code"]
    req = await _ajukan_batal(klien, siap, so)
    eid = _id("ext")
    res = await brs.import_lines(siap["A"], "", [{"stmt_date": TGL, "amount": 1_000_000, "direction": "in",
                                                 "description": f"TRF {kode}", "ref": "", "external_id": eid}],
                                 "uji G2A T4")
    assert res["imported"] == 1, res
    line = await db.bank_statement_lines.find_one({"external_id": eid}, {"_id": 0})
    h = await nilai_baris(line)
    assert (h["keputusan"], h["alasan_kode"]) == ("kartu", "diajukan_batal") and "diajukan_batal" in KODE_KARTU, h
    assert so["number"] in h["alasan"] and KATA in h["alasan"], h
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel-request/withdraw", headers=siap["h_sales"])
    assert r.status_code == 200, r.text
    h = await nilai_baris(await db.bank_statement_lines.find_one({"external_id": eid}, {"_id": 0}))
    assert h["keputusan"] == "C" and h["harapan"] == 1_000_000, (h, req["id"])


async def test_G2A_T4_U5_tunai_baru_tetap_ditahan(klien, db, siap):
    so = await _pesan(klien, db, siap)
    await _ajukan_batal(klien, siap, so)
    body = _isi_kwitansi(siap, so, method="cash", mismatch_note="Pelanggan bayar tunai di toko")
    body.pop("account_id")
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=body)
    assert r.status_code == 409 and so["number"] in _teks(r), r.text


async def test_G2A_T4_U6_pagar_tunggal_berlaku_untuk_pemutus_lapor_bayar(db, siap, klien):
    from fastapi import HTTPException
    from services import ar_receipt_service as ars
    so = await _pesan(klien, db, siap)
    await _ajukan_batal(klien, siap, so)
    fin = await db.users.find_one({"id": siap["fin"]["id"]}, {"_id": 0})
    with pytest.raises(HTTPException) as e:
        await ars.pagar_lapor_bayar(fin, [so["id"]])
    assert e.value.status_code == 409 and KATA in str(e.value.detail)


async def test_G2A_T4_U7_saldo_retur_pengganti_tetap_ditahan(klien, db, siap):
    """Perbaikan putaran 1 (M-5): pengecualian B3 saldo retur pesanan pengganti (R18-a) tidak lagi menelan 409
    "sedang diajukan batal" — saldo kredit tidak diterapkan ke pesanan itu."""
    from fastapi import HTTPException
    from services import store_credit_service as scs
    so = await _pesan(klien, db, siap)
    await _ajukan_batal(klien, siap, so)
    await scs.issue(customer_id=so["customer_id"], entity_id=KSC, amount=500_000, ref_type="uji_g2a",
                    ref_id=_id("ret"), note="FIXTURE saldo retur")
    with pytest.raises(HTTPException) as e:
        await scs.redeem(customer_id=so["customer_id"], entity_id=KSC, amount=500_000,
                         allocations=[{"order_id": so["id"], "amount": 500_000}], note="uji",
                         actor={"id": "", "name": "Sistem", "role": "system"}, sumber=scs.SUMBER_RETUR_PENGGANTI)
    assert e.value.status_code == 409 and KATA in str(e.value.detail), e.value.detail
    assert (await _so(db, so["id"])).get("paid_total") in (0, 0.0, None)
