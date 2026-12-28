"""PP-22 — satu daftar hutang terbuka (PG-518, 523, 535, 536, 537, 1121, 1122, 1353).

Semua pembaca hutang memberi jumlah, sisa, dan jatuh tempo yang sama: layar Hutang, umur hutang, kartu pemasok, calon kontrabon, Posisi Keuangan,
arus kas, meja, lonceng, dan Tanya KN. Tagihan nol, sisa yang ditutup, yang belum disetujui, dan biaya masuk punya satu arti."""
import pytest

from core_utils import now_iso
from pembantu_pp12 import KSC, hari, uid

pytestmark = pytest.mark.anyio
JT = 1_000_000


def _tagihan(sup, **isi):
    bid = uid("vb")
    return {"id": bid, "bill_number": bid.upper(), "supplier_id": sup, "supplier_name": "Pemasok PP-22", "entity_id": KSC, "status": "posted",
            "bill_date": hari(-40), "amount_paid": 0, "created_at": now_iso(), "payments": [], **isi}


@pytest.fixture
async def d(db, akun, sesi):
    """Hutang yang sungguh terbuka: Rp 1 jt (jatuh tempo 14 hari lagi), Rp 2 jt (dijadwalkan kontrabon 5 hari lagi), dan biaya masuk Rp 300 rb
    (lewat 3 hari). Sisanya bukan hutang."""
    sup, cb, vid = uid("sup"), uid("cb"), uid("lcv")
    await db.suppliers.insert_one({"id": sup, "name": "Pemasok PP-22", "status": "active", "is_active": True, "entity_id": KSC, "created_at": now_iso()})
    maju = _tagihan(sup, grand_total=JT, due_date=hari(14))
    bon = _tagihan(sup, grand_total=2 * JT, due_date=hari(-10))
    lain = [_tagihan(sup, grand_total=JT, amount_paid=995_000, ap_variance_closed=5_000, due_date=hari(-5)),   # sisanya sudah ditutup
            _tagihan(sup, grand_total=0, total_amount=500_000, due_date=hari(-5)),                              # barang gratis
            _tagihan(sup, grand_total=700_000, status="pending_approval", due_date=hari(-5)),                   # belum menjadi hutang
            _tagihan(sup, grand_total=800_000, status="awaiting_invoice", bill_type="makloon_service", due_date=hari(-5))]
    await db.vendor_bills.insert_many([dict(b) for b in (maju, bon, *lain)])
    await db.contra_bons.insert_one({"id": cb, "number": cb.upper(), "supplier_id": sup, "entity_id": KSC, "status": "scheduled_payment", "due_date": hari(5),
                                     "schedule": {"planned_payment_date": hari(5)}, "bills": [{"bill_id": bon["id"], "bill_number": bon["bill_number"],
                                                                                              "applied_amount": 2 * JT, "settled_amount": 0}],
                                     "deductions": [], "payments": [], "created_at": now_iso()})
    dasar = {"entity_id": KSC, "supplier_id": sup, "provider_name": "Ekspedisi PP-22", "total_cost": 300_000, "ppn_amount": 0, "amount_paid": 0,
             "voucher_date": hari(-10), "due_date": hari(-3), "po_numbers": [], "created_at": now_iso()}
    await db.landed_cost_vouchers.insert_many([{**dasar, "id": vid, "voucher_number": vid.upper(), "status": "applied"},
                                               {**dasar, "id": vid + "d", "voucher_number": "D" + vid.upper(), "status": "draft"}])
    manajer = await akun("manager")
    yield {"db": db, "sup": sup, "maju": maju, "bon": bon, "cb": cb, "vid": vid, "lain": lain, "aktor": manajer, "h": await sesi(manajer)}
    await db.vendor_bills.delete_many({"supplier_id": sup})
    await db.landed_cost_vouchers.delete_many({"supplier_id": sup})
    await db.contra_bons.delete_many({"supplier_id": sup})


HUTANG = {"jumlah": 3_300_000, "lewat": 300_000}


async def _pembaca(klien, d):
    """{pembaca: (jumlah, lewat jatuh tempo)} untuk pemasok uji ini."""
    from entity_scope import EntityContext
    from services import analytics_engine as eng
    from services import cashflow_forecast_service as cf
    from services import supplier_service as ss
    from services.analytics_time import period_from_args
    from services.party_statement_service import posisi_pemasok
    from services.vendor_bill_service import open_payables
    h, sup, out = d["h"], d["sup"], {}

    async def ambil(alamat):
        r = await klien.get(alamat, headers=h)
        assert r.status_code == 200, r.text
        return r.json()
    s = await ambil("/api/vendor-bills/payables/summary")
    out["Hutang, Tagihan"] = (sum(b["outstanding"] for b in s["bills"] if b["supplier_id"] == sup),
                              sum(b["outstanding"] for b in s["bills"] if b["supplier_id"] == sup and b["days_past_due"] > 0))
    per = next(x for x in (await ambil("/api/vendor-bills/payables/by-supplier"))["rows"] if x["supplier_id"] == sup)
    out["Hutang per Pemasok"] = (per["outstanding"], per["overdue"])
    satu = await ambil(f"/api/vendor-bills/payables/by-supplier/{sup}")
    out["Rincian per pemasok"] = (sum(b["outstanding"] for b in satu["bills"]), sum(b["outstanding"] for b in satu["bills"] if b["days_past_due"] > 0))
    kartu = (await ambil(f"/api/suppliers/{sup}/360"))["payables"]["by_entity"][0]
    out["Kartu pemasok"] = (kartu["outstanding"], kartu["overdue"])
    pos = (await posisi_pemasok(sup, [KSC]))["by_entity"][0]
    out["Posisi bersih"] = (pos["hutang"], pos["overdue"])
    f = (await ss.supplier_360(sup))["finance"]
    out["Ringkasan pemasok"] = (f["ap_outstanding"], f["overdue_amount"])
    arus = await cf.cashflow_forecast({"entity_id": KSC})
    milik = {d["maju"]["bill_number"], d["bon"]["bill_number"], d["vid"].upper(), *(b["bill_number"] for b in d["lain"])}
    baris = [x for x in arus["ap_items"] if x["number"] in milik]
    out["Arus kas"] = (sum(x["amount"] for x in baris), sum(x["amount"] for x in baris if x["days_to_due"] < 0))
    u = await d["db"].users.find_one({"id": d["aktor"]["id"]}, {"_id": 0})
    sc = await eng.build_scope(u, EntityContext(user=u, active_entity_id=KSC, allowed_entity_ids=[KSC], view_all=False))
    a = await eng._src_ap(["ap_outstanding", "ap_due"], ["supplier"], None, period_from_args({"date_from": hari(-1), "date_to": hari(-1)}),
                          [{"dimension": "supplier", "values": [sup]}], sc, [], None)
    a = a[(sup,)]
    out["Tanya KN"] = (a["ap_outstanding"], a["ap_due"])
    semua = await open_payables({"entity_id": KSC, "supplier_id": sup})
    out["Pembaca bersama"] = (sum(x["fin"]["outstanding"] for x in semua), sum(x["fin"]["outstanding"] for x in semua if x["days"] > 0))
    return out


async def test_semua_layar_memberi_hutang_yang_sama(klien, d):
    out = await _pembaca(klien, d)
    beda = {k: v for k, v in out.items() if v != (HUTANG["jumlah"], HUTANG["lewat"])}
    assert not beda, beda


async def test_posisi_keuangan_dan_perusahaan_ditutup_ikut_jumlah_yang_sama(klien, db, d):
    from services.entity_lifecycle_service import _open_balances
    from services.finance_tower_service import _ap_summary
    from services.vendor_bill_service import open_payables
    jumlah = round(sum(x["fin"]["outstanding"] for x in await open_payables({"entity_id": KSC})), 2)
    r = await klien.get("/api/vendor-bills/payables/summary", headers=d["h"])
    assert r.json()["total_outstanding"] == jumlah
    assert (await _ap_summary({"entity_id": KSC}))["outstanding"] == jumlah
    assert next(x["amount"] for x in await _open_balances(KSC) if x["key"] == "hutang") == jumlah


async def test_tanya_kn_daftar_tagihan_jatuh_tempo(d):
    from entity_scope import EntityContext
    from services import ai_tools
    u = await d["db"].users.find_one({"id": d["aktor"]["id"]}, {"_id": 0})
    hasil = await ai_tools.list_records({"record_type": "vendor_bills_due", "days_ahead": 14, "limit": 200}, u,
                                        EntityContext(user=u, active_entity_id=KSC, allowed_entity_ids=[KSC], view_all=False))
    milik = {r["number"]: (r["due_date"], r["outstanding"]) for r in hasil["rows"] if r["supplier"] in ("Pemasok PP-22", "Ekspedisi PP-22")}
    assert milik == {d["maju"]["bill_number"]: (hari(14), JT), d["bon"]["bill_number"]: (hari(5), 2 * JT), d["vid"].upper(): (hari(-3), 300_000)}


async def test_calon_kontrabon_hanya_tagihan_yang_masih_hutang(d):
    from services.contra_bon_service import billable_bills
    assert [(b["bill_id"], b["outstanding"], b["due_date"]) for b in await billable_bills(d["sup"], KSC)] == [(d["maju"]["id"], JT, hari(14))]


async def test_lonceng_memakai_jatuh_tempo_yang_tertulis(db, d):
    """PG-518, PG-535, PG-536 — batas pengingat 7 hari: yang 14 hari lagi belum diingatkan; yang di kontrabon memakai jadwal bayarnya."""
    from services import alert_service
    await db.notifications.delete_many({"type": "ap_due"})
    await alert_service.job_ap_due()
    kabar = {n["ref"].split("#")[0].split(":")[1]: n async for n in db.notifications.find({"type": "ap_due"}, {"_id": 0})}
    assert d["maju"]["id"] not in kabar and not {b["id"] for b in d["lain"]} & set(kabar)
    assert "5 hari lagi" in kabar[d["bon"]["id"]]["title"] and "jadwal kontrabonnya" in kabar[d["bon"]["id"]]["body"]
    assert "LEWAT 3 hari" in kabar[d["vid"]]["title"] and "Biaya masuk" in kabar[d["vid"]]["title"]


async def _po_belum_ditagih(db, sup, *, diterima, harga=10_000, qty=100):
    pid = uid("po")
    await db.purchase_orders.insert_one({
        "id": pid, "po_number": pid.upper(), "entity_id": KSC, "supplier_id": sup, "supplier_name": "Pemasok PP-22", "status": "partial" if diterima else "pending",
        "payment_due_date": hari(-9), "total_amount": qty * harga, "grand_total": qty * harga, "outstanding": qty * harga, "nilai_tanpa_ppn": True,
        "items": [{"line_id": "L1", "product_id": uid("prd"), "sku": "PP22", "product_name": "Kain", "unit": "yard", "quantity": qty, "price": harga, "discount_percent": 10,
                   "line_total": qty * harga * 0.9, "received_qty": diterima}], "created_at": now_iso(), "updated_at": now_iso()})
    if diterima:
        from services import gl_service as gl
        tid = uid("tsk")
        await db.wms_tasks.insert_one({"id": tid, "flow_type": "inbound", "status": "completed", "po_id": pid, "entity_id": KSC, "created_at": now_iso(), "completed_at": now_iso()})
        await gl.post_goods_receipt(task_id=tid, entity_id=KSC, amount=diterima * harga * 0.9, label=pid.upper(), po_id=pid)
    return pid


async def test_meja_tidak_menulis_barang_yang_belum_datang_sebagai_hutang(db, d):
    """PG-1122 — PO tanpa tagihan: hanya sebesar barang yang sudah diterima; PO yang belum datang bukan hutang."""
    from services.work_desk_service import _keu_hutang
    datang, belum = await _po_belum_ditagih(db, d["sup"], diterima=40), await _po_belum_ditagih(db, d["sup"], diterima=0)
    _q, baris = await _keu_hutang({"entity_id": KSC}, [KSC], None)
    milik = {r["ref_id"]: r for r in baris}
    assert belum not in milik
    assert (milik[datang]["value"], milik[datang]["action"]) == (360_000, "Catat tagihan")
    assert milik[d["bon"]["id"]]["action"] == "Buka kontrabon" and milik[d["bon"]["id"]]["payment_due_date"] == hari(5)
    assert (milik[d["vid"]]["ref_type"], milik[d["vid"]]["value"], milik[d["vid"]]["overdue"]) == ("landed_cost", 300_000, True)
    assert d["maju"]["id"] not in milik   # 14 hari lagi


async def test_barang_belum_ditagih_satu_hitungan(klien, db, d):
    """PG-1121 — Kontrabon dan Hutang › Barang Belum Ditagih membaca nilai yang sama: sesudah diskon, dikurangi yang diretur."""
    from services.contra_bon_service import unbilled_receipts
    from services.grir_service import list_grir
    pid = await _po_belum_ditagih(db, d["sup"], diterima=40)
    kb = next(r for r in (await unbilled_receipts([KSC], entity_id=KSC))["rows"] if r["po_id"] == pid)
    gr = next(r for r in (await list_grir(KSC, page_size=5000))["items"] if r["po_id"] == pid)
    assert (kb["unbilled_value"], kb["age_days"]) == (gr["balance"], gr["age_days"]) == (360_000, 0)
    semua_kb, semua_gr = await unbilled_receipts([KSC], entity_id=KSC), await list_grir(KSC, page_size=5000)
    assert semua_kb["total_value"] == round(sum(r["balance"] for r in semua_gr["items"]), 2)
    assert {(r["po_id"] or r["doc_id"]) for r in semua_kb["rows"]} == {(r["po_id"] or r["doc_id"]) for r in semua_gr["items"]}


async def test_nota_debit_terpakai_sejak_memotong_tagihan(db, d):
    """PG-523 — kontrabon berpotongan yang baru dibayar sebagian: potongannya sudah mengurangi tagihan, jadi bukan nota terbuka lagi."""
    from routers.vendor_bills import _ap_reconciliation
    from services import gl_service as gl
    from services.subledger_check_service import nota_debit_terbuka
    rid = uid("ret")
    awal = (await _ap_reconciliation([KSC], 0))["debit_notes_open"]
    await db.purchase_returns.insert_one({"id": rid, "number": rid.upper(), "entity_id": KSC, "supplier_id": d["sup"], "status": "approved",
                                          "supplier_outcome": "ap_credit", "grand_total": 400_000, "total_amount": 400_000, "created_at": now_iso()})
    kode = await gl.account_for("pembelian.hutang", KSC)
    await db.journal_entries.insert_one({"id": uid("je"), "number": uid("JE"), "entity_id": KSC, "status": "posted", "source_type": "purchase_return", "source_id": rid,
                                         "date": now_iso(), "lines": [{"account_code": kode, "debit": 400_000, "credit": 0}, {"account_code": "1-1300", "debit": 0, "credit": 400_000}]})
    assert (await _ap_reconciliation([KSC], 0))["debit_notes_open"] - awal == 400_000
    await db.contra_bons.update_one({"id": d["cb"]}, {"$set": {"paid_total": 100_000, "potongan_diterapkan": True, "deductions": [
        {"id": "x", "kind": "purchase_return", "ref_id": rid, "amount": 400_000, "applied_at": now_iso()}]}})
    assert (await _ap_reconciliation([KSC], 0))["debit_notes_open"] - awal == 0
    assert rid not in await nota_debit_terbuka(KSC)


async def test_biaya_masuk_dihitung_sama_di_dua_pemeriksaan(db, d):
    """PG-1171 — cek harian per pihak juga menghitung biaya masuk yang belum dibayar."""
    from services.subledger_check_service import _pembantu
    from services.book_date import tanggal_buku
    assert (await _pembantu(KSC, tanggal_buku()))["hutang_usaha"][d["sup"]] == HUTANG["jumlah"] * 100


# ═══ PG-1353 — jatuh tempo diganti dengan alasan ═════════════════════════════════════════════════════════════════════
async def test_jatuh_tempo_tagihan_bisa_diganti_dengan_alasan(klien, db, d):
    alamat = f"/api/vendor-bills/{d['maju']['id']}/jatuh-tempo"
    r = await klien.patch(alamat, headers=d["h"], json={"due_date": hari(30), "reason": ""})
    assert r.status_code == 400, r.text
    r = await klien.patch(alamat, headers=d["h"], json={"due_date": hari(30), "reason": "Pemasok setuju mundur"})
    assert r.status_code == 200 and r.json()["due_date"] == hari(30), r.text
    b = await db.vendor_bills.find_one({"id": d["maju"]["id"]}, {"_id": 0})
    assert "Pemasok setuju mundur" in b["timeline"][-1]["note"] and hari(14) in b["timeline"][-1]["note"], b["timeline"]
    r = await klien.patch(alamat, headers=d["h"], json={"due_date": hari(-60), "reason": "salah ketik"})
    assert r.status_code == 400 and "sebelum tanggal tagihan" in r.json()["detail"], r.text
    r = await klien.patch(f"/api/vendor-bills/{d['bon']['id']}/jatuh-tempo", headers=d["h"], json={"due_date": hari(30), "reason": "mundur"})
    assert r.status_code == 409 and d["cb"].upper() in r.json()["detail"], r.text   # jadwalnya milik kontrabon
    r = await klien.patch(f"/api/vendor-bills/{d['lain'][0]['id']}/jatuh-tempo", headers=d["h"], json={"due_date": hari(30), "reason": "mundur"})
    assert r.status_code == 409, r.text   # sudah lunas


async def test_cek_harian_membandingkan_total_hutang_semua_layar(db, d, monkeypatch):
    from services import cashflow_forecast_service as cf
    from services import subledger_check_service as sc
    per_layar = await sc.hutang_semua_layar(KSC)
    assert len(per_layar) == 4 and len(set(per_layar.values())) == 1, per_layar
    assert not [b for b in (await sc.periksa(KSC, simpan=False))["buku"] if b["buku"] == "hutang_layar"]

    async def menyimpang(_q):
        return {"total_outflow": per_layar["Hutang › Tagihan"] / 100 - JT}
    monkeypatch.setattr(cf, "cashflow_forecast", menyimpang)   # satu layar kembali menghitung sendiri
    hasil = await sc.periksa(KSC, simpan=False)
    (b,) = [b for b in hasil["buku"] if b["buku"] == "hutang_layar"]
    assert (hasil["status"], b["status"], b["selisih"], b["catatan"]) == ("merah", "merah", -JT, "Berbeda dari Hutang › Tagihan: Perkiraan arus kas.")
