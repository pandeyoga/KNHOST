"""Pengurai balasan ZPL + ledger (pemulihan crash, idempotensi id hasil)."""
import os

from kn_printer_connector import ledger as L
from kn_printer_connector import zpl_status as zs
from kn_printer_connector.printer import classify

HS_IDLE = "\x02030,0,0,0176,000,0,0,0,000,0,0,0\x03\r\n\x02000,0,0,0,0,2,6,0,00000000,1,000\x03\r\n\x021234,0\x03\r\n"
HS_PAPER = "\x02030,1,1,0176,001,0,0,0,000,0,0,0\x03\r\n\x02000,0,0,0,0,2,6,0,00000000,1,000\x03\r\n\x021234,0\x03\r\n"
HS_BUSY = "\x02030,0,0,0176,002,0,0,0,000,0,0,0\x03\r\n\x02000,0,0,0,0,2,6,0,00000001,1,000\x03\r\n\x021234,0\x03\r\n"
HQES = "\x02\r\n  PRINTER STATUS\r\n    ERRORS:         1 00000000 00000005\r\n    WARNINGS:       0 00000000 00000000\r\n\x03"


def test_parse_hs_states():
    idle = zs.parse_hs(HS_IDLE)
    assert idle and idle.idle and not idle.blocking_reason
    paper = zs.parse_hs(HS_PAPER)
    assert paper.paper_out and paper.paused and paper.formats_in_buffer == 1 and paper.blocking_reason == "paper_out"
    busy = zs.parse_hs(HS_BUSY)
    assert not busy.idle and busy.labels_remaining == 1 and busy.formats_in_buffer == 2
    assert classify(idle, None) == "ready" and classify(busy, None) == "printing" and classify(paper, None) == "paper_out"
    assert zs.parse_hs("sampah") is None and classify(None, None) == "unknown"


def test_parse_hqes_rv_hv():
    q = zs.parse_hqes(HQES)
    assert q["error"] and set(q["errors"]) == {"media_out", "head_open"}
    assert zs.parse_rv("_+,1__-,3_") == [{"ok": True, "tries": 1}, {"ok": False, "tries": 3}]
    assert zs.parse_hv("EPC[e2001234]\r\nEPC[]\r\n") == ["E2001234", ""]


def test_ledger_crash_recovery_marks_unknown_never_resend(tmp_path):
    led = L.Ledger(os.path.join(tmp_path, "l.sqlite3"))
    job = {"id": "rpj_1", "kind": "rfid_tag", "revision": 1, "lease": {"attempt_id": "patt_1", "expires_at": "x"},
           "items": [{"item_id": f"i{n}", "epc": f"E2{n:022d}", "zpl": "^XA^XZ", "printable": True} for n in range(4)]}
    led.upsert_job(job)
    led.upsert_job(job)  # idempoten
    assert len(led.items("rpj_1", "patt_1")) == 4
    led.transition("rpj_1", "i0", "patt_1", L.STARTED)
    led.transition("rpj_1", "i1", "patt_1", L.SENDING)
    led.transition("rpj_1", "i2", "patt_1", L.SENT)
    rid = led.record_outcome("rpj_1", "i3", "patt_1", "confirmed", "confirmed", {"source": "x"})
    rec = led.recover_after_crash()
    assert {r["item_id"] for r in rec} == {"i1", "i2"}
    items = {i["item_id"]: i for i in led.items("rpj_1", "patt_1")}
    assert items["i0"]["state"] == L.STARTED            # belum menyentuh printer → aman dilanjutkan
    assert items["i1"]["state"] == L.OUTCOME and items["i1"]["print_status"] == "unknown"
    assert items["i2"]["state"] == L.OUTCOME and items["i2"]["encode_status"] == "unknown"
    assert items["i3"]["result_event_id"] == rid
    assert len(led.pending_results()) == 3
    # transisi berprasyarat menolak status yang tidak cocok
    assert not led.transition("rpj_1", "i1", "patt_1", L.SENDING, from_states=[L.STARTED])
    iid = led.instance_id()
    assert iid == led.instance_id()
    led.close()


# ── Balasan NYATA CP30EN (firmware V20.00.17, 300 dpi) — uji alat pemilik 18 Des 2026 ──
CP30_HI = "\x02CP30,V20.00.17,12,63552KB\x03\r\n"
CP30_HS = ("\x02412,0,0,0241,000,0,0,0,000,0,0,0\x03\r\n\x02001,0,0,0,1,2,6,0,00000000,1,000\x03\r\n"
           "\x020000,0\x03\r\n")
CP30_HQES = ("\x02\r\n  PRINTER STATUS\r\n    ERRORS:         0 00000000 00000000\r\n"
             "    WARNINGS:       0 00000000 00000000\r\n\x03\r\n")


def test_parse_real_cp30en_replies():
    from kn_printer_connector.__main__ import hi_dpi
    for text in (CP30_HS, CP30_HS.replace("\r\n", "")):          # dengan / tanpa CRLF antarbingkai
        hs = zs.parse_hs(text)
        assert hs and hs.idle and not hs.blocking_reason and hs.label_length == 241
        assert (hs.formats_in_buffer, hs.labels_remaining, hs.head_up, hs.ribbon_out, hs.paper_out, hs.paused) == \
            (0, 0, False, False, False, False)
    for text in (CP30_HQES, "\x02PRINTER STATUS ERRORS: 0 00000000 00000000 WARNINGS: 0 00000000 00000000\x03"):
        q = zs.parse_hqes(text)
        assert q and not q["error"] and q["error_flags"] == 0 and q["errors"] == []
    assert classify(zs.parse_hs(CP30_HS), zs.parse_hqes(CP30_HQES)) == "ready"
    assert zs.parse_hi(CP30_HI) == "CP30,V20.00.17,12,63552KB"
    assert hi_dpi(zs.parse_hi(CP30_HI)) == 300                  # kolom ke-3 = titik/mm (12 = 300 dpi)


def test_ledger_old_schema_gets_needs_check_column(tmp_path):
    import sqlite3
    path = os.path.join(tmp_path, "lama.sqlite3")
    db = sqlite3.connect(path)
    db.executescript(L.SCHEMA)                                  # skema ledger 0.1.x (tanpa needs_check)
    db.execute("INSERT INTO jobs(job_id,attempt_id,state) VALUES('rpj_1','patt_1','active')")
    db.commit()
    db.close()
    led = L.Ledger(path)
    assert led.active_job()["needs_check"] == 0
    led.set_needs_check("rpj_1", "patt_1", True)
    assert led.active_job()["needs_check"] == 1
    led.close()
