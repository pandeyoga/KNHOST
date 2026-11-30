"""G5-C (BK-1) — Bukti Kas Keluar / Masuk (BKK/BKM). Logika di `services/cash_voucher_service.py`; layar Kas & Bank ›
Transaksi Kas bagian Bukti kas, tombol Bukti kas di baris Transaksi Kas & Rekonsiliasi Bank, rincian jurnal kas.
Cetak lewat `GET /api/pdf/render/cash_voucher_out|cash_voucher_in/{id}` (`document.print` + `cash_voucher.view`).

Izin (`cash_voucher.*`, modul Kas, Bank & Kasus Keuangan; pemegang izin kas lama mendapatkannya lewat migrasi
`g5c:izin-kas-kecil`): lihat `view`, buat (per transaksi / gabung) `create`, batal `void`. Cakupan PT: bukti dan kasnya
hanya dalam cakupan PT pengguna. Di bawah awalan idempotensi `/api/bukti-kas` (kirim `Idempotency-Key`).

  GET  /api/bukti-kas                       daftar (`entity_id`, `jenis` bkk|bkm, `status`, `account_id`, `q`, halaman)
  GET  /api/bukti-kas/calon                 kas yang bisa digabung (`account_id`, `direction`, `dari`, `sampai`, `q`)
  GET  /api/bukti-kas/kas/{cash_id}         bukti aktif yang memuat kas ini (`{bukti: null}` bila belum)
  GET  /api/bukti-kas/mutasi/{line_id}      bukti untuk kas baris mutasi bank (+ kas yang belum berbukti)
  POST /api/bukti-kas/mutasi/{line_id}      buat bukti untuk kas baris mutasi yang belum berbukti
  POST /api/bukti-kas                       `{cash_ids: [...]}` — satu = per transaksi, banyak = gabungan
  GET  /api/bukti-kas/{id}                  rincian (+ status kas & akun lawan)
  POST /api/bukti-kas/{id}/batal            `{alasan}` (≥ 5 huruf) — kas bebas lagi
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from dependencies import audit, require_permission
from entity_scope import entity_ctx, guard_doc, resolve_requested_entity, resolve_scope_ids
from pagination import MAX_PAGE_SIZE
from services import cash_voucher_service as cvs

router = APIRouter(prefix="/api/bukti-kas")


class BuktiIn(BaseModel):
    cash_ids: List[str] = []


class AlasanIn(BaseModel):
    alasan: str = ""


def _jejak_audit(res: Dict[str, Any]) -> Dict[str, Any]:
    return {k: res.get(k) for k in ("number", "jenis", "status", "total", "account_id", "cash_ids", "mode")}


@router.get("")
async def list_cash_vouchers(request: Request, entity_id: str = Query(None), jenis: str = Query(""),
                             status: str = Query(""), account_id: str = Query(""), q: str = Query(""),
                             page: int = Query(1, ge=1),
                             page_size: int = Query(25, ge=1, le=MAX_PAGE_SIZE)) -> Dict[str, Any]:
    await require_permission(request, "cash_voucher", "view")
    ids = resolve_scope_ids(await entity_ctx(request), entity_id)
    return await cvs.daftar(ids, jenis=jenis, status=status, account_id=account_id, q=q, page=page,
                            page_size=page_size)


@router.get("/calon")
async def list_cash_voucher_candidates(request: Request, account_id: str = Query(...), direction: str = Query("out"),
                                       dari: str = Query(""), sampai: str = Query(""), q: str = Query(""),
                                       entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    await require_permission(request, "cash_voucher", "create")
    eid = resolve_requested_entity(await entity_ctx(request), entity_id)
    return {"items": await cvs.calon(eid, account_id, direction if direction in ("in", "out") else "out", dari=dari,
                                     sampai=sampai, q=q)}


@router.get("/kas/{cash_id}")
async def get_cash_voucher_for_cash(cash_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "cash_voucher", "view")
    from db import db
    kas = await db.cash_transactions.find_one({"id": cash_id}, {"_id": 0})
    await guard_doc(request, "cash_transactions", kas, strict=False, not_found="Transaksi kas tidak ditemukan.")
    return {"cash_id": cash_id, "bukti": await cvs.untuk_kas(cash_id)}


@router.get("/mutasi/{line_id}")
async def get_cash_vouchers_for_line(line_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "cash_voucher", "view")
    ids = resolve_scope_ids(await entity_ctx(request))
    return await cvs.untuk_mutasi(line_id, ids)


@router.post("/mutasi/{line_id}")
async def create_cash_voucher_from_line(line_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "cash_voucher", "create")
    ids = resolve_scope_ids(await entity_ctx(request))
    res = await cvs.buat_dari_mutasi(line_id, actor, ids)
    await audit(actor["name"], "cash_voucher_from_bank_line", "bank_statement_line", line_id,
                {"bukti": [b.get("number") for b in res.get("bukti") or []]})
    return res


@router.post("")
async def create_cash_voucher(payload: BuktiIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "cash_voucher", "create")
    ids = resolve_scope_ids(await entity_ctx(request))
    kunci = (request.headers.get("Idempotency-Key") or "").strip()
    res = await cvs.buat(payload.cash_ids, actor, ids, idem_key=kunci)
    await audit(actor["name"], "cash_voucher_created", "cash_voucher", res["id"], _jejak_audit(res),
                scope_entity_id=res.get("entity_id", ""))
    return res


@router.get("/{voucher_id}")
async def get_cash_voucher(voucher_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "cash_voucher", "view")
    from db import db
    doc = await db[cvs.COLL].find_one({"id": voucher_id}, {"_id": 0})
    await guard_doc(request, cvs.COLL, doc, strict=False, not_found=cvs.PESAN_TIDAK_ADA)
    return await cvs.rincian(voucher_id)


@router.post("/{voucher_id}/batal")
async def cancel_cash_voucher(voucher_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "cash_voucher", "void")
    from db import db
    doc = await db[cvs.COLL].find_one({"id": voucher_id}, {"_id": 0})
    await guard_doc(request, cvs.COLL, doc, strict=True, not_found=cvs.PESAN_TIDAK_ADA)
    res = await cvs.batal(voucher_id, payload.alasan, actor)
    await audit(actor["name"], "cash_voucher_cancelled", "cash_voucher", voucher_id,
                {**_jejak_audit(res), "alasan": payload.alasan}, scope_entity_id=res.get("entity_id", ""))
    return res
