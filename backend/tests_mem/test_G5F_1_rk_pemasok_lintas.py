"""G5 perbaikan akhir — butir 1 (C-1 tinjauan titipan, I-1 tinjauan uang muka): REKENING KORAN PEMASOK memuat semua gerak
buku besar pihak (UMP G5-B, potongan & pembaliknya, kembali, jaminan, Hutang Biaya G4-C, uang muka vendor biaya 1-1420);
saldo akhir bagian hutang/uang muka = kepala kartu (`/net-position`); jaminan di bagian tersendiri, tidak ikut posisi
bersih (ruling pemimpin).

Hitung tangan (probe PP1/P1 peninjau; PT KSC belum pindah saldo → akun uang muka pemasok 1-1400):
  1. UMP Rp 2.000.000 dibayar (Dr 1-1400 / Cr bank)                                  uang muka +2.000.000
  2. tagihan TG Rp 1.500.000 (Dr GR/IR / Cr 2-1100)                                   hutang +1.500.000
  3. TG dibayar kas 0 → potongan otomatis 1.500.000 (Dr 2-1100 / Cr 1-1400)         hutang −1.500.000, uang muka −1.500.000
  Akhir: hutang 0 · uang muka 500.000 · posisi bersih −500.000 (= kepala kartu).
PP2 — vendor non-produk: tagihan biaya 700.000 + PPN 77.000 (Cr 2-1120) → hutang 777.000 = kepala.
U3 (invarian satu pemasok, kolam biaya) — vendor non-produk V3 di PT KSC (tagihan biaya aktif):
  a. jaminan Rp 3.000.000 dibayar (Dr 1-1420)                                         jaminan +3.000.000
  b. UMP uang muka Rp 1.000.000 dibayar (Dr 1-1420)                                   uang muka +1.000.000
  c. tagihan biaya 700.000 + PPN 77.000 (Cr 2-1120)                                   hutang +777.000
  d. tagihan dibayar kas 0 → potong 777.000 (Dr 2-1120 / Cr 1-1420)                   hutang −777.000, uang muka −777.000
  e. potongan dibatalkan (pembalik Dr 1-1420 / Cr 2-1120)                             hutang +777.000, uang muka +777.000
  f. UMP uang muka dikembalikan 400.000 (Dr bank / Cr 1-1420)                         uang muka −400.000
  g. jaminan dikembalikan 1.000.000 (Dr bank / Cr 1-1420)                             jaminan −1.000.000
  h. jaminan hangus 500.000 ke 6-4100 (Dr 6-4100 / Cr 1-1420)                         jaminan −500.000
  Akhir: hutang 777.000 · uang muka 600.000 · bersih 177.000 · jaminan 1.500.000 — rekening koran = kepala kartu.

    python -m pytest backend/tests_mem/test_G5F_1_rk_pemasok_lintas.py -n 0 -q -p no:cacheprovider
"""
import datetime as dt

import pytest

from core_utils import now_iso
from services import config_resolver as resolver
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
HARI_INI = tanggal_buku()
JT = 1_000_000
BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
         {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import amendment_service
    from services import gl_service as gl
    await amendment_service.ensure_reasons()
    await db.bank_accounts.insert_one({"id": "rek_g5f1", "name": "Bank G5F1", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0,
                                       "created_at": "2000-01-01T00:00:00"})
    await db.suppliers.insert_one({"id": "sup_g5f1", "code": "SUP-G5F1", "name": "Pabrik G5F1", "entity_id": KSC,
                                   "status": "active", "payment_term_code": "NET30", "advance_balance": 0.0})
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5F1")

    async def ump(pihak, amount, jenis="uang_muka"):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": pihak, "amount": amount, "jenis": jenis, "alasan": "uji rekening koran pemasok"})
        assert r.status_code == 200, r.text
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": "rek_g5f1", "txn_date": HARI_INI})
        assert r.status_code == 200, r.text
        return uid

    async def tagihan_biaya(vid, no):
        r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
            "vendor_id": vid, "supplier_invoice_no": no, "bill_date": HARI_INI, "due_date": HARI_INI,
            "lines": BARIS, "tax_mode": "ppn", "ppn_amount": 77000})
        assert r.status_code == 200, r.text
        bid = r.json()["id"]
        r = await klien.post(f"/api/expense-bills/{bid}/submit", headers=kepala_admin)
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
        return bid

    # PP1 — pemasok produk
    await ump("sup_g5f1", 2 * JT)
    b = {"id": "vb_g5f1", "bill_number": "VB-G5F1", "entity_id": KSC, "supplier_id": "sup_g5f1",
         "supplier_name": "Pabrik G5F1", "status": "posted", "grand_total": 1_500_000.0, "subtotal": 1_500_000.0,
         "amount_paid": 0.0, "payments": [], "timeline": [], "po_id": None, "bill_date": HARI_INI, "bill_type": "",
         "created_at": now_iso()}
    await db.vendor_bills.insert_one(dict(b))
    assert await gl.post_vendor_bill(b)
    r = await klien.post("/api/vendor-bills/vb_g5f1/pay", headers={**kepala_admin, "Idempotency-Key": "g5f1-bayar"},
                         json={"amount": 0, "paid_at": HARI_INI, "bank_account_id": "rek_g5f1"})
    assert r.status_code == 200, r.text
    # PP2 — vendor non-produk dengan tagihan biaya saja
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir G5F1"})).json()["id"]
    await tagihan_biaya(vid, "INV-G5F1-PP2")
    return {"vid": vid, "ump": ump, "tagihan_biaya": tagihan_biaya}


async def _rk(klien, h, sup, dari="2000-01-01"):
    r = await klien.get(f"/api/suppliers/{sup}/statement", headers=h, params={"entity_id": KSC, "from": dari, "to": HARI_INI})
    assert r.status_code == 200, r.text
    return r.json()


async def _np(klien, h, sup):
    r = await klien.get(f"/api/suppliers/{sup}/net-position", headers=h)
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["by_entity"] if x["entity_id"] == KSC)


async def test_G5F_1_U1_pemasok_produk_ump_dan_potongan_sama_dengan_kepala(klien, kepala_admin, siap):
    np = await _np(klien, kepala_admin, "sup_g5f1")
    assert (np["hutang"], np["uang_muka"], np["bersih"]) == (0, 500_000, -500_000), np
    rk = await _rk(klien, kepala_admin, "sup_g5f1")
    baris = [(x["doc_label"], x["hutang"], x["uang_muka"]) for x in rk["rows"]]
    assert sorted(baris) == sorted([("Uang muka", 0, 2 * JT), ("Tagihan", 1_500_000, 0),
                                    ("Potongan uang muka", -1_500_000, -1_500_000)]), baris
    akhir = rk["closing"]
    assert (akhir["hutang"], akhir["uang_muka"], akhir["bersih"]) == (0, 500_000, -500_000), (akhir, baris)
    pot = next(x for x in rk["rows"] if x["doc_type"] == "potongan_uang_muka")
    assert (pot["doc_number"], pot["trace_type"], pot["doc_id"]) == ("VB-G5F1", "vendor_bill", "vb_g5f1"), pot
    ump = next(x for x in rk["rows"] if x["doc_type"] == "uang_muka")
    assert "UMP-" in ump["doc_number"] and ump["trace_type"] == "journal_entry", ump


async def test_G5F_1_U2_vendor_non_produk_hutang_biaya(klien, kepala_admin, siap):
    np = await _np(klien, kepala_admin, siap["vid"])
    assert (np["hutang"], np["bersih"], np["jaminan"]) == (777_000, 777_000, 0), np
    rk = await _rk(klien, kepala_admin, siap["vid"])
    assert [(x["doc_label"], x["hutang"], x["uang_muka"]) for x in rk["rows"]] == [("Tagihan", 777_000, 0)]
    assert rk["closing"]["bersih"] == np["bersih"] == 777_000


async def test_G5F_1_U3_invarian_kolam_biaya_jaminan_kembali_hangus_batal_potongan(klien, kepala_admin, db, siap):
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Gudang G5F1"})).json()["id"]
    jam = await siap["ump"](vid, 3 * JT, "jaminan")
    um = await siap["ump"](vid, JT)
    bid = await siap["tagihan_biaya"](vid, "INV-G5F1-U3")
    r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**kepala_admin, "Idempotency-Key": "g5f1-u3"},
                         json={"amount": 0, "paid_at": HARI_INI, "bank_account_id": "rek_g5f1"})
    assert r.status_code == 200, r.text
    bill = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    pay = next(p for p in bill["payments"] if p.get("method") == "uang_muka:deduction")
    r = await klien.post(f"/api/vendor-bills/{bid}/payments/{pay['id']}/void", headers=kepala_admin,
                         json={"notes": "salah pilih uang muka"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/supplier-prepayments/{um}/return", headers={**kepala_admin, "Idempotency-Key": "g5f1-k1"},
                         json={"amount": 400_000, "account_id": "rek_g5f1", "txn_date": HARI_INI})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/supplier-prepayments/{jam}/return", headers={**kepala_admin, "Idempotency-Key": "g5f1-k2"},
                         json={"amount": JT, "account_id": "rek_g5f1", "txn_date": HARI_INI})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/supplier-prepayments/{jam}/forfeit", headers=kepala_admin,
                         json={"amount": 500_000, "akun_beban": "6-4100", "alasan": "pemilik gedung menahan"})
    assert r.status_code == 200, r.text

    np = await _np(klien, kepala_admin, vid)
    assert (np["hutang"], np["uang_muka"], np["bersih"], np["jaminan"]) == (777_000, 600_000, 177_000, 1_500_000), np
    rk = await _rk(klien, kepala_admin, vid)
    akhir = rk["closing"]
    assert (akhir["hutang"], akhir["uang_muka"], akhir["bersih"]) == (777_000, 600_000, 177_000), (akhir, rk["rows"])
    pembalik = [x for x in rk["rows"] if x["reversal"]]
    assert [(x["doc_type"], x["hutang"], x["uang_muka"]) for x in pembalik] == [
        ("potongan_uang_muka", 777_000, 777_000)], pembalik
    jm = rk["jaminan"]
    assert [(x["doc_label"], x["debit"], x["credit"]) for x in jm["rows"]] == [
        ("Jaminan", 3 * JT, 0), ("Jaminan", 0, JT), ("Jaminan", 0, 500_000)], jm
    assert jm["closing_balance"] == np["jaminan"] == 1_500_000
    assert all(x["doc_type"] != "jaminan" for x in rk["rows"])
    r = await klien.get(f"/api/suppliers/{vid}/statement.pdf", headers=kepala_admin,
                        params={"entity_id": KSC, "from": "2000-01-01", "to": HARI_INI, "format": "html"})
    assert r.status_code == 200, r.text
    assert "Jaminan" in r.text and "tidak ikut posisi bersih" in r.text


async def test_G5F_1_U4_saldo_awal_membawa_semua_gerak(siap):
    """Periode sesudah semua gerak: saldo awal = saldo akhir periode penuh (UMP & potongan terbawa)."""
    from services import party_statement_service as pss
    penuh = await pss.rekening_pemasok("sup_g5f1", KSC, "2000-01-01", HARI_INI)
    besok = (dt.date.fromisoformat(HARI_INI) + dt.timedelta(days=1)).isoformat()
    lanjut = await pss.rekening_pemasok("sup_g5f1", KSC, besok, besok)
    assert lanjut["opening"] == penuh["closing"] and lanjut["rows"] == []


async def test_G5F_1_U5_jaminan_tersamar_bersama_kelompok_hutang():
    """Redaktor nominal jalur `pemasok_bersih` (kelompok hutang): bagian jaminan & angka jaminan kepala ikut tersamar."""
    import nominal_registry as nreg
    from services import nominal
    st = {"opening": {"hutang": 1, "uang_muka": 0, "bersih": 1}, "rows": [],
          "closing": {"hutang": 1, "uang_muka": 0, "bersih": 1},
          "jaminan": {"opening_balance": 0, "closing_balance": 5,
                      "rows": [{"date": "2026-11-30", "debit": 5, "credit": 0, "balance": 5, "doc_number": "UMP-1"}]},
          "by_entity": [{"jaminan": 5, "bersih": 1}]}
    out = nominal.samarkan(st, "pemasok_bersih", frozenset({"hutang"}))
    jm = out["jaminan"]
    assert (jm["closing_balance"], jm["rows"][0]["debit"], jm["rows"][0]["credit"]) == (nreg.MASK,) * 3, jm
    assert jm["rows"][0]["doc_number"] == "UMP-1" and out["by_entity"][0]["jaminan"] == nreg.MASK
