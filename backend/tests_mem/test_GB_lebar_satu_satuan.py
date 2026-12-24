"""Lebar kain: master produk menyimpan METER, layar dan rumus inspeksi memakai CM. Satu pintu ubah di `uom_service`."""
import pytest

from services import catalog_rules, inspection_service as ins, qc_inspection_service as qci
from services.uom_service import lebar_cm, lebar_meter, product_kg_per_meter


@pytest.mark.parametrize("isi, meter, cm", [
    (150, 1.5, 150.0), ("150 cm", 1.5, 150.0), ("147,5", 1.475, 147.5), (1.48, 1.48, 148.0), ("1,83", 1.83, 183.0),
    (0, None, None), (None, None, None), ("", None, None), ("lebar", None, None), (-5, None, None), ("nan", None, None), ("inf", None, None)])
def test_ubah_satuan(isi, meter, cm):
    assert (lebar_meter(isi), lebar_cm(isi)) == (meter, cm)


def test_varian_dari_pilihan_lebar_tersimpan_meter():
    """Dulu pilihan 150 cm tersimpan 150 meter, sehingga berat per meter menjadi 100 kali lipat."""
    induk = {"name": "Kain Uji", "axes": [{"key": "lebar", "label": "Lebar", "options": [{"code": "150", "label": "150 cm", "value": ""}]}]}
    barang = {"variant_attrs": {"lebar": "150 cm"}, "gramasi": 200}
    catalog_rules.combination(induk, barang)
    assert barang["lebar"] == 1.5
    assert product_kg_per_meter(barang) == pytest.approx(0.3)


async def test_spk_dan_layar_qc_menyebut_lebar_dalam_cm(db):
    await db.products.insert_one({"id": "p_lebar", "sku": "LB-1", "name": "Kain Lebar", "gramasi": 200, "lebar": 1.48, "status": "active"})
    roll = {"id": "roll_lebar", "roll_no": "RL-LB-1", "product_id": "p_lebar", "status": "available", "length_initial": 50,
            "length_remaining": 50, "unit": "meter"}
    await db.inventory_rolls.insert_one(dict(roll))
    assert (await ins._lines_from_rolls([roll]))[0]["width_standard"] == 148.0


async def test_poin_per_100_yard_persegi_pada_spk_lama(db):
    """10 poin di 50 yard kain 148 cm = 12,36. Memakai 1,48 seolah cm menjadi 1.235,68."""
    await db.inspections.insert_one({"id": "ins_lama", "lines": [{"id": "l1", "width_standard": 1.48}, {"id": "l2", "width_standard": None}]})
    lebar = [ln["width_standard"] for ln in (await ins.get_one("ins_lama"))["lines"]]
    assert lebar == [148.0, None]
    assert ins.stdrt_points(10, 50, lebar[0]) == 12.36
    assert qci.lebar_cm is lebar_cm
