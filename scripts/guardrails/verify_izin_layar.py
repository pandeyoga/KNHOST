#!/usr/bin/env python3
"""INV-PERM-03 — hak yang ditanyakan layar harus ada di katalog izin server.

KENAPA. Tombol "Buat pengiriman" sesudah truk berangkat memeriksa hak `logistics.create`, padahal katalog hanya punya view, manage,
dan update. Tombolnya tidak pernah muncul bagi siapa pun, dan tidak ada galat yang menunjukkannya. Kebalikan dari INV-PERM-01 (izin di
katalog yang tidak diperiksa server).

APA YANG DIPERIKSA (statik), semua berkas `frontend/src` selain uji:
  1. `can(perms, "<sumber>", "<aksi>")` dan `canCurrent("<sumber>", "<aksi>")`, termasuk pilihan `syarat ? "a" : "b"`;
  2. pembungkus setempat, `const izin = (a) => can(perms, "<sumber>", a)` lalu `izin("<aksi>")`, dan `(m, a) => can(perms, m, a)`;
  3. pasangan di isian bernama izin (`izin`, `perm`, `perms`, `permission`, `need`, `requires`): `["<sumber>", "<aksi>"]`.
Pasangannya harus ada di `backend/permissions_config.py` (`DEFAULT_PERMISSIONS` + `EXTRA_ACTIONS`).

Pakai: python scripts/guardrails/verify_izin_layar.py [--self-test]
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterator, List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, FRONTEND, G, Guard, R, X  # noqa: E402

sys.path.insert(0, str(BACKEND))

NAMA = r"[A-Za-z_$][\w$]*"
TEKS = re.compile(r"""["']([a-z_]+)["']""")
KOMENTAR = re.compile(r"/\*.*?\*/|(?<![:\"'])//[^\n]*", re.S)
ISIAN = re.compile(r"\b(?:izin|perms?|permissions?|need|requires)\s*[:=]\s*\{?\s*(\[)")
PASANGAN = re.compile(r"""\[\s*["']([a-z_]+)["']\s*,\s*["']([a-z_]+)["']\s*\]""")
BUNGKUS = re.compile(rf"\b(?:const|let|function)\s+({NAMA})\s*(?:=\s*)?\(?\s*({NAMA})\s*(?:,\s*({NAMA})\s*)?\)?\s*(?:=>|\{{\s*return)\s*(?:!!|Boolean\()?\s*can(?:Current)?\(")


def katalog() -> Dict[str, Set[str]]:
    import permissions_config as pc
    out: Dict[str, Set[str]] = defaultdict(set)
    for sumber in (*pc.DEFAULT_PERMISSIONS.values(), pc.EXTRA_ACTIONS):
        for k, v in sumber.items():
            out[k] |= set(v)
    return out


def _isi_kurung(teks: str, buka: int) -> str:
    """Isi kurung yang dibuka tepat sebelum posisi `buka`."""
    dalam, i = 1, buka
    while dalam and i < len(teks):
        dalam += (teks[i] in "([{") - (teks[i] in ")]}")
        i += 1
    return teks[buka:i - 1]


def _pecah(isi: str) -> List[str]:
    """Argumen tingkat pertama."""
    out, dalam, awal = [], 0, 0
    for i, c in enumerate(isi):
        dalam += (c in "([{") - (c in ")]}")
        if c == "," and not dalam:
            out.append(isi[awal:i])
            awal = i + 1
    return [*out, isi[awal:]]


def _nilai(arg: str) -> List[str]:
    """Teks yang mungkin dari satu argumen: "a", atau kedua sisi `syarat ? "a" : "b"`. Selain itu tidak diketahui."""
    arg = arg.strip()
    if TEKS.fullmatch(arg):
        return [arg[1:-1]]
    m = re.search(r"\?(?!\.)\s*([\"'][a-z_]+[\"'])\s*:\s*([\"'][a-z_]+[\"'])$", arg)
    return [m.group(1)[1:-1], m.group(2)[1:-1]] if m else []


def pasangan(isi: str) -> Iterator[Tuple[int, str, str]]:
    """(posisi, sumber, aksi) yang ditanyakan berkas ini."""
    isi = KOMENTAR.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), isi)
    for m in re.finditer(r"\bcan(?:Current)?\(", isi):
        arg = _pecah(_isi_kurung(isi, m.end()))
        if len(arg) >= 2:
            yield from ((m.start(), s, a) for s in _nilai(arg[-2]) for a in _nilai(arg[-1]))
    for m in BUNGKUS.finditer(isi):
        nama, p1, p2 = m.group(1), m.group(2), m.group(3)
        arg = [x.strip() for x in _pecah(_isi_kurung(isi, m.end()))]
        if len(arg) < 2:
            continue
        for c in re.finditer(rf"(?<![\w$.]){re.escape(nama)}\(", isi):
            pakai = _pecah(_isi_kurung(isi, c.end()))
            if arg[-1] == p1 and not p2:
                yield from ((c.start(), s, a) for s in _nilai(arg[-2]) for a in _nilai(pakai[0]))
            elif p2 and arg[-2:] == [p1, p2] and len(pakai) >= 2:
                yield from ((c.start(), s, a) for s in _nilai(pakai[0]) for a in _nilai(pakai[1]))
    for m in ISIAN.finditer(isi):
        yield from ((m.start(), *p.groups()) for p in PASANGAN.finditer("[" + _isi_kurung(isi, m.end()) + "]"))


def periksa(nama: str, isi: str, kenal: Dict[str, Set[str]]) -> Tuple[int, List[str]]:
    n, salah = 0, []
    for pos, sumber, aksi in pasangan(isi):
        n += 1
        if aksi not in kenal.get(sumber, ()):
            ada = ", ".join(sorted(kenal.get(sumber, ()))) or "sumber dayanya sendiri tidak ada"
            salah.append(f"{nama}:{isi[:pos].count(chr(10)) + 1} {sumber}.{aksi} tidak ada di katalog izin ({ada}): tombolnya tidak pernah muncul")
    return n, sorted(set(salah))


def self_test() -> int:
    kenal = {"logistics": {"view", "manage"}, "wms": {"approve"}}
    merah = ['can(user?.permissions, "logistics", "create")', 'canCurrent("logistik", "view")',
             'can(p, "logistics", baru ? "create" : "manage")', 'const izin = (a) => can(user?.permissions, "wms", a);\nizin("setuju")',
             'const boleh = (m, a) => can(perms, m, a);\nboleh("logistics", "create")', '{ key: "x", izin: ["logistics", "create"] }',
             'const requires = [["wms", "approve"], ["wms", "hapus"]]']
    hijau = ['can(perms(user, 1), "logistics", "manage")', '// can(p, "logistics", "create")', 'can(p, "wms", aksi)',
             'const izin = (a) => can(p, "wms", a);\nizin("approve")', '["logistics", "create"].includes(x)', '<A izin={["wms", "approve"]} />']
    gagal = [f"tidak tertangkap: {s}" for s in merah if not periksa("a.jsx", s, kenal)[1]]
    gagal += [f"salah tuduh: {s} → {x}" for s in hijau if (x := periksa("a.jsx", s, kenal)[1])]
    for g in gagal:
        print(f"{R}✗{X} {g}")
    print(f"{R}SELF-TEST GAGAL{X}" if gagal else f"{G}[SELF-TEST PASS]{X} {len(merah)} pelanggaran tertangkap, {len(hijau)} bentuk sah lolos.")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g, kenal = Guard("INV-PERM-03", "Hak yang ditanyakan layar ada di katalog izin server"), katalog()
    for f in sorted((FRONTEND / "src").rglob("*.js*")):
        if f.suffix not in (".js", ".jsx") or "__tests__" in f.parts or f.name.endswith(".test.js"):
            continue
        n, salah = periksa(str(f.relative_to(FRONTEND / "src")), f.read_text(encoding="utf-8"), kenal)
        g.bump(n)
        for x in salah:
            g.add(x)
    if g.checks < 700:
        g.add(f"hanya {g.checks} pemeriksaan hak terbaca (biasanya lebih dari 700): bentuk penulisannya berubah, sesuaikan penjaga ini")
    return g.finish()


if __name__ == "__main__":
    raise SystemExit(main())
