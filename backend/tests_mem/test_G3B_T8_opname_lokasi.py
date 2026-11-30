"""G3-B T8 — jarak opname kas kasir & kas kecil bisa dibedakan per lokasi (rencana
`docs/superpowers/plans/2026-11-29-g3-b-bertanggal-lokasi.md`; M13 (c) "jarak opname … berbeda antar-showroom dalam
satu PT"; audit 29 Nov 10-NL-02).

Kunci pertama berlapis lokasi: `kas.opname_kasir_hari`, `kas.opname_kas_kecil_hari` (rekening kas kasir & kas kecil
sudah menyimpan `location_id`). Pembaca: `bank_service.hari_opname(entity, jenis kas, lokasi)`, dipakai pengingat
"Opname kas jatuh tempo" (`cash_count_service.jatuh_tempo`).

Fixture (disisipkan langsung): lokasi L dan M; rekening kas kecil KSC di L, KSC di M, Kanda di L, masing-masing satu
kas masuk hari ini; pengingat aktif sejak 5 hari lalu; belum pernah diopname.

Hitungan: jarak bawaan kas kecil 7 hari; nilai lokasi (KSC, L) = 3 hari.
  KSC@L: 5 hari sejak aktif > 3 → jatuh tempo (jarak 3) · KSC@M: 5 < 7 → tidak · Kanda@L: 5 < 7 → tidak.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

import config_registry as registry
from core_utils import now_iso
from services import bank_service as bs
from services import cash_count_service as ccs
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
L, M = "site_g3b_t8_l", "site_g3b_t8_m"
KUNCI = "kas.opname_kas_kecil_hari"


def test_G3B_T8_U0_kunci_opname_berlapis_lokasi():
    for k in ("kas.opname_kasir_hari", "kas.opname_kas_kecil_hari"):
        e = registry.require(k)
        assert e["scopes"] == ["global", "entity", "location"], k
        assert {"permission", "scopes", "bertanggal"} <= registry.eksplisit(k), k
    # kas besar tidak berlokasi (rekeningnya tidak menyimpan lokasi)
    assert "location" not in registry.require("kas.opname_kas_besar_hari")["scopes"]


@pytest.fixture(scope="module")
async def rekening(db):
    await db.warehouse_sites.insert_many([{"id": L, "name": "Lokasi Uji L"}, {"id": M, "name": "Lokasi Uji M"}])
    out = {}
    for nama, ent, lok in (("ksc_l", KSC, L), ("ksc_m", KSC, M), ("kanda_l", KANDA, L)):
        rid = f"ba_g3b_t8_{nama}_{uuid.uuid4().hex[:6]}"
        await db.bank_accounts.insert_one({
            "id": rid, "name": f"Kas Kecil Uji {nama}", "account_type": "cash", "cash_type": "kas_kecil",
            "entity_id": ent, "is_active": True, "status": "active", "opening_balance": 0, "location_id": lok,
            "created_at": now_iso()})
        await db.cash_transactions.insert_one({
            "id": f"ct_g3b_t8_{nama}", "account_id": rid, "entity_id": ent, "cash_type": "kas_kecil",
            "direction": "in", "amount": 10_000, "status": "posted", "category": "uji",
            "created_at": now_iso(), "date": now_iso()[:10]})
        out[nama] = rid
    lima = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    await db.system_settings.update_one({"scope": "__migrations__"}, {"$set": {ccs.PENANDA_AKTIF: lima}}, upsert=True)
    return out


async def test_G3B_T8_U1_jarak_per_lokasi(aplikasi, db, rekening):
    await db.config_values.delete_many({"key": KUNCI})
    try:
        assert await bs.hari_opname(KSC, "kas_kecil", L) == 7
        await resolver.set_value(KUNCI, 3, scope_type="location", scope_id=f"{KSC}|{L}", reason="uji G3-B lokasi")
        assert await bs.hari_opname(KSC, "kas_kecil", L) == 3
        assert await bs.hari_opname(KSC, "kas_kecil", M) == 7
        assert await bs.hari_opname(KANDA, "kas_kecil", L) == 7
        assert await bs.hari_opname(KSC, "kas_kecil") == 7
        rows = {r["account"]["id"]: r for r in await ccs.jatuh_tempo([KSC, KANDA])}
        assert rekening["ksc_l"] in rows and rows[rekening["ksc_l"]]["jarak_hari"] == 3
        assert rekening["ksc_m"] not in rows and rekening["kanda_l"] not in rows
    finally:
        await db.config_values.delete_many({"key": KUNCI})
