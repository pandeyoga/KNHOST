#!/usr/bin/env python3
"""G2-E MK-3 (N11, keputusan pemilik O11-4) — LAPOR SAJA: kesiapan data sebelum `makloon.rantai_artikel` dinyalakan.

Pemilik: "Produk lama tanpa tahap atau kain dasar dilengkapi dulu sebelum aturan dinyalakan … sistem menyiapkan daftar
yang belum lengkap." Skrip ini menghitung, per PT, apa yang akan tertahan bila PT itu memakai mode "Menyimpang wajib
alasan dan izin":
  * produk aktif tanpa tahap;
  * artikel yang dibuat lewat makloon (rute makloon, SPK, atau sumber restock makloon) tanpa kain dasar;
  * artikel makloon tanpa rute di PT itu;
  * rute aktif yang tidak sesuai kain dasar (R11–R13);
  * SPK berjalan (draf, dikirim, sebagian) yang akan dianggap menyimpang bila dibuat hari ini.
Fungsinya SAMA dengan layar Master Produk › Alat data master › "Data rantai artikel" dan pemeriksaan SPK
(`services/article_chain_service.py`).

Skrip ini HANYA MEMBACA (tidak ada `--apply`). Melengkapi data = pekerjaan MD di Master Produk; menyalakan pengaturan per
PT = keputusan pemilik di Pusat Pengaturan (titik henti H3/H5).

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_11_29_mk3_rantai_artikel.py [--db kainnusantara] [--pt ent_ksc] [--json]
Kode keluar: 0 = tidak ada yang tertahan · 1 = ada data yang perlu dilengkapi / SPK yang akan menyimpang.
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

BACKEND = Path(__file__).resolve().parents[1] / "backend"
SPK_BERJALAN = ("draft", "in_process", "partially_received")


async def lapor(entity_id: str = "") -> Dict[str, Any]:
    """Hitungan per PT + SPK berjalan yang melanggar. Tidak menulis apa pun."""
    from db import db
    from services import article_chain_service as chain
    if entity_id:
        pts = [entity_id]
    else:
        pts = [e["id"] for e in await db.business_entities.find({"status": {"$ne": "archived"}},
                                                                 {"_id": 0, "id": 1}).to_list(None)]
    per_pt: Dict[str, Any] = {}
    for pt in pts:
        gaps = await chain.data_belum_lengkap(pt, kind="tanpa_tahap", limit=1)
        hitung = {k["kind"]: k["count"] for k in gaps["kinds"]}
        langgar: List[Dict[str, Any]] = []
        n = 0
        async for o in db.makloon_orders.find({"entity_id": pt, "status": {"$in": list(SPK_BERJALAN)}}, {"_id": 0}):
            steps = sorted(o.get("steps") or [], key=lambda s: int(s.get("seq") or 0))
            if not steps or not o.get("final_output_product_id"):
                continue
            n += 1
            hasil = await chain.periksa_spk(steps, final_pid=o["final_output_product_id"], entity_id=pt)
            if hasil["findings"]:
                langgar.append({"mko_id": o.get("id"), "mko_number": o.get("mko_number", ""),
                                "status": o.get("status", ""), "artikel": hasil["artikel"],
                                "kinds": sorted({f["kind"] for f in hasil["findings"]}),
                                "pesan": [f["message"] for f in hasil["findings"]]})
        langgar.sort(key=lambda r: r["mko_number"])
        per_pt[pt] = {**hitung, "mode_sekarang": gaps["mode"], "spk_berjalan_diperiksa": n,
                      "spk_berjalan_melanggar": langgar}
    return {"per_pt": per_pt}


def _ada_masalah(hasil: Dict[str, Any]) -> bool:
    return any(v.get("tanpa_tahap") or v.get("tanpa_kain_dasar") or v.get("tanpa_rute") or v.get("rute_tidak_sesuai")
               or v.get("spk_berjalan_melanggar") for v in hasil["per_pt"].values())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--db", default="", help="nama database (bawaan: DB_NAME di backend/.env)")
    ap.add_argument("--pt", default="", help="satu PT saja (bawaan: semua PT aktif)")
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
    hasil = asyncio.run(lapor(args.pt))
    if args.json:
        print(json.dumps(hasil, ensure_ascii=False, indent=2))
    else:
        for pt, v in hasil["per_pt"].items():
            print(f"\n== {pt} (mode sekarang: {v['mode_sekarang']}) ==")
            print(f"  Produk tanpa tahap ............... {v['tanpa_tahap']}")
            print(f"  Artikel makloon tanpa kain dasar . {v['tanpa_kain_dasar']}")
            print(f"  Artikel makloon tanpa rute ....... {v['tanpa_rute']}")
            print(f"  Rute tidak sesuai kain dasar ..... {v['rute_tidak_sesuai']}")
            print(f"  SPK berjalan diperiksa / menyimpang: {v['spk_berjalan_diperiksa']} / "
                  f"{len(v['spk_berjalan_melanggar'])}")
            for r in v["spk_berjalan_melanggar"][:50]:
                print(f"    {r['mko_number']:<20} {r['status']:<20} {', '.join(r['kinds'])}")
    return 1 if _ada_masalah(hasil) else 0


if __name__ == "__main__":
    sys.exit(main())
