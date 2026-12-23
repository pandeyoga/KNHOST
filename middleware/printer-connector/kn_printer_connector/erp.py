"""Klien HTTP ERP (pustaka standar, tanpa dependensi). Device key dikirim di header `X-Device-Key`, tidak pernah di-log.

Pengalihan (3xx) TIDAK diikuti: urllib mengikuti 3xx untuk GET tetapi tidak untuk POST, sehingga `check` dulu bilang
"ERP ok" padahal semua POST gagal (K12). Sekarang 3xx = galat jelas dengan tujuan pengalihannya. Jawaban 2xx yang
bukan JSON (proksi/portal membalas HTML) = ERP tidak terjangkau (dicoba ulang, P1).

0.2.2 (B3) — SATU koneksi HTTP(S) tahan-lama (keep-alive) per klien: dulu tiap panggilan membuka koneksi + jabat
tangan TLS baru (±0,2 dtk per panggilan ke VPS). Kebijakan tetap sama: tanpa ikut pengalihan (http.client memang tidak
mengikuti 3xx), verifikasi TLS sama dengan urllib (konteks bawaan; `verify_tls=false` hanya bila diminta), batas waktu
`timeout_s` per operasi soket, pemetaan galat sama (5xx/429/jaringan/bukan JSON → ErpUnavailable, 4xx → ErpError).

Koneksi yang sudah dipakai lalu ternyata ditutup server (batas diam keep-alive) → disambung ulang SEKALI dan permintaan
diulang HANYA bila aman: permintaan gagal sebelum terkirim utuh, atau endpoint idempoten. Semua endpoint kontrak
`kn-printer-1` yang dipakai connector idempoten di ERP (backend/services/rfid_printer_protocol.py):
  · GET config / status attempt — baca saja;
  · telemetri — menimpa status terakhir perangkat;
  · klaim — lease STABIL per perangkat+instance: klaim ulang oleh instance yang sama = attempt SAMA (redelivered),
    tanpa menaikkan `print_attempts`;
  · renew — memperpanjang lease attempt yang sama;
  · start — "Idempoten": item yang sudah `started` oleh attempt ini dijawab `accepted` (`replay: true`);
  · results — idempoten per `result_event_id` (ulangan = `duplicate`).
Batas waktu (timeout) TIDAK diulang (server mungkin masih memproses) → ErpUnavailable seperti dulu; connector mengulang
pada langkah berikut dengan identitas yang sama. Koneksi baru yang gagal tidak diulang (sama dengan perilaku lama).

`keepalive=False` (config `http_keepalive: false`) atau proksi sistem yang berlaku untuk alamat ERP → jalur lama urllib
(koneksi baru per panggilan, proksi dihormati).

`time_limit(dtk)` (perbaikan tinjauan P1) — batas waktu TOTAL yang pendek untuk panggilan di dalamnya (dipakai lapor
hasil di antara label): tiap operasi soket diberi sisa waktu, sambung ulang hanya bila masih ada sisa; habis →
ErpUnavailable. Batas per operasi soket, bukan batas keras jam dinding (server yang mengirim byte sangat pelan masih
bisa sedikit melewatinya).
"""
from __future__ import annotations

import contextlib
import http.client
import json
import ssl
import threading
import time
import urllib.error
import urllib.parse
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


# Tanda koneksi tahan-lama sudah ditutup lawan (bukan timeout): boleh sambung ulang sekali.
_STALE = (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, http.client.RemoteDisconnected,
          http.client.ImproperConnectionState, ssl.SSLEOFError, ssl.SSLZeroReturnError)


class ErpClient:
    def __init__(self, base_url: str, device_key: str, instance_id: str, *, verify_tls: bool = True,
                 timeout_s: float = 15.0, keepalive: bool = True):
        self.base = base_url.rstrip("/")
        self._key = device_key
        self.instance_id = instance_id
        self.timeout = timeout_s
        ctx = None if verify_tls else ssl._create_unverified_context()  # noqa: SLF001 — hanya bila diminta
        self._ctx = ctx                       # None = konteks bawaan http.client/urllib (verifikasi sertifikat + nama)
        self._opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ctx))
        parts = urllib.parse.urlsplit(self.base)
        self._scheme = parts.scheme
        self._host = parts.hostname or ""
        self._port = parts.port
        self._prefix = parts.path.rstrip("/")
        self.keepalive = bool(keepalive) and self._scheme in ("http", "https") and bool(self._host) \
            and not self._proxied()
        self._conn: Optional[http.client.HTTPConnection] = None
        self._lock = threading.Lock()
        self._limit: Optional[float] = None    # batas waktu total aktif (time_limit), None = timeout_s biasa
        self.connections_opened = 0           # diagnosa/uji: jumlah koneksi baru yang dibuka (jalur keep-alive)
        self.reconnects = 0                   # diagnosa/uji: sambung ulang sesudah koneksi tahan-lama ditutup lawan

    def _proxied(self) -> bool:
        """Proksi sistem (variabel lingkungan / registri Windows) berlaku untuk ERP → pakai jalur urllib lama."""
        proxies = urllib.request.getproxies()
        if not proxies.get(self._scheme):
            return False
        try:
            return not urllib.request.proxy_bypass(self._host)
        except Exception:  # noqa: BLE001 — tidak pasti: hormati proksi (jalur lama)
            return True

    def close(self) -> None:
        with self._lock:
            self._drop()

    @contextlib.contextmanager
    def time_limit(self, seconds: float):  # noqa: ANN201
        """Batas waktu total pendek untuk panggilan di dalam blok (lapor hasil di antara label, P1)."""
        prev, self._limit = self._limit, max(0.05, float(seconds))
        try:
            yield
        finally:
            self._limit = prev

    def _drop(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    def _new_conn(self) -> http.client.HTTPConnection:
        if self._scheme == "https":
            return http.client.HTTPSConnection(self._host, self._port, timeout=self.timeout, context=self._ctx)
        return http.client.HTTPConnection(self._host, self._port, timeout=self.timeout)

    def _headers(self) -> Dict[str, str]:
        return {"X-Device-Key": self._key, "X-Connector-Instance": self.instance_id,
                "Content-Type": "application/json", "Accept": "application/json",
                "User-Agent": f"kn-printer-connector/{VERSION}"}

    def _req(self, method: str, path: str, body: Optional[Dict[str, Any]] = None, *,
             idempotent: bool = False) -> Dict[str, Any]:
        data = json.dumps(body).encode() if body is not None else None
        deadline = time.monotonic() + self._limit if self._limit else None
        if not self.keepalive:
            return self._req_urllib(method, path, data, min(self.timeout, self._limit or self.timeout))
        with self._lock:
            return self._req_keepalive(method, path, data, idempotent, deadline)

    def _set_timeout(self, conn: http.client.HTTPConnection, t: float) -> None:
        conn.timeout = t
        if conn.sock is not None:
            try:
                conn.sock.settimeout(t)
            except OSError:
                pass

    def _req_keepalive(self, method: str, path: str, data: Optional[bytes], idempotent: bool,
                       deadline: Optional[float] = None) -> Dict[str, Any]:
        for attempt in (1, 2):
            t = self.timeout
            if deadline is not None:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise ErpUnavailable("batas waktu lapor habis")
                t = min(t, left)
            conn = self._conn if self._conn is not None else self._new_conn()
            self._conn = conn
            reused = conn.sock is not None    # False → request() membuka koneksi (dan jabat tangan TLS) baru
            if not reused:
                self.connections_opened += 1
            self._set_timeout(conn, t)
            sent = False
            try:
                conn.request(method, self._prefix + path, body=data, headers=self._headers())
                sent = True
                resp = conn.getresponse()
                raw = resp.read()
                status = resp.status
                ctype = resp.getheader("Content-Type", "") or ""
                loc = resp.getheader("Location")
                if resp.will_close:
                    self._drop()
                elif t != self.timeout:
                    self._set_timeout(conn, self.timeout)
            except _STALE as e:
                self._drop()
                # koneksi lama ditutup lawan: ulang SEKALI bila belum terkirim utuh, atau endpoint idempoten
                if attempt == 1 and reused and (idempotent or not sent):
                    self.reconnects += 1
                    continue
                raise ErpUnavailable(str(e) or type(e).__name__)
            except (OSError, http.client.HTTPException) as e:   # timeout, DNS, TLS, jaringan → TIDAK diulang
                self._drop()
                raise ErpUnavailable(str(e) or type(e).__name__)
            return self._parse(method, path, status, raw, ctype, loc)
        raise ErpUnavailable("koneksi ERP ditutup berulang")   # pragma: no cover — loop selalu return/raise

    def _parse(self, method: str, path: str, status: int, raw: bytes, ctype: str,
               loc: Optional[str]) -> Dict[str, Any]:
        if 300 <= status < 400:
            raise ErpError(status, "REDIRECT", f"ERP mengalihkan {method} {path} ke {loc or '?'} — isi erp_url dengan "
                                               "alamat akhir (https://…/api), bukan alamat yang dialihkan")
        if status >= 400:
            try:
                parsed = json.loads(raw or b"{}")
            except ValueError:
                parsed = {}
            if status >= 500 or status == 429:
                raise ErpUnavailable(f"HTTP {status}")
            code, msg, retry = _detail(parsed)
            raise ErpError(status, code or f"HTTP_{status}", msg, parsed, retry)
        return self._json(raw, status, ctype)

    @staticmethod
    def _json(raw: bytes, status: int, ctype: str) -> Dict[str, Any]:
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

    def _req_urllib(self, method: str, path: str, data: Optional[bytes],
                    timeout: Optional[float] = None) -> Dict[str, Any]:
        """Jalur lama (≤ 0.2.1): urllib, koneksi baru per panggilan, proksi sistem dihormati."""
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=self._headers())
        try:
            with self._opener.open(req, timeout=timeout or self.timeout) as resp:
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
        return self._json(raw, status, ctype)

    # ── endpoint kontrak kn-printer-1 (semuanya idempoten di ERP — lihat docstring modul) ──
    def config(self) -> Dict[str, Any]:
        return self._req("GET", "/rfid/printer-agent/config", idempotent=True)

    def telemetry(self, body: Dict[str, Any]) -> Dict[str, Any]:
        return self._req("POST", "/rfid/printer-agent/telemetry", {**body, "instance_id": self.instance_id},
                         idempotent=True)

    def claim(self, limit: int = 1) -> Dict[str, Any]:
        return self._req("POST", "/rfid/device-jobs/claim", {"limit": limit, "instance_id": self.instance_id},
                         idempotent=True)

    def attempt(self, job_id: str, attempt_id: str) -> Dict[str, Any]:
        return self._req("GET", f"/rfid/device-jobs/{job_id}/attempts/{attempt_id}", idempotent=True)

    def renew(self, job_id: str, attempt_id: str) -> Dict[str, Any]:
        return self._req("POST", f"/rfid/device-jobs/{job_id}/attempts/{attempt_id}/renew",
                         {"instance_id": self.instance_id}, idempotent=True)

    def start(self, job_id: str, attempt_id: str, item_ids: List[str], revision: Optional[int]) -> Dict[str, Any]:
        return self._req("POST", f"/rfid/device-jobs/{job_id}/attempts/{attempt_id}/start",
                         {"item_ids": item_ids, "job_revision": revision, "instance_id": self.instance_id},
                         idempotent=True)

    def results(self, job_id: str, attempt_id: str, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        return self._req("POST", f"/rfid/device-jobs/{job_id}/attempts/{attempt_id}/results",
                         {"results": results, "instance_id": self.instance_id}, idempotent=True)
