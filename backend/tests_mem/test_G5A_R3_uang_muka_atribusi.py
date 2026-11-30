"""G5-A putaran perbaikan 3 — M3: atribusi bagian belum pasti uang muka yang dipindah ke titipan per kwitansi asal.

R2 membebankan bagian belum pasti ke kwitansi asal PERTAMA (urutan baris). Bila pesanan dibayar ≥ 2 kwitansi belum pasti,
kelebihannya dipindah ke titipan (tutup sisa), lalu kwitansi yang dibebani dibatalkan, entrinya bernilai efektif 0 dan
titipan menjadi siap — padahal sandarannya kwitansi belum pasti yang lain.

Pilihan pelaksana (dicatat di rencana): URUTAN baris kas pesanan, dan saat kwitansi asal dibatalkan bagian uang mukanya
DIALIHKAN ke kwitansi belum pasti lain pesanan yang sama (sebatas kas kwitansi itu di pesanan, dikurangi yang sudah
dibebankan kepadanya) di tulisan bersyarat yang sama — `customer_deposit_service.alihkan_uang_muka`, langkah pembatalan
kwitansi sebelum titipannya ditarik. Sisa yang tidak bersandar kwitansi belum pasti mana pun dilepas (sandarannya uang
pasti).

Hitung tangan (PT `ent_ksc`): pesanan CBD 120.000 dibayar tunai sales R1 60.000 + R2 60.000 (belum disetor). Kelebihan
50.000 dipindah ke titipan → entri R1 50.000. R1 dibatalkan → entri pindah ke R2 50.000: titipan 50.000 = siap 0 /
menunggu 50.000 (dulu siap 50.000). Setoran R2 diterima → siap 50.000.

    python -m pytest backend/tests_mem/test_G5A_R3_uang_muka_atribusi.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso
from test_G5A_R3_lantai import invarian

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g5r3u_{uuid.uuid4().hex[:8]}"


async def test_G5A_R3_U1_batal_kwitansi_asal_tidak_membuat_bagian_belum_pasti_lain_siap(klien, db, kepala_admin, akun,
                                                                                        sesi):
    from services import ar_receipt_service as ars
    from services import customer_deposit_service as cds
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "cash", "bank_name": "", "purposes": ["penerimaan_pelanggan"], "payment_method_codes": ["cash"],
        "default_receiving_methods": ["cash"], "name": "Kas G5R3U", "account_number": "581-K", "holder_name": "PT",
        "entity_id": KSC})
    assert r.status_code == 200, r.text
    K = r.json()["id"]
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "pembayaran.sales_terima_tunai", "value": "titipan", "scope_type": "entity", "scope_id": KSC,
        "reason": "uji G5-A R3"}]})
    assert r.status_code == 200, r.text
    fin, sls = await akun("finance"), await akun("sales")
    hf, hs = await sesi(fin), await sesi(sls)
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": "Toko G5R3U", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": sls["id"]})                                     # FIXTURE
    so = {"id": _id("so"), "number": f"SO-G5R3U-{next(_n)}", "entity_id": KSC, "customer_id": P, "customer_name": "T",
          "status": "approved", "grand_total": 120_000.0, "ppn_amount": 0.0, "payments": [], "paid_total": 0,
          "payment_status": "unpaid", "payment_term_code": "CBD", "items": [], "created_at": now_iso(),
          "payment_method_code": "", "receiving_account_id": "", "receiving_account": {}}
    await db.sales_orders.insert_one(dict(so))                                                          # FIXTURE
    kw = []
    for _ in range(2):
        r = await klien.post("/api/ar-receipts", headers=hs, json={
            "customer_id": P, "amount": 60_000, "method": "cash", "entity_id": KSC,
            "allocations": [{"order_id": so["id"], "amount": 60_000}], "reference_no": f"TN-G5R3U-{next(_n)}"})
        assert r.status_code == 200, r.text
        kw.append(r.json())
    r1, r2 = kw
    pesanan = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    assert await ars.pindah_uang_muka_ke_titipan(pesanan, {"name": "uji"}, "uji tutup sisa", 50_000,
                                                 f"uji_tutup_sisa:{so['id']}", "sisa ditutup") == 50_000
    r = await cds.rincian(P, KSC)
    assert (r["saldo"], r["siap"], r["menunggu"]) == (50_000, 0, 50_000)
    await invarian(db, P)
    r = await klien.post(f"/api/ar-receipts/{r1['id']}/void", headers=hf, json={"reason": "salah catat kwitansi"})
    assert r.status_code == 200, r.text
    r = await cds.rincian(P, KSC)
    assert (r["saldo"], r["siap"], r["menunggu"]) == (50_000, 0, 50_000)       # dulu siap 50.000
    assert [(x["receipt_id"], x["sebab"], x["amount"]) for x in r["pending"]] == [(r2["id"], cds.SEBAB_TUNAI, 50_000)]
    await invarian(db, P)
    r = await klien.post("/api/cash-deposits", headers=hs, json={"amount": 60_000, "note": "setor"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/cash-deposits/{r.json()['id']}/receive", headers=hf, json={"account_id": K})
    assert r.status_code == 200, r.text
    r = await cds.rincian(P, KSC)
    assert (r["saldo"], r["siap"], r["menunggu"]) == (50_000, 50_000, 0)
    await invarian(db, P)
