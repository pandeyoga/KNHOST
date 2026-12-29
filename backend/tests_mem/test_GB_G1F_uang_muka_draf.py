"""G1-F (AC-01) — semua roll dilepas: uang muka pesanan tetap tampil dan cek buku pembantu tetap cocok.

Hitung tangan: pesanan 1.000.000, uang muka 400.000 (Dr Bank / Cr Uang Muka Pelanggan). Rollnya dilepas → pesanan Pending (PP-28, A15; dulu
kembali ke draf). Pesanan draf lama tetap dihitung sama.
Akun uang muka 400.000 = Laporan Uang Muka 400.000 = posisi kartu pelanggan 400.000 (dulu laporan 0, selisih 400.000).
Pesanan dibatalkan sesudahnya: uangnya pindah ke titipan, tidak dihitung dua kali.
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
LEPAS = {"roll_ids": [], "reason": "toko menunda pesanannya"}


def _id(a):
    return f"{a}_g1fa_{uuid.uuid4().hex[:8]}"


@pytest.fixture
async def dp(klien, db, kepala_admin):
    h = {**kepala_admin, "X-Entity-Id": KSC}
    r = await klien.post("/api/bank-accounts", headers=h, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": _id("BCA"),
        "account_number": uuid.uuid4().hex[:10], "holder_name": "PT Uji", "entity_id": KSC})
    assert r.status_code == 200, r.text
    c, so = _id("cus"), _id("so")
    await db.customers.insert_one({"id": c, "name": "Toko AC01", "entity_id": KSC, "status": "active"})
    await db.sales_orders.insert_one({
        "id": so, "number": f"SO-{so[-6:]}", "entity_id": KSC, "customer_id": c, "customer_name": "Toko AC01",
        "status": "reserved", "items": [{"product_id": "p_g1fa", "quantity": 10, "base_quantity": 10, "unit": "meter"}],
        "allocations": [{"id": _id("al"), "product_id": "p_g1fa", "quantity": 10, "warehouse_id": "wh_g1fa"}], "grand_total": 1_000_000.0, "total_amount": 1_000_000.0,
        "ppn_amount": 0.0, "paid_total": 0.0, "payments": [], "payment_status": "pending", "created_at": now_iso()})
    r = await klien.post("/api/ar-receipts", headers=h, json={
        "customer_id": c, "amount": 400_000, "method": "transfer", "entity_id": KSC, "reference_no": _id("TRF"),
        "allocations": [{"order_id": so, "amount": 400_000}]})
    assert r.status_code == 200, r.text
    return {"h": h, "c": c, "so": so}


async def _angka(dp):
    from services import advance_report_service as ars, party_statement_service as pss, subledger_check_service as scs
    from services.book_date import tanggal_buku
    lap = [r for r in (await ars.advance_report(KSC))["rows"] if r["customer_id"] == dp["c"]]
    pos = (await pss.posisi_pelanggan(dp["c"], [KSC], boleh_titipan=True))["by_entity"][0]
    buku = (await scs._pembantu(KSC, tanggal_buku()))["titipan"].get(dp["c"], 0) / 100
    return (sum(r["total"] for r in lap), pos["titipan_total"], buku), lap


async def test_AC01_uang_muka_tetap_tampil_sesudah_reservasi_dilepas(klien, db, dp):
    assert (await _angka(dp))[0] == (400_000, 400_000, 400_000)
    r = await klien.post(f"/api/sales-orders/{dp['so']}/items/semua/release-rolls", headers=dp["h"], json=LEPAS)
    assert r.status_code == 200 and r.json()["status"] == "waiting_stock", r.text
    for status in ("waiting_stock", "draft"):   # sekarang, dan pesanan yang dilepas sebelum PP-28
        await db.sales_orders.update_one({"id": dp["so"]}, {"$set": {"status": status}})
        angka, lap = await _angka(dp)
        assert angka == (400_000, 400_000, 400_000)
        assert lap[0]["orders"][0]["status"] == status


async def test_AC01_batal_sesudah_dilepas_tidak_dihitung_dua_kali(klien, db, dp):
    h = dp["h"]
    assert (await klien.post(f"/api/sales-orders/{dp['so']}/items/semua/release-rolls", headers=h, json=LEPAS)).status_code == 200
    r = await klien.post(f"/api/sales-orders/{dp['so']}/cancel", headers=h,
                         json={"reason": "Pelanggan membatalkan pesanan ini"})
    assert r.status_code == 200, r.text
    angka, lap = await _angka(dp)
    assert angka == (400_000, 400_000, 400_000)
    assert lap[0]["orders"] == [] and lap[0]["deposit_balance"] == 400_000
