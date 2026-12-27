#!/usr/bin/env python3
"""(h) INV-PINTU-08 — penjaganya tidak boleh dilonggarkan diam-diam.

KENAPA. Cara tercepat menghijaukan pemeriksa adalah menambah garis dasar, daftar kecualian, atau izin. Mesin tidak bisa tahu apakah pemilik setuju,
tetapi bisa memastikan perubahannya terlihat.

MERAH: garis dasar bertambah dibanding cabang acuan (utang lama hanya boleh berkurang).
KUNING, ditulis paling atas supaya dibaca pemilik: `izin`, `disetujui_pemilik`, `tidak_perlu`, pekerjaan baru, dan pemakai luar yang baru ditulis.

Pakai: python periksa_penjaga.py [--acuan origin/main] [--self-test]
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from typing import Dict, List, Optional, Tuple

import _dasar as D
from _dasar import Guard, X, Y


def di_acuan(acuan: str, rel: str) -> Optional[dict]:
    r = subprocess.run(["git", "-C", str(D.REPO_ALAT), "show", f"{acuan}:{rel}"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else None


def nilai(lama: Dict[str, Optional[dict]], kini: Dict[str, dict]) -> Tuple[List[str], List[str]]:
    merah, kuning = [], []
    for nama, d in kini.items():
        a = lama.get(nama)
        if a is None:
            continue   # pemasangan pertama
        if "butir" in d:
            punya = Counter(D.kelompok(nama, k) for k in a["butir"])
            for k in sorted(d["butir"], key=lambda k: (k not in a["butir"], k)):
                punya[D.kelompok(nama, k)] -= 1
                if punya[D.kelompok(nama, k)] < 0:
                    merah.append(f"garis dasar {nama} bertambah: {k}")
        elif nama == "pekerjaan.json":
            for i, p in d["isi"].items():
                q = a["isi"].get(i)
                if q is None:
                    kuning.append(f"pekerjaan BARU: {p['nama']} [{i}], disetujui_pemilik={p.get('disetujui_pemilik') or 'BELUM'}"); q = {}
                for k, v in (p.get("izin") or {}).items():
                    if v != (q.get("izin") or {}).get(k):
                        kuning.append(f"PINTU TAMBAHAN diizinkan untuk '{p['nama']}': {k}, alasan: {v}")
                if p.get("disetujui_pemilik") and p["disetujui_pemilik"] != q.get("disetujui_pemilik"):
                    kuning.append(f"ditulis 'disetujui pemilik' {p['disetujui_pemilik']}: {p['nama']} → {p['pintu_resmi']}")
                if (p.get("batal") or {}).get("tidak_perlu") and p.get("batal") != q.get("batal"):
                    kuning.append(f"dinyatakan TIDAK PERLU pembatalan: {p['nama']}, alasan: {p['batal']['tidak_perlu']}")
        elif nama in ("pemakai_luar.json", "kolom_penting.json"):
            for k, v in d["isi"].items():
                if a["isi"].get(k) != v:
                    kuning.append(f"{nama}: {k} berubah menjadi {json.dumps(v, ensure_ascii=False)[:160]}")
    return merah, kuning


def jalan(arg: List[str]) -> int:
    acuan = arg[arg.index("--acuan") + 1] if "--acuan" in arg else "origin/main"
    kini = {p.name: json.loads(p.read_text(encoding="utf-8")) for d in (D.DASAR_DIR, D.REG_DIR) for p in sorted(d.glob("*.json")) if not p.name.startswith("_")}
    lama = {p.name: di_acuan(acuan, str(p.relative_to(D.REPO_ALAT))) for d in (D.DASAR_DIR, D.REG_DIR) for p in d.glob("*.json")}
    merah, kuning = nilai(lama, kini)
    if kuning:
        print(f"{Y}PERLU DIBACA PEMILIK ({len(kuning)}):{X}")
        for k in kuning:
            print(f"  {Y}!{X} {k}")
    g = Guard("INV-PINTU-08", f"penjaga tidak dilonggarkan (dibanding {acuan})"); g.bump(len(kini))
    for m in merah:
        g.add(m)
    return g.finish()


def uji_diri() -> int:
    g = Guard("INV-PINTU-08 SELF-TEST", "penjaga penjaga (dua arah)")
    p = lambda **k: {"nama": "Retur", "pintu_resmi": "Form retur", **k}  # noqa: E731
    lama = {"penulis_kolom.json": {"butir": {"roll.grade|services.x.f": ""}}, "a.json": {"butir": {"x": "", "y": ""}}, "pekerjaan.json": {"isi": {"r": p()}}, "baru.json": None}
    for n, kini, harap in [("sama, dan pemasangan pertama tidak dituduh", lama | {"baru.json": {"butir": {"z": ""}}}, (0, 0)), ("garis dasar menyusut", {"a.json": {"butir": {"x": ""}}}, (0, 0)), ("fungsi berganti nama", {"penulis_kolom.json": {"butir": {"roll.grade|services.x.baru": ""}}}, (0, 0)), ("penulis kedua di modul yang sama", {"penulis_kolom.json": {"butir": {"roll.grade|services.x.f": "", "roll.grade|services.x.g": ""}}}, (1, 0)), ("garis dasar bertambah", {"a.json": {"butir": {"x": "", "z": ""}}}, (1, 0)),
                           ("izin pintu tambahan terlihat", {"pekerjaan.json": {"isi": {"r": p(izin={"POST /x": "sebab"})}}}, (0, 1)), ("pekerjaan baru terlihat", {"pekerjaan.json": {"isi": {"r": p(), "s": p()}}}, (0, 1))]:
        g.bump(); m, k = nilai(lama, kini)
        if (len(m), len(k)) != harap:
            g.add(f"kasus '{n}': diharapkan {harap}, dapat {(len(m), len(k))}")
    return g.finish()


if __name__ == "__main__":
    sys.exit(uji_diri() if "--self-test" in sys.argv else jalan(sys.argv[1:]))
