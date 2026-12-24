"""G6-D — KUNJUNGAN SALES (`hr_visits`): masuk/keluar, jarak ke toko, foto, dokumen yang terjadi, dan tindak lanjutnya.

* Toko atau prospek yang dikunjungi harus boleh dibuka pelaku (`customer_service.can_access_customer` / pemilik prospek).
* Jarak = titik HP ke lokasi toko yang tercatat di `customers.verification` (foto depan toko + lokasi). Lebih jauh dari
  `kunjungan.jarak_peringatan_m` → `far: true`; hanya tanda, kunjungan tetap tersimpan. Batas saat itu ikut dicatat.
* Rencana hari itu untuk toko yang sama tersambung sendiri dan menjadi `selesai` saat keluar.
* `links` = dokumen toko itu yang dibuat selama kunjungan. Tidak dikirim (HP lama / antrean tanpa sinyal) → server menautkan
  sendiri; `[]` = sengaja kosong.
* `user_id` = akun sales (kunjungan lama tanpa kolom ini dikenali lewat karyawannya, `klausa_sales`).
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, now_iso, safe_doc
from db import db
from domain_registry import is_valid, kanon
from services import sales_ownership
from services import tindak_lanjut as tl
from services.book_date import tanggal_buku
from services.data_scope import in_clause, own_scoped, owns
from services.hr_attendance_service import haversine_m

logger = logging.getLogger(__name__)
WIB = timezone(timedelta(hours=7))
FOLDER_FOTO = "visit"
MAKS_FOTO = 6
_EKSTENSI = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
_BATAL = ["cancelled", "canceled", "rejected", "expired", "void", "voided", "ditolak", "dibatalkan"]

#: jenis tautan → (koleksi, saringan tetap, nama untuk pesan)
DOKUMEN: Dict[str, Any] = {
    "sales_order": ("sales_orders", {"order_type": {"$ne": "sample"}}, "Pesanan"),
    "sample": ("sales_orders", {"order_type": "sample"}, "Pesanan sample"),
    "special_order": ("special_orders", {}, "Pesanan khusus"),
    "payment_report": ("payment_reports", {}, "Laporan bayar"),
    "receipt": ("ar_receipts", {}, "Kwitansi"),
}


def tampil(v: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Kunjungan untuk layar: jalur berkas foto tidak ikut."""
    d = safe_doc(v)
    if d and d.get("photos"):
        d["photos"] = [{k: f.get(k) for k in ("id", "at", "saat")} for f in d["photos"]]
    return d


# ── Milik siapa ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def klausa_sales(ids: Optional[Iterable[str]]) -> Dict[str, Any]:
    """Kueri kunjungan milik akun `ids` (`None` = semua); kunjungan lama dikenali lewat `hr_employees.user_id`."""
    if ids is None:
        return {}
    pilih = list(ids) or ["__tanpa_pemilik__"]
    karyawan = await db.hr_employees.distinct("id", {"user_id": {"$in": pilih}})
    ors: List[Dict[str, Any]] = [{"user_id": in_clause(pilih)}]
    if karyawan:
        ors.append({"employee_id": in_clause(karyawan)})
    return {"$or": ors}


async def akun_kunjungan(v: Dict[str, Any]) -> str:
    if v.get("user_id"):
        return v["user_id"]
    e = await db.hr_employees.find_one({"id": v.get("employee_id")}, {"_id": 0, "user_id": 1})
    return (e or {}).get("user_id") or ""


async def ringkas(q: Dict[str, Any]) -> Dict[str, int]:
    """Angka di atas daftar kunjungan, dari saringan yang sama dengan daftarnya."""
    berpesanan = {"$or": [{"$eq": ["$outcome", "order"]}, {"$gt": [{"$ifNull": ["$linked_so_id", ""]}, ""]}]}
    selesai_ = {"$eq": ["$status", "done"]}
    pipa = [{"$match": q}, {"$group": {
        "_id": None, "total": {"$sum": 1}, "done": {"$sum": {"$cond": [selesai_, 1, 0]}},
        "with_order": {"$sum": {"$cond": [{"$and": [selesai_, berpesanan]}, 1, 0]}},
        "minutes": {"$sum": {"$ifNull": ["$duration_min", 0]}},
        "far": {"$sum": {"$cond": [{"$and": [selesai_, {"$eq": ["$check_in.far", True]}]}, 1, 0]}}}}]
    r = [x async for x in db.hr_visits.aggregate(pipa)]
    return {k: int((r[0] if r else {}).get(k) or 0) for k in ("total", "done", "with_order", "minutes", "far")}


# ── Lokasi ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def titik(lat: Optional[float], lon: Optional[float]) -> None:
    for nilai, batas in ((lat, 90), (lon, 180)):
        if nilai is not None and (not math.isfinite(nilai) or abs(nilai) > batas):
            raise HTTPException(status_code=400, detail="Lokasi dari HP tidak terbaca dengan benar. Coba ambil lokasi lagi.")


async def batas_jarak(entity_id: str) -> int:
    from services.nilai_pengaturan import nilai
    return int(await nilai("kunjungan.jarak_peringatan_m", entity_id or ""))


def lokasi_toko(cus: Optional[Dict[str, Any]]) -> Optional[tuple]:
    """Titik toko yang tercatat (verifikasi menunggu atau disetujui); foto yang ditolak tidak dipakai."""
    v = (cus or {}).get("verification") or {}
    if v.get("status") == "ditolak" or v.get("lat") is None or v.get("lng") is None:
        return None
    return float(v["lat"]), float(v["lng"])


async def catat_lokasi(cus: Optional[Dict[str, Any]], entity_id: str, lat: Optional[float], lon: Optional[float],
                       accuracy: Optional[float]) -> Dict[str, Any]:
    """Isian lokasi satu titik masuk/keluar. Ketelitian HP dikurangkan supaya sinyal lemah tidak dianggap jauh."""
    toko = lokasi_toko(cus)
    batas = await batas_jarak((cus or {}).get("entity_id") or entity_id)
    jarak = round(haversine_m(lat, lon, *toko)) if toko and lat is not None and lon is not None else None
    teliti = float(accuracy) if accuracy and math.isfinite(accuracy) and accuracy > 0 else 0.0
    return {"lat": lat, "lon": lon, "accuracy": round(teliti, 1) or None, "distance_m": jarak, "limit_m": batas,
            "store_located": bool(toko), "far": bool(jarak is not None and batas > 0 and jarak - teliti > batas)}


# ── Masuk ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def prospek_pelaku(lead_id: str, actor: Dict[str, Any], sebutan: str = "Anda") -> Dict[str, Any]:
    from services.customer_service import _entity_allowed   # noqa: SLF001 — aturan PT pengguna yang sama dengan pelanggan
    lead = await db.crm_leads.find_one({"id": lead_id}, {"_id": 0})
    if not lead:
        raise HTTPException(status_code=404, detail="Prospek tidak ditemukan.")
    if not _entity_allowed(actor, lead) or (own_scoped(actor) and not await owns(actor, lead.get("owner_id"))):
        raise HTTPException(status_code=403, detail=f"Prospek ini bukan milik {sebutan}.")
    return lead


async def toko_pelaku(customer_id: str, actor: Dict[str, Any], sebutan: str = "Anda") -> Dict[str, Any]:
    from services.customer_service import UBAH, can_access_customer
    cus = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not cus:
        raise HTTPException(status_code=404, detail="Toko tidak ditemukan.")
    if not await can_access_customer(actor, cus, untuk=UBAH):
        raise HTTPException(status_code=403, detail=f"{cus.get('name') or 'Toko ini'} bukan toko {sebutan}.")
    return cus


async def _rencana_hari_ini(actor_id: str, tgl: str, customer_id: str, lead_id: str) -> Dict[str, Any]:
    if not (customer_id or lead_id):
        return {}
    kunci = {"customer_id": customer_id} if customer_id else {"lead_id": lead_id}
    return await db.visit_plans.find_one({"sales_id": actor_id, "date": tgl, "status": "rencana", **kunci}, {"_id": 0}) or {}


async def mulai(actor: Dict[str, Any], emp: Dict[str, Any], p: Any) -> Dict[str, Any]:
    if await db.hr_visits.find_one({"employee_id": emp["id"], "status": "ongoing"}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="Selesaikan kunjungan yang sedang berjalan dulu.")
    titik(p.lat, p.lon)
    if p.purpose and not is_valid("visit_purpose", p.purpose):
        raise HTTPException(status_code=400, detail="Tujuan kunjungan tidak dikenal. Pilih dari daftar.")
    lead = await prospek_pelaku(p.lead_id, actor) if p.lead_id else None
    cid = p.customer_id or (lead or {}).get("customer_id") or ""
    cus = await toko_pelaku(cid, actor) if cid else None
    nama = (cus or {}).get("name") or p.customer_name or (lead or {}).get("company") or (lead or {}).get("name") or ""
    now = datetime.now(WIB)
    tgl = now.date().isoformat()
    rencana = await _rencana_hari_ini(actor["id"], tgl, cid, p.lead_id)
    lok = await catat_lokasi(cus, emp.get("entity_id", ""), p.lat, p.lon, p.accuracy)
    doc = {
        "id": new_id("visit"), "employee_id": emp["id"], "employee_name": emp.get("name", ""), "user_id": actor["id"],
        "customer_id": cid, "customer_name": nama or "(tanpa nama toko)", "lead_id": p.lead_id or "",
        "plan_id": rencana.get("id") or "", "purpose": p.purpose or rencana.get("purpose") or "",
        "date": tgl, "check_in": {"ts": now.isoformat(), "photo_url": p.photo_url or "", **lok}, "check_out": None,
        "notes": p.notes or rencana.get("note") or "", "outcome": "", "linked_so_id": "", "links": [], "photos": [],
        "follow_up_date": "", "follow_up_note": "", "status": "ongoing", "duration_min": 0,
        "entity_id": emp.get("entity_id", ""), "created_at": now_iso(), "updated_at": now_iso(),
    }
    await db.hr_visits.insert_one(dict(doc))
    await tl.sentuh_prospek(p.lead_id)
    return doc


# ── Dokumen yang terjadi ────────────────────────────────────────────────────────────────────────────────────────────
def _utc(ts: Any) -> str:
    try:
        d = datetime.fromisoformat(str(ts))
    except ValueError:
        return ""
    return (d if d.tzinfo else d.replace(tzinfo=WIB)).astimezone(timezone.utc).isoformat()


def _milik(jenis: str, q: Dict[str, Any], actor: Dict[str, Any], *, sendiri: bool) -> Dict[str, Any]:
    if DOKUMEN[jenis][0] == "sales_orders":
        return sales_ownership.apply_scope(q, actor, mine=True if sendiri else None)
    if sendiri or own_scoped(actor):
        return {**q, "created_by": {"$in": [x for x in (actor.get("id"), actor.get("email")) if x]}}
    return q


async def dokumen_kunjungan(v: Dict[str, Any], actor: Dict[str, Any], pt: List[str]) -> List[Dict[str, Any]]:
    """Dokumen toko itu buatan sales ini sejak awal hari kunjungan. `during` = dibuat sesudah masuk."""
    if not v.get("customer_id"):
        return []
    masuk = _utc((v.get("check_in") or {}).get("ts")) or v.get("created_at") or ""
    awal = _utc(f"{v['date']}T00:00:00+07:00")
    akhir = _utc((v.get("check_out") or {}).get("ts")) or now_iso()
    out = []
    for jenis, (kol, tetap, label) in DOKUMEN.items():
        q = _milik(jenis, {**tetap, "customer_id": v["customer_id"], "entity_id": {"$in": pt}, "status": {"$nin": _BATAL},
                           "created_at": {"$gte": awal, "$lte": akhir}}, actor, sendiri=True)
        async for d in db[kol].find(q, {"_id": 0, "id": 1, "number": 1, "created_at": 1}).sort("created_at", 1).limit(50):
            out.append({"type": jenis, "id": d["id"], "number": d.get("number") or "", "label": label,
                        "created_at": d.get("created_at") or "", "during": str(d.get("created_at") or "") >= masuk})
    return sorted(out, key=lambda x: x["created_at"])


async def _tautan(v: Dict[str, Any], links: Optional[List[Any]], actor: Dict[str, Any], pt: List[str]) -> List[Dict[str, Any]]:
    if links is None:
        return [{k: d[k] for k in ("type", "id", "number")} for d in await dokumen_kunjungan(v, actor, pt) if d["during"]]
    out: List[Dict[str, Any]] = []
    for x in links:
        if x.type not in DOKUMEN:
            raise HTTPException(status_code=400, detail="Jenis dokumen yang ditautkan tidak dikenal.")
        kol, tetap, label = DOKUMEN[x.type]
        q: Dict[str, Any] = {**tetap, "id": x.id, "entity_id": {"$in": pt}, "customer_id": v.get("customer_id") or "__tanpa_toko__"}
        d = await db[kol].find_one(_milik(x.type, q, actor, sendiri=False), {"_id": 0, "id": 1, "number": 1})
        if not d:
            raise HTTPException(status_code=400, detail=f"{label} itu tidak ditemukan untuk toko yang dikunjungi.")
        if d["id"] not in [y["id"] for y in out]:
            out.append({"type": x.type, "id": d["id"], "number": d.get("number") or ""})
    return out


async def _hasil(v: Dict[str, Any], p: Any, actor: Dict[str, Any], pt: List[str]) -> Dict[str, Any]:
    """G1-C — hasil kunjungan. Pesanan dikenali dari id atau nomornya, harus milik sales itu dan milik toko yang dikunjungi;
    belum ada pesanannya → boleh kosong."""
    outcome = kanon("visit_outcome", p.outcome) or "other"
    if not is_valid("visit_outcome", outcome):
        raise HTTPException(status_code=400, detail="Hasil kunjungan tidak dikenal. Pilih dari daftar.")
    out = {"outcome": outcome, "linked_so_id": "", "linked_so_number": ""}
    ref = (p.linked_so_id or "").strip()
    if outcome != "order" or not ref:
        return out
    q: Dict[str, Any] = {"$or": [{"id": ref}, {"number": ref}], "entity_id": {"$in": pt}}
    if v.get("customer_id"):
        q["customer_id"] = v["customer_id"]
    so = await db.sales_orders.find_one(sales_ownership.apply_scope(q, actor), {"_id": 0, "id": 1, "number": 1, "order_type": 1})
    if not so:
        raise HTTPException(status_code=400, detail="Pesanan itu tidak ditemukan untuk pelanggan yang dikunjungi.")
    return {**out, "linked_so_id": so["id"], "linked_so_number": so.get("number", ""), "_jenis": so.get("order_type")}


# ── Keluar ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def selesai(v: Dict[str, Any], actor: Dict[str, Any], p: Any, pt: List[str]) -> Dict[str, Any]:
    """Tutup kunjungan. Semua isian diperiksa sebelum ada yang ditulis; tulisan akhirnya bersyarat `status: ongoing`."""
    titik(p.lat, p.lon)
    hasil = await _hasil(v, p, actor, pt)
    jenis_so = hasil.pop("_jenis", "")
    links = await _tautan(v, p.links, actor, pt)
    if hasil["linked_so_id"] and hasil["linked_so_id"] not in [x["id"] for x in links]:
        links.insert(0, {"type": "sample" if jenis_so == "sample" else "sales_order", "id": hasil["linked_so_id"],
                         "number": hasil["linked_so_number"]})
    if hasil["outcome"] == "order" and not hasil["linked_so_id"]:
        so = next((x for x in links if x["type"] == "sales_order"), None)
        if so:
            hasil.update(linked_so_id=so["id"], linked_so_number=so["number"])
    lanjut = tl.tanggal_isian(p.follow_up_date, kosong=True)
    tutup = [d["id"] for d in await janji_terbuka(v, actor) if d["id"] in set(p.done_follow_ups or [])]
    cus = await db.customers.find_one({"id": v["customer_id"]}, {"_id": 0}) if v.get("customer_id") else None
    now = datetime.now(WIB)
    try:
        durasi = max(0, int((now - datetime.fromisoformat(v["check_in"]["ts"])).total_seconds() // 60))
    except (ValueError, KeyError, TypeError) as exc:
        logger.warning("[kunjungan] jam masuk %s tidak terbaca: %s", v.get("id"), exc)
        durasi = 0
    isi = {
        "check_out": {"ts": now.isoformat(), **await catat_lokasi(cus, v.get("entity_id", ""), p.lat, p.lon, p.accuracy)},
        "status": "done", "duration_min": durasi, **hasil, "links": links, "follow_up_date": lanjut,
        "follow_up_note": (p.follow_up_note or "").strip() if lanjut else "", "updated_at": now_iso(),
    }
    if p.notes:
        isi["notes"] = (v.get("notes", "") + "\n" + p.notes).strip()
    baru = await db.hr_visits.find_one_and_update({"id": v["id"], "status": "ongoing"}, {"$set": isi}, projection={"_id": 0},
                                                  return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail="Kunjungan sudah selesai.")
    if v.get("plan_id"):
        await db.visit_plans.update_one({"id": v["plan_id"], "status": "rencana"},
                                        {"$set": {"status": "selesai", "visit_id": v["id"], "updated_at": now_iso()}})
    await tl.selesaikan(tutup, actor, "Dibereskan saat kunjungan", visit_id=v["id"])
    lead = await db.crm_leads.find_one({"id": v["lead_id"]}, {"_id": 0}) if v.get("lead_id") else None
    if lanjut:
        await tl.buat(tgl=lanjut, catatan=isi["follow_up_note"] or (p.notes or "").strip() or "Tindak lanjut kunjungan", actor=actor,
                      entity_id=(cus or lead or {}).get("entity_id") or v.get("entity_id", ""), lead=lead, visit_id=v["id"],
                      customer=cus or {"id": None, "name": "" if lead else v.get("customer_name")},
                      fid=f"intx_{v['id']}", channel="visit")
    elif lead:
        await tl.sentuh_prospek(lead["id"])
    return baru


async def janji_terbuka(v: Dict[str, Any], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Tindak lanjut terbuka milik pelaku untuk toko/prospek yang sedang dikunjungi."""
    pihak = [{k: v[k]} for k in ("customer_id", "lead_id") if v.get(k)]
    if not pihak:
        return []
    q = {"$and": [tl.klausa_pemilik([actor["id"]]), {"$or": pihak}, tl.terbuka()]}
    return [tl.tampil(d) async for d in db[tl.KOL].find(q, {"_id": 0}).sort("follow_up_date", 1).limit(50)]


# ── Foto ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def tambah_foto(v: Dict[str, Any], *, data: bytes, filename: str, content_type: str) -> Dict[str, Any]:
    from services import storage_service as st
    if v.get("status") != "ongoing" and v.get("date") != tanggal_buku():
        raise HTTPException(status_code=409, detail="Foto hanya bisa ditambahkan pada hari kunjungannya.")
    if len(v.get("photos") or []) >= MAKS_FOTO:
        raise HTTPException(status_code=409, detail=f"Satu kunjungan paling banyak {MAKS_FOTO} foto.")
    try:
        ct = st.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if ct not in _EKSTENSI:
        raise HTTPException(status_code=400, detail="Kirim foto (JPG, PNG, WEBP, atau GIF).")
    path = st.build_path(FOLDER_FOTO, _EKSTENSI[ct])
    await st.put_object(path, data, ct)
    foto = {"id": new_id("vph"), "path": path, "content_type": ct, "size": len(data), "at": now_iso(),
            "saat": "berjalan" if v.get("status") == "ongoing" else "sesudah"}
    return await db.hr_visits.find_one_and_update(
        {"id": v["id"]}, {"$push": {"photos": foto}, "$set": {"updated_at": now_iso()}}, projection={"_id": 0},
        return_document=ReturnDocument.AFTER)
