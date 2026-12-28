"""PP-13 — nota debit dan uang muka selalu ditawarkan saat membayar (PG-511, 519, 521, 522, 816, 1123, 1129).

Dunia uji: tagihan Rp 2.000.000, nota debit retur Rp 400.000, uang muka Rp 1.000.000. Kas yang keluar harus Rp 600.000 dari pintu mana pun."""
import pytest

from core_utils import now_iso
from pembantu_pp12 import HUTANG, KSC, hari, uid

pytestmark = pytest.mark.anyio
JT = 1_000_000
NOTA, MUKA, NILAI, KAS = 400_000, JT, 2 * JT, 600_000


async def _jurnal(db, tipe, sid, *baris):
    await db.journal_entries.insert_one({"id": uid("je"), "number": uid("JE").upper(), "entity_id": KSC, "status": "posted", "source_type": tipe, "source_id": sid,
                                         "date": now_iso(), "lines": [{"account_code": a, "debit": d, "credit": k} for a, d, k in baris]})


async def buat_tagihan(db, sup, nilai=NILAI, **isi):
    bid = uid("vb")
    await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted", "supplier_id": sup, "supplier_name": "Pemasok PP-13",
                                      "grand_total": nilai, "amount_paid": 0, "payments": [], "po_id": "", "bill_date": hari(-20), "due_date": hari(10), "bill_type": "",
                                      "created_at": now_iso(), "timeline": [], **isi})
    await _jurnal(db, "vendor_bill", bid, ("2-1150", nilai, 0), (HUTANG, 0, nilai))
    return bid


async def buat_nota(db, sup, nilai=NOTA, **isi):
    rid = uid("ret")
    await db.purchase_returns.insert_one({"id": rid, "number": rid.upper(), "debit_note_number": "DN" + rid[-8:].upper(), "entity_id": KSC, "supplier_id": sup,
                                          "status": "approved", "supplier_outcome": "ap_credit", "ap_basis": "hutang", "grand_total": nilai, "total_amount": nilai,
                                          "approved_at": hari(-5), "created_at": hari(-5), **isi})
    await _jurnal(db, "purchase_return", rid, (HUTANG, nilai, 0), ("1-1300", 0, nilai))
    return rid


@pytest.fixture
async def d(klien, db, kepala_admin):
    from services import amendment_service as ams
    await ams.ensure_reasons()
    sup, rek = uid("sup"), uid("rek")
    await db.suppliers.insert_one({"id": sup, "code": sup.upper(), "name": "Pemasok PP-13", "entity_id": KSC, "status": "active"})
    await db.bank_accounts.insert_one({"id": rek, "name": "Bank PP-13", "entity_id": KSC, "account_type": "bank", "cash_type": "kas_besar", "is_active": True,
                                       "opening_balance": 0})

    async def muka(nominal=MUKA):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={"pihak_id": sup, "amount": nominal, "alasan": "uji PP-13 uang muka"})
        u = r.json()["id"]
        for langkah, isi in (("submit", {}), ("approve", {}), ("pay", {"account_id": rek, "txn_date": hari(-10)})):
            r = await klien.post(f"/api/supplier-prepayments/{u}/{langkah}", headers=kepala_admin, json=isi)
            assert r.status_code == 200, r.text
        return u
    return {"db": db, "k": klien, "h": kepala_admin, "sup": sup, "rek": rek, "muka": muka}


async def _lengkap(d):
    """(tagihan, nota debit, uang muka)."""
    return await buat_tagihan(d["db"], d["sup"]), await buat_nota(d["db"], d["sup"]), await d["muka"]()


async def bayar(d, bid, jumlah, kunci="", **isi):
    return await d["k"].post(f"/api/vendor-bills/{bid}/pay", headers={**d["h"], "Idempotency-Key": kunci or uid("k")},
                             json={"amount": jumlah, "paid_at": hari(), "bank_account_id": d["rek"], **isi})


async def buat_kontrabon(d, *bids, sampai="approve", potongan=()):
    k, h = d["k"], d["h"]
    r = await k.post("/api/contra-bons", headers=h, json={"supplier_id": d["sup"], "entity_id": KSC, "bills": [{"bill_id": b} for b in bids]})
    assert r.status_code == 200, r.text
    cb = r.json()["id"]
    for jenis, ref in potongan:
        r = await k.post(f"/api/contra-bons/{cb}/deductions", headers=h, json={"kind": jenis, "ref_id": ref})
        assert r.status_code == 200, r.text
    for langkah in ("submit", "verify", "approve"):
        if sampai == "draft":
            break
        r = await k.post(f"/api/contra-bons/{cb}/{langkah}", headers=h, json={})
        assert r.status_code == 200, (langkah, r.text)
    return cb


async def bayar_cb(d, cb, kunci="", **isi):
    return await d["k"].post(f"/api/contra-bons/{cb}/pay", headers={**d["h"], "Idempotency-Key": kunci or uid("k")},
                             json={"bank_account_id": d["rek"], "paid_at": hari(), **isi})


async def kas_keluar(db, sup, sejak):
    return round(sum([float(c["amount"]) async for c in db.cash_transactions.find({"account_id": sejak, "direction": "out", "status": {"$ne": "void"},
                                                                                  "ref_type": {"$ne": "supplier_prepayment"}})]), 2)


async def selisih_hutang(db):
    """Buku besar hutang dikurangi buku pembantunya (0 = cocok)."""
    from routers.vendor_bills import _ap_reconciliation
    from services.vendor_bill_service import open_payables
    from core_utils import to_cents
    sen = sum(to_cents(x["fin"]["outstanding"]) for x in await open_payables({"entity_id": KSC}) if x["jenis"] == "tagihan" and (x["bill"].get("ap_ledger") or "") != "biaya")
    return (await _ap_reconciliation([KSC], sen))["unexplained"]


async def mutasi(d, nominal):
    lid = uid("bsl")
    await d["db"].bank_statement_lines.insert_one({"id": lid, "bank_account_id": d["rek"], "entity_id": KSC, "direction": "out", "amount": nominal, "status": "unmatched",
                                                  "stmt_date": hari(), "description": "TRF PEMASOK PP-13", "created_at": now_iso()})
    return lid


# ═══ Lima pintu, satu kas ════════════════════════════════════════════════════════════════════════════════════════════
async def _satu_tagihan(d, bid):
    u = (await d["k"].get(f"/api/supplier-prepayments/tersedia?bill_id={bid}&amount=0", headers=d["h"])).json()
    assert (u["nota_debit"]["usulan"], u["usulan"]) == (NOTA, MUKA), u
    return await bayar(d, bid, NILAI - u["nota_debit"]["usulan"] - u["usulan"], potongan_uang_muka=u["usulan"], potongan_nota_debit=u["nota_debit"]["usulan"])


async def _tanpa_isian(d, bid):   # Bayar beberapa tagihan: kasnya diisi, potongannya usulan server
    return await bayar(d, bid, KAS)


async def _mutasi_tagihan(d, bid):
    return await bayar(d, bid, KAS, bank_line_id=await mutasi(d, KAS))


async def _tanya_kn(d, bid):
    from services import ai_cards

    class Api:
        ctx = type("C", (), {"active_entity_id": KSC})()

        async def call(self, metode, alamat, params=None, json=None, **_k):
            r = await d["k"].request(metode, alamat, headers=d["h"], params=params, json=json)
            assert r.status_code == 200, r.text
            return r.json()
    import unittest.mock as m
    with m.patch.object(ai_cards, "_same_pt", lambda *a, **k: None):
        kartu = await ai_cards._prep_bill_pay(Api(), {"bill_id": bid, "amount": KAS, "bank_account_id": d["rek"], "paid_at": hari()})
    teks = " ".join(str(r.get("label")) for r in kartu["plan"]["rows"])
    assert "Dipotong nota debit" in teks and "Dipotong uang muka" in teks, kartu["plan"]
    _p, isi = ai_cards._build_pay("bill_id")(kartu["args"], kartu["plan"])
    return await d["k"].post(f"/api/vendor-bills/{bid}/pay", headers=d["h"], json=isi)


async def _kontrabon(d, bid):
    cb = await buat_kontrabon(d, bid)
    u = (await d["k"].get(f"/api/contra-bons/{cb}/potongan-tersedia", headers=d["h"])).json()
    assert (u["nota_debit"]["usulan"], u["usulan"]) == (NOTA, MUKA), u
    return await bayar_cb(d, cb)


async def _mutasi_kontrabon(d, bid):
    cb = await buat_kontrabon(d, bid)
    return await d["k"].post(f"/api/contra-bons/{cb}/pay-from-bank-line/{await mutasi(d, KAS)}", headers=d["h"], json={})


@pytest.mark.parametrize("pintu", [_satu_tagihan, _tanpa_isian, _mutasi_tagihan, _tanya_kn, _kontrabon, _mutasi_kontrabon])
async def test_kas_keluar_sama_dari_pintu_mana_pun(db, d, pintu):
    awal = await selisih_hutang(db)
    bid, rid, ump = await _lengkap(d)
    r = await pintu(d, bid)
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert (b["status"], b["amount_paid"], await kas_keluar(db, d["sup"], d["rek"])) == ("paid", NILAI, KAS), b["payments"]
    from services.nota_debit_service import pakaian, tersedia
    from services.supplier_advance_service import uang_muka_tersedia
    x = (await pakaian([rid]))[rid]
    assert (x["dipakai"], x["diterapkan"], (await tersedia(d["sup"], KSC))["tersedia"]) == (NOTA, NOTA, 0)
    assert (await uang_muka_tersedia(KSC, d["sup"], "usaha"))["tersedia"] == 0
    assert await selisih_hutang(db) == awal


# ═══ Aturan potongan nota debit ══════════════════════════════════════════════════════════════════════════════════════
async def test_nota_debit_diturunkan_wajib_alasan_dan_tidak_boleh_lebih(db, d):
    bid, rid, _u = await _lengkap(d)
    r = await bayar(d, bid, JT, potongan_nota_debit=0, potongan_uang_muka=JT)
    assert r.status_code == 400 and "Tidak dipotong nota debit" in r.json()["detail"], r.text
    r = await bayar(d, bid, JT, potongan_nota_debit=NOTA + 1, potongan_uang_muka=0)
    assert r.status_code == 400 and "melebihi" in r.json()["detail"], r.text
    r = await bayar(d, bid, JT, potongan_nota_debit=0, potongan_uang_muka=JT, alasan_potongan="pemasok minta dipotong bulan depan")
    assert r.status_code == 200, r.text
    from services.nota_debit_service import tersedia
    assert (await tersedia(d["sup"], KSC))["tersedia"] == NOTA


async def test_pengaturan_dimatikan_hanya_bila_dipilih(db, d):
    from services import config_resolver as rs
    await rs.set_value("finance.potong_nota_debit_pemasok", False, scope_type="entity", scope_id=KSC, reason="uji PP-13", actor="uji")
    try:
        bid, _rid = await buat_tagihan(db, d["sup"]), await buat_nota(db, d["sup"])
        u = (await d["k"].get(f"/api/supplier-prepayments/tersedia?bill_id={bid}&amount=0", headers=d["h"])).json()
        assert (u["nota_debit"]["usulan"], u["nota_debit"]["tersedia"]) == (0, NOTA)
        r = await bayar(d, bid, NILAI - NOTA, potongan_nota_debit=NOTA)
        assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    finally:
        await rs.set_value("finance.potong_nota_debit_pemasok", True, scope_type="entity", scope_id=KSC, reason="uji PP-13", actor="uji")


async def test_nota_yang_dipotong_sebagian_sisanya_masih_ditawarkan(db, d):
    kecil, besar, rid = await buat_tagihan(db, d["sup"], 150_000), await buat_tagihan(db, d["sup"]), await buat_nota(db, d["sup"])
    assert (await bayar(d, kecil, 0)).status_code == 200   # lunas dari notanya saja, tanpa kas
    u = (await d["k"].get(f"/api/supplier-prepayments/tersedia?bill_id={besar}&amount=0", headers=d["h"])).json()
    assert u["nota_debit"]["usulan"] == NOTA - 150_000
    cb = await buat_kontrabon(d, besar, sampai="draft", potongan=[("purchase_return", rid)])   # pintu kontrabon membaca sisa yang sama
    b = await db.contra_bons.find_one({"id": cb})
    assert b["deductions"][0]["amount"] == NOTA - 150_000


async def test_kontrabon_draf_yang_menahan_potongan_disebut(db, d):
    """PG-1123 — uang muka dan nota debit yang dipegang draf kontrabon tidak hilang diam-diam."""
    bid, rid, ump = await _lengkap(d)
    lain = await buat_tagihan(db, d["sup"])
    cb = await buat_kontrabon(d, lain, sampai="draft", potongan=[("purchase_return", rid), ("supplier_advance", ump)])
    nomor = (await db.contra_bons.find_one({"id": cb}))["number"]
    u = (await d["k"].get(f"/api/supplier-prepayments/tersedia?bill_id={bid}&amount=0", headers=d["h"])).json()
    assert (u["usulan"], u["nota_debit"]["usulan"]) == (0, 0)
    assert sorted((x["jenis"], x["amount"], x["kontrabon"], x["status_label"]) for x in u["ditahan"]) == [
        ("nota_debit", NOTA, nomor, "Draf"), ("uang_muka", MUKA, nomor, "Draf")]


# ═══ Menarik potongan ════════════════════════════════════════════════════════════════════════════════════════════════
async def test_potongan_nota_debit_ditarik_dari_tagihan(db, d):
    awal = await selisih_hutang(db)
    bid, rid = await buat_tagihan(db, d["sup"]), await buat_nota(db, d["sup"])
    assert (await bayar(d, bid, NILAI - NOTA)).status_code == 200
    pay = next(p for p in (await db.vendor_bills.find_one({"id": bid}))["payments"] if p["method"] == "nota_debit:deduction")
    r = await d["k"].post(f"/api/vendor-bills/{bid}/payments/{pay['id']}/void", headers=d["h"], json={"notes": "salah potong nota"})
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    from services.nota_debit_service import tersedia
    assert (b["status"], b["amount_paid"], (await tersedia(d["sup"], KSC))["tersedia"], "saga_lock" in b) == ("posted", NILAI - NOTA, NOTA, False)
    assert await selisih_hutang(db) == awal
    assert (await bayar(d, bid, 0)).status_code == 200   # dipotong lagi dengan benar


@pytest.mark.parametrize("lama", [False, True])
async def test_potongan_kontrabon_ditarik_sesudah_dibayar(db, d, lama):
    """PG-521, PG-816 — pembayarannya nyata dan tetap berlaku; hanya potongan yang salah yang kembali."""
    awal = await selisih_hutang(db)
    bid, rid, ump = await _lengkap(d)
    cb = await buat_kontrabon(d, bid, potongan=[("purchase_return", rid), ("supplier_advance", ump)])
    assert (await bayar_cb(d, cb)).status_code == 200
    if lama:   # kontrabon dari sebelum PP-13: satu pelunasan untuk semua potongannya
        b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
        gabung = [p for p in b["payments"] if p["method"] == "kontrabon:deduction"]
        satu = {**{k: v for k, v in gabung[0].items() if k != "deduction_id"}, "amount": NOTA + MUKA}
        await db.vendor_bills.update_one({"id": bid}, {"$set": {"payments": [satu, *(p for p in b["payments"] if p not in gabung)]}})
    ded = {x["kind"]: x["id"] for x in (await db.contra_bons.find_one({"id": cb}))["deductions"]}
    alamat = f"/api/contra-bons/{cb}/deductions/{ded['purchase_return']}/tarik"
    assert (await d["k"].post(alamat, headers=d["h"], json={"note": ""})).status_code == 400
    # retur yang notanya terpotong: sebabnya menyebut langkah yang bisa dilakukan
    from services.nota_debit_service import tersedia, tolak_bila_terpotong
    assert "Tarik potongan" in await tolak_bila_terpotong(await db.purchase_returns.find_one({"id": rid}))
    r = await d["k"].post(alamat, headers=d["h"], json={"note": "pemasok menolak returnya"})
    assert r.status_code == 200, r.text
    c, b = await db.contra_bons.find_one({"id": cb}, {"_id": 0}), await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert (c["status"], c["totals"]["outstanding"], c["totals"]["paid_total"]) == ("verified", NOTA, KAS)   # nilainya naik: disetujui lagi
    assert (b["status"], b["amount_paid"], c["bills"][0]["settled_amount"]) == ("posted", NILAI - NOTA, NILAI - NOTA)
    assert (await tersedia(d["sup"], KSC))["tersedia"] == NOTA and not await tolak_bila_terpotong(await db.purchase_returns.find_one({"id": rid}))
    assert await selisih_hutang(db) == awal
    # potongan uang mukanya juga bisa: jurnalnya dibalik
    r = await d["k"].post(f"/api/contra-bons/{cb}/deductions/{ded['supplier_advance']}/tarik", headers=d["h"], json={"note": "uang muka milik kontrak lain"})
    assert r.status_code == 200, r.text
    from services.supplier_advance_service import uang_muka_tersedia
    assert (await uang_muka_tersedia(KSC, d["sup"], "usaha"))["tersedia"] == MUKA and await selisih_hutang(db) == awal
    # sisanya dibayar lagi sesudah disetujui: potongan yang benar dipilih saat membayar
    assert (await d["k"].post(f"/api/contra-bons/{cb}/approve", headers=d["h"], json={})).status_code == 200
    r = await bayar_cb(d, cb)
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    assert (await db.vendor_bills.find_one({"id": bid}))["amount_paid"] == NILAI and await kas_keluar(db, d["sup"], d["rek"]) == KAS
    assert await selisih_hutang(db) == awal


async def test_kontrabon_yang_semua_potongannya_ditarik_bisa_dibatalkan(db, d):
    """PG-521 — pembayaran dibatalkan dan potongannya ditarik: kontrabonnya tidak buntu lagi."""
    bid, rid = await buat_tagihan(db, d["sup"]), await buat_nota(db, d["sup"])
    cb = await buat_kontrabon(d, bid, potongan=[("purchase_return", rid)])
    assert (await bayar_cb(d, cb)).status_code == 200
    c = await db.contra_bons.find_one({"id": cb})
    r = await d["k"].post(f"/api/contra-bons/{cb}/payments/{c['payments'][0]['id']}/void", headers=d["h"], json={"note": "salah rekening"})
    assert r.status_code == 200, r.text
    r = await d["k"].post(f"/api/contra-bons/{cb}/deductions/{c['deductions'][0]['id']}/tarik", headers=d["h"], json={"note": "salah nota"})
    assert r.status_code == 200, r.text
    alasan = await db.amendment_reasons.find_one({"applies_to": "contra_bon", "status": {"$ne": "inactive"}})
    r = await d["k"].post(f"/api/contra-bons/{cb}/dispute", headers=d["h"], json={"reason_code": alasan["code"], "note": "salah tagihan"})
    assert r.status_code == 200, r.text
    r = await d["k"].post(f"/api/contra-bons/{cb}/cancel", headers=d["h"], json={"note": "dibuat ulang"})
    assert r.status_code == 200, r.text
    assert (await db.vendor_bills.find_one({"id": bid}))["amount_paid"] == 0


async def test_pesan_melepas_tagihan_menyebut_langkah_yang_benar(db, d):
    """PG-1129 — kontrabon yang sudah disetujui harus disengketakan dulu sebelum bisa dibatalkan."""
    bid = await buat_tagihan(db, d["sup"])
    cb = await buat_kontrabon(d, bid)
    r = await bayar(d, bid, NILAI)
    assert r.status_code == 409 and "sengketakan" in r.json()["detail"], r.text
    draf = await buat_tagihan(db, d["sup"])
    await buat_kontrabon(d, draf, sampai="draft")
    r = await bayar(d, draf, NILAI)
    assert r.status_code == 409 and "sengketakan" not in r.json()["detail"] and "batalkan kontrabon" in r.json()["detail"], r.text
    assert cb


# ═══ Selisih receh ═══════════════════════════════════════════════════════════════════════════════════════════════════
async def test_kurang_bayar_receh_menutup_kontrabon(db, d):
    """PG-522 — toleransi selisih bayar pemasok berlaku sama untuk kontrabon."""
    awal = await selisih_hutang(db)
    a, b = await buat_tagihan(db, d["sup"], JT), await buat_tagihan(db, d["sup"], JT)
    cb = await buat_kontrabon(d, a, b)
    r = await bayar_cb(d, cb, amount=NILAI - 2_000)
    assert r.status_code == 200 and r.json()["status"] == "paid", (r.json().get("status"), r.json().get("totals"))
    assert [(x["status"], x.get("ap_variance_closed") or 0) async for x in db.vendor_bills.find({"id": {"$in": [a, b]}}).sort("ap_variance_closed", 1)] == [("paid", 0), ("paid", 2_000)]
    assert await selisih_hutang(db) == awal
    c = await db.contra_bons.find_one({"id": cb})   # pembayarannya dibatalkan: keputusan recehnya ikut mundur
    r = await d["k"].post(f"/api/contra-bons/{cb}/payments/{c['payments'][0]['id']}/void", headers=d["h"], json={"note": "salah rekening"})
    assert r.status_code == 200, r.text
    c = await db.contra_bons.find_one({"id": cb})
    assert (c["status"], c["totals"]["outstanding"], [x["settled_amount"] for x in c["bills"]]) == ("approved", NILAI, [0, 0])
    assert {(x["status"], x["amount_paid"], x.get("ap_variance_closed") or 0) async for x in db.vendor_bills.find({"id": {"$in": [a, b]}})} == {("posted", 0, 0)}
    assert await selisih_hutang(db) == awal


async def test_lebih_bayar_receh_dari_mutasi_diterima_kontrabon(db, d):
    awal = await selisih_hutang(db)
    bid = await buat_tagihan(db, d["sup"])
    cb = await buat_kontrabon(d, bid)
    lid = await mutasi(d, NILAI + 2_000)
    r = await d["k"].post(f"/api/contra-bons/{cb}/pay-from-bank-line/{lid}", headers=d["h"], json={})
    assert r.status_code == 200 and r.json()["status"] == "paid" and not r.json().get("bank_line_error"), r.text
    assert (await db.bank_statement_lines.find_one({"id": lid}))["status"] == "matched"
    from services.supplier_advance_service import uang_muka_tersedia
    assert (await uang_muka_tersedia(KSC, d["sup"], "usaha"))["tersedia"] == 2_000 and await selisih_hutang(db) == awal
    r = await bayar_cb(d, await buat_kontrabon(d, await buat_tagihan(db, d["sup"])), amount=NILAI + 50_000)
    assert r.status_code == 400 and "melebihi" in r.json()["detail"], r.text


# ═══ Dua orang bersamaan (di memori; MongoDB asli: scripts/uji_mati/potongan_bayar.py) ════════════════════════════════
async def test_dua_tagihan_satu_nota_debit(db, d):
    import asyncio
    a, b, rid = await buat_tagihan(db, d["sup"]), await buat_tagihan(db, d["sup"]), await buat_nota(db, d["sup"])
    hasil = await asyncio.gather(bayar(d, a, NILAI - NOTA, potongan_nota_debit=NOTA), bayar(d, b, NILAI - NOTA, potongan_nota_debit=NOTA))
    from services.nota_debit_service import pakaian
    assert (await pakaian([rid]))[rid]["dipakai"] <= NOTA, [r.text[:200] for r in hasil]
    assert sorted(r.status_code for r in hasil)[0] == 200 and all(r.status_code in (200, 400, 409) for r in hasil)
    assert await kas_keluar(db, d["sup"], d["rek"]) == (NILAI - NOTA) * sum(r.status_code == 200 for r in hasil)


async def test_ditekan_lagi_sesudah_proses_mati_sebelum_niatnya_tersimpan(db, d, monkeypatch):
    """Mati sesudah uang muka dan nota dipesan, sebelum niat bayar tersimpan: penyapu melepas pesanannya, lalu tombol yang sama ditekan lagi."""
    from services import ap_payment_service as aps
    (bid, *_), niat = await _lengkap(d), {}
    asli = aps._lepas_pesanan

    async def catat(kind, target, p, why):
        niat.update(p)
        await asli(kind, target, p, why)
    monkeypatch.setattr(aps, "_lepas_pesanan", catat)

    from services import cash_ledger
    async def mati(_ent):
        raise RuntimeError("prosesnya mati")
    with monkeypatch.context() as m:
        m.setattr(cash_ledger, "next_cash_number", mati)
        try:
            assert (await bayar(d, bid, KAS, "kunci-mati")).status_code >= 500
        except RuntimeError:
            pass
    assert niat["pemakaian_id"] and niat["nota_id"]
    await db.idempotency_keys.delete_many({})   # kunci kirim ulangnya sudah lewat waktu
    r = await bayar(d, bid, KAS, "kunci-mati")
    assert r.status_code == 200, r.text
    assert sorted(p["amount"] for p in (await db.vendor_bills.find_one({"id": bid}))["payments"]) == sorted([NOTA, MUKA, KAS])
    assert await db.nota_debit_pemakaian.count_documents({"dokumen_id": bid, "status": "diterapkan"}) == 1
    assert await selisih_hutang(db) == 0


async def test_tarik_potongan_kontrabon_menarik_uang_muka_dari_kelebihannya(db, d):
    """Tagihannya turun sesudah dilunasi kontrabon dan kelebihannya sudah dijadikan uang muka: menarik potongan ikut menarik uang muka itu,
    dan ditolak bila uang mukanya sudah dipakai."""
    bid, _nota, ump = await _lengkap(d)
    cb = await buat_kontrabon(d, bid, potongan=[("supplier_advance", ump)])
    r = await bayar_cb(d, cb, potongan_nota_debit=0, alasan_potongan="nota belum dipakai")
    assert r.status_code == 200, r.text
    await db.vendor_bills.update_one({"id": bid}, {"$set": {"grand_total": NILAI - 300_000}})   # nilainya turun: lebih bayar Rp 300 rb
    kasus = (await d["k"].post("/api/finance-cases", headers=d["h"], json={
        "case_type": "lebih_bayar_supplier", "amount": 300_000, "supplier_id": d["sup"], "entity_id": KSC, "source": {"kind": "vendor_bill", "id": bid}})).json()
    r = await d["k"].post(f"/api/finance-cases/{kasus['id']}/resolve", headers=d["h"],
                          json={"action": "uang_muka_supplier", "reason_code": "supplier_advance", "supplier_id": d["sup"], "amount": 300_000})
    assert r.status_code == 200, r.text
    ded = (await db.contra_bons.find_one({"id": cb}))["deductions"][0]["id"]

    async def tarik():
        return await d["k"].post(f"/api/contra-bons/{cb}/deductions/{ded}/tarik", headers=d["h"], json={"note": "salah potong uang muka"})
    lain = await buat_tagihan(db, d["sup"], 300_000)
    r = await bayar(d, lain, 0, potongan_uang_muka=300_000, potongan_nota_debit=0, alasan_potongan="pakai uang muka saja")
    assert r.status_code == 200, r.text
    r = await tarik()
    assert r.status_code == 409 and "sudah dipakai" in r.text, r.text
    pay = (await db.vendor_bills.find_one({"id": lain}))["payments"][0]["id"]
    assert (await d["k"].post(f"/api/vendor-bills/{lain}/payments/{pay}/void", headers=d["h"], json={"notes": "dibatalkan dulu"})).status_code == 200
    r = await tarik()
    assert r.status_code == 200, r.text
    b, k = await db.vendor_bills.find_one({"id": bid}), await db.finance_cases.find_one({"id": kasus["id"]})
    assert (b["amount_paid"], "kelebihan_ditahan" in b, b.get("kelebihan_dipakai") or [], k["uang_muka_ditarik"]["selesai"]) == (NILAI - MUKA, False, [], True)
