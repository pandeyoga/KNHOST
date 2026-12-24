"""Dua orang memutus satu permintaan pembelian bersamaan: hanya putusan pertama yang berlaku.

Dulu `approve/reject/cancel_requisition` membaca status lalu menulis tanpa syarat, sehingga putusan kedua menimpa yang
pertama (disetujui di atas yang baru ditolak) dan cadangan bahannya dipesan ulang.
"""
from __future__ import annotations

import pytest

from core_utils import new_id, now_iso

pytestmark = pytest.mark.anyio
AKTOR = {"id": "user_admin_01", "name": "Admin Uji", "role": "admin"}


async def _pr(db) -> str:
    pid = new_id("pr")
    await db.purchase_requisitions.insert_one({
        "id": pid, "number": f"KSC/PR-{pid[-5:]}", "entity_id": "ent_ksc", "status": "pending_approval",
        "approval_status": "pending", "items": [], "total_est_amount": 0, "created_at": now_iso(), "updated_at": now_iso()})
    return pid


@pytest.mark.parametrize("aksi,lebih_dulu", [("approve", "rejected"), ("approve", "approved"), ("reject", "approved"),
                                             ("cancel", "converted")])
async def test_putusan_kedua_ditolak(db, monkeypatch, aksi, lebih_dulu):
    from services import material_reservation_service as cadangan
    from services import pintu_status, purchase_requisition_service as prs
    pid, dipesan = await _pr(db), []

    async def lolos(*_a, **_k):
        return None

    async def pesan(*a, **_k):
        dipesan.append(a)
    monkeypatch.setattr(prs, "_assert_policy", lolos)
    monkeypatch.setattr(cadangan, "reserve_for_pr", pesan)
    monkeypatch.setattr(cadangan, "release", pesan)
    asli = pintu_status.tulis

    async def disalip(koleksi, saring, ubah, **k):   # orang lain menyimpan putusannya tepat sebelum tulisan ini
        if koleksi == "purchase_requisitions":
            await db.purchase_requisitions.update_one({"id": pid}, {"$set": {"status": lebih_dulu}})
        return await asli(koleksi, saring, ubah, **k)
    monkeypatch.setattr(pintu_status, "tulis", disalip)
    fungsi = {"approve": lambda: prs.approve_requisition(pid, AKTOR), "reject": lambda: prs.reject_requisition(pid, AKTOR, "uji"),
              "cancel": lambda: prs.cancel_requisition(pid, "uji", "Admin Uji")}[aksi]
    with pytest.raises(ValueError) as e:
        await fungsi()
    assert "baru saja diubah orang lain" in str(e.value)
    assert (await db.purchase_requisitions.find_one({"id": pid}))["status"] == lebih_dulu
    assert dipesan == []


async def test_putusan_tunggal_tetap_jalan(db, monkeypatch):
    from services import purchase_requisition_service as prs

    async def lolos(*_a, **_k):
        return None
    monkeypatch.setattr(prs, "_assert_policy", lolos)
    a, b, c = await _pr(db), await _pr(db), await _pr(db)
    assert (await prs.approve_requisition(a, {**AKTOR, "id": "lain"}))["status"] == "approved"
    assert (await prs.reject_requisition(b, AKTOR, "uji"))["status"] == "rejected"
    assert (await prs.cancel_requisition(c, "uji", "Admin Uji"))["status"] == "cancelled"
