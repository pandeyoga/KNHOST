"""G7-T2 butir 8 — barang gudang yang servernya mati di tengah: pindah gudang (kirim, tolak, batal) dan perintah putaway (terbit,
kirim, tiba, trip, tutup sisa, pengecualian). Tiap titik diteruskan penyapu; menekan lagi tidak menggandakan.

Dulu roll sudah pindah status sebelum mutasi dan saldonya ditulis: mati di sela itu meninggalkan roll tanpa mutasi, saldo yang salah,
dan dokumen terkunci. Versi `kill -9` + MongoDB asli: `scripts/uji_mati/gudang_roll.py`."""
from __future__ import annotations

import importlib
import uuid

import pytest

from core_utils import now_iso

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
mesin = _g7t.mesin
pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _benih(db, *, n=2, roll=None, trf=None, pa=None):
    """`n` roll 50 yd di gudang asal, saldonya sudah benar; transfer atau perintah putaway yang memegangnya."""
    from services.roll_service import rebuild_balance
    t = uuid.uuid4().hex[:8]
    pid, a, b, did = f"prd_{t}", f"wha_{t}", f"whb_{t}", f"dok_{t}"
    await db.products.insert_one({"id": pid, "sku": f"G7G-{t}", "name": "Kain Gudang G7", "base_unit": "yard", "price": 50_000.0,
                                  "status": "active", "is_active": True, "fabric_type": "woven", "created_at": now_iso()})
    for w in (a, b):
        await db.warehouses.insert_one({"id": w, "code": w, "name": w, "roles": ["storage", "transit"], "sharing_mode": "shared", "site_id": "",
                                        "entity_ids": [], "active": True, "is_active": True, "zones": [], "created_at": now_iso()})
    rolls = [{"id": f"r{i}_{t}", "roll_no": f"G{i}{t}".upper(), "product_id": pid, "warehouse_id": a, "owner_entity_id": KSC, "unit": "yard",
              "status": "available", "grade": "A", "length": 50.0, "length_initial": 50.0, "length_remaining": 50.0, "unit_cost": 30_000.0,
              "base_unit_cost": 30_000.0, "rfid_tag_id": None, "active_movement": None, "reserved_ref": None, "created_at": now_iso(),
              "journey": {"stage": "label_verified", "verified_via": "label_scan"},
              **{k: (v(did) if callable(v) else v) for k, v in (roll or {}).items()}} for i in range(n)]
    await db.inventory_rolls.insert_many([dict(r) for r in rolls])
    if trf is not None:
        await db.warehouse_transfers.insert_one({
            "id": did, "code": f"TRF-{t}", "status": "waiting_approval", "entity_id": KSC, "from_warehouse_id": a, "to_warehouse_id": b,
            "source_warehouse_id": a, "dest_warehouse_id": b, "owner_entity_id": KSC, "items": [
                {"product_id": pid, "quantity": 50.0 * n, "unit": "yard"}], "created_at": now_iso(), **trf})
    if pa is not None:
        await db.putaway_orders.insert_one({
            "id": did, "pa_number": f"PA-{t}", "status": "draft", "purpose": "storage", "from_warehouse_id": a, "from_warehouse_name": a,
            "to_warehouse_id": b, "to_warehouse_name": b, "owner_entity_id": KSC, "draft_rev": 0, "created_at": now_iso(), "status_history": [],
            "items": [{"roll_id": r["id"], "roll_no": r["roll_no"], "product_id": pid, "qty": 50.0, "unit": "yard", "lot": "", "grade": "A",
                       "epc": r["roll_no"], "status": "pending"} for r in rolls], **pa})
    await rebuild_balance(pid, a, KSC)
    return {"t": t, "pid": pid, "a": a, "b": b, "id": did, "rolls": [r["id"] for r in rolls], "kode": [r["roll_no"] for r in rolls]}


def _nama(c, x):
    for k in ("a", "b", "id"):
        x = str(x or "").replace(c[k], k)
    return x.replace(c["t"], "")


async def _lihat(db, c, koleksi) -> dict:
    d = await db[koleksi].find_one({"id": c["id"]}, {"_id": 0})
    rolls = [r async for r in db.inventory_rolls.find({"product_id": c["pid"]}, {"_id": 0})]
    return {
        "dok": (d["status"], "saga_lock" in d, d.get("rejected_reason") or d.get("cancelled_reason") or "", len(d.get("arrival_trips") or []),
                sorted((i.get("roll_no", "").replace(c["t"].upper(), ""), i.get("status") or "", i.get("arrived_via") or "")
                       for i in d["items"])),
        "roll": sorted((r["id"].replace(c["t"], ""), r["status"], _nama(c, r["warehouse_id"]), r["length_remaining"], bool(r.get("reserved_ref")),
                        bool(r.get("transfer_ref")), _nama(c, (r.get("active_movement") or {}).get("id")), (r.get("journey") or {}).get("stage"))
                       for r in rolls),
        "mutasi": sorted([(m["movement_type"], _nama(c, m["warehouse_id"]), m["quantity"], m["roll_id"].replace(c["t"], ""))
                          async for m in db.inventory_movements.find({"product_id": c["pid"]})]),
        "saldo": sorted([(_nama(c, b["warehouse_id"]), b.get("available_qty") or 0, b.get("reserved_qty") or 0, b.get("in_transit_qty") or 0,
                          b.get("on_hand_qty") or 0) async for b in db.inventory_balances.find({"product_id": c["pid"]})
                         if any(b.get(k) for k in ("available_qty", "reserved_qty", "in_transit_qty", "on_hand_qty"))]),
        "draf_sisa": sorted([(x["status"], len(x["items"])) async for x in db.putaway_orders.find({"split_from": c["id"]})]),
    }


def _jalankan(db, klien, h, mesin, siapkan, aksi, koleksi="putaway_orders"):
    return _g7t._tiap_titik(db, klien, h, mesin, siapkan, aksi, lambda c: _lihat(db, c, koleksi))


def _pegang(jenis):
    return {"status": "reserved", "reserved_ref": lambda d: {"type": jenis, "id": d}}


@pytest.mark.parametrize("antar_pt", [False, True])
async def test_tolak_pindah_gudang(klien, kepala_admin, db, mesin, antar_pt):
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _benih(
        db, trf={"transfer_kind": "inter_entity"} if antar_pt else {}, roll=_pegang("transfer" if antar_pt else "wh_transfer")),
        lambda c: (f"/api/transfers/{c['id']}/reject", {"reason": "uji tolak"}), "warehouse_transfers")


async def test_kirim_pindah_gudang(klien, kepala_admin, db, mesin):
    """Roll berangkat: tiap roll punya satu mutasi keluar dan saldonya jadi "di jalan"."""
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _benih(db, trf={"status": "staging"}, roll=_pegang("wh_transfer")),
                    lambda c: (f"/api/transfers/{c['id']}/status", {"status": "dispatched"}), "warehouse_transfers")


async def test_batal_pindah_gudang(klien, kepala_admin, db, mesin, monkeypatch):
    asli = klien.post

    async def hapus(jalur, **kw):   # batal memakai DELETE; mesinnya mengirim POST
        return await (klien.delete(jalur, headers=kw["headers"]) if jalur.endswith("?reason=uji+batal") else asli(jalur, **kw))
    monkeypatch.setattr(klien, "post", hapus)
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _benih(db, trf={"status": "staging"}, roll=_pegang("wh_transfer")),
                    lambda c: (f"/api/transfers/{c['id']}?reason=uji+batal", {}), "warehouse_transfers")


# ── perintah putaway ────────────────────────────────────────────────────────
def _terbit(db, klien, h, *lanjut, n=2):
    """Draf → terbit lewat pintunya, lalu langkah `lanjut` (jalur, isi)."""
    async def siapkan():
        c = await _benih(db, n=n, pa={})
        for jalur, isi in (("publish", {}), *lanjut):
            r = await klien.post(f"/api/putaway-orders/{c['id']}/{jalur}", headers=h, json=isi(c) if callable(isi) else isi)
            assert r.status_code == 200, (jalur, r.text)
        return c
    return siapkan


async def test_terbitkan_draf_putaway(klien, kepala_admin, db, mesin):
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _benih(db, pa={}), lambda c: (f"/api/putaway-orders/{c['id']}/publish", {}))


async def test_terbitkan_yang_siap_saja(klien, kepala_admin, db, mesin):
    """Satu dari tiga roll belum dipindai labelnya: dua terbit, satu pindah ke draf baru. Drafnya tidak hilang dan tidak kembar."""
    async def siapkan():
        c = await _benih(db, n=3, pa={})
        await db.inventory_rolls.update_one({"id": c["rolls"][2]}, {"$set": {"journey": {"stage": "received"}}})
        return c
    await _jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (f"/api/putaway-orders/{c['id']}/publish", {"split_unready": True}))


async def test_kirim_putaway(klien, kepala_admin, db, mesin):
    await _jalankan(db, klien, kepala_admin, mesin, _terbit(db, klien, kepala_admin), lambda c: (f"/api/putaway-orders/{c['id']}/dispatch", {}))


@pytest.mark.parametrize("isi", [
    lambda c: {"scanned_epcs": [c["kode"][0]]}, lambda c: {"manual_all": True, "reason": "pembaca RFID rusak, dihitung manual"}])
async def test_konfirmasi_tiba(klien, kepala_admin, db, mesin, isi):
    """Satu terbaca satu tidak, dan semua tiba manual: yang tiba pindah gudang sekali, yang tidak terbaca jadi pengecualian."""
    await _jalankan(db, klien, kepala_admin, mesin, _terbit(db, klien, kepala_admin, ("dispatch", {})),
                    lambda c: (f"/api/putaway-orders/{c['id']}/confirm-arrival", isi(c)))


async def test_trip_tiba(klien, kepala_admin, db, mesin):
    await _jalankan(db, klien, kepala_admin, mesin, _terbit(db, klien, kepala_admin, ("dispatch", {})), lambda c: (
        f"/api/putaway-orders/{c['id']}/arrival-trips", {"epcs": [c["kode"][0]], "client_trip_id": f"trip-{c['t']}"}))


@pytest.mark.parametrize("putusan", ["return_transit", "exception"])
async def test_tutup_sisa_putaway(klien, kepala_admin, db, mesin, putusan):
    siap = _terbit(db, klien, kepala_admin, ("dispatch", {}), ("arrival-trips", lambda c: {"epcs": [c["kode"][0]], "client_trip_id": f"t-{c['t']}"}), n=3)
    await _jalankan(db, klien, kepala_admin, mesin, siap,
                    lambda c: (f"/api/putaway-orders/{c['id']}/close", {"action": putusan, "reason": "uji tutup sisa putaway"}))


@pytest.mark.parametrize("putusan", ["accept", "return_transit"])
async def test_selesaikan_pengecualian(klien, kepala_admin, db, mesin, putusan):
    siap = _terbit(db, klien, kepala_admin, ("dispatch", {}), ("confirm-arrival", {"scanned_epcs": []}))
    await _jalankan(db, klien, kepala_admin, mesin, siap, lambda c: (
        f"/api/putaway-orders/{c['id']}/resolve-exception", {"roll_ids": c["rolls"], "action": putusan, "reason": "uji pengecualian"}))
