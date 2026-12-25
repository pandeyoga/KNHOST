"""P1-C (butir 3) — dua orang menyimpan pengaturan yang sama: yang kedua diberi tahu siapa dan kapan, nilainya tidak tertimpa."""
import asyncio

import pytest

pytestmark = pytest.mark.anyio
KUNCI, LAIN = "payment.variance_tolerance_rupiah", "cutting.waste_limit_pct"


async def _simpan(klien, h, *butir):
    return await klien.put("/api/config/values", headers=h, json={"items": [{"key": KUNCI, "scope_type": "entity", "scope_id": "ent_ksc", "reason": "uji", **b} for b in butir]})


async def _nilai(klien, h, kunci=KUNCI, **p):
    r = await klien.get("/api/config/explain", headers=h, params={"key": kunci, "entity_id": "ent_ksc", **p})
    assert r.status_code == 200, r.text
    return r.json()["stored_value"]


@pytest.fixture(scope="module")
async def dua(akun, sesi, db):
    a, b = await akun("admin"), await akun("admin")
    await db.users.update_one({"id": a["id"]}, {"$set": {"name": "Rini Uji"}})
    return await sesi(a["email"]), await sesi(b["email"])


async def test_yang_kedua_diberi_tahu(klien, dua):
    a, b = dua
    awal = await _nilai(klien, b)
    assert (await _simpan(klien, a, {"value": 7000, "dilihat": awal})).status_code == 200
    r = await _simpan(klien, b, {"value": 9000, "dilihat": awal})
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert d["code"] == "ISIAN_USANG" and "Rini Uji" in d["message"] and "WIB" in d["message"] and d["terkini"] == {KUNCI: 7000}, d
    assert KUNCI not in d["message"] and await _nilai(klien, b) == 7000
    assert (await _simpan(klien, b, {"value": 9000, "dilihat": 7000})).status_code == 200
    # nilainya sudah sama dengan yang mau disimpan, atau layar lama tanpa penanda: diterima
    assert (await _simpan(klien, a, {"value": 9000, "dilihat": 7000})).status_code == 200
    assert (await _simpan(klien, a, {"value": 6000})).status_code == 200


async def test_beberapa_butir_semua_atau_tidak(klien, dua):
    a, b = dua
    kini, sisa = await _nilai(klien, a), await _nilai(klien, a, LAIN)
    r = await _simpan(klien, b, {"key": LAIN, "scope_type": "global", "scope_id": "", "value": float(sisa) + 1, "dilihat": sisa}, {"value": 8000, "dilihat": 1})
    assert r.status_code == 409 and list(r.json()["detail"]["terkini"]) == [KUNCI], r.text
    assert (await _nilai(klien, a), await _nilai(klien, a, LAIN)) == (kini, sisa)


async def test_bersamaan_satu_yang_tersimpan(klien, dua):
    a, b = dua
    kini = await _nilai(klien, a)
    hasil = await asyncio.gather(_simpan(klien, a, {"value": 11_000, "dilihat": kini}), _simpan(klien, b, {"value": 12_000, "dilihat": kini}))
    assert sorted(r.status_code for r in hasil) == [200, 409], [r.text for r in hasil]


async def test_kembali_ke_grup_dan_bawaan(klien, dua):
    a, b = dua
    kini = await _nilai(klien, a)
    isi = {"key": KUNCI, "scope_type": "entity", "scope_id": "ent_ksc", "reason": "uji"}
    for aksi in ("clear", "reset"):
        r = await klien.post(f"/api/config/values/{aksi}", headers=b, json={**isi, "dilihat": 1})
        assert r.status_code == 409, r.text
    assert await _nilai(klien, a) == kini
    assert (await klien.post("/api/config/values/clear", headers=b, json={**isi, "dilihat": kini})).status_code == 200


async def test_aturan_khusus_pelanggan(klien, dua, db):
    """Lapisan pelanggan: yang dibandingkan nilai khusus pelanggan itu; kosong = masih mengikuti PT."""
    a, b = dua
    await db.customers.insert_one({"id": "cus_p1c", "code": "P1C", "name": "Toko P1C", "entity_id": "ent_ksc", "status": "active"})
    s = {"scope_type": "customer", "scope_id": "cus_p1c"}
    assert (await _simpan(klien, a, {**s, "value": 1500, "dilihat": None})).status_code == 200
    r = await _simpan(klien, b, {**s, "value": 2500, "dilihat": None})
    assert r.status_code == 409 and "Rini Uji" in r.json()["detail"]["message"], r.text
    assert (await _simpan(klien, b, {**s, "value": 2500, "dilihat": 1500})).status_code == 200
