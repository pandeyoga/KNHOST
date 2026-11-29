"""G1-B (TAX-S) Tugas 3 — posting Setor pajak menurut kontrak `02_STANDAR.md` §1 + kewajiban per masa dari buku besar
(`docs/superpowers/plans/2026-11-29-g1-b-setor-pajak.md`).

Persiapan (FIXTURE, sisip langsung): PT uji `ent_uji_g1bp` (kode G1BP) + rekening bank `rek_g1bp`; jurnal uji Oktober
2026: penjualan Rp 1.000.000 + PPN keluaran Rp 100.000 (Dr 1-1200 1.100.000 / Cr 4-1000 1.000.000 / Cr 2-1200
100.000) dan potong PPh 23 Rp 50.000 (Dr 2-1100 50.000 / Cr 2-1300 50.000). "Hari ini" dibekukan 10 Nov 2026 10.00 WIB.
Draf, pemetaan akun, posting, panel Posting Gagal, dan Cocokkan rekonsiliasi lewat API (ALUR).

Hitungan tangan:
  Kewajiban PPN Okt = kredit 100.000 − debit 0 = 100.000 (akun pemetaan 2-1200). Setor 100.000 bertanggal 10 Nov →
  Dr 2-1200 100.000 / Cr kas 100.000; saldo 2-1200 PT = −100.000 + 100.000 = 0. Kewajiban Okt sesudahnya tetap 100.000,
  disetor 100.000, sisa 0.
  Setor PPN masa Nov 40.000 (kewajiban Nov 0): selisih +40.000 diizinkan; kewajiban Nov tetap 0 (jurnal setor tidak
  dihitung), sisa 0 − 40.000 = −40.000; buku besar PPN keluaran rekap Nov = 0 (bukan −40.000).
"""
import datetime

import pytest

from pembantu import jumlah, jurnal, pt_uji as _pt_uji

pytestmark = pytest.mark.anyio
HARI_INI = datetime.datetime(2026, 11, 10, 3, 0, tzinfo=datetime.timezone.utc)
BASE = "/api/tax/remittances"
REK = "rek_g1bp"


@pytest.fixture(scope="module", autouse=True)
def _hari_ini():
    from services import book_date
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: HARI_INI)
        yield


@pytest.fixture(scope="module")
async def pt(aplikasi, db):
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await _pt_uji("G1BP")
    invalidate_status_cache()
    await db.bank_accounts.insert_one({"id": REK, "name": "BCA G1BP", "entity_id": eid, "account_type": "bank",
                                       "cash_type": "kas_besar", "bank_name": "BCA", "account_number": "1",
                                       "is_active": True, "opening_balance": 50_000_000.0})
    await jurnal(eid, "2026-10-15", [("1-1200", 1_100_000, 0), ("4-1000", 0, 1_000_000), ("2-1200", 0, 100_000)],
                 "uji penjualan ber-PPN", "uji_g1bp_jual")
    await jurnal(eid, "2026-10-20", [("2-1100", 50_000, 0), ("2-1300", 0, 50_000)], "uji potong PPh 23",
                 "uji_g1bp_pph23")
    return eid


@pytest.fixture(scope="module")
async def adm(sesi, pt):
    return await sesi("admin@kainnusantara.id", entitas=pt)


async def _draf(klien, h, kunci, **ubah):
    body = {"jenis": "ppn", "masa": "2026-10", "nominal": 100_000, "tanggal_setor": "2026-11-10", "account_id": REK,
            **ubah}
    r = await klien.post(BASE, headers={**h, "Idempotency-Key": kunci}, json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _petakan(klien, h, kunci, kode, pt):
    r = await klien.put(f"/api/gl/account-mappings/{kunci}", headers=h, json={
        "entity_id": pt, "account_code": kode, "reason": "uji G1-B posting"})
    assert r.status_code == 200, r.text


async def _jurnal_kas(db, cash_id):
    return await db.journal_entries.find({"source_type": "cash_transaction", "source_id": cash_id,
                                          "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


def _baris(je):
    return sorted((ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in je["lines"])


async def _kew(klien, h, masa):
    r = await klien.get(f"{BASE}/outstanding", headers=h, params={"period": masa})
    assert r.status_code == 200, r.text
    return {it["jenis"]: it for it in r.json()["items"]}


async def test_G1B_T3_U1_akun_belum_dipetakan_409_tanpa_tulisan(klien, db, adm, pt):
    d = await _draf(klien, adm, "g1bp-u1")
    r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == ('Akun "Hutang PPN (setor PPN)" untuk setor PPN belum diatur untuk Uji G1BP. Isi di '
                                  'Pengaturan › Keuangan & Pajak › Pemetaan Akun, lalu posting lagi.')
    assert (await db.tax_remittances.find_one({"id": d["id"]}))["status"] == "draf"
    assert await jumlah("cash_transactions", {"ref_type": "tax_remittance"}) == 0
    kew = await _kew(klien, adm, "2026-10")
    assert kew["ppn"]["akun_siap"] is False and kew["ppn"]["kewajiban"] is None and kew["ppn"]["sisa"] is None


async def test_G1B_T3_U2_kewajiban_dari_buku_besar(klien, adm, pt):
    await _petakan(klien, adm, "pajak.hutang_ppn", "2-1200", pt)
    kew = await _kew(klien, adm, "2026-10")
    assert (kew["ppn"]["akun_kode"], kew["ppn"]["kewajiban"], kew["ppn"]["disetor"], kew["ppn"]["sisa"]) == \
        ("2-1200", 100_000, 0, 100_000)
    assert kew["pph23"]["akun_siap"] is False
    r = await klien.get(f"{BASE}/jenis", headers=adm)
    assert [(j["kode"], j["akun_siap"], j["akun_kode"]) for j in r.json()["items"]][0] == ("ppn", True, "2-1200")


async def test_G1B_T3_U3_periode_tertutup_409_tanpa_kas(klien, db, adm, pt, paksa_jurnal_gagal):
    d = await db.tax_remittances.find_one({"entity_id": pt, "status": "draf"}, {"_id": 0})
    async with paksa_jurnal_gagal("periode", entity_id=pt, period_key="2026-11"):
        r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
    assert r.status_code == 409, r.text
    assert (await db.tax_remittances.find_one({"id": d["id"]}))["status"] == "draf"
    assert await jumlah("cash_transactions", {"ref_type": "tax_remittance"}) == 0


async def test_G1B_T3_U4_akun_nonaktif_409_tanpa_kas(klien, db, adm, pt, paksa_jurnal_gagal):
    d = await db.tax_remittances.find_one({"entity_id": pt, "status": "draf"}, {"_id": 0})
    async with paksa_jurnal_gagal("akun", entity_id=pt, kode_akun="2-1200"):
        r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
    assert r.status_code == 409 and "belum bisa diposting" in r.json()["detail"], r.text
    assert (await db.tax_remittances.find_one({"id": d["id"]}))["status"] == "draf"
    assert await jumlah("cash_transactions", {"ref_type": "tax_remittance"}) == 0


async def test_G1B_T3_U5_posting_satu_kas_satu_jurnal(klien, db, adm, pt):
    from pembantu import saldo_akun
    d = await db.tax_remittances.find_one({"entity_id": pt, "status": "draf"}, {"_id": 0})
    r = await klien.post(f"{BASE}/{d['id']}/post", headers={**adm, "Idempotency-Key": "g1bp-u5-post"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["status"], j["gl_status"], j["contra_account_code"]) == ("diposting", "posted", "2-1200")
    assert j["potret_kewajiban"] == {"kewajiban": 100_000, "disetor_akun": 0, "sisa": 100_000, "selisih": 0}
    kas = await db.cash_transactions.find({"ref_type": "tax_remittance", "ref_id": d["id"]}, {"_id": 0}).to_list(5)
    assert len(kas) == 1 and (kas[0]["direction"], kas[0]["amount"], kas[0]["account_id"]) == ("out", 100_000, REK)
    assert kas[0]["id"] == j["cash_txn_id"] and kas[0]["txn_date"].startswith("2026-11-10")
    jes = await _jurnal_kas(db, kas[0]["id"])
    assert len(jes) == 1 and jes[0]["id"] == j["journal_entry_id"] and jes[0]["date"] == "2026-11-10"
    akun_kas = kas[0]["account_code"]
    assert _baris(jes[0]) == sorted([("2-1200", 100_000, 0), (akun_kas, 0, 100_000)])
    assert await saldo_akun("2-1200", pt) == 0   # −100.000 (faktur) + 100.000 (setor)
    # Kirim ulang posting (kunci sama / kunci lain) = jawaban sama, tanpa kas & jurnal kedua.
    for h in ({**adm, "Idempotency-Key": "g1bp-u5-post"}, adm):
        r = await klien.post(f"{BASE}/{d['id']}/post", headers=h)
        assert r.status_code == 200 and r.json()["journal_entry_id"] == j["journal_entry_id"], r.text
    assert await jumlah("cash_transactions", {"ref_type": "tax_remittance"}) == 1
    assert len(await _jurnal_kas(db, kas[0]["id"])) == 1
    kew = await _kew(klien, adm, "2026-10")
    assert (kew["ppn"]["kewajiban"], kew["ppn"]["disetor"], kew["ppn"]["sisa"]) == (100_000, 100_000, 0)
    # Draf yang sudah diposting: hanya NTPN yang bisa diubah.
    r = await klien.patch(f"{BASE}/{d['id']}", headers=adm, json={"nominal": 1})
    assert r.status_code == 409 and "hanya nomor bukti setor" in r.json()["detail"], r.text
    r = await klien.patch(f"{BASE}/{d['id']}", headers=adm, json={"ntpn": "0123456789ABCDEF"})
    assert r.status_code == 200 and r.json()["ntpn"] == "0123456789ABCDEF", r.text


async def test_G1B_T3_U6_selisih_boleh_dan_jurnal_setor_tidak_mengurangi_kewajiban(klien, db, adm, pt):
    d = await _draf(klien, adm, "g1bp-u6", masa="2026-11", nominal=40_000)
    r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
    assert r.status_code == 200, r.text
    assert r.json()["potret_kewajiban"] == {"kewajiban": 0, "disetor_akun": 0, "sisa": 0, "selisih": 40_000}
    kew = await _kew(klien, adm, "2026-11")
    assert (kew["ppn"]["kewajiban"], kew["ppn"]["disetor"], kew["ppn"]["sisa"]) == (0, 40_000, -40_000)


async def test_G1B_T3_U7_rekap_ppn_buku_besar_tidak_bergeser(klien, adm, pt):
    r = await klien.get("/api/tax/summary", headers=adm, params={"entity_id": pt, "period": "2026-11"})
    assert r.status_code == 200, r.text
    assert r.json()["ppn"]["keluaran"]["gl_ppn"] == 0, r.json()["ppn"]["keluaran"]
    assert "2026-11" in r.json()["periods"] and "2026-10" in r.json()["periods"]
    r = await klien.get("/api/tax/summary", headers=adm, params={"entity_id": pt, "period": "2026-10"})
    assert r.json()["ppn"]["keluaran"]["gl_ppn"] == 100_000


async def test_G1B_T3_U8_jurnal_gagal_panel_lalu_ulang(klien, db, adm, pt, paksa_jurnal_gagal):
    await _petakan(klien, adm, "pajak.hutang_pph23", "2-1300", pt)
    d = await _draf(klien, adm, "g1bp-u8", jenis="pph23", nominal=50_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt, source_type="cash_transaction") as gagal:
        r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
    assert gagal and r.status_code == 409 and "Posting Gagal" in r.json()["detail"], r.text
    doc = await db.tax_remittances.find_one({"id": d["id"]}, {"_id": 0})
    assert (doc["status"], doc["gl_status"]) == ("memposting", "failed") and doc["cash_txn_id"]
    kas = await db.cash_transactions.find_one({"id": doc["cash_txn_id"]}, {"_id": 0})
    assert kas["gl_status"] == "failed" and await _jurnal_kas(db, kas["id"]) == []
    r = await klien.get("/api/finance/posting-failures", headers=adm, params={"kind": "cash_transaction"})
    assert kas["id"] in [x["id"] for x in r.json()["items"]], r.text
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{kas['id']}/retry", headers=adm)
    assert r.status_code == 200 and r.json()["gl_status"] == "posted", r.text
    doc = await db.tax_remittances.find_one({"id": d["id"]}, {"_id": 0})
    jes = await _jurnal_kas(db, kas["id"])
    assert (doc["status"], doc["gl_status"]) == ("diposting", "posted") and len(jes) == 1
    assert doc["journal_entry_id"] == jes[0]["id"]
    assert _baris(jes[0]) == sorted([("2-1300", 50_000, 0), (kas["account_code"], 0, 50_000)])
    r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)   # ulang = sama
    assert r.status_code == 200 and len(await _jurnal_kas(db, kas["id"])) == 1
    assert await jumlah("cash_transactions", {"ref_type": "tax_remittance", "ref_id": d["id"]}) == 1


async def test_G1B_T3_U9_ulang_dari_dokumen_sesudah_gagal(klien, db, adm, pt, paksa_jurnal_gagal):
    """Jurnal gagal → POST /post lagi (bukan dari panel) meneruskan langkah EFEK yang sama: tetap satu kas, satu jurnal."""
    d = await _draf(klien, adm, "g1bp-u9", jenis="pph23", nominal=5_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt, source_type="cash_transaction"):
        r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
    assert r.status_code == 409, r.text
    r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
    assert r.status_code == 200 and r.json()["status"] == "diposting", r.text
    kas = await db.cash_transactions.find({"ref_id": d["id"]}, {"_id": 0}).to_list(5)
    assert len(kas) == 1 and len(await _jurnal_kas(db, kas[0]["id"])) == 1


async def test_G1B_T3_U10_izin_posting_terpisah(klien, db, akun, sesi, adm, pt, peran_tanpa_acuan,
                                                peran_manajer_kosong):
    d = await _draf(klien, adm, "g1bp-u10", jenis="pph23", nominal=1_000)
    buat = await sesi(await akun(await peran_tanpa_acuan({"tax_remittance": ["view", "create"]}), entitas=(pt,)),
                      entitas=pt)
    post = await sesi(await akun(await peran_tanpa_acuan({"tax_remittance": ["post"]}), entitas=(pt,)), entitas=pt)
    kosong = await sesi(await akun(await peran_manajer_kosong(), entitas=(pt,)), entitas=pt)
    assert (await klien.post(f"{BASE}/{d['id']}/post", headers=buat)).status_code == 403
    assert (await klien.post(f"{BASE}/{d['id']}/post", headers=kosong)).status_code == 403
    r = await klien.post(f"{BASE}/{d['id']}/post", headers=post)
    assert r.status_code == 200 and r.json()["status"] == "diposting", r.text


async def test_G1B_T3_U11_kas_setoran_bisa_dicocokkan_mutasi_bank(klien, db, adm, pt):
    from services import gl_service as gl
    setor = await db.tax_remittances.find_one({"entity_id": pt, "jenis": "ppn", "masa": "2026-10"}, {"_id": 0})
    await db.bank_statement_lines.insert_one({
        "id": "stl_g1bp_1", "bank_account_id": REK, "entity_id": pt, "stmt_date": "2026-11-10", "amount": 100_000.0,
        "direction": "out", "description": "SETOR PAJAK MPN", "counterparty": "", "desc_key": "", "ref": "",
        "external_id": "stl_g1bp_1", "balance": 0.0, "status": "unmatched", "match_kind": "", "matched_txn_id": "",
        "matched_txn_ids": [], "allocations": [], "score": 0, "score_explain": [], "suggestions": [],
        "match_type": "", "matched_at": "", "matched_by": "", "holding": {}, "holding_allocated": [],
        "holding_remaining": 0.0, "import_batch": "g1bp", "format_id": "", "created_at": gl.now_iso(),
        "updated_at": gl.now_iso()})
    r = await klien.get("/api/bank-reconciliation/lines/stl_g1bp_1/candidates", headers=adm)
    assert r.status_code == 200, r.text
    calon = r.json().get("candidates") if isinstance(r.json(), dict) else r.json()
    assert setor["cash_txn_id"] in str(calon), r.text
    r = await klien.post("/api/bank-reconciliation/lines/stl_g1bp_1/match", headers=adm,
                         json={"txn_id": setor["cash_txn_id"]})
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"id": setor["cash_txn_id"]}, {"_id": 0})
    assert kas["reconciled_amount"] == 100_000
