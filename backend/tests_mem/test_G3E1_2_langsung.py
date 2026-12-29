"""G3-E1 (RB-1) Tugas 2 — catat LANGSUNG dari mutasi: biaya bank, bunga, biaya berakun pilihan, pendapatan lain, prive.

Kontrak posting `02` §1: PERIKSA tanpa tulisan → klaim baris → kas satu pintu (`create_cash`, id tetap per (baris,
jenis)) → jurnal tahan-gagal → tautan → selesai. Ulang dengan id baris yang sama meneruskan, tidak menggandakan.
PT uji sendiri (`ent_uji_g3e12`) supaya pengaturan per PT tidak bocor ke berkas lain.
"""
import asyncio
import itertools
from types import SimpleNamespace

import pytest

from pembantu import aktifkan_akun, nonaktifkan_akun, pt_uji, tutup_periode
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BA = "ba_g3e1_t2"
BASE = "/api/bank-reconciliation/lines"
AKTOR = {"id": "uji", "name": "uji G3-E1"}
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from services import gl_service as gl
    eid = await pt_uji("G3E12")
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA G3E1 T2", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    await gl.create_account(SimpleNamespace(code="3-1900", name="Prive Uji", type="equity", parent_code="3-0000",
                                            is_postable=True, description="", currency="IDR"), entity_id=eid)
    await resolver.set_value("bank.catat_mutasi_akun_keluar", ["6-3000", "6-2000"], scope_type="entity",
                             scope_id=eid, actor="uji", reason="uji G3-E1 T2")
    await resolver.set_value("bank.catat_mutasi_akun_masuk", ["4-9000"], scope_type="entity", scope_id=eid,
                             actor="uji", reason="uji G3-E1 T2")
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _baris(db, ent, arah="out", nominal=250_000, tanggal="2026-11-10") -> str:
    i = next(_n)
    lid = f"stl_g3e1t2_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": ent, "stmt_date": tanggal, "amount": float(nominal),
        "direction": arah, "description": f"mutasi uji T2 {i}", "counterparty": "", "ref": "",
        "external_id": f"g3e1t2-{i}", "status": "unmatched", "allocations": [], "matched_txn_ids": [],
        "suggestions": [], "match_type": "", "created_at": "2026-11-10T03:00:00+00:00"})
    return lid


async def _kas(db, lid):
    return await db.cash_transactions.find({"ref_type": "bank_statement_line", "ref_id": lid,
                                            "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


async def _baris_jurnal(db, kas_id):
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas_id,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    assert je, "jurnal kas tidak ada"
    return {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]}, je


async def _catat(klien, h, lid, **isi):
    return await klien.post(f"{BASE}/{lid}/catat", headers=h, json=isi)


async def _line(db, lid):
    return await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})


# ── U1 — biaya bank lewat pintu baru = jurnal identik dengan jalur lama (book-charge) ────────────────────────────────
async def test_G3E1_T2_U1_biaya_bank_identik_dengan_jalur_lama(klien, db, pt):
    from services import cash_ledger
    a = await _baris(db, pt["id"], nominal=6_500)
    b = await _baris(db, pt["id"], nominal=6_500)
    r1 = await _catat(klien, pt["h"], a, jenis="biaya_bank")
    r2 = await klien.post(f"{BASE}/{b}/book-charge", headers=pt["h"], json={"kind": "charge"})
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    hasil = []
    for lid in (a, b):
        kas = await _kas(db, lid)
        assert len(kas) == 1
        k = kas[0]
        assert k["id"] == cash_ledger.cash_id("bank_statement_line", lid, "out", "charge")
        assert (k["category"], k["seq"], k["contra_account_code"], k["gl_status"]) == (
            "biaya administrasi bank", "charge", "6-8000", "posted")
        baris, je = await _baris_jurnal(db, k["id"])
        hasil.append((baris, k["description"].replace(lid[-1], "")))
        ln = await _line(db, lid)
        assert ln["status"] == "matched" and ln["match_type"] == "charge"
        assert ln["charge"]["kind"] == "charge" and ln["charge"]["jenis"] == "biaya_bank"
        assert ln["charge"]["cash_txn_id"] == k["id"] and ln["charge"]["je_id"] == je["id"]
        assert "saga_lock" not in ln and "match_lock" not in ln
    assert hasil[0][0] == hasil[1][0] == {("6-8000", 6_500.0, 0.0), ("1-1100", 0.0, 6_500.0)}
    assert r1.json()["hasil"] == "dicatat" and r1.json()["cash_number"]


async def test_G3E1_T2_U2_bunga_identik(klien, db, pt):
    a = await _baris(db, pt["id"], "in", 15_000)
    r = await _catat(klien, pt["h"], a, jenis="bunga")
    assert r.status_code == 200, r.text
    kas = (await _kas(db, a))[0]
    assert (kas["direction"], kas["category"], kas["seq"]) == ("in", "pendapatan bunga bank", "charge")
    assert (await _baris_jurnal(db, kas["id"]))[0] == {("1-1100", 15_000.0, 0.0), ("4-9000", 0.0, 15_000.0)}
    assert (await _line(db, a))["charge"]["kind"] == "interest"


# ── U3 — biaya berakun pilihan, pendapatan lain, prive ───────────────────────────────────────────────────────────
async def test_G3E1_T2_U3_biaya_berakun_pilihan(klien, db, pt):
    a = await _baris(db, pt["id"], nominal=850_000)
    r = await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-3000", note="listrik November")
    assert r.status_code == 200, r.text
    kas = (await _kas(db, a))[0]
    assert (kas["seq"], kas["contra_account_code"]) == ("biaya", "6-3000")
    assert (await _baris_jurnal(db, kas["id"]))[0] == {("6-3000", 850_000.0, 0.0), ("1-1100", 0.0, 850_000.0)}
    ln = await _line(db, a)
    assert ln["charge"]["jenis"] == "biaya" and ln["charge"]["account_name"] == "Beban Utilitas"
    assert ln["charge"]["note"] == "listrik November"


async def test_G3E1_T2_U4_pendapatan_lain(klien, db, pt):
    a = await _baris(db, pt["id"], "in", 2_000_000)
    r = await _catat(klien, pt["h"], a, jenis="pendapatan", account_code="4-9000")
    assert r.status_code == 200, r.text
    kas = (await _kas(db, a))[0]
    assert (await _baris_jurnal(db, kas["id"]))[0] == {("1-1100", 2_000_000.0, 0.0), ("4-9000", 0.0, 2_000_000.0)}


async def test_G3E1_T2_U5_prive_berakun_pemetaan(klien, db, pt):
    from services import gl_mapping_service as glm
    a = await _baris(db, pt["id"], nominal=500_000)
    n = await db.cash_transactions.count_documents({})
    r = await _catat(klien, pt["h"], a, jenis="prive")
    assert r.status_code == 409 and "Akun Prive belum ditetapkan" in r.json()["detail"], r.text
    assert await db.cash_transactions.count_documents({}) == n
    await glm.set_mapping("ekuitas.prive", pt["id"], "3-1900", "uji G3-E1 T2", AKTOR)
    r = await _catat(klien, pt["h"], a, jenis="prive")
    assert r.status_code == 200, r.text
    kas = (await _kas(db, a))[0]
    assert (await _baris_jurnal(db, kas["id"]))[0] == {("3-1900", 500_000.0, 0.0), ("1-1100", 0.0, 500_000.0)}


# ── U6 — PERIKSA menolak tanpa tulisan apa pun ───────────────────────────────────────────────────────────────────
async def test_G3E1_T2_U6_penolakan_tanpa_tulisan(klien, db, pt):
    a = await _baris(db, pt["id"], nominal=250_000)
    masuk = await _baris(db, pt["id"], "in", 10_000)
    n = await db.cash_transactions.count_documents({})
    kasus = [
        (a, {"jenis": "biaya"}, 400, "Pilih akun"),
        (a, {"jenis": "biaya", "account_code": "6-4000"}, 400, "tidak ada di daftar"),
        (a, {"jenis": "biaya", "account_code": "1-1200"}, 400, "akun kontrol"),
        (masuk, {"jenis": "biaya", "account_code": "6-3000"}, 400, "dana keluar"),
        (a, {"jenis": "bunga"}, 400, "dana masuk"),
        (a, {"jenis": "tagihan_biaya"}, 400, "Bayar pemasok"),   # perbaikan G4 (I-3) — arahan, bukan "belum ada"
        (a, {"jenis": "apa_saja"}, 400, "Jenis pencatatan"),
    ]
    for lid, isi, kode, pesan in kasus:
        r = await _catat(klien, pt["h"], lid, **isi)
        assert r.status_code == kode and pesan.lower() in r.json()["detail"].lower(), (isi, r.text)
    await db.bank_statement_lines.update_one({"id": a}, {"$set": {"status": "ignored"}})
    r = await _catat(klien, pt["h"], a, jenis="biaya_bank")
    assert r.status_code == 400 and "diabaikan" in r.json()["detail"], r.text
    await db.bank_statement_lines.update_one({"id": a}, {"$set": {"status": "unmatched"}})
    assert await db.cash_transactions.count_documents({}) == n
    ln = await _line(db, a)
    assert ln["status"] == "unmatched" and "saga_lock" not in ln and not ln.get("charge")


async def test_G3E1_T2_U7_batas_f8_biaya(klien, db, pt):
    a = await _baris(db, pt["id"], nominal=250_000)
    await resolver.set_value("kas.batas_biaya_tanpa_tagihan", 100_000, scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji F8")
    try:
        n = await db.cash_transactions.count_documents({})
        r = await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-3000")
        assert r.status_code == 409 and "tagihan biaya" in r.json()["detail"], r.text
        assert "Rp 100.000" in r.json()["detail"] or "Rp100.000" in r.json()["detail"], r.text
        assert await db.cash_transactions.count_documents({}) == n
        # biaya bank tidak terkena F8
        r = await _catat(klien, pt["h"], a, jenis="biaya_bank")
        assert r.status_code == 200, r.text
    finally:
        await resolver.clear_layer("kas.batas_biaya_tanpa_tagihan", scope_type="entity", scope_id=pt["id"],
                                   actor="uji", reason="pulihkan uji F8")


async def test_G3E1_T2_U8_periode_tertutup_dan_akun_nonaktif(klien, db, pt):
    a = await _baris(db, pt["id"], nominal=75_000, tanggal="2026-09-15")
    c = await tutup_periode(pt["id"], "2026-09")
    try:
        n = await db.cash_transactions.count_documents({})
        r = await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-3000")
        assert r.status_code == 409, r.text
        assert await db.cash_transactions.count_documents({}) == n
        assert "saga_lock" not in await _line(db, a)
    finally:
        await db.period_closings.delete_one({"id": c["id"]})
    b = await _baris(db, pt["id"], nominal=75_000)
    await nonaktifkan_akun(pt["id"], "6-2000")
    try:
        n = await db.cash_transactions.count_documents({})
        r = await _catat(klien, pt["h"], b, jenis="biaya", account_code="6-2000")
        assert r.status_code == 400, r.text
        assert await db.cash_transactions.count_documents({}) == n
    finally:
        await aktifkan_akun(pt["id"], "6-2000")


# ── U9 — jurnal gagal → kas `failed`, baris tidak tertaut → ulang dari baris / dari Posting Gagal ─────────────────
async def test_G3E1_T2_U9_jurnal_gagal_lalu_ulang_dari_baris(klien, db, pt, paksa_jurnal_gagal):
    a = await _baris(db, pt["id"], nominal=125_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        r = await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-3000")
    assert r.status_code == 409 and "jurnalnya gagal" in r.text, r.text
    kas = await _kas(db, a)
    assert len(kas) == 1 and kas[0]["gl_status"] == "failed"
    ln = await _line(db, a)
    assert ln["status"] == "unmatched" and "saga_lock" not in ln
    r = await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-3000")
    assert r.status_code == 200, r.text
    kas2 = await _kas(db, a)
    assert [k["id"] for k in kas2] == [kas[0]["id"]] and kas2[0]["gl_status"] == "posted"
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction", "source_id": kas[0]["id"],
                                                     "status": {"$ne": "void"}}) == 1
    assert (await _line(db, a))["status"] == "matched"


async def test_G3E1_T2_U10_ulang_dari_posting_gagal_menautkan_baris(klien, db, pt, paksa_jurnal_gagal):
    a = await _baris(db, pt["id"], nominal=135_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        r = await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-2000", note="sewa")
    assert r.status_code == 409, r.text
    kas = (await _kas(db, a))[0]
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{kas['id']}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    ln = await _line(db, a)
    assert ln["status"] == "matched" and ln["charge"]["cash_txn_id"] == kas["id"], ln
    assert ln["charge"]["jenis"] == "biaya" and ln["charge"]["account_code"] == "6-2000"
    assert ln["allocations"] == [{"txn_id": kas["id"], "amount": 135_000.0}]
    assert (await db.cash_transactions.find_one({"id": kas["id"]}))["reconciled_amount"] == 135_000.0


# ── U11 — Lepas = jurnal balik + baris belum cocok; catat lagi → kas baru ────────────────────────────────────────
async def test_G3E1_T2_U11_lepas_membalik_lalu_catat_lagi(klien, db, pt):
    a = await _baris(db, pt["id"], nominal=90_000)
    assert (await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-3000")).status_code == 200
    kas = (await _kas(db, a))[0]
    r = await klien.post(f"{BASE}/{a}/unmatch", headers=pt["h"])
    assert r.status_code == 400 and "Alasan" in r.json()["detail"], r.text   # PP-41 (PG-560) — kasnya ikut dibatalkan, jadi beralasan
    r = await klien.post(f"{BASE}/{a}/unmatch", headers=pt["h"], json={"reason": "salah akun biaya"})
    assert r.status_code == 200, r.text
    ln = await _line(db, a)
    assert ln["status"] == "unmatched" and not ln.get("charge")
    batal = await db.cash_transactions.find_one({"id": kas["id"]})
    assert batal["status"] == "void" and batal["void_reason"] == "salah akun biaya"
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction_reversal",
                                                     "source_id": kas["id"]}) == 1
    r = await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-2000")
    assert r.status_code == 200, r.text
    baru = await _kas(db, a)
    assert len(baru) == 1 and baru[0]["id"] != kas["id"] and baru[0]["contra_account_code"] == "6-2000"


async def test_G3E1_T2_U12_dua_klik_bersamaan_satu_kas(klien, db, pt):
    a = await _baris(db, pt["id"], nominal=40_000)
    r1, r2 = await asyncio.gather(_catat(klien, pt["h"], a, jenis="biaya_bank"),
                                  _catat(klien, pt["h"], a, jenis="biaya_bank"))
    kode = sorted([r1.status_code, r2.status_code])
    assert kode[0] == 200 and kode[1] in (400, 409), (r1.text, r2.text)
    assert len(await _kas(db, a)) == 1


# ── U13 — izin per jenis: `bank_line.post` (peran tanpa acuan → 200; Manajer kosong → 403; `cash.create` saja → 403) ─
async def test_G3E1_T2_U13_izin(klien, db, pt, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    rid = await peran_tanpa_acuan({"cash": ["view"], "bank_line": ["post"]})
    h = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    a = await _baris(db, pt["id"], nominal=7_500)
    assert (await _catat(klien, h, a, jenis="biaya_bank")).status_code == 200
    mgr0 = await peran_manajer_kosong()
    h0 = await sesi(await akun(mgr0, entitas=(pt["id"],)), entitas=pt["id"])
    b = await _baris(db, pt["id"], nominal=7_500)
    assert (await _catat(klien, h0, b, jenis="biaya_bank")).status_code == 403
    rid2 = await peran_tanpa_acuan({"cash": ["view", "create"]})
    h2 = await sesi(await akun(rid2, entitas=(pt["id"],)), entitas=pt["id"])
    r = await _catat(klien, h2, b, jenis="biaya_bank")
    assert r.status_code == 403 and "Catat dari Mutasi" in r.json()["detail"], r.text
    assert (await klien.post(f"{BASE}/{b}/book-charge", headers=h2, json={"kind": "charge"})).status_code == 403
    assert not await _kas(db, b)


async def test_G3E1_T2_U14_migrasi_pemegang_cash_create(klien, db, kepala_admin):
    from services.custom_role_service import G3E1_MIGRATION_ID, migrate_g3e1_bank_line_permission
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Kasir Lama G3E1", "base_role": "", "permissions": {"cash": ["view", "create"]},
        "description": "peran uji"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Pelihat Kas G3E1", "base_role": "", "permissions": {"cash": ["view"]}, "description": "peran uji"})
    rid_lihat = (r.json().get("role") or r.json())["id"]
    rec = await db.permission_settings.find_one({"id": "default"})
    assert G3E1_MIGRATION_ID in rec["migrations_applied"]
    await db.permission_settings.update_one({"id": "default"}, {"$pull": {"migrations_applied": G3E1_MIGRATION_ID}})
    hasil = await migrate_g3e1_bank_line_permission()
    assert rid in hasil["diberi"] and rid_lihat not in hasil["diberi"]
    rec = await db.permission_settings.find_one({"id": "default"})
    assert rec["matrix"][rid]["bank_line"] == ["post"]
    assert not (rec["matrix"].get(rid_lihat) or {}).get("bank_line")
    assert await migrate_g3e1_bank_line_permission() == {"diberi": []}   # sekali jalan


# ── Perbaikan putaran 1 (I-1) — kas yang sudah tercatat untuk baris (jurnal gagal) mengikat jenis & akunnya ──────────
async def _kas_semua(db, lid):
    return await db.cash_transactions.find({"ref_type": "bank_statement_line", "ref_id": lid,
                                            "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


async def test_G3E1_T2_U15_ulang_beda_jenis_atau_akun_ditolak_sama_diteruskan(klien, db, pt, paksa_jurnal_gagal):
    a = await _baris(db, pt["id"], nominal=111_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        assert (await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-3000")).status_code == 409
    kas = await _kas_semua(db, a)
    assert len(kas) == 1 and kas[0]["gl_status"] == "failed"
    for isi in ({"jenis": "biaya_bank"}, {"jenis": "prive"}, {"jenis": "biaya", "account_code": "6-2000"},
                {"jenis": "pindah_dana", "rekening_lawan_id": "ba_tidak_ada"}):
        r = await _catat(klien, pt["h"], a, **isi)
        assert r.status_code == 409 and kas[0]["number"] in r.json()["detail"], (isi, r.text)
        assert "Batalkan pencatatan" in r.json()["detail"], r.text
    assert len(await _kas_semua(db, a)) == 1
    # pop-up hanya menawarkan jenis & akun kas yang sudah tercatat
    j = (await klien.get(f"{BASE}/{a}/catat-pilihan", headers=pt["h"])).json()
    jn = {x["id"]: x for x in j["jenis"]}
    assert j["kas_tertinggal"]["number"] == kas[0]["number"] and j["kas_tertinggal"]["jenis"] == "biaya"
    assert jn["biaya"]["tersedia"] is True and [x["code"] for x in jn["biaya"]["akun"]] == ["6-3000"]
    assert jn["biaya_bank"]["tersedia"] is False and kas[0]["number"] in jn["biaya_bank"]["alasan"]
    # jenis & akun sama → diteruskan dengan kas yang sama
    r = await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-3000")
    assert r.status_code == 200, r.text
    kas2 = await _kas_semua(db, a)
    assert [k["id"] for k in kas2] == [kas[0]["id"]] and kas2[0]["gl_status"] == "posted"
    assert (await _line(db, a))["charge"]["account_code"] == "6-3000"


async def test_G3E1_T2_U16_batalkan_kas_tertinggal_lalu_catat_jenis_lain(klien, db, pt, paksa_jurnal_gagal):
    a = await _baris(db, pt["id"], nominal=112_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        assert (await _catat(klien, pt["h"], a, jenis="biaya", account_code="6-3000")).status_code == 409
    kas = (await _kas_semua(db, a))[0]
    r = await klien.post(f"{BASE}/{a}/catat/batal", headers=pt["h"], json={"reason": "salah jenis biaya"})
    assert r.status_code == 200, r.text
    k = await db.cash_transactions.find_one({"id": kas["id"]}, {"_id": 0})
    assert k["status"] == "void"
    # jurnal asal (diterbitkan saat batal) + pembaliknya → bersih
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction_reversal",
                                                     "source_id": kas["id"]}) == 1
    ln = await _line(db, a)
    assert ln["status"] == "unmatched" and "saga_lock" not in ln
    r = await _catat(klien, pt["h"], a, jenis="biaya_bank")
    assert r.status_code == 200, r.text
    baru = await _kas_semua(db, a)
    assert len(baru) == 1 and baru[0]["id"] != kas["id"] and baru[0]["contra_account_code"] == "6-8000"


# ── Perbaikan putaran 1 (Minor 2, Minor 7) ────────────────────────────────────────────────────────────────────────────
async def test_G3E1_T2_U17_lepas_catat_langsung_butuh_bank_line_post(klien, db, pt, akun, sesi, peran_tanpa_acuan):
    a = await _baris(db, pt["id"], nominal=8_800)
    assert (await _catat(klien, pt["h"], a, jenis="biaya_bank")).status_code == 200
    rid = await peran_tanpa_acuan({"cash": ["view", "create"]})
    h = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    r = await klien.post(f"{BASE}/{a}/unmatch", headers=h)
    assert r.status_code == 403 and "Catat dari Mutasi" in r.json()["detail"], r.text
    assert (await _line(db, a))["status"] == "matched"
    rid2 = await peran_tanpa_acuan({"cash": ["view", "create"], "bank_line": ["post"]})
    h2 = await sesi(await akun(rid2, entitas=(pt["id"],)), entitas=pt["id"])
    assert (await klien.post(f"{BASE}/{a}/unmatch", headers=h2, json={"reason": "salah catat"})).status_code == 200


async def test_G3E1_T2_U18_migrasi_pemegang_cash_approve(klien, db, kepala_admin):
    from services.custom_role_service import G3E1_MIGRATION_ID, migrate_g3e1_bank_line_permission
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Penyetuju Kas G3E1", "base_role": "", "permissions": {"cash": ["view", "approve"]},
        "description": "peran uji"})
    rid = (r.json().get("role") or r.json())["id"]
    await db.permission_settings.update_one({"id": "default"}, {"$pull": {"migrations_applied": G3E1_MIGRATION_ID}})
    hasil = await migrate_g3e1_bank_line_permission()
    assert rid in hasil["diberi"]
    rec = await db.permission_settings.find_one({"id": "default"})
    assert rec["matrix"][rid]["bank_line"] == ["approve"]   # tanpa cash.create → tanpa bank_line.post


# ── Perbaikan putaran 2 (R-2) — kas catat-langsung yang tertinggal mengunci baris dari pencocokan lain ───────────────
async def test_G3E1_T2_U19_kas_tertinggal_mengunci_titipkan_cocok_otomatis(klien, db, pt, paksa_jurnal_gagal):
    from services import bank_recon_service as brs
    a = await _baris(db, pt["id"], "in", 25_001, "2026-11-14")
    b = await _baris(db, pt["id"], "in", 25_002, "2026-11-14")
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        assert (await _catat(klien, pt["h"], a, jenis="bunga")).status_code == 409
    kas_t = (await _kas_semua(db, a))[0]
    for lid_kas, nominal in (("cash_g3e1t2_lain_a", 25_001.0), ("cash_g3e1t2_lain_b", 25_002.0)):
        await db.cash_transactions.insert_one({
            "id": lid_kas, "number": lid_kas.upper(), "entity_id": pt["id"], "account_id": BA, "cash_type": "kas_besar",
            "direction": "in", "amount": nominal, "status": "posted", "gl_status": "posted", "txn_date": "2026-11-14",
            "reconciled_amount": 0.0, "category": "uji", "ref_type": "manual", "ref_id": lid_kas,
            "created_at": "2026-11-14T03:00:00+00:00"})
    for url, body in ((f"{BASE}/{a}/holding", {"note": "belum jelas"}),
                      (f"{BASE}/{a}/match", {"txn_id": "cash_g3e1t2_lain_a"}), (f"{BASE}/{a}/ignore", {"note": ""})):
        r = await klien.post(url, headers=pt["h"], json=body)
        assert r.status_code == 409 and kas_t["number"] in r.json()["detail"], (url, r.text)
        assert "batalkan pencatatan sebelumnya" in r.json()["detail"].lower(), r.text
    # cocok otomatis: baris terkunci dilewati, batch tetap jalan untuk baris lain
    await resolver.set_value("bank.auto_match_min_score", 50, scope_type="entity", scope_id=pt["id"], actor="uji",
                             reason="uji G3-E1 putaran 2")
    try:
        await brs.auto_match(BA, None, actor="uji")
    finally:
        await resolver.clear_layer("bank.auto_match_min_score", scope_type="entity", scope_id=pt["id"], actor="uji",
                                   reason="pulihkan")
    assert (await _line(db, a))["status"] == "unmatched"
    assert (await _line(db, b))["status"] == "matched"
    hidup = await db.cash_transactions.count_documents({"status": {"$ne": "void"}, "$or": [
        {"ref_type": "bank_statement_line", "ref_id": a}, {"id": "cash_g3e1t2_lain_a", "reconciled_amount": {"$gt": 0}}]})
    assert hidup == 1   # satu mutasi = satu gerak kas
    # daftar mutasi menandai baris itu untuk layar (tombol cocok/titip/abaikan disembunyikan)
    r = await klien.get(f"{BASE}", headers=pt["h"], params={"bank_account_id": BA})
    tanda = {x["id"]: x.get("kas_tertinggal") for x in r.json()}
    assert tanda[a]["number"] == kas_t["number"] and tanda[b] is None


async def test_G3E1_T2_U20_akun_pemetaan_berubah_sesudah_kas_tertinggal_409(klien, db, pt, paksa_jurnal_gagal):
    """Jenis "peta": pemetaan akun berubah antara jurnal gagal dan ulang → kas lama (akun lama) tidak dipakai diam-diam
    sementara baris mencatat akun baru."""
    from services import gl_mapping_service as glm
    a = await _baris(db, pt["id"], nominal=4_400)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        assert (await _catat(klien, pt["h"], a, jenis="biaya_bank")).status_code == 409
    await glm.set_mapping("kas_bank.beban_bank", pt["id"], "6-4000", "uji G3-E1 putaran 2", AKTOR)
    try:
        r = await _catat(klien, pt["h"], a, jenis="biaya_bank")
        assert r.status_code == 409 and "6-8000" in r.json()["detail"], r.text
    finally:
        await glm.set_mapping("kas_bank.beban_bank", pt["id"], "6-8000", "pulihkan", AKTOR)
    assert (await _catat(klien, pt["h"], a, jenis="biaya_bank")).status_code == 200
