"""
special_order_phase2.py — Fase 2 Special Order (OD):
  * ACC PELANGGAN atas sample (acc / revisi / tolak + catatan, tanggal, bukti) — riwayat lengkap.
    revisi → sample R&D baru otomatis (spesifikasi diwarisi), OD kembali ke fase Sampling.
  * HARGA FINAL: harga kontrak supplier pemenang + margin (default 30%, bisa diubah Sales) → kunci → Confirmed.
  * PROOFING OTOMATIS: desain dari OD printing di-ACC → Permintaan Sample proofing lahir + notifikasi MD.
Eksklusivitas SKU ditegakkan di `assert_customer_allowed` (dipanggil pembuat SO/POS).
"""
from __future__ import annotations
import logging
from datetime import datetime, timedelta, timezone

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from db import db
from services import pintu_status
from core_utils import new_id, now_iso, parse_decimal, rupiah
from services import storage_service as storage
from services.od_biaya_service import KUNCI as KUNCI_RINCI_BIAYA, biaya_barang, pasti as biaya_pasti
from services import rnd_spec_service as spec_svc
from services import special_order_routing as routing
from services.book_date import tanggal_buku
logger = logging.getLogger(__name__)


DECISIONS = ("acc", "revisi", "tolak")
#: KF-T7 (#8) — dokumen lama `system_settings{scope: "special_order"}.default_margin_pct` (tanpa penulis di aplikasi);
#: isinya dipindah sekali ke `sales.special_order_margin_pct` (`migrasi_margin_lama`) dan tidak dibaca lagi.
SETTINGS_SCOPE = "special_order"
MARKER_MIGRASI_MARGIN = "kft7_margin_pesanan_khusus"


class ODError(ValueError):
    pass


class ODConflict(ODError):
    """Dua pengguna mencatat keputusan bersamaan — 409."""


def _od_request_types(od: Dict[str, Any]) -> List[str]:
    out = [str(t).lower() for t in od.get("request_types") or []]
    for it in od.get("items") or []:
        if it.get("status") == "cancelled":   # FE-01 lanjutan — item batal tidak menentukan jenis uji
            continue
        out += [str(t).lower() for t in it.get("request_types") or []]
    return list(dict.fromkeys(out))


def _label(od: Dict[str, Any]) -> str:
    return f"Pesanan khusus {od.get('number')} · {od.get('customer_name', '')}"


async def default_margin_pct(entity_id: Optional[str] = "") -> float:
    """KF-T7 (#8) — margin bawaan pesanan khusus PT `entity_id`: pengaturan `sales.special_order_margin_pct` (dulu
    dokumen `system_settings{scope: "special_order"}` tanpa penulis + cadangan 30 di kode)."""
    from config_registry import default_of
    from services.nilai_pengaturan import nilai
    try:
        return float(await nilai("sales.special_order_margin_pct", entity_id))
    except (TypeError, ValueError):
        return float(default_of("sales.special_order_margin_pct"))


async def migrasi_margin_lama() -> Dict[str, int]:
    """KF-T7 — sekali jalan (penanda `system_settings{scope: "__migrations__"}.kft7_margin_pesanan_khusus`): bila dokumen
    lama memuat `default_margin_pct`, nilainya disalin ke `sales.special_order_margin_pct` lapisan grup dengan alasan
    "Pindahan dari penyimpanan lama". Dokumen lama tidak dihapus."""
    from services import config_resolver as resolver
    marker = {"scope": "__migrations__"}
    done = await db.system_settings.find_one(marker, {"_id": 0, MARKER_MIGRASI_MARGIN: 1})
    if done and done.get(MARKER_MIGRASI_MARGIN):
        return {"ditulis": 0}
    doc = await db.system_settings.find_one({"scope": SETTINGS_SCOPE}, {"_id": 0, "default_margin_pct": 1}) or {}
    ditulis = 0
    if doc.get("default_margin_pct") is not None:
        try:
            await resolver.set_value("sales.special_order_margin_pct", doc["default_margin_pct"], scope_type="global",
                                     actor="sistem (pindahan KF-T7)", reason="Pindahan dari penyimpanan lama")
        except resolver.ConfigWriteError as exc:
            # Nilai lama tidak sah (mis. di luar 0–500 %): server tetap menyala, penanda TIDAK dipasang supaya pemilik
            # melihat peringatan ini dan memutuskan nilainya di Pengaturan.
            logger.warning("[KF-T7] margin pesanan khusus lama %r tidak dipindah: %s", doc["default_margin_pct"], exc)
            return {"ditulis": 0}
        ditulis = 1
        logger.warning("[KF-T7] margin bawaan pesanan khusus lama (%s %%) dipindah ke Pengaturan",
                       doc["default_margin_pct"])
    await db.system_settings.update_one(marker, {"$set": {MARKER_MIGRASI_MARGIN: now_iso()}}, upsert=True)
    return {"ditulis": ditulis}


# ─── Sample pemenang / desain ACC ─────────────────────────────────────────────
async def _decided_samples(od: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Sample yang sudah diputus — HANYA bila sample TERAKHIR (revisi terbaru) juga sudah diputus."""
    ids = od.get("sample_ids") or []
    if not ids:
        return []
    rows = await db.md_samples.find({"id": {"$in": ids}, "status": {"$ne": "cancelled"}},
                                    {"_id": 0, "id": 1, "number": 1, "status": 1, "sample_types": 1,
                                     "decision": 1, "delivered_at": 1, "created_at": 1}).to_list(50)
    rows.sort(key=lambda r: r.get("created_at") or "")
    if rows and rows[-1].get("status") != "decided":
        return []
    return [r for r in rows if r.get("status") == "decided"]


async def _design_of(od: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not od.get("design_request_id"):
        return None
    req = await db.design_requests.find_one({"id": od["design_request_id"]}, {"_id": 0, "design_id": 1})
    if not req or not req.get("design_id"):
        return None
    return await db.design_gallery.find_one({"id": req["design_id"]}, {"_id": 0, "id": 1, "code": 1, "status": 1, "version": 1, "approved_at": 1})


# L03 LN-031 — objek keputusan pelanggan dibedakan dari ACC internal PIC desain.
DECISION_OBJECT_LABEL = {"proofing": "Proofing kain (printing)", "sample": "Sample labdip/handfeel",
                         "design": "Desain (ACC PIC)"}


def decision_object(ready: Dict[str, Any]) -> str:
    s = ready.get("sample") or {}
    if s:
        return "proofing" if "proofing" in [str(t).lower() for t in s.get("sample_types") or []] else "sample"
    return "design"


async def review_ready(od: Dict[str, Any]) -> Dict[str, Any]:
    """Apakah OD sudah punya hasil yang bisa dimintakan ACC pelanggan + dasar keputusannya.
    L03 LN-031/LN-032 — printing: selama proofing kain masih berjalan, ACC desain PIC belum
    menjadi dasar keputusan pelanggan (proofing tidak boleh dilewati)."""
    decided = await _decided_samples(od)
    design = await _design_of(od)
    design_ok = bool(design and design.get("status") in ("approved", "final_submitted", "active"))
    proj = {"_id": 0, "id": 1, "number": 1, "status": 1, "sample_types": 1, "decision": 1, "delivered_at": 1,
            "created_at": 1, "design_id": 1, "design_version": 1, "proofing_round": 1, "special_order_item_id": 1}
    linked = await db.md_samples.find({"$or": [{"special_order_id": od.get("id")}, {"id": {"$in": od.get("sample_ids") or []}}],
                                       "status": {"$ne": "cancelled"}}, proj).sort("created_at", 1).to_list(None)
    proofs = [p for p in linked if "proofing" in (p.get("sample_types") or [])]
    seen: Dict[str, int] = {}
    rounds = []
    for p in proofs:
        key = p.get("special_order_item_id") or p.get("design_id") or ""
        seen[key] = seen.get(key, 0) + 1
        rounds.append({"round": p.get("proofing_round") or seen[key], "number": p.get("number", ""),
                       "status": p.get("status", ""), "item_id": p.get("special_order_item_id", ""),
                       "design_id": p.get("design_id", ""), "design_version": p.get("design_version")})
    # L03 LN-032 — sample/proofing yang masih berjalan (termasuk ronde revisi) menahan keputusan pelanggan.
    open_s = [p for p in linked if p.get("status") != "decided"]
    if open_s:
        obj = "proofing" if any("proofing" in (p.get("sample_types") or []) for p in open_s) else "sample"
        return {"ready": False, "sample": None, "design": None, "samples_decided": len(decided),
                "object": obj, "object_label": DECISION_OBJECT_LABEL[obj],
                "waiting_for": [p.get("number", "") for p in open_s], "proofing_rounds": rounds}
    if not decided and proofs:
        decided = proofs
    latest = decided[-1] if decided else None
    out = {"ready": bool(decided) or design_ok, "sample": latest, "design": design if design_ok else None,
           "samples_decided": len(decided), "proofing_rounds": rounds,
           # 23 Okt — OD multi-item: SEMUA sample yang diputus jadi dasar keputusan pelanggan (dulu layar hanya
           # menyebut sample terakhir, mis. proofing item 1, sementara labdip item 2 tak tersebut).
           "samples": [{"number": s.get("number", ""), "sample_types": s.get("sample_types") or [],
                        "supplier_name": (s.get("decision") or {}).get("supplier_name", ""),
                        "item_id": s.get("special_order_item_id", "")} for s in decided]}
    out["object"] = decision_object(out) if out["ready"] else ""
    out["object_label"] = DECISION_OBJECT_LABEL.get(out["object"], "")
    return out


# ─── Keputusan pelanggan ──────────────────────────────────────────────────────
async def customer_decide(od: Dict[str, Any], payload: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    # L03 LN-032 — kunci per OD selama keputusan diproses: dua Sales serentak tidak membuat dua ronde/efek ganda.
    token = new_id("odlk")
    stale = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
    claim = await db.special_orders.update_one(
        {"id": od["id"], "$or": [{"decision_lock": {"$in": [None, ""]}}, {"decision_lock_at": {"$lt": stale}}]},
        {"$set": {"decision_lock": token, "decision_lock_at": now_iso()}})
    if claim.modified_count == 0:
        raise ODConflict("Keputusan pelanggan sedang dicatat pengguna lain — muat ulang.")
    try:
        fresh = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}) or od
        return await _customer_decide(fresh, payload, actor, entity_id)
    finally:
        await db.special_orders.update_one({"id": od["id"], "decision_lock": token}, {"$set": {"decision_lock": ""}})


async def _customer_decide(od: Dict[str, Any], payload: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    decision = str(payload.get("decision") or "").strip().lower()
    if decision not in DECISIONS:
        raise ODError("Keputusan pelanggan harus salah satu: acc / revisi / tolak.")
    if od.get("status") in ("draft", "pending_approval", "cancelled"):
        raise ODError("OD belum disetujui internal — belum ada sample untuk dimintakan ACC pelanggan.")
    if (od.get("pricing") or {}).get("locked"):
        raise ODError("Harga sudah dikunci — keputusan pelanggan tidak bisa diubah lagi (buka kunci oleh admin dulu).")
    ready = await review_ready(od)
    if not ready["ready"]:
        raise ODError("Belum ada sample yang diputus (pemenang) atau desain ACC — pelanggan belum bisa memberi keputusan.")
    if decision == "acc" and od.get("customer_decision") == "acc":
        raise ODError("Pelanggan sudah ACC — keputusan tidak dicatat dua kali.")
    note = (payload.get("note") or "").strip()
    if decision in ("revisi", "tolak") and not note:
        raise ODError("Catatan pelanggan wajib diisi untuk revisi / tolak (apa yang kurang).")
    at = (str(payload.get("decided_at") or "")[:10]) or tanggal_buku()   # hari ini WIB (dulu tanggal UTC)
    obj = decision_object(ready)
    entry = {
        "id": new_id("odcd"), "decision": decision, "note": note, "decided_at": at,
        "object": obj, "object_label": DECISION_OBJECT_LABEL[obj],
        "recorded_by": actor.get("name", ""), "recorded_at": now_iso(),
        "sample_id": (ready["sample"] or {}).get("id", ""), "sample_number": (ready["sample"] or {}).get("number", ""),
        "design_id": (ready["design"] or {}).get("id", ""), "design_code": (ready["design"] or {}).get("code", ""),
        "evidence": [], "contact_name": (payload.get("contact_name") or "").strip(),
    }
    sets: Dict[str, Any] = {"customer_decision": decision, "customer_decision_at": at, "customer_decision_note": note,
                            "updated_at": now_iso()}
    history_note = f"Pelanggan {decision.upper()} {entry['object_label']}" + (f" — {note}" if note else "")
    if decision == "revisi":
        new_sample = await _spawn_revision_sample(od, actor, entity_id, note, ready)
        entry["revision_sample_id"] = new_sample.get("id", "")
        entry["revision_sample_number"] = new_sample.get("number", "")
        sets["customer_decision"] = ""   # OD kembali ke sampling; keputusan hidup hanya di riwayat
        await db.special_orders.update_one({"id": od["id"]}, {"$push": {"sample_ids": new_sample["id"], "sample_numbers": new_sample.get("number", "")}})
    if decision == "tolak":
        sets.update({"status": "cancelled", "cancelled_at": now_iso(), "cancelled_by": actor.get("email", actor.get("name", "")),
                     "reject_reason": f"Ditolak pelanggan: {note}"})
    await pintu_status.tulis("special_orders", {"id": od["id"]}, {
        "$set": sets,
        "$push": {"customer_decisions": entry,
                  "status_history": {"status": sets.get("status", od.get("status")), "timestamp": now_iso(),
                                     "user": actor.get("email", ""), "note": history_note}}}, aktor=actor, catatan=history_note,
        # G2-C — ACC/tolak hanya dari status yang tadi diperiksa; revisi sudah melahirkan sample-nya, jadi tetap dicatat.
        **({} if decision == "revisi" else {"hanya_dari": od.get("status")}))
    return entry


async def _spawn_revision_sample(od: Dict[str, Any], actor: Dict[str, Any], entity_id: str, note: str,
                                 ready: Dict[str, Any]) -> Dict[str, Any]:
    prev = ready.get("sample") or {}
    row = await db.md_samples.find_one({"id": prev.get("id")}, {"_id": 0}) if prev.get("id") else None
    row = row or {}
    req_types = _od_request_types(od)
    # Ronde berikut mengikuti jenis uji ronde sebelumnya. Printing tanpa riwayat → proofing (bukan labdip).
    types = [t for t in (prev.get("sample_types") or []) if t] or \
            (["proofing"] if "printing" in req_types else [t for t in req_types if t in ("labdip", "handfeel")] or ["labdip"])
    proofing = "proofing" in types
    spec_id = row.get("spec_id") or od.get("spec_id") or ""
    if not spec_id:
        spec_doc = await spec_svc.create_spec(await routing.spec_dari_pesanan(od, types), entity_id=entity_id, actor=actor.get("name", ""))
        spec_id = spec_doc["id"]
        await db.special_orders.update_one({"id": od["id"]}, {"$set": {"spec_id": spec_id}})
    # M13 — item OD yang sedang direvisi (multi-item), cadangan `custom_item` (item pertama / OD lama).
    od_item = next((i for i in (od.get("items") or []) if row.get("special_order_item_id")
                    and i.get("id") == row.get("special_order_item_id")), None)
    item = od_item or od.get("custom_item") or {}
    rev_no = len([d for d in (od.get("customer_decisions") or []) if d.get("decision") == "revisi"]) + 1
    design = ready.get("design") or {}
    # Reproofing memakai artwork sama dengan ronde sebelumnya; ganti motif = permintaan baru.
    art_id = row.get("design_id") or design.get("id") or ""
    art_ver = row.get("design_version") if row.get("design_id") else design.get("version")
    # Nomor ronde dihitung per item/artwork (OD multi-item tidak saling melanjutkan nomor).
    scope_q = {"special_order_item_id": row["special_order_item_id"]} if row.get("special_order_item_id") else {"design_id": art_id}
    p_round = (await db.md_samples.count_documents({"special_order_id": od["id"], "sample_types": "proofing",
                                                    "status": {"$ne": "cancelled"}, **scope_q}) + 1) if proofing else None
    label = f"reproofing ronde {p_round}" if proofing else f"revisi pelanggan #{rev_no}"
    # G1-A — isi (catatan, warna item atau cadangan warna pesanan lama, foto) dari satu penyusun yang sama dengan sample pertama.
    sample = await routing.buat_sample(od, od_item, {
        "spec_id": spec_id, "sample_types": types,
        "title": f"{od.get('title') or item.get('description') or 'Sample'} — {label}",
        **({"design_id": art_id, "design_version": art_ver} if (proofing and art_id) else {}),
    }, entity_id=entity_id, actor=actor.get("name", ""),
        awalan=f"{label.upper()} atas {prev.get('number') or 'sample'}: {note}.",
        cap={**({"proofing_round": p_round} if proofing else {}),
             "special_order_item_id": row.get("special_order_item_id", ""),
             "revision_of_sample_id": prev.get("id", ""), "customer_revision_note": note})
    try:
        from services import notification_service as notif
        await notif.create_addressed(roles=("md", "manager"), entity_id=entity_id, notif_type="special_order_revision",
                                     title=f"Revisi pelanggan · {od.get('number')} → sample {sample.get('number')}",
                                     body=note[:200], severity="warning", link="rnd-samples", ref=sample["id"])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[_spawn_revision_sample] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return sample


async def add_evidence(od: Dict[str, Any], decision_id: str, actor: str, filename: str, content_type: str, data: bytes,
                       caption: str = "") -> Dict[str, Any]:
    entries = od.get("customer_decisions") or []
    target = next((d for d in entries if d.get("id") == decision_id), None) if decision_id else (entries[-1] if entries else None)
    if not target:
        raise ODError("Belum ada keputusan pelanggan yang bisa dilampiri bukti.")
    ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    path = storage.build_path("special_orders", storage.ext_of(filename))
    await storage.put_object(path, data, ct)
    meta = {"id": new_id("odev"), "filename": filename, "content_type": ct, "size": len(data), "path": path,
            "caption": caption, "uploaded_by": actor, "uploaded_at": now_iso()}
    await db.special_orders.update_one({"id": od["id"], "customer_decisions.id": target["id"]},
                                       {"$push": {"customer_decisions.$.evidence": meta}, "$set": {"updated_at": now_iso()}})
    return meta


async def evidence_bytes(od: Dict[str, Any], file_id: str):
    for d in od.get("customer_decisions") or []:
        for f in d.get("evidence") or []:
            if f.get("id") == file_id:
                data = await storage.get_object(f["path"])
                if isinstance(data, tuple):
                    data = data[0]
                return data, f.get("content_type", "application/octet-stream")
    raise ODError("Bukti tidak ditemukan.")


# ─── FE-01 — harga per item untuk OD multi-produk ─────────────────────────────
async def multi_item_min() -> int:
    """KF-T7 (#9) — jumlah barang minimum pesanan khusus "multi-barang": `sales.special_order_multi_item_min` (grup;
    dulu konstanta 2). Dikirim ke `is_multi_item`."""
    from services.nilai_pengaturan import nilai
    return int(await nilai("sales.special_order_multi_item_min"))


PRICE_LINE_KEYS = ("key", "item_id", "line_no", "description", "product_id", "product_sku", "product_name",
                   "quantity", "unit", "base_unit", "unit_factor", "cost_price", "margin_pct", "final_unit_price",
                   "price_per_unit", "total", "supplier_id", "supplier_name", "contract_number", "contract_id",
                   "sample_number",
                   # UAT 24 Okt (P2) — asal-usul harga (SO-12): Grade A induk / PIC / usulan kontrak+margin.
                   "basis", "basis_label", "basis_note", "ref_sku", "ref_product_id", "ref_price", "ref_unit",
                   "pic_unit_price", "comparator_unit_price", "margin_actual_pct", "loss", "has_parent",
                   # G1-H (X1-04) — biaya jalur makloon = bahan + jasa; `cost_incomplete` = baru sebagian yang diketahui.
                   *KUNCI_RINCI_BIAYA)


def is_multi_item(od: Dict[str, Any], min_items: int) -> bool:
    """OD ≥ `min_items` item (pengaturan, bawaan 2 — `multi_item_min`) memakai harga per item. OD lama / satu item tetap
    jalur header (custom_item = item itu). Dihitung dari SEMUA item (termasuk yang dibatalkan): membatalkan satu item
    tidak mengubah jalur harga OD."""
    return len(od.get("items") or []) >= int(min_items)


def _clean_margins(item_margins: Optional[Dict[str, Any]]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for k, v in (item_margins or {}).items():
        if v in (None, ""):
            continue
        try:
            m = float(parse_decimal(v, 2))
        except (TypeError, ValueError) as exc:
            raise ODError(f"Margin item tidak valid: {v}") from exc
        if m < 0 or m > 500:
            raise ODError("Margin harus 0–500%.")
        out[str(k)] = m
    return out


def _pic_prices(od: Dict[str, Any], item_prices: Optional[Dict[str, Any]]) -> Dict[str, float]:
    """Harga PIC per satuan item: yang tersimpan (`pricing_input`) ditimpa isian terbaru."""
    from services import od_pricing_service as odp
    try:
        saved = odp.clean_prices((od.get("pricing_input") or {}).get("item_prices"))
        return {**saved, **odp.clean_prices(item_prices)}
    except odp.NegoError as exc:
        raise ODError(str(exc)) from exc


async def item_price_lines(od: Dict[str, Any], margin: float, item_margins: Optional[Dict[str, Any]] = None,
                           item_prices: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Rincian harga dari SATU sumber per item — keputusan sample item itu (`ful.needs`: produk hasil, harga kontrak
    per satuan dasar produk) × qty/satuan item. Harga per satuan item = harga final × faktor satuan, persis cara
    `create_order`; total OD = jumlah rincian. Item yang belum siap tidak dibuang — ditandai dengan alasannya.
    UAT 24 Okt (P2, SO-12) — harga final = Grade A induk (item ber-induk) / harga PIC (tanpa induk); kontrak × margin
    tinggal pembanding (`comparator_unit_price`) dan usulan bila PIC belum mengisi."""
    from services import special_order_fulfillment as ful
    from services import od_pricing_service as odp
    from services.uom_service import load_fixed_factors, to_base
    margins = _clean_margins(item_margins)
    pics = _pic_prices(od, item_prices)
    factors = await load_fixed_factors()
    lines: List[Dict[str, Any]] = []
    blockers: List[str] = []
    for n in await ful.needs(od):
        m = margins.get(n["item_id"], float(margin))
        why: List[str] = []
        prod = await db.products.find_one({"id": n["product_id"]}, {"_id": 0}) if n.get("product_id") else None
        biaya = await biaya_barang(n, prod, od.get("entity_id") or "")
        cost = biaya["cost_price"]
        if not prod:
            why.append(f"produk hasil sample {n.get('sample_number') or 'item ini'} belum lahir — MD/R&D lengkapi "
                       "spesifikasi (gramasi, lebar) di sample itu lalu ACC spesifikasi")
        if float(n.get("cost_price") or 0) <= 0:
            why.append("harga kontrak supplier item ini belum ada")
        factor = 0.0
        if prod:
            try:
                factor = to_base(prod, 1.0, n["unit"], factors, precision=6)
            except HTTPException as exc:
                why.append(f"satuan {n['unit']} tidak bisa dikonversi ke {prod.get('base_unit')}: {exc.detail}")
        basis = await odp.line_basis(od, odp.item_of(od, n["item_id"]), prod, cost=cost, margin=m, factor=factor,
                                     factors=factors, pic_unit_price=pics.get(n["item_id"]),
                                     cost_incomplete=biaya["cost_incomplete"])
        final_base = basis["final_unit_price"]
        if biaya["cost_incomplete"] and final_base <= 0:
            why.append("biaya barangnya belum lengkap, jadi harga jualnya diisi PIC Special Order")
        per_unit = round(final_base * factor, 2) if factor else 0.0
        qty = float(n.get("quantity") or 0)
        line = {"key": n["key"], "item_id": n["item_id"], "line_no": n.get("line_no"), "description": n.get("description", ""),
                "product_id": n.get("product_id", ""), "product_sku": n.get("product_sku", ""),
                "product_name": n.get("product_name", ""), "quantity": qty, "unit": n.get("unit") or "meter",
                "base_unit": (prod or {}).get("base_unit", ""), "unit_factor": factor, "cost_price": cost, "margin_pct": m,
                "final_unit_price": final_base, "price_per_unit": per_unit, "total": round(per_unit * qty, 2),
                "supplier_id": n.get("supplier_id", ""), "supplier_name": n.get("supplier_name", ""),
                "contract_number": n.get("contract_number", ""), "contract_id": n.get("contract_id", ""),
                "sample_number": n.get("sample_number", ""),
                **{k: basis.get(k) for k in ("basis", "basis_label", "basis_note", "ref_sku", "ref_product_id", "ref_price",
                                             "ref_unit", "pic_unit_price", "comparator_unit_price", "margin_actual_pct",
                                             "loss", "has_parent", "needs_pic")},
                **{k: biaya[k] for k in KUNCI_RINCI_BIAYA}, "ready": not why, "blockers": why}
        if why:
            blockers.append(f"Item {line['line_no']} ({line['description']}): " + "; ".join(why))
        lines.append(line)
    if not lines:
        blockers.append("Pesanan khusus belum punya item.")
    units = {ln["unit"] for ln in lines}
    one_unit = len(units) == 1
    return {"mode": "items", "items": lines, "item_count": len(lines), "total": round(sum(ln["total"] for ln in lines), 2),
            "ready": not blockers, "blockers": blockers, "needs_pic": any(ln.get("needs_pic") for ln in lines),
            "loss": any(ln.get("loss") for ln in lines),
            # header hanya AGREGAT rincian (bukan sumber harga kedua); qty dijumlah hanya bila satuannya sama
            "quantity": round(sum(ln["quantity"] for ln in lines), 3) if one_unit else 0.0,
            "unit": next(iter(units)) if one_unit else "",
            "target_total": round(sum(float(i.get("subtotal") or 0) for i in od.get("items") or []
                                      if i.get("status") != "cancelled"), 2)}


async def _items_preview(od: Dict[str, Any], margin_pct: Optional[float], item_margins: Optional[Dict[str, Any]],
                         item_prices: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    saved = od.get("pricing") or {}
    meta = {"default_margin_pct": await default_margin_pct(od.get("entity_id")), "customer_decision": od.get("customer_decision", "")}
    if saved.get("locked") and saved.get("mode") == "items":
        return {**saved, **meta, "ready": True, "blockers": []}
    margin = float(margin_pct) if margin_pct is not None else \
        float(saved.get("margin_pct") if saved.get("margin_pct") is not None else meta["default_margin_pct"])
    res = await item_price_lines(od, margin, item_margins, item_prices)
    if saved.get("locked"):   # dikunci sebelum FE-01 dengan format satu produk — tidak boleh dipakai untuk SO
        res["blockers"] = ["Harga dikunci dengan format lama (satu produk) — admin perlu membuka kunci lalu kunci ulang."] + res["blockers"]
        res["ready"] = False
    return {**res, **meta, "margin_pct": margin, "cost_price": 0.0, "final_unit_price": 0.0, "product_id": "",
            "product_sku": "", "supplier_id": "", "supplier_name": "", "contract_number": "", "sample_number": "",
            "locked": bool(saved.get("locked")), "legacy_locked": bool(saved.get("locked")),
            "locked_by": saved.get("locked_by", ""), "locked_at": saved.get("locked_at", ""),
            "unlocked_by": saved.get("unlocked_by", ""), "unlocked_at": saved.get("unlocked_at", ""),
            "unlock_reason": saved.get("unlock_reason", "")}


async def _sync_item_skus(od: Dict[str, Any], pricing: Dict[str, Any]) -> None:
    """Setiap SKU hasil item → katalog eksklusif pelanggan. Harga jual/pokok master hanya ditulis bila SKU itu
    punya SATU harga di OD ini (dua item SKU sama dengan harga berbeda: harga tetap per baris SO)."""
    by_pid: Dict[str, List[Dict[str, Any]]] = {}
    for ln in pricing.get("items") or []:
        if ln.get("product_id"):
            by_pid.setdefault(ln["product_id"], []).append(ln)
    for pid, rows in by_pid.items():
        upd: Dict[str, Any] = {"exclusive_customer_id": od.get("customer_id", ""), "exclusive_customer_name": od.get("customer_name", ""),
                               "special_order_id": od["id"], "special_order_number": od.get("number", ""), "updated_at": now_iso()}
        prices = {r["final_unit_price"] for r in rows}
        costs = {r["cost_price"] for r in rows}
        if len(prices) == 1:
            upd["price"] = next(iter(prices))
        if len(costs) == 1 and all(biaya_pasti(r) for r in rows):   # biaya separuh atau perkiraan bukan harga pokok
            upd["harga_pokok"] = next(iter(costs))
        await db.products.update_one({"id": pid}, {"$set": upd})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"pricing.sku_synced": True}})


def _assert_pic(lines: List[Dict[str, Any]], payload: Dict[str, Any]) -> None:
    """UAT 24 Okt (P2.0) — item tanpa induk: harganya keputusan PIC Special Order (`od_pricing.set_price`). Pengunci
    yang memegang hak itu mengonfirmasi usulan (kontrak + margin) atau isian harganya; yang tidak, ditolak."""
    need = [ln for ln in lines if ln.get("basis") == "cost_margin"]   # harga PIC tersimpan = sudah diputus PIC
    if need and not payload.get("_may_set_price"):
        names = ", ".join(f"item {ln.get('line_no') or 1}" for ln in need)
        raise ODError(f"Harga {names} (tanpa induk) ditentukan PIC Special Order — minta PIC mengisi/mengunci harga.")


def _pic_input_set(od: Dict[str, Any], payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    if not payload.get("_may_set_price"):
        return {}
    prices = _pic_prices(od, payload.get("item_prices"))
    unit = payload.get("unit_price") or (od.get("pricing_input") or {}).get("unit_price")
    if not prices and not unit:
        return {}
    return {"pricing_input": {"item_prices": prices, "unit_price": float(unit) if unit else None,
                              "by": actor.get("name", ""), "at": now_iso()}}


async def _lock_items(od: Dict[str, Any], margin: Optional[float], payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    base_margin = margin if margin is not None else await default_margin_pct(od.get("entity_id"))
    res = await item_price_lines(od, base_margin, payload.get("item_margins"), payload.get("item_prices"))
    if not res["ready"]:
        raise ODError("Harga belum bisa dikunci — semua item harus siap; tidak ada item yang dihilangkan dari SO. "
                      + " | ".join(res["blockers"]))
    _assert_pic(res["items"], payload)
    items = [{k: ln[k] for k in PRICE_LINE_KEYS} for ln in res["items"]]
    pricing = {"mode": "items", "items": items, "item_count": len(items), "total": res["total"], "margin_pct": base_margin,
               "quantity": res["quantity"], "unit": res["unit"], "cost_price": 0.0, "final_unit_price": 0.0,
               "product_id": "", "product_sku": "", "supplier_id": "", "supplier_name": "", "contract_number": "",
               "sample_number": "", "locked": True, "locked_by": actor.get("name", ""), "locked_at": now_iso(),
               "note": (payload.get("note") or "").strip(), "sku_synced": False,
               "loss": any(ln.get("loss") for ln in items)}
    from services import atomic_claim as _saga
    await _saga.claim("special_orders", od["id"], "lock_price",
                      precondition={"price_locked": {"$ne": True}}, actor=actor.get("name", ""))
    _res = await db.special_orders.update_one({"id": od["id"], "price_locked": {"$ne": True}}, {
        **_saga.finish_set({"pricing": pricing, "final_price": None, "total_amount": pricing["total"],
                            "price_locked": True, "updated_at": now_iso(),
                            **_pic_input_set(od, payload, actor)}),
        "$push": {"status_history": {"status": od.get("status"), "timestamp": now_iso(), "user": actor.get("email", ""),
                                     "note": f"Harga final per item dikunci: {len(items)} item · total {rupiah(pricing['total'])} "
                                             f"({', '.join(sorted({ln.get('basis_label') or '' for ln in items} - {''}))})"}}})
    if _res.matched_count == 0:
        raise ODError("Harga OD ini baru saja dikunci oleh pihak lain. Muat ulang.")
    await _sync_item_skus(od, pricing)
    return pricing


# ─── FE-01 lanjutan — batal satu item OD ─────────────────────────────────────
CANCEL_ITEM_BLOCKED = ("cancelled", "shipped", "done")


def check_item_cancellable(od: Dict[str, Any], item_id: str) -> Dict[str, Any]:
    """Aturan batal per item (keputusan owner 2026-10-21; default dipilih implementer):
    * OD belum batal/terkirim/selesai; boleh sesudah SO (keputusan owner lanjutan) — syarat baris SO
      diperiksa terpisah oleh `so_line_cancel_service.check`;
    * item ada & masih aktif; harus tersisa ≥1 item aktif lain (semua batal = batalkan OD)."""
    if od.get("status") in CANCEL_ITEM_BLOCKED:
        raise ODError(f"Pesanan khusus berstatus {od.get('status')} — item tidak bisa dibatalkan.")
    items = od.get("items") or []
    item = next((i for i in items if i.get("id") == item_id), None)
    if not item:
        raise ODError("Item tidak ditemukan pada Pesanan Khusus ini.")
    if item.get("status") == "cancelled":
        raise ODConflict("Item ini sudah dibatalkan.")
    if not [i for i in items if i.get("id") != item_id and i.get("status") != "cancelled"]:
        raise ODError("Ini item aktif terakhir — batalkan seluruh Pesanan Khusus, bukan per item.")
    return item


def after_item_cancel_sets(od: Dict[str, Any], item_id: str) -> Dict[str, Any]:
    """Field header yang dihitung ulang sesudah satu item batal: target total, ringkasan item pertama,
    dan rincian harga terkunci (baris item batal dibuang; harga item lain TIDAK berubah)."""
    rest = [i for i in od.get("items") or [] if i.get("id") != item_id and i.get("status") != "cancelled"]
    first = rest[0]
    ci = dict(od.get("custom_item") or {})
    ci.update({"quantity": first.get("quantity"), "unit": first.get("unit"), "target_price": first.get("target_price")})
    sets: Dict[str, Any] = {"custom_item": ci}
    pr = od.get("pricing") or {}
    if pr.get("locked") and pr.get("mode") == "items":
        lines = [ln for ln in pr.get("items") or [] if ln.get("item_id") != item_id]
        units = {ln.get("unit") for ln in lines}
        one_unit = len(units) == 1
        total = round(sum(float(ln.get("total") or 0) for ln in lines), 2)
        sets.update({"pricing.items": lines, "pricing.item_count": len(lines), "pricing.total": total,
                     "pricing.quantity": round(sum(float(ln.get("quantity") or 0) for ln in lines), 3) if one_unit else 0.0,
                     "pricing.unit": next(iter(units)) if one_unit else "", "total_amount": total})
    else:
        sets["total_amount"] = round(sum(float(i.get("subtotal") or 0) for i in rest), 2)
    return sets


# ─── Harga final ──────────────────────────────────────────────────────────────
async def pricing_preview(od: Dict[str, Any], margin_pct: Optional[float] = None,
                          item_margins: Optional[Dict[str, Any]] = None, item_prices: Optional[Dict[str, Any]] = None,
                          unit_price: Optional[float] = None) -> Dict[str, Any]:
    """`item_prices` (multi-item) / `unit_price` (satu item) = harga PIC per SATUAN ITEM untuk item tanpa induk."""
    if is_multi_item(od, await multi_item_min()):
        return await _items_preview(od, margin_pct, item_margins, item_prices)
    decided = await _decided_samples(od)
    winner = decided[-1] if decided else None
    dec = (winner or {}).get("decision") or {}
    cost = float(dec.get("price") or 0)
    saved = od.get("pricing") or {}
    if saved.get("locked"):
        if not saved.get("base_unit"):   # G1-H — biaya tersimpan per satuan dasar; harga lama belum menyimpan satuannya
            p = await db.products.find_one({"id": saved.get("product_id") or ""}, {"_id": 0, "base_unit": 1}) or {}
            saved = {**saved, "base_unit": p.get("base_unit") or saved.get("unit", "")}
        return {**saved, "target_price": float((od.get("custom_item") or {}).get("target_price") or 0),
                "default_margin_pct": await default_margin_pct(od.get("entity_id")), "customer_decision": od.get("customer_decision", "")}
    margin = float(margin_pct) if margin_pct is not None else float(saved.get("margin_pct") if saved.get("margin_pct") is not None else await default_margin_pct(od.get("entity_id")))
    ci = od.get("custom_item") or {}
    qty = float(ci.get("quantity") or 0)
    unit_name = ci.get("unit", "meter")
    # UAT 24 Okt (P2, SO-12) — dasar harga sama dengan jalur per item: Grade A induk / PIC / usulan kontrak + margin.
    from services import od_pricing_service as odp
    from services.uom_service import load_fixed_factors, to_base
    factors = await load_fixed_factors()
    prod = await db.products.find_one({"id": dec["product_id"]}, {"_id": 0}) if dec.get("product_id") else None
    factor, satuan_buntu = 1.0, ""
    if prod:
        try:
            factor = to_base(prod, 1.0, unit_name, factors, precision=6) or 1.0
        except HTTPException:   # G1-H — harga per satuan tidak bisa dihitung; ditolak saat dikunci, bukan dianggap 1:1
            satuan_buntu = (f"Satuan pesanan ({unit_name}) belum bisa diubah ke satuan barangnya ({prod.get('base_unit')}). "
                            "Tambahkan aturannya di Produk & Harga → Konversi Satuan dulu, baru kunci harga.")
    # G1-H (X1-04) — biaya dari pintu yang sama dengan jalur per item (makloon = bahan + jasa, borongan ÷ jumlah).
    from services import special_order_fulfillment as ful
    n = next((r for r in await ful.needs(od) if r["product_id"] and r["product_id"] == dec.get("product_id")), None) \
        or {"quantity": qty, "unit": unit_name}
    biaya = await biaya_barang({**n, "cost_price": cost, "contract_id": dec.get("contract_id", ""),
                                "partner_kind": n.get("partner_kind") or dec.get("partner_kind", "")}, prod, od.get("entity_id") or "")
    cost = biaya["cost_price"]
    pic = unit_price if unit_price not in (None, "") else (od.get("pricing_input") or {}).get("unit_price")
    basis = await odp.line_basis(od, odp.item_of(od), prod, cost=cost, margin=margin, factor=factor, factors=factors,
                                 pic_unit_price=float(pic) if pic else None, cost_incomplete=biaya["cost_incomplete"])
    unit = basis["final_unit_price"] if (cost or basis["basis"] != "cost_margin") else 0.0
    return {"cost_price": cost, "margin_pct": margin, "final_unit_price": unit, "quantity": qty,
            "unit": unit_name, "base_unit": (prod or {}).get("base_unit") or unit_name,
            "total": round(round(unit * factor, 2) * qty, 2),
            "target_price": float(ci.get("target_price") or 0),
            "supplier_id": dec.get("supplier_id", ""), "supplier_name": dec.get("supplier_name", ""),
            "contract_number": dec.get("contract_number", ""), "sample_number": (winner or {}).get("number", ""),
            "product_id": dec.get("product_id", ""), "product_sku": dec.get("product_sku", ""),
            "unit_factor": factor, "price_per_unit": round(unit * factor, 2), "unit_blocker": satuan_buntu,
            **{k: basis.get(k) for k in ("basis", "basis_label", "basis_note", "ref_sku", "ref_product_id", "ref_price",
                                         "ref_unit", "pic_unit_price", "comparator_unit_price", "margin_actual_pct",
                                         "loss", "has_parent", "needs_pic")},
            **{k: biaya[k] for k in KUNCI_RINCI_BIAYA},
            "default_margin_pct": await default_margin_pct(od.get("entity_id")), "locked": bool(saved.get("locked")),
            "locked_by": saved.get("locked_by", ""), "locked_at": saved.get("locked_at", ""),
            "unlocked_by": saved.get("unlocked_by", ""), "unlocked_at": saved.get("unlocked_at", ""),
            "customer_decision": od.get("customer_decision", "")}


async def _sync_od_sku(od: Dict[str, Any], pricing: Dict[str, Any], pid_final: str) -> None:
    if pid_final:
        await db.products.update_one({"id": pid_final}, {"$set": {
            "price": pricing["final_unit_price"],
            **({"harga_pokok": pricing["cost_price"]} if biaya_pasti(pricing) else {}),
            "exclusive_customer_id": od.get("customer_id", ""), "exclusive_customer_name": od.get("customer_name", ""),
            "special_order_id": od["id"], "special_order_number": od.get("number", ""), "updated_at": now_iso()}})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"pricing.sku_synced": True}})


async def _samakan_barang(od: Dict[str, Any]) -> None:
    """Harga yang sudah terkunci diteruskan ke barangnya. Aman diulang."""
    if od["pricing"].get("mode") == "items":
        await _sync_item_skus(od, od["pricing"])
    else:
        await _sync_od_sku(od, od["pricing"], od["pricing"].get("product_id") or od.get("linked_product_id") or "")


async def sapu_harga(sejak: str) -> int:
    """G7-T3 — penyapu berkala (`niat.sapu`): harga terkunci yang prosesnya mati sebelum barangnya ikut. → jumlah yang dibereskan."""
    from services.niat import batas_basi
    beres = 0
    async for od in db.special_orders.find({"pricing.locked": True, "pricing.sku_synced": False, "pricing.locked_at": {"$gt": sejak, "$lt": batas_basi()}}, {"_id": 0}):
        try:
            await _samakan_barang(od)
            beres += 1
        except Exception as exc:  # noqa: BLE001 — satu kegagalan tidak menghentikan sisanya; dicoba lagi putaran berikutnya
            logger.warning("[pesanan khusus] harga %s belum sampai ke barangnya: %s", od["id"], exc)
    return beres


async def lock_price(od: Dict[str, Any], payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    if (od.get("pricing") or {}).get("locked"):
        # G3 D4-OD-LOCK-01 — kunci tercatat tapi SKU belum tersinkron (gagal di tengah) → retry MELANJUTKAN.
        if (od.get("pricing") or {}).get("sku_synced") is False:
            await _samakan_barang(od)
            fresh = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
            # Keputusan user 2026-10-06 — retry juga melanjutkan PO otomatis (auto_procure idempoten: PO ada → dilewati)
            # UAT 24 Okt (P2.1) — kunci harga TIDAK lagi memicu pengadaan kecuali diminta eksplisit.
            if payload.get("auto_po", False):
                try:
                    await auto_procure(fresh, actor, payload.get("warehouse_id") or "")
                except Exception as exc:  # noqa: BLE001 — harga tetap terkunci; pengadaan bisa diulang
                    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"procurement_error": str(exc)}})
            return fresh["pricing"]   # G7-T3 — bentuk yang sama dengan kunci pertama; dulu dokumennya, jadi layarnya menerima galat
        raise ODError("Harga OD ini sudah dikunci.")
    if od.get("customer_decision") != "acc":
        raise ODError("Harga final hanya bisa dikunci setelah pelanggan ACC sample.")
    margin = payload.get("margin_pct")
    margin = float(parse_decimal(margin, 2)) if margin not in (None, "") else None
    if margin is not None and (margin < 0 or margin > 500):
        raise ODError("Margin harus 0–500%.")
    if payload.get("warehouse_id"):
        # Cek UI UAT v3 (S13) — gudang pilihan Admin Sales dulu hilang bila realisasi otomatis belum bisa jalan
        # (jalur item belum dipilih); realisasi berikutnya jatuh ke gudang bawaan. UAT 24 Okt — berlaku juga OD satu item
        # (pengadaan kini menyusul sesudah nego).
        from services import warehouse_scope_service as _whs
        await _whs.assert_usable(payload["warehouse_id"], od.get("entity_id", ""), action="menerima barang di sini",
                                 field_label="Gudang tujuan")
    if is_multi_item(od, await multi_item_min()):
        pricing = await _lock_items(od, margin, payload, actor)
        if payload.get("warehouse_id"):
            await db.special_orders.update_one({"id": od["id"]}, {"$set": {"procurement_warehouse_id": payload["warehouse_id"]}})
        from services import od_pricing_service as _odp
        await _odp.warn_loss(od, pricing, actor)
        if payload.get("auto_po", False):
            fresh = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
            try:
                pricing["procurement"] = await auto_procure(fresh, actor, payload.get("warehouse_id") or "")
            except Exception as exc:  # noqa: BLE001 — harga tetap terkunci; pengadaan bisa diulang manual
                pricing["procurement_error"] = str(exc)
                await db.special_orders.update_one({"id": od["id"]}, {"$set": {"procurement_error": str(exc)}})
        return pricing
    pv = await pricing_preview(od, margin, unit_price=payload.get("unit_price"))
    if pv["unit_blocker"]:
        raise ODError(pv["unit_blocker"])
    if pv["cost_price"] <= 0 and not pv["cost_incomplete"]:
        raise ODError("Harga kontrak supplier pemenang belum ada — putuskan pemenang sample dengan harga dulu.")
    if pv["final_unit_price"] <= 0:
        raise ODError("Harga jual belum ada: biaya barangnya belum lengkap, jadi harga diisi PIC Special Order dulu.")
    _assert_pic([{**pv, "line_no": 1}], payload)
    pricing = {**{k: pv[k] for k in ("cost_price", "margin_pct", "final_unit_price", "quantity", "unit", "base_unit", "total",
                                     "supplier_id", "supplier_name", "contract_number", "sample_number", "product_id", "product_sku",
                                     "unit_factor", "price_per_unit", "basis", "basis_label", "basis_note", "ref_sku",
                                     "ref_product_id", "ref_price", "ref_unit", "pic_unit_price", "comparator_unit_price",
                                     "margin_actual_pct", "loss", "has_parent", *KUNCI_RINCI_BIAYA)},
               "locked": True, "locked_by": actor.get("name", ""), "locked_at": now_iso(), "note": (payload.get("note") or "").strip(),
               "sku_synced": False}
    # INV-ATOMIC-01 — klaim atomik OD (harga BELUM terkunci) sebelum produk/spec disentuh;
    # tulisan akhir finish_set mencabut kunci; dua kunci paralel → satu 409.
    from services import atomic_claim as _saga
    await _saga.claim("special_orders", od["id"], "lock_price",
                      precondition={"price_locked": {"$ne": True}}, actor=actor.get("name", ""))
    _res = await db.special_orders.update_one({"id": od["id"], "price_locked": {"$ne": True}}, {
        **_saga.finish_set({"pricing": pricing, "final_price": pricing["final_unit_price"], "total_amount": pricing["total"],
                 "price_locked": True, "updated_at": now_iso(), **_pic_input_set(od, payload, actor),
                 **({"procurement_warehouse_id": payload["warehouse_id"]} if payload.get("warehouse_id") else {}),
                 **({"linked_product_id": pv["product_id"], "linked_product_sku": pv["product_sku"]} if pv["product_id"] else {})}),
        "$push": {"status_history": {"status": od.get("status"), "timestamp": now_iso(), "user": actor.get("email", ""),
                                     "note": f"Harga final dikunci: {rupiah(pricing.get('price_per_unit') or pricing['final_unit_price'])}/{pricing['unit']} "
                                             f"({pricing.get('basis_label') or 'harga final'})"}}})
    if _res.matched_count == 0:
        raise ODError("Harga OD ini baru saja dikunci oleh pihak lain. Muat ulang.")
    pid_final = pv["product_id"] or od.get("linked_product_id") or ""
    await _sync_od_sku(od, pricing, pid_final)
    from services import od_pricing_service as _odp
    await _odp.warn_loss(od, pricing, actor)
    if payload.get("auto_po", False):
        fresh = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
        try:
            pricing["procurement"] = await auto_procure(fresh, actor, payload.get("warehouse_id") or "")
        except Exception as exc:  # noqa: BLE001 — harga tetap terkunci; pengadaan bisa diulang manual
            pricing["procurement_error"] = str(exc)
            await db.special_orders.update_one({"id": od["id"]}, {"$set": {"procurement_error": str(exc)}})
    return pricing


async def default_warehouse_id(entity_id: str, site_id: str = "") -> str:
    """Gudang bawaan penerimaan OD = gudang PENERIMAAN lokasi (UAT 24 Okt P9): lokasi yang diminta, else lokasi
    bawaan PT. Fallback lama (gudang khusus PT dulu, baru gudang bersama — Cek UI UAT v3 S13) hanya bila PT belum
    punya lokasi yang sah."""
    from fastapi import HTTPException
    from services import site_receiving_service as srs
    ent = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "default_site_id": 1}) or {}
    sid = site_id or ent.get("default_site_id") or ""   # PT tanpa lokasi bawaan → aturan lama (gudang khusus PT dulu)
    if sid:
        try:
            return (await srs.receiving_warehouse(sid, entity_id))["id"]
        except HTTPException:
            pass
    from services import warehouse_scope_service as whs
    rows = await whs.list_for_entity(entity_id, only_active=True)
    rows = sorted(rows, key=lambda w: entity_id not in (w.get("entity_ids") or []))   # sort stabil: urutan kode tetap
    return (rows[0] or {}).get("id", "") if rows else ""


async def auto_procure(od: Dict[str, Any], actor: Dict[str, Any], warehouse_id: str = "") -> Dict[str, Any]:
    """L03 LN-033 — realisasi per item lewat layanan routing tunggal (supplier → PR/PO, makloon → PR/MKO).
    Idempoten: dokumen yang sudah lahir ditemukan kembali. Gagal rilis master TIDAK di-fallback ke update lifecycle."""
    if not (od.get("pricing") or {}).get("locked"):
        raise ODError("Harga final belum dikunci.")
    from services import od_pricing_service as _odp
    block = await _odp.nego_block(od)   # UAT 24 Okt (P2.4) — nego harga dulu, baru pengadaan
    if block:
        raise ODError(block)
    from services import special_order_fulfillment as ful
    try:
        return await ful.realize_all(od, actor, warehouse_id)
    except ful.FulfillmentError as exc:
        raise ODError(str(exc)) from exc


async def unlock_price(od: Dict[str, Any], actor: Dict[str, Any], reason: str) -> None:
    if not (od.get("pricing") or {}).get("locked"):
        raise ODError("Harga belum dikunci.")
    from dependencies import has_permission
    if not await has_permission(actor, "od_pricing", "unlock"):   # PR-T2 — dulu peran `admin` persis
        raise ODError("Anda belum punya akses untuk membuka kunci harga final. Minta Admin menambahkan akses "
                      "'Pesanan Penjualan'.")
    if not (reason or "").strip():
        raise ODError("Alasan buka kunci wajib diisi.")
    if od.get("linked_pr_id") or od.get("linked_sales_order_id") or od.get("linked_po_id") or od.get("linked_mko_id"):
        raise ODError("PR/PO/MKO/SO sudah lahir dari harga ini — tidak bisa dibuka lagi.")
    # FE-01 — OD multi-item: dokumen pengadaan tercatat per item di `fulfillment.<item>`.
    if any((st or {}).get("pr_id") or (st or {}).get("docs") for st in (od.get("fulfillment") or {}).values()):
        raise ODError("PR/PO/MKO item sudah lahir dari harga ini — tidak bisa dibuka lagi.")
    await db.special_orders.update_one({"id": od["id"]}, {
        "$set": {"pricing.locked": False, "pricing.unlocked_by": actor.get("name", ""), "pricing.unlocked_at": now_iso(),
                 "pricing.unlock_reason": reason.strip(), "price_locked": False, "updated_at": now_iso()},
        "$push": {"status_history": {"status": od.get("status"), "timestamp": now_iso(), "user": actor.get("email", ""),
                                     "note": f"Kunci harga dibuka: {reason.strip()}"}}})


# ─── Fase 4 — Pengiriman OD otomatis ─────────────────────────────────────────
async def _od_of_so(so_id: str) -> Optional[Dict[str, Any]]:
    return await db.special_orders.find_one({"$or": [{"linked_sales_order_id": so_id}, {"so_id": so_id}]}, {"_id": 0})


async def mark_ready_if_all_received(od_id: str, actor: str = "Sistem (PO diterima)") -> bool:
    """OD → Siap HANYA bila SEMUA dokumen pengadaannya (PO/MKO aktif) sudah diterima, dan G1-H: semua barang yang tidak batal
    dan tidak ditutup sudah tersedia cukup (barang yang belum punya dokumen dulu tidak ikut dinilai).

    23 Okt — OD multi-item: dulu PO item PERTAMA yang selesai langsung menandai OD "Siap" walau PO item kedua
    belum tiba (Admin Sales/Gudang mengira pesanan lengkap)."""
    od = await db.special_orders.find_one({"id": od_id}, {"_id": 0})
    if not od or od.get("status") != "in_production":
        return False
    from services.special_order_tutup_sisa import MKO_SELESAI, PO_SELESAI
    from services.special_order_fulfillment import milik_pesanan
    open_po = await db.purchase_orders.count_documents(
        {**milik_pesanan(od_id), "status": {"$nin": list(PO_SELESAI)}})
    open_mko = await db.makloon_orders.count_documents(
        {"special_order_id": od_id, "status": {"$nin": list(MKO_SELESAI)}})
    from services.special_order_status import belum_cukup
    if open_po or open_mko or await belum_cukup(od):
        return False
    from services.special_order_service import transition_special_order_status
    try:
        await transition_special_order_status(od_id, "ready", actor)
    except ValueError as exc:
        logger.warning("[mark_ready_if_all_received] transisi diabaikan: %s", exc)
        return False
    return True


async def sesudah_mko_selesai(order: Dict[str, Any], sebab: str, *, siapkan_kirim: bool = True) -> None:
    """L03 LN-033 — order makloon pesanan khusus selesai: hasilnya diterima, atau (G1-H) klaim selisih yang menahannya diputus.
    Biaya yang belum lengkap dihitung lagi, pesanan bergerak ke "Siap" bila sudah cukup, lalu pengirimannya disiapkan.
    `siapkan_kirim=False`: hasilnya masih menunggu QC, dilanjutkan saat QC meluluskan."""
    od_id = order.get("special_order_id")
    if not od_id or order.get("status") not in ("completed", "done", "received"):
        return
    from services.od_biaya_service import samakan_dengan_jalur
    try:
        await samakan_dengan_jalur(od_id, order.get("special_order_item_key") or "", "makloon", {"name": sebab, "email": ""})
        await mark_ready_if_all_received(od_id, sebab)
        if siapkan_kirim:
            await on_goods_received(od_id)
    except Exception as exc:  # noqa: BLE001 — stok dan klaimnya tetap berlaku; penghalangnya terlihat di pesanan
        await db.special_orders.update_one({"id": od_id}, {"$set": {"shipping_error": str(exc)}})


async def sesudah_tahanan_lepas(roll: Dict[str, Any]) -> None:
    """G7-T3 — roll hasil PO atau order makloon pesanan khusus tidak ditahan lagi: pesanannya dinilai ulang dan pengirimannya
    disiapkan, sama dengan saat barangnya diterima."""
    from services.special_order_fulfillment import pesanan_khusus_po
    asal = (roll.get("acquired") or {}).get("ref_id")
    if not asal:
        return
    mko = await db.makloon_orders.find_one({"id": asal, "special_order_id": {"$nin": [None, ""]}}, {"_id": 0})
    if mko:
        return await sesudah_mko_selesai(mko, "Sistem (tahanan roll dilepas)")
    for od_id in pesanan_khusus_po(await db.purchase_orders.find_one({"id": asal}, {"_id": 0}) or {}):
        await mark_ready_if_all_received(od_id, "Sistem (tahanan roll dilepas)")
        try:
            await on_goods_received(od_id)
        except Exception as exc:  # noqa: BLE001 — tahanannya sudah lepas; penghalangnya terlihat di pesanan
            await db.special_orders.update_one({"id": od_id}, {"$set": {"shipping_error": str(exc)}})


PEMROSES = {"id": "", "name": "Sistem (OD)", "role": "system"}
#: Pesanan penjualan yang belum masuk gudang; barangnya tiba di status mana pun ini (pesanan khusus tidak menunggu "Periksa & lepas").
BELUM_DI_GUDANG = ["draft", "reserved", "waiting_approval", "waiting_stock", "approved"]


async def on_goods_received(od_id: str) -> Dict[str, Any]:
    """PO OD diterima gudang: stok → SO OD direservasi, lalu tugas outbound (Surat Jalan) lahir lewat pintu yang sama dengan pesanan
    biasa. C5 — barangnya selalu dipesan dulu; CBD/DP yang belum dibayar atau pelanggan yang menunggak menahan tugasnya
    (`{"tertahan": kalimat}`), dan tugas itu turun sendiri begitu dibayar atau diizinkan. PP-28 — persetujuan yang belum diputus dan
    permintaan batal juga menahannya; tugasnya turun begitu disetujui, atau permintaannya ditolak atau ditarik. Aman diulang."""
    od = await db.special_orders.find_one({"id": od_id}, {"_id": 0})
    if not od:
        return {}
    so_id = od.get("linked_sales_order_id") or ""
    if not so_id:
        raise ODError("SO hasil OD belum ada — konversi ke Pesanan Penjualan dulu, lalu tekan 'Siapkan pengiriman'.")
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0})
    if not so or so.get("status") in ("cancelled", "done", "shipped"):
        return {"skipped": (so or {}).get("status")}
    from services import syarat_kirim
    from services.backorder_service import auto_fulfill_backorders
    from services.pay_hold_service import MenungguBayar
    from services.so_cancel_service import DiajukanBatal
    # FE-01 — baris SO adalah sumber setelah konversi: OD multi-item memenuhi backorder SEMUA produknya.
    pids = list(dict.fromkeys(i.get("product_id") for i in so.get("items") or [] if i.get("product_id")))
    if not pids:
        pid = (od.get("pricing") or {}).get("product_id") or od.get("linked_product_id") or ""
        pids = [pid] if pid else []
    if so.get("has_backorder"):
        for pid in pids:
            await auto_fulfill_backorders(pid, so.get("entity_id") or od.get("entity_id", ""))
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0})
    if not (so.get("allocations") or []):
        raise ODError("Stok hasil PO belum bisa direservasi ke SO (mungkin masih karantina QC). Ulangi 'Siapkan pengiriman' setelah QC.")
    try:
        await _ke_gudang(so)
    except DiajukanBatal:   # PP-28
        return await _tertahan(od, so_id, [syarat_kirim.BATAL])
    except (syarat_kirim.Tertahan, MenungguBayar) as exc:
        return await _tertahan(od, so_id, getattr(exc, "sebab", None) or [syarat_kirim.BAYAR])
    baru = await catat_tugas_gudang(so, sejak=od)
    await mark_ready_if_all_received(od_id, "Sistem (barang tersedia)")   # G1-H — stok yang baru dicadangkan bisa melengkapi barangnya
    return {"tasks": baru, "so_number": so.get("number")}


async def catat_tugas_gudang(so: Dict[str, Any], sejak: Optional[Dict[str, Any]] = None) -> int:
    """Tugas gudang pesanan ini dicatat di pesanan khususnya; dipanggil pembuat tugasnya, dari jalur mana pun lahirnya (penerimaan barang,
    sisa yang stoknya baru tiba, syarat bayar yang baru terpenuhi). Aman diulang. → banyaknya yang baru, dibanding `sejak`."""
    od = await _od_of_so(so["id"])
    if not od:
        return 0
    ids = [t["id"] async for t in db.wms_tasks.find({"order_id": so["id"], "flow_type": "outbound"}, {"_id": 0, "id": 1})]
    baru = [x for x in ids if x not in set(od.get("outbound_task_ids") or [])]
    ubah = {"$set": {"shipping_error": "", "updated_at": now_iso()}, "$addToSet": {"outbound_task_ids": {"$each": ids}}}
    catat = {"$push": {"status_history": {"status": od.get("status"), "timestamp": now_iso(), "user": "Sistem (OD)",
                                          "note": f"Barang diterima → {len(baru)} tugas Surat Jalan lahir otomatis untuk SO {so.get('number')}"}}}
    # satu tulisan: catatannya sekali saja walau dua penerimaan selesai bersamaan atau servernya mati di sini
    if not baru or not (await db.special_orders.update_one({"id": od["id"], "outbound_task_ids": {"$ne": baru[0]}}, {**ubah, **catat})).matched_count:
        if baru or od.get("shipping_error"):
            await db.special_orders.update_one({"id": od["id"]}, ubah)
    return len([x for x in ids if x not in set((sejak or od).get("outbound_task_ids") or [])])


async def _ke_gudang(so: Dict[str, Any]) -> None:
    """Pesanan yang belum masuk gudang dilepas utuh; yang sudah (barang berikutnya tiba) dilengkapi tugasnya."""
    from services.doc_events import oleh_sistem
    from services.fulfillment_status import kurang_tugas, lahirkan_tugas
    from services.so_lifecycle_service import lepas_ke_gudang
    if so.get("status") in BELUM_DI_GUDANG:
        try:
            with oleh_sistem("Dikonfirmasi otomatis: barang pesanan khusus diterima gudang"):
                await lepas_ke_gudang(so["id"], PEMROSES, dari=BELUM_DI_GUDANG, catatan="special_order_to_warehouse",
                                      isian={"admin_verified": True})   # persetujuan, permintaan batal, dan syarat bayarnya dinilai pintunya
            return
        except HTTPException as exc:   # penerimaan lain pesanan yang sama melepasnya lebih dulu
            if not (isinstance(exc.detail, dict) and exc.detail.get("code") == "INVALID_TRANSITION"):
                raise
    so = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}) or {}
    if so.get("tugas_tertahan") or await kurang_tugas(so):
        await lahirkan_tugas(so["id"], PEMROSES)


async def _tertahan(od: Dict[str, Any], so_id: str, sebab: List[str]) -> Dict[str, Any]:
    """C5 — barangnya sudah dipesan, tugas gudangnya menunggu bayar atau izin. Pesanannya menjadi Disetujui supaya masa pesannya tidak
    menggugurkannya; tahan bayar (tanpa batas waktu) dan kode bayarnya lahir seperti pesanan lain."""
    from services import pay_hold_service as _phs
    from services import syarat_kirim
    from services.roll_service import set_order_rolls_status
    from services.sales_order_helpers import so_transition
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0}) or {}
    if set(sebab) & set(syarat_kirim.MENUNGGU_PUTUSAN):   # PP-28 — belum disetujui atau diajukan batal: statusnya tidak dinaikkan
        await syarat_kirim.tandai(so_id, sebab, [a.get("id") for a in so.get("allocations") or []])
    elif so.get("status") in BELUM_DI_GUDANG:
        await syarat_kirim.tandai(so_id, sebab, [a.get("id") for a in so.get("allocations") or []], lengkap=False)   # yang terputus diteruskan `sapu`
        if so["status"] != "approved":
            so = await so_transition(so_id, [so["status"]], "approved", PEMROSES["name"], "special_order_goods_reserved", {"admin_verified": True})
        await set_order_rolls_status(so_id, "committed")
        await _phs.start(so, PEMROSES)
        so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0}) or so
    kalimat = "Barang sudah dipesan untuk pesanan ini, belum disiapkan gudang. " + syarat_kirim.untuk_gudang(so, sebab)["kalimat"]
    await db.special_orders.update_one({"id": od["id"], "shipping_error": {"$ne": kalimat}}, {
        "$set": {"shipping_error": kalimat, "updated_at": now_iso()},
        "$push": {"status_history": {"status": od.get("status"), "timestamp": now_iso(), "user": "Sistem (OD)", "note": kalimat}}})
    await mark_ready_if_all_received(od["id"], "Sistem (barang tersedia)")
    if so.get("status") in BELUM_DI_GUDANG and not set(sebab) & set(syarat_kirim.MENUNGGU_PUTUSAN):
        await syarat_kirim.penahanan_lengkap(so_id)
    return {"tasks": 0, "so_number": so.get("number"), "tertahan": kalimat}


async def lanjut_kirim(so: Dict[str, Any]) -> bool:
    """C5 — syarat bayarnya baru terpenuhi (`syarat_kirim.lanjutkan`): seluruh jalurnya diulang, jadi catatan di pesanan khususnya ikut."""
    od = await _od_of_so(so["id"])
    return bool(od and (await on_goods_received(od["id"])).get("tasks"))


async def _catat_kiriman_sebagian(od: Dict[str, Any], so: Dict[str, Any]) -> None:
    """Penanda "Dikirim sebagian" (status pesanan khusus tidak berubah) + satu baris riwayat tiap jumlahnya bertambah."""
    f = so.get("fulfillment") or {}
    kirim, total, sisa = (round(float(f.get(k) or 0), 2) for k in ("shipped_qty", "total_qty", "remaining_qty"))
    lama = od.get("shipping_progress") or {}
    if kirim <= 0 or (lama.get("shipped_qty"), lama.get("total_qty")) == (kirim, total):
        return
    satuan = {i.get("base_unit") or i.get("unit") or "" for i in so.get("items") or []}
    unit = next(iter(satuan)) if len(satuan) == 1 else ""   # barang bersatuan campur → angka tanpa satuan

    akhir = f" {unit}" if unit else ""
    from services.special_order_status import angka
    kini = {"shipped_qty": kirim, "total_qty": total, "remaining_qty": sisa, "unit": unit, "updated_at": now_iso()}
    await db.special_orders.update_one({"id": od["id"], "status": od["status"]}, {
        "$set": {"shipping_progress": kini, "updated_at": now_iso()},
        "$push": {"status_history": {"status": od["status"], "timestamp": now_iso(), "user": "Sistem (Surat Jalan)",
                                     "note": f"Dikirim sebagian: {angka(kirim)} dari {angka(total)}{akhir}. "
                                             f"Sisa {angka(sisa)}{akhir} belum dikirim."}}})


async def on_shipment_dispatched(so_id: str) -> None:
    """Pesanan khusus mengikuti pesanan penjualannya. G1-H (X1-07) — "Dikirim" hanya bila SEMUA barang pesanan itu terkirim
    (status `shipped`: tugas gudang + sisa yang masih menunggu stok); sebagian → `shipping_progress`. Dulu hanya tugas
    gudang yang ada dinilai, jadi sisa yang belum punya tugas dianggap terkirim."""
    od = await _od_of_so(so_id)
    if not od or od.get("status") not in ("in_production", "ready"):
        return
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0, "status": 1, "fulfillment": 1, "items": 1}) or {}
    if so.get("status") == "partially_shipped":
        await _catat_kiriman_sebagian(od, so)
    if so.get("status") not in ("shipped", "done"):
        return
    if od.get("shipping_progress"):
        await db.special_orders.update_one({"id": od["id"]}, {"$unset": {"shipping_progress": ""}})
    from services.special_order_service import transition_special_order_status
    # UAT 23 Okt — OD yang sudah "ready" langsung ke "shipped" (dulu ready→ready dicoba → galat palsu di log).
    for st in (("ready", "shipped") if od.get("status") == "in_production" else ("shipped",)):
        try:
            await transition_special_order_status(od["id"], st, "Sistem (Surat Jalan)")
        except ValueError as exc:
            logger.warning("[on_shipment_dispatched] efek samping gagal diabaikan: %s", exc)  # KN-C10


async def fulfillment_complete(so_id: str) -> bool:
    """CX-12 — selesai bila SEMUA surat jalan SO ada di pengiriman berstatus diterima
    (delivered/completed, termasuk serah terima pickup). Gagal tanpa penjadwalan ulang = belum."""
    ships = [s["id"] for s in await db.shipments.find(
        {"order_id": so_id, "status": {"$nin": ["cancelled", "void"]}}, {"_id": 0, "id": 1}).to_list(500)]
    if not ships:
        return False
    accepted = set()
    async for d in db.logistics_deliveries.find({"order_id": so_id, "status": {"$in": ["delivered", "completed"]}},
                                                {"_id": 0, "shipment_ids": 1}):
        accepted.update(d.get("shipment_ids") or [])
    return all(s in accepted for s in ships)


async def on_delivered(so_id: str) -> None:
    await on_shipment_dispatched(so_id)   # G1-H — pesanan yang sudah terkirim penuh/Selesai tetapi pesanan khususnya tertinggal
    od = await _od_of_so(so_id)
    if not od or od.get("status") != "shipped":
        return
    # UAT 23 Okt — SO yang sudah Selesai (mis. "Tandai Diterima (Selesai)" atas konfirmasi pelanggan, tanpa bukti terima
    # di Logistik) juga menyelesaikan OD; dulu OD tertinggal "Dikirim" selamanya sementara SO-nya Selesai.
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0, "status": 1}) or {}
    if so.get("status") != "done" and not (so.get("status") == "shipped" and await fulfillment_complete(so_id)):
        return   # G1-H (X1-07) — semua surat jalan yang ADA sudah diterima belum berarti selesai bila sisanya belum dikirim
    from services.special_order_service import transition_special_order_status
    try:
        await transition_special_order_status(od["id"], "done", "Sistem (Terkirim)")
    except ValueError as exc:
        logger.warning("[on_delivered] efek samping gagal diabaikan: %s", exc)  # KN-C10


async def desk_rows(scope: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Antrean OD untuk Meja Admin Sales: menunggu ACC pelanggan · perlu kunci harga · siap dikirim."""
    rows = await db.special_orders.find({**scope, "status": {"$in": ["confirmed", "approved", "in_production", "ready"]}, "request_types.0": {"$exists": True}},
                                        {"_id": 0}).sort("updated_at", -1).to_list(None)
    out: Dict[str, List[Dict[str, Any]]] = {"acc_pelanggan": [], "kunci_harga": [], "siap_kirim": []}
    from services import special_order_nilai as sn
    for od in await sn.pasang(rows):
        chain = await routing.chain_of(od)
        ph = chain.get("phase")
        if ph in ("sample_ready", "customer_review"):
            out["acc_pelanggan"].append({**od, "phase": ph, "basis": chain.get("review") or {}})
        elif ph == "pricing":
            out["kunci_harga"].append({**od, "phase": ph, "pricing_preview": chain.get("pricing") or {}})
        elif od.get("status") == "ready" and not od.get("outbound_task_ids"):
            out["siap_kirim"].append({**od, "phase": ph})
    return out
def assert_customer_allowed(product: Dict[str, Any], customer_id: str, where: str = "Pesanan") -> str:
    """'' = bebas / pemilik; 'grandfathered' = pembeli LAMA desain yang kini customer label (UAT 24 Okt P1-K1):
    boleh repeat, tetapi HANYA dari stok yang ada (pemanggil menolak backorder)."""
    owner = (product or {}).get("exclusive_customer_id") or ""
    if not owner or owner == (customer_id or ""):
        return ""
    if customer_id and customer_id in (product.get("exclusive_allow_customer_ids") or []):
        return "grandfathered"
    name = product.get("name") or product.get("sku") or "produk ini"
    asal = (f"desain {product.get('exclusive_design_code') or product.get('design_code') or ''} berlabel customer label"
            if product.get("exclusive_source") == "design" else
            f"hasil pesanan khusus {product.get('special_order_number') or ''}")
    raise HTTPException(status_code=400, detail=(
        f"{where}: produk '{name}' ({product.get('sku', '')}) EKSKLUSIF untuk pelanggan "
        f"{product.get('exclusive_customer_name') or owner} ({asal}). "
        "Tidak boleh dijual ke pelanggan lain / walk-in — pilih pelanggan pemiliknya."))


# ─── Proofing otomatis saat desain OD di-ACC ─────────────────────────────────
async def on_design_approved(design: Dict[str, Any], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    req_id = (design.get("request_id") or "").strip()
    if not req_id:
        return None
    req = await db.design_requests.find_one({"id": req_id}, {"_id": 0, "special_order_id": 1, "special_order_item_id": 1})
    od_id = (req or {}).get("special_order_id") or ""
    if not od_id:
        return None
    od = await db.special_orders.find_one({"id": od_id}, {"_id": 0})
    if not od or od.get("status") == "cancelled":
        return None
    exists = await db.md_samples.find_one({"special_order_id": od_id, "design_id": design["id"], "sample_types": "proofing",
                                           "status": {"$ne": "cancelled"}}, {"_id": 0, "id": 1})
    if exists:
        return None
    entity_id = od.get("entity_id", "")
    od_item = next((i for i in od.get("items") or [] if i.get("id") == (req or {}).get("special_order_item_id")), None)
    if (od_item or {}).get("status") == "cancelled":   # FE-01 lanjutan — item batal tidak memicu proofing
        return None
    # 23 Okt — spesifikasi & sample proofing atas nama PEMBUAT OD (Sales), bukan Manajer yang meng-ACC desain:
    # dulu Manajer tercatat pembuat → pemisahan tugas melarangnya meng-ACC spesifikasi/pemenang proofing itu
    # (hanya Admin tersisa). Sama dengan perbaikan routing saat OD disetujui (`routing._requester`).
    owner = await routing._requester(od, actor)  # noqa: SLF001
    # L03 LN-030 — OD multi-item: proofing memakai spesifikasi item-nya sendiri, bukan spec OD.
    spec_id = (od_item or {}).get("spec_id") or "" if od_item else od.get("spec_id") or ""
    if not spec_id:
        body = await routing.spec_dari_pesanan(od, ["proofing"], od_item)
        spec_doc = await spec_svc.create_spec(body, entity_id=entity_id, actor=owner.get("name", ""))
        spec_id = spec_doc["id"]
        if od_item:
            await db.special_orders.update_one({"id": od_id, "items.id": od_item["id"]}, {"$set": {"items.$.spec_id": spec_id}})
    sample = await routing.buat_sample(od, od_item, {
        "spec_id": spec_id, "sample_types": ["proofing"], "design_id": design["id"], "design_version": design.get("version"),
        "title": f"Proofing {design.get('code') or ''} — {od.get('customer_name', '')}",
    }, entity_id=entity_id, actor=owner.get("name", ""), awalan=f"Otomatis: desain {design.get('code')} di-ACC.",
        cap={"proofing_round": 1})
    await db.special_orders.update_one({"id": od_id}, {
        "$set": {**({} if od_item else {"spec_id": spec_id}), "updated_at": now_iso()},
        "$push": {"sample_ids": sample["id"], "sample_numbers": sample.get("number", ""),
                  "status_history": {"status": od.get("status"), "timestamp": now_iso(), "user": actor.get("email", ""),
                                     "note": f"Desain {design.get('code')} ACC → proofing {sample.get('number')} dibuat otomatis"}}})
    try:
        from services import notification_service as notif
        await notif.create_addressed(roles=("md", "manager"), entity_id=entity_id, notif_type="special_order_proofing",
                                     title=f"Proofing otomatis {sample.get('number')} · {od.get('number')}",
                                     body=f"Desain {design.get('code')} di-ACC. Kirim proofing ke supplier untuk {od.get('customer_name', '')}.",
                                     severity="info", link="rnd-proofing", ref=sample["id"])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[on_design_approved] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return sample
