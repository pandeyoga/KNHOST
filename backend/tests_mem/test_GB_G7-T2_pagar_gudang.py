"""G7-T2 — hasil potong hanya diserahkan ke gudang aktif yang melayani PT pemiliknya; pemeriksa pagar gudang menelusuri
sampai ke layanan yang memeriksanya, jadi hilangnya pagar di sana ikut tertangkap."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
AKAR = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("tujuan,kode", [("wh_ptg_nonaktif", 400), ("wh_ptg_khusus", 400), ("wh_ptg_lain", 200)])
async def test_hasil_potong_hanya_ke_gudang_aktif_yang_melayani_pemiliknya(klien, db, kepala_admin, tujuan, kode):
    for wid, isi in (("wh_ptg_asal", {}), ("wh_ptg_lain", {}), ("wh_ptg_nonaktif", {"active": False}),
                     ("wh_ptg_khusus", {"sharing_mode": "dedicated", "entity_ids": ["ent_kanda"]})):
        await db.warehouses.update_one({"id": wid}, {"$set": {"id": wid, "name": wid, "code": wid.upper(), "active": True, "sharing_mode": "shared",
                                                              "entity_ids": [], "zones": [], **isi}}, upsert=True)
    n = tujuan[7:]
    await db.sales_orders.insert_one({"id": f"so_ptg_{n}", "number": f"SO-PTG-{n}", "entity_id": "ent_ksc", "status": "confirmed", "items": [],
                                      "created_at": now_iso()})
    await db.inventory_rolls.insert_one({"id": f"roll_ptg_{n}", "roll_no": f"PTG-{n}", "product_id": "p_ptg", "owner_entity_id": "ent_ksc",
                                         "warehouse_id": "wh_ptg_asal", "status": "reserved", "reserved_ref": {"type": "sales_order", "id": f"so_ptg_{n}"},
                                         "length_initial": 2.0, "length_remaining": 2.0, "unit": "meter", "created_at": now_iso()})
    await db.wms_tasks.insert_one({"id": f"t_ptg_{n}", "task_subtype": "sample_cut", "flow_type": "outbound", "entity_id": "ent_ksc", "status": "picked",
                                   "order_id": f"so_ptg_{n}", "warehouse_id": "wh_ptg_asal", "roll_id": f"roll_ptg_{n}", "product_id": "p_ptg",
                                   "quantity": 2.0, "created_at": now_iso()})
    r = await klien.post(f"/api/cutting/tasks/t_ptg_{n}/receive", headers=kepala_admin, json={"to_warehouse_id": tujuan})
    assert r.status_code == kode, r.text[:400]
    lahir = await db.warehouse_transfers.count_documents({"cutting_task_id": f"t_ptg_{n}"})
    assert lahir == (1 if kode == 200 else 0)
    if kode != 200:
        assert not (await db.inventory_rolls.find_one({"id": f"roll_ptg_{n}"})).get("transfer_ref")


def test_pemeriksa_pagar_gudang_menelusuri_layanannya():
    spec = importlib.util.spec_from_file_location("audit_wh", AKAR / "scripts" / "audit_warehouse_scope.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    rute = '@router.post("/x")\nasync def simpan(payload, request):\n    return await svc.create(payload.warehouse_id)\n'
    berpagar = "async def _isi(b):\n    await whscope.assert_usable(b, 'e')\nasync def create(b):\n    await _isi(b)\n"
    tanpa = berpagar.replace("assert_usable", "baca")
    peta = {"palsu.py::simpan": ("palsu_service.py", "create")}
    assert m.scan_source("palsu.py", rute, peta, lambda f: berpagar) == []
    assert len(m.scan_source("palsu.py", rute, peta, lambda f: tanpa)) == 1, "pagar di layanannya hilang"
    assert len(m.scan_source("palsu.py", rute.replace("svc.create", "svc.lain"), peta, lambda f: berpagar)) == 1, "layanannya tidak lagi dipanggil"
    assert len(m.scan_source("palsu.py", rute, {}, lambda f: berpagar)) == 1, "tidak didaftarkan"
    assert m.run() == 0
