"""BSK-T1 — fondasi nilai BS: pembagian nilai hasil makloon, pengaturan, akun beban penurunan mutu, dan pintu turun mutu
tahan-gagal `bs_nilai.turunkan_nilai` (spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.2, §6.4, §7.2,
§10, §11; standar posting `docs/blueprint/02_STANDAR.md` §1).

Roll fixture lewat `pembantu_bsk.roll` (disisipkan langsung, PT seed `ent_ksc` / `ent_kanda`). "Hari ini" uji =
`pembantu_bsk.HARI` (2026-12-15) disuntik lewat `hari_ini`; nilai bertanggal uji berlaku sejak `SEJAK` (sebelum HARI).
Angka harapan dihitung tangan di komentar tiap uji.

U5/U6 memakai fixture `paksa_jurnal_gagal`: "periode" menutup bulan HARI untuk ent_ksc; "akun" menonaktifkan 5-9600 untuk
ent_ksc. Fixture itu tidak bisa memilih SAAT galat, jadi U6 masuk ke konteks "akun" dari dalam pembungkus
`gl_service.preflight_entry` sesudah pemeriksaan aslinya lolos (= akun mati di antara PERIKSA dan JURNAL).
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from pembantu import AKTOR_UJI
from pembantu_bsk import HARI, PERIODE, roll, uid

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
K_NOL, K_PCT = "inventory.bs_makloon_nilai_nol", "inventory.bs_nilai_sisa_pct"
SEJAK = "2026-12-01T00:00:00+07:00"
PANEL = "/api/finance/posting-failures"


def _ref(n: str) -> dict:
    return {"type": "uji_bsk1", "id": uid(n), "number": f"UJI-BSK1-{n.upper()}"}


async def _turun(rids, *, sumber="manual", ref=None, ketat=True, pct=None):
    from services import bs_nilai
    return await bs_nilai.turunkan_nilai(rids, sumber=sumber, ref=ref or _ref("x"), actor=AKTOR_UJI,
                                         alasan="uji BSK1", pct=pct, ketat=ketat, hari_ini=HARI)


async def _jurnal(db, did: str) -> list:
    return await db.journal_entries.find({"source_type": "bs_penurunan_mutu", "source_id": did,
                                          "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


def _baris(je) -> set:
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in je["lines"]}


async def _roll(db, rid: str) -> dict:
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _pct_ksc(nilai: float) -> None:
    from services import config_resolver as resolver
    await resolver.set_value(K_PCT, nilai, scope_type="entity", scope_id=KSC, effective_from=SEJAK,
                             reason="uji BSK1 nilai sisa per PT", actor="uji")


# ═══ U1 — pembagian nilai hasil (fungsi murni) ═══════════════════════════════════════════════════════════════════════
async def test_BSK1_U1_bagi_nilai_hasil():
    from services.bs_nilai import bagi_nilai_hasil

    def a(n):
        return {"length": n, "grade": "A"}

    def bs(n):
        return {"length": n, "grade": "BS"}

    # nol_bs: penanggung 60 + 40 = 100 yd → 1.000.000 / 100 = 10.000; terakhir (1.000.000 − 600.000) / 40 = 10.000;
    # roll BS 0.
    h = bagi_nilai_hasil([a(60), a(40), bs(20)], 1_000_000, nol_bs=True)
    assert h == {"unit_costs": [10000.0, 10000.0, 0.0], "bs_nol": [False, False, True], "basis": 100.0,
                 "unit_cost": 10000.0}
    # Cara lama: basis 120 → uc round(1.000.000 / 120, 4) = 8.333,3333; 60 × uc = 499.999,998 → 500.000,00;
    # 40 × uc = 333.333,332 → 333.333,33; terakhir (BS 20) = (1.000.000 − 833.333,33) / 20 = 8.333,3335 → 166.666,67.
    h = bagi_nilai_hasil([a(60), a(40), bs(20)], 1_000_000, nol_bs=False)
    assert (h["unit_cost"], h["basis"], h["bs_nol"]) == (8333.3333, 120.0, [False, False, False])
    assert h["unit_costs"] == [8333.3333, 8333.3333, 8333.3335]
    assert round(sum(round(n * u, 2) for n, u in zip((60, 40, 20), h["unit_costs"])), 2) == 1_000_000.00
    # 33,33 + 33,33 + 33,34 = 100 yd; 100.000 / 100 = 1.000 → Σ sen = 3.333.000 + 3.333.000 + 3.334.000 = 10.000.000.
    h = bagi_nilai_hasil([a(33.33), a(33.33), a(33.34)], 100_000, nol_bs=True)
    assert h["basis"] == 100.0
    assert sum(round(round(n * u, 2) * 100) for n, u in zip((33.33, 33.33, 33.34), h["unit_costs"])) == 10_000_000
    # Semua roll BS → tidak ada kain bagus penampung: cara lama, semua menanggung, tidak ada yang nol.
    h = bagi_nilai_hasil([bs(10), bs(20)], 300_000, nol_bs=True)
    assert h == {"unit_costs": [10000.0, 10000.0], "bs_nol": [False, False], "basis": 30.0, "unit_cost": 10000.0}


# ═══ U2 — turun ke BS, persen bawaan 0 ═══════════════════════════════════════════════════════════════════════════════
async def test_BSK1_U2_turun_pct0(db):
    from services import bs_nilai
    r = await roll(db, KSC, "BS", 100, 20_000.0)
    ref = _ref("u2")
    # Nilai buku 100 × 20.000 = 2.000.000; persen bawaan 0 → sesudah 0, selisih 2.000.000.
    docs = await _turun([r["id"]], ref=ref)
    assert len(docs) == 1
    d = docs[0]
    assert d["id"] == d["kunci"] == bs_nilai.id_penurunan(r["id"], "manual", ref["id"])
    assert (d["nilai_sebelum"], d["pct"], d["nilai_sesudah"], d["selisih"]) == (2_000_000.0, 0.0, 0.0, 2_000_000.0)
    assert (d["status"], d["gl_status"], d["entity_id"], d["roll_no"], d["qty"]) == (
        "done", "posted", KSC, r["roll_no"], 100.0)
    js = await _jurnal(db, d["id"])
    assert len(js) == 1 and js[0]["date"] == HARI and js[0]["entity_id"] == KSC
    assert _baris(js[0]) == {("5-9600", 2_000_000.0, 0.0), ("1-1300", 0.0, 2_000_000.0)}
    assert d["journal_entry_id"] == js[0]["id"]
    rr = await _roll(db, r["id"])
    assert (rr["unit_cost"], rr["base_unit_cost"]) == (0.0, 0.0)
    assert (rr["bs_nilai"]["alasan"], rr["bs_nilai"]["doc_id"], rr["bs_nilai"]["ref"]["id"]) == (
        "turun_mutu", d["id"], ref["id"])
    hist = await db.roll_cost_history.find({"roll_id": r["id"]}, {"_id": 0}).to_list(10)
    assert len(hist) == 1 and (hist[0]["delta_value"], hist[0]["ref_id"]) == (-2_000_000.0, d["id"])
    assert (hist[0]["reason"], hist[0]["reason_label"]) == ("bs_turun_mutu", "Turun mutu ke BS")


# ═══ U3 — persen sisa per PT ══════════════════════════════════════════════════════════════════════════════════════════
async def test_BSK1_U3_pct_per_pt(db):
    from services import bs_nilai
    await _pct_ksc(30.0)
    try:
        assert await bs_nilai.nilai_sisa_pct(KSC, HARI) == 30.0
        assert await bs_nilai.nilai_sisa_pct(KANDA, HARI) == 0.0
        r1 = await roll(db, KSC, "BS", 100, 20_000.0)
        r2 = await roll(db, KANDA, "BS", 100, 20_000.0)
        d1, d2 = await _turun([r1["id"], r2["id"]], ref=_ref("u3"))
        # ent_ksc 30 %: 2.000.000 × 30 % = 600.000 → uc 600.000 / 100 = 6.000; selisih 1.400.000.
        assert (d1["roll_id"], d1["pct"], d1["nilai_sesudah"], d1["selisih"]) == (r1["id"], 30.0, 600_000.0, 1_400_000.0)
        rr1 = await _roll(db, r1["id"])
        assert (rr1["unit_cost"], rr1["base_unit_cost"]) == (6000.0, 6000.0)
        assert _baris((await _jurnal(db, d1["id"]))[0]) == {("5-9600", 1_400_000.0, 0.0), ("1-1300", 0.0, 1_400_000.0)}
        # ent_kanda tanpa nilai PT → bawaan 0 → selisih penuh 2.000.000, dibukukan di PT roll.
        assert (d2["roll_id"], d2["entity_id"], d2["pct"], d2["selisih"]) == (r2["id"], KANDA, 0.0, 2_000_000.0)
        j2 = await _jurnal(db, d2["id"])
        assert len(j2) == 1 and j2[0]["entity_id"] == KANDA
        assert (await _roll(db, r2["id"]))["unit_cost"] == 0.0
    finally:
        await _pct_ksc(0.0)
    assert await bs_nilai.nilai_sisa_pct(KSC, HARI) == 0.0


# ═══ U4 — kirim ulang dengan kejadian yang sama ═══════════════════════════════════════════════════════════════════════
async def test_BSK1_U4_ulang_idempoten(db):
    r = await roll(db, KSC, "BS", 50, 10_000.0)   # nilai 500.000
    ref = _ref("u4")
    a = await _turun([r["id"]], ref=ref)
    b = await _turun([r["id"]], ref=ref)
    assert [x["id"] for x in a] == [x["id"] for x in b] and b[0]["status"] == "done"
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": r["id"]}) == 1
    js = await _jurnal(db, a[0]["id"])
    assert len(js) == 1 and _baris(js[0]) == {("5-9600", 500_000.0, 0.0), ("1-1300", 0.0, 500_000.0)}
    assert await db.roll_cost_history.count_documents({"roll_id": r["id"]}) == 1
    # Kejadian lain atas roll yang sudah bernilai 0 → tidak ada yang diturunkan, tanpa dokumen.
    assert await _turun([r["id"]], ref=_ref("u4b")) == []
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": r["id"]}) == 1
    info = await db.bs_penurunan_nilai.index_information()
    assert "uq_bpn_id" in info and "ix_bpn_status" in info


# ═══ U5 — periode tertutup: mode ketat menolak, mode kait mencatat gagal, ulang sesudah dibuka ════════════════════════
async def test_BSK1_U5_periode_tertutup(db, klien, kepala_admin, paksa_jurnal_gagal):
    r = await roll(db, KSC, "BS", 100, 20_000.0)   # nilai 2.000.000
    async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=PERIODE):
        with pytest.raises(HTTPException) as ei:
            await _turun([r["id"]], ref=_ref("u5k"))
        assert ei.value.status_code == 409 and ei.value.detail["code"] == "PERIODE_ATAU_AKUN"
        assert "DITUTUP" in ei.value.detail["message"]
        assert await db.bs_penurunan_nilai.count_documents({"roll_id": r["id"]}) == 0
        assert (await _roll(db, r["id"]))["unit_cost"] == 20_000.0
        ref_l = _ref("u5l")
        (d,) = await _turun([r["id"]], sumber="grade", ref=ref_l, ketat=False)
        assert (d["status"], d["gl_status"], d["selisih"]) == ("pending", "failed", 2_000_000.0)
        assert "DITUTUP" in d["gl_error"] and d["gl_failed_at"]
        # Kejadian yang sama dikirim ulang lewat mode ketat selagi tertutup → 409 berkode, dokumen tetap satu & gagal.
        with pytest.raises(HTTPException) as ei:
            await _turun([r["id"]], sumber="grade", ref=ref_l)
        assert ei.value.status_code == 409 and ei.value.detail["code"] == "PERIODE_ATAU_AKUN"
        assert "DITUTUP" in ei.value.detail["message"]
        assert await db.bs_penurunan_nilai.count_documents({"roll_id": r["id"], "gl_status": "failed"}) == 1
        assert (await _roll(db, r["id"]))["unit_cost"] == 20_000.0 and await _jurnal(db, d["id"]) == []
        p = await klien.get(PANEL, headers=kepala_admin, params={"kind": "bs_penurunan_nilai"})
        assert p.status_code == 200, p.text
        baris = next(x for x in p.json()["items"] if x["id"] == d["id"])
        assert (baris["number"], baris["amount"], baris["kind_label"]) == (r["roll_no"], 2_000_000.0,
                                                                           "Penurunan nilai BS")
        # Masih tertutup → ulang tetap gagal (409), roll tetap utuh.
        u = await klien.post(f"{PANEL}/bs_penurunan_nilai/{d['id']}/retry", headers=kepala_admin)
        assert u.status_code == 409, u.text
        assert (await _roll(db, r["id"]))["unit_cost"] == 20_000.0
    # Periode dibuka (fixture keluar) → ulang lewat panel: roll turun, satu jurnal.
    u = await klien.post(f"{PANEL}/bs_penurunan_nilai/{d['id']}/retry", headers=kepala_admin)
    assert u.status_code == 200, u.text
    assert u.json()["gl_status"] == "posted"
    assert (await _roll(db, r["id"]))["unit_cost"] == 0.0
    js = await _jurnal(db, d["id"])
    assert len(js) == 1 and js[0]["date"] == HARI
    assert _baris(js[0]) == {("5-9600", 2_000_000.0, 0.0), ("1-1300", 0.0, 2_000_000.0)}
    assert (await db.bs_penurunan_nilai.find_one({"id": d["id"]}))["status"] == "done"
    u = await klien.post(f"{PANEL}/bs_penurunan_nilai/{d['id']}/retry", headers=kepala_admin)
    assert u.status_code == 404   # tidak ada lagi yang gagal
    assert len(await _jurnal(db, d["id"])) == 1


# ═══ U6 — jurnal gagal SESUDAH efek: roll sudah turun, ulang = satu jurnal ═══════════════════════════════════════════
async def test_BSK1_U6_jurnal_gagal_sesudah_efek(db, klien, kepala_admin, paksa_jurnal_gagal, monkeypatch):
    from services import gl_service as gl
    r = await roll(db, KSC, "BS", 80, 25_000.0)   # nilai 80 × 25.000 = 2.000.000
    akun_mati = paksa_jurnal_gagal("akun", entity_id=KSC, kode_akun="5-9600")
    asli, masuk = gl.preflight_entry, []

    async def _periksa_lalu_matikan(**kw):
        await asli(**kw)                       # PERIKSA lolos: 5-9600 masih aktif
        if not masuk:
            masuk.append(await akun_mati.__aenter__())   # sesudah PERIKSA: akun beban dimatikan untuk ent_ksc

    monkeypatch.setattr(gl, "preflight_entry", _periksa_lalu_matikan)
    try:
        (d,) = await _turun([r["id"]], ref=_ref("u6"))
    finally:
        monkeypatch.setattr(gl, "preflight_entry", asli)
        if masuk:
            await akun_mati.__aexit__(None, None, None)
    assert masuk, "pembungkus PERIKSA tidak terpanggil"
    assert (d["status"], d["gl_status"]) == ("pending", "failed") and "5-9600" in d["gl_error"]
    assert (await _roll(db, r["id"]))["unit_cost"] == 0.0          # EFEK sudah terjadi
    assert await db.roll_cost_history.count_documents({"roll_id": r["id"]}) == 1
    assert await _jurnal(db, d["id"]) == []
    u = await klien.post(f"{PANEL}/bs_penurunan_nilai/{d['id']}/retry", headers=kepala_admin)
    assert u.status_code == 200 and u.json()["gl_status"] == "posted", u.text
    js = await _jurnal(db, d["id"])
    assert len(js) == 1 and _baris(js[0]) == {("5-9600", 2_000_000.0, 0.0), ("1-1300", 0.0, 2_000_000.0)}
    assert await db.roll_cost_history.count_documents({"roll_id": r["id"]}) == 1   # EFEK tidak diulang


# ═══ U7 — akun beban lewat Pemetaan Akun per PT ══════════════════════════════════════════════════════════════════════
async def test_BSK1_U7_pemetaan_akun(db):
    from core_utils import now_iso
    from services import gl_mapping_service as glm
    if not await db.gl_accounts.find_one({"code": "5-9700"}):
        await db.gl_accounts.insert_one({
            "id": uid("gla"), "code": "5-9700", "name": "Uji beban penurunan mutu PT", "type": "expense",
            "normal_balance": "debit", "parent_code": "5-0000", "is_postable": True, "is_active": True,
            "entity_id": None, "created_at": now_iso()})
    await glm.set_mapping("persediaan.penurunan_mutu", KSC, "5-9700", "uji BSK1 U7 pemetaan", AKTOR_UJI)
    try:
        r = await roll(db, KSC, "BS", 10, 30_000.0)   # nilai 300.000
        (d,) = await _turun([r["id"]], ref=_ref("u7"))
        (je,) = await _jurnal(db, d["id"])
        debit = [(ln["account_code"], ln["debit"], ln.get("mapping_key")) for ln in je["lines"] if ln["debit"] > 0]
        assert debit == [("5-9700", 300_000.0, "persediaan.penurunan_mutu")]
    finally:
        await glm.reset_mapping("persediaan.penurunan_mutu", KSC, "uji BSK1 U7 lepas pemetaan", AKTOR_UJI)


# ═══ U8 — laporan roll berbiaya 0 tidak memuat BS yang sengaja bernilai 0 ═════════════════════════════════════════════
async def test_BSK1_U8_laporan_roll_biaya_nol(db):
    from services import gl_service as gl
    from services.bs_nilai import penanda_bs
    biasa = await roll(db, KSC, "A", 30, 0.0, roll_no="BSK1U8-BIASA")
    bs = await roll(db, KSC, "BS", 30, 0.0, roll_no="BSK1U8-BS", bs_nilai=penanda_bs("makloon", doc_id="x"))
    hasil = await gl.zero_cost_rolls([KSC], q="BSK1U8", page_size=200)
    ids = [x["roll_id"] for x in hasil["in_stock"]["items"]]
    assert ids == [biasa["id"]] and bs["id"] not in ids and hasil["in_stock"]["total"] == 1
    # Saringan "Masih bernilai" (§6.2): grade BS bernilai (lewat `unit_cost` atau `base_unit_cost`) tanpa penanda,
    # bukan klaim pemasok. Roll BS bertanda (nilai 0), roll biasa grade A, dan roll klaim tidak termasuk.
    from services.bs_nilai import saringan_bs_bernilai
    bernilai = await roll(db, KSC, "BS", 5, 1_000.0, roll_no="BSK1U8-BERNILAI")
    dasar = await roll(db, KSC, "BS", 5, None, roll_no="BSK1U8-DASAR", base_unit_cost=1_000.0)
    await roll(db, KSC, "BS", 5, 1_000.0, roll_no="BSK1U8-KLAIM", bs_po={"keputusan": "klaim"})
    q = {"$and": [saringan_bs_bernilai([KSC]), {"roll_no": {"$regex": "^BSK1U8-"}}]}
    assert {x["id"] async for x in db.inventory_rolls.find(q, {"_id": 0, "id": 1})} == {bernilai["id"], dasar["id"]}


# ═══ U9 — dua kunci pengaturan ═══════════════════════════════════════════════════════════════════════════════════════
async def test_BSK1_U9_pengaturan(klien, kepala_admin, akun, sesi, peran_tanpa_acuan):
    import config_registry as registry
    from services import bs_nilai
    from services import config_resolver as resolver
    assert (bs_nilai.K_MAKLOON_NOL, bs_nilai.K_SISA_PCT) == (K_NOL, K_PCT)
    nol, pct = registry.require(K_NOL), registry.require(K_PCT)
    for e in (nol, pct):
        assert (e["group"], e["section"], e["permission"], e["scopes"]) == (
            "stok", "bs", ["accounting", "manage"], ["global", "entity"])
        assert (e["bertanggal"], e["risk"], e["requires_reason"], e["status"]) == (True, "high", True, "active")
        assert registry.eksplisit(e["key"]) == frozenset({"permission", "scopes", "bertanggal"})
    assert (nol["type"], nol["default"], nol["label"]) == ("bool", True, "Roll BS hasil makloon dinilai nol")
    assert (pct["type"], pct["default"], pct["min"], pct["max"], pct["unit"], pct["label"]) == (
        "pct", 0, 0, 100, "%", "Nilai roll sesudah turun ke BS (%)")
    assert nol["consumers"] == ["services/bs_nilai.py:makloon_nilai_nol"]
    assert pct["consumers"] == ["services/bs_nilai.py:nilai_sisa_pct"]
    assert "0 = " in pct["help"]
    assert await bs_nilai.makloon_nilai_nol(KSC, HARI) is True
    await resolver.set_value(K_NOL, False, scope_type="entity", scope_id=KSC, effective_from=SEJAK,
                             reason="uji BSK1 U9 nilai PT", actor="uji")
    try:
        assert await bs_nilai.makloon_nilai_nol(KSC, HARI) is False
        assert await bs_nilai.makloon_nilai_nol(KANDA, HARI) is True        # PT lain tidak ikut
        assert await bs_nilai.makloon_nilai_nol(KSC, "2026-11-30") is True  # bertanggal: sebelum berlaku = bawaan
    finally:
        await resolver.set_value(K_NOL, True, scope_type="entity", scope_id=KSC, effective_from=SEJAK,
                                 reason="pulihkan uji BSK1 U9", actor="uji")
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [
        {"key": K_PCT, "value": 120, "scope_type": "entity", "scope_id": KSC, "reason": "uji BSK1 U9 di luar batas"}]})
    assert r.status_code == 400, r.text
    assert await bs_nilai.nilai_sisa_pct(KSC, HARI) == 0.0
    # Izin pengubah = `accounting.manage` (bukan `settings.manage`): pemegangnya boleh, pemegang lihat saja ditolak.
    def isi(v):
        return {"items": [{"key": K_PCT, "value": v, "scope_type": "entity", "scope_id": KSC,
                           "reason": "uji BSK1 U9 izin"}]}
    h_lihat = await sesi(await akun(await peran_tanpa_acuan({"accounting": ["view"], "settings": ["view"]})))
    assert (await klien.put("/api/config/values", headers=h_lihat, json=isi(25))).status_code == 403
    h_kelola = await sesi(await akun(await peran_tanpa_acuan({"accounting": ["view", "manage"]})))
    for v in (25, 0):   # berlaku sejak sekarang (sesudah HARI) lalu dipulihkan ke 0
        r = await klien.put("/api/config/values", headers=h_kelola, json=isi(v))
        assert r.status_code == 200, r.text


# ═══ U10 — akun templat & kebutuhan pemetaan ═════════════════════════════════════════════════════════════════════════
async def test_BSK1_U10_akun_templat(db):
    from services import gl_mapping_registry as reg
    from services import gl_service as gl
    await db.gl_accounts.delete_many({"code": "5-9600", "entity_id": None})
    assert await gl.seed_default_coa() == 1
    a = await db.gl_accounts.find_one({"code": "5-9600", "entity_id": None}, {"_id": 0})
    assert (a["name"], a["type"], a["parent_code"], a["is_postable"], a["is_active"]) == (
        "Beban Penurunan Mutu Persediaan", "expense", "5-0000", True, True)
    assert await gl.seed_default_coa() == 0
    e = reg.require("persediaan.penurunan_mutu")
    assert (e["default"], e["remap"], e["control"], e["allowed_types"]) == ("5-9600", False, "", ["expense"])


# ═══ U11 — PERIKSA roll: bukan BS, bernilai 0, sudah habis ═══════════════════════════════════════════════════════════
async def test_BSK1_U11_periksa_roll(db):
    a = await roll(db, KSC, "A", 10, 10_000.0)   # nilai 100.000
    with pytest.raises(HTTPException) as ei:
        await _turun([a["id"]], ref=_ref("u11a"))
    assert ei.value.status_code == 409
    assert ei.value.detail == {"code": "BUKAN_BS", "message": f"{a['roll_no']} bukan barang BS — turunkan ke BS dulu."}
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": a["id"]}) == 0
    assert await _turun([a["id"]], ref=_ref("u11b"), ketat=False) == []   # kait: dilewati (jaring "Masih bernilai")
    # Sumber `kiloan` (roll jadi karung) tidak menuntut grade BS: 10 × 10.000 = 100.000 diturunkan ke 0.
    (d,) = await _turun([a["id"]], sumber="kiloan", ref=_ref("u11c"))
    assert (d["sumber"], d["selisih"], d["gl_status"]) == ("kiloan", 100_000.0, "posted")
    nol = await roll(db, KSC, "BS", 10, 0.0)
    assert await _turun([nol["id"]], ref=_ref("u11d")) == []   # sudah bernilai 0 → tanpa dokumen
    habis = await roll(db, KSC, "BS", 10, 10_000.0, status="consumed", length_remaining=0)
    with pytest.raises(HTTPException) as ei:
        await _turun([habis["id"]], ref=_ref("u11e"))
    assert ei.value.status_code == 409 and ei.value.detail["code"] == "BARANG_BERUBAH"
    assert ei.value.detail["message"] == f"{habis['roll_no']} sudah berubah (dijual, dipindah, atau diproses) — muat ulang."
    assert await _turun([habis["id"]], ref=_ref("u11f"), ketat=False) == []
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": {"$in": [nol["id"], habis["id"]]}}) == 0
    # Akses PT roll: aktor gudang yang hanya ditugaskan di ent_ksc → roll ent_kanda "tidak ditemukan" (ketat 404, kait
    # dilewati); dokumen kejadian yang sudah ada di PT lain juga tidak dikembalikan.
    from services import bs_nilai
    gudang_ksc = {"id": "usr_bsk1_gudang", "name": "Uji Gudang KSC", "role": "warehouse", "home_entity_id": KSC,
                  "allowed_entity_ids": [KSC]}
    lain = await roll(db, KANDA, "BS", 10, 10_000.0)
    ref_g = _ref("u11g")
    with pytest.raises(HTTPException) as ei:
        await bs_nilai.turunkan_nilai([lain["id"]], sumber="manual", ref=ref_g, actor=gudang_ksc, hari_ini=HARI)
    assert ei.value.status_code == 404
    assert ei.value.detail == {"code": "ROLL_TIDAK_DITEMUKAN", "message": "Roll tidak ditemukan."}
    assert await bs_nilai.turunkan_nilai([lain["id"]], sumber="grade", ref=_ref("u11h"), actor=gudang_ksc,
                                         ketat=False, hari_ini=HARI) == []
    assert (await _roll(db, lain["id"]))["unit_cost"] == 10_000.0
    # Kejadian yang sama dicatat aktor berhak, lalu dikirim ulang aktor tanpa akses → tetap 404 (dokumen tidak bocor).
    (d,) = await _turun([lain["id"]], ref=ref_g)
    assert d["entity_id"] == KANDA
    with pytest.raises(HTTPException) as ei:
        await bs_nilai.turunkan_nilai([lain["id"]], sumber="manual", ref=ref_g, actor=gudang_ksc, hari_ini=HARI)
    assert ei.value.status_code == 404
    assert ei.value.detail == {"code": "ROLL_TIDAK_DITEMUKAN", "message": "Roll tidak ditemukan."}


# ═══ U12 — ulang Posting Gagal tidak menurunkan dua kali (temuan review: penanda kejadian lain) ═══════════════════════
async def test_BSK1_U12_ulang_tidak_menurunkan_dua_kali(db, klien, kepala_admin, paksa_jurnal_gagal):
    from services import bs_nilai
    await _pct_ksc(30.0)
    try:
        r = await roll(db, KSC, "BS", 100, 20_000.0)   # nilai 2.000.000
        # (1) Jalur kait saat periode tertutup → dokumen A gagal, roll utuh tanpa penanda (tampil "Masih bernilai").
        async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=PERIODE):
            (a,) = await _turun([r["id"]], sumber="grade", ref=_ref("u12a"), ketat=False)
        assert a["gl_status"] == "failed" and "bs_nilai" not in await _roll(db, r["id"])
        # (2) Finance menurunkan manual: 2.000.000 × 30 % = 600.000 → uc 6.000; selisih 1.400.000 (dokumen B).
        (b,) = await _turun([r["id"]], ref=_ref("u12b"))
        assert (b["selisih"], b["gl_status"]) == (1_400_000.0, "posted")
        # (3) Ulang A di Posting Gagal: roll sudah bertanda B → A ditutup tanpa jurnal. Nilai tetap 6.000 (30 %), bukan
        #     6.000 × 30 % = 1.800 (9 %) dengan jurnal kedua 420.000.
        u = await klien.post(f"{PANEL}/bs_penurunan_nilai/{a['id']}/retry", headers=kepala_admin)
        assert u.status_code == 200 and u.json()["gl_status"] == "not_required", u.text
        da = await db.bs_penurunan_nilai.find_one({"id": a["id"]}, {"_id": 0})
        assert (da["status"], da["selisih"], da["catatan"]) == ("done", 0.0, bs_nilai.CATATAN_TANPA_TURUN)
        rr = await _roll(db, r["id"])
        assert (rr["unit_cost"], rr["bs_nilai"]["doc_id"]) == (6000.0, b["id"])
        assert await _jurnal(db, a["id"]) == [] and len(await _jurnal(db, b["id"])) == 1
        assert await db.roll_cost_history.count_documents({"roll_id": r["id"]}) == 1
        # PERIKSA dengan aturan yang sama: roll bertanda bukan calon penurunan BS lagi — kejadian baru dilewati tanpa
        # dokumen (ketat dan kait) …
        assert await _turun([r["id"]], ref=_ref("u12c")) == []
        assert await _turun([r["id"]], sumber="qc", ref=_ref("u12d"), ketat=False) == []
        # … kecuali roll jadi karung (`kiloan`, ke 0): sisa nilai 100 × 6.000 = 600.000 diturunkan habis, sekali.
        (k,) = await _turun([r["id"]], sumber="kiloan", ref=_ref("u12e"), pct=0)
        assert (k["nilai_sebelum"], k["selisih"], k["gl_status"]) == (600_000.0, 600_000.0, "posted")
        assert (await _roll(db, r["id"]))["unit_cost"] == 0.0
        assert await db.bs_penurunan_nilai.count_documents({"roll_id": r["id"]}) == 3   # A (ditutup), B, karung
    finally:
        await _pct_ksc(0.0)
