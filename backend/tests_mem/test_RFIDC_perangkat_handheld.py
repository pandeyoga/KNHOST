"""RFID-C — layar "Perangkat handheld" (C5), rancangan paket C 20 Des 2026 (`docs/superpowers/specs/
2026-12-20-paket-rfid-abcd-design.md`): daftar dengan status dari UMUR DETAK (bukan label tersimpan), area/gudang,
operator, versi aplikasi, batch terakhir, versi profil ERP vs yang terakhir diambil alat; daftarkan → QR sekali tampil;
ganti kunci; cabut (alasan, kunci dibuang, sesi operator ditutup); aktifkan kembali (butuh QR baru); izin.

    python -m pytest backend/tests_mem/test_RFIDC_perangkat_handheld.py -n 0 -q
"""
import datetime
import json
import uuid

import pytest

pytestmark = pytest.mark.anyio

SITE = "site_uji_rfidc"
GUDANG = "wh_uji_rfidc"
GUDANG_LAIN = "wh_uji_rfidc2"


@pytest.fixture(scope="module")
async def gudang(db):
    """Fixture (disisipkan langsung): satu area berisi GUDANG + satu gudang lain tanpa area."""
    await db.warehouse_sites.insert_one({"id": SITE, "code": "AUC", "name": "Area Uji C"})
    await db.warehouses.insert_many([
        {"id": GUDANG, "code": "RFC", "name": "Gudang Uji C", "site_id": SITE, "active": True, "sharing_mode": "shared"},
        {"id": GUDANG_LAIN, "code": "RFC2", "name": "Gudang Uji C2", "active": True, "sharing_mode": "shared"}])
    return GUDANG


def _kode(awal: str = "C5-RFC") -> str:
    return f"{awal}-{uuid.uuid4().hex[:6].upper()}"


async def _daftar(klien, kepala, kode: str, **kw):
    return await klien.post("/api/handheld/devices", headers=kepala,
                            json={"name": f"C5 {kode}", "warehouse_id": GUDANG, "code": kode, **kw})


async def _baru(klien, kepala, **kw) -> dict:
    r = await _daftar(klien, kepala, _kode(), **kw)
    assert r.status_code == 200, r.text
    return r.json()


async def _daftar_alat(klien, kepala, **params) -> dict:
    r = await klien.get("/api/handheld/devices", headers=kepala, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def _baris(klien, kepala, dev_id: str, **params) -> dict:
    j = await _daftar_alat(klien, kepala, **params)
    rows = [d for d in j["devices"] if d["id"] == dev_id]
    assert len(rows) == 1, f"{dev_id} tidak ada di daftar"
    return rows[0]


async def _config(klien, key: str, versi: str = ""):
    return await klien.get("/api/handheld/device/config", headers={"X-Device-Key": key},
                           params={"app_version": versi} if versi else None)


# ── Daftarkan → QR sekali tampil ─────────────────────────────────────────────────────────────────────────────────
async def test_RFIDC_U1_daftar_qr_sekali_kunci_tidak_tersimpan(klien, kepala_admin, db, gudang):
    kode = _kode()
    r = await _daftar(klien, kepala_admin, kode, base_url="https://erp.uji.id/")
    assert r.status_code == 200, r.text
    j = r.json()
    dev, key = j["device"], j["api_key"]
    assert j["shown_once"] is True and key.startswith("dk_")
    # Isi QR = yang dibaca ProvisionActivity C5 (kn=c72, url tanpa "/" akhir, key).
    assert json.loads(j["provisioning"]["qr_text"]) == {"kn": "c72", "v": 1, "url": "https://erp.uji.id",
                                                        "device_id": dev["id"], "code": kode, "key": key}
    doc = await db.rfid_devices.find_one({"id": dev["id"]}, {"_id": 0})
    assert "api_key" not in doc and doc["api_key_hash"] != key, "kunci hanya hash di DB"
    assert key not in json.dumps(doc, default=str)
    jejak = await db.audit_logs.find({"entity_id": dev["id"]}, {"_id": 0}).to_list(50)
    assert any(a["action"] == "handheld_device_created" for a in jejak)
    assert key not in json.dumps(jejak, default=str), "kunci tidak masuk jejak audit"
    daftar = await _daftar_alat(klien, kepala_admin)
    assert key not in json.dumps(daftar) and "qr_text" not in json.dumps(daftar), "daftar tidak pernah membawa kunci/QR"
    row = next(d for d in daftar["devices"] if d["id"] == dev["id"])
    assert (row["scope_level"], row["site_name"], row["warehouse_code"], row["warehouse_name"]) == \
        ("site", "Area Uji C", "RFC", "Gudang Uji C")


async def test_RFIDC_U2_alamat_server_salah_ditolak_sebelum_kunci(klien, kepala_admin, db, gudang):
    kode = _kode()
    r = await _daftar(klien, kepala_admin, kode, base_url="erp.uji.id")
    assert r.status_code == 400, r.text
    assert r.json()["detail"]["code"] == "BASE_URL_INVALID"
    assert await db.rfid_devices.count_documents({"code": kode}) == 0, "perangkat tidak dibuat"
    j = await _baru(klien, kepala_admin)
    r = await klien.post(f"/api/handheld/devices/{j['device']['id']}/rotate-key", headers=kepala_admin,
                         params={"base_url": "ftp://erp.uji.id"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "BASE_URL_INVALID"
    assert (await _config(klien, j["api_key"])).status_code == 200, "kunci lama tetap hidup (tidak diganti)"


# ── Status dari umur detak ───────────────────────────────────────────────────────────────────────────────────────
async def test_RFIDC_U3_status_dari_umur_detak_bukan_label(klien, kepala_admin, db, gudang):
    j = await _baru(klien, kepala_admin)
    did, key = j["device"]["id"], j["api_key"]
    daftar = await _daftar_alat(klien, kepala_admin)
    assert daftar["stale_after_sec"] == 300 and daftar["server_time"]
    row = next(d for d in daftar["devices"] if d["id"] == did)
    assert (row["effective_status"], row["heartbeat_age_sec"], row["profile_seen"], row["app_version"]) == \
        ("never", None, None, None), "alat baru: belum pernah tersambung, profil belum dilaporkan"
    assert (await _config(klien, key, "0.4.0")).status_code == 200
    row = await _baris(klien, kepala_admin, did)
    assert row["effective_status"] == "online" and 0 <= row["heartbeat_age_sec"] < 60
    assert row["app_version"] == "0.4.0"
    assert row["profile_seen"]["version"] == row["profile_version"] and row["profile_seen"]["at"]
    # Detak 10 menit lalu: `status` tersimpan tetap "online", layar harus "tidak melapor" (ambang 300 dtk).
    lama = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=10)).isoformat()
    await db.rfid_devices.update_one({"id": did}, {"$set": {"last_heartbeat": lama}})
    row = await _baris(klien, kepala_admin, did)
    assert (row["status"], row["effective_status"]) == ("online", "offline")
    assert row["heartbeat_age_sec"] >= 600


async def test_RFIDC_U4_profil_radio_diubah_alat_belum_mengambil(klien, kepala_admin, gudang):
    j = await _baru(klien, kepala_admin)
    did, key = j["device"]["id"], j["api_key"]
    await _config(klien, key)
    r = await klien.put(f"/api/handheld/devices/{did}/profile", headers=kepala_admin,
                        json={"profile": {"rfid": {"range": {"outbound_so": {"near": 6}}}}})
    assert r.status_code == 200, r.text
    row = await _baris(klien, kepala_admin, did)
    assert row["profile_version"] != row["profile_seen"]["version"], "ERP sudah berubah, alat belum mengambil"
    cfg = (await _config(klien, key)).json()
    row = await _baris(klien, kepala_admin, did)
    assert row["profile_seen"]["version"] == row["profile_version"] == cfg["profile_version"]


async def test_RFIDC_U5_operator_dan_batch_terakhir(klien, kepala_admin, db, gudang):
    """Fixture (disisipkan langsung): sesi operator terbuka + dua jejak batch; yang tampil = batch terbaru."""
    j = await _baru(klien, kepala_admin)
    did = j["device"]["id"]
    await db.handheld_operator_sessions.insert_one({"id": f"hos_{uuid.uuid4().hex[:8]}", "device_id": did,
                                                    "user_name": "Sari", "started_at": "2026-12-20T08:02:00+07:00",
                                                    "last_seen_at": "2026-12-20T10:41:00+07:00", "ended_at": None})
    for menit, preset, dbm in ((30, "far", 30), (41, "near", 8)):
        await db.handheld_requests.insert_one({
            "_id": f"{did}:batch:{uuid.uuid4().hex}", "scope": "batch", "device_id": did, "type": "batch",
            "kind": "outbound_so", "range_preset": preset, "power_dbm": dbm, "reads_count": 12,
            "created_at": f"2026-12-20T10:{menit}:00+07:00"})
    row = await _baris(klien, kepala_admin, did)
    assert row["operator"]["user_name"] == "Sari" and row["operator"]["started_at"] == "2026-12-20T08:02:00+07:00"
    assert row["last_batch"] == {"at": "2026-12-20T10:41:00+07:00", "kind": "outbound_so", "kind_label": "Keluar · SO",
                                 "range_preset": "near", "power_dbm": 8, "reads_count": 12}


# ── Ganti kunci, cabut, aktifkan kembali ─────────────────────────────────────────────────────────────────────────
async def test_RFIDC_U6_ganti_kunci_kunci_lama_mati(klien, kepala_admin, db, gudang):
    j = await _baru(klien, kepala_admin)
    did, lama = j["device"]["id"], j["api_key"]
    r = await klien.post(f"/api/handheld/devices/{did}/rotate-key", headers=kepala_admin,
                         params={"base_url": "http://192.168.1.10:8001"})
    assert r.status_code == 200, r.text
    baru = r.json()["api_key"]
    assert baru != lama
    assert json.loads(r.json()["provisioning"]["qr_text"])["key"] == baru
    assert json.loads(r.json()["provisioning"]["qr_text"])["url"] == "http://192.168.1.10:8001"
    assert (await _config(klien, lama)).status_code == 401, "kunci lama langsung mati"
    assert (await _config(klien, baru)).status_code == 200
    jejak = await db.audit_logs.find({"entity_id": did, "action": "rfid_device_key_issued"}, {"_id": 0}).to_list(10)
    assert jejak and baru not in json.dumps(jejak, default=str)
    r = await klien.post("/api/handheld/devices/hhd_tidak_ada/rotate-key", headers=kepala_admin)
    assert r.status_code == 404


async def test_RFIDC_U7_cabut_alasan_kunci_dibuang_sesi_ditutup(klien, kepala_admin, db, gudang):
    j = await _baru(klien, kepala_admin)
    did, key = j["device"]["id"], j["api_key"]
    await db.handheld_operator_sessions.insert_one({"id": f"hos_{uuid.uuid4().hex[:8]}", "device_id": did,
                                                    "user_name": "Budi", "started_at": "2026-12-20T08:00:00+07:00",
                                                    "ended_at": None})
    r = await klien.post(f"/api/handheld/devices/{did}/revoke", headers=kepala_admin, json={"reason": " abc "})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "REASON_REQUIRED"
    r = await klien.post(f"/api/handheld/devices/{did}/revoke", headers=kepala_admin, json={"reason": "unit hilang"})
    assert r.status_code == 200, r.text
    assert r.json()["effective_status"] == "revoked"
    doc = await db.rfid_devices.find_one({"id": did}, {"_id": 0})
    assert doc["enabled"] is False and "api_key_hash" not in doc and doc["revoked_reason"] == "unit hilang"
    ops = await db.handheld_operator_sessions.find({"device_id": did}, {"_id": 0}).to_list(5)
    assert [o["end_reason"] for o in ops] == ["perangkat dicabut"] and ops[0]["ended_at"]
    assert (await _config(klien, key)).status_code == 401, "kunci yang dibuang tidak dikenal lagi"
    row = await _baris(klien, kepala_admin, did)
    assert (row["effective_status"], row["enabled"], row["has_api_key"], row["operator"]) == ("revoked", False, False, None)
    assert row["revoked_reason"] == "unit hilang" and row["revoked_by"] and row["revoked_at"]
    a = await db.audit_logs.find_one({"entity_id": did, "action": "handheld_device_revoked"}, {"_id": 0})
    assert a and a.get("reason") == "unit hilang"


async def test_RFIDC_U8_aktifkan_kembali_butuh_qr_baru(klien, kepala_admin, gudang):
    j = await _baru(klien, kepala_admin)
    did = j["device"]["id"]
    assert (await klien.post(f"/api/handheld/devices/{did}/revoke", headers=kepala_admin,
                             json={"reason": "unit rusak"})).status_code == 200
    r = await klien.post(f"/api/handheld/devices/{did}/enable", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert r.json()["needs_new_key"] is True and r.json()["effective_status"] == "no_key"
    assert (await _baris(klien, kepala_admin, did))["effective_status"] == "no_key"
    r = await klien.post(f"/api/handheld/devices/{did}/rotate-key", headers=kepala_admin)
    assert r.status_code == 200, r.text
    baru = r.json()["api_key"]
    assert (await _config(klien, baru)).status_code == 200
    row = await _baris(klien, kepala_admin, did)
    assert (row["effective_status"], row["revoked_at"], row["has_api_key"]) == ("online", None, True)


# ── Izin (02_STANDAR §3) & saringan gudang ───────────────────────────────────────────────────────────────────────
async def test_RFIDC_U9_izin_lihat_atur_cabut(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong,
                                              gudang):
    j = await _baru(klien, kepala_admin)
    did = j["device"]["id"]
    lihat = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view"]}, label="TA RFIDC lihat")))
    cabut = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view"], "rfid_device": ["revoke"]},
                                                          label="TA RFIDC cabut")))
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    assert (await klien.get("/api/handheld/devices", headers=lihat)).status_code == 200
    assert (await klien.get("/api/handheld/devices", headers=kosong)).status_code == 403
    for kepala in (lihat, cabut):
        assert (await _daftar(klien, kepala, _kode())).status_code == 403
        assert (await klien.post(f"/api/handheld/devices/{did}/rotate-key", headers=kepala)).status_code == 403
        assert (await klien.post(f"/api/handheld/devices/{did}/enable", headers=kepala)).status_code == 403
    assert (await klien.post(f"/api/handheld/devices/{did}/revoke", headers=lihat,
                             json={"reason": "unit hilang"})).status_code == 403
    r = await klien.post(f"/api/handheld/devices/{did}/revoke", headers=cabut, json={"reason": "unit hilang"})
    assert r.status_code == 200, r.text


async def test_RFIDC_U10_saringan_gudang(klien, kepala_admin, gudang):
    di_sini = await _baru(klien, kepala_admin)
    r = await klien.post("/api/handheld/devices", headers=kepala_admin,
                         json={"name": "C5 lain", "warehouse_id": GUDANG_LAIN, "code": _kode(), "scope_level": "warehouse"})
    assert r.status_code == 200, r.text
    lain = r.json()["device"]["id"]
    ids = {d["id"] for d in (await _daftar_alat(klien, kepala_admin, warehouse_id=GUDANG))["devices"]}
    assert di_sini["device"]["id"] in ids and lain not in ids
    row = await _baris(klien, kepala_admin, lain, warehouse_id=GUDANG_LAIN)
    assert (row["scope_level"], row["site_name"]) == ("warehouse", None)
