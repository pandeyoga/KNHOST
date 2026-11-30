"""G6-D T7 (kartu pihak Bagian 4, E8; rancangan §6 "Cek harian", 08-DP-K10, 08-NL-11) — CEK HARIAN BUKU PEMBANTU.

`services/subledger_check_service.periksa(PT)` — satu rumus untuk job, layar, dan penjaga data: per buku (piutang,
piutang denda, titipan pelanggan, saldo kredit, hutang usaha, hutang biaya, uang muka pemasok, uang muka & jaminan vendor
biaya) saldo akun vs Σ buku pembantu, sebab terjelaskan (jurnal manual, biaya masuk tanpa pemasok terdaftar), baris akun
pihak tanpa ID pihak, 20 selisih per pihak terbesar; status hijau/kuning/merah/lewat (toleransi
`gl.cek_buku_pembantu_toleransi`). Disimpan `subledger_checks` (satu per PT per hari), job `cek_buku_pembantu` +
pemberitahuan berizin `accounting.view` (tanpa angka rupiah), `GET /api/finance/subledger-check` (`accounting.view`),
`POST /api/finance/subledger-check/run` (`accounting.manage`).

Persiapan: PT uji baru `ent_uji_g6d7` (tanpa data lain); rekening = FIXTURE; pelanggan/pemasok/tagihan/denda/voucher =
FIXTURE (+ fungsi posting `gl_service`); kwitansi titipan & bayar tagihan = ALUR API; penyesuaian saldo kredit = layanan.
Sisipan jurnal penyimpangan = FIXTURE (`gl_service._insert_entry`).

Hitung tangan (PT uji):
  titipan C: kwitansi 250.000 → 2-1400 Cr 250.000 · buku titipan PT 250.000                      → titipan hijau
  tagihan T 400.000 (Cr 2-1100) dibayar 450.000 "jadi uang muka" → hutang 0 · uang muka S 50.000 di 1-1400 (PT belum
     pindah: buku uang muka pemasok "lewat", per pemasok 50.000 = 50.000)                         → hutang hijau
  saldo kredit C +75.000 → 2-1450 75.000 = buku 75.000                                            → hijau
  denda C 20.000 terbit → 1-1270 20.000 = nota terbuka 20.000                                     → hijau
  U3 sisipan manual Dr 1-1200 / Cr 4-9000 100.000 (tanpa pihak) → piutang selisih 100.000 terjelaskan "jurnal manual",
     1 baris tanpa pihak → kuning; sisipan tanpa sumber Dr 1-1270 / Cr 4-9300 50.000 → denda tak terjelaskan 50.000
     → merah.

    python -m pytest backend/tests_mem/test_G6D_T7_cek_harian.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso
from pembantu import pt_uji
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio

HARI_INI = tanggal_buku()
CUS, SUP, SUP_B = "cus_g6d7", "sup_g6d7", "sup_g6d7_biaya"
K_TOL = "gl.cek_buku_pembantu_toleransi"
SIMPAN: dict = {}


def _id(awal: str) -> str:
    return f"{awal}_g6d7_{uuid.uuid4().hex[:8]}"


def _buku(hasil: dict, nama: str) -> dict:
    return next(b for b in hasil["buku"] if b["buku"] == nama)


@pytest.fixture(scope="module")
async def pt(db, klien, kepala_admin):
    from services import amendment_service
    from services.entity_lifecycle_service import invalidate_status_cache
    await amendment_service.ensure_reasons()
    eid = await pt_uji("G6D7")
    invalidate_status_cache()
    h = {**kepala_admin, "X-Entity-Id": eid}
    r = await klien.post("/api/bank-accounts", headers=h, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "holder_name": "PT Uji G6D7", "entity_id": eid, "name": "BCA G6D7",
        "account_number": "554-000-0001", "default_receiving_methods": ["transfer"]})
    assert r.status_code == 200, r.text
    await db.customers.insert_one({"id": CUS, "name": "Toko G6D7", "entity_id": eid, "status": "active"})   # FIXTURE
    for sid in (SUP, SUP_B):
        await db.suppliers.insert_one({"id": sid, "name": f"Pemasok {sid}", "code": sid.upper(), "entity_id": "all",
                                       "status": "active", "advance_balance": 0.0, "payment_term_code": "NET30"})
    return {"eid": eid, "h": h, "rek": r.json()["id"]}


async def test_G6D_T7_U1_alur_bersih_hijau(klien, db, pt):
    from services import gl_service as gl
    from services import store_credit_service as scs
    from services import subledger_check_service as slc
    eid, h = pt["eid"], pt["h"]
    r = await klien.post("/api/ar-receipts", headers=h, json={
        "customer_id": CUS, "amount": 250_000, "method": "transfer", "entity_id": eid, "reference_no": "TRF-G6D7-1",
        "notes": "uji G6-D T7", "jadikan_titipan": True})
    assert r.status_code == 200, r.text
    bill = {"id": _id("vb"), "bill_number": "VB-G6D7-1", "entity_id": eid, "supplier_id": SUP, "supplier_name": "S",
            "status": "posted", "grand_total": 400_000.0, "subtotal": 400_000.0, "amount_paid": 0.0, "payments": [],
            "timeline": [], "po_id": None, "bill_date": HARI_INI, "created_at": now_iso()}
    await db.vendor_bills.insert_one(dict(bill))
    assert await gl.post_vendor_bill(bill)
    r = await klien.post(f"/api/vendor-bills/{bill['id']}/pay", headers={**h, "Idempotency-Key": _id("k")}, json={
        "amount": 450_000, "paid_at": HARI_INI, "bank_account_id": pt["rek"],
        "variance": {"kind": "ap_advance", "reason_code": "supplier_advance", "note": "uji G6-D T7"}})
    assert r.status_code == 200, r.text
    await scs.adjust(customer_id=CUS, entity_id=eid, amount_signed=75_000, note="uji", actor={"name": "uji"})
    pen = _id("pen")
    await db.penalties.insert_one({"id": pen, "number": "DND-G6D7-1", "customer_id": CUS, "entity_id": eid,
                                   "status": "issued", "amount": 20_000.0, "paid_amount": 0.0})   # FIXTURE
    assert await gl.post_penalty_issue(penalty_id=pen, entity_id=eid, amount=20_000)

    hasil = await slc.periksa(eid)
    assert [b["buku"] for b in hasil["buku"]] == list(slc.URUTAN_BUKU)
    st = {b["buku"]: b["status"] for b in hasil["buku"]}
    assert st == {"piutang": "hijau", "piutang_denda": "hijau", "titipan": "hijau", "saldo_kredit": "hijau",
                  "hutang_usaha": "hijau", "hutang_biaya": "hijau", "uang_muka_pemasok": "lewat",
                  "uang_muka_vendor_biaya": "hijau"}, hasil
    assert hasil["status"] == "hijau"
    t = _buku(hasil, "titipan")
    assert (t["saldo_akun"], t["saldo_pembantu"], t["selisih"]) == (250_000, 250_000, 0)
    assert (_buku(hasil, "saldo_kredit")["saldo_akun"], _buku(hasil, "piutang_denda")["saldo_pembantu"]) == (75_000, 20_000)
    um = _buku(hasil, "uang_muka_pemasok")
    assert um["per_pihak"] == [] and "memindah saldo" in um["catatan"]   # per pemasok cocok (50.000 = 50.000)
    assert (_buku(hasil, "hutang_usaha")["saldo_akun"], _buku(hasil, "hutang_usaha")["tanpa_pihak"]["jumlah"]) == (0, 0)


async def test_G6D_T7_U2_pindah_saldo_dibandingkan_per_pemasok(pt):
    from services import subledger_check_service as slc
    from services import supplier_advance_cutover_service as cut
    from services import supplier_advance_mode as mode
    u = await cut.siapkan(pt["eid"], {"id": "usr_g6d7_a", "name": "Ani", "role": "finance"})
    await cut.setujui(u["id"], u["sidik"], {"id": "usr_g6d7_b", "name": "Budi", "role": "finance"})
    assert await mode.aktif(pt["eid"])
    um = _buku(await slc.periksa(pt["eid"]), "uang_muka_pemasok")
    assert (um["status"], um["saldo_akun"], um["saldo_pembantu"], um["per_pihak"]) == ("hijau", 50_000, 50_000, []), um


async def test_G6D_T7_U3_sisipan_manual_kuning_tanpa_sumber_merah(db, pt):
    from services import gl_service as gl
    from services import subledger_check_service as slc
    eid = pt["eid"]
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": 100_000, "credit": 0},   # noqa: SLF001 FIXTURE
                                  {"account_code": "4-9000", "debit": 0, "credit": 100_000}],
                           description="sisipan uji", date=now_iso(), source_type="manual", source_id="",
                           entity_id=eid, created_by="uji")
    hasil = await slc.periksa(eid)
    p = _buku(hasil, "piutang")
    assert (p["status"], p["selisih"], p["tak_terjelaskan"]) == ("kuning", 100_000, 0), p
    # putaran 1 — buku piutang memakai daftar sebab INV-BAL-02 (`customer_balance_service.sebab_selisih_sen`)
    assert p["terjelaskan"] == [{"sebab": "jurnal tanpa pesanan", "nilai": 100_000}]
    assert p["tanpa_pihak"]["jumlah"] == 1 and p["tanpa_pihak"]["nilai"] == 100_000 and p["tanpa_pihak"]["contoh"]
    assert hasil["status"] == "kuning"
    await gl._insert_entry(lines=[{"account_code": "1-1270", "debit": 50_000, "credit": 0},   # noqa: SLF001 FIXTURE
                                  {"account_code": "4-9300", "debit": 0, "credit": 50_000}],
                           description="sisipan tanpa sumber", date=now_iso(), source_type="uji_tanpa_sumber",
                           source_id=_id("x"), entity_id=eid, created_by="uji")
    hasil = await slc.periksa(eid)
    d = _buku(hasil, "piutang_denda")
    assert (d["status"], d["selisih"], d["tak_terjelaskan"]) == ("merah", 50_000, 50_000), d
    assert d["tanpa_pihak"]["jumlah"] == 1, d   # brief U3 — baris denda tanpa sumber dihitung tanpa pihak
    assert hasil["status"] == "merah"


async def test_G6D_T7_U4_hutang_per_jenis_hutang_dan_biaya_masuk(db, pt):
    from services import gl_service as gl
    from services import subledger_check_service as slc
    eid = pt["eid"]
    tb = {"id": _id("vb"), "bill_number": "VB-G6D7-B", "entity_id": eid, "supplier_id": SUP_B, "status": "posted",
          "bill_type": "expense", "ap_ledger": "biaya", "grand_total": 300_000.0, "amount_paid": 0.0, "payments": [],
          "bill_date": HARI_INI, "created_at": now_iso()}
    await db.vendor_bills.insert_one(dict(tb))                                                   # FIXTURE
    await gl._insert_entry(lines=[{"account_code": "6-4000", "debit": 300_000, "credit": 0},   # noqa: SLF001 FIXTURE
                                  {"account_code": "2-1120", "debit": 0, "credit": 300_000}],
                           description="tagihan biaya uji", date=now_iso(), source_type="vendor_bill",
                           source_id=tb["id"], entity_id=eid, created_by="uji")
    lcv = {"id": _id("lcv"), "voucher_number": "LCV-G6D7-1", "provider_name": "Ekspedisi Bebas", "entity_id": eid}
    await db.landed_cost_vouchers.insert_one(dict(lcv))                                          # FIXTURE
    assert await gl.post_landed_cost(lcv, amount=80_000)
    hasil = await slc.periksa(eid)
    hb, hu = _buku(hasil, "hutang_biaya"), _buku(hasil, "hutang_usaha")
    assert (hb["status"], hb["saldo_akun"], hb["saldo_pembantu"]) == ("hijau", 300_000, 300_000), hb
    assert (hu["selisih"], hu["tak_terjelaskan"], hu["status"]) == (80_000, 0, "kuning"), hu
    assert hu["terjelaskan"] == [{"sebab": "biaya masuk tanpa pemasok terdaftar", "nilai": 80_000}]
    assert hu["tanpa_pihak"]["jumlah"] == 0          # tak_terdaftar = terjelaskan, bukan "tanpa pihak"


async def test_G6D_T7_U5_job_simpan_satu_per_hari_dan_beri_tahu(db, akun, peran_tanpa_acuan, pt):
    from services import scheduler_service as sch
    from services import subledger_check_service as slc
    job = sch.JOB_MAP["cek_buku_pembantu"]
    assert (job["kind"], job["hour"], job["minute"], job["fn"]) == ("daily", 0, 40, slc.job_cek_buku_pembantu)
    penerima = await akun(await peran_tanpa_acuan({"accounting": ["view"]}), entitas=(pt["eid"],))   # penerima berizin
    bukan = await akun(await peran_tanpa_acuan({"order": ["view"]}), entitas=(pt["eid"],))           # tanpa izin
    hasil = await job["fn"]()
    assert hasil["scanned"] >= 1 and pt["eid"] in hasil["tidak_cocok"]
    notes = await db.notifications.find({"type": "subledger_mismatch", "entity_id": pt["eid"]}, {"_id": 0}).to_list(50)
    tujuan = {n.get("recipient_user") for n in notes}
    assert penerima["id"] in tujuan and bukan["id"] not in tujuan, tujuan
    for n in notes:
        assert "Rp" not in (n.get("title", "") + n.get("message", "") + n.get("body", "")), n
        assert n.get("severity") == "critical"
    await job["fn"]()   # ulang hari yang sama: satu catatan per PT per hari, pemberitahuan tidak berganda
    docs = await db.subledger_checks.find({"entity_id": pt["eid"], "tanggal": HARI_INI}, {"_id": 0}).to_list(5)
    assert len(docs) == 1 and docs[0]["status"] == "merah"
    assert await db.notifications.count_documents({"type": "subledger_mismatch", "entity_id": pt["eid"]}) == len(notes)


async def test_G6D_T7_U6_endpoint_izin_dan_butir_tutup_buku(klien, sesi, akun, peran_tanpa_acuan,
                                                          peran_manajer_kosong, pt):
    from services import subledger_check_service as slc
    eid = pt["eid"]
    r = await klien.get("/api/finance/subledger-check", headers=pt["h"], params={"entity_id": eid})
    assert r.status_code == 200, r.text
    item = r.json()["items"][0]
    assert item["entity_id"] == eid and item["status"] == "merah" and item["entity_label"]
    r = await klien.post("/api/finance/subledger-check/run", headers=pt["h"])
    assert r.status_code == 200 and r.json()["entity_id"] == eid, r.text
    lihat = await peran_tanpa_acuan({"accounting": ["view"]})
    h = await sesi(await akun(lihat, entitas=(eid,)), entitas=eid)
    assert (await klien.get("/api/finance/subledger-check", headers=h)).status_code == 200
    assert (await klien.post("/api/finance/subledger-check/run", headers=h)).status_code == 403
    kelola = await peran_tanpa_acuan({"accounting": ["view", "manage"]})
    h = await sesi(await akun(kelola, entitas=(eid,)), entitas=eid)
    assert (await klien.post("/api/finance/subledger-check/run", headers=h)).status_code == 200
    h = await sesi(await akun(await peran_manajer_kosong(), entitas=(eid,)), entitas=eid)
    assert (await klien.get("/api/finance/subledger-check", headers=h)).status_code == 403
    butir = await slc.butir_tutup_buku(eid, HARI_INI)
    assert butir["status"] == "warn" and "piutang denda" in butir["detail"].lower()


async def test_G6D_T7_U7_toleransi_per_PT(klien, kepala_admin, pt):
    import config_registry as registry
    from services import config_resolver as cfg
    from services import subledger_check_service as slc
    e = registry.require(K_TOL)
    assert (e["type"], e["default"], e["scopes"], e["permission"], e["bertanggal"], e["min"]) == (
        "money", 1, ["global", "entity"], ["settings", "manage"], False, 0)
    await cfg.set_value(K_TOL, 1_000_000, scope_type="entity", scope_id=pt["eid"], reason="uji G6-D T7")
    try:
        hasil = await slc.periksa(pt["eid"])
        d = _buku(hasil, "piutang_denda")
        assert (d["status"], d["tak_terjelaskan"]) == ("kuning", 50_000), d   # dalam toleransi, tetapi ada baris tanpa pihak
        assert hasil["status"] == "kuning"
        assert (await slc.periksa("ent_ksc", simpan=False))["toleransi"] == 1   # PT lain tetap bawaan
    finally:
        await cfg.clear_layer(K_TOL, scope_type="entity", scope_id=pt["eid"], actor="uji", reason="pulihkan uji G6-D")
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": K_TOL, "value": -5, "scope_type": "global", "scope_id": "", "reason": "uji G6-D T7"}]})
    assert r.status_code == 400, r.text


async def test_G6D_T7_U8_penjaga_data_INV_SUB(db, pt, capsys):
    """INV-SUB-01…03 (`scripts/verify_data_integrity.py`, WARN): baris `belum`, PT tidak cocok (rumus yang sama), dan ID
    pihak yang tidak ada."""
    import importlib
    import re
    import sys
    from pathlib import Path
    from services import gl_service as gl
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": 1_000, "credit": 0},   # noqa: SLF001 FIXTURE
                                  {"account_code": "4-9000", "debit": 0, "credit": 1_000}],
                           description="kas tanpa dokumen", date=now_iso(), source_type="cash_transaction",
                           source_id=_id("cash"), entity_id=pt["eid"], created_by="uji")
    await db.journal_entries.insert_one({"id": _id("je"), "number": "JE-G6D7-HANTU", "entity_id": pt["eid"],
                                         "status": "posted", "source_type": "uji", "date": HARI_INI, "lines": [
                                             {"account_code": "1-1200", "debit": 0, "credit": 0,
                                              "party_type": "pelanggan", "party_id": "cus_hantu_g6d7"}]})   # FIXTURE
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    vdi = importlib.import_module("verify_data_integrity")
    capsys.readouterr()
    await vdi.layer_party_subledger_invariants(db)
    keluar = re.sub(r"\x1b\[[0-9;]*m", "", capsys.readouterr().out)
    baris = {k: next(ln.strip() for ln in keluar.splitlines() if k in ln)
             for k in ("INV-SUB-01", "INV-SUB-02", "INV-SUB-03")}
    assert all(v.startswith("[WARN]") for v in baris.values()), baris
    assert pt["eid"] in keluar and "cus_hantu_g6d7" in baris["INV-SUB-03"]


# ─── Putaran perbaikan 1 (tinjauan T7 I1–I3; probe P3–P5) ───────────────────────────────────────────────────────────
async def test_G6D_T7_U9_kasus_keuangan_terjelaskan_seperti_INV_BAL_02(db):
    """Probe P3: jurnal kasus keuangan Cr 1-1200 yang tidak menempel ke pesanan = sebab "kasus keuangan" (daftar
    INV-BAL-02 yang sama dengan `reconcile_gl`) → piutang kuning, bukan merah; tidak ada pemberitahuan critical."""
    from services import customer_balance_service as cbs
    from services import gl_service as gl
    from services import subledger_check_service as slc
    eid = await pt_uji("G6D7A")
    cus, fc = _id("cus"), _id("fc")
    await db.customers.insert_one({"id": cus, "name": "Toko Kasus", "entity_id": eid, "status": "active"})   # FIXTURE
    await db.finance_cases.insert_one({"id": fc, "number": "KK-G6D7", "customer_id": cus, "entity_id": eid})
    await gl._insert_entry(lines=[{"account_code": "6-4000", "debit": 30_000, "credit": 0},   # noqa: SLF001 FIXTURE
                                  {"account_code": "1-1200", "debit": 0, "credit": 30_000}],
                           description="kasus", date=now_iso(), source_type="finance_case", source_id=f"{fc}:biaya",
                           entity_id=eid, created_by="uji")
    rec = await cbs.reconcile_gl(eid)
    p = _buku(await slc.periksa(eid, simpan=False), "piutang")
    assert rec["unexplained"] == 0 and p["tak_terjelaskan"] == 0, (rec, p)
    assert {x["sebab"]: x["nilai"] for x in p["terjelaskan"]} == rec["explained"] == {"kasus keuangan": -30_000}
    assert p["status"] == "kuning", p


async def test_G6D_T7_U10_titipan_belum_per_PT_terjelaskan(db):
    """Rancangan §6 / risiko 2: titipan LAMA (belum dipetakan ke buku titipan per PT) dicatat buku pembantu di PT pemilik
    data, sedangkan jurnalnya di PT tempat uang diterima → selisih per pelanggan itu = sebab "titipan belum per PT"
    (kuning), bukan merah; pelanggan tanpa titipan lama tetap dinilai biasa."""
    from services import gl_service as gl
    from services import subledger_check_service as slc
    a, b = await pt_uji("G6D7B"), await pt_uji("G6D7C")
    cus, rc = _id("cus"), _id("arc")
    await db.customers.insert_one({"id": cus, "name": "Toko Lama", "entity_id": a, "status": "active",
                                   "deposit_balance": 100_000.0})   # FIXTURE titipan lama milik PT a
    await db.ar_receipts.insert_one({"id": rc, "number": "AR-G6D7-LAMA", "customer_id": cus, "entity_id": b})
    await gl._insert_entry(lines=[{"account_code": "1-1100", "debit": 100_000, "credit": 0},   # noqa: SLF001 FIXTURE
                                  {"account_code": "2-1400", "debit": 0, "credit": 100_000}],
                           description="titipan lama diterima di PT b", date=now_iso(), source_type="ar_receipt_deposit",
                           source_id=rc, entity_id=b, created_by="uji")
    tb = _buku(await slc.periksa(b, simpan=False), "titipan")
    assert (tb["saldo_akun"], tb["saldo_pembantu"], tb["tak_terjelaskan"]) == (100_000, 0, 0), tb
    assert tb["terjelaskan"] == [{"sebab": "titipan belum per PT", "nilai": 100_000}] and tb["status"] == "kuning", tb
    ta = _buku(await slc.periksa(a, simpan=False), "titipan")
    assert (ta["saldo_akun"], ta["saldo_pembantu"], ta["tak_terjelaskan"]) == (0, 100_000, 0), ta
    assert ta["terjelaskan"] == [{"sebab": "titipan belum per PT", "nilai": -100_000}] and ta["status"] == "kuning"


async def test_G6D_T7_U11_hanya_per_hari_ini_butir_tutup_buku_konsisten(db):
    """Probe P4 — pilihan putaran 1: buku pembantu (denda, titipan, saldo kredit, hutang, uang muka) hanya tersedia per
    SEKARANG, jadi cek hanya per hari ini: `periksa(PT, tanggal lampau)` ditolak (bukan buku besar per tanggal vs buku
    pembantu per sekarang = merah palsu); `butir_tutup_buku(PT, akhir periode)` memakai cek hari ini (dua sisi sumber
    yang sama) dan menyebutnya."""
    import datetime
    from services import gl_service as gl
    from services import subledger_check_service as slc
    eid = await pt_uji("G6D7D")
    hari = datetime.date.fromisoformat(HARI_INI)
    lalu = (hari - datetime.timedelta(days=30)).isoformat()
    terbit = (hari - datetime.timedelta(days=45)).isoformat()
    cus, pen = _id("cus"), _id("pen")
    await db.customers.insert_one({"id": cus, "name": "Toko Denda", "entity_id": eid, "status": "active"})   # FIXTURE
    await db.penalties.insert_one({"id": pen, "number": "DND-G6D7-L", "customer_id": cus, "entity_id": eid,
                                   "status": "paid", "amount": 20_000.0, "paid_amount": 20_000.0})
    await gl.post_penalty_issue(penalty_id=pen, entity_id=eid, amount=20_000, date=f"{terbit}T10:00:00")
    await gl.post_penalty_payment(penalty_id=pen, entity_id=eid, amount=20_000, date=now_iso())
    with pytest.raises(ValueError, match="hari ini"):
        await slc.periksa(eid, lalu, simpan=False)
    assert (await slc.periksa(eid, HARI_INI, simpan=False))["status"] == "hijau"
    butir = await slc.butir_tutup_buku(eid, lalu)
    assert butir["status"] == "ok" and "per hari ini" in butir["detail"], butir


async def test_G6D_T7_U12_pembalik_jurnal_manual_ikut_sebab_manual(db):
    """Probe P5: jurnal manual lama ke piutang / hutang lalu dibalik manual (PK-10 `reversal`, diizinkan untuk jurnal
    manual) → pembalik ikut sebab jurnal manual (piutang: daftar INV-BAL-02; buku lain: "jurnal manual"); pasangan
    jurnal-pembalik tanpa pihak saling meniadakan → hijau, bukan merah."""
    from services import customer_balance_service as cbs
    from services import gl_service as gl
    from services import subledger_check_service as slc
    eid = await pt_uji("G6D7E")
    for debit, kredit in (("1-1200", "4-9000"), ("6-4000", "2-1100")):
        je = await gl._insert_entry(lines=[{"account_code": debit, "debit": 100_000, "credit": 0},   # noqa: SLF001
                                           {"account_code": kredit, "debit": 0, "credit": 100_000}],
                                    description="manual lama", date=now_iso(), source_type="manual", source_id="",
                                    entity_id=eid, created_by="uji")   # FIXTURE
        await gl.reverse_entry(je["id"], HARI_INI, "koreksi jurnal lama", {"id": "u", "name": "uji"})
    hasil = await slc.periksa(eid, simpan=False)
    for nama in ("piutang", "hutang_usaha"):
        b = _buku(hasil, nama)
        assert (b["status"], b["selisih"], b["tak_terjelaskan"], b["terjelaskan"], b["tanpa_pihak"]["jumlah"]) == (
            "hijau", 0, 0, [], 0), b
    assert (await cbs.reconcile_gl(eid))["unexplained"] == 0


async def test_G6D_T7_U13_semua_PT_job_terisolasi_dan_hanya_merah_diberitahukan(klien, db, kepala_admin, monkeypatch,
                                                                                pt):
    """Brief U6 (mode Semua PT: GET daftar per PT, POST 400) + minor tinjauan: satu PT yang gagal diperiksa tidak
    menghentikan job; PT kuning tidak diberi tahu (hanya merah)."""
    from services import subledger_check_service as slc
    h = {**kepala_admin, "X-Entity-Id": "all"}
    r = await klien.get("/api/finance/subledger-check", headers=h)
    assert r.status_code == 200 and len({i["entity_id"] for i in r.json()["items"]}) >= 1, r.text
    r = await klien.post("/api/finance/subledger-check/run", headers=h)
    # pagar tulis mode Semua PT aplikasi (409) menjawab lebih dulu; router sendiri menolak 400 bila lolos
    assert r.status_code in (400, 409) and "Pilih satu" in r.json()["detail"], r.text
    kuning = await pt_uji("G6D7F")
    await db.customers.insert_one({"id": _id("cus"), "name": "Toko F", "entity_id": kuning, "status": "active"})
    from services import gl_service as gl
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": 5_000, "credit": 0},   # noqa: SLF001 FIXTURE
                                  {"account_code": "4-9000", "debit": 0, "credit": 5_000}],
                           description="manual", date=now_iso(), source_type="manual", source_id="", entity_id=kuning,
                           created_by="uji")
    asli = slc.periksa

    async def _kadang_rusak(eid, *a, **kw):
        if eid == "ent_kanda":
            raise RuntimeError("rusak (uji)")
        return await asli(eid, *a, **kw)
    monkeypatch.setattr(slc, "periksa", _kadang_rusak)
    hasil = await slc.job_cek_buku_pembantu()
    assert "ent_kanda" in hasil["gagal"] and pt["eid"] in hasil["tidak_cocok"] and kuning in hasil["tidak_cocok"]
    assert await db.notifications.count_documents({"type": "subledger_mismatch", "entity_id": kuning}) == 0
    assert (await db.subledger_checks.find_one({"entity_id": kuning}, {"_id": 0}))["status"] == "kuning"
