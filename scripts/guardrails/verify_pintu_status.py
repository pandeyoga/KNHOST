#!/usr/bin/env python3
"""INV-STATUS-01 — status dokumen hanya ditulis lewat pintunya, dan kamus status layar = kamus server.

KENAPA. Status dokumen dulu ditulis di ±90 tempat. Sebagian menyimpan riwayat, sebagian tidak (status pesanan dari kemajuan
gudang berganti tanpa jejak), sehingga linimasa, notifikasi, dan daftar kerja tidak bisa mengandalkan "kapan dokumen ini
berpindah dan oleh siapa". Pintunya `services/pintu_status.py`: menulis status dan mencatat kejadiannya (`doc_events`)
sekaligus.

APA YANG DIPERIKSA (statik, tanpa basis data):
  1. `db.<koleksi terdaftar>.update_one/update_many/find_one_and_update/bulk_write` yang `$set`-nya memuat status dokumen
     (langsung, lewat variabel, `finish_set(...)`, atau lewat isian pemanggil yang tidak terbaca) di luar pintu → dihitung
     per berkas; jumlahnya hanya boleh TURUN (`baselines/pintu_status.json`). Fungsi pembantu ikut dibaca, di berkas yang
     sama maupun yang diimpor: yang merakit `$set`-nya (`_tulisan_akhir(order)`), yang menyalin dokumen utuh
     (`{k: v for k, v in order.items() if k not in KECUALI}`), yang mengisi status di dokumen kiriman pemanggil, yang merakit
     daftar operasi `bulk_write`, dan yang menulis ke koleksi kiriman pemanggil (`db[koleksi]`).
  2. Nama koleksi pada setiap panggilan `pintu_status.tulis/ambil/tulis_banyak/ganti` ada di kamus (`KOLEKSI` atau
     `TANPA_KEJADIAN`), juga bila datang lewat parameter fungsi: nilai bawaannya dan semua pemanggil yang mengisinya
     diperiksa. Nama yang tidak terbaca = merah (dulu opname RFID gagal karena nama yang datang dari pemanggil).
  3. `frontend/src/utils/kamusStatus.json` = hasil `scripts/buat_kamus_status.py` (kamus server `doc_status_registry`).
  4. Yang mengganti tanggal atau pemegang di luar pintu lalu mencatatnya sendiri (`catat_tenggat`, dan tulisan rencana kirim yang memuat
     `rk.kepala(...)`) melakukannya di dalam `with sedang_ditulis(...)`. Tanpa itu jaring audit yang berjalan di sela tulisan dan catatannya
     menulis baris "tidak tercatat siapa" lebih dulu di mesin yang lambat.

Pakai: python scripts/guardrails/verify_pintu_status.py [--daftar] [--update] [--self-test]
"""
from __future__ import annotations

import ast
import collections
import functools
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT, B, G, Guard, R, X, Y  # noqa: E402

BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
import doc_status_registry as kamus  # noqa: E402

TULIS = {"update_one", "update_many", "find_one_and_update", "bulk_write", "replace_one"}
#: Pintunya sendiri + penulisan yang memang bukan perpindahan dokumen (seed awal dijalankan sebelum ada pemakai).
BUKAN = {"services/pintu_status.py", "services/doc_events.py"}
BASE = ROOT / "scripts" / "guardrails" / "baselines" / "pintu_status.json"
FIELD: Dict[str, str] = {m["koleksi"]: m["field"] for m in kamus.JENIS.values()}


def _nama_db(n: ast.AST) -> bool:
    return isinstance(n, ast.Name) and n.id in ("db", "_db", "database", "dbx", "target")


def _teks_konstan(tree: ast.Module) -> Dict[str, str]:
    return {t.id: n.value.value for n in tree.body
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
            for t in n.targets if isinstance(t, ast.Name)}


def _koleksi(n: ast.AST, konst: Dict[str, str]) -> str:
    """Nama koleksi yang ditulis: `db.x`, `db["x"]`, `db[KONSTANTA]`; "" bila bukan akses koleksi."""
    if isinstance(n, ast.Attribute) and _nama_db(n.value):
        return n.attr
    if isinstance(n, ast.Subscript) and _nama_db(n.value):
        s = n.slice
        if isinstance(s, ast.Constant):
            return str(s.value)
        return konst.get(ast.unparse(s), "")
    return ""


def _nama_panggilan(c: ast.Call) -> str:
    return c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")


@functools.lru_cache(maxsize=None)
def _urai(src: str) -> ast.Module:
    return ast.parse(src)


class Indeks:
    """Semua berkas yang diperiksa: fungsi menurut namanya dan panggilannya, untuk menelusuri tulisan status yang dirakit
    (atau ditulis) oleh fungsi pembantu, di berkas yang sama maupun berkas yang diimpornya."""

    def __init__(self, sumber: Dict[str, str]):
        self.sumber = sumber
        self._fungsi: Dict[str, Dict[str, ast.AST]] = {}
        self._impor: Dict[str, set] = {}
        self._ling: Dict[tuple, tuple] = {}
        self._baris: Dict[str, List[str]] = {}
        self._letak: Dict[str, List[str]] = collections.defaultdict(list)   # nama fungsi → berkas yang memuatnya
        for rel, src in sumber.items():
            for nama in set(re.findall(r"def (\w+)\(", src)):
                self._letak[nama].append(rel)

    def isi(self, rel: str, fn: ast.AST) -> str:
        """Teks satu fungsi."""
        if rel not in self._baris:
            self._baris[rel] = self.sumber[rel].splitlines()
        return "\n".join(self._baris[rel][fn.lineno - 1:fn.end_lineno])

    def fungsi(self, rel: str) -> Dict[str, ast.AST]:
        if rel not in self._fungsi:
            self._fungsi[rel] = {n.name: n for n in ast.walk(_urai(self.sumber[rel]))
                                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        return self._fungsi[rel]

    def _kenalan(self, rel: str) -> set:
        """Nama modul yang diimpor berkas ini."""
        if rel not in self._impor:
            self._impor[rel] = {bagian for n in ast.walk(_urai(self.sumber[rel])) if isinstance(n, (ast.Import, ast.ImportFrom))
                                for bagian in [a.name.rsplit(".", 1)[-1] for a in n.names]
                                + [(getattr(n, "module", "") or "").rsplit(".", 1)[-1]]}
        return self._impor[rel]

    def pembantu(self, rel: str, c: ast.AST) -> Optional[Tuple[str, ast.AST]]:
        """(berkas, fungsi) yang dipanggil `c`; None = bukan fungsi di berkas yang diperiksa."""
        if not isinstance(c, ast.Call):
            return None
        nama, dasar = _nama_panggilan(c), getattr(c.func, "value", None)
        if nama in self.fungsi(rel) and dasar is None:
            return rel, self.fungsi(rel)[nama]
        if not nama or (dasar is not None and not isinstance(dasar, ast.Name)):
            return None
        for lain in self._letak.get(nama, []):
            if lain != rel and lain.rsplit("/", 1)[-1][:-3] in self._kenalan(rel) and nama in self.fungsi(lain):
                return lain, self.fungsi(lain)[nama]
        return None

    def lingkungan(self, rel: str, fn: ast.AST, field: str) -> Tuple[Dict[str, list], set]:
        kunci = (rel, id(fn), field)
        if kunci not in self._ling:
            self._ling[kunci] = _lingkungan(fn, field)
            env, _param = self._ling[kunci]
            for c in ast.walk(fn):   # `_hitung_status(order)` yang mengisi `order["status"]`
                f = self.pembantu(rel, c) if isinstance(c, ast.Call) and any(isinstance(x, ast.Name) for x in c.args) else None
                if not f or f[1] is fn or f'"{field}"' not in self.isi(*f):
                    continue
                isi = _lingkungan(f[1], field)[0]
                for p in _parameter(f[1]):
                    a = _isi_parameter(c, f[1], p)
                    if isinstance(a, ast.Name) and any(x is True for x in isi.get(p, [])):
                        env[a.id].append(True)
        return self._ling[kunci]

    def pengisi(self, rel: str, fn: ast.AST, nama: str, dalam: int = 0) -> set:
        """Teks yang pernah diisikan pemanggil ke parameter `nama` (nama koleksi), paling dalam tiga tingkat."""
        out = {d.value for d in [_bawaan(fn).get(nama)] if isinstance(d, ast.Constant) and isinstance(d.value, str)}
        for lain, src in self.sumber.items():
            if fn.name + "(" not in src or (lain != rel and rel.rsplit("/", 1)[-1][:-3] not in self._kenalan(lain)):
                continue
            milik = None
            for c in ast.walk(_urai(src)):
                if not isinstance(c, ast.Call) or _nama_panggilan(c) != fn.name:
                    continue
                isi = _isi_parameter(c, fn, nama)
                milik = milik or _fungsi_pemilik(_urai(src))
                out |= self.teks(lain, milik.get(id(c)), isi, dalam + 1)
        return out

    def teks(self, rel: str, fn: Optional[ast.AST], n: Optional[ast.AST], dalam: int = 0) -> set:
        """Semua teks yang mungkin diisi ungkapan ini (untuk nama koleksi): konstanta, pilihan, isi daftar, parameter."""
        if n is None or dalam > 3:
            return set()
        if isinstance(n, ast.Constant):
            return {n.value} if isinstance(n.value, str) else set()
        if isinstance(n, ast.IfExp):
            return self.teks(rel, fn, n.body, dalam) | self.teks(rel, fn, n.orelse, dalam)
        if isinstance(n, (ast.Tuple, ast.List, ast.Set)):
            return set().union(*(self.teks(rel, fn, x, dalam) for x in n.elts)) if n.elts else set()
        if isinstance(n, ast.Name):
            konst = _teks_konstan(_urai(self.sumber[rel]))
            if n.id in konst:
                return {konst[n.id]}
            if fn is None:
                return set()
            isi = [x.value for x in ast.walk(fn) if isinstance(x, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == n.id for t in x.targets)]
            isi += [x.iter for x in ast.walk(fn) if isinstance(x, (ast.For, ast.AsyncFor)) and isinstance(x.target, ast.Name)
                    and x.target.id == n.id]
            out = set().union(*(self.teks(rel, fn, x, dalam + 1) for x in isi)) if isi else set()
            return out | (self.pengisi(rel, fn, n.id, dalam) if n.id in _parameter(fn) else set())
        return set()


def _parameter(fn: ast.AST) -> List[str]:
    return [x.arg for x in [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]]


def _bawaan(fn: ast.AST) -> Dict[str, ast.AST]:
    a = fn.args
    posisi = [*a.posonlyargs, *a.args]
    return {**{x.arg: d for x, d in zip(posisi[len(posisi) - len(a.defaults):], a.defaults)},
            **{x.arg: d for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None}}


def _lingkungan(fn: ast.AST, field: str) -> Tuple[Dict[str, list], set]:
    """Isi tiap variabel lokal (untuk menelusuri `$set` yang dirakit dulu) + parameter fungsi yang isinya tidak terbaca."""
    env: Dict[str, list] = collections.defaultdict(list)
    for n in ast.walk(fn):   # `"stage" in isi` / `isi["stage"]` → isian itu mengurus status
        if isinstance(n, ast.Compare) and isinstance(n.left, ast.Constant) and n.left.value == field:
            env["{sebut}"] += [c.id for c in n.comparators if isinstance(c, ast.Name)]
        elif isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and isinstance(n.slice, ast.Constant) \
                and n.slice.value == field:
            env["{sebut}"].append(n.value.id)
    a = fn.args
    param = {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs]} | ({a.kwarg.arg} if a.kwarg else set())
    for n in ast.walk(fn):
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                if isinstance(t, ast.Name):
                    env[t.id].append(n.value)
                elif isinstance(t, ast.Subscript):
                    kunci, dasar = [], t
                    while isinstance(dasar, ast.Subscript):
                        kunci.append(dasar.slice.value if isinstance(dasar.slice, ast.Constant) else None)
                        dasar = dasar.value
                    if isinstance(dasar, ast.Name) and kunci[::-1] in ([field], ["$set", field]):
                        env[dasar.id].append(True)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update":
            dasar = n.func.value
            while isinstance(dasar, ast.Subscript):
                dasar = dasar.value
            if isinstance(dasar, ast.Name):
                if any(k.arg == field for k in n.keywords):
                    env[dasar.id].append(True)
                env[dasar.id] += n.args
    return env, param


class Baca:
    """Menilai apakah sebuah ungkapan memuat kolom status, di dalam satu fungsi (`fn`) dan fungsi pembantu yang dipanggilnya."""

    def __init__(self, ind: Indeks, rel: str, fn: ast.AST, field: str, terisi: Optional[Dict[str, bool]] = None, tingkat: int = 0):
        self.ind, self.rel, self.fn, self.field, self.tingkat = ind, rel, fn, field, tingkat
        self.env, self.param = ind.lingkungan(rel, fn, field)
        self.terisi = terisi   # fungsi pembantu: parameter → apakah isian pemanggilnya memuat status

    def memuat(self, n, dalam=0) -> bool:
        if n is True:
            return True
        if n is None or dalam > 9:
            return False
        ulang = lambda x: self.memuat(x, dalam + 1)  # noqa: E731
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if k is None:
                    if ulang(v):
                        return True
                elif isinstance(k, ast.Constant) and (k.value == self.field or (k.value == "$set" and ulang(v))):
                    return True
            return False
        if isinstance(n, ast.Name):
            isi = self.env.get(n.id, [])
            if any(ulang(x) for x in isi if x is not n):
                return True
            if n.id in self.env.get("{sebut}", []) and any(isinstance(x, ast.DictComp) for x in isi):
                return True   # isian disalin dari data pemanggil dan fungsi ini mengurus statusnya
            if n.id not in self.param or isi:
                return False
            # isian dari pemanggil (`fields`, `**extra`) tidak terbaca di sini → anggap bisa memuat status
            return True if self.terisi is None else self.terisi.get(n.id, False)
        if isinstance(n, ast.List):   # pembaruan bertahap (pipeline)
            return any(ulang(x) for x in n.elts)
        if isinstance(n, ast.IfExp):
            return ulang(n.body) or ulang(n.orelse)
        if isinstance(n, ast.BoolOp):
            return any(ulang(v) for v in n.values)
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr):
            return ulang(n.left) or ulang(n.right)
        if isinstance(n, ast.Await):
            return ulang(n.value)
        if isinstance(n, ast.DictComp):
            return self._salinan(n, dalam)
        if isinstance(n, ast.Call):
            if _nama_panggilan(n) in ("finish_set", "dict"):
                return any(k.arg == self.field for k in n.keywords) or any(ulang(x) for x in n.args)
            return self._pembantu(n, dalam)
        return False

    def _pembantu(self, c: ast.Call, dalam: int) -> bool:
        """`$set` yang dirakit fungsi lain (`_tulisan_akhir(order)`): dinilai dari yang dikembalikannya."""
        f = self.ind.pembantu(self.rel, c) if self.tingkat < 3 else None
        if not f or f[1] is self.fn:
            return False
        terisi = {}
        for p in _parameter(f[1]):
            a = _isi_parameter(c, f[1], p)
            terisi[p] = self.memuat(a, dalam + 1)
        anak = Baca(self.ind, f[0], f[1], self.field, terisi, self.tingkat + 1)
        milik = _fungsi_pemilik(f[1])
        return any(anak.memuat(r.value) for r in ast.walk(f[1])
                   if isinstance(r, ast.Return) and milik.get(id(r)) in (None, f[1]))

    def _salinan(self, n: ast.DictComp, dalam: int) -> bool:
        """`{k: v for k, v in dok.items() if k not in KECUALI}`: menyalin status kecuali saringannya menolaknya."""
        g = n.generators[0]
        kunci = g.target.elts[0] if isinstance(g.target, ast.Tuple) and g.target.elts else g.target
        if not isinstance(kunci, ast.Name) or not isinstance(n.key, ast.Name) or n.key.id != kunci.id:
            return False
        if any(self._lolos(x, kunci.id) is False for x in g.ifs):
            return False
        if isinstance(g.iter, ast.Call) and isinstance(g.iter.func, ast.Attribute) and g.iter.func.attr == "items":
            return self.memuat(g.iter.func.value, dalam + 1)
        isi = self._anggota(g.iter)
        return isi is not None and self.field in isi

    def _lolos(self, n: ast.AST, kunci: str) -> Optional[bool]:
        """Apakah kolom status lolos saringan ini; None = tidak bisa dipastikan."""
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            x = self._lolos(n.operand, kunci)
            return None if x is None else not x
        if isinstance(n, ast.BoolOp):
            xs = [self._lolos(v, kunci) for v in n.values]
            tentu = False if isinstance(n.op, ast.And) else True
            return tentu if tentu in xs else None if None in xs else not tentu
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(n.left, ast.Name) and n.left.id == kunci:
            isi = self._anggota(n.comparators[0]) if isinstance(n.ops[0], (ast.In, ast.NotIn)) else \
                {n.comparators[0].value} if isinstance(n.comparators[0], ast.Constant) else None
            if isi is None:
                return None
            return (self.field in isi) == isinstance(n.ops[0], (ast.In, ast.Eq))
        return None

    def _anggota(self, n: ast.AST, dalam: int = 0) -> Optional[set]:
        """Isi daftar nama kolom: ditulis langsung, atau lewat konstanta berkas ini; None = tidak terbaca."""
        if isinstance(n, (ast.Tuple, ast.List, ast.Set)):
            out = set()
            for x in n.elts:
                sub = self._anggota(x.value, dalam + 1) if isinstance(x, ast.Starred) else None
                out |= sub or ({x.value} if isinstance(x, ast.Constant) else set())
            return out
        if isinstance(n, ast.Dict):
            return {k.value for k in n.keys if isinstance(k, ast.Constant)}
        if isinstance(n, ast.IfExp):
            return (self._anggota(n.body, dalam + 1) or set()) | (self._anggota(n.orelse, dalam + 1) or set())
        if isinstance(n, ast.Call) and _nama_panggilan(n) in ("set", "frozenset", "tuple", "list") and n.args:
            return self._anggota(n.args[0], dalam + 1)
        if isinstance(n, ast.Name) and dalam < 4:
            for x in [*self.env.get(n.id, []), *(y.value for y in _urai(self.ind.sumber[self.rel]).body
                                                 if isinstance(y, (ast.Assign, ast.AnnAssign)) and y.value is not None
                                                 and any(isinstance(t, ast.Name) and t.id == n.id for t in
                                                         (y.targets if isinstance(y, ast.Assign) else [y.target])))]:
                if x is not True:
                    isi = self._anggota(x, dalam + 1)
                    if isi is not None:
                        return isi
        return None

    def daftar_operasi(self, n: ast.AST) -> bool:
        """`bulk_write(ops)`: status disebut di fungsi ini atau di fungsi pembantu yang merakit operasinya."""
        cari, lihat = f'"{self.field}"', [(self.rel, self.fn)]
        for x in [n, *(self.env.get(n.id, []) if isinstance(n, ast.Name) else [])]:
            lihat += [f for c in (ast.walk(x) if isinstance(x, ast.AST) else []) for f in [self.ind.pembantu(self.rel, c)] if f]
        if isinstance(n, ast.Name):   # `ops.append(_satu(x))`, `ops += _banyak(x)`
            for c in ast.walk(self.fn):
                isi = c.args if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr in ("append", "extend") \
                    and isinstance(c.func.value, ast.Name) and c.func.value.id == n.id else \
                    [c.value] if isinstance(c, ast.AugAssign) and isinstance(c.target, ast.Name) and c.target.id == n.id else []
                lihat += [f for a in isi for x in ast.walk(a) for f in [self.ind.pembantu(self.rel, x)] if f]
        return any(cari in self.ind.isi(*f) for f in lihat)


def _koleksi_mungkin(n: ast.AST, ind: Indeks, rel: str, fn: ast.AST, konst: Dict[str, str]) -> set:
    """Koleksi terdaftar yang mungkin ditulis `n`: langsung, lewat variabel (`kol = db.x`), atau lewat parameter yang diisi
    pemanggilnya (`async def _simpan(koleksi, …)`)."""
    langsung = _koleksi(n, konst)
    if langsung:
        return {langsung} & set(FIELD)
    if isinstance(n, ast.Name):
        return {k for x in ast.walk(fn) if isinstance(x, ast.Assign) and any(isinstance(t, ast.Name) and t.id == n.id for t in x.targets)
                for k in [_koleksi(x.value, konst)] if k in FIELD}
    if isinstance(n, ast.Subscript) and _nama_db(n.value) and isinstance(n.slice, ast.Name):
        return ind.teks(rel, fn, n.slice) & set(FIELD)
    return set()


def periksa_sumber(src: str, rel: str = "services/uji.py", ind: Optional[Indeks] = None) -> List[Tuple[int, str, str]]:
    """[(baris, fungsi, koleksi)] tulisan status di luar pintu pada satu berkas."""
    ind = ind or Indeks({rel: src})
    tree = _urai(src)
    konst, out = _teks_konstan(tree), []
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        dalam = [x for n in ast.walk(fn) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n is not fn
                 for x in ast.walk(n)]
        milik_anak = {id(x) for x in dalam}
        for c in ast.walk(fn):
            if id(c) in milik_anak or not (isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
                                           and c.func.attr in TULIS):
                continue
            for kol in sorted(_koleksi_mungkin(c.func.value, ind, rel, fn, konst)):
                baca = Baca(ind, rel, fn, FIELD[kol])
                if c.func.attr == "bulk_write":
                    kena = baca.daftar_operasi(c.args[0]) if c.args else True
                else:
                    ubah = c.args[1] if len(c.args) > 1 else next((k.value for k in c.keywords if k.arg == "update"), None)
                    kena = baca.memuat(ubah)
                if kena:
                    out.append((c.lineno, fn.name, kol))
    return out


def semua() -> Dict[str, List[Tuple[int, str, str]]]:
    sumber = _berkas_backend()
    ind, out = Indeks(sumber), {}
    for rel, src in sumber.items():
        hasil = periksa_sumber(src, rel, ind)
        if hasil:
            out[rel] = hasil
    return out


# ─── Nama koleksi yang diberikan ke pintu ───────────────────────────────────────────────────────────────────────────
PINTU = {"tulis", "ambil", "tulis_banyak", "ganti"}


def _berkas_backend() -> Dict[str, str]:
    return {f"{sub}/{f.name}": f.read_text(encoding="utf-8") for sub in ("routers", "services")
            for f in sorted((BACKEND / sub).glob("*.py")) if f"{sub}/{f.name}" not in BUKAN}


def tanpa_tanda(src: str) -> List[Tuple[int, str]]:
    """Butir 4: (baris, nama panggilan) yang tidak berada di dalam `with sedang_ditulis(...)`."""
    pohon, aman, out = _urai(src), set(), []
    for w in ast.walk(pohon):
        if isinstance(w, (ast.With, ast.AsyncWith)) and any(isinstance(i.context_expr, ast.Call) and _nama_panggilan(i.context_expr) == "sedang_ditulis" for i in w.items):
            aman |= {id(x) for x in ast.walk(w)}
    for c in ast.walk(pohon):
        if isinstance(c, ast.Call) and id(c) not in aman:
            nama = _nama_panggilan(c)
            if nama == "catat_tenggat" or (nama in TULIS | {"simpan_pesanan"} and any(isinstance(x, ast.Call) and _nama_panggilan(x) == "kepala" for x in ast.walk(c))):
                out.append((c.lineno, nama))
    return out


def _fungsi_pemilik(tree: ast.Module) -> Dict[int, ast.AST]:
    """id(simpul) → fungsi terdalam yang memuatnya."""
    milik: Dict[int, ast.AST] = {}
    for fn in ast.walk(tree):   # berurutan dari luar ke dalam: yang terdalam menimpa
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            milik.update({id(x): fn for x in ast.walk(fn) if x is not fn})
    return milik


def _isi_parameter(c: ast.Call, fn: ast.AST, nama: str) -> Optional[ast.AST]:
    """Isian parameter `nama` pada panggilan `c` ke `fn`; None = memakai nilai bawaan."""
    kata = next((k.value for k in c.keywords if k.arg == nama), None)
    if kata is not None:
        return kata
    posisi = [a.arg for a in [*fn.args.posonlyargs, *fn.args.args]]
    if nama not in posisi:
        return None
    i = posisi.index(nama) - (1 if posisi[:1] in (["self"], ["cls"]) else 0)
    return c.args[i] if i < len(c.args) else None


def koleksi_pintu(sumber: Optional[Dict[str, str]] = None) -> Tuple[List[Tuple[str, int, str]], List[str]]:
    """Semua (berkas, baris, koleksi) yang diberikan ke pintu status + daftar pelanggarannya."""
    sumber = _berkas_backend() if sumber is None else sumber
    pohon: Dict[str, ast.Module] = {}
    konst: Dict[str, Dict[str, str]] = {}
    kenal = set(kamus.KOLEKSI) | set(kamus.TANPA_KEJADIAN)
    ketemu: List[Tuple[str, int, str]] = []
    salah: List[str] = []

    def memuat(kata: str) -> List[Tuple[str, ast.Module]]:
        """Berkas yang menyebut `kata`, diuraikan sekali saja."""
        for rel, src in sumber.items():
            if kata in src and rel not in pohon:
                pohon[rel] = _urai(src)
                konst[rel] = _teks_konstan(pohon[rel])
        return [(rel, pohon[rel]) for rel, src in sumber.items() if kata in src]

    def nilai(rel: str, n: Optional[ast.AST], pemilik: Optional[ast.AST], baris: int, dalam: int = 0) -> None:
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            teks = n.value
        elif isinstance(n, ast.Name) and n.id in konst[rel]:
            teks = konst[rel][n.id]
        elif isinstance(n, ast.Name) and pemilik is not None and dalam < 4 and \
                n.id in {a.arg for a in [*pemilik.args.posonlyargs, *pemilik.args.args, *pemilik.args.kwonlyargs]}:
            lewat_parameter(rel, pemilik, n.id, baris, dalam)
            return
        else:
            salah.append(f"backend/{rel}:{baris} nama koleksi `{ast.unparse(n) if n is not None else '?'}` untuk pintu status "
                         "tidak terbaca. Tulis namanya langsung atau lewat konstanta.")
            return
        ketemu.append((rel, baris, teks))
        if teks not in kenal:
            salah.append(f"backend/{rel}:{baris} koleksi `{teks}` tidak ada di `doc_status_registry` (KOLEKSI atau TANPA_KEJADIAN).")

    def lewat_parameter(rel: str, fn: ast.AST, nama: str, baris: int, dalam: int) -> None:
        a = fn.args
        posisi = [*a.posonlyargs, *a.args]
        bawaan = {x.arg: d for x, d in zip(posisi[len(posisi) - len(a.defaults):], a.defaults)}
        bawaan.update({x.arg: d for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None})
        if nama in bawaan:
            nilai(rel, bawaan[nama], None, fn.lineno)
        for lain, t in memuat(fn.name + "("):
            milik = None
            for c in ast.walk(t):
                if not isinstance(c, ast.Call) or _nama_panggilan(c) != fn.name:
                    continue
                isi = _isi_parameter(c, fn, nama)
                if isi is None:
                    continue   # memakai nilai bawaan, atau fungsi lain yang kebetulan senama
                milik = milik or _fungsi_pemilik(t)
                if lain != rel and not any(k.arg == nama for k in c.keywords) and not _kenal_modul(t, rel):
                    continue
                nilai(lain, isi, milik.get(id(c)), c.lineno, dalam + 1)

    for rel, t in memuat("pintu"):
        milik = None
        for c in ast.walk(t):
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr in PINTU \
                    and isinstance(c.func.value, ast.Name) and c.func.value.id in ("pintu_status", "pintu"):
                milik = milik or _fungsi_pemilik(t)
                nilai(rel, c.args[0] if c.args else next((k.value for k in c.keywords if k.arg == "koleksi"), None),
                      milik.get(id(c)), c.lineno)
    return ketemu, sorted(set(salah))


def _kenal_modul(tree: ast.Module, rel: str) -> bool:
    """True bila berkas ini mengimpor modul `rel` (panggilan berposisi ke fungsi senama di modul lain diabaikan)."""
    modul = rel.rsplit("/", 1)[-1][:-3]
    return any(modul in ([a.name.rsplit(".", 1)[-1] for a in n.names] + [(getattr(n, "module", "") or "").rsplit(".", 1)[-1]])
               for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)))


def self_test() -> int:
    P = "async def f(x, isi, **lagi):\n    "
    SALIN = ('LEWATI = ("id", "refs")\ndef _isi(o):\n    return {{k: v for k, v in o.items() if k {}}}\n'
             'def _akhir(o, n):\n    u: dict = {{"$set": _isi(o), "$unset": {{"kunci": ""}}}}\n    return u\n')
    TULISAN = ('async def f(x):\n    order = await ambil(x)\n    order["status"] = "in_process"\n'
               '    await db.makloon_orders.update_one({"id": x}, _akhir(order, 0))')
    kasus = [
        ("$set status langsung → merah", P + 'await db.sales_orders.update_one({"id": x}, {"$set": {"status": "done"}})', 1),
        ("tanpa status → hijau", P + 'await db.sales_orders.update_one({"id": x}, {"$set": {"note": "a"}})', 0),
        ("status di saringan saja → hijau",
         P + 'await db.sales_orders.update_one({"id": x, "status": "done"}, {"$set": {"note": "a"}})', 0),
        ("dirakit di variabel → merah",
         P + 'u = {"note": 1}\n    u["status"] = "done"\n    await db.purchase_orders.update_one({"id": x}, {"$set": u})', 1),
        ("lewat finish_set → merah",
         P + 'await db.ar_receipts.update_one({"id": x}, saga.finish_set({"status": "void"}))', 1),
        ("isian pemanggil → merah", P + 'await db.makloon_orders.update_one({"id": x}, {"$set": {**isi, "a": 1}})', 1),
        ("kata kunci bebas → merah", P + 'await db.md_samples.update_one({"id": x}, {"$set": lagi})', 1),
        ("salinan isian yang mengurus tahap → merah",
         P + 'u = {k: v for k, v in isi.items()}\n    if "stage" in u:\n        pass\n'
             '    await db.crm_leads.update_one({"id": x}, {"$set": u})', 1),
        ("koleksi lain → hijau", P + 'await db.customers.update_one({"id": x}, {"$set": {"status": "active"}})', 0),
        ("koleksi lewat konstanta → merah",
         'KOL = "visit_plans"\n' + P + 'await db[KOL].update_one({"id": x}, {"$set": {"status": "batal"}})', 1),
        ("prospek: tahap = statusnya → merah", P + 'await db.crm_leads.update_one({"id": x}, {"$set": {"stage": "won"}})', 1),
        ("lewat pintu → hijau", P + 'await pintu.tulis("sales_orders", {"id": x}, {"$set": {"status": "done"}})', 0),
        ("dokumen diganti utuh → merah", P + 'await db.makloon_orders.replace_one({"id": x}, isi)', 1),
        # Fungsi pembantu. Bentuk pertama = tulisan akhir makloon yang dulu lolos (lima tempat).
        ("pembantu menyalin dokumen kecuali beberapa kolom → merah", SALIN.format("not in LEWATI") + TULISAN, 1),
        ("pembantu menyalin dokumen kecuali status → hijau", SALIN.format('not in ("id", "status")') + TULISAN, 0),
        ("pembantu menyalin kolom tertentu tanpa status → hijau", SALIN.format('in ("note", "refs")') + TULISAN, 0),
        ("status diisi pembantu, dokumennya disalin pembantu lain → merah",
         SALIN.format("not in LEWATI") + 'def hitung(o):\n    o["status"] = "completed"\n'
         + TULISAN.replace('order["status"] = "in_process"', "hitung(order)"), 1),
        ("pembantu merakit `$set` berstatus → merah",
         'def _isi(a):\n    return {"$set": {"status": "done", "note": a}}\n' + P
         + 'await db.sales_orders.update_one({"id": x}, _isi(x))', 1),
        ("pembantu merakit `$set` tanpa status → hijau",
         'def _isi(a):\n    return {"$set": {"note": a}}\n' + P + 'await db.sales_orders.update_one({"id": x}, _isi(x))', 0),
        ("isian berstatus diteruskan lewat pembantu → merah",
         'def _bungkus(u):\n    return {"$set": u}\n' + P + 'await db.sales_orders.update_one({"id": x}, _bungkus({"status": 1}))', 1),
        ("isian tanpa status diteruskan lewat pembantu → hijau",
         'def _bungkus(u):\n    return {"$set": u}\n' + P + 'await db.sales_orders.update_one({"id": x}, _bungkus({"note": 1}))', 0),
        ("daftar operasi dirakit pembantu → merah",
         'def _op(a):\n    return UpdateOne({"id": a}, {"$set": {"status": "done"}})\n' + P
         + 'ops = [_op(a) for a in x]\n    await db.sales_orders.bulk_write(ops)', 1),
        ("daftar operasi ditambah satu-satu lewat pembantu → merah",
         'def _op(a):\n    return UpdateOne({"id": a}, {"$set": {"status": "done"}})\n' + P
         + 'ops = []\n    for a in x:\n        ops.append(_op(a))\n    await db.sales_orders.bulk_write(ops)', 1),
        ("daftar operasi tanpa status → hijau",
         'def _op(a):\n    return UpdateOne({"id": a}, {"$set": {"note": 1}})\n' + P
         + 'ops = [_op(a) for a in x]\n    await db.sales_orders.bulk_write(ops)', 0),
        ("pembantu menulis ke koleksi kiriman pemanggil → merah",
         'async def simpan(kol, i, u):\n    await db[kol].update_one({"id": i}, {"$set": {"status": u}})\n' + P
         + 'await simpan("sales_orders", x, 1)', 1),
        ("pembantu menulis ke koleksi kiriman, bukan surat → hijau",
         'async def simpan(kol, i, u):\n    await db[kol].update_one({"id": i}, {"$set": {"status": u}})\n' + P
         + 'await simpan("customers", x, 1)', 0),
        ("koleksi disimpan di variabel → merah",
         P + 'kol = db.sales_orders\n    await kol.update_one({"id": x}, {"$set": {"status": "done"}})', 1),
    ]
    gagal = 0
    for nama, src, harap in kasus:
        dapat = len(periksa_sumber(src))
        gagal += dapat != harap
        print(f"  [{G + 'PASS' + X if dapat == harap else R + 'FAIL' + X}] {nama} (harap={harap}, dapat={dapat})")
    lintas = {"services/a.py": "from services.b import rakit\nasync def f(x):\n    await db.sales_orders.update_one({}, rakit(x))\n",
              "services/b.py": 'def rakit(x):\n    return {"$set": {"status": x}}\n'}
    dapat = len(periksa_sumber(lintas["services/a.py"], "services/a.py", Indeks(lintas)))
    gagal += dapat != 1
    print(f"  [{G + 'PASS' + X if dapat == 1 else R + 'FAIL' + X}] pembantu dari berkas lain → merah (harap=1, dapat={dapat})")
    T = 'async def g(kol="sales_orders"):\n    await pintu_status.tulis(kol, {}, {})\n'
    for nama, src, harap in [
        ("pintu: koleksi terdaftar → hijau", 'async def f():\n    await pintu_status.tulis("sales_orders", {}, {})', 0),
        ("pintu: koleksi asing → merah", 'async def f():\n    await pintu_status.ambil("rfid_x", {}, {})', 1),
        ("pintu: ganti utuh, koleksi asing → merah", 'async def f():\n    await pintu_status.ganti("rfid_x", {}, {})', 1),
        ("pintu: parameter berbawaan benar → hijau", T, 0),
        ("pintu: parameter diisi nama asing → merah", T + 'async def f():\n    await g(kol="rfid_x")', 1),
        ("pintu: parameter diteruskan dua tingkat → merah",
         T + 'async def h(k):\n    await g(kol=k)\nasync def f():\n    await h("rfid_x")', 1),
        ("pintu: nama dari data → merah", 'async def f(d):\n    await pintu_status.tulis(d["k"], {}, {})', 1),
        ("pintu: tanpa kejadian yang terdaftar → hijau", T + 'async def f():\n    await g(kol="rfid_verify_sessions")', 0),
    ]:
        dapat = len(koleksi_pintu({"services/uji.py": src})[1])
        gagal += dapat != harap
        print(f"  [{G + 'PASS' + X if dapat == harap else R + 'FAIL' + X}] {nama} (harap={harap}, dapat={dapat})")
    TANDA = '    with sedang_ditulis("sales_orders", {"id": i}):\n    '
    for nama, src, harap in [
        ("tanda: tenggat dicatat di luar tanda → merah", "async def f(i):\n    await catat_tenggat('sales_orders', a, b, c)", 1),
        ("tanda: tenggat dicatat di dalam tanda → hijau", f"async def f(i):\n{TANDA}    await catat_tenggat('sales_orders', a, b, c)", 0),
        ("tanda: tanggal rencana ditulis di luar tanda → merah", "async def f(i):\n    await ap.simpan_pesanan({}, {'$set': {**rk.kepala(r)}})", 1),
        ("tanda: menghitung calonnya saja → hijau", "async def f(i):\n    calon = {**order, **rk.kepala(r)}", 0),
    ]:
        dapat = len(tanpa_tanda(src))
        gagal += dapat != harap
        print(f"  [{G + 'PASS' + X if dapat == harap else R + 'FAIL' + X}] {nama} (harap={harap}, dapat={dapat})")
    print((R + "SELF-TEST MERAH" if gagal else G + "SELF-TEST HIJAU") + X)
    return gagal


def main() -> int:
    kini = semua()
    jumlah = {k: len(v) for k, v in kini.items()}
    if "--daftar" in sys.argv:
        for rel, xs in kini.items():
            for baris, fn, kol in xs:
                print(f"{rel}:{baris} {fn} → {kol}")
    lama = json.loads(BASE.read_text(encoding="utf-8")) if BASE.exists() else {"files": {}}
    dasar: Dict[str, int] = lama.get("files", {})
    if "--update" in sys.argv or "--init" in sys.argv:
        baru = jumlah if "--init" in sys.argv else {k: min(v, jumlah.get(k, 0)) for k, v in dasar.items() if jumlah.get(k)}
        BASE.write_text(json.dumps({"_catatan": "INV-STATUS-01 — tulisan status di luar pintu per berkas; hanya boleh turun.",
                                    "files": dict(sorted(baru.items()))}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"baseline: {sum(baru.values())} tulisan di {len(baru)} berkas")
        return 0
    g = Guard("INV-STATUS-01", "status dokumen ditulis lewat pintunya; kamus status layar = kamus server")
    for rel, n in sorted(jumlah.items()):
        g.bump()
        if n > dasar.get(rel, 0):
            for baris, fn, kol in kini[rel]:
                g.add(f"backend/{rel}:{baris} `{fn}` menulis status `{kol}` di luar pintu ({n}, batas {dasar.get(rel, 0)}). "
                      f"Pakai `pintu_status.tulis(\"{kol}\", saring, ubah, …)` supaya kejadiannya tercatat.")
    turun = {k: (v, jumlah.get(k, 0)) for k, v in dasar.items() if jumlah.get(k, 0) < v}
    if turun:
        print(f"{Y}  turun dari garis dasar (jalankan --update): "
              + ", ".join(f"{k} {a}→{b}" for k, (a, b) in turun.items()) + X)
    print(f"{B}  tulisan status di luar pintu: {sum(jumlah.values())} (garis dasar {sum(dasar.values())}){X}")
    panggilan, salah = koleksi_pintu()
    g.bump(len(panggilan))
    for pesan in salah:
        g.add(pesan)
    for rel, src in _berkas_backend().items():
        for baris, nama in tanpa_tanda(src) if "catat_tenggat" in src or "kepala(" in src else []:
            g.add(f"backend/{rel}:{baris} `{nama}` mengganti atau mencatat tanggal dokumen di luar `with sedang_ditulis(...)`: di mesin lambat "
                  "riwayatnya mendapat baris \"tidak tercatat siapa\". Bungkus tulisan dan catatannya bersama.")
    print(f"{B}  nama koleksi yang diberikan ke pintu: {len(panggilan)} panggilan, {len({k for *_x, k in panggilan})} koleksi{X}")
    g.bump()
    sys.path.insert(0, str(ROOT / "scripts"))
    import buat_kamus_status as bks
    if not bks.BERKAS.exists() or bks.BERKAS.read_text(encoding="utf-8") != bks.isi():
        g.add("frontend/src/utils/kamusStatus.json tidak sama dengan kamus server — jalankan `python scripts/buat_kamus_status.py`.")
    return g.finish()


if __name__ == "__main__":
    sys.exit(1 if self_test() else 0) if "--self-test" in sys.argv else sys.exit(main())
