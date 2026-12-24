"""G1-F (UANG-01) — saldo kredit pelanggan tidak bisa minus, dan satu pembatalan dihitung sekali.

Balapan sungguhan dibuktikan di MongoDB asli (`docs/gelombang-besar/hasil/G1-F.md`); di sini jeda antara "baca saldo" dan
"tulis baris" dibuat lebar dengan tangan (`_lebar`), sehingga cek-lalu-tulis yang lama pasti bocor.

Hitung tangan (PT `ent_kanda`): saldo 450.000; lima kali "kurangi 400.000" bersamaan → hanya satu yang muat
(450.000 − 400.000 = 50.000), sisanya ditolak. Penyesuaian +100.000 dibatalkan enam kali bersamaan → −100.000 sekali.
"""
from __future__ import annotations

import asyncio
import uuid

import pytest

pytestmark = pytest.mark.anyio

KANDA = "ent_kanda"
AKTOR = {"id": "user_admin_01", "name": "Budi Santoso", "role": "admin"}


def _id(awal: str) -> str:
    return f"{awal}_g1fsc_{uuid.uuid4().hex[:8]}"


async def _pelanggan(db, saldo: float) -> str:
    from services import store_credit_service as sc
    cid = _id("cus")
    await db.customers.insert_one({"id": cid, "name": "Toko Uji G1F", "entity_id": KANDA, "status": "active",
                                   "payment_profile": {}, "deposit_balance": 0.0, "assigned_sales_id": ""})
    if saldo:
        await sc.issue(customer_id=cid, entity_id=KANDA, amount=saldo, ref_type="uji", ref_id=_id("ret"), note="uji")
    return cid


@pytest.fixture
def _lebar(monkeypatch):
    """Jeda sesudah saldo dibaca: semua permintaan bersamaan sempat membaca saldo yang sama."""
    from services import store_credit_service as sc
    asli = sc.balance

    async def pelan(*a, **k):
        v = await asli(*a, **k)
        for _ in range(20):
            await asyncio.sleep(0)
        return v
    monkeypatch.setattr(sc, "balance", pelan)


async def _serentak(n, buat):
    return await asyncio.gather(*[buat() for _ in range(n)], return_exceptions=True)


async def test_UANG01_kurangi_bersamaan_saldo_tidak_minus(aplikasi, db, _lebar):
    from services import store_credit_service as sc
    cid = await _pelanggan(db, 450_000)
    hasil = await _serentak(5, lambda: sc.adjust(customer_id=cid, entity_id=KANDA, amount_signed=-400_000, note="uji",
                                                 actor=AKTOR))
    berhasil = [h for h in hasil if not isinstance(h, Exception)]
    assert len(berhasil) == 1, hasil
    assert await sc.balance(cid, KANDA) == 50_000
    assert await db.journal_entries.count_documents(
        {"source_type": "store_credit_adjust", "lines.party_id": cid}) == 1
    assert not (await db.customers.find_one({"id": cid})).get("saga_lock")


async def test_UANG01_batal_penyesuaian_bersamaan_sekali(aplikasi, db, _lebar):
    from services import store_credit_service as sc
    cid = await _pelanggan(db, 500_000)
    e = await sc.adjust(customer_id=cid, entity_id=KANDA, amount_signed=100_000, note="uji", actor=AKTOR)
    assert await sc.balance(cid, KANDA) == 600_000
    await _serentak(6, lambda: sc.reverse_ledger_entry(e["id"], reason="uji batal", actor=AKTOR))
    assert await sc.balance(cid, KANDA) == 500_000
    assert await db.store_credit_ledger.count_documents({"ref_type": "adjust_reversal", "ref_id": e["id"]}) == 1


async def test_UANG01_terbit_bersamaan_untuk_rujukan_sama_satu_baris(aplikasi, db, _lebar):
    from services import store_credit_service as sc
    cid, ref = await _pelanggan(db, 0), _id("ret")
    await _serentak(5, lambda: sc.issue(customer_id=cid, entity_id=KANDA, amount=250_000, ref_type="sales_return",
                                        ref_id=ref))
    assert await sc.balance(cid, KANDA) == 250_000


async def test_UANG01_pencairan_dan_pintu_lain_ditolak_bila_kurang(aplikasi, db):
    """Kasus keuangan mencairkan saldo lewat baris buku yang sama: tidak bisa melewati saldo."""
    from fastapi import HTTPException
    from services import store_credit_service as sc
    cid = await _pelanggan(db, 100_000)
    with pytest.raises(HTTPException) as g:
        await sc._append(customer_id=cid, entity_id=KANDA, kind="payout", amount_signed=-150_000,
                         ref_type="finance_case", ref_id=_id("case"))
    assert g.value.status_code == 400
    assert await sc.balance(cid, KANDA) == 100_000


async def test_UANG01_kunci_kirim_ulang_sama_satu_penyesuaian(aplikasi, db, klien, sesi):
    cid = await _pelanggan(db, 0)
    kepala = {**await sesi("admin@kainnusantara.id", entitas=KANDA), "Idempotency-Key": _id("kunci")}
    isi = {"customer_id": cid, "amount": 75_000, "entity_id": KANDA, "note": "uji"}
    a = await klien.post("/api/store-credit/adjust", json=isi, headers=kepala)
    await db.idempotency_keys.delete_many({})   # proses mati sebelum jawabannya tersimpan → dikirim ulang
    b = await klien.post("/api/store-credit/adjust", json=isi, headers=kepala)
    assert (a.status_code, b.status_code) == (200, 200), (a.text, b.text)
    assert a.json()["id"] == b.json()["id"]
    from services import store_credit_service as sc
    assert await sc.balance(cid, KANDA) == 75_000


async def test_UANG01_jurnal_gagal_tampil_di_panel_lalu_terbit_sekali(aplikasi, db, klien, sesi, paksa_jurnal_gagal):
    from services import store_credit_service as sc
    cid = await _pelanggan(db, 0)
    kepala = await sesi("admin@kainnusantara.id", entitas=KANDA)
    async with paksa_jurnal_gagal("sisip", source_type="store_credit_adjust"):
        r = await klien.post("/api/store-credit/adjust", headers=kepala,
                             json={"customer_id": cid, "amount": 60_000, "entity_id": KANDA, "note": "uji"})
    assert r.status_code == 200 and r.json()["gl_status"] == "failed", r.text
    eid = r.json()["id"]
    # selama jurnalnya belum ada, penyesuaian tidak bisa dibatalkan
    b = await klien.post(f"/api/store-credit/entries/{eid}/reverse", json={"reason": "uji"}, headers=kepala)
    assert b.status_code == 409
    for _ in range(2):   # kedua: sudah terposting
        u = await klien.post(f"/api/finance/posting-failures/store_credit_adjust/{eid}/retry", headers=kepala)
    assert u.status_code in (200, 400, 404, 409)
    baris = await db.store_credit_ledger.find_one({"id": eid})
    assert baris["gl_status"] == "posted" and baris["journal_entry_id"]
    assert await db.journal_entries.count_documents(
        {"source_type": "store_credit_adjust", "source_id": baris["ref_id"]}) == 1
    assert await sc.balance(cid, KANDA) == 60_000


async def test_UANG01_akun_nonaktif_ditolak_tanpa_tulisan(aplikasi, db, paksa_jurnal_gagal):
    from fastapi import HTTPException
    from services import store_credit_service as sc
    cid = await _pelanggan(db, 0)
    async with paksa_jurnal_gagal("akun", entity_id=KANDA, kode_akun="2-1450"):
        with pytest.raises(HTTPException) as g:
            await sc.adjust(customer_id=cid, entity_id=KANDA, amount_signed=10_000, note="uji", actor=AKTOR)
    assert g.value.status_code == 409
    assert await db.store_credit_ledger.count_documents({"customer_id": cid}) == 0
