"""G4-E (N5-1) — TUGAS BERULANG: templat (`todo_templates`) + job `todo_recurring` (penjadwal) + pemberitahuan lewat tenggat.

Templat: judul, catatan, prioritas, jadwal sederhana (`harian` | `mingguan` hari 0=Senin…6 | `bulanan` tanggal 1-28 atau
`akhir_bulan`), tenggat (hari sesudah tanggal jadwal), perlu_periksa, dan TARGET: akun tertentu ATAU semua pemegang izin
`resource.action` di PT templat (bukan nama peran). Job melahirkan tugas per penerima dengan id turunan
`templat + periode + penerima` — dijalankan ganda di periode yang sama = satu tugas. Mingguan/bulanan menyusul bila job
terlewat di hari jadwalnya (selama masih dalam periodenya). Wewenang kelola templat = `task.template_manage`.
Penerima = aturan yang sama dengan tugas manual (`todo_service.alasan_bukan_penerima`); target akun yang tidak lolos ditolak
saat templat disimpan, penerima yang tidak lolos saat tugas dilahirkan dilewati dan dicatat di templat (`penerima_dilewati`).
"""
from __future__ import annotations

import hashlib
import logging
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso, safe_doc
from db import db
from services import todo_service as td

logger = logging.getLogger(__name__)

JADWAL = ("harian", "mingguan", "bulanan")


def _izin_dikenal() -> Dict[str, set]:
    from permissions_config import DEFAULT_PERMISSIONS
    out: Dict[str, set] = {}
    for izin in DEFAULT_PERMISSIONS.values():
        for res, acts in izin.items():
            out.setdefault(res, set()).update(acts)
    return out


def _jadwal(v: Any) -> Dict[str, Any]:
    if not isinstance(v, dict) or v.get("jenis") not in JADWAL:
        raise td._gagal(422, "Jadwal harus harian, mingguan, atau bulanan.")
    j: Dict[str, Any] = {"jenis": v["jenis"]}
    if v["jenis"] == "mingguan":
        try:
            h = int(v.get("hari_minggu"))
        except (TypeError, ValueError):
            h = -1
        if not 0 <= h <= 6:
            raise td._gagal(422, "Hari mingguan harus 0 (Senin) sampai 6 (Minggu).")
        j["hari_minggu"] = h
    elif v["jenis"] == "bulanan":
        t = v.get("tanggal")
        if t == "akhir_bulan":
            j["tanggal"] = "akhir_bulan"
        else:
            try:
                n = int(t)
            except (TypeError, ValueError):
                n = 0
            if not 1 <= n <= 28:
                raise td._gagal(422, "Tanggal bulanan harus 1-28 atau \"akhir_bulan\".")
            j["tanggal"] = n
    return j


async def _target(v: Any, entity_id: str) -> Dict[str, Any]:
    if not isinstance(v, dict):
        raise td._gagal(422, "Target penerima wajib diisi.")
    if v.get("jenis") == "izin":
        res, act = str(v.get("resource") or ""), str(v.get("action") or "")
        if act not in _izin_dikenal().get(res, set()):
            raise td._gagal(422, f"Izin {res}.{act} tidak dikenal.")
        return {"jenis": "izin", "resource": res, "action": act}
    if v.get("jenis") == "akun":
        ids = [str(i) for i in (v.get("user_ids") or []) if i]
        for i in ids:
            await td._penerima(i, entity_id)
        if not ids:
            raise td._gagal(422, "Pilih minimal satu akun penerima.")
        return {"jenis": "akun", "user_ids": list(dict.fromkeys(ids))}
    raise td._gagal(422, "Target harus akun tertentu atau pemegang izin.")


def tampil_templat(d: Dict[str, Any]) -> Dict[str, Any]:
    return safe_doc(dict(d))


def _tenggat_hari(v: Any) -> int:
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        n = -1
    if not 0 <= n <= 90:
        raise td._gagal(422, "Tenggat templat 0-90 hari sesudah tanggal jadwal.")
    return n


def _prio(v: Any) -> str:
    p = str(v or "normal").lower()
    if p not in td.PRIORITAS:
        raise td._gagal(422, "Prioritas harus tinggi, normal, atau rendah.")
    return p


async def buat_templat(actor: Dict[str, Any], body: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    sekarang = now_iso()
    doc = {"id": new_id("tdt"), "entity_id": entity_id,
           "title": td._teks(body.get("title"), td.BATAS_JUDUL, "Judul tugas", wajib=True),
           "note": td._teks(body.get("note"), td.BATAS_CATATAN, "Catatan"), "priority": _prio(body.get("priority")),
           "jadwal": _jadwal(body.get("jadwal")), "target": await _target(body.get("target"), entity_id),
           "tenggat_hari": _tenggat_hari(body.get("tenggat_hari")), "perlu_periksa": bool(body.get("perlu_periksa")),
           "active": True, "created_by_id": actor.get("id", ""), "created_by_name": actor.get("name", ""),
           "created_at": sekarang, "updated_at": sekarang}
    await db.todo_templates.insert_one(dict(doc))
    return doc


async def ubah_templat(t: Dict[str, Any], body: Dict[str, Any]) -> Dict[str, Any]:
    s: Dict[str, Any] = {}
    if "title" in body:
        s["title"] = td._teks(body["title"], td.BATAS_JUDUL, "Judul tugas", wajib=True)
    if "note" in body:
        s["note"] = td._teks(body["note"], td.BATAS_CATATAN, "Catatan")
    if "priority" in body:
        s["priority"] = _prio(body["priority"])
    if body.get("jadwal") is not None:
        s["jadwal"] = _jadwal(body["jadwal"])
    if body.get("target") is not None:
        s["target"] = await _target(body["target"], t["entity_id"])
    if body.get("tenggat_hari") is not None:
        s["tenggat_hari"] = _tenggat_hari(body["tenggat_hari"])
    if body.get("perlu_periksa") is not None:
        s["perlu_periksa"] = bool(body["perlu_periksa"])
    if body.get("active") is not None:
        s["active"] = bool(body["active"])
    if not s:
        return t
    s["updated_at"] = now_iso()
    return await db.todo_templates.find_one_and_update({"id": t["id"]}, {"$set": s}, return_document=True, projection={"_id": 0})


def periode_templat(jenis: str, tgl: date) -> str:
    if jenis == "harian":
        return tgl.isoformat()
    if jenis == "mingguan":
        iso = tgl.isocalendar()
        return f"{iso[0]}-W{iso[1]:02d}"
    return f"{tgl.year}-{tgl.month:02d}"


def _akhir_bulan(tgl: date) -> date:
    return (tgl.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def jatuh_tempo_jadwal(jadwal: Dict[str, Any], tgl: date) -> Optional[date]:
    """Tanggal jadwal periode `tgl` bila SUDAH tiba pada `tgl` (menyusul bila terlewat), selain itu `None`."""
    jenis = jadwal["jenis"]
    if jenis == "harian":
        return tgl
    if jenis == "mingguan":
        jadwal_tgl = tgl - timedelta(days=tgl.weekday()) + timedelta(days=int(jadwal["hari_minggu"]))
    else:
        hari = _akhir_bulan(tgl).day if jadwal["tanggal"] == "akhir_bulan" else int(jadwal["tanggal"])
        jadwal_tgl = tgl.replace(day=hari)
    return jadwal_tgl if jadwal_tgl <= tgl else None


async def _target_penerima(t: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Penerima tugas templat periode ini: akun target / pemegang izin target yang lolos aturan penerima yang sama
    dengan buat/tugaskan (`todo_service.alasan_bukan_penerima`). Yang tidak lolos DILEWATI dan dicatat di templat
    (`penerima_dilewati`: nama + alasan singkat, tampil di layar Berulang) — tinjauan akhir G4 Tugas I-3: dulu tugas lahir
    untuk akun tanpa izin Lihat tugas (tak pernah bisa dibuka/diselesaikan) atau satu penerima bermasalah menghentikan
    penerima lain di templat yang sama."""
    tg = t["target"]
    if tg["jenis"] == "akun":
        calon = []
        for uid in tg.get("user_ids") or []:
            u = await db.users.find_one({"id": uid}, {"_id": 0})
            calon.append(u or {"id": uid, "name": ""})
    else:
        from services import notification_audience as aud
        calon = await aud.resolve_recipients(permission=(tg["resource"], tg["action"]), entity_id=t["entity_id"])
    out: List[Dict[str, Any]] = []
    lewati: List[Dict[str, str]] = []
    for u in calon:
        kode = await td.alasan_bukan_penerima(u, t["entity_id"])
        if kode:
            lewati.append({"user_id": str(u.get("id") or ""), "name": u.get("name") or "Akun tidak dikenal",
                           "alasan": td.BUKAN_PENERIMA[kode][1]})
        else:
            out.append(u)
    if lewati or t.get("penerima_dilewati"):
        await db.todo_templates.update_one({"id": t["id"]}, {"$set": {"penerima_dilewati": lewati,
                                                                     "penerima_dilewati_at": now_iso()}})
        if lewati:
            logger.info("[todo] templat %s melewati %d penerima: %s", t.get("id"), len(lewati),
                        ", ".join(f"{x['name']} ({x['alasan']})" for x in lewati))
    return out


async def lahirkan_berulang(tanggal: Optional[date] = None) -> Dict[str, Any]:
    """Job `todo_recurring`: lahirkan tugas dari semua templat aktif untuk periode `tanggal` (bawaan: hari ini WIB).
    Idempoten per templat × periode × penerima. `tugas.berulang_hari_kerja`: templat harian tidak lahir Sabtu-Minggu."""
    from services.nilai_pengaturan import nilai
    tgl = tanggal or date.fromisoformat(td.hari_ini())
    dibuat = dipindai = 0
    async for t in db.todo_templates.find({"active": True}, {"_id": 0}):
        dipindai += 1
        try:
            jt = jatuh_tempo_jadwal(t["jadwal"], tgl)
            if jt is None:
                continue
            if t["jadwal"]["jenis"] == "harian" and tgl.weekday() >= 5 and await nilai("tugas.berulang_hari_kerja", t["entity_id"]):
                continue
            periode = periode_templat(t["jadwal"]["jenis"], tgl)
            due = (max(jt, tgl) + timedelta(days=int(t.get("tenggat_hari") or 0))).isoformat()
            pembuat = {"id": t.get("created_by_id", ""), "name": t.get("created_by_name", "")}
            for u in await _target_penerima(t):
                tid = "tdo_" + hashlib.sha1(f"{t['id']}|{periode}|{u['id']}".encode()).hexdigest()[:12]
                if await db.todo_tasks.find_one({"id": tid}, {"_id": 1}):
                    continue
                await td.buat(pembuat, {"title": t["title"], "note": t.get("note", ""), "due_date": due,
                                        "priority": t["priority"], "assignee_id": u["id"],
                                        "perlu_periksa": t.get("perlu_periksa")},
                              t["entity_id"], boleh_menugaskan=True, sumber="berulang", template_id=t["id"],
                              period_key=periode, id_tetap=tid)
                dibuat += 1
        except HTTPException as exc:       # penerima/templat bermasalah tidak menghentikan templat lain
            logger.warning("[todo] templat %s dilewati: %s", t.get("id"), exc.detail)
    return {"created": dibuat, "scanned": dipindai, "detail": f"{dibuat} tugas berulang dibuat dari {dipindai} templat"}


async def pindai_lewat_tenggat() -> Dict[str, Any]:
    """Tugas aktif lewat tenggat → pemberi tugas diberi tahu SATU kali (`tugas.lewat_tenggat_beri_tahu`, per PT).
    Pelaksana yang sekaligus pemberi tidak perlu diberi tahu."""
    from services import notification_service as ns
    from services.nilai_pengaturan import nilai
    from services.payment_code_service import label_tanggal
    hari = td.hari_ini()
    dibuat = dipindai = 0
    izin: Dict[str, bool] = {}
    async for t in db.todo_tasks.find({"status": {"$in": list(td.AKTIF)}, "due_date": {"$ne": "", "$lt": hari},
                                       "overdue_notified_at": ""}, {"_id": 0}):
        dipindai += 1
        ent = t.get("entity_id") or ""
        if ent not in izin:
            izin[ent] = bool(await nilai("tugas.lewat_tenggat_beri_tahu", ent))
        if not izin[ent] or t.get("created_by_id") in ("", t.get("assignee_id")):
            continue
        klaim = await db.todo_tasks.update_one({"id": t["id"], "overdue_notified_at": ""},
                                               {"$set": {"overdue_notified_at": now_iso()}})
        if not getattr(klaim, "modified_count", 0):
            continue
        await ns.create_notification(
            notif_type="todo_overdue", title=f"Tugas lewat tenggat: {t['title'][:80]}",
            body=f"{t.get('assignee_name', 'Pelaksana')} belum menyelesaikan tugas bertenggat {label_tanggal(t['due_date'])}.",
            severity="warning", link="todo-tasks", entity_id=ent, recipient_role="", recipient_user=t["created_by_id"],
            ref=f"todo_overdue:{t['id']}", dedupe_scope="ever")
        dibuat += 1
    return {"created": dibuat, "scanned": dipindai, "detail": f"{dibuat} pemberitahuan tugas lewat tenggat"}


async def job_todo_recurring() -> Dict[str, Any]:
    """Penjadwal `todo_recurring` (harian): tugas berulang hari ini + pemberitahuan tugas lewat tenggat."""
    a = await lahirkan_berulang()
    b = await pindai_lewat_tenggat()
    return {"created": a["created"] + b["created"], "scanned": a["scanned"] + b["scanned"],
            "detail": f"{a['detail']}; {b['detail']}"}
