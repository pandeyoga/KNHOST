"""
Sub-fase 1.11 — Returns & Barang Sisa
Router prefix: /api/sales-returns
"""
import logging
from fastapi import APIRouter, Request, File, Form, UploadFile, HTTPException, Query
from typing import Dict, Any, List, Optional
from pydantic import BaseModel
from db import db
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from dependencies import require_permission, require_any_permission, audit, has_permission
from core_utils import now_iso, new_id, strip_cost_fields, COST_SAFE_ROLES
from entity_scope import cakupan_daftar, entity_ctx, pt_dokumen
from schemas import (SalesReturnCreate, SalesReturnDecision, ReturnRollDecisionsIn,
                     ReturnInspectComplete, SalesReturnSettle, QuarantineReleaseInput,
                     RollOwnershipTransferInput, SalesToPurchaseReturnInput)
# FASE I.F — bentuk masukan tonggak waktu & kode keluhan hidup satu tempat bersama
# skema inspeksi (`schemas_inspection.py`), bukan disalin ke `schemas.py`.
from schemas_inspection import ReturnComplaintInput, ReturnMilestoneInput
from services import return_service, storage_service as storage
from services.lingkup_gudang import pt_pembaca, wajib_barang_retur   # G3-A — petugas berlokasi: barangnya harus di gudangnya
from services import owner_scope   # G1-E — PT + cakupan pemilik (toko & pesanan sendiri) satu pintu
from services import return_evidence_service as evidence      # L08 LN-080-T03
from services import return_journey_service as journey        # L08 LN-081
from services import line_scope                # FASE L — pagar & penyaring lini produk
from services import return_state as st
from services import return_operator_view as opv   # F-11-layar — Gudang/QC membuka retur tanpa uang
from services import return_qc2_flow as qflow   # RQC — retur qc2 menolak langkah alur lama (spec §11 M3)
from services.posisi_retur import JUAL, sisipkan as sisipkan_posisi   # G4-B — barangnya sekarang di mana
from services import posisi_retur_saring as saring_posisi
from pagination import is_paged, get_page_params, build_search, merge_query, fetch_page, envelope, parse_sort
logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api")


# ─── LIST ────────────────────────────────────────────────────────────────────

#: N2-a — field yang boleh dipakai `?sort=` pada daftar retur jual.
RETURN_SORT_FIELDS = ("created_at", "updated_at", "number", "customer_name", "status", "order_number")


async def _own_returns(q: Dict[str, Any], user: Dict[str, Any], mine: Optional[bool] = None) -> Dict[str, Any]:
    """UAT 24 Okt (P14) — peran sales hanya melihat retur atas SO miliknya (atau yang ia buat sendiri).

    Dulu daftar & lencana retur hanya berpagar badan usaha, sehingga sales melihat retur pelanggan rekannya
    (temuan sapuan HP: Bima melihat retur Moda Surabaya & Butik Bali). Kepemilikan dibaca dari SO yang sama
    dengan aturan "Pesanan Saya" (`sales_ownership`)."""
    # N2-a — peran bercakupan "semua" boleh MEMINTA "retur saya" lewat `mine=true` (sama dengan daftar pesanan);
    # cakupan terbatas selalu dibatasi (`mine` diabaikan — itu pagar, bukan tampilan). Aturannya satu dengan unduhan.
    from services import sales_ownership
    return sales_ownership.merge(q, await sales_ownership.return_clause(user, mine) or {})


@router.get("/sales-returns")
async def list_returns(
    request: Request,
    status: Optional[str] = Query(None),
    order_id: Optional[str] = Query(None),
    entity_id: Optional[str] = Query(None),
    return_type: Optional[str] = Query(None),
    line: str = Query("", description="FASE L — penyaring lini (koma untuk multi)"),
    mine: Optional[bool] = Query(None, description="N2-a — hanya retur atas pesanan milik pelaku"),
    posisi: str = Query("", description="G4-B — barangnya sekarang di mana (`posisi_retur.PILIHAN`, koma untuk multi)"),
) -> Dict[str, Any]:
    user, operator = await opv.reader(request)
    ctx = await entity_ctx(request)
    q: Dict = {}
    if status:      # pola UI 16 Nov — kartu angka = saringan cepat kelompok status ("a,b,c")
        q["status"] = {"$in": [x for x in status.split(",") if x]} if "," in status else status
    if operator:    # F-11-layar — tahap terima/QC saja · RQC-T10: retur qc2 menurut tahap barang
        q.pop("status", None)
        q.update(opv.list_filter(status or ""))
    if order_id:    q["order_id"]    = order_id
    if return_type: q["return_type"] = return_type
    q = await cakupan_daftar("sales_returns", q, ctx, entity_id)
    q = line_scope.narrow(q, user, line, field=line_scope.LINES_FIELD)   # FASE L
    dasar = await _own_returns(q, user, mine)
    q = merge_query(dasar, saring_posisi.saringan(JUAL, posisi))   # G4-B

    async def _clean(docs):
        from services.return_compensation_service import sisipkan_perkiraan_nilai
        for d in docs:
            d.pop("_id", None)
            d["attachments"] = [a for a in (d.get("attachments") or []) if not a.get("is_deleted")]
        await sisipkan_posisi(JUAL, docs, tanpa_uang=operator)   # G4-B
        return [opv.strip_money(d) for d in docs] if operator else await sisipkan_perkiraan_nilai(docs)

    if is_paged(request):
        page, page_size, qs, sort_raw = get_page_params(request)
        if qs:
            dasar = merge_query(dasar, cari := build_search(qs, ["number", "customer_name", "order_number"]))
            q = merge_query(q, cari)
        sort_field, sort_dir = parse_sort(sort_raw, RETURN_SORT_FIELDS)   # N2-a — `sort` dibaca (dulu dibuang)
        items, total = await fetch_page(db.sales_returns, q, page, page_size, sort_field=sort_field, sort_dir=sort_dir,
                                        total=await saring_posisi.jumlah(JUAL, db.sales_returns, dasar, posisi) if posisi else None)
        return envelope(await _clean(items), total, page, page_size)

    sort_field, sort_dir = parse_sort(request.query_params.get("sort") or "", RETURN_SORT_FIELDS)
    docs = await _clean(await db.sales_returns.find(q, sort=[(sort_field, sort_dir)]).to_list(500))
    return {"items": docs, "total": len(docs)}


@router.get("/sales-returns/status-counts")
async def sales_return_status_counts(request: Request,
                                     entity_id: Optional[str] = Query(None),
                                     return_type: Optional[str] = Query(None),
                                     line: str = Query(""),
                                     q: str = Query(""),
                                     mine: Optional[bool] = Query(None),
                                     posisi: str = Query("")) -> Dict[str, int]:
    """P2 — jumlah retur jual per status (untuk lencana tab), agregasi ringan.

    Kenapa endpoint sendiri: lencana tab dulu dihitung dari SELURUH daftar yang sudah
    ada di peramban. Begitu daftarnya dipaginasi, angka lencana akan diam-diam mengikuti
    isi HALAMAN, bukan isi sebenarnya — kelas bug "kartu bilang 12, daftar berisi 3".
    """
    user, operator = await opv.reader(request)
    ctx = await entity_ctx(request)
    # L08 LN-080-T04 — hitungan memakai saringan yang SAMA dengan daftar (tipe, lini, cari),
    # supaya kartu total tidak berbeda dari isi daftar tanpa label cakupan.
    base: Dict[str, Any] = {"return_type": return_type} if return_type else {}
    if operator:
        base.update(opv.list_filter(""))   # F-11-layar — sama dengan daftar operator (RQC-T10: + qc2 per tahap barang)
    base = await cakupan_daftar("sales_returns", base, ctx, entity_id)
    base = line_scope.narrow(base, user, line, field=line_scope.LINES_FIELD)
    base = await _own_returns(base, user, mine)
    if q:
        base = merge_query(base, build_search(q, ["number", "customer_name", "order_number"]))
    counts: Dict[str, int] = {k: n for k, n in (await saring_posisi.per_status(JUAL, db.sales_returns, base, posisi)).items() if k}
    counts["all"] = sum(counts.values())
    return counts


# ─── CREDIT NOTES (F3 — Nota Kredit dari retur, posting GL) ──────────────────

@router.get("/credit-notes")
async def list_credit_notes(
    request: Request,
    customer_id: Optional[str] = Query(None),
    return_id: Optional[str] = Query(None),
    entity_id: Optional[str] = Query(None),
) -> Dict[str, Any]:
    await require_permission(request, "sales_return", "view")
    ctx = await entity_ctx(request)
    q: Dict = {}
    if customer_id: q["customer_id"] = customer_id
    if return_id:   q["return_id"] = return_id
    q = await owner_scope.saring_daftar("credit_notes", q, ctx, pt_dokumen(entity_id, return_id))
    docs = await db.credit_notes.find(q, sort=[("created_at", -1)]).to_list(500)
    # PK-32 — status kosakata baru untuk data lama (`offset` = posted; tanpa `kind`/`source` = nota kredit sumbernya)
    from services.credit_note_service import normalize
    docs = [normalize(d) for d in docs]
    total = round(sum(float(d.get("gross_amount", 0) or 0) for d in docs), 2)
    return {"items": strip_cost_fields(docs, ctx.user.get("role")), "total": len(docs), "total_amount": total}


@router.get("/credit-notes/{cn_id}")
async def get_credit_note(cn_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "sales_return", "view")
    ctx = await entity_ctx(request)
    doc = await db.credit_notes.find_one({"id": cn_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Credit Note tidak ditemukan")
    doc.pop("_id", None)
    await owner_scope.pagari(doc, "credit_notes", ctx)
    from services.credit_note_service import normalize   # PK-32 — status kosakata baru
    return strip_cost_fields(normalize(doc), ctx.user.get("role"))


# ─── CREATE ──────────────────────────────────────────────────────────────────

@router.post("/sales-returns")
async def create_return(
    request: Request,
    payload: SalesReturnCreate,
) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "create")

    order = await db.sales_orders.find_one({"id": payload.order_id})
    if not order:
        raise HTTPException(status_code=404, detail=f"Pesanan {payload.order_id} tidak ditemukan")

    allowed_statuses = {
        "confirmed", "partially_picked", "picked",
        "partially_shipped", "shipped", "done"
    }
    if order.get("status") not in allowed_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"Return hanya bisa dibuat dari pesanan yang sudah dikonfirmasi. Status: {order.get('status')}"
        )

    entity_id = payload.entity_id or order.get("entity_id", "")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request))
    if payload.submit_now:   # L08 LN-080-T03 — dokumen baru belum punya lampiran
        try:
            await evidence.assert_evidence({"entity_id": entity_id, "attachments": []}, "submit")
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"{e} Simpan sebagai draf dulu.")
    from services.return_rolls_service import order_lock
    try:
      async with order_lock(payload.order_id):
        doc = await return_service.create_return(
            order_id=payload.order_id,
            return_type=payload.return_type,
            items=[item.dict() for item in payload.items],
            notes=payload.notes,
            entity_id=entity_id,
            created_by=user.get("name", user.get("email", "")),
            submit_now=payload.submit_now,
            complaint_code=payload.complaint_code,
            complaint_note=payload.complaint_note,
            hangtag_missing=payload.hangtag_missing,
            cut_by_customer=payload.cut_by_customer,
            replacement_proof=payload.replacement_proof,
        )
    except ValueError as e:
        # R1-06 — retur melebihi batas / jenis tak valid → 400 dgn pesan jelas (bukan 500).
        raise HTTPException(status_code=400, detail=str(e))
    # P14 — `created_by` berisi nama (tidak unik); id pembuat dipakai pagar kepemilikan retur.
    await db.sales_returns.update_one({"id": doc["id"]}, {"$set": {"created_by_id": user.get("id", "")}})
    doc["created_by_id"] = user.get("id", "")
    await audit(user.get("name", ""), "sales_return_created", "sales_return", doc["id"],
                {"number": doc["number"], "order_id": payload.order_id, "type": payload.return_type})
    return doc


@router.get("/sales-returns/returnable")
async def returnable_items(request: Request, order_id: str = Query(...)) -> Dict[str, Any]:
    """L08 LN-080 — roll/qty terkirim (per SJ) yang masih bisa diretur untuk satu SO."""
    await require_permission(request, "sales_return", "create")
    await owner_scope.ambil_dokumen(request, "sales_orders", order_id, tidak_ada="Pesanan tidak ditemukan")
    from services.return_rolls_service import returnable
    return await returnable(order_id)


@router.get("/sales-returns/eligible-orders")
async def eligible_orders(request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    """FE-09 (review 2026-10-20) — sumber pemilih SO di form retur, dicari & dipaginasi SERVER.

    Dulu layar mengunduh `/sales-orders` (dibatasi 200 terbaru) lalu menyaring di peramban, sehingga SO yang
    baru dikirim bisa hilang di balik >200 pesanan lain. Kini: SO dalam scope pengguna (sama dengan daftar
    SO: badan usaha, kepemilikan sales, pagar lini) yang MASIH punya barang terkirim (Surat Jalan) belum
    habis diklaim retur aktif — dasar yang sama dengan `/sales-returns/returnable`. `?q=` nomor/pelanggan,
    `?page=&page_size=`. Validasi kumulatif klaim/roll tetap di pembuatan retur."""
    actor = await require_permission(request, "sales_return", "create")
    from services import sales_ownership
    from services.return_rolls_service import ACTIVE, EPS, terkirim_tanpa_roll
    page, page_size, qs, _sort = get_page_params(request, default_size=20)
    shipped = {r["_id"]: float(r["q"] or 0) async for r in db.shipments.aggregate([
        {"$match": {"status": {"$ne": "cancelled"}}}, {"$unwind": "$rolls"},
        {"$group": {"_id": "$order_id", "q": {"$sum": "$rolls.length"}}}])}
    for oid, qty in (await terkirim_tanpa_roll()).items():   # G6-C — kiriman lama tanpa roll tetap bisa diretur
        shipped[oid] = shipped.get(oid, 0.0) + qty
    claimed = {r["_id"]: float(r["q"] or 0) async for r in db.sales_returns.aggregate([
        {"$match": {"status": {"$in": ACTIVE}}}, {"$unwind": "$items"},
        {"$group": {"_id": "$order_id", "q": {"$sum": "$items.quantity_returned"}}}])}
    open_ids = [oid for oid, qty in shipped.items() if oid and qty - claimed.get(oid, 0.0) > EPS]
    ctx = await entity_ctx(request)
    query = await cakupan_daftar("sales_orders", {"order_type": {"$ne": "sample"}, "id": {"$in": open_ids}}, ctx, entity_id)
    query = sales_ownership.apply_scope(query, actor, None)
    query = line_scope.narrow(query, actor, "", field=line_scope.LINES_FIELD)
    query = merge_query(query, build_search(qs, ["number", "customer_name"]))
    rows, total = await fetch_page(db.sales_orders, query, page, page_size, sort_field="created_at", sort_dir=-1,
                                   projection={"_id": 0, "id": 1, "number": 1, "customer_name": 1, "status": 1,
                                               "created_at": 1, "entity_id": 1})
    for r in rows:
        r["returnable_qty"] = round(shipped.get(r["id"], 0.0) - claimed.get(r["id"], 0.0), 2)
    return envelope(rows, total, page, page_size)


# ─── DETAIL ──────────────────────────────────────────────────────────────────

@router.get("/sales-returns/{return_id}")
async def get_return(return_id: str, request: Request) -> Dict[str, Any]:
    user, operator = await opv.reader(request)
    ctx = await entity_ctx(request)
    doc = await db.sales_returns.find_one({"id": return_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    doc.pop("_id", None)
    await owner_scope.pagari(doc, "sales_returns", ctx)
    if operator:
        opv.assert_open_for_operator(doc)
    doc["attachments"] = [a for a in (doc.get("attachments") or []) if not a.get("is_deleted")]
    doc["evidence"] = await evidence.describe(doc)   # L08 LN-080-T03
    _rids = [r for it in doc.get("items", []) for r in (it.get("roll_ids") or [])]
    if _rids:   # L08 LN-082 — nomor roll untuk layar (bukan id mentah)
        _nos = {x["id"]: x.get("roll_no", "") async for x in db.inventory_rolls.find(
            {"id": {"$in": _rids}}, {"_id": 0, "id": 1, "roll_no": 1})}
        for it in doc.get("items", []):
            it["roll_nos"] = {r: _nos.get(r, "") for r in (it.get("roll_ids") or [])}
    _pids = list({it.get("product_id") for it in doc.get("items", []) if it.get("product_id") and not it.get("sku")})
    if _pids:   # 23 Okt — baris retur tidak menyimpan SKU; layar detail menampilkannya di kepala produk
        _skus = {p["id"]: p.get("sku", "") async for p in db.products.find(
            {"id": {"$in": _pids}}, {"_id": 0, "id": 1, "sku": 1})}
        for it in doc.get("items", []):
            if not it.get("sku"):
                it["sku"] = _skus.get(it.get("product_id"), "")
    doc["goods_open"] = qflow.goods_open(doc)   # G6-C — barang masih berjalan (pindai boleh walau uangnya selesai)
    await sisipkan_posisi(JUAL, [doc], tanpa_uang=operator)   # G4-B
    if operator:   # F-11-layar — tanpa estimasi nilai & tanpa field uang tersimpan
        return opv.strip_money(doc)
    from services import return_exception_service as rex
    doc["window_exception"] = await rex.info_batas(doc, user)   # G6-C — dialog Setujui: lewat batas butuh alasan
    # UI/UX 2026-06 — NILAI per item untuk layar detail: harga diambil dari SO sumber.
    # SETELAH settle angka resminya adalah Nota Kredit; sebelum itu ini ESTIMASI
    # (dan diberi label demikian di layar) supaya pemutus tahu berapa rupiah yang
    # sedang dipertaruhkan sebelum menyetujui/menolak.
    try:
        order = await db.sales_orders.find_one(
            {"id": doc.get("order_id")},
            {"_id": 0, "items": 1, "grand_total": 1, "status": 1, "order_discount_percent": 1})
        # Audit pola Lurik (22 Okt) — qty retur dalam SATUAN DASAR (yard/kg); dulu dikali harga baris SO apa adanya
        # (per satuan pesanan, mis. meter) → estimasi & saran nominal diskon Finance salah bila satuannya beda.
        from services.return_compensation_service import _net_unit_price
        price_by = {pid: await _net_unit_price(order or {}, pid)
                    for pid in {it.get("product_id") for it in doc.get("items", [])} if pid}
        est = 0.0
        for it in doc.get("items", []):
            up = price_by.get(it.get("product_id"), 0.0)
            line = round(float(it.get("quantity_returned", 0) or 0) * up, 2)
            it["unit_price_est"] = up
            it["line_total_est"] = line
            est += line
        doc["estimated_value"] = round(est, 2)
        if order:
            doc["order_status"] = order.get("status")
            doc["order_grand_total"] = order.get("grand_total")
    except Exception as exc:
        logger.warning("[get_return] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return doc


# ─── SUBMIT (draft → pending_approval) ──────────────────────────────────────

@router.post("/sales-returns/{return_id}/submit")
async def submit_return(return_id: str, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "update")
    ctx = await entity_ctx(request)
    doc = await db.sales_returns.find_one({"id": return_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    doc.pop("_id", None)
    await owner_scope.pagari(doc, "sales_returns", ctx)
    if doc["status"] != "draft":
        raise HTTPException(status_code=400, detail="Hanya draft yang bisa disubmit")
    await _need_evidence(doc, "submit")
    from services.return_qc2_flow import gerbang_ajukan   # RQC — retur qc2: pemeriksaan awal lengkap dulu
    await gerbang_ajukan(doc)
    # FIX-6 — CAS draft → pending_approval + jejak status_history (tabel `return_state`).
    from services import sales_return_transition as _srt
    _who = user.get("name", user.get("email", ""))
    doc = await _srt.transition(return_id, "draft", "pending_approval", actor_name=_who, action="submit",
                                set_fields={"submitted_at": now_iso(), "submitted_by": _who})
    if not doc:
        raise HTTPException(status_code=409, detail="Retur baru saja berubah oleh pengguna lain — muat ulang.")
    await audit(user.get("name", ""), "sales_return_submitted", "sales_return", return_id, {})
    return doc


# ─── APPROVE (manager) : pending_approval → approved ─────────────────────────

async def _nilai_retur(ret: Dict[str, Any], roll_qty_overrides: Optional[Dict[str, float]] = None) -> float:
    """KF-T6 — nilai retur untuk `kontrol.retur_penjualan.batas_nominal`. RT-03 (G1-F): baris retur tidak menyimpan harga,
    jadi nilainya dihitung `return_service.nilai_retur` (nilai Nota Kredit termasuk PPN). Kalau penyetuju mengoreksi
    panjang di langkah yang sama, yang dinilai angka terbesar dari keduanya."""
    nilai = await return_service.nilai_retur(ret)
    if roll_qty_overrides:
        from services.return_qc2_approval import _perkiraan_baru, roll_numbers
        items, _ = _perkiraan_baru(ret, roll_qty_overrides, await roll_numbers(ret, extra=roll_qty_overrides), "", "", "")
        nilai = max(nilai, await return_service.nilai_retur({**ret, "items": items}))
    return nilai


@router.post("/sales-returns/{return_id}/approve")
async def approve_return(
    return_id: str,
    request: Request,
    payload: SalesReturnDecision = SalesReturnDecision(),
) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "approve")
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    await _aps.guard_door("sales_return", user, doc=existing)   # KP-T4 — Aturan Persetujuan
    # KF-T6 — pembuat ≠ penyetuju dari `kontrol.retur_penjualan.*` (bawaan satu orang); hanya retur yang menunggu ACC.
    if existing.get("status") == st.PENDING_APPROVAL:
        from services import dual_control as _dc
        await _dc.tolak_bila_pelaku_sama("retur_penjualan", existing, user, existing.get("entity_id", ""),
                                         nominal=await _nilai_retur(
                                             existing, payload.roll_qty_overrides if qflow.is_qc2(existing) else None),
                                         pengaju=[existing.get("created_by_id"), existing.get("created_by")])
    await _need_evidence(existing, "approve")
    # G6-C — lewat batas: alasan & wewenang diperiksa sebelum putusan roll ikut tersimpan.
    from services import return_exception_service as rex
    lewat_batas = await rex.periksa_batas(existing, payload.window_reason, [d.dict() for d in payload.roll_decisions], user)
    if payload.roll_decisions:   # terima/tolak per roll di langkah ACC yang sama
        if not await has_permission(user, "sales_return", "decide_rolls"):
            from dependencies import denied   # PR-T6 (Z6)
            raise denied([("sales_return", "decide_rolls")])
        from services.return_rolls_service import decide_rolls
        try:
            existing = await decide_rolls(existing, [d.dict() for d in payload.roll_decisions], user)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        await audit(user.get("name", ""), "sales_return_roll_decisions", "sales_return", return_id,
                    {"rolls": [d.dict() for d in payload.roll_decisions]})
        if existing.get("status") == st.REJECTED:   # semua roll ditolak → tidak ada yang disetujui
            return existing
    from services.return_qc2_approval import before_approve   # RQC — tanda & perkiraan qc2 (retur lama: tetap)
    existing = await before_approve(existing, ack_flags=payload.ack_flags, ack_note=payload.ack_note,
                                    roll_qty_overrides=payload.roll_qty_overrides, actor=user)
    try:
        if lewat_batas:
            exc = await rex.catat_batas(existing, payload.window_reason, user)
            await audit(user.get("name", ""), "sales_return_exception_decided", "sales_return", return_id,
                        {"exception_id": exc["id"], "approve": True, "note": payload.window_reason})
        doc = await return_service.approve_return(
            return_id=return_id,
            approved_by=user.get("name", user.get("email", "")),
            notes=payload.notes,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_approved", "sales_return", return_id,
                {"notes": payload.notes})
    # 23 Okt (keputusan pemilik) — SPK QC retur LAHIR OTOMATIS saat ACC: satu baris per roll yang disetujui,
    # belum ditugaskan (Kepala QC/gudang menugaskan dari layar retur atau papan SPK). Gagal terbit tidak
    # menggagalkan ACC — layar retur menawarkan "Terbitkan SPK QC".
    try:
        doc = await ensure_return_spk(doc, user) or doc
    except Exception as exc:  # noqa: BLE001
        logger.warning("[approve_return] SPK QC otomatis gagal untuk %s: %s", doc.get("number"), exc)
    from services import kabar_retur
    await kabar_retur.perlu_dijemput(doc, user)   # G4-B — pengatur pengiriman menjadwalkan sopirnya
    return doc


async def ensure_return_spk(ret: Dict[str, Any], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """SPK `return_customer` untuk retur yang sudah disetujui (idempotent: SPK terbuka yang ada dipakai)."""
    from services import inspection_service as ins
    if ret.get("status") not in ("approved", "inspecting"):
        return None
    if await ins.spk_for_ref(ins.KIND_RETURN_CUSTOMER, ret["id"], ins.OPEN_STATUSES):
        return None
    await ins.create({"kind": ins.KIND_RETURN_CUSTOMER, "ref_doc_id": ret["id"],
                      "remark": f"Otomatis saat ACC retur {ret.get('number', '')}"}, actor, ret.get("entity_id", ""))
    fresh = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0})
    return fresh


@router.post("/sales-returns/{return_id}/spk")
async def create_return_spk(return_id: str, request: Request) -> Dict[str, Any]:
    """23 Okt — terbitkan SPK QC untuk retur disetujui yang belum punya SPK (retur lama / SPK otomatis gagal)."""
    user = await require_any_permission(request, [("inspection", "create"), ("sales_return", "approve")])
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    await owner_scope.pagari(existing, "sales_returns", ctx)
    from services import inspection_service as ins
    try:
        out = await ensure_return_spk(existing, user)
    except ins.InspectionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if out is None:
        raise HTTPException(status_code=400, detail="Retur ini sudah punya SPK QC yang berjalan, atau belum disetujui.")
    await audit(user.get("name", ""), "sales_return_spk_created", "sales_return", return_id,
                {"inspection_number": out.get("inspection_number", "")})
    return out


# ─── INSPECT (WAJIB) : approved → inspecting → inspected ─────────────────────

# F-11 (uji pra-UAT 2026-10-21) — QC retur dikerjakan petugas QC (`qc.inspect`), bukan hanya
# pemegang `sales_return.update`; keputusan uang tetap `sales_return.approve` di /settle.
QC_RETURN_PERMS = [("sales_return", "update"), ("qc", "inspect")]


@router.post("/sales-returns/{return_id}/inspect/start")
async def start_inspection(return_id: str, request: Request) -> Dict[str, Any]:
    user = await require_any_permission(request, QC_RETURN_PERMS)
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    await wajib_barang_retur(ctx, existing, "memeriksa barang retur di gudang ini")   # G3-A
    qflow.tolak_jalur_lama(existing, qflow.PETUNJUK_QC)   # RQC
    try:
        doc = await return_service.start_inspection(return_id, user.get("name", user.get("email", "")))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_inspect_started", "sales_return", return_id, {})
    return opv.strip_money(doc) if await opv.is_operator(user) else doc


@router.post("/sales-returns/{return_id}/inspect/complete")
async def complete_inspection(
    return_id: str, request: Request, payload: ReturnInspectComplete = ReturnInspectComplete(),
) -> Dict[str, Any]:
    user = await require_any_permission(request, QC_RETURN_PERMS)
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    await wajib_barang_retur(ctx, existing, "memeriksa barang retur di gudang ini")   # G3-A
    qflow.tolak_jalur_lama(existing, qflow.PETUNJUK_QC)   # RQC
    await _need_evidence(existing, "inspect")
    try:   # F-12 — gerbang penerimaan barang dijaga di service (mulai & selesai QC)
        doc = await return_service.complete_inspection(
            return_id, user.get("name", user.get("email", "")),
            inspections=[i.dict() for i in payload.inspections], notes=payload.notes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_inspected", "sales_return", return_id,
                {"items": len(payload.inspections)})
    return opv.strip_money(doc) if await opv.is_operator(user) else doc


# ─── FASE I — MILESTONE PERJALANAN RETUR (lembar pemilik) ───────────────────

class ReturnShipmentIn(BaseModel):
    method: str                      # pickup_fleet | customer_courier | customer_dropoff
    courier: str = ""
    tracking_no: str = ""
    driver: str = ""
    vehicle: str = ""
    scheduled_at: str = ""
    shipped: bool = False            # True = barang SUDAH dikirim/dijemput (tonggak ditandai)
    shipped_at: str = ""
    note: str = ""


@router.put("/sales-returns/{return_id}/return-shipment")
async def put_return_shipment(return_id: str, payload: ReturnShipmentIn, request: Request) -> Dict[str, Any]:
    """23 Okt — tahap Pengembalian barang: cara & waktu barang kembali (Sales/Admin Sales atau Gudang)."""
    user = await require_any_permission(request, [("sales_return", "update"), ("wms", "scan")])
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    await owner_scope.pagari(existing, "sales_returns", ctx)
    qflow.tolak_jalur_lama(existing, qflow.PETUNJUK_KIRIM)   # RQC
    try:
        doc = await return_service.record_return_shipment(return_id, payload.dict(), user.get("name", user.get("email", "")))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_shipment", "sales_return", return_id, payload.dict())
    return doc


@router.post("/sales-returns/{return_id}/milestone")
async def mark_return_milestone(
    return_id: str, request: Request, payload: ReturnMilestoneInput,
) -> Dict[str, Any]:
    """Tandai SJ Kirim Toko · Kirim ke pelanggan · Barang sampai.

    Izin `update` (bukan `approve`): ini pencatatan pekerjaan gudang/admin, bukan
    keputusan. Karena itu ia juga TIDAK terdaftar di `approval_backlog_service.QUEUES`.

    G3-B — barang lama TANPA nomor roll tidak bisa dipindai, jadi kedatangannya dicatat di sini oleh petugas gudang dengan
    izin yang sama dengan pindai terima retur (`wms.scan`, F-11), sekali saja. Retur yang punya roll bernomor (walau
    sebagian) tetap lewat pindai, dan membetulkan tanggal yang sudah tercatat tetap izin `update`.
    """
    existing = await db.sales_returns.find_one({"id": return_id})
    barang = (existing or {}).get("items") or []
    tanpa_roll = bool(barang) and not any(i.get("roll_ids") for i in barang)
    kedatangan = (tanpa_roll and payload.milestone in ("shipped_to_store", "goods_arrived")
                  and not existing.get(f"{payload.milestone}_at"))
    user = await require_any_permission(request, [("sales_return", "update")] + ([("wms", "scan")] if kedatangan else []))
    ctx = await entity_ctx(request)
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    qflow.tolak_jalur_lama(existing, qflow.PETUNJUK_KIRIM)   # RQC
    try:
        doc = await return_service.mark_milestone(
            return_id, payload.milestone, user.get("name", user.get("email", "")),
            at=payload.at, note=payload.note)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_milestone", "sales_return", return_id,
                {"milestone": payload.milestone, "at": payload.at or "sekarang"})
    return doc


@router.post("/sales-returns/{return_id}/complaint")
async def set_return_complaint(
    return_id: str, request: Request, payload: ReturnComplaintInput,
) -> Dict[str, Any]:
    """Isi/ubah SEBAB keluhan pada retur yang sudah ada.

    Ada terpisah dari `POST /sales-returns` karena kenyataan lapangan: sebab keluhan
    sering baru jelas SETELAH barang sampai dan dilihat. Memaksanya diisi saat
    membuat dokumen akan menghasilkan kode "lain" untuk hampir semua retur — angka
    yang ada tetapi tidak berarti.
    """
    user = await require_permission(request, "sales_return", "update")
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    try:
        doc = await return_service.set_complaint(
            return_id, payload.complaint_code, payload.complaint_note,
            user.get("name", user.get("email", "")))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_complaint_set", "sales_return",
                return_id, {"complaint_code": payload.complaint_code})
    return doc


async def _need_evidence(doc: Dict[str, Any], stage: str) -> None:
    try:
        await evidence.assert_evidence(doc, stage)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/sales-returns/meta/evidence-policy")
async def evidence_policy(request: Request) -> Dict[str, Any]:
    """L08 LN-080-T03 — tahap yang mewajibkan bukti untuk badan usaha aktif."""
    await require_any_permission(request, opv.READ_PERMS)   # F-11-layar — juga dibaca layar Gudang/QC
    ctx = await entity_ctx(request)
    return {"required": await evidence.policy(ctx.active_entity_id), "stages": evidence.STAGES}


@router.get("/sales-returns/meta/complaint-reasons")
async def return_complaint_reasons(request: Request) -> Dict[str, Any]:
    """Kosakata SEBAB keluhan yang BERLAKU untuk badan usaha aktif.

    Layar tidak boleh menyusun daftarnya sendiri: kode keluhan bisa ditambah pemilik
    lewat Master Data, dan daftar hardcode di layar akan menampilkan kode mentah.
    """
    await require_any_permission(request, opv.READ_PERMS)   # F-11-layar — juga dibaca layar Gudang/QC
    ctx = await entity_ctx(request)
    from services import master_registry as mr
    return {"items": await mr.complaint_reason_options(ctx.active_entity_id or ""),
            "milestones": [{"value": k, "label": v[1]}
                           for k, v in return_service.RETURN_MILESTONES.items()]}


# ─── SETTLE : inspected → refund/credit/nego settled (4 outcome, partial) ────

@router.post("/sales-returns/{return_id}/settle")
async def settle_return(
    return_id: str, request: Request, payload: SalesReturnSettle,
) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "approve")
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    qflow.tolak_jalur_lama(existing, qflow.PETUNJUK_UANG)   # RQC
    await _need_evidence(existing, "settle")
    # L08 LN-081-T02 — keputusan final (refund/kompensasi) hanya sesudah QC; percobaan yang
    # ditolak tetap terekam (siapa, izin apa, bukti keputusan apa).
    comp_lines = (existing.get("compensation") or {}).get("lines") or []
    photo_discount = (payload.outcome == "nego" and (existing.get("compensation") or {}).get("status") == "decided"
                      and comp_lines and all(x["kind"] == "discount" and x.get("evidence_ids") for x in comp_lines)
                      and existing.get("status") == "approved")   # KLR-06 — diskon dari foto/video tanpa QC fisik
    if existing.get("status") != "inspected" and not photo_discount:
        await audit(user.get("name", ""), "sales_return_settle_blocked", "sales_return", return_id,
                    {"status": existing.get("status"), "outcome": payload.outcome,
                     "permission": "sales_return.approve", "decision_note": payload.decision_note})
        raise HTTPException(status_code=400, detail=(
            "Keputusan akhir (refund / saldo pelanggan / nego) baru bisa diambil sesudah QC selesai. "
            f"Status retur sekarang: {existing.get('status')}."))
    # PK-37 (K-03) — PERIKSA periode buku hari ini (nota kredit, stok, kas retur) sebelum ada yang ditulis.
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(existing.get("entity_id") or ctx.active_entity_id, None, jenis="nota kredit retur")
    from services import return_exception_service as rex
    try:
        await rex.assert_settle_allowed(existing, payload.outcome)
    except ValueError as e:
        await audit(user.get("name", ""), "sales_return_settle_blocked", "sales_return", return_id,
                    {"reason": str(e), "outcome": payload.outcome})
        raise HTTPException(status_code=409, detail=str(e))
    try:
        cond_decision = rex.condition_decision(existing, payload.decision_note, user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    try:
        journey.assert_settle_location(existing, payload.return_warehouse_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if payload.return_warehouse_id:   # E4.1 — barang retur masuk ke gudang yang sah
        from services import warehouse_scope_service as whscope
        await whscope.assert_usable(payload.return_warehouse_id,
                                   "all" if ctx.lintas_pt_gudang else existing.get("entity_id") or ctx.active_entity_id,
                                   action="menerima barang retur di sini",
                                   field_label="Gudang retur")
    if payload.outcome == st.OUTCOME_NEGO and not (payload.payout or "").strip():
        try:   # UAT 23 Okt — "kurangi piutang SO asal" tidak boleh melebihi sisa tagihan SO asal
            chk = await return_service.preview_settlement(return_id, payload.outcome, [d.dict() for d in payload.item_decisions])
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        if chk.get("problem"):
            raise HTTPException(status_code=409, detail=chk["problem"])
    if payload.exchange:
        if payload.outcome != st.OUTCOME_STORE_CREDIT:
            raise HTTPException(status_code=400, detail="Tukar barang diselesaikan sebagai Saldo pelanggan (dipakai pesanan pengganti).")
        _exchange_allowed(existing)
    try:
        doc = await return_service.settle_return(
            return_id, user.get("name", user.get("email", "")),
            outcome=payload.outcome,
            item_decisions=[d.dict() for d in payload.item_decisions],
            notes=payload.notes,
            return_warehouse_id=payload.return_warehouse_id,
            refund_account_code=payload.refund_account_code,
            nego_payout=(payload.payout or "").strip(),
            refund_account_id=getattr(payload, "refund_account_id", "") or "")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    decision = {"by": user.get("name", user.get("email", "")), "role": user.get("role", ""),
                "permission": "sales_return.approve", "at": now_iso(), "outcome": payload.outcome,
                "note": (payload.decision_note or "").strip(),
                "attachment_ids": list(payload.decision_attachment_ids or [])}
    if cond_decision:
        decision["condition_decision"] = cond_decision
    if payload.exchange and existing.get("return_type") != "penggantian":
        change = {"from": existing.get("return_type", ""), "to": "penggantian", "by": user.get("name", ""),
                  "at": now_iso(), "reason": "Keputusan tukar barang saat penyelesaian"}
        await db.sales_returns.update_one({"id": return_id}, {"$set": {"return_type": "penggantian"},
                                                             "$push": {"return_type_history": change}})
        if doc.get("credit_note_id"):
            await db.credit_notes.update_one({"id": doc["credit_note_id"]}, {"$set": {"return_type": "penggantian"}})
        doc["return_type"] = "penggantian"
        decision["exchange"] = change
    if existing.get("logistics_costs"):
        decision["logistics_costs"] = existing["logistics_costs"]   # KLR-11 — snapshot penanggung ongkir
    await db.sales_returns.update_one({"id": return_id}, {"$set": {"decision": decision}})
    doc["decision"] = decision
    if photo_discount:   # UAT 23 Okt — SPK QC retur yang lahir saat ACC tidak lagi menggantung di papan QC
        from services import inspection_service as ins
        await ins.close_unneeded_return_spk(return_id, user, "Diselesaikan diskon dari foto/video — barang tidak kembali, "
                                                             "QC fisik tidak diperlukan")
    await audit(user.get("name", ""), "sales_return_settled", "sales_return", return_id,
                {"outcome": payload.outcome, "decision_note": decision["note"],
                 "return_warehouse_id": payload.return_warehouse_id})
    return doc


# ─── UAT 23 Okt — PENYELESAIAN PER ROLL (outcome campuran, boleh bertahap) ────────

class RollDecisionIn(BaseModel):
    roll_id: str
    outcome: str = ""          # refund | store_credit | exchange | cutloss | discount | reject | "" (belum diputus)


class RollSettleIn(BaseModel):
    rolls: List[RollDecisionIn] = []
    payout: str = ""           # kompensasi cutloss/diskon: store_credit | refund | "" (kurangi piutang SO asal)
    refund_account_code: str = ""
    refund_account_id: str = ""   # PK-20 — rekening penerima refund tunai; kosong = rekening tunggal PT
    decision_note: str = ""
    notes: str = ""
    decision_attachment_ids: List[str] = []


class RollSettleCompleteIn(BaseModel):
    """G6-C — "Lengkapi": rekening hanya dipakai bila sesudah dinilai ulang ada uang yang harus dikembalikan tunai."""
    refund_account_id: str = ""


class RollBackShipmentIn(BaseModel):
    roll_ids: List[str] = []


#: RQC-FIX 6a — field biaya per roll di rencana penyelesaian (HPP, biaya satuan nota kredit qc2)
ROLL_COST_KEYS = ("cogs", "unit_cost", "base_unit_cost")


def _hide_cost(out: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    if (user.get("role") or "") in COST_SAFE_ROLES:   # S-10 — HPP hanya untuk pemegang `costing.view` (PR-T2)
        return out
    out = dict(out)
    out["journal"] = [ln for ln in out.get("journal") or [] if not ln.get("cost")]
    out.pop("cogs_amount", None)
    for key in ("rolls", "lines"):
        out[key] = [{k: v for k, v in r.items() if k != "cogs"} for r in out.get(key) or []]
    for k in ("cogs_stock", "cogs_transit"):   # RQC-T4 — pembagian HPP & biaya nota per roll retur qc2
        out.pop(k, None)
    out["rolls"] = [{k: v for k, v in r.items() if k not in ("unit_cost", "base_unit_cost")} for r in out["rolls"]]
    out["cost_hidden"] = True
    return out


async def _izin_uang(request: Request, return_id: str) -> Dict[str, Any]:
    """RQC-T4 — gerbang pertama penyelesaian per roll: salah satu izin (`approve` retur lama, `post` retur qc2). Ditolak →
    kalimat & header izin alur retur itu (retur lama: persis seperti sebelum RQC; spec §11 M6)."""
    try:
        return await require_any_permission(request, qflow.IZIN_UANG)
    except HTTPException as e:
        if e.status_code != 403:
            raise
        raise qflow.tolak_izin_uang(await db.sales_returns.find_one({"id": return_id}, {"_id": 0, "flow": 1}))


async def _roll_ret(return_id: str, request: Request) -> Dict[str, Any]:
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    await owner_scope.pagari(ret, "sales_returns", await entity_ctx(request))
    return ret


@router.get("/sales-returns/{return_id}/roll-settlement")
async def roll_settlement_state(return_id: str, request: Request) -> Dict[str, Any]:
    """Roll klaim + outcome yang sah saat ini + riwayat penyelesaian per roll."""
    user = await require_permission(request, "sales_return", "view")
    from services import return_roll_settlement_service as rrs
    ret = await _roll_ret(return_id, request)
    # RQC-FIX 6a (S-10) — HPP per roll (`cogs`, biaya satuan nota qc2) hanya untuk pemegang `costing.view`
    biaya = (user.get("role") or "") in COST_SAFE_ROLES
    events = [{k: e.get(k) for k in ("id", "seq", "status", "at", "by", "decision_note", "payout",
                                     "credit_note_id", "credit_note_number")}
              | {"rolls": [r if biaya else {k: v for k, v in r.items() if k not in ROLL_COST_KEYS}
                           for r in (e.get("plan") or {}).get("rolls", [])],
                 "gross_amount": (e.get("plan") or {}).get("gross_amount", 0),
                 "split": (e.get("plan") or {}).get("split", [])}
              for e in ret.get("settlements") or []]
    out = {"mode": rrs.is_roll_mode(ret), "status": ret.get("status"), "rows": await rrs.roll_rows(ret),
           "settlements": events, "exchange_pending": bool(ret.get("exchange_pending")),
           "outcomes": [{"value": k, "label": v["label"]} for k, v in rrs.OUTCOMES.items()]}
    if not biaya:
        out["cost_hidden"] = True
    return out


@router.post("/sales-returns/{return_id}/roll-settlement/preview")
async def roll_settlement_preview(return_id: str, payload: RollSettleIn, request: Request) -> Dict[str, Any]:
    user = await _izin_uang(request, return_id)   # RQC-T4 — qc2: post · alur lama: approve
    from services import return_roll_settlement_service as rrs
    ret = await _roll_ret(return_id, request)
    await qflow.wajib_izin_uang(ret, user)   # RQC-T4
    try:
        out = await rrs.plan_event(ret, [d.dict() for d in payload.rolls], (payload.payout or "").strip(),
                                   payload.refund_account_code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    from services import return_exception_service as rex
    try:
        await rex.assert_settle_allowed(ret, st.OUTCOME_REFUND)   # batas waktu klaim
        out["blocked"] = out.get("problem", "")
    except ValueError as e:
        out["blocked"] = str(e)
    return _hide_cost(out, user)


@router.post("/sales-returns/{return_id}/roll-settlement")
async def roll_settlement_execute(return_id: str, payload: RollSettleIn, request: Request) -> Dict[str, Any]:
    user = await _izin_uang(request, return_id)   # RQC-T4 — qc2: post · alur lama: approve
    from services import return_roll_settlement_service as rrs
    from services import return_exception_service as rex
    ret = await _roll_ret(return_id, request)
    await qflow.wajib_izin_uang(ret, user)   # RQC-T4
    await _need_evidence(ret, "settle")
    # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum penyelesaian per roll dicatat.
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(ret.get("entity_id") or "", None, jenis="nota kredit retur")
    try:
        await rex.assert_settle_allowed(ret, st.OUTCOME_REFUND)
        cond = (qflow.kondisi_dari_ack(ret) if qflow.is_qc2(ret)   # RQC-T4 — qc2: kondisi sudah diputus saat ACC
                else rex.condition_decision(ret, payload.decision_note, user))
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    try:
        doc = await rrs.execute(return_id, [d.dict() for d in payload.rolls], user, payout=(payload.payout or "").strip(),
                                refund_account_code=payload.refund_account_code, decision_note=payload.decision_note,
                                notes=payload.notes, attachment_ids=payload.decision_attachment_ids,
                                refund_account_id=payload.refund_account_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if cond:
        await db.sales_returns.update_one({"id": return_id}, {"$set": {"decision.condition_decision": cond}})
    ev = (doc.get("settlements") or [{}])[-1]
    await audit(user.get("name", ""), "sales_return_roll_settled", "sales_return", return_id,
                {"seq": ev.get("seq"), "credit_note": ev.get("credit_note_number"), "decision_note": payload.decision_note,
                 "rolls": [{"roll_id": d.roll_id, "outcome": d.outcome} for d in payload.rolls if d.outcome]})
    return doc


@router.post("/sales-returns/{return_id}/roll-settlement/{settlement_id}/complete")
async def roll_settlement_complete(return_id: str, settlement_id: str, request: Request,
                                   payload: RollSettleCompleteIn = RollSettleCompleteIn()) -> Dict[str, Any]:
    user = await _izin_uang(request, return_id)   # RQC-T4 — qc2: post · alur lama: approve
    from services import return_roll_settlement_service as rrs
    _r = await _roll_ret(return_id, request)
    await qflow.wajib_izin_uang(_r, user)   # RQC-T4
    from services.book_date import periksa_periode_dokumen_409   # PK-37 (K-03) — melengkapi = jurnal yang tertunda
    await periksa_periode_dokumen_409(_r.get("entity_id") or "", None, jenis="nota kredit retur")
    try:
        doc = await rrs.complete(return_id, settlement_id, user, refund_account_id=payload.refund_account_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_roll_settle_completed", "sales_return", return_id, {"settlement_id": settlement_id})
    return doc


@router.post("/sales-returns/{return_id}/roll-settlement/back-shipment")
async def roll_settlement_back_shipment(return_id: str, payload: RollBackShipmentIn, request: Request) -> Dict[str, Any]:
    """Surat jalan pengembalian roll Diskon / Tolak klaim yang sempat diterima gudang ke pelanggan."""
    user = await require_any_permission(request, [("sales_return", "update"), ("wms", "scan")])
    from services import return_roll_settlement_service as rrs
    ret = await _roll_ret(return_id, request)
    # RQC-FIX I2 — retur qc2: roll Diskon yang dipegang KN kembali lewat pindai `returned` (penulis tunggal
    # `roll_locations` + tahap barang), bukan surat jalan kedua.
    qflow.tolak_jalur_lama(ret, qflow.PETUNJUK_KEMBALI)
    try:
        out = await rrs.back_shipment(ret, payload.roll_ids, user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_back_shipment", "sales_return", return_id,
                {"shipment_no": out.get("shipment_no"), "rolls": [r["roll_no"] for r in out.get("rolls") or []]})
    return out


def _exchange_allowed(ret: Dict[str, Any]) -> None:
    """Tukar barang = retur tipe penggantian: hanya bila kebijakan retur dokumen ini mengizinkannya."""
    allowed = (ret.get("policy_snapshot") or {}).get("allowed_return_types")
    if allowed and "penggantian" not in allowed:
        raise HTTPException(status_code=409, detail="Kebijakan retur pelanggan ini tidak mengizinkan tukar barang (penggantian).")


@router.post("/sales-returns/{return_id}/settle-preview")
async def settle_preview(return_id: str, request: Request, payload: SalesReturnSettle) -> Dict[str, Any]:
    """23 Okt — angka keputusan SEBELUM diselesaikan (Nota Kredit, pembagian, jurnal); tidak menulis apa pun."""
    user = await require_permission(request, "sales_return", "approve")
    existing = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    await owner_scope.pagari(existing, "sales_returns", await entity_ctx(request))
    qflow.tolak_jalur_lama(existing, qflow.PETUNJUK_UANG)   # RQC
    if existing.get("status") in st.TERMINAL_STATES:
        raise HTTPException(status_code=400, detail="Retur sudah selesai — angka resminya ada di Nota Kredit.")
    try:
        out = await return_service.preview_settlement(
            return_id, payload.outcome, [d.dict() for d in payload.item_decisions],
            nego_payout=(payload.payout or "").strip(), refund_account_code=payload.refund_account_code,
            refund_account_id=payload.refund_account_id)   # Kas & Bank 1 — akun kas = sub-akun rekening pilihan layar
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    from services import return_exception_service as rex
    try:
        await rex.assert_settle_allowed(existing, payload.outcome)
        out["blocked"] = ""
    except ValueError as e:
        out["blocked"] = str(e)
    if not out["blocked"] and out.get("problem"):
        out["blocked"] = out["problem"]
    if payload.exchange:
        try:
            _exchange_allowed(existing)
        except HTTPException as e:
            out["blocked"] = e.detail
    if (user.get("role") or "") not in COST_SAFE_ROLES:   # S-10 — HPP hanya untuk pemegang `costing.view` (PR-T2)
        out["journal"] = [ln for ln in out["journal"] if not ln.get("cost")]
        out.pop("cogs_amount", None)
        out["cost_hidden"] = True
    return out


# ─── R5.4 — REVERSAL / KOREKSI settle (settled → cancelled, GL-safe) ─────────

@router.post("/sales-returns/{return_id}/reverse")
async def reverse_return_settlement(
    return_id: str, request: Request,
    payload: SalesReturnDecision = SalesReturnDecision(),
) -> Dict[str, Any]:
    """R5.4 — Batalkan/koreksi retur yang sudah settled: balik JE, hapus roll restock,
    void refund kas & entri store credit, void Credit Note; retur → cancelled (append-only)."""
    user = await _izin_uang(request, return_id)   # RQC-T5 — qc2: koreksi Finance = `post` · alur lama: `approve`
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    await qflow.wajib_izin_uang(existing or {}, user)   # RQC-T5 — lama / tidak ada: `approve` + teks 403 lama
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    try:
        doc = await return_service.reverse_settlement(
            return_id, user.get("name", user.get("email", "")), reason=payload.notes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    from services import jemput_niat
    await jemput_niat.lepas_jadwal(return_id, user)   # G4-B — yang masih terjadwal dijemput keluar dari perjalanannya
    await audit(user.get("name", ""), "sales_return_reversed", "sales_return", return_id,
                {"reason": payload.notes,
                 "reversal_jes": (doc.get("_reversal_summary") or {}).get("reversal_jes", 0)})
    return doc


# ─── R5.4b — REVERSAL WRITE-OFF (un-scrap) roll retur karantina ──────────────

class WriteoffReversalInput(BaseModel):
    """Body reversal write-off: roll_ids opsional (kosong = semua roll scrap retur ini)."""
    roll_ids: Optional[List[str]] = None
    reason: Optional[str] = ""


@router.post("/sales-returns/{return_id}/reverse-writeoff")
async def reverse_return_writeoff(
    return_id: str, request: Request,
    payload: WriteoffReversalInput = WriteoffReversalInput(),
) -> Dict[str, Any]:
    """R5.4b — Batalkan write-off (scrap) roll retur & kembalikan roll fisik ke stok:
    balik jurnal write-off (Dr 1-1300/Cr 5-9500), roll damaged → available, rebuild balance.
    Hanya admin/manager (permission sales_return:approve). Append-only & idempotent."""
    user = await require_permission(request, "sales_return", "approve")
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    try:
        doc = await return_service.reverse_writeoff(
            return_id, actor=user.get("name", user.get("email", "")),
            roll_ids=payload.roll_ids, reason=payload.reason or "")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_writeoff_reversed", "sales_return", return_id,
                {"reason": payload.reason,
                 "rolls": (doc.get("_writeoff_reversal_summary") or {}).get("rolls", 0),
                 "amount": (doc.get("_writeoff_reversal_summary") or {}).get("amount", 0)})
    return doc


# ─── QUARANTINE (R2) : list + release/approve roll retur ─────────────────────

@router.get("/sales-returns/{return_id}/quarantine")
async def list_quarantine_rolls(return_id: str, request: Request) -> List[Dict[str, Any]]:
    await require_permission(request, "sales_return", "view")
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    return await return_service.get_return_quarantine_rolls(return_id)


@router.post("/sales-returns/{return_id}/quarantine/release")
async def release_quarantine(
    return_id: str, request: Request, payload: QuarantineReleaseInput = QuarantineReleaseInput(),
) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "approve")
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    qflow.tolak_jalur_lama(existing, qflow.PETUNJUK_NASIB)   # RQC
    try:
        doc = await return_service.release_quarantine(
            return_id, user.get("name", user.get("email", "")),
            decisions=[d.dict() for d in payload.decisions], notes=payload.notes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_quarantine_released", "sales_return", return_id,
                {"decisions": len(payload.decisions)})
    return doc


# ─── FASE E-9 (E9.6) — JEJAK RANTAI RETUR ────────────────────────────────────

@router.get("/returns/chain/{doc_id}")
async def return_chain(doc_id: str, request: Request) -> Dict[str, Any]:
    """Rantai retur utuh: retur pelanggan → retur antar-PT → retur beli / disimpan.

    Menerima id retur MANA PUN dari ketiganya (jadi tidak ada jalan buntu: dari
    dokumen apa pun pengguna melihat rantai yang sama).

    Izin sengaja "salah satu dari" tiga domain retur: pemegang retur BELI (gudang /
    pembelian) tidak punya `sales_return.view`, dan kalau izinnya dipaksa ke satu
    domain saja mereka justru 403 di rantai dokumennya sendiri. Isi yang bukan milik
    badan usaha pembaca diringkas oleh `return_chain_service` (aturan E5.3).
    """
    user = await require_any_permission(request, [("sales_return", "view"),
                                                 ("purchase_return", "view"),
                                                 ("interco", "view")])
    ctx = await entity_ctx(request)
    from services import return_chain_service as _chain
    akar = await _chain.retur_pelanggan(doc_id)   # G1-E — rantai memuat isi retur pelanggannya: pagar pemilik yang sama
    if akar:
        await owner_scope.pagari_dokumen(user, "sales_returns", akar)
    try:
        beli = await db.purchase_returns.find_one({"id": doc_id}, {"_id": 0})
        return await _chain.chain(doc_id, viewer_entity_ids=await pt_pembaca(   # PT penugasan pembaca; G3-A: + gudangnya
            ctx, ("sales_returns", akar), ("purchase_returns", beli)),
                                  cross_entity=bool(ctx.is_cross_entity))
    except _chain.ChainForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


# ─── R3 — CROSS-ENTITY: pindah kepemilikan roll retur (inter-entity, GL-safe) ─

@router.post("/sales-returns/{return_id}/rolls/{roll_id}/transfer-ownership")
async def transfer_roll_ownership(
    return_id: str, roll_id: str, request: Request,
    payload: RollOwnershipTransferInput = None,
) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "approve")
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    if payload is None or not payload.dest_entity_id:
        raise HTTPException(status_code=400, detail="Entitas tujuan (dest_entity_id) wajib diisi")
    try:
        result = await return_service.transfer_return_roll_ownership(
            return_id, roll_id, payload.dest_entity_id,
            user.get("name", user.get("email", "")), notes=payload.notes)
    except HTTPException:
        raise   # 409 SAGA_IN_PROGRESS dari klaim atomik diteruskan apa adanya
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_roll_ownership_transferred", "sales_return", return_id,
                {"roll_id": roll_id, "to_entity": payload.dest_entity_id,
                 "transfer_id": result.get("transfer_id"), "je_posted": result.get("je", {}).get("posted")})
    return result


# ─── R4 — Chain: buat Retur Beli dari Retur Jual ─────────────────────────────

@router.post("/sales-returns/{return_id}/create-purchase-return")
async def create_purchase_return_from_sales_return(
    return_id: str, request: Request,
    payload: SalesToPurchaseReturnInput = SalesToPurchaseReturnInput(),
) -> Dict[str, Any]:
    """Teruskan barang cacat dari retur jual (roll karantina/available) sebagai retur ke SUPPLIER.
    Menghormati kebijakan impor (§J): impor & tak-returnable → 400 (rekomendasi regrade + jual lokal)."""
    user = await require_permission(request, "purchase_return", "create")
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    # RQC-FIX Minor 3 — retur qc2: barang ke pemasok hanya lewat nasib QC → Klaim Pemasok (meneruskan klaim memanggil
    # layanan yang sama langsung). Pintu lama ini dulu meloloskan roll bernilai sebelum QC/nasib → nasib & pembalikan buntu.
    qflow.tolak_jalur_lama(existing, qflow.PETUNJUK_KLAIM)
    from services import purchase_return_service as pr_svc
    if payload.warehouse_id:   # E4.1 — roll cacat keluar dari gudang yang sah
        from services import warehouse_scope_service as whscope
        await whscope.assert_usable(payload.warehouse_id,
                                   "all" if ctx.lintas_pt_gudang else existing.get("entity_id") or ctx.active_entity_id,
                                   action="mengembalikan barang dari sini")
    try:
        pr = await pr_svc.create_from_sales_return(
            return_id, actor=user.get("name", user.get("email", "")),
            roll_ids=payload.roll_ids, supplier_id=payload.supplier_id,
            warehouse_id=payload.warehouse_id, reason=payload.reason, notes=payload.notes,
            bypass_import_policy=payload.bypass_import_policy)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_created_from_sales_return", "purchase_return", pr["id"],
                {"sales_return_id": return_id, "purchase_return_number": pr.get("number"),
                 "supplier": pr.get("supplier_name")})
    return pr


# ─── REJECT ──────────────────────────────────────────────────────────────────

@router.post("/sales-returns/{return_id}/reject")
async def reject_return(
    return_id: str,
    request: Request,
    payload: SalesReturnDecision = SalesReturnDecision(),
) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "reject")
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    existing.pop("_id", None)
    await owner_scope.pagari(existing, "sales_returns", ctx)
    from services import ongkir_retur_niat as _ongkir  # GL-01 — jurnal ongkir dibalik saat retur ditolak (G4-B: tahan mati)
    try:
        async with _ongkir.penolakan(existing, f"Retur {existing.get('number', '')} ditolak", user):
            doc = await return_service.reject_return(
                return_id=return_id,
                rejected_by=user.get("name", user.get("email", "")),
                reason=payload.notes,
            )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_rejected", "sales_return", return_id,
                {"reason": payload.notes})
    return doc


@router.post("/sales-returns/{return_id}/cancel-draft")
async def cancel_draft_return(return_id: str, request: Request) -> Dict[str, Any]:
    """Buang retur yang masih draf (belum diajukan; tanpa efek stok/jurnal)."""
    user = await require_permission(request, "sales_return", "update")
    ctx = await entity_ctx(request)
    existing = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    await owner_scope.pagari(existing, "sales_returns", ctx)
    now = now_iso()
    from services import sales_return_transition as _srt   # FIX-6 — CAS + status_history
    _who = user.get("name", user.get("email", ""))
    res = await _srt.transition(return_id, "draft", "cancelled", actor_name=_who, action="cancel_draft",
                                set_fields={"cancelled_at": now, "cancelled_by": _who})
    if not res:
        raise HTTPException(status_code=400, detail="Hanya retur berstatus draf yang bisa dibuang.")
    if qflow.is_qc2(res):   # RQC-T3 — draf dibuang: tahap barang ditulis ulang (penulis tunggal)
        await qflow.refresh_goods_stage(return_id)
    await audit(user.get("name", ""), "sales_return_draft_cancelled", "sales_return", return_id, {})
    return await db.sales_returns.find_one({"id": return_id}, {"_id": 0})


# ─── ATTACHMENTS ─────────────────────────────────────────────────────────────

@router.post("/sales-returns/{return_id}/roll-decisions")
async def roll_decisions(return_id: str, payload: ReturnRollDecisionsIn, request: Request) -> Dict[str, Any]:
    """Terima / tolak roll klaim sebelum ACC (bawaan Manajer & Admin Sales; izin `sales_return.decide_rolls`)."""
    user = await require_permission(request, "sales_return", "decide_rolls")
    existing = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    await owner_scope.pagari(existing, "sales_returns", await entity_ctx(request))
    from services.return_rolls_service import decide_rolls
    try:
        doc = await decide_rolls(existing, [d.dict() for d in payload.decisions], user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_roll_decisions", "sales_return", return_id,
                {"rolls": [d.dict() for d in payload.decisions]})
    return doc


@router.post("/sales-returns/{return_id}/attachments")
async def upload_attachment(
    return_id: str,
    request: Request,
    file: UploadFile = File(...),
    roll_id: str = Form(""),
) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "update")
    doc = await db.sales_returns.find_one({"id": return_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    await owner_scope.pagari(doc, "sales_returns", await entity_ctx(request))
    if doc["status"] in st.TERMINAL_STATES:
        raise HTTPException(status_code=400, detail="Return sudah selesai/ditolak, tidak bisa tambah lampiran")

    roll_id = (roll_id or "").strip()
    if roll_id and roll_id not in {r for it in doc.get("items") or [] for r in (it.get("roll_ids") or [])}:
        raise HTTPException(status_code=400, detail="Foto per roll: roll ini bukan roll klaim retur.")
    data = await file.read()
    content_type = storage.validate_upload(file.filename, file.content_type, len(data), data[:16])
    path = f"sales_returns/{return_id}/{new_id('att')}-{file.filename}"
    result = await storage.put_object(path, data, content_type)

    att = {
        "id":          new_id("att"),
        "filename":    file.filename,
        "url":         result.get("url", ""),
        "path":        path,
        "size":        len(data),
        "content_type":content_type,
        "uploaded_by": user.get("name", ""),
        "uploaded_at": now_iso(),
        "is_deleted":  False,
        "roll_id":     roll_id,     # foto bukti PER ROLL (kosong = bukti dokumen)
    }
    await db.sales_returns.update_one(
        {"id": return_id},
        {"$push": {"attachments": att}, "$set": {"updated_at": now_iso()}}
    )
    await audit(user.get("name", ""), "sales_return_attachment_added", "sales_return", return_id,
                {"filename": file.filename})
    return att


@router.get("/sales-returns/{return_id}/attachments/{att_id}/download")
async def download_attachment(return_id: str, att_id: str, request: Request, download: bool = False):
    # Keputusan owner 2026-10-21 — Gudang/QC (operator F-11-layar) boleh mengunduh FOTO/VIDEO bukti keluhan
    # selama retur di tahap kerja mereka; pagar badan usaha sama dengan detail retur.
    _user, operator = await opv.reader(request)
    ctx = await entity_ctx(request)
    doc = await db.sales_returns.find_one({"id": return_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    doc.pop("_id", None)
    await owner_scope.pagari(doc, "sales_returns", ctx)
    if operator:
        opv.assert_open_for_operator(doc)
    att = next((a for a in (doc.get("attachments") or []) if a.get("id") == att_id and not a.get("is_deleted")), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan")
    if operator:
        opv.assert_operator_download(att)
    from fastapi.responses import Response
    try:
        data, _ = await storage.get_object(att["path"])
    except FileNotFoundError as exc:   # UAT 24 Okt (P17) — berkas hilang dari penyimpanan: 404 jelas, bukan 500
        raise HTTPException(status_code=404, detail="Berkas lampiran tidak ditemukan di penyimpanan.") from exc
    from services.return_attachment_service import kepala_berkas
    return Response(
        content=data,
        media_type=att.get("content_type", "application/octet-stream"),
        headers=kepala_berkas(att, download)   # UAT 24 Okt (P17.2) — foto/video inline
    )


@router.delete("/sales-returns/{return_id}/attachments/{att_id}")
async def delete_attachment(return_id: str, att_id: str, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "update")
    ctx = await entity_ctx(request)
    doc = await db.sales_returns.find_one({"id": return_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Return tidak ditemukan")
    doc.pop("_id", None)
    await owner_scope.pagari(doc, "sales_returns", ctx)
    att = next((a for a in (doc.get("attachments") or [])
                if a.get("id") == att_id and not a.get("is_deleted")), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan")
    await db.sales_returns.update_one(
        {"id": return_id, "attachments.id": att_id},
        {"$set": {"attachments.$.is_deleted": True, "updated_at": now_iso()}}
    )
    await audit(user.get("name", ""), "sales_return_attachment_deleted", "sales_return", return_id,
                {"attachment_id": att_id})
    return {"ok": True}


# ─── RETUR MULTI-LEG — kaki perjalanan fisik terjahit ke dokumen retur ────────
class RelocatePayload(BaseModel):
    to_warehouse_id: str
    note: Optional[str] = ""


class JourneyScanPayload(BaseModel):
    stage: str                 # received | dispatched | arrived
    codes: List[str]           # nomor roll / id / EPC hasil scan
    warehouse_id: str          # gudang tempat scan dilakukan
    to_warehouse_id: str = ""  # wajib untuk dispatched
    carrier: str = ""
    note: str = ""


@router.post("/sales-returns/{return_id}/journey/scan")
async def scan_return_journey(return_id: str, payload: JourneyScanPayload, request: Request) -> Dict[str, Any]:
    """L08 LN-081-T01 — lokasi fisik roll retur berubah hanya lewat scan berdokumen.

    F-11 — yang menscan terima/kirim/tiba adalah petugas gudang (`wms.scan`); pagar gudang per
    badan usaha di bawah tetap berlaku untuk siapa pun yang menscan."""
    user = await require_any_permission(request, [("sales_return", "update"), ("wms", "scan")])
    ctx = await entity_ctx(request)
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    await owner_scope.pagari(ret, "sales_returns", ctx)
    from services import warehouse_scope_service as whscope
    from services.lingkup_gudang import wajib_di_gudang
    await wajib_di_gudang(ctx, payload.warehouse_id, "menscan barang retur di gudang ini")   # G3-A
    ent = "all" if ctx.lintas_pt_gudang else (ret.get("entity_id") or ctx.active_entity_id)
    if payload.stage == "dispatched":
        await whscope.assert_usable(payload.warehouse_id, ent, action="menscan barang retur di sini", field_label="Gudang scan")
    else:   # barang masuk: gudangnya harus melayani PT returnya
        await whscope.assert_melayani(payload.warehouse_id, [ret.get("entity_id") or ctx.active_entity_id],
                                      action="menscan barang retur di sini", field_label="Gudang scan")
    if payload.stage == "dispatched":
        if not payload.to_warehouse_id:
            raise HTTPException(status_code=400, detail="Pilih gudang tujuan pengiriman.")
        await whscope.assert_melayani(payload.to_warehouse_id, [ret.get("entity_id") or ctx.active_entity_id],
                                      action="mengirim barang retur ke sini", field_label="Gudang tujuan")
    try:
        res = await journey.scan(return_id, payload.stage, payload.codes, payload.warehouse_id,
                                 user.get("name", user.get("email", "")), payload.to_warehouse_id,
                                 payload.carrier, payload.note)
    except journey.JourneyConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_journey_scan", "sales_return", return_id,
                {"stage": payload.stage, "doc_no": res["event"]["doc_no"], "rolls": len(res["event"]["roll_ids"])})
    return res


@router.get("/sales-returns/{return_id}/timeline")
async def return_timeline(return_id: str, request: Request) -> Dict[str, Any]:
    """L08 LN-081 — satu timeline, jalur terpisah (izin · masuk · QC · disposisi · uang · pengganti)."""
    _user, operator = await opv.reader(request)
    ctx = await entity_ctx(request)
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    await owner_scope.pagari(ret, "sales_returns", ctx)
    if operator:
        opv.assert_open_for_operator(ret)
    from services import return_timeline_service as tl
    out = await tl.timeline(ret)
    return opv.operator_timeline(out) if operator else out   # F-11-layar — tanpa jalur uang


@router.post("/sales-returns/{return_id}/relocate")
async def relocate_return(return_id: str, payload: RelocatePayload, request: Request) -> Dict[str, Any]:
    """Dinonaktifkan (L08 LN-081): roll tidak boleh berpindah gudang lewat satu klik."""
    await require_permission(request, "sales_return", "update")
    raise HTTPException(status_code=409, detail=(
        "Pindah gudang instan tidak lagi tersedia. Sebelum penyelesaian, gunakan scan Kirim → Tiba "
        "di panel Perjalanan Retur; sesudahnya gunakan Transfer Gudang (kirim → terima)."))

