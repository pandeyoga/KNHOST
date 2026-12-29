"""Purchase Orders router: simplified PO management for inbound receiving."""
import logging
from typing import Any, Dict, List, Optional, Tuple
from fastapi import APIRouter, HTTPException, Request
from db import db
from services import pintu_status
from dependencies import has_permission, require_any_permission, require_permission, audit, current_user
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID, timeline_entry, total_dokumen
from entity_scope import assert_entity_access, entity_ctx, guard_doc, pastikan_akses, resolve_list_scope, resolve_requested_entity
from pagination import is_paged, get_page_params, merge_query, fetch_page, envelope
from services.cari_dokumen import saring_cari
from schemas import PurchaseOrderCreate, PurchaseOrderAmend
from services.config_service import current_pending_level, get_effective_settings
from services.po_amendment_service import amend_po as amend_po_service
from services import blanket_po_service
from services import line_scope             # FASE L — pagar & penyaring lini produk
from services import pr_sourcing_service as _pr_sourcing  # P-0 — asal dokumen PO
from services import po_board_service as _po_board       # FASE P — papan PO per lini
from services.badan_permintaan import baca_json
from services.alokasi_pesanan import kedatangan_berubah  # G5-B — ikatan pesanan yang menunggu barang PO
from services.grir_service import po_status_label
from services.doc_events import catat_dibuat, catat_tingkat, nama_pelaku
logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api")

# Status PO yang dianggap "barang sudah/akan diterima" → menimbulkan hutang (AP)
AP_LIABILITY_STATUSES = {"pending", "receiving", "partial", "completed", "closed_short"}
TERMINAL_PO_STATUSES = {"cancelled", "rejected", "closed_short", "completed"}


def _po_financials(po: Dict[str, Any]) -> Dict[str, Any]:
    """Hitung nilai keuangan PO: diterima, retur, dibayar, outstanding (AP).

    P0-1 — basis tagihan/hutang = grand_total (incl PPN & setelah diskon) bila ada,
    fallback ke total_amount (GROSS) untuk PO lama tanpa breakdown."""
    ordered_value = 0.0
    received_value = 0.0
    for it in po.get("items", []):
        price = float(it.get("price", 0) or 0)
        ordered_value += float(it.get("quantity", 0) or 0) * price
        received_value += float(it.get("received_qty", 0) or 0) * price
    gross_total = float(po.get("total_amount", 0) or 0)
    if gross_total <= 0.0:  # fallback PO lama tanpa total_amount tersimpan
        gross_total = ordered_value
    # Basis tagihan ke supplier: grand_total (incl PPN) bila tersedia, else gross.
    base = total_dokumen({**po, "total_amount": gross_total})
    amount_paid = float(po.get("amount_paid", 0) or 0)
    returned_amount = float(po.get("returned_amount", 0) or 0)
    billable = max(base - returned_amount, 0.0)
    outstanding = round(max(billable - amount_paid, 0.0), 2)
    if amount_paid <= 0.01:
        # P19 — PO yang hutangnya habis karena retur (tanpa pembayaran) bukan "belum bayar"
        pay_status = "settled_by_return" if (returned_amount > 0.01 and outstanding <= 0.01) else "unpaid"
    elif outstanding <= 0.01:
        pay_status = "paid"
    else:
        pay_status = "partial"
    return {
        "total_amount": round(base, 2),         # base tagihan (incl PPN bila ada) — dipakai UI/payables
        "gross_total": round(gross_total, 2),   # Σ subtotal (sebelum diskon & pajak)
        "discount_total": round(float(po.get("discount_total", 0) or 0), 2),
        "net_subtotal": round(float(po.get("net_subtotal", 0) or 0), 2),
        "dpp": round(float(po.get("dpp", 0) or 0), 2),
        "ppn_rate": float(po.get("ppn_rate", 0) or 0),
        "ppn_amount": round(float(po.get("ppn_amount", 0) or 0), 2),
        "grand_total": round(base, 2),
        "received_value": round(received_value, 2),
        "returned_amount": round(returned_amount, 2),
        "amount_paid": round(amount_paid, 2),
        "outstanding": outstanding,
        "payment_status": pay_status,
    }


async def _samakan_biaya_khusus(po: Dict[str, Any]) -> None:
    """G1-H — biaya, laba, dan dasar margin pesanan khusus yang dilayani PO ini = harga belinya."""
    from services.special_order_beli import samakan_biaya
    from services.special_order_fulfillment import pesanan_khusus_po
    for od_id in pesanan_khusus_po(po):
        try:
            await samakan_biaya(od_id, {"name": "Sistem (barang diterima)", "email": ""})
        except Exception as exc:  # noqa: BLE001 — penerimaan barang tidak boleh gagal karena hitungan biaya pesanan
            logger.warning("[recompute_po_status] biaya pesanan khusus %s belum disamakan: %s", od_id, exc)


async def recompute_po_status(po_id: str) -> bool:
    """Depth 1A — hitung status PO dari received_qty tiap item; True bila statusnya berpindah.
    Tidak menimpa status terminal (cancelled/rejected/closed_short/completed), dan tidak melewati persetujuan yang belum diberikan
    (G1-H): barang yang datang selagi PO menunggu persetujuan dihitung saat PO itu disetujui.
    G7-T3 — ditulis hanya di atas status dan barang yang dihitung; berubah di selanya (dibatalkan, diubah, diterima lagi) → dihitung ulang."""
    for _ in range(20):
        pindah = await _hitung_status_po(po_id)
        if pindah is not None:
            return pindah
    logger.warning("[recompute_po_status] PO %s terus berubah, statusnya dihitung pada penerimaan berikutnya", po_id)
    return False


async def _hitung_status_po(po_id: str) -> Optional[bool]:
    """Sekali hitung. None = PO berubah di sela hitungan, belum ada yang ditulis."""
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
    if not po or po.get("status") in TERMINAL_PO_STATUSES or po.get("status") == "waiting_approval":
        return False
    items = po.get("items", [])
    if not items:
        return False
    settings = await get_effective_settings(po.get("entity_id"))
    tol = float((settings.get("purchasing", {}) or {}).get("receive_tolerance_percent", 2.0) or 0)
    total_received = sum(float(it.get("received_qty", 0) or 0) for it in items)
    # Item dianggap lengkap bila received >= ordered*(1 - toleransi)
    all_complete = all(
        float(it.get("received_qty", 0) or 0) + 1e-6 >= float(it.get("quantity", 0) or 0) * (1 - tol / 100.0)
        for it in items
    )
    if all_complete and total_received > 0:
        new_status = "completed"
    elif total_received > 0:
        new_status = "partial"
    else:
        new_status = po.get("status", "pending")
    if new_status != po.get("status"):
        update_ops: Dict[str, Any] = {"$set": {"status": new_status, "updated_at": now_iso()}}
        if new_status == "completed":
            update_ops["$set"]["completed_at"] = now_iso()   # dibaca Performa Pemasok & bukti terima barang
            update_ops["$push"] = {"timeline": timeline_entry(
                "completed", "Penerimaan barang selesai", "Sistem",
                f"Total diterima {total_received:g}")}
        elif new_status == "partial":
            update_ops["$push"] = {"timeline": timeline_entry(
                "received", "Barang diterima sebagian", "Sistem",
                f"Diterima {total_received:g}")}
        tertulis = await pintu_status.tulis("purchase_orders", {"id": po_id, "status": po.get("status"), "items": items}, update_ops)
        if not tertulis.modified_count:
            return None
        await _samakan_biaya_khusus(po)
        from services.special_order_fulfillment import pesanan_khusus_po
        for od_id in (pesanan_khusus_po(po) if new_status == "completed" else []):   # G6-A — PO gabungan: tiap pesanannya
            # Fase 3/4 OD — barang pesanan khusus diterima gudang → OD Siap → SO OD dipenuhi & Surat Jalan (tugas outbound) lahir otomatis.
            try:
                from services import special_order_phase2 as _p2r
                await _p2r.mark_ready_if_all_received(od_id)   # 23 Okt — semua PO/MKO OD, bukan PO ini saja
            except Exception as exc:  # noqa: BLE001
                logger.warning("[recompute_po_status] efek samping gagal diabaikan: %s", exc)  # KN-C10
            try:
                from services import special_order_phase2 as _p2
                await _p2.on_goods_received(od_id)
            except Exception as exc:  # noqa: BLE001
                await db.special_orders.update_one({"id": od_id}, {"$set": {"shipping_error": str(exc)}})
        from services.special_order_perkiraan import segarkan_dokumen
        await segarkan_dokumen(po)   # G6-A
    return new_status != po.get("status")


async def recompute_po_payment_status(po_id: str) -> None:
    """Depth 1C — sinkronkan payment_status & outstanding PO."""
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
    if not po:
        return
    fin = _po_financials(po)
    await db.purchase_orders.update_one(
        {"id": po_id},
        {"$set": {"payment_status": fin["payment_status"], "outstanding": fin["outstanding"],
                  "updated_at": now_iso()}})


def _ada_diterima(po: Dict[str, Any]) -> bool:
    return any(float(it.get("received_qty") or 0) > 0 for it in po.get("items") or [])


async def _settle_after_revision(po_id: str) -> Dict[str, Any]:
    """S2 (pelatihan 18 Nov) — sesudah amandemen berlaku / persetujuan penuh: status PO dihitung ulang dari qty diterima
    dan ringkasan tagihan disinkronkan ke nilai PO baru (dulu "Belum Ditagih" tetap dari nilai lama). G2-B — PO yang sudah
    diterima sebagian tidak berpindah status saat diubah; yang mengikuti harga dan tanggalnya tetap disamakan di sini."""
    if not await recompute_po_status(po_id):
        po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}) or {}
        if _ada_diterima(po):
            from services.special_order_perkiraan import segarkan_dokumen
            await _samakan_biaya_khusus(po)
            await segarkan_dokumen(po)
    from services.vendor_bill_service import sync_po_billing
    await sync_po_billing(po_id)
    return await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}) or {}


def _inspection_request_from_po(po: Dict[str, Any], item: Dict[str, Any]) -> Dict[str, Any]:
    """FIX-6 — jejak penanda "minta inspeksi" yang berasal dari baris PO."""
    return {"requested": True, "source": "po_line", "po_number": po.get("po_number", ""),
            "by": po.get("created_by", ""), "at": now_iso()}


async def _create_inbound_tasks_for_po(po: Dict[str, Any]) -> None:
    """Buat inbound receiving task untuk tiap item PO (dipanggil saat PO siap
    diterima: langsung bila tak butuh approval, atau setelah di-approve)."""
    # Resolve warehouse name/city defensively (PO lama/seed mungkin tak menyimpannya).
    wh_name = po.get("warehouse_name", "")
    wh_city = po.get("warehouse_city", "")
    entity_id = po.get("entity_id") or ""  # F0-C/D: wms_tasks ter-stamp per entitas dari PO induk.
    if not wh_name and po.get("warehouse_id"):
        wh = await db.warehouses.find_one({"id": po["warehouse_id"]}, {"_id": 0, "name": 1, "city": 1})
        if wh:
            wh_name = wh.get("name", "")
            wh_city = wh.get("city", "") or wh_city
    tol = float(((await get_effective_settings(entity_id or None)).get("purchasing", {}) or {})
                .get("receive_tolerance_percent", 2.0) or 0)
    for item in po.get("items", []):
        # Phase 7.2 — idempotent saat re-approval amendment: jangan duplikat task yg sudah ada.
        # S2 (pelatihan 18 Nov) — "ada" = tugas yang BELUM memposting barang (menunggu/sedang diterima/dieskalasi).
        # Tugas karantina/QC/selesai (`qc_pending`, `qc_rejected`, `completed`) sudah diposting: dulu `qc_pending`
        # dianggap masih ada dan `expected_qty`-nya ditimpa sisa (0), sedangkan sesudah QC selesai lahir tugas BARU
        # sebesar qty penuh walau barangnya sudah diterima (amandemen PO ke qty diterima → tugas hantu di gudang).
        terbuka = {"po_id": po["id"], "product_id": item["product_id"], "flow_type": "inbound",
                   "status": {"$in": ["waiting_goods", "receiving", "qc_check", "put_away", "escalated"]}}
        existing = await db.wms_tasks.find_one(terbuka, {"_id": 0, "id": 1, "expected_qty": 1})
        ordered = float(item["quantity"] or 0)
        received = float(item.get("received_qty") or 0)
        remaining = round(max(0.0, ordered - received), 2)
        if not existing and received > 0 and remaining <= ordered * tol / 100 + 1e-6:
            continue   # S2 — baris sudah diterima penuh (dalam toleransi): tidak ada yang perlu diterima lagi
        if existing:
            # FIX-6 — penanda "minta inspeksi" baris PO (amandemen) ikut ke tugas yang masih menunggu barang.
            if item.get("inspection_requested"):
                await db.wms_tasks.update_one(
                    {"id": existing["id"], "inspection_request.requested": {"$ne": True}},
                    {"$set": {"inspection_request": _inspection_request_from_po(po, item)}})
            # KN-E18 — tugas sisa (kiriman parsial) mengharapkan SISA baris PO, bukan qty penuh.
            want = remaining
            if abs(float(existing.get("expected_qty", 0) or 0) - want) > 0.001:
                await db.wms_tasks.update_one(
                    {"id": existing["id"]},
                    {"$set": {"expected_qty": want, "unit": item.get("unit", "meter"),
                              "updated_at": now_iso()}})
            continue
        stages = ["waiting_goods", "receiving", "qc_check", "put_away", "completed"]
        task_id = new_id("wms")
        tugas = {
            "id": task_id,
            "entity_id": entity_id,
            "flow_type": "inbound",
            "source_type": "purchase_order",
            "po_id": po["id"],
            "po_number": po["po_number"],
            "product_id": item["product_id"],
            "product_name": item.get("product_name", ""),
            "sku": item.get("sku", ""),
            "expected_qty": remaining if received > 0 else item["quantity"],   # S2 — tugas sisa = SISA baris PO
            "received_qty": 0.0,
            "quantity": 0.0,
            "unit": item.get("unit", "meter"),
            # FASE U — faktor per dokumen ikut dibawa ke tugas gudang: satuan yang
            # panjangnya BERBEDA TIAP PESANAN (mis. PANEL) tidak punya faktor di
            # master, jadi kalau tidak dibawa ke sini layar penerimaan akan menolak
            # konversi ("belum punya aturan") padahal pesanannya jelas menyebutnya.
            "unit_factor": item.get("unit_factor"),
            "unit_factor_to": item.get("unit_factor_to", ""),
            # FASE U — dua satuan: RENCANA jumlah roll turun dari baris PO, sedangkan
            # `qty_rolls` (hasil) DIHITUNG saat penerimaan selesai dari roll yang lahir.
            "expected_rolls": item.get("qty_rolls") if received <= 0 else None,
            "qty_rolls": None,
            "warehouse_id": po["warehouse_id"],
            "warehouse_name": wh_name,
            "warehouse_city": wh_city,
            "supplier_name": po.get("supplier_name", ""),
            # FASE E — nama & kode barang VERSI SUPPLIER ditampilkan berdampingan dengan
            # nama KN saat penerimaan, agar petugas gudang tidak salah barang.
            "supplier_sku": item.get("supplier_sku", ""),
            "supplier_item_name": item.get("supplier_item_name", ""),
            "supplier_item_id": item.get("supplier_item_id", ""),
            # FASE F-1 — satuan & faktor versi supplier ikut dibawa agar layar penerimaan
            # bisa langsung menawarkan input qty dalam SATUAN SUPPLIER (F1-01).
            "supplier_uom": item.get("supplier_uom", ""),
            "supplier_conv_factor": item.get("supplier_conv_factor", 0),
            "expected_grade": item.get("expected_grade", ""),
            # FIX-6 (keputusan pemilik 10 Nov) — "minta inspeksi" dari baris PO.
            "inspection_request": (_inspection_request_from_po(po, item) if item.get("inspection_requested") else None),
            "bin_id": "", "batch": "", "lot": "", "roll_id": "",
            "status": stages[0], "stages": stages, "scan_log": [],
            "escalation": None,
            "created_by": nama_pelaku() or po.get("created_by", "system"),   # G2-B — penyetujunya, bukan pembuat PO
            "created_at": now_iso(), "updated_at": now_iso(),
        }
        # Diperiksa lagi pada saat menulis: selama proses ini macet, penyapu (`sapu_tugas_po`) bisa sudah membuatkannya.
        lahir = await db.wms_tasks.update_one(terbuka, {"$setOnInsert": tugas}, upsert=True)
        if not lahir.upserted_id:
            continue
        await catat_dibuat("wms_tasks", tugas, tugas["created_by"])
        # FASE G-4 — tugas penerimaan (GRN) menaut ke PO induknya, dua arah.
        from services import doc_refs_service as _refs
        await _refs.safe_link(("grn", task_id), ("purchase_order", po["id"]),
                              "parent", note=f"penerimaan {item.get('product_name', '')}".strip())


async def sapu_tugas_po(sejak: str, sebelum: str) -> int:
    """G7-T3 — penyapu berkala (`niat.sapu`): PO siap diterima yang prosesnya mati sebelum semua tugas penerimaannya dibuat,
    padahal tanpa tugas barangnya tidak bisa diterima. Hanya baris yang belum pernah punya tugas; PO kontrak memang tanpa tugas.
    → jumlah PO yang dilengkapi."""
    from services import atomic_claim
    beres = 0
    async for po in db.purchase_orders.find({"status": "pending", "po_type": {"$ne": "blanket"},
                                             "updated_at": {"$gt": sejak, "$lt": sebelum}}, {"_id": 0}):
        try:
            if not await _tanpa_tugas(po):
                continue
            po = await atomic_claim.claim("purchase_orders", po["id"], "po_tugas_gudang", precondition={"status": "pending"}, actor="System")
            try:
                baris = await _tanpa_tugas(po)
                if baris:
                    await _create_inbound_tasks_for_po({**po, "items": baris})
                    await kedatangan_berubah(po)
                    beres += 1
            finally:
                await atomic_claim.release("purchase_orders", po["id"], po[atomic_claim.LOCK]["token"])
        except Exception as exc:  # noqa: BLE001 — satu kegagalan tidak menghentikan sisanya; dicoba lagi putaran berikutnya
            logger.warning("[po] tugas penerimaan %s belum dilengkapi: %s", po["id"], getattr(exc, "detail", None) or exc)
    return beres


async def _tanpa_tugas(po: Dict[str, Any]) -> List[Dict[str, Any]]:
    ada = await db.wms_tasks.distinct("product_id", {"po_id": po["id"], "flow_type": "inbound"})
    return [it for it in po.get("items") or [] if it.get("product_id") not in ada]


PO_CARI = ["po_number", "supplier_name", "warehouse_name", "sales_name", "pr_number", "items.product_name", "items.sku"]


PO_RINGKAS = {"_id": 0, **dict.fromkeys(("id", "po_number", "supplier_id", "supplier_name", "entity_id", "warehouse_id", "warehouse_name", "status",
                                        "created_at", "po_date", "line_code", "total_amount", "grand_total"), 1)}


async def _po_list_query(request: Request, actor: Dict[str, Any], entity_id: str, line: str, late: str) -> Dict[str, Any]:
    ctx = await entity_ctx(request)
    query = {"po_type": {"$ne": "blanket"}}  # blanket punya daftar terpisah (GET /purchase-orders/blanket)
    query = resolve_list_scope("purchase_orders", query, ctx, entity_id)
    if late:
        # PO terlambat = masih menunggu barang & lewat tanggal janji supplier.
        # Perbandingan string aman untuk format campur (date-only & ISO datetime).
        from services.book_date import tanggal_buku
        today = tanggal_buku()   # G1-I (X1-13) — tanggal WIB
        query = merge_query(query, {
            "status": {"$in": ["pending", "receiving", "partial"]},
            "expected_delivery_date": {"$gt": "", "$lt": today},
        })
    # FASE L — pagar lini + chip `?line=` (pemilik: "berlaku di semua tempat, bukan
    # hanya saat membuat PO").
    return line_scope.narrow(query, actor, line, field=line_scope.LINES_FIELD)


async def _dari_permintaan_saya(actor: Dict[str, Any]) -> Dict[str, Any]:
    """PO yang tercatat pada permintaan pembelian buatan `actor`. Permintaan lama tanpa id pembuat dikenali dari namanya."""
    milik = {"$or": [{"created_by_id": actor.get("id") or "-"},
                     {"created_by_id": {"$in": [None, ""]}, "created_by": actor.get("name") or "-"}]}
    pr = await db.purchase_requisitions.find(milik, {"_id": 0, "id": 1, "po_ids": 1}).to_list(5000)
    nomor = [p["id"] for p in pr]
    po = [x for p in pr for x in (p.get("po_ids") or [])]
    return {"$or": [{"pr_id": {"$in": nomor}}, {"pr_ids": {"$in": nomor}}, {"id": {"$in": po}}]}


PO_PAYMENT_FILTERS = ("unpaid", "partial", "paid", "settled_by_return")


def _payment_filter(payment: str) -> Dict[str, Any]:
    """Chip status bayar (`?payment=` dipisah koma). PO lama tanpa field dihitung `unpaid`."""
    vals = [x for x in (payment or "").split(",") if x in PO_PAYMENT_FILTERS]
    if not vals:
        return {}
    cond: List[Dict[str, Any]] = [{"payment_status": {"$in": vals}}]
    if "unpaid" in vals:
        cond.append({"payment_status": {"$in": [None, ""]}})
    return {"$or": cond}


@router.get("/purchase-orders/status-counts")
async def purchase_order_status_counts(request: Request, entity_id: str = None, line: str = "",
                                       late: str = "", q: str = "", payment: str = "") -> Dict[str, Any]:
    """Jumlah PO per status & per status bayar (lencana tab/chip) — lingkup sama dengan daftar."""
    actor = await require_permission(request, "purchase_order", "view")
    query = await _po_list_query(request, actor, entity_id, line, late)
    if q:
        query = await saring_cari("purchase_orders", query, q, PO_CARI)
    # Audit UI tahap 2 (G4-30) — chip status bayar tidak menghitung PO batal/ditolak ("Belum Bayar 30" vs 26).
    pay_rows = await db.purchase_orders.aggregate(
        [{"$match": merge_query(query, {"status": {"$nin": ["cancelled", "rejected"]}})},
         {"$group": {"_id": "$payment_status", "n": {"$sum": 1}}}]).to_list(20)
    by_payment: Dict[str, int] = {}
    for r in pay_rows:
        k = r["_id"] if r["_id"] in PO_PAYMENT_FILTERS else "unpaid"
        by_payment[k] = by_payment.get(k, 0) + r["n"]
    query = merge_query(query, _payment_filter(payment))
    rows = await db.purchase_orders.aggregate([{"$match": query}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}]).to_list(50)
    by_status = {r["_id"] or "": r["n"] for r in rows}
    # G7-L2 — hitungan "Telat datang" (saringan & kata cari sama; syaratnya satu tempat: `_po_list_query(late)`).
    telat = merge_query(await _po_list_query(request, actor, entity_id, line, "1"), _payment_filter(payment))
    if q:
        telat = await saring_cari("purchase_orders", telat, q, PO_CARI)
    return {"by_status": by_status, "by_payment": by_payment, "total": sum(by_status.values()),
            "telat": await db.purchase_orders.count_documents(telat)}


@router.get("/purchase-orders")
async def list_purchase_orders(request: Request, entity_id: str = None,
                               line: str = "", late: str = "", status: str = "", payment: str = "", tahap: str = "",
                               permintaan: str = "", ringkas: bool = False) -> Any:
    """List all purchase orders. Opt-in paginasi (?page/?page_size). `status`/`payment` boleh dipisah koma.
    `?permintaan=saya` = hanya PO yang lahir dari permintaan pembelian buatan pengguna ini (Pantau PO bahan di HP).
    Berhalaman: tiap PO membawa `papan` (tahap pengerjaan, sales, warna) dan bisa disaring `?tahap=belum|berjalan|selesai`."""
    actor = await require_permission(request, "purchase_order", "view")
    query = merge_query(await _po_list_query(request, actor, entity_id, line, late), _payment_filter(payment))
    if permintaan == "saya":
        query = merge_query(query, await _dari_permintaan_saya(actor))
    if status:
        query = merge_query(query, {"status": {"$in": [x for x in status.split(",") if x]}})
    if is_paged(request):
        page, page_size, q, _sort = get_page_params(request)
        if q:
            query = await saring_cari("purchase_orders", query, q, PO_CARI)
        if tahap in _po_board.TAHAP_KELOMPOK:   # tahap diturunkan dari master lini + bukti, jadi disaring sesudah dihitung
            from services.muat_data import per_kelompok
            isi, total, awal = [], 0, (page - 1) * page_size
            async for pos in per_kelompok(db.purchase_orders.find(query, {"_id": 0}).sort([("created_at", -1), ("id", 1)])):
                papan = await _po_board.baris_papan(pos)
                cocok = [{**p, "papan": papan.get(p["id"])} for p in pos
                         if _po_board.kelompok_tahap((papan.get(p["id"]) or {}).get("stages") or []) == tahap]
                isi += cocok[max(0, awal - total):max(0, awal + page_size - total)]
                total += len(cocok)
            return envelope(isi, total, page, page_size)
        items, total = await fetch_page(db.purchase_orders, query, page, page_size, sort_field="created_at", sort_dir=-1)
        papan = await _po_board.baris_papan(items)
        return envelope([{**p, "papan": papan.get(p.get("id"))} for p in items], total, page, page_size)
    # PP-05 — antrean putusan (`status`) dan pilihan PO di formulir (`ringkas=1`, tanpa isi yang berat) selalu lengkap: PO lama yang direvisi
    # atau belum ditagih tidak hilang di belakang 300 PO baru. Tanpa keduanya = 300 terbaru, dan jawabannya menyebut "300 dari M".
    return await db.purchase_orders.find(query, PO_RINGKAS if ringkas else {"_id": 0}).sort("created_at", -1).to_list(None if status or ringkas else 300)


@router.post("/purchase-orders")
async def create_purchase_order(payload: PurchaseOrderCreate, request: Request) -> Dict[str, Any]:
    """Create a new purchase order (auto-create inbound task bila tak butuh approval)."""
    actor = await require_any_permission(request, [("purchase_order", "create"), ("purchase_order", "create_bahan")])
    ctx = await entity_ctx(request)
    payload.entity_id = resolve_requested_entity(ctx, payload.entity_id)   # sama dengan permintaan pembelian
    if not await has_permission(actor, "purchase_order", "create"):
        await _assert_material_only([it.product_id for it in payload.items], payload.entity_id)
    return await _create_po_core(payload, actor, active_entity_id=payload.entity_id)


async def _assert_material_only(product_ids: List[str], entity_id: str) -> None:
    """MP-T5c (K-77) — pemegang izin "Buat PO bahan" saja: semua barangnya barang katalog bertahap bahan (pengaturan)."""
    import domain_registry as dr
    from services import config_resolver
    # Tanpa cadangan sendiri: nilai bawaan registri (greige/PFD/PFP) yang berlaku bila PT belum mengatur.
    allowed = [str(x) for x in await config_resolver.value_of("purchasing.material_purchase_stages",
                                                              {"entity_id": entity_id})]
    names = ", ".join(dr.label_of("stage", a) or a for a in allowed) or "-"
    for pid in product_ids:
        prod = await db.products.find_one({"id": pid or ""}, {"_id": 0, "sku": 1, "stage": 1})
        st = dr.normalize_stage((prod or {}).get("stage"))
        if not prod or st not in allowed:
            raise HTTPException(status_code=403, detail=(
                f"Akses Anda hanya untuk pembelian bahan ({names}). "
                f"{(prod or {}).get('sku') or 'Barang non-katalog'} bertahap {dr.label_of('stage', st) or st or 'tidak tercatat'}."))


@router.get("/purchase-orders/resolve-sourcing")
async def resolve_po_sourcing(request: Request, supplier_id: str = "", product_id: str = "",
                              qty: float = 0.0, unit: str = "", perkiraan: float = 0.0,
                              termasuk_ppn: Optional[bool] = None, entity_id: str = "") -> Dict[str, Any]:
    """FASE F-2 — pratinjau sumber harga PO manual untuk 1 baris (dipakai POCreateForm).

    Mengembalikan harga usulan + sumbernya (kontrak pembelian / harga terakhir barang
    supplier / master) + jejak `explain[]` + nomor kontrak & SKU supplier, sehingga form
    bisa mengisi harga otomatis dan menampilkan lencana asal harga.

    PR-T3 (S7) — dulu cukup login (harga kontrak/terakhir supplier terbaca siapa pun); kini pembuat/pengubah PO. PP-07 — pemegang "Buat PO
    bahan" untuk barang bertahap bahan saja, sama dengan PO yang boleh dibuatnya. `termasuk_ppn` = dasar PPN yang sedang dipilih di form.
    """
    actor = await require_any_permission(request, [("purchase_order", "create"), ("purchase_order", "update"), ("purchase_order", "create_bahan")],
                                 detail="Anda belum punya akses untuk mengisi harga PO otomatis. Minta Admin "
                                        "menambahkan akses 'Pembelian & Pengadaan'.")
    if not product_id:
        raise HTTPException(status_code=400, detail="product_id wajib diisi.")
    ctx = await entity_ctx(request)
    eid = resolve_requested_entity(ctx, entity_id)
    if eid in ("", "all"):
        eid = DEFAULT_ENTITY_ID
    if not (await has_permission(actor, "purchase_order", "create") or await has_permission(actor, "purchase_order", "update")):
        await _assert_material_only([product_id], eid)
    from services import harga_beli
    from services.pr_sourcing_service import permintaan_disetujui
    prod = await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    src = await harga_beli.cari(supplier_id=supplier_id, product_id=product_id, qty=float(qty or 0), unit=unit or "", entity_id=eid, prod=prod,
                                perkiraan=max(perkiraan, 0.0), termasuk_ppn=termasuk_ppn)   # yang diketik orang di permintaannya: jalan terakhir, ditandai begitu
    # PP-07 — harganya per satuan yang sedang dipilih di form (`unit`), dengan harga aslinya di sebelahnya. Kosong = belum ada, dan
    # `note` menyebut sebabnya. Permintaan yang belum dibeli ikut disebut supaya barangnya tidak dibeli dua kali.
    return {**{k: src[k] for k in ("price", "unit", "source", "source_price", "source_unit", "source_ref", "contract_id", "contract_number", "blanket_id",
                                   "blanket_number", "blanket_unit", "blanket_remaining", "supplier_item_id", "supplier_sku", "supplier_item_name", "expected_grade",
                                   "discount_percent", "price_includes_ppn", "source_includes_ppn", "payment_term_code", "lead_time_days", "moq", "moq_unit", "below_moq", "explain", "tax_mode", "tax_note")},
            "source_label": harga_beli.SUMBER.get(src["source"], ""), "ppn_default": src["ppn_bawaan"],
            "note": "" if src["price"] > 0 or not supplier_id else harga_beli.pesan_belum_ada(src, prod),
            "open_requests": await permintaan_disetujui([product_id], eid)}


async def _create_po_core(payload: PurchaseOrderCreate, actor: Dict[str, Any], *,
                          po_type: str = "standard", parent: Dict[str, Any] = None,
                          force_approval: bool = False, force_reason: str = "",
                          extra_note: str = "", active_entity_id: str = DEFAULT_ENTITY_ID, kunci_kirim: str = "",
                          periksa_saja: bool = False) -> Dict[str, Any]:
    """PO yang isinya datang dari form: Buat PO, tarikan Kontrak Pembelian, bahan makloon, dan kartu Tanya KN. Baris dan kepalanya
    disusun `services/po_susun.py`, sama dengan PO dari permintaan dan penawaran (PP-07); di sini hanya asal dan urutannya.

    `parent` = Kontrak Pembelian yang ditarik (kuncinya dipegang pemanggil). `force_approval`/`force_reason` = tarikan yang melewati sisanya.
    `periksa_saja` = semua pemeriksaan sampai tepat sebelum tulisan pertama, lalu berhenti (PO bahan order makloon,
    `services/makloon_po_bahan.periksa`)."""
    from services import po_susun as susun_po, site_receiving_service as srs, uom_rules_service as uomr
    from services import special_order_beli as _odb
    entity_id = payload.entity_id or active_entity_id or DEFAULT_ENTITY_ID
    if not kunci_kirim and not periksa_saja:
        kunci_kirim, lahir = await susun_po.kiriman_ulang(payload.model_dump())
        if lahir:
            return safe_doc(lahir)
    # E4.1 / P9 — PO dikirim ke LOKASI: gudang penerimaan lokasi itu yang boleh dipakai PT PO-nya (dulu PT yang sedang aktif).
    tujuan = await srs.resolve_destination(entity_id, payload.ship_to_site_id, payload.warehouse_id)
    pemasok = await susun_po.pemasok_sah(payload.supplier_id, payload.supplier_name, payload.supplier_contact, entity_id=entity_id)
    isian = [it.model_dump() for it in payload.items]
    from services.harga_beli import dasar_ppn
    for it, asli in zip(isian, payload.items):
        if "discount_percent" not in asli.model_fields_set and not float(it.get("price") or 0) > 0:
            it["discount_percent"] = None   # harga dan diskonnya dicari bersama
        if parent:
            it["kontrak"] = {"id": parent["id"], "nomor": parent.get("po_number", ""), "satuan": it.get("unit") or ""}
            it["harga_tetap"] = {"source": "blanket", "price": it["price"], "discount_percent": it.get("discount_percent"), "termasuk_ppn": dasar_ppn(parent),
                                 "kalimat": f"Tarikan Kontrak Pembelian {parent.get('po_number', '')}"}
    produk = await susun_po.periksa_barang(isian, pemasok=pemasok, entity_id=entity_id, sebutan="PO", alasan_jalur=getattr(payload, "route_reason", "") or "")
    sudah_diminta = [] if parent or periksa_saja else await _pr_sourcing.peringatan_permintaan(produk, entity_id)
    engine = await uomr.load_engine(entity_id)   # KF-T3 — PT PO
    async with susun_po.kunci_kontrak("" if parent else pemasok["id"], produk, entity_id, actor.get("name", "")):   # tarikan: dipegang pemanggilnya
        baris = [await susun_po.susun(it, produk[it["product_id"]], pemasok=pemasok, entity_id=entity_id, engine=engine,
                                      grade_boleh_turun=po_type == "call_off", termasuk_ppn=payload.price_includes_ppn) for it in isian]
        po = await susun_po.rakit(
            baris, entity_id=entity_id, pemasok=pemasok, tujuan=tujuan, actor=actor, pembuat=actor.get("name") or payload.created_by or "Admin",
            judul="Call-off dibuat" if po_type == "call_off" else "PO dibuat",
            rincian=" · ".join(x for x in (f"dari kontrak {parent.get('po_number', '')}" if parent else "", extra_note) if x),
            tanggal=payload.expected_delivery_date or "", catatan=payload.notes, diskon_pesanan=payload.order_discount_percent, tax_mode=payload.tax_mode or "",
            kode_termin=payload.payment_term_code or "", termasuk_ppn=payload.price_includes_ppn, induk=parent, po_type=po_type,
            paksa=(force_reason or "blanket_overcall") if force_approval else "",
            anggaran={"budget_dimension": (payload.budget_dimension or "").strip(), "budget_key": (payload.budget_key or "").strip()},
            # P-0 — PO manual tidak punya PR/SO asal; kolomnya tetap ada dan kosong (papan PO membedakannya dari dokumen lama).
            asal={**_pr_sourcing.PO_ORIGIN_EMPTY, "source": "manual", "call_off_note": extra_note if po_type == "call_off" else "",
                  "import_flag": payload.import_flag,   # R0 — None = ikut pemasoknya
                  **({"kunci_kirim": kunci_kirim} if kunci_kirim else {})}, coba=periksa_saja, peringatan_lain=sudah_diminta)
        if periksa_saja:
            return {"items": po["items"], "total_amount": po["total_amount"], "supplier_name": pemasok["name"]}
        async with _odb.ditulis_langsung(po, over_reason=payload.over_reason, supplier_reason=payload.supplier_reason, actor=actor) as _khusus:
            po.update(_khusus)
            await db.purchase_orders.insert_one(po)
            _khusus_warnings = await _odb.tautkan_po(po, payload.supplier_reason, actor)
    await susun_po.sesudah_lahir(po)
    await audit(actor["name"], "po_created", "purchase_order", po["id"], {
        "po_number": po["po_number"], "supplier": pemasok["name"], "supplier_id": pemasok["id"], "total_amount": po["total_amount"],
        "approval_required": po["approval_required"], "required_role": po["required_approval_role"], "approval_reason": po["approval_reason"]})
    out = safe_doc(po)
    out["warnings"] = [*(po.get("purchase_warnings") or []), *_khusus_warnings]   # G7-T3 — kalimat yang sama dengan PO dari PR
    await _attach_peringatan(out, actor)   # KODE R-9 — pemasok PO ≠ pemasok artikel → peringatan (tidak memblokir)
    return out


async def _attach_peringatan(po: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """KODE (R-9) — `peringatan` = baris yang induk produknya ber-pemasok lain dari pemasok PO (`PEMASOK_BEDA`; tidak
    disimpan, dihitung ulang tiap jawaban PO). PO tanpa `supplier_id` → []; nama pemasok artikel hanya untuk pelaku
    ber-visibilitas `supplier` (`kode_produk_service.peringatan_untuk`)."""
    from services.kode_produk_service import peringatan_untuk
    po["peringatan"] = await peringatan_untuk(actor, po.get("supplier_id") or "", po.get("items") or [])
    return po


@router.post("/purchase-orders/{po_id}/amend")
async def amend_purchase_order(po_id: str, payload: PurchaseOrderAmend, request: Request) -> Dict[str, Any]:
    """Phase 7.2 — amandemen PO (item/supplier/tanggal/catatan) + version history + re-approval penuh.

    Aturan owner: ubah semua field (1.c); SELALU re-approval dari awal (2.a); boleh saat partial
    receiving — qty tak boleh < qty diterima & item ber-penerimaan tak bisa dihapus (3.b); simpan
    snapshot penuh + diff tiap versi (4.a); alasan + audit WAJIB (5.a).

    Domain logic diekstrak ke ``services/po_amendment_service.py`` (jaga batas ukuran router ≤800).
    Service mengembalikan ``{po, needs_approval}``; router memutuskan inbound task / notifikasi.
    """
    actor = await require_permission(request, "purchase_order", "update")
    _po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
    if not _po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    assert_entity_access(_po, "purchase_orders", await entity_ctx(request))   # KN-E46
    result = await amend_po_service(po_id, payload, actor)
    updated = result["po"]
    from services.pr_sourcing_service import samakan_realisasi_po
    from services.special_order_perkiraan import segarkan_dokumen
    from services.special_order_beli import tautkan_po
    await samakan_realisasi_po(po_id, actor_name=actor["name"])   # G6-A — jumlahnya berubah → sisa PR-nya ikut terbuka/tertutup
    khusus = await tautkan_po(updated, payload.reason, actor)   # G7-T3 — tambahan di luar PR ikut tercatat di pesanan khususnya
    await segarkan_dokumen(updated)   # G6-A — tanggal kirim PO berubah → perkiraan pesanan khususnya ikut
    from services import po_variance_task_service as _pvt
    await _pvt.close_amendment_tasks(po_id, actor["name"])  # W2-REQ-06
    from services.po_susun import sesudah_berubah
    await sesudah_berubah(updated, lama=_po)   # PP-07
    if result["needs_approval"]:
        from services.notification_service import notify_po_awaiting_approval
        await notify_po_awaiting_approval(updated)
        from services.vendor_bill_service import sync_po_billing
        await sync_po_billing(po_id)   # S2 — ringkasan tagihan mengikuti nilai versi baru
        out = safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}))
        return await _attach_peringatan({**out, "warnings": [*result["warnings"], *khusus]}, actor)
    await _create_inbound_tasks_for_po(updated)
    out = safe_doc(await _settle_after_revision(po_id))
    await kedatangan_berubah(out)   # G5-B — jumlah atau tanggalnya berubah → ikatan pesanan yang menunggu ikut
    return await _attach_peringatan({**out, "warnings": [*result["warnings"], *khusus]}, actor)


async def _assert_fresh_decision(po: Dict[str, Any], request: Request, body: Optional[Dict[str, Any]] = None) -> None:
    """P20 DOC-03 — keputusan atas versi PO yang sudah basi (diamandemen sesudah layar dibuka) → 409."""
    if body is None:
        body = await baca_json(request) or {}   # tanpa body = klien lama, tidak dicek
    exp = (body or {}).get("expected_version")
    if exp not in (None, "") and int(exp) != int(po.get("version", 1) or 1):
        raise HTTPException(status_code=409, detail=(
            f"PO sudah berubah (v{exp} → v{po.get('version', 1)}) sejak Anda membukanya. Muat ulang dan tinjau versi terbaru."))


async def _po_policy_level(po: Dict[str, Any]) -> tuple:
    """KP-T4 — (jenis kebijakan, nomor jenjang, potret peran) untuk jenjang PO yang sedang menunggu.

    Dokumen baru menyimpan `policy_kind` + potret `roles` per jenjang (D3). Dokumen lama (sebelum pengalihan): jumlah
    jenjang tetap seperti tersimpan; jenjang 1 yang nilainya di bawah ambang Aturan Persetujuan PO = jenjang paksa
    (penyimpangan harga / lewat kontrak) → jenis `purchase_order.deviasi_harga`."""
    from services import approval_policy_service as aps
    chain = po.get("approval_chain") or [{"level": 1, "status": "pending"}]
    cur = current_pending_level(chain) or chain[0]
    level = int(cur.get("level") or 1)
    kind = cur.get("policy_kind") or ""
    if not kind:
        kind = "purchase_order"
        if level == 1 and not await aps.required_levels("purchase_order", po.get("entity_id"),
                                                        float(po.get("total_amount") or 0)):
            kind = "purchase_order.deviasi_harga"
    return kind, level, cur.get("roles")


async def _assert_po_policy(po: Dict[str, Any], actor: Dict[str, Any], action: str) -> None:
    from services import approval_policy_service as aps
    kind, level, snap = await _po_policy_level(po)
    await aps.assert_can_decide(kind, po.get("entity_id"), float(po.get("total_amount") or 0), actor, level,
                                action=action, snapshot_roles=snap)


def _po_nominal(po: Dict[str, Any]) -> float:
    """KF-T6 — nilai PO untuk `kontrol.setujui_po.batas_nominal`."""
    try:
        return total_dokumen(po)
    except (TypeError, ValueError):
        return 0.0


async def _pengubah_dihitung(po: Dict[str, Any], actor: Dict[str, Any]) -> Tuple[List[str], str]:
    """PP-14 (PG-845) — pengubah PO sejak isinya terakhir berlaku ikut dihitung pengaju, bila PT mengaturnya."""
    from services import config_resolver
    if not await config_resolver.value_of("kontrol.pengubah_po_dihitung", {"entity_id": po.get("entity_id") or ""}):
        return [], ""
    pengubah: List[str] = []
    for a in reversed(po.get("amendments") or []):
        pengubah.append(a.get("amended_by_id") or a.get("amended_by") or "")
        if (a.get("snapshot_before") or {}).get("status_before") != "waiting_approval":
            break   # sebelum perubahan ini PO-nya sudah berlaku
    ikut = {str(actor.get("id") or ""), str(actor.get("name") or "")} & {x for x in pengubah if x}
    return [x for x in pengubah if x], "Anda yang mengubah PO ini" if ikut and actor.get("id") != po.get("created_by_id") else ""


@router.post("/purchase-orders/{po_id}/approve")
async def approve_purchase_order(po_id: str, request: Request) -> Dict[str, Any]:
    """Fase 1B — approve PO (role dinamis dari matriks). Setelah approve, PO
    masuk status 'pending' dan inbound receiving task otomatis dibuat."""
    actor = await current_user(request)
    po = safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}))
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    # PK-47 (PR-15) — penjaga PENUGASAN PT, sama dengan baca/ubah PO: PO PT lain = tidak ada.
    await guard_doc(request, "purchase_orders", po, strict=False, not_found="Purchase Order tidak ditemukan")
    if po.get("status") != "waiting_approval":
        raise HTTPException(status_code=409, detail=f"{po.get('po_number')} {po_status_label(po.get('status'))}, tidak sedang menunggu persetujuan.")
    await _assert_fresh_decision(po, request)
    required = po.get("required_approval_role")
    # KP-T4 (PR-05) — boleh memutus = izin `purchase_order.approve` + peran tercantum di Aturan Persetujuan untuk
    # (jenis, PT, nilai, jenjang berjalan); dulu hanya peringkat peran, tanpa izin, dan pesannya mencetak id peran.
    await _assert_po_policy(po, actor, "approve")
    # KF-T6 — pembuat ≠ penyetuju dari `kontrol.setujui_po.*` (satu pembantu; Admin boleh sendiri bila diatur, dicatat).
    # 2026-10 — admin menyetujui SEMUA tingkat sekaligus.
    from services import approval_matrix_service as _amx
    from services import dual_control as _dc
    is_admin = _amx.is_admin(actor)
    pengubah, sebab = await _pengubah_dihitung(po, actor)
    await _dc.tolak_bila_pelaku_sama("setujui_po", {**po, "number": po.get("po_number")}, actor,
                                     po.get("entity_id", ""), nominal=_po_nominal(po), sebab=sebab,
                                     pengaju=[po.get("created_by_id"), *pengubah])

    # R6.3 — Budget Control: cek anggaran SEBELUM approval diproses (semua tingkat).
    # Komitmen PO ini sendiri dikecualikan agar tidak dihitung ganda.
    from services import budget_service
    try:
        budget_check = await budget_service.enforce_po_budget(po, "po_approve", actor, exclude_po_id=po_id)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))

    from services.po_persetujuan import harga_berganti_sesudah_datang
    if sebab := harga_berganti_sesudah_datang(po):   # PP-11 — harga barang yang sudah masuk gudang terkunci, juga lewat persetujuan
        raise HTTPException(status_code=409, detail=sebab)
    # Fase 7.1 — approval BERJENJANG: tandai level berjalan approved, lalu lanjut/selesai.
    chain = po.get("approval_chain") or [{"level": 1, "required_role": required, "status": "pending",
                                          "approved_by": "", "approved_by_id": "", "approved_at": ""}]
    pending = current_pending_level(chain)
    if pending is None:
        raise HTTPException(status_code=409, detail="Semua tingkat approval sudah disetujui.")
    # KN-D05 → KF-T6 — satu orang tidak menandatangani dua tingkat: penyetuju tingkat sebelumnya = "pengaju" tingkat
    # berikutnya (`kontrol.po_tingkat_berikut.*`; Admin menyetujui semua tingkat sekaligus).
    await _dc.tolak_bila_pelaku_sama("po_tingkat_berikut", {**po, "number": po.get("po_number")}, actor,
                                     po.get("entity_id", ""),
                                     pengaju=[lv.get("approved_by_id") for lv in chain if lv.get("status") == "approved"])
    # KN-B04 — CAS: tulisan berprasyarat status + tingkat berjalan; dua manajer yang
    # menyetujui bersamaan → tepat satu 200, sisanya 409 (bukan tugas penerimaan ganda).
    _cas = {"id": po_id, "status": "waiting_approval"}
    if "approval_level_current" in po:
        _cas["approval_level_current"] = po["approval_level_current"]
    if "version" in po:   # DOC-03 — amandemen di sela baca & tulis → 409, bukan setuju atas versi basi
        _cas["version"] = po["version"]
    for lv in ([l for l in chain if l.get("status") == "pending"] if is_admin else [pending]):
        lv["status"] = "approved"
        lv["approved_by"] = actor["name"]
        lv["approved_by_id"] = actor.get("id", "")
        lv["approved_at"] = now_iso()

    next_pending = current_pending_level(chain)
    if next_pending is not None:
        # Masih ada tingkat berikutnya → tetap menunggu approval tingkat selanjutnya.
        updated = await pintu_status.ambil("purchase_orders",
            _cas,
            {"$set": {"status": "waiting_approval", "approval_status": "pending",
                      "approval_chain": chain, "required_approval_role": next_pending["required_role"],
                      "approval_level_current": next_pending["level"], "budget_check": budget_check,
                      "updated_at": now_iso()},
             "$push": {"timeline": timeline_entry(
                 "approved_level", f"Disetujui tingkat {pending['level']} ({pending.get('label','')})",
                 actor["name"], f"Lanjut ke {next_pending.get('label', next_pending['required_role'])}")}},
            aktor=actor)
        if not updated:
            raise HTTPException(status_code=409, detail="PO baru saja disetujui/berubah oleh pihak lain. Muat ulang.")
        await catat_tingkat("purchase_orders", updated, pending, next_pending, actor)
        try:
            from services.notification_service import (notify_po_awaiting_approval,
                                                       resolve_action)
            # Padamkan dulu permintaan tingkat sebelumnya, baru terbitkan permintaan
            # tingkat berikutnya — supaya lonceng tidak menampilkan dua permintaan
            # untuk PO yang sama.
            await resolve_action("po_approve", po_id,
                                 outcome=f"disetujui tingkat {pending['level']}",
                                 actor=actor["name"])
            await notify_po_awaiting_approval(updated)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[approve_purchase_order] efek samping gagal diabaikan: %s", exc)  # KN-C10
        await audit(actor["name"], "po_approved_level", "purchase_order", po_id,
                    {"po_number": po.get("po_number"), "level": pending["level"],
                     "next_role": next_pending["required_role"]})
        return safe_doc(updated)

    # Semua tingkat selesai → PO disetujui penuh.
    updated = await pintu_status.ambil("purchase_orders",
        _cas,
        {"$unset": {"isi_berlaku": "", "perubahan_ditolak": ""},
         "$set": {"status": "partial" if _ada_diterima(po) else "pending", "approval_status": "approved", "approval_chain": chain,
                  "approval_level_current": 0, "budget_check": budget_check,
                  "approved_by": actor["name"], "approved_at": now_iso(), "updated_at": now_iso()},
         "$push": {"timeline": timeline_entry(
             "approved", f"Disetujui penuh ({len(chain)} tingkat)", actor["name"],
             " · ".join(budget_check.get("warnings") or ["tingkat akhir"])[:400])}},   # S2 — dulu "oleh role admin"
        aktor=actor
    )
    if not updated:
        raise HTTPException(status_code=409, detail="PO baru saja disetujui/berubah oleh pihak lain. Muat ulang.")
    # Buat inbound task setelah PO disetujui penuh
    await _create_inbound_tasks_for_po(updated)
    if _ada_diterima(updated):
        updated = await _settle_after_revision(po_id)   # S2 — amandemen sesudah penerimaan: status & tagihan terkini
    await kedatangan_berubah(updated)   # G5-B — pesanan yang menunggu barangnya langsung terikat ke PO ini
    from services.po_susun import sesudah_berubah
    await sesudah_berubah(updated)   # PP-07 — harganya baru sah sekarang
    from services import po_variance_task_service as _pvt
    await _pvt.close_amendment_tasks(po_id, actor["name"])  # G3 V3-PO-03 — baru selesai SESUDAH approval
    try:
        from services.notification_service import resolve_action
        await resolve_action("po_approve", po_id, outcome="disetujui penuh",
                             actor=actor["name"])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[approve_purchase_order] efek samping gagal diabaikan: %s", exc)  # KN-C10
    await audit(actor["name"], "po_approved", "purchase_order", po_id,
                {"po_number": po.get("po_number"), "total_amount": po.get("total_amount"),
                 "levels": len(chain)})
    return safe_doc(updated)


@router.post("/purchase-orders/{po_id}/reject")
async def reject_purchase_order(po_id: str, request: Request) -> Dict[str, Any]:
    """Fase 3 — tolak PO yang menunggu persetujuan (wewenang dari Aturan Persetujuan). Akibatnya di `services/po_penolakan.py`:
    perubahan yang ditolak mengembalikan PO ke isi yang terakhir disetujui."""
    actor = await current_user(request)
    po = safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}))
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    # PK-47 (PR-15) — penjaga penugasan PT seperti setuju.
    await guard_doc(request, "purchase_orders", po, strict=False, not_found="Purchase Order tidak ditemukan")
    if po.get("status") != "waiting_approval":
        raise HTTPException(status_code=409, detail=f"{po.get('po_number')} {po_status_label(po.get('status'))}, tidak sedang menunggu persetujuan.")
    await _assert_po_policy(po, actor, "reject")   # KP-T4 (PR-05) — izin `purchase_order.reject` + Aturan Persetujuan
    body = await baca_json(request) or {}
    reason = (body or {}).get("reason", "")
    await _assert_fresh_decision(po, request, body)
    from services import po_penolakan
    updated = await po_penolakan.tolak(po, actor, reason)
    await audit(actor["name"], "po_rejected", "purchase_order", po_id,
                {"po_number": po.get("po_number"), "reason": reason, "hasil": updated["hasil_penolakan"], "status": updated["status"]})
    try:
        from services.notification_service import resolve_action
        await resolve_action("po_approve", po_id, outcome="ditolak", actor=actor["name"])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[reject_purchase_order] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return updated


@router.post("/purchase-orders/{po_id}/lanjutkan-ditolak")
async def continue_rejected_purchase_order(po_id: str, request: Request) -> Dict[str, Any]:
    """G1-H — PO yang ditolak padahal barangnya sudah diterima: kembali ke isi yang terakhir disetujui, atau ditutup sebatas yang
    sudah diterima bila belum pernah disetujui atau sisanya sudah dibeli lewat dokumen lain."""
    actor = await require_permission(request, "purchase_order", "update")
    po = safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}))
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    await guard_doc(request, "purchase_orders", po, strict=False, not_found="Purchase Order tidak ditemukan")
    from services import po_penolakan
    updated = await po_penolakan.lanjutkan(po, actor)
    await audit(actor["name"], "po_rejected_continued", "purchase_order", po_id,
                {"po_number": po.get("po_number"), "hasil": updated["hasil_penolakan"], "status": updated["status"]})
    return updated


@router.get("/purchase-orders/{po_id}/order-references/{file_id}")
async def get_order_reference(po_id: str, file_id: str, request: Request):
    """G1-A — foto dari pesanan khusus yang ikut ke PO ini (berkas yang sama dengan di pesanannya)."""
    await require_permission(request, "purchase_order", "view")
    ctx = await entity_ctx(request)
    doc = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    await pastikan_akses(doc, "purchase_orders", ctx)
    from services.special_order_brief import jawab_foto
    return await jawab_foto(doc, file_id)


@router.get("/purchase-orders/{po_id}")
async def get_purchase_order(po_id: str, request: Request) -> Dict[str, Any]:
    """Get purchase order detail."""
    actor = await require_permission(request, "purchase_order", "view")
    ctx = await entity_ctx(request)
    po = safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}))
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    await pastikan_akses(po, "purchase_orders", ctx)
    from services.supplier_item_service import attach_line_aliases   # dualisme nama/warna KN ↔ supplier
    await attach_line_aliases(po.get("items") or [], po.get("supplier_id", ""))
    await _attach_peringatan(po, actor)   # KODE R-9

    # P2 — Blanket PO: lampirkan drawdown (called/remaining + daftar call-off).
    if po.get("po_type") == "blanket":
        draw = await blanket_po_service.recompute_blanket_drawdown(po, persist=True)
        for k in ("contract_items", "value_called", "value_remaining", "contract_status",
                  "call_offs", "call_off_count"):
            po[k] = draw[k]
        await blanket_po_service.tandai_ragu([po])
        return po

    # Get related inbound tasks
    tasks = await db.wms_tasks.find({"po_id": po_id}, {"_id": 0}).to_list(100)
    po["inbound_tasks"] = tasks
    # Depth 1C — ringkasan keuangan + retur terkait
    po["financials"] = _po_financials(po)
    rets = await db.purchase_returns.find({"po_id": po_id}, {"_id": 0}).sort("created_at", -1).to_list(50)
    from services.retur_tanpa_harga import untuk_layar
    po["returns"] = await untuk_layar(rets)
    from services.po_amendment_service import alasan_pemasok_terkunci
    po["pemasok_terkunci"] = await alasan_pemasok_terkunci(po)   # PP-07 — kalimat yang sama dengan penolakan revisinya
    po["papan"] = (await _po_board.baris_papan([po])).get(po_id)   # G7-L2 — tahap pengerjaan di jendela rincian
    return po


