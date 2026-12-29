#!/usr/bin/env python3
"""INV-KE-GUDANG-01 (P2-B) — pesanan yang dilepas ke gudang, penerimaan pindah gudang, dan angka stoknya lewat satu pintu.

Yang dijaga (statik, `ast`, atas `backend/services` dan `backend/routers`):
  [1] pesanan menjadi `confirmed` hanya di `LEPAS`: status, kunci, dan niat tugas ambilnya satu tulisan;
  [2] tugas ambil pesanan dibuat hanya oleh `PEMBUAT_TUGAS`;
  [3] fungsi di `WAJIB` tetap memanggil langkah yang membuatnya tahan dua orang bersamaan dan server mati;
  [4] baris saldo dilahirkan hanya di `baris_saldo.py` (id tetap); selain `PENULIS_SALDO` tidak ada yang menulis saldo;
  [5] mutasi lepas dan pindah gudang tidak ditulis `insert_one` (id acak: hilang atau dobel bila servernya mati), kecuali `ID_ACAK`;
  [6] `available_by_owner` menyatakan `untuk_pesanan=True`, atau berkasnya ada di `BUKAN_PESANAN`: jawaban "cukup" sama dengan
      yang didapat saat pesanan disimpan.
Lokasi yang tidak ditemukan lagi juga MERAH, supaya penjaga tidak buta diam-diam.

Pakai:  python3 scripts/guardrails/verify_pesanan_ke_gudang.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, X  # noqa: E402

LEPAS = {("services/so_lifecycle_service.py", "lepas_ke_gudang")}
PEMBUAT_TUGAS = {"services/so_lifecycle_service.py", "services/fulfillment_status.py", "services/backorder_service.py",
                 "services/so_override_service.py"}
WAJIB: Dict[Tuple[str, str], Set[str]] = {
    ("services/so_lifecycle_service.py", "lepas_ke_gudang"): {"kunci_baru", "kunci_pesanan", "akibat"},
    ("services/so_lifecycle_service.py", "_akibat_lepas"): {"create_outbound_tasks_for_order", "recompute_so_status"},
    ("services/fulfillment_status.py", "lahirkan_tugas"): {"kunci_pesanan"},
    ("services/fulfillment_status.py", "create_outbound_tasks_for_order"): {"belum_bertugas"},
    ("services/fulfillment_status.py", "_recompute_so_status"): {"belum_bertugas"},
    ("services/transfer_receipt_service.py", "_jalankan_terima"): {"kunci_pesanan", "mulai", "belum_jadi", "tutup"},
    ("services/niat.py", "belum_jadi"): {"gagal"},
    ("services/transfer_receipt_service.py", "_kerjakan_terima"): {"_receive_lines", "flush", "_rehome_allocation"},
    ("services/transfer_receipt_service.py", "_receive_lines"): {"_lengkapi", "_land"},
    ("services/transfer_receipt_service.py", "_lengkapi"): {"_mutasi", "touched"},
    ("services/roll_service.py", "rebuild_balance"): {"tiket"},
    ("services/roll_service.py", "roll_mentah"): {"_tanpa_draf_perbaikan"},
    ("services/roll_service.py", "release_order_rolls_partial"): {"catat_lepas_sebagian", "_tidak_jadi_lepas"},
    # STOK-1 — satu daftar roll yang tidak ikut Tersedia (`keadaan_roll.di_luar_tersedia`): layar stok dan pembagian pesanan membacanya.
    ("services/keadaan_roll.py", "baca"): {"_draf"},
    ("services/keadaan_roll.py", "_draf"): {"draf_barang"},
    ("services/keadaan_roll.py", "di_luar_tersedia"): {"baca"},
    ("services/stock_figures.py", "segments"): {"_sisihkan_luar"},
    ("services/stock_figures.py", "_sisihkan_luar"): {"di_luar_tersedia"},
    ("services/fulfillment_service.py", "_sesuai_tokonya"): {"di_luar_tersedia"},
    ("services/fulfillment_service.py", "classify_lines"): {"_sesuai_tokonya"},
}
PENULIS_SALDO = {"services/baris_saldo.py", "services/roll_service.py"}
MUTASI = {"release_reservation", "transfer_in", "transfer_cancelled"}
#: (berkas, fungsi) → kenapa masih ber-id acak. Hanya boleh berkurang.
ID_ACAK = {
    ("services/roll_service.py", "receive_wh_transfer_rolls"): "tidak dipanggil siapa pun; penerimaan lewat transfer_receipt_service",
}
BUKAN_PESANAN = {"services/makloon_perkiraan_service.py", "services/production_service.py", "services/stock_figures.py"}
TULIS = {"insert_one", "insert_many", "update_one", "update_many", "find_one_and_update", "replace_one", "delete_one", "delete_many"}


def _nama(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _koleksi(call: ast.Call) -> str:
    f = call.func
    return f.value.attr if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Attribute) else ""


def _nilai(node: ast.AST, kunci: str) -> Iterator[str]:
    for d in ast.walk(node):
        if isinstance(d, ast.Dict):
            for k, v in zip(d.keys, d.values):
                if isinstance(k, ast.Constant) and k.value == kunci:
                    yield from (x.value for x in ast.walk(v) if isinstance(x, ast.Constant) and isinstance(x.value, str))


def _panggilan(tree: ast.AST) -> Iterator[Tuple[str, ast.Call]]:
    """(fungsi terluar, panggilan)."""
    for atas in ast.iter_child_nodes(tree):
        fn = atas.name if isinstance(atas, (ast.FunctionDef, ast.AsyncFunctionDef)) else "<modul>"
        for n in ast.walk(atas):
            if isinstance(n, ast.Call):
                yield fn, n


def _menjadi_confirmed(c: ast.Call) -> bool:
    nama = _nama(c)
    if nama in ("so_transition", "_transition"):
        return any(isinstance(a, ast.Constant) and a.value == "confirmed" for a in c.args[2:])
    pintu = nama in ("tulis", "ambil") and c.args and isinstance(c.args[0], ast.Constant) and c.args[0].value == "sales_orders"
    if not (pintu or (_koleksi(c) == "sales_orders" and nama in TULIS)):
        return False
    return any("confirmed" in _nilai(d, "status") for a in c.args[1:] for d in _set(a))


def _set(node: ast.AST) -> Iterator[ast.AST]:
    for d in ast.walk(node):
        if isinstance(d, ast.Dict):
            yield from (v for k, v in zip(d.keys, d.values) if isinstance(k, ast.Constant) and k.value in ("$set", "$setOnInsert"))


def periksa(sumber: Dict[str, str]) -> Tuple[List[str], int]:
    out: List[str] = []
    n, terlihat = 0, set()
    for berkas, isi in sorted(sumber.items()):
        tree = ast.parse(isi)
        per: Dict[str, Set[str]] = {}
        for fn, c in _panggilan(tree):
            n += 1
            nama, di = _nama(c), f"{berkas}:{c.lineno} `{fn}`"
            per.setdefault(fn, set()).add(nama)
            if (berkas, fn) not in LEPAS and _menjadi_confirmed(c):
                out.append(f"[1] {di} — pesanan dilepas ke gudang tanpa `so_lifecycle_service.lepas_ke_gudang`")
            if nama == "create_outbound_tasks_for_order" and berkas not in PEMBUAT_TUGAS:
                out.append(f"[2] {di} — tugas ambil dibuat di luar pintunya; pakai `fulfillment_status.lahirkan_tugas`")
            if _koleksi(c) == "inventory_balances" and nama in TULIS:
                lahir = nama.startswith("insert") or any(k.arg == "upsert" for k in c.keywords)
                if berkas not in PENULIS_SALDO or (lahir and berkas != "services/baris_saldo.py"):
                    out.append(f"[4] {di} — saldo ditulis di luar `roll_service.rebuild_balance` / `baris_saldo`")
            if _koleksi(c) == "inventory_movements" and nama in ("insert_one", "insert_many"):
                jenis = MUTASI & {x for a in c.args for x in _nilai(a, "movement_type")}
                if jenis and (berkas, fn) in ID_ACAK:
                    terlihat.add((berkas, fn))
                elif jenis:
                    out.append(f"[5] {di} — mutasi {', '.join(sorted(jenis))} ber-id acak; tulis upsert ber-id tetap")
            if nama == "available_by_owner" and berkas not in BUKAN_PESANAN and not any(k.arg == "untuk_pesanan" for k in c.keywords):
                out.append(f"[6] {di} — angka cukup atau tidak tanpa `untuk_pesanan=True` (roll di draf perbaikan ikut terhitung)")
        for (b, fn), wajib in WAJIB.items():
            if b == berkas:
                kurang = wajib - per.get(fn, set())
                if fn not in per:
                    out.append(f"[3] {b} `{fn}` tidak ditemukan — sesuaikan `WAJIB`")
                elif kurang:
                    out.append(f"[3] {b} `{fn}` tidak lagi memanggil {', '.join(sorted(kurang))}")
    for b in {b for b, _ in WAJIB} - set(sumber):
        out.append(f"[3] {b} tidak ditemukan — sesuaikan `WAJIB`")
    for b, fn in set(ID_ACAK) - terlihat:
        if b in sumber:
            out.append(f"[5] {b} `{fn}` sudah tidak ber-id acak — hapus barisnya dari `ID_ACAK`")
    return out, n


def _sumber() -> Dict[str, str]:
    akar = Path(BACKEND)
    return {str(p.relative_to(akar)): p.read_text(encoding="utf-8") for d in ("services", "routers") for p in sorted((akar / d).rglob("*.py"))}


UJI: List[Tuple[str, str, Optional[str], str]] = [   # (nama, berkas, teks lama atau None = tambah di akhir, teks baru)
    ("[1]", "routers/sample_orders.py", None, "async def x(o):\n    await so_transition(o, ['approved'], 'confirmed', 'a', 'b', {})\n"),
    ("[1]", "routers/wms.py", None, "async def x(o):\n    await pintu_status.tulis('sales_orders', {'id': o}, {'$set': {'status': 'confirmed'}})\n"),
    ("[2]", "routers/wms.py", None, "async def x(o):\n    await create_outbound_tasks_for_order(o, 'a')\n"),
    ("[3]", "services/transfer_receipt_service.py", "async with kunci_pesanan(dikunci", "async with tanpa(dikunci"),
    ("[3]", "services/transfer_receipt_service.py", "n = await _niat.mulai(", "n = await _niat.tanpa("),
    ("[3]", "services/transfer_receipt_service.py", "                await _lengkapi(roll, transfer, dest, actor, memo)", "                pass"),
    ("[3]", "services/so_lifecycle_service.py", "async def lepas_ke_gudang(", "async def lepas_lain("),
    ("[3]", "services/roll_service.py", "    tk = await baris_saldo.tiket(seg)", "    tk = {}"),
    ("[3]", "services/fulfillment_service.py", "    await _sesuai_tokonya(supply, product_ids, customer_id)\n", ""),
    ("[4]", "services/roll_service.py", None, "async def x(s):\n    await db.inventory_balances.find_one_and_update(s, {}, upsert=True)\n"),
    ("[4]", "services/niat.py", None, "async def x(s):\n    await db.inventory_balances.update_one(s, {'$inc': {'on_hand_qty': 1}})\n"),
    ("[5]", "services/kendala_ambil.py", None, "async def x(s):\n    await db.inventory_movements.insert_one({'movement_type': 'release_reservation'})\n"),
    ("[6]", "services/so_verify_service.py", "available_by_owner(pids, untuk_pesanan=True)", "available_by_owner(pids)"),
]


def self_test() -> int:
    asli = _sumber()
    dasar, _ = periksa(asli)
    gagal = [f"kode asli harus hijau: {dasar[:3]}"] if dasar else []
    for tanda, berkas, lama, baru in UJI:
        isi = asli[berkas]
        if lama is not None and isi.count(lama) < 1:
            gagal.append(f"{tanda} {berkas}: teks uji tidak ada lagi")
            continue
        jadi = isi + "\n\n" + baru if lama is None else isi.replace(lama, baru)
        hasil, _ = periksa({**asli, berkas: jadi})
        if not any(h.startswith(tanda) for h in hasil):
            gagal.append(f"{tanda} {berkas}: pelanggaran sisipan tidak terlihat")
    for g in gagal:
        print(f"{R}✗{X} {g}")
    print(f"{G}[PASS]{X} {len(UJI)} pelanggaran sisipan merah, kode asli hijau" if not gagal else f"{R}[FAIL]{X} {len(gagal)} kasus")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-KE-GUDANG-01", "Pesanan ke gudang, terima pindah gudang, dan angka stok lewat satu pintu")
    temuan, n = periksa(_sumber())
    g.bump(n)
    for t in temuan:
        g.add(t)
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
