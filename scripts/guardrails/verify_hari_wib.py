#!/usr/bin/env python3
"""INV-HARI-WIB-01 (G2-D) — "hari ini" di kode aplikasi selalu hari WIB (`services/book_date.py`), bukan hari UTC atau jam mesin.

Antara pukul 00.00 dan 07.00 WIB tanggal UTC masih kemarin. Kode yang memotong `now_iso()[:10]`, memakai
`datetime.now(timezone.utc).date()`, atau `date.today()` (zona mesin) salah satu hari pada jam itu: jatuh tempo belum
lewat, umur hutang kurang satu, dokumen bertanggal kemarin. Sembilan tempat seperti itu ditemukan 24 Des 2026.

MERAH bila di `backend/**` (di luar uji, seed, dan skrip):
  · `now_iso()[:10]` / `[:7]` / `[:4]`, juga `datetime.now(...).isoformat()[:10]`;
  · `.date()`, atau `.strftime(...)` / `.year` / `.month` / `.day` tanpa jam, atas `datetime.now(timezone.utc)` atau
    `datetime.utcnow()`, termasuk lewat nama yang diisi dengannya di fungsi yang sama;
  · `date.today()`, `datetime.today()`, `datetime.now()` tanpa zona.
Yang benar: `book_date.tanggal_buku()` (teks), `hari_ini()` (date), `awal_hari()` / `akhir_hari()` (stempel waktu).
Cap waktu nama berkas (ada `%H`) bukan batas hari dan tidak dihitung.

    python scripts/guardrails/verify_hari_wib.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import sys
from typing import List, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, B, X  # noqa: E402

LUAR = {"tests", "tests_mem", "scripts", "seeds", "tools", "__pycache__"}
AWALAN_UJI = ("test_", "backend_test", "seed")
#: Satu-satunya tempat jam mesin diubah menjadi hari WIB.
SUMBER = {"services/book_date.py"}


def _panggilan(x: ast.AST) -> str:
    """"datetime.now", "date.today", "now_iso" … dari sebuah pemanggilan (kosong bila bukan)."""
    if not isinstance(x, ast.Call):
        return ""
    f = x.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        dasar = f.value.attr if isinstance(f.value, ast.Attribute) else getattr(f.value, "id", "")
        return f"{dasar}.{f.attr}"
    return ""


def _kini_utc(x: ast.AST, nama: set) -> bool:
    """Ekspresi ini "sekarang" berzona UTC (langsung, atau nama yang diisi dengannya)?"""
    if isinstance(x, ast.Name):
        return x.id in nama
    if isinstance(x, ast.BinOp):   # sekarang ± selisih hari
        return _kini_utc(x.left, nama)
    p = _panggilan(x)
    if p.endswith("utcnow"):
        return True
    return p.endswith("datetime.now") and any(isinstance(a, ast.Attribute) and a.attr in ("utc", "UTC") for a in
                                              [*x.args, *(k.value for k in x.keywords)])


def _potong_hari(x: ast.Subscript) -> bool:
    s = x.slice
    return (isinstance(s, ast.Slice) and s.lower is None and isinstance(s.upper, ast.Constant) and s.upper.value in (4, 7, 10))


def periksa(teks: str) -> List[Tuple[int, str]]:
    """→ [(baris, sebab)] pada satu sumber."""
    hasil: List[Tuple[int, str]] = []

    def dalam(simpul: ast.AST):
        for a in ast.iter_child_nodes(simpul):
            if isinstance(a, (ast.FunctionDef, ast.AsyncFunctionDef)):
                lingkup(a, set())
            else:
                yield a
                yield from dalam(a)

    def lingkup(simpul: ast.AST, awal: set) -> None:
        anak = list(dalam(simpul))
        nama = set(awal)
        for a in anak:
            if isinstance(a, ast.Assign) and _kini_utc(a.value, set()):
                nama |= {t.id for t in a.targets if isinstance(t, ast.Name)}
        nama -= {t.id for a in anak if isinstance(a, ast.Assign) and not _kini_utc(a.value, set())
                 for t in a.targets if isinstance(t, ast.Name)}   # nama yang juga diisi nilai lain: tidak ditebak
        for a in anak:
            if isinstance(a, ast.Subscript) and _potong_hari(a):
                isi = a.value.args[0] if _panggilan(a.value) == "str" and a.value.args else a.value
                p = _panggilan(isi)
                if p.split(".")[-1] == "now_iso":
                    hasil.append((a.lineno, "now_iso() dipotong menjadi tanggal"))
                elif p.endswith(".isoformat") and _kini_utc(isi.func.value, nama):
                    hasil.append((a.lineno, "waktu UTC dipotong menjadi tanggal"))
            elif isinstance(a, ast.Call):
                p = _panggilan(a)
                if p in ("date.today", "datetime.today") or (p.endswith("datetime.now") and not a.args and not a.keywords):
                    hasil.append((a.lineno, f"{p}() memakai zona mesin"))
                elif isinstance(a.func, ast.Attribute) and _kini_utc(a.func.value, nama):
                    pola = a.args[0].value if a.args and isinstance(a.args[0], ast.Constant) else ""
                    if a.func.attr == "date" or (a.func.attr == "strftime" and "%H" not in str(pola)):
                        hasil.append((a.lineno, f"tanggal diambil dari waktu UTC (.{a.func.attr})"))
            elif isinstance(a, ast.Attribute) and a.attr in ("year", "month", "day") and _kini_utc(a.value, nama):
                hasil.append((a.lineno, f"tanggal diambil dari waktu UTC (.{a.attr})"))
    lingkup(ast.parse(teks), set())
    return sorted(set(hasil))


def berkas():
    for p in sorted(BACKEND.rglob("*.py")):
        r = p.relative_to(BACKEND)
        if not (LUAR & set(r.parts)) and not r.name.startswith(AWALAN_UJI) and not r.name.endswith("_test.py") and r.as_posix() not in SUMBER:
            yield r.as_posix(), p


def main() -> int:
    g = Guard("INV-HARI-WIB-01", '"hari ini" = hari WIB (services/book_date.py), bukan hari UTC / zona mesin')
    for nama, p in berkas():
        g.bump()
        for baris, sebab in periksa(p.read_text(encoding="utf-8")):
            g.add(f"{nama}:{baris} {sebab} → pakai book_date.tanggal_buku() / hari_ini() / awal_hari() / akhir_hari().")
    return g.finish()


def self_test() -> int:
    kasus = [
        ("now_iso()[:10] → MERAH", "today = now_iso()[:10]", 1),
        ("now_iso()[:7] (bulan) → MERAH", "def f():\n    return core_utils.now_iso()[:7]", 1),
        ("datetime.now(timezone.utc).date() → MERAH", "d = datetime.now(timezone.utc).date()", 1),
        ("strftime tanggal atas UTC → MERAH", "d = datetime.now(timezone.utc).strftime('%Y-%m-%d')", 1),
        ("isoformat()[:10] atas UTC → MERAH", "d = datetime.now(timezone.utc).isoformat()[:10]", 1),
        ("lewat nama di fungsi yang sama → MERAH", "def f():\n    now = datetime.now(timezone.utc)\n    return now.date(), now.year", 2),
        ("date.today() dan datetime.now() → MERAH", "a = date.today()\nb = datetime.now()", 2),
        ("utcnow().date() → MERAH", "a = datetime.utcnow().date()", 1),
        ("sekarang ± selisih hari lalu dipotong → MERAH", "a = (datetime.now(timezone.utc) + timedelta(days=1)).date()\nb = (datetime.now(timezone.utc) - timedelta(days=9)).isoformat()[:10]", 2),
        ("tanggal_buku() / hari_ini() → hijau", "a = tanggal_buku()\nb = hari_ini() - timedelta(days=3)", 0),
        ("cap waktu nama berkas (ada jam) → hijau", "n = datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')", 0),
        ("selisih waktu dan now_iso() utuh → hijau", "a = now_iso()\nb = datetime.now(timezone.utc) - timedelta(days=7)", 0),
        ("tanggal milik dokumen → hijau", "a = doc['created_at'][:10]\nb = datetime.fromisoformat(x).date()", 0),
        ("datetime.now(WIB).date() → hijau", "a = datetime.now(WIB).date()", 0),
        ("nama yang juga diisi nilai lain tidak ditebak → hijau",
         "def f(on):\n    now = datetime.now(timezone.utc)\n    if on:\n        now = parse(on)\n    return now.date()", 0),
        ("tertulis di teks/komentar → hijau", "# now_iso()[:10]\nx = 'date.today()'", 0),
    ]
    gagal = 0
    print(f"{B}== SELF-TEST INV-HARI-WIB-01 =={X}")
    for nama, isi, harap in kasus:
        dapat = len(periksa(isi))
        gagal += dapat != harap
        print(f"  [{G + 'PASS' + X if dapat == harap else R + 'FAIL' + X}] {nama} (harap={harap}, dapat={dapat})")
    print(f"{R}{B}  SELF-TEST MERAH ({gagal} kasus).{X}" if gagal else f"{G}  HIJAU — penjaga menuduh hari UTC dan menerima hari WIB.{X}")
    return gagal


if __name__ == "__main__":
    raise SystemExit((1 if self_test() else 0) if "--self-test" in sys.argv else main())
