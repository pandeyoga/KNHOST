"""G2-C2 T3 (12-IZ-04, 12-IZ-06) — "boleh putus" dan "boleh pratinjau" per baris ditulis SERVER dari izin + aturan.

* IZ-04 — baris `po_acc`, `retur_acc`, `harga_khusus` (Meja Saya manajer/admin) membawa `can_decide` dari pemeriksa yang
  SAMA dengan pintu keputusannya (`approval_policy_service.can_decide`: izin `*.approve` + baris Aturan Persetujuan
  untuk jenis, PT, nilai, jenjang; PO memakai jenjang berjalan `_po_policy_level`). `so_acc`: `can_decide` = ada
  `approval_id`. Dulu layar cukup `can(perms, CAN_DECIDE[...])` → pemegang izin di luar baris jenjang mendapat dialog
  yang lalu ditolak.
  Fixture: Aturan Persetujuan PT KSC untuk jenis itu hanya peran `admin` (disisipkan, pola `test_MEJA_G3_baris_persetujuan`).
  Manajer (memegang izin setujui) → `can_decide=false`; Admin → `true`.
* IZ-06 — pelaku bercakupan "milik sendiri" (peran kustom kategori pengawas + `data_scope=milik_sendiri`) melihat baris
  SO milik orang lain di antrean ACC; `GET /sales-orders/{id}` menolaknya (403) → baris itu `can_preview=false`, baris
  miliknya `true`. Pelaku bercakupan "semua" → bidang tidak ditulis (tanpa kueri tambahan).
"""
from __future__ import annotations

import uuid

import pytest
from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


def _baris(desk_json, qid, ref_id):
    return next(x for q in desk_json["queues"] if q["id"] == qid for x in q["rows"] if x["ref_id"] == ref_id)


async def _aturan(db, kind: str, roles):
    from services import approval_policy_service as aps
    rid = f"g2c2_{kind.replace('.', '_')}_{uuid.uuid4().hex[:6]}"
    await db.approval_policies.insert_one({**aps._row(kind, KSC, 1, list(roles), setara=False), "id": rid, "version": 1})
    return rid


async def test_IZ04_po_retur_harga_can_decide_dari_aturan(klien, db, akun, sesi):
    t = now_iso()
    po_id, sr_id, pa_id = (f"g2c2_{x}_{uuid.uuid4().hex[:6]}" for x in ("po", "sr", "pa"))
    await db.purchase_orders.insert_one({
        "id": po_id, "po_number": "PO-G2C2-1", "status": "waiting_approval", "entity_id": KSC, "supplier_name": "Pemasok",
        "total_amount": 5_000_000, "grand_total": 5_550_000, "created_at": t,
        "approval_chain": [{"level": 1, "status": "pending", "policy_kind": "purchase_order", "roles": ["admin"]}]})
    await db.sales_returns.insert_one({"id": sr_id, "number": "RJ-G2C2-1", "status": "pending_approval", "entity_id": KSC,
                                       "customer_name": "Toko R", "items": [], "created_at": t})
    await db.price_approvals.insert_one({"id": pa_id, "status": "pending", "entity_id": KSC, "customer_name": "Toko H",
                                         "product_name": "Katun", "requested_price": 90000, "normal_price": 100000,
                                         "unit": "yard", "created_at": t})
    aturan = [await _aturan(db, k, ["admin"]) for k in ("purchase_order", "sales_return", "price")]
    try:
        mgr = (await klien.get("/api/desks/me", headers=await sesi(await akun("manager")))).json()
        adm = (await klien.get("/api/desks/me", headers=await sesi("admin@kainnusantara.id"))).json()
        for qid, rid in (("po_acc", po_id), ("retur_acc", sr_id), ("harga_khusus", pa_id)):
            assert _baris(mgr, qid, rid)["can_decide"] is False, qid
            assert _baris(adm, qid, rid)["can_decide"] is True, qid
    finally:
        await db.approval_policies.delete_many({"id": {"$in": aturan}})


async def test_IZ04_so_acc_can_decide_mengikuti_approval_id(klien, db, akun, sesi):
    t = now_iso()
    sid = f"so_g2c2_{uuid.uuid4().hex[:6]}"
    await db.sales_orders.insert_one({
        "id": sid, "number": "SO-G2C2-ACC", "status": "waiting_approval", "entity_id": KSC, "grand_total": 1_000_000,
        "customer_name": "Toko ACC", "created_at": t, "updated_at": t, "items": [],
        "pending_approvals": [{"id": "apr_g2c2", "status": "pending", "type": "special_price", "amount": 90_000}]})
    mgr = (await klien.get("/api/desks/me", headers=await sesi(await akun("manager")))).json()
    row = _baris(mgr, "so_acc", sid)
    assert row["can_decide"] is (bool(row.get("approval_id")))


async def test_IZ06_can_preview_untuk_cakupan_milik_sendiri(klien, db, akun, sesi, kepala_admin, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"order": ["view", "approve"]}, label="Pengawas Milik Sendiri")
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"traits": {"kategori_kerja": "pengawas", "data_scope": "milik_sendiri"}})
    assert r.status_code == 200, r.text
    u = await akun(rid)
    lain = await akun("sales")
    t = now_iso()
    milik, bukan = (f"so_g2c2_pv_{uuid.uuid4().hex[:6]}" for _ in range(2))
    for oid, pemilik in ((milik, u), (bukan, lain)):
        await db.sales_orders.insert_one({
            "id": oid, "number": f"SO-PV-{oid[-4:]}", "status": "waiting_approval", "entity_id": KSC,
            "grand_total": 500_000, "customer_name": "Toko PV", "created_by": pemilik["id"], "sales_id": pemilik["id"],
            "created_at": t, "updated_at": t, "items": []})
    h = await sesi(u)
    d = (await klien.get("/api/desks/me", headers=h)).json()
    assert _baris(d, "so_acc", milik)["can_preview"] is True
    assert _baris(d, "so_acc", bukan)["can_preview"] is False
    # server memang menolak pratinjau baris bukan miliknya (dasar penanda)
    assert (await klien.get(f"/api/sales-orders/{bukan}", headers=h)).status_code == 403
    # Manajer bawaan (cakupan semua): bidang tidak ditulis
    mgr = (await klien.get("/api/desks/me", headers=await sesi(await akun("manager")))).json()
    assert "can_preview" not in _baris(mgr, "so_acc", bukan)
