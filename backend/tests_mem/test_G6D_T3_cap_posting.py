"""G6-D T3 (kartu pihak Bagian 4, E8; rancangan §6 "Tulis baru (satu pintu)", 08-NL-10) — pintu posting mencap ID pihak.

`gl_service._insert_entry` (satu pintu jurnal otomatis) mencap baris akun pihak sesudah pemetaan akun: `party_type`,
`party_id`, `party_src` (`pemanggil` | `dokumen`), `party_status` (`ada` | `belum` | `campuran` | `tak_terdaftar`).
Pemeta yang gagal tidak menggagalkan posting. Pengaturan `gl.pihak_wajib_akun_kontrol` (`laporkan` bawaan | `tolak`):
`tolak` → baris akun WAJIB tanpa pihak = jurnal gagal (dokumen masuk Posting Gagal); reklas pindah saldo (`campuran`)
tidak ditolak. Pembalik (P7) menyalin pihak baris asal. Saldo kredit: jurnal terbit sebelum dokumennya → pelanggan dari
pemanggil di baris (`party_src="pemanggil"`) + `ref.customer_id`.

Persiapan: PT `ent_ksc`/`ent_kanda`; rekening transfer = ALUR `POST /api/bank-accounts`; pelanggan, pemasok, tagihan =
FIXTURE (+ `gl_service.post_vendor_bill`); kwitansi titipan & bayar tagihan = ALUR API.

Hitung tangan:
  U1  titipan transfer Rp 250.000 → jurnal kas Dr rekening / Cr 2-1400 250.000 → baris 2-1400 pelanggan C (dokumen).
  U2  tagihan Rp 400.000 (Cr 2-1100) dibayar Rp 450.000 "jadi uang muka" → kas tagihan Dr 2-1100 400.000 + kas uang muka
      Dr 1-1400 50.000 (PT belum pindah) → baris 2-1100 & 1-1400 pemasok S.
  U3  tambah saldo kredit Rp 75.000 → Cr 2-1450 75.000 → pelanggan C.

    python -m pytest backend/tests_mem/test_G6D_T3_cap_posting.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
HARI_INI = tanggal_buku()
CUS, SUP, SUP2 = "cus_g6d3", "sup_g6d3", "sup_g6d3_b"
K = "gl.pihak_wajib_akun_kontrol"


def _id(awal: str) -> str:
    return f"{awal}_g6d3_{uuid.uuid4().hex[:8]}"


def _tagihan(bid: str, total: float, sup: str = SUP) -> dict:
    return {"id": bid, "bill_number": bid.upper().replace("_", "-"), "entity_id": KSC, "supplier_id": sup,
            "supplier_name": "Pemasok G6D3", "status": "posted", "grand_total": float(total), "subtotal": float(total),
            "amount_paid": 0.0, "payments": [], "timeline": [], "po_id": None, "bill_date": HARI_INI,
            "created_at": now_iso()}


def _pihak(ln: dict) -> tuple:
    return tuple(ln.get(k) for k in ("party_type", "party_id", "party_src", "party_status"))


@pytest.fixture(scope="module")
async def dunia(klien, db, kepala_admin):
    from services import amendment_service
    await amendment_service.ensure_reasons()
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "holder_name": "PT Kain Suka Cita", "entity_id": KSC,
        "name": "BCA G6D3", "account_number": "553-000-0001", "default_receiving_methods": ["transfer"]})
    assert r.status_code == 200, r.text
    await db.customers.insert_one({"id": CUS, "name": "Toko G6D3", "entity_id": KSC, "status": "active"})  # FIXTURE
    for sid in (SUP, SUP2):
        await db.suppliers.insert_one({"id": sid, "name": f"Pemasok {sid}", "code": sid.upper(), "entity_id": KSC,
                                       "status": "active", "advance_balance": 0.0, "payment_term_code": "NET30"})
    return {"rek": r.json()["id"]}


async def test_G6D_T3_U1_kwitansi_titipan_berpihak(klien, db, kepala_admin, dunia):
    r = await klien.post("/api/ar-receipts", headers=kepala_admin, json={
        "customer_id": CUS, "amount": 250_000, "method": "transfer", "entity_id": KSC, "reference_no": "TRF-G6D3-1",
        "notes": "uji G6-D T3", "jadikan_titipan": True})
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"ref_type": "ar_receipt", "ref_id": r.json()["id"]}, {"_id": 0})
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    b = {ln["account_code"]: ln for ln in je["lines"]}
    assert _pihak(b["2-1400"]) == ("pelanggan", CUS, "dokumen", "ada"), b["2-1400"]
    bukan = [ln for ln in je["lines"] if ln["account_code"] != "2-1400"]
    assert bukan and not any(k.startswith("party_") for ln in bukan for k in ln)   # akun kas tidak dicap


async def test_G6D_T3_U2_tagihan_dan_bayar_lebih_berpihak(klien, db, kepala_admin, dunia):
    from services import gl_service as gl
    b = _tagihan(_id("vb"), 400_000)
    await db.vendor_bills.insert_one(dict(b))
    je = await gl.post_vendor_bill(b)
    assert _pihak(next(ln for ln in je["lines"] if ln["account_code"] == "2-1100")) == ("pemasok", SUP, "dokumen", "ada")
    r = await klien.post(f"/api/vendor-bills/{b['id']}/pay", headers={**kepala_admin, "Idempotency-Key": _id("k")},
                         json={"amount": 450_000, "paid_at": HARI_INI, "bank_account_id": dunia["rek"],
                               "variance": {"kind": "ap_advance", "reason_code": "supplier_advance", "note": "uji"}})
    assert r.status_code == 200, r.text
    kas = [t async for t in db.cash_transactions.find({"ref_id": b["id"]}, {"_id": 0, "id": 1, "ref_type": 1})]
    assert {t["ref_type"] for t in kas} == {"vendor_bill", "ap_advance"}
    for t in kas:
        j = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": t["id"]}, {"_id": 0})
        kode = "2-1100" if t["ref_type"] == "vendor_bill" else "1-1400"
        ln = next(x for x in j["lines"] if x["account_code"] == kode)
        assert (ln["party_type"], ln["party_id"], ln["party_status"]) == ("pemasok", SUP, "ada"), (t, ln)


async def test_G6D_T3_U3_saldo_kredit_pelanggan_dari_pemanggil(db, dunia):
    """Sesuaikan & tebus saldo kredit: jurnal terbit SEBELUM baris buku/dokumennya → pihak dari pemanggil
    (`party_src="pemanggil"`) pada baris 2-1450 dan lawannya yang berakun pihak (piutang / uang muka pelanggan)."""
    from services import store_credit_service as scs
    e = await scs.adjust(customer_id=CUS, entity_id=KSC, amount_signed=75_000, note="uji G6-D T3", actor={"name": "uji"})
    je = await db.journal_entries.find_one({"id": e["journal_entry_id"]}, {"_id": 0})
    ln = next(x for x in je["lines"] if x["account_code"] == "2-1450")
    assert _pihak(ln) == ("pelanggan", CUS, "pemanggil", "ada"), ln
    assert je["ref"]["customer_id"] == CUS
    # tebus untuk pesanan belum terkirim (Dr 2-1450 / Cr 2-1400 uang muka pesanan)
    so = {"id": _id("so"), "number": "SO-G6D3-TEBUS", "entity_id": KSC, "customer_id": CUS, "customer_name": "Toko",
          "status": "confirmed", "grand_total": 50_000.0, "total_amount": 50_000.0, "ppn_amount": 0.0, "payments": [],
          "paid_total": 0.0, "payment_status": "unpaid", "payment_term_code": "NET30", "payment_term_days": 30,
          "items": [], "created_at": now_iso(), "confirmed_at": now_iso()}
    await db.sales_orders.insert_one(dict(so))   # FIXTURE
    red = await scs.redeem(customer_id=CUS, entity_id=KSC, amount=50_000,
                           allocations=[{"order_id": so["id"], "amount": 50_000}], actor={"name": "uji"})
    je = await db.journal_entries.find_one({"source_type": "store_credit_redeem", "source_id": red["id"]}, {"_id": 0})
    berpihak = {ln["account_code"]: _pihak(ln) for ln in je["lines"]}
    assert berpihak == {"2-1450": ("pelanggan", CUS, "pemanggil", "ada"),
                        "2-1400": ("pelanggan", CUS, "pemanggil", "ada")}, je["lines"]


async def test_G6D_T3_U2b_ump_dibayar_berpihak(klien, db, kepala_admin, dunia):
    """Brief U2: bayar Uang Muka Pemasok (UMP) → kas Dr akun uang muka (1-1400 sampai PT pindah saldo) berpihak P."""
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_jenis": "pemasok", "pihak_id": SUP, "amount": 120_000, "alasan": "DP pesanan benang G6-D T3"})
    assert r.status_code == 200, r.text
    uid = r.json()["id"]
    assert (await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)).status_code == 200
    r = await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin, json={
        "account_id": dunia["rek"], "txn_date": HARI_INI, "method": "transfer"})
    assert r.status_code == 200 and r.json()["gl_status"] == "posted", r.text
    kas = await db.cash_transactions.find_one({"ref_type": "supplier_prepayment", "ref_id": uid}, {"_id": 0})
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    ln = next(x for x in je["lines"] if x["account_code"] == r.json()["akun_kode"])
    assert r.json()["akun_kode"] in ("1-1400", "1-1410") and _pihak(ln) == ("pemasok", SUP, "dokumen", "ada"), ln


async def test_G6D_T3_U4b_pembalik_dialihkan_ke_1410_membawa_pemasok(db, dunia, monkeypatch):
    """Brief U4 (probe P4): batal kas uang muka pemasok LAMA (1-1400, tanpa bidang pihak) sesudah PT memindah saldo uang
    muka pemasok → baris pembalik dialihkan ke 1-1410 dan membawa pemasok P dari dokumen."""
    from services import gl_service as gl
    from services import supplier_advance_mode as mode
    vb, txn = _id("vb"), _id("cash")
    await db.vendor_bills.insert_one(_tagihan(vb, 1_000))   # FIXTURE
    await db.cash_transactions.insert_one({"id": txn, "entity_id": KSC, "ref_type": "ap_advance", "ref_id": vb,
                                           "direction": "out", "amount": 500.0})
    je = await gl._insert_entry(lines=[{"account_code": "1-1400", "debit": 500, "credit": 0},   # noqa: SLF001
                                       {"account_code": "1-1100", "debit": 0, "credit": 500}],
                                description="kas uang muka", date=now_iso(), source_type="cash_transaction",
                                source_id=txn, entity_id=KSC, created_by="uji")
    await db.journal_entries.update_one({"id": je["id"]}, {"$unset": {   # jurnal LAMA (pra-G6-D)
        "lines.0.party_type": "", "lines.0.party_id": "", "lines.0.party_src": "", "lines.0.party_status": ""}})

    async def _sejak(eid):
        return "9999-12-31T00:00:00"

    async def _aktif(eid):
        return True
    monkeypatch.setattr(mode, "aktif_sejak", _sejak)
    monkeypatch.setattr(mode, "aktif", _aktif)
    rev = (await gl.reverse_document("cash_transaction", txn, reason="uji batal", rev_suffix="_void"))[0]
    assert [(ln["account_code"], ln["credit"]) + _pihak(ln) for ln in rev["lines"]][0] == (
        "1-1410", 500.0, "pemasok", SUP, "dokumen", "ada"), rev["lines"]


async def test_G6D_T3_U4_pembalik_menyalin_pihak_baris_asal(db, dunia):
    from services import gl_service as gl
    b = _tagihan(_id("vb"), 10_000)                 # dokumen milik SUP, baris diberi SUP2 oleh pemanggil
    await db.vendor_bills.insert_one(dict(b))
    asal = await gl._insert_entry(   # noqa: SLF001
        lines=[{"account_code": "1-1300", "debit": 10_000, "credit": 0},
               {"account_code": "2-1100", "debit": 0, "credit": 10_000, "party_type": "pemasok", "party_id": SUP2}],
        description="uji", date=now_iso(), source_type="vendor_bill", source_id=b["id"], entity_id=KSC,
        created_by="uji")
    assert _pihak(asal["lines"][1]) == ("pemasok", SUP2, "pemanggil", "ada")
    rev = (await gl.reverse_document("vendor_bill", b["id"], reason="uji G6-D T3"))[0]
    ln = next(x for x in rev["lines"] if x["account_code"] == "2-1100")
    assert (ln["debit"], ln["party_type"], ln["party_id"]) == (10_000, "pemasok", SUP2), ln


async def test_G6D_T3_U5_pemeta_gagal_jurnal_tetap_terbit(db, dunia, monkeypatch):
    from services import gl_service as gl
    from services import party_resolver as pr

    async def _rusak(*a, **kw):
        raise RuntimeError("pemeta rusak (uji)")
    for nama in ("pihak_jurnal", "cap_baris"):
        monkeypatch.setattr(pr, nama, _rusak)
        b = _tagihan(_id("vb"), 1_000)
        await db.vendor_bills.insert_one(dict(b))
        je = await gl.post_vendor_bill(b)
        ln = next(x for x in je["lines"] if x["account_code"] == "2-1100")
        assert ln["party_status"] == "belum" and not ln.get("party_id"), (nama, ln)
        monkeypatch.undo()


async def test_G6D_T3_U6_tolak_hanya_baris_wajib_tanpa_pihak(db, dunia):
    from services import config_resolver as cfg
    from services import gl_service as gl
    await cfg.set_value(K, "tolak", scope_type="entity", scope_id=KSC, reason="uji G6-D T3")
    try:
        txn = _id("cash")
        await db.cash_transactions.insert_one({"id": txn, "entity_id": KSC, "ref_type": "", "amount": 5_000})  # FIXTURE

        async def _kas():
            return await gl._insert_entry(   # noqa: SLF001
                lines=[{"account_code": "1-1100", "debit": 5_000, "credit": 0},
                       {"account_code": "1-1200", "debit": 0, "credit": 5_000}],
                description="uji kas tanpa dokumen", date=now_iso(), source_type="cash_transaction", source_id=txn,
                entity_id=KSC, created_by="uji")
        hasil = await gl.post_durable("cash_transactions", txn, _kas, source_type="cash_transaction", source_id=txn)
        assert hasil["gl_status"] == "failed" and "1-1200" in hasil["gl_error"], hasil
        assert await db.journal_entries.count_documents({"source_type": "cash_transaction", "source_id": txn}) == 0
        assert (await db.cash_transactions.find_one({"id": txn}, {"_id": 0}))["gl_status"] == "failed"
        # reklas pindah saldo (satu baris semua pemasok) = campuran: tetap terbit
        je = await gl._insert_entry(   # noqa: SLF001
            lines=[{"account_code": "1-1410", "debit": 7_000, "credit": 0, "fixed_account": True},
                   {"account_code": "1-1400", "debit": 0, "credit": 7_000, "fixed_account": True}],
            description="uji reklas", date=now_iso(), source_type="pindah_uang_muka_pemasok", source_id=_id("usl"),
            entity_id=KSC, created_by="uji")
        assert je["lines"][0]["party_status"] == "campuran"
        # PT lain (laporkan): jurnal yang sama terbit, baris `belum`
        je = await gl._insert_entry(   # noqa: SLF001
            lines=[{"account_code": "1-1100", "debit": 5_000, "credit": 0},
                   {"account_code": "1-1200", "debit": 0, "credit": 5_000}],
            description="uji", date=now_iso(), source_type="cash_transaction", source_id=_id("cash"),
            entity_id=KANDA, created_by="uji")
        assert je["lines"][1]["party_status"] == "belum" and je["lines"][1]["party_type"] == "pelanggan"
        # ulang sesudah dokumen diperbaiki (kas menunjuk kwitansi pelanggan) → terbit berpihak
        rc = _id("arc")
        await db.ar_receipts.insert_one({"id": rc, "number": "AR-G6D3", "customer_id": CUS, "entity_id": KSC})
        await db.cash_transactions.update_one({"id": txn}, {"$set": {"ref_type": "ar_receipt", "ref_id": rc}})
        hasil = await gl.post_durable("cash_transactions", txn, _kas, source_type="cash_transaction", source_id=txn)
        assert hasil["gl_status"] == "posted", hasil
    finally:
        await cfg.clear_layer(K, scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan uji G6-D T3")


async def test_G6D_T3_U7_putaran_t1_config(klien, kepala_admin):
    import config_registry as registry
    from services.config_resolver import value_of
    e = registry.require(K)
    assert (e["type"], e["default"], e["scopes"], e["permission"], e["bertanggal"]) == (
        "enum", "laporkan", ["global", "entity"], ["settings", "manage"], False)
    assert (e["group"], e["section"]) == ("pajak-pembukuan", "buku-pembantu")

    async def _put(v, scope_type="global", scope_id="", harap=200):
        r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
            "key": K, "value": v, "scope_type": scope_type, "scope_id": scope_id, "reason": "uji G6-D T3"}]})
        assert r.status_code == harap, r.text
    await _put("tolak")
    assert await value_of(K, {"entity_id": KSC}) == "tolak"
    await _put("laporkan", "entity", KANDA)
    assert await value_of(K, {"entity_id": KANDA}) == "laporkan" and await value_of(K, {"entity_id": KSC}) == "tolak"
    await _put("abc", harap=400)
    for body in ({"key": K, "scope_type": "entity", "scope_id": KANDA, "reason": "pulihkan uji G6-D T3"},):
        r = await klien.post("/api/config/values/clear", headers=kepala_admin, json=body)
        assert r.status_code == 200, r.text
    r = await klien.post("/api/config/values/reset", headers=kepala_admin, json={
        "key": K, "scope_type": "global", "reason": "pulihkan uji G6-D T3"})
    assert r.status_code == 200, r.text
    assert await value_of(K, {"entity_id": KSC}) == "laporkan"


# ─── Putaran perbaikan 1 — pembalik tidak ditolak `tolak` dan mewarisi pihak/status baris asal (tinjauan T3 I1) ─────
async def _tolak(nyala: bool):
    from services import config_resolver as cfg
    if nyala:
        await cfg.set_value(K, "tolak", scope_type="entity", scope_id=KSC, reason="uji G6-D T3 P1")
    else:
        await cfg.clear_layer(K, scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan uji G6-D T3 P1")


async def test_G6D_T3_U8_pembalikan_manual_jurnal_manual_lama_saat_tolak(db, dunia):
    """Probe P1: jurnal `manual` LAMA (pra-G6-D, tanpa bidang pihak) ke 1-1200 boleh dibalik manual (PK-36) — `tolak`
    tidak menolak pembaliknya; baris 1-1200 pembalik mewarisi status `belum`."""
    from services import gl_service as gl
    jid = _id("je")
    await db.journal_entries.insert_one({   # FIXTURE jurnal lama
        "id": jid, "number": "JE-G6D3-LAMA", "date": HARI_INI, "description": "manual lama", "source_type": "manual",
        "source_id": "", "lines": [{"account_code": "1-1200", "debit": 1000.0, "credit": 0.0, "description": "x"},
                                   {"account_code": "4-9000", "debit": 0.0, "credit": 1000.0, "description": "x"}],
        "total_debit": 1000.0, "total_credit": 1000.0, "status": "posted", "entity_id": KSC, "created_at": now_iso()})
    await _tolak(True)
    try:
        rev = await gl.reverse_entry(jid, HARI_INI, "uji balik manual lama", {"name": "uji"})
    finally:
        await _tolak(False)
    ln = next(x for x in rev["lines"] if x["account_code"] == "1-1200")
    assert (ln["credit"], ln["party_status"], ln.get("party_id")) == (1000.0, "belum", None), ln


async def test_G6D_T3_U9_batal_dokumen_jurnal_belum_saat_tolak(db, dunia):
    """Probe P2: jurnal kas ber-baris `belum` (terbit saat `laporkan`), PT lalu `tolak` → batal dokumen
    (`reverse_document`) tetap terjurnal; pembalik mewarisi `belum`; pihak pemanggil & `campuran` diwarisi apa adanya."""
    from services import gl_service as gl
    txn = _id("cash")
    await db.cash_transactions.insert_one({"id": txn, "entity_id": KSC, "ref_type": "", "amount": 5_000})  # FIXTURE
    asal = await gl._insert_entry(   # noqa: SLF001
        lines=[{"account_code": "1-1100", "debit": 5_000, "credit": 0},
               {"account_code": "1-1200", "debit": 0, "credit": 5_000},
               {"account_code": "2-1100", "debit": 0, "credit": 0.01, "party_type": "pemasok", "party_id": SUP2},
               {"account_code": "1-1100", "debit": 0.01, "credit": 0}],
        description="kas tanpa dokumen", date=now_iso(), source_type="cash_transaction", source_id=txn,
        entity_id=KSC, created_by="uji")
    assert [ln.get("party_status") for ln in asal["lines"]] == [None, "belum", "ada", None]
    usl = _id("usl")
    reklas = await gl._insert_entry(   # noqa: SLF001
        lines=[{"account_code": "1-1410", "debit": 7_000, "credit": 0, "fixed_account": True},
               {"account_code": "1-1400", "debit": 0, "credit": 7_000, "fixed_account": True}],
        description="uji reklas", date=now_iso(), source_type="pindah_uang_muka_pemasok", source_id=usl,
        entity_id=KSC, created_by="uji")
    await _tolak(True)
    try:
        rev = (await gl.reverse_document("cash_transaction", txn, reason="uji batal", rev_suffix="_void"))[0]
        rev_reklas = (await gl.reverse_document("pindah_uang_muka_pemasok", usl, reason="uji batal reklas"))[0]
        # jurnal BARU (bukan pembalik) yang sama tetap ditolak
        with pytest.raises(gl.JournalValidationError, match="1-1200"):
            await gl._insert_entry(   # noqa: SLF001
                lines=[{"account_code": "1-1100", "debit": 5_000, "credit": 0},
                       {"account_code": "1-1200", "debit": 0, "credit": 5_000}],
                description="kas tanpa dokumen", date=now_iso(), source_type="cash_transaction", source_id=_id("cash"),
                entity_id=KSC, created_by="uji")
    finally:
        await _tolak(False)
    assert [(ln["account_code"], ln.get("party_status"), ln.get("party_id"), ln.get("party_src"))
            for ln in rev["lines"]] == [("1-1100", None, None, None), ("1-1200", "belum", None, None),
                                        ("2-1100", "ada", SUP2, "pemanggil"), ("1-1100", None, None, None)]
    assert (await db.journal_entries.find_one({"id": asal["id"]}, {"_id": 0}))["reversed_by_entry_id"] == rev["id"]
    assert rev_reklas["lines"][0]["party_status"] == "campuran" and reklas["lines"][0]["party_status"] == "campuran"


# ─── Putaran perbaikan 1 — cairkan saldo kredit lewat kasus: buku saldo & kas terjadi bersama atau tidak sama sekali ──
async def _cairkan(klien, kepala_admin, rek: str, cust: str, nominal: float):
    """ALUR: kasus "pengembalian dana ke pelanggan" → aksi `refund_store_credit`. → (kasus, jawaban resolve)."""
    r = await klien.post("/api/finance-cases", headers=kepala_admin, json={
        "case_type": "refund_pelanggan", "amount": nominal, "customer_id": cust, "entity_id": KSC,
        "source": {"kind": "manual", "label": "uji G6-D T3 cairkan"}})
    assert r.status_code == 200, r.text
    case = r.json()
    r = await klien.post(f"/api/finance-cases/{case['id']}/resolve", headers=kepala_admin, json={
        "action": "refund_store_credit", "reason_code": "customer_refund_request", "customer_id": cust,
        "amount": nominal, "account_id": rek})
    return case, r


async def test_G6D_T3_U10_cairkan_saldo_kredit_ditolak_tanpa_sisa(klien, db, kepala_admin, dunia, monkeypatch):
    """Tinjauan T3 I2: `tolak` + pihak tak ditemukan → kas DITOLAK sebelum tersimpan (PERIKSA pihak di pembuat kas);
    buku saldo kredit yang sudah dikurangi dikembalikan; tidak ada kas `failed` yang tak bisa diulang."""
    from services import party_resolver as pr
    from services import store_credit_service as scs
    cust = _id("cus")
    await db.customers.insert_one({"id": cust, "name": "Toko Cair", "entity_id": KSC, "status": "active"})  # FIXTURE
    await scs.issue(customer_id=cust, entity_id=KSC, amount=60_000, ref_type="uji", ref_id=_id("ret"), note="uji")

    async def _tak_ketemu(je, cache, jenis=("pelanggan", "pemasok", "karyawan")):
        return {j: "" for j in jenis}
    monkeypatch.setattr(pr, "pihak_jurnal", _tak_ketemu)
    await _tolak(True)
    try:
        case, r = await _cairkan(klien, kepala_admin, dunia["rek"], cust, 40_000)
    finally:
        await _tolak(False)
    assert r.status_code in (400, 409), r.text
    assert "2-1450" in r.text and "tanpa pihak" in r.text, r.text
    assert await scs.balance(cust, KSC) == 60_000                                  # saldo kembali utuh
    assert await db.cash_transactions.count_documents({"ref_id": case["id"]}) == 0  # tidak ada kas tertinggal
    assert await db.journal_entries.count_documents({"ref.reverses_entry_id": {"$exists": False},
                                                     "lines.account_code": "2-1450", "source_id": case["id"]}) == 0


async def test_G6D_T3_U11_cairkan_saldo_kredit_berpihak_saat_tolak(klien, db, kepala_admin, dunia):
    """Alur sah saat `tolak`: kas + jurnal Dr 2-1450 berpihak pelanggan kasus (kas menyimpan `customer_id`)."""
    from services import store_credit_service as scs
    cust = _id("cus")
    await db.customers.insert_one({"id": cust, "name": "Toko Cair 2", "entity_id": KSC, "status": "active"})
    await scs.issue(customer_id=cust, entity_id=KSC, amount=60_000, ref_type="uji", ref_id=_id("ret"), note="uji")
    await _tolak(True)
    try:
        case, r = await _cairkan(klien, kepala_admin, dunia["rek"], cust, 40_000)
    finally:
        await _tolak(False)
    assert r.status_code == 200, r.text
    assert await scs.balance(cust, KSC) == 20_000
    kas = await db.cash_transactions.find_one({"ref_type": "finance_case", "ref_id": case["id"]}, {"_id": 0})
    assert kas["customer_id"] == cust and kas["gl_status"] == "posted", kas
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    ln = next(x for x in je["lines"] if x["account_code"] == "2-1450")
    assert _pihak(ln) == ("pelanggan", cust, "dokumen", "ada"), ln
