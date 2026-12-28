"""Price Approvals router (Sub-fase 1.7) — Special Price / Approval Harga.

Alur: Sales mengajukan harga khusus (nego) per customer+product → upload bukti
(opsional) → manager/admin approve/reject. Harga yang DISETUJUI & masih berlaku
dapat dipakai saat membuat SO (override harga normal). Invarian akuntansi tetap:
item.subtotal = price × quantity (price = harga khusus yang disetujui).

Koleksi: price_approvals (prefix pra_) — terdaftar L0 di ENTITY_REGISTRY.
Kontrak respons: list = ARRAY langsung, detail = objek langsung (tanpa envelope).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Query
from fastapi.responses import Response
from pymongo import ReturnDocument

from db import db
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from dependencies import has_permission, require_permission, audit
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID, rupiah
from entity_scope import entity_ctx, resolve_list_scope, assert_entity_access
from schemas import PriceApprovalCreate, PriceApprovalDecision, GenericPatch
from services import storage_service as storage
from services.atomic_claim import tolak_kalah
from services import pintu_status
from services.notification_service import create_notification
from services import pemilik_dokumen   # G1-C — cakupan data peran (PR-T4), satu aturan dengan unduhannya
# F1b — bagian BERSAMA alur harga khusus (bentuk dokumen, keberlakuan, efek keputusan)
# dipakai juga oleh Daftar Harga per Pelanggan supaya tidak ada dua definisi.
from services import dual_control   # KF-T6 — kontrol "harus dua orang" (dulu `approval_matrix_service.sod_blocked`)


def _pengaju_harga(doc: Dict[str, Any]) -> List[str]:
    """KF-T6 — pengaju pengajuan harga: `requested_by` menyimpan id akun (field lama), `requested_by_id` bila ada."""
    return [doc.get("requested_by_id") or "", doc.get("requested_by") or ""]
from services import customer_price_service as cps
from services import price_approval_service as pas
from services import price_guard_service as guard
from services.harga_pesanan import harga_khusus   # G1-I — satu pemeriksaan harga khusus (sen, > 0)

router = APIRouter(prefix="/api")

# §3-B KEPUTUSAN PEMILIK 2026-09: bukti chat/penawaran WAJIB sebelum pengajuan masuk antrean.
EVIDENCE_REQUIRED = True


@router.get("/price-approvals/hint")
async def price_hint(request: Request, product_id: str = Query(...), price: float = Query(...),
                     entity_id: str = Query("")) -> Dict[str, Any]:
    """§3-B isyarat untuk sales TANPA membocorkan HPP: % di bawah harga daftar + apakah
    harga itu biasanya langsung berlaku atau perlu persetujuan manajer (penilai yang
    sama dengan yang dipakai saat pengajuan dibuat). Hanya-baca."""
    await require_permission(request, "price_approval", "create")
    product = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not product:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    ctx = await entity_ctx(request)
    eid = entity_id or ctx.active_entity_id or DEFAULT_ENTITY_ID
    verdict = await guard.evaluate(float(price), eid, product)
    list_price = float(product.get("price") or 0)
    gap_pct = round((1 - float(price) / list_price) * 100, 1) if list_price > 0 and price > 0 else 0.0
    needs = bool(verdict.get("below_floor") or verdict.get("needs_approval"))
    # Cek UI UAT v3 (S4) — dulu "penyetuju: admin_sales/…" untuk harga dalam batas, padahal Admin Sales tidak punya
    # price_approval.approve dan entri harga SO butuh peran manager: SEMUA harga khusus diputus Manajer/Admin.
    return {"list_price": list_price, "gap_pct": gap_pct, "needs_manager": needs,
            "verdict": ("di bawah batas harga · diputus Manajer" if needs
                        else "masih dalam batas harga · diputus Manajer"),
            "approver_roles": ["manager", "admin"], "approver_label": "Manajer / Admin"}

EDITABLE_STATUSES = pas.EDITABLE_STATUSES
DECIDABLE_STATUSES = pas.DECIDABLE_STATUSES


# ─── Helpers ─────────────────────────────────────────────────────────────────
# Definisi tanggal / keberlakuan / field turunan hidup di `price_approval_service`
# (SATU sumber). Alias di bawah menjaga pemanggilan lama di berkas ini tetap jalan.
_is_active_approval = pas.is_active
_decorate = pas.decorate


def _norm_until(nilai: Optional[str]) -> str:
    try:
        return pas.norm_until(nilai)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _resolve_entity(payload_entity: str, customer: Dict[str, Any]) -> str:
    eid = (payload_entity or "").strip()
    if eid:
        return eid
    return customer.get("entity_id") or DEFAULT_ENTITY_ID


def _is_active_approval_legacy(r: Dict[str, Any], now: str) -> bool:
    """Dipertahankan hanya sebagai dokumentasi bentuk lama; pemakai memakai alias
    `_is_active_approval` → `price_approval_service.is_active`."""
    return pas.is_active(r, now)


async def get_effective_special_price(
    entity_id: str, customer_id: str, product_id: str,
    quantity: Optional[float] = None, approval_id: str = "",
) -> Optional[Dict[str, Any]]:
    """Cari price_approval DISETUJUI & berlaku untuk (entity, customer, product).
    Dipakai oleh sales_orders saat membuat SO. None bila tidak ada/expired/qty<min."""
    from services.versi_warna import versi_lain   # VP-3 — berlaku untuk warnanya: catatan barangnya sendiri dulu, lalu versi lainnya
    urut = [product_id, *(await versi_lain([product_id])).get(product_id, [])]
    q: Dict[str, Any] = {"customer_id": customer_id, "product_id": {"$in": urut}, "status": "approved"}
    if entity_id:
        q["entity_id"] = entity_id
    if approval_id:
        q["id"] = approval_id
    else:
        # Aturan STANDING saja yang berlaku lintas order via /effective.
        # Harga khusus scope "order" terikat SO tertentu (tak boleh bocor ke order lain).
        q["scope"] = {"$ne": "order"}
        # F1b — pengajuan yang lahir dari Daftar Harga per Pelanggan bukan aturan
        # tersendiri (hanya jejak keputusan record harga langganan) → jangan dihitung
        # dua kali; harga langganannya sudah dipakai resolver customer_price_service.
        q["$or"] = [{"customer_price_id": {"$exists": False}}, {"customer_price_id": ""},
                    {"customer_price_id": None}]
    rows = await db.price_approvals.find(q, {"_id": 0}).sort("decided_at", -1).to_list(None)
    rows.sort(key=lambda r: urut.index(r["product_id"]))
    now = now_iso()
    for r in rows:
        # P16d (COMM-03) — harga khusus lingkup PESANAN hanya milik SO asalnya (harga barisnya
        # sudah ditulis saat disetujui); tidak boleh dipakai ulang SO lain walau id-nya dikirim.
        if (r.get("scope") or "standing") == "order" or (r.get("so_id") or ""):
            continue
        if not _is_active_approval(r, now):
            continue
        if quantity is not None and float(quantity) < float(r.get("min_quantity", 0) or 0):
            continue
        return r
    return None


def _so_bound(doc: Dict[str, Any]) -> bool:
    return (doc.get("scope") or "") == "order" and bool(doc.get("so_id"))


async def _decide_via_so(doc: Dict[str, Any], decision: str, payload: PriceApprovalDecision,
                         request: Request) -> Dict[str, Any]:
    """L02 LN-022 — harga lingkup pesanan diputuskan lewat entri approval SO (versi alokasi,
    klaim atomik, tulis harga baris), bukan jalur samping yang hanya mengubah dokumen ini."""
    from routers.so_approvals import decide_approval
    from schemas import SoApprovalDecision
    so = await db.sales_orders.find_one({"id": doc["so_id"]}, {"_id": 0, "pending_approvals": 1})
    entry = next((p for p in (so or {}).get("pending_approvals") or []
                  if p.get("type") == "special_price" and p.get("ref_id") == doc["id"]), None)
    if not entry:
        if decision == "reject":
            return None   # pengajuan lama tanpa entri SO → tolak biasa
        raise HTTPException(status_code=409, detail=(
            "Pengajuan harga ini tidak tercatat di gerbang persetujuan pesanannya — tolak lalu ajukan "
            "ulang dari detail pesanan."))
    await decide_approval(doc["so_id"], entry["id"],
                          SoApprovalDecision(decision=decision, notes=payload.decision_notes or ""), request)
    return _decorate(safe_doc(await db.price_approvals.find_one({"id": doc["id"]}, {"_id": 0})))


async def _get_or_404(approval_id: str, request: Optional[Request] = None) -> Dict[str, Any]:
    doc = safe_doc(await db.price_approvals.find_one({"id": approval_id}, {"_id": 0}))
    if not doc:
        raise HTTPException(status_code=404, detail="Pengajuan harga tidak ditemukan")
    if request is not None:   # G3 D4-PRICE-SCOPE-01 — semua handler ber-ID ikut lingkup entitas detail
        assert_entity_access(doc, "price_approvals", await entity_ctx(request))
    return doc


async def _ensure_owner_or_privileged(doc: Dict[str, Any], user: Dict[str, Any]) -> None:
    """Pengajuan orang lain hanya dikelola pemegang `price_approval.approve` (PR-T2; dulu nama peran admin/manajer)."""
    if await has_permission(user, "price_approval", "approve"):
        return
    if user.get("id") not in _pengaju_harga(doc):
        raise HTTPException(status_code=403, detail="Anda hanya dapat mengelola pengajuan Anda sendiri")


# ─── List & lookup (specific routes BEFORE /{id}) ────────────────────────────

@router.get("/price-approvals")
async def list_price_approvals(
    request: Request, status: str = None, customer_id: str = None,
    product_id: str = None, entity_id: str = None,
) -> List[Dict[str, Any]]:
    user = await require_permission(request, "price_approval", "view")
    ctx = await entity_ctx(request)
    query: Dict[str, Any] = {}
    if status:
        query["status"] = status
    if customer_id:
        query["customer_id"] = customer_id
    if product_id:
        query["product_id"] = product_id
    query = resolve_list_scope("price_approvals", query, ctx, entity_id)
    # Row-level: sales hanya melihat pengajuannya sendiri
    query = await pemilik_dokumen.saring("price_approvals", query, user)   # PR-T4 — satu aturan dengan unduhan
    rows = await db.price_approvals.find(query, {"_id": 0}).sort("created_at", -1).to_list(None if status else 300)
    return [_decorate(safe_doc(r)) for r in rows]


@router.get("/price-approvals/effective")
async def effective_price(
    request: Request, customer_id: str = Query(...), product_id: str = Query(...),
    entity_id: str = "", quantity: float = None,
) -> Dict[str, Any]:
    """Harga khusus efektif (disetujui & berlaku) untuk POS. Kembalikan objek
    {has_special, ...} — selalu objek (bukan 404) agar mudah dikonsumsi FE."""
    await require_permission(request, "price_approval", "view")
    eid = (entity_id or "").strip()
    if not eid:
        cust = await db.customers.find_one({"id": customer_id}, {"_id": 0, "entity_id": 1})
        eid = (cust or {}).get("entity_id") or DEFAULT_ENTITY_ID
    appr = await get_effective_special_price(eid, customer_id, product_id, quantity)
    if not appr:
        return {"has_special": False}
    return {
        "has_special": True,
        "price_approval_id": appr["id"],
        "requested_price": float(appr["requested_price"]),
        "normal_price": float(appr.get("normal_price", 0) or 0),
        "min_quantity": float(appr.get("min_quantity", 0) or 0),
        "valid_until": appr.get("valid_until", ""),
    }


@router.get("/price-approvals/stats/summary")
async def price_approval_stats(request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "price_approval", "view")
    # G3 D4-PRICE-SCOPE-01 — statistik ikut lingkup entitas yang sama dengan daftar
    base: Dict[str, Any] = resolve_list_scope("price_approvals", {}, await entity_ctx(request), None)
    base = await pemilik_dokumen.saring("price_approvals", base, user)   # PR-T4 — sama dengan daftarnya
    pipeline = [{"$match": base}] if base else []
    pipeline.append({"$group": {"_id": "$status", "count": {"$sum": 1}}})
    rows = await db.price_approvals.aggregate(pipeline).to_list(50)
    by_status = {r["_id"]: r["count"] for r in rows}
    return {
        "by_status": by_status,
        "pending": by_status.get("pending", 0),
        "total": sum(by_status.values()),
    }


# ─── Create ──────────────────────────────────────────────────────────────────

@router.post("/price-approvals")
async def create_price_approval(payload: PriceApprovalCreate, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "price_approval", "create")
    customer = safe_doc(await db.customers.find_one({"id": payload.customer_id}, {"_id": 0}))
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    product = safe_doc(await db.products.find_one({"id": payload.product_id}, {"_id": 0}))
    if not product:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    req_price = harga_khusus(payload.requested_price)
    berlaku_sampai = _norm_until(payload.valid_until)
    entity_id = await _resolve_entity(payload.entity_id, customer)
    # Cek UI UAT v3 (S4) — lingkup "pesanan" tanpa SO tidak pernah bisa dipakai (SO lain menolaknya), jadi pengajuan
    # sebelum SO ada = harga langganan. Harga untuk satu pesanan diajukan dari SO-nya.
    lingkup = (payload.scope or pas.SCOPE_STANDING) if (payload.so_id or "").strip() else pas.SCOPE_STANDING
    # PLG-T10 (KP-5) — penjaga pesanan; lanjutan HANYA bila lingkup akhir `order` atas pesanan hidup pelanggan itu di
    # PT itu yang boleh dibuka pelaku (`customer_order_guard.pengajuan_lanjutan`). Lingkup lain → penjaga penuh.
    from services.customer_order_guard import pengajuan_lanjutan, periksa_pelanggan_pesanan
    await periksa_pelanggan_pesanan(customer, user, entity_id, pengganti_retur=await pengajuan_lanjutan(
        payload.so_id, lingkup == pas.SCOPE_ORDER, customer["id"], entity_id, user))
    # §3-B keputusan pemilik: bukti (chat) WAJIB saat submit. `submit_now` tidak bisa
    # membawa lampiran (butuh id) → jalur sah: buat draft → unggah bukti → /submit.
    if payload.submit_now and EVIDENCE_REQUIRED:
        raise HTTPException(status_code=400, detail={
            "code": "EVIDENCE_REQUIRED",
            "message": "Bukti (tangkapan chat/penawaran) wajib dilampirkan sebelum diajukan. "
                       "Simpan sebagai draf, unggah bukti, lalu ajukan."})
    status = "pending" if payload.submit_now else "draft"
    # F1b — SATU penilaian "harga terlalu murah" (harga PT / HPP), sama seperti yang
    # dipakai Daftar Harga per Pelanggan. Disimpan sebagai snapshot supaya approver
    # melihat angka pembanding yang sama dengan pengaju.
    verdict = await guard.evaluate(req_price, entity_id, product)
    doc = pas.build_doc(
        customer=customer, product=product, entity_id=entity_id,
        requested_price=req_price, requester=user,
        min_quantity=payload.min_quantity or 0, reason=payload.reason or "",
        valid_until=berlaku_sampai, status=status,
        scope=lingkup,   # Cek UI UAT v3 (S4) — lihat `lingkup` di atas
        so_id=payload.so_id or "",
        override=bool(payload.override), source=pas.SOURCE_SALES,
        extra={"guard": {k: verdict.get(k) for k in
                         ("floor", "floor_from", "threshold", "basis", "basis_label",
                          "entity_reference", "has_entity_price", "hpp", "global_price",
                          "below_floor", "gap", "gap_pct", "margin_pct", "reasons",
                          "summary", "tolerance_pct", "guard_on")}},
    )
    await pas.insert(doc)
    if status == "pending":
        await pas.notify_pending(doc, why=(verdict.get("summary") or ""))
    await audit(user.get("name", ""), "price_approval_created", "price_approval", doc["id"], {
        "customer": doc["customer_name"], "product": doc["product_name"],
        "normal_price": doc["normal_price"], "requested_price": req_price, "status": status,
        "scope": doc["scope"], "override": bool(payload.override),
        "below_floor": bool(verdict.get("below_floor")),
    })
    return _decorate(safe_doc(doc))


# ─── Detail / Patch / Delete ─────────────────────────────────────────────────

@router.get("/price-approvals/{approval_id}")
async def get_price_approval(approval_id: str, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "price_approval", "view")
    ctx = await entity_ctx(request)
    doc = await _get_or_404(approval_id, request)
    assert_entity_access(doc, "price_approvals", ctx)
    await _ensure_owner_or_privileged(doc, user)
    return _decorate(doc)


@router.patch("/price-approvals/{approval_id}")
async def patch_price_approval(approval_id: str, payload: GenericPatch, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "price_approval", "update")
    doc = await _get_or_404(approval_id, request)
    await _ensure_owner_or_privileged(doc, user)
    if doc["status"] not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail=f"Pengajuan status '{doc['status']}' tidak dapat diubah")
    if _so_bound(doc) and doc["status"] == "pending":
        raise HTTPException(status_code=409, detail=(
            "Pengajuan harga pesanan yang sudah diajukan tidak bisa diubah — ajukan ulang dari detail "
            "pesanan (pengajuan lama otomatis digantikan)."))
    allowed = {"requested_price", "min_quantity", "reason", "valid_until"}
    data: Dict[str, Any] = {}
    for k, v in (payload.data or {}).items():
        if k not in allowed:
            continue
        if k == "requested_price":
            data[k] = harga_khusus(v)
        elif k == "min_quantity":
            data[k] = round(float(v or 0), 2)
        elif k == "valid_until":
            data[k] = _norm_until(v)
        else:
            data[k] = (str(v) or "").strip()
    if not data:
        raise HTTPException(status_code=400, detail="Tidak ada field valid untuk diperbarui")
    data["updated_at"] = now_iso()
    updated = await db.price_approvals.find_one_and_update(
        {"id": approval_id}, {"$set": data},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER,
    )
    await audit(user.get("name", ""), "price_approval_updated", "price_approval", approval_id, data)
    return _decorate(safe_doc(updated))


@router.delete("/price-approvals/{approval_id}")
async def delete_price_approval(approval_id: str, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "price_approval", "delete")
    doc = await _get_or_404(approval_id, request)
    await _ensure_owner_or_privileged(doc, user)
    if doc["status"] == "approved":
        raise HTTPException(status_code=409, detail="Pengajuan yang sudah disetujui tidak dapat dihapus")
    if _so_bound(doc) and doc["status"] == "pending":
        raise HTTPException(status_code=409, detail=(
            "Pengajuan harga pesanan yang sedang menunggu tidak bisa dihapus — tolak lewat detail pesanan "
            "atau Pusat Persetujuan."))
    if not (await db.price_approvals.delete_one({"id": approval_id, "status": doc["status"]})).deleted_count:
        await tolak_kalah("price_approvals", approval_id)   # diputus orang lain di sela pemeriksaan
    await audit(user.get("name", ""), "price_approval_deleted", "price_approval", approval_id, {"status": doc["status"]})
    return {"deleted": True, "id": approval_id}


# ─── Lifecycle: submit / approve / reject ────────────────────────────────────

@router.post("/price-approvals/{approval_id}/submit")
async def submit_price_approval(approval_id: str, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "price_approval", "update")
    doc = await _get_or_404(approval_id, request)
    await _ensure_owner_or_privileged(doc, user)
    if doc["status"] != "draft":
        raise HTTPException(status_code=409, detail="Hanya pengajuan draft yang dapat disubmit")
    if EVIDENCE_REQUIRED and not [a for a in (doc.get("attachments") or []) if not a.get("is_deleted")]:
        raise HTTPException(status_code=400, detail={
            "code": "EVIDENCE_REQUIRED",
            "message": "Bukti (tangkapan chat/penawaran) wajib dilampirkan sebelum diajukan."})
    updated = await pintu_status.ambil(
        "price_approvals", {"id": approval_id}, {"$set": {"status": "pending", "updated_at": now_iso()}}, hanya_dari="draft")
    if _so_bound(doc):   # L02 LN-022 — harga lingkup pesanan masuk gerbang approval SO
        from routers.so_approvals import attach_order_price
        try:
            await attach_order_price(doc["so_id"], doc, {"id": user.get("id", ""), "name": user.get("name", "")})
        except Exception:   # pesanannya menolak → pengajuan kembali draf, bisa diperbaiki lalu diajukan lagi
            await pintu_status.tulis("price_approvals", {"id": approval_id, "status": "pending"},
                                     {"$set": {"status": "draft", "updated_at": now_iso()}})
            raise
    await pas.notify_pending(updated, why=((updated.get("guard") or {}).get("summary") or ""))
    await audit(user.get("name", ""), "price_approval_submitted", "price_approval", approval_id, {"status": "pending"})
    return _decorate(safe_doc(updated))


@router.post("/price-approvals/{approval_id}/approve")
async def approve_price_approval(approval_id: str, payload: PriceApprovalDecision, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "price_approval", "approve")
    doc = await _get_or_404(approval_id, request)
    if doc["status"] not in DECIDABLE_STATUSES:
        raise HTTPException(status_code=409, detail=f"Status '{doc['status']}' tidak dapat disetujui")
    await _aps.guard_door("price", user, doc=doc)   # KP-T4 — Aturan Persetujuan
    # KF-T6 — pengaju ≠ pemutus dari `kontrol.harga_khusus.*` (satu pembantu, 403).
    await dual_control.tolak_bila_pelaku_sama("harga_khusus", doc, user, doc.get("entity_id", ""),
                                              pengaju=_pengaju_harga(doc))
    if _so_bound(doc):
        return await _decide_via_so(doc, "approve", payload, request)
    update = {
        "status": "approved", "approved_by": user.get("id"),
        "approved_by_name": user.get("name", ""),
        "decision_notes": (payload.decision_notes or "").strip(),
        "decided_at": now_iso(), "updated_at": now_iso(),
    }
    # F1b — pengajuan dari Daftar Harga per Pelanggan: harga langganannya diaktifkan langsung sesudah putusannya (satu keputusan, satu
    # jejak). P1-C — ditolak bila harga pelanggan itu sudah berubah sejak diajukan, supaya yang lebih baru tidak tertimpa.
    async with cps.giliran_setuju(doc):
        updated = await pintu_status.ambil("price_approvals", {"id": approval_id}, {"$set": update}, hanya_dari=doc["status"])
        side = await pas.after_decision(updated or {}, user, "approved")
    # Override/replace: aturan STANDING yang baru disetujui menggantikan (supersede)
    # aturan approved lain untuk (entity, customer, product) yang sama → yang terbaru menang.
    superseded = 0
    superseded_docs: List[Dict[str, Any]] = []
    if (updated or {}).get("scope", "standing") != "order":
        sup_filter = {
            "id": {"$ne": approval_id}, "status": "approved",
            "scope": {"$ne": "order"},
            "entity_id": updated.get("entity_id"),
            "customer_id": updated.get("customer_id"),
            "product_id": updated.get("product_id"),
        }
        superseded_docs = await db.price_approvals.find(
            sup_filter,
            {"_id": 0, "id": 1, "requested_by": 1, "requested_by_name": 1,
             "requested_price": 1, "entity_id": 1, "customer_name": 1,
             "product_name": 1, "sku": 1, "unit": 1},
        ).to_list(200)
        res = await db.price_approvals.update_many(
            sup_filter,
            {"$set": {"status": "superseded", "superseded_by": approval_id,
                      "superseded_at": now_iso(), "updated_at": now_iso()}},
        )
        superseded = res.modified_count
    # Notifikasi ke pengaju yang aturannya di-supersede (dedupe per approval lama).
    new_price = float((updated or {}).get("requested_price") or 0)
    approver_name = user.get("name", "") or "Approver"
    for old in superseded_docs:
        owner_id = (old.get("requested_by") or "").strip()
        if not owner_id:
            continue
        old_price = float(old.get("requested_price") or 0)
        delta = new_price - old_price
        delta_pct = (delta / old_price * 100.0) if old_price else 0.0
        arrow = "↓" if delta < 0 else ("↑" if delta > 0 else "→")
        cust = old.get("customer_name") or ""
        prod = old.get("product_name") or old.get("sku") or ""
        unit = old.get("unit") or "meter"
        await create_notification(
            notif_type="price_approval_superseded",
            ref=f"pra_superseded:{old.get('id', '')}",
            title=f"Aturan harga Anda diganti: {prod}",
            body=(f"Aturan Anda untuk {cust} · {prod} digantikan oleh "
                  f"pengajuan {approval_id} yang baru disetujui {approver_name}. "
                  f"Harga: {rupiah(old_price)}/{unit} {arrow} {rupiah(new_price)}/{unit} "
                  f"(Δ {delta_pct:+.1f}%)."),
            severity="warning",
            link="price-approvals",
            entity_id=old.get("entity_id"),
            # FASE N (K2): "Aturan harga ANDA diganti" hanya untuk pengajunya.
            recipient_role="",
            recipient_user=owner_id,
            action_type="price_approval_view",
            action_id=approval_id,
            action_role="sales",
        )
    await audit(user.get("name", ""), "price_approval_approved", "price_approval", approval_id, {
        "requested_price": doc.get("requested_price"), "approved_by": user.get("name", ""),
        "superseded_count": superseded,
    })
    out = _decorate(safe_doc(updated))
    if side:
        out["customer_price_effect"] = side
    return out


@router.post("/price-approvals/{approval_id}/reject")
async def reject_price_approval(approval_id: str, payload: PriceApprovalDecision, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "price_approval", "reject")
    doc = await _get_or_404(approval_id, request)
    if doc["status"] not in DECIDABLE_STATUSES:
        raise HTTPException(status_code=409, detail=f"Status '{doc['status']}' tidak dapat ditolak")
    await dual_control.tolak_bila_pelaku_sama("harga_khusus", doc, user, doc.get("entity_id", ""),   # KF-T6
                                              pengaju=_pengaju_harga(doc), tindakan="reject")   # G1-A (09-CC-04)
    if _so_bound(doc):
        via = await _decide_via_so(doc, "reject", payload, request)
        if via is not None:
            return via
    update = {
        "status": "rejected", "approved_by": user.get("id"),
        "approved_by_name": user.get("name", ""),
        "decision_notes": (payload.decision_notes or "").strip(),
        "decided_at": now_iso(), "updated_at": now_iso(),
    }
    updated = await pintu_status.ambil("price_approvals", {"id": approval_id}, {"$set": update}, hanya_dari=doc["status"])
    await audit(user.get("name", ""), "price_approval_rejected", "price_approval", approval_id, {
        "reason": update["decision_notes"], "rejected_by": user.get("name", ""),
    })
    side = await pas.after_decision(updated or {}, user, "rejected")
    out = _decorate(safe_doc(updated))
    if side:
        out["customer_price_effect"] = side
    return out


@router.post("/price-approvals/{approval_id}/revoke")
async def revoke_price_approval(approval_id: str, payload: PriceApprovalDecision,
                                request: Request) -> Dict[str, Any]:
    """**Akhiri** aturan harga khusus yang sudah disetujui (promo selesai / kesepakatan
    dibatalkan).

    Celah nyata sebelum ini: aturan `standing` yang sudah `approved` TIDAK BISA
    dihentikan lewat cara apa pun — hapus ditolak (409) dan ubah hanya untuk draft/pending.
    Satu-satunya jalan adalah menyetujui aturan lain untuk menggantikannya, sehingga harga
    lama menempel selamanya. Sekarang approver bisa mengakhirinya dengan alasan yang
    tercatat; harga kembali ke rantai normal (pelanggan → PT → umum).
    """
    user = await require_permission(request, "price_approval", "approve")
    doc = await _get_or_404(approval_id, request)
    ctx = await entity_ctx(request)
    assert_entity_access(doc, "price_approvals", ctx)
    if doc.get("status") != "approved":
        raise HTTPException(status_code=409,
                            detail=f"Hanya aturan yang sudah disetujui dapat diakhiri "
                                   f"(status sekarang '{doc.get('status')}').")
    reason = (payload.decision_notes or "").strip()
    if not reason:
        raise HTTPException(status_code=400,
                            detail="Alasan wajib diisi supaya jejaknya jujur "
                                   "(mis. 'promo selesai', 'kesepakatan dibatalkan').")
    update = {"status": "revoked", "revoked_by": user.get("id"),
              "revoked_by_name": user.get("name", ""), "revoked_at": now_iso(),
              "decision_notes": reason, "updated_at": now_iso()}
    updated = await pintu_status.ambil("price_approvals", {"id": approval_id}, {"$set": update}, hanya_dari=doc["status"])
    owner_id = (doc.get("requested_by") or "").strip()
    if owner_id and owner_id != user.get("id"):
        unit = doc.get("unit", "meter")
        await create_notification(
            notif_type="price_approval_revoked",
            ref=f"pra_revoked:{approval_id}",
            title=f"Harga khusus diakhiri: {doc.get('product_name') or doc.get('sku')}",
            body=(f"{doc.get('customer_name', '')} · "
                  f"{rupiah(doc.get('requested_price') or 0)}/{unit} tidak berlaku lagi "
                  f"(diakhiri {user.get('name', '')}). Alasan: {reason}"),
            severity="warning", link="price-approvals",
            entity_id=doc.get("entity_id"),
            # FASE N (K2): pemberitahuan pribadi ke pengaju, bukan ke semua sales.
            recipient_role="", recipient_user=owner_id,
            action_type="price_approval_view", action_id=approval_id, action_role="sales",
        )
    await audit(user.get("name", ""), "price_approval_revoked", "price_approval", approval_id,
                {"reason": reason, "requested_price": doc.get("requested_price"),
                 "customer": doc.get("customer_name"), "product": doc.get("product_name")})
    side = await pas.after_decision(updated or {}, user, "revoked")
    out = _decorate(safe_doc(updated))
    if side:
        out["customer_price_effect"] = side
    return out


# ─── Attachments (bukti) ─────────────────────────────────────────────────────

@router.post("/price-approvals/{approval_id}/attachments")
async def upload_attachment(approval_id: str, request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    user = await require_permission(request, "price_approval", "update")
    doc = await _get_or_404(approval_id, request)
    await _ensure_owner_or_privileged(doc, user)
    data = await file.read()
    try:
        content_type = storage.validate_upload(file.filename, file.content_type, len(data), data[:16])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    path = storage.build_path(f"price_approvals/{approval_id}", storage.ext_of(file.filename))
    from services.return_attachment_service import simpan_berkas
    result = await simpan_berkas(path, data, content_type)
    att = {
        "id": new_id("att"),
        "storage_path": result.get("path", path),
        "original_filename": file.filename,
        "content_type": content_type,
        "size": result.get("size", len(data)),
        "uploaded_by": user.get("name", ""),
        "uploaded_at": now_iso(),
        "is_deleted": False,
    }
    await db.price_approvals.update_one(
        {"id": approval_id}, {"$push": {"attachments": att}, "$set": {"updated_at": now_iso()}}
    )
    await audit(user.get("name", ""), "price_approval_attachment_added", "price_approval", approval_id,
                {"file": file.filename})
    return att


@router.get("/price-approvals/{approval_id}/attachments/{att_id}/download")
async def download_attachment(approval_id: str, att_id: str, request: Request):
    # UAT 24 Okt (P17.2) — token lewat query `?auth=` DIHAPUS; layar memuat lampiran sebagai blob (header sesi).
    user = await require_permission(request, "price_approval", "view")
    doc = await _get_or_404(approval_id, request)
    await _ensure_owner_or_privileged(doc, user)
    att = next((a for a in (doc.get("attachments") or []) if a.get("id") == att_id and not a.get("is_deleted")), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan")
    from services.return_attachment_service import isi_berkas
    content, ctype = await isi_berkas(att["storage_path"])
    return Response(
        content=content, media_type=att.get("content_type", ctype),
        headers={"Content-Disposition": f'inline; filename="{att.get("original_filename", "file")}"', **storage.TANPA_SIMPAN},
    )


@router.delete("/price-approvals/{approval_id}/attachments/{att_id}")
async def delete_attachment(approval_id: str, att_id: str, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "price_approval", "update")
    doc = await _get_or_404(approval_id, request)
    await _ensure_owner_or_privileged(doc, user)
    if doc.get("status") != "draft":   # bukti pengajuan yang sudah diajukan tidak boleh hilang
        raise HTTPException(status_code=409, detail="Bukti hanya bisa dihapus selama pengajuan masih draf.")
    res = await db.price_approvals.update_one(
        {"id": approval_id, "attachments.id": att_id},
        {"$set": {"attachments.$.is_deleted": True, "updated_at": now_iso()}},
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan")
    await audit(user.get("name", ""), "price_approval_attachment_deleted", "price_approval", approval_id,
                {"attachment_id": att_id})
    return {"deleted": True, "id": att_id}
