"""G5-A putaran perbaikan 2 — pagar catat ganda diperluas (keputusan lead; probe Q4, Q5, Q6).

  V1 (Q6) Kwitansi BIASA (bukan "Terima titipan") untuk pelanggan dengan Lapor titipan menunggu yang cocok (nominal &
          tanggal) → 409 berarah; dulu lolos dan laporan masih bisa diterima → uang yang sama tercatat dua kali. Kwitansi
          tunai (uang lain secara fisik) tidak tertahan. Sesudah laporan diterima, kwitansi itu boleh (uang lain yang sah).
  V2 (Q4) Urutan terbalik: kwitansi dari mutasi dulu, lalu Lapor titipan yang cocok diterima biasa → 409 berarah (dulu
          200 → titipan 400.000 dari uang 200.000). Jalan keluar bila uangnya memang lain: Terima laporan BERSAMA
          mutasinya sendiri → 200.
  V3 (Q5) Pesan pagar menuntun "Terima laporan itu dulu bila uangnya sah" — bukan "Tolak bila bukan" (dua transfer sah
          bernominal sama: laporan yang sah dulu ditolak).

    python -m pytest backend/tests_mem/test_G5A_R2_pagar_diperluas.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
PDF = b"%PDF-1.4\n" + b"0" * 2048
_n = itertools.count(1)


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g5r2p"))
    yield
    mp.undo()


def _id(awal: str) -> str:
    return f"{awal}_g5r2p_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G5R2P",
        "account_number": "568-000-0001", "holder_name": "PT Kain Suka Cita", "entity_id": KSC})
    assert r.status_code == 200, r.text
    await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "pembayaran.sales_terima_tunai", "value": "titipan", "scope_type": "entity", "scope_id": KSC,
        "reason": "uji G5-A R2"}]})
    fin, sls = await akun("finance"), await akun("sales")
    return {"T": r.json()["id"], "fin": fin, "sls": sls, "h_fin": await sesi(fin), "h_sls": await sesi(sls)}


async def _pelanggan(db, siap) -> str:
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": f"Toko G5R2P {P[-4:]}", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": siap["sls"]["id"]})                            # FIXTURE
    return P


async def _lapor(klien, siap, P, amount) -> dict:
    r = await klien.post(f"/api/customers/{P}/payment-reports", headers=siap["h_sls"], json={
        "amount": amount, "transfer_date": now_iso()[:10], "account_id": siap["T"], "method": "transfer",
        "reference_no": f"TRF-G5R2P-{next(_n)}", "note": "titip"})
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=siap["h_sls"],
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return rep


async def _mutasi(db, siap, nominal: float) -> dict:
    from services import bank_recon_service as brs
    res = await brs.import_lines(siap["T"], KSC, [{"stmt_date": now_iso()[:10], "amount": nominal, "direction": "in",
                                                  "description": f"TRF G5R2P {next(_n)}", "ref": "",
                                                  "external_id": _id("ext")}], "uji G5-A R2")
    assert res["imported"] == 1, res
    return await db.bank_statement_lines.find_one({"import_batch": res["import_batch"]}, {"_id": 0})


def _biasa(siap, P, amount, method="transfer"):
    return {"customer_id": P, "amount": amount, "method": method, "entity_id": KSC, "receipt_date": now_iso()[:10],
            "reference_no": f"TRF-G5R2P-{next(_n)}", **({"account_id": siap["T"]} if method != "cash" else {}),
            "variance": {"kind": "deposit", "reason_code": "customer_overtransfer", "note": "uji"}}


async def test_G5A_R2_V1_kwitansi_biasa_ditahan_lapor_titipan_menunggu(klien, db, siap):
    from services import customer_deposit_service as cds
    P = await _pelanggan(db, siap)
    rep = await _lapor(klien, siap, P, 250_000)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_biasa(siap, P, 250_000))
    assert r.status_code == 409, r.text
    assert rep["number"] in r.text and "Terima laporan itu dulu bila uangnya sah" in r.text
    r = await klien.post("/api/ar-receipts", headers=siap["h_sls"], json=_biasa(siap, P, 250_000, "cash"))
    assert r.status_code == 200, r.text                                   # tunai: uang lain secara fisik
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 200, r.text
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_biasa(siap, P, 250_000))
    assert r.status_code == 200, r.text                                   # laporan sudah diputus: uang lain yang sah
    assert (await cds.rincian(P, KSC))["saldo"] == 750_000


async def test_G5A_R2_V2_terima_lapor_titipan_ditahan_kwitansi_dari_mutasi_yang_cocok(klien, db, siap):
    from services import customer_deposit_service as cds
    P = await _pelanggan(db, siap)
    ln = await _mutasi(db, siap, 200_000)
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/receipt", headers=siap["h_fin"], json={
        "customer_id": P, "amount": 200_000, "method": "transfer", "reference_no": f"TRF-M-{next(_n)}"})
    assert r.status_code == 200, r.text
    nomor = r.json()["receipt"]["number"]
    rep = await _lapor(klien, siap, P, 200_000)
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 409, r.text
    assert nomor in r.text and "mutasi" in r.text
    assert (await db.payment_reports.find_one({"id": rep["id"]}, {"_id": 0}))["status"] == "menunggu"
    assert (await cds.rincian(P, KSC))["saldo"] == 200_000                # dulu 400.000
    ln2 = await _mutasi(db, siap, 200_000)                                # uang laporan = mutasi lain → bersama mutasinya
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln2['id']}/receipt", headers=siap["h_fin"], json={
        "customer_id": P, "amount": 200_000, "method": "transfer", "payment_report_id": rep["id"]})
    assert r.status_code == 200, r.text
    assert (await cds.rincian(P, KSC))["saldo"] == 400_000


async def test_G5A_R2_V3_pesan_menuntun_terima_laporan_sah_dulu(klien, db, siap):
    P = await _pelanggan(db, siap)
    rep = await _lapor(klien, siap, P, 300_000)
    ln = await _mutasi(db, siap, 300_000)
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/receipt", headers=siap["h_fin"], json={
        "customer_id": P, "amount": 300_000, "method": "transfer", "reference_no": f"TRF-M-{next(_n)}"})
    assert r.status_code == 409, r.text
    assert rep["number"] in r.text and "Terima laporan itu dulu bila uangnya sah" in r.text
    assert "Tolak bila bukan" not in r.text
