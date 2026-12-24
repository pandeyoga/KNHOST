"""G1-I (X1-11) — Laporan Mutasi tingkat lot cocok dengan roll.

Dulu tiga penulis membuat baris per lot selisih walau tingkat produk dan gudang cocok: pindah kepemilikan antar-PT
(barang masuk pembeli memakai kode lot penjual), mutasi tanpa lot (penghapusan BS, opname), dan hasil perbaikan (teks
dye lot langsung menjadi kode lot roll). Angka harapan dihitung tangan di tiap uji.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, List

import pytest

from pembantu import AKTOR_UJI

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
SUMMARY = "/api/inventory/movement-report/summary"
ROWS = "/api/inventory/movement-report/rows"
CARD = "/api/inventory/stock-card"


def _t() -> str:
    return uuid.uuid4().hex[:6]


async def _produk(db) -> str:
    pid = f"prod_g1i11_{_t()}"
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": "yard",
                                  "grade": "A", "harga_pokok": 0, "status": "active"})
    return pid


async def _roll(db, pid: str, qty: float, owner: str = KSC, lot: str = "LOT 7") -> Dict[str, Any]:
    from services.roll_service import create_inbound_roll
    wid = f"wh_g1i11_{owner}"
    if not await db.warehouses.find_one({"id": wid}):
        await db.warehouses.insert_one({"id": wid, "name": f"Gudang Uji Lot {owner}", "entity_ids": [],
                                        "sharing_mode": "shared", "is_active": True})
    return await create_inbound_roll(pid, wid, owner, qty, lot=lot, unit_cost=20_000.0)


async def _per_lot(klien, h, pid: str, **lain) -> List[Dict[str, Any]]:
    r = await klien.get(SUMMARY, headers=h, params={"dari": "2026-01-01", "sampai": "2030-12-31", "product_id": pid,
                                                    "per": "lot", **lain})
    assert r.status_code == 200, r.text
    return r.json()["rows"]


def _cocok(rows: List[Dict[str, Any]]) -> Dict[str, float]:
    """{lot: saldo akhir} sesudah memastikan tidak ada selisih dan tidak ada baris tanpa lot."""
    assert all(x["selisih_buku"] == 0 and x["lot"] for x in rows), rows
    return {x["lot"]: x["saldo_akhir"] for x in rows}


async def test_U1_pindah_kepemilikan_lot_masing_masing_pt(klien, db, sesi):
    from services.roll_service import execute_ownership_transfer
    pid = await _produk(db)
    a, b = await _roll(db, pid, 48.07), await _roll(db, pid, 20)     # satu lot KSC: 68,07 yd
    assert a["lot"] == b["lot"]
    tid = f"trf_{_t()}"
    await db.warehouse_transfers.insert_one({"id": tid, "code": tid.upper(), "items": [{"product_id": pid}],
                                             "source_entity_id": KSC, "dest_entity_id": KANDA})
    await db.inventory_rolls.update_one({"id": a["id"]}, {"$set": {
        "status": "reserved", "reserved_ref": {"type": "transfer", "id": tid}}})
    t = await db.warehouse_transfers.find_one({"id": tid}, {"_id": 0})
    assert (await execute_ownership_transfer(t))["moved_qty"] == 48.07
    kini = await db.inventory_rolls.find_one({"id": a["id"]}, {"_id": 0})
    assert kini["owner_entity_id"] == KANDA and kini["lot"] != a["lot"]
    # KSC: 68,07 − 48,07 = 20 di lot KSC; Kanda: 48,07 di lot Kanda. Dulu lot Kanda −48,07 dan kode KSC +48,07.
    ksc = _cocok(await _per_lot(klien, await sesi("admin@kainnusantara.id", entitas=KSC), pid))
    kanda = _cocok(await _per_lot(klien, await sesi("admin@kainnusantara.id", entitas=KANDA), pid))
    assert ksc == {a["lot"]: 20} and kanda == {kini["lot"]: 48.07}


async def test_U2_mutasi_tanpa_lot_memakai_lot_roll(klien, db, kepala_admin):
    """Baris lama tanpa lot (penghapusan BS 30 dari 50 yd; retur +5 yd roll baru) ikut lot rollnya."""
    pid = await _produk(db)
    x, y = await _roll(db, pid, 50, lot="LOT X"), await _roll(db, pid, 5, lot="LOT Y")
    dasar = {"product_id": pid, "warehouse_id": x["warehouse_id"], "owner_entity_id": KSC, "unit": "yard",
             "timestamp": "2026-12-10T03:00:00+00:00"}
    await db.inventory_movements.insert_one({**dasar, "id": f"mov_{_t()}", "movement_type": "bs_dihapus",
                                             "direction": "out", "quantity": 30, "roll_id": x["id"]})
    await db.inventory_rolls.update_one({"id": x["id"]}, {"$set": {"length_remaining": 20}})
    await db.inventory_movements.update_one({"roll_id": y["id"]}, {"$unset": {"lot": "", "lot_id": ""}})
    rows = await _per_lot(klien, kepala_admin, pid)
    assert _cocok(rows) == {x["lot"]: 20, y["lot"]: 5}
    assert next(r for r in rows if r["lot"] == x["lot"])["keluar"] == 30
    # Saringan lot (ringkasan, rincian, kartu stok) memuat baris yang sama; lot lain tidak bocor.
    s = await _per_lot(klien, kepala_admin, pid, lot="LOT X", per="produk")
    assert [(r["saldo_akhir"], r["selisih_buku"]) for r in s] == [(20, 0)]
    p = {"dari": "2026-01-01", "sampai": "2030-12-31", "product_id": pid, "lot": "LOT X"}
    rinci = (await klien.get(ROWS, headers=kepala_admin, params=p)).json()["rows"]
    assert sorted(r["quantity"] for r in rinci) == [-30, 50] and {r["lot"] for r in rinci} == {x["lot"]}
    kartu = (await klien.get(CARD, headers=kepala_admin, params=p)).json()
    assert len(kartu["rows"]) == 2 and kartu["saldo_akhir"] == 20
    # Tingkat produk tidak berubah: 50 − 30 + 5 = 25.
    (utuh,) = await _per_lot(klien, kepala_admin, pid, per="produk")
    assert (utuh["saldo_akhir"], utuh["selisih_buku"]) == (25, 0)


async def _perbaikan(db, roll: Dict[str, Any], dye_lot: str, qty: float, **lain) -> Dict[str, Any]:
    from services import repair_order_service as rep
    ro = await rep.create({"kind": "perbaikan", "roll_ids": [roll["id"]], **lain}, AKTOR_UJI, KSC)
    await rep.send(ro["id"], AKTOR_UJI)
    await rep.receive(ro["id"], {"lines": [{"roll_id": roll["id"], "qty_out": qty, "grade": "A", "dye_lot": dye_lot}]},
                      AKTOR_UJI)
    return await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})


async def test_U3_hasil_perbaikan_lot_sungguhan(klien, db, kepala_admin):
    pid = await _produk(db)
    r = await _roll(db, pid, 50, lot="LOT 7")
    kini = await _perbaikan(db, r, "Biru 03", 48)          # susut 2 yd
    lot = await db.inventory_lots.find_one({"id": kini["lot_id"]}, {"_id": 0})
    assert lot["lot_number"] == kini["lot"] != r["lot"] and lot["dye_lot"] == kini["dye_lot"] == "Biru 03"
    assert lot["parent_lot_ids"] == [r["lot_id"]] and lot["qty_remaining"] == 48
    # Lot lama 50 − 2 susut − 48 pindah = 0; lot hasil 48. Dulu lot lama tetap 48 dan "Biru 03" −48.
    assert _cocok(await _per_lot(klien, kepala_admin, pid)) == {r["lot"]: 0, kini["lot"]: 48}
    (utuh,) = await _per_lot(klien, kepala_admin, pid, per="produk")
    assert (utuh["saldo_akhir"], utuh["keluar"], utuh["selisih_buku"]) == (48, 2, 0)


async def test_U4_perbaikan_tanpa_ganti_lot(klien, db, kepala_admin):
    pid = await _produk(db)
    for dye in ("", "LOT 7"):      # dikosongkan, atau diisi dye lot yang sama
        r = await _roll(db, pid, 10, lot="LOT 7")
        kini = await _perbaikan(db, r, dye, 10)
        assert (kini["lot"], kini["lot_id"], kini["dye_lot"]) == (r["lot"], r["lot_id"], "LOT 7")
    assert _cocok(await _per_lot(klien, kepala_admin, pid)) == {r["lot"]: 20}


async def test_U5_celup_ulang_sku_lain_lot_produk_tujuan(db):
    pid, tujuan = await _produk(db), await _produk(db)
    r = await _roll(db, pid, 30)
    await _perbaikan(db, r, "", 28, kind="celup_ulang", target_product_id=tujuan)
    anak = await db.inventory_rolls.find_one({"parent_roll_id": r["id"]}, {"_id": 0})
    lot = await db.inventory_lots.find_one({"id": anak["lot_id"]}, {"_id": 0})
    assert (lot["product_id"], lot["lot_number"], lot["parent_lot_ids"]) == (tujuan, anak["lot"], [r["lot_id"]])


async def test_U5b_celup_ulang_sku_lain_cocok_di_kedua_barang(klien, db, kepala_admin):
    """30 yd dicelup ulang jadi barang lain, hasil 28 (susut 2). Barang asal: 30 − 2 susut − 28 berubah = 0; barang
    tujuan: +28. Dulu tidak ada mutasinya: barang asal selisih +28, barang tujuan −28."""
    pid, tujuan = await _produk(db), await _produk(db)
    r = await _roll(db, pid, 30)
    await _perbaikan(db, r, "", 28, kind="celup_ulang", target_product_id=tujuan)
    anak = await db.inventory_rolls.find_one({"parent_roll_id": r["id"]}, {"_id": 0})
    mutasi = {m["movement_type"]: m async for m in db.inventory_movements.find(
        {"roll_id": {"$in": [r["id"], anak["id"]]}, "movement_type": {"$regex": "^repair_"}}, {"_id": 0})}
    assert {k: (m["product_id"], m["quantity"], m["lot"]) for k, m in mutasi.items()} == {
        "repair_send": (pid, 30, r["lot"]), "repair_loss": (pid, 2, r["lot"]),
        "repair_ganti_keluar": (pid, 28, r["lot"]), "repair_ganti_masuk": (tujuan, 28, anak["lot"])}
    for produk, masuk, keluar, sisa, lot in ((pid, 30, 30, 0, r["lot"]), (tujuan, 28, 0, 28, anak["lot"])):
        (utuh,) = await _per_lot(klien, kepala_admin, produk, per="produk")
        assert (utuh["masuk"], utuh["keluar"], utuh["saldo_akhir"], utuh["selisih_buku"]) == (masuk, keluar, sisa, 0)
        assert _cocok(await _per_lot(klien, kepala_admin, produk)) == {lot: sisa}
    # Susutnya terlihat sebagai susut, bukan tercampur dengan perubahan barang.
    p = {"dari": "2026-01-01", "sampai": "2030-12-31", "product_id": pid, "arah": "keluar"}
    rinci = (await klien.get(ROWS, headers=kepala_admin, params=p)).json()["rows"]
    assert sorted((x["label"], x["quantity"]) for x in rinci) == [
        ("Celup Ulang Jadi Barang Lain", -28), ("Susut Perbaikan", -2)], rinci


async def test_U5c_celup_ulang_sku_lain_habis_seluruhnya(klien, db, kepala_admin):
    pid, tujuan = await _produk(db), await _produk(db)
    r = await _roll(db, pid, 30)
    await _perbaikan(db, r, "", 0, kind="celup_ulang", target_product_id=tujuan)
    (utuh,) = await _per_lot(klien, kepala_admin, pid, per="produk")
    assert (utuh["keluar"], utuh["saldo_akhir"], utuh["selisih_buku"]) == (30, 0, 0)
    assert not await db.inventory_movements.find_one({"product_id": tujuan})


async def test_U6_opname_menyebut_lot(db):
    from services import stock_count_roll_service as rcs
    r = await _roll(db, await _produk(db), 40)
    s = {"id": f"cc_{_t()}", "warehouse_id": r["warehouse_id"], "name": "Opname lot"}
    await db.cycle_count_sessions.insert_one(dict(s))
    out = await rcs.write_off_missing(s, {"roll_id": r["id"], "bin_id": r.get("bin_id"), "qty": 40.0}, "uji")
    assert out["status"] == "applied", out
    m = await db.inventory_movements.find_one({"roll_id": r["id"], "movement_type": "cycle_count_write_off"}, {"_id": 0})
    assert (m["lot"], m["lot_id"]) == (r["lot"], r["lot_id"])
