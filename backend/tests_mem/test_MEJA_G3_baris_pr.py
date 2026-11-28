"""Meja gelombang 3 · Tugas 6 — baris `pr` Meja MD membawa isian item persetujuan PR.

`extra.awaiting_approval` + `extra.requester` hanya untuk PR menunggu yang BOLEH diputus pelaku, menurut sumber yang
sama dengan Matriks Persetujuan (`approval_matrix_service.my_queue`, tahap `purchase_request`). Tanpa itu bidang tidak
ditulis → baris tetap pindah layar.
"""
from __future__ import annotations

import uuid

import pytest
from core_utils import now_iso

pytestmark = pytest.mark.anyio

ADMIN = "admin@kainnusantara.id"


def _baris(desk_json, qid, ref_id):
    return next(x for q in desk_json["queues"] if q["id"] == qid for x in q["rows"] if x["ref_id"] == ref_id)


async def _pr(db, status, pemohon="Pemohon Uji"):
    pid = f"pr_g3_{uuid.uuid4().hex[:8]}"
    t = now_iso()
    await db.purchase_requisitions.insert_one({
        "id": pid, "number": f"PR-G3-{pid[-4:]}", "status": status, "entity_id": "ent_ksc", "reason": "Benang kebutuhan",
        "total_est_amount": 750_000, "created_by": pemohon, "created_at": t, "updated_at": t, "items": []})
    return pid


async def _meja(klien, sesi, siapa):
    return (await klien.get("/api/md/desk", headers=await sesi(siapa))).json()


async def test_pr_menunggu_membawa_pemohon_dan_penanda_persetujuan(klien, db, sesi):
    pid = await _pr(db, "pending_approval")
    row = _baris(await _meja(klien, sesi, ADMIN), "pr", pid)
    assert row["awaiting_approval"] is True
    assert row["requester"] == "Pemohon Uji"
    # PR tidak punya langkah bernomor (hanya klaim makloon): bidang tidak dikarang.
    assert "step_seq" not in row
    assert row["ref_type"] == "purchase_requisition" and row["action_kind"] == "open"


async def test_pr_draf_tanpa_awaiting_approval(klien, db, sesi):
    pid = await _pr(db, "draft")
    row = _baris(await _meja(klien, sesi, ADMIN), "pr", pid)
    assert "awaiting_approval" not in row and "requester" not in row


async def _aturan_pr(db, roles):
    """Aturan Persetujuan PR khusus PT KSC berisi persis `roles` (tanpa peran setara). Baris PT yang sudah ada
    dinonaktifkan selama uji agar hanya baris ini yang berlaku; `pulihkan()` mengembalikan keadaan semula."""
    from services import approval_policy_service as aps
    lama = [r["id"] for r in await db.approval_policies.find(
        {"doc_kind": "purchase_requisition", "entity_id": "ent_ksc", "active": True}, {"_id": 0, "id": 1}).to_list(50)]
    await db.approval_policies.update_many({"id": {"$in": lama}}, {"$set": {"active": False}})
    rid = f"g3_pr_{uuid.uuid4().hex[:6]}"
    await db.approval_policies.insert_one({**aps._row("purchase_requisition", "ent_ksc", 1, list(roles), setara=False),
                                           "id": rid, "version": 1})

    async def pulihkan():
        await db.approval_policies.delete_many({"id": rid})
        await db.approval_policies.update_many({"id": {"$in": lama}}, {"$set": {"active": True}})
    return pulihkan


async def test_pr_menunggu_tanpa_hak_memutus_tanpa_penanda(klien, db, sesi):
    # Perbaikan akhir G3 (M4) — uji negatif sungguhan: Aturan Persetujuan PR PT KSC hanya untuk Manajer → Admin (pemegang
    # `purchase_requisition.approve`) TIDAK boleh memutus PR menunggu ini → baris tanpa `awaiting_approval`/`requester`
    # (tetap pindah layar). Kontrol positif dengan aturan untuk Admin membuktikan jalurnya memang berubah karena aturan.
    pid = await _pr(db, "pending_approval")
    pulihkan = await _aturan_pr(db, ["manager"])
    try:
        row = _baris(await _meja(klien, sesi, ADMIN), "pr", pid)
        assert "awaiting_approval" not in row and "requester" not in row
        assert row["action_kind"] == "open"
        mq = await klien.get("/api/approvals/my-queue", headers=await sesi(ADMIN), params={"stage": "purchase_request"})
        item = next(i for i in mq.json()["items"] if i["id"] == pid)
        assert item["can_decide"] is False   # sumber yang sama (Matriks Persetujuan) memang menolak
    finally:
        await pulihkan()
    pulihkan = await _aturan_pr(db, ["admin"])
    try:
        row = _baris(await _meja(klien, sesi, ADMIN), "pr", pid)
        assert row["awaiting_approval"] is True and row["requester"] == "Pemohon Uji"
    finally:
        await pulihkan()


async def test_pr_tanpa_pt_satu_panggilan_semua_pt(db, monkeypatch):
    # Perbaikan akhir G3 (M5) — cakupan semua PT (`entity_id=""`) hanya dibaca bila ada PR tanpa PT; selain itu per PT.
    from services import approval_matrix_service as amx
    from services.work_desk_service import _pr_putus_aktor
    panggil = []

    async def palsu(actor, entity_id="", stage=""):
        panggil.append(entity_id)
        return {"items": []}
    monkeypatch.setattr(amx, "my_queue", palsu)
    aktor = {"id": "u1", "role": "admin"}
    await _pr_putus_aktor(aktor, [{"id": "a", "status": "pending_approval", "entity_id": "ent_ksc"},
                                  {"id": "b", "status": "pending_approval", "entity_id": "ent_kanda"},
                                  {"id": "c", "status": "draft", "entity_id": ""}])
    assert panggil == ["ent_kanda", "ent_ksc"]
    panggil.clear()
    await _pr_putus_aktor(aktor, [{"id": "a", "status": "pending_approval", "entity_id": "ent_ksc"},
                                  {"id": "d", "status": "pending_approval", "entity_id": ""}])
    assert panggil == [""]
