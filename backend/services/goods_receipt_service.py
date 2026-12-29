"""GRN Fase 2 — Kedatangan Barang (satu surat jalan · satu mitra): buat, berkas, kepala SJ, baris, hitung.

Rekonsiliasi, penyelesaian selisih, penutupan & pembatalan ada di `goods_receipt_close_service`.
Stok/HPP/GL TIDAK ditulis di sini: roll hitung lahir `receiving` lewat `receiving_roll_service`, posting
hanya lewat `inbound_complete_service.complete_task` (dan `receive_step` untuk makloon) saat penutupan.
"""
import hashlib
import io
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, next_doc_number, now_iso, safe_doc
from db import db
from services import pintu_status
from dependencies import audit, has_permission
from entity_scope import EntityContext, assert_active_entity_access
from services.config_resolver import value_of
from services.hitung_lantai import lot_beda, lot_tertulis, tolak, tolak_versi_lama
from services.uom_service import METER_PER_YARD

log = logging.getLogger(__name__)
COLL = "goods_receipts"
ACTIVE_TASK = ["waiting_goods", "receiving", "qc_check", "put_away"]
OPEN_GRN = ["draft", "reading", "review", "counting", "reconcile", "closing"]
_UNIT = {"m": "meter", "mtr": "meter", "meter": "meter", "yd": "yard", "yds": "yard", "yard": "yard",
         "kg": "kg", "kgs": "kg"}
HIDDEN_LINE = ("declared", "read", "converted", "recon", "checks", "ocr_declared")


def norm_unit(u: Optional[str]) -> str:
    u = (u or "").strip().lower()
    return _UNIT.get(u, u)


def norm_dn(s: Optional[str]) -> str:
    return re.sub(r"[\s./\-]", "", (s or "").upper())


def active_key_of(grn: Dict[str, Any]) -> str:
    dn = grn.get("dn") or {}
    year = (dn.get("date") or grn.get("created_at") or "")[:4]
    return f"{grn['entity_id']}|{grn['partner_id']}|{norm_dn(dn.get('number'))}|{year}"


def state_changed() -> HTTPException:
    return HTTPException(status_code=409, detail={
        "code": "STATE_CHANGED", "message": "Kedatangan barang ini sudah diubah orang lain. Muat ulang layar."})


def require_status(grn: Dict[str, Any], statuses: List[str], what: str) -> None:
    if grn.get("status") not in statuses:
        raise HTTPException(status_code=409, detail={
            "code": "BAD_STATUS",
            "message": f"{what} hanya bisa saat status {', '.join(statuses)} (sekarang: {grn.get('status')})."})


async def load(grn_id: str, ctx: EntityContext) -> Dict[str, Any]:
    grn = await db.goods_receipts.find_one({"id": grn_id}, {"_id": 0})
    if not grn:
        raise HTTPException(status_code=404, detail="Kedatangan barang tidak ditemukan")
    assert_active_entity_access(grn, COLL, ctx)
    return grn


async def cas(grn: Dict[str, Any], statuses: List[str], expected_version: Optional[int],
              set_: Optional[Dict[str, Any]] = None, extra: Optional[Dict[str, Any]] = None,
              action: str = "", note: str = "") -> Dict[str, Any]:
    """Tulis berprasyarat status (+ versi bila diberikan); versi selalu naik. Kalah → 409 STATE_CHANGED.

    FIX-6 — bila `set_` mengganti status: transisi wajib terdaftar di `grn_state.TRANSITIONS` (daftar-izin) dan
    jejak `status_history` (bentuk SSOT) ikut ditulis atomik pada tulisan yang sama."""
    flt: Dict[str, Any] = {"id": grn["id"], "status": {"$in": statuses}}
    if expected_version is not None:
        flt["version"] = expected_version
    ops: Dict[str, Any] = {"$set": {**(set_ or {}), "updated_at": now_iso()}, "$inc": {"version": 1}}
    to = (set_ or {}).get("status")
    if to:
        from services import grn_state
        grn_state.check(statuses, to)
        if to != grn.get("status"):
            from request_context import get_actor
            who = (get_actor() or {}).get("name", "") or "Sistem"
            ops["$push"] = {"status_history": grn_state.history_entry(to, who, note, action)}
    for k, v in (extra or {}).items():
        ops[k] = {**ops.get(k, {}), **v}
    doc = await pintu_status.ambil("goods_receipts", flt, ops, catatan=note, dari=grn.get("status"))
    if not doc:
        raise state_changed()
    return doc


async def is_blind_for(grn: Dict[str, Any], user: Dict[str, Any]) -> bool:
    blind = bool(await value_of("receiving.blind_count", {"entity_id": grn.get("entity_id") or ""}))
    return blind and not await has_permission(user, "goods_receipt", "review")


async def public_view(grn: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    """Hitung buta ditegakkan DI API: tanpa hak `review`, angka SJ, bacaan, konversi, selisih & foto dibuang."""
    out = safe_doc(dict(grn))
    out.pop("active_key", None)
    out.pop("saga_lock", None)
    out["blind"] = await is_blind_for(grn, user)
    out["ocr_enabled"] = bool(await value_of("receiving.ocr_enabled", {"entity_id": grn.get("entity_id") or ""}))
    if out["blind"]:
        out["lines"] = [{k: v for k, v in ln.items() if k not in HIDDEN_LINE} for ln in out.get("lines") or []]
        for ln in out["lines"]:   # Fase 6: angka per roll packing list baru tampil setelah roll itu diukur
            # KN-E22 — stub roll yang belum diukur tidak dikirim (jumlahnya membocorkan isi SJ).
            ln["expected_rolls"] = [r for r in ln.get("expected_rolls") or [] if r.get("status") == "counted"]
            ln.pop("roll_check", None)
        out["dn"] = {"number": (out.get("dn") or {}).get("number", "")}
        for k in ("files", "discrepancies", "extraction"):
            out.pop(k, None)
    # KODE (R-9) — baris ke produk yang induknya ber-pemasok lain dari mitra GRN → peringatan `PEMASOK_BEDA` (tidak
    # memblokir; dihitung ulang tiap jawaban; nama pemasok artikel hanya untuk pemegang visibilitas `supplier`). Mitra
    # makloon tidak diperiksa (pemasok artikel ≠ penjahit/pencelup).
    from services.kode_produk_service import peringatan_untuk
    out["peringatan"] = (await peringatan_untuk(user, grn.get("partner_id") or "", [
        ln.get("target") or {} for ln in grn.get("lines") or [] if isinstance(ln.get("target"), dict)])
        if grn.get("partner_type") == "supplier" else [])
    return out


async def ditolak_gudang(task: Dict[str, Any]) -> str:
    """ATURAN-GUDANG — kenapa gudang tugas penerimaan PO ini tidak menerima barangnya, "" = boleh. Gradenya belum dihitung, jadi tidak dinilai. PO yang
    sebagian barangnya sudah diterima tidak bisa ganti gudang lagi: sisanya tetap diterima di sana."""
    from services import placement_rules as pr
    if await db.purchase_orders.find_one({"id": task.get("po_id") or "", "items.received_qty": {"$gt": 0}}, {"_id": 1}):
        return ""
    return await pr.sebab_ditolak(task.get("warehouse_id"), [{"product_id": task.get("product_id"), "owner_entity_id": task.get("entity_id")}], singgah=pr.DATANG,
                                  mutu=False, saran="Ganti lokasi kirimnya lewat Revisi PO, lalu catat kedatangannya lagi.")


async def wajib_gudang_mau(task: Dict[str, Any]) -> None:
    """ATURAN-GUDANG — penerimaan tanpa layar Kedatangan, sebelum roll pertamanya dihitung. Yang sudah mulai dihitung diteruskan sampai selesai: barangnya
    sudah diterima waktu aturannya dipasang."""
    from services.placement_rules import galat
    if not task.get("scan_log") and (sebab := await ditolak_gudang(task)):
        raise galat(sebab)


async def guard_legacy_receiving(task: Dict[str, Any]) -> None:
    """Jalur lama (scan-receive/scan-label/complete): tolak tugas milik GRN aktif & entitas mode `grn`."""
    if not task:
        return
    if task.get("grn_active_id"):
        raise HTTPException(status_code=409, detail={
            "code": "GRN_MANAGED",
            "message": (f"Tugas ini sedang dihitung di Kedatangan Barang {task.get('grn_active_number') or ''}. "
                        "Lanjutkan dari layar Kedatangan Barang.")})
    mode = await value_of("receiving.mode", {"entity_id": task.get("entity_id") or ""})
    if mode != "grn" or task.get("legacy_in_flight"):
        return
    # KN-E09 — "setengah jalan lewat jalur lama" hanya bila ADA roll lama (tanpa grn_id) atau
    # progres lama tanpa jejak GRN; status `receiving` sisa GRN yang dibatalkan tidak dihitung.
    legacy_rolls = await db.inventory_rolls.count_documents(
        {"grn_task_id": task["id"], "status": "receiving", "$or": [{"grn_id": {"$exists": False}}, {"grn_id": {"$in": [None, ""]}}]})
    legacy_progress = (float(task.get("received_qty") or 0) > 0 and not task.get("grn_ids")
                       and task.get("status") in ("receiving", "qc_check", "put_away"))
    if legacy_rolls or legacy_progress:
        await db.wms_tasks.update_one({"id": task["id"]}, {"$set": {"legacy_in_flight": True}})
        return
    raise HTTPException(status_code=409, detail={
        "code": "GRN_MODE",
        "message": "Penerimaan di entitas ini memakai GRN. Buat Kedatangan Barang dari menu Gudang."})


# ── pembuatan ────────────────────────────────────────────────────────────────
async def open_pos(entity_id: str, supplier_id: str) -> List[Dict[str, Any]]:
    from routers.purchase_orders import TERMINAL_PO_STATUSES
    pos = await db.purchase_orders.find(
        {"entity_id": entity_id, "supplier_id": supplier_id, "status": {"$nin": list(TERMINAL_PO_STATUSES)}},
        {"_id": 0, "id": 1, "po_number": 1}).to_list(500)
    if not pos:
        return []
    live = set(await db.wms_tasks.distinct("po_id", {"po_id": {"$in": [p["id"] for p in pos]},
                                                     "flow_type": "inbound", "status": {"$in": ACTIVE_TASK}}))
    return [p for p in pos if p["id"] in live]


async def open_mkos(entity_id: str, makloon_id: str) -> List[Dict[str, Any]]:
    return await db.makloon_orders.find(
        {"entity_id": entity_id, "status": {"$nin": ["completed", "cancelled"]},
         "steps": {"$elemMatch": {"makloon_id": makloon_id, "status": "issued"}}},
        {"_id": 0, "id": 1, "mko_number": 1}).to_list(500)


async def _pt_kedatangan(body: Any, ctx: EntityContext) -> List[str]:
    """G3-A — PT pemilik kedatangan: dari PO/order makloon yang dipilih; tanpa pilihan = PT yang punya dokumen terbuka
    mitra ini untuk gudang yang dipilih (gudangnya sendiri dipagari lokasi kerja di `create_grn`)."""
    sup = body.partner_type == "supplier"
    coll, ids = ("purchase_orders", body.po_ids) if sup else ("makloon_orders", body.mko_ids)
    if ids:
        return sorted(set(await db[coll].distinct("entity_id", {"id": {"$in": list(ids)}})) & set(ctx.allowed_entity_ids))
    out = []
    for pt in ctx.allowed_entity_ids:
        docs = await (open_pos if sup else open_mkos)(pt, body.partner_id)
        kolom = "warehouse_id" if sup else "target_warehouse_id"
        if docs and await db[coll].find_one({"id": {"$in": [d["id"] for d in docs]},
                                             kolom: {"$in": [body.warehouse_id, "", None]}}, {"_id": 1}):
            out.append(pt)
    return out


async def _batalkan_baru(gid: str, actor: Dict[str, Any], alasan: str) -> None:
    """Kedatangan yang baru dibuat dan belum sempat dipakai siapa pun."""
    from services import grn_state
    await pintu_status.tulis("goods_receipts", {"id": gid, "status": "draft"},
                             {"$set": {"status": "cancelled", "cancel_reason": alasan, "updated_at": now_iso()}, "$inc": {"version": 1},
                              "$push": {"status_history": grn_state.history_entry("cancelled", actor["name"], alasan[:1].lower() + alasan[1:], "cancel")}},
                             aktor=actor, catatan=alasan)


async def create_grn(body: Any, actor: Dict[str, Any], ctx: EntityContext,
                     entity_override: str = "") -> Dict[str, Any]:
    """`entity_override` — FIX-6 (D9): GRN untuk PT pemilik PO dalam satu kedatangan lintas PT (`create_arrival`);
    PT itu sudah diperiksa ∈ penugasan akun (pagar PT) oleh pemanggil."""
    if not entity_override and ctx.lintas_pt_gudang:   # G3-A — PT dari PO/order makloon yang barangnya datang
        pts = await _pt_kedatangan(body, ctx)
        if len(pts) > 1 and body.partner_type == "supplier" and body.po_ids:
            from types import SimpleNamespace
            res = await create_arrival(SimpleNamespace(partner_id=body.partner_id, po_ids=body.po_ids), actor, ctx)
            return res["grns"][0]   # satu catatan petugas → GRN per PT (`arrival.siblings` memuat saudaranya)
        if len(pts) != 1:
            raise HTTPException(status_code=400, detail=(
                "Pilih dulu PO atau order makloon yang barangnya datang." if len(pts) > 1 else
                "Tidak ada PO atau order makloon mitra ini yang sedang menunggu barang di gudang Anda."))
        entity_override = pts[0]
    ent = entity_override or ctx.active_entity_id
    if not entity_override and (ctx.view_all or not ent or ent == "all"):
        raise HTTPException(status_code=400, detail="Pilih satu badan usaha aktif sebelum mencatat kedatangan barang.")
    coll = "suppliers" if body.partner_type == "supplier" else "makloons"
    partner = await db[coll].find_one({"id": body.partner_id}, {"_id": 0, "id": 1, "name": 1})
    if not partner:
        raise HTTPException(status_code=404, detail="Mitra (supplier/makloon) tidak ditemukan.")
    if body.partner_type == "supplier":
        docs, req, label = await open_pos(ent, body.partner_id), body.po_ids, "PO"
    else:
        docs, req, label = await open_mkos(ent, body.partner_id), body.mko_ids, "MKO"
    if not docs:
        raise HTTPException(status_code=400, detail=(
            f"{partner['name']} tidak punya {label} terbuka yang menunggu barang di badan usaha aktif."))
    open_ids = {d["id"] for d in docs}
    bad = [x for x in req if x not in open_ids]
    if bad:
        raise HTTPException(status_code=400, detail=f"{label} {', '.join(bad)} bukan {label} terbuka milik mitra ini.")
    if body.partner_type == "supplier" and body.po_ids:
        # UAT 24 Okt (P9.3) — barang PO selalu diterima di gudang penerimaan PO itu (posting memakai gudang tugas PO).
        # Dulu gudang pilihan di layar disimpan ke GRN tetapi diabaikan saat posting → GRN menunjuk gudang yang salah.
        whs = {p.get("warehouse_id") async for p in db.purchase_orders.find({"id": {"$in": list(body.po_ids)}},
                                                                             {"_id": 0, "warehouse_id": 1})}
        whs.discard(None)
        whs.discard("")
        if len(whs) > 1:
            raise HTTPException(status_code=400, detail=(
                "PO yang dipilih dikirim ke gudang penerimaan berbeda — catat kedatangan terpisah per lokasi."))
        if whs:
            body.warehouse_id = next(iter(whs))
    if not (body.warehouse_id or "").strip():
        raise HTTPException(status_code=400, detail="Pilih gudang penerimaan (atau pilih PO — gudangnya mengikuti PO).")
    from services import location_scope
    from services import warehouse_scope_service as whscope
    await location_scope.assert_warehouse(actor, body.warehouse_id, "menerima barang di sini")   # G3-A — sama dengan _po_scope_rows
    await whscope.assert_usable(body.warehouse_id, ent, action="menerima barang di sini", field_label="Gudang penerimaan")
    gid = new_id("grn")
    doc = {
        "id": gid, "entity_id": ent,
        "number": await next_doc_number(COLL, "number", "GRN-", entity_id=ent),
        "status": "draft", "version": 1,
        "partner_type": body.partner_type, "partner_id": body.partner_id, "partner_name": partner.get("name", ""),
        "warehouse_id": body.warehouse_id,
        "source": {"opened_from": ("po" if body.po_ids else "mko" if body.mko_ids else "list"),
                   "po_ids": list(body.po_ids), "mko_ids": list(body.mko_ids)},
        "dn": {"number": "", "number_norm": "", "date": "", "date_text": "", "supplier_name_printed": "",
               # Trial 22 Okt (B3) — dibuka dari PO → nomor PO itu langsung tercatat di kepala SJ.
               "recipient_name": "", "po_refs": [d.get("po_number") for d in docs if d["id"] in set(body.po_ids) and d.get("po_number")],
               "other_refs": [], "vehicle_plate": "", "annotations": [],
               "source": "manual", "edited_fields": []},
        "files": [], "extraction": {"read_failed": False, "error_code": "", "text_layer_used": False, "runs": []},
        "lines": [], "discrepancies": [],
        "created_by": actor["name"], "created_at": now_iso(), "counted_by": [],
        "closed_by": "", "closed_at": "", "reject_reason": "", "cancel_reason": "", "updated_at": now_iso(),
    }
    await db.goods_receipts.insert_one(dict(doc))
    # PP-07 — pemasok PO terkunci sejak kedatangannya dibuka. PO-nya ditandai di sini supaya pergantian pemasok yang sedang berjalan kalah (ia menulis menurut
    # `updated_at`); pergantian, penutupan, atau pembatalan PO yang sudah lebih dulu menang membuat kedatangan ini batal.
    from routers.purchase_orders import TERMINAL_PO_STATUSES
    for po_id in body.po_ids if body.partner_type == "supplier" else []:
        res = await db.purchase_orders.update_one({"id": po_id, "supplier_id": body.partner_id, "status": {"$nin": list(TERMINAL_PO_STATUSES)}},
                                                  {"$set": {"updated_at": now_iso()}})
        if not res.matched_count:
            await _batalkan_baru(gid, actor, "PO-nya baru saja diubah")
            raise HTTPException(status_code=409, detail="PO ini baru saja diganti pemasoknya, ditutup, atau dibatalkan orang lain. Muat ulang, lalu periksa PO-nya sebelum mencatat kedatangan.")
    from services import doc_refs_service as _refs
    for po_id in body.po_ids:
        await _refs.safe_link(("goods_receipt", gid), ("purchase_order", po_id), "parent")
    for mko_id in body.mko_ids:
        await _refs.safe_link(("goods_receipt", gid), ("makloon_order", mko_id), "parent")
    await audit(actor["name"], "grn_created", "goods_receipt", gid,
                {"number": doc["number"], "partner_id": body.partner_id}, scope_entity_id=ent)
    return doc


# ── FIX-6 (keputusan pemilik 10 Nov 2026, D9 · B2a FLW-IN-14) — satu SJ supplier untuk beberapa PT ──────────────
async def _po_scope_rows(po_ids: List[str], partner_id: str, actor: Dict[str, Any], ctx: EntityContext) -> List[Dict[str, Any]]:
    from services import location_scope
    pos = await db.purchase_orders.find({"id": {"$in": list(dict.fromkeys(po_ids))}},
                                        {"_id": 0, "id": 1, "po_number": 1, "entity_id": 1, "supplier_id": 1,
                                         "warehouse_id": 1, "status": 1}).to_list(100)
    if len(pos) != len(set(po_ids)):
        raise HTTPException(status_code=404, detail="Sebagian PO tidak ditemukan.")
    for po in pos:
        if po.get("supplier_id") != partner_id:
            raise HTTPException(status_code=400, detail=f"PO {po.get('po_number')} bukan PO supplier pengirim ini.")
        if po.get("entity_id") not in ctx.allowed_entity_ids:
            # pagar PT — PO milik PT di luar penugasan akun tidak boleh ikut (tanpa membocorkan isinya).
            raise HTTPException(status_code=403, detail=f"PO {po.get('po_number')} milik badan usaha di luar penugasan Anda.")
        if not po.get("warehouse_id"):
            raise HTTPException(status_code=400, detail=f"PO {po.get('po_number')} belum punya gudang penerimaan.")
        # FIX-1 — gudang penerimaan wajib dalam lokasi kerja akun (petugas berpagar lokasi).
        await location_scope.assert_warehouse(actor, po["warehouse_id"], "menerima barang di sini")
    return pos


async def arrival_candidates(partner_id: str, actor: Dict[str, Any], ctx: EntityContext) -> Dict[str, Any]:
    """PO terbuka supplier ini yang menunggu barang di SEMUA PT penugasan akun, dikelompokkan per LOKASI (site) —
    bahan pilihan "satu SJ untuk beberapa PT". Gudang di luar lokasi kerja akun tidak ditampilkan (FIX-1)."""
    from services import location_scope
    from services.work_labels import entity_names
    hard = await location_scope.warehouse_ids_for(actor)
    rows: List[Dict[str, Any]] = []
    for ent in ctx.allowed_entity_ids:
        for d in await open_pos(ent, partner_id):
            po = await db.purchase_orders.find_one({"id": d["id"]}, {"_id": 0, "id": 1, "po_number": 1, "entity_id": 1,
                                                                    "warehouse_id": 1})
            if not po or (hard is not None and po.get("warehouse_id") not in hard):
                continue
            rows.append(po)
    whs = {w["id"]: w async for w in db.warehouses.find({"id": {"$in": list({r.get("warehouse_id") for r in rows})}},
                                                        {"_id": 0, "id": 1, "name": 1, "code": 1, "site_id": 1})}
    sites = {s["id"]: s async for s in db.warehouse_sites.find({"id": {"$in": list({w.get("site_id") for w in whs.values()})}},
                                                     {"_id": 0, "id": 1, "name": 1})}
    names = await entity_names(r.get("entity_id") for r in rows)
    groups: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        w = whs.get(r.get("warehouse_id")) or {}
        sid = w.get("site_id") or ""
        g = groups.setdefault(sid, {"site_id": sid, "site_name": (sites.get(sid) or {}).get("name") or "Tanpa lokasi",
                                    "pos": []})
        g["pos"].append({"id": r["id"], "number": r.get("po_number", ""), "entity_id": r.get("entity_id"),
                         "entity_name": names.get(r.get("entity_id"), ""), "warehouse_id": r.get("warehouse_id"),
                         "warehouse_name": w.get("name") or w.get("code") or ""})
    return {"partner_id": partner_id, "sites": sorted(groups.values(), key=lambda g: g["site_name"])}


async def create_arrival(body: Any, actor: Dict[str, Any], ctx: EntityContext) -> Dict[str, Any]:
    """Satu kedatangan → GRN per PT pemilik (× gudang penerimaan PO), masing-masing ke PO-nya. Semua PO wajib milik
    supplier yang sama, PT dalam penugasan akun, gudang dalam lokasi kerja akun, dan SATU lokasi (site). Diperiksa
    SELURUHNYA sebelum GRN pertama dibuat; gagal di tengah → GRN yang sempat dibuat dibatalkan."""
    from schemas_goods_receipt import GRNCreateIn
    partner = await db.suppliers.find_one({"id": body.partner_id}, {"_id": 0, "id": 1, "name": 1})
    if not partner:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan.")
    pos = await _po_scope_rows(body.po_ids, body.partner_id, actor, ctx)
    whs = {w["id"]: w async for w in db.warehouses.find({"id": {"$in": list({p["warehouse_id"] for p in pos})}},
                                                        {"_id": 0, "id": 1, "site_id": 1, "name": 1})}
    site_ids = {(whs.get(p["warehouse_id"]) or {}).get("site_id") or "" for p in pos}
    if len(site_ids) != 1 or "" in site_ids:
        raise HTTPException(status_code=400, detail=(
            "Satu kedatangan hanya untuk satu lokasi: PO yang dipilih dikirim ke lokasi berbeda (atau gudangnya belum "
            "ditautkan ke lokasi) — catat kedatangan terpisah per lokasi."))
    groups: Dict[tuple, List[str]] = {}
    for p in pos:
        groups.setdefault((p["entity_id"], p["warehouse_id"]), []).append(p["id"])
    from services import warehouse_scope_service as whscope
    for (ent, wh), ids in groups.items():   # validasi SEMUA kelompok dulu (pesan sama dengan create_grn)
        open_ids = {d["id"] for d in await open_pos(ent, body.partner_id)}
        bad = [p["po_number"] for p in pos if p["id"] in ids and p["id"] not in open_ids]
        if bad:
            raise HTTPException(status_code=400, detail=f"PO {', '.join(bad)} tidak sedang menunggu barang.")
        await whscope.assert_usable(wh, ent, action="menerima barang di sini", field_label="Gudang penerimaan")
    arrival_id = new_id("arr")
    created: List[Dict[str, Any]] = []
    try:
        for (ent, wh), ids in sorted(groups.items()):
            created.append(await create_grn(GRNCreateIn(partner_type="supplier", partner_id=body.partner_id,
                                                        warehouse_id=wh, po_ids=ids), actor, ctx, entity_override=ent))
    except Exception:
        for g in created:   # tidak meninggalkan sebagian kedatangan
            await _batalkan_baru(g["id"], actor, "Kedatangan lintas PT gagal dibuat utuh")
        raise
    from services.work_labels import entity_names
    names = await entity_names(g["entity_id"] for g in created)
    po_no = {p["id"]: p.get("po_number", "") for p in pos}
    siblings = [{"id": g["id"], "number": g["number"], "entity_id": g["entity_id"],
                 "entity_name": names.get(g["entity_id"], ""), "warehouse_id": g["warehouse_id"],
                 "po_numbers": [po_no.get(x, "") for x in g["source"]["po_ids"]]} for g in created]
    arrival = {"id": arrival_id, "partner_id": body.partner_id, "partner_name": partner.get("name", ""),
               "site_id": next(iter(site_ids)), "siblings": siblings, "created_by": actor["name"], "created_at": now_iso()}
    out = []
    for g in created:
        doc = await db.goods_receipts.find_one_and_update({"id": g["id"]}, {"$set": {"arrival": arrival}},
                                                          projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        out.append(doc)
        await audit(actor["name"], "grn_arrival_split", "goods_receipt", g["id"],
                    {"arrival_id": arrival_id, "grns": [s["number"] for s in siblings]}, scope_entity_id=g["entity_id"])
    return {"arrival_id": arrival_id, "grns": out, "siblings": siblings}


# ── berkas foto/PDF surat jalan ───────────────────────────────────────────────
async def add_file(grn_id: str, filename: str, content_type: str, data: bytes, expected_version: Optional[int],
                   actor: Dict[str, Any], ctx: EntityContext, original_sha256: str = "") -> Dict[str, Any]:
    from services import storage_service as st
    import re as _re
    sha_client = original_sha256.strip().lower() if _re.fullmatch(r"[0-9a-fA-F]{64}", original_sha256.strip()) else ""
    grn = await load(grn_id, ctx)
    require_status(grn, ["draft", "review"], "Unggah foto surat jalan")
    try:
        ct = st.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not st.sniff_matches(ct, data):   # KN-E30
        raise HTTPException(status_code=400, detail="Isi berkas tidak cocok dengan tipenya (bukan JPG/PNG/WEBP/GIF/PDF asli).")
    width = height = 0
    if ct.startswith("image/"):
        try:
            from PIL import Image
            with Image.open(io.BytesIO(data)) as im:
                width, height = im.size
        except Exception as exc:  # noqa: BLE001 — KN-E30/E12: gambar rusak ditolak saat unggah
            raise HTTPException(status_code=400, detail="Foto rusak / tidak bisa dibuka. Ambil ulang fotonya.") from exc
    sha = hashlib.sha256(data).hexdigest()
    path = st.build_path(f"grn/{grn_id}", st.ext_of(filename))
    # KN-E30 — CAS status/versi DICEK DULU agar kalah balapan tidak meninggalkan berkas yatim.
    fresh = await db.goods_receipts.find_one({"id": grn_id}, {"_id": 0, "status": 1, "version": 1}) or {}
    if fresh.get("status") not in ("draft", "review") or (expected_version is not None and fresh.get("version") != expected_version):
        raise state_changed()
    await st.put_object(path, data, ct)
    entry = {"page": len(grn.get("files") or []) + 1, "path": path, "content_type": ct, "bytes": len(data),
             # KN-E30 — `sha256_original` = hash berkas ASLI dari HP (klien) bila dikirim; `sha256_processed` =
             # hash berkas yang benar-benar tersimpan (versi dikecilkan). Dulu keduanya tertukar.
             "sha256_original": sha_client or sha, "sha256_processed": sha,
             "original_hash_source": "client" if sha_client else "server", "width": width, "height": height,
             "quality_warnings": (["small_photo"] if width and min(width, height) < int(
                 await value_of("receiving.min_photo_short_side_px", {}) or 0) else []), "uploaded_at": now_iso(), "uploaded_by": actor["name"]}
    try:
        doc = await cas(grn, ["draft", "review"], expected_version, extra={"$push": {"files": entry}})
    except HTTPException:
        await st.delete_object(path)   # KN-E30 — kalah CAS → jangan tinggalkan berkas yatim
        raise
    dup = await db.goods_receipts.find_one(
        {"entity_id": grn["entity_id"], "id": {"$ne": grn_id}, "status": {"$in": OPEN_GRN},
         "$or": [{"files.sha256_original": entry["sha256_original"]}, {"files.sha256_processed": sha}]},
        {"_id": 0, "number": 1})
    await audit(actor["name"], "grn_file_added", "goods_receipt", grn_id, {"page": entry["page"], "sha256": sha},
                scope_entity_id=grn["entity_id"])
    return {"grn": doc, "file": entry,
            "warnings": ([f"Foto yang sama sudah dipakai di kedatangan {dup['number']}. Pastikan ini bukan SJ ganda."]
                         if dup else [])}


async def delete_file(grn_id: str, page: int, expected_version: int, actor: Dict[str, Any],
                      ctx: EntityContext) -> Dict[str, Any]:
    grn = await load(grn_id, ctx)
    require_status(grn, ["draft", "review"], "Hapus halaman")
    files = [f for f in grn.get("files") or [] if f["page"] != page]
    if len(files) == len(grn.get("files") or []):
        raise HTTPException(status_code=404, detail=f"Halaman {page} tidak ada.")
    for i, f in enumerate(files, 1):
        f["page"] = i
    doc = await cas(grn, ["draft", "review"], expected_version, {"files": files})
    from services import storage_service as st
    gone = next(f for f in grn.get("files") or [] if f["page"] == page)
    try:
        # KN-E30 — berkas fisik ikut dihapus, kecuali masih dipakai sample uji baca surat jalan (berkasnya sama, G2-D).
        if not await db.ocr_samples.find_one({"files.path": gone["path"]}, {"_id": 0, "id": 1}):
            await st.delete_object(gone["path"])
    except Exception as exc:  # noqa: BLE001 — halamannya sudah dilepas dari dokumen; berkas tertinggal tidak menggagalkannya
        log.warning("[grn] berkas halaman %s tidak terhapus dari penyimpanan: %s", grn_id, type(exc).__name__)
    await audit(actor["name"], "grn_file_deleted", "goods_receipt", grn_id, {"page": page},
                scope_entity_id=grn["entity_id"])
    return doc


async def get_file(grn_id: str, page: int, user: Dict[str, Any], ctx: EntityContext):
    from services import storage_service as st
    grn = await load(grn_id, ctx)
    if await is_blind_for(grn, user):
        raise HTTPException(status_code=403, detail="Hitung buta aktif — foto surat jalan hanya untuk peninjau.")
    f = next((x for x in grn.get("files") or [] if x["page"] == page), None)
    if not f:
        raise HTTPException(status_code=404, detail=f"Halaman {page} tidak ada.")
    try:
        data, _ = await st.get_object(f["path"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Berkas halaman hilang dari penyimpanan.") from exc
    return data, f["content_type"]


# ── kepala SJ ─────────────────────────────────────────────────────────────────
async def manual_entry(grn_id: str, expected_version: int, actor: Dict[str, Any], ctx: EntityContext):
    grn = await load(grn_id, ctx)
    require_status(grn, ["draft"], "Isi manual")
    doc = await cas(grn, ["draft"], expected_version, {"status": "review", "dn.source": "manual"}, action="manual_entry")
    await audit(actor["name"], "grn_manual_entry", "goods_receipt", grn_id, {"status": "review"},
                scope_entity_id=grn["entity_id"])
    return doc


async def patch_dn(grn_id: str, body: Any, actor: Dict[str, Any], ctx: EntityContext) -> Dict[str, Any]:
    grn = await load(grn_id, ctx)
    require_status(grn, ["draft", "review"], "Ubah kepala surat jalan")
    fields = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    if not fields:
        raise HTTPException(status_code=400, detail="Tidak ada field yang diubah.")
    set_ = {f"dn.{k}": (v.strip() if isinstance(v, str) else v) for k, v in fields.items()}
    if "number" in fields:
        set_["dn.number_norm"] = norm_dn(fields["number"])
    ocr = (grn.get("dn") or {}).get("ocr") or {}
    corrected = [k for k, v in fields.items() if k in ocr and (v.strip() if isinstance(v, str) else v) != ocr[k]]
    set_.update({"dn.verified": True, "dn.verified_by": actor["name"], "dn.verified_at": now_iso()})
    add = {"dn.edited_fields": {"$each": list(fields)}}
    if corrected:
        add["dn.corrected_fields"] = {"$each": corrected}
    doc = await cas(grn, ["draft", "review"], body.expected_version, set_, extra={"$addToSet": add})
    await audit(actor["name"], "grn_dn_updated", "goods_receipt", grn_id, fields, scope_entity_id=grn["entity_id"])
    return doc


# ── baris SJ ──────────────────────────────────────────────────────────────────
async def resolve_target(grn: Dict[str, Any], t: Any) -> Dict[str, Any]:
    if t.type == "po_task":
        if grn["partner_type"] != "supplier":
            raise HTTPException(status_code=400, detail="Mitra makloon memakai target langkah MKO, bukan tugas PO.")
        task = await db.wms_tasks.find_one({"id": t.task_id}, {"_id": 0})
        if not task or task.get("flow_type") != "inbound" or task.get("entity_id") != grn["entity_id"]:
            raise HTTPException(status_code=400, detail="Tugas penerimaan tidak ditemukan di badan usaha ini.")
        if task.get("status") not in ACTIVE_TASK:
            raise HTTPException(status_code=400, detail=f"Tugas {task.get('po_number')} sudah {task.get('status')}.")
        po = await db.purchase_orders.find_one({"id": task.get("po_id")}, {"_id": 0, "supplier_id": 1}) or {}
        if po.get("supplier_id") != grn["partner_id"]:
            raise HTTPException(status_code=400, detail=f"PO {task.get('po_number')} bukan milik {grn['partner_name']}.")
        if task.get("grn_active_id") not in (None, "", grn["id"]):
            raise HTTPException(status_code=409, detail={
                "code": "TASK_IN_OTHER_GRN",
                "message": f"Tugas ini sedang dihitung di kedatangan {task.get('grn_active_number')}."})
        prod = await db.products.find_one({"id": task["product_id"]}, {"_id": 0, "base_unit": 1}) or {}
        return {"type": "po_task", "po_id": task.get("po_id", ""), "po_number": task.get("po_number", ""),
                "task_id": task["id"], "product_id": task["product_id"], "product_name": task.get("product_name", ""),
                "sku": task.get("sku", ""), "unit": task.get("unit") or "meter",
                "base_unit": prod.get("base_unit") or task.get("unit") or "meter",   # D2 — pilihan satuan hitung
                "mko_id": "", "step_seq": None}
    if grn["partner_type"] != "makloon":
        raise HTTPException(status_code=400, detail="Mitra supplier memakai target tugas PO, bukan langkah MKO.")
    order = await db.makloon_orders.find_one({"id": t.mko_id}, {"_id": 0})
    if not order or order.get("entity_id") != grn["entity_id"]:
        raise HTTPException(status_code=400, detail="MKO tidak ditemukan di badan usaha ini.")
    step = next((s for s in order.get("steps") or [] if s.get("seq") == t.step_seq), None)
    if not step or step.get("makloon_id") != grn["partner_id"] or step.get("status") != "issued":
        raise HTTPException(status_code=400, detail=(
            f"Langkah {t.step_seq} MKO {order.get('mko_number')} tidak sedang dikerjakan {grn['partner_name']}."))
    return {"type": "mko_step", "po_id": "", "po_number": "", "task_id": "", "mko_id": order["id"],
            "mko_number": order.get("mko_number", ""), "step_seq": t.step_seq,
            "product_id": step.get("output_product_id", ""), "product_name": step.get("output_name", ""),
            "sku": step.get("output_sku", ""), "unit": step.get("output_unit") or "meter"}


async def _convert(line: Dict[str, Any]) -> None:
    """Qty SJ → satuan target (`converted`) + `checks.uom` (ok | uom_unknown | empty)."""
    d, tgt = line["declared"], line.get("target")
    line["converted"], line["checks"]["uom_message"] = None, ""
    if not d.get("qty") or not tgt:
        line["checks"]["uom"] = "empty"
        return
    if line.get("role") == "byproduct":   # Fase 5 — barang sisa memakai satuannya sendiri (mis. kg benang)
        line["converted"], line["checks"]["uom"] = {"qty": d["qty"], "unit": norm_unit(d.get("unit")), "trail": None}, "ok"
        return
    unit, tunit = norm_unit(d.get("unit")), norm_unit(tgt.get("unit"))
    if unit and unit == tunit:
        line["converted"], line["checks"]["uom"] = {"qty": d["qty"], "unit": tgt["unit"], "trail": None}, "ok"
        return
    line["checks"]["uom"] = "uom_unknown"
    if not unit:
        line["checks"]["uom_message"] = "Satuan surat jalan belum diisi."
        return
    if tgt["type"] != "po_task":
        line["checks"]["uom_message"] = f"Satuan '{d.get('unit')}' berbeda dari satuan output MKO '{tgt['unit']}'."
        return
    from services.receiving_uom_service import ReceivingUomError, convert_doc_qty
    task = await db.wms_tasks.find_one({"id": tgt["task_id"]}, {"_id": 0}) or {}
    try:
        trail = await convert_doc_qty(task, d.get("unit"), d["qty"])
    except ReceivingUomError as exc:
        line["checks"]["uom_message"] = str(exc)
        return
    line["converted"] = {"qty": trail["task_qty"], "unit": tgt["unit"], "trail": trail}
    line["checks"]["uom"] = "ok"


def _default_decision(line: Dict[str, Any]) -> str:
    return "accept" if (line.get("is_non_stock") or line.get("target")) else "pending"


async def _finish_line(line: Dict[str, Any], keep_match: bool = False) -> Dict[str, Any]:
    if line["declared"].get("grade"):
        import domain_registry as _dr
        line["declared"]["grade"] = _dr.normalize_grade(line["declared"]["grade"])["value"] or line["declared"]["grade"]
    if not (keep_match and line.get("match")):
        line["match"] = ({"status": "manual", "method": "manual", "score": 1.0, "candidates": []} if line.get("target")
                         else {"status": "none", "method": "", "score": 0.0, "candidates": []})
    await _convert(line)
    return line


async def add_line(grn_id: str, body: Any, actor: Dict[str, Any], ctx: EntityContext) -> Dict[str, Any]:
    grn = await load(grn_id, ctx)
    require_status(grn, ["review"], "Tambah baris")
    lines = list(grn.get("lines") or [])
    line = {
        "line_no": max([ln["line_no"] for ln in lines] or [0]) + 1, "page": 1,
        "is_non_stock": body.is_non_stock,
        "read": {"item_code": body.item_code, "description": body.description, "po_ref": body.po_ref,
                 "source": "manual"},
        "declared": {**body.declared.model_dump(), "source": "manual"},
        "checks": {"qty_parse": "ok", "totals_ok": None, "second_reader_diff": []},
        "target": await resolve_target(grn, body.target) if body.target else None,
        "counted": {"qty": 0, "rolls": 0, "weight_kg": 0, "roll_ids": [], "makloon_rolls": []},
        "recon": None, "posted": {"status": "pending", "at": "", "error": "", "result_ref": ""},
        "role": body.role, "verified": True, "verified_by": actor["name"],
    }
    line["decision"] = body.decision or _default_decision(line)
    lines.append(await _finish_line(line))
    doc = await cas(grn, ["review"], body.expected_version, {"lines": lines})
    await audit(actor["name"], "grn_line_added", "goods_receipt", grn_id, {"line_no": line["line_no"]},
                scope_entity_id=grn["entity_id"])
    return doc


def _find_line(grn: Dict[str, Any], line_no: int) -> Dict[str, Any]:
    ln = next((x for x in grn.get("lines") or [] if x["line_no"] == line_no), None)
    if not ln:
        raise HTTPException(status_code=404, detail=f"Baris {line_no} tidak ada.")
    return ln


async def patch_line(grn_id: str, line_no: int, body: Any, actor: Dict[str, Any], ctx: EntityContext):
    grn = await load(grn_id, ctx)
    require_status(grn, ["review"], "Ubah baris")
    lines = list(grn.get("lines") or [])
    line = _find_line(grn, line_no)
    fields = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    prev_pid = (line.get("target") or {}).get("product_id")
    if body.declared is not None:
        line["declared"] = {**body.declared.model_dump(), "source": "manual"}
        line["checks"]["qty_parse"] = "ok"   # dicentang manusia
        ocr = line.get("ocr_declared") or {}
        diff = [k for k in ("qty", "unit", "rolls", "weight_kg", "grade", "lot") if k in ocr and ocr[k] not in (None, "")
                and line["declared"].get(k) != ocr[k]]
        if diff:
            line["corrected"], line["corrected_fields"] = True, sorted(set(line.get("corrected_fields", []) + diff))
    if body.role is not None:
        line["role"] = body.role
        line["checks"].pop("role_question", None)
    if body.is_non_stock is not None:
        line["is_non_stock"] = body.is_non_stock
    if body.expected_rolls is not None:
        # P03 IMP-21 — koreksi review TIDAK menimpa bukti dokumen: `doc_*` per roll dipertahankan + snapshot asli.
        prev = {r.get("seq"): r for r in line.get("expected_rolls") or []}
        if prev and "ocr_expected_rolls" not in line and any("doc_status" in r for r in prev.values()):
            line["ocr_expected_rolls"] = [dict(r) for r in prev.values()]
        rows = []
        for i, r in enumerate(body.expected_rolls, 1):
            old = prev.get(r.seq if r.seq is not None else i) or {}   # tanpa nomor (layar lama): menurut urutan
            row = {**r.model_dump(), "seq": i, "length_text": "", "group": old.get("group") or "manual"}
            if "doc_status" in old:
                row.update({k: old.get(k) for k in ("doc_length", "doc_length_text", "doc_weight_kg", "doc_status")})
                row["corrected"] = row.get("length") != old.get("doc_length") or row.get("weight_kg") != old.get("doc_weight_kg")
                if row["corrected"]:
                    row.update({"corrected_by": actor["name"], "corrected_at": now_iso()})
            rows.append(row)
        line["expected_rolls"] = rows
        if line.get("ocr_expected_rolls") and (len(rows) != len(line["ocr_expected_rolls"])
                                               or any(r.get("corrected") for r in rows)):
            line["corrected_fields"] = sorted(set(line.get("corrected_fields", []) + ["packing_list"]))
            line["corrected"] = True
    if not line.get("is_non_stock"):
        from services.dn_rules import pl_summary
        line["pl_check"] = pl_summary(line)
    if body.po_ref is not None and line["read"].get("source") == "ocr":
        line.setdefault("ocr_po_ref", line["read"].get("po_ref") or "")   # nilai asli AI → bahan belajar koreksi PO
    for k in ("item_code", "description", "po_ref"):
        if getattr(body, k) is not None:
            line["read"][k] = getattr(body, k)
    if "ocr_po_ref" in line:
        cf = set(line.get("corrected_fields", [])) - {"po_ref"}
        if norm_dn(line["ocr_po_ref"]) != norm_dn(line["read"].get("po_ref")):
            cf.add("po_ref")
        line["corrected_fields"], line["corrected"] = sorted(cf), bool(cf)
    if body.clear_target:
        line["target"] = None
    elif body.target is not None:
        line["target"] = await resolve_target(grn, body.target)
    line["decision"] = body.decision or (line["decision"] if line["decision"] != "pending" else _default_decision(line))
    if (line.get("read") or {}).get("source") == "ocr" and prev_pid and (line.get("target") or {}).get("product_id") != prev_pid:
        line["corrected"] = True
        line["corrected_fields"] = sorted(set(line.get("corrected_fields", []) + ["target"]))
    line["verified"] = body.verified if body.verified is not None else True   # disentuh manusia = sudah dicek
    if line["verified"]:
        line["verified_by"], line["verified_at"] = actor["name"], now_iso()
    await _finish_line(line, keep_match=body.target is None and not body.clear_target)
    doc = await cas(grn, ["review"], body.expected_version, {"lines": lines})
    await audit(actor["name"], "grn_line_updated", "goods_receipt", grn_id, {"line_no": line_no, **{
        k: v for k, v in fields.items() if k != "declared"}}, scope_entity_id=grn["entity_id"])
    return doc


async def delete_line(grn_id: str, line_no: int, expected_version: int, actor: Dict[str, Any], ctx: EntityContext):
    grn = await load(grn_id, ctx)
    require_status(grn, ["review"], "Hapus baris")
    _find_line(grn, line_no)
    lines = [x for x in grn["lines"] if x["line_no"] != line_no]
    doc = await cas(grn, ["review"], expected_version, {"lines": lines})
    await audit(actor["name"], "grn_line_deleted", "goods_receipt", grn_id, {"line_no": line_no},
                scope_entity_id=grn["entity_id"])
    return doc


async def list_targets(grn_id: str, ctx: EntityContext) -> List[Dict[str, Any]]:
    """Kandidat target: tugas inbound terbuka (supplier) atau langkah MKO `issued` (makloon) milik mitra ini."""
    grn = await load(grn_id, ctx)
    out: List[Dict[str, Any]] = []
    if grn["partner_type"] == "supplier":
        pos = await open_pos(grn["entity_id"], grn["partner_id"])
        tasks = await db.wms_tasks.find(
            {"po_id": {"$in": [p["id"] for p in pos]}, "flow_type": "inbound", "status": {"$in": ACTIVE_TASK}},
            {"_id": 0}).to_list(500)
        # Trial 22 Okt (B3) — kode/nama VERSI SUPPLIER ini ikut, supaya baris SJ (isi manual) bisa dicari/disarankan.
        from services.supplier_item_service import COLL as _SI
        sup: Dict[str, Dict[str, Any]] = {}
        async for si in db[_SI].find({"supplier_id": grn["partner_id"], "status": {"$ne": "inactive"},
                                      "product_id": {"$in": list({t["product_id"] for t in tasks})}},
                                     {"_id": 0, "product_id": 1, "supplier_sku": 1, "supplier_item_name": 1}):
            sup.setdefault(si["product_id"], si)
        for t in tasks:
            si = sup.get(t["product_id"]) or {}
            out.append({"type": "po_task", "task_id": t["id"], "po_id": t.get("po_id"), "po_number": t.get("po_number"),
                        "product_id": t["product_id"], "product_name": t.get("product_name", ""),
                        "sku": t.get("sku", ""), "supplier_sku": t.get("supplier_sku") or si.get("supplier_sku", ""),
                        "supplier_item_name": si.get("supplier_item_name", ""),
                        "unit": t.get("unit"), "expected_qty": t.get("expected_qty"),
                        "received_qty": t.get("received_qty"), "status": t.get("status"),
                        "grn_active_number": t.get("grn_active_number", "")})
        return out
    for o in await db.makloon_orders.find(
            {"id": {"$in": [m["id"] for m in await open_mkos(grn["entity_id"], grn["partner_id"])]}},
            {"_id": 0}).to_list(500):
        for s in o.get("steps") or []:
            if s.get("makloon_id") == grn["partner_id"] and s.get("status") == "issued":
                out.append({"type": "mko_step", "mko_id": o["id"], "mko_number": o.get("mko_number"),
                            "step_seq": s.get("seq"), "product_id": s.get("output_product_id"),
                            "product_name": s.get("output_name", ""), "unit": s.get("output_unit"),
                            "expected_qty": s.get("expected_output_qty")})
    return out


# ── mulai hitung ──────────────────────────────────────────────────────────────
async def release_tasks(grn_id: str) -> None:
    await db.wms_tasks.update_many({"grn_active_id": grn_id},
                                   {"$unset": {"grn_active_id": "", "grn_active_number": ""}})


def verification_errors(grn: Dict[str, Any]) -> List[str]:
    """OCR hanya USULAN: kepala SJ & tiap baris hasil baca wajib dicek manusia; peran baris BS makloon wajib diputuskan."""
    errs: List[str] = []
    dn = grn.get("dn") or {}
    if dn.get("source") == "ocr" and not dn.get("verified"):
        errs.append("Kepala SJ hasil baca otomatis belum dikonfirmasi — cocokkan dengan foto lalu simpan.")
    live = [ln for ln in grn.get("lines") or [] if ln.get("decision") != "reject_line"]
    for ln in live:
        if (ln.get("read") or {}).get("source") == "ocr" and not ln.get("verified"):
            errs.append(f"Baris {ln['line_no']}: hasil baca otomatis belum dicek.")
        if (ln.get("target") or {}).get("type") == "mko_step" and not ln.get("is_non_stock"):
            if ln.get("role") == "":
                errs.append(f"Baris {ln['line_no']}: tentukan output grade BS atau barang sisa.")
            if ln.get("role") == "byproduct" and not any(
                    x.get("role", "output") == "output" and not x.get("is_non_stock")
                    and (x.get("target") or {}).get("mko_id") == ln["target"]["mko_id"]
                    and (x.get("target") or {}).get("step_seq") == ln["target"]["step_seq"] for x in live):
                errs.append(f"Baris {ln['line_no']}: barang sisa butuh baris output dari langkah MKO yang sama.")
    return errs


async def start_count(grn_id: str, expected_version: int, actor: Dict[str, Any], ctx: EntityContext):
    grn = await load(grn_id, ctx)
    require_status(grn, ["review"], "Mulai hitung")
    errors: List[str] = []
    if not (grn.get("dn") or {}).get("number"):
        errors.append("Nomor surat jalan wajib diisi.")
    stock = [ln for ln in grn.get("lines") or [] if not ln.get("is_non_stock")]
    if not stock:
        errors.append("Belum ada baris barang dari surat jalan.")
    task_ids: List[str] = []
    for ln in stock:
        if ln.get("decision") == "reject_line":
            continue
        if not ln.get("target"):
            errors.append(f"Baris {ln['line_no']}: pilih target (tugas PO / langkah MKO) atau tolak baris.")
            continue
        if (ln.get("checks") or {}).get("qty_parse") in ("ambiguous", "mismatch"):
            errors.append(f"Baris {ln['line_no']}: angka SJ ragu ({ln['checks']['qty_parse']}) — periksa & simpan ulang qty.")
        if (ln.get("checks") or {}).get("uom") == "uom_unknown":
            errors.append(f"Baris {ln['line_no']}: satuan tidak bisa dikonversi — "
                          f"{ln['checks'].get('uom_message') or 'perbaiki satuan'}.")
        if ln["target"]["type"] == "po_task" and ln["target"]["task_id"] not in task_ids:
            task_ids.append(ln["target"]["task_id"])
    errors += verification_errors(grn)
    # KN-E07 — langkah makloon tidak boleh dihitung dua GRN sekaligus / sudah diterima.
    for ln in stock:
        tgt = ln.get("target") or {}
        if ln.get("decision") == "reject_line" or tgt.get("type") != "mko_step":
            continue
        mko = await db.makloon_orders.find_one({"id": tgt.get("mko_id")}, {"_id": 0, "steps": 1}) or {}
        step = next((s for s in mko.get("steps") or [] if s.get("seq") == tgt.get("step_seq")), {})
        if step.get("status") != "issued":
            errors.append(f"Baris {ln['line_no']}: langkah MKO {tgt.get('mko_number', '')} #{tgt.get('step_seq')} "
                          f"sudah {step.get('status') or 'tidak ada'} — tidak bisa diterima lagi.")
        other = await db.goods_receipts.find_one(
            {"id": {"$ne": grn_id}, "status": {"$in": ["counting", "reconcile", "closing"]},
             "lines": {"$elemMatch": {"target.mko_id": tgt.get("mko_id"), "target.step_seq": tgt.get("step_seq"),
                                      "decision": {"$ne": "reject_line"}}}}, {"_id": 0, "number": 1})
        if other:
            errors.append(f"Baris {ln['line_no']}: langkah MKO ini sedang dihitung di {other.get('number')}. "
                          "Tutup kedatangan itu dulu — tandai 'Terima sebagian' bila kiriman ini menyusul.")
        from services import placement_rules as pr   # ATURAN-GUDANG
        if sebab := await pr.sebab_ditolak(grn["warehouse_id"], [{"product_id": tgt.get("product_id"), "owner_entity_id": grn["entity_id"]}], singgah=pr.DATANG,
                                           mutu=False, saran="Batalkan kedatangan ini, lalu catat lagi di gudang lain."):
            errors.append(f"Baris {ln['line_no']}: {sebab}")
    for tid in task_ids:
        t = await db.wms_tasks.find_one({"id": tid}, {"_id": 0}) or {}
        if t.get("status") not in ACTIVE_TASK:
            errors.append(f"Tugas {t.get('po_number')} / {t.get('sku')} sudah {t.get('status')}.")
        elif t.get("grn_active_id") not in (None, "", grn_id):
            errors.append(f"Tugas {t.get('po_number')} / {t.get('sku')} sedang dihitung di {t.get('grn_active_number')}.")
        elif float(t.get("received_qty") or 0) > 0 or await db.inventory_rolls.count_documents(
                {"grn_task_id": tid, "status": "receiving", "grn_id": {"$ne": grn_id}}):
            errors.append(f"Tugas {t.get('po_number')} / {t.get('sku')} sudah setengah jalan lewat penerimaan lama — "
                          "selesaikan dulu di layar Barang Masuk.")
        elif sebab := await ditolak_gudang(t):   # ATURAN-GUDANG
            errors.append(sebab)
    if errors:
        raise HTTPException(status_code=400, detail={"code": "NOT_READY", "message": " ".join(errors),
                                                     "errors": errors})
    from services import mungkin_kembar   # PP-15 (PG-299, 877) — dicatat lewat terima per PO, Barang Masuk Manual, atau order makloon
    await mungkin_kembar.tanya_surat_jalan(grn["entity_id"], grn.get("partner_id") or "", (grn.get("dn") or {}).get("number") or "", nama=grn.get("partner_name") or "",
                                           kecuali=[grn_id, *task_ids], di_luar_kedatangan=True)
    key = active_key_of(grn)
    try:
        doc = await cas(grn, ["review"], expected_version,
                        {"status": "counting", "active_key": key, "count_started_at": now_iso(),
                         "count_started_by": actor["name"]}, action="start_count")
    except DuplicateKeyError:
        other = await db.goods_receipts.find_one({"active_key": key}, {"_id": 0, "number": 1, "status": 1}) or {}
        raise HTTPException(status_code=409, detail={
            "code": "DN_DUPLICATE", "existing_number": other.get("number", ""),
            "message": (f"Surat jalan {grn['dn']['number']} dari {grn['partner_name']} sudah dicatat di "
                        f"kedatangan {other.get('number', '?')} ({other.get('status', '?')}).")})
    claimed: List[str] = []
    for tid in task_ids:
        t = await db.wms_tasks.find_one_and_update(
            {"id": tid, "status": {"$in": ACTIVE_TASK},
             "$or": [{"grn_active_id": {"$exists": False}}, {"grn_active_id": {"$in": ["", None, grn_id]}}]},
            {"$set": {"grn_active_id": grn_id, "grn_active_number": grn["number"], "updated_at": now_iso()},
             "$addToSet": {"grn_ids": grn_id}}, projection={"_id": 0, "id": 1})
        if not t:
            await release_tasks(grn_id)
            from services import grn_state
            await pintu_status.tulis("goods_receipts", {"id": grn_id, "status": "counting"}, {
                "$set": {"status": "review"}, "$unset": {"active_key": ""}, "$inc": {"version": 1},
                "$push": {"status_history": grn_state.history_entry("review", actor["name"], "klaim tugas gagal",
                                                                    "start_count_rollback")}},
                aktor=actor, catatan="Klaim tugas gagal")
            raise HTTPException(status_code=409, detail={
                "code": "STATE_CHANGED", "message": "Salah satu tugas baru saja diambil proses lain. Muat ulang layar."})
        claimed.append(tid)
    from services import doc_refs_service as _refs
    for ln in stock:
        tgt = ln.get("target") or {}
        if tgt.get("po_id"):
            await _refs.safe_link(("goods_receipt", grn_id), ("purchase_order", tgt["po_id"]), "parent")
        if tgt.get("mko_id"):
            await _refs.safe_link(("goods_receipt", grn_id), ("makloon_order", tgt["mko_id"]), "parent")
    await audit(actor["name"], "grn_count_started", "goods_receipt", grn_id, {"tasks": claimed},
                scope_entity_id=grn["entity_id"])
    return doc


# ── hitung fisik ──────────────────────────────────────────────────────────────
def _count_target(grn: Dict[str, Any], line_no: int) -> Dict[str, Any]:
    require_status(grn, ["counting"], "Hitung roll")
    ln = _find_line(grn, line_no)
    if ln.get("is_non_stock") or ln.get("decision") != "accept" or not ln.get("target"):
        raise HTTPException(status_code=400, detail=f"Baris {line_no} tidak dihitung (non-stok / ditolak / tanpa target).")
    return ln


async def refresh_counted(grn: Dict[str, Any], actor_name: str, expected_version: Optional[int] = None,
                          mutate: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
                          statuses: Optional[List[str]] = None) -> Dict[str, Any]:
    """`counted` = TURUNAN roll `receiving` ber-`grn_id` (+ roll makloon tersimpan), bukan angka ketikan.

    KN-E05 — tanpa `expected_version` dari pemanggil, tulisan tetap dikunci ke versi yang BARU DIBACA;
    kalah balapan → baca ulang & ulangi (mutasi makloon diterapkan ke dokumen terbaru, tak saling timpa)."""
    if expected_version is not None:
        return await _refresh_counted_once(grn, actor_name, expected_version, mutate, statuses)
    for _ in range(6):
        try:
            return await _refresh_counted_once(grn, actor_name, grn.get("version"), mutate, statuses)
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            fresh = await db.goods_receipts.find_one({"id": grn["id"]}, {"_id": 0})
            if not fresh or fresh.get("status") not in (statuses or ["counting"]):
                raise
            grn = fresh
    raise state_changed()


async def _refresh_counted_once(grn: Dict[str, Any], actor_name: str, expected_version: Optional[int],
                                mutate: Optional[Callable[[List[Dict[str, Any]]], None]],
                                statuses: Optional[List[str]]) -> Dict[str, Any]:
    lines = [dict(x) for x in grn.get("lines") or []]
    if mutate:
        mutate(lines)
    from services.receiving_roll_service import roll_di_tugasnya
    rolls, _ = await roll_di_tugasnya(await db.inventory_rolls.find({"grn_id": grn["id"], "status": "receiving"}, {"_id": 0}).to_list(None))  # W2-013
    tol_pct = float(await value_of("receiving.line_qty_tolerance_pct", {"entity_id": grn.get("entity_id") or ""}) or 0)
    for ln in lines:
        c = dict(ln.get("counted") or {})
        mk = list(c.get("makloon_rolls") or [])
        if (ln.get("target") or {}).get("type") == "mko_step":
            qty, n, wt, ids = sum(r["length"] for r in mk), len(mk), sum(r.get("weight_kg") or 0 for r in mk), [r["id"] for r in mk]
        else:
            mine = [r for r in rolls if r.get("grn_line_no") == ln["line_no"]]
            qty = sum(float(r["actual_task_qty"] if r.get("actual_task_qty") is not None
                            else r.get("declared_task_qty") or 0) for r in mine)
            n, wt, ids = len(mine), sum(float(r.get("weight_kg") or 0) for r in mine), [r["id"] for r in mine]
        ln["counted"] = {"qty": round(qty, 2), "rolls": n, "weight_kg": round(wt, 3), "roll_ids": ids,
                         "makloon_rolls": mk}
        if ln.get("expected_rolls"):
            measured = mk if (ln.get("target") or {}).get("type") == "mko_step" else [
                {"id": r["id"], "expected_seq": r.get("grn_expected_seq"), "weight_kg": r.get("weight_kg"),
                 "length": float(r["actual_task_qty"] if r.get("actual_task_qty") is not None
                                 else r.get("declared_task_qty") or 0)}
                for r in rolls if r.get("grn_line_no") == ln["line_no"]]
            ln["expected_rolls"], ln["roll_check"] = roll_check(ln["expected_rolls"], measured,
                                                                (ln.get("target") or {}).get("unit", ""), tol_pct)
    return await cas(grn, statuses or ["counting"], expected_version, {"lines": lines},
                     extra={"$addToSet": {"counted_by": actor_name}})


async def hitung_ulang(grn: Dict[str, Any], actor_name: str) -> Dict[str, Any]:
    """BM-1 — sesudah jawaban "Roll yang tadi" tertulis di rollnya: ringkasannya ikut. Bila Selesai hitung jatuh tepat di antaranya, selisihnya juga dihitung ulang."""
    try:
        return await refresh_counted(grn, actor_name)
    except HTTPException:
        kini = await db.goods_receipts.find_one({"id": grn["id"]}, {"_id": 0}) or {}
        if kini.get("status") != "reconcile":
            raise
    from services.goods_receipt_close_service import compute_recon
    kini = await refresh_counted(kini, actor_name, statuses=["reconcile"])
    lines, discs = await compute_recon(kini)
    return await cas(kini, ["reconcile"], kini["version"], {"lines": lines, "discrepancies": discs})


def _to_unit(length: Optional[float], unit: str, target_unit: str) -> Optional[float]:
    if length is None:
        return None
    u, t = norm_unit(unit), norm_unit(target_unit)
    if u == t or not u:
        return float(length)
    if (u, t) == ("meter", "yard"):
        return round(float(length) / METER_PER_YARD, 2)
    if (u, t) == ("yard", "meter"):
        return round(float(length) * METER_PER_YARD, 2)
    return None


def roll_check(expected: List[Dict[str, Any]], measured: List[Dict[str, Any]], unit: str,
               tol_pct: float = 1.0):
    """Fase 6 — bandingkan roll packing list (diharapkan) dengan roll yang diukur (tertaut lewat `expected_seq`)."""
    by_seq = {m.get("expected_seq"): m for m in measured if m.get("expected_seq")}
    out, diffs, missing = [], [], []
    for r in expected:
        m = by_seq.get(r["seq"])
        exp_len = _to_unit(r.get("length"), r.get("length_unit") or "", unit)
        row = {**{k: v for k, v in r.items() if k not in ("status", "roll_id", "measured", "diff")},
               "status": "counted" if m else "open", "roll_id": (m or {}).get("id", "")}
        if m:
            row["measured"] = round(float(m.get("length") or 0), 2)
            if exp_len is not None:
                row["diff"] = round(row["measured"] - exp_len, 2)
                if abs(row["diff"]) > max(0.5, exp_len * tol_pct / 100.0):   # KN-E20 — dari konfigurasi
                    diffs.append({"seq": r["seq"], "expected": exp_len, "measured": row["measured"], "diff": row["diff"]})
        else:
            missing.append(r["seq"])
        out.append(row)
    extra = len([m for m in measured if not m.get("expected_seq")])
    return out, {"expected": len(expected), "counted": len(expected) - len(missing), "missing": missing,
                 "extra": extra, "diffs": diffs, "unit": unit}


def _check_version(grn: Dict[str, Any], expected_version: Optional[int]) -> None:
    if expected_version is not None and expected_version != grn.get("version"):
        raise state_changed()


def _lot_baris(ln: Dict[str, Any], seq: Optional[int] = None) -> str:
    """BM-1 — lot menurut surat jalan untuk roll yang lotnya tidak diketik: lot roll itu di daftar rollnya, atau lot barisnya. Dulu dikosongkan, lalu saat
    ditutup diisi lot baris pertama."""
    er = next((r for r in ln.get("expected_rolls") or [] if seq is not None and r["seq"] == seq), {})
    return (er.get("lot") or (ln.get("declared") or {}).get("lot") or "").strip()


async def _roll_nomor(grn_id: str, line_no: int, seq: int) -> Optional[Dict[str, Any]]:
    """BM-1 — roll nomor `seq` di surat jalan yang sudah dicatat, dibaca dari rollnya (ringkasan baris baru ditulis sesudahnya). Dipanggil sambil memegang
    kunci nomor itu, jadi yang belum masuk ke tugasnya pasti tertinggal karena server mati: dibuang supaya bisa dicatat ulang."""
    from services.receiving_roll_service import buang_tertinggal, roll_di_tugasnya
    ada, tertinggal = await roll_di_tugasnya(await db.inventory_rolls.find(
        {"grn_id": grn_id, "grn_line_no": line_no, "grn_expected_seq": seq, "status": "receiving"}, {"_id": 0}).to_list(None))
    for r in tertinggal:
        await buang_tertinggal(r)
    return ada[0] if ada else None


async def bereskan_tertinggal(milik: Dict[str, Any]) -> None:
    """BM-1 — sebelum hitungan ditutup: roll yang tertinggal tidak ikut masuk stok, dan jumlah di tugasnya dihitung ulang dari rollnya. Yang baru saja ditulis bisa jadi masih dikerjakan orang lain: ditunggu.
    `milik` = saringan rollnya: satu kedatangan, atau satu tugas (Terima per PO)."""
    from services.receiving_roll_service import buang_tertinggal, hitung_ulang_tugas, roll_di_tugasnya, sudah_lama
    _, sisa = await roll_di_tugasnya(await db.inventory_rolls.find({**milik, "status": "receiving"}, {"_id": 0}).to_list(None))
    if baru := next((r for r in sisa if not sudah_lama(r.get("created_at"))), None):
        raise HTTPException(status_code=409, detail=f"{baru.get('roll_no') or 'Satu roll'} masih sedang dicatat. Tunggu sebentar, lalu coba lagi.")
    for r in sisa:
        await buang_tertinggal(r)
    tugas = {"grn_active_id": milik["grn_id"]} if "grn_id" in milik else {"id": milik["grn_task_id"]}
    for t in await db.wms_tasks.find(tugas, {"_id": 0, "id": 1}).to_list(None):
        await hitung_ulang_tugas(t["id"])


def _sama_ukuran(label: Tuple[Optional[float], float], panjang: Optional[float], kg: Any, persen: float = 0.0) -> Optional[bool]:
    """Ukuran di label = ukuran ini? Panjang dulu, lalu berat; beda paling banyak 0,05 atau `persen` dari labelnya. None = tidak ada yang bisa dibandingkan."""
    if label[0] and panjang:
        return abs(panjang - label[0]) <= max(0.05, label[0] * persen / 100)
    return abs(float(kg) - label[1]) <= max(0.05, label[1] * persen / 100) if label[1] and float(kg or 0) else None


def _ukuran_label(decoded: Dict[str, Any], satuan: str) -> Tuple[Optional[float], float]:
    return _to_unit(decoded.get("length"), decoded.get("length_unit") or "yard", satuan), float(decoded.get("weight_kg") or 0)


def _nomor_cocok(ln: Dict[str, Any], decoded: Dict[str, Any]) -> List[int]:
    """BM-1 — nomor roll di daftar surat jalan yang belum dihitung dan cocok dengan label ini: ukurannya sama, lotnya sama atau salah satunya tidak menulis.
    Lot yang sama didahulukan; yang ukurannya tidak terbaca di surat jalan paling akhir."""
    satuan, lot, out = (ln.get("target") or {}).get("unit") or "", (decoded.get("lot") or "").strip().upper(), []
    label = _ukuran_label(decoded, satuan)
    for r in ln.get("expected_rolls") or []:
        if r.get("status") == "counted" or lot_beda(lot, r.get("lot")):
            continue
        tulis, kg = _to_unit(r.get("length"), r.get("length_unit") or "", satuan), float(r.get("weight_kg") or 0)
        sama = _sama_ukuran(label, tulis, kg)
        if sama or (sama is None and not (tulis or kg)):
            out.append((not (lot and lot == (r.get("lot") or "").strip().upper()), not sama, r["seq"]))
    return [seq for *_, seq in sorted(out)]


async def _roll_sekedatangan(grn: Dict[str, Any], task: Dict[str, Any]) -> List[Dict[str, Any]]:
    from services.receiving_roll_service import roll_di_tugasnya
    return (await roll_di_tugasnya(await db.inventory_rolls.find(
        {"grn_id": grn["id"], "product_id": task["product_id"], "status": "receiving"}, {"_id": 0}).to_list(None)))[0]


def _urut_nomor(r: Dict[str, Any]) -> Tuple[int, str]:
    return r.get("grn_expected_seq") or 10 ** 6, r.get("created_at") or ""


async def _roll_tanpa_label(grn: Dict[str, Any], task: Dict[str, Any], satuan: str, decoded: Dict[str, Any], rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """BM-1 — roll yang sudah diukur TANPA label di kedatangan ini dan cocok dengan label ini, nomor terkecil dulu. Ukuran yang dibandingkan: hasil ukurnya
    (dalam toleransi label), atau yang tertulis di surat jalan untuk nomor itu."""
    from services.receiving_roll_service import toleransi_label
    daftar = {(ln["line_no"], e["seq"]): e for ln in grn.get("lines") or [] for e in ln.get("expected_rolls") or []}
    label, persen = _ukuran_label(decoded, satuan), await toleransi_label(grn.get("entity_id") or "")

    def cocok(r: Dict[str, Any]) -> bool:
        tulis = daftar.get((r.get("grn_line_no"), r.get("grn_expected_seq"))) or {}
        ukur = r.get("actual_task_qty") if norm_unit(satuan) != "kg" else None
        return not r.get("supplier_roll_no") and not lot_beda(decoded.get("lot"), lot_tertulis(r)) and bool(
            _sama_ukuran(label, ukur, r.get("weight_kg"), persen)
            or _sama_ukuran(label, _to_unit(tulis.get("length"), tulis.get("length_unit") or "", satuan), tulis.get("weight_kg")))

    return sorted((r for r in rolls if cocok(r)), key=_urut_nomor)


async def _roll_berlabel(grn: Dict[str, Any], line_no: int, satuan: str, jumlah: float, kg: float, lot: str, actor: Dict[str, Any],
                         rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """BM-1 — kebalikannya: roll yang dicatat DARI LABELNYA, belum diukur, dan cocok dengan yang baru diukur ini. Banyak roll memang sama panjang, jadi hanya yang
    dicatat orang lain, atau roll terakhir yang dicatat orang ini sendiri di baris yang sama."""
    from services.receiving_roll_service import toleransi_label
    persen, saya = await toleransi_label(grn.get("entity_id") or ""), actor.get("id")
    terakhir = max((r for r in rolls if r.get("grn_line_no") == line_no and r.get("created_by") == saya), key=lambda r: r.get("created_at") or "", default={}).get("id")

    def cocok(r: Dict[str, Any]) -> bool:
        label = ((float(r.get("declared_task_qty") or 0) or None) if norm_unit(satuan) != "kg" else None, float(r.get("declared_weight_kg") or 0))
        return bool(r.get("supplier_roll_no") and not r.get("measure_confirmed") and (r.get("created_by") != saya or r["id"] == terakhir)
                    and not lot_beda(lot, lot_tertulis(r)) and _sama_ukuran(label, jumlah if label[0] else None, kg, persen))

    return sorted((r for r in rolls if cocok(r)), key=_urut_nomor)


BERHENTI_TANYA = 2      # "Roll lain" berturut-turut tentang roll miliknya sendiri


def _perlu_ditanya(ada: List[Dict[str, Any]], rolls: List[Dict[str, Any]], ln: Dict[str, Any], jumlah: float, actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """BM-1 — supaya tidak bertanya terus: satu roll ditanyakan paling banyak sekali ke orang yang sama, dan sesudah dua kali berturut-turut menjawab "Roll lain" di baris
    ini, roll miliknya sendiri tidak ditanyakan lagi. Keduanya batal begitu yang tercatat melebihi surat jalan: saat itu roll yang tercatat dua kali pasti kelihatan.
    Surat jalan tanpa jumlah tidak punya pengaman itu, jadi roll miliknya tetap ditanyakan."""
    saya, baris = actor.get("id"), [r for r in rolls if r.get("grn_line_no") == ln["line_no"]]
    batas_roll, batas_qty = int((ln.get("declared") or {}).get("rolls") or 0), float((ln.get("converted") or {}).get("qty") or 0)
    tercatat = sum(float(r["actual_task_qty"] if r.get("actual_task_qty") is not None else r.get("declared_task_qty") or 0) for r in baris)
    if (batas_roll and len(baris) >= batas_roll) or (batas_qty and tercatat + jumlah / 2 > batas_qty):
        return ada
    lain = {r["roll_lain"]["dari"] for r in rolls if r.get("roll_lain") and r.get("created_by") == saya}
    jawaban = [(r["roll_lain"]["at"], r["roll_lain"]["milik_sendiri"]) for r in baris if r.get("roll_lain") and r.get("created_by") == saya]
    jawaban += [(j["at"], False) for r in baris for j in (r.get("label_dilekatkan"), r.get("ukur_dilekatkan")) if j and j.get("by_id") == saya]
    akhir = [sendiri for _, sendiri in sorted(jawaban)[-BERHENTI_TANYA:]]
    berhenti = bool(batas_roll or batas_qty) and len(akhir) == BERHENTI_TANYA and all(akhir)
    return [r for r in ada if r["id"] not in lain and not (berhenti and r.get("created_by") == saya)]


def _tanya_roll_tadi(ada: List[Dict[str, Any]], satuan: str, actor: Dict[str, Any], diukur: bool = False) -> None:
    """BM-1 — 409 `ROLL_TADI`: orangnya yang tahu itu roll yang sama atau bukan; tanpa bertanya, satu roll tercatat dua. `diukur` = yang ditanya baru mengukur, dan rollnya
    sudah dicatat dari labelnya."""
    from services.pdf_resolvers import fmt_num
    if not ada:
        return
    r = ada[0]
    nomor, lot = r.get("grn_expected_seq"), r.get("supplier_lot") or ""
    qty = r.get("actual_task_qty") if r.get("actual_task_qty") is not None else r.get("declared_task_qty")
    sebut = f"{r.get('roll_no')}{f' (roll nomor {nomor})' if nomor else ''}, {fmt_num(qty or 0)} {satuan}{f', lot {lot}' if lot else ''}"
    oleh = f" oleh {r['created_by_name']}" if r.get("created_by") != actor.get("id") and r.get("created_by_name") else ""
    cara = f"dicatat dari labelnya{oleh}" if diukur else f"diukur tanpa label{oleh}"
    tanya = f"{sebut}, sudah {cara}." if len(ada) == 1 else f"Sudah ada {len(ada)} roll seperti ini yang {cara if not oleh else cara[:-len(oleh)]}. Yang pertama {sebut}{oleh}."
    raise tolak(
        "ROLL_TADI", f"{tanya} Ini roll yang tadi, atau roll lain?", roll={"id": r["id"], "roll_no": r.get("roll_no") or "", "nomor": nomor, "lot": lot},
        title="Ukuran ini cocok dengan roll yang sudah dicatat" if diukur else "Label ini cocok dengan roll yang sudah diukur",
        options=[{"key": "roll_tadi", "label": "Roll yang tadi",
                  "description": f"{'Hasil ukurnya dipakai untuk' if diukur else 'Labelnya dilekatkan ke'} {r.get('roll_no')}. Tidak ada roll baru.",
                  "isi": {"roll_tadi": r["id"], "roll_lain": ""}},
                 {"key": "roll_lain", "label": "Roll lain", "description": "Dicatat sebagai roll baru.", "isi": {"roll_tadi": "", "roll_lain": r["id"]}}])


def _jejak_lain(rolls: List[Dict[str, Any]], roll_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Jawaban "Roll lain" disimpan di roll barunya: roll mana yang ditanyakan. Rollnya dibatalkan = jawabannya ikut hilang."""
    if not roll_id:
        return {}
    dari = next((r for r in rolls if r["id"] == roll_id), {})
    return {"roll_lain": {"dari": roll_id, "milik_sendiri": dari.get("created_by") == actor.get("id"), "at": now_iso()}}


def _kunci_roll(grn_id: str, line_no: int, seq: int):
    from services.kunci_pesanan import kunci_pesanan   # BM-1 — dua petugas mencatat roll surat jalan yang sama: yang kedua membaca hasil yang pertama
    return kunci_pesanan(f"roll_sj:{grn_id}:{line_no}:{seq}", "mencatat roll ini", sebutan=f"Roll nomor {seq}" if seq else "Baris ini")


async def scan_label(grn_id: str, line_no: int, body: Any, actor: Dict[str, Any], ctx: EntityContext):
    async with _kunci_roll(grn_id, line_no, 0):      # memindai label dan mengukur tanpa nomor bergantian per baris: yang kedua melihat roll yang pertama
        return await _pindai_label(grn_id, line_no, body, actor, ctx)


async def _pindai_label(grn_id: str, line_no: int, body: Any, actor: Dict[str, Any], ctx: EntityContext):
    from services.receiving_roll_service import resolve_label_input
    grn = await load(grn_id, ctx)
    ln = _count_target(grn, line_no)
    _check_version(grn, body.expected_version)
    if ln["target"]["type"] != "po_task":
        raise HTTPException(status_code=400, detail="Scan label hanya untuk baris PO. Roll makloon dicatat manual.")
    task = await db.wms_tasks.find_one({"id": ln["target"]["task_id"]}, {"_id": 0})
    li = await resolve_label_input(task, body.raw, body.manual)
    if body.roll_tadi:
        return await _lekatkan(grn, ln, task, body.roll_tadi, li, actor)
    sibuk: Optional[HTTPException] = None
    for seq in _nomor_cocok(ln, li["decoded"]):      # rollnya ada di daftar surat jalan: labelnya mengisi nomor itu, bukan menambah roll di luar daftar
        masuk = False
        try:
            async with _kunci_roll(grn_id, line_no, seq):
                masuk = True
                if not await _roll_nomor(grn_id, line_no, seq):
                    return await _catat_label(grn_id, line_no, body, actor, ctx, li, seq)
        except HTTPException as exc:
            if masuk or exc.status_code != 409:
                raise
            sibuk = exc      # nomor itu sedang dikerjakan orang lain; coba nomor lain yang juga cocok
    if sibuk:
        raise sibuk
    return await _catat_label(grn_id, line_no, body, actor, ctx, li, None)


async def _lekatkan(grn: Dict[str, Any], ln: Dict[str, Any], task: Dict[str, Any], roll_id: str, li: Dict[str, Any], actor: Dict[str, Any]):
    """BM-1 — "Roll yang tadi": labelnya dilekatkan ke roll yang sudah diukur, selama roll itu masih tanpa label dan masih cocok."""
    from services.receiving_roll_service import lekatkan_label, wajib_label_baru
    nomor, satuan = (li["decoded"].get("roll_no") or "").strip(), ln["target"].get("unit") or ""
    if not nomor:
        raise HTTPException(status_code=400, detail="Label ini tidak memuat nomor roll. Ketik nomor rollnya dari label.")
    await wajib_label_baru(li["supplier_id"], nomor, li["decoded"].get("lot") or "")
    ada = await _roll_tanpa_label(grn, task, satuan, li["decoded"], await _roll_sekedatangan(grn, task))
    roll = next((r for r in ada if r["id"] == roll_id), None)
    baru = await lekatkan_label(roll, li["decoded"], li["sitem"], li["supplier_id"], actor) if roll else None
    if not baru:      # keburu berlabel atau dibatalkan orang lain: tanyakan roll berikutnya yang cocok, bila ada
        _tanya_roll_tadi([r for r in ada if r["id"] != roll_id], satuan, actor)
        raise HTTPException(status_code=409, detail="Roll itu sudah berlabel atau sudah dibatalkan. Muat ulang, lalu pindai labelnya lagi.")
    return {"roll": baru, "grn": await hitung_ulang(grn, actor["name"])}


async def _catat_label(grn_id: str, line_no: int, body: Any, actor: Dict[str, Any], ctx: EntityContext, li: Dict[str, Any], seq: Optional[int]):
    from services.receiving_roll_service import create_label_roll, undo_receiving_roll, wajib_label_baru
    grn = await load(grn_id, ctx)
    ln = _count_target(grn, line_no)
    task = await db.wms_tasks.find_one({"id": ln["target"]["task_id"]}, {"_id": 0})
    tertulis, nomor, satuan = (li["decoded"].get("lot") or "").strip(), (li["decoded"].get("roll_no") or "").strip(), ln["target"].get("unit") or ""
    rolls = await _roll_sekedatangan(grn, task)
    if nomor and not body.roll_lain:
        await wajib_label_baru(li["supplier_id"], nomor, tertulis)      # label yang sudah tercatat tidak perlu ditanyakan
        panjang, kg = _ukuran_label(li["decoded"], satuan)
        jumlah = kg if norm_unit(satuan) == "kg" else panjang or 0
        _tanya_roll_tadi(_perlu_ditanya(await _roll_tanpa_label(grn, task, satuan, li["decoded"], rolls), rolls, ln, jumlah, actor), satuan, actor)
    decoded = {**li["decoded"], "lot": tertulis or _lot_baris(ln, seq), "lot_tertulis": tertulis}
    res = await create_label_roll(task=task, decoded=decoded, sitem=li["sitem"], product=li["product"],
                                  po=li["po"], sup=li["sup"], supplier_id=li["supplier_id"],
                                  owner_entity_id=li["owner_entity_id"], actor=actor, manual=body.manual,
                                  grn_fields={"grn_id": grn_id, "grn_line_no": line_no, "grn_expected_seq": seq, **_jejak_lain(rolls, body.roll_lain, actor)}, enforce_over_po=False)
    try:
        doc = await refresh_counted(grn, actor["name"])
    except HTTPException:
        await undo_receiving_roll(res["roll"], res["task"])
        raise
    return {"roll": safe_doc(res["roll"]), "grn": doc}


async def add_counted_roll(grn_id: str, line_no: int, body: Any, actor: Dict[str, Any], ctx: EntityContext):
    async with _kunci_roll(grn_id, line_no, body.expected_seq or 0):
        return await _catat_roll(grn_id, line_no, body, actor, ctx)


async def _catat_roll(grn_id: str, line_no: int, body: Any, actor: Dict[str, Any], ctx: EntityContext):
    from services.inbound_complete_service import grade_or_400
    from services.receiving_roll_service import create_counted_roll, konfirmasi_ukuran, satukan, ukuran_hitung, undo_receiving_roll
    grn = await load(grn_id, ctx)
    ln = _count_target(grn, line_no)
    _check_version(grn, body.expected_version)
    if body.roll_tadi and body.satukan_dari:
        baru = await satukan(body.roll_tadi, body.satukan_dari, {"grn_id": grn_id}, actor)
        return {"roll": safe_doc(baru), "grn": await hitung_ulang(grn, actor["name"])}
    grade = grade_or_400(body.grade or "A", "A")
    if body.length <= 0 and body.weight_kg <= 0:
        raise HTTPException(status_code=400, detail="Isi panjang atau berat roll yang dihitung.")
    if body.expected_seq is not None:
        er = next((r for r in ln.get("expected_rolls") or [] if r["seq"] == body.expected_seq), None)
        if not er:
            raise HTTPException(status_code=400, detail=f"Roll packing list #{body.expected_seq} tidak ada di baris {line_no}.")
        po_task = ln["target"]["type"] == "po_task"
        lama = await _roll_nomor(grn_id, line_no, body.expected_seq) if po_task else None
        if lama:
            await refresh_counted(grn, actor["name"])
        if lama or (not po_task and er.get("status") == "counted"):
            raise HTTPException(status_code=409, detail=(f"Roll nomor {body.expected_seq} sudah dicatat{' sebagai ' + lama['roll_no'] if lama else ''}. "
                                                         "Muat ulang untuk melihatnya."))
    if ln["target"]["type"] == "mko_step":
        lot = body.lot.strip()
        if ln.get("role") == "byproduct":
            lot = lot or f"SISA-{ln['target'].get('mko_number', '')}-{ln['target']['step_seq']}"
            if body.length <= 0:
                raise HTTPException(status_code=400, detail="Isi jumlah barang sisa (kolom panjang/qty).")
        elif not lot or body.length <= 0:
            raise HTTPException(status_code=400, detail="Roll makloon wajib punya LOT dan panjang.")
        roll = {"id": new_id("mkr"), "lot": lot, "length": round(body.length, 2),
                "weight_kg": round(body.weight_kg, 3), "grade": grade, "dye_lot": lot,
                "expected_seq": body.expected_seq, "by": actor["name"], "at": now_iso()}

        def _push(lines: List[Dict[str, Any]]) -> None:
            tgt = next(x for x in lines if x["line_no"] == line_no)
            tgt["counted"] = {**tgt["counted"], "makloon_rolls": [*tgt["counted"].get("makloon_rolls", []), roll]}
        return {"roll": roll, "grn": await refresh_counted(grn, actor["name"], mutate=_push)}
    task = await db.wms_tasks.find_one({"id": ln["target"]["task_id"]}, {"_id": 0})
    po = await db.purchase_orders.find_one({"id": task.get("po_id")}, {"_id": 0, "entity_id": 1, "supplier_id": 1,
                                                                       "supplier_name": 1}) or {}
    from services.receiving_uom_service import barang_tugas
    product = await barang_tugas(task)
    satuan, length_unit, rolls = task.get("unit") or "", (body.length_unit or "").strip() or task.get("unit") or "", await _roll_sekedatangan(grn, task)
    if body.expected_seq is None and not body.roll_lain:      # nomornya tidak dipilih: bisa jadi roll ini tadi sudah dicatat dari labelnya
        panjang, berat, jumlah = await ukuran_hitung(task, product, body.length, length_unit, body.weight_kg)
        ada = await _roll_berlabel(grn, line_no, satuan, jumlah, berat, body.lot, actor, rolls)
        if body.roll_tadi:
            roll = next((r for r in ada if r["id"] == body.roll_tadi), None)
            if not roll:
                _tanya_roll_tadi(ada, satuan, actor, diukur=True)
                raise HTTPException(status_code=409, detail="Roll itu sudah diukur atau sudah dibatalkan. Muat ulang, lalu ukur lagi bila perlu.")
            kilo = (roll.get("unit") or "").lower() == "kg"      # berat atau panjang yang tercetak di label dan tidak diukur orangnya tetap dipakai
            baru, _ = await konfirmasi_ukuran(
                roll, task, actor, panjang=None if body.length <= 0 and roll.get("declared_length_label") and not kilo else panjang,
                berat=berat if kilo or body.weight_kg else roll.get("declared_weight_label") or berat, grade=grade, lot=body.lot.strip(),
                jejak={"ukur_dilekatkan": {"by_id": actor.get("id") or "", "by": actor["name"], "at": now_iso()}})
            return {"roll": safe_doc(baru), "grn": await hitung_ulang(grn, actor["name"])}
        _tanya_roll_tadi(_perlu_ditanya(ada, rolls, ln, jumlah, actor), satuan, actor, diukur=True)
    res = await create_counted_roll(
        task=task, product=product, owner_entity_id=po.get("entity_id") or task.get("entity_id"), actor=actor,
        length=body.length, length_unit=length_unit,
        weight_kg=body.weight_kg, lot=body.lot.strip() or _lot_baris(ln, body.expected_seq), grade=grade,
        supplier_id=po.get("supplier_id", ""), supplier_name=po.get("supplier_name", ""),
        extra={"grn_id": grn_id, "grn_line_no": line_no, "grn_expected_seq": body.expected_seq, "lot_tertulis": body.lot.strip(), "diukur": {"panjang": body.length > 0, "berat": body.weight_kg > 0},
               **_jejak_lain(rolls, body.roll_lain, actor)})
    try:
        doc = await refresh_counted(grn, actor["name"])
    except HTTPException:
        await undo_receiving_roll(res["roll"], res["task"])
        raise
    return {"roll": safe_doc(res["roll"]), "grn": doc}


async def delete_roll(grn_id: str, roll_id: str, actor: Dict[str, Any], ctx: EntityContext):
    from services.receiving_roll_service import hitung_ulang_tugas, tugas_roll_batal, undo_receiving_roll
    grn = await load(grn_id, ctx)
    require_status(grn, ["counting"], "Batalkan roll")
    tolak_versi_lama(roll_id)
    roll = await db.inventory_rolls.find_one({"id": roll_id, "grn_id": grn_id}, {"_id": 0})
    if roll:
        if roll.get("status") != "receiving":
            raise HTTPException(status_code=400, detail="Roll sudah masuk stok — tidak bisa dibatalkan di sini.")
        task = await db.wms_tasks.find_one({"id": roll["grn_task_id"]}, {"_id": 0}) or {}
        await undo_receiving_roll(roll, task)
        doc = await refresh_counted(grn, actor["name"])
    elif (tid := await tugas_roll_batal(roll_id)) in {(ln.get("target") or {}).get("task_id") for ln in grn.get("lines") or []} - {None}:
        await hitung_ulang_tugas(tid)      # ditekan lagi sesudah servernya mati di tengah: rollnya sudah terhapus, jumlahnya yang belum ikut
        doc = await refresh_counted(grn, actor["name"])
    else:
        hit = [ln for ln in grn.get("lines") or []
               if any(r["id"] == roll_id for r in (ln.get("counted") or {}).get("makloon_rolls") or [])]
        if not hit:
            raise HTTPException(status_code=404, detail="Roll tidak ditemukan di kedatangan ini.")

        def _pull(lines: List[Dict[str, Any]]) -> None:
            for x in lines:
                c = x.get("counted") or {}
                c["makloon_rolls"] = [r for r in c.get("makloon_rolls") or [] if r["id"] != roll_id]
        doc = await refresh_counted(grn, actor["name"], mutate=_pull)
    await audit(actor["name"], "grn_roll_removed", "goods_receipt", grn_id, {"roll_id": roll_id},
                scope_entity_id=grn["entity_id"])
    return doc


# ── pendukung layar (Fase 3) ─────────────────────────────────────────────────
async def list_partners(partner_type: str, ctx: EntityContext) -> List[Dict[str, Any]]:
    """Mitra yang punya PO/MKO terbuka menunggu barang di badan usaha aktif (langkah 1 wizard)."""
    from routers.purchase_orders import TERMINAL_PO_STATUSES
    # G3-A — orang gudang: dokumen semua PT yang barangnya datang ke gudangnya (`entity_id` = label pemiliknya)
    ent: Any = {"$in": list(ctx.allowed_entity_ids)} if ctx.lintas_pt_gudang else ctx.active_entity_id
    gudang = ctx.warehouse_ids if ctx.lintas_pt_gudang else None
    out: Dict[str, Dict[str, Any]] = {}
    if partner_type == "makloon":
        for o in await db.makloon_orders.find({"entity_id": ent, "status": {"$nin": ["completed", "cancelled"]}},
                                              {"_id": 0, "id": 1, "mko_number": 1, "steps": 1, "entity_id": 1,
                                               "target_warehouse_id": 1}).to_list(1000):
            if gudang is not None and (o.get("target_warehouse_id") or "") not in {"", *gudang}:
                continue
            for s in o.get("steps") or []:
                if s.get("status") == "issued" and s.get("makloon_id"):
                    p = out.setdefault(s["makloon_id"], {"partner_id": s["makloon_id"],
                                                         "partner_name": s.get("makloon_name", ""), "open_docs": []})
                    if not any(d["id"] == o["id"] for d in p["open_docs"]):
                        p["open_docs"].append({"id": o["id"], "number": o.get("mko_number", ""), "entity_id": o.get("entity_id"),
                                               "warehouse_id": o.get("target_warehouse_id", "")})
        return sorted(out.values(), key=lambda x: x["partner_name"])
    po_ids = await db.wms_tasks.distinct("po_id", {"entity_id": ent, "flow_type": "inbound",
                                                   "status": {"$in": ACTIVE_TASK}, "po_id": {"$gt": ""}})
    for po in await db.purchase_orders.find(
            {"id": {"$in": po_ids}, "status": {"$nin": list(TERMINAL_PO_STATUSES)}},
            {"_id": 0, "id": 1, "po_number": 1, "supplier_id": 1, "supplier_name": 1, "warehouse_id": 1,
             "entity_id": 1}).to_list(1000):
        if gudang is not None and (po.get("warehouse_id") or "") not in {"", *gudang}:
            continue
        p = out.setdefault(po["supplier_id"], {"partner_id": po["supplier_id"],
                                               "partner_name": po.get("supplier_name", ""), "open_docs": []})
        p["open_docs"].append({"id": po["id"], "number": po.get("po_number", ""), "entity_id": po.get("entity_id"),
                               "warehouse_id": po.get("warehouse_id", "")})
    return sorted(out.values(), key=lambda x: x["partner_name"])


async def list_rolls(grn_id: str, ctx: EntityContext) -> List[Dict[str, Any]]:
    """Roll yang sudah dihitung di GRN ini (angka hitung fisik — boleh dilihat penghitung)."""
    grn = await load(grn_id, ctx)
    rows = await db.inventory_rolls.find(
        {"grn_id": grn_id}, {"_id": 0, "id": 1, "roll_no": 1, "grn_line_no": 1, "length_initial": 1, "unit": 1,
                             "weight_kg": 1, "lot": 1, "dye_lot": 1, "grade": 1, "status": 1, "scan_source": 1,
                             "supplier_roll_no": 1, "actual_task_qty": 1, "declared_task_qty": 1,
                             "created_at": 1, "grn_task_id": 1}).sort("created_at", 1).to_list(None)
    from services.receiving_roll_service import roll_di_tugasnya
    tertinggal = {r["id"] for r in (await roll_di_tugasnya([r for r in rows if r["status"] == "receiving"]))[1]}      # BM-1 — belum terhitung, jadi tidak tampil
    rows = [{k: v for k, v in r.items() if k != "grn_task_id"} for r in rows if r["id"] not in tertinggal]
    for ln in grn.get("lines") or []:
        for r in (ln.get("counted") or {}).get("makloon_rolls") or []:
            rows.append({"id": r["id"], "roll_no": "", "grn_line_no": ln["line_no"], "length_initial": r["length"],
                         "unit": (ln.get("target") or {}).get("unit", ""), "weight_kg": r.get("weight_kg"),
                         "lot": r["lot"], "dye_lot": r.get("dye_lot", ""), "grade": r["grade"], "status": "makloon",
                         "scan_source": "count", "created_at": r.get("at", "")})
    return rows


async def supplier_variance(ctx: EntityContext, since: str = "") -> List[Dict[str, Any]]:
    """Ringkasan selisih per mitra dari GRN yang DITUTUP: siapa yang sering kirim kurang / diklaim."""
    ents = ctx.allowed_entity_ids if ctx.view_all else [ctx.active_entity_id]
    flt: Dict[str, Any] = {"entity_id": {"$in": ents}, "status": "closed"}
    if since:
        flt["closed_at"] = {"$gte": since}
    from services import location_scope   # FIX-1 (B3b matriks daftar) — petugas berpagar: GRN di lokasi tugasnya saja
    flt = location_scope.narrow("goods_receipts", flt, getattr(ctx, "warehouse_ids", None))
    agg: Dict[str, Dict[str, Any]] = {}
    for g in await db.goods_receipts.find(flt, {"_id": 0}).sort("closed_at", -1).to_list(None):
        a = agg.setdefault(g["partner_id"], {
            "partner_id": g["partner_id"], "partner_name": g["partner_name"], "partner_type": g["partner_type"],
            "grn_count": 0, "lines": 0, "short_lines": 0, "short_qty": 0.0, "rolls_mismatch": 0, "not_arrived": 0,
            "over_remaining": 0, "claims": 0, "grn_with_issue": 0, "last_closed_at": "", "recent": []})
        a["grn_count"] += 1
        a["last_closed_at"] = a["last_closed_at"] or g.get("closed_at", "")
        kinds: List[str] = []
        for ln in g.get("lines") or []:
            if ln.get("is_non_stock"):
                continue
            a["lines"] += 1
            cls = (ln.get("recon") or {}).get("classes") or []
            if "short_vs_dn" in cls or "not_arrived" in cls:
                a["short_lines"] += 1
                a["short_qty"] = round(a["short_qty"] - min(0.0, float((ln.get("recon") or {}).get("diff_qty") or 0)), 2)
            a["rolls_mismatch"] += int("rolls_mismatch" in cls)
            a["not_arrived"] += int("not_arrived" in cls)
            a["over_remaining"] += int("over_remaining" in cls)
            a["claims"] += int(bool(ln.get("claim")))
            kinds += [c for c in cls if c not in ("match", "non_stock", "rejected")]
        if kinds:
            a["grn_with_issue"] += 1
            if len(a["recent"]) < 5:
                a["recent"].append({"id": g["id"], "number": g["number"], "dn_number": (g.get("dn") or {}).get("number", ""),
                                    "closed_at": g.get("closed_at", ""), "kinds": sorted(set(kinds))})
    rows = list(agg.values())
    for r in rows:
        r["issue_rate_pct"] = round(r["grn_with_issue"] / r["grn_count"] * 100, 1) if r["grn_count"] else 0.0
    return sorted(rows, key=lambda r: (-r["issue_rate_pct"], -r["short_qty"]))


async def save_line_to_catalog(grn_id: str, line_no: int, body: Any, actor: Dict[str, Any], ctx: EntityContext):
    """Tawaran (bukan otomatis): simpan nama barang VERSI SUPPLIER di baris SJ ke Katalog Supplier (`supplier_items`)
    agar SJ berikutnya dikenali lewat kode/nama supplier. Warna supplier tetap disinkron lewat ACC R&D/Pustaka Warna."""
    from services import supplier_item_service as sis
    grn = await load(grn_id, ctx)
    ln = _find_line(grn, line_no)
    t = ln.get("target") or {}
    if grn["partner_type"] != "supplier" or t.get("type") != "po_task":
        raise HTTPException(status_code=400, detail="Hanya baris supplier yang sudah punya target tugas PO.")
    sku = body.supplier_sku.strip()
    dup = await db.supplier_items.find_one({"supplier_id": grn["partner_id"], "supplier_sku": sku}, {"_id": 0})
    if dup and dup.get("product_id") == t["product_id"]:
        return {"ok": True, "existing": True, "item": dup}
    color = (ln.get("read") or {}).get("color") or ""
    try:
        item = await sis.create_item({
            "supplier_id": grn["partner_id"], "product_id": t["product_id"], "supplier_sku": sku,
            "supplier_item_name": body.supplier_item_name.strip() or (ln.get("read") or {}).get("description") or "",
            "notes": f"Dari surat jalan {(grn.get('dn') or {}).get('number', '')} ({grn['number']})"
                     + (f" · warna supplier: {color}" if color else "")},
            entity_id=grn["entity_id"], actor=actor["name"])
    except sis.SupplierItemError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await audit(actor["name"], "grn_line_saved_to_catalog", "goods_receipt", grn_id,
                {"line_no": line_no, "supplier_sku": sku, "product_id": t["product_id"]}, scope_entity_id=grn["entity_id"])
    return {"ok": True, "existing": False, "item": safe_doc(item)}
