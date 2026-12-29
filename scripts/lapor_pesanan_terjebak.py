#!/usr/bin/env python3
"""PP-28 — pesanan lama yang berhenti di keadaan yang dulu tidak punya jalan keluar, beserta tombol penyelesaiannya. HANYA MEMBACA.

    python scripts/lapor_pesanan_terjebak.py                    # semua PT
    python scripts/lapor_pesanan_terjebak.py --pt ent_x         # satu PT
    python scripts/lapor_pesanan_terjebak.py --csv daftar.csv   # sekaligus disimpan sebagai berkas

Yang disebut: (1) pesanan draf dari "Lepas reservasi" yang sudah ditutup, dengan panjang kain yang masih dikuncinya dan uang yang sudah masuk;
(2) pesanan yang sudah di gudang tetapi tugas ambilnya tidak pernah lahir; (3) pesanan yang sudah lewat persetujuan, tetapi permintaan
persetujuannya masih menggantung. Semuanya diselesaikan orang lewat layar; tidak ada yang diubah skrip ini, dan setiap tulisan ditolak.
Menjalankannya pada DATA NYATA = keputusan pemilik (`00_ATURAN_EKSEKUSI.md` §6).
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]

from lapor_pesanan_akan_tertahan import tolak_tulisan  # noqa: E402

KOLOM = ("nomor", "pelanggan", "pt", "sebab", "umur_hari", "terkunci", "uang_masuk", "jalan_keluar")
JUDUL = {"nomor": "Nomor", "pelanggan": "Pelanggan", "pt": "PT", "sebab": "Keadaannya", "umur_hari": "Umur (hari)", "terkunci": "Kain terkunci",
         "uang_masuk": "Uang masuk", "jalan_keluar": "Cara menyelesaikannya"}


async def lapor(pt: str = "") -> List[Dict[str, Any]]:
    """Baris menurut `KOLOM`, yang tertua dulu."""
    from db import db
    from services.fulfillment_status import PRE_FULFILL, kurang_tugas
    from services.group_partner_service import entity_short
    from services.keep_pending import _umur
    from services.syarat_kirim import MATI, tertunda
    nama_pt = {e["id"]: entity_short(e) async for e in db.business_entities.find({}, {"_id": 0})}
    kunci: Dict[str, float] = {}
    out: List[Dict[str, Any]] = []
    for so in await db.sales_orders.find({"status": {"$nin": [*MATI, "shipped", "delivered"]}, **({"entity_id": pt} if pt else {})}, {"_id": 0}
                                         ).sort([("created_at", 1), ("id", 1)]).to_list(None):
        sebab = jalan = ""
        if so["status"] == "draft":
            sebab, jalan = "Draf, barangnya sudah dilepas", "Rincian pesanan: Pesan ulang barangnya, atau Batal"
            kunci[so["id"]] = round(sum([float(r.get("length_remaining") or 0) async for r in db.inventory_rolls.find({"reserved_ref.id": so["id"]})])
                                    + sum([float(x.get("qty") or 0) async for r in db.inventory_rolls.find({"length_reservations.ref.id": so["id"]})
                                           for x in r["length_reservations"] if x["ref"]["id"] == so["id"]]), 2)
        elif so["status"] not in PRE_FULFILL and not tertunda(so) and await kurang_tugas(so):
            sebab, jalan = "Sudah di gudang, tugas ambilnya belum ada", "Barang Keluar: Buat tugas ambil"
        elif so["status"] in {"approved", "confirmed", "partially_picked", "picked", "partially_shipped"} and any(
                p.get("status") == "pending" for p in so.get("pending_approvals") or []):
            sebab, jalan = "Sudah disetujui, tetapi ada persetujuan yang menggantung", "Pusat Persetujuan: putuskan (harga khusus ditolak, lalu Ubah pesanan)"
        if sebab:
            out.append({"nomor": so.get("number") or so["id"], "pelanggan": so.get("customer_name") or "", "pt": nama_pt.get(so.get("entity_id"), so.get("entity_id")),
                        "sebab": sebab, "umur_hari": _umur(so.get("created_at")), "terkunci": kunci.get(so["id"], 0) or "",
                        "uang_masuk": round(float(so.get("paid_total") or 0)) or "", "jalan_keluar": jalan})
    return out


async def jalankan(argv=None) -> int:
    p = argparse.ArgumentParser(description="Pesanan lama yang berhenti di keadaan tanpa jalan keluar (hanya membaca).")
    p.add_argument("--pt", default="", help="id satu PT")
    p.add_argument("--csv", default="", help="simpan juga ke berkas ini")
    a = p.parse_args(argv)
    from db import db
    tolak_tulisan(db.sales_orders)
    rows = await lapor(a.pt)
    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow([JUDUL[k] for k in KOLOM])
            w.writerows([[r[k] for k in KOLOM] for r in rows])
    lebar = {k: max([len(JUDUL[k]), *(len(str(r[k])) for r in rows)]) for k in KOLOM}
    for r in [JUDUL, *rows]:
        print("  ".join(str(r[k]).ljust(lebar[k]) for k in KOLOM).rstrip())
    print(f"\n{len(rows)} pesanan, {len({r['pelanggan'] for r in rows})} pelanggan. Tidak ada yang ditulis.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(jalankan()))
