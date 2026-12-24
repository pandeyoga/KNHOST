"""Audit logs router.

FASE E-0 (E0.3) — dua cacat ditutup sekaligus:
  * **Gerbang izin salah**: dulu `require_permission(request, "product", "view")`
    sehingga **sales & gudang** bisa membaca jejak SELURUH grup. Sekarang memakai
    resource izin tersendiri `audit.view` (hanya `admin`).
  * **Tanpa cakupan entitas**: jejak sekarang disaring `scope_entity_id` = entitas
    aktif; baris lama tanpa stempel tetap terlihat sebagai jejak tingkat grup
    (`resolve_list_scope_inherit`) agar riwayat tidak hilang.
"""
import hashlib
import json
from datetime import date, timedelta
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from core_utils import safe_doc
from db import db
from dependencies import require_permission
from entity_scope import entity_ctx, resolve_list_scope_inherit
from pagination import build_search, envelope, fetch_page, get_page_params, is_paged
from services.analytics_time import wib_midnight_utc
from services.doc_label_service import attach_doc_numbers

router = APIRouter(prefix="/api")


def _saringan(actor: Optional[str], module: Optional[str], action: Optional[str],
              date_from: Optional[str], date_to: Optional[str]) -> Dict[str, Any]:
    """G7-L6 — saringan catatan audit. Dulu layar mengirimnya dan server mengabaikannya. Tanggal = hari WIB, kedua ujung ikut;
    `module` dan `action` boleh beberapa nilai dipisah koma."""
    q: Dict[str, Any] = {}
    if (actor or "").strip():
        q.update(build_search(actor, ["actor"]))
    for field, nilai in (("entity_type", module), ("action", action)):
        isi = [x.strip() for x in (nilai or "").split(",") if x.strip()]
        if isi:
            q[field] = {"$in": isi}
    try:
        rentang = {}
        if date_from:
            rentang["$gte"] = wib_midnight_utc(date.fromisoformat(date_from))
        if date_to:
            rentang["$lt"] = wib_midnight_utc(date.fromisoformat(date_to) + timedelta(days=1))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Tanggal saringan tidak dikenali.") from exc
    if rentang:
        q["timestamp"] = rentang
    return q


@router.get("/audit-logs")
async def list_audit_logs(request: Request, entity_id: str = Query(None), actor: str = Query(None), module: str = Query(None),
                          action: str = Query(None), date_from: str = Query(None), date_to: str = Query(None),
                          pilihan: bool = Query(False)) -> Any:
    await require_permission(request, "audit", "view")
    ctx = await entity_ctx(request)
    scope = resolve_list_scope_inherit("audit_logs", {}, ctx, entity_id)
    saring = _saringan(actor, module, action, date_from, date_to)
    base = {"$and": [scope, saring]} if saring else scope
    # Label badan usaha supaya layar bisa membedakan "sumber daya" (entity_type/entity_id,
    # arti lama) dari "badan usaha" (scope_entity_id, FASE E-0).
    ent_names = {e["id"]: (e.get("short_name") or e.get("legal_name") or e["id"])
                 async for e in db.business_entities.find(
                     {}, {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1})}

    def _label(row):
        row = safe_doc(row)
        sid = row.get("scope_entity_id")
        row["scope_entity_name"] = ent_names.get(sid, "Tingkat grup" if not sid else sid)
        return row

    if is_paged(request):
        page, page_size, q, _sort = get_page_params(request)
        query = base
        if q:
            search = build_search(q, ["action", "resource", "user_name", "resource_id",
                                      "actor", "entity_type", "entity_id", "reason", "after.name", "after.number", "after.email"])
            query = {"$and": [base, search]}
        items, total = await fetch_page(db.audit_logs, query, page, page_size,
                                        sort_field="timestamp", sort_dir=-1)
        out = envelope(await attach_doc_numbers([_label(x) for x in items if x]), total, page, page_size)
        if pilihan:   # isi saringan layar: hanya nilai yang ada di catatan PT ini
            out["pilihan"] = {f: sorted(str(v) for v in await db.audit_logs.distinct(f, scope) if v)
                              for f in ("actor", "entity_type", "action")}
        return out
    logs = await db.audit_logs.find(base, {"_id": 0}).sort("timestamp", -1).to_list(500)
    # Fase 4 · R6 (G5-01) — `doc_number`: nomor dokumen/nama yang bisa dibaca (bukan id teknis `so_3ee0…`).
    return await attach_doc_numbers([_label(log) for log in logs if log])


def _hash_status(row: Dict[str, Any]) -> str:
    """Hitung ulang sidik isi GN-14: ok | mismatch (baris diubah sesudah ditulis) | unsigned (baris lama)."""
    stored = row.get("content_hash")
    if not stored:
        return "unsigned"
    body = {k: v for k, v in row.items() if k not in ("content_hash", "_id")}
    calc = hashlib.sha256(json.dumps(body, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()
    return "ok" if calc == stored else "mismatch"


@router.get("/audit-logs/resource")
async def resource_audit_history(request: Request, entity_type: str = Query(..., min_length=1),
                                 entity_id: str = Query(..., min_length=1),
                                 limit: int = Query(200, ge=1, le=500)) -> Any:
    """Riwayat perubahan satu sumber daya (mis. gl_account/1-1100, customer/cust_x) untuk tab detail."""
    await require_permission(request, "audit", "view")
    ctx = await entity_ctx(request)
    base = resolve_list_scope_inherit(
        "audit_logs", {"entity_type": entity_type, "entity_id": entity_id}, ctx, None)
    ent_names = {e["id"]: (e.get("short_name") or e.get("legal_name") or e["id"])
                 async for e in db.business_entities.find(
                     {}, {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1})}
    total = await db.audit_logs.count_documents(base)
    rows = await db.audit_logs.find(base, {"_id": 0}).sort("timestamp", -1).to_list(limit)
    items = []
    for raw in rows:
        integrity = _hash_status(raw)
        row = safe_doc(raw)
        sid = row.get("scope_entity_id")
        layer = next((d.get("entity_id") for d in (row.get("after"), row.get("before"))
                      if isinstance(d, dict) and d.get("entity_id")), None)
        row.update({
            "integrity": integrity,
            "scope_entity_name": ent_names.get(sid, "Tingkat grup" if not sid else "Badan usaha tidak dikenal"),
            "layer_entity_id": layer,
            "layer_entity_name": ent_names.get(layer, "Badan usaha tidak dikenal") if layer else None,
        })
        items.append(row)
    return {"entity_type": entity_type, "entity_id": entity_id, "total": total,
            "truncated": total > len(items), "items": items}
