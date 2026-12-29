"""§3-C Jual Sample — master harga sample per induk, quote untuk POS, dan aksi potong gudang.

Permintaan sample TIDAK lagi dokumen terpisah: ia baris SO ber-`is_sample` (lihat
`services/sample_sale_service.py`). Router ini hanya menyisakan master harga, quote,
dan aksi potong atas tugas outbound bersubtipe `sample_cut`.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from core_utils import now_iso
from db import db
from dependencies import audit, require_permission
from entity_scope import assert_entity_access, entity_ctx, pastikan_akses, proyeksi_pagar, resolve_scope_ids
from services import sample_sale_service as svc
from services import simpan_usang
from services.kunci_pesanan import kunci_pesanan

router = APIRouter(prefix="/api")


class SamplePriceIn(BaseModel):
    price_per_unit: float = Field(..., ge=0)


class SampleCutIn(BaseModel):
    roll_id: str = ""
    epc: str = ""
    actual_length: Optional[float] = Field(None, gt=0)
    reason: str = ""


class OrderCutIn(BaseModel):
    """Trial 22 Okt (A2) — paket potong satu pesanan. `lines` kosong = semua baris yang belum dipotong."""
    warehouse_id: str = ""
    lines: List[Dict[str, Any]] = []


@router.get("/sample-prices")
async def list_sample_prices(request: Request) -> List[Dict[str, Any]]:
    await require_permission(request, "product", "view")
    tpls = await db.product_templates.find({}, {"_id": 0, "id": 1, "name": 1, "base_unit": 1, "base_price": 1}).to_list(None)
    masters = {m["template_id"]: m for m in await db.sample_price_master.find({}, {"_id": 0}).to_list(2000)}
    return [{"template_id": t["id"], "template_name": t.get("name"), "unit": t.get("base_unit") or "yard",
             "list_price": float(t.get("base_price") or 0),
             "price_per_unit": float((masters.get(t["id"]) or {}).get("price_per_unit") or 0),
             "updated_at": (masters.get(t["id"]) or {}).get("updated_at")} for t in tpls]


@router.put("/sample-prices/{template_id}")
async def put_sample_price(template_id: str, payload: SamplePriceIn, request: Request,
                           dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "update")
    if not await db.product_templates.find_one({"id": template_id}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=404, detail="Induk produk tidak ditemukan")
    doc = {"template_id": template_id, "price_per_unit": float(payload.price_per_unit),
           "updated_at": now_iso(), "updated_by": actor.get("name", "")}
    async with kunci_pesanan(f"harga-sample:{template_id}", "menetapkan harga sample", sebutan="Harga sample artikel ini"):   # P1-C
        lama = await db.sample_price_master.find_one({"template_id": template_id}, {"_id": 0}) or {}
        await simpan_usang.periksa(lama, {"price_per_unit": doc["price_per_unit"]}, dilihat, uang=("price_per_unit",),
                                   jejak={"entity_type": "sample_price_master", "entity_id": template_id})
        await db.sample_price_master.update_one({"template_id": template_id}, {"$set": doc}, upsert=True)
    await audit(actor.get("name", ""), "sample_price_set", "sample_price_master", template_id, doc)
    return doc


@router.get("/sample-quote")
async def sample_quote(request: Request, product_id: str, length: float, customer_id: str = "", entity_id: str = "") -> Dict[str, Any]:
    """POS: harga sample per satuan + saran roll FIFO untuk baris 'Jual sebagai sample'."""
    actor = await require_permission(request, "order", "view")
    ctx = await entity_ctx(request)
    eid = entity_id if entity_id in ctx.allowed_entity_ids else ctx.active_entity_id
    if customer_id:
        from services import owner_scope
        await owner_scope.pagari_pelanggan(actor, customer_id)
    product = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not product:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    price = await svc.sample_price_for(product, eid, customer_id, length)
    sug = await svc.suggest_roll(product_id, float(length), resolve_scope_ids(ctx, None)) if length > 0 else None
    return {**price, "length": length, "amount": round(float(length) * price["price_per_unit"], 2),
            "suggested_roll": {k: sug.get(k) for k in ("id", "roll_no", "warehouse_id", "length_remaining", "rfid_tag_id")} if sug else None}


@router.post("/outbound/tasks/{task_id}/cut-sample")
async def cut_sample(task_id: str, payload: SampleCutIn, request: Request) -> Dict[str, Any]:
    """Gudang: pindai roll induk (EPC/QR/nomor roll), potong, catat panjang aktual → roll anak
    ter-reservasi untuk SO; tugas lanjut ke packing seperti baris roll biasa."""
    actor = await require_permission(request, "wms", "scan")
    task = await db.wms_tasks.find_one({"id": task_id}, proyeksi_pagar("wms_tasks"))
    if not task:
        raise HTTPException(status_code=404, detail="Tugas tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    res = await svc.cut_sample_task(task_id, payload.model_dump(), actor)
    await audit(actor.get("name", ""), "sample_cut", "wms_task", task_id,
                {"roll": res["cut"].get("cut_roll_no"), "child": res["cut"].get("child_roll_no"),
                 "length": res["cut"].get("length"), "so": res["cut"].get("sales_order_number")})
    return res


@router.post("/outbound/so/{order_id}/cut-samples")
async def cut_order_samples(order_id: str, payload: OrderCutIn, request: Request) -> Dict[str, Any]:
    """Trial 22 Okt (A2) — gudang memotong SEMUA baris sample/catalogue satu pesanan sekaligus (roll saran FIFO)."""
    actor = await require_permission(request, "wms", "scan")
    order = await db.sales_orders.find_one({"id": order_id}, proyeksi_pagar("sales_orders", "number"))
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    ctx = await entity_ctx(request)
    await pastikan_akses(order, "sales_orders", ctx)
    from services.lingkup_gudang import wajib_di_gudang
    await wajib_di_gudang(ctx, payload.warehouse_id, "memotong contoh di gudang ini")   # tanpa gudang: dinilai per rollnya
    res = await svc.cut_order_samples(order_id, payload.warehouse_id, payload.lines, actor)
    await audit(actor.get("name", ""), "sample_cut_batch", "sales_order", order_id,
                {"cut": len(res["cut"]), "failed": len(res["failed"]), "so": order.get("number")})
    return res
