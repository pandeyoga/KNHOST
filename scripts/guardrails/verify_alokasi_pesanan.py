#!/usr/bin/env python3
"""INV-LOT-01 — pencadangan roll untuk pesanan penjualan hanya lewat `services/alokasi_pesanan.py` (gelombang besar G1-D).

KELAS CACAT YANG DICEGAH: aturan lot toko (`customers.lot_policy`) dulu hanya diteruskan dari satu pemanggil. Isi
kekurangan otomatis, roll pilihan, dan Ganti Roll memanggil mesin roll tanpa toko dan tanpa aturannya, sehingga sisa
pesanan toko "wajib satu lot" terisi lot lain tanpa bertanya. Pembungkusnya mewajibkan konteks pesanan lengkap; penjaga
ini menolak jalan pintas.

APA YANG DIPERIKSA (statik, `ast`, tanpa basis data): di `backend/routers/**` & `backend/services/**`, setiap pemakaian
nama `allocate_and_reserve_rolls`, `preview_line_allocation`, atau `reserve_specific_rolls` (dipanggil, diimpor, atau
diteruskan) di luar berkas yang boleh → MERAH. Yang boleh: `roll_service.py` (mesinnya), `alokasi_pesanan.py` (pintunya),
dan `manual_issue_service.py` (barang keluar tanpa pesanan: tidak punya toko). Juga: `KonteksPesanan` tidak boleh punya
isian berbawaan — bawaan membuat pemanggil bisa lupa lagi.

    python scripts/guardrails/verify_alokasi_pesanan.py
    python scripts/guardrails/verify_alokasi_pesanan.py --self-test   # bukti-merah dua arah
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard, ROOT, G, R, X  # noqa: E402

MESIN = {"allocate_and_reserve_rolls", "preview_line_allocation", "reserve_specific_rolls"}
#: `reserve_specific_rolls` boleh dari barang keluar manual; dua fungsi otomatis tidak boleh dari siapa pun.
BOLEH = {"services/roll_service.py": MESIN, "services/alokasi_pesanan.py": MESIN,
         "services/manual_issue_service.py": {"reserve_specific_rolls"}}
PINTU = "services/alokasi_pesanan.py"


def periksa_sumber(sumber: str, nama: str, boleh: set) -> List[str]:
    out = []
    for n in ast.walk(ast.parse(sumber)):
        dipakai = ([n.id] if isinstance(n, ast.Name) else [n.attr] if isinstance(n, ast.Attribute)
                   else [a.name for a in n.names] if isinstance(n, ast.ImportFrom)
                   else [n.value] if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in MESIN else [])
        out += [f"{nama}:{n.lineno} memakai `{x}` langsung — lewat `services/alokasi_pesanan.py` (konteks pesanan wajib)."
                for x in dipakai if x in MESIN - boleh]
    return sorted(set(out))


def isian_berbawaan(sumber: str) -> List[str]:
    kelas = next((n for n in ast.walk(ast.parse(sumber)) if isinstance(n, ast.ClassDef) and n.name == "KonteksPesanan"), None)
    if kelas is None:
        return [f"{PINTU}: kelas `KonteksPesanan` tidak ditemukan."]
    return [f"{PINTU}:{n.lineno} isian `{getattr(n.target, 'id', '?')}` punya bawaan — pemanggil bisa lupa mengisinya."
            for n in kelas.body if isinstance(n, ast.AnnAssign) and n.value is not None]


def _berkas() -> List[Path]:
    return [p for d in ("routers", "services") for p in sorted((BACKEND / d).rglob("*.py")) if "__pycache__" not in p.parts]


def periksa() -> List[str]:
    out = []
    for p in _berkas():
        rel = p.relative_to(BACKEND).as_posix()
        out += periksa_sumber(p.read_text(encoding="utf-8"), rel, BOLEH.get(rel, set()))
    return out + isian_berbawaan((BACKEND / PINTU).read_text(encoding="utf-8"))


def self_test() -> int:
    kasus = [
        ("panggil lewat impor", "from services.roll_service import allocate_and_reserve_rolls\n", set(), 1),
        ("panggil lewat modul", "from services import roll_service\nasync def f():\n    await roll_service.reserve_specific_rolls([], {})\n", set(), 1),
        ("impor berganti nama", "from services.roll_service import preview_line_allocation as p\n", set(), 1),
        ("getattr", "import services.roll_service as r\nf = getattr(r, 'allocate_and_reserve_rolls')\n", set(), 1),
        ("lewat pintu", "from services import alokasi_pesanan as ap\nasync def f(c):\n    await ap.cadangkan(c, 'p', 1, sebagian=True)\n", set(), 0),
        ("disebut di keterangan", '"""memakai allocate_and_reserve_rolls lewat pintu"""\n', set(), 0),
        ("barang keluar manual: roll pilihan boleh", "from services.roll_service import reserve_specific_rolls\n", {"reserve_specific_rolls"}, 0),
        ("barang keluar manual: otomatis tidak boleh", "from services.roll_service import allocate_and_reserve_rolls\n", {"reserve_specific_rolls"}, 1),
    ]
    gagal = [n for n, src, boleh, harap in kasus if bool(periksa_sumber(src, "x.py", boleh)) != bool(harap)]
    if not isian_berbawaan("class KonteksPesanan:\n    order_id: str\n    customer_id: str = ''\n"):
        gagal.append("isian berbawaan tidak tertangkap")
    if isian_berbawaan("class KonteksPesanan:\n    order_id: str\n    customer_id: str\n"):
        gagal.append("isian tanpa bawaan ikut dituduh")
    if not isian_berbawaan("x = 1\n"):
        gagal.append("kelas hilang tidak tertangkap")
    for n in gagal:
        print(f"  {R}✗{X} {n}")
    print(f"{R}[SELF-TEST GAGAL]{X}" if gagal else f"{G}[SELF-TEST OK]{X} {len(kasus) + 3} kasus.")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-LOT-01", "Pencadangan roll pesanan lewat satu pintu berkonteks")
    g.bump(len(_berkas()) + 1)
    for v in periksa():
        g.add(v)
    return g.finish()


if __name__ == "__main__":
    assert ROOT.exists()
    sys.exit(main())
