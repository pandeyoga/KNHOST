#!/usr/bin/env python3
"""INV-NAMA-MODUL-01 (G2-D) — `modul.nama` dan `from modul import nama` di backend harus menunjuk nama yang BENAR ADA.

Python baru mengeluh saat barisnya dijalankan: fungsi atau konstanta yang diganti nama di satu cabang, sementara cabang lain
masih memanggil nama lama, lolos penggabungan dan uji impor, lalu menjadi galat 500 di tangan pengguna (sudah terjadi:
`po_board_service.MAX_ENRICH`). Penjaga ini membaca pohon kode saja, tanpa menjalankan aplikasi.

Diperiksa: berkas `backend/**` di luar uji dan skrip. Impor di dalam fungsi berlaku di fungsi itu; nama yang ditimpa isian
lain atau parameter tidak ditebak. Rantai bertitik (`services.papan.nama`) ikut diperiksa. Modul yang isinya disusun saat berjalan (`import *`, `__getattr__`, `globals()`) dilewati.

    python scripts/guardrails/verify_nama_modul.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, B, X  # noqa: E402

LUAR = {"tests", "tests_mem", "scripts", "__pycache__"}
GALAT_TULIS = "tidak bisa dibaca Python (galat penulisan kode)"
FUNGSI = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


class Pemeriksa:
    def __init__(self, akar: Path) -> None:
        self.akar, self.peta, self.hasil = akar, {}, set()   # type: ignore[var-annotated]

    def cari(self, modul: str) -> Optional[Path]:
        p = self.akar.joinpath(*modul.split("."))
        for q in (p.with_suffix(".py"), p / "__init__.py"):
            if q.is_file():
                return q
        return None

    def isi(self, p: Path) -> Tuple[Set[str], bool]:
        """(nama yang ada di modul, isinya disusun saat berjalan?)"""
        if p not in self.peta:
            teks = p.read_text(encoding="utf-8")
            nama: Set[str] = set()
            bintang = "globals()" in teks
            try:
                pohon = ast.parse(teks)
            except SyntaxError:   # dilaporkan sendiri oleh `jalankan`; isinya tidak ditebak
                self.peta[p] = (set(), True)
                return self.peta[p]
            for x in ast.walk(pohon):
                if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    nama.add(x.name)
                elif isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                    nama.add(x.id)
                elif isinstance(x, (ast.Import, ast.ImportFrom)):
                    bintang |= any(a.name == "*" for a in x.names)
                    nama |= {(a.asname or a.name).split(".")[0] for a in x.names}
                elif isinstance(x, ast.Global):
                    nama |= set(x.names)
            if p.name == "__init__.py":
                nama |= {q.stem for q in p.parent.glob("*.py")} | {q.name for q in p.parent.iterdir() if q.is_dir()}
            self.peta[p] = (nama, bintang or "__getattr__" in nama)
        return self.peta[p]

    def impor(self, x: ast.AST, alias: Dict[str, Path], berkas: str) -> None:
        if isinstance(x, ast.ImportFrom) and x.module and not x.level:
            for a in x.names:
                alias.pop(a.asname or a.name, None)
                anak, induk = self.cari(f"{x.module}.{a.name}"), self.cari(x.module)
                if anak:
                    alias[a.asname or a.name] = anak
                elif induk and a.name != "*" and not self.isi(induk)[1] and a.name not in self.isi(induk)[0]:
                    self.hasil.add((berkas, x.lineno, f"{x.module} tidak punya `{a.name}`"))
        elif isinstance(x, ast.Import):
            for a in x.names:
                depan = a.name.split(".")[0]   # `import services.papan` → nama `services`; `… as p` → `p`
                alias.pop(a.asname or depan, None)
                p = self.cari(a.name)
                if p:
                    alias[a.asname or depan] = p if a.asname else self.cari(depan)
                elif self.cari(depan):
                    self.hasil.add((berkas, x.lineno, f"modul {a.name} tidak ada"))

    def modul(self, x: ast.AST, alias: Dict[str, Path]) -> Optional[Path]:
        """Berkas modul yang ditunjuk ekspresi ini: nama yang diimpor, atau rantai bertitik (`services.papan`)."""
        if isinstance(x, ast.Name):
            return alias.get(x.id)
        induk = self.modul(x.value, alias) if isinstance(x, ast.Attribute) else None
        if induk and induk.name == "__init__.py":
            anak = induk.parent / f"{x.attr}.py"
            return anak if anak.is_file() else next((q for q in (induk.parent / x.attr / "__init__.py",) if q.is_file()), None)
        return None

    def lingkup(self, simpul: ast.AST, luar: Dict[str, Path], berkas: str) -> None:
        def dalam(s: ast.AST):
            for x in ast.iter_child_nodes(s):
                yield x
                if not isinstance(x, FUNGSI):
                    yield from dalam(x)
        alias, anak = dict(luar), list(dalam(simpul))
        for x in anak:
            self.impor(x, alias, berkas)
        for x in anak:
            if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                alias.pop(x.id, None)
        if isinstance(simpul, FUNGSI):
            a = simpul.args
            for p in (*a.posonlyargs, *a.args, *a.kwonlyargs, *filter(None, (a.vararg, a.kwarg))):
                alias.pop(p.arg, None)
        for x in anak:
            asal = self.modul(x.value, alias) if isinstance(x, ast.Attribute) and isinstance(x.ctx, ast.Load) else None
            if asal:
                nama, bebas = self.isi(asal)
                if not bebas and x.attr not in nama and not x.attr.startswith("__"):
                    self.hasil.add((berkas, x.lineno, f"`{ast.unparse(x)}` tidak ada"))
            if isinstance(x, FUNGSI):
                self.lingkup(x, alias, berkas)

    def jalankan(self) -> List[Tuple[str, int, str]]:
        for p in sorted(self.akar.rglob("*.py")):
            r = p.relative_to(self.akar)
            if not LUAR & set(r.parts):
                try:
                    pohon = ast.parse(p.read_text(encoding="utf-8"))
                except SyntaxError as e:
                    self.hasil.add((r.as_posix(), e.lineno or 1, GALAT_TULIS))
                    continue
                self.lingkup(pohon, {}, r.as_posix())
        return sorted(self.hasil)


def main() -> int:
    g = Guard("INV-NAMA-MODUL-01", "modul.nama yang dipakai backend benar-benar ada")
    p = Pemeriksa(BACKEND)
    for berkas, baris, sebab in p.jalankan():
        if sebab == GALAT_TULIS:
            g.add(f"{berkas}:{baris} {sebab} → perbaiki dulu baris itu, lalu jalankan penjaga ini lagi.")
            continue
        g.add(f"{berkas}:{baris} {sebab} → galat 500 begitu baris ini dijalankan. Pakai nama yang berlaku sekarang.")
    g.bump(len(p.peta))
    return g.finish()


def self_test() -> int:
    layanan = {"services/__init__.py": "", "services/papan.py": "BATAS = 5\nfrom core import bantu\ndef susun():\n    return BATAS\n",
               "services/lentur.py": "def __getattr__(n):\n    return n\n", "core.py": "def bantu():\n    pass\n"}
    kasus = [
        ("konstanta yang sudah tidak ada → MERAH", "from services import papan\nx = papan.MAX_ENRICH\n", 1),
        ("fungsi yang sudah tidak ada, impor di dalam fungsi → MERAH", "def f():\n    from services import papan as p\n    return p.susun_lama()\n", 1),
        ("from … import nama yang tidak ada → MERAH", "from services.papan import susun_lama\n", 1),
        ("import modul langsung → MERAH", "import core\ncore.hilang()\n", 1),
        ("nama yang ada (konstanta, fungsi, hasil impor modul itu) → hijau",
         "from services import papan\nfrom services.papan import susun, BATAS\nx = papan.BATAS, papan.susun(), papan.bantu\n", 0),
        ("modul yang isinya disusun saat berjalan → hijau", "from services import lentur\nlentur.apa_saja()\n", 0),
        ("nama yang ditimpa isian atau parameter → hijau",
         "from services import papan\ndef f(papan):\n    return papan.apa\ndef g(**papan):\n    return papan.items()\ndef h():\n    papan = {}\n    return papan.get(1)\n", 0),
        ("impor satu fungsi tidak bocor ke fungsi lain → hijau",
         "def f():\n    from services import papan as p\n    return p.BATAS\ndef g(x):\n    p = x\n    return p.bebas\n", 0),
        ("impor bertitik `import services.papan` → MERAH", "import services.papan\nx = services.papan.MAX_ENRICH\n", 1),
        ("impor bertitik ber-alias → MERAH", "import services.papan as p\nx = p.MAX_ENRICH\n", 1),
        ("paket lalu modul: `import services` → MERAH", "import services\ndef f():\n    return services.papan.susun_lama()\n", 1),
        ("impor modul repo yang tidak ada → MERAH", "import services.tidak_ada\n", 1),
        ("berkas bergalat penulisan → MERAH, bukan berhenti", "def f(:\n    pass\n", 1),
        ("impor bertitik yang namanya ada, juga di fungsi lain → hijau", "import services.papan\nx = services.papan.BATAS\ndef f():\n    return services.papan.susun()\n", 0),
        ("pustaka luar tidak diperiksa → hijau", "import os\nfrom json import dumps\nos.tidak_ada\n", 0),
    ]
    gagal = 0
    print(f"{B}== SELF-TEST INV-NAMA-MODUL-01 =={X}")
    for nama, isi, harap in kasus:
        with tempfile.TemporaryDirectory() as d:
            for k, v in {**layanan, "pakai.py": isi}.items():
                (Path(d) / k).parent.mkdir(parents=True, exist_ok=True)
                (Path(d) / k).write_text(v, encoding="utf-8")
            dapat = len(Pemeriksa(Path(d)).jalankan())
        gagal += dapat != harap
        print(f"  [{G + 'PASS' + X if dapat == harap else R + 'FAIL' + X}] {nama} (harap={harap}, dapat={dapat})")
    print(f"{R}{B}  SELF-TEST MERAH ({gagal} kasus).{X}" if gagal else f"{G}  HIJAU — penjaga menuduh nama yang tidak ada saja.{X}")
    return gagal


if __name__ == "__main__":
    raise SystemExit((1 if self_test() else 0) if "--self-test" in sys.argv else main())
