"""G5-D — angka jumlah memuat SEMUA baris, bukan baris sampai batas baca. Tiruan basis data di sini dibuat patuh pada
`to_list(n)` (bawaannya mengabaikan n), sehingga pembaca berbatas memang terpotong seperti di MongoDB sungguhan."""
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso

KSC = "ent_ksc"
N = 1012


@pytest.fixture(autouse=True)
def patuh_batas(monkeypatch):
    import mongomock_motor as mm

    async def to_list(self, length=None, **_):
        out = []
        async for d in self:
            out.append(d)
            if length and len(out) >= length:
                break
        return out
    for kls in (mm.AsyncCursor, mm.AsyncCommandCursor):
        monkeypatch.setattr(kls, "to_list", to_list)


@pytest.fixture(scope="module")
async def isi(aplikasi, db):
    lama = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
    await db.product_templates.insert_many([{"id": f"tpl_ak_{i:04d}", "name": f"Induk Angka {i:04d}", "code": f"AK{i:04d}", "base_unit": "yard",
                                             "status": "active", "created_at": lama} for i in range(N)])
    await db.products.insert_many([{"id": f"prd_ak_{i:04d}", "sku": f"AKG-{i:04d}", "name": f"Kain Angka {i:04d}", "base_unit": "yard",
                                    "price": 1000, "status": "active", "stage": "finished", "template_id": f"tpl_ak_{i:04d}",
                                    "reorder_point": 500 if i == N - 1 else 0, "created_at": lama} for i in range(N)])
    await db.entity_prices.insert_many([{"id": f"ep_ak_{i:04d}", "product_id": f"prd_ak_{i:04d}", "entity_id": KSC, "sell_price": 1500,
                                         "status": "active", "created_at": lama, "is_listed": i != 0} for i in range(N)])
    gudang = (await db.warehouses.find_one({}, {"_id": 0, "id": 1}))["id"]
    await db.inventory_balances.insert_many([{"id": f"bal_ak_{i:04d}", "product_id": f"prd_ak_{i:04d}", "warehouse_id": gudang,
                                              "owner_entity_id": KSC, "available_qty": 300, "physical_qty": 300, "on_hand_qty": 300,
                                              "reserved_qty": 0, "updated_at": lama, "created_at": lama} for i in range(N)])
    await db.purchase_orders.insert_many([{
        "id": f"po_ak_{i:04d}", "po_number": f"KSC/PO-A{i:04d}", "entity_id": KSC, "supplier_id": "sup_ak", "supplier_name": "Pemasok Angka",
        "status": "completed", "created_at": lama, "total_amount": 1000, "grand_total": 1000,
        "items": [{"id": f"pol_{i}", "line_id": f"pol_{i}", "product_id": f"prd_ak_{i:04d}", "quantity": 10, "received_qty": 10, "price": 100, "unit": "yard"}]}
        for i in range(N)])
    await db.vendor_bills.insert_many([{
        "id": f"bill_ak_{i:04d}", "bill_number": f"BILL-A{i:04d}", "po_id": f"po_ak_{i:04d}", "entity_id": KSC, "supplier_id": "sup_ak",
        "supplier_name": "Pemasok Angka", "status": "posted", "grand_total": 1000, "ppn_amount": 100, "dpp": 900, "amount_paid": 0,
        "bill_date": lama[:10], "created_at": lama,
        "items": [{"po_line_id": f"pol_{i}", "line_id": f"pol_{i}", "product_id": f"prd_ak_{i:04d}", "billed_qty": 4}]} for i in range(N)])
    return f"prd_ak_{N - 1:04d}"


async def test_daftar_harga_menghitung_dan_mencari_semua_barang(isi, klien, kepala_admin):
    async def harga(**p):
        r = await klien.get("/api/pricelist", params={"entity_id": KSC, **p}, headers=kepala_admin)
        assert r.status_code == 200, r.text
        return r.json()
    d = await harga(page=1, page_size=20)
    assert len(d["items"]) == 20 and d["summary"]["with_entity_price"] >= N - 1 and d["total"] >= N
    assert [r["product_id"] for r in (await harga(page=1, page_size=20, search=f"AKG-{N - 1:04d}"))["items"]] == [isi]
    asal = [(await harga(page=1, page_size=20, search=f"AKG-{i:04d}"))["items"][0]["price_source"] for i in (0, 1)]
    assert asal == ["global", "entity"]   # harga khusus yang tidak didaftarkan tidak dipakai


async def test_stok_diam_hutang_dan_penerimaan_belum_ditagih_lengkap(isi, klien, kepala_admin):
    async def ambil(jalur, **p):
        r = await klien.get(f"/api{jalur}", params={"entity_id": KSC, **p}, headers={**kepala_admin, "X-Entity-Id": KSC})
        assert r.status_code == 200, r.text
        return r.json()
    d = await ambil("/reports/stock-aging", days_threshold=30, page=1, page_size=10, q="AKG-")
    assert d["total"] == N and len(d["items"]) == 10
    d = await ambil("/vendor-bills/payables/by-supplier")   # Hutang per Pemasok; ringkasan hutang per PO yang lama ditutup PP-02
    baris = next(s for s in d["rows"] if s["supplier_id"] == "sup_ak")
    assert (baris["outstanding"], baris["bill_count"]) == (1000.0 * N, N)
    from services.contra_bon_service import billable_bills, unbilled_receipts
    d = await unbilled_receipts(supplier_id="sup_ak")
    assert (d["po_count"], d["total_value"]) == (N, 600.0 * N)   # diterima 10, ditagih 4 @ 100
    assert len(await billable_bills("sup_ak", KSC)) == N
    from services.input_tax_service import eligible_vendor_bills
    assert sum(b["supplier_id"] == "sup_ak" for b in await eligible_vendor_bills(KSC)) == N


async def test_pilihan_induk_dan_papan_tahap_memuat_semua(isi, klien, kepala_admin):
    d = (await klien.get("/api/product-templates", params={"ringkas": True}, headers=kepala_admin)).json()
    ada = {t["id"]: t for t in d if t["id"].startswith("tpl_ak_")}
    assert len(ada) == N and ada["tpl_ak_0000"]["name"] == "Induk Angka 0000" and ada["tpl_ak_0000"]["base_unit"] == "yard"
    penuh = (await klien.get("/api/product-templates", params={"search": "Induk Angka 0003"}, headers=kepala_admin)).json()
    assert [t["id"] for t in penuh] == ["tpl_ak_0003"] and penuh[0]["price_max"] == 1000
    d = (await klien.get("/api/rnd/lifecycle-board", headers=kepala_admin)).json()
    from db import db
    assert d["total"] == await db.products.count_documents({}) == sum(d["counts"].values())


async def test_stok_menipis_memeriksa_semua_barang_tanpa_membanjiri(isi, db):
    from services import notification_service as ns
    menipis = await ns._barang_menipis(100.0)
    assert (isi, 300.0, 500.0) in [(p["id"], t, a) for p, t, a in menipis]   # barang terakhir: titik pesannya sendiri 500
    assert "prd_ak_0000" not in {p["id"] for p, *_ in menipis}               # 300 tersedia, ambang bawaan 100
    await db.inventory_balances.update_many({"product_id": {"$regex": "^prd_ak_00"}}, {"$set": {"available_qty": 5}})
    try:
        await db.notifications.delete_many({"type": "low_stock"})
        await ns.generate_system_notifications()
        ref = {r.split("#")[0] for r in await db.notifications.distinct("ref", {"ref": {"$regex": "^low_stock:"}})}   # `#penerima`
        assert f"low_stock:{isi}" in ref and "low_stock:ringkasan" in ref and len(ref) == ns.MENIPIS_SATUAN + 1
    finally:
        await db.inventory_balances.update_many({"product_id": {"$regex": "^prd_ak_00"}}, {"$set": {"available_qty": 300}})


async def test_uang_masuk_dan_kpi_bulan_ini_sama_walau_riwayat_disaring(aplikasi, db, monkeypatch):
    from services import home_service, komisi_kb0, sales_force_service as sf
    kini = datetime.now(timezone.utc)
    lalu = (kini - timedelta(days=150)).isoformat()
    await db.users.insert_one({"id": "usr_ak", "name": "Sales Angka", "role": "sales", "status": "active", "entity_ids": [KSC], "home_entity_id": KSC})
    await db.customers.insert_one({"id": "cus_ak", "name": "Toko Angka", "assigned_sales_id": "usr_ak", "entity_id": KSC, "status": "active"})

    def so(i, dibuat, bayar, **kw):
        return {"id": f"so_ak_{i}", "number": f"KSC/SO-A{i}", "customer_id": "cus_ak", "entity_id": KSC, "status": "done", "grand_total": 1000,
                "sales_id": "usr_ak", "created_at": dibuat, "items": [], "payments": [{"amount": a, "date": d, "created_at": d} for a, d in bayar], **kw}
    await db.sales_orders.insert_many([
        so(1, lalu, [(400, lalu), (100, kini.isoformat())]), so(2, lalu, [(1000, lalu)]), so(3, kini.isoformat(), []),
        so(4, lalu, [(250, kini.strftime("%Y-%m-%d"))])])
    rumah = await home_service.admin_home(KSC)
    assert rumah["sales"]["collected_mtd"] >= 350
    bulan = home_service._current_month()
    disaring = await sf.sales_kpi("usr_ak", bulan, KSC), await sf.compute_commission("usr_ak", bulan, KSC)
    assert (disaring[0]["total_collected"], disaring[0]["total_sales"], disaring[0]["orders_count"]) == (350, 1000, 1)
    riwayat = await sf.commission_history("usr_ak", "month", bulan, 6, KSC, kini=disaring[1])
    assert riwayat == [{"period": r["period"], "total_sales": c["kpi"]["total_sales"], "total_collected": c["kpi"]["total_collected"],
                        "achievement_pct": c["achievement_pct"], "total_incentive": c["total_incentive"]}
                       for r in riwayat for c in [await sf.compute_commission("usr_ak", r["period"], KSC)]] and len(riwayat) == 6
    monkeypatch.setattr(komisi_kb0, "saring_periode", lambda *_a: {})
    utuh = await sf.sales_kpi("usr_ak", bulan, KSC), await sf.compute_commission("usr_ak", bulan, KSC)
    assert disaring == utuh


async def test_untung_rugi_per_kelompok_sama_dengan_sekaligus(isi, db, monkeypatch):
    from services import muat_data, profitability_service as ps
    kini = now_iso()
    for i in range(7):
        await db.sales_orders.insert_one({
            "id": f"so_ur_{i}", "number": f"KSC/SO-U{i}", "customer_id": "cus_ur", "customer_name": "Toko Untung", "entity_id": KSC,
            "status": "shipped" if i < 5 else "confirmed", "created_at": kini, "grand_total": 5000 + i, "subtotal": 5000 + i,
            "items": [{"product_id": f"prd_ak_000{i}", "sku": f"AKG-000{i}", "product_name": f"Kain {i}", "quantity": 5, "base_quantity": 5,
                       "unit": "yard", "base_unit": "yard", "price": 1000, "subtotal": 5000 + i, "line_total": 5000 + i, "unit_cost": 0 if i % 2 else 600}]})
        if i < 3:
            await db.shipments.insert_one({"id": f"sj_ur_{i}", "order_id": f"so_ur_{i}", "status": "delivered", "created_at": kini, "product_id": f"prd_ak_000{i}",
                                           "entity_id": KSC, "qty": 5, "rolls": [{"id": f"r{i}", "length": 5, "unit_cost": 700 if i else 0}]})
    saring = {"entity_id": KSC}
    sekaligus = await ps.profitability(scope=saring, entity_id=KSC)
    asli = muat_data.per_kelompok
    monkeypatch.setattr(ps, "per_kelompok", lambda kursor, n=2: asli(kursor, 2))
    per_dua = await ps.profitability(scope=saring, entity_id=KSC)
    for d in (sekaligus, per_dua):
        d.pop("generated_at", None)
    assert per_dua == sekaligus


async def test_unduhan_faktur_keluaran_masukan_dan_retur_terpisah(aplikasi, klien, kepala_admin, db):
    kini = now_iso()
    dasar = {"entity_id": KSC, "customer_id": "cus_fk", "customer_name": "Toko Faktur", "status": "normal", "created_at": kini, "faktur_date": kini}
    await db.tax_invoices.insert_many([
        {**dasar, "id": "fk_1", "number": "FKT-U1", "dpp": 1000, "ppn_amount": 110},   # data lama tanpa jenis dokumen = faktur
        {**dasar, "id": "fk_2", "number": "FKT-U2", "dpp": 2000, "ppn_amount": 220, "doc_kind": "faktur"},
        {**dasar, "id": "fk_3", "number": "FKT-U3", "dpp": 500, "ppn_amount": 55, "doc_kind": "retur", "credit_note_number": "NK-1"}])
    await db.tax_invoices_in.insert_one({"id": "fm_1", "number": "FPM-U1", "nsfp": "0100", "entity_id": KSC, "supplier_name": "Pemasok Faktur",
                                         "dpp": 700, "ppn_amount": 77, "status": "recorded", "faktur_date": kini, "created_at": kini})

    async def nomor(dataset):
        r = await klien.post("/api/export-center/preview", headers={**kepala_admin, "X-Entity-Id": KSC}, json={"dataset": dataset, "limit": 50})
        assert r.status_code == 200, r.text
        return {b["number"] for b in r.json()["rows"]}
    assert {"FKT-U1", "FKT-U2"} <= await nomor("tax_invoices") and "FKT-U3" not in await nomor("tax_invoices")
    assert await nomor("tax_invoice_returns") == {"FKT-U3"}
    assert await nomor("tax_invoices_in") == {"FPM-U1"}
