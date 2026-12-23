"""Tinjauan akhir G6 — kursi pihak I-1/I-2: cek harian buku pembantu (G6-D E8) memakai rumus hutang yang SAMA dengan
rekonsiliasi hutang G6-A (`hutang_cocok` / Hutang › Tagihan `routers.vendor_bills._ap_reconciliation[_biaya]`).

I-1 — retur beli (nota debit, dasar hutang) yang sudah masuk kontrabon BELUM lunas: dulu `used_deduction_refs`
(kontrabon draft/submitted/approved/scheduled/paid) menganggap nota itu sudah memotong tagihan, padahal sisa tagihan baru
turun saat kontrabon LUNAS → cek harian MERAH palsu (pemberitahuan critical tiap malam) sementara G6-A cocok. Sekarang
nota debit terbuka = Σ jurnal retur di akun hutang − potongan retur itu di kontrabon `paid` (rumus PK-41, satu fungsi
`subledger_check_service.nota_debit_terbuka`).

Hitung tangan (PT uji sendiri): tagihan 1.000.000 (Cr 2-1100) · retur 200.000 disetujui (Dr 2-1100) → akun 800.000;
pembantu = sisa tagihan 1.000.000 − nota terbuka 200.000 = 800.000 → hijau, pada setiap keadaan kontrabon:
  draf / disetujui (belum dibayar) : sisa tagihan 1.000.000 − nota 200.000 = 800.000 = akun 800.000;
  lunas (kas 800.000 + potongan nota 200.000): sisa tagihan 0 − nota (200.000 − 200.000) = 0 = akun 0.

Diangkat dari probe `probe-pihak/test_p1_retur_kontrabon.py` (U1) dan `test_p1b_retur_kontrabon_api.py` (U2).
"""
import uuid

import pytest

from core_utils import now_iso, to_cents
from pembantu import pt_uji

pytestmark = pytest.mark.anyio
JT = 1_000_000


def _id(awal: str) -> str:
    return f"{awal}_g6fxh_{uuid.uuid4().hex[:8]}"


def _buku(hasil: dict, nama: str) -> dict:
    return next(b for b in hasil["buku"] if b["buku"] == nama)


async def _g6a(eid: str) -> dict:
    """Rekonsiliasi hutang usaha G6-A untuk PT itu (rumus `hutang_cocok`)."""
    from routers.vendor_bills import _ap_reconciliation
    from services import vendor_kind as vk
    from services.vendor_bill_service import open_payables
    sen = sum(to_cents(i["fin"]["outstanding"]) for i in await open_payables({"entity_id": eid})
              if vk.ledger_tagihan(i["bill"]) == vk.USAHA)
    return await _ap_reconciliation([eid], sen)


async def _sama_dengan_g6a(eid: str, *, akun: float, pembantu: float) -> dict:
    from services import subledger_check_service as slc
    hu = _buku(await slc.periksa(eid, simpan=False), "hutang_usaha")
    rek = await _g6a(eid)
    nota = sum(v["sen"] for v in (await slc.nota_debit_terbuka(eid)).values())
    assert nota == to_cents(rek["debit_notes_open"]), (nota, rek)              # satu rumus nota debit terbuka
    assert abs(rek["unexplained"]) < 0.01, rek
    assert (hu["status"], hu["saldo_akun"], hu["saldo_pembantu"], hu["tak_terjelaskan"], hu["per_pihak"]) == \
        ("hijau", akun, pembantu, 0, []), hu
    return hu


async def _tagihan_dan_retur(db, eid: str, sup: str) -> tuple:
    from services import gl_service as gl
    from services.book_date import tanggal_buku
    await db.suppliers.insert_one({"id": sup, "name": f"Pemasok {sup}", "code": sup.upper(), "entity_id": "all",
                                   "status": "active", "payment_term_code": "NET30"})            # FIXTURE
    bill = {"id": _id("vb"), "bill_number": f"VB-{sup}", "entity_id": eid, "supplier_id": sup, "supplier_name": sup,
            "status": "posted", "grand_total": float(JT), "subtotal": float(JT), "amount_paid": 0.0, "payments": [],
            "timeline": [], "po_id": "", "bill_date": tanggal_buku(), "posted_at": now_iso(), "created_at": now_iso()}
    await db.vendor_bills.insert_one(dict(bill))                                                  # FIXTURE terposting
    assert await gl.post_vendor_bill(bill)
    ret = {"id": _id("pr"), "number": f"PR-{sup}", "debit_note_number": f"DN-{sup}", "entity_id": eid,
           "supplier_id": sup, "status": "approved", "supplier_outcome": "ap_credit", "ap_basis": "hutang",
           "total_amount": 200_000.0, "grand_total": 200_000.0, "approved_at": now_iso(), "created_at": now_iso()}
    await db.purchase_returns.insert_one(dict(ret))                                               # FIXTURE disetujui
    assert await gl.post_purchase_return(ret, amount=200_000, ap_basis="hutang", label=ret["number"])
    return bill, ret


async def test_G6fix_I1_U1_retur_di_kontrabon_disetujui_belum_lunas_hijau(db, aplikasi):
    """Probe P1 — kontrabon `approved` (FIXTURE) memuat potongan retur, belum dibayar."""
    eid = await pt_uji("G6FXH1")
    sup = "sup_g6fxh1"
    bill, ret = await _tagihan_dan_retur(db, eid, sup)
    await _sama_dengan_g6a(eid, akun=800_000, pembantu=800_000)
    await db.contra_bons.insert_one({"id": _id("cb"), "number": "KB-G6FXH-1", "entity_id": eid, "supplier_id": sup,
                                     "status": "approved", "ledger": "usaha",
                                     "bills": [{"bill_id": bill["id"], "amount": float(JT)}],
                                     "deductions": [{"id": _id("ded"), "kind": "purchase_return", "ref_id": ret["id"],
                                                     "amount": 200_000.0}]})                    # FIXTURE
    await _sama_dengan_g6a(eid, akun=800_000, pembantu=800_000)


async def test_G6fix_I1_U2_alur_api_kontrabon_draf_lalu_lunas(db, klien, kepala_admin):
    """Probe P1b — kontrabon lewat API: buat, tambah potongan retur (draf), disetujui, dibayar kas 800.000 → lunas."""
    from services import contra_bon_service as cbs
    from services.book_date import tanggal_buku   # G1-I (X1-08): bayar tidak mendahului hutangnya (tanggal WIB)
    await cbs.reasons()
    eid = await pt_uji("G6FXH2")
    h = {**kepala_admin, "X-Entity-Id": eid}
    rek = _id("rek")
    await db.bank_accounts.insert_one({"id": rek, "name": "BCA G6FXH", "entity_id": eid, "account_type": "bank",
                                       "cash_type": "bank", "bank_name": "BCA", "is_active": True, "status": "active",
                                       "opening_balance": 0})                                   # FIXTURE rekening
    sup = "sup_g6fxh2"
    bill, ret = await _tagihan_dan_retur(db, eid, sup)
    r = await klien.post("/api/contra-bons", headers=h, json={"supplier_id": sup, "entity_id": eid,
                                                              "bills": [{"bill_id": bill["id"]}]})
    assert r.status_code == 200, r.text
    cb = r.json()
    r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=h,
                         json={"kind": "purchase_return", "ref_id": ret["id"], "amount": 200_000})
    assert r.status_code == 200, r.text
    assert (await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0}))["status"] == "draft"
    await _sama_dengan_g6a(eid, akun=800_000, pembantu=800_000)
    await db.contra_bons.update_one({"id": cb["id"]}, {"$set": {"status": "approved"}})   # FIXTURE persetujuan
    await _sama_dengan_g6a(eid, akun=800_000, pembantu=800_000)
    r = await klien.post(f"/api/contra-bons/{cb['id']}/pay", headers={**h, "Idempotency-Key": _id("k")},
                         json={"amount": 800_000, "paid_at": tanggal_buku(), "bank_account_id": rek,
                               "method": "transfer"})
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    await _sama_dengan_g6a(eid, akun=0, pembantu=0)


# ─── I-2: buku selain piutang dibaca tanpa batas tanggal (dua sisi sama) ─────────────────────────────────────────────
async def test_G6fix_I2_U3_tagihan_biaya_bertanggal_maju_hijau(db, aplikasi):
    """Probe P3 — tagihan biaya bertanggal hari ini + 7 (sah: G4 I-2, G6-A T2) dijurnal pada tanggal tagihan. Dulu buku
    besar dibaca ≤ hari ini (0) sedangkan buku pembantu (`open_payables`) memuatnya sekarang (300.000) → MERAH palsu
    tiap malam sampai tanggal tagihan tiba; G6-A (`_ap_reconciliation_biaya`) membaca saldo tanpa batas tanggal → cocok.
    Sekarang buku selain piutang membaca buku besar tanpa batas tanggal: akun 300.000 = pembantu 300.000 → hijau."""
    from datetime import date, timedelta
    from routers.vendor_bills import _ap_reconciliation_biaya
    from services import gl_service as gl
    from services import subledger_check_service as slc
    from services.book_date import tanggal_buku
    eid = await pt_uji("G6FXH3")
    sup = "sup_g6fxh3"
    await db.suppliers.insert_one({"id": sup, "name": "Vendor Sewa", "code": "VS3", "entity_id": "all",
                                   "status": "active"})                                         # FIXTURE
    maju = (date.fromisoformat(tanggal_buku()) + timedelta(days=7)).isoformat()
    tb = {"id": _id("vb"), "bill_number": "VB-G6FXH-3", "entity_id": eid, "supplier_id": sup,
          "supplier_name": "Vendor Sewa", "status": "posted", "bill_type": "expense", "ap_ledger": "biaya",
          "grand_total": 300_000.0, "amount_paid": 0.0, "payments": [], "bill_date": maju, "posted_at": now_iso(),
          "items": [{"description": "Sewa gudang bulan depan", "expense_account_code": "6-4000",
                     "line_total": 300_000.0}], "created_at": now_iso()}
    await db.vendor_bills.insert_one(dict(tb))                                                    # FIXTURE terposting
    je = await gl.post_vendor_bill(tb)
    assert str(je["date"])[:10] == maju
    hb = _buku(await slc.periksa(eid, simpan=False), "hutang_biaya")
    rek = await _ap_reconciliation_biaya([eid], 30_000_000)
    assert abs(rek["unexplained"]) < 0.01, rek
    assert (hb["status"], hb["saldo_akun"], hb["saldo_pembantu"], hb["tak_terjelaskan"]) == \
        ("hijau", 300_000, 300_000, 0), hb
    assert hb["saldo_akun"] == rek["gl_balance"]   # buku besar dibaca sama dengan rekonsiliasi G6-A


async def test_G6fix_I2_U4_piutang_tetap_per_tanggal(db, aplikasi):
    """Piutang tetap per tanggal (buku pembantunya, `customer_balance_service.compute`, punya potret per tanggal):
    sisipan piutang tanpa sumber bertanggal MAJU belum dihitung buku besar hari ini (tetap hijau); yang bertanggal hari
    ini dihitung (kuning — jurnal tanpa pesanan, daftar INV-BAL-02)."""
    from datetime import date, timedelta
    from services import gl_service as gl
    from services import subledger_check_service as slc
    from services.book_date import tanggal_buku
    eid = await pt_uji("G6FXH4")
    maju = (date.fromisoformat(tanggal_buku()) + timedelta(days=7)).isoformat()
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": 70_000, "credit": 0},   # noqa: SLF001 FIXTURE
                                  {"account_code": "4-9000", "debit": 0, "credit": 70_000}],
                           description="sisipan piutang maju", date=f"{maju}T10:00:00", source_type="manual",
                           source_id="", entity_id=eid, created_by="uji")
    p = _buku(await slc.periksa(eid, simpan=False), "piutang")
    assert (p["status"], p["saldo_akun"], p["saldo_pembantu"], p["tanpa_pihak"]["jumlah"]) == ("hijau", 0, 0, 0), p
