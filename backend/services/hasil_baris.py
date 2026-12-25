"""Hasil satu baris SPK inspeksi (G3-C): satu simpan = satu hasil utuh dari satu orang.

`ISIAN` = satu-satunya daftar isian hasil tiap bagian. Pengirim (HP dan komputer: `frontend/src/features/inspections/isianHasil.js`),
penyimpan (`inspection_service`), arsip, dan pembanding membaca daftar yang sama; kesamaannya dijaga
`tests_mem/test_GB_G3-C_hasil_utuh.py`. Yang tidak dikirim atau kosong berarti kosong: tidak ada yang diwarisi dari hasil sebelumnya.

HP dan komputer mengirim `seen` = tanda hasil yang sudah dilihat petugas waktu mulai mengisi: jam hasil yang tercatat (`qc_at` /
`md_quality_at`), ditambah kunci kirimannya sendiri yang jawabannya belum sampai. Hasil yang tercatat tidak ada di situ →
petugas belum pernah melihatnya → kirimannya ditolak (`BarisBerubah`) dan petugas memilih hasil mana yang dipakai.
Tanpa `seen` = layar versi lama: dianggap belum melihat apa pun, jadi baris yang sudah berisi tidak pernah ditulis ulang olehnya.
Layar itu diminta dimuat ulang (`PESAN_VERSI_LAMA`); kiriman antrean dan draf HP versi lama masuk pembanding seperti biasa.

Bagian cacat (QC) dan bagian warna (MD Quality) punya isian dan tandanya sendiri, jadi keduanya tidak saling menyentuh.
Hasil yang digantikan disimpan seluruhnya di `lines[].hasil_lama` berikut fotonya.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from core_utils import now_iso

# bagian → (kolom jam, kolom nama, kolom kunci kirim terakhir, kolom foto, kolom id akun)
KOLOM = {"qc": ("qc_at", "qc_by", "qc_kunci", "qc_photos", "qc_by_id"),
         "md_quality": ("md_quality_at", "md_quality_by", "md_kunci", "md_photos", "md_quality_by_id")}
MAKS_LAMA = 20
PESAN_VERSI_LAMA = "Layar ini versi lama. Muat ulang, lalu simpan lagi."
# nama isian di kiriman → letaknya di baris SPK (`kolom` atau `kolom.anak`)
ISIAN = {
    "qc": {"grade": "grade_after", "defects": "defects", "inspect_length_yard": "inspect_form.inspect_length_yard", "width_actual": "width_actual",
           "gsm_actual": "gsm_actual", "decision": "decision", "yard_split": "yard_split", "repair_note": "repair_note",
           "condition": "condition", "actual_qty": "actual_qty", "fate": "qc2.fate", "cut_from": "qc2.cut_from", "cut_to": "qc2.cut_to",
           "cut_treatment": "qc2.cut_treatment", "cause": "qc2.cause", "finding": "qc2.finding", "remark": "qc_remark"},
    "md_quality": {"color_result": "color_result", "handfeel_result": "handfeel_result", "handfeel_score": "handfeel_score",
                   "delta_e": "delta_e", "remark": "md_remark"},
}
# hitungan server yang ikut dibandingkan dan diarsipkan, dan kolom turunan yang ikut dikosongkan bersama hasilnya
_HITUNGAN = {"qc": {"points": "points_snapshot"}, "md_quality": {}}
_TURUNAN = {"qc": ("points_snapshot", "stdrt", "grade_rule"), "md_quality": ()}


def bagian_dari(part: str) -> List[str]:
    """`""` = kedua bagian diisi sekaligus."""
    return [part] if part in KOLOM else list(KOLOM)


def _nilai(line: Dict[str, Any], letak: str) -> Any:
    kolom, _, anak = letak.partition(".")
    if kolom in ("qc_remark", "md_remark") and kolom not in line:
        return line.get("remark")   # hasil lama sebelum catatan QC dan MD Quality dipisah
    return (line.get(kolom) or {}).get(anak) if anak else line.get(kolom)


def tercatat(line: Dict[str, Any], bagian: str) -> Dict[str, Any]:
    """Seluruh hasil satu bagian dalam bentuk yang sama untuk layar pembanding dan untuk arsip. Kosong bila belum ada hasil."""
    at, by, _kunci, foto, oleh = KOLOM[bagian]
    if not line.get(at):
        return {}
    return {"part": bagian, "at": line[at], "by": line.get(by) or "", "by_id": line.get(oleh) or "",
            **{k: _nilai(line, v) for k, v in {**ISIAN[bagian], **_HITUNGAN[bagian]}.items()}, "photos": list(line.get(foto) or [])}


def _kosong(v: Any) -> Any:
    return "" if isinstance(v, str) else [] if isinstance(v, list) else {} if isinstance(v, dict) else None


def kosongkan(line: Dict[str, Any], part: str) -> Dict[str, Any]:
    """Kolom hasil bagian yang akan ditulis, semuanya kosong: dasar tulisan baru, supaya isian yang tidak dikirim tidak tersisa dari
    hasil sebelumnya."""
    kolom = {k for b in bagian_dari(part) for k in (*(v.partition(".")[0] for v in ISIAN[b].values()), *_TURUNAN[b], KOLOM[b][3]) if k in line}
    out = {k: _kosong(line[k]) for k in sorted(kolom)}
    if part and line.get("remark"):   # catatan gabungan dari hasil lama menjadi milik bagian lain saja
        for b, k in (("qc", "qc_remark"), ("md_quality", "md_remark")):
            if b != part and k not in line and line.get(KOLOM[b][0]):
                out[k] = line["remark"]
        out["remark"] = ""
    return out


def milik(hasil: Dict[str, Any], actor: Dict[str, Any]) -> bool:
    """Hasil ini diisi akun yang sama? Hasil lama belum menyimpan akunnya, jadi dicocokkan dengan namanya."""
    return hasil["by_id"] == actor.get("id") if hasil.get("by_id") else bool(hasil.get("by")) and hasil["by"] == actor.get("name")


def belum_dilihat(line: Dict[str, Any], part: str, seen: Optional[List[str]]) -> Dict[str, Any]:
    """Hasil tercatat yang belum pernah dilihat pengirim; kosong = boleh ditulis. `seen` tidak dikirim = belum melihat apa pun."""
    dilihat = {str(s) for s in seen or [] if s}
    for b in bagian_dari(part):
        at, _by, kunci, _foto, _oleh = KOLOM[b]
        if line.get(at) and line[at] not in dilihat and (line.get(kunci) or "") not in dilihat:
            return tercatat(line, b)
    return {}


def untuk_layar(line: Dict[str, Any], hasil: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    return {**hasil, "sendiri": milik(hasil, actor), "ditahan": bool(line.get("hold")),
            "photos": [{k: f.get(k) for k in ("id", "ref", "filename", "content_type")} for f in hasil.get("photos") or []]}


def tanda_baru(part: str, kunci: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for b in bagian_dari(part) for k, v in ((KOLOM[b][2], kunci or ""), (KOLOM[b][4], actor.get("id") or ""))}


def _isinya(hasil: Dict[str, Any]) -> Dict[str, Any]:
    return {**{k: v or None for k, v in hasil.items() if k not in ("at", "by_id")}, "photos": [f.get("ref") for f in hasil.get("photos") or []]}


def arsip(line: Dict[str, Any], baru: Dict[str, Any], part: str, oleh: str) -> Dict[str, Any]:
    """`{hasil_lama}` untuk ditulis bersama hasil barunya (`baru` = kolom yang ditulis); kosong bila isi dan pengisinya
    tidak berubah."""
    jadi = {**line, **baru}
    lama = [{**h, "replaced_by": oleh, "replaced_at": now_iso()} for b in bagian_dari(part)
            if (h := tercatat(line, b)) and _isinya(h) != _isinya(tercatat(jadi, b))]
    return {"hasil_lama": ([*(line.get("hasil_lama") or []), *lama])[-MAKS_LAMA:]} if lama else {}


def kalimat_beda(line: Dict[str, Any], hasil: Dict[str, Any], actor: Dict[str, Any], versi_lama: bool = False) -> str:
    """Kalimat penolakan `belum_dilihat`. Hasil sendiri dari layar lain tidak disebut milik orang lain; layar versi lama belum punya
    pembanding, jadi disuruh dimuat ulang."""
    if versi_lama:
        return PESAN_VERSI_LAMA
    nomor = line.get("roll_no") or "Barang ini"
    if milik(hasil, actor):
        return f"{nomor} sudah Anda periksa juga dari layar lain. Bandingkan kedua hasil Anda, lalu pilih yang dipakai."
    return (f"{nomor} sudah diperiksa {hasil['by'] or 'petugas lain'} sesudah Anda mulai mengisi. Bandingkan kedua hasilnya, "
            "lalu pilih yang dipakai.")


def kalimat_ganti(line: Dict[str, Any], part: str, actor: Dict[str, Any]) -> str:
    """Catatan riwayat bila hasil orang lain digantikan."""
    nama = sorted({h["by"] for h in (tercatat(line, b) for b in bagian_dari(part)) if h and h["by"] and not milik(h, actor)})
    return f"menggantikan hasil {' dan '.join(nama)}" if nama else ""
