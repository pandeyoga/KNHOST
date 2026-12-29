#!/usr/bin/env python3
"""INV-UI-15 — LAYAR MEMAKAI KOMPONEN BAKU: pola buatan sendiri hanya boleh BERKURANG (ratchet, Des 2026).

MASALAH YANG DICEGAH (docs/audit/ui-2026-12)
============================================
Tiap layar merakit tabel, tombol, pop-up, isian, dan warnanya sendiri, sehingga dokumen yang sama tampil berbeda di tiap
layar dan perbaikan di satu tempat tidak sampai ke tempat lain. Bentuk bakunya kini ada di `frontend/src/components/`
(katalog: docs/gelombang-besar/KOMPONEN.md). Lima pola dihitung per berkas:

  tabel    `<table>` mentah                                         → ResponsiveTable
  pilihan  `<select>` / `<input type="date|month|time|…">` mentah   → KNSelect / FilterSelect / KNDatePicker …
  popup    `modal-card`, `fixed inset-0`, `role="dialog"`, `createPortal(` → FormModal / DetailPopup / askConfirm
  tombol   `<button>` dengan warna latar buatan sendiri             → Button / IconButton
  hex      warna `#RRGGBB` lepas di kode layar                      → kelas `kn-*` / token `--kn-*`

Aturan: jumlah per berkas per pola TIDAK BOLEH NAIK dari garis dasar; berkas atau pola baru = merah; turun = hijau.
Garis dasar hanya bisa dikencangkan (`--update`); `--init` menolak bila berkasnya sudah ada.

Pakai:
    python scripts/guardrails/verify_ui_baku.py
    python scripts/guardrails/verify_ui_baku.py --self-test
    python scripts/guardrails/verify_ui_baku.py --update     # kencangkan garis dasar (dijalankan integrator)
    python scripts/guardrails/verify_ui_baku.py --rinci      # daftar berkas dengan sisa terbanyak
"""
from __future__ import annotations

import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(__file__))
from _common import Guard, G, R, X  # noqa: E402
from _ratchet import (BASE_DIR, compare, iter_sources, load_baseline, strip_comments,  # noqa: E402
                      tightened, write_baseline)

NAME = "ui_baku"
# Rumah komponen bakunya sendiri: di sinilah pola itu memang hidup.
SHELLS = {f"components/{n}.jsx" for n in (
    "Button", "ResponsiveTable", "FormModal", "DetailModal", "DetailPopup", "ConfirmModal", "KNSelect", "KNDatePicker",
    "KNMonthPicker", "KNTimePicker", "KNDateTimePicker", "SearchInput", "MoneyInput", "MetricRow", "StatusBadge",
    "HubTabs", "PageTabs", "JendelaPortal")}   # tiga terakhir: `createPortal` mengirim tab ke bilah atas, dan tempat menggambar semua jendela
SARAN = {
    "tabel": "pakai components/ResponsiveTable.jsx",
    "pilihan": "pakai KNSelect / FilterSelect / KNDatePicker (bukan isian bawaan peramban)",
    "popup": "pakai FormModal (isi), DetailPopup (rincian), atau askConfirm (tanya)",
    "tombol": "pakai components/Button.jsx (utama · biasa · bahaya · teks), tanpa warna sendiri",
    "hex": "pakai kelas kn-* / token --kn-* (styles/tokens.css)",
}
RE_TABEL = re.compile(r"<table\b")
RE_PILIHAN = re.compile(r"<select\b|\btype=\{?[\"'](?:date|month|week|time|datetime-local)[\"']")
RE_POPUP = re.compile(r"(?<![\w-])modal-card(?![\w-])|(?<![\w.-])fixed\s+inset-0(?![\w-])|\b(?<!\[)role=[\"']dialog[\"']|\bcreatePortal\(")
RE_HEX = re.compile(r"(?<![\w&/])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![\w-])")
RE_TOMBOL = re.compile(r"<button\b")
RE_WARNA_LATAR = re.compile(
    r"(?<![\w-])(?:hover:)?bg-(?:\[[^\]]+\]|(?:red|green|blue|amber|orange|yellow|emerald|indigo|purple|violet|sky|teal|rose|slate|gray|zinc)-\d{2,3}"
    r"|black|kn-(?:action|danger|success-solid)(?![\w-]))|\bbackground(?:Color)?\s*:")
NOTE = ("Garis dasar ratchet INV-UI-15 (pola tampilan buatan sendiri per berkas: `<berkas>#<pola>`), dibuat unit U1 Des 2026. "
        "Hanya boleh TURUN; dikencangkan integrator dengan --update.")


def atribut(code: str, mulai: int) -> str:
    """Teks atribut sebuah tag pembuka: sampai `>` di luar kurung kurawal/teks (panah `=>` di dalam {} tidak menutup tag)."""
    dalam, i, kutip = 0, mulai, ""
    while i < len(code):
        c = code[i]
        if kutip:
            kutip = "" if c == kutip else kutip
        elif c in "\"'" and dalam == 0:
            kutip = c
        elif c == "{":
            dalam += 1
        elif c == "}":
            dalam -= 1
        elif c == ">" and dalam == 0:
            return code[mulai:i]
        i += 1
    return code[mulai:]


def count(text: str) -> Counter:
    code = strip_comments(text)
    n = Counter(tabel=len(RE_TABEL.findall(code)), pilihan=len(RE_PILIHAN.findall(code)),
                popup=len(RE_POPUP.findall(code)), hex=len(RE_HEX.findall(code)))
    n["tombol"] = sum(1 for m in RE_TOMBOL.finditer(code) if RE_WARNA_LATAR.search(atribut(code, m.end())))
    return +n


def current_counts() -> dict:
    return {f"{rel}#{pola}": n for rel, text in iter_sources(lambda r: r in SHELLS) for pola, n in count(text).items()}


def per_pola(files: dict) -> Counter:
    c = Counter()
    for k, n in files.items():
        c[k.rsplit("#", 1)[1]] += n
    return c


def main() -> int:
    cur = current_counts()
    if "--init" in sys.argv:
        if (BASE_DIR / f"{NAME}.json").exists():
            print(f"{R}garis dasar {NAME}.json sudah ada — tidak ditimpa. Pakai --update (hanya menurunkan).{X}")
            return 1
        p = write_baseline(NAME, cur, NOTE)
        print(f"garis dasar ditulis: {p} ({len(cur)} butir, {sum(cur.values())} pola)")
        return 0
    base = load_baseline(NAME)
    g = Guard("INV-UI-15", "layar memakai komponen baku — pola buatan sendiri hanya boleh berkurang")
    if not base:
        g.add("garis dasar scripts/guardrails/baselines/ui_baku.json tidak ada — jalankan dengan --init SEKALI.")
        return g.finish()
    g.bump(len(cur) + len(base))
    naik, baru, turun = compare(cur, base)
    for kunci, n, b in naik + baru:
        rel, pola = kunci.rsplit("#", 1)
        g.add(f"[{pola}] {rel} — {'NAIK' if b else 'BARU'} {b} → {n}: {SARAN[pola]}.")
    kini, dulu = per_pola(cur), per_pola(base)
    for pola in SARAN:
        print(f"  {pola:<8} {kini[pola]:>6} (garis dasar {dulu[pola]})")
    if turun:
        print(f"  turun di {len(turun)} butir (kencangkan dengan --update)")
    if "--rinci" in sys.argv:
        for kunci, n in sorted(cur.items(), key=lambda x: -x[1])[:40]:
            print(f"    {n:>4}  {kunci}")
    if "--update" in sys.argv and not naik and not baru:
        print(f"  garis dasar dikencangkan: {write_baseline(NAME, tightened(cur, base), NOTE)}")
    return g.finish()


def self_test() -> int:
    gagal = 0

    def cek(nama, ok):
        nonlocal gagal
        print(f"  {'✓' if ok else '✗'} {nama}")
        gagal += 0 if ok else 1

    cek("tabel mentah terhitung", count('<table className="data-table">')["tabel"] == 1)
    cek("select & tanggal bawaan terhitung", count('<select/><input type="date"/><input type={"month"}/>')["pilihan"] == 3)
    cek("isian teks biasa tidak dihitung", count('<input type="text" /><KNSelect />')["pilihan"] == 0)
    cek("pemilih CSS bukan pop-up", count("const P = '[role=\"dialog\"], .modal-overlay';")["popup"] == 0)
    cek("pop-up sendiri terhitung", count('<div className="fixed inset-0"><div role="dialog" className="modal-card" />')["popup"] == 3)
    cek("tombol berwarna sendiri terhitung", count('<button onClick={() => a > b} className="bg-[#0058CC] p-2">x</button>')["tombol"] == 1)
    cek("tombol bergaya latar lewat style terhitung", count('<button style={{ background: warna }}>x</button>')["tombol"] == 1)
    cek("tombol baku & latar lembut tidak dihitung",
        count('<button className="primary-button">x</button><button className="hover:bg-kn-action-soft">y</button>')["tombol"] == 0)
    cek("warna di dalam isi tombol bukan warna tombol", count('<button className="ghost-button"><i className="bg-red-500" /></button>')["tombol"] == 0)
    cek("hex terhitung per kejadian", count('const A = "#0058CC"; <p className="text-[#FFF] bg-[#12345678]" />')["hex"] == 3)
    cek("nomor (#12) & jangkar tautan bukan warna", count('<a href="/x#abcdefg">#12</a>')["hex"] == 0)
    cek("komentar tidak dihitung", not count('// <table> #0058CC\n/* <select> */'))
    naik, baru, turun = compare({"a#hex": 3, "b#tabel": 1, "c#hex": 1}, {"a#hex": 2, "c#hex": 2})
    cek("naik, baru, dan turun dibedakan", (naik, baru, turun) == ([("a#hex", 3, 2)], [("b#tabel", 1, 0)], [("c#hex", 1, 2)]))
    cek("--update hanya menurunkan", tightened({"a#hex": 5, "c#hex": 1}, {"a#hex": 2, "c#hex": 2, "d#hex": 1}) == {"a#hex": 2, "c#hex": 1})
    print(f"{G if not gagal else R}  SELF-TEST {'HIJAU' if not gagal else 'MERAH'} ({gagal} gagal){X}")
    return gagal


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(1 if self_test() else 0)
    raise SystemExit(main())
