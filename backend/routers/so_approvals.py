"""F5 — Unified Approval router untuk Sales Order.

Aksi approval terpusat (KEPUTUSAN OWNER §2.4): special_price + over-credit + nilai
disatukan ke SSOT `sales_orders.pending_approvals[]` + 1 inbox "Pusat Persetujuan".

Endpoint:
  POST /sales-orders/{id}/request-special-price     — sales ajukan harga khusus per item
  POST /sales-orders/{id}/request-credit-approval    — minta approval kredit (over-limit)
  POST /sales-orders/{id}/approvals/{aid}/decide      — approver putuskan (approve|reject)
  POST /sales-orders/{id}/approvals/{aid}/evidence    — unggah bukti (multipart)
  POST /sales-orders/{id}/lot-approval                — catat persetujuan toko atas lot berbeda (G1-D)
  GET  /approvals/queue                                — inbox approver (flat lintas SO)

Koleksi detail tetap dipakai: price_approvals (pra_), credit_overrides (cro_).
Kontrak respons: list = ARRAY langsung; detail = objek langsung (tanpa envelope).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request, UploadFile, File
from fastapi.responses import Response

from db import db
from dependencies import require_permission, require_any_permission, audit
from core_utils import new_id, now_iso, safe_doc, strip_cost_fields, DEFAULT_ENTITY_ID
from entity_scope import entity_ctx, resolve_scope_ids
from services import owner_scope   # G1-E — PT + cakupan pemilik satu pintu
from schemas import SoSpecialPriceRequest, SoCreditApprovalRequest, SoApprovalDecision, LotApprovalIn
from services import baris_pesanan, masa_tahan, pintu_status, so_approvals, storage_service as storage
from services.config_service import compute_order_pricing
from services.doc_events import catat_tingkat
from services.pesanan_tuntas import kunci_pesanan
from services.tax_config_service import potret_dokumen
from services.so_status import stage_fields
# Reuse transisi + commit roll dari source service (tak ada import balik → aman).
from services.sales_order_helpers import so_transition as _transition
from services.roll_service import set_order_rolls_status

router = APIRouter(prefix="/api")

OPEN_STATES = {"reserved", "waiting_approval", "waiting_stock", "draft"}


# ─── Helpers ─────────────────────────────────────────────────────────────────

async def _load_so(order_id: str, ctx) -> Dict[str, Any]:
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    await owner_scope.pagari(order, "sales_orders", ctx, ubah=True)   # G1-E — PT + pemilik pesanan
    return order


def _find_entry(order: Dict[str, Any], approval_id: str) -> Optional[Dict[str, Any]]:
    for p in (order.get("pending_approvals") or []):
        if p.get("id") == approval_id:
            return p
    return None


async def _persist_pending(order_id: str, pa: List[Dict[str, Any]], kunci: str,
                           ikut: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Simpan pending_approvals + sinkronkan approval_required/role + stage. `ikut` = field yang tersimpan di tulisan yang sama.
    G2-C — daftarnya ditulis utuh, jadi hanya oleh pemegang kunci pesanan ini (`kunci` = token `atomic_claim`); tanpa itu putusan
    orang lain bisa tertimpa isi lama."""
    from services import atomic_claim as _saga
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    batas = await masa_tahan.ubahan(order, {**order, "pending_approvals": pa})   # PP-28 (C32) — mulai atau selesai menunggu keputusan
    order["pending_approvals"] = pa
    afields = so_approvals.approval_fields(order, require_validation=False)
    sset = {"pending_approvals": pa, "updated_at": now_iso(), **afields, **batas, **(ikut or {})}
    sset.update(stage_fields(order))
    updated = await pintu_status.ambil("sales_orders", {"id": order_id, f"{_saga.LOCK}.token": kunci}, {"$set": sset})
    if not updated:
        await _saga.tolak_kalah("sales_orders", order_id)
    return safe_doc(updated)


async def _recompute_so_totals(order: Dict[str, Any], actor: Optional[Dict[str, Any]] = None,
                               ikut: Optional[Dict[str, Any]] = None, kunci: str = "") -> None:
    """F5 — recompute pricing SO setelah harga item berubah (INVARIAN-SAFE). `ikut` = field yang tersimpan di tulisan yang sama.
    `kunci` (G2-C) = token pegangan pemanggil; pegangannya sudah lepas → tidak ada yang ditulis, 409.

    G2-fix (tinjauan akhir uang M-2) — nilai pesanan berubah → jadwal tagihan & kode bayar disegarkan (`on_order_changed`,
    kait aman), seperti amandemen/override: nominal kode tersimpan dan pemberitahuan "kirim ulang instruksi" ikut.
    G6-B — lewat turunan yang sama dengan koreksi pesanan (`_sesudah_ubah`): status bayar, batas kredit, dan tahan bayar juga."""
    from services import so_override_service as _ubah
    from services.customer_service import _order_grand_total
    lama = await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0}) or order
    pricing = await compute_order_pricing(
        order.get("items", []), order.get("entity_id"),
        order.get("order_discount_percent", 0) or 0,
        snapshot=potret_dokumen(order))   # TX-T1 — aturan pajak saat pesanan dibuat (pesanan tanpa PPN: bukan PKP)
    res = await pintu_status.tulis("sales_orders", {"id": order["id"], **({"saga_lock.token": kunci} if kunci else {})}, {"$set": {
        "items": pricing["items"], "total_amount": pricing["total_amount"],
        "items_discount_total": pricing["items_discount_total"],
        "order_discount_amount": pricing["order_discount_amount"],
        "discount_total": pricing["discount_total"], "net_subtotal": pricing["net_subtotal"],
        "dpp": pricing["dpp"], "dpp_nilai_lain": pricing.get("dpp_nilai_lain", False),
        "effective_rate": pricing.get("effective_rate", pricing["ppn_rate"]),
        "ppn_amount": pricing["ppn_amount"],
        "grand_total": pricing["grand_total"], "approval_amount": pricing["grand_total"],
        **(ikut or {}), "updated_at": now_iso(),
    }}, aktor=actor)
    if not res.matched_count:
        from services import atomic_claim as _saga
        await _saga.tolak_kalah("sales_orders", order["id"])
    await _ubah._sesudah_ubah(order["id"], _order_grand_total(lama), lama.get("payment_term_code") or "", actor or {})


# ─── Sales: ajukan harga khusus (aksi di DETAIL SO) ──────────────────────────

async def _alloc_sig(order_id: str, item: Dict[str, Any]) -> str:
    """L02 LN-022 — sidik versi alokasi baris: produk + qty + satuan + roll yang benar-benar ter-reserve."""
    pid = item.get("product_id")
    held = await db.inventory_rolls.find(
        {"product_id": pid, "$or": [{"reserved_ref.id": order_id}, {"length_reservations.ref.id": order_id}]},
        {"_id": 0, "id": 1, "parent_roll_id": 1, "cut": 1}).to_list(2000)
    # F-05 — roll anak hasil potong reservasi pesanan ini = alokasi yang sama dengan induknya
    # (potong fisik bukan perubahan alokasi bisnis) → dihitung sebagai id induk.
    held_ids = {r["parent_roll_id"] if isinstance(r.get("cut"), dict) and r["cut"].get("reservation_id")
                and r.get("parent_roll_id") else r["id"] for r in held}
    rolls = sorted(held_ids | {str(r.get("roll_id")) for r in (item.get("roll_lines") or []) if r.get("roll_id")})
    return f"{pid}|{round(float(item.get('quantity') or 0), 4)}|{item.get('unit') or ''}|{','.join(rolls)}"


def _line_index(items: List[Dict[str, Any]], product_id: str, od_item_id: str = "",
                index_hint: Optional[int] = None, line_id: str = "") -> Optional[int]:
    """UAT 24 Okt (P2.2) — baris SO yang dituju: item Pesanan Khusus (`special_order_item_id`) bila ada — dua item OD
    ber-SKU sama tidak lagi tertukar — selain itu `baris_pesanan.cari` (id baris, petunjuk indeks, baru produk pertama)."""
    if od_item_id:
        return next((i for i, it in enumerate(items) if it.get("special_order_item_id") == od_item_id
                     and (not product_id or it.get("product_id") == product_id)), None)
    return baris_pesanan.cari(items, product_id, line_id, index_hint)


async def _special_price_target(order_id: str, items: List[Dict[str, Any]], entry: Dict[str, Any]) -> int:
    """Baris yang dituju approval harga — dicari lewat produk (bukan posisi array) + versi alokasi."""
    idx = _line_index(items, entry.get("product_id"), entry.get("special_order_item_id") or "", entry.get("item_index"),
                      entry.get("line_id") or "")
    if idx is None:
        raise HTTPException(status_code=409, detail="Produk pengajuan harga sudah tidak ada di pesanan — tolak lalu ajukan ulang.")
    if entry.get("alloc_sig") and entry["alloc_sig"] != await _alloc_sig(order_id, items[idx]):
        raise HTTPException(status_code=409, detail=(
            "Alokasi roll/qty baris ini berubah sejak harga diajukan — Admin Sales perlu mengajukan ulang "
            "harga khusus untuk versi alokasi terbaru."))
    return idx

@router.post("/sales-orders/{order_id}/request-special-price")
async def request_special_price(order_id: str, payload: SoSpecialPriceRequest, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "update")
    ctx = await entity_ctx(request)
    order = await _load_so(order_id, ctx)
    if order.get("status") not in OPEN_STATES:
        raise HTTPException(status_code=409, detail={
            "code": "SO_LOCKED",
            "message": "Harga khusus hanya bisa diajukan sebelum pesanan disetujui (tahap Dipesan)."})
    if not (payload.reason or "").strip():
        raise HTTPException(status_code=400, detail="Alasan WAJIB diisi untuk pengajuan harga khusus.")
    items = order.get("items", [])
    idx = payload.item_index
    sid = (payload.special_order_item_id or "").strip()
    if sid:
        idx = _line_index(items, payload.product_id or "", sid)
    elif idx is None and payload.product_id:
        if baris_pesanan.kembar(order, payload.product_id):   # P2-C — jangan menebak barisnya
            raise HTTPException(status_code=400, detail="Barang ini ada di beberapa baris pesanan. Pilih dulu barisnya.")
        idx = _line_index(items, payload.product_id)
    if idx is None or idx < 0 or idx >= len(items):
        raise HTTPException(status_code=400, detail="Item tidak ditemukan pada pesanan.")
    item = items[idx]
    normal_price = float(item.get("price", 0) or 0)
    from services.harga_pesanan import harga_khusus
    req_price = harga_khusus(payload.requested_price)
    # UAT 24 Okt (P2.2, P2-K3) — nego baris pesanan khusus: lantai = harga kontrak supplier.
    from services import od_pricing_service as odp
    try:
        await odp.assert_nego_allowed(order, item, req_price, actor)
    except odp.NegoError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    pra_id = new_id("pra")
    pra = {
        "id": pra_id, "customer_id": order.get("customer_id"), "customer_name": order.get("customer_name"),
        "product_id": item.get("product_id"), "product_name": item.get("product_name"),
        "normal_price": normal_price, "requested_price": req_price,
        "min_quantity": float(payload.min_quantity or 0), "valid_until": "",
        "reason": payload.reason.strip(), "entity_id": order.get("entity_id", DEFAULT_ENTITY_ID),
        "status": "pending", "scope": "order", "so_id": order_id, "so_item_index": idx,  # P16d — lingkup pesanan
        "special_order_item_id": item.get("special_order_item_id", ""),
        "attachments": [], "requested_by": actor["name"], "requested_by_name": actor["name"], "requested_by_id": actor["id"],
        "created_at": now_iso(), "updated_at": now_iso(),
    }
    await db.price_approvals.insert_one(dict(pra))
    try:
        result = await attach_order_price(order_id, pra, actor)
    except HTTPException:
        await db.price_approvals.delete_one({"id": pra_id})
        raise
    await audit(actor["name"], "so_special_price_requested", "sales_order", order_id,
                {"product": item.get("product_name"), "normal": normal_price, "requested": req_price})
    return result


async def attach_order_price(order_id: str, pra: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """L02 LN-022 — SATU pintu: pengajuan harga lingkup pesanan (dari detail SO maupun form
    bukti /price-approvals) menjadi entri approval SO dengan versi alokasi; pengajuan pending
    lama untuk produk yang sama digantikan — begitu juga penolakan sebelumnya (F-09), supaya
    nego ulang tidak mengunci pesanan selamanya."""
    async with kunci_pesanan(order_id, "pengajuan harga khusus"):   # G6-B — dicatat atas harga dan diskon yang sedang berlaku
        return await _catat_pengajuan_harga(order_id, pra, actor)


async def _catat_pengajuan_harga(order_id: str, pra: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import atomic_claim as _saga
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan untuk harga khusus tidak ditemukan.")
    if order.get("status") not in OPEN_STATES:
        raise HTTPException(status_code=409, detail={
            "code": "SO_LOCKED",
            "message": "Harga khusus hanya bisa diajukan sebelum pesanan disetujui (tahap Dipesan)."})
    pid = pra.get("product_id")
    sid = pra.get("special_order_item_id") or ""
    _idx = _line_index(order.get("items", []), pid, sid, pra.get("so_item_index"))
    item = order["items"][_idx] if _idx is not None else None
    if not item:
        raise HTTPException(status_code=400, detail="Produk pengajuan tidak ada di pesanan ini.")
    claimed = await _saga.claim("sales_orders", order_id, "so_special_price_request", actor=actor.get("name", ""),
                                detail="Pesanan sedang diproses pengguna lain. Coba lagi.")
    kunci = claimed[_saga.LOCK]["token"]
    try:
        order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
        ikat = baris_pesanan.tanda(order["items"], order["items"][_idx])   # P2-C — barang yang sama di beberapa baris: sebut barisnya
        nama = item.get("product_name")
        if ikat:
            nama = f"{nama} (baris {_idx + 1}, {float(item.get('quantity') or 0):g} {item.get('unit') or ''})".replace(" )", ")")
        entry = so_approvals.make_approval(
            "special_price", required_role="manager", reason=(pra.get("reason") or "").strip(),
            requested_by=actor.get("name", ""), requested_by_id=actor.get("id", ""), ref_id=pra["id"],
            product_id=pid, product_name=nama, **ikat,
            normal_price=float(item.get("price", 0) or 0), requested_price=float(pra.get("requested_price") or 0),
            alloc_sig=await _alloc_sig(order_id, item), item_index=_idx,
            special_order_item_id=item.get("special_order_item_id", ""))
        entry["evidence"] = [a for a in (pra.get("attachments") or []) if not a.get("is_deleted")]
        entry.update(discount_percent=float(item.get("discount_percent") or 0),   # G6-B — dibaca `harga_sudah_berubah`
                     order_discount_percent=float(order.get("order_discount_percent") or 0))
        pa = list(order.get("pending_approvals") or [])
        stale = [p for p in pa if p.get("type") == "special_price" and p.get("status") == "pending"
                 and so_approvals._resubmit_key(p) == so_approvals._resubmit_key(entry)]
        for p in stale:
            p.update({"status": "superseded", "superseded_by": entry["id"], "decided_at": now_iso()})
        if stale:
            await db.price_approvals.update_many(
                {"id": {"$in": [p.get("ref_id") for p in stale]}, "status": "pending"},
                {"$set": {"status": "superseded", "superseded_by": pra["id"], "updated_at": now_iso()}})
        so_approvals.supersede_rejected(pa, entry)   # dokumen price_approvals tetap 'rejected' (riwayat)
        result = await _persist_pending(order_id, pa + [entry], kunci)
    finally:
        await _saga.release("sales_orders", order_id, kunci)
    return result


# ─── Sales: minta approval kredit (over-limit) ───────────────────────────────

@router.post("/sales-orders/{order_id}/request-credit-approval")
async def request_credit_approval(order_id: str, payload: SoCreditApprovalRequest, request: Request) -> Dict[str, Any]:
    """CR-T3 — pembungkus: izin kredit lingkup PESANAN lewat layanan yang sama (`credit_override_service.create`); entri
    persetujuan `kredit` tetap ditulis. Izin `credit_override.create` (dulu `order.update`)."""
    actor = await require_permission(request, "credit_override", "create",
                                     detail="Anda belum punya akses untuk mengajukan izin kredit. Minta Admin menambahkan "
                                            "akses 'Pengawasan Tim Sales & Kredit'.")
    ctx = await entity_ctx(request)
    order = await _load_so(order_id, ctx)
    if order.get("status") not in OPEN_STATES:
        raise HTTPException(status_code=409, detail={
            "code": "SO_LOCKED", "message": "Persetujuan kredit hanya relevan sebelum pesanan disetujui."})
    pa = list(order.get("pending_approvals") or [])
    # Cegah duplikat: bila sudah ada entri kredit pending → kembalikan apa adanya.
    if any(p.get("type") == "kredit" and p.get("status") == "pending" for p in pa):
        raise HTTPException(status_code=409, detail="Sudah ada permintaan approval kredit yang menunggu.")
    from services.customer_service import _order_grand_total
    amount = float(_order_grand_total(order) or 0)
    customer = safe_doc(await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0})) or \
        {"id": order.get("customer_id"), "name": order.get("customer_name", "")}
    # INV-ATOMIC-01 — klaim SO SESUDAH validasi, sebelum credit_overrides lahir; dua permintaan
    # bersamaan tidak boleh sama-sama lolos cek "belum ada entri kredit pending".
    from services import atomic_claim as _saga
    from services import credit_override_service as _cos
    kunci = (await _saga.claim_terbaca("sales_orders", order, "so_request_credit_approval", actor=actor["name"]))[_saga.LOCK]["token"]
    try:
        izin = await _cos.create(customer, order.get("entity_id", DEFAULT_ENTITY_ID), scope="pesanan", amount=amount,
                                 reason_code=(payload.reason_code or "").strip() or "cr_lain",
                                 note=(payload.reason or "").strip() or "Permintaan izin kredit untuk pesanan ini.",
                                 actor=actor, order=order)
    except Exception:
        await _saga.release("sales_orders", order_id, kunci)
        raise
    cro_id = izin["id"]
    await db.credit_overrides.update_one({"id": cro_id}, {"$set": {"has_so_entry": True}})
    entry = so_approvals.make_approval(
        "kredit", required_role="manager", reason=(payload.reason or "").strip() or "Over-limit kredit.",
        requested_by=actor["name"], requested_by_id=actor["id"], ref_id=cro_id, amount=amount)
    # F-09 — pengajuan ulang menggantikan penolakan kredit sebelumnya (credit_overrides lama tetap 'rejected').
    replaced = so_approvals.supersede_rejected(pa, entry)
    await _persist_pending(order_id, pa + [entry], kunci)
    # CR-T3 — tanda "Tahan kredit" hanya dari gerbang kredit (dulu permintaan ACC menyetel `credit_hold: true`).
    await _saga.release("sales_orders", order_id, kunci)
    await audit(actor["name"], "so_credit_approval_requested", "sales_order", order_id,
                {"amount": amount, "replaces": [p["id"] for p in replaced]})
    return safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))


# ─── Approver: keputusan atas 1 entri (approve | reject) ─────────────────────

#: KP-T4 — tipe entri `pending_approvals` → jenis dokumen Aturan Persetujuan (`approval_kinds.py`).
SO_ENTRY_KIND = {"kredit": "sales_order.kredit", "special_price": "sales_order.harga_khusus",
                 "makloon": "sales_order.makloon", "pembayaran_sampel": "sales_order.bayar_sampel"}


async def so_entry_kind(order: Dict[str, Any], entry: Dict[str, Any]) -> tuple:
    """(jenis kebijakan, nominal) untuk satu entri. Entri `nilai` = persetujuan nilai bila nilai pesanan memang menuntut
    persetujuan menurut Aturan Persetujuan; selain itu entri penanda validasi admin (`sales_order.validasi`).
    G6-B — nilai pesanan yang naik lewat koreksi sesudah diajukan ikut dinilai: jenjangnya menurut nilai yang berlaku."""
    from services import approval_policy_service as _aps
    amount = float(entry.get("amount") or order.get("approval_amount") or order.get("grand_total") or 0)
    if entry.get("type") in ("nilai", "kredit", "makloon"):
        amount = max(amount, float(order.get("grand_total") or 0))
    kind = SO_ENTRY_KIND.get(entry.get("type") or "")
    if not kind:
        nilai = await _aps.required_levels("sales_order.nilai", order.get("entity_id"), amount)
        kind = "sales_order.nilai" if nilai else "sales_order.validasi"
    return kind, amount


@router.post("/sales-orders/{order_id}/lot-approval")
async def record_lot_approval(order_id: str, payload: LotApprovalIn, request: Request) -> Dict[str, Any]:
    """G1-D (keputusan pemilik 7) — toko "wajib satu lot" setuju sisa pesanannya dari lot berbeda. Yang memutuskan toko;
    pengguna yang masuk MENCATATNYA (nama orang toko wajib), lalu sisanya langsung dicoba dicadangkan dari stok."""
    actor = await require_permission(request, "order", "update")
    await owner_scope.ambil_dokumen(request, "sales_orders", order_id, aktor=actor, ubah=True, pt_aktif=True,
                                    tidak_ada="Order tidak ditemukan")   # PT yang sedang aktif + pemilik pesanan
    from services import alokasi_pesanan as ap, backorder_service
    penyetuju = ap.periksa_penyetuju(payload.model_dump())
    hasil = await backorder_service.setujui_lot(order_id, payload.product_id, penyetuju, actor, payload.lots)
    return {**hasil, "order": strip_cost_fields(await _load_so(order_id, await entity_ctx(request)), actor.get("role"))}


@router.post("/sales-orders/{order_id}/approvals/{approval_id}/decide")
async def decide_approval(order_id: str, approval_id: str, payload: SoApprovalDecision, request: Request) -> Dict[str, Any]:
    # RBAC — keputusan approval butuh order.approve (sales TIDAK punya → 403).
    actor = await require_permission(request, "order", "approve")
    ctx = await entity_ctx(request)
    await _load_so(order_id, ctx)
    # G6-B — dinilai dan ditulis atas isi pesanan terbaru: koreksi atau uang masuk yang sedang berjalan ditunggu dulu.
    async with kunci_pesanan(order_id, "putusan persetujuan"):
        return await _putuskan(await _load_so(order_id, ctx), approval_id, payload, actor)


async def putuskan_izin_kredit(izin: Dict[str, Any], decision: str, reason: str, actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """G2-C — Meja Kredit: izin yang tercatat di gerbang persetujuan pesanannya diputus DI SANA (kunci, entri, dan kenaikan
    pesanan yang sama dengan tombol di pesanan), jadi izin dan pesanannya tidak bisa berbeda putusan. Wewenangnya wewenang Meja
    Kredit (`credit_override.approve`, Aturan Persetujuan izin kredit, kontrol dua orang), sama dengan pintu bayar sample.
    None = tidak ada entri yang harus ikut (izin per pelanggan, atau menolak izin yang pesanannya sudah tutup)."""
    order_id = izin.get("order_id") or ""
    if not order_id:
        return None
    async with kunci_pesanan(order_id, "putusan izin kredit"):
        order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})) or {}
        entry = next((p for p in order.get("pending_approvals") or [] if p.get("type") == "kredit" and p.get("ref_id") == izin["id"]), None)
        if not entry:
            return None
        if decision == "reject" and (so_approvals.closed_order_message(order) or entry.get("status") not in ("pending", "approved", "rejected")):
            return None
        await _putuskan(order, entry["id"], SoApprovalDecision(decision=decision, notes=reason or ""), actor, meja_kredit=True)
    return await db.credit_overrides.find_one({"id": izin["id"]}, {"_id": 0})


async def _izin_seiring(entry: Dict[str, Any], new_status: str) -> Optional[Dict[str, Any]]:
    """Izin kredit milik `entry`. Sudah diputus sendiri lebih dulu (data lama, atau servernya mati di antara keduanya) → pesanan
    hanya bisa mengikuti putusan itu; yang berlawanan 409."""
    from services import credit_override_service as _cos
    izin = await db.credit_overrides.find_one({"id": entry.get("ref_id") or ""}, {"_id": 0})
    if not izin or izin.get("status") == "pending":
        return izin
    berlaku = izin.get("status") == "approved" and not _cos.kedaluwarsa(izin)
    if berlaku != (new_status == "approved"):
        oleh = f" oleh {izin['decided_by']}" if izin.get("decided_by") else ""
        raise HTTPException(status_code=409, detail=(
            f"Izin kredit pesanan ini sudah disetujui{oleh}. Tekan Setujui supaya pesanannya ikut disetujui." if berlaku else
            f"Izin kredit pesanan ini sudah {'lewat masa berlakunya' if izin.get('status') == 'approved' else 'ditolak' + oleh}. Tekan "
            "Tolak supaya pesanannya ikut ditolak; sales bisa mengajukan izin lagi."))
    return izin


async def _putuskan(order: Dict[str, Any], approval_id: str, payload: SoApprovalDecision, actor: Dict[str, Any],
                    meja_kredit: bool = False) -> Dict[str, Any]:
    order_id = order["id"]
    # Fase 4 · R8 — SO mati (batal/kedaluwarsa/selesai): entri basi tidak boleh diputus (dulu "Setujui" pada SO
    # kedaluwarsa menulis keputusan & harga ke pesanan yang sudah tutup).
    dead = so_approvals.closed_order_message(order)
    if dead:
        raise HTTPException(status_code=409, detail={"code": "SO_CLOSED", "message": dead,
                                                     "order_status": order.get("status")})
    decision = (payload.decision or "").strip().lower()
    if decision not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="decision harus 'approve' atau 'reject'.")
    pa = list(order.get("pending_approvals") or [])
    entry = next((p for p in pa if p.get("id") == approval_id), None)
    if not entry:
        raise HTTPException(status_code=404, detail="Entri approval tidak ditemukan.")
    if entry.get("status") != "pending":
        putusan = {"approved": "disetujui", "rejected": "ditolak"}.get(entry.get("status"), "ditutup")
        raise HTTPException(status_code=409, detail=(
            f"Permintaan ini sudah {putusan}{' oleh ' + entry['decided_by'] if entry.get('decided_by') else ''}, jadi putusan Anda tidak "
            "disimpan. Muat ulang layar untuk melihat hasilnya."))
    # KP-T4 — siapa yang boleh memutus entri ini dibaca dari Aturan Persetujuan (sub-jenis per tipe entri), bukan dari
    # peringkat peran `required_role` yang tersimpan.
    from services import approval_policy_service as _aps
    kind, amount = await so_entry_kind(order, entry)
    if not meja_kredit:   # izin kredit dari Meja Kredit dinilai menurut aturan izin kredit (`cos.periksa_wewenang`)
        await _aps.assert_can_decide(kind, order.get("entity_id"), amount, actor,
                                     action="approve" if decision == "approve" else "reject")
    new_status = "approved" if decision == "approve" else "rejected"
    if entry.get("type") == "kredit":
        # G2-C — aturan izin kredit (jenjang dan kontrol dua orang) berlaku di pintu mana pun izinnya diputus.
        from services import credit_override_service as _cos
        izin = await _izin_seiring(entry, new_status)
        if izin and izin.get("status") == "pending":
            await _cos.periksa_wewenang({**izin, "amount": max(amount, float(izin.get("amount") or 0))}, decision, actor)
    if entry.get("type") == "special_price":
        if new_status == "approved" and entry.get("requested_price") is not None:   # G1-I — permintaan lama < 1 sen
            from services.harga_pesanan import harga_khusus
            harga_khusus(entry["requested_price"])
        # KF-T6 — pengaju ≠ pemutus dari `kontrol.harga_khusus.*` (satu pembantu, 403).
        from services import dual_control
        pra_doc = await db.price_approvals.find_one({"id": entry.get("ref_id")}, {"_id": 0}) or {}
        await dual_control.tolak_bila_pelaku_sama(
            "harga_khusus", {**pra_doc, "entity_id": order.get("entity_id", "")}, actor, order.get("entity_id", ""),
            pengaju=[entry.get("requested_by_id") or pra_doc.get("requested_by_id") or "",
                     pra_doc.get("requested_by") or ""],
            tindakan="approve" if decision == "approve" else "reject")   # G1-A (09-CC-04)
    if entry.get("type") not in ("kredit", "special_price"):   # PP-14 (PG-027) — persetujuan nilai: aturan yang sama dengan tombol Setujui di pesanan
        from services import dual_control
        await dual_control.tolak_bila_pelaku_sama(
            "nilai_pesanan", order, actor, order.get("entity_id", ""), nominal=float(order.get("grand_total") or 0),
            pengaju=[order.get("created_by_id"), order.get("created_by")], tindakan="approve" if decision == "approve" else "reject")
    # T-01 Opsi B (INV-ATOMIC-01) — klaim SO atas entri approval INI: dua penyetuju yang
    # menekan bersamaan tidak boleh sama-sama menulis harga/kredit + memutuskan entri.
    from services import atomic_claim as _saga
    kunci = (await _saga.claim_terbaca(
        "sales_orders", order, f"so_approval_decide:{approval_id}",
        precondition={"pending_approvals": {"$elemMatch": {"id": approval_id, "status": "pending"}}},
        actor=actor["name"], detail="Permintaan ini baru saja diputus orang lain. Muat ulang layar."))[_saga.LOCK]["token"]
    try:
        return await _apply_decision(order_id, order, pa, entry, approval_id, new_status, payload, actor, kunci)
    finally:
        await _saga.release("sales_orders", order_id, kunci)


async def _periksa_harga_khusus(order: Dict[str, Any], idx: int, harga: float, entry: Dict[str, Any]) -> None:
    """G6-B — harga khusus yang disetujui mengubah nilai pesanan, jadi syaratnya sama dengan koreksi pesanan. Tidak lagi
    memenuhi → ditolak sebelum apa pun ditulis; pengajuannya tetap menunggu supaya bisa ditolak dengan alasan."""
    from services import harga_pesanan, payment_code_service
    from services.permintaan_perubahan_service import _faktur
    item = order["items"][idx]
    diskon = order.get("order_discount_percent") or 0
    sebab = ""
    if order.get("status") not in OPEN_STATES:
        sebab = "Pesanan ini sudah disetujui. Tolak pengajuan ini, lalu ubah harganya lewat permintaan perubahan pesanan."
    elif so_approvals.harga_sudah_berubah(entry, item, order):
        sebab = (f"Harga atau diskon {item.get('product_name') or 'barang ini'} sudah dikoreksi sesudah harga khusus ini diajukan. "
                 "Tolak pengajuan ini; sales bisa mengajukan lagi bila masih perlu.")
    elif await _faktur(order["id"]):
        sebab = ("Pesanan ini sudah punya Faktur Pajak. Tolak pengajuan ini, lalu ubah harganya lewat permintaan perubahan pesanan "
                 "supaya notanya ikut terbit.")
    else:
        baru = [{**it, "price": harga} if i == idx else it for i, it in enumerate(order["items"])]
        sebab = await payment_code_service.alasan_kunci_ubah(order) or \
            harga_pesanan.alasan_harga_akhir_nol(order["items"], diskon, baru, diskon)
    if sebab:
        raise HTTPException(status_code=409, detail=sebab)


async def _apply_decision(order_id, order, pa, entry, approval_id, new_status, payload, actor, kunci) -> Dict[str, Any]:
    target_idx = None
    semula = {**order, "pending_approvals": [dict(p) for p in order.get("pending_approvals") or []]}
    if entry.get("type") == "special_price" and new_status == "approved":
        target_idx = await _special_price_target(order_id, order.get("items", []), entry)
        await _periksa_harga_khusus(order, target_idx, float(entry.get("requested_price") or
                                                             order["items"][target_idx].get("price") or 0), entry)
    entry.update({"status": new_status, "decided_by": actor["name"], "decided_by_id": actor["id"],
                  "decided_at": now_iso(), "decision_notes": (payload.notes or "").strip()})
    atype = entry.get("type")
    ikut = so_approvals.isian_bayar_sampel(order, entry) if atype == "pembayaran_sampel" and new_status == "approved" else None

    # Efek samping per tipe (mirror ke dokumen detail).
    if atype == "special_price":
        await db.price_approvals.update_one({"id": entry.get("ref_id")}, {"$set": {
            "status": new_status, "decided_by": actor["name"], "decided_by_id": actor["id"],
            "approved_by": actor["id"], "approved_by_name": actor["name"],
            "decision_notes": (payload.notes or "").strip(), "decided_at": now_iso(), "updated_at": now_iso()}})
        if new_status == "approved":
            items = order.get("items", [])
            idx = target_idx
            old_price = float(items[idx].get("price") or 0)
            items[idx]["price"] = float(entry.get("requested_price") or items[idx].get("price"))
            items[idx]["special_price_id"] = entry.get("ref_id")
            items[idx]["price_source"] = "special_approval"
            order["items"] = items
            from services import so_override_service as _ubah
            from services.customer_service import _order_grand_total, _order_paid
            # G6-B — harga, nilai pesanan, dan putusannya tersimpan dalam satu tulisan
            ikut = {"pending_approvals": pa,
                    **so_approvals.approval_fields({**order, "pending_approvals": pa}, require_validation=False),
                    **await masa_tahan.ubahan(semula, {**order, "pending_approvals": pa})}
            if _ubah._uang_masuk(order):   # baris uang muka jadwal tagihan ikut nilai baru, seperti koreksi pesanan
                ikut["dp_ikut_nilai"] = True
            await _recompute_so_totals(order, actor, ikut, kunci)
            from services import ar_receipt_service as _ars   # P1-F — kelebihan uang mukanya menjadi titipan pelanggan
            await _ars.kelebihan_harga_turun_ke_titipan(order_id, actor, {"id": entry["id"], "reason_label": "harga khusus disetujui"})
            segar = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or order
            await _ubah.kabari_kelebihan(segar, _order_paid(segar) - _order_grand_total(segar), entry["id"])
            # UAT 24 Okt (P2.3) — baris pesanan khusus: harga nego ACC turun ke rincian harga OD & SKU eksklusif.
            from services import od_pricing_service as odp
            await odp.apply_nego(order, idx, entry, actor, old_price)
    elif atype == "kredit":
        # CR-T3 — keputusan izin kredit lewat layanan yang sama (masa berlaku, sisa, pesanan yang ditahan diperiksa ulang).
        # Wewenang sudah dinilai di `_putuskan`.
        ref = entry.get("ref_id")
        izin = await _izin_seiring(entry, new_status)
        if izin and izin.get("status") == "pending":
            from services import credit_override_service as _cos
            _kind, nilai = await so_entry_kind(order, entry)   # G6-B — nominal izin = nilai yang dinilai jenjangnya
            if new_status == "approved" and nilai > float(izin.get("amount") or 0):
                entry["amount"] = nilai
            else:
                nilai = None
            await _cos.decide(ref, "approve" if new_status == "approved" else "reject", (payload.notes or "").strip(),
                              actor, periksa=False, amount=nilai)
        elif izin:   # diputus lebih dulu: yang tercatat di pesanan tetap pemutus sebenarnya
            entry.update(decided_by=izin.get("decided_by") or actor["name"], decided_by_id=izin.get("decided_by_id") or actor["id"])
        if new_status == "approved":
            ikut = {"credit_override_id": ref or ""}

    result = await _persist_pending(order_id, pa, kunci, ikut)
    berikut = next((p for p in pa if p.get("status") == "pending"), None)
    if new_status == "approved" and berikut:   # G2-D — tingkat yang belum terakhir ikut tercatat di Riwayat
        label = so_approvals.TYPE_LABELS
        await catat_tingkat("sales_orders", result,
                            {"level": sum(p.get("status") == "approved" for p in pa), "label": label.get(atype, atype)},
                            {"label": label.get(berikut.get("type"), berikut.get("type"))}, actor)
    # F5 — bila SEMUA approved → SO otomatis naik ke Approved + commit roll.
    if new_status == "approved" and so_approvals.all_approved(result):
        if result.get("status") in ("reserved", "waiting_approval", "waiting_stock"):
            result = await _transition(order_id, ["reserved", "waiting_approval", "waiting_stock"],
                                       "approved", actor["name"], "order_approved", {"approved_by": actor["name"]})
            await set_order_rolls_status(order_id, "committed")
            # LB-T2 — wajib bayar dulu (CBD/DP): tahan sebelum gudang + kode bayar sejak disetujui (B1).
            from services import pay_hold_service as _phs
            await _phs.start(result, actor)
    await audit(actor["name"], f"so_approval_{new_status}", "sales_order", order_id,
                {"type": atype, "approval_id": approval_id, "notes": (payload.notes or "").strip()})
    if new_status == "approved":
        # UAT 24 Okt (P2.3) — SO pesanan khusus yang barangnya belum ada tidak dilepas (`menunggu_produksi`); yang barangnya sudah
        # datang dan hanya menunggu keputusan ini langsung turun (PP-28).
        # Trial 22 Okt (E8) — pesanan yang sudah diperiksa Admin Sales dilepas ke gudang otomatis sesudah ACC terakhir.
        # Dipanggil SESUDAH klaim keputusan dilepas pemanggil? Tidak — klaim milik entri approval ini; konfirmasi
        # memakai CAS status sendiri, jadi aman dijalankan di sini.
        from services import so_release_service as _rel
        await _rel.auto_release(order_id, actor)
    return safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))


# ─── Unggah bukti untuk 1 entri approval ─────────────────────────────────────

@router.post("/sales-orders/{order_id}/approvals/{approval_id}/evidence")
async def upload_evidence(order_id: str, approval_id: str, request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "update")
    ctx = await entity_ctx(request)
    order = await _load_so(order_id, ctx)
    entry = _find_entry(order, approval_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Entri approval tidak ditemukan.")
    data = await file.read()
    try:
        content_type = storage.validate_upload(file.filename, file.content_type, len(data), data[:16])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    path = storage.build_path(f"so_approvals/{order_id}/{approval_id}", storage.ext_of(file.filename))
    from services.return_attachment_service import simpan_berkas
    res = await simpan_berkas(path, data, content_type)
    att = {
        "id": new_id("att"), "storage_path": res.get("path", path), "original_filename": file.filename,
        "content_type": content_type, "size": res.get("size", len(data)),
        "uploaded_by": actor["name"], "uploaded_at": now_iso(), "is_deleted": False,
    }
    # G6-B — daftar persetujuan dibaca lagi sesudah berkas tersimpan: putusan atau koreksi yang masuk di antaranya tidak tertimpa
    from services import atomic_claim as _saga
    async with kunci_pesanan(order_id, "lampiran persetujuan"):
        kunci = (await _saga.claim_tunggu("sales_orders", order_id, "so_approval_evidence", actor=actor["name"]))[_saga.LOCK]["token"]
        try:
            pa = list((await _load_so(order_id, ctx)).get("pending_approvals") or [])
            for p in pa:
                if p.get("id") == approval_id:
                    p["evidence"] = (p.get("evidence") or []) + [att]
                    # mirror ke dokumen detail bila ada
                    if p.get("ref_id"):
                        coll = db.price_approvals if p.get("type") == "special_price" else db.credit_overrides
                        await coll.update_one({"id": p["ref_id"]}, {"$push": {"attachments": att}, "$set": {"updated_at": now_iso()}})
                    break
            await _persist_pending(order_id, pa, kunci)
        finally:
            await _saga.release("sales_orders", order_id, kunci)
    await audit(actor["name"], "so_approval_evidence_added", "sales_order", order_id,
                {"approval_id": approval_id, "file": file.filename})
    return att


# ─── Unduh bukti (inline) ─────────────────────────────────────────────────────
# UAT 24 Okt (P17.2) — token lewat query `?auth=` DIHAPUS (terekam di riwayat peramban & log server); layar memuat
# bukti sebagai blob lewat axios (header sesi + badan usaha).

@router.get("/sales-orders/{order_id}/approvals/{approval_id}/evidence/{att_id}/download")
async def download_evidence(order_id: str, approval_id: str, att_id: str, request: Request):
    await require_permission(request, "order", "view")
    ctx = await entity_ctx(request)
    order = await _load_so(order_id, ctx)
    entry = _find_entry(order, approval_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Entri approval tidak ditemukan.")
    att = next((a for a in (entry.get("evidence") or []) if a.get("id") == att_id and not a.get("is_deleted")), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan.")
    from services.return_attachment_service import isi_berkas
    content, ctype = await isi_berkas(att["storage_path"])
    return Response(
        content=content, media_type=att.get("content_type", ctype),
        headers={"Content-Disposition": f'inline; filename="{att.get("original_filename", "file")}"', **storage.TANPA_SIMPAN},
    )


# ─── Ringkasan SELURUH antrean keputusan (satu pintu yang jujur) ─────────────

@router.get("/approvals/backlog")
async def approvals_backlog(request: Request, entity_id: str = None,
                            oldest: int = 0) -> Dict[str, Any]:
    """Berapa yang menunggu keputusan — LINTAS SEMUA jenis, dari satu sumber.

    KENAPA ADA (terukur 2026-08-15): layar "Pusat Persetujuan" menghitung antreannya
    di BROWSER dari 7 permintaan terpisah, sementara KPI beranda memakai sumber lain
    lagi. Hasilnya tiga angka berbeda untuk satu pertanyaan yang sama — dan yang di
    beranda bahkan selalu 0. Endpoint ini memberi angka yang SAMA dengan KPI beranda
    (`services/approval_backlog_service.py`), termasuk antrean yang layar ini sendiri
    tidak menampilkan (PR, spesifikasi/sample, pesanan khusus → tab "Persetujuan
    Saya"; transaksi antar-PT di atas ambang → layar Antar Entitas). Dengan begitu
    Pusat Persetujuan berhenti mengaku "tidak ada apa-apa" untuk pekerjaan yang
    sebenarnya menumpuk di tab sebelah.

    Izin: MEMBACA antrean ≠ MEMUTUSKAN (`approval.view` cukup — Admin Sales yang
    tugasnya mengejar persetujuan nyangkut ikut boleh melihat).
    """
    actor = await require_any_permission(request, [("order", "approve"), ("approval", "view")])
    ctx = await entity_ctx(request)
    from services import approval_backlog_service as abl
    from services.data_scope import sekali_hitung
    # Mode "Semua Entitas" → tanpa saringan (angka gabungan, sama dengan KPI beranda).
    # Selain itu: hanya badan usaha yang memang ditugaskan ke pengguna ini.
    ids = resolve_scope_ids(ctx, entity_id)
    if getattr(ctx, "view_all", False) and not entity_id:
        scope = None
    else:
        scope = ids[0] if len(ids) == 1 else {"$in": ids}
    # `?oldest=N` → sekalian bawa N dokumen yang PALING LAMA menunggu (umur tunggu),
    # supaya layar bisa menyebut "PO-00010 — menunggu 12 hari", bukan cuma angka.
    n = max(0, min(int(oldest or 0), 25))
    with sekali_hitung():   # G1-E — cakupan pemilik peran bercakupan terbatas, sekali baca untuk semua antrean
        return await abl.backlog(scope, with_oldest=bool(n), oldest_limit=n or 5, actor=actor)


@router.get("/approvals/queue-board/{key}")
async def approvals_queue_board(key: str, request: Request, entity_id: str = None,
                                limit: int = 200) -> Dict[str, Any]:
    """Isi LENGKAP satu antrean papan — dipakai pop-up "Lihat semua" (2026-06).

    Papan beranda hanya membawa cuplikan (`limit` kecil + `truncated`); dulu sisanya
    hanya bisa dilihat dengan pindah ke layar penuh. Endpoint ini mengembalikan
    antrean yang SAMA (definisi tunggal `approval_backlog_service.queue_detail`,
    INV-HOME-01) dengan batas besar, lengkap dengan `action` per baris sesuai izin
    peran — jadi keputusan tetap bisa diambil dari dalam pop-up.
    """
    from dependencies import current_user, permission_matrix
    await require_any_permission(request, [("order", "approve"), ("approval", "view")])
    actor = await current_user(request)
    ctx = await entity_ctx(request)
    from services import approval_backlog_service as abl
    ids = resolve_scope_ids(ctx, entity_id)
    if getattr(ctx, "view_all", False) and not entity_id:
        scope = None
    else:
        scope = ids[0] if len(ids) == 1 else {"$in": ids}
    matrix = await permission_matrix()
    allowed = matrix.get(actor.get("role")) or {}
    n = max(1, min(int(limit or 200), 500))
    return await abl.queue_detail(key, scope, limit=n, allowed=allowed, actor=actor)


# ─── Inbox approver: antrian persetujuan (flat lintas SO, entity-scoped) ──────

@router.get("/approvals/queue")
async def approvals_queue(request: Request, type: str = None, entity_id: str = None) -> List[Dict[str, Any]]:
    # BACAAN antrean ≠ MEMUTUSKAN. Dulu hanya `order.approve` yang boleh membaca,
    # sehingga Admin Sales — yang tugasnya justru MENGEJAR persetujuan yang nyangkut —
    # membuka "Pusat Persetujuan" dan mendapat 403 (menu ada, isinya dinding).
    # Keputusan pemilik E8.1b memberi peran itu `approval: ["view"]`; di sini izin itu
    # akhirnya berlaku. Tombol keputusan tetap dijaga endpoint approve/reject.
    await require_any_permission(request, [("order", "approve"), ("approval", "view")])
    ctx = await entity_ctx(request)
    # Fase 4 · R8 — SO mati tidak menunggu siapa pun (sama dengan antrean `sales_order` & KPI beranda).
    query = await owner_scope.saring_daftar("sales_orders", {"pending_approvals.status": "pending",
                                                             "status": {"$nin": list(so_approvals.dead_statuses())}},
                                            ctx, entity_id)   # G1-E — PT + pemilik, sama dengan papannya
    orders = await db.sales_orders.find(query, {"_id": 0}).sort("created_at", -1).to_list(None)
    out: List[Dict[str, Any]] = []
    for o in orders:
        for p in (o.get("pending_approvals") or []):
            if p.get("status") != "pending":
                continue
            if type and p.get("type") != type:
                continue
            out.append({
                **{k: p.get(k) for k in ("id", "type", "required_role", "reason", "requested_by",
                                          "requested_at", "amount", "product_name", "normal_price",
                                          "requested_price", "item_index", "ref_id")},
                "type_label": so_approvals.TYPE_LABELS.get(p.get("type"), p.get("type")),
                "evidence": [a for a in (p.get("evidence") or []) if not a.get("is_deleted")],
                "order_id": o.get("id"), "order_number": o.get("number"),
                "customer_name": o.get("customer_name"), "entity_id": o.get("entity_id"),
                "grand_total": o.get("grand_total"), "order_status": o.get("status"),
                "stage": o.get("stage"),
            })
    return out
