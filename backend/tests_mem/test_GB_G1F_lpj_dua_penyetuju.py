"""G1-F (GJ-06) — dua persetujuan LPJ yang sama: satu berhasil, uang mukanya tetap tertutup.

Dulu pihak yang kalah menghapus tanda pemenang pada permintaan dana (PD): LPJ sudah terjurnal, tetapi PD tetap "dicairkan"
selamanya dan pemegangnya ditolak mengajukan uang muka baru.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from test_PK24_kas_kecil import KSC, _lpj, _pd_cair, siap  # noqa: F401 — persiapan kas kecil yang sama

pytestmark = pytest.mark.anyio

ADMIN = {"id": "user_admin_01", "name": "Budi Santoso", "role": "admin"}
CTX = SimpleNamespace(active_entity_id=KSC, allowed_entity_ids=[KSC], scope_ids=[KSC], is_all=False)


async def _lpj_diajukan(klien, db, h, nilai=1_000_000, pakai=800_000):
    ca = await _pd_cair(klien, db, h, nilai)
    return ca, await _lpj(klien, h, ca, [("transportasi", pakai)])


async def test_GJ06_dua_penyetuju_bersamaan_pd_tertutup(klien, db, kepala_admin, siap, monkeypatch):  # noqa: F811
    from services import cash_advance_service as cas
    ca, stl = await _lpj_diajukan(klien, db, kepala_admin)

    async def ambil(stl_id, _ctx):
        return await db.cash_advance_settlements.find_one({"id": stl_id}, {"_id": 0})
    monkeypatch.setattr(cas, "get_settlement", ambil)
    asli = cas._post_and_finish

    async def pelan(doc, actor, **k):   # pihak kedua sempat sampai di langkah "kalah" sebelum pemenang selesai
        for _ in range(40):
            await asyncio.sleep(0)
        return await asli(doc, actor, **k)
    monkeypatch.setattr(cas, "_post_and_finish", pelan)
    # kedua permintaan membaca LPJ "diajukan" lebih dulu
    palang = {"n": 0}
    enforce = __import__("services.budget_service", fromlist=["x"])
    asli_b = enforce.enforce_budget

    async def bersama(*a, **k):
        palang["n"] += 1
        while palang["n"] < 2:
            await asyncio.sleep(0)
        return await asli_b(*a, **k)
    monkeypatch.setattr(enforce, "enforce_budget", bersama)
    hasil = await asyncio.gather(*[cas.approve_settlement(stl["id"], CTX, ADMIN) for _ in range(2)],
                                 return_exceptions=True)
    assert len([h for h in hasil if not isinstance(h, Exception)]) == 1, hasil
    pd = await db.cash_advances.find_one({"id": ca})
    assert pd["status"] == "settled" and pd["settled_by_stl_id"] == stl["id"]
    assert await db.journal_entries.count_documents({"source_type": "petty_cash_settlement", "source_id": stl["id"]}) == 1


async def test_GJ06_lpj_dikembalikan_di_sela_pd_terbuka_lagi(klien, db, kepala_admin, siap, monkeypatch):  # noqa: F811
    """LPJ ditolak orang lain tepat di antara klaim PD dan persetujuan → PD dilepas supaya LPJ perbaikan bisa jalan."""
    from fastapi import HTTPException
    from services import budget_service, cash_advance_service as cas
    ca, stl = await _lpj_diajukan(klien, db, kepala_admin)

    async def ambil(stl_id, _ctx):
        return await db.cash_advance_settlements.find_one({"id": stl_id}, {"_id": 0})
    monkeypatch.setattr(cas, "get_settlement", ambil)
    asli = budget_service.enforce_budget

    async def ditolak_di_sela(*a, **k):
        v = await asli(*a, **k)
        await db.cash_advance_settlements.update_one({"id": stl["id"]}, {"$set": {"status": "rejected"}})
        return v
    monkeypatch.setattr(budget_service, "enforce_budget", ditolak_di_sela)
    with pytest.raises(HTTPException) as g:
        await cas.approve_settlement(stl["id"], CTX, ADMIN)
    assert g.value.status_code == 409
    pd = await db.cash_advances.find_one({"id": ca})
    assert pd["status"] == "disbursed" and "settling_stl_id" not in pd
