"""G1-G (SKM-03, 05–14) — layar dan cetakan membaca kolom yang benar-benar ditulis, sehingga angkanya tidak lagi 0/kosong.

    python -m pytest "backend/tests_mem/test_GB_G1-G_kolom_tersimpan.py" -n 0 -q
"""
import html as _html
import re
import uuid

import pytest

pytestmark = pytest.mark.anyio
PT = "ent_ksc"
T0 = "2026-12-02T03:00:00+00:00"


def _u(awal: str) -> str:
    return f"{awal}_{uuid.uuid4().hex[:8]}"


# ── SKM-03 — voucher biaya masuk dibuat lewat layar, lalu dicetak ───────────────────────────────────────────────────
async def test_voucher_biaya_masuk_tercetak_sebesar_nilainya(klien, db, kepala_admin):
    po, rid = _u("po"), _u("roll")
    await db.purchase_orders.insert_one({"id": po, "po_number": f"PO/{po[-6:]}", "entity_id": PT, "status": "completed",
                                         "supplier_name": "CV Benang", "items": [], "created_at": T0})
    await db.inventory_rolls.insert_one({"id": rid, "roll_no": "RL-SKM03", "product_id": "prod_skm03", "owner_entity_id": PT, "entity_id": PT,
                                         "warehouse_id": "wh_jakarta", "status": "available", "length_initial": 100.0, "unit": "yard",
                                         "length_remaining": 100.0, "unit_cost": 1000.0, "base_unit_cost": 1000.0, "po_id": po,
                                         "acquired": {"via": "po", "ref_type": "purchase_order", "ref_id": po}, "created_at": T0})
    r = await klien.post("/api/landed-costs", headers=kepala_admin, json={
        "po_ids": [po], "provider_name": "CV Angkut Cepat", "basis": "value", "entity_id": PT, "voucher_date": "2026-12-18",
        "cost_lines": [{"category": "freight", "description": "Truk engkel", "amount": 1300000},
                       {"category": "other", "description": "Tol dan parkir", "amount": 200000}]})
    assert r.status_code == 200, r.text
    v = r.json()
    r = await klien.get(f"/api/pdf/render/landed_cost/{v['id']}", headers=kepala_admin, params={"format": "html"})
    assert r.status_code == 200, r.text
    teks = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", r.text)).replace("\u00a0", " "))
    for isi in ("Rp 1.500.000", "Rp 1.300.000", "Rp 200.000", "Truk engkel", "Tol dan parkir", "CV Angkut Cepat", "18 Des 2026",
                f"PO/{po[-6:]}", v["voucher_number"]):
        assert isi in teks, (isi, teks[:1200])
    # Jejak Dokumen & rangkaian PO menyebut nilai dan penyedia yang sama
    from services import doc_refs_service as refs
    from services.document_relations_service import build_relations
    assert refs.number_of("landed_cost", v) == v["voucher_number"]
    simpul = next(d for s in (await build_relations("purchase_order", po))["stages"] if s["key"] == "landed_cost" for d in s["docs"])
    assert simpul["amount"] == 1500000 and simpul["title"] == "CV Angkut Cepat"


# ── SKM-05 — pemeriksaan sebelum PT diarsipkan ──────────────────────────────────────────────────────────────────────
async def test_pemeriksaan_arsip_pt(db, aplikasi):
    from services import entity_lifecycle_service as els
    e = _u("ent")
    assert await els._open_balances(e) == []
    await db.interco_accounts.insert_one({"id": _u("ica"), "entity_id": e, "outstanding": -750000.0})
    await db.inventory_rolls.insert_many([
        {"id": _u("r"), "owner_entity_id": e, "status": s} for s in ("available", "delivered", "returned_supplier", "consumed")])
    saldo = {b["key"]: b["amount"] for b in await els._open_balances(e)}
    assert saldo == {"antar_pt": 750000.0, "stok": 1}, saldo   # yang sudah terkirim/diretur/terpakai bukan stok
    await db.period_closings.insert_one({"id": _u("pc"), "entity_id": e, "status": "closed", "period_label": "Nov 2026",
                                         "start_date": "2026-11-01", "end_date": "2026-11-30"})
    await db.journal_entries.insert_many([{"id": _u("je"), "entity_id": e, "date": d} for d in ("2026-11-15", "2026-11-30", "2026-12-01")])
    p = await els._open_periods(e)
    assert p == {"journals_after_last_closing": 1, "last_closing": "Nov 2026"}, p


# ── SKM-06 — performa pemasok tahu kapan PO selesai ─────────────────────────────────────────────────────────────────
async def test_po_selesai_mencatat_waktunya(db, aplikasi):
    from routers.purchase_orders import recompute_po_status
    from services.ai_ops_metrics import po_selesai_pada
    po = _u("po")
    await db.purchase_orders.insert_one({"id": po, "po_number": po, "entity_id": PT, "status": "pending", "created_at": T0,
                                         "items": [{"product_id": "p", "quantity": 10.0, "received_qty": 10.0, "unit": "yard"}]})
    await recompute_po_status(po)
    d = await db.purchase_orders.find_one({"id": po}, {"_id": 0})
    assert d["status"] == "completed" and d["completed_at"] and po_selesai_pada(d) == d["completed_at"]
    lama = {"status": "completed", "timeline": [{"event": "received", "at": "2026-12-01"}, {"event": "completed", "at": "2026-12-05"}],
            "last_received_at": "2026-12-04"}
    assert po_selesai_pada(lama) == "2026-12-05"             # PO lama: dari riwayatnya
    assert po_selesai_pada({**lama, "status": "partial"}) == ""


# ── SKM-07 — hasil makloon pesanan khusus ───────────────────────────────────────────────────────────────────────────
async def test_hasil_makloon_dibaca_dari_langkah_terakhir(db, aplikasi):
    from services.special_order_fulfillment import _doc_status
    m = _u("mko")
    await db.makloon_orders.insert_one({"id": m, "mko_number": m, "entity_id": PT, "status": "in_process", "steps": [
        {"seq": 1, "status": "received", "actual_output_qty": 580.0, "makloon_name": "CV Celup"},
        {"seq": 2, "status": "received", "actual_output_qty": 552.5, "makloon_name": "CV Printing"}]})
    assert (await _doc_status({"type": "mko", "id": m}))["received_qty"] == 552.5
    await db.makloon_orders.update_one({"id": m}, {"$unset": {"steps.1.actual_output_qty": ""}})
    assert (await _doc_status({"type": "mko", "id": m}))["received_qty"] == 0   # langkah terakhir belum kembali


# ── SKM-08 — kapan barang tiba (Papan PO, umur barang belum ditagih) ────────────────────────────────────────────────
def test_waktu_barang_tiba_dari_pindai_terakhir():
    from services.po_board_service import waktu_terima
    t = {"scan_log": [{"timestamp": "2026-12-03T02:00:00+00:00"}, {"timestamp": "2026-12-05T02:00:00+00:00"}],
         "updated_at": "2026-12-20T02:00:00+00:00"}
    assert waktu_terima(t) == "2026-12-05T02:00:00+00:00"
    assert waktu_terima({"scan_log": [], "updated_at": "2026-12-20"}) == "2026-12-20"


# ── SKM-09 — rangkaian dokumen: nilai tagihan termasuk PPN, retur memakai nilai nota kreditnya ──────────────────────
async def test_nilai_di_rangkaian_dokumen(db, aplikasi):
    from services.document_relations_service import build_relations
    po, so = _u("po"), _u("so")
    await db.purchase_orders.insert_one({"id": po, "po_number": po, "entity_id": PT, "created_at": T0, "items": []})
    await db.vendor_bills.insert_one({"id": _u("vb"), "bill_number": "VB-SKM09", "po_id": po, "entity_id": PT, "total_amount": 100000.0,
                                      "grand_total": 111000.0, "status": "posted", "created_at": T0})
    await db.wms_tasks.insert_one({"id": "wms_abcdef123456", "po_id": po, "flow_type": "inbound", "entity_id": PT, "created_at": T0})
    s = {x["key"]: x["docs"] for x in (await build_relations("purchase_order", po))["stages"]}
    assert s["bill"][0]["amount"] == 111000.0 and s["grn"][0]["number"] == "GRN-123456"
    await db.sales_orders.insert_one({"id": so, "number": so, "entity_id": PT, "created_at": T0, "items": []})
    await db.sales_returns.insert_one({"id": _u("sr"), "number": "SRET-SKM09", "order_id": so, "entity_id": PT, "status": "credit_settled",
                                       "credit_note_amount": 416250.0, "created_at": T0})
    semua = [d for x in (await build_relations("sales_order", so))["stages"] for d in x["docs"]]
    assert next(d for d in semua if d["number"] == "SRET-SKM09")["amount"] == 416250.0


# ── SKM-10 — nomor permintaan penawaran di Jejak Dokumen ────────────────────────────────────────────────────────────
def test_nomor_rfq_dan_biaya_masuk_di_jejak_dokumen():
    from services import doc_refs_service as refs
    assert refs.number_of("rfq", {"id": "rfq_x", "rfq_number": "RFQ-00009"}) == "RFQ-00009"
    assert refs.number_of("landed_cost", {"id": "lcv_x", "voucher_number": "LCV-00007"}) == "LCV-00007"


# ── kode karyawan di buku pembantu ──────────────────────────────────────────────────────────────────────────────────
async def test_kode_karyawan_terbaca_di_buku_pembantu(db, aplikasi):
    from services import gl_service
    e = _u("emp")
    await db.hr_employees.insert_one({"id": e, "code": "KRY-0042", "name": "Budi Uji SKM", "entity_id": PT, "status": "active"})
    for cari in ("KRY-0042", "Budi Uji SKM"):
        assert [x["code"] for x in await gl_service.pilihan_pihak("karyawan", PT, cari)] == ["KRY-0042"]
    assert (await gl_service.pihak_milik_pt("karyawan", e, PT))["code"] == "KRY-0042"


# ── SKM-12 — meja kerja gudang menyebut nama gudang transfer ────────────────────────────────────────────────────────
async def test_transfer_menunggu_persetujuan_menyebut_nama_gudang(db, aplikasi):
    from services.work_desk_service import warehouse_admin_desk
    await db.warehouses.insert_many([{"id": "wh_skm_a", "name": "Gudang Asal SKM", "zones": []}, {"id": "wh_skm_b", "name": "Gudang Tujuan SKM", "zones": []}])
    t = _u("trn")
    await db.warehouse_transfers.insert_one({"id": t, "code": "TRF-SKM12", "entity_id": PT, "status": "waiting_approval", "items": [],
                                             "source_warehouse_id": "wh_skm_a", "dest_warehouse_id": "wh_skm_b", "created_at": T0})
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    meja = await warehouse_admin_desk(admin, {"entity_id": PT}, [PT])
    baris = [r for q in meja["queues"] for r in q["rows"] if r.get("ref_id") == t]
    assert baris and baris[0]["title"] == "Gudang Asal SKM → Gudang Tujuan SKM", baris


# ── SKM-13 — perkiraan tiba di rujukan pemenuhan pesanan ────────────────────────────────────────────────────────────
async def test_perkiraan_tiba_dari_po(db, aplikasi):
    from services.sales_p04_service import _supply_refs
    pr, po = _u("pr"), _u("po")
    await db.purchase_orders.insert_one({"id": po, "po_number": po, "entity_id": PT, "status": "pending", "expected_delivery_date": "2026-12-30"})
    await db.purchase_requisitions.insert_one({"id": pr, "status": "converted", "po_id": po, "items": [{"product_id": "p13", "quantity": 5}]})
    r = await _supply_refs({"id": "so13", "fulfillment_decisions": [{"mode": "purchase", "parts": [
        {"product_id": "p13", "mode": "purchase", "qty": 5, "ref_type": "purchase_requisition", "ref_id": pr}]}]}, "p13")
    assert [x["eta"] for x in r] == ["2026-12-30"], r
