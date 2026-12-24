"""G1-F putaran 2 (K1) — pakai saldo kredit yang prosesnya mati di tengah: diulang atau dilanjutkan, tagihan dan saldo
masing-masing berkurang SEKALI.

Hitung tangan (PT KSC): saldo 500.000, pesanan 1.110.000 belum dikirim. Pakai 200.000 → saldo 300.000, sisa pesanan
910.000, jurnal Dr 2-1450 200.000 / Cr 2-1400 200.000. Dulu: mati sesudah alokasi lalu diulang → sisa pesanan 710.000
sedangkan saldo 300.000.
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
AKTOR = {"id": "user_admin_01", "name": "Budi Santoso", "role": "admin"}


class Mati(BaseException):
    pass


async def _mati(*_a, **_k):
    raise Mati()


async def _siap(db, n_pesanan=1):
    from services import store_credit_service as sc
    cid = f"cus_g1ft_{uuid.uuid4().hex[:8]}"
    await db.customers.insert_one({"id": cid, "name": "Toko Terhenti", "entity_id": KSC, "status": "active",
                                   "payment_profile": {}, "deposit_balance": 0.0, "assigned_sales_id": ""})
    ids = []
    for i in range(n_pesanan):
        ids.append(f"so_g1ft_{uuid.uuid4().hex[:8]}")
        await db.sales_orders.insert_one({
            "id": ids[-1], "number": f"UJI/{ids[-1][-5:]}", "entity_id": KSC, "customer_id": cid, "status": "reserved",
            "items": [], "subtotal": 1_000_000, "tax_amount": 110_000, "grand_total": 1_110_000, "payments": [],
            "paid_total": 0.0, "payment_status": "unpaid", "payment_method": "tempo", "created_at": now_iso()})
    await sc.issue(customer_id=cid, entity_id=KSC, amount=500_000, ref_type="uji", ref_id=f"ret_{cid}", note="uji")
    return cid, ids


async def _keadaan(db, cid, oid):
    from services import store_credit_service as sc
    o = await db.sales_orders.find_one({"id": oid})
    bayar = round(sum(float(p["amount"]) for p in o["payments"]), 2)
    jurnal = await db.journal_entries.count_documents({"source_type": "store_credit_redeem", "lines.party_id": cid,
                                                       "status": {"$ne": "void"}})
    return {"saldo": await sc.balance(cid, KSC), "sisa": round(1_110_000 - bayar, 2), "jurnal": jurnal}


async def _pakai(cid, oid, nilai=200_000):
    from services import store_credit_service as sc
    return await sc.redeem(customer_id=cid, entity_id=KSC, amount=nilai, actor=AKTOR,
                           allocations=[{"order_id": oid, "amount": nilai}] if oid else None)


TITIK = {"sebelum_alokasi": ("services.ar_allocation_service", "allocate"),
         "sesudah_alokasi": ("services.gl_service", "post_store_credit_redemption"),
         "sesudah_jurnal": ("services.store_credit_service", "_append")}
SEKALI = {"saldo": 300_000, "sisa": 910_000, "jurnal": 1}


async def _matikan(monkeypatch, titik, cid, oid, nilai=200_000):
    import importlib
    modul, nama = TITIK[titik]
    with monkeypatch.context() as m:
        m.setattr(importlib.import_module(modul), nama, _mati)
        with pytest.raises(Mati):
            await _pakai(cid, oid, nilai)


@pytest.mark.parametrize("pilih_pesanan", [True, False])
@pytest.mark.parametrize("titik", list(TITIK))
async def test_K1_mati_lalu_diulang_tagihan_dan_saldo_sekali(aplikasi, db, monkeypatch, titik, pilih_pesanan):
    cid, [oid] = await _siap(db)
    await _matikan(monkeypatch, titik, cid, oid if pilih_pesanan else "")
    h = await _pakai(cid, oid if pilih_pesanan else "")
    assert await _keadaan(db, cid, oid) == SEKALI
    assert h["status"] == "posted" and h["applied_amount"] == 200_000 and h["balance_after"] == 300_000
    assert await db.store_credit_redemptions.count_documents({"customer_id": cid}) == 1
    # sesudah tuntas, pemakaian berikutnya tetap pemakaian baru
    await _pakai(cid, oid)
    assert await _keadaan(db, cid, oid) == {"saldo": 100_000, "sisa": 710_000, "jurnal": 2}


@pytest.mark.parametrize("titik", list(TITIK))
async def test_K1_mati_tampil_di_posting_gagal_dan_dilanjutkan(aplikasi, db, klien, kepala_admin, monkeypatch, titik):
    cid, [oid] = await _siap(db)
    await _matikan(monkeypatch, titik, cid, oid)
    red = await db.store_credit_redemptions.find_one({"customer_id": cid})
    d = await klien.get("/api/finance/posting-failures?kind=store_credit_redeem", headers=kepala_admin)
    assert red and red["id"] in [x["id"] for x in d.json()["items"]], d.text
    for kali in (200, 404):
        u = await klien.post(f"/api/finance/posting-failures/store_credit_redeem/{red['id']}/retry", headers=kepala_admin)
        assert u.status_code == kali, u.text
    assert await _keadaan(db, cid, oid) == SEKALI
    baris = await db.store_credit_ledger.count_documents({"customer_id": cid, "type": "redeem"})
    assert baris == 1


async def test_K1_pemakaian_lain_menunggu_yang_terhenti_diselesaikan(aplikasi, db, monkeypatch):
    """Isinya berbeda → bukan ulangan: ditolak dengan nomor dan tempat menyelesaikannya, tidak ada yang berubah."""
    from fastapi import HTTPException
    from services import store_credit_service as sc
    cid, [a, b] = await _siap(db, 2)
    await _matikan(monkeypatch, "sesudah_alokasi", cid, a)
    with pytest.raises(HTTPException) as g:
        await _pakai(cid, b, 100_000)
    assert g.value.status_code == 409 and "Posting Gagal" in str(g.value.detail)
    assert (await _keadaan(db, cid, b)) == {"saldo": 500_000, "sisa": 1_110_000, "jurnal": 0}
    red = await db.store_credit_redemptions.find_one({"customer_id": cid})
    with pytest.raises(HTTPException) as g:   # yang belum tuntas tidak bisa dibatalkan setengah jalan
        await sc.reverse_redemption(red["id"], reason="uji", actor=AKTOR)
    assert g.value.status_code == 409


@pytest.mark.parametrize("titik,kode,pesanan", [("sesudah_alokasi", 400, 1_110_000), ("sesudah_jurnal", 409, 910_000)])
async def test_K1_saldo_terpakai_pintu_lain_selama_terhenti(aplikasi, db, monkeypatch, titik, kode, pesanan):
    """Saldo tidak pernah minus: belum berjurnal → pemakaiannya diurungkan utuh; sudah berjurnal → ditahan, tidak hilang."""
    from fastapi import HTTPException
    from services import store_credit_service as sc
    cid, [oid] = await _siap(db)
    await _matikan(monkeypatch, titik, cid, oid)
    await sc.adjust(customer_id=cid, entity_id=KSC, amount_signed=-400_000, note="uji", actor=AKTOR)
    with pytest.raises(HTTPException) as g:
        await _pakai(cid, oid)
    assert g.value.status_code == kode, g.value.detail
    k = await _keadaan(db, cid, oid)
    assert (k["saldo"], k["sisa"]) == (100_000, pesanan)
    assert await db.store_credit_redemptions.count_documents({"customer_id": cid, "status": "pending"}) == (kode == 409)


async def test_K1_gagal_biasa_tidak_meninggalkan_sisa(aplikasi, db, paksa_jurnal_gagal):
    """Jurnal ditolak saat proses masih hidup: alokasi dicabut, tidak ada pemakaian setengah jadi (perilaku lama)."""
    from fastapi import HTTPException
    cid, [oid] = await _siap(db)
    async with paksa_jurnal_gagal("sisip", source_type="store_credit_redeem"):
        with pytest.raises(HTTPException) as g:
            await _pakai(cid, oid)
    assert g.value.status_code == 409
    assert await _keadaan(db, cid, oid) == {"saldo": 500_000, "sisa": 1_110_000, "jurnal": 0}
    assert await db.store_credit_redemptions.count_documents({"customer_id": cid}) == 0


async def test_K1_periksa_kunci_saga_menyebut_pemakaian_yang_terhenti(aplikasi, db, klien, kepala_admin, monkeypatch):
    cid, [oid] = await _siap(db)
    sejak = now_iso()
    await _matikan(monkeypatch, "sesudah_alokasi", cid, oid)
    await db.customers.update_one({"id": cid}, {"$set": {"saga_lock": {
        "action": "store_credit_redeem", "by": "Kasir", "started_at": sejak, "token": "lk_z"}}})
    p = await klien.get(f"/api/saga-locks/customers/{cid}/inspect", headers=kepala_admin)
    assert p.status_code == 200 and "store_credit_redemptions" in [e["collection"] for e in p.json()["effects"]], p.text
