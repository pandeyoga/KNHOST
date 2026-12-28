#!/usr/bin/env python3
"""INV-PO-BELI-01 (PP-07) — PO dirakit satu penyusun, harga belinya dicari satu pencari, dan harga jual tidak pernah menjadi harga beli.

Dulu tiap pintu merakit PO-nya sendiri: barang yang sama lewat form, permintaan, penawaran, kontrak, dan Tanya KN bisa berharga jual, bersatuan
roll, atau bertermin lain. MERAH bila, di `backend/routers` dan `backend/services` (kecuali `PENGECUALIAN` yang beralasan):

  [1] fungsi menyisipkan ke `purchase_orders` tanpa memanggil `po_susun.rakit` di fungsi yang sama;
  [2] kode pembelian (`BELI`) membaca `price` dari barang (`prod.get("price")`, `products[x]["price"]`) — itu harga JUAL;
  [3] harga pemasok dicari di luar `harga_beli.cari`: memanggil `supplier_service.resolve_price`, `hpp_perkiraan.baris_po_terakhir`, atau
      `resolve_active(contract_type="purchase")` langsung;
  [6] harga hasil pencari (`cari`, `harga_terakhir`, `_harga_pemasok`) diambil tanpa diskon dan dasar PPN-nya: fungsinya harus memakai
      `harga_beli.paket`, `bersih`, atau `taksiran`, atau membaca ketiganya;
  [7] harga dicatat di daftar harga pemasok (`supplier_price_lists`) tanpa `price_includes_ppn`;
 [10] nilai pembelian dihitung (`compute_order_pricing(cfg_section="purchasing")`) tanpa dasar PPN harganya (`ppn_mode_override`);
 [11] angka uang ditulis di dalam kalimat jejak harga (`explain`, `sourcing_explain`): pakai `harga_beli.langkah(teks, harga, per)`, yang angkanya
      isian sendiri;
 [12] dasar PPN dokumen pembelian dibaca mentah (`po.get("price_includes_ppn")`): pakai `harga_beli.dasar_ppn(po)`, yang tahu PO tanpa PPN dan PO lama;
 [13] retur beli disisipkan ke `purchase_returns` tanpa nilainya dari `nilai_retur_beli.hargai` (tagihannya, PO, lalu sumber lain; yang belum
      diketahui = kosong dan bertanda, bukan 0);
 [15] sumber harga retur (`harga_retur`) dipanggil di luar `nilai_retur_beli`: retur yang sama jadi bisa bernilai dua macam;
 [14] pintu di `WAJIB` tidak lagi memanggil pagarnya: persetujuan, pembukuan, dan jurnal retur beli memeriksa `wajib_berharga`; revisi PO menjadi
      tanpa PPN memakai penyama harga yang sama dengan PO baru (`samakan_ppn`);
  [8] kode pembelian mengganti jumlah kosong atau 0 dengan angka lain (`float(x.get("quantity") or 0) or sisa`): kosong = ditolak;
dan di `frontend/src` (kecuali uji):
  [4] alamat harga (`/resolve-sourcing`) dipanggil di luar `hargaBeli.js`, atau PO dilahirkan (`post` ke `/purchase-orders` atau `/realize-many`)
      di luar form Buat PO (`BuatPOModal.jsx`);
  [5] layar pembelian mengisi harga beli dari `harga_pokok` atau harga jual barangnya;
  [9] layar memakai `cariHarga` tanpa `pasangHarga`/`hargaBersih` (diskonnya tertinggal), tanpa `termasukPpn`, atau menempelkan diskon sumber
      lain (`h.discount_percent || cur.discount_percent`).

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
    "supplier_item_service", "purchase_return_service", "nilai_retur_beli", "qc_service")} | {f"routers/{n}.py" for n in ("purchase_orders", "purchase_orders_extra", "purchase_requisitions", "rfq", "suppliers", "supplier_items")}
BARANG = {"p", "prod", "product", "produk", "barang", "bahan"}
JEJAK = {PENCARI, PENYUSUN, "services/po_amendment_service.py", "services/rfq_service.py", "services/special_order_beli.py"}   # yang menulis jejak harga baris PO
DOK_BELI = {"po", "blanket", "induk", "kontrak", "parent"}
KUMPULAN = {"prods", "products", "produk", "by_id", "prod_map", "pmap"}
PENGECUALIAN: Dict[str, str] = {
    "services/blanket_po_service.py:create_blanket:1": "kontrak berjumlah = perjanjian, bukan pesanan; pemasok dan harganya lewat pintu yang sama",
    "services/pr_sourcing_service.py:_simpan_dari_pr:1": "menyimpan PO yang sudah dirakit `_lahirkan_po` bersama catatan di permintaannya",
    "services/harga_beli.py:sama_harga_jual:2": "satu-satunya pembaca harga jual: mengenali harga jual yang terlanjur tertulis di permintaan lama",
}
#: Pagar yang wajib dipanggil fungsi ini; fungsinya hilang atau pagarnya lepas = MERAH.
WAJIB: Dict[Tuple[str, str], str] = {
    ("services/purchase_return_service.py", "approve_and_adjust_stock"): "wajib_berharga",
    ("services/purchase_return_service.py", "_finalize_supplier_return_financials"): "wajib_berharga",
    ("services/gl_service.py", "post_purchase_return"): "wajib_berharga",
    ("services/po_amendment_service.py", "_terapkan"): "_lepas_ppn",
    ("services/po_amendment_service.py", "_lepas_ppn"): "samakan_ppn",
}
PESAN = {13: "menyimpan retur beli tanpa `nilai_retur_beli.hargai`. Harga yang belum diketahui = kosong dan bertanda, bukan 0.",
         15: "mengambil harga retur sendiri. Pakai `nilai_retur_beli.sumber_harga` atau `harga_satuan`.",
         14: "tidak lagi memanggil pagarnya (lihat `WAJIB`).",
         1: "menyisipkan PO tanpa penyusunnya. Pakai `po_susun.susun` lalu `po_susun.rakit`.",
         2: "membaca harga jual barang di kode pembelian. Pakai `harga_beli.cari`; belum diketahui = kosong.",
         3: "mencari harga pemasok sendiri. Pakai `harga_beli.cari`.",
         4: "melahirkan PO atau mencari harganya di luar form Buat PO. Pakai `BuatPOModal` dan `cariHarga`.",
         5: "mengisi harga beli dari harga pokok atau harga jual. Kosongkan; server yang mencarinya.",
         6: "mengambil harga tanpa diskon dan dasar PPN-nya. Pakai `harga_beli.paket`, `bersih`, atau `taksiran`.",
         7: "mencatat harga pemasok tanpa `price_includes_ppn`.",
         8: "mengganti jumlah kosong dengan angka lain. Kosong atau 0 ditolak dengan pesan; `None` = tidak dikirim.",
         11: "menulis angka di dalam kalimat jejak harga. Pakai `harga_beli.langkah(teks, harga, per)`.",
         12: "membaca `price_includes_ppn` mentah. Pakai `harga_beli.dasar_ppn(dokumen)`.",
         10: "menghitung nilai pembelian tanpa dasar PPN harganya. Kirim `ppn_mode_override=ppn_mode_of(dasar_ppn(po))`.",
         9: "memakai harga tanpa diskon atau dasar PPN-nya. Pakai `pasangHarga` atau `hargaBersih`, dan kirim `termasukPpn`."}
SUMBER_HARGA = {"cari", "harga_terakhir", "_harga_pemasok"}
PEMBUKA_PAKET = {"paket", "bersih", "taksiran"}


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


def _hasil_pencari(f: ast.AST) -> Set[str]:
    """Nama variabel yang berisi hasil pencari harga di fungsi ini."""
    out: Set[str] = set()
    for n in ast.walk(f):
        isi, tujuan = (n.value, n.targets) if isinstance(n, ast.Assign) else (n.value, [n.target]) if isinstance(n, ast.NamedExpr) else (None, [])
        if isi is not None and any(isinstance(x, ast.Call) and _nama(x.func) in SUMBER_HARGA for x in ast.walk(isi)):
            out |= {t.id for t in tujuan if isinstance(t, ast.Name)}
    return out


def _kunci(n: ast.AST) -> Tuple[str, str]:
    """(variabel, kunci) dari `x["k"]` atau `x.get("k")`."""
    if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load):
        return _nama(n.value), _teks(n.slice)
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args:
        return _nama(n.func.value), _teks(n.args[0])
    return "", ""


def _tanpa_paket(f: ast.AST) -> int:
    """Baris pertama yang mengambil harga hasil pencari sendirian; 0 = tidak ada. Membandingkan (`src["price"] > 0`) bukan mengambil."""
    nama = _hasil_pencari(f)
    if not nama or any(isinstance(n, ast.Call) and _nama(n.func) in PEMBUKA_PAKET for n in ast.walk(f)):
        return 0
    banding = {id(x) for n in ast.walk(f) if isinstance(n, ast.Compare) for x in ast.walk(n)}
    baca = {k for v, k in map(_kunci, ast.walk(f)) if v in nama}
    ambil = [n.lineno for n in ast.walk(f) if id(n) not in banding and _kunci(n)[0] in nama and _kunci(n)[1] in ("price", "harga")]
    lengkap = {"discount_percent", "price_includes_ppn"} <= baca or {"diskon", "termasuk_ppn"} <= baca
    return ambil[0] if ambil and not lengkap else 0


def _jumlah_diganti(n: ast.AST) -> bool:
    """`float(x.get("quantity") or 0) or lainnya`."""
    if not (isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or) and isinstance(n.values[0], ast.Call) and _nama(n.values[0].func) in ("float", "parse_decimal")):
        return False
    ganti = n.values[1]
    return any(_kunci(x)[1] == "quantity" for x in ast.walk(n.values[0])) and not isinstance(ganti, ast.Constant) and any(
        _kunci(x)[1] in ("quantity", "sisa", "remaining_qty") for x in ast.walk(ganti))


def _uang_di_kalimat(n: ast.Call) -> bool:
    """`explain.append(f"… {rupiah(x)}")` atau `langkah(f"… {rupiah(x)} …")`."""
    jejak = isinstance(n.func, ast.Attribute) and n.func.attr == "append" and re.search(r"explain|jejak_harga", _nama(n.func.value) or "")
    if not (jejak or _nama(n.func) == "langkah") or not n.args:
        return False
    langsung = [n.args[0]] if not isinstance(n.args[0], ast.Call) else []
    return any(isinstance(x, ast.JoinedStr) or (isinstance(x, ast.Constant) and isinstance(x.value, str)) for x in langsung if jejak) or any(
        isinstance(x, ast.Call) and _nama(x.func) == "rupiah" for x in ast.walk(n.args[0]))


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
            if isinstance(a, ast.Attribute) and a.attr in ("insert_one", "insert_many") and _nama(a.value) == "purchase_returns" and not any(_nama(p.func) == "hargai" for p in panggil):
                out.append((13, f.name, n.lineno))
            if _nama(a) == "harga_retur" and rel != "services/nilai_retur_beli.py":
                out.append((15, f.name, n.lineno))
            if rel in BELI and isinstance(a, ast.Attribute) and a.attr == "get" and n.args and _teks(n.args[0]) == "price" and _barang(a.value):
                out.append((2, f.name, n.lineno))
            if rel in JEJAK and _uang_di_kalimat(n):
                out.append((11, f.name, n.lineno))
            if rel != PENCARI and isinstance(a, ast.Attribute) and a.attr == "get" and n.args and _teks(n.args[0]) == "price_includes_ppn" and _nama(a.value) in DOK_BELI:
                out.append((12, f.name, n.lineno))
            if rel not in (PENCARI, "services/supplier_service.py", "services/hpp_perkiraan.py") and (
                    _nama(a) in ("resolve_price", "baris_po_terakhir")
                    or (_nama(a) == "resolve_active" and any(k.arg == "contract_type" and _teks(k.value) == "purchase" for k in n.keywords))):
                out.append((3, f.name, n.lineno))
        if rel != PENCARI and (baris := _tanpa_paket(f)):
            out.append((6, f.name, baris))
        teks = {_teks(n) for n in ast.walk(f)}
        for n in panggil:
            kunci = {k.arg: k.value for k in n.keywords}
            if _nama(n.func) == "compute_order_pricing" and _teks(kunci.get("cfg_section")) == "purchasing" and "ppn_mode_override" not in kunci:
                out.append((10, f.name, n.lineno))
        for n in panggil:
            if isinstance(n.func, ast.Attribute) and n.func.attr in ("insert_one", "update_one") and _nama(n.func.value) == "supplier_price_lists" \
                    and "price" in teks and "price_includes_ppn" not in teks:
                out.append((7, f.name, n.lineno))
        for n in ast.walk(f):
            if rel in BELI and _jumlah_diganti(n):
                out.append((8, f.name, n.lineno))
            if rel in BELI and isinstance(n, ast.Subscript) and _teks(n.slice) == "price" and isinstance(n.ctx, ast.Load) and _barang(n.value):
                out.append((2, f.name, n.lineno))
    return out


LAHIR = re.compile(r"\.post\(\s*`[^`]*/(?:purchase-orders|purchase-requisitions/realize-many)`")
HARGA = re.compile(r"\b(?:est_price|price|harga|contract_price)\s*:\s*[^,}\n]*\b(?:p|prod|product|barang)\??\.(?:harga_pokok|price)\b|\bharga_pokok\b[^\n]*\best_price\b")


TEMPEL = re.compile(r"\bdiscount_percent\s*:\s*\w+\??\.discount_percent\s*\|\|\s*\w+\.discount_percent")


def pagar_lepas(sumber: str, rel: str) -> List[Tuple[int, str, int]]:
    """[14] fungsi di `WAJIB` yang tidak ada lagi atau tidak memanggil pagarnya."""
    fungsi = {n.name: n for n in ast.walk(ast.parse(sumber)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return [(14, nama, getattr(fungsi.get(nama), "lineno", 0)) for (berkas, nama), pagar in WAJIB.items() if berkas == rel
            and not any(isinstance(n, ast.Call) and _nama(n.func) == pagar for n in ast.walk(fungsi.get(nama) or ast.Module([], [])))]


def pindai_js(sumber: str, rel: str) -> List[Tuple[int, str, int]]:
    out = []
    form, harga = rel.endswith("admin/po/BuatPOModal.jsx"), rel.endswith("admin/po/hargaBeli.js")
    pakai = [i for i, b in enumerate(sumber.splitlines(), 1) if "cariHarga({" in b.replace("cariHarga = ({", "")]
    if pakai and not harga and (not re.search(r"\b(?:pasangHarga|hargaBersih)\(", sumber) or any("termasukPpn" not in b for b in sumber.splitlines() if "cariHarga({" in b)):
        out.append((9, "", pakai[0]))
    layar = "/purchasing/" in rel or "/admin/po/" in rel or rel.endswith("PurchaseOrderManagement.jsx")
    for i, b in enumerate(sumber.splitlines(), 1):
        if b.lstrip().startswith(("//", "*", "/*")):
            continue
        if ("/resolve-sourcing" in b and not harga) or (LAHIR.search(b) and not form):
            out.append((4, "", i))
        if TEMPEL.search(b) and not harga:
            out.append((9, "", i))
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
            isi = p.read_text(encoding="utf-8")
            temuan += [(rel, t) for t in (*pindai_py(isi, rel), *pagar_lepas(isi, rel))]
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
        ("harga dicari lalu diambil sendirian", pindai_py, "async def f(p):\n    src = await harga_beli.cari(product_id=p)\n    return {'price': src['price']}\n", "services/x.py", True),
        ("harga dicari, diskonnya saja yang ikut", pindai_py, "async def f(p):\n    src = await harga_beli.cari(product_id=p)\n    return src['price'], src['discount_percent']\n", "services/x.py", True),
        ("harga dicari lewat paket", pindai_py, "async def f(p):\n    src = await harga_beli.cari(product_id=p)\n    return {**harga_beli.paket(src), 'x': src['price']}\n", "services/x.py", False),
        ("harga hanya dibandingkan", pindai_py, "async def f(p):\n    if (src := await harga_beli.cari(product_id=p))['price'] > 0:\n        return src\n", "services/x.py", False),
        ("daftar harga tanpa dasar PPN", pindai_py, "async def f(h):\n    await db.supplier_price_lists.insert_one({'price': h})\n", "services/x.py", True),
        ("daftar harga dengan dasar PPN", pindai_py, "async def f(h):\n    await db.supplier_price_lists.insert_one({'price': h, 'price_includes_ppn': True})\n", "services/x.py", False),
        ("nilai pembelian tanpa dasar PPN", pindai_py, "async def f(x):\n    return await compute_order_pricing(x, '', 0, cfg_section='purchasing')\n", "routers/vendor_bills.py", True),
        ("nilai pembelian dengan dasar PPN", pindai_py, "async def f(x):\n    return await compute_order_pricing(x, '', 0, cfg_section='purchasing', ppn_mode_override=m)\n", "routers/vendor_bills.py", False),
        ("angka di kalimat jejak", pindai_py, "def f(explain, h):\n    explain.append(f'Harga {rupiah(h)}')\n", "services/harga_beli.py", True),
        ("angka di teks langkah", pindai_py, "def f(explain, h):\n    explain.append(langkah(f'Harga {rupiah(h)}'))\n", "services/harga_beli.py", True),
        ("angka di isian langkah", pindai_py, "def f(explain, h, no):\n    explain.append(langkah(f'Harga dari {no}', h, 'yard'))\n", "services/harga_beli.py", False),
        ("dasar PPN PO dibaca mentah", pindai_py, "def f(po):\n    return po.get('price_includes_ppn')\n", "services/vendor_bill_service.py", True),
        ("dasar PPN PO lewat pintunya", pindai_py, "def f(po):\n    return harga_beli.dasar_ppn(po)\n", "services/vendor_bill_service.py", False),
        ("harga jual di nota retur beli", pindai_py, "def f(prod):\n    return float(prod.get('price', 0))\n", "services/purchase_return_service.py", True),
        ("retur beli tanpa penghitung nilainya", pindai_py, "async def f(x):\n    await db.purchase_returns.insert_one(x)\n", "services/x.py", True),
        ("retur beli lewat penghitung nilainya", pindai_py, "async def f(x):\n    await db.purchase_returns.insert_one(await hargai(x, po))\n", "services/x.py", False),
        ("harga retur diambil sendiri", pindai_py, "async def f(p):\n    return (await svc.harga_retur(p))['price']\n", "routers/purchase_returns.py", True),
        ("harga retur lewat pintunya", pindai_py, "async def f(p):\n    return await harga_satuan(p, po=None)\n", "routers/purchase_returns.py", False),
        ("jurnal retur tanpa pagar harga", pagar_lepas, "async def post_purchase_return(r):\n    return r\n", "services/gl_service.py", True),
        ("jurnal retur berpagar harga", pagar_lepas, "async def post_purchase_return(r):\n    wajib_berharga(r)\n", "services/gl_service.py", False),
        ("jumlah kosong menjadi jumlah penuh", pindai_py, "def f(u, m):\n    return float(u.get('quantity') or 0) or m['quantity']\n", "services/pr_sourcing_service.py", True),
        ("jumlah tidak dikirim dibedakan", pindai_py, "def f(u, m):\n    return m['quantity'] if u.get('quantity') is None else float(u['quantity'])\n", "services/pr_sourcing_service.py", False),
        ("layar mengambil harga tanpa diskonnya", pindai_js, "cariHarga({ barang, termasukPpn: x }).then((h) => set(h.price));", "features/x.jsx", True),
        ("layar mencari harga tanpa dasar PPN", pindai_js, "cariHarga({ barang }).then((h) => pasangHarga(r, h));", "features/x.jsx", True),
        ("layar memasang satu paket", pindai_js, "cariHarga({ barang, termasukPpn: x }).then((h) => pasangHarga(r, h));", "features/x.jsx", False),
        ("diskon sumber lama ditempelkan", pindai_js, "discount_percent: h.discount_percent || cur.discount_percent || 0", "features/x.jsx", True),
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
