"""G5-B putaran 3 — janji hanya dipenuhi barang dari kedatangan itu sendiri.

Hitungan tangan (stok 0; B = pesanan yang lebih tua, terikat PO Januari; A terikat PO Februari):
  Januari 300, datang 150 lalu ditutup   → B terisi 150, 150-nya belum ada pasokannya; Februari 400 tiba → A 400, B tetap 150;
  Januari 300 ditolak periksa mutu semua → B 300 belum ada pasokannya; Februari 400 tiba → A 400, B 0;
  Januari 400 di karantina, A 300        → tetap 300 untuk A; pesanannya naik ke 320 → 320; lulus → A 320, sisanya 80 ke antrean.
Bagian yang gugur dikabarkan ke sales pesanannya. PO baru, naik, mundur, dan batal langsung mengubah ikatan yang menunggu.

    python -m pytest "backend/tests_mem/test_GB_G5-B_janji.py" -n 0 -q
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

import pytest

from core_utils import now_iso
from pembantu_bsk import gudang, pemasok, uid
from pembantu_prn import larik_tapis
from test_GB_G1D_lot import KSC, _kain, _pesan, _toko

pytestmark = pytest.mark.anyio
PELAKU = {"id": "u", "name": "Uji", "role": "admin"}


@pytest.fixture
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


@pytest.fixture
async def siap(db, aplikasi):
    pid = await _kain(db)
    return {"pid": pid, "b": await _toko(db, "allow_mixed"), "a": await _toko(db, "allow_mixed"), "x": await _toko(db, "allow_mixed"),
            "sup": await pemasok(db, KSC), "wh": await gudang(db, KSC)}


@pytest.fixture
def tanpa_qc(monkeypatch):
    async def mati(_ent):
        return False
    monkeypatch.setattr("services.inbound_qc_common.qc_on_receipt_enabled", mati)


async def _po(db, siap, qty: float, eta: str, status: str = "pending", **lain) -> str:
    po, n = uid("po"), round(qty * 1000, 2)
    await db.purchase_orders.insert_one({
        "id": po, "po_number": f"PO-{po[-5:]}", "status": status, "version": 1, "entity_id": KSC, "warehouse_id": siap["wh"],
        "warehouse_name": "Gudang Uji", "supplier_id": siap["sup"], "supplier_name": "Pemasok Uji", "tax_mode": "none",
        "expected_delivery_date": eta, "created_by": "Pembelian Uji", "created_by_id": "usr_pembelian_uji",
        "created_at": now_iso(), "updated_at": now_iso(), "timeline": [],
        "items": [{"line_id": "L1", "product_id": siap["pid"], "sku": "K", "product_name": "Kain", "quantity": qty,
                   "received_qty": 0, "unit": "yard", "base_unit": "yard", "quantity_base": qty, "price": 1000,
                   "discount_percent": 0, "subtotal": n, "line_total": n}],
        "total_amount": n, "order_discount_percent": 0, "net_subtotal": n, "dpp": n, "ppn_amount": 0, "grand_total": n, **lain})
    return po


async def _tiba(klien, h, db, siap, po: str, qty: float) -> str:
    """Barang PO tiba sebanyak `qty` lewat pintu penerimaan yang sebenarnya."""
    tid = uid("tsk")
    await db.wms_tasks.insert_one({
        "id": tid, "flow_type": "inbound", "status": "qc_check", "po_id": po, "po_number": f"PO-{po[-5:]}",
        "product_id": siap["pid"], "warehouse_id": siap["wh"], "entity_id": KSC, "quantity": qty, "expected_qty": qty,
        "received_qty": qty, "unit": "yard", "legacy_in_flight": True, "qc_plan": {"mode": "none"},
        "supplier_dn_number": f"SJ-{tid[-6:]}", "created_at": now_iso()})
    r = await klien.post(f"/api/inbound/tasks/{tid}/complete", headers=h, json={})
    assert r.status_code == 200, r.text
    return tid


async def _putus(klien, h, tid: str, terima: bool) -> None:
    """Hasil periksa mutu keluar lewat pintunya: SPK Inspeksi yang lahir bersama penerimaannya ditutup."""
    from db import db
    from pembantu_rqc_qc import tugaskan
    spk = await db.inspections.find_one({"task_id": tid}, {"_id": 0})
    await tugaskan(klien, h, spk["id"])
    for ln in spk["lines"]:
        with larik_tapis():
            r = await klien.post(f"/api/inspections/{spk['id']}/lines/{ln['id']}/inspect", headers=h, json={
                "part": "md_quality", "color_result": "sesuai", "handfeel_result": "sesuai", "decision": "terima" if terima else "tolak"})
        assert r.status_code == 200, r.text
    r = await klien.post(f"/api/inspections/{spk['id']}/finish", headers=h, json={
        "decision": "terima" if terima else "tolak", "remark": "Sesuai pesanan" if terima else "Kain belang di seluruh roll",
        **({} if terima else {"reject_disposition": "damaged"})})
    assert r.status_code == 200, r.text


async def _pending(klien, h, cus, siap, qty) -> Dict[str, Any]:
    r = await _pesan(klien, h, cus, siap["pid"], qty, allow_backorder=True)
    assert r.status_code == 200, r.text
    return r.json()


async def _lihat(klien, h, so) -> Tuple[float, float, float]:
    """(sudah ditahan untuk pesanan ini, dari kedatangan, belum ada pasokannya)."""
    r = await klien.get(f"/api/sales-orders/{so['id']}", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    p = next(iter(d.get("pasokan") or []), {"dari_kedatangan": 0, "belum_ada_pasokan": 0})
    return d["items"][0]["reserved_qty"], p["dari_kedatangan"], p["belum_ada_pasokan"]


async def _ikatan(db, so) -> list:
    d = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0, "backorders": 1})
    return [(k["doc_id"], k["qty"]) for b in d["backorders"] for k in b.get("kedatangan") or []]


async def _kabar(db, so) -> list:
    return [n async for n in db.notifications.find({"type": "pasokan_gugur", "doc_id": so["id"], "recipient_user": "usr_sales_uji"})]


async def _keep_pending(klien, h, so) -> Dict[str, Any]:
    d = (await klien.get("/api/sales/keep-pending", headers=h, params={"entity_id": KSC})).json()
    return next(o for g in d["pending"] for o in g["orders"] if o["order_id"] == so["id"])


async def _sales(db, *pesanan) -> None:
    await db.users.update_one({"id": "usr_sales_uji"}, {"$set": {"id": "usr_sales_uji", "name": "Sales Uji", "status": "active",
                                                                "email": "sales.uji@uji.id", "role": "sales"}}, upsert=True)
    for so in pesanan:
        await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"sales_id": "usr_sales_uji", "sales_team": []}})


async def _b_lalu_a(klien, h, db, siap, b=300.0, a=400.0):
    jan = await _po(db, siap, 300, "2027-01-05")
    pb = await _pending(klien, h, siap["b"], siap, b)
    feb = await _po(db, siap, 400, "2027-02-10")
    pa = await _pending(klien, h, siap["a"], siap, a)
    await _sales(db, pa, pb)
    assert (await _ikatan(db, pb), await _ikatan(db, pa)) == ([(jan, b)], [(feb, a)])
    return jan, feb, pb, pa


async def test_kedatangan_ditutup_kurang_tidak_merebut_kedatangan_lain(klien, db, h, siap, tanpa_qc):
    jan, feb, b, a = await _b_lalu_a(klien, h, db, siap)
    await _tiba(klien, h, db, siap, jan, 150)
    assert await _lihat(klien, h, b) == (150, 150, 0) and not await _kabar(db, b), "sisanya masih akan datang"
    r = await klien.post(f"/api/purchase-orders/{jan}/close", headers=h, json={"reason": "Pemasok kehabisan benang"})
    assert r.status_code == 200, r.text
    assert await _lihat(klien, h, b) == (150, 0, 150) and await _ikatan(db, b) == []
    [n] = await _kabar(db, b)
    assert "150 yard" in n["body"] and b["number"] in n["title"] + n["body"]
    await _tiba(klien, h, db, siap, feb, 400)
    assert await _lihat(klien, h, a) == (400, 0, 0) and await _lihat(klien, h, b) == (150, 0, 150)
    assert not await _kabar(db, a) and len(await _kabar(db, b)) == 1


async def test_barang_ditolak_periksa_mutu_tidak_merebut_kedatangan_lain(klien, db, h, siap):
    jan, feb, b, a = await _b_lalu_a(klien, h, db, siap)
    tid = await _tiba(klien, h, db, siap, jan, 300)
    await _putus(klien, h, tid, False)
    assert await _lihat(klien, h, b) == (0, 0, 300) and await _ikatan(db, b) == [] and len(await _kabar(db, b)) == 1
    tid = await _tiba(klien, h, db, siap, feb, 400)
    await _putus(klien, h, tid, True)
    assert await _lihat(klien, h, a) == (400, 0, 0) and await _lihat(klien, h, b) == (0, 0, 300)
    peristiwa = await db.doc_events.find({"doc_id": b["id"], "event": {"$ne": "status"}}).to_list(20)
    assert any("300 yard" in e["note"] for e in peristiwa), peristiwa


async def test_barang_di_karantina_tetap_milik_pesanannya(klien, db, h, siap):
    from services.stock_bucket_service import pending_so_board
    mar = await _po(db, siap, 400, "2027-03-01")
    x = await _pending(klien, h, siap["x"], siap, 400)     # lebih tua
    jan = await _po(db, siap, 400, "2027-01-05")
    a = await _pending(klien, h, siap["a"], siap, 300)
    assert (await _ikatan(db, x), await _ikatan(db, a)) == ([(mar, 400)], [(jan, 300)])
    tid = await _tiba(klien, h, db, siap, jan, 400)
    assert await _lihat(klien, h, a) == (0, 300, 0)
    r = (await klien.get(f"/api/sales-orders/{a['id']}", headers=h)).json()["pasokan"][0]["kedatangan"]
    assert [(k["doc_id"], k["tahap"], k["eta"]) for k in r] == [(jan, "periksa_mutu", "")]
    papan = {p["order_id"]: p for p in await pending_so_board({"entity_id": KSC}) if p["product_id"] == siap["pid"]}
    assert (papan[a["id"]]["covered_qty"], papan[a["id"]]["uncovered_qty"]) == (300, 0)
    baris = await _keep_pending(klien, h, a)
    assert (baris["terikat"], baris["belum_ada_pasokan"], baris["kedatangan"][0]["tahap"]) == (300, 0, "periksa_mutu")
    await _putus(klien, h, tid, True)
    assert await _lihat(klien, h, a) == (300, 0, 0) and await _lihat(klien, h, x) == (100, 300, 0)


async def test_pesanan_diubah_saat_barangnya_diperiksa(klien, db, h, siap):
    from services import so_override_service as ov
    jan = await _po(db, siap, 400, "2027-01-05")
    a = await _pending(klien, h, siap["a"], siap, 300)
    tid = await _tiba(klien, h, db, siap, jan, 400)
    await ov.apply(a["id"], {"lines": [{"product_id": siap["pid"], "quantity": 320}], "note": "toko menambah pesanan"}, PELAKU)
    assert await _lihat(klien, h, a) == (0, 320, 0) and await _ikatan(db, a) == [(jan, 320)]
    x = await _pending(klien, h, siap["x"], siap, 400)
    await db.sales_orders.update_one({"id": x["id"]}, {"$set": {"created_at": "2020-01-01T00:00:00+00:00"}})   # lebih tua
    assert await _lihat(klien, h, x) == (0, 80, 320), "yang masih bebas boleh dijanjikan ke pesanan lain"
    await _putus(klien, h, tid, True)
    assert await _lihat(klien, h, a) == (320, 0, 0) and await _lihat(klien, h, x) == (80, 0, 320)
    assert not await _kabar(db, a)


async def test_saran_beli_menghitung_barang_di_karantina(klien, db, h, siap):
    from services.purchase_requisition_service import reorder_suggestions
    await db.products.update_one({"id": siap["pid"]}, {"$set": {"status": "active", "reorder_point": 100, "reorder_qty": 300}})

    async def disarankan() -> bool:
        return any(r["product_id"] == siap["pid"] for r in (await reorder_suggestions(KSC))["items"])
    assert await disarankan()
    jan = await _po(db, siap, 300, "2027-01-05")
    assert not await disarankan()
    tid = await _tiba(klien, h, db, siap, jan, 300)
    assert not await disarankan(), "barangnya sudah di gudang, menunggu periksa mutu"
    await _putus(klien, h, tid, False)
    assert await disarankan()


async def test_po_yang_dibuat_belakangan_langsung_terikat_menurut_antrean(klien, db, h, siap):
    b = await _pending(klien, h, siap["b"], siap, 300)
    a = await _pending(klien, h, siap["a"], siap, 200)
    po = await _po(db, siap, 400, "2027-01-05", status="waiting_approval", approval_status="pending",
                   required_approval_role="manager", approval_level_current=0, approval_chain=[])
    assert await _ikatan(db, b) == []
    r = await klien.post(f"/api/purchase-orders/{po}/approve", headers=h, json={})
    assert r.status_code == 200, r.text
    assert (await _ikatan(db, b), await _ikatan(db, a)) == ([(po, 300)], [(po, 100)])
    baris = [await _keep_pending(klien, h, so) for so in (b, a)]
    assert [(x["terikat"], x["perkiraan"], x["belum_ada_pasokan"]) for x in baris] == [(300, 0, 0), (100, 0, 100)]


async def _ubah_po(klien, h, po, **isi):
    from db import db
    versi = (await db.purchase_orders.find_one({"id": po})).get("version", 1)   # P1-C — layar revisi membawa versi yang dibuka
    r = await klien.post(f"/api/purchase-orders/{po}/amend", headers=h, json={"reason": "Pemasok mengubah jadwal kirim", "expected_version": versi, **isi})
    assert r.status_code == 200, r.text
    return r.json()


async def test_naik_mundur_dan_batal_mengubah_ikatan(klien, db, h, siap):
    po = await _po(db, siap, 300, "2027-01-05")
    b = await _pending(klien, h, siap["b"], siap, 200)
    a = await _pending(klien, h, siap["a"], siap, 400)
    await _sales(db, a, b)
    assert (await _ikatan(db, b), await _ikatan(db, a)) == ([(po, 200)], [(po, 100)])
    await _ubah_po(klien, h, po, expected_delivery_date="2027-04-20")
    simpan = (await db.sales_orders.find_one({"id": a["id"]}))["backorders"][0]["kedatangan"][0]
    assert (simpan["eta"], simpan["qty"]) == ("2027-04-20", 100)
    await _ubah_po(klien, h, po, items=[{"product_id": siap["pid"], "quantity": 550, "unit": "yard", "price": 1000}])
    assert (await _ikatan(db, b), await _ikatan(db, a)) == ([(po, 200)], [(po, 350)])
    r = await klien.post(f"/api/purchase-orders/{po}/cancel", headers=h, json={})
    assert r.status_code == 200, r.text
    assert (await _ikatan(db, b), await _ikatan(db, a)) == ([], [])
    assert await _lihat(klien, h, a) == (0, 0, 400) and (len(await _kabar(db, a)), len(await _kabar(db, b))) == (1, 1)


async def test_po_yang_menunggu_persetujuan_ulang_tetap_milik_pesanannya(klien, db, h, siap):
    x = await _pending(klien, h, siap["x"], siap, 400)     # lebih tua, belum ada pasokannya
    po = await _po(db, siap, 300, "2027-01-05")
    await db.sales_orders.update_one({"id": x["id"]}, {"$set": {"status": "cancelled"}})
    a = await _pending(klien, h, siap["a"], siap, 300)
    await db.sales_orders.update_one({"id": x["id"]}, {"$set": {"status": "waiting_stock"}})
    await _sales(db, a)
    await db.purchase_orders.update_one({"id": po}, {"$set": {"status": "waiting_approval", "approval_status": "pending", "version": 2,
                                                             "required_approval_role": "manager", "approval_level_current": 0,
                                                             "approval_chain": []}})
    assert await _lihat(klien, h, a) == (0, 300, 0), "PO-nya hanya menunggu persetujuan ulang, bukan batal"
    from services import alokasi_pesanan as ap
    await ap.kedatangan_berubah(await db.purchase_orders.find_one({"id": po}))
    assert await _lihat(klien, h, a) == (0, 300, 0) and await _lihat(klien, h, x) == (0, 0, 400) and not await _kabar(db, a)
    r = await klien.post(f"/api/purchase-orders/{po}/approve", headers=h, json={})
    assert r.status_code == 200, r.text
    assert (await _ikatan(db, a), await _ikatan(db, x)) == ([(po, 300)], [])


async def test_pesanan_yang_sedang_dibuka_orang_tidak_kehilangan_barangnya(klien, db, h, siap, tanpa_qc, monkeypatch):
    """Barang Februari tiba persis saat pesanan A dikunci orang: yang lebih tua tidak boleh mengambilnya."""
    from services import atomic_claim as saga
    from services.backorder_service import isi_yang_tertunda
    monkeypatch.setattr(saga, "JEDA_TUNGGU", ())
    _jan, feb, b, a = await _b_lalu_a(klien, h, db, siap, a=350.0)
    kunci = await saga.claim("sales_orders", a["id"], "so_edit", actor="Orang")
    await _tiba(klien, h, db, siap, feb, 400)
    assert await _lihat(klien, h, b) == (50, 250, 0) and await _ikatan(db, a) == [(feb, 350)]
    await saga.release("sales_orders", a["id"], kunci[saga.LOCK]["token"])
    await isi_yang_tertunda()
    assert await _lihat(klien, h, a) == (350, 0, 0) and not await _kabar(db, a)


async def test_datang_bertahap_tidak_mengabarkan_yang_masih_berjalan(klien, db, h, siap, tanpa_qc):
    """Pesan 500, terikat 300 (200 belum ada pasokannya). Datang 100, lalu 200: tidak ada janji yang gugur."""
    po = await _po(db, siap, 300, "2027-01-05")
    a = await _pending(klien, h, siap["a"], siap, 500)
    await _sales(db, a)
    await _tiba(klien, h, db, siap, po, 100)
    assert await _lihat(klien, h, a) == (100, 200, 200) and await _ikatan(db, a) == [(po, 200)]
    await _tiba(klien, h, db, siap, po, 200)
    assert await _lihat(klien, h, a) == (300, 0, 200) and await _ikatan(db, a) == [] and not await _kabar(db, a)
