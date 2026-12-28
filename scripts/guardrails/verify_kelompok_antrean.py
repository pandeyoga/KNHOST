#!/usr/bin/env python3
"""INV-MEJA-01 — KELOMPOK ANTREAN MEJA PERAN DITULIS DI SATU TEMPAT, DAN KEEMPAT MEJA MEMAKAI SATU SUSUNAN (pemilik U12, U13; T-08).

MASALAH YANG DICEGAH
====================
Urutan antrean dulu ditentukan tiap layar menurut umur tertua, jadi "Perlu diperiksa & dilepas ke gudang" (27 pesanan, Rp 1,27 miliar)
ada di urutan ketujuh, dan daftar antrean yang "hanya dipantau" ditulis lagi di layar. Antrean baru yang lupa dikelompokkan jatuh diam-diam
ke "Lainnya", dan layar yang menghitung "perlu diperiksa" sendiri menulis angka lain dari mejanya (27 di meja, 10 di Pusat Persetujuan).

  tabel    setiap antrean yang dibangun untuk keempat meja ada di `services/kelompok_antrean.py:ANTREAN`, dan sebaliknya
  router   keempat pintu meja menyajikan isinya lewat `saji_meja_peran` (kelompok, urutan, siapa yang berhak)
  layar    tidak ada berkas layar yang menulis nama atau tabel kelompoknya sendiri; keempat meja memakai `desks/meja/MejaKerja`
  angka    saringan "perlu diperiksa" hanya `so_release_service.PERLU_DIPERIKSA` (meja, Pusat Persetujuan, Beranda, pengingat)

Pakai:
    python scripts/guardrails/verify_kelompok_antrean.py
    python scripts/guardrails/verify_kelompok_antrean.py --self-test
"""
from __future__ import annotations

import ast
import os
import re
import sys
from typing import Dict, List, Set

sys.path.insert(0, os.path.dirname(__file__))
from _common import Guard  # noqa: E402

AKAR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MEJA_JSX = {"SalesAdminDesk.jsx": "features/sales_admin", "RoleDesk.jsx": "features/desks", "SampleAdminDesk.jsx": "features/samples"}
ROUTER = {"backend/routers/work_desks.py": ("sales_admin", "md", "warehouse_admin"), "backend/routers/sample_orders.py": ("sample_admin",)}
RE_NAMA = re.compile(r"[\"'`>]\s*(?:Menahan barang|Menahan uang)\s*[\"'`<]")
RE_TABEL_LAYAR = re.compile(r"PANTAU_QUEUE_IDS|\bkelompok\s*[:=]\s*[\"'](?:barang|uang)[\"']")
#: fungsi pembangun → meja (antrean bersama ditulis di pembangunnya sendiri)
PEMBANGUN = {"sales_admin_desk": "sales_admin", "md_desk": "md", "makloon_queues": "md", "warehouse_admin_desk": "warehouse_admin",
             "return_receipt_qc_queue": "warehouse_admin", "sample_desk": "sample_admin"}


def antrean_dibangun(sumber: str) -> Dict[str, Set[str]]:
    """id antrean yang dibangun tiap fungsi pembangun meja di satu berkas."""
    out: Dict[str, Set[str]] = {}
    for f in ast.walk(ast.parse(sumber)):
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name in PEMBANGUN:
            ids = {n.args[0].value for n in ast.walk(f) if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "_queue"
                   and n.args and isinstance(n.args[0], ast.Constant)}
            out.setdefault(PEMBANGUN[f.name], set()).update(ids)
    return out


def tabel_kelompok(sumber: str) -> Dict[str, Set[str]]:
    for n in ast.parse(sumber).body:
        if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "ANTREAN":
            return {k.value: {q.value for q in v.keys} for k, v in zip(n.value.keys, n.value.values)}
    return {}


def periksa_tabel(g: Guard, dibangun: Dict[str, Set[str]], tabel: Dict[str, Set[str]]) -> None:
    for meja, ids in sorted(dibangun.items()):
        g.bump(len(ids))
        for q in sorted(ids - tabel.get(meja, set())):
            g.add(f"antrean `{q}` meja `{meja}` belum dikelompokkan → tampil di Lainnya. Tambahkan di services/kelompok_antrean.py.")
        for q in sorted(tabel.get(meja, set()) - ids):
            g.add(f"kelompok_antrean menyebut antrean `{q}` meja `{meja}` yang tidak dibangun lagi. Hapus barisnya.")


def periksa_router(g: Guard, berkas: str, sumber: str, meja: tuple) -> None:
    for m in meja:
        g.bump()
        if not re.search(rf'saji_meja_peran\(\s*"{m}"', sumber):
            g.add(f"{berkas}: meja `{m}` tidak disajikan lewat `saji_meja_peran` → tanpa kelompok, urutan, dan siapa yang berhak.")


def periksa_layar(g: Guard, berkas: str, isi: str) -> None:
    g.bump()
    if RE_NAMA.search(isi) or RE_TABEL_LAYAR.search(isi):
        g.add(f"{berkas}: menulis kelompok antrean sendiri. Pakai `kelompok` dan `queues[].kelompok` dari server.")


def periksa_susunan(g: Guard, berkas: str, isi: str) -> None:
    g.bump()
    if "<MejaKerja" not in isi:
        g.add(f"{berkas}: tidak memakai susunan bersama `desks/meja/MejaKerja`.")


def periksa_angka(g: Guard, berkas: str, isi: str) -> None:
    g.bump()
    if re.search(r"[\"']release\.requested[\"']\s*:\s*\{\s*[\"']\$ne[\"']", isi) and not berkas.endswith("so_release_service.py"):
        g.add(f"{berkas}: saringan \"perlu diperiksa\" ditulis ulang. Pakai `so_release_service.PERLU_DIPERIKSA`.")


def baca(rel: str) -> str:
    with open(os.path.join(AKAR, rel), encoding="utf-8") as f:
        return f.read()


def main() -> int:
    g = Guard("INV-MEJA-01", "kelompok antrean dan susunan Meja Peran di satu tempat")
    dibangun: Dict[str, Set[str]] = {}
    for rel in ("backend/services/work_desk_service.py", "backend/services/role_desk_service.py", "backend/routers/sample_orders.py"):
        for m, ids in antrean_dibangun(baca(rel)).items():
            dibangun.setdefault(m, set()).update(ids)
    periksa_tabel(g, dibangun, tabel_kelompok(baca("backend/services/kelompok_antrean.py")))
    for rel, meja in ROUTER.items():
        periksa_router(g, rel, baca(rel), meja)
    src = os.path.join(AKAR, "frontend", "src")
    for d, _, files in os.walk(src):
        if "__tests__" in d:
            continue
        for f in files:
            if f.endswith((".js", ".jsx")):
                rel = os.path.relpath(os.path.join(d, f), AKAR)
                isi = baca(rel)
                periksa_layar(g, rel, isi)
                if MEJA_JSX.get(f) and rel.endswith(os.path.join(MEJA_JSX[f], f)):
                    periksa_susunan(g, rel, isi)
    for sub in ("services", "routers"):
        for f in sorted(os.listdir(os.path.join(AKAR, "backend", sub))):
            if f.endswith(".py"):
                periksa_angka(g, f"backend/{sub}/{f}", baca(f"backend/{sub}/{f}"))
    return g.finish()


def self_test() -> int:
    kasus: List[tuple] = [
        ("antrean belum dikelompokkan → merah", lambda g: periksa_tabel(g, {"md": {"desain", "baru"}}, {"md": {"desain"}}), 1),
        ("baris tabel basi → merah", lambda g: periksa_tabel(g, {"md": {"desain"}}, {"md": {"desain", "lama"}}), 1),
        ("tabel lengkap → hijau", lambda g: periksa_tabel(g, {"md": {"desain"}}, {"md": {"desain"}}), 0),
        ("router tanpa saji_meja_peran → merah", lambda g: periksa_router(g, "x.py", "return await desks.md_desk()", ("md",)), 1),
        ("router lewat saji_meja_peran → hijau", lambda g: periksa_router(g, "x.py", 'return await saji_meja_peran("md", x)', ("md",)), 0),
        ("layar menulis nama kelompok → merah", lambda g: periksa_layar(g, "x.jsx", '<h3>Menahan barang</h3>'), 1),
        ("layar menulis tabel pantau → merah", lambda g: periksa_layar(g, "x.js", 'const PANTAU_QUEUE_IDS = {}'), 1),
        ("layar membaca kelompok server → hijau", lambda g: periksa_layar(g, "x.jsx", "berisi.filter((q) => q.kelompok === k.id)"), 0),
        ("meja tanpa susunan bersama → merah", lambda g: periksa_susunan(g, "x.jsx", "<DeskQueueGrid />"), 1),
        ("meja memakai susunan bersama → hijau", lambda g: periksa_susunan(g, "x.jsx", "<MejaKerja deskKey />"), 0),
        ("saringan perlu diperiksa disalin → merah", lambda g: periksa_angka(g, "a.py", '{"release.requested": {"$ne": True}}'), 1),
        ("rumah saringannya → hijau", lambda g: periksa_angka(g, "backend/services/so_release_service.py", '{"release.requested": {"$ne": True}}'), 0),
    ]
    dibaca = antrean_dibangun('async def md_desk():\n    queues.append(_queue(\n        "desain", "L"))\n')
    gagal = 0 if dibaca == {"md": {"desain"}} else 1
    for nama, jalan, harap in kasus:
        g = Guard("INV-MEJA-01", nama)
        jalan(g)
        ok = bool(g.violations) == bool(harap)
        gagal += not ok
        print(f"  {'✓' if ok else '✗'} {nama}")
    print(f"SELF-TEST {'LULUS' if not gagal else 'GAGAL'} ({len(kasus) + 1} kasus)")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else main())
