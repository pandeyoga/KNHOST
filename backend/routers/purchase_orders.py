"""Purchase Orders router: simplified PO management for inbound receiving."""
import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Request
from db import db
from services import pintu_status
from services import dual_qty_service as _dual  # FASE U — dua satuan (roll + ukuran)
from dependencies import has_permission, require_any_permission, require_permission, audit, current_user
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID, timeline_entry, next_doc_number, rupiah
from entity_scope import assert_entity_access, entity_ctx, guard_doc, pastikan_akses, resolve_list_scope
from pagination import is_paged, get_page_params, merge_query, fetch_page, envelope
from services.cari_dokumen import saring_cari
from schemas import PurchaseOrderCreate, PurchaseOrderAmend
from services.config_service import build_approval_chain, current_pending_level, get_effective_settings, compute_order_pricing
from services.po_amendment_service import amend_po as amend_po_service
from services import blanket_po_service
from services import grade_service          # Fase A · PS-09/D-19
from services import line_scope             # FASE L — pagar & penyaring lini produk
from services import pr_sourcing_service as _pr_sourcing  # P-0 — asal dokumen PO
from services import po_board_service as _po_board       # FASE P — papan PO per lini
from services.badan_permintaan import baca_json
from services.alokasi_pesanan import kedatangan_berubah  # G5-B — ikatan pesanan yang menunggu barang PO
# FASE E/F-1 — katalog barang supplier (nama/kode + satuan supplier) untuk baris PO
from services import supplier_item_service as _sis
from services.grir_service import po_status_label
from services.doc_events import catat_dibuat, catat_tingkat, nama_pelaku
from domain_registry import DomainValidationError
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
    grand = float(po.get("grand_total", 0) or 0)
    base = grand if grand > 0.0 else gross_total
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
    if not await has_permission(actor, "purchase_order", "create"):
        await _assert_material_only(payload, ctx.active_entity_id)
    return await _create_po_core(payload, actor, active_entity_id=ctx.active_entity_id)


async def _assert_material_only(payload: PurchaseOrderCreate, entity_id: str) -> None:
    """MP-T5c (K-77) — pemegang izin "Buat PO bahan" saja: semua baris barang katalog bertahap bahan (pengaturan)."""
    import domain_registry as dr
    from services import config_resolver
    # Tanpa cadangan sendiri: nilai bawaan registri (greige/PFD/PFP) yang berlaku bila PT belum mengatur.
    allowed = [str(x) for x in await config_resolver.value_of("purchasing.material_purchase_stages",
                                                              {"entity_id": entity_id})]
    names = ", ".join(dr.label_of("stage", a) or a for a in allowed) or "-"
    for it in payload.items:
        prod = await db.products.find_one({"id": getattr(it, "product_id", "") or ""}, {"_id": 0, "sku": 1, "stage": 1})
        st = dr.normalize_stage((prod or {}).get("stage"))
        if not prod or st not in allowed:
            raise HTTPException(status_code=403, detail=(
                f"Akses Anda hanya untuk pembelian bahan ({names}). "
                f"{(prod or {}).get('sku') or 'Barang non-katalog'} bertahap {dr.label_of('stage', st) or st or 'tidak tercatat'}."))


@router.get("/purchase-orders/resolve-sourcing")
async def resolve_po_sourcing(request: Request, supplier_id: str = "", product_id: str = "",
                              qty: float = 0.0, unit: str = "",
                              entity_id: str = "") -> Dict[str, Any]:
    """FASE F-2 — pratinjau sumber harga PO manual untuk 1 baris (dipakai POCreateForm).

    Mengembalikan harga usulan + sumbernya (kontrak pembelian / harga terakhir barang
    supplier / master) + jejak `explain[]` + nomor kontrak & SKU supplier, sehingga form
    bisa mengisi harga otomatis dan menampilkan lencana asal harga.

    PR-T3 (S7) — dulu cukup login (harga kontrak/terakhir supplier terbaca siapa pun); kini pembuat/pengubah PO.
    """
    await require_any_permission(request, [("purchase_order", "create"), ("purchase_order", "update")],
                                 detail="Anda belum punya akses untuk mengisi harga PO otomatis. Minta Admin "
                                        "menambahkan akses 'Pembelian & Pengadaan'.")
    if not product_id:
        raise HTTPException(status_code=400, detail="product_id wajib diisi.")
    ctx = await entity_ctx(request)
    eid = entity_id or ctx.active_entity_id or DEFAULT_ENTITY_ID
    if eid == "all":
        eid = ctx.active_entity_id if ctx.active_entity_id not in ("", "all") else DEFAULT_ENTITY_ID
    from services.pr_sourcing_service import resolve_line_sourcing as _resolve_sourcing
    src = await _resolve_sourcing(supplier_id=supplier_id, product_id=product_id,
                                  qty=float(qty or 0), entity_id=eid,
                                  est_price=0.0, unit=unit or "")
    return {
        "price": src.get("price", 0),
        "unit": src.get("unit", "") or unit,
        "source": src.get("source", ""),
        "contract_id": src.get("contract_id", ""),
        "contract_number": src.get("contract_number", ""),
        "supplier_item_id": src.get("supplier_item_id", ""),
        "supplier_sku": src.get("supplier_sku", ""),
        "supplier_item_name": src.get("supplier_item_name", ""),
        "expected_grade": src.get("expected_grade", ""),
        "below_moq": src.get("below_moq", False),
        "explain": src.get("explain", []),
    }



async def _create_po_core(payload: PurchaseOrderCreate, actor: Dict[str, Any], *,
                          po_type: str = "standard", parent: Dict[str, Any] = None,
                          force_approval: bool = False, force_reason: str = "",
                          extra_note: str = "", active_entity_id: str = DEFAULT_ENTITY_ID, periksa_saja: bool = False) -> Dict[str, Any]:
    """Inti pembuatan PO — dipakai PO standar & call-off Blanket PO (2.a).

    `periksa_saja` → semua pemeriksaan sampai tepat sebelum tulisan pertama, lalu berhenti (PO bahan order makloon,
    `services/makloon_po_bahan.periksa`).

    `force_approval`/`force_reason` → paksa approval dari awal (mis. over-call 4.b).
    `parent` = dokumen Blanket PO (untuk linkage call-off). Auto-create inbound task
    bila TIDAK butuh approval (atau nanti setelah /approve).
    """
    # KN-B15 — satu produk hanya boleh muncul di SATU baris PO: tugas penerimaan dibuat
    # per produk dan `items.$.received_qty` mengunci baris pertama, sehingga baris kembar
    # membuat penerimaan & HPP mendarat di baris yang salah. Ditolak di gerbang masuk.
    from services.po_line_guard import duplicate_line_message
    _dup_msg = duplicate_line_message([it.product_id for it in payload.items])
    if _dup_msg:
        raise HTTPException(status_code=400, detail=_dup_msg)
    # Validate warehouse
    # E4.1 — gudang penerimaan PO harus boleh dipakai badan usaha pembeli.
    # UAT 24 Okt (P9) — PO dikirim ke LOKASI: gudang penerimaan diturunkan dari lokasi (atau dari lokasi gudang
    # lama yang dikirim klien), selalu gudang aktif ber-peran Transit/Penerimaan Pusat yang boleh dipakai PT.
    from services import site_receiving_service as srs
    _dest = await srs.resolve_destination(active_entity_id, payload.ship_to_site_id, payload.warehouse_id)
    warehouse = _dest["warehouse"]
    payload.warehouse_id = warehouse["id"]

    # Fase 3 — resolve supplier master (FK) → snapshot. Fallback ke supplier_name manual.
    supplier_id = ""
    supplier_name = (payload.supplier_name or "").strip()
    supplier_contact = payload.supplier_contact
    supplier_npwp = ""
    if payload.supplier_id:
        supplier = safe_doc(await db.suppliers.find_one({"id": payload.supplier_id}, {"_id": 0}))
        if not supplier:
            raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
        # P16b (MASTER-05) — supplier nonaktif tidak boleh menerima PO baru (PO lama tetap jalan).
        if supplier.get("status") == "inactive":
            raise HTTPException(status_code=400, detail=(
                f"Supplier “{supplier.get('name', '')}” sudah dinonaktifkan — PO baru tidak bisa dibuat. "
                "Aktifkan kembali di Master Supplier bila memang masih dipakai."))
        # FASE E-7 (E7.2) — PAGAR "lawan transaksi ternyata PT sendiri". PO biasa ke
        # badan usaha grup melewati dokumen kembar, kontrak internal, faktur pajak
        # internal, DAN eliminasi margin → laba grup jadi kembung. Arahkan ke Antar Entitas.
        # G4-C (VB-1) — + vendor non-produk ditolak (`vendor_kind.assert_pemasok_produk`).
        from services import vendor_kind as _vk
        await _vk.assert_pemasok_produk(supplier, doc_label="Pesanan Pembelian (PO)")
        supplier_id = supplier["id"]
        supplier_name = supplier.get("name", "")
        supplier_npwp = supplier.get("npwp", "")
        if not supplier_contact:
            pic = supplier.get("pic_name", "")
            phone = supplier.get("phone", "")
            supplier_contact = " | ".join([x for x in [pic, phone] if x])
    if not supplier_name:
        raise HTTPException(status_code=400, detail="Supplier wajib dipilih atau diisi")
    if not supplier_id:
        # Nama bebas pun tidak boleh menjadi pintu belakang: kalau nama-nya ternyata
        # badan usaha grup, pagar yang sama berlaku.
        from services import group_partner_service as _grp2
        _ent_match = await _grp2.match_group_entity(name=supplier_name)
        if _ent_match:
            await _grp2.assert_supplier_not_group_entity(
                {"group_entity_id": _ent_match["id"], "partner_kind": "entity"},
                doc_label="Pesanan Pembelian (PO)")
    # FASE G-0 — `purchasing.require_supplier_master` DULU tombol palsu (0 consumer di kode).
    # Sekarang benar-benar mengikat: bila aktif, PO WAJIB memilih supplier dari master
    # (bukan nama bebas) supaya 3-way match, kontrabon, dan riwayat harga tetap rapi.
    if not supplier_id:
        from services.config_resolver import value_of as _cfg_value
        if bool(await _cfg_value("purchasing.require_supplier_master",
                                 {"entity_id": active_entity_id})):
            raise HTTPException(
                status_code=400,
                detail=("PO wajib memilih supplier master (Pengaturan → Pembelian & Tagihan "
                        "Supplier → 'PO wajib memilih supplier master' aktif). Daftarkan "
                        f"'{supplier_name}' di menu Pemasok terlebih dahulu."))
    
    # Validate products and calculate total
    # G3 D4-CAP-01 — hanya produk yang DIPESAN (bukan 1.000 master pertama) → SKU ke-1.001 tidak ditolak
    _pids = list({it.product_id for it in payload.items if it.product_id})
    products = {p["id"]: p for p in await db.products.find({"id": {"$in": _pids}}, {"_id": 0}).to_list(None)}
    # FASE F (PS-12) — jangan membelanjakan uang untuk barang yang spesifikasinya
    # belum sah (konsep/labdip/proofing) atau sudah dihentikan.
    from services import rnd_gate
    from services import special_order_beli as _odb
    _bebas = await _odb.bebas_rilis(list(products.values()))   # G7-T3 — SKU pesanan khusus yang jalurnya diputus beli (sama dengan PR)
    await rnd_gate.assert_orderable(
        [products[it.product_id] for it in payload.items if it.product_id in products and it.product_id not in _bebas],
        where="Purchase Order")
    # P05 DEC-07 — PO supplier untuk barang jadi mengikuti sumber restock artikel.
    from services import restock_source_service as _rss
    try:
        _rroute = await _rss.check_lines([(products.get(it.product_id), "purchase") for it in payload.items],
                                         reason=getattr(payload, "route_reason", "") or "",
                                         entity_id=payload.entity_id or active_entity_id or "", where="PO")
    except _rss.RestockRouteError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    raw_items = []
    _used_contracts: set = set()   # FASE F-2 — kontrak pembelian yang dipakai (untuk mark_used)

    from services.supplier_service import resolve_price
    # Fase 8 (Catch-weight) — siapkan faktor konversi untuk quantity_base (meter-ekuivalen).
    # Fase B (D-06/D-07) — plus aturan konversi GLOBAL + jejak konversi wajib.
    from services.uom_service import load_fixed_factors
    from services import uom_rules_service as uomr
    _uom_factors = await load_fixed_factors()
    _uom_engine = await uomr.load_engine(payload.entity_id or active_entity_id or "")   # KF-T3 — PT PO

    for item_in in payload.items:
        product = products.get(item_in.product_id)
        if not product:
            raise HTTPException(status_code=404, detail=f"Produk {item_in.product_id} tidak ditemukan")

        # FASE F-2 — harga & JEJAK SUMBER dari resolver terpadu (kontrak pembelian →
        # estimasi → harga terakhir barang supplier → price-list → master), sama seperti
        # PO hasil realisasi PR. Dulu PO manual hanya melihat price-list (kontrak diabaikan).
        from services.pr_sourcing_service import resolve_line_sourcing as _resolve_sourcing
        _src = await _resolve_sourcing(
            supplier_id=supplier_id, product_id=item_in.product_id,
            qty=float(item_in.quantity or 0),
            entity_id=payload.entity_id or active_entity_id or "",
            est_price=0.0, unit=item_in.unit or "")
        _price_source = _src.get("source") or ""
        _sourcing_explain = list(_src.get("explain") or [])
        _typed = float(item_in.price or 0)
        if _typed > 0:
            # User mengetik harga → HORMATI sebagai override, tetapi tetap simpan jejak kontrak.
            price = _typed
            _contract_price = float(_src.get("price") or 0)
            if _src.get("source") == "contract" and _contract_price > 0 and abs(price - _contract_price) > 0.005:
                _sourcing_explain.append(
                    f"Harga diisi manual (override) {rupiah(price)} — kontrak "
                    f"{_src.get('contract_number')} menawarkan {rupiah(_contract_price)}.")
                _price_source = "manual_override"
            elif _src.get("source") == "contract" and _contract_price > 0 and abs(price - _contract_price) <= 0.005:
                pass  # persis harga kontrak → biarkan source = contract
            else:
                _sourcing_explain.append(f"Harga diisi manual: {rupiah(price)}")
                _price_source = "manual"
        else:
            # Trial 22 Okt (D3) — harga sumber (kontrak/barang supplier/price-list/master) per satuannya sendiri →
            # dikonversi ke satuan baris PO (dulu Rp/yard dipakai mentah sebagai Rp/meter).
            from services.pr_sourcing_service import price_in_unit as _price_in_unit
            from services import uom_rules_service as _uomr0
            try:
                price = await _price_in_unit(product, float(_src.get("price") or 0),
                                             _src.get("unit") or "", item_in.unit or product.get("base_unit", "meter"),
                                             _sourcing_explain)
            except _uomr0.UomRuleError as exc:
                raise HTTPException(status_code=400, detail=f"Item {product.get('sku', '')}: {exc}") from exc
        if price <= 0:
            price = float(product.get("price", 0) or 0)
            if not _price_source:
                _price_source = "product_master"

        # Fase 8 — qty dalam BASE unit (meter) untuk perencanaan stok (on_order/ATP).
        # Fase B (D-07) — konversi WAJIB berjejak: satuan dokumen → satuan dasar,
        # memakai aturan GLOBAL/produk/formula (tidak pernah diam-diam memakai 1).
        base_unit = product.get("base_unit", "meter")
        order_unit = item_in.unit or base_unit
        _trail = None
        try:
            _trail = await uomr.convert_with_trail(
                product, float(item_in.quantity or 0), order_unit, base_unit,
                engine=_uom_engine, context="purchase_order", line=item_in)
            quantity_base = _trail["base_qty"]
        except uomr.UomRuleError as exc:
            if (order_unit or "").strip().lower() == (base_unit or "meter").strip().lower():
                quantity_base = round(float(item_in.quantity or 0), 2)
            else:
                raise HTTPException(status_code=400,
                                    detail=f"Item {product.get('sku', '')}: {exc}") from exc

        # Fase A · PS-09/D-19 — grade yang diharapkan WAJIB dipilih user (tanpa default).
        # Jalur turunan sistem (call-off kontrak) boleh menurunkan dari master produk.
        try:
            _eg = grade_service.resolve_expected_grade(
                getattr(item_in, "expected_grade", ""), product,
                allow_derive=(po_type == "call_off"))
        except DomainValidationError as exc:
            raise HTTPException(status_code=400,
                                detail=f"Item {product['sku']}: {exc.message}")

        # FASE E/F-1 — katalog barang versi supplier + FASE F-2 — jejak sumber harga.
        # Keduanya dari `_src` (satu lookup) supaya PO manual membawa jejak yang SAMA
        # seperti PO hasil realisasi PR (kontrak/last-price/manual) → terlihat di PODetailPanel.
        _supplier_item_stamp: Dict[str, Any] = {
            "supplier_item_id": _src.get("supplier_item_id", ""),
            "supplier_sku": _src.get("supplier_sku", ""),
            "supplier_item_name": _src.get("supplier_item_name", ""),
            "supplier_uom": _src.get("supplier_uom", ""),
            "supplier_conv_factor": _src.get("supplier_conv_factor", 0),
            "contract_id": _src.get("contract_id", ""),
            "contract_number": _src.get("contract_number", ""),
            "price_source": _price_source,
            "sourcing_explain": _sourcing_explain,
        }
        if _src.get("contract_id"):
            _used_contracts.add(_src["contract_id"])

        raw_items.append({
            "product_id": product["id"],
            "sku": product["sku"],
            "product_name": product["name"],
            # FASE L — snapshot lini kerja MD (siapa yang mengerjakan pembelian ini).
            "line_code": str(product.get("line_code") or "").strip().lower(),
            "expected_grade": _eg["grade"],              # PS-09 — ekspektasi mutu di awal PO
            "expected_grade_source": _eg["source"],
            # FIX-6 — penanda "minta inspeksi" per baris (dibawa ke tugas penerimaan → roll → draf PA inspeksi).
            "inspection_requested": bool(getattr(item_in, "inspection_requested", False)),
            "quantity": item_in.quantity,
            "unit": item_in.unit,
            "base_unit": base_unit,                # Fase 8 — satuan stok produk
            "quantity_base": quantity_base,        # Fase 8 — qty meter-ekuivalen (planning)
            "uom_trail": _trail or {},             # Fase B/D-07 — jejak konversi satuan
            "price": price,
            "discount_percent": float(item_in.discount_percent or 0),  # P0-1 — diskon item supplier
            "received_qty": 0.0,  # Tracking actual received
            # FASE U — dua satuan: `qty_rolls` DIKETIK (memesan = rencana), sedangkan
            # `received_rolls` adalah TURUNAN yang diakumulasi dari penerimaan nyata.
            **(await _dual.stamp(item_in)),
            "received_rolls": None,
            # FASE E/F-1 — katalog barang versi supplier distempel di baris PO agar layar
            # penerimaan bisa (a) menampilkan penamaan supplier dan (b) menerima qty dalam
            # SATUAN SUPPLIER tanpa lookup ulang. Kosong bila belum terdaftar.
            **_supplier_item_stamp,
        })

    entity_id = payload.entity_id or active_entity_id
    # PB-01 — termin: payload → kontrak blanket (call-off) → supplier; jatuh tempo bayar = ETA + net_days.
    from services.supplier_service import resolve_payment_term, payment_due_date, ppn_mode_of, tolak_termin_nonaktif
    _term_code = (payload.payment_term_code or "").strip().upper()
    _term_kontrak = str((parent or {}).get("payment_term_code") or "").upper()
    if _term_code != _term_kontrak:
        await tolak_termin_nonaktif(_term_code, entity_id)
    if not _term_code and parent:
        _term_code = _term_kontrak
    if not _term_code and supplier_id:
        _sup_pt = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "payment_term_code": 1})
        _term_code = str((_sup_pt or {}).get("payment_term_code") or "").upper()
    payment_term = await resolve_payment_term(_term_code, entity_id)
    if _term_code and not payment_term:
        raise HTTPException(status_code=400, detail=f"Termin pembayaran '{_term_code}' tidak ada di master.")
    price_includes_ppn = payload.price_includes_ppn
    if price_includes_ppn is None and parent:
        price_includes_ppn = parent.get("price_includes_ppn")
    # P0-1 — breakdown harga PO: diskon item/order + DPP + PPN (Faktur Pajak Masukan).
    # INVARIAN-SAFE: total_amount tetap GROSS (Σ subtotal), pajak/diskon di field terpisah.
    pricing = await compute_order_pricing(
        raw_items, entity_id, payload.order_discount_percent,
        cfg_section="purchasing", tax_override=payload.tax_mode,
        ppn_mode_override=ppn_mode_of(price_includes_ppn))
    items = pricing["items"]
    total_amount = pricing["total_amount"]
    grand_total = pricing["grand_total"]

    if periksa_saja:
        from services import budget_service
        try:
            await budget_service.enforce_po_budget({"entity_id": entity_id, "net_subtotal": pricing["net_subtotal"], "total_amount": total_amount, "created_at": now_iso(),
                                                    "budget_dimension": payload.budget_dimension, "budget_key": payload.budget_key,
                                                    "expected_delivery_date": payload.expected_delivery_date}, "po_create", actor)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"items": items, "total_amount": total_amount, "supplier_name": supplier_name}

    # Generate PO number (deletion-safe / max-based — P0-A)
    po_number = await next_doc_number("purchase_orders", "po_number", "PO-", entity_id=entity_id)

    # Fase 7.1 — kebutuhan approval BERJENJANG (multi-level) dari approval_rules + extra_levels
    appr = await build_approval_chain("purchase_order", total_amount, entity_id)
    approval_chain = appr["approval_chain"]
    needs_approval = appr["requires_approval"]
    required_role = appr["required_role"]
    approval_reason = "amount_threshold" if needs_approval else ""

    # Depth #3 — guard penyimpangan harga vs price-list supplier → wajib approval.
    from services.supplier_service import assess_price_deviation
    from services.config_service import get_effective_settings
    settings = await get_effective_settings(entity_id)
    threshold = float(settings.get("purchasing", {}).get("price_deviation_approval_percent", 10.0) or 10.0)
    price_deviation = await assess_price_deviation(supplier_id, items, threshold) if supplier_id else \
        {"flagged": False, "threshold_pct": threshold, "max_deviation_pct": 0.0, "items": []}
    if price_deviation["flagged"]:
        if not approval_chain:
            appr = await build_approval_chain("purchase_order", total_amount, entity_id, force_level1_role="manager")
            approval_chain = appr["approval_chain"]
        needs_approval = True
        required_role = approval_chain[0]["required_role"] if approval_chain else "manager"
        approval_reason = "price_deviation" if approval_reason == "" else "amount_threshold+price_deviation"

    # 4.b — call-off over-call (atau pemicu lain) → PAKSA approval dari awal.
    if force_approval:
        if not approval_chain:
            appr = await build_approval_chain("purchase_order", total_amount, entity_id, force_level1_role="manager")
            approval_chain = appr["approval_chain"]
        needs_approval = True
        required_role = approval_chain[0]["required_role"] if approval_chain else "manager"
        approval_reason = force_reason if not approval_reason else f"{approval_reason}+{force_reason}"

    # Depth #3 — riwayat/timeline approval PO.
    # A2 (pelatihan 18 Nov) — nama pembuat = akun yang masuk (bawaan skema `created_by` = "Admin" dulu tercatat di
    # riwayat PO manual walau dibuat Manajer/MD); kiriman layar hanya cadangan.
    actor_name = actor.get("name") or payload.created_by or "Admin"
    _created_label = "Call-off dibuat" if po_type == "call_off" else "PO dibuat"
    _created_detail = f"{len(items)} item · {rupiah(total_amount)}"
    if parent:
        _created_detail += f" · dari kontrak {parent.get('po_number', '')}"
    if extra_note:
        _created_detail += f" · {extra_note}"
    po_timeline = [timeline_entry("created", _created_label, actor_name, _created_detail)]
    if needs_approval:
        dev_note = f"deviasi harga +{price_deviation['max_deviation_pct']}%" if price_deviation["flagged"] else "nilai melebihi batas"
        po_timeline.append(timeline_entry(
            "submitted_for_approval", f"Menunggu persetujuan {required_role}", actor_name, dev_note))

    # Create PO document
    po = {
        "id": new_id("po"),
        "po_number": po_number,
        # P-0 (prasyarat FASE P) — PO manual TIDAK punya PR/SO asal, tetapi field-nya
        # tetap ADA dan kosong. Alasannya bukan kerapian: papan PO harus bisa
        # membedakan "PO ini memang bukan dari pesanan" (sel kosong yang JUJUR) dari
        # "dokumen lama yang belum punya field" — dua hal yang tampak sama di layar.
        # Nama Sales SENGAJA tidak diisi nama pembuat PO: memaksanya akan membuat papan
        # PO berbohong tentang siapa yang menjual.
        **_pr_sourcing.PO_ORIGIN_EMPTY,
        # FASE P — papan PO per lini: field progres tahap ADA sejak PO lahir (kosong).
        **_po_board.PO_BOARD_EMPTY,
        "source": "manual",
        "po_type": po_type,
        "parent_po_id": (parent or {}).get("id", ""),
        "parent_po_number": (parent or {}).get("po_number", ""),
        "call_off_note": extra_note if po_type == "call_off" else "",
        "supplier_id": supplier_id,
        "supplier_name": supplier_name,
        "supplier_contact": supplier_contact,
        "supplier_npwp": supplier_npwp,
        "warehouse_id": payload.warehouse_id,
        "warehouse_name": warehouse["name"],
        "warehouse_city": warehouse.get("city", ""),
        "ship_to_site_id": _dest["site_id"], "ship_to_site_name": _dest["site_name"],
        "items": items,
        # FASE L — turunan baris untuk chip penyaring & papan PO per lini (FASE P).
        "line_codes": sorted({str(it.get("line_code") or "").strip().lower()
                              for it in items if (it.get("line_code") or "").strip()}),
        "total_amount": total_amount,
        # P0-1 — breakdown diskon + PPN (Faktur Pajak Masukan). Invariant-safe.
        "items_discount_total": pricing["items_discount_total"],
        "order_discount_percent": pricing["order_discount_percent"],
        "order_discount_amount": pricing["order_discount_amount"],
        "discount_total": pricing["discount_total"],
        "net_subtotal": pricing["net_subtotal"],
        "dpp": pricing["dpp"],
        "ppn_rate": pricing["ppn_rate"],
        "ppn_mode": pricing["ppn_mode"],
        "is_pkp": pricing["is_pkp"],
        "ppn_amount": pricing["ppn_amount"],
        "tax_snapshot": pricing["tax_snapshot"],   # TX-T1 (D3) — aturan pajak saat PO dibuat
        "grand_total": grand_total,
        "tax_mode": payload.tax_mode or "",
        # PB-01 — termin & jatuh tempo bayar (turun dari kontrak/supplier), harga incl/excl PPN.
        "payment_term_code": payment_term.get("code", ""),
        "payment_term": payment_term,
        "payment_due_date": payment_due_date(payment_term, payload.expected_delivery_date or ""),
        "price_includes_ppn": price_includes_ppn,
        "import_flag": payload.import_flag,   # R0 — override asal barang (None=ikut supplier)
        "entity_id": entity_id,
        "expected_delivery_date": payload.expected_delivery_date,
        "notes": payload.notes,
        # waiting_approval → pending → receiving → completed / partial / cancelled
        "status": "waiting_approval" if needs_approval else "pending",
        "approval_required": needs_approval,
        "required_approval_role": required_role,
        "approval_status": "pending" if needs_approval else "not_required",
        "approval_chain": approval_chain,
        "approval_level_current": (approval_chain[0]["level"] if (needs_approval and approval_chain) else 0),
        "approval_levels_total": len(approval_chain),
        "approval_amount": total_amount,
        "approval_reason": approval_reason,
        "price_deviation": price_deviation,
        "timeline": po_timeline,
        # Depth 1C — pelacakan pembayaran / hutang (AP)
        "amount_paid": 0.0,
        "returned_amount": 0.0,
        "outstanding": round(grand_total, 2),
        "payment_status": "unpaid",
        "payments": [],
        # Phase 7.2 — Amendment / Version History
        "version": 1,
        "amendments": [],
        # R6.3 — Budget Control: tag anggaran PO (default akun Persediaan bila tak di-tag)
        "budget_dimension": (payload.budget_dimension or "").strip(),
        "budget_key": (payload.budget_key or "").strip(),
        "created_by": actor_name,
        "created_by_id": actor.get("id", ""),
        "created_at": now_iso(),
        "updated_at": now_iso()
    }

    # R6.3 — Budget Control: cek anggaran (mode off/warn/block configurable per entitas).
    from services import budget_service
    try:
        budget_check = await budget_service.enforce_po_budget(po, "po_create", actor)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    po["budget_check"] = budget_check
    if budget_check.get("warnings"):
        po["timeline"].append(timeline_entry(
            "budget_warning", "Peringatan anggaran", actor_name, " · ".join(budget_check["warnings"])[:400]))

    async with _odb.ditulis_langsung(po, over_reason=payload.over_reason, supplier_reason=payload.supplier_reason, actor=actor) as _khusus:
        po.update(_khusus)
        await db.purchase_orders.insert_one(po)
        _khusus_warnings = await _odb.tautkan_po(po, payload.supplier_reason, actor)

    # FASE F-2 — tandai kontrak pembelian yang dipakai (usage_count + last_used_at).
    if _used_contracts:
        from services import contract_service as _cs
        for _cid in _used_contracts:
            try:
                await _cs.mark_used(_cid)
            except Exception as exc:  # noqa: BLE001 — best-effort, jangan gagalkan PO
                logger.warning("[_create_po_core] efek samping gagal diabaikan: %s", exc)  # KN-C10
    # Inbound task dibuat hanya bila PO TIDAK butuh approval (atau nanti setelah approve)
    if not needs_approval:
        await _create_inbound_tasks_for_po(po)
        await kedatangan_berubah(po)   # G5-B — pesanan yang menunggu barangnya langsung terikat ke PO ini

    await audit(actor["name"], "po_created", "purchase_order", po["id"], {
        "po_number": po_number,
        "supplier": supplier_name,
        "supplier_id": supplier_id,
        "total_amount": total_amount,
        "approval_required": needs_approval,
        "required_role": required_role,
        "approval_reason": approval_reason,
    })

    # Depth #3 — notifikasi ke role approver bila PO butuh persetujuan.
    if needs_approval:
        from services.notification_service import notify_po_awaiting_approval
        await notify_po_awaiting_approval(po)

    out = safe_doc(po)
    out["warnings"] = _khusus_warnings   # G7-T3 — kalimat yang sama dengan PO dari PR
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
    _po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0, "entity_id": 1})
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
    if result["needs_approval"]:
        from services.notification_service import notify_po_awaiting_approval
        await notify_po_awaiting_approval(updated)
        from services.vendor_bill_service import sync_po_billing
        await sync_po_billing(po_id)   # S2 — ringkasan tagihan mengikuti nilai versi baru
        out = safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}))
        return await _attach_peringatan({**out, "warnings": khusus}, actor)
    await _create_inbound_tasks_for_po(updated)
    out = safe_doc(await _settle_after_revision(po_id))
    await kedatangan_berubah(out)   # G5-B — jumlah atau tanggalnya berubah → ikatan pesanan yang menunggu ikut
    return await _attach_peringatan({**out, "warnings": khusus}, actor)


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
        return float(po.get("grand_total") or po.get("total_amount") or 0)
    except (TypeError, ValueError):
        return 0.0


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
    await _dc.tolak_bila_pelaku_sama("setujui_po", {**po, "number": po.get("po_number")}, actor,
                                     po.get("entity_id", ""), nominal=_po_nominal(po),
                                     pengaju=[po.get("created_by_id")])

    # R6.3 — Budget Control: cek anggaran SEBELUM approval diproses (semua tingkat).
    # Komitmen PO ini sendiri dikecualikan agar tidak dihitung ganda.
    from services import budget_service
    try:
        budget_check = await budget_service.enforce_po_budget(po, "po_approve", actor, exclude_po_id=po_id)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))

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
        return po

    # Get related inbound tasks
    tasks = await db.wms_tasks.find({"po_id": po_id}, {"_id": 0}).to_list(100)
    po["inbound_tasks"] = tasks
    # Depth 1C — ringkasan keuangan + retur terkait
    po["financials"] = _po_financials(po)
    rets = await db.purchase_returns.find({"po_id": po_id}, {"_id": 0}).sort("created_at", -1).to_list(50)
    po["returns"] = rets
    po["papan"] = (await _po_board.baris_papan([po])).get(po_id)   # G7-L2 — tahap pengerjaan di jendela rincian
    return po


