"""G7-T3 bagian A — rekening kas/bank dan buku besar tidak pernah berselisih.

* U1  saldo awal rekening = jurnalnya, sesudah tiap langkah: koreksi berkali-kali, jurnalnya dibalik, disimpan lagi.
* U2  rekening yang terlanjur berselisih (jurnalnya dibalik sebelum perbaikan ini) lurus lagi saat nilai yang sama disimpan.
* U3  server mati di tengah koreksi, pembalikan, atau pembuatan rekening: diteruskan pelanjut, jurnalnya tetap satu.
* U4  isi akun sementara dipindahkan paling banyak sebesar sisanya, juga bila ditekan dua orang bersamaan.

Balapan sungguhan dan `kill -9` dijalankan terpisah di MongoDB asli (`scripts/uji_mati/bank_awal.py`).
"""
from __future__ import annotations

import asyncio
import itertools
from typing import Any, Dict

import pytest

from pembantu import AKTOR_UJI, jurnal, pt_uji, saldo_akun
from pembantu_bsk import uid

pytestmark = pytest.mark.anyio
_no = itertools.count(1)


async def _pt() -> str:
    from services.entity_lifecycle_service import invalidate_status_cache
    e = await pt_uji(f"G7T3A{next(_no)}")
    invalidate_status_cache()
    return e


async def _buat(klien, kepala, ent: str, awal: float) -> Dict[str, Any]:
    r = await klien.post("/api/bank-accounts", headers=kepala, json={
        "name": f"Bank {uid('r')}", "account_type": "bank", "bank_name": "BCA", "account_number": uid("no"),
        "entity_id": ent, "opening_balance": awal})
    assert r.status_code == 200, r.text
    return r.json()


async def _cocok(db, rid: str, ent: str, nilai: float) -> None:
    rek = await db.bank_accounts.find_one({"id": rid})
    assert (rek["opening_balance"], await saldo_akun("1-1100", ent)) == (nilai, nilai)
    assert "saga_lock" not in rek


async def _jurnal_awal(db, rid: str):
    return await db.journal_entries.find({"source_type": {"$in": ["bank_opening_balance", "bank_opening_adjustment"]},
                                          "source_id": {"$regex": f"^{rid}"}}, {"_id": 0}).sort("number", 1).to_list(None)


async def _ubah(klien, kepala, rid: str, nilai: float):
    from db import db
    return await klien.patch(f"/api/bank-accounts/{rid}", headers=kepala, json={
        "opening_balance": nilai, "dilihat": {"opening_balance": (await db.bank_accounts.find_one({"id": rid})).get("opening_balance")}})   # P1-C


async def _balik(klien, kepala, je: str, alasan: str = "salah ketik saldo awal"):
    from services.book_date import tanggal_buku
    return await klien.post(f"/api/gl/journal/{je}/reverse", headers=kepala,
                            json={"date": tanggal_buku(), "reason": alasan})


# ── U1 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("awal", [100_000, 0])
async def test_G7T3_A1_U1_saldo_rekening_sama_dengan_buku(klien, db, sesi, awal):
    ent = await _pt()
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)
    rek = await _buat(klien, kepala, ent, awal)
    await _cocok(db, rek["id"], ent, awal)
    for nilai in (150_000, 170_000, 120_000):
        assert (await _ubah(klien, kepala, rek["id"], nilai)).status_code == 200
        await _cocok(db, rek["id"], ent, nilai)
    js = await _jurnal_awal(db, rek["id"])
    koreksi = [j for j in js if j["source_type"] == "bank_opening_adjustment"]
    # dibalik: yang terakhir (−50.000), lalu yang di tengah (+20.000)
    r = await _balik(klien, kepala, koreksi[2]["id"])
    assert r.status_code == 200, r.text
    await _cocok(db, rek["id"], ent, 170_000)
    assert (await _balik(klien, kepala, koreksi[1]["id"])).status_code == 200
    await _cocok(db, rek["id"], ent, 150_000)
    # menyimpan nilai yang sama tidak menambah jurnal, menyimpan nilai lain menjurnal selisih yang benar
    n = len(await _jurnal_awal(db, rek["id"]))
    assert (await _ubah(klien, kepala, rek["id"], 150_000)).status_code == 200
    assert len(await _jurnal_awal(db, rek["id"])) == n
    assert (await _ubah(klien, kepala, rek["id"], 175_000)).status_code == 200
    await _cocok(db, rek["id"], ent, 175_000)
    # semua jurnalnya dibalik satu per satu: rekening kembali nol, dan masih bisa diisi lagi
    for j in await _jurnal_awal(db, rek["id"]):
        if not j.get("reversed"):
            assert (await _balik(klien, kepala, j["id"])).status_code == 200
    await _cocok(db, rek["id"], ent, 0)
    assert (await _ubah(klien, kepala, rek["id"], 90_000)).status_code == 200
    await _cocok(db, rek["id"], ent, 90_000)
    # riwayat rekening menyebut perubahan yang datang dari pembalikan jurnal
    riwayat = await db.bank_account_changes.find({"account_id": rek["id"], "changes.field": "opening_balance"}).to_list(None)
    assert any("dibalik" in (c.get("reason") or "") for c in riwayat)


async def test_G7T3_A1_U1b_balik_dua_kali_dan_periode_tertutup(klien, db, sesi):
    from pembantu import tutup_periode
    ent = await _pt()
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)
    rek = await _buat(klien, kepala, ent, 80_000)
    await tutup_periode(ent, "2025-12")
    je = (await _jurnal_awal(db, rek["id"]))[0]
    r = await klien.post(f"/api/gl/journal/{je['id']}/reverse", headers=kepala, json={"date": "2025-12-31", "reason": "uji tutup"})
    assert r.status_code in (400, 409)
    await _cocok(db, rek["id"], ent, 80_000)
    jawab = await asyncio.gather(*[_balik(klien, kepala, je["id"]) for _ in range(3)])
    assert sorted(r.status_code for r in jawab)[0] == 200 and [r.status_code for r in jawab].count(200) == 1
    await _cocok(db, rek["id"], ent, 0)


# ── U2 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_G7T3_A1_U2_selisih_lama_lurus_saat_nilai_sama_disimpan(klien, db, sesi):
    ent = await _pt()
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)
    rek = await _buat(klien, kepala, ent, 100_000)
    assert (await _ubah(klien, kepala, rek["id"], 150_000)).status_code == 200
    je = (await _jurnal_awal(db, rek["id"]))[-1]
    assert (await _balik(klien, kepala, je["id"])).status_code == 200
    # keadaan yang ditinggalkan versi sebelumnya: jurnalnya dibalik, rekeningnya tidak ikut
    await db.bank_accounts.update_one({"id": rek["id"]}, {"$set": {"opening_balance": 150_000.0}})
    assert await saldo_akun("1-1100", ent) == 100_000
    # nama saja yang diubah: saldo awalnya tidak ikut dijurnal diam-diam
    r = await klien.patch(f"/api/bank-accounts/{rek['id']}", headers=kepala, json={"name": "Bank Baru"})
    assert r.status_code == 200 and await saldo_akun("1-1100", ent) == 100_000
    assert (await _ubah(klien, kepala, rek["id"], 150_000)).status_code == 200
    await _cocok(db, rek["id"], ent, 150_000)
    n = len(await _jurnal_awal(db, rek["id"]))
    assert (await _ubah(klien, kepala, rek["id"], 150_000)).status_code == 200
    assert len(await _jurnal_awal(db, rek["id"])) == n


# ── U3 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
class Mati(BaseException):
    """Proses mati: tidak ada `except Exception` yang sempat berjalan."""


async def _tuakan(db, rid: str) -> None:
    await db.bank_accounts.update_one({"id": rid}, {"$set": {"saga_lock.started_at": "2000-01-01T00:00:00+00:00"}})
    await db.order_work_locks.delete_many({})


@pytest.mark.parametrize("titik", ["sebelum_jurnal", "sesudah_jurnal"])
@pytest.mark.parametrize("aksi", ["ubah", "balik"])
async def test_G7T3_A1_U3_mati_di_tengah_diteruskan(klien, db, sesi, monkeypatch, aksi, titik):
    from services import bank_service as bs, gl_service as gl
    from services import niat
    from services.book_date import tanggal_buku
    ent = await _pt()
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)
    rek = await _buat(klien, kepala, ent, 100_000)
    assert (await _ubah(klien, kepala, rek["id"], 150_000)).status_code == 200
    je = (await _jurnal_awal(db, rek["id"]))[-1]
    asli = gl._insert_entry

    async def putus(*a, **k):
        if titik == "sesudah_jurnal":
            await asli(*a, **k)
        raise Mati()
    monkeypatch.setattr(gl, "_insert_entry", putus)
    with pytest.raises(Mati):
        if aksi == "ubah":
            await bs.update_account(rek["id"], {"opening_balance": 130_000}, actor=AKTOR_UJI)
        else:
            await gl.reverse_entry(je["id"], tanggal_buku(), "salah ketik saldo", AKTOR_UJI)
    monkeypatch.setattr(gl, "_insert_entry", asli)
    assert "niat" in (await db.bank_accounts.find_one({"id": rek["id"]}))["saga_lock"]
    await _tuakan(db, rek["id"])
    await niat.lanjutkan_kunci("bank_accounts", rek["id"])
    await _cocok(db, rek["id"], ent, 130_000 if aksi == "ubah" else 100_000)
    # diulang orang sebelum pelanjut jalan: hasilnya sama
    n = len(await _jurnal_awal(db, rek["id"]))
    assert (await _ubah(klien, kepala, rek["id"], 130_000 if aksi == "ubah" else 100_000)).status_code == 200
    assert len(await _jurnal_awal(db, rek["id"])) == n


async def test_G7T3_A1_U3b_orang_mengulang_tanpa_menunggu_pelanjut(klien, db, sesi, monkeypatch):
    """Yang memegang kunci rekening tahu proses sebelumnya sudah mati: tidak disuruh menunggu sepuluh menit."""
    from services import bank_service as bs, gl_service as gl
    ent = await _pt()
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)
    rek, asli = await _buat(klien, kepala, ent, 100_000), gl._insert_entry

    async def putus(*a, **k):
        await asli(*a, **k)
        raise Mati()
    monkeypatch.setattr(gl, "_insert_entry", putus)
    with pytest.raises(Mati):
        await bs.update_account(rek["id"], {"opening_balance": 130_000}, actor=AKTOR_UJI)
    monkeypatch.setattr(gl, "_insert_entry", asli)
    await db.order_work_locks.delete_many({})
    # P1-C — perubahan yang mati itu dirampungkan dulu, jadi angka di layar pengulang sudah usang: ia diberi tahu, lalu ulangannya masuk.
    r = await _ubah(klien, kepala, rek["id"], 140_000)
    assert r.status_code == 409 and r.json()["detail"]["terkini"] == {"opening_balance": 130_000}, r.text
    assert (await _ubah(klien, kepala, rek["id"], 140_000)).status_code == 200
    await _cocok(db, rek["id"], ent, 140_000)


@pytest.mark.parametrize("titik", ["sebelum_jurnal", "sesudah_jurnal"])
async def test_G7T3_A1_U3c_rekening_baru_mati_di_tengah(klien, db, sesi, monkeypatch, titik):
    from services import gl_service as gl, niat
    ent = await _pt()
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)
    asli = gl._insert_entry

    async def putus(*a, **k):
        if titik == "sesudah_jurnal":
            await asli(*a, **k)
        raise Mati()
    monkeypatch.setattr(gl, "_insert_entry", putus)
    with pytest.raises(BaseException):
        await _buat(klien, kepala, ent, 75_000)
    monkeypatch.setattr(gl, "_insert_entry", asli)
    rek = await db.bank_accounts.find_one({"entity_id": ent})
    await _tuakan(db, rek["id"])
    await niat.lanjutkan_kunci("bank_accounts", rek["id"])
    await _cocok(db, rek["id"], ent, 75_000)
    assert len(await _jurnal_awal(db, rek["id"])) == 1
    assert (await _ubah(klien, kepala, rek["id"], 60_000)).status_code == 200
    await _cocok(db, rek["id"], ent, 60_000)


# ── U4 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _pindah(klien, kepala, ent: str, nilai: float, sisi: str = "credit", **k):
    return await klien.post("/api/gl/suspense/reclass", headers=kepala, json={
        "amount": nilai, "side": sisi, "target_account": "4-9000", "note": "uji", "entity_id": ent, **k})


async def test_G7T3_A2_U4_pindah_tidak_melebihi_sisa(klien, db, sesi):
    from services.book_date import tanggal_buku
    from services.gl_service import suspense_balance
    ent = await _pt()
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)
    r = await _pindah(klien, kepala, ent, 1)
    assert r.status_code == 400 and "sudah kosong" in r.json()["detail"], r.text
    await jurnal(ent, "2026-10-20", [("1-1100", 100_000, 0), ("1-9999", 0, 100_000)], "kas tak dikenal", uid("s"))
    assert (await _pindah(klien, kepala, ent, 30_000)).status_code == 200                      # sebagian
    r = await _pindah(klien, kepala, ent, 70_000.01)                                            # melebihi
    assert r.status_code == 400 and "70.000" in r.json()["detail"], r.text
    r = await _pindah(klien, kepala, ent, 10_000, sisi="debit")                                 # arah terbalik
    assert r.status_code == 400 and "kredit" in r.json()["detail"], r.text
    assert (await _pindah(klien, kepala, ent, 70_000)).status_code == 200                       # habis
    assert await suspense_balance(ent) == 0
    # tanggal mundur: sisa pada tanggal itu ada, tetapi sudah dipindahkan belakangan
    r = await _pindah(klien, kepala, ent, 100_000, date="2026-10-21")
    assert r.status_code == 400, r.text
    # masuk hari ini, dipindahkan bertanggal sebelum ada isi apa pun
    await jurnal(ent, tanggal_buku(), [("1-1100", 40_000, 0), ("1-9999", 0, 40_000)], "kas tak dikenal", uid("s"))
    assert (await _pindah(klien, kepala, ent, 40_000, date="2026-10-19")).status_code == 400
    assert (await _pindah(klien, kepala, ent, 40_000)).status_code == 200
    # sisi debit (kas keluar tak dikenal)
    await jurnal(ent, tanggal_buku(), [("1-9999", 25_000, 0), ("1-1100", 0, 25_000)], "kas tak dikenal", uid("s"))
    assert (await _pindah(klien, kepala, ent, 25_000.5, sisi="debit")).status_code == 400
    assert (await _pindah(klien, kepala, ent, 25_000, sisi="debit")).status_code == 200
    assert await suspense_balance(ent) == 0


@pytest.mark.parametrize("nilai,berhasil", [(100_000, 1), (40_000, 2)])
async def test_G7T3_A2_U4b_bersamaan_tidak_melebihi_sisa(klien, db, sesi, monkeypatch, nilai, berhasil):
    from services import gl_service as gl
    ent = await _pt()
    kepala = await sesi("admin@kainnusantara.id", entitas=ent)
    await jurnal(ent, "2026-10-20", [("1-1100", 100_000, 0), ("1-9999", 0, 100_000)], "kas tak dikenal", uid("s"))
    asli = gl.assert_no_control_accounts

    async def lambat(*a, **k):
        await asyncio.sleep(0.03)
        return await asli(*a, **k)
    monkeypatch.setattr(gl, "assert_no_control_accounts", lambat)
    jawab = await asyncio.gather(*[_pindah(klien, kepala, ent, nilai) for _ in range(5)])
    assert [r.status_code for r in jawab].count(200) == berhasil, [r.text for r in jawab]
    assert await gl.suspense_balance(ent) == -(100_000 - berhasil * nilai)
