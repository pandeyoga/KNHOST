"""Dunia uji unit G6-A — pesanan khusus jalur beli: barang jadi dibeli dari pemasok lewat PR lalu PO.

`dunia_beli` = dunia G1-H + satu pemasok (`sup`); jumlahnya 100 yard kecuali disebut lain."""
from typing import Any, Dict, List, Optional

from core_utils import now_iso
from pembantu_g1h import KSC, _kain, buat_dunia, pesanan, uid


async def dunia_beli(db) -> Dict[str, Any]:
    d = await buat_dunia(db)
    d["sup"] = uid("sup")
    await db.suppliers.insert_one({"id": d["sup"], "name": "Pemasok Uji G6-A", "code": d["sup"][-8:].upper(), "entity_id": KSC,
                                   "status": "active", "lead_time_days": 7, "created_at": now_iso()})
    return d


async def warna_beli(db) -> str:
    """Satu warna yang dibeli jadi dari pemasok (artikelnya bukan artikel makloon)."""
    v, tpl = uid("v"), uid("tplb")
    await db.product_templates.insert_one({"id": tpl, "name": f"Artikel beli {tpl[-4:]}", "stage": "finished", "fabric_type": "woven",
                                           "base_unit": "yard", "status": "active", "restock_source": {"mode": "supplier"},
                                           "created_at": now_iso()})
    await db.products.insert_one(_kain(v, "finished", tpl))
    return v


async def pesanan_beli(db, d):
    """Pesanan khusus satu barang; pemenang sample-nya pemasok, bukan mitra makloon."""
    od = await pesanan(db, d, {"v": await warna_beli(db), "k": "", "mitra": d["sup"], "tarif": 9000})
    await db.md_samples.update_one({"special_order_id": od["id"]}, {"$set": {
        "decision.partner_kind": "supplier", "decision.supplier_name": "Pemasok Uji G6-A", "decision.process_type": ""}})
    return od


async def pr_siap(db, d, od):
    """PR jalur beli milik pesanan khusus, sudah disetujui, menunggu dibuatkan PO di halaman Permintaan Pembelian."""
    from services import special_order_fulfillment as ful
    pr = await ful.ensure_pr(od, (await ful.needs(od))[0], "purchase", {"name": "Uji"}, d["wh"], est_price=9000)
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    return pr


async def segar(db, od) -> Dict[str, Any]:
    return await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})


async def baca_pr(db, pr_id: str) -> Dict[str, Any]:
    return await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})


async def po_hidup(db, produk: str) -> List[Dict[str, Any]]:
    """Semua PO yang masih berlaku untuk satu barang, urut lahirnya."""
    return await db.purchase_orders.find({"items.product_id": produk, "status": {"$nin": ["cancelled", "rejected"]}},
                                         {"_id": 0}).sort("created_at", 1).to_list(20)


async def beli_dari_pr(klien, h, d, pr_id: str, line_nos=None, **isi):
    return await klien.post("/api/purchase-requisitions/realize-many", headers=h, json={"pr_refs": [{"pr_id": pr_id, "line_nos": line_nos or []}], "supplier_id": d["sup"], **isi})


async def ubah_jumlah_po(klien, h, po: Dict[str, Any], jumlah: float, **isi):
    """Amandemen PO satu baris ke `jumlah` (halaman PO → Ubah PO)."""
    it = po["items"][0]
    return await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={
        "reason": "jumlahnya disesuaikan", "items": [{"product_id": it["product_id"], "quantity": jumlah, "unit": it["unit"],
                                                      "price": it["price"]}], **isi})


async def rfq_terbuka(db, d, pr: Optional[Dict[str, Any]], jumlah: float = 100, *, pemasok: Optional[List[str]] = None,
                      baris: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """RFQ yang penawarannya sudah masuk; barisnya = barang PR kecuali `baris` disebut."""
    baris = baris or [{"line_id": "l1", "product_id": pr["items"][0]["product_id"], "sku": "G6A", "product_name": "Kain",
                       "quantity": jumlah, "unit": "yard"}]
    dok = {"id": uid("rfq"), "rfq_number": f"KSC/RFQ-{uid('n')[-5:]}", "entity_id": KSC, "status": "open", "warehouse_id": d["wh"],
           "source": "pr" if pr else "manual", "pr_id": (pr or {}).get("id", ""), "pr_number": (pr or {}).get("number", ""),
           "needed_by_date": "2027-01-20", "timeline": [], "items": baris,
           "suppliers": [{"supplier_id": s, "supplier_name": "Pemasok", "quote_status": "quoted",
                          "lines": [{"line_id": b["line_id"], "price": 9100} for b in baris]} for s in pemasok or [d["sup"]]],
           "created_at": now_iso()}
    await db.rfqs.insert_one(dict(dok))
    return dok
