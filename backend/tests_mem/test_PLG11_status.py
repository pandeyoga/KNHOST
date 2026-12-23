"""PLG-T11 — status pelanggan (`active | inactive | merged`) konsisten di pemilih, daftar, antrean, dan pihak jurnal.

Lingkungan B (database tiruan). Toko disisip langsung lewat `pembantu_plg.pelanggan`.
"""
from __future__ import annotations

import pytest

from pembantu_plg import pelanggan

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def toko(db, kepala_admin):
    t = {"aktif": await pelanggan(db, nama="Toko Aktif PLG11", id="cus_plg11_aktif", phone="6281300011001"),
         "nonaktif": await pelanggan(db, nama="Toko Nonaktif PLG11", id="cus_plg11_off", status="inactive",
                                     phone="6281300011002"),
         "gabung": await pelanggan(db, nama="Toko Gabung PLG11", id="cus_plg11_merged", status="merged",
                                   phone="6281300011003"),
         "lama": await pelanggan(db, nama="Toko Lama PLG11", id="cus_plg11_blocked", status="blocked",
                                 phone="6281300011004")}
    return t


# Hitungan tangan: 4 toko — aktif, nonaktif, merged, blocked(lama). Pemilih = {aktif, blocked} (blocked = aktif).
async def test_PLG11_U1_pemilih_tanpa_nonaktif_merged(klien, kepala_admin, toko):
    r = await klien.get("/api/customers", params={"for_order": "true"}, headers=kepala_admin)
    assert r.status_code == 200, r.text
    baris = {c["id"]: c for c in r.json()}
    assert toko["aktif"]["id"] in baris and toko["lama"]["id"] in baris
    assert toko["nonaktif"]["id"] not in baris and toko["gabung"]["id"] not in baris
    assert all("status" in c for c in baris.values())
    assert all("default_payment_term" not in c for c in baris.values())


async def test_PLG11_U1b_pemilih_dasbor(klien, kepala_admin, toko):
    r = await klien.get("/api/dashboard", headers=kepala_admin)
    assert r.status_code == 200, r.text
    ids = {c["id"] for c in (r.json().get("customers") or [])}
    # tidak hampa: toko aktif dan toko lama (`blocked` = aktif) tetap ada; nonaktif & digabung tersaring
    assert toko["aktif"]["id"] in ids and toko["lama"]["id"] in ids
    assert toko["nonaktif"]["id"] not in ids and toko["gabung"]["id"] not in ids


async def test_PLG11_U2_daftar_bawaan_tanpa_merged(klien, kepala_admin, toko):
    r = await klien.get("/api/customers", headers=kepala_admin)
    ids = {c["id"] for c in r.json()}
    assert toko["gabung"]["id"] not in ids and toko["nonaktif"]["id"] in ids and toko["aktif"]["id"] in ids
    r = await klien.get("/api/customers", params={"status": "merged"}, headers=kepala_admin)
    assert {c["id"] for c in r.json()} >= {toko["gabung"]["id"]}
    assert toko["aktif"]["id"] not in {c["id"] for c in r.json()}
    r = await klien.get("/api/customers", params={"status": "inactive"}, headers=kepala_admin)
    assert toko["nonaktif"]["id"] in {c["id"] for c in r.json()}


async def test_PLG11_U3_antrean_tanpa_sales(db, toko):
    from services import work_desk_service as wds
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    antre = next(q for q in (await wds.sales_admin_desk(adm, {"entity_id": KSC}, [KSC]))["queues"]
                 if q["id"] == "pelanggan_tanpa_sales")
    ids = {r["ref_id"] for r in antre["rows"]}
    assert toko["aktif"]["id"] in ids                      # aktif tanpa sales → masuk
    assert toko["gabung"]["id"] not in ids and toko["nonaktif"]["id"] not in ids


async def test_PLG11_U4_pihak_jurnal_merged_ditolak(toko):
    from services import gl_service as gl
    assert await gl.pihak_milik_pt("pelanggan", toko["gabung"]["id"], KSC) is None
    assert await gl.pihak_milik_pt("pelanggan", toko["nonaktif"]["id"], KSC) is None
    assert (await gl.pihak_milik_pt("pelanggan", toko["aktif"]["id"], KSC))["id"] == toko["aktif"]["id"]


# ═══ PLG-AKHIR (M5) — toko `blocked` lama diperlakukan seperti aktif: bisa dinonaktifkan; "aktif" = tanpa perubahan ═
async def test_PLG11_U5_blocked_lama_bisa_dinonaktifkan(klien, kepala_admin, db):
    lama = await pelanggan(db, nama="Toko Blokir Lama PLG11", id="cus_plg11_blk2", status="blocked", phone="6281300011005")
    r = await klien.patch(f"/api/customers/{lama['id']}", headers=kepala_admin, json={"data": {"status": "inactive"}})
    assert r.status_code == 200, r.text   # dulu 400 "Plafon dan blokir kredit diubah lewat pengajuan perubahan kredit."
    assert (await db.customers.find_one({"id": lama["id"]}, {"_id": 0}))["status"] == "inactive"
    lama2 = await pelanggan(db, nama="Toko Blokir Dua PLG11", id="cus_plg11_blk3", status="blocked", phone="6281300011006")
    r = await klien.patch(f"/api/customers/{lama2['id']}", headers=kepala_admin, json={"data": {"status": "active"}})
    assert r.status_code == 200, r.text
    assert (await db.customers.find_one({"id": lama2["id"]}, {"_id": 0}))["status"] == "blocked"   # dibaca aktif
