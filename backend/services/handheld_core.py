"""PREP-G — inti API handheld Chainway C72: identitas perangkat + sesi operator + cakupan lokasi + profil.

Dua identitas WAJIB untuk setiap pekerjaan (spesifikasi Kubus 02 §2.3/§5.1):
  * PERANGKAT — header ``X-Device-Key`` (per unit, `rfid_devices.type == "handheld"`, terikat gedung/site, bisa dicabut:
    `enabled=false` atau key dicabut). Memakai `rfid_ingest_service.authenticate` (hash SHA-256 yang sama dengan gate).
  * PENGGUNA — sesi ERP biasa (``Authorization: Bearer``) → izin per jenis tugas + cakupan lokasi pengguna
    (`location_scope.warehouse_ids_for`).
Cakupan gudang efektif = gudang perangkat (seluruh gudang di site perangkat, atau hanya gudangnya bila
`handheld_scope_level == "warehouse"`) ∩ lokasi kerja pengguna. Badan usaha: seluruh PT yang ditugaskan ke pengguna
(gedung dipakai bersama semua PT — K-GDG-07; tiap dokumen tetap dicek pemiliknya oleh layanan asal).

Sesi operator (`handheld_operator_sessions`) mencatat siapa memakai perangkat mana kapan. Login di perangkat menutup
sesi operator lama perangkat itu ("ganti operator"); bukti yang ditangkap operator lama tetap miliknya (batch membawa
`operator_session_id` + `user_id` dan ditolak bila token pengguna lain mengirimnya).
"""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, Request

from core_utils import new_id, now_iso
from db import db

API_VERSION = "1.0"
MIN_APP_VERSION = "0.1.0"
OPS = "handheld_operator_sessions"

# Jenis tugas (keputusan pemilik: dibedakan jelas). Izin = izin endpoint web asal yang dibungkus (tidak dilonggarkan).
KINDS: Dict[str, Dict[str, Any]] = {
    "putaway_in": {"label": "Masuk · Putaway", "hint": "Tiba Putaway Order per trip", "perm": ("wms", "update"),
                   "complete": False, "order": 1},
    "outbound_so": {"label": "Keluar · SO", "hint": "Final Loading Check per SO & gudang", "perm": ("wms", "update"),
                    "complete": True, "order": 2},
    "outbound_sample": {"label": "Keluar · Sampel", "hint": "Final Loading Check pesanan sampel", "perm": ("wms", "update"),
                        "complete": True, "order": 3},
    "transfer_in": {"label": "Transfer masuk", "hint": "Terima roll transfer gudang", "perm": ("transfer", "update"),
                    "complete": False, "order": 4},
    "cutting": {"label": "Potong sampel", "hint": "Pindai roll induk lalu potong", "perm": ("wms", "scan"),
                "complete": False, "order": 5},
    "cycle_count": {"label": "Stock Opname RFID", "hint": "Sapu RFID per gudang", "perm": ("wms", "scan"),
                    "complete": True, "order": 6},
    "print_verify": {"label": "Verifikasi cetak", "hint": "Cocokkan EPC label tercetak", "perm": ("wms", "scan"),
                     "complete": True, "order": 7},
    "registration": {"label": "Daftar Awal", "hint": "Pendaftaran ulang roll fisik + tulis tag", "perm": ("inventory", "cycle_count"),
                     "complete": False, "order": 8},
}
TAG_WRITE_PERM = ("wms", "scan")          # sama dengan /rfid/tags/encode & retire

# Profil bawaan perangkat. Nilai = TITIK AWAL uji meja (belum terbukti di C72); commissioning menetapkan nilai akhir.
# DS-T20 (spec §14, K-RFID-12/13/14) — `rfid.range`: daya (dBm) per jenis tugas untuk preset Dekat/Normal/Jauh + preset
# bawaan; jenis tanpa baris sendiri memakai `default`. Bawaan per mode (pemilik 9 Des): muat = Dekat, opname = Jauh,
# lainnya = Normal. `strong_rssi_dbm` = ambang "roll asing kuat" cek muat. Cari roll sepeka mungkin: daya 30 dBm (maks.
# C5) dan penunjuk ditahan `locate_hold_ms` sebelum jatuh ke "Tidak terbaca".
RANGE_PRESETS = ("near", "normal", "far")
RSSI_LIMITS = (-90, -30)
_RANGE_MUAT = {"near": 8, "normal": 10, "far": 14, "default_preset": "near", "strong_rssi_dbm": -60}
DEFAULT_PROFILE: Dict[str, Any] = {
    "profile_id": "c72-bawaan",
    "commissioned": False,
    "rfid": {"power_dbm": 20, "write_power_dbm": 10, "locate_power_dbm": 30, "locate_hold_ms": 3000, "session": 0,
             "region_code": None, "max_power_dbm": 30, "min_power_dbm": 5,
             "range": {"default": {"near": 14, "normal": 20, "far": 30, "default_preset": "normal"},
                       "outbound_so": dict(_RANGE_MUAT), "outbound_sample": dict(_RANGE_MUAT),
                       "cycle_count": {"near": 14, "normal": 20, "far": 30, "default_preset": "far"}}},
    "trigger": {"keycodes": [139, 280, 291, 293, 294, 311, 312, 313, 315], "mode": "hold"},
    "batch": {"max_reads": 2000, "flush_ms": 4000, "max_labels": 500},
    "offline": {"allowed": True, "snapshot_max_age_hours": 12},
    "write": {"verify_reads": 2, "max_attempts": 3, "min_rssi_gap_db": 6.0, "scan_ms": 1500},
    "locate": {"enabled": True, "use_sdk_locate": True},
    "sync": {"interval_ms": 15000, "backoff_max_ms": 300000},
}
PROFILE_LIMITS = {"power_dbm": (5, 30), "write_power_dbm": (5, 30), "locate_power_dbm": (5, 30), "session": (0, 3),
                  "locate_hold_ms": (500, 10000)}

# GRG — jenis tugas C5 "Keluar · Makloon" (cek muat daftar kirim bahan makloon, spec greige-keluar-per-yard §8.1) +
# bawaan radio = baris muat (K-RFID-13: cek muat ±2 m). Ditambahkan ke dict yang SAMA (KINDS & profil dibaca saat
# dipakai, tidak ada turunan yang dibentuk saat impor); urutan 9 → delapan jenis lama tetap di urutannya (APK lama).
KINDS["outbound_makloon"] = {"label": "Keluar · Makloon", "hint": "Cek muat kirim bahan ke mitra makloon",
                             "perm": ("wms", "update"), "complete": True, "order": 9}
DEFAULT_PROFILE["rfid"]["range"]["outbound_makloon"] = dict(_RANGE_MUAT)


def err(status: int, code: str, message: str, retryable: bool = False, **details: Any) -> HTTPException:
    """Galat terstruktur (pola kontrak V2): {detail: {code, message, retryable, details}}."""
    return HTTPException(status_code=status, detail={"code": code, "message": message, "retryable": retryable,
                                                     "details": details or {}})


def digest(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def parse_ts(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ─── Perangkat ────────────────────────────────────────────────────────────────
async def device_from(request: Request) -> Dict[str, Any]:
    from services import rfid_ingest_service as ing
    key = request.headers.get("X-Device-Key")
    if not key:
        raise err(401, "DEVICE_KEY_REQUIRED", "Header X-Device-Key wajib — provisioning perangkat dulu.")
    try:
        dev = await ing.authenticate(key)
    except HTTPException as exc:
        if exc.status_code == 403:
            raise err(403, "DEVICE_DISABLED", "Perangkat ini dinonaktifkan/dicabut admin ERP — hubungi admin gudang.") from exc
        raise err(401, "DEVICE_KEY_INVALID", "Device key tidak dikenal — provisioning ulang perangkat.") from exc
    if dev.get("type") != "handheld":
        raise err(403, "DEVICE_NOT_HANDHELD", "Device key ini bukan milik perangkat handheld.")
    return dev


async def device_warehouses(device: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Gudang yang boleh dilayani perangkat: seluruh gudang di site gudang perangkat (bawaan) atau gudangnya saja."""
    wh = await db.warehouses.find_one({"id": device.get("warehouse_id")}, {"_id": 0, "id": 1, "code": 1, "name": 1, "site_id": 1})
    if not wh:
        return []
    if device.get("handheld_scope_level") == "warehouse" or not wh.get("site_id"):
        return [wh]
    return await db.warehouses.find({"site_id": wh["site_id"], "active": {"$ne": False}},
                                    {"_id": 0, "id": 1, "code": 1, "name": 1, "site_id": 1}).sort("code", 1).to_list(200)


def _merge(base: Dict[str, Any], over: Dict[str, Any]) -> Dict[str, Any]:
    """Gabung per kunci sampai ke dalam (DS-T20: penimpa `rfid.range.outbound_so.near` tidak menghapus preset lain)."""
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = copy.deepcopy(v)
    return base


def profile_of(device: Dict[str, Any]) -> Dict[str, Any]:
    return _merge(copy.deepcopy(DEFAULT_PROFILE), device.get("handheld_profile") or {})


def _validate_range(rng: Any) -> None:
    """DS-T20 — batas spec §14: dBm 5..30 (bilangan bulat), preset ∈ near/normal/far, `strong_rssi_dbm` bilangan bulat
    −90..−30 (kosong = tanpa ambang). Baris jenis tugas baru wajib lengkap near/normal/far (alat tidak menerima baris setengah)."""
    if not isinstance(rng, dict):
        raise err(400, "PROFILE_INVALID", "rfid.range harus objek {jenis tugas: {near, normal, far, default_preset}}.")
    lo, hi = PROFILE_LIMITS["power_dbm"]
    for kind, row in rng.items():
        where = f"rfid.range.{kind}"
        if kind != "default" and kind not in KINDS:
            raise err(400, "PROFILE_INVALID", f"{where}: jenis tugas tidak dikenal.")
        if not isinstance(row, dict):
            raise err(400, "PROFILE_INVALID", f"{where} harus objek {{near, normal, far, default_preset}}.")
        unknown = set(row) - set(RANGE_PRESETS) - {"default_preset", "strong_rssi_dbm"}
        if unknown:
            raise err(400, "PROFILE_INVALID", f"{where}: preset/kunci tidak dikenal {sorted(unknown)} — preset hanya "
                                              "near, normal, far.")
        for p in RANGE_PRESETS:
            if p in row and not (isinstance(row[p], int) and not isinstance(row[p], bool) and lo <= row[p] <= hi):
                raise err(400, "PROFILE_INVALID", f"{where}.{p} harus bilangan bulat {lo}–{hi} dBm.")
        if kind not in DEFAULT_PROFILE["rfid"]["range"] and not all(p in row for p in RANGE_PRESETS):
            raise err(400, "PROFILE_INVALID", f"{where}: baris jenis tugas baru wajib berisi near, normal, far.")
        if "default_preset" in row and row["default_preset"] not in RANGE_PRESETS:
            raise err(400, "PROFILE_INVALID", f"{where}.default_preset harus near, normal, atau far.")
        # DS-FR3 (T20-5/T22-1) — bilangan bulat: C5 membaca ambang dengan `optInt` (desimal terpotong diam-diam).
        s = row.get("strong_rssi_dbm")
        if s is not None and not (isinstance(s, int) and not isinstance(s, bool) and RSSI_LIMITS[0] <= s <= RSSI_LIMITS[1]):
            raise err(400, "PROFILE_INVALID", f"{where}.strong_rssi_dbm harus bilangan bulat {RSSI_LIMITS[0]}…{RSSI_LIMITS[1]} dBm "
                                              "(tanpa desimal).")


def validate_profile(raw: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise err(400, "PROFILE_INVALID", "Profil harus objek JSON.")
    unknown = set(raw) - set(DEFAULT_PROFILE)
    if unknown:
        raise err(400, "PROFILE_INVALID", f"Kunci profil tidak dikenal: {sorted(unknown)}")
    rf = raw.get("rfid") or {}
    for k, (lo, hi) in PROFILE_LIMITS.items():
        if k in rf and rf[k] is not None and not (isinstance(rf[k], int) and lo <= rf[k] <= hi):
            raise err(400, "PROFILE_INVALID", f"rfid.{k} harus bilangan bulat {lo}–{hi}.")
    if "range" in rf:
        _validate_range(rf["range"])
    keys = (raw.get("trigger") or {}).get("keycodes")
    if keys is not None and (not isinstance(keys, list) or not all(isinstance(x, int) and 0 < x < 1000 for x in keys)):
        raise err(400, "PROFILE_INVALID", "trigger.keycodes harus daftar kode tombol (bilangan bulat).")
    mode = (raw.get("trigger") or {}).get("mode")
    if mode is not None and mode not in ("hold", "toggle"):
        raise err(400, "PROFILE_INVALID", "trigger.mode harus 'hold' atau 'toggle'.")
    return raw


async def touch_device(device: Dict[str, Any], app_version: str = "", profile_version: str = "") -> None:
    now = now_iso()
    upd: Dict[str, Any] = {"status": "online", "last_heartbeat": now}
    if app_version:
        upd["handheld_app_version"] = str(app_version)[:40]
    if profile_version:
        # RFID-C — versi profil yang terakhir DIKIRIM ke alat (`GET /device/config`: aplikasi mulai, sesudah login,
        # layar pindai dibuka > 60 dtk). Bukti alat sudah menerima nilai Radio C5 terbaru; setelan lokal ber-PIN di
        # alat tidak dilaporkan (audit-ux-reader H11).
        upd["handheld_profile_seen"] = {"version": profile_version, "at": now}
    await db.rfid_devices.update_one({"id": device["id"], "enabled": {"$ne": False}}, {"$set": upd})


async def device_config(device: Dict[str, Any], app_version: str = "") -> Dict[str, Any]:
    prof = profile_of(device)
    version = digest(prof)[:16]
    await touch_device(device, app_version, version)
    whs = await device_warehouses(device)
    home = next((w for w in whs if w["id"] == device.get("warehouse_id")), {})
    site = await db.warehouse_sites.find_one({"id": home.get("site_id")}, {"_id": 0, "id": 1, "name": 1}) if home.get("site_id") else None
    return {"api_version": API_VERSION, "min_app_version": MIN_APP_VERSION, "server_time": now_iso(),
            "device": {"id": device["id"], "code": device.get("code"), "name": device.get("name"),
                       "warehouse_id": device.get("warehouse_id"), "warehouse_name": home.get("name"),
                       "site_id": home.get("site_id"), "site_name": (site or {}).get("name"),
                       "scope_level": device.get("handheld_scope_level") or "site",
                       "warehouses": [{"id": w["id"], "code": w.get("code"), "name": w.get("name")} for w in whs]},
            "profile": prof, "profile_version": version,
            "kinds": [{"code": k, "label": v["label"], "hint": v["hint"], "complete": v["complete"]}
                      for k, v in sorted(KINDS.items(), key=lambda kv: kv[1]["order"])],
            "limits": {"max_reads_per_batch": 2000, "max_labels_per_batch": 500, "max_lines_per_batch": 50,
                       "expected_page_max": 5000, "epc_pool_max": 200}}


# ─── Konteks kerja (perangkat + pengguna) ─────────────────────────────────────
class HandheldCtx:
    """Satu permintaan kerja: perangkat, pengguna, PT dalam cakupan, gudang efektif."""

    def __init__(self, device: Dict[str, Any], user: Dict[str, Any], entity_ids: List[str], warehouses: List[Dict[str, Any]],
                 user_warehouse_ids: Optional[List[str]], pt_tugas: Optional[List[str]] = None):
        self.device = device
        self.user = user
        self.entity_ids = entity_ids
        # G3-A — petugas gudang bekerja per gudang: `entity_ids` = semua PT aktif, pagarnya `warehouse_ids`; `pt_tugas` = PT
        # penugasan akunnya (sama dengan `entity_ids` untuk peran yang bekerja per PT).
        self.pt_tugas = list(entity_ids if pt_tugas is None else pt_tugas)
        self.warehouses = warehouses
        self.warehouse_ids = [w["id"] for w in warehouses]
        self.user_warehouse_ids = user_warehouse_ids

    @property
    def actor_name(self) -> str:
        return self.user.get("name") or self.user.get("email") or "Operator handheld"

    @property
    def source(self) -> str:
        return f"handheld:{self.device.get('code') or self.device['id']}"

    def wh_name(self, wid: Optional[str]) -> str:
        return next((w.get("name") or w.get("code") or w["id"] for w in self.warehouses if w["id"] == wid), wid or "")

    def assert_warehouse(self, wid: Optional[str], what: str = "dokumen ini") -> None:
        if wid not in self.warehouse_ids:
            raise err(403, "SCOPE_DENIED", f"{what[:1].upper() + what[1:]} berada di gudang di luar cakupan perangkat & lokasi "
                                           "kerja Anda — kerjakan dengan perangkat gudang itu atau minta supervisor.",
                      warehouse_id=wid)


async def context(request: Request, perm: Optional[tuple] = None) -> HandheldCtx:
    from dependencies import current_user, has_permission
    from entity_scope import entity_ctx
    from services import location_scope
    device = await device_from(request)
    user = await current_user(request)
    if perm and not await has_permission(user, perm[0], perm[1]):
        raise err(403, "PERMISSION_DENIED", f"Izin {perm[0]}.{perm[1]} diperlukan untuk pekerjaan ini.")
    ectx = await entity_ctx(request)
    entity_ids = list(dict.fromkeys(ectx.allowed_entity_ids or [ectx.active_entity_id]))
    dev_whs = await device_warehouses(device)
    user_ids = await location_scope.warehouse_ids_for(user)
    whs = dev_whs if user_ids is None else [w for w in dev_whs if w["id"] in set(user_ids)]
    await touch_device(device)
    return HandheldCtx(device, user, entity_ids, whs, user_ids, ectx.pt_tugas if ectx.lintas_pt_gudang else None)


async def kind_context(request: Request, kind: str) -> HandheldCtx:
    spec = KINDS.get(kind)
    if not spec:
        raise err(404, "KIND_UNKNOWN", f"Jenis tugas '{kind}' tidak dikenal.", kinds=sorted(KINDS))
    return await context(request, spec["perm"])


async def roll_info(ctx: HandheldCtx, roll_id: str) -> Dict[str, Any]:
    """ADAPTASI P3 — layar Info roll C5: isi SAMA dengan popup ERP (`roll_timeline_service.roll_info`) + izin tombol
    Ubah data / Cetak ulang label. Cakupan = PT pengguna ∩ gudang perangkat ∩ lokasi kerja (`ctx.warehouse_ids`); di luar
    cakupan → 404 tanpa isi. Hanya membaca: tidak mencatat pindai (`roll_scans`/`rfid_reads`, `last_scan`) — pencarian
    dari tag tetap lewat `/lookup`."""
    from services import roll_timeline_service as rts
    out = await rts.roll_info(roll_id, entity_ids=ctx.entity_ids, warehouse_ids=ctx.warehouse_ids)
    if out is None:
        raise err(404, "ROLL_NOT_FOUND", "Roll tidak ditemukan di PT dan gudang perangkat ini.")
    return {**out, **await rts.izin_aksi(ctx.user)}


async def _roll_in_scope(ctx: HandheldCtx, roll_id: str) -> Dict[str, Any]:
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "id": 1, "roll_no": 1, "owner_entity_id": 1,
                                                               "warehouse_id": 1})
    if not roll or roll.get("owner_entity_id") not in ctx.entity_ids or roll.get("warehouse_id") not in ctx.warehouse_ids:
        raise err(404, "ROLL_NOT_FOUND", "Roll tidak ditemukan di PT dan gudang perangkat ini.")
    return roll


def _http_galat(e: Dict[str, Any], replay: bool) -> HTTPException:
    """Hasil final `once()` yang ditolak → HTTP sama dengan ERP (409 ROLL_CHANGED membawa data roll terbaru)."""
    lain = {k: v for k, v in e.items() if k not in ("code", "message", "http_status")}   # roll, number, applied, …
    return HTTPException(status_code=int(e.get("http_status") or 409), detail={
        "code": e.get("code") or "REJECTED", "message": e.get("message") or "", "retryable": False, "details": {},
        **lain, "replay": replay})


async def roll_correct(ctx: HandheldCtx, roll_id: str, body: Dict[str, Any], key: str) -> Dict[str, Any]:
    """ADAPTASI P4 — Ubah data roll dari C5: `roll_correction_service.correct_roll` (sama dengan ERP), hanya online,
    idempoten per `Idempotency-Key` (mekanisme `handheld_sync.once`: kirim ulang badan sama → hasil tersimpan)."""
    from services import handheld_sync as sync
    from services import roll_correction_service as rcor
    await assert_operator(ctx, body.get("operator_session_id"), body.get("user_id"))
    await _roll_in_scope(ctx, roll_id)
    isi = {"roll_id": roll_id, "changes": body.get("changes") or {}, "reason": body.get("reason") or "",
           "expected": body.get("expected") or {}}

    async def run() -> Dict[str, Any]:
        try:
            return {"status": "applied", **await rcor.correct_roll(
                roll_id, changes=isi["changes"], reason=isi["reason"], expected=isi["expected"], actor=ctx.user,
                source=ctx.source)}
        except HTTPException as exc:
            d = exc.detail if isinstance(exc.detail, dict) else {}
            if d.get("code") in sync.TRANSIENT:   # ROLL_BUSY (koreksi lain sedang berjalan): sementara, tidak disimpan
                raise
            # hanya hasil bisnis FINAL 4xx (ROLL_CHANGED + data terbaru, jejak koreksi sebagian) yang disimpan & diputar
            # ulang; 5xx (galat sistem) dan kode sementara diteruskan → `once()` tidak menyimpannya (boleh diulang)
            if "roll" in d and exc.status_code < 500:
                return {"status": "conflict" if exc.status_code == 409 else "rejected", "items": [], "summary": {},
                        "error": {**d, "http_status": exc.status_code}}
            raise
    out = await sync.once(ctx, "roll_correct", key, isi, run, meta={"roll_id": roll_id})
    if out.get("status") in ("conflict", "rejected"):
        raise _http_galat(out.get("error") or {}, bool(out.get("replay")))
    return out


async def roll_reprint(ctx: HandheldCtx, roll_id: str, note: str, key: str = "", *,
                       operator_session_id: Optional[str] = None, user_id: Optional[str] = None) -> Dict[str, Any]:
    """ADAPTASI P4 — Cetak ulang label dari C5 (`rfid_print_service.create_text_reprint_job`, printer RFID gudang roll),
    alasan `data_changed` → `{job_id, job_number, printer_state, printer_warning}`. `Idempotency-Key` (opsional) mencegah
    job ganda saat kirim ulang. KODE Task 8 (R-T8a) — roll ber-tag RFID hidup dicetak ulang lewat GANTI TAG (EPC baru
    ditulis & diverifikasi; tag lama berlaku sampai label baru terkonfirmasi), bukan label teks di stok berchip; G1-B —
    printer belum siap atau roll tanpa tag tidak lagi ditolak (label menunggu / label QR); kontrak permintaan/jawaban C5 0.5.0-lab
    tidak berubah (job baru = job `rfid_tag` source `retag`, tugas "Cek label cetak" di C5)."""
    from dependencies import audit
    from services import handheld_sync as sync
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    # tinjauan akhir m4 — sesi operator milik perangkat + pengguna token ini (sama dengan Ubah data roll)
    await assert_operator(ctx, operator_session_id, user_id)
    await _roll_in_scope(ctx, roll_id)
    catatan = (note or "").strip() or "Data roll dikoreksi — label lama tidak sesuai"

    async def run() -> Dict[str, Any]:
        job = await rps.create_text_reprint_job(roll_id, ctx.entity_ids, ctx.actor_name, "data_changed", catatan,
                                                user_id=(ctx.user or {}).get("id") or "")
        siap = await plan.kesiapan_job(job)
        await audit(ctx.actor_name, "rfid_tags_replaced", "rfid_print_job", job["id"],
                    {**rps.retag_audit(job, job.get("replaced") or [], job.get("ditolak") or []), "channel": "c5_reprint",
                     "roll_id": roll_id}, reason=catatan, source=ctx.source)
        return {"status": "applied", "job_id": job["id"], "job_number": job.get("job_number"),
                "printer_state": siap["state"], "printer_warning": siap["warning"]}
    if not key:
        return await run()
    out = await sync.once(ctx, "roll_reprint", key, {"roll_id": roll_id, "note": catatan}, run, meta={"roll_id": roll_id})
    if out.get("status") in ("conflict", "rejected"):
        raise _http_galat(out.get("error") or {}, bool(out.get("replay")))
    return out


async def allowed_kinds(user: Dict[str, Any]) -> List[Dict[str, Any]]:
    from dependencies import has_permission
    out = []
    for k, v in sorted(KINDS.items(), key=lambda kv: kv[1]["order"]):
        out.append({"code": k, "label": v["label"], "hint": v["hint"], "complete": v["complete"],
                    "allowed": await has_permission(user, *v["perm"]), "permission": ".".join(v["perm"])})
    return out


# ─── Sesi operator ────────────────────────────────────────────────────────────
async def start_operator(ctx: HandheldCtx, app_version: str = "") -> Dict[str, Any]:
    now = now_iso()
    await db[OPS].update_many({"device_id": ctx.device["id"], "ended_at": None},
                              {"$set": {"ended_at": now, "end_reason": "ganti operator / login ulang"}})
    op = {"id": new_id("hos"), "device_id": ctx.device["id"], "device_code": ctx.device.get("code"),
          "user_id": ctx.user["id"], "user_name": ctx.actor_name, "user_email": ctx.user.get("email"),
          "warehouse_ids": ctx.warehouse_ids, "app_version": str(app_version or "")[:40],
          "started_at": now, "last_seen_at": now, "ended_at": None}
    await db[OPS].insert_one(dict(op))
    return op


async def end_operator(ctx: HandheldCtx, op_id: str, reason: str = "") -> Dict[str, Any]:
    res = await db[OPS].find_one_and_update(
        {"id": op_id, "device_id": ctx.device["id"], "user_id": ctx.user["id"]},
        {"$set": {"ended_at": now_iso(), "end_reason": (reason or "logout")[:200]}}, projection={"_id": 0})
    if not res:
        raise err(404, "OPERATOR_SESSION_UNKNOWN", "Sesi operator tidak ditemukan untuk perangkat & pengguna ini.")
    return res


async def assert_operator(ctx: HandheldCtx, op_id: Optional[str], claimed_user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Bukti milik operator yang menangkapnya: sesi operator harus milik perangkat + pengguna token ini."""
    if claimed_user_id and claimed_user_id != ctx.user["id"]:
        raise err(409, "OPERATOR_MISMATCH", "Antrean ini ditangkap operator lain — kirim dengan login operator tersebut.",
                  captured_by=claimed_user_id)
    if not op_id:
        return None
    op = await db[OPS].find_one({"id": op_id}, {"_id": 0})
    if not op or op.get("device_id") != ctx.device["id"] or op.get("user_id") != ctx.user["id"]:
        raise err(409, "OPERATOR_MISMATCH", "Sesi operator pada antrean bukan milik perangkat & pengguna ini.")
    await db[OPS].update_one({"id": op_id}, {"$set": {"last_seen_at": now_iso()}})
    return op


async def me(ctx: HandheldCtx, op: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    u = ctx.user
    return {"server_time": now_iso(), "operator_session": op,
            "user": {"id": u["id"], "name": ctx.actor_name, "email": u.get("email"), "role": u.get("role")},
            "device": {"id": ctx.device["id"], "code": ctx.device.get("code"), "name": ctx.device.get("name")},
            "warehouses": [{"id": w["id"], "code": w.get("code"), "name": w.get("name")} for w in ctx.warehouses],
            "location_restricted": ctx.user_warehouse_ids is not None, "entity_ids": ctx.entity_ids,
            "kinds": await allowed_kinds(u), "features": await features(u)}


async def features(user: Dict[str, Any]) -> Dict[str, bool]:
    """C5-BKL — fitur C5 di luar jenis tugas (ubin Beranda): `manual_issue` = Barang Keluar Manual dari C5."""
    from services import handheld_manual_issue as hmi
    return {"manual_issue": await hmi.boleh(user)}
