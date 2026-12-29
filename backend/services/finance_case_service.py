"""FASE G-9 — PUSAT KASUS KEUANGAN (Finance Exception Desk).

MASALAH NYATA
-------------
Uang tidak selalu masuk rapi. Pelanggan salah transfer rekening, transfer ke rekening
pribadi karyawan, bayar dua kali, bayar invoice yang salah, nominal terpotong biaya bank,
giro ditolak, atau uang masuk tanpa identitas. Sebelum fase ini penyelesaiannya hidup di
kepala orang keuangan: tanpa antrean, tanpa SLA, tanpa bukti, dan sering lewat **edit
senyap**. FASE G-8 menutup satu ujungnya (dana tak dikenal masuk akun titipan 2-1950
berikut jurnalnya) — tetapi titipan itu belum punya tempat untuk **diselesaikan**.

DESAIN
------
Satu **kasus bernomor** (`<ENT>/CASE-#####`) per masalah, dengan **playbook** per jenis
(lihat `finance_case_playbooks.py`). Penyelesaian:
1. wajib **alasan berlabel** (taksonomi G-1 `amendment_reasons.applies_to='finance_case'`),
2. wajib **lampiran bukti** untuk jenis yang menyangkut klaim pihak lain,
3. wajib **persetujuan** bila nominalnya di atas ambang (Pusat Pengaturan),
4. selalu **melahirkan dokumen turunan** nyata (jurnal / kas / kwitansi / nota denda),
5. tercatat **dua arah** di peta relasi dokumen (G-4) sehingga auditor bisa menelusuri.

Antreannya **nyata**: `scan()` membuat kasus sendiri dari titipan dana yang menganggur
dan pembayaran yang terlihat dobel — bukan menunggu orang mengetik kasus.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, next_doc_number, now_iso, safe_doc, rupiah
from db import db
from services import finance_case_actions as acts
from config_registry import default_of   # KF-T3 — cadangan = bawaan registry
from services.config_resolver import value_of
from services.finance_case_playbooks import (
    BY_CODE, CASE_TYPES, PLAYBOOKS, action_or_fail, playbook_or_fail,
)
from role_registry import role_in, role_label, setara_untuk  # peran acuan dikenali (keputusan owner 2026-10-21)
logger = logging.getLogger(__name__)


COLL = "finance_cases"
REASON_DOC_TYPE = "finance_case"          # `amendment_reasons.applies_to` (taksonomi G-1)
GROUP_ENTITY = "all"
EPS = 0.01
OPEN_STATUSES = ("open", "in_progress")
STATUSES = ("open", "in_progress", "resolved", "rejected")

CFG_KEYS = (
    "case.sla_hours", "case.sla_hours_high", "case.high_amount_threshold",
    "case.require_evidence", "case.require_approval_above", "case.approver_role",
    "case.refund_max_amount", "case.duplicate_window_days", "case.holding_case_after_days",
    "case.auto_bank_charge_max", "case.escalate_on_sla_breach", "case.auto_scan_enabled",
)


class CaseError(ValueError):
    """Kesalahan kasus keuangan dengan pesan siap tampil (Bahasa Indonesia)."""


def _rp(v: Any) -> str:
    """Alias tipis ke `core_utils.rupiah` — satu sumber format uang untuk seluruh backend."""
    return rupiah(v)


def _round(n: Any) -> float:
    return round(float(n or 0), 2)


# ═════════════════════════════════════════════════════════════════════════════
#  KONFIGURASI (Pusat Pengaturan — tidak ada angka sihir di kode)
# ═════════════════════════════════════════════════════════════════════════════
async def policy(entity_id: str = "") -> Dict[str, Any]:
    ctx = {"entity_id": entity_id or ""}
    raw = {k.split(".", 1)[1]: await value_of(k, ctx) for k in CFG_KEYS}
    return {
        # G2-D (05-A5-3) — registry `min=1`: cadangan = bawaan registry (bukan angka sendiri).
        "sla_hours": int(raw.get("sla_hours") or default_of("case.sla_hours")),
        "sla_hours_high": int(raw.get("sla_hours_high") or default_of("case.sla_hours_high")),
        "high_amount": float(raw.get("high_amount_threshold") or 0),
        "require_evidence": bool(raw.get("require_evidence")),
        "approval_above": float(raw.get("require_approval_above") or 0),
        "approver_role": str(raw.get("approver_role") or "manager").lower(),
        "refund_max": float(raw.get("refund_max_amount") or 0),
        "dup_window_days": int(raw.get("duplicate_window_days") or default_of("case.duplicate_window_days")),
        # KF-T3 (KF-10) — registry `min=1`: 0 tidak bisa disimpan; cadangan = bawaan registry (bukan angka sendiri).
        "holding_days": int(raw.get("holding_case_after_days") or default_of("case.holding_case_after_days")),
        "auto_charge_max": float(raw.get("auto_bank_charge_max") or 0),
        "escalate": bool(raw.get("escalate_on_sla_breach")),
        "auto_scan": bool(raw.get("auto_scan_enabled")),
    }


def priority_of(amount: float, pol: Dict[str, Any]) -> str:
    high = float(pol.get("high_amount") or 0)
    return "tinggi" if high > 0 and _round(amount) >= high else "normal"


def sla_hours_of(amount: float, pol: Dict[str, Any]) -> int:
    return int(pol["sla_hours_high"] if priority_of(amount, pol) == "tinggi"
               else pol["sla_hours"])


def _due_at(created_at: str, hours: int) -> str:
    try:
        base = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
    except ValueError:
        base = datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return (base + timedelta(hours=int(hours or 0))).isoformat()


def _age_hours(created_at: str) -> float:
    try:
        base = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return round((datetime.now(timezone.utc) - base).total_seconds() / 3600.0, 2)


# ═════════════════════════════════════════════════════════════════════════════
#  LABEL ALASAN & BENTUK KASUS
# ═════════════════════════════════════════════════════════════════════════════
async def reasons() -> List[Dict[str, Any]]:
    from services.amendment_service import ensure_reasons
    await ensure_reasons()
    rows = await db.amendment_reasons.find(
        {"applies_to": REASON_DOC_TYPE, "status": {"$ne": "inactive"}}, {"_id": 0}
    ).sort("label", 1).to_list(100)
    return [safe_doc(r) for r in rows]


async def _reason_labels(codes: List[str]) -> str:
    """Nama-nama label yang sah, untuk pesan penolakan yang MENUNTUN (bukan kode mentah)."""
    if not codes:
        return ""
    rows = await db.amendment_reasons.find(
        {"code": {"$in": list(codes)}}, {"_id": 0, "code": 1, "label": 1}).to_list(50)
    by = {r["code"]: r.get("label") or r["code"] for r in rows}
    return ", ".join(f"\u201c{by.get(c, c)}\u201d" for c in codes)


async def _reason_or_fail(code: str, case_type: str = "") -> Dict[str, Any]:
    """Label alasan WAJIB ada, aktif, milik domain kasus keuangan, DAN nyambung dengan
    jenis kasusnya.

    Kenapa syarat terakhir ditambahkan (temuan penutupan FASE G-9): tanpa itu, kasus
    “Dana masuk tak dikenal” bisa ditutup dengan alasan “Cek / giro ditolak bank”.
    INV-CASE-01 tetap HIJAU karena ia hanya memeriksa ADA alasan, sehingga jejak yang
    dibaca auditor justru menyesatkan. Daftar sahnya = `reason_codes` pada playbook
    (satu sumber kebenaran di `services/finance_case_playbooks.py`).
    """
    code = (code or "").strip()
    if not code:
        raise CaseError(
            "Alasan penyelesaian wajib dipilih — keputusan atas uang harus berlabel "
            "supaya bisa dibaca auditor.")
    row = await db.amendment_reasons.find_one({"code": code}, {"_id": 0})
    if not row or row.get("status") == "inactive":
        raise CaseError(f"Label alasan '{code}' tidak ada / tidak aktif")
    applies = row.get("applies_to") or []
    if REASON_DOC_TYPE not in applies:
        raise CaseError(
            f"Label alasan '{row.get('label', code)}' bukan untuk kasus keuangan")
    allowed = list((BY_CODE.get(case_type or "", {}) or {}).get("reason_codes") or [])
    if allowed and code not in allowed:
        pb_label = BY_CODE.get(case_type, {}).get("label", case_type)
        raise CaseError(
            f"Alasan \u201c{row.get('label', code)}\u201d tidak nyambung dengan jenis kasus "
            f"\u201c{pb_label}\u201d. Alasan yang sah untuk jenis ini: "
            f"{await _reason_labels(allowed)}.")
    return row


def _scope_q(entity_ids: Optional[List[str]]) -> Dict[str, Any]:
    if entity_ids is None:
        return {}
    ids = list(entity_ids)
    if GROUP_ENTITY not in ids:
        ids.append(GROUP_ENTITY)
    return {"entity_id": {"$in": ids}}


async def _enrich(c: Dict[str, Any], pol: Dict[str, Any]) -> Dict[str, Any]:
    pb = BY_CODE.get(c.get("case_type"), {})
    hours = sla_hours_of(c.get("amount"), pol)
    due = c.get("sla_due_at") or _due_at(c.get("created_at", now_iso()), hours)
    overdue = (c.get("status") in OPEN_STATUSES
               and str(due) < now_iso())
    return {
        **safe_doc(c),
        "case_type_label": pb.get("label", c.get("case_type", "")),
        "playbook": pb.get("playbook", []),
        "actions": pb.get("actions", []),
        "moves_cash": bool(pb.get("moves_cash", True)),
        "needs_evidence": bool(pb.get("needs_evidence")),
        "reason_codes": list(pb.get("reason_codes") or []),
        "priority": priority_of(c.get("amount"), pol),
        "sla_hours": hours,
        "sla_due_at": due,
        "age_hours": _age_hours(c.get("created_at", now_iso())),
        "overdue": bool(overdue),
    }


async def get(case_id: str, entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    c = await db[COLL].find_one({"id": case_id}, {"_id": 0})
    if not c:
        raise HTTPException(status_code=404, detail="Kasus tidak ditemukan")
    ent = c.get("entity_id") or ""
    if entity_ids is not None and ent and ent != GROUP_ENTITY and ent not in entity_ids:
        raise HTTPException(status_code=403, detail="Tidak berwenang atas kasus entitas ini")
    return await _enrich(c, await policy(ent))


async def list_cases(entity_ids: Optional[List[str]] = None, status: str = "",
                     case_type: str = "", assignee: str = "", overdue_only: bool = False,
                     limit: int = 200, customer_id: str = "",
                     pemilik: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """`pemilik` = klausa cakupan pemilik pemanggil (`owner_scope.klausa_pemilik`; `None` = tanpa saringan)."""
    q: Dict[str, Any] = {**_scope_q(entity_ids), **({"$and": [pemilik]} if pemilik else {})}
    if customer_id:   # MN-T3 — kartu pelanggan › Denda & Kasus
        q["customer_id"] = customer_id
    if status:
        q["status"] = status
    if case_type:
        q["case_type"] = case_type
    if assignee:
        q["assignee"] = assignee
    rows = await db[COLL].find(q, {"_id": 0}).sort("created_at", -1).to_list(int(limit or 200))
    pol = await policy((entity_ids or [""])[0] if entity_ids else "")
    out = [await _enrich(r, pol) for r in rows]
    if overdue_only:
        out = [r for r in out if r["overdue"]]
    # prioritas tinggi & terlambat naik ke atas antrean
    out.sort(key=lambda r: (0 if r["overdue"] else 1,
                            0 if r["priority"] == "tinggi" else 1,
                            str(r.get("created_at") or "")))
    return out


async def stats(entity_ids: Optional[List[str]] = None,
                pemilik: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    rows = await list_cases(entity_ids, limit=2000, pemilik=pemilik)
    open_rows = [r for r in rows if r["status"] in OPEN_STATUSES]
    return {
        "total": len(rows),
        "open": len(open_rows),
        "in_progress": len([r for r in rows if r["status"] == "in_progress"]),
        "resolved": len([r for r in rows if r["status"] == "resolved"]),
        "rejected": len([r for r in rows if r["status"] == "rejected"]),
        "by_status": {s: len([r for r in rows if r["status"] == s]) for s in {r["status"] for r in rows}},
        "overdue": len([r for r in open_rows if r["overdue"]]),
        "money_at_stake": _round(sum(r.get("amount") or 0 for r in open_rows)),
        "oldest_age_hours": max([r["age_hours"] for r in open_rows], default=0),
        "by_type": [
            {"case_type": t, "label": BY_CODE[t]["label"],
             "open": len([r for r in open_rows if r["case_type"] == t]),
             "total": len([r for r in rows if r["case_type"] == t])}
            for t in CASE_TYPES
            if any(r["case_type"] == t for r in rows)
        ],
    }


# ═════════════════════════════════════════════════════════════════════════════
#  SIKLUS: BUAT → TINDAK → SELESAI / TOLAK
# ═════════════════════════════════════════════════════════════════════════════
def _event(event: str, label: str, actor: str = "", note: str = "") -> Dict[str, Any]:
    return {"event": event, "label": label, "actor": actor, "note": note, "at": now_iso()}


async def create_case(payload: Dict[str, Any], actor: Dict[str, Any],
                      entity_ids: Optional[List[str]] = None,
                      active_entity: str = "", auto: str = "",
                      allow_no_entity: bool = False) -> Dict[str, Any]:
    """`allow_no_entity` hanya untuk alat migrasi yang justru melaporkan uang tanpa pemilik PT (kasus `salah_entitas`
    E7e): kasus tetap terlihat, tetapi tidak bisa diselesaikan (`assert_case_refs`) — hanya ditolak lalu dibuat ulang."""
    pb = playbook_or_fail(payload.get("case_type", ""))
    ent = (payload.get("entity_id") or active_entity or "").strip()
    if (not ent or ent == GROUP_ENTITY) and not allow_no_entity:   # PK-09 E9 — uang kasus selalu milik satu PT
        raise CaseError("Kasus keuangan harus milik satu PT. Pilih PT dulu.")
    if entity_ids is not None and ent and ent != GROUP_ENTITY and ent not in entity_ids:
        raise HTTPException(status_code=403, detail="Tidak berwenang membuat kasus entitas ini")
    src = payload.get("source") or {}
    if src.get("id"):
        dup = await db[COLL].find_one(
            {"case_type": pb["code"], "source.id": src["id"],
             "status": {"$in": list(OPEN_STATUSES)}}, {"_id": 0})
        if dup:
            raise CaseError(
                f"Sumber ini sudah punya kasus {dup.get('number')} yang belum selesai — "
                "buka kasus itu, jangan membuat kasus kembar.")
    pol = await policy(ent)
    amount = _round(payload.get("amount"))
    number = await next_doc_number(COLL, "number", "CASE-", entity_id=ent or None)
    now = now_iso()
    doc: Dict[str, Any] = {
        "id": new_id("fcs"), "number": number, "entity_id": ent,
        "case_type": pb["code"], "case_type_label": pb["label"],
        "title": (payload.get("title") or pb["label"]).strip(),
        "description": (payload.get("description") or "").strip(),
        "amount": amount,
        "customer_id": payload.get("customer_id") or "",
        "supplier_id": payload.get("supplier_id") or "",
        "order_ids": list(payload.get("order_ids") or []),
        "source": {"kind": src.get("kind") or "manual", "id": src.get("id") or "",
                   "label": src.get("label") or ""},
        "status": "open", "assignee": payload.get("assignee") or "",
        "attachments": list(payload.get("attachments") or []),
        "sla_hours": sla_hours_of(amount, pol),
        "sla_due_at": _due_at(now, sla_hours_of(amount, pol)),
        "escalation_level": 0, "escalated_at": "",
        "reason_code": "", "reason_label": "",
        "resolution": {}, "documents": [],
        "approved_by": "", "approved_at": "",
        "resolved_by": "", "resolved_at": "",
        "auto_source": auto,
        "timeline": [_event("dibuka", f"Kasus dibuka: {pb['label']}"
                            + (f" (otomatis · {auto})" if auto else ""),
                            actor.get("name", ""), (payload.get("description") or "")[:200])],
        "refs": [],
        "created_by": actor.get("name", ""), "created_by_id": actor.get("id", ""),   # G1-E — jejak pemilik lewat id
        "created_at": now, "updated_at": now,
    }
    try:
        await db[COLL].insert_one(dict(doc))
    except Exception as exc:  # noqa: BLE001
        from indexes import is_duplicate_on
        if is_duplicate_on(exc, "case_type", "source.id"):   # PK-14 (W8) — kasus kembar lahir bersamaan
            raise CaseError("Sumber ini sudah punya kasus yang belum selesai. "
                            "Buka kasus itu, jangan membuat kasus kembar.") from exc
        raise
    await _link_source(doc)
    await _notify_new(doc)
    return await get(doc["id"], entity_ids)


async def _link_source(doc: Dict[str, Any]) -> None:
    """FASE G-4 — kasus adalah DOKUMEN: menaut sumbernya dua arah."""
    try:
        from services import doc_refs_service as refs
        src = doc.get("source") or {}
        mapping = {"ar_receipt": "ar_receipt", "vendor_bill": "vendor_bill"}
        dst_type = mapping.get(src.get("kind") or "")
        if dst_type and src.get("id"):
            await refs.safe_link(("finance_case", doc["id"]), (dst_type, src["id"]),
                                 "parent", note="kasus keuangan atas dokumen ini")
        for oid in doc.get("order_ids") or []:
            await refs.safe_link(("finance_case", doc["id"]), ("sales_order", oid),
                                 "settles", note="kasus keuangan pesanan ini")
    except Exception as exc:  # noqa: BLE001 — jejak relasi pelengkap, bukan syarat sah
        logger.warning("[_link_source] efek samping gagal diabaikan: %s", exc)  # KN-C10


async def _notify_new(doc: Dict[str, Any]) -> None:
    try:
        from services.notification_service import create_notification
        await create_notification(
            notif_type="finance_case", severity="warning",
            title=f"Kasus keuangan baru: {doc['case_type_label']}",
            body=(f"{doc['number']} · {_rp(doc.get('amount'))} · "
                  f"batas waktu {doc.get('sla_hours')} jam."),
            link="finance-cases", entity_id=doc.get("entity_id") or None,
            recipient_role="manager", ref=doc["id"],
            action_type="finance_case", action_id=doc["id"], action_role="manager")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[_notify_new] efek samping gagal diabaikan: %s", exc)  # KN-C10


async def _touch(case_id: str, sets: Dict[str, Any], event: Dict[str, Any]) -> None:
    await db[COLL].update_one({"id": case_id}, {
        "$set": {**sets, "updated_at": now_iso()}, "$push": {"timeline": event}})


async def add_note(case_id: str, note: str, attachments: List[Dict[str, Any]],
                   actor: Dict[str, Any],
                   entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    c = await get(case_id, entity_ids)
    if c["status"] in ("resolved", "rejected"):
        raise CaseError("Kasus sudah ditutup — buka kembali dulu bila perlu ditambah catatan")
    sets: Dict[str, Any] = {}
    if attachments:
        sets["attachments"] = list(c.get("attachments") or []) + list(attachments)
    label = "Catatan ditambahkan"
    if attachments:
        label = f"Bukti dilampirkan ({len(attachments)} berkas)"
    await _touch(case_id, sets, _event("catatan", label, actor.get("name", ""), note))
    return await get(case_id, entity_ids)


async def assign(case_id: str, assignee: str, actor: Dict[str, Any],
                 entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    c = await get(case_id, entity_ids)
    if c["status"] in ("resolved", "rejected"):
        raise CaseError("Kasus sudah ditutup")
    name = (assignee or "").strip()
    await _touch(case_id,
                 {"assignee": name,
                  "status": "in_progress" if c["status"] == "open" else c["status"]},
                 _event("ditugaskan", f"Penanggung jawab: {name or '(dikosongkan)'}",
                        actor.get("name", "")))
    return await get(case_id, entity_ids)


def _assert_evidence(case: Dict[str, Any], pb: Dict[str, Any], pol: Dict[str, Any],
                     extra: List[Dict[str, Any]]) -> None:
    if not (pb.get("needs_evidence") and pol["require_evidence"]):
        return
    if (case.get("attachments") or []) or extra:
        return
    raise CaseError(
        f"Jenis kasus '{pb['label']}' wajib disertai lampiran bukti (mis. foto bukti "
        "transfer atau surat pernyataan) sebelum bisa ditutup.")


def _assert_authority(action: Dict[str, Any], amount: float, pol: Dict[str, Any],
                      actor: Dict[str, Any]) -> str:
    """Ambang nominal & peran untuk penyelesaian yang memindahkan uang keluar."""
    role = (actor.get("role") or "").lower()
    need = pol["approver_role"] or "manager"
    limit = float(pol["approval_above"] or 0)
    amt = _round(amount)
    if limit <= 0 or amt < limit:
        return ""
    # §3 Z6 (uji peran kustom 18 Nov, agen A) — pesan memakai LABEL peran, bukan id (`manager`/`admin`).
    ids = [need, "admin"]
    labels = list(dict.fromkeys(role_label(x) for x in ids + setara_untuk(ids)))   # K-FIN-01: + peran setara
    siapa = labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " atau " + labels[-1]
    if not role_in(role, (need, "admin")):
        raise CaseError(
            f"Penyelesaian {_rp(amt)} melebihi ambang persetujuan {_rp(limit)} — "
            f"wajib diputus {siapa}. Tugaskan kasus ini ke penyetuju.")
    cap = float(pol["refund_max"] or 0)
    if action.get("sensitive") and cap > 0 and amt > cap + EPS and role != "admin":
        raise CaseError(
            f"Nominal {_rp(amt)} melebihi batas keputusan {role_label(need)} ({_rp(cap)}) — "
            f"harus {role_label('admin')}/direksi.")
    return need


async def assert_case_refs(case: Dict[str, Any], payload: Dict[str, Any],
                           entity_ids: Optional[List[str]] = None,
                           assigned_ids: Optional[List[str]] = None) -> None:
    """PK-09 E10 — semua rujukan dari isi permintaan (pelanggan, pesanan, kwitansi, rekening, pemasok, PT pemilik)
    wajib milik PT kasus (dan pelanggan kasus). Dipanggil SEBELUM wewenang dan klaim; pelanggaran → `CaseError`, tanpa
    tulisan apa pun. PK-25 — PT pemilik tagihan diadu dengan PENUGASAN pengguna (`assigned_ids`, bila dikirim router),
    bukan PT yang sedang aktif di layar: kasus salah PT memang diselesaikan dari PT penerima uang."""
    ent = case.get("entity_id") or ""
    if not ent or ent == GROUP_ENTITY:
        raise CaseError("Kasus ini belum punya PT, jadi tidak bisa diselesaikan. Tolak lalu buat ulang di PT yang benar.")
    case_cust = case.get("customer_id") or ""
    req_cust = (payload.get("customer_id") or "").strip()
    if req_cust:
        cust = await db.customers.find_one({"id": req_cust}, {"_id": 0, "entity_id": 1}) or {}
        if (case_cust and req_cust != case_cust) or (cust.get("entity_id") or ent) not in (ent, GROUP_ENTITY):
            raise CaseError("Pelanggan pada permintaan berbeda dengan pelanggan kasus.")
    eff_cust = case_cust or req_cust
    order_ent = ent
    if payload.get("action") == "settlement_antar_entitas":
        owner = (payload.get("owner_entity_id") or "").strip()
        tugas = assigned_ids if assigned_ids is not None else entity_ids
        if owner and tugas is not None and owner not in tugas:
            raise CaseError("Anda tidak ditugaskan di PT pemilik tagihan yang dipilih.")
        order_ent = owner or ent
    oids = [payload.get(k) for k in ("order_id", "from_order_id", "to_order_id")]
    oids += [a.get("order_id") for a in (payload.get("allocations") or [])]
    for oid in [o for o in oids if o]:
        o = await db.sales_orders.find_one({"id": oid}, {"_id": 0, "entity_id": 1, "customer_id": 1, "number": 1})
        if not o or (o.get("entity_id") or "") != order_ent:
            raise CaseError(f"Pesanan {(o or {}).get('number') or oid} bukan milik PT kasus ini.")
        if eff_cust and (o.get("customer_id") or "") != eff_cust:
            raise CaseError(f"Pesanan {o.get('number') or oid} bukan milik pelanggan kasus ini.")
    rid = (payload.get("receipt_id") or "").strip()
    if rid:
        r = await db.ar_receipts.find_one({"id": rid}, {"_id": 0, "entity_id": 1, "customer_id": 1, "number": 1})
        if not r or (r.get("entity_id") or "") != ent or (case_cust and (r.get("customer_id") or "") != case_cust):
            raise CaseError(f"Kwitansi {(r or {}).get('number') or rid} bukan milik PT kasus ini.")
    for aid in [payload.get(k) for k in ("account_id", "to_account_id") if payload.get(k)]:
        acc = await db.bank_accounts.find_one({"id": aid}, {"_id": 0, "entity_id": 1, "name": 1})
        if not acc or (acc.get("entity_id") or "") != ent:
            raise CaseError(f"Rekening {(acc or {}).get('name') or aid} bukan milik PT kasus ini.")
    sid = (payload.get("supplier_id") or "").strip()
    if sid:
        sup = await db.suppliers.find_one({"id": sid}, {"_id": 0, "entity_id": 1, "name": 1})
        if not sup or (sup.get("entity_id") or GROUP_ENTITY) not in (ent, GROUP_ENTITY):
            raise CaseError(f"Pemasok {(sup or {}).get('name') or sid} bukan milik PT kasus ini.")


#: PK-25 — isi permintaan yang TIDAK ikut dibandingkan saat niat `pending` diteruskan (bukan bagian keputusan uang).
#: G5-B putaran 2 (NB-R6) — `kunci_kolam_versi` = versi kunci kolam uang muka yang ditulis PERIKSA ke isi niat (bukan
#: isian pengguna): Selesaikan ulang dari layar kasus dengan isi yang sama tetap meneruskan niatnya.
_ISI_BEBAS = ("note", "attachments", "kunci_kolam_versi")


def _isi_inti(p: Dict[str, Any]) -> str:
    import json
    return json.dumps({k: v for k, v in (p or {}).items() if k not in _ISI_BEBAS}, sort_keys=True, default=str)


def _pesan_niat_lain(case: Dict[str, Any], intent: Dict[str, Any]) -> str:
    try:
        nama = action_or_fail(case.get("case_type", ""), intent.get("action", ""))["label"]
    except ValueError:
        nama = intent.get("action", "")
    return (f"Kasus {case.get('number') or case['id']} punya penyelesaian \"{nama}\" yang belum tuntas. "
            "Lanjutkan penyelesaian itu dari Posting Gagal.")


async def resolve(case_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                  entity_ids: Optional[List[str]] = None, *, assigned_ids: Optional[List[str]] = None,
                  lanjutan_panel: bool = False) -> Dict[str, Any]:
    """Jalankan aksi playbook → dokumen turunan nyata → kasus ditutup.

    PK-25 (FX-09) — urutan `02_STANDAR.md` §1: PERIKSA (rujukan PK-09, alasan, bukti, wewenang, periode, lalu
    `finance_case_actions.precheck` — semua tanpa tulisan) → NIAT (klaim kasus + `resolution_intent` ber-`status:
    "pending"`, `op_id` tetap) → EFEK (pelaksana aksi; id turunan dari `op_id`) → JURNAL (`post_durable` atas kasus /
    jurnal kembar PK-06) → SELESAI (dokumen ditautkan, kasus ditutup atau ditahan, niat `done`). Jurnal gagal: kasus
    tidak ditutup, `gl_status="failed"`, niat tetap `pending` (panel Posting Gagal jenis `finance_case`). Kasus berniat
    `pending`: aksi & isi sama → diteruskan; berbeda → 409. `lanjutan_panel` = ulang dari panel (isi niat tersimpan;
    wewenang sudah diputus saat niat lahir)."""
    case = await get(case_id, entity_ids)
    if case["status"] in ("resolved", "rejected"):
        raise CaseError(f"Kasus {case['number']} sudah berstatus {case['status']}")
    pb = playbook_or_fail(case["case_type"])
    action = action_or_fail(case["case_type"], payload.get("action", ""))
    amount = _round(payload.get("amount") or case.get("amount"))
    if payload.get("allocations"):
        amount = _round(sum(float(a.get("amount") or 0) for a in payload["allocations"]))
    isi = {**payload, "amount": amount}
    intent = case.get("resolution_intent") or {}
    lanjutan = intent.get("status") == "pending"
    if lanjutan and (intent.get("action") != action["code"]
                     or _isi_inti(intent.get("payload") or {}) != _isi_inti(isi)):
        raise HTTPException(status_code=409, detail=_pesan_niat_lain(case, intent))
    await assert_case_refs(case, payload, entity_ids, assigned_ids)   # PK-09 — sebelum wewenang & klaim
    pol = await policy(case.get("entity_id") or "")
    reason = await _reason_or_fail(payload.get("reason_code", ""),
                                   case.get("case_type", ""))
    _assert_evidence(case, pb, pol, payload.get("attachments") or [])

    # Selisih biaya bank kecil boleh selesai tanpa persetujuan (kebijakan admin).
    # PK-38 — dan tidak melewati batas pengurang piutang tanpa uang masuk: syaratnya `amount <= min(auto, batas)`.
    from services import ar_reduction_guard as _arg
    auto_max = float(pol["auto_charge_max"] or 0)
    if case["case_type"] == "selisih_biaya_bank":
        _b = await _arg.batas(case.get("entity_id") or "")
        if _b > 0:
            auto_max = min(auto_max, _b)
    auto_ok = (case["case_type"] == "selisih_biaya_bank" and amount <= auto_max + EPS)
    if lanjutan_panel:
        approver = intent.get("approver") or ""
    else:
        approver = "" if auto_ok else _assert_authority(action, amount, pol, actor)
        # PK-38 (FX-10) — biaya bank, uang dipegang karyawan, salah PT = pengurang piutang tanpa uang masuk: satu
        # batas + pembuat kasus ≠ penyelesai di atasnya (403), SEBELUM klaim kasus dan dokumen turunan apa pun.
        await _arg.periksa(sumber="finance_case", jenis=action["code"], entity_id=case.get("entity_id") or "",
                           nominal=amount, dokumen=case, aktor=actor)
        if str(action["code"]).startswith("refund_"):   # PP-14 — uang dikembalikan ke pelanggan: jumlah orangnya ikut aturan yang sama (tanpa batas nominal)
            from services import dual_control as _dc
            await _dc.tolak_bila_pelaku_sama("pengurang_piutang", case, actor, case.get("entity_id") or "", nominal=0.0,
                                             pengaju=[case.get("created_by_id"), case.get("created_by")], sebab="Anda yang membuat kasusnya")
    # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum kasus diklaim & dokumen turunan lahir (HTTP 409; CaseError
    # dipetakan router ke 400). PK-25 — untuk SETIAP PT yang bukunya disentuh (kasus salah PT: dua PT).
    from services.book_date import periksa_periode_dokumen_409
    pts = acts.entities_of(action["code"], case, isi)
    if len(pts) <= 1:
        await periksa_periode_dokumen_409(case.get("entity_id") or "", None, jenis="penyelesaian kasus")
    else:
        for eid in pts:
            await periksa_periode_dokumen_409(eid, None, jenis=f"penyelesaian kasus di {await acts._entity_name(eid)}")
    op = intent.get("op_id") if lanjutan else acts.op_id_of(case, action["code"])
    try:
        rencana = await acts.precheck(action["code"], case, isi, lanjutan=lanjutan, op_id=op)
    except acts.CaseConflict as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except acts.CaseActionError as e:
        raise CaseError(str(e)) from e
    # LB-T4 (B3, R11) — pelunasan/titipan lewat kasus ke pesanan yang ditahan bayar hanya oleh pemegang
    # `payment_report.decide` (409 sebelum kasus diklaim). Niat lanjutan tidak membawa rencana alokasi (sudah dinilai).
    from services import ar_receipt_service as _ars_b3
    await _ars_b3.pagar_lapor_bayar(actor, [a.get("order_id") for a in (rencana or {}).get("allocations") or []])

    # G3 D4-CASE-02 — KLAIM kasus sebelum efek samping: dua penyelesaian paralel → satu menang,
    # yang kalah tidak meninggalkan kas. Gagal di tengah → kunci dilepas; retry mengadopsi kas
    # ber-id deterministik (lihat finance_case_actions._cash_txn).
    from fastapi import HTTPException as _HE
    from services import atomic_claim as _saga
    pre: Dict[str, Any] = {"status": {"$nin": ["resolved", "rejected"]}, "documents": case.get("documents") or []}
    pre["resolution_intent.op_id" if lanjutan else "resolution_intent.status"] = \
        op if lanjutan else {"$ne": "pending"}
    try:
        await _saga.claim("finance_cases", case_id, "case_resolve", precondition=pre, actor=actor.get("name", ""))
    except _HE as e:
        raise CaseError("Kasus sedang/baru saja diselesaikan proses lain — muat ulang.") from e
    try:
        if not lanjutan:
            # NIAT — id tetap `op_id`; isi disimpan supaya ulang dari panel memakai keputusan yang sama.
            intent = {"op_id": op, "action": action["code"], "payload": isi, "status": "pending",
                      "started_by": actor.get("name", ""), "started_at": now_iso(), "approver": approver,
                      "auto_resolved": bool(auto_ok), "steps": {}}
            await db[COLL].update_one({"id": case_id}, {"$set": {"resolution_intent": intent,
                                                                 "updated_at": now_iso()}})
        return await _resolve_claimed(case_id, case, pb, action, reason, isi, amount, intent, actor, entity_ids,
                                      baru=not lanjutan, lanjutan_panel=lanjutan_panel)
    finally:
        await _saga.release("finance_cases", case_id)


async def _tahan_gagal(case_id: str, pesan: str) -> None:
    """Penyelesaian tersimpan (niat `pending`) tetapi belum tuntas: tampil di panel Posting Gagal jenis `finance_case`."""
    await db[COLL].update_one({"id": case_id}, {"$set": {
        "gl_status": "failed", "gl_error": (pesan or "")[:300], "gl_failed_at": now_iso(),
        "resolution_intent.last_error": (pesan or "")[:300], "updated_at": now_iso()}})


async def _resolve_claimed(case_id, case, pb, action, reason, payload, amount, intent, actor, entity_ids, *,
                           baru: bool, lanjutan_panel: bool = False):
    from services import atomic_claim as _saga
    op = intent["op_id"]
    try:
        res = await acts.execute(action["code"], case, payload, actor, op_id=op)
    except Exception as e:  # noqa: BLE001 — nasib niat ditentukan apakah efek sudah tertulis
        tertulis = bool(getattr(e, "efek_tertulis", False))
        # G5-B putaran 2 (NB-R6) — `cabut_niat`: pelaksana menyatakan niat belum berefek dan tidak bisa diteruskan
        # (langkah pertamanya ditolak) → dicabut juga saat diteruskan dari panel/layar, bukan ditahan `pending`.
        if (baru or getattr(e, "cabut_niat", False)) and not tertulis:
            # Belum ada efek apa pun: niat dicabut, kasus kembali seperti sebelum diselesaikan.
            await db[COLL].update_one({"id": case_id}, {"$unset": {"resolution_intent": ""}})
        elif not _saga.sedang_dikunci(e.__cause__ or e):   # dokumen lain sedang dipakai = bukan ditolak: niatnya tetap, diteruskan penyapu berikutnya
            await _tahan_gagal(case_id, str(getattr(e, "detail", "") or e))
        if isinstance(e, acts.CaseConflict):
            raise HTTPException(status_code=409, detail=str(e)) from e
        if isinstance(e, (acts.CaseActionError, ValueError)):
            raise CaseError(str(e)) from e
        raise
    docs = res.get("documents") or []
    gagal = [g for g in res.get("gl") or [] if g.get("status") == "failed"]
    if gagal:
        # JURNAL gagal: efek sudah tertulis, kasus TIDAK ditutup, niat tetap `pending` (ulang dari Posting Gagal).
        await db[COLL].update_one({"id": case_id}, {"$set": {
            "resolution_intent.last_error": (gagal[0].get("error") or "")[:300], "updated_at": now_iso()},
            "$push": {"timeline": _event("jurnal_gagal", f"Penyelesaian tersimpan, jurnalnya gagal: {action['label']}",
                                         actor.get("name", ""), (gagal[0].get("error") or "")[:200])}})
        return await get(case_id, entity_ids)
    if not docs:
        await _tahan_gagal(case_id, "Penyelesaian tidak melahirkan dokumen apa pun.")
        raise CaseError(
            "Penyelesaian tidak melahirkan dokumen apa pun — kasus TIDAK ditutup supaya "
            "tidak ada perubahan senyap. Periksa masukan lalu coba lagi.")
    jes = [d for d in docs if d.get("kind") == "journal_entry"]
    if pb["moves_cash"] and not jes:
        await _tahan_gagal(case_id, "Playbook ini wajib melahirkan jurnal, tetapi tidak ada jurnal yang terbit.")
        raise CaseError(
            "Playbook ini wajib melahirkan jurnal, tetapi tidak ada jurnal yang terbit. "
            "Kasus tidak ditutup (INV-CASE-03).")

    hold = bool(res.get("hold"))                    # playbook 2 langkah (mis. karyawan)
    now = now_iso()
    pemutus = intent.get("started_by") or actor.get("name", "")
    approver = intent.get("approver") or ""
    resolution = {
        "action": action["code"], "action_label": action["label"],
        "effect": action["effect"], "produces": action["produces"],
        "amount": _round(res.get("amount") or amount),
        "note": (payload.get("note") or "").strip(),
        "extra": res.get("extra") or {},
        "next_action": res.get("next_action") or "",
        "auto_resolved": bool(intent.get("auto_resolved")),
        "at": now, "by": pemutus,
    }
    sets: Dict[str, Any] = {
        "status": "in_progress" if hold else "resolved",
        "reason_code": reason["code"], "reason_label": reason["label"],
        "resolution": {**(case.get("resolution") or {}), **resolution},
        "documents": list(case.get("documents") or []) + docs,
        "approved_by": (pemutus if approver else case.get("approved_by", "")),
        "approved_at": (now if approver else case.get("approved_at", "")),
        # SELESAI — niat tuntas; status jurnal penyelesaian dari HASIL (`02` §1 langkah 4).
        "resolution_intent.status": "done", "resolution_intent.done_at": now,
        "resolution_intent.last_error": "",
        "gl_status": "posted" if jes else "not_required", "gl_error": "",
        "journal_entry_id": (jes[0].get("id") if jes else ""),
    }
    if payload.get("attachments"):
        sets["attachments"] = list(case.get("attachments") or []) + payload["attachments"]
    if not hold:
        sets.update({"resolved_by": pemutus, "resolved_at": now})
    label = (f"Langkah dijalankan: {action['label']}" if hold
             else f"Kasus diselesaikan: {action['label']}")
    if lanjutan_panel:
        label += f" (dilanjutkan {actor.get('name', '')} dari Posting Gagal)"
    await _touch(case_id, sets,
                 _event("selesai" if not hold else "langkah", label, pemutus,
                        f"{reason['label']} · {_rp(resolution['amount'])} · "
                        f"{len(docs)} dokumen turunan"))
    await _link_documents(case_id, docs)
    if not hold:
        await _catat_keputusan_dobel(case, "resolved")
    return await get(case_id, entity_ids)


async def resume_resolution(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PK-25 — jalur ulang panel Posting Gagal (jenis `finance_case`): penyelesaian yang niatnya `pending` diteruskan
    dengan isi niat tersimpan. Masih gagal → melempar (`RuntimeError` berisi galatnya)."""
    intent = doc.get("resolution_intent") or {}
    if intent.get("status") != "pending":
        raise RuntimeError("Kasus ini tidak punya penyelesaian yang tertunda. Buka kasusnya di Kasus Keuangan.")
    try:
        await resolve(doc["id"], dict(intent.get("payload") or {}, action=intent.get("action", "")), actor, None,
                      lanjutan_panel=True)
    except HTTPException as e:
        raise RuntimeError(str(e.detail)) from e
    except CaseError as e:
        raise RuntimeError(str(e)) from e
    fresh = await db[COLL].find_one({"id": doc["id"]}, {"_id": 0, "gl_status": 1, "gl_error": 1}) or {}
    if fresh.get("gl_status") == "failed":
        raise RuntimeError(fresh.get("gl_error") or "jurnal penyelesaian kasus masih gagal")


async def lanjutkan_niat(case_id: str, actor: Dict[str, Any], entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """G5 perbaikan akhir (NB-R6) — rincian kasus: teruskan penyelesaian yang niatnya `pending` (proses terhenti; sesudah
    10 menit juga tampil di Posting Gagal dan diteruskan penyapu, G7-T3) dengan isi niat tersimpan; pintu yang sama."""
    case = await get(case_id, entity_ids)
    intent = case.get("resolution_intent") or {}
    if intent.get("status") != "pending":
        raise CaseError(f"Kasus {case['number']} tidak punya penyelesaian yang tertunda.")
    return await resolve(case_id, dict(intent.get("payload") or {}, action=intent.get("action", "")), actor, entity_ids,
                         lanjutan_panel=True)


async def batalkan_niat(case_id: str, alasan: str, actor: Dict[str, Any],
                        entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """G5 perbaikan akhir (NB-R6) — cabut niat penyelesaian `pending` yang BELUM berefek (tanpa langkah tercatat, tanpa
    kas turunan ber-id niat, jurnal belum gagal): kasus kembali seperti sebelum diselesaikan (mis. niat refund pemasok
    berhenti mengurangi uang muka tersedia). Sudah berefek → 409 (teruskan, jangan batalkan). Ditulis di bawah klaim
    kasus, bersyarat `op_id` niat yang dinilai."""
    from fastapi import HTTPException as _HE
    from services import atomic_claim as _saga
    alasan = (alasan or "").strip()
    if len(alasan) < 5:
        raise CaseError("Alasan pembatalan penyelesaian wajib diisi (min. 5 karakter).")
    case = await get(case_id, entity_ids)
    intent = case.get("resolution_intent") or {}
    op = intent.get("op_id") or ""
    if intent.get("status") != "pending" or not op:
        raise CaseError(f"Kasus {case['number']} tidak punya penyelesaian yang tertunda.")
    try:
        await _saga.claim("finance_cases", case_id, "case_intent_cancel",
                          precondition={"resolution_intent.op_id": op, "resolution_intent.status": "pending"},
                          actor=actor.get("name", ""))
    except _HE as e:
        raise CaseError("Kasus sedang/baru saja diproses — muat ulang.") from e
    try:
        segar = await db[COLL].find_one({"id": case_id}, {"_id": 0}) or {}
        langkah = ((segar.get("resolution_intent") or {}).get("steps") or {})
        kas = await db.cash_transactions.find_one({"id": {"$regex": f"^cash_case_{op}_"}}, {"_id": 0, "number": 1})
        if langkah or kas or segar.get("gl_status") == "failed":
            raise HTTPException(status_code=409, detail=(
                f"Penyelesaian kasus {case['number']} sudah berefek (dokumen atau kas sudah tercatat) — tidak bisa "
                "dibatalkan. Lanjutkan penyelesaiannya."))
        nama = actor.get("name", "")
        await db[COLL].update_one(
            {"id": case_id, "resolution_intent.op_id": op},
            {"$unset": {"resolution_intent": ""}, "$set": {"updated_at": now_iso()},
             "$push": {"timeline": _event("niat_dibatalkan", "Penyelesaian tertunda dibatalkan", nama, alasan[:200])}})
    finally:
        await _saga.release("finance_cases", case_id)
    return await get(case_id, entity_ids)


async def _catat_keputusan_dobel(case: Dict[str, Any], status: str) -> None:
    """PK-25 (FX-18) — kasus `bayar_dobel` yang ditutup/ditolak meninggalkan `dup_decision` di kwitansi sumbernya,
    supaya pemindai tidak melahirkan kasus yang sama lagi."""
    src = case.get("source") or {}
    if case.get("case_type") != "bayar_dobel" or src.get("kind") != "ar_receipt" or not src.get("id"):
        return
    await db.ar_receipts.update_one({"id": src["id"]}, {"$set": {"dup_decision": {
        "case_id": case["id"], "case_number": case.get("number", ""), "status": status, "at": now_iso()}}})


async def _link_documents(case_id: str, docs: List[Dict[str, Any]]) -> None:
    try:
        from services import doc_refs_service as refs
        for d in docs:
            if d.get("kind") == "order_payment" and d.get("id"):
                await refs.safe_link(("finance_case", case_id), ("sales_order", d["id"]),
                                     "settles", note="dilunasi lewat penyelesaian kasus")
            if d.get("kind") == "ar_receipt" and d.get("id"):
                await refs.safe_link(("finance_case", case_id), ("ar_receipt", d["id"]),
                                     "parent", note="kwitansi yang dikoreksi kasus ini")
            if d.get("kind") == "interco_loan" and d.get("id"):   # PK-25 — dokumen antar-PT salah transfer
                await refs.safe_link(("interco_loan", d["id"]), ("finance_case", case_id),
                                     "parent", note="lahir dari kasus pelanggan membayar ke PT yang salah")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[_link_documents] efek samping gagal diabaikan: %s", exc)  # KN-C10


async def reject(case_id: str, reason_code: str, note: str, actor: Dict[str, Any],
                 entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    case = await get(case_id, entity_ids)
    if case["status"] in ("resolved", "rejected"):
        raise CaseError(f"Kasus {case['number']} sudah berstatus {case['status']}")
    intent = case.get("resolution_intent") or {}
    if intent.get("status") == "pending":
        # PK-25 — sebagian efek penyelesaian sudah tertulis: kasus tidak boleh ditutup tanpa tindakan sebelum tuntas.
        raise HTTPException(status_code=409, detail=_pesan_niat_lain(case, intent))
    reason = await _reason_or_fail(reason_code, case.get("case_type", ""))
    if not (note or "").strip():
        raise CaseError("Penjelasan wajib diisi saat kasus ditutup tanpa tindakan")
    await _touch(case_id, {
        "status": "rejected", "reason_code": reason["code"],
        "reason_label": reason["label"], "resolved_by": actor.get("name", ""),
        "resolved_at": now_iso(),
    }, _event("ditolak", f"Kasus ditutup tanpa tindakan: {reason['label']}",
              actor.get("name", ""), note))
    await _catat_keputusan_dobel(case, "rejected")
    return await get(case_id, entity_ids)


async def reopen(case_id: str, note: str, actor: Dict[str, Any],
                 entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    case = await get(case_id, entity_ids)
    if case["status"] not in ("resolved", "rejected"):
        raise CaseError("Kasus ini masih terbuka")
    if case.get("documents"):
        raise CaseError(
            "Kasus yang sudah melahirkan dokumen tidak boleh dibuka ulang (ledger "
            "tambah-saja). Buat kasus baru untuk tindak lanjutnya.")
    await _touch(case_id, {"status": "in_progress", "resolved_by": "", "resolved_at": ""},
                 _event("dibuka_ulang", "Kasus dibuka kembali", actor.get("name", ""), note))
    return await get(case_id, entity_ids)
