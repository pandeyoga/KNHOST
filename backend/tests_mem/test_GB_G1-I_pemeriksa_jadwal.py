"""G1-I putaran 2 butir 2 — `scripts/verify_data_integrity.py` (lapisan Penjadwal) mengenal hasil yang ditulis kode sekarang:
status tugas "sebagian" dan kunci harian menurut tanggal WIB. Data yang memang salah tetap ditandai.
"""
from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

pytestmark = pytest.mark.anyio
ROOT = Path(__file__).resolve().parents[2]


def _run(i, status, **lain):
    return {"id": i, "job_id": "budget_alert", "job_label": "Peringatan Anggaran", "status": status, "created": 0,
            "scanned": 1, "wa_queued": 0, "duration_ms": 5, "started_at": "2026-12-01T01:00:00+00:00",
            "finished_at": "2026-12-01T01:00:01+00:00", "error": "", **lain}


@pytest.fixture
def periksa(capsys):
    sys.path.insert(0, str(ROOT / "scripts"))
    vdi = importlib.import_module("verify_data_integrity")

    async def _periksa(runs=(), notifs=(), outbox=()):
        db = AsyncMongoMockClient()["uji_pemeriksa"]
        for coll, isi in ((db.sys_scheduler_runs, runs), (db.notifications, notifs), (db.sys_wa_outbox, outbox)):
            await coll.delete_many({})
            if isi:
                await coll.insert_many([dict(x) for x in isi])
        capsys.readouterr()
        await vdi.layer_scheduler_invariants(db)
        await vdi.layer_ps21_invariants(db)
        keluar = re.sub(r"\x1b\[[0-9;]*m", "", capsys.readouterr().out)
        return {k: next(ln.strip() for ln in keluar.splitlines() if f"{k}:" in ln)
                for k in ("SCH-1", "SCH-2", "SCH-6", "INV-PS21-01")}
    yield _periksa
    sys.path.remove(str(ROOT / "scripts"))


async def test_U1_status_sebagian_sah(periksa):
    r = await periksa(runs=[_run("r1", "success"), _run("r2", "sebagian", gagal=1), _run("r3", "failed", error="uji", gagal=2)])
    assert r["SCH-1"].startswith("[PASS]"), r


@pytest.mark.parametrize("salah,teks", [
    (_run("rx", "sebagian", gagal=0), "sebagian gagal tanpa jumlah gagal"), (_run("rx", "success", gagal=2), "2 butir gagal"),
    (_run("rx", "aneh"), "status aneh"), (_run("rx", "failed"), "gagal tanpa pesan error")])
async def test_U2_yang_salah_tetap_ditandai(periksa, salah, teks):
    r = await periksa(runs=[salah])
    assert r["SCH-1"].startswith("[FAIL]") and teks in r["SCH-1"], r


async def test_U3_kunci_harian_wib(periksa):
    """Lahir 1 Des 20.00 UTC = 2 Des 03.00 WIB → kunci 2 Des (data lama: 1 Des); 30 Nov tetap salah."""
    def _n(hari, tipe="po_arrival"):
        return {"id": f"n_{hari}", "type": tipe, "title": "Uji", "severity": "info", "read": False, "ref": "PO-1",
                "created_at": "2026-12-01T20:00:00+00:00", "dedupe_key": f"{tipe}:PO-1:{hari}"}

    def _w(hari):
        return {"id": f"w_{hari}", "to": "6281200000001", "status": "sent", "severity": "info", "text": "RINGKASAN HARIAN",
                "notif_type": "daily_digest", "digest_alerts": 1, "digest_groups": 1,
                "created_at": "2026-12-01T20:00:00+00:00", "dedupe_key": f"digest:{hari}|6281200000001"}
    for hari, hasil in (("2026-12-02", "[PASS]"), ("2026-12-01", "[PASS]"), ("2026-11-30", "[FAIL]")):
        r = await periksa(notifs=[_n(hari)], outbox=[_w(hari)])
        assert all(r[k].startswith(hasil) for k in ("SCH-2", "SCH-6", "INV-PS21-01")), (hari, r)
