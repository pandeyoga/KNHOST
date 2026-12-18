"""OPNAME-LILYSA — cetak ulang 48 label LILYSA dengan susunan label v3 dan EPC BARU (keputusan pemilik 18 Des 2026:
"Cetak ulang 48 dengan EPC baru"). Lewat endpoint resmi `POST /api/rfid/rolls/{roll}/replace-tag` (wms.approve):
tag lama dipensiunkan (EPC tidak dipakai lagi), tag baru `pending_print`, job cetak satu label per roll. Printer
(connector di PC) mencetak + menulis chip; tag baru aktif hanya bila baca balik ^HV cocok.

    python scripts/opname_awal/cetak_ulang_lilysa.py                     # cek: daftar roll & tahap
    python scripts/opname_awal/cetak_ulang_lilysa.py --terapkan --pertama  # hanya label #01, tunggu hasilnya
    python scripts/opname_awal/cetak_ulang_lilysa.py --terapkan --sisa     # #02–#48 berurutan, tunggu hasilnya

Aman diulang: roll yang sudah punya job "ganti tag" bertanda batch ini dilewati. Roll yang sedang dipesan / berpindah
ditolak ERP (batalkan pesanan uji cek muat dulu: bersihkan_uji_muat.py --terapkan).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lilysa_umum as U  # noqa: E402
from lilysa_umum import db  # noqa: E402

TANDA = "LABEL-V3-LILYSA-2026-12-18"
CATATAN = (f"Cetak ulang susunan label v3 (panjang besar kanan bawah, lot Excel, asal terpisah) atas keputusan pemilik "
           f"18 Des 2026 — EPC baru, label lama dicabut. [{TANDA}]")
SKU = "TMP-SY6T-2HITAM-A"


def jam() -> str:
    return time.strftime("%H:%M:%S")


async def daftar_roll():
    p = await db.products.find_one({"sku": SKU}, {"_id": 0, "id": 1})
    if not p:
        raise SystemExit(f"Produk {SKU} tidak ada.")
    rolls = await db.inventory_rolls.find({"product_id": p["id"], "owner_entity_id": U.PT},
                                          {"_id": 0, "id": 1, "roll_no": 1, "status": 1, "reserved_ref": 1,
                                           "active_movement": 1, "rfid_tag_id": 1, "dye_lot": 1,
                                           "length_remaining": 1}).sort("roll_no", 1).to_list(200)
    return rolls


async def job_batch(roll_id: str):
    return await _job_via_audit(roll_id)


async def _job_via_audit(roll_id: str):
    a = await db.audit_logs.find_one({"action": "rfid_tag_replaced", "entity_id": roll_id,
                                      "reason": {"$regex": TANDA}},
                                     {"_id": 0, "after": 1, "details": 1}, sort=[("timestamp", -1)])
    num = ((a or {}).get("after") or (a or {}).get("details") or {}).get("job_number")
    if not num:
        return None
    return await db.rfid_print_jobs.find_one({"job_number": num}, {"_id": 0, "id": 1, "job_number": 1, "status": 1,
                                                                    "items.status": 1})


async def tunggu(jobs, menit: int = 30) -> dict:
    batas = time.time() + menit * 60
    while True:
        hasil = {}
        for j in jobs:
            d = await db.rfid_print_jobs.find_one({"id": j}, {"_id": 0, "items.status": 1})
            st = ((d or {}).get("items") or [{}])[0].get("status")
            hasil[st] = hasil.get(st, 0) + 1
        final = sum(v for k, v in hasil.items() if k in ("confirmed", "failed", "unknown", "cancelled", "conflict"))
        print(f"[{jam()}] {hasil}", flush=True)
        if final >= len(jobs) or time.time() > batas:
            return hasil
        await asyncio.sleep(15)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--terapkan", action="store_true")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--pertama", action="store_true")
    g.add_argument("--sisa", action="store_true")
    ap.add_argument("--api", default=U.API_BAWAAN)
    a = ap.parse_args()
    rolls = await daftar_roll()
    print(f"[{jam()}] {len(rolls)} roll {SKU} · batch {TANDA}")
    target = rolls[:1] if a.pertama else rolls[1:] if a.sisa else rolls
    sudah, halangan = [], []
    for r in target:
        if await job_batch(r["id"]):
            sudah.append(r["roll_no"])
        elif r.get("reserved_ref") or (r.get("active_movement") or {}).get("id") or r.get("status") != "available":
            halangan.append(f"{r['roll_no']} ({r.get('status')}, dipesan {bool(r.get('reserved_ref'))})")
    print(f"  sasaran {len(target)} · sudah ber-job batch ini {len(sudah)} · terhalang {len(halangan)}")
    for h in halangan:
        print("   terhalang:", h)
    if not a.terapkan:
        print("Mode cek — tidak ada ubahan.")
        return 0
    if halangan:
        raise SystemExit("Ada roll terhalang (dipesan/berpindah) — batalkan pesanan uji dulu. Tidak ada yang diubah.")
    k = U.Klien(a.api, "cetak_ulang_lilysa")
    jobs = []
    try:
        await k.bersihkan_basi()
        wh = await U.cari_akun("wh.admin@kainnusantara.id")
        await k.masuk(wh)
        for i, r in enumerate(target):
            if r["roll_no"] in sudah:
                continue
            out = await k.call("POST", f"/rfid/rolls/{r['id']}/replace-tag", user=wh,
                               json={"reason_code": "print_issue", "note": CATATAN})
            j = out.get("job") or {}
            jobs.append(j.get("id"))
            print(f"[{jam()}]  {r['roll_no']} · {r.get('dye_lot') or '-'} · {r.get('length_remaining')} · job "
                  f"{j.get('job_number')} · EPC baru ..{(out.get('new_tag') or {}).get('epc', '')[-8:]}", flush=True)
    finally:
        await k.tutup()
    jobs = [j for j in jobs if j]
    if not jobs:
        print("Tidak ada job baru (semua sudah ber-job batch ini).")
        return 0
    hasil = await tunggu(jobs)
    ok = hasil.get("confirmed", 0) == len(jobs)
    print(f"[{jam()}] SELESAI: {hasil.get('confirmed', 0)}/{len(jobs)} label terkonfirmasi baca balik"
          + ("" if ok else " — ada yang belum: lihat Tag RFID › Antrean Printer › Perlu tindak lanjut"))
    return 0 if ok else 5


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
