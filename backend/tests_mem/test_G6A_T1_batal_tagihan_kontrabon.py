"""G6-A T1 (butir parkir tinjauan akhir G4) — batal tagihan USAHA memeriksa pemegang kontrabon.

Dulu rute `POST /vendor-bills/{id}/cancel` jalur usaha (tagihan ber-PO, kampanye, dll.) langsung mengklaim saga dan
membalik jurnal tanpa melihat kontrabon: tagihan yang sedang dipegang kontrabon ikut batal, kontrabonnya buntu (uang aman
karena bayar kontrabon menolak tagihan `cancelled`). Tagihan biaya sudah memeriksa (perbaikan G4 M-5). Sekarang jalur usaha
memakai urutan yang sama: periksa pemegang SEBELUM klaim (penolakan dini) dan SESUDAH klaim (kontrabon yang lahir di sela)
→ kunci dilepas, 409, tagihan tetap terposting, tanpa jurnal pembalik.
"""
import itertools

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
_n = itertools.count(1)


async def _tagihan_usaha(db) -> str:
    """Fixture: tagihan pemasok produk terposting (tanpa pembayaran) + jurnal asalnya (Dr GR/IR / Cr Hutang 500.000)."""
    i = next(_n)
    bid, sup = f"vb_g6a_t1_{i}", f"sup_g6a_t1_{i}"
    await db.suppliers.insert_one({"id": sup, "name": f"Pemasok T1 {i}", "entity_id": KSC, "status": "active"})
    await db.vendor_bills.insert_one({
        "id": bid, "bill_number": f"VB-G6A-T1-{i}", "entity_id": KSC, "status": "posted", "supplier_id": sup,
        "supplier_name": f"Pemasok T1 {i}", "grand_total": 500000.0, "amount_paid": 0.0, "payments": [], "po_id": "",
        "bill_date": now_iso()[:10], "posted_at": now_iso(), "created_at": now_iso()})
    from services import gl_service as gl
    await gl._insert_entry(
        date=now_iso(), description="Tagihan uji T1", source_type="vendor_bill", source_id=bid, entity_id=KSC,
        created_by="uji",
        lines=[{"account_code": "2-1150", "debit": 500000.0, "credit": 0.0},
               {"account_code": "2-1100", "debit": 0.0, "credit": 500000.0}])
    return bid


async def _kontrabon(db, bid: str, nomor: str) -> None:
    await db.contra_bons.insert_one({"id": f"cbn_{nomor}", "number": nomor, "status": "draft", "entity_id": KSC,
                                     "bills": [{"bill_id": bid, "bill_number": "x"}]})


async def _pembalik(db, bid: str) -> int:
    return await db.journal_entries.count_documents({"source_type": "vendor_bill_reversal", "source_id": bid})


async def test_G6A_T1_U1_tagihan_dipegang_kontrabon_409(klien, kepala_admin, db):
    bid = await _tagihan_usaha(db)
    await _kontrabon(db, bid, "KSC/CB-G6A-T1")
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=kepala_admin, json={"notes": "salah input tagihan"})
    assert r.status_code == 409, r.text
    assert "dipegang kontrabon KSC/CB-G6A-T1" in r.json()["detail"] and "keluarkan" in r.json()["detail"]
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "posted" and "saga_lock" not in b
    assert await _pembalik(db, bid) == 0


async def test_G6A_T1_U2_kontrabon_lahir_sesudah_pemeriksaan(klien, kepala_admin, db, monkeypatch):
    """Pemeriksaan dini tidak melihat kontrabon; kontrabon lahir sebelum pemeriksaan kedua (sesudah klaim) → 409,
    kunci dilepas, tanpa pembalik."""
    from services import contra_bon_service as cbs
    bid = await _tagihan_usaha(db)
    asli = cbs.active_holder_of
    panggil = {"n": 0}

    async def _sela(bill_id):
        panggil["n"] += 1
        if panggil["n"] == 1:
            return None
        await _kontrabon(db, bid, "KSC/CB-G6A-T1-SELA")
        return await asli(bill_id)
    monkeypatch.setattr(cbs, "active_holder_of", _sela)
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=kepala_admin, json={"notes": "salah input tagihan"})
    assert r.status_code == 409, r.text
    assert "KSC/CB-G6A-T1-SELA" in r.json()["detail"]
    assert panggil["n"] >= 2
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "posted" and "saga_lock" not in b
    assert await _pembalik(db, bid) == 0


async def test_G6A_T1_U3_tanpa_kontrabon_tetap_batal(klien, kepala_admin, db):
    bid = await _tagihan_usaha(db)
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=kepala_admin, json={"notes": "salah input tagihan"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    assert await _pembalik(db, bid) == 1
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert "saga_lock" not in b
