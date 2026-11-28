"""Meja gelombang 3 · Tugas 4 — baris `so_acc` (Meja Saya manajer/admin) membawa `approval_id`.

`approval_id` = id langkah `pending_approvals` yang MENUNGGU dan BISA DIPUTUSKAN pelaku ini, menurut aturan pintu
keputusan yang sama dengan Pusat Persetujuan (`POST /sales-orders/{id}/approvals/{aid}/decide`: jenis entri
`so_entry_kind` + Aturan Persetujuan `approval_policy_service.can_decide`). Tanpa langkah milik pelaku → bidang tidak
ditulis, layar jatuh ke navigasi lama (Review Focus 3).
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
    """Satu baris Aturan Persetujuan PT KSC untuk jenis itu (persis seperti dipilih, tanpa peran setara)."""
    from services import approval_policy_service as aps
    rid = f"g3_{kind.replace('.', '_')}_{uuid.uuid4().hex[:6]}"
    await db.approval_policies.insert_one({**aps._row(kind, KSC, 1, list(roles), setara=False), "id": rid, "version": 1})
    return rid


async def _so_menunggu(db, entri):
    sid = f"so_g3_{uuid.uuid4().hex[:8]}"
    t = now_iso()
    await db.sales_orders.insert_one({
        "id": sid, "number": f"SO-G3-{sid[-4:]}", "status": "waiting_approval", "entity_id": KSC,
        "grand_total": 5_000_000, "customer_name": "Toko Persetujuan", "created_at": t, "updated_at": t, "items": [],
        "pending_approvals": [{"status": "pending", "requested_at": t, "requested_by": "Sari", **e} for e in entri]})
    return sid


async def test_so_acc_membawa_approval_id_langkah_aktor(klien, db, akun, sesi):
    # Langkah kredit hanya untuk Admin; langkah harga khusus untuk Manajer → baris membawa id langkah harga khusus
    # (bukan langkah menunggu pertama).
    aturan = [await _aturan(db, "sales_order.kredit", ["admin"]),
              await _aturan(db, "sales_order.harga_khusus", ["manager"])]
    try:
        sid = await _so_menunggu(db, [
            {"id": "apr_g3_kredit", "type": "kredit", "amount": 5_000_000},
            {"id": "apr_g3_harga", "type": "special_price", "amount": 90_000, "product_name": "Katun"},
        ])
        mgr = await akun("manager")
        row = _baris((await klien.get("/api/desks/me", headers=await sesi(mgr))).json(), "so_acc", sid)
        assert row["approval_id"] == "apr_g3_harga"
        # Gelombang perbaikan akhir (I1) — jenis langkah ikut (tipe entri yang sama dengan `approval_id`): dialog meja
        # menulis "SO · Harga Khusus" / "SO · Kredit", bukan label umum.
        assert row["approval_type"] == "special_price"
        assert row["ref_type"] == "sales_order" and row["action_kind"] == "open"
        # Admin boleh memutus keduanya → langkah menunggu pertama yang boleh ia putuskan.
        adm = (await klien.get("/api/desks/me", headers=await sesi("admin@kainnusantara.id"))).json()
        assert _baris(adm, "so_acc", sid)["approval_id"] == "apr_g3_kredit"
        assert _baris(adm, "so_acc", sid)["approval_type"] == "kredit"
    finally:
        await db.approval_policies.delete_many({"id": {"$in": aturan}})


async def test_so_acc_tanpa_langkah_aktor_tanpa_approval_id(klien, db, akun, sesi):
    aturan = [await _aturan(db, "sales_order.kredit", ["admin"])]
    try:
        sid = await _so_menunggu(db, [
            {"id": "apr_g3_kredit_saja", "type": "kredit", "amount": 5_000_000},
            {"id": "apr_g3_putus", "type": "special_price", "amount": 90_000, "status": "approved"},
        ])
        mgr = await akun("manager")
        row = _baris((await klien.get("/api/desks/me", headers=await sesi(mgr))).json(), "so_acc", sid)
        assert "approval_id" not in row and "approval_type" not in row
    finally:
        await db.approval_policies.delete_many({"id": {"$in": aturan}})


async def test_so_acc_tanpa_izin_setujui_tanpa_approval_id(db, akun):
    # Pelaku tanpa `order.approve` (Sales) tidak mendapat id langkah walau langkahnya bisa diputus Manajer.
    from services.role_desk_service import manager_queues
    sid = await _so_menunggu(db, [{"id": "apr_g3_izin", "type": "special_price", "amount": 90_000}])

    async def baris(aktor):
        qs = {q["id"]: q for q in await manager_queues({"entity_id": KSC}, [KSC], actor=aktor)}
        return next(r for r in qs["so_acc"]["rows"] if r["ref_id"] == sid)
    assert "approval_id" not in await baris(await akun("sales"))
    assert (await baris(await akun("manager")))["approval_id"] == "apr_g3_izin"


async def test_so_acc_kebijakan_dibaca_sekali_per_jenis_dan_pt(db, akun, monkeypatch):
    # Perbaikan akhir G3 (M5) — satu muat Meja Saya membaca Aturan Persetujuan sekali per (jenis, PT), bukan per
    # SO × langkah menunggu (`required_levels` + `can_decide` masing-masing memanggil `rows_for`).
    from services import approval_policy_service as aps
    from services.role_desk_service import manager_queues
    sids = [await _so_menunggu(db, [{"id": f"apr_g3_m5_{i}", "type": "special_price", "amount": 90_000}]) for i in range(3)]
    baca = []
    asli = aps._rows_for_db

    async def hitung(doc_kind, ent):
        baca.append((doc_kind, ent))
        return await asli(doc_kind, ent)
    monkeypatch.setattr(aps, "_rows_for_db", hitung)
    qs = {q["id"]: q for q in await manager_queues({"entity_id": KSC}, [KSC], actor=await akun("manager"))}
    rows = {r["ref_id"]: r for r in qs["so_acc"]["rows"]}
    assert all(rows[s]["approval_id"] == f"apr_g3_m5_{i}" and rows[s]["approval_type"] == "special_price"
               for i, s in enumerate(sids))
    assert baca and len(baca) == len(set(baca))
    # Di luar satu muat itu tidak ada singgahan: tiap panggilan membaca tabel (perubahan aturan langsung berlaku).
    baca.clear()
    await aps.rows_for("sales_order.harga_khusus", KSC)
    await aps.rows_for("sales_order.harga_khusus", KSC)
    assert len(baca) == 2
