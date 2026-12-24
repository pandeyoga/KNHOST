#!/usr/bin/env python3
"""INV-STATUS-01 — status dokumen hanya ditulis lewat pintunya, dan kamus status layar = kamus server.

KENAPA. Status dokumen dulu ditulis di ±90 tempat. Sebagian menyimpan riwayat, sebagian tidak (status pesanan dari kemajuan
gudang berganti tanpa jejak), sehingga linimasa, notifikasi, dan daftar kerja tidak bisa mengandalkan "kapan dokumen ini
berpindah dan oleh siapa". Pintunya `services/pintu_status.py`: menulis status dan mencatat kejadiannya (`doc_events`)
sekaligus.

APA YANG DIPERIKSA (statik, tanpa basis data):
  1. `db.<koleksi terdaftar>.update_one/update_many/find_one_and_update/bulk_write` yang `$set`-nya memuat status dokumen
     (langsung, lewat variabel, `finish_set(...)`, atau lewat isian pemanggil yang tidak terbaca) di luar pintu → dihitung
     per berkas; jumlahnya hanya boleh TURUN (`baselines/pintu_status.json`).
  2. `frontend/src/utils/kamusStatus.json` = hasil `scripts/buat_kamus_status.py` (kamus server `doc_status_registry`).

Pakai: python scripts/guardrails/verify_pintu_status.py [--daftar] [--update] [--self-test]
"""
from __future__ import annotations

import ast
import collections
import json
import sys
from pathlib import Path
from typing import Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT, B, G, Guard, R, X, Y  # noqa: E402

BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
import doc_status_registry as kamus  # noqa: E402

TULIS = {"update_one", "update_many", "find_one_and_update", "bulk_write", "replace_one"}
#: Pintunya sendiri + penulisan yang memang bukan perpindahan dokumen (seed awal dijalankan sebelum ada pemakai).
BUKAN = {"services/pintu_status.py", "services/doc_events.py"}
BASE = ROOT / "scripts" / "guardrails" / "baselines" / "pintu_status.json"
FIELD: Dict[str, str] = {m["koleksi"]: m["field"] for m in kamus.JENIS.values()}


def _nama_db(n: ast.AST) -> bool:
    return isinstance(n, ast.Name) and n.id in ("db", "_db", "database")


def _teks_konstan(tree: ast.Module) -> Dict[str, str]:
    return {t.id: n.value.value for n in tree.body
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
            for t in n.targets if isinstance(t, ast.Name)}


def _koleksi(n: ast.AST, konst: Dict[str, str]) -> str:
    """Nama koleksi yang ditulis: `db.x`, `db["x"]`, `db[KONSTANTA]`; "" bila bukan akses koleksi."""
    if isinstance(n, ast.Attribute) and _nama_db(n.value):
        return n.attr
    if isinstance(n, ast.Subscript) and _nama_db(n.value):
        s = n.slice
        if isinstance(s, ast.Constant):
            return str(s.value)
        return konst.get(ast.unparse(s), "")
    return ""


def _lingkungan(fn: ast.AST, field: str) -> Tuple[Dict[str, list], set]:
    """Isi tiap variabel lokal (untuk menelusuri `$set` yang dirakit dulu) + parameter fungsi yang isinya tidak terbaca."""
    env: Dict[str, list] = collections.defaultdict(list)
    for n in ast.walk(fn):   # `"stage" in isi` / `isi["stage"]` → isian itu mengurus status
        if isinstance(n, ast.Compare) and isinstance(n.left, ast.Constant) and n.left.value == field:
            env["{sebut}"] += [c.id for c in n.comparators if isinstance(c, ast.Name)]
        elif isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and isinstance(n.slice, ast.Constant) \
                and n.slice.value == field:
            env["{sebut}"].append(n.value.id)
    a = fn.args
    param = {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs]} | ({a.kwarg.arg} if a.kwarg else set())
    for n in ast.walk(fn):
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                if isinstance(t, ast.Name):
                    env[t.id].append(n.value)
                elif isinstance(t, ast.Subscript):
                    kunci, dasar = [], t
                    while isinstance(dasar, ast.Subscript):
                        kunci.append(dasar.slice.value if isinstance(dasar.slice, ast.Constant) else None)
                        dasar = dasar.value
                    if isinstance(dasar, ast.Name) and kunci[::-1] in ([field], ["$set", field]):
                        env[dasar.id].append(True)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update":
            dasar = n.func.value
            while isinstance(dasar, ast.Subscript):
                dasar = dasar.value
            if isinstance(dasar, ast.Name):
                if any(k.arg == field for k in n.keywords):
                    env[dasar.id].append(True)
                env[dasar.id] += n.args
    return env, param


def _memuat(n, env, param, field, dalam=0) -> bool:
    if n is True:
        return True
    if n is None or dalam > 7:
        return False
    ulang = lambda x: _memuat(x, env, param, field, dalam + 1)  # noqa: E731
    if isinstance(n, ast.Dict):
        for k, v in zip(n.keys, n.values):
            if k is None:
                if ulang(v):
                    return True
            elif isinstance(k, ast.Constant) and (k.value == field or (k.value == "$set" and ulang(v))):
                return True
        return False
    if isinstance(n, ast.Name):
        if any(ulang(x) for x in env.get(n.id, []) if x is not n):
            return True
        if n.id in env.get("{sebut}", []) and any(isinstance(x, ast.DictComp) for x in env.get(n.id, [])):
            return True   # isian disalin dari data pemanggil dan fungsi ini mengurus statusnya
        # isian dari pemanggil (`fields`, `**extra`) tidak terbaca di sini → anggap bisa memuat status
        return n.id in param and not env.get(n.id)
    if isinstance(n, ast.List):   # pembaruan bertahap (pipeline)
        return any(ulang(x) for x in n.elts)
    if isinstance(n, ast.IfExp):
        return ulang(n.body) or ulang(n.orelse)
    if isinstance(n, ast.BoolOp):
        return any(ulang(v) for v in n.values)
    if isinstance(n, ast.Call):
        nama = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if nama == "finish_set" or nama == "dict":
            return any(k.arg == field for k in n.keywords) or any(ulang(x) for x in n.args)
    return False


def periksa_sumber(src: str) -> List[Tuple[int, str, str]]:
    """[(baris, fungsi, koleksi)] tulisan status di luar pintu pada satu berkas."""
    tree = ast.parse(src)
    konst, out = _teks_konstan(tree), []
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        dalam = [x for n in ast.walk(fn) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n is not fn
                 for x in ast.walk(n)]
        milik_anak = {id(x) for x in dalam}
        cache: Dict[str, tuple] = {}
        for c in ast.walk(fn):
            if id(c) in milik_anak or not (isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
                                           and c.func.attr in TULIS):
                continue
            kol = _koleksi(c.func.value, konst)
            field = FIELD.get(kol)
            if not field:
                continue
            if c.func.attr == "bulk_write":
                kena = f'"{field}"' in (ast.get_source_segment(src, fn) or "")
            else:
                env, param = cache.setdefault(field, _lingkungan(fn, field))
                ubah = c.args[1] if len(c.args) > 1 else next((k.value for k in c.keywords if k.arg == "update"), None)
                kena = _memuat(ubah, env, param, field)
            if kena:
                out.append((c.lineno, fn.name, kol))
    return out


def semua() -> Dict[str, List[Tuple[int, str, str]]]:
    out = {}
    for sub in ("routers", "services"):
        for f in sorted((BACKEND / sub).glob("*.py")):
            rel = f"{sub}/{f.name}"
            if rel in BUKAN:
                continue
            hasil = periksa_sumber(f.read_text(encoding="utf-8"))
            if hasil:
                out[rel] = hasil
    return out


def self_test() -> int:
    P = "async def f(x, isi, **lagi):\n    "
    kasus = [
        ("$set status langsung → merah", P + 'await db.sales_orders.update_one({"id": x}, {"$set": {"status": "done"}})', 1),
        ("tanpa status → hijau", P + 'await db.sales_orders.update_one({"id": x}, {"$set": {"note": "a"}})', 0),
        ("status di saringan saja → hijau",
         P + 'await db.sales_orders.update_one({"id": x, "status": "done"}, {"$set": {"note": "a"}})', 0),
        ("dirakit di variabel → merah",
         P + 'u = {"note": 1}\n    u["status"] = "done"\n    await db.purchase_orders.update_one({"id": x}, {"$set": u})', 1),
        ("lewat finish_set → merah",
         P + 'await db.ar_receipts.update_one({"id": x}, saga.finish_set({"status": "void"}))', 1),
        ("isian pemanggil → merah", P + 'await db.makloon_orders.update_one({"id": x}, {"$set": {**isi, "a": 1}})', 1),
        ("kata kunci bebas → merah", P + 'await db.md_samples.update_one({"id": x}, {"$set": lagi})', 1),
        ("salinan isian yang mengurus tahap → merah",
         P + 'u = {k: v for k, v in isi.items()}\n    if "stage" in u:\n        pass\n'
             '    await db.crm_leads.update_one({"id": x}, {"$set": u})', 1),
        ("koleksi lain → hijau", P + 'await db.customers.update_one({"id": x}, {"$set": {"status": "active"}})', 0),
        ("koleksi lewat konstanta → merah",
         'KOL = "visit_plans"\n' + P + 'await db[KOL].update_one({"id": x}, {"$set": {"status": "batal"}})', 1),
        ("prospek: tahap = statusnya → merah", P + 'await db.crm_leads.update_one({"id": x}, {"$set": {"stage": "won"}})', 1),
        ("lewat pintu → hijau", P + 'await pintu.tulis("sales_orders", {"id": x}, {"$set": {"status": "done"}})', 0),
    ]
    gagal = 0
    for nama, src, harap in kasus:
        dapat = len(periksa_sumber(src))
        gagal += dapat != harap
        print(f"  [{G + 'PASS' + X if dapat == harap else R + 'FAIL' + X}] {nama} (harap={harap}, dapat={dapat})")
    print((R + "SELF-TEST MERAH" if gagal else G + "SELF-TEST HIJAU") + X)
    return gagal


def main() -> int:
    kini = semua()
    jumlah = {k: len(v) for k, v in kini.items()}
    if "--daftar" in sys.argv:
        for rel, xs in kini.items():
            for baris, fn, kol in xs:
                print(f"{rel}:{baris} {fn} → {kol}")
    lama = json.loads(BASE.read_text(encoding="utf-8")) if BASE.exists() else {"files": {}}
    dasar: Dict[str, int] = lama.get("files", {})
    if "--update" in sys.argv or "--init" in sys.argv:
        baru = jumlah if "--init" in sys.argv else {k: min(v, jumlah.get(k, 0)) for k, v in dasar.items() if jumlah.get(k)}
        BASE.write_text(json.dumps({"_catatan": "INV-STATUS-01 — tulisan status di luar pintu per berkas; hanya boleh turun.",
                                    "files": dict(sorted(baru.items()))}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"baseline: {sum(baru.values())} tulisan di {len(baru)} berkas")
        return 0
    g = Guard("INV-STATUS-01", "status dokumen ditulis lewat pintunya; kamus status layar = kamus server")
    for rel, n in sorted(jumlah.items()):
        g.bump()
        if n > dasar.get(rel, 0):
            for baris, fn, kol in kini[rel]:
                g.add(f"backend/{rel}:{baris} `{fn}` menulis status `{kol}` di luar pintu ({n}, batas {dasar.get(rel, 0)}). "
                      f"Pakai `pintu_status.tulis(\"{kol}\", saring, ubah, …)` supaya kejadiannya tercatat.")
    turun = {k: (v, jumlah.get(k, 0)) for k, v in dasar.items() if jumlah.get(k, 0) < v}
    if turun:
        print(f"{Y}  turun dari garis dasar (jalankan --update): "
              + ", ".join(f"{k} {a}→{b}" for k, (a, b) in turun.items()) + X)
    print(f"{B}  tulisan status di luar pintu: {sum(jumlah.values())} (garis dasar {sum(dasar.values())}){X}")
    g.bump()
    sys.path.insert(0, str(ROOT / "scripts"))
    import buat_kamus_status as bks
    if not bks.BERKAS.exists() or bks.BERKAS.read_text(encoding="utf-8") != bks.isi():
        g.add("frontend/src/utils/kamusStatus.json tidak sama dengan kamus server — jalankan `python scripts/buat_kamus_status.py`.")
    return g.finish()


if __name__ == "__main__":
    sys.exit(1 if self_test() else 0) if "--self-test" in sys.argv else sys.exit(main())
