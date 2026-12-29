#!/usr/bin/env python3
"""INV-PEMEGANG-01 — satu roll satu pemegang: siapa pun yang mengambil roll bertanya ke pintu yang sama (PP-06).

KELAS CACAT YANG DICEGAH: tiap dokumen menandai rollnya sendiri (dipesan, ditahan, disisihkan, diperbaiki, diretur, diajukan hapus) dan pencari roll
yang baru hanya memeriksa sebagian tandanya. Roll sisihan satu toko terpakai produksi, roll di bengkel terjual, roll retur diturunkan ke BS.

APA YANG DIPERIKSA (statik, `ast`): di `backend/routers/**` dan `backend/services/**`
  1. Pencari roll memakai `roll_state.BEBAS` (atau `boleh_diambil(<pemilik sisihannya>)`). `TIDAK_DITAHAN` saja melewatkan penyisihan, jadi hanya
     boleh di fungsi yang terdaftar di `baselines/pemegang_roll.json` beserta alasannya.
  2. `transition(…)` ke `reserved`, `subcon`, `wip`, atau `hold` menyebut pemegangnya (`ref=`).
  3. Penyisihan ditulis di `pemegang_roll.sisihkan` atau fungsi yang terdaftar; `earmarked_for` berisi di tempat lain = menimpa milik orang.
  4. Pintu yang memutuskan nasib roll bertanya ke `pemegang_roll` dulu (`WAJIB_BERTANYA`).
  5. Tahanan QC dilepas dengan menyebut SPK-nya (`lepas(…, [rh.QC], …, spk)`): tahanan SPK lain di roll yang sama tidak ikut lepas.
Alasan yang tidak berlaku lagi (fungsinya hilang atau tidak lagi memakainya) = merah.

    python scripts/guardrails/verify_pemegang_roll.py [--self-test]
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard, ROOT  # noqa: E402

DAFTAR = ROOT / "scripts" / "guardrails" / "baselines" / "pemegang_roll.json"
PEGANG = {"reserved", "subcon", "wip", "hold"}
WAJIB_BERTANYA = {
    "services/repair_order_service.py": ("_rolls_for_lines", "candidate_rolls", "send", "_menunggu_qc"),
    "services/bs_regrade.py": ("_tolak", "_pegang"),
    "services/bs_penghapusan.py": ("ajukan",),
    "services/lot_service.py": ("_boleh_dipindah",),
    "services/manual_issue_service.py": ("alasan_tidak_tersedia",),
    "services/makloon_issue_rolls.py": ("block_reason", "pick_rolls"),
    "services/roll_correction_service.py": ("_periksa_roll",),
    "services/roll_service.py": ("reserve_specific_rolls",),
    "services/hp_gudang.py": ("tindakan_roll",),
    "services/roll_hold_service.py": ("hold_roll",),
    "services/production_service.py": ("_pilihan_cukup",),
    "services/retur_beli_roll.py": ("sebab",),
    "services/sample_sale_service.py": ("_resolve_roll",),
    "routers/pegging.py": ("earmark_roll",),
}


def fungsi(tree: ast.AST, awal: str = "") -> Iterator[Tuple[str, ast.AST]]:
    """Fungsi terluar saja: fungsi di dalamnya dinilai bersama induknya."""
    for n in getattr(tree, "body", []):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield awal + n.name, n
        elif isinstance(n, ast.ClassDef):
            yield from fungsi(n, f"{n.name}.")


def _nama(n: ast.AST) -> str:
    return n.attr if isinstance(n, ast.Attribute) else n.id if isinstance(n, ast.Name) else ""


def _teks(n: ast.AST) -> Set[str]:
    return {x.value for x in ast.walk(n) if isinstance(x, ast.Constant) and isinstance(x.value, str)}


def periksa(sumber: Dict[str, str], daftar: Dict[str, Dict[str, str]], wajib: Dict[str, Tuple[str, ...]]) -> Tuple[List[str], int]:
    masalah: List[str] = []
    terpakai: Dict[str, Set[str]] = {"tidak_ditahan": set(), "sisihan": set()}
    ada: Dict[str, Set[str]] = {}
    n = 0
    for berkas, isi in sumber.items():
        for nama, f in fungsi(ast.parse(isi)):
            n += 1
            kunci, semua = f"{berkas}::{nama}", list(ast.walk(f))
            ada.setdefault(berkas, set()).add(nama)
            if any(_nama(x) == "TIDAK_DITAHAN" for x in semua) and berkas != "services/roll_state.py":
                terpakai["tidak_ditahan"].add(kunci)
                if kunci not in daftar["tidak_ditahan"]:
                    masalah.append(f"{kunci} mencari roll dengan TIDAK_DITAHAN saja. Pakai roll_state.BEBAS, atau boleh_diambil(<id pemilik sisihannya>).")
            for x in semua:
                if isinstance(x, ast.Call) and _nama(x.func) == "transition" and len(x.args) > 1 and isinstance(x.args[1], (ast.Constant, ast.IfExp)) \
                        and _teks(x.args[1]) & PEGANG and not any(k.arg in ("ref", None) for k in x.keywords):
                    masalah.append(f"{kunci}:{x.lineno} memegang roll tanpa menyebut pemegangnya (ref=).")
                if isinstance(x, ast.Call) and _nama(x.func) == "lepas" and len(x.args) in (2, 3, 4) and isinstance(x.args[1], ast.List) \
                        and any(_nama(e) == "QC" for e in x.args[1].elts) and not any(k.arg in ("spk", None) for k in x.keywords):
                    masalah.append(f"{kunci}:{x.lineno} melepas tahanan QC tanpa menyebut SPK-nya (spk).")
                if isinstance(x, ast.Dict):
                    for k, v in zip(x.keys, x.values):
                        if isinstance(k, ast.Constant) and k.value == "$set" and isinstance(v, (ast.Dict, ast.Call)):
                            for d in ast.walk(v):
                                if isinstance(d, ast.Dict) and any(isinstance(a, ast.Constant) and a.value == "earmarked_for" and not (isinstance(b, ast.Constant) and b.value is None)
                                                                   for a, b in zip(d.keys, d.values)):
                                    terpakai["sisihan"].add(kunci)
                                    if kunci not in daftar["sisihan"]:
                                        masalah.append(f"{kunci}:{d.lineno} menulis penyisihan sendiri. Lewat pemegang_roll.sisihkan.")
            if nama in wajib.get(berkas, ()) and not any(_nama(x) == "pemegang_roll" for x in semua):
                masalah.append(f"{kunci} memutuskan nasib roll tanpa bertanya ke pemegang_roll.")
    for jenis, pakai in terpakai.items():
        masalah += [f"{k}: alasan di pemegang_roll.json ({jenis}) tidak berlaku lagi. Hapus." for k in daftar[jenis] if k not in pakai]
        masalah += [f"{k}: alasannya kosong di pemegang_roll.json ({jenis})." for k, a in daftar[jenis].items() if len(a.strip()) < 15]
    masalah += [f"{b}::{f} tidak ada lagi. Perbarui WAJIB_BERTANYA." for b, fs in wajib.items() for f in fs if f not in ada.get(b, set())]
    return sorted(set(masalah)), n


def self_test() -> int:
    kosong = {"tidak_ditahan": {}, "sisihan": {}}
    uji = {
        "TIDAK_DITAHAN tanpa alasan": ({"services/a.py": "async def f():\n    q = {'status': 'available', **_rs.TIDAK_DITAHAN}"}, kosong, {}, 1),
        "BEBAS": ({"services/a.py": "async def f():\n    q = {'status': 'available', **_rs.BEBAS}"}, kosong, {}, 0),
        "memegang tanpa ref": ({"services/a.py": "async def f():\n    await _rs.transition(r, 'wip', from_='available', reason='x')"}, kosong, {}, 1),
        "memegang dengan ref": ({"services/a.py": "async def f():\n    await _rs.transition(r, 'wip', from_='available', reason='x', ref=d)"}, kosong, {}, 0),
        "menyisihkan sendiri": ({"services/a.py": "async def f():\n    await c.update_one({}, {'$set': {'earmarked_for': x}})"}, kosong, {}, 1),
        "melepas sisihan": ({"services/a.py": "async def f():\n    await c.update_one({}, {'$set': {'earmarked_for': None}})"}, kosong, {}, 0),
        "pintu yang tidak bertanya": ({"services/a.py": "async def f():\n    return 1"}, kosong, {"services/a.py": ("f",)}, 1),
        "pintu yang bertanya": ({"services/a.py": "async def f():\n    await pemegang_roll.tolak([r])"}, kosong, {"services/a.py": ("f",)}, 0),
        "melepas QC tanpa SPK": ({"services/a.py": "async def f():\n    await rh.lepas(r, [rh.QC], n, a)"}, kosong, {}, 1),
        "melepas QC milik SPK-nya": ({"services/a.py": "async def f():\n    await rh.lepas(r, [rh.QC], n, a, d['number'])"}, kosong, {}, 0),
        "alasan basi": ({"services/a.py": "async def f():\n    return 1"}, {"tidak_ditahan": {"services/a.py::f": "alasan yang panjang sekali"}, "sisihan": {}}, {}, 1),
    }
    gagal = [f"{k}: {len(h)} temuan, seharusnya {harap}: {h}" for k, (s, d, w, harap) in uji.items() if len(h := periksa(s, d, w)[0]) != harap]
    print("\n".join(gagal) or f"SELF-TEST lulus ({len(uji)} contoh)")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-PEMEGANG-01", "satu roll satu pemegang, satu pintu yang ditanya")
    sumber = {str(p.relative_to(BACKEND)): p.read_text(encoding="utf-8") for d in ("routers", "services") for p in sorted((BACKEND / d).rglob("*.py"))}
    masalah, n = periksa(sumber, json.loads(DAFTAR.read_text(encoding="utf-8")), WAJIB_BERTANYA)
    g.bump(n)
    for m in masalah:
        g.add(m)
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
