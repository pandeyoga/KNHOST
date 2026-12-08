"""DS-T3 — `LiveSignalMiddleware`: sinyal "data seketika" untuk permintaan tulis 2xx (spec §5.2-1).

ASGI murni (bukan `BaseHTTPMiddleware`). Hanya `POST|PUT|PATCH|DELETE` di bawah `/api/` yang tidak dikecualikan
(`live_topics.excluded`). Wadah per permintaan (`live_context.begin`) dipasang sebelum aplikasi dalam dipanggil, jadi
`current_user` (pelaku, entitas aktif) dan `live_context.mark(...)` di handler mengisinya — juga dari task salinan
middleware `BaseHTTPMiddleware` di dalam. Badan jawaban hanya DISALIN (JSON, ≤ 256 KB) untuk aturan 2 §5.4a; jawaban
selalu diteruskan potong demi potong apa adanya. Sinyal diterbitkan setelah aplikasi dalam selesai (potongan terakhir
sudah terkirim; `BackgroundTasks` sudah berjalan), hanya untuk 2xx, dan tidak untuk balasan idempoten yang diputar.

Sinyal tidak pernah menggagalkan permintaan: galat penangkapan/penentuan/penerbitan dicatat lalu diabaikan.
Saklar mati: env `KN_LIVE=0` → diteruskan tanpa menangkap apa pun.
"""
from __future__ import annotations

import logging
import os
from typing import Any

from starlette.datastructures import Headers

import live_context
from services import live_signal, live_topics

logger = logging.getLogger(__name__)

_TULIS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class LiveSignalMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope.get("type") != "http" or scope.get("method") not in _TULIS
                or os.environ.get("KN_LIVE", "1").strip() == "0"):
            return await self.app(scope, receive, send)
        path = scope.get("path") or ""
        if not path.startswith("/api/") or live_topics.excluded(path):
            return await self.app(scope, receive, send)

        token, holder = live_context.begin()
        # `mati` = permintaan ini tidak bersinyal (galat penangkapan, atau balasan idempoten yang diputar ulang).
        # `selesai` = potongan badan terakhir sudah diserahkan ke server.
        st = {"status": 0, "salin": False, "badan": bytearray(), "mati": False, "selesai": False}

        def _tangkap(message) -> None:
            if message["type"] == "http.response.start":
                st["status"] = int(message.get("status") or 0)
                h = Headers(raw=message.get("headers") or [])
                if h.get("x-idempotent-replay", "").strip().lower() == "true":
                    st["mati"] = True   # jawaban tersimpan diputar tanpa menjalankan handler: tidak ada yang berubah
                    return
                panjang = h.get("content-length", "")
                st["salin"] = (200 <= st["status"] < 300 and "json" in h.get("content-type", "").lower()
                               and not (panjang.isdigit() and int(panjang) > live_signal.BODY_MAX))
            elif message["type"] == "http.response.body" and st["salin"]:
                st["badan"] += message.get("body") or b""
                if len(st["badan"]) > live_signal.BODY_MAX:   # terlalu besar: berhenti menyalin, aturan 2 dilewati
                    st["salin"] = False
                    st["badan"] = bytearray()

        async def kirim(message) -> None:
            if not st["mati"]:
                try:
                    _tangkap(message)
                except Exception as exc:  # noqa: BLE001 — sinyal tidak boleh menggagalkan permintaan
                    st["mati"] = True
                    logger.warning("[live] sinyal gagal diabaikan: %s", exc)
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                st["selesai"] = True

        try:
            await self.app(scope, receive, kirim)
            # Emit SETELAH aplikasi selesai, bukan di dalam `send`: `StreamingResponse` mengirim dari task group
            # bersama pendengar putus, yang membatalkan grup begitu potongan terakhir terkirim — emit yang sedang
            # menunggu DB (aturan 4) dulu ikut batal diam-diam.
            if st["selesai"] and not st["mati"] and 200 <= st["status"] < 300:
                try:
                    badan = bytes(st["badan"]) if st["salin"] else None
                    await live_signal.emit(path, Headers(scope=scope), holder, badan)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("[live] sinyal gagal diabaikan: %s", exc)
        finally:
            live_context.end(token)
