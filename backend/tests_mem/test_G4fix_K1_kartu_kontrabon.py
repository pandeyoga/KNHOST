"""Perbaikan tinjauan akhir G4 — Kartu I-1: kartu pemasok › Kontrabon memakai aturan nominal kontrabon yang SAMA dengan
pintu sumbernya (PK-17 + G4-C R1/R2: nominal = izin lihat JENIS hutang kontrabon, `contra_bon_service.boleh_nominal` +
`redact_contra_bon`).

Skenario (probe tinjauan akhir `probe-kartu/test_probe_kartu_kontrabon.py`): peran bawaan Gudang memegang `supplier.view` +
`contra_bon.view` tetapi TIDAK `vendor_bill.view` (PK-17 mencabutnya). Di Keuangan › Kontrabon ia melihat nomor & status
saja; lewat kartu pemasok dulu ia melihat `totals.net_payable`, `bills[].applied_amount`, potongan, dan catatan "Rp …".

Hitung tangan (fixture): 1 tagihan Rp 12.000.000 di kontrabon, potongan retur Rp 2.000.000 → bersih Rp 10.000.000.
Kartu memakai penanda "••••" (konvensi kartu 12-NM-07: `formatCurrency(null)` menulis "Rp 0" palsu); pintu sumber tetap
`null` (perilaku PK-17 yang diuji `test_PK17_U12`).
"""
import pytest

pytestmark = pytest.mark.anyio
JT = 1_000_000.0
SEKARANG = "2026-11-20T03:00:00+00:00"
MASK = "••••"


@pytest.fixture(scope="module")
async def siap(db, akun, sesi):
    await db.suppliers.insert_one({"id": "sup_g4k1", "code": "G4K1", "name": "Pemasok G4 K1", "entity_id": "ent_ksc",
                                   "invoice_exchange": {"mode": "none"}, "status": "active", "created_at": SEKARANG})
    await db.vendor_bills.insert_one(
        {"id": "vb_g4k1", "bill_number": "VB-G4K1", "entity_id": "ent_ksc", "supplier_id": "sup_g4k1",
         "supplier_name": "Pemasok G4 K1", "status": "posted", "grand_total": 12 * JT, "amount_paid": 0,
         "outstanding": 12 * JT, "bill_date": "2026-11-01", "due_date": "2026-12-01", "created_at": SEKARANG})
    await db.contra_bons.insert_one({
        "id": "cb_g4k1", "number": "KSC/CB-G4K1", "entity_id": "ent_ksc", "supplier_id": "sup_g4k1",
        "supplier_name": "Pemasok G4 K1", "status": "submitted", "submitted_at": SEKARANG,
        "cycle_date": "2026-11-13", "due_date": "2026-12-13",
        "bills": [{"bill_id": "vb_g4k1", "bill_number": "VB-G4K1", "supplier_invoice_no": "INV-K1", "po_id": "",
                   "po_number": "", "bill_date": "2026-11-01", "due_date": "2026-12-01", "grand_total": 12 * JT,
                   "outstanding_at_pick": 12 * JT, "applied_amount": 12 * JT, "settled_amount": 0.0,
                   "claim_deduction_info": 0.0, "match": {"status": "matched", "exceptions": []}}],
        "deductions": [{"id": "ded_g4k1", "kind": "purchase_return", "amount": 2 * JT, "reason_code": "retur",
                        "note": "retur beli"}],
        "decisions": [], "payments": [],
        "schedule": {"planned_payment_date": "", "method": "transfer", "bank_account_id": "", "notes": ""},
        "timeline": [{"event": "dibuat", "label": "Kontrabon dibuat", "actor": "Uji",
                      "note": "1 tagihan · Rp 12.000.000", "at": SEKARANG}],
        "created_at": SEKARANG, "updated_at": SEKARANG})
    return {"gudang_h": await sesi(await akun("warehouse"))}


async def _kartu(klien, h):
    r = await klien.get("/api/suppliers/sup_g4k1/card/kontrabon", headers=h)
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["items"] if x["id"] == "cb_g4k1")


async def test_K1_U1_sumber_tetap_tersamar_null(klien, siap):
    """Kontrol: pintu sumber (Keuangan › Kontrabon) tetap menyamarkan dengan `null` (PK-17, tidak berubah)."""
    r = await klien.get("/api/contra-bons", headers=siap["gudang_h"], params={"supplier_id": "sup_g4k1"})
    assert r.status_code == 200, r.text
    cb = next(x for x in r.json() if x["id"] == "cb_g4k1")
    assert cb["totals"]["net_payable"] is None and cb["amount_hidden"] is True


async def test_K1_U2_kartu_gudang_tanpa_nominal(klien, siap):
    """Gudang (tanpa izin lihat jenis hutang apa pun) → kartu ›Kontrabon tanpa angka; nomor, status, faktur tetap."""
    k = await klien.get("/api/suppliers/sup_g4k1/360", headers=siap["gudang_h"])
    assert k.status_code == 200 and "kontrabon" in k.json()["sections_allowed"], k.text
    # Pintu `/360` MN-T3 (asal celah): sejak G4-A tidak lagi memuat larik kontrabon; kepala hutang tanpa izin tagihan.
    assert "contra_bons" not in k.json() and k.json()["payables"] is None
    assert "12000000" not in k.text and "10000000" not in k.text
    cb = await _kartu(klien, siap["gudang_h"])
    assert cb["amount_hidden"] is True
    assert set(cb["totals"].values()) == {MASK}, cb["totals"]
    assert cb["bills"][0]["applied_amount"] == MASK and cb["bills"][0]["bill_number"] == "VB-G4K1"
    assert cb["deductions"][0]["amount"] == MASK
    assert cb["match_summary"]["exceptions_value"] == MASK
    assert "Rp" not in str(cb["timeline"]) and cb["timeline"][0]["note"] == "Nilai disembunyikan"
    assert cb["number"] == "KSC/CB-G4K1" and cb["status"] == "submitted" and cb["status_label"]
    for angka in ("12000000", "10000000", "2000000"):
        assert angka not in str(cb).replace(".0", ""), angka


async def test_K1_U3_kartu_pemegang_izin_jenis_tetap_melihat_angka(klien, kepala_admin, siap):
    """Kontrol: pemegang `vendor_bill.view` (kontrabon Hutang Usaha) melihat nominal utuh (10.000.000 = 12 − 2 jt)."""
    cb = await _kartu(klien, kepala_admin)
    assert not cb.get("amount_hidden")
    assert cb["totals"]["net_payable"] == 10 * JT and cb["bills"][0]["applied_amount"] == 12 * JT
    assert cb["deductions"][0]["amount"] == 2 * JT


async def test_K1_U4_satu_aturan_satu_fungsi():
    """Kartu dan pintu sumber memakai fungsi yang sama (bukan salinan logika)."""
    from routers import contra_bons as rcb
    from services import contra_bon_service as cbs
    assert rcb.redact_contra_bon is cbs.redact_contra_bon and rcb._boleh_nominal is cbs.boleh_nominal
