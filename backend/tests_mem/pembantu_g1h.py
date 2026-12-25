"""Dunia uji unit G1-H — pesanan khusus jalur makloon: satu artikel, beberapa warna, tiap warna punya kontrak pemenang.

Kain dasar PFD dan kain jadi sama-sama 150 g/m² × 1,5 m, bersatuan yard, tanpa susut → 1 yard kain dasar = 1 yard jadi,
sehingga semua angka di uji bisa dihitung tangan."""
import uuid
from typing import Any, Dict, Optional

from core_utils import now_iso

KSC = "ent_ksc"


def uid(awalan: str) -> str:
    return f"{awalan}_g1h_{uuid.uuid4().hex[:8]}"


async def buat_dunia(db, *, harga_bahan: float = 20000) -> Dict[str, Any]:
    """Gudang, kain dasar PFD (`m`), artikel jadi (`tpl`), dua pencelup (`a`, `b`). Belum ada warna dan rute."""
    d = {k: uid(k) for k in ("wh", "tpl", "tplm", "m", "a", "b", "cust")}
    await db.warehouses.insert_one({"id": d["wh"], "code": f"G1H-{d['wh'][-5:]}", "name": "Gudang Uji G1-H",
                                    "roles": ["storage"], "sharing_mode": "shared", "entity_ids": [], "active": True,
                                    "is_active": True, "zones": [], "created_at": now_iso()})
    await db.customers.insert_one({"id": d["cust"], "name": "Toko Uji G1-H", "entity_id": KSC, "city": "Jakarta",
                                   "status": "active", "created_at": now_iso()})
    await db.product_templates.insert_many([
        {"id": d["tplm"], "name": f"Dasar {d['tplm'][-4:]}", "stage": "pfd", "fabric_type": "woven", "base_unit": "yard",
         "status": "active", "created_at": now_iso()},
        {"id": d["tpl"], "name": f"Artikel {d['tpl'][-4:]}", "stage": "finished", "fabric_type": "woven",
         "base_unit": "yard", "status": "active", "base_fabric_template_id": d["tplm"],
         "restock_source": {"mode": "makloon"}, "created_at": now_iso()}])
    await db.products.insert_one({**_kain(d["m"], "pfd", d["tplm"]), "harga_pokok": harga_bahan})
    await db.makloons.insert_many([
        {"id": d[k], "name": f"Pencelup {k.upper()} {d[k][-4:]}", "process_types": ["celup"], "entity_id": KSC,
         "status": "active", "created_at": now_iso()} for k in ("a", "b")])
    return d


def _kain(pid: str, stage: str, tpl: str) -> Dict[str, Any]:
    return {"id": pid, "sku": f"G1H-{pid[-8:].upper()}", "name": f"Kain {stage} {pid[-4:]}", "stage": stage,
            "fabric_type": "woven", "gramasi": 150, "lebar": 1.5, "template_id": tpl, "base_unit": "yard",
            "status": "active", "lifecycle": "produksi", "created_at": now_iso()}


async def warna(db, d: Dict[str, Any], *, mitra: str = "", tarif: float = 9000, dasar: str = "yard") -> Dict[str, str]:
    """Satu warna (varian) yang pemenang sample-nya sudah diputus: produk + kontrak aktif + rute dari R&D."""
    from services import product_route_service as prs
    v, k = uid("v"), uid("ctr")
    mitra = mitra or d["a"]
    await db.products.insert_one({**_kain(v, "finished", d["tpl"]), "base_fabric_template_id": d["tplm"]})
    await db.supplier_contracts.insert_one({
        "id": k, "contract_number": f"KSC/SCT-{k[-6:]}", "contract_type": "makloon", "partner_kind": "makloon",
        "partner_id": mitra, "process_type": "celup", "product_id": v, "tariff_basis": dasar, "tariff_rate": tarif,
        "tariff_qty_source": "output", "sample_ref": f"KSC/SMP-{k[-6:]}", "status": "active", "entity_id": KSC,
        "created_at": now_iso()})
    await prs.ensure_rnd_makloon_route(v, mitra, k, "celup", KSC, "Uji", {"id": "smp", "number": "KSC/SMP-UJI"})
    return {"v": v, "k": k, "mitra": mitra, "tarif": tarif}


async def pesanan(db, d: Dict[str, Any], w: Dict[str, Any], *, qty: float = 100, unit: str = "yard",
                  harga: float = 25000, kunci: bool = True, so: str = "", status: str = "confirmed",
                  extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Pesanan khusus satu barang; sample-nya sudah diputus untuk warna `w`, harga sudah dikunci."""
    od, it, smp = uid("sord"), uid("soi"), uid("smp")
    await db.md_samples.insert_one({
        "id": smp, "number": f"KSC/SMP-{smp[-6:]}", "special_order_id": od, "special_order_item_id": it,
        "status": "decided", "entity_id": KSC, "sample_types": ["labdip"], "unit": unit, "created_at": now_iso(),
        "decision": {"supplier_id": w["mitra"], "supplier_name": "Pencelup", "partner_kind": "makloon",
                     "process_type": "celup", "price": w["tarif"], "contract_id": w["k"], "contract_number": "SCT",
                     "product_id": w["v"], "product_sku": "SKU"}})
    doc = {"id": od, "number": f"KSC/SORD-{od[-6:]}", "entity_id": KSC, "customer_id": d["cust"],
           "customer_name": "Toko Uji G1-H", "title": "Pesanan uji", "status": status, "request_types": ["labdip"],
           "sample_ids": [smp], "customer_decision": "acc", "procurement_warehouse_id": d["wh"],
           "expected_delivery": "2027-01-31", "linked_product_id": w["v"], "linked_sales_order_id": so,
           "custom_item": {"description": "Kain uji", "quantity": qty, "unit": unit, "target_price": harga},
           "items": [{"id": it, "line_no": 1, "description": "Kain uji", "quantity": qty, "unit": unit,
                      "target_price": harga, "status": "active", "source_type": "new_design"}],
           "status_history": [], "created_at": now_iso(), "updated_at": now_iso(), **(extra or {})}
    if kunci:
        doc.update({"price_locked": True, "pricing": {
            "locked": True, "cost_price": w["tarif"], "final_unit_price": harga, "quantity": qty, "unit": unit,
            "total": harga * qty, "product_id": w["v"], "supplier_id": w["mitra"]}})
    await db.special_orders.insert_one(dict(doc))
    return doc


async def realisasi(klien, h, od: Dict[str, Any], d: Dict[str, Any]):
    return await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/realize", headers=h,
                            json={"warehouse_id": d["wh"]})


async def spk_pesanan(db, od: Dict[str, Any]) -> list:
    return await db.makloon_orders.find({"special_order_id": od["id"]}, {"_id": 0}).sort("created_at", 1).to_list(20)


def tanpa_rujukan_roll(monkeypatch) -> None:
    """Basis data tiruan tidak mengenal penyaring larik; dunia uji ini tidak punya roll, jadi langkah itu dilewati.
    (Alur lengkap dengan roll dijalankan di server uji.)"""
    from services import makloon_roll_lock as lk

    async def _lewati(*_a, **_k):
        return None
    monkeypatch.setattr(lk, "update_refs", _lewati)
