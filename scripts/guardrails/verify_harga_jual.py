#!/usr/bin/env python3
"""INV-HARGA-JUAL-01 dan -02 (PP-08, PP-09) — harga yang disimpan adalah harga yang dipakai, dan mengganti harga tidak menyentuh pesanan.

KENAPA. Harga umum dulu bisa diganti dari enam layar padahal harga PT yang menang, dua lapisan harga menulis sendiri aturan "yang mana
berlaku", harga khusus hanya dipakai di sebagian pintu pesanan, dan Koreksi Harga menimpa harga yang sudah disepakati di pesanan.

APA YANG DIPERIKSA (statik, `ast`):
  [1] `products.price` hanya ditulis di `PENULIS_UMUM`; selain pintunya, tiap penulis punya alasan;
  [2] `entity_prices` dan `customer_prices` hanya ditulis pintunya (`PENULIS_DAFTAR`), dan masa berlakunya hanya ditutup atau dibuka `harga_masa`;
  [3] urutan "harga mana yang menang" hanya di `harga_masa.peringkat`: tidak ada `max`/`sort` lain menurut `valid_from` di berkas harga;
  [4] yang menulis harga ke pesanan memakai urutan penuh (`WAJIB`: `customer_price_service.untuk_pesanan`);
  [5] layanan pengganti harga tidak menulis `sales_orders` (harga pesanan berubah lewat Ubah pesanan), dan layar tidak memanggil pintu lamanya;
  [6] harga khusus dibaca bersama JUMLAH yang dipesan (`quantity` atau `quantity_map`), karena bisa punya jumlah minimum; yang tidak, punya alasan di
      `TANPA_JUMLAH`.

Pakai:  python3 scripts/guardrails/verify_harga_jual.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import re
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, X  # noqa: E402

LAYAR = Path(BACKEND).parent / "frontend" / "src"
MASA = "services/harga_masa.py"
#: (berkas, fungsi) → kenapa boleh menulis harga umum di luar pintunya. "" = pintunya.
PENULIS_UMUM = {
    ("services/pricelist_service.py", "_tulis_harga_umum"): "",
    ("services/special_order_phase2.py", "_sync_item_skus"): "SKU khusus satu pelanggan: harganya harga yang dikunci di pesanan khususnya",
    ("services/special_order_phase2.py", "_sync_od_sku"): "SKU khusus satu pelanggan: harganya harga yang dikunci di pesanan khususnya",
}
#: koleksi → {berkas: alasan}
PENULIS_DAFTAR = {
    "entity_prices": {"services/pricelist_service.py": "", MASA: "", "services/master_cleanup_service.py": "salinan ke SKU pengganti"},
    "customer_prices": {"services/customer_price_service.py": "", MASA: "", "services/master_cleanup_service.py": "salinan ke SKU pengganti"},
}
BERKAS_HARGA = ("services/pricelist_service.py", "services/customer_price_service.py", "services/price_approval_service.py", "services/price_guard_service.py")
WAJIB: Dict[Tuple[str, str], Set[str]] = {
    ("routers/sales_orders.py", "create_order"): {"untuk_pesanan"},
    ("services/so_override_service.py", "_new_item"): {"untuk_pesanan"},
    ("services/od_pricing_service.py", "parent_price"): {"untuk_pesanan"},
    ("services/sample_sale_service.py", "sample_price_for"): {"untuk_pesanan"},
    ("services/pricelist_service.py", "_tetapkan"): {"tutup_yang_lama", "alasan_di_bawah_modal", "_lepas_tanda_harga"},
    ("services/bs_penjualan.py", "harga_bs"): {"harga_baris"},
    ("routers/customer_prices.py", "customer_price_quote"): {"harga_baris"},
    ("services/versi_warna.py", "_pasang_harga"): {"resolve_many"},
    ("services/pricelist_service.py", "tetapkan_semua"): {"_periksa_dilihat"},
    ("services/pricelist_service.py", "_tetapkan_impor"): {"penanda"},
    ("services/customer_price_service.py", "_berlakukan"): {"tutup_yang_lama", "gantikan_aturan"},
    ("services/customer_price_service.py", "deactivate_price"): {"_pulihkan_sebelumnya", "akhiri_dari_harga_pelanggan"},
}
#: (berkas, fungsi) → kenapa boleh membaca harga khusus tanpa jumlahnya.
TANPA_JUMLAH = {
    ("services/ekatalog_barang.py", "susun"): "harga normal yang ditulis, harga khususnya beserta syarat jumlahnya",
    ("services/customer_price_service.py", "grid"): "daftar harga: jumlah minimumnya ditulis di sebelah harganya",
    ("services/customer_price_service.py", "deactivate_price"): "kabar harga yang dipakai sesudah satu harga dimatikan",
    ("services/pos_recommendation_service.py", "_harga"): "kartu sorotan: `min_quantity` ikut dikirim, layarnya (`pickPrice`) yang memutus",
    ("routers/customer_prices.py", "customer_price_quote"): "katalog tanpa jumlah: `min_quantity` ikut dikirim, layarnya (`pickPrice`) yang memutus",
}
TULIS = {"insert_one", "insert_many", "update_one", "update_many", "replace_one", "find_one_and_update", "bulk_write"}
PINTU_LAMA = re.compile(r"config/impact-|/impact-(?:apply|preview)|impactApply")


def _nama(c: ast.Call) -> str:
    f = c.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _koleksi(c: ast.Call) -> str:
    v = c.func.value if isinstance(c.func, ast.Attribute) else None
    if isinstance(v, ast.Attribute):
        return v.attr
    if isinstance(v, ast.Subscript) and isinstance(v.slice, ast.Constant):
        return str(v.slice.value)
    return ""


def _fungsi(tree: ast.AST) -> Iterator[Tuple[str, ast.AST]]:
    for atas in ast.iter_child_nodes(tree):
        yield (atas.name if isinstance(atas, (ast.FunctionDef, ast.AsyncFunctionDef)) else "<modul>"), atas


def _kunci(d: ast.AST, k: str) -> bool:
    return isinstance(d, ast.Dict) and any(isinstance(x, ast.Constant) and x.value == k for x in d.keys)


def _tulis_harga(simpul: ast.AST, c: ast.Call) -> bool:
    """Tulisan `c` memuat kunci `price` di `$set`: langsung, lewat `**nama`, atau lewat nama yang di fungsi ini diisi kunci itu."""
    isi: List[ast.AST] = [*c.args[1:], *(k.value for k in c.keywords)]
    for a in list(isi):
        isi += [v for d in ast.walk(a) if isinstance(d, ast.Dict) for k, v in zip(d.keys, d.values) if isinstance(k, ast.Constant) and k.value in ("$set", "$setOnInsert")]
    isi += [v for d in list(isi) if isinstance(d, ast.Dict) for k, v in zip(d.keys, d.values) if k is None]
    if any(_kunci(d, "price") for d in isi):
        return True
    nama = {d.id for d in isi if isinstance(d, ast.Name)}
    for x in ast.walk(simpul):
        if isinstance(x, (ast.Assign, ast.AnnAssign)):
            for t in x.targets if isinstance(x, ast.Assign) else [x.target]:
                if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id in nama and getattr(t.slice, "value", "") == "price":
                    return True
                if isinstance(t, ast.Name) and t.id in nama and _kunci(x.value, "price"):
                    return True
    return False


def periksa(sumber: Dict[str, str], layar: Dict[str, str]) -> Tuple[List[str], int]:
    out: List[str] = []
    n, per, terlihat, tanpa = 0, {}, set(), set()
    for berkas, isi in sorted(sumber.items()):
        if "price" not in isi and "harga" not in isi:
            continue
        for fn, simpul in _fungsi(ast.parse(isi)):
            for c in (x for x in ast.walk(simpul) if isinstance(x, ast.Call)):
                nama, kol, di = _nama(c), _koleksi(c), f"{berkas}:{c.lineno} `{fn}`"
                per.setdefault((berkas, fn), set()).add(nama)
                if nama in TULIS:
                    n += 1
                    if kol == "products" and nama not in ("insert_one", "insert_many"):
                        harga = _tulis_harga(simpul, c)
                        if harga and (berkas, fn) in PENULIS_UMUM:
                            terlihat.add((berkas, fn))
                        elif harga:
                            out.append(f"[1] {di} — harga umum ditulis di luar `pricelist_service.tetapkan_semua`")
                    if kol in PENULIS_DAFTAR and berkas not in PENULIS_DAFTAR[kol]:
                        out.append(f"[2] {di} — `{kol}` ditulis di luar pintunya")
                    if kol == "sales_orders" and berkas in BERKAS_HARGA:
                        out.append(f"[5] {di} — mengganti harga menulis pesanan; pesanan berubah lewat Ubah pesanan")
                if nama in ("resolve_many", "resolve_one") and any(k.arg == "include_special" and getattr(k.value, "value", True) is not False for k in c.keywords) \
                        and not any(k.arg in ("quantity", "quantity_map") for k in c.keywords):
                    if (berkas, fn) in TANPA_JUMLAH:
                        tanpa.add((berkas, fn))
                    else:
                        out.append(f"[6] {di} — harga khusus dibaca tanpa jumlah yang dipesan; pakai `customer_price_service.harga_baris` atau `untuk_pesanan`")
                if berkas in BERKAS_HARGA and nama in ("max", "sorted", "sort") and any(
                        isinstance(k.value, ast.Lambda) and "valid_from" in ast.dump(k.value) for k in c.keywords if k.arg == "key"):
                    out.append(f"[3] {di} — urutan harga ditulis sendiri; pakai `harga_masa.pilih`")
            if berkas in BERKAS_HARGA and any(isinstance(d, ast.Dict) and {"valid_until", "ditutup_oleh"} <= {getattr(k, "value", "") for k in d.keys} for d in ast.walk(simpul)):
                out.append(f"[2] {berkas} `{fn}` — masa berlaku harga lama ditutup di luar `harga_masa`")
    for tempat, wajib in WAJIB.items():
        kurang = wajib - per.get(tempat, set())
        if tempat not in per:
            out.append(f"[4] {tempat[0]} `{tempat[1]}` tidak ditemukan — sesuaikan `WAJIB`")
        elif kurang:
            out.append(f"[4] {tempat[0]} `{tempat[1]}` tidak lagi memanggil {', '.join(sorted(kurang))}")
    for t in sorted(set(PENULIS_UMUM) - terlihat):
        out.append(f"[1] {t[0]} `{t[1]}` tidak lagi menulis harga umum — sesuaikan `PENULIS_UMUM`")
    for t in sorted(set(TANPA_JUMLAH) - tanpa - {("routers/customer_prices.py", "customer_price_quote")}):
        out.append(f"[6] {t[0]} `{t[1]}` tidak lagi membaca harga khusus tanpa jumlah — sesuaikan `TANPA_JUMLAH`")
    for berkas, isi in sorted(layar.items()):
        n += 1
        if PINTU_LAMA.search(isi):
            out.append(f"[5] {berkas} — layar masih memanggil pintu Koreksi Harga lama")
    return out, n


def _sumber() -> Tuple[Dict[str, str], Dict[str, str]]:
    akar = Path(BACKEND)
    py = {str(p.relative_to(akar)): p.read_text(encoding="utf-8") for d in ("services", "routers") for p in sorted((akar / d).rglob("*.py"))}
    js = {str(p.relative_to(LAYAR)): p.read_text(encoding="utf-8") for p in sorted(LAYAR.rglob("*.js*")) if "__tests__" not in p.parts} if LAYAR.exists() else {}
    return py, js


UJI: List[Tuple[str, str, Optional[str], str]] = [
    ("[1]", "routers/products.py", None, "async def x(i):\n    await db.products.update_one({'id': i}, {'$set': {'price': 5}})\n"),
    ("[1]", "services/impor_master.py", None, "async def x(i, u):\n    u['price'] = 5\n    await db.products.update_many({'id': i}, {'$set': u})\n"),
    ("[2]", "routers/pricelist.py", None, "async def x(d):\n    await db.entity_prices.insert_one(d)\n"),
    ("[2]", "services/customer_price_service.py", None, "async def x(d):\n    u = {'valid_until': 'a', 'ditutup_oleh': 'b'}\n"),
    ("[3]", "services/pricelist_service.py", None, "def x(r):\n    return max(r, key=lambda a: a['valid_from'])\n"),
    ("[4]", "services/so_override_service.py", "customer_price_service.untuk_pesanan(", "customer_price_service.resolve_many("),
    ("[4]", "routers/sales_orders.py", "customer_price_service.untuk_pesanan(", "customer_price_service.resolve_many("),
    ("[4]", "services/pricelist_service.py", "    await harga_masa.tutup_yang_lama(\"entity_prices\", ada, doc)", "    pass"),
    ("[4]", "services/bs_penjualan.py", "await customer_price_service.harga_baris(", "await customer_price_service.resolve_many("),
    ("[6]", "routers/bs.py", None, "async def x(e, c, i):\n    return await customer_price_service.resolve_many(e, c, i, {}, include_special=True)\n"),
    ("[5]", "services/pricelist_service.py", None, "async def x(d):\n    await db.sales_orders.update_one({'id': 1}, {'$set': {'items': d}})\n"),
]


def self_test() -> int:
    py, js = _sumber()
    dasar, _ = periksa(py, js)
    gagal = [f"kode asli harus hijau: {dasar[:5]}"] if dasar else []
    for tanda, berkas, lama, baru in UJI:
        isi = py[berkas]
        if lama is not None and lama not in isi:
            gagal.append(f"{tanda} {berkas}: teks uji tidak ada lagi: {lama[:60]!r}")
            continue
        jadi = isi + "\n\n" + baru if lama is None else isi.replace(lama, baru)
        if not any(t.startswith(tanda) for t in periksa({**py, berkas: jadi}, js)[0]):
            gagal.append(f"{tanda} {berkas}: pelanggaran buatan lolos")
    if not any(t.startswith("[5]") for t in periksa(py, {**js, "x.jsx": "axios.post(`${API}/config/impact-apply`)"})[0]):
        gagal.append("[5] layar: pelanggaran buatan lolos")
    for g in gagal:
        print(f"{R}❌ {g}{X}")
    if not gagal:
        print(f"{G}✅ self-test: {len(UJI) + 1} pelanggaran buatan ditangkap{X}")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-HARGA-JUAL-01", "Harga yang disimpan adalah harga yang dipakai, dan pesanan tidak ikut ditimpa")
    temuan, n = periksa(*_sumber())
    g.bump(n)
    for t in temuan:
        g.add(t)
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
