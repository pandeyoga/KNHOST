#!/usr/bin/env python3
"""INV-QC-PESANAN-01 — QC yang diminta sales punya satu pintu, dari SPK-nya lahir sampai barangnya boleh berangkat.

KENAPA. Dulu hasilnya hanya satu tulisan di pesanan. Kabarnya menyuruh petugas QC membuat SPK yang tidak boleh dibuatnya, roll yang
tidak lolos tetap di pesanan, contoh berikutnya diundi lagi sampai kena roll yang bagus, dan gudang baru tahu saat menekan Kirim.

APA YANG DIPERIKSA (statik), di `services/` dan `routers/`:
  1. `qc_request.*` di pesanan hanya ditulis `services/qc_pesanan.py` (permintaan awalnya lahir bersama pesanannya);
  2. SPK `sales_order` hanya diterbitkan dari pintu itu;
  3. roll tidak lolos QC ditahan lewat `roll_ditolak_pesanan.tahan_gagal_qc`, bukan `pasang(…, rh.QC, …)` sendiri-sendiri;
  4. sambungannya masih ada: gerbang kirim, area muat, cek muat, kunci pesanan, job susulan, dan penutupan SPK.

Pakai: python scripts/guardrails/verify_qc_pesanan.py [--self-test]
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, G, Guard, R, X  # noqa: E402

PINTU = "services/qc_pesanan.py"
PENAHAN = "services/roll_ditolak_pesanan.py"
#: berkas → panggilan yang wajib tetap ada di sana.
SAMBUNGAN: Dict[str, List[str]] = {
    "services/loading_check_service.py": ["qc_pesanan.pastikan(", "qc_pesanan.pastikan_muat("],      # PP-03: mulai cek muat, di dalam kunci pesanan
    "routers/wms.py": ["qc_pesanan.pastikan_muat("],
    "routers/outbound_picking.py": ["qc_pesanan.untuk_layar("],
    "services/kunci_pesanan.py": ["from services.qc_pesanan import susulkan", "await susulkan("],
    "services/alert_ops_service.py": ["qc_pesanan.susulkan("],
    "services/inspection_service.py": ["qc_pesanan.putuskan(", "qc_pesanan.buat("],
}


def _teks(n: ast.AST) -> str:
    if isinstance(n, ast.Constant):
        return str(n.value)
    return str(n.values[0].value) if isinstance(n, ast.JoinedStr) and n.values and isinstance(n.values[0], ast.Constant) else ""


def periksa(nama: str, isi: str) -> List[str]:
    salah: List[str] = []
    for n in ast.walk(ast.parse(isi)):
        if isinstance(n, ast.Dict) and nama != PINTU:
            for k, v in zip(n.keys, n.values):
                if _teks(k) in ("$set", "$unset", "$push") and isinstance(v, ast.Dict):
                    salah += [f"{nama}:{kk.lineno} qc_request pesanan ditulis di luar {PINTU}" for kk in v.keys if kk is not None and _teks(kk).startswith("qc_request")]
        if not isinstance(n, ast.Call):
            continue
        fungsi = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if fungsi == "_new_doc" and nama != PINTU:
            jenis = next((k.value for k in n.keywords if k.arg == "kind"), None)
            if ast.unparse(jenis).split(".")[-1].strip("'\"") in ("KIND_SALES_ORDER", "sales_order") if jenis is not None else False:
                salah.append(f"{nama}:{n.lineno} SPK QC pesanan diterbitkan di luar {PINTU}: tidak mengikuti roll pesanannya")
        if fungsi == "pasang" and nama != PENAHAN and len(n.args) > 1 and ast.unparse(n.args[1]).split(".")[-1] == "QC":
            salah.append(f"{nama}:{n.lineno} roll tidak lolos QC ditahan di luar tahan_gagal_qc: pesanan pemakainya tidak diurus")
    return salah


def self_test() -> int:
    merah = [
        "await db.sales_orders.update_one({'id': i}, {'$set': {'qc_request.status': 'passed'}})",
        "await db.sales_orders.update_one({'id': i}, {'$set': {'qc_request': {'mode': 'none'}}})",
        "await db.sales_orders.update_one({'id': i}, {'$unset': {f'qc_request.{x}': ''}})",
        "doc = await ins._new_doc(kind=ins.KIND_SALES_ORDER, entity_id=e)",
        "doc = await _new_doc(kind='sales_order', entity_id=e)",
        "await rh.pasang(rid, rh.QC, 'cacat', aktor)"]
    hijau = [
        "await db.sales_orders.insert_one({'id': i, 'qc_request': {'mode': 'full'}})",
        "await db.sales_orders.find({'qc_request.mode': 'full'}).to_list(None)",
        "doc = await _new_doc(kind=kind, entity_id=e)",
        "doc = await _new_doc(kind=KIND_RANDOM_CHECK, entity_id=e)",
        "await rh.pasang(rid, rh.GUDANG, 'basah', aktor)"]
    gagal = [f"tidak tertangkap: {s}" for s in merah if not periksa("services/contoh.py", s)]
    gagal += [f"salah tuduh: {s} → {p}" for s in hijau if (p := periksa("services/contoh.py", s))]
    for g in gagal:
        print(f"{R}✗{X} {g}")
    print(f"{R}SELF-TEST GAGAL{X}" if gagal else f"{G}[SELF-TEST PASS]{X} {len(merah)} pelanggaran tertangkap, {len(hijau)} bentuk sah lolos.")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-QC-PESANAN-01", "QC yang diminta sales lewat satu pintu, dan barangnya menunggu hasilnya")
    for folder in ("services", "routers"):
        for f in sorted((BACKEND / folder).rglob("*.py")):
            g.bump()
            for x in periksa(str(f.relative_to(BACKEND)), f.read_text(encoding="utf-8")):
                g.add(x)
    for berkas, wajib in SAMBUNGAN.items():
        isi = (BACKEND / berkas).read_text(encoding="utf-8")
        for w in wajib:
            g.bump()
            if w not in isi:
                g.add(f"{berkas} tidak lagi memanggil `{w}`: barang bisa berangkat tanpa hasil QC, atau SPK-nya tertinggal dari pesanannya")
    return g.finish()


if __name__ == "__main__":
    raise SystemExit(main())
