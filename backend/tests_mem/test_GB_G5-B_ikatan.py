"""G5-B putaran 2 — barang yang akan datang tidak dijanjikan dua kali.

Pesanan boleh tanpa barang (Pending), jadi tidak ditolak. Bagian yang bisa ditutup kedatangan diikat ke dokumennya saat
pesanan disimpan; sisanya Pending "belum ada pasokan".

Hitungan tangan (stok 0, PO 400 yard):
  pesan 600            → 400 dari kedatangan, 200 belum ada pasokannya;
  dua orang pesan 400  → yang pertama terikat 400, yang kedua 0 (400 belum ada pasokannya);
  A 100 + B 300        → penuh; A naik ke 300: A tetap 100 dari kedatangan, B tetap 300.

    python -m pytest "backend/tests_mem/test_GB_G5-B_ikatan.py" -n 0 -q
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List

import pytest

from core_utils import now_iso
from pembantu_bsk import uid
from test_GB_G1D_lot import KSC, _kain, _masuk, _pesan, _so, _toko

pytestmark = pytest.mark.anyio
PELAKU = {"id": "u", "name": "Uji", "role": "admin"}


@pytest.fixture
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


async def _po(db, pid: str, qty: float, eta: str = "2027-01-10", **lain) -> str:
    po = uid("po")
    await db.purchase_orders.insert_one({
        "id": po, "po_number": f"PO-{po[-4:]}", "status": "pending", "entity_id": KSC, "warehouse_id": "",
        "expected_delivery_date": eta, "created_at": now_iso(),
        "items": [{"product_id": pid, "quantity": qty, "received_qty": 0, "unit": "yard", "quantity_base": qty}], **lain})
    return po


async def _pending(klien, h, cus, pid, qty) -> Dict[str, Any]:
    r = await _pesan(klien, h, cus, pid, qty, allow_backorder=True)
    assert r.status_code == 200, r.text
    return r.json()


def _bagi(isi: Dict[str, Any]) -> tuple:
    p = isi["pasokan"][0]
    return p["kurang"], p["dari_kedatangan"], p["belum_ada_pasokan"]


async def _rincian(klien, h, so: Dict[str, Any]) -> tuple:
    r = await klien.get(f"/api/sales-orders/{so['id']}", headers=h)
    assert r.status_code == 200, r.text
    return _bagi(r.json())


async def _bebas(pid: str) -> float:
    from services import pasokan_bebas as pb
    return round(sum(r["qty_bebas"] for r in await pb.baris([pid])), 2)


@pytest.fixture
async def siap(db, aplikasi):
    return {"pid": await _kain(db), "cus": await _toko(db, "allow_mixed"), "lain": await _toko(db, "allow_mixed")}


async def test_lebih_dari_yang_bebas_dipecah_bukan_ditolak(klien, db, h, siap):
    po = await _po(db, siap["pid"], 400)
    so = await _pending(klien, h, siap["cus"], siap["pid"], 600)
    assert _bagi(so) == (600, 400, 200) and so["status"] == "waiting_stock"
    assert [(k["source"], k["eta"], k["qty"]) for k in so["pasokan"][0]["kedatangan"]] == [("po", "2027-01-10", 400)]
    simpan = (await db.sales_orders.find_one({"id": so["id"]}))["backorders"][0]
    assert [(k["doc_id"], k["qty"]) for k in simpan["kedatangan"]] == [(po, 400)] and simpan["backorder_qty"] == 600
    assert await _rincian(klien, h, so) == (600, 400, 200) and await _bebas(siap["pid"]) == 0


async def test_pemesan_kedua_diberi_tahu_tidak_ada_yang_bebas(klien, db, h, siap):
    await _po(db, siap["pid"], 400)
    satu = await _pending(klien, h, siap["cus"], siap["pid"], 400)
    dua = await _pending(klien, h, siap["lain"], siap["pid"], 400)
    assert (_bagi(satu), _bagi(dua)) == ((400, 400, 0), (400, 0, 400))
    assert await _rincian(klien, h, dua) == (400, 0, 400)


async def test_dua_orang_bersamaan_tidak_menjanjikan_barang_yang_sama(klien, db, h, siap):
    await _po(db, siap["pid"], 400)
    hasil: List[Dict[str, Any]] = await asyncio.gather(*[
        _pending(klien, h, c, siap["pid"], n) for c, n in ((siap["cus"], 400), (siap["lain"], 400), (siap["cus"], 150))])
    assert sum(_bagi(x)[1] for x in hasil) == 400
    for x in hasil:                      # yang dikatakan saat menyimpan tetap berlaku sesudah semuanya tersimpan
        assert await _rincian(klien, h, x) == _bagi(x)


async def test_yang_sudah_terikat_tidak_direbut_pesanan_yang_lebih_tua(klien, db, h, siap):
    from services import so_override_service as ov
    await _po(db, siap["pid"], 400)
    a = await _pending(klien, h, siap["cus"], siap["pid"], 100)
    b = await _pending(klien, h, siap["lain"], siap["pid"], 300)
    await ov.apply(a["id"], {"lines": [{"product_id": siap["pid"], "quantity": 300}], "note": "toko menambah pesanan"}, PELAKU)
    assert await _rincian(klien, h, a) == (300, 100, 200) and await _rincian(klien, h, b) == (300, 300, 0)


async def test_batal_dan_pengurangan_melepas_ikatan_tanpa_hidup_lagi(klien, db, h, siap):
    from services import so_override_service as ov
    await _po(db, siap["pid"], 400)

    async def ubah(so, n):
        await ov.apply(so["id"], {"lines": [{"product_id": siap["pid"], "quantity": n}], "note": "toko mengubah pesanan"}, PELAKU)
    a = await _pending(klien, h, siap["cus"], siap["pid"], 400)
    await ubah(a, 100)
    assert await _bebas(siap["pid"]) == 300
    b = await _pending(klien, h, siap["lain"], siap["pid"], 300)
    await ubah(a, 400)                    # 300 yang tadi dilepas sudah milik B
    assert await _rincian(klien, h, a) == (400, 100, 300) and await _rincian(klien, h, b) == (300, 300, 0)
    r = await klien.post(f"/api/sales-orders/{b['id']}/cancel", headers=h, json={"reason": "toko batal memesan"})
    assert r.status_code == 200, r.text
    assert await _rincian(klien, h, a) == (400, 400, 0), "yang dilepas B melayani antrean A"


async def test_barang_tiba_untuk_pesanan_yang_dijanjikan(klien, db, h, siap):
    """A (lebih tua) dijanjikan PO Februari, B dijanjikan PO Januari yang dibuat belakangan. Barang Januari tiba → untuk B;
    sisanya baru untuk A."""
    from services.backorder_service import auto_fulfill_backorders
    pid = siap["pid"]
    feb = await _po(db, pid, 400, "2027-02-10")
    a = await _pending(klien, h, siap["cus"], pid, 400)
    jan = await _po(db, pid, 400, "2027-01-05")
    b = await _pending(klien, h, siap["lain"], pid, 300)
    assert (a["pasokan"][0]["kedatangan"][0]["doc_id"], b["pasokan"][0]["kedatangan"][0]["doc_id"]) == (feb, jan)
    await db.purchase_orders.update_one({"id": jan}, {"$set": {"status": "completed", "items.0.received_qty": 400}})
    await db.inventory_rolls.update_one({"id": (await _masuk(db, pid, "J", 400))["id"]}, {"$set": {"po_id": jan}})
    await auto_fulfill_backorders(pid, KSC)
    so = {x: await db.sales_orders.find_one({"id": y["id"]}) for x, y in (("a", a), ("b", b))}
    assert (so["b"]["items"][0]["reserved_qty"], so["a"]["items"][0]["reserved_qty"]) == (300, 100)
    assert await _rincian(klien, h, a) == (300, 300, 0) and await _bebas(pid) == 100


async def test_po_batal_menjadi_belum_ada_pasokan(klien, db, h, siap):
    po = await _po(db, siap["pid"], 400)
    a = await _pending(klien, h, siap["cus"], siap["pid"], 400)
    await db.purchase_orders.update_one({"id": po}, {"$set": {"status": "cancelled"}})
    assert await _rincian(klien, h, a) == (400, 0, 400)
    await _po(db, siap["pid"], 250, "2027-03-01")
    assert await _rincian(klien, h, a) == (400, 250, 150), "pasokan baru melayani antrean yang menunggu"


async def test_papan_kekurangan_memakai_ikatan_yang_sama(klien, db, h, siap):
    """Papan kekurangan (dasar keputusan beli) menyebut kurang yang sama dengan rincian pesanan."""
    from services.stock_bucket_service import pending_so_board
    pid = siap["pid"]
    await _po(db, pid, 400, "2027-02-10")
    a = await _pending(klien, h, siap["cus"], pid, 600)
    b = await _pending(klien, h, siap["lain"], pid, 50)
    await db.sales_orders.update_one({"id": b["id"]}, {"$set": {"created_at": "2020-01-01T00:00:00+00:00"}})
    papan = {r["order_id"]: r for r in await pending_so_board({"entity_id": KSC}) if r["product_id"] == pid}
    assert [(papan[x["id"]]["covered_qty"], papan[x["id"]]["uncovered_qty"]) for x in (a, b)] == [(400, 200), (0, 50)]


async def _pratinjau(klien, h, siap, qty) -> Dict[str, Any]:
    r = await klien.post("/api/sales-orders/preview-allocation", headers=h, json={
        "entity_id": KSC, "customer_id": siap["cus"]["id"], "items": [{"product_id": siap["pid"], "quantity": qty, "unit": "yard"}]})
    assert r.status_code == 200, r.text
    return r.json()["lines"][0]


async def test_pratinjau_memakai_yang_masih_bebas(klien, db, h, siap):
    await _po(db, siap["pid"], 400, "2027-12-01")
    p = await _pratinjau(klien, h, siap, 600)
    assert (p["breakdown"]["from_incoming"], p["breakdown"]["backorder"], p["own_incoming"]) == (400, 200, 400)
    await _pending(klien, h, siap["cus"], siap["pid"], 400)
    p = await _pratinjau(klien, h, siap, 100)
    assert (p["breakdown"]["from_incoming"], p["breakdown"]["backorder"], p["own_incoming"]) == (0, 100, 0)
    assert p["primary_mode"] == "backorder" and "terpenuhi" not in p["explanation"]


def test_roll_yang_menunggu_persetujuan_toko_tidak_disebut_belum_ada_pasokannya():
    import asyncio
    from services.pasokan_bebas import pasokan_pesanan
    pesanan = {"id": "so_x", "status": "waiting_stock", "items": [{"product_id": "p", "product_name": "Kain", "base_unit": "yard"}],
               "backorders": [{"product_id": "p", "backorder_qty": 200.0, "status": "waiting_stock", "lot_hold": {"qty": 150.0, "lots": []}}]}
    [p] = asyncio.run(pasokan_pesanan(pesanan, rows=[]))
    assert (p["kurang"], p["dari_kedatangan"], p["ditahan_lot"], p["belum_ada_pasokan"]) == (200.0, 0, 150.0, 50.0)
