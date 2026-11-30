"""G2-D T6 (4a; audit 05-A2-4) — pita umur persediaan dari `inventory.stock_analytics.age_buckets`.

Dulu literal 0-30/31-60/61-90/91-180/>180 di `stock_analytics_service.AGING_BUCKETS` dan salinan kedua di
`analytics_engine._age_bucket_expr` (analitik / Tanya KN). Kini satu kunci per PT. Angka sama: fungsi lama disalin
(`_lama`). Fixture sisip: dua roll PT uji (umur 45 dan 200 hari); Analitik Stok dibaca lewat layanan.
"""
from __future__ import annotations

import itertools
from datetime import datetime, timedelta, timezone

import pytest

from pembantu import pt_uji

pytestmark = pytest.mark.anyio
_urut = itertools.count(1)


def _lama(days: int) -> str:   # stock_analytics_service._age_bucket di 99bf0e7
    for name, lo, hi in (("0-30", 0, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("91-180", 91, 180),
                         (">180", 181, 10 ** 9)):
        if lo <= days <= hi:
            return name
    return ">180"


def test_T6_U1_bawaan_angka_sama():
    from services.analytics_engine import _age_bucket_expr
    from services.stock_analytics_service import _age_bucket
    for d in (-3, 0, 30, 31, 60, 61, 90, 91, 180, 181, 9999):
        assert _age_bucket(d) == _lama(d), d
    # Salinan kueri analitik: cabang & bawaan sama dengan literal lama.
    sw = _age_bucket_expr()["$switch"]
    assert [(b["case"]["$lte"][1], b["then"]) for b in sw["branches"]] == [
        (30, "0-30"), (60, "31-60"), (90, "61-90"), (180, "91-180")]
    assert sw["default"] == ">180"


def test_T6_U2_batas_lain_pita_lain():
    from services.analytics_engine import _age_bucket_expr
    from services.stock_analytics_service import _age_bucket, kelompok_umur_stok
    kel = kelompok_umur_stok([60, 120, 365])
    assert [k[0] for k in kel] == ["0-60", "61-120", "121-365", ">365"]
    assert [_age_bucket(d, kel) for d in (0, 100, 200, 400)] == ["0-60", "61-120", "121-365", ">365"]
    assert _age_bucket_expr([60, 120, 365])["$switch"]["default"] == ">365"


async def test_T6_U3_analitik_stok_mengikuti_pengaturan_pt(db):
    from entity_scope import EntityContext
    from services import config_resolver as resolver
    from services.stock_analytics_service import compute_stock_analytics
    eid = await pt_uji(f"G2DT6A{next(_urut)}")
    now = datetime.now(timezone.utc)
    for i, umur in enumerate((45, 200)):
        await db.inventory_rolls.insert_one({
            "id": f"roll_{eid}_{i}", "entity_id": eid, "owner_entity_id": eid, "product_id": f"prd_{eid}",
            "warehouse_id": f"wh_{eid}", "status": "available", "length_remaining": 10.0, "unit_cost": 1000.0,
            "base_unit_cost": 1000.0, "created_at": (now - timedelta(days=umur)).isoformat()})
    ctx = EntityContext(user={"id": "u", "role": "admin"}, active_entity_id=eid, allowed_entity_ids=[eid])

    async def pita():
        res = await compute_stock_analytics(ctx, entity_id=eid)
        return {b["bucket"]: b["qty"] for b in res["summary"]["aging_buckets"]}

    p = await pita()
    assert list(p) == ["0-30", "31-60", "61-90", "91-180", ">180"]
    assert (p["31-60"], p[">180"]) == (10.0, 10.0)
    await resolver.set_value("inventory.stock_analytics.age_buckets", [60, 120, 365], scope_type="entity",
                             scope_id=eid, reason="uji G2D T6", actor="uji")
    p = await pita()
    assert p == {"0-60": 10.0, "61-120": 0.0, "121-365": 10.0, ">365": 0.0}
