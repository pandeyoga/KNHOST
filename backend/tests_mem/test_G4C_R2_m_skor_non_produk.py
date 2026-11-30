"""G4-C putaran perbaikan 2 — murah: tab Skor kartu pemasok NON-PRODUK tidak lagi 404 berkalimat salah ("Supplier tidak
ditemukan" padahal pemasoknya ada). Pemasok non-produk tidak dinilai skor (tanpa PO/penerimaan, U7): jawaban 200
`has_data False`, `applicable False`, berkalimat. Pemasok yang memang tidak ada tetap 404; tanpa izin vendor biaya tetap
404 (penahan T2)."""
import pytest

from services import config_resolver as resolver

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def vid(klien, kepala_admin):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R2")
    return (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir R2 Skor"})).json()["id"]


async def test_G4C_R2_skor_non_produk_berkalimat(klien, kepala_admin, vid):
    r = await klien.get(f"/api/suppliers/{vid}/scorecard", headers=kepala_admin)
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["supplier_id"], d["has_data"], d["applicable"]) == (vid, False, False), d
    assert "non-produk" in d["message"] and "tidak ditemukan" not in d["message"], d
    assert (await klien.get("/api/suppliers/sup_r2_tidak_ada/scorecard", headers=kepala_admin)).status_code == 404
