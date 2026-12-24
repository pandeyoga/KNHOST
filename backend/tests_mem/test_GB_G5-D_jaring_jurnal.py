"""G5-D — jaring jurnal saat aplikasi menyala: dokumen yang gagal atau bulannya terkunci tampil di Posting Gagal, dicoba lagi
setiap menyala sampai berhasil, dan dokumen lama lainnya tidak dibaca ulang."""
import datetime as dt

import pytest

import bootstrap
from core_utils import now_iso
from tests_mem.pembantu import tutup_periode

KSC = "ent_ksc"
LAMA = (dt.datetime.now(dt.timezone.utc).replace(day=15) - dt.timedelta(days=120)).replace(day=15, hour=5).isoformat()
JENIS = {"cash_transactions": "cash_transaction", "vendor_bills": "vendor_bill", "shipments": "shipment"}


def _kas(kid, **lain):
    return {"id": kid, "number": kid.upper(), "entity_id": KSC, "account_type": "kas_besar", "direction": "out", "amount": 25000,
            "category": "biaya_operasional", "description": "Biaya uji", "ref_type": "manual", "status": "posted", "txn_date": LAMA[:10],
            "created_at": LAMA, "updated_at": LAMA, **lain}


def _tagihan(bid):
    return {"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "supplier_id": "sup_g5d", "supplier_name": "Pemasok Uji",
            "status": "posted", "bill_type": "po", "grand_total": 50000, "ppn_amount": 0, "bill_date": LAMA[:10], "posted_at": LAMA,
            "created_at": LAMA, "updated_at": LAMA}


async def _kirim(db, akhiran, **sj):
    oid, sid = f"so_jrg_{akhiran}", f"shp_jrg_{akhiran}"
    await db.sales_orders.insert_one({
        "id": oid, "number": oid.upper(), "entity_id": KSC, "customer_id": "cust_jrg", "customer_name": "Toko Jaring", "status": "done",
        "items": [{"product_id": "prd_jrg", "quantity": 10, "unit": "yard", "price": 10000, "line_total": 100000, "unit_cost": 4000}],
        "subtotal": 100000, "total": 100000, "grand_total": 100000, "tax_amount": 0, "created_at": LAMA, "updated_at": LAMA})
    await db.shipments.insert_one({
        "id": sid, "shipment_no": sid.upper(), "entity_id": KSC, "order_id": oid, "product_id": "prd_jrg", "qty": 10, "unit": "yard",
        "status": "dispatched", "rolls": [{"roll_id": "r", "length": 10, "unit_cost": 4000}], "created_at": LAMA, "updated_at": LAMA, **sj})
    return sid


async def _status(db, koleksi, did):
    return (await db[koleksi].find_one({"id": did}, {"_id": 0})).get("gl_status")


async def _panel(klien, kepala):
    r = await klien.get("/api/finance/posting-failures", headers=kepala, params={"page_size": 200})
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["items"]}


async def _jurnal(db, did):
    return await db.journal_entries.count_documents({"source_id": did, "status": {"$ne": "void"}})


@pytest.fixture(scope="module")
async def terkunci(aplikasi, db):
    """Bulan LAMA terkunci; tiga dokumen lama tanpa jurnal dan tanpa status; batasnya sudah terlanjur maju (versi lama)."""
    tutup = await tutup_periode(KSC, LAMA[:7])
    await db.cash_transactions.insert_one(_kas("cash_jrg_lama"))
    await db.vendor_bills.insert_one(_tagihan("vb_jrg_lama"))
    sid = await _kirim(db, "lama")
    await db.migrations.replace_one({"id": "gl_isi_ulang"}, {
        "id": "gl_isi_ulang", "sejak": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)).isoformat()}, upsert=True)
    return tutup, {"cash_transactions": "cash_jrg_lama", "vendor_bills": "vb_jrg_lama", "shipments": sid}


async def test_dokumen_lama_di_bulan_terkunci_tampil_di_posting_gagal(terkunci, klien, kepala_admin, db):
    _, dok = terkunci
    await bootstrap.isi_ulang_jurnal()
    panel = await _panel(klien, kepala_admin)
    for koleksi, did in dok.items():
        assert await _status(db, koleksi, did) == "failed", koleksi
        assert panel[did]["kind"] == JENIS[koleksi] and "DITUTUP" in panel[did]["error"], panel.get(did)
        assert await _jurnal(db, did) == 0


async def test_dicoba_lagi_setiap_menyala_sampai_bulannya_dibuka(terkunci, klien, kepala_admin, db):
    tutup, dok = terkunci
    for _ in range(2):   # batasnya tidak maju melewati dokumen yang belum berhasil
        await bootstrap.isi_ulang_jurnal()
        assert [await _status(db, k, d) for k, d in dok.items()] == ["failed"] * 3
    await db.period_closings.update_one({"id": tutup["id"]}, {"$set": {"status": "reopened"}})
    try:
        await bootstrap.isi_ulang_jurnal()
        panel = await _panel(klien, kepala_admin)
        for koleksi, did in dok.items():
            assert await _status(db, koleksi, did) == "posted" and did not in panel, koleksi
        assert await _jurnal(db, dok["shipments"]) == 2      # pendapatan dan HPP
        assert await _jurnal(db, dok["cash_transactions"]) == 1 and await _jurnal(db, dok["vendor_bills"]) == 1
        await bootstrap.isi_ulang_jurnal()
        assert await _jurnal(db, dok["shipments"]) == 2
    finally:
        await db.period_closings.update_one({"id": tutup["id"]}, {"$set": {"status": "closed"}})


async def test_surat_jalan_yang_kirimnya_terhenti_tidak_diganti_statusnya(terkunci, db):
    """`pending` = langkah sesudah kirim belum jalan (diteruskan dari Posting Gagal); jaring jurnal tidak menimpanya."""
    sid = await _kirim(db, "henti", gl_status="pending", created_at=LAMA)
    from services import gl_service
    await gl_service.backfill_journals()
    assert await _status(db, "shipments", sid) == "pending"
    await db.shipments.delete_one({"id": sid})


async def test_nyala_berikutnya_tidak_membaca_dokumen_lama_yang_sudah_beres(terkunci, db, monkeypatch):
    from services import gl_service
    await bootstrap.isi_ulang_jurnal()
    dibaca = []
    asli = gl_service._sudah_berjurnal

    async def catat(jenis, ids):
        ids = list(ids)
        dibaca.extend(ids)
        return await asli(jenis, ids)
    monkeypatch.setattr(gl_service, "_sudah_berjurnal", catat)
    await db.cash_transactions.insert_one(_kas("cash_jrg_baru", txn_date=now_iso()[:10], created_at=now_iso()))
    await bootstrap.isi_ulang_jurnal()
    assert "cash_jrg_baru" in dibaca and "cash_jrg_lama" not in dibaca and "vb_jrg_lama" not in dibaca
    assert await _jurnal(db, "cash_jrg_baru") == 1


async def test_banyak_yang_gagal_dicoba_bergiliran(terkunci, db, monkeypatch):
    """Dokumen gagal yang sangat banyak tidak membuat aplikasi lama menyala: tiap menyala sebagian, yang terlama dulu."""
    from services import gl_service
    monkeypatch.setattr(gl_service, "ULANG_GAGAL", 2, raising=False)
    await db.cash_transactions.insert_many([_kas(f"cash_jrg_{i}", gl_status="failed", gl_failed_at=f"2026-01-0{i + 1}T00:00:00+00:00")
                                            for i in range(4)])
    dicoba = []
    asli = gl_service._post_cash_transaction

    async def catat(txn):
        dicoba.append(txn["id"])
        return await asli(txn)
    monkeypatch.setattr(gl_service, "_post_cash_transaction", catat)
    await bootstrap.isi_ulang_jurnal()
    assert dicoba == ["cash_jrg_0", "cash_jrg_1"]
    await bootstrap.isi_ulang_jurnal()
    assert dicoba[2:] == ["cash_jrg_2", "cash_jrg_3"]
    await db.cash_transactions.delete_many({"id": {"$in": [f"cash_jrg_{i}" for i in range(4)]}})


async def test_reklas_uang_muka_yang_gagal_menandai_surat_jalannya(terkunci, db, monkeypatch):
    from services import gl_service
    sid = await _kirim(db, "reklas", created_at=now_iso())
    await db.sales_orders.update_one({"id": "so_jrg_reklas"}, {"$set": {
        "updated_at": now_iso(), "payments": [{"amount": 30000, "gl_bucket": "advance"}]}})
    asli = gl_service.post_advance_reclass

    async def gagal(order):
        if order.get("id") == "so_jrg_reklas":
            raise RuntimeError("reklas uji gagal")
        return await asli(order)
    monkeypatch.setattr(gl_service, "post_advance_reclass", gagal)
    await bootstrap.isi_ulang_jurnal()
    d = await db.shipments.find_one({"id": sid}, {"_id": 0})
    assert (d.get("gl_status"), d.get("gl_error")) == ("failed", "reklas uji gagal")
    monkeypatch.setattr(gl_service, "post_advance_reclass", asli)
    await bootstrap.isi_ulang_jurnal()
    assert await _status(db, "shipments", sid) == "posted"


async def test_batas_tidak_maju_selama_ada_yang_gagal_tanpa_tempat_tampil(terkunci, db, monkeypatch):
    """Uang muka pesanan tanpa surat jalan tidak punya baris di Posting Gagal: batas pemeriksaannya tetap di tempat."""
    from services import gl_service
    await bootstrap.isi_ulang_jurnal()
    batas = await db.migrations.find_one({"id": "gl_isi_ulang"}, {"_id": 0})
    await db.sales_orders.insert_one({"id": "so_jrg_yatim", "number": "SO-JRG-YATIM", "entity_id": KSC, "status": "done", "items": [],
                                      "grand_total": 1000, "created_at": now_iso(), "updated_at": now_iso(),
                                      "payments": [{"amount": 1000, "gl_bucket": "advance"}]})

    async def gagal(order):
        raise RuntimeError("reklas uji gagal")
    monkeypatch.setattr(gl_service, "post_advance_reclass", gagal)
    await bootstrap.isi_ulang_jurnal()
    sesudah = await db.migrations.find_one({"id": "gl_isi_ulang"}, {"_id": 0})
    kunci = [k for k in batas if k not in ("id", "applied_at")]
    assert kunci and all(sesudah[k] == batas[k] for k in kunci)
    await db.sales_orders.delete_one({"id": "so_jrg_yatim"})
