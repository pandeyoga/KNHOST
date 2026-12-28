#!/usr/bin/env python3
"""INV-UI-19 — TAMPILAN TETAP RAPI SAAT KOSONG DAN SAAT BANYAK (pemilik 28 Des 2026, T-11, T-21, T-27, T-28, T-33, T-38).

MASALAH YANG DICEGAH
====================
Layar dirapikan dengan data contoh yang selalu penuh, jadi dua keadaan yang paling sering dilihat pemilik tidak pernah diperiksa: pesan
kosong punya 26 bentuk, dan 48 daftar memanjang tanpa halaman. Bentuknya kini satu: `components/EmptyState.jsx` untuk kosong,
`components/ResponsiveTable.jsx` dan `components/Papan.jsx` untuk halaman. Penjaga ini membaca kodenya:

  bentuk   rupa pesan kosong (`.kn-empty-icon|title|text`) hanya diatur di styles/standard.css
  halaman  daftar yang barisnya sudah dibagi (`pageRows`, `paged.items`, …) dan pager-nya di luar tabel wajib `halaman={false}`, supaya
           tidak ada dua pager
  koma     gramasi dan lebar ditulis lewat `formatQty`/`tampilAngka`, bukan angka mentah ("1.48 m")
  teks     "Belum ada …" sebagai teks biasa di dalam <p>, <td>, <span>, <div>, <li> (garis dasar per berkas, hanya boleh TURUN)

Ukuran nyata di peramban pada tiga keadaan data dan tiga ukuran layar: `scripts/ui/ukur_keadaan.js`.

Pakai:
    python scripts/guardrails/verify_ui_keadaan.py
    python scripts/guardrails/verify_ui_keadaan.py --self-test
    python scripts/guardrails/verify_ui_keadaan.py --update     # kencangkan garis dasar
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import Guard  # noqa: E402
from _ratchet import (BASE_DIR, SRC, compare, iter_sources, load_baseline, strip_comments,  # noqa: E402
                      tightened, write_baseline)
from verify_ui_satu_bentuk import atribut  # noqa: E402

NAME = "ui_kosong_teks"
NOTE = ("Garis dasar ratchet INV-UI-19: pesan \"Belum ada …\" yang ditulis sebagai teks biasa per berkas (rincian dan isian kecil). "
        "Hanya boleh TURUN; layar baru memakai EmptyState atau `empty` di ResponsiveTable.")
RUMAH_KOSONG = "standard.css"
# Komponen yang memang memuat kata itu sebagai isi pilihan atau pesan khas (isi dropdown, lonceng, foto).
LUAR_TEKS = {"components/EmptyState.jsx", "components/KNSelect.jsx", "components/KNMultiSelect.jsx"}

# Sedang dirombak unit lain (pemilih kain, T-29); hapus dari daftar ini sesudah angkanya memakai formatQty.
KOMA_NANTI = {"components/BaseFabricPicker.jsx"}

RE_RUPA = re.compile(r"\.kn-empty-(?:icon|title|text)\b")
RE_TEKS = re.compile(r"<(p|td|span|div|li)\b(?:[^<>{}]|\{[^{}]*\}|\{(?:[^{}]|\{[^{}]*\})*\})*>\s*(?:\{[^{}<>]*\?\s*[\"'`])?(?:Belum ada|Tidak ada|Belum pernah ada|Kosong\.)")
RE_TABEL = re.compile(r"<ResponsiveTable\b")
RE_BARIS_DIBAGI = re.compile(r"\brows=\{\s*(?:\w+\.)?(?:pageRows)\s*\}|\brows=\{\s*(?:paged|halaman|h)\.items\s*\}")
RE_PAGER = re.compile(r"PaginationBar|KNPager|[pP]ager\b")
RE_ANGKA_MENTAH = re.compile(r"\$\{\s*(?!format|tampil|angka)[\w.?]*(?:gramasi|lebar|gsm_standard|width_standard)\s*\}\s*(?:gsm|cm|m)\b")


def periksa_jsx(text: str, rel: str = "") -> list:
    code = strip_comments(text)
    s = []
    for m in RE_TABEL.finditer(code):
        a = atribut(code, m.end())
        if RE_BARIS_DIBAGI.search(a) and not RE_PAGER.search(a) and not re.search(r"\bhalaman=\{false\}", a):
            s.append("[halaman] barisnya sudah dibagi halaman tetapi pager-nya di luar tabel; taruh di `footer` atau tulis `halaman={false}`")
    if rel not in KOMA_NANTI and RE_ANGKA_MENTAH.search(code):
        s.append(f"[koma] `{RE_ANGKA_MENTAH.search(code).group(0)}` menulis angka mentah (titik desimal); pakai formatQty(…)")
    return s


def buang_isi_empty(code: str) -> str:
    """`empty={<span …>Belum ada …</span>}` di ResponsiveTable sudah menjadi bentuk bersama: isinya tidak dihitung."""
    keluar, i = [], 0
    for m in re.finditer(r"\bempty=\{", code):
        if m.start() < i:
            continue
        dalam, j = 0, m.end() - 1
        while j < len(code):
            dalam += {"{": 1, "}": -1}.get(code[j], 0)
            j += 1
            if dalam == 0:
                break
        keluar.append(code[i:m.start()])
        i = j
    return "".join(keluar) + code[i:]


def hitung_teks(rel: str, text: str) -> int:
    return 0 if rel in LUAR_TEKS else len(RE_TEKS.findall(buang_isi_empty(strip_comments(text))))


def periksa_css(nama: str, text: str) -> list:
    css = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    if nama == RUMAH_KOSONG:
        return []
    return [f"[bentuk] `{' '.join(sel.split())[:80]}` mengatur rupa pesan kosong; tempatnya hanya styles/{RUMAH_KOSONG}"
            for sel in re.findall(r"([^{}]+)\{", css) if RE_RUPA.search(sel)]


def main() -> int:
    g = Guard("INV-UI-19", "tampilan tetap rapi saat kosong dan saat banyak")
    n, kini = 0, {}
    for rel, text in iter_sources(lambda r: False):
        n += 1
        for x in periksa_jsx(text, rel):
            g.add(f"{rel} — {x}")
        k = hitung_teks(rel, text)
        if k:
            kini[rel] = k
    for f in sorted(SRC.rglob("*.css")):
        n += 1
        for x in periksa_css(f.name, f.read_text(encoding="utf-8")):
            g.add(f"{f.relative_to(SRC)} — {x}")
    dasar = load_baseline(NAME)
    if "--init" in sys.argv:
        if (BASE_DIR / f"{NAME}.json").exists():
            print("Garis dasar sudah ada; pakai --update.")
            return 1
        write_baseline(NAME, kini, NOTE)
        dasar = kini
    if "--update" in sys.argv:
        write_baseline(NAME, tightened(kini, dasar), NOTE)
    naik, baru, turun = compare(kini, dasar)
    for rel, k, b in naik + baru:
        g.add(f"{rel} — [teks] {k} pesan kosong berupa teks biasa (garis dasar {b}); pakai EmptyState atau `empty` di ResponsiveTable")
    print(f"  pesan kosong teks biasa: {sum(kini.values())} (garis dasar {sum(dasar.values())}{', turun di ' + str(len(turun)) + ' berkas' if turun else ''})")
    g.bump(n)
    return g.finish()


def self_test() -> int:
    gagal = 0

    def cek(nama, ok):
        nonlocal gagal
        print(f"  {'✓' if ok else '✗'} {nama}")
        gagal += 0 if ok else 1

    ada = lambda t, k: any(k in x for x in periksa_jsx(t))   # noqa: E731
    teks = lambda t: hitung_teks("features/x/Baru.jsx", t)   # noqa: E731
    cek("pesan kosong di <p> = dihitung", teks('<p className="x" data-testid={`a-${b}`}>Belum ada retur.</p>') == 1)
    cek("pesan kosong di balik pilihan = dihitung", teks('<div className="x">{q ? "Tidak ada yang cocok." : "Belum ada."}</div>') == 1)
    cek("EmptyState = tidak dihitung", teks('<EmptyState title="Belum ada retur." />') == 0)
    cek("`empty` di tabel = tidak dihitung", teks('<ResponsiveTable empty="Belum ada retur." rows={rows} />') == 0)
    cek("teks di dalam `empty={<span>…}` = tidak dihitung", teks('<ResponsiveTable empty={<span data-testid="a">Belum ada retur.</span>} rows={rows} />') == 0)
    cek("di komentar = tidak dihitung", teks("// <p>Belum ada</p>") == 0)
    cek("pager di luar tabel tanpa halaman={false} = merah", ada("<ResponsiveTable rows={d.pageRows} columns={k} />", "[halaman]"))
    cek("pager di luar tabel dengan halaman={false} = hijau", not ada("<ResponsiveTable halaman={false} rows={d.pageRows} columns={k} />", "[halaman]"))
    cek("pager di kaki tabel = hijau", not ada("<ResponsiveTable rows={d.pageRows} footer={<PaginationBar {...d.pager} />} />", "[halaman]"))
    cek("daftar yang dimuat semua = hijau", not ada("<ResponsiveTable rows={rows} columns={k} />", "[halaman]"))
    cek("lebar mentah = merah", ada("const x = `${family.lebar} m`;", "[koma]"))
    cek("lebar diformat = hijau", not ada("const x = `${formatQty(family.lebar)} m`;", "[koma]"))
    cek("CSS lain mengatur ikon kosong = merah", bool(periksa_css("components.css", ".rt-state .kn-empty-icon { width: 9px; }")))
    cek("CSS lain mengatur alasnya = hijau", not periksa_css("components.css", ".rt-state > .kn-empty { background: #fff; }"))
    cek("standard.css = hijau", not periksa_css("standard.css", ".kn-empty-icon { width: 48px; }"))
    print("SELF-TEST", "GAGAL" if gagal else "lolos")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else main())
