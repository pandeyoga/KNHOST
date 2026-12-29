"""FASE I — **INSPEKSI & QC SEBAGAI DOKUMEN** (`<ENT>/INS-#####`).

## Lubang nyata yang ditutup
Angka cacat & grade sudah dihitung `qc_inspection_service` (4-point) dan tersimpan di
roll. Yang TIDAK pernah ada: **SPK-nya**. Praktik pemilik memakai lembar kertas
"Inspect PO", "Inspect Retur (per PT)", "Inspect retur & replacement" — berisi petugas,
tanggal, milestone, hasil **warna** & **handfeel** dibanding sample yang di-ACC, lalu
keputusan. Tanpa dokumennya, tiga pertanyaan pemilik tak terjawab: siapa memeriksa,
kapan, dan atas dasar apa barang diterima/ditolak.

## Aturan yang dijaga di sini (BUKAN di layar) — §3.4 rencana MD-ERP
1. **Bukan pintu ke-3 untuk grade.** Poin cacat & grade tetap dihitung
   `qc_inspection_service.inspect_roll()`, dan grade tetap hanya berubah lewat
   `grade_service.set_roll_grade(source="qc_inspection")`. `lines[]` di dokumen ini
   adalah **RINGKASAN + keputusan**; `points_snapshot`/`grade_after` disalin dari hasil
   pemanggilan itu, tidak dihitung ulang. Kalau ia menghitung sendiri, dua angka akan
   berbeda dan tak ada cara memilih mana yang benar.
2. **Warna & handfeel disimpan DI ROLL** (`inventory_rolls.inspection`), karena
   pertanyaannya ("roll ini warnanya beda dari sample — boleh masuk gudang?")
   ditanyakan di roll, dan di sanalah pagar putaway membacanya.
3. **Melengkapi, bukan menggantikan** tugas `qc_pending`: dokumen `po_receipt` LAHIR
   OTOMATIS saat tugas penerimaan masuk antrean QC (`ensure_for_qc_task`), idempotent.
4. **Retur**: SSOT hasil per barang tetap `sales_returns.items[].inspection`
   (`return_service`). Dokumen `inspections(kind=return_customer)` adalah SPK +
   milestone + ringkasan — lines-nya menunjuk barang retur, tidak menyalin hasilnya.
5. **Keputusan `tolak` WAJIB ber-alasan** dan alasannya tersimpan di DOKUMEN (bukan
   hanya di audit log, yang tidak pernah dibaca orang yang sedang bertanya).

## Kebijakan selisih (keputusan pemilik #5)
`qc.color_mismatch_action` bawaan **tahan** · `qc.handfeel_mismatch_action` bawaan
**peringatkan** (`abaikan|peringatkan|tahan`). Roll yang DITAHAN tidak boleh putaway
sampai **manajer** melepasnya ber-alasan (`release_hold`).
"""
from __future__ import annotations
import logging

from typing import Any, Dict, Iterable, List, Optional, Tuple

from core_utils import new_id, next_doc_number, now_iso, safe_doc, timeline_entry
from pagination import search_pattern
from services.book_date import tanggal_buku
from db import db
from services import hak_roll, pintu_status
from services import line_scope
from services.roll_hold_service import QC4_HOLD_PREFIX, RANDOM_CHECK_HOLD_PREFIX
from services.uom_service import lebar_cm
from services import inspection_state as _ist   # FIX-10 — tabel transisi SPK (CAS + riwayat status)
logger = logging.getLogger(__name__)


COLL = "inspections"

# ─── Jenis dokumen (pembeda `kind`, satu koleksi) ────────────────────────────
KIND_PO_RECEIPT = "po_receipt"
KIND_MAKLOON_OUTPUT = "makloon_output"
KIND_RETURN_CUSTOMER = "return_customer"
KIND_RETURN_SUPPLIER = "return_supplier"
KIND_REPLACEMENT = "replacement"
# P05 IMP-16 — random check QC atas roll yang sudah di stok (roll ditahan selama dicek).
KIND_RANDOM_CHECK = "random_check"
# L05 LN-050-T01 — QC atas permintaan checkout SO (seluruh / sampling) atas roll alokasi TERBARU.
KIND_SALES_ORDER = "sales_order"
# Trial 22 Okt 2026 (E9, keputusan pemilik) — SPK QC 4-point BERDIRI SENDIRI (dulu bagian dari SPK penerimaan): bisa
# dibuat kapan saja (dari kedatangan, dari SPK MD Quality, atau roll stok); baris DITOLAK menahan roll.
KIND_QC_4POINT = "qc_4point"
#: Jenis yang hasil warna & handfeel-nya milik MD Quality (DEC-06, pemilik 2026-10-12).
MD_QUALITY_KINDS: Tuple[str, ...] = ("po_receipt", "makloon_output")
#: SPK yang memutus KARANTINA tugas penerimaannya (ber-`task_id`): penerimaan PO & hasil akhir makloon.
RECEIPT_QC_KINDS: Tuple[str, ...] = ("po_receipt", "makloon_output")

KIND_LABEL: Dict[str, str] = {
    KIND_PO_RECEIPT: "Inspeksi Penerimaan PO",
    KIND_MAKLOON_OUTPUT: "Inspeksi Hasil Makloon",
    KIND_RETURN_CUSTOMER: "Inspeksi Retur Pelanggan",
    KIND_RETURN_SUPPLIER: "Inspeksi Retur ke Supplier",
    KIND_REPLACEMENT: "Inspeksi Barang Pengganti",
    KIND_RANDOM_CHECK: "Cek Acak Stok",
    KIND_SALES_ORDER: "QC yang diminta sales",
    KIND_QC_4POINT: "SPK QC 4-point",
}

# ─── Mesin keadaan (sengaja pendek) ──────────────────────────────────────────
STATUS_DRAFT = "draft"
STATUS_ASSIGNED = "assigned"
STATUS_IN_PROGRESS = "in_progress"
STATUS_DONE = "done"
STATUS_CLOSED = "closed"

STATUS_LABEL: Dict[str, str] = {
    STATUS_DRAFT: "Draf (belum ditugaskan)",
    STATUS_ASSIGNED: "Ditugaskan",
    STATUS_IN_PROGRESS: "Sedang diperiksa",
    STATUS_DONE: "Selesai (sudah diputuskan)",
    STATUS_CLOSED: "Ditutup",
}
BOARD_ORDER: Tuple[str, ...] = (STATUS_DRAFT, STATUS_ASSIGNED, STATUS_IN_PROGRESS,
                               STATUS_DONE, STATUS_CLOSED)
OPEN_STATUSES: Tuple[str, ...] = (STATUS_DRAFT, STATUS_ASSIGNED, STATUS_IN_PROGRESS)

DECISIONS: Dict[str, str] = {
    "terima": "Diterima seluruhnya",
    "terima_sebagian": "Diterima sebagian",
    "turun_grade": "Diterima dengan turun grade",
    "tolak": "Ditolak",
}
COLOR_RESULTS: Dict[str, str] = {
    "sesuai": "Sesuai sample",
    "beda_shade": "Beda shade (warna menyimpang)",
    "tolak": "Warna tidak bisa diterima",
}
HANDFEEL_RESULTS: Dict[str, str] = {
    "sesuai": "Sesuai sample",
    "beda": "Beda rasa/konstruksi",
    "tolak": "Handfeel tidak bisa diterima",
}
MISMATCH_ACTIONS: Dict[str, str] = {
    "abaikan": "Diabaikan",
    "peringatkan": "Diberi peringatan",
    "tahan": "Barang DITAHAN sampai ada keputusan",
}
#: Panjang MINIMUM alasan wajib (tolak · buka kembali · lepas tahanan).
#:
#: Angkanya bukan selera: rencana §I.E menuntut "alasan wajib (minimal satu kalimat)",
#: dan ambang lama (5 huruf) meloloskan "jelek" — kata yang secara teknis mengisi kolom
#: tetapi tidak menjawab apa pun bagi supplier yang menerima klaimnya, maupun bagi
#: manajer yang setahun kemudian bertanya "kenapa barang ini dulu ditolak?". Alasan
#: yang tidak bisa dipakai orang lain sama saja dengan kolom kosong yang terisi.
#: KF-T7 (#66) — panjangnya (dulu konstanta 15) kini pengaturan `qc.hold_reason_min_chars` (grup), dibaca
#: `min_reason_len` dan dikirim ke layar lewat `meta()["policy"]["min_reason_length"]`.


async def min_reason_len() -> int:
    """Panjang minimum alasan keputusan inspeksi (tolak barang, buka ulang, lepas/tolak tahanan)."""
    from services.nilai_pengaturan import nilai
    return int(await nilai("qc.hold_reason_min_chars"))

#: Yang boleh melepas tahanan (keputusan pemilik #5: **manajer**) = izin `inspection.release` (PR-T2; bawaan admin &
#: manajer) — atau `md_quality.decide` untuk jenis penerimaan PO/hasil makloon.


class InspectionError(ValueError):
    """Kesalahan ber-kalimat siap tampil (Bahasa Indonesia)."""


class BarisBerubah(InspectionError):
    """G3-C — baris ini sudah punya hasil yang belum dilihat pengirim. `tercatat` = hasil itu, untuk dibandingkan."""

    def __init__(self, kalimat: str, hasil: Dict[str, Any]):
        super().__init__(kalimat)
        self.tercatat = hasil


# ═════════════════════════════════════════════════════════════════════════════
#  Util
# ═════════════════════════════════════════════════════════════════════════════
def _today() -> str:
    # Cek UI UAT v3 (S8) — Tanggal SPK = hari kerja WIB (dulu potongan ISO UTC: SPK 22 Okt dini hari tertulis 21 Okt).
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Jakarta")).date().isoformat()


#: B1 (keputusan pemilik 26 Okt 2026) — SPK ditutup "Diterima seluruhnya" padahal masih ada roll ditahan/gagal QC.
ACCEPT_ALL_HOLD_ACTIONS: Dict[str, str] = {
    "peringatkan": "Beri peringatan, SPK tetap bisa ditutup (roll tetap ditahan)",
    "blokir": "Blokir — pilih 'Diterima sebagian'/'Ditolak' atau putus tahanan dulu",
}


async def accept_all_hold_action(entity_id: str) -> str:
    """B1 — kebijakan `qc.accept_all_with_hold_action` (bawaan: peringatkan)."""
    from services.config_resolver import value_of
    v = str(await value_of("qc.accept_all_with_hold_action", {"entity_id": entity_id or ""}) or "peringatkan").lower()
    return v if v in ACCEPT_ALL_HOLD_ACTIONS else "peringatkan"


async def held_rolls(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """B1 — roll SPK yang MASIH/AKAN ditahan bila SPK ditutup "Diterima seluruhnya":
    baris bertanda tahan (`hold`), baris QC 4-point/random check yang ditolak (ditahan saat SPK ditutup), dan roll
    yang di gudang berstatus ditahan/diblokir atau menunggu tahanan QC 4-point saat lepas karantina
    (`qc_hold_pending`, kasus G3-17: KSC/INS-00072 · RL-00005). Baris `tolak` SPK penerimaan tidak dihitung — server
    sudah menolak "Diterima seluruhnya" untuk itu."""
    lines = [ln for ln in doc.get("lines") or [] if isinstance(ln, dict)]
    rids = [ln["roll_id"] for ln in lines if ln.get("roll_id")]
    rolls = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": rids}}, {"_id": 0, "id": 1, "status": 1, "hold": 1, "qc_hold_pending": 1})} if rids else {}
    fails_hold = doc.get("kind") in (KIND_QC_4POINT, KIND_RANDOM_CHECK)
    out: List[Dict[str, Any]] = []
    for ln in lines:
        roll = rolls.get(ln.get("roll_id") or "") or {}
        reason = ""
        if ln.get("hold"):
            reason = ln.get("hold_reason") or "baris ditahan"
        elif fails_hold and str(ln.get("decision") or "") == "tolak":
            reason = "baris ditolak — roll ditahan saat SPK ditutup"
        elif (roll.get("hold") or {}).get("held") or roll.get("status") == "blocked":
            reason = (roll.get("hold") or {}).get("reason") or "roll diblokir di gudang"
        elif roll.get("qc_hold_pending"):
            reason = (roll.get("qc_hold_pending") or {}).get("reason") or QC4_HOLD_PREFIX
        if reason:
            out.append({"line_id": ln.get("id", ""), "roll_id": ln.get("roll_id", ""),
                        "roll_no": ln.get("roll_no") or ln.get("sku") or "", "reason": reason})
    return out


async def _policy(entity_id: str) -> Dict[str, str]:
    """Kebijakan selisih warna & handfeel yang BERLAKU (config, bukan `if` di kode)."""
    from services.config_resolver import value_of
    ctx = {"entity_id": entity_id or ""}
    color = str(await value_of("qc.color_mismatch_action", ctx) or "tahan").lower()
    hand = str(await value_of("qc.handfeel_mismatch_action", ctx) or "peringatkan").lower()
    if color not in MISMATCH_ACTIONS:
        color = "tahan"
    if hand not in MISMATCH_ACTIONS:
        hand = "peringatkan"
    return {"color": color, "handfeel": hand}


def required_checks(total: int, pct: int, minimum: int) -> int:
    """UAT 24 Okt (P11.2/P11.3) — jumlah roll minimal yang wajib dicek dari `total` (persen dibulatkan ke atas, tidak
    kurang dari `minimum`, tidak lebih dari `total`, minimal 1). pct ≥ 100 → semua."""
    import math
    if total <= 0:
        return 0
    if pct >= 100:
        return total
    need = max(math.ceil(total * max(pct, 0) / 100.0), int(minimum or 1), 1)
    return min(need, total)


async def sampling_rule(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Rencana sampling yang BERLAKU untuk satu SPK: MD Quality (`md_only`) atau QC 4-point. Lainnya: semua roll."""
    from services.config_resolver import value_of
    ctx = {"entity_id": doc.get("entity_id") or ""}
    lines = [ln for ln in doc.get("lines") or [] if ln.get("roll_id")]
    total = len(lines)
    if doc.get("md_only"):
        pct = int(await value_of("qc.md_sampling_pct", ctx) or 0)
        mn = int(await value_of("qc.md_sampling_min", ctx) or 1)
        checked = sum(1 for ln in lines if ln.get("md_quality_at"))
        part = "md_quality"
    elif doc.get("kind") == KIND_QC_4POINT:
        raw = await value_of("qc.sampling_pct", ctx)
        pct = 100 if raw in (None, "") else int(raw)
        mn = int(await value_of("qc.sampling_min", ctx) or 1)
        checked = sum(1 for ln in lines if ln.get("qc_at"))
        part = "qc"
    else:
        return {"part": "", "total": total, "required": total, "required_rolls": total, "checked": 0, "pct": 100, "min": total}
    wajib = required_checks(total, pct, mn)
    # `required_rolls` untuk layar: di tempat lain `required` berarti uang muka, jadi ditutup bagi petugas yang tidak melihat harga.
    return {"part": part, "total": total, "required": wajib, "required_rolls": wajib, "checked": checked, "pct": pct, "min": mn}


async def get_one(ins_id: str) -> Optional[Dict[str, Any]]:
    doc = await db[COLL].find_one({"id": ins_id}, {"_id": 0})
    for ln in (doc or {}).get("lines") or []:   # SPK lama menyalin lebar master apa adanya (meter)
        if ln.get("width_standard"):
            ln["width_standard"] = lebar_cm(ln["width_standard"])
    return safe_doc(doc) if doc else None


async def _load(ins_id: str) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": ins_id}, {"_id": 0})
    if not doc:
        raise InspectionError("Dokumen inspeksi tidak ditemukan.")
    return doc


def _line_of(doc: Dict[str, Any], line_id: str) -> Dict[str, Any]:
    for ln in (doc.get("lines") or []):
        if ln.get("id") == line_id:
            return ln
    raise InspectionError("Baris inspeksi tidak ditemukan di dokumen ini.")


def _assert_status(doc: Dict[str, Any], allowed: Tuple[str, ...], what: str) -> None:
    if str(doc.get("status") or "") not in allowed:
        raise InspectionError(
            f"Inspeksi berstatus \u201c{STATUS_LABEL.get(doc.get('status'), doc.get('status'))}\u201d "
            f"tidak bisa {what}.")


def stdrt_points(points: Any, length_yard: Any, width_cm: Any) -> Optional[float]:
    """Trial 22 Okt (F5) — STDRT kertas inspect = poin per 100 yard persegi = poin × 3600 ÷ (yard diinspeksi × lebar
    inci). None bila panjang/lebar belum ada (lebar disimpan cm → inci = cm ÷ 2,54)."""
    try:
        p, ln, w = float(points or 0), float(length_yard or 0), float(width_cm or 0) / 2.54
    except (TypeError, ValueError):
        return None
    if ln <= 0 or w <= 0:
        return None
    return round(p * 3600.0 / (ln * w), 2)


def summarize(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Ringkasan dokumen — DIHITUNG dari `lines[]`, tidak pernah dikirim klien.

    Dua satuan (FASE U) memakai bentuk KANONIK repo ini: `qty_rolls` + `quantity` +
    `unit` **datar** di setiap baris — bukan objek `qty{}` tersendiri. Alasannya bukan
    selera: `dual_qty_service.stamp()`, `core_utils.qty_dual()`, `<QtyDual/>`,
    `qtyDualCsv`, mesin PDF, dan penjaga `INV-QTY-01` semuanya membaca nama field itu.
    Bentuk ketiga untuk fakta yang sama = tepat kelas bug yang FASE U tutup.

    `rolls` dijumlahkan dari `qty_rolls` (None = "belum diisi", jadi tidak ikut dan
    tidak dipalsukan menjadi 0). `measure` dijumlahkan HANYA bila satuan seluruh baris
    sama — mencampur meter dengan kilogram menghasilkan angka yang terlihat benar dan
    menyesatkan.
    """
    lines = doc.get("lines") or []
    units = {str(ln.get("unit") or "") for ln in lines}
    units.discard("")
    measure = None
    if len(units) == 1:
        measure = round(sum(float(ln.get("quantity") or 0) for ln in lines), 2)
    roll_vals = [ln.get("qty_rolls") for ln in lines
                 if ln.get("qty_rolls") not in (None, "")]
    grades: Dict[str, int] = {}
    for ln in lines:
        g = str(ln.get("grade_after") or "").strip()
        if g:
            grades[g] = grades.get(g, 0) + 1
    return {
        "lines": len(lines),
        "rolls": (int(sum(float(v) for v in roll_vals)) if roll_vals else None),
        "measure": measure,
        "unit": (list(units)[0] if len(units) == 1 else ""),
        "points_total": round(sum(float(ln.get("points_snapshot") or 0)
                                  for ln in lines), 2),
        "grade_after_counts": grades,
        "inspected": sum(1 for ln in lines if ln.get("inspected_at")),
        # UAT 24 Okt (P11) — `inspected` mencampur MD & QC; dua hitungan terpisah untuk indikator sampling.
        "md_checked": sum(1 for ln in lines if ln.get("md_quality_at")),
        "qc_checked": sum(1 for ln in lines if ln.get("qc_at")),
        "color_mismatch": sum(1 for ln in lines
                              if str(ln.get("color_result") or "") not in ("", "sesuai")),
        "handfeel_mismatch": sum(1 for ln in lines
                                 if str(ln.get("handfeel_result") or "") not in ("", "sesuai")),
        "hold": sum(1 for ln in lines if ln.get("hold")),
        "rejected": sum(1 for ln in lines if str(ln.get("decision") or "") == "tolak"),
    }


async def _save(doc: Dict[str, Any], event: str, label: str, actor: Dict[str, Any],
                note: str = "", **fields: Any) -> Dict[str, Any]:
    """Satu pintu simpan: ringkasan selalu ikut dihitung, riwayat selalu bertambah.
    FIX-10 — tulisan CAS lewat tabel `inspection_state` (status asal ∈ daftar-izin aksi peristiwa ini; dulu `{id}`
    saja sesudah cek di Python) + `status_history` saat status berganti. Kalah balapan → InspectionError."""
    action = _ist.EVENT_ACTION.get(event, "edit")
    frm = str(doc.get("status") or "")
    to = str(fields.get("status") or frm)
    try:
        _ist.check(action, frm, to)
    except ValueError as exc:
        raise InspectionError(f"Inspeksi berstatus \u201c{STATUS_LABEL.get(frm, frm)}\u201d tidak bisa diubah "
                              f"ke \u201c{STATUS_LABEL.get(to, to)}\u201d.") from exc
    merged = {**doc, **fields}
    fields["summary"] = summarize(merged)
    fields["updated_at"] = now_iso()
    push: Dict[str, Any] = {"history": timeline_entry(event, label, actor.get("name", ""), note)}
    if to != frm:
        push["status_history"] = _ist.history_entry(to, actor.get("name", ""), note, action, frm)
    res = await pintu_status.tulis(COLL, _ist.cas_filter(doc["id"], action), {"$set": fields, "$push": push},
                                   aktor=actor, catatan=note)
    if not res.matched_count:
        raise InspectionError("Inspeksi ini baru saja ditutup/diubah orang lain. Muat ulang layar.")
    return await _ringkas(doc["id"])


async def _set_baris(ins_id: str, action: str, line_id: str, isi: Dict[str, Any], riwayat: Optional[Dict[str, Any]] = None) -> int:
    """Tulis kolom SATU baris SPK (`lines.$[l]`), tidak pernah seluruh `lines`: hasil baris lain yang masuk bersamaan tetap ada."""
    res = await db[COLL].update_one(
        _ist.cas_filter(ins_id, action),
        {"$set": {**{f"lines.$[l].{k}": v for k, v in isi.items()}, "updated_at": now_iso()}, **({"$push": {"history": riwayat}} if riwayat else {})},
        array_filters=[{"l.id": line_id}])
    return res.matched_count


async def _ringkas(ins_id: str) -> Dict[str, Any]:
    """Hitung ulang ringkasan dari isi SPK yang terbaru → SPK sesudahnya. Ditulis hanya bila SPK-nya belum berubah lagi sejak
    dibaca, supaya hitungan lama tidak menimpa hitungan orang lain."""
    for _ in range(10):
        doc = await db[COLL].find_one({"id": ins_id}, {"_id": 0})
        ringkas = summarize(doc)
        if ringkas == doc.get("summary") or (await db[COLL].update_one(
                {"id": ins_id, "updated_at": doc.get("updated_at")}, {"$set": {"summary": ringkas}})).matched_count:
            break
    return safe_doc({**doc, "summary": ringkas})


# ═════════════════════════════════════════════════════════════════════════════
#  Baris dokumen — dibangun dari kenyataan (roll / barang retur), bukan diketik
# ═════════════════════════════════════════════════════════════════════════════
async def _lines_from_rolls(rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    pids = list({r.get("product_id") for r in rolls if r.get("product_id")})
    prods = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": pids}},
        {"_id": 0, "id": 1, "sku": 1, "name": 1, "gramasi": 1, "lebar": 1,
         "color_id": 1, "color_code": 1, "line_code": 1}).to_list(2000)}
    out: List[Dict[str, Any]] = []
    for r in sorted(rolls, key=lambda x: str(x.get("roll_no") or "")):
        p = prods.get(r.get("product_id"), {})
        insp = r.get("inspection") or {}
        out.append({
            "id": new_id("insl"),
            "roll_id": r.get("id", ""), "roll_no": r.get("roll_no", ""),
            "lot": r.get("lot", ""), "dye_lot": r.get("dye_lot", ""),
            "product_id": r.get("product_id", ""), "sku": p.get("sku", ""),
            "article": p.get("name", ""),
            "color_id": p.get("color_id", ""), "color_code": p.get("color_code", ""),
            "gsm_standard": p.get("gramasi"), "width_standard": lebar_cm(p.get("lebar")),
            # FASE U — dua satuan dalam bentuk KANONIK & datar: satu baris = satu roll
            # fisik (`qty_rolls`) + ukurannya (`quantity` + `unit`). Nama field ini
            # dibaca `<QtyDual/>`, `qtyDualCsv`, mesin PDF, dan INV-QTY-01.
            "qty_rolls": 1,
            "quantity": float(r.get("length_remaining") or r.get("length_initial") or 0),
            "unit": r.get("unit", "meter"),
            "points_snapshot": insp.get("points"),
            "grade_before": r.get("grade", ""), "grade_after": "",
            "gsm_actual": insp.get("gsm_actual"), "width_actual": insp.get("width_actual"),
            "color_result": "", "handfeel_result": "", "handfeel_score": None,
            "delta_e": None, "decision": "", "remark": "",
            "hold": False, "hold_reason": "",
            "inspected_by": "", "inspected_at": "",
        })
    return out


async def _lines_from_return_rolls(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    """23 Okt (permintaan pemilik) — SPK retur PELANGGAN: SATU BARIS PER ROLL klaim, diperiksa dengan form 4-point
    yang sama dengan QC penerimaan. Baris retur tanpa roll (data lama) tetap satu baris per barang.
    Hasil per roll ditulis ke retur saat SPK ditutup (`return_service.complete_inspection_from_spk`)."""
    rids = [r for it in ret.get("items") or [] for r in (it.get("roll_ids") or [])]
    rolls = {r["id"]: r for r in await db.inventory_rolls.find(
        {"id": {"$in": rids}}, {"_id": 0, "id": 1, "roll_no": 1, "lot": 1, "dye_lot": 1, "grade": 1}).to_list(len(rids) + 1)}
    pids = list({it.get("product_id") for it in ret.get("items") or [] if it.get("product_id")})
    prods = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "gramasi": 1, "lebar": 1,
                                "color_id": 1, "color_code": 1}).to_list(len(pids) + 1)}
    out: List[Dict[str, Any]] = []
    for idx, it in enumerate(ret.get("items") or []):
        if not it.get("roll_ids"):
            for ln in _lines_from_return_items({"items": [it]}):
                ln["return_item_index"] = idx
                out.append(ln)
            continue
        p = prods.get(it.get("product_id"), {})
        det = it.get("roll_details") or {}
        for rid in it["roll_ids"]:
            r = rolls.get(rid, {})
            d = det.get(rid) or {}
            out.append({
                "id": new_id("insl"), "roll_id": rid, "roll_no": r.get("roll_no", "") or rid,
                "return_item_index": idx, "lot": r.get("lot", ""), "dye_lot": r.get("dye_lot", ""),
                "product_id": it.get("product_id", ""), "sku": p.get("sku", "") or it.get("sku", ""),
                "article": p.get("name", "") or it.get("product_name", ""),
                "color_id": p.get("color_id", ""), "color_code": p.get("color_code", ""),
                "gsm_standard": p.get("gramasi"), "width_standard": lebar_cm(p.get("lebar")),
                "qty_rolls": 1, "quantity": float((it.get("roll_qtys") or {}).get(rid) or 0),
                "unit": it.get("unit", "meter"),
                # Klaim pelanggan atas roll ini — konteks bagi petugas QC (bukan hasil QC).
                "claim": {k: d.get(k) for k in ("reason", "condition", "hangtag_missing", "cut_by_customer") if k in d},
                "points_snapshot": None, "grade_before": r.get("grade", ""), "grade_after": "",
                "gsm_actual": None, "width_actual": None,
                "color_result": "", "handfeel_result": "", "handfeel_score": None,
                "delta_e": None, "decision": "", "remark": "", "hold": False, "hold_reason": "",
                "inspected_by": "", "inspected_at": "",
            })
    return out


def _lines_from_return_items(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris untuk retur — MENUNJUK barang retur, tidak menyalin hasil inspeksinya.

    SSOT hasil per barang tetap `sales_returns.items[].inspection` (`return_service`).
    Yang hidup di sini hanya pekerjaan pemeriksaannya (siapa, kapan, keputusan).
    """
    out: List[Dict[str, Any]] = []
    for idx, it in enumerate(ret.get("items") or []):
        out.append({
            "id": new_id("insl"),
            "roll_id": "", "roll_no": "",
            "return_item_index": idx,
            "lot": it.get("lot", ""), "dye_lot": it.get("dye_lot", ""),
            "product_id": it.get("product_id", ""), "sku": it.get("sku", ""),
            "article": it.get("product_name", "") or it.get("name", ""),
            "color_id": "", "color_code": "",
            "gsm_standard": None, "width_standard": None,
            # FASE U — bentuk kanonik & datar. `qty_rolls` boleh None: retur LAMA
            # memang tidak menyebut jumlah gulungan, dan "—" lebih jujur dari "0 roll".
            "qty_rolls": (None if it.get("qty_rolls") in (None, "")
                          else int(it.get("qty_rolls"))),
            # 23 Okt — retur jual menyimpan `quantity_returned`; dulu hanya `quantity` dibaca → baris SPK retur 0.
            "quantity": float(it.get("quantity") or it.get("quantity_returned") or 0),
            "unit": it.get("unit", "meter"),
            "points_snapshot": None,
            "grade_before": (it.get("inspection") or {}).get("grade", ""),
            "grade_after": "",
            "gsm_actual": None, "width_actual": None,
            "color_result": "", "handfeel_result": "", "handfeel_score": None,
            "delta_e": None, "decision": "", "remark": "",
            "hold": False, "hold_reason": "",
            "inspected_by": "", "inspected_at": "",
        })
    return out


# ═════════════════════════════════════════════════════════════════════════════
#  Order makloon — SATU definisi untuk "nomor · mitra · barang hasilnya"
# ═════════════════════════════════════════════════════════════════════════════
# Ketiga fakta ini dibaca DUA permukaan: pemilih dokumen di pop-up "Buat SPK"
# (`GET /api/inspections/meta/ref-docs`) dan pembuat dokumennya (`create`). Ditulis
# SEKALI di sini supaya label yang dilihat kepala gudang sama dengan isi dokumen yang
# lahir — kalau dua tempat menghitungnya masing-masing, pemilih bisa berkata
# "MKO-00003 · CV Celup Warna Abadi" sementara SPK-nya lahir tanpa nama mitra.
#
# TERUKUR 2026-08-23 (kenapa helper ini ada, bukan selera gaya): versi pertama
# `create()` membaca `mko["number"]`, `mko["makloon_name"]`, dan mencari roll lewat
# `inventory_rolls.makloon_order_id`. **Ketiganya tidak ada:**
#   * nomor order makloon disimpan di **`mko_number`** (`number` = 0 dokumen);
#   * `makloon_id`/`makloon_name` hidup di **`steps[]`** — mitra bisa berbeda per tahap
#     (MKO-00004 lewat 3 mitra);
#   * `inventory_rolls` **tidak punya** `makloon_order_id` (0 dari 66 roll). Penaut yang
#     nyata: `steps[].output_lot_ids` → `inventory_rolls.lot_id`.
# Akibatnya SPK hasil makloon lahir tanpa nomor acuan, tanpa nama mitra, dan **NOL
# BARIS** (diukur: `KSC/INS-00005` lahir `lines=[]`) — dokumen yang tidak bisa
# diperiksa siapa pun, dan tidak ada galat yang memberi tahu. Persis kelas cacat yang
# paling mahal di repo ini: bukan error, tetapi dokumen yang tenang-tenang kosong.
def makloon_ref_number(mko: Dict[str, Any]) -> str:
    """Nomor order makloon: **`mko_number`** (`number` hanya cadangan dokumen lama)."""
    return str(mko.get("mko_number") or mko.get("number") or "")


def makloon_output_lot_ids(mko: Dict[str, Any]) -> List[str]:
    """Lot HASIL order makloon — satu-satunya penaut nyata ke roll fisiknya."""
    out: List[str] = []
    for s in (mko.get("steps") or []):
        out.extend(str(x) for x in (s.get("output_lot_ids") or []) if x)
        if s.get("output_lot_id"):
            out.append(str(s["output_lot_id"]))
    return sorted(set(out))


def makloon_vendor(mko: Dict[str, Any]) -> Tuple[str, str]:
    """Mitra yang MENYERAHKAN hasil akhir (tahap ber-output dengan `seq` terbesar).

    Order makloon berantai bisa melewati beberapa mitra. Yang diinspeksi adalah barang
    yang DISERAHKAN, jadi nama yang wajib tercetak di SPK adalah mitra tahap terakhir
    yang benar-benar mengeluarkan hasil — bukan mitra tahap pertama (yang mungkin hanya
    menenun bahan setengah jadi dan sudah dinilai di SPK sebelumnya).
    """
    steps = sorted((mko.get("steps") or []), key=lambda s: int(s.get("seq") or 0))
    pilih: Dict[str, Any] = {}
    for s in steps:
        if (s.get("output_lot_ids") or s.get("output_lot_id")) and s.get("makloon_name"):
            pilih = s
    if not pilih:
        for s in steps:
            if s.get("makloon_name"):
                pilih = s
    return (str(pilih.get("makloon_id") or ""), str(pilih.get("makloon_name") or ""))


async def spk_for_ref(kind: str, ref_id: str,
                      statuses: Optional[Tuple[str, ...]] = None) -> Dict[str, Any]:
    """SPK yang SUDAH ADA untuk dokumen sumber ini (dict kosong bila belum ada).

    Dipakai dua arah: pemilih dokumen MENANDAINYA ("sudah ada SPK …") dan `create()`
    MENOLAK menerbitkan SPK kedua selama SPK lamanya masih terbuka. Tanpa pagar ini
    `sales_returns.inspection_id` — satu field, satu nilai — akan menunjuk SPK terbaru
    dan SPK lama jadi yatim yang tetap mengaku memeriksa retur itu; garis waktu retur
    lalu menyebut nomor yang salah tanpa satu pun galat muncul.
    """
    if not (kind and ref_id):
        return {}
    q: Dict[str, Any] = {"kind": kind, "ref_doc_id": ref_id}
    if statuses:
        q["status"] = {"$in": list(statuses)}
    return await db[COLL].find_one(
        q, {"_id": 0, "id": 1, "number": 1, "status": 1, "kind": 1}) or {}


async def _baseline_for(product_ids: List[str], entity_id: str, supplier_id: str = "") -> Dict[str, str]:
    """Acuan sample yang di-ACC untuk produk ini (FASE S → `md_samples` + kontraknya).

    Petugas inspect butuh tahu "dibandingkan dengan apa". Tanpa acuan yang disebut
    NAMANYA, kolom "warna sesuai?" hanya jadi pendapat. P17 DESIGN-02 — bila supplier
    barang diketahui, sample yang DIMENANGKAN supplier itu didahulukan (bukan sekadar
    sample terbaru produk yang mungkin dimenangkan supplier lain).
    """
    if not product_ids:
        return {}
    q = {"status": "decided", "entity_id": entity_id}
    rows = await db.md_samples.find(
        q, {"_id": 0, "id": 1, "number": 1, "product_id": 1, "spec_id": 1,
            "color_target": 1, "decision": 1, "sample_types": 1}
    ).sort("created_at", -1).to_list(None)
    specs = {}
    spec_ids = [r.get("spec_id") for r in rows if r.get("spec_id")]
    if spec_ids:
        specs = {s["id"]: s for s in await db.md_specs.find(
            {"id": {"$in": spec_ids}},
            {"_id": 0, "id": 1, "product_id": 1}).to_list(None)}
    matches = [r for r in rows
               if (r.get("product_id") or (specs.get(r.get("spec_id"), {}) or {}).get("product_id")) in product_ids]
    own = [r for r in matches if supplier_id and (r.get("decision") or {}).get("supplier_id") == supplier_id]
    for r in own or matches:
        color = r.get("color_target") or {}
        return {
            "baseline_sample_id": r.get("id", ""),
            "baseline_sample_number": r.get("number", ""),
            "baseline_contract_id": (r.get("decision") or {}).get("contract_id", ""),
            "baseline_round_no": (r.get("decision") or {}).get("round_no"),
            "baseline_supplier_id": (r.get("decision") or {}).get("supplier_id", ""),
            "baseline_color": (f"{color.get('name', '')}"
                               f"{' (' + color.get('code', '') + ')' if color.get('code') else ''}"
                               ).strip(),
        }
    return {}


# ═══════════════════════════════════════════════════════════════════════════════
#  LAHIR: manual (SPK) & OTOMATIS (penerimaan PO masuk antrean QC)
# ═══════════════════════════════════════════════════════════════════════════════
# UAT 24 Okt (audit UI tahap 2) — bawaan setengah Inggris "Bagian Inspect" tampil di papan "Barang ditahan QC".
DEFAULT_BAGIAN = "Bagian Inspeksi"
LEGACY_BAGIAN = "Bagian Inspect"


async def line_code_from_products(product_ids: List[Any]) -> str:
    """UAT 24 Okt (audit UI tahap 2) — SPK tanpa kode lini (PO/retur lama tak menyimpan `line_code`) tidak pernah
    tampil saat penyaring LINI Woven/Knit dipakai. Bila dokumen sumber tak menyebut lini, turunkan dari master produk
    barisnya — hanya bila SEMUA produk berlini sama (campuran → kosong, tidak menebak)."""
    pids = sorted({str(p) for p in product_ids if p})
    if not pids:
        return ""
    codes = {line_scope.norm(p.get("line_code")) for p in await db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "line_code": 1}).to_list(len(pids))}
    codes.discard("")
    return codes.pop() if len(codes) == 1 else ""


async def _new_doc(*, kind: str, entity_id: str, actor: Dict[str, Any],
                   ref_doc_type: str = "", ref_doc_id: str = "", ref_doc_number: str = "",
                   task_id: str = "", supplier: Tuple[str, str] = ("", ""),
                   customer: Tuple[str, str] = ("", ""), line_code: str = "",
                   lines: Optional[List[Dict[str, Any]]] = None,
                   spk_date: str = "", assigned: Tuple[str, str, str] = ("", "", ""),
                   remark: str = "") -> Dict[str, Any]:
    """Rakit + simpan satu dokumen inspeksi (satu jalan lahir, dipakai kedua pintu)."""
    if not entity_id or entity_id == "all":
        raise InspectionError(
            "Pilih satu badan usaha dulu — dokumen inspeksi selalu milik satu badan usaha.")
    if kind not in KIND_LABEL:
        raise InspectionError(f"Jenis inspeksi harus salah satu: {', '.join(KIND_LABEL)}.")
    rows = list(lines or [])
    if not line_scope.norm(line_code):
        line_code = await line_code_from_products([r.get("product_id") for r in rows])
    baseline = await _baseline_for([r.get("product_id") for r in rows if r.get("product_id")],
                                  entity_id, supplier[0])
    now = now_iso()
    assigned_id, assigned_name, bagian = assigned
    doc: Dict[str, Any] = {
        "id": new_id("ins"),
        "number": await next_doc_number(COLL, "number", "INS-", entity_id=entity_id),
        "entity_id": entity_id,
        # FASE L — snapshot lini: papan printing tidak boleh menampilkan pekerjaan woven.
        "line_code": line_scope.norm(line_code),
        "kind": kind,
        "ref_doc_type": ref_doc_type, "ref_doc_id": ref_doc_id,
        "ref_doc_number": ref_doc_number,
        "task_id": task_id,
        "supplier_id": supplier[0], "supplier_name": supplier[1],
        "customer_id": customer[0], "customer_name": customer[1],
        "spk_date": (spk_date or "").strip() or _today(),
        "assigned_to": assigned_id, "assigned_name": assigned_name,
        "bagian": (bagian or "").strip() or DEFAULT_BAGIAN,
        "started_at": "", "finished_at": "",
        "status": STATUS_ASSIGNED if assigned_id else STATUS_DRAFT,
        **{"baseline_sample_id": "", "baseline_sample_number": "",
           "baseline_contract_id": "", "baseline_color": ""},
        **baseline,
        "lines": rows,
        # Trial 22 Okt (E9) — SPK penerimaan PO/makloon BARU = SPK MD Quality saja (warna/handfeel); QC 4-point dibuat
        # sebagai SPK tersendiri. Dokumen lama (tanpa penanda) tetap berisi dua bagian seperti sebelumnya.
        "md_only": kind in MD_QUALITY_KINDS,
        "decision": "", "decision_label": "", "remark": (remark or "").strip(),
        "reject_reason": "", "reopen_reason": "",
        "created_by": actor.get("name", ""), "created_by_id": actor.get("id", ""),
        "created_at": now, "updated_at": now,
        "history": [timeline_entry("created", f"{KIND_LABEL[kind]} dibuat",
                                   actor.get("name", ""),
                                   ref_doc_number or task_id or "")],
        # FIX-10 — riwayat STATUS (bentuk SSOT), terpisah dari linimasa peristiwa `history`.
        "status_history": _ist.initial_history(STATUS_ASSIGNED if assigned_id else STATUS_DRAFT,
                                               actor.get("name", ""), ref_doc_number or task_id or ""),
    }
    doc["summary"] = summarize(doc)
    if assigned_id:
        doc["history"].append(timeline_entry(
            "assigned", f"Ditugaskan ke {assigned_name}", actor.get("name", ""),
            doc["bagian"]))
    await db[COLL].insert_one(dict(doc))
    # FASE G-4 — jejak dua arah ke dokumen sumbernya, supaya "inspeksi ini milik PO
    # mana" bisa dijawab dari dua sisi (dan `INV-REF-01` tidak menuduh yatim).
    if ref_doc_type and ref_doc_id:
        try:
            from services import doc_refs_service as _refs
            await _refs.safe_link(("inspection", doc["id"]), (ref_doc_type, ref_doc_id),
                                  "parent", note="inspeksi atas dokumen ini")
        except Exception:  # noqa: BLE001 — relasi hilang tak boleh menggagalkan SPK
            import logging
            logging.getLogger(__name__).warning(
                "INS: gagal menaut %s -> %s/%s", doc["number"], ref_doc_type, ref_doc_id)
    # Acuan sample yang di-ACC ikut tertaut — supaya pertanyaan "atas dasar apa warna
    # ini dinilai?" bisa dijawab dari DUA sisi (dokumen inspeksi ⇄ sample). Relasinya
    # `references`, BUKAN `parent`: inspeksi tidak lahir dari sample.
    if doc.get("baseline_sample_id"):
        try:
            from services import doc_refs_service as _refs
            await _refs.safe_link(("inspection", doc["id"]),
                                  ("md_sample", doc["baseline_sample_id"]),
                                  "references",
                                  note=f"acuan {doc.get('baseline_sample_number') or 'sample'}")
        except Exception:  # noqa: BLE001
            import logging
            logging.getLogger(__name__).warning(
                "INS: gagal menaut acuan sample %s", doc.get("baseline_sample_number"))
    return safe_doc(doc)


# FE-04 (review 2026-10-20) — petugas inspeksi = akun AKTIF yang perannya (termasuk peran kustom)
# punya kemampuan inspect, dan ditugaskan di badan usaha dokumen. Dulu daftar nama peran tetap.
INSPECT_CAPABILITIES = (("inspection", "inspect"), ("qc", "inspect"), ("md_quality", "inspect"))
_OFFICER_PROJ = {"_id": 0, "id": 1, "name": 1, "division": 1, "role": 1, "status": 1,
                 "home_entity_id": 1, "allowed_entity_ids": 1}


async def officer_roles() -> set:
    from dependencies import permission_matrix
    matrix = await permission_matrix()

    def capable(perms: Dict[str, Any]) -> bool:
        return any(a in (perms.get(r) or []) or "*" in (perms.get(r) or []) for r, a in INSPECT_CAPABILITIES)
    return {role for role, perms in matrix.items() if capable(perms or {})}


async def _officer_ok(u: Dict[str, Any], roles: set, entity_id: str) -> bool:
    from entity_scope import allowed_entities_for
    if (u.get("status") or "active") != "active" or u.get("role") not in roles:
        return False
    from services.lingkup_gudang import bekerja_per_gudang   # G3-A — QC/MD Quality bekerja untuk semua PT di gudangnya
    return not entity_id or bekerja_per_gudang(u) or entity_id in await allowed_entities_for(u)


async def dedicated_officer_roles() -> set:
    """Peran yang kemampuan inspect-nya DISEBUT EKSPLISIT (bukan lewat wildcard `*` seperti admin)."""
    from dependencies import permission_matrix
    matrix = await permission_matrix()
    return {role for role, perms in matrix.items()
            if any(a in ((perms or {}).get(r) or []) for r, a in INSPECT_CAPABILITIES)}


async def eligible_officers(entity_id: str) -> List[Dict[str, Any]]:
    roles = await officer_roles()
    out = []
    async for u in db.users.find({"role": {"$in": sorted(roles)}, "status": "active"}, _OFFICER_PROJ).sort("name", 1):
        if await _officer_ok(u, roles, entity_id):
            out.append(u)
    # UAT 24 Okt (audit UI tahap 2) — pemilih petugas dulu mencampur Admin/Gudang/QC menurut abjad. Petugas yang
    # perannya memang berkemampuan inspect (QC/MD Quality/inspeksi) didahulukan; peran wildcard (admin) di belakang.
    # Keanggotaan daftar TIDAK berubah (FE-04); `dedicated` dipakai pemanggil untuk mengelompokkan.
    dedicated = await dedicated_officer_roles()
    for u in out:
        u["dedicated"] = u.get("role") in dedicated
    out.sort(key=lambda u: (0 if u["dedicated"] else 1, str(u.get("name") or "").lower()))
    return out


async def _resolve_assignee(user_id: str, entity_id: str = "") -> Tuple[str, str, str]:
    if not (user_id or "").strip():
        return "", "", ""
    u = await db.users.find_one({"id": user_id}, _OFFICER_PROJ)
    if not u:
        raise InspectionError("Petugas yang dipilih tidak ditemukan.")
    if not await _officer_ok(u, await officer_roles(), entity_id):
        raise InspectionError(f"{u.get('name') or 'Akun ini'} tidak berwenang/tidak ditugaskan sebagai petugas inspeksi "
                              "di badan usaha ini.")
    return u.get("id", ""), u.get("name", ""), u.get("division", "") or ""


async def periksa_petugas(user_id: str, entity_id: str) -> None:
    """InspectionError bila petugas itu tidak bisa ditugasi SPK PT ini (tanpa menulis apa pun)."""
    await _resolve_assignee(str(user_id or ""), entity_id)


#: Jenis SPK → koleksi dokumen yang diperiksa (`ref_doc_id`).
KOLEKSI_SUMBER = {KIND_RETURN_CUSTOMER: "sales_returns", KIND_REPLACEMENT: "sales_returns",
                  KIND_SALES_ORDER: "sales_orders", KIND_RETURN_SUPPLIER: "purchase_returns",
                  KIND_MAKLOON_OUTPUT: "makloon_orders"}


async def pt_sumber(kind: str, ref_id: str) -> str:
    """G3-A — PT pemilik dokumen yang mau diperiksa ("" bila dokumennya tidak ada; `create` yang menjelaskan)."""
    coll = KOLEKSI_SUMBER.get(str(kind or "").strip().lower())
    doc = await db[coll].find_one({"id": ref_id}, {"_id": 0, "entity_id": 1}) if coll and ref_id else None
    return (doc or {}).get("entity_id") or ""


async def create(payload: Dict[str, Any], actor: Dict[str, Any],
                 entity_id: str) -> Dict[str, Any]:
    """SPK inspeksi manual (mis. inspeksi retur, barang pengganti, hasil makloon)."""
    kind = str(payload.get("kind") or "").strip().lower()
    ref_type = str(payload.get("ref_doc_type") or "").strip()
    ref_id = str(payload.get("ref_doc_id") or "").strip()
    task_id = str(payload.get("task_id") or "").strip()
    lines: List[Dict[str, Any]] = []
    ref_number = supplier = customer = None
    supplier = ("", "")
    customer = ("", "")
    ref_number = ""
    line_code = str(payload.get("line_code") or "")

    if kind == KIND_PO_RECEIPT:
        if not task_id:
            raise InspectionError(
                "Inspeksi penerimaan PO lahir dari TUGAS penerimaan — sebutkan tugasnya "
                "(biasanya dokumen ini dibuat otomatis saat barang masuk antrean QC).")
        task = await db.wms_tasks.find_one({"id": task_id}, {"_id": 0})
        if not task:
            raise InspectionError("Tugas penerimaan tidak ditemukan.")
        return await ensure_for_qc_task(task, actor, force=True)

    if kind in (KIND_RETURN_CUSTOMER, KIND_REPLACEMENT):
        if not ref_id:
            raise InspectionError("Sebutkan nomor retur yang mau diperiksa.")
        ret = await db.sales_returns.find_one({"id": ref_id}, {"_id": 0})
        if not ret:
            raise InspectionError("Dokumen retur tidak ditemukan.")
        if (ret.get("entity_id") or "") != entity_id:
            raise InspectionError(
                "Retur itu milik badan usaha lain — inspeksinya harus dibuat dari badan "
                "usaha pemilik returnya.")
        ref_type, ref_number = "sales_return", ret.get("number", "")
        customer = (ret.get("customer_id", ""), ret.get("customer_name", ""))
        lines = await _lines_from_return_rolls(ret) if kind == KIND_RETURN_CUSTOMER else _lines_from_return_items(ret)
        if kind == KIND_REPLACEMENT:
            # L05 LN-050-T02 — SPK pengganti memeriksa ROLL PENGGANTI (dipilih/scan), bukan barang returnya.
            rids = [str(x) for x in (payload.get("roll_ids") or []) if x]
            if not rids:
                raise InspectionError("Pilih/scan roll PENGGANTI yang mau diperiksa (bukan roll returnya).")
            returned = {str(it.get("roll_id")) for it in ret.get("items") or [] if it.get("roll_id")}
            rolls = await db.inventory_rolls.find({"$or": [{"id": {"$in": rids}}, {"roll_no": {"$in": rids}}],
                                                   "owner_entity_id": entity_id}, {"_id": 0}).to_list(len(rids) * 2)
            if returned & {r["id"] for r in rolls}:
                raise InspectionError("Roll retur tidak boleh diperiksa sebagai barang pengganti.")
            matched = {t for t in rids if any(t in (r["id"], r.get("roll_no")) for r in rolls)}
            bad = [r.get("roll_no") for r in rolls if r.get("status") not in ("available", "reserved", "quarantine", "hold")]
            if bad:
                raise InspectionError(f"Roll pengganti berstatus tidak bisa diperiksa (terjual/terpakai): {', '.join(bad)}.")
            if matched != set(rids):
                raise InspectionError("Sebagian roll pengganti tidak ditemukan / di luar badan usaha ini.")
            lines = await _lines_from_rolls(rolls)
        line_code = line_code or str(ret.get("line_code") or "")
    elif kind == KIND_SALES_ORDER:   # GQ-1 — SPK-nya lahir dan mengikuti pesanan lewat satu pintu
        from services import qc_pesanan
        so = await db.sales_orders.find_one({"id": ref_id}, {"_id": 0, "entity_id": 1})
        if not so or (so.get("entity_id") or "") != entity_id:
            raise InspectionError("Pesanan (SO) tidak ditemukan di badan usaha ini.")
        return await qc_pesanan.buat(ref_id, payload, actor)
    elif kind == KIND_RETURN_SUPPLIER:
        if not ref_id:
            raise InspectionError("Sebutkan nomor retur pembelian yang mau diperiksa.")
        pret = await db.purchase_returns.find_one({"id": ref_id}, {"_id": 0})
        if not pret:
            raise InspectionError("Dokumen retur pembelian tidak ditemukan.")
        # Pagar badan usaha yang SAMA dengan jalur retur jual di atas. Sempat hanya ada
        # di satu dari tiga jalur — dan pagar yang berlubang di satu jalur bukan pagar:
        # payload bisa menyebut id dokumen PT lain meski pemilihnya sudah ter-scope.
        if (pret.get("entity_id") or "") != entity_id:
            raise InspectionError(
                "Retur pembelian itu milik badan usaha lain — inspeksinya harus dibuat "
                "dari badan usaha pemilik dokumennya.")
        ref_type, ref_number = "purchase_return", pret.get("number", "")
        supplier = (pret.get("supplier_id", ""), pret.get("supplier_name", ""))
        lines = _lines_from_return_items(pret)
        line_code = line_code or str(pret.get("line_code") or "")
    elif kind == KIND_MAKLOON_OUTPUT:
        if not ref_id:
            raise InspectionError("Sebutkan order makloon yang hasilnya mau diperiksa.")
        mko = await db.makloon_orders.find_one({"id": ref_id}, {"_id": 0})
        if not mko:
            raise InspectionError("Order makloon tidak ditemukan.")
        if (mko.get("entity_id") or "") != entity_id:
            raise InspectionError(
                "Order makloon itu milik badan usaha lain — inspeksinya harus dibuat "
                "dari badan usaha pemilik dokumennya.")
        ref_type = "makloon_order"
        ref_number = makloon_ref_number(mko)
        supplier = makloon_vendor(mko)
        lot_ids = makloon_output_lot_ids(mko)
        rolls = (await db.inventory_rolls.find(
            {"lot_id": {"$in": lot_ids}}, {"_id": 0}).to_list(500)) if lot_ids else []
        if not rolls:
            # SPK tanpa barang adalah dokumen yang tidak bisa diperiksa siapa pun.
            # Lebih baik menolak dengan kalimat menuntun daripada menerbitkan dokumen
            # kosong yang baru terasa salah saat petugas membukanya di gudang.
            raise InspectionError(
                f"Order makloon {ref_number or '(tanpa nomor)'} belum menyerahkan hasil "
                "apa pun — belum ada gulungan yang bisa diperiksa. Terima dulu hasilnya "
                "di layar Order Makloon, lalu terbitkan SPK inspeksinya.")
        lines = await _lines_from_rolls(rolls)
        line_code = line_code or str(mko.get("line_code") or "")
    else:
        raise InspectionError(f"Jenis inspeksi harus salah satu: {', '.join(KIND_LABEL)}.")

    # ─── SPK kedua atas dokumen yang sama: DITOLAK selama yang lama masih terbuka ──
    # Pemeriksaan ulang punya pintunya sendiri (`reopen`, ber-alasan wajib). Tanpa pagar
    # ini dua SPK memeriksa barang yang sama, dan `sales_returns.inspection_id` (satu
    # field) hanya bisa menunjuk satu di antaranya — yang lain menjadi yatim yang tetap
    # mengaku memeriksa retur itu.
    lama = await spk_for_ref(kind, ref_id, OPEN_STATUSES)
    if lama:
        raise InspectionError(
            f"Dokumen ini sudah punya SPK yang masih berjalan: {lama.get('number')} "
            f"({STATUS_LABEL.get(str(lama.get('status')), '-')}). Lanjutkan SPK itu — "
            "atau buka kembali (reopen) bila sudah diputuskan — supaya tidak ada dua "
            "SPK memeriksa barang yang sama.")

    assigned = await _resolve_assignee(str(payload.get("assigned_to") or ""), entity_id)
    doc = await _new_doc(kind=kind, entity_id=entity_id, actor=actor,
                         ref_doc_type=ref_type, ref_doc_id=ref_id,
                         ref_doc_number=ref_number, supplier=supplier,
                         customer=customer, line_code=line_code, lines=lines,
                         spk_date=str(payload.get("spk_date") or ""),
                         assigned=assigned, remark=str(payload.get("remark") or ""))
    # FASE I.F — retur menyimpan SPK yang memeriksanya supaya garis waktu retur bisa
    # menyebut nomornya. Ditulis dari SINI saja (satu penulis untuk satu fakta).
    #
    # HANYA untuk `return_customer`: field `sales_returns.inspection_id` berarti "SPK
    # yang memeriksa BARANG RETURNYA", dan tonggak `inspect_done_at` diturunkan darinya.
    # SPK `replacement` memeriksa barang PENGGANTI — kejadian fisik yang lain — jadi
    # menulisinya ke field yang sama akan menggeser garis waktu retur ke dokumen yang
    # bukan pemeriksa returnya. Jejak dua arahnya tidak hilang: `_new_doc` sudah
    # menautkannya lewat `doc_refs_service` (terlihat di Jejak Dokumen).
    if kind == KIND_RETURN_CUSTOMER and ref_type == "sales_return" and ref_id:
        from services import return_service as _ret
        await _ret.attach_inspection(ref_id, doc["id"], doc.get("number", ""))
        from services.return_qc2_flow import refresh_goods_stage   # RQC-T7 — qc2: `qc_done` dari SPK yang ditunjuk
        await refresh_goods_stage(ref_id)   # retur lama: tanpa tulisan
    return doc


async def ensure_for_qc_task(task: Dict[str, Any], actor: Dict[str, Any],
                             force: bool = False) -> Dict[str, Any]:
    """**IDEMPOTENT**: pastikan tugas penerimaan yang masuk antrean QC punya SPK-nya.

    Dipanggil dari jalur penerimaan (`inbound_receiving`) tepat saat tugas menjadi
    `qc_pending`. Kepala gudang tidak perlu membuat dokumen dari nol — user story I.1.
    Idempotent karena penerimaan bisa diselesaikan ulang / dipanggil ulang oleh POC;
    dokumen kedua untuk tugas yang sama akan membuat dua SPK atas barang yang sama.
    """
    task_id = str(task.get("id") or "")
    if not task_id:
        raise InspectionError("Tugas penerimaan tanpa id — tidak bisa dibuat SPK.")
    existing = await db[COLL].find_one({"task_id": task_id}, {"_id": 0})
    if existing:   # kiriman berikutnya dari tugas yang sama: rollnya ikut ke SPK yang masih terbuka
        await sertakan_roll(existing, actor)
        return safe_doc(await db[COLL].find_one({"id": existing["id"]}, {"_id": 0}))

    po = None
    if task.get("po_id"):
        po = await db.purchase_orders.find_one(
            {"id": task["po_id"]},
            {"_id": 0, "id": 1, "po_number": 1, "supplier_id": 1, "supplier_name": 1,
             "entity_id": 1, "line_code": 1})
    entity_id = (po or {}).get("entity_id") or task.get("owner_entity_id") \
        or task.get("entity_id") or ""
    rolls = await db.inventory_rolls.find({"qc_task_id": task_id}, {"_id": 0}).to_list(None)   # PP-05 (PG-873) — semua, berapa pun banyaknya
    lines = await _lines_from_rolls(rolls)
    if task.get("source_type") == "makloon_order":
        # Hasil langkah terakhir Order Makloon (karantina seperti PO) → "Inspeksi Hasil Makloon" ber-tugas QC:
        # keputusannya memutus karantina tugas ini (`finish` → `_release_quarantine`), acuan = MKO & mitranya.
        return await _new_doc(
            kind=KIND_MAKLOON_OUTPUT, entity_id=entity_id, actor=actor, ref_doc_type="makloon_order",
            ref_doc_id=task.get("mko_id", ""), ref_doc_number=task.get("mko_number", ""), task_id=task_id,
            supplier=(task.get("makloon_id", ""), task.get("supplier_name", "")),
            line_code=task.get("line_code", ""), lines=lines,
            remark="SPK lahir otomatis saat hasil makloon masuk antrean QC.")
    if task.get("source_type") == "work_order":   # PP-06 — hasil produksi sendiri: keputusannya memutus karantina tugas ini, tanpa pemasok
        return await _new_doc(
            kind=KIND_PO_RECEIPT, entity_id=entity_id, actor=actor, ref_doc_type="work_order", ref_doc_id=task.get("wo_id", ""),
            ref_doc_number=task.get("wo_number", ""), task_id=task_id, supplier=("", "Produksi sendiri"),
            line_code=task.get("line_code", ""), lines=lines, remark="SPK lahir otomatis saat hasil produksi masuk antrean QC.")
    return await _new_doc(
        kind=KIND_PO_RECEIPT, entity_id=entity_id, actor=actor,
        ref_doc_type="purchase_order" if po else "", ref_doc_id=(po or {}).get("id", ""),
        ref_doc_number=(po or {}).get("po_number", "") or task.get("po_number", ""),
        task_id=task_id,
        supplier=((po or {}).get("supplier_id", ""), (po or {}).get("supplier_name", "")),
        line_code=(po or {}).get("line_code", "") or task.get("line_code", ""),
        lines=lines,
        remark="SPK lahir otomatis saat barang masuk antrean QC.")


async def sertakan_roll(doc: Dict[str, Any], actor: Dict[str, Any]) -> int:
    """PP-05 (PG-873) — roll karantina tugas ini yang belum ada di SPK-nya ditambahkan sebagai baris. → banyaknya. SPK lama hanya memuat 500
    roll pertama, dan kiriman yang masuk belakangan tidak pernah didaftarkan; keputusan SPK hanya berlaku untuk roll yang ada di sini."""
    from services.roll_hold_service import HOLD_STATUS
    if doc.get("kind") not in RECEIPT_QC_KINDS or not doc.get("task_id") or doc.get("status") not in OPEN_STATUSES:
        return 0
    ada = [ln["roll_id"] for ln in doc.get("lines") or [] if ln.get("roll_id")]
    kurang = await db.inventory_rolls.find({"qc_task_id": doc["task_id"], "id": {"$nin": ada}, "status": {"$in": ["quarantine", HOLD_STATUS]},
                                            "length_remaining": {"$gt": 0}}, {"_id": 0}).to_list(None)
    if not kurang:
        return 0
    ids, baris = [r["id"] for r in kurang], await _lines_from_rolls(kurang)
    # `$nin` di syaratnya: dua orang menekan bersamaan tidak mendaftarkan roll yang sama dua kali
    await db[COLL].update_one({**_ist.cas_filter(doc["id"], "edit", OPEN_STATUSES), "lines.roll_id": {"$nin": ids}}, {
        "$push": {"lines": {"$each": baris}, "history": timeline_entry(
            "edited", f"{len(baris)} roll ditambahkan ke SPK", (actor or {}).get("name", ""), "belum ada di daftar SPK")},
        "$set": {"updated_at": now_iso()}})
    await _ringkas(doc["id"])
    return len(baris)


async def _wajib_semua_roll(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Keputusan ditahan bila ada roll barang datang ini yang tidak pernah tampil di SPK: ditambahkan dulu, supaya dilihat orangnya."""
    n = await sertakan_roll(doc, actor)
    if n:
        raise InspectionError(f"{n} roll dari kedatangan ini belum pernah ada di SPK {doc.get('number', '')}. Sekarang sudah ditambahkan ke "
                              "daftarnya. Muat ulang, periksa rollnya, lalu putuskan lagi.")


# ═══════════════════════════════════════════════════════════════════════════════
#  Alur: tugaskan → mulai → periksa baris → tutup dengan keputusan
# ═══════════════════════════════════════════════════════════════════════════════
async def assign(ins_id: str, payload: Dict[str, Any],
                 actor: Dict[str, Any]) -> Dict[str, Any]:
    doc = await _load(ins_id)
    _assert_status(doc, OPEN_STATUSES, "ditugaskan ulang")
    if await sertakan_roll(doc, actor):
        doc = await _load(ins_id)
    aid, aname, _div = await _resolve_assignee(str(payload.get("assigned_to") or ""), doc.get("entity_id") or "")
    if not aid:
        raise InspectionError("Pilih petugas inspect-nya dulu.")
    bagian = (str(payload.get("bagian") or "").strip()
              or (doc.get("bagian") if doc.get("bagian") != LEGACY_BAGIAN else "") or DEFAULT_BAGIAN)
    spk = str(payload.get("spk_date") or "").strip() or doc.get("spk_date") or _today()
    status = doc.get("status")
    if status == STATUS_DRAFT:
        status = STATUS_ASSIGNED
    saved = await _save(doc, "assigned", f"Ditugaskan ke {aname}", actor, bagian,
                        assigned_to=aid, assigned_name=aname, bagian=bagian,
                        spk_date=spk, status=status)
    # FASE N butir 4 — "SPK inspeksi ditugaskan ke SAYA". Sampai FASE I ditutup,
    # penugasan hanya terlihat bila petugasnya kebetulan membuka layar SPK Inspeksi;
    # tidak ada satu pun pemberitahuan. Alamatnya jelas dan tunggal (orang yang
    # ditugaskan), jadi ini justru contoh peristiwa yang TIDAK boleh ber-`recipient_role`
    # sama sekali — cukup `recipient_user`.
    try:
        from services import notification_service as notif
        await notif.create_notification(
            notif_type="inspection_assigned",
            title=f"SPK Inspeksi untuk Anda: {saved.get('number', '')}",
            body=(f"{KIND_LABEL.get(str(saved.get('kind') or ''), 'Inspeksi')} · "
                  f"{len(saved.get('lines') or [])} baris · bagian {bagian}. "
                  f"Ditugaskan oleh {actor.get('name', '')}."),
            severity="info", link="inspections",
            entity_id=saved.get("entity_id"),
            recipient_role="", recipient_user=aid,
            ref=f"ins_assigned:{saved.get('id', '')}:{aid}")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[assign] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return saved


async def ambil(ins_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """G3-C — petugas mengambil sendiri SPK yang belum ditugaskan (pengaturan `qc.petugas_ambil_sendiri`; dimatikan =
    penugasan hanya oleh pemegang izin menugaskan). SPK yang sudah dipegang orang lain tidak bisa direbut."""
    doc = await _load(ins_id)
    if doc.get("status") in OPEN_STATUSES and doc.get("assigned_to") and doc["assigned_to"] == str(actor.get("id") or ""):
        return doc   # tombolnya tertekan dua kali, atau layarnya belum dimuat ulang: SPK ini memang sudah miliknya
    if not await ambil_sendiri(doc.get("entity_id") or ""):
        raise InspectionError(f"SPK {doc.get('number', '')} harus ditugaskan dulu oleh Manajer.")
    if doc.get("status") != STATUS_DRAFT or doc.get("assigned_to"):
        raise InspectionError(f"SPK {doc.get('number', '')} sudah dipegang {doc.get('assigned_name') or 'petugas lain'}.")
    aid, aname, _div = await _resolve_assignee(str(actor.get("id") or ""), doc.get("entity_id") or "")
    return await _save(doc, "taken", f"Diambil sendiri oleh {aname}", actor, assigned_to=aid, assigned_name=aname,
                       spk_date=doc.get("spk_date") or _today(), status=STATUS_ASSIGNED)


async def ambil_sendiri(entity_id: str) -> bool:
    from services.config_resolver import value_of
    return bool(await value_of("qc.petugas_ambil_sendiri", {"entity_id": entity_id or ""}))


async def start(ins_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    doc = await _load(ins_id)
    _assert_status(doc, (STATUS_DRAFT, STATUS_ASSIGNED), "dimulai")
    if await sertakan_roll(doc, actor):
        doc = await _load(ins_id)
    if not doc.get("assigned_to"):
        raise InspectionError(
            "Tugaskan petugasnya dulu — SPK tanpa nama tidak bisa dipertanggungjawabkan.")
    return await _save(doc, "started", "Pemeriksaan dimulai", actor,
                       status=STATUS_IN_PROGRESS, started_at=now_iso())


async def inspect_line(ins_id: str, line_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                       kunci: str = "", otomatis: bool = False) -> Dict[str, Any]:
    """Isi hasil satu baris beserta fotonya (G3-C): foto diperiksa dan disimpan dulu, dibuang lagi bila hasilnya ditolak.
    Satu baris diisi satu orang pada satu waktu, dan hasil yang belum dilihat pengirimnya tidak tertimpa (`hasil_baris`).
    `kunci` = kunci kirimnya · `otomatis` = dikirim sendiri oleh antrean HP."""
    from services import hasil_baris as hb
    from services import inspection_foto as foto
    from services.kunci_pesanan import kunci_pesanan
    async with kunci_pesanan(f"baris_spk:{ins_id}:{line_id}", "menyimpan hasil roll", sebutan="Roll ini"):
        doc = await _load(ins_id)
        line = _line_of(doc, line_id)
        bagian = _bagian_isi(doc, payload)
        lain = hb.belum_dilihat(line, bagian, payload.get("seen")) if doc.get("status") in OPEN_STATUSES else {}
        if lain:
            raise BarisBerubah(hb.kalimat_beda(line, lain, actor, versi_lama=payload.get("seen") is None and not otomatis),
                               hb.untuk_layar(line, lain, actor))
        try:
            kolom, baru = await foto.simpan(line, bagian, payload.get("photos"), actor.get("name", ""))
        except foto.FotoTidakSah as exc:
            raise InspectionError(str(exc)) from exc
        try:
            hasil = await _isi_baris(ins_id, line_id, payload, actor, {**kolom, **hb.tanda_baru(bagian, kunci, actor)},
                                     hb.kalimat_ganti(line, bagian, actor))
        except Exception:
            await foto.buang(baru)
            raise
        return await _tahan_saat_disimpan(hasil, line_id, actor, line)


def _dilepas_orang(line: Dict[str, Any], roll: Optional[Dict[str, Any]], spk: str) -> Optional[Tuple[str, str]]:
    """PP-06 — (siapa, alasannya) bila roll yang gagal di baris ini sudah dilepas orang; keputusan itu tidak dibatalkan SPK-nya sendiri. Juga bila
    lepasnya belum sempat tercatat di barisnya: barisnya tertulis ditahan, rollnya sudah tidak ditahan SPK ini."""
    from services import roll_hold_service as rh
    if line.get("decision") != "tolak":
        return None
    if line.get("hold_released_at") and not line.get("hold"):
        return str(line.get("hold_released_by") or "orang lain"), str(line.get("hold_release_reason") or "")
    h = (roll or {}).get("hold") or {}
    return (str(h.get("released_by") or "orang lain"), str(h.get("release_note") or ""))         if line.get("hold") and h.get("released_at") and not rh.tahanan_spk(roll or {}, spk) else None


BELUM_DILEPAS = {"hold_released_by": "", "hold_released_at": "", "hold_release_reason": ""}


async def _tahan_saat_disimpan(doc: Dict[str, Any], line_id: str, actor: Dict[str, Any], sebelum: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PP-06 (PG-1007) — roll yang ditolak di SPK QC 4 poin ditahan begitu hasilnya disimpan, bukan menunggu SPK-nya ditutup: di sela itu rollnya
    bisa terjual. Hasilnya dikoreksi menjadi lulus → tahanan yang dipasang SPK ini saja yang lepas. Yang sudah dilepas orang tidak ditahan lagi selama
    hasilnya memang masih tolak. `_close_qc_4point` mengulanginya saat ditutup. `sebelum` = barisnya sebelum disimpan."""
    line = _line_of(doc, line_id)
    if doc.get("kind") != KIND_QC_4POINT or not line.get("roll_id"):
        return doc
    from services import roll_ditolak_pesanan as rdt
    from services import roll_hold_service as rh
    spk = str(doc.get("number") or "")
    roll = await db.inventory_rolls.find_one({"id": line["roll_id"]}, {"_id": 0}) or {}
    ada = rh.tahanan_spk(roll, spk)
    if str(line.get("decision") or "") == "tolak":
        if (ada and line.get("hold")) or (not ada and _dilepas_orang(sebelum or {}, roll, spk)):
            return doc
        hasil = "ditahan" if ada else await rdt.tahan_gagal_qc(line["roll_id"], line.get("qc_remark") or line.get("remark") or "", actor, spk)
        await _set_baris(doc["id"], "hold_line", line_id, {**BELUM_DILEPAS, "hold": hasil.startswith("ditahan"), "qc4_result": hasil})
        return {**await _ringkas(doc["id"]), "warnings": doc.get("warnings") or []}
    if ada:
        roll = await rh.lepas(line["roll_id"], [rh.QC], f"hasil di SPK {spk} dikoreksi menjadi lulus", actor, spk)
    if ada or line.get("hold") or line.get("hold_released_at"):
        await _set_baris(doc["id"], "hold_line", line_id, {**BELUM_DILEPAS, "hold": False, "qc4_result": ""})
        doc = {**await _ringkas(doc["id"]), "warnings": doc.get("warnings") or []}
    if ada and rh.aktif(roll):   # orang yang mengoreksi tahu rollnya belum bebas, dan siapa yang masih menahannya
        from services import pemegang_roll
        doc["warnings"] = [*doc["warnings"], f"Roll {line.get('roll_no') or roll.get('roll_no') or ''} masih ditahan ({pemegang_roll._sebab_tahan(roll)})."]
    return doc


async def gagal_belum_ditahan(sejak: str, basi: str) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """[(SPK, baris)] hasil tolak SPK QC 4 poin yang masih terbuka dan rollnya belum ditahan. Dipakai penyapu dan pemeriksa sebelum pemasangan
    (`scripts/cek_data_2026_12_29_gagal_qc_belum_ditahan.py`), jadi yang disebut skripnya sama dengan yang akan ditahan."""
    belum = {"decision": "tolak", "roll_id": {"$gt": ""}, "hold": {"$ne": True}, "qc4_result": {"$in": [None, ""]}}
    spk = await db[COLL].find({"kind": KIND_QC_4POINT, "status": {"$in": list(OPEN_STATUSES)}, "updated_at": {"$gt": sejak, "$lt": basi}, "lines": {"$elemMatch": belum}},
                              {"_id": 0, "id": 1, "number": 1, "lines": 1, "updated_at": 1}).sort("updated_at", 1).to_list(None)
    return [(d, ln) for d in spk for ln in d["lines"] if ln.get("decision") == "tolak" and ln.get("roll_id") and not ln.get("hold")
            and not ln.get("qc4_result") and not ln.get("hold_released_at")]


async def sapu_tahan(sejak: str, basi: str) -> int:
    """PP-06 — penyapu berkala (`niat.sapu`): hasil tolak SPK QC 4 poin tersimpan tetapi servernya mati sebelum rollnya ditahan. → jumlah roll."""
    from services.kunci_pesanan import kunci_pesanan
    baris = await gagal_belum_ditahan(sejak, basi)
    for d, ln in baris:
        async with kunci_pesanan(f"baris_spk:{d['id']}:{ln['id']}", "menahan roll yang gagal", sebutan="Roll ini"):
            await _tahan_saat_disimpan(await _load(d["id"]), ln["id"], {"name": ln.get("qc_by") or "QC"})
    return len(baris)


def _bagian_isi(doc: Dict[str, Any], payload: Dict[str, Any]) -> str:
    """Bagian yang sungguh ditulis: SPK khusus warna selalu `md_quality`, SPK 4 poin dan periksa acak selalu `qc`."""
    return "md_quality" if doc.get("md_only") else "qc" if doc.get("kind") in (KIND_QC_4POINT, KIND_RANDOM_CHECK) else str(payload.get("part") or "").strip().lower()


async def _isi_baris(ins_id: str, line_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                     ikut: Dict[str, Any], catatan: str = "") -> Dict[str, Any]:
    """Isi hasil SATU baris. Angka cacat & grade DIHITUNG mesin lama, bukan di sini. `ikut` = kolom baris lain yang ditulis
    bersamanya (foto, tanda versi) · `catatan` = tambahan kalimat riwayat.
    G3-C — satu simpan = satu hasil utuh: kolom bagian yang diisi dikosongkan dulu (`hasil_baris.kosongkan`), jadi isian yang
    kosong atau tidak dikirim tidak mewarisi hasil sebelumnya. Bagian lain tidak disentuh.
    P05 IMP-16 — `part`: md_quality (warna/handfeel saja) · qc (4-point/ukur saja) · "" keduanya."""
    doc = await _load(ins_id)
    part = str(payload.get("part") or "").strip().lower()
    if part not in ("", "md_quality", "qc"):
        raise InspectionError("Bagian pemeriksaan harus md_quality atau qc.")
    if part == "md_quality" and doc.get("kind") in (KIND_RANDOM_CHECK, KIND_QC_4POINT):
        raise InspectionError("SPK ini hanya berisi pemeriksaan QC (4-point).")
    if doc.get("md_only"):
        if part == "qc":
            raise InspectionError("QC 4-point dikerjakan di SPK QC 4-point tersendiri — buat dari tombol "
                                  "'Buat SPK QC 4-point' di SPK ini.")
        part = "md_quality"
    elif doc.get("kind") in (KIND_QC_4POINT, KIND_RANDOM_CHECK):
        part = "qc"
    # F-13 (uji pra-UAT 2026-10-21, keputusan owner Q-06b) — MD Quality (seperti QC) baru boleh mengisi SESUDAH SPK
    # ditugaskan; dulu bagian md_quality boleh diisi saat SPK masih draft (hasil tanpa penanggung jawab).
    allowed = (STATUS_ASSIGNED, STATUS_IN_PROGRESS)
    if doc.get("status") == STATUS_DRAFT:
        raise InspectionError(
            f"SPK {doc.get('number', '')} belum ditugaskan — tugaskan petugas inspect dulu; MD Quality & QC baru bisa "
            "mengisi hasil sesudah SPK ditugaskan.")
    _assert_status(doc, allowed, "diisi hasilnya")
    line = _line_of(doc, line_id)
    color = str(payload.get("color_result") or "").strip().lower()
    hand = str(payload.get("handfeel_result") or "").strip().lower()
    if part == "qc":
        color = hand = ""
        payload = {**payload, "handfeel_score": None, "delta_e": None}
    if color and color not in COLOR_RESULTS:
        raise InspectionError(f"Hasil warna harus salah satu: {', '.join(COLOR_RESULTS)}.")
    if hand and hand not in HANDFEEL_RESULTS:
        raise InspectionError(f"Hasil handfeel harus salah satu: {', '.join(HANDFEEL_RESULTS)}.")
    decision = str(payload.get("decision") or "").strip().lower()
    if decision and decision not in DECISIONS:
        raise InspectionError(f"Keputusan baris harus salah satu: {', '.join(DECISIONS)}.")
    score = payload.get("handfeel_score")
    if score not in (None, "") and not (1 <= float(score) <= 5):
        raise InspectionError("Skor handfeel di luar batas wajar (1–5). Periksa angkanya.")

    pol = await _policy(doc.get("entity_id", ""))
    from services import hasil_baris as hb
    angka = lambda k: float(payload[k]) if payload.get(k) not in (None, "") else None  # noqa: E731
    patch: Dict[str, Any] = {**hb.kosongkan(line, part), "inspected_by": actor.get("name", ""), "inspected_at": now_iso()}
    if part != "qc":
        patch.update({"color_result": color, "handfeel_result": hand, "handfeel_score": angka("handfeel_score"), "delta_e": angka("delta_e")})
    if part != "md_quality":
        # Barang yang sudah ditolak MD Quality tetap ditolak: putusan itu bukan milik hasil cacat yang sedang ditulis.
        patch["decision"] = "tolak" if (line.get("md_quality_decision") or {}).get("action") == "reject" else decision
    elif decision:
        patch["decision"] = decision
    # Trial 22 Okt (F4) — catatan MD Quality & QC disimpan TERPISAH (dulu satu `remark` → catatan QC menimpa MD).
    remark = str(payload.get("remark") or "")
    # Isian gabungan punya satu catatan: milik QC, tidak disalin sebagai catatan MD Quality.
    patch.update({"md_quality": {"md_remark": remark}, "qc": {"qc_remark": remark}}.get(part, {"qc_remark": remark, "md_remark": "", "remark": remark}))
    if part in ("", "qc"):
        # Trial 22 Okt (F5) — kolom kertas inspect: yard per grade (A/A1/B) & perbaikan (dicatat; grade roll tetap
        # dari aturan yang berlaku sampai pemilik memutuskan pecahan grade per yard).
        ys = payload.get("yard_split") or {}
        import domain_registry as dr      # PP-17 (PG-1062) — juga grade yang ditambah di Master Grade
        patch["yard_split"] = {k: round(float(ys.get(k) or 0), 2) for k in dict.fromkeys(["A", "A1", "B", *(g for g in ys if dr.grade_rank(g) is not None)])} \
            if any(ys.values()) else {}
        patch["repair_note"] = str(payload.get("repair_note") or "")[:300]
    if part in ("", "md_quality"):
        patch.update({"md_quality_by": actor.get("name", ""), "md_quality_at": now_iso()})
    if part in ("", "qc"):
        patch.update({"qc_by": actor.get("name", ""), "qc_at": now_iso()})
    warnings: List[str] = []
    mutu = {**line, **patch}   # hasil warna dan handfeel yang berlaku sesudah tulisan ini

    if line.get("roll_id") and doc.get("kind") != KIND_RETURN_CUSTOMER and part == "md_quality":
        roll = await db.inventory_rolls.find_one({"id": line["roll_id"]}, {"_id": 0})
        if not roll:
            raise InspectionError("Roll pada baris ini sudah tidak ada di gudang.")
        from services import qc_inspection_service as qc
        result = await qc.record_quality(
            roll, color_result=mutu.get("color_result") or "", handfeel_result=mutu.get("handfeel_result") or "",
            handfeel_score=mutu.get("handfeel_score"), delta_e=mutu.get("delta_e"),
            baseline_sample_id=doc.get("baseline_sample_id", ""),
            baseline_sample_number=doc.get("baseline_sample_number", ""),
            color_action=pol["color"], handfeel_action=pol["handfeel"], actor=actor,
            inspection_id=doc.get("id", ""), inspection_number=doc.get("number", ""))
        patch.update({"hold": bool(result["hold"].get("held")), "hold_reason": result["hold"].get("reason", "")})
        warnings = list(result.get("qc_warnings") or [])
    elif line.get("roll_id") and doc.get("kind") != KIND_RETURN_CUSTOMER:
        roll = await db.inventory_rolls.find_one({"id": line["roll_id"]}, {"_id": 0})
        if not roll:
            raise InspectionError("Roll pada baris ini sudah tidak ada di gudang.")
        from services import qc_inspection_service as qc
        hdr = await _form_header(doc, roll)
        try:
            qc.normalize_interval_defects(payload.get("defects") or [], payload.get("inspect_length_yard"),
                                          **await qc.interval_rules(roll.get("owner_entity_id")),
                                          panjang=qc.panjang_yard(line.get("quantity"), line.get("unit")))
        except qc.IntervalError as exc:
            raise InspectionError(str(exc)) from exc
        if str(payload.get("grade") or "").strip():   # KLX-02 — grade diisi user, wajib dari master aktif
            from services import grade_service as _gs
            try:
                _gs.normalize_or_raise(payload.get("grade"), "Grade QC")
            except Exception as exc:  # noqa: BLE001
                raise InspectionError(str(exc)) from exc
        try:
            result = await qc.inspect_roll(
                safe_doc(roll), [d for d in (payload.get("defects") or [])],
                payload.get("gsm_actual"), payload.get("width_actual"),
                str(payload.get("remark") or ""), actor,
                supplier_lot=str(payload.get("supplier_lot") or ""),
                dye_lot=str(payload.get("dye_lot") or ""),
                shade_ref=str(payload.get("shade_ref") or ""),
                color_result=mutu.get("color_result") or "", handfeel_result=mutu.get("handfeel_result") or "",
                handfeel_score=mutu.get("handfeel_score"), delta_e=mutu.get("delta_e"),
                baseline_sample_id=doc.get("baseline_sample_id", ""),
                baseline_sample_number=doc.get("baseline_sample_number", ""),
                color_action=pol["color"], handfeel_action=pol["handfeel"],
                inspection_id=doc.get("id", ""), inspection_number=doc.get("number", ""),
                quality_from_roll=(part == "qc"),
                inspect_length_yard=payload.get("inspect_length_yard"),
                header=hdr, grade_input=str(payload.get("grade") or ""))
        except qc.GradeRequired as exc:   # Trial 22 Okt (F5) — grade wajib diisi petugas QC
            raise InspectionError(str(exc)) from exc
        # RINGKASAN, bukan sumber angka: disalin dari hasil pemanggilan di atas.
        patch.update({
            "points_snapshot": result.get("points"),
            # L05 LN-051/052 — kejadian per interval, form & versi aturan disalin ke baris (riwayat tidak berubah
            # walau roll diinspeksi ulang / aturan grade diganti).
            "defects": (result.get("roll") or {}).get("inspection", {}).get("defects", []),
            "inspect_form": (result.get("roll") or {}).get("inspection", {}).get("form"),
            "grade_rule": (result.get("roll") or {}).get("inspection", {}).get("rule"),
            "grade_before": result.get("grade_before", line.get("grade_before", "")),
            "grade_after": result.get("grade", ""),
            "gsm_actual": (result.get("roll") or {}).get("inspection", {}).get("gsm_actual"),
            "width_actual": (result.get("roll") or {}).get("inspection", {}).get("width_actual"),
        })
        if part != "qc":   # tahanan warna dan handfeel milik bagian MD Quality; hasil cacat tidak menyentuhnya
            patch.update({"hold": bool((result.get("hold") or {}).get("held")), "hold_reason": (result.get("hold") or {}).get("reason", "")})
        patch["stdrt"] = stdrt_points(result.get("points"), payload.get("inspect_length_yard"),
                                      patch.get("width_actual") or lebar_cm(line.get("width_standard")))
        warnings = list(result.get("qc_warnings") or [])
    else:
        # Baris retur: hasil disimpan di BARIS SPK; hasil per barang/roll tetap milik `sales_returns`.
        # 23 Okt — SPK retur pelanggan: baris per roll diisi form 4-point yang sama (grade, kondisi, qty aktual) TANPA
        # mengubah roll (masih milik pelanggan sampai restock karantina); MD Quality hanya warna/handfeel.
        if doc.get("kind") == KIND_RETURN_CUSTOMER and part != "md_quality":
            patch.update(await _inspect_return_roll(doc, line, payload, actor, part))
        elif doc.get("kind") == KIND_RETURN_CUSTOMER:   # RQC-T7 — MD Quality baris retur qc2: gerbang area QC & kunci
            from services import return_qc2_bandung as _rqb
            await _rqb.gate_md_quality(doc, line)
        if (mutu.get("color_result") or "sesuai") != "sesuai" and pol["color"] == "tahan":
            patch["hold"] = True
            patch["hold_reason"] = ("Warna beda dari sample yang di-ACC — barang ditahan "
                                    "sampai manajer memutuskan.")
            warnings.append(patch["hold_reason"])
        elif (mutu.get("handfeel_result") or "sesuai") != "sesuai" and pol["handfeel"] == "tahan":
            patch["hold"] = True
            patch["hold_reason"] = ("Handfeel beda dari sample yang di-ACC — barang ditahan "
                                    "sampai manajer memutuskan.")
            warnings.append(patch["hold_reason"])

    note_bits = [b for b in (
        f"warna {COLOR_RESULTS.get(mutu.get('color_result') or '', mutu.get('color_result') or '—')}",
        f"handfeel {HANDFEEL_RESULTS.get(mutu.get('handfeel_result') or '', mutu.get('handfeel_result') or '—')}",
        (f"grade {patch.get('grade_after')}" if patch.get("grade_after") else ""), catatan,
    ) if b]
    # P16f (QC-05) — tulis HANYA baris ini secara atomik (dulu seluruh array `lines` ditimpa dari
    # salinan basi → dua inspector bersamaan saling menghapus hasil). Status dicek ulang di filter.
    tulis = {**patch, **ikut}
    tulis.update(hb.arsip(line, tulis, part, actor.get("name", "")))
    sets = {f"lines.$[l].{k}": v for k, v in tulis.items()}
    sets["updated_at"] = now_iso()
    if not doc.get("started_at"):
        sets["started_at"] = now_iso()
    if doc.get("status") in (STATUS_DRAFT, STATUS_ASSIGNED) and part != "md_quality":
        # FIX-10 — status berganti lewat tabel `inspection_state` (CAS status persis seperti dibaca + riwayat status),
        # terpisah dari tulisan baris: pemeriksa kedua yang bersamaan tidak membuat riwayat ganda.
        _ist.check("inspect_line", doc["status"], STATUS_IN_PROGRESS)
        await pintu_status.tulis(
            COLL, {"id": doc["id"], "status": doc["status"]},
            {"$set": {"status": STATUS_IN_PROGRESS, "updated_at": now_iso()},
             "$push": {"status_history": _ist.history_entry(STATUS_IN_PROGRESS, actor.get("name", ""),
                                                            "baris pertama diperiksa", "inspect_line",
                                                            doc["status"])}})
    res = await db[COLL].update_one(
        {"id": doc["id"], "status": {"$in": list(allowed)}},
        {"$set": sets, "$push": {"history": timeline_entry(
            "line_inspected", f"Baris {line.get('roll_no') or line.get('sku') or '—'} diperiksa",
            actor.get("name", ""), " · ".join(note_bits))}},
        array_filters=[{"l.id": line_id}])
    if not res.matched_count:
        raise InspectionError("Inspeksi ini baru saja ditutup/diubah orang lain. Muat ulang layar.")
    out = await _ringkas(doc["id"])
    if "qc2" in patch:   # RQC-T7 — tahap barang retur qc2 (`qc_done`) mengikuti baris SPK yang baru ditulis
        from services.return_qc2_flow import refresh_goods_stage
        await refresh_goods_stage(doc.get("ref_doc_id") or "")
    out["warnings"] = warnings
    return out


RETURN_CONDITIONS = ("ok", "minor", "damaged")


async def close_unneeded_return_spk(return_id: str, actor: Dict[str, Any], reason: str) -> Optional[Dict[str, Any]]:
    """UAT 23 Okt — SPK QC retur yang lahir otomatis saat ACC tetapi tidak lagi diperlukan (retur diselesaikan diskon
    dari foto, barang tidak kembali) DITUTUP dengan alasan — dulu menggantung sebagai Draf di papan QC.
    Hanya SPK yang belum ada satu baris pun diperiksa."""
    ref = await spk_for_ref(KIND_RETURN_CUSTOMER, return_id, OPEN_STATUSES)
    doc = await db[COLL].find_one({"id": ref["id"]}, {"_id": 0}) if ref else None
    if not doc or any(ln.get("inspected_at") for ln in doc.get("lines") or []):
        return None
    return await _save(doc, "closed", "Ditutup — QC tidak diperlukan", actor, reason,
                       status=STATUS_CLOSED, closed_reason=reason, closed_at=now_iso())


async def _inspect_return_roll(doc: Dict[str, Any], line: Dict[str, Any], payload: Dict[str, Any],
                               actor: Dict[str, Any], part: str) -> Dict[str, Any]:
    """23 Okt — isi satu baris SPK retur pelanggan dengan form 4-point yang sama (cacat per interval, poin, grade
    DIISI PETUGAS, gramasi/lebar) + kondisi & qty aktual. Pagar: retur sudah disetujui & belum diselesaikan,
    roll masih termasuk klaim, dan barangnya SUDAH diterima gudang (F-12, per roll)."""
    from services import qc_inspection_service as qc
    from services import return_journey_service as _journey
    from services import return_qc2_bandung as _rqb   # RQC-T7 — SPK retur qc2 (gerbang area QC, isian qc2)
    ret = await db.sales_returns.find_one({"id": doc.get("ref_doc_id")}, {"_id": 0})
    if not ret:
        raise InspectionError("Dokumen retur SPK ini tidak ditemukan.")
    qc2 = _rqb.is_qc2(ret)
    if qc2:   # RQC-T7 — status qc2 + roll di area QC (409 BELUM_TIBA_DI_QC / ROLL_TIDAK_KEMBALI), bukan gerbang lama
        await _rqb.gate_line(ret, line)
    elif ret.get("status") not in ("approved", "inspecting"):
        raise InspectionError(f"Retur {ret.get('number', '')} berstatus '{ret.get('status')}' — QC retur hanya sesudah "
                              "retur disetujui dan sebelum diinspeksi selesai.")
    rid = line.get("roll_id") or ""
    if rid and not qc2:
        if rid not in {r for it in ret.get("items") or [] for r in (it.get("roll_ids") or [])}:
            raise InspectionError("Roll ini sudah tidak termasuk klaim retur (ditolak) — muat ulang SPK.")
        why = _journey.roll_not_ready_for_qc(ret, rid)
        if why:
            raise InspectionError(why)
    elif not qc2:
        try:
            _journey.assert_ready_for_qc(ret)
        except ValueError as exc:
            raise InspectionError(str(exc)) from exc
    titik = await qc.interval_rules(ret.get("entity_id"))   # KF-T7 — lembar inspeksi PT retur
    try:
        defects = qc.normalize_interval_defects(payload.get("defects") or [], payload.get("inspect_length_yard"),
                                                **titik, panjang=qc.panjang_yard(line.get("quantity"), line.get("unit")))
    except qc.IntervalError as exc:
        raise InspectionError(str(exc)) from exc
    points = qc.compute_points(defects)
    th = await qc.grade_thresholds(ret.get("entity_id"))
    grade_in = str(payload.get("grade") or "").strip()
    if grade_in:
        from services import grade_service as _gs
        try:
            grade = _gs.normalize_or_raise(grade_in, "Grade QC retur")
        except Exception as exc:  # noqa: BLE001
            raise InspectionError(str(exc)) from exc
    elif await qc.grade_auto(ret.get("entity_id")):
        grade = qc.grade_from_points(points, th)
    else:
        raise InspectionError(f"Pilih grade {line.get('roll_no') or 'barang'} — grade ditentukan petugas QC dari total "
                              f"poin ({points:g} poin); sistem tidak mengisi grade otomatis.")
    cond = str(payload.get("condition") or (line.get("claim") or {}).get("condition") or "ok").strip().lower()
    if cond not in RETURN_CONDITIONS:
        raise InspectionError("Kondisi harus salah satu: Baik, Cacat ringan, Rusak.")
    actual = payload.get("actual_qty")
    actual = round(float(actual), 2) if actual not in (None, "") else float(line.get("quantity") or 0)
    if actual < 0:
        raise InspectionError("Qty aktual tidak boleh negatif.")
    extras = _rqb.validate_line_extras({**payload, "grade": grade}, actual) if qc2 else None   # RQC-T7 — baris `qc2`
    if ret.get("status") == "approved" and not qc2:   # RQC-T7 — qc2: status retur tidak berubah
        from services import return_service as _ret
        await _ret.mark_inspecting(ret["id"], actor.get("name", ""))
    num = lambda v: (float(v) if v not in (None, "") else None)  # noqa: E731
    return {
        "defects": defects, "points_snapshot": points, "grade_after": grade, "condition": cond, "actual_qty": actual,
        "gsm_actual": num(payload.get("gsm_actual")), "width_actual": num(payload.get("width_actual")),
        "inspect_form": {"inspect_length_yard": num(payload.get("inspect_length_yard")),
                         "interval_yard": titik["interval_yard"],
                         "intervals": qc.interval_count(payload.get("inspect_length_yard"), **titik)},
        "grade_rule": {"version": qc.RULE_VERSION, "status": qc.RULE_STATUS,
                       "grade_source": "user" if grade_in else "system_suggestion",
                       "suggested_grade": qc.grade_from_points(points, th), "thresholds": th},
        "stdrt": stdrt_points(points, payload.get("inspect_length_yard"),
                              num(payload.get("width_actual")) or lebar_cm(line.get("width_standard"))),
        **({"qc2": extras} if qc2 else {}),
    }


async def _release_quarantine(doc: Dict[str, Any], dec: str, note: str, actor: Dict[str, Any],
                              reject_disposition: str, rejected_roll_ids: Optional[List[str]],
                              return_remedy: str = "", return_remedy_reason: str = "") -> Optional[Dict[str, Any]]:
    """F-14 (uji pra-UAT 2026-10-21, keputusan owner Q-03a) — SATU keputusan: menutup SPK penerimaan PO
    sekaligus memutus karantina tugas penerimaannya (roll diterima → tersedia, ditolak → retur supplier/rusak)
    lewat mesin yang sama dengan antrean karantina (`qc_service.process_qc_decision`).
    None bila tidak ada karantina yang menunggu (tugas sudah diputus lewat jalur lama / tanpa tugas)."""
    task = await db.wms_tasks.find_one({"id": doc.get("task_id")}, {"_id": 0})
    if not task or task.get("status") != "qc_pending":
        return None
    from services import qc_service
    from services.roll_hold_service import HOLD_STATUS
    qrolls = await qc_service.get_quarantine_rolls(task["id"])
    # FIX-3a (B2a FLW-IN-03, keputusan D3) — roll yang DITAHAN saat karantina tetap ditahan (tidak ikut "terima"),
    # tetapi BOLEH ditolak lewat "Diterima sebagian"/"Ditolak". Dulu: 400 "lepas tahanan dulu" untuk seluruh SPK.
    held_docs = await db.inventory_rolls.find({"qc_task_id": task["id"], "status": HOLD_STATUS,
                                               "length_remaining": {"$gt": 0}}, {"_id": 0}).to_list(None)
    held_ids = {r["id"] for r in held_docs}
    if not qrolls and not held_docs:
        return None
    lines = {ln.get("roll_id"): ln for ln in (doc.get("lines") or []) if ln.get("roll_id")}
    ids = [r["id"] for r in qrolls]
    all_ids = set(ids) | held_ids
    if all_ids - set(lines):   # masuk karantina sesudah keputusan ini mulai diperiksa
        await _wajib_semua_roll(await _load(doc["id"]), actor)
        raise InspectionError(f"Daftar roll di SPK {doc.get('number', '')} baru saja bertambah. Muat ulang, periksa rollnya, lalu putuskan lagi.")
    marked = {rid for rid, ln in lines.items() if ln.get("decision") == "tolak"} & all_ids
    if dec == "tolak":
        rejected = set(all_ids)
    elif dec == "terima_sebagian":
        rejected = set(rejected_roll_ids or []) | marked
        unknown = rejected - all_ids
        if unknown:
            raise InspectionError("Roll yang ditandai tolak tidak ada di karantina tugas ini — muat ulang SPK.")
        if not rejected or rejected == all_ids:
            raise InspectionError("Diterima sebagian: tandai roll yang DITOLAK (minimal satu, tidak semuanya).")
    else:
        if marked:
            nos = ", ".join(str(lines[r].get("roll_no") or r) for r in sorted(marked))
            raise InspectionError(f"Baris {nos} ditandai tolak — pilih keputusan 'Diterima sebagian' atau 'Ditolak'.")
        rejected = set()
    accepted = [rid for rid in ids if rid not in rejected]
    held_rejected = sorted(rejected & held_ids)
    if not ids and not held_rejected:
        # D3 — hanya roll DITAHAN yang tersisa & tidak ada yang ditolak: SPK boleh ditutup, roll tetap ditahan dan tugas
        # tetap menunggu QC (diputus sesudah tahanan dilepas). Tidak ada mutasi stok.
        nos = [r.get("roll_no") or r["id"] for r in held_docs]
        return {"task_id": task["id"], "accepted_qty": 0.0, "rejected_qty": 0.0, "task_status": task.get("status"),
                "held_rolls_kept": nos, "at": now_iso(), "by": actor.get("name", ""),
                "warnings": [f"{len(nos)} roll sedang DITAHAN ({', '.join(nos[:6])}) — tetap ditahan; putuskan sesudah "
                             "tahanan dilepas."]}
    length = {r["id"]: float(r.get("length_remaining") or 0) for r in qrolls + held_docs}
    acc_qty = round(sum(length[r] for r in accepted), 2)
    rej_qty = round(sum(length[r] for r in rejected), 2)
    disp = (reject_disposition or "").strip().lower()
    if rej_qty > 0.01 and disp not in ("damaged", "return"):
        raise InspectionError("Pilih tindakan untuk roll yang ditolak: retur ke supplier (Nota Debit) atau barang rusak.")
    from services import grade_service
    grades: Dict[str, str] = {}
    by_id = {r["id"]: r for r in qrolls + held_docs}
    for rid in accepted:
        g = (lines.get(rid) or {}).get("grade_after") or by_id[rid].get("grade") or "A"
        try:
            grades[rid] = grade_service.normalize_or_raise(g, "Grade")
        except Exception:  # noqa: BLE001 — PP-17: grade lama yang sudah nonaktif tetap seperti di rollnya, tidak diam-diam menjadi A
            continue
    reason = note or f"SPK {doc.get('number', '')}: {DECISIONS.get(dec, dec)}"
    try:
        res = await qc_service.process_qc_decision(
            task, acc_qty, rej_qty, disp, reason, actor, accept_grade="",
            roll_order=accepted + [r for r in ids if r in rejected] + held_rejected, roll_grades=grades,
            reject_held_roll_ids=held_rejected,
            return_remedy=return_remedy, return_remedy_reason=return_remedy_reason)
    except ValueError as exc:
        raise InspectionError(str(exc)) from exc
    # UAT 24 Okt (P11.3) — roll yang diterima TANPA dicek MD Quality ditandai "lolos lewat sampling" (dulu tidak bisa
    # dibedakan dari roll yang memang dicek & lolos).
    if doc.get("md_only"):
        checked_ids = {rid for rid, ln in lines.items() if ln.get("md_quality_at")}
        lewat = [rid for rid in accepted if rid not in checked_ids]
        if lewat:
            await db.inventory_rolls.update_many(
                {"id": {"$in": lewat}, "md_quality_checked": {"$ne": True}},
                {"$set": {"md_quality_via_sampling": {"spk": doc.get("number", ""), "spk_id": doc.get("id", ""),
                                                      "checked": len(checked_ids), "total": len(ids),
                                                      "at": now_iso()}}})
    # Trial 22 Okt (E9) — roll yang GAGAL di SPK QC 4-point saat masih karantina langsung DITAHAN begitu karantinanya dilepas:
    # tahanannya sudah tercatat di roll, jadi `roll_state.transition` mendaratkannya di `blocked`.
    return {"task_id": task["id"], "accepted_qty": res.get("accepted_qty", 0.0), "rejected_qty": res.get("rejected_qty", 0.0),
            "reject_disposition": res.get("reject_disposition"), "purchase_return": res.get("purchase_return"),
            "task_status": res.get("task_status"), "rejected_roll_ids": sorted(rejected), "at": now_iso(),
            "by": actor.get("name", ""),
            **({"held_rolls_kept": res["held_rolls_kept"], "warnings": res.get("warnings") or []}
               if res.get("held_rolls_kept") else {}),
            **({"varian_grade_peringatan": res["varian_grade_peringatan"]} if res.get("varian_grade_peringatan") else {})}


async def finish(ins_id: str, decision: str, remark: str,
                 actor: Dict[str, Any], reject_disposition: str = "",
                 rejected_roll_ids: Optional[List[str]] = None,
                 return_remedy: str = "", return_remedy_reason: str = "") -> Dict[str, Any]:
    """Tutup inspeksi dengan KEPUTUSAN. `tolak` wajib ber-alasan (tersimpan di dokumen).
    F-14 — SPK penerimaan PO: keputusan ini sekaligus memutus karantina (`_release_quarantine`)."""
    doc = await _load(ins_id)
    if doc.get("kind") == KIND_SALES_ORDER:   # GQ-1 — putusan per roll, tahanan, ganti roll, dan SPK gantinya: satu pintu
        from services import qc_pesanan
        return await qc_pesanan.putuskan(ins_id, decision, remark, actor)
    from services import return_qc2_bandung as _rqb   # RQC-T7 — SPK retur qc2: tutup tanpa mengubah status retur
    qc2_ret = await _rqb.spk_return(doc)
    if qc2_ret and _rqb.nothing_to_qc(qc2_ret, doc.get("lines") or []):   # tak ada roll tersisa → "tidak diperlukan"
        _assert_status(doc, OPEN_STATUSES, "ditutup")
        out = await _save(doc, "closed", "Ditutup — QC tidak diperlukan", actor, _rqb.ALASAN_TANPA_ROLL,
                          status=STATUS_CLOSED, closed_reason=_rqb.ALASAN_TANPA_ROLL, closed_at=now_iso())
        out["qc2_summary"] = await _rqb.after_spk_finish(qc2_ret, out, actor)
        return out
    _assert_status(doc, (STATUS_ASSIGNED, STATUS_IN_PROGRESS), "ditutup")
    dec = str(decision or "").strip().lower()
    if dec not in DECISIONS:
        raise InspectionError(f"Keputusan harus salah satu: {', '.join(DECISIONS)}.")
    note = (remark or "").strip()
    min_reason = await min_reason_len()   # KF-T7
    if dec == "tolak" and len(note) < min_reason:
        raise InspectionError(
            "Menolak hasil inspeksi WAJIB ber-alasan — tulis satu kalimat utuh "
            f"(minimal {min_reason} huruf). Alasan ini dibaca supplier/mitra dan "
            "menjadi dasar klaim, jadi “jelek” tidak cukup.")
    await _wajib_semua_roll(doc, actor)   # sebelum tulisan apa pun
    lines = doc.get("lines") or []
    if lines and not any(ln.get("inspected_at") for ln in lines):
        raise InspectionError(
            "Belum ada satu baris pun yang diperiksa — keputusan tanpa pemeriksaan "
            "membuat tanggalnya jadi bukti palsu.")
    if doc.get("kind") == KIND_RETURN_CUSTOMER:   # PP-02 — sebelum tulisan apa pun
        from services import return_evidence_service as _bukti
        try:
            await _bukti.pastikan_bukti_inspeksi(doc)
        except ValueError as exc:
            raise InspectionError(str(exc)) from exc
    if doc.get("kind") == KIND_RANDOM_CHECK and any(not ln.get("qc_at") for ln in lines):
        raise InspectionError("Random check: periksa SEMUA roll dulu — roll yang belum dicek tetap ditahan.")
    # UAT 24 Okt (P11.2/P11.3) — sampling: MD Quality & QC 4-point cukup memeriksa sebagian roll sesuai pengaturan
    # (`qc.md_sampling_*` / `qc.sampling_*`). Dulu QC 4-point dipaksa SEMUA roll.
    rule = await sampling_rule(doc)
    if rule["part"] and rule["checked"] < rule["required"]:
        apa = "dicek MD Quality" if rule["part"] == "md_quality" else "diperiksa QC 4-point"
        raise InspectionError(
            f"Baru {rule['checked']} dari {rule['total']} roll {apa} — wajib minimal {rule['required']} roll "
            f"(sampling {rule['pct']}%, minimal {rule['min']} roll) sebelum SPK ditutup.")
    # B1 (keputusan pemilik 26 Okt 2026) — "Diterima seluruhnya" padahal masih ada roll ditahan/gagal QC: bawaan
    # PERINGATAN (layar meminta konfirmasi; jumlahnya dicatat di dokumen), setelan `qc.accept_all_with_hold_action`
    # = "blokir" → ditolak di sini. Dicek SEBELUM perubahan apa pun pada dokumen/stok.
    if dec == "terima_sebagian" and doc.get("kind") == KIND_QC_4POINT:
        # FIX-3a (B2a FLW-IN-12) — "Diterima sebagian" padahal SEMUA baris yang diperiksa ditolak = penolakan.
        checked = [ln for ln in lines if ln.get("roll_id") and (ln.get("qc_at") or ln.get("inspected_at"))]
        if checked and all(str(ln.get("decision") or "") == "tolak" for ln in checked):
            raise InspectionError("Diterima sebagian: semua roll yang diperiksa ditolak — pilih keputusan 'Ditolak'.")
    held: List[Dict[str, Any]] = []
    if dec == "terima":
        keep_lines = ([ln for ln in lines if ln.get("qc_at") or not ln.get("roll_id")]
                      if doc.get("kind") == KIND_QC_4POINT else lines)
        held = await held_rolls({**doc, "lines": keep_lines})
        if held and await accept_all_hold_action(doc.get("entity_id") or "") == "blokir":
            nos = ", ".join(h["roll_no"] or "—" for h in held[:6]) + (" …" if len(held) > 6 else "")
            raise InspectionError(
                f"{len(held)} roll masih ditahan/gagal QC ({nos}) — keputusan 'Diterima seluruhnya' diblokir "
                "pengaturan QC. Pilih 'Diterima sebagian' atau 'Ditolak', atau lepas/tolak tahanannya dulu.")
    if doc.get("kind") in RECEIPT_QC_KINDS and doc.get("task_id"):   # BSK-T5 — gerbang BS dari PO (spec §7.3) SEBELUM
        from services import bs_po                                     # tulisan apa pun; alasan = catatan pengguna
        await bs_po.gerbang_spk(doc, dec, note, rejected_roll_ids, actor)
    if doc.get("kind") == KIND_QC_4POINT and rule["checked"] < rule["total"]:
        # Roll yang TIDAK diperiksa dikeluarkan dari SPK (tetap "belum 4-point"), bukan diluluskan.
        for ln in [x for x in lines if x.get("roll_id") and not x.get("qc_at")]:   # satu per satu, hanya yang masih belum diperiksa
            await db[COLL].update_one(
                {**_ist.cas_filter(doc["id"], "finish"), "lines": {"$elemMatch": {"id": ln["id"], "qc_at": {"$in": [None, ""]}}}},
                {"$pull": {"lines": {"id": ln["id"]}}, "$push": {"excluded_lines": {
                    **ln, "excluded_at": now_iso(), "excluded_reason": "tidak diperiksa (sampling)"}}, "$set": {"updated_at": now_iso()}})
        doc = await _load(ins_id)
        lines = doc.get("lines") or []
    ret_live = None
    if qc2_ret:   # RQC-T7 — roll wajib = ditunggu − hilang/dikembalikan; `ret_live` tetap None → tanpa tulis balik lama
        _rqb.assert_finish_ready(qc2_ret, lines)
    elif doc.get("kind") == KIND_RETURN_CUSTOMER and doc.get("ref_doc_id"):
        ret_live = await db.sales_returns.find_one({"id": doc["ref_doc_id"]}, {"_id": 0, "status": 1, "items": 1})
        if ret_live and ret_live.get("status") in ("approved", "inspecting"):
            claimed = {r for it in ret_live.get("items") or [] for r in (it.get("roll_ids") or [])}
            todo = [ln.get("roll_no") or ln.get("sku") or "—" for ln in lines
                    if (ln.get("roll_id") in claimed or not ln.get("roll_id")) and not ln.get("grade_after")]
            if todo:
                raise InspectionError(f"Periksa SEMUA roll retur dulu (grade belum diisi: {', '.join(todo[:6])}"
                                      f"{' …' if len(todo) > 6 else ''}).")
    qres = None
    if doc.get("kind") in RECEIPT_QC_KINDS and doc.get("task_id"):
        # Karantina diputus DULU: bila gagal (roll ditahan, cakupan belum terpenuhi, …) SPK tetap terbuka —
        # tidak ada lagi "SPK ditutup terima tetapi roll masih karantina" (F-14).
        qres = await _release_quarantine(doc, dec, note, actor, reject_disposition, rejected_roll_ids,
                                         return_remedy, return_remedy_reason)
    extra = {"quarantine_result": qres} if qres else {}
    if held:   # B1 — peringatan diterima: jejaknya tinggal di dokumen & riwayat.
        extra["accepted_with_held_rolls"] = [{"roll_no": h["roll_no"], "reason": h["reason"]} for h in held]
    label = f"Keputusan: {DECISIONS[dec]}" + (f" — {len(held)} roll tetap ditahan" if held else "")
    out = await _save(doc, "finished", label, actor, note,
                      status=STATUS_DONE, decision=dec, decision_label=DECISIONS[dec],
                      remark=note, reject_reason=(note if dec == "tolak" else ""),
                      finished_at=now_iso(),
                      decided_by=actor.get("name", ""), decided_at=now_iso(), **extra)
    if doc.get("kind") == KIND_RANDOM_CHECK:
        await _close_random_check(out, dec, actor)
        out = safe_doc(await db[COLL].find_one({"id": doc["id"]}, {"_id": 0}))
    if doc.get("kind") == KIND_QC_4POINT:
        await _close_qc_4point(out, dec, actor)
        out = safe_doc(await db[COLL].find_one({"id": doc["id"]}, {"_id": 0}))
        # FIX-3a (B2a FLW-IN-12) — draf PA "ke gedung inspeksi" untuk roll SPK ini dilepas lebih dulu (pemeriksaan sudah
        # diputus); roll yang lulus lalu mendapat draf simpan di bawah, roll gagal tetap ditahan.
        from services import putaway_draft_service as _pds
        out["inspection_drafts_released"] = await _pds.release_inspection_drafts(
            [ln.get("roll_id") for ln in (doc.get("lines") or []) + (doc.get("excluded_lines") or []) if ln.get("roll_id")],
            f"SPK QC 4-point {doc.get('number', '')} sudah ditutup", actor.get("name", ""))
        # PREP-C (K-GDG-04/10) — inspeksi selesai: roll yang lulus (mis. di gedung inspeksi) disiapkan draf putaway
        # ke gudang simpan; roll gagal sudah DITAHAN sehingga dilewati. Best-effort, idempoten per SPK.
        from services import inbound_qc_common as _iqc
        out["putaway_draft"] = await _iqc.auto_draft_after_release(
            [ln.get("roll_id") for ln in out.get("lines") or [] if ln.get("roll_id")],
            {"type": "inspection_close", "id": doc["id"], "number": doc.get("number", "")}, actor.get("name", ""))
    # FASE I.F — `sales_returns.inspect_done_at` DITURUNKAN dari sini, tidak pernah
    # diketik: dua tanggal "inspeksi selesai" yang bisa berbeda adalah kelas bug
    # yang paling sering menipu di repo ini.
    # L05 LN-050-T02 — SPK PENGGANTI tidak boleh menandai barang retur sudah diinspeksi.
    if doc.get("ref_doc_type") == "sales_return" and doc.get("ref_doc_id") and doc.get("kind") == KIND_RETURN_CUSTOMER:
        from services import return_service as _ret
        if ret_live and ret_live.get("status") in ("approved", "inspecting"):
            # 23 Okt — hasil per roll dari SPK menjadi hasil inspeksi retur (status → Diinspeksi).
            try:
                await _ret.complete_inspection_from_spk(doc["ref_doc_id"], out.get("lines") or [],
                                                        actor.get("name", ""), note)
            except ValueError as exc:
                logger.warning("[inspection.finish] hasil SPK %s belum bisa ditulis ke retur: %s", doc.get("number"), exc)
                await db[COLL].update_one({"id": doc["id"]}, {"$set": {"return_writeback_error": str(exc)[:300]}})
        await _ret.mark_inspected_by_document(doc["ref_doc_id"],
                                              out.get("finished_at", ""))
    if qc2_ret:   # RQC-T7 — ringkasan QC + tahap barang (bukan `complete_inspection_from_spk`)
        out["qc2_summary"] = await _rqb.after_spk_finish(qc2_ret, out, actor)
    return out


# ═══════════════════════════════════════════════════════════════════════════════
#  P05 IMP-16 — Random check QC atas roll di stok
# ═══════════════════════════════════════════════════════════════════════════════


@hak_roll.fakta_sekali()   # G5-B — banyak roll, satu kabar ke salesnya
async def create_random_check(payload: Dict[str, Any], actor: Dict[str, Any], entity_id: str, *,
                              pt_boleh: Optional[List[str]] = None,
                              gudang_boleh: Optional[List[str]] = None) -> Dict[str, Any]:
    """Ambil N roll Tersedia secara acak dari satu gudang, TAHAN selama dicek, terbitkan SPK.

    `pt_boleh` (G3-A, orang gudang) = roll PT mana pun di daftar ini ikut diundi; SPK terbit satu per PT pemilik (jawaban
    = SPK pertama + `pecahan`). `gudang_boleh` = gudang tempat kerjanya (None = semua)."""
    from services import roll_hold_service as rh
    if pt_boleh is None and (not entity_id or entity_id == "all"):
        raise InspectionError("Pilih satu badan usaha dulu — random check milik satu badan usaha.")
    scan = str(payload.get("scan_code") or "").strip()
    if scan:   # L05 LN-050-T03 — random dimulai dari SCAN roll fisik: identitas & lokasi dari hasil scan sah
        tag = await db.rfid_tags.find_one({"epc": scan.upper(), "status": {"$ne": "void"}}, {"_id": 0, "roll_id": 1})
        q = {"id": tag["roll_id"]} if tag and tag.get("roll_id") else {"$or": [{"roll_no": scan}, {"id": scan}]}
        roll = await db.inventory_rolls.find_one(q, {"_id": 0})
        if not roll:
            raise InspectionError(f"Kode '{scan}' tidak dikenali sebagai roll.")
        if roll.get("owner_entity_id") not in (pt_boleh or [entity_id]) or (
                gudang_boleh is not None and roll.get("warehouse_id") not in gudang_boleh):
            raise InspectionError("Roll hasil scan di luar badan usaha/cakupan Anda — tidak bisa di-random check.")
        if roll.get("status") != "available" or roll.get("earmarked_for"):
            sebab = ("sudah dipesan pelanggan" if roll.get("earmarked_for") else "sedang ditahan" if (roll.get("hold") or {}).get("held") or roll.get("status") == "blocked"
                     else "masih menunggu periksa mutu" if roll.get("status") == "quarantine" else "tidak ada di stok yang tersedia")
            raise InspectionError(f"Roll {roll.get('roll_no')} {sebab}, jadi belum bisa diperiksa acak.")
        payload = {**payload, "warehouse_id": roll["warehouse_id"], "count": 1, "product_id": roll["product_id"],
                   "_roll_id": roll["id"]}
    wh_id = str(payload.get("warehouse_id") or "").strip()
    if not wh_id:
        raise InspectionError("Pilih gudang yang mau di-random check.")
    count = max(1, min(int(payload.get("count") or 3), 30))
    flt: Dict[str, Any] = {"warehouse_id": wh_id, "status": "available",
                           "owner_entity_id": {"$in": list(pt_boleh)} if pt_boleh else entity_id,
                           "earmarked_for": {"$in": [None, ""]}}
    if payload.get("product_id"):
        flt["product_id"] = str(payload["product_id"])
    if payload.get("_roll_id"):
        flt["id"] = payload["_roll_id"]
    picked = await db.inventory_rolls.aggregate(
        [{"$match": flt}, {"$sample": {"size": count}}, {"$project": {"_id": 0}}]).to_list(count)
    if not picked:
        raise InspectionError("Tidak ada roll bebas di gudang itu yang bisa dicek acak.")
    from services.lingkup_gudang import pisah_per_pt
    for pt in pisah_per_pt(picked):   # G3-A — petugasnya diperiksa untuk semua PT dulu, sebelum satu roll pun ditahan
        await _resolve_assignee(str(payload.get("assigned_to") or actor.get("id") or ""), pt)
    held: List[Dict[str, Any]] = []
    for r in picked:
        try:
            held.append(await rh.hold_roll(r, f"{RANDOM_CHECK_HOLD_PREFIX} — ditahan selama dicek", actor, rh.ACAK))
        except ValueError:
            continue
    if not held:
        raise InspectionError("Roll terpilih berubah status bersamaan — coba lagi.")
    docs: List[Dict[str, Any]] = []
    per_pt = list(pisah_per_pt(held).items())
    try:
        for pt, rolls in per_pt:
            docs.append(await _spk_random_check(rolls, pt, wh_id, scan, payload, actor))
    except Exception as exc:
        for _pt, rolls in per_pt[len(docs):]:   # roll tanpa SPK tidak ditinggal tertahan
            for r in rolls:
                try:
                    await rh.lepas(r["id"], [rh.ACAK], "SPK cek acak gagal dibuat, tahanan dilepas", actor)
                except ValueError as galat:
                    logger.warning("[inspection.random] tahanan roll %s belum lepas: %s", r.get("roll_no"), galat)
        if docs:
            raise InspectionError(f"SPK {', '.join(d['number'] for d in docs)} sudah terbit, tetapi SPK untuk PT berikutnya "
                                  f"gagal dibuat: {exc}. Rollnya sudah dilepas; ulangi untuk barang PT itu.") from exc
        raise
    return {**docs[0], **({"pecahan": [{k: d.get(k) for k in ("id", "number", "entity_id")} for d in docs]}
                          if len(docs) > 1 else {})}


async def _spk_random_check(held: List[Dict[str, Any]], entity_id: str, wh_id: str, scan: str, payload: Dict[str, Any],
                            actor: Dict[str, Any]) -> Dict[str, Any]:
    """SPK cek acak satu PT atas roll yang sudah ditahan."""
    wh = await db.warehouses.find_one({"id": wh_id}, {"_id": 0, "name": 1, "code": 1}) or {}
    assigned = await _resolve_assignee(str(payload.get("assigned_to") or actor.get("id") or ""), entity_id)
    doc = await _new_doc(kind=KIND_RANDOM_CHECK, entity_id=entity_id, actor=actor,
                         ref_doc_type="warehouse", ref_doc_id=wh_id,
                         ref_doc_number=wh.get("code") or wh.get("name", ""),
                         lines=await _lines_from_rolls(held), assigned=assigned,
                         remark=str(payload.get("remark") or "") or
                         (f"Random check dari scan {scan} — roll DITAHAN sampai SPK diputuskan." if scan else
                          f"Random check {len(held)} roll — roll DITAHAN sampai SPK diputuskan."))
    await db.inventory_rolls.update_many({"id": {"$in": [r["id"] for r in held]}},
                                         {"$set": {"random_check_id": doc["id"]}})
    return doc


@hak_roll.fakta_sekali()   # G5-B — banyak roll, satu kabar ke salesnya
async def _close_random_check(doc: Dict[str, Any], dec: str, actor: Dict[str, Any]) -> None:
    """Roll lulus dilepas dari tahanan periksa acaknya; roll gagal (baris `tolak` / keputusan `tolak`) tetap ditahan. Tahanan
    pihak lain di roll yang sama tidak ikut lepas. Grade hasil 4-point sudah ditulis `grade_service` saat baris diperiksa."""
    from services import roll_hold_service as rh
    note = f"Random check {doc.get('number', '')} lulus — {DECISIONS.get(dec, dec)}"
    lulus = 0
    for ln in (doc.get("lines") or []):
        failed = dec == "tolak" or str(ln.get("decision") or "") == "tolak"
        masih = failed
        if ln.get("roll_id") and not failed:
            try:
                masih = rh.ACAK in rh.aktif(await rh.lepas(ln["roll_id"], [rh.ACAK], note, actor))
            except ValueError as exc:
                logger.warning("[inspection.random] tahanan roll %s belum lepas: %s", ln.get("roll_no"), exc)
                masih = True
        lulus += not failed
        await _set_baris(doc["id"], "close_lines", ln["id"], {
            "hold": masih, "hold_reason": "Random check GAGAL — roll tetap ditahan." if failed else ln.get("hold_reason", ""),
            "random_check_result": "gagal" if failed else "lulus"})
    await _save(doc, "random_check_closed",
                f"Random check ditutup: {lulus} lulus, {len(doc.get('lines') or []) - lulus} gagal", actor)


async def create_qc_4point(payload: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """Trial 22 Okt (E9) — SPK QC 4-point tersendiri, kapan saja: roll dari SPK MD Quality (`inspection_id`), dari tugas
    penerimaan (`task_id`), atau daftar roll (`roll_ids`). Tidak menahan roll saat dibuat (QC tidak menghambat alur);
    baris DITOLAK saat SPK ditutup → roll ditahan (`_close_qc_4point`)."""
    src_ins = str(payload.get("inspection_id") or "").strip()
    task_id = str(payload.get("task_id") or "").strip()
    roll_ids = [str(r) for r in payload.get("roll_ids") or [] if r]
    ref = ("", "", "")
    picked = set(roll_ids)
    if src_ins:
        src = await _load(src_ins)
        entity_id = src.get("entity_id") or entity_id
        roll_ids = [ln["roll_id"] for ln in src.get("lines") or [] if ln.get("roll_id")]
        ref = ("inspection", src["id"], src.get("number", ""))
    elif task_id:
        task = await db.wms_tasks.find_one({"id": task_id}, {"_id": 0, "id": 1, "po_number": 1, "entity_id": 1})
        if not task:
            raise InspectionError("Tugas penerimaan tidak ditemukan.")
        roll_ids = [r["id"] async for r in db.inventory_rolls.find({"qc_task_id": task_id}, {"_id": 0, "id": 1})]
        ref = ("", "", task.get("po_number", ""))
    if picked and (src_ins or task_id):
        # UAT 24 Okt (P11.2) — SPK 4-point boleh untuk SEBAGIAN roll kedatangan (dulu selalu semua).
        asing = picked - set(roll_ids)
        if asing:
            raise InspectionError("Ada roll pilihan yang bukan bagian dari SPK/kedatangan sumber — muat ulang.")
        roll_ids = [r for r in roll_ids if r in picked]
    if not entity_id or entity_id == "all":
        raise InspectionError("Pilih satu badan usaha dulu — SPK QC milik satu badan usaha.")
    rolls = await db.inventory_rolls.find({"id": {"$in": roll_ids}, "owner_entity_id": entity_id},
                                          {"_id": 0}).to_list(500)
    if not rolls:
        raise InspectionError("Tidak ada roll untuk diperiksa QC 4-point.")
    # G3-C — dua petugas menekan Periksa bersamaan (atau dari daftar yang belum dimuat ulang) mendapat SPK yang sama: satu roll
    # hanya ada di satu SPK 4 poin yang terbuka. Dijaga kunci pendek per PT, bukan indeks unik: data lama bisa sudah kembar.
    from services.kunci_pesanan import kunci_pesanan
    async with kunci_pesanan(f"spk_4poin:{entity_id}", "membuat SPK 4 poin", sebutan="SPK 4 poin badan usaha ini"):
        lama, rolls, lewat = await _spk_4poin_ada(rolls, task_id if payload.get("hanya_pertama") else "")
        if lama:
            return {**lama, "sudah_ada": True}
        assigned = await _resolve_assignee(str(payload.get("assigned_to") or actor.get("id") or ""), entity_id)
        catatan = str(payload.get("remark") or "") or (f"QC 4-point {len(rolls)} roll" + (f" dari {ref[2]}" if ref[2] else "")
                                                       + " — baris ditolak menahan roll.")
        doc = await _new_doc(kind=KIND_QC_4POINT, entity_id=entity_id, actor=actor,
                             ref_doc_type=ref[0], ref_doc_id=ref[1], ref_doc_number=ref[2],
                             lines=await _lines_from_rolls(rolls), assigned=assigned,
                             remark=catatan + (f" Roll lainnya sudah ada di {', '.join(lewat)}." if lewat else ""))
        await db[COLL].update_one({"id": doc["id"]}, {"$set": {"source_inspection_id": src_ins, "source_task_id": task_id}})
        return safe_doc(await db[COLL].find_one({"id": doc["id"]}, {"_id": 0}))


async def _spk_4poin_ada(rolls: List[Dict[str, Any]], tugas_pertama: str) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """→ (SPK 4 poin yang dipakai lagi atau None, roll yang belum punya SPK 4 poin terbuka, nomor SPK yang memegang sisanya).
    `tugas_pertama` = kedatangan yang hanya boleh dibuatkan SPK bila belum pernah punya (tombol Periksa di HP)."""
    if tugas_pertama:
        md = await db[COLL].distinct("id", {"task_id": tugas_pertama, "kind": {"$ne": KIND_QC_4POINT}})
        ada = (await spk_qc_kedatangan([tugas_pertama], {i: tugas_pertama for i in md})).get(tugas_pertama)
        if ada:
            return safe_doc(await db[COLL].find_one({"id": ada["id"]}, {"_id": 0})), [], []
    ids = {r["id"] for r in rolls}
    terbuka = await db[COLL].find({"kind": KIND_QC_4POINT, "status": {"$in": list(OPEN_STATUSES)}, "lines.roll_id": {"$in": list(ids)}},
                                  {"_id": 0}).sort("created_at", -1).to_list(None)
    milik = {d["id"]: ids & {ln.get("roll_id") for ln in d.get("lines") or []} for d in terbuka}
    sisa = [r for r in rolls if not any(r["id"] in m for m in milik.values())]
    if terbuka and not sisa:
        return safe_doc(max(terbuka, key=lambda d: (len(milik[d["id"]]), d.get("created_at") or ""))), [], []
    return None, sisa, [d.get("number", "") for d in terbuka]


async def spk_qc_kedatangan(task_ids: List[str], spk_md: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """G3-C — SPK QC 4 poin terbaru tiap kedatangan `{id tugas: SPK}`: dibuat dari tugasnya, atau dari SPK MD Quality tugas
    itu (`spk_md` = {id SPK: id tugas})."""
    out: Dict[str, Dict[str, Any]] = {}
    async for d in db[COLL].find({"kind": KIND_QC_4POINT, "$or": [{"source_task_id": {"$in": task_ids}}, {"source_inspection_id": {"$in": list(spk_md)}}]},
                                 {"_id": 0, "id": 1, "number": 1, "status": 1, "assigned_name": 1, "decision_label": 1, "summary": 1,
                                  "source_task_id": 1, "source_inspection_id": 1}).sort("created_at", 1):
        out[d.get("source_task_id") or spk_md.get(d.get("source_inspection_id") or "", "")] = d
    return out


@hak_roll.fakta_sekali()   # G5-B — banyak roll, satu kabar ke salesnya
async def _close_qc_4point(doc: Dict[str, Any], dec: str, actor: Dict[str, Any]) -> None:
    """Roll GAGAL (baris `tolak` / keputusan `tolak`) DITAHAN: tersedia atau disisihkan → ditahan sekarang; masih karantina →
    ditahan saat SPK MD Quality melepas karantina; dipegang pesanan → tahanannya dipasang dan pesanannya diurus
    (`roll_ditolak_pesanan`, G3-C putaran 5); sudah berangkat → sales dan MD Quality dikabari; status lain → ditandai gagal
    untuk diputus manual. Roll lulus tidak disentuh (grade 4-point sudah ditulis saat baris diperiksa)."""
    from services import roll_ditolak_pesanan as rdt
    from services import roll_hold_service as rh
    lulus, spk = 0, str(doc.get("number") or "")
    for ln in doc.get("lines") or []:
        failed = dec == "tolak" or str(ln.get("decision") or "") == "tolak"
        result = "lulus"
        roll = await db.inventory_rolls.find_one({"id": ln["roll_id"]}, {"_id": 0}) if failed and ln.get("roll_id") else None
        if roll and ln.get("hold") and rh.tahanan_spk(roll, spk):   # sudah ditahan sejak hasilnya disimpan: tidak dipasang ulang
            await _set_baris(doc["id"], "close_lines", ln["id"], {"qc4_result": ln.get("qc4_result") or "ditahan"})
            continue
        if roll and (oleh := _dilepas_orang(ln, roll, spk)):
            await _set_baris(doc["id"], "close_lines", ln["id"], {
                "hold": False, "qc4_result": f"gagal, tahanannya sudah dilepas {oleh[0]}: {oleh[1]}",
                "hold_released_by": oleh[0], "hold_released_at": ln.get("hold_released_at") or roll["hold"]["released_at"], "hold_release_reason": oleh[1]})
            continue
        if failed and ln.get("roll_id"):
            result = await rdt.tahan_gagal_qc(ln["roll_id"], ln.get("qc_remark") or ln.get("remark") or "", actor, spk)
        lulus += result == "lulus"
        await _set_baris(doc["id"], "close_lines", ln["id"], {"hold": failed, "qc4_result": result})
    await _save(doc, "qc4_closed", f"QC 4-point ditutup: {lulus} lulus, {len(doc.get('lines') or []) - lulus} gagal", actor)


async def reopen(ins_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    doc = await _load(ins_id)
    _assert_status(doc, (STATUS_DONE,), "dibuka kembali")
    if doc.get("kind") in (KIND_RANDOM_CHECK, KIND_QC_4POINT, KIND_SALES_ORDER):
        raise InspectionError("SPK QC yang sudah ditutup tidak bisa dibuka — buat SPK QC baru.")
    if doc.get("quarantine_result"):   # F-14 — stok sudah dilepas/diretur oleh keputusan SPK ini
        raise InspectionError(
            "Keputusan SPK ini sudah memutus karantina (stok diterima/ditolak) — tidak bisa dibuka kembali. "
            "Koreksi lewat retur pembelian atau penyesuaian stok.")
    why = (reason or "").strip()
    min_reason = await min_reason_len()   # KF-T7
    if len(why) < min_reason:
        raise InspectionError(
            "Membuka kembali inspeksi WAJIB ber-alasan — tulis satu kalimat utuh "
            f"(minimal {min_reason} huruf). Keputusan yang dianulir tanpa alasan "
            "menghapus jejak tanggung jawab.")
    out = await _save(doc, "reopened", "Dibuka kembali", actor, why,
                       status=STATUS_IN_PROGRESS, reopen_reason=why,
                       decision="", decision_label="", finished_at="",
                       # `reject_reason` IKUT dikosongkan — ia milik keputusan yang baru
                       # saja dianulir. Terukur 2026-08-23 di peramban: sesudah dibuka
                       # kembali, panel "ALASAN PENOLAKAN" tetap terpampang sementara
                       # kepala dokumen berkata "Belum diputuskan" — dua pernyataan yang
                       # bertentangan pada satu layar, dan pembaca tidak punya cara tahu
                       # mana yang berlaku. Alasannya TIDAK hilang: baris riwayat
                       # "Keputusan: Ditolak … — <alasan>" tetap ada selamanya.
                       reject_reason="")
    # IX-09 — proyeksi tonggak retur ikut dibatalkan: SPK dibuka lagi = belum selesai diperiksa.
    if doc.get("ref_doc_type") == "sales_return" and doc.get("ref_doc_id"):
        from services import return_service as _ret
        await _ret.unmark_inspected_by_document(doc["ref_doc_id"], why)
    return out


async def _may_release(actor: Dict[str, Any]) -> bool:
    """PR-T2 — lepas/tolak tahanan = izin `inspection.release` (dulu nama peran admin/manajer)."""
    from dependencies import has_permission
    return await has_permission(actor or {}, "inspection", "release")


async def _baris_ditahan(ins_id: str, line_id: str, reason: str, actor: Dict[str, Any], can_md_quality: bool, *,
                         tanpa_izin: str, tanpa_alasan: str) -> Tuple[Dict[str, Any], Dict[str, Any], str]:
    """(SPK, baris yang sedang ditahan, alasan) sesudah izin dan alasannya diperiksa: MD Quality (penerimaan PO/hasil makloon)
    atau pemegang izin melepas tahanan."""
    doc = await _load(ins_id)
    line = _line_of(doc, line_id)
    if not (can_md_quality and doc.get("kind") in MD_QUALITY_KINDS) and not await _may_release(actor):
        raise PermissionError(tanpa_izin)
    if not line.get("hold"):
        raise InspectionError("Baris ini tidak sedang ditahan.")
    why = (reason or "").strip()
    min_reason = await min_reason_len()   # KF-T7
    if len(why) < min_reason:
        raise InspectionError(tanpa_alasan.format(min=min_reason))
    return doc, line, why


async def catat_tahanan_lepas(roll_id: str, pemilik: Iterable[str], note: str, actor: Dict[str, Any], spk: str = "") -> None:
    """PP-06 (PG-317) — tahanan `pemilik` di roll ini sudah lepas, dari pintu mana pun (SPK, kartu roll, HP, selesai diperbaiki): baris SPK yang
    menahannya ikut tertulis lepas, jadi antrean "Barang ditahan" tidak menunggu roll yang sudah bebas. `spk` = hanya SPK itu."""
    from services import roll_hold_service as rh
    jenis = {rh.QC: {"$in": [KIND_QC_4POINT, KIND_SALES_ORDER]}, rh.ACAK: KIND_RANDOM_CHECK, rh.MD: {"$nin": [KIND_QC_4POINT, KIND_SALES_ORDER, KIND_RANDOM_CHECK]}}
    for p in pemilik:
        if p in jenis:
            async for d in db[COLL].find({"kind": jenis[p], **({"number": spk} if spk and p == rh.QC else {}), "lines": {"$elemMatch": {"roll_id": roll_id, "hold": True}}}, {"_id": 0, "id": 1, "lines.id": 1, "lines.roll_id": 1, "lines.hold": 1}):
                for ln in d.get("lines") or []:
                    if ln.get("roll_id") == roll_id and ln.get("hold"):
                        await _set_baris(d["id"], "hold_line", ln["id"], {"hold": False, "hold_released_by": actor.get("name", ""),
                                                                          "hold_released_at": now_iso(), "hold_release_reason": note})


async def release_hold(ins_id: str, line_id: str, reason: str,
                       actor: Dict[str, Any], can_md_quality: bool = False) -> Dict[str, Any]:
    """Lepas tahanan satu baris — MD Quality (penerimaan PO/hasil makloon) atau manajer/admin (cadangan). Yang lepas dari roll hanya
    tahanan milik SPK ini: tahanan QC bila SPK 4 poin, selain itu tahanan MD Quality."""
    from services import roll_hold_service as rh
    from services.kunci_pesanan import kunci_pesanan
    async with kunci_pesanan(f"baris_spk:{ins_id}:{line_id}", "melepas tahanan roll", sebutan="Roll ini"):
        doc, line, why = await _baris_ditahan(
            ins_id, line_id, reason, actor, can_md_quality,
            tanpa_izin="Hanya MD Quality (penerimaan PO/hasil makloon) atau pemegang akses 'Lepas / tolak tahanan barang' "
                       "(bawaan manajer) yang boleh melepas tahanan barang yang warnanya beda dari sample.",
            tanpa_alasan="Melepas tahanan WAJIB ber-alasan — tulis satu kalimat utuh (minimal {min} huruf). Inilah satu-satunya "
                         "catatan mengapa barang yang menyimpang tetap masuk gudang.")
        if doc.get("kind") == KIND_RANDOM_CHECK and doc.get("status") != STATUS_DONE:   # sesudah ditutup, yang gagal diputus di sini
            raise InspectionError("Tahanan random check dilepas saat SPK diputuskan (roll lulus otomatis dilepas).")
        if line.get("roll_id"):
            pemilik = rh.ACAK if doc.get("kind") == KIND_RANDOM_CHECK else rh.QC if doc.get("kind") in (KIND_QC_4POINT, KIND_SALES_ORDER) else rh.MD
            try:
                await rh.lepas(line["roll_id"], [pemilik], why, actor, str(doc.get("number") or "") if pemilik == rh.QC else "")
            except ValueError as exc:
                raise InspectionError(str(exc)) from exc
        return await _putuskan_baris(doc, line, "hold_released", "dilepas", actor, why, {
            "hold": False, "hold_released_by": actor.get("name", ""), "hold_released_at": now_iso(), "hold_release_reason": why})


async def reject_hold(ins_id: str, line_id: str, reason: str, actor: Dict[str, Any],
                      can_md_quality: bool = False) -> Dict[str, Any]:
    """MD Quality MENOLAK barang yang ditahan: baris jadi `tolak`, roll TETAP ditahan."""
    from services import roll_hold_service as rh
    from services.kunci_pesanan import kunci_pesanan
    async with kunci_pesanan(f"baris_spk:{ins_id}:{line_id}", "menolak barang yang ditahan", sebutan="Roll ini"):
        doc, line, why = await _baris_ditahan(
            ins_id, line_id, reason, actor, can_md_quality,
            tanpa_izin="Hanya MD Quality (penerimaan PO/hasil makloon) atau pemegang akses 'Lepas / tolak tahanan barang' "
                       "(bawaan manajer) yang boleh menolak barang yang ditahan.",
            tanpa_alasan="Menolak barang WAJIB ber-alasan — minimal {min} huruf.")
        if line.get("roll_id") and doc.get("kind") != KIND_QC_4POINT:
            try:
                await rh.tolak_mutu(line["roll_id"], why, actor)
            except ValueError as exc:
                raise InspectionError(str(exc)) from exc
        return await _putuskan_baris(doc, line, "hold_rejected", "DITOLAK MD Quality", actor, why, {"decision": "tolak"})


async def _putuskan_baris(doc: Dict[str, Any], line: Dict[str, Any], event: str, apa: str, actor: Dict[str, Any], why: str,
                          isi: Dict[str, Any]) -> Dict[str, Any]:
    """Tulis putusan tahanan ke SATU baris berikut riwayatnya; baris lain tidak disentuh."""
    nama = line.get("roll_no") or line.get("sku") or "—"
    putusan = {"action": "release" if event == "hold_released" else "reject", "reason": why, "by": actor.get("name", ""),
               "role": actor.get("role", ""), "at": now_iso()}
    if not await _set_baris(doc["id"], "hold_line", line["id"], {**isi, "md_quality_decision": putusan}, timeline_entry(
            event, f"{'Tahanan' if event == 'hold_released' else 'Barang'} baris {nama} {apa}", actor.get("name", ""), why)):
        raise InspectionError("Inspeksi ini baru saja ditutup/diubah orang lain. Muat ulang layar.")
    return await _ringkas(doc["id"])


# ═══════════════════════════════════════════════════════════════════════════════
#  Daftar & statistik
# ═══════════════════════════════════════════════════════════════════════════════
async def _form_header(doc: Dict[str, Any], roll: Dict[str, Any]) -> Dict[str, Any]:
    """LN-051/T03 — header form dari SUMBER (dokumen, roll, produk), bukan ketikan ulang."""
    prod = await db.products.find_one({"id": roll.get("product_id")}, {"_id": 0, "name": 1, "sku": 1, "fabric_type": 1,
                                                                     "category": 1, "color": 1, "color_name": 1,
                                                                     "supplier": 1, "supplier_color": 1}) or {}
    cust = doc.get("customer") or {}
    sup = doc.get("supplier") or {}
    return {"customer_name": cust.get("name") if isinstance(cust, dict) else cust,
            "supplier_name": (sup.get("name") if isinstance(sup, dict) else sup) or prod.get("supplier"),
            "fabric_type": roll.get("fabric_type") or prod.get("fabric_type") or (prod.get("category") or "").lower(),
            "article": prod.get("name"), "sku": prod.get("sku"), "roll_no": roll.get("roll_no"),
            "color_internal": prod.get("color_name") or prod.get("color"),
            "color_supplier": prod.get("supplier_color") or roll.get("supplier_color"),
            "inspected_date": tanggal_buku(), "source_kind": doc.get("kind"), "source_ref": doc.get("ref_doc_number")}


def hold_waiting_query() -> Dict[str, Any]:
    """Fase 4 · R8 — "Barang DITAHAN" di QC Hub = antrean `inspection_hold` (papan Beranda/Operasi Gudang yang
    menautkan ke sini dengan saringan "Hanya yang DITAHAN"). SATU definisi: `approval_backlog_service.QUEUES` —
    baris yang sudah DITOLAK MD Quality (`reject_hold`: roll tetap ditahan, keputusan sudah diambil) dan SPK draf/
    ditutup tidak dihitung. Dulu `lines.hold` saja → hitungan & saringan ikut baris yang sudah ditolak."""
    import copy
    from services.approval_backlog_service import QUEUES   # impor malas (tak ada impor balik)
    return copy.deepcopy(next(q[4] for q in QUEUES if q[0] == "inspection_hold"))


def _with_hold(flt: Dict[str, Any]) -> Dict[str, Any]:
    """Saring + definisi tahanan tanpa saling menimpa kunci (`status`/`$or` milik penyaring tetap berlaku)."""
    return {"$and": [flt, hold_waiting_query()]} if flt else hold_waiting_query()


def saring_daftar(scope: Dict[str, Any], *, kind: str = "", assigned_to: str = "", q: str = "") -> Dict[str, Any]:
    """Saringan jenis, petugas, dan pencarian: dipakai daftar DAN `stats` supaya kartu angka menghitung isi daftarnya."""
    flt: Dict[str, Any] = dict(scope or {})
    if kind:
        flt["kind"] = kind
    if assigned_to:
        flt["assigned_to"] = assigned_to
    if q:
        rx = {"$regex": search_pattern(q), "$options": "i"}
        cari = {"$or": [{"number": rx}, {"ref_doc_number": rx}, {"supplier_name": rx},
                        {"customer_name": rx}, {"assigned_name": rx}, {"lines.roll_no": rx}]}   # G3-C — + nomor roll
        flt = {"$and": [flt, cari]} if flt else cari
    return flt


async def list_inspections(scope: Dict[str, Any], *, kind: str = "", status: str = "",
                           assigned_to: str = "", q: str = "", hold_only: bool = False,
                           skip: int = 0, limit: int = 200) -> Tuple[List[Dict[str, Any]], int]:
    flt = saring_daftar(scope, kind=kind, assigned_to=assigned_to, q=q)
    if status:
        flt["status"] = status if "," not in status else {"$in": [s for s in status.split(",") if s]}
    if hold_only:
        flt = _with_hold(flt)   # R8 — sama dengan antrean `inspection_hold` (dulu `lines.hold` saja)
    total = await db[COLL].count_documents(flt)
    rows = await db[COLL].find(flt, {"_id": 0}).sort([("created_at", -1), ("id", -1)]) \
        .skip(int(skip)).limit(int(limit)).to_list(int(limit))
    return [safe_doc(r) for r in rows], int(total)


async def stats(scope: Dict[str, Any]) -> Dict[str, Any]:
    flt = dict(scope or {})
    out: Dict[str, Any] = {}
    for st in BOARD_ORDER:
        out[st] = await db[COLL].count_documents({**flt, "status": st})
    out["total"] = await db[COLL].count_documents(flt)
    out["hold"] = await db[COLL].count_documents(_with_hold(flt))   # R8 — = antrean `inspection_hold`
    out["rejected"] = await db[COLL].count_documents({**flt, "decision": "tolak"})
    return out


# Trial 22 Okt (F5) — kode cacat di kertas "DATA HASIL INSPECT" pemilik. Kode dan artinya diisi di Pengaturan (`qc.defect_codes`);
# selama artinya kosong, kode tampil apa adanya sebagai legenda & saran isian.
async def defect_codes(entity_id: str = "") -> List[Dict[str, str]]:
    from services.config_resolver import value_of
    rows = await value_of("qc.defect_codes", {"entity_id": entity_id or ""})
    kode = {str(r.get("code") or "").strip().upper(): str(r.get("label") or "").strip() for r in rows if isinstance(r, dict)}
    return [{"code": k, "label": v} for k, v in kode.items() if k]


async def pelepas_tahanan() -> Dict[str, List[str]]:
    """G3-C — jenis SPK → nama peran yang izinnya bisa melepas roll ditahan (gerbang yang sama dengan `release_hold`), untuk ditulis
    di layar."""
    from role_registry import role_label
    from services.notification_audience import roles_with_permission
    umum, mutu = await roles_with_permission("inspection", "release"), await roles_with_permission("md_quality", "decide")
    return {k: sorted({role_label(r) for r in [*umum, *(mutu if k in MD_QUALITY_KINDS else [])]}) for k in KIND_LABEL}


async def meta(entity_id: str = "") -> Dict[str, Any]:
    """Kosakata + kebijakan yang BERLAKU — layar tidak boleh menebak keduanya."""
    pol = await _policy(entity_id)
    acc = await accept_all_hold_action(entity_id)
    from services import inspection_foto, qc_inspection_service as _qc
    return {
        "defect_codes": await defect_codes(entity_id),
        "pelepas_tahanan": await pelepas_tahanan(),   # G3-C
        "defect_points": list(_qc.ARTI_POIN),   # G3-C — arti 1 sampai 4 poin
        "max_photos": inspection_foto.MAKS,
        # Trial 22 Okt (F5) — mati (bawaan) = grade roll diisi petugas QC; layar mewajibkan kolom grade.
        "grade_auto": await _qc.grade_auto(entity_id),
        "kinds": [{"value": k, "label": v} for k, v in KIND_LABEL.items() if k not in (KIND_RANDOM_CHECK, KIND_QC_4POINT)],
        "all_kinds": [{"value": k, "label": v} for k, v in KIND_LABEL.items()],
        "md_quality_kinds": list(MD_QUALITY_KINDS),
        "statuses": [{"value": s, "label": STATUS_LABEL[s]} for s in BOARD_ORDER],
        "decisions": [{"value": k, "label": v} for k, v in DECISIONS.items()],
        "color_results": [{"value": k, "label": v} for k, v in COLOR_RESULTS.items()],
        "handfeel_results": [{"value": k, "label": v} for k, v in HANDFEEL_RESULTS.items()],
        "policy": {
            "color_mismatch_action": pol["color"],
            "color_mismatch_label": MISMATCH_ACTIONS[pol["color"]],
            "handfeel_mismatch_action": pol["handfeel"],
            "handfeel_mismatch_label": MISMATCH_ACTIONS[pol["handfeel"]],
            # Panjang MINIMUM alasan wajib — dikirim supaya layar tidak menebaknya.
            # Terukur 2026-08-23 di peramban: pop-up alasan hanya menolak isian
            # KOSONG, jadi alasan "pendek" (6 huruf) lolos di layar lalu dijawab
            # **400** oleh server. Pengguna melihat galat merah untuk aturan yang
            # seharusnya sudah terlihat SEBELUM tombolnya bisa ditekan. Ambangnya
            # tetap milik server (`min_reason_len`, pengaturan); layar hanya menampilkannya.
            "min_reason_length": await min_reason_len(),
            # KF-T7 — jarak & jumlah minimum titik inspeksi 4-point PT ini (pengaturan) — lembar di layar memakai angka
            # yang sama dengan server (dulu 15 yard / 10 titik ditulis di kedua sisi).
            "inspection_points": await _qc.interval_rules(entity_id),
            # B1 (26 Okt 2026) — "Diterima seluruhnya" saat masih ada roll ditahan: peringatan (bawaan) / blokir.
            "accept_all_with_hold_action": acc,
            "accept_all_with_hold_label": ACCEPT_ALL_HOLD_ACTIONS[acc],
            "petugas_ambil_sendiri": await ambil_sendiri(entity_id),   # G3-C
        },
    }
