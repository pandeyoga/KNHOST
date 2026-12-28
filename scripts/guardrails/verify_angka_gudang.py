#!/usr/bin/env python3
"""INV-UANG-GUDANG-01 (PP-07) — angka baru di dokumen pembelian harus dinyatakan: uang (disamarkan bagi petugas gudang) atau bukan uang.

Daftar isian uang selalu kalah cepat dari isian baru. Pemeriksa ini kebalikannya: setiap isian yang DITULIS sebagai angka di layanan pesanan pembelian,
retur ke pemasok, penerimaan, tagihan, dan kontrabon (`BERKAS`) harus ada di salah satu daftar `backend/nominal_registry.py`:
  * uang: `KUNCI_UANG_GUDANG`, `KUNCI_HPP_RESPONS`, `UANG_GUDANG_JALUR`, atau bernama harga (`nominal._HARGA_GUDANG`, tertutup dengan sendirinya);
  * bukan uang: `ANGKA_BUKAN_UANG` (jumlah, panjang, roll, hari, persen, urutan) atau peta `PETA_BUKAN_UANG`.
Yang tidak dikenal = MERAH, walau belum ada data uji yang mengisinya. Pasangannya `tests_mem/test_GB_PP07_gudang_angka_dikenal.py`: semua jawaban keluarga
dokumen itu dibaca sebagai petugas gudang dan tiap angkanya diperiksa dengan daftar yang sama. Satu nama di kedua daftar = MERAH juga.

Angka dikenali dari cara menghitungnya: `round(…)`, `float(…)`, `sum(…)`, `from_cents(…)`, hitungan, konstanta selain 0/1 (proyeksi basis data), nama yang
diisi salah satunya, dan fungsi yang mengembalikan `float`/`int`.
Pakai:  python3 scripts/guardrails/verify_angka_gudang.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import re
import sys
from collections import defaultdict
from typing import Any, Dict, FrozenSet, List, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import ROOT, Guard  # noqa: E402

BERKAS = tuple(f"services/{n}.py" for n in (
    "purchase_return_service", "purchase_return_remedy", "retur_tanpa_harga", "qc_service", "po_amendment_service", "po_susun", "po_persetujuan", "po_pricing",
    "po_close_settlement_service", "po_board_service", "blanket_po_service", "grir_service", "goods_receipt_service", "goods_receipt_close_service",
    "inbound_complete_service", "vendor_bill_service", "nilai_retur_beli", "isi_tagihan", "tagihan_po_service", "contra_bon_service")) + tuple(f"routers/{n}.py" for n in (
        "purchase_orders", "purchase_orders_extra", "purchase_returns", "vendor_bills", "contra_bons"))
HITUNG = {"round", "float", "int", "sum", "abs", "from_cents", "to_cents", "_round", "len"}
#: Sama dengan `nominal._HARGA_GUDANG` dan `_BUKAN_HARGA` (disamarkan dengan sendirinya); dijaga tetap sama oleh pemeriksa ini.
HARGA = re.compile(r"(^|_)(price|harga|hpp|cogs|margin|subtotal|amount|nilai|dpp)(_|$)")
BUKAN_HARGA = re.compile(r"(_count|_days|_qty|_id|_ids|_rolls|_pct|_percent|_persen|_rate|_pembilang|_penyebut)$")


def _daftar() -> Tuple[FrozenSet[str], FrozenSet[str]]:
    sys.path.insert(0, str(ROOT / "backend"))
    import nominal_registry as reg   # data murni: tidak membuka basis data
    uang = reg.KUNCI_UANG_GUDANG | reg.KUNCI_HPP_RESPONS | frozenset().union(*reg.UANG_GUDANG_JALUR.values())
    return frozenset(uang), frozenset().union(*reg.ANGKA_BUKAN_UANG.values())


def _pengembali_angka() -> Set[str]:
    out = set()
    for p in (ROOT / "backend" / "services").rglob("*.py"):
        for f in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.returns is not None and re.fullmatch(
                    r"(Optional\[)?(float|int)\]?( \| None)?", ast.unparse(f.returns)):
                out.add(f.name)
    return out


def _nama(n: ast.AST) -> str:
    return n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else ""


def _angka(v: ast.AST, lokal: Dict[str, List[ast.AST]], fungsi: Set[str], dalam: int = 0) -> bool:
    if isinstance(v, ast.Await):
        return _angka(v.value, lokal, fungsi, dalam)
    if isinstance(v, ast.Constant):
        return isinstance(v.value, (int, float)) and not isinstance(v.value, bool) and (isinstance(v.value, float) or v.value not in (0, 1, -1))
    if isinstance(v, ast.Call):
        return _nama(v.func) in HITUNG or _nama(v.func) in fungsi or (_nama(v.func) in ("max", "min") and any(_angka(a, lokal, fungsi, dalam) for a in v.args))
    if isinstance(v, ast.BinOp):
        return not isinstance(v.op, ast.Mod) and (_angka(v.left, lokal, fungsi, dalam) or _angka(v.right, lokal, fungsi, dalam))
    if isinstance(v, ast.UnaryOp):
        return not isinstance(v.op, ast.Not) and _angka(v.operand, lokal, fungsi, dalam)
    if isinstance(v, ast.IfExp):
        return _angka(v.body, lokal, fungsi, dalam) or _angka(v.orelse, lokal, fungsi, dalam)
    if isinstance(v, ast.Name) and dalam < 3:
        return any(_angka(x, lokal, fungsi, dalam + 1) for x in lokal.get(v.id, []))
    return False


def tertulis(sumber: str, fungsi: Set[str]) -> List[Tuple[str, str, int]]:
    """[(isian, fungsi, baris)] — isian yang ditulis sebagai angka: di dict, `$set` (`remedy.x`), dan `dok["x"] = …`."""
    out = []
    for f in ast.walk(ast.parse(sumber)):
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        lokal: Dict[str, List[ast.AST]] = defaultdict(list)
        for n in ast.walk(f):
            for t in n.targets if isinstance(n, ast.Assign) else ():
                pasangan = [(t, n.value)] if isinstance(t, ast.Name) else list(zip(t.elts, n.value.elts)) if isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) else []
                for a, b in pasangan:
                    if isinstance(a, ast.Name):
                        lokal[a.id].append(b)
        for n in ast.walk(f):
            pasangan = []
            if isinstance(n, ast.Dict):
                pasangan = [(k.value, v) for k, v in zip(n.keys, n.values) if isinstance(k, ast.Constant)]
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update":
                pasangan = [(k.arg, k.value) for k in n.keywords if k.arg]
            elif isinstance(n, (ast.Assign, ast.AugAssign)):
                t = n.targets[0] if isinstance(n, ast.Assign) else n.target
                if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant):
                    pasangan = [(t.slice.value, n.value)]
            out += [(k.rsplit(".", 1)[-1], f.name, n.lineno) for k, v in pasangan if isinstance(k, str) and not k.startswith("$") and _angka(v, lokal, fungsi)]
    return out


def asing(sumber: str, fungsi: Set[str], uang: FrozenSet[str], bukan: FrozenSet[str]) -> List[Tuple[str, str, int]]:
    return [t for t in tertulis(sumber, fungsi) if t[0] not in uang and t[0] not in bukan and f".{t[0]}" not in bukan
            and not any(b.endswith(f".{t[0]}") for b in bukan) and not (HARGA.search(t[0]) and not BUKAN_HARGA.search(t[0]))]


def main() -> int:
    g = Guard("INV-UANG-GUDANG-01", "angka baru di dokumen pembelian dinyatakan uang atau bukan uang")
    uang, bukan = _daftar()
    fungsi = _pengembali_angka()
    for k in sorted(uang & bukan):
        g.add(f"`{k}` ada di daftar uang dan daftar bukan uang sekaligus.")
    for k in sorted(k for k in bukan if HARGA.search(k.rsplit(".", 1)[-1]) and not BUKAN_HARGA.search(k)):
        g.add(f"`{k}` bernama harga, jadi tidak boleh terdaftar sebagai bukan uang.")
    isi = (ROOT / "backend" / "services" / "nominal.py").read_text(encoding="utf-8")
    for pola in (HARGA, BUKAN_HARGA):
        g.bump()
        if pola.pattern not in isi:
            g.add("pola nama harga di `nominal.py` sudah berubah. Samakan `HARGA`/`BUKAN_HARGA` di pemeriksa ini.")
    sudah: Set[str] = set()
    for rel in BERKAS:
        for k, f, baris in asing((ROOT / "backend" / rel).read_text(encoding="utf-8"), fungsi, uang, bukan):
            g.bump()
            if k not in sudah:
                g.add(f"{rel}:{baris} `{f}` menulis angka `{k}` yang belum dinyatakan. Uang: tambahkan ke `KUNCI_UANG_GUDANG`. Bukan uang: daftarkan di `ANGKA_BUKAN_UANG`.")
            sudah.add(k)
        g.bump()
    return g.finish()


def self_test() -> int:
    uang, bukan = frozenset({"paid_total"}), frozenset({"qty", ".total"})
    fungsi: Any = {"selisih_buku"}
    kasus = [
        ("selisih lewat fungsi", "def f(r):\n    d = selisih_buku(r)\n    return {'book_value_diff': d}\n", True),
        ("selisih lewat max", "def f(a, b):\n    return {'over_paid': max(round(a - b, 2), 0.0)}\n", True),
        ("ditulis di $set bertitik", "async def f(x):\n    await db.p.update_one({}, {'$set': {'ringkas.sisa_uang': float(x)}})\n", True),
        ("ditulis lewat kurung", "def f(d, x):\n    d['sisa_uang'] = round(x, 2)\n", True),
        ("ditulis lewat update", "def f(d, x):\n    d.update(sisa_uang=round(x, 2))\n", True),
        ("uang yang terdaftar", "def f(x):\n    return {'paid_total': round(x, 2)}\n", False),
        ("jumlah yang terdaftar", "def f(x):\n    return {'qty': float(x)}\n", False),
        ("bernama harga", "def f(x):\n    return {'net_subtotal': round(x, 2)}\n", False),
        ("proyeksi basis data", "async def f():\n    return await db.p.find_one({}, {'_id': 0, 'sisa_uang': 1})\n", False),
        ("teks", "def f(x):\n    return {'judul': f'{x}'}\n", False),
    ]
    gagal = 0
    for nama, isi, merah in kasus:
        cocok = bool(asing(isi, fungsi, uang, bukan)) == merah
        gagal += not cocok
        print(f"  {'ok  ' if cocok else 'GAGAL'} {'merah' if merah else 'hijau'}: {nama}")
    print(f"{'GAGAL ' + str(gagal) if gagal else 'LULUS'}: {len(kasus)} kasus")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv[1:] else main())
