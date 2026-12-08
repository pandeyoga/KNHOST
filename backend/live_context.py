"""DS-T2 — wadah sinyal per permintaan (data seketika, spec §5.2-1).

Middleware `LiveSignalMiddleware` memasang `dict` di ContextVar sebelum memanggil aplikasi. Dict yang sama
dibagikan **lewat referensi**, jadi tulisan dari dependensi/handler yang berjalan di konteks salinan (task lain)
tetap terlihat oleh middleware setelah jawaban selesai.

Modul ini sengaja tidak mengimpor FastAPI maupun service (diimpor oleh `request_context`).
"""
from contextvars import ContextVar, Token
from typing import Any, Dict, Iterable, Optional, Tuple

_holder: ContextVar[Optional[Dict[str, Any]]] = ContextVar("kn_live_holder", default=None)


def begin() -> Tuple[Token, Dict[str, Any]]:
    """Pasang wadah kosong; kembalikan (token reset, wadah)."""
    holder: Dict[str, Any] = {"actor": None, "active_entity": None, "entity_ids": [], "ids": [], "kind": "",
                              "topics": []}
    return _holder.set(holder), holder


def end(token: Token) -> None:
    _holder.reset(token)


def current() -> Optional[Dict[str, Any]]:
    return _holder.get()


def note_actor(user: Optional[Dict[str, Any]]) -> None:
    h = _holder.get()
    if h is not None and user:
        h["actor"] = user


def note_entity(entity_id: Optional[str]) -> None:
    h = _holder.get()
    if h is not None and entity_id:
        h["active_entity"] = entity_id


def _tambah(target: list, items: Iterable[str]) -> None:
    for x in items or ():
        if x and x not in target:
            target.append(x)


def mark(*, entity_ids: Iterable[str] = (), ids: Iterable[str] = (), kind: str = "",
         topics: Iterable[str] = ()) -> None:
    """Tandai eksplisit PT pemilik / id dokumen / jenis / topik tambahan. Tanpa wadah = no-op."""
    h = _holder.get()
    if h is None:
        return
    _tambah(h["entity_ids"], entity_ids)
    _tambah(h["ids"], ids)
    _tambah(h["topics"], topics)
    if kind:
        h["kind"] = kind
