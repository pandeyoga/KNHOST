"""PREP-G — registri perangkat handheld C72 (admin): buat, terbitkan/rotasi key, cabut, aktifkan, profil, jejak pakai.

Memakai registri yang sudah ada (`rfid_devices`, `rfid_service.create_device`, `rfid_ingest_service.ensure_api_key`) —
key hanya tampil SEKALI (hash SHA-256 di DB). Field tambahan khusus handheld:
  `handheld_scope_level` ("site" bawaan = semua gudang di site gudang perangkat · "warehouse" = gudangnya saja),
  `handheld_profile` (penimpa profil bawaan, lihat `handheld_core.DEFAULT_PROFILE`), `revoked_at/by/reason`,
  `handheld_profile_seen` {version, at} (RFID-C — versi profil yang terakhir diambil alat lewat `GET /device/config`).

RFID-C (layar "Perangkat handheld", rancangan paket C 20 Des 2026): `effective_status` dihitung dari UMUR DETAK
terakhir (ambang `rfid_incident_service.HEARTBEAT_STALE_SECONDS`, sama dengan panel Keamanan RFID), bukan dari
`status` tersimpan yang tidak pernah basi (audit-ux-reader H12).
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core_utils import now_iso
from db import db
from services.handheld_core import KINDS, OPS, err, parse_ts, profile_of, validate_profile, digest

SCOPE_LEVELS = ("site", "warehouse")
_BASE_URL = re.compile(r"^https?://[^\s/?#]+(?:/[^\s?#]*)?$", re.I)


def stale_after_sec() -> int:
    from services.rfid_incident_service import HEARTBEAT_STALE_SECONDS   # satu ambang untuk semua layar perangkat
    return int(HEARTBEAT_STALE_SECONDS)


def effective_status(d: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, Any]:
    """Status yang jujur untuk layar: dicabut / nonaktif / tanpa kunci / belum pernah tersambung / tersambung (detak
    ≤ ambang) / tidak melapor. `heartbeat_age_sec` = umur detak pada `now` (layar menambah waktu sejak dimuat)."""
    now = now or datetime.now(timezone.utc)
    hb = parse_ts(d.get("last_heartbeat"))
    age = max(0, int((now - hb).total_seconds())) if hb else None
    if d.get("enabled") is False:
        code = "revoked" if d.get("revoked_at") else "disabled"
    elif not (d.get("api_key_hash") or d.get("api_key")):
        code = "no_key"
    elif age is None:
        code = "never"
    else:
        code = "online" if age <= stale_after_sec() else "offline"
    return {"effective_status": code, "heartbeat_age_sec": age}


def _public(d: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, Any]:
    from services.rfid_service import public_device
    out = public_device(d)
    prof = profile_of(d)
    # DS-T20 — `profile` = profil efektif (bawaan ⊕ penimpa) agar layar "Radio C5" menampilkan nilai yang berlaku.
    out.update({"scope_level": d.get("handheld_scope_level") or "site", "profile_version": digest(prof)[:16],
                "profile_overrides": d.get("handheld_profile") or {}, "profile": prof,
                "app_version": d.get("handheld_app_version"),
                "profile_seen": d.get("handheld_profile_seen") or None,
                "revoked_at": d.get("revoked_at"), "revoked_by": d.get("revoked_by"),
                "revoked_reason": d.get("revoked_reason"), **effective_status(d, now)})
    return out


def clean_base_url(raw: Optional[str]) -> str:
    """Alamat server di QR (dipakai C5 apa adanya + `/api/handheld/...`): kosong = bawaan server, selain itu wajib
    http(s)://host[/jalur] — diperiksa SEBELUM kunci dibuat/diganti (kunci lama tidak mati karena salah ketik alamat)."""
    url = (raw or "").strip().rstrip("/")
    if url and not _BASE_URL.match(url):
        raise err(400, "BASE_URL_INVALID", "Alamat server harus diawali http:// atau https:// (mis. https://erp.contoh.id).")
    return url


async def _get(device_id: str) -> Dict[str, Any]:
    d = await db.rfid_devices.find_one({"id": device_id, "type": "handheld"}, {"_id": 0})
    if not d:
        raise err(404, "DEVICE_NOT_FOUND", "Perangkat handheld tidak ditemukan.")
    return d


def provisioning_payload(device: Dict[str, Any], key: str, base_url: str = "") -> Dict[str, Any]:
    """Isi QR provisioning (dipindai C72 di layar Provisioning). Berisi device key → tampilkan sekali, jangan disimpan."""
    url = (base_url or os.environ.get("PUBLIC_API_URL") or os.environ.get("PUBLIC_APP_URL") or "").rstrip("/")
    body = {"kn": "c72", "v": 1, "url": url, "device_id": device["id"], "code": device.get("code"), "key": key}
    return {"qr_text": json.dumps(body, separators=(",", ":")), "url_note": "Periksa alamat server (url) sebelum dipindai."}


async def _warehouse_info(wid: Optional[str], cache: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    if not wid:
        return {}
    if wid not in cache:
        wh = await db.warehouses.find_one({"id": wid}, {"_id": 0, "code": 1, "name": 1, "site_id": 1}) or {}
        site = await db.warehouse_sites.find_one({"id": wh["site_id"]}, {"_id": 0, "name": 1}) if wh.get("site_id") else None
        cache[wid] = {"warehouse_code": wh.get("code"), "site_id": wh.get("site_id"), "site_name": (site or {}).get("name")}
    return cache[wid]


async def list_devices(warehouse_filter: Any = None) -> List[Dict[str, Any]]:
    """`warehouse_filter` = nilai saringan `warehouse_id` (id tunggal, `{"$in": …}`/`{"$nin": …}` dari cakupan lokasi
    `location_scope.warehouse_filter`, atau None = semua). RFID-C: tiap baris membawa gudang/area, operator yang sedang
    masuk, batch terakhir (jenis tugas, preset & dBm yang dipakai alat), versi profil ERP vs yang terakhir diambil alat."""
    q: Dict[str, Any] = {"type": "handheld"}
    if warehouse_filter is not None:
        q["warehouse_id"] = warehouse_filter
    rows = await db.rfid_devices.find(q, {"_id": 0}).sort("code", 1).to_list(500)
    now, cache = datetime.now(timezone.utc), {}
    # Review A–D M-12 — operator yang masuk & batch terakhir semua perangkat dalam DUA kueri `$in` (dulu 2 per perangkat).
    ids = [d["id"] for d in rows]
    ops: Dict[str, Dict[str, Any]] = {}
    lasts: Dict[str, Dict[str, Any]] = {}
    if ids:
        async for o in db[OPS].find({"device_id": {"$in": ids}, "ended_at": None},
                                    {"_id": 0, "device_id": 1, "user_name": 1, "started_at": 1, "last_seen_at": 1,
                                     "app_version": 1}).sort("started_at", -1):
            ops.setdefault(o.pop("device_id"), o)
        # batch terakhir per perangkat: urut indeks `hh_req_device` (device_id, created_at −1) lalu `$first` per perangkat
        async for b in db.handheld_requests.aggregate([
                {"$match": {"device_id": {"$in": ids}, "scope": "batch"}},
                {"$sort": {"device_id": 1, "created_at": -1}},
                {"$group": {"_id": "$device_id", "created_at": {"$first": "$created_at"}, "kind": {"$first": "$kind"},
                            "range_preset": {"$first": "$range_preset"}, "power_dbm": {"$first": "$power_dbm"},
                            "reads_count": {"$first": "$reads_count"}}}]):
            lasts[b.pop("_id")] = b
    out = []
    for d in rows:
        op = ops.get(d["id"])
        last = lasts.get(d["id"])
        batch = None
        if last:
            batch = {"at": last.get("created_at"), "kind": last.get("kind"),
                     "kind_label": (KINDS.get(last.get("kind") or "") or {}).get("label"),
                     "range_preset": last.get("range_preset"), "power_dbm": last.get("power_dbm"),
                     "reads_count": last.get("reads_count")}
        out.append({**_public(d, now), **await _warehouse_info(d.get("warehouse_id"), cache), "operator": op,
                    "last_batch": batch, "last_batch_at": (last or {}).get("created_at")})
    return out


async def create(payload: Dict[str, Any], actor: str) -> Dict[str, Any]:
    from services import rfid_ingest_service as ing
    from services import rfid_service as rfid
    level = payload.get("scope_level") or "site"
    if level not in SCOPE_LEVELS:
        raise err(400, "SCOPE_LEVEL_INVALID", "scope_level harus 'site' atau 'warehouse'.")
    base_url = clean_base_url(payload.get("base_url"))
    prof = validate_profile(payload.get("profile") or {})
    dev = await rfid.create_device({"code": payload.get("code"), "name": payload["name"], "type": "handheld",
                                    "warehouse_id": payload["warehouse_id"], "location": payload.get("location")}, actor)
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {"handheld_scope_level": level, "handheld_profile": prof,
                                                                  "enabled": True}})
    key = await ing.ensure_api_key(dev["id"])
    full = await _get(dev["id"])
    return {"device": _public(full), "api_key": key["api_key"], "shown_once": True,
            "provisioning": provisioning_payload(full, key["api_key"], base_url)}


async def rotate_key(device_id: str, base_url: str = "") -> Dict[str, Any]:
    from services import rfid_ingest_service as ing
    base_url = clean_base_url(base_url)
    d = await _get(device_id)
    key = await ing.ensure_api_key(device_id, regenerate=True)
    await db.rfid_devices.update_one({"id": device_id}, {"$unset": {"revoked_at": "", "revoked_by": "", "revoked_reason": ""}})
    return {"device": _public(await _get(device_id)), "api_key": key["api_key"], "shown_once": True,
            "provisioning": provisioning_payload(d, key["api_key"], base_url)}


async def revoke(device_id: str, reason: str, actor: str) -> Dict[str, Any]:
    """Cabut: perangkat nonaktif + key dibuang (key lama tidak bisa dipakai lagi walau diaktifkan) + sesi operator ditutup."""
    if len((reason or "").strip()) < 5:
        raise err(400, "REASON_REQUIRED", "Alasan pencabutan minimal 5 karakter (mis. 'unit hilang').")
    await _get(device_id)
    now = now_iso()
    await db.rfid_devices.update_one({"id": device_id}, {"$set": {"enabled": False, "status": "offline", "disabled_at": now,
                                                                  "revoked_at": now, "revoked_by": actor,
                                                                  "revoked_reason": reason.strip()[:300]},
                                                         "$unset": {"api_key_hash": "", "api_key": ""}})
    await db[OPS].update_many({"device_id": device_id, "ended_at": None}, {"$set": {"ended_at": now, "end_reason": "perangkat dicabut"}})
    return _public(await _get(device_id))


async def enable(device_id: str) -> Dict[str, Any]:
    d = await _get(device_id)
    await db.rfid_devices.update_one({"id": device_id}, {"$set": {"enabled": True}, "$unset": {"disabled_at": ""}})
    out = _public(await _get(device_id))
    out["needs_new_key"] = not bool(d.get("api_key_hash"))
    return out


async def set_profile(device_id: str, profile: Optional[Dict[str, Any]], scope_level: Optional[str]) -> Dict[str, Any]:
    await _get(device_id)
    upd: Dict[str, Any] = {"updated_at": now_iso()}
    if profile is not None:   # DS-T20 — batas radio per mode (spec §14) diperiksa di `validate_profile`
        upd["handheld_profile"] = validate_profile(profile)
    if scope_level is not None:
        if scope_level not in SCOPE_LEVELS:
            raise err(400, "SCOPE_LEVEL_INVALID", "scope_level harus 'site' atau 'warehouse'.")
        upd["handheld_scope_level"] = scope_level
    await db.rfid_devices.update_one({"id": device_id}, {"$set": upd})
    d = await _get(device_id)
    return {**_public(d), "profile": profile_of(d)}


async def activity(device_id: str, limit: int = 50) -> Dict[str, Any]:
    """Jejak siapa-perangkat-apa: sesi operator + permintaan (batch/selesai/tulis tag) terbaru."""
    d = await _get(device_id)
    n = max(1, min(int(limit or 50), 200))
    ops = await db[OPS].find({"device_id": device_id}, {"_id": 0}).sort("started_at", -1).to_list(n)
    reqs = await db.handheld_requests.find({"device_id": device_id}, {"_id": 0, "reads": 0, "result.items": 0}
                                           ).sort("created_at", -1).to_list(n)
    writes = await db.handheld_tag_writes.find({"device_id": device_id}, {"_id": 0}).sort("created_at", -1).to_list(n)
    return {"device": _public(d), "operator_sessions": ops, "requests": reqs, "tag_writes": writes}
