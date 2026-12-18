"""Klien HTTP ERP (urllib, tanpa dependensi). Device key dikirim di header `X-Device-Key`, tidak pernah di-log.

Pengalihan (3xx) TIDAK diikuti: urllib mengikuti 3xx untuk GET tetapi tidak untuk POST, sehingga `check` dulu bilang
"ERP ok" padahal semua POST gagal (K12). Sekarang 3xx = galat jelas dengan tujuan pengalihannya. Jawaban 2xx yang
bukan JSON (proksi/portal membalas HTML) = ERP tidak terjangkau (dicoba ulang, P1).
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from . import VERSION


class ErpUnavailable(Exception):
    """Jaringan putus / timeout / 5xx / jawaban bukan JSON — boleh dicoba ulang dengan identitas yang sama."""


class ErpError(Exception):
    def __init__(self, status: int, code: str, message: str, body: Any = None, retryable: bool = False):
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message, self.body, self.retryable = status, code, message, body, retryable

    @property
    def auth(self) -> bool:
        """401/403 = autentikasi perangkat (key ditolak / perangkat nonaktif) — kontrak K-C."""
        return self.status in (401, 403)


def _detail(body: Any) -> Tuple[str, str, bool]:
    d = body.get("detail") if isinstance(body, dict) else body
    if isinstance(d, dict):
        return str(d.get("code") or ""), str(d.get("message") or d), bool(d.get("retryable"))
    return "", str(d), False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401, ANN001
        return None   # → HTTPError 3xx ditangani di _req


class ErpClient:
    def __init__(self, base_url: str, device_key: str, instance_id: str, *, verify_tls: bool = True,
                 timeout_s: float = 15.0):
        self.base = base_url.rstrip("/")
        self._key = device_key
        self.instance_id = instance_id
        self.timeout = timeout_s
        ctx = None if verify_tls else ssl._create_unverified_context()  # noqa: SLF001 — hanya bila diminta
        self._opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ctx))

    def _req(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={
            "X-Device-Key": self._key, "X-Connector-Instance": self.instance_id, "Content-Type": "application/json",
            "Accept": "application/json", "User-Agent": f"kn-printer-connector/{VERSION}"})
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                raw = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                status = resp.status
        except urllib.error.HTTPError as e:
            if 300 <= e.code < 400:
                loc = e.headers.get("Location", "?") if e.headers else "?"
                raise ErpError(e.code, "REDIRECT", f"ERP mengalihkan {method} {path} ke {loc} — isi erp_url dengan "
                                                   "alamat akhir (https://…/api), bukan alamat yang dialihkan")
            try:
                parsed = json.loads(e.read() or b"{}")
            except ValueError:
                parsed = {}
            if e.code >= 500 or e.code == 429:
                raise ErpUnavailable(f"HTTP {e.code}")
            code, msg, retry = _detail(parsed)
            raise ErpError(e.code, code or f"HTTP_{e.code}", msg, parsed, retry)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            raise ErpUnavailable(str(e))
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except ValueError:
            raise ErpUnavailable(f"jawaban ERP bukan JSON (HTTP {status}, {ctype or 'tanpa Content-Type'}) — "
                                 "proksi/portal di antara PC dan ERP?")
        if not isinstance(parsed, dict):
            raise ErpUnavailable(f"bentuk jawaban ERP tidak dikenal (HTTP {status}, {type(parsed).__name__})")
        return parsed

    def config(self) -> Dict[str, Any]:
        return self._req("GET", "/rfid/printer-agent/config")

    def telemetry(self, body: Dict[str, Any]) -> Dict[str, Any]:
        return self._req("POST", "/rfid/printer-agent/telemetry", {**body, "instance_id": self.instance_id})

    def claim(self, limit: int = 1) -> Dict[str, Any]:
        return self._req("POST", "/rfid/device-jobs/claim", {"limit": limit, "instance_id": self.instance_id})

    def attempt(self, job_id: str, attempt_id: str) -> Dict[str, Any]:
        return self._req("GET", f"/rfid/device-jobs/{job_id}/attempts/{attempt_id}")

    def renew(self, job_id: str, attempt_id: str) -> Dict[str, Any]:
        return self._req("POST", f"/rfid/device-jobs/{job_id}/attempts/{attempt_id}/renew",
                         {"instance_id": self.instance_id})

    def start(self, job_id: str, attempt_id: str, item_ids: List[str], revision: Optional[int]) -> Dict[str, Any]:
        return self._req("POST", f"/rfid/device-jobs/{job_id}/attempts/{attempt_id}/start",
                         {"item_ids": item_ids, "job_revision": revision, "instance_id": self.instance_id})

    def results(self, job_id: str, attempt_id: str, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        return self._req("POST", f"/rfid/device-jobs/{job_id}/attempts/{attempt_id}/results",
                         {"results": results, "instance_id": self.instance_id})
