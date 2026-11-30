"""Perbaikan tinjauan akhir G4 (kursi uang) I-2 — batal tagihan biaya bertanggal MAJU: jurnal pembalik tidak boleh
bertanggal sebelum jurnal asalnya.

Tagihan biaya dijurnal pada TANGGAL TAGIHAN (G4-C); tanggal tagihan boleh di depan hari ini. Dulu pembatalan selalu
membalik bertanggal hari ini (`reverse_vendor_bill` `now_iso()`), jadi bulan berjalan menerima Dr 2-1120 / Cr beban
tanpa jurnal asalnya (bila bulan itu ditutup, salahnya terkunci). Aturan proyek yang sama sudah berlaku untuk jurnal
manual (`gl_service.reverse_entry` "Tanggal pembalik tidak boleh sebelum tanggal jurnal asli") dan batal bayar
bertanggal maju (V5, `posting_registry.tanggal_pembalik`): tanggal pembalik = tanggal jurnal asal bila masih di depan,
selain itu hari ini. Periode yang diperiksa sebelum klaim = periode tanggal pembalik itu.

Hitungan: tagihan Rp 700.000 bertanggal hari ini + 45 hari → jurnal asal Dr 6-4100 700.000 / Cr 2-1120 700.000 pada
tanggal itu; pembalik Dr 2-1120 / Cr 6-4100 700.000 pada tanggal yang SAMA (bukan hari ini). Tagihan bertanggal hari ini
→ pembalik hari ini (perilaku lama).
"""
import datetime

import pytest

from core_utils import now_iso
from pembantu import tutup_periode
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Sewa ruang Januari", "expense_account_code": "6-4100", "amount": 700000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-fix I-2")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa I2"})
    assert r.status_code == 200, r.text
    return {"vid": r.json()["id"]}


async def _terposting(klien, h, vid, inv, tgl):
    r = await klien.post("/api/expense-bills", headers=h, json={
        "vendor_id": vid, "supplier_invoice_no": inv, "bill_date": tgl, "lines": BARIS, "tax_mode": "non_ppn"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    return r.json()["id"]


def _maju(hari=45):
    return (datetime.date.fromisoformat(now_iso()[:10]) + datetime.timedelta(days=hari)).isoformat()


async def test_G4fix_I2_pembalik_bertanggal_jurnal_asal_yang_maju(klien, kepala_admin, db, siap):
    maju = _maju()
    bid = await _terposting(klien, kepala_admin, siap["vid"], "INV-I2-MAJU", maju)
    asal = await db.journal_entries.find_one({"source_type": "vendor_bill", "source_id": bid}, {"_id": 0})
    assert str(asal["date"])[:10] == maju
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=kepala_admin, json={"notes": "salah tanggal sewa"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    rev = await db.journal_entries.find_one({"source_type": "vendor_bill_reversal", "source_id": bid}, {"_id": 0})
    assert str(rev["date"])[:10] == maju, f"pembalik {rev['date']} mendahului jurnal asal {maju}"
    asal_baris = {(ln["account_code"], ln["debit"], ln["credit"]) for ln in asal["lines"]}
    assert {(k, c, d) for k, d, c in asal_baris} == {(ln["account_code"], ln["debit"], ln["credit"])
                                                       for ln in rev["lines"]}


async def test_G4fix_I2_periode_yang_diperiksa_periode_tanggal_pembalik(klien, kepala_admin, db, siap):
    """Bulan tanggal pembalik (di depan) DITUTUP → 409 sebelum klaim; tagihan tetap terposting, tanpa pembalik."""
    maju = _maju(50)
    bid = await _terposting(klien, kepala_admin, siap["vid"], "INV-I2-TUTUP", maju)
    await tutup_periode(KSC, maju[:7])
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=kepala_admin, json={"notes": "salah tanggal sewa"})
    assert r.status_code == 409, r.text
    assert "sudah ditutup" in r.json()["detail"] and "pembatalan tagihan" in r.json()["detail"]
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "posted" and not b.get("saga_lock")
    assert not await db.journal_entries.find_one({"source_type": "vendor_bill_reversal", "source_id": bid})
    await db.period_closings.delete_many({"entity_id": KSC, "period_key": maju[:7]})


async def test_G4fix_I2_tagihan_hari_ini_dibalik_hari_ini(klien, kepala_admin, db, siap):
    hari_ini = now_iso()[:10]
    bid = await _terposting(klien, kepala_admin, siap["vid"], "INV-I2-KINI", hari_ini)
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=kepala_admin, json={"notes": "dobel input tagihan"})
    assert r.status_code == 200, r.text
    rev = await db.journal_entries.find_one({"source_type": "vendor_bill_reversal", "source_id": bid}, {"_id": 0})
    from services.book_date import tanggal_buku
    assert tanggal_buku(rev["date"]) == tanggal_buku()
