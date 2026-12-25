"""P1-A (butir 5) — barang ditolak QC yang menunggu persetujuan retur beli masih tercatat di akun persediaan.

Keputusan QC "retur" langsung memisahkan rollnya (`returned_supplier`), sedangkan jurnal pengurang persediaannya baru terbit saat retur
belinya disahkan. Di antaranya rekonsiliasi harus tetap nol; dulu daftar periksa tutup buku menyebut selisih sebesar roll itu.
"""
from __future__ import annotations

import uuid

import pytest

from pembantu import jurnal, pt_uji

pytestmark = pytest.mark.anyio


async def _selisih(pt: str) -> float:
    from services import gl_service as gl
    r = (await gl.inventory_reconciliation([pt]))["rows"][0]
    e = await gl.inventory_drift_explain(pt)
    assert e["difference"] == r["difference"], "layar dan penjelas selisih memakai pembaca yang sama"
    return r["difference"]


@pytest.mark.parametrize("kode,status,gl_status,selisih", [
    ("NSQ1", "pending_approval", None, 0), ("NSQ2", "approved", None, 0),   # belum disahkan, atau menunggu jawaban pemasok
    ("NSQ3", "approved", "failed", -200_000),                              # sudah disahkan tetapi jurnalnya gagal: tetap terlihat
    ("NSQ4", "rejected", None, -200_000)])
async def test_roll_ditolak_qc_tetap_dihitung_sampai_returnya_disahkan(db, kode, status, gl_status, selisih):
    pt = await pt_uji(kode)
    u = uuid.uuid4().hex[:8]
    dasar = {"owner_entity_id": pt, "product_id": f"prd_{u}", "warehouse_id": "wh", "unit_cost": 10_000.0, "stage": "finished", "grade": "A"}
    await db.inventory_rolls.insert_many([
        {**dasar, "id": f"r1_{u}", "roll_no": f"R1-{u}", "status": "available", "length_remaining": 30.0},
        {**dasar, "id": f"r2_{u}", "roll_no": f"R2-{u}", "status": "returned_supplier", "length_remaining": 20.0,
         "returned_ref": {"type": "purchase_return", "id": f"pret_{u}"}}])
    await db.purchase_returns.insert_one({"id": f"pret_{u}", "number": f"PRET-{u}", "entity_id": pt, "source": "qc_reject", "status": status,
                                          **({"gl_status": gl_status} if gl_status else {})})
    await jurnal(pt, "2026-11-02", [("1-1300", 500_000, 0), ("2-1150", 0, 500_000)], "terima barang", f"uji_{u}")
    assert await _selisih(pt) == selisih
