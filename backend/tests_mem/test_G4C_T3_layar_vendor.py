"""G4-C T3 (VB-1) — pendukung layar Vendor Non-produk: pilihan akun beban (`/expense-vendors/meta`) dan unduhan Pusat
Export (tombol baku Unduh daftar). Dataset `suppliers` (Pembelian) tidak lagi memuat vendor non-produk; dataset
`expense_vendors` (izin `vendor_biaya.view`) hanya memuat vendor non-produk.
"""
import pytest

from core_utils import now_iso


@pytest.fixture(scope="module")
async def data(db):
    await db.suppliers.insert_many([
        {"id": "sup_t3_atk", "code": "SUP-T3A", "name": "ATK T3", "entity_id": "all", "status": "active",
         "vendor_kind": "non_produk", "created_at": now_iso()},
        {"id": "sup_t3_kain", "code": "SUP-T3K", "name": "Kain T3", "entity_id": "ent_ksc", "status": "active",
         "created_at": now_iso()}])
    return True


async def test_G4C_T3_U1_pilihan_akun_beban(klien, kepala_admin, data):
    r = await klien.get("/api/expense-vendors/meta", headers=kepala_admin)
    assert r.status_code == 200, r.text
    kode = {a["code"] for a in r.json()["akun_beban"]}
    assert "6-4100" in kode and "6-4700" in kode and not any(k.startswith(("1-", "2-", "4-")) for k in kode)


async def _ids(klien, h, dataset):
    r = await klien.post("/api/export-center/preview", headers=h,
                         json={"dataset": dataset, "columns": ["code", "name"], "entity_scope": "all", "limit": 200})
    assert r.status_code == 200, r.text
    return {row.get("code") for row in r.json()["rows"]}


async def test_G4C_T3_U2_unduhan_terpisah_per_jenis(klien, kepala_admin, data):
    produk = await _ids(klien, kepala_admin, "suppliers")
    biaya = await _ids(klien, kepala_admin, "expense_vendors")
    assert "SUP-T3K" in produk and "SUP-T3A" not in produk
    assert "SUP-T3A" in biaya and "SUP-T3K" not in biaya
