#!/usr/bin/env python3
"""INV-MUAT-01 — barang hanya berangkat sesudah roll yang memang naik truk diperiksa, per kiriman.

KENAPA. Cek muat, label, dan izin berangkat dulu dihitung dari semua roll yang dipegang pesanan di gudang itu. Akibatnya kiriman yang
sudah siap tertahan roll yang masih di rak, dan izin untuk satu kiriman ikut membebaskan kiriman lain. Pemeriksaannya juga selesai
sebelum surat jalan mulai ditulis, jadi roll yang diambil di antaranya ikut berangkat tanpa diperiksa.

APA YANG DIPERIKSA (statik), di `services/` dan `routers/`:
  1. setiap pemanggil `dispatch_guard` menyebut kiriman atau tugasnya (argumen ke-3, `rencana_id=`, atau `task_id=`);
  2. Berangkat dan Serahkan (`terbit_sj.berlakukan`) menilai cek muat tiap kiriman di dalam kunci semua pesanannya, dengan daftar roll truk itu:
     `dispatch_guard(…, roll)` sebelum `berlakukan`, di blok `kunci_pesanan` yang sama;
  3. hasil cek muat (`loading_check`, `loading_checks`, `loading_checks_kiriman`, `loading_checks_truk`) hanya ditulis `loading_check_service`;
  4. PP-03 — penerbit lama tidak dipanggil dari `routers/` (jalannya hanya pengiriman: `verify_alur_kirim.py`);
  5. PP-03 — daftar roll truk (`perjalanan_kirim.muatan[].roll`) hanya ditulis `daftar_muat`, dan alamat kirim per barang tidak hidup lagi.
  6. kewajiban cek muat gudang (`wajib_cek`) ditanyakan juga saat pindah gudang dan bahan makloon keluar (PG-987);
  7. PP-03 — surat jalan yang penerbitannya terhenti dituntaskan setiap kali pesanannya dikunci: `kunci_pesanan(..., terbit=False)` hanya
     boleh di `terbit_sj`, `batal_sj`, dan fungsi yang memanggil `terbit_sj.bereskan` sendiri; dan roll satu truk hanya diangkat sesudah nomor dan kunci tugasnya siap (`angkat_roll(sebelum=)`).

Pakai: python scripts/guardrails/verify_cek_muat.py [--self-test]
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, G, Guard, R, X  # noqa: E402

PINTU = "loading_check_service.py"
#: nama fungsi penerbit → modul asalnya. Nama yang sama di modul lain (`incentive_…terbitkan`) bukan surat jalan.
PENERBIT = {"terbitkan": "terbit_sj", "dispatch_task": "shipment_service", "dispatch_order_batch": "shipment_service"}
HASIL = re.compile(r"^(loading_check|loading_checks|loading_checks_kiriman|loading_checks_truk)(\.|$)")
DAFTAR = "daftar_muat.py"
ROLL_TRUK = re.compile(r"^muatan\.[^ ]*\.roll(\.|$)")
URUS_SENDIRI = ("terbit_sj.py", "batal_sj.py")
TUTUP = re.compile(r"""@router\.post\(\s*["']/outbound/tasks/\{task_id\}/dispatch["']""")


def _nama(n: ast.AST) -> str:
    return n.attr if isinstance(n, ast.Attribute) else n.id if isinstance(n, ast.Name) else ""


def _alias(pohon: ast.AST) -> dict:
    """Nama di berkas ini → fungsi penerbit surat jalan yang ditunjuknya (`_batch`, `terbit_sj.terbitkan`)."""
    out = {}
    for n in ast.walk(pohon):
        if isinstance(n, ast.ImportFrom):
            modul = (n.module or "").rsplit(".", 1)[-1]
            for a in n.names:
                if PENERBIT.get(a.name) == modul:
                    out[a.asname or a.name] = a.name
                for fungsi, asal in PENERBIT.items():
                    if a.name == asal:
                        out[f"{a.asname or a.name}.{fungsi}"] = fungsi
    return out


def _kunci(kk: ast.AST) -> str:
    """Nama kolom sebuah tulisan; bagian yang dihitung ditulis `*` (`muatan.{i}.roll.{w}` → `muatan.*.roll.*`)."""
    if isinstance(kk, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else "*" for v in kk.values)
    return str(kk.value) if isinstance(kk, ast.Constant) else ""


def _panggilan(n: ast.AST, nama: str) -> List[ast.Call]:
    return [x for x in ast.walk(n) if isinstance(x, ast.Call) and _nama(x.func) == nama]


def periksa(nama: str, isi: str, router: bool) -> List[str]:
    pohon, salah = ast.parse(isi), []
    urus = {id(c) for f in ast.walk(pohon) if isinstance(f, ast.AsyncFunctionDef) and any("terbit_sj" in ast.dump(b.func) for b in _panggilan(f, "bereskan")) for c in _panggilan(f, "kunci_pesanan")}
    for f in ast.walk(pohon):
        if not isinstance(f, ast.AsyncFunctionDef) or nama.endswith("terbit_sj.py"):
            continue
        for b in _panggilan(f, "berlakukan"):
            if "terbit_sj" not in ast.dump(b.func):
                continue
            blok = [w for w in ast.walk(f) if isinstance(w, ast.AsyncWith) and any(_panggilan(i.context_expr, "kunci_pesanan") for i in w.items) and b in ast.walk(w)]
            if not any(len(g.args) + len(g.keywords) >= 6 and g.lineno < b.lineno for w in blok for g in _panggilan(w, "dispatch_guard")):
                salah.append(f"{nama}:{b.lineno} surat jalan berlaku tanpa dispatch_guard (dengan daftar rollnya) di dalam kunci pesanan yang sama")
    if router and TUTUP.search(isi):
        salah.append(f"{nama} kirim per barang hidup lagi (A08): surat jalan terbit satu muatan lewat terbit_sj")
    alias = _alias(pohon)
    for n in ast.walk(pohon):
        if isinstance(n, ast.Call):
            f = n.func
            kunci = f"{f.value.id}.{f.attr}" if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else _nama(f)
            kw = {k.arg: k.value for k in n.keywords}
            if _nama(f) == "dispatch_guard" and len(n.args) < 3 and not {"rencana_id", "task_id"} & set(kw):
                salah.append(f"{nama}:{n.lineno} dispatch_guard tanpa kiriman atau tugasnya: semua muatan gudang itu ikut dituntut")
            if _nama(f) in ("kunci_pesanan", "kunci_tuntas") and "terbit" in kw and not nama.endswith(URUS_SENDIRI) and id(n) not in urus:
                salah.append(f"{nama}:{n.lineno} kunci pesanan dengan terbit=: surat jalan yang terhenti dilewati, jadi rollnya bisa keluar tanpa surat jalan")
            if _nama(f) == "angkat_roll" and "sebelum" not in kw:
                salah.append(f"{nama}:{n.lineno} angkat_roll tanpa sebelum=: roll keluar sebelum tugas gudangnya dikunci")
            if router and kunci in alias:
                salah.append(f"{nama}:{n.lineno} {alias[kunci]} dipanggil dari rute: barang keluar terpisah dari isi truknya")
        if not isinstance(n, ast.Dict):
            continue
        for k, v in zip(n.keys, n.values):
            if isinstance(k, ast.Constant) and k.value in ("$set", "$unset", "$push") and isinstance(v, ast.Dict):
                for kk in v.keys:
                    teks = _kunci(kk)
                    if HASIL.match(teks) and not nama.endswith(PINTU):
                        salah.append(f"{nama}:{kk.lineno} hasil cek muat ditulis di luar {PINTU}")
                    if ROLL_TRUK.match(teks) and not nama.endswith(DAFTAR):
                        salah.append(f"{nama}:{kk.lineno} daftar roll truk ditulis di luar {DAFTAR}")
    return salah


def self_test() -> int:
    merah = [
        ("await lc.dispatch_guard(oid, wid)", False),
        ("from services import terbit_sj\nawait terbit_sj.terbitkan(oid, wid, aktor, rencana_id=r)", True),
        ("from services.shipment_service import dispatch_order_batch as _batch\nawait _batch(oid, wid, 'x', r)", True),
        ("from services.shipment_service import dispatch_task\nawait dispatch_task(t, None, 'x', cek_muat=False)", True),
        ("await db.sales_orders.update_one({'id': i}, {'$set': {'loading_check': lc}})", False),
        ("await db.sales_orders.update_one({'id': i}, {'$set': {f'loading_checks_kiriman.{w}': lc}})", False),
        ("from services import terbit_sj\nawait terbit_sj.terbitkan(oid, wid, aktor, roll_ids=x, cek_muat=True)", True),
        ("async def f():\n    async with kunci_pesanan(ids, 'x'):\n        await terbit_sj.berlakukan(p, k, a, tahap='berangkat')", False),
        ("async def f():\n    await dispatch_guard(o, w, r, '', p, ids)\n    async with kunci_pesanan(ids, 'x'):\n        await terbit_sj.berlakukan(p, k, a, tahap='berangkat')", False),
        ("async def f():\n    async with kunci_pesanan(ids, 'x'):\n        await dispatch_guard(o, w, r)\n        await terbit_sj.berlakukan(p, k, a, tahap='berangkat')", False),
        ("@router.post('/outbound/tasks/{task_id}/dispatch')\nasync def kirim(task_id): ...", True),
        ("await db.perjalanan_kirim.update_one({'id': p}, {'$set': {f'muatan.{i}.roll.{w}': isi}})", False),
        ("async def f():\n    async with kunci_pesanan(oid, 'membatalkan', terbit=False):\n        pass", False),
        ("await angkat_roll(oid, baris)", False)]
    hijau = [
        ("await lc.dispatch_guard(oid, wid, rid)\nawait lc.dispatch_guard(oid, wid, task_id=t)", True),
        ("async def f():\n    async with kunci_pesanan(ids, 'x', terbit=False):\n        await terbit_sj.bereskan(o)\n        await dispatch_guard(o, w, r, '', p, roll_ids=ids)\n        await terbit_sj.berlakukan(p, k, a, tahap='berangkat')", False),
        ("await db.perjalanan_kirim.update_one({'id': p}, {'$set': {'muatan': semua}})", False),
        ("from services import interco_charge_service as icc\nawait icc.terbitkan(run, aktor)", True),
        ("async def f():\n    async with kunci_pesanan(oid, 'membatalkan', tunggu=3):\n        await angkat_roll(oid, baris, sebelum=siap)", False),
        ("await db.rfid_verify_sessions.find_one({'kind': 'loading_check'})", False)]
    gagal = [f"tidak tertangkap: {s}" for s, r in merah if not periksa("contoh.py", s, r)]
    gagal += [f"salah tuduh: {s} → {p}" for s, r in hijau if (p := periksa("contoh.py", s, r))]
    for g in gagal:
        print(f"{R}✗{X} {g}")
    print(f"{R}SELF-TEST GAGAL{X}" if gagal else f"{G}[SELF-TEST PASS]{X} {len(merah)} pelanggaran tertangkap, {len(hijau)} bentuk sah lolos.")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-MUAT-01", "Roll yang naik truk diperiksa per kiriman, juga di dalam kunci pesanan")
    guard = penerbit = 0
    for folder in ("services", "routers"):
        for f in sorted((BACKEND / folder).rglob("*.py")):
            isi = f.read_text(encoding="utf-8")
            guard += isi.count(".dispatch_guard(")
            penerbit += isi.count("terbit_sj.berlakukan(")
            g.bump()
            for x in periksa(str(f.relative_to(BACKEND)), isi, folder == "routers"):
                g.add(x)
    for nama in ("muat_pindah.py", "makloon_daftar_kirim.py"):
        if "wajib_cek(" not in (BACKEND / "services" / nama).read_text(encoding="utf-8"):
            g.add(f"services/{nama} tidak menanyakan kewajiban cek muat gudangnya: barang keluar tanpa dicek walaupun gudangnya mewajibkan")
    if not penerbit:
        g.add(f"pintunya tidak ditemukan (dispatch_guard {guard}, berlakukan {penerbit}): namanya berubah, sesuaikan penjaga ini")
    return g.finish()


if __name__ == "__main__":
    raise SystemExit(main())
