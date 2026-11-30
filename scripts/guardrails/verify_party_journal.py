#!/usr/bin/env python3
"""INV-PIHAK-01 (G6-D, kartu pihak Bagian 4 E8) — setiap jenis jurnal otomatis TERKLASIFIKASI di pemeta pihak.

Pintu posting (`gl_service._insert_entry`) mencap ID pihak per baris akun piutang/hutang/uang muka/titipan lewat SATU
pemeta (`backend/services/party_resolver.py`). Jenis jurnal yang tidak dikenal pemeta menulis akun pihak tanpa ID pihak
(`party_status: belum`) — terlihat di cek harian, dan GAGAL bila PT memilih `gl.pihak_wajib_akun_kontrol` = tolak. Penjaga
ini memastikan paket berikut tidak menambah jenis jurnal tanpa memutuskan pihaknya.

Statik (`ast`, tanpa mengimpor aplikasi):
  [1] setiap `source_type` harfiah (atau konstanta modul / f-string atas konstanta modul) di panggilan `_insert_entry`,
      `post_paired_entry`, `post_twin`, `_reverse_once`, `_reverse_once_ex`, `post_durable`, `preflight_entry`,
      `reverse_document` di `backend/**/*.py` (bukan berkas uji) punya kelas di `party_resolver.KLASIFIKASI` (jenis
      `…_reversal` / `…_void` ikut kelas jenis asalnya);
  [2] jenis berkelas `pelanggan` / `kas` / `kasus` dikenal pemeta pelanggan, dan `pemasok` / `kas` / `kasus` dikenal
      pemeta pemasok: kunci tabel pemeta (`_LEWAT_PESANAN`, `_LEWAT_DOKUMEN`, `_LEWAT_DOKUMEN_PEMASOK`,
      `_LEWAT_LANGKAH_MAKLOON`), perbandingan `st == "…"` / `st in (…)` di `_sumber_pelanggan_dokumen` /
      `_sumber_pemasok_dokumen`, atau daftar `PELANGGAN_LEWAT_REF` / `PEMASOK_LEWAT_REF`;
  [3] lokasi yang dibaca penjaga (KLASIFIKASI, dua fungsi pemeta) masih ada — penjaga tidak boleh buta diam-diam.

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
from typing import Dict, Iterable, List, Set, Tuple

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


def _nilai(v: ast.AST, konst: Dict[str, str]) -> str:
    """Nilai teks `source_type` bila bisa dipastikan secara statik, selain itu "" (variabel = dilewati)."""
    if isinstance(v, ast.Constant) and isinstance(v.value, str):
        return v.value
    if isinstance(v, ast.Name):
        return konst.get(v.id, "")
    if isinstance(v, ast.JoinedStr):
        teks = []
        for p in v.values:
            if isinstance(p, ast.Constant) and isinstance(p.value, str):
                teks.append(p.value)
            elif isinstance(p, ast.FormattedValue) and isinstance(p.value, ast.Name) and p.value.id in konst:
                teks.append(konst[p.value.id])
            else:
                return ""
        return "".join(teks)
    return ""


def jenis_di_kode(akar: Path) -> Dict[str, List[str]]:
    """{jenis jurnal: [berkas:baris, …]} dari pemanggil pintu posting di `akar` (rekursif, tanpa berkas uji)."""
    out: Dict[str, List[str]] = {}
    for f in sorted(akar.rglob("*.py")):
        rel = f.relative_to(akar).as_posix()
        if _berkas_uji(rel) or "/node_modules/" in rel:
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        konst = _konstanta_modul(tree)
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            nama = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            if nama not in FUNGSI_POSTING:
                continue
            for kw in n.keywords:
                if kw.arg == "source_type":
                    v = _nilai(kw.value, konst)
                    if v and v not in BUKAN_JENIS:
                        out.setdefault(v, []).append(f"{rel}:{n.lineno}")
    return out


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
    hilang = [n for n in ("KLASIFIKASI",) if n not in tabel] + \
             [n for n in ("_sumber_pelanggan_dokumen", "_sumber_pemasok_dokumen") if n not in fungsi]
    return {"klasifikasi": klas, "pelanggan": pelanggan, "pemasok": pemasok, "hilang": hilang}


def kelas(st: str, klas: Dict[str, str]) -> str:
    if st in klas:
        return klas[st]
    for akhir in AKHIRAN_PEMBALIK:
        if st.endswith(akhir) and st[:-len(akhir)] in klas:
            return klas[st[:-len(akhir)]]
    return ""


def periksa(akar: Path, pemeta: Path = PEMETA) -> Guard:
    g = Guard(INV, "setiap jenis jurnal otomatis terklasifikasi di pemeta pihak (ID pihak di baris akun pihak)")
    p = baca_pemeta(pemeta)
    for h in p["hilang"]:
        g.add(f"[3] `{h}` tidak ditemukan di {pemeta.name} — penjaga buta; perbarui penjaga bersama pemeta")
    klas: Dict[str, str] = p["klasifikasi"]   # type: ignore[assignment]
    for st, lokasi in sorted(jenis_di_kode(akar).items()):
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
        pemeta = Path(d) / "party_resolver.py"
        pemeta.write_text(
            "_LEWAT_PESANAN = {'sales_order': 1}\n_LEWAT_DOKUMEN = {}\n_LEWAT_DOKUMEN_PEMASOK = {'vendor_bill': 1}\n"
            "KLASIFIKASI = {'vendor_bill': 'pemasok', 'sales_order': 'pelanggan', 'kas_x': 'kas',\n"
            "               'jenis_konstanta': 'tanpa'}\n"
            "async def _sumber_pelanggan_dokumen(je, cache):\n    if st == 'kas_x':\n        return 1\n"
            "async def _sumber_pemasok_dokumen(je, cache):\n    return 1\n", encoding="utf-8")
        g = periksa(akar, pemeta)
        teks = "\n".join(g.violations)
        harap = {"`jenis_baru`": True, "`hanya_uji`": False, "`jenis_konstanta` (": False,
                 "jenis_konstanta_reversal": False, "`vendor_bill` (": False,
                 "jenis `kas_x` berkelas `kas` tetapi pemeta pemasok": True,
                 "jenis `kas_x` berkelas `kas` tetapi pemeta pelanggan": False}
        for frasa, ada in harap.items():
            if (frasa in teks) != ada:
                gagal += 1
                print(f"{R}[self-test]{X} {'harus' if ada else 'tidak boleh'} ada: {frasa}\n{teks}")
        pemeta.write_text("KLASIFIKASI = {}\n", encoding="utf-8")
        if not any("[3]" in v for v in periksa(akar, pemeta).violations):
            gagal += 1
            print(f"{R}[self-test]{X} pemeta tanpa fungsi harus merah [3]")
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
