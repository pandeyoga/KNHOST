"""G5-A putaran perbaikan 3 — I-1: penarikan lewat jalur `cabut` (batal kwitansi asal) dilantai titipan PT (probe P2).

R2 membatasi tarik `cabut` dengan `siap + nilai efektif entri`, tanpa lantai jumlah titipan PT. Bila nilai efektif entri
naik lagi tanpa tulisan ke dokumen pelanggan (`bank_verified` kembali false sementara entrinya belum dirapikan), batal
kwitansi asal menarik melebihi titipan yang ada → titipan PT negatif (probe P2: −100.000; di `c3fb46f` 409).

Kini: `ubah(−)` menolak bila tarik > titipan PT (tulisan bersyarat yang sama); `tersedia_untuk_cabut = min(titipan PT,
siap + efektif)`; dan `kunci_ulang` (lepas tautan mutasi) juga menangani entri yang BELUM dirapikan — entri dipangkas sampai
Σ menunggu efektif ≤ titipan PT (kekurangan dicatat).

Invarian diperiksa sesudah SETIAP langkah: titipan PT ≥ 0 dan Σ menunggu efektif (mentah, `_efektif`) ≤ titipan PT.

  W1 giro titipan 100.000 (menunggu) → cocok mutasi, tetapi `rapikan` terlewat (entri tetap, efektif 0) → pakai 100.000
     → lepas tautan → `kunci_ulang` memangkas entri ke 0 (kurang 100.000) → batal kwitansi giro → 409; titipan 0.
  W2 (probe P2 apa adanya: `bank_verified` diubah langsung di DB, tanpa peristiwa) → batal kwitansi giro → 409, titipan
     tidak negatif; `tersedia_untuk_cabut` = 0. (Langkah fixture melewati peristiwa, jadi hanya lantai dan angka tampil
     yang diperiksa di antara dua tulisan DB.)

    python -m pytest backend/tests_mem/test_G5A_R3_lantai.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
EPS = 0.01
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g5r3_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer", "giro"], "default_receiving_methods": ["transfer"], "name": "BCA G5R3",
        "account_number": "578-000-0001", "holder_name": "PT Kain Suka Cita", "entity_id": KSC})
    assert r.status_code == 200, r.text
    fin = await akun("finance")
    return {"T": r.json()["id"], "fin": fin, "h_fin": await sesi(fin)}


async def invarian(db, P, *, mentah: bool = True):
    """Titipan PT ≥ 0 dan Σ menunggu efektif ≤ titipan PT (mentah = nilai `_efektif`; tampil = `rincian`)."""
    from services import customer_deposit_service as cds
    c = await db.customers.find_one({"id": P}, {"_id": 0})
    saldo = cds.saldo_dari(c, KSC)
    assert saldo >= -EPS and float(c.get("deposit_balance") or 0) >= -EPS, c
    assert float((c.get("titipan_per_pt") or {}).get(KSC, 0) or 0) >= -EPS, c
    r = await cds.rincian(P, KSC)
    assert r["menunggu"] <= r["saldo"] + EPS and r["siap"] >= -EPS, r
    if mentah:
        eff = await cds._efektif(cds.entri_pt(c, KSC))                                   # noqa: SLF001
        assert sum(eff.values()) <= saldo + EPS, (eff, saldo)


async def _awal(klien, db, siap):
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": "Toko G5R3", "entity_id": KSC, "status": "active"})  # FIXTURE
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json={
        "customer_id": P, "amount": 100_000, "method": "giro", "entity_id": KSC, "jadikan_titipan": True,
        "giro_due_date": "2026-12-31", "account_id": siap["T"], "reference_no": f"GR-G5R3-{next(_n)}"})
    assert r.status_code == 200, r.text
    await invarian(db, P)
    return P, r.json()


async def _pakai(klien, db, siap, P):
    from services import gl_service as gl
    so = {"id": _id("so"), "number": f"SO-G5R3-{next(_n)}", "entity_id": KSC, "customer_id": P, "customer_name": "T",
          "status": "shipped", "grand_total": 100_000.0, "ppn_amount": 0.0, "payments": [], "paid_total": 0,
          "payment_status": "unpaid", "payment_term_code": "NET30", "items": [], "created_at": now_iso(),
          "payment_method_code": "", "receiving_account_id": "", "receiving_account": {}}
    await db.sales_orders.insert_one(dict(so))                                                          # FIXTURE
    assert await gl.post_sales_order(so)
    return await klien.post("/api/ar-receipts", headers=siap["h_fin"], json={
        "customer_id": P, "amount": 0, "method": "transfer", "entity_id": KSC, "use_deposit_amount": 100_000,
        "allocations": [{"order_id": so["id"], "amount": 100_000}], "reference_no": f"TRF-G5R3-{next(_n)}"})


async def test_G5A_R3_W1_rapikan_terlewat_lepas_tautan_lalu_batal_tidak_negatif(klien, db, siap, monkeypatch):
    from services import bank_recon_service as brs
    from services import customer_deposit_service as cds
    P, rc = await _awal(klien, db, siap)
    res = await brs.import_lines(siap["T"], KSC, [{"stmt_date": now_iso()[:10], "amount": 100_000, "direction": "in",
                                                  "description": f"KLIRING GIRO G5R3 {next(_n)}", "ref": "",
                                                  "external_id": _id("ext")}], "uji G5-A R3")
    ln = await db.bank_statement_lines.find_one({"import_batch": res["import_batch"]}, {"_id": 0})

    async def terlewat(*_a, **_k):   # peristiwa kepastian gagal diam-diam (dulu ditelan `try/except`)
        return []
    monkeypatch.setattr(cds, "rapikan", terlewat)
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/match", headers=siap["h_fin"],
                         json={"txn_id": rc["cash_txn_id"]})
    assert r.status_code == 200, r.text
    monkeypatch.undo()
    assert cds.entri_pt(await db.customers.find_one({"id": P}, {"_id": 0}), KSC)                      # entri masih ada
    await invarian(db, P)
    r = await _pakai(klien, db, siap, P)
    assert r.status_code == 200, r.text
    await invarian(db, P)
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/unmatch", headers=siap["h_fin"])
    assert r.status_code == 200, r.text
    await invarian(db, P)                                                     # dulu: efektif 100.000 > titipan 0
    doc = await db.ar_receipts.find_one({"id": rc["id"]}, {"_id": 0})
    assert doc["titipan_kunci_ulang"]["kurang"] == 100_000
    r = await klien.post(f"/api/ar-receipts/{rc['id']}/void", headers=siap["h_fin"], json={"reason": "giro ditolak bank"})
    assert r.status_code == 409, r.text
    await invarian(db, P)
    assert (await db.customers.find_one({"id": P}, {"_id": 0}))["titipan_per_pt"][KSC] == 0


async def test_G5A_R3_W2_probe_P2_bank_verified_tanpa_peristiwa_batal_ditolak(klien, db, siap):
    from services import customer_deposit_service as cds
    P, rc = await _awal(klien, db, siap)
    await db.ar_receipts.update_one({"id": rc["id"]}, {"$set": {"bank_verified": True}})              # FIXTURE
    await invarian(db, P)
    r = await _pakai(klien, db, siap, P)
    assert r.status_code == 200, r.text
    await db.ar_receipts.update_one({"id": rc["id"]}, {"$set": {"bank_verified": False}})             # FIXTURE
    await invarian(db, P, mentah=False)
    assert await cds.tersedia_untuk_cabut(P, KSC, rc["id"]) == 0
    r = await klien.post(f"/api/ar-receipts/{rc['id']}/void", headers=siap["h_fin"], json={"reason": "giro ditolak bank"})
    assert r.status_code == 409, r.text                                       # dulu 200 dan titipan −100.000
    await invarian(db, P, mentah=False)
    c = await db.customers.find_one({"id": P}, {"_id": 0})
    assert c["titipan_per_pt"][KSC] == 0 and c["deposit_balance"] == 0
