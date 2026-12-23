"""PREP-F — protokol perangkat printer label RFID (connector PC gudang ↔ ERP), kontrak `kn-printer-1`.

Kompatibel dengan kontrak lama (`GET /rfid/device-jobs/pending` + `POST …/ack` tingkat job) dan menambah:
  · lease STABIL — tarik ulang oleh printer (dan instance connector) pemilik lease → attempt SAMA, tanpa spool ulang,
    tanpa menaikkan `print_attempts`; instance connector lain dengan key sama → konflik (tidak dikirimi);
  · perpanjang lease (`renew`) tanpa mengganti attempt; reclaim hanya bila lease habis DAN tidak ada item `started`;
  · start barrier per item (`start`) — item `started` tidak pernah dialihkan otomatis ke printer lain;
  · hasil PER LABEL (`results`) idempoten per `result_event_id`; job parsial; hasil bertentangan → tinjauan;
  · status attempt untuk pemulihan connector sesudah crash / ACK hilang;
  · config profil printer & telemetri (kesehatan PRINTER terpisah dari heartbeat CONNECTOR).
Semua bukti fisik (cetak/encode) berasal dari connector; ERP tidak pernah menyimpulkan sukses dari HTTP/socket.

PRN-ERP (18 Des 2026, kontrak bersama `kontrak-perbaikan-printer.md`): K-A item `cancelled` (pembatalan sebelum
`started`), K-B `revision` hanya naik bila item `pending` berubah, K-C 404 `JOB_NOT_FOUND` untuk job/attempt di luar
gudang perangkat (403 hanya autentikasi), K-D satu instance connector per printer (`instance_blocked`), B1 kemampuan
bawaan ["rfid"], K10 render ulang per item, K11 ACK job lama dari printer kontrak ini = tanpa bukti chip, P8 start
menolak roll yang tidak lagi stok fisik.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from db import db
from core_utils import new_id, now_iso, safe_doc
from services import rfid_label_template as tpl
from services import rfid_live
from services import rfid_print_service as rps
from services import rfid_printer_tujuan as tujuan
from services import rfid_service

CONTRACT = "kn-printer-1"
LEASE_SECONDS = 300
KIND_CAPABILITY = {"rfid_tag": "rfid", "qr_label": "qr", "text_reprint": "rfid"}
POLICIES = {"lease_seconds": LEASE_SECONDS, "renew_before_s": 90, "poll_interval_s": 5, "heartbeat_interval_s": 30,
            "telemetry_interval_s": 30, "status_probe_timeout_s": 3, "outcome_timeout_s": 45,
            "pause_wait_s": 600, "max_jobs_per_claim": 1}
PRINTER_STATES = ("ready", "printing", "paused", "paper_out", "ribbon_out", "head_open", "rfid_error", "error",
                  "offline", "unknown")
MAX_RESULTS_PER_ITEM = 20


def _err(status: int, code: str, message: str, retryable: bool = False) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, "retryable": retryable})


# PRN-ERP B1 — printer baru / tanpa `capabilities` HANYA mencetak tag RFID 70 × 22. Label QR 58 × 40 butuh media lain
# (tanpa inlay) — dulu bawaan ["rfid","qr"] membuat CP30EN bermedia 70 × 22 langsung mengklaim job QR tertua.
DEFAULT_PRINTER_CAPS = ["rfid"]
PRINTER_CAPS = ("rfid", "qr")
# PRN-ERP K-D — satu instance connector per printer: instance lain ditolak bila pemilik terlihat < 120 dtk; tanda
# konflik hilang sendiri bila tidak ada konflik baru selama 10 menit.
OWNER_FRESH_S = 120
CONFLICT_CLEAR_S = 600
CAPS_MIGRATION = "prn_erp_printer_caps_rfid_2026_12_18"


def _caps(device: Dict[str, Any]) -> List[str]:
    return list(device.get("capabilities") or DEFAULT_PRINTER_CAPS)


async def migrate_printer_capabilities() -> Dict[str, Any]:
    """PRN-ERP B1 — sekali jalan (ditandai `migrations`): perangkat `printer` tanpa field `capabilities` → ["rfid"].
    Nilai eksplisit (mis. ["rfid","qr"] yang disetel admin) tidak disentuh. Aman diulang (saringan $exists)."""
    if await db.migrations.find_one({"id": CAPS_MIGRATION}, {"_id": 1}):
        return {"skipped": True}
    ids = [d["id"] async for d in db.rfid_devices.find({"type": "printer", "capabilities": {"$exists": False}},
                                                       {"_id": 0, "id": 1})]
    if ids:
        await db.rfid_devices.update_many({"id": {"$in": ids}, "capabilities": {"$exists": False}},
                                          {"$set": {"capabilities": list(DEFAULT_PRINTER_CAPS),
                                                    "capabilities_set_by": CAPS_MIGRATION}})
    await db.migrations.insert_one({"id": CAPS_MIGRATION, "applied_at": now_iso(), "devices": ids})
    return {"updated": len(ids), "devices": ids}


def _assert_printer(device: Dict[str, Any], *, pull: bool = False) -> None:
    if device.get("type") != "printer":
        if pull:
            raise HTTPException(status_code=400, detail="Device bukan printer")
        raise HTTPException(status_code=403, detail="Hanya device printer yang boleh mengakui cetak")


def device_profile(device: Dict[str, Any]) -> Dict[str, Any]:
    raw = device.get("printer_profile")
    try:
        return tpl.normalize_profile(raw)
    except ValueError:
        pass
    # PRN-ERP P9/M5/I1 — profil tersimpan dengan opsi yang kini ditolak ("anggap chip tertulis", laporan ^RVE saja):
    # opsi berbahaya dimatikan / ^HV ditambahkan, sisa profil (mis. 300 dpi) TETAP — tidak jatuh ke bawaan 203.
    fixed = {**(raw or {}), "confirm_without_readback": False}
    if fixed.get("encode_report") == "rv":
        fixed["encode_report"] = "hv+rv"
    try:
        return tpl.normalize_profile(fixed)
    except ValueError:
        return tpl.normalize_profile(None)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _job_view(job: Dict[str, Any], profile: Dict[str, Any], *, redelivered: bool) -> Dict[str, Any]:
    """Bentuk job untuk connector: item + payload yang BOLEH dicetak (hanya item pending membawa ZPL baru)."""
    rfid = job.get("kind") in rps.RFID_WRITE_KINDS
    items = []
    for it in job.get("items") or []:
        row = {k: it.get(k) for k in ("item_id", "roll_id", "roll_no", "tag_id", "epc", "sku", "product_name", "lot",
                                      "qty", "unit", "status", "attempt_id", "payload_sha256", "profile_key")}
        row["zpl"] = it.get("zpl", "")
        row["printable"] = it.get("status") == "pending"
        items.append(row)
    started = any(i.get("status") == "started" for i in job.get("items") or [])
    return safe_doc({
        "id": job["id"], "job_number": job.get("job_number"), "kind": job.get("kind"), "revision": job.get("revision") or 1,
        # PRN-CEPAT (24 Des) — asal job (`retag`/`reprint`/`manual_receipt:…`) & alasan ganti tag: connector ≥ 0.2.2 mencetak
        # job ganti tag / cetak ulang satu per label (start per label), hanya label baru yang di-start per kelompok.
        "source": job.get("source") or "", "reason_code": job.get("reason_code") or "",
        "warehouse_id": job.get("warehouse_id"), "owner_entity_id": job.get("owner_entity_id"),
        "status": job.get("status"), "lease": job.get("lease"), "print_attempts": job.get("print_attempts", 0),
        "items": items, "item_count": job.get("item_count", len(items)), "redelivered": redelivered,
        "attempt_state": "started" if started else "claimed",
        "expected_responses": tpl.expected_responses(profile, rfid), "created_at": job.get("created_at")})


async def _render_for_claim(job: Dict[str, Any], profile: Dict[str, Any], attempt_id: str) -> Dict[str, Any]:
    """Payload dirender dari SNAPSHOT item (bukan data roll terbaru) dengan profil printer pengklaim.
    PRN-ERP K10 — `$set` PER ITEM (array filter `pending` + profil lama): keputusan operator bersamaan atas item lain
    tidak tertimpa salinan lama seluruh array. Revisi job naik bila payload item pending berubah (K-B)."""
    if job.get("kind") not in rps.PROFILE_KINDS:
        return job
    pkey = tpl.profile_key(profile)
    changed = 0
    for it in job.get("items") or []:
        if it.get("status") != "pending" or it.get("profile_key") == pkey:
            continue
        zpl = rps.render_item(job["kind"], it, profile)
        res = await db.rfid_print_jobs.update_one(
            {"id": job["id"], "lease.attempt_id": attempt_id,
             "items": {"$elemMatch": {"item_id": it["item_id"], "status": "pending"}}},
            {"$set": {"items.$[it].zpl": zpl, "items.$[it].payload_sha256": tpl.payload_sha256(zpl),
                      "items.$[it].profile_key": pkey}},
            array_filters=[{"it.item_id": it["item_id"], "it.status": "pending"}])
        changed += res.modified_count
    if not changed:
        return job
    await db.rfid_print_jobs.update_one({"id": job["id"]}, {"$inc": {"revision": 1}})
    return await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0}) or job


async def _mark_contract(device: Dict[str, Any]) -> None:
    """PRN-ERP K11 — perangkat yang memakai jalur `kn-printer-1` (config/telemetri/klaim POST) ditandai: ACK tingkat
    job lama dari perangkat itu tidak lagi dianggap bukti chip."""
    if device.get("printer_contract") != CONTRACT:
        await db.rfid_devices.update_one({"id": device["id"]}, {"$set": {"printer_contract": CONTRACT,
                                                                          "printer_contract_at": now_iso()}})
        device["printer_contract"] = CONTRACT


async def _clear_stale_conflict(device_id: str, now: datetime) -> None:
    """K-D — `connector_conflict` dihapus bila tidak ada konflik baru ≥ 10 menit (hanya satu instance terlihat)."""
    await db.rfid_devices.update_one(
        {"id": device_id, "connector_conflict.at": {"$lt": (now - timedelta(seconds=CONFLICT_CLEAR_S)).isoformat()}},
        {"$unset": {"connector_conflict": ""}})


def _owner_fresh(owner: Dict[str, Any], now: datetime) -> bool:
    return bool(owner) and (owner.get("seen_at") or "") >= (now - timedelta(seconds=OWNER_FRESH_S)).isoformat()


async def _seen_instance(device_id: str, instance_id: Optional[str], now: datetime) -> Optional[Dict[str, Any]]:
    """K-D — catat instance ini terlihat. Pemilik (`connector_owner`) = instance pertama yang terlihat dan masih hidup
    (< 120 dtk); instance lain tidak mengambil alih sampai pemilik basi. → pemilik LAIN yang masih hidup, atau None.
    PRN-ERP M2 — atomik: perpanjang milik sendiri ATAU ambil alih pemilik kosong/basi lewat satu update bersyarat;
    dua instance yang mulai bersamaan tidak bisa sama-sama menjadi pemilik."""
    now_s = now.isoformat()
    mine = await db.rfid_devices.update_one(
        {"id": device_id, "connector_owner.instance_id": instance_id, "connector_owner.seen_at": {"$exists": True}},
        {"$set": {"connector_owner.seen_at": now_s}})
    if mine.matched_count:
        return None
    cutoff = (now - timedelta(seconds=OWNER_FRESH_S)).isoformat()
    won = await db.rfid_devices.find_one_and_update(
        {"id": device_id, "$or": [{"connector_owner": {"$exists": False}}, {"connector_owner": None},
                                  {"connector_owner.seen_at": {"$exists": False}},
                                  {"connector_owner.seen_at": {"$lt": cutoff}}]},
        {"$set": {"connector_owner": {"instance_id": instance_id, "seen_at": now_s, "since": now_s}}},
        projection={"_id": 0, "id": 1})
    if won:
        return None
    dev = await db.rfid_devices.find_one({"id": device_id}, {"_id": 0, "connector_owner": 1}) or {}
    owner = dev.get("connector_owner") or {}
    return owner if owner and (owner.get("instance_id") or None) != instance_id else None


async def claim_jobs(device: Dict[str, Any], limit: int = 5, instance_id: Optional[str] = None,
                     *, contract: bool = False) -> Dict[str, Any]:
    """RF-15 + PREP-F — klaim lease atomik per job. Tarik ulang oleh pemilik lease = attempt SAMA (redelivered).
    PRN-ERP K-D — klaim BARU dari instance lain ditolak (`instance_blocked`) bila instance pemilik memegang lease hidup
    atau terlihat < 120 dtk; redelivery pemilik tetap. `contract` = dipanggil lewat POST kontrak `kn-printer-1`."""
    _assert_printer(device, pull=True)
    if contract:
        await _mark_contract(device)
    limit = max(1, min(int(limit or 5), 5))
    instance_id = (instance_id or "").strip()[:80] or None
    try:  # pemulihan efek yang tertunda di gudang ini (crash di antara status & efek) — murah, idempoten
        await rps.recover_pending_effects(device.get("warehouse_id"), limit=10, device_id=device["id"])
    except Exception:  # noqa: BLE001
        pass
    kinds = [k for k, c in KIND_CAPABILITY.items() if c in _caps(device)]
    profile = device_profile(device)
    now = _now()
    now_s = now.isoformat()
    jobs: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []
    seen: List[str] = []
    # 1) redelivery — job yang lease-nya MASIH milik printer ini (attempt tetap, tidak spool ulang, tidak +percobaan)
    async for job in db.rfid_print_jobs.find(
            {**tujuan.job_untuk_q(device), "lease.device_id": device["id"],   # G1-B — gudang sendiri / ditujukan ke sini
             "lease.expires_at": {"$gte": now_s}, "status": {"$in": list(rps.OPEN_PRINT_PHASE)}},
            {"_id": 0}).sort("created_at", 1).limit(limit):
        seen.append(job["id"])
        if (job["lease"].get("instance_id") or None) != instance_id:
            conflicts.append({"job_id": job["id"], "code": "LEASE_OTHER_INSTANCE",
                              "instance_id": job["lease"].get("instance_id"),
                              "message": "Job sedang dikerjakan connector lain dengan key printer yang sama."})
            continue
        job = await rps.ensure_item_ids(job)
        jobs.append(_job_view(job, profile, redelivered=True))
    # 2) K-D — satu instance per printer: lease hidup instance lain ATAU pemilik lain terlihat < 120 dtk → tanpa klaim baru
    other_lease = await db.rfid_print_jobs.find_one(
        {"lease.device_id": device["id"], "lease.expires_at": {"$gte": now_s},
         "status": {"$in": list(rps.OPEN_PRINT_PHASE)}, "lease.instance_id": {"$ne": instance_id}},
        {"_id": 0, "id": 1, "lease.instance_id": 1})
    owner = None if other_lease else await _seen_instance(device["id"], instance_id, now)
    blocker = ((other_lease or {}).get("lease") or {}).get("instance_id") if other_lease else (owner or {}).get(
        "instance_id")
    blocked = bool(other_lease or owner)
    if blocked:
        conflicts.append({"code": "INSTANCE_BLOCKED", "instance_id": blocker, "job_id": (other_lease or {}).get("id"),
                          "reason": "lease" if other_lease else "seen",
                          "message": (f"Instance lain ({blocker or 'tanpa id'}) memakai key printer ini — instance "
                                      f"{instance_id or 'tanpa id'} tidak diberi job baru. Hentikan salah satu connector.")})
    if conflicts:
        await db.rfid_devices.update_one({"id": device["id"]}, {"$set": {"connector_conflict": {
            "at": now_s, "instance_id": instance_id, "instances": [blocker, instance_id] if blocked else [instance_id],
            "jobs": [c["job_id"] for c in conflicts if c.get("job_id")],
            "message": "Dua connector memakai key printer yang sama"}}})
    else:
        await _clear_stale_conflict(device["id"], now)
    # 3) klaim baru — queued/printing tanpa lease hidup DAN tanpa item started (item started tidak dialihkan)
    while not blocked and len(jobs) < limit:
        attempt_id = new_id("patt")
        lease = {"device_id": device["id"], "device_name": device.get("name") or device.get("code"),
                 "attempt_id": attempt_id, "claimed_at": now_s, "instance_id": instance_id,
                 "expires_at": (now + timedelta(seconds=LEASE_SECONDS)).isoformat(), "renew_count": 0}
        prev = await db.rfid_print_jobs.find_one_and_update(
            {"status": {"$in": list(rps.OPEN_PRINT_PHASE)},
             "kind": {"$in": kinds}, "id": {"$nin": seen}, "items.status": {"$nin": ["started"]},
             # G1-B — printer tujuan job: ditujukan ke printer ini, atau tanpa tujuan di gudangnya (perilaku lama)
             "$and": [tujuan.job_untuk_q(device),
                      {"$or": [{"lease": {"$exists": False}}, {"lease.expires_at": {"$lt": now_s}}]}]},
            {"$set": {"lease": lease}, "$inc": {"print_attempts": 1}},
            sort=[("created_at", 1)], projection={"_id": 0, "id": 1, "lease": 1}, return_document=ReturnDocument.BEFORE)
        if not prev:
            break
        seen.append(prev["id"])
        old = prev.get("lease") or {}
        await db.rfid_print_jobs.update_one({"id": prev["id"], "lease.attempt_id": attempt_id}, {"$push": {"attempts": {
            "$each": [{"attempt_id": attempt_id, "device_id": device["id"], "device_name": lease["device_name"],
                       "instance_id": instance_id, "claimed_at": now_s, "kind": "reclaim" if old else "claim",
                       "previous_attempt_id": old.get("attempt_id"), "previous_device_id": old.get("device_id"),
                       "previous_expired_at": old.get("expires_at")}], "$slice": -30}}})
        # G1-B — hanya diserahkan bila klaim ini masih berlaku: label bisa dipindah ke printer lain di sela klaim
        job = await db.rfid_print_jobs.find_one({"id": prev["id"], "lease.attempt_id": attempt_id}, {"_id": 0})
        if not job:
            continue
        job = await rps.ensure_item_ids(job)
        job = await _render_for_claim(job, profile, attempt_id)
        if (job.get("lease") or {}).get("attempt_id") != attempt_id:
            continue
        jobs.append(_job_view(job, profile, redelivered=False))
    rfid_live.klaim_cetak(jobs)   # DS-T16 — hanya job BARU diklaim; pengiriman ulang lease & poll kosong tanpa sinyal
    return {"count": len(jobs), "jobs": jobs, "lease_seconds": LEASE_SECONDS, "server_time": now_s,
            "contract": CONTRACT, "conflicts": conflicts, "instance_blocked": blocked}


def _attempt_known(job: Dict[str, Any], attempt_id: Optional[str]) -> bool:
    """Attempt pernah ada di job ini (lease sekarang, riwayat klaim, item yang dimulainya, hasil, ACK lama)."""
    if not attempt_id:
        return False
    if (job.get("lease") or {}).get("attempt_id") == attempt_id or job.get("printed_attempt_id") == attempt_id:
        return True
    if any(a.get("attempt_id") == attempt_id for a in job.get("attempts") or []):
        return True
    return any(i.get("attempt_id") == attempt_id or any(r.get("attempt_id") == attempt_id for r in i.get("results") or [])
               for i in job.get("items") or [])


async def _load_for_device(device: Dict[str, Any], job_id: str, *, zpl: bool = False,
                           attempt_id: Optional[str] = None) -> Dict[str, Any]:
    """PRN-ERP K-C (P2) — job/attempt yang tidak ada ATAU bukan milik gudang perangkat = 404 `JOB_NOT_FOUND`
    (final, tidak perlu diulang). 403 hanya dari autentikasi perangkat (nonaktif / key ditolak) — connector menyimpan
    hasil dan mengirim ulang sesudah perangkat aktif lagi."""
    _assert_printer(device)
    job = await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0} if zpl else {"_id": 0, "items.zpl": 0})
    if not job or not tujuan.job_milik_printer(job, device):
        raise _err(404, "JOB_NOT_FOUND", "Print job tidak ditemukan untuk printer ini (tidak ada / bukan gudang printer).")
    if attempt_id is not None and not _attempt_known(job, attempt_id):
        raise _err(404, "JOB_NOT_FOUND", "Attempt tidak dikenal untuk job ini — tarik ulang antrean.")
    return job


def _assert_lease(job: Dict[str, Any], device: Dict[str, Any], attempt_id: str, instance_id: Optional[str],
                  *, allow_expired: bool = False) -> Dict[str, Any]:
    lease = job.get("lease") or {}
    if lease.get("device_id") != device["id"] or lease.get("attempt_id") != attempt_id:
        raise _err(409, "LEASE_CONFLICT", "Lease job bukan milik printer/attempt ini — tanyakan status attempt.")
    if (lease.get("instance_id") or None) != ((instance_id or "").strip()[:80] or None):
        raise _err(409, "LEASE_CONFLICT", "Lease milik connector lain (instance berbeda) dengan key printer yang sama.")
    if not allow_expired and (lease.get("expires_at") or "") < now_iso():
        raise _err(409, "LEASE_EXPIRED", "Lease job kedaluwarsa — perpanjang (renew) dulu.", retryable=True)
    return lease


async def renew_lease(device: Dict[str, Any], job_id: str, attempt_id: str,
                      instance_id: Optional[str] = None) -> Dict[str, Any]:
    """Perpanjang lease attempt yang SAMA. Lease habis yang belum diklaim ulang printer lain masih bisa dipulihkan."""
    job = await _load_for_device(device, job_id, attempt_id=attempt_id)
    _assert_lease(job, device, attempt_id, instance_id, allow_expired=True)
    if job.get("status") not in rps.OPEN_PRINT_PHASE:
        raise _err(409, "JOB_CLOSED", f"Job sudah berstatus {job.get('status')} — tidak perlu lease.")
    exp = (_now() + timedelta(seconds=LEASE_SECONDS)).isoformat()
    won = await db.rfid_print_jobs.find_one_and_update(
        {"id": job_id, "lease.attempt_id": attempt_id, "lease.device_id": device["id"]},
        {"$set": {"lease.expires_at": exp, "lease.renewed_at": now_iso()}, "$inc": {"lease.renew_count": 1}},
        projection={"_id": 0, "lease": 1}, return_document=ReturnDocument.AFTER)
    if not won:
        raise _err(409, "LEASE_CONFLICT", "Lease berubah bersamaan (diklaim ulang) — tanyakan status attempt.")
    return {"ok": True, "lease": won["lease"], "server_time": now_iso()}


async def start_items(device: Dict[str, Any], job_id: str, attempt_id: str, item_ids: List[str],
                      job_revision: Optional[int] = None, instance_id: Optional[str] = None) -> Dict[str, Any]:
    """Start barrier: niat cetak per item tersimpan durable SEBELUM printer menerima payload. Idempoten.
    PRN-ERP P8 — item yang rollnya tidak lagi stok fisik (jadi karung, dihapus, terjual habis) ditolak
    `ROLL_NOT_PHYSICAL` dan dibatalkan (tag `pending_print` lahir di job ini dipensiunkan) — tidak pernah dicetak."""
    job = await _load_for_device(device, job_id, attempt_id=attempt_id)
    _assert_lease(job, device, attempt_id, instance_id)
    if job.get("status") not in rps.OPEN_PRINT_PHASE:
        raise _err(409, "JOB_CLOSED", f"Job sudah berstatus {job.get('status')}.")
    if job_revision is not None and int(job_revision) != int(job.get("revision") or 1):
        raise _err(409, "VERSION_CONFLICT", "Revisi job berubah sejak diklaim — tarik ulang job.")
    if not item_ids:
        raise _err(400, "SCHEMA_INVALID", "item_ids wajib")
    by_id = {i.get("item_id"): i for i in job.get("items") or []}
    wanted = list(dict.fromkeys(item_ids))[:200]
    roll_ids = [by_id[i]["roll_id"] for i in wanted if i in by_id and by_id[i].get("status") == "pending"
                and by_id[i].get("roll_id")]
    rolls = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": roll_ids}}, {"_id": 0, "id": 1, "status": 1, "length_remaining": 1, "roll_no": 1,
                                    "rfid_tag_id": 1, "active_movement": 1})} \
        if roll_ids else {}
    accepted, rejected, gone = [], [], []
    basi: Dict[str, List[str]] = {}   # G1-B — label pengganti yang tidak boleh lagi dicetak: sebab → item
    # Review N2-1 — pertahanan kedua: tag yang KINI terbukti ber-chip di luar job ini (mis. "Tag sudah ditulis" sesi
    # pendaftaran, C5, gerbang) tidak dikirim ke printer. Ditolak per item seperti ROLL_NOT_PHYSICAL (kontrak connector
    # 0.2.x: item ditolak start → dilewati, tidak dicetak) lalu dibatalkan dengan sebab yang tampil di rincian job.
    proven = await rps.outside_chip_proof(job, [by_id[i] for i in wanted if i in by_id
                                                and by_id[i].get("status") == "pending"])
    chip = []
    for iid in wanted:
        it = by_id.get(iid)
        if not it:
            rejected.append({"item_id": iid, "code": "NOT_FOUND"})
            continue
        if it.get("status") == "started" and it.get("attempt_id") == attempt_id:
            accepted.append({"item_id": iid, "replay": True, "payload_sha256": it.get("payload_sha256")})
            continue
        if it.get("status") != "pending":
            rejected.append({"item_id": iid, "code": "ITEM_NOT_PENDING", "status": it.get("status")})
            continue
        if iid in proven:
            rejected.append({"item_id": iid, "code": "CHIP_PROVEN", "status": "pending",
                             "message": f"Chip sudah terbukti ({proven[iid]}) — label tidak dicetak."})
            chip.append(iid)
            continue
        roll = rolls.get(it.get("roll_id"))
        if it.get("roll_id") and (not roll or roll.get("status") not in rfid_service.PHYSICAL_STATUSES
                                  or (roll.get("length_remaining") or 0) <= 0):
            rejected.append({"item_id": iid, "code": "ROLL_NOT_PHYSICAL", "status": (roll or {}).get("status"),
                             "message": "Roll tidak lagi stok fisik — label dibatalkan, tidak dicetak."})
            gone.append(iid)
            continue
        sebab = rps.sebab_pengganti_basi(it, roll)
        if sebab:   # G1-B — label pengganti dicetak hanya bila tag lamanya masih dipegang roll yang diam di tempat
            rejected.append({"item_id": iid, "code": "REPLACEMENT_STALE", "status": "pending",
                             "message": rps.CANCEL_REASONS[sebab]})
            basi.setdefault(sebab, []).append(iid)
            continue
        # CAS lewat $elemMatch: arrayFilters saja tetap menulis field atas (status/updated_at) walau item sudah berubah
        # (mis. baru saja DIBATALKAN operator) → dulu terhitung "accepted" dan label tetap dicetak.
        res = await db.rfid_print_jobs.update_one(
            {"id": job_id, "lease.attempt_id": attempt_id,
             "items": {"$elemMatch": {"item_id": iid, "status": "pending"}}},
            {"$set": {"items.$[it].status": "started", "items.$[it].attempt_id": attempt_id,
                      "items.$[it].started_at": now_iso(), "items.$[it].start_device_id": device["id"],
                      "status": "printing", "updated_at": now_iso()}},
            array_filters=[{"it.item_id": iid, "it.status": "pending"}])
        if res.modified_count == 1:
            accepted.append({"item_id": iid, "replay": False, "payload_sha256": it.get("payload_sha256")})
        else:
            rejected.append({"item_id": iid, "code": "ITEM_NOT_PENDING", "status": "changed"})
    if chip:
        try:   # revisi TIDAK dinaikkan (sama dengan ROLL_NOT_PHYSICAL); tag terbukti TIDAK dipensiunkan (bukan pending_print
            # lahir di job, atau CAS status pending_print gagal karena sudah aktif)
            await rps.cancel_items(job_id, actor=f"Printer {device.get('name') or device.get('code') or device['id']}",
                                   note=("Chip sudah terbukti di luar job ini: " + "; ".join(sorted({proven[i] for i in chip}))
                                         )[:400] + " — label tidak dicetak",
                                   item_ids=chip, reason_code="chip_proven", bump_revision=False)
        except HTTPException:
            pass
    for sebab, ids in basi.items():
        try:
            await rps.cancel_items(job_id, actor=f"Printer {device.get('name') or device.get('code') or device['id']}",
                                   note=rps.CANCEL_REASONS[sebab], item_ids=ids, reason_code=sebab, bump_revision=False)
        except HTTPException:
            pass
    if gone:
        try:   # revisi TIDAK dinaikkan: printer tahu nasib item ini dari jawaban start (tanpa VERSION_CONFLICT)
            await rps.cancel_items(job_id, actor=f"Printer {device.get('name') or device.get('code') or device['id']}",
                                   note="Roll tidak lagi stok fisik saat printer akan mencetak", item_ids=gone,
                                   reason_code="roll_not_physical", bump_revision=False)
        except HTTPException:
            pass
    if accepted:
        await rps.refresh_job(job_id)
    return {"accepted": accepted, "rejected": rejected, "server_time": now_iso()}


def _outcome(print_status: str, encode_status: str, rfid: bool) -> str:
    if print_status == "failed" or encode_status == "failed":
        return "failed"
    if print_status == "confirmed" and (encode_status == "confirmed" or (not rfid and encode_status == "not_applicable")):
        return "confirmed"
    return "unknown"


async def report_results(device: Dict[str, Any], job_id: str, attempt_id: str,
                         results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Hasil PER LABEL. Diterima dari attempt yang memulai item walau lease sudah habis (bukti tidak boleh hilang).
    Duplikat `result_event_id` = idempoten; isi berbeda dengan id sama = IDEMPOTENCY_CONFLICT."""
    job = await _load_for_device(device, job_id, attempt_id=attempt_id)
    rfid = job.get("kind") in rps.RFID_WRITE_KINDS
    if not results:
        raise _err(400, "SCHEMA_INVALID", "results wajib")
    acks: List[Dict[str, Any]] = []
    confirmed_now: List[str] = []
    for r in results[:200]:
        rid = str(r.get("result_event_id") or "").strip()[:100]
        iid = r.get("item_id")
        ps, es = r.get("print_status"), r.get("encode_status")
        ack: Dict[str, Any] = {"result_event_id": rid, "item_id": iid}
        if not rid or ps not in rps.PRINT_STATUSES or es not in rps.ENCODE_STATUSES or (rfid and es == "not_applicable"):
            acks.append({**ack, "status": "rejected", "error": {"code": "SCHEMA_INVALID", "message": (
                "result_event_id/print_status/encode_status tidak valid" + (
                    " (label RFID wajib status encode)" if rfid and es == "not_applicable" else ""))}})
            continue
        for _ in range(4):  # CAS per item (status sekarang) — balapan dengan keputusan operator diulang
            cur = await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0, "items.zpl": 0})
            it = next((i for i in (cur or {}).get("items") or [] if i.get("item_id") == iid), None)
            if not it:
                ack.update(status="rejected", error={"code": "NOT_FOUND", "message": "Item tidak ditemukan"})
                break
            prev = next((x for x in it.get("results") or [] if x.get("result_event_id") == rid), None)
            if prev:
                same = (prev.get("print_status"), prev.get("encode_status"), prev.get("payload_sha256")) == (
                    ps, es, r.get("payload_sha256") or prev.get("payload_sha256"))
                if same:
                    ack.update(status="duplicate", item_status=it.get("status"))
                    if it.get("status") == "confirmed" and it.get("effects") != "done":
                        confirmed_now.append(iid)   # ulangan hasil = jalur pemulihan efek (tanpa cetak ulang)
                else:
                    ack.update(status="rejected", error={"code": "IDEMPOTENCY_CONFLICT",
                                                         "message": "result_event_id sama dengan isi berbeda"})
                break
            if it.get("attempt_id") != attempt_id or it.get("status") == "pending":
                ack.update(status="rejected", error={"code": "ATTEMPT_MISMATCH" if it.get("status") != "pending"
                                                     else "NOT_STARTED",
                                                     "message": "Item tidak dimulai oleh attempt ini (start dulu)."})
                break
            if r.get("payload_sha256") and it.get("payload_sha256") and r["payload_sha256"] != it["payload_sha256"]:
                ack.update(status="rejected", error={"code": "PAYLOAD_MISMATCH",
                                                     "message": "Digest payload berbeda dari item ERP."})
                break
            outcome = _outcome(ps, es, rfid)
            current = it.get("status")
            evidence = {"source": str((r.get("evidence") or {}).get("source") or "connector")[:40],
                        "detail": str((r.get("evidence") or {}).get("detail") or "")[:300],
                        "error_code": (r.get("evidence") or {}).get("error_code"),
                        "readback_epc": (r.get("evidence") or {}).get("readback_epc"),
                        "printer_state": (r.get("evidence") or {}).get("printer_state")}
            if rfid and evidence.get("readback_epc") and ps == "confirmed" and es == "confirmed" \
                    and str(evidence["readback_epc"]).upper() != (it.get("epc") or "").upper():
                outcome, es = "failed", "failed"   # chip berisi EPC lain → label tidak sah
                evidence["detail"] = (evidence["detail"] + " | EPC baca balik berbeda dari ERP").strip(" |")
            entry = {"result_event_id": rid, "attempt_id": attempt_id, "print_status": ps, "encode_status": es,
                     "payload_sha256": r.get("payload_sha256") or it.get("payload_sha256"), "evidence": evidence,
                     "at": now_iso(), "outcome": outcome, "device_id": device["id"]}
            st: Dict[str, Any] = {"updated_at": now_iso()}
            if it.get("resolution"):
                entry["late_after_resolution"] = True
                if outcome != current:
                    st["items.$[it].conflict"] = True
            elif current in ("started", "unknown") and (current == "started" or outcome != "unknown"):
                st.update({"items.$[it].status": outcome, "items.$[it].print_status": ps,
                           "items.$[it].encode_status": es, "items.$[it].result_at": now_iso(),
                           "items.$[it].evidence": evidence})
                if outcome == "confirmed":
                    st["items.$[it].effects"] = "pending"
            elif current in ("confirmed", "failed") and outcome != current:
                st["items.$[it].conflict"] = True        # confirmed tidak dimundurkan otomatis oleh hasil lain
            # CAS lewat $elemMatch (PRN-ERP): tanpa itu field atas `updated_at` membuat modified=1 walau item berubah.
            res = await db.rfid_print_jobs.update_one(
                {"id": job_id, "items": {"$elemMatch": {"item_id": iid, "status": current,
                                                        "results.result_event_id": {"$ne": rid}}}},
                {"$set": st, "$push": {"items.$[it].results": {"$each": [entry], "$slice": -MAX_RESULTS_PER_ITEM}}},
                array_filters=[{"it.item_id": iid, "it.status": current,
                                "it.results.result_event_id": {"$ne": rid}}])
            if res.modified_count == 1:
                new_status = st.get("items.$[it].status", current)
                ack.update(status="accepted", item_status=new_status, conflict=bool(st.get("items.$[it].conflict")))
                if new_status == "confirmed":
                    confirmed_now.append(iid)
                break
        else:
            ack.update(status="rejected", error={"code": "RETRY", "message": "Item berubah bersamaan — kirim ulang"},
                       retryable=True)
        acks.append(ack)
    effects_pending = False
    if confirmed_now:
        try:
            await rps.apply_item_effects(job_id, list(dict.fromkeys(confirmed_now)))
        except Exception:  # noqa: BLE001 — hasil sudah durable; sapuan/ulangan hasil melengkapi efek
            effects_pending = True
    job = await rps.refresh_job(job_id)
    return {"acks": acks, "job_status": job.get("status"), "counts": job.get("counts"),
            "effects_pending": effects_pending or bool(job.get("effects_pending")), "server_time": now_iso()}


async def attempt_state(device: Dict[str, Any], job_id: str, attempt_id: str) -> Dict[str, Any]:
    """Status attempt untuk pemulihan connector (crash / ACK hilang): item, hasil tercatat, lease, efek.
    PRN-ERP K-A — memuat `status` per item (termasuk `cancelled`) dan `revision` job saat ini."""
    job = await _load_for_device(device, job_id, attempt_id=attempt_id)
    lease = job.get("lease") or {}
    mine = lease.get("attempt_id") == attempt_id and lease.get("device_id") == device["id"]
    items = []
    for it in job.get("items") or []:
        items.append({"item_id": it.get("item_id"), "status": it.get("status"), "attempt_id": it.get("attempt_id"),
                      "started_by_this_attempt": it.get("attempt_id") == attempt_id,
                      "payload_sha256": it.get("payload_sha256"), "print_status": it.get("print_status"),
                      "encode_status": it.get("encode_status"), "conflict": bool(it.get("conflict")),
                      "resolution": (it.get("resolution") or {}).get("action"),
                      "result_event_ids": [x.get("result_event_id") for x in it.get("results") or []],
                      "effects": it.get("effects")})
    return {"job_id": job_id, "attempt_id": attempt_id, "job_status": job.get("status"),
            "revision": job.get("revision") or 1, "lease_owned": mine,
            "lease_live": mine and (lease.get("expires_at") or "") >= now_iso(), "lease": lease if mine else None,
            "items": items, "effects_pending": bool(job.get("effects_pending")), "server_time": now_iso()}


async def legacy_ack(device: Dict[str, Any], job_id: str, attempt_id: Optional[str]) -> Dict[str, Any]:
    """RF-15 — ACK tingkat job (kontrak lama). Status + item `confirmed` + efek tertunda disimpan ATOMIK, lalu efek
    diterapkan; gagal efek → dipulihkan oleh ulangan ACK yang sama / sapuan (tanpa cetak ulang)."""
    _assert_printer(device)
    job = await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0, "items.zpl": 0})
    if not job:
        raise HTTPException(status_code=404, detail="Print job tidak ditemukan")
    if not tujuan.job_milik_printer(job, device):
        raise HTTPException(status_code=403, detail="Job bukan milik gudang device ini")
    if not attempt_id:
        raise HTTPException(status_code=400, detail="attempt_id wajib (dari pull antrean)")
    if job.get("status") != "queued":
        if job.get("printed_attempt_id") == attempt_id:
            recovered = 0
            try:
                recovered = (await rps.apply_item_effects(job_id))["applied"]
            except Exception:  # noqa: BLE001
                return {"ok": True, "status": job["status"], "replay": True, "effects_pending": True}
            return {"ok": True, "status": job["status"], "replay": True, "effects_recovered": recovered}
        if job.get("status") == "printing":
            raise HTTPException(status_code=409, detail=(
                "Job sedang dicetak per label (start/results) — laporkan hasil per label, bukan ACK job."))
        raise HTTPException(status_code=409, detail=f"Job sudah berstatus {job['status']}")
    lease = job.get("lease") or {}
    if lease.get("device_id") != device["id"] or lease.get("attempt_id") != attempt_id:
        raise HTTPException(status_code=409, detail="Lease job bukan milik printer/attempt ini")
    now = now_iso()
    if (lease.get("expires_at") or "") < now:
        raise HTTPException(status_code=409, detail="Lease job kedaluwarsa — tarik ulang antrean")
    job = await rps.ensure_item_ids(job)
    st = rps._confirm_all_update("legacy_job_ack", {
        "status": "printed", "printed_at": now, "printed_by_device": device["id"], "printed_attempt_id": attempt_id,
        "printed_via": "device", "effects_pending": True, "updated_at": now})
    if job.get("kind") not in rps.RFID_WRITE_KINDS:
        st["items.$[p].encode_status"] = "not_applicable"
    elif device.get("printer_contract") == CONTRACT:
        # PRN-ERP K11 — printer yang memakai kontrak `kn-printer-1` melapor PER LABEL (bukti baca balik). ACK tingkat
        # job dari perangkat itu = bukti CETAK saja: tag tetap `pending_print` sampai EPC terbaca di sesi verifikasi
        # (sama dengan "Tandai Tercetak"). Perangkat kontrak lama (middleware Kotlin) tidak berubah.
        st["items.$[p].encode_status"] = "unverified"
        st["items.$[p].evidence"] = {"source": "legacy_job_ack", "at": now, "chip": "unverified",
                                     "detail": "ACK tingkat job dari printer kontrak kn-printer-1 — bukan bukti chip"}
    won = await db.rfid_print_jobs.find_one_and_update(
        {"id": job_id, "status": "queued", "lease.attempt_id": attempt_id, "lease.device_id": device["id"]},
        {"$set": st, "$unset": {"lease": ""}}, array_filters=[{"p.status": {"$in": ["pending", None]}}],
        projection={"_id": 0, "items.zpl": 0})
    if not won:
        raise HTTPException(status_code=409, detail="Job berubah bersamaan — tarik ulang antrean")
    try:
        await rps.apply_item_effects(job_id)
    except Exception:  # noqa: BLE001 — status durable; efek dipulihkan (ulangan ACK / sapuan)
        await rps.refresh_job(job_id)
        return {"ok": True, "status": "printed", "effects_pending": True}
    await rps.refresh_job(job_id)
    return {"ok": True, "status": "printed"}


async def agent_config(device: Dict[str, Any]) -> Dict[str, Any]:
    _assert_printer(device, pull=True)
    await _mark_contract(device)
    profile = device_profile(device)
    return {"contract": CONTRACT, "device_id": device["id"], "device_code": device.get("code"),
            "device_name": device.get("name"), "warehouse_id": device.get("warehouse_id"),
            "enabled": device.get("enabled") is not False, "capabilities": _caps(device),
            "printer_profile": profile, "profile_key": tpl.profile_key(profile),
            "expected_responses": tpl.expected_responses(profile, True), "policies": POLICIES,
            "server_time": now_iso()}


async def telemetry(device: Dict[str, Any], body: Dict[str, Any]) -> Dict[str, Any]:
    """Heartbeat connector + kesehatan printer (dua hal berbeda). Instance lain dengan key sama → ditandai konflik.
    PRN-ERP K-D — instance pertama yang terlihat dan masih hidup = pemilik; instance lain = konflik (klaimnya ditolak);
    tanda konflik hilang sendiri sesudah 10 menit tanpa konflik baru."""
    _assert_printer(device, pull=True)
    if device.get("enabled") is not False:
        await _mark_contract(device)
    now_dt = _now()
    now = now_dt.isoformat()
    conn = body.get("connector") or {}
    prn = body.get("printer") or {}
    inst = str(body.get("instance_id") or conn.get("instance_id") or "")[:80] or None
    state = prn.get("state") if prn.get("state") in PRINTER_STATES else "unknown"
    upd: Dict[str, Any] = {
        "status": "online", "last_heartbeat": now,
        "connector_health": {"at": now, "instance_id": inst, "version": str(conn.get("version") or "")[:40],
                             "host": str(conn.get("host") or "")[:80], "uptime_s": conn.get("uptime_s"),
                             "erp_reachable": True, "ledger": conn.get("ledger") or {},
                             "status_mode": str(conn.get("status_mode") or prn.get("status_mode") or "")[:10] or None,
                             "last_error": str(conn.get("last_error") or "")[:300] or None},
        "printer_health": {"at": now, "checked_at": prn.get("checked_at") or now, "state": state,
                           "reachable": bool(prn.get("reachable")), "flags": prn.get("flags") or {},
                           "detail": str(prn.get("detail") or "")[:300], "model": str(prn.get("model") or "")[:80],
                           "last_confirmed_output_at": prn.get("last_confirmed_output_at")}}
    prev = await db.rfid_devices.find_one({"id": device["id"]}, {"_id": 0, "connector_health": 1, "status": 1,
                                                                  "last_heartbeat": 1,            # + DS-T16
                                                                  "printer_health.state": 1,      # + ulasan M6
                                                                  "enabled": 1})
    owner = None
    if (prev or {}).get("enabled") is not False:
        owner = await _seen_instance(device["id"], inst, now_dt)
    if owner:
        # K-D/M2 — konflik = ada PEMILIK lain yang masih hidup (bukan lagi "telemetri terakhir dari instance lain":
        # telemetri instance terblokir tidak lagi menimpa kesehatan, jadi pembanding itu basi). Instance terblokir
        # hanya menulis tanda konflik — kesehatan connector/printer tetap milik pemilik.
        upd = {"connector_conflict": {"at": now, "instance_id": inst, "instances": [owner.get("instance_id"), inst],
                                      "message": "Dua connector memakai key printer yang sama"}}
    res = await db.rfid_devices.update_one({"id": device["id"], "enabled": {"$ne": False}}, {"$set": upd})
    if res.matched_count and not upd.get("connector_conflict"):
        await _clear_stale_conflict(device["id"], now_dt)
    if res.matched_count and not owner:   # DS-T16 + ulasan M6 — sinyal hanya pada transisi (basi → online, state berubah)
        rfid_live.telemetri_printer(prev, state)
    return {"ok": True, "server_time": now, "device_id": device["id"],
            "conflict": bool(upd.get("connector_conflict")), "instance_blocked": bool(owner)}
