"""RQC-T7 — QC Rancamalang lewat SPK QC retur untuk retur pemeriksaan dua tahap (`flow="qc2"`) — bagian SPK.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.3 (`qc_done`), §5.5(6), §6.1
`qc2_summary`, §12 (`BELUM_TIBA_DI_QC`, `ROLL_TIDAK_KEMBALI`), §14 P7. Dipasang di `inspection_service` (baris
pemasangan di `_inspect_return_roll`, `inspect_line`, `finish`); setiap cabang dijaga `is_qc2` — SPK retur lama tidak
tersentuh.

* Gerbang baris (`gate_line`): status retur qc2 `approved` atau uang sudah diproses Finance (P7 — QC boleh mendahului
  Finance); roll masih termasuk klaim; roll diputus Finance "Diskon" → 409 `ROLL_TIDAK_KEMBALI`; roll yang belum
  `received`/`arrived` di gudang area QC → 409 `BELUM_TIBA_DI_QC` (`roll_not_ready`: termasuk dibawa pemegang, dalam
  kiriman, hilang, dikembalikan ke pelanggan, dan gudang terdekat yang bukan area QC — gerbang lama
  `return_journey_service.roll_not_ready_for_qc` menganggap roll di pemegang siap QC); nasib roll itu sudah berjalan
  (`return_roll_fates`) → 409 `NASIB_SUDAH_DITERAPKAN` (hasil QC terkunci; koreksi lewat langkah nasib).
* Isian baris qc2 (`validate_line_extras`: usulan nasib, grade, rentang potong + perlakuan, penyebab, temuan) disimpan
  di baris SPK sebagai `qc2` — dibaca per roll oleh "Terapkan nasib" tanpa menunggu SPK ditutup (keputusan pelaksanaan
  5).
* Status retur TIDAK berubah (tanpa `mark_inspecting` / `complete_inspection_from_spk`): QC tercatat di baris SPK dan
  tahap barang `qc_done` (`return_qc2_flow.roll_goods_stage`, dihitung ulang sesudah baris ditulis).
* Isian MD Quality (warna/handfeel) baris roll qc2 kena gerbang yang sama (`gate_md_quality`).
* Tutup SPK: roll wajib diperiksa = `expected_rolls` − roll hilang/dikembalikan (`required_rolls`,
  `assert_finish_ready`); sesudah ditutup → `qc2_summary {inspection_number, rolls_done, at}` + `refresh_goods_stage`
  (`after_spk_finish`). Tidak ada roll tersisa dan belum ada baris ber-grade (`nothing_to_qc`: semua roll Diskon /
  hilang / dikembalikan, retur ditolak/dibatalkan) → SPK ditutup `closed` "QC tidak diperlukan" (`ALASAN_TANPA_ROLL`,
  semantik `close_unneeded_return_spk`) dengan `qc2_summary.rolls_done = 0` — bukan tertahan di papan QC selamanya.
* SPK `return_customer` baru untuk retur ini (`inspection_service.create` → `attach_inspection`) memindah
  `inspection_id`; `qc_done` dibaca dari SPK yang ditunjuk itu, jadi tahap barang dihitung ulang saat itu juga.
"""
from typing import Any, Dict, Iterable, List, Optional

from core_utils import now_iso
from db import db
from services import return_qc2_flow as qflow
from services import return_state as st
from services.inspection_service import KIND_RETURN_CUSTOMER, InspectionError

FATES = {"stok": "Masuk stok", "potong": "Potong bagian cacat", "buang": "Dibuang"}
CAUSES = {"pemasok": "Cacat dari pemasok", "makloon": "Cacat dari makloon", "pelanggan": "Kesalahan pelanggan",
          "pengiriman": "Rusak di pengiriman", "tidak_cacat": "Tidak cacat", "tidak_diketahui": "Belum diketahui"}
CUT_TREATMENTS = {"bs": "Potongan jadi BS", "dispose": "Potongan dibuang"}
#: status retur qc2 yang baris SPK-nya boleh diisi: disetujui (menunggu Finance) atau uang sudah diproses (P7)
STATUS_QC = (st.APPROVED, *sorted(st.SETTLED_STATES))
#: lokasi akhir tanpa barang di Rancamalang — roll ini tidak ditunggu SPK
NOT_WAITED = ("lost", "returned_to_customer")
#: panjang minimum catatan temuan "Kesalahan pelanggan" (spec §5.5(6))
MIN_FINDING = 5

is_qc2 = qflow.is_qc2
PESAN_BELUM_TIBA = "Roll {roll} belum tiba di area QC Rancamalang."
PESAN_SUDAH_NASIB = "Nasib roll {roll} sudah diterapkan ({nasib})."
PESAN_STATUS = "Retur {nomor} berstatus '{status}' — QC retur hanya untuk retur yang sudah disetujui."
PESAN_RENTANG = "Usulan Potong bagian cacat butuh rentang cacat dari–sampai (yard)."
PESAN_BATAS = "Rentang cacat harus 0 ≤ dari < sampai ≤ panjang aktual ({maks:g})."
PESAN_TEMUAN = ("Penyebab Kesalahan pelanggan wajib disertai catatan temuan (minimal 5 huruf) — dicatat di kartu "
                "pelanggan.")
#: alasan SPK qc2 ditutup "QC tidak diperlukan" (`nothing_to_qc`)
ALASAN_TANPA_ROLL = ("Tidak ada roll retur yang ditunggu di Rancamalang (diputus Diskon, hilang, dikembalikan ke "
                     "pelanggan, atau retur ditolak/dibatalkan).")


def _pilihan(label: Dict[str, str]) -> str:
    v = list(label.values())
    return f"{v[0]} atau {v[1]}" if len(v) == 2 else ", ".join(v[:-1]) + f", atau {v[-1]}"


def _kode(v: Any) -> str:
    return str(v or "").strip().lower()


def _angka(v: Any) -> Optional[float]:
    if v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError) as exc:
        raise InspectionError("Rentang cacat harus berupa angka (yard).") from exc


def _claimed(ret: Dict[str, Any]) -> List[str]:
    return [r for it in ret.get("items") or [] for r in (it.get("roll_ids") or [])]


def roll_not_ready(ret: Dict[str, Any], roll_id: str) -> str:
    """Kode galat §12 bila baris SPK roll ini belum boleh diisi ("" = siap): `ROLL_TIDAK_KEMBALI` bila roll diputus
    Finance "Diskon"; `BELUM_TIBA_DI_QC` bila lokasinya bukan `received`/`arrived` di gudang ber-`is_qc_area`."""
    if roll_id in qflow.diskon_roll_ids(ret):
        return "ROLL_TIDAK_KEMBALI"
    loc = (ret.get("roll_locations") or {}).get(roll_id) or {}
    return "" if loc.get("stage") in ("received", "arrived") and loc.get("is_qc_area") else "BELUM_TIBA_DI_QC"


async def gate_line(ret: Dict[str, Any], line: Dict[str, Any]) -> None:
    """Gerbang mengisi baris SPK roll retur qc2 (lihat docstring modul). Galat status/klaim = `InspectionError` (400);
    galat §12 = `HTTPException` 409 `{code, message}` (melewati penangkap `InspectionError` router SPK)."""
    if ret.get("status") not in STATUS_QC:
        raise InspectionError(PESAN_STATUS.format(nomor=ret.get("number", ""), status=ret.get("status")))
    rid = line.get("roll_id") or ""
    if not rid:
        raise InspectionError("Retur pemeriksaan dua tahap diperiksa per roll — baris tanpa roll tidak bisa diisi.")
    if rid not in _claimed(ret):
        raise InspectionError("Roll ini sudah tidak termasuk klaim retur (ditolak) — muat ulang SPK.")
    no = line.get("roll_no") or rid
    kode = roll_not_ready(ret, rid)
    if kode == "ROLL_TIDAK_KEMBALI":
        raise qflow.galat(409, kode, qflow.PESAN_TIDAK_KEMBALI.format(roll=no))
    if kode:
        raise qflow.galat(409, kode, PESAN_BELUM_TIBA.format(roll=no))
    fate = await db.return_roll_fates.find_one({"return_id": ret["id"], "roll_id": rid}, {"_id": 0, "fate": 1})
    if fate:
        raise qflow.galat(409, "NASIB_SUDAH_DITERAPKAN", PESAN_SUDAH_NASIB.format(
            roll=no, nasib=FATES.get(fate.get("fate") or "", fate.get("fate") or "-")))


async def gate_md_quality(doc: Dict[str, Any], line: Dict[str, Any]) -> None:
    """Isian MD Quality (warna/handfeel) baris SPK retur: retur qc2 kena gerbang yang SAMA dengan isian QC (`gate_line`
    — status, area QC, Diskon, kunci nasib); retur lama tidak tersentuh."""
    ret = await db.sales_returns.find_one({"id": doc.get("ref_doc_id")}, {"_id": 0})
    if is_qc2(ret):
        await gate_line(ret, line)


def validate_line_extras(payload: Dict[str, Any], actual_qty: float) -> Dict[str, Any]:
    """Isian qc2 satu baris SPK → `{fate, grade, cut_from, cut_to, cut_treatment, cause, finding}`. `grade` = grade
    hasil QC (wajib untuk `stok`); `potong` wajib 0 ≤ dari < sampai ≤ `actual_qty` + perlakuan potongan; penyebab wajib;
    `pelanggan` wajib temuan ≥ 5 huruf. Rentang/perlakuan hanya disimpan untuk `potong`. Galat = `InspectionError`."""
    fate = _kode(payload.get("fate"))
    if fate not in FATES:
        raise InspectionError(f"Pilih usulan nasib barang: {_pilihan(FATES)}.")
    grade = str(payload.get("grade") or "").strip()
    if grade:
        from services import grade_service as _gs
        try:
            grade = _gs.normalize_or_raise(grade, "Grade QC retur")
        except Exception as exc:  # noqa: BLE001 — DomainValidationError ber-kalimat siap tampil
            raise InspectionError(str(exc)) from exc
    elif fate == "stok":
        raise InspectionError("Usulan Masuk stok butuh grade hasil QC.")
    cut_from = cut_to = None
    treatment = ""
    if fate == "potong":
        dari, sampai = _angka(payload.get("cut_from")), _angka(payload.get("cut_to"))
        if dari is None or sampai is None:
            raise InspectionError(PESAN_RENTANG)
        maks = float(actual_qty or 0)
        if not 0 <= dari < sampai <= maks:
            raise InspectionError(PESAN_BATAS.format(maks=maks))
        treatment = _kode(payload.get("cut_treatment"))
        if treatment not in CUT_TREATMENTS:
            raise InspectionError(f"Pilih perlakuan potongan cacat: {_pilihan(CUT_TREATMENTS)}.")
        cut_from, cut_to = round(dari, 2), round(sampai, 2)
    cause = _kode(payload.get("cause"))
    if cause not in CAUSES:
        raise InspectionError(f"Pilih penyebab: {_pilihan(CAUSES)}.")
    finding = str(payload.get("finding") or "").strip()[:500]
    if cause == "pelanggan" and len(finding) < MIN_FINDING:
        raise InspectionError(PESAN_TEMUAN)
    return {"fate": fate, "grade": grade, "cut_from": cut_from, "cut_to": cut_to, "cut_treatment": treatment,
            "cause": cause, "finding": finding}


def required_rolls(ret: Dict[str, Any]) -> List[str]:
    """Roll yang wajib sudah diperiksa sebelum SPK qc2 ditutup: `expected_rolls` (tanpa Diskon & tertolak) − roll
    hilang/dikembalikan ke pelanggan. Retur ditolak/dibatalkan: tidak ada (barangnya tidak di-QC)."""
    if ret.get("status") in qflow.END_STATUSES:
        return []
    locs = ret.get("roll_locations") or {}
    return [r for r in qflow.expected_rolls(ret) if (locs.get(r) or {}).get("stage") not in NOT_WAITED]


def assert_finish_ready(ret: Dict[str, Any], lines: Iterable[Dict[str, Any]]) -> None:
    """SPK qc2 baru bisa ditutup bila semua roll wajib (`required_rolls`) sudah ber-grade di barisnya."""
    wajib = set(required_rolls(ret))
    todo = [ln.get("roll_no") or ln["roll_id"] for ln in lines
            if ln.get("roll_id") in wajib and not ln.get("grade_after")]
    if todo:
        raise InspectionError(
            f"Periksa SEMUA roll retur yang ditunggu dulu (grade belum diisi: {', '.join(todo[:6])}"
            f"{' …' if len(todo) > 6 else ''}). Roll yang belum tiba ditunggu sampai tiba di Rancamalang, atau "
            "ditandai hilang oleh Finance.")


def nothing_to_qc(ret: Dict[str, Any], lines: Iterable[Dict[str, Any]]) -> bool:
    """Tidak ada roll tersisa untuk QC (semua roll Diskon / hilang / dikembalikan, atau retur ditolak/dibatalkan) dan
    belum ada baris ber-grade → SPK qc2 ditutup "QC tidak diperlukan" (bukan menunggu baris yang tidak bisa diisi)."""
    return not required_rolls(ret) and not any(ln.get("grade_after") for ln in lines)


async def spk_return(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Retur qc2 yang diperiksa SPK ini (None = bukan SPK retur pelanggan / retur lama)."""
    if (doc.get("kind") != KIND_RETURN_CUSTOMER or doc.get("ref_doc_type") != "sales_return"
            or not doc.get("ref_doc_id")):
        return None
    ret = await db.sales_returns.find_one({"id": doc["ref_doc_id"]}, {"_id": 0})
    return ret if is_qc2(ret) else None


async def after_spk_finish(ret: Dict[str, Any], spk: Dict[str, Any], actor: Dict[str, Any], *,
                           sekarang: Optional[str] = None) -> Dict[str, Any]:
    """SPK qc2 diputus (`done`) atau ditutup "tidak diperlukan" (`closed`) → `qc2_summary = {inspection_number,
    rolls_done, at}` (roll wajib yang ber-grade; `at` = waktu SPK ditutup) + `refresh_goods_stage`. Status retur TIDAK
    berubah. `actor` = penutup SPK (jejaknya di riwayat SPK)."""
    fresh = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0}) or ret
    graded = {ln["roll_id"] for ln in spk.get("lines") or [] if ln.get("roll_id") and ln.get("grade_after")}
    summary = {"inspection_number": spk.get("number", ""),
               "rolls_done": sum(1 for r in required_rolls(fresh) if r in graded),
               "at": sekarang or spk.get("finished_at") or spk.get("closed_at") or now_iso()}
    await db.sales_returns.update_one({"id": ret["id"]}, {"$set": {"qc2_summary": summary}})
    await qflow.refresh_goods_stage(ret["id"])
    if summary["rolls_done"]:
        from services import kabar_retur
        await kabar_retur.diperiksa(ret["id"], actor)
    return summary
