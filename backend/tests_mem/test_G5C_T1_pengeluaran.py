"""G5-C (KK-1) Tugas 1 — pengeluaran kas kecil berkategori: draf, bukti, catat langsung, anulir.

Kontrak posting `02` §1: PERIKSA tanpa tulisan → klaim draf → kas satu pintu (`create_cash`, id tetap dari rujukan
`petty_expense`/id dokumen) → jurnal kas tahan-gagal → `dicatat`. Ulang = kas yang sama. PT uji sendiri
(`ent_uji_g5c1`) supaya pengaturan per PT tidak bocor ke berkas lain.

Hitungan tangan dasar (U1): belanja ATK Rp 85.000 dari rekening Kas Kecil → kategori `atk` (master LPJ) berakun
6-4100 → jurnal Dr 6-4100 85.000 / Cr 1-1110 (akun kas kecil PT yang belum memakai akun per rekening) 85.000.
"""
import itertools

import pytest

from pembantu import aktifkan_akun, nonaktifkan_akun, tutup_periode
from services.book_date import tanggal_buku
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BASE = "/api/kas-kecil/pengeluaran"
KK, KK_DT, BANK, KASIR = "ba_g5c1_kk", "ba_g5c1_dt", "ba_g5c1_bank", "ba_g5c1_kasir"
HARI = tanggal_buku()
_n = itertools.count(1)


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    """Bukti belanja yang diunggah uji ini ditulis ke folder sementara pytest, bukan ke `backend/uploads` repo."""
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_kas_kecil"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from pembantu import pt_uji
    eid = await pt_uji("G5C1")
    for rid, nama, at, ct, loc, extra in (
            (KK, "Kas Kecil Soreang", "cash", "kas_kecil", "loc_soreang", {"opening_balance": 50_000_000}),
            (KK_DT, "Kas Kecil Dana Tetap", "cash", "kas_kecil", "loc_dt",
             {"dana_tetap": 1_000_000, "opening_balance": 1_000_000}),
            (BANK, "BCA G5C1", "bank", "kas_besar", "", {}),
            (KASIR, "Kas Kasir Toko", "cash", "kas_kasir", "loc_soreang", {})):
        await db.bank_accounts.insert_one({"id": rid, "name": nama, "account_type": at, "cash_type": ct,
                                           "entity_id": eid, "location_id": loc, "is_active": True,
                                           "status": "active", "opening_balance": 0, **extra})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


def _isi(**kw):
    return {"tanggal": HARI, "account_id": KK, "category": "atk", "uraian": "Kertas & tinta printer",
            "amount": 85_000, "pihak": "Toko ATK Jaya", **kw}


async def _draf(klien, h, **kw):
    r = await klien.post(BASE, headers={**h, "Idempotency-Key": f"g5c1-{next(_n)}"}, json=_isi(**kw))
    assert r.status_code == 200, r.text
    return r.json()


async def _catat(klien, h, doc_id):
    return await klien.post(f"{BASE}/{doc_id}/catat", headers={**h, "Idempotency-Key": f"g5c1c-{next(_n)}"})


async def _kas(db, doc_id):
    return await db.cash_transactions.find({"ref_type": "petty_expense", "ref_id": doc_id,
                                            "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


async def _baris_jurnal(db, kas_id):
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas_id,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    assert je, "jurnal kas tidak ada"
    return {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]}


# ── U1 — catat langsung: satu kas + jurnal Dr akun kategori / Cr kas kecil ───────────────────────────────────────────
async def test_G5C_T1_U1_catat_langsung_kas_dan_jurnal(klien, db, pt):
    from services import cash_ledger
    d = await _draf(klien, pt["h"])
    assert d["status"] == "draf" and "/EXP-" in d["number"] and d["location_id"] == "loc_soreang"
    assert d["category_label"] == "ATK" and d["cash_type"] == "kas_kecil"
    assert await _kas(db, d["id"]) == []   # draf belum mengeluarkan uang
    r = await _catat(klien, pt["h"], d["id"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "dicatat" and j["account_code"] == "6-4100"
    kas = await _kas(db, d["id"])
    assert len(kas) == 1
    k = kas[0]
    assert k["id"] == cash_ledger.cash_id("petty_expense", d["id"], "out", "")
    assert (k["direction"], k["amount"], k["account_id"], k["contra_account_code"], k["gl_status"]) == (
        "out", 85_000.0, KK, "6-4100", "posted")
    assert k["petty_expense_number"] == d["number"] and j["kas"]["number"] == k["number"]
    assert await _baris_jurnal(db, k["id"]) == {("6-4100", 85_000.0, 0.0), ("1-1110", 0.0, 85_000.0)}


async def test_G5C_T1_U2_catat_ulang_satu_kas(klien, db, pt):
    d = await _draf(klien, pt["h"], amount=40_000)
    assert (await _catat(klien, pt["h"], d["id"])).status_code == 200
    r = await _catat(klien, pt["h"], d["id"])
    assert r.status_code == 200 and r.json()["status"] == "dicatat", r.text
    assert len(await _kas(db, d["id"])) == 1


async def test_G5C_T1_U2b_draf_berkunci_sama_satu_draf(klien, db, pt):
    h = {**pt["h"], "Idempotency-Key": "g5c1-kunci-sama"}
    a = await klien.post(BASE, headers=h, json=_isi(amount=12_000))
    b = await klien.post(BASE, headers=h, json=_isi(amount=12_000))
    assert a.status_code == b.status_code == 200 and a.json()["id"] == b.json()["id"]
    assert await db.petty_expenses.count_documents({"idempotency_key": "g5c1-kunci-sama"}) == 1


# ── U3 — sumber dana hanya rekening Kas Kecil milik PT (O7-6) ────────────────────────────────────────────────────────
async def test_G5C_T1_U3_rekening_bukan_kas_kecil_ditolak(klien, db, pt):
    n = await db.petty_expenses.count_documents({})
    for rek, kata in ((BANK, "Bank"), (KASIR, "Kas kasir")):
        r = await klien.post(BASE, headers=pt["h"], json=_isi(account_id=rek))
        assert r.status_code == 409 and "hanya dibayar dari rekening Kas Kecil" in r.json()["detail"], r.text
        assert kata in r.json()["detail"]
    await db.bank_accounts.insert_one({"id": "ba_g5c1_lain", "name": "Kas Kecil PT Lain", "account_type": "cash",
                                       "cash_type": "kas_kecil", "entity_id": "ent_ksc", "is_active": True})
    r = await klien.post(BASE, headers=pt["h"], json=_isi(account_id="ba_g5c1_lain"))
    assert r.status_code == 409 and "bukan rekening aktif" in r.json()["detail"], r.text
    assert await db.petty_expenses.count_documents({}) == n


# ── U4 — kategori & akun kategori diperiksa sebelum kas (H4, P9, P10) ───────────────────────────────────────────────
async def test_G5C_T1_U4_kategori_tidak_ada_atau_nonaktif(klien, db, pt):
    r = await klien.post(BASE, headers=pt["h"], json=_isi(category="tidak_ada"))
    assert r.status_code == 400 and "kategori pengeluaran yang aktif" in r.json()["detail"], r.text
    await db.expense_categories.insert_one({"id": "excat_g5c1_mati", "entity_id": pt["id"], "code": "kirim_dokumen",
                                            "label": "Kirim Dokumen", "account_code": "6-4500", "sort": 6,
                                            "active": False})
    r = await klien.post(BASE, headers=pt["h"], json=_isi(category="kirim_dokumen"))
    assert r.status_code == 400, r.text   # dimatikan khusus PT ini → tidak jatuh ke baris grup


async def test_G5C_T1_U5_akun_kategori_nonaktif_bukan_beban_tanpa_kas(klien, db, pt):
    d = await _draf(klien, pt["h"])
    await nonaktifkan_akun(pt["id"], "6-4100")
    try:
        r = await _catat(klien, pt["h"], d["id"])
        assert r.status_code == 409 and "tidak aktif" in r.json()["detail"], r.text
    finally:
        await aktifkan_akun(pt["id"], "6-4100")
    assert await _kas(db, d["id"]) == [] and (await db.petty_expenses.find_one({"id": d["id"]}))["status"] == "draf"
    await db.expense_categories.insert_one({"id": "excat_g5c1_salah", "entity_id": pt["id"], "code": "uji_salah",
                                            "label": "Uji Salah Akun", "account_code": "2-1650", "sort": 90,
                                            "active": True})
    d2 = await _draf(klien, pt["h"], category="uji_salah")
    r = await _catat(klien, pt["h"], d2["id"])
    assert r.status_code == 409 and "bukan akun beban" in r.json()["detail"], r.text
    await db.expense_categories.insert_one({"id": "excat_g5c1_kosong", "entity_id": pt["id"], "code": "uji_kosong",
                                            "label": "Uji Tanpa Akun", "account_code": "", "sort": 91,
                                            "active": True})
    d3 = await _draf(klien, pt["h"], category="uji_kosong")
    r = await _catat(klien, pt["h"], d3["id"])
    assert r.status_code == 409 and "belum punya akun beban" in r.json()["detail"], r.text
    assert await _kas(db, d2["id"]) == [] and await _kas(db, d3["id"]) == []


# ── U6 — periode tertutup → 409 tanpa kas ───────────────────────────────────────────────────────────────────────────
async def test_G5C_T1_U6_periode_tertutup(klien, db, pt):
    c = await tutup_periode(pt["id"], "2026-08")
    try:
        d = await _draf(klien, pt["h"], tanggal="2026-08-20")
        r = await _catat(klien, pt["h"], d["id"])
        assert r.status_code == 409, r.text
        assert await _kas(db, d["id"]) == []
    finally:
        await db.period_closings.delete_one({"id": c["id"]})


# ── U7 — jurnal gagal: kas tetap tercatat (Posting Gagal), dokumen dicatat; ulang → satu jurnal ─────────────────────
async def test_G5C_T1_U7_jurnal_gagal_lalu_ulang_posting_gagal(klien, db, pt, paksa_jurnal_gagal):
    d = await _draf(klien, pt["h"], amount=33_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        r = await _catat(klien, pt["h"], d["id"])
    assert r.status_code == 200 and r.json()["status"] == "dicatat", r.text
    assert r.json()["kas"]["gl_status"] == "failed"
    kas = (await _kas(db, d["id"]))[0]
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{kas['id']}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    assert len(await _kas(db, d["id"])) == 1
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction", "source_id": kas["id"],
                                                     "status": {"$ne": "void"}}) == 1
    assert await _baris_jurnal(db, kas["id"]) == {("6-4100", 33_000.0, 0.0), ("1-1110", 0.0, 33_000.0)}


# ── U8 — anggaran mode tolak (akun kategori) → 400 tanpa kas ─────────────────────────────────────────────────────────
async def test_G5C_T1_U8_anggaran_tolak(klien, db, pt):
    # Hitung tangan: pagu kategori konsumsi bulan ini 100.000, realisasi 0 → belanja 150.000 melampaui 50.000.
    await resolver.set_value("budget.mode", "blokir", scope_type="entity", scope_id=pt["id"], actor="uji",
                             reason="uji G5-C T1")
    try:
        r = await klien.post("/api/finance/budgets", headers=pt["h"], json={
            "year": int(HARI[:4]), "month": int(HARI[5:7]), "dimension": "category",
            "key": "lunch_snack_entertainment", "amount": 100_000, "entity_id": pt["id"]})
        assert r.status_code == 200, r.text
        d = await _draf(klien, pt["h"], category="lunch_snack_entertainment", amount=150_000)
        r = await _catat(klien, pt["h"], d["id"])
        assert r.status_code == 400 and "Anggaran terlampaui" in r.json()["detail"], r.text
        assert await _kas(db, d["id"]) == []
        # pengeluaran 60.000 lolos, lalu ikut realisasi kategori → 60.000 berikutnya melampaui (60+60 > 100)
        d2 = await _draf(klien, pt["h"], category="lunch_snack_entertainment", amount=60_000)
        assert (await _catat(klien, pt["h"], d2["id"])).status_code == 200
        d3 = await _draf(klien, pt["h"], category="lunch_snack_entertainment", amount=60_000)
        r = await _catat(klien, pt["h"], d3["id"])
        assert r.status_code == 400 and "Anggaran terlampaui" in r.json()["detail"], r.text
    finally:
        await resolver.clear_layer("budget.mode", scope_type="entity", scope_id=pt["id"], actor="uji",
                                   reason="pulihkan")
        await db.budgets.delete_many({"entity_id": pt["id"]})


# ── U9 — batas biaya tanpa tagihan (F8, satu kunci dengan catat dari mutasi) ───────────────────────────────────────
async def test_G5C_T1_U9_batas_biaya_tanpa_tagihan(klien, db, pt):
    await resolver.set_value("kas.batas_biaya_tanpa_tagihan", 50_000, scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G5-C T1")
    try:
        d = await _draf(klien, pt["h"])
        r = await _catat(klien, pt["h"], d["id"])
        assert r.status_code == 409 and "di atas batas biaya tanpa tagihan" in r.json()["detail"], r.text
        assert await _kas(db, d["id"]) == []
        d2 = await _draf(klien, pt["h"], amount=50_000)   # tepat di batas = boleh ("di atas" = lebih dari)
        assert (await _catat(klien, pt["h"], d2["id"])).status_code == 200
    finally:
        await resolver.clear_layer("kas.batas_biaya_tanpa_tagihan", scope_type="entity", scope_id=pt["id"],
                                   actor="uji", reason="pulihkan")


# ── U10 — bukti wajib (`kas.pengeluaran_lampiran` = selalu) ─────────────────────────────────────────────────────────
async def test_G5C_T1_U10_lampiran_selalu_wajib(klien, db, pt):
    await resolver.set_value("kas.pengeluaran_lampiran", "selalu", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G5-C T1")
    try:
        d = await _draf(klien, pt["h"])
        r = await _catat(klien, pt["h"], d["id"])
        assert r.status_code == 400 and "Lampirkan foto nota" in r.json()["detail"], r.text
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
        r = await klien.post(f"{BASE}/{d['id']}/lampiran", headers=pt["h"],
                             files={"file": ("nota.png", png, "image/png")})
        assert r.status_code == 200, r.text
        assert "path" not in r.json()
        r = await _catat(klien, pt["h"], d["id"])
        assert r.status_code == 200, r.text
        # bukti terkunci sesudah dicatat
        att = r.json()["lampiran"][0]["id"]
        r = await klien.delete(f"{BASE}/{d['id']}/lampiran/{att}", headers=pt["h"])
        assert r.status_code == 409, r.text
        r = await klien.get(f"{BASE}/{d['id']}/lampiran/{att}", headers=pt["h"])
        assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    finally:
        await resolver.clear_layer("kas.pengeluaran_lampiran", scope_type="entity", scope_id=pt["id"], actor="uji",
                                   reason="pulihkan")


# ── U11 — PPN termasuk dicatat & ditandai; jurnal tetap penuh ke beban (E6) ────────────────────────────────────────
async def test_G5C_T1_U11_ppn_termasuk_ditandai_beban_penuh(klien, db, pt):
    d = await _draf(klien, pt["h"], amount=111_000, ppn_termasuk=11_000)
    assert d["ppn_termasuk"] == 11_000
    assert (await _catat(klien, pt["h"], d["id"])).status_code == 200
    kas = (await _kas(db, d["id"]))[0]
    assert await _baris_jurnal(db, kas["id"]) == {("6-4100", 111_000.0, 0.0), ("1-1110", 0.0, 111_000.0)}
    r = await klien.post(BASE, headers=pt["h"], json=_isi(amount=10_000, ppn_termasuk=20_000))
    assert r.status_code == 400 and "PPN" in r.json()["detail"], r.text


# ── U12 — anulir: jurnal balik, kas void, dianulir; alasan wajib ───────────────────────────────────────────────────
async def test_G5C_T1_U12_anulir_jurnal_balik(klien, db, pt):
    d = await _draf(klien, pt["h"], amount=27_500)
    assert (await _catat(klien, pt["h"], d["id"])).status_code == 200
    kas = (await _kas(db, d["id"]))[0]
    r = await klien.post(f"{BASE}/{d['id']}/anulir", headers=pt["h"], json={"alasan": "x"})
    assert r.status_code == 400, r.text
    r = await klien.post(f"{BASE}/{d['id']}/anulir", headers=pt["h"], json={"alasan": "salah kategori, dicatat ulang"})
    assert r.status_code == 200 and r.json()["status"] == "dianulir", r.text
    k = await db.cash_transactions.find_one({"id": kas["id"]})
    assert k["status"] == "void" and k["void_journal_entry_id"]
    rev = await db.journal_entries.find_one({"id": k["void_journal_entry_id"]})
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in rev["lines"]} == {
        ("6-4100", 0.0, 27_500.0), ("1-1110", 27_500.0, 0.0)}
    r = await klien.post(f"{BASE}/{d['id']}/anulir", headers=pt["h"], json={"alasan": "ulang anulir"})
    assert r.status_code == 200 and r.json()["status"] == "dianulir"   # ulang = keadaan yang sama
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction_void",
                                                     "source_id": kas["id"]}) == 1


async def test_G5C_T1_U13_kas_turunan_tidak_dianulir_dari_transaksi_kas(klien, db, pt):
    d = await _draf(klien, pt["h"], amount=18_000)
    assert (await _catat(klien, pt["h"], d["id"])).status_code == 200
    kas = (await _kas(db, d["id"]))[0]
    r = await klien.post(f"/api/cash-transactions/{kas['id']}/void", headers=pt["h"], json={"reason": "uji void"})
    assert r.status_code == 409 and "pengeluaran kas kecil" in r.json()["detail"], r.text


async def test_G5C_T1_U14_batal_draf(klien, db, pt):
    d = await _draf(klien, pt["h"])
    r = await klien.post(f"{BASE}/{d['id']}/batal", headers=pt["h"], json={"alasan": "tidak jadi beli"})
    assert r.status_code == 200 and r.json()["status"] == "dibatalkan", r.text
    r = await _catat(klien, pt["h"], d["id"])
    assert r.status_code == 409, r.text
    assert await _kas(db, d["id"]) == []


# ── U15 — dana tetap: usulan isi ulang naik sebesar pengeluaran + baris rincian berlabel ──────────────────────────────
async def test_G5C_T1_U15_dana_tetap_usulan_naik(klien, db, pt):
    # Hitung tangan: dana tetap 1.000.000, saldo awal 1.000.000, tanpa panjar → usulan 0; pengeluaran 85.000 →
    # saldo buku 915.000 → usulan = 1.000.000 − 915.000 − 0 = 85.000.
    r = await klien.get(f"/api/kas-kecil/dana-tetap/{KK_DT}", headers=pt["h"])
    assert r.status_code == 200 and r.json()["usulan_isi_ulang"] == 0, r.text
    d = await _draf(klien, pt["h"], account_id=KK_DT)
    assert (await _catat(klien, pt["h"], d["id"])).status_code == 200
    j = (await klien.get(f"/api/kas-kecil/dana-tetap/{KK_DT}", headers=pt["h"])).json()
    assert j["saldo_buku"] == 915_000 and j["usulan_isi_ulang"] == 85_000
    baris = [b for b in j["rincian"] if b.get("ref_id") == d["id"]]
    assert baris and baris[0]["label"] == "Pengeluaran kas kecil" and baris[0]["dokumen"] == d["number"]


# ── U16 — izin: peran kustom tanpa acuan berizin → 200; Manajer-kosong → 403 ────────────────────────────────────────
async def test_G5C_T1_U16_izin_dari_izin_bukan_peran(klien, db, pt, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    rid = await peran_tanpa_acuan({"petty_expense": ["view", "create"]}, label="Kasir Kecil G5C")
    u = await akun(rid, entitas=(pt["id"],))
    h = await sesi(u, entitas=pt["id"])
    r = await klien.post(BASE, headers={**h, "Idempotency-Key": "g5c1-kustom"}, json=_isi(amount=9_000))
    assert r.status_code == 200, r.text
    assert (await _catat(klien, h, r.json()["id"])).status_code == 200
    assert (await klien.get(BASE, headers=h)).status_code == 200
    r = await klien.post(f"{BASE}/{r.json()['id']}/anulir", headers=h, json={"alasan": "tanpa izin void"})
    assert r.status_code == 403, r.text
    u2 = await akun(await peran_manajer_kosong(), entitas=(pt["id"],))
    h2 = await sesi(u2, entitas=pt["id"])
    assert (await klien.get(BASE, headers=h2)).status_code == 403
    assert (await klien.post(BASE, headers=h2, json=_isi())).status_code == 403


async def test_G5C_T1_U17_migrasi_pemegang_izin_kas(klien, db, kepala_admin):
    from services.custom_role_service import G5C_MIGRATION_ID, migrate_g5c_kas_kecil_permission
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Kasir Lama G5C", "base_role": "", "permissions": {"cash": ["view", "create", "delete"]},
        "description": "peran uji"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Tanpa Kas G5C", "base_role": "", "permissions": {"order": ["view"]}, "description": "peran uji"})
    rid_lain = (r.json().get("role") or r.json())["id"]
    rec = await db.permission_settings.find_one({"id": "default"})
    assert G5C_MIGRATION_ID in rec["migrations_applied"]
    await db.permission_settings.update_one({"id": "default"}, {"$pull": {"migrations_applied": G5C_MIGRATION_ID}})
    hasil = await migrate_g5c_kas_kecil_permission()
    assert rid in hasil["diberi"] and rid_lain not in hasil["diberi"]
    rec = await db.permission_settings.find_one({"id": "default"})
    assert sorted(rec["matrix"][rid]["petty_expense"]) == ["create", "view", "void"]
    assert not (rec["matrix"].get(rid_lain) or {}).get("petty_expense")
    assert await migrate_g5c_kas_kecil_permission() == {"diberi": []}   # sekali jalan


async def test_G5C_T1_U18_daftar_dan_aturan(klien, db, pt):
    r = await klien.get(BASE, headers=pt["h"], params={"status": "dicatat", "page_size": 5})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["total"] >= 1 and all(x["status"] == "dicatat" for x in j["items"])
    assert j["status_counts"]["dicatat"] == j["total"]
    r = await klien.get(f"{BASE}/aturan", headers=pt["h"], params={"account_id": KK})
    assert r.status_code == 200 and r.json()["lampiran"] == "tidak" and r.json()["location_id"] == "loc_soreang"
    # kas turunan berlabel di pesan pembuat kas
    from services.cash_ledger import REF_LABEL
    assert REF_LABEL["petty_expense"] == "pengeluaran kas kecil"
