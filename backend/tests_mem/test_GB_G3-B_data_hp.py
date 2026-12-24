"""G3-B — data yang dibaca layar HP gudang: antrean potong menyebut nama barangnya, saldo satu barang, dan profil baca surat
jalan mengikuti PT surat jalannya (bukan PT yang sedang dipilih)."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio

KSC, CST = "ent_ksc", "ent_uji_hpdt"
WH = "wh_uji_hpdata"


@pytest.fixture(scope="module")
async def uji(db, akun, sesi):
    await pt_uji("HPDT")
    await db.warehouses.insert_one({"id": WH, "name": "Gudang HP Data", "code": WH, "active": True, "sharing_mode": "shared", "entity_ids": [],
                                    "zones": []})
    await db.products.insert_many([{"id": f"prod_hpd{i}", "sku": f"HPD-{i}", "name": f"Kain HPD {i}", "base_unit": "yard", "unit": "yard",
                                    "active": True} for i in (1, 2)])
    await db.inventory_balances.insert_many([
        {"id": f"bal_hpd{i}", "product_id": f"prod_hpd{i}", "warehouse_id": WH, "owner_entity_id": KSC, "on_hand_qty": 10.0 * i,
         "available_qty": 10.0 * i, "reserved_qty": 0.0, "unit": "yard"} for i in (1, 2)])
    await db.supplier_dn_profiles.insert_many([
        {"id": f"sdp_{e}", "entity_id": e, "partner_id": "sup_hpd", "partner_name": "Pemasok HPD", "partner_type": "supplier",
         "confirmed_count": 1, "aliases": [], "updated_at": now_iso()} for e in (KSC, CST)])
    return {"admin": await sesi(await akun("warehouse_admin", entitas=(KSC,))), "staf": await sesi(await akun("warehouse", entitas=(KSC,))),
            "manajer": await sesi(await akun("manager", entitas=(KSC,)))}


async def test_saldo_satu_barang(klien, uji):
    semua = (await klien.get("/api/inventory/balances", headers=uji["staf"])).json()
    satu = (await klien.get("/api/inventory/balances", params={"product_id": "prod_hpd2"}, headers=uji["staf"])).json()
    assert {b["product_id"] for b in satu} == {"prod_hpd2"} and len(semua) > len(satu)
    assert satu == [b for b in semua if b["product_id"] == "prod_hpd2"]


async def test_antrean_potong_menyebut_nama_barang(klien, db, uji):
    await db.inventory_rolls.insert_one({"id": "rl-hpd-ptg", "roll_no": "RL-HPD-PTG", "product_id": "prod_hpd1", "owner_entity_id": KSC,
                                         "entity_id": KSC, "warehouse_id": WH, "status": "available", "length_initial": 50.0,
                                         "length_remaining": 50.0, "length_reserved": 12.0, "unit": "yard", "created_at": now_iso(),
                                         "length_reservations": [{"id": "rsv_hpd", "qty": 12.0, "status": "active",
                                                                  "ref": {"type": "sales_order", "id": "so_hpd"}}]})
    await db.sales_orders.insert_one({"id": "so_hpd", "number": "SO-HPD", "entity_id": KSC, "status": "confirmed", "items": []})
    from services.roll_service import pending_cuts
    baris = [c for c in await pending_cuts() if c["order_id"] == "so_hpd"]
    assert baris and baris[0]["product_name"] == "Kain HPD 1" and baris[0]["order_number"] == "SO-HPD"


async def test_profil_surat_jalan_mengikuti_pt_dokumen(klien, db, uji):
    daftar = (await klien.get("/api/goods-receipts/dn-profiles", headers=uji["admin"])).json()
    assert {p["entity_id"] for p in daftar if p["partner_id"] == "sup_hpd"} == {KSC, CST}
    r = await klien.patch("/api/goods-receipts/dn-profiles/sup_hpd", params={"entity_id": CST}, json={"format_notes": "PO di kolom kanan"},
                          headers=uji["admin"])
    assert r.status_code == 200, r.text[:300]
    catatan = {p["entity_id"]: p.get("format_notes") async for p in db.supplier_dn_profiles.find({"partner_id": "sup_hpd"}, {"_id": 0})}
    assert catatan == {KSC: None, CST: "PO di kolom kanan"}


async def test_profil_pt_lain_tertutup_bagi_akun_bukan_gudang(klien, uji):
    daftar = await klien.get("/api/goods-receipts/dn-profiles", headers=uji["manajer"])
    if daftar.status_code == 200:
        assert {p["entity_id"] for p in daftar.json()} <= {KSC}
    r = await klien.patch("/api/goods-receipts/dn-profiles/sup_hpd", params={"entity_id": CST}, json={"format_notes": "x"}, headers=uji["manajer"])
    assert r.status_code == 403
