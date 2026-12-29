"""Dunia uji PP-07 — satu pemasok, satu lokasi (gudang transit + gudang simpan), dan barang yang dibeli lewat semua pintu PO.

Angkanya bisa dihitung tangan: 1 meter = 1,09361 yard; kain 150 g/m² x 1,5 m = 0,225 kg per meter."""
import uuid
from typing import Any, Dict

from core_utils import now_iso

KSC = "ent_ksc"
ADMIN = {"id": "usr_pp07", "name": "Uji PP-07", "email": "uji@pp07"}


def uid(x: str) -> str:
    return f"{x}_pp07_{uuid.uuid4().hex[:8]}"


async def dunia(db, *, pt: str = KSC) -> Dict[str, Any]:
    d = {k: uid(k) for k in ("sup", "sup2", "situs", "transit", "simpan")}
    d["pt"] = pt
    await db.warehouse_sites.insert_one({"id": d["situs"], "name": f"Lokasi {d['situs'][-4:]}", "city": "Bandung", "created_at": now_iso()})
    dasar = {"site_id": d["situs"], "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True, "zones": [], "created_at": now_iso()}
    await db.warehouses.insert_many([
        {"id": d["transit"], "code": f"T-{d['transit'][-5:]}", "name": "Gudang Transit PP07", "roles": ["transit"], **dasar},
        {"id": d["simpan"], "code": f"A-{d['simpan'][-5:]}", "name": "Gudang Simpan PP07", "roles": ["storage"], **dasar}])
    await db.payment_terms.update_one({"code": "NET30"}, {"$set": {"code": "NET30", "name": "30 hari", "net_days": 30, "active": True, "entity_id": "all"}}, upsert=True)
    await db.payment_terms.update_one({"code": "NET60"}, {"$set": {"code": "NET60", "name": "60 hari", "net_days": 60, "active": True, "entity_id": "all"}}, upsert=True)
    await db.suppliers.insert_many([
        {"id": d["sup"], "name": f"Pemasok PP07 {d['sup'][-4:]}", "code": d["sup"][-8:].upper(), "entity_id": pt, "status": "active", "lead_time_days": 7,
         "payment_term_code": "NET30", "created_at": now_iso()},
        {"id": d["sup2"], "name": f"Pemasok lain {d['sup2'][-4:]}", "code": d["sup2"][-8:].upper(), "entity_id": pt, "status": "active", "lead_time_days": 3,
         "payment_term_code": "NET60", "created_at": now_iso()}])
    return d


async def barang(db, *, dasar: str = "yard", jual: float = 95000, pokok: float = 0, gramasi: bool = True, **isi) -> str:
    """Barang jadi yang dibeli dari pemasok. Harga jualnya sengaja jauh dari harga beli mana pun."""
    pid, tpl = uid("prd"), uid("tpl")
    await db.product_templates.insert_one({"id": tpl, "name": f"Artikel {tpl[-4:]}", "stage": "finished", "fabric_type": "woven", "base_unit": dasar, "status": "active",
                                           "restock_source": {"mode": isi.pop("sumber", "supplier")}, "created_at": now_iso()})
    await db.products.insert_one({"id": pid, "sku": f"PP07-{pid[-6:].upper()}", "name": f"Kain {pid[-4:]}", "stage": "finished", "fabric_type": "woven", "template_id": tpl,
                                  "base_unit": dasar, "price": jual, "harga_pokok": pokok, "grade": "A", "status": "active", "lifecycle": "produksi",
                                  **({"gramasi": 150, "lebar": 1.5} if gramasi else {}), "created_at": now_iso(), **isi})
    return pid


async def kontrak(db, d, pid: str, *, harga: float, per: str, termin: str = "", moq: float = 0, **isi) -> str:
    cid = uid("sct")
    await db.supplier_contracts.insert_one({"id": cid, "contract_number": f"KSC/SCT-{cid[-8:]}", "contract_type": "purchase", "partner_kind": "supplier", "partner_id": d["sup"],
                                            "product_id": pid, "tariff_basis": per, "tariff_rate": harga, "status": "active", "entity_id": d["pt"], "currency": "IDR",
                                            "payment_term_code": termin, "moq": moq, "lead_time_days": 0, "created_at": now_iso(), **isi})
    return cid


async def po_lama(db, d, pid: str, *, harga: float, unit: str, status: str = "completed", diskon: float = 0, hari: int = 30, sup: str = "", **isi) -> Dict[str, Any]:
    """PO lampau yang menjadi sumber "harga terakhir"."""
    from datetime import datetime, timedelta, timezone
    poid = uid("po")
    saat = (datetime.now(timezone.utc) - timedelta(days=hari)).isoformat()
    doc = {"id": poid, "po_number": f"KSC/PO-L{poid[-5:]}", "po_type": "standard", "supplier_id": sup or d["sup"], "entity_id": d["pt"], "status": status, "total_amount": harga * 10,
           "grand_total": harga * 10, "items": [{"product_id": pid, "sku": "X", "quantity": 10, "unit": unit, "price": harga, "discount_percent": diskon, "received_qty": 10}],
           "created_at": saat, "updated_at": saat, **isi}
    await db.purchase_orders.insert_one(dict(doc))
    return doc


async def permintaan(klien, h, d, pid: str, *, qty: float = 400, unit: str = "", **isi) -> Dict[str, Any]:
    r = await klien.post("/api/purchase-requisitions", headers=h, json={"items": [{"product_id": pid, "quantity": qty, "unit": unit}], "ship_to_site_id": d["situs"],
                                                                      "needed_by_date": "2027-03-01", "submit_now": True, "reason": "uji", **isi})
    assert r.status_code == 200, r.text
    pr = r.json()
    if pr["status"] == "pending_approval":
        from db import db
        await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved", "approval_status": "approved"}})
        pr["status"] = "approved"
    return pr


async def ke_po(klien, h, d, *prs: Dict[str, Any], **isi):
    return await klien.post("/api/purchase-requisitions/realize-many", headers=h, json={"pr_refs": [{"pr_id": p["id"]} for p in prs], "supplier_id": d["sup"], **isi})


async def form(klien, h, d, pid: str, *, qty: float = 400, unit: str = "", **isi):
    baris = {k: isi.pop(k) for k in ("price", "discount_percent", "qty_rolls") if k in isi}
    return await klien.post("/api/purchase-orders", headers=h, json={"supplier_id": d["sup"], "ship_to_site_id": d["situs"], "expected_delivery_date": "2027-03-01",
                                                                    "items": [{"product_id": pid, "quantity": qty, "unit": unit, "expected_grade": "A", **baris}], **isi})


def ringkas(po: Dict[str, Any], pid: str) -> Dict[str, Any]:
    """Yang harus sama dari pintu mana pun."""
    it = next(i for i in po["items"] if i["product_id"] == pid)
    return {**{k: it.get(k) for k in ("quantity", "unit", "quantity_base", "price", "discount_percent", "expected_grade")},
            **{k: po.get(k) for k in ("supplier_id", "warehouse_id", "ship_to_site_id", "payment_term_code", "payment_due_date", "expected_delivery_date", "ppn_mode", "ppn_rate",
                                      "ppn_amount", "total_amount", "grand_total", "status", "approval_required", "entity_id")}}
