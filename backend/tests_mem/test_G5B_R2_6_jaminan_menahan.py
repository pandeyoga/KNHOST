"""G5-B putaran perbaikan 2 — butir 6 (NB-R7; ruling pemimpin): jaminan yang masih terbuka TETAP menahan ubah jenis vendor
(brief T10: "sisa uang muka/UMP/jaminan"). Jaminan tercatat di kolam akun per jenis hutang (1-1420); ubah jenis menaruh
dokumen berikutnya di kolam yang lain. Skrip F10 `terapkan` memakai penahan yang sama (`penahan_ubah_jenis`).

Fixture disisipkan langsung: rekening `rek_r26`; sakelar `tagihan_biaya.aktif` PT KSC (uji). Pemasok non-produk dan
jaminan lewat API. Hitungan tangan: jaminan 2.000.000 dibayar → sisa 2.000.000 → menahan; dikembalikan 2.000.000 → sisa 0
→ tidak menahan.
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
REK = "rek_r26"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5-B R2.6")
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank R26", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Gudang R26"})).json()["id"]
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_id": vid, "amount": 2_000_000, "jenis": "jaminan", "alasan": "deposit sewa gudang"})
    uid = r.json()["id"]
    await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                         json={"account_id": REK, "txn_date": now_iso()[:10]})
    assert r.status_code == 200, r.text
    yield {"vid": vid, "ump": uid}
    await resolver.clear_layer("tagihan_biaya.aktif", scope_type="entity", scope_id=KSC, reason="uji G5-B R2.6 selesai")


async def _penahan(db, vid):
    from services import expense_vendor_service as evs
    from services import vendor_kind as vk
    sup = await db.suppliers.find_one({"id": vid}, {"_id": 0})
    return {p["jenis"]: p for p in await evs.penahan_ubah_jenis(sup, vk.PRODUK)}


async def test_G5B_R2_6_U1_jaminan_terbuka_menahan_lalu_habis_tidak(klien, kepala_admin, db, siap):
    pen = await _penahan(db, siap["vid"])
    assert "jaminan" in pen and "jaminan" in pen["jaminan"]["kalimat"], pen
    r = await klien.post(f"/api/supplier-prepayments/{siap['ump']}/return",
                         headers={**kepala_admin, "Idempotency-Key": "r26-kembali"},
                         json={"amount": 2_000_000, "account_id": REK, "txn_date": now_iso()[:10]})
    assert r.status_code == 200, r.text
    assert "jaminan" not in await _penahan(db, siap["vid"])
