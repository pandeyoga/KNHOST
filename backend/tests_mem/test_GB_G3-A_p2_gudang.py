"""G3-A putaran 2 — pagar gudang di semua pintu yang membuka barang: cek muat, retur beli, cetakan, daftar roll, putusan
barang retur, gudang khusus satu PT, dan kabar giliran. Angka uang tidak sampai ke orang gudang lewat kabar atau unduhan.

Dua lokasi: `petugas` bekerja di lokasi 1, `luar` di lokasi 2, `kosong` belum punya gudang. Peran yang tidak dibatasi gudang
(sales, MD, Admin) tetap bekerja seperti semula.
"""
from __future__ import annotations

import re

import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio

KSC, KANDA, CST = "ent_ksc", "ent_kanda", "ent_uji_gp2t"
PTS = (KSC, KANDA, CST)
WH, WH2, LUAR, KHUSUS = "wh_gp2_a", "wh_gp2_b", "wh_gp2_luar", "wh_gp2_khusus"
KAIN = "prod_gp2"
JUAL, MODAL = 25013, 10007
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8cfc000000301010018dd8db00000000049454e44ae426082")


def _roll(rid: str, ent: str, status: str = "available", wh: str = WH, **kw) -> dict:
    return {"id": rid, "roll_no": rid.upper(), "product_id": KAIN, "lot": f"LOT-{ent[-4:]}", "owner_entity_id": ent, "entity_id": ent,
            "warehouse_id": wh, "status": status, "length": 40.0, "length_initial": 40.0, "length_remaining": 40.0, "length_reserved": 0.0,
            "unit": "meter", "grade": "A", "unit_cost": MODAL, "base_unit_cost": MODAL, "created_at": now_iso(), "updated_at": now_iso(), **kw}


def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


@pytest.fixture(scope="module")
async def uji(klien, kepala_admin, db, akun, sesi):
    from services import location_scope
    from services.config_resolver import set_value
    from services.roll_service import rebuild_balance
    await pt_uji("GP2T")
    for wid, site, khusus in ((WH, "site_gp2", None), (WH2, "site_gp2", None), (LUAR, "site_gp2_dua", None), (KHUSUS, "site_gp2", KANDA)):
        await db.warehouse_sites.update_one({"id": site}, {"$set": {"id": site, "name": site, "code": site[-5:].upper()}}, upsert=True)
        await db.warehouses.insert_one({"id": wid, "name": f"Gudang {wid[-4:]}", "code": wid[-4:].upper(), "site_id": site, "active": True,
                                        "is_active": True, "sharing_mode": "dedicated" if khusus else "shared", "entity_ids": [khusus] if khusus else [],
                                        "city": "Bandung", "zones": [{"id": f"z_{wid}", "name": "Zona A", "racks": [{"id": f"r_{wid}", "name": "Rak 1", "levels": [
                                            {"id": f"l_{wid}", "name": "1", "bins": [{"id": f"b_{wid}", "code": f"{wid[-1].upper()}-01"}]}]}]}]})
    await db.products.insert_one({"id": KAIN, "sku": "GP2-1", "name": "Kain Pagar", "base_unit": "meter", "unit": "meter", "status": "active",
                                  "active": True, "is_active": True, "price": JUAL, "harga_pokok": MODAL})
    await db.suppliers.insert_one({"id": "sup_gp2", "name": "Pemasok Pagar", "status": "active", "is_active": True})
    for e in PTS:
        so = f"so_gp2_{e}"
        await db.customers.insert_one({"id": f"cus_gp2_{e}", "name": f"Toko {e}", "entity_id": e, "status": "active"})
        await db.sales_orders.insert_one({"id": so, "number": f"SO-GP2-{e}", "entity_id": e, "customer_id": f"cus_gp2_{e}",
                                          "customer_name": f"Toko {e}", "status": "confirmed", "total_amount": JUAL * 40, "items": [
                                              {"product_id": KAIN, "product_name": "Kain Pagar", "quantity": 40.0, "unit": "meter", "base_quantity": 40.0,
                                               "base_unit": "meter", "price": JUAL, "subtotal": JUAL * 40}], "created_at": now_iso(), "updated_at": now_iso()})
        await db.wms_tasks.insert_one({"id": f"tk_gp2_{e}", "flow_type": "outbound", "source_type": "sales_order", "status": "packing",
                                       "quantity": 40.0, "picked_qty": 40.0, "shipped_qty": 0.0, "order_id": so, "order_number": f"SO-GP2-{e}",
                                       "product_id": KAIN, "product_name": "Kain Pagar", "sku": "GP2-1", "warehouse_id": WH, "entity_id": e,
                                       "unit": "meter", "scan_log": [], "created_at": now_iso()})
        await db.inventory_rolls.insert_one(_roll(f"r2_jual_{e}", e, "picked", reserved_ref={"type": "sales_order", "id": so}))
        for n in range(6):
            await db.inventory_rolls.insert_one(_roll(f"r2_stok_{e}_{n}", e))
        await db.inventory_rolls.insert_one(_roll(f"r2_luar_{e}", e, wh=LUAR))
        await db.purchase_orders.insert_one({"id": f"po_gp2_{e}", "po_number": f"PO-GP2-{e}", "entity_id": e, "status": "completed",
                                             "supplier_id": "sup_gp2", "supplier_name": "Pemasok Pagar", "warehouse_id": WH, "items": [
                                                 {"line_id": "L1", "product_id": KAIN, "quantity": 400.0, "received_qty": 400.0, "unit": "meter", "price": 9011}],
                                             "total_amount": 9011 * 400, "timeline": [], "created_at": now_iso()})
        for n, wh in ((1, WH), (2, LUAR)):
            await db.material_reservations.insert_one({"id": f"mr_gp2_{e}_{n}", "number": f"RB-{e}-{n}", "owner_entity_id": e, "product_id": KAIN,
                                                       "source_warehouse_id": wh, "qty": 5.0, "locked_qty": 0.0, "status": "active", "created_at": now_iso()})
        rid = f"rt_gp2_{e}"
        await db.sales_returns.insert_one({"id": rid, "number": f"RT-GP2-{e}", "entity_id": e, "customer_id": f"cus_gp2_{e}", "status": "approved",
                                           "flow": "", "total_amount": JUAL * 10, "items": [{"product_id": KAIN, "quantity": 10.0, "unit": "meter", "price": JUAL,
                                                                                               "roll_ids": []}], "created_at": now_iso()})
        await db.inventory_rolls.insert_one(_roll(f"r2_retur_{e}", e, "quarantine", return_id=rid, origin_type="return"))
        await db.contra_bons.insert_one({"id": f"cb_gp2_{e}", "number": f"KB-GP2-{e}", "entity_id": e, "supplier_id": "sup_gp2",
                                         "supplier_name": "Pemasok Pagar", "status": "approved", "total_amount": 46953000, "items": [], "bills": [],
                                         "created_at": now_iso()})
        await db.interco_returns.insert_one({"id": f"ir_gp2_{e}", "number": f"RI-GP2-{e}", "entity_id": e, "status": "approved", "items": [],
                                             "grand_total": 46953000, "created_at": now_iso()})
        for w in (WH, LUAR):
            await rebuild_balance(KAIN, w, e)
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji pagar gudang")
    location_scope.invalidate()

    async def orang(peran, ents, sites=None):
        a = await akun(peran, entitas=ents)
        if sites is not None:
            await db.users.update_one({"id": a["id"]}, {"$set": {"location_site_ids": sites, "location_warehouse_ids": []}})
        return {**(await sesi(a)), "_id": a["id"]}
    return {"petugas": await orang("warehouse", (KSC,), ["site_gp2"]), "luar": await orang("warehouse", (KANDA,), ["site_gp2_dua"]),
            "kosong": await orang("warehouse", (KSC,), []), "kepala": await orang("warehouse_admin", (KSC, KANDA)),
            "qc": await orang("qc", (KSC,), ["site_gp2"]), "sales": await orang("sales", (KSC,)), "md": await orang("md", (KSC,)),
            "sales_admin": await orang("sales_admin", (KSC,)), "admin": await orang("admin", PTS)}


def _h(uji, siapa):
    return {k: v for k, v in uji[siapa].items() if k != "_id"}


# ─── 3 · cek muat ─────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("siapa", ["luar", "kosong"])
@pytest.mark.parametrize("ent", [KSC, KANDA])
async def test_cek_muat_tanpa_gudang_dicari_dari_barangnya(klien, db, uji, siapa, ent):
    r = await klien.post(f"/api/outbound/so/so_gp2_{ent}/loading-check/start", headers=_h(uji, siapa))
    assert r.status_code in (403, 404), r.text[:200]
    assert not await db.rfid_verify_sessions.count_documents({"order_id": f"so_gp2_{ent}"})


async def test_cek_muat_di_gudangnya_sendiri(klien, uji):
    d = _ok(await klien.post(f"/api/outbound/so/so_gp2_{CST}/loading-check/start", headers=_h(uji, "petugas")))
    assert d["warehouse_id"] == WH, "gudang muat diisi dari tempat barangnya"
    for siapa in ("luar", "kosong"):
        r = await klien.post(f"/api/outbound/loading-check/{d['id']}/complete", headers=_h(uji, siapa), json={})
        assert r.status_code in (403, 404), r.text[:200]


# ─── 4 · retur beli ───────────────────────────────────────────────────────────────────────────────────────────────

def _retur(roll, **kw):
    return {"supplier_id": "sup_gp2", "warehouse_id": WH, "reason": "cacat", "items": [
        {"product_id": KAIN, "quantity": 40.0, "unit": "meter", "roll_ids": [roll]}], **kw}


@pytest.mark.parametrize("isian", [{"entity_id": KSC}, {"entity_id": KANDA}, {"po_id": f"po_gp2_{KSC}"}, {"po_id": f"po_gp2_{CST}"}])
async def test_retur_beli_dari_gudang_lain_tertolak(klien, db, uji, isian):
    n = await db.purchase_returns.count_documents({})
    r = await klien.post("/api/purchase-returns", headers=_h(uji, "luar"), json=_retur(f"r2_stok_{KSC}_0", **isian))
    assert r.status_code in (403, 404), r.text[:200]
    assert await db.purchase_returns.count_documents({}) == n


@pytest.mark.parametrize("isian", [{"entity_id": KANDA}, {"po_id": f"po_gp2_{CST}"}])
async def test_retur_beli_roll_harus_milik_pt_dokumennya(klien, db, uji, isian):
    n = await db.purchase_returns.count_documents({})
    r = await klien.post("/api/purchase-returns", headers=_h(uji, "petugas"), json=_retur(f"r2_stok_{KSC}_0", **isian))
    assert r.status_code == 400, r.text[:300]
    assert await db.purchase_returns.count_documents({}) == n


async def test_retur_beli_sah_tetap_jalan(klien, uji):
    d = _ok(await klien.post("/api/purchase-returns", headers=_h(uji, "petugas"), json=_retur(f"r2_stok_{CST}_0", po_id=f"po_gp2_{CST}")))
    assert d["entity_id"] == CST


async def test_retur_beli_gagal_di_pt_kedua_tidak_meninggalkan_sisa(klien, db, uji, monkeypatch):
    from services import purchase_return_service as svc
    asli, kali = svc.create_purchase_return, []

    async def macet(*a, **k):
        kali.append(1)
        if len(kali) == 2:
            raise ValueError("pemasok sedang ditahan")
        return await asli(*a, **k)
    monkeypatch.setattr(svc, "create_purchase_return", macet)
    n = await db.purchase_returns.count_documents({})
    r = await klien.post("/api/purchase-returns", headers=_h(uji, "petugas"), json={
        "supplier_id": "sup_gp2", "warehouse_id": WH, "reason": "cacat", "items": [
            {"product_id": KAIN, "quantity": 80.0, "unit": "meter", "roll_ids": [f"r2_stok_{KSC}_1", f"r2_stok_{KANDA}_1"]}]})
    assert r.status_code == 400 and len(kali) == 2, r.text[:200]
    assert await db.purchase_returns.count_documents({}) == n, "pecahan PT pertama ikut dibatalkan"


async def test_kirim_ulang_tidak_menggandakan(klien, db, uji):
    """Tombol terkirim dua kali (sinyal putus) = satu dokumen."""
    kunci = {"Idempotency-Key": "gp2-retur-beli-1"}
    a = _ok(await klien.post("/api/purchase-returns", headers={**_h(uji, "petugas"), **kunci}, json=_retur(f"r2_stok_{KSC}_2")))
    b = _ok(await klien.post("/api/purchase-returns", headers={**_h(uji, "petugas"), **kunci}, json=_retur(f"r2_stok_{KSC}_2")))
    assert a["id"] == b["id"]
    kunci = {"Idempotency-Key": "gp2-qc-1"}
    n = await db.inspections.count_documents({})
    isi = {"roll_ids": [f"r2_stok_{KSC}_3", f"r2_stok_{KANDA}_3"]}
    for _ in range(2):
        _ok(await klien.post("/api/inspections/qc-4point", headers={**_h(uji, "qc"), **kunci}, json=isi))
    assert await db.inspections.count_documents({}) == n + 2, "satu SPK per PT, bukan dua"


# ─── 5 · cetakan ──────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("jenis,awal", [("contra_bon", "cb"), ("interco_return", "ir")])
async def test_cetakan_uang_ikut_aturan_dokumennya(klien, uji, jenis, awal):
    r = await klien.get(f"/api/pdf/render/{jenis}/{awal}_gp2_{CST}", headers=_h(uji, "kepala"), params={"format": "html"})
    assert r.status_code in (403, 404), "PT-nya bukan penugasan akun ini"


async def test_cetakan_gudang_tetap_terbuka_tanpa_harga(klien, uji):
    from services.lingkup_gudang import pintu_gudang
    for jenis in ("transfer", "cycle_count", "picking_list", "delivery_note", "purchase_return", "sales_return", "inspection_spk"):
        assert pintu_gudang(f"/api/pdf/render/{jenis}/x"), jenis
    for jenis in ("contra_bon", "interco_return", "tax_invoice", "vendor_bill", "sales_order", "purchase_order"):
        assert not pintu_gudang(f"/api/pdf/render/{jenis}/x"), jenis
    r = await klien.get(f"/api/pdf/render/picking_list/so_gp2_{CST}", headers=_h(uji, "petugas"), params={"format": "html"})
    assert r.status_code == 200, r.text[:200]
    assert "25.013" not in r.text and "1.000.520" not in r.text


# ─── 6 · angka uang di kabar dan unduhan ──────────────────────────────────────────────────────────────────────────

async def _giliran(db, coll, doc):
    from services import turn_notification_service as tns
    await db.turn_marks.delete_many({"doc_id": doc["id"]})
    await db.notifications.delete_many({"ref": {"$regex": f"^turn:{coll}:{doc['id']}:"}})
    await tns.notify_turn(coll, doc)
    return {n["recipient_user"]: n for n in await db.notifications.find({"ref": {"$regex": f"^turn:{coll}:{doc['id']}:"}}, {"_id": 0}).to_list(None)}


async def test_giliran_gudang_dikirim_per_gudang_tanpa_harga(db, uji):
    for e in PTS:
        kabar = await _giliran(db, "sales_orders", await db.sales_orders.find_one({"id": f"so_gp2_{e}"}, {"_id": 0}))
        assert uji["petugas"]["_id"] in kabar and uji["kepala"]["_id"] in kabar, f"barang {e} ada di gudang mereka"
        assert not {uji["luar"]["_id"], uji["kosong"]["_id"]} & set(kabar), "barangnya bukan di gudang mereka, PT-nya sama sekalipun"
        for n in kabar.values():
            assert "1.000.520" not in n["title"] + n["body"], n["body"]
        assert "••••" in kabar[uji["petugas"]["_id"]]["body"]


async def test_giliran_kantor_tetap_per_pt_dengan_nilainya(db, uji):
    so = {**await db.sales_orders.find_one({"id": f"so_gp2_{KSC}"}, {"_id": 0}), "id": "so_gp2_setuju", "status": "approved"}
    kabar = await _giliran(db, "sales_orders", so)
    assert uji["sales_admin"]["_id"] in kabar and "1.000.520" in kabar[uji["sales_admin"]["_id"]]["body"]
    assert uji["petugas"]["_id"] not in kabar
    kabar = await _giliran(db, "sales_orders", {**so, "id": "so_gp2_setuju2", "entity_id": CST})
    assert uji["sales_admin"]["_id"] not in kabar, "PT lain"


async def test_kabar_lama_disamarkan_saat_dibaca(klien, db, uji):
    for siapa in ("petugas", "sales_admin"):
        await db.notifications.insert_one({"id": f"n_gp2_{siapa}", "type": "turn", "title": "Giliran Anda — Kirim pesanan: SO-LAMA",
                                           "body": "Toko Lama · Rp 19.948.909 · tahap: picked", "recipient_user": uji[siapa]["_id"], "recipient_role": "",
                                           "entity_id": KSC, "read": False, "severity": "info", "link": "operations", "created_at": now_iso()})
    for siapa, terlihat in (("petugas", False), ("sales_admin", True)):
        r = await klien.get("/api/notifications", headers=_h(uji, siapa))
        assert r.status_code == 200 and "SO-LAMA" in r.text
        assert ("19.948.909" in r.text) is terlihat, siapa
    r = await klien.post("/api/notifications/n_gp2_petugas/read", headers=_h(uji, "petugas"))
    assert r.status_code == 200 and "19.948.909" not in r.text


async def test_dorongan_hp_disamarkan_per_penerima(db, uji, monkeypatch):
    from services import web_push_service as wps
    terkirim = {}

    async def catat(sub, pesan):
        terkirim[sub["user_id"]] = pesan
        return True
    monkeypatch.setattr(wps, "send_to_subscription", catat)
    monkeypatch.setattr(wps, "_enabled", lambda: True)
    for siapa in ("petugas", "sales_admin"):
        await db.push_subscriptions.insert_one({"id": f"ps_{siapa}", "user_id": uji[siapa]["_id"], "endpoint": f"https://contoh.id/{siapa}",
                                                "active": True, "keys": {}, "created_at": now_iso()})
        kabar = {"id": f"nx_{siapa}", "type": "turn", "title": "Kirim pesanan", "body": "Toko · Rp 19.948.909", "entity_id": KSC, "read": False,
                 "recipient_user": uji[siapa]["_id"], "recipient_role": "", "severity": "warning", "link": "operations", "created_at": now_iso()}
        await db.notifications.insert_one(dict(kabar))
        await wps._fanout(kabar)
    assert len(terkirim) == 2
    assert "19.948.909" not in str(terkirim.get(uji["petugas"]["_id"])) and "19.948.909" in str(terkirim.get(uji["sales_admin"]["_id"]))


async def test_uang_sendiri_tidak_disamarkan():
    from services.nominal import kabar_untuk
    n = {"title": "LPJ jatuh tempo", "body": "LPJ PD-1 (Rp 500.000) jatuh tempo besok", "link": "/?view=petty-cash"}
    assert (await kabar_untuk({"role": "warehouse"}, n))["body"] == n["body"]
    assert "500.000" not in (await kabar_untuk({"role": "warehouse"}, {**n, "link": "orders"}))["body"]
    assert (await kabar_untuk({"role": "admin"}, {**n, "link": "orders"}, ("harga_jual",)))["body"] == n["body"]


@pytest.mark.parametrize("data", ["products", "product_templates"])
async def test_unduhan_produk_tanpa_harga(klien, db, uji, data):
    await db.product_templates.update_one({"id": "tpl_gp2"}, {"$set": {"id": "tpl_gp2", "code": "TPL-GP2", "name": "Templat Pagar", "base_price": JUAL,
                                                                       "status": "active", "is_active": True, "created_at": now_iso()}}, upsert=True)
    for siapa, terlihat in (("kepala", False), ("admin", True)):
        r = await klien.post("/api/export-center/preview", headers=_h(uji, siapa), json={"dataset": data, "limit": 200})
        assert r.status_code == 200, r.text[:200]
        assert (str(JUAL) in r.text) is terlihat, (siapa, r.text[:300])


# ─── 8 · gudang khusus satu PT ────────────────────────────────────────────────────────────────────────────────────

def _menyebut(r, *kata):
    assert r.status_code in (400, 403), r.text[:300]
    for k in kata:
        assert k in r.text, r.text[:300]


async def test_barang_pt_lain_tidak_masuk_gudang_khusus(klien, db, uji):
    h, n = _h(uji, "petugas"), await db.inventory_rolls.count_documents({"warehouse_id": KHUSUS})
    masuk = {"flow_type": "inbound", "product_id": KAIN, "quantity": 12.0, "warehouse_id": KHUSUS, "bin_id": f"b_{KHUSUS}", "batch": "B1", "lot": "L1",
             "roll_id": "RL-GP2-X"}
    r = await klien.post("/api/wms/tasks", headers=h, json={**masuk, "owner_entity_id": CST})
    assert r.status_code == 410 and "Barang Masuk Manual" in r.json()["detail"], r.text   # PP-02: tugas gudang masuk tanpa dokumen ditutup
    lot = {"product_id": KAIN, "warehouse_id": KHUSUS, "supplier_lot": "SL-1", "dye_lot": "DL-1"}
    _menyebut(await klien.post("/api/lots", headers=_h(uji, "kepala"), json={**lot, "owner_entity_id": KSC}), "Gudang usus")
    r = await klien.post("/api/transfers", headers=h, json={
        "source_warehouse_id": WH, "dest_warehouse_id": KHUSUS, "requested_by": "Uji", "reason": "Pindah",
        "items": [{"product_id": KAIN, "qty": 40.0, "unit": "meter", "roll_ids": [f"r2_stok_{e}_4"]} for e in (KANDA, CST)]})
    _menyebut(r, "Gudang usus", "Uji GP2T")
    assert await db.inventory_rolls.count_documents({"warehouse_id": KHUSUS}) == n
    assert not await db.warehouse_transfers.count_documents({"dest_warehouse_id": KHUSUS})


async def test_kedatangan_barang_hanya_dicatat_di_gudangnya(klien, db, uji):
    """Catatan kedatangan mengikuti gudang penerimaan PO: petugas lokasi lain tidak membukanya, petugas gudangnya boleh untuk PT mana pun."""
    await db.purchase_orders.insert_one({"id": "po_gp2_datang", "po_number": "PO-GP2-DATANG", "entity_id": CST, "status": "approved",
                                         "supplier_id": "sup_gp2", "supplier_name": "Pemasok Pagar", "warehouse_id": WH, "items": [
                                             {"line_id": "L1", "product_id": KAIN, "quantity": 40.0, "received_qty": 0.0, "unit": "meter", "price": 9011}],
                                         "total_amount": 9011 * 40, "timeline": [], "created_at": now_iso()})
    await db.wms_tasks.insert_one({"id": "tk_gp2_datang", "flow_type": "inbound", "status": "waiting_goods", "po_id": "po_gp2_datang", "product_id": KAIN,
                                   "warehouse_id": WH, "entity_id": CST, "unit": "meter", "expected_qty": 40.0, "quantity": 0.0, "received_qty": 0.0,
                                   "created_at": now_iso()})
    isi = {"partner_type": "supplier", "partner_id": "sup_gp2", "po_ids": ["po_gp2_datang"]}
    for siapa in ("luar", "kosong"):
        r = await klien.post("/api/goods-receipts", headers=_h(uji, siapa), json=isi)
        assert r.status_code == 403, (siapa, r.text[:200])
    assert not await db.goods_receipts.count_documents({"source.po_ids": "po_gp2_datang"})
    g = _ok(await klien.post("/api/goods-receipts", headers=_h(uji, "petugas"), json=isi))
    assert (g["entity_id"], g["warehouse_id"]) == (CST, WH) and "9011" not in str(g)


async def test_daftar_awal_hanya_pt_yang_dilayani_gudangnya(klien, db, uji):
    """Pendaftaran awal: pemilik roll yang ditawarkan alat pindai dan yang diterima = PT yang dilayani gudang sesinya. Roll
    lama yang memang sudah tercatat di gudang itu tetap bisa didaftarkan apa adanya."""
    await db.cycle_count_sessions.insert_one({"id": "reg_gp2", "number": "DA-GP2", "name": "Daftar Awal GP2", "mode": "registration", "status": "running",
                                              "warehouse_id": KHUSUS, "entity_id": "", "created_at": now_iso(),
                                              "registration": {"epc_mode": "system", "bin_ids": [f"b_{KHUSUS}"], "rack_marks": {}}})
    alat = _ok(await klien.post("/api/handheld/devices", headers=_h(uji, "admin"), json={
        "name": "C72 GP2", "warehouse_id": KHUSUS, "code": "C72-GP2", "scope_level": "warehouse"}))
    hh = {"Authorization": uji["petugas"]["Authorization"], "X-Device-Key": alat["api_key"]}
    isi = _ok(await klien.get("/api/handheld/tasks/registration/reg_gp2/expected", headers=hh))["registration"]
    assert [o["id"] for o in isi["owners"]] == [KANDA] and isi["default_owner"] == KANDA, isi
    assert isi["owners"][0]["name"] not in ("", KANDA), "nama PT, bukan id"
    baris = {"product_id": KAIN, "qty": 40.0, "unit": "meter", "bin_id": f"b_{KHUSUS}", "grade": "A"}
    url = "/api/registration/sessions/reg_gp2/lines"
    _menyebut(await klien.post(url, headers=_h(uji, "petugas"), json={**baris, "owner_entity_id": CST}), "Gudang usus", "Uji GP2T")
    assert not await db.initial_registration_lines.count_documents({"session_id": "reg_gp2"})
    assert _ok(await klien.post(url, headers=_h(uji, "petugas"), json={**baris, "owner_entity_id": KANDA}))["owner_entity_id"] == KANDA
    await db.inventory_rolls.insert_one(_roll("r2_lama_khusus", CST, wh=KHUSUS, bin_id=f"b_{KHUSUS}"))
    g = _ok(await klien.post(url, headers=_h(uji, "petugas"), json={**baris, "owner_entity_id": CST, "old_roll_no": "R2_LAMA_KHUSUS"}))
    assert (g["matched_roll_id"], g["owner_entity_id"]) == ("r2_lama_khusus", CST)


async def test_barang_pt_yang_dilayani_tidak_masuk_lewat_tugas_gudang(klien, db, uji):
    """PP-02 (PG-271) — tugas gudang masuk dulu melahirkan 12 yard siap jual tanpa dokumen, juga untuk PT yang dilayani gudangnya."""
    n = await db.inventory_rolls.count_documents({})
    r = await klien.post("/api/wms/tasks", headers=_h(uji, "petugas"), json={
        "flow_type": "inbound", "product_id": KAIN, "quantity": 12.0, "warehouse_id": KHUSUS, "bin_id": f"b_{KHUSUS}", "batch": "B1", "lot": "L1",
        "roll_id": "RL-GP2-Y", "owner_entity_id": KANDA})
    assert r.status_code == 410, r.text
    assert await db.inventory_rolls.count_documents({}) == n and not await db.wms_tasks.count_documents({"roll_id": "RL-GP2-Y"})


async def test_retur_beli_kembali_ke_gudang_yang_melayani(klien, db, uji):
    await db.purchase_returns.insert_one({"id": "pr_gp2_balik", "number": "RB-GP2-BALIK", "entity_id": CST, "warehouse_id": WH, "supplier_id": "sup_gp2",
                                          "status": "approved", "supplier_status": "rejected", "supplier_flow": True, "items": [
                                              {"product_id": KAIN, "quantity": 40.0, "unit": "meter", "roll_ids": [f"r2_stok_{CST}_5"]}],
                                          "created_at": now_iso()})
    r = await klien.post("/api/purchase-returns/pr_gp2_balik/goods-back", headers={**_h(uji, "admin"), "X-Entity-Id": CST}, json={"warehouse_id": KHUSUS})
    _menyebut(r, "Gudang usus", "Uji GP2T")


# ─── 9 · daftar ───────────────────────────────────────────────────────────────────────────────────────────────────

async def test_pemilih_roll_hanya_gudangnya(klien, uji):
    async def lihat(siapa, **p):
        return await klien.get("/api/inventory/rolls/available", headers=_h(uji, siapa), params={"product_id": KAIN, "limit": 200, **p})
    gudang = {s: {x["warehouse_id"] for x in _ok(await lihat(s))["items"]} for s in ("petugas", "luar", "kosong", "kepala", "sales", "md")}
    assert gudang["petugas"] <= {WH, WH2, KHUSUS} and WH in gudang["petugas"]
    assert gudang["luar"] == {LUAR} and gudang["kosong"] == set()
    assert gudang["kepala"] >= {WH, LUAR} and gudang["sales"] == gudang["md"] == {WH, LUAR}, "peran tanpa batas gudang seperti semula"
    pemilik = {x["owner_entity_id"] for x in _ok(await lihat("sales"))["items"]}
    assert pemilik == {KSC}
    assert (await lihat("luar", warehouse_id=WH)).status_code == 403
    # G7-L1 — sales memilih kota: hanya roll di kota itu, dan jumlah "Tersedia" ikut kota yang sama
    from services.kota import kota_lokasi
    dua = _ok(await lihat("sales", city=kota_lokasi({"name": "site_gp2_dua"})))
    assert {x["warehouse_id"] for x in dua["items"]} == {LUAR} and dua["total"] == 1 and dua["available_total"] == 40.0
    assert _ok(await lihat("sales", city="Kota Tanpa Gudang"))["total"] == 0


async def test_bahan_dicadangkan_hanya_gudangnya(klien, db, uji):
    def ids(d):
        return {x["id"] for x in (d if isinstance(d, list) else d["items"])}
    semua = {s: ids(_ok(await klien.get("/api/material-reservations", headers=_h(uji, s)))) for s in ("petugas", "luar", "kosong", "md")
             if (await klien.get("/api/material-reservations", headers=_h(uji, s))).status_code == 200}
    assert semua["petugas"] == {f"mr_gp2_{e}_1" for e in PTS}
    assert semua["luar"] == {f"mr_gp2_{e}_2" for e in PTS} and semua["kosong"] == set()
    assert semua["md"] == {f"mr_gp2_{KSC}_{n}" for n in (1, 2)}, "pembelian melihat semua cadangan PT-nya"


async def test_riwayat_nilai_roll_hanya_gudangnya(klien, uji):
    u = f"/api/inventory/rolls/r2_stok_{KSC}_0/cost-history"
    assert (await klien.get(u, headers=_h(uji, "luar"))).status_code in (403, 404)
    assert (await klien.get(u, headers=_h(uji, "kosong"))).status_code in (403, 404)
    r = await klien.get(u, headers=_h(uji, "petugas"))
    assert r.status_code == 200 and str(MODAL) not in r.text


@pytest.mark.parametrize("ent", [KSC, KANDA])
async def test_putusan_barang_retur_hanya_gudangnya(klien, db, uji, ent):
    u = f"/api/sales-returns/rt_gp2_{ent}/disposition"
    for siapa in ("luar", "kosong"):
        assert (await klien.get(u, headers=_h(uji, siapa))).status_code in (403, 404), siapa
        for tahap in ("internal", "supplier"):
            r = await klien.post(f"{u}/{tahap}", headers=_h(uji, siapa), json={"roll_ids": [f"r2_retur_{ent}"], "decision": "keep", "reason": "uji pagar"})
            assert r.status_code in (403, 404), (siapa, r.text[:200])
    assert not (await db.inventory_rolls.find_one({"id": f"r2_retur_{ent}"})).get("disposition")
    d = _ok(await klien.get(u, headers=_h(uji, "petugas")))
    assert [x["roll_id"] for x in d["rows"]] == [f"r2_retur_{ent}"]
    if ent == KSC:
        assert _ok(await klien.get(u, headers=_h(uji, "sales_admin")))["rows"], "peran per PT seperti semula"


async def test_terima_dan_periksa_barang_retur_hanya_di_gudangnya(klien, db, uji):
    """PT returnya sama dengan penugasan petugasnya, tetapi barangnya di lokasi lain: tetap bukan pekerjaannya."""
    await db.return_manifests.insert_one({"id": "krt_gp2", "number": "KRT-GP2", "entity_id": KANDA, "status": "dispatched", "origin": {"kind": "toko"},
                                          "destination_warehouse_id": WH, "rolls": [{"roll_id": f"r2_retur_{KANDA}", "roll_no": f"R2_RETUR_{KANDA}".upper(),
                                                                                    "return_id": f"rt_gp2_{KANDA}"}], "created_at": now_iso()})
    isi = {"codes": [f"R2_RETUR_{KANDA}".upper()], "warehouse_id": WH}
    r = await klien.post("/api/sales-returns-manifests/krt_gp2/receive", headers=_h(uji, "luar"), json=isi)
    assert r.status_code == 403 and "Gudang p2_a" in r.text, r.text[:200]
    assert (await db.return_manifests.find_one({"id": "krt_gp2"}))["status"] == "dispatched"
    r = await klien.post(f"/api/sales-returns/rt_gp2_{KANDA}/journey/scan", headers=_h(uji, "luar"), json={**isi, "stage": "received"})
    assert r.status_code == 403 and "Gudang p2_a" in r.text, r.text[:200]
    r = await klien.post(f"/api/sales-returns/rt_gp2_{CST}/journey/scan", headers=_h(uji, "petugas"), json={
        "codes": [f"R2_RETUR_{CST}".upper()], "warehouse_id": KHUSUS, "stage": "received"})
    _menyebut(r, "Gudang usus", "Uji GP2T")


async def test_periksa_barang_retur_ikut_tempat_barangnya(db, uji):
    """Batas lokasi hanya untuk peran gudang; QC dan kantor tidak dibatasi gudang (aturan lokasi yang berlaku)."""
    from fastapi import HTTPException
    from services.lingkup_gudang import wajib_barang_retur
    ret = {"id": f"rt_gp2_{KANDA}"}
    for siapa in ("luar", "kosong"):
        with pytest.raises(HTTPException) as g:
            await wajib_barang_retur(await db.users.find_one({"id": uji[siapa]["_id"]}), ret, "memeriksa barang retur di gudang ini")
        assert g.value.status_code == 403
    for siapa in ("petugas", "kepala", "qc"):
        await wajib_barang_retur(await db.users.find_one({"id": uji[siapa]["_id"]}), ret, "memeriksa barang retur di gudang ini")
    await wajib_barang_retur(await db.users.find_one({"id": uji["luar"]["_id"]}), {"id": "rt_belum_ada_barang"}, "memeriksa")


# ─── Pagar menilai gudang hanya bila dokumennya dibaca beserta kolom gudangnya ─────────────────────────────────────

async def _tugas_potong(db, ent, n):
    tid = f"tk_gp2_potong_{ent}_{n}"
    so = f"so_gp2_potong_{ent}_{n}"
    await db.sales_orders.insert_one({"id": so, "number": so.upper(), "entity_id": ent, "customer_id": f"cus_gp2_{ent}", "status": "confirmed",
                                      "items": [{"product_id": KAIN, "quantity": 2.0, "unit": "meter", "price": JUAL}], "created_at": now_iso()})
    await db.inventory_rolls.insert_one(_roll(f"r2_potong_{ent}_{n}", ent))
    await db.wms_tasks.insert_one({"id": tid, "flow_type": "outbound", "source_type": "sales_order", "task_subtype": "sample_cut", "status": "created",
                                   "quantity": 2.0, "picked_qty": 0.0, "order_id": so, "order_number": so.upper(), "product_id": KAIN, "sku": "GP2-1",
                                   "product_name": "Kain Pagar", "warehouse_id": WH, "entity_id": ent, "unit": "meter",
                                   "suggested_roll_id": f"r2_potong_{ent}_{n}", "suggested_roll_no": f"R2_POTONG_{ent}_{n}".upper(), "created_at": now_iso()})
    return tid, so


async def test_potong_contoh_ikut_gudang_bukan_pt(klien, db, uji):
    tid, so = await _tugas_potong(db, KANDA, 1)
    isi = {"roll_id": f"r2_potong_{KANDA}_1", "actual_length": 2.0}
    r = await klien.post(f"/api/outbound/tasks/{tid}/cut-sample", headers=_h(uji, "luar"), json=isi)
    assert r.status_code in (403, 404), r.text[:200]
    for gudang in (WH, ""):   # paket potong satu pesanan: gudangnya disebut maupun tidak
        r = await klien.post(f"/api/outbound/so/{so}/cut-samples", headers=_h(uji, "luar"), json={"warehouse_id": gudang})
        assert r.status_code in (403, 404) or not r.json()["cut"], (gudang, r.text[:200])
    assert (await db.wms_tasks.find_one({"id": tid}))["status"] == "created"
    assert (await db.inventory_rolls.find_one({"id": isi["roll_id"]}))["length_remaining"] == 40.0
    tid, so = await _tugas_potong(db, CST, 1)
    _ok(await klien.post(f"/api/outbound/tasks/{tid}/cut-sample", headers=_h(uji, "petugas"), json={"roll_id": f"r2_potong_{CST}_1", "actual_length": 2.0}))
    tid, so = await _tugas_potong(db, CST, 2)
    assert len(_ok(await klien.post(f"/api/outbound/so/{so}/cut-samples", headers=_h(uji, "petugas"), json={"warehouse_id": WH}))["cut"]) == 1


async def test_kirim_sekaligus_untuk_pt_mana_pun(klien, uji):
    """Petugas gudangnya sampai ke pemeriksaan muatannya, bukan ditolak karena PT pesanannya."""
    r = await klien.post(f"/api/outbound/so/so_gp2_{CST}/dispatch-batch?warehouse_id={WH}", headers=_h(uji, "petugas"))
    assert r.status_code not in (403, 404), r.text[:200]
    r = await klien.post(f"/api/outbound/so/so_gp2_{KANDA}/dispatch-batch?warehouse_id={WH}", headers=_h(uji, "luar"))
    assert r.status_code == 403, r.text[:200]


async def test_lot_roll_dan_makloon_ikut_gudangnya(klien, db, uji):
    _ok(await klien.get(f"/api/rolls/r2_stok_{CST}_0/lot", headers=_h(uji, "petugas")))
    assert (await klien.get(f"/api/rolls/r2_stok_{KANDA}_0/lot", headers=_h(uji, "luar"))).status_code == 404
    for e in (CST, KANDA):
        await db.makloon_orders.insert_one({"id": f"mko_gp2_{e}", "mko_number": f"MKO-GP2-{e}", "entity_id": e, "status": "in_progress", "steps": [],
                                            "from_warehouse_id": WH, "target_warehouse_id": WH, "created_at": now_iso()})
    assert (await klien.get(f"/api/makloon-wip/rantai/mko_gp2_{CST}", headers=_h(uji, "petugas"))).status_code == 200
    assert (await klien.get(f"/api/makloon-wip/rantai/mko_gp2_{KANDA}", headers=_h(uji, "luar"))).status_code == 404


async def test_dokumen_yang_disebut_ikut_gudangnya(klien, db, uji):
    """Daftar yang menyebut satu dokumen (label per PO, selisih terima per PO, daftar ambil, rantai retur, karung per SPK):
    petugas gudangnya melihat barang PT mana pun, petugas gudang lain tidak."""
    await db.purchase_orders.insert_one({"id": "po_gp2_lbl", "po_number": "PO-GP2-LBL", "entity_id": CST, "warehouse_id": WH, "status": "closed",
                                         "supplier_id": "sup_gp2", "items": [], "created_at": now_iso()})
    await db.inventory_rolls.insert_one({**_roll("r2_lbl", CST), "po_id": "po_gp2_lbl", "unit_cost": None, "base_unit_cost": None, "cost_missing": True,
                                         "acquired": {"via": "initial"}, "bentuk": "karung", "weight_kg": 9.0, "bs_asal": {"ref_id": "mko_gp2_krg"}})
    await db.goods_receipts.insert_one({"id": "grn_gp2_lbl", "number": "GRN-GP2-LBL", "entity_id": CST, "warehouse_id": WH, "status": "closed",
                                        "closed_at": now_iso(), "partner_id": "sup_gp2", "partner_name": "Pemasok Pagar", "partner_type": "supplier", "lines": [
                                            {"line_no": 1, "target": {"po_id": "po_gp2_lbl"}, "counted": {"qty": 5}, "decision": "accept"}]})
    so = {"order_ids": [f"so_gp2_{CST}"]}
    pintu = (("GET", "/api/rfid/labels?po_id=po_gp2_lbl", None, "R2_LBL"), ("GET", "/api/goods-receipts/doc-variance?po_id=po_gp2_lbl", None, "GRN-GP2-LBL"),
             # GUDANG-1 (U08) — daftar roll tanpa harga pokok pindah ke Keuangan (`/api/finance/harga-pokok`), bukan pintu gudang lagi
             ("GET", "/api/bs/karung?mko_id=mko_gp2_krg", None, "R2_LBL"),
             ("GET", f"/api/returns/chain/rt_gp2_{CST}", None, f"RT-GP2-{CST}"),
             ("POST", "/api/logistics/trip/picking-list", so, f"SO-GP2-{CST}"), ("POST", "/api/logistics/trip/check", so, f"SO-GP2-{CST}"))
    for cara, url, isi, tanda in pintu:
        r = await klien.request(cara, url, headers=_h(uji, "petugas"), json=isi)
        assert r.status_code == 200 and tanda in r.text, (url, r.status_code, r.text[:300])
        assert not any(str(n) in r.text for n in (JUAL, JUAL * 10, JUAL * 40, MODAL)), (url, "tanpa harga")
        for siapa in ("luar", "kosong"):
            r = await klien.request(cara, url, headers=_h(uji, siapa), json=isi)
            assert r.status_code in (200, 403, 404) and tanda not in r.text, (siapa, url, r.status_code, r.text[:300])


async def test_tahan_stok_dan_karung_hanya_di_gudangnya(klien, db, uji):
    from services.roll_service import rebuild_balance
    await db.products.insert_one({"id": "prod_gp2_h", "sku": "GP2-H", "name": "Kain Tahan", "base_unit": "meter", "unit": "meter", "status": "active",
                                  "active": True, "is_active": True})
    await db.inventory_rolls.insert_one({**_roll("r2_tahan", CST), "product_id": "prod_gp2_h"})
    await rebuild_balance("prod_gp2_h", WH, CST)
    isi = {"product_id": "prod_gp2_h", "warehouse_id": WH, "owner_entity_id": CST, "quantity": 40.0}

    async def status():
        return (await db.inventory_rolls.find_one({"id": "r2_tahan"}))["status"]
    for mulai, selesai, kunci, saat in (("/api/stock/hold", "/api/stock/hold/{}/release", "hold_id", "hold"),
                                        ("/api/stock/wip/start", "/api/stock/wip/{}/complete", "wip_id", "wip")):
        r = await klien.post(mulai, headers=_h(uji, "luar"), json=isi)
        assert r.status_code == 403 and await status() == "available", r.text[:300]
        ref = _ok(await klien.post(mulai, headers=_h(uji, "petugas"), json=isi))[kunci]
        assert await status() == saat
        r = await klien.post(selesai.format(ref), headers=_h(uji, "luar"))
        assert r.status_code == 403 and await status() == saat, r.text[:300]
        _ok(await klien.post(selesai.format(ref), headers=_h(uji, "petugas")))
        assert await status() == "available"
    r = await klien.post("/api/bs/karung", headers=_h(uji, "luar"), json={"sumber": "stok_awal", "entity_id": KANDA, "warehouse_id": WH,
                                                                             "karung": [{"product_id": KAIN, "berat_kg": 5}], "kunci": "gp2-krg"})
    assert r.status_code == 403, r.text[:300]


async def test_kaitan_gudang_untuk_retur_dan_pemeriksaan(klien, db, uji):
    """Retur dan SPK pemeriksaan tidak mencatat gudang: petugas menemukannya lewat rollnya atau kiriman yang menuju gudangnya."""
    ret, kirim, spk = f"rt_gp2_{CST}", "rt_gp2_kirim", "ins_gp2_rt"
    await db.sales_returns.insert_one({"id": kirim, "number": "RT-GP2-KIRIM", "entity_id": CST, "customer_id": f"cus_gp2_{CST}", "status": "approved",
                                       "items": [], "created_at": now_iso()})
    await db.return_manifests.insert_one({"id": "krt_gp2_kaitan", "number": "KRT-GP2-K", "entity_id": CST, "status": "draft", "destination_warehouse_id": WH,
                                          "rolls": [{"roll_id": "x", "roll_no": "X", "return_id": kirim}], "created_at": now_iso()})
    await db.inspections.insert_one({"id": spk, "number": "INS-GP2-RT", "entity_id": CST, "kind": "return_customer", "ref_doc_type": "sales_return",
                                     "ref_doc_id": ret, "task_id": "", "status": "open", "lines": [{"id": "l1", "roll_id": f"r2_retur_{CST}"}],
                                     "created_at": now_iso()})
    for url, ids in (("/api/sales-returns", (ret, kirim)), ("/api/inspections", (spk,))):
        ada = _ok(await klien.get(url, headers=_h(uji, "petugas")))
        ada = {x["id"] for x in (ada if isinstance(ada, list) else ada.get("items") or ada.get("rows"))}
        assert set(ids) <= ada, (url, ids)
        lain = _ok(await klien.get(url, headers=_h(uji, "luar")))
        assert not set(ids) & {x["id"] for x in (lain if isinstance(lain, list) else lain.get("items") or lain.get("rows") or [])}, url
        for i in ids:
            assert (await klien.get(f"{url}/{i}", headers=_h(uji, "petugas"))).status_code == 200, (url, i)
            assert (await klien.get(f"{url}/{i}", headers=_h(uji, "luar"))).status_code in (403, 404), (url, i)
    from services.lingkup_gudang import gudang_dokumen
    for i in (ret, kirim):
        assert await gudang_dokumen("sales_returns", {"id": i}) == [WH]


def test_tiap_pintu_gudang_punya_jalur(aplikasi):
    """Pola pintu yang tidak cocok dengan jalur mana pun = salah tulis: pintunya diam-diam tetap memakai aturan per PT."""
    from services.lingkup_gudang import PINTU_BACA, PINTU_GUDANG
    from server import app
    jalur = [re.sub(r"{[^}]+}", "x", getattr(r, "path", "")) for r in app.routes]
    for pola, ket in PINTU_GUDANG + PINTU_BACA:
        uji = [pola] if "|po_receipt" not in pola else [pola[:pola.index("(")] + "x/"]
        assert any(re.match("^" + uji[0], j) for j in jalur), (pola, ket)


def test_dokumen_dibaca_beserta_kolom_pagarnya():
    """Penjaga: pintu yang membaca sebagian kolom lalu memagari dokumennya wajib ikut membaca kolom yang dinilai pagar
    (`entity_scope.proyeksi_pagar`)."""
    import ast
    from pathlib import Path
    from services.lingkup_gudang import KLAUSA
    from services.location_scope import WAREHOUSE_FIELDS
    PAGAR, kurang = {"assert_entity_access", "assert_active_entity_access", "pastikan_akses", "guard_doc", "pagari"}, []
    for f in sorted((Path(__file__).parents[1] / "routers").glob("*.py")):
        for fn in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(fn, ast.AsyncFunctionDef):
                continue
            sempit = {}
            for n in ast.walk(fn):
                if not (isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)):
                    continue
                for c in ast.walk(n.value):
                    if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "find_one" and isinstance(c.func.value, ast.Attribute) \
                            and len(c.args) > 1 and isinstance(c.args[1], ast.Dict) and None not in c.args[1].keys:
                        ambil = {k.value for k, v in zip(c.args[1].keys, c.args[1].values) if isinstance(k, ast.Constant) and getattr(v, "value", 0) == 1}
                        if ambil:
                            sempit[n.targets[0].id] = (c.func.value.attr, ambil)
            for c in ast.walk(fn):
                nama = getattr(getattr(c, "func", None), "attr", "") or getattr(getattr(c, "func", None), "id", "")
                if not isinstance(c, ast.Call) or nama not in PAGAR:
                    continue
                for a in c.args:
                    kol, ambil = sempit.get(getattr(a, "id", ""), ("", set()))
                    perlu = set(WAREHOUSE_FIELDS.get(kol, ())) | ({"id"} if kol in KLAUSA and nama != "assert_entity_access" else set())
                    if perlu - ambil:
                        kurang.append(f"{f.name}:{c.lineno} {kol} tanpa {sorted(perlu - ambil)}")
    assert not kurang, "\n".join(kurang)


# ─── Lampiran, pemberian sifat, ringkasan, nilai tersamar ─────────────────────────────────────────────────────────

async def test_lampiran_ikut_pagar_dokumennya(klien, db, uji):
    await db.purchase_returns.insert_one({"id": "pr_gp2_lamp", "number": "RB-GP2-L", "entity_id": CST, "warehouse_id": WH, "status": "draft", "items": [
        {"product_id": KAIN, "quantity": 1.0, "unit": "meter", "roll_ids": [f"r2_stok_{CST}_5"]}], "created_at": now_iso()})
    await db.shipments.insert_one({"id": "sj_gp2", "shipment_no": "SJ-GP2", "entity_id": CST, "warehouse_id": WH, "order_id": f"so_gp2_{CST}"})
    await db.logistics_deliveries.insert_one({"id": "dlv_gp2", "number": "KRM-GP2", "entity_id": CST, "status": "prepared", "warehouse_id": WH,
                                              "warehouse_ids": [WH], "shipment_ids": ["sj_gp2"], "mode": "own_fleet", "photos": [], "created_at": now_iso()})
    for url in (f"/api/sales-returns/rt_gp2_{CST}/attachments", "/api/purchase-returns/pr_gp2_lamp/attachments", "/api/logistics/deliveries/dlv_gp2/photos",
                f"/api/sales-returns/rt_gp2_{CST}/disposition/photos"):
        for siapa in ("luar", "kosong"):
            r = await klien.post(url, headers=_h(uji, siapa), files={"file": ("bukti.png", PNG, "image/png")}, data={"kind": "other"})
            assert r.status_code in (403, 404), (url, siapa, r.status_code, r.text[:200])
    r = await klien.post("/api/purchase-returns/pr_gp2_lamp/attachments", headers=_h(uji, "petugas"), files={"file": ("bukti.png", PNG, "image/png")})
    assert r.status_code == 200, r.text[:200]


async def test_nilai_tersamar_tidak_pernah_tersimpan(klien, db, uji):
    """Formulir yang mengirim balik "••••" ditolak dengan kalimat yang jelas; angka aslinya tetap."""
    for metode, url, isi, coll, did, kolom in (
            ("PATCH", f"/api/products/{KAIN}", {"price": "••••"}, "products", KAIN, "price"),
            ("PATCH", f"/api/products/{KAIN}", {"price": "Rp ••••"}, "products", KAIN, "price"),
            ("POST", f"/api/purchase-orders/po_gp2_{KSC}/amend", {"items": [{"product_id": KAIN, "price": "••••"}]}, "purchase_orders",
             f"po_gp2_{KSC}", "total_amount")):
        lama = (await db[coll].find_one({"id": did}))[kolom]
        for siapa in ("kepala", "admin"):
            r = await klien.request(metode, url, headers=_h(uji, siapa), json=isi)
            assert r.status_code in (400, 403, 405), (url, siapa, r.status_code, r.text[:200])
            assert (await db[coll].find_one({"id": did}))[kolom] == lama
        assert "disembunyikan untuk peran Anda" in (await klien.request(metode, url, headers=_h(uji, "admin"), json=isi)).text


async def test_sifat_gudang_warisan_ikut_dijaga(klien, db, akun, sesi, kepala_admin):
    """Peran baru berbasis Gudang mewarisi "per gudang, semua PT": pemberinya harus berwenang, sama dengan menyetelnya tegas."""
    from fastapi import HTTPException
    from services.lingkup_gudang import assert_boleh_memberi
    biasa = {"id": "u_x", "role": "sales_admin"}
    for traits, dasar in (({"lingkup_kerja": "gudang"}, ""), (None, "warehouse"), ({}, "warehouse"), ({"lingkup_kerja": None}, "warehouse")):
        with pytest.raises(HTTPException) as e:
            assert_boleh_memberi(biasa, traits, base_role=dasar)
        assert e.value.status_code == 403
    assert_boleh_memberi(biasa, {"lingkup_kerja": "pt"}, base_role="warehouse")
    assert_boleh_memberi(biasa, {}, base_role="sales")
    assert_boleh_memberi({"id": "a", "role": "admin"}, {}, base_role="warehouse")
    assert_boleh_memberi({"id": "g", "role": "warehouse_admin"}, {}, base_role="warehouse")


def test_ringkasan_tulisan_tahan_nilai_tersamar():
    from services import ai_narrative as an
    hasil = {"title": "Penjualan", "columns": [{"key": "cabang", "type": "dimension", "label": "Cabang"},
                                                {"key": "nilai", "type": "metric", "unit": "idr", "label": "Nilai"}],
             "rows": [{"cabang": "Bandung", "nilai": "••••", "nilai_share": "••••"}, {"cabang": "Solo", "nilai": "••••"}], "totals": {"nilai": "••••"},
             "compare": {"delta_pct": {"nilai": "••••"}}}
    t = an.auto_summary([hasil])
    assert "Rp ••••" in t and "Bandung" in t


# ─── Barang keluar manual dan cek acak yang gagal di tengah ───────────────────────────────────────────────────────

async def test_barang_keluar_manual_gagal_tidak_meninggalkan_draf(klien, db, uji, monkeypatch):
    from services import manual_issue_service as svc
    from services.config_resolver import set_value
    for e in PTS:
        await set_value("inventory.mode_adaptasi", True, scope_type="entity", scope_id=e, actor="Uji", reason="uji barang keluar manual")
    asli, kali = svc.create, []

    async def macet(*a, **k):
        kali.append(1)
        if len(kali) == 2:
            raise ValueError("gagal di PT kedua")
        return await asli(*a, **k)
    monkeypatch.setattr(svc, "create", macet)
    r = await klien.post("/api/inventory/manual-issues", headers=_h(uji, "petugas"), json={
        "warehouse_id": WH, "tujuan": "sampel", "recipient_name": "Bagian Contoh", "note": "Contoh untuk pameran",
        "lines": [{"roll_id": f"r2_stok_{e}_5", "qty": 40.0} for e in (KSC, KANDA)]})
    assert r.status_code >= 400 and len(kali) == 2, r.text[:200]
    assert not await db.manual_issues.count_documents({"status": {"$nin": ["cancelled", "void"]}}), "draf PT pertama dibatalkan"


async def test_cek_acak_gagal_tidak_menahan_roll(klien, db, uji, monkeypatch):
    from services import inspection_service as ins
    n = await db.inspections.count_documents({})
    monkeypatch.setattr(ins, "_new_doc", _galat)
    tahan = {"inspection.hold.held": True}
    awal = await db.inventory_rolls.count_documents(tahan)
    try:
        r = await klien.post("/api/inspections/random-check", headers=_h(uji, "qc"), json={"warehouse_id": WH, "product_id": KAIN, "count": 2})
        gagal = r.status_code >= 400
    except RuntimeError:
        gagal = True
    assert gagal
    assert await db.inventory_rolls.count_documents(tahan) == awal and await db.inspections.count_documents({}) == n


async def _galat(*a, **k):
    raise RuntimeError("putus")
