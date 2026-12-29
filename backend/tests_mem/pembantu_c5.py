"""C5 — pembantu fixture uji syarat bayar: toko, barang, pesanan, pesanan khusus, tunggakan, dan uang masuk."""
from __future__ import annotations

import importlib
import itertools
import uuid

import pytest

from core_utils import now_iso

_crt3 = importlib.import_module("tests_mem.pembantu_crt3")
KSC, JUTA = "ent_ksc", 1_000_000
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_c5_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"], "payment_method_codes": ["transfer"],
        "name": "BCA Penerimaan C5", "account_number": "555-333-4444", "holder_name": "PT Kain Suka Cita",
        "default_receiving_methods": ["transfer"], "show_on_documents": True, "entity_id": KSC})
    assert r.status_code == 200, r.text
    await db.warehouses.insert_one({"id": "wh_c5", "name": "Gudang C5", "entity_id": KSC, "city": "Bandung"})
    fin, gudang = await akun("finance"), await akun("warehouse")
    await db.users.update_one({"id": gudang["id"]}, {"$set": {"location_warehouse_ids": ["wh_c5"]}})
    return {"h": kepala_admin, "rek": r.json()["id"], "h_fin": await sesi(fin), "h_gudang": await sesi(gudang),
            "finance": {"id": fin["id"], "name": fin["name"], "role": "finance"}}


async def _toko(db) -> str:
    cus = _id("cus")
    await db.customers.insert_one({"id": cus, "name": f"Toko {cus[-4:]}", "entity_id": KSC, "status": "active",
                                   "addresses": [{"id": f"adr_{cus}", "label": "Utama", "city": "Bandung", "address": "Jl. Uji 5",
                                                  "recipient_name": "Bu Uji", "phone": "081200000005"}]})
    return cus


async def _barang(db, *panjang, prd: str = "", **lain) -> str:
    prd = prd or _id("prd")
    if not await db.products.find_one({"id": prd}):
        await db.products.insert_one({"id": prd, "sku": prd.upper(), "name": f"Kain {prd[-4:]}", "price": 10000, "base_unit": "meter",
                                      "status": "active", "lifecycle": "produksi", "category": "uji"})
    for p in panjang:
        await db.inventory_rolls.insert_one({"id": _id("roll"), "roll_no": f"C5-{next(_n)}", "product_id": prd, "owner_entity_id": KSC,
                                             "warehouse_id": "wh_c5", "status": "available", "active_movement": None, "length_remaining": float(p),
                                             "length_initial": float(p), "unit": "meter", "lot": "L-C5", "created_at": now_iso(), **lain})
    return prd


async def _pesan(klien, siap, cus: str, prd: str, term: str = "NET30", qty: int = 100, **lain) -> dict:
    r = await klien.post("/api/sales-orders", headers=siap["h"], json={
        "customer_id": cus, "shipping_address_id": f"adr_{cus}", "entity_id": KSC, "payment_term_code": term, "payment_method_code": "transfer",
        "receiving_account_id": siap["rek"], "items": [{"product_id": prd, "quantity": qty, "unit": "meter"}],
        "tax_override": "non_ppn", "tax_override_reason": "uji C5 tanpa PPN", "allow_backorder": True, **lain})
    assert r.status_code == 200, r.text
    return r.json()


async def _so(db, oid: str) -> dict:
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})


async def _lepas(klien, siap, oid: str, harap: int = 200) -> dict:
    r = await klien.post(f"/api/sales-orders/{oid}/review-release", headers=siap["h"], json={"note": "uji C5"})
    assert r.status_code == harap, r.text
    return r.json()


async def _tugas(db, oid: str, **q) -> list:
    return await db.wms_tasks.find({"order_id": oid, "flow_type": "outbound", "status": {"$ne": "cancelled"}, **q}, {"_id": 0}).to_list(None)


async def _bayar(siap, cus: str, oid: str, nominal: float) -> dict:
    from services import ar_receipt_service as ars
    return await ars.create_receipt({"customer_id": cus, "entity_id": KSC, "amount": nominal, "method": "transfer", "account_id": siap["rek"],
                                     "reference_no": f"TRF-C5-{next(_n)}", "allocations": [{"order_id": oid, "amount": nominal}]}, siap["finance"])


async def _menunggak(db, cus: str) -> str:
    """Tagihan Rp 1.000.000 telat 20 hari (batas bawaan 14)."""
    oid = await _crt3.pesanan_terkirim(db, cus, KSC, JUTA, telat=20)
    from services import customer_balance_service as cbs
    await cbs.refresh(cus, KSC)
    return oid


async def _izin(klien, siap, cus: str, oid: str, nominal: float = 1 * JUTA):
    r = await klien.post(f"/api/customers/{cus}/credit-override", headers=siap["h_fin"], json={
        "amount": nominal, "scope": "pesanan", "order_id": oid, "reason_code": "cr_jaminan", "reason": "ada giro mundur"})
    assert r.status_code == 200, r.text
    return await klien.post(f"/api/credit-overrides/{r.json()['id']}/decision", headers=siap["h_fin"], json={"decision": "approve", "reason": "ada giro mundur"})


async def _pesanan_khusus(klien, db, siap, cus: str, term: str = "CBD") -> tuple:
    """Pesanan khusus yang barangnya belum ada: pesanan penjualannya menunggu barang."""
    prd, od = await _barang(db), _id("od")
    so = await _pesan(klien, siap, cus, prd, term)
    assert so["status"] == "waiting_stock", so["status"]
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"source_special_order_id": od}})
    await db.special_orders.insert_one({"id": od, "number": f"OD-{od[-8:]}", "entity_id": KSC, "status": "in_production", "customer_id": cus,
                                        "linked_sales_order_id": so["id"], "linked_sales_order_number": so["number"], "created_at": now_iso()})
    return od, so["id"], prd


def _dipesan(so: dict) -> float:
    return round(sum(float(a["quantity"]) for a in so.get("allocations") or []), 2)


async def _sebagian(klien, db, siap, term="NET30"):
    cus = await _toko(db)
    prd = await _barang(db, 60)
    so = await _pesan(klien, siap, cus, prd, term)
    if term != "NET30":
        await _bayar(siap, cus, so["id"], 1 * JUTA)
    await _lepas(klien, siap, so["id"])
    assert [t["quantity"] for t in await _tugas(db, so["id"])] == [60]
    return cus, prd, so["id"]


async def _biasa(klien, db, siap, term="NET30"):
    cus = await _toko(db)
    prd = await _barang(db, 100)
    return cus, prd, (await _pesan(klien, siap, cus, prd, term))["id"]


async def _berangkat(klien, siap, oid):
    """Buat pengiriman (sekali; yang sudah berangkat tidak dipakai lagi), lalu Berangkat → `pembantu_kirim.Jawaban`."""
    from db import db
    from tests_mem import pembantu_kirim as pk
    d = {"h_log": siap["h"], "wid": "wh_c5"}
    (k,) = await pk.siap_dimuat(klien, d, oid)
    ada = siap.setdefault("pj", {})
    if oid not in ada or not await db.perjalanan_kirim.find_one({"id": ada[oid], "status": "disusun"}):
        r = next(x for x in await pk.kiriman(klien, d, oid) if x["id"] == k["rencana_id"])
        ada[oid] = (await pk.susun_truk(klien, d, oid, r))["id"]
    x = await pk.isi_pengiriman(klien, d, ada[oid])
    return pk.Jawaban(x) if x.status_code != 200 else await pk.berangkatkan(klien, d, ada[oid])
