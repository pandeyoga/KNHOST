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
IN_FLIGHT = (L.INTENT, L.STARTED, L.SENDING, L.SENT, L.OUTCOME)   # item yang membuat klaim TIDAK boleh dilepas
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
                         status_mode=pcfg.status_mode, settle_s=pcfg.settle_s)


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
                                    timeout_s=ccfg.http_timeout_s)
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
        if not self.config_loaded_at:
            self._load_config()                    # tanpa config pertama: tunggu ERP (backoff)
        elif time.monotonic() - self.config_loaded_at > 600:
            try:
                self._load_config()
            except ErpUnavailable:
                self.erp_reachable = False
        try:   # saat ditolak: telemetri = tes "sudah aktif?"; instance terblokir: tanpa probe printer (M1)
            self._maybe_telemetry(force=bool(self.erp_blocked), probe=not self.instance_blocked)
        except ErpUnavailable:
            self.erp_reachable = False
        except ErpError as e:
            if e.auth:
                raise
            self._warn_once("telemetry", "telemetri ditolak ERP: %s", e)
        try:
            self.report_pending()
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
        if isinstance(res, dict) and "instance_blocked" in res:
            self.instance_blocked = bool(res.get("instance_blocked"))

    # ── hasil ──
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
        """P10 — printer tidak siap > N dtk dan TIDAK ada label job ini yang sudah dimulai → lepas klaim."""
        att = job["attempt_id"]
        since = self._not_ready_since.setdefault(att, time.monotonic())
        if time.monotonic() - since < float(self.policies["not_ready_release_s"]):
            return False
        return not any(it["state"] in IN_FLIGHT for it in items)

    def _tick(self, job: Dict[str, Any]) -> None:
        """P4 — dipanggil dari dalam penantian satu label (jeda/kertas habis): lease diperpanjang di sana."""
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
            return "job_done"
        if self.stop_event.is_set():
            return "stopping"
        st = self._step_probe or self._probe()
        if not st.ready:
            self._telemetry_quiet()
            if self._should_release(job, items):
                self.ledger.finish_job(jid, att, "released", f"printer tidak siap ({st.state}) — klaim dilepas")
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
        for it in self.ledger.items(jid, att):
            if it["state"] not in L.NOT_SENT:
                continue
            r = self._label(job, it, expected, rfid)
            if r == "skipped":
                continue
            return r
        return "progress"

    def _lost(self, job: Dict[str, Any]) -> str:
        self._stop_job(job, "lease_lost", "lease diambil alih / job ditutup ERP")
        self.log.warning("lease job %s hilang — label yang belum dimulai dilepas ke ERP", job.get("job_number"))
        return "lease_lost"

    def _stop_job(self, job: Dict[str, Any], state: str, note: str) -> None:
        """Job dihentikan lokal (lease hilang, job hilang/ditutup, dilepas, pemutus). M17: item `STARTED` yang BELUM
        mulai dikirim (SENDING ditulis durable sebelum byte pertama, jadi STARTED = pasti belum menyentuh printer)
        dilaporkan cetak `failed` dengan bukti `never_sent` — ERP tidak menampilkannya sebagai "klaim habis saat
        mencetak" dan operator tahu chip tidak ditulis."""
        jid, att = job["job_id"], job["attempt_id"]
        rfid = job.get("kind") == "rfid_tag"
        n = 0
        for it in self.ledger.items(jid, att):
            if it["state"] != L.STARTED:
                continue
            self.ledger.record_outcome(jid, it["item_id"], att, "failed", "failed" if rfid else "not_applicable", {
                "source": "connector", "error_code": "never_sent", "printer_state": (
                    self.last_status.state if self.last_status else "unknown"),
                "detail": f"label TIDAK dikirim ke printer (job dihentikan: {note})"[:200]
                          + " — chip tidak ditulis; aman dicetak ulang dengan EPC baru"})
            n += 1
        self.ledger.finish_job(jid, att, state, note)
        if n:
            self.log.warning("job %s dihentikan (%s): %d label sudah di-start tetapi TIDAK dikirim → dilaporkan "
                             "gagal (never_sent)", job.get("job_number"), note, n)
            try:
                self.report_pending()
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

    def _label(self, job: Dict[str, Any], it: Dict[str, Any], expected: Dict[str, Any], rfid: bool) -> str:
        jid, iid, att = job["job_id"], it["item_id"], job["attempt_id"]
        if it["state"] == L.CLAIMED:
            self.ledger.transition(jid, iid, att, L.INTENT, from_states=[L.CLAIMED])
        if it["state"] in (L.CLAIMED, L.INTENT):
            try:
                res = self.erp.start(jid, att, [iid], job.get("revision"))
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
            if not any(a.get("item_id") == iid for a in res.get("accepted") or []):
                rej = next((r for r in res.get("rejected") or [] if r.get("item_id") == iid), {})
                self.ledger.transition(jid, iid, att, L.SKIPPED, last_error=json.dumps(rej)[:300])
                return "skipped"
            self.ledger.transition(jid, iid, att, L.STARTED, from_states=[L.CLAIMED, L.INTENT])
            self._resyncs.pop(att, None)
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
            return "printer_not_ready"
        if self.hooks.get("after_sent"):     # uji: "listrik padam" sesudah kirim, sebelum hasil tercatat
            self.hooks["after_sent"](job, iid)
        self.ledger.record_outcome(jid, iid, att, out.print_status, out.encode_status, out.evidence)
        self.ledger.log("INFO" if out.result == "confirmed" else "WARN",
                        f"label {it.get('roll_no')}: cetak={out.print_status} encode={out.encode_status}", jid, iid)
        if out.result == "confirmed":
            self.last_confirmed_output_at = _utc().isoformat()
        self._count_silence(job, out, rfid)
        try:
            self.report_pending()
        except ErpUnavailable:
            pass  # tersimpan lokal; dikirim saat tersambung
        return "printed"

    def _on_state(self, st: PrinterStatus) -> None:
        """Perubahan status printer saat mencetak → telemetri. Galat APA PUN ditelan (P1): label tetap dinilai dari
        bukti printer, worker tidak macet."""
        try:
            changed = not self.last_status or self.last_status.state != st.state
            self.last_status = st
            if changed:
                self.log.info("status printer saat mencetak: %s", st.state)
                self._maybe_telemetry(force=True, probe=False)
        except Exception as e:  # noqa: BLE001
            self.erp_reachable = False
            self._warn_once("on_state", "telemetri saat mencetak gagal (diabaikan): %s", e, every_s=60.0)
