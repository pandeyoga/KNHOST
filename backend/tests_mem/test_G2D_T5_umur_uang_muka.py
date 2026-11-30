"""G2-D T5 (4a; audit 05-A2-2; keputusan D-12 B) — kelompok umur Uang Muka Pelanggan = kelompok umur Piutang.

Dulu literal 30/60/90 di `advance_report_service._bucket`. Kini batas `ar.aging_buckets` PT laporan (beberapa/semua PT =
grup). Angka sama: fungsi lama disalin (`_lama`). Fixture sisip: pesanan PT uji dengan pembayaran uang muka
(`payments[].gl_bucket = advance`) bertanggal 20 hari lalu; laporan dibaca lewat layanan.
"""
from __future__ import annotations

import itertools
from datetime import date, timedelta

import pytest

from pembantu import pt_uji

pytestmark = pytest.mark.anyio
_urut = itertools.count(1)


def _lama(d: int) -> str:   # advance_report_service._bucket di 99bf0e7
    return "0_30" if d <= 30 else "31_60" if d <= 60 else "61_90" if d <= 90 else "90_plus"


def test_T5_U1_bawaan_angka_sama():
    from services.advance_report_service import _bucket
    for d in (0, 1, 30, 31, 60, 61, 90, 91, 500):
        assert _bucket(d) == _lama(d), d


async def test_T5_U2_laporan_mengikuti_batas_piutang_pt(db, monkeypatch):
    from services import advance_report_service as ars
    from services import config_resolver as resolver
    from services import gl_service as gl
    eid = await pt_uji(f"G2DT5A{next(_urut)}")
    tgl = (date.today() - timedelta(days=20)).isoformat()
    await db.sales_orders.insert_one({
        "id": f"so_{eid}", "number": "SO-G2DT5", "entity_id": eid, "customer_id": "cus_g2dt5",
        "customer_name": "Pelanggan T5", "status": "confirmed", "grand_total": 3_000_000,
        "payments": [{"amount": 1_000_000, "date": tgl, "gl_bucket": gl.ADVANCE_BUCKET, "receipt_number": "KW-T5"}]})

    async def tertahan(o):   # uang muka belum diakui = seluruh pembayaran advance (fixture, bukan jalur jurnal)
        return 1_000_000.0

    async def diakui(_oid):
        return {"ar": 0.0}

    monkeypatch.setattr(gl, "order_advance_unrecognized", tertahan)
    monkeypatch.setattr(gl, "order_revenue_recognized", diakui)
    j = await ars.advance_report(eid)
    assert j["totals"]["buckets"]["0_30"] == 1_000_000.0 and j["totals"]["aging_batas"] == [30, 60, 90]
    await resolver.set_value("ar.aging_buckets", [14, 30, 60], scope_type="entity", scope_id=eid, reason="uji G2D T5",
                             actor="uji")
    j = await ars.advance_report(eid)
    assert (j["totals"]["buckets"]["0_30"], j["totals"]["buckets"]["31_60"]) == (0.0, 1_000_000.0)
    assert j["totals"]["aging_batas"] == [14, 30, 60]
    assert [x["label"] for x in j["totals"]["bucket_labels"]] == ["0–14 hari", "15–30 hari", "31–60 hari", "> 60 hari"]
    assert j["rows"][0]["orders"][0]["bucket"] == "31_60"
    # PT lain tetap bawaan.
    assert (await ars.advance_report("ent_ksc"))["totals"]["aging_batas"] == [30, 60, 90]
