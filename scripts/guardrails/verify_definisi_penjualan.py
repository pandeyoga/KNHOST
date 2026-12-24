#!/usr/bin/env python3
"""INV-JUAL-01 — angka penjualan hanya dijumlahkan lewat `services/definisi_penjualan.py` (G5-A).

Sebelum unit ini ada enam cara menghitung "penjualan" (termasuk PPN atau tidak, batal ikut atau tidak, sample ikut atau
tidak), jadi angka di beranda, laporan, dan daftar pesanan tidak pernah bertemu. Sekarang definisinya satu: Pesanan dan
Terkirim. Penjaga ini menolak penjumlahan nilai penjualan yang ditulis di luar modul itu:

  A  `$sum` di pipeline atas isian nilai pesanan/fakta (`$grand_total`, `$total_amount`, `$net_alloc`, `$net`) pada berkas
     yang membaca `sales_orders`, `fact_sales_lines`, atau `fact_shipment_sales`; isian nilai fakta (`$net_alloc`,
     `$net`) yang disebut di mana pun pada berkas itu (misalnya disimpan di konstanta dulu) juga dihitung;
  B  `sum(...)` atau `+=` di Python atas `grand_total`/`net_alloc`/`order_grand_total(...)` pada berkas yang sama.

Perbaikannya: pakai `total_pesanan`, `nilai_per_pelanggan`, `saring_pesanan`, `NILAI_PESANAN`, `saring_fakta_pesanan`,
`NILAI_FAKTA_PESANAN`, atau `NILAI_FAKTA_TERKIRIM`. Penjumlahan yang memang bukan angka penjualan (piutang, dasar KPI,
komisi, jurnal) didaftarkan di `SAH` beserta alasannya; jumlahnya per berkas hanya boleh turun.

Usage: python scripts/guardrails/verify_definisi_penjualan.py [--self-test] [--daftar]
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT  # noqa: E402

BACKEND = ROOT / "backend"
MODUL = "services/definisi_penjualan.py"
SUMBER = ("sales_orders", "fact_sales_lines", "fact_shipment_sales")
ISIAN_MONGO = {"$grand_total", "$total_amount", "$net_alloc", "$net"}
ISIAN_FAKTA = {"$net_alloc", "$net"}
ISIAN_PY = {"grand_total", "net_alloc"}
FUNGSI_PY = {"order_grand_total", "_order_grand_total"}

#: berkas → (jumlah terbanyak, alasan). Hanya boleh turun.
SAH: Dict[str, Tuple[int, str]] = {
    "services/analytics_engine.py": (1, "nilai pesanan PEMBELIAN (berkasnya juga membaca fakta penjualan)"),
    "services/analytics_facts.py": (1, "pencocokan tabel fakta dengan pesanannya, bukan angka tampil"),
    "services/interco_service.py": (2, "utang antar PT yang masih terbuka"),
    "services/sales_force_service.py": (1, "dasar KPI sales: nilai pesanan termasuk PPN, aturan sendiri"),
    "services/tax_center_service.py": (1, "peredaran bruto untuk PPh final, aturan pajak"),
    "routers/reporting.py": (1, "corong pesanan per tahap, termasuk yang batal"),
    "routers/sales_orders_extra.py": (2, "kartu tahap daftar pesanan, termasuk PPN (keputusan K-03)"),
    "routers/sample_orders.py": (1, "nilai sample berbayar, terpisah dari penjualan"),
    "routers/special_orders.py": (1, "nilai pesanan khusus per tahap"),
}


def _membaca_penjualan(pohon: ast.AST) -> bool:
    for n in ast.walk(pohon):
        if isinstance(n, ast.Attribute) and n.attr in SUMBER:
            return True
        if isinstance(n, ast.Constant) and n.value in SUMBER:
            return True
    return False


def _nilai_py(simpul: ast.AST) -> bool:
    for n in ast.walk(simpul):
        if isinstance(n, ast.Constant) and n.value in ISIAN_PY:
            return True
        if isinstance(n, ast.Call):
            f = n.func
            if (f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else "") in FUNGSI_PY:
                return True
    return False


def temuan(isi: str) -> List[Tuple[int, str]]:
    """(baris, sebab) penjumlahan nilai penjualan di satu berkas Python."""
    pohon = ast.parse(isi)
    if not _membaca_penjualan(pohon):
        return []
    out: List[Tuple[int, str]] = []
    for n in ast.walk(pohon):
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "$sum" and any(
                        isinstance(x, ast.Constant) and x.value in ISIAN_MONGO for x in ast.walk(v)):
                    out.append((k.lineno, "$sum atas nilai pesanan"))
        elif isinstance(n, ast.Constant) and n.value in ISIAN_FAKTA:
            out.append((n.lineno, "$sum atas nilai pesanan"))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "sum" and n.args and _nilai_py(n.args[0]):
            out.append((n.lineno, "sum(...) atas nilai pesanan"))
        elif isinstance(n, ast.AugAssign) and isinstance(n.op, ast.Add) and _nilai_py(n.value):
            out.append((n.lineno, "+= atas nilai pesanan"))
    return sorted(set(out))


def pindai() -> Dict[str, List[Tuple[int, str]]]:
    out: Dict[str, List[Tuple[int, str]]] = {}
    for d in ("services", "routers"):
        for p in sorted((BACKEND / d).rglob("*.py")):
            rel = p.relative_to(BACKEND).as_posix()
            if rel == MODUL:
                continue
            t = temuan(p.read_text(encoding="utf-8"))
            if t:
                out[rel] = t
    return out


def nilai(hasil: Dict[str, List[Tuple[int, str]]], sah: Dict[str, Tuple[int, str]]) -> List[str]:
    galat = []
    for rel, t in hasil.items():
        maks = sah.get(rel, (0, ""))[0]
        if len(t) > maks:
            galat.append(f"{rel}: {len(t)} penjumlahan nilai penjualan (boleh {maks})\n" +
                         "\n".join(f"      baris {b}: {s}" for b, s in t))
    return galat


def self_test() -> int:
    kasus = [
        ("$sum grand_total atas sales_orders", 'db.sales_orders.aggregate([{"$group": {"_id": None, "v": {"$sum": "$grand_total"}}}])', 1),
        ("$sum bersarang tanpa PPN", 'db.sales_orders.aggregate([{"$group": {"v": {"$sum": {"$subtract": ["$grand_total", "$ppn_amount"]}}}}])', 1),
        ("$sum fakta pesanan", 'db["fact_sales_lines"].aggregate([{"$group": {"v": {"$sum": "$net_alloc"}}}])', 1),
        ("$sum fakta terkirim", 'db.fact_shipment_sales.aggregate([{"$group": {"v": {"$sum": "$net"}}}])', 1),
        ("isian fakta lewat konstanta", 'V = "$net_alloc"\ndb.fact_sales_lines.aggregate([{"$group": {"v": {"$sum": V}}}])', 1),
        ("sum() Python", 'x = db.sales_orders\ny = sum(float(o.get("grand_total") or 0) for o in rows)', 1),
        ("+= Python", 'x = db.sales_orders\nfor o in rows:\n    t += o["grand_total"]', 1),
        ("+= fungsi nilai pesanan", 'x = db.sales_orders\nfor o in rows:\n    t += gl.order_grand_total(o)', 1),
        ("hitungan pesanan saja", 'db.sales_orders.aggregate([{"$group": {"n": {"$sum": 1}}}])', 0),
        ("qty saja", 'db.fact_sales_lines.aggregate([{"$group": {"q": {"$sum": "$qty_base"}}}])', 0),
        ("dokumen lain", 'db.purchase_orders.aggregate([{"$group": {"v": {"$sum": "$grand_total"}}}])', 0),
        ("lewat modul", 'db.sales_orders.aggregate([{"$group": {"v": {"$sum": penjualan.NILAI_PESANAN}}}])', 0),
        ("komentar tidak dihitung", 'x = db.sales_orders\n# {"$sum": "$grand_total"}', 0),
    ]
    gagal = 0
    for nama, isi, harap in kasus:
        n = len(temuan(isi))
        ok = n == harap
        gagal += not ok
        print(f"  {'OK ' if ok else 'GAGAL'} {nama}: {n} (harap {harap})")
    satu = {"services/a.py": [(1, "x"), (2, "x")]}
    for nama, sah, merah in (("berkas baru merah", {}, True), ("di atas batas merah", {"services/a.py": (1, "")}, True),
                             ("pas batas hijau", {"services/a.py": (2, "")}, False),
                             ("turun hijau", {"services/a.py": (3, "")}, False)):
        ok = bool(nilai(satu, sah)) == merah
        gagal += not ok
        print(f"  {'OK ' if ok else 'GAGAL'} {nama}")
    print(f"INV-JUAL-01 self-test: {'HIJAU' if not gagal else f'{gagal} GAGAL'}")
    return gagal


def main() -> int:
    if "--self-test" in sys.argv:
        return 1 if self_test() else 0
    hasil = pindai()
    if "--daftar" in sys.argv:
        for rel, t in hasil.items():
            print(f"{rel}: {len(t)}  {[b for b, _s in t]}")
        return 0
    galat = nilai(hasil, SAH)
    for rel, (maks, _alasan) in SAH.items():
        if len(hasil.get(rel, [])) < maks:
            print(f"  catatan: {rel} turun {maks} → {len(hasil.get(rel, []))}; turunkan angkanya di SAH")
    if galat:
        print("INV-JUAL-01 MERAH — penjumlahan nilai penjualan di luar services/definisi_penjualan.py:")
        for g in galat:
            print(f"  ✗ {g}")
        print("  Pakai fungsi/ekspresi modul itu. Bila memang bukan angka penjualan, daftarkan di SAH dengan alasannya.")
        return 1
    print(f"INV-JUAL-01 HIJAU — {len(SAH)} berkas terdaftar dengan alasan, tidak ada penjumlahan baru.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
