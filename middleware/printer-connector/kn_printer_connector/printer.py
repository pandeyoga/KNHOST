"""Adapter printer ZPL lewat TCP (port 9100) — kesiapan, kirim satu label, tunggu hasil.

Prinsip: penyerahan byte ke socket hanya berarti TERKIRIM, bukan tercetak. Hasil dinilai dari status printer dan
balasan RFID (^HV baca balik EPC / ^RVE). Timeout, balasan tak dikenal, atau galat apa pun sesudah payload mulai
dikirim = `unknown` — tidak pernah dianggap sukses. Semua perintah & format balasan BELUM TERBUKTI di CP30EN.

Dua mode status per printer (K-F):
  · `hs`   — `~HS` (+`~HQES`) sebelum label dan berulang selama menunggu; cetak terkonfirmasi hanya bila printer
             pernah terlihat sibuk atau balasan RFID datang, lalu kembali diam (K4).
  · `none` — TANPA `~HS/~HQES/~HI`: kesiapan = port TCP terbuka; kirim label, baca balasan selama `settle_s`. Chip
             terkonfirmasi hanya bila balasan ^HV/^RVE cocok; tanpa balasan apa pun → cetak & chip `unknown`.
"""
from __future__ import annotations

import socket
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from . import zpl_status as zs


class PrinterUnavailable(Exception):
    """Tidak tersambung / tidak siap SEBELUM payload dikirim — item belum menyentuh printer, aman dicoba lagi."""


@dataclass
class PrinterStatus:
    reachable: bool
    state: str                      # ready | printing | paused | paper_out | ribbon_out | head_open | error | offline | unknown
    detail: str = ""
    hs: Optional[zs.HostStatus] = None
    hqes: Optional[Dict[str, Any]] = None
    mode: str = "hs"
    checked_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    stray: str = field(default="", repr=False)   # teks di luar bingkai status (mis. balasan ^HV basi)

    @property
    def ready(self) -> bool:
        if self.mode == "none":       # tanpa pertanyaan status: port terbuka = boleh mengirim (bukan bukti siap)
            return self.reachable
        return self.reachable and self.state == "ready"

    def as_telemetry(self) -> Dict[str, Any]:
        flags: Dict[str, Any] = {}
        if self.hs:
            flags = {"paper_out": self.hs.paper_out, "paused": self.hs.paused, "head_up": self.hs.head_up,
                     "ribbon_out": self.hs.ribbon_out, "formats_in_buffer": self.hs.formats_in_buffer,
                     "labels_remaining": self.hs.labels_remaining}
        if self.hqes:
            flags["error_flags"] = self.hqes.get("error_flags")
            flags["errors"] = self.hqes.get("errors")
        return {"state": self.state, "reachable": self.reachable, "detail": self.detail, "flags": flags,
                "checked_at": self.checked_at, "status_mode": self.mode}


@dataclass
class Outcome:
    print_status: str               # confirmed | failed | unknown
    encode_status: str              # confirmed | failed | unknown | not_applicable
    evidence: Dict[str, Any]

    @property
    def result(self) -> str:
        if self.print_status == "failed" or self.encode_status == "failed":
            return "failed"
        if self.print_status == "confirmed" and self.encode_status in ("confirmed", "not_applicable"):
            return "confirmed"
        return "unknown"


def classify(hs: Optional[zs.HostStatus], hqes: Optional[Dict[str, Any]]) -> str:
    if hs is None:
        return "unknown"
    reason = hs.blocking_reason
    if reason:
        return reason
    if hqes and hqes.get("error"):
        errs = hqes.get("errors") or []
        return "paper_out" if "media_out" in errs else "head_open" if "head_open" in errs else \
            "ribbon_out" if "ribbon_out" in errs else "error"
    return "ready" if hs.idle else "printing"


def _safe(cb: Optional[Callable[..., Any]], *args: Any) -> Optional[str]:
    """Panggil callback worker (telemetri, perpanjang lease) — galatnya TIDAK boleh memutus penantian label (P1)."""
    if not cb:
        return None
    try:
        cb(*args)
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"[:200]
    return None


def _note(ev: Dict[str, Any], msg: str, first: bool = False) -> None:
    """Tambah keterangan ke `detail` bukti tanpa menimpa yang sudah ada (ERP menyimpan `detail` ≤ 300 huruf)."""
    cur = ev.get("detail")
    ev["detail"] = msg if not cur else (f"{msg} | {cur}" if first else f"{cur} | {msg}")


def judge_readback(hv: List[str], rv: List[Dict[str, Any]], epc: Optional[str], *, want_hv: bool, want_rv: bool,
                   recent_epcs: Optional[List[str]] = None) -> Dict[str, Any]:
    """K3 — nilai SEMUA balasan di jendela label, bukan hanya yang pertama.

    · EPC yang diharapkan ada di daftar ^HV → chip terkonfirmasi; balasan lain dicatat sebagai asing.
    · Tidak ada yang cocok: balasan yang sama dengan EPC label sebelumnya (`recent_epcs`) = basi → tidak dinilai;
      sisanya (kosong / EPC lain) = chip gagal / berisi EPC lain.
    · I1 — `^RVE` (`_+,n_`/`_-,n_`) TIDAK membawa EPC, jadi balasan basi label lain tidak bisa dibedakan: ia hanya boleh
      MENURUNKAN hasil ke `failed` (ada `-` di jendela), tidak pernah mengonfirmasi chip. Profil `rv` saja = `unknown`.
    Kembalian: {"parts": [...], "foreign": [...], "stale": [...], "matched": bool, "any": bool, "rv_failed": bool}
    """
    want = (epc or "").upper()
    recent = {e.upper() for e in (recent_epcs or []) if e and e.upper() != want}
    parts: List[str] = []
    foreign: List[str] = []
    stale: List[str] = []
    matched = False
    if want_hv:
        others = [x for x in hv if x != want]
        stale = [x for x in others if x in recent]
        foreign = [x for x in others if x not in recent]
        if want and want in hv:
            matched = True
            parts.append("confirmed")
        else:
            parts.append("failed" if foreign else "unknown")
    rv_failed = bool(want_rv and any(not r.get("ok") for r in rv))
    if rv_failed:
        parts.append("failed")
    return {"parts": parts, "foreign": foreign, "stale": stale, "matched": matched,
            "any": bool(hv or rv), "rv_failed": rv_failed}


def _encode(parts: List[str]) -> str:
    if not parts:
        return "unknown"
    return "failed" if "failed" in parts else "confirmed" if all(p == "confirmed" for p in parts) else "unknown"


RECV_TIMEOUT_S = 0.3   # batas satu recv(); _read_for memendekkannya ke sisa jendela baca (B1)


class ZplTcpPrinter:
    def __init__(self, host: str, port: int = 9100, connect_timeout_s: float = 3.0, io_timeout_s: float = 5.0,
                 status_mode: str = "hs", settle_s: float = 4.0, outcome_poll_s: float = 0.12,
                 outcome_tail_s: float = 0.1):
        self.host, self.port = host, port
        self.connect_timeout, self.io_timeout = connect_timeout_s, io_timeout_s
        self.status_mode = status_mode if status_mode in ("hs", "none") else "hs"
        self.settle_s = float(settle_s)
        # 0.2.2 (B1) — jeda baca per iterasi penantian hasil dan baca penutup (dulu tetap 0,4 / 0,3 dtk). Syarat
        # selesai TIDAK berubah; hanya seberapa cepat "pernah sibuk lalu siap + ^HV cocok" terlihat.
        self.outcome_poll_s = max(0.02, float(outcome_poll_s))
        self.outcome_tail_s = max(0.0, float(outcome_tail_s))

    def _connect(self) -> socket.socket:
        try:
            s = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
        except OSError as e:
            raise PrinterUnavailable(f"tidak tersambung ke {self.host}:{self.port} ({e})")
        s.settimeout(RECV_TIMEOUT_S)
        return s

    @staticmethod
    def _read_for(sock: socket.socket, seconds: float, until: Optional[Callable[[str], bool]] = None) -> str:
        """Baca sampai `seconds` habis / `until` terpenuhi. Printer menutup koneksi → ConnectionResetError (OSError),
        supaya pemanggil tahu koneksi putus (bukan berputar tanpa jeda di atas soket mati).

        B1: satu recv() dibatasi sisa jendela (dulu selalu ≤ 0,3 dtk, sehingga jendela 0,4 dtk bisa menjadi 0,6 dtk);
        batas soket dikembalikan ke 0,3 dtk sesudahnya (sendall memakai batas yang sama)."""
        buf, end = "", time.monotonic() + seconds
        try:
            while True:
                left = end - time.monotonic()
                if left <= 0:
                    break
                sock.settimeout(min(RECV_TIMEOUT_S, max(0.01, left)))
                try:
                    chunk = sock.recv(4096)
                except socket.timeout:
                    if until and until(buf):
                        break
                    continue
                if not chunk:
                    if buf:
                        return buf
                    raise ConnectionResetError("printer menutup koneksi")
                buf += chunk.decode("utf-8", "replace")
                if until and until(buf):
                    break
        finally:
            try:
                sock.settimeout(RECV_TIMEOUT_S)
            except OSError:
                pass
        return buf

    def _probe(self, sock: socket.socket, timeout: float) -> PrinterStatus:
        sock.sendall(b"~HS")
        raw = self._read_for(sock, timeout, lambda b: b.count(zs.ETX) >= 3)
        hs = zs.parse_hs(raw)
        hqes = None
        if hs is not None:
            sock.sendall(b"~HQES")
            hqes = zs.parse_hqes(self._read_for(sock, min(timeout, 1.5), lambda b: zs.ETX in b))
        state = classify(hs, hqes)
        return PrinterStatus(reachable=True, state=state, hs=hs, hqes=hqes,
                             detail="" if hs else "printer tidak menjawab ~HS (format status tidak dikenal/timeout)",
                             stray=zs._FRAME.sub("", raw).strip())  # noqa: SLF001

    def status(self, timeout: float = 3.0) -> PrinterStatus:
        try:
            sock = self._connect()
        except PrinterUnavailable as e:
            return PrinterStatus(reachable=False, state="offline", detail=str(e), mode=self.status_mode)
        try:
            if self.status_mode == "none":
                return PrinterStatus(reachable=True, state="unknown", mode="none",
                                     detail="status_mode none — ~HS tidak dikirim; hanya port TCP diperiksa")
            return self._probe(sock, timeout)
        except OSError as e:
            return PrinterStatus(reachable=False, state="offline", detail=f"putus saat cek status ({e})",
                                 mode=self.status_mode)
        finally:
            sock.close()

    def identify(self, timeout: float = 2.0) -> Optional[str]:
        if self.status_mode == "none":
            return None              # mode tanpa status: tidak ada perintah ~ apa pun ke printer
        try:
            sock = self._connect()
        except PrinterUnavailable:
            return None
        try:
            sock.sendall(b"~HI")
            return zs.parse_hi(self._read_for(sock, timeout, lambda b: zs.ETX in b))
        except OSError:
            return None
        finally:
            sock.close()

    def print_item(self, zpl: str, *, rfid: bool, epc: Optional[str], expected: Dict[str, Any],
                   on_sending: Callable[[], Any], on_sent: Callable[[], Any], outcome_timeout_s: float = 45.0,
                   pause_wait_s: float = 600.0, probe_timeout_s: float = 3.0,
                   stop: Optional[threading.Event] = None,
                   on_state: Optional[Callable[[PrinterStatus], Any]] = None,
                   on_tick: Optional[Callable[[], Any]] = None,
                   recent_epcs: Optional[List[str]] = None) -> Outcome:
        """Kirim SATU label lalu tunggu hasilnya. `on_sending` dipanggil (dan harus durable) SEBELUM byte pertama;
        bila mengembalikan False label tidak dikirim. Sesudah itu galat apa pun → hasil `unknown` (P1)."""
        sock = self._connect()  # gagal → PrinterUnavailable (belum terkirim)
        try:
            stale_pre = ""
            if self.status_mode == "hs":
                try:
                    pre = self._probe(sock, probe_timeout_s)
                except OSError as e:
                    raise PrinterUnavailable(f"putus saat cek status sebelum kirim ({e})")
                if not pre.ready:
                    raise PrinterUnavailable(f"printer belum siap ({pre.state}) {pre.detail}".strip())
                stale_pre = pre.stray
            if on_sending() is False:
                raise PrinterUnavailable("status ledger berubah — label tidak dikirim")
            na = "unknown" if rfid else "not_applicable"
            try:
                sock.sendall(zpl.encode("utf-8"))
            except OSError as e:
                return Outcome("unknown", na, {"source": "connector", "detail": f"putus saat mengirim payload ({e})",
                                               "printer_state": "offline", "status_mode": self.status_mode})
            primed = False
            if self.status_mode == "hs":
                try:   # ~HS langsung sesudah format: peluang terbesar melihat printer sibuk (K4)
                    sock.sendall(b"~HS")
                    primed = True
                except OSError:
                    pass
            try:
                on_sent()
                if self.status_mode == "none":
                    return self._await_none(sock, rfid=rfid, epc=epc, expected=expected, recent_epcs=recent_epcs,
                                            on_tick=on_tick)
                return self._await_outcome(sock, rfid=rfid, epc=epc, expected=expected, timeout=outcome_timeout_s,
                                           pause_wait=pause_wait_s, probe_timeout=probe_timeout_s, stop=stop,
                                           on_state=on_state, on_tick=on_tick, recent_epcs=recent_epcs,
                                           stale_pre=stale_pre, primed=primed)
            except Exception as e:  # noqa: BLE001 — payload sudah (mungkin) di printer: jangan pernah kirim ulang
                return Outcome("unknown", na, {
                    "source": "connector_error", "status_mode": self.status_mode,
                    "detail": f"galat connector sesudah payload dikirim ({type(e).__name__}: {e})"[:250]
                              + " — hasil fisik tidak diketahui, TIDAK dicetak ulang"})
        finally:
            try:
                sock.close()
            except OSError:
                pass

    # ── mode none ──
    def _await_none(self, sock: socket.socket, *, rfid: bool, epc: Optional[str], expected: Dict[str, Any],
                    recent_epcs: Optional[List[str]], on_tick: Optional[Callable[[], Any]]) -> Outcome:
        """Tanpa ~HS: baca balasan selama `settle_s` (jeda tetap; stop TIDAK memotongnya — paling lama settle_s).
        Berhenti lebih awal hanya bila EPC yang diharapkan sudah kembali (dan ≥ 1 dtk sejak kirim)."""
        want_hv = rfid and bool(expected.get("readback"))
        want_rv = rfid and bool(expected.get("encode_result"))
        replies, disconnected = "", False
        sent_at = time.monotonic()
        end = sent_at + self.settle_s
        cb_errors: List[str] = []
        while time.monotonic() < end:
            try:
                chunk = self._read_for(sock, min(0.3, max(0.05, end - time.monotonic())))
            except OSError:
                disconnected = True
                break
            replies += chunk
            err = _safe(on_tick)
            if err:
                cb_errors.append(err)
            if want_hv and epc and epc.upper() in zs.parse_hv(replies) and time.monotonic() - sent_at >= 1.0:
                if not want_rv or zs.parse_rv(replies):
                    break
        hv, rv = zs.parse_hv(replies), zs.parse_rv(replies)
        ev: Dict[str, Any] = {"source": "status_mode_none", "status_mode": "none", "printer_state": "unknown",
                              "busy_observed": None, "duplicate_replies": len(hv) > 1 or len(rv) > 1,
                              "waited_s": round(time.monotonic() - sent_at, 2),
                              "no_reply": not (hv or rv)}       # I3: pemutus menghitung label tanpa balasan apa pun
        if cb_errors:
            ev["callback_errors"] = cb_errors[:3]
        if disconnected:
            ev["disconnected"] = True
        if not rfid:
            _note(ev, "mode status none: label teks/QR tanpa bukti apa pun dari printer — cetak TIDAK "
                      "terkonfirmasi; periksa label fisik", first=True)
            return Outcome("unknown", "not_applicable", ev)
        j = judge_readback(hv, rv, epc, want_hv=want_hv, want_rv=want_rv, recent_epcs=recent_epcs)
        self._attach_readback(ev, epc, rv, j)
        enc = _encode(j["parts"])
        # cetak terkonfirmasi hanya dengan balasan ^HV label INI (cocok / asing, bukan basi). ^RVE bukan bukti cetak.
        fresh = bool(j["matched"] or j["foreign"])
        print_status = "confirmed" if fresh else "unknown"
        if fresh:
            ev["print_inferred_from"] = "readback"
            _note(ev, "mode status none: cetak DISIMPULKAN dari baca balik ^HV (printer tidak ditanya status) — label "
                      "fisik belum tentu keluar (mis. ribbon habis); periksa label", first=True)
        if enc == "failed":
            _note(ev, "encode gagal / EPC baca balik berbeda — label VOID atau tidak keluar, musnahkan sesuai SOP",
                  first=True)
        elif enc == "unknown":
            if want_hv:
                why = f"tidak ada balasan ^HV untuk EPC label ini dalam {self.settle_s:g} dtk"
            elif want_rv:
                why = "profil hanya ^RVE — ^RVE tidak membawa EPC, chip hanya terkonfirmasi lewat ^HV"
            else:
                why = "laporan encode tidak diminta profil"
            _note(ev, f"mode status none: {why} — cetak & chip TIDAK terkonfirmasi; verifikasi dengan C5", first=True)
        if expected.get("confirm_without_readback"):
            _note(ev, "'anggap tertulis' diabaikan untuk label RFID")
        return Outcome(print_status, enc, ev)

    @staticmethod
    def _attach_readback(ev: Dict[str, Any], epc: Optional[str], rv: List[Dict[str, Any]], j: Dict[str, Any]) -> None:
        if j["matched"]:
            ev["readback_epc"] = (epc or "").upper()
            ev["source"] = "printer_readback"
        elif j["foreign"]:
            ev["readback_epc"] = j["foreign"][-1]
            ev["source"] = "printer_readback"
        if rv:
            ev["encode_result"] = rv[-1]
        if j["foreign"] and j["matched"]:
            ev["foreign_replies"] = j["foreign"][:5]
        if j["stale"]:
            ev["stale_replies"] = j["stale"][:5]
        if j["matched"] and (j["foreign"] or j["stale"]):
            # ERP hanya menyimpan source/detail/readback_epc/... — tanda K3 juga ditulis di detail supaya terlihat
            short = lambda xs: ", ".join(".." + x[-8:] if x else "kosong" for x in xs[:3])  # noqa: E731
            _note(ev, "balasan ^HV lain di jendela label ini diabaikan" + (
                f" · basi (label sebelumnya): {short(j['stale'])}" if j["stale"] else "") + (
                f" · asing: {short(j['foreign'])}" if j["foreign"] else ""))

    # ── mode hs ──
    def _await_outcome(self, sock: socket.socket, *, rfid: bool, epc: Optional[str], expected: Dict[str, Any],
                       timeout: float, pause_wait: float, probe_timeout: float, stop: Optional[threading.Event],
                       on_state: Optional[Callable[[PrinterStatus], Any]], on_tick: Optional[Callable[[], Any]] = None,
                       recent_epcs: Optional[List[str]] = None, stale_pre: str = "", primed: bool = False) -> Outcome:
        want_hv = rfid and bool(expected.get("readback"))
        want_rv = rfid and bool(expected.get("encode_result"))
        replies = ""
        start = time.monotonic()
        deadline = start + timeout
        stop_cap: Optional[float] = None
        paused_since: Optional[float] = None
        done, last_state, disconnected, seen_busy = False, "printing", False, False
        never_busy_idle = False
        idle_seen_at: Optional[float] = None
        sent_at = start
        cb_errors: List[str] = []
        first = True
        want = (epc or "").upper()
        pre_hv = zs.parse_hv(stale_pre or "")
        recent = {e.upper() for e in (recent_epcs or []) + pre_hv if e and e.upper() != want}
        while time.monotonic() < deadline:
            if stop is not None and stop.is_set() and stop_cap is None:
                # K1 — berhenti rapi: label yang sedang berjalan diberi waktu selesai, paling lama `timeout` lagi
                stop_cap = time.monotonic() + timeout
                deadline = min(deadline, stop_cap)
            try:
                if not first:
                    replies += self._read_for(sock, self.outcome_poll_s)
                if not (first and primed):
                    sock.sendall(b"~HS")
                first = False
                raw = self._read_for(sock, probe_timeout, lambda b: b.count(zs.ETX) >= 3)
            except OSError:
                disconnected = True
                break
            # balasan RFID dapat datang bercampur dengan bingkai status
            replies += zs._FRAME.sub("", raw)  # noqa: SLF001
            hs = zs.parse_hs(raw)
            st = PrinterStatus(reachable=True, state=classify(hs, None), hs=hs,
                               detail="" if hs else "tidak ada jawaban ~HS")
            last_state = st.state
            for cb, arg in ((on_state, (st,)), (on_tick, ())):
                err = _safe(cb, *arg)
                if err and len(cb_errors) < 3:
                    cb_errors.append(err)
            if hs is None:
                continue
            if hs.blocking_reason:
                if paused_since is None:
                    paused_since = time.monotonic()
                    deadline = max(deadline, paused_since + pause_wait)   # tunggu operator memasang kertas, dll.
                    if stop_cap is not None:
                        deadline = min(deadline, stop_cap)
                continue
            paused_since = None
            # balasan basi (EPC label sebelumnya) tidak menghentikan penantian balasan label ini (K3)
            got_hv = any(x == want or x not in recent for x in zs.parse_hv(replies))
            got = (got_hv or not want_hv) and (bool(zs.parse_rv(replies)) or not want_rv)
            t = time.monotonic()
            if not hs.idle:
                seen_busy, idle_seen_at = True, None
                continue
            # ~HS bisa dijawab SEBELUM format diterima printer → "diam" palsu (A3). Selesai hanya bila printer pernah
            # terlihat sibuk atau balasan ^HV label ini datang (K4); diam tanpa keduanya → cetak TIDAK terkonfirmasi.
            # ^RVE tidak membawa EPC → tidak pernah dipakai sebagai bukti cetak (I1).
            idle_seen_at = idle_seen_at or t
            if (want_hv or want_rv) and got and (seen_busy or (want_hv and got_hv and t - sent_at > 1.0)):
                done = True
                break
            if not (want_hv or want_rv) and seen_busy:
                done = True
                break
            if t - idle_seen_at > 2.5:
                if seen_busy:            # diam tanpa balasan RFID: cetak selesai, encode tidak pasti
                    done = True
                else:
                    never_busy_idle = True
                break
        try:   # baca penutup: balasan ganda/terlambat label INI (B1: dulu tetap 0,3 dtk)
            if self.outcome_tail_s > 0:
                replies += self._read_for(sock, self.outcome_tail_s)
        except OSError:
            pass
        hv, rv = zs.parse_hv(replies), zs.parse_rv(replies)
        ev: Dict[str, Any] = {"source": "printer_status", "status_mode": "hs", "printer_state": last_state,
                              "busy_observed": seen_busy, "duplicate_replies": len(hv) > 1 or len(rv) > 1}
        if cb_errors:
            ev["callback_errors"] = cb_errors
        if pre_hv:
            ev["stale_before_send"] = pre_hv[:5]
        j = judge_readback(hv, rv, epc, want_hv=want_hv, want_rv=want_rv, recent_epcs=sorted(recent))
        if rfid:
            self._attach_readback(ev, epc, rv, j)
        if never_busy_idle and j["any"] and (j["matched"] or j["foreign"]):
            done, never_busy_idle = True, False   # balasan RFID label ini = bukti printer memproses format
        print_status = "confirmed" if done else "unknown"
        if not done:
            if never_busy_idle:
                why = ("printer tidak pernah terlihat sibuk dan tidak ada balasan — cetak TIDAK terbukti "
                       "(periksa label fisik)")
            else:
                why = ("koneksi printer putus sebelum hasil diketahui" if disconnected else
                       "berhenti (connector dimatikan) sebelum hasil diketahui"
                       if stop_cap is not None and time.monotonic() >= stop_cap - 0.05 else
                       f"hasil tidak diketahui dalam batas waktu (status terakhir: {last_state})")
            _note(ev, why, first=True)
        if not rfid:
            return Outcome(print_status, "not_applicable", ev)
        # M5 — chip label RFID hanya terkonfirmasi lewat ^HV yang cocok EPC; "anggap tertulis" diabaikan (pertahanan
        # berlapis: dengan mode galat P/E printer bisa jeda lalu diam lagi sesudah VOID → bukan bukti chip).
        enc = _encode(list(j["parts"]))
        if expected.get("confirm_without_readback"):
            _note(ev, "'anggap tertulis' diabaikan untuk label RFID")
        if want_rv and not want_hv and enc == "unknown":
            _note(ev, "profil hanya ^RVE — ^RVE tidak membawa EPC, chip hanya terkonfirmasi lewat ^HV")
        if enc == "failed":
            _note(ev, "encode gagal / EPC baca balik berbeda" + (" / ^RVE melaporkan gagal" if j["rv_failed"] else "")
                  + " — label VOID atau tidak keluar, musnahkan sesuai SOP")
        elif enc == "unknown" and j["stale"]:
            _note(ev, "hanya balasan basi label sebelumnya — chip label ini tidak pasti")
        ev["no_reply"] = not (hv or rv)
        return Outcome(print_status, enc, ev)
