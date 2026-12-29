"""FASE F · PS-12/13/14/18/19 — Layanan **PERMINTAAN SAMPLE** (`md_samples`),
diperluas **FASE S** (sampling boleh LEBIH DARI SATU jenis).

Satu entitas permintaan kerja untuk **labdip** (warna kain polos), **handfeel**
(rasa & konstruksi) dan **proofing** (printing) — sengaja BUKAN dokumen baru
"SO Design"/"Design PO" (KN_18 §A.4: menambah 2 jenis dokumen akan tumpang tindih
dengan SO/PR/PO).

Yang dijamin di sini:
  * satu permintaan bisa dikirim ke **beberapa supplier** sekaligus lalu dibandingkan;
  * **FASE S** satu permintaan bisa menempuh **beberapa jenis sampling sekaligus**;
    tiap (supplier × jenis) punya rangkaian round sendiri (`rounds[].type_code`)
    sehingga riwayat labdip tidak tercampur dengan handfeel — dan skor 90 pada
    labdip (warna tepat) tidak pernah dibandingkan dengan 90 pada handfeel;
  * setiap supplier punya **round bernomor** `rnd 1..n` (PS-18) dengan **lampiran +
    catatan WAJIB** saat ditutup — tidak ada "sudah dikerjakan" tanpa bukti;
  * **FASE S** hasil ukur yang WAJIB diisi **lahir dari master** jenis sampling
    (`sample_types.measurement_fields`), bukan dari `if` di dalam kode maupun 5
    field tetap di skema;
  * batas round & target SLA per round diatur lewat Pusat Pengaturan (FASE G-0);
    kuota round dihitung **per (supplier × jenis)**, karena revisi warna tidak
    boleh menghabiskan kuota perbaikan handfeel;
  * keputusan pemenang **melahirkan dokumen nyata**: kontrak harga (Fase E) +
    barang supplier, dengan `sample_ref` terisi — menutup placeholder Fase E;
  * pengambilan bahan sample = **mutasi stok nyata** `sample_issue` atas roll
    (PS-19: satu angka stok, bukan koleksi stok sample kedua);
  * **FASE S** pelaksanaan ditutup dua langkah berurutan: `finish` (sample JADI)
    lalu `deliver` (dikirim, **tujuan wajib**) — user story S.F-4.
"""
import json
import logging
from datetime import date

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError
from typing import Any, Dict, List, Optional, Tuple

import domain_registry as dr
from core_utils import (new_id, next_doc_number, now_iso, parse_decimal, safe_doc,
                       timeline_entry)
from db import db
from pagination import search_pattern
from services import harga_roll
from services import pintu_status
from services.atomic_claim import tolak_kalah
from services.book_date import tanggal_buku
from services import contract_service, doc_refs_service as refs, rnd_gate
from services import master_registry as mreg        # FASE S — satu pembaca master jenis
from services import rnd_spec_service as specs
from services import storage_service as storage
from services import supplier_item_service
from services.field_visibility import CATATAN_PEMENANG
from services.penyaji_sample import pemasok_asli, peserta_sample
from services.rnd_spec_service import RndError, SkuBentrok
from services.special_order_perkiraan import segarkan_dokumen
from config_registry import default_of as _bawaan   # G2-D (05-A5-3) — cadangan kode = bawaan registry (`02` §2.2)
from services import line_scope as _lines      # FASE L — satu pintu normalisasi lini
from services import rnd_required_tests as rtests  # W2-REQ-03


class PerformerRequired(RndError):
    """W2-REQ-01 — pelaksana fisik round wajib dipilih."""
    http_status = 422
logger = logging.getLogger(__name__)


COLL = "md_samples"
PREFIX = "smp"
EPS = 0.0001

SAMPLE_STATUSES = ("draft", "sent", "in_progress", "assessed", "pending_pic", "decided", "cancelled")
ROUND_RESULTS = ("acc", "revisi", "tolak")
OPEN_STATUSES = ("draft", "sent", "in_progress", "assessed")

# FASE S — tujuan pengiriman sample jadi. Daftarnya di registry (satu sumber untuk
# server, layar, dan gate); di sini hanya diambil supaya validasi tidak menyalinnya.
DELIVER_TARGETS: Tuple[str, ...] = tuple(dr.values_of("sample_deliver_target"))

# Alasan keputusan pemenang — terkendali (bukan teks bebas) supaya bisa dilaporkan.
DECISION_REASONS: Tuple[Dict[str, str], ...] = (
    {"value": "warna_paling_dekat", "label": "Warna paling dekat dengan target"},
    {"value": "mutu_terbaik", "label": "Mutu/handfeel terbaik"},
    {"value": "harga_terbaik", "label": "Harga terbaik pada mutu setara"},
    {"value": "lead_time", "label": "Lead time paling cepat"},
    {"value": "kapasitas", "label": "Kapasitas produksi memadai"},
    {"value": "permintaan_pelanggan", "label": "Diminta pelanggan"},
)


def reasons() -> List[Dict[str, str]]:
    return [dict(r) for r in DECISION_REASONS]


# UAT 24 Okt (audit UI tahap 2) — G5-46: teks riwayat sample yang tampil ke pengguna memakai istilah "Ronde",
# label hasil ("ACC", "revisi", "ditolak"), nama jenis ("Labdip"), dan tanggal Indonesia ("30 Okt 2026").
# Dulu: "Round 1 (labdip · CV …) → acc", "dibuat (draft)", "target 2026-10-30".
_BULAN_ID = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")
_RESULT_LABEL = {"acc": "ACC", "revisi": "revisi", "tolak": "ditolak"}


def _tgl_id(value: Any) -> str:
    """'2026-10-30' / ISO → '30 Okt 2026'; kosong → '—'; tak dikenal → apa adanya."""
    s = str(value or "")[:10]
    try:
        y, m, d = (int(x) for x in s.split("-"))
        return f"{d} {_BULAN_ID[m - 1]} {y}"
    except (ValueError, IndexError):
        return s or "—"


def _jenis_label(code: Any) -> str:
    """Kode jenis sampling → nama pendek ('labdip' → 'Labdip')."""
    label = dr.label_of("sample_type", code) if code else ""
    return (label or str(code or "")).split(" (")[0]


def deliver_targets() -> List[Dict[str, Any]]:
    """Pilihan tujuan kirim sample (label manusia) untuk layar & POC."""
    return [dict(r) for r in dr.enum_items("sample_deliver_target")]


# ─── FASE S — jenis sampling pada satu dokumen ────────────────────────────────
def types_of(sample: Dict[str, Any]) -> List[str]:
    """Jenis sampling dokumen — SATU pembaca untuk seluruh layanan & laporan.

    Dokumen yang lahir SEBELUM migrasi memakai `sample_type` (tunggal). Fungsi ini
    tetap membacanya supaya laporan lama tidak nol selama migrasi belum dijalankan,
    **tetapi** `scripts/migrate_sample_types.py` MENGHAPUS field lama: dua sumber
    yang dibiarkan hidup adalah kelas bug termahal di repo ini (gate INV-SAMPLE-01
    aturan B memerah bila ada sisa).
    """
    out: List[str] = []
    for v in (sample.get("sample_types") or []):
        code = str(v or "").strip().lower()
        if code and code not in out:
            out.append(code)
    if not out:
        legacy = str(sample.get("sample_type") or "").strip().lower()
        if legacy:
            out.append(legacy)
    return out


def _type_of_round(rnd: Dict[str, Any], sample: Dict[str, Any]) -> str:
    """`type_code` round; round lama (sebelum FASE S) diikat ke jenis pertama."""
    code = str(rnd.get("type_code") or "").strip().lower()
    if code:
        return code
    kinds = types_of(sample)
    return kinds[0] if kinds else ""


async def _resolve_types(payload: Dict[str, Any], spec: Optional[Dict[str, Any]],
                         line_code: str, entity_id: str) -> List[str]:
    """Jenis sampling yang diminta — dari payload, spesifikasi, atau usulan LINI.

    Urutan sengaja begini: apa yang diminta pengguna → petunjuk spesifikasi →
    usulan master lini (`sample_types_default`, keputusan pemilik #3). Tidak ada
    bawaan `"labdip"` yang diketik di kode: bawaan yang tertanam di kode adalah
    alasan kenapa `sample_types_default` di master tidak pernah berpengaruh.
    """
    raw = payload.get("sample_types")
    want = [str(v).strip().lower() for v in (raw or []) if str(v or "").strip()]
    # Kompatibilitas pemanggil lama (`sample_type` tunggal) — API lama tidak boleh
    # mendadak menolak, tetapi hasilnya tetap ditulis sebagai daftar.
    legacy = str(payload.get("sample_type") or "").strip().lower()
    if not want and legacy:
        want = [legacy]
    if not want and spec:
        hint = str(spec.get("sample_type_hint") or "").strip().lower()
        if hint:
            want = [hint]
    if not want:
        want = await mreg.default_sample_types_for_line(line_code, entity_id)
    seen: List[str] = []
    for v in want:
        if v not in seen:
            seen.append(v)
    if not seen:
        raise RndError(
            "Pilih minimal satu JENIS sampling (mis. labdip / handfeel / proofing). "
            "Bila lini kerjanya sudah dipilih, usulan jenisnya bisa diatur di "
            "Pengaturan → Master → Lini Produk (kolom 'Jenis sampling usulan').")
    live = {r["value"]: r for r in await mreg.sample_types(entity_id)}
    active = {r["value"] for r in await mreg.active_sample_types(entity_id)}
    for code in seen:
        if code not in live:
            raise RndError(
                f"Jenis sampling '{code}' tidak dikenal. Pilihan aktif: "
                f"{', '.join(sorted(active)) or '(belum ada)'}. Jenis baru bisa "
                "ditambah di Pengaturan → Master → Jenis Sampling.")
        if code not in active:
            raise RndError(
                f"Jenis sampling '{code}' sedang DINONAKTIFKAN di master, jadi tidak "
                "bisa dipakai untuk permintaan baru. Aktifkan dulu di Pengaturan → "
                "Master → Jenis Sampling, atau pilih jenis lain.")
    return seen


# ─── Helper ───────────────────────────────────────────────────────
async def _get(sample_id: str) -> Dict[str, Any]:
    row = await db[COLL].find_one({"id": sample_id}, {"_id": 0})
    if not row:
        raise RndError("Permintaan sample tidak ditemukan.")
    return row


def _round_of(sample: Dict[str, Any], round_id: str) -> Dict[str, Any]:
    for r in (sample.get("rounds") or []):
        if r.get("id") == round_id:
            return r
    raise RndError("Round tidak ditemukan pada permintaan sample ini.")


def _plus_days(iso_date: str, days: int) -> str:
    from datetime import date, timedelta
    from services.book_date import hari_ini
    base = (iso_date or "")[:10]
    try:
        d = date.fromisoformat(base) if base else hari_ini()
    except ValueError:
        d = hari_ini()
    return (d + timedelta(days=int(days or 0))).isoformat()


def _is_overdue(due_date: str, done_at: str = "") -> bool:
    from datetime import date
    from services.book_date import hari_ini
    if not due_date:
        return False
    try:
        due = date.fromisoformat(due_date[:10])
    except ValueError:
        return False
    ref = hari_ini()
    if done_at:
        try:
            ref = date.fromisoformat(tanggal_buku(done_at))   # hari selesainya di WIB
        except ValueError:
            pass
    return ref > due


async def partner_options(sample: Dict[str, Any]) -> List[Dict[str, Any]]:
    """MP-T3 — calon tujuan kirim sample: pemasok aktif + mitra makloon yang mengerjakan proses jenis sample-nya."""
    ent = sample.get("entity_id", "")
    vis = {"entity_id": {"$in": [ent, "all", "", None]}}
    out: List[Dict[str, Any]] = []
    from services.vendor_kind import Q_PRODUK   # G4-C (VB-1) — vendor non-produk bukan tujuan sampel
    async for r in db.suppliers.find({**vis, **Q_PRODUK}, {"_id": 0, "id": 1, "name": 1, "code": 1, "city": 1, "status": 1,
                                           "is_active": 1, "partner_kind": 1, "group_entity_id": 1,
                                           "is_group_entity": 1, "group_entity_short_name": 1}).sort("name", 1):
        if r.get("is_active") is False or r.get("status") in ("inactive", "archived"):
            continue
        if r.get("group_entity_id") or r.get("partner_kind") == "entity" or r.get("is_group_entity"):   # PP-07 — PT sendiri bukan calon pemasok
            continue
        out.append({**r, "kind": "supplier", "kind_label": "Pemasok"})
    want = set()
    for k in types_of(sample):
        want |= set(await partner_processes(k, ent))
    async for m in db.makloons.find(vis, {"_id": 0, "id": 1, "name": 1, "code": 1, "city": 1, "status": 1,
                                          "is_active": 1, "process_types": 1}).sort("name", 1):
        if m.get("is_active") is False or m.get("status") in ("inactive", "archived"):
            continue
        if want and not (want & set(m.get("process_types") or [])):
            continue
        out.append({**m, "kind": "makloon", "kind_label": "Mitra makloon"})
    return out


async def _winner_process(sample: Dict[str, Any], partner_id: str) -> str:
    """MP-T3 — proses kontrak makloon pemenang: proses jenis sample yang ACC yang memang dikerjakan mitra itu."""
    mk = await db.makloons.find_one({"id": partner_id}, {"_id": 0, "process_types": 1}) or {}
    have = list(mk.get("process_types") or [])
    acc_types = [r.get("type_code") or "" for r in sample.get("rounds") or []
                 if r.get("supplier_id") == partner_id and r.get("result") == "acc"] or types_of(sample)
    for t in acc_types:
        for pt in await partner_processes(t, sample.get("entity_id", "")):
            if pt in have:
                return pt
    return have[0] if have else ""


async def partner_processes(type_code: str, entity_id: str = "") -> List[str]:
    """MP-T3 — proses mitra makloon yang boleh mengerjakan jenis sample (master Jenis Sampling; benih bila kosong)."""
    from services import master_registry as mreg
    code = str(type_code or "").strip().lower()
    row = next((r for r in await mreg.rows("sample-types", entity_id) if r.get("value") == code), None) or {}
    val = row.get("partner_process_types")
    if val is None:
        val = next((r.get("partner_process_types") for r in dr.SAMPLE_TYPES if r.get("value") == code), []) or []
    return [str(x).strip().lower() for x in val if str(x).strip()]


async def _supplier_snapshot(supplier_id: str, kinds: Optional[List[str]] = None,
                             entity_id: str = "") -> Dict[str, str]:
    """Peserta sample: pemasok, atau (MP-T3) mitra makloon yang mengerjakan proses jenis sample-nya."""
    row = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "id": 1, "name": 1, "npwp": 1, "vendor_kind": 1, "partner_kind": 1, "group_entity_id": 1})
    if row:
        from services import vendor_kind as _vk   # G4-C (VB-1) — sampel R&D hanya ke pemasok produk
        # PP-07 — dan bukan PT sendiri: dulu PT grup bisa menang, lalu pembeliannya selalu ditolak sesudah harga dikunci ke pelanggan.
        await _vk.assert_pemasok_produk(row, doc_label="sampel R&D")
        return {"supplier_id": supplier_id, "supplier_name": row.get("name", ""), "partner_kind": "supplier"}
    mk = await db.makloons.find_one({"id": supplier_id}, {"_id": 0, "name": 1, "process_types": 1})
    if not mk:
        raise RndError(f"Pemasok atau mitra makloon '{supplier_id}' tidak ditemukan.")
    have = set(mk.get("process_types") or [])
    for k in kinds or []:
        want = await partner_processes(k, entity_id)
        if want and not (have & set(want)):
            labels = " / ".join(dr.label_of("process_type", w) or w for w in want)
            raise RndError(f"{mk.get('name')} tidak mengerjakan {labels} — jenis {_jenis_label(k)} dikerjakan mitra "
                           "dengan proses itu atau oleh pemasok.")
    return {"supplier_id": supplier_id, "supplier_name": mk.get("name", ""), "partner_kind": "makloon"}


async def _recalc(sample_id: str, *, ulang: int = 5) -> Dict[str, Any]:
    """Hitung ulang ringkasan per supplier + biaya + status dari rounds (SSOT tunggal).

    FASE S — ringkasan dipecah **per jenis** (`participants[].types[type_code]`).
    Alasannya bukan kosmetik: `best_score` gabungan mencampur skor warna (labdip)
    dengan skor rasa kain (handfeel), sehingga papan perbandingan supplier
    membandingkan dua hal berbeda dan tetap tampak masuk akal.

    G2-C — hasilnya hanya ditulis bila sample masih seperti yang dibaca; kalau tidak, dibaca dan dihitung lagi. Dulu hitungan
    yang basi bisa menghidupkan lagi sample yang sementara itu dibatalkan atau diputus.
    """
    s = await _get(sample_id)
    rounds = s.get("rounds") or []
    kinds = types_of(s)
    parts: Dict[str, Dict[str, Any]] = {p["supplier_id"]: dict(p)
                                        for p in (s.get("participants") or [])}
    for p in parts.values():
        p.update({"rounds": 0, "best_score": None, "status": p.get("status") or "invited",
                  "last_result": "", "overdue": False, "types": {}})
    for r in rounds:
        p = parts.get(r.get("supplier_id"))
        if not p:
            continue
        tcode = _type_of_round(r, s)
        t = p["types"].setdefault(tcode, {"type_code": tcode, "rounds": 0,
                                          "best_score": None, "last_result": "",
                                          "status": "invited", "overdue": False,
                                          "last_round_no": 0, "open_rounds": 0})
        p["rounds"] = int(p["rounds"]) + 1
        t["rounds"] = int(t["rounds"]) + 1
        t["last_round_no"] = max(int(t["last_round_no"]), int(r.get("round_no") or 0))
        if r.get("status") == "open":
            t["open_rounds"] = int(t["open_rounds"]) + 1
        if r.get("score") is not None:
            p["best_score"] = max(float(r["score"]), float(p["best_score"] or 0))
            t["best_score"] = max(float(r["score"]), float(t["best_score"] or 0))
        if r.get("result"):
            p["last_result"] = r["result"]
            t["last_result"] = r["result"]
            state = {"acc": "acc", "tolak": "rejected"}.get(r["result"], "responded")
            p["status"] = state
            t["status"] = state
        elif r.get("status") == "submitted":
            p["status"] = "responded"
            t["status"] = "responded"
        if r.get("overdue"):
            p["overdue"] = True
            t["overdue"] = True
    # Jenis yang diminta tetapi belum punya round sama sekali WAJIB muncul sebagai
    # baris "diundang" — kalau tidak, jenis yang belum dikirim hilang dari layar dan
    # pekerjaan yang belum jalan jadi tak terlihat (kelas cacat FASE L: dokumen tanpa
    # lini tak muncul di chip mana pun).
    for p in parts.values():
        for tcode in kinds:
            p["types"].setdefault(tcode, {"type_code": tcode, "rounds": 0,
                                          "best_score": None, "last_result": "",
                                          "status": "invited", "overdue": False,
                                          "last_round_no": 0, "open_rounds": 0})
    cost = round(sum(float(r.get("cost") or 0) for r in rounds)
                 + sum(float(m.get("cost") or 0) for m in (s.get("material_issues") or [])), 2)
    status = s.get("status")
    if status in ("sent", "in_progress", "assessed"):
        if any(r.get("result") == "acc" for r in rounds):
            status = "assessed"
        elif any(r.get("status") in ("submitted", "assessed") for r in rounds):
            status = "in_progress"
        else:
            status = "sent"
    r = await pintu_status.tulis("md_samples", {"id": sample_id, **_seperti_dibaca(s)}, {"$set": {
        "participants": list(parts.values()), "cost_total": cost, "status": status,
        "updated_at": now_iso()}})
    if not r.matched_count:
        if ulang > 0:
            return await _recalc(sample_id, ulang=ulang - 1)
        await tolak_kalah("md_samples", sample_id)
    await segarkan_dokumen(s)   # G6-A — tenggat putaran = perkiraan tahap sample pesanan khususnya
    return await _get(sample_id)


# ─── MD-06 — riwayat labdip per warna / barang ────────────────────────
async def labdip_history(scope: Dict[str, Any], *, color_id: str = "", product_id: str = "",
                         type_code: str = "labdip", limit: int = 60) -> Dict[str, Any]:
    """Semua round (bawaan: labdip) lintas permintaan untuk satu WARNA pustaka atau
    satu BARANG — tanggal butuh (`due_date`) per putaran + tautan ke rinciannya."""
    ors: List[Dict[str, Any]] = []
    if color_id:
        ors.append({"color_target.color_id": color_id})
    if product_id:
        ors.append({"product_id": product_id})
    if not ors:
        raise RndError("Sebutkan warna (color_id) atau barang (product_id).")
    flt: Dict[str, Any] = {"$and": [dict(scope or {}), {"$or": ors}]} if scope else {"$or": ors}
    docs = await db[COLL].find(flt, {"_id": 0}).sort("created_at", -1).to_list(limit)
    tcode = str(type_code or "").strip().lower()
    rows: List[Dict[str, Any]] = []
    # UAT 24 Okt (audit UI tahap 2) — G5-48: permintaan yang BELUM punya putaran jenis ini dulu hanya terhitung di
    # KPI "Permintaan" (10) sementara tabelnya "Belum ada putaran" — tak terlihat & tak bisa dibuka. Kini ikut
    # dikembalikan sebagai `waiting` supaya layar bisa menampilkan & membukanya.
    waiting: List[Dict[str, Any]] = []
    for s in docs:
        has_round = any(not tcode or _type_of_round(r, s) == tcode for r in (s.get("rounds") or []))
        if not has_round and (not tcode or tcode in types_of(s)):
            waiting.append({"sample_id": s["id"], "sample_number": s.get("number", ""),
                            "sample_title": s.get("title", ""), "sample_status": s.get("status", ""),
                            "target_date": s.get("target_date", ""), "created_at": s.get("created_at", "")})
        pihak = peserta_sample(s)
        for r in s.get("rounds") or []:
            if tcode and _type_of_round(r, s) != tcode:
                continue
            rows.append({
                "sample_id": s["id"], "sample_number": s.get("number", ""),
                "sample_title": s.get("title", ""), "sample_status": s.get("status", ""),
                "spec_number": s.get("spec_number", ""), "product_id": s.get("product_id", ""),
                "color": s.get("color_target") or {},
                "supplier_id": r.get("supplier_id", ""), "supplier_name": r.get("supplier_name", ""),
                "round_id": r.get("id", ""), "round_no": r.get("round_no"),
                "participants": pihak,   # peserta sample-nya: huruf penandanya sama dengan di rincian sample
                "type_code": _type_of_round(r, s),
                "due_date": r.get("due_date", ""), "sent_at": r.get("sent_at", ""),
                "received_at": r.get("received_at", ""), "status": r.get("status", ""),
                "result": r.get("result", ""), "score": r.get("score"),
                "overdue": bool(r.get("overdue")), "note": r.get("note", ""),
                "measurements": r.get("measurements") or {},
                "performed_by": r.get("performed_by", ""),
                "recorded_by": r.get("recorded_by", ""),
            })
    rows.sort(key=lambda x: (x.get("due_date") or x.get("sent_at") or ""), reverse=True)
    scores = [float(x["score"]) for x in rows if x.get("score") is not None]
    summary = {
        "samples": len(docs), "rounds": len(rows),
        "acc": sum(1 for x in rows if x["result"] == "acc"),
        "revisi": sum(1 for x in rows if x["result"] == "revisi"),
        "tolak": sum(1 for x in rows if x["result"] == "tolak"),
        "open": sum(1 for x in rows if not x["result"]),
        "best_score": max(scores) if scores else None,
        "suppliers": len({x["supplier_id"] for x in rows if x["supplier_id"]}),
        # G5-48 — jumlah permintaan yang benar-benar TAMPIL (punya putaran jenis ini atau menunggu dikirim).
        "samples_shown": len({x["sample_id"] for x in rows} | {w["sample_id"] for w in waiting}),
        "waiting": len(waiting),
    }
    return {"count": len(rows), "items": rows, "waiting": waiting, "summary": summary, "type_code": tcode}


# ─── CRUD ──────────────────────────────────────────────────────
async def _assert_design_not_held(design_id: str, stypes: List[str]) -> None:
    """Desain yang di-HOLD (Design Studio) tidak boleh masuk proofing R&D."""
    if not design_id or "proofing" not in [str(t).lower() for t in stypes or []]:
        return
    row = await db.design_gallery.find_one({"id": design_id}, {"_id": 0, "on_hold": 1, "code": 1, "hold": 1})
    if row and row.get("on_hold"):
        h = row.get("hold") or {}
        raise RndError(f"Desain '{row.get('code') or design_id}' sedang HOLD"
                       + (f" oleh {h.get('by')} — {h.get('reason')}" if h.get("by") else "")
                       + ". Lepas hold di Design Studio dulu sebelum masuk proofing.")


async def _log_design(sample: Dict[str, Any], actor: Any, kind: str, note: str, **extra) -> None:
    if not sample.get("design_id"):
        return
    from services import design_studio_service as _studio
    await _studio.log_external(sample["design_id"], actor, kind, note, sample_id=sample.get("id", ""),
                               sample_number=sample.get("number", ""), **extra)


def _is_proofing_sample(sample: Dict[str, Any]) -> bool:
    return "proofing" in [str(t).lower() for t in types_of(sample)]


REVALIDATION_BLOCKED_STATUS = {"inactive", "archived", "discontinued", "deleted"}


async def prepare_revalidation(body: Dict[str, Any]) -> Dict[str, Any]:
    """P05 IMP-17 — uji tambahan (Labdip/Handfeel) untuk SKU AKTIF: identitas SKU dipakai apa adanya,
    tidak ada spesifikasi/SKU baru. Retry saat uji sejenis masih terbuka ditolak (bukan duplikat)."""
    pid = (body.get("product_id") or "").strip()
    prod = await db.products.find_one({"id": pid}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "status": 1,
                                                    "color_ref": 1, "base_unit": 1, "line_code": 1})
    if not prod:
        raise RndError("SKU acuan tidak ditemukan — pilih dari daftar produk.")
    if (prod.get("status") or "active") in REVALIDATION_BLOCKED_STATUS:
        raise RndError(f"SKU {prod.get('sku')} tidak aktif — uji tambahan hanya untuk SKU aktif.")
    types = [str(t).strip().lower() for t in (body.get("sample_types") or
                                               ([body["sample_type"]] if body.get("sample_type") else [])) if t]
    if not types:
        raise RndError("Pilih jenis uji (mis. Labdip atau Handfeel) untuk SKU existing.")
    # L03 LN-034 — hasil per supplier: siklus ber-supplier & beralasan; proofing memakai artwork ACC existing.
    from services import rnd_revalidation_service as _rv
    try:
        if "proofing" in types:
            body.update(await _rv.existing_artwork(body, pid))
        rv = await _rv.prepare(body, pid, types)
    except _rv.RevalError as exc:
        raise RndError(str(exc)) from exc
    dup = await db[COLL].find_one({"product_id": pid, "purpose": "revalidation", "revalidation.supplier_id": rv["supplier_id"],
                                   "status": {"$nin": ["decided", "cancelled"]}, "sample_types": {"$in": types}},
                                  {"_id": 0, "number": 1, "status": 1})
    if dup:
        why = "menunggu keputusan PIC" if dup.get("status") == _rv.PENDING_PIC else "masih terbuka"
        raise RndError(f"SKU {prod.get('sku')} × {rv['supplier_name']} punya uji ulang sejenis yang {why} "
                       f"({dup.get('number')}) — lanjutkan di sana (tidak dibuat ganda).")
    body["revalidation"] = rv
    if not body.get("spec_id"):
        spec = await db.md_specs.find_one({"product_id": pid}, {"_id": 0, "id": 1}, sort=[("created_at", -1)])
        body["spec_id"] = (spec or {}).get("id", "")
    color = body.get("color_target") or {}
    if "labdip" in types and not color.get("color_id") and (prod.get("color_ref") or {}).get("id"):
        body["color_target"] = {"color_id": prod["color_ref"]["id"]}
    body.update({"sample_types": types, "purpose": "revalidation", "product_sku": prod.get("sku", ""),
                 "product_name": prod.get("name", ""), "line_code": body.get("line_code") or prod.get("line_code") or "",
                 "unit": body.get("unit") or prod.get("base_unit") or "",
                 "title": (body.get("title") or "").strip() or f"Uji ulang {' + '.join(types)} — {prod.get('sku')}"})
    return body


REVAL_KEYS = "open_reval_keys"


async def ensure_revalidation_index() -> None:
    """L00/P05 open issue — unique multikey index: satu uji ulang terbuka per SKU×jenis, atomik di DB."""
    async for d in db[COLL].find({"purpose": "revalidation", "status": {"$nin": ["decided", "cancelled"]},
                                  REVAL_KEYS: {"$exists": False}}, {"_id": 0, "id": 1, "product_id": 1, "sample_types": 1}):
        if d.get("product_id"):
            await db[COLL].update_one({"id": d["id"]}, {"$set": {
                REVAL_KEYS: [f"{d['product_id']}:{t}" for t in d.get("sample_types") or []]}})
    try:
        await db[COLL].create_index(REVAL_KEYS, unique=True, name="uniq_open_revalidation",
                                    partialFilterExpression={REVAL_KEYS: {"$exists": True}})
    except Exception as exc:  # noqa: BLE001 — data lama ganda dilaporkan, tidak dihapus diam-diam
        logging.getLogger(__name__).warning("index uji ulang gagal dibuat: %s", exc)


async def create_sample(payload: Dict[str, Any], *, entity_id: str,
                        actor: str = "") -> Dict[str, Any]:
    spec = None
    spec_id = (payload.get("spec_id") or "").strip()
    if spec_id:
        spec = await db.md_specs.find_one({"id": spec_id}, {"_id": 0})
        if not spec:
            raise RndError("Spesifikasi acuan tidak ditemukan.")
    # FASE L — lini kerja MD: dari payload, kalau tidak ada WARISI dari spesifikasi
    # acuannya (satu rantai pekerjaan = satu lini). Lini dihitung LEBIH DULU karena
    # usulan jenis sampling lahir darinya (keputusan pemilik #3).
    line_code = _lines.norm(payload.get("line_code") or (spec or {}).get("line_code"))
    stypes = await _resolve_types(payload, spec, line_code, entity_id)
    color = payload.get("color_target") or (spec or {}).get("color_target") or {}
    color = await specs._color_snapshot(color)  # noqa: SLF001 — satu jalur validasi warna
    design_id = (payload.get("design_id") or (spec or {}).get("design_id") or "").strip()
    design_version = int(payload.get("design_version") or (spec or {}).get("design_version") or 0)
    pol = await rnd_gate.policy(entity_id)
    # FASE S — "wajib kode desain" kini DATA di master jenis (`requires_design`),
    # bukan `if stype == "proofing"`. Kebijakan `require_design_for_proofing` tetap
    # jadi tombol mati/hidupnya supaya perilaku lama bisa dimatikan pemilik.
    if bool(pol.get("require_design_for_proofing", True)) and not design_id:
        for code in stypes:
            meta = await mreg.sample_type_meta(code, entity_id)
            if meta.get("requires_design"):
                raise RndError(
                    f"Jenis sampling '{meta.get('label') or code}' WAJIB merujuk kode "
                    "desain. Pilih desain dari Master Desain lebih dulu, atau buang "
                    "jenis itu dari permintaan ini.")
    design = await specs._design_snapshot(design_id, design_version)  # noqa: SLF001
    await _assert_design_not_held(design_id, stypes)
    # UAT 24 Okt (P4.2/P3.4) — urutan produk baru & proofing hanya dari desain ACC.
    from services import rnd_flow_service as _flow
    try:
        chain = await _flow.assert_stage_chain(payload, stypes, spec, entity_id)
        if "proofing" in stypes and design_id and not _flow.exempt(payload):
            await _flow.assert_design_usable(design_id, for_send=False)
    except _flow.FlowError as exc:
        raise RndError(str(exc)) from exc
    doc: Dict[str, Any] = {
        "id": new_id(PREFIX),
        "number": await next_doc_number(COLL, "number", "SMP-", entity_id=entity_id),
        "entity_id": entity_id or "",
        "spec_id": spec_id,
        "spec_number": (spec or {}).get("number", ""),
        "product_id": payload.get("product_id") or (spec or {}).get("product_id", ""),
        # P05 IMP-17 — new_development (spesifikasi baru) | revalidation (SKU aktif, identitas tetap).
        "purpose": "revalidation" if payload.get("purpose") == "revalidation" else "new_development",
        "product_sku": payload.get("product_sku", ""),
        "product_name": payload.get("product_name", ""),
        # FASE S — DAFTAR jenis (satu permintaan boleh menempuh labdip + handfeel).
        # Field tunggal `sample_type` sengaja TIDAK ditulis lagi: dua sumber untuk
        # satu fakta adalah kelas bug yang fase ini justru menutup.
        "sample_types": stypes,
        "line_code": line_code,
        "status": "draft",
        "title": (payload.get("title") or (spec or {}).get("title") or "").strip(),
        "brief": payload.get("brief") or "",
        "color_target": color,
        **design,
        "customer_id": (payload.get("customer_id") or (spec or {}).get("customer_id") or "").strip(),
        "so_id": (payload.get("so_id") or (spec or {}).get("so_id") or "").strip(),
        "target_date": (payload.get("target_date") or "")[:10],
        "qty_requested": parse_decimal(payload.get("qty_requested")),
        "unit": (payload.get("unit") or (spec or {}).get("base_unit") or "meter").strip(),
        "participants": [], "rounds": [], "material_issues": [],
        "cost_total": 0.0, "decision": {},
        **chain,
        # P4.3 — labdip multi-warna: anggota kelompok (satu sampel per warna).
        **({"color_batch_id": payload["color_batch_id"], "color_batch_index": int(payload.get("color_batch_index") or 1),
            "color_batch_size": int(payload.get("color_batch_size") or 1)} if payload.get("color_batch_id") else {}),
        # FASE S — penanda pelaksanaan (user story S.F-4). Ditulis sejak lahir supaya
        # kolom "Sample jadi / dikirim" tidak pernah "tidak ada field"-nya; bedakan
        # dari `null` yang berarti BELUM.
        "finished_at": "", "finished_by": "", "finish_note": "",
        "delivered_at": "", "delivered_to": "", "delivered_to_name": "",
        "delivered_by": "", "deliver_note": "",
        "refs": [],
        "timeline": [timeline_entry("created", "Permintaan sample dibuat (draf)", actor)],
        "created_by": actor, "created_at": now_iso(), "updated_at": now_iso(),
    }
    if doc.get("chain_override"):
        # K-16 (26 Okt) — pengecualian rantai (labdip tanpa handfeel ACC) tercatat di riwayat beserta alasannya.
        doc["timeline"].append(timeline_entry(
            "chain_override", "Labdip tanpa handfeel ACC — dilanjutkan dengan alasan", actor,
            note=doc["chain_override"].get("reason", "")))
    if not doc["title"]:
        raise RndError("Judul permintaan sample wajib diisi.")
    if doc["so_id"]:
        so = await db.sales_orders.find_one({"id": doc["so_id"]},
                                            {"_id": 0, "id": 1, "number": 1,
                                             "customer_id": 1})
        if not so:
            raise RndError("Pesanan yang ditautkan tidak ditemukan. Pilih pesanan dari "
                           "daftar, jangan diketik.")
        doc["so_number"] = so.get("number", "")
        # Pelanggan diturunkan dari pesanan, bukan diketik ulang — kalau dua-duanya
        # bisa diisi tangan, laporan "sample untuk pelanggan X" akan bercabang.
        doc["customer_id"] = doc["customer_id"] or so.get("customer_id", "")
    if doc["purpose"] == "revalidation" and doc["product_id"]:
        rv_sid = (payload.get("revalidation") or {}).get("supplier_id") or ""
        doc["revalidation"] = payload.get("revalidation") or {}
        doc[REVAL_KEYS] = [f"{doc['product_id']}:{rv_sid}:{t}" if rv_sid else f"{doc['product_id']}:{t}" for t in stypes]
    try:
        await db[COLL].insert_one(dict(doc))
    except DuplicateKeyError as exc:
        raise RndError(f"SKU {doc.get('product_sku')} masih punya uji tambahan sejenis yang terbuka — "
                       "lanjutkan di sana (tidak dibuat ganda).") from exc
    if spec_id:
        await refs.safe_link(("md_sample", doc["id"]), ("md_spec", spec_id), "parent",
                             note=f"permintaan {' + '.join(stypes)}")
        await db.md_specs.update_one({"id": spec_id},
                                     {"$addToSet": {"sample_ids": doc["id"]}})
        # Lifecycle produk mengikuti jenis yang punya arti tahap (labdip/proofing) — bukan untuk uji SKU existing.
        for code in (stypes if doc["purpose"] != "revalidation" else []):
            if code in ("labdip", "proofing"):
                await specs.set_lifecycle_stage(spec_id, code)
                break
    if doc["so_id"]:
        await refs.safe_link(("md_sample", doc["id"]), ("sales_order", doc["so_id"]),
                             "parent", note="permintaan pelanggan")
    await _log_design(doc, actor, "proofing_requested" if "proofing" in stypes else "sample_requested",
                      f"{doc['number']} — {doc['title']} ({' + '.join(stypes)})", sample_types=stypes,
                      sample_status="draft")
    return safe_doc(doc)


async def get_sample(sample_id: str) -> Optional[Dict[str, Any]]:
    return safe_doc(await db[COLL].find_one({"id": sample_id}, {"_id": 0}))


async def caps_for(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, bool]:
    """PR-T7 — bendera tombol rincian sample yang wewenangnya BUKAN satu izin polos (kebijakan peran per PT), dihitung
    pemeriksa yang SAMA dengan `decide_sample` / `rnd_spec_service.approve_spec`:
      · `pick_winner`  — kebijakan `rnd.sample_decision_roles`; sample uji ulang selalu boleh (hasil teknis uji ulang
                         tidak lewat kebijakan peran — `decide_sample`);
      · `approve_spec` — kebijakan `rnd.spec_approval_roles` (ACC spesifikasi & rilis produk) pada PT spesifikasinya.
    Izin tombolnya sendiri (`rnd.decide`, `rnd.assess`) tetap diperiksa layar dengan `can(...)`."""
    reval = doc.get("purpose") == "revalidation" and bool(doc.get("revalidation"))
    spec_eid = (doc.get("spec") or {}).get("entity_id") or doc.get("entity_id", "")
    return {
        "pick_winner": reval or await specs.role_allowed(actor, "sample_decision_roles", doc.get("entity_id", "")),
        "approve_spec": await specs.role_allowed(actor, "spec_approval_roles", spec_eid),
    }


def spec_summary(spec: Dict[str, Any], template_name: str = "") -> Dict[str, Any]:
    t = spec.get("target") or {}
    return {"id": spec.get("id"), "number": spec.get("number"), "status": spec.get("status"),
            "fabric_type": t.get("fabric_type", ""), "gramasi": t.get("gramasi"), "lebar": t.get("lebar"),
            "template_id": spec.get("template_id", ""), "template_name": template_name,
            "sku_hint": spec.get("sku_hint", ""), "product_sku": spec.get("product_sku", "")}


async def attach_spec_summaries(rows: List[Dict[str, Any]]) -> None:
    """Kartu daftar: ringkas spesifikasi (induk · jenis kain · gramasi · lebar) tanpa membuka rincian."""
    ids = [r.get("spec_id") for r in rows if r.get("spec_id")]
    if not ids:
        return
    specs_ = {s["id"]: s for s in await db.md_specs.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "number": 1, "status": 1, "target": 1,
                                                                                    "template_id": 1, "sku_hint": 1, "product_sku": 1}).to_list(len(ids))}
    tpl_ids = list({s.get("template_id") for s in specs_.values() if s.get("template_id")})
    tpls = {t["id"]: t.get("name", "") for t in await db.product_templates.find({"id": {"$in": tpl_ids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(tpl_ids))} if tpl_ids else {}
    for r in rows:
        s = specs_.get(r.get("spec_id"))
        r["spec_summary"] = spec_summary(s, tpls.get(s.get("template_id"), "")) if s else None


async def link_spec(sample_id: str, spec: Dict[str, Any], *, actor: str = "") -> Dict[str, Any]:
    await db[COLL].update_one({"id": sample_id}, {"$set": {
        "spec_id": spec["id"], "spec_number": spec.get("number", ""), "updated_at": now_iso()}})
    await db.md_specs.update_one({"id": spec["id"]}, {"$addToSet": {"sample_ids": sample_id}})
    doc = await get_sample(sample_id)
    await _log_design(doc, actor, "spec_linked", f"Spesifikasi {spec.get('number')} dilengkapi untuk {doc.get('number')}")
    return doc


async def master_data_of(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Ringkasan master data yang lahir dari permintaan sample ini (untuk panel 'Master data' di rincian)."""
    dec = doc.get("decision") or {}
    spec = doc.get("spec") or {}
    out: Dict[str, Any] = {"spec": None, "product": None, "template": None, "contract": None,
                           "supplier_item": None, "color": None, "decided": bool(dec.get("supplier_id")),
                           "contract_state": keadaan_kontrak(doc, spec.get("status") or "") if dec.get("supplier_id") else ""}   # T-31
    if spec:
        out["spec"] = {"id": spec.get("id"), "number": spec.get("number"), "status": spec.get("status"),
                       "lifecycle": spec.get("lifecycle"), "title": spec.get("title"),
                       "sku_hint": spec.get("sku_hint", ""), "template_id": spec.get("template_id", ""),
                       "target": spec.get("target") or {}, "base_unit": spec.get("base_unit", "")}
        # KODE (Task 3) — cara SKU lahir saat ACC (otomatis dari induk berkode baru / wajib diketik / tanpa induk),
        # dibaca dari spesifikasi tersimpan (salinan di sample tidak memuat SKU konsep).
        out["kode_sku"] = await specs.kode_sku_acc(
            await db.md_specs.find_one({"id": spec.get("id")}, {"_id": 0, "id": 1, "template_id": 1, "target_product_id": 1,
                                                                 "variant_options": 1, "new_axis_values": 1, "color_target": 1, "warna_ditegaskan": 1})
            or spec, doc)
    product_id = dec.get("product_id") or spec.get("product_id") or doc.get("product_id") or ""
    if product_id:
        prod = await db.products.find_one({"id": product_id}, {"_id": 0, "id": 1, "sku": 1, "name": 1,
                                                                "lifecycle": 1, "template_id": 1,
                                                                "variant_attrs": 1, "variant_options": 1,
                                                                "color_ref": 1, "supplier_colors": 1, "rnd_supplier": 1})
        if prod:
            out["product"] = prod
    template_id = (out["product"] or {}).get("template_id") or spec.get("template_id") or ""
    if template_id:
        tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0, "id": 1, "name": 1, "code": 1, "sku_prefix": 1})
        if tpl:
            out["template"] = tpl
    if dec.get("contract_id"):
        out["contract"] = {"id": dec["contract_id"], "number": dec.get("contract_number", ""), "price": dec.get("price")}
    if dec.get("supplier_item_id"):
        out["supplier_item"] = {"id": dec["supplier_item_id"], "supplier_sku": dec.get("supplier_sku", ""),
                                "supplier_name": dec.get("supplier_name", "")}
    color_id = (doc.get("color_target") or {}).get("color_id") or ""
    if color_id:
        col = await db.color_library.find_one({"id": color_id}, {"_id": 0, "id": 1, "code": 1, "name": 1, "hex": 1,
                                                                  "factory_name": 1, "supplier_variants": 1})
        if col:
            out["color"] = col
    return out


async def list_samples(query: Dict[str, Any], *, q: str = "", status: str = "",
                       sample_type: str = "", spec_id: str = "", so_id: str = "",
                       limit: int = 200) -> List[Dict[str, Any]]:
    flt = dict(query or {})
    if status:
        flt["status"] = status
    if sample_type:
        # FASE S — `sample_types` adalah ARRAY: kecocokan Mongo pada array berarti
        # KEANGGOTAAN, jadi satu penyaring melayani dokumen ber-satu-jenis maupun
        # ber-banyak-jenis. Dokumen lama (`sample_type` tunggal) ikut lewat `$or`
        # supaya daftar tidak mendadak kosong bila migrasi belum dijalankan.
        code = str(sample_type).strip().lower()
        flt["$and"] = (flt.get("$and") or []) + [
            {"$or": [{"sample_types": code}, {"sample_type": code}]}]
    if spec_id:
        flt["spec_id"] = spec_id
    if so_id:
        flt["so_id"] = so_id
    if q:
        rx = {"$regex": search_pattern(q), "$options": "i"}
        from services.field_visibility import pelaku_boleh_lihat
        flt["$or"] = [{"number": rx}, {"title": rx}, {"spec_number": rx}, {"color_target.name": rx}, {"so_number": rx},
                      # G6-A — nama pemasok hanya dicari untuk yang boleh melihatnya: hasil cari pun menjawab
                      *([{"participants.supplier_name": rx}] if await pelaku_boleh_lihat("supplier") else [])]
    rows = await db[COLL].find(flt, {"_id": 0}).sort("created_at", -1).to_list(limit)
    return [safe_doc(r) for r in rows]


async def patch_sample(sample_id: str, payload: Dict[str, Any], actor: str = "") -> Dict[str, Any]:
    cur = await _get(sample_id)
    if cur.get("status") not in OPEN_STATUSES:
        raise RndError(f"Permintaan berstatus '{cur.get('status')}' tidak bisa diubah.")
    data: Dict[str, Any] = {}
    for key in ("title", "brief", "unit"):
        if payload.get(key) is not None:
            data[key] = payload[key]
    if payload.get("target_date") is not None:
        data["target_date"] = str(payload["target_date"])[:10]
    if payload.get("qty_requested") is not None:
        data["qty_requested"] = parse_decimal(payload["qty_requested"])
    if payload.get("color_target") is not None:
        data["color_target"] = await specs.warna_diubah(payload["color_target"], cur.get("color_target"))
    if payload.get("design_id") is not None:
        data.update(await specs._design_snapshot(  # noqa: SLF001
            payload["design_id"], int(payload.get("design_version") or 0)))
        await _assert_design_not_held(data.get("design_id", ""), types_of(cur))
    # FASE S — jenis sampling boleh DITAMBAH selama permintaan masih terbuka
    # (mis. "labdip sudah jalan, sekarang minta handfeel juga"). Jenis yang SUDAH
    # punya round tidak boleh dibuang: riwayat & bukti yang sudah ada akan menjadi
    # round tanpa jenis — persis kelas cacat yang `type_code` ini menutup.
    if payload.get("sample_types") is not None:
        eid = cur.get("entity_id", "")
        want = await _resolve_types({"sample_types": payload["sample_types"]}, None,
                                    cur.get("line_code", ""), eid)
        used = {_type_of_round(r, cur) for r in (cur.get("rounds") or [])}
        lost = sorted(used - set(want))
        if lost:
            raise RndError(
                f"Jenis {', '.join(lost)} sudah punya round berjalan — tidak bisa "
                "dibuang dari permintaan ini. Batalkan permintaannya dan buat baru "
                "bila memang salah jenis.")
        pol = await rnd_gate.policy(eid)
        if bool(pol.get("require_design_for_proofing", True)) \
                and not (data.get("design_id", cur.get("design_id")) or ""):
            for code in want:
                meta = await mreg.sample_type_meta(code, eid)
                if meta.get("requires_design"):
                    raise RndError(
                        f"Jenis '{meta.get('label') or code}' WAJIB merujuk kode desain. "
                        "Pilih desainnya lebih dulu.")
        data["sample_types"] = want
        await _assert_design_not_held(data.get("design_id", cur.get("design_id", "")), want)
    # FASE S — tautan pesanan bisa dipasang belakangan (permintaan sering lahir
    # sebelum pesanannya turun). Nomornya di-snapshot supaya pencarian tidak perlu
    # join, dan refs ditulis DUA ARAH lewat `safe_link` (INV-REF-04).
    if payload.get("so_id") is not None:
        so_id = str(payload["so_id"] or "").strip()
        if so_id:
            so = await db.sales_orders.find_one({"id": so_id},
                                                {"_id": 0, "number": 1,
                                                 "customer_id": 1})
            if not so:
                raise RndError("Pesanan yang ditautkan tidak ditemukan.")
            data["so_id"] = so_id
            data["so_number"] = so.get("number", "")
            if not cur.get("customer_id"):
                data["customer_id"] = so.get("customer_id", "")
        else:
            data["so_id"], data["so_number"] = "", ""
    if payload.get("customer_id") is not None:
        data["customer_id"] = str(payload["customer_id"] or "").strip()
    data["updated_at"] = now_iso()
    await db[COLL].update_one({"id": sample_id}, {
        "$set": data,
        "$push": {"timeline": timeline_entry("updated", "Permintaan diperbarui", actor)}})
    if "target_date" in data:
        await segarkan_dokumen(cur)   # G6-A
    if data.get("color_target") and cur.get("spec_id"):
        # G7-L2 — warna yang baru diisi di sample ikut ke spesifikasinya bila di sana masih kosong (sama dengan saat dibuat).
        kosong = {f"color_target.{k}": {"$in": [None, ""]} for k in ("color_id", "name", "hex", "pantone_code")}
        await db.md_specs.update_one({"id": cur["spec_id"], "status": {"$in": ["draft", "review"]}, **kosong},
                                     {"$set": {"color_target": data["color_target"], "updated_at": now_iso()}})
    if data.get("so_id"):
        await refs.safe_link(("md_sample", sample_id), ("sales_order", data["so_id"]),
                             "parent", note="permintaan pelanggan")
    return await get_sample(sample_id)


def _seperti_dibaca(cur: Dict[str, Any]) -> Dict[str, Any]:
    """Syarat tulis untuk aksi yang menghitung dari daftar ronde: status DAN isinya masih seperti yang dibaca."""
    return {"status": cur.get("status"), "updated_at": cur.get("updated_at")}


async def cancel_sample(sample_id: str, reason: str, actor: str = "") -> Dict[str, Any]:
    cur = await _get(sample_id)
    if cur.get("status") == "decided":
        raise RndError("Permintaan yang sudah diputus tidak bisa dibatalkan — "
                       "jejaknya dipakai kontrak & barang supplier.")
    if cur.get("status") == "cancelled":
        await tolak_kalah("md_samples", sample_id, detail=(
            f"Permintaan {cur.get('number') or 'ini'} sudah dibatalkan. Alasannya: {cur.get('cancel_reason') or 'tidak ditulis'}."))
    if cur.get("status") == "pending_pic":
        raise RndError("Hasil uji ulang GAGAL menunggu keputusan PIC — tidak bisa dibatalkan; catat keputusan PIC.")
    await pintu_status.tulis("md_samples", {"id": sample_id}, {
        "$set": {"status": "cancelled", "cancel_reason": reason, "updated_at": now_iso()},
        "$unset": {REVAL_KEYS: ""},
        "$push": {"timeline": timeline_entry("cancelled", "Dibatalkan", actor, reason)}}, catatan=reason, hanya_dari=cur["status"])
    await segarkan_dokumen(cur)   # G6-A
    return await get_sample(sample_id)


# ─── Kirim ke supplier + round ───────────────────────────────────────
def _new_round(no: int, snap: Dict[str, str], type_code: str, due: str,
               opened_by: str = "", over_limit_reason: str = "") -> Dict[str, Any]:
    """Satu baris round. `type_code` WAJIB ada sejak lahir (FASE S).

    Round tanpa jenis akan tampak di dua rangkaian sekaligus (atau tak tampak di
    mana pun) begitu satu permintaan menempuh lebih dari satu jenis — karena itu
    tidak ada jalur pembuatan round yang boleh melewatkannya.
    """
    return {
        "id": new_id("rnd"), "round_no": int(no), **snap,
        "type_code": str(type_code or "").strip().lower(),
        "status": "open", "sent_at": now_iso(), "due_date": due, "received_at": "",
        "note": "", "attachments": [], "measurements": {}, "cost": 0.0,
        "result": "", "score": None, "assessed_by": "", "assessed_at": "",
        "performed_by": "", "overdue": False, "opened_by": opened_by,
        # FASE S — jejak QC FISIK sample (siapa & kapan memegang kainnya). `verdict`
        # memakai `result` yang sudah ada supaya tidak lahir penilaian kedua.
        "qc": {},
        **({"over_limit_reason": over_limit_reason} if over_limit_reason else {}),
    }


async def send_sample(sample_id: str, supplier_ids: List[str], *, due_date: str = "",
                      note: str = "", type_codes: Optional[List[str]] = None,
                      actor: str = "") -> Dict[str, Any]:
    """Kirim permintaan ke ≥1 supplier × ≥1 JENIS sampling sekaligus.

    FASE S — round 1 dibuka untuk **tiap kombinasi** (supplier × jenis). Supplier
    yang sudah diundang tidak diundang ulang, tetapi JENIS baru untuk supplier lama
    tetap boleh ditambah: dulu pengecekan hanya melihat supplier, sehingga
    "tambahkan handfeel ke supplier yang sudah mengerjakan labdip" ditolak dengan
    kalimat "semua supplier sudah diundang" — pekerjaan sah yang tak bisa dicatat.
    """
    cur = await _get(sample_id)
    if cur.get("status") not in ("draft", "sent", "in_progress"):
        raise RndError(f"Permintaan berstatus '{cur.get('status')}' tidak bisa dikirim lagi.")
    ids = list(dict.fromkeys(pemasok_asli(cur, s) for s in supplier_ids or [] if s))
    if not ids:
        raise RndError("Pilih minimal satu supplier tujuan permintaan sample.")
    rv_sid = (cur.get("revalidation") or {}).get("supplier_id")
    if rv_sid and any(s != rv_sid for s in ids):   # L03 LN-034 — supplier lain = siklus uji ulang terpisah
        raise RndError("Uji ulang ini hanya untuk supplier yang sedang diuji — "
                       "buat permintaan uji ulang terpisah untuk supplier lain.")
    kinds = types_of(cur)
    want = [str(t).strip().lower() for t in (type_codes or []) if str(t or "").strip()]
    for t in want:
        if t not in kinds:
            raise RndError(
                f"Jenis '{t}' bukan bagian permintaan {cur.get('number')} "
                f"(jenis yang diminta: {', '.join(kinds) or '—'}). Ubah permintaannya "
                "lebih dulu bila memang ingin menambah jenis.")
    kinds = want or kinds
    if not kinds:
        raise RndError("Permintaan ini belum punya jenis sampling — tidak ada yang "
                       "bisa dikirim. Ubah permintaannya lebih dulu.")
    # UAT 24 Okt (P3.5/P3.4) — surat perintah ke supplier: labdip wajib punya acuan warna; proofing wajib desain ACC + PNG cetak.
    from services import rnd_flow_service as _flow
    try:
        if "labdip" in kinds:
            _flow.assert_acuan_warna(cur)
        if "proofing" in kinds and cur.get("design_id") and not _flow.exempt(cur):
            await _flow.assert_design_usable(cur["design_id"], for_send=True)
    except _flow.FlowError as exc:
        raise RndError(str(exc)) from exc
    pol = await rnd_gate.policy(cur.get("entity_id", ""))
    sla = int(pol.get("round_sla_days") or _bawaan("rnd.round_sla_days"))   # G2-D (05-A5-3) — cadangan = registry
    due = (due_date or "")[:10] or _plus_days("", sla)
    existing_parts = {p["supplier_id"] for p in (cur.get("participants") or [])}
    have = {(r.get("supplier_id"), _type_of_round(r, cur)) for r in (cur.get("rounds") or [])}
    new_parts, new_rounds = [], []
    for sid in ids:
        snap = await _supplier_snapshot(sid, kinds, cur.get("entity_id", ""))
        if sid not in existing_parts:
            new_parts.append({**snap, "status": "invited", "rounds": 0, "best_score": None,
                              "types": {}, "invited_at": now_iso()})
        for tcode in kinds:
            if (sid, tcode) in have:
                continue
            new_rounds.append(_new_round(1, snap, tcode, due, opened_by=actor))
    if not new_rounds:
        raise RndError("Semua kombinasi supplier × jenis yang dipilih sudah punya "
                       "round pada permintaan ini. Untuk iterasi berikutnya gunakan "
                       "\"Buka round berikutnya\" pada jenis yang bersangkutan.")
    push: Dict[str, Any] = {"rounds": {"$each": new_rounds},
                            "timeline": timeline_entry(
                                "sent",
                                f"Dikirim ke supplier: {len(new_rounds)} ronde dibuka "
                                f"({len(ids)} supplier × {len(kinds)} jenis: "
                                f"{', '.join(_jenis_label(k) for k in kinds)}) · target {_tgl_id(due)}",
                                actor, note)}
    if new_parts:
        push["participants"] = {"$each": new_parts}
    await pintu_status.tulis("md_samples", {"id": sample_id}, {
        "$set": {"status": "sent", "sent_at": cur.get("sent_at") or now_iso(),
                 "updated_at": now_iso()},
        "$push": push}, hanya_dari=_seperti_dibaca(cur))   # dua "Kirim" bersamaan tidak membuka ronde yang sama dua kali
    return await _recalc(sample_id)


async def open_round(sample_id: str, supplier_id: str, *, type_code: str = "",
                     due_date: str = "", note: str = "",
                     reason: str = "", actor: Dict[str, Any]) -> Dict[str, Any]:
    """Buka round berikutnya (rnd 2, 3, …) untuk satu supplier **pada satu jenis**.

    Kuota `rnd.max_rounds` dihitung PER (supplier × jenis): revisi warna tidak boleh
    menghabiskan kuota perbaikan handfeel, karena keduanya pekerjaan yang berbeda.
    """
    cur = await _get(sample_id)
    supplier_id = pemasok_asli(cur, supplier_id)
    if cur.get("status") not in OPEN_STATUSES:
        raise RndError(f"Permintaan berstatus '{cur.get('status')}' tidak bisa menambah round.")
    kinds = types_of(cur)
    tcode = str(type_code or "").strip().lower()
    if not tcode:
        if len(kinds) == 1:
            tcode = kinds[0]
        else:
            raise RndError(
                "Permintaan ini menempuh beberapa jenis sampling "
                f"({', '.join(kinds)}) — sebutkan JENIS mana yang minta round "
                "berikutnya, supaya riwayatnya tidak tercampur.")
    if tcode not in kinds:
        raise RndError(f"Jenis '{tcode}' bukan bagian permintaan ini "
                       f"(jenis yang diminta: {', '.join(kinds) or '—'}).")
    mine = [r for r in (cur.get("rounds") or [])
            if r.get("supplier_id") == supplier_id and _type_of_round(r, cur) == tcode]
    if not mine:
        raise RndError("Supplier ini belum diundang untuk jenis tersebut. Kirim "
                       "permintaannya lebih dulu (tombol Kirim ke supplier).")
    last = max(mine, key=lambda r: int(r.get("round_no") or 0))
    if not last.get("result"):
        raise RndError(f"Round {last.get('round_no')} ({tcode}) belum dinilai. "
                       "Selesaikan penilaiannya sebelum membuka round berikutnya.")
    if last.get("result") == "acc":
        raise RndError(f"Round terakhir jenis '{tcode}' sudah ACC — tidak perlu "
                       "round tambahan.")
    pol = await rnd_gate.policy(cur.get("entity_id", ""))
    max_rounds = int(pol.get("max_rounds") or 3)
    next_no = int(last.get("round_no") or 0) + 1
    if next_no > max_rounds:
        from dependencies import has_permission
        if not await has_permission(actor or {}, "rnd", "extend_rounds") or not (reason or "").strip():   # PR-T2
            raise RndError(
                f"Batas iterasi {max_rounds} round sudah tercapai untuk supplier ini "
                f"pada jenis '{tcode}'. Round tambahan hanya boleh dibuka "
                "pemegang akses 'Buka ronde di atas batas' (bawaan manajer/admin) DENGAN alasan tertulis "
                "(ubah batas di Pusat Pengaturan → R&D & Desain).")
    sla = int(pol.get("round_sla_days") or _bawaan("rnd.round_sla_days"))   # G2-D (05-A5-3) — cadangan = registry
    snap = await _supplier_snapshot(supplier_id, [tcode], cur.get("entity_id", ""))
    row = _new_round(next_no, snap, tcode,
                     (due_date or "")[:10] or _plus_days("", sla),
                     opened_by=(actor or {}).get("name", ""),
                     over_limit_reason=reason or "")
    await pintu_status.tulis("md_samples", {"id": sample_id}, {
        "$push": {"rounds": row, "timeline": timeline_entry(
            "round_opened", f"Ronde {next_no} ({_jenis_label(tcode)}) dibuka untuk "
                            f"{snap['supplier_name']}",
            (actor or {}).get("name", ""), note or reason)},
        "$set": {"status": "in_progress", "updated_at": now_iso()}}, hanya_dari=_seperti_dibaca(cur))
    return await _recalc(sample_id)


async def add_attachment(sample_id: str, round_id: str, filename: str, content_type: str,
                         data: bytes, actor: str = "") -> Dict[str, Any]:
    cur = await _get(sample_id)
    rnd = _round_of(cur, round_id)
    if rnd.get("result"):
        raise RndError("Round sudah dinilai — lampiran tidak bisa ditambah lagi "
                       "(jejak tidak boleh diubah setelah dinilai).")
    ctype = storage.validate_upload(filename, content_type, len(data), data[:16])
    path = storage.build_path("rnd_samples", storage.ext_of(filename))
    await storage.put_object(path, data, ctype)
    meta = {"id": new_id("file"), "filename": filename, "path": path,
            "content_type": ctype, "size": len(data), "uploaded_by": actor,
            "uploaded_at": now_iso()}
    await db[COLL].update_one(
        {"id": sample_id, "rounds.id": round_id},
        {"$push": {"rounds.$.attachments": meta}, "$set": {"updated_at": now_iso()}})
    return safe_doc(meta)


async def get_attachment(sample_id: str, round_id: str, file_id: str):
    cur = await _get(sample_id)
    rnd = _round_of(cur, round_id)
    for f in (rnd.get("attachments") or []):
        if f.get("id") == file_id:
            data, ctype = await storage.get_object(f["path"])
            return data, f.get("content_type") or ctype
    raise RndError("Lampiran tidak ditemukan.")


async def _validate_measurements(type_code: str, raw: Dict[str, Any],
                                 entity_id: str) -> Dict[str, Any]:
    """Hasil ukur round — **kolom & kewajibannya LAHIR DARI MASTER**, bukan dari `if`.

    Tiga hal yang dijaga di sini, dan tiga-tiganya pernah gagal senyap sebelum FASE S:
      1. field yang diminta master WAJIB terisi (dulu `RoundMeasurements` punya 5 field
         tetap, jadi `handfeel_score` tidak punya tempat dan `delta_e` diminta pada
         handfeel yang tidak mengukur warna);
      2. field yang TIDAK diminta jenis ini ditolak dengan menyebut kolom yang benar —
         kalau dibiarkan lewat, dokumen menyimpan angka yang tak pernah ditampilkan;
      3. angka di luar batas wajar (ΔE 120, skor handfeel 50) ditolak. Ini bukan
         penilaian mutu — hanya menangkap salah ketik yang tampak masuk akal.
    """
    want = await mreg.measurement_fields_of(type_code, entity_id)
    shape = {m["value"]: m for m in dr.enum_items("sample_measurement")}
    given: Dict[str, Any] = {}
    for k, v in (raw or {}).items():
        key = str(k or "").strip().lower()
        if not key:
            continue
        given[key] = None if v in (None, "") else parse_decimal(v)
    unknown = [k for k in given if k not in want]
    if unknown:
        raise RndError(
            f"Hasil ukur {', '.join(sorted(unknown))} tidak diminta untuk jenis "
            f"'{type_code}'. Kolom yang diminta: "
            f"{', '.join(shape.get(w, {}).get('label', w) for w in want) or '(tidak ada)'}. "
            "Ubah daftarnya di Pengaturan → Master → Jenis Sampling bila memang perlu.")
    missing = [w for w in want if given.get(w) is None]
    if missing:
        raise RndError(
            "Hasil ukur WAJIB diisi untuk jenis "
            f"'{type_code}': {', '.join(shape.get(m, {}).get('label', m) for m in missing)}. "
            "Nilai ini yang dipakai membandingkan supplier — tanpa angkanya, "
            "penilaian jadi selera.")
    for key, val in given.items():
        meta = shape.get(key) or {}
        lo, hi = meta.get("min"), meta.get("max")
        if lo is not None and float(val) < float(lo) - EPS:
            raise RndError(f"{meta.get('label', key)} = {val:g} di bawah batas wajar "
                           f"({lo}). Periksa angkanya.")
        if hi is not None and float(val) > float(hi) + EPS:
            raise RndError(f"{meta.get('label', key)} = {val:g} di atas batas wajar "
                           f"({hi}) {meta.get('unit', '')}. Periksa angkanya.")
    return given


async def submit_round(sample_id: str, round_id: str, payload: Dict[str, Any],
                       actor: str = "", performer: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Setor hasil round — **lampiran + catatan WAJIB** (PS-18) + hasil ukur (FASE S)."""
    cur = await _get(sample_id)
    rnd = _round_of(cur, round_id)
    if rnd.get("status") != "open":
        raise RndError(f"Round {rnd.get('round_no')} sudah disetor "
                       f"(status '{rnd.get('status')}').")
    pol = await rnd_gate.policy(cur.get("entity_id", ""))
    need_proof = bool(pol.get("require_attachment_on_round", True))
    note = (payload.get("note") or "").strip()
    if need_proof and not (rnd.get("attachments") or []):
        raise RndError("Tidak bisa menutup round tanpa LAMPIRAN bukti "
                       "(foto hasil / artwork / hasil ukur). Unggah dulu minimal 1 berkas.")
    if need_proof and not note:
        raise RndError("Catatan/penjelasan hasil WAJIB diisi saat menutup round.")
    tcode = _type_of_round(rnd, cur)
    meas = await _validate_measurements(tcode, payload.get("measurements") or {},
                                        cur.get("entity_id", ""))
    if not performer:
        raise PerformerRequired("Pilih PELAKSANA (dikerjakan oleh) — akun yang benar-benar "
                                "mengerjakan sample ini. Penginput dicatat terpisah.")
    at = now_iso()
    await pintu_status.tulis("md_samples",
        {"id": sample_id, "rounds": {"$elemMatch": {"id": round_id, "status": "open"}}},
        {"$set": {
            "rounds.$.status": "submitted", "rounds.$.received_at": at,
            "rounds.$.note": note, "rounds.$.measurements": meas,
            "rounds.$.cost": parse_decimal(payload.get("cost"), 2),
            "rounds.$.performed_by": performer["name"],
            "rounds.$.performed_by_user_id": performer["id"],
            "rounds.$.recorded_by": actor,
            "rounds.$.proof_required": need_proof,
            "rounds.$.overdue": _is_overdue(rnd.get("due_date", ""), at),
            "status": "in_progress", "updated_at": at}}, hanya_dari=OPEN_STATUSES)
    await db[COLL].update_one({"id": sample_id}, {"$push": {"timeline": timeline_entry(
        "round_submitted", f"Hasil ronde {rnd.get('round_no')} ({_jenis_label(tcode)}) "
                           f"dari {rnd.get('supplier_name')} disetor — dikerjakan "
                           f"{performer['name']}, dicatat {actor or 'Sistem'}", actor, note)}})
    return await _recalc(sample_id)


async def assess_round(sample_id: str, round_id: str, payload: Dict[str, Any],
                       actor: Dict[str, Any]) -> Dict[str, Any]:
    cur = await _get(sample_id)
    rnd = _round_of(cur, round_id)
    if rnd.get("status") != "submitted":
        raise RndError("Hanya round yang sudah disetor (dengan bukti) bisa dinilai.")
    result = (payload.get("result") or "").strip().lower()
    if result not in ROUND_RESULTS:
        raise RndError(f"Hasil penilaian harus salah satu: {', '.join(ROUND_RESULTS)}.")
    score = payload.get("score")
    score = None if score in (None, "") else parse_decimal(score, 2)
    if result == "acc" and score is None:
        raise RndError("Skor penilaian wajib diisi saat memberi ACC — supaya kinerja "
                       "pelaksana & supplier bisa dibandingkan antar periode.")
    if score is not None and not (0 <= score <= 100):
        raise RndError("Skor harus di antara 0 dan 100.")
    name = (actor or {}).get("name", "")
    at = now_iso()
    tcode = _type_of_round(rnd, cur)
    # FASE S — jejak QC FISIK sample: siapa memegang kainnya & kapan. `verdict`
    # SENGAJA memakai `result` yang sudah ada (bukan enum kedua): dua kosakata untuk
    # satu keputusan akan bercabang, dan laporan QC berhenti bisa dipercaya.
    qc = {"by": name, "at": at, "verdict": result,
          "note": payload.get("note") or "", "type_code": tcode}
    await pintu_status.tulis("md_samples",
        {"id": sample_id, "rounds": {"$elemMatch": {"id": round_id, "status": "submitted"}}},
        {"$set": {"rounds.$.status": "assessed", "rounds.$.result": result,
                  "rounds.$.score": score, "rounds.$.assessed_by": name,
                  "rounds.$.assessed_at": at,
                  "rounds.$.assess_note": payload.get("note") or "",
                  "rounds.$.qc": qc,
                  "updated_at": at}}, hanya_dari={"status": {"$ne": "cancelled"}})
    await db[COLL].update_one({"id": sample_id}, {"$push": {"timeline": timeline_entry(
        "round_assessed", f"Ronde {rnd.get('round_no')} ({_jenis_label(tcode)} · "
                          f"{rnd.get('supplier_name')}) → {_RESULT_LABEL.get(result, result)}"
                          + (f" · skor {score:g}" if score is not None else ""),
        name, payload.get("note") or "")}})
    return await _recalc(sample_id)


# ─── FASE S — PELAKSANAAN: sample JADI lalu DIKIRIM (user story S.F-4) ────────
async def finish_sample(sample_id: str, payload: Dict[str, Any],
                        actor: str = "") -> Dict[str, Any]:
    """Tandai sample **JADI** (fisiknya sudah ada di tangan).

    Prasyarat: minimal satu round ber-hasil `acc`. Tanpa itu, "jadi" berarti "sudah
    dibuat tetapi belum tentu benar" — dan kolom tanggalnya akan dipakai orang lain
    sebagai bukti bahwa sample-nya sah.
    """
    cur = await _get(sample_id)
    if cur.get("status") == "cancelled":
        raise RndError("Permintaan yang dibatalkan tidak bisa ditandai jadi.")
    if cur.get("finished_at"):
        raise RndError(f"Sample ini sudah ditandai jadi pada "
                       f"{str(cur['finished_at'])[:10]}.")
    if not any(r.get("result") == "acc" for r in (cur.get("rounds") or [])):
        raise RndError("Belum ada round yang ACC — nilai dulu hasil sample-nya. "
                       "Menandai 'jadi' tanpa ACC membuat tanggalnya jadi bukti palsu.")
    # UAT 24 Okt (P4.7) — "Terima sampel fisik" baru setelah PEMENANG dipilih (sampel fisik = milik pemenang).
    if cur.get("status") not in ("decided",):
        raise RndError("Pilih pemenang dulu — sampel fisik yang diterima adalah sampel dari supplier pemenang.")
    at = (str(payload.get("date") or "")[:10] or now_iso())
    note = (payload.get("note") or "").strip()
    await db[COLL].update_one({"id": sample_id}, {
        "$set": {"finished_at": at, "finished_by": actor, "finish_note": note,
                 "updated_at": now_iso()},
        "$push": {"timeline": timeline_entry(
            "finished", f"Sampel fisik diterima ({_tgl_id(tanggal_buku(at))})", actor, note)}})
    await _log_design(cur, actor, "proofing_finished" if _is_proofing_sample(cur) else "sample_finished",
                      f"{cur.get('number')}: sampel fisik diterima ({_tgl_id(tanggal_buku(at))})" + (f" — {note}" if note else ""),
                      sample_status=cur.get("status"), finished_at=tanggal_buku(at))
    return await get_sample(sample_id)


async def deliver_sample(sample_id: str, payload: Dict[str, Any],
                         actor: str = "") -> Dict[str, Any]:
    """Catat sample sudah **DIKIRIM** — tujuannya WAJIB.

    Kenapa tujuan wajib: laporan "sample sudah dikirim" tanpa tujuan tidak bisa
    dipakai menjawab pertanyaan yang benar-benar ditanyakan pemilik ("sample untuk
    pelanggan mana yang belum kembali?"). Pilihannya dari registry
    (`sample_deliver_target`), bukan teks bebas.
    """
    cur = await _get(sample_id)
    if cur.get("status") == "cancelled":
        raise RndError("Permintaan yang dibatalkan tidak bisa dicatat pengirimannya.")
    if not cur.get("finished_at"):
        raise RndError("Tandai **Sample Jadi** lebih dulu — pengiriman sample yang "
                       "belum jadi tidak mungkin terjadi, dan urutannya dipakai "
                       "laporan sebagai bukti.")
    if cur.get("delivered_at"):
        raise RndError(f"Sample ini sudah dicatat dikirim pada "
                       f"{str(cur['delivered_at'])[:10]} "
                       f"({cur.get('delivered_to') or '—'}).")
    to = str(payload.get("to") or payload.get("delivered_to") or "").strip().lower()
    # UAT 24 Okt (P4.7) — "Kirim ke pelanggan" hanya untuk sampel pesanan pelanggan (OD/SO); selain itu diarsipkan.
    if to == "customer" and not (cur.get("special_order_id") or cur.get("so_id") or cur.get("customer_id")):
        raise RndError("Sampel ini bukan untuk pesanan pelanggan — arsipkan (Arsip internal / QC) atau kirim ke sales.")
    if to not in DELIVER_TARGETS:
        raise RndError(
            "Tujuan pengiriman WAJIB dipilih. Pilihan: "
            + ", ".join(f"{t['value']} ({t['label']})"
                        for t in dr.enum_items("sample_deliver_target")) + ".")
    at = (str(payload.get("date") or "")[:10] or now_iso())
    note = (payload.get("note") or "").strip()
    to_name = (payload.get("to_name") or "").strip()
    label = next((t["label"] for t in dr.enum_items("sample_deliver_target")
                  if t["value"] == to), to)
    await db[COLL].update_one({"id": sample_id}, {
        "$set": {"delivered_at": at, "delivered_to": to, "delivered_to_name": to_name,
                 "delivered_by": actor, "deliver_note": note, "updated_at": now_iso()},
        "$push": {"timeline": timeline_entry(
            "delivered", f"Sample dikirim ke {label}"
                         + (f" — {to_name}" if to_name else "")
                         + f" ({_tgl_id(at)})", actor, note)}})
    return await get_sample(sample_id)


# ─── Keputusan pemenang → kontrak + barang supplier ─────────────────────────

def _isi_kontrak(cur: Dict[str, Any], decision: Dict[str, Any], prod: Dict[str, Any]) -> Dict[str, Any]:
    """Isi kontrak harga pemenang dari keputusannya. Syaratnya di `decision.contract_pending`; pemasok dan harganya milik keputusannya."""
    syarat = decision.get("contract_pending") or {}
    makloon = decision.get("partner_kind") == "makloon"
    basis = syarat.get("satuan") or prod.get("base_unit") or cur.get("unit") or "meter"
    if basis not in set(dr.values_of("tariff_basis")):
        basis = "lumpsum"
    if syarat.get("borongan"):
        basis = "lot"   # K-68 — tarif borongan: satu harga per lot/SPK
    return {"contract_type": "makloon" if makloon else "purchase", "partner_id": decision["supplier_id"],
            **({"process_type": decision.get("process_type") or ""} if makloon else {}),
            "title": f"Hasil {' + '.join(types_of(cur)) or 'sample'} {cur.get('number')} — {cur.get('title')}",
            "product_id": prod.get("id") or "", "tariff_basis": basis, "tariff_rate": decision.get("price"), "tariff_qty_source": "output",
            "moq": syarat.get("moq") or 0, "lead_time_days": int(syarat.get("lead_time_days") or 0), "valid_to": syarat.get("valid_to") or "",
            "sample_ref": cur.get("number", ""),
            "notes": f"Dari keputusan sample {cur.get('number')}"}   # G6-A — catatan pemutus tetap di sample-nya


def tanggal_berlaku(v: Any) -> str:
    """Tanggal berlaku kontrak yang sah (hari ini atau sesudahnya, WIB); selain itu ""."""
    try:
        t = date.fromisoformat(str(v or "")[:10]).isoformat()
    except ValueError:
        return ""
    return t if t >= tanggal_buku() else ""


def _lewat(decision: Dict[str, Any]) -> str:
    """Masa berlaku kontrak yang menunggu tetapi sudah lewat; "" = tidak ada."""
    sampai = str((decision.get("contract_pending") or {}).get("valid_to") or "")[:10]
    return sampai if sampai and sampai < tanggal_buku() and not decision.get("contract_id") else ""


async def kontrak_lewat(spec_id: str) -> Optional[Dict[str, str]]:
    """T-31 — pemenang di spesifikasi ini yang masa berlaku kontraknya sudah lewat sebelum barangnya lahir: {number, valid_to}."""
    async for r in db[COLL].find({"spec_id": spec_id, "status": "decided", "decision.contract_pending.valid_to": {"$nin": ["", None]}}, {"_id": 0, "number": 1, "decision": 1}):
        if sampai := _lewat(r["decision"]):
            return {"number": r.get("number") or "", "valid_to": sampai}
    return None


def _kontrak_bersama_barang(sample: Dict[str, Any], status_spek: str) -> bool:
    """Barangnya memang akan lahir dari sample ini: labdip atau proofing yang spesifikasinya masih menunggu ACC. Handfeel hanya memilih bahan dan
    pemasoknya; barangnya lahir dari labdip sesudahnya."""
    return status_spek in ("draft", "review") and bool({"labdip", "proofing"} & set(types_of(sample)))


def keadaan_kontrak(sample: Dict[str, Any], status_spek: str) -> str:
    """Kontrak harga pemenang, untuk layar: jadi, gagal (sebabnya di `contract_error`), bersama_barang, belum (dibuat dengan tombolnya),
    atau mati (kontrak otomatis dimatikan di Pengaturan)."""
    dec = sample.get("decision") or {}
    if dec.get("contract_id"):
        return "jadi"
    if "contract_pending" not in dec:
        return "mati"
    if dec.get("contract_error"):
        return "gagal"
    return "bersama_barang" if _kontrak_bersama_barang(sample, status_spek) else "belum"


async def buat_kontrak_pemenang(sample_id: str, valid_to: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """T-31 — tombol "Buat kontrak" di rincian sample: pemenang yang barangnya tidak lahir bersamanya (handfeel, spesifikasi ditolak), atau yang
    kontraknya gagal dibuat. Barangnya diikat ke kontrak ini bila lahir belakangan (`_bind_product`)."""
    cur = await _get(sample_id)
    await specs._assert_role(actor, "sample_decision_roles", cur.get("entity_id", ""), "membuat kontrak harga pemenang sample")  # noqa: SLF001
    spec = await db.md_specs.find_one({"id": cur.get("spec_id") or "-"}, {"_id": 0, "status": 1, "product_id": 1}) or {}
    keadaan = keadaan_kontrak(cur, spec.get("status") or "") if cur.get("status") == "decided" and (cur.get("decision") or {}).get("supplier_id") else ""
    if keadaan not in ("belum", "gagal"):
        raise HTTPException(409, {"jadi": "Kontrak pemenang ini sudah ada. Muat ulang halamannya.", "mati": "Kontrak otomatis sedang dimatikan. Buat kontraknya di Kontrak Harga.",
                                  "bersama_barang": "Kontraknya dibuat bersama barangnya saat spesifikasinya disetujui.", "": "Pilih pemenangnya dulu."}[keadaan])
    if (sampai := _lewat(cur["decision"])) and not tanggal_berlaku(valid_to) or valid_to and not tanggal_berlaku(valid_to):
        from services.book_date import tanggal_panjang
        raise HTTPException(409, {"code": "KONTRAK_LEWAT", "message": (f"Masa berlakunya sudah lewat ({tanggal_panjang(sampai)}). " if sampai else "")
                                  + "Isi tanggal berlaku yang baru, hari ini atau sesudahnya."})
    from services import atomic_claim as _saga
    name = (actor or {}).get("name", "")
    lk = await _saga.claim(COLL, sample_id, "sample_kontrak", precondition={"status": "decided", "decision.contract_id": {"$in": ["", None]}}, actor=name)
    try:
        dec = dict(lk["decision"])
        if tanggal_berlaku(valid_to):
            dec["contract_pending"] = {**(dec.get("contract_pending") or {}), "valid_to": tanggal_berlaku(valid_to)}
        await _lahirkan_kontrak(lk, dec, dec.get("product_id") or spec.get("product_id") or cur.get("product_id") or "", name)
        if not dec.get("contract_id"):
            raise HTTPException(409, f"Kontraknya belum bisa dibuat. {dec.get('contract_error') or ''}".strip())
        await db[COLL].update_one({"id": sample_id}, {"$push": {"timeline": timeline_entry("contract_created", f"Kontrak harga {dec['contract_number']} dibuat", name)}})
    finally:
        await _saga.release(COLL, sample_id, lk[_saga.LOCK]["token"])
    return await get_sample(sample_id)


async def _lahirkan_kontrak(cur: Dict[str, Any], decision: Dict[str, Any], pid: str, name: str) -> None:
    """T-31 — kontrak harga pemenang lahir bersama barangnya; syaratnya menunggu di `decision.contract_pending` sejak pemenangnya dipilih.
    Dulu kontraknya lahir lebih dulu dan tertinggal tanpa barang bila ACC-nya gagal. Aman diulang: yang sudah tertulis dipakai lagi."""
    if "contract_pending" not in decision or decision.get("contract_id"):
        return
    if lewat := _lewat(decision):   # diteruskan sesudah tanggalnya lewat: diminta lewat tombolnya, bukan dilewati
        from services.book_date import tanggal_panjang
        decision["contract_error"] = f"Masa berlakunya sudah lewat ({tanggal_panjang(lewat)}). Isi tanggal berlaku yang baru."
        await db[COLL].update_one({"id": cur["id"]}, {"$set": {"decision": decision}})
        return
    prod = await db.products.find_one({"id": pid}, {"_id": 0, "id": 1, "base_unit": 1}) or {}
    entity_id = cur.get("entity_id", "")
    try:
        kontrak = await db.supplier_contracts.find_one({"sample_ref": cur.get("number") or "-", "partner_id": decision["supplier_id"], "product_id": pid,
                                                        "entity_id": entity_id}, {"_id": 0}) or \
            await contract_service.create_contract(_isi_kontrak(cur, decision, prod), entity_id=entity_id, actor=name)
    except (contract_service.ContractError, HTTPException) as exc:   # barangnya sudah lahir: sebabnya terlihat, syaratnya tetap disimpan
        decision["contract_error"] = str(getattr(exc, "detail", "") or exc)
        await db[COLL].update_one({"id": cur["id"]}, {"$set": {"decision": decision}})
        return
    decision.pop("contract_pending"), decision.pop("contract_error", None)
    decision.update(contract_id=kontrak["id"], contract_number=kontrak.get("contract_number", ""))
    await db[COLL].update_one({"id": cur["id"]}, {"$set": {"decision": decision}})
    await refs.safe_link(("supplier_contract", kontrak["id"]), ("md_sample", cur["id"]), "parent", note="hasil keputusan sample")


async def _barang_pemasok_sample(cur: Dict[str, Any], supplier_id: str, pid: str) -> Optional[Dict[str, Any]]:
    """Barang pemasok yang sudah lahir dari keputusan sample ini (prosesnya sempat mati sebelum tercatat)."""
    return await db.supplier_items.find_one({"supplier_id": supplier_id, "product_id": pid, "notes": f"Dari keputusan sample {cur.get('number')}"}, {"_id": 0})


async def _bind_product(cur: Dict[str, Any], decision: Dict[str, Any], pid: str, name: str) -> None:
    """Produk hasil ↔ keputusan pemenang: warna, kontrak, barang supplier, eksklusif pelanggan. Dipakai saat ACC
    pemenang dan saat SKU baru lahir belakangan lewat ACC spesifikasi (`bind_decided_samples`)."""
    from services import color_service as _colors
    sample_id = cur["id"]
    await _colors.sync_product_colors(pid)
    await _lahirkan_kontrak(cur, decision, pid, name)
    # Kontrak pemenang lama yang lahir sebelum produknya → ikat ke produk agar sourcing PO memilih kontrak yang benar.
    if decision.get("contract_id"):
        barang = await db.products.find_one({"id": pid}, {"_id": 0, "sku": 1, "name": 1}) or {}
        await db.supplier_contracts.update_one({"id": decision["contract_id"], "product_id": {"$in": ["", None]}},
                                               {"$set": {"product_id": pid, "product_sku": barang.get("sku", ""), "product_name": barang.get("name", ""), "updated_at": now_iso()}})
    # Produk lahir SESUDAH keputusan → daftarkan nama/warna versi supplier pemenang sekarang.
    is_makloon = decision.get("partner_kind") == "makloon"
    if not decision.get("supplier_item_id") and not is_makloon:
        try:
            it = await _barang_pemasok_sample(cur, decision["supplier_id"], pid) or await supplier_item_service.create_item({
                "supplier_id": decision["supplier_id"], "product_id": pid,
                "supplier_sku": decision.get("supplier_sku") or f"{pid[-6:].upper()}-{decision['supplier_id'][-4:].upper()}",
                "supplier_item_name": decision.get("supplier_item_name", ""),
                "supplier_color": decision.get("supplier_color_name") or decision.get("supplier_color_code") or "",
                "supplier_uom": decision.get("supplier_uom", ""), "last_price": decision.get("price") or 0,
                "notes": f"Dari keputusan sample {cur.get('number')}"}, entity_id=cur.get("entity_id", ""), actor=name)
            decision["supplier_item_id"] = it.get("id", "")
            await db[COLL].update_one({"id": sample_id}, {"$set": {"decision": decision}})
        except Exception:  # noqa: BLE001 — kode supplier duplikat bukan alasan gagal
            pass
    if cur.get("exclusive_customer_id"):
        await db.products.update_one({"id": pid}, {"$set": {
            "exclusive_customer_id": cur["exclusive_customer_id"], "exclusive_customer_name": cur.get("customer_name", ""),
            "special_order_id": cur.get("special_order_id", ""), "special_order_number": cur.get("special_order_number", "")}})
    # Cek UI UAT v3 (S13) — artikel baru dari pemenang sample belum punya sumber restock → PR pemenuhan OD diblok
    # (DEC-07). Pemenangnya supplier, jadi default artikel = Supplier; pengaturan yang sudah ada tidak ditimpa.
    prod = await db.products.find_one({"id": pid}, {"_id": 0, "template_id": 1}) or {}
    if prod.get("template_id") and decision.get("supplier_id"):
        tpl = await db.product_templates.find_one({"id": prod["template_id"]}, {"_id": 0, "restock_source": 1})
        if tpl is not None and not (tpl.get("restock_source") or {}).get("mode"):
            from services import restock_source_service as _restock
            await _restock.save(prod["template_id"], {
                "mode": "makloon" if is_makloon else "supplier",
                "note": f"{CATATAN_PEMENANG} {cur.get('number', '')}"},
                {"name": name})
    # MP-T1/MP-T3 (K-65, K-70) — pemenang melahirkan rute utama bila artikel belum punya rute di PT ini:
    # pemasok → "Beli dari <pemasok>"; mitra makloon → kain dasar → tahap proses @ mitra → produk (kontrak hasil putusan).
    if decision.get("supplier_id"):
        from services import product_route_service as _routes
        if is_makloon:
            await _routes.ensure_rnd_makloon_route(pid, decision["supplier_id"], decision.get("contract_id", ""),
                                                   decision.get("process_type", ""), cur.get("entity_id", ""), name,
                                                   cur)
        else:
            await _routes.ensure_rnd_purchase_route(pid, decision["supplier_id"], decision.get("contract_id", ""),
                                                    cur.get("entity_id", ""), name, cur)


def _belum_terikat(decision: Dict[str, Any], product_id: str) -> bool:
    if not decision.get("supplier_id") or decision.get("product_id") not in ("", None, product_id):
        return False   # bukan pemenang pemasok, atau milik barang lain
    return not decision.get("product_id") or bool(decision.get("ikatan_belum")) or "contract_pending" in decision


async def belum_terikat(spec_id: str, product_id: str) -> bool:
    """Ada sample pemenang di spesifikasi ini yang belum selesai terikat ke barangnya?"""
    return any(_belum_terikat(r.get("decision") or {}, product_id) for r in await db[COLL].find({"spec_id": spec_id, "status": "decided"}, {"_id": 0, "decision": 1}).to_list(None))


async def bind_decided_samples(spec_id: str, product_id: str, product_sku: str, actor_name: str, valid_to: str = "") -> int:
    """Cek UI UAT v3 (S13) — SKU lahir SESUDAH pemenang dipilih (spesifikasi dilengkapi belakangan): keputusan
    sample dulu tetap tanpa produk, sehingga harga Pesanan Khusus tidak bisa dikunci. Kaitkan sekarang (idempoten).
    T-31 — `ikatan_belum` menandai yang prosesnya mati di tengah; `valid_to` = tanggal baru untuk kontrak yang masa berlakunya sudah lewat."""
    n = 0
    async for cur in db[COLL].find({"spec_id": spec_id, "status": "decided"}, {"_id": 0}):
        dec = dict(cur.get("decision") or {})
        if not _belum_terikat(dec, product_id):
            continue
        dec.update({"product_id": product_id, "product_sku": product_sku, "ikatan_belum": True})
        dec.pop("master_error", None)
        if _lewat(dec) and tanggal_berlaku(valid_to):
            dec["contract_pending"] = {**dec["contract_pending"], "valid_to": tanggal_berlaku(valid_to)}
        await db[COLL].update_one({"id": cur["id"]}, {"$set": {"decision": dec, "updated_at": now_iso()}})
        await _bind_product(cur, dec, product_id, actor_name)
        await db[COLL].update_one({"id": cur["id"]}, {"$unset": {"decision.ikatan_belum": ""}})
        n += 1
    return n


async def _basis_harga(satuan: str, product_id: str, cur: Dict[str, Any]) -> str:
    """PP-07 — satuan harga yang diketik pemutusnya menjadi satuan kontraknya ("" = tidak diketik, ikut satuan barangnya). Satuan yang
    tidak bisa dihitung ke satuan barangnya ditolak sebelum apa pun tersimpan: dulu Rp85.000 per kg tersimpan Rp85.000 per yard."""
    from services import uom_rules_service as uomr
    per = uomr.normalize_unit(satuan)
    if not per:
        return ""
    prod = await db.products.find_one({"id": product_id}, {"_id": 0}) if product_id else None
    if not prod:   # SKU-nya belum lahir: gramasi dan lebar dari spesifikasinya
        spec = await db.md_specs.find_one({"id": cur.get("spec_id") or ""}, {"_id": 0}) or {}
        prod = {**specs._product_draft({**spec, "base_unit": spec.get("base_unit") or cur.get("unit")}, spec.get("title") or cur.get("title") or "barang ini", "", 0),   # noqa: SLF001
                "status": "konsep"}
    dasar = uomr.normalize_unit(prod.get("base_unit") or "meter")
    if per == dasar:
        return dasar
    if per not in set(dr.values_of("tariff_basis")):
        raise RndError(f"Harga per '{satuan}' belum bisa dipakai di kontrak. Tulis harganya per {dasar}, atau pilih satuan lain dari daftar.")
    try:
        await uomr.convert_with_trail(prod, 1, dasar, per)
    except uomr.UomRuleError as exc:
        raise RndError(f"Harga per {per} belum bisa dihitung ke {dasar}, satuan barangnya. Lengkapi gramasi dan lebarnya, atau tulis harganya "
                       f"per {dasar}. Belum ada yang disimpan.") from exc
    return per


async def lanjutkan_putusan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    """T-31 — putusan pemenang yang prosesnya mati: dijalankan lagi dari awal dengan isian dan pelaku yang tersimpan, di bawah kunci yang sama."""
    from services import niat
    return await niat.teruskan(COLL, doc, "sample_decide", lambda lk, n: decide_sample(lk["id"], n["isi"], n["pelaku"]))


async def decide_sample(sample_id: str, payload: Dict[str, Any],
                        actor: Dict[str, Any]) -> Dict[str, Any]:
    cur = await _get(sample_id)
    payload = {**payload, "supplier_id": pemasok_asli(cur, (payload.get("supplier_id") or "").strip())}
    from services import atomic_claim as _saga
    terhenti = cur.get(_saga.LOCK) or {}
    if terhenti.get("action") == "sample_decide" and "niat" in terhenti and _saga.terhenti(terhenti):
        await lanjutkan_putusan(cur, actor)
        semula = terhenti["niat"]["isi"]
        if (semula.get("supplier_id"), float(semula.get("price") or 0)) != (payload["supplier_id"], float(payload.get("price") or 0)):
            raise RndError("Putusan sebelumnya sempat terhenti dan baru saja diteruskan dengan isian semula. Muat ulang untuk melihat pemenangnya.")
        return await get_sample(sample_id)
    if cur.get("status") == "decided":
        raise RndError("Permintaan sample ini sudah diputus.")
    if cur.get("status") not in ("in_progress", "assessed"):
        raise RndError(f"Permintaan berstatus '{cur.get('status')}' belum bisa diputus.")
    if cur.get("purpose") == "revalidation" and cur.get("revalidation"):
        # L03 LN-034 — hasil teknis uji ulang: cukup izin rnd.decide (keputusan owner 2026-10-18);
        # tanpa harga & tanpa kontrak otomatis; gagal → menunggu PIC.
        from services import rnd_revalidation_service as _rv
        try:
            return await _rv.decide(cur, payload, actor)
        except _rv.RevalError as exc:
            raise RndError(str(exc)) from exc
    await specs._assert_role(actor, "sample_decision_roles",  # noqa: SLF001
                            cur.get("entity_id", ""), "memutus pemenang sample")
    supplier_id = (payload.get("supplier_id") or "").strip()
    reason_code = (payload.get("reason_code") or "").strip()
    if reason_code not in {r["value"] for r in DECISION_REASONS}:
        raise RndError("Alasan keputusan wajib dipilih dari daftar alasan "
                       "(supaya bisa dilaporkan, bukan teks bebas).")
    acc = [r for r in (cur.get("rounds") or [])
           if r.get("supplier_id") == supplier_id and r.get("result") == "acc"]
    if not acc:
        raise RndError("Supplier ini belum punya round yang ACC — tidak boleh dijadikan "
                       "pemenang. Nilai dulu hasil sample-nya.")
    tests_gap = await rtests.for_sample(cur, supplier_id)
    tests_override = rtests.resolve(tests_gap, payload.get("override_reason"),
                                    (actor or {}).get("name", ""), "Keputusan sample")
    price = parse_decimal(payload.get("price"), 2)
    if price <= 0:
        raise RndError("Harga kesepakatan wajib diisi — keputusan sample membentuk "
                       "kontrak harga yang akan dipakai PO.")
    lock_target = cur.get("exclusive_customer_id") or ""
    if not lock_target and cur.get("spec_id"):
        lock_target = ((await db.md_specs.find_one({"id": cur["spec_id"]}, {"_id": 0, "exclusive_customer_id": 1})) or {}).get("exclusive_customer_id") or ""
    await specs._assert_color_lock(cur.get("color_target") or {}, lock_target, f"sample {cur.get('number', '')}")  # noqa: SLF001
    snap = await _supplier_snapshot(supplier_id)
    is_makloon = snap.get("partner_kind") == "makloon"
    name = (actor or {}).get("name", "")
    entity_id = cur.get("entity_id", "")
    pol = await rnd_gate.policy(entity_id)
    product_id = cur.get("product_id") or ""
    if not product_id and cur.get("spec_id"):
        spec = await db.md_specs.find_one({"id": cur["spec_id"]}, {"_id": 0, "product_id": 1})
        product_id = (spec or {}).get("product_id") or ""
    item = None
    mk_process = await _winner_process(cur, supplier_id) if is_makloon else ""
    # G1-H (X1-05) — periksa dulu semuanya. ACC spesifikasi yang pasti ditolak (satuan beda dengan induk, warna sudah ada,
    # kode SKU milik produk lain) menghentikan keputusan SEBELUM kontrak lahir dan sample terkunci. Data spesifikasi yang belum lengkap (`RndError`)
    # tetap tidak membatalkan pemenang: dicatat di `master_error` seperti sebelumnya.
    acc_isi = {"sku": payload.get("product_sku") or "", "name": payload.get("product_name") or "",
               "price": 0, "note": f"ACC bersama keputusan sample {cur.get('number')}", "warna_sama": bool(payload.get("warna_sama")),
               "contract_valid_to": payload.get("contract_valid_to") or "",
               "override_reason": payload.get("override_reason") or ""}
    acuan = None
    if payload.get("approve_spec") and cur.get("spec_id"):   # ACC-nya sempat mati di tengah putusan ini: dituntaskan dulu, barangnya mungkin sudah lahir
        lk_spek = (await db.md_specs.find_one({"id": cur["spec_id"]}, {"_id": 0, "id": 1, _saga.LOCK: 1}) or {})
        kunci_spek = lk_spek.get(_saga.LOCK) or {}
        if kunci_spek.get("action") == specs.AKSI_ACC and "niat" in kunci_spek and _saga.terhenti(kunci_spek):
            await specs.lanjutkan_acc(lk_spek, actor)
    spec_terbuka = await db.md_specs.find_one({"id": cur["spec_id"], "status": {"$in": ["draft", "review"]}}, {"_id": 0}) \
        if payload.get("approve_spec") and cur.get("spec_id") and cur.get("purpose") != "revalidation" else None
    if spec_terbuka:
        from services import rnd_flow_service as _flow
        acuan = await _flow.acuan_warna(spec_terbuka, cur)   # yang sama dipakai lagi saat ACC sungguhan di bawah
        saran = "Perbaiki spesifikasinya dulu, atau pilih pemenang tanpa ACC spesifikasi. Belum ada yang disimpan."
        try:
            await specs.periksa_persetujuan(cur["spec_id"], acc_isi, actor, await _flow.warna_labdip_nanti(cur) if "labdip" in types_of(cur) else None, acuan)
        except (SkuBentrok, specs.WarnaBeda) as exc:
            raise RndError(f"{exc} {saran}") from exc
        except RndError:
            pass
        except HTTPException as exc:
            if not isinstance(exc.detail, str):
                raise
            raise HTTPException(exc.status_code, f"{exc.detail} {saran}") from exc
    basis_harga = "" if is_makloon else await _basis_harga(payload.get("supplier_uom") or "", product_id, cur)
    # INV-ATOMIC-01 — klaim atomik md_samples (status in_progress|assessed) sebelum warna,
    # kontrak, produk, dan OD disentuh; dua keputusan paralel → satu 409.
    from services import niat as _niat
    kunci = await _saga.claim(COLL, sample_id, "sample_decide",
                              precondition={"status": {"$in": ["in_progress", "assessed"]}},
                              actor=actor.get("name", ""), niat={"isi": json.loads(json.dumps(payload, default=str)), "pelaku": _niat.pelaku(actor)})
    syarat_kontrak = None
    prod = await db.products.find_one({"id": product_id}, {"_id": 0}) if product_id else None
    if bool(pol.get("auto_contract_on_decide", True)):
        syarat_kontrak = {**({"satuan": basis_harga} if basis_harga else {}), "moq": parse_decimal(payload.get("moq")),   # PP-07 — satuan harga yang diketik ikut ke kontraknya
                          "lead_time_days": int(payload.get("lead_time_days") or 0),
                          "valid_to": (payload.get("valid_to") or "")[:10],
                          "borongan": is_makloon and (payload.get("tariff_mode") or "").strip().lower() == "borongan"}
        try:   # belum ada yang tersimpan → kunci dilepas, bisa diperbaiki & diulang
            await contract_service.create_contract(_isi_kontrak(cur, {
                "contract_pending": syarat_kontrak, "supplier_id": supplier_id, "partner_kind": snap.get("partner_kind", "supplier"),
                "process_type": mk_process, "price": price}, prod or {}), entity_id=entity_id, actor=name, periksa_saja=True)
        except (contract_service.ContractError, HTTPException) as exc:
            await _saga.release(COLL, sample_id, (kunci.get(_saga.LOCK) or {}).get("token", ""))
            raise RndError(str(getattr(exc, "detail", "") or exc)) from exc
        if product_id and not is_makloon:   # barang supplier hanya untuk pemasok (MP-T3)
            sku_sup = (payload.get("supplier_sku") or "").strip() or \
                f"{(prod or {}).get('sku', 'ITEM')}-{supplier_id[-4:].upper()}"
            try:
                item = await _barang_pemasok_sample(cur, supplier_id, product_id) or await supplier_item_service.create_item({
                    "supplier_id": supplier_id, "supplier_sku": sku_sup,
                    "product_id": product_id,
                    "supplier_uom": (payload.get("supplier_uom") or "").strip(),
                    "supplier_item_name": (payload.get("supplier_item_name") or "").strip(),
                    "supplier_color": (payload.get("supplier_color_name") or payload.get("supplier_color_code") or "").strip(),
                    "moq": parse_decimal(payload.get("moq")),
                    "lead_time_days": int(payload.get("lead_time_days") or 0),
                    "notes": f"Dari keputusan sample {cur.get('number')}",
                }, entity_id=entity_id, actor=name)
            except Exception as exc:  # noqa: BLE001 — duplikat kode supplier bukan alasan gagal putus
                item = {"skipped": str(exc)}
    decision = {
        "supplier_id": supplier_id, "supplier_name": snap["supplier_name"],
        "partner_kind": snap.get("partner_kind", "supplier"), "process_type": mk_process,
        "reason_code": reason_code,
        "reason_label": next((r["label"] for r in DECISION_REASONS if r["value"] == reason_code), ""),
        "note": payload.get("note") or "", "price": price,
        "decided_by": name, "decided_at": now_iso(),
        "contract_id": "", "contract_number": "",
        **({"contract_pending": syarat_kontrak} if syarat_kontrak else {}),   # lahir bersama barangnya (`_lahirkan_kontrak`)
        "supplier_item_id": (item or {}).get("id", ""),
        "supplier_sku": (payload.get("supplier_sku") or "").strip(),
        "supplier_item_name": (payload.get("supplier_item_name") or "").strip(),
        "supplier_uom": (payload.get("supplier_uom") or "").strip(),
        "supplier_color_name": (payload.get("supplier_color_name") or "").strip(),
        "supplier_color_code": (payload.get("supplier_color_code") or "").strip(),
        "round_id": acc[-1].get("id", ""), "round_no": acc[-1].get("round_no"),
        "score": acc[-1].get("score"),
        "required_tests": tests_gap,
        "required_tests_override": tests_override,
    }
    # UAT 24 Okt (P4.4) — warna BARU labdip yang di-ACC lahir di Pustaka Warna (atau tertaut ke Pantone yang sama).
    if "labdip" in types_of(cur) and cur.get("purpose") != "revalidation":
        from services import rnd_flow_service as _flow
        born = await _flow.color_from_labdip(cur, name)
        if born:
            cur["color_target"] = {k: v for k, v in born.items() if k != "linked_existing"}
            decision["color_library_id"], decision["color_library_code"] = born["color_id"], born["code"]
            decision["color_linked_existing"] = born["linked_existing"]
    # Warna versi supplier → disinkronkan ke pustaka warna (satu warna, banyak versi supplier).
    color_id = (cur.get("color_target") or {}).get("color_id") or ""
    if color_id and (decision["supplier_color_name"] or decision["supplier_color_code"]):
        variant = {"supplier_id": supplier_id, "supplier_name": snap["supplier_name"],
                   "supplier_color_name": decision["supplier_color_name"],
                   "supplier_color_code": decision["supplier_color_code"],
                   "sample_id": sample_id, "sample_number": cur.get("number", ""), "at": now_iso()}
        await db.color_library.update_one({"id": color_id}, {"$pull": {"supplier_variants": {"supplier_id": supplier_id}}})
        upd = {"$push": {"supplier_variants": variant}, "$set": {"updated_at": now_iso()}}
        col = await db.color_library.find_one({"id": color_id}, {"_id": 0, "factory_name": 1})
        if col is not None and not (col.get("factory_name") or "").strip():
            upd["$set"]["factory_name"] = decision["supplier_color_name"] or decision["supplier_color_code"]
        await db.color_library.update_one({"id": color_id}, upd)
        decision["color_synced"] = True
    # Sekaligus ACC spesifikasi → master produk lahir (bila diminta & spesifikasi masih terbuka).
    revalidation = cur.get("purpose") == "revalidation"
    if revalidation:
        decision["product_id"], decision["product_sku"] = product_id, cur.get("product_sku", "")
    if payload.get("approve_spec") and cur.get("spec_id") and not revalidation:
        spec_doc = await db.md_specs.find_one({"id": cur["spec_id"]}, {"_id": 0, "status": 1, "product_id": 1, "product_sku": 1})
        if spec_doc and spec_doc.get("status") in ("draft", "review"):
            try:
                res = await specs.approve_spec(cur["spec_id"], acc_isi, actor, acuan)
                decision["product_id"] = (res.get("product") or {}).get("id", "")
                decision["product_sku"] = (res.get("product") or {}).get("sku", "")
            except RndError as exc:
                decision["master_error"] = str(exc)
            except HTTPException as exc:   # berubah sejak diperiksa: pemenangnya tetap tersimpan, kontraknya menunggu barangnya
                d = exc.detail
                decision["master_error"] = d if isinstance(d, str) else str((d or {}).get("message") or d)
        elif spec_doc:
            decision["product_id"] = spec_doc.get("product_id", "")
            decision["product_sku"] = spec_doc.get("product_sku", "")
    # 23 Okt — pemenang diputus TANPA ACC spesifikasi (pemutus mis. MD ≠ penyetuju spesifikasi Manajer/Admin) →
    # spesifikasi diajukan otomatis ke antrean ACC Manajer (Pusat Persetujuan). Dulu tetap Draf: tak ada yang
    # diberi tahu dan SKU pesanan khusus tidak pernah lahir.
    if cur.get("spec_id") and not revalidation and not decision.get("product_id"):
        sd = await db.md_specs.find_one({"id": cur["spec_id"]}, {"_id": 0, "status": 1})
        if sd and sd.get("status") == "draft":
            try:
                await specs.submit_spec(cur["spec_id"], name)
                decision["spec_submitted"] = True
            except RndError as exc:  # noqa: PERF203 — pengajuan best-effort; keputusan pemenang tetap sah
                logger.warning("[decide_sample] spesifikasi %s gagal diajukan: %s", cur["spec_id"], exc)
    # Dua warna + supplier pemenang → tersalin ke master produk (dibaca MD, Pembelian, pemilih produk, katalog).
    if cur.get("spec_id") or revalidation:
        spec_now = await db.md_specs.find_one({"id": cur.get("spec_id") or ""}, {"_id": 0, "product_id": 1})
        pid = decision.get("product_id") or (spec_now or {}).get("product_id") or ""
        if pid and revalidation:
            await db.products.update_one({"id": pid, "rnd_test_history.sample_id": {"$ne": sample_id}}, {"$push": {"rnd_test_history": {"$each": [{
                "sample_id": sample_id, "sample_number": cur.get("number", ""), "types": types_of(cur),
                "supplier_name": snap["supplier_name"], "score": decision.get("score"), "decided_by": name,
                "decided_at": decision["decided_at"]}], "$slice": -50}}})
        if pid:
            await db[COLL].update_one({"id": sample_id}, {"$set": {"decision": decision}})
            await _bind_product(cur, decision, pid, name)
    if product_id and decision.get("contract_pending"):   # sample tanpa spesifikasi untuk barang yang sudah ada
        await _lahirkan_kontrak(cur, decision, product_id, name)
    # Penanda Warna Otomatis — warna baru dari pesanan khusus jadi milik pelanggan pemesan saat labdip disetujui.
    if cur.get("exclusive_customer_id") and color_id:
        from services import color_lock_service as _lock
        cname = cur.get("customer_name") or ((await db.customers.find_one({"id": cur["exclusive_customer_id"]}, {"_id": 0, "name": 1})) or {}).get("name", "")
        if await _lock.auto_mark_owner(color_id, cur["exclusive_customer_id"], cname, {
                "sample_id": sample_id, "sample_number": cur.get("number", ""),
                "special_order_number": cur.get("special_order_number", ""), "by": name}):
            decision["color_auto_owned"] = True
            decision["color_owner_name"] = cname
    fin = _saga.finish_set({"status": "decided", "decision": decision, "updated_at": now_iso()})
    fin["$unset"][REVAL_KEYS] = ""
    await pintu_status.tulis("md_samples", {"id": sample_id, **_saga.milik(kunci)}, {
        **fin,
        "$push": {"timeline": {"$each": [*rtests.timeline_of(tests_override), timeline_entry(
            "decided", f"Pemenang: {snap['supplier_name']}"
                       + (f" · kontrak {decision['contract_number']}"
                          if decision["contract_number"] else ""),
            name, decision["reason_label"])]}}})
    await _log_design(cur, actor, "proofing_decided" if _is_proofing_sample(cur) else "sample_decided",
                      f"{cur.get('number')} diputus — pemenang {snap['supplier_name']}"
                      + (f" · kontrak {decision['contract_number']}" if decision["contract_number"] else ""),
                      sample_status="decided", supplier_name=snap["supplier_name"])
    await segarkan_dokumen(cur)   # G6-A
    return await get_sample(sample_id)


# ─── PS-19 — pengambilan bahan sample = mutasi stok NYATA ────────────────────
async def issue_material(sample_id: str, payload: Dict[str, Any],
                         actor: str = "") -> Dict[str, Any]:
    """Ambil bahan dari roll untuk keperluan sample.

    Bukan koleksi stok kedua: roll berkurang, `inventory_movements` bertipe
    `sample_issue` (qty negatif) tercatat, balance dihitung ulang. Biaya sample
    terbawa dari `unit_cost` roll.
    """
    from services import roll_service
    cur = await _get(sample_id)
    if cur.get("status") not in OPEN_STATUSES:
        raise RndError(f"Permintaan berstatus '{cur.get('status')}' tidak bisa "
                       "mengambil bahan lagi.")
    # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum roll berkurang (HTTP 409; RndError = 400 di router).
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(cur.get("entity_id", ""), None, jenis="pengeluaran bahan sample")
    pol = await rnd_gate.policy(cur.get("entity_id", ""))
    if not bool(pol.get("sample_material_from_stock", True)):
        raise RndError("Pengambilan bahan sample dari stok sedang dimatikan di "
                       "Pusat Pengaturan → R&D & Desain.")
    qty = parse_decimal(payload.get("qty"))
    if qty <= 0:
        raise RndError("Jumlah bahan yang diambil harus lebih dari 0.")
    roll = await db.inventory_rolls.find_one({"id": payload.get("roll_id") or ""}, {"_id": 0})
    if not roll:
        raise RndError("Roll tidak ditemukan.")
    # GN-04 — bahan wajib milik badan usaha sample (CAS di bawah menjaga konkurensi, bukan otorisasi)
    if roll.get("owner_entity_id") != cur.get("entity_id"):
        raise RndError("Roll tidak ditemukan.")
    from services import roll_state as _rs
    if _rs.ditahan(roll) or roll.get("status") == "blocked":   # G3-C — syarat yang sama dengan semua pengambil
        raise RndError(f"Roll {roll.get('roll_no')} sedang ditahan. Ambil roll lain.")
    if roll.get("status") != "available":
        raise RndError(f"Roll {roll.get('roll_no')} berstatus '{roll.get('status')}' — "
                       "hanya roll tersedia (available) yang boleh dipakai sample.")
    from services import pemegang_roll   # PP-06 — sisihan toko, perbaikan, perpindahan; panjang yang dipesan sebagian diperiksa di bawah
    if sebab := await pemegang_roll.alasan([roll], abaikan=("makloon", "pesanan", "dokumen", "pindah")):
        raise RndError(sebab)
    have = float(roll.get("length_remaining") or 0)
    if have + EPS < qty:
        raise RndError(f"Sisa roll {roll.get('roll_no')} hanya {have:g} "
                       f"{roll.get('unit', 'meter')} — kurang dari {qty:g}.")
    # FIX-3b (CUT-1, B3a DUP-4) — panjang yang sudah dipesan SO (reservasi potong) tidak boleh dipakai sample R&D.
    from services.roll_service import free_length
    if free_length(roll) + EPS < qty:
        from services.makloon_roll_lock import hold_text, roll_locked_qty   # FIX-9 — kunci makloon menyebut MKO/PR
        held = f"dipegang dokumen lain ({hold_text(roll)})" if roll_locked_qty(roll) > 0 else "dipesan pesanan lain"
        raise RndError(f"Roll {roll.get('roll_no')}: {roll.get('length_reserved')} {roll.get('unit', 'meter')} sudah "
                       f"{held} — panjang bebas {free_length(roll):g} kurang dari {qty:g}.")
    from services import hak_roll   # G5-B — bagian yang sudah dijanjikan ke pesanan yang menunggu
    await hak_roll.tolak({roll["id"]: qty})
    # G1-I — PT mode adaptasi: bahan keluar tanpa jurnal, mutasinya bertanda (dibaca sebelum roll berubah)
    from services.adaptasi_service import penyesuaian_tanpa_jurnal
    tanpa = await penyesuaian_tanpa_jurnal(roll.get("owner_entity_id") or "")
    new_len = round(have - qty, 3)
    at = now_iso()
    # INV-ATOMIC-01 — CAS roll: prasyarat status + sisa panjang sama seperti saat dibaca;
    # kalah (dua pengambilan bersamaan) → ditolak, bukan sisa roll negatif.
    # FIX-10 (SSOT-1) — roll habis → `consumed` lewat roll_state (daftar-izin + jejak); sisa > 0 → status tetap.
    # GUDANG-1 — juga prasyarat harga: beban sample dijurnal dengan harga roll saat panjangnya berkurang.
    won, roll = await harga_roll.dengan_harga_terbaru(roll, lambda r: _rs.transition(
        r["id"], "consumed" if new_len <= EPS else r.get("status"), from_=r.get("status"),
        reason=f"bahan sample {cur.get('number') or sample_id}", actor=actor or "", action="sample_issue",
        ref={"type": "sample_request", "id": sample_id, "no": cur.get("number") or ""},
        extra_filter={"length_remaining": r.get("length_remaining"), **_rs.BEBAS, **harga_roll.syarat(r),
                      "length_reserved": r.get("length_reserved") if r.get("length_reserved")
                      else {"$in": [None, 0, 0.0]}},
        extra_set={"length_remaining": max(new_len, 0.0)}, rebuild=False, return_doc=True,
        projection={"_id": 0, "id": 1}))   # saldo dibangun ulang di bawah
    unit_cost = harga_roll.satuan(roll)
    cost = round(unit_cost * qty, 2)
    if not won:
        raise RndError(f"Roll {roll.get('roll_no')} berubah (dipakai proses lain) sebelum bahan "
                       "diambil — muat ulang lalu coba lagi.")
    mov = {
        "id": new_id("mov"), "product_id": roll.get("product_id"),
        "warehouse_id": roll.get("warehouse_id"),
        "owner_entity_id": roll.get("owner_entity_id"),
        "movement_type": "sample_issue", "quantity": -qty,
        "unit": roll.get("unit", "meter"), "lot": roll.get("lot", ""),
        "lot_id": roll.get("lot_id", ""), "roll_id": roll["id"],
        "source_document": cur.get("number") or sample_id,
        "reference_id": sample_id, "actor": actor,
        "note": payload.get("note") or "", "timestamp": at, **({"adaptasi": True} if tanpa else {}),
    }
    await db.inventory_movements.insert_one(dict(mov))
    await roll_service.rebuild_balance(roll.get("product_id"), roll.get("warehouse_id"),
                                       roll.get("owner_entity_id"))
    # FASE F — bahan keluar gudang untuk sample WAJIB berjurnal, kalau tidak nilai
    # persediaan turun di subledger sementara GL 1-1300 tetap (drift INV-GL-DRIFT).
    #   Dr 6-7000 Beban Sample & Pengembangan (R&D) / Cr 1-1300 Persediaan
    je_id, je_number = "", ""
    if cost > EPS and not tanpa:
        from services import gl_service
        try:
            je = await gl_service.post_sample_material_issue(
                movement_id=mov["id"], entity_id=roll.get("owner_entity_id") or "",
                amount=cost, label=f"{cur.get('number') or sample_id} · {roll.get('roll_no', '')}",
                note=payload.get("note") or "", date=at, created_by=actor or "system")
            if je:
                je_id, je_number = je.get("id", ""), je.get("number", "")
        except Exception as exc:  # noqa: BLE001
            # Jurnal gagal = masalah nyata (bukan kosmetik) → mutasi dibatalkan agar
            # tidak meninggalkan stok berkurang tanpa beban tercatat.
            # GN-05 — kompensasi HANYA kontribusi operasi ini ($inc), idempoten per movement:
            # pemakaian roll lain yang terjadi sesudahnya tidak tertimpa.
            undone = await db.inventory_movements.delete_one({"id": mov["id"]})
            if undone.deleted_count == 1:
                _back = [{"$set": {"length_remaining": {"$round": [{"$add": ["$length_remaining", qty]}, 3]},
                                   "updated_at": at}}]
                if new_len <= EPS and not await _rs.transition(
                        roll["id"], roll.get("status"), from_="consumed", action="sample_issue_undo",
                        reason="jurnal beban sample gagal — pengambilan bahan dibatalkan",
                        ref={"type": "sample_request", "id": sample_id}, pipeline=_back, rebuild=False):
                    await db.inventory_rolls.update_one({"id": roll["id"], "status": {"$ne": "consumed"}}, _back)
                elif new_len > EPS:
                    await db.inventory_rolls.update_one({"id": roll["id"]}, _back)
            await roll_service.rebuild_balance(roll.get("product_id"),
                                               roll.get("warehouse_id"),
                                               roll.get("owner_entity_id"))
            raise RndError("Pengambilan bahan dibatalkan: jurnal beban sample gagal "
                           f"dibuat ({exc}). Stok tidak diubah.") from exc
    # Nama produk dibaca dari master bila roll tidak menyimpannya — supaya baris
    # "bahan yang diambil" di layar menyebut NAMA BARANG, bukan id teknis.
    prod_name = (roll.get("product_name") or "").strip()
    if not prod_name and roll.get("product_id"):
        _p = await db.products.find_one({"id": roll["product_id"]},
                                        {"_id": 0, "name": 1, "sku": 1})
        prod_name = ((_p or {}).get("name") or (_p or {}).get("sku") or "").strip()
    entry = {
        "id": new_id("mi"), "roll_id": roll["id"], "roll_no": roll.get("roll_no", ""),
        "product_id": roll.get("product_id"), "product_name": prod_name,
        "warehouse_id": roll.get("warehouse_id"), "qty": qty,
        "unit": roll.get("unit", "meter"), "unit_cost": unit_cost, "cost": cost,
        "movement_id": mov["id"], "note": payload.get("note") or "",
        "journal_id": je_id, "journal_number": je_number, **({"tanpa_jurnal": True} if tanpa else {}),
        "issued_by": actor, "issued_at": at,
    }
    await db[COLL].update_one({"id": sample_id}, {
        "$push": {"material_issues": entry, "timeline": timeline_entry(
            "material_issued",
            f"Ambil {qty:g} {entry['unit']} dari roll {entry['roll_no']} "
            f"(stok gudang berkurang)", actor, payload.get("note") or "")},
        "$set": {"updated_at": at}})
    await _recalc(sample_id)
    return {"sample": await get_sample(sample_id), "movement": safe_doc(mov),
            "issue": safe_doc(entry)}


# ─── Laporan ──────────────────────────────────────────────────────
async def stats(query: Dict[str, Any]) -> Dict[str, Any]:
    rows = await db[COLL].find(dict(query or {}),
                               {"_id": 0, "status": 1, "sample_types": 1,
                                "sample_type": 1, "cost_total": 1, "rounds": 1,
                                "so_id": 1, "finished_at": 1, "delivered_at": 1, "purpose": 1, "decision.result": 1}
                               ).to_list(5000)
    out: Dict[str, Any] = {s: 0 for s in SAMPLE_STATUSES}
    out.update({"total": len(rows), "cost_total": 0.0, "overdue_rounds": 0, "revalidation_decided": 0,
                "by_type": {}, "open_rounds": 0,
                # FASE S — angka yang dipakai kartu ringkasan layar. Dihitung di
                # SERVER karena daftar bisa dipaginasi: lencana yang dihitung dari
                # isi halaman diam-diam menyusut mengikuti halaman (pelajaran P2).
                "linked_so": 0, "finished": 0, "delivered": 0, "awaiting_delivery": 0})
    for r in rows:
        if r.get("status") == "decided" and r.get("purpose") == "revalidation" and (r.get("decision") or {}).get("result"):
            out["revalidation_decided"] += 1   # L03 LN-034 — hasil uji ulang bukan "pemenang dipilih"
        else:
            out[r.get("status", "draft")] = out.get(r.get("status", "draft"), 0) + 1
        out["cost_total"] = round(out["cost_total"] + float(r.get("cost_total") or 0), 2)
        for t in (types_of(r) or ["(tanpa jenis)"]):
            out["by_type"][t] = out["by_type"].get(t, 0) + 1
        if (r.get("so_id") or "").strip():
            out["linked_so"] += 1
        if r.get("finished_at"):
            out["finished"] += 1
            if not r.get("delivered_at"):
                out["awaiting_delivery"] += 1
        if r.get("delivered_at"):
            out["delivered"] += 1
        for rd in (r.get("rounds") or []):
            if rd.get("status") == "open":
                out["open_rounds"] += 1
                if _is_overdue(rd.get("due_date", "")):
                    out["overdue_rounds"] += 1
            elif rd.get("overdue"):
                out["overdue_rounds"] += 1
    return out


async def performer_report(query: Dict[str, Any]) -> List[Dict[str, Any]]:
    """PS-18 (dasar) — kinerja per pelaksana: jumlah ACC, rata-rata hari, skor rata-rata."""
    from datetime import datetime
    rows = await db[COLL].find(dict(query or {}), {"_id": 0, "rounds": 1}).to_list(5000)
    agg: Dict[str, Dict[str, Any]] = {}
    for s in rows:
        for rd in (s.get("rounds") or []):
            who = (rd.get("performed_by") or "").strip()
            if not who:
                continue
            a = agg.setdefault(who, {"performer": who, "rounds": 0, "acc": 0, "revisi": 0,
                                     "tolak": 0, "overdue": 0, "score_sum": 0.0,
                                     "score_n": 0, "days_sum": 0.0, "days_n": 0})
            a["rounds"] += 1
            res = rd.get("result") or ""
            if res in ("acc", "revisi", "tolak"):
                a[res] += 1
            if rd.get("overdue"):
                a["overdue"] += 1
            if rd.get("score") is not None:
                a["score_sum"] += float(rd["score"])
                a["score_n"] += 1
            try:
                t0 = datetime.fromisoformat(str(rd.get("sent_at")).replace("Z", "+00:00"))
                t1 = datetime.fromisoformat(str(rd.get("received_at")).replace("Z", "+00:00"))
                a["days_sum"] += max((t1 - t0).total_seconds() / 86400.0, 0.0)
                a["days_n"] += 1
            except Exception as exc:  # noqa: BLE001 — round belum disetor
                logger.warning("[performer_report] efek samping gagal diabaikan: %s", exc)  # KN-C10
    out = []
    for a in agg.values():
        out.append({
            "performer": a["performer"], "rounds": a["rounds"], "acc": a["acc"],
            "revisi": a["revisi"], "tolak": a["tolak"], "overdue": a["overdue"],
            "avg_score": round(a["score_sum"] / a["score_n"], 1) if a["score_n"] else None,
            "avg_days": round(a["days_sum"] / a["days_n"], 1) if a["days_n"] else None,
        })
    out.sort(key=lambda r: (-r["acc"], r["performer"]))
    return out
