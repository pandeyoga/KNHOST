"""G5-A putaran perbaikan 2 — butir murah (tinjauan ulang R1).

  N1  Layar "Lapor titipan menunggu — mungkin uang mutasi ini" (form kwitansi dari mutasi) mencocokkan laporan dengan
      ATURAN SERVER (toleransi `bank.kwitansi_otomatis_selisih_rp` + jendela `bank.date_window_days`, aturan yang sama
      dengan pagar catat ganda), bukan Rp 1 tertanam: `GET /customers/{id}/payment-reports?cocok_nominal=&cocok_tanggal=`
      → `cocok_ids`. Hitung tangan: toleransi PT 5.000, laporan 200.000 bertanggal hari ini → mutasi 197.000 hari ini cocok;
      190.000 tidak; 197.000 sepuluh hari lagi tidak (jendela bawaan 3 hari).
  N2  `PATCH /customers/{id}` ganti PT pemilik menulis jejak audit KHUSUS `titipan_pindah_pemilik` beserta nominal titipan
      lama yang dipindah ke buku PT lama (dulu hanya `customer_updated` umum).

    python -m pytest backend/tests_mem/test_G5A_R2_murah.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid
from datetime import date, timedelta

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

A, B = "ent_ksc", "ent_kanda"
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g5r2m_{uuid.uuid4().hex[:8]}"


async def _setel(klien, h, key, value):
    r = await klien.put("/api/config/values", headers=h, json={"items": [{
        "key": key, "value": value, "scope_type": "entity", "scope_id": A, "reason": "uji G5-A R2"}]})
    assert r.status_code == 200, r.text


async def test_G5A_R2_N1_cocok_laporan_titipan_memakai_aturan_server(klien, db, kepala_admin, akun, sesi):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G5R2M",
        "account_number": "569-000-0001", "holder_name": "PT Kain Suka Cita", "entity_id": A})
    assert r.status_code == 200, r.text
    T = r.json()["id"]
    fin, sls = await akun("finance"), await akun("sales")
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": "Toko G5R2M", "entity_id": A, "status": "active",
                                   "assigned_sales_id": sls["id"]})                                     # FIXTURE
    hari = now_iso()[:10]
    r = await klien.post(f"/api/customers/{P}/payment-reports", headers=await sesi(sls), json={
        "amount": 200_000, "transfer_date": hari, "account_id": T, "method": "transfer",
        "reference_no": f"TRF-G5R2M-{next(_n)}"})
    assert r.status_code == 200, r.text
    rep = r.json()
    h_fin = await sesi(fin)
    await _setel(klien, kepala_admin, "bank.kwitansi_otomatis_selisih_rp", 5000)
    try:
        async def cocok(nominal, tanggal):
            r = await klien.get(f"/api/customers/{P}/payment-reports", headers=h_fin,
                                params={"cocok_nominal": nominal, "cocok_tanggal": tanggal})
            assert r.status_code == 200, r.text
            return r.json()["cocok_ids"]
        lain = (date.fromisoformat(hari) + timedelta(days=10)).isoformat()
        assert await cocok(197_000, hari) == [rep["id"]]
        assert await cocok(190_000, hari) == []
        assert await cocok(197_000, lain) == []
    finally:
        await _setel(klien, kepala_admin, "bank.kwitansi_otomatis_selisih_rp", 1)


async def test_G5A_R2_N2_ganti_PT_pemilik_audit_khusus(klien, db, akun, sesi):
    hA = await sesi("admin@kainnusantara.id", entitas=A)
    L = _id("cus")
    await db.customers.insert_one({"id": L, "name": "Toko G5R2M L", "entity_id": A, "status": "active",
                                   "deposit_balance": 300_000.0})                                     # FIXTURE lama
    # PLG-T4 (jalur SENGAJA diubah) — ganti PT pemilik lewat pintu kepemilikan, bukan PATCH `entity_id` (kini 400).
    sB = await akun("sales", entitas=(B,))
    r = await klien.post(f"/api/customers/{L}/reassign", headers=hA, json={
        "assigned_sales_id": sB["id"], "to_entity_id": B, "reason": "pindah PT pengelola"})
    assert r.status_code == 200, r.text
    row = await db.audit_logs.find_one({"action": "titipan_pindah_pemilik", "entity_id": L}, {"_id": 0})
    assert row, "jejak audit khusus tidak ada"
    assert (row["after"]["pt_lama"], row["after"]["pt_baru"], row["after"]["amount"]) == (A, B, 300_000)
