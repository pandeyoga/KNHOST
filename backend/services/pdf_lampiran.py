"""P1-E (N2) — lampiran Daftar Kemasan dibagi menurut tinggi barisnya, supaya "Lampiran x/y" = lembar kertas yang tercetak.

Kode atau nama barang yang panjang memakan dua-tiga baris; pembagian tetap 30 roll dulu membuat satu lampiran tumpah ke lembar
kedua ("7 lembar" tercetak 13). Pembagian ini TATA LETAK, dihitung sesudah sidik isi dokumen: resolver tetap menyimpan isinya
seperti semula, jadi tanda tangan pada surat jalan lama tidak gugur.
"""
import re
from typing import Any, Dict, List

UKURAN_PT = {"A4": (595.0, 842.0), "A5": (420.0, 595.0), "LETTER": (612.0, 792.0), "LEGAL": (612.0, 1008.0), "F4": (609.0, 935.0)}
MM = 72 / 25.4
SISI, ATAS_BAWAH = 6.0, 8.4          # tepi sel kiri+kanan dan atas+bawah termasuk garis (pt), sama dengan `.appendix table.pas`
KEPALA = 84.0                        # judul, subjudul, kepala tabel
MAKS_BARIS = 34
LENTUR = ("kode", "nama", "warna")   # kolom yang boleh menulis lebih dari satu baris


def _lebar(teks: Any, pt: float) -> float:
    """Perkiraan lebar tulisan, memakai huruf paling lebar yang mungkin terpakai (DejaVu Serif)."""
    return pt * sum(1.10 if c in "WM@%" else 0.78 if c.isupper() else 0.38 if c in " .,:;'|il-()/" else 0.65 for c in str(teks or ""))


def _baris(teks: Any, lebar: float, pt: float) -> int:
    n, isi = 1, 0.0
    for kata in re.findall(r"[^\s-]*-(?=\D)|\S+\s*|\s+", str(teks or "")):
        w = _lebar(kata.rstrip(), pt)
        if isi and isi + w > lebar:
            n, isi = n + 1, 0.0
        while w > lebar:
            n, w = n + 1, w - lebar
        isi += w + (_lebar(" ", pt) if kata[-1:].isspace() else 0)
    return n


def _lebar_kolom(cols: List[Dict[str, Any]], rows: List[Dict[str, Any]], tersedia: float, pt: float) -> Dict[str, float]:
    """Kolom angka/nomor selebar isinya; kode, nama, dan warna berbagi sisanya menurut panjang isinya."""
    alami = {c["key"]: SISI + 1 + max([max(_lebar(k.upper(), 8) for k in str(c["label"]).split())]
                                  + [_lebar(r.get(c["key"]), pt) for r in rows]) for c in cols}
    kaku = {k: min(v, 110.0) for k, v in alami.items() if k not in LENTUR}
    lentur = {k: min(v, 320.0) for k, v in alami.items() if k in LENTUR}
    sisa = max(tersedia - sum(kaku.values()), tersedia * 0.35)
    jumlah = sum(lentur.values()) or 1.0
    out = {**kaku, **{k: max(v / jumlah * sisa, 52.0) for k, v in lentur.items()}}
    skala = tersedia / sum(out.values())
    return {k: v * skala for k, v in out.items()}


def susun(doc: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Bagi ulang lampiran Daftar Kemasan `doc` menurut kertas dan huruf templat `cfg`. Lampiran jenis lain tidak disentuh."""
    acuan, lama = doc.get("_kemasan"), doc.get("appendix") or []
    rows = [r for a in lama for r in a["items"]]
    if not acuan or not rows:
        return doc
    pt = float((cfg.get("table") or {}).get("font_size") or 9)
    lebar, tinggi = UKURAN_PT.get(str(cfg.get("paper_size") or "A4").upper(), UKURAN_PT["A4"])
    if cfg.get("orientation") == "landscape":
        lebar, tinggi = tinggi, lebar
    m = {s: float(cfg.get(f"margin_{s}") or 0) * MM for s in ("top", "right", "bottom", "left")}
    cols = lama[0]["columns"]
    w = _lebar_kolom(cols, rows, lebar - m["left"] - m["right"], pt)
    judul = _baris(f"Lampiran 99/99 · Daftar Kemasan {acuan['number']}".upper(), lebar - m["left"] - m["right"], 13)
    muat = max(tinggi - m["top"] - m["bottom"] - KEPALA - 16 * (judul - 1), 120.0)
    lembar, isi = [[]], 0.0
    for r in rows:
        h = ATAS_BAWAH + 1.2 * pt * max(_baris(r.get(c["key"]), w[c["key"]] - SISI, pt) for c in cols)
        if lembar[-1] and (isi + h > muat or len(lembar[-1]) >= MAKS_BARIS):
            lembar.append([])
            isi = 0.0
        lembar[-1].append(r)
        isi += h
    kolom = [{**c, "lebar": round(100 * w[c["key"]] / sum(w.values()), 2)} for c in cols]
    n = len(lembar)
    return {**doc, "appendix": [{
        "title": f"Lampiran {i}/{n} · Daftar Kemasan {acuan['number']}",
        "subtitle": f"Roll {p[0]['no']}–{p[-1]['no']} dari {len(rows)} · {acuan['keterangan']}", "columns": kolom, "items": p}
        for i, p in enumerate(lembar, 1)],
        "meta": [{**x, "value": f"{n} lembar daftar kemasan · {len(rows)} roll"} if x.get("label") == "Lampiran" else x
                 for x in doc.get("meta") or []]}
