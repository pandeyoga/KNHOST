"""RFQ / Quotation router — Fase 6.1 (P1 Sourcing).

Koleksi kanonik: `rfqs` (prefix rfq_, nomor RFQ-NNNNN).
Alur: create (PR/manual) → send → quote (per supplier) → compare → award → PO.
Status: draft → open → awarded | cancelled.
"""
from typing import Any, Dict
from fastapi import APIRouter, HTTPException, Request
from db import db
from services import pintu_status
# FASE U — baris RFQ distempel `qty_rolls` di `rfq_service.build_items_from_products()`,
# jadi router ini TIDAK memanggil `dual_qty_service` sendiri (importnya dulu ada di sini
# tanpa pemakai dan terbaca `validate_compliance` sebagai import mati).
from dependencies import require_permission, audit
from core_utils import new_id, now_iso, safe_doc, timeline_entry, rupiah
from entity_scope import entity_ctx, resolve_list_scope, assert_entity_access, resolve_requested_entity
from pagination import halaman_baris, is_paged
from schemas import RFQCreate, RFQQuoteSubmit, RFQAward, RFQDecision
from services.lingkup_gudang import bekerja_per_gudang
from services.rfq_service import (
    ringkas_rfq, urut_rfq,
    next_rfq_number, build_items_from_products, build_suppliers, build_compare,
    supplier_total, award_rfq, OPEN_STATUSES,
)

router = APIRouter(prefix="/api")


async def _get(rfq_id: str) -> Dict[str, Any]:
    d = safe_doc(await db.rfqs.find_one({"id": rfq_id}, {"_id": 0}))
    if not d:
        raise HTTPException(status_code=404, detail="RFQ tidak ditemukan")
    return d


@router.get("/rfqs")
async def list_rfqs(request: Request, entity_id: str = None, status: str = None) -> Any:
    await require_permission(request, "rfq", "view")
    ctx = await entity_ctx(request)
    q: Dict[str, Any] = {}
    halaman = is_paged(request)
    if status and not halaman:
        q["status"] = status
    q = resolve_list_scope("rfqs", q, ctx, entity_id)
    if halaman:
        # Yang siap diputuskan di atas, lalu yang masih berjalan, draf, sisanya; di tiap kelompok yang terbaru dulu.
        rows = urut_rfq([{**safe_doc(d), **ringkas_rfq(d)}
                         for d in await db.rfqs.find(q, {"_id": 0}).sort("created_at", -1).to_list(5000)])
        return halaman_baris(
            request, rows, status=status or "",
            status_dari=lambda r: [r.get("status")] + (["siap"] if r["siap_diputuskan"] else []),
            cari=lambda r: [r.get("rfq_number"), r.get("title"), r.get("pr_number"), *(s.get("supplier_name") for s in r.get("suppliers") or [])])
    docs = await db.rfqs.find(q, {"_id": 0}).sort("created_at", -1).to_list(500)
    return [safe_doc(d) for d in docs]


@router.get("/rfqs/{rfq_id}")
async def get_rfq(rfq_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "rfq", "view")
    ctx = await entity_ctx(request)
    rfq = await _get(rfq_id)
    assert_entity_access(rfq, "rfqs", ctx)
    return {**rfq, **ringkas_rfq(rfq)}


@router.get("/rfqs/{rfq_id}/compare")
async def compare_rfq(rfq_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "rfq", "view")
    rfq = await _get(rfq_id)
    assert_entity_access(rfq, "rfqs", await entity_ctx(request))   # G3 D4-RFQ-02
    from services.harga_beli import aturan
    return build_compare(rfq, await aturan(rfq.get("entity_id") or ""))


@router.post("/rfqs")
async def create_rfq(payload: RFQCreate, request: Request) -> Dict[str, Any]:
    """Buat RFQ dari PR approved (tarik item) atau standalone manual."""
    actor = await require_permission(request, "rfq", "create")
    ctx = await entity_ctx(request)
    entity_id = resolve_requested_entity(ctx, payload.entity_id)
    pr_id, pr_number, pr = "", "", {}
    raw_items = [it.dict() for it in payload.items]

    if payload.source == "pr":
        if not payload.pr_id:
            raise HTTPException(status_code=400, detail="pr_id wajib untuk sumber PR")
        pr = await db.purchase_requisitions.find_one({"id": payload.pr_id}, {"_id": 0})
        if not pr:
            raise HTTPException(status_code=404, detail="PR tidak ditemukan")
        assert_entity_access(pr, "purchase_requisitions", ctx)
        if pr.get("status") != "approved":
            raise HTTPException(status_code=400, detail=f"Hanya PR approved (status: {pr.get('status')})")
        if any(not it.get("product_id") for it in pr.get("items", [])):
            raise HTTPException(status_code=400, detail="PR berisi item non-katalog — tak bisa jadi RFQ otomatis.")
        # G6-A — yang ditenderkan = sisa baris jalur beli (sama dengan realisasi ke PO), bukan jumlah awal PR-nya.
        from services.pr_sourcing_service import sisa_beli
        sisa = await sisa_beli(pr["id"])
        if not sisa:
            raise HTTPException(status_code=400, detail=(
                f"Semua barang {pr['number']} sudah dibeli atau lewat jalur makloon, jadi tidak ada yang perlu ditawarkan."))
        # FASE U — dua satuan ikut turun dari PR (rencana jumlah roll tidak hilang di RFQ).
        raw_items = [{"product_id": it["product_id"], "quantity": q, "pr_line_no": it.get("line_no"),
                      "unit": it.get("unit") or "", "note": it.get("notes", ""), "qty_rolls": rolls,
                      **({"unit_factor": it["unit_factor"],
                          "unit_factor_to": it.get("unit_factor_to", "")}
                         if it.get("unit_factor") else {})} for it, q, rolls in sisa]
        pr_id, pr_number = pr["id"], pr["number"]
        entity_id = pr.get("entity_id") or entity_id

    if not raw_items:
        raise HTTPException(status_code=400, detail="Minimal 1 item dibutuhkan")
    # PP-07 — lokasi dan tanggal butuhnya ikut permintaannya bila tidak diganti; gudangnya gudang penerimaan lokasi itu.
    from services import restock_source_service as rss, site_receiving_service as srs
    ganti = payload.ship_to_site_id or payload.warehouse_id
    tujuan = await srs.resolve_destination(entity_id, payload.ship_to_site_id if ganti else pr.get("ship_to_site_id", ""), payload.warehouse_id if ganti else pr.get("warehouse_id", ""))
    warehouse = tujuan["warehouse"]
    if not pr:   # barang yang biasanya dimakloon: alasannya ditulis di sini, bukan sesudah penawaran terkumpul
        prods = {p["id"]: p async for p in db.products.find({"id": {"$in": [it["product_id"] for it in raw_items]}}, {"_id": 0})}
        try:
            await rss.check_lines([(prods.get(it["product_id"]), "purchase") for it in raw_items], reason=payload.route_reason, entity_id=entity_id, where="RFQ")
        except rss.RestockRouteError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    try:
        items = await build_items_from_products(raw_items, entity_id)
        suppliers = await build_suppliers(payload.supplier_ids, entity_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    now = now_iso()
    actor_name = payload.created_by or actor.get("name", "Admin")
    doc = {
        "id": new_id("rfq"), "rfq_number": await next_rfq_number(entity_id),
        "title": payload.title or (f"RFQ dari {pr_number}" if pr_number else "RFQ Pengadaan"),
        "entity_id": entity_id, "source": payload.source,
        "pr_id": pr_id, "pr_number": pr_number,
        "warehouse_id": warehouse["id"], "warehouse_name": warehouse.get("name", ""),
        "ship_to_site_id": tujuan["site_id"], "ship_to_site_name": tujuan["site_name"], "route_reason": payload.route_reason.strip(),
        "status": "draft", "items": items, "suppliers": suppliers,
        "needed_by_date": payload.needed_by_date or pr.get("needed_by_date") or "", "due_date": payload.due_date or "",
        "notes": payload.notes or "", "award": {},
        "timeline": [timeline_entry("created", "RFQ dibuat",
                     actor_name, f"{len(items)} item · {len(suppliers)} supplier diundang")],
        "created_by": actor_name, "created_by_id": actor.get("id", ""),
        "created_at": now, "updated_at": now,
    }
    from services import line_scope as _lines            # FASE L
    await _lines.stamp_doc(db, doc)
    await db.rfqs.insert_one(doc)
    # P-0 — RFQ yang lahir dari PR menaut PR-nya (dua arah), supaya rantai
    # PO → RFQ → PR → SO tidak terputus di tengah.
    if pr_id:
        from services import doc_refs_service as _refs
        await _refs.safe_link(("rfq", doc["id"]), ("purchase_requisition", pr_id),
                              "parent", note="RFQ dari permintaan pembelian")
    await audit(actor["name"], "rfq_created", "rfq", doc["id"],
                {"number": doc["rfq_number"], "items": len(items), "suppliers": len(suppliers)})
    return safe_doc(doc)


@router.post("/rfqs/{rfq_id}/send")
async def send_rfq(rfq_id: str, request: Request) -> Dict[str, Any]:
    """draft → open (penawaran mulai dikumpulkan)."""
    actor = await require_permission(request, "rfq", "update")
    rfq = await _get(rfq_id)
    assert_entity_access(rfq, "rfqs", await entity_ctx(request))   # G3 D4-RFQ-02
    if rfq["status"] != "draft":
        raise HTTPException(status_code=400, detail=f"Hanya RFQ draft yang bisa dikirim (status: {rfq['status']})")
    await pintu_status.tulis("rfqs", {"id": rfq_id}, {
        "$set": {"status": "open", "updated_at": now_iso()},
        "$push": {"timeline": timeline_entry("open", "RFQ dikirim ke supplier", actor["name"],
                  f"{len(rfq.get('suppliers', []))} supplier")}}, hanya_dari="draft")
    return await _get(rfq_id)


@router.post("/rfqs/{rfq_id}/quote")
async def submit_quote(rfq_id: str, payload: RFQQuoteSubmit, request: Request) -> Dict[str, Any]:
    """Input penawaran 1 supplier (harga per baris). RFQ draft otomatis → open."""
    actor = await require_permission(request, "rfq", "update")
    rfq = await _get(rfq_id)
    assert_entity_access(rfq, "rfqs", await entity_ctx(request))   # G3 D4-RFQ-02
    if rfq["status"] not in OPEN_STATUSES:
        raise HTTPException(status_code=400, detail=f"RFQ {rfq['status']} tidak menerima penawaran")
    sup = next((s for s in rfq.get("suppliers", []) if s["supplier_id"] == payload.supplier_id), None)
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier tidak diundang pada RFQ ini")
    if sup.get("quote_status") == "quoted" and sup.get("quoted_by_id") != actor.get("id") and bekerja_per_gudang(actor):
        # G2-D — harga penawaran ini tidak tampil baginya (`nominal.kembalikan_isian_sendiri`), jadi tidak bisa ia ubah.
        raise HTTPException(status_code=403, detail=(
            f"Penawaran {sup.get('supplier_name') or 'pemasok ini'} dicatat {sup.get('quoted_by') or 'rekan lain'} dan harganya "
            "tidak tampil untuk akun Anda. Minta pencatatnya atau bagian pembelian yang mengubahnya."))

    # G2-D — isian yang tidak dikirim layar tetap seperti yang tersimpan (dulu catatan pemasok hilang saat harganya diubah).
    dikirim, lama = payload.model_fields_set, {ln.get("line_id"): ln for ln in sup.get("lines") or []}
    valid_lines = {it["line_id"] for it in rfq.get("items", [])}
    lines = []
    for ln in payload.lines:
        if ln.line_id not in valid_lines:
            raise HTTPException(status_code=400, detail=f"line_id {ln.line_id} tidak ada di RFQ")
        lines.append({"line_id": ln.line_id, "price": round(float(ln.price or 0), 2),
                      "available": bool(ln.available),
                      "note": (ln.note if "note" in ln.model_fields_set else (lama.get(ln.line_id) or {}).get("note")) or ""})
    lines += [ln for lid, ln in lama.items() if lid in valid_lines and lid not in {x["line_id"] for x in lines}]
    if not any(l["available"] and l["price"] > 0 for l in lines):
        raise HTTPException(status_code=400, detail="Minimal 1 baris dengan harga > 0")

    from services.supplier_service import pajak_pemasok
    bukan_pkp = (await pajak_pemasok(payload.supplier_id, rfq.get("entity_id") or ""))["tercatat"]   # PP-07 — harganya tidak memuat PPN
    sup.update({"lines": lines, "valid_until": (payload.valid_until if "valid_until" in dikirim else sup.get("valid_until")) or "",
                "lead_time_days": int((payload.lead_time_days if "lead_time_days" in dikirim else sup.get("lead_time_days")) or 0),
                "note": (payload.note if "note" in dikirim else sup.get("note")) or "",
                "price_includes_ppn": False if bukan_pkp else payload.price_includes_ppn if "price_includes_ppn" in dikirim else sup.get("price_includes_ppn"),
                "quote_status": "quoted", "quoted_at": now_iso(),
                "quoted_by": actor.get("name", ""), "quoted_by_id": actor.get("id", "")})
    sup["total"] = supplier_total(rfq, sup)
    # G2-C — hanya baris pemasok ini yang ditulis: dua penawaran yang dicatat bersamaan sama-sama tersimpan (dulu seluruh
    # daftar pemasok ditimpa), dan RFQ yang baru diputus atau dibatalkan tidak terbuka lagi.
    await pintu_status.tulis("rfqs", {"id": rfq_id, "suppliers.supplier_id": payload.supplier_id}, {
        "$set": {"suppliers.$": sup, "status": "open", "updated_at": now_iso()},
        "$push": {"timeline": timeline_entry("quoted", f"Penawaran {sup['supplier_name']} masuk",
                  actor["name"], f"Total {rupiah(sup['total'])}")}}, hanya_dari=OPEN_STATUSES)
    await audit(actor["name"], "rfq_quoted", "rfq", rfq_id,
                {"supplier": sup["supplier_name"], "total": sup["total"]})
    return await _get(rfq_id)


@router.post("/rfqs/{rfq_id}/award")
async def award(rfq_id: str, payload: RFQAward, request: Request) -> Dict[str, Any]:
    """Award RFQ → buat PO (full / per-baris) + upsert supplier price-list."""
    actor = await require_permission(request, "rfq", "award")
    rfq = await _get(rfq_id)
    assert_entity_access(rfq, "rfqs", await entity_ctx(request))   # G3 D4-RFQ-02
    if rfq["status"] == "awarded":
        raise HTTPException(status_code=409, detail="RFQ sudah di-award.")
    if rfq["status"] != "open":
        raise HTTPException(status_code=400, detail=f"Hanya RFQ open yang bisa di-award (status: {rfq['status']})")
    if not any(s.get("quote_status") == "quoted" for s in rfq.get("suppliers", [])):
        raise HTTPException(status_code=400, detail="Belum ada penawaran masuk")
    try:
        result = await award_rfq(rfq, payload.mode, payload.full_supplier_id or "",
                                 [la.dict() for la in (payload.line_awards or [])], actor, payload.over_reason, isi={
                                     "price_includes_ppn": payload.price_includes_ppn, "route_reason": payload.route_reason,
                                     "accept_expired": payload.accept_expired, "seen": payload.seen})
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "rfq_awarded", "rfq", rfq_id,
                {"mode": payload.mode, "pos": result["rfq"].get("award", {}).get("po_numbers", [])})
    return result


@router.post("/rfqs/{rfq_id}/cancel")
async def cancel_rfq(rfq_id: str, payload: RFQDecision, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rfq", "update")
    rfq = await _get(rfq_id)
    assert_entity_access(rfq, "rfqs", await entity_ctx(request))   # G3 D4-RFQ-02
    if rfq["status"] in ("awarded", "cancelled"):
        raise HTTPException(status_code=409, detail=f"RFQ sudah {rfq['status']}.")
    await pintu_status.tulis("rfqs", {"id": rfq_id}, {
        "$set": {"status": "cancelled", "cancel_reason": (payload.reason or "").strip(),
                 "updated_at": now_iso()},
        "$push": {"timeline": timeline_entry("cancelled", "RFQ dibatalkan", actor["name"],
                  (payload.reason or "").strip())}}, hanya_dari=rfq["status"])
    await audit(actor["name"], "rfq_cancelled", "rfq", rfq_id, {"reason": payload.reason})
    return await _get(rfq_id)
