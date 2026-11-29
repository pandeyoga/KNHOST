#!/usr/bin/env python3
"""G1-D MK-0 (N10-01) — LAPOR SAJA: SPK makloon berjalan yang estimasi hasil akhirnya masih angka lama.

Sebelum perbaikan N10-01, sesudah langkah N diterima hanya langkah N+1 yang dihitung ulang; langkah N+2 dst. dan
`forecast.expected_finished_qty` tetap angka saat SPK dibuat. Kode baru menghitung ulang beruntun pada kejadian
berikutnya (terima / catat jasa / kirim beda qty), jadi SPK yang sedang berjalan saat kode baru dipasang bisa tetap basi
sampai langkah berikutnya diterima. Angka itu dibaca daftar Order Makloon ("est. hasil"), rincian SPK, buku bahan makloon,
Pesanan Khusus, dan "barang akan datang".

Skrip ini HANYA MEMBACA (tidak ada `--apply`): untuk tiap SPK `in_process`/`partially_received`, rumus yang sama
(`makloon_order_service._reestimate_next` + `_refresh_forecast`) dijalankan pada SALINAN di memori dari langkah terakhir
yang sudah dikirim/diterima, lalu dibandingkan dengan yang tersimpan. Menulis angka baru ke data nyata = keputusan
pemilik (titik henti H3); pembangun ulangnya adalah fungsi yang sama.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_11_29_mk0_estimasi_spk_berjalan.py [--db kainnusantara] [--json]
Kode keluar: 0 = semua sudah sejalan · 1 = ada SPK yang estimasinya basi.
"""
import argparse
import asyncio
import copy
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

BACKEND = Path(__file__).resolve().parents[1] / "backend"
BEDA = 0.01


async def cari(db=None) -> List[Dict[str, Any]]:
    """Baris SPK yang estimasinya berbeda dari hitung ulang (lihat docstring modul). Tidak menulis apa pun."""
    if db is None:
        from db import db as _db
        db = _db
    from services import makloon_order_service as mos
    out: List[Dict[str, Any]] = []
    async for o in db.makloon_orders.find({"status": {"$in": ["in_process", "partially_received"]}}, {"_id": 0}):
        steps = sorted(o.get("steps") or [], key=lambda s: int(s.get("seq") or 0))
        jangkar = [s for s in steps if s.get("status") in ("issued", "received")]
        if not jangkar:
            continue
        a = jangkar[-1]
        bawa = float((a.get("actual_output_qty") if a.get("status") == "received" else a.get("expected_output_qty"))
                     or 0)
        salinan = copy.deepcopy(o)
        await mos._reestimate_next(salinan, int(a.get("seq") or 0), bawa)
        mos._refresh_forecast(salinan)
        lama = float((o.get("forecast") or {}).get("expected_finished_qty") or 0)
        baru = float((salinan.get("forecast") or {}).get("expected_finished_qty") or 0)
        langkah = [{"seq": s1.get("seq"), "lama": s1.get("expected_output_qty"), "baru": s2.get("expected_output_qty")}
                   for s1, s2 in zip(sorted(o.get("steps") or [], key=lambda s: int(s.get("seq") or 0)),
                                     sorted(salinan.get("steps") or [], key=lambda s: int(s.get("seq") or 0)))
                   if abs(float(s1.get("expected_output_qty") or 0) - float(s2.get("expected_output_qty") or 0)) > BEDA]
        if abs(lama - baru) <= BEDA and not langkah:
            continue
        out.append({"entity_id": o.get("entity_id", ""), "mko_id": o.get("id"), "mko_number": o.get("mko_number", ""),
                    "status": o.get("status", ""), "dari_langkah": a.get("seq"), "unit": o.get("final_output_unit", ""),
                    "estimasi_akhir_lama": round(lama, 3), "estimasi_akhir_baru": round(baru, 3), "langkah": langkah})
    out.sort(key=lambda r: (r["entity_id"], r["mko_number"]))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--db", default="", help="nama database (bawaan: DB_NAME di backend/.env)")
    ap.add_argument("--json", action="store_true", help="cetak JSON, bukan tabel")
    args = ap.parse_args()
    sys.path.insert(0, str(BACKEND))
    try:
        from dotenv import load_dotenv
        load_dotenv(BACKEND / ".env")
    except ImportError:
        pass
    if args.db:
        os.environ["DB_NAME"] = args.db
    print(f"Basis data: {os.environ.get('DB_NAME', '?')} — hanya membaca.", file=sys.stderr)
    rows = asyncio.run(cari())
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    elif not rows:
        print("OK — estimasi semua SPK makloon berjalan sudah sejalan dengan hitung ulang beruntun.")
    else:
        print(f"TEMUAN: {len(rows)} SPK makloon berjalan dengan estimasi basi")
        for r in rows:
            print(f"  {r['entity_id']} · {r['mko_number']} ({r['status']}, dari langkah {r['dari_langkah']}) · "
                  f"estimasi akhir {r['estimasi_akhir_lama']:g} → {r['estimasi_akhir_baru']:g} {r['unit']} · "
                  f"langkah berubah: {', '.join(str(x['seq']) for x in r['langkah']) or '-'}")
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
