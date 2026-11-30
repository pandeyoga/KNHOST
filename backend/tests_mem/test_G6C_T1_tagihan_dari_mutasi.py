"""G6-C T1 (RB-2, keputusan O5-2/N6-Q2, F6, M22) — tagihan biaya DIBUAT dan DIBAYAR dari baris mutasi bank keluar.

Rencana `docs/superpowers/plans/2026-11-29-g6-c-tagihan-mutasi-aset.md` Tugas 1. Alur lewat API
`POST /api/bank-reconciliation/lines/{id}/catat` berjenis `tagihan_biaya_baru`: PERIKSA tanpa tulisan → klaim baris →
tagihan biaya ber-id tetap dari baris → Ajukan (di bawah batas dua orang: diposting pengaju) → bayar dari mutasi (kunci
niat `bank_line:<baris>:tagihan_biaya_baru:<generasi>`) → baris tertaut 1:1 ke kas pembayarannya.

Hitungan tangan (U2): mutasi keluar Rp 900.000 (≤ batas `kontrol.tagihan_biaya` Rp 1.000.000 → satu orang), satu baris
6-4100 Rp 900.000 tanpa PPN →
  jurnal tagihan  Dr 6-4100 900.000 / Cr 2-1120 900.000 (tanggal tagihan = tanggal mutasi 2026-11-12)
  jurnal kas bayar Dr 2-1120 900.000 / Cr 1-1100 900.000 → saldo Hutang Biaya PT untuk tagihan ini 0.
PT uji sendiri (`ent_uji_g6ct1`), tanggal mutasi 2026-11-12.
"""
import itertools

import pytest

from pembantu import pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BA = "ba_g6c_t1"
BASE = "/api/bank-reconciliation/lines"
TGL = "2026-11-12"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin, klien):
    eid = await pt_uji("G6CT1")
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA Biaya", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=eid, actor="uji",
                             reason="uji G6-C T1")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Gudang G6C T1"})
    assert r.status_code == 200, r.text
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}, "vid": r.json()["id"]}


async def _baris(db, ent, nominal=900_000, tanggal=TGL) -> str:
    i = next(_n)
    lid = f"stl_g6ct1_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": ent, "stmt_date": tanggal, "amount": float(nominal),
        "direction": "out", "description": f"TRF SEWA GUDANG {i}", "counterparty": "", "ref": "",
        "external_id": f"g6ct1-{i}", "status": "unmatched", "allocations": [], "matched_txn_ids": [],
        "suggestions": [], "match_type": "", "created_at": "2026-11-12T03:00:00+00:00"})
    return lid


def _isi(vid, nominal=900_000, **kw):
    return {"jenis": "tagihan_biaya_baru", "tagihan": {
        "vendor_id": vid, "supplier_invoice_no": kw.pop("inv", ""), "tax_mode": "non_ppn", "ppn_amount": 0,
        "lines": kw.pop("lines", None) or [{"description": "Sewa gudang November", "expense_account_code": "6-4100",
                                           "amount": nominal}], **kw}}


async def _line(db, lid):
    return await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})


async def _jurnal(db, source_type, source_id):
    je = await db.journal_entries.find_one({"source_type": source_type, "source_id": source_id,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in (je or {}).get("lines", [])}


async def _hitung(db):
    return (await db.vendor_bills.count_documents({}), await db.cash_transactions.count_documents({}))


async def test_G6C_T1_U1_total_beda_ditolak_tanpa_tulisan(klien, db, pt):
    lid = await _baris(db, pt["id"])
    sebelum = await _hitung(db)
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"], nominal=850_000))
    assert r.status_code == 400 and "harus sama dengan nominal mutasi" in r.json()["detail"], r.text
    assert await _hitung(db) == sebelum
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and "saga_lock" not in ln and not ln.get("dari_mutasi")
    # tanggal tagihan sesudah tanggal mutasi → 400, tanpa tulisan
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"], bill_date="2026-11-20"))
    assert r.status_code == 400 and "tanggal mutasi" in r.json()["detail"], r.text
    assert await _hitung(db) == sebelum


async def test_G6C_T1_U2_di_bawah_batas_diposting_dibayar_tertaut(klien, db, pt):
    lid = await _baris(db, pt["id"])
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"], inv="INV-T1-U2"))
    assert r.status_code == 200 and r.json()["hasil"] == "dicatat", r.text
    ln = await _line(db, lid)
    dm = ln["dari_mutasi"]
    assert ln["status"] == "matched" and ln["match_type"] == "dokumen" and dm["doc_type"] == "vendor_bill", ln
    b = await db.vendor_bills.find_one({"id": dm["doc_id"]}, {"_id": 0})
    assert (b["bill_type"], b["ap_ledger"], b["status"], b["bill_date"]) == ("expense", "biaya", "paid", TGL)
    assert b["dari_mutasi"]["line_id"] == lid and b["supplier_invoice_no"] == "INV-T1-U2"
    assert await _jurnal(db, "vendor_bill", b["id"]) == {("6-4100", 900_000, 0), ("2-1120", 0, 900_000)}
    kas = await db.cash_transactions.find({"ref_id": b["id"], "status": {"$ne": "void"}}, {"_id": 0}).to_list(5)
    assert len(kas) == 1 and kas[0]["account_id"] == BA and kas[0]["direction"] == "out"
    assert await _jurnal(db, "cash_transaction", kas[0]["id"]) == {("2-1120", 900_000, 0), ("1-1100", 0, 900_000)}
    assert ln["allocations"] == [{"txn_id": kas[0]["id"], "amount": 900_000.0}]
    assert dm["cash_txn_id"] == kas[0]["id"] and dm["doc_number"] == b["bill_number"]


async def test_G6C_T1_U3_kirim_ulang_tetap_satu(klien, db, pt):
    lid = await _baris(db, pt["id"])
    assert (await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))).status_code == 200
    bid = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))
    assert r.status_code == 400, r.text   # baris sudah tertaut
    assert await db.vendor_bills.count_documents({"dari_mutasi.line_id": lid}) == 1
    assert await db.cash_transactions.count_documents({"ref_id": bid, "status": {"$ne": "void"}}) == 1


async def test_G6C_T1_U4_izin(klien, db, pt, akun, sesi, peran_tanpa_acuan):
    lid = await _baris(db, pt["id"])
    tanpa_bayar = await peran_tanpa_acuan({"cash": ["view"], "expense_bill": ["view", "create", "update"]},
                                          label="G6C T1 tanpa bayar")
    h = await sesi(await akun(tanpa_bayar, entitas=(pt["id"],)), entitas=pt["id"])
    pil = {x["id"]: x for x in (await klien.get(f"{BASE}/{lid}/catat-pilihan", headers=h)).json()["jenis"]}
    assert pil["tagihan_biaya_baru"]["tersedia"] is False and pil["tagihan_biaya_baru"]["alasan"]
    r = await klien.post(f"{BASE}/{lid}/catat", headers=h, json=_isi(pt["vid"]))
    assert r.status_code == 403, r.text
    lengkap = await peran_tanpa_acuan({"cash": ["view"], "expense_bill": ["view", "create", "update", "pay"]},
                                      label="G6C T1 tagihan biaya saja")
    h = await sesi(await akun(lengkap, entitas=(pt["id"],)), entitas=pt["id"])
    pil = {x["id"]: x for x in (await klien.get(f"{BASE}/{lid}/catat-pilihan", headers=h)).json()["jenis"]}
    tb = pil["tagihan_biaya_baru"]
    assert tb["tersedia"] is True and tb["golongan"] == "dokumen", tb
    assert any(p["id"] == pt["vid"] for p in tb["pemasok"]) and tb["akun_beban"]
    r = await klien.post(f"{BASE}/{lid}/catat", headers=h, json=_isi(pt["vid"]))
    assert r.status_code == 200, r.text


async def test_G6C_T1_U5_tagihan_biaya_mati_409_tanpa_tulisan(klien, db, pt):
    lid = await _baris(db, pt["id"])
    await resolver.set_value("tagihan_biaya.aktif", False, scope_type="entity", scope_id=pt["id"], actor="uji",
                             reason="uji G6-C T1 mati")
    try:
        sebelum = await _hitung(db)
        r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))
        assert r.status_code == 409 and "belum dipakai" in r.json()["detail"], r.text
        assert await _hitung(db) == sebelum
    finally:
        await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=pt["id"], actor="uji",
                                 reason="uji G6-C T1 nyala")


async def test_G6C_T1_U6_jurnal_bayar_gagal_ulang_dari_baris(klien, db, pt, paksa_jurnal_gagal):
    lid = await _baris(db, pt["id"])
    # dua kali: sisip kas pertama + ulang `ensure_posted` sebelum tautan (keduanya gagal)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=2):
        r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))
    assert r.status_code == 409 and "jurnalnya gagal" in r.json()["detail"], r.text
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and ln["dari_mutasi"]["status"] == "proses" and "saga_lock" not in ln
    bid = ln["dari_mutasi"]["doc_id"]
    assert (await db.vendor_bills.find_one({"id": bid}))["status"] == "paid"
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))
    assert r.status_code == 200, r.text
    assert (await _line(db, lid))["status"] == "matched"
    assert await db.vendor_bills.count_documents({"dari_mutasi.line_id": lid}) == 1
    assert await db.cash_transactions.count_documents({"ref_id": bid, "status": {"$ne": "void"}}) == 1


async def test_G6C_T1_U7_lampiran_wajib_dari_baris(klien, db, pt):
    await resolver.set_value("tagihan_biaya.wajib_lampiran", True, scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G6-C T1 lampiran")
    try:
        lid = await _baris(db, pt["id"])
        sebelum = await _hitung(db)
        r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))
        assert r.status_code == 409 and "Lampirkan" in r.json()["detail"], r.text
        assert await _hitung(db) == sebelum
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
        r = await klien.post(f"{BASE}/{lid}/lampiran", headers=pt["h"],
                             files={"file": ("nota.png", png, "image/png")})
        assert r.status_code == 200, r.text
        att = r.json()["id"]
        r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"], lampiran_ids=[att]))
        assert r.status_code == 200, r.text
        b = await db.vendor_bills.find_one({"dari_mutasi.line_id": lid}, {"_id": 0})
        assert [a["id"] for a in b["attachments"]] == [att]
    finally:
        await resolver.set_value("tagihan_biaya.wajib_lampiran", False, scope_type="entity", scope_id=pt["id"],
                                 actor="uji", reason="uji G6-C T1 lampiran selesai")


async def test_G6C_T1_U8_pilihan_arahan_tetap_dan_f8_menunjuk_jalur_baru(klien, db, pt):
    from services import bank_line_booking_service as cdm
    lid = await _baris(db, pt["id"])
    pil = {x["id"]: x for x in (await klien.get(f"{BASE}/{lid}/catat-pilihan", headers=pt["h"])).json()["jenis"]}
    assert pil["tagihan_biaya"]["golongan"] == "arahan" and pil["tagihan_biaya"]["tersedia"] is True
    assert pil["tagihan_biaya_baru"]["golongan"] == "dokumen" and pil["tagihan_biaya_baru"]["tersedia"] is True
    pesan = await cdm.pesan_f8(pt["id"], 1_000_000)
    assert "Buat tagihan biaya dari mutasi ini" in pesan and "Bayar pemasok" in pesan, pesan


def test_G6C_T1_U9_nominal_terdaftar():
    """Isian uang baru jenis `tagihan_biaya_baru` di respons Catat dari mutasi terdaftar di registri nominal."""
    import nominal_registry as nr
    from services import nominal
    assert nominal.jalur_untuk("/api/bank-reconciliation/lines/bl_1/catat") == "catat_mutasi"
    for k in ("amount", "batas_nominal", "grand_total", "total"):
        assert k in nr.KUNCI_CATAT_MUTASI, k


async def test_G6C_T1_U10_jurnal_bayar_gagal_ulang_dari_posting_gagal(klien, db, pt, paksa_jurnal_gagal):
    """Kas bayar yang jurnalnya gagal diulang dari panel Posting Gagal (Transaksi Kas) → baris mutasi asalnya ikut
    tertaut (`lanjut_dari_kas` → `tautkan_dokumen("vendor_bill", …)`), tetap satu kas."""
    lid = await _baris(db, pt["id"])
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=2):
        r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))
    assert r.status_code == 409, r.text
    bid = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    kas = await db.cash_transactions.find_one({"ref_id": bid, "status": {"$ne": "void"}}, {"_id": 0})
    assert kas["gl_status"] == "failed"
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{kas['id']}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    ln = await _line(db, lid)
    assert ln["status"] == "matched" and ln["dari_mutasi"]["status"] == "tertaut", ln
    assert await db.cash_transactions.count_documents({"ref_id": bid, "status": {"$ne": "void"}}) == 1
