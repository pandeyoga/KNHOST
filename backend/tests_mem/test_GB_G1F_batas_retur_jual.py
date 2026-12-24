"""G1-F (RT-03) — batas nominal dua orang untuk retur penjualan menilai nilai retur yang sebenarnya.

Hitung tangan: 60 yard × Rp 50.000 neto = 3.000.000; PPN pesanan 11% → nilai Nota Kredit 3.330.000. Batas Rp 3.000.000:
pembuat retur tidak boleh menyetujuinya sendiri (dulu nilainya selalu terbaca 0 dan batas tidak pernah bekerja).
Retur 10 yard = 555.000 → tetap boleh diputus satu orang.
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
KUNCI = "kontrol.retur_penjualan.batas_nominal"
PESAN = "Retur penjualan harus diputuskan orang lain"


def _id(a):
    return f"{a}_g1fr_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(akun, sesi, db):
    mgr = await akun("manager", entitas=(KSC,))
    lain = await akun("manager", entitas=(KSC,))
    so = _id("so")
    await db.sales_orders.insert_one({
        "id": so, "number": "SO-G1FR", "entity_id": KSC, "status": "shipped", "customer_id": "c_g1fr",
        "items": [{"product_id": "p_g1fr", "quantity": 100, "base_quantity": 100, "price": 55_000, "discount_amount": 0,
                   "line_total": 5_000_000}],
        "total_amount": 5_000_000, "ppn_rate": 11, "ppn_amount": 550_000, "grand_total": 5_550_000,
        "created_at": now_iso()})
    return {"mgr": mgr, "h": await sesi(mgr), "lain": lain, "h_lain": await sesi(lain), "so": so}


async def _retur(db, siap, qty):
    r = {"id": _id("sret"), "number": f"RJ-{_id('')[-6:]}", "entity_id": KSC, "status": "pending_approval",
         "order_id": siap["so"], "customer_id": "c_g1fr", "customer_name": "Toko R",
         "items": [{"product_id": "p_g1fr", "product_name": "Kain", "quantity_returned": qty, "unit": "yard",
                    "condition": "ok"}],
         "attachments": [], "created_by": siap["mgr"]["name"], "created_by_id": siap["mgr"]["id"],
         "created_at": now_iso()}
    await db.sales_returns.insert_one(dict(r))
    return r


async def test_RT03_nilai_retur_sama_dengan_nota_kredit(db, siap):
    from services import return_service as rs
    besar = await _retur(db, siap, 60)
    assert await rs.nilai_retur(besar) == 3_330_000
    p = await rs.preview_settlement(besar["id"], "refund")
    assert p["gross_amount"] == 3_330_000


async def test_RT03_di_atas_batas_pembuat_ditolak_orang_lain_boleh(klien, db, siap, sesi):
    besar, kecil = await _retur(db, siap, 60), await _retur(db, siap, 10)
    await resolver.set_value(KUNCI, 3_000_000, scope_type="entity", scope_id=KSC, reason="uji G1-F", actor="uji")
    try:
        async def acc(r, h):
            x = await klien.post(f"/api/sales-returns/{r['id']}/approve", headers=h, json={})
            return x.status_code == 403 and PESAN in str(x.json().get("detail"))
        assert await acc(besar, siap["h"]) is True
        assert await acc(kecil, siap["h"]) is False
        assert await acc(besar, siap["h_lain"]) is False
        # meja kerja: tombol Putuskan mengikuti aturan yang sama
        r = await _retur(db, siap, 60)
        m = (await klien.get("/api/desks/me", headers=siap["h"])).json()
        baris = [x for q in m.get("queues") or [] if q["id"] == "retur_acc" for x in q["rows"] if x["ref_id"] == r["id"]]
        assert baris and baris[0]["can_decide"] is False, baris
    finally:
        await resolver.clear_layer(KUNCI, scope_type="entity", scope_id=KSC, actor="uji", reason="uji G1-F")


async def test_RT03_panjang_dikoreksi_naik_dinilai_yang_terbesar(db, siap):
    """Retur kain putus: penyetuju menaikkan perkiraan panjang di langkah ACC → yang dinilai nilai sesudah koreksi."""
    from routers.sales_returns import _nilai_retur
    ret = {"id": _id("sret"), "order_id": siap["so"], "entity_id": KSC, "items": [
        {"product_id": "p_g1fr", "quantity_returned": 10, "unit": "yard", "roll_ids": ["r1"], "roll_qtys": {"r1": 10},
         "roll_details": {"r1": {"shipped_qty": 60, "est_length": 10, "cut_by_customer": True}}}]}
    assert await _nilai_retur(ret) == 555_000
    assert await _nilai_retur(ret, {"r1": 60}) == 3_330_000
