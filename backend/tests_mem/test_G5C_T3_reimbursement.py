"""G5-C (KK-1, O7-5) Tugas 3 — klaim reimbursement karyawan tanpa uang muka: klaim → setujui berjurnal → bayar Finance.

Kontrak posting `02` §1: PERIKSA tanpa tulisan → NIAT (`diajukan → disetujui`, `gl_status` pending) → JURNAL lewat pintu
tahan-gagal (`post_reimbursement_claim`) → hutang terbuka. Bayar: klaim hutang → kas satu pintu (id tetap dari rujukan
klaim) → hutang dibayar. PT uji `ent_uji_g5c3`.

Hitungan tangan (U2/U3): klaim Andi = bensin Rp 150.000 (transportasi, 6-4600) + materai Rp 50.000 (ATK, 6-4100) =
Rp 200.000 → jurnal pengakuan Dr 6-4600 150.000 + Dr 6-4100 50.000 / Cr 2-1650 200.000; bayar dari rekening bank →
Dr 2-1650 200.000 / Cr 1-1100 200.000 → saldo hutang reimburse klaim = 0.
"""
import itertools

import pytest

from pembantu import aktifkan_akun, nonaktifkan_akun, tutup_periode
from services import config_resolver as resolver
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
BASE = "/api/kas-kecil/reimbursement"
BANK = "ba_g5c3_bank"
HARI = tanggal_buku()
_n = itertools.count(1)


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_reimbursement"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from pembantu import pt_uji
    eid = await pt_uji("G5C3")
    await db.bank_accounts.insert_one({"id": BANK, "name": "BCA G5C3", "account_type": "bank", "cash_type": "kas_besar",
                                       "entity_id": eid, "is_active": True, "status": "active", "opening_balance": 0})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


@pytest.fixture(scope="module")
async def orang(pt, akun, sesi, peran_tanpa_acuan):
    r_k = await peran_tanpa_acuan({"reimbursement": ["view", "create"]}, label="Karyawan Klaim T3")
    r_f = await peran_tanpa_acuan({"reimbursement": ["view", "create", "approve", "pay", "void"]},
                                  label="Finance Klaim T3")
    k = await akun(r_k, entitas=(pt["id"],))
    k2 = await akun(r_k, entitas=(pt["id"],))
    f1 = await akun(r_f, entitas=(pt["id"],))
    f2 = await akun(r_f, entitas=(pt["id"],))
    return {"k": k, "hk": await sesi(k, entitas=pt["id"]), "hk2": await sesi(k2, entitas=pt["id"]),
            "f1": f1, "hf1": await sesi(f1, entitas=pt["id"]), "f2": f2, "hf2": await sesi(f2, entitas=pt["id"])}


def _isi(**kw):
    return {"lines": [{"tanggal": HARI, "category": "transportasi", "uraian": "Bensin antar sample", "amount": 150_000},
                      {"tanggal": HARI, "category": "atk", "uraian": "Materai kontrak", "amount": 50_000}],
            "cara_bayar": "finance", **kw}


async def _klaim(klien, h, **kw):
    r = await klien.post(BASE, headers={**h, "Idempotency-Key": f"g5c3-{next(_n)}"}, json=_isi(**kw))
    assert r.status_code == 200, r.text
    return r.json()


async def _ajukan(klien, h, cid):
    r = await klien.post(f"{BASE}/{cid}/ajukan", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "diajukan", r.text
    return r.json()


async def _jurnal(db, cid):
    return await db.journal_entries.find({"source_type": "reimbursement_claim", "source_id": cid,
                                          "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


def _baris(je):
    return {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]}


# ── U1/U2 — klaim → ajukan → setujui: jurnal pengakuan Dr beban per kategori / Cr hutang reimburse ─────────────────────
async def test_G5C_T3_U1_klaim_dan_jurnal_pengakuan(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    assert c["status"] == "draf" and "/RMB-" in c["number"] and c["total"] == 200_000
    assert c["category_totals"] == {"transportasi": 150_000, "atk": 50_000}
    assert c["karyawan"] == {"jenis": "pengguna", "id": orang["k"]["id"], "nama": orang["k"]["name"]}
    await _ajukan(klien, orang["hk"], c["id"])
    r = await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf1"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "disetujui" and j["gl_status"] == "posted" and j["hutang"]["status"] == "open"
    assert j["hutang"]["amount"] == 200_000 and j["journal_entry_number"]
    je = await _jurnal(db, c["id"])
    assert len(je) == 1
    assert _baris(je[0]) == {("6-4600", 150_000.0, 0.0), ("6-4100", 50_000.0, 0.0), ("2-1650", 0.0, 200_000.0)}
    assert je[0]["date"] == HARI
    # setujui ulang = keadaan yang sama, tanpa jurnal kedua
    assert (await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf1"])).status_code == 200
    assert len(await _jurnal(db, c["id"])) == 1


async def test_G5C_T3_U2_bayar_finance_satu_kas(klien, db, pt, orang):
    from services import cash_ledger
    c = await _klaim(klien, orang["hk"])
    await _ajukan(klien, orang["hk"], c["id"])
    assert (await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf1"])).status_code == 200
    r = await klien.post(f"{BASE}/{c['id']}/bayar", headers=orang["hf1"], json={"account_id": BANK, "tanggal": HARI})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["hutang"]["status"] == "paid" and j["kas"]["number"]
    kas = await db.cash_transactions.find({"ref_type": "reimbursement_claim", "ref_id": c["id"]}, {"_id": 0}).to_list(5)
    assert len(kas) == 1 and kas[0]["id"] == cash_ledger.cash_id("reimbursement_claim", c["id"], "out", "")
    assert kas[0]["contra_account_code"] == "2-1650" and kas[0]["reimbursement_number"] == c["number"]
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas[0]["id"]}, {"_id": 0})
    assert _baris(je) == {("2-1650", 200_000.0, 0.0), ("1-1100", 0.0, 200_000.0)}
    r = await klien.post(f"{BASE}/{c['id']}/bayar", headers=orang["hf1"], json={"account_id": BANK})
    assert r.status_code == 200 and len(await db.cash_transactions.find(
        {"ref_type": "reimbursement_claim", "ref_id": c["id"]}).to_list(5)) == 1


# ── U3/U4 — PERIKSA tanpa tulisan: periode tertutup, akun kategori nonaktif ───────────────────────────────────────────
async def test_G5C_T3_U3_periode_tertutup_tanpa_tulisan(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"], lines=[{"tanggal": "2026-06-10", "category": "atk", "uraian": "Kertas",
                                                 "amount": 25_000}])
    await _ajukan(klien, orang["hk"], c["id"])
    cl = await tutup_periode(pt["id"], "2026-06")
    try:
        r = await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf1"])
        assert r.status_code == 409, r.text
    finally:
        await db.period_closings.delete_one({"id": cl["id"]})
    d = await db.reimbursement_claims.find_one({"id": c["id"]})
    assert d["status"] == "diajukan" and not await _jurnal(db, c["id"])


async def test_G5C_T3_U4_akun_kategori_nonaktif(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    await _ajukan(klien, orang["hk"], c["id"])
    await nonaktifkan_akun(pt["id"], "6-4600")
    try:
        r = await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf1"])
        assert r.status_code == 409 and "tidak aktif" in r.json()["detail"], r.text
    finally:
        await aktifkan_akun(pt["id"], "6-4600")
    assert (await db.reimbursement_claims.find_one({"id": c["id"]}))["status"] == "diajukan"


# ── U5 — jurnal gagal → Posting Gagal → ulang → satu jurnal, hutang terbuka ────────────────────────────────────────
async def test_G5C_T3_U5_jurnal_gagal_lalu_ulang(klien, db, pt, orang, paksa_jurnal_gagal):
    c = await _klaim(klien, orang["hk"])
    await _ajukan(klien, orang["hk"], c["id"])
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="reimbursement_claim", kali=1):
        r = await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf1"])
    assert r.status_code == 200 and r.json()["gl_status"] == "failed" and not r.json().get("hutang"), r.text
    r = await klien.post(f"{BASE}/{c['id']}/bayar", headers=orang["hf1"], json={"account_id": BANK})
    assert r.status_code == 409 and "Posting Gagal" in r.json()["detail"], r.text
    r = await klien.get("/api/finance/posting-failures", headers=pt["h"], params={"kind": "reimbursement_claim"})
    assert r.status_code == 200 and r.json()["counts"]["reimbursement_claim"] == 1, r.text
    assert any(x.get("id") == c["id"] for x in r.json()["items"]), r.text
    r = await klien.post(f"/api/finance/posting-failures/reimbursement_claim/{c['id']}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    d = await db.reimbursement_claims.find_one({"id": c["id"]})
    assert d["gl_status"] == "posted" and d["hutang"]["status"] == "open"
    assert len(await _jurnal(db, c["id"])) == 1


# ── U6 — dua orang: pengaju & penerima tidak menyetujui klaimnya sendiri ──────────────────────────────────────────
async def test_G5C_T3_U6_dua_orang(klien, db, pt, orang):
    await resolver.set_value("kontrol.reimbursement.min_orang", "2", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G5-C T3")
    try:
        c = await _klaim(klien, orang["hf1"])   # Finance 1 mengklaim untuk dirinya sendiri
        await _ajukan(klien, orang["hf1"], c["id"])
        r = await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf1"])
        assert r.status_code == 403 and "orang lain" in r.json()["detail"], r.text
        assert (await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf2"])).status_code == 200
    finally:
        await resolver.clear_layer("kontrol.reimbursement.min_orang", scope_type="entity", scope_id=pt["id"],
                                   actor="uji", reason="pulihkan")


# ── U7 — tolak beralasan (bukan pengaju) & batal pengaju ────────────────────────────────────────────────────────────
async def test_G5C_T3_U7_tolak_dan_batal(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    await _ajukan(klien, orang["hk"], c["id"])
    r = await klien.post(f"{BASE}/{c['id']}/reject", headers=orang["hf1"], json={"alasan": "x"})
    assert r.status_code == 400, r.text
    r = await klien.post(f"{BASE}/{c['id']}/reject", headers=orang["hf1"], json={"alasan": "nota tidak terbaca"})
    assert r.status_code == 200 and r.json()["status"] == "ditolak", r.text
    c2 = await _klaim(klien, orang["hk"])
    r = await klien.post(f"{BASE}/{c2['id']}/batal", headers=orang["hk"], json={"alasan": "salah input"})
    assert r.status_code == 200 and r.json()["status"] == "dibatalkan", r.text
    assert not await _jurnal(db, c["id"]) and not await _jurnal(db, c2["id"])


# ── U8 — anulir sebelum dibayar (jurnal balik); sesudah dibayar ditolak ───────────────────────────────────────────
async def test_G5C_T3_U8_anulir(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    await _ajukan(klien, orang["hk"], c["id"])
    assert (await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf1"])).status_code == 200
    r = await klien.post(f"{BASE}/{c['id']}/anulir", headers=orang["hf1"], json={"alasan": "klaim ganda"})
    assert r.status_code == 200 and r.json()["status"] == "dianulir" and r.json()["hutang"]["status"] == "batal"
    rev = await db.journal_entries.find_one({"source_type": "reimbursement_claim_reversal", "source_id": c["id"]},
                                            {"_id": 0})
    assert rev and _baris(rev) == {("6-4600", 0.0, 150_000.0), ("6-4100", 0.0, 50_000.0), ("2-1650", 200_000.0, 0.0)}
    c2 = await _klaim(klien, orang["hk"])
    await _ajukan(klien, orang["hk"], c2["id"])
    assert (await klien.post(f"{BASE}/{c2['id']}/approve", headers=orang["hf1"])).status_code == 200
    assert (await klien.post(f"{BASE}/{c2['id']}/bayar", headers=orang["hf1"], json={"account_id": BANK})).status_code \
        == 200
    r = await klien.post(f"{BASE}/{c2['id']}/anulir", headers=orang["hf1"], json={"alasan": "terlambat sadar"})
    assert r.status_code == 409 and "sudah dibayar" in r.json()["detail"], r.text


# ── U9 — laporan hutang reimburse memuat klaim terbuka (pemegang izin memutus) ─────────────────────────────────────
async def test_G5C_T3_U9_laporan_hutang_reimburse(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    await _ajukan(klien, orang["hk"], c["id"])
    assert (await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf1"])).status_code == 200
    r = await klien.get("/api/cash-advance-settlements/reimburse-payables", headers=pt["h"])
    assert r.status_code == 200, r.text
    baris = [x for x in r.json()["items"] if x["id"] == c["id"]]
    assert baris and baris[0]["sumber"] == "klaim" and baris[0]["amount"] == 200_000
    assert baris[0]["employee"] == orang["k"]["name"]


# ── U10 — cakupan: tanpa izin memutus hanya klaim sendiri ──────────────────────────────────────────────────────────
async def test_G5C_T3_U10_cakupan_klaim_sendiri(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    r = await klien.get(f"{BASE}/{c['id']}", headers=orang["hk2"])
    assert r.status_code == 404, r.text
    j = (await klien.get(BASE, headers=orang["hk2"])).json()
    assert all(x["pengaju"]["id"] != orang["k"]["id"] for x in j["items"])
    j = (await klien.get(BASE, headers=orang["hk"])).json()
    assert any(x["id"] == c["id"] for x in j["items"])
    assert any(x["id"] == c["id"] for x in (await klien.get(BASE, headers=orang["hf1"])).json()["items"])


async def test_G5C_T3_U11_izin_bukan_nama_peran(klien, db, pt, akun, sesi, peran_manajer_kosong):
    u = await akun(await peran_manajer_kosong(), entitas=(pt["id"],))
    h = await sesi(u, entitas=pt["id"])
    assert (await klien.get(BASE, headers=h)).status_code == 403
    assert (await klien.post(BASE, headers=h, json=_isi())).status_code == 403


# ── U12 — pengaturan: cara bayar & bukti wajib ──────────────────────────────────────────────────────────────────────
async def test_G5C_T3_U12_pengaturan_cara_bayar_dan_lampiran(klien, db, pt, orang):
    r = await klien.get(f"{BASE}/aturan", headers=orang["hk"])
    assert r.json()["cara_bayar"] == ["finance", "slip_gaji"] and r.json()["lampiran"] == "tidak"
    await resolver.set_value("kas.reimbursement_cara_bayar", "finance", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G5-C T3")
    await resolver.set_value("kas.reimbursement_lampiran", "selalu", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G5-C T3")
    try:
        r = await klien.post(BASE, headers=orang["hk"], json=_isi(cara_bayar="slip_gaji", periode_gaji="2026-12"))
        assert r.status_code == 400 and "tidak dipakai" in r.json()["detail"], r.text
        c = await _klaim(klien, orang["hk"])
        r = await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["hk"])
        assert r.status_code == 400 and "Lampirkan" in r.json()["detail"], r.text
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
        assert (await klien.post(f"{BASE}/{c['id']}/lampiran", headers=orang["hk"],
                                 files={"file": ("struk.png", png, "image/png")})).status_code == 200
        await _ajukan(klien, orang["hk"], c["id"])
    finally:
        for k in ("kas.reimbursement_cara_bayar", "kas.reimbursement_lampiran"):
            await resolver.clear_layer(k, scope_type="entity", scope_id=pt["id"], actor="uji", reason="pulihkan")


# ── U13 — realisasi anggaran kategori menghitung klaim yang dijurnal ────────────────────────────────────────────────
async def test_G5C_T3_U13_realisasi_anggaran_kategori(klien, db, pt, orang):
    from services import budget_service as bs
    sebelum = (await bs._actual_by_category({"entity_id": pt["id"]}, int(HARI[:4]))).get("transportasi", {})
    c = await _klaim(klien, orang["hk"])
    await _ajukan(klien, orang["hk"], c["id"])
    assert (await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf1"])).status_code == 200
    sesudah = (await bs._actual_by_category({"entity_id": pt["id"]}, int(HARI[:4]))).get("transportasi", {})
    bulan = int(HARI[5:7])
    assert round(sesudah.get(bulan, 0) - sebelum.get(bulan, 0), 2) == 150_000


async def test_G5C_T3_U14_migrasi_pemegang_izin_lpj(klien, db, kepala_admin):
    from services.custom_role_service import G5C_MIGRATION_ID, migrate_g5c_kas_kecil_permission
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Pembuat LPJ G5C", "base_role": "",
        "permissions": {"cash_settlement": ["view", "create", "approve", "pay"]}, "description": "peran uji"})
    rid = (r.json().get("role") or r.json())["id"]
    await db.permission_settings.update_one({"id": "default"}, {"$pull": {"migrations_applied": G5C_MIGRATION_ID}})
    hasil = await migrate_g5c_kas_kecil_permission()
    assert rid in hasil["diberi"]
    rec = await db.permission_settings.find_one({"id": "default"})
    assert sorted(rec["matrix"][rid]["reimbursement"]) == ["approve", "create", "pay", "view", "void"]
    from permissions_config import DEFAULT_PERMISSIONS
    assert {"view", "create"} <= set(DEFAULT_PERMISSIONS["sales"].get("reimbursement") or [])
    assert set(DEFAULT_PERMISSIONS["finance"]["reimbursement"]) == {"view", "create", "approve", "pay", "void"}


async def test_G5C_T3_U15_pilihan_karyawan_untuk_form(klien, db, pt, orang, akun, sesi, peran_manajer_kosong):
    """Tugas 6 — pilihan "uang dikeluarkan oleh" di form: karyawan HR aktif PT (id, kode, nama), dibuka `create`."""
    await db.hr_employees.insert_many([
        {"id": "emp_g5c3_budi", "code": "EMP-G5C3B", "name": "Budi Kurir G5C3", "entity_id": pt["id"], "status": "active",
         "nik": "rahasia"},
        {"id": "emp_g5c3_lama", "code": "EMP-G5C3L", "name": "Lama Keluar G5C3", "entity_id": pt["id"],
         "status": "resigned"}])
    r = await klien.get("/api/kas-kecil/reimbursement/karyawan", headers=orang["hk"], params={"q": "G5C3"})
    assert r.status_code == 200, r.text
    assert r.json() == [{"id": "emp_g5c3_budi", "code": "EMP-G5C3B", "name": "Budi Kurir G5C3"}]
    u = await akun(await peran_manajer_kosong(), entitas=(pt["id"],))
    r = await klien.get("/api/kas-kecil/reimbursement/karyawan", headers=await sesi(u, entitas=pt["id"]))
    assert r.status_code == 403
