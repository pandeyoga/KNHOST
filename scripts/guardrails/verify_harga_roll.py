#!/usr/bin/env python3
"""INV-HPP-ROLL-02 (GUDANG-1) — panjang roll tidak berubah memakai harga yang dibaca lebih dulu.

Harga pokok roll bisa diisi Keuangan di sela orang lain membaca roll dan menulis panjangnya. Karena itu setiap fungsi yang mengubah
`length_remaining` roll, atau melahirkan potongan dari roll yang sudah ada (`insert_child_roll`, `lahirkan_potongan`), wajib memakai
`services/harga_roll.py` (`syarat` di saringan tulisannya, `dengan_harga_terbaru` untuk mengulang), atau tertulis di `ALASAN` beserta
sebabnya. Alasan yang basi juga merah. Uji: `tests_mem/test_GUDANG1_harga_bersamaan.py`, `scripts/uji_mati/harga_pokok.py`.

    python scripts/guardrails/verify_harga_roll.py [--self-test]
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Dict, List

BE = Path(__file__).resolve().parents[2] / "backend"
KUNCI = ("dokumennya memegang kunci saga (`persediaan_berjalan.KOLEKSI`), dan pengisi harga menunggu kunci itu; harganya dibaca sesudah kuncinya "
         "terpasang")
MITRA = "roll di mitra (`subcon`) tidak diisi harganya di Harga Pokok Stok, jadi harganya tidak berubah di sela"
#: berkas.fungsi → mengapa tidak perlu syarat harga.
ALASAN: Dict[str, str] = {
    "services/bs_penghapusan.py._hapus_satu": "saringan tulisannya memuat harga yang dipotret pengajuannya",
    "services/bs_regrade.py._konsumsi": "saringan tulisannya hanya menerima roll yang nilainya sudah diturunkan habis",
    "services/makloon_kiriman_service.py._konsumsi": MITRA,
    "services/stock_bucket_service.py.consume_subcon_by_ref": MITRA,
    "services/production_service.py.reverse_operation": KUNCI,
    "services/purchase_return_service.py._urungkan": KUNCI,
    "services/repair_order_service.py._ganti_barang": KUNCI,
    "services/repair_order_service.py._terapkan_hasil": KUNCI,
    "services/return_cutloss_split_service.py._potongan": KUNCI,
    "services/roll_service.py.buang_roll": "roll retur yang dibuang: rencananya sudah dipotret (`_claim_dispose`), atau harganya dinolkan di tulisan yang sama (`_buang`)",
    "services/return_qc2_nasib.py._adjust": KUNCI,
    "services/roll_service.py.lanjutkan_belah": "potongannya lahir dari harga yang dititipkan tulisan pertamanya (`tanda_belah`)",
    "services/roll_service.py.lahirkan_potongan": "potongannya lahir dari harga yang dititipkan tulisan pertamanya (`tanda_belah`)",
}

TULIS_ISI = {"$set", "$inc"}
HITUNG = {"$round", "$add", "$subtract"}   # tahap pipeline yang dititipkan lewat variabel
LAHIR = {"insert_child_roll", "lahirkan_potongan"}


def _ada_panjang(d: ast.AST) -> bool:
    return any(isinstance(x, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "length_remaining" for k in x.keys) for x in ast.walk(d))


def _mengubah(fn: ast.AST) -> bool:
    for x in ast.walk(fn):
        if isinstance(x, ast.Dict) and any(isinstance(k, ast.Constant) and k.value in TULIS_ISI and _ada_panjang(v) for k, v in zip(x.keys, x.values)):
            return True
        if isinstance(x, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "length_remaining" and isinstance(v, ast.Dict)
                                           and any(isinstance(z, ast.Constant) and z.value in HITUNG for z in v.keys) for k, v in zip(x.keys, x.values)):
            return True
        if isinstance(x, ast.Call):
            nama = x.func.attr if isinstance(x.func, ast.Attribute) else getattr(x.func, "id", "")
            if nama in LAHIR or any(kw.arg == "extra_set" and _ada_panjang(kw.value) for kw in x.keywords):
                return True
    return False


def periksa(berkas: Dict[str, str], alasan: Dict[str, str]) -> List[str]:
    salah, perlu = [], set()
    for nama, isi in sorted(berkas.items()):
        if "length_remaining" not in isi and not any(x in isi for x in LAHIR):
            continue
        for fn in ast.parse(isi).body:
            for f in ([fn] if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) else
                      [m for m in getattr(fn, "body", []) if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))] if isinstance(fn, ast.ClassDef) else []):
                if not _mengubah(f) or "harga_roll." in (ast.get_source_segment(isi, f) or ""):
                    continue
                kunci = f"{nama}.{f.name}"
                perlu.add(kunci)
                if kunci not in alasan:
                    salah.append(f"{nama}:{f.lineno} {f.name}: panjang roll diubah tanpa `harga_roll.syarat`")
    return salah + [f"{k}: tertulis di ALASAN tetapi tidak perlu lagi" for k in alasan if k not in perlu]


def self_test() -> int:
    u = lambda isi: {"services/x.py": isi}  # noqa: E731
    polos = 'async def f(r):\n    await db.inventory_rolls.update_one({"id": 1}, {"$set": {"length_remaining": 2}})\n'
    kasus = [
        ("tulisan polos merah", len(periksa(u(polos), {})) == 1),
        ("dengan syarat hijau", periksa(u(polos.replace('{"id": 1}', '{"id": 1, **harga_roll.syarat(r)}')), {}) == []),
        ("beralasan hijau", periksa(u(polos), {"services/x.py.f": "sebab"}) == []),
        ("alasan basi merah", len(periksa(u("def f():\n    pass\n"), {"services/x.py.f": "sebab"})) == 1),
        ("transition merah", len(periksa(u('async def f():\n    await rs.transition(1, "consumed", extra_set={"length_remaining": 0})\n'), {})) == 1),
        ("potongan merah", len(periksa(u("async def f(c, r):\n    await insert_child_roll(c, r)\n"), {})) == 1),
        ("menyaring saja bukan mengubah", periksa(u('async def f():\n    await db.inventory_rolls.find({"length_remaining": {"$gt": 0}})\n'), {}) == []),
        ("pipeline merah", len(periksa(u('async def f():\n    tahap = [{"$set": {"length_remaining": {"$add": [1, 2]}}}]\n    await tulis(tahap)\n'), {})) == 1),
        ("metode kelas diperiksa", len(periksa(u("class A:\n    async def f(self):\n        await x({}, {'$set': {'length_remaining': 1}})\n"), {})) == 1),
    ]
    gagal = [n for n, ok in kasus if not ok]
    print(f"self-test harga roll: {len(kasus) - len(gagal)}/{len(kasus)} lulus" + (f"; gagal: {', '.join(gagal)}" if gagal else ""))
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    berkas = {str(p.relative_to(BE)): p.read_text(encoding="utf-8") for d in ("services", "routers") for p in (BE / d).glob("*.py")}
    salah = periksa(berkas, ALASAN)
    for s in salah:
        print("  ✗", s)
    print(f"{'MERAH' if salah else 'HIJAU'} · INV-HPP-ROLL-02 · {len(ALASAN)} fungsi beralasan")
    return 1 if salah else 0


if __name__ == "__main__":
    sys.exit(main())
