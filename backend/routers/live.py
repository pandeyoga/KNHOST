"""DS-T4 — saluran SSE "data seketika" untuk layar web (spec §5.4, §5.5).

* `GET /api/live` — cukup login (Bearer atau cookie sesi, sama dengan API biasa). Cakupan = PT yang boleh dioperasikan
  pengguna (`entity_scope.allowed_entities_for`), dihitung ulang tiap 60 dtk dari token sesi yang sama: sesi dicabut
  atau kedaluwarsa, atau pengguna nonaktif → `bye auth`. Sinyal tidak disaring per izin modul (§11-4): isinya hanya nama
  topik dan id, datanya tetap dijaga API. Query opsional `topics=a,b,c`; header `Last-Event-ID` untuk replay.
* `GET /api/live/status` — diagnostik (izin `settings.view`): koneksi per jenis, sinyal per menit, antrean penuh,
  hitungan aturan PT pemilik (§5.4a).

Penjaga matriks izin (`tests_mem/sapuan_izin.py`, `LEWATI_PERSIS`) melewati tepat dua jalur aliran, `/api/live` dan
`/api/handheld/live` (aliran SSE tidak pernah selesai sendiri); `/api/live/status` tetap disapu.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Request

from dependencies import current_user, extract_token, require_permission
from entity_scope import allowed_entities_for
from services.lingkup_gudang import semua_pt
from services import live_stream
from services.live_bus import bus
from services.tracking_service import auth_ws_token

router = APIRouter(prefix="/api", tags=["live"])


@router.get("/live/status")
async def live_status(request: Request) -> Dict[str, Any]:
    await require_permission(request, "settings", "view")
    return bus.stats()


@router.get("/live")
async def live(request: Request, topics: str = ""):
    user = await current_user(request)
    entities = await semua_pt(user) or await allowed_entities_for(user)   # G3-A — petugas gudang mendengar semua PT
    token = extract_token(request)

    async def reauth() -> Optional[List[str]]:
        # Kontrak kedaluwarsa sama dengan HTTP, tanpa memperpanjang sesi: koneksi SSE saja tidak membuat sesi abadi.
        masih = await auth_ws_token(token)
        return (await semua_pt(masih) or await allowed_entities_for(masih)) if masih else None

    return live_stream.live_response(request, user_id=user["id"], entities=entities, kind="web", topics=topics,
                                     reauth=reauth)
