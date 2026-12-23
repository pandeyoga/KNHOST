"""Uji regresi temuan tinjauan PRN-CEPAT P1 (24 Des 2026; asal: scratchpad prn-review/test_zz_review_prn.py, asersi
dibalik sesudah perbaikan).

P1 — dulu lapor hasil B2 berjalan SINKRON di dalam jendela penantian label: ERP lambat → balasan ^HV yang sudah ada di
soket tidak terbaca → mode none: label benar dinilai `unknown` + `no_reply`, pemutus I3 menghentikan connector; mode hs:
batas `outcome_timeout_s` habis → cetak `unknown` walau ^HV cocok. Sekarang lapor hasil hanya di antara label, jadi ERP
lambat (di sini ERP tiruan di dalam proses, tanpa batas waktu HTTP: paling buruk) hanya menunda label berikutnya —
tidak pernah mengubah penilaian label. Untuk N=10 maupun N=1 hasilnya harus sama: semua terkonfirmasi, tidak dihentikan.
"""
import json
import time

import pytest

from fake_erp import FakeErp, make_job
from kn_printer_connector.config import ConnectorConfig, PrinterConfig
from kn_printer_connector.worker import PrinterWorker
from profil_uji import kw
from zpl_printer_sim import SimPrinter


class SlowResultsErp(FakeErp):
    def __init__(self, *a, results_delay=0.0, **k):
        super().__init__(*a, **k)
        self.results_delay = results_delay

    def results(self, job_id, attempt_id, results):
        if self.results_delay:
            time.sleep(self.results_delay)
        return super().results(job_id, attempt_id, results)


def _worker(tmp_path, sim, erp, cc=None, pc=None):
    ckw, pkw = kw("cepat")
    ckw.update(cc or {})
    pkw.update(pc or {})
    p = PrinterConfig(name="P1", host="127.0.0.1", port=sim.port, device_key="dk_test", connect_timeout_s=1,
                      io_timeout_s=1, **pkw)
    c = ConnectorConfig(erp_url="http://fake/api", data_dir=str(tmp_path), printers=[p], **ckw)
    return PrinterWorker(p, c, erp=erp)


def _steps(w, n):
    out = []
    for _ in range(n):
        try:
            out.append(w.step())
        except Exception as e:  # noqa: BLE001
            out.append(f"EXC {type(e).__name__}")
    return out


def _local(w, job):
    att = job["items"][0]["attempt_id"]
    return [(r["print_status"], r["encode_status"]) for r in w.ledger.items(job["id"], att)]


@pytest.mark.parametrize("report_every_labels", [10, 1])
def test_p1_mode_none_erp_lambat_label_tetap_terkonfirmasi_tanpa_pemutus(tmp_path, report_every_labels):
    sim = SimPrinter(print_delay_s=0.6).start()
    try:
        job = make_job(6)
        erp = SlowResultsErp([job], results_delay=1.3)                    # > sisa jendela settle_s 1,0 dtk
        w = _worker(tmp_path, sim, erp, cc={"report_every_s": 0.2, "report_every_labels": report_every_labels},
                    pc={"status_mode": "none", "settle_s": 1.0})
        out = _steps(w, 8)
        print(f"\n[P1 none N={report_every_labels}] langkah={out} ledger={_local(w, job)}")
        assert not w.halted and "halted" not in out
        assert _local(w, job) == [("confirmed", "confirmed")] * 6
        assert set(sim.printed_epcs()) == {i["epc"] for i in job["items"]} and sim.received == 6
        w.close()
    finally:
        sim.stop()


@pytest.mark.parametrize("report_every_labels", [10, 1])
def test_p1_mode_hs_erp_lambat_label_tidak_jadi_tidak_pasti(tmp_path, report_every_labels):
    sim = SimPrinter(print_delay_s=0.6).start()
    try:
        job = make_job(4)
        erp = SlowResultsErp([job], results_delay=3.0)                    # > outcome_timeout_s 2,5 dtk (FakeErp)
        w = _worker(tmp_path, sim, erp, cc={"report_every_s": 0.2, "report_every_labels": report_every_labels})
        out = _steps(w, 6)
        rows = w.ledger.items(job["id"], job["items"][0]["attempt_id"])
        unk = [json.loads(r["evidence_json"] or "{}").get("detail") for r in rows if r["print_status"] == "unknown"]
        print(f"\n[P1 hs N={report_every_labels}] langkah={out} ledger={_local(w, job)} unknown={unk}")
        assert not unk
        assert _local(w, job) == [("confirmed", "confirmed")] * 4
        w.close()
    finally:
        sim.stop()
