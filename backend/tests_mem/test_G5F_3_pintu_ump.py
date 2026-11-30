"""G5 perbaikan akhir — butir 3 (I-3 tinjauan uang muka): pintu layar Uang Muka Pemasok untuk pemasok PRODUK tanpa
tagihan terbuka (skenario inti E7 "uang muka tanpa PO/tagihan").

Hutang per Pemasok (`GET /vendor-bills/payables/by-supplier`) memuat pasangan (pemasok, PT) yang punya UMP dalam proses
(draf/diajukan/disetujui/ditolak) atau dibayar & masih bersisa — baris hutang 0 — sehingga rincian (+ panel Uang Muka:
Bayar, Catat pengembalian) bisa dibuka. Probe P5 peninjau:
  A. `sup_g5f3_a` — UMP 1.000.000 disetujui, belum dibayar → baris (ump_proses 1).
  B. `sup_g5f3_b` — UMP 2.000.000 dibayar, tagihan 1.500.000 dibayar kas 0 (dipotong habis) → sisa 500.000 → baris (uang
     muka 500.000).
  C. `sup_g5f3_c` — UMP 300.000 dibayar lalu dikembalikan penuh → TIDAK ada baris (tidak ada yang perlu ditindak).
  D. Pelaku `expense_bill.view` saja (tanpa izin UMP jenis usaha) → baris A/B tidak tampil.

    python -m pytest backend/tests_mem/test_G5F_3_pintu_ump.py -n 0 -q -p no:cacheprovider
"""
import pytest

from core_utils import now_iso
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
HARI_INI = tanggal_buku()


@pytest.fixture(scope="module")
async def dunia(klien, kepala_admin, db, akun, sesi, peran_tanpa_acuan):
    for sid in ("sup_g5f3_a", "sup_g5f3_b", "sup_g5f3_c"):
        await db.suppliers.insert_one({"id": sid, "code": sid.upper(), "name": f"Pemasok {sid}", "entity_id": KSC,
                                       "status": "active", "advance_balance": 0.0})
    await db.bank_accounts.insert_one({"id": "rek_g5f3", "name": "Bank G5F3", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})

    async def ump(amount, pihak, bayar=True):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": pihak, "amount": amount, "alasan": "DP sebelum PO"})
        assert r.status_code == 200, r.text
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        if bayar:
            r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                                 json={"account_id": "rek_g5f3", "txn_date": HARI_INI})
            assert r.status_code == 200, r.text
        return uid
    await ump(1_000_000, "sup_g5f3_a", bayar=False)
    await ump(2_000_000, "sup_g5f3_b")
    await db.vendor_bills.insert_one({"id": "vb_g5f3_b", "bill_number": "VB-G5F3-B", "entity_id": KSC, "status": "posted",
                                      "supplier_id": "sup_g5f3_b", "supplier_name": "Pemasok sup_g5f3_b",
                                      "grand_total": 1_500_000.0, "amount_paid": 0.0, "payments": [], "po_id": "",
                                      "bill_date": HARI_INI, "bill_type": "", "created_at": now_iso()})
    r = await klien.post("/api/vendor-bills/vb_g5f3_b/pay", headers={**kepala_admin, "Idempotency-Key": "g5f3-b"},
                         json={"amount": 0, "paid_at": HARI_INI, "bank_account_id": "rek_g5f3"})
    assert r.status_code == 200, r.text
    uc = await ump(300_000, "sup_g5f3_c")
    r = await klien.post(f"/api/supplier-prepayments/{uc}/return", headers={**kepala_admin, "Idempotency-Key": "g5f3-c"},
                         json={"amount": 300_000, "account_id": "rek_g5f3", "txn_date": HARI_INI})
    assert r.status_code == 200, r.text
    hanya_biaya = await sesi(await akun(await peran_tanpa_acuan(
        {"expense_bill": ["view"], "vendor_biaya": ["view"]}, label="Keuangan Biaya G5F3")))
    return {"hanya_biaya": hanya_biaya}


async def _baris(klien, h):
    r = await klien.get("/api/vendor-bills/payables/by-supplier", headers=h, params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    return {x["supplier_id"]: x for x in r.json()["rows"]}, r.json()["totals"]


async def test_G5F_3_P5_pemasok_produk_dengan_ump_punya_baris(klien, kepala_admin, dunia):
    rows, tot = await _baris(klien, kepala_admin)
    a, b = rows.get("sup_g5f3_a"), rows.get("sup_g5f3_b")
    assert a and b, sorted(rows)
    assert (a["outstanding"], a["bill_count"], a["ump_proses"], a["supplier_name"]) == (0, 0, 1, "Pemasok sup_g5f3_a"), a
    assert (b["outstanding"], b["advance"], b["ump_proses"]) == (0, 500_000, 0), b
    assert "sup_g5f3_c" not in rows
    assert tot["row_count"] == len(rows)


async def test_G5F_3_rincian_pemasok_tanpa_tagihan_bisa_dibuka(klien, kepala_admin, dunia):
    r = await klien.get("/api/vendor-bills/payables/by-supplier/sup_g5f3_a", headers=kepala_admin,
                        params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    assert r.json()["supplier"]["id"] == "sup_g5f3_a" and r.json()["bills"] == []


async def test_G5F_3_tanpa_izin_ump_usaha_baris_ump_tidak_tampil(klien, dunia):
    rows, _ = await _baris(klien, dunia["hanya_biaya"])
    assert not {"sup_g5f3_a", "sup_g5f3_b"} & set(rows), sorted(rows)
