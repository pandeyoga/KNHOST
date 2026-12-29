"""PS-21(a) — Repeat/Restock 1-klik dari Sales Order → Purchase Requisition.

Rujukan: `docs/KN_18_TEXTILE_FOUNDATION_PROBLEM_STATEMENT.md` §A.3 **PS-21**
("dari layar order, sales dapat menandai kebutuhan repeat/restock → membuat PR
otomatis (jalur PS-05) + notifikasi ke MD; barang yang belum tersedia masuk
pendingan dengan status yang terlihat sales").

PRINSIP (R3 — tanpa sistem kedua)
* PR dibuat lewat `purchase_requisition_service.create_requisition` yang SUDAH ada
  (matriks approval, penomoran, invarian PR tetap berlaku).
* Pendingan memakai `sales_orders.backorders[]` yang sudah ada — TIDAK ada koleksi
  pendingan baru.
* Notifikasi memakai mesin R6.5/R6.6 lewat `alert_ops_service.notify_restock_request`.

Jejak dua arah: PR menyimpan `source="so_repeat"` + `source_ref_id=<so_id>`;
SO menyimpan `restock_requests[]` (nomor PR, item, status, waktu, pemohon).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from db import db
from core_utils import now_iso
from services import harga_beli
from services import purchase_requisition_service as prs
from services import uom_rules_service as uomr
from services import alert_ops_service as ops

EPS = 0.01
PR_SOURCE = "so_repeat"
PR_DARI_PESANAN = (PR_SOURCE, "wizard")
# Status PR yang masih "terbuka" (belum jadi PO / belum ditolak) — dipakai untuk
# mencegah PR ganda atas SO+produk yang sama (selaras `prs.OPEN_PR_STATUSES`).
OPEN_PR_STATUSES = prs.OPEN_PR_STATUSES


class RestockError(ValueError):
    """Kesalahan yang harus dipetakan ke HTTP 400 oleh router."""


class _ItemShim:
    """Adaptor agar `create_requisition` (yang membaca atribut) bisa dipakai ulang."""

    def __init__(self, product_id: str, quantity: float, unit: str,
                 est_price: float, description: str, note: str, fulfillment_mode: str = "purchase"):
        self.product_id = product_id
        self.quantity = quantity
        self.unit = unit
        self.est_price = est_price
        self.description = description
        self.note = note
        self.fulfillment_mode = fulfillment_mode


class _PRShim:
    def __init__(self, **kw: Any):
        for k, v in kw.items():
            setattr(self, k, v)


async def _order_or_raise(order_id: str) -> Dict[str, Any]:
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise RestockError("Sales order tidak ditemukan")
    return order


async def _open_restock_prs(order_id: str) -> List[Dict[str, Any]]:
    """Permintaan yang lahir dari pesanan ini, dari tombol Minta restock maupun dari keputusan pemenuhan (PP-07)."""
    return await db.purchase_requisitions.find(
        {"source": {"$in": list(PR_DARI_PESANAN)}, "source_ref_id": order_id},
        {"_id": 0, "id": 1, "number": 1, "status": 1, "items": 1, "created_at": 1,
         "created_by": 1, "total_est_amount": 1, "po_id": 1, "po_number": 1},
    ).sort("created_at", -1).to_list(50)


async def order_restock_state(order_id: str) -> Dict[str, Any]:
    """Ringkasan untuk layar SO: kandidat repeat/restock + pendingan + PR terkait.

    Kandidat = gabungan baris order & baris pendingan; setiap baris membawa
    `available_qty` (stok nyata), `backorder_qty` (pendingan), dan `suggest_qty`
    (kekurangan yang perlu dibeli) sehingga sales tidak perlu menghitung manual.
    """
    order = await _order_or_raise(order_id)
    entity_id = order.get("entity_id") or ""
    prs_open = await _open_restock_prs(order_id)
    open_by_product: Dict[str, Dict[str, Any]] = {}
    for pr in prs_open:
        if pr.get("status") in OPEN_PR_STATUSES:
            for it in pr.get("items") or []:
                open_by_product.setdefault(it.get("product_id", ""), pr)

    bo_by_product: Dict[str, float] = {}
    bo_status: Dict[str, str] = {}
    for bo in order.get("backorders") or []:
        pid = bo.get("product_id") or ""
        bo_by_product[pid] = round(bo_by_product.get(pid, 0.0)
                                   + float(bo.get("backorder_qty", 0) or 0), 2)
        bo_status[pid] = bo.get("status") or "waiting_stock"

    rows: List[Dict[str, Any]] = []
    seen: set = set()

    async def _row(pid: str, name: str, sku: str, unit: str, ordered: float, lama: Dict[str, Any]) -> Dict[str, Any]:
        avail = await ops._available_qty(pid, entity_id)
        backorder = bo_by_product.get(pid, 0.0)
        pr_open = open_by_product.get(pid)
        prod = await db.products.find_one({"id": pid}, {"_id": 0}) or {}
        # PP-07 — stok, Pending, dan permintaan memakai satuan stok, jadi jumlah pesanannya juga (dulu pesanan meter tertulis "109,36 meter").
        dasar = prod.get("base_unit") or unit or "meter"
        try:
            ordered = await uomr.jumlah_dasar({**lama, "unit": unit or dasar, "quantity": ordered}, prod, ordered) if prod else ordered
        except uomr.UomRuleError:
            dasar = unit or dasar
        suggest = round(backorder if backorder > EPS else max(ordered - avail, 0.0), 2)
        src = await prs._harga_pemasok(prod, suggest, dasar, entity_id, "", None) if prod else {}   # noqa: SLF001
        est = harga_beli.taksiran(src) if src else 0.0
        est = round(float(est or prod.get("harga_pokok") or 0), 2)   # taksiran; harga jual tidak dipakai
        return {
            "product_id": pid, "product_name": name, "sku": sku,
            "unit": dasar,
            "ordered_qty": round(float(ordered or 0), 2),
            "available_qty": avail,
            "backorder_qty": backorder,
            "backorder_status": bo_status.get(pid, ""),
            "suggest_qty": suggest if suggest > EPS else round(float(ordered or 0), 2),
            "est_price": est,
            "open_pr_number": (pr_open or {}).get("number", ""),
            "open_pr_status": (pr_open or {}).get("status", ""),
        }

    for it in order.get("items") or []:
        pid = it.get("product_id") or ""
        if not pid or pid in seen:
            continue
        seen.add(pid)
        rows.append(await _row(pid, it.get("product_name") or it.get("name", ""),
                               it.get("sku", ""), it.get("unit", ""),
                               float(it.get("quantity", 0) or 0), it))
    for bo in order.get("backorders") or []:
        pid = bo.get("product_id") or ""
        if not pid or pid in seen:
            continue
        seen.add(pid)
        rows.append(await _row(pid, bo.get("product_name", ""), bo.get("sku", ""),
                               bo.get("unit", ""),
                               float(bo.get("requested_qty", 0) or 0), {}))

    pendingan = [
        {"product_id": bo.get("product_id"), "product_name": bo.get("product_name", ""),
         "sku": bo.get("sku", ""),
         "requested_qty": round(float(bo.get("requested_qty", 0) or 0), 2),
         "reserved_qty": round(float(bo.get("reserved_qty", 0) or 0), 2),
         "backorder_qty": round(float(bo.get("backorder_qty", 0) or 0), 2),
         "status": bo.get("status", ""),
         "available_qty": await ops._available_qty(bo.get("product_id", ""), entity_id),
         "updated_at": bo.get("updated_at", "")}
        for bo in (order.get("backorders") or [])
    ]

    return {
        "order_id": order_id, "number": order.get("number", ""),
        "status": order.get("status", ""), "sub_status": order.get("sub_status", ""),
        "customer_name": order.get("customer_name", ""),
        "entity_id": entity_id,
        "has_backorder": bool(order.get("has_backorder")),
        "candidates": rows,
        "pendingan": pendingan,
        "restock_requests": order.get("restock_requests") or [],
        "purchase_requisitions": prs_open,
    }


async def request_repeat_restock(order_id: str, items: List[Any], actor: Dict[str, Any],
                                 reason: str = "", notes: str = "",
                                 warehouse_id: str = "", needed_by_date: str = "",
                                 submit_now: bool = True, route_reason: str = "", penanda: str = "") -> Dict[str, Any]:
    """Buat PR dari SO dalam satu langkah + notifikasi MD + jejak dua arah.

    `items` = daftar objek/dict dengan `product_id`, `quantity`, opsional `unit`,
    `est_price`, `note`. Menolak (400) bila: order tidak ada, item kosong, qty <= 0,
    produk tidak dikenal, atau sudah ada PR repeat/restock TERBUKA untuk produk sama
    (mencegah PR ganda — selaras aturan reorder R1-05).
    """
    order = await _order_or_raise(order_id)
    raw = list(items or [])
    if not raw:
        raise RestockError("Pilih minimal satu item yang ingin di-repeat/restock")
    from services import niat as _niat
    penanda = penanda or _niat.kunci_niat("repeat_restock", [order_id, [i if isinstance(i, dict) else i.model_dump() for i in raw]])
    lahir = await db.purchase_requisitions.find_one({"rencana_ref": penanda, "status": {"$nin": ["cancelled", "rejected"]}}, {"_id": 0}) if penanda else None
    if lahir:   # permintaan yang sama dikirim lagi sesudah servernya mati: PR-nya sudah ada, tinggal catatan dan kabarnya
        return _jawaban(lahir, await catat_di_pesanan(order, lahir, actor))

    open_prs = [p for p in await _open_restock_prs(order_id)
                if p.get("status") in OPEN_PR_STATUSES]
    already: Dict[str, str] = {}
    for p in open_prs:
        for it in p.get("items") or []:
            already[it.get("product_id", "")] = p.get("number", "")

    shims: List[_ItemShim] = []
    for it in raw:
        pid = str((it.get("product_id") if isinstance(it, dict)
                   else getattr(it, "product_id", "")) or "").strip()
        qty = float((it.get("quantity") if isinstance(it, dict)
                     else getattr(it, "quantity", 0)) or 0)
        unit = str((it.get("unit") if isinstance(it, dict)
                    else getattr(it, "unit", "")) or "").strip()
        est = float((it.get("est_price") if isinstance(it, dict)
                     else getattr(it, "est_price", 0)) or 0)
        note = str((it.get("note") if isinstance(it, dict)
                    else getattr(it, "note", "")) or "")
        if not pid:
            raise RestockError("Produk wajib dipilih untuk setiap baris repeat/restock")
        if qty <= EPS:
            raise RestockError("Jumlah (qty) setiap baris harus lebih besar dari 0")
        if pid in already:
            raise RestockError(
                f"Produk ini sudah punya permintaan repeat/restock terbuka "
                f"({already[pid]}). Selesaikan/batalkan PR itu dulu agar tidak dobel.")
        prod = await db.products.find_one(
            {"id": pid}, {"_id": 0, "name": 1, "sku": 1, "base_unit": 1,
                          "harga_pokok": 1, "price": 1, "id": 1, "stage": 1, "template_id": 1})
        if not prod:
            raise RestockError(f"Produk {pid} tidak ditemukan")
        from services import restock_source_service as _rss
        shims.append(_ItemShim(
            product_id=pid, quantity=round(qty, 2),
            unit=unit or prod.get("base_unit") or "meter",
            est_price=round(est, 2),   # kosong = dihitung `purchase_requisition_service` (daftar harga, lalu harga pokok)
            description=prod.get("name", ""),
            note=note or f"Repeat/restock dari {order.get('number', '')}",
            fulfillment_mode=await _rss.auto_route(prod, order.get("entity_id") or ""),
        ))

    wh = warehouse_id or await _default_warehouse(order)
    payload = _PRShim(
        items=shims, warehouse_id=wh, entity_id=order.get("entity_id") or "",
        reason=reason or (f"Repeat/restock permintaan pelanggan "
                          f"{order.get('customer_name', '')} (order {order.get('number', '')})"),
        needed_by_date=needed_by_date, source=PR_SOURCE, source_ref_id=order_id,
        preferred_supplier_id="", notes=notes, submit_now=bool(submit_now),
        route_reason=route_reason or reason,   # PP-07 — alasan di layarnya juga menjawab "mengapa dibeli jadi"; dulu ditanya tanpa tempat menulisnya
    )
    try:
        pr = await prs.create_requisition(
            payload, created_by=actor.get("name", "System"),
            created_by_id=actor.get("id", ""), tambahan={"rencana_ref": penanda} if penanda else None)
    except ValueError as exc:
        raise RestockError(str(exc)) from exc
    return _jawaban(pr, await catat_di_pesanan(order, pr, actor))


def _jawaban(pr: Dict[str, Any], notified: Any) -> Dict[str, Any]:
    from doc_status_registry import label
    status = label("purchase_requisition", pr.get("status"), pr).lower()
    return {"ok": True, "pr": pr, "notified_md": notified,
            "message": f"Permintaan pembelian {pr.get('number', '')} dibuat ({status})."
                       + (" MD sudah diberi tahu." if notified else "")}


async def catat_di_pesanan(order: Dict[str, Any], pr: Dict[str, Any], actor: Dict[str, Any]) -> bool:
    """Ekor PR yang sudah lahir: catatannya di pesanan, kabar ke MD, dan jejaknya. Sekali per PR, jadi aman diulang. → MD diberi tahu?"""
    items = pr.get("items") or []
    entry = {
        "pr_id": pr["id"], "pr_number": pr.get("number", ""),
        "status": pr.get("status", ""),
        "items": [{"product_id": i.get("product_id", ""), "product_name": i.get("description") or i.get("product_name") or "",
                   "quantity": i.get("quantity"), "unit": i.get("unit", "")} for i in items],
        "total_est_amount": pr.get("total_est_amount", 0),
        "requested_by": actor.get("name", ""), "requested_by_id": actor.get("id", ""),
        "requested_at": pr.get("created_at") or now_iso(), "reason": pr.get("reason", ""),
    }
    res = await db.sales_orders.update_one(
        {"id": order["id"], "restock_requests.pr_id": {"$ne": pr["id"]}},
        {"$push": {"restock_requests": entry},
         "$set": {"updated_at": now_iso(), "last_restock_note": (f"Permintaan repeat/restock → PR {pr.get('number', '')} "
                                                                 f"({len(items)} item)")}})
    if not res.modified_count:
        return False
    notified = await ops.notify_restock_request(order, pr, requester=actor.get("name", ""))
    from dependencies import audit
    await audit(actor.get("name", "System"), "restock_requested", "sales_order", order["id"],
                {"pr_id": pr["id"], "pr_number": pr.get("number", ""),
                 "items": len(items), "total_est": pr.get("total_est_amount", 0),
                 "notified_md": notified},
                "PS-21 — repeat/restock 1-klik dari Sales Order")
    return notified


async def _default_warehouse(order: Dict[str, Any]) -> str:
    """Gudang tujuan default: gudang alokasi order, else gudang pertama entitas."""
    for a in order.get("allocations") or []:
        if a.get("warehouse_id"):
            return a["warehouse_id"]
    # UAT 24 Okt (P9) — dulu mencari `warehouses.entity_id` (field yang tidak ada) lalu jatuh ke gudang PERTAMA
    # (bisa nonaktif, mis. WH-BDG). Kini: gudang penerimaan LOKASI pesanan (atau lokasi bawaan PT); fallback gudang
    # aktif yang boleh dipakai PT itu, utamakan gudang penerimaan.
    from fastapi import HTTPException
    from services import site_receiving_service as srs
    from services import kota as _kota
    # G1-D — sales memilih kota: tanpa lokasi pasti, coba tiap lokasi di kota pesanan sebelum lokasi bawaan PT.
    coba = [order.get("fulfillment_site_id") or ""]
    if not coba[0]:
        di_kota = await _kota.lokasi_di_kota(order.get("fulfillment_city") or "")
        bawaan = await srs.default_site_for_entity(order.get("entity_id"))
        coba = [bawaan, *di_kota] if bawaan in di_kota else [*di_kota, bawaan]
    for sid in dict.fromkeys(x for x in coba if x):
        try:
            return (await srs.receiving_warehouse(sid, order.get("entity_id")))["id"]
        except HTTPException:
            continue
    from services import warehouse_scope_service as whscope
    from services.warehouse_profile_service import fungsi
    q: Dict[str, Any] = {"$and": [whscope.usable_query(order.get("entity_id")), {"active": {"$ne": False}}]}
    rows = await db.warehouses.find(q, {"_id": 0, "id": 1, "roles": 1, "sharing_mode": 1}).sort("code", 1).to_list(100)
    rows.sort(key=lambda w: (0 if {"central_inbound", "transit"} & set(fungsi(w.get("roles"))) else 1,
                             0 if w.get("sharing_mode") == "dedicated" else 1))
    return rows[0]["id"] if rows else ""
