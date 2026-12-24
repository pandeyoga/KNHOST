"""G3-A — gudang bekerja per GUDANG, bukan per PT.

Satu gudang dipakai tiga PT. Petugasnya melihat dan mengerjakan barang ketiganya tanpa berganti PT, walau akunnya hanya
ditugaskan di satu PT; pagarnya gudang tempat kerjanya. Peran lain (sales, keuangan) tetap mengikuti PT penugasannya.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio

KSC, KANDA, CST = "ent_ksc", "ent_kanda", "ent_uji_gcst"
PTS = (KSC, KANDA, CST)
WOVEN, LAIN = "wh_uji_woven", "wh_uji_lain"


def _struktur(kode: str) -> list:
    return [{"id": f"z_{kode}", "name": "Zona A", "racks": [{"id": f"r_{kode}", "name": "Rak 1", "levels": [
        {"id": f"l_{kode}", "name": "Tingkat 1", "bins": [{"id": f"b_{kode}_{n}", "code": f"{kode}-0{n}"} for n in (1, 2)]}]}]}]


def roll(ent: str, wh: str, n: int = 1, **kw) -> dict:
    return {"id": f"rl_{ent}_{wh}_{n}", "roll_no": f"RL-{ent[-4:]}-{wh[-4:]}-{n}", "product_id": "prod_g3a", "lot": f"LOT-{ent}",
            "owner_entity_id": ent, "entity_id": ent, "warehouse_id": wh, "bin_id": kw.pop("bin_id", None), "status": "available",
            "length_initial": 50.0, "length_remaining": 50.0, "length_reserved": 0.0, "unit": "meter", "unit_cost": 10000.0,
            "base_unit_cost": 10000.0, "created_at": now_iso(), "updated_at": now_iso(), **kw}


@pytest.fixture(scope="module")
async def uji(db, akun, sesi):
    from services import location_scope
    from services.config_resolver import set_value
    await pt_uji("GCST")
    await db.warehouse_sites.insert_many([{"id": "site_a", "name": "Area A", "code": "A"}, {"id": "site_b", "name": "Area B", "code": "B"}])
    for wid, site in ((WOVEN, "site_a"), (LAIN, "site_b")):
        await db.warehouses.insert_one({"id": wid, "name": f"Gudang {wid[-5:].title()}", "code": wid[-5:].upper(), "site_id": site,
                                        "active": True, "sharing_mode": "shared", "entity_ids": [], "city": "Bandung",
                                        "zones": _struktur(wid[-5:])})
    await db.products.insert_one({"id": "prod_g3a", "sku": "G3A-1", "name": "Kain Uji", "base_unit": "meter", "unit": "meter",
                                  "harga_pokok": 10000, "price": 25000, "active": True, "status": "active"})
    from services.roll_service import rebuild_balance
    for e in PTS:
        for wh in (WOVEN, LAIN):
            await db.inventory_rolls.insert_one(roll(e, wh))
            await rebuild_balance("prod_g3a", wh, e)
        await db.wms_tasks.insert_one({"id": f"tk_{e}", "flow_type": "outbound", "source_type": "sales_order", "status": "created",
                                       "entity_id": e, "order_id": f"so_{e}", "order_number": f"SO-{e}", "product_id": "prod_g3a",
                                       "warehouse_id": WOVEN, "quantity": 50, "unit": "meter", "created_at": now_iso()})
        await db.wms_tasks.insert_one({"id": f"tkl_{e}", "flow_type": "outbound", "source_type": "sales_order", "status": "created",
                                       "entity_id": e, "order_id": f"sol_{e}", "order_number": f"SOL-{e}", "product_id": "prod_g3a",
                                       "warehouse_id": LAIN, "quantity": 50, "unit": "meter", "created_at": now_iso()})
        for p in ("so", "sol"):
            await db.sales_orders.insert_one({"id": f"{p}_{e}", "number": f"{p.upper()}-{e}", "entity_id": e, "status": "confirmed",
                                              "customer_id": f"cus_{e}", "customer_name": f"Toko {e}", "total_amount": 1250000,
                                              "items": [{"product_id": "prod_g3a", "quantity": 50, "unit": "meter", "price": 25000,
                                                         "subtotal": 1250000}], "created_at": now_iso()})
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji lingkup gudang")
    location_scope.invalidate()
    petugas = await akun("warehouse", entitas=(KSC,))
    await db.users.update_one({"id": petugas["id"]}, {"$set": {"location_site_ids": ["site_a"], "location_warehouse_ids": []}})
    return {"petugas": await sesi(petugas), "pengawas": await sesi(await akun("warehouse_admin", entitas=(KSC,))),
            "qc": await sesi(await akun("qc", entitas=(KSC,))), "sales": await sesi(await akun("sales", entitas=(KSC,))),
            "adminsales": await sesi(await akun("sales_admin", entitas=(KSC,))),
            "petugas_id": petugas["id"]}


def _pt(rows) -> set:
    return {r.get("owner_entity_id") or r.get("entity_id") for r in rows if isinstance(r, dict)}


def _isi(r):
    d = r.json()
    return d.get("items", d) if isinstance(d, dict) else d


async def test_sifat_bawaan():
    import role_registry as reg
    ya = {r for r in reg.role_ids() if reg.lingkup_kerja_of(r) == "gudang" and not reg.ROLES[r].get("custom")}
    assert ya == {"warehouse", "warehouse_admin", "qc", "md_quality"}


async def test_daftar_roll_tidak_berubah_menurut_pt(klien, uji):
    hasil = []
    for pt in (KSC, "all", ""):
        h = {**uji["petugas"], "X-Entity-Id": pt}
        r = await klien.get("/api/inventory/rolls", params={"product_id": "prod_g3a"}, headers=h)
        assert r.status_code == 200, r.text[:300]
        rows = _isi(r)
        assert _pt(rows) == set(PTS), pt
        assert {x["warehouse_id"] for x in rows} == {WOVEN}, "gudang di luar tempat kerjanya tidak ikut"
        hasil.append(sorted(x["id"] for x in rows))
    assert hasil[0] == hasil[1] == hasil[2]


async def test_tugas_ambil_semua_pt(klien, uji):
    rows = _isi(await klien.get("/api/outbound/tasks", headers=uji["petugas"]))
    assert {t["id"] for t in rows if t["id"].startswith("tk")} == {f"tk_{e}" for e in PTS}
    for e in PTS:
        assert (await klien.get(f"/api/outbound/tasks/tk_{e}/pick-list", headers=uji["petugas"])).status_code == 200
        assert (await klien.get(f"/api/outbound/tasks/tkl_{e}/pick-list", headers=uji["petugas"])).status_code == 404, "gudang lain"


async def test_rincian_pesanan_dari_gudang(klien, uji):
    """Pesanan PT lain terbuka bila barangnya ada di gudangnya; harganya tidak."""
    r = await klien.get(f"/api/sales-orders/so_{CST}", headers=uji["petugas"])
    assert r.status_code == 200, r.text[:200]
    assert "25000" not in r.text and "1250000" not in r.text, "harga jual tidak ikut"
    assert (await klien.get(f"/api/sales-orders/sol_{CST}", headers=uji["petugas"])).status_code == 404, "barangnya di gudang lain"
    assert (await klien.get(f"/api/sales-orders/sol_{CST}", headers=uji["pengawas"])).status_code == 200, "pengawas semua lokasi"


async def test_header_pt_lain_tidak_menolak(klien, uji):
    h = {**uji["petugas"], "X-Entity-Id": CST}
    assert (await klien.get("/api/outbound/tasks", headers=h)).status_code == 200


async def test_di_luar_pintu_gudang_tetap_per_pt(klien, uji):
    for h in ("petugas", "pengawas"):
        r = await klien.get("/api/purchase-orders", headers={**uji[h], "X-Entity-Id": KANDA})
        assert r.status_code == 403, "bukan pintu gudang: aturan PT biasa"


async def test_peran_lain_tetap_tertolak(klien, uji):
    for h in ("sales", "adminsales"):
        r = await klien.get(f"/api/sales-orders/so_{CST}", headers=uji[h])
        assert r.status_code in (403, 404), h
        r = await klien.get("/api/inventory/rolls", params={"product_id": "prod_g3a"}, headers={**uji[h], "X-Entity-Id": KANDA})
        assert r.status_code == 403, h
        r = await klien.get("/api/inventory/rolls", params={"product_id": "prod_g3a", "entity_id": "all"}, headers=uji[h])
        assert r.status_code == 200 and _pt(_isi(r)) <= {KSC}, h


async def test_pembantu_lingkup(uji, db):
    from entity_scope import EntityContext
    from services import lingkup_gudang as lg
    u = await db.users.find_one({"id": uji["petugas_id"]}, {"_id": 0})
    assert await lg.lingkup_gudang(u) == [WOVEN]
    ctx = EntityContext(user=u, active_entity_id=KSC, allowed_entity_ids=list(PTS), warehouse_ids=[WOVEN], lintas_pt_gudang=True,
                        pt_tugas=[KSC])
    assert await lg.boleh_di_gudang(ctx, WOVEN) and not await lg.boleh_di_gudang(ctx, LAIN)
    assert await lg.boleh_di_gudang(EntityContext(user=u, active_entity_id=KSC), LAIN), "tanpa batas gudang"
    with pytest.raises(Exception) as e:
        await lg.wajib_di_gudang(ctx, LAIN, "memuat barang")
    assert e.value.status_code == 403
    assert list(lg.pisah_per_pt([{"owner_entity_id": "a"}, {"owner_entity_id": "b"}, {"owner_entity_id": "a"}])) == ["a", "b"]
    assert lg.pt_tunggal([{"owner_entity_id": "a"}]) == "a" and lg.pt_tunggal([{"owner_entity_id": "a"}, {"owner_entity_id": "b"}]) == ""


async def test_sifat_bisa_diatur(klien, uji, db, akun, sesi, kepala_admin):
    """Peran kustom memperolehnya dari sifat peran, bukan dari namanya; peran gudang bisa dikembalikan ke per PT."""
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Penjaga Gudang", "permissions": {"inventory": ["view"], "wms": ["view"], "product": ["view"]}, "traits": {"lingkup_kerja": "gudang"}})
    assert r.status_code == 200, r.text[:300]
    rid = r.json()["id"]
    h = await sesi(await akun(rid, entitas=(KSC,)))
    assert _pt(_isi(await klien.get("/api/inventory/rolls", params={"product_id": "prod_g3a"}, headers=h))) == set(PTS)
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin, json={"traits": {"lingkup_kerja": "pt"}})
    assert r.status_code == 200, r.text[:300]
    assert _pt(_isi(await klien.get("/api/inventory/rolls", params={"product_id": "prod_g3a"}, headers=h))) == {KSC}
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin, json={"traits": {"lingkup_kerja": "semua"}})
    assert r.status_code == 400
