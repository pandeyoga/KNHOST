"""G5-B / S11 — info stok sales: Tersedia · Dipesan · Akan datang bebas, dan terikat/bebas PER JUMLAH (bukan per PO).

Hitungan tangan produk utama (PT ent_ksc, yard):
  PO-1  1.000 dipesan − 200 diterima = 800; 300 di antaranya lahir dari permintaan pembelian pesanan A, yang kurangnya
        tinggal 250 → terikat 250, bebas 550 (dulu seluruh 800 dianggap terikat);
  PO-2  400 tanpa tautan, tiba paling awal; pesanan B menunggu 100 tanpa tautan → antrean mengambil dari kedatangan
        paling awal: terikat 100, bebas 300;
  antar-PT 200 untuk pesanan C yang kurangnya 120 → terikat 120, bebas 80.
  Bebas PT itu = 550 + 300 + 80 = 930. PO PT lain (ent_kanda) 500: bebas 500.

    python -m pytest "backend/tests_mem/test_GB_G5-B_stok.py" -n 0 -q
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
P, P2, P3 = "prd_g5b_utama", "prd_g5b_roll", "prd_g5b_khusus"


async def _roll(db, pid, wid, panjang, *, owner=KSC, grade="A", status="available", **lain):
    rid = f"roll_{uuid.uuid4().hex[:8]}"
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": rid[-6:].upper(), "product_id": pid, "warehouse_id": wid, "owner_entity_id": owner,
        "status": status, "lot": "L1", "grade": grade, "unit": "yard", "length_initial": panjang,
        "length_remaining": panjang, "length_reserved": 0, "received_date": "2026-01-01",
        "created_at": "2026-01-01T00:00:00+00:00", **lain})
    from services.roll_service import rebuild_balance
    await rebuild_balance(pid, wid, owner)
    return rid


def _so(sid, pid, kurang, **lain):
    # `stok_sejak`: roll yang sudah ada di gudang dilepas orangnya dari pesanan ini. Tanpa itu, sejak putaran 6 stok bebas yang cocok
    # menjadi hak pesanan yang menunggu dan tidak lagi dihitung Tersedia (diuji di test_GB_G5-B_antrean).
    return {"id": sid, "number": sid.upper(), "entity_id": KSC, "customer_id": "c1", "status": "waiting_stock",
            "created_at": now_iso(), "has_backorder": kurang > 0, "items": [{"product_id": pid, "quantity": kurang}],
            "backorders": [{"id": f"bo_{sid}", "product_id": pid, "entity_id": KSC, "backorder_qty": kurang,
                            "reserved_qty": 0, "status": "waiting_stock", "stok_sejak": "2027-01-01T00:00:00+00:00"}], **lain}


@pytest.fixture(scope="module")
async def dunia(db, aplikasi):
    for pid, nama in ((P, "Kain Tiga Angka"), (P2, "Kain Dibeli Per Roll"), (P3, "Kain Pesanan Khusus")):
        await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": nama, "base_unit": "yard", "status": "active",
                                      "price": 10_000, "created_at": now_iso()})
    for sid, kota in (("site_g5b_bdg", "Kota Bandung"), ("site_g5b_jkt", "Jakarta Pusat")):
        await db.warehouse_sites.insert_one({"id": sid, "name": f"Lokasi {kota}", "city": kota, "active": True})
    for wid, sid in (("wh_g5b_bdg", "site_g5b_bdg"), ("wh_g5b_jkt", "site_g5b_jkt")):
        await db.warehouses.insert_one({"id": wid, "code": wid, "name": wid, "site_id": sid, "active": True,
                                        "roles": ["storage"], "entity_ids": [KSC, KANDA], "sharing_mode": "shared"})
    await _roll(db, P, "wh_g5b_bdg", 300)
    await _roll(db, P, "wh_g5b_bdg", 90, status="reserved", reserved_ref={"type": "sales_order", "id": "so_lama"})
    await _roll(db, P, "wh_g5b_bdg", 60, grade="BS")            # hanya bisa lewat Pesanan BS
    await _roll(db, P, "wh_g5b_jkt", 150)
    await _roll(db, P, "wh_g5b_jkt", 1000, owner=KANDA)
    await db.purchase_requisitions.insert_many([
        {"id": "pr_g5b_a", "number": "PR-A", "source": "so_repeat", "source_ref_id": "so_g5b_a", "status": "converted",
         "items": [{"line_no": 1, "product_id": P, "quantity": 300}]},
        {"id": "pr_g5b_stok", "number": "PR-STOK", "source": "manual", "status": "converted",
         "items": [{"line_no": 1, "product_id": P, "quantity": 700}]},
        {"id": "pr_g5b_od", "number": "PR-OD", "source": "special_order", "source_ref_id": "od_g5b", "status": "converted",
         "items": [{"line_no": 1, "product_id": P3, "quantity": 600}]},
        {"id": "pr_g5b_d", "number": "PR-D", "source": "so_repeat", "source_ref_id": "so_g5b_d", "status": "converted",
         "items": [{"line_no": 1, "product_id": P2, "quantity": 10}]}])
    po = {"status": "pending", "warehouse_id": "wh_g5b_bdg", "entity_id": KSC, "created_at": now_iso()}
    await db.purchase_orders.insert_many([
        {**po, "id": "po_g5b_1", "po_number": "PO-1", "expected_delivery_date": "2027-01-10", "source_so_ids": ["so_g5b_a"],
         "items": [{"product_id": P, "quantity": 1000, "received_qty": 200, "unit": "yard", "quantity_base": 1000,
                    "pr_allocations": [{"pr_id": "pr_g5b_a", "qty": 300}, {"pr_id": "pr_g5b_stok", "qty": 700}]}]},
        {**po, "id": "po_g5b_2", "po_number": "PO-2", "expected_delivery_date": "2027-01-05", "warehouse_id": "wh_g5b_jkt",
         "items": [{"product_id": P, "quantity": 400, "received_qty": 0, "unit": "yard"}]},
        {**po, "id": "po_g5b_3", "po_number": "PO-3", "entity_id": KANDA, "expected_delivery_date": "2027-01-20",
         "items": [{"product_id": P, "quantity": 500, "received_qty": 0, "unit": "yard"}]},
        # dibeli per roll: 100 roll = 5.000 yard; 10 roll (500 yard) milik pesanan D yang menunggu 800 yard
        {**po, "id": "po_g5b_4", "po_number": "PO-4", "expected_delivery_date": "2027-02-01", "source_so_ids": ["so_g5b_d"],
         "items": [{"product_id": P2, "quantity": 100, "received_qty": 0, "unit": "roll", "quantity_base": 5000,
                    "pr_allocations": [{"pr_id": "pr_g5b_d", "qty": 10}]}]},
        {**po, "id": "po_g5b_5", "po_number": "PO-5", "expected_delivery_date": "2027-02-02", "special_order_id": "od_g5b",
         "items": [{"product_id": P3, "quantity": 600, "received_qty": 0, "unit": "yard",
                    "pr_allocations": [{"pr_id": "pr_g5b_od", "qty": 600}]}]}])
    await db.interco_transactions.insert_one(
        {"id": "ic_g5b", "number": "IC-1", "role": "buyer", "status": "confirmed", "buyer_entity_id": KSC,
         "seller_entity_id": KANDA, "due_date": "2027-02-01", "source_order_id": "so_g5b_c", "source_order_number": "SO-C",
         "items": [{"product_id": P, "quantity": 200, "quantity_base": 200}]})
    await db.special_orders.insert_one({"id": "od_g5b", "number": "OD-1", "status": "in_procurement", "customer_id": "c1"})
    await db.sales_orders.insert_many([_so("so_g5b_a", P, 250), _so("so_g5b_b", P, 100), _so("so_g5b_c", P, 120),
                                       _so("so_g5b_d", P2, 800)])


def _per(rows, pid=P):
    return {r["number"]: (r["qty"], r["qty_terikat"], r["qty_bebas"]) for r in rows if r["product_id"] == pid}


async def test_terikat_dihitung_per_jumlah(dunia):
    from services import pasokan_bebas as pb
    rows = await pb.baris([P])
    assert _per(rows) == {"PO-1": (800, 250, 550), "PO-2": (400, 100, 300), "IC-1": (200, 120, 80), "PO-3": (500, 0, 500)}
    assert all(r["bound_so"] is False for r in rows), "masih ada sisa bebas → bukan 'seluruhnya terikat'"


async def test_satuan_beli_dihitung_ke_satuan_dasar(dunia):
    """10 roll × 50 = 500 yard tertaut ke pesanan D; kurangnya 800, sisa 300 mengambil dari kedatangan yang sama."""
    from services import pasokan_bebas as pb
    assert _per(await pb.baris([P2]), P2) == {"PO-4": (5000, 800, 4200)}


async def test_pesanan_khusus_mengikat_selama_belum_batal(db, dunia):
    from services import pasokan_bebas as pb
    r = (await pb.baris([P3]))[0]
    assert (r["qty_terikat"], r["qty_bebas"], r["bound_so"]) == (600, 0, True)
    await db.special_orders.update_one({"id": "od_g5b"}, {"$set": {"status": "cancelled"}})
    try:
        r = (await pb.baris([P3]))[0]
        assert (r["qty_terikat"], r["qty_bebas"], r["bound_so"]) == (0, 600, False)
    finally:
        await db.special_orders.update_one({"id": "od_g5b"}, {"$set": {"status": "in_procurement"}})


async def test_pesanan_yang_sudah_terisi_melepas_ikatannya(db, dunia):
    """Pesanan A terisi dari stok: 250 yang tadi terikat di PO-1 menjadi bebas; antrean pesanan B tetap di PO-2."""
    from services import pasokan_bebas as pb
    await db.sales_orders.update_one({"id": "so_g5b_a"}, {"$set": {
        "has_backorder": False, "backorders.0.backorder_qty": 0, "backorders.0.status": "fulfilled"}})
    try:
        assert _per(await pb.baris([P]))["PO-1"] == (800, 0, 800)
    finally:
        await db.sales_orders.update_one({"id": "so_g5b_a"}, {"$set": {
            "has_backorder": True, "backorders.0.backorder_qty": 250, "backorders.0.status": "waiting_stock"}})


async def test_po_lama_tanpa_rincian_alokasi(db, dunia):
    """PO lama hanya menyimpan `source_so_ids`: yang terikat sebanyak kurangnya pesanan itu, bukan seluruh PO."""
    from services import pasokan_bebas as pb
    await db.purchase_orders.update_one({"id": "po_g5b_1"}, {"$unset": {"items.0.pr_allocations": ""}})
    try:
        assert _per(await pb.baris([P]))["PO-1"] == (800, 250, 550)
    finally:
        await db.purchase_orders.update_one({"id": "po_g5b_1"}, {"$set": {"items.0.pr_allocations": [
            {"pr_id": "pr_g5b_a", "qty": 300}, {"pr_id": "pr_g5b_stok", "qty": 700}]}})


async def test_pindah_gudang_yang_sudah_dipesan_terikat(db, dunia):
    from services import pasokan_bebas as pb
    await db.warehouse_transfers.insert_one({"id": "trf_g5b", "number": "TRF-1", "status": "in_transit",
                                             "source_warehouse_id": "wh_g5b_jkt", "dest_warehouse_id": "wh_g5b_bdg"})
    ids = [await _roll(db, P2, "wh_g5b_jkt", n, owner=KANDA, status="in_transit_transfer", transfer_ref={"id": "trf_g5b"}, **k)
           for n, k in ((70, {}), (30, {"reserved_ref": {"type": "sales_order", "id": "so_x"}}))]
    try:
        assert _per(await pb.baris([P2]), P2)["TRF-1"] == (100, 30, 70)
    finally:
        await db.inventory_rolls.delete_many({"id": {"$in": ids}})


async def test_katalog_sales_memakai_jumlah_bebas(dunia):
    from services.sales_stock_service import apply_global
    p = {"id": P}
    await apply_global([p], KSC)
    assert (p["incoming_so_qty"], p["incoming_restock_qty"]) == (350, 1350)   # antar-PT bukan barang baru bagi grup
    assert p["entity_incoming_qty"] == 1400 and p["entity_incoming_free_qty"] == 930


async def test_katalog_semua_pt_menulis_yang_bebas_di_pt_pelanggan(klien, sesi, dunia):
    """"Semua PT" + pelanggan Kanda: katalog diminta untuk PT pelanggan, jadi yang akan datang = angka PT itu, bukan grup."""
    h = {**await sesi("admin@kainnusantara.id"), "X-Entity-Id": "all"}

    async def bebas(**par):
        r = await klien.get("/api/products/katalog", headers=h, params={"ids": P, "per": "barang", **par})
        assert r.status_code == 200, r.text
        [x] = r.json()["items"]
        return x.get("entity_incoming_free_qty"), x["incoming_restock_qty"]
    assert (await bebas(entity_id=KANDA), await bebas(entity_id=KSC)) == ((500, 1350), (930, 1350))
    assert await bebas() == (None, 1350), "tanpa pelanggan = jumlah grup"


async def test_ekatalog_memakai_yang_masih_bebas(dunia):
    """E-katalog hanya memakai kedatangan yang masih punya sisa bebas (tanpa angka stok)."""
    from services.ekatalog_barang import stok_teks
    t = await stok_teks([P, P3])
    assert sorted(t[P][1]) == ["2027-01-05", "2027-01-10", "2027-01-20"] and t[P3][1] == []


async def test_tiga_angka_per_kota(klien, sesi, akun, dunia):
    h = await sesi(await akun("sales"))
    r = await klien.get(f"/api/stock/figures/{P}", headers=h, params={"city": "Bandung", "entity_id": KSC})
    assert r.status_code == 200, r.text
    s = r.json()["sales"]
    assert (s["tersedia"]["qty"], s["dipesan"]["qty"], s["akan_datang"]["qty"]) == (450, 90, 930)
    kota = {k["kota"]: k for k in s["per_kota"]}
    assert (kota["bandung"]["tersedia"], kota["bandung"]["dipesan"], kota["bandung"]["akan_datang"]) == (300, 90, 550)
    assert (kota["jakarta"]["tersedia"], kota["jakarta"]["dipesan"], kota["jakarta"]["akan_datang"]) == (150, 0, 300)
    assert kota[""]["akan_datang"] == 80 and kota[""]["nama"] == "Lokasi belum ditentukan"
    assert kota["bandung"]["dipilih"] is True and s["per_kota"][0]["kota"] == "bandung"
    assert [(d["nomor"], d["perkiraan"], d["qty_bebas"]) for d in s["kedatangan"]] == [
        ("PO-2", "2027-01-05", 300), ("PO-1", "2027-01-10", 550), ("IC-1", "2027-02-01", 80)]
    assert s["akan_datang"]["perkiraan"] == "2027-01-05"
    assert s["tidak_bisa_dipesan"] == 60, "60 yard grade BS tidak dihitung tersedia"
    assert (s["pt_lain"]["tersedia"], s["pt_lain"]["akan_datang"]) == (1000, 500)


async def test_barang_yang_digabung_di_layar_sales_dijumlah_server(klien, sesi, akun, dunia):
    """Grade/asal disembunyikan dari sales → dua barang tampil sebagai satu pilihan; tiga angkanya jumlah keduanya."""
    h = await sesi(await akun("sales"))
    async def angka(pid, **param):
        r = await klien.get(f"/api/stock/figures/{pid}", headers=h, params={"entity_id": KSC, "city": "Bandung", **param})
        assert r.status_code == 200, r.text
        return r.json()["sales"]
    a, b, g = await angka(P), await angka(P2), await angka(P, gabung=f"{P},{P2}")
    for k in ("tersedia", "dipesan", "akan_datang"):
        assert g[k]["qty"] == a[k]["qty"] + b[k]["qty"]
    assert len(g["kedatangan"]) == len(a["kedatangan"]) + len(b["kedatangan"])
    kota = {x["kota"]: x for x in g["per_kota"]}
    assert kota["bandung"]["akan_datang"] == 550 + 4200 and kota["bandung"]["perkiraan"] == "2027-01-10"


async def test_tiga_angka_bisa_dijumlahkan_sampai_stok_gudang(db, klien, sesi, akun, dunia):
    """Roll yang ditahan untuk makloon dulu mengurangi Tersedia tanpa muncul di mana pun. Hitungan tangan (yard):
    bebas 200 (150 terkunci makloon di roll 350), dipesan 80, karantina 40, grade BS 30 → stok gudang 500."""
    pid, wid = "prd_g5b_mkl", "wh_g5b_bdg"
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": "Kain Ditahan Makloon", "base_unit": "yard",
                                  "status": "active", "price": 10_000, "created_at": now_iso()})
    rid = await _roll(db, pid, wid, 350)
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"length_reserved": 150, "length_reservations": [
        {"id": "rsv_mk", "qty": 150, "status": "reserved", "created_at": now_iso(),
         "ref": {"type": "makloon", "id": "res_g5b", "number": "MKO-9", "mko_id": "mko_g5b", "mko_number": "MKO-9", "entity_id": KSC}}]}})
    await _roll(db, pid, wid, 80, status="reserved", reserved_ref={"type": "sales_order", "id": "so_lama"})
    await _roll(db, pid, wid, 40, status="quarantine")
    await _roll(db, pid, wid, 30, grade="BS")
    s = (await klien.get(f"/api/stock/figures/{pid}", headers=await sesi(await akun("sales")),
                         params={"entity_id": KSC, "city": "Bandung"})).json()["sales"]
    assert (s["tersedia"]["qty"], s["dipesan"]["qty"], s["untuk_makloon"], s["tidak_bisa_dipesan"], s["di_gudang"]) == (200, 80, 150, 70, 500)
    k = next(x for x in s["per_kota"] if x["kota"] == "bandung")
    assert (k["tersedia"], k["dipesan"], k["untuk_makloon"], k["tidak_bisa_dipesan"]) == (200, 80, 150, 70)


def test_perkiraan_yang_sudah_lewat_tidak_menutupi_yang_masih_berlaku(monkeypatch):
    from services import stok_sales
    monkeypatch.setattr(stok_sales, "tanggal_buku", lambda: "2027-01-08")
    assert stok_sales._terdekat(["2027-01-05", "2027-01-10", "", "2027-02-01"]) == "2027-01-10"
    assert stok_sales._terdekat(["2027-01-02", "2027-01-05"]) == "2027-01-05" and stok_sales._terdekat([""]) == ""


async def test_tersedia_sama_dengan_yang_bisa_dicadangkan(klien, sesi, akun, dunia):
    from services import alokasi_pesanan as ap
    from services.config_service import get_allocation_policy
    s = (await klien.get(f"/api/stock/figures/{P}", headers=await sesi(await akun("sales")),
                         params={"entity_id": KSC})).json()["sales"]
    ctx = ap.dari_checkout(order_id="", entity_id=KSC, customer_id="", kota_pelanggan="",
                           kebijakan=await get_allocation_policy(KSC, {}), grade_wajib={}, mutu_minimum="")
    assert s["tersedia"]["qty"] == (await ap.stok_layak(ctx, P, 0.0))["available"] == 450


async def test_nomor_dokumen_pt_di_luar_izin_tidak_ikut(klien, sesi, akun, dunia):
    r = await klien.get(f"/api/stock/figures/{P}", headers=await sesi(await akun("sales")), params={"entity_id": KSC})
    assert "PO-3" not in r.text


async def test_tanya_kn_memakai_tiga_angka_yang_sama(db, klien, sesi, akun, dunia, peran_tanpa_acuan):
    from types import SimpleNamespace
    from services import ai_tools
    from services import analytics_engine as engine
    u = await akun("sales")
    ctx = SimpleNamespace(allowed_entity_ids=[KSC], active_entity_id=KSC, is_cross_entity=False, can_view_combined=False, view_all=False)
    args = {"record_type": "stok_barang", "period": None, "limit": 50, "filters": [{"dimension": "product", "op": "in", "values": [P]}]}
    out = await ai_tools.list_records(args, await db.users.find_one({"id": u["id"]}, {"_id": 0}), ctx)
    layar = (await klien.get(f"/api/stock/figures/{P}", headers=await sesi(u), params={"entity_id": KSC})).json()["sales"]
    j = out["rows"][0]
    assert (j["available"], j["reserved"], j["incoming"], j["eta"]) == (
        layar["tersedia"]["qty"], layar["dipesan"]["qty"], layar["akan_datang"]["qty"], layar["akan_datang"]["perkiraan"])
    assert {r["doc"] for r in out["rows"] if r["doc"]} == {d["nomor"] for d in layar["kedatangan"]}
    with pytest.raises(engine.AnalyticsError):
        await ai_tools.list_records({**args, "filters": []}, u, ctx)
    with pytest.raises(engine.AnalyticsError):
        await ai_tools.list_records(args, await akun(await peran_tanpa_acuan({"task": ["view"]}, label="Tanpa Produk G5B")), ctx)
