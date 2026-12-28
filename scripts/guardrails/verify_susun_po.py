#!/usr/bin/env python3
"""INV-PO-BELI-01 (PP-07) — PO dirakit satu penyusun, harga belinya dicari satu pencari, dan harga jual tidak pernah menjadi harga beli.

Dulu tiap pintu merakit PO-nya sendiri: barang yang sama lewat form, permintaan, penawaran, kontrak, dan Tanya KN bisa berharga jual, bersatuan
roll, atau bertermin lain. MERAH bila, di `backend/routers` dan `backend/services` (kecuali `PENGECUALIAN` yang beralasan):

  [1] fungsi menyisipkan ke `purchase_orders` tanpa memanggil `po_susun.rakit` di fungsi yang sama;
  [2] kode pembelian (`BELI`) membaca `price` dari barang (`prod.get("price")`, `products[x]["price"]`) — itu harga JUAL;
  [3] harga pemasok dicari di luar `harga_beli.cari`: memanggil `supplier_service.resolve_price`, `hpp_perkiraan.baris_po_terakhir`, atau
      `resolve_active(contract_type="purchase")` langsung;
dan di `frontend/src` (kecuali uji):
  [4] alamat harga (`/resolve-sourcing`) dipanggil di luar `hargaBeli.js`, atau PO dilahirkan (`post` ke `/purchase-orders` atau `/realize-many`)
      di luar form Buat PO (`BuatPOModal.jsx`);
  [5] layar pembelian mengisi harga beli dari `harga_pokok` atau harga jual barangnya.

Pengecualian yang tidak terpakai lagi = MERAH juga, supaya daftarnya hanya menyempit.
Pakai:  python3 scripts/guardrails/verify_susun_po.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import re
import sys
from typing import Dict, List, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import ROOT, Guard  # noqa: E402

PENCARI, PENYUSUN = "services/harga_beli.py", "services/po_susun.py"
BELI = {f"services/{n}.py" for n in (
    "harga_beli", "po_susun", "pemasok_barang", "pr_sourcing_service", "rfq_service", "blanket_po_service", "po_amendment_service", "purchase_requisition_service",
    "restock_service", "fulfillment_wizard_service", "special_order_fulfillment", "makloon_order_service", "makloon_po_bahan", "ai_actions", "ai_forecast", "supplier_service",
    "supplier_item_service")} | {f"routers/{n}.py" for n in ("purchase_orders", "purchase_orders_extra", "purchase_requisitions", "rfq", "suppliers", "supplier_items")}
BARANG = {"p", "prod", "product", "produk", "barang", "bahan"}
KUMPULAN = {"prods", "products", "produk", "by_id", "prod_map", "pmap"}
PENGECUALIAN: Dict[str, str] = {
    "services/blanket_po_service.py:create_blanket:1": "kontrak berjumlah = perjanjian, bukan pesanan; pemasok dan harganya lewat pintu yang sama",
    "services/pr_sourcing_service.py:_simpan_dari_pr:1": "menyimpan PO yang sudah dirakit `_lahirkan_po` bersama catatan di permintaannya",
    "services/harga_beli.py:sama_harga_jual:2": "satu-satunya pembaca harga jual: mengenali harga jual yang terlanjur tertulis di permintaan lama",
}
PESAN = {1: "menyisipkan PO tanpa penyusunnya. Pakai `po_susun.susun` lalu `po_susun.rakit`.",
         2: "membaca harga jual barang di kode pembelian. Pakai `harga_beli.cari`; belum diketahui = kosong.",
         3: "mencari harga pemasok sendiri. Pakai `harga_beli.cari`.",
         4: "melahirkan PO atau mencari harganya di luar form Buat PO. Pakai `BuatPOModal` dan `cariHarga`.",
         5: "mengisi harga beli dari harga pokok atau harga jual. Kosongkan; server yang mencarinya."}


def _nama(n: ast.AST) -> str:
    return n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else ""


def _barang(n: ast.AST) -> bool:
    """`prod`, `products[x]`, `prods.get(x)`, atau `(prods.get(x) or {})`."""
    if isinstance(n, ast.BoolOp):
        return any(_barang(v) for v in n.values)
    if isinstance(n, ast.Subscript):
        return _nama(n.value) in KUMPULAN
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get":
        return _nama(n.func.value) in KUMPULAN
    return isinstance(n, ast.Name) and n.id in BARANG


def _teks(n: ast.AST) -> str:
    return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else ""


def pindai_py(sumber: str, rel: str) -> List[Tuple[int, str, int]]:
    """[(aturan, fungsi, baris)]"""
    out: List[Tuple[int, str, int]] = []
    pohon = ast.parse(sumber)
    fungsi = [f for f in ast.walk(pohon) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))]
    dalam = {id(n) for f in fungsi for x in ast.walk(f) if x is not f and isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in [x]}
    for f in (f for f in fungsi if id(f) not in dalam):
        panggil = [n for n in ast.walk(f) if isinstance(n, ast.Call)]
        merakit = any(isinstance(n.func, ast.Attribute) and n.func.attr == "rakit" and _nama(n.func.value) in ("po_susun", "susun_po") for n in panggil)
        for n in panggil:
            a = n.func
            if isinstance(a, ast.Attribute) and a.attr in ("insert_one", "insert_many") and not merakit and (
                    _nama(a.value) == "purchase_orders" or (isinstance(a.value, ast.Subscript) and _teks(a.value.slice) == "purchase_orders")):
                out.append((1, f.name, n.lineno))
            if rel in BELI and isinstance(a, ast.Attribute) and a.attr == "get" and n.args and _teks(n.args[0]) == "price" and _barang(a.value):
                out.append((2, f.name, n.lineno))
            if rel not in (PENCARI, "services/supplier_service.py", "services/hpp_perkiraan.py") and (
                    _nama(a) in ("resolve_price", "baris_po_terakhir")
                    or (_nama(a) == "resolve_active" and any(k.arg == "contract_type" and _teks(k.value) == "purchase" for k in n.keywords))):
                out.append((3, f.name, n.lineno))
        for n in ast.walk(f):
            if rel in BELI and isinstance(n, ast.Subscript) and _teks(n.slice) == "price" and isinstance(n.ctx, ast.Load) and _barang(n.value):
                out.append((2, f.name, n.lineno))
    return out


LAHIR = re.compile(r"\.post\(\s*`[^`]*/(?:purchase-orders|purchase-requisitions/realize-many)`")
HARGA = re.compile(r"\b(?:est_price|price|harga|contract_price)\s*:\s*[^,}\n]*\b(?:p|prod|product|barang)\??\.(?:harga_pokok|price)\b|\bharga_pokok\b[^\n]*\best_price\b")


def pindai_js(sumber: str, rel: str) -> List[Tuple[int, str, int]]:
    out = []
    form, harga = rel.endswith("admin/po/BuatPOModal.jsx"), rel.endswith("admin/po/hargaBeli.js")
    layar = "/purchasing/" in rel or "/admin/po/" in rel or rel.endswith("PurchaseOrderManagement.jsx")
    for i, b in enumerate(sumber.splitlines(), 1):
        if b.lstrip().startswith(("//", "*", "/*")):
            continue
        if ("/resolve-sourcing" in b and not harga) or (LAHIR.search(b) and not form):
            out.append((4, "", i))
        if layar and HARGA.search(b):
            out.append((5, "", i))
    return out


def periksa(temuan: List[Tuple[str, Tuple[int, str, int]]]) -> Tuple[List[str], Set[str]]:
    salah, pakai = [], set()
    for rel, (aturan, fungsi, baris) in temuan:
        kunci = f"{rel}:{fungsi}:{aturan}"
        if kunci in PENGECUALIAN:
            pakai.add(kunci)
        else:
            salah.append(f"{rel}:{baris} {f'`{fungsi}` ' if fungsi else ''}{PESAN[aturan]}")
    return salah, pakai


def main() -> int:
    g = Guard("INV-PO-BELI-01", "satu penyusun PO, satu pencari harga beli, harga jual bukan harga beli")
    temuan: List[Tuple[str, Tuple[int, str, int]]] = []
    for d in ("routers", "services"):
        for p in sorted((ROOT / "backend" / d).rglob("*.py")):
            if "__pycache__" in p.parts:
                continue
            g.bump()
            rel = p.relative_to(ROOT / "backend").as_posix()
            temuan += [(rel, t) for t in pindai_py(p.read_text(encoding="utf-8"), rel)]
    for p in sorted((ROOT / "frontend" / "src").rglob("*.js*")):
        if "__tests__" in p.parts or p.suffix not in (".js", ".jsx"):
            continue
        g.bump()
        rel = p.relative_to(ROOT / "frontend" / "src").as_posix()
        temuan += [(rel, t) for t in pindai_js(p.read_text(encoding="utf-8"), rel)]
    salah, pakai = periksa(temuan)
    for s in salah:
        g.add(s)
    for k in sorted(set(PENGECUALIAN) - pakai):
        g.add(f"pengecualian {k} tidak terpakai lagi. Hapus.")
    return g.finish()


def self_test() -> int:
    po = "async def f(x):\n    await db.purchase_orders.insert_one(x)\n"
    kasus = [
        ("PO disisipkan tanpa penyusun", pindai_py, po, "services/x.py", True),
        ("PO disisipkan lewat nama koleksi", pindai_py, "async def f(x):\n    await db['purchase_orders'].insert_one(x)\n", "services/x.py", True),
        ("PO dari penyusunnya", pindai_py, "async def f(x):\n    po = await po_susun.rakit(x)\n    await db.purchase_orders.insert_one(po)\n", "services/x.py", False),
        ("koleksi lain", pindai_py, "async def f(x):\n    await db.rfqs.insert_one(x)\n", "services/x.py", False),
        ("harga jual dibaca", pindai_py, "def f(prod):\n    return prod.get('price')\n", "services/rfq_service.py", True),
        ("harga jual lewat kumpulan", pindai_py, "def f(products, i):\n    return (products.get(i) or {}).get('price')\n", "services/rfq_service.py", True),
        ("harga jual lewat kurung", pindai_py, "def f(prod):\n    return prod['price']\n", "routers/purchase_orders.py", True),
        ("harga baris PO", pindai_py, "def f(it):\n    return it.get('price')\n", "services/rfq_service.py", False),
        ("harga jual di kode penjualan", pindai_py, "def f(prod):\n    return prod.get('price')\n", "services/pricelist_service.py", False),
        ("daftar harga dicari sendiri", pindai_py, "async def f(s, p):\n    return await resolve_price(s, p)\n", "services/x.py", True),
        ("kontrak beli dicari sendiri", pindai_py, "async def f(s):\n    return await cs.resolve_active(partner_id=s, contract_type='purchase')\n", "services/x.py", True),
        ("kontrak makloon", pindai_py, "async def f(s):\n    return await cs.resolve_active(partner_id=s, process_type='celup')\n", "services/x.py", False),
        ("PO dilahirkan layar lain", pindai_js, "await axios.post(`${API}/purchase-orders`, isi);", "features/x.jsx", True),
        ("PO dilahirkan form Buat PO", pindai_js, "await axios.post(`${API}/purchase-orders`, isi);", "features/admin/po/BuatPOModal.jsx", False),
        ("tindakan pada PO", pindai_js, "await axios.post(`${API}/purchase-orders/${id}/approve`);", "features/x.jsx", False),
        ("harga dicari layar lain", pindai_js, "axios.get(`${API}/purchase-orders/resolve-sourcing`)", "features/x.jsx", True),
        ("harga pokok mengisi perkiraan", pindai_js, "est_price: Number(p.harga_pokok) || Number(p.price) || 0,", "features/purchasing/X.jsx", True),
        ("perkiraan kosong", pindai_js, 'est_price: "",', "features/purchasing/X.jsx", False),
    ]
    gagal = 0
    for nama, alat, isi, rel, merah in kasus:
        cocok = bool(alat(isi, rel)) == merah
        gagal += not cocok
        print(f"  {'ok  ' if cocok else 'GAGAL'} {'merah' if merah else 'hijau'}: {nama}")
    print(f"{'GAGAL ' + str(gagal) if gagal else 'LULUS'}: {len(kasus)} kasus")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv[1:] else main())
