"""G6-D T2 (kartu pihak Bagian 4, E8; rancangan §4 pendekatan B, §6 "Tulis baru") — PEMETA PIHAK LENGKAP + klasifikasi.

Pemeta G5-A (`services/party_resolver.py`) dilengkapi sumber yang belum dikenalnya (sisa G5-B: kas Uang Muka Pemasok,
kas pengembalian, jurnal pemakaian uang muka + pembaliknya; makloon: tagihan & faktur jasa, klaim potong bon, susut
potong tagihan, perbaikan di mitra; pelanggan: ongkir retur ditagih, penyesuaian saldo kredit dari pemanggil), aturan
"pihak di baris dulu" (rekening koran memakai ID pihak di baris bila semua baris akun pihak jurnal itu sepakat), klasifikasi
tiap jenis jurnal (`KLASIFIKASI`/`kelas`), dan `cap_baris` (dipakai pintu posting, skrip jurnal lama, cek harian) yang
TIDAK PERNAH melempar galat.

Persiapan = FIXTURE langsung (dokumen sumber minimal + jurnal dalam memori; pemeta hanya membaca dokumen sumber).

    python -m pytest backend/tests_mem/test_G6D_T2_pemeta_lengkap.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
SUP, MITRA, CUS, CUS2 = "sup_g6d2", "mkl_g6d2", "cus_g6d2", "cus_g6d2_b"


def _id(awal: str) -> str:
    return f"{awal}_g6d2_{uuid.uuid4().hex[:8]}"


def _je(st: str, sid: str, lines=None, **lain) -> dict:
    return {"id": _id("je"), "number": _id("JE-UJI"), "source_type": st, "source_id": sid, "entity_id": KSC,
            "lines": lines or [], "ref": lain.pop("ref", {}), **lain}


def _b(kode: str, d: float = 0.0, c: float = 0.0, **lain) -> dict:
    return {"account_code": kode, "debit": d, "credit": c, "description": "uji", **lain}


@pytest.fixture(scope="module")
async def dok(db):
    d = {"ump": _id("ump"), "pakai": _id("ump_pakai"), "kas_ump": _id("cash"), "kas_kembali": _id("cash"),
         "vb_mkl": _id("vb"), "mko": _id("mko"), "ro": _id("ro"), "ret": _id("sret"), "lcv": _id("lcv")}
    await db.supplier_prepayments.insert_one({"id": d["ump"], "number": "UMP-G6D2-1", "pihak_id": SUP,
                                              "jenis_pihak": "pemasok", "entity_id": KSC, "ledger": "usaha"})
    await db.uang_muka_pemakaian.insert_one({"id": d["pakai"], "pihak_id": SUP, "entity_id": KSC, "ledger": "usaha",
                                             "dokumen_nomor": "VB-G6D2-9", "pintu": "bayar_tagihan"})
    await db.cash_transactions.insert_one({"id": d["kas_ump"], "number": "KK-G6D2-1", "ref_type": "supplier_prepayment",
                                           "ref_id": d["ump"], "entity_id": KSC})
    await db.cash_transactions.insert_one({"id": d["kas_kembali"], "number": "KM-G6D2-1",
                                           "ref_type": "supplier_prepayment_return", "ref_id": d["pakai"],
                                           "entity_id": KSC})
    await db.vendor_bills.insert_one({"id": d["vb_mkl"], "bill_number": "VB-G6D2-MKL", "supplier_id": MITRA,
                                      "entity_id": KSC})
    await db.makloon_orders.insert_one({"id": d["mko"], "number": "MKO-G6D2-1", "entity_id": KSC,
                                        "steps": [{"seq": 1, "makloon_id": "mkl_lain"}, {"seq": 2, "makloon_id": MITRA}]})
    await db.repair_orders.insert_one({"id": d["ro"], "number": "RO-G6D2-1", "partner_type": "makloon",
                                       "partner_id": MITRA, "entity_id": KSC})
    await db.sales_returns.insert_one({"id": d["ret"], "number": "RET-G6D2-1", "customer_id": CUS, "entity_id": KSC})
    await db.landed_cost_vouchers.insert_one({"id": d["lcv"], "voucher_number": "LCV-G6D2-1",
                                              "provider_name": "Forwarder Bebas", "entity_id": KSC})
    return d


async def test_G6D_T2_U1_sumber_uang_muka_g5b(db, dok):
    from services import party_resolver as pr
    pakai = _je("uang_muka_pemakaian", dok["pakai"])
    await db.journal_entries.insert_one(dict(pakai))
    # Gabung G6-D × perbaikan akhir G5 (C-1): pihak tetap SUP; jenis dokumen pemakaian ber-pintu `bayar_tagihan` diperhalus
    # menjadi "potongan_uang_muka" (`_baris_uang_muka`, menunjuk tagihannya di Jejak Dokumen).
    kasus = [
        (_je("cash_transaction", dok["kas_ump"]), "uang_muka"),                  # bayar UMP (Dr uang muka / Cr kas)
        (_je("cash_transaction", dok["kas_kembali"]), "potongan_uang_muka"),     # rujukan pemakaian ber-pintu bayar_tagihan
        (pakai, "potongan_uang_muka"),                                            # potong tagihan
        (_je("uang_muka_pemakaian_reversal", dok["pakai"], ref={"reverses_entry_id": pakai["id"]}),
         "potongan_uang_muka"),
    ]
    for je, jenis in kasus:
        src = await pr.sumber_pemasok(je, {})
        assert (src["supplier_id"], src["doc_type"]) == (SUP, jenis), (je["source_type"], src)
    assert (await pr.sumber_pemasok(_je("cash_transaction", dok["kas_ump"]), {}))["doc_number"] == "UMP-G6D2-1"


async def test_G6D_T2_U2_makloon(dok):
    from services import party_resolver as pr
    for je in (_je("subcon_service", dok["vb_mkl"]), _je("subcon_service_invoice", dok["vb_mkl"]),
               _je("makloon_claim", f"{dok['mko']}:2"), _je("makloon_material_loss", f"{dok['mko']}:2:bahan"),
               _je("repair_order", dok["ro"]),
               _je("tak_dikenal_uji", "x", ref={"vendor_bill_id": dok["vb_mkl"]})):
        assert await pr.supplier_of_journal(je) == MITRA, je["source_type"]
    assert await pr.supplier_of_journal(_je("makloon_claim", f"{dok['mko']}:1")) == "mkl_lain"
    assert await pr.supplier_of_journal(_je("makloon_claim", f"{dok['mko']}:7")) == ""   # langkah tidak ada: tak menebak


async def test_G6D_T2_U3_pelanggan_baru(dok):
    from services import party_resolver as pr
    assert await pr.customer_of_journal(_je("return_logistics", f"{dok['ret']}:ongkir:1",
                                            ref={"return_id": dok["ret"], "cost_type": "ongkir"})) == CUS
    # jurnal saldo kredit terbit SEBELUM dokumennya ada → pihak dari pemanggil (`ref.customer_id`)
    assert await pr.customer_of_journal(_je("store_credit_adjust", "sca_belum_ada", ref={"customer_id": CUS})) == CUS
    assert await pr.customer_of_journal(_je("store_credit_redeem", "scr_belum_ada", ref={"customer_id": CUS2})) == CUS2


async def test_G6D_T2_U4_klasifikasi_semua_jenis():
    from services import gl_service as gl
    from services import party_resolver as pr
    for st in gl.JOURNAL_SOURCE_LABEL:
        assert pr.kelas(st) != "tak_dikenal", st
    assert pr.kelas("vendor_bill_reversal") == pr.kelas("vendor_bill") == "pemasok"
    assert pr.kelas("cash_transaction_void") == pr.kelas("cash_transaction_reversal") == "kas"
    assert pr.kelas("ar_receipt_deposit_void") == "pelanggan"
    assert pr.kelas("landed_cost") == "tak_terdaftar" and pr.kelas("pindah_uang_muka_pemasok") == "campuran"
    assert pr.kelas("reversal") == "pembalik" and pr.kelas("manual") == "manual"
    assert pr.kelas("jenis_baru_sekali") == "tak_dikenal"
    assert set(pr.KLASIFIKASI.values()) <= set(pr.KELAS)


async def test_G6D_T2_U5_pihak_di_baris_dulu(db):
    """Rekening koran memakai ID pihak di baris bila semua baris akun pihak jurnal itu sepakat; berbeda → dokumen."""
    from services import party_resolver as pr
    so = _id("so")
    await db.sales_orders.insert_one({"id": so, "number": "SO-G6D2-1", "customer_id": CUS, "entity_id": KSC})
    sepakat = _je("sales_order", so, [_b("1-1200", d=100, party_type="pelanggan", party_id=CUS2), _b("4-1000", c=100)])
    assert await pr.customer_of_journal(sepakat) == CUS2
    beda = _je("sales_order", so, [_b("1-1200", d=50, party_type="pelanggan", party_id=CUS2),
                                   _b("1-1200", d=50, party_type="pelanggan", party_id="cus_lain"), _b("4-1000", c=100)])
    assert await pr.customer_of_journal(beda) == CUS
    manual = _je("manual", "", [_b("2-1100", c=10, party_type="pemasok", party_id=SUP), _b("6-4000", d=10)])
    assert await pr.supplier_of_journal(manual) == SUP and await pr.customer_of_journal(manual) == ""


async def test_G6D_T2_U6_cap_baris(db, dok, monkeypatch):
    from services import gl_mapping_service as glm
    from services import party_resolver as pr
    akun = await glm.party_accounts(KSC)
    # dokumen → `dokumen`; akun bukan pihak tidak disentuh; bidang pihak di akun bukan pihak dibuang
    je = _je("cash_transaction", dok["kas_ump"], [_b("1-1410", d=10), _b("1-1100", c=10, party_id="x", party_type="pemasok")])
    hasil = await pr.cap_baris(je, akun, {})
    assert {k: hasil[0][k] for k in ("party_type", "party_id", "party_src", "party_status")} == {
        "party_type": "pemasok", "party_id": SUP, "party_src": "dokumen", "party_status": "ada"}
    assert not any(k.startswith("party_") for k in hasil[1])
    assert "party_type" not in je["lines"][0]                                  # salinan, baris asal tidak berubah
    # pemanggil menang; baris lain sejenis tanpa dokumen mengikuti satu-satunya pihak pemanggil
    je = _je("store_credit_adjust", _id("sca"), [_b("2-1450", c=5, party_type="pelanggan", party_id=CUS),
                                                 _b("5-9500", d=5)])
    assert (await pr.cap_baris(je, akun, {}))[0]["party_src"] == "pemanggil"
    # tak terpetakan → belum · reklas pindah saldo → campuran · biaya masuk → tak_terdaftar
    for st, sid, kode, status in (("cash_transaction", _id("cash"), "1-1200", "belum"),
                                  ("pindah_uang_muka_pemasok", _id("usl"), "1-1410", "campuran"),
                                  ("landed_cost", dok["lcv"], "2-1100", "tak_terdaftar")):
        b = (await pr.cap_baris(_je(st, sid, [_b(kode, d=7), _b("1-1100", c=7)]), akun, {}))[0]
        assert (b["party_status"], b.get("party_id", "")) == (status, ""), (st, b)
    # akun OPSIONAL tanpa pihak: tidak dicap sama sekali
    b = (await pr.cap_baris(_je("cash_transaction", _id("cash"), [_b("1-1400", d=3), _b("1-1100", c=3)]), akun, {}))[0]
    assert not any(k.startswith("party_") for k in b)

    # pemeta melempar → baris wajib `belum`, tidak pernah melempar ke pintu posting
    async def _rusak(*a, **kw):
        raise RuntimeError("pemeta rusak (uji)")
    monkeypatch.setattr(pr, "sumber_pemasok", _rusak)
    b = (await pr.cap_baris(_je("vendor_bill", "vb_x", [_b("2-1100", c=9), _b("1-1300", d=9)]), akun, {}))[0]
    assert b["party_status"] == "belum" and not b.get("party_id")


# ─── Putaran perbaikan 1 (tinjauan T2 I1; probe P5/P6) ──────────────────────────────────────────────────────────────
async def _kas(db, ref_type: str, ref_id: str, **lain) -> str:
    kid = _id("cash")
    await db.cash_transactions.insert_one({"id": kid, "number": kid.upper(), "ref_type": ref_type, "ref_id": ref_id,
                                           "entity_id": KSC, **lain})   # FIXTURE
    return kid


async def test_G6D_T2_U7_kas_kasus_dan_refund_pelanggan(db):
    """Kas kasus keuangan sisi pelanggan: refund titipan (`ar_refund`, Dr 2-1400), cairkan saldo kredit (`finance_case`,
    Dr 2-1450), dan refund keputusan selisih bayar (`ar_refund` → `payment_variance_decisions`) → pelanggan, `ada`."""
    from services import gl_mapping_service as glm
    from services import party_resolver as pr
    akun = await glm.party_accounts(KSC)
    fc, pvd = _id("fc"), _id("pvd")
    await db.finance_cases.insert_one({"id": fc, "number": "FC-G6D2", "customer_id": CUS, "entity_id": KSC})
    await db.payment_variance_decisions.insert_one({"id": pvd, "number": "PVD-G6D2", "customer_id": CUS2,
                                                    "entity_id": KSC})
    for rt, rid, kode, harap in (("ar_refund", fc, "2-1400", CUS), ("finance_case", fc, "2-1450", CUS),
                                 ("ar_refund", pvd, "2-1400", CUS2)):
        kid = await _kas(db, rt, rid)
        je = _je("cash_transaction", kid, [_b(kode, d=100), _b("1-1100", c=100)])
        b = (await pr.cap_baris(je, akun, {}))[0]
        assert (b.get("party_type"), b.get("party_id"), b.get("party_status")) == ("pelanggan", harap, "ada"), (rt, b)
        src = await pr.sumber_pelanggan(je, {})
        assert (src["customer_id"], src["doc_number"]) == (harap, "FC-G6D2" if rid == fc else "PVD-G6D2"), src


async def test_G6D_T2_U8_kas_bayar_biaya_masuk_tak_terdaftar(db, dok):
    """Kas bayar voucher biaya masuk (`ref_type="landed_cost"`, Dr 2-1100): penyedia jasa teks bebas → `tak_terdaftar`
    (terjelaskan), bukan `belum`; mode `tolak` tidak menolaknya; pembaliknya ikut kelas jurnal asal."""
    from services import config_resolver as cfg
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    from services import party_resolver as pr
    akun = await glm.party_accounts(KSC)
    baris = [_b("2-1100", d=300), _b("1-1100", c=300)]
    b = (await pr.cap_baris(_je("cash_transaction", await _kas(db, "landed_cost", dok["lcv"]), baris), akun, {}))[0]
    assert (b["party_status"], b.get("party_id", "")) == ("tak_terdaftar", ""), b
    await cfg.set_value("gl.pihak_wajib_akun_kontrol", "tolak", scope_type="entity", scope_id=KSC, reason="uji G6-D")
    try:
        kid = await _kas(db, "landed_cost", dok["lcv"])
        je = await gl._insert_entry(lines=[dict(x) for x in baris], description="bayar biaya masuk",   # noqa: SLF001
                                    date=gl.now_iso(), source_type="cash_transaction", source_id=kid, entity_id=KSC,
                                    created_by="uji")
        assert je["lines"][0]["party_status"] == "tak_terdaftar"
        rev = (await gl.reverse_document("cash_transaction", kid, reason="uji batal", rev_suffix="_void"))[0]
        assert rev["lines"][0]["party_status"] == "tak_terdaftar", rev["lines"][0]
    finally:
        await cfg.clear_layer("gl.pihak_wajib_akun_kontrol", scope_type="entity", scope_id=KSC, actor="uji",
                              reason="pulihkan uji G6-D")


async def test_G6D_T2_U9_tiap_kas_ke_akun_pihak_wajib_terpetakan(db, dok):
    """Setiap `ref_type` kas yang lawannya akun pihak WAJIB (lawan `_cash_out_contra` + kas berlawan eksplisit kasus) →
    baris `ada` atau terjelaskan, tidak pernah `belum`. Daftar ini wajib mencakup semua kunci tabel kas pemeta."""
    from services import gl_mapping_service as glm
    from services import party_resolver as pr
    akun = await glm.party_accounts(KSC)
    fc_c, fc_s, vb, cb, rc, pen, prt = _id("fc"), _id("fc"), _id("vb"), _id("cb"), _id("arc"), _id("pen"), _id("prt")
    await db.finance_cases.insert_many([{"id": fc_c, "number": "FC-C", "customer_id": CUS, "entity_id": KSC},
                                        {"id": fc_s, "number": "FC-S", "supplier_id": SUP, "entity_id": KSC}])
    await db.vendor_bills.insert_one({"id": vb, "bill_number": "VB-U9", "supplier_id": SUP, "entity_id": KSC})
    await db.contra_bons.insert_one({"id": cb, "number": "CB-U9", "supplier_id": SUP, "entity_id": KSC})
    await db.ar_receipts.insert_one({"id": rc, "number": "AR-U9", "customer_id": CUS, "entity_id": KSC})
    await db.penalties.insert_one({"id": pen, "number": "DND-U9", "customer_id": CUS, "entity_id": KSC})
    await db.purchase_returns.insert_one({"id": prt, "return_number": "PRT-U9", "supplier_id": SUP, "entity_id": KSC})
    kasus = [  # (ref_type, ref_id, akun pihak wajib lawan kas)
        ("ar_receipt", rc, "2-1400"), ("ar_refund", fc_c, "2-1400"), ("penalty", pen, "1-1270"),
        ("finance_case", fc_c, "2-1450"), ("finance_case", fc_s, "1-1410"),
        ("vendor_bill", vb, "2-1100"), ("contra_bon", cb, "2-1100"), ("ap_advance", vb, "1-1410"),
        ("supplier_prepayment", dok["ump"], "1-1410"), ("supplier_prepayment_return", dok["pakai"], "1-1410"),
        ("purchase_return", prt, "2-1100"), ("landed_cost", dok["lcv"], "2-1100")]
    tercakup = {rt for rt, _r, _k in kasus}
    assert set(pr._KAS_PEMASOK) <= tercakup and set(pr._KAS_PELANGGAN) <= tercakup   # noqa: SLF001
    for rt, rid, kode in kasus:
        je = _je("cash_transaction", await _kas(db, rt, rid), [_b(kode, d=50), _b("1-1100", c=50)])
        b = (await pr.cap_baris(je, akun, {}))[0]
        assert b["party_status"] in ("ada", "tak_terdaftar"), (rt, b)
