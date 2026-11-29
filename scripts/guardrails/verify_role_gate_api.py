#!/usr/bin/env python3
"""INV-ROLE-03 — WEWENANG DI BACKEND DARI IZIN, BUKAN NAMA/KATEGORI PERAN (ratchet, G2-C1 Fase 0).

MASALAH YANG DICEGAH (audit `docs/audit/permintaan-pemilik-2026-11-29/06_asumsi_nama_peran.md` §2, §6 Fase 0)
================================================================================================================
Prinsip pemilik 29 Nov: "stop asumsi ini role siapa dan ini autoritas siapa". Endpoint memeriksa izin
(`require_permission`), tetapi sisa kode masih memutuskan dari NAMA peran (`role_in(role, ("admin", "manager"))`,
`actor["role"] == "admin"`) atau KATEGORI kerja (`category_of(role) == "sales"`). Peran kustom tanpa acuan yang diberi
izin tetap ditolak, dan pengecualian (mis. "Admin boleh memutus sendiri") tidak bisa diberikan ke peran lain.
`02_STANDAR.md` §3.1 Z2 melarangnya di kode baru, tetapi sebelum penjaga ini tidak ada mesin yang menjaga.

YANG DIHITUNG per berkas `backend/**/*.py` (pohon AST — komentar & teks dokumen tidak terhitung)
  · panggilan `role_in(…)` dengan atau tanpa awalan (`reg.role_in(…)`, `role_registry.role_in(…)`);
  · panggilan `category_of(…)` dengan atau tanpa awalan;
  · perbandingan `== "admin"` / `!= "admin"` (sisi mana pun, kutip tunggal atau ganda).
DIKECUALIKAN: berkas uji (`tests/`, `tests_mem/`, `test_*.py`, `*_test.py`, `backend_test*`), `seed_*.py`, `tools/`, definisi
`def role_in`/`def category_of`, dan BARIS berpenanda `# tata-letak: <alasan>` (memilih tata letak/label, bukan wewenang).

RATCHET: garis dasar `scripts/guardrails/baselines/role_gate_api.json` — jumlah per berkas hanya boleh turun; berkas baru
dengan jumlah > 0 = MERAH. Jangkar Admin yang sengaja tetap (audit 06 §1.8 X1–X3) ada di garis dasar sampai pemilik
memutus lain.

Pakai:
    python scripts/guardrails/verify_role_gate_api.py
    python scripts/guardrails/verify_role_gate_api.py --self-test
    python scripts/guardrails/verify_role_gate_api.py --update     # kencangkan garis dasar (hanya turun)
    python scripts/guardrails/verify_role_gate_api.py --init       # tulis garis dasar (HANYA saat penjaga dibuat)
    python scripts/guardrails/verify_role_gate_api.py --list       # cetak tiap baris yang terhitung
"""
from __future__ import annotations

import ast
import json
import os
import re
import sys
from typing import Dict, Iterable, List, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, X  # noqa: E402
from _ratchet import BASE_DIR, compare, load_baseline, tightened  # noqa: E402

NAME = "role_gate_api"
MARKER = re.compile(r"#\s*tata-letak:\s*\S")
FUNGSI = {"role_in", "category_of"}
NOTE = ("Garis dasar ratchet INV-ROLE-03 (gerbang nama/kategori peran di backend: role_in(…), category_of(…), "
        "== / != \"admin\"), dibuat G2-C1 sesudah Fase 0 audit 06. Hanya boleh TURUN; kencangkan dengan --update.")
_UJI = re.compile(r"^(test_|backend_test|seed_)|_test\.py$")
_LEWATI_DIR = {"tests", "tests_mem", "__pycache__", "tools", "uploads", "data", "node_modules"}


def sumber_backend() -> Iterable[Tuple[str, str]]:
    for root, dirs, files in os.walk(BACKEND):
        dirs[:] = sorted(d for d in dirs if d not in _LEWATI_DIR)
        for f in sorted(files):
            if f.endswith(".py") and not _UJI.search(f):
                p = os.path.join(root, f)
                with open(p, encoding="utf-8") as fh:
                    yield os.path.relpath(p, BACKEND).replace("\\", "/"), fh.read()


def _nama_panggilan(fn: ast.AST) -> str:
    if isinstance(fn, ast.Name):
        return fn.id
    if isinstance(fn, ast.Attribute):
        return fn.attr
    return ""


def _admin(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value == "admin"


def hits(text: str) -> List[Tuple[int, str]]:
    """→ [(baris, jenis)]. Teks yang tidak bisa diurai → [] (penjaga sintaks lain yang menangkapnya)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    raw = text.splitlines()
    out: List[Tuple[int, str]] = []
    for n in ast.walk(tree):
        jenis = ""
        if isinstance(n, ast.Call) and _nama_panggilan(n.func) in FUNGSI:
            jenis = f"{_nama_panggilan(n.func)}("
        elif isinstance(n, ast.Compare) and any(isinstance(op, (ast.Eq, ast.NotEq)) for op in n.ops):
            if _admin(n.left) or any(_admin(c) for c in n.comparators):
                jenis = '== "admin"'
        if not jenis:
            continue
        ln = getattr(n, "lineno", 0)
        if 0 < ln <= len(raw) and MARKER.search(raw[ln - 1]):
            continue
        out.append((ln, jenis))
    return sorted(out)


def count(text: str) -> int:
    return len(hits(text))


def current_counts(sources: Iterable[Tuple[str, str]] = None) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for rel, text in (sources if sources is not None else sumber_backend()):
        n = count(text)
        if n:
            out[rel] = n
    return out


def write(files: Dict[str, int]) -> str:
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    p = BASE_DIR / f"{NAME}.json"
    keep = {k: files[k] for k in sorted(files) if files[k] > 0}
    p.write_text(json.dumps({"_catatan": NOTE, "total": sum(keep.values()), "files": keep}, ensure_ascii=False,
                            indent=1) + "\n", encoding="utf-8")
    return str(p)


def main() -> int:
    cur = current_counts()
    if "--list" in sys.argv:
        for rel, text in sumber_backend():
            for ln, jenis in hits(text):
                print(f"{rel}:{ln}\t{jenis}")
        return 0
    if "--init" in sys.argv:
        p = write(cur)
        print(f"garis dasar ditulis: {p} ({len(cur)} berkas, {sum(cur.values())} gerbang nama/kategori peran)")
        return 0
    g = Guard("INV-ROLE-03", "wewenang di backend dari izin, bukan nama/kategori peran")
    if not (BASE_DIR / f"{NAME}.json").exists():
        g.add(f"garis dasar scripts/guardrails/baselines/{NAME}.json tidak ada — jalankan dengan --init SEKALI.")
        return g.finish()
    base = load_baseline(NAME)
    g.bump(len(cur) + len(base) + 1)
    naik, baru, turun = compare(cur, base)
    for rel, n, b in naik:
        g.add(f"backend/{rel} — gerbang nama/kategori peran NAIK {b} → {n}. Pakai has_permission/require_permission "
              "(02_STANDAR §3.1 Z2) atau sifat peran (data_scope); tata letak murni: tandai `# tata-letak: <alasan>`.")
    for rel, n, _ in baru:
        g.add(f"backend/{rel} — berkas BARU memutuskan dari nama/kategori peran ({n}×). Pakai izin "
              "(has_permission) atau sifat peran; tata letak murni: `# tata-letak: <alasan>`.")
    print(f"  berkas bergerbang nama/kategori peran: {len(cur)} (garis dasar {len(base)}) · "
          f"gerbang: {sum(cur.values())} (garis dasar {sum(base.values())})")
    if turun:
        print(f"  turun di {len(turun)} berkas (garis dasar bisa dikencangkan dengan --update):")
        for rel, n, b in turun[:20]:
            print(f"    ↓ backend/{rel}: {b} → {n}")
    if "--update" in sys.argv and not naik and not baru:
        p = write(tightened(cur, base))
        print(f"  garis dasar dikencangkan: {p}")
    return g.finish()


def self_test() -> int:
    gagal = 0

    def cek(nama, ok, rinci=""):
        nonlocal gagal
        print(f"  {'✓' if ok else '✗'} {nama}" + (f"  · {rinci}" if rinci else ""))
        gagal += 0 if ok else 1

    cek("role_in( terhitung", count('x = role_in(u["role"], ("admin", "manager"))\n') == 1)
    cek("reg.role_in( terhitung", count('import role_registry as reg\nok = reg.role_in(r, ("sales",))\n') == 1)
    cek("category_of( terhitung", count('k = category_of(actor.get("role")) == "sales"\n') == 1)
    cek('== "admin" terhitung', count('a = actor.get("role") == "admin"\n') == 1)
    cek("!= 'admin' terhitung", count("b = role != 'admin'\n") == 1)
    cek('"admin" == x terhitung', count('c = "admin" == role\n') == 1)
    cek("komentar tidak dihitung", count('# dulu: role_in(role, ("admin",))\nx = 1  # == "admin"\n') == 0)
    cek("teks dokumen tidak dihitung", count('def f():\n    """role_in(r, x) dan == "admin"."""\n    return 1\n') == 0)
    cek("definisi fungsi tidak dihitung", count("def role_in(a, b):\n    return a in b\n") == 0)
    cek("has_permission tidak dihitung", count('ok = await has_permission(u, "order", "view")\n') == 0)
    cek("in (\"admin\",) tidak dihitung (bukan pola penjaga)", count('ok = r in ("admin", "manager")\n') == 0)
    cek("baris `# tata-letak:` lolos", count('x = role == "admin"  # tata-letak: label menu\n') == 0)
    cek("penanda tanpa alasan tidak diakui", count('x = role == "admin"  # tata-letak:\n') == 1)
    # Salinan berkas nyata yang bersih → disisipi dua pelanggaran → berkas baru MERAH.
    asal = next(((rel, t) for rel, t in sumber_backend() if count(t) == 0 and len(t) > 400), None)
    cek("ada berkas bersih untuk disalin", asal is not None)
    if asal is None:
        return 1
    rel, text = asal
    probe = text + '\n\ndef _probe(u):\n    return role_in(u["role"], ("admin",)) or u["role"] == "admin"\n'
    cur = current_counts([("__probe_role_gate_api.py", probe)])
    naik, baru, _ = compare(cur, load_baseline(NAME))
    cek("salinan bersisipan MEMERAH sebagai berkas baru", [r for r, _, _ in baru] == ["__probe_role_gate_api.py"],
        f"{cur.get('__probe_role_gate_api.py')} terhitung di salinan {rel}")
    naik, baru, turun = compare({"a.py": 3, "b.py": 1, "c.py": 1}, {"a.py": 2, "c.py": 2})
    cek("naik terdeteksi", naik == [("a.py", 3, 2)])
    cek("berkas baru terdeteksi", baru == [("b.py", 1, 0)])
    cek("turun = hijau + dicatat", turun == [("c.py", 1, 2)])
    print(f"{G if not gagal else R}  SELF-TEST {'HIJAU' if not gagal else 'MERAH'} ({gagal} gagal){X}")
    return gagal


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(1 if self_test() else 0)
    raise SystemExit(main())
