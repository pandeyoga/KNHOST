"""G3-A — OPNAME SATU KALI JALAN untuk semua PT di satu gudang.

Petugas menghitung satu gudang dalam satu sesi; pemilik barang (PT) diketahui dari rollnya. Berkas ini yang memecahnya di
belakang layar: siapa saja PT yang tersentuh, ringkasan hitungan per PT untuk layar & persetujuan, dan pemeriksaan
wewenang memutus yang dinilai menurut aturan MASING-MASING PT. Jurnal selisih sudah per pemilik barang
(`gl_service.post_cycle_count_variance(entity_id=<pemilik>)`), jadi tidak ada satu jurnal untuk dua PT.

Dipakai jalur per barang (`approve`/`reject`) DAN jalur per roll (`roll-finalize`) supaya keduanya tunduk pada aturan
persetujuan dan kontrol dua orang yang sama.

Penutupan yang terhenti di tengah (jurnal PT kedua gagal) DILANJUTKAN oleh percobaan berikutnya: tiap baris ditandai
sebelum stoknya diubah, mutasi dan jurnalnya ber-id tetap, dan kunci sesi dilepas supaya bisa ditekan lagi (`terhenti`).
Prosesnya mati → kuncinya tertinggal bersama niatnya (`saga_lock.niat`) dan diteruskan tombol Setujui atau penyapu
(`niat.PELANJUT_KUNCI`). Barang yang belum disesuaikan dan stoknya sudah bergerak selalu bisa dihitung lagi lewat
"Hitung ulang" (`untuk_dihitung_ulang`); yang sudah disesuaikan tidak ikut dibuka.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException

from core_utils import DEFAULT_ENTITY_ID, now_iso
from db import db

logger = logging.getLogger(__name__)
COLL = "cycle_count_sessions"
#: Tanda baris yang penerapannya sudah dimulai tetapi belum tuntas (`items[].adjustment.status`, `scans[].adjustment.status`).
PROSES = "proses"
SELESAI = ("applied", "exception")

EPS = 0.001


def _pemilik(x: Dict[str, Any]) -> str:
    return str((x or {}).get("owner_entity_id") or "")


def status_sesuai(baris: Dict[str, Any]) -> str:
    """Penyesuaian stok baris ini: "" belum, `PROSES` sudah dimulai, atau salah satu `SELESAI`."""
    return str(((baris or {}).get("adjustment") or {}).get("status") or "")


def pt_sesi(session: Dict[str, Any]) -> List[str]:
    """PT yang barangnya dihitung di sesi ini (tanpa barang sama sekali → PT sesinya)."""
    rc = session.get("roll_count") or {}
    pts = {_pemilik(i) or DEFAULT_ENTITY_ID for i in session.get("items") or []}
    pts |= {_pemilik(e) for e in [*(rc.get("expected") or []), *(rc.get("scans") or [])]}
    pts.discard("")
    return sorted(pts) or [session.get("entity_id") or DEFAULT_ENTITY_ID]


def pt_berselisih(session: Dict[str, Any]) -> List[str]:
    """PT yang stoknya akan berubah bila opname per barang ini disetujui (barang yang sudah tuntas disesuaikan tidak lagi)."""
    by_id = {i["id"]: i for i in session.get("items") or []}
    return sorted({_pemilik(by_id[d["item_id"]]) or DEFAULT_ENTITY_ID for d in session.get("discrepancies") or []
                   if d.get("item_id") in by_id and abs(float(d.get("difference") or 0)) >= EPS
                   and status_sesuai(by_id[d["item_id"]]) not in SELESAI})


def penghitung(session: Dict[str, Any]) -> List[str]:
    """Orang yang menghitung (pengaju untuk kontrol dua orang): pengirim hitungan; opname per roll yang belum dikirim →
    semua yang memindai atau menghitung ulang di sesi ini."""
    if session.get("submitted_by_id") or session.get("submitted_by"):
        out = [session.get("submitted_by_id"), session.get("submitted_by")]
    else:
        out = [session.get("created_by_id"), session.get("created_by")]
    rc = session.get("roll_count") or {}
    for s in [*(rc.get("scans") or []), *((rc.get("missing_recounts") or {}).values())]:
        out += [s.get("by_id"), s.get("by")]
    return [x for x in dict.fromkeys(out) if x]


async def periksa_wewenang(session: Dict[str, Any], actor: Dict[str, Any], pts: Iterable[str], *,
                           action: str = "approve", dua_orang: bool = True) -> None:
    """Aturan Persetujuan (`cycle_count`) dan kontrol dua orang (`stok_opname`) menurut SETIAP PT yang tersentuh — bukan
    hanya PT sesinya. 403 bila salah satu PT tidak mengizinkan akun ini memutus. `dua_orang=False` untuk penolakan."""
    from services import approval_policy_service as _aps
    from services import dual_control as _dc
    for pt in sorted({p for p in pts if p} or {session.get("entity_id") or DEFAULT_ENTITY_ID}):
        doc = {**session, "entity_id": pt}
        await _aps.guard_door("cycle_count", actor, doc=doc, action=action)
        if dua_orang:
            await _dc.tolak_bila_pelaku_sama("stok_opname", doc, actor, pt, pengaju=penghitung(session), tindakan=action)


async def wajib_semua_pt(session: Dict[str, Any], ctx: Any, tambahan: Iterable[str] = (), *,
                         aksi: str = "memutus opname ini") -> None:
    """Memutus satu sesi berarti memutus stok SEMUA PT yang dihitung di dalamnya: 403 bila akun ini tidak ditugaskan di
    salah satunya. Dinilai dari isi sesi, bukan dari pilihan PT di layar."""
    luar = sorted({*pt_sesi(session), *tambahan} - set(ctx.allowed_entity_ids or []) - {""})
    if luar:
        from services.work_labels import entity_names
        nama = await entity_names(luar)
        raise HTTPException(status_code=403, detail=(
            f"Opname ini berisi stok {', '.join(nama.get(x) or x for x in luar)}, di luar badan usaha Anda. Untuk {aksi} "
            "diperlukan akun yang ditugaskan di semua badan usaha di sesi ini."))


def untuk_pembaca(session: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
    """Isi sesi yang boleh dibaca akun ini: peran yang bekerja per PT hanya melihat barang PT penugasannya; banyaknya
    barang PT lain disebut di `barang_pt_lain`. Akun yang ditugaskan di semua PT sesi (termasuk orang gudang) → apa adanya."""
    return untuk_pt(session, ctx.allowed_entity_ids)


async def untuk_cetak(session: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    """Isi sesi di atas kertas untuk akun ini = yang tampil di layarnya (`untuk_pembaca`)."""
    from entity_scope import allowed_entities_for
    return untuk_pt(session, await allowed_entities_for(user))


def untuk_pt(session: Dict[str, Any], pts: Optional[Iterable[str]]) -> Dict[str, Any]:
    """Saringan bersama layar dan cetakan: hanya barang milik `pts`."""
    boleh = set(pts or [])
    rc = session.get("roll_count") or {}
    if set(pt_sesi(session)) <= boleh:
        return session

    def _saring(rows: Any) -> List[Dict[str, Any]]:
        return [x for x in rows or [] if not _pemilik(x) or _pemilik(x) in boleh]
    out = {**session, **{k: _saring(session[k]) for k in ("items", "discrepancies") if isinstance(session.get(k), list)}}
    disembunyikan = len(session.get("items") or []) - len(out.get("items") or [])
    baris = {i["id"] for i in out.get("items") or [] if i.get("id")}
    if isinstance(session.get("exceptions"), list):
        out["exceptions"] = [x for x in session["exceptions"] if x.get("item_id") in baris]
    if rc:
        harap, pindai = _saring(rc.get("expected")), _saring(rc.get("scans"))
        semua = [*(rc.get("expected") or []), *(rc.get("scans") or [])]
        lain = {str(x.get("roll_id") or "") for x in semua if _pemilik(x) and _pemilik(x) not in boleh}
        disembunyikan += len(lain)
        out["roll_count"] = {**{k: v for k, v in rc.items() if k != "ops"}, "expected": harap, "scans": pindai,
                             **{k: {r: v for r, v in rc[k].items() if r not in lain}
                                for k in ("missing_recounts", "missing_adjustments") if isinstance(rc.get(k), dict)},
                             **({"owners": [o for o in rc["owners"] if o in boleh]} if rc.get("owners") else {})}
    return {**out, "barang_pt_lain": disembunyikan} if disembunyikan else out


def tanpa_pt_lain(row: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
    """Baris DAFTAR sesi (tanpa isi): selisih barang PT di luar akses akun ini tidak ikut."""
    boleh = set(ctx.allowed_entity_ids or [])
    lain = {d.get("item_id") for d in row.get("discrepancies") or [] if _pemilik(d) and _pemilik(d) not in boleh}
    if not lain:
        return row
    return {**row, "discrepancies": [d for d in row["discrepancies"] if d.get("item_id") not in lain],
            **({"exceptions": [x for x in row["exceptions"] if x.get("item_id") not in lain]}
               if isinstance(row.get("exceptions"), list) else {})}


# ─── Penutupan yang terhenti di tengah ──────────────────────────────────────────────────────────────────────────────
def sudah_mulai(session: Dict[str, Any]) -> bool:
    """Sebagian stok sudah (atau sedang) disesuaikan oleh sesi ini → tidak boleh ditolak; penutupannya dilanjutkan."""
    rc = session.get("roll_count") or {}
    barang = any((i.get("adjustment") or {}).get("status") for i in session.get("items") or [])
    roll = any((s.get("adjustment") or {}).get("status") in ("applied", PROSES) for s in rc.get("scans") or [])
    return barang or roll or bool(rc.get("missing_adjustments")) or bool(rc.get("ops"))


def tahan_bila_diputus(session: Dict[str, Any]) -> None:
    """409 selama hasil sesi ini sedang diterapkan: membuka kembali atau menambah hitungan sekarang akan tertimpa, padahal
    stoknya sudah berubah. Kunci dari proses yang sudah mati diteruskan lewat tombol memutusnya."""
    from services import atomic_claim as saga
    kunci = session.get("saga_lock")
    if not kunci:
        return
    putus = saga.terhenti(kunci)
    if putus and "niat" in kunci:
        tombol = "Finalisasi & terapkan" if session.get("status") == "open" else "Setujui"
        raise HTTPException(status_code=409, detail=(
            f"Opname ini sudah mulai disetujui tetapi prosesnya terputus. Tekan {tombol} untuk menuntaskannya."))
    raise HTTPException(status_code=409, detail=(
        f"Opname ini sedang disetujui{' oleh ' + kunci['by'] if kunci.get('by') else ''}. "
        + ("Prosesnya terputus: minta Admin melepas kuncinya di Pengaturan › Kunci Saga." if putus else
           "Tunggu sebentar, lalu muat ulang untuk melihat hasilnya.")))


async def untuk_dihitung_ulang(session: Dict[str, Any]) -> tuple:
    """(barang sesi sesudah dibuka kembali, SKU yang harus dihitung lagi). Barang yang stoknya sudah atau sedang disesuaikan
    opname ini tetap apa adanya, jadi tidak akan disesuaikan dua kali. Barang lain yang stoknya bergerak sejak dihitung
    mendapat angka sistem baru dan wajib dihitung lagi; sisanya memakai hitungan yang sudah ada."""
    from services.stock_count_service import scope_qty
    items, ulang = [], []
    for item in session.get("items") or []:
        if not status_sesuai(item):
            kini = await scope_qty(item["product_id"], session["warehouse_id"], _pemilik(item) or DEFAULT_ENTITY_ID,
                                   item.get("bin_id") or "")
            if abs(kini - float(item.get("expected_qty", 0) or 0)) > EPS:
                item = {**item, "expected_qty": kini, "expected_snapshot_at": now_iso(), "actual_qty": None,
                        "status": "pending", "recount_no": int(item.get("recount_no") or 0) + 1}
                ulang.append(item.get("sku") or item["product_id"])
        items.append(item)
    return items, ulang


def _sebab(exc: Exception) -> str:
    """Sebab yang memang ditulis untuk dibaca orang (penolakan aturan, periode tutup, jurnal). Galat lain hanya di catatan
    server: teksnya bahasa mesin."""
    from services.gl_service import ClosedPeriodError, JournalValidationError
    detail = getattr(exc, "detail", None)
    if isinstance(exc, HTTPException):
        return str(detail.get("message") or "" if isinstance(detail, dict) else detail or "")
    return str(exc) if isinstance(exc, (ClosedPeriodError, JournalValidationError)) else ""


async def catat_terhenti(session_id: str, sebab: str, actor: str) -> None:
    """Catatan di sesi (dibaca layar opname) mengapa penutupannya belum tuntas."""
    await db[COLL].update_one({"id": session_id}, {"$set": {"terhenti": {
        "at": now_iso(), "by": actor, "sebab": sebab[:300]}, "updated_at": now_iso()}})


async def terhenti(session_id: str, token: str, exc: Exception, actor: str) -> HTTPException:
    """Galat di tengah penerapan: catat sebabnya, lepas kunci sesi, dan kembalikan 409 yang meminta menekan lagi. Aman
    karena setiap langkahnya bisa diulang tanpa menggandakan stok maupun jurnal."""
    from services import atomic_claim as saga
    logger.exception("[opname] penutupan %s terhenti di tengah", session_id)
    sebab = _sebab(exc) or "ada gangguan di sistem saat menyimpan. Bila terus berulang, hubungi Admin."
    await catat_terhenti(session_id, sebab, actor)
    await saga.release(COLL, session_id, token)
    return HTTPException(status_code=409, detail=(
        "Penutupan opname terhenti di tengah: sebagian stok sudah disesuaikan, sisanya belum. Tekan lagi tombol yang sama "
        f"untuk melanjutkan sisanya. Sebabnya: {sebab[:200]}"))


def _baris(pt: str) -> Dict[str, Any]:
    return {"entity_id": pt, "dihitung": 0, "cocok": 0, "salah_tempat": 0, "selisih": 0, "lebih": 0.0, "kurang": 0.0, "hilang": 0,
            "journal_ids": []}


def _catat(row: Dict[str, Any], beda: float, salah_tempat: bool = False) -> None:
    row["dihitung"] += 1
    if abs(beda) < EPS:
        row["salah_tempat" if salah_tempat else "cocok"] += 1
        return
    row["selisih"] += 1
    row["lebih" if beda > 0 else "kurang"] = round(row["lebih" if beda > 0 else "kurang"] + abs(beda), 2)


def ringkas(session: Dict[str, Any], rec: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Hasil satu sesi dikelompokkan per PT pemilik barang: `dihitung`, `cocok`, `salah_tempat` (roll yang panjangnya
    pas tetapi tidak di raknya atau bukan bagian cakupan), `selisih` (barang/roll), `lebih` & `kurang` (panjang), `hilang`
    (roll), `journal_ids`. `rec` = hasil `stock_count_roll_service.reconcile`. Tanpa nilai
    rupiah: ringkasan ini dibaca petugas gudang."""
    rows: Dict[str, Dict[str, Any]] = {p: _baris(p) for p in pt_sesi(session)}

    def _row(x: Dict[str, Any]) -> Dict[str, Any]:
        pt = _pemilik(x) or session.get("entity_id") or DEFAULT_ENTITY_ID
        return rows.setdefault(pt, _baris(pt))

    def _jurnal(row: Dict[str, Any], x: Dict[str, Any]) -> None:
        jid = (x.get("adjustment") or {}).get("journal_id")
        if jid:
            row["journal_ids"].append(jid)

    for it in session.get("items") or []:
        if it.get("status") == "counted":
            _catat(_row(it), float(it.get("actual_qty") or 0) - float(it.get("expected_qty") or 0))
            _jurnal(_row(it), it)
    for ln in (rec or {}).get("lines") or []:
        if not ln.get("roll_id") or not _pemilik(ln):   # kode tak dikenal, atau roll PT di luar akses pemindainya
            continue
        beda = float(ln["measured_qty"]) - float(ln.get("live_qty") or 0) if ln.get("measured_qty") is not None else 0.0
        _catat(_row(ln), beda, bool({"wrong_address", "foreign"} & set(ln.get("kinds") or [])))
        _jurnal(_row(ln), ln)
    for m in (rec or {}).get("missing") or []:
        row = _row(m)
        row["hilang"] += 1
        row["selisih"] += 1
        row["kurang"] = round(row["kurang"] + float(m.get("qty") or 0), 2)
        _jurnal(row, m)
    return [rows[k] for k in sorted(rows)]
