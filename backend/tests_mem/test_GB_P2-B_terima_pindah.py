"""P2-B butir 3 — pindah gudang yang diterima per roll: rollnya, saldonya, mutasinya, alokasi pesanannya, dan tugas ambilnya ikut
semua, juga bila dua petugas menerima bersamaan atau servernya mati di tengah.

    python -m pytest "backend/tests_mem/test_GB_P2-B_terima_pindah.py" -n 0 -q
"""
from __future__ import annotations

import asyncio
import importlib
import uuid

import pytest

from core_utils import now_iso

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
_ps = importlib.import_module("tests_mem.test_GB_G7-T2_pesanan_stok")
mesin, mesin_mati = _g7t.mesin, _g7t.mesin_mati
pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _pindah(db, *, pesanan=True, roll=2, status="confirmed"):
    """Roll 50 m berjalan dari gudang J ke L. `pesanan`: dipegang satu pesanan 50 m × (roll + 1); satu rollnya tetap di J."""
    t = uuid.uuid4().hex[:8]
    c = {"pid": f"prd_{t}", "J": f"wj_{t}", "L": f"wl_{t}", "t": f"trf_{t}", "so": f"so_{t}" if pesanan else "", "rolls": []}
    await _ps._produk(db, c["pid"])
    await _ps._gudang(db, c["J"], c["L"])
    ref = {"reserved_ref": {"type": "sales_order", "id": c["so"]}} if pesanan else {}
    ids = await _ps._rolls(db, c["pid"], c["J"], (50.0,) * (roll + 1), status=("committed" if status == "confirmed" else "reserved") if pesanan else "available", **ref)
    c["rolls"] = ids[:roll]
    await db.inventory_rolls.update_many({"id": {"$in": c["rolls"]}}, {"$set": {
        "status": "in_transit_transfer", "transfer_ref": {"type": "wh_transfer", "id": c["t"], "so_id": c["so"]},
        "transfer_prior_status": ("committed" if status == "confirmed" else "reserved") if pesanan else "available",
        **({} if pesanan else {"reserved_ref": {"type": "wh_transfer", "id": c["t"]}, "transfer_ref": None})}})
    await db.warehouse_transfers.insert_one({
        "id": c["t"], "code": f"TRF/{t}", "transfer_kind": "warehouse", "status": "dispatched", "owner_entity_id": KSC, "entity_id": KSC,
        "source_warehouse_id": c["J"], "dest_warehouse_id": c["L"], "sales_order_id": c["so"], "created_at": now_iso(),
        "items": [{"product_id": c["pid"], "qty": 50 * roll, "unit": "yard", "rolls": [{"roll_id": r, "roll_no": r.upper(), "length": 50.0} for r in c["rolls"]]}]})
    if pesanan:
        q = 50 * (roll + 1)
        await db.sales_orders.insert_one({
            "id": c["so"], "number": f"SO/{t}", "entity_id": KSC, "customer_id": "cus_x", "customer_name": "Toko", "status": status,
            "items": [{"product_id": c["pid"], "quantity": q, "unit": "yard", "base_quantity": q, "base_unit": "yard"}], "backorders": [],
            "allocations": [{"id": f"al_{t}", "product_id": c["pid"], "warehouse_id": c["J"], "quantity": q, "owner_entity_id": KSC,
                             "rolls": [{"roll_id": r, "length": 50.0, "roll_no": r.upper()} for r in ids]}], "created_at": now_iso()})
        if status == "confirmed":
            from services.fulfillment_status import create_outbound_tasks_for_order
            await create_outbound_tasks_for_order(c["so"], "uji")
    from services.roll_service import rebuild_balance
    await rebuild_balance(c["pid"], c["J"], KSC)
    return c


async def _lihat(db, c):
    def g(w):
        return "J" if w == c["J"] else "L"
    so = await db.sales_orders.find_one({"id": c["so"]}) or {}
    t = await db.warehouse_transfers.find_one({"id": c["t"]})
    return (t["status"], len(t.get("receipt_events") or []), len(t.get("exceptions") or []),
            sorted([(g(r["warehouse_id"]), r["status"], bool(r.get("reserved_ref")), bool(r.get("transfer_ref"))) async for r in db.inventory_rolls.find({"product_id": c["pid"]})]),
            sorted([(g(b["warehouse_id"]), b.get("available_qty") or 0, b.get("committed_qty") or 0, b.get("reserved_qty") or 0, b.get("on_hand_qty") or 0)
                    async for b in db.inventory_balances.find({"product_id": c["pid"]})]),
            sorted([(m["movement_type"], g(m["warehouse_id"]), m["quantity"]) async for m in db.inventory_movements.find({"product_id": c["pid"], "movement_type": "transfer_in"})]),
            sorted([(g(a["warehouse_id"]), a["quantity"], len(a["rolls"])) for a in so.get("allocations") or []]),
            sorted([(g(x["warehouse_id"]), x["quantity"], x["status"]) async for x in db.wms_tasks.find({"order_id": c["so"] or "-", "status": {"$ne": "cancelled"}})]),
            sorted([a["id"] for a in so.get("allocations") or []]) == sorted([x["allocation_id"] async for x in db.wms_tasks.find(
                {"order_id": c["so"] or "-", "status": {"$ne": "cancelled"}})]))


def _isi(*roll, **lain):
    return {"lines": [{"roll_id": r, "outcome": "received", **lain} for r in roll], "rule_exception_reason": ""}


@pytest.mark.parametrize("isi", ["pesanan", "pesanan_semua", "bebas", "rusak"])
async def test_terima_mati_di_tengah(klien, kepala_admin, db, mesin, isi):
    """Dibiarkan sampai diteruskan penyapu, lalu ditekan lagi: hasilnya sama dengan yang tidak pernah mati."""
    def aksi(c):
        lain = {"outcome": "damaged", "note": "Kena air hujan"} if isi == "rusak" else {}
        return f"/api/transfers/{c['t']}/receive", _isi(*c["rolls"][:1 if isi == "pesanan" else 2], **lain)

    async def lihat(c):
        a = await _lihat(db, c)
        return (a[0], a[1] >= 1, *a[2:])   # menekan lagi tercatat sebagai kejadian tersendiri

    async def siapkan():
        return await _pindah(db, pesanan=isi.startswith("pesanan"), roll=3 if isi != "pesanan" else 2)   # sisa satu roll: masih bisa ditekan
    await _g7t._tiap_titik(db, klien, kepala_admin, mesin, siapkan, aksi, lihat)


@pytest.mark.parametrize("status", ["confirmed", "approved"])
async def test_dua_petugas_menerima_pesanan_yang_sama(klien, kepala_admin, db, status):
    c = await _pindah(db, roll=6, status=status)
    r = await asyncio.gather(*(klien.post(f"/api/transfers/{c['t']}/receive", headers=kepala_admin, json=_isi(x)) for x in c["rolls"]))
    assert {x.status_code for x in r} == {200}, [x.text[:200] for x in r]
    a = await _lihat(db, c)
    assert a[0] == "completed" and a[1] == 6 and a[5] == [("transfer_in", "L", 50.0)] * 6, a
    assert a[6] == [("J", 50.0, 1), ("L", 300.0, 6)], a[6]
    assert a[7] == ([("J", 50.0, "created"), ("L", 300.0, "created")] if status == "confirmed" else []), a[7]


async def test_tekan_lagi_melengkapi_yang_kurang(klien, kepala_admin, db, mesin_mati):
    """Penerimaan lama yang terputus sesudah rollnya pindah: menekan Terima lagi melengkapi mutasi, saldo, alokasi, dan tugasnya."""
    c = await _pindah(db)
    r = c["rolls"][0]
    await db.inventory_rolls.update_one({"id": r}, {"$set": {"status": "committed", "warehouse_id": c["L"], "transfer_ref": None, "last_transfer": {
        "ref_id": c["t"], "from_warehouse_id": c["J"], "outcome": "received", "date": now_iso()}}})
    x = await klien.post(f"/api/transfers/{c['t']}/receive", headers=kepala_admin, json=_isi(r))
    assert x.status_code == 200 and x.json()["results"][0]["result"] == "already", x.text
    a = await _lihat(db, c)
    assert (a[4], a[5], a[6], a[7]) == ([("J", 0, 50.0, 0, 50.0), ("L", 0, 50.0, 0, 50.0)], [("transfer_in", "L", 50.0)],
                                        [("J", 100.0, 2), ("L", 50.0, 1)], [("J", 100.0, "created"), ("L", 50.0, "created")]), a


async def test_dua_baris_barang_sama_tidak_tercampur(klien, kepala_admin, db):
    """Barang yang ada di dua baris pesanan (P1-G) atau dua kiriman (G4-A): bagian yang pindah tetap milik barisnya sendiri."""
    c = await _pindah(db, status="approved")
    a = (await db.sales_orders.find_one({"id": c["so"]}))["allocations"][0]
    await db.sales_orders.update_one({"id": c["so"]}, {"$set": {"allocations": [
        {**a, "id": f"{a['id']}_{i}", "line_id": f"b{i}", "quantity": 50, "rolls": [a["rolls"][i]]} for i in range(3)]}})
    x = await klien.post(f"/api/transfers/{c['t']}/receive", headers=kepala_admin, json=_isi(*c["rolls"]))
    assert x.status_code == 200, x.text
    al = (await db.sales_orders.find_one({"id": c["so"]}))["allocations"]
    assert sorted((y["line_id"], y["warehouse_id"] == c["L"], y["quantity"]) for y in al) == [("b0", True, 50.0), ("b1", True, 50.0), ("b2", False, 50.0)], al


async def test_kembali_ke_asal_dilengkapi_saat_ditekan_lagi(klien, kepala_admin, db):
    """Pengecualian "roll hilang" yang dikembalikan ke gudang asal: rollnya sudah kembali tetapi mutasi dan catatannya belum."""
    c = await _pindah(db, pesanan=False)
    r = c["rolls"][0]
    x = await klien.post(f"/api/transfers/{c['t']}/exceptions", headers=kepala_admin, json={"kind": "missing", "roll_id": r, "reason": "Tidak ada di truk"})
    assert x.status_code == 200, x.text
    exc = x.json()["exception"]["id"]
    await db.inventory_rolls.update_one({"id": r}, {"$set": {"status": "available", "transfer_ref": None, "returned_from_transfer": {
        "ref_id": c["t"], "at": now_iso(), "reason": "Ditemukan"}}})
    x = await klien.post(f"/api/transfers/{c['t']}/exceptions/{exc}/resolve", headers=kepala_admin, json={"action": "return_to_source", "reason": "Ditemukan di gudang asal"})
    assert x.status_code == 200, x.text
    t = await db.warehouse_transfers.find_one({"id": c["t"]})
    assert [e["status"] for e in t["exceptions"]] == ["resolved"]
    assert await db.inventory_movements.count_documents({"roll_id": r, "movement_type": "transfer_cancelled"}) == 1
    assert (await _lihat(db, c))[4] == [("J", 100.0, 0, 0, 100.0)]


async def test_gudang_asal_sudah_mulai_mengambil_sisanya(klien, kepala_admin, db):
    """Satu dari dua roll pesanan pindah gudang selagi yang lain mulai diambil: tugas asal menjadi 50 (bukan 100 yang tidak akan pernah
    terpenuhi), barang yang pindah punya tugas sendiri di gudang tujuan."""
    c = await _pindah(db, roll=1)
    t = await db.wms_tasks.find_one({"order_id": c["so"]})
    await db.sales_orders.update_one({"id": c["so"]}, {"$set": {"status": "partially_picked"}})
    await db.wms_tasks.update_one({"id": t["id"]}, {"$set": {"status": "picking", "picked_qty": 50.0}})
    x = await klien.post(f"/api/transfers/{c['t']}/receive", headers=kepala_admin, json=_isi(c["rolls"][0]))
    assert x.status_code == 200, x.text
    a = await _lihat(db, c)
    assert a[7] == [("J", 50.0, "packing"), ("L", 50.0, "created")], a   # PP-27 — 50 dari 50 sudah diambil, jadi tugas asalnya selesai diambil
    assert (await db.sales_orders.find_one({"id": c["so"]}))["fulfillment"]["total_qty"] == 100
