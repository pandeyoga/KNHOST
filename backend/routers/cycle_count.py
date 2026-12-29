"""Cycle count / stock opname router."""
import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from db import db
from dependencies import require_permission, audit
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID
from entity_scope import entity_ctx, guard_doc
from idempotency import dibuat_pada
from services import hak_roll
from services import warehouse_scope_service as whscope
from services.roll_service import resolve_stock_owner
from services import stock_count_service as scs
from services import registration_freeze as rfz
from services import isi_opname as isi_op   # PP-05 — isi opname per roll: di dokumen sesi, atau satu dokumen per roll bila besar
from services.lingkup_gudang import lingkup_diminta
from services import opname_per_pt as opt   # G3-A — satu sesi per gudang, dipecah per PT di belakang (persetujuan ikut)
from services import cycle_count_state as ccs   # FIX-10 — tabel transisi sesi opname (CAS + riwayat status)
from input_rules import KNIn, ReasonStr, OptReasonStr, require_reason

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")


async def _load_session(session_id: str, request: Request, *, isi: bool = True) -> Dict[str, Any]:
    """KN-A02 — semua aksi tulis sesi opname dijaga entitas seketat GET detail.
    FIX-3a (B2a STM-IN-03) — sesi PENDAFTARAN AWAL (`mode=registration`) punya mesin statusnya sendiri
    (`/api/registration/...`); endpoint opname biasa menolaknya (dulu sesi pendaftaran DITOLAK bisa "dibuka kembali"
    lewat opname biasa lalu berubah menjadi opname per roll).
    `isi=False` = tanpa isi per rollnya bila sesinya besar (memindai satu roll tidak memuat ribuan yang lain)."""
    session = safe_doc(await db.cycle_count_sessions.find_one({"id": session_id}, {"_id": 0}))
    await guard_doc(request, "cycle_count_sessions", session, not_found="Session tidak ditemukan")
    if (session or {}).get("mode") == "registration":
        raise HTTPException(status_code=400, detail=(
            "Sesi ini adalah PENDAFTARAN AWAL gedung — kelola dari menu Pendaftaran awal (tidak lewat opname biasa)."))
    return await isi_op.muat(session) if isi else session


async def _resolve_count_bin(warehouse_id: str, ref: str) -> Dict[str, str]:
    """FIX-3a (B3b INP-02) — bin opname = rujukan struktur gudang sesi (id atau kode rak), disimpan sebagai id.
    Dulu teks bebas: kode rak yang benar (`W01-L2-03`) menghasilkan expected 0 → selisih lebih → roll + jurnal di
    alamat yang tidak ada."""
    key = (ref or "").strip()
    if not key:
        return {"id": "", "code": ""}
    from services import placement_rules as _pr
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0}) or {}
    node = _pr.resolve_bin(wh, key)
    if not node:
        raise HTTPException(status_code=400, detail=(
            f"Bin '{key}' tidak ada di struktur gudang {wh.get('name') or ''} — pilih bin dari daftar lokasi gudang."))
    return {"id": node["bin"]["id"], "code": node["bin"].get("code", "")}


class CycleCountSessionCreate(KNIn):
    warehouse_id: str
    name: str = ""
    notes: str = ""


class CycleCountItemCreate(KNIn):
    product_id: str
    bin_id: str = ""
    notes: str = ""
    owner_entity_id: str = ""  # opsional: entitas pemilik stok (auto-resolve bila kosong)


class CycleCountItemUpdate(KNIn):
    actual_qty: Any = None   # WM-07 — divalidasi scs.valid_qty (≥0, finite) → 400 terbaca, bukan 422/500 NaN
    notes: str = ""


class CycleCountApprove(KNIn):
    # FIX-3a (B3b FRM-09 #10) — tanpa alasan bawaan teks tetap; bila diisi wajib ≥ 5 huruf (K-14).
    reason: OptReasonStr = ""
    zero_cost_reason: OptReasonStr = ""   # FN-14 — wajib bila surplus tanpa biaya acuan


class CycleCountReject(KNIn):
    reason: ReasonStr


@router.post("/cycle-count/sessions")
async def create_session(payload: CycleCountSessionCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "inventory", "cycle_count")
    ctx = await entity_ctx(request)
    # E4.1 — stock opname di gudang khusus badan usaha lain = menghitung barang orang.
    warehouse = await whscope.assert_usable(payload.warehouse_id, ctx.pt_izin_gudang,
                                           action="melakukan stock opname di sini")
    # FIX-1 (B2a STM-IN-02) — opname hanya di gudang lokasi tugas (petugas berpagar). Sesudah sesi lahir, setiap
    # aksi (`_load_session` → `guard_doc`) ikut pagar lokasi karena `cycle_count_sessions` kini terdaftar di
    # `location_scope.WAREHOUSE_FIELDS` (dulu petugas Rancamalang memindai di sesi opname Jakarta → 200).
    from services import location_scope
    await location_scope.assert_warehouse(actor, payload.warehouse_id, "melakukan stock opname di gudang ini")
    from datetime import datetime, timezone
    session = {
        "id": new_id("cc"),
        # E-02 / G3-A — PT pencatat sesi (nomor & saringan daftar). Isinya barang SEMUA PT di gudang itu; persetujuan,
        # penyesuaian, dan jurnalnya per PT pemilik barang (`services/opname_per_pt.py`).
        **opt.pt_pencatat(warehouse, ctx, lingkup_diminta(request)[1]),
        "warehouse_id": payload.warehouse_id,
        "warehouse_name": warehouse["name"],
        "warehouse_city": warehouse.get("city", ""),
        "name": payload.name or f"Count {datetime.now(timezone.utc).strftime('%Y%m%d-%H%M')}",
        "notes": payload.notes,
        "status": "open",
        "status_history": ccs.initial_history("open", actor["name"], "create"),   # FIX-10
        "items": [],
        "created_by": actor["name"], "created_by_id": actor.get("id", ""),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.cycle_count_sessions.insert_one(session)
    await audit(actor["name"], "cycle_count_created", "cycle_count", session["id"], session)
    return safe_doc(session)


CC_LIST_DEFAULT, CC_LIST_MAX = 100, 500


@router.get("/cycle-count/sessions")
async def list_sessions(request: Request, entity_id: str = "", status: str = "", limit: int = CC_LIST_DEFAULT,
                        skip: int = 0) -> Any:
    """FIX-7 (B3b LST-01/LST-07) — dulu `to_list(100)` dokumen UTUH (seluruh `items` + `roll_count.scans` tiap sesi)
    dan terpotong diam-diam. Kini: `skip`/`limit` (bawaan 100, maks 500) + jumlah sungguhan di header
    `X-Total-Count`/`X-Truncated`; `status` (dipisah koma) disaring di server; baris daftar TANPA `items`/`roll_count`
    — diganti `item_count`, `scan_count`, `roll_mode` (layar daftar & kotak persetujuan hanya memakai jumlahnya;
    detail sesi tetap `GET /cycle-count/sessions/{id}`)."""
    await require_permission(request, "inventory", "cycle_count")
    ctx = await entity_ctx(request)
    # E-02 (audit 2026-09-02) — koleksi SCOPED; dulu `find({})` menampilkan sesi PT lain.
    # FIX-1 (K-B1-02, B3a SCP-2) — opname per GEDUNG dalam lokasi kerja, lintas PT yang ditugaskan (PT = label +
    # saringan `entity_id`). Detail/aksi sesi tetap PT dokumen (layar mengirim PT baris sebagai X-Entity-Id).
    from entity_scope import resolve_work_scope
    from services.work_labels import label_rows
    from pagination import clamp_limit, window_meta, window_headers
    base: Dict[str, Any] = {"mode": {"$ne": "registration"}}   # PREP-B — sesi pendaftaran punya daftar sendiri
    sts = [s for s in (status or "").split(",") if s.strip()]
    if sts:
        base["status"] = {"$in": sts}
    q = await resolve_work_scope("cycle_count_sessions", base, ctx, entity_id or None)   # disaring satu PT: `opt.saring_pt`
    lim, sk = clamp_limit(limit, CC_LIST_DEFAULT, CC_LIST_MAX), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    total = await db.cycle_count_sessions.count_documents(q)
    sessions = await db.cycle_count_sessions.aggregate([
        {"$match": q}, {"$sort": {"created_at": -1, "id": -1}}, {"$skip": sk}, {"$limit": lim},
        {"$addFields": {"item_count": {"$cond": [{"$isArray": "$items"}, {"$size": "$items"}, 0]},
                        "scan_count": {"$cond": [{"$isArray": "$roll_count.scans"}, {"$size": "$roll_count.scans"}, 0]},
                        "roll_mode": {"$cond": [{"$ifNull": ["$roll_count", False]}, True, False]}, "potret": "$roll_count.potret"}},
        {"$project": {"_id": 0, "items": 0, "roll_count": 0, "hitung_ulang": 0}}]).to_list(lim)
    dipindai = await isi_op.jumlah_pindaian(sessions)
    for s in sessions:
        if s.pop("potret", None):
            s["scan_count"] = dipindai.get(s["id"], 0)
    rows = await label_rows([opt.tanpa_pt_lain(safe_doc(s), ctx) for s in sessions if s], kinds=False)
    for r in rows:
        if r.get("gudang_bersama"):
            r["work_entity_name"] = "Gudang bersama"
    from fastapi.encoders import jsonable_encoder
    from starlette.responses import JSONResponse
    return JSONResponse(jsonable_encoder(rows), headers=window_headers(window_meta(total, len(rows), sk, lim)))


@router.get("/cycle-count/sessions/{session_id}")
async def get_session(session_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "inventory", "cycle_count")
    session = safe_doc(await db.cycle_count_sessions.find_one({"id": session_id}, {"_id": 0}))
    # G3-A — sesi satu gedung dibuka dari daftar lintas PT: cukup PT penugasan (bukan PT aktif), pagarnya gudang.
    await guard_doc(request, "cycle_count_sessions", session, strict=False, not_found="Session tidak ditemukan")
    from services import stock_count_roll_service as rcs
    ctx = await entity_ctx(request)
    if isi_op.terpisah(session):   # PP-05 — isi ribuan roll tidak dikirim di sini; layarnya memintanya per halaman (`roll-reconcile`)
        rec = await _bersama(session, ctx, None)
        kepala = opt.untuk_pembaca({**session, "roll_count": {**session["roll_count"], "expected": [{"owner_entity_id": p} for p in session["roll_count"].get("pt") or []],
                                                              "scans": []}}, ctx)
        kepala["roll_count"] = {k: v for k, v in kepala["roll_count"].items() if k not in ("expected", "scans")}
        return {**{k: v for k, v in kepala.items() if k != "barang_pt_lain"}, "scan_count": rec["pindaian"],
                **{k: rec[k] for k in ("per_pt", "lanjutan", "tindak_lanjut", "hitung_ulang", "barang_pt_lain") if k in rec}}
    session = opt.untuk_pembaca(session, ctx)   # peran per PT: barang PT lain tidak ikut
    rec = await rcs.reconcile(session) if session.get("roll_count") else None
    return {**session, **await opt.rincian_hasil(session, rec)}


@router.post("/cycle-count/sessions/{session_id}/items")
async def add_item(session_id: str, payload: CycleCountItemCreate, request: Request) -> Dict[str, Any]:
    await require_permission(request, "inventory", "cycle_count")
    session = await _load_session(session_id, request)
    if session["status"] != "open":
        raise HTTPException(status_code=400, detail="Session tidak ditemukan atau tidak open")
    product = safe_doc(await db.products.find_one({"id": payload.product_id}, {"_id": 0}))
    if not product:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    # Owner-aware (KN_15 §9): expected dari segmen (product × warehouse × owner).
    ctx = await entity_ctx(request)
    prefer = payload.owner_entity_id or ("" if getattr(ctx, "view_all", False) else (ctx.active_entity_id or ""))
    allowed = list(ctx.allowed_entity_ids or [])
    _bin = await _resolve_count_bin(session["warehouse_id"], payload.bin_id)
    bin_id = _bin["id"]
    # G3-A — barang yang sama milik beberapa PT di tempat itu: satu perintah menambah satu baris per PT pemilik.
    owners = [] if prefer else [o for o in await scs.owners_in_scope(payload.product_id, session["warehouse_id"], bin_id)
                                if o in allowed]
    if not owners:
        owners = [await resolve_stock_owner(payload.product_id, session["warehouse_id"], prefer, allowed_owners=allowed)]
    # FIX-3a (B2a OPN-05) — opname biasa di area beku pendaftaran awal ditolak (level gudang: sesi apa pun di gudang itu).
    await rfz.assert_count_scope(session["warehouse_id"], [bin_id] if bin_id else None, "menambah item opname")
    # WM-07 — satu count key (produk×pemilik×bin); level gudang & level bin untuk produk sama tidak boleh tumpang tindih
    for it in session.get("items", []):
        if it.get("product_id") == payload.product_id and it.get("owner_entity_id") in owners \
                and (not it.get("bin_id")) != (not bin_id):
            raise HTTPException(status_code=409, detail=(
                "Produk ini sudah dihitung pada level " + ("gudang" if not it.get("bin_id") else "bin")
                + " — jangan campur hitung level gudang dan per-bin (selisih terhitung dobel)."))
    added: List[Dict[str, Any]] = []
    for owner in owners:
        item = {
            "id": new_id("cci"),
            "product_id": payload.product_id,
            "sku": product["sku"],
            "product_name": product["name"],
            "bin_id": bin_id,
            "bin_code": _bin["code"],
            "owner_entity_id": owner,
            "expected_qty": await scs.scope_qty(payload.product_id, session["warehouse_id"], owner, bin_id),
            "expected_scope": "bin" if bin_id else "warehouse",
            "expected_snapshot_at": now_iso(),
            "actual_qty": None,
            "status": "pending",
            "notes": payload.notes,
            "created_at": now_iso(),
        }
        res = await db.cycle_count_sessions.update_one(   # CAS: count key belum ada (balapan dua add)
            {"id": session_id, "status": "open", "items": {"$not": {"$elemMatch": {
                "product_id": payload.product_id, "owner_entity_id": owner, "bin_id": bin_id}}}},
            {"$push": {"items": item}, "$set": {"updated_at": now_iso()}}
        )
        if res.modified_count == 1:   # PT yang barisnya sudah ada dilewati; semuanya sudah ada → 409
            added.append(item)
    if not added:
        raise HTTPException(status_code=409, detail="Item dengan produk/pemilik/bin yang sama sudah ada di sesi ini")
    return {**added[0], "items_added": added}


@router.patch("/cycle-count/sessions/{session_id}/items/{item_id}")
async def update_item(
    session_id: str, item_id: str, payload: CycleCountItemUpdate, request: Request
) -> Dict[str, Any]:
    actor = await require_permission(request, "inventory", "cycle_count")
    session = await _load_session(session_id, request)
    if session["status"] != "open":
        raise HTTPException(status_code=400, detail="Session tidak ditemukan atau tidak open")
    ctx = await entity_ctx(request)
    item = next((i for i in opt.untuk_pembaca(session, ctx).get("items") or [] if i["id"] == item_id), None)
    if not item:   # tidak ada, atau barang PT di luar akses akun ini
        raise HTTPException(status_code=404, detail="Barang ini tidak ada di sesi opname Anda.")
    if opt.status_sesuai(item):
        raise HTTPException(status_code=409, detail=(
            "Stok barang ini sudah disesuaikan oleh opname ini, jadi hitungannya tidak diubah lagi. Bila masih berbeda, "
            "hitung di sesi opname baru."))
    if item.get("recount_no"):   # G7-T2 — hitungan sebelum diminta ulang tidak mengisinya
        opt.tolak_hitungan_lama(item.get("sku") or "Barang ini", dibuat_pada(request), item["expected_snapshot_at"])
    res = await db.cycle_count_sessions.update_one(
        {"id": session_id, "status": "open",
         "items": {"$elemMatch": {"id": item_id, "adjustment.status": {"$exists": False}, "recount_no": item.get("recount_no")}}},
        {"$set": {
            "items.$.actual_qty": scs.valid_qty(payload.actual_qty),
            "items.$.notes": payload.notes,
            "items.$.status": "counted",
            "items.$.counted_at": now_iso(),
            "items.$.counted_by": actor["name"],
            "updated_at": now_iso(),
        }}
    )
    if res.matched_count != 1:
        raise HTTPException(status_code=409, detail="Sesi baru saja berubah — muat ulang")
    session = safe_doc(await db.cycle_count_sessions.find_one({"id": session_id}, {"_id": 0}))
    return opt.untuk_pembaca(session, ctx)


@router.post("/cycle-count/sessions/{session_id}/submit")
async def submit_session(session_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "inventory", "cycle_count")
    session = await _load_session(session_id, request)
    if session["status"] != "open":
        raise HTTPException(status_code=400, detail="Session tidak ditemukan atau tidak open")
    await opt.wajib_semua_pt(session, await entity_ctx(request), aksi="mengirim hasil opname ini")
    opt.tahan_bila_diputus(session)
    rolls = session.get("roll_count")
    if rolls and not rolls.get("scans"):   # G3-A — opname per roll memakai pintu kirim yang sama
        raise HTTPException(status_code=400, detail="Belum ada roll yang dipindai — pindai dulu sebelum dikirim.")
    uncounted = [item for item in session.get("items", []) if item.get("status") != "counted"]
    if uncounted:
        raise HTTPException(status_code=400, detail=f"{len(uncounted)} item belum dihitung")
    discrepancies = []
    for item in session.get("items", []):
        diff = float(item.get("actual_qty", 0) or 0) - float(item.get("expected_qty", 0) or 0)
        if abs(diff) > 0.001:
            discrepancies.append({
                "item_id": item["id"],
                "product_id": item["product_id"],
                "sku": item.get("sku", ""),
                "product_name": item.get("product_name", ""),
                "owner_entity_id": item.get("owner_entity_id", DEFAULT_ENTITY_ID),
                "bin_id": item.get("bin_id") or "",
                "expected_qty": item.get("expected_qty", 0),
                "actual_qty": item.get("actual_qty", 0),
                "difference": round(diff, 4),
            })
    # FIX-3a — CAS status asal (dulu R→W `{id}` saja). FIX-10 — lewat tabel `cycle_count_state` + riwayat status.
    updated = await ccs.transition(session_id, "submit", "submitted", actor_name=actor["name"], unset=["hitung_ulang"],
                                   extra_filter={"saga_lock": {"$exists": False}}, set_fields={
        "discrepancies": discrepancies, "submitted_by": actor["name"],
        "submitted_by_id": actor.get("id", ""),   # KF-T6 — pengaju andal untuk kontrol dua orang
        "submitted_at": now_iso()})
    if not updated:
        raise HTTPException(status_code=409, detail="Sesi baru saja berubah — muat ulang")
    await audit(actor["name"], "cycle_count_submitted", "cycle_count", session_id,
                {"discrepancies_count": len(discrepancies)})
    return safe_doc(updated)


@router.post("/cycle-count/sessions/{session_id}/reopen")
async def reopen_session(session_id: str, request: Request) -> Dict[str, Any]:
    """P18 INV-03 — HITUNG ULANG: sesi submitted/rejected dibuka kembali. Item yang stoknya bergerak
    sejak dihitung mendapat expected (cutoff) baru dan wajib dihitung ulang; item lain tetap.

    G3-A — ditahan selama hasilnya sedang diterapkan. Sesudah penutupan yang terhenti di tengah, barang yang sudah
    disesuaikan tetap apa adanya dan hanya sisanya yang dihitung ulang (`opt.untuk_dihitung_ulang`)."""
    actor = await require_permission(request, "inventory", "approve_count")
    session = await _load_session(session_id, request)
    if session["status"] not in ("submitted", "rejected"):
        raise HTTPException(status_code=400, detail="Hanya sesi yang sudah disubmit/ditolak yang bisa dibuka kembali")
    await opt.wajib_semua_pt(session, await entity_ctx(request), aksi="membuka kembali opname ini")
    opt.tahan_bila_diputus(session)
    items, recount = await opt.untuk_dihitung_ulang(session)
    # `updated_at`: isi yang ditulis dihitung dari bacaan di atas — persetujuan yang berjalan di antaranya tidak tertimpa
    updated = await ccs.transition(session_id, "reopen", "open", actor_name=actor["name"], frm=[session["status"]],
                                   set_fields={"items": items, "discrepancies": [], "reopened_by": actor["name"],
                                               "reopened_at": now_iso()}, unset=["terhenti", "hitung_ulang"],
                                   extra_filter={"saga_lock": {"$exists": False}, "updated_at": session.get("updated_at")},
                                   note=f"hitung ulang: {len(recount)} item" if recount else "")
    if not updated:
        raise HTTPException(status_code=409, detail="Sesi baru saja berubah — muat ulang")
    await audit(actor["name"], "cycle_count_reopened", "cycle_count", session_id, {"recount": recount})
    return {**safe_doc(updated), "recount_items": recount}



@router.post("/cycle-count/sessions/{session_id}/approve")
async def approve_session(session_id: str, payload: CycleCountApprove, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "inventory", "approve_count")
    session = await _load_session(session_id, request)
    if session["status"] != "submitted":
        raise HTTPException(status_code=400, detail="Session belum disubmit")
    if session.get("roll_count"):   # G3-A — opname per roll (kartu persetujuan): koreksinya lewat pintu finalisasi
        kunci, oleh = await _kunci_finalisasi(session_id, RollFinalizePayload(
            reason=payload.reason or "", zero_cost_reason=payload.zero_cost_reason or ""), request, ("submitted",))
        return await _finalisasi_sabar(kunci, lambda: _jalankan_finalisasi(kunci), oleh)
    # KP-T4/KF-T6 — Aturan Persetujuan & pengaju ≠ penyetuju (`kontrol.stok_opname.*`), G3-A: menurut tiap PT pemilik.
    await opt.wajib_semua_pt(session, await entity_ctx(request))
    await opt.periksa_wewenang(session, actor, opt.pt_sesi(session))
    # PK-37 (K-03) — PERIKSA periode buku hari ini untuk tiap PT pemilik baris berselisih, sebelum sesi diklaim.
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(opt.pt_berselisih(session), None, jenis="penyesuaian stok",
                                      sebut_pt=len(opt.pt_sesi(session)) > 1)
    # FIX-3a (B2a OPN-05) — pembekuan bisa mulai sesudah item ditambah: cek ulang sebelum selisih diterapkan.
    for _it in session.get("items", []):
        await rfz.assert_count_scope(session["warehouse_id"], [_it["bin_id"]] if _it.get("bin_id") else None,
                                     "menyetujui opname")
    # T-01 Opsi B (INV-ATOMIC-01) — klaim sesi sebelum selisih diterapkan ke roll:
    # dua persetujuan bersamaan tidak boleh menyesuaikan stok dua kali. G3-A — kuncinya menyimpan niat: persetujuan yang
    # prosesnya mati diteruskan (tombol ini, Kunci Saga, atau penyapu).
    from services import atomic_claim as _saga
    kunci = await _saga.ambil_alih("cycle_count_sessions", session_id, "cycle_count_approve") or await _saga.claim(
        "cycle_count_sessions", session_id, "cycle_count_approve", actor=actor["name"],
        precondition={"status": "submitted", "updated_at": session.get("updated_at")},
        niat={"reason": payload.reason or "", "zero_cost_reason": payload.zero_cost_reason.strip(), "pelaku": _pelaku(actor)})
    return await _jalankan_setujui(safe_doc(kunci))


def _pelaku(actor: Dict[str, Any]) -> Dict[str, Any]:
    return {k: actor.get(k) for k in ("id", "name", "role")}


async def lanjutkan_opname(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G3-A — teruskan persetujuan / finalisasi opname yang prosesnya mati (`niat.PELANJUT_KUNCI`)."""
    from services import niat as _niat
    aksi = doc["saga_lock"]["action"]
    kunci = safe_doc(await _niat.ambil_kunci("cycle_count_sessions", doc, aksi))
    if aksi == "cycle_count_approve":
        return await _jalankan_setujui(kunci)
    # PP-05 — servernya mati selagi diterapkan di latar: yang sudah dijanjikan kabar tetap dikabari
    return await _dengan_kabar(kunci, lambda: _jalankan_finalisasi(kunci), set(kunci["saga_lock"]["niat"].get("kabari") or []))


@hak_roll.fakta_sekali()   # G5-B — banyak roll, janjinya dihitung ulang sekali
async def _jalankan_setujui(session: Dict[str, Any]) -> Dict[str, Any]:
    """Semua langkah sesudah kunci `cycle_count_approve`; aman diulang (isi permintaannya dari niat di kunci itu)."""
    from services import atomic_claim as _saga
    session_id, token, niat = session["id"], session["saga_lock"]["token"], session["saga_lock"]["niat"]
    actor, alasan, biaya_nol = niat["pelaku"], niat["reason"], niat["zero_cost_reason"]
    items = {i["id"]: i for i in session.get("items", [])}   # dibaca SESUDAH kunci: hasil percobaan sebelumnya ikut
    status_baris = {k: opt.status_sesuai(i) for k, i in items.items()}
    try:
        # KN-B11/WM-07 — expected dibekukan per scope hitung (bin); stok bergerak sejak dihitung → 409.
        drifted = []
        for item in items.values():
            if status_baris[item["id"]]:
                continue  # baris sudah atau sedang diterapkan percobaan sebelumnya: stoknya memang sudah berubah
            live = await scs.scope_qty(item["product_id"], session["warehouse_id"],
                                       item.get("owner_entity_id") or DEFAULT_ENTITY_ID, item.get("bin_id") or "")
            if abs(live - float(item.get("expected_qty", 0) or 0)) > 0.001:
                rak = f" di rak {item.get('bin_code') or 'tanpa kode'}" if item.get("bin_id") else ""
                drifted.append(f"{item.get('sku') or item.get('product_name') or 'barang'}{rak} "
                               f"({float(item.get('expected_qty') or 0):g}→{live:g})")
        if drifted:
            raise HTTPException(status_code=409, detail=(
                "Stok bergerak sejak dihitung: " + ", ".join(drifted[:5])
                + ". Buka opnamenya, tekan Hitung ulang, hitung lagi barang itu, lalu kirim dan setujui."))
        lines = [(items[d["item_id"]], float(d["difference"])) for d in session.get("discrepancies", [])
                 if abs(float(d["difference"])) >= 0.001 and d["item_id"] in items
                 and status_baris[d["item_id"]] not in opt.SELESAI]
        await scs.feasibility(session, [x for x in lines if not status_baris[x[0]["id"]]], biaya_nol)
    except HTTPException as e:
        if opt.sudah_mulai(session):
            await opt.catat_terhenti(session_id, opt.sebab_ditolak(e), actor["name"])
        await _saga.release("cycle_count_sessions", session_id, token)
        raise
    try:
        for item, diff in lines:
            # WM-08/FN-14 — per baris: CAS roll, jurnal selisih, requested/applied tersimpan durable per baris
            adj = await scs.apply_line(session, item, diff, actor["name"], biaya_nol)
            await db.cycle_count_sessions.update_one({"id": session_id, "items.id": item["id"]},
                                                     {"$set": {"items.$.adjustment": adj}})
    except Exception as e:  # noqa: BLE001 — G3-A: tiap baris aman diulang → kunci dilepas, percobaan berikutnya melanjutkan
        raise await opt.terhenti(session_id, token, e, actor["name"]) from e
    done = await db.cycle_count_sessions.find_one({"id": session_id}, {"_id": 0, "items": 1})
    unresolved = [{"item_id": i["id"], "sku": i.get("sku"), "unresolved": i["adjustment"]["unresolved"],
                   **({"sebab": i["adjustment"]["sebab"]} if i["adjustment"].get("sebab") else {})}
                  for i in done.get("items", []) if (i.get("adjustment") or {}).get("status") == "exception"]
    # WM-08 — selisih yang tak terterapkan = exception, bukan "approved" palsu. FIX-10 — tulisan akhir klaim: CAS
    # `submitted` + kunci masih dipegang, jejak riwayat status, kunci dicabut.
    updated = await ccs.transition(
        session_id, "approve", "approved_with_exceptions" if unresolved else "approved", actor_name=actor["name"],
        claimed=True, note=alasan, unset=["terhenti"],
        set_fields={"exceptions": unresolved, "zero_cost_reason": biaya_nol,
                    "approved_by": actor["name"], "approved_at": now_iso(), "approval_reason": alasan})
    if not updated:
        await _saga.mark_failed("cycle_count_sessions", session_id, "status berubah di luar klaim (approve)")
        raise HTTPException(status_code=409, detail="Sesi berubah bersamaan — muat ulang (kunci saga terlihat di Kunci Saga).")
    await audit(actor["name"], "cycle_count_approved", "cycle_count", session_id,
                {"reason": alasan, "exceptions": unresolved})
    updated = safe_doc(updated)
    return {**updated, "per_pt": opt.ringkas(updated)}


@router.post("/cycle-count/sessions/{session_id}/reject")
async def reject_session(session_id: str, payload: CycleCountReject, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "inventory", "approve_count")
    session = await _load_session(session_id, request)
    if session["status"] != "submitted":
        raise HTTPException(status_code=400, detail="Session belum disubmit")
    await opt.wajib_semua_pt(session, await entity_ctx(request))
    await opt.periksa_wewenang(session, actor, opt.pt_sesi(session), action="reject", dua_orang=False)   # KP-T4
    opt.tahan_bila_diputus(session)
    if opt.sudah_mulai(session):
        raise HTTPException(status_code=409, detail=(
            "Sebagian stok sudah disesuaikan oleh opname ini, jadi tidak bisa ditolak. Tekan Setujui untuk menuntaskan sisanya, "
            "atau buka opnamenya dan tekan Hitung ulang bila barang yang belum disesuaikan perlu dihitung lagi."))
    # W2-007 — reject berkompetisi pada transisi yang sama dgn approve: submitted & tanpa saga_lock.
    updated = await ccs.transition(session_id, "reject", "rejected", actor_name=actor["name"], note=payload.reason,
                                   extra_filter={"saga_lock": {"$exists": False}, "items.adjustment.status": {"$exists": False}},
                                   set_fields={"rejected_by": actor["name"], "rejected_at": now_iso(),
                                               "rejection_reason": payload.reason})
    if not updated:
        raise HTTPException(status_code=409, detail="Sesi baru saja diputuskan/sedang disetujui proses lain — muat ulang.")
    await audit(actor["name"], "cycle_count_rejected", "cycle_count", session_id, {"reason": payload.reason})
    return safe_doc(updated)


# ═══ L10 LN-101 — opname per roll (snapshot scope node → scan → rekonsiliasi → finalisasi) ═══
class RollScopePayload(KNIn):
    node_id: str = ""


class RollScanPayload(KNIn):
    code: str
    bin_id: str
    measured_qty: Any = None
    tag: str = "ok"
    note: str = ""


class FoundRollSpec(KNIn):
    scan_id: str
    product_id: str
    owner_entity_id: str
    qty: Any = None


class RollTemuanPayload(KNIn):
    product_id: str = ""
    owner_entity_id: str = ""
    qty: Any = None
    bukan_roll: bool = False
    alasan: str = ""


class RollFinalizePayload(KNIn):
    reason: str
    new_rolls: List[FoundRollSpec] = []
    zero_cost_reason: str = ""


class MissingRecountPayload(KNIn):
    roll_id: str
    note: str = ""


def _owners(ctx) -> Any:
    """PT yang rollnya ikut dipotret dan dikenali saat memindai. `None` (semua PT) hanya untuk akun yang memang bekerja per
    gudang; "semua PT" di layar akun lain berarti semua PT PENUGASANNYA."""
    return None if ctx.gudang_semua_pt else list(ctx.allowed_entity_ids or [])


def _terbuka(session_id: str) -> Dict[str, Any]:
    """Syarat tulis hitungan: sesinya masih terbuka dan hasilnya tidak sedang diterapkan."""
    return {"id": session_id, "status": "open", "saga_lock": {"$exists": False}}


@router.post("/cycle-count/sessions/{session_id}/roll-scope")
async def set_roll_scope(session_id: str, payload: RollScopePayload, request: Request) -> Dict[str, Any]:
    from services import stock_count_roll_service as rcs
    actor = await require_permission(request, "inventory", "cycle_count")
    session = await _load_session(session_id, request, isi=False)
    if session["status"] != "open":
        raise HTTPException(status_code=400, detail="Sesi tidak open")
    if (session.get("roll_count") or {}).get("scans") or (session.get("roll_count") or {}).get("terpakai"):
        raise HTTPException(status_code=409, detail="Snapshot sudah dipakai untuk scan — buat sesi baru untuk scope lain.")
    rc = await rcs.make_snapshot(session, payload.node_id.strip(), _owners(await entity_ctx(request)))
    # FIX-3a (B2a OPN-05) — opname per roll di area beku pendaftaran awal ditolak.
    await rfz.assert_count_scope(session["warehouse_id"], rc["bin_ids"] if payload.node_id.strip() else None,
                                 "memulai opname per roll")
    if not await isi_op.simpan_potret(session, rc, _terbuka(session_id)):
        raise HTTPException(status_code=409, detail="Sesi baru saja berubah — muat ulang")
    await audit(actor["name"], "cycle_count_roll_snapshot", "cycle_count", session_id,
                {"node_id": rc["node_id"], "expected": len(rc["expected"])})
    return opt.untuk_layar(await rcs.reconcile({**session, "roll_count": rc}))


@router.post("/cycle-count/sessions/{session_id}/roll-scans")
async def add_roll_scan(session_id: str, payload: RollScanPayload, request: Request) -> Dict[str, Any]:
    dibuat = dibuat_pada(request)   # G7-T2 — sebelum rollnya dibaca; pindaian bisa lama tersimpan di HP
    actor = await require_permission(request, "inventory", "cycle_count")
    for _ in range(3):   # PP-05 — ada yang berubah di antara baca dan tulis: dinilai lagi dari keadaan terbaru
        jawab = await _simpan_pindai(session_id, payload, request, actor, dibuat)
        if jawab:
            return jawab
    raise HTTPException(status_code=409, detail="Opname ini baru saja berubah, jadi pindaian ini belum tersimpan. Pindai lagi.")


async def _simpan_pindai(session_id: str, payload: RollScanPayload, request: Request, actor: Dict[str, Any], dibuat: Any) -> Optional[Dict[str, Any]]:
    """Nilai dan simpan satu pindaian → jawabannya, atau None bila TIDAK tersimpan karena sesinya, cakupannya, atau hitungan roll itu berubah
    sejak dibaca. `duplicate` hanya dijawab bila rollnya memang sudah tercatat di opname ini."""
    from services import stock_count_roll_service as rcs
    session = await _load_session(session_id, request, isi=False)
    rc = session.get("roll_count")
    if session["status"] != "open" or not rc:
        raise HTTPException(status_code=400, detail="Pilih scope & snapshot opname per roll dulu (sesi harus open)")
    opt.tahan_bila_diputus(session)
    if payload.tag not in rcs.TAGS:
        raise HTTPException(status_code=400, detail="Kondisi tag harus ok / damaged / unreadable")
    if payload.bin_id not in rc["bin_ids"]:
        raise HTTPException(status_code=400, detail="Bin yang discan di luar scope opname ini")
    measured = None if payload.measured_qty in (None, "") else scs.valid_qty(payload.measured_qty)
    roll = await rcs.find_roll(payload.code)
    allowed = _owners(await entity_ctx(request))
    if roll and allowed is not None and roll.get("owner_entity_id") not in allowed:
        roll = {"id": roll["id"]}   # roll entitas lain = roll asing; detailnya tidak dibuka
    rid = (roll or {}).get("id", "")
    session = await isi_op.muat_roll(session, rid, payload.code.strip())   # sesi besar: hanya tentang roll ini
    rc = session["roll_count"]
    prev = next((s for s in rc["scans"] if (rid and s.get("roll_id") == rid)
                 or (not rid and not s.get("roll_id") and s.get("code") == payload.code.strip())), None)
    if prev and allowed is not None and prev.get("owner_entity_id") and prev["owner_entity_id"] not in allowed:
        return {"duplicate": True, "message": "Roll ini sudah discan — scan ganda tidak menambah stok."}   # rinciannya milik PT lain
    diminta = opt.diminta_ulang(session, prev) if prev else ""
    diganti = diminta and opt.status_sesuai(prev) != "recount"   # dibuka kembali seluruhnya: hitungan lamanya masih berlaku
    if prev and (not diminta or (diganti and dibuat and dibuat < diminta)):
        await db.cycle_count_sessions.update_one({"id": session_id}, {"$inc": {"roll_count.duplicates": 1}})
        return {"duplicate": True, "scan": prev, "message": "Roll ini sudah discan — scan ganda tidak menambah stok."}
    scan = {"id": prev["id"] if prev else new_id("ccs"), "code": payload.code.strip(), "roll_id": rid,
            "roll_no": (roll or {}).get("roll_no", ""), "product_id": (roll or {}).get("product_id", ""),
            "owner_entity_id": (roll or {}).get("owner_entity_id", ""), "bin_id": payload.bin_id,
            "measured_qty": measured, "tag": payload.tag, "note": payload.note,
            "live_qty": float((roll or {}).get("length_remaining") or 0), "live_bin_id": (roll or {}).get("bin_id"),
            "live_warehouse_id": (roll or {}).get("warehouse_id"), "live_status": (roll or {}).get("status"),
            "unit": (roll or {}).get("unit", ""), "at": now_iso(), "by": actor["name"], "by_id": actor.get("id", ""),
            **({"dibuat_at": dibuat} if dibuat else {})}
    if prev:   # diminta dihitung ulang — ganti, bukan tambah
        opt.tolak_hitungan_lama(scan["roll_no"] or scan["code"], dibuat, diminta)
        if diganti:
            opt.pastikan_diukur(prev, scan)
        await opt.tolak_bila_roll_berubah(scan, rcs.classify_scan(rc, scan, session["warehouse_id"]), dibuat)
        tersimpan = await isi_op.ubah_pindai(session, prev, _terbuka(session_id), ganti=scan, tanpa_operasi=f"scan_{rid}",
                                             syarat={"at": prev.get("at"), "adjustment.at": (prev.get("adjustment") or {}).get("at")})
        if tersimpan:
            await audit(actor["name"], "cycle_count_roll_dihitung_lagi", "cycle_count", session_id, {
                "roll_id": rid, "semula": {k: prev.get(k) for k in ("bin_id", "measured_qty", "by", "at")}, "menjadi": {k: scan[k] for k in ("bin_id", "measured_qty")}})
    else:      # CAS: roll/kode belum ada (dua scan bersamaan → satu baris)
        await opt.tolak_bila_roll_berubah(scan, rcs.classify_scan(rc, scan, session["warehouse_id"]), dibuat)
        tersimpan = await isi_op.tambah_pindai(session, scan, _terbuka(session_id))
    if not tersimpan:
        return None
    return {"duplicate": False, "scan": {**scan, "kinds": rcs.classify_scan(rc, scan, session["warehouse_id"])}, **await isi_op.jumlah(session)}


@router.get("/cycle-count/sessions/{session_id}/roll-reconcile")
async def roll_reconcile(session_id: str, request: Request, keadaan: str = "", kelompok: str = "") -> Dict[str, Any]:
    """Hasil hitung per roll. Angkanya atas semua roll; barisnya sekaligus bila sedikit, selain itu `?page=&page_size=&q=&keadaan=&kelompok=`."""
    from pagination import get_page_params, is_paged
    await require_permission(request, "inventory", "cycle_count")
    page, page_size, q, _sort = get_page_params(request)
    halaman = {"page": page, "page_size": page_size, "q": q, "keadaan": keadaan, "kelompok": kelompok} if is_paged(request) else None
    ctx = await entity_ctx(request)
    session = await _load_session(session_id, request, isi=False)
    if isi_op.terpisah(session):
        return await _bersama(session, ctx, halaman)
    return await _rekonsiliasi(opt.untuk_pembaca(session, ctx), halaman)


#: Hasil hitung sesi besar dipakai bersama layar-layar yang membukanya pada saat yang sama: {(sesi, keadaannya, PT pembacanya): (waktu, tugasnya)}.
#: Yang sangat besar (lebih dari `SANGAT_BESAR` roll) dipakai lagi sampai `UMUR_HASIL` detik, jadi pindaian baru terlihat paling lambat selama itu.
_HASIL: Dict[Any, Any] = {}
UMUR_HASIL, SANGAT_BESAR = 5.0, 5000


async def _bersama(session: Dict[str, Any], ctx: Any, halaman: Any) -> Dict[str, Any]:
    """PP-05 (PG-913) — lima orang memindai gudang yang sama tidak menyusun 20.000 roll lima kali. Sesudah isinya diubah selain dengan
    memindai (`_lupakan`), hasilnya langsung disusun lagi."""
    import asyncio
    import time
    kunci, kini = (session["id"], session.get("status"), tuple(sorted(ctx.allowed_entity_ids or []))), time.monotonic()
    umur = UMUR_HASIL if int(session["roll_count"].get("n_harap") or 0) > SANGAT_BESAR else 0.0
    ada = _HASIL.get(kunci)
    if not ada or (ada[1].done() and kini - ada[0] > umur):
        async def susun() -> Any:
            lengkap = opt.untuk_pembaca(await isi_op.muat(session), ctx)
            rec = {**await _rekonsiliasi(lengkap, None, utuh=True), "pindaian": len(lengkap["roll_count"]["scans"])}
            if lengkap.get("barang_pt_lain"):
                rec["barang_pt_lain"] = lengkap["barang_pt_lain"]
            return rec, await asyncio.to_thread(opt.untuk_layar, rec)
        ada = _HASIL[kunci] = (kini, asyncio.ensure_future(susun()))
        asyncio.get_running_loop().call_later(UMUR_HASIL * 2, lambda: _HASIL.pop(kunci, None) if _HASIL.get(kunci) is ada and ada[1].done() else None)
    try:
        rec, layar = await asyncio.shield(ada[1])
    except Exception:
        _HASIL.pop(kunci, None)
        raise
    return layar if halaman is None else await asyncio.to_thread(opt.untuk_layar, rec, halaman)


def _lupakan(session_id: str) -> None:
    for k in [k for k in _HASIL if k[0] == session_id]:
        _HASIL.pop(k, None)


async def _rekonsiliasi(session: Dict[str, Any], halaman: Any = None, *, utuh: bool = False) -> Dict[str, Any]:
    from services import stock_count_roll_service as rcs
    session = await isi_op.muat(session)
    rec = await rcs.reconcile(session)
    if not rec.get("enabled"):
        return rec
    rec = {**rec, **await opt.rincian_hasil(session, rec)}
    return rec if utuh else opt.untuk_layar(rec, halaman)


@router.post("/cycle-count/sessions/{session_id}/roll-scans/{scan_id}/temuan")
async def isi_roll_temuan(session_id: str, scan_id: str, payload: RollTemuanPayload, request: Request) -> Dict[str, Any]:
    """G3-A — lengkapi kode yang tidak dikenal: produk, PT pemilik, dan panjangnya, atau tutup sebagai salah pindai. Yang sudah
    lengkap menjadi roll baru saat opname disetujui, dari layar mana pun disetujuinya. Selama sesi terbuka diisi penghitungnya;
    sesudah dikirim hanya pemegang wewenang memutus."""
    actor = await require_permission(request, "inventory", "cycle_count")
    session, ctx = await _load_session(session_id, request), await entity_ctx(request)
    if session["status"] not in ("open", "submitted") or not session.get("roll_count"):
        raise HTTPException(status_code=400, detail="Opname ini sudah diputus, jadi isinya tidak diubah lagi.")
    if session["status"] == "submitted":
        await require_permission(request, "inventory", "approve_count")
    opt.tahan_bila_diputus(session)
    scan = next((s for s in opt.untuk_pembaca(session, ctx)["roll_count"]["scans"] if s["id"] == scan_id and not s.get("roll_id")), None)
    if not scan:
        raise HTTPException(status_code=404, detail="Kode ini tidak ada di daftar kode yang belum dikenal.")
    if opt.status_sesuai(scan):
        raise HTTPException(status_code=409, detail="Rollnya sudah dibuat dari kode ini, jadi isiannya tidak diubah lagi.")
    isi: Dict[str, Any] = {"by": actor["name"], "by_id": actor.get("id", ""), "at": now_iso()}
    if payload.bukan_roll:
        panjang = opt.diukur(scan, None if payload.qty in (None, "") else scs.valid_qty(payload.qty))   # panjang yang sempat dihitung ikut tercatat, supaya penyetuju melihatnya
        isi.update({"bukan_roll": True, "alasan": opt.periksa_alasan_tutup(payload.alasan, panjang), **({"diukur": panjang} if panjang else {})})
    else:
        isi.update(await _isian_temuan(session, scan, payload, ctx))
    if not await isi_op.ubah_pindai(session, scan, {**_terbuka(session_id), "status": session["status"]}, kolom={"temuan": isi},
                                    syarat={"roll_id": "", "adjustment": {"$exists": False}}):
        raise HTTPException(status_code=409, detail="Sesi baru saja berubah — muat ulang")
    _lupakan(session_id)
    await audit(actor["name"], "cycle_count_roll_temuan", "cycle_count", session_id, {"code": scan["code"], **isi})
    return await _rekonsiliasi(opt.untuk_pembaca(await _terbaru(session_id), ctx))


async def _terbaru(session_id: str) -> Dict[str, Any]:
    return await isi_op.muat(await db.cycle_count_sessions.find_one({"id": session_id}, {"_id": 0}))


async def _isian_temuan(session: Dict[str, Any], scan: Dict[str, Any], payload: RollTemuanPayload, ctx: Any) -> Dict[str, Any]:
    """Isian roll temuan yang sudah diperiksa: produknya ada, PT-nya boleh dikerjakan akun ini dan dilayani gudangnya, panjang > 0."""
    if not payload.product_id or not payload.owner_entity_id:
        raise HTTPException(status_code=400, detail="Isi dulu produk dan PT pemilik rollnya.")
    prod = await db.products.find_one({"id": payload.product_id}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1, "unit": 1})
    if not prod:
        raise HTTPException(status_code=400, detail="Produk tidak ditemukan.")
    if payload.owner_entity_id not in ctx.allowed_entity_ids:
        raise HTTPException(status_code=403, detail="Anda tidak ditugaskan di PT pemilik roll itu.")
    await whscope.assert_melayani(session["warehouse_id"], [payload.owner_entity_id], action="mencatat roll temuannya di sini")
    qty = payload.qty if payload.qty not in (None, "") else scan.get("measured_qty")
    if qty in (None, "") or scs.valid_qty(qty) <= 0:
        raise HTTPException(status_code=400, detail="Isi panjang rollnya, lebih dari 0.")
    return {"product_id": prod["id"], "sku": prod.get("sku", ""), "product_name": prod.get("name", ""),
            "unit": prod.get("base_unit") or prod.get("unit") or "", "owner_entity_id": payload.owner_entity_id, "qty": scs.valid_qty(qty)}


@router.post("/cycle-count/sessions/{session_id}/roll-missing-recount")
async def roll_missing_recount(session_id: str, payload: MissingRecountPayload, request: Request) -> Dict[str, Any]:
    """OPS-01 — hitung ulang roll hilang: dicari lagi & tetap tidak ada. Bila ketemu, scan saja (bukan endpoint ini)."""
    from services import stock_count_roll_service as rcs
    actor = await require_permission(request, "inventory", "cycle_count")
    session = await _load_session(session_id, request)
    if session["status"] != "open" or not session.get("roll_count"):
        raise HTTPException(status_code=400, detail="Sesi opname per roll tidak open")
    opt.tahan_bila_diputus(session)
    ctx = await entity_ctx(request)
    rec = await rcs.reconcile(opt.untuk_pembaca(session, ctx))
    if payload.roll_id not in {m["roll_id"] for m in rec["missing"]}:
        raise HTTPException(status_code=400, detail="Roll ini tidak berstatus hilang pada sesi ini")
    entry = {"by": actor["name"], "by_id": actor.get("id", ""), "at": now_iso(), "note": payload.note.strip()}
    if not await isi_op.catat_dicari(session, payload.roll_id, entry, _terbuka(session_id)):
        raise HTTPException(status_code=409, detail="Sesi baru saja berubah — muat ulang")
    _lupakan(session_id)
    await audit(actor["name"], "cycle_count_missing_recount", "cycle_count", session_id, {"roll_id": payload.roll_id})
    return opt.untuk_layar(await rcs.reconcile(opt.untuk_pembaca(await _terbaru(session_id), ctx)))


@router.post("/cycle-count/sessions/{session_id}/roll-finalize")
async def roll_finalize(session_id: str, payload: RollFinalizePayload, request: Request) -> Dict[str, Any]:
    """Wewenang ACC (inventory.approve_count) + G3-A: Aturan Persetujuan & kontrol dua orang yang sama dengan `approve`,
    dinilai menurut tiap PT pemilik roll; sesi boleh sudah dikirim (`submitted`). SOP OPS-01: salah alamat/asing → pindah alamat, qty beda → koreksi,
    hilang yang sudah dihitung ulang → dihapus, kode tak dikenal + spesifikasi → roll baru. Idempoten per baris."""
    kunci, oleh = await _kunci_finalisasi(session_id, payload, request, ("open", "submitted"))
    return await _finalisasi_sabar(kunci, lambda: _jalankan_finalisasi(kunci), oleh)


async def _kunci_finalisasi(session_id: str, payload: RollFinalizePayload, request: Request, status: tuple) -> tuple:
    """Semua pemeriksaan finalisasi, lalu sesinya dikunci bersama niatnya → (sesi terkunci, id penekan tombolnya). `status` = keadaan sesi yang boleh diputus pemanggil.
    G7-T2 — kartu Setujui hanya memutus hitungan yang sudah dikirim: yang baru saja dibuka kembali untuk dihitung ulang tidak
    ikut diterapkan."""
    from services import stock_count_roll_service as rcs
    from services import atomic_claim as _saga
    actor = await require_permission(request, "inventory", "approve_count")
    session = await _load_session(session_id, request)
    if session["status"] == "open" and "open" not in status:
        raise HTTPException(status_code=409, detail="Opname ini baru saja dibuka kembali untuk dihitung ulang. Muat ulang.")
    if session["status"] not in status or not session.get("roll_count"):
        raise HTTPException(status_code=400, detail="Sesi opname per roll ini sudah diputus")
    _rc0 = session.get("roll_count") or {}
    await rfz.assert_count_scope(session["warehouse_id"], _rc0.get("bin_ids") if _rc0.get("node_id") else None,
                                 "menyetujui opname per roll")
    rec = await rcs.reconcile(session)
    todo, lost, _, found = _rencana_roll(rec, payload.new_rolls)
    if {x.scan_id for x in payload.new_rolls} - {ln["id"] for ln in rec["lines"] if "unknown" in ln["kinds"]}:
        raise HTTPException(status_code=400, detail="Spesifikasi roll baru hanya untuk baris kode tak dikenal di sesi ini")
    owners = {ln["owner_entity_id"] for ln in todo if ln.get("owner_entity_id")} | {m["owner_entity_id"] for m in lost} \
        | {sp.owner_entity_id for _, sp in found}
    await opt.wajib_semua_pt(session, await entity_ctx(request), owners)
    await opt.periksa_wewenang(session, actor, {*opt.pt_sesi(session), *owners})
    kirim = {x.scan_id for x in payload.new_rolls}   # yang rollnya sudah dibuat percobaan sebelumnya tidak ikut lagi
    baru = [sp.owner_entity_id for ln, sp in found if ln["id"] in kirim or not opt.status_sesuai(ln)]
    if baru:   # G3-A — roll temuan masuk stok gudang ini: gudangnya harus melayani PT pemiliknya
        await whscope.assert_melayani(session["warehouse_id"], baru, action="mencatat roll temuannya di sini")
    for ln, sp in found:
        if not await db.products.find_one({"id": sp.product_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=400, detail=f"Produk untuk kode {ln['code']} tidak ditemukan")
        q = sp.qty if sp.qty not in (None, "") else ln.get("measured_qty")
        if q in (None, "") or scs.valid_qty(q) <= 0:
            raise HTTPException(status_code=400, detail=f"Qty fisik untuk kode {ln['code']} wajib > 0")
        cost, _ = await scs.surplus_unit_cost(sp.product_id, session["warehouse_id"], sp.owner_entity_id)
        if cost <= 0 and not payload.zero_cost_reason.strip():
            raise HTTPException(status_code=400, detail={"code": "alasan_biaya_nol", "message": (   # layar mengenali tandanya
                f"Kode {ln['code']}: produk tanpa biaya acuan — isi alasan biaya nol")})
    # FIX-3a — K-14 dihitung huruf; dicek SESUDAH izin & cakupan PT (403 lebih dulu), SEBELUM ada penulisan.
    require_reason(payload.reason, label="Alasan finalisasi")
    # PK-37 (K-03) — PERIKSA periode buku hari ini untuk tiap PT pemilik yang tersentuh, sebelum sesi diklaim.
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(sorted(owners), None, jenis="penyesuaian stok",
                                      sebut_pt=len(opt.pt_sesi(session)) > 1)
    # G3-A — kuncinya menyimpan niat (diteruskan bila prosesnya mati); `updated_at`: pindaian yang masuk sesudah bacaan di
    # atas belum ikut diperiksa, jadi permintaannya diulang dari layar yang baru.
    kunci = await _saga.ambil_alih("cycle_count_sessions", session_id, "cycle_count_roll_finalize") or await _saga.claim(
        "cycle_count_sessions", session_id, "cycle_count_roll_finalize", actor=actor["name"],
        precondition={"status": session["status"], "updated_at": session.get("updated_at"), **await isi_op.syarat_kunci(session)},
        niat={"reason": payload.reason.strip(), "zero_cost_reason": payload.zero_cost_reason.strip(),
              "new_rolls": [x.model_dump() for x in payload.new_rolls], "pelaku": _pelaku(actor)})
    return safe_doc(kunci), str(actor.get("id") or "")


def _rencana_roll(rec: Dict[str, Any], new_rolls: List[FoundRollSpec]) -> tuple:
    """Yang belum diterapkan dari hasil pindai: (baris dikoreksi, roll hilang yang dihapus, kode tak dikenal, pasangan kode
    tak dikenal + spesifikasi roll barunya). Spesifikasinya dari isian di baris pindainya (`isi_roll_temuan`), ditimpa `new_rolls`;
    yang ditutup sebagai salah pindai tidak ikut. Roll baru yang pembuatannya terhenti di tengah ikut dilanjutkan walau
    spesifikasinya tidak dikirim lagi; yang rollnya sudah jadi dilewati walau spesifikasinya masih dikirim."""
    from services import stock_count_roll_service as rcs
    belum = lambda x: opt.status_sesuai(x) != "applied"  # noqa: E731
    todo = [ln for ln in rec["lines"] if rcs.APPLY_KINDS & set(ln["kinds"]) and belum(ln)]
    lost = [m for m in rec["missing"] if m.get("recount") and belum(m)]
    dikirim = {x.scan_id for x in new_rolls}
    unknown = [ln for ln in rec["lines"] if "unknown" in ln["kinds"] and belum(ln)
               and (ln["id"] in dikirim or not opt.temuan(ln).get("bukan_roll"))]
    specs = {ln["id"]: FoundRollSpec(scan_id=ln["id"], product_id=t["product_id"], owner_entity_id=t["owner_entity_id"], qty=t.get("qty"))
             for ln in unknown if (t := opt.temuan(ln)).get("owner_entity_id")}
    specs.update({x.scan_id: x for x in new_rolls})
    return todo, lost, unknown, [(ln, specs[ln["id"]]) for ln in unknown if ln["id"] in specs]


#: Layar menunggu paling lama selama ini (detik); penerapan yang lebih lama diteruskan di belakang layar.
SABAR_FINALISASI = 25.0
_BERJALAN: set = set()   # rujukan kuat: tugas tanpa rujukan bisa dibuang pengumpul sampah di tengah jalan


async def _finalisasi_sabar(kunci: Dict[str, Any], jalankan: Any, oleh: str = "") -> Dict[str, Any]:
    """PP-05 (PG-913) — ribuan roll yang selisih butuh beberapa menit; layarnya dulu putus sebelum selesai dan orangnya mengira gagal. Kini
    dijawab "masih disesuaikan" dan diteruskan. Sesinya tetap terkunci selama itu. Hasilnya, apa pun itu, dikabarkan ke `oleh` lewat lonceng
    (`_dengan_kabar`); janji kabarnya ikut disimpan di niat kuncinya, jadi tetap ditepati pelanjut bila servernya mati (`lanjutkan_opname`)."""
    import asyncio
    from services import pegangan
    penerima = set(kunci["saga_lock"]["niat"].get("kabari") or [])

    async def kerja() -> Dict[str, Any]:
        with pegangan.lingkup():   # kuncinya diperpanjang selama tugas ini hidup, bukan selama permintaannya
            pegangan.pegang_kunci("cycle_count_sessions", kunci)
            return await _dengan_kabar(kunci, jalankan, penerima)
    pegangan.lepas("cycle_count_sessions", kunci["id"])
    tugas = asyncio.ensure_future(kerja())
    _BERJALAN.add(tugas)
    tugas.add_done_callback(_BERJALAN.discard)
    selesai, _ = await asyncio.wait({tugas}, timeout=SABAR_FINALISASI)
    if selesai:
        return tugas.result()
    penerima.add(oleh or str(kunci["saga_lock"]["niat"]["pelaku"].get("id") or ""))   # sebelum `await` berikutnya: tugasnya belum sempat selesai
    tugas.add_done_callback(lambda t: t.cancelled() or t.exception())   # sudah dicatat dan dikabarkan `_dengan_kabar`
    await db.cycle_count_sessions.update_one({"id": kunci["id"], "saga_lock.token": kunci["saga_lock"]["token"]},
                                             {"$set": {"saga_lock.niat.kabari": sorted(penerima - {""})}})
    return {"status": "diproses", "recount": [], "message": (
        "Rollnya banyak, jadi stoknya masih disesuaikan di belakang layar. Layar ini boleh ditutup. Hasilnya dikabarkan lewat lonceng: sudah "
        "selesai, ada roll yang harus dihitung lagi, atau ada yang gagal.")}


async def _dengan_kabar(kunci: Dict[str, Any], jalankan: Any, penerima: set) -> Dict[str, Any]:
    """Jalankan penerapannya. Bila sudah ada yang menunggu kabarnya (`penerima`, dilihat SESUDAH selesai), hasilnya dikabarkan: selesai, ada
    yang harus dihitung lagi, atau gagal. Setiap galat tertulis di catatan server."""
    from services.notification_service import notify_opname_gudang
    sid, hasil, galat = kunci["id"], None, None
    try:
        hasil = await jalankan()
    except Exception as exc:  # noqa: BLE001 — diteruskan ke pemanggil sesudah dicatat dan dikabarkan
        galat = exc
        logger.error("[opname] penerapan %s gagal: %s", sid, exc, exc_info=exc)
    if penerima:
        try:
            sesi = await db.cycle_count_sessions.find_one({"id": sid}, {"_id": 0, "roll_count": 0, "items": 0}) or {}
            await notify_opname_gudang(sesi, penerima, hitung_lagi=(hasil or {}).get("recount") or [], pesan=(hasil or {}).get("message") or "",
                                       gagal=galat is not None)
        except Exception:  # noqa: BLE001 — stoknya sudah benar; kabar yang tidak terkirim hanya dicatat
            logger.exception("[opname] kabar hasil %s tidak terkirim", sid)
    if galat:
        raise galat
    return hasil


@hak_roll.fakta_sekali()   # G5-B — banyak roll, janjinya dihitung ulang sekali
async def _jalankan_finalisasi(session: Dict[str, Any]) -> Dict[str, Any]:
    """Semua langkah sesudah kunci `cycle_count_roll_finalize`; aman diulang (isi permintaannya dari niat di kunci itu)."""
    from services import atomic_claim as _saga
    from services import stock_count_roll_service as rcs
    session_id, token, niat = session["id"], session["saga_lock"]["token"], session["saga_lock"]["niat"]
    actor, alasan, biaya_nol = niat["pelaku"], niat["reason"], niat["zero_cost_reason"]
    recount, blocked, held, gagal = [], 0, 0, set()
    try:
        session = await isi_op.muat(session)   # sesudah kunci: semua pindaian yang sempat diterima ikut
        rec = await rcs.reconcile(session)
        todo, lost, unknown, found = _rencana_roll(rec, [FoundRollSpec(**x) for x in niat["new_rolls"]])
        for ln in todo:
            adj = await rcs.apply_scan(session, ln, ln["kinds"], actor["name"])
            await isi_op.sesuaikan_pindai(session, ln, adj)
            if adj["status"] == "recount":
                recount.append({"roll_no": ln.get("roll_no") or ln["code"], "owner_entity_id": ln.get("owner_entity_id") or ""})
            blocked += adj["status"] == "exception"
        for m in lost:
            adj = await rcs.write_off_missing(session, m, actor["name"])
            if adj["status"] == "applied":
                await isi_op.sesuaikan_hilang(session, m["roll_id"], adj)
            elif adj["status"] == "exception":
                held += 1
            else:
                recount.append({"roll_no": m.get("roll_no") or m["roll_id"], "owner_entity_id": m.get("owner_entity_id") or ""})
        for ln, sp in found:
            adj = await rcs.create_found_roll(session, ln, sp.model_dump(), actor["name"], biaya_nol)
            await isi_op.sesuaikan_pindai(session, ln, adj)
            if adj["status"] != "applied":
                gagal.add(ln["id"])
        if not recount:
            tuntas, terterapkan, followup = await _tutup_finalisasi(session, rec, unknown, found, gagal, blocked, held)
        else:   # butuh pemindaian lagi → sesi yang sudah dikirim terbuka kembali, bersama kuncinya dan daftar rollnya
            catatan = {"hitung_ulang": {"at": now_iso(), "by": actor["name"], "jumlah": len(recount), "roll": recount}}
            if not await ccs.transition(session_id, "reopen", "open", actor_name=actor["name"], frm=["submitted"], claimed=True, set_fields=catatan,
                                        unset=["terhenti"], note=f"hitung ulang: {len(recount)} roll", return_doc=False):
                await db.cycle_count_sessions.update_one({"id": session_id, "saga_lock.token": token}, {"$set": catatan, "$unset": {"terhenti": ""}})
                await _saga.release("cycle_count_sessions", session_id, token)
    except Exception as e:  # noqa: BLE001 — G3-A: catatan operasi per roll melanjutkan yang tertinggal → kunci dilepas. PP-05: begitu juga galat
        raise await opt.terhenti(session_id, token, e, actor["name"]) from e   # sesudah rollnya diterapkan (opname lanjutan, status akhirnya)
    finally:
        _lupakan(session_id)
    if recount:
        out = opt.untuk_layar(await rcs.reconcile(await _terbaru(session_id)))
        return {**out, "status": "open", "recount": [r["roll_no"] for r in recount],
                "message": f"{len(recount)} roll berubah sesudah dihitung. Pindai lagi roll itu, lalu selesaikan lagi."}
    if not tuntas:
        await _saga.mark_failed("cycle_count_sessions", session_id, "status berubah di luar klaim (roll_finalize)")
        raise HTTPException(status_code=409, detail="Sesi berubah bersamaan — muat ulang (kunci saga terlihat di Kunci Saga).")
    await audit(actor["name"], "cycle_count_roll_finalized", "cycle_count", session_id,
                {"applied": len(todo), "written_off": len(lost), "found": len(found), "exceptions": terterapkan, "reason": alasan})
    done = await _terbaru(session_id)
    hasil = await _rekonsiliasi(done)
    return {**hasil, "status": done["status"], "recount": [], "message": hasil["tindak_lanjut"]["kalimat"],
            **({"followup_session": followup} if followup else {})}


async def _tutup_finalisasi(session: Dict[str, Any], rec: Dict[str, Any], unknown: List[Dict[str, Any]], found: List[tuple], gagal: set,
                            blocked: int, held: int) -> tuple:
    """Semua roll sudah diterapkan: opname lanjutan untuk yang belum selesai, lalu status akhirnya (tulisan itu mencabut kuncinya).
    → (statusnya tertulis?, yang belum selesai, opname lanjutannya)."""
    from services import stock_count_roll_service as rcs
    session_id, niat = session["id"], session["saga_lock"]["niat"]
    actor, alasan, biaya_nol = niat["pelaku"], niat["reason"], niat["zero_cost_reason"]
    c, jadi = rec["counts"], {ln["id"] for ln, _ in found} - gagal
    kode = [ln for ln in unknown if ln["id"] not in jadi]
    exceptions = {"missing_unconfirmed": len([m for m in rec["missing"] if not m.get("recount")]),
                  "unknown_unresolved": len(kode), "relocation_blocked": blocked, "missing_allocated": held,
                  "tag_followup": c.get("tag_damaged", 0) + c.get("unreadable", 0)}
    exceptions = {k: v for k, v in exceptions.items() if v}
    # FIX-3a (B2a OPN-06) — roll hilang yang belum dihitung ulang → sesi turunan "hitung ulang" (bukan dibiarkan).
    # G3-A — begitu juga kode tak dikenal yang belum diisi: tetap menjadi pekerjaan terbuka, tidak ikut tertutup.
    followup = await rcs.create_followup_session(session, rec, actor["name"], kode) if exceptions.get("missing_unconfirmed") or kode else None
    tuntas = await ccs.transition(
        session_id, "roll_finalize", "approved_with_exceptions" if exceptions else "approved",
        actor_name=actor["name"], claimed=True, note=alasan, return_doc=False, unset=["terhenti", "hitung_ulang"],
        set_fields={"roll_exceptions": exceptions, "approved_by": actor["name"], "approved_at": now_iso(),
                    "approval_reason": alasan, "zero_cost_reason": biaya_nol,
                    **({"followup_session_id": followup["id"]} if followup else {})})
    return bool(tuntas), exceptions, followup


# PREP-B — pendaftaran awal gedung (sesi opname ber-mode "registration") — rute /api/registration/...
from routers.initial_registration import router as _registration_router  # noqa: E402

router.include_router(_registration_router)
