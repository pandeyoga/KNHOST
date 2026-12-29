"""G3-A — petugas gudang mengerjakan barang PT mana pun di gudangnya tanpa ganti PT; PT dokumen diambil dari barangnya.

Akun petugas hanya ditugaskan di Sukacita, sedangkan gudangnya berisi barang tiga PT. Ambil → kirim, terima, pindah gudang,
barang keluar manual, dan cek mutu berjalan untuk ketiganya. Sales dan keuangan PT lain tetap tertolak, dan angka uang
tidak pernah sampai ke layar gudang.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio

KSC, KANDA, CST = "ent_ksc", "ent_kanda", "ent_uji_glpt"
PTS = (KSC, KANDA, CST)
WH, WH2, LUAR = "wh_glpt_a", "wh_glpt_b", "wh_glpt_luar"
KAIN = "prod_glpt"
#: Angka khas supaya kebocoran harga terlihat di teks jawaban mana pun.
JUAL, MODAL, BELI = 25013, 10007, 9011


def _roll(rid: str, ent: str, status: str = "available", wh: str = WH, **kw) -> dict:
    return {"id": rid, "roll_no": rid.upper(), "product_id": KAIN, "lot": f"LOT-{ent[-4:]}", "owner_entity_id": ent, "entity_id": ent,
            "warehouse_id": wh, "status": status, "length": 40.0, "length_initial": 40.0, "length_remaining": 40.0, "length_reserved": 0.0,
            "unit": "meter", "grade": "A", "unit_cost": MODAL, "base_unit_cost": MODAL, "created_at": now_iso(), "updated_at": now_iso(), **kw}


@pytest.fixture(scope="module")
async def uji(klien, kepala_admin, db, akun, sesi):
    from services import location_scope
    from services.config_resolver import set_value
    from services.roll_service import rebuild_balance
    await pt_uji("GLPT")
    for wid, site in ((WH, "site_glpt"), (WH2, "site_glpt"), (LUAR, "site_glpt2")):
        await db.warehouse_sites.update_one({"id": site}, {"$set": {"id": site, "name": site, "code": site[-5:].upper()}}, upsert=True)
        await db.warehouses.insert_one({"id": wid, "name": f"Gudang {wid[-4:]}", "code": wid[-4:].upper(), "site_id": site, "active": True,
                                        "is_active": True, "sharing_mode": "shared", "entity_ids": [], "city": "Bandung", "zones": [
                                            {"id": f"z_{wid}", "name": "Zona A", "racks": [{"id": f"r_{wid}", "name": "Rak 1", "levels": [
                                                {"id": f"l_{wid}", "name": "1", "bins": [{"id": f"b_{wid}", "code": f"{wid[-1].upper()}-01"}]}]}]}]})
    await db.products.insert_one({"id": KAIN, "sku": "GLPT-1", "name": "Kain Lintas", "base_unit": "meter", "unit": "meter", "status": "active",
                                  "active": True, "is_active": True, "price": JUAL, "harga_pokok": MODAL})
    await db.suppliers.insert_one({"id": "sup_glpt", "name": "Pemasok Lintas", "status": "active", "is_active": True})
    for e in PTS:
        so, po = f"so_glpt_{e}", f"po_glpt_{e}"
        await db.customers.insert_one({"id": f"cus_glpt_{e}", "name": f"Toko {e}", "entity_id": e, "status": "active", "addresses": [
            {"id": f"adr_glpt_{e}", "label": "Toko", "recipient_name": f"Toko {e}", "phone": "6281200000001", "address": "Jl. Uji No. 1", "city": "Bandung", "is_default": True}]})
        await db.sales_orders.insert_one({"id": so, "number": f"SO-GLPT-{e}", "entity_id": e, "customer_id": f"cus_glpt_{e}",
                                          "customer_name": f"Toko {e}", "status": "confirmed", "total_amount": JUAL * 40, "items": [
                                              {"product_id": KAIN, "product_name": "Kain Lintas", "quantity": 40.0, "unit": "meter", "base_quantity": 40.0,
                                               "base_unit": "meter", "price": JUAL, "subtotal": JUAL * 40}], "created_at": now_iso()})
        await db.wms_tasks.insert_one({"id": f"tk_glpt_{e}", "flow_type": "outbound", "source_type": "sales_order", "status": "created",
                                       "quantity": 40.0, "picked_qty": 0.0, "shipped_qty": 0.0, "order_id": so, "order_number": f"SO-GLPT-{e}",
                                       "product_id": KAIN, "product_name": "Kain Lintas", "sku": "GLPT-1", "warehouse_id": WH, "entity_id": e,
                                       "unit": "meter", "scan_log": [], "created_at": now_iso()})
        await db.inventory_rolls.insert_one(_roll(f"rl_jual_{e}", e, "committed", reserved_ref={"type": "sales_order", "id": so},
                                                  rfid_tag_id=f"tag_glpt_{e}"))
        await db.rfid_tags.insert_one({"id": f"tag_glpt_{e}", "epc": f"E2GLPT{e.upper()}", "status": "active", "roll_id": f"rl_jual_{e}",
                                       "entity_id": e, "warehouse_id": WH})
        for n in range(4):
            await db.inventory_rolls.insert_one(_roll(f"rl_stok_{e}_{n}", e))
        await db.inventory_rolls.insert_one(_roll(f"rl_luar_{e}", e, wh=LUAR))
        await db.purchase_orders.insert_one({"id": po, "po_number": f"PO-GLPT-{e}", "entity_id": e, "status": "approved", "supplier_id": "sup_glpt",
                                             "supplier_name": "Pemasok Lintas", "warehouse_id": WH, "tax_mode": "non_ppn", "items": [
                                                 {"line_id": "L1", "product_id": KAIN, "sku": "GLPT-1", "product_name": "Kain Lintas", "unit": "meter",
                                                  "quantity": 60.0, "price": BELI, "discount_percent": 0.0, "subtotal": BELI * 60, "line_total": BELI * 60,
                                                  "received_qty": 0.0}], "total_amount": BELI * 60, "net_subtotal": BELI * 60, "ppn_amount": 0.0,
                                             "grand_total": BELI * 60, "timeline": [], "created_at": now_iso()})
        await db.wms_tasks.insert_one({"id": f"tm_glpt_{e}", "flow_type": "inbound", "status": "qc_check", "po_id": po, "po_number": f"PO-GLPT-{e}",
                                       "product_id": KAIN, "product_name": "Kain Lintas", "sku": "GLPT-1", "warehouse_id": WH, "entity_id": e,
                                       "quantity": 60.0, "expected_qty": 60.0, "received_qty": 60.0, "unit": "meter", "legacy_in_flight": True,
                                       "supplier_dn_number": f"SJ-{e}", "created_at": now_iso()})
        for w in (WH, LUAR):
            await rebuild_balance(KAIN, w, e)
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji lintas PT gudang")
    location_scope.invalidate()

    async def di_lokasi(peran):
        a = await akun(peran, entitas=(KSC,))
        await db.users.update_one({"id": a["id"]}, {"$set": {"location_site_ids": ["site_glpt"], "location_warehouse_ids": []}})
        return await sesi(a)
    # Peran bawaan Finance memang lintas PT; yang diuji di sini orang keuangan yang dibatasi ke satu PT.
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={"label": "Keuangan Satu PT", "base_role": "finance",
                                                                          "description": "peran uji", "cross_entity": False})
    assert r.status_code == 200, r.text
    keuangan = (r.json().get("role") or r.json())["id"]
    return {"petugas": await di_lokasi("warehouse"), "kepala": await sesi(await akun("warehouse_admin", entitas=(KSC,))),
            "qc": await di_lokasi("qc"), "sales": await sesi(await akun("sales", entitas=(KSC,))),
            "keuangan": await sesi(await akun(keuangan, entitas=(KSC,))), "admin": await sesi(await akun("admin", entitas=PTS))}


def _angka(isi):
    """Semua angka di badan jawaban (id acak yang kebetulan memuat deret angka yang sama tidak ikut)."""
    if isinstance(isi, dict):
        isi = list(isi.values())
    if isinstance(isi, list):
        for x in isi:
            yield from _angka(x)
    elif isinstance(isi, (int, float)) and not isinstance(isi, bool):
        yield round(float(isi), 2)


def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


async def _seimbang(db, ent: str, **q) -> int:
    rows = await db.journal_entries.find({"entity_id": ent, **q}, {"_id": 0}).to_list(None)
    for je in rows:
        assert round(sum(float(x.get("debit") or 0) for x in je["lines"]), 2) == round(sum(float(x.get("credit") or 0) for x in je["lines"]), 2) > 0
    return len(rows)


@pytest.mark.parametrize("ent", PTS)
async def test_ambil_lalu_kirim(klien, db, uji, ent):
    h = uji["petugas"]
    t = _ok(await klien.post(f"/api/outbound/tasks/tk_glpt_{ent}/scan-pick", params={"roll_id": f"RL_JUAL_{ent}".upper()}, headers=h))
    assert t["status"] == "packing" and t["entity_id"] == ent
    from tests_mem import pembantu_kirim as pk
    d = {"h_gdg": h, "h_log": uji["admin"], "wid": WH}      # PP-03 (A08): lewat truknya
    x = await pk.kirim_muatan(klien, d, t["order_id"], h=h)
    r = _ok(x)
    assert r["shipments"][0]["entity_id"] == ent, "surat jalan milik PT pesanannya"
    assert not {MODAL, JUAL} & set(_angka(x.r.json())), "jawaban yang dilihat petugas gudang"
    assert await _seimbang(db, ent) >= 1, "jurnal keluar barang di buku PT-nya"
    roll = await db.inventory_rolls.find_one({"id": f"rl_jual_{ent}"}, {"_id": 0})
    assert roll["owner_entity_id"] == ent and roll["status"] not in ("available", "committed", "picked")


@pytest.mark.parametrize("ent", PTS)
async def test_terima_barang(klien, db, uji, ent):
    r = await klien.post(f"/api/inbound/tasks/tm_glpt_{ent}/complete", headers=uji["petugas"], json={})
    _ok(r)
    assert BELI not in set(_angka(r.json())), "harga beli tidak ikut"
    lahir = await db.inventory_rolls.find({"product_id": KAIN, "warehouse_id": WH, "length_initial": 60.0, "owner_entity_id": ent},
                                          {"_id": 0}).to_list(None)
    assert len(lahir) == 1, "roll baru milik PT pesanan pembeliannya"
    po = await db.purchase_orders.find_one({"id": f"po_glpt_{ent}"}, {"_id": 0})
    assert po["items"][0]["received_qty"] == 60.0
    assert await _seimbang(db, ent, source_type="goods_receipt") >= 1


async def test_pindah_gudang_dipecah_per_pt(klien, db, uji):
    items = [{"product_id": KAIN, "qty": 40.0, "unit": "meter", "roll_ids": [f"rl_stok_{e}_0"]} for e in PTS]
    d = _ok(await klien.post("/api/transfers", headers=uji["petugas"], json={
        "source_warehouse_id": WH, "dest_warehouse_id": WH2, "items": items, "reason": "Pindah rak penuh", "requested_by": "Uji"}))
    assert sorted(x["entity_id"] for x in d["pecahan"]) == sorted(PTS)
    for x in d["pecahan"]:
        t = await db.warehouse_transfers.find_one({"id": x["id"]}, {"_id": 0})
        assert t["entity_id"] == x["entity_id"] and [r for i in t["items"] for r in i["roll_ids"]] == [f"rl_stok_{x['entity_id']}_0"]


async def test_roll_gudang_lain_tertolak(klien, uji):
    r = await klien.post("/api/transfers", headers=uji["petugas"], json={
        "source_warehouse_id": LUAR, "dest_warehouse_id": WH, "requested_by": "Uji",
        "items": [{"product_id": KAIN, "qty": 40.0, "unit": "meter", "roll_ids": [f"rl_luar_{KSC}"]}]})
    assert r.status_code in (403, 404), "gudangnya bukan tempat kerja akun ini, walau PT-nya sama"


async def test_barang_keluar_manual_dipecah_per_pt(klien, db, uji):
    from services.config_resolver import set_value
    for e in PTS:   # pintu Barang Keluar Manual hanya terbuka di PT bermode adaptasi
        await set_value("inventory.mode_adaptasi", True, scope_type="entity", scope_id=e, actor="Uji", reason="uji barang keluar manual")
    d = _ok(await klien.post("/api/inventory/manual-issues", headers=uji["petugas"], json={
        "warehouse_id": WH, "tujuan": "sampel", "recipient_name": "Bagian Contoh", "note": "Contoh untuk pameran",
        "lines": [{"roll_id": f"rl_stok_{e}_1", "qty": 40.0} for e in PTS]}))
    assert sorted(x["entity_id"] for x in d["pecahan"]) == sorted(PTS), d
    for x in d["pecahan"]:
        doc = await db.manual_issues.find_one({"id": x["id"]}, {"_id": 0})
        assert [ln["roll_id"] for ln in doc["lines"]] == [f"rl_stok_{x['entity_id']}_1"], "hanya roll milik PT dokumennya"


async def test_periksa_mutu_dipecah_per_pt(klien, db, uji):
    d = _ok(await klien.post("/api/inspections/qc-4point", headers=uji["qc"], json={"roll_ids": [f"rl_stok_{e}_2" for e in PTS]}))
    assert sorted(x["entity_id"] for x in d["pecahan"]) == sorted(PTS)
    rows = _ok(await klien.get("/api/inspections", headers=uji["qc"]))
    rows = rows.get("items") or rows.get("rows") or rows
    assert {x["id"] for x in d["pecahan"]} <= {x["id"] for x in rows}, "satu daftar untuk semua PT"


async def test_retur_beli_dipecah_per_pt(klien, db, uji):
    r = await klien.post("/api/purchase-returns", headers=uji["petugas"], json={
        "supplier_id": "sup_glpt", "warehouse_id": WH, "reason": "cacat", "items": [
            {"product_id": KAIN, "quantity": 80.0, "unit": "meter", "roll_ids": [f"rl_stok_{e}_3" for e in (KSC, KANDA)]}]})
    d = _ok(r)
    assert sorted(x["entity_id"] for x in d["pecahan"]) == sorted((KSC, KANDA)) and MODAL not in set(_angka(d))
    for x in d["pecahan"]:
        doc = await db.purchase_returns.find_one({"id": x["id"]}, {"_id": 0})
        assert [(i["roll_ids"], i["quantity"]) for i in doc["items"]] == [([f"rl_stok_{x['entity_id']}_3"], 40.0)]
    r = await klien.post("/api/purchase-returns", headers=uji["petugas"], json={
        "supplier_id": "sup_glpt", "warehouse_id": WH, "items": [{"product_id": KAIN, "quantity": 5.0, "unit": "meter"}]})
    assert r.status_code == 200 and r.json()["entity_id"] == KSC, "tanpa roll: PT penugasan akunnya"


async def test_antrean_potong_gudang_tempat_kerja(klien, db, uji):
    for wh, e in ((WH, KANDA), (LUAR, KSC)):
        await db.inventory_rolls.insert_one(_roll(f"rl_potong_{wh}", e, wh=wh, length_reserved=5.0, length_reservations=[
            {"id": f"rsv_{wh}", "qty": 5.0, "status": "reserved", "ref": {"type": "sales_order", "id": f"so_glpt_{e}"}}]))
    rows = _ok(await klien.get("/api/inventory/pending-cuts", headers=uji["petugas"]))["items"]
    assert {x["roll_id"] for x in rows} == {f"rl_potong_{WH}"}, "barang PT lain di gudangnya, bukan barang PT-nya di gudang lain"
    r = await klien.post(f"/api/inventory/rolls/rl_potong_{LUAR}/reservations/rsv_{LUAR}/cut", headers=uji["petugas"],
                         json={"actual_length": 5.0, "waste": 0})
    assert r.status_code in (403, 404), r.text[:200]


async def test_roll_tak_pernah_berpindah_pemilik(db, uji):
    async for r in db.inventory_rolls.find({"id": {"$regex": "^rl_(jual|stok|luar)_"}}, {"_id": 0, "id": 1, "owner_entity_id": 1}):
        assert r["owner_entity_id"] in r["id"], r


async def test_sales_dan_keuangan_pt_lain_tertolak(klien, uji):
    for h in ("sales", "keuangan"):
        for url in (f"/api/sales-orders/so_glpt_{KANDA}", f"/api/outbound/tasks/tk_glpt_{KANDA}/pick-list"):
            assert (await klien.get(url, headers=uji[h])).status_code in (403, 404), (h, url)
        r = await klien.get("/api/inventory/rolls", params={"product_id": KAIN}, headers={**uji[h], "X-Entity-Id": KANDA})
        assert r.status_code == 403, h
        r = await klien.post("/api/transfers", headers=uji[h], json={
            "source_warehouse_id": WH, "dest_warehouse_id": WH2, "requested_by": "Uji",
            "items": [{"product_id": KAIN, "qty": 40.0, "unit": "meter", "roll_ids": [f"rl_stok_{KANDA}_3"]}]})
        assert r.status_code in (400, 403, 404, 409), h


async def test_konteks_login(klien, uji):
    d = _ok(await klien.get("/api/auth/context", headers=uji["petugas"]))
    assert d["lingkup_gudang"] is True and d["can_switch_entity"] is False
    assert set(PTS) <= {e["id"] for e in d["entities"]} and d["allowed_entity_ids"] == [KSC], "penugasannya sendiri tidak berubah"
    d = _ok(await klien.get("/api/auth/context", headers=uji["sales"]))
    assert not d["lingkup_gudang"] and {e["id"] for e in d["entities"]} == {KSC}


#: Pintu yang dibuka layar gudang sehari-hari (komputer dan HP).
LAYAR = ["/products", "/dashboard", "/inventory/rolls", "/inventory/roll-groups", "/inventory/balances", "/inventory/movement-report/rows", "/outbound/tasks",
         "/inbound/tasks", "/wms/tasks", "/wms/tasks?jenis=inbound", "/wms/tasks?jenis=outbound", "/shipments", "/logistics/board", "/transfers",
         "/warehouses", "/lots", "/goods-receipts", "/inspections", "/cycle-count/sessions", "/purchase-returns", "/sales-returns", "/bs/stok",
         "/purchase-orders", "/sales-orders", "/product-templates", "/suppliers", "/supplier-items", "/suppliers/sup_glpt"]


@pytest.mark.parametrize("peran", ["petugas", "kepala", "qc"])
async def test_tidak_ada_harga_di_layar_gudang(klien, uji, peran):
    dibuka = 0
    rinci = [f"/sales-orders/so_glpt_{e}" for e in PTS] + [f"/purchase-orders/po_glpt_{e}" for e in PTS] + [f"/inventory/rolls/rl_stok_{KANDA}_0"]
    for url in LAYAR + rinci:
        r = await klien.get(f"/api{url}", headers=uji[peran])
        assert r.status_code < 500, (url, r.text[:200])
        if r.status_code != 200:
            continue
        dibuka += 1
        terlihat = set(_angka(r.json()))
        for angka in (JUAL, MODAL, BELI, JUAL * 40, MODAL * 40, BELI * 60):
            assert angka not in terlihat, f"{url} memuat {angka}"
    assert dibuka >= 10


def test_penyamaran_gudang_menurut_isian():
    """Uang tertutup walau isiannya belum didaftarkan; jumlah barang, persen pajak, dan pilihan formulir tetap terbaca."""
    from services import nominal
    assert nominal.saring_gudang("/api/purchase-orders") and not nominal.saring_gudang("/api/purchase-orders/status-counts")
    d = nominal.samarkan_gudang({
        "net_subtotal": 540660, "approval_amount": 540660, "harga_kontrak": 9011, "advance_balance": 7500000, "ppn_rate": 12, "total": 40,
        "quantity": 40, "peringatan": [{"kode": "SELISIH_BUKU", "nilai": 240}], "items": [{"nilai": 9011, "value": 6}],
        "roll_count": {"missing_adjustments": {"rl_x": {"qty": 5, "value": -271054}}, "ops": {"scan_x": {"journal": {"amount_signed": -19008}, "result": {"value": -19008}}}}})
    for k in ("net_subtotal", "approval_amount", "harga_kontrak", "advance_balance"):
        assert d[k] == nominal.reg.MASK, k
    assert (d["ppn_rate"], d["total"], d["quantity"], d["peringatan"][0]["nilai"]) == (12, 40, 40, 240)
    assert d["items"] == [{"nilai": nominal.reg.MASK, "value": 6}]
    assert d["roll_count"] == {"missing_adjustments": {"rl_x": {"qty": 5, "value": nominal.reg.MASK}}}


async def test_peran_lain_tetap_melihat_harga(klien, uji):
    r = await klien.get(f"/api/sales-orders/so_glpt_{KSC}", headers=uji["admin"])
    assert r.status_code == 200 and JUAL in set(_angka(r.json()))
    r = await klien.get(f"/api/sales-orders/so_glpt_{KSC}", headers=uji["keuangan"])
    assert r.status_code == 200 and JUAL in set(_angka(r.json()))


async def test_isi_rak(klien, db, uji):
    """"Isi gudang" = rak berisi ÷ jumlah rak; roll tanpa rak disebut terpisah."""
    await db.inventory_rolls.update_one({"id": f"rl_stok_{KSC}_3"}, {"$set": {"bin_id": f"b_{WH}"}})
    rows = _ok(await klien.get("/api/reports/warehouse-utilization", headers=uji["admin"]))
    rows = rows.get("items", rows) if isinstance(rows, dict) else rows
    w = next(x for x in rows if x["warehouse_id"] == WH)
    assert (w["rak_terisi"], w["rak_total"]) == (1, 1) and w["roll_belum_dirak"] == w["roll_total"] - 1 > 0
    assert w["utilization_pct"] == 100
