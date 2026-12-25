"""CRM Omnichannel (MVP manual) — Lead pipeline + timeline interaksi.

Pencatatan manual (tanpa integrasi API eksternal). Dua koleksi:
- `crm_leads`      : prospek dengan pipeline stage (new→qualified→proposal→won→lost)
- `crm_interactions`: catatan interaksi multi-channel (phone/email/whatsapp/meeting/chat/sms/other)

Scoping per-entitas; row-level: sales hanya data miliknya (owner/creator).
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from db import db
from services import pintu_status
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID
from domain_registry import enum_items, is_valid, values_of
from services import tindak_lanjut as tl

# G1-C — tahap prospek dari registri enum (sumber yang sama dengan layar komputer & HP lewat `/api/enums`).
STAGES = values_of("lead_stage")
STAGE_LABELS = {v["value"]: v["label"] for v in enum_items("lead_stage")}
TAHAP_BERJALAN = [v["value"] for v in enum_items("lead_stage") if not v.get("closed")]
CHANNELS = ["phone", "email", "whatsapp", "meeting", "visit", "chat", "sms", "other"]


# ═══════════════════════════════════════════════════════════════════════════
#  LEADS
# ═══════════════════════════════════════════════════════════════════════════

def _tahap(lead: Dict[str, Any]) -> str:
    """Tahap prospek; tahap lama yang tidak dikenal dibaca sebagai tahap pertama supaya tidak hilang dari papan."""
    return lead.get("stage") if lead.get("stage") in STAGES else STAGES[0]


def riwayat(lead: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Riwayat tahap; prospek lama (sebelum G6-D) yang belum punya riwayat dibaca sebagai satu baris: tahapnya sekarang."""
    if lead.get("stage_history"):
        return lead["stage_history"]
    return [{"from": "", "to": _tahap(lead), "at": lead.get("stage_changed_at") or lead.get("created_at") or "", "by": "",
             "by_id": "", "reason": lead.get("lost_reason") or "", "note": lead.get("lost_note") or ""}]


def _langkah(dari: str, ke: str, actor: Dict[str, Any], alasan: str = "", catatan: str = "") -> Dict[str, Any]:
    return {"from": dari, "to": ke, "at": now_iso(), "by": actor.get("name") or "", "by_id": actor.get("id") or "",
            "reason": alasan or "", "note": (catatan or "").strip()}


async def batas_diam(entity_id: str) -> int:
    from services.nilai_pengaturan import nilai
    return int(await nilai("prospek.hari_diam", entity_id or ""))


def _hari_sejak(ts: Any) -> int:
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return 0
    return max(0, (datetime.now(timezone.utc) - (d if d.tzinfo else d.replace(tzinfo=timezone.utc))).days)


async def klausa_diam(pt: Iterable[str]) -> Dict[str, Any]:
    """Kueri "prospek diam": berjalan, tidak disentuh `prospek.hari_diam` hari (per PT), tanpa tindak lanjut yang menunggu."""
    ors = []
    for e in pt:
        n = await batas_diam(e)
        if n > 0:
            ors.append({"entity_id": e, "updated_at": {"$lt": (datetime.now(timezone.utc) - timedelta(days=n)).isoformat()}})
    if not ors:
        return {"id": "__tidak_ada__"}
    menunggu = await db.crm_interactions.distinct("lead_id", tl.terbuka(
        {"lead_id": {"$nin": [None, ""]}, "follow_up_date": {"$gte": tl.tanggal_buku()}}))
    return {"$and": [{"stage": {"$nin": [k for k in STAGES if k not in TAHAP_BERJALAN]}}, {"$or": ors}, {"id": {"$nin": menunggu}}]}


async def hitung_diam(pt: Iterable[str]) -> Dict[str, int]:
    """Pemilik → jumlah prospek diam (papan tim)."""
    out: Dict[str, int] = {}
    async for x in db.crm_leads.find(await klausa_diam(pt), {"_id": 0, "owner_id": 1}):
        out[x.get("owner_id") or ""] = out.get(x.get("owner_id") or "", 0) + 1
    return out


async def lengkapi(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tambahan untuk layar: tindak lanjut berikut, lama diam, dan tanda diam. Riwayat hanya ikut di rincian."""
    lanjut = await tl.berikut_per_prospek(r["id"] for r in rows)
    batas = {e: await batas_diam(e) for e in {r.get("entity_id") or "" for r in rows}}
    for r in rows:
        r.pop("stage_history", None)
        r["next_follow_up"] = lanjut.get(r["id"])
        r["silent_days"] = _hari_sejak(r.get("updated_at"))
        n = batas[r.get("entity_id") or ""]
        menunggu = bool(r["next_follow_up"]) and r["next_follow_up"]["state"] != "terlambat"
        r["silent"] = bool(n > 0 and _tahap(r) in TAHAP_BERJALAN and r["silent_days"] >= n and not menunggu)
    return rows


def saring_prospek(scope: Dict[str, Any], stage: Optional[str] = None, owner_id: Optional[str] = None) -> Dict[str, Any]:
    q = dict(scope)
    if stage:
        q["stage"] = stage
    if owner_id:      # digabung, bukan menimpa: `scope` bisa sudah membatasi pemilik ke milik sendiri / tim
        q = {"$and": [q, {"owner_id": owner_id}]}
    return q


async def list_leads(scope: Dict[str, Any], stage: Optional[str] = None,
                     owner_id: Optional[str] = None) -> List[Dict[str, Any]]:
    q = saring_prospek(scope, stage, owner_id)
    return await lengkapi(await db.crm_leads.find(q, {"_id": 0}).sort("updated_at", -1).to_list(1000))


async def board(scope: Dict[str, Any]) -> Dict[str, Any]:
    rows = await lengkapi(await db.crm_leads.find(scope, {"_id": 0}).sort("updated_at", -1).to_list(2000))
    columns = []
    for s in STAGES:
        items = [r for r in rows if _tahap(r) == s]
        columns.append({
            "stage": s,
            "label": STAGE_LABELS[s],
            "count": len(items),
            "total_value": round(sum(float(r.get("est_value", 0) or 0) for r in items), 2),
            "leads": items,
        })
    return {"columns": columns, "total": len(rows)}


async def pipeline_stats(scope: Dict[str, Any]) -> Dict[str, Any]:
    rows = await db.crm_leads.find(scope, {"_id": 0}).to_list(5000)
    by_stage: Dict[str, Any] = {}
    for s in STAGES:
        items = [r for r in rows if _tahap(r) == s]
        by_stage[s] = {
            "count": len(items),
            "value": round(sum(float(r.get("est_value", 0) or 0) for r in items), 2),
        }
    won = by_stage["won"]["count"]
    lost = by_stage["lost"]["count"]
    decided = won + lost
    open_stages = TAHAP_BERJALAN
    return {
        "by_stage": by_stage,
        "win_rate": round(won / decided * 100, 1) if decided > 0 else 0.0,
        "open_count": sum(by_stage[s]["count"] for s in open_stages),
        "open_value": round(sum(by_stage[s]["value"] for s in open_stages), 2),
        "won_value": by_stage["won"]["value"],
        "total": len(rows),
    }


async def create_lead(data: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    owner_id = data.get("owner_id") or actor["id"]
    owner_name = (data.get("owner_name") or "").strip()
    if owner_id and not owner_name:
        u = await db.users.find_one({"id": owner_id}, {"_id": 0, "name": 1})
        owner_name = (u or {}).get("name", actor.get("name", ""))
    stage = data.get("stage") if data.get("stage") in STAGES else "new"
    doc = {
        "id": new_id("lead"),
        "entity_id": entity_id,
        "name": (data.get("name") or "").strip(),
        "company": (data.get("company") or "").strip(),
        "phone": (data.get("phone") or "").strip(),
        "email": (data.get("email") or "").strip(),
        "source": data.get("source") or "other",
        "stage": stage,
        "est_value": float(data.get("est_value") or 0),
        "owner_id": owner_id,
        "owner_name": owner_name,
        "notes": (data.get("notes") or "").strip(),
        "customer_id": None,
        "lost_reason": None,
        "created_by": actor.get("name", "system"),
        "created_by_id": actor["id"],
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "stage_changed_at": now_iso(),
        "stage_history": [_langkah("", stage, actor)],
    }
    await db.crm_leads.insert_one(dict(doc))
    return safe_doc(doc)


async def get_lead(lead_id: str) -> Optional[Dict[str, Any]]:
    return await db.crm_leads.find_one({"id": lead_id}, {"_id": 0})


async def rincian(lead: Dict[str, Any]) -> Dict[str, Any]:
    """Prospek dengan riwayat tahap, semua catatan, kunjungan, dan rencananya (akses dijaga pemanggil lewat pemilik prospek)."""
    from services.kunjungan_service import tampil
    lid, tahap = lead["id"], riwayat(lead)
    catatan = [x async for x in db.crm_interactions.find({"lead_id": lid}, {"_id": 0}).sort("occurred_at", -1).limit(300)]
    lanjut = [tl.tampil(x) for x in catatan if tl.tanggal(x.get("follow_up_date")) and not x.get("follow_up_done_at")]
    kunjungan = [tampil(x) async for x in db.hr_visits.find({"lead_id": lid}, {"_id": 0}).sort("created_at", -1).limit(200)]
    rencana = [x async for x in db.visit_plans.find({"lead_id": lid, "status": "rencana"}, {"_id": 0}).sort("date", 1).limit(50)]
    return {"lead": (await lengkapi([dict(lead)]))[0], "stage_history": tahap, "interactions": catatan, "visits": kunjungan,
            "plans": rencana, "follow_ups": sorted(lanjut, key=lambda x: x["date"])}


async def update_lead(lead_id: str, data: Dict[str, Any], actor: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    existing = await db.crm_leads.find_one({"id": lead_id}, {"_id": 0})
    if not existing:
        return None
    allowed = ["name", "company", "phone", "email", "source", "est_value",
               "owner_id", "owner_name", "notes", "stage", "lost_reason", "lost_note"]
    upd: Dict[str, Any] = {}
    for k in allowed:
        if k in data and data[k] is not None:
            upd[k] = data[k]
    if "est_value" in upd:
        upd["est_value"] = float(upd["est_value"] or 0)
    if "stage" in upd:
        if upd["stage"] not in STAGES:
            nama = [STAGE_LABELS[k] for k in STAGES]
            raise ValueError(f"Tahap prospek tidak dikenal. Pilih: {', '.join(nama[:-1])}, atau {nama[-1]}.")
    if upd.get("lost_reason") and not is_valid("lead_lost_reason", upd["lost_reason"]):
        raise ValueError("Alasan gagal tidak dikenal. Pilih dari daftar.")
    akhir = upd.get("stage") or existing.get("stage")
    dorong: Dict[str, Any] = {}
    if akhir != existing.get("stage"):
        upd["stage_changed_at"] = now_iso()
        langkah = _langkah(existing.get("stage") or "", akhir, actor or {}, upd.get("lost_reason") if akhir == "lost" else "",
                           upd.get("lost_note") if akhir == "lost" else "")
        # Prospek lama: tahap sebelumnya ikut ditulis sekali supaya riwayatnya tidak mulai dari tengah.
        dorong = {"stage_history": {"$each": ([] if existing.get("stage_history") else riwayat(existing)) + [langkah]}}
    if akhir != "lost":
        upd.update(lost_reason=None, lost_note="")
    if upd.get("owner_id") and not upd.get("owner_name"):
        u = await db.users.find_one({"id": upd["owner_id"]}, {"_id": 0, "name": 1})
        upd["owner_name"] = (u or {}).get("name", "")
    upd["updated_at"] = now_iso()
    # G2-C — tahap hanya berpindah dari tahap yang tadi dibaca: dua orang yang memindahkan prospek yang sama tidak saling menimpa.
    await pintu_status.tulis("crm_leads", {"id": lead_id}, {"$set": upd, **({"$push": dorong} if dorong else {})},
                             **({"hanya_dari": existing.get("stage")} if "stage" in upd else {}))
    if upd.get("owner_id") and upd["owner_id"] != existing.get("owner_id"):      # tindak lanjut ikut pemilik baru; rencana pemilik lama batal
        await db.crm_interactions.update_many(tl.terbuka({"lead_id": lead_id}),
                                              {"$set": {"owner_id": upd["owner_id"], "owner_name": upd.get("owner_name") or ""}})
        await pintu_status.tulis_banyak("visit_plans", {"lead_id": lead_id, "status": "rencana"}, {"$set": {"status": "batal", "updated_at": now_iso()}})
    baru = safe_doc(await db.crm_leads.find_one({"id": lead_id}, {"_id": 0}))
    return (await lengkapi([baru]))[0] if baru else None


async def _bawa_ke_pelanggan(lead: Dict[str, Any], customer_id: str, actor: Dict[str, Any]) -> None:
    """Sesudah konversi: catatan, tindak lanjut, kunjungan, dan rencana prospek menunjuk ke pelanggannya. Aman diulang."""
    cus = await db.customers.find_one({"id": customer_id}, {"_id": 0, "name": 1}) or {}
    ke = {"customer_id": customer_id, "customer_name": cus.get("name") or ""}
    for kol in ("crm_interactions", "hr_visits", "visit_plans"):
        await db[kol].update_many({"lead_id": lead["id"]}, {"$set": ke})
    if (lead.get("notes") or "").strip():
        await db.crm_interactions.update_one({"id": f"intx_{lead['id']}"}, {"$setOnInsert": {
            "id": f"intx_{lead['id']}", "entity_id": lead.get("entity_id"), **ke, "lead_id": lead["id"], "channel": "other",
            "direction": "outbound", "subject": "Catatan saat masih prospek", "notes": lead["notes"].strip(), "follow_up_date": None,
            "occurred_at": lead.get("created_at") or now_iso(), "created_by": lead.get("owner_name") or actor.get("name") or "",
            "created_by_id": lead.get("owner_id") or actor.get("id"), "created_at": now_iso()}}, upsert=True)


async def delete_lead(lead_id: str) -> bool:
    r = await db.crm_leads.delete_one({"id": lead_id})
    return r.deleted_count > 0


async def convert_lead(lead_id: str, actor: Dict[str, Any],
                       existing_customer_id: Optional[str] = None, *, isian: Optional[Dict[str, Any]] = None):
    """Lead → pelanggan. Ke toko yang ada: `assert_customer_usable` + `can_access_customer`, pemegang tidak diubah. Ke toko
    baru (PLG-T5): lewat `customer_write_service.create_customer(sumber="lead")` — nama toko = `isian.name` atau perusahaan
    lead (kosong → 400 `NAMA_TOKO_KOSONG`, tanpa cadangan "Pelanggan Baru"), PIC & HP = isian atau kontak lead, kota wajib
    (→ 400 `KOTA_WAJIB`; keputusan S2: cukup sampai kota, alamat jalan boleh menyusul), pemegang = pemilik lead yang harus
    aktif di daftar sales PT (→ 400 `SALES_BUKAN_DAFTAR`). Semua validasi sebelum klaim; galat sesudah klaim
    melepas kunci lead."""
    from fastapi import HTTPException
    from services import customer_ownership as co
    from services import customer_write_service as cws
    from services.customer_identity import assert_customer_usable, periksa_nama_toko
    from services.customer_service import UBAH, can_access_customer
    isian = dict(isian or {})
    lead = await db.crm_leads.find_one({"id": lead_id}, {"_id": 0})
    if not lead:
        return None, "Lead tidak ditemukan"
    if lead.get("customer_id"):
        return None, "Lead sudah dikonversi ke pelanggan."
    data: Dict[str, Any] = {}
    if existing_customer_id:
        cust = await db.customers.find_one({"id": existing_customer_id}, {"_id": 0})
        if cust and cust.get("entity_id") and lead.get("entity_id") and cust["entity_id"] != lead["entity_id"]:
            cust = None  # GN-09 — customer badan usaha lain diperlakukan tidak ditemukan
        if not cust:
            return None, "Pelanggan tujuan tidak ditemukan."
        await assert_customer_usable(cust)      # 409 PELANGGAN_DIGABUNG / PELANGGAN_NONAKTIF
        if not await can_access_customer(actor, cust, untuk=UBAH):   # R-T10a — PT lama hanya baca
            raise HTTPException(status_code=403, detail="Customer ini bukan milik Anda")
        customer_id = existing_customer_id
    else:
        customer_id = None
        ent = lead.get("entity_id") or DEFAULT_ENTITY_ID
        nama = (isian.get("name") or "").strip() or (lead.get("company") or "").strip()
        pic = (isian.get("pic_name") or "").strip() or (lead.get("name") or "").strip()
        periksa_nama_toko(nama, pic)                                      # 400 NAMA_TOKO_KOSONG / NAMA_SAMA_PIC
        alamat = (isian.get("address") or lead.get("address") or "").strip()
        if not any((x or "").strip() for x in (isian.get("city"), isian.get("city_code"), lead.get("city"))):
            raise cws._galat(400, "KOTA_WAJIB", cws.PESAN_KOTA_WAJIB)
        await co.periksa_daftar_sales([lead.get("owner_id") or ""], ent)    # 400 SALES_BUKAN_DAFTAR
        data = {**{k: v for k, v in isian.items() if k not in ("name", "address", "alasan_kembar") and v},
                "name": nama, "pic_name": pic, "phone": (isian.get("phone") or "").strip() or lead.get("phone") or "",
                "email": lead.get("email") or "", "address": alamat, "assigned_sales_id": lead["owner_id"]}
        data.setdefault("city", lead.get("city") or "")
    # INV-ATOMIC-01 — klaim lead (belum punya customer_id) sebelum customer/interaksi ditulis:
    # dua konversi bersamaan tidak boleh melahirkan dua pelanggan dari satu lead.
    from services import atomic_claim as _saga
    klaim = await _saga.claim("crm_leads", lead_id, "lead_convert",
                              precondition={"customer_id": {"$in": [None, ""]}}, actor=actor.get("name", ""))
    if not customer_id:
        try:
            customer = await cws.create_customer(data, actor, entity_id=lead.get("entity_id") or DEFAULT_ENTITY_ID,
                                                 sumber="lead", alasan_kembar=isian.get("alasan_kembar") or "")
        except HTTPException:
            await _saga.release("crm_leads", lead_id, (klaim.get(_saga.LOCK) or {}).get("token", ""))
            raise
        await db.customers.update_one({"id": customer["id"]}, {"$set": {"source_lead_id": lead_id}})
        customer_id = customer["id"]
    langkah = [] if lead.get("stage") == "won" else [_langkah(lead.get("stage") or "", "won", actor, catatan="Menjadi pelanggan")]
    await pintu_status.tulis(
        "crm_leads", {"id": lead_id, **_saga.milik(klaim)},
        {**_saga.finish_set({"customer_id": customer_id, "stage": "won", "lost_reason": None, "lost_note": "",
                             "updated_at": now_iso(), "stage_changed_at": now_iso()}),
         "$push": {"stage_history": {"$each": ([] if lead.get("stage_history") else riwayat(lead)) + langkah}}},
        hanya_dari=klaim.get("stage"))
    await _bawa_ke_pelanggan(lead, customer_id, actor)
    updated = safe_doc(await db.crm_leads.find_one({"id": lead_id}, {"_id": 0}))
    return {"lead": updated, "customer_id": customer_id}, None


# ═══════════════════════════════════════════════════════════════════════════
#  INTERACTIONS
# ═══════════════════════════════════════════════════════════════════════════

async def list_interactions(scope: Dict[str, Any], customer_id: Optional[str] = None,
                            lead_id: Optional[str] = None, channel: Optional[str] = None,
                            limit: int = 300) -> List[Dict[str, Any]]:
    q = dict(scope)
    if customer_id:
        q["customer_id"] = customer_id
    if lead_id:
        q["lead_id"] = lead_id
    if channel:
        q["channel"] = channel
    return await db.crm_interactions.find(q, {"_id": 0}).sort("occurred_at", -1).to_list(limit)


async def create_interaction(data: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    channel = data.get("channel") if data.get("channel") in CHANNELS else "other"
    direction = data.get("direction") if data.get("direction") in ("inbound", "outbound") else "outbound"
    customer_id = data.get("customer_id") or None
    customer_name = ""
    if customer_id:
        c = await db.customers.find_one({"id": customer_id}, {"_id": 0, "name": 1})
        customer_name = (c or {}).get("name", "")
    doc = {
        "id": new_id("intx"),
        "entity_id": entity_id,
        "customer_id": customer_id,
        "customer_name": customer_name,
        "lead_id": data.get("lead_id") or None,
        "channel": channel,
        "direction": direction,
        "subject": (data.get("subject") or "").strip(),
        "notes": (data.get("notes") or "").strip(),
        "occurred_at": data.get("occurred_at") or now_iso(),
        "follow_up_date": data.get("follow_up_date") or None,
        "follow_up_done_at": "",
        "owner_id": actor["id"], "owner_name": actor.get("name", ""),
        "created_by": actor.get("name", "system"),
        "created_by_id": actor["id"],
        "created_at": now_iso(),
    }
    await db.crm_interactions.insert_one(dict(doc))
    await tl.sentuh_prospek(doc["lead_id"] or "")
    return safe_doc(doc)


async def get_interaction(intx_id: str) -> Optional[Dict[str, Any]]:
    return await db.crm_interactions.find_one({"id": intx_id}, {"_id": 0})


async def delete_interaction(intx_id: str) -> bool:
    r = await db.crm_interactions.delete_one({"id": intx_id})
    return r.deleted_count > 0
