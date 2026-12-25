"""QC-06 — Tahan (HOLD) & Lepas (RELEASE) manual satu roll.

HOLD: roll `available`/`quarantine` → `blocked` (bucket blocked_qty: fisik di gudang,
tidak masuk ATP, tidak bisa dialokasikan/dijual, keputusan QC task-nya tertahan).
RELEASE: `blocked` → status sebelum ditahan. Juga melepas tahanan inspeksi
(`inspection.hold.held`, selisih warna/handfeel) yang dibaca pagar putaway.
Semua perubahan di level roll + rebuild_balance (SSOT) + `hold_history` untuk jejak.

FIX-2 (audit B3a SSOT-3, keputusan koordinator #2) — tahan INSPEKSI (MD Quality / 4-point: warna/handfeel beda dari
sample, `inspection.hold.held`) kini juga mengubah status roll ke `blocked` lewat `sync_inspection_hold` (satu
representasi "ditahan"): saldo, alokasi SO, pemilih roll, dan katalog otomatis tidak menghitungnya Tersedia. Pelepasan
(MD Quality / manajer, atau QC-06 `release_roll`) mengembalikan status sebelum ditahan.

G5-B — menahan roll tetap boleh walau rollnya sudah dijanjikan ke pesanan (kainnya memang bermasalah): janjinya langsung pindah
ke barang lain dan salesnya dikabari; begitu dilepas, rollnya ditawarkan lagi ke pesanan yang menunggu (`hak_roll.sesudah_fakta`).
"""
from typing import Any, Dict, Optional
from db import db
from core_utils import now_iso, safe_doc
from services import hak_roll
from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll (CAS + jejak + saldo)

HOLDABLE_STATUSES = ("available", "quarantine")
HOLD_STATUS = "blocked"
INSPECTION_HOLD_SOURCE = "inspection"


def _entry(action: str, reason: str, actor: Dict[str, Any], status_from: str, status_to: str) -> Dict[str, Any]:
    return {"action": action, "reason": reason, "by": actor.get("name", ""), "by_id": actor.get("id", ""),
            "at": now_iso(), "status_from": status_from, "status_to": status_to}


async def hold_roll(roll: Dict[str, Any], reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    reason = (reason or "").strip()
    if len(reason) < 5:   # keputusan K-14 (26 Okt) — alasan minimum seragam 5 huruf
        raise ValueError("Alasan tahan wajib diisi (min. 5 karakter).")
    status = roll.get("status")
    if status not in HOLDABLE_STATUSES:
        raise ValueError(f"Roll berstatus '{status}' tidak dapat ditahan (hanya Tersedia/Karantina).")
    if roll.get("earmarked_for"):
        raise ValueError("Roll sedang di-peg untuk pelanggan — lepas peg dulu sebelum ditahan.")
    now = now_iso()
    hold = {"held": True, "reason": reason, "by": actor.get("name", ""), "at": now, "prev_status": status}
    if not await _rs.transition(roll["id"], HOLD_STATUS, from_=status, reason=f"ditahan: {reason}",
                                actor=actor.get("name", ""), action="hold", extra_set={"hold": hold},
                                push={"hold_history": _entry("hold", reason, actor, status, HOLD_STATUS)}):
        raise ValueError("Status roll berubah bersamaan — muat ulang lalu coba lagi.")
    if status == "available":
        await hak_roll.sesudah_fakta([roll])
    return safe_doc(await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))


async def release_roll(roll: Dict[str, Any], note: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    note = (note or "").strip()
    if len(note) < 5:     # keputusan K-14
        raise ValueError("Catatan pelepasan wajib diisi (min. 5 karakter).")
    insp_hold = ((roll.get("inspection") or {}).get("hold") or {})
    now = now_iso()
    if roll.get("status") == HOLD_STATUS and (roll.get("hold") or {}).get("held"):
        prev = roll["hold"].get("prev_status") or "available"
        upd = {"$set": {"status": prev, "hold": {**roll["hold"], "held": False, "released_by": actor.get("name", ""),
                                                 "released_at": now, "release_note": note},
                        "updated_at": now},
               "$push": {"hold_history": _entry("release", note, actor, HOLD_STATUS, prev)}}
        if insp_hold.get("held"):
            upd["$set"]["inspection.hold.held"] = False
        if not await _rs.transition(roll["id"], prev, from_=HOLD_STATUS, reason=f"tahanan dilepas: {note}",
                                    actor=actor.get("name", ""), action="hold_release",
                                    extra_set={k: v for k, v in upd["$set"].items() if k not in ("status", "updated_at")},
                                    push=upd["$push"]):
            raise ValueError("Status roll berubah bersamaan — muat ulang lalu coba lagi.")
        if prev == "available":
            await hak_roll.sesudah_fakta([roll])
    elif insp_hold.get("held"):
        st = roll.get("status", "")
        await db.inventory_rolls.update_one(
            {"id": roll["id"]},
            {"$set": {"inspection.hold.held": False, "inspection.hold.released_by": actor.get("name", ""),
                      "inspection.hold.released_at": now, "updated_at": now},
             "$push": {"hold_history": _entry("release_inspection_hold", note, actor, st, st)}})
    else:
        raise ValueError("Roll tidak sedang ditahan.")
    return safe_doc(await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))


async def held_rolls_for_task(task_id: str) -> list:
    return await db.inventory_rolls.find({"qc_task_id": task_id, "status": HOLD_STATUS},
                                         {"_id": 0, "id": 1, "roll_no": 1}).to_list(None)


async def sync_inspection_hold(roll_id: str, actor: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """FIX-2 (B3a SSOT-3, keputusan #2) — selaraskan status roll dengan tahan inspeksi (`inspection.hold.held`).

    * ditahan & status Tersedia/Karantina → `blocked` (`hold.source = "inspection"`, `prev_status` dicatat);
    * tidak ditahan lagi & status `blocked` karena inspeksi → status sebelum ditahan.
    Roll ber-peg pelanggan (`earmarked_for`) atau berstatus lain tidak diubah (bendera tetap dibaca predikat stok).
    Idempoten. Mengembalikan status baru bila berubah, selain itu None."""
    actor = actor or {"name": "Sistem"}
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll:
        return None
    ih = ((roll.get("inspection") or {}).get("hold") or {})
    st = roll.get("status")
    hold = roll.get("hold") or {}
    now = now_iso()
    if ih.get("held"):
        if st not in HOLDABLE_STATUSES or roll.get("earmarked_for"):
            return None
        reason = (ih.get("reason") or "Ditahan inspeksi (warna/handfeel beda dari sample)").strip()
        new_hold = {"held": True, "reason": reason, "source": INSPECTION_HOLD_SOURCE,
                    "by": ih.get("by") or actor.get("name", ""), "at": now, "prev_status": st}
        if not await _rs.transition(roll_id, HOLD_STATUS, from_=st, reason=f"ditahan inspeksi: {reason}",
                                    actor=actor.get("name", ""), action="hold_inspection", extra_set={"hold": new_hold},
                                    push={"hold_history": _entry("hold_inspection", reason, actor, st, HOLD_STATUS)}):
            return None
        if st == "available":
            await hak_roll.sesudah_fakta([roll])
        return HOLD_STATUS
    if st == HOLD_STATUS and hold.get("held") and hold.get("source") == INSPECTION_HOLD_SOURCE:
        prev = hold.get("prev_status") or "available"
        note = (ih.get("release_reason") or "Tahanan inspeksi dilepas").strip()
        if not await _rs.transition(
                roll_id, prev, from_=HOLD_STATUS, reason=f"tahanan inspeksi dilepas: {note}", actor=actor.get("name", ""),
                action="release_inspection_hold",
                extra_set={"hold": {**hold, "held": False, "released_by": actor.get("name", ""), "released_at": now,
                                    "release_note": note}},
                push={"hold_history": _entry("release_inspection_hold", note, actor, HOLD_STATUS, prev)}):
            return None
        if prev == "available":
            await hak_roll.sesudah_fakta([roll])
        return prev
    return None
