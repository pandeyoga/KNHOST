"""G4-C T6 (VB-2, rancangan vendor biaya §5.3–§5.4; keputusan F6, M7 a, O0-1, G2-D potret) — ajukan, setujui, tolak,
batalkan tagihan biaya.

Alur lewat API. Peran uji `R1` = Tanpa Acuan {expense_bill: view, create, update, approve, reject}; akun A (pembuat),
B (pengubah draf), C (orang kedua). Admin (seed) memegang `putus_sendiri.tagihan_biaya` (bawaan G2-C1).
Hitungan tangan:
  * U1 Rp 777.000 (≤ batas bawaan Rp 1.000.000) → diposting pengaju: Dr 6-4100 400.000, Dr 6-4500 300.000,
    Dr 1-1500 77.000 / Cr 2-1120 777.000, bertanggal tanggal tagihan 2026-11-10.
  * U2 Rp 1.000.001 (1 baris 6-4100 Rp 1.000.001, tanpa PPN) → lebih dari batas → menunggu orang kedua.
"""
import pytest

from pembantu import jumlah, nonaktifkan_akun, aktifkan_akun, tutup_periode
from services import config_resolver as resolver

KSC = "ent_ksc"
DUA_BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
             {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]
SEJUTA_LEBIH = [{"description": "Sewa ruang rapat", "expense_account_code": "6-4100", "amount": 1000001}]


def _isi(vid, lines=None, tgl="2026-11-10", ppn=77000, inv=""):
    return {"vendor_id": vid, "supplier_invoice_no": inv, "bill_date": tgl, "lines": lines or DUA_BARIS,
            "tax_mode": "ppn" if ppn else "non_ppn", "ppn_amount": ppn}


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, sesi, peran_tanpa_acuan):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C T6")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Gedung T6"})
    assert r.status_code == 200, r.text
    rid = await peran_tanpa_acuan({"expense_bill": ["view", "create", "update", "approve", "reject"]},
                                  label="Staf Tagihan Biaya T6")
    ua, ub, uc = await akun(rid), await akun(rid), await akun(rid)
    return {"vid": r.json()["id"], "a": await sesi(ua), "b": await sesi(ub), "c": await sesi(uc)}


async def _draf(klien, h, vid, **kw):
    # PP-15 — vendor dan nilai yang sama dipakai beberapa uji: pertanyaan "mungkin sudah dicatat" dijawab tetap.
    r = await klien.post("/api/expense-bills", headers={**h, "X-Tetap-Catat": "1"}, json=_isi(vid, **kw))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _baris(je):
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in je["lines"]}


async def test_G4C_T6_U1_di_bawah_batas_diposting_pengaju(klien, db, siap):
    bid = await _draf(klien, siap["a"], siap["vid"])
    r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=siap["a"])
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "posted" and b["gl_status"] == "posted" and b["kontrol_potret"]["dua_orang"] is False
    je = await db.journal_entries.find_one({"source_type": "vendor_bill", "source_id": bid}, {"_id": 0})
    assert _baris(je) == {("6-4100", 400000, 0), ("6-4500", 300000, 0), ("1-1500", 77000, 0), ("2-1120", 0, 777000)}
    assert je["date"][:10] == "2026-11-10"


async def test_G4C_T6_U2_di_atas_batas_orang_kedua(klien, db, siap):
    bid = await _draf(klien, siap["a"], siap["vid"], lines=SEJUTA_LEBIH, ppn=0)
    r = await klien.patch(f"/api/expense-bills/{bid}", headers=siap["b"], json=_isi(siap["vid"], lines=SEJUTA_LEBIH, ppn=0))
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=siap["a"])
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    potret = r.json()["kontrol_potret"]
    assert potret["dua_orang"] is True and potret["sebab"] == "batas_nominal" and potret["batas_nominal"] == 1000000
    assert await jumlah("journal_entries", {"source_id": bid}) == 0
    # batas dinaikkan SESUDAH diajukan → potret tetap: pembuat & pengubah tetap ditolak
    await resolver.set_value("kontrol.tagihan_biaya.batas_nominal", 5000000, scope_type="entity", scope_id=KSC,
                             reason="uji potret G4-C")
    try:
        for h in (siap["a"], siap["b"]):
            r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=h)
            assert r.status_code == 403 and "harus diputuskan orang lain" in r.text, r.text
        r = await klien.post(f"/api/vendor-bills/{bid}/approve", headers=siap["a"])   # rute umum, aturan sama
        assert r.status_code == 403, r.text
        r = await klien.post(f"/api/vendor-bills/{bid}/approve", headers=siap["c"])
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    finally:
        await resolver.set_value("kontrol.tagihan_biaya.batas_nominal", 1000000, scope_type="entity", scope_id=KSC,
                                 reason="uji potret G4-C selesai")
    je = await db.journal_entries.find_one({"source_type": "vendor_bill", "source_id": bid}, {"_id": 0})
    assert _baris(je) == {("6-4100", 1000001, 0), ("2-1120", 0, 1000001)}


async def test_G4C_T6_M7a_pemegang_putus_sendiri_dan_O01(klien, kepala_admin, db, siap, monkeypatch):
    bid = await _draf(klien, kepala_admin, siap["vid"], lines=SEJUTA_LEBIH, ppn=0)
    r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=kepala_admin)
    assert r.json()["status"] == "pending_approval", r.text
    r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=kepala_admin)   # izin putus sendiri (M7 a)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    # O0-1 — satu-satunya pemegang izin memutus di PT boleh memutus sendiri (mekanisme `dual_control.pemegang_lain`)
    from services import dual_control as dc
    bid2 = await _draf(klien, siap["a"], siap["vid"], lines=SEJUTA_LEBIH, ppn=0, inv="INV-O01")
    assert (await klien.post(f"/api/vendor-bills/{bid2}/submit", headers=siap["a"])).json()["status"] == "pending_approval"

    async def _nol(*a, **k):
        return 0
    monkeypatch.setattr(dc, "pemegang_lain", _nol)
    r = await klien.post(f"/api/expense-bills/{bid2}/approve", headers=siap["a"])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text


async def test_G4C_T6_U6_tolak_kembali_draf_lalu_batal(klien, db, siap):
    bid = await _draf(klien, siap["a"], siap["vid"], lines=SEJUTA_LEBIH, ppn=0, inv="INV-T6-TOLAK")
    await klien.post(f"/api/vendor-bills/{bid}/submit", headers=siap["a"])
    r = await klien.post(f"/api/vendor-bills/{bid}/reject", headers=siap["c"], json={"notes": "nominal salah"})
    assert r.status_code == 200 and r.json()["status"] == "draft" and r.json()["rejection_reason"] == "nominal salah"
    assert "kontrol_potret" not in r.json()
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=siap["a"], json={"notes": "salah vendor"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    assert await jumlah("journal_entries", {"source_id": bid}) == 0


async def test_G4C_T6_U6_batal_terposting_dibalik_dan_sesudah_bayar_ditolak(klien, db, siap):
    bid = await _draf(klien, siap["a"], siap["vid"], inv="INV-T6-BATAL")
    assert (await klien.post(f"/api/vendor-bills/{bid}/submit", headers=siap["a"])).json()["status"] == "posted"
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=siap["a"], json={"notes": "faktur ganda"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    rev = await db.journal_entries.find_one({"source_type": "vendor_bill_reversal", "source_id": bid}, {"_id": 0})
    assert ("2-1120", 777000, 0) in _baris(rev) and ("6-4100", 0, 400000) in _baris(rev)
    bid2 = await _draf(klien, siap["a"], siap["vid"], inv="INV-T6-BAYAR")
    await klien.post(f"/api/vendor-bills/{bid2}/submit", headers=siap["a"])
    await db.vendor_bills.update_one({"id": bid2}, {"$set": {"amount_paid": 100000}})
    r = await klien.post(f"/api/vendor-bills/{bid2}/cancel", headers=siap["a"], json={"notes": "coba batal"})
    assert r.status_code == 400 and "sudah ada pembayaran" in r.text, r.text


async def test_G4C_T6_U7_periode_tertutup_akun_nonaktif_tanpa_tulisan(klien, db, siap):
    bid = await _draf(klien, siap["a"], siap["vid"], tgl="2026-10-15", inv="INV-T6-OKT")
    c = await tutup_periode(KSC, "2026-10")
    try:
        r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=siap["a"])
        assert r.status_code == 409, r.text
    finally:
        await db.period_closings.delete_one({"id": c["id"]})
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "draft" and "kontrol_potret" not in b
    await nonaktifkan_akun(KSC, "2-1120")
    try:
        r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=siap["a"])
        assert r.status_code == 409 and "belum bisa dibukukan" in r.text, r.text
    finally:
        await aktifkan_akun(KSC, "2-1120")
    assert (await db.vendor_bills.find_one({"id": bid}))["status"] == "draft"
    assert await jumlah("journal_entries", {"source_id": bid}) == 0


async def test_G4C_T6_U7_jurnal_dipaksa_gagal_diulang_satu_jurnal(klien, kepala_admin, db, siap, paksa_jurnal_gagal):
    bid = await _draf(klien, siap["a"], siap["vid"], inv="INV-T6-GAGAL")
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="vendor_bill"):
        r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=siap["a"])
    assert r.status_code == 200 and r.json()["status"] == "posted" and r.json()["gl_status"] == "failed", r.text
    assert await jumlah("journal_entries", {"source_type": "vendor_bill", "source_id": bid}) == 0
    r = await klien.post(f"/api/finance/posting-failures/vendor_bill/{bid}/retry", headers=kepala_admin)
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/finance/posting-failures/vendor_bill/{bid}/retry", headers=kepala_admin)
    assert r.status_code == 404   # sudah terposting
    assert await jumlah("journal_entries", {"source_type": "vendor_bill", "source_id": bid, "status": {"$ne": "void"}}) == 1


async def test_G4C_T6_U8_lampiran_wajib(klien, db, siap):
    await resolver.set_value("tagihan_biaya.wajib_lampiran", True, scope_type="entity", scope_id=KSC, reason="uji G4-C")
    try:
        bid = await _draf(klien, siap["a"], siap["vid"], inv="INV-T6-LAMP")
        r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=siap["a"])
        assert r.status_code == 409 and "wajib berlampiran" in r.text, r.text
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
        await klien.post(f"/api/vendor-bills/{bid}/attachments", headers=siap["a"], files={"file": ("n.png", png, "image/png")})
        r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=siap["a"])
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    finally:
        await resolver.set_value("tagihan_biaya.wajib_lampiran", False, scope_type="entity", scope_id=KSC,
                                 reason="uji G4-C selesai")


async def test_G4C_T6_U10_anggaran_per_akun_baris(db):
    from services import budget_service as bs
    t = await bs.bill_budget_targets({"bill_type": "expense", "po_id": "", "entity_id": KSC, "items": [
        {"expense_account_code": "6-4100", "line_total": 400000}, {"expense_account_code": "6-4500", "line_total": 300000},
        {"expense_account_code": "6-4100", "line_total": 50000}]})
    assert sorted((x["key"], x["amount"]) for x in t) == [("6-4100", 450000), ("6-4500", 300000)]


async def test_G4C_T6_tiga_peran_baku_memutus(klien, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong, siap):
    h0 = await sesi(await akun(await peran_manajer_kosong()))
    bid = await _draf(klien, siap["a"], siap["vid"], lines=SEJUTA_LEBIH, ppn=0, inv="INV-T6-PERAN")
    await klien.post(f"/api/vendor-bills/{bid}/submit", headers=siap["a"])
    for p in ("approve", "reject"):
        assert (await klien.post(f"/api/vendor-bills/{bid}/{p}", headers=h0, json={"notes": "x" * 6})).status_code == 403
    tanpa_putus = await sesi(await akun(await peran_tanpa_acuan({"expense_bill": ["view"]}, label="Lihat Biaya T6")))
    assert (await klien.post(f"/api/expense-bills/{bid}/approve", headers=tanpa_putus)).status_code == 403
    hmd = await sesi(await akun("md"))   # uji preset
    assert (await klien.post(f"/api/vendor-bills/{bid}/approve", headers=hmd)).status_code == 403
