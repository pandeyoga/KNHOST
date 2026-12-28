"""Depth #1 — Retur Beli (Purchase Return / Nota Debit) router."""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, Request, HTTPException, Query, UploadFile
from db import db
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from dependencies import require_any_permission, require_permission, audit
from core_utils import safe_doc, total_dokumen
from entity_scope import EntityContext, entity_ctx, resolve_list_scope, guard_doc, pastikan_akses, resolve_requested_entity
from schemas import (PurchaseReturnCreate, PurchaseReturnApproval, PurchaseReturnDecision, PurchaseReturnPriceIn,
                     SupplierShipInput, SupplierAcceptInput, SupplierRejectInput, GoodsBackInput)
from schemas_return_rolls import ReturnRollDecisionsIn
from services import purchase_return_service as svc
from services.nilai_retur_beli import AngkaBerubah
from services import retur_tanpa_harga   # PP-07 — retur yang menunggu harga belinya
from services.nominal import tersembunyi_untuk, wajib_lihat
from services import kabar_retur                # G4-B — kabar saat barangnya berpindah
from services import line_scope                 # FASE L — pagar & penyaring lini produk
from services import warehouse_scope_service as whscope
from services.lingkup_gudang import pt_dari_roll, pt_isian, wajib_di_gudang
from services.posisi_retur import BELI, sisipkan as sisipkan_posisi   # G4-B — barangnya sekarang di mana
from services import posisi_retur_saring as saring_posisi
from pagination import is_paged, get_page_params, build_search, merge_query, fetch_page, envelope

router = APIRouter(prefix="/api")


async def _guard(return_id: str, request: Request) -> Dict[str, Any]:
    """KN-A05 — seluruh siklus retur beli dijaga entitas sebelum service dipanggil."""
    doc = safe_doc(await db.purchase_returns.find_one({"id": return_id}, {"_id": 0}))
    await guard_doc(request, "purchase_returns", doc, not_found="Retur tidak ditemukan")
    return (await retur_tanpa_harga.untuk_layar([doc]))[0]


@router.get("/purchase-returns")
async def list_purchase_returns(
    request: Request,
    status: Optional[str] = Query(None),
    supplier_id: Optional[str] = Query(None),
    po_id: Optional[str] = Query(None),
    entity_id: Optional[str] = Query(None),
    line: str = Query("", description="FASE L — penyaring lini (koma untuk multi)"),
    posisi: str = Query("", description="G4-B — barangnya sekarang di mana (`posisi_retur.PILIHAN`)"),
) -> Dict[str, Any]:
    actor = await require_permission(request, "purchase_return", "view")
    q: Dict[str, Any] = {}
    if status:      q["status"] = status
    if supplier_id: q["supplier_id"] = supplier_id
    if po_id:       q["po_id"] = po_id
    # KN-A06 — entity_id diadu dengan penugasan; tanpa parameter → entitas AKTIF (bukan semua PT).
    q = resolve_list_scope("purchase_returns", q, await entity_ctx(request), entity_id)
    dasar = line_scope.narrow(q, actor, line, field=line_scope.LINES_FIELD)   # FASE L
    q = merge_query(dasar, saring_posisi.saringan(BELI, posisi))   # G4-B
    if is_paged(request):
        page, page_size, qs, _sort = get_page_params(request)
        if qs:
            dasar = merge_query(dasar, cari := build_search(qs, ["number", "supplier_name", "po_number", "debit_note_number"]))
            q = merge_query(q, cari)
        items, total = await fetch_page(db.purchase_returns, q, page, page_size, sort_field="created_at", sort_dir=-1,
                                        total=await saring_posisi.jumlah(BELI, db.purchase_returns, dasar, posisi) if posisi else None)
        return envelope(await sisipkan_posisi(BELI, await retur_tanpa_harga.untuk_layar(items)), total, page, page_size)
    docs = await sisipkan_posisi(BELI, await retur_tanpa_harga.untuk_layar(await db.purchase_returns.find(q, {"_id": 0}).sort("created_at", -1).to_list(None if status else 500)))
    return {"items": docs, "total": len(docs)}


@router.get("/purchase-returns/status-counts")
async def purchase_return_status_counts(
    request: Request,
    entity_id: Optional[str] = Query(None),
) -> Dict[str, int]:
    """P2 — jumlah retur beli per status (untuk lencana tab), agregasi ringan.

    Alasan sama seperti retur jual: lencana yang dihitung dari isi HALAMAN akan
    diam-diam berbeda dari kenyataan begitu daftarnya dipaginasi.
    """
    await require_permission(request, "purchase_return", "view")
    q = resolve_list_scope("purchase_returns", {}, await entity_ctx(request), entity_id)  # KN-A06
    pipeline = [{"$match": q}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}]
    agg = await db.purchase_returns.aggregate(pipeline).to_list(100)
    counts: Dict[str, int] = {row["_id"]: int(row["n"]) for row in agg if row.get("_id")}
    counts["all"] = sum(counts.values())
    return counts


async def _isian_per_pt(payload: PurchaseReturnCreate, ctx: EntityContext) -> List[PurchaseReturnCreate]:
    """G3-A — PT retur beli = PT PO-nya, atau PT pemilik roll yang dipilih petugas gudang. Roll milik beberapa PT menjadi satu
    retur per PT (nota debit dan jurnalnya memang per PT); petugas mengisi satu kali."""
    if payload.po_id:
        po = await db.purchase_orders.find_one({"id": payload.po_id}, {"_id": 0})
        if po:
            await pastikan_akses(po, "purchase_orders", ctx)
    if payload.entity_id:   # KN-A05 — entitas dari body wajib ∈ penugasan
        payload.entity_id = resolve_requested_entity(ctx, payload.entity_id)
    # Roll yang dipilih selalu diperiksa gudang & PT-nya, juga bila PT atau PO-nya sudah disebut. Bahwa pemiliknya sama
    # dengan PT dokumen diperiksa `create_purchase_return`.
    await wajib_di_gudang(ctx, payload.warehouse_id, "meretur barang dari gudang ini")
    per_pt = await pt_dari_roll(ctx, [r for it in payload.items for r in it.roll_ids], aksi="meretur roll di gudang ini")
    if payload.entity_id or payload.po_id or not ctx.lintas_pt_gudang:
        return [payload]
    if len(per_pt) <= 1:
        return [payload.model_copy(update={"entity_id": next(iter(per_pt), "") or pt_isian(ctx)})]
    keluar = []
    for pt, ids in per_pt.items():
        baris = []
        for it in payload.items:
            milik = [r for r in it.roll_ids if r in ids]
            if not milik:
                continue
            if len(milik) < len(it.roll_ids):
                penuh = await db.inventory_rolls.find({"id": {"$in": it.roll_ids}}, {"_id": 0, "length_remaining": 1}).to_list(None)
                if 0 < it.quantity < round(sum(float(r.get("length_remaining") or 0) for r in penuh), 2) - 0.01:
                    raise HTTPException(status_code=400, detail=(
                        "Roll yang dipilih milik beberapa PT dan jumlahnya hanya sebagian. Pilih roll satu PT untuk baris ini."))
                it = it.model_copy(update={"quantity": 0, "qty_rolls": None})   # jumlah = panjang roll milik PT ini
            baris.append(it.model_copy(update={"roll_ids": milik,
                                               "roll_details": {k: v for k, v in it.roll_details.items() if k in milik}}))
        keluar.append(payload.model_copy(update={"entity_id": pt, "items": baris}))
    if any(not it.roll_ids for it in payload.items):
        raise HTTPException(status_code=400, detail="Barang yang dipilih milik beberapa PT. Pilih rollnya untuk setiap baris.")
    return keluar


@router.post("/purchase-returns")
async def create_purchase_return(payload: PurchaseReturnCreate, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "purchase_return", "create")
    if not payload.items:
        raise HTTPException(status_code=400, detail="Minimal satu item retur")
    docs: List[Dict[str, Any]] = []
    try:
        for isian in await _isian_per_pt(payload, await entity_ctx(request)):
            docs.append(await _buat_satu(isian, user))
    except Exception:
        for d in docs:   # G3-A — satu isian petugas: tidak meninggalkan sebagian (retur baru ini belum berdampak apa pun)
            await svc.delete_purchase_return(d["id"], boleh=("draft", "pending_approval"))
        raise
    docs = await retur_tanpa_harga.untuk_layar(docs)
    return {**docs[0], **({"pecahan": [{**{k: d.get(k) for k in ("id", "number", "entity_id")},
                                         "roll_ids": [r for it in d.get("items") or [] for r in it.get("roll_ids") or []]} for d in docs]} if len(docs) > 1 else {})}


async def _buat_satu(payload: PurchaseReturnCreate, user: Dict[str, Any]) -> Dict[str, Any]:
    try:
        doc = await svc.create_purchase_return(payload, created_by=user.get("name", "Admin"))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    # KF-T6 — pengaju andal untuk kontrol dua orang (dokumen lama hanya menyimpan nama pembuat).
    await db.purchase_returns.update_one({"id": doc["id"]}, {"$set": {"created_by_id": user.get("id", "")}})
    doc["created_by_id"] = user.get("id", "")
    await audit(user.get("name", ""), "purchase_return_created", "purchase_return", doc["id"],
                {"number": doc["number"], "supplier": doc["supplier_name"], "total": doc["total_amount"]})
    return doc


@router.get("/purchase-returns/source-rolls")
async def purchase_return_source_rolls(
    request: Request,
    product_id: str = Query(...),
    supplier_id: Optional[str] = Query(None),
    po_id: Optional[str] = Query(None),
    warehouse_id: Optional[str] = Query(None),
    entity_id: Optional[str] = Query(None),
    ctx: EntityContext = Depends(entity_ctx),
) -> Dict[str, Any]:
    """Roll available yang bisa diretur, difilter asal (untuk retur PRESISI per roll/lot).
    Didefinisikan SEBELUM '/{return_id}' agar route statis menang atas path-param.

    F0-C: `ctx` diteruskan agar roll milik PT lain tidak pernah bisa dipilih.
    """
    await require_permission(request, "purchase_return", "view")
    from routers.product_traceability import build_returnable_rolls
    return await build_returnable_rolls(product_id, supplier_id, po_id, warehouse_id,
                                        entity_id, ctx=ctx)


@router.get("/purchase-returns/price")
async def purchase_return_price(request: Request, product_id: str = Query(...), supplier_id: str = "", po_id: str = "", roll_ids: str = "", entity_id: str = "",
                                ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    """PP-07 — harga retur per satuan stok, tanpa PPN, dari pencari yang sama dengan penyimpannya. Nilai roll dikirim di `unit_cost` (harga
    modal, tidak semua orang boleh melihatnya). 0 = belum diketahui: returnya tetap bisa disimpan, `note` menyebut siapa yang mengisinya."""
    user = await require_permission(request, "purchase_return", "create")
    prod = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not prod:
        raise HTTPException(status_code=404, detail="Barang tidak ditemukan.")
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}) if po_id else None
    if po:
        await pastikan_akses(po, "purchase_orders", ctx)
    ids = [r for r in roll_ids.split(",") if r]
    if ids:
        await pt_dari_roll(ctx, ids, aksi="meretur roll di gudang ini")
    rolls = await db.inventory_rolls.find({"id": {"$in": ids}, "product_id": product_id}, {"_id": 0}).to_list(None) if ids else []
    pt = (po or {}).get("entity_id") or next((r["owner_entity_id"] for r in rolls if r.get("owner_entity_id")), "") or resolve_requested_entity(ctx, entity_id or None)
    from services.nilai_retur_beli import harga_satuan
    h = await harga_satuan(prod, po=po, supplier_id=supplier_id or (po or {}).get("supplier_id") or "", entity_id="" if pt == "all" else pt, rolls=rolls)
    asal = {retur_tanpa_harga.GRATIS: f"Barang gratis di {h['ref']}, jadi nilai returnya Rp 0", "roll": "Dari biaya beli roll yang dipilih, tanpa ongkos masuk dan PPN", "po": f"Harga di {h['ref']}, tanpa PPN", "tagihan": f"Harga di tagihan {h['ref']}, tanpa PPN", "last_po": f"Harga beli terakhir di {h['ref']}, tanpa PPN"}
    return {"price": 0 if h["source"] == "roll" else h["price"], **({"unit_cost": h["price"]} if h["source"] == "roll" else {}), "source": h["source"], "unit": prod.get("base_unit") or "",
            "note": asal.get(h["source"], "Dari daftar harga atau kontrak pemasoknya, tanpa PPN") if h["price"] > 0 or h["source"] in (retur_tanpa_harga.GRATIS, "tagihan") else
            (f"Menunggu harga dari {await retur_tanpa_harga.ditunggu()}" if "harga_beli" in await tersembunyi_untuk(user) else
             f"Harga beli {prod.get('sku') or 'barang ini'} belum ada di PO mana pun. Isi harganya, atau kosongkan: returnya tetap tersimpan dan menunggu harga dari {await retur_tanpa_harga.ditunggu()}.")}


@router.get("/purchase-returns/{return_id}")
async def get_purchase_return(return_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "purchase_return", "view")
    from services.nilai_retur_beli import terkini
    return (await sisipkan_posisi(BELI, [await terkini(await _guard(return_id, request))]))[0]   # PP-12 — yang belum dibukukan: nilai terbarunya


@router.get("/purchase-returns/{return_id}/timeline")
async def purchase_return_timeline(return_id: str, request: Request) -> Dict[str, Any]:
    """G4-B — linimasa retur ke pemasok: langkah, kejadian, dan barangnya sekarang di mana."""
    await require_permission(request, "purchase_return", "view")
    from services.return_timeline_service import timeline_beli
    return await timeline_beli(await _guard(return_id, request))


@router.get("/purchase-returns/{return_id}/janji-terdampak")
async def purchase_return_janji_terdampak(return_id: str, request: Request) -> Dict[str, Any]:
    """G5-B — pesanan yang barangnya sudah tiba dan ikut keluar bila retur ini dijalankan (dibaca sebelum menekan Setujui/Kirim)."""
    await require_permission(request, "purchase_return", "view")
    return {"pesanan": await svc.janji_terdampak(await _guard(return_id, request))}


@router.post("/purchase-returns/{return_id}/submit")
async def submit_purchase_return(return_id: str, request: Request) -> Dict[str, Any]:
    # PP-07 — yang boleh membuat retur boleh langsung mengajukannya (`submit_now`), jadi drafnya sendiri juga; dulu draf petugas gudang buntu (403).
    user = await require_any_permission(request, [("purchase_return", "update"), ("purchase_return", "create")])
    await _guard(return_id, request)
    try:
        doc = await svc.submit_purchase_return(return_id, submitted_by=user.get("name", user.get("email", "")))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_submitted", "purchase_return", return_id, {})
    return doc


@router.post("/purchase-returns/{return_id}/price")
async def fill_purchase_return_price(return_id: str, payload: PurchaseReturnPriceIn, request: Request) -> Dict[str, Any]:
    """PP-07 — isi harga beli retur yang belum diketahui (per satuan barisnya, tanpa PPN). Sesudah semuanya terisi returnya bisa disetujui."""
    user = await require_permission(request, "purchase_return", "update")
    await wajib_lihat(user, "harga_beli", "mengisi harga beli retur")
    lama = await _guard(return_id, request)
    try:
        doc = await retur_tanpa_harga.isi_harga(lama, [p.model_dump() for p in payload.prices], user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    ringkas = lambda r: {"total": r.get("total_amount"), "prices": [it.get("price") for it in r.get("items") or []]}   # noqa: E731
    await audit(user.get("name", ""), "purchase_return_price_filled", "purchase_return", return_id, ringkas(doc), before=ringkas(lama))
    return doc


@router.post("/purchase-returns/{return_id}/approve")
async def approve_purchase_return(return_id: str, request: Request,
                                  payload: PurchaseReturnApproval = PurchaseReturnApproval()) -> Dict[str, Any]:
    user = await require_permission(request, "purchase_return", "approve")
    from services import nilai_retur_beli as _nilai
    tersimpan = await _guard(return_id, request)
    cur = await _nilai.terkini(tersimpan)   # PP-12 — batas wewenang diperiksa atas nilai yang akan dibukukan
    await _aps.guard_door("purchase_return", user, doc=cur)   # KP-T4 — Aturan Persetujuan
    # KF-T6 — pembuat ≠ penyetuju dari `kontrol.retur_pembelian.*` (bawaan satu orang). Hanya keputusan baru
    # (draf/menunggu); lanjutan jurnal gagal (IX-17) bukan keputusan.
    nilai = total_dokumen(cur)
    dilihat = tersimpan.get("grand_total") if payload.nilai_dilihat is None else payload.nilai_dilihat
    if cur.get("status") in ("draft", "pending_approval"):
        from services import dual_control as _dc
        await _dc.tolak_bila_pelaku_sama("retur_pembelian", cur, user, cur.get("entity_id", ""), nominal=nilai, pengaju=retur_tanpa_harga.pengaju(cur))
    try:
        doc = await svc.approve_and_adjust_stock(return_id, approved_by=user.get("name", "Admin"), notes=payload.notes, nilai_diperiksa=dilihat)
    except AngkaBerubah as e:
        raise HTTPException(status_code=409, detail={"code": "angka_berubah", "message": str(e)})
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_approved", "purchase_return", return_id,
                {"debit_note": doc.get("debit_note_number")})
    return doc


@router.post("/purchase-returns/{return_id}/reject")
async def reject_purchase_return(return_id: str, request: Request,
                                 payload: PurchaseReturnDecision = PurchaseReturnDecision()) -> Dict[str, Any]:
    user = await require_permission(request, "purchase_return", "reject")
    await _guard(return_id, request)
    try:
        doc = await svc.reject_purchase_return(return_id, rejected_by=user.get("name", "Admin"), reason=payload.notes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_rejected", "purchase_return", return_id, {"reason": payload.notes})
    return doc


# ─── R4 — Supplier RMA lifecycle ─────────────────────────────────────────────

@router.post("/purchase-returns/{return_id}/ship-to-supplier")
async def ship_purchase_return_to_supplier(return_id: str, request: Request,
                                           payload: SupplierShipInput = SupplierShipInput()) -> Dict[str, Any]:
    """PP-07 — mencatat barangnya berangkat, sesudah returnya disetujui: pekerjaan yang membuat retur di gudang itu (yang dikabari "Kirim barang retur ke
    pemasok"). Menyetujui dan mencatat jawaban pemasok tetap `purchase_return.approve`."""
    user = await require_any_permission(request, [("purchase_return", "approve"), ("purchase_return", "create")])
    cur = await _guard(return_id, request)
    await wajib_di_gudang(await entity_ctx(request), cur.get("warehouse_id"), "mengirim barang retur dari gudang ini")
    try:
        doc = await svc.ship_to_supplier(return_id, actor=user.get("name", "Admin"),
                                         notes=payload.notes, carrier=payload.carrier,
                                         tracking_no=payload.tracking_no, ship_method=payload.ship_method,
                                         ship_date=payload.ship_date)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_shipped_supplier", "purchase_return", return_id,
                {"ship_method": doc.get("ship_method", ""), "carrier": doc.get("carrier", ""),
                 "tracking_no": doc.get("tracking_no", ""), "ship_date": doc.get("ship_date", "")})
    await kabar_retur.beli(doc, "dikirim", user)   # G4-B
    return doc


@router.post("/purchase-returns/{return_id}/supplier-accept")
async def supplier_accept_purchase_return(return_id: str, request: Request,
                                          payload: SupplierAcceptInput = SupplierAcceptInput()) -> Dict[str, Any]:
    user = await require_permission(request, "purchase_return", "approve")
    await _guard(return_id, request)
    try:
        doc = await svc.supplier_accept(return_id, actor=user.get("name", "Admin"),
                                        outcome=payload.outcome, notes=payload.notes,
                                        refund_account_code=getattr(payload, "refund_account_code", ""),
                                        rejected_rolls=[r.dict() for r in (payload.rejected_rolls or [])],
                                        refund_account_id=getattr(payload, "refund_account_id", ""), nilai_diperiksa=payload.nilai_dilihat)
    except AngkaBerubah as e:   # PP-12 — yang dibukukan = yang dilihat, sama dengan menyetujui
        raise HTTPException(status_code=409, detail={"code": "angka_berubah", "message": str(e)})
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_supplier_accepted", "purchase_return", return_id,
                {"outcome": payload.outcome, "debit_note": doc.get("debit_note_number"),
                 "supplier_rejected_rolls": [r.roll_id for r in (payload.rejected_rolls or [])]})
    await kabar_retur.beli(doc, "diterima", user)   # G4-B
    return doc


@router.post("/purchase-returns/{return_id}/roll-decisions")
async def purchase_return_roll_decisions(return_id: str, payload: ReturnRollDecisionsIn,
                                         request: Request) -> Dict[str, Any]:
    """23 Okt — Terima/Tolak per roll sebelum retur supplier disetujui (izin `purchase_return.decide_rolls`)."""
    user = await require_permission(request, "purchase_return", "decide_rolls")
    await _guard(return_id, request)
    try:
        doc = await svc.decide_rolls(return_id, [d.dict() for d in payload.decisions], user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_roll_decisions", "purchase_return", return_id,
                {"rolls": [d.dict() for d in payload.decisions]})
    return doc


@router.post("/purchase-returns/{return_id}/supplier-rejected-goods-back")
async def purchase_return_partial_goods_back(return_id: str, request: Request,
                                             payload: GoodsBackInput = GoodsBackInput()) -> Dict[str, Any]:
    """23 Okt — roll yang ditolak supplier (penerimaan sebagian) kembali ke gudang KN."""
    user = await require_permission(request, "purchase_return", "approve")
    doc_kini = await _guard(return_id, request)
    if payload.warehouse_id:
        await wajib_di_gudang(await entity_ctx(request), payload.warehouse_id, "menerima barang kembali di gudang ini")
        await whscope.assert_melayani(payload.warehouse_id, [doc_kini.get("entity_id")], action="menerima barang kembali di sini")
    try:
        doc = await svc.supplier_rejected_goods_back(
            return_id, actor=user.get("name", "Admin"),
            regrade=[{"roll_id": g.roll_id, "grade": g.grade} for g in (payload.regrade or [])],
            warehouse_id=payload.warehouse_id, notes=payload.notes, pelaku=user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_partial_goods_back", "purchase_return", return_id, {})
    await kabar_retur.beli(doc, "kembali", user)   # G4-B
    return doc


@router.post("/purchase-returns/{return_id}/attachments")
async def purchase_return_attachment(return_id: str, request: Request, file: UploadFile = File(...),
                                     roll_id: str = Form("")) -> Dict[str, Any]:
    """23 Okt — foto bukti retur supplier (per roll bila `roll_id` diisi)."""
    user = await require_permission(request, "purchase_return", "create")
    doc = await _guard(return_id, request)
    if doc.get("status") in ("rejected", "cancelled"):
        raise HTTPException(status_code=400, detail="Retur sudah ditolak/batal — tidak bisa tambah lampiran.")
    from services import return_attachment_service as ras
    try:
        att = await ras.store("purchase_returns", doc, file, roll_id, user.get("name", ""))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_attachment_added", "purchase_return", return_id,
                {"filename": file.filename, "roll_id": roll_id})
    return att


@router.get("/purchase-returns/{return_id}/attachments/{att_id}/download")
async def purchase_return_attachment_download(return_id: str, att_id: str, request: Request, download: bool = False):
    await require_permission(request, "purchase_return", "view")
    doc = await _guard(return_id, request)
    from services import return_attachment_service as ras
    try:
        return await ras.download(doc, att_id, download)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/purchase-returns/{return_id}/supplier-reject")
async def supplier_reject_purchase_return(return_id: str, request: Request,
                                          payload: SupplierRejectInput = SupplierRejectInput()) -> Dict[str, Any]:
    user = await require_permission(request, "purchase_return", "approve")
    await _guard(return_id, request)
    try:
        doc = await svc.supplier_reject(return_id, actor=user.get("name", "Admin"), reason=payload.reason)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_supplier_rejected", "purchase_return", return_id,
                {"reason": payload.reason})
    await kabar_retur.beli(doc, "ditolak", user)   # G4-B
    return doc


@router.post("/purchase-returns/{return_id}/goods-back")
async def goods_back_purchase_return(return_id: str, request: Request,
                                     payload: GoodsBackInput = GoodsBackInput()) -> Dict[str, Any]:
    user = await require_permission(request, "purchase_return", "approve")
    doc_kini = await _guard(return_id, request)
    regrade = [{"roll_id": g.roll_id, "grade": g.grade} for g in (payload.regrade or [])]
    if payload.warehouse_id:   # E4.1 — barang yang ditolak supplier kembali ke gudang sah
        await wajib_di_gudang(await entity_ctx(request), payload.warehouse_id, "menerima barang kembali di gudang ini")
        await whscope.assert_melayani(payload.warehouse_id, [doc_kini.get("entity_id")], action="menerima barang kembali di sini")
    try:
        doc = await svc.goods_back(return_id, actor=user.get("name", "Admin"), regrade=regrade,
                                   warehouse_id=payload.warehouse_id, notes=payload.notes, pelaku=user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_goods_back", "purchase_return", return_id,
                {"regraded": doc.get("goods_back_regraded", 0)})
    await kabar_retur.beli(doc, "kembali", user)   # G4-B
    return doc


# ─── R5.4b — REVERSAL / KOREKSI retur beli terfinalisasi (→ cancelled, GL-safe) ─

@router.post("/purchase-returns/{return_id}/reverse")
async def reverse_purchase_return(return_id: str, request: Request,
                                  payload: PurchaseReturnDecision = PurchaseReturnDecision()) -> Dict[str, Any]:
    """R5.4b — Batalkan/koreksi retur beli yang sudah difinalisasi: balik JE, kembalikan barang
    ke stok, pulihkan AP (ap_credit) / void refund kas, void Nota Debit; retur → cancelled.
    Hanya admin/manager (permission purchase_return:approve). Append-only & idempotent."""
    user = await require_permission(request, "purchase_return", "approve")
    await _guard(return_id, request)
    try:
        doc = await svc.reverse_settlement(
            return_id, actor=user.get("name", user.get("email", "")), reason=payload.notes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_reversed", "purchase_return", return_id,
                {"reason": payload.notes,
                 "reversal_jes": (doc.get("_reversal_summary") or {}).get("reversal_jes", 0),
                 "rolls_restored": (doc.get("_reversal_summary") or {}).get("rolls_restored", 0)})
    return doc


@router.delete("/purchase-returns/{return_id}")
async def delete_purchase_return(return_id: str, request: Request) -> Dict[str, Any]:
    """Hapus retur draft (tidak berdampak stok/AP)."""
    user = await require_permission(request, "purchase_return", "update")
    await _guard(return_id, request)
    try:
        res = await svc.delete_purchase_return(return_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "purchase_return_deleted", "purchase_return", return_id,
                {"number": res.get("number")})
    return res
