#!/usr/bin/env python3
"""INV-CARI-01 (G5-D) — teks kotak cari dicocokkan ke kode/nama barang hanya lewat pintu cari.

Kode dan nama barang disamarkan menurut peran pembaca (asal, pemasok, mutu, lot). Kotak cari yang mencocokkan teks langsung ke
isian tersimpan memberi hasil yang tidak sama dengan yang terlihat di layar. Pintunya:
  · barang (`products`)          → `katalog_service.lewat_cari`, `cari_dokumen.kueri_barang` / `id_barang`;
  · salinan di baris dokumen      → `cari_dokumen.saring_cari` / `klausa_cari` (`pagination.halaman_berstatus` sudah memakainya);
  · baris yang sudah di memori    → `cari_dokumen.baris_cocok` / `seperti_terlihat` / `halaman_terlihat`.

MERAH bila di `backend/routers/**` atau `backend/services/**` (di luar pintunya):
  · isian kode/nama barang diberi pola teks (`{"sku": {"$regex": …}}`, `{"items.sku": rx}`, `{f: rx for f in ("sku", …)}`);
  · isian itu ada di daftar kolom `build_search(...)`;
  · teks dicocokkan di Python (`q in r["sku"].lower()`, `rx.search(r["product_name"])`).
`name` ikut dihitung bila kuerinya atas `products`/`product_templates` atau `sku` ada di daftar yang sama.
Pengecualian ditulis di `BOLEH` dengan alasannya; pengecualian yang tidak terpakai lagi juga merah.

    python scripts/guardrails/verify_pintu_cari.py [--self-test]
"""
from __future__ import annotations

import ast
import functools
import os
import re
import sys
from typing import Dict, List, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, B, X  # noqa: E402

BARANG = {"sku", "product_sku", "product_name", "input_sku", "output_sku", "sku_prefix", "sku_name", "nama_barang"}
PINTU = {"services/cari_dokumen.py", "services/katalog_service.py", "services/kode_produk_service.py"}
#: "berkas::fungsi" → alasan. Fungsi tingkat berkas ditulis `<modul>`.
BOLEH: Dict[str, str] = {
    "routers/products.py::list_products": "saringan lebar jalur lama tanpa halaman; putusannya `cocok_cari_produk` (seperti terlihat)",
    "services/handheld_tasks.py::catalog": "saringan lebar; putusannya `cocok_cari_produk` (seperti terlihat)",
    "services/product_template_service.py::_induk_terlihat": "saringan lebar; putusannya `cocok_cari_produk` (seperti terlihat)",
    "services/product_supersede.py::hints": "kode utuh yang diketik persis, bukan potongan; jawabannya tetap disamarkan",
    "services/bmm_import_service.py::_cari_induk": "pencocokan nama persis saat impor, bukan kotak cari",
    "services/ekatalog_barang.py::cocok_cari": "yang dicocokkan kode umum (`kode_umum`), bukan kode tersimpan",
}

POLA = {"$regex"}
COCOK = ("search", "match", "fullmatch", "findall")
KECIL = ("lower", "casefold", "upper")
_NAMA_POLA = re.compile(r"(^|_)(rx|regex|pola)(_|$)")
_COCOK_DB = {"$regexMatch", "$regexFind", "$indexOfCP"}


@functools.lru_cache(maxsize=2000)
def _urai(teks: str) -> ast.Module:
    return ast.parse(teks)


def _teks(x: ast.AST) -> str:
    if isinstance(x, ast.JoinedStr) and x.values:   # f"{awalan}.sku" → ekornya
        return _teks(x.values[-1])
    return x.value if isinstance(x, ast.Constant) and isinstance(x.value, str) else ""


def _nama_panggilan(x: ast.Call) -> str:
    return x.func.attr if isinstance(x.func, ast.Attribute) else getattr(x.func, "id", "")


def _barang(nama: str) -> bool:
    return nama.lstrip("$").rpartition(".")[2] in BARANG


def _berpola(x: ast.AST, pola: Set[str]) -> bool:
    """Nilai ini pola teks: `{"$regex": …}`, nama yang diisi dengannya, atau pembantu `_rx(...)` / `re.compile(...)`."""
    if isinstance(x, ast.Dict):
        return any(_teks(k) in POLA for k in x.keys if k is not None)
    if isinstance(x, ast.Name):
        return x.id in pola or bool(_NAMA_POLA.search(x.id))
    if isinstance(x, ast.Call):
        nama = _nama_panggilan(x)
        return nama in ("compile", "Regex") or bool(_NAMA_POLA.search(nama.lower()))
    return False


def _kolom(x: ast.AST, tetap: Dict[str, List[str]]) -> List[str]:
    """Teks di daftar/tuple (atau tetapan yang menunjuk ke sana)."""
    if isinstance(x, (ast.List, ast.Tuple, ast.Set)):
        return [t for e in x.elts for t in ([_teks(e)] if _teks(e) else _kolom(e.value, tetap) if isinstance(e, ast.Starred) else [])]
    if isinstance(x, ast.Name):
        return tetap.get(x.id, [])
    if isinstance(x, ast.Attribute):
        return tetap.get(x.attr, [])
    if isinstance(x, ast.BinOp):
        return _kolom(x.left, tetap) + _kolom(x.right, tetap)
    return []


def _isian(x: ast.AST) -> Set[str]:
    """Isian yang dibaca dari baris di ekspresi ini: `r["sku"]`, `r.get("product_name")`."""
    out = set()
    for a in ast.walk(x):
        if isinstance(a, ast.Subscript) and _teks(a.slice):
            out.add(_teks(a.slice))
        elif isinstance(a, ast.Call) and isinstance(a.func, ast.Attribute) and a.func.attr == "get" and a.args and _teks(a.args[0]):
            out.add(_teks(a.args[0]))
    return out


def pembungkus(teks: str) -> Set[str]:
    """Fungsi yang meneruskan daftar kolom dari pemanggilnya ke pola teks (`def _cari(q, kolom): return build_search(q, kolom)`)."""
    out = set()
    for f in ast.walk(_urai(teks)):
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        par = {a.arg for a in [*f.args.args, *f.args.kwonlyargs, *([f.args.vararg] if f.args.vararg else [])]}
        for a in ast.walk(f):
            if isinstance(a, ast.Call) and _nama_panggilan(a) == "build_search" and len(a.args) > 1:
                x = a.args[1]
            elif isinstance(a, (ast.ListComp, ast.GeneratorExp)) and isinstance(a.elt, ast.Dict) and any(_berpola(v, set()) for v in a.elt.values):
                x = a.generators[0].iter
            else:
                continue
            if any(isinstance(z, ast.Name) and z.id in par for z in ast.walk(x)):
                out.add(f.name)
    return out


def _mencocokkan(f: ast.AST, dari: Set[str]) -> bool:
    """Ada `kata in <teks kecil dari nama di `dari`>` di fungsi/ekspresi ini."""
    return any(isinstance(a, ast.Compare) and any(isinstance(o, ast.In) for o in a.ops)
               and any(isinstance(z, ast.Attribute) and z.attr in KECIL for c in a.comparators for z in ast.walk(c))
               and any(isinstance(z, ast.Name) and z.id in dari for c in a.comparators for z in ast.walk(c)) for a in ast.walk(f))


def pencocok(teks: str) -> Tuple[Set[str], Set[str]]:
    """(fungsi yang mencocokkan teks dengan isian dari pemanggilnya, fungsi yang menyebut kode/nama barang sebagai teks cari)."""
    cocok, sebut = set(), set()
    for f in ast.walk(_urai(teks)):
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            par = {a.arg for a in [*f.args.args, *f.args.kwonlyargs, *([f.args.vararg] if f.args.vararg else [])]}
            if _mencocokkan(f, par) and not any(_barang(k) for k in _isian(f)):
                cocok.add(f.name)
            if len(f.body) <= 2 and any(isinstance(z, ast.Return) for z in f.body) and any(
                    _barang(_teks(z)) for z in ast.walk(f) if isinstance(z, ast.Constant)):
                sebut.add(f.name)
    return cocok, sebut


def _atas_barang(simpul: ast.AST) -> bool:
    """Ada `db.products` / `db.product_templates` di pernyataan ini."""
    return any(isinstance(a, ast.Attribute) and a.attr in ("products", "product_templates") for a in ast.walk(simpul))


def periksa(teks: str, bungkus: Set[str] = frozenset(), cocok: Set[str] = frozenset(), sebut: Set[str] = frozenset()) -> List[Tuple[str, int, str]]:
    """→ [(fungsi, baris, sebab)] pada satu sumber."""
    pohon = _urai(teks)
    tetap: Dict[str, List[str]] = {}
    for a in [*pohon.body, *(z for z in ast.walk(pohon) if isinstance(z, ast.Assign) and isinstance(z.targets[0], ast.Tuple))]:
        if isinstance(a, ast.Assign) and isinstance(a.targets[0], ast.Tuple):   # kol, isian = (db.x, ("name", "sku")) if … else …
            isi = [k for z in ast.walk(a.value) if isinstance(z, (ast.Tuple, ast.List)) for k in _kolom(z, {})]
            for t in a.targets[0].elts:
                if isinstance(t, ast.Name) and any(_barang(k) for k in isi):
                    tetap.setdefault(t.id, isi)
            continue
        if isinstance(a, (ast.Assign, ast.AnnAssign)) and a.value is not None:
            isi = _kolom(a.value, tetap)
            for t in a.targets if isinstance(a, ast.Assign) else [a.target]:
                if isinstance(t, ast.Name) and isi:
                    tetap[t.id] = isi
    hasil: Set[Tuple[str, int, str]] = set()

    def lingkup(simpul: ast.AST, nama_fungsi: str) -> None:
        anak: List[ast.AST] = []

        def kumpul(n: ast.AST) -> None:
            for a in ast.iter_child_nodes(n):
                if isinstance(a, (ast.FunctionDef, ast.AsyncFunctionDef)) and nama_fungsi == "<modul>":
                    lingkup(a, a.name)
                else:
                    anak.append(a)
                    kumpul(a)
        kumpul(simpul)
        pola = {t.id for a in anak if isinstance(a, ast.Assign) and (_berpola(a.value, set()) or (
            isinstance(a.value, ast.IfExp) and _berpola(a.value.body, set()))) for t in a.targets if isinstance(t, ast.Name)}
        rak = {t.id for a in anak if isinstance(a, ast.Assign) and any(_barang(k) for k in _isian(a.value))   # teks gabungan yang dicari
               and any(isinstance(z, ast.Attribute) and z.attr in KECIL for z in ast.walk(a.value))
               for t in a.targets if isinstance(t, ast.Name)}
        ikut_nama = _atas_barang(simpul) if nama_fungsi != "<modul>" else False

        def kena(ks: List[str]) -> List[str]:
            b = [k for k in ks if _barang(k)]
            return b + [k for k in ks if k == "name" and b and k not in b]
        for a in anak:
            if isinstance(a, ast.Dict):
                for k, v in zip(a.keys, a.values):
                    kunci = _teks(k) if k is not None else ""
                    if kunci and _berpola(v, pola) and (_barang(kunci) or (kunci == "name" and ikut_nama)):
                        hasil.add((nama_fungsi, a.lineno, f"`{kunci}` diberi pola teks"))
                    if kunci in _COCOK_DB and any(_barang(_teks(z)) for z in ast.walk(v) if _teks(z).startswith("$")):
                        hasil.add((nama_fungsi, a.lineno, f"{kunci} atas kode/nama barang"))
            elif isinstance(a, (ast.ListComp, ast.GeneratorExp, ast.SetComp)):
                el = a.elt
                if isinstance(el, ast.Dict) and any(_berpola(v, pola) for v in el.values):
                    for g in a.generators:
                        for k in kena(_kolom(g.iter, tetap)):
                            hasil.add((nama_fungsi, a.lineno, f"`{k}` diberi pola teks"))
                if any(isinstance(z, ast.Call) and _nama_panggilan(z) in COCOK and isinstance(z.func, ast.Attribute) and _berpola(z.func.value, pola)
                       for z in ast.walk(el)) or _mencocokkan(el, {z.id for z in ast.walk(el) if isinstance(z, ast.Name)}):
                    for g in a.generators:
                        for k in kena(_kolom(g.iter, tetap)):
                            hasil.add((nama_fungsi, a.lineno, f"`{k}` dicocokkan di Python"))
            elif isinstance(a, ast.Call):
                f = a.func
                nama = _nama_panggilan(a)
                if nama == "build_search" or nama in bungkus:
                    for x in [*a.args, *(kw.value for kw in a.keywords)]:
                        for k in kena(_kolom(x, tetap)):
                            hasil.add((nama_fungsi, a.lineno, f"`{k}` diteruskan ke {nama}"))
                elif nama == "halaman_baris":
                    for kw in a.keywords:
                        for k in _isian(kw.value) if kw.arg == "cari" else ():
                            if _barang(k):
                                hasil.add((nama_fungsi, a.lineno, f"`{k}` dicocokkan di Python"))
                        if kw.arg == "cari" and (getattr(kw.value, "id", "") or getattr(kw.value, "attr", "")) in sebut:
                            hasil.add((nama_fungsi, a.lineno, "kode/nama barang dicocokkan di Python"))
                elif nama in cocok:
                    for k in {k for x in a.args for k in _isian(x)}:
                        if _barang(k):
                            hasil.add((nama_fungsi, a.lineno, f"`{k}` dicocokkan lewat {nama}"))
                elif nama in COCOK and isinstance(f, ast.Attribute) and (_berpola(f.value, pola) or (
                        getattr(f.value, "id", "") == "re" and a.args and not _teks(a.args[0]))):
                    for k in {k for x in a.args for k in _isian(x)}:
                        if _barang(k):
                            hasil.add((nama_fungsi, a.lineno, f"`{k}` dicocokkan di Python"))
            elif isinstance(a, ast.Compare) and any(isinstance(o, ast.In) for o in a.ops) and not _teks(a.left):
                kecil = any(isinstance(z, ast.Attribute) and z.attr in KECIL for c in a.comparators for z in ast.walk(c))
                if any(isinstance(c, ast.Name) and c.id in rak for c in a.comparators):
                    hasil.add((nama_fungsi, a.lineno, "kode/nama barang dicocokkan di Python"))
                for k in {k for c in a.comparators for k in _isian(c)} if kecil else ():
                    if _barang(k):
                        hasil.add((nama_fungsi, a.lineno, f"`{k}` dicocokkan di Python"))
        if any(isinstance(a, ast.Call) and _nama_panggilan(a) in ("seperti_terlihat", "baris_cocok") for a in anak):
            hasil.difference_update({h for h in hasil if h[0] == nama_fungsi and "dicocokkan" in h[2]})   # barisnya sudah disamarkan
    lingkup(pohon, "<modul>")
    return sorted(hasil, key=lambda h: (h[1], h[2]))


def berkas():
    for akar in ("routers", "services"):
        for p in sorted((BACKEND / akar).rglob("*.py")):
            r = p.relative_to(BACKEND).as_posix()
            if r not in PINTU and "__pycache__" not in r:
                yield r, p


def main() -> int:
    g = Guard("INV-CARI-01", "teks kotak cari dicocokkan ke kode/nama barang hanya lewat pintu cari")
    terpakai: Set[str] = set()
    semua = [(nama, p.read_text(encoding="utf-8")) for nama, p in berkas()]
    bungkus = set().union(*(pembungkus(t) for _n, t in semua))
    pasangan = [pencocok(t) for _n, t in semua]
    cocok, sebut = set().union(*(a for a, _b in pasangan)), set().union(*(b for _a, b in pasangan))
    for nama, isi in semua:
        g.bump()
        for fungsi, baris, sebab in periksa(isi, bungkus, cocok, sebut):
            kunci = f"{nama}::{fungsi}"
            if kunci in BOLEH:
                terpakai.add(kunci)
                continue
            g.add(f"{nama}:{baris} {fungsi}() {sebab} → lewat cari_dokumen.saring_cari / kueri_barang / baris_cocok.")
    for kunci in sorted(set(BOLEH) - terpakai):
        g.add(f"pengecualian `{kunci}` tidak terpakai lagi; hapus dari BOLEH.")
    return g.finish()


def self_test() -> int:
    kasus = [
        ("pola langsung ke kode → MERAH", 'def f(q):\n    rx = {"$regex": q}\n    return {"$or": [{"number": rx}, {"items.sku": rx}]}', 1),
        ("pola ditulis di tempat → MERAH", 'def f(q):\n    return {"product_name": {"$regex": q, "$options": "i"}}', 1),
        ("nama barang di products → MERAH", 'def f(q):\n    rx = {"$regex": q}\n    return db.products.find({"name": rx})', 1),
        ("daftar kolom build_search → MERAH", 'CARI = ("number", "items.sku")\ndef f(q):\n    return build_search(q, CARI)', 1),
        ("kolom diulang di daftar → MERAH", 'def f(q):\n    return [{k: _rx(q)} for k in ("sku", "name")]', 2),
        ("lewat fungsi pembungkus → MERAH", 'def _cari(q, kolom):\n    return build_search(q, kolom)\ndef f(q):\n    return _cari(q, ("sku",))', 1),
        ("kolom dari pilihan bercabang → MERAH", 'def f(q, b):\n    k, isi = (db.a, ("code",)) if b else (db.products, ("name", "sku"))\n    return build_search(q, isi)', 2),
        ("dicocokkan di Python → MERAH", 'def f(q, rows):\n    return [r for r in rows if q in f"{r[\'sku\']} {r[\'number\']}".lower()]', 1),
        ("teks gabungan dicocokkan di Python → MERAH", 'def f(q, r):\n    isi = " ".join([r["sku"], r["number"]]).lower()\n    return q in isi', 1),
        ("lewat fungsi pencocok → MERAH", 'def cocok(q, *isi):\n    return q in " ".join(isi).lower()\ndef f(q, r):\n    return cocok(q, r["sku"])', 1),
        ("rx.search atas kolom berulang → MERAH", 'def f(q, r):\n    rx = re.compile(q)\n    return any(rx.search(str(r.get(k))) for k in ("sku", "number"))', 1),
        ("pencocokan di dalam agregasi → MERAH", 'P = {"$regexMatch": {"input": "$sku", "regex": "x"}}', 1),
        ("lewat pintu cari → hijau", 'async def f(q):\n    return await saring_cari("sales_orders", {}, q, ["number", "items.sku"])', 0),
        ("baris yang sudah disamarkan → hijau", 'async def f(q, rows):\n    rows = await seperti_terlihat(rows)\n    return [r for r in rows if q in r["sku"].lower()]', 0),
        ("kolom bukan barang → hijau", 'def f(q):\n    rx = {"$regex": q}\n    return build_search(q, ["number", "customer_name"]), db.customers.find({"name": rx})', 0),
        ("kode persis tanpa pola → hijau", 'def f(k):\n    return db.products.find({"sku": k, "name": {"$in": [k]}})', 0),
    ]
    gagal = 0
    print(f"{B}== SELF-TEST INV-CARI-01 =={X}")
    for nama, isi, harap in kasus:
        dapat = len(periksa(isi, pembungkus(isi), *pencocok(isi)))
        gagal += dapat != harap
        print(f"  [{G + 'PASS' + X if dapat == harap else R + 'FAIL' + X}] {nama} (harap={harap}, dapat={dapat})")
    print(f"{R}{B}  SELF-TEST MERAH ({gagal} kasus).{X}" if gagal else f"{G}  HIJAU — penjaga menuduh pencarian mentah dan menerima pintu cari.{X}")
    return gagal


if __name__ == "__main__":
    raise SystemExit((1 if self_test() else 0) if "--self-test" in sys.argv else main())
