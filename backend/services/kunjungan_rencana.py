"""G6-D — RENCANA KUNJUNGAN MINGGUAN (`visit_plans`) dan papan tim.

Satu baris = satu toko (atau prospek) di satu tanggal untuk satu sales; id turunan PT + sales + tanggal + tujuan supaya
kirim ulang tidak menggandakan. Status: `rencana` → `selesai` (kunjungannya ditutup) atau `batal`. Urutan yang tampil dihitung
saat dibaca (1, 2, 3 …), jadi baris yang batal tidak meninggalkan nomor kosong.

Cakupan: sales menyusun rencananya sendiri; pemegang cakupan data tim/semua melihat dan menyusun rencana sales dalam
cakupannya (`services/data_scope.py`). Toko yang direncanakan harus boleh dibuka oleh sales yang akan berkunjung.
Pencapaian = kunjungan selesai orang itu dalam minggu Senin–Minggu dibanding `kunjungan.target_per_minggu`.
"""
from __future__ import annotations

import hashlib
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso, safe_doc
from db import db
from services import pintu_status
from domain_registry import is_valid
from services import tindak_lanjut as tl
from services.book_date import tanggal_buku
from services.data_scope import owner_ids, owns
from services.kunjungan_service import klausa_sales, prospek_pelaku, tampil, toko_pelaku

KOL = "visit_plans"
MAKS_SEKALI = 50


# ── Tanggal ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def senin(tgl: str = "") -> str:
    try:
        d = date.fromisoformat((tgl or tanggal_buku()).strip()[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail="Tanggal tidak dikenali.")
    return (d - timedelta(days=d.weekday())).isoformat()


def hari_minggu_ini(week: str) -> List[str]:
    return [tl.geser(week, i) for i in range(7)]


def _tanggal(nilai: str) -> str:
    try:
        t = date.fromisoformat(str(nilai or "").strip()).isoformat()
    except ValueError:
        raise HTTPException(status_code=400, detail="Tanggal rencana tidak dikenali. Pilih tanggalnya dari kalender.")
    if t < tanggal_buku():
        raise HTTPException(status_code=400, detail="Tanggal itu sudah lewat. Pilih hari ini atau sesudahnya.")
    return t


def _tujuan(nilai: str) -> str:
    if nilai and not is_valid("visit_purpose", nilai):
        raise HTTPException(status_code=400, detail="Tujuan kunjungan tidak dikenal. Pilih dari daftar.")
    return nilai or ""


# ── Sales yang dituju ───────────────────────────────────────────────────────────────────────────────────────────────
async def sales_dituju(actor: Dict[str, Any], sales_id: str, pt: List[str]) -> Dict[str, Any]:
    """Akun sales yang rencananya dibuka: diri sendiri, atau sales lain dalam cakupan data pelaku dan PT ini."""
    if not sales_id or sales_id == actor["id"]:
        return actor
    if not await owns(actor, sales_id):
        raise HTTPException(status_code=403, detail="Rencana kunjungan sales ini di luar cakupan Anda.")
    u = await db.users.find_one({"id": sales_id}, {"_id": 0, "password_hash": 0, "password": 0})
    tugas = set((u or {}).get("allowed_entity_ids") or [(u or {}).get("home_entity_id")])
    if not u or not tugas & set(pt):
        raise HTTPException(status_code=404, detail="Sales tidak ditemukan di PT ini.")
    return u


async def target_minggu(entity_id: str) -> int:
    from services.nilai_pengaturan import nilai
    return int(await nilai("kunjungan.target_per_minggu", entity_id or ""))


def persen(selesai: int, target: int) -> Optional[int]:
    return round(100 * selesai / target) if target > 0 else None


# ── Baca ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def baris_minggu(sales_id: str, week: str) -> List[Dict[str, Any]]:
    rows = [r async for r in db[KOL].find({"sales_id": sales_id, "date": {"$gte": week, "$lte": tl.geser(week, 6)},
                                          "status": {"$ne": "batal"}}, {"_id": 0})]
    rows.sort(key=lambda r: (r["date"], r.get("urutan") or 0, r.get("created_at") or "", r["id"]))
    nomor: Dict[str, int] = {}
    for r in rows:
        nomor[r["date"]] = nomor.get(r["date"], 0) + 1
        r["urutan"] = nomor[r["date"]]
    return rows


async def minggu(sales: Dict[str, Any], week: str, entity_id: str) -> Dict[str, Any]:
    rows = await baris_minggu(sales["id"], week)
    q = {"$and": [await klausa_sales([sales["id"]]), {"date": {"$gte": week, "$lte": tl.geser(week, 6)}}]}
    kunjungan = [tampil(v) async for v in db.hr_visits.find(q, {"_id": 0}).sort("created_at", 1)]
    selesai = sum(1 for v in kunjungan if v.get("status") == "done")
    target = await target_minggu(entity_id)
    return {"week": week, "days": hari_minggu_ini(week), "sales_id": sales["id"], "sales_name": sales.get("name") or "",
            "rows": rows, "visits": kunjungan, "planned": len(rows), "done": selesai, "target": target,
            "percent": persen(selesai, target)}


# ── Tulis ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def id_rencana(entity_id: str, sales_id: str, tgl: str, sasaran: str) -> str:
    return "vpl_" + hashlib.sha1(f"{entity_id}|{sales_id}|{tgl}|{sasaran}".encode()).hexdigest()[:20]


async def _urutan_berikut(sales_id: str, tgl: str) -> int:
    akhir = await db[KOL].find_one({"sales_id": sales_id, "date": tgl, "status": {"$ne": "batal"}}, {"_id": 0, "urutan": 1},
                                   sort=[("urutan", -1)])
    return int((akhir or {}).get("urutan") or 0) + 1


async def _sasaran(x: Any, sales: Dict[str, Any], sebutan: str) -> Dict[str, Any]:
    if getattr(x, "customer_id", ""):
        cus = await toko_pelaku(x.customer_id, sales, sebutan)
        if cus.get("status") in ("inactive", "merged"):
            raise HTTPException(status_code=400, detail=f"{cus.get('name') or 'Toko ini'} sudah tidak aktif.")
        return {"customer_id": cus["id"], "lead_id": "", "customer_name": cus.get("name") or "", "city": cus.get("city") or ""}
    if getattr(x, "lead_id", ""):
        lead = await prospek_pelaku(x.lead_id, sales, sebutan)
        return {"customer_id": lead.get("customer_id") or "", "lead_id": lead["id"], "city": lead.get("city") or "",
                "customer_name": lead.get("company") or lead.get("name") or ""}
    raise HTTPException(status_code=400, detail="Pilih toko atau prospek yang akan dikunjungi.")


async def _simpan(isi: Dict[str, Any], actor: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    """(baris, baru). Baris yang sudah direncanakan tidak diubah; yang pernah dibatalkan dihidupkan lagi."""
    pid = id_rencana(isi["entity_id"], isi["sales_id"], isi["date"], isi["customer_id"] or isi["lead_id"])
    now = now_iso()
    lama = await db[KOL].find_one({"id": pid}, {"_id": 0})
    if lama and lama["status"] != "batal":
        return lama, False
    isi = {**isi, "urutan": await _urutan_berikut(isi["sales_id"], isi["date"]), "status": "rencana", "visit_id": "", "updated_at": now}
    if lama:
        await pintu_status.tulis(KOL, {"id": pid, "status": "batal"}, {"$set": isi})
        return {**lama, **isi}, True
    doc = {"id": pid, **isi, "created_by_id": actor["id"], "created_by": actor.get("name") or "", "created_at": now}
    r = await db[KOL].update_one({"id": pid}, {"$setOnInsert": dict(doc)}, upsert=True)
    return doc, bool(r.upserted_id)


async def tambah(actor: Dict[str, Any], sales: Dict[str, Any], entity_id: str, p: Any) -> List[Dict[str, Any]]:
    tgl, tujuan = _tanggal(p.date), _tujuan(p.purpose)
    if not p.items:
        raise HTTPException(status_code=400, detail="Pilih paling sedikit satu toko.")
    if len(p.items) > MAKS_SEKALI:
        raise HTTPException(status_code=400, detail=f"Paling banyak {MAKS_SEKALI} toko sekali simpan.")
    sebutan = "Anda" if sales["id"] == actor["id"] else sales.get("name") or "sales itu"
    sasaran = [(await _sasaran(x, sales, sebutan), (x.reason or "").strip()) for x in p.items]      # semua diperiksa sebelum menulis
    out = []
    for s, alasan in sasaran:
        baris, _ = await _simpan({"entity_id": entity_id, "sales_id": sales["id"], "sales_name": sales.get("name") or "", **s,
                                  "date": tgl, "purpose": tujuan, "note": (p.note or "").strip(), "reason": alasan}, actor)
        out.append(safe_doc(baris))
    return out


async def ambil(actor: Dict[str, Any], plan_id: str, q: Dict[str, Any]) -> Dict[str, Any]:
    d = await db[KOL].find_one({**q, "id": plan_id}, {"_id": 0})
    if not d or d["status"] == "batal":
        raise HTTPException(status_code=404, detail="Rencana kunjungan tidak ditemukan.")
    if not await owns(actor, d["sales_id"]):
        raise HTTPException(status_code=403, detail="Rencana kunjungan ini bukan milik Anda.")
    return d


def _masih_rencana(d: Dict[str, Any]) -> None:
    if d["status"] != "rencana":
        raise HTTPException(status_code=409, detail="Kunjungan ini sudah selesai, rencananya tidak bisa diubah.")


async def ubah(actor: Dict[str, Any], d: Dict[str, Any], p: Any) -> Dict[str, Any]:
    _masih_rencana(d)
    isi: Dict[str, Any] = {}
    if p.purpose is not None:
        isi["purpose"] = _tujuan(p.purpose)
    if p.note is not None:
        isi["note"] = p.note.strip()
    if p.date and p.date != d["date"]:      # pindah hari = baris baru di hari tujuan (id mengikuti tanggal), yang lama batal
        tgl = _tanggal(p.date)
        kunci = ("entity_id", "sales_id", "sales_name", "customer_id", "lead_id", "customer_name", "city", "purpose", "note", "reason")
        baris, baru = await _simpan({**{k: d.get(k) or "" for k in kunci}, **isi, "date": tgl}, actor)
        if not baru:
            raise HTTPException(status_code=409, detail=f"{d['customer_name']} sudah ada di rencana hari itu.")
        await batal(d, pindah_ke=baris["id"])
        return safe_doc(baris)
    if isi:
        await db[KOL].update_one({"id": d["id"]}, {"$set": {**isi, "updated_at": now_iso()}})
    return {**d, **isi}


async def batal(d: Dict[str, Any], *, pindah_ke: str = "") -> None:
    _masih_rencana(d)
    await pintu_status.tulis(KOL, {"id": d["id"], "status": "rencana"},
                                  {"$set": {"status": "batal", "moved_to": pindah_ke, "updated_at": now_iso()}})


async def urutkan(sales_id: str, tgl: str, ids: List[str]) -> None:
    ada = [r["id"] for r in await baris_minggu(sales_id, senin(tgl)) if r["date"] == tgl]
    if set(ids) != set(ada) or len(ids) != len(ada):
        raise HTTPException(status_code=409, detail="Rencana hari itu sudah berubah. Muat ulang, lalu urutkan lagi.")
    for n, i in enumerate(ids, start=1):
        await db[KOL].update_one({"id": i, "sales_id": sales_id}, {"$set": {"urutan": n, "updated_at": now_iso()}})


# ── Papan tim ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def tim(actor: Dict[str, Any], week: str, pt: List[str]) -> Dict[str, Any]:
    """Satu baris per sales dalam cakupan pelaku: rencana, kunjungan selesai, target, pesanan, tindak lanjut telat, prospek
    diam. Sales yang belum berkunjung tetap tampil."""
    from services.crm_omnichannel_service import hitung_diam
    from services.incentive_targets import sales_roster
    boleh = await owner_ids(actor)
    akhir = tl.geser(week, 6)
    target = await target_minggu(pt[0] if len(pt) == 1 else "")
    rows: Dict[str, Dict[str, Any]] = {}

    def baris(uid: str, nama: str = "") -> Optional[Dict[str, Any]]:
        if not uid or (boleh is not None and uid not in boleh):
            return None
        r = rows.setdefault(uid, {"sales_id": uid, "sales_name": nama, "planned": 0, "done": 0, "with_order": 0, "minutes": 0,
                                  "far": 0, "follow_up_late": 0, "leads_silent": 0, "target": target})
        r["sales_name"] = r["sales_name"] or nama
        return r

    for e in pt:
        for u in await sales_roster(e):
            if u.get("active"):
                baris(u["id"], u["name"])
    if boleh is not None:
        baris(actor["id"], actor.get("name") or "")
    rentang = {"$gte": week, "$lte": akhir}
    async for p in db[KOL].find({"entity_id": {"$in": pt}, "date": rentang, "status": {"$ne": "batal"}},
                                {"_id": 0, "sales_id": 1, "sales_name": 1}):
        r = baris(p["sales_id"], p.get("sales_name") or "")
        if r:
            r["planned"] += 1
    akun = {e["id"]: e.get("user_id") or "" async for e in db.hr_employees.find({"user_id": {"$nin": ["", None]}},
                                                                              {"_id": 0, "id": 1, "user_id": 1})}
    async for v in db.hr_visits.find({"date": rentang, "status": "done"}, {"_id": 0, "photos": 0, "notes": 0}):
        uid = v.get("user_id") or akun.get(v.get("employee_id"), "")
        r = rows.get(uid) or (baris(uid, v.get("employee_name") or "") if v.get("entity_id") in pt else None)
        if r:
            r["done"] += 1
            r["minutes"] += int(v.get("duration_min") or 0)
            r["with_order"] += 1 if v.get("outcome") == "order" or v.get("linked_so_id") else 0
            r["far"] += 1 if (v.get("check_in") or {}).get("far") else 0
    hi = tanggal_buku()
    async for d in db[tl.KOL].find(tl.terbuka({"entity_id": {"$in": pt}, "follow_up_date": {"$nin": tl.KOSONG, "$lt": hi}}),
                                   {"_id": 0, "id": 1, "owner_id": 1, "created_by_id": 1, "follow_up_date": 1}):
        r = rows.get(tl.pemilik(d))
        if r and tl.tanggal(d["follow_up_date"]) < hi:
            r["follow_up_late"] += 1
    for uid, n in (await hitung_diam(pt)).items():
        if uid in rows:
            rows[uid]["leads_silent"] = n
    for r in rows.values():
        r["percent"] = persen(r["done"], target)
    urut = sorted(rows.values(), key=lambda r: (r["sales_name"].lower(), r["sales_id"]))
    return {"week": week, "target": target, "rows": urut,
            "totals": {k: sum(r[k] for r in urut) for k in ("planned", "done", "with_order", "follow_up_late", "leads_silent")}}
