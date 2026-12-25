"""P1-G lanjutan — master pemasok dan mitra makloon: tulisan memakai pagar badan usaha yang sama dengan pembacaannya.

Baris bersama ("all") tetap boleh diubah pemegang izinnya. Dokumen disisip langsung (FIXTURE, bukan alur).
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"


@pytest.fixture(scope="module")
async def orang(akun, sesi, peran_tanpa_acuan):
    peran = await peran_tanpa_acuan({"supplier": ["view", "create", "update", "delete"], "makloon": ["view", "create", "update", "delete"],
                                     "product": ["view"]})
    return {"ksc": await sesi(await akun(peran, entitas=(KSC,))), "kanda": await sesi(await akun(peran, entitas=(KANDA,)), entitas=KANDA)}


async def _mitra(db, koleksi: str, ent: str) -> str:
    mid = f"mit_{uuid.uuid4().hex[:8]}"
    await db[koleksi].insert_one({"id": mid, "code": mid.upper(), "entity_id": ent, "name": f"Mitra {mid}", "status": "active", "phone": "",
                                  "created_at": now_iso(), "updated_at": now_iso()})
    return mid


@pytest.mark.parametrize("koleksi", ["suppliers", "makloons"])
async def test_mitra_badan_usaha_lain_tidak_bisa_diubah(klien, db, orang, koleksi):
    milik = await _mitra(db, koleksi, KSC)
    jalur = f"/api/{koleksi}/{milik}"
    r = await klien.patch(jalur, json={"data": {"notes": "Diganti"}}, headers=orang["kanda"])
    assert r.status_code == 404 and milik not in r.text, r.text
    assert (await klien.delete(jalur, headers=orang["kanda"])).status_code == 404
    d = await db[koleksi].find_one({"id": milik})
    assert (d.get("notes"), d["status"]) == (None, "active")
    assert (await klien.patch(jalur, json={"data": {"notes": "Baru"}}, headers=orang["ksc"])).status_code == 200
    assert (await klien.delete(jalur, headers=orang["ksc"])).status_code == 200
    bersama = await _mitra(db, koleksi, "all")
    assert (await klien.patch(f"/api/{koleksi}/{bersama}", json={"data": {"notes": "Baru"}}, headers=orang["kanda"])).status_code == 200


@pytest.mark.parametrize("koleksi", ["suppliers", "makloons"])
async def test_mitra_tidak_dipindah_atau_dibuat_di_badan_usaha_lain(klien, db, orang, koleksi):
    milik = await _mitra(db, koleksi, KANDA)
    jalur = f"/api/{koleksi}/{milik}"
    r = await klien.patch(jalur, json={"data": {"entity_id": KSC}}, headers=orang["kanda"])
    assert r.status_code == 403, r.text
    assert (await db[koleksi].find_one({"id": milik}))["entity_id"] == KANDA
    nama = f"Titipan {uuid.uuid4().hex[:8]}"
    r = await klien.post(f"/api/{koleksi}", json={"name": nama, "entity_id": KSC}, headers=orang["kanda"])
    assert r.status_code == 403, r.text
    assert await db[koleksi].count_documents({"name": nama}) == 0
    r = await klien.post(f"/api/{koleksi}", json={"name": nama, "entity_id": KANDA}, headers=orang["kanda"])
    assert r.status_code == 200, r.text


async def test_harga_pemasok_dan_rapor_mitra_badan_usaha_lain(klien, db, orang):
    sid, mid = await _mitra(db, "suppliers", KSC), await _mitra(db, "makloons", KSC)
    r = await klien.post(f"/api/suppliers/{sid}/price-list", json={"product_id": "prod_x", "price": 1000}, headers=orang["kanda"])
    assert r.status_code == 404 and "Produk" not in r.text, r.text
    assert await db.supplier_price_lists.count_documents({"supplier_id": sid}) == 0
    assert (await klien.get(f"/api/makloons/{mid}/scorecard", headers=orang["kanda"])).status_code == 404
    assert (await klien.get(f"/api/makloons/{mid}/scorecard", headers=orang["ksc"])).status_code == 200
