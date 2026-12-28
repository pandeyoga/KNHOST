#!/usr/bin/env python3
"""INV-PRODUK-01 — catatan pendaftaran barang (nama berkas, batch, pemasok, "PERKIRAAN") tidak pernah dikirim sebagai keterangan produk.

Satu fungsi untuk semua jawaban: `services/catatan_artikel.untuk_layar`. Yang diperiksa (statik; bukti jalannya ada di
`backend/tests_mem/test_PRODUK1_sapuan_catatan.py`, yang mengetuk SEMUA alamat GET dengan barang bercatatan):

  R1  jaring di jawaban terpasang: `redaksi_respons.terapkan` memanggil `catatan_artikel.jaring`
  R2  pintu yang mengirim dokumen barang utuh memakai `untuk_layar` (`PINTU`)
  R3  rute tidak mengembalikan dokumen `products`/`product_templates` yang dibaca utuh tanpa `untuk_layar` atau `public_product`
  R4  bacaan yang memilih `description` atau `catatan_kerja` barang (untuk unduhan, cetakan, label, asisten) hanya di fungsi yang memakainya juga

    python scripts/guardrails/verify_catatan_artikel.py [--self-test]
"""
import ast
import sys
from pathlib import Path
from typing import Iterator, List, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import Guard  # noqa: E402

BE = Path(__file__).resolve().parents[2] / "backend"
KOLEKSI = {"products", "product_templates"}
BACA = {"find", "find_one", "find_one_and_update"}
SARING = {"untuk_layar", "public_product", "pisahkan", "susun_induk"}
ISIAN = {"description", "catatan_kerja"}
#: (berkas, fungsi) yang mengirim dokumen barang utuh ke layar.
PINTU = [("services/catalog_access.py", "public_product"), ("services/katalog_service.py", "lengkapi"), ("routers/products.py", "stock_breakdown"),
         ("routers/products.py", "update_product"), ("routers/products.py", "delete_product"), ("routers/product_templates.py", "patch_template")]


def _nama(n: ast.AST) -> str:
    return n.attr if isinstance(n, ast.Attribute) else n.id if isinstance(n, ast.Name) else ""


def _koleksi(n: ast.AST) -> str:
    if isinstance(n, ast.Attribute) and n.attr in KOLEKSI:
        return n.attr
    if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and n.slice.value in KOLEKSI:
        return n.slice.value
    return ""


def _proyeksi(c: ast.Call) -> Optional[ast.AST]:
    if len(c.args) > 1 and _nama(c.func) != "find_one_and_update":
        return c.args[1]
    return next((k.value for k in c.keywords if k.arg == "projection"), None)


def _dipilih(p: Optional[ast.AST]) -> Optional[Set[str]]:
    """Isian yang dipilih; None = dokumen utuh; himpunan kosong = tidak bisa dibaca dari sini (nama lain, gabungan)."""
    if p is None:
        return None
    if not isinstance(p, ast.Dict):
        return set()
    pilih = {k.value for k, v in zip(p.keys, p.values) if isinstance(k, ast.Constant) and k.value != "_id" and not (isinstance(v, ast.Constant) and not v.value)}
    if any(k is None for k in p.keys):
        return pilih
    return pilih or (set() if any(isinstance(k, ast.Constant) and k.value in ISIAN for k in p.keys) else None)


def _bacaan(akar: ast.AST) -> Iterator[ast.Call]:
    for n in ast.walk(akar):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in BACA and _koleksi(n.func.value):
            yield n


def _memanggil(akar: ast.AST, nama: Set[str]) -> bool:
    return any(isinstance(n, ast.Call) and _nama(n.func) in nama for n in ast.walk(akar))


def _fungsi(pohon: ast.AST) -> Iterator[ast.AST]:
    return (n for n in ast.walk(pohon) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))


def _dikirim(n: Optional[ast.AST]) -> Iterator[ast.AST]:
    """Nilai yang ikut terkirim bila `n` dikembalikan: isi kamus, daftar, penyatuan, dan bungkus yang tidak menyaring."""
    if n is None:
        return
    if isinstance(n, ast.Dict):
        for v in n.values:
            yield from _dikirim(v)
    elif isinstance(n, (ast.List, ast.Tuple)):
        for v in n.elts:
            yield from _dikirim(v)
    elif isinstance(n, (ast.ListComp, ast.GeneratorExp)):
        yield from _dikirim(n.elt)
        yield from (g.iter for g in n.generators)
    elif isinstance(n, (ast.Await, ast.Starred)):
        yield from _dikirim(n.value)
    elif isinstance(n, ast.IfExp):
        yield from _dikirim(n.body)
        yield from _dikirim(n.orelse)
    elif isinstance(n, ast.Call) and _nama(n.func) in {"safe_doc", "strip_cost_fields", "envelope", "dict", "list"}:
        yield n
        for a in n.args:
            yield from _dikirim(a)
    else:
        yield n


def periksa(rel: str, teks: str) -> List[str]:
    pohon, salah = ast.parse(teks), []
    for f in _fungsi(pohon):
        bersih = _memanggil(f, SARING)
        for c in _bacaan(f):
            pilih = _dipilih(_proyeksi(c))
            if pilih and pilih & ISIAN and not bersih:
                salah.append(f"{rel}:{c.lineno} [R4] {f.name} memilih {', '.join(sorted(pilih & ISIAN))} barang tanpa `catatan_artikel.untuk_layar`")
        if not rel.startswith("routers/"):
            continue
        utuh = {id(c) for c in _bacaan(f) if _dipilih(_proyeksi(c)) is None}
        if not utuh:
            continue
        nama: Set[str] = set()
        for n in ast.walk(f):
            if isinstance(n, ast.Assign) and not _memanggil(n.value, SARING) and any(id(x) in utuh for x in ast.walk(n.value)) \
                    and not isinstance(n.value, (ast.DictComp, ast.SetComp, ast.BoolOp, ast.Compare)):
                nama |= {t.id for t in n.targets if isinstance(t, ast.Name)}
        for r in ast.walk(f):
            if isinstance(r, ast.Return):
                for v in _dikirim(r.value):
                    if (isinstance(v, ast.Name) and v.id in nama) or id(v) in utuh:
                        salah.append(f"{rel}:{r.lineno} [R3] {f.name} mengirim dokumen barang utuh tanpa `catatan_artikel.untuk_layar`")
    return salah


def main() -> int:
    g = Guard("INV-PRODUK-01", "catatan pendaftaran barang tidak pernah dikirim sebagai keterangan produk")
    n = 0
    for f in sorted([*(BE / "routers").glob("*.py"), *(BE / "services").glob("*.py")]):
        n += 1
        for x in periksa(f.relative_to(BE).as_posix(), f.read_text(encoding="utf-8")):
            g.add(x)
    redaksi = ast.parse((BE / "services/redaksi_respons.py").read_text(encoding="utf-8"))
    if not any(f.name == "terapkan" and _memanggil(f, {"jaring"}) for f in _fungsi(redaksi)):
        g.add("services/redaksi_respons.py [R1] `terapkan` tidak lagi memanggil `catatan_artikel.jaring`")
    for rel, nama in PINTU:
        ada = [f for f in _fungsi(ast.parse((BE / rel).read_text(encoding="utf-8"))) if f.name == nama]
        if not ada or not _memanggil(ada[0], {"untuk_layar"}):
            g.add(f"{rel} [R2] {nama} {'tidak ditemukan' if not ada else 'tidak memakai `untuk_layar`'}")
    g.bump(n + 1 + len(PINTU))
    return g.finish()


def self_test() -> int:
    r, s = "routers/x.py", "services/x.py"
    kasus = [
        ("rute mengirim dokumen utuh = merah", r, 'async def a():\n    p = await db.products.find_one({"id": 1}, {"_id": 0})\n    return p\n', 1),
        ("dibungkus safe_doc di dalam kamus = merah", r, 'async def a():\n    p = safe_doc(await db.products.find_one({"id": 1}, {"_id": 0}))\n    return {"product": p}\n', 1),
        ("dikembalikan langsung = merah", r, 'async def a():\n    return await db.product_templates.find_one({"id": 1}, {"_id": 0})\n', 1),
        ("lewat untuk_layar = hijau", r, 'async def a():\n    p = untuk_layar(await db.products.find_one({"id": 1}, {"_id": 0}), manage=False)\n    return p\n', 0),
        ("hanya memakai satu isiannya = hijau", r, 'async def a():\n    p = await db.products.find_one({"id": 1}, {"_id": 0})\n    return {"nama": p["name"]}\n', 0),
        ("pilihan kolom tanpa keterangan = hijau", r, 'async def a():\n    p = await db.products.find_one({"id": 1}, {"_id": 0, "name": 1})\n    return p\n', 0),
        ("unduhan memilih keterangan barang = merah", s, 'async def a():\n    async for p in db.products.find({}, {"_id": 0, "name": 1, "description": 1}):\n        pass\n', 1),
        ("memilih keterangan lalu menyaringnya = hijau", s, 'async def a():\n    async for p in db.products.find({}, {"_id": 0, "description": 1}):\n        untuk_layar(p, manage=False)\n', 0),
        ("membuang keterangan dari bacaannya = hijau", s, 'async def a():\n    return await db.products.find({}, {"_id": 0, "description": 0}).to_list(5)\n', 0),
        ("koleksi lain = hijau", r, 'async def a():\n    return await db.suppliers.find_one({"id": 1}, {"_id": 0})\n', 0),
    ]
    gagal = 0
    for nama, rel, kode, harap in kasus:
        ok = len(periksa(rel, kode)) == harap
        gagal += not ok
        print(f"  {'✓' if ok else '✗'} {nama}")
    print("SELF-TEST lolos" if not gagal else f"SELF-TEST GAGAL {gagal}")
    return 1 if gagal else 0


if __name__ == "__main__":
    raise SystemExit(self_test() if "--self-test" in sys.argv else main())
