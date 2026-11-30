"""Perbaikan tinjauan akhir G5 (kursi kas kecil I-2) — Bayar reimbursement dari rekening Kas Kecil memakai aturan yang
sama dengan pengeluaran kas kecil: kunci rekening kas kecil + cek saldo buku + `kas.kas_kecil_saldo_minus`.

Probe peninjau `probe-kkm/test_probe_kkm.py::test_P1` diangkat: PT bawaan `tolak`, Kas Kecil bersaldo Rp 100.000, bayar
klaim Rp 200.000 dari Kas Kecil dulu diterima (saldo buku −100.000) → kini 409 tanpa kas. Pintu kas lain (kas manual,
PD/LPJ, opname, bayar dari rekening bank/kas besar) TIDAK diubah. PT uji sendiri `ent_uji_g5fxkk`.
"""
import itertools

import pytest
from fastapi import HTTPException

from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
HARI = tanggal_buku()
PE = "/api/kas-kecil/pengeluaran"
RMB = "/api/kas-kecil/reimbursement"
BANK = "ba_g5fxkk_bank"
K_SALDO = "kas.kas_kecil_saldo_minus"
_n = itertools.count(1)


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g5fxkk"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from pembantu import pt_uji
    eid = await pt_uji("G5FXKK")
    await db.bank_accounts.insert_one({"id": BANK, "name": "BCA G5FXKK", "account_type": "bank", "cash_type": "kas_besar",
                                       "entity_id": eid, "is_active": True, "status": "active", "opening_balance": 0})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _kas_kecil(db, pt, rid, saldo):
    await db.bank_accounts.insert_one({"id": rid, "name": f"Kas Kecil {rid[-5:]}", "account_type": "cash",
                                       "cash_type": "kas_kecil", "entity_id": pt["id"], "location_id": "loc_g5fxkk",
                                       "is_active": True, "status": "active", "opening_balance": saldo})
    return rid


async def _klaim_disetujui(klien, pt, amount):
    r = await klien.post(RMB, headers={**pt["h"], "Idempotency-Key": f"g5fxkk-{next(_n)}"}, json={
        "lines": [{"tanggal": HARI, "category": "transportasi", "uraian": "Bensin uji", "amount": amount}],
        "cara_bayar": "finance"})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert (await klien.post(f"{RMB}/{cid}/ajukan", headers=pt["h"])).status_code == 200
    r = await klien.post(f"{RMB}/{cid}/approve", headers=pt["h"])
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "open", r.text
    return r.json()


async def _kas_bayar(db, cid):
    return await db.cash_transactions.find({"ref_type": "reimbursement_claim", "ref_id": cid,
                                            "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


async def _kunci_terpasang(db, rid):
    return await db.petty_float_locks.count_documents({"_id": rid})


# ── P1 diangkat: saldo kurang + `tolak` → 409 tanpa kas; kunci dilepas; klaim tetap terbuka ──────────────────────────
async def test_I2_P1_bayar_dari_kas_kecil_melebihi_saldo_ditolak(klien, db, pt):
    from services import petty_expense_service as pes
    kk = await _kas_kecil(db, pt, "ba_g5fxkk_kk_p1", 100_000)
    assert await pes.aturan_saldo_minus(pt["id"]) == "tolak"
    k = await _klaim_disetujui(klien, pt, 200_000)
    r = await klien.post(f"{RMB}/{k['id']}/bayar", headers=pt["h"], json={"account_id": kk, "tanggal": HARI})
    assert r.status_code == 409, r.text
    pesan = r.json()["detail"]
    assert "Saldo buku" in pesan and "Rp 100.000" in pesan and "Rp 200.000" in pesan and "reimbursement" in pesan, pesan
    assert await _kas_bayar(db, k["id"]) == []
    assert await pes.saldo_rekening(kk) == 100_000
    assert await _kunci_terpasang(db, kk) == 0
    doc = await db.reimbursement_claims.find_one({"id": k["id"]}, {"_id": 0})
    assert doc["hutang"]["status"] == "open" and "saga_lock" not in doc
    # Pengeluaran kas kecil sesudahnya tidak macet: saldo tidak minus.
    r = await klien.post(PE, headers={**pt["h"], "Idempotency-Key": f"g5fxkk-{next(_n)}"}, json={
        "tanggal": HARI, "account_id": kk, "category": "atk", "uraian": "Materai uji", "amount": 10_000})
    assert r.status_code == 200, r.text
    r = await klien.post(f"{PE}/{r.json()['id']}/catat", headers=pt["h"])
    assert r.status_code == 200 and r.json()["status"] == "dicatat", r.text


async def test_I2_bayar_dari_kas_kecil_dalam_saldo_diterima(klien, db, pt):
    from services import petty_expense_service as pes
    kk = await _kas_kecil(db, pt, "ba_g5fxkk_kk_ok", 100_000)
    k = await _klaim_disetujui(klien, pt, 80_000)
    r = await klien.post(f"{RMB}/{k['id']}/bayar", headers=pt["h"], json={"account_id": kk, "tanggal": HARI})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["hutang"]["status"] == "paid" and not j["hutang"].get("saldo_peringatan")
    assert len(await _kas_bayar(db, k["id"])) == 1
    assert await pes.saldo_rekening(kk) == 20_000
    assert await _kunci_terpasang(db, kk) == 0


async def test_I2_peringatkan_bayar_tetap_dengan_peringatan(klien, db, pt):
    from services import config_resolver as resolver
    from services import petty_expense_service as pes
    kk = await _kas_kecil(db, pt, "ba_g5fxkk_kk_pr", 50_000)
    k = await _klaim_disetujui(klien, pt, 80_000)
    await resolver.set_value(K_SALDO, "peringatkan", scope_type="entity", scope_id=pt["id"], actor="uji",
                             reason="uji G5-fix I-2 saldo minus")
    try:
        r = await klien.post(f"{RMB}/{k['id']}/bayar", headers=pt["h"], json={"account_id": kk, "tanggal": HARI})
    finally:
        await resolver.clear_layer(K_SALDO, scope_type="entity", scope_id=pt["id"], actor="uji",
                                   reason="uji G5-fix I-2 selesai")
    assert r.status_code == 200, r.text
    h = r.json()["hutang"]
    assert h["status"] == "paid"
    assert "minus" in h["saldo_peringatan"] and "Rp 50.000" in h["saldo_peringatan"], h
    assert await pes.saldo_rekening(kk) == -30_000
    assert await _kunci_terpasang(db, kk) == 0


async def test_I2_pintu_lain_tidak_berubah_bayar_dari_bank(klien, db, pt):
    """Rekening bank/kas besar tidak diperiksa saldonya (perilaku hari ini, ruling pemimpin)."""
    k = await _klaim_disetujui(klien, pt, 75_000)
    r = await klien.post(f"{RMB}/{k['id']}/bayar", headers=pt["h"], json={"account_id": BANK, "tanggal": HARI})
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "paid", r.text
    assert await _kunci_terpasang(db, BANK) == 0


# ── Kunci rekening: Bayar dan Catat pengeluaran satu rekening berurutan ───────────────────────────────────────────────
async def test_I2_bayar_ditolak_selagi_pengeluaran_memegang_kunci(klien, db, pt):
    from services import petty_float_service as pfs
    kk = await _kas_kecil(db, pt, "ba_g5fxkk_kk_k1", 500_000)
    k = await _klaim_disetujui(klien, pt, 40_000)
    token = await pfs._kunci(kk, "Kas Kecil k1", {"name": "Kasir lain"}, jenis="pengeluaran", nomor="PE-UJI-1")
    try:
        r = await klien.post(f"{RMB}/{k['id']}/bayar", headers=pt["h"], json={"account_id": kk, "tanggal": HARI})
    finally:
        await pfs._lepas(kk, token)
    assert r.status_code == 409 and "PE-UJI-1" in r.json()["detail"], r.text
    assert await _kas_bayar(db, k["id"]) == []
    doc = await db.reimbursement_claims.find_one({"id": k["id"]}, {"_id": 0})
    assert doc["hutang"]["status"] == "open" and "saga_lock" not in doc


async def test_I2_catat_ditolak_selagi_bayar_memegang_kunci(klien, db, pt, monkeypatch):
    """Bayar serentak dengan Catat: Catat yang masuk SAAT kas bayar terbit → 409 menyebut klaim reimbursement-nya (dulu
    kedua pintu lolos karena Bayar tidak mengambil kunci)."""
    from services import cash_ledger
    from services import petty_expense_service as pes
    kk = await _kas_kecil(db, pt, "ba_g5fxkk_kk_k2", 100_000)
    k = await _klaim_disetujui(klien, pt, 60_000)
    r = await klien.post(PE, headers={**pt["h"], "Idempotency-Key": f"g5fxkk-{next(_n)}"}, json={
        "tanggal": HARI, "account_id": kk, "category": "atk", "uraian": "Materai serentak", "amount": 60_000})
    assert r.status_code == 200, r.text
    pe_id = r.json()["id"]
    asli = cash_ledger.create_cash
    tangkap = {}

    async def bayar_lalu_catat(**kw):
        if kw.get("ref_type") == "reimbursement_claim":
            try:
                await pes.catat(pe_id, {"id": "user_admin_01", "name": "Budi Santoso"})
                tangkap["catat"] = "lolos"
            except HTTPException as exc:
                tangkap["catat"] = (exc.status_code, str(exc.detail))
        return await asli(**kw)
    monkeypatch.setattr(cash_ledger, "create_cash", bayar_lalu_catat)
    r = await klien.post(f"{RMB}/{k['id']}/bayar", headers=pt["h"], json={"account_id": kk, "tanggal": HARI})
    monkeypatch.setattr(cash_ledger, "create_cash", asli)
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "paid", r.text
    assert tangkap["catat"][0] == 409 and k["number"] in tangkap["catat"][1], tangkap
    assert (await db.petty_expenses.find_one({"id": pe_id}))["status"] == "draf"
    assert await pes.saldo_rekening(kk) == 40_000
    assert await _kunci_terpasang(db, kk) == 0


# ── Pemulihan: Bayar yang mati sesudah kas terbit dituntaskan dari kas itu, tanpa menilai saldo atas kas sendiri ─────
async def test_I2_bayar_ulang_sesudah_kas_terbit_tanpa_cek_saldo(klien, db, pt):
    from services import cash_ledger
    from services import petty_expense_service as pes
    from services import reimbursement_service as rs
    kk = await _kas_kecil(db, pt, "ba_g5fxkk_kk_pl", 100_000)
    k = await _klaim_disetujui(klien, pt, 80_000)
    # Bayar sebelumnya mati sesudah kas terbit (sebelum SELESAI): kas rujukan klaim sudah ada, hutang masih `open`.
    await cash_ledger.create_cash(entity_id=pt["id"], direction="out", amount=80_000, ref_type=rs.SOURCE_TYPE,
                                  ref_id=k["id"], account_id=kk, cash_type="kas_kecil", txn_date=HARI,
                                  category="reimburse karyawan", contra_account_code=await rs.akun_hutang(pt["id"]),
                                  description="bayar terhenti", actor="uji")
    assert await pes.saldo_rekening(kk) == 20_000
    r = await klien.post(f"{RMB}/{k['id']}/bayar", headers=pt["h"], json={"account_id": kk, "tanggal": HARI})
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "paid", r.text
    assert len(await _kas_bayar(db, k["id"])) == 1
    assert await pes.saldo_rekening(kk) == 20_000
