"""Satu kunci pendek per pesanan (`services/kunci_pesanan.py`). Balapan di MongoDB asli diuji terpisah saat dipakai."""
import asyncio

import pytest
from fastapi import HTTPException

from services import kunci_pesanan as kp


async def test_satu_orang_pada_satu_waktu(db):
    jejak = []

    async def kerja(nama):
        async with kp.kunci_pesanan("so_a", nama):
            jejak.append(f"masuk {nama}")
            await asyncio.sleep(0.05)
            jejak.append(f"keluar {nama}")

    await asyncio.gather(*(kerja(n) for n in ("koreksi", "faktur", "uang")))
    assert len(jejak) == 6
    for i in range(0, 6, 2):
        assert jejak[i].split()[1] == jejak[i + 1].split()[1]
    assert await db[kp.KOLEKSI].count_documents({}) == 0


async def test_penunggu_yang_kehabisan_waktu_dapat_sebabnya(db):
    async with kp.kunci_pesanan("so_b", "koreksi pesanan"):
        async def lain():
            async with kp.kunci_pesanan("so_b", "terbit faktur", tunggu=0.2):
                raise AssertionError("tidak boleh masuk")
        # konteks kosong = permintaan orang lain, bukan bagian dari blok ini
        import contextvars
        with pytest.raises(HTTPException) as e:
            await asyncio.create_task(lain(), context=contextvars.Context())
        assert e.value.status_code == 409 and e.value.detail["code"] == "SAGA_IN_PROGRESS"
        assert "koreksi pesanan" in e.value.detail["message"]


async def test_bersarang_dan_gather_lanjut_tanpa_menunggu(db):
    async def dalam():
        async with kp.kunci_pesanan("so_c", "terbit nota", tunggu=0):
            return kp.dipegang("so_c")

    async with kp.kunci_pesanan(["so_c", "so_d"], "koreksi pesanan"):
        assert await dalam() is True
        assert await asyncio.gather(dalam(), dalam()) == [True, True]
        assert await db[kp.KOLEKSI].count_documents({}) == 2   # yang dalam tidak melepas kunci yang luar
    assert kp.dipegang("so_c") is False
    assert await db[kp.KOLEKSI].count_documents({}) == 0


async def test_tugas_belakang_tidak_mengira_masih_memegang(db):
    mulai = asyncio.Event()

    async def belakang():
        await mulai.wait()
        return kp.dipegang("so_e")

    async with kp.kunci_pesanan("so_e", "kirim barang"):
        t = asyncio.create_task(belakang())
    mulai.set()
    assert await t is False


async def test_lepas_saat_galat_dan_tidak_mencabut_kunci_orang_lain(db):
    with pytest.raises(RuntimeError):
        async with kp.kunci_pesanan("so_f", "koreksi pesanan"):
            raise RuntimeError("uji")
    assert await db[kp.KOLEKSI].find_one({"_id": "so_f"}) is None
    async with kp.kunci_pesanan("so_f", "koreksi pesanan"):
        await db[kp.KOLEKSI].update_one({"_id": "so_f"}, {"$set": {"token": "orang_lain"}})
    assert (await db[kp.KOLEKSI].find_one({"_id": "so_f"}))["token"] == "orang_lain"


async def test_kunci_server_yang_mati_diambil_alih(db):
    await db[kp.KOLEKSI].insert_one({"_id": "so_g", "token": "mati", "aksi": "koreksi", "sampai": "2020-01-01T00:00:00+00:00"})
    async with kp.kunci_pesanan("so_g", "terbit faktur", tunggu=0):
        assert (await db[kp.KOLEKSI].find_one({"_id": "so_g"}))["aksi"] == "terbit faktur"


async def test_kunci_diperpanjang_selama_bekerja(db, monkeypatch):
    monkeypatch.setattr(kp, "PERPANJANG", 0.02)
    async with kp.kunci_pesanan("so_h", "koreksi pesanan"):
        awal = (await db[kp.KOLEKSI].find_one({"_id": "so_h"}))["sampai"]
        await asyncio.sleep(0.1)
        assert (await db[kp.KOLEKSI].find_one({"_id": "so_h"}))["sampai"] > awal
