"""G1-fix (tinjauan akhir G1, uang) — setor pajak: U-I1 kewajiban per KODE AKUN, U-M4 alasan batal dari pengaturan,
U-M5 ulang dari Posting Gagal memeriksa akun lagi.

Persiapan (FIXTURE, sisip langsung): PT uji `ent_uji_g1fx` (kode G1FX) + rekening `rek_g1fx`; jurnal uji Oktober 2026:
PPN keluaran Rp 100.000 (Cr 2-1200), potong PPh 23 Rp 50.000 dan PPh 4(2) Rp 30.000 (keduanya Cr 2-1300 — satu akun
Hutang Pajak Lainnya, konfigurasi yang ditawarkan ke pemilik di pertanyaan terbuka #2 laporan G1-B). Pemetaan akun,
draf, posting, batal, dan panel Posting Gagal lewat API (ALUR). "Hari ini" dibekukan 10 Nov 2026 10.00 WIB.

Hitungan tangan (U-I1):
  Akun 2-1300 masa Okt: kredit 50.000 + 30.000 = 80.000 → kewajiban AKUN 80.000, dipakai bersama PPh 23 dan PPh 4(2):
  kedua kartu kewajiban 80.000, sisa 80.000, `akun_bersama` benar (dulu 80.000 + 80.000 = 160.000 tampil, tanpa tanda).
  Setor PPh 23 50.000 → Σ setoran akun 2-1300 = 50.000 → sisa kedua kartu 80.000 − 50.000 = 30.000 (dulu kartu PPh 4(2)
  tetap 80.000). Potret saat posting: kewajiban 80.000, disetor_akun 0, sisa 80.000, selisih 50.000 − 80.000 = −30.000.
  Riwayat pemetaan: PPh 23 pernah dipetakan ke 2-1200 (akun PPN sekarang). Kartu PPh 23 tidak ikut menjumlah 2-1200
  (dulu 80.000 + 100.000 = 180.000); kartu PPN tetap 100.000.
"""
import datetime

import pytest

from pembantu import jumlah, jurnal, pt_uji as _pt_uji

pytestmark = pytest.mark.anyio
HARI_INI = datetime.datetime(2026, 11, 10, 3, 0, tzinfo=datetime.timezone.utc)
BASE = "/api/tax/remittances"
REK = "rek_g1fx"


@pytest.fixture(scope="module", autouse=True)
def _hari_ini():
    from services import book_date
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: HARI_INI)
        yield


@pytest.fixture(scope="module")
async def pt(aplikasi, db):
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await _pt_uji("G1FX")
    invalidate_status_cache()
    await db.bank_accounts.insert_one({"id": REK, "name": "BCA G1FX", "entity_id": eid, "account_type": "bank",
                                       "cash_type": "kas_besar", "bank_name": "BCA", "account_number": "1",
                                       "is_active": True, "opening_balance": 50_000_000.0})
    await jurnal(eid, "2026-10-15", [("1-1200", 1_100_000, 0), ("4-1000", 0, 1_000_000), ("2-1200", 0, 100_000)],
                 "uji penjualan ber-PPN", "uji_g1fx_jual")
    await jurnal(eid, "2026-10-20", [("2-1100", 50_000, 0), ("2-1300", 0, 50_000)], "uji potong PPh 23",
                 "uji_g1fx_pph23")
    await jurnal(eid, "2026-10-21", [("2-1100", 30_000, 0), ("2-1300", 0, 30_000)], "uji potong PPh 4(2)",
                 "uji_g1fx_pph42")
    return eid


@pytest.fixture(scope="module")
async def adm(sesi, pt):
    return await sesi("admin@kainnusantara.id", entitas=pt)


async def _petakan(klien, h, kunci, kode, pt):
    r = await klien.put(f"/api/gl/account-mappings/{kunci}", headers=h, json={
        "entity_id": pt, "account_code": kode, "reason": "uji G1-fix setor pajak"})
    assert r.status_code == 200, r.text


async def _reset(klien, h, kunci, pt):
    await klien.post(f"/api/gl/account-mappings/{kunci}/reset", headers=h, json={
        "entity_id": pt, "reason": "pulihkan sesudah uji G1-fix"})


async def _kew(klien, h, masa="2026-10"):
    r = await klien.get(f"{BASE}/outstanding", headers=h, params={"period": masa})
    assert r.status_code == 200, r.text
    return {it["jenis"]: it for it in r.json()["items"]}


async def _draf(klien, h, kunci, **ubah):
    body = {"jenis": "pph23", "masa": "2026-10", "nominal": 50_000, "tanggal_setor": "2026-11-10", "account_id": REK,
            **ubah}
    r = await klien.post(BASE, headers={**h, "Idempotency-Key": kunci}, json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ── U-I1 — dua jenis berbagi satu akun: kewajiban & sisa per kode akun ──────────────────────────────────────────────
async def test_G1fix_UI1_riwayat_pemetaan_ke_akun_jenis_lain_tidak_dijumlah(klien, adm, pt):
    await _petakan(klien, adm, "pajak.hutang_ppn", "2-1200", pt)
    await _petakan(klien, adm, "pajak.hutang_pph23", "2-1200", pt)   # salah petik dulu → riwayat
    await _petakan(klien, adm, "pajak.hutang_pph23", "2-1300", pt)
    kew = await _kew(klien, adm)
    assert (kew["ppn"]["akun_kode"], kew["ppn"]["kewajiban"]) == ("2-1200", 100_000), kew["ppn"]
    assert (kew["pph23"]["akun_kode"], kew["pph23"]["kewajiban"], kew["pph23"]["akun_bersama"]) == \
        ("2-1300", 80_000, False), kew["pph23"]


async def test_G1fix_UI1_dua_kunci_satu_akun_sisa_bersama(klien, db, adm, pt):
    await _petakan(klien, adm, "pajak.hutang_pph4_2", "2-1300", pt)
    kew = await _kew(klien, adm)
    out = {k: (kew[k]["akun_kode"], kew[k]["kewajiban"], kew[k]["sisa"], kew[k]["akun_bersama"])
           for k in ("pph23", "pph4_2")}
    assert out == {"pph23": ("2-1300", 80_000, 80_000, True), "pph4_2": ("2-1300", 80_000, 80_000, True)}, out
    assert kew["ppn"]["akun_bersama"] is False
    d = await _draf(klien, adm, "g1fx-ui1")
    r = await klien.post(f"{BASE}/{d['id']}/post", headers={**adm, "Idempotency-Key": "g1fx-ui1-post"})
    assert r.status_code == 200, r.text
    assert r.json()["potret_kewajiban"] == {"kewajiban": 80_000, "disetor_akun": 0, "sisa": 80_000,
                                            "selisih": -30_000}, r.json()["potret_kewajiban"]
    kew = await _kew(klien, adm)
    out = {k: (kew[k]["kewajiban"], kew[k]["disetor"], kew[k]["disetor_akun"], kew[k]["sisa"])
           for k in ("pph23", "pph4_2")}
    assert out == {"pph23": (80_000, 50_000, 50_000, 30_000), "pph4_2": (80_000, 0, 50_000, 30_000)}, out


# ── U-M4 — panjang alasan batal = pengaturan `payment.alasan_min_huruf` (bawaan 5, K-14) ────────────────────────────
async def test_G1fix_UM4_alasan_batal_dari_pengaturan(klien, adm, pt):
    from services import config_resolver as resolver
    d = await _draf(klien, adm, "g1fx-um4", nominal=1_000)
    r = await klien.post(f"{BASE}/{d['id']}/void", headers=adm, json={"reason": "abcd"})
    assert r.status_code == 400 and "5 huruf" in r.json()["detail"], r.text
    await resolver.set_value("payment.alasan_min_huruf", 8, scope_type="entity", scope_id=pt, actor="uji",
                             reason="uji G1-fix U-M4")
    try:
        r = await klien.post(f"{BASE}/{d['id']}/void", headers=adm, json={"reason": "salah isi"})   # 8 huruf: lolos
        assert r.status_code == 200 and r.json()["status"] == "batal", r.text
        d2 = await _draf(klien, adm, "g1fx-um4b", nominal=1_000)
        r = await klien.post(f"{BASE}/{d2['id']}/void", headers=adm, json={"reason": "salahh"})   # 6 huruf: ditolak
        assert r.status_code == 400 and r.json()["detail"] == "Alasan wajib diisi (minimal 8 huruf).", r.text
    finally:
        await resolver.set_value("payment.alasan_min_huruf", 5, scope_type="entity", scope_id=pt, actor="uji",
                                 reason="pulihkan uji G1-fix")


# ── U-M5 — ulang dari Posting Gagal memeriksa akun lagi (pemetaan berubah di antara gagal dan ulang) ─────────────────
async def _gagal_lalu_petakan_menyimpang(klien, db, adm, pt, paksa_jurnal_gagal, kunci):
    d = await _draf(klien, adm, kunci, jenis="ppn", nominal=7_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt, source_type="cash_transaction"):
        assert (await klien.post(f"{BASE}/{d['id']}/post", headers=adm)).status_code == 409
    doc = await db.tax_remittances.find_one({"id": d["id"]}, {"_id": 0})
    assert (doc["status"], doc["gl_status"], doc["contra_account_code"]) == ("memposting", "failed", "2-1200")
    # PPN keluaran (bawaan 2-1200) dipetakan ke 2-1900 SESUDAH jurnal gagal: jurnal kas akan memindahkan Dr 2-1200.
    await _petakan(klien, adm, "penjualan.ppn_keluaran", "2-1900", pt)
    return doc


async def test_G1fix_UM5_ulang_panel_menolak_akun_bermasalah(klien, db, adm, pt, paksa_jurnal_gagal):
    doc = await _gagal_lalu_petakan_menyimpang(klien, db, adm, pt, paksa_jurnal_gagal, "g1fx-um5")
    try:
        r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{doc['cash_txn_id']}/retry",
                             headers=adm)
        assert r.status_code == 409 and "2-1900" in r.json()["detail"], r.text
        assert await db.journal_entries.count_documents({"source_type": "cash_transaction",
                                                          "source_id": doc["cash_txn_id"]}) == 0
        assert (await db.tax_remittances.find_one({"id": doc["id"]}))["status"] == "memposting"
    finally:
        await _reset(klien, adm, "penjualan.ppn_keluaran", pt)
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{doc['cash_txn_id']}/retry", headers=adm)
    assert r.status_code == 200, r.text
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": doc["cash_txn_id"],
                                            "status": {"$ne": "void"}}, {"_id": 0})
    assert ("2-1200", 7_000) in [(ln["account_code"], ln["debit"]) for ln in je["lines"]]
    assert (await db.tax_remittances.find_one({"id": doc["id"]}))["status"] == "diposting"


async def test_G1fix_UM5_ulang_dokumen_menolak_akun_bermasalah(klien, db, adm, pt, paksa_jurnal_gagal):
    doc = await _gagal_lalu_petakan_menyimpang(klien, db, adm, pt, paksa_jurnal_gagal, "g1fx-um5b")
    try:
        r = await klien.post(f"{BASE}/{doc['id']}/post", headers=adm)
        assert r.status_code == 409 and "2-1900" in r.json()["detail"], r.text
        assert await db.journal_entries.count_documents({"source_type": "cash_transaction",
                                                          "source_id": doc["cash_txn_id"]}) == 0
    finally:
        await _reset(klien, adm, "penjualan.ppn_keluaran", pt)
    r = await klien.post(f"{BASE}/{doc['id']}/post", headers=adm)
    assert r.status_code == 200 and r.json()["status"] == "diposting", r.text
    assert await jumlah("cash_transactions", {"ref_id": doc["id"]}) == 1
