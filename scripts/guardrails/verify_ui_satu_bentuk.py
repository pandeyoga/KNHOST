#!/usr/bin/env python3
"""INV-UI-18 — SATU BENTUK UNTUK SEMUA LAYAR, JENDELA, DAN HP (pemilik 27 Des 2026: kepala tabel biru tua).

MASALAH YANG DICEGAH
====================
Pemilik bertanya bagaimana memastikan rancangan sampai ke semua halaman termasuk jendela. Jawabannya: tiap bentuk digambar di SATU
tempat dan layar tidak boleh menggambarnya sendiri. INV-UI-11/15 menghitung sisa pola lama (hanya boleh turun); penjaga ini tanpa
garis dasar, jadi satu pelanggaran = merah:

  tabel     `<table>` hanya di komponen tabel bersama; layar memakai ResponsiveTable
  kepala    warna `thead`/`th` hanya di styles/components.css, lewat token `--kn-head`; `<thead>`/`<th>` tidak berwarna sendiri. Aturannya
            hanya untuk tabel data (`.data-table`): `<table>` telanjang tidak diwarnai, supaya kalender tidak ikut biru tua (T-21)
  palet     src/index.css (warna `components/ui/`) hanya merujuk token `--kn-*`; tidak ada palet kedua
  token     nilai warna biru tua ditulis sekali, di styles/tokens.css
  cari      ikon Search di samping `<input>`, atau `<input>` yang petunjuknya "Cari …" = kotak cari buatan sendiri; pakai SearchInput
  grafik    recharts hanya di components/Grafik.jsx; layar memberi angka dan nama, bukan sumbu, tooltip, dan warna
  jendela   cangkang jendela memakai kepala bersama; `DetailModal` tanpa `framed` hanya untuk panel terdaftar yang memakai kepala itu
  hp        kepala layar HP memakai token yang sama dengan kepala tabel
  gaya      fitur tidak punya berkas gaya sendiri: `.css` di features/ = merah. Dulu dua fitur memilikinya dan keduanya tertinggal dari
            rancangan (28 Des; Produk & Varian selesai di PRODUK-1, Tanya KN menunggu giliran)

Pengecualian ditulis di bawah beserta alasannya. Ukuran nyata di peramban: scripts/ui/ukur_bentuk.js.

Pakai:
    python scripts/guardrails/verify_ui_satu_bentuk.py
    python scripts/guardrails/verify_ui_satu_bentuk.py --self-test
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import Guard  # noqa: E402
from _ratchet import SRC, iter_sources, strip_comments  # noqa: E402

# Boleh menulis `<table>`: komponen tabel bersama, lembar ukur inspeksi (isian per sel), dan pratinjau dokumen (tabel polos seperti cetakan).
TABEL = {"components/ResponsiveTable.jsx", "features/inspections/InspectSheetGrid.jsx", "features/documents/preview/previewParts.jsx",
         "utils/docPrint.js"}   # halaman cetak yang berdiri sendiri
# Kotak cari yang bukan saringan daftar: menu samping, pemilih PT, isi dropdown, kode pos, dan pemilih toko.
CARI = {"components/SearchInput.jsx", "components/CoreWidgets.jsx", "components/EntitySwitcher.jsx", "components/KNSelect.jsx",
        "components/LocationFields.jsx", "features/crm/picker/TokoPicker.jsx"}
# Panel rincian yang juga dipakai di luar jendela: berkas pemanggil → berkas panel yang wajib memakai kepala bersama.
PANEL = {
    "features/finance/cases/FinanceCasesView.jsx": "features/finance/cases/CaseDetailPanel.jsx",
    "features/finance/interco/IntercoView.jsx": "features/finance/interco/IntercoDetailPanel.jsx",
    "features/approvals/ApprovalDecisionModal.jsx": "features/approvals/ApprovalDecisionModal.jsx",
    "features/wms/InventoryStockView.jsx": "features/wms/inventory/StockCardPanel.jsx",
    "features/wms/inventory/MovementReport.jsx": "features/wms/inventory/StockCardPanel.jsx",
    "features/purchasing/VendorBillsView.jsx": "features/purchasing/VendorBillDetailPanel.jsx",
    "features/purchasing/contrabon/ContraBonsView.jsx": "features/purchasing/contrabon/ContraBonDetailPanel.jsx",
}
CANGKANG = ["components/FormModal.jsx", "components/DetailModal.jsx", "components/ConfirmModal.jsx", "components/DetailPopup.jsx",
            "components/DetailDrawer.jsx", "components/ui/dialog.jsx"]
# Berkas gaya milik fitur yang masih menunggu dipindahkan. Daftar ini hanya boleh berkurang.
GAYA_FITUR = {"features/tanya/tanya.css"}
RUMAH_KEPALA = "components.css"
RUMAH_GRAFIK = "components/Grafik.jsx"

RE_TABEL = re.compile(r"<table[\s>]")
RE_KEPALA_JSX = re.compile(r"<(?:thead|th)\b[^>]*(?:\bbg-(?!transparent)|background)")
RE_CARI = re.compile(r"<Search\b[^>]*/>(?:(?!</(?:div|label|span)>).){0,260}<(?:input|Input)\b", re.S)
RE_PETUNJUK_CARI = re.compile(r"(?:placeholder|aria-label)=(?:\{[^\"'`}]*)?[\"'`]Cari\b")
RE_RECHARTS = re.compile(r"from\s+[\"']recharts")
RE_RINCIAN = re.compile(r"<DetailModal\b")
RE_BLOK = re.compile(r"([^{}]+)\{([^{}]*)\}")
RE_PILIH_KEPALA = re.compile(r"(?<![\w-])(?:thead|th)(?![\w-])")
RE_KELAS_KEPALA = re.compile(r"\.(?:data-table|kn-tabel-polos|kn-kepala-baris|rt|col-sticky-end)(?![\w-])")
RE_WARNA = re.compile(r"(?:^|;)\s*(?:background(?:-color)?|color)\s*:\s*([^;]+)")


def atribut(code: str, mulai: int) -> str:
    dalam = 0
    for i in range(mulai, len(code)):
        c = code[i]
        if c == "{":
            dalam += 1
        elif c == "}":
            dalam -= 1
        elif c == ">" and dalam == 0 and code[i - 1] != "=":
            return code[mulai:i]
    return code[mulai:]


def tag_input(code: str) -> list:
    """Isi tiap tag `<input …>`: `>` di dalam {…} (panah fungsi) bukan akhir tag."""
    return [atribut(code, m.end()) for m in re.finditer(r"<input\b", code)]


def periksa_jsx(rel: str, text: str) -> list:
    code = strip_comments(text)
    s = []
    if rel not in TABEL and RE_TABEL.search(code):
        s.append("[tabel] `<table>` ditulis sendiri; pakai ResponsiveTable")
    if RE_KEPALA_JSX.search(code):
        s.append("[kepala] `<thead>`/`<th>` memberi warna sendiri; warnanya dari styles/components.css")
    if rel not in CARI and RE_CARI.search(code):
        s.append("[cari] kotak cari dirakit sendiri; pakai SearchInput")
    elif rel not in CARI and any(RE_PETUNJUK_CARI.search(x) for x in tag_input(code)):
        s.append('[cari] <input> berpetunjuk "Cari …"; pakai SearchInput')
    if rel != RUMAH_GRAFIK and RE_RECHARTS.search(code):
        s.append("[grafik] recharts dipakai langsung; pakai components/Grafik.jsx")
    if rel != "components/DetailModal.jsx":
        for m in RE_RINCIAN.finditer(code):
            a = atribut(code, m.end())
            if re.search(r"\bshowClose\b", a):
                s.append("[jendela] `showClose` sudah tidak ada; tombol tutup selalu milik kepala jendela")
            if not re.search(r"\bframed\b", a) and rel not in PANEL:
                s.append("[jendela] DetailModal tanpa `framed`; tambahkan `framed` supaya kepalanya sama dengan jendela lain")
    return s


def periksa_css(nama: str, text: str, token: str) -> list:
    css = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    s = []
    if nama != "tokens.css" and token and token.lower() in css.lower():
        s.append(f"[token] {token} ditulis langsung; pakai var(--kn-head)")
    if nama != RUMAH_KEPALA:
        for sel, isi in RE_BLOK.findall(css):
            if RE_PILIH_KEPALA.search(sel) and RE_WARNA.search(isi):
                s.append(f"[kepala] `{' '.join(sel.split())[:80]}` mewarnai kepala tabel; tempatnya hanya styles/{RUMAH_KEPALA}")
    return s


def periksa_kepala_global(text: str) -> list:
    """Aturan di components.css yang mewarnai kepala SEMUA `<table>`, bukan hanya tabel data."""
    css = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    s = []
    for sel, isi in RE_BLOK.findall(css):
        if not (RE_PILIH_KEPALA.search(sel) and RE_WARNA.search(isi)):
            continue
        for satu in re.split(r",(?![^()]*\))", sel):
            if RE_PILIH_KEPALA.search(satu) and not RE_KELAS_KEPALA.search(satu):
                s.append(f"[kepala] `{' '.join(satu.split())[:80]}` mengenai semua <table>; batasi ke `.data-table`")
    return s


def periksa_palet(text: str) -> list:
    """Isi `:root` di src/index.css: warna apa pun selain var(--kn-*) = palet kedua."""
    css = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return [f"[palet] `{n}: {v.strip()}` bukan token; pakai var(--kn-…)" for n, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", css)
            if n != "--radius" and not re.fullmatch(r"var\(--kn-[\w-]+\)", v.strip())]


def periksa_gaya_fitur(berkas) -> list:
    return [f"{rel} — [gaya] fitur punya berkas gaya sendiri; pakai komponen bersama, token, atau styles/components.css"
            for rel in sorted(berkas) if rel.startswith("features/") and rel not in GAYA_FITUR]


def main() -> int:
    g = Guard("INV-UI-18", "satu bentuk untuk semua layar, jendela, dan HP")
    n = 0
    for rel, text in iter_sources(lambda r: False):
        n += 1
        for x in periksa_jsx(rel, text):
            g.add(f"{rel} — {x}")
    baca = lambda p: (SRC / p).read_text(encoding="utf-8")   # noqa: E731
    m = re.search(r"--kn-head:\s*(#[0-9A-Fa-f]{6})", baca("styles/tokens.css"))
    token = m.group(1) if m else ""
    if not token:
        g.add("styles/tokens.css — token `--kn-head` (kepala tabel dan kepala HP) hilang")
    for f in sorted((SRC / "styles").glob("*.css")):
        n += 1
        for x in periksa_css(f.name, f.read_text(encoding="utf-8"), token):
            g.add(f"styles/{f.name} — {x}")
    for rel in CANGKANG + sorted(set(PANEL.values())):
        n += 1
        if "kn-modal-head" not in baca(rel):
            g.add(f"{rel} — [jendela] tidak memakai kepala bersama `kn-modal-head`")
    utama = re.sub(r"/\*.*?\*/", " ", baca("styles/components.css"), flags=re.S)
    if not any("var(--kn-head)" in isi for sel, isi in RE_BLOK.findall(utama) if ".data-table thead th" in sel):
        g.add("styles/components.css — [kepala] aturan kepala `.data-table` tidak memakai var(--kn-head)")
    for x in periksa_kepala_global(baca("styles/components.css")):
        g.add(f"styles/components.css — {x}")
    for x in periksa_palet(baca("index.css")):
        g.add(f"index.css — {x}")
    hp = re.sub(r"/\*.*?\*/", " ", baca("styles/mobile.css"), flags=re.S)
    if not any("var(--kn-head)" in isi for sel, isi in RE_BLOK.findall(hp) if ".m-appbar" in sel and ".topbar" in sel):
        g.add("styles/mobile.css — [hp] kepala layar HP tidak memakai var(--kn-head)")
    for x in periksa_gaya_fitur(f.relative_to(SRC).as_posix() for f in SRC.rglob("*.css")):
        g.add(x)
    g.bump(n + 3)
    return g.finish()


def self_test() -> int:
    gagal = 0

    def cek(nama, ok):
        nonlocal gagal
        print(f"  {'✓' if ok else '✗'} {nama}")
        gagal += 0 if ok else 1

    J = "features/x/Baru.jsx"
    ada = lambda t, k, rel=J: any(k in x for x in periksa_jsx(rel, t))   # noqa: E731
    cek("tabel mentah = merah", ada('<table className="data-table">', "[tabel]"))
    cek("tabel di komponen bersama = hijau", not ada("<table>", "[tabel]", "components/ResponsiveTable.jsx"))
    cek("tabel di komentar = hijau", not ada("// <table> lama", "[tabel]"))
    cek("thead berwarna = merah", ada('<thead className="bg-kn-neutral-soft">', "[kepala]"))
    cek("thead polos = hijau", not ada('<thead className="sticky">', "[kepala]"))
    cek("kotak cari rakitan = merah", ada('<div><Search size={14} /><input value={q} /></div>', "[cari]"))
    cek("ikon cari di tombol = hijau", not ada('<button><Search size={14} /> Cari</button></div><input />', "[cari]"))
    cek("input berpetunjuk Cari = merah", ada('<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Cari nomor" />', "[cari]"))
    cek("input biasa = hijau", not ada('<input placeholder="Nomor surat jalan" />', "[cari]"))
    cek("recharts di layar = merah", ada('import { Bar } from "recharts";', "[grafik]"))
    cek("recharts di Grafik.jsx = hijau", not ada('import { Bar } from "recharts";', "[grafik]", "components/Grafik.jsx"))
    cek("berkas gaya baru di features/ = merah", len(periksa_gaya_fitur(["features/catalog/catalog.css", "styles/components.css"])) == 1)
    cek("berkas gaya yang masih menunggu = hijau", periksa_gaya_fitur(sorted(GAYA_FITUR)) == [])
    cek("SearchInput = hijau", not ada("<SearchInput value={q} />", "[cari]"))
    cek("rincian tanpa framed = merah", ada('<DetailModal onClose={() => x()} label="A">', "[jendela]"))
    cek("rincian framed = hijau", not ada('<DetailModal onClose={() => x()} framed label="A">', "[jendela]"))
    cek("panel terdaftar tanpa framed = hijau", not ada("<DetailModal>", "[jendela]", "features/purchasing/VendorBillsView.jsx"))
    cek("showClose = merah", ada("<DetailModal framed showClose={false}>", "showClose"))
    css = lambda t, n="purchasing.css": periksa_css(n, t, "#23385C")   # noqa: E731
    cek("CSS lain mewarnai th = merah", bool(css(".x thead th { background: #fff; }")))
    cek("CSS lain mengatur lebar th = hijau", not css(".x thead th { white-space: normal; }"))
    cek("warna biru tua ditulis ulang = merah", bool(css(".x { background: #23385c; }")))
    cek("kelas bernama mirip (.kn-thumb) = hijau", not css(".kn-thumb { background: #fff; }"))
    cek("semua <table> diwarnai = merah", bool(periksa_kepala_global(':where(:is(#root, [role="dialog"]) table thead) th { color: var(--kn-head-text); }')))
    cek("hanya tabel data diwarnai = hijau", not periksa_kepala_global(".data-table thead th { color: var(--kn-head-text); }"))
    cek("palet kedua = merah", bool(periksa_palet(":root { --accent: 144 67% 46%; }")))
    cek("nama yang merujuk token = hijau", not periksa_palet(":root { --accent: var(--kn-action-soft); --radius: 12px; }"))
    print("SELF-TEST", "GAGAL" if gagal else "lolos")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else main())
