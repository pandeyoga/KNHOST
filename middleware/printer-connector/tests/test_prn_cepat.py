"""PRN-CEPAT (0.2.2-cepat, 23–24 Des 2026) — overhead ERP per label dipangkas tanpa melemahkan bukti chip & keamanan.

  (a) panggilan ERP per label turun: `start` ±1 per K (=3) label, `results` ±1 per N label / per T dtk — HANYA di antara
      label, tidak pernah di dalam penantian hasil label (perbaikan tinjauan P1);
  (b) tidak ada byte ZPL label dikirim sebelum ERP menerima `start` label itu, dan ledger SENDING sudah durable;
  (c) job dihentikan di tengah kelompok start (lease hilang / connector berhenti / printer tidak siap lama / pemutus
      mode none) → label ter-start yang belum dikirim = `never_sent`, TIDAK dicetak;
  (d) "crash" sesudah beberapa hasil sebelum dilapor → saat hidup lagi hasil terkirim sekali (id sama), label ter-start
      milik proses lama tidak dicetak;
  (e) koneksi keep-alive ERP putus → sambung ulang, tanpa efek ganda;
  (f) printer tidak siap di tengah job → label ditahan oleh cek ~HS sebelum kirim (walau cek awal dilewati, B5);
  (g) config lama (K=1, N=1, baca 0,4/0,3, tanpa keep-alive) = perilaku lama, termasuk berhenti/restart/pelepasan klaim
      (tinjauan P2; seluruh uji lama juga dijalankan di profil `lama`, lihat profil_uji.py);
  P3 jawaban ERP (results) menunjukkan label menunggu dibatalkan → sisa kelompok tidak dikirim; P4 job selain label baru
      (text_reprint, ganti tag / cetak ulang bila ERP menandainya) → start per label.
Plus skenario keselamatan lama di profil cepat, dan ukuran siklus simulator sebelum vs sesudah (angka simulator, BUKAN
angka printer).
"""
import json
import os
import re
import statistics
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from fake_erp import FakeErp, make_job
from kn_printer_connector import ledger as L
from kn_printer_connector.config import ConfigError, ConnectorConfig, PrinterConfig, from_dict
from kn_printer_connector.erp import ErpClient, ErpError, ErpUnavailable
from kn_printer_connector.worker import PrinterWorker
from profil_uji import kw
from zpl_printer_sim import SimPrinter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_RFW = re.compile(r"\^RFW,H\^FD([0-9A-Fa-f]+)\^FS")


class Crash(Exception):
    pass


class CountingErp(FakeErp):
    """ERP tiruan yang mencatat isi tiap `start`, waktu diterima per item, dan tiap `results` (ukuran, printer sibuk?).
    `latency` = jeda per panggilan (meniru jaringan ke VPS). `reject` = item yang ditolak start (ROLL_NOT_PHYSICAL)."""

    def __init__(self, *a, sim=None, latency=0.0, reject=(), crash_after_start=False, on_start=None, view_extra=None,
                 **k):
        super().__init__(*a, **k)
        self.sim, self.latency, self.reject = sim, latency, set(reject)
        self.crash_after_start, self.on_start, self.view_extra = crash_after_start, on_start, view_extra or {}
        self.start_lists, self.accepted_at, self.results_log = [], {}, []

    def _view(self, j, redelivered):
        return {**super()._view(j, redelivered), **self.view_extra.get(j["id"], {})}

    def _gate(self, name):
        super()._gate(name)
        if self.latency:
            time.sleep(self.latency)

    def start(self, job_id, attempt_id, item_ids, revision):
        self.start_lists.append(list(item_ids))
        bad = []
        with self.lock:
            for it in self.jobs[job_id]["items"]:
                if it["item_id"] in item_ids and it["item_id"] in self.reject and it["status"] == "pending":
                    it.update(status="cancelled", resolution={"action": "cancelled", "reason": "roll_not_physical"})
                    bad.append(it["item_id"])
        res = super().start(job_id, attempt_id, [i for i in item_ids if i not in bad], revision) if \
            [i for i in item_ids if i not in bad] else {"accepted": [], "rejected": []}
        res["rejected"] = res.get("rejected", []) + [{"item_id": i, "code": "ROLL_NOT_PHYSICAL"} for i in bad]
        now = time.monotonic()
        for a in res["accepted"]:
            self.accepted_at.setdefault(a["item_id"], now)
        if self.crash_after_start:
            self.crash_after_start = False
            raise Crash("connector mati sesudah ERP memproses start, sebelum jawaban dicatat")
        if self.on_start:
            self.on_start(item_ids)
        return res

    def results(self, job_id, attempt_id, results):
        busy = bool(self.sim is not None and self.sim.current is not None)
        res = super().results(job_id, attempt_id, results)
        self.results_log.append((time.monotonic(), len(results), busy))
        return res


@pytest.fixture
def sim():
    s = SimPrinter(print_delay_s=0.05).start()
    yield s
    s.release_hang()
    s.stop()


def _worker(tmp_path, sim, erp, profil="cepat", hooks=None, cc=None, pc=None, erp_url="http://fake/api"):
    ckw, pkw = kw(profil)
    ckw.update(cc or {})
    pkw.update(pc or {})
    p = PrinterConfig(name="P1", host="127.0.0.1", port=sim.port, device_key="dk_test", connect_timeout_s=1,
                      io_timeout_s=1, **pkw)
    c = ConnectorConfig(erp_url=erp_url, data_dir=str(tmp_path), printers=[p], **ckw)
    return PrinterWorker(p, c, erp=erp, hooks=hooks)


def _final(erp, jid):
    return all(s not in ("pending", "started") for s in erp.statuses(jid))


def _drain(w, erp, jids, max_steps=300, sleep=0.0):
    jids = [jids] if isinstance(jids, str) else jids
    for _ in range(max_steps):
        try:
            w.step()
        except (ErpUnavailable, ErpError):
            time.sleep(0.05)
        if all(_final(erp, j) for j in jids) and not w.ledger.pending_results():
            return
        if sleep:
            time.sleep(sleep)
    raise AssertionError(f"tidak selesai: {[erp.statuses(j) for j in jids]}")


def _steps(w, n, sleep=0.0):
    out = []
    for _ in range(n):
        try:
            out.append(w.step())
        except (ErpUnavailable, ErpError) as e:
            out.append(f"EXC {type(e).__name__}")
        if sleep:
            time.sleep(sleep)
    return out


def _until(w, cond, max_steps=80):
    for _ in range(max_steps):
        if cond():
            return
        w.step()
    assert cond(), "kondisi tidak tercapai"


def _ids(job, idx):
    return [job["items"][i]["item_id"] for i in idx]


def _never_sent(job, i):
    r = job["items"][i]["results"]
    return len(r) == 1 and (r[0]["print_status"], r[0]["encode_status"]) == ("failed", "failed") and \
        r[0]["evidence"]["error_code"] == "never_sent" and "chip tidak ditulis" in r[0]["evidence"]["detail"]


# ── (a) panggilan ERP per label ─────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("profil", ["lama", "cepat"])
def test_a_panggilan_erp_per_label_turun(tmp_path, sim, profil):
    job = make_job(20)
    erp = CountingErp([job], sim=sim)
    w = _worker(tmp_path, sim, erp, profil)
    _drain(w, erp, job["id"])
    starts, results = erp.calls.count("start"), erp.calls.count("results")
    print(f"\n[PRN-CEPAT (a)] profil {profil}: 20 label → start {starts}× {[len(x) for x in erp.start_lists]}, "
          f"results {results}× {erp.results_batches}")
    assert erp.statuses(job["id"]) == ["confirmed"] * 20 and sim.received == 20
    assert sim.printed_epcs() == [i["epc"] for i in job["items"]]          # urutan item job, sekali per EPC
    assert all(len(i["results"]) == 1 for i in job["items"])
    if profil == "lama":
        assert erp.start_lists == [[i] for i in _ids(job, range(20))]      # per label
        assert erp.results_batches == [1] * 20
    else:
        assert erp.start_lists == [_ids(job, range(k, min(k + 3, 20))) for k in range(0, 20, 3)]   # 1 per K=3 label
        assert results <= 20 // 10 + 2                                     # ±1 per N=10 label (+ sisa saat selesai)
        assert not any(b for _t, _n, b in erp.results_log)                 # tidak pernah saat printer sibuk (P1)


def test_a_hasil_tiap_T_detik_di_antara_label(tmp_path):
    """N besar (100), T = 1 dtk, label ±0,6 dtk: hasil dikirim ±tiap T dtk (bukan tiap label), SELALU di antara label
    (printer tidak sedang mencetak saat `results` dipanggil — P1), dan tidak ada hasil yang tertunda lebih dari T + satu
    siklus label."""
    sim = SimPrinter(print_delay_s=0.4).start()
    try:
        job = make_job(10)
        erp = CountingErp([job], sim=sim)
        w = _worker(tmp_path, sim, erp, cc={"report_every_labels": 100, "report_every_s": 1.0})
        _drain(w, erp, job["id"])
        assert erp.statuses(job["id"]) == ["confirmed"] * 10
        calls = erp.results_log
        busy = sum(1 for _t, _n, b in calls if b)
        lag = max((datetime.fromisoformat(r["reported_at"]) - datetime.fromisoformat(r["outcome_at"])).total_seconds()
                  for r in w.ledger.items(job["id"], job["items"][0]["attempt_id"]))
        print(f"\n[PRN-CEPAT (a)] T=1 dtk, 10 label × ±0,6 dtk: results {len(calls)}× {[n for _t, n, _b in calls]}, "
              f"{busy}× saat printer sibuk, tunda terlama {lag:.2f} dtk")
        assert 2 <= len(calls) <= 7 and busy == 0
        assert lag <= 1.0 + 1.0
        w.close()
    finally:
        sim.stop()


# ── (b) start barrier ───────────────────────────────────────────────────────────────────────────────────────────────
def test_b_tidak_ada_label_dikirim_sebelum_start_diterima(tmp_path, sim):
    """Di simulator: setiap format yang DITERIMA printer diperiksa saat itu juga — item ERP-nya harus sudah `started`
    oleh attempt ini (start diterima lebih dulu) dan ledger-nya sudah SENDING (durable sebelum byte pertama). Item yang
    ditolak start di tengah kelompok (roll tidak lagi stok fisik) tidak pernah dikirim."""
    job = make_job(12)
    erp = CountingErp([job], sim=sim, reject=_ids(job, [6]))
    box, bad, seen = {}, [], []

    def on_format(_n, fmt):
        epc = _RFW.search(fmt).group(1).upper()
        it = next(i for i in job["items"] if i["epc"] == epc)
        seen.append(epc)
        if it["status"] != "started" or not it["attempt_id"]:
            bad.append(("erp", epc, it["status"]))
        if erp.accepted_at.get(it["item_id"], float("inf")) > time.monotonic():
            bad.append(("urutan", epc))
        row = box["w"].ledger.item(job["id"], it["item_id"], it["attempt_id"] or "")
        if not row or row["state"] not in (L.SENDING, L.SENT):
            bad.append(("ledger", epc, row and row["state"]))

    sim.on_format = on_format
    w = box["w"] = _worker(tmp_path, sim, erp)
    _drain(w, erp, job["id"])
    assert not bad, bad
    assert len(seen) == 11 and job["items"][6]["epc"] not in sim.printed_epcs()
    st = erp.statuses(job["id"])
    assert st[6] == "cancelled" and st[:6] + st[7:] == ["confirmed"] * 11
    assert erp.start_lists == [_ids(job, range(k, k + 3)) for k in range(0, 12, 3)]
    row = w.ledger.item(job["id"], job["items"][6]["item_id"], job["items"][0]["attempt_id"])
    assert row["state"] == L.SKIPPED and "ROLL_NOT_PHYSICAL" in row["last_error"] and row["sending_at"] is None
    w.close()


# ── (c) job dihentikan di tengah kelompok start ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("cara", ["lease_hilang", "connector_berhenti", "printer_tidak_siap"])
def test_c_berhenti_di_tengah_kelompok_start_never_sent_tidak_dicetak(tmp_path, sim, cara):
    job = make_job(8)
    erp = CountingErp([job], sim=sim)
    hooks = {}
    if cara == "connector_berhenti":
        hooks["on_sent"] = lambda _j, iid: iid == job["items"][1]["item_id"] and box["w"].stop()
    if cara == "printer_tidak_siap":
        hooks["after_sent"] = lambda _j, iid: iid == job["items"][1]["item_id"] and sim.set_fault(head_open=True)
    box = {}
    w = box["w"] = _worker(tmp_path, sim, erp, hooks=hooks,
                           pc={"not_ready_release_s": 0.5} if cara == "printer_tidak_siap" else None)
    att_of = lambda: job["items"][0]["attempt_id"]  # noqa: E731
    if cara == "connector_berhenti":
        t = threading.Thread(target=w.run_forever, daemon=True)
        t.start()
        t.join(20)
        assert not t.is_alive()
    else:
        second = job["items"][1]["item_id"]
        _until(w, lambda: sim.received == 2 and
               w.ledger.item(job["id"], second, att_of())["state"] in (L.OUTCOME, L.REPORTED))
        if cara == "lease_hilang":
            w.ledger.set_lease(job["id"], att_of(), "2020-01-01T00:00:00+00:00")
            erp.inject_once["renew"] = ErpError(409, "JOB_CLOSED", "Job sudah ditutup operator")
            assert w.step() == "lease_lost"
        else:
            out = []
            end = time.monotonic() + 10
            while time.monotonic() < end and "released" not in out:
                out += _steps(w, 1, sleep=0.1)
            assert "released" in out and w.ledger.job_state(job["id"], att_of()) == "released"
    assert sim.received == 2                                               # label ke-3 (sisa kelompok) tidak dikirim
    assert erp.statuses(job["id"]) == ["confirmed"] * 2 + ["failed"] + ["pending"] * 5
    assert _never_sent(job, 2) and job["items"][2]["epc"] not in sim.printed_epcs()
    assert not w.ledger.pending_results()                                  # never_sent langsung dilaporkan
    w.close()
    if cara in ("connector_berhenti", "printer_tidak_siap"):
        sim.set_fault(head_open=False)
        w2 = _worker(tmp_path, sim, erp)                                   # hidup lagi / printer siap lagi
        _drain(w2, erp, job["id"])
        assert erp.statuses(job["id"]) == ["confirmed"] * 2 + ["failed"] + ["confirmed"] * 5
        assert sim.received == 7 and all(len(i["results"]) == 1 for i in job["items"])
        w2.close()


def test_c_pemutus_mode_none_tidak_mencetak_sisa_kelompok(tmp_path):
    """I3 di profil cepat: printer diam total pada mode none → sesudah 2 label pengiriman berhenti; label lain yang
    sudah ikut di-start dalam kelompok TIDAK dikirim (never_sent), tidak ada format menumpuk di buffer printer."""
    sim = SimPrinter(print_delay_s=0.05, faults={"status_mute": True, "readback_mute": True}).start()
    try:
        job = make_job(6)
        erp = CountingErp([job])
        w = _worker(tmp_path, sim, erp, pc={"status_mode": "none", "settle_s": 0.5})
        out = _steps(w, 6)
        assert out[:3] == ["claimed", "printed", "printed"] and set(out[3:]) == {"halted"}
        assert sim.received == 2 and erp.start_lists == [_ids(job, range(3))]
        assert erp.statuses(job["id"]) == ["unknown"] * 2 + ["failed"] + ["pending"] * 3
        assert _never_sent(job, 2)
        w.close()
    finally:
        sim.stop()


# ── (d) crash sesudah hasil, sebelum lapor ──────────────────────────────────────────────────────────────────────────
def test_d_crash_sesudah_beberapa_hasil_sebelum_lapor(tmp_path, sim):
    """3 hasil tercatat di ledger tetapi belum dilapor (N=10, T=60), lalu "listrik padam" sesudah label ke-4 dikirim.
    Hidup lagi: 3 hasil terkirim dengan result_event_id yang sama (sekali — ACK pertama sengaja hilang pun tidak
    menggandakan), label ke-4 TIDAK PASTI (tidak dicetak ulang), label ke-5 & 6 (sudah di-start dalam kelompok, belum
    dikirim) never_sent, label ke-7 dicetak."""
    job = make_job(7)
    erp = CountingErp([job], sim=sim)
    cc = {"report_every_labels": 10, "report_every_s": 60}
    n = {"k": 0}

    def after_sent(_job, _iid):
        n["k"] += 1
        if n["k"] == 4:
            raise Crash("listrik padam")

    w = _worker(tmp_path, sim, erp, hooks={"after_sent": after_sent}, cc=cc)
    with pytest.raises(Crash):
        for _ in range(40):
            w.step()
    pend = {r["item_id"]: r["result_event_id"] for r in w.ledger.pending_results()}
    assert sorted(pend) == sorted(_ids(job, range(3)))
    assert erp.statuses(job["id"])[:6] == ["started"] * 6 and all(not job["items"][i]["results"] for i in range(3))
    w.close()
    erp.drop_results_response = 1                                          # ACK kiriman pertama sesudah hidup hilang
    w2 = _worker(tmp_path, sim, erp, cc=cc)
    assert [r["item_id"] for r in w2.ledger.recover_after_crash()] == _ids(job, [3])
    _drain(w2, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 3 + ["unknown", "failed", "failed", "confirmed"]
    for iid in _ids(job, range(3)):
        it = next(i for i in job["items"] if i["item_id"] == iid)
        assert [x["result_event_id"] for x in it["results"]] == [pend[iid]]
    assert all(len(i["results"]) == 1 for i in job["items"])               # tidak ada hasil ganda
    assert job["items"][3]["results"][0]["evidence"]["source"] == "connector_recovery"
    assert _never_sent(job, 4) and _never_sent(job, 5)
    assert job["items"][4]["epc"] not in sim.printed_epcs() and job["items"][5]["epc"] not in sim.printed_epcs()
    assert sim.received == 5                                               # label 4 tidak dikirim ulang
    w2.close()


def test_d_crash_sesudah_erp_menerima_start_sebelum_ledger(tmp_path, sim):
    """Mati keras SESUDAH ERP memproses start kelompok tetapi SEBELUM ledger mencatat STARTED (item masih INTENT).
    Hidup lagi: start diulang → ERP menjawab replay (memang sudah di-start proses lama) → never_sent, TIDAK dicetak."""
    job = make_job(6)
    erp = CountingErp([job], sim=sim, crash_after_start=True)
    w = _worker(tmp_path, sim, erp)
    assert w.step() == "claimed"
    with pytest.raises(Crash):
        w.step()
    att = job["items"][0]["attempt_id"]
    assert [r["state"] for r in w.ledger.items(job["id"], att)][:3] == [L.INTENT] * 3
    assert erp.statuses(job["id"]) == ["started"] * 3 + ["pending"] * 3 and sim.received == 0
    w.close()
    w2 = _worker(tmp_path, sim, erp)
    _drain(w2, erp, job["id"])
    assert erp.statuses(job["id"]) == ["failed"] * 3 + ["confirmed"] * 3
    assert all(_never_sent(job, i) for i in range(3)) and sim.received == 3
    assert sim.printed_epcs() == [job["items"][i]["epc"] for i in range(3, 6)]
    w2.close()


# ── (e) keep-alive ERP ──────────────────────────────────────────────────────────────────────────────────────────────
class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"          # keep-alive

    def setup(self):
        super().setup()
        self.n_on_conn = 0
        self.server.st["conns"] += 1

    def _go(self, method):
        st = self.server.st
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else None
        self.n_on_conn += 1
        with st["lock"]:
            st["requests"].append((method, self.path))
            k = len(st["requests"])
        if st.get("sleep"):
            time.sleep(st["sleep"])
        for suffix, dt in (st.get("sleep_paths") or {}).items():
            if self.path.endswith(suffix):
                time.sleep(dt)
        code, payload = st["handler"](method, self.path, body)
        drop_every = st.get("drop_reused_every")
        if (st.pop("drop_next_reused", False) or (drop_every and k % drop_every == 0)) and self.n_on_conn > 1:
            st["dropped"] += 1
            self.close_connection = True          # SUDAH diproses, jawaban tidak pernah dikirim (kasus terburuk)
            return
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        every = st.get("close_after_every")
        if every and k % every == 0:
            self.close_connection = True          # ditutup diam-diam (tanpa "Connection: close") — batas diam server

    def do_GET(self):  # noqa: N802
        self._go("GET")

    def do_POST(self):  # noqa: N802
        self._go("POST")

    def log_message(self, *_a):
        pass


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):  # noqa: ANN001
        pass   # uji timeout: server menulis jawaban ke koneksi yang sudah ditinggal klien (BrokenPipe) — diharapkan


def _serve(handler):
    srv = _Server(("127.0.0.1", 0), _Handler)
    srv.st = {"conns": 0, "requests": [], "dropped": 0, "lock": threading.Lock(), "handler": handler}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _erp_over_http(erp):
    """Bungkus FakeErp sebagai server HTTP kontrak kn-printer-1 (dipakai worker dengan ErpClient sungguhan)."""
    def h(_method, path, body):
        p = path.split("/api", 1)[1]
        body = body or {}
        try:
            if p == "/rfid/printer-agent/config":
                return 200, erp.config()
            if p == "/rfid/printer-agent/telemetry":
                return 200, erp.telemetry(body)
            if p == "/rfid/device-jobs/claim":
                return 200, erp.claim(body.get("limit") or 1)
            j, a, act = re.match(r"^/rfid/device-jobs/([^/]+)/attempts/([^/]+)(?:/(\w+))?$", p).groups()
            if act is None:
                return 200, erp.attempt(j, a)
            if act == "renew":
                return 200, erp.renew(j, a)
            if act == "start":
                return 200, erp.start(j, a, body["item_ids"], body.get("job_revision"))
            return 200, erp.results(j, a, body["results"])
        except ErpError as e:
            return e.status, {"detail": {"code": e.code, "message": e.message, "retryable": e.retryable}}
        except ErpUnavailable as e:
            return 503, {"detail": str(e)}
    return h


def test_e_keepalive_satu_koneksi_dan_sambung_ulang_tanpa_ganda():
    effects = {}

    def handler(_m, path, body):
        if path.endswith("/results"):          # idempoten per result_event_id, seperti ERP
            rid = body["results"][0]["result_event_id"]
            dup = rid in effects
            effects[rid] = effects.get(rid, 0) + (0 if dup else 1)
            return 200, {"acks": [{"result_event_id": rid, "status": "duplicate" if dup else "accepted"}]}
        return 200, {"ok": True}

    srv = _serve(handler)
    try:
        st = srv.st
        c = ErpClient(f"http://127.0.0.1:{srv.server_address[1]}/api", "dk_x", "conn_uji")
        assert c.keepalive
        for _ in range(5):
            assert c.config() == {"ok": True}
        assert c.connections_opened == 1 and st["conns"] == 1               # satu koneksi dipakai ulang
        st["close_after_every"] = 1                                          # server menutup diam-diam tiap jawaban
        for _ in range(3):
            assert c.claim(1) == {"ok": True}
        st["close_after_every"] = 0
        assert len(st["requests"]) == 8                                      # tiap panggilan diproses SEKALI
        assert c.reconnects == 2
        # kasus terburuk: server SUDAH memproses `results` lalu koneksi putus tanpa jawaban → diulang (idempoten),
        # efek di ERP tetap satu (result_event_id sama → duplicate)
        c.config()
        st["drop_next_reused"] = True
        before = len(st["requests"])
        res = c.results("j1", "a1", [{"result_event_id": "res_1", "item_id": "i1"}])
        assert res["acks"][0]["status"] == "duplicate" and effects == {"res_1": 1}
        assert len(st["requests"]) - before == 2 and st["dropped"] == 1
        # endpoint TIDAK idempoten + putus sesudah terkirim → TIDAK diulang
        c.config()
        st["drop_next_reused"] = True
        before = len(st["requests"])
        with pytest.raises(ErpUnavailable):
            c._req("POST", "/uji/tidak-idempoten", {"x": 1}, idempotent=False)  # noqa: SLF001
        time.sleep(0.2)
        assert len(st["requests"]) - before == 1
        # koneksi baru yang gagal (server mati) → ErpUnavailable, tidak berputar
        c.close()
    finally:
        srv.shutdown()
        srv.server_close()


def test_e_timeout_tidak_diulang_dan_pemetaan_galat_tetap():
    def handler(_m, path, _b):
        if path.endswith("/redirect"):
            return 308, {}
        if path.endswith("/rfid/device-jobs/claim"):
            return 404, {"detail": {"code": "JOB_NOT_FOUND", "message": "tidak ada"}}
        if path.endswith("/rfid/printer-agent/config"):
            return 503, {"detail": "sibuk"}
        return 200, {"ok": True}

    srv = _serve(handler)
    try:
        st = srv.st
        c = ErpClient(f"http://127.0.0.1:{srv.server_address[1]}/api", "dk_x", "conn_uji", timeout_s=0.3)
        with pytest.raises(ErpError) as ei:
            c.claim(1)
        assert ei.value.status == 404 and ei.value.code == "JOB_NOT_FOUND" and not ei.value.auth
        with pytest.raises(ErpUnavailable, match="HTTP 503"):
            c.config()
        with pytest.raises(ErpError) as ei:
            c._req("GET", "/redirect")  # noqa: SLF001
        assert ei.value.code == "REDIRECT"
        st["sleep"] = 0.6
        before = len(st["requests"])
        with pytest.raises(ErpUnavailable):
            c.renew("j", "a")                                                # idempoten, tetapi timeout = tidak diulang
        time.sleep(0.9)
        assert len(st["requests"]) - before == 1
    finally:
        srv.shutdown()
        srv.server_close()


def test_e_worker_lewat_http_keepalive_yang_putus_putus(tmp_path, sim):
    """Worker + ErpClient sungguhan (keep-alive) ke ERP tiruan lewat HTTP yang menutup koneksi diam-diam tiap 3 jawaban
    dan tiap 5 permintaan memproses lalu memutus TANPA jawaban: job selesai, tiap label dicetak sekali, tiap item satu
    hasil, klaim tetap satu attempt."""
    job = make_job(8)
    erp = FakeErp([job])
    srv = _serve(_erp_over_http(erp))
    srv.st.update(close_after_every=3, drop_reused_every=5)
    try:
        w = _worker(tmp_path, sim, None, erp_url=f"http://127.0.0.1:{srv.server_address[1]}/api")
        assert w.erp.keepalive
        _drain(w, erp, job["id"], max_steps=400, sleep=0.01)
        assert erp.statuses(job["id"]) == ["confirmed"] * 8 and sim.received == 8
        assert sim.printed_epcs() == [i["epc"] for i in job["items"]]
        assert all(len(i["results"]) == 1 for i in job["items"]) and job["attempts"] == 1
        assert w.erp.reconnects >= 1 and srv.st["dropped"] >= 1
        assert w.erp.connections_opened < len(srv.st["requests"])
        print(f"\n[PRN-CEPAT (e)] {len(srv.st['requests'])} permintaan HTTP lewat {w.erp.connections_opened} koneksi, "
              f"{w.erp.reconnects} sambung ulang, {srv.st['dropped']} jawaban sengaja hilang")
        w.close()
    finally:
        srv.shutdown()
        srv.server_close()


# ── (f) printer tidak siap di tengah job ────────────────────────────────────────────────────────────────────────────
def test_f_printer_tidak_siap_di_tengah_job_tetap_menahan_label(tmp_path, sim):
    job = make_job(6)
    erp = CountingErp([job], sim=sim)
    hooks = {"after_sent": lambda _j, iid: iid == job["items"][1]["item_id"] and sim.set_fault(head_open=True)}
    w = _worker(tmp_path, sim, erp, hooks=hooks)
    att = lambda: job["items"][0]["attempt_id"]  # noqa: E731
    _until(w, lambda: sim.received == 2 and w.ledger.item(job["id"], job["items"][1]["item_id"], att())["state"]
           in (L.OUTCOME, L.REPORTED))
    hs_before = sim.commands.count("~HS")
    out = _steps(w, 6, sleep=0.05)
    assert out[0] == "printer_not_ready" and set(out) == {"printer_not_ready"}
    assert sim.received == 2 and sim.commands.count("~HS") > hs_before    # ~HS ditanya, format TIDAK dikirim
    assert erp.statuses(job["id"])[2] == "started" and not job["items"][2]["results"]   # ditahan, bukan gagal
    assert w.ledger.item(job["id"], job["items"][2]["item_id"], att())["state"] == L.STARTED
    sim.set_fault(head_open=False)
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 6 and sim.received == 6
    assert erp.start_lists == [_ids(job, range(3)), _ids(job, range(3, 6))]
    w.close()


def test_f_perangkat_dinonaktifkan_di_tengah_kelompok_label_berikut_ditahan(tmp_path, sim):
    """Perangkat dinonaktifkan ERP (403) saat label 1 dicetak: hasil label 1 disimpan; label 2 & 3 yang sudah ikut
    di-start TIDAK dikirim selama ditolak (403 terlihat dari telemetri saat mencetak); sesudah aktif lagi dilanjutkan
    dan hasil label 1 terkirim dengan result_event_id yang sama."""
    job = make_job(5)
    erp = CountingErp([job], sim=sim)
    hooks = {"on_sent": lambda _j, iid: iid == job["items"][0]["item_id"] and setattr(erp, "disabled", True)}
    w = _worker(tmp_path, sim, erp, hooks=hooks)
    _steps(w, 8, sleep=0.05)
    assert sim.received == 1 and w.erp_blocked
    pend = w.ledger.pending_results()
    assert len(pend) == 1 and pend[0]["print_status"] == "confirmed"
    rid = pend[0]["result_event_id"]
    assert erp.statuses(job["id"]) == ["started"] * 3 + ["pending"] * 2   # 2 & 3 ditahan, bukan gagal
    erp.disabled = False
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 5 and sim.received == 5
    assert [x["result_event_id"] for x in job["items"][0]["results"]] == [rid]
    w.close()


def test_p1_lapor_di_antara_label_dibatasi_report_timeout(tmp_path, sim):
    """ERP sungguhan lewat HTTP yang menjawab `results` setelah 2,5 dtk; `report_timeout_s` 0,4 dtk, T 0,2 dtk (jatuh
    tempo tiap label): label berikutnya tertahan paling lama ±batas itu sekali, lalu lapor di antara label berhenti
    30 dtk; semua label terkonfirmasi; hasil tetap terkirim saat job selesai (batas http_timeout_s), satu hasil
    per item."""
    job = make_job(6)
    erp = FakeErp([job])
    srv = _serve(_erp_over_http(erp))
    srv.st["sleep_paths"] = {"/results": 2.5}
    try:
        w = _worker(tmp_path, sim, None, erp_url=f"http://127.0.0.1:{srv.server_address[1]}/api",
                    cc={"report_every_s": 0.2, "report_timeout_s": 0.4})
        _drain(w, erp, job["id"], max_steps=200)
        ts = [lb["t"] for lb in sim.labels]
        gaps = [b - a for a, b in zip(ts, ts[1:])]
        print(f"\n[PRN-CEPAT P1] results 2,5 dtk, batas lapor 0,4 dtk: jarak antar label {[round(g, 2) for g in gaps]}")
        assert erp.statuses(job["id"]) == ["confirmed"] * 6 and sim.received == 6
        assert all(len(i["results"]) == 1 for i in job["items"])
        assert max(gaps) < 0.05 + 0.4 + 1.0                                # cetak tiruan + batas lapor + kelonggaran
        w.close()
    finally:
        srv.shutdown()
        srv.server_close()


def _held_started_lama(tmp_path, sim, erp_kw=None, **pc):
    """Config lama (K=1): label 2 di-start, lalu kepala dibuka SEBELUM cek pra-kirim → label 2 ditahan STARTED."""
    job = make_job(3)
    box = {}

    def on_start(ids):
        if ids == [job["items"][1]["item_id"]] and not box.get("done"):
            box["done"] = True
            sim.set_fault(head_open=True)

    erp = CountingErp([job], sim=sim, on_start=on_start, **(erp_kw or {}))
    w = _worker(tmp_path, sim, erp, "lama", pc=pc or None)

    def second_state():
        att = job["items"][0]["attempt_id"]
        row = w.ledger.item(job["id"], job["items"][1]["item_id"], att) if att else None
        return row["state"] if row else None

    _until(w, lambda: second_state() == L.STARTED and sim.received == 1)
    return job, erp, w


def test_g_lama_restart_label_ditahan_dilanjutkan_seperti_0_2_1(tmp_path, sim):
    job, erp, w = _held_started_lama(tmp_path, sim)
    w.close()                                                              # "mati" / restart
    sim.set_fault(head_open=False)
    w2 = _worker(tmp_path, sim, erp, "lama")
    _drain(w2, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 3 and sim.received == 3   # dicetak, bukan never_sent
    assert not any(r["evidence"].get("error_code") == "never_sent" for i in job["items"] for r in i["results"])
    w2.close()


def test_g_lama_berhenti_normal_label_ditahan_tidak_never_sent(tmp_path, sim):
    job, erp, w = _held_started_lama(tmp_path, sim)
    t = threading.Thread(target=w.run_forever, daemon=True)
    t.start()
    time.sleep(0.4)
    w.stop()
    t.join(15)
    assert not t.is_alive()
    assert erp.statuses(job["id"]) == ["confirmed", "started", "pending"] and not job["items"][1]["results"]
    w.close()
    sim.set_fault(head_open=False)
    w2 = _worker(tmp_path, sim, erp, "lama")
    _drain(w2, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 3 and sim.received == 3
    w2.close()


def test_g_lama_printer_tidak_siap_lama_klaim_ditahan_seperti_0_2_1(tmp_path, sim):
    job, erp, w = _held_started_lama(tmp_path, sim, not_ready_release_s=0.3)
    out = _steps(w, 12, sleep=0.1)
    assert "released" not in out and set(out) == {"printer_not_ready"}
    assert w.ledger.job_state(job["id"], job["items"][0]["attempt_id"]) == "active"
    assert erp.statuses(job["id"]) == ["confirmed", "started", "pending"] and not job["items"][1]["results"]
    sim.set_fault(head_open=False)
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 3 and sim.received == 3
    w.close()


def test_g_lama_crash_sesudah_erp_menerima_start_dicetak_seperti_0_2_1(tmp_path, sim):
    job = make_job(3)
    erp = CountingErp([job], sim=sim, crash_after_start=True)
    w = _worker(tmp_path, sim, erp, "lama")
    assert w.step() == "claimed"
    with pytest.raises(Crash):
        w.step()
    w.close()
    w2 = _worker(tmp_path, sim, erp, "lama")
    _drain(w2, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 3 and sim.received == 3
    w2.close()


def test_p3_pembatalan_terlihat_di_jawaban_results_sisa_kelompok_tidak_dikirim(tmp_path, sim):
    """Operator membatalkan label menunggu (7–9) saat label 1 dicetak. Jawaban `results` berikutnya (yang toh dikirim)
    menunjukkan label menunggu berkurang → sisa kelompok (label 2–3) TIDAK dikirim (never_sent), status attempt dibaca
    sekali, label 4–6 yang masih menunggu dicetak dengan revisi baru. Tanpa panggilan ERP tambahan per label."""
    job = make_job(9)
    erp = CountingErp([job], sim=sim)
    hooks = {"on_sent": lambda _j, iid: iid == job["items"][0]["item_id"] and
             [erp.cancel(job["id"], x) for x in _ids(job, range(6, 9))]}
    w = _worker(tmp_path, sim, erp, hooks=hooks, cc={"report_every_labels": 1})
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed", "failed", "failed"] + ["confirmed"] * 3 + ["cancelled"] * 3
    assert _never_sent(job, 1) and _never_sent(job, 2) and "dibatalkan" in job["items"][1]["results"][0][
        "evidence"]["detail"]
    assert sim.received == 4 and erp.calls.count("attempt") == 1
    assert erp.start_lists == [_ids(job, range(3)), _ids(job, range(3, 6))]
    w.close()


@pytest.mark.parametrize("kind,extra", [("text_reprint", {}), ("rfid_tag", {"source": "retag"}),
                                        ("rfid_tag", {"source": "reprint"}), ("rfid_tag", {})])
def test_p4_job_ganti_tag_cetak_ulang_start_per_label(tmp_path, sim, kind, extra):
    job = make_job(5, kind=kind)
    erp = CountingErp([job], sim=sim, view_extra={job["id"]: extra})
    w = _worker(tmp_path, sim, erp, cc={"start_batch": 3})
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 5
    if kind == "rfid_tag" and not extra:                                   # label baru: kelompok K=3
        assert erp.start_lists == [_ids(job, range(3)), _ids(job, range(3, 5))]
    else:                                                                  # cetak ulang / ganti tag: per label
        assert erp.start_lists == [[i] for i in _ids(job, range(5))]
    w.close()


def test_m1_hasil_tertunda_dihitung_lewat_indeks(tmp_path):
    led = L.Ledger(str(tmp_path / "l.sqlite3"))
    assert "items_state" in {r["name"] for r in led.db.execute("PRAGMA index_list(items)")}
    q = "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM items WHERE state=?"
    plan = " ".join(str(tuple(r)) for r in led.db.execute(q, (L.OUTCOME,)))
    assert "items_state" in plan, plan
    led.close()


# ── (g) config lama ─────────────────────────────────────────────────────────────────────────────────────────────────
def test_g_config_lama_berperilaku_seperti_sebelumnya(tmp_path, sim):
    job = make_job(6)
    erp = CountingErp([job], sim=sim)
    w = _worker(tmp_path, sim, erp, "lama")
    assert (w.start_batch, w.report_n, w.report_t, w.ready_reuse_s, w.defer_ready_tel) == (1, 1, 0.0, 0.0, False)
    assert (w.printer.outcome_poll_s, w.printer.outcome_tail_s) == (0.4, 0.3)
    conns = sim.connections
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 6
    assert erp.start_lists == [[i] for i in _ids(job, range(6))]           # start per label
    assert erp.results_batches == [1] * 6                                  # hasil per label
    assert sim.connections - conns >= 12                                   # cek awal + cek pra-kirim tiap label
    w.close()
    c = ErpClient("https://erp.contoh.id/api", "dk", "conn", keepalive=False)
    assert not c.keepalive                                                 # jalur urllib lama


def test_g_kunci_config_bawaan_lama_dan_validasi():
    base = {"erp_url": "https://erp.contoh.id", "printers": [{"name": "A", "host": "10.0.0.5", "device_key": "dk"}]}
    cfg = from_dict(base)
    p = cfg.printers[0]
    assert (cfg.start_batch, cfg.report_every_labels, cfg.report_every_s, cfg.http_keepalive) == (3, 10, 3.0, True)
    assert cfg.report_timeout_s == 2.0
    assert (p.outcome_poll_s, p.outcome_tail_s, p.ready_reuse_s, p.telemetry_defer_ready) == (0.12, 0.1, 5.0, True)
    old = from_dict({**base, "start_batch": 1, "report_every_labels": 1, "report_every_s": 0, "http_keepalive": False,
                     "printers": [{**base["printers"][0], "outcome_poll_s": 0.4, "outcome_tail_s": 0.3,
                                   "ready_reuse_s": 0, "telemetry_defer_ready": False}]})
    po = old.printers[0]
    assert (old.start_batch, old.report_every_labels, old.report_every_s, old.http_keepalive) == (1, 1, 0.0, False)
    assert (po.outcome_poll_s, po.outcome_tail_s, po.ready_reuse_s, po.telemetry_defer_ready) == (0.4, 0.3, 0.0, False)
    for bad in ({"start_batch": 0}, {"start_batch": 201}, {"report_every_labels": 0}, {"report_every_s": -1},
                {"http_keepalive": "mungkin"}, {"report_timeout_s": 0}):
        with pytest.raises(ConfigError):
            from_dict({**base, **bad})
    bad_p = from_dict({**base, "printers": [{**base["printers"][0], "outcome_poll_s": 0},
                                            {"name": "B", "host": "10.0.0.6", "device_key": "dk"}]})
    assert [x.name for x in bad_p.printers] == ["B"] and "outcome_poll_s" in bad_p.printer_errors[0]
    with open(os.path.join(ROOT, "config.example.json"), encoding="utf-8") as fh:
        ex = from_dict(json.load(fh), need_keys=False)
    assert ex.start_batch == 3 and ex.report_timeout_s == 2 and ex.printers[0].outcome_poll_s == 0.12


# ── skenario keselamatan lama di profil cepat ───────────────────────────────────────────────────────────────────────
def test_cepat_partial_7_ok_2_gagal_1_tidak_pasti(tmp_path, sim):
    sim.set_fault(encode_fail={4, 7}, hang={10})
    job = make_job(10)
    erp = CountingErp([job], sim=sim)
    w = _worker(tmp_path, sim, erp)
    _drain(w, erp, job["id"])
    st = erp.statuses(job["id"])
    assert st.count("confirmed") == 7 and st[3] == st[6] == "failed" and st[9] == "unknown"
    assert sim.received == 10 and "batas waktu" in job["items"][9]["results"][-1]["evidence"]["detail"]
    w.close()


def test_cepat_putus_koneksi_balasan_basi_dan_ganda(tmp_path, sim):
    sim.set_fault(drop_at=2, late_readback={4, 5}, duplicate_results=True)
    job = make_job(6)
    erp = CountingErp([job], sim=sim)
    w = _worker(tmp_path, sim, erp)
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed", "unknown", "confirmed", "unknown", "unknown", "confirmed"]
    assert sim.received == 6                                               # tidak ada label dikirim dua kali
    ev = job["items"][5]["results"][-1]["evidence"]
    assert ev["readback_epc"] == job["items"][5]["epc"] and job["items"][4]["epc"] in ev["stale_replies"]
    w.close()


def test_cepat_printer_tidak_siap_antar_label_hasil_dilapor(tmp_path, sim):
    """Kepala dibuka sesudah label 1: hasil label 1 (tertunda, N/T belum tercapai) dilaporkan begitu cek pra-kirim
    label 2 menemukan printer tidak siap — di antara label, bukan di dalam penantian; label 2 ditahan lalu dicetak."""
    job = make_job(3)
    erp = CountingErp([job], sim=sim)
    hooks = {"after_sent": lambda _j, iid: iid == job["items"][0]["item_id"] and sim.set_fault(head_open=True)}
    w = _worker(tmp_path, sim, erp, hooks=hooks, cc={"report_every_s": 60})
    first = job["items"][0]
    _until(w, lambda: sim.received == 1 and
           w.ledger.item(job["id"], first["item_id"], first["attempt_id"])["state"] == L.OUTCOME)
    assert job["items"][0]["results"] == []                                # belum jatuh tempo N/T
    assert w.step() == "printer_not_ready"
    assert erp.statuses(job["id"]) == ["confirmed", "started", "started"] and sim.received == 1
    sim.set_fault(head_open=False)
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 3 and sim.received == 3
    assert not any(b for _t, _n, b in erp.results_log)
    w.close()


def test_cepat_ack_hilang_dikirim_ulang_id_sama(tmp_path, sim):
    job = make_job(4)
    erp = CountingErp([job], sim=sim)
    erp.drop_results_response = 2
    w = _worker(tmp_path, sim, erp)
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 4 and sim.received == 4
    assert all(len(i["results"]) == 1 for i in job["items"]) and erp.calls.count("results") >= 3
    w.close()


def test_cepat_berhenti_rapi_label_berjalan_selesai(tmp_path):
    sim = SimPrinter(print_delay_s=1.2).start()
    try:
        job = make_job(4)
        erp = CountingErp([job], policies={"outcome_timeout_s": 6})
        w = _worker(tmp_path, sim, erp)
        t = threading.Thread(target=w.run_forever, daemon=True)
        t.start()
        end = time.monotonic() + 10
        while time.monotonic() < end and sim.received < 1:
            time.sleep(0.02)
        w.stop()
        t.join(15)
        assert not t.is_alive()
        assert erp.statuses(job["id"]) == ["confirmed", "failed", "failed", "pending"]  # label berjalan selesai
        assert _never_sent(job, 1) and _never_sent(job, 2) and sim.received == 1
        w.close()
    finally:
        sim.stop()


# ── ukuran siklus simulator (BUKAN angka printer) ───────────────────────────────────────────────────────────────────
def _siklus(tmp_path, profil, n=10):
    sim = SimPrinter(print_delay_s=0.6, status_delay_s=0.03).start()
    try:
        job = make_job(n)
        erp = CountingErp([job], sim=sim, latency=0.1, policies={"telemetry_interval_s": 30})
        w = _worker(tmp_path / profil, sim, erp, profil)
        _drain(w, erp, job["id"])
        ts = [lb["t"] for lb in sim.labels]
        gaps = [b - a for a, b in zip(ts, ts[1:])]
        calls = len(erp.calls)
        w.close()
        return statistics.median(gaps), calls / n
    finally:
        sim.stop()


def test_ukur_siklus_simulator_sebelum_sesudah(tmp_path):
    """Simulator: cetak 0,60 dtk/label, jawab ~HS 0,03 dtk, setiap panggilan ERP 0,10 dtk (keep-alive TIDAK
    dimodelkan — hemat B3 tidak termasuk). Angka ini menunjukkan arah, bukan angka CP30EN."""
    lama, lama_calls = _siklus(tmp_path, "lama")
    cepat, cepat_calls = _siklus(tmp_path, "cepat")
    print(f"\n[PRN-CEPAT ukur] siklus median per label: lama {lama:.2f} dtk ({lama_calls:.1f} panggilan ERP/label), "
          f"cepat {cepat:.2f} dtk ({cepat_calls:.1f} panggilan ERP/label); cetak tiruan 0,60 dtk")
    assert cepat < lama - 0.25
