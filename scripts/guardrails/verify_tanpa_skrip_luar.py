#!/usr/bin/env python3
"""INV-UI-LUAR-01 — halaman aplikasi hanya memuat berkas dari server sendiri (tanpa skrip, gaya, atau huruf pihak luar).

Yang dicegah: temuan DP-02 (audit 22 Des 2026). Halaman induk memuat dua skrip pihak luar peninggalan alat pembuat awal,
salah satunya perekam sesi. Skrip luar berjalan dengan hak yang sama dengan aplikasi: bisa membaca layar gaji, harga pokok,
dan data pelanggan, dan bisa berubah isinya kapan saja tanpa rilis di sini.

ATURAN (statik, tanpa server):
  A. HTML (`frontend/public/**/*.html`, juga hasil build bila ada): tidak ada `<script src>`, `<link>` pemuat berkas, atau
     `<iframe src>` ke alamat luar, dan skrip sebaris tidak menyebut alamat luar.
  B. CSS (`frontend/public`, `frontend/src`): tidak ada `@import` atau `url(...)` ke alamat luar. Huruf ada di
     `frontend/public/fonts`.
  C. JavaScript (`frontend/public`, `frontend/src`): tidak memuat berkas `.js`/`.mjs` dari alamat luar, dan tidak menyebut
     layanan perekam/pengukur kunjungan.
Tautan yang diklik pengguna (WhatsApp, Google Maps) dan gambar peta OpenStreetMap bukan skrip, jadi tidak diperiksa.
Tidak ada daftar pengecualian: bila suatu hari perlu skrip luar, itu keputusan pemilik, bukan baris tambahan di sini.

    python scripts/guardrails/verify_tanpa_skrip_luar.py [--self-test] [--build <folder hasil build>]
"""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from _common import FRONTEND, ROOT, Guard  # noqa: E402

LUAR = r"(?:https?:)?//"
KOMENTAR_HTML = re.compile(r"<!--.*?-->", re.S)
KOMENTAR_CSS = re.compile(r"/\*.*?\*/", re.S)
TAG_SRC = re.compile(rf"<(script|iframe)\b[^>]*?\bsrc\s*=\s*[\"']?({LUAR}[^\"'\s>]+)", re.I | re.S)
TAG_LINK = re.compile(r"<link\b[^>]*>", re.I | re.S)
REL_PEMUAT = re.compile(r"\brel\s*=\s*[\"']?[^\"'>]*\b(stylesheet|preconnect|dns-prefetch|preload|modulepreload|prefetch)\b", re.I)
HREF_LUAR = re.compile(rf"\bhref\s*=\s*[\"']?({LUAR}[^\"'\s>]+)", re.I)
SKRIP_SEBARIS = re.compile(r"<script\b(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script>", re.I | re.S)
ALAMAT = re.compile(r"https?://[^\s\"'`<>)]+", re.I)
CSS_LUAR = re.compile(rf"@import\s+(?:url\(\s*)?[\"']?({LUAR}[^\"'\s)]+)|url\(\s*[\"']?({LUAR}[^\"'\s)]+)", re.I)
JS_LUAR = re.compile(r"[\"'`](https?://[^\"'`\s]+\.m?js(?:\?[^\"'`\s]*)?)[\"'`]", re.I)
IMPOR_LUAR = re.compile(rf"\b(?:importScripts|import)\s*\(\s*[\"'`]({LUAR}[^\"'`\s]+)", re.I)
PEREKAM = re.compile(r"\b(posthog|googletagmanager|google-analytics|hotjar|clarity\.ms|fullstory|logrocket|mixpanel|"
                     r"connect\.facebook\.net|emergent-main|emergent\.sh)\b", re.I)


def _baris(teks: str, posisi: int) -> int:
    return teks.count("\n", 0, posisi) + 1


def _kosongkan(teks: str, pola: re.Pattern) -> str:
    """Buang komentar tanpa menggeser nomor baris."""
    return pola.sub(lambda m: "\n" * m.group(0).count("\n"), teks)


def periksa_html(teks: str):
    t = _kosongkan(teks, KOMENTAR_HTML)
    out = [(_baris(t, m.start()), f"<{m.group(1).lower()}> memuat {m.group(2)}") for m in TAG_SRC.finditer(t)]
    for m in TAG_LINK.finditer(t):
        h = HREF_LUAR.search(m.group(0))
        if h and REL_PEMUAT.search(m.group(0)):
            out.append((_baris(t, m.start()), f"<link> memuat {h.group(1)}"))
    for m in SKRIP_SEBARIS.finditer(t):
        kena = ALAMAT.search(m.group(1)) or PEREKAM.search(m.group(1))
        if kena:
            out.append((_baris(t, m.start(1) + kena.start()), f"skrip sebaris menyebut {kena.group(0)}"))
    return out


def periksa_css(teks: str):
    t = _kosongkan(teks, KOMENTAR_CSS)
    return [(_baris(t, m.start()), f"gaya memuat {m.group(1) or m.group(2)}") for m in CSS_LUAR.finditer(t)]


def periksa_js(teks: str):
    out = [(_baris(teks, m.start()), f"memuat skrip {m.group(1)}") for rx in (JS_LUAR, IMPOR_LUAR) for m in rx.finditer(teks)]
    return out + [(_baris(teks, m.start()), f"menyebut perekam/pengukur kunjungan '{m.group(1)}'") for m in PEREKAM.finditer(teks)]


PEMERIKSA = {".html": periksa_html, ".css": periksa_css, ".js": periksa_js, ".jsx": periksa_js, ".mjs": periksa_js}


def berkas(build: Path):
    for akar in (FRONTEND / "public", FRONTEND / "src"):
        for p in sorted(akar.rglob("*")):
            if p.suffix in PEMERIKSA and "__tests__" not in p.parts and ".test." not in p.name and p.is_file():
                yield p
    # Hasil build: halaman & gaya saja (JS gabungan memuat teks pustaka yang bukan pemuatan berkas).
    if build.is_dir():
        for p in sorted(build.rglob("*")):
            if p.suffix in (".html", ".css") and p.is_file():
                yield p


def uji_diri() -> int:
    merah = [(periksa_html, '<script src="https://a.b/x.js"></script>'), (periksa_html, "<script src=//a.b/x.js></script>"),
             (periksa_html, '<link href="https://fonts.googleapis.com/css2?f=A" rel="stylesheet" />'),
             (periksa_html, '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />'),
             (periksa_html, '<script>\n p.src = "https://us.i.contoh.com" + "/static/array.js";\n</script>'),
             (periksa_html, '<iframe src="https://a.b/c"></iframe>'),
             (periksa_css, "@import url('https://fonts.googleapis.com/css2?family=A');"), (periksa_css, '@import "//a.b/c.css";'),
             (periksa_css, "@font-face { src: url(https://a.b/c.woff2) }"),
             (periksa_js, 's.src = "https://cdn.contoh.com/lib.min.js";'), (periksa_js, "importScripts('https://a.b/sw')"),
             (periksa_js, "window.posthog.capture('x')")]
    hijau = [(periksa_html, '<!-- <script src="https://a.b/x.js"></script> --><link rel="stylesheet" href="%PUBLIC_URL%/fonts/fonts.css" />'),
             (periksa_html, '<script defer src="/static/js/main.js"></script><script>window.print();</script>'),
             (periksa_css, "/* https://a.b */ .x { background: url(./a.png) } .y { background: url(\"data:image/svg+xml,x\") }"),
             (periksa_js, "const u = `https://wa.me/${n}`; const m = 'https://www.google.com/maps?q=1'; import('./x.js')"),
             (periksa_js, 'L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png")')]
    gagal = [f"tidak tertangkap: {t}" for f, t in merah if not f(t)] + [f"salah tuduh: {t} → {f(t)}" for f, t in hijau if f(t)]
    for x in gagal:
        print("  [FAIL] SELF-TEST", x)
    if not gagal:
        print(f"  [PASS] SELF-TEST: {len(merah)} pelanggaran tertangkap, {len(hijau)} pemakaian sah tidak salah tuduh.")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv and uji_diri():
        return 1
    build = Path(sys.argv[sys.argv.index("--build") + 1]) if "--build" in sys.argv else FRONTEND / "build"
    g = Guard("INV-UI-LUAR-01", "Halaman aplikasi tanpa skrip, gaya, atau huruf pihak luar")
    for p in berkas(build):
        g.bump()
        for baris, pesan in PEMERIKSA[p.suffix](p.read_text(encoding="utf-8", errors="ignore")):
            nama = p.relative_to(ROOT) if ROOT in p.parents else p
            g.add(f"{nama}:{baris} — {pesan}. Simpan berkasnya di server sendiri (`frontend/public`) atau pasang paketnya.")
    # Huruf yang disebut `fonts.css` harus benar-benar ada: berkas yang hilang tidak menimbulkan galat, hanya huruf yang berubah.
    huruf = FRONTEND / "public" / "fonts" / "fonts.css"
    for nama in re.findall(r"url\(\./([^)]+)\)", huruf.read_text(encoding="utf-8")) if huruf.exists() else []:
        g.bump()
        if not (huruf.parent / nama).is_file():
            g.add(f"frontend/public/fonts/fonts.css — berkas huruf {nama} tidak ada.")
    return g.finish()


if __name__ == "__main__":
    raise SystemExit(main())
