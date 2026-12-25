"""P1-B S-10 — pembagi otomatis tidak memberikan roll di draf perbaikan; begitu drafnya batal, pesanan yang menunggu diisi."""
from __future__ import annotations

from importlib import import_module

from tests_mem.pembantu_kirim import barang, buat, so_kini

_p = import_module("test_GB_P1-B_draf_perbaikan")
d, draf, roll = _p.d, _p.draf, _p.roll


async def test_pesanan_tidak_mendapat_roll_draf_perbaikan_sampai_drafnya_batal(klien, db, d):
    pid = await barang(db, d, "Katun Otomatis", rol=(50, 40))
    a, b = await roll(db, pid)
    ro = await draf(klien, d, a)
    r = await klien.post("/api/sales-orders/preview-roll-reconcile", headers=d["adm"], json={"items": [{"product_id": pid, "quantity": 45}], "entity_id": "ent_ksc"})
    dipakai = {x["roll_id"] for o in r.json()[0]["options"].values() for x in o.get("roll_lines") or []}
    assert a["id"] not in dipakai and b["id"] in dipakai
    so = (await buat(klien, d, [(pid, 90)], allow_backorder=True)).json()
    a1, b1 = await roll(db, pid)
    assert not (a1.get("reserved_ref") or a1.get("length_reserved")) and (b1["reserved_ref"] or {}).get("id") == so["id"]
    r = await klien.post(f"/api/repair-orders/{ro['id']}/cancel", headers=d["adm"], json={"reason": "nodanya sudah hilang"})
    assert r.status_code == 200, r.text
    a2, _ = await roll(db, pid)
    assert (a2.get("reserved_ref") or {}).get("id") == so["id"] and not (await so_kini(db, so["id"])).get("has_backorder")
