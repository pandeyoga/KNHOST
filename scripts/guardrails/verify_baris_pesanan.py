#!/usr/bin/env python3
"""INV-BARIS-01 — angka pesanan milik barisnya, dan melepas roll pesanan mengenal kedua bentuk pemesanan (P1-G).

KELAS CACAT YANG DICEGAH:
1. Barang yang sama boleh ada di dua baris pesanan (Pesanan Khusus). Kode yang mencari baris lewat barangnya lalu menulis
   `reserved_qty` atau `backorder_qty` mengenai baris yang salah, atau kedua-duanya: Pending hilang, atau satu kedatangan terhitung dua
   kali. Yang mengambil harga lewat `_order_item_for` menagih kiriman baris kedua dengan harga baris pertama.
2. Pesanan memegang roll dengan dua cara: seluruhnya (`reserved_ref`), atau sebagian panjangnya (`length_reservations`). Fungsi yang
   melepas dan hanya membaca cara pertama meninggalkan panjang yang terkunci selamanya.
3. (P2-C) Retur menghabiskan baris menurut urutannya, jadi roll dari baris kedua dikreditkan dengan harga baris pertama. Harga khusus
   mencari baris pertama yang barangnya sama, jadi permintaan baris kedua mengubah harga baris pertama.

APA YANG DIPERIKSA (statik, `ast`) di `backend/routers/**` dan `backend/services/**`:
* isian `x["reserved_qty"]` / `x["backorder_qty"]` hanya dari `services/baris_pesanan.py` atau fungsi di `PENULIS` (beserta alasannya);
* `_order_item_for` hanya dipakai fungsi di `PEMBACA`; yang lain memakai `gl_service.porsi_kiriman` atau `baris_pesanan.nilai_kiriman`;
* fungsi yang membaca harga per baris (`baris_berlaku`) juga membaca baris asal tiap roll (`baris_roll`), kecuali yang ada di `HARGA`;
* urutan baris tidak dicari dengan `next(… enumerate(…) if product_id == …)`. Pakai `baris_pesanan.cari`;
* fungsi yang melepas roll menurut `reserved_ref.id` juga menyebut `length_reservations`, `pending_cuts`, atau `reservation_id`, kecuali
  yang ada di `ROLL_UTUH`.
Pengecualian yang tidak lagi terpakai = merah.

    python scripts/guardrails/verify_baris_pesanan.py
    python scripts/guardrails/verify_baris_pesanan.py --self-test   # bukti-merah dua arah
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard  # noqa: E402

PINTU = "services/baris_pesanan.py"
ANGKA = {"reserved_qty", "backorder_qty"}
_SALDO = "angka stok, bukan baris pesanan"
PENULIS: Dict[str, str] = {
    "routers/sales_orders.py::create_order": "pesanan baru, diisi per baris yang sedang dibuat",
    "services/amendment_service.py::_apply_changes": "barang yang ada di dua baris ditolak lebih dulu",
    "services/kendala_ambil.py::_susun_pesanan": "barisnya dari `baris_pesanan.ukuran_turun`",
    "services/so_override_service.py::_sync_line": "hanya barang yang ada di satu baris; lainnya lewat `baris_pesanan.susun`",
    "services/so_close_remaining_service.py::_baris_baru": "barang yang ada di dua baris ditolak lebih dulu",
    "services/sales_order_helpers.py::reserve_roll_mode_item": "hasil pencadangan satu baris, belum menjadi baris pesanan",
    "services/stock_figures.py::segments": _SALDO, "services/stock_figures.py::_sisihkan_janji": _SALDO,
    "services/stock_figures.py::adjust_balance_row": _SALDO, "routers/products.py::stock_breakdown": _SALDO,
    "routers/dashboard.py::dashboard": _SALDO,
}
PEMBACA: Dict[str, str] = {
    "services/gl_service.py::shipment_value_share": "barang di beberapa baris dihitung dari `baris_pesanan.per_kiriman`",
    "services/gl_service.py::post_shipment_cogs": "hanya biaya barangnya, sama di semua baris",
    "services/profitability_service.py::_shipment_row": "nama dan biaya barangnya; nilainya dari `porsi_kiriman`",
    "services/profitability_service.py::_credit_note_rows": "nama barang baris nota",
    "services/incentive_facts.py::shipment_rows": "baris nota per barang; kirimannya dari `baris_pesanan.nilai_kiriman`",
}
_PINDAH = "perpindahan antar-gudang atau antar-PT memegang roll utuh saja"
ROLL_UTUH: Dict[str, str] = {
    "services/return_service.py::_pindah_pt": _PINDAH, "services/roll_service.py::receive_wh_transfer_rolls": _PINDAH,
    "services/roll_service.py::release_transfer_rolls": _PINDAH,
}
HARGA: Dict[str, str] = {
    "services/harga_berlaku.py::harga_banyak": "pesanan yang berisi barang kembar dibaca lewat `harga_pesanan`",
    "services/return_replacement_service.py::obligation": "roll memakai `harga_item`; ini hanya batas atas untuk retur tanpa roll",
}
PENDING = {"bo"}   # nama variabel baris Pending itu sendiri (`order["backorders"]`), bukan baris barangnya
SEBAGIAN = ("length_reservations", "pending_cuts", "reservation_id")


def _fungsi(pohon: ast.AST) -> Iterator[Tuple[ast.AST, List[ast.AST]]]:
    """(fungsi, isinya tanpa fungsi di dalamnya)."""
    for f in ast.walk(pohon):
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            isi, antre = [], list(ast.iter_child_nodes(f))
            while antre:
                n = antre.pop()
                isi.append(n)
                if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    antre += ast.iter_child_nodes(n)
            yield f, isi


def _menulis_angka(isi: List[ast.AST]) -> bool:
    tuju = [t for n in isi if isinstance(n, (ast.Assign, ast.AugAssign)) for t in (n.targets if isinstance(n, ast.Assign) else [n.target])]
    return any(isinstance(x, ast.Subscript) and isinstance(x.slice, ast.Constant) and x.slice.value in ANGKA
               and not (isinstance(x.value, ast.Name) and x.value.id in PENDING)
               for t in tuju for x in (t.elts if isinstance(t, ast.Tuple) else [t]))


def _mencari_urutan(isi: List[ast.AST]) -> bool:
    """`next(… for n, it in enumerate(…) if it["product_id"] == …)` tanpa menyebut id baris atau id item pesanan khusus."""
    for n in isi:
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "next" and n.args and isinstance(n.args[0], ast.GeneratorExp):
            g = n.args[0].generators[0]
            syarat = " ".join(ast.unparse(x) for x in g.ifs)
            if ast.unparse(g.iter).startswith("enumerate(") and "product_id" in syarat and "line_id" not in syarat and "item_id" not in syarat:
                return True
    return False


def _melepas(isi: List[ast.AST]) -> bool:
    for n in isi:
        kw = {k.arg: ast.unparse(k.value) for k in n.keywords} if isinstance(n, ast.Call) else {}
        if "reserved_ref.id" in kw.get("extra_filter", "") and (
                "'reserved_ref': None" in kw.get("extra_set", "") or "release" in kw.get("action", "")):
            return True
    return False


def pindai(sumber: str, rel: str) -> Tuple[List[str], set]:
    """(pelanggaran, pengecualian yang terpakai)."""
    out, pakai = [], set()
    for f, isi in _fungsi(ast.parse(sumber)):
        kunci = f"{rel}::{f.name}"
        nama = {n.id if isinstance(n, ast.Name) else n.attr for n in isi if isinstance(n, (ast.Name, ast.Attribute))}
        teks = " ".join(nama | {n.value for n in isi if isinstance(n, ast.Constant) and isinstance(n.value, str)}
                        | {k.arg or "" for n in isi if isinstance(n, ast.Call) for k in n.keywords})
        for kena, boleh, pesan in (
                (rel != PINTU and _menulis_angka(isi), PENULIS, "menulis jumlah dicadangkan atau Pending sendiri. Pakai `services/baris_pesanan.py`."),
                ("_order_item_for" in nama, PEMBACA, "mencari baris pesanan lewat barangnya. Pakai `gl_service.porsi_kiriman` atau "
                                                     "`baris_pesanan.nilai_kiriman`."),
                ("baris_berlaku" in nama and "baris_roll" not in nama, HARGA,
                 "membaca harga per baris tanpa melihat roll itu dikirim di baris mana. Pakai `baris_pesanan.baris_roll`."),
                (rel != PINTU and _mencari_urutan(isi), {}, "mencari urutan baris lewat barangnya. Pakai `baris_pesanan.cari`."),
                (_melepas(isi) and not any(s in teks for s in SEBAGIAN), ROLL_UTUH,
                 "melepas roll tanpa melihat roll yang dipesan sebagian (`length_reservations`). Pakai `roll_service.release_order_rolls` "
                 "atau `lepas_reservasi`.")):
            if kena and kunci in boleh:
                pakai.add(kunci)
            elif kena:
                out.append(f"{rel}:{f.lineno} `{f.name}` {pesan}")
    return out, pakai


def main() -> int:
    g = Guard("INV-BARIS-01", "angka pesanan per baris; pelepas roll mengenal roll yang dipesan sebagian")
    pakai: set = set()
    for p in (p for d in ("routers", "services") for p in sorted((BACKEND / d).rglob("*.py")) if "__pycache__" not in p.parts):
        salah, terpakai = pindai(p.read_text(encoding="utf-8"), p.relative_to(BACKEND).as_posix())
        g.bump()
        pakai |= terpakai
        for s in salah:
            g.add(s)
    for k in sorted({*PENULIS, *PEMBACA, *HARGA, *ROLL_UTUH} - pakai):
        g.add(f"pengecualian {k} tidak terpakai lagi. Hapus.")
    return g.finish()


def self_test() -> int:
    lepas = "    await transition(r, 'available', action='release', extra_filter={'reserved_ref.id': o}, extra_set={'reserved_ref': None})\n"
    kasus = [
        ("menulis ke semua baris barang itu", "def f(o, p, n):\n    for it in o['items']:\n        if it['product_id'] == p:\n"
         "            it['reserved_qty'] = n\n", "services/x.py", True),
        ("menulis lewat pasangan", "def f(it):\n    it['reserved_qty'], it['backorder_qty'] = 1, 2\n", "services/x.py", True),
        ("lewat pintunya", "def f(o, p, n):\n    baris_pesanan.terisi(o, p, n)\n", "services/x.py", False),
        ("isi pintunya", "def f(it):\n    it['reserved_qty'] = 1\n", PINTU, False),
        ("baris Pending itu sendiri", "def f(bo, n):\n    bo['backorder_qty'] = n\n", "services/x.py", False),
        ("hanya membaca", "def f(it):\n    return it['reserved_qty'] == it['backorder_qty']\n", "services/x.py", False),
        ("harga lewat barangnya", "def f(o, s):\n    return gl._order_item_for(o, s['product_id'])['price']\n", "services/x.py", True),
        ("harga baris tanpa asal rollnya", "async def f(r, o):\n    per = hb.baris_berlaku(o)\n    return ambil(per[r['product_id']], r['qty'])\n",
         "services/x.py", True),
        ("harga baris menurut asal rollnya", "async def f(r, o):\n    per, asal = hb.baris_berlaku(o), await baris_pesanan.baris_roll(o)\n"
         "    return ambil(per, r, asal)\n", "services/x.py", False),
        ("urutan baris lewat barangnya", "def f(o, p):\n    return next(((i, x) for i, x in enumerate(o['items']) if x.get('product_id') == p), None)\n",
         "services/x.py", True),
        ("urutan baris lewat id item", "def f(o, p):\n    return next(i for i, x in enumerate(o['items']) if x['special_order_item_id'] == p)\n",
         "services/x.py", False),
        ("melepas roll utuh saja", f"async def f(r, o):\n{lepas}", "services/x.py", True),
        ("melepas keduanya", f"async def f(r, o):\n    for p in await pending_cuts(o):\n        await potong(p)\n{lepas}", "services/x.py", False),
        ("transfer beralasan", f"async def release_transfer_rolls(r, o):\n{lepas}", "services/roll_service.py", False),
    ]
    gagal = 0
    for nama, isi, rel, merah in kasus:
        cocok = bool(pindai(isi, rel)[0]) == merah
        gagal += not cocok
        print(f"  {'ok  ' if cocok else 'GAGAL'} {'merah' if merah else 'hijau'}: {nama}")
    print(f"{'GAGAL ' + str(gagal) if gagal else 'LULUS'}: {len(kasus)} kasus")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv[1:] else main())
