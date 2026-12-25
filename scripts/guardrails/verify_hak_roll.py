#!/usr/bin/env python3
"""INV-JANJI-01 — roll bebas yang diambil, ditahan, atau dikeluarkan selalu menghormati janji ke pesanan (G5-B putaran 5).

KELAS CACAT YANG DICEGAH: barang yang sudah tiba untuk pesanan yang menunggu disimpan untuk pemiliknya (`services/hak_roll.py`),
tetapi rollnya sendiri masih `available`. Setiap pintu yang mengambil roll `available` tanpa bertanya ke `hak_roll` memakan
bagian pesanan itu. Daftar pintunya dua kali dibuat dengan tangan dan dua kali ada yang terlewat (tahan stok, WIP, bahan
makloon, retur ke pemasok, perbaikan, tahan roll).

APA YANG DIPERIKSA (statik, `ast`, tanpa basis data): di `backend/routers/**` & `backend/services/**`, setiap fungsi yang
  1. memanggil `roll_state.transition(…)` dari status yang bisa `available` ke status lain, atau
  2. menulis roll yang sudah ada (`inventory_rolls.<update…|bulk_write|delete…>`) pada kolom yang membuat roll bebas terpakai,
     tertahan, keluar, atau tidak layak lagi bagi pemilik janjinya (`KOLOM`), atau memakai isian yang tidak terbaca, atau
  3. memanggil fungsi yang terdaftar "diteruskan" (`DITERUSKAN`: mesin yang tidak tahu pesanannya; pemanggilnya yang bertanya)
harus salah satu dari:
  * bertanya dulu: memanggil `hak_roll.<hitung|tolak|masih_boleh|…>`; atau
  * fakta barang (rusak, hilang, dihitung ulang, salah catat): memanggil `hak_roll.sesudah_fakta(…)` supaya janjinya pindah dan
    salesnya dikabari; atau
  * terdaftar di `baselines/hak_roll.json` beserta alasannya. Alasan yang tidak berlaku lagi (fungsinya hilang, tidak lagi menulis,
    atau sudah bertanya) = merah, jadi daftarnya tidak menyimpan pengecualian basi.

    python scripts/guardrails/verify_hak_roll.py
    python scripts/guardrails/verify_hak_roll.py --list        # semua pintu beserta golongannya
    python scripts/guardrails/verify_hak_roll.py --self-test   # bukti-merah dua arah
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard, ROOT  # noqa: E402
from verify_roll_status_writer import _Fn, _coll_of, _const, _keys, is_app  # noqa: E402

DAFTAR = ROOT / "scripts" / "guardrails" / "baselines" / "hak_roll.json"
KOLOM = {"status", "length_remaining", "length_reserved", "length_reservations", "reserved_ref", "earmarked_for",
         "owner_entity_id", "warehouse_id", "product_id", "grade"}
TULIS = {"update_one", "update_many", "find_one_and_update", "replace_one", "find_one_and_replace", "bulk_write",
         "delete_one", "delete_many", "find_one_and_delete"}
PIPA = {"$set", "$addFields", "$unset"}
UBAH = {"$set", "$setOnInsert", "$inc", "$push", "$pull", "$unset", "$min", "$max", "$mul"}
FAKTA = "sesudah_fakta"
Pintu = Dict[str, Any]   # {berkas, fungsi, baris, sebab}


def _nilai(node: Optional[ast.AST], tetapan: Dict[str, ast.AST], dalam: int = 0) -> Optional[Set[str]]:
    """Kumpulan teks yang mungkin dari `node`; None = tidak terbaca (dianggap bisa apa saja)."""
    if node is None or dalam > 6:
        return None
    if _const(node) is not None:
        return {_const(node)}
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        out: Set[str] = set()
        for x in node.elts:
            v = _nilai(x.value if isinstance(x, ast.Starred) else x, tetapan, dalam + 1)
            if v is None:
                return None
            out |= v
        return out
    if isinstance(node, ast.IfExp):
        a, b = _nilai(node.body, tetapan, dalam + 1), _nilai(node.orelse, tetapan, dalam + 1)
        return None if a is None or b is None else a | b
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _nilai(node.left, tetapan, dalam + 1), _nilai(node.right, tetapan, dalam + 1)
        return None if a is None or b is None else a | b
    nama = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""
    return _nilai(tetapan.get(nama), tetapan, dalam + 1) if nama in tetapan else None


def _kolom(upd: Optional[ast.AST], fn: _Fn) -> Tuple[Set[str], bool]:
    """(kolom yang ditulis, ada isian yang tidak terbaca)."""
    if upd is None:
        return set(), True
    if isinstance(upd, ast.Name) and any(isinstance(v, ast.List) for v in fn.assign.get(upd.id, [])):
        hasil = [_kolom(v, fn) for v in fn.assign[upd.id] if isinstance(v, ast.List)]
        return set().union(*(h[0] for h in hasil)), any(h[1] for h in hasil)
    if isinstance(upd, ast.List):
        out, gelap = set(), False
        for st in upd.elts:
            if isinstance(st, ast.Starred):
                gelap = True
                continue
            for k, v in _keys(st, fn).items():
                if k in PIPA:
                    isi = _keys(v, fn)
                    out |= {x.split(".")[0] for x in isi if x != "?"}
                    gelap = gelap or "?" in isi
                elif k == "?":
                    gelap = True
        return out, gelap
    out, luar = set(), _keys(upd, fn)
    gelap = not luar and not isinstance(upd, ast.Dict)   # isian dari parameter
    for k, v in luar.items():
        if k in UBAH:
            isi = _keys(v, fn)
            out |= {x.split(".")[0] for x in isi if x != "?"}
            gelap = gelap or "?" in isi
        elif k == "?":
            gelap = True
    return out, gelap


def _status_saring(saring: Optional[ast.AST], fn: _Fn, tetapan: Dict[str, ast.AST]) -> Optional[Set[str]]:
    """Status asal yang diminta saringan tulisannya; None = tidak disebut atau tidak terbaca."""
    st = _keys(saring, fn).get("status") if saring is not None else None
    if isinstance(st, ast.Dict):
        st = _keys(st, fn).get("$in")
    return _nilai(st, tetapan) if st is not None else None


def pindai(sumber: str, berkas: str, tetapan_luar: Optional[Dict[str, ast.AST]] = None,
           teruskan: Optional[Set[str]] = None) -> Tuple[List[Pintu], Dict[str, Set[str]]]:
    """→ (pintu, {fungsi: nama `hak_roll` yang dipanggilnya})."""
    pohon = ast.parse(sumber)
    tetapan = dict(tetapan_luar or {})
    tetapan.update({t.id: n.value for n in pohon.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)})
    koleksi = {k: _const(v) for k, v in tetapan.items() if _const(v)}
    fungsi = [n for n in ast.walk(pohon) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    pemilik: Dict[int, ast.AST] = {}
    for f in fungsi:   # fungsi yang ditulis di dalam fungsi lain dihitung milik fungsi luarnya
        for n in ast.walk(f):
            pemilik.setdefault(id(n), f)
    tahu: Dict[int, _Fn] = {}
    hak: Dict[str, Set[str]] = {}
    alias = {a.asname or a.name for n in ast.walk(pohon) if isinstance(n, ast.ImportFrom) for a in n.names if a.name == "hak_roll"}
    langsung = {a.asname or a.name: a.name for n in ast.walk(pohon) if isinstance(n, ast.ImportFrom)
                and (n.module or "").endswith("hak_roll") for a in n.names}
    status = {a.asname or a.name for n in ast.walk(pohon) if isinstance(n, ast.ImportFrom) for a in n.names if a.name == "roll_state"}
    out: List[Pintu] = []

    def catat(n: ast.AST, f: Any, sebab: str) -> None:
        out.append({"berkas": berkas, "fungsi": getattr(f, "name", "<modul>"), "baris": n.lineno, "sebab": sebab})

    for n in ast.walk(pohon):
        if not isinstance(n, ast.Call):
            continue
        f = pemilik.get(id(n))
        nama = n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id if isinstance(n.func, ast.Name) else ""
        induk = n.func.value.id if isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) else ""
        if induk in alias or (not induk and nama in langsung):
            hak.setdefault(getattr(f, "name", "<modul>"), set()).add(langsung.get(nama, nama))
            continue
        if nama not in TULIS and nama != "transition" and nama not in (teruskan or ()):
            continue
        if id(f) not in tahu:
            tahu[id(f)] = _Fn(f)
        fn = tahu[id(f)]
        if nama == "transition" and induk in status:
            lokal = {**tetapan, **{k: v[0] for k, v in fn.assign.items() if len(v) == 1}}
            asal = _nilai(next((k.value for k in n.keywords if k.arg == "from_"), None), lokal)
            tuju = _nilai(n.args[1] if len(n.args) > 1 else next((k.value for k in n.keywords if k.arg == "to"), None), lokal)
            if (asal is None or "available" in asal) and tuju != {"available"}:
                catat(n, f, f"status {'/'.join(sorted(asal)) if asal else '?'} → {'/'.join(sorted(tuju)) if tuju else '?'}")
        elif nama in TULIS and isinstance(n.func, ast.Attribute) and _coll_of(n.func, koleksi) == "inventory_rolls":
            asal = _status_saring(n.args[0] if n.args and nama != "bulk_write" else None, fn, tetapan)
            if asal is not None and "available" not in asal:
                continue
            if nama.startswith("delete") or nama.endswith("_delete"):
                catat(n, f, "dihapus")
                continue
            if nama == "bulk_write":
                isi = [c.args[1] for c in ast.walk(f if f is not None else n) if isinstance(c, ast.Call) and len(c.args) > 1
                       and (getattr(c.func, "id", "") or getattr(c.func, "attr", "")) in ("UpdateOne", "UpdateMany", "ReplaceOne")]
            else:
                isi = [n.args[1] if len(n.args) > 1 else next((k.value for k in n.keywords if k.arg in ("update", "replacement")), None)]
            kena, gelap = set(), not isi
            for x in isi:
                k, g = _kolom(x, fn)
                kena, gelap = kena | (k & KOLOM), gelap or g
            if kena or gelap:
                catat(n, f, "kolom " + ", ".join(sorted(kena) + (["(isian tidak terbaca)"] if gelap else [])))
        elif teruskan and nama in teruskan and nama != getattr(f, "name", ""):
            catat(n, f, f"memanggil {nama}")
    return out, hak


def _nama_diteruskan(teruskan: Dict[str, str], rel: str, src: str) -> Set[str]:
    """Nama yang berarti mesin itu di berkas ini: berkasnya sendiri, atau yang menyebut modulnya (nama sama di modul lain bukan)."""
    return {n for k in teruskan for b, n in [k.split("::")] if b == rel or (n in src and Path(b).stem in src)}


def pindai_semua(teruskan: Dict[str, str]) -> Tuple[List[Pintu], Dict[Tuple[str, str], Set[str]]]:
    berkas = {}
    for d in ("routers", "services"):
        for p in sorted((BACKEND / d).rglob("*.py")):
            rel = p.relative_to(BACKEND).as_posix()
            if "__pycache__" not in p.parts and is_app("backend/" + rel) and rel not in ("services/hak_roll.py", "services/roll_state.py"):
                berkas[rel] = p.read_text(encoding="utf-8")
    luar: Dict[str, ast.AST] = {}
    for src in berkas.values():   # tetapan status yang diimpor berkas lain (nama yang sama dengan isi berbeda = tidak dipakai)
        for n in ast.parse(src).body:
            if isinstance(n, ast.Assign) and isinstance(n.value, (ast.Constant, ast.Tuple, ast.List)):
                for t in n.targets:
                    if isinstance(t, ast.Name) and re.fullmatch(r"[A-Z_]+", t.id):
                        sama = t.id not in luar or ast.dump(luar[t.id]) == ast.dump(n.value)
                        luar[t.id] = n.value if sama else ast.Name(id="?")
    out: List[Pintu] = []
    hak: Dict[Tuple[str, str], Set[str]] = {}
    for rel, src in berkas.items():
        nama = _nama_diteruskan(teruskan, rel, src)
        if "inventory_rolls" not in src and "roll_state" not in src and "hak_roll" not in src and not nama:
            continue
        a, b = pindai(src, rel, luar, nama)
        out += a
        hak.update({(rel, f): v for f, v in b.items()})
    return out, hak


def nilai(pintu: List[Pintu], hak: Dict[Tuple[str, str], Set[str]], daftar: Dict[str, Dict[str, str]]) -> Tuple[List[str], List[str]]:
    """→ (pelanggaran, daftar golongan untuk --list)."""
    salah, golongan = [], []
    terdaftar = {k: v for g in daftar.values() for k, v in g.items()}
    per: Dict[Tuple[str, str], List[Pintu]] = {}
    for p in pintu:
        per.setdefault((p["berkas"], p["fungsi"]), []).append(p)
    for (berkas, fungsi), isi in sorted(per.items()):
        kunci, nama = f"{berkas}::{fungsi}", hak.get((berkas, fungsi)) or set()
        di = f"{berkas}:{isi[0]['baris']} {fungsi} [{'; '.join(dict.fromkeys(p['sebab'] for p in isi))}]"
        if nama:
            golongan.append(f"{'fakta  ' if nama == {FAKTA} else 'bertanya'} {di}")
            if kunci in terdaftar:
                salah.append(f"{kunci}: sudah memanggil `hak_roll` — hapus dari baselines/hak_roll.json.")
        elif terdaftar.get(kunci, "").strip():
            golongan.append(f"terdaftar {di} — {terdaftar[kunci]}")
        else:
            golongan.append(f"TANPA    {di}")
            salah.append(f"{di}: mengambil roll bebas tanpa bertanya siapa yang berhak. Panggil `hak_roll.tolak`/`hitung` (lewati yang "
                         "dijanjikan), `hak_roll.sesudah_fakta` (barang rusak/hilang/salah catat), atau daftarkan alasannya di "
                         "scripts/guardrails/baselines/hak_roll.json.")
    ada = {f"{b}::{f}" for b, f in per}
    salah += [f"{k}: terdaftar tetapi tidak lagi mengubah roll bebas — hapus dari baselines/hak_roll.json." for k in sorted(terdaftar) if k not in ada]
    return salah, golongan


def baca_daftar() -> Dict[str, Dict[str, str]]:
    d = json.loads(DAFTAR.read_text(encoding="utf-8")) if DAFTAR.exists() else {}
    return {"diteruskan": d.get("diteruskan") or {}, "dikecualikan": d.get("dikecualikan") or {}}


def run(listing: bool = False) -> int:
    g = Guard("INV-JANJI-01", "roll bebas yang diambil/ditahan/dikeluarkan menghormati janji ke pesanan")
    daftar = baca_daftar()
    pintu, hak = pindai_semua(daftar["diteruskan"])
    g.bump(len(pintu))
    salah, golongan = nilai(pintu, hak, daftar)
    if listing:
        print("\n".join("  " + x for x in golongan))
    for s in salah:
        g.add(s)
    return g.finish()


def self_test() -> int:
    """Bukti-merah dua arah: contoh buatan, lalu berkas aslinya sesudah panggilannya ke `hak_roll` dicabut."""
    kepala = "from db import db\nfrom services import hak_roll, roll_state as _rs\nBEBAS = ('available', 'quarantine')\n"
    kosong: Dict[str, Dict[str, str]] = {"diteruskan": {}, "dikecualikan": {}}
    izin = {"diteruskan": {}, "dikecualikan": {"services/x.py::f": "alasannya"}}
    mesin = {"diteruskan": {"services/x.py::mesin": "pemanggilnya yang bertanya"}, "dikecualikan": {}}
    ambil = "await _rs.transition(r['id'], 'reserved', from_='available', action='x', reason='x')"
    kasus = [
        ("available → reserved tanpa bertanya", f"async def f(r):\n    {ambil}\n", kosong, True),
        ("status asal lewat tetapan", f"async def f(r):\n    {ambil.replace(repr('available'), 'BEBAS')}\n", kosong, True),
        ("status asal tidak terbaca", f"async def f(r):\n    {ambil.replace(repr('available'), 'r[0]')}\n", kosong, True),
        ("sesudah `hak_roll.tolak`", f"async def f(r):\n    await hak_roll.tolak([r])\n    {ambil}\n", kosong, False),
        ("melepas (reserved → available)", "async def f(r):\n    await _rs.transition(r, 'available', from_='reserved')\n", kosong, False),
        ("terkirim dari pesanan sendiri", "async def f(r):\n    await _rs.transition(r, 'sold', from_='committed')\n", kosong, False),
        ("panjang dipotong langsung", "async def f(r):\n    await db.inventory_rolls.update_one({'id': r}, {'$set': {'length_remaining': 1}})\n",
         kosong, True),
        ("tulisan berbentuk pipa", "async def f(r):\n    await db.inventory_rolls.update_one({'id': r}, [{'$set': {'reserved_ref': 1}}])\n",
         kosong, True),
        ("isian dari variabel yang tidak terbaca", "async def f(r, isi):\n    await db['inventory_rolls'].update_many({'id': r}, isi)\n",
         kosong, True),
        ("hanya catatan", "async def f(r):\n    await db.inventory_rolls.update_one({'id': r}, {'$set': {'catatan': 'x'}})\n", kosong, False),
        ("roll yang sudah tertahan", "async def f(r):\n    await db.inventory_rolls.update_one({'status': 'reserved'}, {'$set': {'grade': 'B'}})\n",
         kosong, False),
        ("salah catat: janjinya dihitung ulang", "async def f(r):\n    await db.inventory_rolls.update_one({'id': r}, {'$set': {'grade': 'B'}})\n"
         "    await hak_roll.sesudah_fakta([r])\n", kosong, False),
        ("roll dihapus", "async def f(r):\n    await db.inventory_rolls.delete_one({'id': r})\n", kosong, True),
        ("koleksi lain", "async def f(r):\n    await db.sales_orders.update_one({'id': r}, {'$set': {'status': 'x'}})\n", kosong, False),
        ("terdaftar dengan alasan", f"async def f(r):\n    {ambil}\n", izin, False),
        ("terdaftar tetapi sudah bertanya = basi", f"async def f(r):\n    await hak_roll.tolak([r])\n    {ambil}\n", izin, True),
        ("terdaftar tetapi tidak lagi menulis = basi", "async def f(r):\n    return r\n", izin, True),
        ("alasannya kosong", f"async def f(r):\n    {ambil}\n", {"diteruskan": {}, "dikecualikan": {"services/x.py::f": " "}}, True),
        ("pemanggil mesin tanpa bertanya", f"async def mesin(r):\n    {ambil}\nasync def g(r):\n    await mesin(r)\n", mesin, True),
        ("pemanggil mesin sesudah bertanya", f"async def mesin(r):\n    {ambil}\nasync def g(r):\n    h = await hak_roll.hitung([r], '')\n"
         "    await mesin(r)\n", mesin, False),
    ]
    gagal = []

    def periksa(nama: str, src: str, berkas: str, daftar: Dict[str, Dict[str, str]], merah: bool) -> None:
        p, h = pindai(src, berkas, {}, _nama_diteruskan(daftar["diteruskan"], berkas, src))
        salah = nilai(p, {(berkas, f): v for f, v in h.items()}, daftar)[0]
        cocok = bool(salah) == merah
        print(f"  {'ok  ' if cocok else 'GAGAL'} {'merah' if merah else 'hijau'}: {nama}" + ("" if cocok else f" — {salah}"))
        if not cocok:
            gagal.append(nama)

    for nama, isi, daftar, merah in kasus:
        periksa(nama, kepala + isi, "services/x.py", daftar, merah)
    daftar = baca_daftar()
    for rel, fungsi in (("services/stock_bucket_service.py", "move_rolls_by_qty"), ("services/production_service.py", ""),
                        ("services/repair_order_service.py", ""), ("services/roll_hold_service.py", "hold_roll"),
                        ("services/purchase_return_service.py", "")):
        src = (BACKEND / rel).read_text(encoding="utf-8")
        milik = {g: {k: v for k, v in d.items() if k.split("::")[0] == rel} for g, d in daftar.items()}
        periksa(f"{rel} apa adanya", src, rel, milik, False)
        periksa(f"{rel} tanpa `hak_roll`", re.sub(r"\bhak_roll\.", "lain.", src), rel, milik, True)
    print(f"{'GAGAL ' + str(len(gagal)) if gagal else 'LULUS'}: {len(kasus) + 10} kasus")
    return 1 if gagal else 0


if __name__ == "__main__":
    a = set(sys.argv[1:])
    sys.exit(self_test() if "--self-test" in a else run("--list" in a))
