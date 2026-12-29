#!/usr/bin/env python3
"""INV-MUTU-ROLL-01 — mutu roll yang sudah ada hanya ditulis lewat pintu mutu, `services/grade_service.py` (PP-17).

KELAS CACAT YANG DICEGAH: perbaikan, sisa potong, lepas karantina, dan keputusan QC masing-masing menulis kolom `grade` sendiri. Riwayatnya kosong,
rollnya tetap di kode grade lama dengan harga lama, dan roll yang menjadi BS tetap bernilai penuh.

APA YANG DIPERIKSA (statik, `ast`): di `backend/routers/**` dan `backend/services/**`
  1. Fungsi yang menulis roll (`inventory_rolls.update_*`, `find_one_and_update`, `transition`, `buang_roll`, `insert_child_roll`, `lahirkan_potongan`)
     tidak boleh menyusun sendiri kolom `grade`, `qc_grade`, atau `grade_source`. Kolomnya dari `grade_service.tulisan(...)`, akibatnya
     `grade_service.tuntaskan(...)`, atau sekaligus lewat `set_roll_grade(...)`. Yang memang bukan mutu roll tercatat beserta alasannya di
     `baselines/mutu_roll.json`.
  2. `history_entry(...)` hanya dipanggil pintu mutunya sendiri: riwayat yang ditulis terpisah dari kolomnya bisa berbeda.
Alasan yang tidak berlaku lagi (fungsinya hilang atau tidak lagi memakainya) = merah.

    python scripts/guardrails/verify_mutu_roll.py [--self-test]
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard, ROOT  # noqa: E402
from verify_pemegang_roll import _nama, fungsi  # noqa: E402

DAFTAR = ROOT / "scripts" / "guardrails" / "baselines" / "mutu_roll.json"
PINTU = "services/grade_service.py"
KOLOM = {"grade", "qc_grade", "grade_source"}
PENULIS = {"transition", "buang_roll", "insert_child_roll", "lahirkan_potongan"}
TULIS_DB = {"update_one", "update_many", "find_one_and_update"}


def _menulis_roll(n: ast.AST) -> bool:
    if not isinstance(n, ast.Call):
        return False
    if _nama(n.func) in PENULIS:
        return True
    return isinstance(n.func, ast.Attribute) and n.func.attr in TULIS_DB and _nama(n.func.value) == "inventory_rolls"


def periksa(sumber: Dict[str, str], daftar: Dict[str, str]) -> Tuple[List[str], int]:
    masalah, terpakai, n = [], set(), 0
    for berkas, isi in sumber.items():
        if berkas == PINTU:
            continue
        for nama, f in fungsi(ast.parse(isi)):
            n += 1
            kunci, semua = f"{berkas}::{nama}", list(ast.walk(f))
            baris: Set[int] = {x.lineno for x in semua if isinstance(x, ast.Call) and _nama(x.func) == "history_entry" and _nama(getattr(x.func, "value", None) or x) == "grade_service"}
            if any(_menulis_roll(x) for x in semua):
                bahan = {id(y) for x in semua if isinstance(x, ast.Call) and _nama(x.func) == "tulisan" for y in ast.walk(x)}      # bacaan yang diserahkan ke pintunya
                baris |= {x.lineno for x in semua if isinstance(x, ast.Dict) and id(x) not in bahan for k, v in zip(x.keys, x.values)
                          if isinstance(k, ast.Constant) and k.value in KOLOM and not (isinstance(v, ast.Constant) and v.value in (1, 0))}
                baris |= {x.lineno for x in semua if isinstance(x, ast.Assign) for t in x.targets
                          if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value in KOLOM}
            if baris:
                terpakai.add(kunci)
                if kunci not in daftar:
                    masalah.append(f"{kunci}:{min(baris)} menulis mutu roll sendiri. Pakai grade_service.tulisan lalu tuntaskan, atau set_roll_grade.")
    masalah += [f"{k}: alasan di mutu_roll.json tidak berlaku lagi. Hapus." for k in daftar if k not in terpakai]
    masalah += [f"{k}: alasannya kosong di mutu_roll.json." for k, a in daftar.items() if len(a.strip()) < 15]
    return sorted(set(masalah)), n


def self_test() -> int:
    tulis = "async def f():\n    await db.inventory_rolls.update_one({'id': r}, {'$set': {'grade': g}})"
    uji = {
        "menulis grade": (tulis, {}, 1),
        "menulis grade lewat status": ("async def f():\n    await _rs.transition(r, 'available', from_='wip', extra_set={'grade': g})", {}, 1),
        "disusun dulu": ("async def f():\n    st = {}\n    st['grade'] = g\n    await db.inventory_rolls.update_one({}, {'$set': st})", {}, 1),
        "lewat pintunya": ("async def f():\n    kolom, h = grade_service.tulisan(r, g, 's')\n    await _rs.transition(r, 'available', from_='wip', extra_set={**kolom})", {}, 0),
        "bacaan untuk pintunya": ("async def f():\n    k, h = gs.tulisan({**r, 'grade': lama}, g, 's')\n    await _rs.transition(r, 'available', from_='wip', extra_set=k)", {}, 0),
        "membaca saja": ("async def f():\n    await db.inventory_rolls.find_one({'id': r}, {'grade': 1})\n    return {'grade': g}", {}, 0),
        "proyeksi di penulis": ("async def f():\n    await db.inventory_rolls.update_one({}, {})\n    x = {'grade': 1}", {}, 0),
        "riwayat terpisah": ("async def f():\n    return grade_service.history_entry(a, b, 's', '')", {}, 1),
        "terdaftar": (tulis, {"services/a.py::f": "alasan yang cukup panjang"}, 0),
        "alasan basi": ("async def f():\n    return 1", {"services/a.py::f": "alasan yang cukup panjang"}, 1),
    }
    gagal = [f"{k}: {len(h)} temuan, seharusnya {harap}: {h}" for k, (s, d, harap) in uji.items() if len(h := periksa({"services/a.py": s}, d)[0]) != harap]
    print("\n".join(gagal) or f"SELF-TEST lulus ({len(uji)} contoh)")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-MUTU-ROLL-01", "mutu roll hanya ditulis lewat pintu mutu")
    sumber = {str(p.relative_to(BACKEND)): p.read_text(encoding="utf-8") for d in ("routers", "services") for p in sorted((BACKEND / d).rglob("*.py"))}
    masalah, n = periksa(sumber, json.loads(DAFTAR.read_text(encoding="utf-8")))
    g.bump(n)
    for m in masalah:
        g.add(m)
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
