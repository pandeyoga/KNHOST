"""G1-I (X1-20) — roll PO yang grade-nya turun sesudah QC (pindah ke varian B) tetap muncul di pemilih roll retur beli.

Dulu pemilih hanya memuat roll produk baris PO, jadi roll yang justru paling mungkin diretur hilang sampai pengguna
mengganti produknya sendiri ke varian -B.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict

import pytest

from pembantu_bsk import roll

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
URL = "/api/purchase-returns/source-rolls"


@pytest.fixture(scope="module")
async def barang(db) -> Dict[str, Any]:
    """Satu artikel: warna 002 (varian A & B), warna 003 (varian B); roll dari satu PO dan satu roll dari PO lain."""
    t = uuid.uuid4().int % 100000
    tpl = {"id": f"ptpl_g1i20_{t}", "name": "Kain G1I20", "sku_prefix": f"KF-WV26{t:06d}-L-ABC", "axes": [],
           "status": "active"}
    await db.product_templates.insert_one(dict(tpl))
    p: Dict[str, Any] = {}
    for kunci, nomor, grade in (("A", 2, "A"), ("B", 2, "B"), ("lain", 3, "B")):
        p[kunci] = f"prod_g1i20_{t}_{kunci}"
        await db.products.insert_one({"id": p[kunci], "sku": f"{tpl['sku_prefix']}-{nomor:03d}-{grade}", "name": "Kain",
                                      "template_id": tpl["id"], "nomor_warna": nomor, "grade": grade,
                                      "base_unit": "yard", "status": "active", "price": 0})
    po, po2 = f"po_g1i20_{t}", f"po_g1i20_{t}x"
    r = {"utuh": await roll(db, KSC, "A", 50, 20_000.0, product_id=p["A"], po_id=po),
         "turun": await roll(db, KSC, "B", 40, 20_000.0, product_id=p["B"], po_id=po),
         "warna_lain": await roll(db, KSC, "B", 30, 20_000.0, product_id=p["lain"], po_id=po),
         "po_lain": await roll(db, KSC, "B", 20, 20_000.0, product_id=p["B"], po_id=po2)}
    return {"p": p, "po": po, "r": {k: v["id"] for k, v in r.items()}, "gudang": r["utuh"]["warehouse_id"]}


async def _roll_retur(klien, h, **params) -> Dict[str, Any]:
    r = await klien.get(URL, headers=h, params=params)
    assert r.status_code == 200, r.text
    return {x["roll_id"]: x for x in r.json()["rolls"]}


async def test_U1_roll_turun_grade_ikut_bila_po_disebut(klien, kepala_admin, barang):
    ada = await _roll_retur(klien, kepala_admin, product_id=barang["p"]["A"], po_id=barang["po"])
    assert set(ada) == {barang["r"]["utuh"], barang["r"]["turun"]}   # warna lain & PO lain tidak ikut
    turun = ada[barang["r"]["turun"]]
    assert (turun["product_id"], turun["grade"], turun["sku"][-6:]) == (barang["p"]["B"], "B", "-002-B")
    # Berlaku juga dari varian B-nya, dan tanpa PO tetap satu produk seperti semula.
    assert set(await _roll_retur(klien, kepala_admin, product_id=barang["p"]["B"], po_id=barang["po"])) == set(ada)
    assert set(await _roll_retur(klien, kepala_admin, product_id=barang["p"]["A"])) == {barang["r"]["utuh"]}


async def test_U2_retur_dua_baris_sesuai_varian(klien, kepala_admin, db, barang):
    """Yang dikirim layar: satu baris per produk. 50 × 20.000 + 40 × 20.000 = 1.800.000."""
    sup = f"sup_{barang['po']}"
    await db.suppliers.insert_one({"id": sup, "name": f"Pemasok {barang['po']}", "entity_id": KSC, "status": "active"})
    r = await klien.post("/api/purchase-returns", headers=kepala_admin, json={
        "supplier_id": sup, "warehouse_id": barang["gudang"], "entity_id": KSC, "reason": "cacat", "items": [
            {"product_id": barang["p"]["A"], "quantity": 50, "unit": "yard", "price": 20000,
             "roll_ids": [barang["r"]["utuh"]]},
            {"product_id": barang["p"]["B"], "quantity": 40, "unit": "yard", "price": 20000,
             "roll_ids": [barang["r"]["turun"]]}]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total_amount"] == 1_800_000 and [len(i["rolls"]) for i in d["items"]] == [1, 1]
