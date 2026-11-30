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


# ── U-I2 (probe P2) — bayar kontrabon / tagihan pemasok dari mutasi: kunci baris SEBELUM uang bergerak ─────────────
_k = itertools.count(1)


async def _kontrabon(db, ent, nominal):
    """Fixture: tagihan pemasok terposting + kontrabon disetujui tanpa potongan (sisa = `nominal`)."""
    from core_utils import now_iso
    from services import contra_bon_service as cbs
    i = next(_k)
    bid, cid = f"vb_g3e17_{i}", f"cb_g3e17_{i}"
    bill = {"id": bid, "bill_number": bid.upper(), "entity_id": ent, "supplier_id": "sup_g3e17",
            "supplier_name": "Pemasok Uji Akhir", "status": "posted", "grand_total": float(nominal),
            "subtotal": float(nominal), "amount_paid": 0.0, "payments": [], "timeline": [], "po_id": None,
            "bill_date": "2026-11-01", "created_at": now_iso()}
    cb = cbs.recompute({"id": cid, "number": cid.upper(), "entity_id": ent, "supplier_id": "sup_g3e17",
                        "supplier_name": "Pemasok Uji Akhir", "status": "approved", "created_at": now_iso(),
                        "timeline": [], "payments": [], "decisions": [], "deductions": [],
                        "bills": [{"bill_id": bid, "bill_number": bid.upper(), "applied_amount": float(nominal),
                                   "settled_amount": 0.0, "po_id": None}]})
    await db.vendor_bills.insert_one(dict(bill))
    await db.contra_bons.insert_one(dict(cb))
    return cid


async def _tagihan(db, ent, nominal):
    from core_utils import now_iso
    bid = f"vb_g3e17_t{next(_k)}"
    await db.vendor_bills.insert_one({
        "id": bid, "bill_number": bid.upper(), "entity_id": ent, "supplier_id": "sup_g3e17",
        "supplier_name": "Pemasok Uji Akhir", "status": "posted", "grand_total": float(nominal),
        "subtotal": float(nominal), "amount_paid": 0.0, "payments": [], "timeline": [], "po_id": None,
        "bill_date": "2026-11-01", "created_at": now_iso()})
    return bid


async def _kas_keluar(db, ba, nominal):
    return await db.cash_transactions.count_documents({"account_id": ba, "direction": "out",
                                                       "amount": float(nominal), "status": {"$ne": "void"}})


async def test_G3E1_T7_U5_kontrabon_dari_baris_tertahan_ditolak_sebelum_bayar(klien, db, pt):
    # Baris Rp2 jt dengan pengajuan Biaya menunggu (di atas batas orang kedua) → bayar kontrabon dari baris itu ditolak
    c = await _baris(db, pt["id"], B, "out", 2_000_000)
    r = await klien.post(f"{BASE}/{c}/catat", headers=pt["h"], json={"jenis": "biaya", "account_code": "6-3000"})
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
    cid = await _kontrabon(db, pt["id"], 2_000_000)
    r = await klien.post(f"/api/contra-bons/{cid}/pay-from-bank-line/{c}", headers=pt["h"], json={})
    assert r.status_code == 409 and "pengajuan pencatatan" in r.json()["detail"], r.text
    assert not await db.ap_payment_intents.count_documents({"target_id": cid})
    assert await _kas_keluar(db, B, 2_000_000) == 0
    cb = await db.contra_bons.find_one({"id": cid}, {"_id": 0})
    assert cb["payments"] == [] and "saga_lock" not in cb
    assert "match_lock" not in await _line(db, c)
    # pengajuan disetujui → SATU kas untuk mutasi ini (dulu: dua)
    r = await klien.post(f"{BASE}/{c}/catat/setujui", headers=pt["h"])
    assert r.status_code == 200, r.text
    assert await _kas_keluar(db, B, 2_000_000) == 1
    # baris diabaikan juga ditolak (dulu lolos: hanya matched/holding yang diperiksa)
    d = await _baris(db, pt["id"], B, "out", 1_500)
    await db.bank_statement_lines.update_one({"id": d}, {"$set": {"status": "ignored"}})
    cid2 = await _kontrabon(db, pt["id"], 1_500)
    r = await klien.post(f"/api/contra-bons/{cid2}/pay-from-bank-line/{d}", headers=pt["h"], json={})
    assert r.status_code == 400 and "diabaikan" in r.json()["detail"], r.text
    assert not await db.ap_payment_intents.count_documents({"target_id": cid2})


async def test_G3E1_T7_U6_kontrabon_dari_baris_klaim_dipegang_selama_bayar(klien, db, pt, monkeypatch):
    from services import contra_bon_service as cbs
    c = await _baris(db, pt["id"], B, "out", 750_000)
    cid = await _kontrabon(db, pt["id"], 750_000)
    asli, saat_bayar = cbs.pay, {}

    async def _bayar_sambil_dicatat(*a, **kw):   # orang lain menekan "Catat" di baris yang sama selama uang bergerak
        saat_bayar["catat"] = await klien.post(f"{BASE}/{c}/catat", headers=pt["h"], json={"jenis": "biaya_bank"})
        saat_bayar["abaikan"] = await klien.post(f"{BASE}/{c}/ignore", headers=pt["h"], json={"note": ""})
        return await asli(*a, **kw)

    monkeypatch.setattr(cbs, "pay", _bayar_sambil_dicatat)
    r = await klien.post(f"/api/contra-bons/{cid}/pay-from-bank-line/{c}", headers=pt["h"], json={})
    assert r.status_code == 200, r.text
    assert saat_bayar["catat"].status_code == 409, saat_bayar["catat"].text
    assert saat_bayar["abaikan"].status_code == 409, saat_bayar["abaikan"].text
    assert not await db.cash_transactions.count_documents({"ref_type": "bank_statement_line", "ref_id": c})
    kas = r.json()["payment_result"]["cash_transaction"]
    ln = await _line(db, c)
    assert ln["status"] == "matched" and ln["matched_txn_ids"] == [kas["id"]] and "match_lock" not in ln
    assert r.json()["bank_line"]["status"] == "matched" and r.json()["bank_line_error"] == ""
    assert await _kas_keluar(db, B, 750_000) == 1


async def test_G3E1_T7_U7_tautan_gagal_sesudah_bayar_pesan_dan_audit(klien, db, pt, monkeypatch):
    from services import bank_recon_service as brs
    c = await _baris(db, pt["id"], B, "out", 640_000)
    cid = await _kontrabon(db, pt["id"], 640_000)

    async def _gagal(*a, **kw):
        raise ValueError("uji: tautan dipaksa gagal.")

    monkeypatch.setattr(brs, "manual_match", _gagal)
    r = await klien.post(f"/api/contra-bons/{cid}/pay-from-bank-line/{c}", headers=pt["h"], json={})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["bank_line"] is None and "sudah tercatat" in body["bank_line_error"], body
    assert "sudah tercatat" in body["warning"] and "Rekonsiliasi" in body["warning"]
    jejak = await db.audit_logs.find_one({"action": "contra_bon_paid_from_bank_line", "entity_id": cid}, {"_id": 0})
    assert jejak and jejak["after"]["linked"] is False
    ln = await _line(db, c)
    assert ln["status"] == "unmatched" and "match_lock" not in ln   # bisa ditautkan dari Rekonsiliasi
    monkeypatch.undo()
    kas = body["payment_result"]["cash_transaction"]
    r = await klien.post(f"{BASE}/{c}/match", headers=pt["h"], json={"txn_id": kas["id"]})
    assert r.status_code == 200, r.text


async def test_G3E1_T7_U8_tagihan_pemasok_dari_baris_diklaim_server(klien, db, pt):
    # tertahan → 409 tanpa kas (dulu layar membayar lalu mencocokkan dari klien; server tidak tahu baris itu)
    c = await _baris(db, pt["id"], B, "out", 1_800_000)
    r = await klien.post(f"{BASE}/{c}/catat", headers=pt["h"], json={"jenis": "biaya", "account_code": "6-3000"})
    assert r.json()["hasil"] == "diajukan", r.text
    bid = await _tagihan(db, pt["id"], 1_800_000)
    isi = {"amount": 1_800_000, "paid_at": "2026-11-10", "bank_account_id": B, "method": "transfer",
           "bank_line_id": c}
    r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers=pt["h"], json=isi)
    assert r.status_code == 409 and "pengajuan pencatatan" in r.json()["detail"], r.text
    assert not await db.ap_payment_intents.count_documents({"target_id": bid})
    assert (await db.vendor_bills.find_one({"id": bid}))["amount_paid"] == 0
    # isian yang tidak sesuai mutasi → 400 sebelum uang bergerak
    d = await _baris(db, pt["id"], B, "out", 900_000)
    bid2 = await _tagihan(db, pt["id"], 900_000)
    for salah, kata in (({"amount": 800_000}, "Nominal pembayaran"), ({"bank_account_id": A}, "Rekening pembayaran")):
        r = await klien.post(f"/api/vendor-bills/{bid2}/pay", headers=pt["h"], json={
            "amount": 900_000, "paid_at": "2026-11-10", "bank_account_id": B, "bank_line_id": d, **salah})
        assert r.status_code == 400 and kata in r.json()["detail"], r.text
    assert not await db.ap_payment_intents.count_documents({"target_id": bid2})
    # baris bebas → bayar + tautan di server (satu permintaan)
    r = await klien.post(f"/api/vendor-bills/{bid2}/pay", headers={**pt["h"], "Idempotency-Key": "g3e17-u8"}, json={
        "amount": 900_000, "paid_at": "2026-11-10", "bank_account_id": B, "bank_line_id": d})
    assert r.status_code == 200, r.text
    body = r.json()
    ln = await _line(db, d)
    assert ln["status"] == "matched" and "match_lock" not in ln
    assert body["bank_line"]["status"] == "matched" and body["bank_line_error"] == ""
    kas = await db.cash_transactions.find_one({"id": ln["matched_txn_ids"][0]}, {"_id": 0})
    assert kas["amount"] == 900_000 and kas["ref_id"] == bid2


# ── U-I3 (probe P5) — Setujui yang jurnalnya gagal: pengajuan tidak bisa dicabut selama kasnya hidup ───────────────
@pytest.fixture(scope="module")
async def penolak(pt, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"cash": ["view"], "bank_line": ["post", "approve"]}, label="Penolak Mutasi T7")
    u = await akun(rid, entitas=(pt["id"],))
    return await sesi(u, entitas=pt["id"])


async def _setujui_gagal(klien, db, pt, paksa_jurnal_gagal, nominal):
    e = await _baris(db, pt["id"], A, "out", nominal)
    r = await klien.post(f"{BASE}/{e}/catat", headers=pt["h"], json={"jenis": "biaya", "account_code": "6-3000"})
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
    aj_id = (await _line(db, e))["ajuan_catat"]["id"]
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        r = await klien.post(f"{BASE}/{e}/catat/setujui", headers=pt["h"])
    assert r.status_code == 409, r.text
    x = await db.cash_transactions.find_one({"ref_type": "bank_statement_line", "ref_id": e}, {"_id": 0})
    assert x["gl_status"] == "failed" and (await _line(db, e))["ajuan_catat"]["status"] == "menunggu"
    return e, x, aj_id


async def _jurnal_hidup(db, kas_id):
    return await db.journal_entries.count_documents({"source_type": "cash_transaction", "source_id": kas_id,
                                                     "status": {"$ne": "void"}})


async def test_G3E1_T7_U9_setujui_gagal_tidak_bisa_dicabut_ulang_posting_gagal_menyelesaikan(
        klien, db, pt, paksa_jurnal_gagal, penolak):
    from services import posting_registry as preg
    e, x, aj_id = await _setujui_gagal(klien, db, pt, paksa_jurnal_gagal, 3_000_000)
    # pengaju membatalkan / orang lain menolak → 409 berarah, tanpa tulisan
    r = await klien.post(f"{BASE}/{e}/catat/batal-ajuan", headers=pt["h"])
    assert r.status_code == 409 and "Batalkan pencatatan" in r.json()["detail"], r.text
    assert "tidak bisa dibatalkan" in r.json()["detail"] and x["number"] in r.json()["detail"]
    r = await klien.post(f"{BASE}/{e}/catat/tolak", headers=penolak, json={"reason": "akun beban salah pilih"})
    assert r.status_code == 409 and "tidak bisa ditolak" in r.json()["detail"], r.text
    ln = await _line(db, e)
    assert ln["ajuan_catat"]["status"] == "menunggu" and not ln.get("ajuan_catat_riwayat") and "saga_lock" not in ln
    # jejak persetujuan menempel di kas
    assert x["catat_ajuan_id"] == aj_id and x["disetujui_oleh"] and x["disetujui_pada"]
    # ulang dari Posting Gagal → jurnal terbit, baris tertaut, pengajuan selesai "disetujui" atas nama penyetuju
    await preg._retry_cash(x, {"id": "uji", "name": "uji"})
    ln = await _line(db, e)
    assert ln["status"] == "matched" and ln["matched_txn_ids"] == [x["id"]] and "ajuan_catat" not in ln
    riwayat = ln["ajuan_catat_riwayat"]
    assert [h["status"] for h in riwayat] == ["disetujui"] and riwayat[0]["id"] == aj_id
    assert riwayat[0]["diputus_oleh"] == x["disetujui_oleh"] and riwayat[0]["diputus_pada"] == x["disetujui_pada"]
    assert ln["charge"]["disetujui_oleh"] == x["disetujui_oleh"]
    assert await _jurnal_hidup(db, x["id"]) == 1
    assert await _kas_keluar(db, A, 3_000_000) == 1


async def test_G3E1_T7_U10_batalkan_pencatatan_selagi_menunggu_lalu_pengajuan_bisa_dicabut(
        klien, db, pt, paksa_jurnal_gagal):
    # kas dari Setujui gagal dibatalkan (jurnal balik) selagi pengajuan menunggu, lalu pengajuan bisa dicabut
    f, y, aj2 = await _setujui_gagal(klien, db, pt, paksa_jurnal_gagal, 3_200_000)
    r = await klien.post(f"{BASE}/{f}/catat/batal", headers=pt["h"], json={"reason": "salah pilih akun beban"})
    assert r.status_code == 200, r.text
    y2 = await db.cash_transactions.find_one({"id": y["id"]}, {"_id": 0})
    assert y2["status"] == "void" and y2["void_gl_status"] == "posted"
    ln = await _line(db, f)
    assert ln["ajuan_catat"]["id"] == aj2 and ln["ajuan_catat"]["status"] == "menunggu" and "saga_lock" not in ln
    r = await klien.post(f"{BASE}/{f}/catat/batal-ajuan", headers=pt["h"])
    assert r.status_code == 200, r.text
    ln = await _line(db, f)
    assert "ajuan_catat" not in ln and [h["status"] for h in ln["ajuan_catat_riwayat"]] == ["dibatalkan"]
    assert await _kas_keluar(db, A, 3_200_000) == 0
    # jurnal asal + pembaliknya: tidak ada beban yang tersisa di buku besar
    je = await db.journal_entries.find({"source_id": y["id"], "status": {"$ne": "void"}}, {"_id": 0}).to_list(5)
    debit = sum(l["debit"] for j in je for l in j["lines"] if l["account_code"] == "6-3000")
    kredit = sum(l["credit"] for j in je for l in j["lines"] if l["account_code"] == "6-3000")
    assert round(debit - kredit, 2) == 0
