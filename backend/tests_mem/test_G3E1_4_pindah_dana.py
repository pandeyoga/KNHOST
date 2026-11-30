"""G3-E1 (RB-1) Tugas 4 — pindah dana antar rekening sendiri dari baris mutasi (dokumen Pindah Dana KB1, dua sisi).

Baris keluar rekening A + rekening lawan B → satu Pindah Dana sekali jalan bertanggal mutasi (id tetap dari id baris),
baris tertaut ke kas kirim; mutasi masuk pasangannya di rekening B (nominal sama, tanggal dalam jendela) tertaut ke kas
terima. Batal = tautan dilepas + Pindah Dana dibatalkan (jurnal balik), baris kembali belum cocok.
"""
import asyncio
import importlib
import itertools
import re
import sys
from pathlib import Path

import pytest

from pembantu import pt_uji, tutup_periode
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
A, B, C = "ba_g3e1_t4a", "ba_g3e1_t4b", "ba_g3e1_t4c"
BASE = "/api/bank-reconciliation/lines"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    eid = await pt_uji("G3E14")
    for bid, nama in ((A, "BCA Operasional"), (B, "Mandiri Gaji"), (C, "BRI Cadangan")):
        await db.bank_accounts.insert_one({"id": bid, "name": nama, "account_type": "bank", "cash_type": "bank",
                                           "bank_name": "BCA", "entity_id": eid, "is_active": True,
                                           "status": "active", "opening_balance": 0})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _baris(db, ent, ba, arah, nominal, tanggal="2026-11-14") -> str:
    i = next(_n)
    lid = f"stl_g3e1t4_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": ba, "entity_id": ent, "stmt_date": tanggal, "amount": float(nominal),
        "direction": arah, "description": f"pindah buku uji {i}", "counterparty": "", "ref": "",
        "external_id": f"g3e1t4-{i}", "status": "unmatched", "allocations": [], "matched_txn_ids": [],
        "suggestions": [], "match_type": "", "created_at": "2026-11-14T03:00:00+00:00"})
    return lid


async def _line(db, lid):
    return await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})


async def _catat(klien, h, lid, **isi):
    return await klien.post(f"{BASE}/{lid}/catat", headers=h, json={"jenis": "pindah_dana", **isi})


async def _saldo_jurnal(db, kas_ids):
    tot = {}
    async for je in db.journal_entries.find({"source_type": "cash_transaction", "source_id": {"$in": kas_ids},
                                             "status": {"$ne": "void"}}, {"_id": 0}):
        for ln in je["lines"]:
            tot[ln["account_code"]] = round(tot.get(ln["account_code"], 0) + ln["debit"] - ln["credit"], 2)
    return {k: v for k, v in tot.items() if abs(v) > 0.001}


async def test_G3E1_T4_U1_dua_sisi_tertaut_satu_pdn(klien, db, pt):
    keluar = await _baris(db, pt["id"], A, "out", 5_000_000)
    masuk = await _baris(db, pt["id"], B, "in", 5_000_000, "2026-11-15")
    lain = await _baris(db, pt["id"], B, "in", 4_000_000)   # nominal beda → bukan pasangan
    r = await _catat(klien, pt["h"], keluar, rekening_lawan_id=B, note="isi rekening gaji")
    assert r.status_code == 200 and r.json()["hasil"] == "dicatat", r.text
    pdn = await db.fund_transfers.find({"dari_mutasi.line_id": keluar}, {"_id": 0}).to_list(5)
    assert len(pdn) == 1
    d = pdn[0]
    assert (d["rekening_asal_id"], d["rekening_tujuan_id"], d["nominal"], d["status"]) == (A, B, 5_000_000, "selesai")
    assert d["tanggal_kirim"] == "2026-11-14"
    lk, lm = await _line(db, keluar), await _line(db, masuk)
    assert lk["status"] == "matched" and lk["match_type"] == "dokumen"
    assert lk["allocations"] == [{"txn_id": d["kas_ids"]["kirim"], "amount": 5_000_000.0}]
    assert lk["dari_mutasi"]["doc_type"] == "fund_transfer" and lk["dari_mutasi"]["doc_number"] == d["number"]
    assert lm["status"] == "matched" and lm["allocations"] == [{"txn_id": d["kas_ids"]["terima"], "amount": 5_000_000.0}]
    assert lm["dari_mutasi"]["pasangan_dari"] == keluar
    assert (await _line(db, lain))["status"] == "unmatched"
    # jurnal bersih: Dr kas tujuan / Cr kas asal, transit kembali nol (akun kas lama 1-1100 di PT ini: saldo 0)
    assert await _saldo_jurnal(db, list(d["kas_ids"].values())) == {}
    assert "pasangan" in r.json()["pesan"].lower()
    # kirim ulang → baris sudah tertaut (400), tetap satu PDN
    r = await _catat(klien, pt["h"], keluar, rekening_lawan_id=B)
    assert r.status_code == 400
    assert await db.fund_transfers.count_documents({"dari_mutasi.line_id": keluar}) == 1


async def test_G3E1_T4_U2_dari_sisi_masuk_dan_tanpa_pasangan(klien, db, pt):
    masuk = await _baris(db, pt["id"], C, "in", 750_000)
    r = await _catat(klien, pt["h"], masuk, rekening_lawan_id=A)
    assert r.status_code == 200, r.text
    d = await db.fund_transfers.find_one({"dari_mutasi.line_id": masuk}, {"_id": 0})
    assert (d["rekening_asal_id"], d["rekening_tujuan_id"]) == (A, C)
    assert (await _line(db, masuk))["allocations"] == [{"txn_id": d["kas_ids"]["terima"], "amount": 750_000.0}]
    assert "belum ditemukan" in r.json()["pesan"].lower()


async def test_G3E1_T4_U3_penolakan_tanpa_tulisan(klien, db, pt):
    lid = await _baris(db, pt["id"], A, "out", 300_000)
    n = await db.fund_transfers.count_documents({})
    for isi, pesan in (({}, "rekening"), ({"rekening_lawan_id": A}, "rekening"),
                       ({"rekening_lawan_id": "ba_tidak_ada"}, "rekening")):
        r = await _catat(klien, pt["h"], lid, **isi)
        assert r.status_code == 400 and pesan in r.json()["detail"].lower(), r.text
    old = await _baris(db, pt["id"], A, "out", 300_000, "2026-08-20")
    c = await tutup_periode(pt["id"], "2026-08")
    try:
        r = await _catat(klien, pt["h"], old, rekening_lawan_id=B)
        assert r.status_code == 409, r.text
    finally:
        await db.period_closings.delete_one({"id": c["id"]})
    assert await db.fund_transfers.count_documents({}) == n
    assert "saga_lock" not in await _line(db, old)


async def test_G3E1_T4_U4_dua_klik_bersamaan_satu_pdn(klien, db, pt):
    lid = await _baris(db, pt["id"], A, "out", 210_000)
    r1, r2 = await asyncio.gather(_catat(klien, pt["h"], lid, rekening_lawan_id=C),
                                  _catat(klien, pt["h"], lid, rekening_lawan_id=C))
    assert sorted([r1.status_code, r2.status_code])[0] == 200, (r1.text, r2.text)
    assert await db.fund_transfers.count_documents({"dari_mutasi.line_id": lid}) == 1


async def test_G3E1_T4_U5_menunggu_persetujuan_lalu_tertaut(klien, db, pt, akun, sesi):
    await resolver.set_value("kontrol.pindah_dana.min_orang", "2", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G3-E1 T4")
    try:
        fin = await akun("finance", entitas=(pt["id"],))
        h_fin = await sesi(fin, entitas=pt["id"])
        lid = await _baris(db, pt["id"], A, "out", 1_250_000)
        r = await _catat(klien, h_fin, lid, rekening_lawan_id=C)
        assert r.status_code == 200 and r.json()["hasil"] == "menunggu_persetujuan", r.text
        ln = await _line(db, lid)
        assert ln["status"] == "unmatched" and ln["dari_mutasi"]["status"] == "menunggu_persetujuan"
        d = await db.fund_transfers.find_one({"dari_mutasi.line_id": lid}, {"_id": 0})
        assert d["status"] == "menunggu_persetujuan" and not d.get("kas_ids")
        # jenis lain selama dokumen menunggu → 409
        r = await klien.post(f"{BASE}/{lid}/catat", headers=h_fin, json={"jenis": "biaya_bank"})
        assert r.status_code == 409 and d["number"] in r.json()["detail"], r.text
        # disetujui orang lain di Kas & Bank › Pindah Dana → baris tertaut otomatis
        r = await klien.post(f"/api/fund-transfers/{d['id']}/approve", headers=pt["h"])
        assert r.status_code == 200, r.text
        ln = await _line(db, lid)
        assert ln["status"] == "matched" and ln["dari_mutasi"]["status"] == "tertaut", ln
    finally:
        await resolver.clear_layer("kontrol.pindah_dana.min_orang", scope_type="entity", scope_id=pt["id"],
                                   actor="uji", reason="pulihkan")


async def test_G3E1_T4_U6_batal_membalik_dan_dua_baris_kembali(klien, db, pt):
    keluar = await _baris(db, pt["id"], A, "out", 900_000, "2026-11-18")
    masuk = await _baris(db, pt["id"], C, "in", 900_000, "2026-11-18")
    assert (await _catat(klien, pt["h"], keluar, rekening_lawan_id=C)).status_code == 200
    d = await db.fund_transfers.find_one({"dari_mutasi.line_id": keluar}, {"_id": 0})
    assert (await _line(db, masuk))["status"] == "matched"
    r = await klien.post(f"{BASE}/{masuk}/catat/batal", headers=pt["h"], json={"reason": "x"})
    assert r.status_code == 400, r.text
    r = await klien.post(f"{BASE}/{masuk}/catat/batal", headers=pt["h"], json={"reason": "salah rekening tujuan"})
    assert r.status_code == 200, r.text
    d2 = await db.fund_transfers.find_one({"id": d["id"]}, {"_id": 0})
    assert d2["status"] == "batal"
    for lid in (keluar, masuk):
        ln = await _line(db, lid)
        assert ln["status"] == "unmatched" and not ln.get("dari_mutasi") and ln["catat_generasi"] == 1, ln
    assert await db.cash_transactions.count_documents({"ref_type": "fund_transfer", "ref_id": d["id"],
                                                       "status": {"$ne": "void"}}) == 0
    # catat lagi → Pindah Dana BARU (generasi berikutnya), bukan yang batal
    r = await _catat(klien, pt["h"], keluar, rekening_lawan_id=B)
    assert r.status_code == 200, r.text
    baru = await db.fund_transfers.find({"dari_mutasi.line_id": keluar, "status": {"$ne": "batal"}}).to_list(5)
    assert len(baru) == 1 and baru[0]["id"] != d["id"] and baru[0]["rekening_tujuan_id"] == B


async def test_G3E1_T4_U7_izin(klien, db, pt, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    rid = await peran_tanpa_acuan({"cash": ["view", "create"]})
    h = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    lid = await _baris(db, pt["id"], A, "out", 120_000)
    assert (await _catat(klien, h, lid, rekening_lawan_id=C)).status_code == 200
    h0 = await sesi(await akun(await peran_manajer_kosong(), entitas=(pt["id"],)), entitas=pt["id"])
    lid2 = await _baris(db, pt["id"], A, "out", 120_000)
    assert (await _catat(klien, h0, lid2, rekening_lawan_id=C)).status_code == 403
    # batal butuh izin batal Pindah Dana (`cash.delete`)
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=h, json={"reason": "uji izin batal"})
    assert r.status_code == 403, r.text


async def test_G3E1_T4_U9_pdn_menunggu_dibatalkan_di_menunya_baris_bebas(klien, db, pt, akun, sesi):
    """Pindah Dana dari mutasi yang masih menunggu persetujuan dibatalkan di Kas & Bank › Pindah Dana → penanda baris
    dilepas; baris bisa dicatat dengan jenis lain (dulu tertahan 409 "sedang dicatat sebagai Pindah Dana")."""
    await resolver.set_value("kontrol.pindah_dana.min_orang", "2", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G3-E1 T4")
    try:
        h_fin = await sesi(await akun("finance", entitas=(pt["id"],)), entitas=pt["id"])
        lid = await _baris(db, pt["id"], A, "out", 70_000)
        assert (await _catat(klien, h_fin, lid, rekening_lawan_id=C)).json()["hasil"] == "menunggu_persetujuan"
        d = await db.fund_transfers.find_one({"dari_mutasi.line_id": lid}, {"_id": 0})
        r = await klien.post(f"/api/fund-transfers/{d['id']}/cancel", headers=pt["h"], json={"alasan": "salah catat"})
        assert r.status_code == 200, r.text
        ln = await _line(db, lid)
        assert not ln.get("dari_mutasi") and ln["catat_generasi"] == 1, ln
        r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json={"jenis": "biaya_bank"})
        assert r.status_code == 200, r.text
    finally:
        await resolver.clear_layer("kontrol.pindah_dana.min_orang", scope_type="entity", scope_id=pt["id"],
                                   actor="uji", reason="pulihkan")


async def test_G3E1_T4_U10_jurnal_gagal_lalu_ulang_dari_posting_gagal(klien, db, pt, paksa_jurnal_gagal):
    keluar = await _baris(db, pt["id"], A, "out", 333_000, "2026-11-20")
    masuk = await _baris(db, pt["id"], B, "in", 333_000, "2026-11-20")
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        r = await _catat(klien, pt["h"], keluar, rekening_lawan_id=B)
    assert r.status_code == 409 and "jurnalnya gagal" in r.text, r.text
    ln = await _line(db, keluar)
    assert ln["status"] == "unmatched" and ln["dari_mutasi"]["status"] == "proses" and "saga_lock" not in ln
    d = await db.fund_transfers.find_one({"dari_mutasi.line_id": keluar}, {"_id": 0})
    kirim = await db.cash_transactions.find_one({"id": d["kas_ids"]["kirim"]}, {"_id": 0})
    assert kirim["gl_status"] == "failed"
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{kirim['id']}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    assert (await _line(db, keluar))["status"] == "matched"
    assert (await _line(db, masuk))["status"] == "matched"
    assert await db.fund_transfers.count_documents({"dari_mutasi.line_id": keluar}) == 1
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction", "source_id": kirim["id"],
                                                     "status": {"$ne": "void"}}) == 1


async def test_G3E1_T4_U8_invarian_bank(db, capsys):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    vdi = importlib.import_module("verify_data_integrity")
    await vdi.layer_bank_invariants(db)
    keluar = capsys.readouterr().out
    assert re.search(r"PASS.*INV-BNK-01", keluar), keluar[-1500:]


# ── Perbaikan putaran 1 (I-2) — baris yang dokumennya menunggu/diproses terkunci dari pencocokan lain ─────────────────
async def _kas_buku(db, ent, ba, arah, nominal, nomor):
    cid = f"cash_g3e1t4_{nomor}"
    await db.cash_transactions.insert_one({
        "id": cid, "number": nomor, "entity_id": ent, "account_id": ba, "cash_type": "kas_besar", "direction": arah,
        "amount": float(nominal), "status": "posted", "gl_status": "posted", "txn_date": "2026-11-14",
        "reconciled_amount": 0.0, "category": "uji", "ref_type": "manual", "ref_id": cid,
        "created_at": "2026-11-14T03:00:00+00:00"})
    return cid


async def test_G3E1_T4_U11_pdn_menunggu_baris_terkunci(klien, db, pt, akun, sesi):
    await resolver.set_value("kontrol.pindah_dana.min_orang", "2", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G3-E1 T4")
    try:
        h_fin = await sesi(await akun("finance", entitas=(pt["id"],)), entitas=pt["id"])
        lid = await _baris(db, pt["id"], A, "out", 61_000)
        assert (await _catat(klien, h_fin, lid, rekening_lawan_id=C)).json()["hasil"] == "menunggu_persetujuan"
        d = await db.fund_transfers.find_one({"dari_mutasi.line_id": lid}, {"_id": 0})
        kas = await _kas_buku(db, pt["id"], A, "out", 61_000, "KAS-LAIN-1")
        r = await klien.post(f"{BASE}/{lid}/match", headers=pt["h"], json={"txn_id": kas})
        assert r.status_code == 409 and d["number"] in r.json()["detail"], r.text
        r = await klien.post(f"{BASE}/{lid}/ignore", headers=pt["h"], json={"note": ""})
        assert r.status_code == 409 and d["number"] in r.json()["detail"], r.text
        from services import bank_recon_service as brs
        await brs.auto_match(A, None, actor="uji")
        ln = await _line(db, lid)
        assert ln["status"] == "unmatched" and ln["dari_mutasi"]["status"] == "menunggu_persetujuan"
        assert (await db.cash_transactions.find_one({"id": kas}))["reconciled_amount"] == 0
        # disetujui → tertaut ke kas Pindah Dana (bukan kas lain)
        assert (await klien.post(f"/api/fund-transfers/{d['id']}/approve", headers=pt["h"])).status_code == 200
        ln = await _line(db, lid)
        d = await db.fund_transfers.find_one({"id": d["id"]}, {"_id": 0})
        assert ln["status"] == "matched" and ln["allocations"][0]["txn_id"] == d["kas_ids"]["kirim"]
    finally:
        await resolver.clear_layer("kontrol.pindah_dana.min_orang", scope_type="entity", scope_id=pt["id"],
                                   actor="uji", reason="pulihkan")


async def test_G3E1_T4_U12_setujui_pdn_yang_barisnya_sudah_cocok_lain_ditolak(klien, db, pt, akun, sesi):
    """Baris yang (sebelum pagar ini) sempat dicocokkan ke kas lain: menyetujui Pindah Danannya ditolak 409 — tidak ada
    kas Pindah Dana tanpa mutasi; Batalkan pencatatan tidak melepas cocokan yang bukan dokumennya."""
    await resolver.set_value("kontrol.pindah_dana.min_orang", "2", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G3-E1 T4")
    try:
        h_fin = await sesi(await akun("finance", entitas=(pt["id"],)), entitas=pt["id"])
        lid = await _baris(db, pt["id"], A, "out", 62_000)
        assert (await _catat(klien, h_fin, lid, rekening_lawan_id=C)).json()["hasil"] == "menunggu_persetujuan"
        d = await db.fund_transfers.find_one({"dari_mutasi.line_id": lid}, {"_id": 0})
        kas = await _kas_buku(db, pt["id"], A, "out", 62_000, "KAS-LAIN-2")
        await db.bank_statement_lines.update_one({"id": lid}, {"$set": {
            "status": "matched", "match_type": "manual", "match_kind": "1:1", "matched_txn_ids": [kas],
            "allocations": [{"txn_id": kas, "amount": 62_000.0}]}})
        await db.cash_transactions.update_one({"id": kas}, {"$set": {"reconciled_amount": 62_000.0}})
        r = await klien.post(f"/api/fund-transfers/{d['id']}/approve", headers=pt["h"])
        assert r.status_code == 409 and "sudah dicocokkan" in r.json()["detail"], r.text
        assert (await db.fund_transfers.find_one({"id": d["id"]}))["status"] == "menunggu_persetujuan"
        assert await db.cash_transactions.count_documents({"ref_type": "fund_transfer", "ref_id": d["id"]}) == 0
        r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "uji batal salah"})
        assert r.status_code == 400, r.text
        assert (await _line(db, lid))["allocations"] == [{"txn_id": kas, "amount": 62_000.0}]
    finally:
        await resolver.clear_layer("kontrol.pindah_dana.min_orang", scope_type="entity", scope_id=pt["id"],
                                   actor="uji", reason="pulihkan")


# ── Perbaikan putaran 1 (I-3) — sisi lain yang diimpor belakangan menaut ke Pindah Dana yang sudah ada ───────────────
async def test_G3E1_T4_U13_sisi_lain_diimpor_hari_berbeda_menaut_pdn_yang_ada(klien, db, pt):
    keluar = await _baris(db, pt["id"], A, "out", 444_000, "2026-11-21")
    r = await _catat(klien, pt["h"], keluar, rekening_lawan_id=B)
    assert r.status_code == 200 and "belum ditemukan" in r.json()["pesan"], r.text
    d = await db.fund_transfers.find_one({"dari_mutasi.line_id": keluar}, {"_id": 0})
    # mutasi rekening B diimpor dua hari kemudian (bank lain, hari berbeda)
    masuk = await _baris(db, pt["id"], B, "in", 444_000, "2026-11-23")
    j = (await klien.get(f"{BASE}/{masuk}/catat-pilihan", headers=pt["h"])).json()
    pd = {x["id"]: x for x in j["jenis"]}["pindah_dana"]
    assert pd["tersedia"] is True and [x["number"] for x in pd["pdn_terbuka"]] == [d["number"]], pd
    n = await db.fund_transfers.count_documents({})
    r = await _catat(klien, pt["h"], masuk)   # tanpa rekening lawan: Pindah Dana yang ada dipakai
    assert r.status_code == 200 and d["number"] in r.json()["pesan"], r.text
    assert await db.fund_transfers.count_documents({}) == n   # tidak ada Pindah Dana kedua
    lm = await _line(db, masuk)
    assert lm["status"] == "matched" and lm["allocations"] == [{"txn_id": d["kas_ids"]["terima"], "amount": 444_000.0}]
    assert lm["dari_mutasi"]["doc_id"] == d["id"] and lm["dari_mutasi"]["pasangan_dari"] == keluar
    # memilih rekening lawan yang berbeda dengan Pindah Dana itu = perpindahan lain → boleh dokumen baru
    lain = await _baris(db, pt["id"], B, "in", 444_000, "2026-11-23")
    r = await _catat(klien, pt["h"], lain, rekening_lawan_id=C)
    assert r.status_code == 200, r.text
    assert await db.fund_transfers.count_documents({}) == n + 1


async def test_G3E1_T4_U14_pdn_manual_dari_menu_dipakai_baris_mutasi(klien, db, pt):
    r = await klien.post("/api/fund-transfers", headers=pt["h"], json={
        "entity_id": pt["id"], "rekening_asal_id": A, "rekening_tujuan_id": C, "nominal": 555_000, "biaya": 0,
        "tanggal_kirim": "2026-11-24", "tanggal_terima": "2026-11-24", "catatan": "pindah manual"})
    assert r.status_code == 200, r.text
    d = await db.fund_transfers.find_one({"id": r.json()["id"]}, {"_id": 0})
    keluar = await _baris(db, pt["id"], A, "out", 555_000, "2026-11-24")
    n = await db.fund_transfers.count_documents({})
    r = await _catat(klien, pt["h"], keluar, rekening_lawan_id=C)
    assert r.status_code == 200 and d["number"] in r.json()["pesan"], r.text
    assert await db.fund_transfers.count_documents({}) == n
    assert (await _line(db, keluar))["allocations"] == [{"txn_id": d["kas_ids"]["kirim"], "amount": 555_000.0}]


async def test_G3E1_T4_U15_pdn_lain_menunggu_menolak_dokumen_kedua(klien, db, pt, akun, sesi):
    await resolver.set_value("kontrol.pindah_dana.min_orang", "2", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G3-E1 T4")
    try:
        h_fin = await sesi(await akun("finance", entitas=(pt["id"],)), entitas=pt["id"])
        keluar = await _baris(db, pt["id"], A, "out", 666_000, "2026-11-25")
        assert (await _catat(klien, h_fin, keluar, rekening_lawan_id=B)).json()["hasil"] == "menunggu_persetujuan"
        d = await db.fund_transfers.find_one({"dari_mutasi.line_id": keluar}, {"_id": 0})
        masuk = await _baris(db, pt["id"], B, "in", 666_000, "2026-11-25")
        n = await db.fund_transfers.count_documents({})
        r = await _catat(klien, pt["h"], masuk, rekening_lawan_id=A)
        assert r.status_code == 409 and d["number"] in r.json()["detail"], r.text
        assert await db.fund_transfers.count_documents({}) == n
        # disetujui → sisi utama tertaut DAN pasangan di rekening B ikut tertaut
        assert (await klien.post(f"/api/fund-transfers/{d['id']}/approve", headers=pt["h"])).status_code == 200
        assert (await _line(db, keluar))["status"] == "matched"
        assert (await _line(db, masuk))["status"] == "matched"
    finally:
        await resolver.clear_layer("kontrol.pindah_dana.min_orang", scope_type="entity", scope_id=pt["id"],
                                   actor="uji", reason="pulihkan")


async def test_G3E1_T4_U16_rekening_lawan_beda_dengan_pdn_baris_ini_409(klien, db, pt, paksa_jurnal_gagal):
    """Rencana T4: PDN dari baris ini sudah ada (jurnal gagal → baris belum tertaut) lalu dicatat dengan rekening lain."""
    keluar = await _baris(db, pt["id"], A, "out", 777_000, "2026-11-26")
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        assert (await _catat(klien, pt["h"], keluar, rekening_lawan_id=B)).status_code == 409
    r = await _catat(klien, pt["h"], keluar, rekening_lawan_id=C)
    assert r.status_code == 409 and "rekening lain" in r.json()["detail"], r.text
    assert await db.fund_transfers.count_documents({"dari_mutasi.line_id": keluar}) == 1


async def test_G3E1_T4_U17_akun_transit_nonaktif_tanpa_dokumen(klien, db, pt):
    from pembantu import aktifkan_akun, nonaktifkan_akun
    lid = await _baris(db, pt["id"], A, "out", 888_000, "2026-11-27")
    n = await db.fund_transfers.count_documents({})
    await nonaktifkan_akun(pt["id"], "1-1150")
    try:
        r = await _catat(klien, pt["h"], lid, rekening_lawan_id=B)
        assert r.status_code in (400, 409), r.text
    finally:
        await aktifkan_akun(pt["id"], "1-1150")
    assert await db.fund_transfers.count_documents({}) == n
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and "saga_lock" not in ln and not ln.get("dari_mutasi")


# ── Perbaikan putaran 2 (R-1) — Pindah Dana dua langkah dalam perjalanan: sisi masuk mencatat penerimaannya ──────────
async def test_G3E1_T4_U18_pdn_dalam_perjalanan_sisi_masuk_menerima_bukan_pdn_kedua(klien, db, pt):
    r = await klien.post("/api/fund-transfers", headers=pt["h"], json={
        "entity_id": pt["id"], "rekening_asal_id": A, "rekening_tujuan_id": B, "nominal": 999_000, "biaya": 0,
        "tanggal_kirim": "2026-11-24", "tanggal_terima": "2026-11-25", "catatan": "pindah dua tahap"})
    assert r.status_code == 200, r.text
    d = await db.fund_transfers.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert d["status"] == "dalam_perjalanan" and not (d.get("kas_ids") or {}).get("terima")
    masuk = await _baris(db, pt["id"], B, "in", 999_000, "2026-11-26")
    j = (await klien.get(f"{BASE}/{masuk}/catat-pilihan", headers=pt["h"])).json()
    pd = {x["id"]: x for x in j["jenis"]}["pindah_dana"]
    assert pd["tersedia"] is True and [x["number"] for x in pd["pdn_terbuka"]] == [d["number"]], pd
    n = await db.fund_transfers.count_documents({})
    r = await _catat(klien, pt["h"], masuk, rekening_lawan_id=A)
    assert r.status_code == 200 and d["number"] in r.json()["pesan"], r.text
    assert await db.fund_transfers.count_documents({}) == n   # tidak ada Pindah Dana kedua
    d = await db.fund_transfers.find_one({"id": d["id"]}, {"_id": 0})
    assert d["status"] == "selesai" and d["tanggal_diterima"] == "2026-11-26"
    terima = await db.cash_transactions.find_one({"id": d["kas_ids"]["terima"]}, {"_id": 0})
    assert terima["direction"] == "in" and terima["account_id"] == B
    lm = await _line(db, masuk)
    assert lm["status"] == "matched" and lm["allocations"] == [{"txn_id": terima["id"], "amount": 999_000.0}]
    assert await db.cash_transactions.count_documents({"ref_type": "fund_transfer", "account_id": A, "direction": "out",
                                                       "amount": 999_000.0, "status": {"$ne": "void"}}) == 1
