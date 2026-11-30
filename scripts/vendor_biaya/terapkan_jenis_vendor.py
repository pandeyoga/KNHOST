#!/usr/bin/env python3
"""G5-B (F10; rancangan vendor biaya §6 "Terapkan") — ubah jenis pemasok lama menjadi NON-PRODUK dari daftar usulan yang
sudah DIPERIKSA pemilik. Bawaan UJI-KERING (tidak menulis apa pun); `--apply` menulis.

Menjalankan `--apply` di data nyata/VPS = keputusan pemilik (titik henti H3): cadangan basis data (K2) lebih dulu, lalu
jalankan uji-kering, periksa keluarannya, baru `--apply`.

Masukan: CSV dari `usulan_jenis_vendor.py --csv` dengan kolom `supplier_id` dan `jenis_baru` (hanya baris ber-`jenis_baru`
= `non_produk` yang diproses; kolom lain diabaikan). Per baris:
* ditolak bila pemasok tidak ada, entitas grup, sudah non-produk, atau masih punya PENAHAN ubah jenis (PO berjalan,
  kontrabon belum selesai, kontrak aktif, nota debit belum dipotong, sisa uang muka TERSEDIA di PT mana pun,
  jaminan terbuka, Uang Muka Pemasok yang belum dibayar, voucher biaya masuk terbuka) — penahan yang SAMA dengan layar
  ubah jenis;
* `--apply`: tulis `vendor_kind="non_produk"`, `entity_id="all"` (F4), `kind_changed_at/by`, jejak `audit_logs`
  (`supplier_kind_changed`, alasan dari `--alasan`). Tagihan, kas, dan jurnal TIDAK disentuh: tagihan lama tetap di
  Hutang Usaha sampai lunas (M21); jenis hutang tagihan dipotret saat dibuat.

Pakai (di dalam kontainer backend):
    python /app/scripts/vendor_biaya/terapkan_jenis_vendor.py --file usulan_disetujui.csv            # uji-kering
    python /app/scripts/vendor_biaya/terapkan_jenis_vendor.py --file usulan_disetujui.csv --apply \\
        --oleh "Nama Pemilik" --alasan "F10 daftar disetujui 2 Des"
Kode keluar: 0 = semua baris bisa/sudah diterapkan · 1 = ada baris ditolak.
"""
import argparse
import asyncio
import csv
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

BACKEND = Path(__file__).resolve().parents[2] / "backend"


def baca_csv(path: str) -> List[Dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as f:
        return [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


async def proses(baris: List[Dict[str, str]], *, apply: bool, oleh: str = "", alasan: str = "",
                 db=None) -> List[Dict[str, Any]]:
    """→ `[{supplier_id, nama, hasil: siap|diterapkan|ditolak|dilewati, sebab}]`. Tanpa `apply` tidak menulis apa pun."""
    if db is None:
        from db import db as _db
        db = _db
    from core_utils import now_iso
    from dependencies import audit
    from services import expense_vendor_service as evs
    from services import vendor_kind as vk
    out: List[Dict[str, Any]] = []
    for r in baris:
        sid = r.get("supplier_id", "")
        if (r.get("jenis_baru") or "").lower() != vk.NON_PRODUK:
            out.append({"supplier_id": sid, "nama": r.get("nama", ""), "hasil": "dilewati",
                        "sebab": "jenis_baru bukan non_produk"})
            continue
        sup = await db.suppliers.find_one({"id": sid}, {"_id": 0})
        if not sup:
            out.append({"supplier_id": sid, "nama": r.get("nama", ""), "hasil": "ditolak", "sebab": "pemasok tidak ada"})
            continue
        if sup.get("partner_kind") == "entity" or sup.get("group_entity_id"):
            out.append({"supplier_id": sid, "nama": sup.get("name", ""), "hasil": "ditolak", "sebab": "PT dalam grup"})
            continue
        if vk.non_produk(sup):
            out.append({"supplier_id": sid, "nama": sup.get("name", ""), "hasil": "dilewati",
                        "sebab": "sudah non-produk"})
            continue
        pen = await evs.penahan_ubah_jenis(sup, vk.NON_PRODUK)
        if pen:
            out.append({"supplier_id": sid, "nama": sup.get("name", ""), "hasil": "ditolak",
                        "sebab": "; ".join(p["kalimat"] for p in pen)})
            continue
        if not apply:
            out.append({"supplier_id": sid, "nama": sup.get("name", ""), "hasil": "siap",
                        "sebab": f"akan diubah ke non-produk (entity_id {sup.get('entity_id') or '-'} → all)"})
            continue
        now = now_iso()
        res = await db.suppliers.update_one(
            {"id": sid, "vendor_kind": sup.get("vendor_kind")},
            {"$set": {"vendor_kind": vk.NON_PRODUK, "entity_id": "all", "kind_changed_at": now,
                      "kind_changed_by": oleh or "skrip F10", "updated_at": now}})
        if not res.modified_count:
            out.append({"supplier_id": sid, "nama": sup.get("name", ""), "hasil": "ditolak",
                        "sebab": "data pemasok berubah saat diterapkan — jalankan ulang"})
            continue
        await audit(oleh or "skrip F10", "supplier_kind_changed", "supplier", sid,
                    {"vendor_kind": vk.NON_PRODUK, "entity_id": "all"},
                    reason=alasan or "F10 daftar usulan disetujui pemilik",
                    before={"vendor_kind": vk.jenis(sup), "entity_id": sup.get("entity_id")},
                    source="scripts/vendor_biaya/terapkan_jenis_vendor.py")
        out.append({"supplier_id": sid, "nama": sup.get("name", ""), "hasil": "diterapkan", "sebab": ""})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--file", required=True, help="CSV usulan yang sudah diperiksa (kolom supplier_id, jenis_baru)")
    ap.add_argument("--apply", action="store_true", help="TULIS perubahan (bawaan: uji-kering)")
    ap.add_argument("--oleh", default="", help="nama penanggung jawab (jejak)")
    ap.add_argument("--alasan", default="", help="alasan di jejak audit")
    ap.add_argument("--db", default="", help="nama database (bawaan: DB_NAME di backend/.env)")
    ap.add_argument("--json", action="store_true", help="cetak JSON")
    args = ap.parse_args()
    if args.apply and len(args.alasan.strip()) < 5:
        print("--apply butuh --alasan (min. 5 huruf).", file=sys.stderr)
        return 2
    sys.path.insert(0, str(BACKEND))
    try:
        from dotenv import load_dotenv
        load_dotenv(BACKEND / ".env")
    except ImportError:
        pass
    if args.db:
        os.environ["DB_NAME"] = args.db
    mode = "MENERAPKAN" if args.apply else "UJI-KERING (tidak menulis)"
    print(f"Basis data: {os.environ.get('DB_NAME', '?')} — {mode}.", file=sys.stderr)
    hasil = asyncio.run(proses(baca_csv(args.file), apply=args.apply, oleh=args.oleh, alasan=args.alasan))
    if args.json:
        print(json.dumps(hasil, ensure_ascii=False, indent=1))
    else:
        for h in hasil:
            print(f"{h['hasil']:<11} {h['supplier_id']:<24} {h['nama'][:40]:<40} {h['sebab']}")
    return 1 if any(h["hasil"] == "ditolak" for h in hasil) else 0


if __name__ == "__main__":
    sys.exit(main())
