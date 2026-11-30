"""G5 perbaikan akhir — butir 2 (I-1 + M-3 tinjauan titipan): REKENING KORAN & POSISI BERSIH PEMASOK memakai pagar izin
G4-C (VB-1, M25) yang sama dengan `/suppliers/{id}/360` dan bagian tagihan kartu.

* PP3 (probe peninjau) — pelaku `vendor_bill.view` + `supplier.view` TANPA `vendor_biaya.view`/`expense_bill.view`: pemasok
  NON-PRODUK → `/360`, `/net-position`, `/statement`, `/statement.pdf` = 404 (tidak membuka nominal Hutang Biaya).
* PP4 (probe peninjau) — pemasok PRODUK, tagihan usaha 300.000 + tagihan biaya kampanye (`ap_ledger` biaya) 200.000:
  pelaku `vendor_bill.view` saja → kepala `/360` 300.000 = `/net-position` hutang 300.000 (bukan 500.000).
* M-3 — pemegang `expense_bill.view` + `vendor_biaya.view` (tanpa `vendor_bill.view`) melihat posisi bersih & rekening
  koran vendor non-produknya (200, Hutang Biaya 777.000) dan, di pemasok produk PP4, hanya tagihan biaya 200.000.
* Rekening koran per jenis: tanpa `expense_bill.view`, akun 2-1120/1-1420 tidak dibaca (baris Hutang Biaya tidak tampil).
* Tanpa keduanya (`supplier.view` saja) → 403.

    python -m pytest backend/tests_mem/test_G5F_2_izin_kartu_pemasok.py -n 0 -q -p no:cacheprovider
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
HARI_INI = tanggal_buku()
BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
         {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db, akun, sesi, peran_tanpa_acuan):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5F2")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir G5F2"})).json()["id"]
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-G5F2", "bill_date": HARI_INI, "due_date": HARI_INI,
        "lines": BARIS, "tax_mode": "ppn", "ppn_amount": 77000})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    await db.suppliers.insert_one({"id": "sup_g5f2", "code": "SUP-G5F2", "name": "Pabrik G5F2", "entity_id": KSC,
                                   "status": "active", "payment_term_code": "NET30"})
    for bid, total, extra in (("vb_g5f2_u", 300_000, {"bill_type": ""}),
                              ("vb_g5f2_b", 200_000, {"bill_type": "campaign_expense", "ap_ledger": "biaya"})):
        await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted",
                                          "supplier_id": "sup_g5f2", "supplier_name": "Pabrik G5F2",
                                          "grand_total": float(total), "amount_paid": 0.0, "payments": [], "po_id": "",
                                          "bill_date": HARI_INI, "created_at": now_iso(), **extra})
    hanya_usaha = await sesi(await akun(await peran_tanpa_acuan(
        {"vendor_bill": ["view"], "supplier": ["view"], "document": ["print"]}, label="Hanya Hutang Usaha G5F2")))
    hanya_biaya = await sesi(await akun(await peran_tanpa_acuan(
        {"expense_bill": ["view"], "vendor_biaya": ["view"], "supplier": ["view"]}, label="Keuangan Biaya G5F2")))
    tanpa = await sesi(await akun(await peran_tanpa_acuan({"supplier": ["view"]}, label="Pemasok Saja G5F2")))
    return {"vid": vid, "hanya_usaha": hanya_usaha, "hanya_biaya": hanya_biaya, "tanpa": tanpa}


async def _np(klien, h, sup):
    r = await klien.get(f"/api/suppliers/{sup}/net-position", headers=h)
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["by_entity"] if x["entity_id"] == KSC)


async def _rk(klien, h, sup):
    return await klien.get(f"/api/suppliers/{sup}/statement", headers=h,
                           params={"entity_id": KSC, "from": "2000-01-01", "to": HARI_INI})


async def test_G5F_2_PP3_non_produk_tertutup_bagi_tanpa_vendor_biaya(klien, siap):
    h = siap["hanya_usaha"]
    for url in (f"/api/suppliers/{siap['vid']}/360", f"/api/suppliers/{siap['vid']}/net-position"):
        r = await klien.get(url, headers=h)
        assert r.status_code == 404, (url, r.text)
    r = await _rk(klien, h, siap["vid"])
    assert r.status_code == 404, r.text
    r = await klien.get(f"/api/suppliers/{siap['vid']}/statement.pdf", headers=h,
                        params={"entity_id": KSC, "format": "html"})
    assert r.status_code == 404, r.text


async def test_G5F_2_PP4_posisi_bersih_tersaring_sama_dengan_kepala(klien, siap):
    h = siap["hanya_usaha"]
    r = await klien.get("/api/suppliers/sup_g5f2/360", headers=h)
    assert r.status_code == 200, r.text
    kepala = r.json()["payables"]["outstanding"]
    np = await _np(klien, h, "sup_g5f2")
    assert kepala == 300_000 and (np["hutang"], np["bill_count"]) == (300_000, 1), np


async def test_G5F_2_M3_keuangan_biaya_melihat_posisi_dan_rekening_koran_vendornya(klien, siap):
    h = siap["hanya_biaya"]
    np = await _np(klien, h, siap["vid"])
    assert (np["hutang"], np["bersih"]) == (777_000, 777_000), np
    r = await _rk(klien, h, siap["vid"])
    assert r.status_code == 200, r.text
    assert r.json()["closing"]["bersih"] == 777_000
    # pemasok produk: hanya tagihan biaya kampanye yang terlihat
    np = await _np(klien, h, "sup_g5f2")
    assert (np["hutang"], np["bill_count"]) == (200_000, 1), np
    # bagian rekening koran kartu terbuka bagi pemegang expense_bill.view
    r = await klien.get(f"/api/suppliers/{siap['vid']}/360", headers=h)
    assert r.status_code == 200 and "rekening_koran" in r.json()["sections_allowed"], r.text


async def test_G5F_2_rekening_koran_per_jenis_hutang_terlihat(siap):
    from services import party_statement_service as pss
    usaha = await pss.rekening_pemasok(siap["vid"], KSC, "2000-01-01", HARI_INI, terlihat=("usaha",))
    assert usaha["rows"] == [] and usaha["closing"]["hutang"] == 0
    biaya = await pss.rekening_pemasok(siap["vid"], KSC, "2000-01-01", HARI_INI, terlihat=("biaya",))
    assert biaya["closing"]["hutang"] == 777_000


async def test_G5F_2_tanpa_izin_jenis_hutang_403(klien, siap):
    for url in ("/api/suppliers/sup_g5f2/net-position", "/api/suppliers/sup_g5f2/statement"):
        r = await klien.get(url, headers=siap["tanpa"], params={"entity_id": KSC} if "statement" in url else None)
        assert r.status_code == 403, (url, r.text)
        assert "rekening koran pemasok" in r.json()["detail"]
