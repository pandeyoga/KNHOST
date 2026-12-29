#!/usr/bin/env python3
"""INV-JALAN-PESANAN-01 (PP-28) — tidak ada keadaan pesanan tanpa jalan maju dan jalan batal, dan melepas roll tidak mematikan pesanan.

KENAPA. "Lepas reservasi" dulu mengubah pesanan menjadi draf yang tidak bisa dijalankan dari mana pun: satu-satunya jalan membatalkannya lalu
mengetik ulang. Daftar jalannya kini satu, `services/so_status.py: JALAN`.

APA YANG DIPERIKSA (statik, `ast`):
  [1] keadaan di `JALAN` sama dengan status berjalan pesanan di `doc_status_registry` (status baru = tulis jalannya);
  [2] tiap keadaan punya jalan maju dan jalan batal;
  [3] pintu tiap jalan ada, dan menerima keadaan itu: daftar status yang disebut pintunya memuatnya (`CANCEL_BLOCKED`: tidak memuatnya),
      atau pintunya menulis keadaan berikutnya;
  [4] dari keadaan mana pun, jalan maju sampai ke `done`;
  [5] pesanan tidak pernah ditulis menjadi `draft` lagi, kecuali saat lahir (`LAHIR`);
  [6] fungsi di `WAJIB` tetap memanggil langkahnya: batas menunggu manajer melepas rollnya, bukan menggugurkan pesanannya; batas bayar dan lepas
      otomatis ditentukan hasil akhirnya (pesanannya memegang roll), bukan bentuk tulisannya;
  [7] pembagian roll pesanan (`allocations`) ditulis lewat `alokasi_pesanan.simpan_pesanan`, yang menjalankan [6]. Yang menulis langsung hanya
      `ALOKASI_LANGSUNG`: memindah yang sudah dipegang, tidak pernah membuat pesanan tanpa roll mulai memegang.
Lokasi yang tidak ditemukan lagi juga MERAH.

Pakai:  python3 scripts/guardrails/verify_jalan_pesanan.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, X  # noqa: E402

DAFTAR, KAMUS = "services/so_status.py", "doc_status_registry.py"
DAFTAR_HITAM = {"CANCEL_BLOCKED"}   # memuat keadaan yang TIDAK diterima
LAHIR = {("routers/sales_orders.py", "create_order")}
#: Pintu yang tidak melihat status pesanannya (yang diperiksa dokumen lain): cukup ada.
DOKUMEN_LAIN = {"services/batal_sj.py:batalkan"}
WAJIB: Dict[Tuple[str, str], Set[str]] = {
    ("services/inventory_service.py", "expire_old_reservations"): {"menunggu", "geser_bila_menunggu", "_lepas_menunggu"},
    ("services/inventory_service.py", "_lepas_menunggu"): {"lepas_semua"},
    ("services/lepas_reservasi.py", "_isi_tanpa_roll"): {"status_tanpa_roll", "susun"},
    ("services/lepas_reservasi.py", "_simpan"): {"status_tanpa_roll"},
    ("services/syarat_kirim.py", "cabut_bila_berakhir"): {"_batas_ikut"},
    ("services/syarat_kirim.py", "_batas_ikut"): {"ubahan", "memegang", "hitung_lagi", "tanda_lanjut", "menyusul"},
    ("routers/so_approvals.py", "_persist_pending"): {"ubahan"},
}

ALOKASI_LANGSUNG = {
    ("services/transfer_receipt_service.py", "_rehome_allocation"): "roll yang sudah dipegang pindah alamat gudang",
    ("services/bawa_transit.py", "pindah_alamat"): "roll yang sudah dipegang tiba di Transit: alokasinya pindah alamat bersama tugasnya (ALUR-KIRIM)",
    ("services/rencana_tugas.py", "bagi"): "pembagian yang ada dipecah per kiriman",
    ("services/rencana_tugas.py", "sisihkan"): "sebagian pembagian yang ada dipisahkan ke kiriman lain",
    ("services/sample_sale_service.py", "_tuntaskan_potong"): "potongan contoh: pesanan contoh tidak berbatas waktu dan tidak memakai gerbang ini",
}


def _nama(c: ast.Call) -> str:
    f = c.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _teks(n: ast.AST) -> Set[str]:
    return {x.value for x in ast.walk(n) if isinstance(x, ast.Constant) and isinstance(x.value, str)}


def _isi(tree: ast.Module) -> Dict[str, ast.AST]:
    """{nama: fungsi atau nilai konstanta} tingkat modul."""
    out: Dict[str, ast.AST] = {}
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[n.name] = n
        elif isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
            for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                if isinstance(t, ast.Name):
                    out[t.id] = n.value
    return out


def _status_pintu(isi: Dict[str, ast.AST], nama: str) -> Set[str]:
    """Teks yang disebut pintu itu, ditambah isi konstanta modul yang dipakainya."""
    n = isi[nama]
    return _teks(n) | {t for x in ast.walk(n) if isinstance(x, ast.Name) and x.id in isi and not isinstance(
        isi[x.id], (ast.FunctionDef, ast.AsyncFunctionDef)) for t in _teks(isi[x.id])}


def _daftar(isi: Dict[str, ast.AST]) -> Dict[str, Dict[str, List[Tuple[str, str, str]]]]:
    """`JALAN` dibaca dari kodenya, tanpa menjalankan aplikasinya."""
    def jalan(n: ast.AST) -> Tuple[str, str, str]:
        n = isi[n.id] if isinstance(n, ast.Name) else n
        return tuple(ast.literal_eval(isi[e.id] if isinstance(e, ast.Name) else e) for e in n.elts)   # type: ignore[attr-defined]
    out: Dict[str, Dict[str, List[Tuple[str, str, str]]]] = {}
    for k, v in zip(isi["JALAN"].keys, isi["JALAN"].values):   # type: ignore[attr-defined]
        bagian = {kk.value: vv for kk, vv in zip(v.keys, v.values)}
        out[k.value] = {x: [jalan(e) for e in bagian[x].elts] if x in bagian else [] for x in ("maju", "batal")}
    return out


def _kamus(tree: ast.Module) -> Tuple[Set[str], Set[str]]:
    """(status berjalan, status akhir) pesanan di `doc_status_registry`."""
    for d in (x for x in ast.walk(tree) if isinstance(x, ast.Dict)):
        for k, v in zip(d.keys, d.values):
            if isinstance(k, ast.Constant) and k.value == "sales_order" and isinstance(v, ast.Call):
                s = next(a for a in v.args if isinstance(a, ast.Call) and _nama(a) == "_S")
                jalan, akhir = s.args[:2]
                return ({x.value for x in jalan.keys if isinstance(x, ast.Constant)},                    # type: ignore[attr-defined]
                        {x.value for x in akhir.keys if isinstance(x, ast.Constant)} | {"rejected", "cancelled"})   # type: ignore[attr-defined]
    return set(), set()


TULIS = {"insert_one", "insert_many", "update_one", "update_many", "find_one_and_update", "replace_one"}


def _menulis_pesanan(c: ast.Call) -> bool:
    nama, f = _nama(c), c.func
    if nama in ("simpan_pesanan", "so_transition", "_transition"):
        return True
    if nama in ("tulis", "ambil") and c.args and isinstance(c.args[0], ast.Constant):
        return c.args[0].value == "sales_orders"
    return nama in TULIS and isinstance(f, ast.Attribute) and isinstance(f.value, ast.Attribute) and f.value.attr == "sales_orders"


def _tulis_draf(tree: ast.Module) -> Iterator[Tuple[str, int]]:
    """Fungsi yang menulis pesanan dan menyebut `{"status": "draft"}`, `so_transition(…, "draft")`, atau `x = "draft"`."""
    for atas in tree.body:
        if not isinstance(atas, (ast.FunctionDef, ast.AsyncFunctionDef)) or not any(
                isinstance(x, ast.Call) and _menulis_pesanan(x) for x in ast.walk(atas)):
            continue
        for d in ast.walk(atas):
            if isinstance(d, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "status" and isinstance(v, ast.Constant) and v.value == "draft"
                                               for k, v in zip(d.keys, d.values)):
                yield atas.name, d.lineno
            elif isinstance(d, ast.Call) and _nama(d) in ("so_transition", "_transition") and any(
                    isinstance(a, ast.Constant) and a.value == "draft" for a in d.args[2:]):
                yield atas.name, d.lineno
            elif isinstance(d, ast.Assign) and isinstance(d.value, ast.Constant) and d.value.value == "draft":
                yield atas.name, d.lineno


def _tulis_alokasi(tree: ast.Module) -> Iterator[Tuple[str, int]]:
    """Fungsi yang menulis `allocations` langsung ke `db.sales_orders`."""
    for f in tree.body:
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for c in ast.walk(f):
                if isinstance(c, ast.Call) and _nama(c) in ("update_one", "update_many", "find_one_and_update", "replace_one") \
                        and isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Attribute) and c.func.value.attr == "sales_orders" \
                        and any(isinstance(k, ast.Constant) and k.value == "allocations" for x in c.args[1:] for d in ast.walk(x) if isinstance(d, ast.Dict) for k in d.keys):
                    yield f.name, c.lineno


@lru_cache(maxsize=None)
def _satu(isi: str) -> Tuple[ast.Module, Dict[str, ast.AST], Tuple[Tuple[str, int], ...], Tuple[Tuple[str, int], ...]]:
    """Satu berkas, diingat supaya uji sendiri tidak membaca ulang semuanya."""
    t = ast.parse(isi)
    return t, _isi(t), tuple(_tulis_draf(t)), tuple(_tulis_alokasi(t))


def periksa(sumber: Dict[str, str]) -> Tuple[List[str], int]:
    out: List[str] = []
    satu = {b: _satu(s) for b, s in sumber.items()}
    isi: Dict[str, Dict[str, Any]] = {b: x[1] for b, x in satu.items()}
    n = len(satu)
    if "JALAN" not in isi.get(DAFTAR, {}):
        return [f"[1] `JALAN` tidak ditemukan di {DAFTAR}"], n
    jalan = _daftar(isi[DAFTAR])
    berjalan, akhir = _kamus(satu[KAMUS][0])
    for s in sorted(berjalan - set(jalan)):
        out.append(f"[1] keadaan `{s}` belum punya jalan di {DAFTAR} `JALAN`")
    for s in sorted(set(jalan) - berjalan):
        out.append(f"[1] `JALAN` memuat `{s}` yang bukan status berjalan pesanan di {KAMUS}")
    lanjut: Dict[str, Set[str]] = {}
    for s, bagian in jalan.items():
        for arah in ("maju", "batal"):
            if not bagian[arah]:
                out.append(f"[2] keadaan `{s}` tidak punya jalan {arah}")
            for nama, pintu, ke in bagian[arah]:
                n += 1
                b, _, f = pintu.partition(":")
                if f not in isi.get(b, {}):
                    out.append(f"[3] pintu {pintu} untuk `{s}` tidak ditemukan")
                    continue
                if ke and ke not in berjalan | akhir:
                    out.append(f"[3] {nama} di `{s}` menuju `{ke}` yang tidak dikenal")
                disebut = _status_pintu(isi[b], f)
                diterima = s not in disebut if f in DAFTAR_HITAM else (s in disebut or (ke and ke in disebut))
                if pintu not in DOKUMEN_LAIN and not diterima:
                    out.append(f"[3] {nama} ({pintu}) tidak menerima pesanan berkeadaan `{s}`")
                if arah == "maju":
                    lanjut.setdefault(s, set()).add(ke)
    for s in sorted(jalan):
        lihat, antre = set(), [s]
        while antre:
            x = antre.pop()
            if x not in lihat:
                lihat.add(x)
                antre += lanjut.get(x, ())
        if "done" not in lihat:
            out.append(f"[4] dari `{s}` jalan majunya tidak pernah sampai selesai")
    for b, x in satu.items():
        for fn, baris in x[2] if b != KAMUS else ():
            n += 1
            if (b, fn) not in LAHIR:
                out.append(f"[5] {b}:{baris} `{fn}` — pesanan ditulis menjadi `draft`; melepas roll membuatnya Pending (`lepas_reservasi`)")
    langsung = {(b, fn): baris for b, x in satu.items() for fn, baris in x[3]}
    n += len(langsung)
    out += [f"[7] {b}:{baris} `{fn}` — menulis `allocations` langsung; pakai `alokasi_pesanan.simpan_pesanan` supaya batas waktu dan lepas otomatisnya ikut"
            for (b, fn), baris in sorted(langsung.items()) if (b, fn) not in ALOKASI_LANGSUNG]
    out += [f"[7] {b} `{fn}` tidak lagi menulis `allocations` — hapus dari `ALOKASI_LANGSUNG`" for b, fn in sorted(set(ALOKASI_LANGSUNG) - set(langsung))]
    for (b, fn), wajib in WAJIB.items():
        n += 1
        f = isi.get(b, {}).get(fn)
        if f is None:
            out.append(f"[6] {b} `{fn}` tidak ditemukan — sesuaikan `WAJIB`")
        elif kurang := wajib - {_nama(c) for c in ast.walk(f) if isinstance(c, ast.Call)}:
            out.append(f"[6] {b} `{fn}` tidak lagi memanggil {', '.join(sorted(kurang))}")
    return out, n


def _sumber() -> Dict[str, str]:
    akar = Path(BACKEND)
    berkas = [akar / KAMUS, *(p for d in ("services", "routers") for p in sorted((akar / d).rglob("*.py")))]
    return {str(p.relative_to(akar)): p.read_text(encoding="utf-8") for p in berkas}


UJI: List[Tuple[str, str, Optional[str], str]] = [   # (nama, berkas, teks lama atau None = tambah di akhir, teks baru)
    ("[1]", KAMUS, '"waiting_stock": "Pending (menunggu barang)", "confirmed"', '"waiting_stock": "Pending (menunggu barang)", "ditunda": "Ditunda", "confirmed"'),
    ("[2]", DAFTAR, '"draft": {"maju": (_ULANG,), "batal": (_BATAL,),', '"draft": {"maju": (), "batal": (_BATAL,),'),
    ("[2]", DAFTAR, '"shipped": {"maju"', '"shipped": {"tanpa"'),
    ("[3]", "services/so_cancel_service.py", 'CANCEL_BLOCKED = ("done",', 'CANCEL_BLOCKED = ("draft", "done",'),
    ("[3]", "services/lepas_reservasi.py", "def bisa_dipesan_ulang(", "def bisa_lain("),
    ("[3]", "services/so_release_service.py", 'OPEN_FOR_REVIEW = ("reserved", "waiting_stock",', 'OPEN_FOR_REVIEW = ("waiting_stock",'),
    ("[4]", DAFTAR, '_ULANG = ("Pesan ulang barangnya", "services/lepas_reservasi.py:bisa_dipesan_ulang", "reserved")',
     '_ULANG = ("Pesan ulang barangnya", "services/lepas_reservasi.py:bisa_dipesan_ulang", "draft")'),
    ("[5]", "services/lepas_reservasi.py", None, "async def x(o):\n    await ap.simpan_pesanan({'id': o}, {'$set': {'status': 'draft'}}, hanya_dari='reserved')\n"),
    ("[5]", "routers/wms.py", None, "async def x(o):\n    await so_transition(o, ['reserved'], 'draft', 'a', 'b')\n"),
    ("[6]", "services/inventory_service.py", "                await _lepas_menunggu(order)\n", "                pass\n"),
    ("[6]", "services/syarat_kirim.py", "        ikut.update(masa_tahan.hitung_lagi(lama))\n", ""),
    ("[7]", "routers/wms.py", None, "async def x(o, a):\n    await db.sales_orders.update_one({'id': o}, {'$push': {'allocations': a}})\n"),
    ("[7]", "services/transfer_receipt_service.py", "async def _rehome_allocation(", "async def _rehome_lain("),
    ("[6]", "routers/so_approvals.py", "    batas = await masa_tahan.ubahan(order, ", "    batas = dict(order, "),
]


def self_test() -> int:
    asli = _sumber()
    dasar, _ = periksa(asli)
    gagal = [f"kode asli harus hijau: {dasar[:5]}"] if dasar else []
    for tanda, berkas, lama, baru in UJI:
        s = asli[berkas]
        if lama is not None and s.count(lama) != 1:
            gagal.append(f"{tanda} {berkas}: teks uji tidak tepat satu: {lama[:60]!r}")
            continue
        try:
            hasil, _ = periksa({**asli, berkas: s + "\n\n" + baru if lama is None else s.replace(lama, baru)})
        except (SyntaxError, KeyError) as exc:
            hasil = [f"galat {exc!r}"]
        if not any(h.startswith(tanda) for h in hasil):
            gagal.append(f"{tanda} {berkas}: pelanggaran sisipan tidak terlihat ({baru[:50]!r}) {hasil[:2]}")
    for g in gagal:
        print(f"{R}✗{X} {g}")
    print(f"{G}[PASS]{X} {len(UJI)} pelanggaran sisipan merah, kode asli hijau" if not gagal else f"{R}[FAIL]{X} {len(gagal)} kasus")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-JALAN-PESANAN-01", "Setiap keadaan pesanan punya jalan maju dan jalan batal")
    temuan, n = periksa(_sumber())
    g.bump(n)
    for t in temuan:
        g.add(t)
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
