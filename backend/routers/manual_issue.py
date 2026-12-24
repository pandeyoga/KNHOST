"""ADAPTASI P1b — Barang Keluar Manual (BKL, `manual_issues`; spec
`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.2, §7). Logika di
`services/manual_issue_service.py`; surat jalan + daftar kemasan: `GET /api/pdf/render/manual_issue/{id}?format=html|pdf`.

    POST /api/inventory/manual-issues                       `inventory.manual_out` — buat draf
    GET  /api/inventory/manual-issues                       `inventory.view` — ?status=&warehouse_id=&tujuan=&dari=&sampai=
                                                            &q=&skip=&limit= → {items, total, skip, limit, truncated, petunjuk}
    GET  /api/inventory/manual-issues/roll-lookup?code=     `inventory.view` — nomor roll / isi QR / EPC (&warehouse_id=)
    GET  /api/inventory/manual-issues/{id}                  `inventory.view` — baris + `tersedia`/`alasan_tidak_tersedia`
    PUT  /api/inventory/manual-issues/{id}                  `inventory.manual_out` — ganti isi draf
    POST /api/inventory/manual-issues/{id}/post             `inventory.manual_out` — posting (kontrol dua orang
                                                            `barang_keluar_manual`; tanpa jurnal)
    POST /api/inventory/manual-issues/{id}/cancel           `inventory.manual_out` — batalkan draf {reason}

Tulis hanya saat mode adaptasi PT dokumen menyala (403 `MODE_ADAPTASI_MATI`); baca selalu boleh. Dokumen dipagari PT
AKTIF (`assert_active_entity_access`) dan lokasi kerja gudang (`location_scope`). Awalan ikut `IDEMPOTENT_PREFIXES`.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from core_utils import OptQtyDecimal
from db import db
from dependencies import audit, require_permission
from entity_scope import assert_active_entity_access, entity_ctx, resolve_list_scope
from pagination import build_search, clamp_limit, merge_query, window_meta
from services import manual_issue_service as svc

router = APIRouter(prefix="/api")
CARI = ("number", "recipient_name", "note", "vehicle", "driver")


class BarisIn(BaseModel):
    line_id: str = Field("", max_length=40)
    roll_id: str = Field(..., min_length=1, max_length=80)
    qty: OptQtyDecimal = Field(None, allow_inf_nan=False)   # kosong / ≥ panjang roll = utuh; ≤ 0 → 400 (layanan)


class BklIn(BaseModel):
    warehouse_id: str = Field(..., min_length=1, max_length=80)
    date: str = Field("", max_length=10)
    tujuan: str = Field(..., min_length=1, max_length=40)
    recipient_name: str = Field("", max_length=160)
    customer_id: str = Field("", max_length=80)
    vehicle: str = Field("", max_length=80)
    driver: str = Field("", max_length=120)
    note: str = Field("", max_length=500)
    lines: List[BarisIn] = Field(default_factory=list, max_length=svc.MAKS_BARIS)


class BatalIn(BaseModel):
    reason: str = Field("", max_length=500)


async def _dokumen(request: Request, issue_id: str) -> Dict[str, Any]:
    """Dokumen ada + milik PT aktif + gudangnya di lokasi kerja pengguna (404 bila tidak)."""
    doc = await svc.get(issue_id)
    ctx = await entity_ctx(request)
    assert_active_entity_access(doc, svc.COLL, ctx)
    # tinjauan akhir m2 — pagar lokasi kerja (gudang dokumen) sama dengan daftar: di luar lokasi = tidak ada (404)
    from services import location_scope
    if not location_scope.doc_in_scope(svc.COLL, doc, getattr(ctx, "warehouse_ids", None)):
        raise HTTPException(status_code=404, detail="Barang Keluar Manual tidak ditemukan di PT dan lokasi kerja Anda.")
    return doc


async def _pagar_tulis(user: Dict[str, Any], entity_id: str, warehouse_id: str) -> None:
    from services import adaptasi_service, location_scope
    await adaptasi_service.wajib_aktif(entity_id)
    await location_scope.assert_warehouse(user, warehouse_id, "mencatat Barang Keluar Manual di gudang ini")


async def _jejak(user: Dict[str, Any], aksi: str, doc: Dict[str, Any], data: Optional[Dict[str, Any]] = None) -> None:
    await audit(user.get("name", ""), f"manual_issue_{aksi}", "manual_issue", doc["id"],
                {"number": doc.get("number", ""), "status": doc.get("status", ""), "warehouse_id": doc.get("warehouse_id"),
                 "tujuan": doc.get("tujuan", ""), "line_count": doc.get("line_count", 0), **(data or {})},
                scope_entity_id=doc.get("entity_id") or "")


async def _buat_per_pt(payload: BklIn, user: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
    """G3-A — satu catatan petugas → satu draf per PT pemilik roll. Semua PT diperiksa dulu sebelum draf pertama dibuat."""
    from services.lingkup_gudang import pt_dari_roll, pt_isian
    isi = payload.model_dump()
    per_pt = await pt_dari_roll(ctx, [ln["roll_id"] for ln in isi["lines"]], aksi="mengeluarkan roll ini")
    if not per_pt:   # draf kosong / roll tak dikenal → layanannya yang menjelaskan
        per_pt = {pt_isian(ctx, "", "Tambahkan rollnya dulu, supaya tercatat ini barang PT mana."): []}
    for pt in per_pt:
        await _pagar_tulis(user, pt, payload.warehouse_id)
    dokumen = []
    try:
        for pt, rolls in per_pt.items():
            baris = [ln for ln in isi["lines"] if ln["roll_id"] in rolls] if len(per_pt) > 1 else isi["lines"]
            doc = await svc.create({**isi, "lines": baris}, user, pt)
            await _jejak(user, "created", doc)
            dokumen.append(await svc.tampil(doc))
    except Exception:
        for d in dokumen:   # satu catatan petugas: draf PT sebelumnya tidak ditinggal sebagian
            await svc.cancel(d["id"], "Catatan untuk beberapa PT gagal dibuat utuh", user)
        raise
    return {**dokumen[0], "pecahan": [{k: d.get(k) for k in ("id", "number", "entity_id", "line_count")} for d in dokumen]}


@router.post("/inventory/manual-issues")
async def create_manual_issue(payload: BklIn, request: Request) -> Dict[str, Any]:
    """Buat draf Barang Keluar Manual untuk PT aktif (draf tidak memesan roll). Orang gudang (G3-A): PT = pemilik rollnya;
    roll beberapa PT dipecah menjadi satu dokumen per PT, jawabannya dokumen pertama + `pecahan` (semua dokumennya)."""
    user = await require_permission(request, "inventory", "manual_out")
    ctx = await entity_ctx(request)
    if ctx.lintas_pt_gudang:
        return await _buat_per_pt(payload, user, ctx)
    if ctx.view_all or not ctx.active_entity_id:
        raise HTTPException(status_code=400, detail="Pilih satu PT di bilah atas sebelum mencatat Barang Keluar Manual.")
    await _pagar_tulis(user, ctx.active_entity_id, payload.warehouse_id)
    doc = await svc.create(payload.model_dump(), user, ctx.active_entity_id)
    await _jejak(user, "created", doc)
    return await svc.tampil(doc)


@router.get("/inventory/manual-issues")
async def list_manual_issues(request: Request, status: str = "", warehouse_id: str = "", tujuan: str = "",
                             dari: str = "", sampai: str = "", q: str = "", entity_id: Optional[str] = None,
                             skip: int = Query(0), limit: int = Query(50)) -> Dict[str, Any]:
    await require_permission(request, "inventory", "view")
    flt = resolve_list_scope(svc.COLL, {}, await entity_ctx(request), entity_id)
    sts = [s for s in (x.strip() for x in status.split(",")) if s]
    if sts:
        flt["status"] = {"$in": sts}
    if warehouse_id.strip():
        flt["warehouse_id"] = warehouse_id.strip()
    if tujuan.strip():
        flt["tujuan"] = tujuan.strip()
    rentang = {k: v for k, v in (("$gte", dari.strip()[:10]), ("$lte", sampai.strip()[:10])) if v}
    if rentang:
        flt["date"] = rentang
    if q.strip():
        flt = merge_query(flt, build_search(q.strip(), list(CARI)))
    lim, sk = clamp_limit(limit, 50, 200), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    total = await db[svc.COLL].count_documents(flt)
    rows = await db[svc.COLL].find(flt, {"_id": 0, "lines": 0, "issued": 0}) \
        .sort([("date", -1), ("created_at", -1), ("id", 1)]).skip(sk).limit(lim).to_list(lim)
    items = await svc.tampil_daftar(rows)
    return {"items": items, **window_meta(total, len(items), sk, lim), "petunjuk": svc.PETUNJUK}


@router.get("/inventory/manual-issues/roll-lookup")
async def manual_issue_roll_lookup(request: Request, code: str = Query(..., min_length=1, max_length=200),
                                   warehouse_id: str = "") -> Dict[str, Any]:
    """Pindai/ketik roll untuk baris BKL (nomor roll = isi QR label, atau EPC tag) → roll + `tersedia`/`alasan`.
    Tampilan "Semua PT" mencari di semua PT penugasan pengguna; selain itu PT aktif saja."""
    await require_permission(request, "inventory", "view")
    ctx = await entity_ctx(request)
    pts = list(ctx.allowed_entity_ids) if ctx.view_all else [ctx.active_entity_id]
    return await svc.roll_lookup(code, entity_ids=pts, warehouse_ids=ctx.warehouse_ids,
                                 warehouse_id=warehouse_id.strip())


@router.get("/inventory/manual-issues/{issue_id}")
async def get_manual_issue(issue_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "inventory", "view")
    return await svc.tampil(await _dokumen(request, issue_id))


@router.put("/inventory/manual-issues/{issue_id}")
async def update_manual_issue(issue_id: str, payload: BklIn, request: Request) -> Dict[str, Any]:
    """Ganti isi draf (kepala + semua baris)."""
    user = await require_permission(request, "inventory", "manual_out")
    lama = await _dokumen(request, issue_id)
    await _pagar_tulis(user, lama["entity_id"], payload.warehouse_id)
    doc = await svc.update(issue_id, payload.model_dump(), user)
    await _jejak(user, "updated", doc)
    return await svc.tampil(doc)


@router.post("/inventory/manual-issues/{issue_id}/post")
async def post_manual_issue(issue_id: str, request: Request) -> Dict[str, Any]:
    """Posting: roll keluar (utuh / sebagian = potong) ke status akhir tujuan, tanpa jurnal (A-1). Klik ganda → 409."""
    user = await require_permission(request, "inventory", "manual_out")
    lama = await _dokumen(request, issue_id)
    from services import location_scope
    await location_scope.assert_warehouse(user, lama.get("warehouse_id") or "", "mengeluarkan barang dari gudang ini")
    doc = await svc.post(issue_id, user)
    await _jejak(user, "posted", doc, {"issued": [x["roll_id"] for x in doc.get("issued") or []],
                                       "parents_needing_label": doc.get("parents_needing_label") or []})
    return await svc.tampil(doc)


@router.post("/inventory/manual-issues/{issue_id}/cancel")
async def cancel_manual_issue(issue_id: str, payload: BatalIn, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "inventory", "manual_out")
    lama = await _dokumen(request, issue_id)
    await _pagar_tulis(user, lama["entity_id"], lama.get("warehouse_id") or "")
    doc = await svc.cancel(issue_id, payload.reason, user)
    await _jejak(user, "cancelled", doc, {"reason": payload.reason.strip()})
    return await svc.tampil(doc)
