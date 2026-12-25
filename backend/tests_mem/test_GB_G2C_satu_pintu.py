"""G2-C putaran 3 — satu permintaan punya satu putusan, tombol mana pun yang ditekan.

Izin kredit (Meja Kredit dan pesanan), bayar sample (Setujui Bayar, Pusat Persetujuan, Setujui pesanan), pinjaman antar-PT,
klaim makloon potong bon, harga pelanggan, masukan pelanggan, absensi, anggaran, kepemilikan desain, cuti, dan lembur.
"Orang lain lebih dulu" ditiru `sela` (lihat `test_GB_G2C_putusan_daftar`); dua orang yang sungguh bersamaan dan proses yang mati
di tengah dibuktikan di MongoDB asli (laporan G2-C)."""
import pytest
from fastapi import HTTPException

from pembantu import AKTOR_UJI
from test_GB_G2C_putusan_daftar import _dok, _entri, _pesan, _pesanan, _so, sela  # noqa: F401 — `sela` = fixture

pytestmark = pytest.mark.anyio
E, F = "ent_ksc", "ent_kanda"
AKTOR = {**AKTOR_UJI, "role": "admin"}


# ── 1. Izin kredit: Meja Kredit dan pesanan memutus izin yang sama ───────────────────────────────────────────────────
async def _kredit(db, i, **k):
    await db.credit_overrides.insert_one(_dok(f"cro_{i}", **{
        "status": "pending", "scope": "pesanan", "order_id": i, "order_number": i, "customer_id": "", "amount": 1000.0,
        "requested_by": "Orang Lain", "requested_by_id": "usr_lain", "reason": "uji", "has_so_entry": True, **k}))
    return await _pesanan(db, i, _entri(f"a_{i}", "kredit", ref_id=f"cro_{i}"), credit_override_id="")


async def _izin(db, i):
    return await db.credit_overrides.find_one({"id": f"cro_{i}"}, {"_id": 0})


def _meja(klien, h, i, putusan):
    return klien.post(f"/api/credit-overrides/cro_{i}/decision", headers=h, json={"decision": putusan, "reason": "uji meja kredit"})


def _di_pesanan(klien, h, i, putusan, entri=""):
    return klien.post(f"/api/sales-orders/{i}/approvals/{entri or 'a_' + i}/decide", headers=h, json={"decision": putusan, "notes": "uji pesanan"})


@pytest.mark.parametrize("dulu,lalu", [("approve", "reject"), ("reject", "approve")])
@pytest.mark.parametrize("meja_dulu", [True, False])
async def test_izin_kredit_satu_putusan_di_dua_pintu(klien, db, kepala_admin, dulu, lalu, meja_dulu):
    i = await _kredit(db, f"so_kr_{dulu}_{meja_dulu}")
    a, b = (_meja, _di_pesanan) if meja_dulu else (_di_pesanan, _meja)
    r = await a(klien, kepala_admin, i, dulu)
    assert r.status_code == 200, r.text
    r = await b(klien, kepala_admin, i, lalu)
    assert r.status_code == 409 and _pesan(r), r.text
    d, izin, jadi = await _so(db, i), await _izin(db, i), "approved" if dulu == "approve" else "rejected"
    assert izin["status"] == d["pending_approvals"][0]["status"] == jadi
    assert d["status"] == ("approved" if dulu == "approve" else "waiting_approval")
    assert (d.get("credit_override_id") or "") == (izin["id"] if dulu == "approve" else "")
    assert izin["decided_by_id"] == d["pending_approvals"][0]["decided_by_id"]


async def test_izin_kredit_meja_kalah_dari_putusan_pesanan(klien, db, kepala_admin, sela):  # noqa: F811
    i = await _kredit(db, "so_kr_sela")
    sudah = sela("sales_orders", i, {"$set": {"pending_approvals.0.status": "rejected", "updated_at": "2026-12-01T00:00:00+00:00"}})
    r = await _meja(klien, kepala_admin, i, "approve")
    assert sudah and r.status_code == 409, r.text
    assert (await _izin(db, i))["status"] == "pending" and (await _so(db, i))["status"] == "waiting_approval"


async def test_izin_kredit_data_lama_mengikuti_putusan_yang_sudah_ada(klien, db, kepala_admin):
    """Dulu Meja Kredit hanya menulis izinnya: izinnya sudah ditolak, entri di pesanannya masih menunggu."""
    i = await _kredit(db, "so_kr_lama", status="rejected", decided_by="Manajer Lama", decided_by_id="usr_lama")
    r = await _di_pesanan(klien, kepala_admin, i, "approve")
    assert r.status_code == 409 and "ditolak oleh Manajer Lama" in _pesan(r), r.text
    r = await _di_pesanan(klien, kepala_admin, i, "reject")
    assert r.status_code == 200, r.text
    e = (await _so(db, i))["pending_approvals"][0]
    assert e["status"] == "rejected" and e["decided_by"] == "Manajer Lama"


async def test_izin_kredit_per_pelanggan_tetap_diputus_di_meja(klien, db, kepala_admin):
    await db.credit_overrides.insert_one(_dok("cro_bebas", status="pending", scope="pelanggan", order_id="", customer_id="", amount=500.0,
                                              requested_by="Orang Lain", requested_by_id="usr_lain", reason="uji"))
    r = await _meja(klien, kepala_admin, "bebas", "approve")
    assert r.status_code == 200 and (await _izin(db, "bebas"))["status"] == "approved", r.text


# ── 2. Bayar sample: tiga tombol, satu putusan ───────────────────────────────────────────────────────────────────────
async def _sample(db, i, *lain, entri="pending", **k):
    return await _pesanan(db, i, _entri(f"a_{i}", "pembayaran_sampel", entri), *lain, **{
        "order_type": "sample", "sample_billing": "paid", "sample_payment_status": "pending", "sample_sales_type": "", **k})


def _bayar(klien, h, i):
    return klien.post(f"/api/sample-orders/{i}/approve-payment", headers=h, json={"note": "uang masuk"})


async def test_bayar_sample_ditolak_tidak_bisa_disetujui_dari_meja_sample(klien, db, kepala_admin):
    i = await _sample(db, "so_smp_tolak")
    assert (await _di_pesanan(klien, kepala_admin, i, "reject")).status_code == 200
    r = await _bayar(klien, kepala_admin, i)
    assert r.status_code == 409 and "ditolak" in _pesan(r), r.text
    d = await _so(db, i)
    assert (d["status"], d["pending_approvals"][0]["status"], d["sample_payment_status"]) == ("waiting_approval", "rejected", "pending")
    # Jalan keluarnya: diajukan lagi, lalu diputus di pintu mana pun.
    r = await klien.post(f"/api/sample-orders/{i}/resubmit-payment", headers=kepala_admin, json={"note": "uang baru masuk"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/sample-orders/{i}/resubmit-payment", headers=kepala_admin, json={"note": "dua kali"})
    assert r.status_code == 409, "diajukan lagi hanya sekali"
    r = await _bayar(klien, kepala_admin, i)
    d = await _so(db, i)
    assert r.status_code == 200 and d["status"] == d["sample_payment_status"] == "approved", r.text
    assert [p["status"] for p in d["pending_approvals"]] == ["superseded", "approved"]


@pytest.mark.parametrize("tombol", ["bayar", "pusat", "pesanan"])
async def test_bayar_sample_status_sama_apa_pun_tombolnya(klien, db, kepala_admin, tombol):
    i = await _sample(db, f"so_smp_{tombol}")
    r = await (_bayar(klien, kepala_admin, i) if tombol == "bayar" else _di_pesanan(klien, kepala_admin, i, "approve") if tombol == "pusat"
               else klien.post(f"/api/sales-orders/{i}/approve", headers=kepala_admin, json={"notes": "ok"}))
    assert r.status_code == 200, r.text
    d = await _so(db, i)
    assert (d["status"], d["pending_approvals"][0]["status"], d["sample_payment_status"]) == ("approved",) * 3
    assert d["sample_payment_approved_by"] and d["sample_payment_approved_amount"] == 1000.0


async def test_bayar_sample_menunggu_persetujuan_nilai(klien, db, kepala_admin):
    """Bayarnya beres, tetapi nilai pesanannya punya persetujuan sendiri: pesanannya belum naik."""
    i = await _sample(db, "so_smp_nilai", _entri("a_nilai", "nilai"))
    assert (await _bayar(klien, kepala_admin, i)).status_code == 200
    d = await _so(db, i)
    assert d["status"] == "waiting_approval" and d["sample_payment_status"] == "approved"
    assert (await _di_pesanan(klien, kepala_admin, i, "approve", "a_nilai")).status_code == 200
    assert (await _so(db, i))["status"] == "approved"


async def test_bayar_sample_data_lama_yang_buntu_bisa_diteruskan(db, aplikasi):
    from routers.sample_orders import _tuntaskan_bayar
    i = await _sample(db, "so_smp_buntu", entri="approved", status="approved")
    await db.sales_orders.update_one({"id": i}, {"$set": {"pending_approvals.0.decided_by": "Manajer Lama"}})
    assert await _tuntaskan_bayar(await _so(db, i), AKTOR) is True
    d = await _so(db, i)
    assert d["sample_payment_status"] == "approved" and d["sample_payment_approved_by"] == "Manajer Lama"
    i = await _sample(db, "so_smp_belum", status="approved")   # belum diputus: tidak dianggap lunas
    assert await _tuntaskan_bayar(await _so(db, i), AKTOR) is False


# ── 3. Pinjaman antar-PT ─────────────────────────────────────────────────────────────────────────────────────────────
async def _pinjaman(cair=False):
    from schemas_finance import BankAccountCreate
    from services import bank_service, interco_money_service
    from services import interco_loan_service as pj
    for pt in (E, F):   # uang antar-PT selalu lewat rekening bank kedua PT
        if not await interco_money_service.default_cash_account(pt):
            await bank_service.create_account(BankAccountCreate(name=f"Bank {pt}", account_type="bank", entity_id=pt, opening_balance=0), AKTOR)
    p = await pj.create({"lender_entity_id": F, "borrower_entity_id": E, "principal": 1_000_000, "purpose": "uji putaran tiga"}, AKTOR)
    if cair:
        await pj.disburse(p["lender"]["id"], AKTOR)
    return pj, p["pair_id"], p["lender"]["id"], p["borrower"]["id"]


async def _buku(db, pair):
    """(status dan sisa di kedua dokumen, angsuran tercatat, baris kas hidup, jurnal hidup)"""
    dok = [d async for d in db.interco_loans.find({"pair_id": pair}, {"_id": 0})]
    assert not any(d.get("saga_lock") for d in dok), "kunci tertinggal"
    assert len({(d["status"], d["outstanding"], len(d["repayments"])) for d in dok}) == 1, "dua dokumennya berbeda"
    rx = {"$regex": f"^{pair}"}
    return (dok[0]["status"], dok[0]["outstanding"], len(dok[0]["repayments"]),
            await db.cash_transactions.count_documents({"ref_id": rx, "status": {"$ne": "void"}}),
            await db.journal_entries.count_documents({"source_id": rx, "status": {"$ne": "void"}}))


@pytest.mark.parametrize("sisi", [2, 3])
async def test_pinjaman_dibatalkan_orang_lain_tidak_jadi_cair(db, aplikasi, sela, sisi):  # noqa: F811
    pj, pair, *dua = await _pinjaman()
    await db.interco_loans.update_one({"pair_id": pair, "role": "borrower"}, {"$set": {"status": "cancelled", "outstanding": 0.0}})
    sela("interco_loans", dua[0], {"$set": {"status": "cancelled", "outstanding": 0.0}})
    with pytest.raises((pj.LoanConflict, HTTPException)):
        await pj.disburse(dua[sisi - 2], AKTOR)
    assert await _buku(db, pair) == ("cancelled", 0.0, 0, 0, 0)


async def test_pinjaman_cair_dan_batal_hanya_sekali(db, aplikasi):
    pj, pair, i, j = await _pinjaman()
    await pj.disburse(i, AKTOR)
    for aksi in (pj.disburse(j, AKTOR), pj.cancel(j, AKTOR, "tidak jadi")):
        with pytest.raises(pj.LoanConflict):
            await aksi
    assert await _buku(db, pair) == ("disbursed", 1_000_000, 0, 2, 2)


async def test_angsuran_ganda_dan_sisa_yang_dilihat(db, aplikasi, sela):  # noqa: F811
    pj, pair, i, j = await _pinjaman(cair=True)
    await pj.repay(i, AKTOR, 600_000, "pertama", sisa_dilihat=1_000_000)
    with pytest.raises(pj.LoanConflict, match="sudah berubah"):
        await pj.repay(j, AKTOR, 300_000, "orang kedua", sisa_dilihat=1_000_000)
    with pytest.raises(pj.LoanError, match="melebihi sisa"):
        await pj.repay(j, AKTOR, 600_000, "orang kedua")
    assert await _buku(db, pair) == ("partially_repaid", 400_000, 1, 4, 4)
    sela("interco_loans", i, {"$set": {"outstanding": 100_000.0}})   # angsuran lain menang di sela pemeriksaan dan tulisan
    with pytest.raises(HTTPException) as e:
        await pj.repay(j, AKTOR, 300_000, "kalah tipis")
    assert e.value.status_code == 409
    assert await db.cash_transactions.count_documents({"ref_id": f"{pair}:rp2"}) == 0


@pytest.mark.parametrize("putus_di", ["twin_je", "_tulis_pasangan"])
async def test_angsuran_yang_terhenti_diteruskan_dengan_kas_yang_sama(db, aplikasi, monkeypatch, putus_di):
    pj, pair, i, _j = await _pinjaman(cair=True)
    tempat = pj.money if putus_di == "twin_je" else pj
    asli = getattr(tempat, putus_di)

    async def putus(*_a, **_k):
        raise RuntimeError("terhenti")
    monkeypatch.setattr(tempat, putus_di, putus)
    with pytest.raises(RuntimeError):
        await pj.repay(i, AKTOR, 250_000, "angsuran")
    doc = await db.interco_loans.find_one({"id": i}, {"_id": 0})
    assert doc["saga_lock"]["failed_at"] and doc["saga_lock"]["niat"]["amount"] == 250_000
    monkeypatch.setattr(tempat, putus_di, asli)
    with pytest.raises(HTTPException) as e:   # angsuran lain menunggu yang terhenti ini dibereskan
        await pj.repay(i, AKTOR, 100_000, "yang lain")
    assert e.value.status_code == 409
    await pj.lanjutkan(doc, AKTOR)
    assert await _buku(db, pair) == ("partially_repaid", 750_000, 1, 4, 4)


async def test_pembatalan_yang_terhenti_di_antara_dua_dokumen(db, aplikasi, monkeypatch):
    pj, pair, i, _j = await _pinjaman()
    asli, n = pj.pintu_status.tulis, []

    async def putus(*a, **k):
        n.append(1)
        if len(n) == 2:
            raise RuntimeError("terhenti")
        return await asli(*a, **k)
    monkeypatch.setattr(pj.pintu_status, "tulis", putus)
    with pytest.raises(RuntimeError):
        await pj.cancel(i, AKTOR, "tidak jadi")
    monkeypatch.setattr(pj.pintu_status, "tulis", asli)
    with pytest.raises(HTTPException) as e:   # penerima sudah batal: tidak boleh jadi cair
        await pj.disburse(i, AKTOR)
    assert e.value.status_code == 409
    await pj.cancel(i, AKTOR, "tidak jadi")
    assert await _buku(db, pair) == ("cancelled", 0.0, 0, 0, 0)


async def test_pinjaman_yang_gagal_sebelum_kas_tidak_meninggalkan_kunci(klien, db, kepala_admin, monkeypatch):
    pj, pair, i, _j = await _pinjaman()

    async def putus(*_a, **_k):
        raise pj.LoanError("rekening kas belum ada")
    monkeypatch.setattr(pj.money, "twin_cash", putus)
    with pytest.raises(pj.LoanError):
        await pj.disburse(i, AKTOR)
    assert await _buku(db, pair) == ("draft", 1_000_000, 0, 0, 0)
    monkeypatch.undo()
    r = await klien.post(f"/api/interco/loans/{i}/disburse", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/interco/loans/{i}/disburse", headers=kepala_admin, json={})
    assert r.status_code == 409 and "sudah dicairkan" in _pesan(r), r.text


# ── 4. Klaim makloon potong bon ──────────────────────────────────────────────────────────────────────────────────────
async def _makloon(db, i, **klaim):
    await db.vendor_bills.insert_one(_dok(f"vb_{i}", bill_number=f"VB-{i}", bill_type="makloon_service", status="posted", subtotal=1000.0,
                                          ppn_amount=0.0, grand_total=1000.0, outstanding=1000.0, paid_total=0.0, deductions=[],
                                          makloon_order_id=i, step_seq=1, vendor_name="Uji", supplier_name="Uji"))
    await db.makloon_orders.insert_one(_dok(i, mko_number=i, status="completed", timeline=[], steps=[{
        "seq": 1, "status": "received", "makloon_name": "Uji", "service_bill_id": f"vb_{i}", "claim": {
            "status": "pending_approval", "action": "potong_bon", "amount": 100.0, "proposed_by_id": "usr_lain", "reason": "uji", **klaim}}]))
    return i


async def _hasil_klaim(db, i):
    o, b = await db.makloon_orders.find_one({"id": i}, {"_id": 0}), await db.vendor_bills.find_one({"id": f"vb_{i}"}, {"_id": 0})
    j = [x async for x in db.journal_entries.find({"source_id": {"$regex": i}, "status": {"$ne": "void"}}, {"_id": 0})]
    return o, b, j


@pytest.mark.parametrize("putus_di", ["sebelum_potong", "sesudah_potong", "sesudah_jurnal"])
async def test_klaim_potong_bon_diulang_tidak_memotong_lagi(db, aplikasi, monkeypatch, putus_di):
    from services import makloon_claim_service as mc
    i = await _makloon(db, f"mko_ulang_{putus_di}")
    kelas, sudah = type(db.users), []
    asli_potong, asli_jurnal, asli_simpan = kelas.find_one_and_update, mc.gl.post_makloon_claim, mc._save

    async def potong(diri, saring, *a, **k):
        if diri.name == "vendor_bills" and putus_di == "sebelum_potong" and not sudah:
            sudah.append(1)
            raise RuntimeError("terhenti")
        return await asli_potong(diri, saring, *a, **k)

    async def jurnal(*a, **k):
        if putus_di == "sesudah_potong" and not sudah:
            sudah.append(1)
            raise RuntimeError("terhenti")
        return await asli_jurnal(*a, **k)

    async def simpan(*a, **k):
        if putus_di == "sesudah_jurnal" and not sudah:
            sudah.append(1)
            raise RuntimeError("terhenti")
        return await asli_simpan(*a, **k)
    monkeypatch.setattr(kelas, "find_one_and_update", potong)
    monkeypatch.setattr(mc.gl, "post_makloon_claim", jurnal)
    monkeypatch.setattr(mc, "_save", simpan)
    with pytest.raises(Exception):   # noqa: B017 — sebabnya boleh dibungkus
        await mc.approve_claim(i, 1, actor_name="Penyetuju", actor_id="usr_setuju", actor_role="admin")
    assert sudah, "titik henti tidak tercapai"
    await mc.approve_claim(i, 1, actor_name="Penyetuju", actor_id="usr_setuju", actor_role="admin")
    o, b, j = await _hasil_klaim(db, i)
    assert o["steps"][0]["claim"]["status"] == "approved" and "saga_lock" not in o
    assert b["grand_total"] == 900.0 and len(b["deductions"]) == 1, "dipotong tepat sekali"
    assert len(j) == 1 and j[0]["total_debit"] == j[0]["total_credit"] == 100.0, "dijurnal tepat sekali"


async def test_klaim_makloon_yang_dilihat_sudah_berubah(klien, db, kepala_admin):
    i = await _makloon(db, "mko_lihat", amount=70.0)
    r = await klien.post(f"/api/makloon-orders/{i}/claim/approve", headers=kepala_admin,
                         json={"step_seq": 1, "note": "ok", "dilihat": {"status": "pending_approval", "action": "potong_bon", "amount": 100.0}})
    assert r.status_code == 409 and "70" in _pesan(r), r.text
    _o, b, j = await _hasil_klaim(db, i)
    assert b["grand_total"] == 1000.0 and not j
    r = await klien.post(f"/api/makloon-orders/{i}/claim/approve", headers=kepala_admin,
                         json={"step_seq": 1, "note": "ok", "dilihat": {"status": "pending_approval", "action": "potong_bon", "amount": 70.0}})
    assert r.status_code == 200 and (await _hasil_klaim(db, i))[1]["grand_total"] == 930.0, r.text


# ── 6. Harga pelanggan ───────────────────────────────────────────────────────────────────────────────────────────────
async def _harga(db, i, status="pending_approval", putusan="pending"):
    await db.price_approvals.insert_one(_dok(f"pra_{i}", status=putusan, scope="customer", customer_price_id=i, requested_price=10.0,
                                             product_id="", customer_id="", requested_by="usr_lain"))
    await db.customer_prices.insert_one(_dok(i, status=status, price_approval_id=f"pra_{i}", customer_id="cus_uji", product_id="prd_uji",
                                             sell_price=10.0, valid_from="", valid_to=""))
    return i


async def test_harga_yang_baru_disetujui_tidak_dinonaktifkan_diam_diam(klien, db, kepala_admin):
    i = await _harga(db, "cp_setuju", status="active", putusan="approved")
    r = await klien.delete(f"/api/customer-prices/{i}", params={"dilihat": "pending_approval"}, headers=kepala_admin)
    assert r.status_code == 409 and "disetujui" in _pesan(r), r.text
    assert (await db.customer_prices.find_one({"id": i}))["status"] == "active"
    r = await klien.delete(f"/api/customer-prices/{i}", params={"dilihat": "active"}, headers=kepala_admin)
    assert r.status_code == 200 and (await db.customer_prices.find_one({"id": i}))["status"] == "inactive", r.text


async def test_harga_yang_dinonaktifkan_tidak_hidup_lagi(db, aplikasi):
    from services import customer_price_service as cps
    i = await _harga(db, "cp_mati", status="inactive", putusan="cancelled")
    hasil = await cps.apply_approval_decision(i, "approved", {"id": f"pra_{i}"}, {"id": "usr_m", "name": "Manajer"})
    assert hasil["status"] == "inactive"
    assert (await db.customer_prices.find_one({"id": i}))["status"] == "inactive"


# ── 7. Yang kalah selalu 409, dan melihat keadaan yang sudah berubah ─────────────────────────────────────────────────
async def test_masukan_pelanggan_selesai_dua_kali_hitungannya_turun_sekali(klien, db, kepala_admin, sela):  # noqa: F811
    i = await _pesanan(db, "so_fb", feedback_open_count=1)
    await db.customer_feedbacks.insert_one(_dok("cf_1", order_id=i, status="open", title="uji", severity="low", category="lainnya", timeline=[]))
    isi = {"status": "resolved", "resolution": "sudah diganti", "dari": "open"}
    sela("customer_feedbacks", "cf_1", {"$set": {"status": "resolved"}})
    r = await klien.patch("/api/customer-feedback/cf_1", headers=kepala_admin, json=isi)
    assert r.status_code == 409 and (await _so(db, i))["feedback_open_count"] == 1, r.text
    r = await klien.patch("/api/customer-feedback/cf_1", headers=kepala_admin, json=isi)
    assert r.status_code == 409 and "Muat ulang" in _pesan(r), "status di layar sudah basi"
    await db.customer_feedbacks.update_one({"id": "cf_1"}, {"$set": {"status": "open"}})
    for kode in (200, 409):
        assert (await klien.patch("/api/customer-feedback/cf_1", headers=kepala_admin, json=isi)).status_code == kode
    assert (await _so(db, i))["feedback_open_count"] == 0


async def test_absensi_dua_orang(klien, db, kepala_admin, sela):  # noqa: F811
    await db.hr_attendance.insert_one(_dok("att_1", employee_id="emp_1", employee_name="Uji", date="2026-12-20", status="flagged", approved=False))
    lama = (await db.hr_attendance.find_one({"id": "att_1"}))["updated_at"]

    def ubah(status, dari=None):
        return klien.patch("/api/hr/attendance/att_1", headers=kepala_admin, json={"data": {"status": status}, "dari": dari})
    sela("hr_attendance", "att_1", {"$set": {"status": "alpha", "updated_at": "2026-12-20T09:00:00+00:00"}})
    r = await ubah("hadir", lama)
    assert r.status_code == 409 and (await db.hr_attendance.find_one({"id": "att_1"}))["status"] == "alpha", r.text
    assert (await ubah("hadir", lama)).status_code == 409, "layarnya basi"
    assert (await ubah("hadir", "2026-12-20T09:00:00+00:00")).status_code == 200


async def test_anggaran_dua_orang(klien, db, kepala_admin):
    await db.budgets.insert_one(_dok("bud_g2c", year=2026, month=0, dimension="category", key="uji_g2c", label="Uji", amount=100.0))

    def ubah(nominal, dari):
        return klien.patch("/api/finance/budgets/bud_g2c", headers=kepala_admin, json={"amount": nominal, "dari": dari, "reason": "uji"})
    assert (await ubah(200, 100)).status_code == 200
    r = await ubah(300, 100)
    assert r.status_code == 409 and "Rp 200" in _pesan(r).replace("\u00a0", " "), r.text
    assert (await db.budgets.find_one({"id": "bud_g2c"}))["amount"] == 200


async def _desain(db, i, *klaim, **k):
    for c in ("cus_a", "cus_b"):
        await db.customers.update_one({"id": c}, {"$setOnInsert": {"id": c, "name": c.upper(), "entity_id": E, "status": "active"}}, upsert=True)
    await db.design_gallery.insert_one(_dok(i, title=i, code=i, status="approved", ownership="white", claims=[
        {"id": f"cl_{n}", "customer_id": c, "customer_name": c.upper(), "status": "pending", "reason": "uji"} for n, c in enumerate(klaim)], **k))
    return i


async def test_desain_satu_pemilik_satu_putusan(klien, db, kepala_admin):
    i = await _desain(db, "dsg_dua", "cus_a", "cus_b")   # data lama: dua klaim menunggu pada satu desain

    def putus(n, setuju, **k):
        return klien.post(f"/api/design-gallery/{i}/claims/cl_{n}/decide", headers=kepala_admin, json={"approve": setuju, "reason": "uji klaim", **k})
    r = await klien.post(f"/api/design-gallery/{i}/ownership/customer", headers=kepala_admin, json={"customer_id": "cus_b", "reason": "uji langsung"})
    assert r.status_code == 409 and "Klaim" in _pesan(r), r.text
    assert (await putus(0, True, dilihat_pemilik="")).status_code == 200
    r = await putus(1, True)
    assert r.status_code == 409 and "CUS_A" in _pesan(r), r.text
    r = await putus(0, False)
    assert r.status_code == 409 and "disetujui" in _pesan(r), r.text
    assert (await putus(1, False)).status_code == 200, "klaim kedua tetap bisa ditolak"
    d = await db.design_gallery.find_one({"id": i})
    assert d["owner_customer_id"] == "cus_a" and [c["status"] for c in d["claims"]] == ["approved", "rejected"]


async def test_desain_pemilik_berubah_di_sela(klien, db, kepala_admin, sela):  # noqa: F811
    i = await _desain(db, "dsg_sela", "cus_a")
    sela("design_gallery", i, {"$set": {"ownership": "customer", "owner_customer_id": "cus_b", "owner_customer_name": "CUS_B"}})
    r = await klien.post(f"/api/design-gallery/{i}/claims/cl_0/decide", headers=kepala_admin, json={"approve": True, "reason": "uji klaim"})
    assert r.status_code == 409, r.text
    d = await db.design_gallery.find_one({"id": i})
    assert d["owner_customer_id"] == "cus_b" and d["claims"][0]["status"] == "pending"
    r = await klien.post(f"/api/design-gallery/{i}/ownership/white", headers=kepala_admin, json={"reason": "uji lepas", "dilihat_pemilik": "cus_a"})
    assert r.status_code == 409 and "CUS_B" in _pesan(r), r.text


async def test_cuti_lembur_dan_buka_periode_yang_kalah_409(klien, db, kepala_admin):
    await db.hr_leave_requests.insert_one(_dok("lv_g2c", employee_id="emp_1", status="rejected", approver="Manajer HR", leave_type="izin"))
    await db.hr_overtime.insert_one(_dok("ot_g2c", employee_id="emp_1", status="approved", approver="Manajer HR"))
    await db.period_unlock_requests.insert_one(_dok("plu_g2c", status="approved", approved_by="Manajer", period_key="2026-10", reason="uji"))
    for jalur, kata in (("hr/leave-requests/lv_g2c/approve", "sudah ditolak oleh Manajer HR"), ("hr/leave-requests/lv_g2c/reject", "ditolak"),
                        ("hr/overtime/ot_g2c/reject", "sudah disetujui oleh Manajer HR"), ("finance/period-unlocks/plu_g2c/reject", "sudah disetujui"),
                        ("finance/period-unlocks/plu_g2c/approve", "sudah disetujui")):
        r = await klien.post(f"/api/{jalur}", headers=kepala_admin, json={"reason": "uji kalah"})
        assert r.status_code == 409 and kata in _pesan(r), f"{jalur}: {r.text}"
