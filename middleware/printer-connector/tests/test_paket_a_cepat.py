"""Paket A (20 Des 2026) — cetak cepat: urutan label = urutan item job (= urutan dokumen di ERP), dan job berikutnya
diklaim SEGERA sesudah job selesai (jeda `poll_interval_s` hanya saat antrean kosong). Pengaman (start barrier, ledger,
lease, ^HV) tidak berubah — uji lain di folder ini tetap berlaku.

Waktu simulasi: printer tiruan `print_delay_s` = 0,30 dtk per label dan poll 1,0 dtk (skala produksi: ±3,6 dtk cetak +
±5,4 dtk diam). Angka per label dicetak ke keluaran uji (`-s`) untuk laporan.
"""
import threading
import time

import pytest

from fake_erp import FakeErp, make_job
from kn_printer_connector import worker as W
from kn_printer_connector.config import ConnectorConfig, PrinterConfig
from kn_printer_connector.worker import PrinterWorker
from profil_uji import AKTIF, kw
from zpl_printer_sim import SimPrinter

PRINT_S, POLL_S = 0.30, 1.0


@pytest.fixture(autouse=True, params=["lama", "cetak"])
def profil(request):
    """0.2.2 — uji lama dijalankan di profil `lama` (bukti perilaku lama, (g)) dan `cetak` (sisi printer cepat, ERP per
    label). Lihat tests/profil_uji.py."""
    AKTIF["nama"] = request.param
    yield request.param
    AKTIF["nama"] = "lama"


class TimedErp(FakeErp):
    """ERP tiruan yang mencatat waktu start & hasil per label — dasar ukuran siklus per label dan jeda diam."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.starts = []    # (monotonic, job_id, item_id)
        self.reports = []   # (monotonic, job_id) — hasil label diterima ERP

    def start(self, job_id, attempt_id, item_ids, revision):
        res = super().start(job_id, attempt_id, item_ids, revision)
        self.starts.append((time.monotonic(), job_id, item_ids[0]))
        return res

    def results(self, job_id, attempt_id, results):
        res = super().results(job_id, attempt_id, results)
        self.reports.append((time.monotonic(), job_id))
        return res


def _worker(tmp_path, sim, erp):
    ckw, pkw = kw()
    pc = PrinterConfig(name="P1", host="127.0.0.1", port=sim.port, device_key="dk_test", connect_timeout_s=1,
                       io_timeout_s=1, **pkw)
    cc = ConnectorConfig(erp_url="http://fake/api", data_dir=str(tmp_path), printers=[pc], **ckw)
    return PrinterWorker(pc, cc, erp=erp)


def _final(erp):
    return all(s not in ("pending", "started") for j in erp.jobs for s in erp.statuses(j))


def _run_until_done(w, erp, timeout=60.0):
    t = threading.Thread(target=w.run_forever, daemon=True)
    t0 = time.monotonic()
    t.start()
    end = t0 + timeout
    while time.monotonic() < end and not (_final(erp) and not w.ledger.pending_results()):
        time.sleep(0.01)
    took = time.monotonic() - t0
    return t, took


def _stop(w, t):
    w.stop()
    t.join(15)
    w.close()


@pytest.fixture
def sim():
    s = SimPrinter(print_delay_s=PRINT_S).start()
    yield s
    s.release_hang()
    s.stop()


def _cycle(erp):
    """→ (siklus per label rata-rata = jarak antar-start berurutan, jeda diam terpanjang = hasil label diterima ERP →
    start label berikutnya). Jeda diam memuat jeda poll bila connector menunggu di antara label/job."""
    ts = [x[0] for x in erp.starts]
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    idle = []
    for t_next in ts[1:]:
        prev = [t for t, _j in erp.reports if t < t_next]
        idle.append(t_next - max(prev))
    return sum(gaps) / len(gaps), max(idle)


def test_job_n_label_dicetak_menurut_urutan_item_job(tmp_path, sim):
    """Satu job berisi 6 label yang urutan itemnya SENGAJA tidak urut nomor roll / id: printer menerima & menulis chip
    persis menurut urutan item job (urutan dokumen dari ERP), satu kali per EPC."""
    job = make_job(6)
    job["items"].reverse()   # R0006 … R0001 — urutan dokumen ≠ urutan nomor roll / id item
    erp = TimedErp([job], policies={"poll_interval_s": POLL_S})
    w = _worker(tmp_path, sim, erp)
    t, _took = _run_until_done(w, erp)
    _stop(w, t)
    want = [i["epc"] for i in job["items"]]
    assert sim.printed_epcs() == want                       # urutan cetak = urutan item job
    assert [x[2] for x in erp.starts] == [i["item_id"] for i in job["items"]]
    assert erp.statuses(job["id"]) == ["confirmed"] * 6 and sim.received == 6
    avg, idle = _cycle(erp)
    print(f"\n[PAKET-A] 1 job × 6 label: siklus per label rata-rata {avg:.2f} dtk, jeda diam terpanjang {idle:.2f} dtk "
          f"(cetak tiruan {PRINT_S:.2f} dtk, poll {POLL_S:.1f} dtk)")
    assert idle < POLL_S * 0.5                              # di dalam job tidak ada jeda poll


@pytest.mark.parametrize("mode", ["sesudah", "sebelum"])
def test_job_berikutnya_diklaim_tanpa_menunggu_poll(tmp_path, sim, monkeypatch, mode):
    """6 job × 1 label (pola skrip opname lama). SESUDAH (0.2.1): job berikutnya diklaim segera sesudah job selesai —
    jarak antar-label ≈ waktu cetak. SEBELUM (0.2.0, `job_done` menunggu poll — disimulasikan): jarak ≈ cetak + poll."""
    if mode == "sebelum":
        monkeypatch.setattr(W, "NO_WAIT", ("printed", "claimed"))
    jobs = [make_job(1) for _ in range(6)]
    erp = TimedErp(jobs, policies={"poll_interval_s": POLL_S})
    w = _worker(tmp_path, sim, erp)
    t, took = _run_until_done(w, erp)
    _stop(w, t)
    assert all(erp.statuses(j["id"]) == ["confirmed"] for j in jobs) and sim.received == 6
    assert [x[1] for x in erp.starts] == [j["id"] for j in jobs]   # FIFO: urutan job dibuat
    avg, idle = _cycle(erp)
    print(f"\n[PAKET-A] 6 job × 1 label ({mode}): siklus per label rata-rata {avg:.2f} dtk, jeda diam terpanjang "
          f"{idle:.2f} dtk, total {took:.2f} dtk (cetak tiruan {PRINT_S:.2f} dtk, poll {POLL_S:.1f} dtk)")
    if mode == "sesudah":
        assert idle < POLL_S * 0.5                          # job berikutnya diklaim tanpa jeda poll
    else:
        assert idle >= POLL_S * 0.9                         # perilaku lama: tiap job selesai menunggu satu poll


def test_antrean_kosong_tetap_berjeda_poll(tmp_path, sim):
    """Sesudah job terakhir selesai, klaim yang tidak memberi job baru = idle → jeda poll (tidak ada loop klaim tanpa
    jeda). Poll 0,2 dtk selama ±1,5 dtk → paling banyak ±1,5/0,2 + 2 klaim."""
    job = make_job(1)
    poll = 0.2
    erp = TimedErp([job], policies={"poll_interval_s": poll})
    w = _worker(tmp_path, sim, erp)
    t, _took = _run_until_done(w, erp)
    at_done = erp.calls.count("claim")
    time.sleep(1.5)
    _stop(w, t)
    after = erp.calls.count("claim") - at_done
    assert 1 <= after <= 1.5 / poll + 2, after
    assert sim.received == 1                                # tidak ada label dikirim dua kali
