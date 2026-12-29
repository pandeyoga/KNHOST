#!/usr/bin/env python3
"""INV-ATURAN-GUDANG-01 — barang masuk ke sebuah gudang hanya sesudah aturan gudangnya diperiksa (`placement_rules.tolak_bila_melanggar`).

KELAS CACAT YANG DICEGAH: gudang "hanya woven" menerima kain rajut lewat penerimaan PO, Barang Masuk Manual, hasil makloon, dan retur, karena hanya Pindah
Gudang dan penempatan yang memeriksa aturannya.

APA YANG DIPERIKSA (statik, `ast`): di `backend/routers/**` dan `backend/services/**`
  1. Fungsi yang melahirkan roll (`create_inbound_roll`, `inventory_rolls.insert_*`) atau mengganti `warehouse_id` roll (`inventory_rolls.update_*`,
     `find_one_and_update`, `transition`) memeriksa aturan gudangnya sendiri, atau tercatat di `baselines/aturan_gudang.json`:
       {"pintu": "berkas::fungsi"}  diperiksa lebih awal di situ, dan fungsi itu memang memeriksanya
       {"alasan": "..."}            barangnya tidak datang dari luar gudang itu
  2. `storage_rules` hanya dibaca `placement_rules.warehouse_rules`: tidak ada pemeriksa atau daftar aturan kedua.
Catatan yang tidak berlaku lagi = merah.

    python scripts/guardrails/verify_aturan_gudang.py [--self-test]
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard, ROOT  # noqa: E402
from verify_pemegang_roll import _nama, fungsi  # noqa: E402

DAFTAR = ROOT / "scripts" / "guardrails" / "baselines" / "aturan_gudang.json"
PINTU = {"tolak_bila_melanggar", "sebab_ditolak", "ditolak_gudang", "wajib_gudang_mau", "warehouse_violations", "violations"}
UBAH = {"update_one", "update_many", "find_one_and_update"}
LAHIR = {"insert_one", "insert_many"}
KOLOM = "warehouse_id"
#: Yang mengatur dan menampilkan aturan, bukan menilai barang.
ATURAN = {"services/placement_rules.py", "services/warehouse_profile_service.py", "services/kategori_rujukan.py", "routers/warehouses.py"}


def _kunci(d: ast.AST) -> Set[str]:
    return {k.value for k in d.keys if isinstance(k, ast.Constant)} if isinstance(d, ast.Dict) else set()


def _isi(n: ast.AST, variabel: Set[str]) -> bool:
    """Isian ini menulis kolom gudang: dict berkunci `warehouse_id`, atau variabel yang diisi begitu (langsung, disebar, atau disaring)."""
    if isinstance(n, ast.Dict):
        return KOLOM in _kunci(n) or any(k is None and _isi(v, variabel) for k, v in zip(n.keys, n.values))
    if isinstance(n, ast.DictComp):
        return any(isinstance(x, ast.Name) and x.id in variabel for g in n.generators for x in ast.walk(g.iter))
    if isinstance(n, ast.Name):
        return n.id in variabel
    return isinstance(n, (ast.IfExp, ast.BoolOp, ast.Call)) and any(_isi(x, variabel) for x in ast.iter_child_nodes(n))


def _memasukkan(semua: List[ast.AST]) -> int:
    """Baris pertama yang membawa roll masuk ke sebuah gudang, 0 = tidak ada."""
    var = {t.id for x in semua if isinstance(x, (ast.Assign, ast.AnnAssign)) and KOLOM in _kunci(x.value)
           for t in (x.targets if isinstance(x, ast.Assign) else [x.target]) if isinstance(t, ast.Name)}
    var |= {x.value.id for x in semua if isinstance(x, ast.Subscript) and isinstance(x.ctx, ast.Store) and isinstance(x.value, ast.Name)
            and isinstance(x.slice, ast.Constant) and x.slice.value == KOLOM}
    baris = []
    for x in semua:
        if not isinstance(x, ast.Call):
            continue
        nama, milik = _nama(x.func), _nama(x.func.value) if isinstance(x.func, ast.Attribute) else ""
        if nama == "create_inbound_roll" or (milik == "inventory_rolls" and nama in LAHIR):
            baris.append(x.lineno)
        elif nama == "transition":
            baris += [x.lineno for k in x.keywords if k.arg == "extra_set" and _isi(k.value, var)]
        elif milik == "inventory_rolls" and nama in UBAH:
            baris += [x.lineno for a in x.args[1:] for d in ast.walk(a) if isinstance(d, ast.Dict)
                      for k, v in zip(d.keys, d.values) if isinstance(k, ast.Constant) and k.value == "$set" and _isi(v, var)]
    return min(baris) if baris else 0


def periksa(sumber: Dict[str, str], daftar: Dict[str, Dict[str, str]]) -> Tuple[List[str], int]:
    masalah, terpakai, memeriksa, masuk, n = [], set(), set(), {}, 0
    for berkas, isi in sumber.items():
        pohon = ast.parse(isi)
        if berkas not in ATURAN and any(isinstance(x, ast.Constant) and x.value == "storage_rules" and not isinstance(getattr(x, "ctx", None), ast.Store)
                                        for x in _bacaan(pohon)):
            masalah.append(f"{berkas} membaca storage_rules sendiri. Pakai placement_rules (beraturan, sebab_ditolak, tolak_bila_melanggar).")
        for nama, f in fungsi(pohon):
            n += 1
            kunci, semua = f"{berkas}::{nama}", list(ast.walk(f))
            if any(isinstance(x, ast.Call) and _nama(x.func) in PINTU for x in semua):
                memeriksa.add(kunci)
            if baris := _memasukkan(semua):
                masuk[kunci] = baris
    for kunci, baris in masuk.items():
        if kunci in memeriksa:
            continue
        c = daftar.get(kunci)
        if c is None:
            masalah.append(f"{kunci}:{baris} membawa roll masuk gudang tanpa memeriksa aturannya. Panggil placement_rules.tolak_bila_melanggar sebelum menulis.")
            continue
        terpakai.add(kunci)
        for p in c.get("pintu", "").split(", ") if c.get("pintu") else []:
            if p not in memeriksa:
                masalah.append(f"{kunci}: pintunya {p} tidak (lagi) memeriksa aturan gudang.")
        if not c.get("pintu") and len(c.get("alasan", "").strip()) < 15:
            masalah.append(f"{kunci}: alasannya kosong di aturan_gudang.json.")
    masalah += [f"{k}: catatan di aturan_gudang.json tidak berlaku lagi. Hapus." for k in daftar if k not in terpakai]
    return sorted(set(masalah)), n


def _bacaan(pohon: ast.AST) -> List[ast.AST]:
    """Tetapan yang dipakai membaca: `x["…"]` dan `x.get("…")`."""
    out: List[ast.AST] = []
    for x in ast.walk(pohon):
        if isinstance(x, ast.Subscript) and isinstance(x.ctx, ast.Load):
            out.append(x.slice)
        elif isinstance(x, ast.Call) and _nama(x.func) == "get" and x.args:
            out.append(x.args[0])
    return out


def self_test() -> int:
    masuk = "async def f():\n    await _rs.transition(r, 'available', extra_set={'warehouse_id': w})"
    cek = "async def p():\n    await pr.tolak_bila_melanggar(w, [r])\n"
    uji = {
        "roll lahir": ("async def f():\n    await create_inbound_roll(p, w, o, 5)", {}, 1),
        "roll disisipkan": ("async def f():\n    await db.inventory_rolls.insert_one(d)", {}, 1),
        "ganti gudang": (masuk, {}, 1),
        "ganti gudang lewat variabel": ("async def f():\n    s = {'warehouse_id': w}\n    await db.inventory_rolls.update_one({'id': r}, {'$set': s})", {}, 1),
        "disusun dulu": ("async def f():\n    s = {}\n    s['warehouse_id'] = w\n    await _rs.transition(r, 'available', extra_set={**s})", {}, 1),
        "diperiksa": ("async def f():\n    await pr.tolak_bila_melanggar(w, [r])\n    await create_inbound_roll(p, w, o, 5)", {}, 0),
        "syarat saja": ("async def f():\n    await db.inventory_rolls.update_one({'warehouse_id': w}, {'$set': {'x': 1}})", {}, 0),
        "kolom lain dari variabelnya": ("async def f():\n    t = {'warehouse_id': w}\n    await db.inventory_rolls.update_one({}, {'$set': {'tag': t['id']}})", {}, 0),
        "disaring dulu": ("async def f():\n    u = {'warehouse_id': w}\n    await _rs.transition(r, 's', extra_set={k: v for k, v in u.items() if k})", {}, 1),
        "bukan roll": ("async def f():\n    await db.wms_tasks.update_one({}, {'$set': {'warehouse_id': w}})", {}, 0),
        "diperiksa lebih awal": (cek + masuk, {"services/a.py::f": {"pintu": "services/a.py::p"}}, 0),
        "pintunya hilang": (masuk, {"services/a.py::f": {"pintu": "services/a.py::p"}}, 1),
        "beralasan": (masuk, {"services/a.py::f": {"alasan": "rollnya dibelah di gudang yang sama"}}, 0),
        "tanpa alasan": (masuk, {"services/a.py::f": {}}, 1),
        "catatan basi": ("async def f():\n    return 1", {"services/a.py::f": {"alasan": "rollnya dibelah di gudang yang sama"}}, 1),
        "pemeriksa kedua": ("def f(w):\n    return w.get('storage_rules')", {}, 1),
        "menyebut kolomnya": ("KOLOM = ('storage_rules',)", {}, 0),
    }
    gagal = [f"{k}: {len(h)} temuan, seharusnya {harap}: {h}" for k, (s, d, harap) in uji.items() if len(h := periksa({"services/a.py": s}, d)[0]) != harap]
    print("\n".join(gagal) or f"SELF-TEST lulus ({len(uji)} contoh)")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-ATURAN-GUDANG-01", "barang masuk gudang hanya sesudah aturan gudangnya diperiksa")
    sumber = {str(p.relative_to(BACKEND)): p.read_text(encoding="utf-8") for d in ("routers", "services") for p in sorted((BACKEND / d).rglob("*.py"))}
    masalah, n = periksa(sumber, json.loads(DAFTAR.read_text(encoding="utf-8")))
    g.bump(n)
    for m in masalah:
        g.add(m)
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
