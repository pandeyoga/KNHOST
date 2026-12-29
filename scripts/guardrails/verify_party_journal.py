#!/usr/bin/env python3
"""INV-PIHAK-01 (G6-D, kartu pihak Bagian 4 E8) — setiap jenis jurnal otomatis TERKLASIFIKASI di pemeta pihak.

Pintu posting (`gl_service._insert_entry`) mencap ID pihak per baris akun piutang/hutang/uang muka/titipan lewat SATU
pemeta (`backend/services/party_resolver.py`). Jenis jurnal yang tidak dikenal pemeta menulis akun pihak tanpa ID pihak
(`party_status: belum`) — terlihat di cek harian, dan GAGAL bila PT memilih `gl.pihak_wajib_akun_kontrol` = tolak. Penjaga
ini memastikan paket berikut tidak menambah jenis jurnal tanpa memutuskan pihaknya.

Statik (`ast`, tanpa mengimpor aplikasi):
  [1] setiap `source_type` di panggilan pintu posting — `_insert_entry`, `post_paired_entry`, `post_twin`,
      `_reverse_once`, `_reverse_once_ex`, `post_durable`, `preflight_entry`, `reverse_document`, DAN setiap fungsi yang
      meneruskan parameter jenisnya ke pintu itu (pembungkus, ditutup transitif: `twin_je`, `_post_opening`, …) — di
      `backend/**/*.py` (bukan berkas uji) punya kelas di `party_resolver.KLASIFIKASI` (jenis `…_reversal` / `…_void`
      ikut kelas jenis asalnya). Argumen kata kunci atau posisional; nilai harfiah, konstanta modul, konstanta modul
      lain (`gl.SOURCE_*`), f-string, percabangan, unpack tuple, dan nilai kembali fungsi pembantu proyek diselesaikan;
  [2] jenis berkelas `pelanggan` / `kas` / `kasus` dikenal pemeta pelanggan, dan `pemasok` / `kas` / `kasus` dikenal
      pemeta pemasok: kunci tabel pemeta (`_LEWAT_PESANAN`, `_LEWAT_DOKUMEN`, `_LEWAT_DOKUMEN_PEMASOK`,
      `_LEWAT_LANGKAH_MAKLOON`), perbandingan `st == "…"` / `st in (…)` di `_sumber_pelanggan_dokumen` /
      `_sumber_pemasok_dokumen`, atau daftar `PELANGGAN_LEWAT_REF` / `PEMASOK_LEWAT_REF`;
      jenis berkelas `karyawan` dikenal `sumber_karyawan`;
  [3] lokasi yang dibaca penjaga (KLASIFIKASI, tiga fungsi pemeta) masih ada — penjaga tidak boleh buta diam-diam;
  [4] (putaran 1, gagal-tertutup) `source_type` yang tidak bisa dipastikan statik dan bukan parameter jenis yang
      diteruskan = merah "perlu ditinjau", kecuali `berkas:fungsi`-nya terdaftar di `DITINJAU` beralasan;
  [5] entri `DITINJAU` yang tidak lagi cocok = merah (daftar tetap jujur).

Pakai:  python3 scripts/guardrails/verify_party_journal.py
        python3 scripts/guardrails/verify_party_journal.py --akar <folder>   # pindai folder lain (uji)
        python3 scripts/guardrails/verify_party_journal.py --self-test
"""
from __future__ import annotations

import ast
import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, X  # noqa: E402

INV = "INV-PIHAK-01"
PEMETA = BACKEND / "services" / "party_resolver.py"
FUNGSI_POSTING = {"_insert_entry", "post_paired_entry", "post_twin", "_reverse_once", "_reverse_once_ex",
                  "post_durable", "preflight_entry", "reverse_document"}
#: Nilai `source_type` yang bukan jenis jurnal (pemeriksaan periode tanpa sisip).
BUKAN_JENIS = {"preflight"}
AKHIRAN_PEMBALIK = ("_reversal", "_void")
PERLU_PELANGGAN = {"pelanggan", "kas", "kasus"}
PERLU_PEMASOK = {"pemasok", "kas", "kasus"}
PERLU_KARYAWAN = {"karyawan"}


#: Posisi argumen `source_type` pintu dasar bila definisinya tidak ada di folder yang dipindai (uji `--akar`).
POSISI_BAWAAN = {"reverse_document": 0}
#: Parameter yang dianggap "jenis jurnal yang diteruskan" bila nilai `source_type` bergantung pada parameter fungsi
#: penutup (nama memuat `source`, atau salah satu nama ini). Ketergantungan pada parameter lain (mis. `doc`, `order`)
#: tidak menjadikan fungsi itu pembungkus — nilainya = tak terselesaikan [4].
NAMA_PARAM_JENIS = ("st", "jenis", "sumber", "rev_type", "jenis_jurnal")
#: Lokasi `berkas:fungsi` yang `source_type`-nya SENGAJA tidak bisa dipastikan statik — wajib beralasan. Fail-closed:
#: lokasi tak terselesaikan lain = merah [4]; entri yang tidak lagi dipakai = merah [5].
DITINJAU: Dict[str, str] = {
    "services/pembatalan.py:_jalankan": (
        "pembalik `…_reversal` dari jurnal milik dokumen yang disebut tiap `Jenis` (PP-41): `interco_settlement`, `interco_loan`, `interco_loan_repayment`, "
        "`interco_incentive_charge_settlement`, `fixed_asset_transfer_settlement`, `fixed_asset_acquisition`, `petty_cash_settlement`; "
        "semuanya terklasifikasi dan jenis `…_reversal` ikut kelas jenis asalnya"),
    "services/gl_service.py:reverse_order_journals": (
        "jenis pembalik `{jenis jurnal yang dibaca}_reversal`; kueri pemanggil membatasinya ke `sales_order`, "
        "`sales_cogs`, `shipment_revenue`, `shipment_cogs`, `advance_reclass` — semuanya terklasifikasi dan jenis "
        "`…_reversal` ikut kelas jenis asalnya"),
}
KEDALAMAN = 8
_TAK: Tuple[Set[str], Set[str], bool] = (set(), set(), True)


def _berkas_uji(rel: str) -> bool:
    bagian = rel.split("/")
    return any(b.startswith("tests") for b in bagian[:-1]) or bagian[-1].startswith("test_") \
        or bagian[-1] in ("conftest.py",)


def _konstanta_modul(tree: ast.Module) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = n.value.value
    return out


def _nama_modul(rel: str) -> str:
    bagian = rel[:-3].split("/")
    if bagian[-1] == "__init__":
        bagian = bagian[:-1]
    return ".".join(bagian)


def _relatif(modul: str, nama: str, level: int) -> str:
    if not level:
        return nama
    bagian = modul.split(".")[:-level]
    return ".".join([*bagian, nama] if nama else bagian)


def _penugasan(fn: ast.AST) -> Dict[str, List[Tuple[ast.AST, object]]]:
    """{nama lokal: [(ekspresi, indeks)]} — indeks None (utuh), k (unpack tuple), ("iter", k|None) (variabel loop)."""
    out: Dict[str, List[Tuple[ast.AST, object]]] = {}

    def tambah(t: ast.AST, v: ast.AST, i: object) -> None:
        if isinstance(t, ast.Name):
            out.setdefault(t.id, []).append((v, i))
        elif isinstance(t, (ast.Tuple, ast.List)):
            if i is None and isinstance(v, (ast.Tuple, ast.List)) and len(v.elts) == len(t.elts):
                for tt, vv in zip(t.elts, v.elts):
                    tambah(tt, vv, None)
            else:
                for k, tt in enumerate(t.elts):
                    if isinstance(tt, ast.Name):
                        out.setdefault(tt.id, []).append(
                            (v, ("iter", k) if isinstance(i, tuple) else k))
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                tambah(t, n.value, None)
        elif isinstance(n, (ast.AnnAssign, ast.AugAssign)) and n.value is not None and isinstance(n.target, ast.Name):
            out.setdefault(n.target.id, []).append((n.value, None))
        elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
            tambah(n.target, n.iter, ("iter", None))
        elif isinstance(n, ast.NamedExpr) and isinstance(n.target, ast.Name):
            out.setdefault(n.target.id, []).append((n.value, None))
    return out


class _Fungsi:
    def __init__(self, modul: str, node: ast.AST) -> None:
        a = node.args
        self.modul, self.nama, self.node = modul, node.name, node
        self.posisi = [x.arg for x in (*a.posonlyargs, *a.args)]
        self.semua = set(self.posisi) | {x.arg for x in a.kwonlyargs}
        for x in (a.vararg, a.kwarg):
            if x is not None:
                self.semua.add(x.arg)
        self.bawaan: Dict[str, ast.AST] = dict(zip(self.posisi[len(self.posisi) - len(a.defaults):], a.defaults))
        self.bawaan.update({x.arg: d for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None})
        self.lokal = _penugasan(node)
        self.kembali = [n.value for n in ast.walk(node) if isinstance(n, ast.Return) and n.value is not None]


class _Modul:
    def __init__(self, rel: str, tree: ast.Module) -> None:
        self.rel, self.nama, self.tree = rel, _nama_modul(rel), tree
        self.konst = _konstanta_modul(tree)
        self.per_node: Dict[int, _Fungsi] = {}
        self.fungsi: Dict[str, _Fungsi] = {}
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                f = _Fungsi(self.nama, n)
                self.per_node[id(n)] = f
                self.fungsi.setdefault(n.name, f)
        self.alias: Dict[str, str] = {}                 # nama lokal → modul (`from services import x as y`)
        self.impor: Dict[str, Tuple[str, str]] = {}     # nama lokal → (modul, nama) (`from services.x import f`)
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                basis = _relatif(self.nama, n.module or "", n.level or 0)
                for a in n.names:
                    lokal = a.asname or a.name
                    self.alias.setdefault(lokal, f"{basis}.{a.name}" if basis else a.name)
                    self.impor.setdefault(lokal, (basis, a.name))
            elif isinstance(n, ast.Import):
                for a in n.names:
                    self.alias.setdefault(a.asname or a.name, a.name)
        self.panggilan: List[Tuple[ast.Call, Optional[_Fungsi]]] = []

        def kunjungi(node: ast.AST, f: Optional[_Fungsi]) -> None:
            for anak in ast.iter_child_nodes(node):
                g = self.per_node.get(id(anak), f)
                if isinstance(anak, ast.Call):
                    self.panggilan.append((anak, f))
                kunjungi(anak, g)
        kunjungi(tree, None)


class _Pemindai:
    """Pemindai statik pintu posting: pintu dasar `FUNGSI_POSTING` + pembungkus yang meneruskan parameter jenisnya
    (ditutup transitif), argumen kata kunci ATAU posisional, nilai harfiah / konstanta modul / konstanta modul lain
    (`gl.SOURCE_*`) / f-string / percabangan / unpack tuple / nilai kembali fungsi pembantu di proyek."""

    def __init__(self, akar: Path) -> None:
        self.modul: Dict[str, _Modul] = {}
        for f in sorted(akar.rglob("*.py")):
            rel = f.relative_to(akar).as_posix()
            if _berkas_uji(rel) or "/node_modules/" in rel:
                continue
            try:
                m = _Modul(rel, ast.parse(f.read_text(encoding="utf-8")))
            except (SyntaxError, UnicodeDecodeError):
                continue
            self.modul[m.nama] = m
        hitung: Dict[str, Set[str]] = {}
        for m in self.modul.values():
            for k, v in m.konst.items():
                hitung.setdefault(k, set()).add(v)
        self.konst_unik = {k: next(iter(v)) for k, v in hitung.items() if len(v) == 1}
        self.dasar: Dict[str, _Fungsi] = {}
        for m in self.modul.values():
            for nama in FUNGSI_POSTING:
                if nama in m.fungsi and nama not in self.dasar:
                    self.dasar[nama] = m.fungsi[nama]
        self.gerbang: Dict[Tuple[str, str], Tuple[str, Optional[int], Optional[_Fungsi]]] = {}
        for nama in FUNGSI_POSTING:
            fd = self.dasar.get(nama)
            pos = (fd.posisi.index("source_type") if fd and "source_type" in fd.posisi else
                   None if fd else POSISI_BAWAAN.get(nama))
            self.gerbang[("*", nama)] = ("source_type", pos, fd)

    # ── sasaran & argumen ──────────────────────────────────────────────────────────────────────────────────────────
    def sasaran(self, call: ast.Call, m: _Modul):
        fn = call.func
        kunci: List[Tuple[str, str]] = []
        if isinstance(fn, ast.Name):
            kunci = [("*", fn.id), (m.nama, fn.id)]
            if fn.id in m.impor:
                kunci.append(m.impor[fn.id])
        elif isinstance(fn, ast.Attribute):
            kunci = [("*", fn.attr)]
            if isinstance(fn.value, ast.Name) and fn.value.id in m.alias:
                kunci.append((m.alias[fn.value.id], fn.attr))
        for k in kunci:
            if k in self.gerbang:
                return k, self.gerbang[k]
        return None

    @staticmethod
    def argumen(call: ast.Call, param: str, pos: Optional[int]) -> Optional[ast.AST]:
        for kw in call.keywords:
            if kw.arg == param:
                return kw.value
        if pos is not None and pos < len(call.args) and not any(isinstance(a, ast.Starred) for a in call.args[:pos + 1]):
            return call.args[pos]
        return None

    def fungsi_dipanggil(self, call: ast.Call, m: _Modul) -> Tuple[Optional[_Fungsi], Optional[_Modul]]:
        fn = call.func
        if isinstance(fn, ast.Name):
            if fn.id in m.fungsi:
                return m.fungsi[fn.id], m
            if fn.id in m.impor:
                mod, nama = m.impor[fn.id]
                mm = self.modul.get(mod)
                if mm and nama in mm.fungsi:
                    return mm.fungsi[nama], mm
        elif isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id in m.alias:
            mm = self.modul.get(m.alias[fn.value.id])
            if mm and fn.attr in mm.fungsi:
                return mm.fungsi[fn.attr], mm
        return None, None

    # ── penyelesaian nilai: (nilai, parameter yang menentukan, ada bagian tak terselesaikan) ──────────────────────
    def nilai(self, node: ast.AST, f: Optional[_Fungsi], m: _Modul, idx: object = None, d: int = 0):
        if d > KEDALAMAN or node is None:
            return _TAK
        gab = self._gabung
        if isinstance(node, ast.Constant):
            return ({node.value}, set(), False) if isinstance(node.value, str) and idx is None else _TAK
        if isinstance(node, (ast.Tuple, ast.List)) and isinstance(idx, int):
            return self.nilai(node.elts[idx], f, m, None, d + 1) if idx < len(node.elts) else _TAK
        if isinstance(node, ast.IfExp):
            return gab([self.nilai(node.body, f, m, idx, d + 1), self.nilai(node.orelse, f, m, idx, d + 1)])
        if isinstance(node, ast.BoolOp):
            return gab([self.nilai(v, f, m, idx, d + 1) for v in node.values])
        if isinstance(node, ast.Name):
            if f is not None and node.id in f.lokal:
                hasil = []
                for v, i in f.lokal[node.id]:
                    if isinstance(i, tuple):   # variabel loop: unsur urutan harfiah, atau bergantung pada urutannya
                        if isinstance(v, (ast.Tuple, ast.List, ast.Set)):
                            hasil += [self.nilai(e, f, m, i[1], d + 1) for e in v.elts]
                        else:
                            hasil.append(self.bergantung(v, f, m, d + 1))
                    elif idx is not None and i is not None:
                        hasil.append(_TAK)
                    else:
                        hasil.append(self.nilai(v, f, m, i if idx is None else idx, d + 1))
                return gab(hasil)
            if f is not None and node.id in f.semua:
                return set(), {node.id}, False
            if idx is None and node.id in m.konst:
                return {m.konst[node.id]}, set(), False
            if idx is None and node.id in m.impor:
                mod, nama = m.impor[node.id]
                mm = self.modul.get(mod)
                if mm and nama in mm.konst:
                    return {mm.konst[nama]}, set(), False
            return _TAK
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name):
                nm = node.value.id
                if f is not None and (nm in f.semua or nm in f.lokal):
                    return self.bergantung(node.value, f, m, d + 1)
                mm = self.modul.get(m.alias.get(nm, ""))
                if idx is None and mm and node.attr in mm.konst:
                    return {mm.konst[node.attr]}, set(), False
                if idx is None and node.attr in self.konst_unik and node.attr.isupper():
                    return {self.konst_unik[node.attr]}, set(), False
            return self.bergantung(node, f, m, d + 1)
        if isinstance(node, ast.JoinedStr) and idx is None:
            calon: Set[str] = {""}
            dep: Set[str] = set()
            for p in node.values:
                if isinstance(p, ast.Constant):
                    calon = {c + str(p.value) for c in calon}
                    continue
                n, dp, tak = self.nilai(p.value, f, m, None, d + 1)
                if tak:
                    return _TAK
                dep |= dp
                if n:
                    calon = {c + x for c in calon for x in n}
            return (set(), dep, False) if dep else (calon, set(), False)
        if isinstance(node, ast.Call):
            g, gm = self.fungsi_dipanggil(node, m)
            if g is not None and g.kembali:
                n, dep_g, tak = gab([self.nilai(r, g, gm, idx, d + 1) for r in g.kembali])
                hasil = [(n, set(), tak)]
                for q in dep_g:
                    arg = self.argumen(node, q, g.posisi.index(q) if q in g.posisi else None)
                    if arg is None and q in g.bawaan:
                        hasil.append(self.nilai(g.bawaan[q], g, gm, None, d + 1))
                    elif arg is None:
                        hasil.append(_TAK)
                    else:
                        hasil.append(self.nilai(arg, f, m, None, d + 1))
                return gab(hasil)
        return self.bergantung(node, f, m, d + 1)

    def bergantung(self, node: ast.AST, f: Optional[_Fungsi], m: _Modul, d: int):
        """Nilai yang dihitung (panggilan luar, indeks, metode): hanya ketergantungannya pada parameter fungsi penutup."""
        if f is None or d > KEDALAMAN:
            return _TAK
        dep: Set[str] = set()
        for n in ast.walk(node):
            if isinstance(n, ast.Name) and n.id in f.semua:
                dep.add(n.id)
            elif isinstance(n, ast.Name) and n.id in f.lokal:
                for v, _i in f.lokal[n.id]:
                    if v is not node:
                        dep |= self.bergantung(v, f, m, d + 1)[1]
        return (set(), dep, False) if dep else _TAK

    @staticmethod
    def _gabung(daftar):
        n: Set[str] = set()
        dep: Set[str] = set()
        tak = False
        for a, b, c in daftar:
            n |= a
            dep |= b
            tak = tak or c
        return n, dep, tak

    @staticmethod
    def pilih_param(dep: Set[str]) -> str:
        cocok = sorted(p for p in dep if "source" in p or p in NAMA_PARAM_JENIS)
        return cocok[0] if cocok else ""

    # ── analisis ───────────────────────────────────────────────────────────────────────────────────────────────────
    def analisis(self) -> Dict[str, object]:
        for _putaran in range(12):   # tutup transitif: fungsi yang meneruskan parameter jenisnya = pembungkus
            baru = False
            for m in self.modul.values():
                for call, f in m.panggilan:
                    s = self.sasaran(call, m)
                    if not s or f is None:
                        continue
                    _k, (param, pos, _fd) = s
                    node = self.argumen(call, param, pos)
                    if node is None:
                        continue
                    _n, dep, _tak = self.nilai(node, f, m)
                    p = self.pilih_param(dep)
                    if p and ("*", f.nama) not in self.gerbang and (m.nama, f.nama) not in self.gerbang:
                        self.gerbang[(m.nama, f.nama)] = (p, f.posisi.index(p) if p in f.posisi else None, f)
                        baru = True
            if not baru:
                break
        jenis: Dict[str, List[str]] = {}
        perlu: List[str] = []
        terpakai: Set[str] = set()
        diteruskan = 0
        for m in self.modul.values():
            for call, f in m.panggilan:
                s = self.sasaran(call, m)
                if not s:
                    continue
                _k, (param, pos, fd) = s
                lokasi = f"{m.rel}:{call.lineno}"
                node = self.argumen(call, param, pos)
                konteks_f, konteks_m = f, m
                if node is None:
                    if any(kw.arg is None for kw in call.keywords):   # `**kw` diteruskan pintu itu sendiri
                        diteruskan += 1
                        continue
                    if fd is None or param not in fd.bawaan:
                        continue
                    node, konteks_f, konteks_m = fd.bawaan[param], fd, self.modul.get(fd.modul, m)
                n, dep, tak = self.nilai(node, konteks_f, konteks_m)
                for v in n:
                    if v not in BUKAN_JENIS:
                        jenis.setdefault(v, []).append(lokasi)
                if dep:
                    g = (self.gerbang.get((m.nama, f.nama)) or self.gerbang.get(("*", f.nama))) if f else None
                    if g and g[0] in dep:
                        diteruskan += 1
                    else:
                        tak = True
                if tak:
                    kunci = f"{m.rel}:{f.nama if f else '<modul>'}"
                    if kunci in DITINJAU:
                        terpakai.add(kunci)
                    else:
                        perlu.append(f"{lokasi} ({ast.unparse(node)[:70]})")
        pembungkus = sorted(f"{k[0]}.{k[1]}" for k in self.gerbang if k[0] != "*")
        return {"jenis": jenis, "perlu": perlu, "diteruskan": diteruskan, "pembungkus": pembungkus,
                "ditinjau_terpakai": terpakai}


def analisis(akar: Path) -> Dict[str, object]:
    return _Pemindai(akar).analisis()


def jenis_di_kode(akar: Path) -> Dict[str, List[str]]:
    """{jenis jurnal: [berkas:baris, …]} dari pemanggil pintu posting & pembungkusnya di `akar` (tanpa berkas uji)."""
    return analisis(akar)["jenis"]   # type: ignore[return-value]


def _kunci_dict(node: ast.AST) -> Set[str]:
    if isinstance(node, ast.Dict):
        return {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
    return set()


def _teks_tuple(node: ast.AST) -> Set[str]:
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return {e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
    if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "frozenset" and node.args:
        return _teks_tuple(node.args[0])
    return set()


def baca_pemeta(path: Path) -> Dict[str, object]:
    """Tabel pemeta dari kode sumber `party_resolver.py` (statik)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    tabel: Dict[str, ast.AST] = {}
    for n in tree.body:
        target = None
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            target, nilai = n.targets[0].id, n.value
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
            target, nilai = n.target.id, n.value
        if target:
            tabel[target] = nilai
    fungsi = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def banding(nama: str) -> Set[str]:
        out: Set[str] = set()
        fn = fungsi.get(nama)
        if fn is None:
            return out
        for c in ast.walk(fn):
            if isinstance(c, ast.Compare) and isinstance(c.left, ast.Name) and c.left.id == "st":
                for op, kanan in zip(c.ops, c.comparators):
                    if isinstance(op, ast.Eq) and isinstance(kanan, ast.Constant) and isinstance(kanan.value, str):
                        out.add(kanan.value)
                    elif isinstance(op, ast.In):
                        out |= _teks_tuple(kanan)
                        if isinstance(kanan, ast.Name) and kanan.id in tabel:
                            out |= _kunci_dict(tabel[kanan.id]) | _teks_tuple(tabel[kanan.id])
        return out

    klas: Dict[str, str] = {}
    if isinstance(tabel.get("KLASIFIKASI"), ast.Dict):
        for k, v in zip(tabel["KLASIFIKASI"].keys, tabel["KLASIFIKASI"].values):
            if isinstance(k, ast.Constant) and isinstance(v, ast.Constant):
                klas[str(k.value)] = str(v.value)
    pelanggan = (banding("_sumber_pelanggan_dokumen") | _kunci_dict(tabel.get("_LEWAT_PESANAN"))
                 | _kunci_dict(tabel.get("_LEWAT_DOKUMEN")) | _teks_tuple(tabel.get("PELANGGAN_LEWAT_REF")))
    pemasok = (banding("_sumber_pemasok_dokumen") | _kunci_dict(tabel.get("_LEWAT_DOKUMEN_PEMASOK"))
               | _kunci_dict(tabel.get("_LEWAT_LANGKAH_MAKLOON")) | _teks_tuple(tabel.get("PEMASOK_LEWAT_REF")))
    karyawan = banding("sumber_karyawan")
    hilang = [n for n in ("KLASIFIKASI",) if n not in tabel] + \
             [n for n in ("_sumber_pelanggan_dokumen", "_sumber_pemasok_dokumen", "sumber_karyawan") if n not in fungsi]
    return {"klasifikasi": klas, "pelanggan": pelanggan, "pemasok": pemasok, "karyawan": karyawan, "hilang": hilang}


def kelas(st: str, klas: Dict[str, str]) -> str:
    if st in klas:
        return klas[st]
    for akhir in AKHIRAN_PEMBALIK:
        if st.endswith(akhir) and st[:-len(akhir)] in klas:
            return klas[st[:-len(akhir)]]
    return ""


def periksa(akar: Path, pemeta: Path = PEMETA, cek_basi: Optional[bool] = None) -> Guard:
    g = Guard(INV, "setiap jenis jurnal otomatis terklasifikasi di pemeta pihak (ID pihak di baris akun pihak)")
    p = baca_pemeta(pemeta)
    for h in p["hilang"]:
        g.add(f"[3] `{h}` tidak ditemukan di {pemeta.name} — penjaga buta; perbarui penjaga bersama pemeta")
    klas: Dict[str, str] = p["klasifikasi"]   # type: ignore[assignment]
    hasil = analisis(akar)
    for lokasi in hasil["perlu"]:   # type: ignore[union-attr]
        g.bump()
        g.add(f"[4] `source_type` tidak bisa dipastikan statik di {lokasi} — perlu ditinjau: tulis jenisnya harfiah / "
              "konstanta, teruskan parameter `source_type` pembungkus, atau daftarkan `berkas:fungsi` di DITINJAU "
              "penjaga ini dengan alasan")
    basi = sorted(set(DITINJAU) - hasil["ditinjau_terpakai"])   # type: ignore[operator]
    for kunci in basi if (akar.resolve() == BACKEND.resolve() if cek_basi is None else cek_basi) else []:
        g.add(f"[5] entri DITINJAU `{kunci}` tidak lagi cocok dengan lokasi tak terselesaikan mana pun — hapus")
    print(f"   {INV}: {len(hasil['pembungkus'])} pembungkus pintu posting dipindai "   # type: ignore[arg-type]
          f"({', '.join(hasil['pembungkus'][:6])}{'…' if len(hasil['pembungkus']) > 6 else ''}); "   # type: ignore[index]
          f"{hasil['diteruskan']} pemanggilan meneruskan parameter jenisnya; {len(DITINJAU)} lokasi ditinjau")
    for st, lokasi in sorted(hasil["jenis"].items()):   # type: ignore[union-attr]
        g.bump()
        k = kelas(st, klas)
        if not k:
            g.add(f"[1] jenis jurnal `{st}` ({', '.join(lokasi[:3])}) belum terklasifikasi di "
                  "`party_resolver.KLASIFIKASI` — putuskan pihaknya (pelanggan/pemasok/kas/…) atau `tanpa`")
    for st, k in sorted(klas.items()):
        g.bump()
        if k in PERLU_PELANGGAN and st not in p["pelanggan"]:   # type: ignore[operator]
            g.add(f"[2] jenis `{st}` berkelas `{k}` tetapi pemeta pelanggan tidak mengenalnya")
        if k in PERLU_PEMASOK and st not in p["pemasok"]:   # type: ignore[operator]
            g.add(f"[2] jenis `{st}` berkelas `{k}` tetapi pemeta pemasok tidak mengenalnya")
        if k in PERLU_KARYAWAN and st not in p["karyawan"]:   # type: ignore[operator]
            g.add(f"[2] jenis `{st}` berkelas `{k}` tetapi pemeta karyawan (`sumber_karyawan`) tidak mengenalnya")
    return g


def _self_test() -> int:
    """Bukti merah dua arah: jenis baru tanpa klasifikasi, kelas pelanggan tanpa pemetaan, pemeta tanpa fungsi."""
    gagal = 0
    with tempfile.TemporaryDirectory() as d:
        akar = Path(d) / "backend"
        (akar / "services").mkdir(parents=True)
        (akar / "tests_x").mkdir()
        (akar / "services" / "a.py").write_text(
            "SRC = 'jenis_konstanta'\n"
            "async def f(gl):\n"
            "    await gl._insert_entry(source_type='jenis_baru', lines=[])\n"
            "    await gl._insert_entry(source_type=SRC, lines=[])\n"
            "    await gl._reverse_once(je, source_type=f'{SRC}_reversal')\n"
            "    await gl.post_durable('c', 'i', None, source_type='vendor_bill', source_id='i')\n", encoding="utf-8")
        (akar / "tests_x" / "b.py").write_text("gl._insert_entry(source_type='hanya_uji')\n", encoding="utf-8")
        # putaran 1 — pembungkus (kata kunci & posisional), posisional `reverse_document`, `gl.SOURCE_*`, fungsi pembantu,
        # nilai tak terselesaikan
        (akar / "services" / "gl_service.py").write_text("SOURCE_BARU = 'konstanta_lain'\n", encoding="utf-8")
        (akar / "services" / "uang.py").write_text(
            "from services import gl_service as gl\n"
            "async def twin_je(*, source_type, pair_id):\n"
            "    await gl.post_paired_entry(source_type=source_type, source_id=pair_id)\n"
            "async def _post_opening(acc, source_type):\n"
            "    await gl._insert_entry(lines=[], source_type=source_type)\n"
            "def sumber(d):\n"
            "    return ('jenis_pembantu', d) if d else ('vendor_bill', d)\n", encoding="utf-8")
        (akar / "services" / "c.py").write_text(
            "from services import uang as u, gl_service as gl\nfrom services.uang import _post_opening, sumber\n"
            "async def a(doc, registri):\n"
            "    await u.twin_je(source_type='jenis_bungkus', pair_id='p')\n"
            "    await _post_opening({}, 'jenis_posisional')\n"
            "    await gl.reverse_document('jenis_balik', 'i')\n"
            "    await gl.preflight_entry(lines=[], source_type=gl.SOURCE_BARU)\n"
            "    st, sid = sumber(doc)\n"
            "    await gl.post_durable('c', 'i', None, source_type=st, source_id=sid)\n"
            "    x = registri.jenis(doc)\n"
            "    await gl._insert_entry(lines=[], source_type=x)\n", encoding="utf-8")
        pemeta = Path(d) / "party_resolver.py"
        pemeta.write_text(
            "_LEWAT_PESANAN = {'sales_order': 1}\n_LEWAT_DOKUMEN = {}\n_LEWAT_DOKUMEN_PEMASOK = {'vendor_bill': 1}\n"
            "KLASIFIKASI = {'vendor_bill': 'pemasok', 'sales_order': 'pelanggan', 'kas_x': 'kas',\n"
            "               'jenis_konstanta': 'tanpa'}\n"
            "async def _sumber_pelanggan_dokumen(je, cache):\n    if st == 'kas_x':\n        return 1\n"
            "async def _sumber_pemasok_dokumen(je, cache):\n    return 1\n", encoding="utf-8")
        g = periksa(akar, pemeta)
        teks = "\n".join(g.violations)
        harap = {"`jenis_bungkus`": True, "`jenis_posisional`": True, "`jenis_balik`": True,
                 "`konstanta_lain`": True, "`jenis_pembantu`": True, "[4] `source_type` tidak bisa dipastikan statik di "
                 "services/c.py": True,
                 "`jenis_baru`": True, "`hanya_uji`": False, "`jenis_konstanta` (": False,
                 "jenis_konstanta_reversal": False, "`vendor_bill` (": False,
                 "jenis `kas_x` berkelas `kas` tetapi pemeta pemasok": True,
                 "jenis `kas_x` berkelas `kas` tetapi pemeta pelanggan": False}
        for frasa, ada in harap.items():
            if (frasa in teks) != ada:
                gagal += 1
                print(f"{R}[self-test]{X} {'harus' if ada else 'tidak boleh'} ada: {frasa}\n{teks}")
        if teks.count("[4]") != 1:   # tepat satu: `x` (twin_je/_post_opening/sumber diteruskan atau diselesaikan)
            gagal += 1
            print(f"{R}[self-test]{X} harus tepat satu [4]\n{teks}")
        pemeta.write_text("KLASIFIKASI = {}\n", encoding="utf-8")
        if not any("[3]" in v for v in periksa(akar, pemeta).violations):
            gagal += 1
            print(f"{R}[self-test]{X} pemeta tanpa fungsi harus merah [3]")
        DITINJAU["services/hilang.py:f"] = "uji"
        try:
            if not any("[5]" in v for v in periksa(akar, pemeta, cek_basi=True).violations):
                gagal += 1
                print(f"{R}[self-test]{X} entri DITINJAU basi harus merah [5]")
        finally:
            DITINJAU.pop("services/hilang.py:f", None)
    print(f"{G if not gagal else R}[self-test]{X} {INV}: {'semua kasus sesuai' if not gagal else f'{gagal} kasus salah'}")
    return 1 if gagal else 0


def main(argv: Iterable[str]) -> int:
    argv = list(argv)
    if "--self-test" in argv:
        return _self_test()
    akar = BACKEND
    if "--akar" in argv:
        akar = Path(argv[argv.index("--akar") + 1]).resolve()
    return periksa(akar).finish()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
