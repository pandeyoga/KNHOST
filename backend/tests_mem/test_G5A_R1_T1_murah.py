"""G5-A putaran perbaikan 1 — T1 Minor (tinjauan per tugas).

  M-1  CAS `titipan_rev` hanya untuk PENGURANGAN titipan: penambahan (kelebihan kwitansi, kompensasi rollback, titipan
       dikembalikan saat batal) tidak boleh gagal 409 karena persaingan — dulu ikut bersyarat versi dan bisa 409 sesudah
       8 kali kalah, padahal `$inc` positif tidak pernah salah.
  M-2  PT kosong ditafsirkan SAMA oleh pembaca dan penulis: titipan PT pemilik data (dulu pembaca = jumlah semua PT,
       penulis = PT pemilik).
  M-3  Skrip `titipan_per_pt.py --batalkan` (alias `--undo`): hanya menghitung pembatalan yang benar-benar tertulis (CAS),
       hanya pemetaan buatan skrip, dan hanya bila PT pemilik masih sama dengan PT pemetaan.

    python -m pytest backend/tests_mem/test_G5A_R1_T1_murah.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException

pytestmark = pytest.mark.anyio

A, B = "ent_ksc", "ent_kanda"
REPO = Path(__file__).resolve().parents[2]


def _id(awal: str) -> str:
    return f"{awal}_g5r1m_{uuid.uuid4().hex[:8]}"


async def test_G5A_R1_T1_M1_penambahan_tidak_bersyarat_versi(db, aplikasi, monkeypatch):
    from services import customer_deposit_service as cds
    C = _id("cus")
    await db.customers.insert_one({"id": C, "name": "Toko M1", "entity_id": A, "status": "active",
                                   cds.FIELD_REV: 5})                                                 # FIXTURE
    asli = cds.baca

    async def basi(cid):   # pembaca selalu melihat versi lama (persaingan terus-menerus)
        c = await asli(cid)
        return {**(c or {}), cds.FIELD_REV: -1}

    monkeypatch.setattr(cds, "baca", basi)
    await cds.ubah(C, B, 70_000)                                     # penambahan: tidak boleh 409
    with pytest.raises(HTTPException) as e:
        await cds.ubah(C, B, -10_000)                                # pengurangan tetap bersyarat versi
    assert e.value.status_code == 409 and e.value.detail == cds.PESAN_BERSAING
    monkeypatch.setattr(cds, "baca", asli)
    c = await db.customers.find_one({"id": C}, {"_id": 0})
    assert cds.saldo_dari(c, B) == 70_000 and c[cds.FIELD_REV] == 6


async def test_G5A_R1_T1_M2_PT_kosong_seragam(db, aplikasi):
    from services import ar_receipt_service as ars
    from services import customer_deposit_service as cds
    C = _id("cus")
    await db.customers.insert_one({"id": C, "name": "Toko M2", "entity_id": A, "status": "active",
                                   "deposit_balance": 100_000.0, "titipan_per_pt": {B: 40_000.0}})   # FIXTURE
    assert await ars.get_deposit_balance(C, "") == 60_000            # PT kosong = PT pemilik (bukan jumlah 100.000)
    assert await ars.get_deposit_balance(C) == 100_000               # tanpa PT (None) = jumlah, keterangan saja
    c = await db.customers.find_one({"id": C}, {"_id": 0})
    assert cds.saldo_dari(c, "") == cds.saldo_dari(c, A) == 60_000
    with pytest.raises(HTTPException):
        await cds.ubah(C, "", -70_000)                               # penulis memakai angka yang sama
    await cds.ubah(C, "", -60_000)
    assert cds.saldo_dari(await db.customers.find_one({"id": C}, {"_id": 0}), A) == 0


async def test_G5A_R1_T1_M3_skrip_batalkan_aman(db, aplikasi):
    sys.path.insert(0, str(REPO / "backend" / "scripts"))
    import titipan_per_pt as skrip
    from services import customer_deposit_service as cds
    P, Q, R = _id("cus"), _id("cus"), _id("cus")
    await db.customers.insert_many([
        {"id": P, "name": "P", "entity_id": A, "status": "active", "deposit_balance": 50_000.0},
        {"id": Q, "name": "Q", "entity_id": A, "status": "active", "deposit_balance": 80_000.0},
        {"id": R, "name": "R", "entity_id": B, "status": "active", "deposit_balance": 10_000.0,
         "titipan_per_pt": {A: 10_000.0},
         "titipan_pemetaan": [{"pt": A, "amount": 10_000.0, "sebab": cds.SEBAB_GANTI_PEMILIK}]}])   # FIXTURE
    hasil = await skrip.terapkan((await skrip.lapor())["sidik"], oleh="uji")
    assert hasil["diubah"] >= 2
    await db.customers.update_one({"id": Q}, {"$set": {"entity_id": B}})   # PT pemilik Q berganti sesudah pemetaan
    out = await skrip.batalkan(apply=True)
    assert P in out["dicabut"] and Q not in out["dicabut"] and R not in out["dicabut"]
    assert {x["customer_id"] for x in out["dilewati"]} >= {Q}
    p = await db.customers.find_one({"id": P}, {"_id": 0})
    assert cds.saldo_dari(p, A) == 50_000 and not (p.get("titipan_per_pt") or {}).get(A)
    q = await db.customers.find_one({"id": Q}, {"_id": 0})
    assert q["titipan_per_pt"][A] == 80_000                          # tidak dipindah ke PT pemilik baru
    r = await db.customers.find_one({"id": R}, {"_id": 0})
    assert r["titipan_per_pt"][A] == 10_000                          # pemetaan "ganti PT pemilik" tidak dicabut skrip


def test_G5A_R1_T1_M3_opsi_batalkan():
    out = subprocess.run([sys.executable, str(REPO / "backend" / "scripts" / "titipan_per_pt.py"), "--help"],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert "--batalkan" in out.stdout and "jendela sepi" in out.stdout
