"""G7-T — proses yang putus sesudah roll ditulis dan sebelum saldonya dihitung ulang: yang mengambil alih mencocokkan dulu."""
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso
from services import atomic_claim as ac
from services import niat, saldo_tertinggal

pytestmark = pytest.mark.anyio
W, O = "wh_st", "ent_st"


async def _barang(db, p, *, saldo, **roll):
    """Satu roll 40 m; `saldo` = yang tersimpan (sengaja tertinggal)."""
    lalu = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    await db.products.insert_one({"id": p, "sku": p, "name": p, "base_unit": "meter"})
    await db.inventory_lots.insert_one({"id": f"lot_{p}", "lot_number": p, "product_id": p, "owner_entity_id": O, "qty_available": saldo})
    await db.inventory_rolls.insert_one({"id": f"roll_{p}", "roll_no": p, "product_id": p, "warehouse_id": W, "owner_entity_id": O,
                                         "status": "available", "length_remaining": 40.0, "length_initial": 40.0, "unit": "meter",
                                         "lot_id": f"lot_{p}", "updated_at": lalu, **roll})
    await db.inventory_balances.insert_one({"id": f"bal_{p}", "product_id": p, "warehouse_id": W, "owner_entity_id": O,
                                            "available_qty": saldo, "reserved_qty": 40.0 - saldo})


async def _saldo(db, p):
    b = await db.inventory_balances.find_one({"product_id": p})
    return b["available_qty"], b["reserved_qty"], (await db.inventory_lots.find_one({"id": f"lot_{p}"}))["qty_available"]


@pytest.fixture
async def basi(db):
    """Dokumen yang prosesnya berhenti 11 menit lalu, sesudah roll `st_kena` lepas."""
    mulai = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    await _barang(db, "st_kena", saldo=0.0, updated_at=now_iso())
    await _barang(db, "st_lama", saldo=5.0)   # selisih lama pada barang yang tidak disentuh proses itu
    await db.wms_tasks.insert_one({"id": "tgs_st", "status": "picking", "saga_lock": {
        "action": "uji", "by": "Uji", "token": "lk_st", "started_at": mulai, "niat": {}}})
    yield mulai
    for c in ("products", "inventory_lots", "inventory_rolls", "inventory_balances"):
        await db[c].delete_many({"$or": [{"id": {"$regex": "st_(kena|lama)"}}, {"product_id": {"$in": ["st_kena", "st_lama"]}}]})
    await db.wms_tasks.delete_one({"id": "tgs_st"})
    await db.niat_transaksi.delete_many({"doc_id": "st_dok"})


async def test_ambil_alih_kunci_membetulkan_yang_tersentuh_saja(db, basi):
    assert await ac.ambil_alih("wms_tasks", "tgs_st", "uji")
    assert await _saldo(db, "st_kena") == (40.0, 0.0, 40.0)
    assert await _saldo(db, "st_lama") == (5.0, 35.0, 5.0)   # tidak dibetulkan diam-diam: urusan pemeriksa data


async def test_ambil_alih_niat(db, basi):
    n = await niat.mulai("sales_order", "st_dok", entity_id=O, isi={}, actor={"id": "u"})
    await db.niat_transaksi.update_one({"id": n["id"]}, {"$set": {"updated_at": basi, "created_at": basi}})
    await niat._ambil(n["id"])
    assert await _saldo(db, "st_kena") == (40.0, 0.0, 40.0)


async def test_ambil_alih_dokumen_gudang_manual(db, basi):
    from services import doc_posting_claim as dpc
    d = {"id": "st_dok", "status": "posting", "posting_token": "pst_st", "posting_beat_at": basi, "posting_started_at": basi}
    await db.manual_issues.insert_one(dict(d))
    try:
        await dpc.ambil_alih("manual_issues", d, {"id": "u", "name": "Uji"})
    finally:
        await db.manual_issues.delete_one({"id": "st_dok"})
    assert await _saldo(db, "st_kena") == (40.0, 0.0, 40.0)


async def test_kunci_dilepas_admin(klien, kepala_admin, db, basi):
    r = await klien.post("/api/saga-locks/wms_tasks/tgs_st/release", headers=kepala_admin, json={
        "reason": "uji pelepasan kunci oleh admin", "acknowledge_effects": True})
    assert r.status_code == 200, r.text
    assert await _saldo(db, "st_kena") == (40.0, 0.0, 40.0)


async def test_pembagian_ember_sama_dengan_hitung_ulang(db, basi):
    """Pencocok memakai pembagian yang sama dengan `rebuild_balance`: sesudah dihitung ulang tidak pernah dianggap berbeda."""
    from services.roll_service import rebuild_balance
    await db.inventory_rolls.update_one({"id": "roll_st_kena"}, {"$set": {"length_reserved": 15.0, "length_reservations": [
        {"id": "r1", "qty": 10.0, "status": "reserved", "ref": {"type": "makloon", "id": "m"}},
        {"id": "r2", "qty": 5.0, "status": "committed", "ref": {"type": "sales_order", "id": "s"}}]}})
    await db.inventory_rolls.update_one({"id": "roll_st_lama"}, {"$set": {"active_movement": {"type": "putaway", "id": "pa"}}})
    produk = ["st_kena", "st_lama"]
    assert [s[0] for s in await saldo_tertinggal.segmen_beda(produk)] == produk
    for p in produk:
        await rebuild_balance(p, W, O)
    assert await saldo_tertinggal.segmen_beda(produk) == []
    b = await db.inventory_balances.find_one({"product_id": "st_kena"})
    assert (b["available_qty"], b["reserved_qty"], b["committed_qty"]) == (25.0, 10.0, 5.0)


async def test_kegagalan_mencocokkan_tidak_menggagalkan_pelanjut(db, basi, monkeypatch):
    async def meledak(_):
        raise RuntimeError("uji")
    monkeypatch.setattr(saldo_tertinggal, "_cocokkan", meledak)
    assert await ac.ambil_alih("wms_tasks", "tgs_st", "uji")


def test_penulis_roll_memperbarui_waktunya():
    """Pencocok menemukan barang yang tersentuh lewat `inventory_rolls.updated_at`. Tulisan yang mengubah status, panjang,
    gudang, pemilik, atau cadangan roll tanpa memperbaruinya membuat saldonya tidak ikut dicocokkan."""
    import ast
    import pathlib
    akar, kena = pathlib.Path(__file__).resolve().parents[1], []
    kolom = ("'status'", "'length_remaining'", "'length_reserved'", "'length_reservations'", "'warehouse_id'", "'owner_entity_id'",
             "length_reservations.$[")
    for berkas in [*(akar / "services").glob("*.py"), *(akar / "routers").glob("*.py")]:
        for n in ast.walk(ast.parse(berkas.read_text(encoding="utf-8"))):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and "inventory_rolls" in ast.unparse(n.func.value)
                    and n.func.attr in ("update_one", "update_many", "find_one_and_update")):
                continue
            tulis = ast.unparse(n.args[1]) if len(n.args) > 1 else ast.unparse(n)
            if any(k in tulis for k in kolom) and not any(k in tulis for k in ("updated_at", "_recompute_reserved_stage", ".ref.", "disposition.")):   # dua terakhir: bukan kolom rollnya
                kena.append(f"{berkas.name}:{n.lineno}")
    assert not kena, kena
