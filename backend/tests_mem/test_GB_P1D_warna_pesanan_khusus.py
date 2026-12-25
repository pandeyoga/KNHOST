"""P1-D S-12 — warna milik satu pelanggan pada pesanan khusus memakai aturan yang sama dengan R&D dan master barang
(`color_lock_service.assert_can_use`): diperiksa saat pesanan dibuat, diajukan, dan saat motifnya diubah; pemilih warnanya hanya
menawarkan warna yang boleh dipakai pemesannya."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, uid

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db):
    from pembantu_plg import pelanggan
    dunia = await buat_dunia(db)
    pemilik, lain = await pelanggan(db, nama="Toko Kain Pemilik P1D"), await pelanggan(db, nama="Butik Lain P1D")
    warna = {"id": uid("col"), "code": f"KN-{uid('w')[-5:].upper()}", "name": "Merah Toko", "hex": "#AA1111", "status": "active", "system": "KN",
             "exclusive_customer_id": pemilik["id"], "exclusive_customer_name": pemilik["name"], "created_at": now_iso()}
    umum = {**warna, "id": uid("col"), "code": f"KN-{uid('w')[-5:].upper()}", "name": "Merah umum", "hex": "#AA1112",
            "exclusive_customer_id": "", "exclusive_customer_name": ""}
    await db.color_library.insert_many([dict(warna), dict(umum)])
    return {**dunia, "pemilik": pemilik, "lain": lain, "warna": warna, "umum": umum}


async def _buat(klien, h, d, cus, warna=None, **lain):
    butir = {"source_type": "parent_product", "source_template_id": d["tpl"], "request_types": ["labdip"], "quantity": 10, "unit": "meter",
             "description": "Kain merah", "color_targets": [warna] if warna else []}
    return await klien.post("/api/special-orders", headers=h, json={
        "customer_id": cus["id"], "entity_id": KSC, "title": "Kain merah", "expected_delivery": "2027-06-30", "items": [butir], **lain})


@pytest.mark.parametrize("cara", ["pustaka", "diketik"])
async def test_warna_milik_pelanggan_lain_ditolak(klien, kepala_admin, db, d, cara):
    isi = {"color_id": d["warna"]["id"]} if cara == "pustaka" else {"name": d["warna"]["code"].lower(), "hex": "#AA1111"}
    sebelum = await db.special_orders.count_documents({"customer_id": d["lain"]["id"]})
    r = await _buat(klien, kepala_admin, d, d["lain"], isi)
    assert r.status_code == 400 and "Toko Kain Pemilik P1D" in r.json()["detail"] and "Minta izin pakai" in r.json()["detail"], r.text
    assert await db.special_orders.count_documents({"customer_id": d["lain"]["id"]}) == sebelum


async def test_warna_di_spesifikasi_pesanan_ikut_diperiksa(klien, kepala_admin, d):
    r = await _buat(klien, kepala_admin, d, d["lain"], None, spec={"color_id": d["warna"]["id"]})
    assert r.status_code == 400 and "eksklusif" in r.json()["detail"], r.text


async def test_pemilik_dan_warna_umum_tetap_bisa(klien, kepala_admin, d):
    for cus, w in ((d["pemilik"], d["warna"]), (d["lain"], d["umum"])):
        r = await _buat(klien, kepala_admin, d, cus, {"color_id": w["id"]})
        assert r.status_code == 200 and r.json()["items"][0]["color_id"] == w["id"], r.text


async def test_draf_lama_diperiksa_saat_diajukan_dan_diubah_motifnya(klien, kepala_admin, db, d):
    r = await _buat(klien, kepala_admin, d, d["lain"], {"color_id": d["umum"]["id"]}, submit_for_approval=False)
    assert r.status_code == 200, r.text
    oid = r.json()["id"]
    lama = {"color_id": d["warna"]["id"], "code": d["warna"]["code"], "name": d["warna"]["name"]}   # tersimpan sebelum aturan ini berlaku
    await db.special_orders.update_one({"id": oid}, {"$set": {"items.0.color_id": lama["color_id"], "items.0.color_targets": [lama]}})
    r = await klien.post(f"/api/special-orders/{oid}/submit", headers=kepala_admin)
    assert r.status_code == 400 and "eksklusif" in r.json()["detail"], r.text
    assert (await db.special_orders.find_one({"id": oid}))["status"] == "draft"

    art = {"id": uid("dsg"), "code": "P1D-ART", "title": "Kawung", "status": "approved", "version": 1, "approved_version": 1,
           "entity_id": KSC, "files": [], "created_at": now_iso()}
    await db.design_gallery.insert_one(dict(art))
    await db.special_orders.update_one({"id": oid}, {"$set": {"status": "confirmed", "items.0.source_design_id": art["id"]}})
    r = await klien.post(f"/api/special-orders/{oid}/redesign", headers=kepala_admin, json={"reason": "garis lebih tipis"})
    assert r.status_code == 400 and "eksklusif" in r.json()["detail"], r.text
    assert await db.special_orders.count_documents({"redesign_of.special_order_id": oid}) == 0


async def _pilihan(klien, h, **params):
    r = await klien.get("/api/color-library", headers=h, params=params)
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()}


async def test_pemilih_warna_hanya_menawarkan_yang_boleh(klien, kepala_admin, d):
    w, u = d["warna"]["id"], d["umum"]["id"]
    assert {w, u} <= await _pilihan(klien, kepala_admin)                                    # Pustaka Warna sendiri tetap lengkap
    assert {w, u} <= await _pilihan(klien, kepala_admin, customer_id=d["pemilik"]["id"])
    for tujuan in (d["lain"]["id"], ""):                                                    # "" = belum ada pemesan / produk umum
        ada = await _pilihan(klien, kepala_admin, customer_id=tujuan)
        assert u in ada and w not in ada
    r = await klien.get("/api/color-library/nearest", headers=kepala_admin, params={"hex": "AA1111", "limit": 5, "customer_id": d["lain"]["id"]})
    assert r.json()["nearest_id"] == u and w not in {x["id"] for x in r.json()["results"]}


async def test_izin_yang_disetujui_membuka_warnanya_dan_dicabut_menutup_lagi(klien, kepala_admin, d):
    w, lain = d["warna"]["id"], d["lain"]["id"]
    r = await klien.post(f"/api/color-library/{w}/use-requests", headers=kepala_admin, json={"target_customer_id": lain, "reason": "Disetujui pemiliknya"})
    assert r.status_code == 200, r.text
    izin = r.json()["id"]
    assert (await _buat(klien, kepala_admin, d, d["lain"], {"color_id": w})).status_code == 400   # menunggu belum berarti boleh
    assert (await klien.post(f"/api/color-library/use-requests/{izin}/approve", headers=kepala_admin, json={})).status_code == 200
    assert w in await _pilihan(klien, kepala_admin, customer_id=lain)
    assert (await _buat(klien, kepala_admin, d, d["lain"], {"color_id": w})).status_code == 200
    assert (await klien.post(f"/api/color-library/use-requests/{izin}/revoke", headers=kepala_admin, json={"note": "dicabut"})).status_code == 200
    assert (await _buat(klien, kepala_admin, d, d["lain"], {"color_id": w})).status_code == 400
