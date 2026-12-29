"""G4-A — kiriman satu pesanan dari sisi sales.

  GET /api/sales-orders/{id}/rencana-kirim   semua kiriman pesanan itu + keadaannya + sampai mana masih bisa diubah
  PUT /api/sales-orders/{id}/rencana-kirim   ganti pembagiannya (sampai gudang mulai menyiapkan barangnya)

Penetapan logistik ada di `routers/logistik_rencana.py`.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Request

from db import db
from dependencies import audit, has_permission, require_permission
from schemas_kirim import UbahRencanaIn
from services import owner_scope
from services.customer_identity import alamat_aktif
from services import posisi_kirim, rencana_keadaan, rencana_kirim, rencana_ubah

router = APIRouter(prefix="/api")
TIDAK_ADA = "Pesanan tidak ditemukan."
TOKO = ("id", "name", "pic_name", "phone", "country", "country_code", "province", "province_code", "city", "city_code", "district",
        "district_code", "postal_code", "location_status")


async def _pelanggan(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Toko pesanan ini dengan alamat yang masih dipakai, untuk memilih tujuan kiriman di rincian pesanan."""
    p = await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0, "addresses": 1, **{k: 1 for k in TOKO}})
    return {**p, "addresses": alamat_aktif(p)} if p else None


async def _isi(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    rows = await rencana_keadaan.satu_pesanan(order)
    mati = order.get("status") in rencana_ubah.MATI or order.get("status") in rencana_ubah.SELESAI
    boleh = not mati and await has_permission(actor, "order", "update")
    for r in rows:
        r["boleh_diubah"] = boleh and not r["gudang_mulai"]
    bisa = any(r["boleh_diubah"] for r in rows)
    return {"order_id": order["id"], "order_number": order.get("number", ""), "versi": int(order.get("rencana_versi") or 0),
            "dipecah": len(rows) > 1, "rencana": rows, "posisi": await posisi_kirim.rinci(order), "boleh_diubah": bisa,
            "bisa_dipecah": order.get("order_type") != "sample", "customer_id": order.get("customer_id"),
            "pelanggan": await _pelanggan(order) if bisa else None,
            "kota": order.get("fulfillment_city") or "", "lokasi_ambil": order.get("fulfillment_site_id") or "",
            "barang": [{"line_id": lid, **{k: it.get(k) for k in ("product_id", "sku", "product_name", "quantity", "unit", "purchase_mode")},
                        "product_name": rencana_kirim.nama_baris(it)}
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
