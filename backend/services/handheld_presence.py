"""Penanda "sedang dikerjakan" per dokumen handheld.

Keputusan pemilik 7 Des 2026: tugas per lokasi, semua operator boleh melihat semua dokumen, tetapi statusnya harus
jelas — dokumen yang sedang dibuka operator lain diberi label supaya tidak dikerjakan dobel. Bukan kunci: hanya
penanda. Alat mengirim `touch(active=True)` saat dokumen dibuka dan berkala (±60 dtk) selama terbuka; `active=False`
saat ditutup. Penanda tanpa sinyal > TTL_S dianggap selesai (alat mati / kehilangan sinyal).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from core_utils import now_iso
from db import db
from services.handheld_core import HandheldCtx

PRESENCE = "handheld_presence"
TTL_S = 180
_ready = {"ok": False}


def _since() -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=TTL_S)).isoformat()


async def ensure_indexes() -> None:
    if _ready["ok"]:
        return
    await db[PRESENCE].create_index("id", unique=True)
    await db[PRESENCE].create_index([("kind", 1), ("doc_id", 1), ("last_seen", -1)])
    _ready["ok"] = True


async def touch(ctx: HandheldCtx, kind: str, doc_id: str, active: bool) -> Dict[str, Any]:
    await ensure_indexes()
    key = f"{kind}:{doc_id}:{ctx.user['id']}"
    if active:
        now = now_iso()
        await db[PRESENCE].update_one({"id": key}, {
            "$set": {"kind": kind, "doc_id": doc_id, "user_id": ctx.user["id"], "user_name": ctx.actor_name,
                     "device_id": ctx.device["id"], "device_code": ctx.device.get("code") or "", "last_seen": now},
            "$setOnInsert": {"id": key, "started_at": now}}, upsert=True)
    else:
        await db[PRESENCE].delete_one({"id": key})
    return {"working": (await working(kind, [doc_id], ctx.user["id"])).get(doc_id, [])}


async def working(kind: str, doc_ids: List[str], me: str) -> Dict[str, List[Dict[str, Any]]]:
    """doc_id → operator yang sedang membuka dokumen itu (sinyal ≤ TTL_S). `mine` = operator yang bertanya."""
    ids = [d for d in doc_ids if d]
    out: Dict[str, List[Dict[str, Any]]] = {}
    if not ids:
        return out
    async for p in db[PRESENCE].find({"kind": kind, "doc_id": {"$in": ids}, "last_seen": {"$gte": _since()}},
                                     {"_id": 0}).sort("started_at", 1):
        out.setdefault(p["doc_id"], []).append({"name": p.get("user_name") or "", "device": p.get("device_code") or "",
                                                "since": p.get("started_at"), "last_seen": p.get("last_seen"),
                                                "mine": p.get("user_id") == me})
    return out
