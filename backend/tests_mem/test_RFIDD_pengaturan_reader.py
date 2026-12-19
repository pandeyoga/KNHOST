"""RFID-D (paket D, rancangan 20 Des 2026) — form "Pengaturan reader" U300: profil terbit → isian form → pratinjau
perbedaan → terbit versi baru → baca-balik agent; riwayat versi + pulihkan; aturan radio pemilik "Bebas sampai 30 dBm
dengan peringatan".

Persiapan FIXTURE: gudang bersama + perangkat gate disisipkan langsung; profil awal dari `backend/tests/fixtures/
u300_contract.json` (port 1–3 = 15 dBm, region 63, tanpa batas daya → bawaan 16) diterbitkan lewat API
(`PUT …/config`). Telemetry agent (baca-balik) disisipkan langsung ke perangkat (fixture; jalur device-key tidak diuji di
sini). Alur lewat API: pratinjau, terbit, riwayat, pulihkan.

    python -m pytest backend/tests_mem/test_RFIDD_pengaturan_reader.py -n 0 -q
"""
from __future__ import annotations

import copy
import json
import re
import uuid
from pathlib import Path

import pytest

from services import rfid_v2_radio as radio

pytestmark = pytest.mark.anyio

FIXTURE = json.loads((Path(__file__).resolve().parents[1] / "tests/fixtures/u300_contract.json")
                     .read_text(encoding="utf-8"))["DeviceConfig"]
GUDANG = "wh_uji_rfidd"
SITUS = "site-rfidd"
AKSI = "rfid_v2_config_published"
ALASAN = "Uji jangkauan gate lebar 4 m, antena terukur"


async def _perangkat(db, klien, kepala_admin) -> dict:
    if not await db.warehouses.find_one({"id": GUDANG}):
        await db.warehouses.insert_one({"id": GUDANG, "code": "UJI-RFIDD", "name": "Gudang Uji RFID-D", "active": True,
                                        "sharing_mode": "shared", "entity_ids": [], "site_id": SITUS,
                                        "roles": ["storage"]})
    dev = f"dev_rfidd_{uuid.uuid4().hex[:8]}"
    await db.rfid_devices.insert_one({"id": dev, "code": f"GATE-{dev[-8:].upper()}", "name": f"Gate Uji {dev}",
                                      "type": "gate", "direction": "out", "warehouse_id": GUDANG, "enabled": True,
                                      "status": "offline"})
    cfg = copy.deepcopy(FIXTURE)
    cfg.update(device_id=dev, warehouse_id=GUDANG, site_id=SITUS, config_version="rfidd-v1")
    cfg["logical_gates"][0].update(logical_gate_id="G1", warehouse_id=GUDANG, site_id=SITUS, direction="out",
                                   antenna_ids=["1", "2", "3"], completion_basis="document_session")
    r = await klien.put(f"/api/rfid/v2/ops/devices/{dev}/config", headers=kepala_admin, json=cfg)
    assert r.status_code == 200, r.text
    return {"id": dev, "version": "rfidd-v1"}


async def _ringkas(klien, h, dev) -> dict:
    r = await klien.get(f"/api/rfid/v2/ops/devices/{dev}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def _form(klien, h, dev):
    data = await _ringkas(klien, h, dev)
    return copy.deepcopy(data["radio"]["form"]), data["config_version"]


def _port(form, port):
    return next(p for p in form["ports"] if p["port"] == port)


async def _preview(klien, h, dev, body):
    return await klien.post(f"/api/rfid/v2/ops/devices/{dev}/radio/preview", headers=h, json=body)


async def _terbit(klien, h, dev, body):
    return await klien.post(f"/api/rfid/v2/ops/devices/{dev}/radio", headers=h, json=body)


async def _profil(db, dev) -> dict:
    d = await db.rfid_devices.find_one({"id": dev})
    row = await db.rfid_v2_configs.find_one({"device_id": dev, "config.config_version": d["v2_config_version"]})
    return row


# ---------------------------------------------------------------- isian form & pratinjau

async def test_RFIDD_U1_isian_form_dari_profil_terbit(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    data = await _ringkas(klien, kepala_admin, dev["id"])
    rd = data["radio"]
    f = rd["form"]
    assert f["supported"] is True and f["region_code"] == 63 and f["commissioned"] is True
    assert [(p["port"], p["enabled"], p["dbm"], p["position"]) for p in f["ports"]] == [
        ("1", True, 15, "atas"), ("2", True, 15, "kiri"), ("3", True, 15, "kanan"), ("4", False, None, "lainnya")]
    # tanpa radio.max_conducted_dbm → batas bawaan agent 16; gain/rugi kabel bawaan 12 dBi / 2 dB
    assert f["max_conducted_dbm"] == 16 and f["max_conducted_source"] == "bawaan"
    assert f["antenna_gain_dbi"] == 12 and f["cable_loss_db"] == 2
    assert f["antenna_connect_check"] == "block" and f["builtin_action"] == "block"
    lim = rd["limits"]
    assert lim["owner_max_dbm"] == 30 and lim["safe_cap_dbm"] == 16 and lim["eirp_hint_dbm"] == 26
    assert lim["regions"][0] == {"code": 63, "label": "Indonesia 920–923 MHz (terbukti uji meja)", "proven": True}
    assert all(r["proven"] is False for r in lim["regions"][1:])
    # profil awal aman: 15 dBm + 12 dBi − 2 dB = 25 dBm EIRP ≤ 26 → tanpa peringatan
    assert rd["review"]["warnings"] == [] and rd["review"]["eirp_max_dbm"] == 25
    assert rd["readback"]["state"] == "no_report"


async def test_RFIDD_U2_pratinjau_tidak_menyimpan_dan_menampilkan_perbedaan(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    form, base = await _form(klien, kepala_admin, dev["id"])
    _port(form, "2")["dbm"] = 14
    sebelum = await db.rfid_v2_configs.count_documents({"device_id": dev["id"]})
    r = await _preview(klien, kepala_admin, dev["id"], {"form": form, "base_version": base})
    assert r.status_code == 200, r.text
    j = r.json()
    assert re.fullmatch(r"GATE-[0-9A-F]{8}-r2-\d{14}", j["config_version"]), j["config_version"]
    berubah = {c["label"]: (c["old"], c["new"]) for c in j["changes"]["fields"]}
    # hanya daya port 2 + gain/rugi kabel (tetap 12/2 → tidak berubah) → satu bidang
    assert berubah == {"Port 2 daya (dBm)": ("15", "14")}, berubah
    assert j["needs_reason"] is False and j["review"]["warnings"] == []
    assert await db.rfid_v2_configs.count_documents({"device_id": dev["id"]}) == sebelum
    assert (await db.rfid_devices.find_one({"id": dev["id"]}))["v2_config_version"] == dev["version"]


async def test_RFIDD_U3_terbit_versi_baru_dengan_riwayat_dan_audit(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    form, base = await _form(klien, kepala_admin, dev["id"])
    _port(form, "4").update(enabled=True, dbm=12, position="lainnya")
    form["indicators"] = {"enabled": True, "green_output": 1, "yellow_output": 2, "red_output": 3, "buzzer_output": 0}
    r = await _terbit(klien, kepala_admin, dev["id"], {"form": form, "base_version": base})
    assert r.status_code == 200, r.text
    versi = r.json()["config_version"]
    assert (await db.rfid_devices.find_one({"id": dev["id"]}))["v2_config_version"] == versi
    row = await _profil(db, dev["id"])
    cfg = row["config"]
    prm, g = cfg["hardware_profile"]["parameters"], cfg["logical_gates"][0]
    assert g["antenna_ids"] == ["1", "2", "3", "4"] and prm["antenna_positions"]["4"] == "lainnya"
    assert prm["radio"]["antenna_power_dbm"] == {"1": 15, "2": 15, "3": 15, "4": 12}
    assert prm["radio"]["max_conducted_dbm"] == 16          # daya tertinggi 15 ≤ 16 → batas aman bawaan
    assert g["indicators"] == {"enabled": True, "active_high": True, "green_output": 1, "yellow_output": 2,
                               "red_output": 3, "buzzer_output": 0}
    assert prm["rf_estimate"] == {"antenna_gain_dbi": 12.0, "cable_loss_db": 2.0}
    assert "server_time" not in cfg and cfg["limits"] == FIXTURE["limits"]   # kunci lain tidak disentuh
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0, "id": 1, "name": 1})
    assert row["actor_id"] == admin["id"] and row["actor_name"] == admin["name"] and row["source"] == "form"
    assert row["based_on"] == dev["version"]
    [a] = await db.audit_logs.find({"action": AKSI, "entity_id": dev["id"], "source": "rfid_v2_radio_form"},
                                   {"_id": 0}).to_list(5)
    assert a["after"]["config_version"] == versi and a["before"]["config_version"] == dev["version"]
    labels = {c["label"]: (c["old"], c["new"]) for c in a["after"]["changes"]}
    assert labels["Port 4 aktif"] == ("tidak", "ya") and labels["Port 4 daya (dBm)"] == ("—", "12")
    assert labels["Indikator lampu & buzzer"] == ("tidak dipasang", "dipasang")
    assert labels["Buzzer (keluaran)"] == ("—", "tidak dipasang")


# ---------------------------------------------------------------- aturan radio pemilik

async def test_RFIDD_U4_di_atas_16_dbm_peringatan_eirp_dan_alasan_wajib(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    form, base = await _form(klien, kepala_admin, dev["id"])
    _port(form, "1")["dbm"] = 20
    body = {"form": form, "base_version": base}
    j = (await _preview(klien, kepala_admin, dev["id"], body)).json()
    kode = [w["code"] for w in j["review"]["warnings"]]
    # hitung tangan: batas = daya tertinggi 20 (> 16 → CAP_ABOVE_SAFE); port 1: 20 + 12 − 2 = 30 dBm EIRP > 26
    assert kode == ["CAP_ABOVE_SAFE", "POWER_ABOVE_SAFE"], kode
    p1 = next(p for p in j["review"]["ports"] if p["port"] == "1")
    assert p1 == {"port": "1", "dbm": 20, "eirp_dbm": 30.0, "above_safe": True, "above_hint": True}
    assert "≈ 30 dBm EIRP" in j["review"]["warnings"][1]["message"] and "MELEBIHI" in j["review"]["warnings"][1]["message"]
    assert j["needs_reason"] is True
    berubah = {c["label"]: (c["old"], c["new"]) for c in j["changes"]["fields"]}
    assert berubah == {"Port 1 daya (dBm)": ("15", "20"), "Batas daya konduksi (dBm)": ("16", "20")}
    r = await _terbit(klien, kepala_admin, dev["id"], body)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "REASON_REQUIRED", r.text
    r = await _terbit(klien, kepala_admin, dev["id"], {**body, "reason": "pendek"})          # 6 huruf < 10
    assert r.status_code == 400 and r.json()["detail"]["code"] == "REASON_REQUIRED"
    assert (await db.rfid_devices.find_one({"id": dev["id"]}))["v2_config_version"] == dev["version"]
    r = await _terbit(klien, kepala_admin, dev["id"], {**body, "reason": ALASAN})
    assert r.status_code == 200, r.text
    row = await _profil(db, dev["id"])
    radio_cfg = row["config"]["hardware_profile"]["parameters"]["radio"]
    assert radio_cfg["max_conducted_dbm"] == 20 and radio_cfg["antenna_power_dbm"]["1"] == 20
    assert row["reason"] == ALASAN
    [a] = await db.audit_logs.find({"action": AKSI, "entity_id": dev["id"], "source": "rfid_v2_radio_form"},
                                   {"_id": 0}).to_list(5)
    assert a["reason"] == ALASAN and a["after"]["warnings"] == ["CAP_ABOVE_SAFE", "POWER_ABOVE_SAFE"]
    assert a["after"]["max_conducted_dbm"] == 20 and a["before"]["max_conducted_dbm_effective"] == 16
    assert {"port": "1", "dbm": 20, "eirp_dbm": 30.0, "above_safe": True, "above_hint": True} in a["after"]["eirp"]
    # daya diturunkan lagi ke 15 → batas kembali 16 (batas yang dinaikkan tidak diwariskan), tanpa alasan
    form2, base2 = await _form(klien, kepala_admin, dev["id"])
    assert form2["max_conducted_dbm"] == 20
    _port(form2, "1")["dbm"] = 15
    r = await _terbit(klien, kepala_admin, dev["id"], {"form": form2, "base_version": base2})
    assert r.status_code == 200, r.text
    assert (await _profil(db, dev["id"]))["config"]["hardware_profile"]["parameters"]["radio"]["max_conducted_dbm"] == 16


async def test_RFIDD_U5_di_atas_30_dbm_ditolak_server_di_semua_jalur(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    form, base = await _form(klien, kepala_admin, dev["id"])
    _port(form, "1")["dbm"] = 31
    r = await _terbit(klien, kepala_admin, dev["id"], {"form": form, "base_version": base, "reason": ALASAN})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "INVALID_RADIO_FORM", r.text
    assert r.json()["detail"]["details"]["field"] == "ports.1.dbm"
    # 30 dBm = plafon pemilik: boleh dengan alasan; batas = 30; EIRP 30 + 12 − 2 = 40 dBm
    _port(form, "1")["dbm"] = 30
    j = (await _preview(klien, kepala_admin, dev["id"], {"form": form, "base_version": base})).json()
    assert next(p for p in j["review"]["ports"] if p["port"] == "1")["eirp_dbm"] == 40.0
    r = await _terbit(klien, kepala_admin, dev["id"], {"form": form, "base_version": base, "reason": ALASAN})
    assert r.status_code == 200, r.text
    cfg = copy.deepcopy((await _profil(db, dev["id"]))["config"])
    assert cfg["hardware_profile"]["parameters"]["radio"]["max_conducted_dbm"] == 30
    # unggah JSON (teknisi) dan PUT mentah: 31 / batas 33 ditolak validasi profil (ERP lebih ketat dari agent 0–33)
    base = (await db.rfid_devices.find_one({"id": dev["id"]}))["v2_config_version"]
    for cap, port in ((31, 31), (33, 30)):
        bad = copy.deepcopy(cfg)
        bad["hardware_profile"]["parameters"]["radio"].update(max_conducted_dbm=cap)
        bad["hardware_profile"]["parameters"]["radio"]["antenna_power_dbm"]["1"] = port
        r = await _terbit(klien, kepala_admin, dev["id"], {"config": bad, "base_version": base, "reason": ALASAN})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "INVALID_AGENT_PROFILE", r.text
        bad.update(config_version=f"rfidd-mentah-{cap}", server_time="2026-12-20T00:00:00Z")
        r = await klien.put(f"/api/rfid/v2/ops/devices/{dev['id']}/config", headers=kepala_admin,
                            json={"config": bad, "reason": ALASAN})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "INVALID_AGENT_PROFILE", r.text
    assert (await db.rfid_devices.find_one({"id": dev["id"]}))["v2_config_version"] == base


async def test_RFIDD_U6_region_dan_mode_peringatan_wajib_alasan(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    form, base = await _form(klien, kepala_admin, dev["id"])
    kasus = (
        ({"region_code": 2}, ["REGION_NOT_PROVEN"]),
        ({"antenna_connect_check": "warn"}, ["ANTENNA_CHECK_WARN"]),
        ({"builtin_action": "warn"}, ["BUILTIN_WARN"]),
        ({"builtin_action": "block_after_init"}, []),
        # 16 dBm dengan rugi kabel 0 dB: 16 + 12 − 0 = 28 dBm EIRP > 26 → peringatan walau ≤ batas aman
        ({"cable_loss_db": 0}, ["EIRP_ABOVE_HINT"] * 3),
    )
    for ubah, harap in kasus:
        f = {**copy.deepcopy(form), **ubah}
        if "cable_loss_db" in ubah:
            for p in f["ports"]:
                if p["enabled"]:
                    p["dbm"] = 16
        j = (await _preview(klien, kepala_admin, dev["id"], {"form": f, "base_version": base})).json()
        assert [w["code"] for w in j["review"]["warnings"]] == harap, (ubah, j)
        r = await _terbit(klien, kepala_admin, dev["id"], {"form": f, "base_version": base})
        if harap:
            assert r.status_code == 400 and r.json()["detail"]["code"] == "REASON_REQUIRED", (ubah, r.text)
        else:
            assert r.status_code == 200, r.text
            base = r.json()["config_version"]
    f = {**copy.deepcopy(form), "region_code": 99}
    r = await _preview(klien, kepala_admin, dev["id"], {"form": f, "base_version": base})
    assert r.status_code == 200 and r.json()["review"]["errors"][0]["code"] == "REGION_UNKNOWN"
    r = await _terbit(klien, kepala_admin, dev["id"], {"form": f, "base_version": base, "reason": ALASAN})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "REGION_UNKNOWN", r.text


async def test_RFIDD_U7_versi_aktif_berubah_409_dan_isian_buruk_400(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    form, base = await _form(klien, kepala_admin, dev["id"])
    r = await _terbit(klien, kepala_admin, dev["id"], {"form": form, "base_version": "versi-lain"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "CONFIG_CHANGED"
    for rusak, field in (
        (lambda f: f.update(ports=[{**p, "enabled": False} for p in f["ports"]]), "ports"),
        (lambda f: _port(f, "2").update(dbm="15"), "ports.2.dbm"),
        (lambda f: _port(f, "2").update(position="tengah"), "ports.2.position"),
        (lambda f: f.update(gen2={"query_session": 4, "query_target": 0, "start_q": None}), "gen2.query_session"),
        (lambda f: f.update(photo_eye={"enabled": True, "a": "GPI1", "b": "GPI1", "active_state": 1}), "photo_eye"),
        (lambda f: f.update(antenna_gain_dbi=25), "antenna_gain_dbi"),
    ):
        f = copy.deepcopy(form)
        rusak(f)
        r = await _preview(klien, kepala_admin, dev["id"], {"form": f, "base_version": base})
        assert r.status_code == 400 and r.json()["detail"]["details"]["field"] == field, (field, r.text)
    # photo-eye dipasang: A/B + aktif 1 + mode through_beam (gate satu arah)
    f = copy.deepcopy(form)
    f["photo_eye"] = {"enabled": True, "a": "GPI1", "b": "GPI2", "active_state": 1}
    f["gen2"] = {"query_session": 1, "query_target": 1, "start_q": 4}
    r = await _terbit(klien, kepala_admin, dev["id"], {"form": f, "base_version": base})
    assert r.status_code == 200, r.text
    cfg = (await _profil(db, dev["id"]))["config"]
    assert cfg["logical_gates"][0]["sensor_bindings"] == {"a": "GPI1", "b": "GPI2", "active_state": 1,
                                                          "mode": "through_beam"}
    assert cfg["hardware_profile"]["parameters"]["radio"]["gen2"] == {"query_session": 1, "query_target": 1, "start_q": 4}


# ---------------------------------------------------------------- unggah JSON, riwayat, pulihkan

async def test_RFIDD_U8_unggah_json_lewat_pratinjau_yang_sama(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    cfg = copy.deepcopy((await _profil(db, dev["id"]))["config"])
    cfg["logical_gates"][0]["passage_parameters"] = {"tail_ms": 1800}
    cfg["config_version"] = "versi-ketikan-teknisi"
    j = (await _preview(klien, kepala_admin, dev["id"], {"config": cfg, "base_version": dev["version"]})).json()
    assert j["mode"] == "config" and j["config_version"].startswith("GATE-")   # versi dibuat server
    assert j["changes"]["fields"] == []
    assert j["changes"]["technical"] == [{"path": "logical_gates.0.passage_parameters.tail_ms", "old": "—", "new": "1800"}]
    r = await _terbit(klien, kepala_admin, dev["id"], {"config": cfg, "base_version": dev["version"]})
    assert r.status_code == 200, r.text
    row = await _profil(db, dev["id"])
    assert row["source"] == "config" and row["config"]["config_version"] == r.json()["config_version"]
    # situs berbeda = agent terkunci → ditolak
    cfg2 = copy.deepcopy(row["config"])
    cfg2["site_id"] = "situs-lain"
    cfg2["logical_gates"][0]["site_id"] = "situs-lain"
    r = await _preview(klien, kepala_admin, dev["id"], {"config": cfg2, "base_version": r.json()["config_version"]})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "IDENTITY_CHANGED", r.text


async def test_RFIDD_U9_riwayat_versi_dan_pulihkan(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    form, base = await _form(klien, kepala_admin, dev["id"])
    _port(form, "3")["dbm"] = 10
    v2 = (await _terbit(klien, kepala_admin, dev["id"], {"form": form, "base_version": base})).json()["config_version"]
    _port(form, "3")["dbm"] = 20
    r = await _terbit(klien, kepala_admin, dev["id"], {"form": form, "base_version": v2, "reason": ALASAN})
    v3 = r.json()["config_version"]
    r = await klien.get(f"/api/rfid/v2/ops/devices/{dev['id']}/config-versions", headers=kepala_admin,
                        params={"limit": 2})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["total"] == 3 and [v["config_version"] for v in j["versions"]] == [v3, v2]
    top = j["versions"][0]
    assert top["active"] is True and top["reason"] == ALASAN and top["source_label"] == "Form pengaturan"
    assert top["summary"]["ports"][2] == {"port": "3", "dbm": 20, "position": "kanan"}
    assert {c["label"]: (c["old"], c["new"]) for c in top["changes"]}["Port 3 daya (dBm)"] == ("10", "20")
    assert j["versions"][1]["changes"] is not None    # dibanding versi awal (baris ke-3, di luar halaman)
    r = await klien.get(f"/api/rfid/v2/ops/devices/{dev['id']}/config-versions", headers=kepala_admin,
                        params={"skip": 2, "limit": 2})
    [awal] = r.json()["versions"]
    assert awal["config_version"] == dev["version"] and awal["changes"] is None
    assert awal["source_label"] == "Unggah JSON (teknisi)"
    # pulihkan versi awal = versi BARU berisi profil lama; alasan wajib; versi aktif tidak bisa dipulihkan
    body = {"restore": dev["version"], "base_version": v3}
    j = (await _preview(klien, kepala_admin, dev["id"], body)).json()
    assert j["needs_reason"] is True and j["restored_from"] == dev["version"]
    assert {c["label"] for c in j["changes"]["fields"]} >= {"Port 3 daya (dBm)", "Batas daya konduksi (dBm)"}
    r = await _terbit(klien, kepala_admin, dev["id"], body)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "REASON_REQUIRED"
    r = await _terbit(klien, kepala_admin, dev["id"], {**body, "reason": "kembali ke profil uji meja awal"})
    assert r.status_code == 200, r.text
    v4 = r.json()["config_version"]
    row = await _profil(db, dev["id"])
    awal_cfg = (await db.rfid_v2_configs.find_one({"device_id": dev["id"], "config.config_version": dev["version"]}))["config"]
    assert {**row["config"], "config_version": None} == {**awal_cfg, "config_version": None}
    assert row["restored_from"] == dev["version"] and row["source"] == "restore" and v4 not in (v2, v3)
    [a] = await db.audit_logs.find({"action": AKSI, "entity_id": dev["id"], "source": "rfid_v2_radio_restore"},
                                   {"_id": 0}).to_list(5)
    assert a["after"]["restored_from"] == dev["version"] and a["reason"] == "kembali ke profil uji meja awal"
    r = await _terbit(klien, kepala_admin, dev["id"], {"restore": v4, "base_version": v4, "reason": ALASAN})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "VERSION_ACTIVE"


# ---------------------------------------------------------------- baca-balik agent (telemetry)

def _telemetry(version, power_after, region_after=63, connected=None):
    steps = [{"item": "antenna_connect", "wanted": ["1", "2", "3"], "connected": connected or {"1": True, "2": True, "3": True},
              "missing": [k for k, v in (connected or {}).items() if not v], "mode": "block",
              "ok": all((connected or {"1": True}).values()), "blocks": False, "note": "x"},
             {"item": "power_cap", "wanted": 16, "ok": True},
             {"item": "region", "wanted": 63, "before": 2, "after": region_after, "ok": region_after == 63}]
    for port, after in power_after.items():
        steps.append({"item": f"power:{port}", "wanted": 15, "before": 30, "after": after, "ok": after == 15})
    return {"config_version": version, "radio_state": "ready", "event_id": "e1",
            "platform_health": {"mode": "device", "radio_setup": steps, "capture_halted": False}}


async def test_RFIDD_U10_nilai_aktual_dari_alat(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    # agent masih memakai versi lain → menunggu alat mengambil profil
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {
        "v2_telemetry": _telemetry("versi-lama", {"1": 15, "2": 15, "3": 15}), "v2_telemetry_at": "2026-12-20T03:00:00Z"}})
    rb = (await _ringkas(klien, kepala_admin, dev["id"]))["radio"]["readback"]
    assert rb["state"] == "pending" and rb["agent_version"] == "versi-lama" and rb["published_version"] == dev["version"]
    assert all(p["match"] is None for p in rb["ports"])
    # versi sama, semua cocok
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {
        "v2_telemetry": _telemetry(dev["version"], {"1": 15, "2": 15, "3": 15})}})
    rb = (await _ringkas(klien, kepala_admin, dev["id"]))["radio"]["readback"]
    assert rb["state"] == "ok" and rb["mismatches"] == [] and rb["region"]["match"] is True
    assert [(p["port"], p["requested"], p["installed"], p["ok"], p["connected"], p["match"]) for p in rb["ports"]] == [
        ("1", 15, 15, True, True, True), ("2", 15, 15, True, True, True), ("3", 15, 15, True, True, True)]
    assert rb["power_cap"] == 16
    # port 2 terpasang 14 dBm dan port 3 tidak tersambung → beda
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {
        "v2_telemetry": _telemetry(dev["version"], {"1": 15, "2": 14},
                                   connected={"1": True, "2": True, "3": False})}})
    rb = (await _ringkas(klien, kepala_admin, dev["id"]))["radio"]["readback"]
    assert rb["state"] == "mismatch"
    pesan = [m["message"] for m in rb["mismatches"]]
    assert "Port 2: diminta 15 dBm, terpasang 14 dBm." in pesan
    assert "Port 3: daya tidak dilaporkan alat." in pesan
    assert "Antena tidak terdeteksi tersambung di port 3." in pesan


# ---------------------------------------------------------------- izin

async def test_RFIDD_U11_izin_ubah_configure_lihat_wms_view(klien, db, kepala_admin, akun, sesi, peran_tanpa_acuan,
                                                           peran_manajer_kosong):
    dev = await _perangkat(db, klien, kepala_admin)
    form, base = await _form(klien, kepala_admin, dev["id"])
    body = {"form": form, "base_version": base}
    pengatur = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view", "scan"], "rfid_device": ["configure"]})))
    pelihat = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view", "scan"]})))
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    for h in (pelihat, kosong):
        assert (await _preview(klien, h, dev["id"], body)).status_code == 403
        assert (await _terbit(klien, h, dev["id"], body)).status_code == 403
    assert (await klien.get(f"/api/rfid/v2/ops/devices/{dev['id']}/config-versions", headers=kosong)).status_code == 403
    r = await klien.get(f"/api/rfid/v2/ops/devices/{dev['id']}/config-versions", headers=pelihat)
    assert r.status_code == 200 and r.json()["total"] == 1
    assert (await _preview(klien, pengatur, dev["id"], body)).status_code == 200
    r = await _terbit(klien, pengatur, dev["id"], body)
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- jalur PUT mentah & fungsi murni

async def test_RFIDD_U12_put_mentah_aturan_alasan_sama(klien, db, kepala_admin):
    dev = await _perangkat(db, klien, kepala_admin)
    cfg = copy.deepcopy((await _profil(db, dev["id"]))["config"])
    cfg.update(config_version="rfidd-mentah-warn", server_time="2026-12-20T00:00:00Z")
    cfg["hardware_profile"]["parameters"]["agent_tuning"] = {"antenna_connect_check": "warn"}
    url = f"/api/rfid/v2/ops/devices/{dev['id']}/config"
    r = await klien.put(url, headers=kepala_admin, json=cfg)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "REASON_REQUIRED", r.text
    r = await klien.put(url, headers=kepala_admin, json={"config": cfg, "reason": ALASAN})
    assert r.status_code == 200, r.text
    [a] = await db.audit_logs.find({"action": AKSI, "entity_id": dev["id"], "after.config_version": "rfidd-mentah-warn"},
                                   {"_id": 0}).to_list(5)
    assert a["reason"] == ALASAN and a["after"]["warnings"] == ["ANTENNA_CHECK_WARN"]
    assert {c["label"]: c["new"] for c in a["after"]["changes"]}["Cek sambungan antena"] == "Peringatan saja"
    assert a["before"]["config_version"] == dev["version"]


async def test_RFIDD_U13_batas_turunan_dan_eirp():
    # batas lama 16 (bawaan) · daya 15 → 16; daya 22 → 22; batas lama 25 · daya 15 → 16 (tidak diwariskan);
    # batas lama 14 (sengaja rendah) · daya 12 → 14; daya 15 → 15
    assert radio.derived_cap(16, [15, 15]) == 16 and radio.derived_cap(16, [22, 10]) == 22
    assert radio.derived_cap(25, [15]) == 16 and radio.derived_cap(14, [12]) == 14 and radio.derived_cap(14, [15]) == 15
    assert radio.eirp(16, 12, 2) == 26 and radio.eirp(30, 12, 0) == 42 and radio.eirp(None, 12, 2) is None
    # profil ganjil tidak melempar; bukan profil agent U300 (agent menolaknya, tidak memancar) → tidak dinilai
    for ganjil in ({}, None, {"hardware_profile": {"parameters": {"radio": "x"}}, "logical_gates": "x"}):
        f = radio.form_of(ganjil)
        assert f["region_code"] is None and [p["port"] for p in f["ports"]] == ["1", "2", "3", "4"]
        assert radio.review(ganjil)["errors"] == [] and radio.review(ganjil)["supported"] is False
    u300 = {"hardware_profile": {"parameters": {"agent_profile": "kn-u300-v1", "radio": {"region_code": None}}}}
    assert radio.review(u300)["errors"][0]["code"] == "REGION_UNKNOWN"
