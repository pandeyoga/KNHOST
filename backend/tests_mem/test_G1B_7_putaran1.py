"""G1-B (TAX-S) — perbaikan putaran 1 tinjauan per tugas (`scratchpad/g1/b-review-report.md`): I-1 pemetaan ulang
otomatis, I-2 akun kontrol (P10), M-3 setoran tersangkut `memposting`, M-1 pengajuan kas keluar lama.

Persiapan (FIXTURE, sisip langsung): PT uji `ent_uji_g1br` (kode G1BR) + rekening `rek_g1br` dan `rek_g1br_2`; satu
baris pemetaan akun lama yang menunjuk akun kontrol disisipkan langsung (I-2b, meniru pemetaan sebelum pagar ini);
deskripsi satu pengajuan kas keluar diubah langsung menjadi kalimat setor pajak (M-1, meniru pengajuan yang menunggu
sebelum pagar kas manual dipasang). Selain itu semua lewat API (ALUR). "Hari ini" dibekukan 10 Nov 2026 10.00 WIB.
"""
import datetime

import pytest

from pembantu import jumlah, pt_uji as _pt_uji

pytestmark = pytest.mark.anyio
HARI_INI = datetime.datetime(2026, 11, 10, 3, 0, tzinfo=datetime.timezone.utc)
BASE = "/api/tax/remittances"
REK, REK2 = "rek_g1br", "rek_g1br_2"


@pytest.fixture(scope="module", autouse=True)
def _hari_ini():
    from services import book_date
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: HARI_INI)
        yield


@pytest.fixture(scope="module")
async def pt(aplikasi, db):
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await _pt_uji("G1BR")
    invalidate_status_cache()
    for rid in (REK, REK2):
        await db.bank_accounts.insert_one({"id": rid, "name": f"BCA {rid}", "entity_id": eid, "account_type": "bank",
                                           "cash_type": "kas_besar", "bank_name": "BCA", "account_number": rid,
                                           "is_active": True, "opening_balance": 50_000_000.0})
    return eid


@pytest.fixture(scope="module")
async def adm(sesi, pt):
    return await sesi("admin@kainnusantara.id", entitas=pt)


async def _petakan(klien, h, kunci, kode, pt):
    return await klien.put(f"/api/gl/account-mappings/{kunci}", headers=h, json={
        "entity_id": pt, "account_code": kode, "reason": "uji G1-B putaran 1"})


async def _reset(klien, h, kunci, pt):
    await klien.post(f"/api/gl/account-mappings/{kunci}/reset", headers=h, json={
        "entity_id": pt, "reason": "pulihkan sesudah uji G1-B"})


async def _draf(klien, h, kunci, **ubah):
    body = {"jenis": "ppn", "masa": "2026-10", "nominal": 10_000, "tanggal_setor": "2026-11-10", "account_id": REK,
            **ubah}
    r = await klien.post(BASE, headers={**h, "Idempotency-Key": kunci}, json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ── I-1 — baris setor tidak boleh dialihkan diam-diam ke akun lain oleh pemetaan ulang otomatis ─────────────────────
async def test_G1B_R1_I1_pemetaan_ulang_menyimpang_ditolak(klien, db, adm, pt):
    """Hutang PPN → 2-1200, sedangkan PT ini memetakan PPN Keluaran (`penjualan.ppn_keluaran`, bawaan 2-1200) ke 2-1900:
    jurnal kas akan memindahkan baris Dr 2-1200 ke 2-1900. Dulu: posting 200 dengan Dr 2-1900 (dokumen menyebut
    2-1200). Kini: 409 tanpa kas, kartu kewajiban menyebut masalahnya."""
    assert (await _petakan(klien, adm, "pajak.hutang_ppn", "2-1200", pt)).status_code == 200
    assert (await _petakan(klien, adm, "penjualan.ppn_keluaran", "2-1900", pt)).status_code == 200
    try:
        d = await _draf(klien, adm, "g1br-i1")
        r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
        assert r.status_code == 409, r.text
        assert "2-1900" in r.json()["detail"] and "PPN keluaran" in r.json()["detail"], r.text
        assert (await db.tax_remittances.find_one({"id": d["id"]}))["status"] == "draf"
        assert await jumlah("cash_transactions", {"ref_id": d["id"]}) == 0
        kew = (await klien.get(f"{BASE}/outstanding", headers=adm, params={"period": "2026-10"})).json()
        ppn = next(it for it in kew["items"] if it["jenis"] == "ppn")
        assert "2-1900" in ppn["akun_masalah"], ppn
    finally:
        await _reset(klien, adm, "penjualan.ppn_keluaran", pt)
    # Pemetaan disamakan kembali → posting berjalan dengan akun yang SAMA dengan dokumen.
    r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
    assert r.status_code == 200 and r.json()["contra_account_code"] == "2-1200", r.text
    je = await db.journal_entries.find_one({"id": r.json()["journal_entry_id"]}, {"_id": 0})
    assert ("2-1200", 10_000) in [(ln["account_code"], ln["debit"]) for ln in je["lines"]]


# ── I-2 — P10: setor pajak tidak menjurnal ke akun kontrol buku pembantu ────────────────────────────────────────────
async def test_G1B_R1_I2a_pemetaan_ke_akun_kontrol_ditolak_saat_disimpan(klien, adm, pt):
    for kode in ("2-1100", "2-1250"):   # hutang usaha (buku pembantu hutang), utang antar-PT
        r = await _petakan(klien, adm, "pajak.hutang_pph23", kode, pt)
        assert r.status_code == 400 and "akun kontrol" in r.json()["detail"], (kode, r.text)
    assert (await _petakan(klien, adm, "pajak.hutang_pph23", "2-1300", pt)).status_code == 200


async def test_G1B_R1_I2b_pemetaan_lama_ke_akun_kontrol_ditolak_saat_posting(klien, db, adm, pt):
    from services import gl_mapping_service as glm
    await db.gl_account_mappings.update_one({"key": "pajak.hutang_pph23", "entity_id": pt}, {"$set": {
        "account_code": "2-1100"}})
    glm.invalidate()
    try:
        d = await _draf(klien, adm, "g1br-i2", jenis="pph23")
        r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
        assert r.status_code == 409 and "akun kontrol" in r.json()["detail"], r.text
        assert (await db.tax_remittances.find_one({"id": d["id"]}))["status"] == "draf"
        assert await jumlah("cash_transactions", {"ref_id": d["id"]}) == 0
    finally:
        await db.gl_account_mappings.update_one({"key": "pajak.hutang_pph23", "entity_id": pt}, {"$set": {
            "account_code": "2-1300"}})
        glm.invalidate()


# ── M-3 — rekening dinonaktifkan di antara jurnal gagal dan ulang: setoran tetap bisa diselesaikan ───────────────────
async def test_G1B_R1_M3_ulang_panel_sesudah_rekening_nonaktif(klien, db, adm, pt, paksa_jurnal_gagal):
    d = await _draf(klien, adm, "g1br-m3", jenis="pph23", nominal=4_000, account_id=REK2)
    async with paksa_jurnal_gagal("sisip", entity_id=pt, source_type="cash_transaction"):
        assert (await klien.post(f"{BASE}/{d['id']}/post", headers=adm)).status_code == 409
    doc = await db.tax_remittances.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "memposting" and doc["cash_txn_id"]
    await db.bank_accounts.update_one({"id": REK2}, {"$set": {"is_active": False}})
    try:
        r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{doc['cash_txn_id']}/retry", headers=adm)
        assert r.status_code == 200, r.text
        doc = await db.tax_remittances.find_one({"id": d["id"]}, {"_id": 0})
        assert (doc["status"], doc["gl_status"]) == ("diposting", "posted") and doc["journal_entry_id"]
    finally:
        await db.bank_accounts.update_one({"id": REK2}, {"$set": {"is_active": True}})
    assert await jumlah("cash_transactions", {"ref_id": d["id"]}) == 1


async def test_G1B_R1_M3b_ulang_dari_dokumen_sesudah_rekening_nonaktif(klien, db, adm, pt, paksa_jurnal_gagal):
    d = await _draf(klien, adm, "g1br-m3b", jenis="pph23", nominal=3_000, account_id=REK2)
    async with paksa_jurnal_gagal("sisip", entity_id=pt, source_type="cash_transaction"):
        assert (await klien.post(f"{BASE}/{d['id']}/post", headers=adm)).status_code == 409
    await db.bank_accounts.update_one({"id": REK2}, {"$set": {"is_active": False}})
    try:
        r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
        assert r.status_code == 200 and r.json()["status"] == "diposting", r.text
    finally:
        await db.bank_accounts.update_one({"id": REK2}, {"$set": {"is_active": True}})


# ── M-1 — pengajuan kas keluar (PKK) yang menunggu sebelum pagar dipasang ───────────────────────────────────────────
async def test_G1B_R1_M1_pengajuan_lama_berkata_setor_pajak_ditolak_saat_disetujui(klien, db, akun, sesi, adm, pt,
                                                                                   peran_tanpa_acuan):
    from services import config_resolver as resolver
    await resolver.set_value("kontrol.kas_keluar_manual.batas_nominal", 500_000, scope_type="entity", scope_id=pt,
                             reason="uji G1-B M-1", actor="uji")
    r = await klien.post("/api/cash-transactions", headers=adm, json={
        "cash_type": "kas_besar", "direction": "out", "amount": 1_000_000, "category": "operasional",
        "description": "uji pengajuan", "account_id": REK})
    assert r.status_code == 202, r.text
    rid = r.json()["request"]["id"]
    await db.cash_out_requests.update_one({"id": rid}, {"$set": {"description": "Setor PPN Oktober 2026"}})
    setuju = await sesi(await akun(await peran_tanpa_acuan({"cash": ["view", "approve"]}), entitas=(pt,)), entitas=pt)
    r = await klien.post(f"/api/cash-out-requests/{rid}/approve", headers=setuju)
    assert r.status_code == 409, r.text
    assert "Setor pajak" in r.json()["detail"] and "tetap menunggu" in r.json()["detail"], r.text
    assert await jumlah("cash_transactions", {"ref_type": "manual", "ref_id": rid}) == 0
    assert (await db.cash_out_requests.find_one({"id": rid}))["status"] == "menunggu_persetujuan"
