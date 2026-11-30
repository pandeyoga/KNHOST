"""Pembantu bersama uji G3-E2 (penyusutan lengkap). Bukan berkas uji (awalan garis bawah).

Persiapan: pemetaan `aset.sumber_hutang` → 2-1900 untuk `ent_ksc` dan `ent_kanda` (pola PK-23: aset dibuat dengan sumber
dana "Dibeli secara hutang" supaya tidak menyentuh kas; G1-A M22 menolak akun kontrol 2-1100).
"""
from typing import Any, Dict, List

from pembantu import AKTOR_UJI

KSC, KANDA = "ent_ksc", "ent_kanda"
JT = 1_000_000
URL = "/api/fixed-assets"
PANEL = "/api/finance/posting-failures"


async def siapkan_hutang(*pt: str) -> None:
    from services import gl_mapping_service as glm
    from pembantu import buka_sumber_hutang
    for eid in pt or (KSC, KANDA):
        await glm.set_mapping("aset.sumber_hutang", eid, "2-1900", "fixture uji G3-E2", AKTOR_UJI)
    await buka_sumber_hutang(*(pt or (KSC, KANDA)))   # G6-C (O6-5)


def isi(**kw: Any) -> Dict[str, Any]:
    base = {"name": "Mesin G3E2", "category": "Peralatan & Mesin", "acquisition_cost": 12 * JT,
            "acquisition_date": "2025-01-10", "useful_life_months": 48, "salvage_value": 0, "entity_id": KSC,
            "funding_source": "hutang"}
    base.update(kw)
    return {k: v for k, v in base.items() if v is not None}


async def jurnal(db, source_type: str, source_id: str) -> List[Dict[str, Any]]:
    return await db.journal_entries.find({"source_type": source_type, "source_id": source_id,
                                          "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


def baris(je: Dict[str, Any]) -> set:
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in je["lines"]}


def periode(awal: str, n: int) -> str:
    y, m = int(awal[:4]), int(awal[5:7])
    idx = y * 12 + m - 1 + n
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


async def susutkan(aid: str, per: str, *pt: str) -> Dict[str, Any]:
    from services import fixed_asset_service as svc
    return await svc.run_depreciation(per, AKTOR_UJI, asset_id=aid, scope={"entity_id": {"$in": list(pt or (KSC, KANDA))}})


async def simpan_pengaturan(klien, h, key: str, value: Any, scope_type: str = "global", scope_id: str = "",
                            harap: int = 200):
    r = await klien.put("/api/config/values", headers=h, json={"items": [{
        "key": key, "value": value, "scope_type": scope_type, "scope_id": scope_id, "reason": "uji G3-E2"}]})
    assert r.status_code == harap, r.text
    return r


async def cabut_pengaturan(klien, h, key: str, *pt: str) -> None:
    """Cabut lapisan PT `pt` lalu pulihkan lapisan grup ke bawaan registry."""
    for eid in pt:
        r = await klien.post("/api/config/values/clear", headers=h, json={
            "key": key, "scope_type": "entity", "scope_id": eid, "reason": "pulihkan uji G3-E2"})
        assert r.status_code == 200, r.text
    r = await klien.post("/api/config/values/reset", headers=h, json={
        "key": key, "scope_type": "global", "reason": "pulihkan uji G3-E2"})
    assert r.status_code == 200, r.text
