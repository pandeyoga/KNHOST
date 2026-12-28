"""Purchase Orders router (extra): Blanket/Contract PO, payables summary, pay/close/cancel.

Dipisah dari `routers/purchase_orders.py` agar file router di bawah batas guardrail.
Register SEBELUM `purchase_orders` di server.py agar GET /purchase-orders/blanket
tetap match sebelum GET /purchase-orders/{po_id}. Helper inti (_po_financials,
_create_po_core, AP_LIABILITY_STATUSES) di-reuse dari router utama.
"""
from typing import Any, Dict, List
from fastapi import APIRouter, HTTPException, Request
from db import db
from services import pintu_status
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from dependencies import require_any_permission, require_permission, audit
from core_utils import now_iso, safe_doc, timeline_entry
from entity_scope import entity_ctx, resolve_list_scope, resolve_requested_entity
from pagination import halaman_baris, is_paged
from services import niat
from services.atomic_claim import LOCK, kunci_baru, tolak_kalah
from services import owner_scope   # G1-E — satu pengambil dokumen lewat id (PT + pemilik)
from schemas import POPaymentCreate, POCloseRequest, BlanketPOCreate, CallOffCreate, BlanketCloseRequest, BlanketPriceConfirm
from services import blanket_po_service
from services.alokasi_pesanan import kedatangan_berubah
from services.book_date import umur_hari
from services.grir_service import po_status_label
from routers.purchase_orders import _po_financials, _create_po_core, AP_LIABILITY_STATUSES

router = APIRouter(prefix="/api")


@router.post("/purchase-orders/blanket")
async def create_blanket_po(payload: BlanketPOCreate, request: Request) -> Dict[str, Any]:
    """P2 — buat kontrak Blanket/Contract PO (1.c qty per item + plafon nilai). Tanpa inbound task."""
    actor = await require_permission(request, "purchase_order", "create")
    payload.entity_id = resolve_requested_entity(await entity_ctx(request), payload.entity_id)
    blanket = await blanket_po_service.create_blanket(payload, actor)
    await audit(actor["name"], "blanket_po_created", "purchase_order", blanket["id"], {
        "po_number": blanket["po_number"], "supplier": blanket.get("supplier_name"),
        "items": len(blanket.get("contract_items", [])), "value_cap": blanket.get("contract_value_cap")})
    return blanket


@router.get("/purchase-orders/blanket")
async def list_blanket_pos(request: Request, entity_id: str = None, status: str = "", harga_ragu: bool = False) -> Any:
    """P2 — daftar Blanket PO + drawdown ringkas (called/remaining/status). `harga_ragu` = hanya kontrak yang harganya perlu dipastikan."""
    await require_permission(request, "purchase_order", "view")
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("purchase_orders", {}, ctx, entity_id)
    rows = await blanket_po_service.list_blankets(scope=scope)
    ragu = [b for b in rows if b["harga_ragu"] and (b.get("contract_status") or "active") == "active"]
    rows = ragu if harga_ragu else rows
    if is_paged(request):   # status kontrak dihitung layanan (masa berlaku & sisa), jadi disaring sesudahnya
        return {**halaman_baris(request, rows, status=status, status_dari=lambda b: b.get("contract_status") or "active",
                                cari=lambda b: [b.get("po_number"), b.get("supplier_name"), b.get("warehouse_name")]), "harga_ragu": len(ragu)}
    return rows


@router.get("/purchase-orders/supplier-tax")
async def supplier_tax(request: Request, supplier_id: str = "", entity_id: str = "") -> Dict[str, Any]:
    """PP-07 — PPN PO ke pemasok ini selama belum dipilih orang ({tax_mode, note}), sama dengan yang dipakai saat PO disimpan."""
    await require_any_permission(request, [("purchase_order", "create"), ("purchase_order", "update"), ("purchase_order", "create_bahan")])
    from services.supplier_service import pajak_pemasok
    pt = resolve_requested_entity(await entity_ctx(request), entity_id)
    p = await pajak_pemasok(supplier_id, "" if pt == "all" else pt)
    return {"tax_mode": p["tax_mode"], "note": p["note"]}


@router.get("/purchase-orders/{po_id}/price-without-ppn")
async def po_price_without_ppn(po_id: str, request: Request) -> Dict[str, Any]:
    """PP-07 — harga PO ini sebelum dan sesudah dijadikan tanpa PPN, dari hitungan yang dipakai saat revisinya disimpan."""
    await require_permission(request, "purchase_order", "update")
    po = await owner_scope.ambil_dokumen(request, "purchase_orders", po_id, tidak_ada="PO tidak ditemukan")
    from services.po_amendment_service import harga_tanpa_ppn
    return {"items": await harga_tanpa_ppn(po)}


@router.post("/purchase-orders/{blanket_id}/call-off")
async def create_call_off(blanket_id: str, payload: CallOffCreate, request: Request) -> Dict[str, Any]:
    """P2 — call-off (release) terhadap Blanket PO → PO anak normal (2.a).

    4.b over-call (qty/nilai > sisa) DIIZINKAN tapi memaksa approval. 3.b override harga
    wajib alasan. 5.a kontrak kadaluarsa/habis → ditolak (di prepare_call_off).
    """
    actor = await require_permission(request, "purchase_order", "create")
    await owner_scope.ambil_dokumen(request, "purchase_orders", blanket_id, tidak_ada="Blanket PO tidak ditemukan")
    from services import po_susun
    kunci, lahir = await po_susun.kiriman_ulang(payload.model_dump())   # sebelum sisanya dibaca: PO pertamanya sudah memakai sisa itu
    if lahir:
        return safe_doc(lahir)
    # PP-07 — sisa dibaca dan PO-nya ditulis di bawah satu kunci kontrak: tarikan kedua yang bersamaan membaca sisa sesudah yang pertama.
    async with blanket_po_service.terkunci([blanket_id], actor.get("name", "")):
        prep = await blanket_po_service.prepare_call_off(blanket_id, payload, actor)
        notes = []
        if prep["has_override"]:
            notes.append(f"override harga: {prep['price_override_reason']}")
        if prep["force_approval"]:
            notes.append("over-call: " + "; ".join(prep["over_items"]))
        po = await _create_po_core(   # gudang dan aturannya diperiksa atas nama PT pemilik kontraknya (dulu selalu PT utama)
            prep["po_payload"], actor, po_type="call_off", parent=prep["blanket"],
            force_approval=prep["force_approval"], force_reason=prep["force_reason"],
            extra_note="; ".join(notes), active_entity_id=prep["blanket"].get("entity_id") or "", kunci_kirim=kunci)
    await audit(actor["name"], "po_call_off_created", "purchase_order", po["id"], {
        "po_number": po.get("po_number"), "blanket_id": blanket_id,
        "blanket_po_number": prep["blanket"].get("po_number"),
        "over_call": prep["force_approval"], "price_override": prep["has_override"]})
    return po


@router.post("/purchase-orders/{blanket_id}/contract-prices")
async def confirm_blanket_prices(blanket_id: str, payload: BlanketPriceConfirm, request: Request) -> Dict[str, Any]:
    """PP-07 — pastikan atau betulkan harga beli di kontrak lama yang sama dengan harga jual. Sebelum itu harganya tidak dipakai PO mana pun."""
    actor = await require_permission(request, "purchase_order", "update")
    await owner_scope.ambil_dokumen(request, "purchase_orders", blanket_id, tidak_ada="Kontrak Pembelian tidak ditemukan")
    result = await blanket_po_service.pastikan_harga(blanket_id, {i.product_id: i.contract_price for i in payload.items}, actor)
    await audit(actor["name"], "blanket_po_price_confirmed", "purchase_order", blanket_id, {"items": len(payload.items), "value_cap": result.get("contract_value_cap")})
    return result


@router.post("/purchase-orders/{blanket_id}/close-contract")
async def close_blanket_contract(blanket_id: str, payload: BlanketCloseRequest, request: Request) -> Dict[str, Any]:
    """P2 — tutup kontrak Blanket secara manual (call-off baru ditolak — 5.a)."""
    actor = await require_permission(request, "purchase_order", "update")
    await owner_scope.ambil_dokumen(request, "purchase_orders", blanket_id, tidak_ada="Blanket PO tidak ditemukan")
    result = await blanket_po_service.close_blanket(blanket_id, payload.reason, actor)
    await audit(actor["name"], "blanket_po_closed", "purchase_order", blanket_id,
                {"reason": payload.reason})
    return result


@router.post("/purchase-orders/{po_id}/pay")
async def pay_purchase_order(po_id: str, payload: POPaymentCreate, request: Request) -> Dict[str, Any]:
    """P0-B (SSOT AP) — Pembayaran PO DINONAKTIFKAN.

    Hutang (AP) & pembayaran ke supplier kini dikelola SATU PINTU melalui
    Vendor Bill (menu "Tagihan Supplier"). Endpoint ini sengaja diblokir agar
    tidak terjadi double-count hutang / kas keluar ganda dengan Vendor Bill.
    """
    await require_permission(request, "purchase_order", "update")
    raise HTTPException(
        status_code=400,
        detail=("Pembayaran langsung di PO dinonaktifkan. Hutang & pembayaran supplier "
                "dikelola via Tagihan Supplier (Vendor Bill). Buat/posting Vendor Bill "
                "untuk PO ini, lalu bayar dari sana."))


async def cancel_open_inbound_tasks(po_id: str, actor_name: str, reason: str) -> int:
    """FIX-3a (B2a FLW-IN-05) — batalkan tugas barang masuk PO yang BELUM memposting barang (daftar-izin tabel transisi):
    roll `receiving` hasil pindai label (sudah bernomor & berlabel) ikut dibatalkan seperti batal GRN (hapus roll,
    cabut tag, lepas klaim nomor roll supplier) — dulu tertinggal yatim selamanya. Mengembalikan jumlah roll dibatalkan."""
    from services import inbound_task_state as _its
    from services.receiving_roll_service import undo_receiving_roll
    cancellable = list(_its.allowed_from("cancel"))
    undone = 0
    async for t in db.wms_tasks.find({"po_id": po_id, "status": {"$in": cancellable}}, {"_id": 0}):
        for r in await db.inventory_rolls.find({"grn_task_id": t["id"], "status": "receiving"}, {"_id": 0}).to_list(None):
            cur = await db.wms_tasks.find_one({"id": t["id"]}, {"_id": 0}) or t
            try:
                await undo_receiving_roll(r, cur)
                undone += 1
            except HTTPException as exc:   # roll sudah dibatalkan proses lain — lanjutkan sisanya
                if exc.status_code != 409:
                    raise
    await pintu_status.tulis_banyak("wms_tasks",
        {"po_id": po_id, "status": {"$in": cancellable}},
        {"$set": {"status": "cancelled", "updated_at": now_iso(), "cancel_reason": reason},
         "$push": {"status_history": _its.history_entry("cancelled", actor_name, "cancel", reason)}},
        aktor=actor_name, catatan=reason)
    return undone


@router.post("/purchase-orders/{po_id}/close")
async def close_purchase_order_short(po_id: str, payload: POCloseRequest, request: Request) -> Dict[str, Any]:
    """Depth 1A — tutup PO yang kurang terima (short-close). Sisa item tak diharapkan lagi."""
    actor = await require_permission(request, "purchase_order", "update")
    po = await owner_scope.ambil_dokumen(request, "purchase_orders", po_id, tidak_ada="Purchase Order tidak ditemukan")
    return await short_close_po(po, actor, payload.reason)


async def short_close_po(po: Dict[str, Any], actor: Dict[str, Any], reason: str, *, syarat: Dict[str, Any] | None = None,
                         isian: Dict[str, Any] | None = None, judul: str = "Ditutup-kurang",
                         kunci: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """`syarat` + `isian` + `judul`: penutupan sebagai akibat keputusan lain (PO ditolak padahal barangnya sudah datang). `kunci`
    (G7-T3) = kunci keputusan itu: ditulis bersama statusnya, dan akibatnya (`akibat_tutup`) dituntaskan pemiliknya."""
    po_id = po["id"]
    if not syarat and po.get("status") not in ("receiving", "partial", "pending"):
        raise HTTPException(status_code=400, detail=f"PO yang sudah {po_status_label(po.get('status'))} tidak bisa ditutup-kurang")
    # KN-E06 — tugas yang sedang dihitung GRN tidak boleh dibatalkan diam-diam (GRN macet di closing).
    held = await db.wms_tasks.find_one({"po_id": po_id, "grn_active_id": {"$nin": [None, ""]},
                                        "status": {"$nin": ["completed", "cancelled"]}},
                                       {"_id": 0, "grn_active_number": 1})
    if held:
        raise HTTPException(status_code=409, detail=(
            f"PO sedang diterima lewat Kedatangan Barang {held.get('grn_active_number') or ''}. "
            "Tutup atau batalkan kedatangan itu dulu."))
    # INV-ATOMIC-01 — CAS: prasyarat status di tulisan induk; task gudang menyusul idempoten ($nin).
    updated = await pintu_status.ambil("purchase_orders",
        {"id": po_id, "status": {"$in": ["receiving", "partial", "pending"]}, LOCK: {"$exists": False}, **(syarat or {})},
        {"$set": {"status": "closed_short", "close_reason": reason, **(isian or {}),
                  LOCK: kunci or kunci_baru("po_tutup_kurang", actor["name"], {"alasan": reason, "pelaku": niat.pelaku(actor)}),
                  "closed_by": actor["name"], "closed_at": now_iso(), "updated_at": now_iso()},
         "$push": {"timeline": timeline_entry(
             "closed_short", judul, actor["name"], reason or "")}},
        aktor=actor, catatan=reason)
    if not updated:
        await tolak_kalah("purchase_orders", po_id)
    if kunci:
        return updated
    await niat.akibat("purchase_orders", updated, _akibat)
    return safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0, LOCK: 0}))


async def lanjutkan_akibat(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `po_tutup_kurang` dan `po_batal`: statusnya sudah tertulis, akibatnya belum semua."""
    return await niat.teruskan("purchase_orders", doc, doc[LOCK]["action"], _akibat)


async def _akibat(po: Dict[str, Any], n: Dict[str, Any]) -> None:
    await (akibat_batal(po, n["pelaku"]) if po[LOCK]["action"] == "po_batal" else akibat_tutup(po, n["pelaku"], n["alasan"]))


async def _audit_sekali(actor: Dict[str, Any], aksi: str, po_id: str, isi: Dict[str, Any]) -> None:
    if not await db.audit_logs.find_one({"action": aksi, "entity_id": po_id}, {"_id": 1}):
        await audit(actor["name"], aksi, "purchase_order", po_id, isi)


async def akibat_tutup(po: Dict[str, Any], actor: Dict[str, Any], reason: str) -> None:
    """Semua yang mengikuti PO ditutup-kurang. Aman diulang (G7-T3)."""
    po_id = po["id"]
    # Batalkan inbound task yang belum selesai — FIX-3a (FLW-IN-05): roll `receiving` dibereskan; tugas yang barangnya
    # SUDAH di karantina (`qc_pending`) TIDAK dibatalkan (keputusan QC tetap berjalan untuk barang yang sudah datang).
    await cancel_open_inbound_tasks(po_id, actor["name"], "PO ditutup-kurang")
    await _audit_sekali(actor, "po_closed_short", po_id, {"po_number": po.get("po_number"), "reason": reason})
    # W2-REQ-06 — tugas selisih yang masih terbuka ikut selesai (keputusan: short-close).
    await db.po_variance_tasks.update_many(
        {"po_id": po_id, "status": "open"},
        {"$set": {"status": "decided", "decision": "short_close", "reason": reason,
                  "decided_by": actor["name"], "decided_at": now_iso()}})
    from services import po_close_settlement_service as _pcs
    from services.vendor_bill_service import sync_po_billing
    po = {**po, **await sync_po_billing(po_id)}
    await _pcs.record_on_close(po, actor["name"])
    # G6-A — yang tidak jadi datang terbuka lagi di PR & pesanan khususnya, dan perkiraan selesainya dihitung ulang.
    from services.pr_sourcing_service import samakan_catatan_pesanan, samakan_realisasi_po
    from services.special_order_perkiraan import segarkan_dokumen
    await samakan_realisasi_po(po_id, actor_name=actor["name"], alasan=reason or "")
    await samakan_catatan_pesanan(po, actor_name=actor["name"], event="ditutup-kurang")
    from services.po_susun import sesudah_berubah
    await sesudah_berubah(po)   # PP-07
    await segarkan_dokumen(po)
    await kedatangan_berubah(po)   # G5-B — yang tidak jadi datang bukan lagi janji ke pesanan yang menunggu


@router.get("/purchase-orders/{po_id}/close-settlement")
async def get_close_settlement(po_id: str, request: Request) -> Dict[str, Any]:
    """L02 LN-023-T02 — rekonsiliasi sisa order / tagihan / kelebihan bayar (terkini + snapshot saat tutup)."""
    await require_permission(request, "purchase_order", "view")
    from entity_scope import resolve_scope_ids
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
    if not po or po.get("entity_id") not in resolve_scope_ids(await entity_ctx(request), "all"):
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    from services import po_close_settlement_service as _pcs
    return {"current": await _pcs.build(po), "at_close": po.get("close_settlement")}


@router.get("/po-variance-tasks")
async def list_po_variance_tasks(request: Request, status: str = "open", po_id: str = "") -> List[Dict[str, Any]]:
    """W2-REQ-06 — tugas keputusan selisih penerimaan PO (MD penanggung jawab)."""
    await require_permission(request, "purchase_order", "view")
    from entity_scope import pt_dokumen, resolve_scope_ids
    from services import po_variance_task_service as pvt
    return await pvt.list_tasks(resolve_scope_ids(await entity_ctx(request), pt_dokumen(None, po_id)), status, po_id)


@router.post("/po-variance-tasks/{task_id}/decide")
async def decide_po_variance_task(task_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "purchase_order", "update")
    from entity_scope import resolve_scope_ids
    from services import po_variance_task_service as pvt
    await _aps.guard_door("po_variance", actor, collection="po_variance_tasks", doc_id=task_id)   # KP-T4

    async def _sc(pid: str, act: Dict[str, Any], why: str) -> Dict[str, Any]:
        po = await db.purchase_orders.find_one({"id": pid}, {"_id": 0})
        return await short_close_po(po, act, why)
    return await pvt.decide(task_id, str(payload.get("decision") or ""), str(payload.get("reason") or ""),
                            actor, resolve_scope_ids(await entity_ctx(request), None), _sc)


@router.get("/purchase-orders/payables/summary")
async def payables_summary(request: Request, entity_id: str = None) -> Dict[str, Any]:
    """Depth 1C — ringkasan hutang (AP) ke supplier + aging per PO. G1-C (SKM-04) — dibayar & sisa per PO = tagihannya
    yang sudah diakui (`vendor_bill_service.hutang_per_po`), sama dengan unduhan Pesanan Pembelian."""
    await require_permission(request, "purchase_order", "view")
    ctx = await entity_ctx(request)
    q: Dict[str, Any] = {"status": {"$in": list(AP_LIABILITY_STATUSES)}}
    q = resolve_list_scope("purchase_orders", q, ctx, entity_id)
    from services.vendor_bill_service import hutang_per_po
    # G5-D — semua PO ikut (dulu 1.000 PO pertama, sisanya hilang dari total hutang); yang dibaca lengkap hanya PO yang
    # tagihannya masih bersisa.
    hutang = await hutang_per_po([p["id"] async for p in db.purchase_orders.find(q, {"_id": 0, "id": 1})])
    bersisa = [i for i, h in hutang.items() if h["outstanding"] > 0.01]
    pos = await db.purchase_orders.find({"id": {"$in": bersisa}}, {"_id": 0}).sort([("created_at", 1), ("id", 1)]).to_list(None)
    by_supplier: Dict[str, Dict[str, Any]] = {}
    aging = {"0-30": 0.0, "31-60": 0.0, "61-90": 0.0, ">90": 0.0}
    total_outstanding = 0.0
    rows = []
    for po in pos:
        fin = {**_po_financials(po), **hutang.get(po["id"], {"amount_paid": 0.0, "outstanding": 0.0})}
        out = fin["outstanding"]
        if out <= 0.01:
            continue
        total_outstanding += out
        # aging dari expected_delivery_date / created_at
        days = umur_hari(po.get("expected_delivery_date") or po.get("created_at"))   # G2-D — hari WIB
        bucket = "0-30" if days <= 30 else "31-60" if days <= 60 else "61-90" if days <= 90 else ">90"
        aging[bucket] += out
        sid = po.get("supplier_id") or po.get("supplier_name") or "—"
        sup = by_supplier.setdefault(sid, {
            "supplier_id": po.get("supplier_id", ""), "supplier_name": po.get("supplier_name", "—"),
            "outstanding": 0.0, "po_count": 0})
        sup["outstanding"] = round(sup["outstanding"] + out, 2)
        sup["po_count"] += 1
        rows.append({
            "po_id": po["id"], "po_number": po.get("po_number"), "supplier_name": po.get("supplier_name"),
            "supplier_id": po.get("supplier_id", ""), "status": po.get("status"),
            "total_amount": fin["total_amount"], "amount_paid": fin["amount_paid"],
            "returned_amount": fin["returned_amount"], "outstanding": out,
            "payment_status": "partial" if fin["amount_paid"] > 0.01 else "unpaid", "days_outstanding": days, "aging_bucket": bucket,
            "expected_delivery_date": po.get("expected_delivery_date", ""),
        })
    rows.sort(key=lambda r: (-r["days_outstanding"], -r["outstanding"]))
    return {
        "total_outstanding": round(total_outstanding, 2),
        "aging": {k: round(v, 2) for k, v in aging.items()},
        "by_supplier": sorted(by_supplier.values(), key=lambda s: -s["outstanding"]),
        "purchase_orders": rows,
    }


@router.post("/purchase-orders/{po_id}/cancel")
async def cancel_purchase_order(po_id: str, request: Request) -> Dict[str, Any]:
    """Cancel a purchase order."""
    actor = await require_permission(request, "purchase_order", "update")

    po = await owner_scope.ambil_dokumen(request, "purchase_orders", po_id, tidak_ada="Purchase Order tidak ditemukan")

    if po["status"] not in ["pending", "receiving", "waiting_approval"]:
        raise HTTPException(status_code=400, detail=f"PO yang sudah {po_status_label(po['status'])} tidak bisa dibatalkan")

    # KN-E06 — tugas yang sedang dihitung GRN tidak boleh dibatalkan diam-diam (GRN macet di closing).
    held = await db.wms_tasks.find_one({"po_id": po_id, "grn_active_id": {"$nin": [None, ""]},
                                        "status": {"$nin": ["completed", "cancelled"]}},
                                       {"_id": 0, "grn_active_number": 1})
    if held:
        raise HTTPException(status_code=409, detail=(
            f"PO sedang diterima lewat Kedatangan Barang {held.get('grn_active_number') or ''}. "
            "Tutup atau batalkan kedatangan itu dulu."))
    # FIX-3a (B2a FLW-IN-05) — barang yang SUDAH diposting (karantina/QC/selesai) tidak dibatalkan diam-diam bersama PO.
    posted = await db.wms_tasks.find_one({"po_id": po_id, "status": {"$in": ["qc_pending", "qc_rejected", "completed"]},
                                          "received_qty": {"$gt": 0}}, {"_id": 0, "id": 1})
    if posted:
        raise HTTPException(status_code=409, detail=(
            "Sebagian barang PO ini sudah diterima ke stok/karantina — PO tidak bisa dibatalkan. "
            "Pakai 'Tutup kurang terima' untuk sisanya, dan retur ke supplier lewat QC untuk barang yang ditolak."))
    # INV-ATOMIC-01 — CAS: prasyarat status di tulisan induk; task gudang menyusul idempoten.
    updated_po = await pintu_status.ambil("purchase_orders",
        {"id": po_id, "status": {"$in": ["pending", "receiving", "waiting_approval"]}, LOCK: {"$exists": False}},
        {"$set": {"status": "cancelled", "cancelled_by": actor["name"],
                  LOCK: kunci_baru("po_batal", actor["name"], {"pelaku": niat.pelaku(actor)}),
                  "cancelled_at": now_iso(), "updated_at": now_iso()},
         "$push": {"timeline": timeline_entry(
             "cancelled", "PO dibatalkan", actor["name"], "")}},
        aktor=actor
    )
    if not updated_po:
        await tolak_kalah("purchase_orders", po_id)
    await niat.akibat("purchase_orders", updated_po, _akibat)
    return safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0, LOCK: 0}))


async def akibat_batal(updated_po: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Semua yang mengikuti PO batal. Aman diulang (G7-T3)."""
    po_id = updated_po["id"]
    _undone = await cancel_open_inbound_tasks(po_id, actor["name"], "PO dibatalkan")
    await _audit_sekali(actor, "po_cancelled", po_id, {"receiving_rolls_cancelled": _undone})
    # Audit UI tahap 2 (G4-12) — PO batal → PR yang direalisasikan ke PO ini kembali bisa dipakai (dulu tetap
    # "Jadi PO" menunjuk PO mati). Idempoten; kegagalan tidak membatalkan pembatalan PO, penyapu mengulangnya.
    from services import pr_sourcing_service as prs
    await prs.release_po_realizations(po_id, actor_name=actor["name"], event="dibatalkan")
    await prs.samakan_catatan_pesanan(updated_po, actor_name=actor["name"], event="dibatalkan")
    from services.special_order_perkiraan import segarkan_dokumen
    await segarkan_dokumen(updated_po)   # G6-A — perkiraan pesanan khususnya dihitung ulang saat itu juga
    await kedatangan_berubah(updated_po)   # G5-B
    from services.po_susun import sesudah_berubah
    await sesudah_berubah(updated_po)   # PP-07 — harga PO batal bukan harga terakhir, dan jatah kontraknya kembali
