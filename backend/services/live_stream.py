"""Saluran SSE "data seketika" (DS-T4, spec §5.1, §5.4, §5.5) — format event, generator per koneksi, jawaban HTTP.

Dipakai `routers/live.py` (`GET /api/live`, web) dan `routers/handheld.py` (`GET /api/handheld/live`). Router
mengautentikasi dan menghitung cakupan awal, lalu `live_response` berlangganan ke hub dan mengalirkan `sse_events`.

Urutan per koneksi: berlangganan dulu → hitung replay `Last-Event-ID` (`bus.since`, tersaring untuk pelanggan ini) →
`hello` → event replay → loop antrean. Event yang terbit di antara berlangganan dan replay ada di penyangga DAN di
antrean; seq terakhir yang terkirim mencegahnya terkirim dua kali. Detak `: ping` setelah `heartbeat_s` tanpa byte.
Tiap `reauth_s` cakupan dihitung ulang lewat `reauth()`: None (sesi dicabut/kedaluwarsa, pengguna nonaktif, perangkat
dicabut) → `bye auth`; galat tak terduga (mis. database) → `bye restart`, klien menyambung ulang. Penanda `None` di
antrean (`close_all`, antrean penuh) → `bye` dengan `closed_reason`. Pelanggan selalu dilepas di `finally` (putus klien
membatalkan generator), dan sekali lagi oleh jawaban HTTP bila generator tidak sempat berjalan.

Saklar mati: env `KN_LIVE=0` (dibaca tiap permintaan) → jawaban hanya `bye disabled`, tanpa pelanggan.

Berhenti: uvicorn menunggu semua koneksi selesai sebelum berhenti, sedangkan aliran SSE tidak pernah selesai sendiri.
Tanpa kait, `--reload` menggantung selama satu tab memegang `/api/live` dan restart produksi menunggu SIGKILL (lifespan
shutdown terlewat). Karena itu `Server.handle_exit` uvicorn dibungkus saat modul dimuat (`_pasang_kait_uvicorn`).
"""
import asyncio
import functools
import json
import logging
import os
import time
from typing import AsyncIterator, Awaitable, Callable, Iterable, Optional, Set

from fastapi import Request
from fastapi.responses import StreamingResponse

from services.live_bus import HEARTBEAT_S, REAUTH_S, Subscriber, bus

logger = logging.getLogger(__name__)

PING = ": ping\n\n"
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}

Reauth = Callable[[], Awaitable[Optional[Iterable[str]]]]


def format_event(event: Optional[str], data: dict, id: Optional[int] = None) -> str:
    """Satu blok SSE. `id` hanya untuk event `change` (nomor `seq`, dipakai klien sebagai `Last-Event-ID`)."""
    teks = f"event: {event}\n" if event is not None else ""
    if id is not None:
        teks += f"id: {id}\n"
    return teks + "data: " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n\n"


def _bye(reason: str) -> str:
    return format_event("bye", {"reason": reason})


async def sse_events(sub: Subscriber, *, last_event_id: Optional[int], reauth: Reauth,
                     heartbeat_s: float = HEARTBEAT_S, reauth_s: float = REAUTH_S) -> AsyncIterator[str]:
    """Aliran teks SSE untuk pelanggan `sub` yang SUDAH berlangganan. Tanpa `last_event_id`: tanpa replay, resync
    false; dengan `last_event_id` di luar penyangga (atau dari proses sebelumnya): resync true, tanpa replay."""
    try:
        replay = [] if last_event_id is None else bus.since(last_event_id, sub)
        yield format_event("hello", {"seq": bus.last_seq, "resync": replay is None, "heartbeat_s": heartbeat_s})
        terkirim = 0
        for ev in replay or ():
            yield format_event("change", ev, ev["seq"])
            terkirim = ev["seq"]
        jam = time.monotonic
        byte_terakhir = jam()
        cek_berikut = byte_terakhir + reauth_s
        while True:
            if jam() >= cek_berikut:
                try:
                    cakupan = await reauth()
                except Exception:  # noqa: BLE001 — bukan soal sesi; klien menyambung ulang dan memuat ulang
                    logger.warning("[live] cek ulang sesi gagal — koneksi ditutup", exc_info=True)
                    yield _bye("restart")
                    return
                if cakupan is None:
                    yield _bye("auth")
                    return
                bus.set_scope(sub, cakupan)
                cek_berikut = jam() + reauth_s
            batas = min(byte_terakhir + heartbeat_s, cek_berikut)
            try:
                ev = await asyncio.wait_for(sub.queue.get(), timeout=max(0.0, batas - jam()))
            except asyncio.TimeoutError:
                if jam() - byte_terakhir >= heartbeat_s:
                    yield PING
                    byte_terakhir = jam()
                continue
            if ev is None or sub.closed_reason is not None:
                yield _bye(sub.closed_reason or "restart")
                return
            if ev["seq"] <= terkirim:
                continue
            yield format_event("change", ev, ev["seq"])
            terkirim = ev["seq"]
            byte_terakhir = jam()
    finally:
        bus.unsubscribe(sub)


class _SSEResponse(StreamingResponse):
    """`StreamingResponse` yang melepas pelanggan saat jawaban berakhir dengan cara apa pun — juga bila klien putus
    sebelum potongan pertama dan generator tidak pernah berjalan (`finally`-nya pun tidak)."""

    def __init__(self, gen: AsyncIterator[str], sub: Optional[Subscriber]):
        super().__init__(gen, media_type="text/event-stream", headers=SSE_HEADERS)
        self._sub = sub

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            if self._sub is not None:
                bus.unsubscribe(self._sub)


def sse_response(gen: AsyncIterator[str], sub: Optional[Subscriber] = None) -> StreamingResponse:
    """Jawaban SSE: `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`."""
    return _SSEResponse(gen, sub)


async def _hanya_bye(reason: str) -> AsyncIterator[str]:
    yield _bye(reason)


def enabled() -> bool:
    return os.environ.get("KN_LIVE", "1").strip() != "0"


def parse_topics(raw: Optional[str]) -> Optional[Set[str]]:
    """`topics=a,b,c` → {"a", "b", "c"}; kosong/tidak ada → None (semua topik)."""
    topik = {t.strip() for t in (raw or "").split(",") if t.strip()}
    return topik or None


def last_event_id(request: Request) -> Optional[int]:
    """Header `Last-Event-ID`; bukan bilangan bulat ≥ 0 → dianggap tidak ada."""
    raw = (request.headers.get("Last-Event-ID") or "").strip()
    return int(raw) if raw.isascii() and raw.isdigit() else None


def live_response(request: Request, *, user_id: str, entities: Iterable[str], kind: str, topics: Optional[str],
                  reauth: Reauth) -> StreamingResponse:
    """Jawaban satu koneksi SSE untuk pengguna yang sudah diautentikasi pemanggil (cakupan awal = `entities`)."""
    if not enabled():
        return sse_response(_hanya_bye("disabled"))
    if _berhenti:   # sinyal berhenti sudah diterima: jangan menambah koneksi yang menahan proses
        return sse_response(_hanya_bye("restart"))
    sub = bus.subscribe(user_id, entities, kind=kind, topics=parse_topics(topics))
    gen = sse_events(sub, last_event_id=last_event_id(request), reauth=reauth,
                     heartbeat_s=HEARTBEAT_S, reauth_s=REAUTH_S)   # dibaca saat dipanggil (uji menimpa REAUTH_S)
    return sse_response(gen, sub)


# ─── Berhenti bersama uvicorn ────────────────────────────────────────────────
_berhenti = False


def tutup_karena_berhenti() -> None:
    """Sinyal berhenti diterima: koneksi baru langsung `bye restart`, dan `bus.close_all("restart")` dijadwalkan di loop
    yang berjalan lewat `call_soon_threadsafe` (aman dari penangan sinyal loop maupun `signal.signal` di Windows)."""
    global _berhenti
    _berhenti = True
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return   # tanpa loop berjalan tidak ada aliran yang bisa terbuka
    loop.call_soon_threadsafe(lambda: loop.create_task(bus.close_all("restart")))


def _pasang_kait_uvicorn() -> None:
    """Bungkus `uvicorn.server.Server.handle_exit` sekali (aman bila modul dimuat ulang): tutup semua aliran, lalu
    penangan asli tetap berjalan. Uvicorn memuat aplikasi sebelum `install_signal_handlers()`, jadi tambalan tingkat
    kelas ini yang terpasang sebagai penangan SIGINT/SIGTERM. Tanpa uvicorn: tidak melakukan apa pun."""
    try:
        from uvicorn.server import Server
    except Exception:  # noqa: BLE001 — uvicorn tidak terpasang / alat lain
        return
    asli = Server.handle_exit
    if getattr(asli, "_kn_live_tutup", False):
        return

    @functools.wraps(asli)
    def handle_exit(self, sig, frame):
        try:
            tutup_karena_berhenti()
        except Exception:  # noqa: BLE001 — berhenti tidak boleh gagal karena saluran SSE
            logger.warning("[live] gagal menutup aliran saat berhenti", exc_info=True)
        return asli(self, sig, frame)

    handle_exit._kn_live_tutup = True
    Server.handle_exit = handle_exit


_pasang_kait_uvicorn()
