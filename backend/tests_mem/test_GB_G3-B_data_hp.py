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


async def test_antrean_keluar_menyebut_pelanggannya(klien, db, uji):
    await db.sales_orders.insert_one({"id": "so_hpd2", "number": "SO-HPD2", "entity_id": KSC, "status": "confirmed", "items": [],
                                      "customer_name": "Toko HPD Solo"})
    await db.wms_tasks.insert_one({"id": "wms_hpd2", "entity_id": KSC, "flow_type": "outbound", "order_id": "so_hpd2", "order_number": "SO-HPD2",
                                   "product_id": "prod_hpd1", "product_name": "Kain HPD 1", "quantity": 5.0, "picked_qty": 0.0, "unit": "yard",
                                   "warehouse_id": WH, "status": "created", "created_at": now_iso(), "updated_at": now_iso()})
    baris = (await klien.get("/api/wms/tasks", params={"jenis": "keluar"}, headers=uji["staf"])).json()
    assert [t["customer_name"] for t in baris if t["id"] == "wms_hpd2"] == ["Toko HPD Solo"]


async def test_papan_meja_gudang_menyebut_asal_tujuan_dan_isi_transfer(klien, db, uji):
    await db.warehouses.insert_one({"id": WH + "2", "name": "Gudang HP Tujuan", "code": WH + "2", "active": True, "sharing_mode": "shared",
                                    "entity_ids": [], "zones": []})
    await db.warehouse_transfers.insert_one({"id": "trn_hpd", "code": "TRF-HPD", "entity_id": KSC, "status": "waiting_approval", "notes": "",
                                             "source_warehouse_id": WH, "dest_warehouse_id": WH + "2", "requested_by": "Budi",
                                             "items": [{"product_id": "prod_hpd1", "qty": 20.0, "unit": "yard", "roll_ids": ["a", "b"]}],
                                             "created_at": now_iso(), "updated_at": now_iso()})
    papan = (await klien.get("/api/home/warehouse", headers=uji["admin"])).json()["waiting_boards"]
    baris = next(r for b in papan if b["key"] == "transfer" for r in b["rows"] if r["id"] == "trn_hpd")
    assert baris["rute"] == "Gudang HP Data ke Gudang HP Tujuan" and baris["jumlah_roll"] == 2
    # Barang antar-PT yang tetap di gudangnya bukan perpindahan tempat.
    await db.warehouse_transfers.update_one({"id": "trn_hpd"}, {"$set": {"dest_warehouse_id": WH}})
    papan = (await klien.get("/api/home/warehouse", headers=uji["admin"])).json()["waiting_boards"]
    baris = next(r for b in papan if b["key"] == "transfer" for r in b["rows"] if r["id"] == "trn_hpd")
    assert baris["rute"] == "Pindah pemilik di Gudang HP Data"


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


async def test_riwayat_absen_tidak_memuat_cuti_yang_akan_datang(klien, db, akun, sesi):
    from datetime import date, timedelta
    from services.hr_attendance_service import wib_today
    a = await akun("warehouse", entitas=(KSC,))
    uid = a["id"] if isinstance(a, dict) else (await db.users.find_one({"email": a}, {"_id": 0, "id": 1}))["id"]
    hari = date.fromisoformat(wib_today())
    await db.hr_employees.insert_one({"id": "emp_hpd", "user_id": uid, "name": "Petugas HPD", "entity_id": KSC, "status": "active"})
    await db.hr_attendance.insert_many([{"id": f"att_hpd{n}", "employee_id": "emp_hpd", "entity_id": KSC, "status": st,
                                         "date": (hari + timedelta(days=n)).isoformat()} for n, st in ((-1, "hadir"), (0, "hadir"), (9, "cuti"))])
    r = await klien.get("/api/hr/attendance/me", headers=await sesi(a))
    assert r.status_code == 200, r.text
    assert [x["id"] for x in r.json()["recent"]] == ["att_hpd0", "att_hpd-1"]


async def test_retur_tanpa_nomor_roll_dicatat_sampai_oleh_petugas_gudang(klien, db, uji):
    """Penerimaan per roll sudah memakai izin pindai gudang; barang lama tanpa nomor roll mengikuti izin yang sama."""
    dasar = {"entity_id": KSC, "status": "approved", "order_id": "", "customer_name": "Toko HPD", "created_at": now_iso()}
    barang = {"product_id": "prod_hpd1", "product_name": "Kain HPD 1", "quantity_returned": 12.0, "unit": "yard"}
    await db.sales_returns.insert_many([{**dasar, "id": "sret_hpd_tanpa", "number": "SRET-HPD1", "items": [{**barang, "roll_ids": []}]},
                                        {**dasar, "id": "sret_hpd_roll", "number": "SRET-HPD2", "items": [{**barang, "roll_ids": ["rl-x"]}]},
                                        {**dasar, "id": "sret_hpd_campur", "number": "SRET-HPD3", "items": [{**barang, "roll_ids": []}, {**barang, "roll_ids": ["rl-y"]}]}])

    async def tandai(rid, apa):
        return await klien.post(f"/api/sales-returns/{rid}/milestone", json={"milestone": apa}, headers=uji["staf"])
    for apa in ("shipped_to_store", "goods_arrived"):
        r = await tandai("sret_hpd_tanpa", apa)
        assert r.status_code == 200, r.text
    assert (await db.sales_returns.find_one({"id": "sret_hpd_tanpa"}))["goods_arrived_at"]
    assert (await tandai("sret_hpd_tanpa", "goods_arrived")).status_code == 403        # tanggal yang sudah tercatat tidak ditimpa petugas
    assert (await tandai("sret_hpd_roll", "goods_arrived")).status_code == 403          # ada nomor rollnya: lewat pindai
    assert (await tandai("sret_hpd_campur", "goods_arrived")).status_code == 403        # campuran: roll bernomornya dipindai, tanggalnya ikut terisi
    assert (await tandai("sret_hpd_tanpa", "shipped_to_customer")).status_code == 403    # kirim pengganti bukan kedatangan
