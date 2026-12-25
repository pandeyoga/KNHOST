#!/usr/bin/env python3
"""INV-CASH-03 — uang yang sudah tercatat hanya mundur lewat pintunya (P1-F).

KELAS CACAT YANG DICEGAH:
  1. Kas dibatalkan (`status: "void"`) oleh tulisan sendiri-sendiri. Sebagian memeriksa "sudah dicocokkan dengan mutasi
     bank" lalu menulis tanpa syarat itu, sebagian tidak memeriksanya: kas batal sementara mutasi banknya tetap "cocok".
     Satu-satunya penulis = `services/kas_void_klaim.py` (`batal_kas`, `batalkan`, `void_dokumen`), syaratnya ikut tertulis.
  2. Titipan pelanggan berubah tanpa tanda langkah (`sekali=`): proses yang mati di tengah lalu diteruskan mengurangi atau
     menambah titipan dua kali.

Statik (`ast`) atas `backend/routers/**` dan `backend/services/**`. Yang diikuti pada aturan 1: `db.cash_transactions`,
`db["cash_transactions"]`, `db[COLL]` dengan `COLL = "cash_transactions"`, `pintu_status.*("cash_transactions", …)`, dan isi
`{"status": "void"}` yang ditulis langsung atau lewat variabel di fungsi yang sama.

`TERTINGGAL` = penulis lama yang berkasnya sedang dipegang unit lain; hanya boleh berkurang (jumlah turun = MERAH sampai
angkanya disesuaikan).

    python scripts/guardrails/verify_uang_mundur.py
    python scripts/guardrails/verify_uang_mundur.py --self-test
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard, G, R, X, buka_pintu_status  # noqa: E402

KAS, PINTU = "cash_transactions", "services/kas_void_klaim.py"
TULIS = {"update_one", "update_many", "find_one_and_update", "replace_one", "find_one_and_replace", "bulk_write"}
TITIPAN = {"adjust_deposit", "_adjust_deposit"}
#: berkas → jumlah tulisan `void` lama (pembatalan retur; dipindah bersama unit yang memegang berkasnya).
TERTINGGAL = {"services/purchase_return_service.py": 1, "services/return_service.py": 1,
              "services/return_roll_settlement_service.py": 1}


def _koleksi_kas(node: ast.AST, konstanta: set) -> bool:
    if isinstance(node, ast.Attribute):
        return node.attr == KAS
    if isinstance(node, ast.Subscript):
        s = node.slice
        return (isinstance(s, ast.Constant) and s.value == KAS) or (isinstance(s, ast.Name) and s.id in konstanta)
    return False


def _memuat_void(node: ast.AST) -> bool:
    return any(isinstance(n, ast.Dict) and any(
        isinstance(k, ast.Constant) and k.value == "status" and isinstance(v, ast.Constant) and v.value == "void"
        for k, v in zip(n.keys, n.values)) for n in ast.walk(node))


def kas_void(sumber: str) -> List[int]:
    """Baris tulisan `status: "void"` pada kas."""
    pohon = ast.parse(buka_pintu_status(sumber))
    konstanta = {t.id for n in pohon.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
                 and n.value.value == KAS for t in n.targets if isinstance(t, ast.Name)}
    out = set()
    for f in [n for n in ast.walk(pohon) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        isi = {t.id for n in ast.walk(f) if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and _memuat_void(n.value)
               for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}
        for n in ast.walk(f):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in TULIS
                    and _koleksi_kas(n.func.value, konstanta)):
                continue
            tulisan = n.args[1:] if n.func.attr != "bulk_write" else n.args
            if any(_memuat_void(a) or any(isinstance(x, ast.Name) and x.id in isi for x in ast.walk(a)) for a in tulisan):
                out.add(n.lineno)
    return sorted(out)


def titipan_tanpa_tanda(sumber: str) -> List[int]:
    """Baris perubahan titipan pelanggan tanpa `sekali=` (atau dengan teks kosong)."""
    out = set()
    for n in ast.walk(ast.parse(sumber)):
        if not isinstance(n, ast.Call):
            continue
        nama = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if nama in TITIPAN:
            tanda = next((k.value for k in n.keywords if k.arg == "sekali"), n.args[3] if nama == "adjust_deposit" and len(n.args) > 3 else None)
            if tanda is None or (isinstance(tanda, ast.Constant) and not tanda.value):
                out.add(n.lineno)
    return sorted(out)


def periksa(berkas: Dict[str, str], tertinggal: Optional[Dict[str, int]] = None) -> List[str]:
    sisa, out = dict(TERTINGGAL if tertinggal is None else tertinggal), []
    for rel, sumber in berkas.items():
        baris = kas_void(sumber) if KAS in sumber and rel != PINTU else []
        boleh = sisa.pop(rel, 0)
        if len(baris) > boleh:
            out += [f"{rel}:{b} membatalkan kas langsung — lewat `services/kas_void_klaim.py` (`batal_kas` / `void_dokumen`)."
                    for b in baris[boleh:]]
        elif len(baris) < boleh:
            out.append(f"TERTINGGAL {rel}: kini {len(baris)} dari {boleh} — sesuaikan atau hapus entrinya.")
        out += [f"{rel}:{b} mengubah titipan pelanggan tanpa `sekali=` — proses yang diteruskan mengubahnya dua kali."
                for b in (titipan_tanpa_tanda(sumber) if "adjust_deposit" in sumber else [])]
    return out + [f"TERTINGGAL {rel}: berkasnya tidak ada lagi — hapus entrinya." for rel in sisa]


def _berkas() -> Dict[str, str]:
    return {p.relative_to(BACKEND).as_posix(): p.read_text(encoding="utf-8") for d in ("routers", "services")
            for p in sorted((BACKEND / d).rglob("*.py")) if "__pycache__" not in p.parts}


def self_test() -> int:
    void = "    await db.cash_transactions.update_one({'id': i}, {'$set': {'status': 'void'}})\n"
    kasus = [
        ("void langsung", {"services/a.py": "async def f(i):\n" + void}, {}, 1),
        ("void lewat subskrip", {"services/a.py": "async def f(i):\n    await db['cash_transactions'].find_one_and_update({}, {'$set': {'status': 'void'}})\n"}, {}, 1),
        ("void lewat konstanta koleksi", {"services/a.py": "COLL = 'cash_transactions'\nasync def f(i):\n    await db[COLL].update_many({}, {'$set': {'status': 'void'}})\n"}, {}, 1),
        ("void lewat variabel", {"services/a.py": "async def f(i):\n    s = {'status': 'void'}\n    await db.cash_transactions.update_one({}, {'$set': s})\n"}, {}, 1),
        ("void lewat pintu status", {"services/a.py": "async def f(i):\n    await pintu_status.tulis('cash_transactions', {'id': i}, {'$set': {'status': 'void'}})\n"}, {}, 1),
        ("di pintunya", {PINTU: "async def f(i):\n" + void}, {}, 0),
        ("syarat bacaan, bukan tulisan", {"services/a.py": "async def f(i):\n    await db.cash_transactions.update_one({'status': 'void'}, {'$set': {'note': 'x'}})\n"}, {}, 0),
        ("dokumen lain", {"services/a.py": "async def f(i):\n    await db.ar_receipts.update_one({'id': i}, {'$set': {'status': 'void'}})\n# cash_transactions\n"}, {}, 0),
        ("tertinggal terdaftar", {"services/a.py": "async def f(i):\n" + void}, {"services/a.py": 1}, 0),
        ("tertinggal bertambah", {"services/a.py": "async def f(i):\n" + void + void}, {"services/a.py": 1}, 1),
        ("tertinggal sudah pindah", {"services/a.py": "x = 1\n"}, {"services/a.py": 1}, 1),
        ("tertinggal hilang", {}, {"services/a.py": 1}, 1),
        ("titipan tanpa tanda", {"services/a.py": "async def f(a):\n    await ar.adjust_deposit('c', 1, 'pt')\n"}, {}, 1),
        ("titipan bertanda kosong", {"services/a.py": "async def f(a):\n    await _adjust_deposit('c', 1, 'pt', sekali='')\n"}, {}, 1),
        ("titipan bertanda", {"services/a.py": "async def f(a):\n    await ar.adjust_deposit('c', 1, 'pt', sekali=f'{a}:pakai')\n"}, {}, 0),
    ]
    gagal = [n for n, b, t, harap in kasus if bool(periksa(b, t)) != bool(harap)]
    for n in gagal:
        print(f"  {R}✗{X} {n}")
    print(f"{R}[SELF-TEST GAGAL]{X}" if gagal else f"{G}[SELF-TEST OK]{X} {len(kasus)} kasus.")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-CASH-03", "Uang yang sudah tercatat hanya mundur lewat pintunya")
    berkas = _berkas()
    g.bump(len(berkas))
    for v in periksa(berkas):
        g.add(v)
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
