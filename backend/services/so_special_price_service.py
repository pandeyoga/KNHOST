"""Trial 22 Okt 2026 (E10, keputusan pemilik) — harga khusus yang diminta di CHECKOUT berlaku **hanya untuk pesanan
ini**: SO lahir dengan harga normal, lalu tiap permintaan langsung menjadi pengajuan berlingkup pesanan (`scope=order`,
`so_id`) lewat satu pintu `routers.so_approvals.attach_order_price`. ACC Manajer menulis harga baris & menghitung ulang
total; penolakan membuka pilihan sales (ajukan harga lain / lanjut harga normal / batalkan).

Dulu checkout membuat pengajuan harga LANGGANAN tanpa SO: SO tetap berharga normal, gerbang persetujuan SO tidak tahu
ada pengajuan, dan ACC kemudian tidak mengubah SO itu.

P2-C — permintaannya milik BARIS checkout yang memintanya (`diminta`): barang yang sama boleh ada di beberapa baris.
"""
from typing import Any, Dict, List, Optional

from core_utils import DEFAULT_ENTITY_ID, new_id, now_iso, safe_doc
from db import db
from services import baris_pesanan
from services.harga_pesanan import harga_khusus


def diminta(items: List[Any]) -> List[Dict[str, Any]]:
    """Baris checkout yang meminta harga khusus. `baris` = urutannya, sama dengan urutan baris pesanannya."""
    return [{"baris": n, "product_id": it.product_id, "requested_price": it.requested_price, "special_price_reason": it.special_price_reason}
            for n, it in enumerate(items) if it.requested_price and not it.is_sample]


def tujuan(order: Dict[str, Any], ln: Dict[str, Any]) -> Optional[int]:
    """Urutan baris pesanan yang meminta `ln`."""
    return baris_pesanan.cari(order.get("items") or [], ln["product_id"], index=ln.get("baris"))


async def attach_checkout_requests(order_id: str, lines: List[Dict[str, Any]], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """`lines` dari `diminta`."""
    from routers.so_approvals import attach_order_price
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})) or {}
    result = None
    for ln in lines:
        idx = tujuan(order, ln)
        if idx is None:
            continue
        item = order["items"][idx]
        pra = {
            "id": new_id("pra"), "customer_id": order.get("customer_id"), "customer_name": order.get("customer_name"),
            "product_id": item.get("product_id"), "product_name": item.get("product_name"),
            "normal_price": float(item.get("price", 0) or 0), "requested_price": harga_khusus(ln["requested_price"]),
            "unit": item.get("unit", ""), "min_quantity": 0, "valid_until": "",
            "reason": (ln.get("special_price_reason") or "").strip(), "entity_id": order.get("entity_id", DEFAULT_ENTITY_ID),
            "status": "pending", "scope": "order", "so_id": order_id, "so_item_index": idx, "source": "checkout",
            "attachments": [], "requested_by": actor["name"], "requested_by_name": actor["name"], "requested_by_id": actor["id"],
            "created_at": now_iso(), "updated_at": now_iso(),
        }
        await db.price_approvals.insert_one(dict(pra))
        result = await attach_order_price(order_id, pra, actor)
    return result
