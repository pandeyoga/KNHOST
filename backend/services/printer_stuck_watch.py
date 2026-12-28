"""Sesi 15 — label tertahan: antrean label menunggu > N menit tanpa printer online di gudang itu. G1-B — label yang
ditujukan ke satu printer (gudang mana pun) dinilai dari printer itu.

Kepala gudang (warehouse_admin) + manager entitas diberi tahu; satu notifikasi per gudang
selama antrean belum bersih (dedupe ref `printer_stuck:<wh>` scope unread).
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from db import db
from core_utils import now_iso
from services.notification_service import create_notification

# KP-T7 (KP-20) — batas "label tertahan" (dulu konstanta STUCK_MINUTES 30) kini `notif.printer_stuck_minutes` per PT
# pemilik antrean. Perilaku job (antrean & printer tidak diubah) tetap.
HEARTBEAT_MINUTES = 5


def _pipeline(age_cutoff: str, kunci: Optional[Dict[str, Any]] = None) -> list:
    match: Dict[str, Any] = {"status": "queued", "created_at": {"$lte": age_cutoff}}
    if kunci is not None:
        match["warehouse_id"] = kunci.get("wh")
        match["target_device_id"] = kunci["prn"] if kunci.get("prn") else {"$in": [None, ""]}
    return [
        {"$match": match},
        {"$group": {"_id": {"wh": "$warehouse_id", "prn": {"$ifNull": ["$target_device_id", ""]}},
                    "printer_name": {"$first": "$target_device_name"}, "labels": {"$sum": "$item_count"}, "jobs": {"$sum": 1},
                    "oldest": {"$min": "$created_at"}, "entity_id": {"$first": "$owner_entity_id"},
                    "warehouse_name": {"$first": "$warehouse_name"}}},
    ]


async def scan(stuck_minutes: Optional[int] = None) -> Dict[str, Any]:
    """`stuck_minutes` diisi = satu batas untuk semua gudang; kosong = `notif.printer_stuck_minutes` per PT antrean.

    KP-T7 — kueri memakai batas TERKECIL di antara grup + PT aktif; gudang yang PT-nya berbatas lebih besar dihitung
    ulang dengan batasnya sendiri (bawaan semua 30 → satu kueri, hasil sama dengan sebelum unit ini)."""
    from services import reminder_policy as policy
    batas = policy.per_pt("notif.printer_stuck_minutes")
    now = datetime.now(timezone.utc)
    if stuck_minutes is None:
        terkecil = min([int(await batas(e)) for e in ["", *await policy.active_entity_ids()]])
    else:
        terkecil = int(stuck_minutes)
    hb_cutoff = (now - timedelta(minutes=HEARTBEAT_MINUTES)).isoformat()
    age_cutoff = (now - timedelta(minutes=terkecil)).isoformat()
    hidup = await db.rfid_devices.find({"type": "printer", "last_heartbeat": {"$gte": hb_cutoff}},
                                       {"_id": 0, "id": 1, "warehouse_id": 1}).to_list(None)
    online_wh, online_prn = {d.get("warehouse_id") for d in hidup}, {d["id"] for d in hidup}
    rows = await db.rfid_print_jobs.aggregate(_pipeline(age_cutoff)).to_list(None)
    notified = 0
    stuck = []
    for r in rows:
        kunci = r["_id"]
        wh, prn = kunci.get("wh"), kunci.get("prn") or ""
        if (prn in online_prn) if prn else (wh in online_wh):
            continue
        menit = terkecil if stuck_minutes is not None else int(await batas(r.get("entity_id")))
        if menit != terkecil:
            ulang = await db.rfid_print_jobs.aggregate(
                _pipeline((now - timedelta(minutes=menit)).isoformat(), kunci)).to_list(1)
            if not ulang:
                continue
            r = ulang[0]
        age_min = int((now - datetime.fromisoformat(r["oldest"])).total_seconds() // 60)
        stuck.append({"warehouse_id": wh, "labels": r["labels"], "jobs": r["jobs"], "age_minutes": age_min})
        ref = f"printer_stuck:{wh}" + (f":{prn}" if prn else "")
        nama = r.get("printer_name") or "tujuan"
        n = await create_notification(
            notif_type="printer_stuck", ref=ref,
            title=f"Label tertahan di {r.get('warehouse_name') or wh}",
            body=(f"{r['labels']} label ({r['jobs']} job) menunggu printer {nama} menyala, sudah {age_min} menit. "
                  "Nyalakan printer itu, atau pindahkan labelnya ke printer lain." if prn else
                  f"{r['labels']} label ({r['jobs']} job) menunggu {age_min} menit tanpa printer online. "
                  "Nyalakan/cek printer label gudang, pindahkan ke printer lain, atau cetak lewat browser."),
            severity="warning", link="operations", entity_id=r.get("entity_id"),
            recipient_role="warehouse_admin", dedupe=True, dedupe_scope="unread")
        if n:
            notified += 1
            await create_notification(
                notif_type="printer_stuck", ref=f"{ref}:manager",
                title=f"Label tertahan di {r.get('warehouse_name') or wh}",
                body=f"{r['labels']} label menunggu {age_min} menit; "
                     + (f"printer {nama} mati." if prn else "printer gudang offline."),
                severity="warning", link="operations", entity_id=r.get("entity_id"),
                recipient_role="manager", dedupe=True, dedupe_scope="unread")
    return {"checked_at": now_iso(), "stuck": stuck, "notified": notified, "threshold_minutes": terkecil}


async def job_printer_stuck_watch() -> Dict[str, Any]:
    res = await scan()
    detail = (f"{len(res['stuck'])} gudang label tertahan > {res['threshold_minutes']} menit"
              if res["stuck"] else "tidak ada label tertahan")
    return {"ok": True, "detail": detail, **res}
