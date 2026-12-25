"""P1-E butir 6 (M-2) — pratinjau Order Makloon menyebut SEMUA isian yang akan diminta saat simpan sekaligus, dan daftarnya
sama dengan yang benar-benar ditolak server: sesudah semuanya diisi tidak ada syarat baru yang muncul."""
from __future__ import annotations

import pytest

from services import makloon_order_service as mo

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def barang(db):
    await db.product_templates.insert_one({"id": "tpl_p1e", "name": "ATHENA STRETCH", "restock_source": {"mode": "both"}})
    await db.products.insert_many([
        {"id": "p1e_bahan", "sku": "GR-1", "name": "Greige Athena", "stage": "grey", "base_unit": "yard", "entity_id": KSC},
        {"id": "p1e_jadi", "sku": "AT-1", "name": "Athena Hitam", "stage": "finished", "base_unit": "yard", "template_id": "tpl_p1e", "entity_id": KSC}])


def _isi(**x):
    return {"material_product_id": "p1e_bahan", "material_qty": 100, "entity_id": KSC,
            "steps": [{"stage_code": "celup", "process_type": "celup", "output_product_id": "p1e_jadi", "input_product_id": "p1e_bahan"}], **x}


async def test_semua_syarat_disebut_sekaligus(barang):
    r = await mo.chain_check_preview(_isi(), entity_id=KSC, can_deviate=True)
    kunci = [x["kunci"] for x in r["syarat"]]
    assert kunci == ["purpose", "manual_material_reason", "route_reason"], r["syarat"]
    assert "ATHENA STRETCH bisa dari supplier atau makloon" in r["syarat"][2]["pesan"]


async def test_syarat_hilang_sesudah_diisi_atau_memakai_resep(barang):
    isi = _isi(purpose={"kind": "stok"})
    isi["steps"][0]["recipe_id"] = "rsp_1"
    r = await mo.chain_check_preview(isi, entity_id=KSC, can_deviate=True)
    assert [x["kunci"] for x in r["syarat"]] == ["route_reason"]     # alasan jalur tetap diminta; layar menandainya terisi
    r = await mo.chain_check_preview({**isi, "pr_id": "pr_1"}, entity_id=KSC, can_deviate=True)
    assert r["syarat"] == []                                          # dari permintaan pembelian: jalur sudah diputus di sana
