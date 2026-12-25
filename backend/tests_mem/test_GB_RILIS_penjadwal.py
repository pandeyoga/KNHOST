"""Latihan rilis 25 Des 2026 — penjadwal benar-benar menyala.

Uji lain mematikan penjadwal (`KN_DISABLE_SCHEDULER=1`) dan memanggil pekerjaannya langsung, jadi satu baris yang salah saat
menyalakan (`datetime.now("Asia/Jakarta")`) mematikan SEMUA pengingat dan penerus pekerjaan terputus tanpa satu uji pun merah."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.anyio


async def test_penjadwal_menyala_dengan_semua_pekerjaannya(klien, db):
    from services import scheduler_service as sch
    try:
        hasil = await sch._boot_scheduler()
        assert hasil["started"] and sch._scheduler.running
        nyala = {j.id: j for j in sch._scheduler.get_jobs()}
        cfg = await sch.effective_config()
        harus = {j["id"] for j in sch.JOBS if cfg[j["id"]].get("enabled", True)}
        assert harus and harus <= set(nyala), sorted(harus - set(nyala))
        assert "__heartbeat__" in nyala
        # server baru menyala: proses yang mati bersama server lama diteruskan sekitar satu menit lagi
        kapan = nyala["__saat_menyala__"].next_run_time - datetime.now(timezone.utc)
        assert timedelta(seconds=30) < kapan < timedelta(seconds=90), kapan
    finally:
        sch.shutdown()
