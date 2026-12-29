"""FASE R1 — Print job tag RFID (bulk dari GR/roll transit) + sesi verifikasi handheld.
PREP-F (9 Nov 2026) — hasil PER LABEL, job parsial, antrean tindak lanjut, pemulihan efek, cetak ulang teks vs ganti tag.

Prinsip:
- Print job TIDAK mengubah stok. Ia meng-encode tag (via rfid_service — SSOT tag)
  dan membawa payload ZPL untuk printer RFID (Chainway CP30EN, emulasi ZPL: ^RFW).
- EPC SELALU dibuat sistem (EPC bawaan tag dianggap TIDAK unik) lalu DITULIS ke chip oleh printer. EPC yang pernah
  terbit tidak pernah dipakai ulang — juga sesudah tag dipensiunkan (`allocate_epc` memeriksa SEMUA status).
- Tiap item job punya status sendiri: pending → started → confirmed | failed | unknown. Hanya item `confirmed` yang
  mengaktifkan tag & menaikkan journey; efek itu dicatat per item (`effects` pending → done) sehingga ACK yang sudah
  tersimpan tetapi efeknya gagal bisa dipulihkan TANPA cetak fisik ulang (`apply_item_effects`/`recover_pending_effects`).
- G1-B — label PENGGANTI (ganti tag / cetak ulang): tag baru lahir `pending_print` sebagai calon; roll tetap memegang
  tag lama sampai label barunya `confirmed`, baru tautan roll ditukar dan tag lama dipensiunkan (`_tautkan_pengganti`).
  Gagal/dibatalkan → calon itu yang pensiun; tag lama tidak pernah tersentuh.
- Hasil tidak pasti (`unknown`, hasil bertentangan, lease habis saat mencetak) masuk antrean tindak lanjut; operator
  berizin memutuskan dengan bukti (RFID sukses wajib bukti baca EPC oleh handheld/reader).
- Verifikasi = expected (EPC item terkonfirmasi) vs scanned (EPC dari handheld). Roll cocok naik journey tag_verified.
- Journey roll: field `inventory_rolls.journey` {stage, routing} — TIDAK menyentuh bucket status stok (Roll-as-SSOT).
"""
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso, next_doc_number, safe_doc
from services import rfid_printer_tujuan as tujuan_printer
from services import rfid_service
from services import rfid_label_template as tpl
from services.epc import canonical_epc, normalize_reads
from services.zpl_text import zpl_field

logger = logging.getLogger(__name__)

JOURNEY_STAGES = [
    "received_transit", "tag_printed", "tag_verified", "label_verified", "cross_dock_ready",
    "putaway_assigned", "putaway_in_transit", "stored", "gate_exception",
]
STAGE_LABEL = {
    "received_transit": "Diterima di Transit", "tag_printed": "Tag Dicetak",
    "tag_verified": "Tag Terverifikasi", "label_verified": "Label QR Terverifikasi",
    "cross_dock_ready": "Cross-Dock (Langsung Kirim)",
    "putaway_assigned": "Masuk Putaway Order", "putaway_in_transit": "Menuju Gudang Simpan",
    "stored": "Tersimpan", "gate_exception": "Exception Gate",
}

# ─── PREP-F — model item & status job ─────────────────────────────────────────
# PRN-ERP K-A — `cancelled`: item `pending` yang dibatalkan sebelum printer memulainya (tidak pernah dicetak).
ITEM_STATES = ("pending", "started", "confirmed", "failed", "unknown", "cancelled")
PRINT_STATUSES = ("confirmed", "failed", "unknown")
ENCODE_STATUSES = ("confirmed", "failed", "unknown", "not_applicable")
RFID_WRITE_KINDS = {"rfid_tag"}            # item menulis chip (^RFW)
PROFILE_KINDS = {"rfid_tag", "text_reprint"}  # dirender ulang dengan profil printer yang mengklaim
OPEN_PRINT_PHASE = ("queued", "printing")
JOB_STATUS_LABEL = {
    "queued": "Antre Cetak", "printing": "Sedang Dicetak", "printed": "Tercetak", "partial": "Tercetak Sebagian",
    "failed": "Gagal Cetak", "needs_review": "Perlu Ditinjau", "verified": "Terverifikasi",
    "verified_with_issues": "Verif. Bermasalah", "cancelled": "Dibatalkan",
}
# PRN-ERP K-A — sebab pembatalan item (tercatat di `resolution.reason`).
CANCEL_REASONS = {"operator": "Dibatalkan operator",
                  "roll_retired": "Roll tidak lagi stok fisik (jadi karung / dihapus)",
                  "roll_not_physical": "Roll tidak lagi stok fisik saat printer akan mencetak",
                  # review N2-1 — bukti chip lahir di luar job ini selagi label antre ("Tag sudah ditulis", C5, gerbang)
                  "chip_proven": "Chip EPC ini sudah terbukti di luar job ini — label tidak dicetak (cegah chip kedua "
                                 "ber-EPC sama)",
                  # G1-B — label pengganti hanya dicetak selama tag lamanya masih dipegang roll yang diam di tempat
                  "tag_berubah": "Tag roll sudah berganti lewat jalan lain — label pengganti ini tidak dicetak",
                  "roll_bergerak": "Roll sedang dalam perpindahan — label pengganti tidak dicetak; cetak ulang sesudah "
                                   "roll sampai"}
#: KODE perbaikan I-1 (a) — sebab pembatalan label PENGGANTI yang memulihkan tag lama roll itu (hanya job sebelum G1-B,
#: yang memensiunkan tag lama saat job dibuat): stiker lama masih menempel. Roll yang keluar dari stok fisik (`roll_retired`, `roll_not_physical`) tidak dipulihkan.
PULIHKAN_SAAT_BATAL = ("operator",)
RESOLVE_ACTIONS = ("confirm_success", "confirm_failed", "reprint", "close")
EVIDENCE_TYPES = ("c72_scan", "visual_check", "printer_log", "other")
REPLACE_REASONS = {"damaged": "Tag rusak / tidak terbaca", "lost": "Label/tag hilang",
                   "wrong_roll": "Tertempel di roll yang salah", "print_issue": "Masalah hasil cetak",
                   "other": "Lainnya",
                   # KODE Task 8 (R-T8a) — label RFID tertempel mencetak kode produk lama: ganti tag (EPC baru), label lama
                   # dicabut (mencetak teks saja di stok berchip = chip tak tertulis → bacaan nyasar)
                   "kode_berubah": "Kode produk diganti (format baru) — label lama dicabut"}
#: KODE Task 8 — batas roll per permintaan ganti tag massal (= `rfid_print_plan.MAX_DOC_ROLLS`, batas cetak massal per
#: dokumen; belum ada pola pengaturan batas untuk cetak RFID). Lebih dari ini → bagi menjadi beberapa permintaan.
RETAG_MAX_ROLLS = 500
REPRINT_REASONS = {"text_damaged": "Teks label rusak / pudar", "text_lost": "Label teks hilang (chip masih di roll)",
                   "qty_changed": "Isi label berubah (qty/lot)", "other": "Lainnya",
                   # ADAPTASI P4 — cetak ulang sesudah Ubah data roll (ERP/C5): qty, lot, atau grade dikoreksi
                   "data_changed": "Data roll dikoreksi (qty/lot/grade)",
                   # KODE (Task 4) — kode produk diganti di tempat ke format baru: label lama mencetak kode lama
                   "kode_berubah": "Kode produk diganti (format baru)"}
#: KODE Task 8 — alasan yang sah untuk ganti tag: alasan Ganti tag + alasan cetak ulang label (cetak ulang roll ber-tag
#: RFID hidup = ganti tag, R-T8a); kunci sama ("other") = label Ganti tag.
RETAG_REASONS = {**REPRINT_REASONS, **REPLACE_REASONS}
_JOURNEY_PRINTABLE = [None, "receiving", "received_transit", "tag_printed", "cut_pending_tag"]
_IDX_DONE = False


async def ensure_indexes() -> None:
    global _IDX_DONE
    if _IDX_DONE:
        return
    try:
        await db.rfid_print_jobs.create_index([("warehouse_id", 1), ("status", 1), ("created_at", 1)],
                                              name="prep_f_wh_status")
        await db.rfid_print_jobs.create_index([("review_open", 1), ("warehouse_id", 1)], name="prep_f_review")
        await db.rfid_print_jobs.create_index([("effects_pending", 1)], name="prep_f_effects", sparse=True)
        await db.rfid_tag_events.create_index([("roll_id", 1), ("at", -1)], name="prep_f_roll")
        await db.rfid_tag_events.create_index("key", name="prep_f_event_key", unique=True, sparse=True)
        # PRN-ERP M10 — bukti baca perangkat per EPC (tindak lanjut, keputusan sukses) tanpa pindai penuh
        await db.rfid_verify_sessions.create_index([("proof_epcs", 1), ("updated_at", -1)], name="prep_f_proof_epcs",
                                                   sparse=True)
        await db.rfid_reads.create_index([("epc", 1), ("timestamp", -1)], name="prn_reads_epc_ts")
        # Paket A — job per dokumen asal (panel progres dibuka ulang dari dokumen)
        await db.rfid_print_jobs.create_index([("source", 1), ("created_at", -1)], name="rfid_ab_source", sparse=True)
        _IDX_DONE = True
    except Exception:  # noqa: BLE001 — indeks hanya optimasi; kegagalan tidak menghentikan alur
        pass


async def set_journey(roll_ids: List[str], stage: str, extra: Optional[Dict[str, Any]] = None,
                      only_from: Optional[List[Optional[str]]] = None) -> None:
    upd = {"journey.stage": stage, "journey.updated_at": now_iso(), "updated_at": now_iso()}
    for k, v in (extra or {}).items():
        upd[f"journey.{k}"] = v
    op: Dict[str, Any] = {"$set": upd}
    if stage in ("stored", "tag_verified"):  # bersihkan sisa exception dari siklus sebelumnya
        op["$unset"] = {"journey.exception_reason": ""}
    q: Dict[str, Any] = {"id": {"$in": roll_ids}}
    if only_from is not None:  # AX-08 — jangan mundurkan roll yang sudah di tahap lain
        q["journey.stage"] = {"$in": list(only_from)}
    await db.inventory_rolls.update_many(q, op)


# ─── Templat ──────────────────────────────────────────────────────────────────
def generate_rfid_zpl(epc: str, roll: Dict[str, Any], tag: Dict[str, Any],
                      profile: Optional[Dict[str, Any]] = None) -> str:
    """PREP-F — label RFID 70 × 22 mm (bawaan 203 dpi; profil printer bisa 300 dpi) + tulis EPC (^RFW,H).
    RF-01/RF-11 — EPC chip = EPC database (kanonik, divalidasi, TANPA potong); teks via ^FH."""
    snap = _snapshot(roll, tag.get("product_name", ""), tag.get("sku", ""), canonical_epc(epc))
    return tpl.render_zpl(snap, tpl.normalize_profile(profile), rfid=True)


# PRN-ERP — label QR 58 × 40: kolom teks x 200..448 (248 dot). Ukuran font per baris dari besar ke kecil (batas terbaca
# ±h20/w16); teks yang masih terlalu panjang dipotong TENGAH — dulu nama/nomor roll meluber melewati tepi label
# sehingga ujungnya (varian warna, digit akhir nomor roll) hilang. Susunan 6 baris (pemilik 18 Des): baris warna dan
# "PT · kode lama" ditambahkan di bawah (label 320 dot tinggi masih lega; ukuran label tidak berubah).
QR_TEXT_X, QR_TEXT_W = 200, 464 - 200 - 16
QR_ROWS = (("roll_no", 20, ((34, 34), (30, 28), (26, 24), (24, 20))),
           ("name", 64, ((22, 22), (20, 18), (20, 16))),
           ("qty", 96, ((24, 24), (22, 20), (20, 16))),
           ("lot", 128, ((22, 22), (20, 18), (20, 16))),
           ("color", 160, ((22, 22), (20, 18), (20, 16))),
           ("codes", 192, ((22, 22), (20, 18), (20, 16))))
#: Pemilik 22 Des — ukuran huruf tambahan baris kode QR untuk kode format baru 26–27 huruf (tinggi tetap 20 dot).
KODE_BARU_EXTRA = ((20, 15), (20, 14))
LABEL_PRODUCT_FIELDS = {"_id": 0, "id": 1, "name": 1, "sku": 1, "template_name": 1, "source_name": 1, "color": 1,
                        "color_code": 1, "legacy_sku": 1, "grade": 1, "template_id": 1, "origin": 1,
                        "variant_attrs.origin": 1, "variant_attrs.grade": 1, "bs_kiloan": 1}


def roll_lot_text(roll: Dict[str, Any]) -> str:
    """PRN-LABEL3 (pemilik) — baris LOT = lot dari Excel/opname PERSIS (`dye_lot`, juga `registration.lot`), lalu lot
    pemasok (`supplier_lot`), lalu "LOT-000000". Nomor lot ERP (`lot`, dan salinannya di `dye_lot` dari backfill
    `dye_lot = lot`) tidak dicetak."""
    return tpl.lot_text_of(roll.get("dye_lot"), (roll.get("registration") or {}).get("lot"), roll.get("supplier_lot"),
                           erp_lot=roll.get("lot"))


def qr_label_lines(roll: Dict[str, Any], product_name: str = "",
                   snap: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Baris teks label QR 58 × 40 (dot @203 dpi) sesudah menyusut/potong — dipakai ZPL & uji. `snap` = snapshot label
    (6 baris): nama = template_name, + baris warna & "PT · kode lama" (kode lama hanya bersama PT)."""
    c = tpl.label_content(snap or {})
    v2 = c["label_v"] >= 2
    # KODE Task 7 (P-12) — grade hanya bila kode produk yang TERCETAK membawanya (baris kode: tidak dicetak bila ada
    # kode lama, kode baru dipotong di tengah dengan ekor grade tetap); grade A tidak pernah ditulis.
    g_src = dict(snap or {})
    g_src["grade"] = g_src.get("grade") or roll.get("grade") or ""
    g_src["sku"] = g_src.get("sku") or roll.get("sku") or ""
    kode_teks = (c["codes_lead"] if c["sku_legacy"] and c["codes_lead"] else c["codes"]) if v2 else ""
    ukuran_kode = dict((r, s) for r, _y, s in QR_ROWS)["codes"]
    kode_fit = None
    if kode_teks and tpl.kode_baru(c["sku"]):
        # Pemilik 22 Des — kode format baru dicetak UTUH (tanpa kode lama): "PT · kode" bila muat, selain itu kode saja
        # (segmen PT ada di kode); huruf boleh sedikit lebih rapat (w15/w14) untuk kode 26–27 huruf; baru bila tetap tidak
        # muat → potong tengah (ekor warna + grade tetap, `fit_kode`).
        ukuran_kode = (*ukuran_kode, *KODE_BARU_EXTRA)
        for teks in dict.fromkeys((kode_teks, c["sku"])):
            f = tpl.fit_line(teks, QR_TEXT_W, ukuran_kode, mode="end")
            if not f["cut"]:
                kode_teks, kode_fit = teks, f
                break
    if kode_teks and kode_fit is None:
        kode_fit = tpl.fit_kode(kode_teks, c["sku"], QR_TEXT_W, ukuran_kode)
    grade = tpl.grade_tampil(tpl.label_content(g_src), kode_fit["text"] if kode_fit else "")
    texts = {"roll_no": roll.get("roll_no") or "",
             "name": (c["title"] if v2 else "") or product_name or roll.get("product_name") or "",
             "qty": f"{tpl._fmt_qty(roll.get('length_remaining') or roll.get('length') or 0, roll.get('unit', 'm'))}"
                    + (f"  Grade {grade}" if grade else ""),
             # PRN-LABEL3 — lot persis (snapshot v3 `lot_text`); snapshot lama: cara lama
             "lot": (snap or {}).get("lot_text") or f"Lot {roll.get('lot') or roll.get('supplier_lot') or '-'}",
             "color": c["color"] if v2 else "",
             "codes": kode_teks}
    out = []
    for role, y, sizes in QR_ROWS:
        if role in ("color", "codes") and not texts[role]:
            continue
        f = kode_fit if role == "codes" else tpl.fit_line(texts[role], QR_TEXT_W, sizes, mode="middle")
        out.append({"role": role, "x": QR_TEXT_X, "y": y, **f})
    return out


def generate_qr_zpl(roll: Dict[str, Any], product_name: str = "", snap: Optional[Dict[str, Any]] = None) -> str:
    """ZPL label 58×40 mm (203dpi ≈ 464×320 dot) dengan QR NOMOR ROLL (tanpa encode RFID) —
    isi QR sama dengan label browser, jadi HP gudang memindainya lewat GET /rfid/lookup."""
    lines = ["^XA", "^CI28", "^PW464", "^LL320", f"^FO16,16^BQN,2,6^FH_^FDQA,{zpl_field(roll.get('roll_no'), 30)}^FS"]
    for ln in qr_label_lines(roll, product_name, snap):
        lines.append(f"^FO{ln['x']},{ln['y']}^A0N,{ln['h']},{ln['w']}^FH_^FD{zpl_field(ln['text'], ln['max_chars'])}^FS")
    lines.append("^XZ")
    return "\n".join(lines)


async def label_context(rolls: List[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    """PRN-ERP — data label 6 baris SAAT JOB DIBUAT: produk per `roll.product_id` (template_name, source_name, warna,
    kode warna, kode lama, grade) + kode singkat PT pemilik roll (`core_utils.entity_code`, mis. "KSC")."""
    from core_utils import entity_code
    pids = sorted({r.get("product_id") for r in rolls if r.get("product_id")})
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": pids}}, LABEL_PRODUCT_FIELDS)} if pids else {}
    # PRN-LABEL3 — nama induk & asal dibaca dari INDUK saat job dibuat (nama induk yang diganti langsung tercetak walau
    # `products.template_name` salinan belum diperbarui).
    tids = sorted({p.get("template_id") for p in prods.values() if p.get("template_id")})
    tpls = {t["id"]: t async for t in db.product_templates.find(
        {"id": {"$in": tids}}, {"_id": 0, "id": 1, "name": 1, "origin": 1, "axes.key": 1})} if tids else {}
    for p in prods.values():
        t = tpls.get(p.get("template_id")) or {}
        p["_template"] = {"id": t.get("id") or "", "name": t.get("name") or "", "origin": t.get("origin") or "",
                          "axes": t.get("axes") or []}
    pts = {e: await entity_code(e) for e in sorted({r.get("owner_entity_id") for r in rolls if r.get("owner_entity_id")})}
    return prods, pts


def _snapshot(roll: Dict[str, Any], product_name: str, sku: str, epc: Optional[str],
              product: Optional[Dict[str, Any]] = None, pt_code: str = "") -> Dict[str, Any]:
    """Isi label yang DIBEKUKAN di item job (`label`). `product` diberi → susunan 6 baris (`label_v` 2); tanpa produk
    → bentuk lama (judul = nama produk). Grade: roll dulu, lalu produk."""
    p = product or {}
    snap = {"product_name": product_name or p.get("name") or "", "sku": sku or roll.get("sku") or p.get("sku") or "",
            "roll_no": roll.get("roll_no", ""), "lot": roll.get("lot") or roll.get("supplier_lot") or "",
            "qty": float(roll.get("length_remaining") or 0), "unit": roll.get("unit", "meter"),
            "grade": roll.get("grade") or p.get("grade") or "", "epc": epc or "",
            # BSK — kata di label ("Roll" bawaan); potongan contoh menyebut jenisnya ("Hanger RL-1-1")
            "kata": "Karung" if roll.get("bentuk") == "karung" else (roll.get("is_sample_cut") and roll.get("sample_jenis")) or "Roll"}
    # PRN-LABEL3 — lot persis + angka besar (satuan singkat) dibekukan untuk SEMUA snapshot baru
    snap["lot_text"] = roll_lot_text(roll)
    snap["qty_big"] = tpl.qty_big_text(snap["qty"], snap["unit"])
    if product is not None:
        t = p.get("_template") or {}
        origin = (p.get("origin") or (p.get("variant_attrs") or {}).get("origin") or t.get("origin") or "")
        from services.grade_variant_service import grade_dalam_kode
        snap.update({"label_v": tpl.LABEL_V, "template_name": tpl._c(t.get("name") or p.get("template_name")),
                     "source_name": tpl._c(p.get("source_name")), "color": tpl._c(p.get("color")),
                     "color_code": tpl._c(p.get("color_code")), "legacy_sku": tpl._c(p.get("legacy_sku")),
                     "pt_code": tpl._c(pt_code), "origin_text": tpl.origin_text(origin),
                     # KODE Task 7 (P-12) — grade yang dibawa KODE produk ("" = kode tanpa grade) → `grade_tertulis`
                     "grade_kode": grade_dalam_kode({**p, "sku": snap["sku"]}, t if t.get("id") else None) or ""})
    return snap


def _item_snapshot(it: Dict[str, Any]) -> Dict[str, Any]:
    """Snapshot isi label item (data job lama tanpa `label` → dibangun dari field item)."""
    return dict(it.get("label") or {
        "product_name": it.get("product_name", ""), "sku": it.get("sku", ""), "roll_no": it.get("roll_no", ""),
        "lot": it.get("lot", ""), "qty": it.get("qty", 0), "unit": it.get("unit", ""), "grade": it.get("grade", ""),
        "epc": it.get("epc") or ""})


def render_item(kind: str, it: Dict[str, Any], profile: Dict[str, Any]) -> str:
    return tpl.render_zpl(_item_snapshot(it), profile, rfid=kind in RFID_WRITE_KINDS)


def _new_item(kind: str, roll: Dict[str, Any], *, tag: Optional[Dict[str, Any]], product_name: str, sku: str,
              zpl: Optional[str] = None, product: Optional[Dict[str, Any]] = None, pt_code: str = "") -> Dict[str, Any]:
    epc = (tag or {}).get("epc")
    snap = _snapshot(roll, product_name, sku, epc, product, pt_code)
    profile = tpl.normalize_profile(None)
    if zpl is None:
        zpl = generate_qr_zpl(roll, product_name, snap) if kind == "qr_label" \
            else tpl.render_zpl(snap, profile, rfid=kind in RFID_WRITE_KINDS)
    return {
        "item_id": new_id("rpi"), "roll_id": roll["id"], "roll_no": roll.get("roll_no", ""),
        "tag_id": (tag or {}).get("id"), "epc": epc, "sku": snap["sku"], "product_name": product_name,
        "lot": roll.get("lot", ""), "qty": snap["qty"], "unit": roll.get("unit", "meter"), "grade": snap["grade"],
        "label": snap, "zpl": zpl, "payload_sha256": tpl.payload_sha256(zpl), "profile_key": tpl.profile_key(profile),
        "status": "pending", "print_status": None, "encode_status": None, "results": [], "effects": None,
    }


async def allocate_epc() -> str:
    """EPC baru dari sistem yang BELUM PERNAH ada di `rfid_tags` (status apa pun) — EPC lama tak pernah dipakai ulang."""
    for _ in range(12):
        epc = rfid_service.generate_epc()
        if not await db.rfid_tags.find_one({"epc": epc}, {"_id": 1}):
            return epc
    raise HTTPException(status_code=500, detail="Gagal membuat EPC unik — coba lagi.")


async def _new_job(kind: str, items: List[Dict[str, Any]], wh_id: str, owner: Optional[str], actor_name: str,
                   source: str = "", extra: Optional[Dict[str, Any]] = None, job_id: Optional[str] = None) -> Dict[str, Any]:
    for it in items:
        it["reprint"] = bool(await _prints_count(it["roll_id"]))
    wh = await db.warehouses.find_one({"id": wh_id}, {"_id": 0, "name": 1}) or {}
    from services.rfid_print_plan import source_label
    source = (source or "").strip()[:160]
    job = {
        "id": job_id or new_id("rpj"), "kind": kind, "source": source, "revision": 1,
        # Paket A — asal dokumen terbaca manusia (Antrean Printer, rincian job, tugas C5 "Cek label cetak")
        "source_label": await source_label(source),
        "job_number": await next_doc_number("rfid_print_jobs", "job_number", "PJ"),
        "warehouse_id": wh_id, "warehouse_name": wh.get("name", ""),
        "owner_entity_id": owner, "status": "queued",
        "items": items, "item_count": len(items),
        "counts": {"pending": len(items), "started": 0, "confirmed": 0, "failed": 0, "unknown": 0, "follow_up": 0},
        "review_open": 0, "print_attempts": 0, "attempts": [],
        "created_at": now_iso(), "created_by": actor_name, "printed_at": None, "verified_at": None,
        **(extra or {}),
    }
    await db.rfid_print_jobs.insert_one(dict(job))
    await ensure_indexes()
    return job


#: Pesanan label QR yang job-nya belum tersimpan dianggap basi sesudah selang ini (batas teknis, bukan aturan bisnis).
QR_CLAIM_ORPHAN_S = 60


async def _pesan_label_qr(roll: Dict[str, Any], job_id: str) -> Optional[str]:
    """G1-B — satu roll hanya punya SATU label QR yang masih menunggu: pesanan atomik di roll (`label_qr_job`). Pesanan
    lama yang labelnya sudah keluar/dibatalkan diambil alih. → None (dapat) atau kalimat sebab dilewati."""
    from datetime import datetime, timedelta, timezone
    cur = roll.get("label_qr_job") or {}
    for _ in range(3):
        lama = cur.get("id")
        if lama and lama != job_id:
            hj = await db.rfid_print_jobs.find_one({"id": lama}, {"_id": 0, "job_number": 1, "items.roll_id": 1,
                                                                  "items.status": 1})
            if hj:
                if any(i.get("roll_id") == roll["id"] and i.get("status") in ("pending", "started", None)
                       for i in hj.get("items") or []):
                    return f"Label roll ini masih menunggu di antrean {hj.get('job_number') or lama} — cukup satu label."
            elif (cur.get("at") or "") >= (datetime.now(timezone.utc) - timedelta(seconds=QR_CLAIM_ORPHAN_S)).isoformat():
                return "Label roll ini baru saja diminta — cukup satu label. Muat ulang daftar."
        won = await db.inventory_rolls.update_one(
            {"id": roll["id"], "label_qr_job.id": lama if lama else {"$in": [None, ""]}},
            {"$set": {"label_qr_job": {"id": job_id, "at": now_iso()}}})
        if won.modified_count == 1:
            return None
        cur = (await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0, "label_qr_job": 1}) or {}).get(
            "label_qr_job") or {}
    return "Label roll ini baru saja diminta — cukup satu label. Muat ulang daftar."


async def create_qr_label_job(roll_ids: List[str], scope_ids: List[str], actor_name: str,
                              source: str = "", *, tujuan: Optional[Dict[str, Any]] = None, user_id: str = "",
                              extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Antrean label QR (kind=qr_label) — satu antrean printer bersama dengan tag RFID, tanpa encode. G1-B — `tujuan` =
    printer tujuan (`rfid_printer_tujuan`, gudang mana pun); roll yang label QR-nya masih menunggu dilewati beralasan
    (`skipped`), semuanya masih menunggu → 409."""
    if not roll_ids:
        raise HTTPException(status_code=400, detail="Pilih minimal satu roll")
    from services import rfid_print_plan as plan
    # Paket A (20 Des) — label keluar menurut URUTAN permintaan (urutan dokumen/pilihan), bukan urutan id roll.
    rolls, missing = await plan.rolls_in_order(roll_ids)
    if missing:
        raise HTTPException(status_code=404, detail="Sebagian roll tidak ditemukan")
    wh_id = rolls[0].get("warehouse_id")
    for roll in rolls:
        if roll.get("owner_entity_id") not in scope_ids:
            raise HTTPException(status_code=403, detail=f"Roll {roll.get('roll_no')} di luar entitas Anda")
        if roll.get("warehouse_id") != wh_id:
            raise HTTPException(status_code=400, detail="Semua roll dalam satu job harus di gudang yang sama")
    prods, pts = await label_context(rolls)
    items: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    job_id = new_id("rpj")
    try:
        for r in rolls:
            sebab = await _pesan_label_qr(r, job_id)
            if sebab:
                skipped.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "code": "di_antrean", "reason": sebab})
                continue
            p = prods.get(r.get("product_id"))
            items.append(_new_item("qr_label", r, tag=None, product_name=(p or {}).get("name", ""),
                                   sku=r.get("sku") or (p or {}).get("sku", ""), product=p,
                                   pt_code=pts.get(r.get("owner_entity_id"), "")))
            items[-1]["seq"] = len(items)
        if not items:
            raise HTTPException(status_code=409, detail=skipped[0]["reason"] if len(skipped) == 1 else (
                f"{len(skipped)} label yang dipilih masih menunggu di antrean printer — tidak perlu dicetak lagi."))
        job = await _new_job("qr_label", items, wh_id, rolls[0].get("owner_entity_id"), actor_name, source, job_id=job_id,
                             extra={**(tujuan or {}), **(extra or {}), "created_by_user_id": user_id,
                                    **({"skipped": skipped[:200]} if skipped else {})})
    except Exception:
        await db.inventory_rolls.update_many({"id": {"$in": [r["id"] for r in rolls]}, "label_qr_job.id": job_id},
                                             {"$unset": {"label_qr_job": ""}})
        raise
    out = safe_doc(job)
    # PRN-ERP M14 — sejak B1 printer bawaan hanya tag RFID: tanpa printer ber-kemampuan Label QR, job ini menunggu
    # selamanya. Peringatan ikut jawaban (job tetap dibuat — printer bisa dinyalakan untuk QR kemudian). Paket B — juga
    # tampil di rincian job & Antrean Printer (`plan.job_context`), tidak hanya di jawaban pembuatan.
    pr = await plan.kesiapan_job(job)
    if pr["state"] == "no_printer" or (tujuan and pr["warning"]):
        out["printer_warning"] = pr["warning"]
    return out


async def _rollback_new_tags(tag_ids: List[str]) -> None:
    """RF-14 — job gagal di tengah: tag yang BARU lahir di job ini dicabut (roll kembali tanpa tag)."""
    for tid in tag_ids:
        t = await db.rfid_tags.find_one_and_delete({"id": tid, "status": "pending_print"}, projection={"_id": 0})
        if t:
            await _lepas_klaim_pengganti(t.get("replaces_tag_id"), tid)   # G1-B — tag lama bebas diganti lagi
            await db.inventory_rolls.update_one({"id": t["roll_id"], "rfid_tag_id": tid}, {"$set": {
                "rfid_tag_id": None, "rfid_epc": "", "tracking_mode": "barcode", "updated_at": now_iso()}})


async def create_print_job(roll_ids: List[str], scope_ids: List[str],
                           actor_name: str, source: str = "", ganti_tag_kode: Optional[bool] = None, *,
                           ganti: Optional[Dict[str, Dict[str, Any]]] = None, tujuan: Optional[Dict[str, Any]] = None,
                           user_id: str = "", extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Job tag RFID untuk roll dalam URUTAN permintaan (Paket A, 20 Des): satu permintaan = satu job berisi N label,
    item ber-`seq` 1…N. Paket B — roll yang tidak boleh dicetak DILEWATI dengan alasan (`skipped`), bukan menggagalkan
    seluruh job: bukan stok fisik, masih di antrean/tinjauan, chip sudah terbukti / EPC dari chip lain (pengaman EPC:
    chip kedua ber-EPC sama tidak pernah dibuat — lihat `rfid_print_plan.classify`). Semua dilewati → 409.

    KODE Task 8 (R-T8a) — roll yang label RFID-nya mencetak kode produk LAMA dan tag hidupnya tidak boleh ditulis ulang
    diganti tagnya (EPC baru) dalam SATU job "Ganti tag" (`replace_tags`); `ganti_tag_kode` = pelaku memegang izin ganti
    tag (`wms.approve`, router); None = pemanggil internal (tidak dialihkan).

    G1-B — `ganti` = {roll_id: tag lama yang masih hidup}: label roll itu memuat EPC BARU sebagai calon pengganti; tag
    lama tetap berlaku sampai label barunya terkonfirmasi tercetak. `tujuan` = printer tujuan (gudang mana pun);
    `extra` = field tambahan dokumen job."""
    if not roll_ids:
        raise HTTPException(status_code=400, detail="Pilih minimal satu roll")
    from services import rfid_print_plan as plan
    rolls, missing = await plan.rolls_in_order(roll_ids)
    if missing:
        raise HTTPException(status_code=404, detail="Sebagian roll tidak ditemukan")
    # AX-06 — validasi SELURUH roll sebelum efek samping (encode); satu job = satu owner + satu gudang
    for roll in rolls:
        if roll.get("owner_entity_id") not in scope_ids:
            raise HTTPException(status_code=403, detail=f"Roll {roll.get('roll_no')} di luar entitas Anda")
    if len({r.get("owner_entity_id") for r in rolls}) > 1:
        raise HTTPException(status_code=400, detail="Semua roll dalam satu job harus milik badan usaha yang sama")
    if len({r.get("warehouse_id") for r in rolls}) > 1:
        raise HTTPException(status_code=400, detail="Semua roll dalam satu job harus di gudang yang sama")
    decisions = await plan.classify(rolls)
    # KODE Task 8 — `ganti_tag_kode` = pelaku berizin wms.approve (router); None = pemanggil internal (tidak dialihkan).
    kode_ids = await plan.cetak_ulang_kode(rolls, decisions, ganti_tag_kode)
    if kode_ids:   # R-T8a — label berkode lama di tag hidup: GANTI TAG massal (satu job), sisanya jalur tag biasa
        return await _ganti_tag_kode_lalu_sisa(rolls, decisions, kode_ids, scope_ids, actor_name, source, tujuan, user_id)
    ganti = ganti or {}
    for d in decisions:   # G1-B — tag lama yang chip-nya sudah terbukti: labelnya memuat EPC baru (calon pengganti)
        if d["roll_id"] in ganti and d.get("code") not in ("bukan_stok", "di_antrean"):
            d.update(action="retag", code="ganti_tag", reason=plan.ACTION_LABEL["new_epc"])
    plan_of = {d["roll_id"]: d for d in decisions}
    skipped = [{k: d[k] for k in ("roll_id", "roll_no", "code", "reason")} for d in decisions if d["action"] == "skip"]
    rolls = [r for r in rolls if plan_of[r["id"]]["action"] != "skip"]
    if not rolls:
        status = 409 if any(s["code"] == "di_antrean" for s in skipped) else 400
        raise HTTPException(status_code=status, detail=plan.nothing_to_print(decisions))
    items, wh_id, owner = [], rolls[0].get("warehouse_id"), rolls[0].get("owner_entity_id")
    prods, pts = await label_context(rolls)   # PRN-ERP — isi label 6 baris dibekukan saat job dibuat
    job_id = new_id("rpj")
    born: List[str] = []
    try:
        for roll in rolls:
            tag = None
            lama = ganti.get(roll["id"])
            if lama:
                # G1-B — calon pengganti: roll TETAP memegang tag lama; tag lama diklaim atomik (satu calon saja)
                sebab = await _siapkan_klaim_pengganti(lama["id"])
                if sebab:
                    skipped.append(_skip_row(roll, "di_antrean", None, sebab))
                    continue
                try:
                    tag = await rfid_service.encode_tag(
                        roll["id"], scope_ids, epc=await allocate_epc(), actor_name=actor_name, status="pending_print",
                        pengganti_dari=lama, extra={"epc_source": "system", "print_job_id": job_id, "label_pending": False,
                                                    "print_reserved_at": now_iso()})
                except HTTPException as e:
                    if e.status_code not in (400, 409):
                        raise
                    skipped.append(_skip_row(roll, "di_antrean", None, _kalimat(e)))
                    continue
                born.append(tag["id"])
            elif roll.get("rfid_tag_id"):
                tag = await db.rfid_tags.find_one({"id": roll["rfid_tag_id"],
                                                   "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0})
                if not tag:   # M-4 — tautan tag basi (tag tidak hidup): dilepas atomik, roll mendapat EPC baru
                    await db.inventory_rolls.update_one(
                        {"id": roll["id"], "rfid_tag_id": roll["rfid_tag_id"]},
                        {"$set": {"rfid_tag_id": None, "rfid_epc": "", "tracking_mode": "barcode", "updated_at": now_iso()}})
            if tag:
                # I-1 (review A–D) — RESERVASI ATOM tag untuk job ini sebelum job disisipkan: dua permintaan bersamaan
                # tidak pernah sama-sama mengantrekan EPC yang sama (dua chip ber-EPC sama). Kalah → roll dilewati.
                got, holder, why, detail = await reserve_tag(tag["id"], job_id)
                busy = None if got else {"job_number": holder or "lain (sedang dibuat)"}
                if why == "tautan_basi":   # review N2-6 — tag pensiun di sela: tautan basi dilepas, EPC baru (di bawah)
                    await db.inventory_rolls.update_one(
                        {"id": roll["id"], "rfid_tag_id": tag["id"]},
                        {"$set": {"rfid_tag_id": None, "rfid_epc": "", "tracking_mode": "barcode", "updated_at": now_iso()}})
                    tag, busy = None, None
                elif got:
                    # PREP-F — job lama tanpa reservasi (dibuat sebelum I-1) yang masih memuat tag ini → tetap terkunci.
                    old = await _job_items_with_tag(tag["id"], ["pending", "started", "unknown"])
                    # review N-1 — label tag ini terkonfirmasi tercetak di job lain SESUDAH `classify` (pesanan sudah
                    # dilepas; penanda bukti bisa belum tertulis bila efeknya gagal) → chip terbukti, tidak dicetak lagi.
                    done = None if old else await _job_items_with_tag(tag["id"], ["confirmed"])
                    if (old and old.get("id") != job_id) or done:
                        await release_tag_reservations(job_id, [tag["id"]])
                        busy, why = (old, "di_antrean") if old else (done, "chip_terbukti")
                if tag is not None and (busy or why in ("chip_terbukti", "epc_luar", "epc_simulasi")):
                    skipped.append(_skip_row(roll, why or "di_antrean", busy, detail))
                    continue
            if not tag:
                # RF-14 — tag job baru = pending_print: belum dianggap ada sampai printer mengakui cetak.
                # PREP-F — EPC dibuat sistem & dijamin belum pernah terbit (tag bawaan dianggap tidak unik).
                try:
                    tag = await rfid_service.encode_tag(roll["id"], scope_ids, epc=await allocate_epc(),
                                                        actor_name=actor_name, status="pending_print")
                except HTTPException as e:
                    # review N2-5 — roll ini baru saja diberi tag / berubah oleh permintaan lain (400 "sudah memiliki tag",
                    # 409 STATE_CHANGED): roll dilewati, bukan seluruh job gagal.
                    if e.status_code not in (400, 409):
                        raise
                    skipped.append(_skip_row(roll, "di_antrean", None,
                                             "Roll ini baru saja diberi tag / diubah proses lain — muat ulang lalu cetak "
                                             "lagi bila perlu."))
                    continue
                born.append(tag["id"])
                # review N-3 — pesanan tag baru BERSYARAT (CAS kosong): permintaan lain yang memesannya di sela encode
                # menang; tag itu miliknya (tidak ditimpa, tidak dicabut), roll ini dilewati.
                won = await db.rfid_tags.update_one(
                    {"id": tag["id"], "print_job_id": {"$in": [None, ""]}},
                    {"$set": {"epc_source": "system", "print_job_id": job_id, "print_reserved_at": now_iso()}})
                if won.modified_count != 1:
                    born.remove(tag["id"])
                    skipped.append(_skip_row(roll, "di_antrean", None))
                    continue
            try:
                canonical_epc(tag["epc"])
            except ValueError as e:
                raise HTTPException(status_code=400, detail=f"Roll {roll.get('roll_no')}: {e} Retire & encode ulang tag ini.")
            items.append(_new_item("rfid_tag", roll, tag=tag, product_name=tag.get("product_name", ""),
                                   sku=tag.get("sku", ""), product=prods.get(roll.get("product_id")),
                                   pt_code=pts.get(roll.get("owner_entity_id"), "")))
            # PRN-ERP K-A — tag lahir DI job ini? Pembatalan hanya memensiunkan tag yang lahir di job itu (tag lama roll
            # yang dipakai ulang mungkin sudah tertempel fisik dari cetak sebelumnya).
            items[-1]["tag_born"] = tag["id"] in born
            if lama:
                items[-1].update(replaces_tag_id=lama["id"], replaces_epc=lama.get("epc"))
            items[-1]["seq"] = len(items)     # Paket A — nomor urut cetak (urutan permintaan)
            if len(items) % 100 == 0:         # review N2-3 — dokumen besar: pesanan diperpanjang berkala
                await db.rfid_tags.update_many({"print_job_id": job_id, "id": {"$in": [i["tag_id"] for i in items]}},
                                               {"$set": {"print_reserved_at": now_iso()}})
        # review N2-3 — pesanan diperpanjang & DIPERIKSA tepat sebelum sisip: tag yang pesanannya hilang (sapuan / ambil
        # alih saat pembuatan sangat lama) dilewati — tidak pernah dua job memegang tag yang sama.
        mine = [it["tag_id"] for it in items if it.get("tag_id")]
        if mine:
            res = await db.rfid_tags.update_many({"id": {"$in": mine}, "print_job_id": job_id},
                                                 {"$set": {"print_reserved_at": now_iso()}})
            if res.matched_count < len(mine):
                ours = {t["id"] async for t in db.rfid_tags.find({"id": {"$in": mine}, "print_job_id": job_id},
                                                                 {"_id": 0, "id": 1})}
                kept = []
                for it in items:
                    if it.get("tag_id") and it["tag_id"] not in ours:
                        if it["tag_id"] in born:
                            born.remove(it["tag_id"])   # dipegang permintaan lain: tidak dicabut
                        skipped.append({"roll_id": it["roll_id"], "roll_no": it.get("roll_no", ""), "code": "di_antrean",
                                        "reason": "Pesanan tag roll ini diambil job lain saat job dibuat — tidak dicetak "
                                                  "di sini."})
                        continue
                    it["seq"] = len(kept) + 1
                    kept.append(it)
                items = kept
        if not items:
            raise HTTPException(status_code=409, detail=plan.nothing_to_print(
                [{"action": "skip", **s} for s in skipped]))
        job = await _new_job("rfid_tag", items, wh_id, owner, actor_name, source, job_id=job_id,
                             extra={"skipped": skipped[:200], "requested_count": len(decisions), **(tujuan or {}),
                                    "created_by_user_id": user_id, **(extra or {})})
    except Exception:
        await _rollback_new_tags(born)
        await release_tag_reservations(job_id)
        raise
    for it in items:
        if it["tag_id"] in born:
            await tag_event(it["roll_id"], it["tag_id"], it["epc"], "encoded", by=actor_name, job_id=job["id"],
                            item_id=it["item_id"], note="EPC dibuat sistem untuk dicetak")
    out = safe_doc(job)
    pr = await plan.kesiapan_job(job)   # Paket A — B5: peringatan juga untuk job RFID (G1-B: printer tujuan)
    if pr["warning"]:
        out["printer_warning"] = pr["warning"]
    return out


#: KODE Task 8 — catatan otomatis ganti tag karena kode produk berubah (jalur Cetak & Verifikasi / dokumen).
KODE_RETAG_NOTE = "Kode produk diganti ke format baru — EPC baru ditulis ke chip, label lama dicabut"


async def _ganti_tag_kode_lalu_sisa(rolls: List[Dict[str, Any]], decisions: List[Dict[str, Any]], kode_ids: set,
                                    scope_ids: List[str], actor_name: str, source: str,
                                    tujuan: Optional[Dict[str, Any]] = None, user_id: str = "") -> Dict[str, Any]:
    """KODE Task 8 (R-T8a) — permintaan cetak yang memuat roll berlabel kode lama di tag HIDUP (`kode_ids`): SATU job
    "Ganti tag" (`_ganti_tag_massal`: EPC baru ditulis ke chip, tag lama pensiun sesudah label baru terkonfirmasi) untuk
    roll itu dalam urutan permintaan; roll lain lewat `create_print_job` seperti biasa. Jawaban = job tag biasa (+ `retag_job` ringkas)
    atau, bila tidak ada roll lain yang bisa dicetak, job ganti tag itu sendiri (+ `replaced`, `ditolak`, `skipped`).
    Dulu (Task 4) roll ini dicetak ulang sebagai label TEKS di stok berchip → chip label baru tak tertulis (EPC pabrik =
    bacaan nyasar) dan stiker lama yang dicabut membawa chip satu-satunya."""
    from services import rfid_print_plan as plan
    kode = [r["id"] for r in rolls if r["id"] in kode_ids]
    sisa = [r["id"] for r in rolls if r["id"] not in kode_ids]
    lain = [{k: d[k] for k in ("roll_id", "roll_no", "code", "reason")} for d in decisions
            if d["action"] == "skip" and d["roll_id"] not in kode_ids]
    ganti = await _ganti_tag_massal(kode, scope_ids, actor_name, "kode_berubah", KODE_RETAG_NOTE, source="retag",
                                    tujuan=tujuan, user_id=user_id)
    ditolak = [{k: d.get(k) for k in ("roll_id", "roll_no", "code", "reason")} for d in ganti["ditolak"]]

    def _jawab_ganti(skipped: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {**ganti["job"], "replaced": ganti["replaced"], "ditolak": ganti["ditolak"], "skipped": skipped}
    if not sisa:
        if not ganti["job"]:
            raise HTTPException(status_code=_status_ditolak(ganti["ditolak"]),
                                detail=plan.nothing_to_print([{"action": "skip", **d} for d in ditolak + lain]))
        return _jawab_ganti(ditolak + lain)
    try:
        out = await create_print_job(sisa, scope_ids, actor_name, source, tujuan=tujuan, user_id=user_id)
    except HTTPException as exc:
        if exc.status_code not in (400, 409) or not ganti["job"]:
            raise
        return _jawab_ganti(ditolak + lain)
    if ganti["job"]:
        out["retag_job"] = {"id": ganti["job"]["id"], "job_number": ganti["job"].get("job_number"),
                            "item_count": ganti["job"]["item_count"], "source": ganti["job"].get("source"),
                            "reason_code": "kode_berubah", "replaced": ganti["replaced"], "ditolak": ganti["ditolak"]}
    out["skipped"] = list(out.get("skipped") or []) + ditolak
    return out


# ─── I-1 (review A–D) — reservasi tag per job cetak ─────────────────────────────
# Pesanan tanpa job sama sekali (proses mati di tengah pembuatan job) dianggap basi sesudah selang ini — batas teknis
# keselamatan seperti `LEASE_SECONDS` (bukan aturan bisnis): pembuatan job normal selesai dalam hitungan detik.
RESERVATION_ORPHAN_S = 600


def _skip_row(roll: Dict[str, Any], code: str, holder: Optional[Dict[str, Any]],
              detail: Optional[str] = None) -> Dict[str, Any]:
    """Baris "dilewati" dari pembuatan job. Review N2-6 — sebab bukti chip dari `reserve_tag` (`detail`) dipakai apa
    adanya (bukan selalu "baru saja terkonfirmasi tercetak")."""
    from services.rfid_print_plan import RETAG_HINT
    no = (holder or {}).get("job_number") or (holder or {}).get("id") or "lain (sedang dibuat)"
    if code == "chip_terbukti":
        why = detail or f"label RFID roll ini baru saja terkonfirmasi tercetak ({no})"
        reason = f"Chip sudah terbukti: {why} — chip kedua ber-EPC sama tidak boleh dibuat. {RETAG_HINT}"
    elif code in ("epc_luar", "epc_simulasi"):
        reason = f"{detail} {RETAG_HINT}"
    else:
        reason = detail or f"Masih di antrean / tinjauan cetak {no} — selesaikan job itu dulu."
    return {"roll_id": roll["id"], "roll_no": roll.get("roll_no", ""), "code": code, "reason": reason}


def _kalimat(e: HTTPException) -> str:
    """Kalimat galat untuk manusia (galat terstruktur `{code, message}` maupun teks)."""
    d = e.detail
    return str(d.get("message") or d.get("code") or "") if isinstance(d, dict) else str(d)


# ─── G1-B — label pengganti: tag lama tetap berlaku sampai label barunya terkonfirmasi tercetak ──────────────
async def _lepas_klaim_pengganti(old_id: Optional[str], new_id: Optional[str]) -> None:
    """Calon pengganti `new_id` gugur atau sudah dipakai → tag lama bebas dari klaimnya."""
    if old_id and new_id:
        await db.rfid_tags.update_one({"id": old_id, "replacement_tag_id": new_id},
                                      {"$unset": {"replacement_tag_id": "", "replacement_at": ""}})


async def _siapkan_klaim_pengganti(old_id: str) -> Optional[str]:
    """Tag lama siap diberi calon pengganti? Pesanan cetak atau calon lama yang sudah tidak berlaku (label gagal, batal,
    proses mati di tengah) dibersihkan; yang masih berjalan → kalimat sebab roll dilewati."""
    from datetime import datetime, timedelta, timezone
    from services.rfid_print_plan import open_item
    basi = (datetime.now(timezone.utc) - timedelta(seconds=RESERVATION_ORPHAN_S)).isoformat()
    old = await db.rfid_tags.find_one({"id": old_id}, {"_id": 0}) or {}
    proyeksi = {"_id": 0, "id": 1, "job_number": 1, "status": 1, "items.tag_id": 1, "items.status": 1, "items.effects": 1,
                "items.resolution": 1, "items.conflict": 1, "items.item_id": 1, "items.encode_status": 1}

    async def _terbuka(jid: Optional[str], tid: str, sejak: str) -> Optional[str]:
        hj = await db.rfid_print_jobs.find_one({"id": jid} if jid else {"items.tag_id": tid}, proyeksi)
        if not hj:
            return "Label roll ini sedang disiapkan di permintaan lain — muat ulang daftar." if sejak >= basi else None
        if any(i.get("tag_id") == tid and open_item(i, hj.get("status")) for i in hj.get("items") or []):
            return f"Masih di antrean / tinjauan cetak {hj.get('job_number') or hj['id']} — selesaikan atau batalkan dulu."
        return None
    if old.get("print_job_id"):
        sebab = await _terbuka(old["print_job_id"], old_id, old.get("print_reserved_at") or "")
        if sebab:
            return sebab
        await db.rfid_tags.update_one({"id": old_id, "print_job_id": old["print_job_id"]}, {"$set": {"print_job_id": None}})
    calon_id = old.get("replacement_tag_id")
    if calon_id:
        calon = await db.rfid_tags.find_one({"id": calon_id}, {"_id": 0})
        if calon and calon.get("status") == "pending_print":
            sebab = await _terbuka(calon.get("print_job_id"), calon_id, calon.get("encoded_at") or "")
            if sebab:
                return sebab
            hj = await db.rfid_print_jobs.find_one({"items.tag_id": calon_id}, proyeksi)
            if hj and any(i.get("tag_id") == calon_id and i.get("status") == "confirmed" and i.get("effects") != "done"
                          for i in hj["items"]):   # label sudah tercetak, penukaran tag tinggal diselesaikan
                await apply_item_effects(hj["id"])
                return "Label pengganti roll ini baru saja tercetak — muat ulang daftar."
            await _retire_live_tag(calon_id, "replacement_superseded", "Sistem", statuses=("pending_print",),
                                   note="Calon tag pengganti sebelumnya tidak jadi dipakai — diganti permintaan baru")
        elif calon and calon.get("status") == "active":   # tak terduga: calon sudah aktif tetapi klaim belum dilepas
            return "Tag roll ini baru saja berganti — muat ulang daftar."
        await _lepas_klaim_pengganti(old_id, calon_id)
    return None


def sebab_pengganti_basi(it: Dict[str, Any], roll: Dict[str, Any]) -> Optional[str]:
    """Label pengganti tidak lagi boleh dicetak? → kunci `CANCEL_REASONS`, atau None. Diperiksa saat printer akan memulai
    label: tag roll sudah berganti lewat jalan lain (alat pindai menulis chip), atau roll sudah berangkat (label baru
    tidak bisa ditempel, dan tag yang ditunggu di tujuan masih tag lama)."""
    if not it.get("replaces_tag_id"):
        return None
    if roll.get("rfid_tag_id") != it["replaces_tag_id"]:
        return "tag_berubah"
    return "roll_bergerak" if (roll.get("active_movement") or {}).get("id") else None


async def _tautkan_pengganti(job: Dict[str, Any], it: Dict[str, Any], actor: str) -> bool:
    """Label pengganti TERKONFIRMASI tercetak → roll memegang tag barunya (CAS: hanya bila roll masih memegang tag lama
    atau tanpa tag). Idempoten. Roll sudah memegang tag lain → calon ini dipensiunkan, tag yang berlaku tidak disentuh."""
    new_id, old_id = it.get("tag_id"), it.get("replaces_tag_id")
    new = await db.rfid_tags.find_one({"id": new_id, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0})
    if not new:   # calon sudah dipensiunkan (roll jadi karung / dihapus)
        await _lepas_klaim_pengganti(old_id, new_id)
        return False
    won = await db.inventory_rolls.find_one_and_update(
        {"id": it["roll_id"], "rfid_tag_id": {"$in": [old_id, None, ""]}},
        {"$set": {"rfid_tag_id": new_id, "rfid_epc": new.get("epc") or "", "tracking_mode": "rfid", "updated_at": now_iso()},
         "$unset": {"journey.verified_tag_id": ""}},   # bukti verifikasi milik tag lama gugur
        projection={"_id": 0, "owner_entity_id": 1, "warehouse_id": 1})
    if not won:
        roll = await db.inventory_rolls.find_one({"id": it["roll_id"]}, {"_id": 0, "rfid_tag_id": 1}) or {}
        if roll.get("rfid_tag_id") == new_id:
            return True
        await _retire_live_tag(new_id, "replacement_stale", actor, job_id=job.get("id"), item_id=it.get("item_id"),
                               note="Label pengganti tercetak, tetapi roll sudah memegang tag lain — musnahkan label ini")
        await _lepas_klaim_pengganti(old_id, new_id)
        return False
    # roll bisa pindah PT/gudang selagi labelnya antre: tag baru mengikuti roll
    await db.rfid_tags.update_one({"id": new_id}, {"$set": {k: won.get(k) for k in ("owner_entity_id", "warehouse_id")}})
    return True


async def _pensiunkan_tag_diganti(job: Dict[str, Any], it: Dict[str, Any], actor: str) -> None:
    """Sesudah roll memegang tag baru yang AKTIF: tag lama dipensiunkan (EPC-nya tidak pernah dipakai lagi)."""
    old_id, new_id = it["replaces_tag_id"], it["tag_id"]
    kode = job.get("reason_code") or "print_issue"
    catatan = f"{RETAG_REASONS.get(kode, kode)}: {job.get('reason_note') or 'label pengganti tercetak'}"[:500]
    await _retire_live_tag(old_id, f"replaced:{kode}", actor, note=catatan, job_id=job.get("id"), item_id=it.get("item_id"))
    await db.rfid_tags.update_one({"id": old_id, "replaced_by_tag_id": {"$in": [None, ""]}},
                                  {"$set": {"replaced_by_tag_id": new_id}})
    await _lepas_klaim_pengganti(old_id, new_id)


def _proof_text(t: Dict[str, Any]) -> Tuple[str, str]:
    """Sebab tag tidak boleh dicetak lagi, dari penanda tag (urutan sama dengan `rfid_print_plan._chip_proofs`)."""
    if t.get("simulated"):
        return "epc_simulasi", "Tag ini lahir dari mode simulasi — EPC simulasi tidak boleh ditulis ke chip nyata."
    if t.get("epc_source") == "manual":
        return "epc_luar", "EPC tag ini berasal dari chip lain (dipindai/diketik) — chip kedua ber-EPC sama tidak boleh dibuat."
    if t.get("label_printed_at"):
        return "chip_terbukti", f"label RFID pernah terkonfirmasi tercetak ({t.get('label_printed_job_number') or 'job'})"
    if t.get("activated_at") or t.get("activated_by_job"):
        return "chip_terbukti", "tag diaktifkan oleh bukti cetak/chip"
    if t.get("written_via") or t.get("written_by_device_id"):
        return "chip_terbukti", "chip ditulis handheld"
    return "chip_terbukti", f"EPC terbaca {t.get('last_seen_device_name') or 'perangkat'}"


# Review N-1 — tag hanya boleh dipesan bila BELUM ada penanda bukti chip/label (sama dengan `_tag_unproven`): penanda yang
# tertulis di sela `classify` dan reservasi (job lain baru saja mencetak & mengonfirmasi) membuat CAS kalah.
_UNPROVEN_CAS = {"activated_at": {"$in": [None, ""]}, "activated_by_job": {"$exists": False},
                 "label_printed_at": {"$exists": False}, "written_via": {"$exists": False},
                 "written_by_device_id": {"$exists": False}, "last_seen_at": {"$in": [None, ""]},
                 "simulated": {"$ne": True}, "epc_source": {"$ne": "manual"},
                 "replacement_tag_id": {"$in": [None, ""]}}   # G1-B — label penggantinya sedang diantrekan


async def reserve_tag(tag_id: str, job_id: str) -> Tuple[bool, Optional[str], Optional[str], Optional[str]]:
    """Pesan tag hidup TANPA bukti chip untuk `job_id` secara ATOM (`print_job_id` kosong → job ini). Pesanan basi — job
    pemegangnya tidak lagi punya item terbuka untuk tag itu (selesai/batal/gagal-diputus), atau tidak ada job-nya lebih
    dari `RESERVATION_ORPHAN_S` — diambil alih lewat CAS pada nilai lama. → (milik job ini?, nomor job pemegang,
    alasan kalah: "chip_terbukti" | "epc_luar" | "epc_simulasi" | "di_antrean" | "tautan_basi" (tag tidak hidup
    lagi) | None, kalimat sebab)."""
    from datetime import datetime, timedelta, timezone
    from services.rfid_print_plan import _tag_unproven, open_item
    live = list(rfid_service.LIVE_TAG_STATUSES)
    holder_no: Optional[str] = None
    for _ in range(3):
        won = await db.rfid_tags.find_one_and_update(
            {"id": tag_id, "status": {"$in": live}, "print_job_id": {"$in": [None, ""]}, **_UNPROVEN_CAS},
            {"$set": {"print_job_id": job_id, "print_reserved_at": now_iso()}}, projection={"_id": 0, "id": 1})
        if won:
            return True, None, None, None
        cur = await db.rfid_tags.find_one({"id": tag_id}, {"_id": 0})
        if not cur or cur.get("status") not in live:
            return False, None, "tautan_basi", None
        if not _tag_unproven({**cur, "print_job_id": None}):
            code, text = _proof_text(cur)
            return False, (cur.get("label_printed_job_number") or None), code, text
        if cur.get("replacement_tag_id"):
            sebab = await _siapkan_klaim_pengganti(tag_id)
            if sebab:
                return False, None, "di_antrean", sebab
            continue
        holder = cur.get("print_job_id")
        if holder == job_id:
            return True, None, None, None
        hj = await db.rfid_print_jobs.find_one({"id": holder}, {"_id": 0, "status": 1, "job_number": 1, "items.tag_id": 1,
                                                                "items.status": 1, "items.resolution": 1,
                                                                "items.conflict": 1})
        if hj:
            holder_no = hj.get("job_number") or holder
            if any(i.get("tag_id") == tag_id and open_item(i, hj.get("status")) for i in hj.get("items") or []):
                return False, holder_no, "di_antrean", None
        else:
            cutoff = (datetime.now(timezone.utc) - timedelta(seconds=RESERVATION_ORPHAN_S)).isoformat()
            if (cur.get("print_reserved_at") or "") >= cutoff:
                return False, None, "di_antrean", None    # job pemegang sedang dibuat (belum tersisip)
        await db.rfid_tags.update_one({"id": tag_id, "print_job_id": holder}, {"$set": {"print_job_id": None}})
    return False, holder_no, "di_antrean", None


async def outside_chip_proof(job: Dict[str, Any], items: List[Dict[str, Any]]) -> Dict[str, str]:
    """Review N2-1 — item tag RFID yang tag-nya KINI punya bukti chip dari LUAR job ini (diaktifkan bukan oleh job ini,
    ditulis handheld, terbaca perangkat, label terkonfirmasi di job lain, atau item `confirmed` di job lain). Dipakai
    `start_items` sebelum payload dikirim ke printer. → {item_id: sebab}."""
    if job.get("kind") != "rfid_tag":
        return {}
    by_tag = {it["tag_id"]: it["item_id"] for it in items if it.get("tag_id") and it.get("item_id")}
    if not by_tag:
        return {}
    out: Dict[str, str] = {}
    async for t in db.rfid_tags.find({"id": {"$in": list(by_tag)}}, {"_id": 0}):
        jid = job["id"]
        why = None
        if (t.get("activated_at") or t.get("activated_by_job")) and t.get("activated_by_job") != jid:
            why = f"tag diaktifkan di luar job ini ({t.get('activated_by') or t.get('activated_via') or 'bukti chip'})"
        elif t.get("written_via") or t.get("written_by_device_id"):
            why = "chip ditulis handheld"
        elif t.get("last_seen_at"):
            why = f"EPC terbaca {t.get('last_seen_device_name') or 'perangkat'}"
        elif t.get("label_printed_job") and t.get("label_printed_job") != jid:
            why = f"label RFID terkonfirmasi tercetak di {t.get('label_printed_job_number') or 'job lain'}"
        if why:
            out[by_tag[t["id"]]] = why
    rest = [tid for tid, iid in by_tag.items() if iid not in out]
    if rest:
        async for j in db.rfid_print_jobs.find(
                {"id": {"$ne": job["id"]}, "items": {"$elemMatch": {"tag_id": {"$in": rest}, "status": "confirmed"}}},
                {"_id": 0, "job_number": 1, "items.tag_id": 1, "items.status": 1}):
            for it in j.get("items") or []:
                if it.get("tag_id") in rest and it.get("status") == "confirmed" and by_tag[it["tag_id"]] not in out:
                    out[by_tag[it["tag_id"]]] = f"label RFID terkonfirmasi tercetak di {j.get('job_number') or 'job lain'}"
    return out


_SWEEP: Dict[str, str] = {"after": ""}   # kursor sapuan pesanan (per proses; satu worker)


async def release_stale_reservations(limit: int = 200) -> int:
    """Review N-2 — sapuan pesanan basi/yatim (proses mati di tengah pembuatan job, atau galat di antara tulis status
    item dan `refresh_job`): dilepas bila job pemegang tidak ada lebih dari `RESERVATION_ORPHAN_S`, atau tidak lagi punya
    item terbuka untuk tag itu. Pesanan job hidup tidak disentuh. Berindeks `ix_rfidab_print_job` (pesanan saja)."""
    from datetime import datetime, timedelta, timezone
    from services.rfid_print_plan import held_tags
    # Review N2-3 — hanya pesanan lebih tua dari ambang, lewat indeks parsial ber-kunci `print_reserved_at`
    # (`ix_rfidab_reserved_at`), dengan KURSOR antarpemanggilan: pesanan sah tertua (antrean besar, item tak pasti) tidak
    # membuat pesanan yatim yang lebih baru kelaparan; sesudah sampai ujung, kursor kembali ke awal.
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=RESERVATION_ORPHAN_S)).isoformat()
    tags = {t["id"]: t async for t in db.rfid_tags.find(
        {"print_job_id": {"$type": "string", "$gt": ""}, "print_reserved_at": {"$gt": _SWEEP["after"], "$lt": cutoff}},
        {"_id": 0, "id": 1, "print_job_id": 1, "print_reserved_at": 1}).sort("print_reserved_at", 1).limit(limit)}
    _SWEEP["after"] = max((t.get("print_reserved_at") or "" for t in tags.values()), default="") \
        if len(tags) >= limit else ""
    if not tags:
        return 0
    held = await held_tags(tags)
    n = 0
    for tid, t in tags.items():
        if tid in held:
            continue
        res = await db.rfid_tags.update_one({"id": tid, "print_job_id": t["print_job_id"]},
                                            {"$set": {"print_job_id": None}, "$unset": {"print_reserved_at": ""}})
        n += res.modified_count
    return n


async def release_tag_reservations(job_id: str, tag_ids: Optional[List[str]] = None) -> int:
    """Lepas pesanan tag milik `job_id` (semua, atau `tag_ids` saja). Idempoten."""
    q: Dict[str, Any] = {"print_job_id": {"$eq": job_id, "$type": "string"}}   # `$type` = indeks parsial terpakai
    if tag_ids is not None:
        if not tag_ids:
            return 0
        q["id"] = {"$in": list(tag_ids)}
    res = await db.rfid_tags.update_many(q, {"$set": {"print_job_id": None}, "$unset": {"print_reserved_at": ""}})
    return res.modified_count


def _jobs_query(scope_ids: List[str], warehouse_id: Optional[str], status: Optional[str],
                source: Any = None, kind: Optional[str] = None) -> Dict[str, Any]:
    q: Dict[str, Any] = {"owner_entity_id": {"$in": scope_ids}}
    if warehouse_id:
        q.update(tujuan_printer.gudang_q(warehouse_id))   # G1-B — gudang roll, atau gudang printer tujuannya
    if status:
        q["status"] = {"$in": status.split(",")} if "," in status else status
    if isinstance(source, list):   # review M-10 — beberapa dokumen dalam satu kueri
        q["source"] = {"$in": [x[:160] for x in source]}
    elif source:   # Paket A — job satu dokumen (panel progres dibuka ulang dari dokumen)
        q["source"] = source[:160]
    if kind:
        q["kind"] = kind
    return q


async def list_print_jobs(scope_ids: List[str], warehouse_id: Optional[str],
                          status: Optional[str], limit: int = 100, skip: int = 0,
                          source: Any = None, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    jobs = await db.rfid_print_jobs.find(_jobs_query(scope_ids, warehouse_id, status, source, kind),
                                         {"_id": 0, "items.zpl": 0, "items.results": 0}) \
        .sort([("created_at", -1), ("id", -1)]).skip(max(0, int(skip or 0))).limit(limit).to_list(limit)
    return [safe_doc(_decorate(j)) for j in jobs]


async def count_print_jobs(scope_ids: List[str], warehouse_id: Optional[str], status: Optional[str],
                           source: Any = None, kind: Optional[str] = None) -> int:
    """FIX-7 (B3b LST-01) — jumlah sungguhan untuk penanda daftar berbatas."""
    return await db.rfid_print_jobs.count_documents(_jobs_query(scope_ids, warehouse_id, status, source, kind))


def _lease_live(job: Dict[str, Any], now: Optional[str] = None) -> bool:
    lease = job.get("lease") or {}
    return bool(lease) and (lease.get("expires_at") or "") >= (now or now_iso())


def _decorate(job: Dict[str, Any]) -> Dict[str, Any]:
    """Ringkasan turunan untuk UI: label status, item basi (started tanpa lease hidup)."""
    now = now_iso()
    live = _lease_live(job, now)
    stale = 0
    for it in job.get("items") or []:
        if it.get("status") == "started" and not (live and (job.get("lease") or {}).get("attempt_id") == it.get("attempt_id")):
            it["stale"] = True
            stale += 1
    job["lease_live"] = live
    job["stale_items"] = stale
    job["status_label"] = JOB_STATUS_LABEL.get(job.get("status"), job.get("status"))
    return job


async def get_print_job(job_id: str, scope_ids: List[str]) -> Dict[str, Any]:
    job = await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0})
    if not job:
        raise HTTPException(status_code=404, detail="Print job tidak ditemukan")
    if job.get("owner_entity_id") not in scope_ids:
        raise HTTPException(status_code=403, detail="Print job di luar entitas Anda")
    return safe_doc(_decorate(job))


# ─── Item: migrasi job lama, agregat status ──────────────────────────────────
def _legacy_item_status(job_status: str) -> Tuple[str, Optional[str]]:
    if job_status in ("printed", "verified", "verified_with_issues"):
        return "confirmed", "done"
    return "pending", None


async def ensure_item_ids(job: Dict[str, Any]) -> Dict[str, Any]:
    """Job lama (sebelum PREP-F) tidak punya `item_id`/status item → dilengkapi sekali (CAS: hanya bila masih kosong)."""
    items = job.get("items") or []
    if all(i.get("item_id") for i in items):
        return job
    st, eff = _legacy_item_status(job.get("status", "queued"))
    full = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    new_items = []
    for idx, it in enumerate((full or {}).get("items") or []):
        if not it.get("item_id"):
            it = {**it, "item_id": f"rpi_{job['id'][-10:]}_{idx}", "status": it.get("status") or st,
                  "effects": it.get("effects") or eff, "results": it.get("results") or []}
            if st == "confirmed":
                it.setdefault("print_status", "confirmed")
                it.setdefault("encode_status", "confirmed" if job.get("kind") in RFID_WRITE_KINDS else "not_applicable")
            if it.get("zpl") and not it.get("payload_sha256"):
                it["payload_sha256"] = tpl.payload_sha256(it["zpl"])
        new_items.append(it)
    await db.rfid_print_jobs.update_one({"id": job["id"], "items.item_id": {"$exists": False}},
                                        {"$set": {"items": new_items, "revision": job.get("revision") or 1}})
    return await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0}) or job


def item_counts(items: List[Dict[str, Any]], lease_live: bool = True,
                lease_attempt: Optional[str] = None) -> Dict[str, int]:
    c = {k: 0 for k in ITEM_STATES}
    c["follow_up"] = 0
    c["conflict"] = 0
    for it in items:
        s = it.get("status") or "pending"
        c[s] = c.get(s, 0) + 1
        if it.get("conflict"):
            c["conflict"] += 1
        stale = s == "started" and not (lease_live and lease_attempt == it.get("attempt_id"))
        if s == "unknown" or it.get("conflict") or (s == "failed" and not it.get("resolution")) or stale:
            c["follow_up"] += 1
    return c


def compute_status(job: Dict[str, Any], items: List[Dict[str, Any]]) -> str:
    c = item_counts(items)
    if not items:
        return job.get("status") or "queued"
    if c["pending"] or c["started"]:
        progressed = c["started"] or c["confirmed"] or c["failed"] or c["unknown"]
        return "printing" if progressed else "queued"
    if c["unknown"] or c["conflict"]:
        return "needs_review"
    if c["cancelled"] and not c["confirmed"]:
        # PRN-ERP K-A — semua final, tanpa terkonfirmasi, ada yang batal. M8 — label gagal yang BELUM diputus (chip bisa
        # tertulis) membuat job tetap "Gagal Cetak" (tersaring "Perlu ditinjau"), bukan tersembunyi sebagai batal.
        if any(i.get("status") == "failed" and not i.get("resolution") for i in items):
            return "failed"
        return "cancelled"
    if c["failed"] == 0:
        phase = "printed"
    elif c["confirmed"]:
        phase = "partial"
    else:
        return "failed"
    lv = job.get("last_verify") or {}
    if lv.get("result") in ("clean", "with_issues"):
        covered = set(job.get("verify_covered_items") or [])
        # KODE Task 8 — label yang tag-nya sudah diganti/pensiun saat verifikasi dimulai tidak perlu tercakup
        excluded = set(job.get("verify_excluded_items") or [])
        confirmed = {i["item_id"] for i in items if i.get("status") == "confirmed"} - excluded
        if confirmed and confirmed <= covered:
            return "verified" if lv["result"] == "clean" else "verified_with_issues"
    return phase


async def refresh_job(job_id: str) -> Dict[str, Any]:
    """Hitung ulang status agregat + hitungan item (CAS `state_seq`, 5× coba) — tidak menimpa tulisan lebih baru."""
    for _ in range(5):
        job = await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0, "items.zpl": 0})
        if not job:
            raise HTTPException(status_code=404, detail="Print job tidak ditemukan")
        items = job.get("items") or []
        if items and not all(i.get("item_id") for i in items):
            return job  # job lama belum dimigrasi — biarkan apa adanya
        lease = job.get("lease") or {}
        counts = item_counts(items, _lease_live(job), lease.get("attempt_id"))
        status = compute_status(job, items)
        # I-1 (review A–D) — pesanan tag dilepas begitu item-nya tidak lagi terbuka (terkonfirmasi, batal, gagal yang
        # sudah diputus). Semua perubahan status item lewat sini (hasil printer, start, putusan, batal, tandai tercetak).
        from services.rfid_print_plan import open_item
        closed = [i["tag_id"] for i in items if i.get("tag_id") and not open_item(i)]
        if closed:
            await release_tag_reservations(job_id, closed)
        st: Dict[str, Any] = {"status": status, "counts": counts, "review_open": counts["follow_up"],
                              "effects_pending": any(i.get("effects") == "pending" for i in items),
                              "updated_at": now_iso()}
        if counts["confirmed"] and not job.get("printed_at"):
            st["printed_at"] = now_iso()
        op: Dict[str, Any] = {"$set": st, "$inc": {"state_seq": 1}}
        if not counts["pending"] and not counts["started"] and job.get("lease"):
            op["$unset"] = {"lease": ""}   # tidak ada lagi yang perlu dicetak printer
        seq = job.get("state_seq")
        res = await db.rfid_print_jobs.update_one({"id": job_id, "state_seq": seq} if seq is not None
                                                  else {"id": job_id, "state_seq": {"$exists": False}}, op)
        if res.modified_count == 1:
            job.update(st)
            return job
    return job


# ─── LN-042-T03 — histori cetak label per roll (EPC sama, qty terkini dari ERP) ────────────
async def _prints_count(roll_id: str) -> int:
    return await db.roll_label_prints.count_documents({"roll_id": roll_id})


async def record_label_prints(items: List[Dict[str, Any]], *, kind: str, channel: str, actor_name: str,
                              job: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Append-only: satu baris per label tercetak. Idempoten per (job_id, roll_id) untuk jalur antrean."""
    out: List[Dict[str, Any]] = []
    for it in items:
        rid = it["roll_id"]
        if job and await db.roll_label_prints.find_one({"job_id": job["id"], "roll_id": rid}, {"_id": 1}):
            continue
        roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "owner_entity_id": 1, "roll_no": 1, "grade": 1,
                                                               "dye_lot": 1, "registration": 1, "supplier_lot": 1,
                                                               "lot": 1}) or {}
        n = await _prints_count(rid)
        snap = it.get("label") or {}
        doc = {"id": new_id("rlp"), "roll_id": rid, "roll_no": it.get("roll_no") or roll.get("roll_no", ""),
               "owner_entity_id": roll.get("owner_entity_id"), "epc": it.get("epc"), "qty": float(it.get("qty") or 0),
               # ADAPTASI P4 — isi label lain yang tercetak (lot persis & grade) untuk `label_outdated`
               "lot_text": snap.get("lot_text") or roll_lot_text(roll), "grade": snap.get("grade") or roll.get("grade") or "",
               "unit": it.get("unit", ""), "kind": kind, "channel": channel, "reprint": n > 0, "print_seq": n + 1,
               "job_id": (job or {}).get("id"), "job_number": (job or {}).get("job_number"),
               "item_id": it.get("item_id"), "by": actor_name, "at": now_iso()}
        await db.roll_label_prints.insert_one(dict(doc))
        out.append(doc)
    return out


async def padam_tanda_kode_lama(items: List[Dict[str, Any]]) -> int:
    """KODE (Task 4) — label TERKONFIRMASI tercetak yang memuat kode produk BARU → tanda roll "label mencetak kode lama"
    (`inventory_rolls.label_cetak_ulang`) padam. CAS per roll pada kode baru yang sama: label dari job yang dibuat sebelum
    kode diganti (isi label = kode lama) tidak memadamkan tanda; idempoten. P-14 (24 Des) — kode varian grade A lama tanpa
    akhiran (`…-002`) SETARA dengan `…-002-A` (`kode_produk_service.kode_setara`): label dari job yang dibuat sebelum
    kode diberi akhiran -A, atau tanda yang masih menunjuk bentuk lama, tetap saling memadamkan."""
    from services.kode_produk_service import kode_setara, kode_varian_lama_a
    n = 0
    for it in items:
        kode = str((it.get("label") or {}).get("sku") or it.get("sku") or "")
        if kode and it.get("roll_id"):
            setara = kode_setara(kode)
            calon = sorted({kode, setara} | ({kode_varian_lama_a(setara)} - {""}))
            r = await db.inventory_rolls.update_one({"id": it["roll_id"], "label_cetak_ulang.kode_baru": {"$in": calon}},
                                                    {"$unset": {"label_cetak_ulang": ""}})
            n += r.modified_count
    return n


async def roll_print_history(roll: Dict[str, Any]) -> Dict[str, Any]:
    rows = await db.roll_label_prints.find({"roll_id": roll["id"]}, {"_id": 0}).sort("at", -1).to_list(200)
    tag = await db.rfid_tags.find_one({"id": roll.get("rfid_tag_id")}, {"_id": 0, "epc": 1, "status": 1})         if roll.get("rfid_tag_id") else None
    current = float(roll.get("length_remaining") or 0)
    last = rows[0] if rows else None
    beda = label_changes(last, roll)
    return {"roll_id": roll["id"], "roll_no": roll.get("roll_no"), "epc": (tag or {}).get("epc"),
            "current_qty": current, "unit": roll.get("unit", ""), "prints": rows, "prints_count": len(rows),
            "last_printed_qty": (last or {}).get("qty"),
            "label_outdated": bool(beda), "label_outdated_fields": beda}


def label_changes(last: Optional[Dict[str, Any]], roll: Dict[str, Any]) -> List[str]:
    """SATU penentu "label perlu dicetak ulang": isi yang berbeda antara cetakan terakhir dan data roll sekarang —
    `qty`, `lot` (baris LOT = `roll_lot_text`), `grade`. Cetakan lama tanpa lot/grade tercatat hanya dibandingkan qty.
    Belum pernah dicetak → [] (tidak ada label untuk diganti). KODE (Task 4) — `kode`: produk roll diganti kodenya di
    tempat dan label yang tertempel masih mencetak kode lama (`label_cetak_ulang`, dipadamkan saat label berkode baru
    terkonfirmasi tercetak — `padam_tanda_kode_lama`)."""
    beda = ["kode"] if (roll.get("label_cetak_ulang") or {}).get("kode_baru") else []
    if not last:
        return beda
    if abs(float(last.get("qty") or 0) - float(roll.get("length_remaining") or 0)) > 1e-6:
        beda.append("qty")
    if last.get("lot_text") and last["lot_text"] != roll_lot_text(roll):
        beda.append("lot")
    if last.get("grade") and last["grade"] != (roll.get("grade") or ""):
        beda.append("grade")
    return beda


# ─── Riwayat tag ↔ roll (append-only) ─────────────────────────────────────────
async def tag_event(roll_id: str, tag_id: Optional[str], epc: Optional[str], event: str, *, by: str = "",
                    reason: str = "", note: str = "", job_id: Optional[str] = None, item_id: Optional[str] = None,
                    key: Optional[str] = None, extra: Optional[Dict[str, Any]] = None) -> None:
    """`key` = kunci idempoten (efek yang dipulihkan tidak menggandakan baris riwayat)."""
    from pymongo.errors import DuplicateKeyError
    doc = {"id": new_id("rte"), "roll_id": roll_id, "tag_id": tag_id, "epc": epc, "event": event, "reason": reason,
           "note": note, "job_id": job_id, "item_id": item_id, "by": by, "at": now_iso(), **(extra or {})}
    if key:
        doc["key"] = key
        if await db.rfid_tag_events.find_one({"key": key}, {"_id": 1}):
            return
    try:
        await db.rfid_tag_events.insert_one(doc)
    except DuplicateKeyError:
        return


async def roll_tag_history(roll: Dict[str, Any]) -> Dict[str, Any]:
    tags = await db.rfid_tags.find({"roll_id": roll["id"]}, {"_id": 0}).sort("encoded_at", 1).to_list(100)
    events = await db.rfid_tag_events.find({"roll_id": roll["id"]}, {"_id": 0}).sort("at", -1).to_list(300)
    return {"roll_id": roll["id"], "roll_no": roll.get("roll_no"), "current_tag_id": roll.get("rfid_tag_id"),
            "tags": [{k: t.get(k) for k in ("id", "epc", "status", "encoded_at", "encoded_by", "activated_at",
                                             "retired_at", "retire_reason", "replaced_by_tag_id", "replaces_tag_id")}
                     for t in tags],
            "events": events}


# ─── Efek SESUDAH item terkonfirmasi (idempoten, bisa dipulihkan) ─────────────
async def _item_effects(job: Dict[str, Any], items: List[Dict[str, Any]]) -> None:
    actor = job.get("printed_by") or job.get("created_by", "")
    await record_label_prints(items, kind=job.get("kind", "rfid_tag"), channel="print_queue", actor_name=actor, job=job)
    await padam_tanda_kode_lama(items)   # KODE (Task 4) — label berkode baru terkonfirmasi (tag maupun teks)
    if job.get("kind") not in RFID_WRITE_KINDS:
        return
    # I-2 (review A–D) — penanda di tag: label RFID tag ini pernah terkonfirmasi tercetak (juga tandai tercetak manual) —
    # penyaring kandidat dokumen di kueri tanpa membaca job (`rfid_print_plan._tag_unproven`).
    printed_tags = [i["tag_id"] for i in items if i.get("tag_id")]
    if printed_tags:
        await db.rfid_tags.update_many({"id": {"$in": printed_tags}, "label_printed_at": {"$exists": False}},
                                       {"$set": {"label_printed_at": now_iso(), "label_printed_job": job["id"],
                                                 "label_printed_job_number": job.get("job_number"),
                                                 "label_pending": False}})
    # FIX-3b (RFID-3) — item tanpa bukti chip (tandai tercetak manual) tidak mengaktifkan tag; aktif saat verifikasi.
    unproven = [i for i in items if i.get("encode_status") == "unverified"]
    for it in unproven:
        await tag_event(it["roll_id"], it.get("tag_id"), it.get("epc"), "printed_unverified", by=actor,
                        job_id=job["id"], item_id=it.get("item_id"), key=f"printed_unverified:{it.get('tag_id')}:{job['id']}",
                        note="Ditandai tercetak manual — tag aktif sesudah EPC terbaca di sesi Verifikasi")
    items = [i for i in items if i.get("encode_status") != "unverified"]
    # G1-B — label pengganti terkonfirmasi: roll memegang tag baru → tag baru aktif → baru tag lama pensiun
    ganti = [i for i in items if i.get("replaces_tag_id") and i.get("tag_id")]
    for it in ganti:
        await _tautkan_pengganti(job, it, actor)
    tag_ids = [i["tag_id"] for i in items if i.get("tag_id")]
    if tag_ids:
        await db.rfid_tags.update_many({"id": {"$in": tag_ids}, "status": "pending_print"},
                                       {"$set": {"status": "active", "activated_at": now_iso(),
                                                 "activated_by_job": job["id"]}})
        await mark_registration_written(tag_ids, job, actor)
    # PRN-ERP P8 — tag yang dipensiunkan selagi labelnya dicetak (roll jadi karung / dihapus) tetap pensiun: tidak ada
    # journey dan tidak ada riwayat "aktif" untuknya.
    live = {t["id"] async for t in db.rfid_tags.find({"id": {"$in": tag_ids}, "status": "active"},
                                                     {"_id": 0, "id": 1})} if tag_ids else set()
    for it in ganti:
        if it["tag_id"] in live:
            await _pensiunkan_tag_diganti(job, it, actor)
    # roll yang tagnya sudah diganti sejak job dibuat TIDAK disentuh (journey milik tag yang sekarang)
    linked = {r["id"] async for r in db.inventory_rolls.find(
        {"id": {"$in": [i["roll_id"] for i in items]}, "rfid_tag_id": {"$in": list(live)}}, {"_id": 0, "id": 1})}
    if linked:
        await set_journey(list(linked), "tag_printed", {"print_job_id": job["id"]}, only_from=_JOURNEY_PRINTABLE)
    for it in items:
        if it.get("tag_id") and it["tag_id"] not in live:
            await tag_event(it["roll_id"], it.get("tag_id"), it.get("epc"), "printed_after_retire", by=actor,
                            job_id=job["id"], item_id=it.get("item_id"),
                            key=f"printed_after_retire:{it.get('tag_id')}:{job['id']}",
                            note="Label tercetak sesudah tag dipensiunkan (roll tidak lagi stok fisik) — musnahkan label")
            continue
        await tag_event(it["roll_id"], it.get("tag_id"), it.get("epc"), "activated", by=actor, job_id=job["id"],
                        item_id=it.get("item_id"), key=f"activated:{it.get('tag_id')}:{job['id']}",
                        note="Printer/ operator mengonfirmasi label tercetak & chip tertulis")


async def mark_registration_written(tag_ids: List[str], job: Dict[str, Any], actor: str) -> int:
    """M-9 (review A–D) — baris sesi pendaftaran awal yang tagnya kini TERBUKTI tertulis (printer membaca balik chip /
    sesi verifikasi C5) → `tag_state: written` (sama dengan "Tandai tertulis" sesi), sehingga hitungan "N tag belum
    ditulis" turun. Indeks `result.tag_id` (review I-3)."""
    if not tag_ids:
        return 0
    res = await db.initial_registration_lines.update_many(
        {"result.tag_id": {"$in": list(tag_ids), "$type": "string"}, "tag_state": "pending_write"},   # indeks parsial
        {"$set": {"tag_state": "written", "tag_written_by": actor or "Printer", "tag_written_at": now_iso(),
                  "tag_written_via": "print_job", "tag_written_job": job.get("id")}})
    return res.modified_count


async def apply_item_effects(job_id: str, item_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """RF-14/RACC-30 — lengkapi efek item `confirmed` yang belum selesai. Aman diulang: tiap langkah idempoten."""
    job = await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0, "items.zpl": 0})
    if not job:
        return {"applied": 0}
    targets = [i for i in job.get("items") or [] if i.get("status") == "confirmed" and i.get("effects") != "done"
               and (item_ids is None or i.get("item_id") in item_ids)]
    if not targets:
        return {"applied": 0}
    try:
        await _item_effects(job, targets)
    except Exception as e:  # noqa: BLE001 — status cetak sudah durable; efek dipulihkan kemudian
        await db.rfid_print_jobs.update_one({"id": job_id}, {"$set": {
            "effects_pending": True, "effects_error": str(e)[:300], "effects_error_at": now_iso()}})
        raise
    for it in targets:
        await db.rfid_print_jobs.update_one(
            {"id": job_id}, {"$set": {"items.$[it].effects": "done", "items.$[it].effects_at": now_iso()}},
            array_filters=[{"it.item_id": it["item_id"], "it.status": "confirmed"}])
    await db.rfid_print_jobs.update_one({"id": job_id}, {"$unset": {"effects_error": "", "effects_error_at": ""}})
    await refresh_job(job_id)
    return {"applied": len(targets)}


async def recover_pending_effects(warehouse_id: Optional[str] = None, limit: int = 50,
                                  device_id: Optional[str] = None) -> Dict[str, Any]:
    """Sapu job yang status cetaknya tersimpan tetapi efeknya belum selesai (crash/galat di antara keduanya). Review N-2 —
    sekalian lepas pesanan tag yang basi/yatim (`release_stale_reservations`, berindeks, dibatasi)."""
    try:
        await release_stale_reservations()
    except Exception:  # noqa: BLE001 — sapuan pelengkap; tidak boleh menghentikan pemulihan efek
        pass
    q: Dict[str, Any] = {"effects_pending": True}
    if device_id:   # G1-B — termasuk job gudang lain yang ditujukan ke printer ini
        q["$or"] = [{"warehouse_id": warehouse_id}, {"target_device_id": device_id}]
    elif warehouse_id:
        q["warehouse_id"] = warehouse_id
    done, failed = 0, []
    async for j in db.rfid_print_jobs.find(q, {"_id": 0, "id": 1}).limit(limit):
        try:
            done += (await apply_item_effects(j["id"]))["applied"]
        except Exception as e:  # noqa: BLE001
            failed.append({"job_id": j["id"], "error": str(e)[:200]})
    return {"recovered_items": done, "failed": failed}


async def on_printed(job: Dict[str, Any]) -> None:
    """RF-14 — efek SESUDAH printer/operator mengakui cetak (kompatibel lama): kini per item, idempoten."""
    await apply_item_effects(job["id"])


def _confirm_all_update(evidence: str, extra: Dict[str, Any]) -> Dict[str, Any]:
    """$set untuk menandai semua item pending/started `confirmed` (ACK tingkat job lama / tandai manual)."""
    now = now_iso()
    return {**extra,
            "items.$[p].status": "confirmed", "items.$[p].print_status": "confirmed",
            "items.$[p].encode_status": "confirmed", "items.$[p].result_at": now,
            "items.$[p].evidence": {"source": evidence, "at": now}, "items.$[p].effects": "pending"}


async def mark_printed(job_id: str, scope_ids: List[str], actor_name: str = "", reason: str = "") -> Dict[str, Any]:
    job = await get_print_job(job_id, scope_ids)
    if job["status"] != "queued":
        raise HTTPException(status_code=400, detail=f"Job sudah berstatus {job['status']}")
    from services.rfid_print_plan import manual_mark
    mm = await manual_mark(job)   # Paket A — job tag RFID: tidak bila printer RFID gudang ini aktif
    if not mm["allowed"]:
        raise HTTPException(status_code=409, detail={"code": "PRINTER_ACTIVE", "message": mm["reason"]})
    job = await ensure_item_ids(job)
    st = _confirm_all_update("operator_manual", {"status": "printed", "printed_at": now_iso(), "printed_via": "manual",
                                                 "printed_by": actor_name or job.get("created_by", ""),
                                                 "updated_at": now_iso(), "effects_pending": True,
                                                 **({"printed_manual_reason": reason.strip()[:500]} if reason else {})})
    if job.get("kind") not in RFID_WRITE_KINDS:
        st["items.$[p].encode_status"] = "not_applicable"
    else:
        # FIX-3b (RFID-3, K-B2b-13, PREP-F §9.3/RACC-24) — "tandai tercetak" manual hanya bukti CETAK, bukan bukti
        # CHIP: tag tetap `pending_print` sampai EPC-nya terbaca di sesi Verifikasi (baca balik) — dulu tag langsung
        # `active` tanpa bukti chip tertulis.
        st["items.$[p].encode_status"] = "unverified"
    won = await db.rfid_print_jobs.find_one_and_update(
        {"id": job_id, "status": "queued", "items.status": {"$nin": ["started"]}},
        {"$set": st, "$unset": {"lease": ""}}, array_filters=[{"p.status": {"$in": ["pending", None]}}],
        projection={"_id": 0, "items.zpl": 0})
    if not won:
        raise HTTPException(status_code=409, detail="Job baru saja berubah status — muat ulang.")
    try:
        await apply_item_effects(job_id)
    except Exception:  # noqa: BLE001 — status tersimpan; efek dipulihkan sapuan berikutnya
        pass
    await refresh_job(job_id)
    return await get_print_job(job_id, scope_ids)


def job_zpl(job: Dict[str, Any]) -> str:
    """PRN-ERP P6 — ZPL unduhan: label RFID TANPA blok chip (`^RS`/`^RFW`/`^RFR`/`^HV` dihapus, komentar `^FX` di tiap
    label). Mengirim unduhan berisi `^RFW` manual di samping connector = dua chip ber-EPC sama. Item dibatalkan tidak
    ikut (tidak akan pernah dicetak)."""
    z = "\n".join(i.get("zpl", "") for i in job.get("items", []) if i.get("status") != "cancelled")
    return tpl.strip_rfid(z) if job.get("kind") in RFID_WRITE_KINDS else z


def zpl_without_chip(job: Dict[str, Any]) -> bool:
    return job.get("kind") in RFID_WRITE_KINDS


def public_job(job: Dict[str, Any]) -> Dict[str, Any]:
    """PRN-ERP M9 — jawaban untuk PENGGUNA: item job tag RFID tanpa `zpl` (payload ber-^RFW + EPC hanya lewat jalur
    perangkat / connector). Pratinjau & unduhan memakai versi tanpa blok chip."""
    if not job or job.get("kind") not in RFID_WRITE_KINDS:
        return job
    return {**job, "items": [{k: v for k, v in i.items() if k != "zpl"} for i in job.get("items") or []]}


# ─── Sesi verifikasi bersama (print_verify | loading_check | cycle_count) ────
SCAN_SOURCES = {"manual", "device", "simulated"}


async def scan_session(session_id: str, epcs: List[str], scope_ids: Optional[List[str]], kinds: List[str],
                       source: str = "manual", actor: str = "", device_id: Optional[str] = None,
                       device_name: Optional[str] = None) -> Dict[str, Any]:
    """RF-10 — scan atomik ($addToSet) berprasyarat kind + open + belum diklaim complete.
    RF-07 — asal scan dicatat; scan 'simulated' tidak pernah menghasilkan hasil operasional."""
    if source not in SCAN_SOURCES:
        raise HTTPException(status_code=400, detail="Sumber scan tidak dikenal")
    sess = await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0, "expected": 0, "scanned_epcs": 0})
    if not sess or _kind(sess) not in kinds:
        raise HTTPException(status_code=404, detail="Sesi verifikasi tidak ditemukan")
    if scope_ids is not None:
        owners = list(sess.get("scope_entity_ids") or [sess.get("owner_entity_id")])
        if not all(owners) or not set(owners) <= set(scope_ids):
            raise HTTPException(status_code=403, detail="Sesi di luar entitas Anda")
    clean = normalize_reads(epcs)
    upd: Dict[str, Any] = {
        "$addToSet": {"scanned_epcs": {"$each": clean}, "scan_sources": source},
        "$set": {"updated_at": now_iso()},
        "$push": {"scan_log": {"$each": [{"at": now_iso(), "source": source, "by": actor, "device_id": device_id,
                                          "device_name": device_name, "count": len(clean),
                                          "epcs": clean[:50]}], "$slice": -200}},
    }
    if source == "simulated":
        upd["$addToSet"]["simulated_epcs"] = {"$each": clean}
    elif source == "manual":   # FIX-3b (K-B3b-02) — EPC ditempel/diketik: dicatat, bukan bukti perangkat
        upd["$addToSet"]["manual_epcs"] = {"$each": clean}
    else:
        upd["$addToSet"]["proof_epcs"] = {"$each": clean}
    res = await db.rfid_verify_sessions.update_one(
        {"id": session_id, "status": "open", "saga_lock": {"$exists": False}}, upd)
    if res.matched_count != 1:
        raise HTTPException(status_code=400, detail="Sesi sudah selesai / sedang diselesaikan — scan ditolak.")
    return await _verify_progress(session_id)


async def scan_verify(session_id: str, epcs: List[str], scope_ids: List[str],
                      kinds: Optional[List[str]] = None, source: str = "manual", actor: str = "") -> Dict[str, Any]:
    return await scan_session(session_id, epcs, scope_ids, kinds or ["print_verify"], source, actor)


def _kind(sess: Dict[str, Any]) -> str:
    return sess.get("kind") or ("print_verify" if sess.get("print_job_id") else "")


def evidence_result(sess: Dict[str, Any], clean: bool) -> str:
    """RF-07 — bukti simulasi = 'simulated' (tidak membuka dispatch / journey); selain itu clean|with_issues."""
    if "simulated" in (sess.get("scan_sources") or []):
        return "simulated"
    return "clean" if clean else "with_issues"


async def _verify_progress(session_id: str) -> Dict[str, Any]:
    sess = await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0})
    if not sess:
        raise HTTPException(status_code=404, detail="Sesi verifikasi tidak ditemukan")
    # PRN-ERP K-E — baris `check` (label tindak lanjut "periksa") TIDAK ikut hasil verifikasi: tidak dihitung kurang
    # bila belum terbaca, tidak dihitung lebih bila terbaca. Bukti periksa = baca PERANGKAT (`proof_epcs`).
    main = {e["epc"] for e in sess.get("expected", []) if not e.get("check")}
    check = {e["epc"] for e in sess.get("expected", []) if e.get("check")}
    scanned = set(sess.get("scanned_epcs") or [])
    proof = set(sess.get("proof_epcs") or [])
    sess["kind"] = _kind(sess)
    # PRN-ERP I2 (ruling pengendali, PREP-F §9.3 + K-E) — verifikasi CETAK: label cocok hanya bila EPC-nya terbaca
    # PERANGKAT (`proof_epcs`). EPC yang ditempel/diketik di layar (`manual_epcs`) = catatan (`manual_only`), tetap
    # "kurang" → hasil bermasalah, tanpa aktivasi tag / journey. Opname & cek muat tidak berubah.
    pv = sess["kind"] == "print_verify"
    got = proof if pv else scanned
    sess["matched_count"] = len(main & got)
    sess["expected_count"] = len(main)
    sess["missing"] = sorted(main - got)
    sess["manual_only"] = sorted((main & scanned) - proof) if pv else []
    sess["extra"] = sorted(scanned - main - check)
    sess["check_count"] = len(check)
    sess["check_read"] = sorted(check & proof)
    sess["check_pending"] = sorted(check - proof)
    sess["simulated"] = "simulated" in (sess.get("scan_sources") or [])
    return safe_doc(sess)


# PRN-ERP K-E (B3) — label tindak lanjut yang boleh "diperiksa" di sesi verifikasi (EPC terbaca perangkat = bukti untuk
# keputusan operator, BUKAN sukses otomatis).
CHECK_REASONS = ("unknown", "stale_started")
CHECK_LABEL = {"unknown": "Periksa — hasil cetak tidak pasti", "stale_started": "Periksa — printer berhenti saat mencetak"}


async def dead_tag_ids(jobs: List[Dict[str, Any]]) -> set:
    """KODE Task 8 — tag item job (tag RFID) yang TIDAK hidup lagi (dipensiunkan / diganti / tidak ada): satu kueri untuk
    semua job. Label bertag mati sudah dicabut (ganti tag) atau tidak sah — tidak diharapkan di verifikasi C5."""
    ids = {it["tag_id"] for j in jobs if j.get("kind", "rfid_tag") in RFID_WRITE_KINDS
           for it in j.get("items") or [] if it.get("tag_id")}
    if not ids:
        return set()
    live = {t["id"] async for t in db.rfid_tags.find(
        {"id": {"$in": list(ids)}, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0, "id": 1})}
    return ids - live


def verify_targets(job: Dict[str, Any], dead_tags: Optional[set] = None
                   ) -> Tuple[List[Dict[str, Any]], List[Tuple[Dict[str, Any], str]]]:
    """→ (item terkonfirmasi, [(item tindak lanjut ber-RFID, alasan)]) untuk sesi verifikasi job ini. KODE Task 8 —
    item yang tag-nya ada di `dead_tags` (`dead_tag_ids`: dipensiunkan/diganti) tidak diharapkan."""
    if job.get("kind") in ("qr_label", "text_reprint"):
        return [], []
    dead = dead_tags or set()
    items = [i for i in job.get("items") or [] if not (i.get("tag_id") and i["tag_id"] in dead)]
    live = _lease_live(job)
    confirmed = [i for i in items if i.get("status") == "confirmed"]
    check = []
    for i in items:
        reason = _follow_up_reason(job, i, live)
        if reason in CHECK_REASONS and i.get("epc") and i.get("item_id"):
            check.append((i, reason))
    return confirmed, check


async def start_verify(job_id: str, scope_ids: List[str], actor_name: str) -> Dict[str, Any]:
    job = await get_print_job(job_id, scope_ids)
    if job.get("kind") in ("qr_label", "text_reprint"):
        raise HTTPException(status_code=400, detail="Label tanpa tulis chip tidak diverifikasi lewat RFID")
    if job["status"] == "queued":
        raise HTTPException(status_code=400, detail="Job belum dicetak — tandai tercetak / tunggu printer dulu.")
    if job["status"] == "printing" and _lease_live(job):
        raise HTTPException(status_code=400, detail="Job masih dicetak printer — tunggu sampai semua label selesai.")
    job = await ensure_item_ids(job)
    dead = await dead_tag_ids([job])   # KODE Task 8 — label yang tag-nya sudah diganti/pensiun tidak diharapkan
    confirmed, check = verify_targets(job, dead)
    if not confirmed and not check:
        raise HTTPException(status_code=400, detail=(
            "Belum ada label yang terkonfirmasi tercetak atau perlu diperiksa — tinjau hasil cetak dulu."
            + (" Tag semua label job ini sudah diganti / dipensiunkan." if dead else "")))
    # RF-14 — verifikasi bermasalah/simulasi boleh DIULANG (revisi baru); yang bersih tidak (kecuali ada label
    # terkonfirmasi baru yang belum tercakup verifikasi terakhir).
    covered = set(job.get("verify_covered_items") or [])
    uncovered = [i for i in confirmed if i["item_id"] not in covered]
    if job["status"] == "verified" and not uncovered and not check:
        raise HTTPException(status_code=400, detail=f"Job berstatus {job['status']} — tidak bisa diverifikasi ulang")
    existing = await db.rfid_verify_sessions.find_one(
        {"print_job_id": job_id, "status": "open"}, {"_id": 0})
    if existing:
        return await _verify_progress(existing["id"])
    revision = await db.rfid_verify_sessions.count_documents({"print_job_id": job_id}) + 1

    def _row(i: Dict[str, Any], reason: Optional[str] = None) -> Dict[str, Any]:
        row = {"epc": i["epc"], "roll_id": i["roll_id"], "roll_no": i["roll_no"], "item_id": i["item_id"],
               "sku": i.get("sku", ""), "product_name": i.get("product_name", "")}
        if reason:
            row.update({"check": True, "check_reason": reason, "check_label": CHECK_LABEL[reason]})
        return row
    sess = {
        "id": new_id("rvs"), "kind": "print_verify", "print_job_id": job_id, "job_number": job.get("job_number", ""),
        "revision": revision,
        "warehouse_id": job.get("warehouse_id"), "owner_entity_id": job.get("owner_entity_id"),
        "expected": [_row(i) for i in confirmed] + [_row(i, r) for i, r in check],
        # KODE Task 8 — item terkonfirmasi yang tag-nya sudah tidak hidup saat sesi dimulai: tidak diharapkan; dicatat
        # supaya job tetap bisa "terverifikasi" oleh label yang masih hidup (`compute_status`)
        "excluded_items": [i["item_id"] for i in job.get("items") or []
                           if i.get("status") == "confirmed" and i.get("tag_id") in dead],
        "scanned_epcs": [], "missing": [], "extra": [], "scan_sources": [],
        "status": "open", "created_at": now_iso(), "created_by": actor_name,
        "completed_at": None,
    }
    await db.rfid_verify_sessions.insert_one(dict(sess))
    return await _verify_progress(sess["id"])


async def _activate_proven_tags(prog: Dict[str, Any], job: Dict[str, Any], session_id: str) -> int:
    """FIX-3b (RFID-3) — item "tercetak manual" (`encode_status=unverified`) yang EPC-nya TERBACA di sesi verifikasi
    nyata: tag `pending_print → active` + item `encode_status=confirmed` (bukti: sesi verifikasi). EPC yang tidak
    terbaca tetap `pending_print` (gate tidak menganggapnya identitas sah)."""
    scanned = set(prog.get("proof_epcs") or [])   # PRN-ERP I2 — bacaan PERANGKAT saja (EPC tempel = catatan)
    items = [i for i in job.get("items") or [] if i.get("encode_status") == "unverified" and i.get("epc") in scanned
             and i.get("tag_id")]
    n = 0
    for it in items:
        t = await db.rfid_tags.find_one_and_update(
            {"id": it["tag_id"], "status": "pending_print", "roll_id": it["roll_id"]},
            {"$set": {"status": "active", "activated_at": now_iso(), "activated_by_job": job["id"],
                      "activated_via": "verify_session", "activation_ref": session_id, "label_pending": False}},
            projection={"_id": 0})
        # putus-ok: catatan alat (nomor chip terbaca saat verifikasi), bukan putusan orang; dua sesi yang membaca chip yang sama menulis nilai yang sama
        await db.rfid_print_jobs.update_one(
            {"id": job["id"]}, {"$set": {"items.$[it].encode_status": "confirmed",
                                         "items.$[it].chip_evidence": {"source": "verify_session", "ref": session_id,
                                                                       "at": now_iso()}}},
            array_filters=[{"it.item_id": it.get("item_id")}])
        if it.get("replaces_tag_id"):   # G1-B — label pengganti yang ditandai tercetak manual kini terbukti: tag ditukar
            if await _tautkan_pengganti(job, it, job.get("printed_by", "")):
                await _pensiunkan_tag_diganti(job, it, job.get("printed_by", ""))
        if t:
            n += 1
            await tag_event(it["roll_id"], it["tag_id"], it.get("epc"), "activated", by=job.get("printed_by", ""),
                            job_id=job["id"], item_id=it.get("item_id"), key=f"activated:{it['tag_id']}:{job['id']}",
                            note="EPC terbaca di sesi verifikasi (bukti chip) — tag aktif")
    if items:
        await mark_registration_written([i["tag_id"] for i in items], job, job.get("printed_by", ""))
    return n


async def _mark_check_reads(prog: Dict[str, Any], check_rows: List[Dict[str, Any]], session_id: str) -> int:
    """PRN-ERP K-E — label "periksa" yang EPC-nya terbaca PERANGKAT di sesi ini: dicatat di item (`check_read`) sebagai
    bukti untuk keputusan operator di Antrean Printer → Tinjau. Status item TIDAK berubah (bukan sukses otomatis)."""
    proof = set(prog.get("proof_epcs") or [])
    n = 0
    for e in check_rows:
        if e.get("epc") in proof and e.get("item_id"):
            await db.rfid_print_jobs.update_one(
                {"id": prog["print_job_id"]},
                {"$set": {"items.$[it].check_read": {"session_id": session_id, "source": "device", "at": now_iso()}}},
                array_filters=[{"it.item_id": e["item_id"]}])
            n += 1
    return n


async def complete_verify(session_id: str, scope_ids: List[str]) -> Dict[str, Any]:
    prog = await _verify_progress(session_id)
    if prog["kind"] != "print_verify":
        raise HTTPException(status_code=400, detail="Bukan sesi verifikasi cetak")
    if prog.get("owner_entity_id") not in scope_ids:
        raise HTTPException(status_code=403, detail="Sesi di luar entitas Anda")
    if prog["status"] != "open":
        raise HTTPException(status_code=400, detail="Sesi sudah selesai")
    # Sesi 14 — klaim saga sesi verifikasi (status open) sesudah validasi, sebelum job/journey ditulis.
    from services import atomic_claim as _saga
    await _saga.claim("rfid_verify_sessions", session_id, "verify_complete", actor="", precondition={"status": "open"})
    prog = await _verify_progress(session_id)  # RF-10 — snapshot SESUDAH klaim (scan terlambat ditolak)
    main_rows = [e for e in prog["expected"] if not e.get("check")]
    check_rows = [e for e in prog["expected"] if e.get("check")]
    result = evidence_result(prog, not prog["missing"] and not prog["extra"])
    if not main_rows and check_rows and result != "simulated":
        result = "checked"   # PRN-ERP K-E — sesi periksa saja: tidak mengubah status/verifikasi job
    proof = set(prog.get("proof_epcs") or [])              # PRN-ERP I2 — journey/identitas hanya dari bacaan perangkat
    matched_rolls = [e["roll_id"] for e in main_rows if e["epc"] in proof]
    try:
        if result == "simulated":  # RF-07 — tidak mengubah job/journey/identitas produksi
            await db.rfid_print_jobs.update_one({"id": prog["print_job_id"]}, {"$set": {
                "last_verify": {"session_id": session_id, "result": "simulated", "at": now_iso()}}})
        elif result == "checked":
            pass
        else:
            covered = [e.get("item_id") for e in main_rows if e.get("item_id")]
            job_now = await db.rfid_print_jobs.find_one({"id": prog["print_job_id"]}, {"_id": 0, "items.zpl": 0}) or {}
            if not covered and not any(e.get("item_id") for e in prog["expected"]):
                # sesi lama tanpa item_id → seluruh item terkonfirmasi dianggap tercakup
                covered = [i.get("item_id") for i in job_now.get("items") or [] if i.get("item_id")]
            # PRN-ERP M4 — status dihitung `compute_status` DI update yang sama: job yang masih punya label pending/
            # started tetap `printing` (dulu sesaat `verified` → start/renew connector dijawab JOB_CLOSED).
            lv = {"session_id": session_id, "result": result, "at": now_iso()}
            excluded = list(prog.get("excluded_items") or [])   # KODE Task 8 — tag sudah diganti saat sesi dimulai
            st = compute_status({**job_now, "last_verify": lv, "verify_covered_items": covered,
                                 "verify_excluded_items": excluded}, job_now.get("items") or [])
            await db.rfid_print_jobs.update_one({"id": prog["print_job_id"]}, {"$set": {
                "status": st, "last_verify": lv, "verify_covered_items": covered, "verify_excluded_items": excluded,
                "verified_at": now_iso(), "updated_at": now_iso()}})
            await refresh_job(prog["print_job_id"])  # item tinjauan terbuka → status tetap needs_review
            await _activate_proven_tags(prog, job_now, session_id)   # FIX-3b (RFID-3) — bukti baca EPC
            if matched_rolls:
                await set_journey(matched_rolls, "tag_verified", {"verify_session_id": session_id},
                                  only_from=[None, "received_transit", "tag_printed", "tag_verified", "cut_pending_tag"])
                # G3 D4-TAG-01 — bukti verifikasi terikat ke tag yang TERBACA (aktif & tertaut)
                epc_roll = {e["epc"]: e["roll_id"] for e in main_rows if e["epc"] in proof}
                async for t in db.rfid_tags.find({"epc": {"$in": list(epc_roll)}, "status": "active"},
                                                 {"_id": 0, "id": 1, "epc": 1, "roll_id": 1}):
                    if t.get("roll_id") == epc_roll.get(t["epc"]):
                        await db.inventory_rolls.update_one(
                            {"id": t["roll_id"], "rfid_tag_id": t["id"]},
                            {"$set": {"journey.verified_tag_id": t["id"], "journey.verified_at": now_iso()}})
                from services.roll_service import mark_cut_identity_verified
                await mark_cut_identity_verified(matched_rolls, "rfid_verify", session_id)
        if result != "simulated":
            await _mark_check_reads(prog, check_rows, session_id)
    except Exception as e:
        await _saga.mark_failed("rfid_verify_sessions", session_id, str(e))
        raise
    await db.rfid_verify_sessions.update_one({"id": session_id}, _saga.finish_set({
        "status": "completed", "result": result, "missing": prog["missing"], "extra": prog["extra"],
        "manual_only": prog.get("manual_only") or [], "completed_at": now_iso()}))
    return await _verify_progress(session_id)


async def set_routing(roll_ids: List[str], routing: str, scope_ids: List[str],
                      actor_name: str) -> Dict[str, Any]:
    """Keputusan admin: store (putaway) vs cross_dock (langsung kirim, tetap di transit)."""
    if routing not in ("store", "cross_dock"):
        raise HTTPException(status_code=400, detail="Routing harus 'store' atau 'cross_dock'")
    rolls = await db.inventory_rolls.find(
        {"id": {"$in": roll_ids}, "owner_entity_id": {"$in": scope_ids}},
        {"_id": 0, "id": 1, "journey": 1}).to_list(len(roll_ids) + 5)
    if len(rolls) != len(set(roll_ids)):
        raise HTTPException(status_code=403, detail="Sebagian roll tidak ditemukan / di luar entitas")
    now = now_iso()
    for r in rolls:
        stage = (r.get("journey") or {}).get("stage") or "received_transit"
        if routing == "cross_dock" and stage in ("tag_verified", "label_verified", "cross_dock_ready"):
            stage = "cross_dock_ready"
        elif routing == "store" and stage == "cross_dock_ready":
            stage = "label_verified" if (r.get("journey") or {}).get("verified_via") == "label_scan" else "tag_verified"
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {
            "journey.routing": routing, "journey.stage": stage,
            "journey.routing_by": actor_name, "journey.updated_at": now, "updated_at": now}})
    return {"updated": len(rolls), "routing": routing}


# ─── PREP-F — antrean tindak lanjut (hasil tidak pasti / gagal / bertentangan) ────────────
def _follow_up_reason(job: Dict[str, Any], it: Dict[str, Any], live: bool) -> Optional[str]:
    s = it.get("status")
    if it.get("conflict"):
        return "conflict"
    if s == "unknown":
        return "unknown"
    if s == "started" and not (live and (job.get("lease") or {}).get("attempt_id") == it.get("attempt_id")):
        return "stale_started"
    if s == "failed" and not it.get("resolution"):
        return "failed"
    return None


FOLLOW_UP_LABEL = {
    "unknown": "Hasil tidak pasti", "conflict": "Hasil bertentangan", "failed": "Gagal — perlu tindak lanjut",
    "stale_started": "Klaim printer habis saat mencetak",
}


async def follow_up_items(scope_ids: List[str], warehouse_id: Optional[str] = None,
                          limit: int = 500) -> List[Dict[str, Any]]:
    await ensure_indexes()
    now = now_iso()
    q: Dict[str, Any] = {"owner_entity_id": {"$in": scope_ids},
                         "$or": [{"review_open": {"$gt": 0}},
                                 {"status": "printing", "$or": [{"lease": {"$exists": False}},
                                                                {"lease.expires_at": {"$lt": now}}]}]}
    if warehouse_id:
        q["$and"] = [tujuan_printer.gudang_q(warehouse_id)]
    rows: List[Dict[str, Any]] = []
    async for j in db.rfid_print_jobs.find(q, {"_id": 0, "items.zpl": 0}).sort("created_at", 1).limit(200):
        live = _lease_live(j, now)
        for it in j.get("items") or []:
            reason = _follow_up_reason(j, it, live)
            if not reason:
                continue
            last = (it.get("results") or [{}])[-1]
            rows.append({"job_id": j["id"], "job_number": j.get("job_number"), "kind": j.get("kind"),
                         "warehouse_id": j.get("warehouse_id"), "warehouse_name": j.get("warehouse_name"),
                         "target_warehouse_id": j.get("target_warehouse_id"),
                         "target_device_name": j.get("target_device_name"),
                         "item_id": it.get("item_id"), "roll_id": it.get("roll_id"), "roll_no": it.get("roll_no"),
                         "sku": it.get("sku"), "product_name": it.get("product_name"), "epc": it.get("epc"),
                         "status": it.get("status"), "print_status": it.get("print_status"),
                         "encode_status": it.get("encode_status"), "reason": reason,
                         "reason_label": FOLLOW_UP_LABEL[reason], "attempt_id": it.get("attempt_id"),
                         "device_id": it.get("start_device_id"), "started_at": it.get("started_at"),
                         "result_at": it.get("result_at"), "evidence": it.get("evidence") or last.get("evidence"),
                         "results_count": len(it.get("results") or []),
                         "chip_written": it.get("encode_status") == "confirmed" and it.get("print_status") == "failed",
                         "check_read": it.get("check_read"), "_since": it.get("started_at") or j.get("created_at")})
            if len(rows) >= limit:
                break
        if len(rows) >= limit:
            break
    # PRN-ERP K-E/P7 — bukti baca PERANGKAT per label RFID (2 kueri untuk semua baris): layar Tinjau tahu apakah
    # "Tercetak & chip terbaca" sudah punya bukti, atau label harus dipindai dulu lewat C5 "Verifikasi cetak".
    want = {r["epc"]: r["_since"] for r in rows if r["kind"] in RFID_WRITE_KINDS and r.get("epc")
            and r["reason"] in ("unknown", "stale_started", "conflict")}
    reads = await _device_reads(want)
    for r in rows:
        r.pop("_since", None)
        r["device_read"] = reads.get(r.get("epc") or "") if r["kind"] in RFID_WRITE_KINDS else None
    return rows


async def _device_reads(wanted: Dict[str, Optional[str]]) -> Dict[str, Dict[str, Any]]:
    """PRN-ERP P7 (K-E) — EPC → bukti baca oleh PERANGKAT sejak waktu per EPC: EPC di `proof_epcs` sesi (pindaian
    sumber `device` — C5/reader lewat kanal ber-key) atau `rfid_reads` non-simulasi. EPC yang diketik/ditempel di layar
    (`manual_epcs`) dan simulasi TIDAK dihitung. M10 — kueri PER EPC berindeks (`prep_f_proof_epcs`,
    `prn_reads_epc_ts`), terbaru dulu; tidak ada batas global yang bisa mendorong keluar bukti EPC lain."""
    await ensure_indexes()
    out: Dict[str, Dict[str, Any]] = {}
    for e, since in wanted.items():
        if not e:
            continue
        q: Dict[str, Any] = {"proof_epcs": e}
        if since:
            q["updated_at"] = {"$gte": since}
        sess = await db.rfid_verify_sessions.find_one(q, {"_id": 0, "id": 1, "kind": 1, "updated_at": 1},
                                                      sort=[("updated_at", -1)])
        if sess:
            out[e] = {"source": "verify_session", "ref": sess["id"], "kind": sess.get("kind"), "at": sess.get("updated_at")}
            continue
        qr: Dict[str, Any] = {"epc": e, "source": {"$ne": "simulated"}, "simulated": {"$ne": True}}
        if since:
            qr["timestamp"] = {"$gte": since}
        rd = await db.rfid_reads.find_one(qr, {"_id": 0, "id": 1, "device_name": 1, "timestamp": 1},
                                          sort=[("timestamp", -1)])
        if rd:
            out[e] = {"source": "rfid_read", "ref": rd["id"], "at": rd.get("timestamp"), "device": rd.get("device_name")}
    return out


async def _epc_read_since(epc: str, since: Optional[str]) -> Optional[Dict[str, Any]]:
    """Bukti baca EPC oleh PERANGKAT (handheld/reader) sejak item mulai dicetak — lihat `_device_reads`."""
    return (await _device_reads({epc: since})).get(epc) if epc else None


async def _retire_live_tag(tag_id: str, reason: str, actor: str, *, note: str = "",
                           job_id: Optional[str] = None, item_id: Optional[str] = None,
                           statuses: Optional[Tuple[str, ...]] = None) -> Optional[Dict[str, Any]]:
    """Pensiunkan tag hidup (active/pending_print; `statuses` mempersempit) + lepas dari roll + riwayat tag. EPC-nya
    tidak pernah dipakai ulang."""
    t = await db.rfid_tags.find_one_and_update(
        {"id": tag_id, "status": {"$in": list(statuses or rfid_service.LIVE_TAG_STATUSES)}},
        {"$set": {"status": "retired", "retired_at": now_iso(), "retire_reason": reason, "retired_by": actor,
                  "label_pending": False}},   # review N2-4 — tag pensiun keluar dari indeks "tag belum dicetak"
        projection={"_id": 0})
    if not t:
        return None
    if t.get("roll_id"):
        await db.inventory_rolls.update_one(
            {"id": t["roll_id"], "rfid_tag_id": tag_id},
            {"$set": {"rfid_tag_id": None, "rfid_epc": "", "tracking_mode": "barcode", "updated_at": now_iso()},
             "$unset": {"journey.verified_tag_id": ""}})  # G3 D4-TAG-01 — bukti verifikasi gugur
        await tag_event(t["roll_id"], tag_id, t.get("epc"), "retired", by=actor, reason=reason, note=note,
                        job_id=job_id, item_id=item_id)
    return t


async def _job_items_with_tag(tag_id: str, statuses: List[str]) -> Optional[Dict[str, Any]]:
    return await db.rfid_print_jobs.find_one(
        {"items": {"$elemMatch": {"tag_id": tag_id, "status": {"$in": statuses}}}},
        {"_id": 0, "id": 1, "job_number": 1})


async def _reprint_roll_ok(job: Dict[str, Any], it: Dict[str, Any], scope_ids: List[str]) -> Dict[str, Any]:
    """PRN-ERP K7 — syarat job pengganti dipenuhi SEBELUM keputusan "cetak ulang" ditulis (roll ada, di cakupan PT,
    masih stok fisik, tidak punya job cetak terbuka lain; cetak ulang teks butuh tag aktif)."""
    roll = await db.inventory_rolls.find_one({"id": it.get("roll_id")}, {"_id": 0})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll item tidak ditemukan — pilih 'Gagal' tanpa cetak ulang.")
    if roll.get("owner_entity_id") not in scope_ids:
        raise HTTPException(status_code=403, detail="Roll di luar PT Anda")
    no = roll.get("roll_no") or roll["id"]
    if job.get("kind") == "text_reprint":
        tag = await db.rfid_tags.find_one({"id": roll.get("rfid_tag_id"), "status": "active"}, {"_id": 1}) \
            if roll.get("rfid_tag_id") else None
        if not tag:
            raise HTTPException(status_code=400, detail=(
                f"Roll {no} tidak lagi punya tag RFID aktif — cetak ulang teks tidak bisa. Pilih 'Gagal', lalu Ganti tag."))
        return roll
    if roll.get("status") not in rfid_service.PHYSICAL_STATUSES or (roll.get("length_remaining") or 0) <= 0:
        raise HTTPException(status_code=400, detail=(
            f"Roll {no} tidak lagi stok fisik (status {roll.get('status')}) — cetak ulang tidak bisa dibuat. "
            "Pilih 'Gagal — label dimusnahkan'."))
    mv = roll.get("active_movement") or {}
    if it.get("replaces_tag_id") and mv.get("id"):
        raise HTTPException(status_code=409, detail=(
            f"Roll {no} sedang dalam perpindahan {mv.get('number') or mv['id']} — cetak ulang sesudah roll sampai."))
    other = await db.rfid_print_jobs.find_one(
        {"id": {"$ne": job["id"]}, "items": {"$elemMatch": {"roll_id": roll["id"],
                                                            "status": {"$in": ["pending", "started", "unknown"]}}}},
        {"_id": 0, "id": 1, "job_number": 1})
    if other:
        raise HTTPException(status_code=409, detail=(
            f"Roll {no} sudah punya job cetak terbuka {other.get('job_number') or other['id']} — selesaikan itu dulu."))
    return roll


async def resolve_item(job_id: str, item_id: str, scope_ids: List[str], actor: str, action: str, note: str,
                       evidence_type: str = "other", evidence_ref: str = "") -> Dict[str, Any]:
    """Keputusan operator berizin atas item tindak lanjut. Bukti & alasan wajib; seluruh hasil lama tetap berjejak."""
    if action not in RESOLVE_ACTIONS:
        raise HTTPException(status_code=400, detail="Tindakan tidak dikenal")
    if evidence_type not in EVIDENCE_TYPES:
        raise HTTPException(status_code=400, detail="Jenis bukti tidak dikenal")
    if len((note or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Catatan alasan wajib diisi (min. 5 huruf)")
    job = await get_print_job(job_id, scope_ids)
    job = await ensure_item_ids(job)
    it = next((i for i in job.get("items") or [] if i.get("item_id") == item_id), None)
    if not it:
        raise HTTPException(status_code=404, detail="Item job tidak ditemukan")
    live = _lease_live(job)
    reason = _follow_up_reason(job, it, live)
    if not reason:
        raise HTTPException(status_code=409, detail="Item ini tidak sedang menunggu tindak lanjut — muat ulang.")
    rfid = job.get("kind") in RFID_WRITE_KINDS
    if action == "close" and reason != "failed":
        raise HTTPException(status_code=400, detail="'Tutup' hanya untuk item gagal; hasil tidak pasti diputuskan dulu.")
    evidence: Dict[str, Any] = {"type": evidence_type, "ref": (evidence_ref or "")[:120]}
    if action == "confirm_success":
        if rfid:
            if evidence_type != "c72_scan":
                raise HTTPException(status_code=400, detail=(
                    "Konfirmasi sukses label RFID wajib bukti baca EPC oleh handheld/reader (pilih bukti 'Pindai C72')."))
            seen = await _epc_read_since(it.get("epc") or "", it.get("started_at") or job.get("created_at"))
            if not seen:
                raise HTTPException(status_code=400, detail=(
                    f"EPC {it.get('epc')} belum pernah terbaca PERANGKAT (C5/reader) sejak label dicetak — pindai "
                    "labelnya dulu lewat C5 \"Verifikasi cetak\" (label ini ikut sebagai \"periksa\"), lalu putuskan. "
                    "EPC yang diketik/ditempel di layar tidak dihitung sebagai bukti chip."))
            evidence["read"] = seen
        new_status, eff = "confirmed", "pending"
    elif action in ("confirm_failed", "reprint", "close"):
        new_status, eff = "failed", None
    roll = None
    if action == "reprint":   # PRN-ERP K7 — roll divalidasi SEBELUM keputusan ditulis (dulu: keputusan & pensiun tag
        roll = await _reprint_roll_ok(job, it, scope_ids)   # tersimpan, lalu job pengganti gagal → tanpa pengganti)
    resolution = {"action": action, "by": actor, "at": now_iso(), "note": note.strip()[:500], "evidence": evidence,
                  "previous_status": it.get("status"), "reason": reason}
    st = {"items.$[it].resolution": resolution, "items.$[it].conflict": False, "updated_at": now_iso()}
    if new_status != it.get("status"):
        st["items.$[it].status"] = new_status
        if new_status == "confirmed":
            st["items.$[it].effects"] = eff
            st["items.$[it].print_status"] = "confirmed"
            if rfid:
                st["items.$[it].encode_status"] = "confirmed"
    # PRN-ERP K-B (P3) — keputusan atas item yang BUKAN `pending` tidak menaikkan `revision` (isi payload yang akan
    # dicetak tidak berubah; dulu connector mendapat VERSION_CONFLICT → klaim ulang tanpa jeda). CAS lewat $elemMatch:
    # arrayFilters saja tidak menggagalkan update bila item sudah berubah (field atas tetap ditulis → modified 1).
    res = await db.rfid_print_jobs.update_one(
        {"id": job_id, "items": {"$elemMatch": {"item_id": item_id, "status": it.get("status")}}}, {"$set": st},
        array_filters=[{"it.item_id": item_id, "it.status": it.get("status")}])
    if res.modified_count != 1:
        raise HTTPException(status_code=409, detail="Item berubah bersamaan — muat ulang lalu putuskan lagi.")
    out: Dict[str, Any] = {"item_id": item_id, "action": action, "status": new_status}
    if new_status == "confirmed":
        try:
            await apply_item_effects(job_id, [item_id])
        except Exception:  # noqa: BLE001
            out["effects_pending"] = True
    elif rfid and it.get("tag_id"):
        # Item gagal/ditutup: tag EPC-nya TIDAK boleh tetap hidup (chip bisa saja tertulis) → pensiun.
        why = "print_uncertain" if reason in ("unknown", "stale_started", "conflict") else "print_failed"
        gone = await _retire_live_tag(it["tag_id"], why, actor, note=note, job_id=job_id, item_id=item_id)
        await _lepas_klaim_pengganti(it.get("replaces_tag_id"), it["tag_id"])   # G1-B — tag lama tetap berlaku
        # KODE perbaikan I-1 (a) — label pengganti yang TIDAK PERNAH dimulai printer diputus gagal/ditutup: stiker lama
        # masih menempel → tag lama roll itu dipulihkan (CAS: hanya bila roll tidak memegang tag hidup lain). Item yang
        # sudah dimulai (label mungkin keluar) tidak — perilaku lama; "cetak ulang" membuat label pengganti baru.
        # G1-B — label pengganti yang SEMPAT dianggap tercetak (tag sudah ditukar) lalu diputus gagal: tag lama kembali.
        if gone and (it.get("replaces_tag_id") or
                     (action in ("confirm_failed", "close") and not it.get("started_at"))):
            pulih = await _pulihkan_tag_diganti(job, it, actor, f"Label pengganti tidak jadi dipakai ({note.strip()[:200]})")
            if pulih:
                out["restored_epc"] = pulih
    if action == "reprint" and roll:
        try:
            if rfid:
                new_job = await _job_cetak_ulang_rfid(job, roll["id"], scope_ids, actor, note)
                new_tag = (new_job.get("items") or [{}])[0]
                if not new_tag.get("replaces_tag_id"):
                    await db.rfid_tags.update_one({"id": new_tag.get("tag_id")},
                                                  {"$set": {"replaces_tag_id": it.get("tag_id")}})
                if it.get("tag_id"):
                    await db.rfid_tags.update_one({"id": it["tag_id"]},
                                                  {"$set": {"replaced_by_tag_id": new_tag.get("tag_id")}})
            elif job.get("kind") == "qr_label":
                new_job = await create_qr_label_job([roll["id"]], scope_ids, actor, source="reprint",
                                                    tujuan=tujuan_printer.tujuan_job(job))
            else:
                new_job = await create_text_reprint_job(roll["id"], scope_ids, actor, "other", f"Cetak ulang: {note}")
        except HTTPException as e:   # balapan sesudah validasi: keputusan tetap; galat dicatat agar terlihat di layar
            pesan = _kalimat(e)
            await db.rfid_print_jobs.update_one(
                {"id": job_id}, {"$set": {"items.$[it].reprint_error": {"at": now_iso(), "detail": pesan[:300]}}},
                array_filters=[{"it.item_id": item_id}])
            await refresh_job(job_id)
            raise HTTPException(status_code=e.status_code, detail=(
                f"Keputusan tersimpan, tetapi job cetak ulang gagal dibuat: {pesan} — buat job baru untuk roll ini "
                "dari Cetak & Verifikasi."))
        await db.rfid_print_jobs.update_one(
            {"id": job_id}, {"$set": {"items.$[it].superseded_by": {"job_id": new_job["id"],
                                                                     "job_number": new_job.get("job_number")}}},
            array_filters=[{"it.item_id": item_id}])
        await db.rfid_print_jobs.update_one({"id": new_job["id"]}, {"$set": {
            "reprint_of": {"job_id": job_id, "job_number": job.get("job_number"), "item_id": item_id}}})
        out["reprint_job"] = {"id": new_job["id"], "job_number": new_job.get("job_number"),
                              "epc": (new_job.get("items") or [{}])[0].get("epc")}
    await refresh_job(job_id)
    return out


async def _job_cetak_ulang_rfid(job: Dict[str, Any], roll_id: str, scope_ids: List[str], actor: str,
                                note: str) -> Dict[str, Any]:
    """Job pengganti untuk satu label RFID yang diputus "cetak ulang", ke printer tujuan yang sama. G1-B — roll masih
    memegang tag lama (label yang gagal = label pengganti) → EPC baru lagi sebagai calon pengganti."""
    ke = tujuan_printer.tujuan_job(job)
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "rfid_tag_id": 1}) or {}
    if roll.get("rfid_tag_id"):
        res = await _ganti_tag_massal([roll_id], scope_ids, actor, job.get("reason_code") or "print_issue",
                                      f"Cetak ulang: {note}", source="reprint", tujuan=ke)
        if not res["job"]:
            raise HTTPException(status_code=409, detail=res["ditolak"][0]["reason"])
        return res["job"]
    return await create_print_job([roll_id], scope_ids, actor, source="reprint", tujuan=ke)


# ─── PRN-ERP K-A — pembatalan item/job yang belum dimulai printer ────────────
async def _tag_born_in_job(job: Dict[str, Any], it: Dict[str, Any]) -> bool:
    """Tag item lahir di job ini? (`tag_born` sejak PRN-ERP; job lama: riwayat `encoded` ber-job_id ini)."""
    if not it.get("tag_id"):
        return False
    if it.get("tag_born") is not None:
        return bool(it["tag_born"])
    return bool(await db.rfid_tag_events.find_one({"tag_id": it["tag_id"], "event": "encoded", "job_id": job["id"]},
                                                  {"_id": 1}))


async def cancel_items(job_id: str, *, actor: str, note: str, item_ids: Optional[List[str]] = None,
                       scope_ids: Optional[List[str]] = None, reason_code: str = "operator",
                       roll_id: Optional[str] = None, bump_revision: bool = True,
                       tag_reason: str = "print_cancelled") -> Dict[str, Any]:
    """Batalkan item `pending` (belum `started`) → `cancelled` + `resolution` (alasan, aktor, waktu). Atomik per item
    terhadap start printer (CAS status `pending`). Tag `pending_print` yang LAHIR di job ini dipensiunkan (EPC tidak
    pernah dipakai lagi) + riwayat tag. `revision` job naik (isi job untuk item pending berubah) kecuali
    `bump_revision=False` (pembatalan oleh start printer sendiri — printer sudah tahu dari jawaban start).
    `item_ids` None = semua item pending; `roll_id` = hanya item roll itu."""
    if reason_code not in CANCEL_REASONS:
        raise HTTPException(status_code=400, detail="Sebab pembatalan tidak dikenal")
    if len((note or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Alasan pembatalan wajib diisi (min. 5 huruf)")
    if scope_ids is not None:
        job = await get_print_job(job_id, scope_ids)
    else:
        job = await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0, "items.zpl": 0})
        if not job:
            raise HTTPException(status_code=404, detail="Print job tidak ditemukan")
    job = await ensure_item_ids(job)
    want = set(item_ids) if item_ids else None
    rejected: List[Dict[str, Any]] = []
    targets = []
    for it in job.get("items") or []:
        if want is not None and it.get("item_id") not in want:
            continue
        if roll_id and it.get("roll_id") != roll_id:
            continue
        if it.get("status") == "pending":
            targets.append(it)
        elif want is not None:
            rejected.append({"item_id": it.get("item_id"), "roll_no": it.get("roll_no"), "status": it.get("status")})
    if want is not None:
        known = {i.get("item_id") for i in job.get("items") or []}
        rejected += [{"item_id": x, "status": "not_found"} for x in sorted(want - known)]
    if not targets:
        raise HTTPException(status_code=409, detail=(
            "Tidak ada label menunggu yang bisa dibatalkan — label yang sedang dicetak atau sudah ada hasilnya tidak "
            "bisa dibatalkan (putuskan lewat Tinjau)."))
    now = now_iso()
    resolution = {"action": "cancel", "by": actor, "at": now, "note": note.strip()[:500], "reason": reason_code,
                  "reason_label": CANCEL_REASONS[reason_code], "previous_status": "pending"}
    cancelled: List[Dict[str, Any]] = []
    for it in targets:
        res = await db.rfid_print_jobs.update_one(
            {"id": job_id, "items": {"$elemMatch": {"item_id": it["item_id"], "status": "pending"}}},
            {"$set": {"items.$[it].status": "cancelled", "items.$[it].resolution": resolution,
                      "items.$[it].cancelled_at": now, "updated_at": now}},
            array_filters=[{"it.item_id": it["item_id"], "it.status": "pending"}])
        if res.modified_count == 1:
            cancelled.append(it)
        else:   # printer memulainya di sela baca → tulis: tidak dibatalkan (hasilnya diputuskan lewat Tinjau)
            rejected.append({"item_id": it["item_id"], "roll_no": it.get("roll_no"), "status": "changed"})
    if cancelled and bump_revision:
        await db.rfid_print_jobs.update_one({"id": job_id}, {"$inc": {"revision": 1}})
    retired: List[str] = []
    restored: List[str] = []
    tetap: List[str] = []
    rfid = job.get("kind") in RFID_WRITE_KINDS
    for it in cancelled:
        tid = it.get("tag_id") if rfid else None
        # review N2-1 — chip terbukti di luar job: chip ber-EPC itu ADA secara fisik → tag tidak pernah dipensiunkan
        born = rfid and reason_code != "chip_proven" and await _tag_born_in_job(job, it)
        gone = None
        if born:
            gone = await _retire_live_tag(tid, tag_reason, actor, note=note.strip(), job_id=job_id,
                                          item_id=it["item_id"], statuses=("pending_print",))
            if gone:
                retired.append(gone.get("epc"))
            if it.get("replaces_tag_id"):   # G1-B — hanya calon yang gugur; tag lama roll tetap berlaku
                await _lepas_klaim_pengganti(it["replaces_tag_id"], tid)
                tetap.append(it.get("replaces_epc"))
        # KODE perbaikan I-1 (a) — label PENGGANTI (ganti tag) dibatalkan operator sebelum dicetak: stiker lama masih
        # menempel → tag lama dipulihkan (CAS, tidak pernah dua identitas hidup). Roll yang keluar dari stok fisik
        # (`roll_retired`/`roll_not_physical`) tidak.
        pulih = await _pulihkan_tag_diganti(job, it, actor, f"Label pengganti dibatalkan sebelum dicetak: "
                                                            f"{note.strip()[:200]}") \
            if gone and reason_code in PULIHKAN_SAAT_BATAL else None
        if pulih:
            restored.append(pulih)
        await tag_event(it["roll_id"], tid or it.get("display_tag_id"), it.get("epc"), "print_cancelled", by=actor,
                        reason=reason_code, note=note.strip()[:500], job_id=job_id, item_id=it["item_id"],
                        key=f"print_cancelled:{job_id}:{it['item_id']}",
                        extra={"epc_retired": bool(gone), "tag_kept": bool(tid) and not born,
                               "old_tag_restored": bool(pulih)})
    job = await refresh_job(job_id)
    return {"job_id": job_id, "job_number": job.get("job_number"), "cancelled": [i["item_id"] for i in cancelled],
            "rejected": rejected, "retired_epcs": retired, "restored_epcs": restored, "kept_epcs": [e for e in tetap if e],
            "job_status": job.get("status"),
            "revision": (await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0, "revision": 1}) or {}).get("revision"),
            "counts": job.get("counts")}


async def retire_roll_identity(roll_id: str, reason: str, actor: str = "Sistem", note: str = "") -> Dict[str, Any]:
    """PRN-ERP P8 — roll keluar dari stok fisik (jadi karung BS / dihapus): (1) item cetak `pending` roll itu
    dibatalkan (tidak pernah dicetak), (2) SEMUA tag hidup roll (`active` + `pending_print`) dipensiunkan, dilepas dari
    roll, dan dicatat di riwayat tag. Idempoten. Label yang sedang dicetak (`started`) tidak bisa ditarik; hasilnya
    tidak mengaktifkan tag yang sudah pensiun (`_item_effects`)."""
    out: Dict[str, Any] = {"cancelled_items": [], "retired_epcs": []}
    why = (note or "").strip() or f"Roll tidak lagi stok fisik ({reason})"
    if len(why) < 5:
        why = f"Roll tidak lagi stok fisik: {why}"
    jobs = [j["id"] async for j in db.rfid_print_jobs.find(
        {"items": {"$elemMatch": {"roll_id": roll_id, "status": {"$in": ["pending", None]}}},
         "status": {"$in": list(OPEN_PRINT_PHASE)}}, {"_id": 0, "id": 1})]
    for jid in jobs:
        try:
            r = await cancel_items(jid, actor=actor, note=why, reason_code="roll_retired", roll_id=roll_id,
                                   tag_reason=reason)
            out["cancelled_items"] += r["cancelled"]
            out["retired_epcs"] += r["retired_epcs"]
        except HTTPException:   # item baru saja dimulai printer / sudah dibatalkan — lanjut
            pass
    live = [t["id"] async for t in db.rfid_tags.find(
        {"roll_id": roll_id, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0, "id": 1})]
    for tid in live:
        gone = await _retire_live_tag(tid, reason, actor, note=why)
        if gone:
            out["retired_epcs"].append(gone.get("epc"))
    return out


# ─── PREP-F — cetak ulang teks vs ganti tag ───────────────────────────────────
async def create_text_reprint_job(roll_id: str, scope_ids: List[str], actor: str, reason_code: str, note: str, *,
                                  printer_id: Optional[str] = None, user_id: str = "") -> Dict[str, Any]:
    """"Cetak ulang label" satu roll (ERP "Cetak ulang teks", C5 "Ubah data roll" → Cetak ulang label, cetak ulang item job
    teks lama). KODE Task 8 (ruling R-T8a, pengendali 22 Des): label RFID 70 × 22 = SATU stiker berchip — label teks saja di
    stok berchip menghasilkan chip tak tertulis (EPC pabrik → bacaan nyasar), jadi roll ber-tag dicetak ulang dengan EPC
    baru. G1-B (pemilik 23 Des) — tidak ada lagi yang ditolak karena printer belum siap atau roll belum punya tag:
    `rfid_print_ulang.cetak_ulang` memilih jenis labelnya (printer RFID → tag baru; printer QR → label QR) dan printer
    tujuannya; tag lama tetap berlaku sampai label barunya terkonfirmasi. Nama fungsi tetap (dipanggil router ERP, C5
    `handheld_core.roll_reprint`, `resolve_item`) — jawaban = dokumen job (+ `replaced`, `ditolak`)."""
    if reason_code not in REPRINT_REASONS:
        raise HTTPException(status_code=400, detail="Alasan cetak ulang tidak dikenal")
    if len((note or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Catatan alasan wajib diisi (min. 5 huruf)")
    from services.rfid_print_ulang import cetak_ulang
    res = await cetak_ulang([roll_id], scope_ids, actor, reason_code=reason_code, note=note, printer_id=printer_id,
                            source="retag", user_id=user_id)
    return {**res["jobs"][0], "replaced": res["replaced"], "ditolak": res["dilewati"]}


# ─── KODE Task 8 — GANTI TAG massal: satu permintaan = satu job (EPC baru), tag lama pensiun ───────────────────
#: sebab penolakan per roll yang berarti "coba lagi sesudah keadaan berubah" (409), bukan masukan salah
_RETAG_409 = ("di_antrean", "bergerak", "tag_berubah")


def _tolak_row(roll: Dict[str, Any], status: int, code: str, reason: str, hide: bool = False) -> Dict[str, Any]:
    """Baris "ditolak" ganti tag. `hide` — roll di luar cakupan (PT / lokasi tugas): tanpa nomor roll (pola M-2)."""
    return {"roll_id": roll["id"], "roll_no": "" if hide else roll.get("roll_no", ""), "code": code, "reason": reason,
            "http_status": status}


def _status_ditolak(rows: List[Dict[str, Any]]) -> int:
    codes = {r.get("code") for r in rows}
    if codes & set(_RETAG_409):
        return 409
    if codes and codes <= {"di_luar_cakupan"}:
        return 403
    if codes and codes <= {"tidak_ditemukan"}:
        return 404
    return 400


async def retag_checks(rolls: List[Dict[str, Any]], scope_ids: List[str],
                       allowed_warehouses: Optional[List[str]] = None
                       ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Pemeriksaan GANTI TAG per roll TANPA efek (dipakai pratinjau & `_ganti_tag_massal`), urutan masukan dipertahankan:
    cakupan PT & lokasi tugas → sedang dalam perpindahan → masih di antrean/tinjauan cetak (cek SAMA dengan `classify`,
    M-4) → job cetak ulang TEKS lama yang masih terbuka → bukan stok fisik. → (roll lolos, baris ditolak)."""
    from services.rfid_print_plan import _busy_rolls, open_text_reprints
    busy = await _busy_rolls([r["id"] for r in rolls]) if rolls else {}
    teks = await open_text_reprints([r["id"] for r in rolls]) if rolls else {}   # job teks lama yang masih terbuka
    ok: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    for r in rolls:
        mv = r.get("active_movement") or {}
        if r.get("owner_entity_id") not in scope_ids:
            rejected.append(_tolak_row(r, 403, "di_luar_cakupan", "Roll di luar entitas Anda", hide=True))
        elif allowed_warehouses is not None and r.get("warehouse_id") not in allowed_warehouses:
            rejected.append(_tolak_row(r, 403, "di_luar_cakupan", "Gudang roll ini di luar lokasi tugas Anda.", hide=True))
        elif mv.get("id"):
            rejected.append(_tolak_row(r, 409, "bergerak", (
                f"Roll sedang dalam perpindahan {mv.get('number') or mv['id']} — selesaikan/batalkan dulu "
                "sebelum mengganti tag.")))
        elif r["id"] in busy:
            rejected.append(_tolak_row(r, 409, "di_antrean", (
                f"Tag roll ini masih dalam antrean/tinjauan cetak {busy[r['id']]} — selesaikan lewat Antrean Printer "
                "(tindak lanjut) dulu.")))
        elif r["id"] in teks:
            rejected.append(_tolak_row(r, 409, "di_antrean", (
                f"Label teks roll ini masih di antrean cetak ulang {teks[r['id']]} — selesaikan/batalkan job itu dulu "
                "sebelum mengganti tag.")))
        elif r.get("status") not in rfid_service.PHYSICAL_STATUSES or (r.get("length_remaining") or 0) <= 0:
            rejected.append(_tolak_row(r, 400, "bukan_stok", "Roll tidak dalam kondisi fisik untuk di-tag"))
        else:
            ok.append(r)
    return ok, rejected


async def _pulihkan_tag_lama(roll_id: str, old: Dict[str, Any], verified_before: Optional[str], actor: str,
                             note: str = "Ganti tag gagal — tag lama dipulihkan") -> bool:
    """Kompensasi: tag lama yang baru dipensiunkan dipulihkan bila tag baru gagal dibuat (roll tidak boleh kehilangan
    identitas). Tinjauan Task 8 — urutan aman: tautan roll DULU (CAS: roll masih tanpa tag) + bukti verifikasi tag lama
    (M-4), lalu tag (CAS `retired`). Roll yang sementara itu sudah memegang tag lain (permintaan lain menang, atau job
    ganti tag sudah tersimpan) → tag lama TETAP pensiun + riwayat `retire_revert_skipped` — tidak pernah dua identitas hidup
    untuk satu roll. → True bila dipulihkan.

    KODE perbaikan I-1 (c) — juga dipanggil untuk roll yang pensiunnya TERPUTUS galat (tag mungkin belum pensiun, atau
    pensiun tetapi roll belum dilepas): tag masih hidup → tidak ada yang diubah (roll tetap memegangnya); roll masih
    menunjuk tag lama ini → tautan ditulis ulang (CAS menerima `rfid_tag_id` kosong ATAU tag lama itu sendiri)."""
    if await db.rfid_tags.find_one({"id": old["id"], "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}},
                                   {"_id": 1}):
        return True
    now = now_iso()
    back = {"rfid_tag_id": old["id"], "rfid_epc": old.get("epc") or "", "tracking_mode": "rfid", "updated_at": now}
    if verified_before == old["id"]:
        back["journey.verified_tag_id"] = old["id"]
    linked = await db.inventory_rolls.update_one({"id": roll_id, "rfid_tag_id": {"$in": [None, "", old["id"]]}},
                                                 {"$set": back})
    if not linked.matched_count:
        holder = (await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "rfid_tag_id": 1}) or {}).get("rfid_tag_id")
        await tag_event(roll_id, old["id"], old.get("epc"), "retire_revert_skipped", by=actor,
                        note="Tag lama TIDAK dipulihkan — roll sudah memegang tag lain; tag lama tetap pensiun",
                        extra={"current_tag_id": holder})
        return False
    upd: Dict[str, Any] = {"$set": {"status": old["status"]},
                           "$unset": {"retired_at": "", "retire_reason": "", "retired_by": ""}}
    if "label_pending" in old:   # penanda "label belum dicetak" ikut kembali (dipadamkan `_retire_live_tag`)
        upd["$set"]["label_pending"] = old["label_pending"]
    restored = await db.rfid_tags.update_one({"id": old["id"], "status": "retired"}, upd)
    if not restored.modified_count:   # tag lama tidak lagi berstatus pensiun (tak terduga): tautan roll dilepas lagi
        undo: Dict[str, Any] = {"$set": {"rfid_tag_id": None, "rfid_epc": "", "tracking_mode": "barcode",
                                         "updated_at": now_iso()}}
        if verified_before == old["id"]:
            undo["$unset"] = {"journey.verified_tag_id": ""}
        await db.inventory_rolls.update_one({"id": roll_id, "rfid_tag_id": old["id"]}, undo)
        await tag_event(roll_id, old["id"], old.get("epc"), "retire_revert_skipped", by=actor,
                        note="Tag lama TIDAK dipulihkan — status tag berubah di sela kompensasi")
        return False
    await tag_event(roll_id, old["id"], old.get("epc"), "retire_reverted", by=actor, note=note)
    return True


async def _pulihkan_tag_diganti(job: Dict[str, Any], it: Dict[str, Any], actor: str, note: str) -> Optional[str]:
    """Label PENGGANTI item `it` (job ganti tag, `replaced_tags`) tidak jadi dipakai dan tag barunya baru saja
    dipensiunkan, sedangkan tag lamanya sudah pensiun (job sebelum G1-B memensiunkannya saat job dibuat; sesudah G1-B
    hanya bila label sempat dianggap tercetak) → tag lama roll itu dipulihkan (status sebelum diganti, penanda label belum dicetak, bukti verifikasi).
    Aman: hanya tag lama yang dipensiunkan OLEH penggantian ini (`retire_reason` `replaced:…`, `replaced_by_tag_id` = tag
    item) dan hanya bila roll tidak memegang tag hidup lain (dicek, lalu CAS tautan roll di `_pulihkan_tag_lama`). →
    EPC tag lama yang dipulihkan, atau None."""
    ent = next((x for x in job.get("replaced_tags") or []
                if x.get("roll_id") == it.get("roll_id") and x.get("tag_id")), None)
    if not ent or not it.get("roll_id"):
        return None
    old = await db.rfid_tags.find_one({"id": ent["tag_id"]}, {"_id": 0})
    if not old or old.get("status") != "retired" or not str(old.get("retire_reason") or "").startswith("replaced:") \
            or old.get("replaced_by_tag_id") not in (None, "", it.get("tag_id")):
        return None   # tag lama sudah bukan "diganti oleh label ini" (dipensiunkan sebab lain / diganti lagi)
    lain = await db.rfid_tags.find_one({"roll_id": it["roll_id"], "id": {"$ne": old["id"]},
                                        "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0, "id": 1})
    if lain:
        await tag_event(it["roll_id"], old["id"], old.get("epc"), "retire_revert_skipped", by=actor, job_id=job.get("id"),
                        item_id=it.get("item_id"), extra={"current_tag_id": lain["id"]},
                        note="Tag lama TIDAK dipulihkan — roll sudah memegang tag hidup lain; tag lama tetap pensiun")
        return None
    prior: Dict[str, Any] = {"id": old["id"], "epc": old.get("epc"),
                             # job sebelum perbaikan ini tidak menyimpan status lama: tag pernah aktif → aktif
                             "status": ent.get("status") or ("active" if old.get("activated_at") else "pending_print")}
    if "label_pending" in ent:
        prior["label_pending"] = ent["label_pending"]
    if not await _pulihkan_tag_lama(it["roll_id"], prior, old["id"] if ent.get("verified") else None, actor, note=note):
        return None
    await db.rfid_tags.update_one({"id": old["id"], "replaced_by_tag_id": it.get("tag_id")},
                                  {"$unset": {"replaced_by_tag_id": ""}})
    return old.get("epc")


async def _ganti_tag_massal(roll_ids: List[str], scope_ids: List[str], actor: str, reason_code: str, note: str,
                            source: str = "retag", allowed_warehouses: Optional[List[str]] = None, *,
                            tujuan: Optional[Dict[str, Any]] = None, user_id: str = "",
                            hanya_terbukti: bool = False) -> Dict[str, Any]:
    """Inti ganti tag massal → `{job | None, replaced, ditolak}`. Semua pemeriksaan per roll (`retag_checks`) DULU untuk
    semua roll; roll bermasalah `ditolak` beralasan (urutan pilihan), sisanya SATU `create_print_job` (urutan pilihan, EPC
    baru dibuat sistem). Stok, pemilik & tahap journey tidak berubah.

    G1-B (pemilik 23 Des) — tag lama TIDAK disentuh saat job dibuat: tag baru lahir sebagai calon pengganti dan baru
    menggantikan sesudah labelnya terkonfirmasi tercetak (`_item_effects`). Printer mati, label gagal, atau job dibatalkan
    → roll tetap beridentitas tag lama. `hanya_terbukti` (cetak ulang) — tag lama yang labelnya belum pernah keluar tidak
    diganti: EPC-nya sendiri yang dicetak."""
    label = RETAG_REASONS.get(reason_code)
    if not label:
        raise HTTPException(status_code=400, detail="Alasan ganti tag tidak dikenal")
    if len((note or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Catatan alasan wajib diisi (min. 5 huruf)")
    order = [x for x in dict.fromkeys(roll_ids or []) if x]
    if not order:
        raise HTTPException(status_code=400, detail="Pilih minimal satu roll")
    if len(order) > RETAG_MAX_ROLLS:
        raise HTTPException(status_code=400, detail=(
            f"Maksimal {RETAG_MAX_ROLLS} roll per ganti tag massal — bagi menjadi beberapa permintaan."))
    from services import rfid_print_plan as plan
    rolls, missing = await plan.rolls_in_order(order)
    ok, rejected = await retag_checks(rolls, scope_ids, allowed_warehouses)
    rejected += [{"roll_id": x, "roll_no": "", "code": "tidak_ditemukan", "reason": "Roll tidak ditemukan",
                  "http_status": 404} for x in missing]
    # satu job = satu badan usaha + satu gudang (sama dengan `create_print_job`)
    if len({r.get("owner_entity_id") for r in ok}) > 1:
        raise HTTPException(status_code=400, detail="Semua roll dalam satu job harus milik badan usaha yang sama")
    if len({r.get("warehouse_id") for r in ok}) > 1:
        raise HTTPException(status_code=400, detail="Semua roll dalam satu job harus di gudang yang sama")
    full_note = f"{label}: {note.strip()}"[:500]
    tags = {t["id"]: t async for t in db.rfid_tags.find(
        {"id": {"$in": [r["rfid_tag_id"] for r in ok if r.get("rfid_tag_id")]},
         "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0})}
    ganti = {r["id"]: tags[r["rfid_tag_id"]] for r in ok if r.get("rfid_tag_id") in tags}
    if hanya_terbukti and ganti:
        belum = {d["roll_id"] for d in await plan.classify(ok) if d["action"] == "write_epc"}
        ganti = {k: v for k, v in ganti.items() if k not in belum}
    bukti = {r["id"]: (r.get("journey") or {}).get("verified_tag_id") for r in ok}

    def _lama(rid: str) -> Dict[str, Any]:   # dipakai memulihkan tag lama bila label yang sudah ditukar diputus gagal
        o = ganti[rid]
        return {"roll_id": rid, "tag_id": o["id"], "epc": o.get("epc"), "status": o.get("status"),
                "verified": bukti.get(rid) == o["id"], **({"label_pending": o["label_pending"]} if "label_pending" in o else {})}
    satu = next(iter(ganti.values()), {}) if len(ok) == 1 else {}
    job: Optional[Dict[str, Any]] = None
    replaced: List[Dict[str, Any]] = []
    if ok:
        try:
            job = await create_print_job(
                [r["id"] for r in ok], scope_ids, actor, source=source, ganti=ganti, tujuan=tujuan, user_id=user_id,
                extra={"reason_code": reason_code, "reason_note": note.strip()[:500],
                       "replaced_tags": [_lama(rid) for rid in ganti], "replaces_tag_id": satu.get("id"),
                       "replaces_epc": satu.get("epc")})
        except HTTPException as exc:
            if exc.status_code not in (400, 409):
                raise
            # semua roll dilewati saat job dibuat (permintaan lain menang): tidak ada yang berubah
            rejected += [_tolak_row(r, 409, "di_antrean", _kalimat(exc)) for r in ok]
    if job:
        items = {it["roll_id"]: it for it in job.get("items") or []}
        rejected += [{**{k: d.get(k) for k in ("roll_id", "roll_no", "code", "reason")}, "http_status": 409}
                     for d in job.get("skipped") or [] if d.get("roll_id") not in items]
        for r in ok:
            it = items.get(r["id"])
            if not it:
                continue
            old = ganti.get(r["id"]) or {}
            replaced.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "item_id": it.get("item_id"),
                             "seq": it.get("seq"), "old_tag_id": old.get("id"), "old_epc": old.get("epc"),
                             "old_status": old.get("status"), "new_tag_id": it.get("tag_id"), "new_epc": it.get("epc")})
            await tag_event(r["id"], it.get("tag_id"), it.get("epc"), "replacement_issued", by=actor, reason=reason_code,
                            note=full_note, job_id=job["id"], item_id=it.get("item_id"),
                            extra={"old_tag_id": old.get("id"), "old_epc": old.get("epc")})
    pos = {x: i for i, x in enumerate(order)}
    rejected.sort(key=lambda d: pos.get(d["roll_id"], len(order)))
    return {"job": job, "replaced": replaced, "ditolak": rejected}


async def replace_tags(roll_ids: List[str], scope_ids: List[str], actor: str, reason_code: str, note: str,
                       source: str = "retag", *, allowed_warehouses: Optional[List[str]] = None,
                       tujuan: Optional[Dict[str, Any]] = None, user_id: str = "") -> Dict[str, Any]:
    """GANTI TAG MASSAL (KODE Task 8, pemilik 22 Des): satu permintaan = SATU job (= satu tugas "Cek label cetak" C5)
    berisi EPC baru untuk semua roll yang lolos, urutan = urutan pilihan; roll bermasalah `ditolak` beralasan. Tidak
    ada roll yang lolos → galat (satu roll: status & pesan pemeriksaannya persis; banyak: ringkasan). Pergerakan aktif
    tidak di-bypass. → `{job, replaced: [{roll_id, old_epc, new_epc, …}], ditolak: [{roll_id, roll_no, code, reason}]}`."""
    res = await _ganti_tag_massal(roll_ids, scope_ids, actor, reason_code, note, source, allowed_warehouses,
                                  tujuan=tujuan, user_id=user_id)
    if res["job"]:
        return res
    rows = res["ditolak"]
    if len(rows) == 1:
        raise HTTPException(status_code=rows[0]["http_status"], detail=rows[0]["reason"])
    head = "; ".join(f"{d.get('roll_no') or 'roll'}: {d['reason']}" for d in rows[:3])
    more = f" (+{len(rows) - 3} roll lain)" if len(rows) > 3 else ""
    raise HTTPException(status_code=_status_ditolak(rows), detail=f"Tidak ada roll yang bisa diganti tagnya — {head}{more}")


async def replace_tag(roll_id: str, scope_ids: List[str], actor: str, reason_code: str, note: str, *,
                      tujuan: Optional[Dict[str, Any]] = None, user_id: str = "") -> Dict[str, Any]:
    """GANTI TAG satu roll = `replace_tags` dengan satu roll: EPC baru (dibuat sistem) → print job baru; tag lama
    dipensiunkan sesudah label barunya terkonfirmasi (EPC tak pernah dipakai ulang). Jawaban lama tetap (`job`, `old_tag`, `new_tag`)."""
    res = await replace_tags([roll_id], scope_ids, actor, reason_code, note, source="retag", tujuan=tujuan, user_id=user_id)
    row = res["replaced"][0]
    return {"job": res["job"],
            "old_tag": {"id": row["old_tag_id"], "epc": row["old_epc"], "status": row["old_status"]}
            if row["old_tag_id"] else None,
            "new_tag": {"id": row["new_tag_id"], "epc": row["new_epc"], "status": "pending_print"}}


def retag_audit(job: Dict[str, Any], replaced: List[Dict[str, Any]], ditolak: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Isi audit `rfid_tags_replaced` — SATU baris per job ganti tag + daftar roll (EPC lama → baru) & yang ditolak."""
    return {"job_number": job.get("job_number"), "reason_code": job.get("reason_code"), "source": job.get("source"),
            "count": len(replaced),
            "rolls": [{k: x.get(k) for k in ("roll_id", "roll_no", "old_epc", "new_epc")} for x in replaced],
            "ditolak": [{k: d.get(k) for k in ("roll_id", "roll_no", "code")} for d in ditolak][:200]}


# ─── PREP-F — antrean per gedung (UI) ─────────────────────────────────────────
async def queue_overview(scope_ids: List[str], warehouse_id: Optional[str], status: Optional[str],
                         limit: int = 300) -> Dict[str, Any]:
    await ensure_indexes()
    jobs = await list_print_jobs(scope_ids, warehouse_id, status, limit)
    totals: Dict[str, int] = {}
    from services.rfid_print_plan import kesiapan_job
    ready: Dict[Tuple[Any, Any, Any], str] = {}
    for j in jobs:
        totals[j.get("status") or "-"] = totals.get(j.get("status") or "-", 0) + 1
        # Paket A/B — job yang menunggu tanpa printer berkemampuan / connector mati / printer jeda: peringatan per baris
        # (dulu job Label QR tanpa printer QR menunggu diam di antrean).
        if j.get("status") in OPEN_PRINT_PHASE:
            key = (j.get("warehouse_id"), j.get("kind") or "rfid_tag", j.get("target_device_id"))
            if key not in ready:
                ready[key] = (await kesiapan_job(j))["warning"]
            if ready[key]:
                j["printer_warning"] = ready[key]
    return {"count": len(jobs), "jobs": jobs, "status_counts": totals, "status_labels": JOB_STATUS_LABEL,
            "as_of": now_iso()}
