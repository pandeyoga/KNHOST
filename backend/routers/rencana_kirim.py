"""G4-A — kiriman satu pesanan dari sisi sales.

  GET /api/sales-orders/{id}/rencana-kirim   semua kiriman pesanan itu + keadaannya + sampai mana masih bisa diubah
  PUT /api/sales-orders/{id}/rencana-kirim   ganti pembagiannya (sampai gudang mulai menyiapkan barangnya)

Penetapan logistik ada di `routers/logistik_rencana.py`.
"""
from typing import Any, Dict

from fastapi import APIRouter, Request

from dependencies import audit, has_permission, require_permission
from schemas_kirim import UbahRencanaIn
from services import owner_scope
from services import rencana_keadaan, rencana_kirim, rencana_ubah

router = APIRouter(prefix="/api")
TIDAK_ADA = "Pesanan tidak ditemukan."


async def _isi(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    rows = await rencana_keadaan.satu_pesanan(order)
    mati = order.get("status") in rencana_ubah.MATI or order.get("status") in rencana_ubah.SELESAI
    boleh = not mati and await has_permission(actor, "order", "update")
    for r in rows:
        r["boleh_diubah"] = boleh and not r["gudang_mulai"]
    return {"order_id": order["id"], "order_number": order.get("number", ""), "versi": int(order.get("rencana_versi") or 0),
            "dipecah": len(rows) > 1, "rencana": rows, "boleh_diubah": any(r["boleh_diubah"] for r in rows),
            "bisa_dipecah": order.get("order_type") != "sample", "customer_id": order.get("customer_id"),
            "kota": order.get("fulfillment_city") or "", "lokasi_ambil": order.get("fulfillment_site_id") or "",
            "barang": [{"line_id": lid, **{k: it.get(k) for k in ("product_id", "sku", "product_name", "quantity", "unit", "purchase_mode")}}
                       for lid, it in rencana_kirim.kunci_baris(order.get("items"))]}


@router.get("/sales-orders/{order_id}/rencana-kirim")
async def lihat_rencana(order_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "view")
    order = await owner_scope.ambil_dokumen(request, "sales_orders", order_id, aktor=actor, tidak_ada=TIDAK_ADA)
    return await _isi(order, actor)


@router.put("/sales-orders/{order_id}/rencana-kirim")
async def ubah_rencana(order_id: str, payload: UbahRencanaIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "update")
    order = await owner_scope.ambil_dokumen(request, "sales_orders", order_id, aktor=actor, ubah=True, tidak_ada=TIDAK_ADA)
    semula = [rencana_kirim.kalimat(r) for r in rencana_kirim.baca(order)]
    hasil = await rencana_ubah.ubah(order_id, [r.model_dump() for r in payload.rencana], payload.versi, actor, payload.alasan)
    await audit(actor.get("name", ""), "delivery_plan_changed", "sales_order", order_id,
                {"number": hasil.get("number"), "semula": semula, "menjadi": [rencana_kirim.kalimat(r) for r in rencana_kirim.baca(hasil)]},
                reason=payload.alasan, scope_entity_id=hasil.get("entity_id") or "")
    return await _isi(hasil, actor)
