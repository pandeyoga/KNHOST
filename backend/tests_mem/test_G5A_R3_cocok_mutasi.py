"""G5-A putaran perbaikan 3 — M2: daftar "Lapor titipan menunggu — mungkin uang mutasi ini" dihitung dari PT BARIS MUTASI.

R2 menghitung `cocok_ids` dengan PT sesi dan mengosongkannya di mode Semua PT, padahal pagar server (`create_receipt`) memakai
PT kwitansi (= PT mutasi): di Semua PT (atau PT sesi ≠ PT rekening) kotaknya kosong tetapi simpan tetap 409. Kini
`GET /customers/{id}/payment-reports?cocok_line_id=<baris>` memakai PT, nominal, dan tanggal baris mutasi itu (PT harus dalam
penugasan pemanggil; di luar → `[]`).

Hitung tangan: Lapor titipan 210.000 di PT `ent_ksc`; mutasi 210.000 di rekening `ent_ksc`. Sesi Semua PT → cocok =
[laporan]; sesi PT `ent_kanda` (PT sesi ≠ PT rekening) → cocok = [laporan]; akun yang penugasannya hanya `ent_kanda`
(sales; akun Finance uji berpenugasan semua PT) → [].

    python -m pytest backend/tests_mem/test_G5A_R3_cocok_mutasi.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g5r3c_{uuid.uuid4().hex[:8]}"


async def test_G5A_R3_C1_cocok_memakai_PT_baris_mutasi(klien, db, kepala_admin, akun, sesi):
    from services import bank_recon_service as brs
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G5R3C",
        "account_number": "580-000-0001", "holder_name": "PT Kain Suka Cita", "entity_id": KSC})
    assert r.status_code == 200, r.text
    T = r.json()["id"]
    sls = await akun("sales")
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": "Toko G5R3C", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": sls["id"]})                                     # FIXTURE
    hari = now_iso()[:10]
    r = await klien.post(f"/api/customers/{P}/payment-reports", headers=await sesi(sls), json={
        "amount": 210_000, "transfer_date": hari, "account_id": T, "method": "transfer",
        "reference_no": f"TRF-G5R3C-{next(_n)}"})
    assert r.status_code == 200, r.text
    rep = r.json()
    res = await brs.import_lines(T, KSC, [{"stmt_date": hari, "amount": 210_000, "direction": "in",
                                          "description": f"TRF G5R3C {next(_n)}", "ref": "", "external_id": _id("ext")}],
                                 "uji G5-A R3")
    ln = await db.bank_statement_lines.find_one({"import_batch": res["import_batch"]}, {"_id": 0})

    async def cocok(h):
        r = await klien.get(f"/api/customers/{P}/payment-reports", headers=h, params={"cocok_line_id": ln["id"]})
        assert r.status_code == 200, r.text
        return r.json()["cocok_ids"]
    assert await cocok(await sesi("admin@kainnusantara.id", entitas="all")) == [rep["id"]]   # dulu [] di Semua PT
    assert await cocok(await sesi("admin@kainnusantara.id", entitas=KANDA)) == [rep["id"]]   # PT sesi ≠ PT rekening
    from entity_scope import allowed_entities_for
    sls_kanda = await akun("sales", entitas=(KANDA,))
    assert await allowed_entities_for(sls_kanda) == [KANDA]                     # prasyarat: penugasan satu PT
    # FIXTURE: pelanggan kini milik data PT Kanda & sales Kanda (laporan + mutasi tetap di PT KSC)
    await db.customers.update_one({"id": P}, {"$set": {"assigned_sales_id": sls_kanda["id"], "entity_id": KANDA}})
    r = await klien.get(f"/api/customers/{P}/payment-reports", headers=await sesi(sls_kanda, entitas=KANDA),
                        params={"cocok_line_id": ln["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["cocok_ids"] == []                                          # PT baris di luar penugasan
