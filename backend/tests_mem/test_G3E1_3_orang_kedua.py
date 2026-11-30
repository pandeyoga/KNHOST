"""G3-E1 (RB-1) Tugas 3 — orang kedua di atas batas + bukti wajib (keputusan pemilik O5-1, O5-5, O0-1).

Di atas `kontrol.catat_mutasi.batas_nominal` (bawaan Rp1.000.000 per PT) beban dari mutasi menjadi PENGAJUAN di baris
(tanpa kas, tanpa jurnal) sampai disetujui orang lain (`bank_line.approve`). Putus sendiri hanya lewat `dual_control`
(izin `putus_sendiri.catat_mutasi` atau satu-satunya pemegang izin) dan tercatat. Bukti wajib di atas batas (bawaan).
"""
import itertools

import pytest

import config_registry as registry
from pembantu import pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BA, BA2 = "ba_g3e1_t3", "ba_g3e1_t3b"
BASE = "/api/bank-reconciliation/lines"
PDF = b"%PDF-1.4\n% bukti uji\n"
_n = itertools.count(1)


@pytest.fixture(scope="module", autouse=True)
def _folder_lampiran(tmp_path_factory):
    """Bukti ditulis ke folder sementara uji, bukan `backend/uploads` (pola G1-B / PK-24)."""
    from services import storage_service
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("g3e1_lampiran"))
        yield


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    a = await pt_uji("G3E13")
    b = await pt_uji("G3E13B")
    for bid, eid in ((BA, a), (BA2, b)):
        await db.bank_accounts.insert_one({"id": bid, "name": f"BCA {bid}", "account_type": "bank",
                                           "cash_type": "bank", "bank_name": "BCA", "entity_id": eid,
                                           "is_active": True, "status": "active", "opening_balance": 0})
        await resolver.set_value("bank.catat_mutasi_akun_keluar", ["6-2000"], scope_type="entity", scope_id=eid,
                                 actor="uji", reason="uji G3-E1 T3")
    return {"a": a, "b": b, "h": {**kepala_admin, "X-Entity-Id": a}, "hb": {**kepala_admin, "X-Entity-Id": b}}


@pytest.fixture(scope="module")
async def dua_orang(pt, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"cash": ["view"], "bank_line": ["post", "approve"]}, label="Pencatat Mutasi T3")
    u1 = await akun(rid, entitas=(pt["a"],))
    u2 = await akun(rid, entitas=(pt["a"],))
    return {"u1": u1, "u2": u2, "h1": await sesi(u1, entitas=pt["a"]), "h2": await sesi(u2, entitas=pt["a"])}


async def _baris(db, ent, nominal, ba=BA) -> str:
    i = next(_n)
    lid = f"stl_g3e1t3_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": ba, "entity_id": ent, "stmt_date": "2026-11-12", "amount": float(nominal),
        "direction": "out", "description": f"mutasi uji T3 {i}", "counterparty": "", "ref": "",
        "external_id": f"g3e1t3-{i}", "status": "unmatched", "allocations": [], "matched_txn_ids": [],
        "suggestions": [], "match_type": "", "created_at": "2026-11-12T03:00:00+00:00"})
    return lid


async def _kas(db, lid):
    return await db.cash_transactions.find({"ref_type": "bank_statement_line", "ref_id": lid,
                                            "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


async def _line(db, lid):
    return await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})


async def _catat(klien, h, lid, **isi):
    return await klien.post(f"{BASE}/{lid}/catat", headers=h, json=isi)


async def _lampir(klien, h, lid):
    r = await klien.post(f"{BASE}/{lid}/lampiran", headers=h, files={"file": ("nota.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return r.json()


async def test_G3E1_T3_U1_kunci_kontrol_dan_tab(klien, kepala_admin, pt):
    assert registry.require("kontrol.catat_mutasi.min_orang")["default"] == "1"
    assert registry.require("kontrol.catat_mutasi.batas_nominal")["default"] == 1_000_000
    r = await klien.get("/api/kontrol/aturan", headers=kepala_admin, params={"entity_id": pt["a"]})
    baris = {x["aksi"]: x for x in r.json()["rows"]}
    assert baris["catat_mutasi"]["batas_nominal"] == 1_000_000 and baris["catat_mutasi"]["min_orang"] == "1"
    from config_catalog_kontrol import izin_putus
    assert izin_putus("catat_mutasi") == (("bank_line", "approve"),)
    from permissions_config import DEFAULT_PERMISSIONS
    assert "catat_mutasi" in DEFAULT_PERMISSIONS["admin"]["putus_sendiri"]
    assert "approve" in DEFAULT_PERMISSIONS["finance"]["bank_line"]


async def test_G3E1_T3_U2_di_bawah_batas_langsung_di_atas_diajukan(klien, db, pt, dua_orang):
    kecil = await _baris(db, pt["a"], 250_000)
    r = await _catat(klien, dua_orang["h1"], kecil, jenis="biaya", account_code="6-2000")
    assert r.status_code == 200 and r.json()["hasil"] == "dicatat", r.text
    besar = await _baris(db, pt["a"], 3_000_000)
    # bukti wajib di atas batas (bawaan `di_atas_batas`)
    r = await _catat(klien, dua_orang["h1"], besar, jenis="biaya", account_code="6-2000", note="sewa gudang")
    assert r.status_code == 400 and "bukti" in r.json()["detail"].lower(), r.text
    await _lampir(klien, dua_orang["h1"], besar)
    r = await _catat(klien, dua_orang["h1"], besar, jenis="biaya", account_code="6-2000", note="sewa gudang")
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
    assert not await _kas(db, besar)
    ln = await _line(db, besar)
    aj = ln["ajuan_catat"]
    assert ln["status"] == "unmatched" and aj["status"] == "menunggu" and aj["jenis"] == "biaya"
    assert aj["account_code"] == "6-2000" and aj["nominal"] == 3_000_000 and aj["diajukan_oleh_id"] == dua_orang["u1"]["id"]
    assert len(aj["lampiran"]) == 1 and "saga_lock" not in ln
    # kirim ulang sama → pengajuan yang sama; jenis lain selama menunggu → 409
    r = await _catat(klien, dua_orang["h1"], besar, jenis="biaya", account_code="6-2000", note="sewa gudang")
    assert r.status_code == 200 and r.json()["ajuan_catat"]["id"] == aj["id"], r.text
    r = await _catat(klien, dua_orang["h1"], besar, jenis="biaya_bank")
    assert r.status_code == 409 and "menunggu persetujuan" in r.json()["detail"], r.text
    # cocok otomatis tidak menyentuh baris berpengajuan
    from services import bank_recon_service as brs
    await brs.auto_match(BA, None, actor="uji")
    assert (await _line(db, besar))["status"] == "unmatched"


async def test_G3E1_T3_U3_pengaju_tidak_menyetujui_sendiri_orang_lain_boleh(klien, db, pt, dua_orang):
    lid = await _baris(db, pt["a"], 2_500_000)
    await _lampir(klien, dua_orang["h1"], lid)
    assert (await _catat(klien, dua_orang["h1"], lid, jenis="biaya", account_code="6-2000")).json()["hasil"] == "diajukan"
    r = await klien.post(f"{BASE}/{lid}/catat/setujui", headers=dua_orang["h1"])
    assert r.status_code == 403 and "orang lain" in r.json()["detail"], r.text
    assert not await _kas(db, lid)
    r = await klien.post(f"{BASE}/{lid}/catat/setujui", headers=dua_orang["h2"])
    assert r.status_code == 200 and r.json()["hasil"] == "dicatat", r.text
    kas = await _kas(db, lid)
    assert len(kas) == 1 and kas[0]["created_by"] == dua_orang["u1"]["name"] and kas[0]["gl_status"] == "posted"
    ln = await _line(db, lid)
    assert ln["status"] == "matched" and not ln.get("ajuan_catat")
    assert ln["charge"]["disetujui_oleh"] == dua_orang["u2"]["name"]
    assert ln["charge"]["diajukan_oleh"] == dua_orang["u1"]["name"] and len(ln["charge"]["lampiran"]) == 1
    assert ln["ajuan_catat_riwayat"][-1]["status"] == "disetujui"


async def test_G3E1_T3_U4_putus_sendiri_lewat_izin_dan_satu_pemegang(klien, db, pt, dua_orang, monkeypatch):
    # Admin memegang `putus_sendiri.catat_mutasi` (bawaan) → boleh menyetujui pengajuannya sendiri, tercatat di jejak
    lid = await _baris(db, pt["a"], 1_500_000)
    await _lampir(klien, pt["h"], lid)
    assert (await _catat(klien, pt["h"], lid, jenis="biaya_bank")).json()["hasil"] == "diajukan"
    r = await klien.post(f"{BASE}/{lid}/catat/setujui", headers=pt["h"])
    assert r.status_code == 200, r.text
    jejak = await db.approval_matrix_log.find_one({"stage": "catat_mutasi", "doc_id": lid}, {"_id": 0})
    assert jejak and "sendiri" in jejak["outcome"], jejak
    # satu-satunya pemegang izin memutus di PT ini (O0-1) → boleh sendiri
    from services import dual_control
    async def _nol(*a, **k):
        return 0
    monkeypatch.setattr(dual_control, "pemegang_lain", _nol)
    lid2 = await _baris(db, pt["a"], 1_200_000)
    await _lampir(klien, dua_orang["h1"], lid2)
    assert (await _catat(klien, dua_orang["h1"], lid2, jenis="biaya", account_code="6-2000")).json()["hasil"] == "diajukan"
    r = await klien.post(f"{BASE}/{lid2}/catat/setujui", headers=dua_orang["h1"])
    assert r.status_code == 200, r.text
    assert (await _line(db, lid2))["status"] == "matched"
    jejak = await db.approval_matrix_log.find_one({"stage": "catat_mutasi", "doc_id": lid2}, {"_id": 0})
    assert jejak and "satu-satunya pemegang izin" in jejak["outcome"], jejak


async def test_G3E1_T3_U5_tolak_dan_batal_ajuan(klien, db, pt, dua_orang):
    lid = await _baris(db, pt["a"], 1_800_000)
    await _lampir(klien, dua_orang["h1"], lid)
    await _catat(klien, dua_orang["h1"], lid, jenis="biaya", account_code="6-2000")
    r = await klien.post(f"{BASE}/{lid}/catat/tolak", headers=dua_orang["h2"], json={"reason": "x"})
    assert r.status_code == 400, r.text
    r = await klien.post(f"{BASE}/{lid}/catat/tolak", headers=dua_orang["h2"], json={"reason": "akun salah, sewa"})
    assert r.status_code == 200, r.text
    ln = await _line(db, lid)
    assert not ln.get("ajuan_catat") and ln["ajuan_catat_riwayat"][-1]["status"] == "ditolak"
    # boleh diajukan lagi, lalu dibatalkan pengajunya; orang lain tidak bisa membatalkan
    await _catat(klien, dua_orang["h1"], lid, jenis="biaya", account_code="6-2000")
    r = await klien.post(f"{BASE}/{lid}/catat/batal-ajuan", headers=dua_orang["h2"])
    assert r.status_code == 403, r.text
    r = await klien.post(f"{BASE}/{lid}/catat/batal-ajuan", headers=dua_orang["h1"])
    assert r.status_code == 200, r.text
    assert not (await _line(db, lid)).get("ajuan_catat") and not await _kas(db, lid)


async def test_G3E1_T3_U6_setujui_sesudah_baris_dicocokkan_lain(klien, db, pt, dua_orang):
    lid = await _baris(db, pt["a"], 1_600_000)
    await _lampir(klien, dua_orang["h1"], lid)
    await _catat(klien, dua_orang["h1"], lid, jenis="biaya", account_code="6-2000")
    await db.bank_statement_lines.update_one({"id": lid}, {"$set": {"status": "ignored"}})
    r = await klien.post(f"{BASE}/{lid}/catat/setujui", headers=dua_orang["h2"])
    assert r.status_code in (400, 409) and "diabaikan" in r.json()["detail"], r.text
    assert not await _kas(db, lid)


async def test_G3E1_T3_U7_pengaturan_bukti_dan_batas_per_pt(klien, db, pt, dua_orang):
    # bukti `tidak` → di atas batas tanpa lampiran boleh diajukan; `selalu` → di bawah batas pun wajib
    await resolver.set_value("bank.catat_mutasi_lampiran", "tidak", scope_type="entity", scope_id=pt["a"],
                             actor="uji", reason="uji bukti")
    try:
        lid = await _baris(db, pt["a"], 1_400_000)
        r = await _catat(klien, dua_orang["h1"], lid, jenis="biaya", account_code="6-2000")
        assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
        await resolver.set_value("bank.catat_mutasi_lampiran", "selalu", scope_type="entity", scope_id=pt["a"],
                                 actor="uji", reason="uji bukti")
        kecil = await _baris(db, pt["a"], 50_000)
        r = await _catat(klien, dua_orang["h1"], kecil, jenis="biaya_bank")
        assert r.status_code == 400 and "bukti" in r.json()["detail"].lower(), r.text
    finally:
        await resolver.clear_layer("bank.catat_mutasi_lampiran", scope_type="entity", scope_id=pt["a"],
                                   actor="uji", reason="pulihkan")
    # batas PT A diturunkan → PT B tidak ikut
    await resolver.set_value("kontrol.catat_mutasi.batas_nominal", 100_000, scope_type="entity", scope_id=pt["a"],
                             actor="uji", reason="uji batas")
    try:
        la = await _baris(db, pt["a"], 250_000)
        lb = await _baris(db, pt["b"], 250_000, ba=BA2)
        await _lampir(klien, pt["h"], la)
        assert (await _catat(klien, pt["h"], la, jenis="biaya_bank")).json()["hasil"] == "diajukan"
        assert (await _catat(klien, pt["hb"], lb, jenis="biaya_bank")).json()["hasil"] == "dicatat"
    finally:
        await resolver.clear_layer("kontrol.catat_mutasi.batas_nominal", scope_type="entity", scope_id=pt["a"],
                                   actor="uji", reason="pulihkan")


async def test_G3E1_T3_U8_jalur_lama_biaya_bank_ikut_batas(klien, db, pt):
    lid = await _baris(db, pt["a"], 2_000_000)
    r = await klien.post(f"{BASE}/{lid}/book-charge", headers=pt["h"], json={"kind": "charge"})
    assert r.status_code == 400 and "bukti" in r.json()["detail"].lower(), r.text
    await _lampir(klien, pt["h"], lid)
    r = await klien.post(f"{BASE}/{lid}/book-charge", headers=pt["h"], json={"kind": "charge"})
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text


async def test_G3E1_T3_U9_lampiran_unduh_hapus_dan_pilihan(klien, db, pt, dua_orang):
    lid = await _baris(db, pt["a"], 2_200_000)
    att = await _lampir(klien, dua_orang["h1"], lid)
    r = await klien.get(f"{BASE}/{lid}/lampiran/{att['id']}", headers=dua_orang["h2"])
    assert r.status_code == 200 and r.content == PDF
    j = (await klien.get(f"{BASE}/{lid}/catat-pilihan", headers=dua_orang["h1"])).json()
    assert j["batas"]["orang_kedua"] == 1_000_000 and len(j["lampiran"]) == 1
    jn = {x["id"]: x for x in j["jenis"]}
    assert jn["biaya"]["dua_orang"] is True and jn["biaya"]["lampiran_wajib"] is True
    r = await klien.delete(f"{BASE}/{lid}/lampiran/{att['id']}", headers=dua_orang["h1"])
    assert r.status_code == 200, r.text
    assert (await _line(db, lid))["lampiran_catat"] == []


async def test_G3E1_T3_U10_tanpa_izin_setujui_403(klien, db, pt, akun, sesi, peran_tanpa_acuan, dua_orang):
    lid = await _baris(db, pt["a"], 1_300_000)
    await _lampir(klien, dua_orang["h1"], lid)
    await _catat(klien, dua_orang["h1"], lid, jenis="biaya", account_code="6-2000")
    rid = await peran_tanpa_acuan({"cash": ["view"], "bank_line": ["post"]})
    h = await sesi(await akun(rid, entitas=(pt["a"],)), entitas=pt["a"])
    assert (await klien.post(f"{BASE}/{lid}/catat/setujui", headers=h)).status_code == 403
    assert (await klien.post(f"{BASE}/{lid}/catat/tolak", headers=h, json={"reason": "tidak boleh"})).status_code == 403


# ── Perbaikan putaran 1 (I-2 / Minor 9) — pengajuan menunggu mengunci baris dari pencocokan lain ─────────────────────
async def test_G3E1_T3_U11_pengajuan_menunggu_baris_terkunci(klien, db, pt, dua_orang):
    lid = await _baris(db, pt["a"], 1_700_000)
    await _lampir(klien, dua_orang["h1"], lid)
    assert (await _catat(klien, dua_orang["h1"], lid, jenis="biaya", account_code="6-2000")).json()["hasil"] == "diajukan"
    cid = "cash_g3e1t3_lain"
    await db.cash_transactions.insert_one({
        "id": cid, "number": "KAS-T3-LAIN", "entity_id": pt["a"], "account_id": BA, "cash_type": "kas_besar",
        "direction": "out", "amount": 1_700_000.0, "status": "posted", "gl_status": "posted", "txn_date": "2026-11-12",
        "reconciled_amount": 0.0, "category": "uji", "ref_type": "manual", "ref_id": cid,
        "created_at": "2026-11-12T03:00:00+00:00"})
    for url, body in ((f"{BASE}/{lid}/match", {"txn_id": cid}), (f"{BASE}/{lid}/ignore", {"note": ""})):
        r = await klien.post(url, headers=pt["h"], json=body)
        assert r.status_code == 409 and "menunggu persetujuan" in r.json()["detail"], r.text
    assert (await _line(db, lid))["status"] == "unmatched"
    # butir tutup buku `bank_cocok` tetap menghitung baris berpengajuan sebagai belum dicocokkan
    from services import closing_checklist as cc
    n = await db.bank_statement_lines.count_documents({"entity_id": pt["a"], "status": "unmatched"})
    hasil = await cc._bank_cocok(cc.Konteks(entity_id=pt["a"], period_type="month", period_key="2026-11",
                                            start="2026-11-01", end="2026-11-30", today="2026-11-30"))
    assert hasil["value"] == n and n >= 1 and hasil["status"] == "warning", hasil


async def test_G3E1_T3_U12_setujui_baris_yang_sudah_cocok_409(klien, db, pt, dua_orang):
    lid = await _baris(db, pt["a"], 1_650_000)
    await _lampir(klien, dua_orang["h1"], lid)
    await _catat(klien, dua_orang["h1"], lid, jenis="biaya", account_code="6-2000")
    await db.bank_statement_lines.update_one({"id": lid}, {"$set": {"status": "matched", "match_type": "manual"}})
    r = await klien.post(f"{BASE}/{lid}/catat/setujui", headers=dua_orang["h2"])
    assert r.status_code == 409 and "tertaut" in r.json()["detail"], r.text
    assert not await _kas(db, lid)
