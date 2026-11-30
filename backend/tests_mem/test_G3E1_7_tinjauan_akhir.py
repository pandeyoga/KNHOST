"""G3-E1 — perbaikan tinjauan akhir G3 (jalur uang): satu mutasi ↔ satu kas ↔ satu jurnal.

Probe peninjau (`g3fin/probe-uang/test_probe_e1.py` P1–P6) diangkat menjadi uji resmi:
  * U-I1 — kas catat-dari-mutasi milik baris A (jurnal gagal, "kas tertinggal") TIDAK ditawarkan/diterima sebagai
    pasangan baris B (cocok manual, pecah, gabung, otomatis), dan "Batalkan pencatatan" di A menolak mem-void kas yang
    sudah tercocok ke baris lain (data lama).
  * M-1 — klaim "catat" menghormati `match_lock` milik pencocokan lain (tanpa kas/jurnal bila kalah klaim).
  * U-I2 — bayar kontrabon / tagihan pemasok dari mutasi: kunci baris diperiksa dan diklaim SEBELUM uang bergerak.
  * U-I3 — setujui yang jurnalnya gagal: pengajuan tidak bisa dibatalkan/ditolak selama kasnya hidup; ulang dari
    Posting Gagal menyelesaikan pengajuan + menautkan baris.
Fixture: baris mutasi & kas manual disisipkan langsung (fixture); catat/cocok/batal lewat API (alur).
"""
import datetime
import itertools

import pytest

from pembantu import pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
A, B = "ba_g3e17_a", "ba_g3e17_b"
BASE = "/api/bank-reconciliation/lines"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    eid = await pt_uji("G3E17")
    for bid, nama in ((A, "BCA Ops G3E17"), (B, "Mandiri G3E17")):
        await db.bank_accounts.insert_one({"id": bid, "name": nama, "account_type": "bank", "cash_type": "bank",
                                           "bank_name": "BCA", "entity_id": eid, "is_active": True,
                                           "status": "active", "opening_balance": 0})
    await resolver.set_value("bank.catat_mutasi_akun_keluar", ["6-3000"], scope_type="entity", scope_id=eid,
                             actor="uji", reason="uji G3-E1 tinjauan akhir")
    await resolver.set_value("bank.catat_mutasi_lampiran", "tidak", scope_type="entity", scope_id=eid,
                             actor="uji", reason="uji G3-E1 tinjauan akhir")
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _baris(db, ent, ba, arah, nominal, tanggal="2026-11-10", desc=""):
    i = next(_n)
    lid = f"stl_g3e17_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": ba, "entity_id": ent, "stmt_date": tanggal, "amount": float(nominal),
        "direction": arah, "description": desc or f"mutasi uji akhir {i}", "counterparty": "", "ref": "",
        "external_id": f"g3e17-{i}", "status": "unmatched", "allocations": [], "matched_txn_ids": [],
        "suggestions": [], "match_type": "", "created_at": "2026-11-10T03:00:00+00:00"})
    return lid


async def _kas_manual(db, ent, ba, arah, nominal, kid, tanggal="2026-11-10"):
    await db.cash_transactions.insert_one({
        "id": kid, "number": kid.upper(), "entity_id": ent, "account_id": ba, "cash_type": "bank",
        "direction": arah, "amount": float(nominal), "status": "posted", "gl_status": "posted", "txn_date": tanggal,
        "reconciled_amount": 0.0, "category": "uji", "ref_type": "manual", "ref_id": kid,
        "created_at": "2026-11-10T03:00:00+00:00"})


async def _line(db, lid):
    return await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})


async def _kas_tertinggal_dari(klien, db, pt, paksa_jurnal_gagal, ba, nominal, tanggal="2026-11-10", desc=""):
    """Baris A dicatat sebagai biaya bank, jurnalnya dipaksa gagal → kas X `failed` (kas tertinggal baris A)."""
    a = await _baris(db, pt["id"], ba, "out", nominal, tanggal, desc)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        r = await klien.post(f"{BASE}/{a}/catat", headers=pt["h"], json={"jenis": "biaya_bank"})
    assert r.status_code == 409, r.text
    x = await db.cash_transactions.find_one({"ref_type": "bank_statement_line", "ref_id": a}, {"_id": 0})
    assert x and x["gl_status"] == "failed"
    return a, x


# ── U-I1 (probe P1) — kas tertinggal baris A tidak menjadi pasangan baris B ─────────────────────────────────────────
async def test_G3E1_T7_U1_kas_tertinggal_bukan_calon_baris_lain(klien, db, pt, paksa_jurnal_gagal):
    # Dua biaya bank Rp7.000 bertanggal sama (BI-FAST/admin bernominal identik di hari yang sama itu biasa).
    a, x = await _kas_tertinggal_dari(klien, db, pt, paksa_jurnal_gagal, A, 7_000)
    b = await _baris(db, pt["id"], A, "out", 7_000)
    c = await _baris(db, pt["id"], A, "out", 7_000)
    for mode in ("single", "split", "group"):
        r = await klien.get(f"{BASE}/{b}/candidates", headers=pt["h"], params={"mode": mode, "total": 14_000})
        assert r.status_code == 200, r.text
        assert x["id"] not in [t["id"] for t in r.json()["candidates"]], (mode, r.json()["candidates"])
    # pemilik kas sendiri tetap melihat kasnya (baris A tertahan oleh kas itu, bukan disembunyikan)
    r = await klien.get(f"{BASE}/{a}/candidates", headers=pt["h"])
    assert x["id"] in [t["id"] for t in r.json()["candidates"]]
    # pintu tulis ikut menolak (API tidak percaya layar)
    r = await klien.post(f"{BASE}/{b}/match", headers=pt["h"], json={"txn_id": x["id"]})
    assert r.status_code == 400 and "mutasi bank lain" in r.json()["detail"], r.text
    await _kas_manual(db, pt["id"], A, "out", 3_000, "cash_g3e17_u1")
    r = await klien.post(f"{BASE}/{b}/match-split", headers=pt["h"], json={"allocations": [
        {"txn_id": x["id"], "amount": 4_000}, {"txn_id": "cash_g3e17_u1", "amount": 3_000}]})
    assert r.status_code == 400 and "mutasi bank lain" in r.json()["detail"], r.text
    r = await klien.post("/api/bank-reconciliation/match-group", headers=pt["h"],
                         json={"line_ids": [b, c], "txn_id": x["id"]})
    assert r.status_code == 400 and "mutasi bank lain" in r.json()["detail"], r.text
    for lid in (b, c):
        assert (await _line(db, lid))["status"] == "unmatched"
    x2 = await db.cash_transactions.find_one({"id": x["id"]}, {"_id": 0})
    assert x2["status"] != "void" and float(x2.get("reconciled_amount") or 0) == 0.0
    # ulang catat A dari baris → tertaut ke kasnya sendiri (satu kas, satu jurnal)
    r = await klien.post(f"{BASE}/{a}/catat", headers=pt["h"], json={"jenis": "biaya_bank"})
    assert r.status_code == 200 and r.json()["hasil"] == "dicatat", r.text
    la = await _line(db, a)
    assert la["status"] == "matched" and la["matched_txn_ids"] == [x["id"]]


# ── U-I1 (probe P6) — cocok otomatis tidak memakai kas tertinggal baris lain ────────────────────────────────────────
async def test_G3E1_T7_U2_cocok_otomatis_lewati_kas_baris_lain(klien, db, pt, paksa_jurnal_gagal):
    from services import bank_recon_service as brs
    a, x = await _kas_tertinggal_dari(klien, db, pt, paksa_jurnal_gagal, B, 2_500, "2026-11-12", "BIAYA TRF BI-FAST")
    b = await _baris(db, pt["id"], B, "out", 2_500, "2026-11-12", "BIAYA TRF BI-FAST")
    await brs.auto_match(B, None, actor="uji")
    lb = await _line(db, b)
    assert lb["status"] == "unmatched" and x["id"] not in (lb.get("matched_txn_ids") or [])
    assert x["id"] not in [s.get("id") for s in lb.get("suggestions") or []]
    assert (await _line(db, a))["status"] == "unmatched"


# ── U-I1 — Batalkan pencatatan menolak void kas yang sudah tercocok ke baris lain (data lama) ──────────────────────
async def test_G3E1_T7_U3_batal_pencatatan_tolak_kas_tercocok_baris_lain(klien, db, pt, paksa_jurnal_gagal):
    from services import bank_recon_service as brs
    a, x = await _kas_tertinggal_dari(klien, db, pt, paksa_jurnal_gagal, A, 8_000)
    b = await _baris(db, pt["id"], A, "out", 8_000)
    # keadaan yang lahir sebelum perbaikan ini (cocok manual B → X diterima): ditiru lewat tautan langsung
    await brs._link(await _line(db, b), [{"txn_id": x["id"], "amount": 8_000}], "uji", "manual", "1:1")
    assert (await _line(db, b))["status"] == "matched"
    r = await klien.post(f"{BASE}/{a}/catat/batal", headers=pt["h"], json={"reason": "salah catat uji akhir"})
    assert r.status_code == 409, r.text
    assert "sudah dicocokkan ke mutasi lain" in r.json()["detail"] and "Lepas" in r.json()["detail"], r.text
    x2 = await db.cash_transactions.find_one({"id": x["id"]}, {"_id": 0})
    assert x2["status"] != "void"
    assert not await db.journal_entries.count_documents({"source_type": "cash_transaction_reversal",
                                                         "source_id": x["id"]})
    lb = await _line(db, b)
    assert lb["status"] == "matched" and lb["allocations"] == [{"txn_id": x["id"], "amount": 8_000.0}]
    la = await _line(db, a)
    assert la["status"] == "unmatched" and "saga_lock" not in la


# ── M-1 (probe P3) — klaim "catat" menghormati `match_lock` pencocokan lain ────────────────────────────────────────
async def test_G3E1_T7_U4_catat_hormati_match_lock(klien, db, pt, monkeypatch):
    from services import bank_recon_service as brs
    d = await _baris(db, pt["id"], A, "out", 9_000)
    await _kas_manual(db, pt["id"], A, "out", 9_000, "cash_g3e17_y")
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    # T1 (Cocokkan manual) sudah lolos pemeriksaan awal & memasang match_lock, belum menulis "matched"
    await db.bank_statement_lines.update_one({"id": d}, {"$set": {"match_lock": "op_t1", "match_lock_at": now}})
    r = await klien.post(f"{BASE}/{d}/catat", headers=pt["h"], json={"jenis": "biaya_bank"})
    assert r.status_code == 409 and "sedang dicocokkan" in r.json()["detail"], r.text
    assert not await db.cash_transactions.count_documents({"ref_type": "bank_statement_line", "ref_id": d})
    # pengajuan (di atas batas orang kedua) juga tidak lahir selama baris dipegang pencocokan lain
    e = await _baris(db, pt["id"], A, "out", 2_000_000)
    await db.bank_statement_lines.update_one({"id": e}, {"$set": {"match_lock": "op_t1b", "match_lock_at": now}})
    r = await klien.post(f"{BASE}/{e}/catat", headers=pt["h"], json={"jenis": "biaya", "account_code": "6-3000"})
    assert r.status_code == 409, r.text
    assert "ajuan_catat" not in await _line(db, e)

    async def _sudah_lolos(*a, **k):   # pemeriksaan awal T1 berjalan SEBELUM catat dicoba
        return None

    # T1 menyelesaikan tautannya → satu kas hidup untuk mutasi ini
    monkeypatch.setattr(brs, "tolak_bila_tertahan", _sudah_lolos)
    await brs._link(await _line(db, d), [{"txn_id": "cash_g3e17_y", "amount": 9_000}], "T1", "manual", "1:1",
                    op="op_t1")
    ld = await _line(db, d)
    assert ld["status"] == "matched" and ld["matched_txn_ids"] == ["cash_g3e17_y"]
    hidup = await db.cash_transactions.count_documents({"status": {"$ne": "void"}, "$or": [
        {"ref_type": "bank_statement_line", "ref_id": d}, {"id": "cash_g3e17_y"}]})
    assert hidup == 1
    monkeypatch.undo()
    # kunci basi (proses mati) tidak menahan selamanya
    basi = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=2)).isoformat()
    await db.bank_statement_lines.update_one({"id": e}, {"$set": {"match_lock_at": basi}})
    r = await klien.post(f"{BASE}/{e}/catat", headers=pt["h"], json={"jenis": "biaya", "account_code": "6-3000"})
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
