"""G2-D T7 (4a; audit 05-A2-5, A2-8, A2-9, A2-10, 12-CC-05) — penagihan, jendela meja, warna umur dari pengaturan.

Kunci (bawaan = konstanta sebelum G2-D): `notif.ar_overdue_critical_days` 30 · `ar.followup_cooldown_days` 7 ·
`ar.collection_horizon_days` 30 · `ar.meja_kredit_jatuh_tempo_hari` 3 · `ar.meja_kredit_kaji_ulang_hari` 14 ·
`ar.meja_kredit_riwayat_hari` 90 · `sales.meja_ditolak_hari` 7 · `desk.umur_jingga_hari` 3 ·
`desk.umur_merah_hari` 7. Tiap uji: bawaan → perilaku lama; nilai lain → perilaku lain; PT lain tidak ikut.

Fixture: daftar tagih / baris tagihan / laporan umur DIGANTI (monkeypatch) supaya yang teruji jendelanya, bukan
pembangun daftarnya; tindak lanjut "diingatkan" disisipkan langsung (`collection_followups`).
"""
from __future__ import annotations

import itertools
from datetime import date, datetime, timedelta, timezone

import pytest

from pembantu import AKTOR_UJI, pt_uji

pytestmark = pytest.mark.anyio
_urut = itertools.count(1)


async def _atur(key, nilai, eid=""):
    from services import config_resolver as resolver
    await resolver.set_value(key, nilai, scope_type="entity" if eid else "global", scope_id=eid,
                             reason="uji G2D T7", actor="uji")


async def _pulih(key):
    from services import config_resolver as resolver
    await resolver.set_value(key, __import__("config_registry").default_of(key), scope_type="global", scope_id="",
                             reason="pulihkan uji G2D T7", actor="uji")


async def test_T7_U1_piutang_kritis(monkeypatch):
    from services import alert_service as al
    from services import ar_aging_service
    eid = await pt_uji(f"G2DT7A{next(_urut)}")
    rows = [{"customer_id": "c1", "customer_name": "Satu", "overdue": 1000, "oldest_days": 20, "orders": 1,
             "entity_id": eid}]

    async def laporan(*_a, **_k):
        return {"customers": rows}

    sev = []

    async def notify(*_a, **kw):
        sev.append(kw.get("severity"))
        return []

    monkeypatch.setattr(ar_aging_service, "aging_report", laporan)
    monkeypatch.setattr(al.policy, "notify", notify)
    await al.job_ar_overdue()
    assert sev == ["warning"]                      # bawaan 30: telat 20 hari = peringatan (sama dengan dulu)
    await _atur("notif.ar_overdue_critical_days", 10, eid)
    await al.job_ar_overdue()
    assert sev[-1] == "critical"                   # PT ini: > 10 hari = kritis


async def test_T7_U2_masa_tenang_tagih_per_pt(db, monkeypatch):
    from services import customer_service as cs
    a, b = await pt_uji(f"G2DT7B{next(_urut)}"), await pt_uji(f"G2DT7C{next(_urut)}")
    rows = [{"order_id": f"so_{a}", "entity_id": a, "days_late": 2, "overdue": True},
            {"order_id": f"so_{b}", "entity_id": b, "days_late": 2, "overdue": True}]

    async def daftar(*_a, **_k):
        return [dict(r) for r in rows]

    monkeypatch.setattr(cs, "collection_worklist", daftar)
    lima_hari = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    for r in rows:
        await db.collection_followups.insert_one({"id": f"fu_{r['order_id']}", "order_id": r["order_id"],
                                                  "outcome": "reminded", "created_at": lima_hari})
    hasil = {r["order_id"]: r["reminded"] for r in await cs.collection_reminders(AKTOR_UJI)}
    assert hasil == {f"so_{a}": True, f"so_{b}": True}          # bawaan 7: ditagih 5 hari lalu = masih tenang
    await _atur("ar.followup_cooldown_days", 3, a)
    hasil = {r["order_id"]: r["reminded"] for r in await cs.collection_reminders(AKTOR_UJI)}
    assert hasil == {f"so_{a}": False, f"so_{b}": True}         # PT a: 3 hari → ditawarkan lagi; PT b tetap


async def test_T7_U3_meja_kredit_jendela_jatuh_tempo(monkeypatch):
    from services import billing_schedule_service as bss
    from services import credit_desk_service as cds
    eid = await pt_uji(f"G2DT7D{next(_urut)}")
    hari = date.today().isoformat()
    tgl = lambda n: (date.fromisoformat(hari) + timedelta(days=n)).isoformat()   # noqa: E731

    async def baris(**_k):
        return [{"entity_id": eid, "due_date": tgl(n), "n": n} for n in (0, 3, 4, 10)]

    monkeypatch.setattr(bss, "open_lines", baris)
    assert [x["n"] for x in await cds.due_lines([eid], None, hari)] == [0, 3]       # bawaan 3 (dulu konstanta)
    await _atur("ar.meja_kredit_jatuh_tempo_hari", 5, eid)
    assert [x["n"] for x in await cds.due_lines([eid], None, hari)] == [0, 3, 4]
    assert [x["n"] for x in await cds.due_lines([eid], None, hari, window=10)] == [0, 3, 4, 10]   # parameter tetap
    assert await cds.jendela(cds.K_JENDELA_KAJI_ULANG, eid) == 14
    assert await cds.jendela(cds.K_JENDELA_RIWAYAT, eid) == 90


async def test_T7_U4_warna_umur_dan_jendela_tagih():
    from services import work_desk_service as wds
    assert await wds.jendela_tagih() == 30

    def muat():
        return {"queues": [{"rows": [{"age_days": d} for d in (0, 2, 3, 6, 7)] + [{"age_days": 0, "age_kind": "overdue"}]}]}

    p = await wds.cap_warna_umur(muat())
    assert [r["age_tone"] for r in p["queues"][0]["rows"]] == ["", "", "warning", "warning", "danger", "danger"]
    try:
        await _atur("desk.umur_jingga_hari", 1)
        await _atur("desk.umur_merah_hari", 2)
        await _atur("ar.collection_horizon_days", 10)
        p = await wds.cap_warna_umur(muat())
        assert [r["age_tone"] for r in p["queues"][0]["rows"]] == ["", "danger", "danger", "danger", "danger",
                                                                     "danger"]
        assert await wds.jendela_tagih() == 10
    finally:
        for k in ("desk.umur_jingga_hari", "desk.umur_merah_hari", "ar.collection_horizon_days"):
            await _pulih(k)


async def test_T7_U5_meja_sales_ditolak_dan_kartu_pemasok():
    from services import party_card
    from services import role_desk_service as rds
    aktor = {"id": "usr_g2dt7", "name": "Sales T7", "email": "t7@uji.id", "role": "sales"}
    q = {x["id"]: x for x in await rds.sales_queues(aktor, {}, [])}
    assert q["so_ditolak"]["label"] == "Ditolak / dibatalkan (7 hari)"
    # Kartu pemasok "Jatuh tempo n hari" = pengingat hutang jatuh tempo `notif.ap_due_soon_days` PT (bawaan 7).
    eid, lain = await pt_uji(f"G2DT7E{next(_urut)}"), await pt_uji(f"G2DT7F{next(_urut)}")
    kartu = await party_card.supplier_card({"id": "sup_g2dt7"}, AKTOR_UJI, [eid])
    assert kartu["payables"]["due_soon_days"] == 7
    try:
        await _atur("sales.meja_ditolak_hari", 14)
        await _atur("notif.ap_due_soon_days", 10, eid)
        q = {x["id"]: x for x in await rds.sales_queues(aktor, {}, [])}
        assert q["so_ditolak"]["label"] == "Ditolak / dibatalkan (14 hari)"
        kartu = await party_card.supplier_card({"id": "sup_g2dt7"}, AKTOR_UJI, [eid])
        assert kartu["payables"]["due_soon_days"] == 10
        dua = await party_card.supplier_card({"id": "sup_g2dt7"}, AKTOR_UJI, [eid, lain])
        assert {r["entity_id"]: r["due_soon_days"] for r in dua["payables"]["by_entity"]} == {eid: 10, lain: 7}
    finally:
        await _pulih("sales.meja_ditolak_hari")


async def test_T7_U6_sisa_pembulatan_tidak_ditagih():
    """Sisa Rp 0,50 atau Rp 1 bukan pekerjaan penagihan Meja Admin Sales; batasnya pengaturan pembulatan yang sudah ada."""
    from services import work_desk_service as wd
    eid = await pt_uji(f"G2DT7F{next(_urut)}")
    rows = [{"order_id": o, "entity_id": eid, "outstanding": v} for o, v in
            (("setengah", 0.5), ("satu", 1), ("dua", 2), ("besar", 250000), ("nol", None))]
    assert [r["order_id"] for r in await wd._tanpa_sisa_pembulatan(rows)] == ["dua", "besar"]
    await _atur("finance.rounding_tolerance_rupiah", 0)
    try:
        assert [r["order_id"] for r in await wd._tanpa_sisa_pembulatan(rows)] == ["setengah", "satu", "dua", "besar"]
    finally:
        await _pulih("finance.rounding_tolerance_rupiah")
