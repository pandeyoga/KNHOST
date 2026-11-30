"""G3-B T6 — aturan denda bertanggal (rencana `docs/superpowers/plans/2026-11-29-g3-b-bertanggal-lokasi.md`; audit 29 Nov
05 §D "denda periode lalu berubah saat dihitung ulang").

Kunci `ar.denda_rate_pct_per_month`, `ar.grace_days`, `payment.penalty_mode`, `_base`, `_cap_pct`, `_min_amount`
bertanggal, nilai lama = nilai awal. Bunga TIDAK diubah (H4): uji memakai 4 % / bulan sebagai bunga SINTETIS.

Fixture (disisipkan langsung): jadwal bayar manual `plan_g3b_t6` (ent_ksc) satu baris Rp 5.000.000 jatuh tempo
1 Des 2026 + pesanan sumbernya. Alur: `penalty_service.accrue_plan(plan, today=…)` (pemanggil job harian).

Hitungan tangan (dasar = nilai cicilan, tenggang 0, 30 hari = 1 bulan):
- 31 Des 2026, bunga bawaan 2 %: telat 30 hari → 5.000.000 × 2 % × 30/30 = 100.000
- 31 Jan 2027, bunga sintetis 4 % mulai 1 Jan 2027: telat 61 hari, 30 hari sudah dimuat nota Desember → 31 hari →
  5.000.000 × 4 % × 31/30 = 206.666,67
- akrual ulang usulan 31 Des 2026 sesudah bunga baru diterapkan (sebelum akrual Januari) → tetap 100.000
"""
from __future__ import annotations

import datetime as _dt
from datetime import timezone

import pytest

import config_registry as registry
from services import config_resolver as resolver
from services import penalty_service as pen

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
DENDA = ("ar.denda_rate_pct_per_month", "ar.grace_days", "payment.penalty_mode", "payment.penalty_base",
         "payment.penalty_cap_pct", "payment.penalty_min_amount")
PLAN = {"id": "plan_g3b_t6", "number": "RB-G3B-T6", "doc_type": "sales_order", "doc_id": "so_g3b_t6",
        "doc_number": "SO-G3B-T6", "entity_id": KSC, "customer_id": "", "customer_name": "Toko Uji G3-B",
        "origin": "manual", "status": "active",
        "lines": [{"seq": 1, "label": "Cicilan 1", "due_date": "2026-12-01", "amount": 5_000_000.0,
                   "paid_amount": 0.0, "status": "open"}]}


async def _bersihkan(db) -> None:
    await db.config_values.delete_many({"key": {"$in": list(DENDA)}})
    await db.system_settings.update_one({"scope": "global"}, {"$set": {"ar.denda_rate_pct_per_month": 2.0}})


def test_G3B_T6_U0_kunci_denda_bertanggal():
    for k in DENDA:
        e = registry.require(k)
        assert e["bertanggal"] is True and e["awal_dari_lama"] is True, k
        assert {"permission", "scopes", "bertanggal"} <= registry.eksplisit(k), k
    assert registry.default_of("ar.denda_rate_pct_per_month") == 2.0                 # H4
    # persetujuan bebas denda bukan aturan hitung → tidak bertanggal
    assert registry.require("payment.penalty_waive_requires_approval")["bertanggal"] is False


async def test_G3B_T6_U1_aturan_hari_ini_sama(aplikasi, db):
    await _bersihkan(db)
    try:
        pol = await pen.penalty_policy(KSC)
        assert (pol["rate_pct_per_month"], pol["grace_days"], pol["mode"], pol["base"], pol["cap_pct"],
                pol["min_amount"]) == (2.0, 0, "draft", "installment", 0.0, 10_000.0)
        # nilai lama dokumen grup (sebelum kunci bertanggal) tetap dipakai
        await db.system_settings.update_one({"scope": "global"}, {"$set": {"ar.denda_rate_pct_per_month": 3.0}})
        assert (await pen.penalty_policy(KSC))["rate_pct_per_month"] == 3.0
        from services.ar_aging_service import get_ar_config
        assert (await get_ar_config(KSC))["denda_rate_pct_per_month"] == 3.0
    finally:
        await _bersihkan(db)


async def test_G3B_T6_U2_nota_memakai_aturan_tanggal_hitungnya(aplikasi, db, monkeypatch):
    await _bersihkan(db)
    await db.sales_orders.insert_one({"id": "so_g3b_t6", "number": "SO-G3B-T6", "entity_id": KSC,
                                      "grand_total": 5_000_000.0, "payments": [], "status": "confirmed"})
    try:
        await resolver.set_value("ar.denda_rate_pct_per_month", 4.0, reason="uji G3-B bunga sintetis",
                                 effective_from="2027-01-01")
        assert (await pen.penalty_policy(KSC, today="2026-12-31"))["rate_pct_per_month"] == 2.0
        assert (await pen.penalty_policy(KSC, today="2027-01-02"))["rate_pct_per_month"] == 4.0
        des = await pen.accrue_plan(dict(PLAN), today="2026-12-31", actor_name="uji")
        assert [(n["amount"], n["rate_pct_per_month"], n["billable_days"]) for n in des] == [(100_000.0, 2.0, 30)]

        class _Jam(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return _dt.datetime(2027, 2, 1, tzinfo=timezone.utc)

        monkeypatch.setattr(resolver, "datetime", _Jam)
        await resolver.apply_due_values()
        monkeypatch.setattr(resolver, "datetime", _dt.datetime)
        # akrual ulang usulan Desember sesudah bunga baru diterapkan (kode lama: proyeksi → 4 % → Rp 200.000)
        ulang = await pen.accrue_plan(dict(PLAN), today="2026-12-31", actor_name="uji")
        assert [(n["id"], n["amount"], n["rate_pct_per_month"]) for n in ulang] == [(des[0]["id"], 100_000.0, 2.0)]
        assert (await db.system_settings.find_one({"scope": "global"}))["ar"]["denda_rate_pct_per_month"] == 2.0
        jan = await pen.accrue_plan(dict(PLAN), today="2027-01-31", actor_name="uji")
        assert [(n["amount"], n["rate_pct_per_month"], n["billable_days"]) for n in jan] == [(206_666.67, 4.0, 31)]
    finally:
        await db.penalties.delete_many({"plan_id": PLAN["id"]})
        await db.sales_orders.delete_many({"id": "so_g3b_t6"})
        await _bersihkan(db)


# ── U3 (perbaikan putaran 1, I1) — Umur Piutang per tanggal posisi memakai aturan denda tanggal itu ─────────────────
# Bunga sintetis 4 % mulai 1 Jan 2027: posisi 31 Des 2026 → 2 %, posisi 31 Jan 2027 → 4 %; posisi 31 Des yang dibuka
# sesudah bunga baru diterapkan (Februari) tetap 2 %.
async def test_G3B_T6_U3_umur_piutang_per_tanggal_posisi(aplikasi, db, monkeypatch):
    from services import ar_aging_service as aging
    await _bersihkan(db)
    try:
        await resolver.set_value("ar.denda_rate_pct_per_month", 4.0, reason="uji G3-B bunga sintetis",
                                 effective_from="2027-01-01")
        des = await aging.aging_report(KSC, as_of="2026-12-31")
        jan = await aging.aging_report(KSC, as_of="2027-01-31")
        assert (des["config"]["denda_rate_pct_per_month"], jan["config"]["denda_rate_pct_per_month"]) == (2.0, 4.0)
        assert (await aging.get_ar_config(KSC, today="2027-01-31"))["denda_rate_pct_per_month"] == 4.0

        class _Jam(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return _dt.datetime(2027, 2, 1, tzinfo=timezone.utc)

        monkeypatch.setattr(resolver, "datetime", _Jam)
        await resolver.apply_due_values()
        monkeypatch.setattr(resolver, "datetime", _dt.datetime)
        ulang = await aging.aging_report(KSC, as_of="2026-12-31")
        assert ulang["config"]["denda_rate_pct_per_month"] == 2.0
    finally:
        await _bersihkan(db)
