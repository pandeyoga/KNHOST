"""G5-A putaran perbaikan 1 — T2 I-2 (keputusan lead): pagar catat ganda Lapor titipan × kwitansi dari mutasi bank.

Dulu: sales mengajukan "Lapor titipan" (transfer Rp 200.000) dan Finance — melihat mutasi bank yang sama di Rekonsiliasi —
mencatat "kwitansi dari mutasi" untuk pelanggan itu. Pagar `laporan_tertunda` hanya mengenal laporan BERPESANAN, jadi
kwitansi lahir, lalu laporan titipan masih bisa diterima → uang yang sama tercatat dua kali (titipan 400.000). Dan laporan
titipan tidak bisa diterima bersama mutasi (`_laporan_untuk_mutasi` → 404 "Order tidak ditemukan").

Kini:
  U1  kwitansi dari mutasi (tanpa laporan) untuk pelanggan yang punya Lapor titipan menunggu ber-nominal sama (selisih
      < `bank.kwitansi_otomatis_selisih_rp`) dan bertanggal transfer di jendela `bank.date_window_days` dari tanggal
      mutasi → 409 berarah (R2: "Ada Lapor titipan … Terima laporan itu dulu bila uangnya sah …"); laporan di luar
      jendela tidak menahan.
  U2  "Terima laporan ini dengan mutasi ini" (jalur F1 B) untuk laporan titipan → kwitansi titipan (seluruhnya titipan
      PT laporan) bersumber mutasi, tertaut, terverifikasi bank (titipan langsung SIAP pakai), laporan `diterima`; bukti
      lampiran tidak wajib (mutasi = bukti); alokasi pesanan di isian → 400; laporan PT/rekening lain → 409 seperti
      laporan berpesanan.
  U3  "Terima titipan" manual non-tunai (`jadikan_titipan`) saat Lapor titipan yang cocok menunggu → 409 berarah yang
      sama (uang yang sama tidak dicatat dua kali lewat kartu pelanggan).

    python -m pytest backend/tests_mem/test_G5A_R1_T2_catat_ganda.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid
from datetime import date, timedelta

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g5r1g_{uuid.uuid4().hex[:8]}"


def _hari(geser: int = 0) -> str:
    return (date.fromisoformat(now_iso()[:10]) + timedelta(days=geser)).isoformat()


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G5R1G",
        "account_number": "564-000-0001", "holder_name": "PT Kain Suka Cita", "entity_id": KSC})
    assert r.status_code == 200, r.text
    fin, sls = await akun("finance"), await akun("sales")
    return {"T": r.json()["id"], "fin": fin, "sls": sls, "h_fin": await sesi(fin), "h_sls": await sesi(sls)}


async def _pelanggan(db, siap) -> str:
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": f"Toko G5R1G {P[-4:]}", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": siap["sls"]["id"]})                            # FIXTURE
    return P


async def _lapor(klien, siap, P, amount, tanggal) -> dict:
    r = await klien.post(f"/api/customers/{P}/payment-reports", headers=siap["h_sls"], json={
        "amount": amount, "transfer_date": tanggal, "account_id": siap["T"], "method": "transfer",
        "reference_no": f"TRF-G5R1G-{next(_n)}", "note": "titip"})
    assert r.status_code == 200, r.text
    return r.json()


async def _mutasi(db, siap, nominal: float, tanggal: str) -> dict:
    from services import bank_recon_service as brs
    res = await brs.import_lines(siap["T"], KSC, [{"stmt_date": tanggal, "amount": nominal, "direction": "in",
                                                  "description": f"TRF TOKO G5R1G {next(_n)}", "ref": "",
                                                  "external_id": _id("ext")}], "uji G5-A R1")
    assert res["imported"] == 1, res
    return await db.bank_statement_lines.find_one({"import_batch": res["import_batch"]}, {"_id": 0})


async def test_G5A_R1_T2_U1_kwitansi_dari_mutasi_ditahan_lapor_titipan_menunggu(klien, db, siap):
    P = await _pelanggan(db, siap)
    rep = await _lapor(klien, siap, P, 200_000, _hari(-1))
    ln = await _mutasi(db, siap, 200_000, _hari())
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/receipt", headers=siap["h_fin"], json={
        "customer_id": P, "amount": 200_000, "method": "transfer", "reference_no": f"TRF-M-{next(_n)}"})
    assert r.status_code == 409, r.text
    assert f"Ada Lapor titipan {rep['number']} yang menunggu" in r.text and "Terima laporan itu dulu" in r.text
    assert not await db.ar_receipts.find_one({"customer_id": P}, {"_id": 1})
    # laporan bertanggal di luar jendela `bank.date_window_days` (bawaan 3 hari) tidak menahan
    Q = await _pelanggan(db, siap)
    await _lapor(klien, siap, Q, 90_000, _hari(-10))
    ln2 = await _mutasi(db, siap, 90_000, _hari())
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln2['id']}/receipt", headers=siap["h_fin"], json={
        "customer_id": Q, "amount": 90_000, "method": "transfer", "reference_no": f"TRF-M-{next(_n)}"})
    assert r.status_code == 200, r.text


async def test_G5A_R1_T2_U2_lapor_titipan_diterima_bersama_mutasi(klien, db, siap):
    from services import customer_deposit_service as cds
    P = await _pelanggan(db, siap)
    rep = await _lapor(klien, siap, P, 150_000, _hari())
    ln = await _mutasi(db, siap, 150_000, _hari())
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/receipt", headers=siap["h_fin"], json={
        "customer_id": P, "amount": 150_000, "method": "transfer", "payment_report_id": rep["id"],
        "allocations": [{"order_id": "so_lain", "amount": 150_000}]})
    assert r.status_code == 400, r.text                                              # kwitansi mengikuti laporan
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/receipt", headers=siap["h_fin"], json={
        "customer_id": P, "amount": 150_000, "method": "transfer", "payment_report_id": rep["id"]})
    assert r.status_code == 200, r.text
    rc = r.json()["receipt"]
    assert rc["jadikan_titipan"] is True and rc["allocations"] == [] and rc["bank_line_id"] == ln["id"]
    assert rc["payment_report_id"] == rep["id"] and rc["bank_verified"] is True
    doc = await db.payment_reports.find_one({"id": rep["id"]}, {"_id": 0})
    assert doc["status"] == "diterima" and doc["receipt_id"] == rc["id"]
    assert (await db.bank_statement_lines.find_one({"id": ln["id"]}, {"_id": 0}))["status"] == "matched"
    r = await cds.rincian(P, KSC)
    assert (r["saldo"], r["siap"], r["menunggu"]) == (150_000, 150_000, 0)


async def test_G5A_R1_T2_U3_terima_titipan_manual_ditahan_lapor_titipan_menunggu(klien, db, siap):
    P = await _pelanggan(db, siap)
    rep = await _lapor(klien, siap, P, 75_000, _hari())
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json={
        "customer_id": P, "amount": 75_000, "method": "transfer", "entity_id": KSC, "jadikan_titipan": True,
        "account_id": siap["T"], "reference_no": f"TRF-G5R1G-{next(_n)}"})
    assert r.status_code == 409, r.text
    assert f"Ada Lapor titipan {rep['number']} yang menunggu" in r.text and "Terima laporan itu dulu" in r.text
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json={
        "customer_id": P, "amount": 60_000, "method": "transfer", "entity_id": KSC, "jadikan_titipan": True,
        "account_id": siap["T"], "reference_no": f"TRF-G5R1G-{next(_n)}"})
    assert r.status_code == 200, r.text                                              # nominal lain: bukan uang yang sama
