"""G4-C putaran perbaikan 1 — temuan Important T2 (master pemasok non-produk), diangkat dari probe peninjau
`probe-c1` P1–P4:

* (a) menonaktifkan pemasok non-produk lewat `PATCH /expense-vendors/{id}` `{"status": "inactive"}` butuh izin hapus
  `vendor_biaya.delete` (dulu cukup `vendor_biaya.update`);
* (b) `PATCH` / `DELETE /suppliers/{id}` atas pemasok non-produk tidak melewati izin `vendor_biaya.*` dan tidak memindah
  pemasok non-produk dari "semua PT";
* (c) penahan ubah jenis membaca status PO selesai yang sama dengan layar PO (`closed_short` = selesai);
* (d) pemilih pembelian tidak menerima pemasok non-produk: bawaan `GET /suppliers` = pemasok produk.
"""
import pytest

from core_utils import now_iso

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def vendor(klien, kepala_admin):
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Listrik R1 T2"})
    assert r.status_code == 200, r.text
    return r.json()


async def _h(akun, sesi, peran_tanpa_acuan, izin, label):
    return await sesi(await akun(await peran_tanpa_acuan(izin, label=label)))


async def test_G4C_R1_T2a_nonaktif_lewat_patch_butuh_izin_hapus(klien, akun, sesi, peran_tanpa_acuan, db, vendor):
    h = await _h(akun, sesi, peran_tanpa_acuan, {"vendor_biaya": ["view", "update"]}, "Ubah Pemasok Biaya R1")
    assert (await klien.delete(f"/api/expense-vendors/{vendor['id']}", headers=h)).status_code == 403
    r = await klien.patch(f"/api/expense-vendors/{vendor['id']}", headers=h, json={"status": "inactive"})
    assert r.status_code == 403 and "menonaktifkan" in r.text, r.text
    assert (await db.suppliers.find_one({"id": vendor["id"]}))["status"] != "inactive"
    r = await klien.patch(f"/api/expense-vendors/{vendor['id']}", headers=h, json={"notes": "kontrak 2027"})
    assert r.status_code == 200, r.text                                     # ubah biasa tetap `update`
    r = await klien.patch(f"/api/expense-vendors/{vendor['id']}", headers=h, json={"status": "dihapus"})
    assert r.status_code == 400, r.text


async def test_G4C_R1_T2b_pintu_pemasok_produk_tidak_mengubah_vendor_biaya(klien, kepala_admin, akun, sesi,
                                                                         peran_tanpa_acuan, db, vendor):
    h = await _h(akun, sesi, peran_tanpa_acuan, {"supplier": ["view", "update", "delete"]}, "Pembelian R1 T2b")
    r = await klien.patch(f"/api/suppliers/{vendor['id']}", headers=h,
                          json={"data": {"entity_id": KSC, "notes": "diubah pembelian",
                                         "bank": {"bank_name": "BCA", "account_no": "999"}}})
    assert r.status_code == 404, r.text                                    # sama dengan GET: tidak dikenal pintu ini
    assert (await klien.delete(f"/api/suppliers/{vendor['id']}", headers=h)).status_code == 404
    sup = await db.suppliers.find_one({"id": vendor["id"]}, {"_id": 0})
    assert (sup["entity_id"], sup.get("status")) == ("all", "active") and sup.get("notes") != "diubah pembelian"
    # pemegang `vendor_biaya.view` saja: terlihat, tetapi ubah/nonaktifkan butuh izin vendor_biaya yang setara
    h2 = await _h(akun, sesi, peran_tanpa_acuan, {"supplier": ["view", "update", "delete"], "vendor_biaya": ["view"]},
                  "Pembelian Lihat Biaya R1")
    r = await klien.patch(f"/api/suppliers/{vendor['id']}", headers=h2, json={"data": {"notes": "x"}})
    assert r.status_code == 403, r.text
    assert (await klien.delete(f"/api/suppliers/{vendor['id']}", headers=h2)).status_code == 403
    # Admin (memegang vendor_biaya.*) boleh mengubah, tetapi tidak memindah pemasok non-produk dari "semua PT"
    r = await klien.patch(f"/api/suppliers/{vendor['id']}", headers=kepala_admin, json={"data": {"entity_id": KSC}})
    assert r.status_code == 409 and "semua PT" in r.text, r.text
    r = await klien.patch(f"/api/suppliers/{vendor['id']}", headers=kepala_admin, json={"data": {"notes": "ok"}})
    assert r.status_code == 200 and r.json()["entity_id"] == "all", r.text


async def test_G4C_R1_T2c_po_closed_short_tidak_menahan_ubah_jenis(klien, kepala_admin, db):
    await db.suppliers.insert_one({"id": "sup_r1_t2c", "name": "Ekspedisi R1 T2c", "entity_id": KSC, "status": "active"})
    for i, st in enumerate(("closed_short", "completed", "cancelled", "rejected")):
        await db.purchase_orders.insert_one({"id": f"po_r1_t2c_{i}", "supplier_id": "sup_r1_t2c", "status": st,
                                             "entity_id": KSC, "created_at": now_iso()})
    p = (await klien.get("/api/suppliers/sup_r1_t2c/vendor-kind/preview", headers=kepala_admin)).json()
    assert not [x for x in p["penahan"] if x["jenis"] == "po"], p
    r = await klien.post("/api/suppliers/sup_r1_t2c/vendor-kind", headers=kepala_admin,
                         json={"vendor_kind": "non_produk", "reason": "ekspedisi = pemasok biaya"})
    assert r.status_code == 200, r.text


async def test_G4C_R1_T2d_bawaan_daftar_pemasok_hanya_produk(klien, kepala_admin, db, vendor):
    await db.suppliers.insert_one({"id": "sup_r1_t2d", "name": "Pabrik Benang R1", "entity_id": KSC, "status": "active"})
    ids = {s["id"] for s in (await klien.get("/api/suppliers", headers=kepala_admin)).json()}
    assert "sup_r1_t2d" in ids and vendor["id"] not in ids                 # pemilih pembelian: produk saja
    ids = {s["id"] for s in (await klien.get("/api/suppliers", headers=kepala_admin, params={"jenis": "semua"})).json()}
    assert {"sup_r1_t2d", vendor["id"]} <= ids                              # layar Keuangan (kontrabon) meminta semua
    assert (await klien.get("/api/suppliers", headers=kepala_admin, params={"jenis": "lain"})).status_code == 400
