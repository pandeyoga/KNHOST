#!/usr/bin/env python3
"""PP-28 — pesanan lama yang berhenti di keadaan yang dulu tidak punya jalan keluar, beserta tombol penyelesaiannya. HANYA MEMBACA.

    python scripts/lapor_pesanan_terjebak.py                    # semua PT
    python scripts/lapor_pesanan_terjebak.py --pt ent_x         # satu PT
    python scripts/lapor_pesanan_terjebak.py --tanpa-tugas      # hanya (2), untuk dijalankan SEBELUM versi alur kirim dipasang
    python scripts/lapor_pesanan_terjebak.py --csv daftar.csv   # sekaligus disimpan sebagai berkas

Yang disebut: (1) pesanan draf dari "Lepas reservasi" yang sudah ditutup, dengan panjang kain yang masih dikuncinya dan uang yang sudah masuk;
(2) pesanan yang sudah dilepas ke gudang dan memegang barang, tetapi tugas ambilnya tidak pernah lahir dan tidak bertanda tertahan syarat bayar, juga yang
sudah tertulis Dikirim padahal masih ada barang yang tidak pernah diminta diambil; (3) pesanan yang sudah lewat persetujuan, tetapi permintaan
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

KOLOM = ("nomor", "pelanggan", "pt", "sebab", "barang", "umur_hari", "terkunci", "uang_masuk", "jalan_keluar", "id")
JUDUL = {"nomor": "Nomor", "pelanggan": "Pelanggan", "pt": "PT", "sebab": "Keadaannya", "barang": "Belum diminta", "umur_hari": "Umur (hari)", "terkunci": "Kain terkunci",
         "uang_masuk": "Uang masuk", "jalan_keluar": "Cara menyelesaikannya", "id": "Id pesanan"}
TANPA_TUGAS = "Sudah di gudang, tugas ambilnya belum ada"
TERLANJUR = "Tertulis Dikirim, tetapi ada barang yang tidak pernah diminta diambil"
UBAH = "Rincian pesanan, Ubah pesanan: ubah jumlah barang itu lalu kembalikan; tugas ambilnya lahir bersama perubahannya"
LEWAT_LAMA = "Lewat alamat lama sebelum pemasangan (lihat catatan di bawah); tidak ada tombolnya"
DITERUSKAN = "Sedang diteruskan sistem. Jalankan lagi beberapa menit lagi; bila masih ada, laporkan"
CATATAN = """
Melengkapi tugas ambil sebelum versi alur kirim dipasang: POST /api/wms/tasks/outbound-from-order/{id pesanan}, izin membuat tugas gudang. Satu tekanan
melengkapi semua barang pesanan itu, aman diulang, dan yang terlanjur tertulis Dikirim kembali menjadi Dikirim sebagian. Sesudah versi itu dipasang alamat
ini ditutup: yang masih berjalan dilengkapi lewat Ubah pesanan, sedangkan yang tertulis Dikirim dan potongan contohnya tidak punya jalan lain. Jadi kosongkan daftar ini
lebih dulu."""


async def _dipegang(oid: str) -> float:
    """Panjang kain di gudang yang masih atas nama pesanan ini: roll utuh dan bagian yang belum dipotong."""
    from db import db
    from services.roll_service import RELEASABLE_HELD_STATUSES
    return round(sum([float(r.get("length_remaining") or 0) async for r in db.inventory_rolls.find({"reserved_ref.id": oid, "status": {"$in": list(RELEASABLE_HELD_STATUSES)}})])
                 + sum([float(x.get("qty") or 0) async for r in db.inventory_rolls.find({"length_reservations.ref.id": oid}) for x in r["length_reservations"] if x["ref"]["id"] == oid]), 2)


async def _belum_diminta(so: Dict[str, Any], tugas: List[Dict[str, Any]]) -> Dict[str, str]:
    """{} = tugas ambilnya lengkap, atau sedang ditahan syarat bayar."""
    from services.fulfillment_status import PRE_FULFILL, belum_bertugas
    from services.syarat_kirim import LANJUT, tertunda
    if so["status"] in PRE_FULFILL or tertunda(so):
        return {}
    alokasi, contoh = belum_bertugas(so, tugas)
    if not alokasi and not contoh:
        return {}
    terlanjur = so["status"] in ("shipped", "delivered")
    if terlanjur and not await _dipegang(so["id"]):      # data lama yang keluar tanpa tugas: barangnya memang sudah tidak di gudang
        return {}
    satuan = {i.get("product_id"): (i.get("product_name") or i.get("sku") or i.get("product_id"), i.get("base_unit") or i.get("unit") or "") for i in so.get("items") or []}
    sebut = [(a.get("product_id"), a.get("quantity"), "") for a in alokasi] + [(i["product_id"], i.get("base_quantity") or i.get("quantity"), " (contoh)") for i in contoh]
    return {"sebab": TERLANJUR if terlanjur else TANPA_TUGAS,
            "barang": ", ".join(f"{satuan.get(p, (p, ''))[0]} {float(q or 0):g} {satuan.get(p, ('', ''))[1]}".strip() + c for p, q, c in sebut),
            "jalan_keluar": DITERUSKAN if so.get("saga_lock") or so.get(LANJUT) else UBAH if alokasi and not terlanjur and so.get("order_type") != "sample" else LEWAT_LAMA}


async def lapor(pt: str = "", tanpa_tugas: bool = False) -> List[Dict[str, Any]]:
    """Baris menurut `KOLOM`, yang tertua dulu. `tanpa_tugas` = hanya yang tugas ambilnya tidak pernah lahir."""
    from db import db
    from services.group_partner_service import entity_short
    from services.keep_pending import _umur
    from services.syarat_kirim import MATI
    nama_pt = {e["id"]: entity_short(e) async for e in db.business_entities.find({}, {"_id": 0})}
    kunci: Dict[str, float] = {}
    tugas: Dict[str, List[Dict[str, Any]]] = {}
    async for t in db.wms_tasks.find({"flow_type": "outbound"}, {"_id": 0, "order_id": 1, "allocation_id": 1, "product_id": 1, "line_product_id": 1, "quantity": 1, "task_subtype": 1}):
        tugas.setdefault(t.get("order_id") or "", []).append(t)
    out: List[Dict[str, Any]] = []
    for so in await db.sales_orders.find({"status": {"$nin": [*MATI]}, **({"entity_id": pt} if pt else {})}, {"_id": 0}
                                         ).sort([("created_at", 1), ("id", 1)]).to_list(None):
        sebab = jalan = barang = ""
        if kurang := await _belum_diminta(so, tugas.get(so["id"], [])):
            sebab, jalan, barang = kurang["sebab"], kurang["jalan_keluar"], kurang["barang"]
            kunci[so["id"]] = await _dipegang(so["id"])
        elif tanpa_tugas:
            continue
        elif so["status"] == "draft":
            sebab, jalan = "Draf, barangnya sudah dilepas", "Rincian pesanan: Pesan ulang barangnya, atau Batal"
            kunci[so["id"]] = await _dipegang(so["id"])
        elif so["status"] in {"approved", "confirmed", "partially_picked", "picked", "partially_shipped"} and any(
                p.get("status") == "pending" for p in so.get("pending_approvals") or []):
            sebab, jalan = "Sudah disetujui, tetapi ada persetujuan yang menggantung", "Pusat Persetujuan: putuskan (harga khusus ditolak, lalu Ubah pesanan)"
        if sebab:
            out.append({"nomor": so.get("number") or so["id"], "pelanggan": so.get("customer_name") or "", "pt": nama_pt.get(so.get("entity_id"), so.get("entity_id")),
                        "sebab": sebab, "barang": barang, "umur_hari": _umur(so.get("created_at")), "terkunci": kunci.get(so["id"], 0) or "",
                        "uang_masuk": round(float(so.get("paid_total") or 0)) or "", "jalan_keluar": jalan, "id": so["id"]})
    return out


async def jalankan(argv=None) -> int:
    p = argparse.ArgumentParser(description="Pesanan lama yang berhenti di keadaan tanpa jalan keluar (hanya membaca).")
    p.add_argument("--pt", default="", help="id satu PT")
    p.add_argument("--tanpa-tugas", action="store_true", help="hanya pesanan yang tugas ambilnya tidak pernah lahir")
    p.add_argument("--csv", default="", help="simpan juga ke berkas ini")
    a = p.parse_args(argv)
    from db import db
    tolak_tulisan(db.sales_orders)
    rows = await lapor(a.pt, a.tanpa_tugas)
    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow([JUDUL[k] for k in KOLOM])
            w.writerows([[r[k] for k in KOLOM] for r in rows])
    lebar = {k: max([len(JUDUL[k]), *(len(str(r[k])) for r in rows)]) for k in KOLOM}
    for r in [JUDUL, *rows]:
        print("  ".join(str(r[k]).ljust(lebar[k]) for k in KOLOM).rstrip())
    print(f"\n{len(rows)} pesanan, {len({r['pelanggan'] for r in rows})} pelanggan. Tidak ada yang ditulis.")
    if any(r["sebab"] in (TANPA_TUGAS, TERLANJUR) for r in rows):
        print(CATATAN)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(jalankan()))
