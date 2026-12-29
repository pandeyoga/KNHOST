#!/usr/bin/env python3
"""INV-SYARAT-KIRIM-01 (C5) — tugas gudang dan surat jalan tidak pernah lahir tanpa syarat bayarnya dinilai.

KENAPA. CBD, DP, dan pelanggan yang menunggak dulu dinilai di sebagian jalur saja: pesanan khusus dan sisa pesanan yang stoknya baru
datang melahirkan tugas gudang sebelum dibayar. Pintunya kini satu, `services/syarat_kirim.py`.

APA YANG DIPERIKSA (statik, `ast`), di `backend/services` dan `backend/routers`:
  [1] tugas keluar gudang (`wms_tasks` ber-`flow_type: outbound`) ditulis hanya di `PEMBUAT_TUGAS`, dan pembuat tugas potong contoh hanya
      dipanggil dari sana;
  [2] surat jalan (`shipments`) ditulis hanya di `PENERBIT`; selain penerbitnya, tiap jalur punya alasan mengapa bukan barang yang ditagih;
  [3] fungsi di `WAJIB` tetap memanggil pintu syarat bayarnya, juga persetujuan dan permintaan batalnya (PP-28);
  [4] `lolos=True` (sudah dinilai) hanya diberikan pintu yang memang menilainya lebih dulu (`BOLEH_LOLOS`);
  [5] gerbang kredit di dua titik itu hanya dibaca `syarat_kirim`, dan tidak ada berkas lain yang menulis tandanya;
  [6] dua sakelarnya bawaannya menyala.
Lokasi yang tidak ditemukan lagi juga MERAH, supaya penjaga tidak buta diam-diam.

Pakai:  python3 scripts/guardrails/verify_syarat_kirim.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, X  # noqa: E402

PINTU, GERBANG = "services/syarat_kirim.py", "services/credit_gate.py"
KATALOG = "config_catalog_kredit.py"
PEMBUAT_UTAMA = ("services/fulfillment_status.py", "create_outbound_tasks_for_order")
PEMBUAT_TUGAS = {PEMBUAT_UTAMA, ("services/sample_sale_service.py", "create_sample_cut_tasks")}
#: (berkas, fungsi) → kenapa surat jalan ini tidak dinilai syarat bayarnya. "" = penerbit biasa, dinilai sebelum sampai di sana.
PENERBIT = {
    ("services/shipment_service.py", "_jalankan_kirim"): "",
    ("services/return_roll_settlement_service.py", "_kirim_balik"): "roll milik pelanggan (retur berakhir diskon atau ditolak), tanpa jurnal",
    ("services/jemput_niat.py", "_surat_jalan"): "barang retur yang ditolak, diserahkan lagi ke pemiliknya, tanpa jurnal",
    ("services/return_cutloss_split_service.py", "_terbitkan_sj"): "potongan baik dari roll retur pelanggan, tagihannya sudah ada",
}
WAJIB: Dict[Tuple[str, str], Set[str]] = {
    ("services/so_lifecycle_service.py", "lepas_ke_gudang"): {"pastikan_lepas"},
    ("services/fulfillment_status.py", "create_outbound_tasks_for_order"): {"tahan_tugas", "_tugas_beres"},
    ("services/fulfillment_status.py", "_tugas_beres"): {"catat_tugas_gudang", "bereskan"},
    ("services/fulfillment_status.py", "lahirkan_tugas"): {"pastikan_tugas"},
    ("services/loading_check_service.py", "dispatch_guard"): {"pastikan_kirim"},
    # ALUR-KIRIM — surat jalan hanya berlaku dari sini (INV-KIRIM-01), dan syaratnya dinilai di dalam kunci pesanannya
    ("services/perjalanan_service.py", "_melangkah"): {"dispatch_guard"},
    ("services/perjalanan_service.py", "_boleh_dimuat"): {"pastikan_kirim"},
    ("services/credit_gate.py", "release"): {"tanda_lanjut", "lanjutkan_aman"},
    ("services/pay_hold_service.py", "clear_if_paid"): {"tanda_lanjut", "lanjutkan"},
    ("services/niat.py", "sapu"): {"sapu_syarat"},
    (PINTU, "periksa"): {"evaluate", "tertahan", "putusan"},
    # PP-28 — persetujuan yang belum diputus, permintaan batal, dan pesanan tanpa barang dinilai di gerbang yang sama untuk semua pemicu
    (PINTU, "putusan"): {"all_approved"},
    (PINTU, "pastikan_lepas"): {"periksa", "barang_ada", "DiajukanBatal"},
    ("services/so_release_service.py", "auto_release"): {"_yang_tertahan", "try_release"},
    ("services/special_order_phase2.py", "_ke_gudang"): {"lepas_ke_gudang", "lahirkan_tugas"},
    # pesanan yang berakhir kehilangan tandanya, jumlah yang bertambah ikut dinilai, izin hanya untuk alasannya
    ("services/alokasi_pesanan.py", "simpan_pesanan"): {"cabut_bila_berakhir"},
    ("services/so_override_service.py", "_regen_tasks"): {"_jumlah_yang_boleh"},
    ("services/so_override_service.py", "_jumlah_yang_boleh"): {"belum_boleh", "sisihkan"},
    ("services/credit_gate.py", "_cari_izin"): {"menutup"},
}
BOLEH_LOLOS = {("services/so_lifecycle_service.py", "_akibat_lepas"), ("services/fulfillment_status.py", "_lahirkan_tugas")}
SAKELAR = ("ar.periksa_kredit_lepas_gudang", "ar.periksa_kredit_surat_jalan")
TANDA = {"tugas_tertahan", "lepas_lanjut"}
LAHIR = {"insert_one", "insert_many", "replace_one", "find_one_and_replace"}


def _nama(c: ast.Call) -> str:
    f = c.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _koleksi(c: ast.Call) -> str:
    """`db.shipments.x(...)`, `db["shipments"].x(...)`, `pintu_status.tulis("shipments", ...)`."""
    f = c.func
    if isinstance(f, ast.Attribute):
        v = f.value
        if isinstance(v, ast.Attribute):
            return v.attr
        if isinstance(v, ast.Subscript) and isinstance(v.slice, ast.Constant):
            return str(v.slice.value)
    return str(c.args[0].value) if c.args and isinstance(c.args[0], ast.Constant) else ""


def _teks(node: ast.AST) -> Set[str]:
    return {x.value for x in ast.walk(node) if isinstance(x, ast.Constant) and isinstance(x.value, str)}


def _fungsi(tree: ast.AST) -> Iterator[Tuple[str, ast.AST]]:
    for atas in ast.iter_child_nodes(tree):
        yield (atas.name if isinstance(atas, (ast.FunctionDef, ast.AsyncFunctionDef)) else "<modul>"), atas


@lru_cache(maxsize=None)
def _satu(berkas: str, isi: str) -> Tuple[Tuple[str, ...], int, frozenset]:
    """Satu berkas → (temuan, jumlah cek, lokasi yang terlihat). Diingat, supaya uji sendiri tidak membaca ulang semuanya."""
    out: List[str] = []
    n, terlihat, tree = 0, set(), ast.parse(isi)
    if berkas == KATALOG:
        for c in ast.walk(tree):
            if isinstance(c, ast.Call) and _nama(c) == "E" and c.args and getattr(c.args[0], "value", "") in SAKELAR:
                n += 1
                terlihat.add(c.args[0].value)
                if not any(k.arg == "default" and getattr(k.value, "value", None) is True for k in c.keywords):
                    out.append(f"[6] {berkas}:{c.lineno} {c.args[0].value} bawaannya tidak menyala")
        return tuple(out), n, frozenset(terlihat)
    per: Dict[str, Set[str]] = {}
    for fn, simpul in _fungsi(tree):
        tempat, tugas_keluar = (berkas, fn), "outbound" in _teks(simpul)
        for c in (x for x in ast.walk(simpul) if isinstance(x, ast.Call)):
            n += 1
            nama, di, kol = _nama(c), f"{berkas}:{c.lineno} `{fn}`", _koleksi(c)
            per.setdefault(fn, set()).add(nama)
            lahir = nama in LAHIR or any(k.arg == "upsert" and getattr(k.value, "value", None) is True for k in c.keywords)
            if kol == "wms_tasks" and lahir:
                if tempat in PEMBUAT_TUGAS:
                    terlihat.add(tempat)
                elif tugas_keluar:
                    out.append(f"[1] {di} — tugas keluar gudang dibuat di luar pintunya; pakai `fulfillment_status.lahirkan_tugas`")
            if nama == "create_sample_cut_tasks" and tempat != PEMBUAT_UTAMA:
                out.append(f"[1] {di} — tugas potong contoh dibuat tanpa melewati `{PEMBUAT_UTAMA[1]}`")
            if kol == "shipments" and lahir:
                if tempat in PENERBIT:
                    terlihat.add(tempat)
                else:
                    out.append(f"[2] {di} — surat jalan ditulis tanpa syarat bayarnya dinilai; lewat `terbit_sj.berlakukan` atau beri alasan di `PENERBIT`")
            if nama == PEMBUAT_UTAMA[1] and tempat not in BOLEH_LOLOS and any(
                    k.arg == "lolos" and getattr(k.value, "value", True) is not False for k in c.keywords):
                out.append(f"[4] {di} — `lolos=True` tanpa syarat bayarnya dinilai lebih dulu")
            if nama in ("tertahan", "check_order") and berkas not in (PINTU, GERBANG) and isinstance(c.func, ast.Attribute) and isinstance(
                    c.func.value, ast.Name) and c.func.value.id in ("cg", "_cg", "credit_gate"):
                out.append(f"[5] {di} — gerbang kredit dibaca di luar `syarat_kirim`")
        for d in (x for x in ast.walk(simpul) if isinstance(x, ast.Dict) and berkas != PINTU):
            for k, v in zip(d.keys, d.values):
                if isinstance(k, ast.Constant) and k.value in ("$set", "$unset", "$push", "$addToSet") and isinstance(v, ast.Dict) and any(
                        isinstance(kk, ast.Constant) and str(kk.value).split(".")[0] in TANDA for kk in v.keys):
                    out.append(f"[5] {berkas}:{d.lineno} `{fn}` — tanda syarat bayar ditulis di luar {PINTU}")
    for (b, fn), wajib in WAJIB.items():
        if b == berkas and fn not in per:
            out.append(f"[3] {b} `{fn}` tidak ditemukan — sesuaikan `WAJIB`")
        elif b == berkas and wajib - per[fn]:
            out.append(f"[3] {b} `{fn}` tidak lagi memanggil {', '.join(sorted(wajib - per[fn]))}")
    return tuple(out), n, frozenset(terlihat)


def periksa(sumber: Dict[str, str]) -> Tuple[List[str], int]:
    out: List[str] = []
    n, terlihat = 0, set()
    for berkas, isi in sorted(sumber.items()):
        temuan, cek, lihat = _satu(berkas, isi)
        out, n, terlihat = out + list(temuan), n + cek, terlihat | lihat
    for b in {b for b, _ in WAJIB} - set(sumber):
        out.append(f"[3] {b} tidak ditemukan — sesuaikan `WAJIB`")
    for tempat in sorted((PEMBUAT_TUGAS | set(PENERBIT)) - terlihat):
        out.append(f"[{1 if tempat in PEMBUAT_TUGAS else 2}] {tempat[0]} `{tempat[1]}` tidak lagi menulisnya — sesuaikan daftarnya")
    for k in SAKELAR:
        if k not in terlihat:
            out.append(f"[6] {k} tidak ditemukan di {KATALOG}")
    return out, n


def _sumber() -> Dict[str, str]:
    akar = Path(BACKEND)
    berkas = [akar / KATALOG, *(p for d in ("services", "routers") for p in sorted((akar / d).rglob("*.py")))]
    return {str(p.relative_to(akar)): p.read_text(encoding="utf-8") for p in berkas}


UJI: List[Tuple[str, str, Optional[str], str]] = [   # (nama, berkas, teks lama atau None = tambah di akhir, teks baru)
    ("[1]", "services/kendala_ambil.py", None, "async def x(o):\n    await db.wms_tasks.insert_one({'order_id': o, 'flow_type': 'outbound'})\n"),
    ("[1]", "routers/wms.py", None, "async def x(o):\n    await db['wms_tasks'].update_one({'id': o}, {'$setOnInsert': {'flow_type': 'outbound'}}, upsert=True)\n"),
    ("[1]", "routers/sample_orders.py", None, "async def x(o):\n    await create_sample_cut_tasks(o, 'a', 'created', [], {}, 'kirim', '')\n"),
    ("[2]", "services/trip_service.py", None, "async def x(s):\n    await db.shipments.insert_one(s)\n"),
    ("[2]", "services/trip_service.py", None, "async def x(s):\n    await db.shipments.update_one({'id': 1}, {'$setOnInsert': s}, upsert=True)\n"),
    ("[3]", "services/so_lifecycle_service.py", "        await _syarat.pastikan_lepas(order_id, dari, actor)\n", ""),
    ("[3]", "services/alokasi_pesanan.py", "    ubah = await syarat_kirim.cabut_bila_berakhir(saring, ubah)", "    ubah = dict(ubah)"),
    ("[3]", "services/so_override_service.py", "    jumlah, menunggu = await _jumlah_yang_boleh(order_id, pasang, actor_name)",
     "    jumlah, menunggu = {a[\"id\"]: a[\"quantity\"] for _, a in pasang if a}, set()"),
    ("[3]", "services/fulfillment_status.py", "    if not lolos and await syarat_kirim.tahan_tugas(order, [a.get(\"id\") for a in alokasi], actor_name):\n        return []\n", ""),
    ("[3]", "services/fulfillment_status.py", "            await syarat_kirim.pastikan_tugas(order, actor)\n", "            pass\n"),
    ("[3]", "services/loading_check_service.py", "    await syarat_kirim.pastikan_kirim(order_id)\n", ""),
    ("[3]", "services/perjalanan_service.py", "        await syarat_kirim.pastikan_kirim(order_id)\n", ""),
    ("[3]", "services/perjalanan_service.py", "await dispatch_guard(", "await tanpa_periksa("),
    ("[3]", "services/credit_gate.py", "    await syarat_kirim.lanjutkan_aman(order[\"id\"], actor, why)\n", ""),
    ("[3]", "services/niat.py", "await sapu_syarat()", "0"),
    ("[3]", PINTU, "    out = putusan(order) if titik == cg.LEPAS_GUDANG else []\n", "    out = []\n"),
    ("[3]", PINTU, "    if not barang_ada(order):\n        raise BelumAdaBarang(order)\n", ""),
    ("[3]", "services/so_release_service.py", "        if await _yang_tertahan(order_id, trigger, why):\n            return await _load(order_id)\n", ""),
    ("[4]", "services/backorder_service.py", "only_alloc_ids=set(new_allocs))", "only_alloc_ids=set(new_allocs), lolos=True)"),
    ("[5]", "routers/logistik_rencana.py", None, "async def x(o):\n    from services import credit_gate as cg\n    await cg.check_order(o, 'surat_jalan', None)\n"),
    ("[5]", "services/rencana_ubah.py", None, "async def x(o):\n    await db.sales_orders.update_one({'id': o}, {'$unset': {'tugas_tertahan': ''}})\n"),
    ("[6]", KATALOG, "E(\"ar.periksa_kredit_surat_jalan\", group=\"uang-masuk\", section=\"kredit\", type=\"bool\", default=True",
     "E(\"ar.periksa_kredit_surat_jalan\", group=\"uang-masuk\", section=\"kredit\", type=\"bool\", default=False"),
]


def self_test() -> int:
    asli = _sumber()
    dasar, _ = periksa(asli)
    gagal = [f"kode asli harus hijau: {dasar[:5]}"] if dasar else []
    for tanda, berkas, lama, baru in UJI:
        isi = asli[berkas]
        if lama is not None and isi.count(lama) < 1:
            gagal.append(f"{tanda} {berkas}: teks uji tidak ada lagi: {lama[:60]!r}")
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
    g = Guard("INV-SYARAT-KIRIM-01", "Tugas gudang dan surat jalan lahir sesudah syarat bayarnya dinilai")
    temuan, n = periksa(_sumber())
    g.bump(n)
    for t in temuan:
        g.add(t)
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
