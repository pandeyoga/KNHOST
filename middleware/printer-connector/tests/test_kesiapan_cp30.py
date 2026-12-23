"""Kesiapan colok pertama CP30EN (18 Des 2026) — temuan audit B2, P1–P5, P10, K1, K3, K4, K8, K12, K13 + kontrak
K-A…K-F. Semua tanpa perangkat: connector asli + simulator TCP + ERP tiruan (`fake_erp.py`)."""
import json
import logging
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from fake_erp import FakeErp, make_job, zpl_for
from kn_printer_connector import ledger as L
from kn_printer_connector.__main__ import main
from kn_printer_connector.config import ConfigError, ConnectorConfig, PrinterConfig, from_dict
from kn_printer_connector.erp import ErpClient, ErpError, ErpUnavailable
from kn_printer_connector.worker import PrinterWorker, SingleInstanceLock
from profil_uji import AKTIF, kw
from zpl_printer_sim import SimPrinter


@pytest.fixture(autouse=True, params=["lama", "cetak"])
def profil(request):
    """0.2.2 — uji lama dijalankan di profil `lama` (bukti perilaku lama, (g)) dan `cetak` (sisi printer cepat, ERP per
    label). Lihat tests/profil_uji.py."""
    AKTIF["nama"] = request.param
    yield request.param
    AKTIF["nama"] = "lama"


@pytest.fixture
def sim():
    s = SimPrinter(print_delay_s=0.05).start()
    yield s
    s.release_hang()
    s.stop()


def _worker(tmp_path, sim, erp, hooks=None, **pkw):
    ckw, ppkw = kw()
    pc = PrinterConfig(name="P1", host="127.0.0.1", port=sim.port, device_key="dk_test", connect_timeout_s=1,
                       io_timeout_s=1, **{**ppkw, **pkw})
    cc = ConnectorConfig(erp_url="http://fake/api", data_dir=str(tmp_path), printers=[pc], **ckw)
    return PrinterWorker(pc, cc, erp=erp, hooks=hooks)


def _steps(w, n, sleep=0.0):
    out = []
    for _ in range(n):
        try:
            out.append(w.step())
        except (ErpUnavailable, ErpError) as e:
            out.append(f"EXC {type(e).__name__} {getattr(e, 'status', '')}".strip())
        if sleep:
            time.sleep(sleep)
    return out


def _final(erp, job_id):
    return all(s not in ("pending", "started") for s in erp.statuses(job_id))


def _drain(w, erp, job_ids, max_steps=120, sleep=0.0):
    job_ids = [job_ids] if isinstance(job_ids, str) else job_ids
    for _ in range(max_steps):
        try:
            w.step()
        except (ErpUnavailable, ErpError):
            time.sleep(0.05)
        if all(_final(erp, j) for j in job_ids) and not w.ledger.pending_results():
            return
        if sleep:
            time.sleep(sleep)
    raise AssertionError(f"tidak selesai: {[erp.statuses(j) for j in job_ids]}")


def _run(w):
    t = threading.Thread(target=w.run_forever, daemon=True)
    t.start()
    return t


def _wait(cond, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def _ev(job, n):
    return job["items"][n]["results"][-1]["evidence"]


# ── B2 / K-F: status_mode none ──────────────────────────────────────────────────────────────────────────────────
def test_status_mode_none_silent_printer_prints_but_never_confirms_without_readback(tmp_path):
    """Printer diam terhadap ~HS DAN tidak mengembalikan ^HV: label tetap dicetak (chip tertulis di simulator) tetapi
    dilaporkan TIDAK PASTI — tidak ada sukses tanpa bukti. Tidak ada satu pun perintah ~ dikirim ke printer."""
    sim = SimPrinter(print_delay_s=0.05, faults={"status_mute": True, "readback_mute": True}).start()
    try:
        job = make_job(2)
        erp = FakeErp([job])
        w = _worker(tmp_path, sim, erp, status_mode="none", settle_s=0.6)
        _drain(w, erp, job["id"])
        assert erp.statuses(job["id"]) == ["unknown", "unknown"]
        assert sim.received == 2 and len(sim.printed_epcs()) == 2
        for n in range(2):
            r = job["items"][n]["results"][-1]
            assert (r["print_status"], r["encode_status"]) == ("unknown", "unknown")
            assert r["evidence"]["source"] == "status_mode_none" and "TIDAK terkonfirmasi" in r["evidence"]["detail"]
        assert not [c for c in sim.commands if c in ("~HS", "~HQES", "~HI")]
        assert erp.telemetry_log and all(b["printer"]["status_mode"] == "none" and
                                         b["connector"]["status_mode"] == "none" for b in erp.telemetry_log)
        w.close()
    finally:
        sim.stop()


def test_status_mode_none_with_assume_written_still_never_confirms(tmp_path):
    """Profil 'tanpa laporan encode, anggap tertulis' (E3) + mode none: tetap TIDAK PASTI (bukan sukses palsu)."""
    sim = SimPrinter(print_delay_s=0.05, faults={"status_mute": True, "encode_fail": {2}}).start()
    try:
        job = make_job(2, readback=False)
        erp = FakeErp([job], expected={"readback": False, "encode_result": False, "confirm_without_readback": True})
        w = _worker(tmp_path, sim, erp, status_mode="none", settle_s=0.5)
        _drain(w, erp, job["id"])
        assert erp.statuses(job["id"]) == ["unknown", "unknown"]
        assert "anggap tertulis" in _ev(job, 1)["detail"]
        w.close()
    finally:
        sim.stop()


def test_status_mode_none_confirms_only_matching_readback(tmp_path):
    sim = SimPrinter(print_delay_s=0.05, faults={"status_mute": True, "encode_fail": {2},
                                                 "readback_mismatch": {3}}).start()
    try:
        job, tjob = make_job(3), make_job(1, kind="text_reprint")
        erp = FakeErp([job, tjob])
        w = _worker(tmp_path, sim, erp, status_mode="none", settle_s=1.5)
        _drain(w, erp, [job["id"], tjob["id"]])
        assert erp.statuses(job["id"]) == ["confirmed", "failed", "failed"]
        ev = _ev(job, 0)
        assert ev["source"] == "printer_readback" and ev["readback_epc"] == job["items"][0]["epc"]
        assert ev["waited_s"] < 1.5                      # berhenti lebih awal begitu EPC label ini kembali
        assert "DISIMPULKAN dari baca balik" in ev["detail"] and ev["print_inferred_from"] == "readback"   # M6
        assert erp.statuses(tjob["id"]) == ["unknown"]    # label teks tanpa bukti apa pun = tidak pasti
        assert sim.received == 4
        w.close()
    finally:
        sim.stop()


def test_status_mode_hs_reported_in_telemetry(tmp_path, sim):
    job = make_job(1)
    erp = FakeErp([job])
    w = _worker(tmp_path, sim, erp)
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"]
    assert all(b["printer"]["status_mode"] == "hs" for b in erp.telemetry_log)
    w.close()


# ── P3 / K-A / K-B: VERSION_CONFLICT ────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("operator", ["cancel", "old_erp_bump"])
def test_version_conflict_resumes_without_claim_storm(tmp_path, sim, operator):
    """E5 — sesudah label 1, operator membatalkan label 3 (K-A: revisi naik) ATAU ERP lama menaikkan revisi karena
    keputusan lain. Start label 2 → 409 VERSION_CONFLICT → status attempt → revisi diperbarui, item non-pending
    dilewati, sisa label dicetak. Tidak ada klaim ulang selama job berjalan; sesudahnya ≤ 1 klaim per poll."""
    job = make_job(4)
    poll = 0.1
    erp = FakeErp([job], policies={"poll_interval_s": poll})
    fired = {"done": False}

    def after_results(job_id, _att, _res):
        if not fired["done"]:
            fired["done"] = True
            if operator == "cancel":
                erp.cancel(job_id, job["items"][2]["item_id"])
            else:
                erp.bump_revision(job_id)

    w = _worker(tmp_path, sim, erp, hooks={"after_results_sent": after_results})
    t = _run(w)
    assert _wait(lambda: _final(erp, job["id"]))
    time.sleep(1.0)
    w.stop()
    t.join(15)
    # Paket A (0.2.1) — sesudah job selesai klaim berikutnya SEGERA (tanpa jeda poll), jadi hitungan "saat selesai"
    # diambil dari urutan panggilan: klaim sebelum hasil terakhir terkirim = klaim selama job berjalan.
    last_results = max(i for i, c in enumerate(erp.calls) if c == "results")
    claims_at_done = erp.calls[:last_results].count("claim")
    want = ["confirmed", "confirmed", "cancelled", "confirmed"] if operator == "cancel" else ["confirmed"] * 4
    assert erp.statuses(job["id"]) == want
    assert sim.received == (3 if operator == "cancel" else 4)
    assert "attempt" in erp.calls and job["attempts"] == 1
    assert claims_at_done == 1
    assert erp.calls.count("claim") - claims_at_done <= 1.0 / poll + 2
    if operator == "cancel":
        assert job["items"][2]["epc"] not in sim.printed_epcs()
        att = job["items"][0]["attempt_id"]
        row = w.ledger.item(job["id"], job["items"][2]["item_id"], att)
        assert row["state"] == L.SKIPPED and "cancelled" in row["last_error"]
    w.close()


@pytest.mark.parametrize("fault", ["lease_conflict", "job_not_found"])
def test_job_gone_stops_job_and_redelivery_is_idle(tmp_path, sim, fault):
    """K-C/K-B — attempt bukan milik kita lagi (409 LEASE_CONFLICT) / job tidak ada (404 JOB_NOT_FOUND): job dihentikan;
    ERP yang masih mengirim ulang attempt yang sama = bukan pekerjaan baru ("idle" → jeda), bukan klaim berantai."""
    job = make_job(2)
    erp = FakeErp([job])
    if fault == "lease_conflict":
        erp.inject["start"] = ErpError(409, "LEASE_CONFLICT", "lease milik instance lain")
    w = _worker(tmp_path, sim, erp)
    assert w.step() == "claimed"
    if fault == "job_not_found":
        erp.jobs.pop(job["id"])
    assert w.step() == "aborted"
    erp.inject.clear()
    assert _steps(w, 4) == ["idle"] * 4
    assert sim.received == 0
    w.close()


# ── P1: galat di tengah label ───────────────────────────────────────────────────────────────────────────────────
def test_telemetry_403_mid_label_does_not_stall_worker(tmp_path):
    """E4 — telemetri ditolak 403 tepat saat label dicetak. Dulu: item SENT selamanya + RuntimeError tiap langkah.
    Sekarang: galat telemetri ditelan di dalam penantian, label dinilai dari bukti printer, tidak ada item yang
    tertinggal SENT, worker lanjut sesudah perangkat diterima lagi, tidak ada label dikirim dua kali."""
    sim = SimPrinter(print_delay_s=0.4).start()
    try:
        job = make_job(3)
        erp = FakeErp([job])
        mark = {}

        def on_sent(_job, iid):
            if iid == job["items"][0]["item_id"]:
                mark["calls"] = len(erp.calls)
                erp.inject["telemetry"] = ErpError(403, "HTTP_403", "Device dinonaktifkan — hubungi admin")

        w = _worker(tmp_path, sim, erp, hooks={"on_sent": on_sent})
        assert w.step() == "claimed"
        assert w.step() == "printed"
        assert "telemetry" in erp.calls[mark["calls"]:]          # telemetri dicoba saat label berjalan → 403
        states = [i["state"] for i in w.ledger.items(job["id"], job["items"][0]["attempt_id"])]
        assert L.SENT not in states and L.SENDING not in states
        assert job["items"][0]["results"][-1]["print_status"] == "confirmed"
        out = _steps(w, 3)
        assert "EXC ErpError 403" in out and sim.received == 1   # telemetri 403 di langkah biasa → berhenti mulai
        erp.inject.clear()
        _drain(w, erp, job["id"])
        assert erp.statuses(job["id"]) == ["confirmed"] * 3 and sim.received == 3
        w.close()
    finally:
        sim.stop()


def test_exception_after_sending_reports_unknown_and_continues(tmp_path, sim):
    """Galat apa pun sesudah payload mulai dikirim → label TIDAK PASTI (sumber connector_error), tidak dikirim ulang,
    label berikut lanjut."""
    job = make_job(3)
    erp = FakeErp([job])

    def on_sent(_job, iid):
        if iid == job["items"][1]["item_id"]:
            raise RuntimeError("galat tak terduga sesudah kirim")

    w = _worker(tmp_path, sim, erp, hooks={"on_sent": on_sent})
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed", "unknown", "confirmed"]
    assert sim.received == 3
    ev = _ev(job, 1)
    assert ev["source"] == "connector_error" and "TIDAK dicetak ulang" in ev["detail"]
    w.close()


def test_runtime_orphan_sending_item_reported_unknown_not_resent(tmp_path, sim):
    """Item SENDING/SENT tanpa hasil saat berjalan (bukan hanya saat start proses) → tidak pasti, tidak dikirim."""
    job = make_job(3)
    erp = FakeErp([job])
    w = _worker(tmp_path, sim, erp)
    assert w.step() == "claimed"
    att, iid = job["lease"]["attempt_id"], job["items"][0]["item_id"]
    w.ledger.transition(job["id"], iid, att, L.INTENT)
    erp.start(job["id"], att, [iid], 1)
    w.ledger.transition(job["id"], iid, att, L.STARTED)
    w.ledger.transition(job["id"], iid, att, L.SENDING)        # tertinggal oleh galat di tengah kirim
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["unknown", "confirmed", "confirmed"]
    assert sim.received == 2
    ev = _ev(job, 0)
    assert ev["source"] == "connector_recovery" and "saat berjalan" in ev["detail"]
    w.close()


# ── P2 / K-C: 403 pada hasil ────────────────────────────────────────────────────────────────────────────────────
def test_results_403_keeps_outcome_and_resends_later(tmp_path, sim):
    """Perangkat dinonaktifkan saat label 1 dicetak: hasil label 1 DISIMPAN (bukan dibuang), tidak ada label baru
    dimulai; sesudah diaktifkan lagi hasil dikirim ulang dengan result_event_id yang sama, sisa job dicetak."""
    job = make_job(3)
    erp = FakeErp([job])

    def on_sent(_job, iid):
        if iid == job["items"][0]["item_id"]:
            erp.disabled = True

    w = _worker(tmp_path, sim, erp, hooks={"on_sent": on_sent})
    _steps(w, 8)
    assert sim.received == 1
    pend = w.ledger.pending_results()
    assert len(pend) == 1 and pend[0]["print_status"] == "confirmed"
    rid = pend[0]["result_event_id"]
    assert w.erp_blocked and job["items"][0]["status"] == "started" and job["items"][0]["results"] == []
    erp.disabled = False
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 3 and sim.received == 3
    assert [x["result_event_id"] for x in job["items"][0]["results"]] == [rid]
    assert not w.erp_blocked
    w.close()


# ── K8: hasil dipecah ≤ 200; 4xx satu job tidak menghentikan job lain ───────────────────────────────────────────
def test_results_sent_in_chunks_of_200(tmp_path, sim):
    job = make_job(250)
    erp = FakeErp([job])
    w = _worker(tmp_path, sim, erp)
    view = erp.claim(1)["jobs"][0]
    att = view["lease"]["attempt_id"]
    w.ledger.upsert_job(view)
    erp.start(job["id"], att, [i["item_id"] for i in job["items"]], 1)
    for it in job["items"]:
        w.ledger.transition(job["id"], it["item_id"], att, L.STARTED)
        w.ledger.record_outcome(job["id"], it["item_id"], att, "confirmed", "confirmed", {"source": "uji"})
    assert w.report_pending() == 250
    assert erp.results_batches == [200, 50]
    assert erp.statuses(job["id"]) == ["confirmed"] * 250
    w.close()


def test_results_4xx_on_one_job_does_not_stop_other_jobs(tmp_path, sim):
    a, b = make_job(2), make_job(2)
    erp = FakeErp([a, b], lease_seconds=2)
    erp.results_fail_jobs[a["id"]] = ErpError(422, "HTTP_422", "skema hasil ditolak")
    w = _worker(tmp_path, sim, erp)
    out = []
    end = time.monotonic() + 15
    while time.monotonic() < end and not _final(erp, b["id"]):
        out += _steps(w, 1, sleep=0.1)
    assert not [x for x in out if x.startswith("EXC")]          # step() tidak pernah melempar karena hasil 4xx
    assert erp.statuses(b["id"]) == ["confirmed"] * 2
    assert erp.statuses(a["id"]) == ["started"] * 2
    assert len([r for r in w.ledger.pending_results() if r["job_id"] == a["id"]]) == 2   # tetap disimpan
    assert sim.received == 4
    del erp.results_fail_jobs[a["id"]]
    w._results_retry.clear()                                     # lewati jeda 30 dtk
    w.report_pending()
    assert erp.statuses(a["id"]) == ["confirmed"] * 2
    w.close()


# ── P4: lease diperpanjang dari dalam penantian panjang ─────────────────────────────────────────────────────────
def test_lease_renewed_during_long_pause(tmp_path, sim):
    """Kertas habis 5 dtk > lease 3 dtk: lease diperpanjang dari dalam penantian label, tidak pernah habis selama
    label `started` (tidak ada "klaim habis saat mencetak" palsu)."""
    sim.set_fault(paper_out_after=1)
    job = make_job(2)
    erp = FakeErp([job], lease_seconds=3, policies={"renew_before_s": 2, "pause_wait_s": 20})
    w = _worker(tmp_path, sim, erp)
    expired, stop = [], threading.Event()

    def watch():
        while not stop.is_set():
            ls = job.get("lease")
            started = any(i["status"] == "started" for i in job["items"])
            if ls and started and ls["expires"] < datetime.now(timezone.utc):
                expired.append(time.monotonic())
            time.sleep(0.05)

    def operator():
        while not stop.is_set() and not sim.paper_out:
            time.sleep(0.05)
        time.sleep(5.0)
        sim.reload_paper()

    for f in (watch, operator):
        threading.Thread(target=f, daemon=True).start()
    try:
        _drain(w, erp, job["id"], max_steps=40)
    finally:
        stop.set()
    assert erp.statuses(job["id"]) == ["confirmed"] * 2 and sim.received == 2
    assert not expired and erp.renew_after_expiry == []
    assert erp.calls.count("renew") >= 2
    assert any(b["printer"]["state"] == "paper_out" for b in erp.telemetry_log)
    w.close()


# ── P10: tidak mengklaim bila printer tidak siap; lepas klaim sesudah N dtk ──────────────────────────────────────
def test_printer_not_ready_no_claim_then_release_and_reactivate(tmp_path, sim):
    sim.set_fault(head_open=True)
    job = make_job(2)
    erp = FakeErp([job], lease_seconds=6, policies={"not_ready_release_s": 0.4, "renew_before_s": 5.8})
    w = _worker(tmp_path, sim, erp)
    _steps(w, 3)
    assert "claim" not in erp.calls and job["lease"] is None
    sim.set_fault(head_open=False)
    assert w.step() == "claimed"
    att = job["lease"]["attempt_id"]
    sim.set_fault(head_open=True)                     # kepala dibuka sesudah klaim, sebelum label pertama
    out = []
    end = time.monotonic() + 5
    while time.monotonic() < end and "released" not in out:
        out += _steps(w, 1, sleep=0.1)
    assert "released" in out and w.ledger.job_state(job["id"], att) == "released"
    assert erp.statuses(job["id"]) == ["pending", "pending"] and "start" not in erp.calls
    renews = erp.calls.count("renew")
    _steps(w, 4, sleep=0.1)
    assert erp.calls.count("renew") == renews         # klaim yang dilepas tidak diperpanjang
    sim.set_fault(head_open=False)
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] * 2 and sim.received == 2
    w.close()


# ── P5 / K-D: instance lain ─────────────────────────────────────────────────────────────────────────────────────
def test_instance_blocked_idles(tmp_path, sim, caplog):
    caplog.set_level(logging.WARNING)
    job = make_job(1)
    poll = 0.1
    erp = FakeErp([job], policies={"poll_interval_s": poll})
    erp.instance_blocked = True
    w = _worker(tmp_path, sim, erp)
    t = _run(w)
    time.sleep(1.0)
    w.stop()
    t.join(10)
    assert sim.received == 0 and "start" not in erp.calls
    assert 1 <= erp.calls.count("claim") <= 1.0 / poll + 3
    assert sum("Instance lain memakai key printer ini" in r.getMessage() for r in caplog.records) == 1
    w.stop_event.clear()
    assert w.step() == "instance_blocked"
    w.close()


# ── K1: berhenti rapi ───────────────────────────────────────────────────────────────────────────────────────────
def test_stop_lets_inflight_label_finish(tmp_path):
    sim = SimPrinter(print_delay_s=1.2).start()
    try:
        job = make_job(3)
        erp = FakeErp([job], policies={"outcome_timeout_s": 6})
        w = _worker(tmp_path, sim, erp)
        t = _run(w)
        assert _wait(lambda: sim.received == 1)
        w.stop()
        t.join(15)
        assert not t.is_alive()
        # label yang sedang berjalan selesai dan dicatat terkonfirmasi, bukan "tidak pasti"
        assert erp.statuses(job["id"]) == ["confirmed", "pending", "pending"]
        assert sim.received == 1
        w.close()
    finally:
        sim.stop()


# ── K4: printer tidak pernah terlihat sibuk ─────────────────────────────────────────────────────────────────────
def test_never_busy_text_label_is_unknown_rfid_with_readback_confirmed(tmp_path):
    sim = SimPrinter(print_delay_s=0.05, faults={"never_busy": True}).start()
    try:
        tjob, rjob = make_job(1, kind="text_reprint"), make_job(1)
        erp = FakeErp([tjob, rjob])
        w = _worker(tmp_path, sim, erp)
        _drain(w, erp, [tjob["id"], rjob["id"]])
        assert erp.statuses(tjob["id"]) == ["unknown"]
        assert "tidak pernah terlihat sibuk" in _ev(tjob, 0)["detail"]
        assert erp.statuses(rjob["id"]) == ["confirmed"]          # balasan ^HV label ini = bukti diproses
        w.close()
    finally:
        sim.stop()


# ── K3: balasan basi ────────────────────────────────────────────────────────────────────────────────────────────
def test_stale_readback_is_flagged_and_never_fails_next_label(tmp_path, sim):
    """Balasan ^HV label 1 & 2 datang terlambat di koneksi label berikutnya. Dulu: label berikut 'gagal' (EPC lain).
    Sekarang: balasan basi dikenali (EPC label sebelumnya), ditandai di bukti; label 3 tetap terkonfirmasi."""
    sim.set_fault(late_readback={1, 2})
    job = make_job(3)
    erp = FakeErp([job])
    w = _worker(tmp_path, sim, erp)
    _drain(w, erp, job["id"])
    e1, e2 = job["items"][0]["epc"], job["items"][1]["epc"]
    assert erp.statuses(job["id"]) == ["unknown", "unknown", "confirmed"]
    ev2, ev3 = _ev(job, 1), _ev(job, 2)
    assert ev2["stale_replies"] == [e1] and "basi" in ev2["detail"]
    assert job["items"][1]["results"][-1]["encode_status"] == "unknown"     # bukan "failed"
    assert ev3["stale_replies"] == [e2] and ev3["readback_epc"] == job["items"][2]["epc"]
    assert "diabaikan" in ev3["detail"] and e2[-8:] in ev3["detail"]          # terlihat juga di ERP (detail)
    w.close()


# ── B2: CLI probe ───────────────────────────────────────────────────────────────────────────────────────────────
def test_probe_cli_raw_reply_and_chip_write_guard(tmp_path, sim, capsys):
    base = ["probe", "--host", "127.0.0.1", "--port", str(sim.port)]
    assert main(base + ["--perintah", "~HS", "--tunggu", "0.6"]) == 0
    out = capsys.readouterr().out
    assert "repr: b'\\x02030," in out and "heksa:" in out and "0000  02 30 33 30" in out and "status ready" in out
    z = tmp_path / "rfid.zpl"
    z.write_text(zpl_for("E2" + "AB" * 11, 1), encoding="utf-8")
    assert main(base + ["--berkas", str(z)]) == 2
    assert "DITOLAK" in capsys.readouterr().err and sim.received == 0
    assert main(base + ["--berkas", str(z), "--izinkan-tulis-chip", "--tunggu", "1.5"]) == 0
    out = capsys.readouterr().out
    assert sim.received == 1 and "EPC[E2ABABABABABABABABABABAB]" in out
    sim.set_fault(status_mute=True)
    assert main(base + ["--perintah", "~HS", "--tunggu", "0.5"]) == 0
    assert "TIDAK ADA" in capsys.readouterr().out


def test_probe_refuses_while_connector_holds_printer(tmp_path, sim, capsys):
    cfgp = tmp_path / "config.json"
    cfgp.write_text(json.dumps({"erp_url": "http://localhost:8001", "data_dir": str(tmp_path / "data"), "printers": [
        {"name": "P1", "host": "127.0.0.1", "port": sim.port, "device_key": "dk_x"}]}), encoding="utf-8")
    lk = SingleInstanceLock(str(tmp_path / "data" / "P1" / "connector.lock"))
    lk.acquire()
    try:
        assert main(["probe", "--config", str(cfgp), "--perintah", "~HI"]) == 2
        assert "connector sedang berjalan" in capsys.readouterr().err
    finally:
        lk.release()
    assert main(["probe", "--config", str(cfgp), "--perintah", "~HI", "--tunggu", "0.5"]) == 0
    assert "CP30-SIM" in capsys.readouterr().out


# ── K12 / K13: konfigurasi ──────────────────────────────────────────────────────────────────────────────────────
def test_config_http_only_for_lab_and_bad_printer_does_not_stop_others(monkeypatch):
    base = {"printers": [{"name": "A", "host": "10.0.0.5", "device_key": "dk_a"}]}
    for url in ("http://localhost:8001", "http://127.0.0.1:8001/api", "http://192.168.50.1:8001", "http://10.1.2.3",
                "http://172.16.0.9", "https://erp.contoh.id"):
        assert from_dict({**base, "erp_url": url}).erp_url.endswith("/api"), url
    for url in ("http://erp.contoh.id", "http://8.8.8.8/api", "http://172.32.0.1", "ftp://x", ""):
        with pytest.raises(ConfigError):
            from_dict({**base, "erp_url": url})
    monkeypatch.delenv("KN_KOSONG_UJI", raising=False)
    cfg = from_dict({"erp_url": "https://erp.contoh.id", "printers": [
        {"name": "A", "host": "10.0.0.5", "device_key_env": "KN_KOSONG_UJI"},
        {"name": "B", "host": "10.0.0.6", "device_key": "dk_b", "status_mode": "none", "settle_s": 3},
        {"name": "C", "host": "10.0.0.7", "device_key": "dk_c", "status_mode": "zebra"},
        {"name": "b", "host": "10.0.0.8", "device_key": "dk_b2"}]})
    assert [p.name for p in cfg.printers] == ["B"]
    assert cfg.printers[0].status_mode == "none" and cfg.printers[0].settle_s == 3
    assert len(cfg.printer_errors) == 3 and "KN_KOSONG_UJI" in cfg.printer_errors[0]
    only_a = {"erp_url": "https://x.id", "printers": [{"name": "A", "host": "h", "device_key_env": "KN_KOSONG_UJI"}]}
    with pytest.raises(ConfigError):
        from_dict(only_a)
    # `ledger`/`probe` tidak butuh key: jendela PowerShell tanpa variabel key tetap bisa membaca ledger
    assert from_dict(only_a, need_keys=False).printers[0].device_key == ""


class _ErpHandler(BaseHTTPRequestHandler):
    mode = "ok"
    seen: list = []

    def _send(self, code, body, ctype="application/json", headers=None):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _handle(self, method):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else None
        type(self).seen.append((method, self.path, body))
        if self.mode == "redirect":
            return self._send(308, "", "text/plain", {"Location": "https://erp.contoh.id" + self.path})
        if self.mode == "html":
            return self._send(200, "<html>portal</html>", "text/html")
        if self.path.endswith("/printer-agent/config"):
            return self._send(200, json.dumps({"device_code": "PRN-UJI", "warehouse_id": "wh_uji",
                                               "capabilities": ["rfid"],
                                               "printer_profile": {"dpi": 203, "label_height_mm": 22.0}}))
        return self._send(200, json.dumps({"ok": True}))

    def do_GET(self):  # noqa: N802
        self._handle("GET")

    def do_POST(self):  # noqa: N802
        self._handle("POST")

    def log_message(self, *_a):
        pass


@pytest.fixture
def http_erp():
    _ErpHandler.seen = []
    _ErpHandler.mode = "ok"
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _ErpHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()


def _cfg_file(tmp_path, sim, port):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"erp_url": f"http://127.0.0.1:{port}", "data_dir": str(tmp_path / "data"), "printers": [
        {"name": "P1", "host": "127.0.0.1", "port": sim.port, "device_key": "dk_x"}]}), encoding="utf-8")
    return str(p)


def test_check_posts_telemetry_and_shows_redirect(tmp_path, sim, http_erp, capsys):
    cfg = _cfg_file(tmp_path, sim, http_erp.server_address[1])
    assert main(["check", "--config", cfg]) == 0
    out = capsys.readouterr().out
    assert "ERP ok" in out and "telemetri (POST) ok" in out and "printer: ready" in out
    posts = [b for m, p, b in _ErpHandler.seen if m == "POST" and p.endswith("/printer-agent/telemetry")]
    assert len(posts) == 1 and posts[0]["connector"]["mode"] == "check" and posts[0]["printer"]["status_mode"] == "hs"
    _ErpHandler.mode = "redirect"
    assert main(["check", "--config", cfg]) == 1
    assert "mengalihkan" in capsys.readouterr().out


def test_check_skips_printer_while_connector_runs(tmp_path, sim, http_erp, capsys):
    cfg = _cfg_file(tmp_path, sim, http_erp.server_address[1])
    lk = SingleInstanceLock(str(tmp_path / "data" / "P1" / "connector.lock"))
    lk.acquire()
    try:
        before = sim.connections
        assert main(["check", "--config", cfg]) == 0
        assert "connector sedang berjalan" in capsys.readouterr().out and sim.connections == before
    finally:
        lk.release()


def test_erp_non_json_2xx_is_unavailable(http_erp):
    _ErpHandler.mode = "html"
    c = ErpClient(f"http://127.0.0.1:{http_erp.server_address[1]}/api", "dk_x", "conn_uji")
    with pytest.raises(ErpUnavailable, match="bukan JSON"):
        c.claim(1)
    _ErpHandler.mode = "redirect"
    with pytest.raises(ErpError) as ei:
        c.claim(1)
    assert ei.value.status == 308 and ei.value.code == "REDIRECT"


# ── Putaran ulasan independen 18 Des (review-kesiapan-alat.md): I1, I3, M1, M3, M5, M12, M17 ─────────────────────
@pytest.mark.parametrize("mode", ["hs", "none"])
def test_i1_rve_only_never_confirms_chip(tmp_path, mode):
    """Profil hanya ^RVE: `_+,n_` tidak membawa EPC (balasan basi label lain tidak bisa dibedakan) → chip TIDAK pernah
    terkonfirmasi; `_-,n_` hanya menurunkan ke gagal."""
    sim = SimPrinter(print_delay_s=0.05, faults={"encode_fail": {2}, "status_mute": mode == "none"}).start()
    try:
        job = make_job(3, readback=False, rve=True)
        erp = FakeErp([job], expected={"readback": False, "encode_result": True, "confirm_without_readback": False})
        w = _worker(tmp_path, sim, erp, status_mode=mode, settle_s=1.0)
        _drain(w, erp, job["id"])
        assert erp.statuses(job["id"]) == ["unknown", "failed", "unknown"]
        assert "^RVE tidak membawa EPC" in _ev(job, 0)["detail"]
        assert job["items"][0]["results"][-1]["encode_status"] == "unknown"
        w.close()
    finally:
        sim.stop()


def test_i1_hv_plus_rve_confirms_only_through_matching_hv(tmp_path, sim):
    sim.set_fault(encode_fail={2})
    job = make_job(2, rve=True)
    erp = FakeErp([job], expected={"readback": True, "encode_result": True, "confirm_without_readback": False})
    w = _worker(tmp_path, sim, erp)
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed", "failed"]
    assert "^RVE melaporkan gagal" in _ev(job, 1)["detail"]
    w.close()


def test_m5_assume_written_ignored_for_rfid_in_hs_mode(tmp_path):
    """E3 dulu: encode_report none + "anggap tertulis" → ketiganya confirmed termasuk VOID. Sekarang: tidak pasti."""
    sim = SimPrinter(print_delay_s=0.05, faults={"encode_fail": {2}}).start()
    try:
        job = make_job(2, readback=False)
        erp = FakeErp([job], expected={"readback": False, "encode_result": False, "confirm_without_readback": True})
        w = _worker(tmp_path, sim, erp)
        _drain(w, erp, job["id"])
        assert erp.statuses(job["id"]) == ["unknown", "unknown"]
        assert job["items"][0]["results"][-1]["print_status"] == "confirmed"     # cetak tetap dinilai dari ~HS
        assert "anggap tertulis' diabaikan" in _ev(job, 1)["detail"]
        w.close()
    finally:
        sim.stop()


def test_i3_none_mode_breaker_halts_until_restart(tmp_path):
    """Mode none, printer diam total (kertas habis / jeda): sesudah 2 label RFID tanpa balasan apa pun pengiriman
    berhenti — tidak ada format menumpuk di buffer printer; alasan tampil di telemetri; restart = lanjut."""
    sim = SimPrinter(print_delay_s=0.05, faults={"status_mute": True, "readback_mute": True}).start()
    try:
        job = make_job(4)
        erp = FakeErp([job])
        w = _worker(tmp_path, sim, erp, status_mode="none", settle_s=0.5)
        out = _steps(w, 8)
        assert out[:3] == ["claimed", "printed", "printed"] and out[3:] == ["halted"] * 5
        assert sim.received == 2 and erp.calls.count("start") == 2
        assert erp.statuses(job["id"]) == ["unknown", "unknown", "pending", "pending"]
        assert w.ledger.job_state(job["id"], job["items"][0]["attempt_id"]) == "released"
        last = erp.telemetry_log[-1]
        assert last["connector"]["halted"] and "tanpa balasan" in last["connector"]["last_error"]
        assert "tanpa balasan" in last["printer"]["detail"]
        w.close()
        sim.set_fault(readback_mute=False)       # operator memeriksa printer, lalu restart connector
        w2 = _worker(tmp_path, sim, erp, status_mode="none", settle_s=1.5)
        _drain(w2, erp, job["id"])
        assert erp.statuses(job["id"]) == ["unknown", "unknown", "confirmed", "confirmed"] and sim.received == 4
        w2.close()
    finally:
        sim.stop()


def test_m1_blocked_instance_never_touches_printer_then_resumes(tmp_path, sim):
    job = make_job(1)
    erp = FakeErp([job])
    erp.instance_blocked = True
    w = _worker(tmp_path, sim, erp)
    assert w.step() == "instance_blocked" and w.instance_blocked
    conns = sim.connections
    time.sleep(0.4)                                   # interval telemetri uji (0,3 dtk) terlewati
    assert _steps(w, 5, sleep=0.1) == ["instance_blocked"] * 5
    assert sim.connections == conns                    # tidak ada probe ~HS/~HQES ke printer instance lain
    erp.instance_blocked = False
    _drain(w, erp, job["id"])
    assert erp.statuses(job["id"]) == ["confirmed"] and not w.instance_blocked
    w.close()


def _started_not_sent(w, erp, job):
    """Item 1: start diterima ERP, ledger STARTED (belum SENDING), lease lokal sempat habis."""
    att, iid = job["lease"]["attempt_id"], job["items"][0]["item_id"]
    w.ledger.transition(job["id"], iid, att, L.INTENT)
    erp.start(job["id"], att, [iid], 1)
    w.ledger.transition(job["id"], iid, att, L.STARTED)
    w.ledger.set_lease(job["id"], att, "2020-01-01T00:00:00+00:00")
    return att, iid


def test_m3_attempt_check_flag_blocks_started_item_until_check_succeeds(tmp_path, sim):
    """ERP putus > lease, operator memutus item STARTED (belum terkirim). Renew berhasil tetapi GET status attempt
    gagal: tanda `needs_check` (durable) menahan semua label sampai status attempt diterapkan — label itu tidak
    pernah dicetak."""
    job = make_job(2)
    erp = FakeErp([job])
    w = _worker(tmp_path, sim, erp)
    assert w.step() == "claimed"
    att, iid = _started_not_sent(w, erp, job)
    erp.resolve(job["id"], iid, "failed")
    erp.inject_once["attempt"] = ErpUnavailable("timeout baca status attempt")
    assert w.step() == "lease_wait"
    assert w.ledger.active_job()["needs_check"] == 1 and sim.received == 0
    _drain(w, erp, job["id"])
    assert sim.received == 1 and job["items"][0]["epc"] not in sim.printed_epcs()
    assert w.ledger.item(job["id"], iid, att)["state"] == L.SKIPPED
    assert erp.statuses(job["id"]) == ["failed", "confirmed"]
    w.close()


def test_m17_started_not_sent_item_reported_never_sent_when_job_stops(tmp_path, sim):
    job = make_job(2)
    erp = FakeErp([job])
    w = _worker(tmp_path, sim, erp)
    assert w.step() == "claimed"
    _started_not_sent(w, erp, job)
    erp.inject_once["renew"] = ErpError(409, "JOB_CLOSED", "Job sudah ditutup")
    assert w.step() == "lease_lost"
    r = job["items"][0]["results"][-1]
    assert (r["print_status"], r["encode_status"]) == ("failed", "failed")
    assert r["evidence"]["error_code"] == "never_sent" and "TIDAK dikirim" in r["evidence"]["detail"]
    assert erp.statuses(job["id"]) == ["failed", "pending"] and sim.received == 0
    assert not w.ledger.pending_results()
    w.close()


def test_m12_probe_refuses_chip_lock_and_power_commands_and_host_checks_lock(tmp_path, sim, capsys):
    base = ["probe", "--host", "127.0.0.1", "--port", str(sim.port)]
    for cmd in ("^XA^RZ1234ABCD^XZ", "^XA^RL,L,E^XZ", "^XA^RB96,8,3,3,24,20,38^XZ", "^XA^rw25,25^XZ"):
        assert main(base + ["--perintah", cmd]) == 2, cmd
        assert "DITOLAK" in capsys.readouterr().err
    assert sim.received == 0
    cfgp = tmp_path / "config.json"
    cfgp.write_text(json.dumps({"erp_url": "http://localhost:8001", "data_dir": str(tmp_path / "data"), "printers": [
        {"name": "P1", "host": "127.0.0.1", "port": sim.port, "device_key": "dk_x"}]}), encoding="utf-8")
    lk = SingleInstanceLock(str(tmp_path / "data" / "P1" / "connector.lock"))
    lk.acquire()
    try:
        assert main(["probe", "--config", str(cfgp), "--host", "127.0.0.1", "--perintah", "~HS"]) == 2
        assert "connector sedang berjalan" in capsys.readouterr().err
    finally:
        lk.release()
    no_cfg = ["probe", "--config", str(tmp_path / "tidak-ada.json")] + base[1:]
    assert main(no_cfg + ["--perintah", "~HS", "--tunggu", "0.4"]) == 0
    cap = capsys.readouterr()
    assert "PERINGATAN" in cap.err and "repr:" in cap.out


def test_check_warns_dpi_and_label_length_like_real_cp30en(tmp_path, http_erp, capsys):
    """CP30EN nyata: ~HI "CP30,V20.00.17,12,…" (300 dpi), ~HS panjang 241 titik ≈ 20,4 mm; profil 203 dpi 22 mm."""
    sim = SimPrinter(print_delay_s=0.05, dpi=300, label_dots=241).start()
    try:
        cfg = _cfg_file(tmp_path, sim, http_erp.server_address[1])
        assert main(["check", "--config", cfg]) == 0
        out = capsys.readouterr().out
        assert "printer 300 dpi (~HI), profil ERP 203 dpi" in out
        assert "241 titik ≈ 20.4 mm, profil 22.0 mm" in out
    finally:
        sim.stop()
