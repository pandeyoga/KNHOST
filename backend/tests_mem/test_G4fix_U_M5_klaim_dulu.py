"""Perbaikan tinjauan akhir G4 (kursi uang) M-5 — kontrabon tidak boleh memegang tagihan biaya yang sedang dibatalkan.

Dulu `expense_bill_service.batalkan` memeriksa pemegang kontrabon (`active_holder_of`) SEBELUM klaim saga, dan
`contra_bon_service.create` hanya membaca `status == "posted"` tanpa menghormati `saga_lock`: di jendela pembalik,
kontrabon draf bisa lahir memuat tagihan yang lalu `cancelled` (uang aman — bayar menolak — tetapi kontrabon buntu).

Sekarang dua sisi memakai urutan "tulis dulu, periksa sesudahnya":
  * batalkan: KLAIM saga dulu, lalu periksa pemegang → ada → kunci dilepas, 409, tagihan tetap terposting;
  * buat kontrabon: tagihan yang sedang dibatalkan (kunci `vendor_bill_cancel`) ditolak di depan; sesudah tersimpan
    diperiksa ulang (pola `_mundur_bila_bentrok`) → tagihan yang kini terkunci batal / sudah batal → kontrabon INI mundur.
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Sewa gudang", "expense_account_code": "6-4100", "amount": 500000}]
SIMPAN: dict = {}


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin):
    if SIMPAN:
        return SIMPAN
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-fix M-5")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa M5"})
    assert r.status_code == 200, r.text
    SIMPAN.update(vid=r.json()["id"], h={**kepala_admin, "X-Entity-Id": KSC}, n=0)
    return SIMPAN


async def _terposting(klien, s):
    s["n"] += 1
    r = await klien.post("/api/expense-bills", headers=s["h"], json={
        "vendor_id": s["vid"], "supplier_invoice_no": f"INV-M5-{s['n']}", "bill_date": now_iso()[:10],
        "lines": BARIS, "tax_mode": "non_ppn"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=s["h"])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    return r.json()["id"]


async def test_G4fix_M5_batalkan_klaim_dulu_lalu_periksa_pemegang(klien, db, siap, monkeypatch):
    """Kontrabon lahir SESUDAH pemeriksaan lama (sebelum klaim) → kini terlihat sesudah klaim: 409, tagihan tetap
    terposting, kunci dilepas, tanpa pembalik."""
    from services import expense_bill_service as ebs
    bid = await _terposting(klien, siap)
    asli = ebs._periksa_pembalik

    async def _kontrabon_menyela(bill):
        await asli(bill)
        await db.contra_bons.insert_one({"id": "cbn_m5_sela", "number": "KSC/CB-M5", "status": "draft",
                                         "entity_id": KSC, "bills": [{"bill_id": bid, "bill_number": "x"}]})
    monkeypatch.setattr(ebs, "_periksa_pembalik", _kontrabon_menyela)
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=siap["h"], json={"notes": "salah input sewa"})
    assert r.status_code == 409, r.text
    assert "dipegang kontrabon KSC/CB-M5" in r.json()["detail"]
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "posted" and "saga_lock" not in b
    assert not await db.journal_entries.find_one({"source_type": "vendor_bill_reversal", "source_id": bid})
    await db.contra_bons.delete_one({"id": "cbn_m5_sela"})


async def test_G4fix_M5_buat_kontrabon_tolak_tagihan_yang_sedang_dibatalkan(klien, db, siap):
    bid = await _terposting(klien, siap)
    await db.vendor_bills.update_one({"id": bid}, {"$set": {"saga_lock": {
        "action": "vendor_bill_cancel", "by": "Rina", "started_at": now_iso(), "token": "lk_uji"}}})
    n = await db.contra_bons.count_documents({})
    r = await klien.post("/api/contra-bons", headers=siap["h"], json={
        "supplier_id": siap["vid"], "entity_id": KSC, "bills": [{"bill_id": bid}]})
    assert r.status_code == 400, r.text
    assert "sedang dibatalkan" in r.json()["detail"]
    assert await db.contra_bons.count_documents({}) == n
    await db.vendor_bills.update_one({"id": bid}, {"$unset": {"saga_lock": ""}})


async def test_G4fix_M5_buat_kontrabon_mundur_bila_batal_menyela(klien, db, siap, monkeypatch):
    """Pembatalan mengklaim tagihan SESUDAH kontrabon memeriksanya tetapi sebelum kontrabon tersimpan → kontrabon ini
    mundur (dibatalkan otomatis, tidak memegang tagihan)."""
    from services import contra_bon_service as cbs
    bid = await _terposting(klien, siap)
    asli = cbs._bill_match

    async def _batal_menyela(bill, pol):
        await db.vendor_bills.update_one({"id": bill["id"]}, {"$set": {"saga_lock": {
            "action": "vendor_bill_cancel", "by": "Rina", "started_at": now_iso(), "token": "lk_uji2"}}})
        return await asli(bill, pol)
    monkeypatch.setattr(cbs, "_bill_match", _batal_menyela)
    r = await klien.post("/api/contra-bons", headers=siap["h"], json={
        "supplier_id": siap["vid"], "entity_id": KSC, "bills": [{"bill_id": bid}]})
    assert r.status_code == 400, r.text
    assert "sedang dibatalkan" in r.json()["detail"]
    assert await cbs.active_holder_of(bid) is None
    cb = await db.contra_bons.find_one({"bills.bill_id": bid}, {"_id": 0})
    assert cb["status"] == "cancelled" and "Dibatalkan otomatis" in cb["cancel_note"]
