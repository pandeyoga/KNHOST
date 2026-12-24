"""Retur beli yang lahir otomatis dari penolakan QC ikut lini produknya (dulu kosong, sehingga hilang dari saringan lini)."""
from services import qc_service


async def test_retur_dari_qc_membawa_lini_produk(aplikasi, db):
    await db.products.insert_one({"id": "prod_uji_lini", "name": "Kain uji", "sku": "UJI-LINI", "base_unit": "yard",
                                  "line_code": "woven"})
    tugas = {"id": "tsk_uji_lini", "product_id": "prod_uji_lini", "product_name": "Kain uji", "warehouse_id": "wh_uji",
             "entity_id": "ent_ksc"}
    dok = await qc_service._create_qc_return(tugas, None, 5, "cacat tenun", "Uji")
    simpan = await db.purchase_returns.find_one({"id": dok["id"]})
    assert simpan["items"][0]["line_code"] == "woven"
    assert simpan["line_codes"] == ["woven"]
