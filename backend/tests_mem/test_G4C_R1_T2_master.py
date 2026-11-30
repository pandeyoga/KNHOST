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
