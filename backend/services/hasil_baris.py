"""Versi hasil satu baris SPK inspeksi (G3-C): dua petugas mengerjakan roll yang sama tidak saling menimpa.

HP mengirim `seen` = tanda hasil yang sudah dilihat petugas waktu mulai mengisi: jam hasil yang tercatat (`qc_at` /
`md_quality_at`), ditambah kunci kirimannya sendiri yang jawabannya belum sampai. Hasil yang tercatat tidak ada di situ →
petugas belum pernah melihatnya → kirimannya ditolak (`BarisBerubah`) dan petugas memilih hasil mana yang dipakai.
Tanpa `seen`: kiriman otomatis antrean HP dianggap belum melihat apa pun; layar lain berjalan seperti sebelumnya.

Bagian cacat (QC) dan bagian warna (MD Quality) punya tandanya sendiri, jadi keduanya tidak saling menghalangi.
Hasil petugas lain yang digantikan disimpan di `lines[].hasil_lama` berikut fotonya.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from core_utils import now_iso

# bagian → (kolom jam, kolom nama, kolom kunci kirim terakhir, kolom foto)
KOLOM = {"qc": ("qc_at", "qc_by", "qc_kunci", "qc_photos"),
         "md_quality": ("md_quality_at", "md_quality_by", "md_kunci", "md_photos")}
MAKS_LAMA = 10
_ISI = {"qc": {"grade": "grade_after", "points": "points_snapshot", "decision": "decision", "defects": "defects", "remark": "qc_remark"},
        "md_quality": {"color_result": "color_result", "handfeel_result": "handfeel_result", "handfeel_score": "handfeel_score", "remark": "md_remark"}}


def bagian_dari(part: str) -> List[str]:
    """`""` = kedua bagian diisi sekaligus."""
    return [part] if part in KOLOM else list(KOLOM)


def tercatat(line: Dict[str, Any], bagian: str) -> Dict[str, Any]:
    """Hasil satu bagian dalam bentuk yang sama untuk layar pembanding dan untuk arsip. Kosong bila belum ada hasil."""
    at, by, _kunci, foto = KOLOM[bagian]
    if not line.get(at):
        return {}
    return {"part": bagian, "at": line[at], "by": line.get(by) or "", **{k: line.get(v) for k, v in _ISI[bagian].items()},
            "photos": list(line.get(foto) or [])}


def belum_dilihat(line: Dict[str, Any], part: str, seen: Optional[List[str]], otomatis: bool) -> Dict[str, Any]:
    """Hasil tercatat yang belum pernah dilihat pengirim; kosong = boleh ditulis."""
    if seen is None and not otomatis:
        return {}
    dilihat = {str(s) for s in seen or [] if s}
    for b in bagian_dari(part):
        at, _by, kunci, _foto = KOLOM[b]
        if line.get(at) and line[at] not in dilihat and (line.get(kunci) or "") not in dilihat:
            return tercatat(line, b)
    return {}


def untuk_layar(hasil: Dict[str, Any]) -> Dict[str, Any]:
    return {**hasil, "photos": [{k: f.get(k) for k in ("id", "ref", "filename", "content_type")} for f in hasil.get("photos") or []]}


def tanda_baru(part: str, kunci: str) -> Dict[str, Any]:
    return {KOLOM[b][2]: kunci or "" for b in bagian_dari(part)}


def arsip(line: Dict[str, Any], part: str, oleh: str) -> Dict[str, Any]:
    """`{hasil_lama}` untuk ditulis bersama hasil barunya; kosong bila yang digantikan belum ada atau hasilnya sendiri."""
    lama = [{**h, "replaced_by": oleh, "replaced_at": now_iso()} for h in (tercatat(line, b) for b in bagian_dari(part)) if h and h["by"] != oleh]
    return {"hasil_lama": ([*(line.get("hasil_lama") or []), *lama])[-MAKS_LAMA:]} if lama else {}


def kalimat_ganti(line: Dict[str, Any], part: str, oleh: str) -> str:
    """Catatan riwayat bila hasil orang lain digantikan."""
    nama = sorted({h["by"] for h in (tercatat(line, b) for b in bagian_dari(part)) if h and h["by"] and h["by"] != oleh})
    return f"menggantikan hasil {' dan '.join(nama)}" if nama else ""
