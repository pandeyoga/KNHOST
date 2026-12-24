"""G6-D — TINDAK LANJUT BERTANGGAL sales: satu daftar untuk kunjungan, prospek, dan interaksi.

Sumbernya satu: dokumen `crm_interactions` yang ber-`follow_up_date`. Terbuka = `follow_up_done_at` kosong. Pemiliknya
`owner_id` (interaksi lama: `created_by_id`). `follow_up_date` = `YYYY-MM-DD`; interaksi lama menyimpan waktu ISO dan dibaca
sebagai tanggal WIB (`tanggal`).

Keadaan: `terlambat` · `hari_ini` · `nanti` · `selesai`. Pengingat harian (`job_pengingat`) memberi tahu pemiliknya sekali per
tindak lanjut per tanggal; tanggal yang diubah = pengingat baru pada harinya.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from services.book_date import tanggal_buku
from services.data_scope import in_clause

KOL = "crm_interactions"
JENIS_NOTIF = "sales_followup_due"
KOSONG = [None, ""]
#: Pengingat menyusul bila server sempat mati; yang lebih lama hanya tampil "terlambat" di daftar, tidak membanjiri notifikasi.
HARI_MENYUSUL = 2


def geser(tgl: str, hari: int) -> str:
    return (date.fromisoformat(tgl) + timedelta(days=hari)).isoformat()


def tanggal(nilai: Any) -> str:
    """Tanggal WIB sebuah `follow_up_date`; kosong bila tidak terbaca (tidak menjatuhkan daftar)."""
    if not nilai:
        return ""
    try:
        return tanggal_buku(nilai)
    except ValueError:
        return ""


def tanggal_isian(nilai: Any, *, kosong: bool = False) -> str:
    """Tanggal tindak lanjut dari pengguna: `YYYY-MM-DD`, hari ini atau sesudahnya. `kosong=True` → boleh tidak diisi."""
    teks = str(nilai or "").strip()
    if not teks and kosong:
        return ""
    try:
        t = date.fromisoformat(teks[:10]).isoformat() if len(teks) == 10 else tanggal_buku(teks or "x")
    except ValueError:
        raise HTTPException(status_code=400, detail="Tanggal tindak lanjut tidak dikenali. Pilih tanggalnya dari kalender.")
    if t < tanggal_buku():
        raise HTTPException(status_code=400, detail="Tanggal tindak lanjut sudah lewat. Pilih hari ini atau sesudahnya.")
    return t


def keadaan(d: Dict[str, Any], hari_ini: str) -> str:
    if d.get("follow_up_done_at"):
        return "selesai"
    t = tanggal(d.get("follow_up_date"))
    return "terlambat" if t < hari_ini else "hari_ini" if t == hari_ini else "nanti"


def pemilik(d: Dict[str, Any]) -> str:
    return d.get("owner_id") or d.get("created_by_id") or ""


def klausa_pemilik(ids: Optional[Iterable[str]]) -> Dict[str, Any]:
    """Kueri "tindak lanjut milik `ids`" (`None` = tanpa saringan)."""
    if ids is None:
        return {}
    v = in_clause(list(ids) or ["__tanpa_pemilik__"])
    return {"$or": [{"owner_id": v}, {"owner_id": {"$in": KOSONG}, "created_by_id": v}]}


def terbuka(extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"follow_up_date": {"$nin": KOSONG}, "follow_up_done_at": {"$in": KOSONG}, **(extra or {})}


def tampil(d: Dict[str, Any], hari_ini: str = "", nama_lead: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    hi = hari_ini or tanggal_buku()
    t = tanggal(d.get("follow_up_date"))
    catatan = d.get("follow_up_note") or d.get("subject") or d.get("notes") or ""
    return {
        "id": d["id"], "date": t, "note": catatan, "state": keadaan(d, hi),
        "days_late": max(0, (date.fromisoformat(hi) - date.fromisoformat(t)).days) if t and not d.get("follow_up_done_at") else 0,
        "customer_id": d.get("customer_id") or "", "lead_id": d.get("lead_id") or "", "visit_id": d.get("visit_id") or "",
        "customer_name": d.get("customer_name") or d.get("lead_name") or (nama_lead or {}).get(d.get("lead_id") or "", ""),
        "owner_id": pemilik(d), "owner_name": d.get("owner_name") or d.get("created_by") or "", "entity_id": d.get("entity_id") or "",
        "done_at": d.get("follow_up_done_at") or "", "done_note": d.get("follow_up_done_note") or "",
    }


async def nama_prospek(ids: Iterable[str]) -> Dict[str, str]:
    pilih = sorted({i for i in ids if i})
    if not pilih:
        return {}
    return {x["id"]: x.get("company") or x.get("name") or "" async for x in db.crm_leads.find(
        {"id": {"$in": pilih}}, {"_id": 0, "id": 1, "name": 1, "company": 1})}


async def daftar(q: Dict[str, Any], *, selesai: bool = False, batas: int = 300) -> Dict[str, Any]:
    """`q` = cakupan PT + pemilik (sudah dari router). Terbuka: tanggal tertua lebih dulu, dengan hitungan per keadaan."""
    hi = tanggal_buku()
    hitung = {"terlambat": 0, "hari_ini": 0, "nanti": 0}
    if selesai:
        rows = [d async for d in db[KOL].find({"$and": [q, {"follow_up_done_at": {"$nin": KOSONG}}]}, {"_id": 0}).sort(
            "follow_up_done_at", -1).limit(batas)]
    else:
        semua = [d async for d in db[KOL].find({"$and": [q, terbuka()]}, {"_id": 0}) if tanggal(d.get("follow_up_date"))]
        for d in semua:
            hitung[keadaan(d, hi)] += 1
        rows = sorted(semua, key=lambda d: (tanggal(d["follow_up_date"]), d["id"]))[:batas]
    nama = await nama_prospek(d.get("lead_id") for d in rows if not d.get("customer_name"))
    return {"rows": [tampil(d, hi, nama) for d in rows], "counts": hitung, "total": sum(hitung.values()) or len(rows)}


async def buat(*, tgl: str, catatan: str, actor: Dict[str, Any], entity_id: str, customer: Optional[Dict[str, Any]] = None,
               lead: Optional[Dict[str, Any]] = None, visit_id: str = "", fid: str = "", channel: str = "other",
               pemilik_id: str = "", pemilik_nama: str = "") -> Dict[str, Any]:
    """Catat satu tindak lanjut. `fid` tetap (mis. dari id kunjungan) = kirim ulang tidak menggandakan."""
    now = now_iso()
    doc = {
        "id": fid or new_id("intx"), "entity_id": entity_id, "customer_id": (customer or {}).get("id") or None,
        "customer_name": (customer or {}).get("name") or "", "lead_id": (lead or {}).get("id") or None,
        "lead_name": (lead or {}).get("company") or (lead or {}).get("name") or "", "visit_id": visit_id,
        "channel": channel, "direction": "outbound", "subject": "Tindak lanjut kunjungan" if visit_id else "Tindak lanjut",
        "notes": catatan, "occurred_at": now, "follow_up_date": tgl, "follow_up_note": catatan, "follow_up_done_at": "",
        "owner_id": pemilik_id or actor["id"], "owner_name": pemilik_nama or actor.get("name") or "",
        "created_by": actor.get("name") or "", "created_by_id": actor["id"], "created_at": now,
    }
    await db[KOL].update_one({"id": doc["id"]}, {"$setOnInsert": dict(doc)}, upsert=True)
    if lead:
        await sentuh_prospek(lead["id"])
    return doc


async def sentuh_prospek(lead_id: str) -> None:
    """Ada kegiatan pada prospek → `updated_at` maju (dasar tanda diam dan urutan daftar)."""
    if lead_id:
        await db.crm_leads.update_one({"id": lead_id}, {"$set": {"updated_at": now_iso()}})


async def selesaikan(ids: List[str], actor: Dict[str, Any], catatan: str = "", *, visit_id: str = "") -> int:
    if not ids:
        return 0
    r = await db[KOL].update_many({"id": {"$in": list(ids)}, "follow_up_done_at": {"$in": KOSONG}}, {"$set": {
        "follow_up_done_at": now_iso(), "follow_up_done_note": (catatan or "").strip(), "follow_up_done_by": actor.get("name") or "",
        "follow_up_done_by_id": actor.get("id") or "", "follow_up_done_visit_id": visit_id}})
    return r.modified_count


async def ubah_tanggal(d: Dict[str, Any], tgl: str, catatan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    isi: Dict[str, Any] = {"follow_up_date": tgl}
    if (catatan or "").strip():
        isi["follow_up_note"] = catatan.strip()
    await db[KOL].update_one({"id": d["id"], "follow_up_done_at": {"$in": KOSONG}}, {
        "$set": isi, "$push": {"follow_up_changes": {"from": tanggal(d.get("follow_up_date")), "to": tgl, "at": now_iso(),
                                                     "by": actor.get("name") or ""}}})
    return {**d, **isi}


async def berikut_per_prospek(lead_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """lead_id → tindak lanjut terbuka yang paling dekat."""
    pilih = sorted({i for i in lead_ids if i})
    out: Dict[str, Dict[str, Any]] = {}
    if not pilih:
        return out
    hi = tanggal_buku()
    async for d in db[KOL].find(terbuka({"lead_id": {"$in": pilih}}), {"_id": 0}):
        t = tampil(d, hi)
        lama = out.get(d["lead_id"])
        if t["date"] and (not lama or t["date"] < lama["date"]):
            out[d["lead_id"]] = t
    return out


async def job_pengingat(hari_ini: str = "") -> Dict[str, Any]:
    """Harian: beri tahu pemilik tindak lanjut yang jatuh hari ini (atau ≤ 2 hari lalu bila belum sempat diingatkan)."""
    from services.notification_service import create_notification
    hi = hari_ini or tanggal_buku()
    awal = geser(hi, -HARI_MENYUSUL)
    kirim = 0
    aktif: Dict[str, bool] = {}
    # Waktu ISO UTC lama bisa bertanggal sehari sebelum tanggal WIB-nya → jendela kueri dilebarkan, lalu disaring persis.
    q = terbuka({"follow_up_date": {"$gte": geser(awal, -1), "$lte": hi + "~"}})
    rows = [d async for d in db[KOL].find(q, {"_id": 0})]
    nama = await nama_prospek(d.get("lead_id") for d in rows if not d.get("customer_name"))
    for d in rows:
        t, uid = tampil(d, hi, nama), pemilik(d)
        if not uid or not awal <= t["date"] <= hi:
            continue
        if uid not in aktif:
            u = await db.users.find_one({"id": uid}, {"_id": 0, "status": 1})
            aktif[uid] = (u or {}).get("status") == "active"
        if not aktif[uid]:
            continue
        kapan = "hari ini" if t["date"] == hi else f"terlambat {t['days_late']} hari"
        n = await create_notification(
            notif_type=JENIS_NOTIF, title=f"Tindak lanjut {kapan}: {t['customer_name'] or 'tanpa nama toko'}",
            body=t["note"] or "Hubungi atau kunjungi sesuai janji.", link="hr-visits", entity_id=d.get("entity_id") or None,
            recipient_role="", recipient_user=uid, ref=f"{d['id']}:{t['date']}", dedupe_scope="ever")
        kirim += 1 if n else 0
    return {"diperiksa": len(rows), "terkirim": kirim}
