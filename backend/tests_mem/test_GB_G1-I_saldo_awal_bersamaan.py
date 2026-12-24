"""G1-I putaran 4 butir 1 — saldo awal yang dicatat berdua hanya tersimpan sekali.

Dulu selisihnya dibaca dulu, jurnalnya ditulis belakangan, dan tidak ada yang menjaga di antaranya: dua orang yang
menekan tombol berselang 40–120 ms sama-sama membaca selisih yang sama lalu sama-sama mencatatnya. Sekarang tiap PT
punya satu kunci yang dipegang sejak sebelum selisih dibaca sampai jurnalnya tertulis, dan jurnalnya ber-`_id` tetap:
bila kuncinya kedaluwarsa, pencatat kedua ditolak basis data.

* U1  dua dan enam orang serentak → satu jurnal, buku = stok.
* U2  kunci berpindah tangan selagi dipakai → yang kedua ditolak dengan kalimat yang jelas, juga tanpa indeks sumber.
* U3  server mati di tengah → orang berikutnya diminta menunggu, dan berhasil sesudah kuncinya lepas.
* U4  jurnal lama yang dihapus atau dibatalkan tidak membuat pencatatan berikutnya macet.
* U5  saldo awal rekening: dua perubahan bersamaan, dan percobaan ulang sesudah putus di tengah.
* U6  uang muka pelanggan yang menjadi pelunasan piutang tidak tercatat dua kali.

Uji ini memaksa urutan yang buruk dengan jeda buatan. Balapan sungguhan dijalankan terpisah di MongoDB asli.
"""
from __future__ import annotations

import asyncio
import itertools
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import pytest

from pembantu import pt_uji, saldo_akun
from pembantu_bsk import roll, uid

pytestmark = pytest.mark.anyio
_no = itertools.count(1)
STOK = 1_000_000.0          # satu roll uji: 50 yd × Rp20.000


async def _pt(db) -> str:
    from services.entity_lifecycle_service import invalidate_status_cache
    e = await pt_uji(f"G1IP4{next(_no)}")
    invalidate_status_cache()
    await roll(db, e, length=50)
    return e


async def _jurnal(db, ent: str) -> List[Dict[str, Any]]:
    return await db.journal_entries.find({"entity_id": ent, "source_type": "inventory_opening"},
                                         {"_id": 0}).sort("created_at", 1).to_list(None)


async def _rekon(ent: str) -> Dict[str, Any]:
    from services import gl_service as gl
    return (await gl.inventory_reconciliation([ent]))["rows"][0]


def _lambat(monkeypatch, sesudah_baca) -> None:
    """Selisih dibaca, lalu `sesudah_baca(urutan)` ditunggu sebelum hasilnya dipakai."""
    from services import gl_service as gl
    asli, ke = gl.inventory_reconciliation, itertools.count(1)

    async def baca(*a, **k):
        hasil = await asli(*a, **k)
        await sesudah_baca(next(ke))
        return hasil
    monkeypatch.setattr(gl, "inventory_reconciliation", baca)


async def _catat(klien, kepala: Dict[str, str]):
    return await klien.post("/api/gl/inventory-opening-balance", headers=kepala, params={"reason": "mulai keuangan"})


# ── Saldo awal persediaan ────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("orang", [2, 6])
async def test_G1I_P4_1_U1_serentak_satu_jurnal(klien, db, sesi, monkeypatch, orang):
    ent = await _pt(db)
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)

    async def jeda(_ke):
        await asyncio.sleep(0.05)
    _lambat(monkeypatch, jeda)
    jawab = await asyncio.gather(*[_catat(klien, kepala) for _ in range(orang)])
    assert [j["total_debit"] for j in await _jurnal(db, ent)] == [STOK]
    assert sorted(r.json()["count"] for r in jawab if r.status_code == 200)[-1] == 1
    assert sum(r.json().get("count", 0) for r in jawab if r.status_code == 200) == 1
    assert {r.status_code for r in jawab} <= {200, 409}, [r.text for r in jawab]
    assert (await _rekon(ent))["difference"] == 0


async def test_G1I_P4_1_U2_kunci_berpindah_tetap_ditolak_basis_data(klien, db, sesi, monkeypatch):
    ent = await _pt(db)
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)
    kedua_membaca = asyncio.Event()

    async def berpindah(ke: int):
        if ke == 1:      # pencatat pertama terhenti lama; kuncinya kedaluwarsa dan diambil orang kedua
            await db.order_work_locks.update_many({}, {"$set": {"sampai": "2000-01-01T00:00:00+00:00"}})
            await asyncio.wait_for(kedua_membaca.wait(), 20)
        else:
            kedua_membaca.set()
            await asyncio.sleep(0.05)
    _lambat(monkeypatch, berpindah)
    indeks = (await db.journal_entries.index_information()).get("uq_je_source_active")
    if indeks:           # data lama yang kembar membuat indeks ini tidak terpasang; penolakannya tidak boleh bergantung padanya
        await db.journal_entries.drop_index("uq_je_source_active")
    try:
        satu = asyncio.create_task(_catat(klien, kepala))
        await asyncio.sleep(0.2)
        jawab = [await _catat(klien, kepala), await satu]
    finally:
        if indeks:
            from indexes import ensure_required_indexes
            await ensure_required_indexes()
    assert sorted(r.status_code for r in jawab) == [200, 409], [r.text for r in jawab]
    tolak = next(r for r in jawab if r.status_code == 409).json()["detail"]
    assert tolak == "Saldo awal persediaan ini baru saja dicatat orang lain. Muat ulang, lalu periksa selisihnya."
    assert [j["total_debit"] for j in await _jurnal(db, ent)] == [STOK]
    assert (await _rekon(ent))["difference"] == 0


async def test_G1I_P4_1_U3_mati_di_tengah_bisa_diulang(klien, db, sesi, monkeypatch):
    from services import gl_service as gl
    ent = await _pt(db)
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)
    # (a) gagal menulis: kuncinya langsung lepas, tidak ada yang tertinggal
    asli = gl._insert_entry

    async def putus(*a, **k):
        raise RuntimeError("basis data putus")
    monkeypatch.setattr(gl, "_insert_entry", putus)
    assert (await _catat(klien, kepala)).status_code == 500
    monkeypatch.setattr(gl, "_insert_entry", asli)
    assert await db.order_work_locks.count_documents({}) == 0 and await _jurnal(db, ent) == []
    # (b) server mati: kunci tertinggal sampai umurnya habis
    nanti = (datetime.now(timezone.utc) + timedelta(seconds=40)).isoformat()
    await db.order_work_locks.insert_one({"_id": f"saldo_awal_persediaan:{ent}", "token": "mati", "sampai": nanti,
                                          "aksi": "mencatat saldo awal persediaan"})
    monkeypatch.setattr("services.kunci_pesanan.TUNGGU", 0.2)
    r = await _catat(klien, kepala)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SAGA_IN_PROGRESS", r.text
    assert r.json()["detail"]["message"].startswith("Persediaan PT ini sedang dikerjakan orang lain")
    assert await _jurnal(db, ent) == []
    await db.order_work_locks.update_many({}, {"$set": {"sampai": "2000-01-01T00:00:00+00:00"}})
    r = await _catat(klien, kepala)
    assert (r.status_code, r.json()["count"]) == (200, 1)
    # (c) mati sesudah jurnalnya tertulis: mengulang tidak menambah apa pun
    r = await _catat(klien, kepala)
    assert (r.status_code, r.json()["count"], len(await _jurnal(db, ent))) == (200, 0, 1)


async def test_G1I_P4_1_U4_jurnal_dihapus_atau_batal_tidak_membuat_macet(db):
    from services import gl_service as gl
    ent = await _pt(db)

    async def catat(tambah: bool = True) -> int:
        if tambah:
            await roll(db, ent, length=50)
        return (await gl.post_inventory_opening_balance("uji", reason="mulai keuangan", entity_ids=[ent]))["count"]
    assert [await catat(False), await catat(), await catat()] == [1, 1, 1]
    js = await _jurnal(db, ent)
    assert len({j["source_id"] for j in js}) == 3
    await db.journal_entries.delete_one({"id": js[0]["id"]})
    assert await catat(False) == 1 and (await _rekon(ent))["difference"] == 0
    js = await _jurnal(db, ent)
    await db.journal_entries.update_one({"id": js[0]["id"]}, {"$set": {"status": "void"}})
    assert await catat(False) == 1 and (await _rekon(ent))["difference"] == 0
    assert len({j["source_id"] for j in await _jurnal(db, ent)}) == 4


# ── Saldo awal rekening ──────────────────────────────────────────────────────────────────────────────────────────────
async def _rekening(db) -> Dict[str, Any]:
    ent, rid = await pt_uji(f"G1IP4{next(_no)}"), uid("rek_p4")
    await db.bank_accounts.insert_one({"id": rid, "name": f"Bank Uji {rid}", "entity_id": ent, "account_type": "bank",
                                       "cash_type": "bank", "currency": "IDR", "opening_balance": 0.0, "is_active": True})
    return {"id": rid, "entity_id": ent}


async def _jurnal_rekening(db, rid: str) -> List[float]:
    js = await db.journal_entries.find({"source_type": "bank_opening_adjustment", "source_id": {"$regex": f"^{rid}:"}},
                                       {"_id": 0}).sort("created_at", 1).to_list(None)
    return [round(sum(ln["debit"] - ln["credit"] for ln in j["lines"] if ln["account_code"] == "3-2900") * -1, 2)
            for j in js]


async def test_G1I_P4_1_U5a_saldo_awal_rekening_bersamaan(db, monkeypatch):
    from services import bank_service as bs, gl_service as gl
    rek, ke, asli = await _rekening(db), itertools.count(1), gl.preflight_posting

    async def lambat(*a, **k):
        await asyncio.sleep(0.1 if next(ke) == 2 else 0)      # orang kedua membaca saldo lama, lalu tertinggal
        return await asli(*a, **k)
    monkeypatch.setattr(gl, "preflight_posting", lambat)
    await asyncio.gather(*[bs.update_account(rek["id"], {"opening_balance": 200_000}) for _ in range(2)])
    assert await _jurnal_rekening(db, rek["id"]) == [200_000.0]
    await asyncio.gather(bs.update_account(rek["id"], {"opening_balance": 250_000}),
                         bs.update_account(rek["id"], {"opening_balance": 320_000}))
    akhir = (await db.bank_accounts.find_one({"id": rek["id"]}))["opening_balance"]
    assert akhir in (250_000, 320_000) and sum(await _jurnal_rekening(db, rek["id"])) == akhir


async def test_G1I_P4_1_U5b_saldo_awal_rekening_putus_di_tengah(db, monkeypatch):
    """Jurnalnya sudah tertulis, rekeningnya belum: mengulang (nilai yang sama atau nilai lain) menghitung dari jurnal."""
    from services import bank_service as bs
    for ulang, jurnal in ((200_000, [200_000.0]), (150_000, [200_000.0, -50_000.0]), (0, [200_000.0, -200_000.0])):
        rek, asli = await _rekening(db), bs._tulis_bawaan

        async def putus(*a, **k):
            raise RuntimeError("server mati")
        monkeypatch.setattr(bs, "_tulis_bawaan", putus)
        with pytest.raises(RuntimeError):
            await bs.update_account(rek["id"], {"opening_balance": 200_000})
        monkeypatch.setattr(bs, "_tulis_bawaan", asli)
        await bs.update_account(rek["id"], {"opening_balance": ulang})
        assert await _jurnal_rekening(db, rek["id"]) == jurnal, ulang
        d = await db.bank_accounts.find_one({"id": rek["id"]})
        assert (d["opening_balance"], bool(d.get("opening_je_id"))) == (ulang, True)
        await bs.update_account(rek["id"], {"opening_balance": 90_000})      # perubahan biasa berikutnya
        assert sum(await _jurnal_rekening(db, rek["id"])) == 90_000


# ── Uang muka pelanggan → pelunasan piutang ──────────────────────────────────────────────────────────────────────────
async def test_G1I_P4_1_U6_uang_muka_direklas_sekali(db, monkeypatch):
    from services import gl_service as gl
    ent, oid = await pt_uji(f"G1IP4{next(_no)}"), uid("so_p4")
    so = {"id": oid, "number": oid.upper(), "entity_id": ent, "customer_id": uid("cus"), "customer_name": "Toko Uji",
          "status": "shipped", "grand_total": 1_000_000, "created_at": "2026-11-05T03:00:00+00:00",
          "payments": [{"amount": 300_000, "gl_bucket": "advance", "receipt_id": "kw1"}]}
    await db.sales_orders.insert_one(dict(so))
    for debit, kredit, jenis, sumber, nilai in (("1-1100", "2-1400", "cash_transaction", uid("kas"), 300_000.0),
                                                ("1-1200", "4-1000", "shipment_revenue", uid("sj"), 1_000_000.0)):
        await gl._insert_entry(lines=[{"account_code": debit, "debit": nilai, "credit": 0.0},
                                      {"account_code": kredit, "debit": 0.0, "credit": nilai}],
                               description="uji", date="2026-11-05T03:00:00+00:00", source_type=jenis, source_id=sumber,
                               entity_id=ent, created_by="uji", ref={"order_id": oid})
    asli, ke = gl.order_advance_reclassed, itertools.count(1)

    async def lambat(*a, **k):
        hasil = await asli(*a, **k)
        await asyncio.sleep(0.1 if next(ke) == 2 else 0)      # yang kedua membaca "belum ada", lalu tertinggal
        return hasil
    monkeypatch.setattr(gl, "order_advance_reclassed", lambat)
    await asyncio.gather(*[gl.post_advance_reclass(so) for _ in range(2)])
    monkeypatch.setattr(gl, "order_advance_reclassed", asli)
    assert await asli(oid) == 300_000
    assert (await saldo_akun("2-1400", ent), await saldo_akun("1-1200", ent)) == (0, 700_000)
