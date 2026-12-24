"""G1-I (X1-19) — impor Excel Barang Masuk Manual: kolom Kemasan yang menyebut satuan selain yard diberi peringatan.

Angka berkas selalu dibaca sebagai yard (judul kolomnya "Total Yard"); dulu baris berkemasan "METER" lewat tanpa tanda.
"""
from __future__ import annotations

import io
from typing import Any, List

import openpyxl
import pytest

JUDUL = ["PT", "Kelompok", "Import / Lokal", "Grade", "Nama Barang", "LOT", "Warna", "Kemasan", "SUPLIER",
         "Total Qty Roll", "Total Yard", "Yard Roll 1", "Yard Roll 2"]


def _berkas(kemasan: List[Any]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Woven"
    ws.append(JUDUL)
    for i, k in enumerate(kemasan):
        ws.append(["CST", "Woven", "Lokal", "A", f"KAIN G1I19 {i}", None, "HITAM", k, "PEMASOK G1I19", 2, 100, 60, 40])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize("isi,hasil", [
    ("METER", "METER"), ("Mtr", "Mtr"), ("KG", "KG"), ("Roll 50 meter", "Roll 50 meter"),
    ("YARD", ""), ("yds", ""), ("ROLL", ""), ("Plastik", ""), ("", ""), (None, ""), ("YARD / METER", ""), (39, "")])
def test_U1_kemasan_bukan_yard(isi, hasil):
    from services.bmm_import_service import kemasan_bukan_yard
    assert kemasan_bukan_yard(isi) == hasil


@pytest.mark.anyio
async def test_U2_pratinjau_menandai_barisnya(klien, db, kepala_admin, sesi):
    from services import config_resolver
    pt = (await db.business_entities.find_one({"doc_prefix": "CST"}, {"_id": 0}))["id"]
    await db.product_categories.update_one({"name": "Woven"}, {"$set": {"kode2": "WV", "status": "active"}, "$setOnInsert": {
        "id": "cat_g1i19", "code": "WOVEN", "name": "Woven", "base_unit": "yard"}}, upsert=True)
    await db.warehouses.insert_one({"id": "wh_g1i19", "code": "G1I19", "name": "Gudang G1I19", "roles": ["storage"],
                                    "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
                                    "zones": []})
    await config_resolver.set_value("inventory.mode_adaptasi", True, scope_type="entity", scope_id=pt,
                                    reason="uji G1-I impor", actor="uji")
    r = await klien.post("/api/inventory/manual-receipts/import/preview",
                         headers=await sesi("admin@kainnusantara.id", entitas=pt), data={"warehouse_id": "wh_g1i19"},
                         files={"file": ("opname.xlsx", _berkas(["YARD", "METER", None]))})
    assert r.status_code == 200, r.text
    d = r.json()
    # Peringatan saja: ketiga baris tetap masuk, 3 × 100 yard.
    assert (d["ringkasan"]["masuk"], d["ringkasan"]["yard"]) == (3, 300), d["baris"]
    assert [b.get("kemasan_lain") for b in d["baris"]] == [None, "METER", None]
