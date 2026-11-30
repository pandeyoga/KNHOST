"""G6-A T4 (butir parkir tinjauan akhir G4, luar cakupan RR2 no. 2) — sengketa, batal, tambah potongan, dan hapus potongan
kontrabon menghormati saga pembayaran yang sedang berjalan.

Selama `pay_payable` berjalan, potongan & kas sudah menempel di FAKTUR (langkah `bills`) tetapi `paid_total` kontrabon
masih 0 dan penanda `potongan_diterapkan` belum menyala (langkah `document`). Keempat aksi dulu hanya bersyarat versi
(klaim saga tidak menaikkan versi) → bisa lolos di jendela itu (mis. batal kontrabon membebaskan nota debit yang sedang
diterapkan). Sekarang: pemeriksaan dini `saga_lock` + tulisan bersyarat "tanpa kunci" (`_save(..., tanpa_saga=True)`)
→ 409 berkalimat, dokumen tidak berubah.
"""
import pytest

from core_utils import now_iso
from g4fix_kontrabon_bantu import BARIS, siapkan

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
SIMPAN: dict = {}
KUNCI = {"action": "ap_payment", "token": "tok_bayar_berjalan", "at": "2099-01-01T00:00:00+00:00", "by": "Kasir"}


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin):
    SIMPAN.clear()
    SIMPAN.update(await siapkan(klien, db, kepala_admin, "G6A-T4"))
    SIMPAN["n"] = 0
    return SIMPAN


async def _kontrabon(klien, db, s, status: str, *, potongan: bool = False) -> dict:
    s["n"] += 1
    r = await klien.post("/api/expense-bills", headers=s["h"], json={
        "vendor_id": s["vid"], "supplier_invoice_no": f"INV-G6A-T4-{s['n']}", "bill_date": now_iso()[:10],
        "lines": BARIS, "tax_mode": "non_ppn"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=s["h"])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    r = await klien.post("/api/contra-bons", headers=s["h"], json={
        "supplier_id": s["vid"], "entity_id": KSC, "bills": [{"bill_id": r.json()["id"]}]})
    assert r.status_code == 200, r.text
    cb = r.json()
    if potongan:
        r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=s["h"],
                             json={"kind": "supplier_penalty", "amount": 50_000, "reason_code": "cb_supplier_late"})
        assert r.status_code == 200, r.text
    await db.contra_bons.update_one({"id": cb["id"]}, {"$set": {"status": status}})
    return await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})


async def _kunci(db, cb_id):
    await db.contra_bons.update_one({"id": cb_id}, {"$set": {"saga_lock": dict(KUNCI)}})


def _sama(a, b):
    return all(a.get(k) == b.get(k) for k in ("status", "version", "deductions", "cancelled_at", "disputed_at"))


async def _aksi(klien, h, cb, aksi):
    cid = cb["id"]
    if aksi == "sengketa":
        return await klien.post(f"/api/contra-bons/{cid}/dispute", headers=h,
                                json={"reason_code": "cb_other_agreed", "note": "nilai faktur salah"})
    if aksi == "batal":
        return await klien.post(f"/api/contra-bons/{cid}/cancel", headers=h, json={"note": "batal uji"})
    if aksi == "tambah_potongan":
        return await klien.post(f"/api/contra-bons/{cid}/deductions", headers=h,
                                json={"kind": "supplier_penalty", "amount": 10_000, "reason_code": "cb_supplier_late"})
    ded = cb["deductions"][0]["id"]
    return await klien.delete(f"/api/contra-bons/{cid}/deductions/{ded}", headers=h)


@pytest.mark.parametrize("aksi,status,potongan", [("sengketa", "approved", False), ("batal", "verified", False),
                                                  ("tambah_potongan", "submitted", False),
                                                  ("hapus_potongan", "submitted", True)])
async def test_G6A_T4_U1_kunci_bayar_terpasang_ditolak(klien, db, siap, aksi, status, potongan):
    cb = await _kontrabon(klien, db, siap, status, potongan=potongan)
    await _kunci(db, cb["id"])
    sebelum = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    r = await _aksi(klien, siap["h"], sebelum, aksi)
    assert r.status_code == 409, (aksi, r.text)
    assert "sedang diproses" in r.text, r.text
    sesudah = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    assert _sama(sebelum, sesudah), (aksi, sebelum.get("status"), sesudah.get("status"))


async def test_G6A_T4_U5_kunci_terpasang_di_sela_baca_dan_simpan(klien, db, siap, monkeypatch):
    """Aksi membaca kontrabon tanpa kunci; pembayaran mengklaim tepat sebelum `_save` → tulisan bersyarat gagal → 409."""
    from services import contra_bon_service as cbs
    cb = await _kontrabon(klien, db, siap, "verified")
    asli = cbs._save

    async def _klaim_dulu(doc, **kw):
        await _kunci(db, doc["id"])
        return await asli(doc, **kw)
    monkeypatch.setattr(cbs, "_save", _klaim_dulu)
    r = await _aksi(klien, siap["h"], cb, "batal")
    assert r.status_code == 409, r.text
    c = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    assert c["status"] == "verified" and not c.get("cancelled_at")


async def test_G6A_T4_U6_tanpa_kunci_tetap_jalan(klien, db, siap):
    cb = await _kontrabon(klien, db, siap, "verified")
    r = await _aksi(klien, siap["h"], cb, "batal")
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
