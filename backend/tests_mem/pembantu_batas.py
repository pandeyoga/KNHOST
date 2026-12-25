"""Pembantu uji yang bukan tentang persetujuan: order makloon berapa pun nilainya langsung berlaku.

Sejak G1-H putaran 7 order makloon tanpa PR ikut batas persetujuan PR (bawaan Rp50 jt). Uji aliran kain, jurnal, dan layar memakai
order besar, jadi batasnya dinaikkan lewat Aturan Persetujuan yang sama dengan yang diatur pemilik. Batasnya sendiri diuji di
`test_GB_G1H_order_menunggu.py`."""


async def order_tanpa_batas() -> None:
    from db import db
    from services import approval_policy_service as aps
    if await db[aps.COLL].find_one({"doc_kind": "purchase_requisition", "active": True}):
        return
    await aps.replace_rows("purchase_requisition", "all", [{"level": 1, "label": "Jenjang 1", "tiers": [
        {"min_amount": 0, "max_amount": 1e15, "roles": [], "any_holder": False},
        {"min_amount": 1e15, "max_amount": None, "roles": [], "any_holder": True}]}], expected_version=None, reason="uji", actor={"name": "Uji"})
