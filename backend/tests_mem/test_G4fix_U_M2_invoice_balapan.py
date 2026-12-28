"""Perbaikan tinjauan akhir G4 (kursi uang) M-2 — balapan nomor invoice tagihan biaya → 409 berkalimat, bukan 500.

`expense_bill_service.buat` / `ubah` memeriksa nomor invoice kembar (`isi_tagihan.tolak_nomor_ganda`) lalu menulis; dua pembuat
bersamaan (kunci idempoten berbeda) lolos pemeriksaan yang sama dan yang kalah ditolak indeks unik `uq_supplier_invoice`
(`DuplicateKeyError`). Dulu tidak ditangkap → 500; `POST /vendor-bills` sudah menangkapnya (PK-05 SL-12).

Database tiruan tidak memasang indeks unik parsial produksi: modul ini memasang indeks unik setara (tanpa saring
status) dan meniru "kalah balapan" dengan melewati pemeriksaan awal (`tolak_nomor_ganda` no-op), persis keadaan proses
yang membaca sebelum pemenang menulis.
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Jasa kurir dokumen", "expense_account_code": "6-4100", "amount": 150000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-fix M-2")
    await db.vendor_bills.create_index([("entity_id", 1), ("supplier_id", 1), ("supplier_invoice_no", 1)],
                                       name="uq_supplier_invoice_uji", unique=True)
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir M2"})
    assert r.status_code == 200, r.text
    return {"vid": r.json()["id"], "h": {**kepala_admin, "X-Entity-Id": KSC}}


def _isi(vid, inv):
    return {"vendor_id": vid, "supplier_invoice_no": inv, "bill_date": now_iso()[:10], "lines": BARIS,
            "tax_mode": "non_ppn"}


@pytest.fixture
def lewati_cek_awal(monkeypatch):
    from services import isi_tagihan

    async def _lolos(*_a, **_k):
        return None
    monkeypatch.setattr(isi_tagihan, "tolak_nomor_ganda", _lolos)


async def test_G4fix_M2_buat_kalah_balapan_409(klien, db, siap, lewati_cek_awal):
    r = await klien.post("/api/expense-bills", headers=siap["h"], json=_isi(siap["vid"], "INV-M2-1"))
    assert r.status_code == 200, r.text
    n = await db.vendor_bills.count_documents({})
    r = await klien.post("/api/expense-bills", headers=siap["h"], json=_isi(siap["vid"], "INV-M2-1"))
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "No. invoice pemasok “INV-M2-1” sudah pernah ditagihkan."
    assert await db.vendor_bills.count_documents({}) == n


async def test_G4fix_M2_ubah_kalah_balapan_409(klien, db, siap, lewati_cek_awal):
    r = await klien.post("/api/expense-bills", headers=siap["h"], json=_isi(siap["vid"], "INV-M2-2"))
    assert r.status_code == 200, r.text
    r = await klien.post("/api/expense-bills", headers=siap["h"], json=_isi(siap["vid"], "INV-M2-3"))
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    r = await klien.patch(f"/api/expense-bills/{bid}", headers=siap["h"], json=_isi(siap["vid"], "INV-M2-2"))
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "No. invoice pemasok “INV-M2-2” sudah pernah ditagihkan."
    assert (await db.vendor_bills.find_one({"id": bid}, {"_id": 0}))["supplier_invoice_no"] == "INV-M2-3"
