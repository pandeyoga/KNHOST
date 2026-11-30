"""G2-fix (tinjauan akhir G2, izin Important 2) — "boleh putus" per baris Meja Saya ikut aturan dua orang.

C1 × C2: `role_desk_service._boleh_putus` dulu hanya `approval_policy_service.can_decide` (izin + Aturan Persetujuan),
padahal pintu keputusannya juga memanggil `dual_control.tolak_bila_pelaku_sama` (`setujui_po`, `po_tingkat_berikut`,
`retur_penjualan`, `retur_pembelian`, `harga_khusus`). Manajer membuka PO buatannya sendiri → tombol Putuskan tampil, server
403. Kini baris memakai `dual_control.periksa` untuk aksi yang sama: `can_decide` hanya bila tidak ditolak.

Fixture (disisipkan langsung): PO, retur, permintaan harga khusus, SO ber-entri harga khusus di PT KSC berstatus menunggu.
Bawaan: `kontrol.setujui_po` / `kontrol.harga_khusus` = 2 orang; `kontrol.retur_penjualan` = 1 orang (uji mengatur 2 di PT
KSC lalu memulihkan). Admin memegang izin putus sendiri (bawaan) → dokumen buatannya tetap boleh ia putus.
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _baris(desk_json, qid, ref_id):
    return next(x for q in desk_json["queues"] if q["id"] == qid for x in q["rows"] if x["ref_id"] == ref_id)


def _id(a):
    return f"{a}_g2fxz_{uuid.uuid4().hex[:6]}"


async def _meja(klien, sesi, siapa):
    r = await klien.get("/api/desks/me", headers=await sesi(siapa))
    assert r.status_code == 200, r.text
    return r.json()


async def test_G2fix_Z_I2a_po_buatan_sendiri_tidak_boleh_diputus_di_meja(klien, db, akun, sesi):
    mgr, mgr2 = await akun("manager"), await akun("manager")
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    t = now_iso()
    po_m, po_a = _id("po"), _id("po")
    for pid, pembuat in ((po_m, mgr), (po_a, admin)):
        await db.purchase_orders.insert_one({
            "id": pid, "po_number": f"PO-{pid[-6:]}", "status": "waiting_approval", "entity_id": KSC,
            "supplier_name": "Pemasok Z", "total_amount": 5_000_000, "grand_total": 5_550_000, "created_at": t,
            "created_by_id": pembuat["id"], "created_by": pembuat["name"]})
    m = await _meja(klien, sesi, mgr)
    assert _baris(m, "po_acc", po_m)["can_decide"] is False          # PO buatannya sendiri: harus orang lain
    assert _baris(await _meja(klien, sesi, mgr2), "po_acc", po_m)["can_decide"] is True
    # Pintu keputusannya memang menolak (sama dengan meja)
    r = await klien.post(f"/api/purchase-orders/{po_m}/approve", headers=await sesi(mgr), json={})
    assert r.status_code == 403, r.text
    a = await _meja(klien, sesi, "admin@kainnusantara.id")
    assert _baris(a, "po_acc", po_a)["can_decide"] is True           # izin putus sendiri (Admin, bawaan)


async def test_G2fix_Z_I2b_po_tingkat_berikut_penyetuju_tingkat_sebelumnya(klien, db, akun, sesi):
    """FIXTURE Aturan Persetujuan PO PT KSC: jenjang 1 dan 2 = Manajer/Admin (bawaan jenjang 2 = Admin saja)."""
    from services import approval_policy_service as aps
    mgr, mgr2 = await akun("manager"), await akun("manager")
    aturan = [f"g2fxz_pol_{uuid.uuid4().hex[:6]}" for _ in range(2)]
    for lv, rid in zip((1, 2), aturan):
        await db.approval_policies.insert_one({**aps._row("purchase_order", KSC, lv, ["manager", "admin"],
                                                          setara=False), "id": rid, "version": 1})
    pid = _id("po")
    await db.purchase_orders.insert_one({
        "id": pid, "po_number": f"PO-{pid[-6:]}", "status": "waiting_approval", "entity_id": KSC,
        "supplier_name": "Pemasok Z2", "total_amount": 5_000_000, "grand_total": 5_550_000, "created_at": now_iso(),
        "created_by_id": "usr_lain", "approval_level_current": 2,
        "approval_chain": [{"level": 1, "status": "approved", "approved_by_id": mgr["id"], "approved_by": mgr["name"]},
                           {"level": 2, "status": "pending", "policy_kind": "purchase_order",
                            "roles": ["manager", "admin"]}]})
    try:
        assert _baris(await _meja(klien, sesi, mgr), "po_acc", pid)["can_decide"] is False
        assert _baris(await _meja(klien, sesi, mgr2), "po_acc", pid)["can_decide"] is True
    finally:
        await db.approval_policies.delete_many({"id": {"$in": aturan}})


async def test_G2fix_Z_I2c_harga_khusus_dan_so_acc_pengaju_sendiri(klien, db, akun, sesi):
    mgr, mgr2 = await akun("manager"), await akun("manager")
    t = now_iso()
    pa, sid = _id("pa"), _id("so")
    await db.price_approvals.insert_one({"id": pa, "status": "pending", "entity_id": KSC, "customer_name": "Toko Z",
                                         "product_name": "Katun", "requested_price": 90_000, "normal_price": 100_000,
                                         "unit": "yard", "requested_by": mgr["id"], "requested_by_id": mgr["id"],
                                         "created_at": t})
    await db.sales_orders.insert_one({
        "id": sid, "number": f"SO-{sid[-6:]}", "status": "waiting_approval", "entity_id": KSC, "grand_total": 1_000_000,
        "customer_name": "Toko Z", "created_at": t, "updated_at": t, "items": [],
        "pending_approvals": [{"id": _id("apr"), "status": "pending", "type": "special_price", "amount": 90_000,
                               "ref_id": pa, "requested_by_id": mgr["id"]}]})
    # G4-B T3 (keputusan pemilik D6, "tampil di satu tempat") — harga khusus yang menjadi langkah SO di "SO menunggu ACC"
    # tidak lagi digandakan di antrean "Harga khusus" (pelaku tidak bisa memutusnya lewat pintu harga khusus saja).
    # Kontrol dua orang antrean "Harga khusus" tetap diuji pada permintaan harga langganan (tanpa pesanan) `pa2`.
    pa2 = _id("pa")
    await db.price_approvals.insert_one({"id": pa2, "status": "pending", "entity_id": KSC, "customer_name": "Toko Z",
                                         "product_name": "Katun", "requested_price": 90_000, "normal_price": 100_000,
                                         "unit": "yard", "requested_by": mgr["id"], "requested_by_id": mgr["id"],
                                         "created_at": t})
    m = await _meja(klien, sesi, mgr)
    assert _baris(m, "harga_khusus", pa2)["can_decide"] is False
    assert pa not in {x["ref_id"] for q in m["queues"] if q["id"] == "harga_khusus" for x in q["rows"]}
    assert _baris(m, "so_acc", sid)["can_decide"] is False and not _baris(m, "so_acc", sid).get("approval_id")
    m2 = await _meja(klien, sesi, mgr2)
    assert _baris(m2, "harga_khusus", pa2)["can_decide"] is True
    assert pa not in {x["ref_id"] for q in m2["queues"] if q["id"] == "harga_khusus" for x in q["rows"]}
    assert _baris(m2, "so_acc", sid)["can_decide"] is True


async def test_G2fix_Z_I2d_retur_ikut_jumlah_orang_per_pt(klien, db, akun, sesi):
    from services import config_resolver
    mgr = await akun("manager")
    sr = _id("sr")
    await db.sales_returns.insert_one({"id": sr, "number": f"RJ-{sr[-6:]}", "status": "pending_approval",
                                       "entity_id": KSC, "customer_name": "Toko R", "items": [], "created_at": now_iso(),
                                       "created_by_id": mgr["id"], "created_by": mgr["name"]})
    assert _baris(await _meja(klien, sesi, mgr), "retur_acc", sr)["can_decide"] is True   # bawaan 1 orang
    await config_resolver.set_value("kontrol.retur_penjualan.min_orang", "2", scope_type="entity", scope_id=KSC,
                                    actor="uji", reason="uji G2-fix Z-I2")
    try:
        assert _baris(await _meja(klien, sesi, mgr), "retur_acc", sr)["can_decide"] is False
    finally:
        await config_resolver.set_value("kontrol.retur_penjualan.min_orang", "1", scope_type="entity", scope_id=KSC,
                                        actor="uji", reason="pulihkan")
