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


async def test_pr_menunggu_tanpa_hak_memutus_tanpa_penanda(klien, db, akun, sesi):
    # Pembuat PR = pelaku → pengaju ≠ pemutus: Matriks Persetujuan menandainya `can_decide` false.
    adm = (await db.users.find_one({"email": ADMIN}, {"_id": 0}))
    pid = await _pr(db, "pending_approval", pemohon=adm["name"])
    row = _baris(await _meja(klien, sesi, ADMIN), "pr", pid)
    ada = await klien.get("/api/approvals/my-queue", headers=await sesi(ADMIN), params={"stage": "purchase_request"})
    item = next((i for i in ada.json()["items"] if i["id"] == pid), None)
    # Penanda server harus SAMA dengan putusan Matriks (satu sumber), apa pun hasilnya untuk akun seed ini.
    assert bool(row.get("awaiting_approval")) == bool(item and item["can_decide"])
