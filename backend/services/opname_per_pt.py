"""G3-A — OPNAME SATU KALI JALAN untuk semua PT di satu gudang.

Petugas menghitung satu gudang dalam satu sesi; pemilik barang (PT) diketahui dari rollnya. Berkas ini yang memecahnya di
belakang layar: siapa saja PT yang tersentuh, ringkasan hitungan per PT untuk layar & persetujuan, dan pemeriksaan
wewenang memutus yang dinilai menurut aturan MASING-MASING PT. Jurnal selisih sudah per pemilik barang
(`gl_service.post_cycle_count_variance(entity_id=<pemilik>)`), jadi tidak ada satu jurnal untuk dua PT.

Dipakai jalur per barang (`approve`/`reject`) DAN jalur per roll (`roll-finalize`) supaya keduanya tunduk pada aturan
persetujuan dan kontrol dua orang yang sama.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from core_utils import DEFAULT_ENTITY_ID

EPS = 0.001


def _pemilik(x: Dict[str, Any]) -> str:
    return str((x or {}).get("owner_entity_id") or "")


def pt_sesi(session: Dict[str, Any]) -> List[str]:
    """PT yang barangnya dihitung di sesi ini (tanpa barang sama sekali → PT sesinya)."""
    rc = session.get("roll_count") or {}
    pts = {_pemilik(i) or DEFAULT_ENTITY_ID for i in session.get("items") or []}
    pts |= {_pemilik(e) for e in [*(rc.get("expected") or []), *(rc.get("scans") or [])]}
    pts.discard("")
    return sorted(pts) or [session.get("entity_id") or DEFAULT_ENTITY_ID]


def pt_berselisih(session: Dict[str, Any]) -> List[str]:
    """PT yang stoknya akan berubah bila opname per barang ini disetujui."""
    by_id = {i["id"]: i for i in session.get("items") or []}
    return sorted({_pemilik(by_id[d["item_id"]]) or DEFAULT_ENTITY_ID for d in session.get("discrepancies") or []
                   if d.get("item_id") in by_id and abs(float(d.get("difference") or 0)) >= EPS})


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


def _baris(pt: str) -> Dict[str, Any]:
    return {"entity_id": pt, "dihitung": 0, "cocok": 0, "selisih": 0, "lebih": 0.0, "kurang": 0.0, "hilang": 0,
            "journal_ids": []}


def _catat(row: Dict[str, Any], beda: float) -> None:
    row["dihitung"] += 1
    if abs(beda) < EPS:
        row["cocok"] += 1
        return
    row["selisih"] += 1
    row["lebih" if beda > 0 else "kurang"] = round(row["lebih" if beda > 0 else "kurang"] + abs(beda), 2)


def ringkas(session: Dict[str, Any], rec: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Hasil satu sesi dikelompokkan per PT pemilik barang: `dihitung`, `cocok`, `selisih` (barang/roll), `lebih` &
    `kurang` (panjang), `hilang` (roll), `journal_ids`. `rec` = hasil `stock_count_roll_service.reconcile`. Tanpa nilai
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
        if not ln.get("roll_id"):
            continue
        beda = float(ln["measured_qty"]) - float(ln.get("live_qty") or 0) if ln.get("measured_qty") is not None else 0.0
        _catat(_row(ln), beda)
        _jurnal(_row(ln), ln)
    for m in (rec or {}).get("missing") or []:
        row = _row(m)
        row["hilang"] += 1
        row["selisih"] += 1
        row["kurang"] = round(row["kurang"] + float(m.get("qty") or 0), 2)
        _jurnal(row, m)
    return [rows[k] for k in sorted(rows)]
