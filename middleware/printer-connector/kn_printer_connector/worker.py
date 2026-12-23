"""Worker per printer — satu identitas (device key), satu ledger, satu printer fisik. Berjalan sekuensial:
lapor hasil tertunda → lanjutkan job aktif (satu label per langkah) → klaim job baru. Tidak ada cetak ulang otomatis.

Urutan per label (ledger): INTENT → start diterima ERP (STARTED) → SENDING (durable) → kirim → SENT →
hasil (OUTCOME) → dilaporkan (REPORTED). ERP tidak terjangkau / perangkat ditolak (401/403) → tidak ada label baru
dimulai (start barrier), hasil tersimpan lokal dan dikirim ulang dengan id yang sama saat tersambung/aktif lagi.

Langkah yang TIDAK mencetak apa pun selalu diikuti jeda ≥ `poll_interval_s` (tidak ada loop klaim/start tanpa jeda).
Paket A (20 Des 2026): langkah yang mencetak label, mengklaim job baru, ATAU menutup job yang selesai (`job_done`)
langsung disusul langkah berikutnya — job berikutnya di antrean diklaim tanpa menunggu `poll_interval_s` (terukur di
produksi: ±5,4 dtk diam per job satu label). Jeda poll hanya saat antrean kosong ("idle") atau langkah tanpa hasil.
Tidak berulang tanpa jeda: `job_done` hanya terjadi sekali per job aktif, dan klaim yang tidak memberi job baru
(antrean kosong / attempt yang sudah dikenal) = "idle" → jeda.

0.2.2-cepat (23 Des 2026) — overhead ERP per label dipangkas; pembuktian chip (hanya ^HV cocok), start barrier, SENDING
durable sebelum byte pertama, dan "tidak pernah kirim ulang otomatis" TIDAK berubah. Tidak ada pipelining ZPL: label
berikutnya dikirim hanya sesudah hasil label sekarang tercatat.
  · B4 `start` per kelompok `start_batch` label (bawaan 5) dalam satu job. Label hanya dikirim bila ledger-nya STARTED,
    dan STARTED hanya ditulis sesudah ERP menerima start label itu. Label yang sudah di-start tetapi belum dikirim
    (STARTED) diselesaikan sebagai `never_sent` (cetak gagal, chip tidak ditulis) bila: job dihentikan/hilang/lease
    hilang (`_stop_job`), printer tidak siap > `not_ready_release_s` (klaim dilepas), connector berhenti normal, atau
    connector dinyalakan lagi sesudah mati keras (label ter-start milik proses sebelumnya TIDAK dicetak diam-diam).
    Bila connector tidak pernah hidup lagi, ERP menampilkannya "Klaim printer habis saat mencetak" (perlu ditinjau).
  · B2 hasil dikirim bila tertunda ≥ `report_every_labels` (bawaan 10) atau ≥ `report_every_s` (bawaan 3 dtk) sejak
    lapor terakhir — sebisa mungkin SAAT printer sibuk mencetak label berikutnya (gratis); di antara label hanya bila
    ≥ N atau ≥ 2T. Selalu dikirim: job selesai/berhenti, printer jeda/tidak siap, antrean kosong, connector berhenti.
    OUTCOME tetap ditulis ke ledger sebelum apa pun; kirim ulang tetap idempoten (`result_event_id` sama).
  · B5 cek status di awal langkah dilewati bila label sebelumnya di job yang sama selesai dengan printer terlihat siap
    (≤ `ready_reuse_s`) dan label berikutnya SUDAH di-start; sebelum `start` kelompok baru printer tetap dicek. Cek ~HS
    sebelum kirim di print_item tetap ada untuk SETIAP label (penjaga kertas/pita/jeda).
  · Telemetri "printer siap" yang terlihat saat menunggu label ditunda (`telemetry_defer_ready`) — tidak lagi menunda
    deteksi selesai; status tidak siap tetap dikirim segera.
"""
from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from . import VERSION
from . import ledger as L
from .config import ConnectorConfig, PrinterConfig
from .erp import ErpClient, ErpError, ErpUnavailable
from .printer import PrinterStatus, PrinterUnavailable, ZplTcpPrinter

DEFAULT_POLICIES = {"lease_seconds": 300, "renew_before_s": 90, "poll_interval_s": 5, "telemetry_interval_s": 30,
                    "status_probe_timeout_s": 3, "outcome_timeout_s": 45, "pause_wait_s": 600}
JOB_GONE = ("LEASE_CONFLICT", "JOB_CLOSED", "JOB_NOT_FOUND")      # attempt bukan milik kita lagi / job selesai
RESULT_FINAL = ("JOB_NOT_FOUND", "JOB_CLOSED")                    # hanya ini yang final untuk hasil (K-C)
NO_WAIT = ("printed", "claimed", "job_done")                      # langkah lain: jeda ≥ poll_interval_s
IN_FLIGHT = (L.INTENT, L.STARTED, L.SENDING, L.SENT, L.OUTCOME)   # item yang sedang berjalan (status/diagnosa)
# 0.2.2: item yang membuat klaim TIDAK boleh dilepas saat printer tidak siap lama. STARTED (belum menyentuh printer)
# tidak menahan: saat klaim dilepas ia dilaporkan `never_sent` lewat `_stop_job`.
HOLD_RELEASE = (L.INTENT, L.SENDING, L.SENT, L.OUTCOME)
BLOCKING_STATES = ("paused", "paper_out", "ribbon_out", "head_open", "error", "rfid_error")
MAX_START_PER_CALL = 200                                           # batas ERP (StartPayload.item_ids max 200)
MAX_RESULTS_PER_CALL = 200
MAX_VERSION_RESYNC = 5


def _parse(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def _utc() -> datetime:
    return datetime.now(timezone.utc)


def _gone(e: ErpError) -> bool:
    return e.code in JOB_GONE or (e.status == 404 and not e.auth)


class SingleInstanceLock:
    """Kunci berkas eksklusif per printer — dua connector tidak boleh memakai ledger/printer yang sama."""

    def __init__(self, path: str):
        self.path = path
        self.fh = None

    def acquire(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fh = open(self.path, "a+")
        try:
            if os.name == "nt":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.fh.close()
            self.fh = None
            raise RuntimeError(f"Connector lain sedang memakai {os.path.dirname(self.path)} — hentikan dulu.")

    def release(self) -> None:
        if self.fh:
            try:
                if os.name == "nt":
                    import msvcrt
                    self.fh.seek(0)
                    msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            self.fh.close()
            self.fh = None


def lock_path(ccfg: ConnectorConfig, pcfg: PrinterConfig) -> str:
    return os.path.join(ccfg.data_dir, pcfg.name, "connector.lock")


def make_printer(pcfg: PrinterConfig) -> ZplTcpPrinter:
    return ZplTcpPrinter(pcfg.host, pcfg.port, pcfg.connect_timeout_s, pcfg.io_timeout_s,
                         status_mode=pcfg.status_mode, settle_s=pcfg.settle_s,
                         outcome_poll_s=getattr(pcfg, "outcome_poll_s", 0.12),
                         outcome_tail_s=getattr(pcfg, "outcome_tail_s", 0.1))


class PrinterWorker(threading.Thread):
    def __init__(self, pcfg: PrinterConfig, ccfg: ConnectorConfig, *, erp: Any = None, printer: Any = None,
                 ledger: Optional[L.Ledger] = None, hooks: Optional[Dict[str, Callable[..., Any]]] = None,
                 lock: bool = True):
        super().__init__(name=f"printer-{pcfg.name}", daemon=True)
        self.pcfg, self.ccfg = pcfg, ccfg
        base = os.path.join(ccfg.data_dir, pcfg.name)
        self.lock = SingleInstanceLock(lock_path(ccfg, pcfg)) if lock else None
        if self.lock:
            self.lock.acquire()
        self.ledger = ledger or L.Ledger(os.path.join(base, "ledger.sqlite3"))
        self.instance_id = self.ledger.instance_id()
        self.erp = erp or ErpClient(ccfg.erp_url, pcfg.device_key, self.instance_id, verify_tls=ccfg.verify_tls,
                                    timeout_s=ccfg.http_timeout_s, keepalive=getattr(ccfg, "http_keepalive", True))
        self.printer = printer or make_printer(pcfg)
        self.status_mode = getattr(pcfg, "status_mode", "hs") or "hs"
        self.log = logging.getLogger(f"kn.printer.{pcfg.name}")
        self.hooks = hooks or {}
        self.stop_event = threading.Event()
        self.policies = dict(DEFAULT_POLICIES)
        if ccfg.poll_interval_s:
            self.policies["poll_interval_s"] = float(ccfg.poll_interval_s)
        if ccfg.telemetry_interval_s:
            self.policies["telemetry_interval_s"] = float(ccfg.telemetry_interval_s)
        self.policies["not_ready_release_s"] = float(getattr(pcfg, "not_ready_release_s", 300.0) or 300.0)
        self.config_loaded_at = 0.0
        self.last_telemetry = 0.0
        self.last_probe = 0.0
        self.last_status: Optional[PrinterStatus] = None
        self.last_confirmed_output_at: Optional[str] = None
        self.last_error: Optional[str] = None
        self.erp_reachable = False
        self.erp_blocked: Optional[str] = None       # 401/403: perangkat ditolak — tidak ada label baru dimulai
        self.model: Optional[str] = None
        self.started = time.monotonic()
        self.backoff = 1.0
        self._not_ready_since: Dict[str, float] = {}
        self._results_retry: Dict[tuple, List[float]] = {}   # (job, attempt) → [retry_at, delay] untuk 4xx hasil
        self._resyncs: Dict[str, int] = {}
        self._tick_next = 0.0
        self._warned: Dict[str, float] = {}
        self._step_probe: Optional[PrinterStatus] = None
        self.instance_blocked = False              # M1: instance lain memegang key → printer TIDAK dihubungi
        self.halted: Optional[str] = None          # I3: pemutus mode none — tidak mengirim apa pun sampai restart
        self._silent_rfid = 0
        self.policies["none_max_silent"] = int(getattr(pcfg, "none_max_silent", 2) or 2)
        # 0.2.2-cepat — semua bisa dikembalikan ke perilaku lama lewat config (README "Kecepatan")
        self.start_batch = max(1, min(MAX_START_PER_CALL, int(getattr(ccfg, "start_batch", 5) or 1)))
        self.report_n = max(1, min(MAX_RESULTS_PER_CALL, int(getattr(ccfg, "report_every_labels", 10) or 1)))
        self.report_t = max(0.0, float(getattr(ccfg, "report_every_s", 3.0) or 0.0))
        self.ready_reuse_s = max(0.0, float(getattr(pcfg, "ready_reuse_s", 5.0) or 0.0))
        self.defer_ready_tel = bool(getattr(pcfg, "telemetry_defer_ready", True))
        self._force_report = True                  # langkah pertama selalu mengirim hasil tertunda (sesudah restart)
        self._last_report_mono: Optional[float] = None
        self._in_label = False                     # sedang menunggu hasil satu label (callback dari print_item)
        self._shadow_left = 0                      # sisa kesempatan lapor hasil selama printer sibuk (per label)
        self._shadow_retry_at = 0.0
        self._telemetry_dirty = False              # telemetri "siap" ditunda (dikirim pada telemetri berikutnya)
        self._last_ready: Optional[tuple] = None   # (job, attempt, monotonic) label sebelumnya selesai, printer siap
        self._inherited_checked = False
        self._inherited_intent: set = set()        # item INTENT milik proses sebelumnya (mati keras di tengah start)
        if getattr(ccfg, "http_keepalive", True) and getattr(self.erp, "keepalive", True) is False:
            self.log.info("proksi sistem berlaku untuk alamat ERP — koneksi tahan-lama tidak dipakai (jalur urllib)")

    # ── siklus hidup ──
    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        try:
            self.run_forever()
        finally:
            self.close()

    def close(self) -> None:
        try:
            self.ledger.close()
        except Exception:  # noqa: BLE001
            pass
        if self.lock:
            self.lock.release()

    def _warn_once(self, key: str, msg: str, *args: Any, every_s: float = 600.0) -> None:
        """Peringatan berulang (konflik instance, perangkat ditolak) — sekali per `every_s`, tidak membanjiri log."""
        now = time.monotonic()
        if now - self._warned.get(key, -1e9) >= every_s:
            self._warned[key] = now
            self.log.warning(msg, *args)

    def run_forever(self) -> None:
        rec = self.ledger.recover_after_crash()
        if rec:
            self.log.warning("Pulih dari crash: %d label terkirim tanpa hasil → dilaporkan TIDAK PASTI, tidak dicetak "
                             "ulang", len(rec))
        self._recover_inherited()
        try:
            self._loop()
        finally:
            self._shutdown()

    def _loop(self) -> None:
        while not self.stop_event.is_set():
            poll = float(self.policies["poll_interval_s"])
            try:
                did = self.step()
                if did == "erp_blocked":
                    self._wait_backoff(poll)
                    continue
                self.backoff = 1.0
                if did not in NO_WAIT:
                    self.stop_event.wait(poll)
            except ErpUnavailable as e:
                self.erp_reachable = False
                self.last_error = f"ERP tidak terjangkau: {e}"
                self.log.warning("%s — coba lagi %.0f s (antrean tertahan, hasil disimpan lokal)", self.last_error,
                                 max(poll, self.backoff))
                self._wait_backoff(poll)
            except ErpError as e:
                self.last_error = str(e)
                if e.auth:
                    self._block(e)
                    self._wait_backoff(poll)
                else:
                    self.log.error("ERP menolak: %s", e)
                    self.stop_event.wait(max(poll, min(30.0, poll * 3)))
            except Exception as e:  # noqa: BLE001
                self.last_error = f"galat tak terduga: {e}"
                self.log.exception("galat tak terduga")
                self.stop_event.wait(max(poll, 5.0))

    def _recover_inherited(self) -> None:
        """B4 — label yang di-start oleh proses SEBELUMNYA tetapi belum dikirim (ledger STARTED: SENDING ditulis durable
        sebelum byte pertama, jadi pasti belum menyentuh printer) TIDAK dicetak diam-diam sesudah restart: dilaporkan
        cetak gagal `never_sent` (chip tidak ditulis). Item INTENT (start mungkin sudah diterima ERP, jawabannya hilang
        karena mati) diingat: bila start berikutnya dijawab `replay` (sudah di-start sebelum mati) → never_sent."""
        if self._inherited_checked:
            return
        self._inherited_checked = True
        n = 0
        for job in self.ledger.active_jobs():
            n += self._never_sent(job, "connector berhenti/mati sebelum label ini dikirim; label milik proses "
                                       "sebelumnya tidak dicetak otomatis")
            for it in self.ledger.items(job["job_id"], job["attempt_id"]):
                if it["state"] == L.INTENT:
                    self._inherited_intent.add(it["item_id"])
        if n:
            self._force_report = True
            self.log.warning("Pulih: %d label sudah di-start tetapi belum dikirim sebelum connector berhenti → "
                             "dilaporkan gagal never_sent (chip tidak ditulis), TIDAK dicetak", n)

    def _shutdown(self) -> None:
        """Berhenti normal: label ter-start yang belum dikirim → never_sent; hasil tertunda dikirim (sekali coba)."""
        try:
            n = 0
            for job in self.ledger.active_jobs():
                n += self._never_sent(job, "connector dihentikan sebelum label ini dikirim")
            if n:
                self.log.warning("berhenti: %d label sudah di-start tetapi belum dikirim → dilaporkan gagal never_sent "
                                 "(chip tidak ditulis)", n)
            if not self.erp_blocked:
                self.report_pending()
        except (ErpUnavailable, ErpError) as e:
            self.log.warning("hasil tertunda belum terkirim saat berhenti (%s) — dikirim saat connector jalan lagi", e)
        except Exception:  # noqa: BLE001 — jangan menggagalkan penutupan
            self.log.exception("galat saat berhenti")
        closer = getattr(self.erp, "close", None)
        if closer:
            try:
                closer()
            except Exception:  # noqa: BLE001
                pass

    def _wait_backoff(self, poll: float) -> None:
        self.stop_event.wait(max(poll, self.backoff))
        self.backoff = min(self.backoff * 2, 60.0)

    def _block(self, e: ErpError) -> None:
        self.erp_blocked = f"{e.status} {e.message}"[:200]
        self.last_error = f"perangkat ditolak ERP: {self.erp_blocked}"
        self._warn_once("blocked", "Perangkat printer ditolak ERP (%s) — label baru TIDAK dimulai; hasil disimpan "
                                   "lokal dan dikirim ulang setelah key/perangkat aktif lagi", self.erp_blocked,
                        every_s=300.0)

    def _unblock(self) -> None:
        if self.erp_blocked:
            self.log.info("ERP menerima perangkat lagi — antrean dilanjutkan")
        self.erp_blocked = None
        self.erp_reachable = True

    # ── satu langkah (dipakai juga oleh uji) ──
    def step(self) -> str:
        self._step_probe = None
        self._recover_inherited()                  # sekali per proses (uji yang memanggil step() langsung)
        if not self.config_loaded_at:
            self._load_config()                    # tanpa config pertama: tunggu ERP (backoff)
        elif time.monotonic() - self.config_loaded_at > 600:
            try:
                self._load_config()
            except ErpUnavailable:
                self.erp_reachable = False
        active = self.ledger.active_job() is not None
        try:   # saat ditolak: telemetri = tes "sudah aktif?"; instance terblokir: tanpa probe printer (M1)
            self._maybe_telemetry(force=bool(self.erp_blocked) or (self._telemetry_dirty and not active),
                                  probe=not self.instance_blocked)
        except ErpUnavailable:
            self.erp_reachable = False
        except ErpError as e:
            if e.auth:
                raise
            self._warn_once("telemetry", "telemetri ditolak ERP: %s", e)
        try:   # B2: tanpa job aktif (antrean kosong) / ditolak / dihentikan → selalu; di tengah job → aturan N/T
            self._report(force=self._force_report or bool(self.erp_blocked) or bool(self.halted) or not active)
        except ErpUnavailable:
            self.erp_reachable = False         # hasil tetap di ledger; label yang sudah "started" boleh lanjut
        if self.erp_blocked:
            return "erp_blocked"
        if self.halted:                        # I3: hasil tetap dilaporkan, tetapi tidak ada label/klaim baru
            self._warn_once("halted", "%s", self.halted, every_s=300.0)
            return "halted"
        job = self.ledger.active_job()
        if job:
            return self._process(job)
        if self.stop_event.is_set():
            return "stopping"
        return self._claim()

    def _load_config(self) -> None:
        cfg = self.erp.config()
        self._unblock()
        for k, v in (cfg.get("policies") or {}).items():
            if k in self.policies and not (k == "poll_interval_s" and self.ccfg.poll_interval_s) and \
                    not (k == "telemetry_interval_s" and self.ccfg.telemetry_interval_s):
                self.policies[k] = v
        self.config_loaded_at = time.monotonic()
        if self.model is None:
            self.model = self.printer.identify() if hasattr(self.printer, "identify") else None

    def _probe(self) -> PrinterStatus:
        st = self.printer.status(float(self.policies["status_probe_timeout_s"]))
        self.last_probe = time.monotonic()
        self._step_probe = st
        changed = not self.last_status or self.last_status.state != st.state or \
            self.last_status.reachable != st.reachable
        self.last_status = st
        if changed:
            self.log.info("status printer: %s %s", st.state, st.detail)
            self.last_telemetry = 0.0   # kirim segera bila berubah
        return st

    def _telemetry_body(self, st: PrinterStatus) -> Dict[str, Any]:
        printer = {**st.as_telemetry(), "model": self.model, "status_mode": self.status_mode,
                   "last_confirmed_output_at": self.last_confirmed_output_at}
        if self.halted:                        # I3: alasan berhenti tampil di kartu printer ERP
            printer["detail"] = self.halted[:300]
        return {"connector": {"version": VERSION, "host": socket.gethostname(), "instance_id": self.instance_id,
                              "uptime_s": int(time.monotonic() - self.started), "ledger": self.ledger.counts(),
                              "last_error": self.halted or self.last_error, "status_mode": self.status_mode,
                              "halted": bool(self.halted), "instance_blocked": self.instance_blocked},
                "printer": printer}

    def _maybe_telemetry(self, force: bool = False, probe: bool = True) -> None:
        """Heartbeat connector + status printer. `probe=False` saat label sedang dicetak (satu koneksi printer) dan
        saat instance ini diblokir ERP (M1: jangan membuka koneksi kedua ke printer yang dipakai instance lain;
        telemetri instance terblokir dijarangkan ke 5 menit — cukup untuk menjaga tanda konflik di ERP)."""
        interval = float(self.policies["telemetry_interval_s"])
        if self.instance_blocked:
            interval = max(interval, 300.0)
        if not force and time.monotonic() - self.last_telemetry < interval:
            return
        st = self.last_status
        if probe and (st is None or time.monotonic() - self.last_probe >= interval):
            st = self._probe()
        if st is None:
            st = PrinterStatus(reachable=False, state="unknown", detail="belum dicek", mode=self.status_mode)
        res = self.erp.telemetry(self._telemetry_body(st))
        self._unblock()
        self.last_telemetry = time.monotonic()
        self._telemetry_dirty = False
        if isinstance(res, dict) and "instance_blocked" in res:
            self.instance_blocked = bool(res.get("instance_blocked"))

    # ── hasil ──
    def _pending_age(self, oldest: Optional[str]) -> float:
        """Umur hasil tertunda "sejak lapor terakhir", tidak menghitung masa tanpa hasil tertunda: min(umur outcome
        tertua, waktu sejak lapor terakhir di proses ini)."""
        t = _parse(oldest)
        age = (_utc() - t).total_seconds() if t else 1e9
        if self._last_report_mono is not None:
            age = min(age, time.monotonic() - self._last_report_mono)
        return age

    def _report_due(self, n: int, oldest: Optional[str], factor: float) -> bool:
        if n >= self.report_n:
            return True
        return self.report_t > 0 and self._pending_age(oldest) >= self.report_t * factor

    def _report(self, force: bool = False) -> int:
        """B2 — kirim hasil tertunda bila dipaksa (job selesai/berhenti, printer tidak siap, antrean kosong, restart)
        atau, di antara label, bila ≥ N atau umurnya ≥ 2T (yang < 2T dikirim saat printer sibuk, lihat
        `_shadow_report`). N=1 → tiap label (perilaku lama)."""
        n, oldest = self.ledger.pending_summary()
        if not n:
            self._force_report = False
            return 0
        if not (force or self._report_due(n, oldest, 2.0)):
            return 0
        return self._send_results()

    def _send_results(self) -> int:
        self._last_report_mono = time.monotonic()
        sent = self.report_pending()
        self._force_report = False
        return sent

    def _shadow_report(self, *, busy: bool, blocked: bool) -> None:
        """B2 — lapor hasil SELAMA printer sibuk mencetak label berikutnya (tidak menambah waktu siklus): bila ≥ N atau
        ≥ T dtk; printer jeda/tidak siap saat menunggu → selalu. Paling banyak 2× per label, hanya bila ERP terakhir
        terjangkau; gagal → tidak dicoba lagi di dalam penantian selama 30 dtk (lapor di antara label tetap jalan).
        Galat APA PUN ditelan: penantian label tidak boleh terganggu (P1)."""
        if not self._in_label or self._shadow_left <= 0 or self.erp_blocked or not self.erp_reachable \
                or time.monotonic() < self._shadow_retry_at:
            return
        try:
            n, oldest = self.ledger.pending_summary()
            if not n or not (blocked or (busy and self._report_due(n, oldest, 1.0))):
                return
            self._shadow_left -= 1
            self._send_results()
        except Exception as e:  # noqa: BLE001
            self.erp_reachable = False
            self._shadow_retry_at = time.monotonic() + 30.0
            self._warn_once("shadow", "lapor hasil saat printer mencetak gagal (dikirim lagi di antara label): %s", e,
                            every_s=60.0)

    def report_pending(self) -> int:
        rows = self.ledger.pending_results()
        groups: Dict[tuple, List[Dict[str, Any]]] = {}
        for r in rows:
            groups.setdefault((r["job_id"], r["attempt_id"]), []).append(r)
        sent = 0
        now = time.monotonic()
        for key, items in groups.items():
            job_id, attempt_id = key
            retry = self._results_retry.get(key)
            if retry and retry[0] > now:
                continue                       # 4xx sebelumnya untuk job ini: tunggu, job lain tetap jalan (K8)
            for i in range(0, len(items), MAX_RESULTS_PER_CALL):
                chunk = items[i:i + MAX_RESULTS_PER_CALL]
                body = [{"result_event_id": r["result_event_id"], "item_id": r["item_id"],
                         "print_status": r["print_status"], "encode_status": r["encode_status"],
                         "payload_sha256": r["payload_sha256"], "evidence": json.loads(r["evidence_json"] or "{}")}
                        for r in chunk]
                try:
                    res = self.erp.results(job_id, attempt_id, body)
                except ErpError as e:
                    if e.auth:                 # perangkat nonaktif / key ditolak: SIMPAN, kirim ulang nanti (K-C)
                        self._block(e)
                        return sent
                    if e.code in RESULT_FINAL:
                        for r in chunk:
                            self.ledger.transition(job_id, r["item_id"], attempt_id, L.REPORTED,
                                                   from_states=[L.OUTCOME],
                                                   last_error=f"ditolak ERP {e.status} {e.code}: {e.message}"[:300])
                        self.ledger.log("ERROR", f"hasil ditolak final oleh ERP: {e}", job_id)
                        self.log.error("hasil job %s ditolak final (%s) — bukti tetap di ledger", job_id, e.code)
                        continue
                    delay = min(600.0, (retry[1] * 2) if retry else 30.0)
                    self._results_retry[key] = [now + delay, delay]
                    self.ledger.log("ERROR", f"hasil ditolak ERP {e}; dicoba lagi {delay:.0f} dtk", job_id)
                    self.log.error("hasil job %s ditolak ERP (%s) — disimpan, dicoba lagi %.0f dtk", job_id, e, delay)
                    break
                self._unblock()
                self._results_retry.pop(key, None)
                if self.hooks.get("after_results_sent"):
                    self.hooks["after_results_sent"](job_id, attempt_id, res)
                for ack in res.get("acks") or []:
                    st = ack.get("status")
                    if st in ("accepted", "duplicate") or (st == "rejected" and not ack.get("retryable")):
                        err = None if st != "rejected" else json.dumps(ack.get("error"))[:300]
                        if self.ledger.transition(job_id, ack.get("item_id"), attempt_id, L.REPORTED,
                                                  from_states=[L.OUTCOME], last_error=err):
                            sent += 1
                        if st == "rejected":
                            self.log.warning("hasil item %s ditolak: %s", ack.get("item_id"), ack.get("error"))
        return sent

    # ── klaim ──
    def _claim(self) -> str:
        # P10: printer tidak siap → jangan klaim (job tetap tersedia untuk printer lain). Probe telemetri di langkah
        # yang sama dipakai ulang (satu probe per langkah). M1: instance yang diblokir ERP TIDAK mem-probe printer
        # (printer sedang dipakai instance lain); klaim ERP sendiri yang menjadi tes "masih diblokir?" — tanpa efek
        # samping di ERP. Begitu blokir lepas, job yang diklaim tetap diprobe sebelum label pertama (_process).
        if not self.instance_blocked:
            st = self._step_probe or self._probe()
            if not st.ready:
                self._telemetry_quiet()
                return "printer_not_ready"
        res = self.erp.claim(1)
        self._unblock()
        if res.get("instance_blocked"):        # K-D: instance lain memakai key ini
            self.instance_blocked = True
            others = ", ".join(str(c.get("instance_id") or c.get("job_id") or "?") for c in res.get("conflicts") or [])
            self.last_error = "instance lain memakai key printer ini"
            self._warn_once("instance_blocked", "Instance lain memakai key printer ini (%s) — connector ini TIDAK "
                                                "mencetak dan tidak menghubungi printer. Hentikan salah satu (jangan "
                                                "jalankan `run` bersamaan dengan layanan).", others or "?",
                            every_s=300.0)
            return "instance_blocked"
        if self.instance_blocked:
            self.instance_blocked = False
            self.last_error = None
            self.log.info("blokir instance lepas — connector ini boleh mencetak lagi")
        stime = _parse(res.get("server_time"))
        offset = (stime - _utc()).total_seconds() if stime else 0.0
        for c in res.get("conflicts") or []:
            self._warn_once(f"conflict:{c.get('job_id')}", "KONFLIK: %s (job %s)", c.get("message"), c.get("job_id"))
        new = False
        for job in res.get("jobs") or []:
            att = (job.get("lease") or {}).get("attempt_id")
            if self.ledger.has_attempt(job["id"], att):
                # attempt yang sudah dikenal (ERP mengirim ulang selama lease hidup): BUKAN pekerjaan baru → jeda.
                self.ledger.set_lease(job["id"], att, (job.get("lease") or {}).get("expires_at"))
                if self.ledger.reactivate_job(job["id"], att):
                    self.ledger.log("INFO", f"klaim {job.get('job_number')} attempt {att} diaktifkan lagi", job["id"])
                    self.log.info("job %s diaktifkan lagi (printer siap)", job.get("job_number"))
                    new = True
                continue
            self.ledger.upsert_job(job, offset)
            new = True
            if job.get("redelivered"):
                # ERP mengenal attempt ini tetapi ledger lokal TIDAK (ledger hilang) → item started = tidak pasti
                for it in job.get("items") or []:
                    if it.get("status") == "started" and it.get("attempt_id") == att:
                        self.ledger.ensure_item(job["id"], att, it, L.SKIPPED)
                        self.ledger.record_outcome(job["id"], it["item_id"], att, "unknown",
                                                   "unknown" if job.get("kind") == "rfid_tag" else "not_applicable",
                                                   {"source": "connector_recovery",
                                                    "detail": "Ledger lokal tidak punya catatan attempt ini — hasil "
                                                              "fisik tidak diketahui, TIDAK dicetak ulang."})
            self.ledger.log("INFO", f"klaim job {job.get('job_number')} attempt {att} "
                                    f"({'ulang' if job.get('redelivered') else 'baru'})", job["id"])
            self.log.info("klaim job %s (%d label)", job.get("job_number"), len(job.get("items") or []))
        return "claimed" if new else "idle"

    # ── lease ──
    def _lease_remaining(self, job: Dict[str, Any]) -> float:
        exp = _parse(job.get("lease_expires_at"))
        if not exp:
            return 0.0
        return (exp - _utc()).total_seconds() - float(job.get("server_offset_s") or 0.0)

    def _renew(self, job: Dict[str, Any]) -> None:
        r = self.erp.renew(job["job_id"], job["attempt_id"])
        exp = (r.get("lease") or {}).get("expires_at")
        self.ledger.set_lease(job["job_id"], job["attempt_id"], exp)
        job["lease_expires_at"] = exp

    def _ensure_lease(self, job: Dict[str, Any]) -> str:
        left = self._lease_remaining(job)
        if left > float(self.policies["renew_before_s"]):
            return self._attempt_check(job)
        if left <= 0 and not job.get("needs_check"):
            # lease sempat habis: operator mungkin sudah memutus item (mis. STARTED belum terkirim). Tanda DURABLE
            # dulu, baru renew — tanda hanya dihapus sesudah status attempt berhasil diterapkan (M3).
            self.ledger.set_needs_check(job["job_id"], job["attempt_id"], True)
            job["needs_check"] = 1
        try:
            self._renew(job)
        except ErpUnavailable:
            return "ok" if left > 5 and not job.get("needs_check") else "lease_wait"
        except ErpError as e:
            if _gone(e):
                return "lost"
            raise                                    # 401/403 → run_forever: perangkat ditolak (bukan lease hilang)
        self._unblock()
        return self._attempt_check(job)

    def _attempt_check(self, job: Dict[str, Any]) -> str:
        """M3 — selama tanda `needs_check` ada, tidak ada label job ini yang dikirim; status attempt dicoba lagi tiap
        langkah sampai berhasil diterapkan."""
        if not job.get("needs_check"):
            return "ok"
        try:
            state = self.erp.attempt(job["job_id"], job["attempt_id"])
        except ErpUnavailable:
            return "lease_wait"
        except ErpError as e:
            if _gone(e):
                return "lost"
            raise
        if state.get("lease_owned") is False:
            return "lost"
        if state.get("revision") is not None:
            self.ledger.set_revision(job["job_id"], job["attempt_id"], int(state["revision"]))
            job["revision"] = int(state["revision"])
        self._apply_attempt_state(job, state)
        self.ledger.set_needs_check(job["job_id"], job["attempt_id"], False)
        job["needs_check"] = 0
        return "ok"

    def _apply_attempt_state(self, job: Dict[str, Any], state: Dict[str, Any]) -> int:
        """K-A — item yang di ERP tidak `pending` (dibatalkan/diputus) dan belum dikirim lokal → SKIPPED, tidak pernah
        dikirim. Item `started` oleh attempt ini dibiarkan (start ulang = replay)."""
        n = 0
        for it in state.get("items") or []:
            row = self.ledger.item(job["job_id"], it.get("item_id"), job["attempt_id"])
            if not row or row["state"] not in L.NOT_SENT:
                continue
            st = it.get("status")
            mine = st == "started" and it.get("attempt_id") == job["attempt_id"]
            if (st == "pending" or mine) and not it.get("resolution"):
                continue
            if self.ledger.transition(job["job_id"], it["item_id"], job["attempt_id"], L.SKIPPED,
                                      from_states=list(L.NOT_SENT),
                                      last_error=f"ERP: item {st}" + (" / diputuskan operator" if it.get("resolution")
                                                                      else "")):
                n += 1
                self.ledger.log("INFO", f"item {row.get('roll_no')} dilewati: ERP {st}", job["job_id"], it["item_id"])
        return n

    def _resync(self, job: Dict[str, Any], why: str) -> str:
        """K-B — 409 VERSION_CONFLICT pada start: ambil status attempt, perbarui revisi, lewati item non-pending,
        lanjut (sesudah jeda). Attempt bukan milik kita lagi → hentikan job ini."""
        att = job["attempt_id"]
        n = self._resyncs.get(att, 0) + 1
        self._resyncs[att] = n
        try:
            state = self.erp.attempt(job["job_id"], att)
        except ErpError as e:
            if _gone(e):
                self._stop_job(job, "aborted", f"{why}; status attempt {e.code}")
                return "aborted"
            raise
        if state.get("lease_owned") is False:
            self._stop_job(job, "lease_lost", f"{why}; lease bukan milik attempt ini")
            self.log.warning("job %s: lease bukan milik attempt ini lagi — job dihentikan", job.get("job_number"))
            return "lease_lost"
        if state.get("lease_live") is False:      # perpanjang (dan cek status attempt) dulu pada langkah berikut
            job["lease_expires_at"] = None
            self.ledger.set_lease(job["job_id"], att, None)
        rev = state.get("revision")
        if rev is not None:
            self.ledger.set_revision(job["job_id"], att, int(rev))
        skipped = self._apply_attempt_state(job, state)
        self.ledger.log("WARN", f"{why}: revisi {job.get('revision')} → {rev}, {skipped} item dilewati", job["job_id"])
        self.log.warning("job %s: %s — revisi diperbarui ke %s, %d item non-pending dilewati, lanjut",
                         job.get("job_number"), why, rev, skipped)
        if n > MAX_VERSION_RESYNC:
            self._stop_job(job, "aborted", f"{why} berulang {n}× — job dilepas")
            self.log.error("job %s: VERSION_CONFLICT berulang %d× — job dilepas (tidak diperpanjang)",
                           job.get("job_number"), n)
            return "aborted"
        return "resync"

    def _should_release(self, job: Dict[str, Any], items: List[Dict[str, Any]]) -> bool:
        """P10 — printer tidak siap > N dtk dan TIDAK ada label job ini yang sedang/sudah menyentuh printer atau yang
        hasilnya belum terlapor → lepas klaim. 0.2.2: label STARTED (di-start, belum dikirim — mis. sisa kelompok
        start B4) tidak menahan; `_stop_job` melaporkannya `never_sent`."""
        att = job["attempt_id"]
        since = self._not_ready_since.setdefault(att, time.monotonic())
        if time.monotonic() - since < float(self.policies["not_ready_release_s"]):
            return False
        return not any(it["state"] in HOLD_RELEASE for it in items)

    def _tick(self, job: Dict[str, Any]) -> None:
        """P4 — dipanggil dari dalam penantian satu label (jeda/kertas habis): lease diperpanjang di sana. Mode none
        (tanpa ~HS, jeda tetap `settle_s`): kesempatan lapor hasil tertunda (B2)."""
        if self.status_mode == "none":
            self._shadow_report(busy=True, blocked=False)
        if time.monotonic() < self._tick_next or \
                self._lease_remaining(job) > float(self.policies["renew_before_s"]):
            return
        try:
            self._renew(job)
            self.log.info("lease job %s diperpanjang saat menunggu printer", job.get("job_number"))
        except Exception as e:  # noqa: BLE001 — jangan pernah memutus penantian label
            self._tick_next = time.monotonic() + 10.0
            self.log.warning("perpanjang lease saat menunggu printer gagal: %s", e)

    def _telemetry_quiet(self) -> None:
        try:
            self._maybe_telemetry(force=True, probe=False)
        except (ErpUnavailable, ErpError):
            self.erp_reachable = False

    # ── proses job aktif: paling banyak SATU label per langkah ──
    def _process(self, job: Dict[str, Any]) -> str:
        jid, att = job["job_id"], job["attempt_id"]
        orphans = self.ledger.recover_after_crash(jid, att, runtime=True)
        if orphans:   # P1: SENDING/SENT tanpa hasil saat berjalan → tidak pasti, TIDAK dikirim ulang
            self.log.warning("%d label terkirim tanpa hasil tercatat → dilaporkan TIDAK PASTI, tidak dicetak ulang",
                             len(orphans))
        expected = json.loads(job.get("expected_json") or "{}")
        rfid = job.get("kind") == "rfid_tag"
        items = self.ledger.items(jid, att)
        todo = [it for it in items if it["state"] in L.NOT_SENT]
        if not todo:
            self.ledger.finish_job(jid, att, "done")
            self._not_ready_since.pop(att, None)
            self._resyncs.pop(att, None)
            self._last_ready = None
            self._flush_quiet()                 # B2: job selesai → hasil tertunda dikirim
            return "job_done"
        if self.stop_event.is_set():
            return "stopping"
        # B5: label berikutnya SUDAH di-start dan label sebelumnya selesai dengan printer siap → cek awal dilewati
        # (cek ~HS sebelum kirim di print_item tetap). Sebelum start kelompok baru printer selalu dicek.
        needs_start = todo[0]["state"] in (L.CLAIMED, L.INTENT)
        st = self._step_probe or (None if needs_start else self._reuse_ready(jid, att))
        self._last_ready = None
        if st is None:
            st = self._probe()
        if not st.ready:
            self._telemetry_quiet()
            self._flush_quiet()                 # B2: printer tidak siap → hasil tertunda dikirim
            items = self.ledger.items(jid, att)
            if self._should_release(job, items):
                self._stop_job(job, "released", f"printer tidak siap ({st.state}) — klaim dilepas")
                self.ledger.log("WARN", f"printer tidak siap > {self.policies['not_ready_release_s']:.0f} dtk — klaim "
                                        "dilepas (tidak diperpanjang)", jid)
                self.log.warning("printer tidak siap (%s) > %.0f dtk — klaim job %s dilepas supaya printer lain bisa "
                                 "mengambil", st.state, float(self.policies["not_ready_release_s"]),
                                 job.get("job_number"))
                self._not_ready_since.pop(att, None)
                return "released"
            lease = self._ensure_lease(job)
            if lease == "lost":
                return self._lost(job)
            return "printer_not_ready"
        self._not_ready_since.pop(att, None)
        lease = self._ensure_lease(job)
        if lease == "lost":
            return self._lost(job)
        if lease == "lease_wait":
            return "lease_wait"
        for row in self.ledger.items(jid, att):
            if row["state"] not in L.NOT_SENT:
                continue
            it = self.ledger.item(jid, row["item_id"], att)   # segar: start kelompok mengubah item sesudahnya
            if not it or it["state"] not in L.NOT_SENT:
                continue
            r = self._label(job, it, expected, rfid)
            if r == "skipped":
                continue
            return r
        return "progress"

    def _reuse_ready(self, jid: str, att: str) -> Optional[PrinterStatus]:
        r = self._last_ready
        if self.status_mode != "hs" or self.ready_reuse_s <= 0 or not r or r[0] != jid or r[1] != att or \
                time.monotonic() - r[2] > self.ready_reuse_s:
            return None
        return PrinterStatus(reachable=True, state="ready", mode="hs",
                             detail="label sebelumnya selesai dengan printer siap (cek awal dilewati)")

    def _flush_quiet(self) -> None:
        try:
            self._report(force=True)
        except ErpUnavailable:
            self.erp_reachable = False

    def _lost(self, job: Dict[str, Any]) -> str:
        self._stop_job(job, "lease_lost", "lease diambil alih / job ditutup ERP")
        self.log.warning("lease job %s hilang — label yang belum dimulai dilepas ke ERP", job.get("job_number"))
        return "lease_lost"

    def _never_sent(self, job: Dict[str, Any], note: str, item_ids: Optional[List[str]] = None) -> int:
        """M17 — item `STARTED` yang BELUM mulai dikirim (SENDING ditulis durable sebelum byte pertama, jadi STARTED =
        pasti belum menyentuh printer) → cetak `failed` dengan bukti `never_sent` (chip tidak ditulis). ERP tidak
        menampilkannya sebagai "klaim habis saat mencetak" dan operator tahu label aman dicetak ulang (EPC baru)."""
        jid, att = job["job_id"], job["attempt_id"]
        rfid = job.get("kind") == "rfid_tag"
        n = 0
        for it in self.ledger.items(jid, att):
            if it["state"] != L.STARTED or (item_ids is not None and it["item_id"] not in item_ids):
                continue
            self.ledger.record_outcome(jid, it["item_id"], att, "failed", "failed" if rfid else "not_applicable", {
                "source": "connector", "error_code": "never_sent", "printer_state": (
                    self.last_status.state if self.last_status else "unknown"),
                "detail": f"label TIDAK dikirim ke printer ({note})"[:200]
                          + " — chip tidak ditulis; aman dicetak ulang dengan EPC baru"})
            self.ledger.log("WARN", f"label {it.get('roll_no')} never_sent: {note}"[:300], jid, it["item_id"])
            n += 1
        return n

    def _stop_job(self, job: Dict[str, Any], state: str, note: str) -> None:
        """Job dihentikan lokal (lease hilang, job hilang/ditutup, dilepas, pemutus): item STARTED → never_sent (M17),
        lalu semua hasil tertunda dikirim (B2: job berhenti = selalu lapor)."""
        n = self._never_sent(job, f"job dihentikan: {note}")
        self.ledger.finish_job(job["job_id"], job["attempt_id"], state, note)
        if n:
            self.log.warning("job %s dihentikan (%s): %d label sudah di-start tetapi TIDAK dikirim → dilaporkan "
                             "gagal (never_sent)", job.get("job_number"), note, n)
        try:
            self._report(force=True)
        except ErpUnavailable:
            pass

    def _count_silence(self, job: Dict[str, Any], out: Any, rfid: bool) -> None:
        """I3 — pemutus mode none: tanpa ~HS connector tidak melihat jeda/kertas habis. K label RFID berturut tanpa
        balasan APA PUN dari printer → job dihentikan lokal dan TIDAK ada label/klaim baru sampai connector
        di-restart (operator memeriksa printer dan mengosongkan buffer dulu)."""
        if self.status_mode != "none" or not rfid:
            return
        self._silent_rfid = self._silent_rfid + 1 if out.evidence.get("no_reply") else 0
        k = int(self.policies["none_max_silent"])
        if self._silent_rfid < k:
            return
        self.halted = (f"mode status none: {self._silent_rfid} label RFID berturut tanpa balasan apa pun dari printer "
                       "— pengiriman DIHENTIKAN (printer jeda/kertas/ribbon habis?). Periksa printer, kosongkan buffer "
                       "printer (matikan-nyalakan), lalu restart connector.")
        self.last_error = self.halted
        self.last_telemetry = 0.0              # telemetri segera: alasan tampil di ERP
        self.log.error("%s", self.halted)
        self.ledger.log("ERROR", self.halted, job["job_id"])
        self._stop_job(job, "released", "pemutus mode none")

    def _start_group(self, job: Dict[str, Any], first: Dict[str, Any]) -> Optional[str]:
        """B4 — start barrier untuk SATU kelompok: label `first` + label berikutnya yang belum di-start, paling banyak
        `start_batch` (1 = per label, perilaku lama). Ledger INTENT (durable) → `start` ERP → hanya item yang
        DITERIMA menjadi STARTED; yang ditolak/tidak dijawab → SKIPPED (tidak pernah dikirim). Tidak ada byte ZPL
        dikirim di sini. Kembali None bila `first` siap dikirim; selain itu hasil langkah ("skipped", "lease_wait"…)."""
        jid, att, fid = job["job_id"], job["attempt_id"], first["item_id"]
        ids = [r["item_id"] for r in self.ledger.items(jid, att) if r["state"] in (L.CLAIMED, L.INTENT)]
        group = ids[ids.index(fid):][:self.start_batch] if fid in ids else [fid]
        self.ledger.transition_many(jid, att, group, L.INTENT, from_states=[L.CLAIMED])
        try:
            res = self.erp.start(jid, att, group, job.get("revision"))
        except ErpError as e:
            if e.code == "LEASE_EXPIRED":     # perpanjang + cek status attempt dulu (M3)
                job["lease_expires_at"] = None
                self.ledger.set_lease(jid, att, None)
                return "lease_wait"
            if e.code == "VERSION_CONFLICT":
                return self._resync(job, "VERSION_CONFLICT")
            if _gone(e):
                self._stop_job(job, "aborted", e.code)
                self.log.warning("job %s dihentikan: %s", job.get("job_number"), e)
                return "aborted"
            raise                                # 401/403 → perangkat ditolak; lainnya → galat ERP (jeda)
        self._unblock()
        acc = {a.get("item_id"): a for a in res.get("accepted") or []}
        rej = {r.get("item_id"): r for r in res.get("rejected") or []}
        started, inherited = [], []
        for iid in group:
            a = acc.get(iid)
            if a is None:
                self.ledger.transition(jid, iid, att, L.SKIPPED, from_states=[L.CLAIMED, L.INTENT],
                                       last_error=json.dumps(rej.get(iid) or {})[:300])
            elif iid in self._inherited_intent and a.get("replay"):
                inherited.append(iid)            # di-start proses sebelumnya (jawaban hilang saat mati) → never_sent
            else:
                started.append(iid)
        self.ledger.transition_many(jid, att, started + inherited, L.STARTED, from_states=[L.CLAIMED, L.INTENT])
        if inherited:
            self._never_sent(job, "di-start sebelum connector mati; label milik proses sebelumnya tidak dicetak "
                                  "otomatis", item_ids=inherited)
            self._force_report = True
        self._inherited_intent.difference_update(group)
        self._resyncs.pop(att, None)
        return None if fid in started else "skipped"

    def _label(self, job: Dict[str, Any], it: Dict[str, Any], expected: Dict[str, Any], rfid: bool) -> str:
        jid, iid, att = job["job_id"], it["item_id"], job["attempt_id"]
        if it["state"] in (L.CLAIMED, L.INTENT):
            r = self._start_group(job, it)
            if r is not None:
                return r
            it = self.ledger.item(jid, iid, att) or it
        if it["state"] != L.STARTED:             # start barrier: hanya label yang start-nya DITERIMA ERP dikirim
            return "skipped"
        if not it.get("zpl"):
            self.ledger.record_outcome(jid, iid, att, "unknown", "unknown" if rfid else "not_applicable",
                                       {"source": "connector", "detail": "payload tidak ada di ledger"})
            return "skipped"

        def _sending() -> bool:
            return self.ledger.transition(jid, iid, att, L.SENDING, from_states=[L.STARTED])

        def _sent() -> None:
            self.ledger.transition(jid, iid, att, L.SENT, from_states=[L.SENDING])
            if self.hooks.get("on_sent"):
                self.hooks["on_sent"](job, iid)

        self._in_label, self._shadow_left = True, 2
        try:
            out = self.printer.print_item(
                it["zpl"], rfid=rfid, epc=it.get("epc"), expected=expected, on_sending=_sending, on_sent=_sent,
                outcome_timeout_s=float(self.policies["outcome_timeout_s"]),
                pause_wait_s=float(self.policies["pause_wait_s"]),
                probe_timeout_s=float(self.policies["status_probe_timeout_s"]), stop=self.stop_event,
                on_state=self._on_state, on_tick=lambda: self._tick(job),
                recent_epcs=[e for e in self.ledger.recent_epcs() if e != it.get("epc")])
        except PrinterUnavailable as e:
            self.last_error = str(e)
            self.log.warning("label %s belum dikirim: %s", it.get("roll_no"), e)
            self._in_label = False
            self._flush_quiet()              # B2: printer tidak siap → hasil tertunda dikirim
            return "printer_not_ready"
        finally:
            self._in_label = False
        if self.hooks.get("after_sent"):     # uji: "listrik padam" sesudah kirim, sebelum hasil tercatat
            self.hooks["after_sent"](job, iid)
        self.ledger.record_outcome(jid, iid, att, out.print_status, out.encode_status, out.evidence)
        self.ledger.log("INFO" if out.result == "confirmed" else "WARN",
                        f"label {it.get('roll_no')}: cetak={out.print_status} encode={out.encode_status}", jid, iid)
        if out.result == "confirmed":
            self.last_confirmed_output_at = _utc().isoformat()
        if self.status_mode == "hs" and out.evidence.get("printer_state") == "ready":
            self._last_ready = (jid, att, time.monotonic())     # B5
        self._count_silence(job, out, rfid)
        try:
            self._report()                   # B2: di antara label hanya bila ≥ N / ≥ 2T (N=1 → tiap label)
        except ErpUnavailable:
            pass  # tersimpan lokal; dikirim saat tersambung
        return "printed"

    def _on_state(self, st: PrinterStatus) -> None:
        """Perubahan status printer saat mencetak → telemetri. Galat APA PUN ditelan (P1): label tetap dinilai dari
        bukti printer, worker tidak macet. 0.2.2: "siap" yang terlihat saat menunggu label TIDAK dikirim di sini
        (telemetri itu dulu menunda deteksi selesai ±0,2 dtk per label) — ditandai dan ikut telemetri berikutnya;
        selama printer sibuk / jeda, hasil tertunda dilaporkan (B2, `_shadow_report`)."""
        try:
            changed = not self.last_status or self.last_status.state != st.state
            self.last_status = st
            if st.hs is not None:
                self.last_probe = time.monotonic()      # status segar dari printer: telemetri tidak perlu probe lagi
            if changed:
                self.log.info("status printer saat mencetak: %s", st.state)
                if self.defer_ready_tel and self._in_label and st.state == "ready":
                    self._telemetry_dirty = True
                else:
                    self._maybe_telemetry(force=True, probe=False)
        except Exception as e:  # noqa: BLE001
            self.erp_reachable = False
            if isinstance(e, ErpError) and e.auth:
                # 0.2.2: perangkat ditolak (401/403) terlihat di tengah label → label ini tetap dinilai, tetapi label
                # berikutnya (juga yang sudah di-start dalam kelompok B4) TIDAK dikirim sampai ERP menerima lagi
                self._block(e)
            self._warn_once("on_state", "telemetri saat mencetak gagal (diabaikan): %s", e, every_s=60.0)
        self._shadow_report(busy=st.state == "printing", blocked=st.state in BLOCKING_STATES)
