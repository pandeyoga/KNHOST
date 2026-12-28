"""VP-2 — satu perusahaan di buku beberapa PT memakai satu identitas dan satu kode singkat (`docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §0 nomor 5, §1.2).

    python -m pytest backend/tests_mem/test_VP2_pemasok_antar_pt.py -n 0 -q
"""
import pytest

pytestmark = pytest.mark.anyio
KF, ST = "ent_kanda", "ent_ksc"


@pytest.fixture(scope="module")
async def master(db, klien, sesi, akun):
    await db.system_settings.update_one({"scope": KF}, {"$set": {"katalog.pemasok_kedua": True}}, upsert=True)
    h = await sesi(await akun("admin", entitas=(ST, KF)), entitas=ST)
    r = await klien.post("/api/suppliers", headers=h, json={"name": "PT. GISTEX", "kode_singkat": "GSX", "entity_id": ST, "npwp": "01.111.222.3-444.000"})
    assert r.status_code == 200, r.text
    return {"h": h, "utama": r.json()}


def _galat(r):
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else d


async def _kembar(klien, h, **p):
    r = await klien.get("/api/suppliers/kembar", headers=h, params=p)
    assert r.status_code == 200, r.text
    return [(k["id"], k["kode_singkat"], k["pt"]) for k in r.json()["kembar"]]


async def test_ditawarkan_dari_nama_atau_npwp(klien, db, master, akun, sesi, peran_tanpa_acuan):
    h, u = master["h"], master["utama"]
    pt = (await db.business_entities.find_one({"id": ST}))["short_name"]
    assert await _kembar(klien, h, nama="Gistex", pt=KF) == [(u["id"], "GSX", pt)]
    assert await _kembar(klien, h, nama="Nama Lain Sama Sekali", npwp="011112223444000", pt=KF) == [(u["id"], "GSX", pt)]
    assert await _kembar(klien, h, nama="Gistex", pt=ST) == [], "sakelar PT itu mati: tidak ada yang ditawarkan"
    assert await _kembar(klien, h, nama="Suritex", pt=KF) == []
    # Pemasok PT yang tidak ditugaskan ke akun ini tidak disebut.
    lain = await sesi(await akun(await peran_tanpa_acuan({"supplier": ["view", "create"]}), entitas=(KF,)), entitas=KF)
    assert await _kembar(klien, lain, nama="Gistex", pt=KF) == []
    r = await klien.post("/api/suppliers", headers=lain, json={"name": "Gistex", "entity_id": KF, "sama_dengan": u["id"]})
    assert r.status_code == 404 and _galat(r) == "PEMASOK_TIDAK_ADA", r.text


async def test_pemasok_baru_memakai_kode_yang_sama(klien, db, master):
    from services import kode_produk_service as kps
    h, u = master["h"], master["utama"]
    r = await klien.post("/api/suppliers", headers=h, json={"name": "Gistex", "kode_singkat": "GSX", "entity_id": KF})
    assert r.status_code == 409, "tanpa disamakan, kode yang sama tetap ditolak"
    r = await klien.post("/api/suppliers", headers=h, json={"name": "Gistex", "entity_id": KF, "sama_dengan": u["id"]})
    assert r.status_code == 200 and r.json()["kode_singkat"] == "GSX" and r.json()["identitas_bersama"] == u["id"], r.text
    s = r.json()
    assert kps.identitas_pemasok(s) == kps.identitas_pemasok(u) == u["id"]
    assert (await db.klaim_kode_pemasok.find_one({"_id": "GSX"}))["identitas"] == u["id"]
    r = await klien.post("/api/suppliers", headers=h, json={"name": "Gistex", "entity_id": ST, "sama_dengan": u["id"]})
    assert r.status_code == 409 and _galat(r) == "PT_SAMA", r.text
    # Kode diganti sekali, kedua barisnya ikut (selama belum dipakai barang).
    r = await klien.patch(f"/api/suppliers/{s['id']}", headers=h, json={"data": {"kode_singkat": "GSY"}})
    assert r.status_code == 200, r.text
    assert {x["kode_singkat"] async for x in db.suppliers.find({"id": {"$in": [s["id"], u["id"]]}})} == {"GSY"}
    assert await db.klaim_kode_pemasok.find_one({"_id": "GSX"}) is None
    # Migrasi start tidak merusaknya.
    ragu = (await kps.migrasi_kode_pemasok_grup())["ragu"]
    assert not [x for x in ragu if "GSY" in str(x)], ragu


async def test_menyamakan_dan_melepas_yang_sudah_ada(klien, db, master):
    from services import kode_produk_service as kps
    h = master["h"]
    a = (await klien.post("/api/suppliers", headers=h, json={"name": "Suritex", "kode_singkat": "SRA", "entity_id": ST})).json()
    b = (await klien.post("/api/suppliers", headers=h, json={"name": "PT Suritex", "kode_singkat": "SRB", "entity_id": KF})).json()
    r = await klien.patch(f"/api/suppliers/{b['id']}", headers=h, json={"data": {"sama_dengan": a["id"]}})
    assert r.status_code == 200 and r.json()["kode_singkat"] == "SRA", r.text
    assert await db.klaim_kode_pemasok.find_one({"_id": "SRB"}) is None, "kode yang ditinggalkan bisa dipakai pemasok lain"
    r = await klien.patch(f"/api/suppliers/{b['id']}", headers=h, json={"data": {"sama_dengan": ""}})
    assert r.status_code == 200 and r.json()["kode_singkat"] == "" and "identitas_bersama" not in r.json(), r.text
    # Kode yang sudah dipakai barang tidak bisa diganti.
    await db.suppliers.update_one({"id": b["id"]}, {"$set": {"kode_singkat": "SRB"}})
    await db.products.insert_one({"id": "prod_vp2_srb", "sku": "KF-WV26000901-L-SRB-001-A", "supplier_id": b["id"]})
    r = await klien.patch(f"/api/suppliers/{b['id']}", headers=h, json={"data": {"sama_dengan": a["id"]}})
    assert r.status_code == 409 and _galat(r) == "IDENTITAS_SUDAH_DIPAKAI", r.text
    # Urutannya ditukar: yang kodenya sudah dipakai menjadi yang utama.
    r = await klien.patch(f"/api/suppliers/{a['id']}", headers=h, json={"data": {"sama_dengan": b["id"]}})
    assert r.status_code == 200 and r.json()["kode_singkat"] == "SRB", r.text
    assert kps.identitas_pemasok(await db.suppliers.find_one({"id": a["id"]})) == b["id"]
    grup = await db.suppliers.find_one({"group_entity_id": {"$gt": ""}})
    r = await klien.patch(f"/api/suppliers/{a['id']}", headers=h, json={"data": {"sama_dengan": grup["id"]}})
    assert r.status_code == 409 and _galat(r) == "PEMASOK_GRUP", r.text


async def test_rute_pemasok_lain_tidak_tertangkap(klien, master):
    """`/suppliers/kembar` bukan id pemasok; `/suppliers/{id}` tetap jalan."""
    r = await klien.get(f"/api/suppliers/{master['utama']['id']}", headers=master["h"])
    assert r.status_code == 200 and r.json()["name"]
