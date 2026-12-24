"""DS-T3 — penentuan PT pemilik sinyal (spec §5.4a) dan penerbitan sinyal tulis 2xx (§5.2-1).

Dipanggil `LiveSignalMiddleware` setelah jawaban 2xx selesai terkirim. Urutan `resolve` (berhenti di aturan pertama
yang menghasilkan PT):
  1. tanda eksplisit `live_context.mark(entity_ids=...)` dari handler;
  2. badan jawaban JSON: `entity_id`/`owner_entity_id` di tingkat atas, lalu `item`, lalu `data` (`all` diabaikan);
  3. entitas aktif permintaan, bila header `X-Entity-Id` bukan `all` dan path bukan handheld;
  4. sinyal umum (tanpa `ids`/pelaku/asal): cakupan = PT yang diizinkan pelaku; tanpa pelaku → semua pelanggan topik.
"""
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional

from services import live_topics
from services.live_bus import bus

HANDHELD_PREFIX = "/api/handheld/"   # handheld tidak mengirim X-Entity-Id: entitas aktifnya PT rumah operator
BODY_MAX = 256 * 1024                # badan jawaban dibaca ≤ 256 KB
ORIGIN_MAX = 64                      # `X-Live-Client` dari klien, disimpan di penyangga & antrean: dipotong
_KUNCI_PT = ("entity_id", "owner_entity_id")
_WADAH = ("item", "data")


@dataclass
class Resolution:
    rule: int
    entity_ids: List[str]
    exact: bool
    generic_scope: Optional[List[str]]


def _pt_di(obj: Any) -> List[str]:
    if not isinstance(obj, dict):
        return []
    hasil: List[str] = []
    for k in _KUNCI_PT:
        v = obj.get(k)
        if isinstance(v, str) and v and v != "all" and v not in hasil:
            hasil.append(v)
    return hasil


def _pt_dari_badan(body: Optional[bytes]) -> List[str]:
    """PT dari badan jawaban: tingkat atas dulu, lalu `item`, lalu `data`. Bukan JSON objek → kosong."""
    if not body:
        return []
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return []
    if not isinstance(data, dict):
        return []
    for obj in (data, *(data.get(k) for k in _WADAH)):
        pt = _pt_di(obj)
        if pt:
            return pt
    return []


async def resolve(path: str, entity_header: str, holder: dict, body: Optional[bytes]) -> Resolution:
    tanda = [e for e in (holder.get("entity_ids") or []) if e]
    if tanda:
        return Resolution(1, list(tanda), True, None)
    pt = _pt_dari_badan(body)
    if pt:
        return Resolution(2, pt, True, None)
    actor = holder.get("actor")
    if actor:   # G3-A — petugas gudang mengerjakan barang PT mana pun; PT aktifnya bukan petunjuk PT dokumennya
        from services.lingkup_gudang import semua_pt
        semua = await semua_pt(actor)
        if semua:
            return Resolution(4, [], False, semua)
    aktif = holder.get("active_entity")
    if aktif and (entity_header or "").strip().lower() != "all" and not (path or "").startswith(HANDHELD_PREFIX):
        return Resolution(3, [aktif], True, None)
    scope = None
    if actor:
        import entity_scope  # impor lambat: entity_scope menarik dependencies/db
        scope = list(await entity_scope.allowed_entities_for(actor))
    return Resolution(4, [], False, scope)


def _pelaku(user: Optional[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    if not user or not user.get("id"):
        return None
    return {"id": user["id"], "name": user.get("name") or user.get("email") or ""}


async def emit(path: str, headers: Mapping[str, str], holder: dict, body: Optional[bytes]) -> None:
    """Terbitkan satu sinyal untuk permintaan tulis 2xx yang sudah selesai dijawab."""
    h = {str(k).lower(): v for k, v in headers.items()}
    actor = holder.get("actor")
    milik_sendiri = live_topics.own_only(path)
    if milik_sendiri and not _pelaku(actor):
        return  # sinyal "hanya pelaku" tanpa pelaku tidak punya penerima
    topics = live_topics.topics_for(path)
    for t in holder.get("topics") or []:   # `mark(topics=…)` = topik TAMBAHAN: path dulu, tanpa ganda
        if t and t not in topics:
            topics.append(t)
    if not topics:
        return
    res = await resolve(path, h.get("x-entity-id", ""), holder, body)
    if res.exact:
        ids = list(holder.get("ids") or []) or live_topics.ids_from_path(path)
        pelaku, asal = _pelaku(actor), (h.get("x-live-client") or "")[:ORIGIN_MAX]
    else:  # sinyal umum: id, pelaku, dan asal dibuang di sini (hub juga membuangnya)
        ids, pelaku, asal = [], None, ""
    bus.publish(topics, entity_ids=res.entity_ids, exact=res.exact, generic_scope=res.generic_scope, ids=ids,
                actor=pelaku, origin=asal, kind=holder.get("kind") or "",
                user_ids=[actor["id"]] if milik_sendiri else (), rule=res.rule)
