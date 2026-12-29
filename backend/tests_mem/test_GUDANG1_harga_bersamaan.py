"""GUDANG-1 (tinjauan butir 2) — harga pokok diisi tepat di sela orang lain membaca roll dan menulis panjangnya: stok = buku.

`sela` menyisipkan pengisian harga yang sesungguhnya tepat sebelum tulisan pertama yang mengubah panjang (atau status keluar) rollnya.
Uji yang sama dengan dua orang sungguhan ada di `tests/test_bp_GUDANG1_mongo.py`."""
from __future__ import annotations

from typing import Any, Dict

import mongomock_motor
import pytest

from pembantu_bsk import uid
from test_GUDANG1_harga_pokok import _kain, _kosong, _pt, _rekon

pytestmark = pytest.mark.anyio
AKTOR = {"id": "u1", "name": "Uji", "role": "admin"}
HARGA = 10_000


@pytest.fixture
def sela(monkeypatch):
    """`sela(kerja)`: jalankan `kerja` sekali, tepat sebelum tulisan yang mengubah panjang/status roll."""
    s: Dict[str, Any] = {"kerja": None, "n": 0}
    for nama in ("update_one", "update_many", "find_one_and_update"):      # PP-03 — roll satu truk keluar dalam satu tulisan
        asli = getattr(mongomock_motor.AsyncMongoMockCollection, nama)

        async def bungkus(self, flt, upd, *a, _asli=asli, **kw):
            if s["kerja"] and self.name == "inventory_rolls" and any(k in str(upd) for k in ("length_remaining", "in_transit_sales")):
                kerja, s["kerja"] = s["kerja"], None
                s["n"] += 1
                await kerja()
            return await _asli(self, flt, upd, *a, **kw)
        monkeypatch.setattr(mongomock_motor.AsyncMongoMockCollection, nama, bungkus)

    def pasang(kerja):
        s.update(kerja=kerja, n=0)
        return s
    return pasang


async def _isi_langsung(ent: str, pid: str, harga: float = HARGA) -> Dict[str, Any]:
    from services import harga_pokok_roll as hpr
    return await hpr.isi(ent, [{"product_ids": [pid], "satuan": "yard", "nama": "Kain uji", "harga": harga}], dilihat_pada="", kunci=uid("k"), actor=AKTOR)


async def _siap(db, **isi):
    ent = await _pt()
    pid = await _kain(db)
    wid = uid("wh")
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Uji", "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True, "zones": []})
    rid, = await _kosong(db, ent, pid, 1, sisa=100, warehouse_id=wid, **isi)
    return ent, pid, wid, rid


async def _baca(db, rid):
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _potong(db, ent, pid, wid, rid):
    from services import roll_service as rs
    so = uid("so")
    await db.sales_orders.insert_one({"id": so, "number": so, "entity_id": ent, "status": "confirmed", "items": []})
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"length_reserved": 30.0, "length_reservations": [
        {"id": f"rsv_{rid}", "qty": 30.0, "ref": {"type": "sales_order", "id": so}, "status": "reserved"}]}})
    return lambda: rs.confirm_cut(rid, f"rsv_{rid}", 28, waste=2, waste_reason="ujung kotor sekali", actor="Uji")


async def _pesanan(db, ent, pid, wid, rid):
    from services import roll_service as rs
    roll = await _baca(db, rid)
    return lambda: rs._split_roll(roll, 30, uid("so"))


async def _transfer(db, ent, pid, wid, rid):
    from services import roll_service as rs
    return lambda: rs.reserve_rolls_for_transfer(pid, ent, 30, uid("trf"))


async def _pilih(db, ent, pid, wid, rid):
    from services import roll_service as rs
    return lambda: rs.reserve_specific_rolls([{"roll_id": rid, "take_qty": 30}], {"type": "manual_issue", "id": uid("bkm"), "number": "BKM"})


async def _ember(db, ent, pid, wid, rid):
    from services import stock_bucket_service as sb
    return lambda: sb.move_rolls_by_qty(pid, wid, ent, 30, "available", "hold", {"type": "hold", "id": uid("hold")})


async def _keluar_ember(db, ent, pid, wid, rid):
    from services import stock_bucket_service as sb
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"status": "hold", "bucket_ref": {"type": "hold", "id": "h1"}}})
    return lambda: sb.split_off_from_ref("h1", rid, 30)


async def _koreksi(db, ent, pid, wid, rid, qty=60):
    from services import roll_correction_service as rc
    exp = rc.harapan(await _baca(db, rid))
    return lambda: rc.correct_roll(rid, changes={"qty": qty}, reason="diukur ulang", expected=exp, actor=AKTOR, source="erp")


async def _koreksi_habis(db, ent, pid, wid, rid):
    return await _koreksi(db, ent, pid, wid, rid, qty=0)


async def _opname(db, ent, pid, wid, rid):
    from services import stock_count_service as scs
    ses, item = {"id": uid("ccs"), "name": "Uji", "warehouse_id": wid}, {"id": "i1", "product_id": pid, "owner_entity_id": ent, "sku": "X"}
    await db.cycle_count_sessions.insert_one({**ses, "items": [item]})
    return lambda: scs.apply_line(ses, item, -20, "Uji")


async def _opname_roll(db, ent, pid, wid, rid):
    from services import stock_count_roll_service as rcs
    ses = {"id": uid("ccs"), "name": "Uji", "warehouse_id": wid}
    await db.cycle_count_sessions.insert_one(dict(ses))
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"bin_id": "b1"}})

    async def kerja():
        e = {"roll_id": rid, "bin_id": "b1", "qty": 100.0}
        h = await rcs.write_off_missing(ses, e, "Uji")
        if h["status"] == "recount":     # tidak ada yang tertulis; orangnya menghitung lagi
            await db.cycle_count_sessions.update_one({"id": ses["id"]}, {"$unset": {rcs.OPS: ""}})
            h = await rcs.write_off_missing(ses, e, "Uji")
        assert h["status"] == "applied", h
    return kerja


async def _mdq(db, ent, pid, wid, rid):
    from services import mdq_cut_service as mcs
    iid = uid("ins")
    await db.inspections.insert_one({"id": iid, "kind": "po_receipt", "status": "in_progress", "number": iid, "entity_id": ent, "lines": [{"id": "l1", "roll_id": rid}]})
    return lambda: mcs.cut(iid, "l1", cut_yard=2, actor=AKTOR)


async def _sample(db, ent, pid, wid, rid):
    from services import rnd_sample_service as rnd
    sid = uid("smp")
    await db[rnd.COLL].insert_one({"id": sid, "number": sid, "entity_id": ent, "status": "in_progress", "rounds": [], "material_issues": [], "sample_types": []})
    nama = next(n for n in ("issue_material", "add_material_issue", "issue_roll", "material_issue") if hasattr(rnd, n))
    return lambda: getattr(rnd, nama)(sid, {"roll_id": rid, "qty": 5}, "Uji")


@pytest.mark.parametrize("cara", [_potong, _pesanan, _transfer, _pilih, _ember, _keluar_ember, _koreksi, _koreksi_habis, _opname, _opname_roll, _mdq, _sample],
                         ids=lambda f: f.__name__.strip("_"))
async def test_harga_diisi_di_sela(db, sela, cara):
    ent, pid, wid, rid = await _siap(db)
    kerja = await cara(db, ent, pid, wid, rid)
    s = sela(lambda: _isi_langsung(ent, pid))
    await kerja()
    assert s["n"] == 1, "pengisian harganya tidak jatuh di sela"
    rolls = await db.inventory_rolls.find({"product_id": pid}).to_list(None)
    assert abs((await _rekon(ent))["difference"]) < 1, [(r["length_remaining"], r["unit_cost"], r["status"]) for r in rolls]
    assert {r["unit_cost"] for r in rolls} == {HARGA}    # potongannya ikut berharga


async def test_potong_mdq_roll_tanpa_kolom_harga_tetap_tercatat(db):
    """Roll lama yang tidak punya kolom harga sama sekali: potongannya tercatat sekali, bukan ditolak sesudah panjangnya berkurang."""
    ent, pid, wid, rid = await _siap(db)
    await db.inventory_rolls.update_one({"id": rid}, {"$unset": {"unit_cost": "", "base_unit_cost": ""}})
    kerja = await _mdq(db, ent, pid, wid, rid)
    h = await kerja()
    assert h["status"] == "posted" and h["value"] == 0
    assert (await _baca(db, rid))["length_remaining"] == 98
    assert [m["quantity"] async for m in db.inventory_movements.find({"roll_id": rid, "movement_type": "mdq_cut"})] == [-2]
    assert (await kerja())["replayed"] and (await _baca(db, rid))["length_remaining"] == 98


async def test_kirim_dan_produksi_memakai_harga_terbaru(db, sela):
    """Yang keluar dinilai dengan harga saat rollnya keluar, atau tidak keluar sama sekali."""
    from fastapi import HTTPException
    from services import production_service as prod, roll_service as rs
    ent, pid, wid, rid = await _siap(db)
    s = sela(lambda: _isi_langsung(ent, pid))
    qty, nilai, _ = await prod._consume_material(pid, wid, ent, 40, uid("wo"), uid("op"))
    assert (s["n"], qty, nilai) == (1, 40, 40 * HARGA)
    ent, pid, wid, rid = await _siap(db, status="picked", reserved_ref={"type": "sales_order", "id": "so_uji_kirim"})
    s = sela(lambda: _isi_langsung(ent, pid))
    try:
        h = await rs.ship_order_rolls("so_uji_kirim", pid, wid, 100)
    except HTTPException as exc:
        assert exc.status_code == 409
        assert (await _baca(db, rid))["status"] == "picked"
        h = await rs.ship_order_rolls("so_uji_kirim", pid, wid, 100)
    assert s["n"] == 1 and h["rolls"][0]["extended_cost"] == 100 * HARGA


async def test_harga_diisi_di_sela_kirim_diulang_sendiri(db, sela):
    """PP-03 — orang gudang tidak diminta menekan lagi hanya karena Keuangan baru mengisi harga pokoknya."""
    from services import roll_service as rs
    so = uid("so")
    ent, pid, wid, rid = await _siap(db, status="picked", reserved_ref={"type": "sales_order", "id": so})
    s = sela(lambda: _isi_langsung(ent, pid))
    h = await rs.ship_order_rolls(so, pid, wid, 100, roll_ids=[rid], shipment_id=uid("shp"))
    assert (s["n"], h["shipped"], h["rolls"][0]["extended_cost"], (await _baca(db, rid))["status"]) == (1, 100, 100 * HARGA, "in_transit_sales")


async def test_opname_tepat_di_sela_kirim(db, sela):
    """Opname yang mau memotong 100 jadi 80 tepat sebelum rollnya keluar. Dulu surat jalannya 100, rollnya 80, dan bukunya selisih 200.000. Sejak PP-06
    opname tidak memotong roll yang dipegang pesanan (disebut di hasilnya), jadi yang keluar utuh dan bukunya pas. Roll yang tetap memendek di selanya
    menghentikan kirimnya: `test_ALUR_terhenti.py::test_roll_memendek_sesudah_dibaca_menghentikan_tanpa_sisa`."""
    from services import roll_service as rs
    ent, pid, wid, rid = await _siap(db)
    await _isi_langsung(ent, pid)
    so = uid("so")
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"status": "picked", "reserved_ref": {"type": "sales_order", "id": so}}})
    hasil, kerja = [], await _opname(db, ent, pid, wid, rid)

    async def opname():
        hasil.append(await kerja())
    s = sela(opname)
    h = await rs.ship_order_rolls(so, pid, wid, 100, roll_ids=[rid], shipment_id=uid("shp"))
    assert s["n"] == 1 and hasil[0]["status"] == "exception" and hasil[0]["applied"] == 0 and "sudah dipesan" in hasil[0]["sebab"], hasil
    kini = await _baca(db, rid)
    assert (kini["status"], kini["length_remaining"]) == ("in_transit_sales", 100)
    assert (h["shipped"], h["rolls"][0]["length"], h["rolls"][0]["extended_cost"]) == (100, 100, 100 * HARGA)
    assert abs((await _rekon(ent))["difference"] + 100 * HARGA) < 1, "selisihnya tinggal HPP kiriman ini, yang dijurnal bersama surat jalannya"


def test_masih_seperti_mengelompokkan_menurut_panjang_dan_kedua_harga():
    from services import harga_roll
    a, b, c, e = ({"id": i, "length_remaining": p, "unit_cost": u, "base_unit_cost": u} for i, p, u in (("a", 50, 10), ("b", 50, 10), ("c", 50, 11), ("e", 40, 10)))
    assert harga_roll.masih_seperti([a, b, c, e, {"id": "f", "length_remaining": 50}]) == {"$or": [
        {"id": {"$in": ["a", "b"]}, "length_remaining": 50, "unit_cost": 10, "base_unit_cost": 10}, {"id": {"$in": ["c"]}, "length_remaining": 50, "unit_cost": 11, "base_unit_cost": 11},
        {"id": {"$in": ["e"]}, "length_remaining": 40, "unit_cost": 10, "base_unit_cost": 10}, {"id": {"$in": ["f"]}, "length_remaining": 50, "unit_cost": None, "base_unit_cost": None}]}


async def test_potong_terhenti_lalu_harganya_diisi(db):
    """Server mati sesudah roll asal dipendekkan, sebelum potongannya lahir. Harga yang diisi sesudah itu hanya untuk sisanya."""
    from services import harga_pokok_roll as hpr, roll_service as rs
    ent, pid, wid, rid = await _siap(db)
    kerja = await _potong(db, ent, pid, wid, rid)
    asli = rs._finish_cut

    async def mati(*a, **k):
        raise RuntimeError("mati")
    rs._finish_cut = mati
    try:
        with pytest.raises(RuntimeError):
            await kerja()
    finally:
        rs._finish_cut = asli
    assert (await _isi_langsung(ent, pid))["nilai"] == 70 * HARGA
    await kerja()
    anak = await db.inventory_rolls.find_one({"parent_roll_id": rid})
    assert (anak["length_remaining"], anak["unit_cost"]) == (28, None)      # belum berharga, jadi masih di daftar
    assert abs((await _rekon(ent))["difference"]) < 1 and (await hpr.ringkas([ent]))["total"] == 1


async def test_koreksi_terhenti_lalu_harganya_diisi(db, monkeypatch):
    from services import roll_adjust_service as adj, roll_correction_service as rc
    ent, pid, wid, rid = await _siap(db)
    kerja = await _koreksi(db, ent, pid, wid, rid)

    class Mati(BaseException):
        pass

    async def mati(*a, **k):
        raise Mati()
    monkeypatch.setattr(adj.Langkah, "mutasi", mati)
    monkeypatch.setattr(rc, "_lepas", mati)
    with pytest.raises(Mati):
        await kerja()
    monkeypatch.undo()
    await _isi_langsung(ent, pid)
    await rc.lanjutkan(await db[rc.KOLEKSI].find_one({"roll_id": rid}, {"_id": 0}))
    assert (await _baca(db, rid))["length_remaining"] == 60 and abs((await _rekon(ent))["difference"]) < 1
