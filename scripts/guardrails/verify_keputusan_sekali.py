#!/usr/bin/env python3
"""INV-PUTUS-01 — keputusan dokumen hanya berhasil sekali.

KENAPA. Setujui, tolak, batal, dan kirim dulu memeriksa status dokumen lalu menulisnya dengan saringan `{"id": …}` saja. Dua orang
yang menekan bersamaan sama-sama lolos pemeriksaan dan sama-sama berhasil: yang terakhir menimpa keputusan yang pertama,
padahal efek sampingnya (jurnal, notifikasi, dokumen turunan) sudah terlanjur dua kali.

APA YANG DIPERIKSA (statik). Di `services/` dan `routers/`, tulisan yang mengisi status KEPUTUSAN (`STATUS_PUTUSAN`) ke satu
dokumen harus bersyarat, dengan salah satu cara ini:
  · `pintu_status.tulis/ambil(..., hanya_dari=…)`;
  · saringannya menyebut status/tahap, `saga_lock`, atau penanda versi (`version`, `rev`, `updated_at`);
  · fungsinya memegang dokumen lebih dulu (`atomic_claim.claim…`, kunci pesanan).
Yang belum begitu dihitung per berkas; jumlahnya hanya boleh TURUN (`baselines/keputusan_sekali.json`).

Pakai: python scripts/guardrails/verify_keputusan_sekali.py [--daftar] [--update] [--self-test]
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT, B, G, Guard, R, X, Y  # noqa: E402
import _ratchet as rt  # noqa: E402

BACKEND = ROOT / "backend"
NAMA = "keputusan_sekali"
TULIS = {"update_one", "find_one_and_update"}
STATUS_PUTUSAN = {"approved", "rejected", "cancelled", "void", "voided", "waived", "issued", "pending_approval", "review", "submitted",
                  "sent", "closed", "confirmed", "awarded", "decided", "revoked", "disetujui", "ditolak", "dibatalkan", "batal"}
BACA = re.compile(r"^(find\w*|count_documents|distinct|aggregate)$")
FIELD = re.compile(r"^(\w*status|stage|state)$")
SYARAT = re.compile(r"status|stage|state|saga_lock|LOCK|version|\brev\b|updated_at|kunci|token")
PEGANG = re.compile(r"\bclaim\w*\(|_pegang\(|\bkunci_\w+\(|ambil_alih\w*\(|\bterkunci\(|\bkunci\(")


def _isi(n: ast.AST, tugas: Dict[str, List[ast.AST]], dalam: int = 0) -> List[ast.AST]:
    """Nilai sebuah ungkapan beserta isi variabel lokalnya (tiga lapis)."""
    out = [n]
    if dalam < 3:
        for x in ast.walk(n):
            if isinstance(x, ast.Name):
                for v in tugas.get(x.id, []):
                    out += _isi(v, tugas, dalam + 1)
    return out


def _tanpa_bacaan(n: ast.AST) -> Iterator[ast.AST]:
    """Isi ungkapan tanpa saringan bacaan database: `ada = await db.x.find_one({"status": {"$nin": [...]}})` bukan nilai yang ditulis."""
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and BACA.match(n.func.attr):
        return
    yield n
    for x in ast.iter_child_nodes(n):
        yield from _tanpa_bacaan(x)


def _putusan(ubah: List[ast.AST]) -> bool:
    for akar in ubah:
        for d in _tanpa_bacaan(akar):
            if isinstance(d, ast.Dict):
                for k, v in zip(d.keys, d.values):
                    if isinstance(k, ast.Constant) and isinstance(k.value, str) and FIELD.match(k.value) \
                            and any(isinstance(c, ast.Constant) and c.value in STATUS_PUTUSAN for c in ast.walk(v)):
                        return True
    return False


def periksa(src: str) -> List[Tuple[int, str]]:
    tree = ast.parse(src)
    out: Dict[int, str] = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        teks = ast.unparse(fn)
        if PEGANG.search(teks):
            continue
        tugas: Dict[str, List[ast.AST]] = {}
        for n in ast.walk(fn):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        tugas.setdefault(t.id, []).append(n.value)
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value:
                tugas.setdefault(n.target.id, []).append(n.value)
        for c in ast.walk(fn):
            if not (isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)):
                continue
            pemilik = ast.unparse(c.func.value)
            if pemilik.split(".")[-1] == "pintu_status" and c.func.attr in ("tulis", "ambil") and len(c.args) >= 3:
                saring, ubah = c.args[1], c.args[2]
            elif c.func.attr in TULIS and re.match(r"^_?db[.\[]", pemilik) and len(c.args) >= 2:
                saring, ubah = c.args[0], c.args[1]
            else:
                continue
            if any(k.arg == "hanya_dari" or (k.arg is None and "hanya_dari" in ast.unparse(k.value)) for k in c.keywords):
                continue
            if any(k.arg == "upsert" for k in c.keywords) or not _putusan(_isi(ubah, tugas)):
                continue
            if any(SYARAT.search(ast.unparse(x)) for x in _isi(saring, tugas)):
                continue
            out[c.lineno] = fn.name
    return sorted(out.items())


def kumpulkan() -> Dict[str, List[Tuple[int, str]]]:
    hasil = {}
    for akar in ("services", "routers"):
        for p in sorted((BACKEND / akar).rglob("*.py")):
            t = periksa(p.read_text(encoding="utf-8"))
            if t:
                hasil[p.relative_to(BACKEND).as_posix()] = t
    return hasil


def uji_diri() -> int:
    f = "async def f(x):\n    d = await db.a.find_one({'id': x})\n    if d['status'] != 'draft': raise E\n    %s\n"
    kasus = [
        ("saringan id saja", f % "await db.a.update_one({'id': x}, {'$set': {'status': 'approved'}})", 1),
        ("lewat variabel", f % "u = {'status': 'rejected'}\n    await db.a.find_one_and_update({'id': x}, {'$set': u})", 1),
        ("pintu tanpa syarat", f % "await pintu_status.tulis('a', {'id': x}, {'$set': {'status': 'cancelled'}})", 1),
        ("status putusan bersyarat nilai", f % "await db.a.update_one({'id': x}, {'$set': {'status': 'void' if d else 'draft'}})", 1),
        ("field status lain", f % "await db.a.update_one({'id': x}, {'$set': {'approval_status': 'approved'}})", 1),
        ("pintu bersyarat", f % "await pintu_status.tulis('a', {'id': x}, {'$set': {'status': 'approved'}}, hanya_dari='draft')", 0),
        ("saringan menyebut status", f % "await db.a.update_one({'id': x, 'status': 'draft'}, {'$set': {'status': 'approved'}})", 0),
        ("saringan lewat variabel", f % "q = {'id': x, 'status': 'draft'}\n    await db.a.update_one(q, {'$set': {'status': 'void'}})", 0),
        ("dipegang lebih dulu", f % "await _saga.claim('a', x, 'ok')\n    await db.a.update_one({'id': x}, {'$set': {'status': 'approved'}})", 0),
        ("status hanya di saringan bacaan", f % "u = await db.b.find_one({'status': {'$nin': ['cancelled']}})\n    await db.a.update_one({'id': x}, {'$set': {'b_id': u['id']}})", 0),
        ("bukan putusan", f % "await db.a.update_one({'id': x}, {'$set': {'status': 'active', 'name': 'approved'}})", 0),
    ]
    salah = 0
    for nama, src, harap in kasus:
        ada = len(periksa(src))
        ok = ada == harap
        salah += not ok
        print(f"  {G if ok else R}{'OK' if ok else 'SALAH'}{X} {nama}: {ada} (harap {harap})")
    print(f"{G if not salah else R}SELF-TEST {'PASS' if not salah else 'FAIL'}{X} — {len(kasus) - salah}/{len(kasus)}")
    return 1 if salah else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return uji_diri()
    temuan = kumpulkan()
    kini = {k: len(v) for k, v in temuan.items()}
    if "--daftar" in sys.argv:
        for k, v in temuan.items():
            for ln, fn in v:
                print(f"{k}:{ln} {fn}")
        print(sum(kini.values()))
        return 0
    if "--init" in sys.argv:
        rt.write_baseline(NAMA, kini, "INV-PUTUS-01 — tulisan status keputusan tanpa syarat; jumlahnya hanya boleh turun.")
        return 0
    dasar = rt.load_baseline(NAMA)
    if "--update" in sys.argv:
        rt.write_baseline(NAMA, rt.tightened(kini, dasar), "INV-PUTUS-01 — tulisan status keputusan tanpa syarat; jumlahnya hanya boleh turun.")
        dasar = rt.load_baseline(NAMA)
    naik, baru, turun = rt.compare(kini, dasar)
    g = Guard("INV-PUTUS-01", "keputusan hanya berhasil sekali")
    for rel, n, b in naik + baru:
        baris = ", ".join(f"{fn}:{ln}" for ln, fn in temuan[rel])
        g.add(f"{rel}: {n} keputusan tanpa syarat status (batas {b}) — {baris}. Pakai `pintu_status.tulis/ambil(..., hanya_dari=…)`.")
    g.bump(len(kini) + len(dasar))
    if turun:
        print(f"{Y}Berkurang di {len(turun)} berkas; kencangkan dengan --update.{X}")
    print(f"{B}{sum(kini.values())} tulisan lama belum bersyarat di {len(kini)} berkas (batas {sum(dasar.values())}){X}")
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
