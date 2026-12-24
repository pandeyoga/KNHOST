"""G3-A — saringan pekerjaan gudang di server (keputusan pemilik G2): barang mau dikirim, barang mau datang, dan roll.

Komputer (`/outbound/tasks`, `/inbound/tasks`) dan HP (`/wms/tasks?jenis=`) memakai aturan yang sama. Tanggal kirim dibaca
dari pesanannya, jadi perubahan tanggal langsung terlihat di tugas gudang.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio

KSC, KANDA, CST = "ent_ksc", "ent_kanda", "ent_uji_gsar"
WH, LAIN = "wh_uji_saring", "wh_uji_saring2"


def _hari(n: int) -> str:
    from services.saringan_gudang import hari_ini
    return (date.fromisoformat(hari_ini()) + timedelta(days=n)).isoformat()


# pesanan: (id, PT, isi pesanan, status tugas, gudang)
PESANAN = [
    ("telat", KSC, {"delivery_date": -3, "shipping_city": "Bandung"}, "created", WH),
    ("kini", KANDA, {"delivery_date": 0, "shipping_city": "Jakarta"}, "packing", WH),
    ("esok", CST, {"delivery_date": 1, "shipping_address": {"city": "Bandung"}}, "staging", WH),
    ("ambil", KSC, {"pickup_date": 2, "fulfillment_method": "ambil", "shipping_city": "Bandung"}, "created", WH),
    ("kosong", KANDA, {}, "created", WH),
    ("selesai", KSC, {"delivery_date": -5, "shipping_city": "Bandung"}, "dispatched", WH),
    ("tetangga", KSC, {"delivery_date": -4, "shipping_city": "Bandung"}, "created", LAIN),
]


@pytest.fixture(scope="module")
async def saring(db, akun, sesi):
    from services import location_scope
    from services.config_resolver import set_value
    await pt_uji("GSAR")
    for wid, site in ((WH, "site_sar"), (LAIN, "site_sar2")):
        await db.warehouse_sites.insert_one({"id": site, "name": site, "code": site[-4:]})
        await db.warehouses.insert_one({"id": wid, "name": f"Gudang {wid[-7:]}", "code": wid[-7:].upper(), "site_id": site, "active": True,
                                        "sharing_mode": "shared", "entity_ids": [], "city": "Bandung", "zones": [
                                            {"id": f"z_{wid}", "name": "Zona A", "racks": [{"id": f"r_{wid}", "name": "Rak 1", "levels": [
                                                {"id": f"l_{wid}", "name": "1", "bins": [{"id": f"b_{wid}", "code": f"{wid[-3:]}-01"}]}]}]}]})
    for pid, warna in (("prod_biru", "Biru"), ("prod_merah", "Merah")):
        await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {warna}", "color_name": warna, "base_unit": "meter",
                                      "unit": "meter", "status": "active", "active": True})
    for kode, pt, isi, status, wh in PESANAN:
        isi = {k: (_hari(v) if k.endswith("_date") else v) for k, v in isi.items()}
        await db.sales_orders.insert_one({"id": f"sos_{kode}", "number": f"SO-{kode}", "entity_id": pt, "customer_name": f"Toko {kode}",
                                          "status": "confirmed", "created_at": now_iso(), **isi})
        await db.wms_tasks.insert_one({"id": f"tks_{kode}", "flow_type": "outbound", "source_type": "sales_order", "status": status,
                                       "entity_id": pt, "order_id": f"sos_{kode}", "order_number": f"SO-{kode}", "product_id": "prod_biru",
                                       "warehouse_id": wh, "quantity": 5, "unit": "meter", "created_at": now_iso()})
    await db.logistics_deliveries.insert_one({"id": "dlv_sar", "order_ids": ["sos_kini"], "courier_name": "Indah Cargo", "mode": "third_party",
                                              "status": "planned", "entity_id": KANDA, "created_at": now_iso()})
    for kode, pt, hari, pemasok in (("dekat", KSC, 1, "sup_a"), ("lewat", CST, -2, "sup_b"), ("nanti", KANDA, 30, "sup_a")):
        await db.purchase_orders.insert_one({"id": f"pos_{kode}", "po_number": f"PO-{kode}", "entity_id": pt, "supplier_id": pemasok,
                                             "supplier_name": f"Pemasok {pemasok[-1].upper()}", "expected_delivery_date": _hari(hari),
                                             "warehouse_id": WH, "status": "approved", "created_at": now_iso()})
        await db.wms_tasks.insert_one({"id": f"tkm_{kode}", "flow_type": "inbound", "source_type": "purchase_order", "status": "waiting_goods",
                                       "entity_id": pt, "po_id": f"pos_{kode}", "po_number": f"PO-{kode}", "product_id": "prod_merah",
                                       "warehouse_id": WH, "quantity": 5, "unit": "meter", "created_at": now_iso()})
    for n, (pt, pid, grade, rak) in enumerate(((KSC, "prod_biru", "A", f"b_{WH}"), (KANDA, "prod_merah", "B", None), (CST, "prod_biru", "B", None))):
        await db.inventory_rolls.insert_one({
            "id": f"rs_{n}", "roll_no": f"RS-{n}", "product_id": pid, "lot": f"L{n}", "owner_entity_id": pt, "entity_id": pt, "grade": grade,
            "warehouse_id": WH, "bin_id": rak, "status": "available", "length_initial": 10.0, "length_remaining": 10.0, "length_reserved": 0.0,
            "unit": "meter", "unit_cost": 1.0, "base_unit_cost": 1.0, "created_at": now_iso(), "updated_at": now_iso()})
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji saringan gudang")
    location_scope.invalidate()
    a = await akun("warehouse", entitas=(KSC,))
    await db.users.update_one({"id": a["id"]}, {"$set": {"location_site_ids": ["site_sar"], "location_warehouse_ids": []}})
    return await sesi(a)


async def _id(klien, h, url, **param) -> list:
    r = await klien.get(f"/api{url}", params=param, headers=h)
    assert r.status_code == 200, r.text[:300]
    d = r.json()
    rows = d.get("items", d) if isinstance(d, dict) else d
    return [x["id"].split("_", 1)[1] for x in rows]


#: saringan → tugas yang harus tampil, berurutan (paling mendesak di atas)
KIRIM = [
    ({"kapan": "terlambat"}, ["telat"]),
    ({"kapan": "hari_ini"}, ["kini"]),
    ({"kapan": "besok"}, ["esok"]),
    ({"kapan": "7_hari"}, ["kini", "esok", "ambil"]),
    ({"kapan": "tanpa_tanggal"}, ["kosong"]),
    ({"kota": "bandung"}, ["telat", "esok"]),
    ({"pengantar": "kurir:Indah Cargo"}, ["kini"]),
    ({"pengantar": "ambil"}, ["ambil"]),
    ({"cari": "toko esok"}, ["esok"]),
    ({"dari": 0, "sampai": 1}, ["kini", "esok"]),
]


@pytest.mark.parametrize("saringan,harus", KIRIM)
async def test_barang_mau_dikirim_komputer_dan_hp(klien, saring, saringan, harus):
    p = {k: (_hari(v) if isinstance(v, int) else v) for k, v in saringan.items()}
    komputer = await _id(klien, saring, "/outbound/tasks", terbuka=1, urut="tanggal", **p)
    hp = await _id(klien, saring, "/wms/tasks", jenis="outbound", urut="tanggal", **p)
    assert komputer == hp == harus


async def test_tahap_tetap_bisa_disaring(klien, saring):
    assert await _id(klien, saring, "/outbound/tasks", status="staging") == ["esok"], "siap muat"
    assert await _id(klien, saring, "/outbound/tasks", status="packing", kapan="hari_ini") == ["kini"], "sedang dikemas, kirim hari ini"


async def test_tugas_membawa_tanggal_kirim(klien, saring, db):
    rows = {t["id"]: t for t in (await klien.get("/api/wms/tasks", params={"jenis": "outbound"}, headers=saring)).json()}
    t = rows["tks_telat"]
    assert (t["tanggal_kirim"], t["kota_tujuan"], t["terlambat"]) == (_hari(-3), "Bandung", True)
    assert rows["tks_kini"]["pengantar"] == "Indah Cargo" and rows["tks_ambil"]["cara_kirim"] == "ambil"
    await db.sales_orders.update_one({"id": "sos_telat"}, {"$set": {"delivery_date": _hari(5)}})
    rows = {t["id"]: t for t in (await klien.get("/api/wms/tasks", params={"jenis": "outbound"}, headers=saring)).json()}
    assert rows["tks_telat"]["tanggal_kirim"] == _hari(5) and not rows["tks_telat"]["terlambat"], "tanggal pesanan berubah → tugas ikut"
    await db.sales_orders.update_one({"id": "sos_telat"}, {"$set": {"delivery_date": _hari(-3)}})


async def test_pilihan_saringan_berisi_jumlah_di_gudangnya(klien, saring):
    r = await klien.get("/api/outbound/filter-options", headers=saring)
    assert r.status_code == 200, r.text[:200]
    d = r.json()
    assert d["total"] == 5, "selesai dan gudang lain tidak dihitung"
    assert {x["key"]: x["count"] for x in d["kapan"]} == {"terlambat": 1, "hari_ini": 1, "besok": 1, "7_hari": 3, "tanpa_tanggal": 1}
    assert {x["key"]: x["count"] for x in d["kota"]} == {"Bandung": 2, "Jakarta": 1}
    assert {x["key"]: x["label"] for x in d["pengantar"]} == {"kurir:Indah Cargo": "Indah Cargo", "ambil": "Ambil sendiri", "belum": "Belum ditentukan"}


async def test_barang_mau_datang(klien, saring):
    for url, tetap in (("/inbound/tasks", {"terbuka": 1}), ("/wms/tasks", {"jenis": "inbound"})):
        assert await _id(klien, saring, url, urut="tanggal", **tetap) == ["lewat", "dekat", "nanti"], url
        assert await _id(klien, saring, url, pemasok="sup_a", urut="tanggal", **tetap) == ["dekat", "nanti"], url
        assert await _id(klien, saring, url, kapan="terlambat", **tetap) == ["lewat"], url
    d = (await klien.get("/api/inbound/filter-options", headers=saring)).json()
    assert {x["label"]: x["count"] for x in d["pemasok"]} == {"Pemasok A": 2, "Pemasok B": 1}


async def test_saringan_roll(klien, saring):
    assert set(await _id(klien, saring, "/inventory/rolls", warna="biru")) == {"0", "2"}
    assert set(await _id(klien, saring, "/inventory/rolls", grade="B")) == {"1", "2"}
    assert await _id(klien, saring, "/inventory/rolls", warna="Biru", grade="B") == ["2"]
    assert await _id(klien, saring, "/inventory/rolls", warehouse_id=WH, bin_id=f"b_{WH}") == ["0"]
    assert set(await _id(klien, saring, "/inventory/rolls", warehouse_id=WH, bin_id="__none__")) == {"1", "2"}
    d = (await klien.get("/api/inventory/roll-filter-options", params={"warehouse_id": WH}, headers=saring)).json()
    assert [x["key"] for x in d["warna"]] == ["Biru", "Merah"] and d["grade"] == ["A", "B"]
    assert [x["label"] for x in d["rak"]][-1] == "Belum dirak"


async def test_jenis_tak_dikenal(klien, saring):
    assert (await klien.get("/api/wms/tasks", params={"jenis": "lain"}, headers=saring)).status_code == 422


async def test_urutan_tanggal():
    from services.saringan_gudang import cocok_tanggal as c
    assert c("2026-12-01", "terlambat", kini="2026-12-02") and not c("2026-12-02", "terlambat", kini="2026-12-02")
    assert c("2026-12-09", "7_hari", kini="2026-12-02") and not c("2026-12-10", "7_hari", kini="2026-12-02")
    assert not c("", dari="2026-12-01") and c("", "tanpa_tanggal")
