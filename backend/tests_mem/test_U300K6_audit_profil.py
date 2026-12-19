"""U300-K6 · P3 (audit kesiapan U300 18 Des) — terbit profil V2 lewat `PUT /api/rfid/v2/ops/devices/{id}/config`
menulis satu baris `audit_logs` (`rfid_v2_config_published`) berisi ringkasan pengaman radio: region, batas daya
konduksi, daya per port, cek sambungan antena, layanan UHF bawaan, versi profil, pelaku. Validasi profil TIDAK berubah:
profil yang ditolak (400) tidak menulis baris audit.

Persiapan FIXTURE: gudang bersama + perangkat gate disisipkan langsung; profil dari `backend/tests/fixtures/
u300_contract.json` (DeviceConfig, pola `backend/tests/test_prep_d1_gate_v2.py`). Alur lewat API: PUT profil (admin).

    python -m pytest backend/tests_mem/test_U300K6_audit_profil.py -n 0 -q
"""
from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path

import pytest

from services import rfid_v2_core

pytestmark = pytest.mark.anyio

FIXTURE = json.loads((Path(__file__).resolve().parents[1] / "tests/fixtures/u300_contract.json")
                     .read_text(encoding="utf-8"))["DeviceConfig"]
GUDANG = "wh_uji_u300k6"
AKSI = "rfid_v2_config_published"


async def _perangkat(db) -> str:
    if not await db.warehouses.find_one({"id": GUDANG}):
        await db.warehouses.insert_one({"id": GUDANG, "code": "UJI-U300K6", "name": "Gudang Uji U300-K6", "active": True,
                                        "sharing_mode": "shared", "entity_ids": [], "site_id": "site-u300k6",
                                        "roles": ["storage"]})
    dev = f"dev_u300k6_{uuid.uuid4().hex[:8]}"
    await db.rfid_devices.insert_one({"id": dev, "code": dev.upper(), "name": f"Gate Uji {dev}", "type": "gate",
                                      "direction": "out", "warehouse_id": GUDANG, "enabled": True, "status": "offline"})
    return dev


def _profil(dev: str, versi: str) -> dict:
    cfg = copy.deepcopy(FIXTURE)
    cfg.update(device_id=dev, warehouse_id=GUDANG, site_id="site-u300k6", config_version=versi)
    cfg["logical_gates"][0].update(logical_gate_id="G1", warehouse_id=GUDANG, site_id="site-u300k6", direction="out",
                                   antenna_ids=["1", "2", "3"], completion_basis="document_session")
    return cfg


async def _audit(db, dev: str) -> list:
    return await db.audit_logs.find({"action": AKSI, "entity_id": dev}, {"_id": 0}).to_list(10)


async def test_terbit_profil_menulis_audit_ringkasan_radio(klien, db, kepala_admin):
    dev = await _perangkat(db)
    cfg = _profil(dev, "u300k6-v1")
    radio = cfg["hardware_profile"]["parameters"]["radio"]
    radio.update(max_conducted_dbm=16, antenna_power_dbm={"1": 15, "2": 14, "3": 16})
    cfg["hardware_profile"]["parameters"]["agent_tuning"] = {
        "antenna_connect_check": "warn", "builtin_service": {"ports": [9160, 9260], "action": "block_after_init"}}
    # RFID-D (aturan radio pemilik 20 Des): `warn` cek antena = alasan wajib → pembungkus {config, reason}
    url = f"/api/rfid/v2/ops/devices/{dev}/config"
    r = await klien.put(url, headers=kepala_admin, json=cfg)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "REASON_REQUIRED", r.text
    assert await _audit(db, dev) == []
    r = await klien.put(url, headers=kepala_admin, json={"config": cfg, "reason": "status sambungan SDK tidak andal"})
    assert r.status_code == 200, r.text
    [row] = await _audit(db, dev)
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0, "id": 1, "name": 1})
    after = row["after"]
    assert row["entity_type"] == "rfid_device" and row["source"] == "rfid_v2_put_config"
    assert after["config_version"] == "u300k6-v1" and after["agent_profile"] == "kn-u300-v1" and after["commissioned"] is True
    assert after["region_code"] == 63 and after["radio_apply"] is True
    assert after["max_conducted_dbm"] == 16 and after["max_conducted_dbm_effective"] == 16
    assert after["max_conducted_source"] == "profil"
    assert after["antenna_power_dbm"] == {"1": 15, "2": 14, "3": 16} and after["antenna_ids"] == ["1", "2", "3"]
    assert after["antenna_connect_check"] == "warn" and after["antenna_connect_check_effective"] == "warn"
    assert after["builtin_action"] == "block_after_init" and after["builtin_action_effective"] == "block_after_init"
    assert after["actor_id"] == admin["id"] and row["actor"] == admin["name"] and row["actor_id"] == admin["id"]
    assert row["reason"] == "status sambungan SDK tidak andal" and after["warnings"] == ["ANTENNA_CHECK_WARN"]
    # profil tetap terbit seperti sebelumnya (validasi & penyimpanan tidak berubah)
    assert (await db.rfid_devices.find_one({"id": dev}))["v2_config_version"] == "u300k6-v1"


async def test_profil_tanpa_batas_dan_tuning_mencatat_bawaan(klien, db, kepala_admin):
    dev = await _perangkat(db)
    r = await klien.put(f"/api/rfid/v2/ops/devices/{dev}/config", headers=kepala_admin, json=_profil(dev, "u300k6-b1"))
    assert r.status_code == 200, r.text
    [row] = await _audit(db, dev)
    after = row["after"]
    assert after["max_conducted_dbm"] is None and after["max_conducted_dbm_effective"] == 16
    assert after["max_conducted_source"] == "bawaan"
    assert after["antenna_connect_check"] is None and after["antenna_connect_check_effective"] == "block"
    assert after["builtin_action"] is None and after["builtin_action_effective"] == "block"
    assert after["antenna_power_dbm"] == {"1": 15, "2": 15, "3": 15}


async def test_profil_ditolak_tidak_menulis_audit(klien, db, kepala_admin):
    dev = await _perangkat(db)
    cfg = _profil(dev, "u300k6-x1")
    cfg["hardware_profile"]["parameters"]["radio"]["antenna_power_dbm"] = {"1": 30, "2": 15, "3": 15}   # > batas 16
    r = await klien.put(f"/api/rfid/v2/ops/devices/{dev}/config", headers=kepala_admin, json=cfg)
    assert r.status_code == 400, r.text
    assert r.json()["detail"]["code"] == "INVALID_AGENT_PROFILE"
    assert await _audit(db, dev) == []


async def test_ringkasan_tidak_melempar_untuk_profil_ganjil():
    """Fungsi ringkasan hanya membaca: profil 0.4 (expected_*), objek kosong, tipe salah → tetap kamus."""
    lama = {"config_version": "v04", "hardware_profile": {"parameters": {
        "expected_region_code": 63, "expected_antenna_power_dbm": {"1": 15}}}, "logical_gates": [{"antenna_ids": ["1"]}]}
    s = rfid_v2_core.radio_safety_summary(lama)
    assert s["region_code"] == 63 and s["antenna_power_dbm"] == {"1": 15} and s["radio_apply"] is False
    assert s["max_conducted_dbm_effective"] == rfid_v2_core.DEFAULT_MAX_CONDUCTED_DBM == 16
    for ganjil in ({}, {"hardware_profile": None}, {"hardware_profile": {"parameters": {"radio": "x", "agent_tuning": 3}}},
                   {"logical_gates": "x"}, None):
        s = rfid_v2_core.radio_safety_summary(ganjil)
        assert s["region_code"] is None and s["antenna_connect_check_effective"] == "block"
