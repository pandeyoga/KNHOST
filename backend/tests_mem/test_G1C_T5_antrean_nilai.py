"""G1-C T5 (12-NM-03 + 12-CC-02/03 sisi server) — nilai antrean meja:

* antrean `count` tidak membawa nilai uang di baris maupun ringkasan (`sampel_saya` dulu membawa `grand_total`);
* antrean yang angkanya tidak sebanding tidak punya total: `harga_khusus` (harga satuan lintas produk) dan
  `retur_acc` (retur jual + retur beli) → `total_value is None`; antrean uang biasa (`so_acc`) tetap dijumlah;
* nilai baris boleh `None` (tanpa nilai) dan tidak dijumlah sebagai angka — dasar penyamaran G3.

Hitungan tangan: dua permintaan harga khusus, Rp 90.000/yard (kain A) dan Rp 4.500/kg (benang B) → jumlah
90.000 + 4.500 = 94.500 tidak bermakna (yard ≠ kg) ⇒ tanpa total. Dua SO menunggu ACC Rp 1.000.000 + Rp 500.000 ⇒ total 1.500.000.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
SKRG = "2026-11-28T00:00:00+00:00"


def _q(desk, qid):
    return next(q for q in desk["queues"] if q["id"] == qid)


async def test_baris_dan_antrean_boleh_tanpa_nilai():
    from services.work_desk_service import _queue, _row
    r1 = _row(ref_type="x", ref_id="1", number="1", title="a", value=None)
    r2 = _row(ref_type="x", ref_id="2", number="2", title="b", value=125000)
    assert r1["value"] is None and r2["value"] == 125000.0
    q = _queue("t", "T", "", [r1, r2])
    assert q["total_value"] == 125000.0 and q["count"] == 2        # None tidak dijumlah sebagai angka
    q2 = _queue("t", "T", "", [r2], total=False)
    assert q2["total_value"] is None and q2["count"] == 1


async def test_antrean_count_tidak_membawa_uang():
    from services.work_desk_service import _queue, _row
    rows = [_row(ref_type="x", ref_id=str(i), number=str(i), title="t", value=999999) for i in range(3)]
    q = _queue("t", "T", "", rows, value_kind="count")
    assert [r["value"] for r in q["rows"]] == [0.0, 0.0, 0.0] and q["total_value"] == 0.0 and q["count"] == 3


async def test_sampel_saya_tidak_mengirim_grand_total(klien, db, sesi, akun):
    sales = await akun("sales")
    await db.sales_orders.insert_one({
        "id": f"so_g1c_t5_{uuid.uuid4().hex[:6]}", "number": "SOS-G1C-1", "entity_id": KSC, "customer_name": "Toko Sample",
        "order_type": "sample", "status": "reserved", "sales_id": sales["id"], "created_by": sales["id"],
        "grand_total": 777000.0, "created_at": SKRG, "updated_at": SKRG})
    r = await klien.get("/api/desks/me", headers=await sesi(sales))
    assert r.status_code == 200, r.text
    q = _q(r.json(), "sampel_saya")
    assert q["count"] == 1 and q["value_kind"] == "count"
    assert q["rows"][0]["value"] == 0.0 and q["total_value"] == 0.0
    assert "777000" not in r.text


async def test_manajer_total_hanya_untuk_antrean_yang_sebanding(klien, db, sesi, akun):
    mgr = await akun("manager")
    for nama, harga, sat in (("Kain A", 90000.0, "yard"), ("Benang B", 4500.0, "kg")):
        await db.price_approvals.insert_one({
            "id": f"pra_g1c_{uuid.uuid4().hex[:6]}", "status": "pending", "entity_id": KSC, "customer_name": "Toko X",
            "product_name": nama, "requested_price": harga, "normal_price": harga * 1.2, "unit": sat,
            "created_at": SKRG, "requested_by_name": "Sales"})
    for nilai in (1000000.0, 500000.0):
        await db.sales_orders.insert_one({
            "id": f"so_g1c_t5_{uuid.uuid4().hex[:6]}", "number": f"SO-G1C5-{uuid.uuid4().hex[:12]}", "entity_id": KSC,
            "customer_name": "Toko ACC", "order_type": "regular", "status": "waiting_approval", "grand_total": nilai,
            "created_at": SKRG, "updated_at": SKRG})
    await db.purchase_returns.insert_one({"id": f"pr_g1c_{uuid.uuid4().hex[:6]}", "number": "RB-G1C-1", "entity_id": KSC,
                                          "status": "pending_approval", "supplier_name": "Pemasok", "total_amount": 300000.0,
                                          "created_at": SKRG})
    r = await klien.get("/api/desks/me", headers=await sesi(mgr))
    assert r.status_code == 200, r.text
    desk = r.json()
    hk = _q(desk, "harga_khusus")
    assert hk["count"] == 2 and hk["total_value"] is None and all(x["value"] > 0 for x in hk["rows"])   # nilai per baris tetap
    ra = _q(desk, "retur_acc")
    assert ra["count"] >= 1 and ra["total_value"] is None
    assert _q(desk, "so_acc")["total_value"] == 1500000.0
