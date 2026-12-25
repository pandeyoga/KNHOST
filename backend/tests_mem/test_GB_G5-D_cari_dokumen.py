"""G5-D — kotak cari daftar dokumen: kode dan nama barang dicari seperti TERLIHAT pelaku, sama dengan daftar barang."""
import pytest

from core_utils import now_iso
from tests_mem.g5d_catat import catat

KSC = "ent_ksc"
SKU, NAMA = "KF-WV21000099-I-QYP-004-BS", "Kain Berkas BS"
RAHASIA = ("-QYP-", "QYP-004", "-I-QYP", "Berkas BS")
TERLIHAT = ("KF-WV21000099", "berkas", "Kain Berkas")
#: jalur → izin yang dibutuhkan peran uji
DAFTAR = {
    "/api/sales-orders": {"order": ["view"]},
    "/api/purchase-orders": {"purchase_order": ["view"]},
    "/api/purchase-requisitions": {"purchase_requisition": ["view"]},
    "/api/supplier-contracts": {"supplier_contract": ["view"]},
    "/api/customers/cus_g5dd/card/orders": {"customer": ["view"], "order": ["view"]},
    "/api/customers/cus_g5dd/card/shipments": {"customer": ["view"], "order": ["view"]},
    "/api/customers/cus_g5dd/card/products": {"customer": ["view"], "order": ["view"]},
    "/api/customers/cus_g5dd/card/invoices": {"customer": ["view"], "order": ["view"]},
    "/api/suppliers/sup_g5dd/card/po": {"supplier": ["view"], "purchase_order": ["view"]},
    "/api/suppliers/sup_g5dd/card/tagihan": {"supplier": ["view"], "vendor_bill": ["view"]},
}


@pytest.fixture(scope="module")
async def isi(aplikasi, db):
    kini = now_iso()
    barang = {"product_id": "prod_g5dd", "sku": SKU, "product_name": NAMA, "quantity": 2, "base_quantity": 2, "unit": "yard", "base_unit": "yard", "price": 10, "line_total": 20}
    dasar = {"entity_id": KSC, "created_at": kini, "items": [barang]}
    await db.products.insert_one({"id": "prod_g5dd", "sku": SKU, "name": NAMA, "grade": "BS", "base_unit": "yard", "status": "active", "price": 10,
                                  "variant_attrs": {"grade": "BS", "origin": "I"}, "created_at": kini})
    await db.customers.insert_one({"id": "cus_g5dd", "name": "Toko Berkaslain", "entity_id": KSC, "status": "active", "created_at": kini})
    await db.suppliers.insert_one({"id": "sup_g5dd", "name": "Pabrik Lain", "entity_id": KSC, "status": "active", "partner_kind": "supplier", "goods_type": "product", "created_at": kini})
    await db.sales_orders.insert_one({**dasar, "id": "so_g5dd", "number": "SO-D1", "customer_id": "cus_g5dd", "customer_name": "Toko D", "status": "shipped", "payment_status": "unpaid", "order_type": "regular", "grand_total": 20})
    await db.shipments.insert_one({"id": "sj_g5dd", "shipment_no": "SJ-D1", "order_id": "so_g5dd", "order_number": "SO-D1", "entity_id": KSC, "product_id": "prod_g5dd", "sku": SKU,
                                   "product_name": NAMA, "qty": 2, "unit": "yard", "status": "delivered", "created_at": kini})
    await db.purchase_orders.insert_one({**dasar, "id": "po_g5dd", "po_number": "PO-D1", "supplier_id": "sup_g5dd", "supplier_name": "Pabrik D", "status": "approved"})
    await db.purchase_requisitions.insert_one({**dasar, "id": "pr_g5dd", "number": "PR-D1", "status": "draft"})
    await db.vendor_bills.insert_one({**dasar, "id": "vb_g5dd", "bill_number": "VB-D1", "supplier_id": "sup_g5dd", "supplier_name": "Pabrik D", "status": "approved", "grand_total": 20, "payments": []})
    await db.supplier_contracts.insert_one({"id": "ktr_g5dd", "contract_number": "KTR-D1", "entity_id": KSC, "partner_id": "sup_g5dd", "partner_name": "Pabrik D", "title": "Kontrak",
                                            "product_id": "prod_g5dd", "product_sku": SKU, "product_name": NAMA, "contract_type": "purchase", "status": "active", "created_at": kini})
    yield
    for k in ("products", "customers", "suppliers", "sales_orders", "shipments", "purchase_orders", "purchase_requisitions", "vendor_bills", "supplier_contracts"):
        await db[k].delete_many({"id": {"$regex": "_g5dd$"}})


async def _jumlah(klien, kepala, jalur, kata):
    r = await klien.get(jalur, headers={**kepala, "X-Entity-Id": KSC}, params={"page": 1, "page_size": 10, "q": kata})
    assert r.status_code == 200, (jalur, r.text)
    return r.json()["total"]


async def test_bagian_yang_disamarkan_tidak_bisa_dicari_di_dokumen(isi, klien, akun, sesi, peran_tanpa_acuan):
    izin = {}
    for butuh in DAFTAR.values():
        for modul, aksi in butuh.items():
            izin[modul] = aksi
    kepala = await sesi(await akun(await peran_tanpa_acuan(izin)))
    salah = [(j, k, "ditemukan") for j in DAFTAR for k in RAHASIA if await _jumlah(klien, kepala, j, k)]
    salah += [(j, k, "tidak ditemukan") for j in DAFTAR for k in TERLIHAT if not await _jumlah(klien, kepala, j, k)]
    assert not salah, salah


async def test_yang_melihat_kode_utuh_mendapat_hasil_yang_sama(isi, klien, kepala_admin):
    assert not [(j, k) for j in DAFTAR for k in RAHASIA + TERLIHAT if await _jumlah(klien, kepala_admin, j, k) != 1]


async def test_tanpa_atribut_tersembunyi_kuerinya_tidak_berubah(isi, db, akun, monkeypatch):
    from pagination import build_search, merge_query
    from services.cari_dokumen import saring_cari
    dasar, kolom = {"entity_id": KSC}, ["number", "items.sku", "items.product_name"]
    with catat(monkeypatch, db) as c:
        q = await saring_cari("sales_orders", dasar, " Berkas ", kolom, await akun("admin"))
    assert q == merge_query(dasar, build_search("Berkas", kolom)) and not c.baca("sales_orders")
    assert await saring_cari("sales_orders", dasar, "  ", kolom) == dasar


async def test_satu_kata_biasa_tidak_mendaftar_semua_kode(isi, klien, db, akun):
    """Kata yang pasti terlihat memakai saringan teks biasa; kata yang hanya ada di ekor nama yang disamarkan tidak ketemu."""
    from pagination import build_search
    from services.cari_dokumen import klausa_cari
    sales, kolom = await akun("sales"), ["number", "items.sku", "items.product_name"]
    dasar = {"id": {"$in": ["so_g5dd", "so2_g5dd"]}}
    assert await klausa_cari("sales_orders", dasar, "berkas", kolom, sales) == build_search("berkas", kolom)
    await db.sales_orders.insert_one({"id": "so2_g5dd", "number": "SO-D2", "entity_id": KSC, "items": [
        {"product_id": "prod_g5dd", "sku": SKU, "product_name": NAMA + " LOT QYPX9"}]})
    for kata, ada in (("QYPX9", 0), ("berkas", 2), ("WV21000099", 2)):
        klausa = await klausa_cari("sales_orders", dasar, kata, kolom, sales)
        assert await db.sales_orders.count_documents({"$and": [dasar, klausa]}) == ada, kata


async def test_mutasi_dan_pilihan_barang(isi, klien, db, akun, sesi, kepala_admin, peran_tanpa_acuan):
    await db.inventory_movements.insert_one({"id": "mov_g5dd", "product_id": "prod_g5dd", "owner_entity_id": KSC, "movement_type": "receive", "quantity": 1, "lot": "LOTQYP9", "timestamp": now_iso()})
    kepala = await sesi(await akun(await peran_tanpa_acuan({"product": ["view"], "repair_order": ["view", "create"]})))
    assert await _jumlah(klien, kepala_admin, "/api/inventory/movements", "LOTQYP9") == 1
    assert await _jumlah(klien, kepala, "/api/inventory/movements", "LOTQYP9") == 0

    async def pilihan(h, kata):
        r = await klien.get("/api/repair-orders/target-products", headers={**h, "X-Entity-Id": KSC}, params={"q": kata})
        assert r.status_code == 200, r.text
        return [p["id"] for p in r.json()]
    for kata in RAHASIA:
        assert "prod_g5dd" not in await pilihan(kepala, kata) and "prod_g5dd" in await pilihan(kepala_admin, kata), kata
    for kata in TERLIHAT:
        assert "prod_g5dd" in await pilihan(kepala, kata), kata
    await db.inventory_movements.delete_one({"id": "mov_g5dd"})


async def test_unduhan_mencari_dengan_aturan_yang_sama(isi, akun, peran_tanpa_acuan):
    from services.export_engine import _search_clause
    ds = {"id": "x", "label": "Uji", "collection": "sales_orders", "search_fields": ["number", "items.sku", "items.product_name"]}
    terbatas = await akun(await peran_tanpa_acuan({"order": ["view"], "data_export": ["view", "export"]}))
    from db import db
    for siapa, kata, ada in ((terbatas, "QYP-004", 0), (terbatas, "berkas", 1), (await akun("admin"), "QYP-004", 1)):
        klausa, _ = await _search_clause(ds, kata, {"entity_id": KSC, "id": "so_g5dd"}, siapa)
        assert await db.sales_orders.count_documents({"$and": [{"id": "so_g5dd"}, klausa]}) == ada, (siapa["role"], kata)
