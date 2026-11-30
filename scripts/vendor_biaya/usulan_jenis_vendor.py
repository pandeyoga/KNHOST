#!/usr/bin/env python3
"""G5-B (F10; rancangan vendor biaya §6 "Daftar usulan F10 (baca saja)") — LAPOR SAJA: daftar usulan pemasok lama yang
sebenarnya vendor biaya (non-produk).

Keputusan pemilik F10: "Pemasok lama yang sebenarnya vendor biaya: saya buat daftar usulan, Bapak cek, lalu jenisnya
diubah (data nyata)? Ya." M8: F10 dulu, lalu pindah saldo uang muka pemasok dipisah per jenis vendor. Menjalankannya di
data nyata/VPS dan menerapkannya adalah keputusan pemilik (titik henti H3) — skrip ini TIDAK PERNAH menulis.

Per pemasok berjenis produk (kosong = produk), dibaca:
* tanda PRODUK: jumlah PO, penerimaan barang (GRN), barang pemasok, kontrak aktif, tagihan ber-PO;
* tanda BIAYA: tagihan kampanye, kata kunci di nama/jenis barang (ATK, sewa, listrik, kurir, ekspedisi, iklan, cetak,
  jasa, …);
* sisa hutang terbuka (tagihan terposting belum lunas — tetap di Hutang Usaha 2-1100 sampai lunas, M21);
* PENAHAN ubah jenis (sama dengan layar ubah jenis `expense_vendor_service.penahan_ubah_jenis`): PO berjalan, kontrabon
  belum selesai, kontrak aktif, nota debit belum dipotong, sisa uang muka TERSEDIA di PT mana pun, jaminan terbuka,
  Uang Muka Pemasok yang belum dibayar, voucher biaya masuk terbuka.
Usulan: `non_produk` (ada tanda biaya, tanpa tanda produk sama sekali) · `periksa` (tanda campuran) · `tetap_produk`.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/vendor_biaya/usulan_jenis_vendor.py                 # tabel ringkas
    python /app/scripts/vendor_biaya/usulan_jenis_vendor.py --csv usulan.csv
    python /app/scripts/vendor_biaya/usulan_jenis_vendor.py --json
Berkas CSV yang sudah DIPERIKSA pemilik (kolom `supplier_id`, `jenis_baru`) menjadi masukan
`scripts/vendor_biaya/terapkan_jenis_vendor.py` (bawaan uji-kering).
Kode keluar: 0 = tidak ada usulan non_produk/periksa · 1 = ada usulan.
"""
import argparse
import asyncio
import csv
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

BACKEND = Path(__file__).resolve().parents[2] / "backend"
#: Kata kunci tanda biaya (nama pemasok / jenis barang). Daftar kerja skrip (bukan aturan bisnis aplikasi).
KATA_BIAYA = ("atk", "alat tulis", "sewa", "listrik", "pln", "pdam", "air minum", "kurir", "ekspedisi", "jne", "tiki",
              "j&t", "iklan", "cetak", "percetakan", "jasa", "konsultan", "kebersihan", "keamanan", "satpam",
              "internet", "telepon", "asuransi", "notaris", "service", "servis", "bengkel", "catering", "konsumsi")
KOLOM = ("supplier_id", "kode", "nama", "entity_id", "goods_type", "po", "grn", "barang_pemasok", "kontrak",
         "tagihan_po", "tagihan_kampanye", "sisa_hutang", "kata_kunci", "usulan", "alasan", "penahan", "jenis_baru")


def _kata(teks: str) -> List[str]:
    t = (teks or "").lower()
    return [k for k in KATA_BIAYA if re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", t)]


async def _hitung(db, coll: str, q: Dict[str, Any]) -> int:
    return await db[coll].count_documents(q)


async def penahan(db, sup: Dict[str, Any]) -> List[str]:
    """Penahan ubah jenis ke non-produk (kalimat). Dipakai juga skrip terapkan."""
    from services import expense_vendor_service as evs
    from services import vendor_kind as vk
    return [p["kalimat"] for p in await evs.penahan_ubah_jenis(sup, vk.NON_PRODUK)]


async def cari(db=None) -> List[Dict[str, Any]]:
    """Baris usulan (lihat docstring modul). `db` kosong → koneksi aplikasi (`db.db`). Tidak menulis."""
    if db is None:
        from db import db as _db
        db = _db
    from services import vendor_kind as vk
    out: List[Dict[str, Any]] = []
    async for s in db.suppliers.find(vk.Q_PRODUK, {"_id": 0}).sort("name", 1):
        if s.get("partner_kind") == "entity" or s.get("group_entity_id"):
            continue   # PT dalam grup bukan kandidat
        sid = s["id"]
        po = await _hitung(db, "purchase_orders", {"supplier_id": sid})
        grn = await _hitung(db, "goods_receipts", {"supplier_id": sid})
        brg = await _hitung(db, "supplier_items", {"supplier_id": sid})
        kontrak = await _hitung(db, "supplier_contracts", {"partner_id": sid, "status": "active"})
        tag_po = await _hitung(db, "vendor_bills", {"supplier_id": sid, "po_id": {"$nin": ["", None]}})
        tag_kmp = await _hitung(db, "vendor_bills", {"supplier_id": sid, "bill_type": "campaign_expense"})
        sisa = 0.0
        async for b in db.vendor_bills.find({"supplier_id": sid, "status": "posted"},
                                            {"_id": 0, "grand_total": 1, "amount_paid": 1}):
            sisa += max(0.0, float(b.get("grand_total") or 0) - float(b.get("amount_paid") or 0))
        kata = sorted(set(_kata(s.get("name", "")) + _kata(s.get("goods_type", ""))))
        tanda_produk = po + grn + brg + kontrak + tag_po
        tanda_biaya = len(kata) + tag_kmp
        if tanda_biaya and not tanda_produk:
            usulan, alasan = "non_produk", "ada tanda biaya, tanpa tanda produk"
        elif tanda_biaya and tanda_produk:
            usulan, alasan = "periksa", "tanda biaya dan produk bercampur"
        else:
            usulan, alasan = "tetap_produk", "tanpa tanda biaya"
        pen = await penahan(db, s) if usulan != "tetap_produk" else []
        out.append({"supplier_id": sid, "kode": s.get("code", ""), "nama": s.get("name", ""),
                    "entity_id": s.get("entity_id", ""), "goods_type": s.get("goods_type", ""), "po": po, "grn": grn,
                    "barang_pemasok": brg, "kontrak": kontrak, "tagihan_po": tag_po, "tagihan_kampanye": tag_kmp,
                    "sisa_hutang": round(sisa, 2), "kata_kunci": ", ".join(kata), "usulan": usulan, "alasan": alasan,
                    "penahan": "; ".join(pen), "jenis_baru": ""})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--db", default="", help="nama database (bawaan: DB_NAME di backend/.env)")
    ap.add_argument("--json", action="store_true", help="cetak JSON")
    ap.add_argument("--csv", default="", help="tulis usulan ke berkas CSV ini (berkas lokal; basis data tidak ditulis)")
    ap.add_argument("--semua", action="store_true", help="ikutkan baris 'tetap_produk'")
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
    tampil = rows if args.semua else [r for r in rows if r["usulan"] != "tetap_produk"]
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(KOLOM))
            w.writeheader()
            w.writerows(tampil)
        print(f"Usulan ditulis ke {args.csv} ({len(tampil)} baris). Isi kolom jenis_baru (non_produk) untuk baris yang "
              "disetujui, lalu jalankan terapkan_jenis_vendor.py (bawaan uji-kering).", file=sys.stderr)
    if args.json:
        print(json.dumps(tampil, ensure_ascii=False, indent=1))
    else:
        for r in tampil:
            print(f"{r['usulan']:<13} {r['kode'] or r['supplier_id']:<14} {r['nama'][:40]:<40} PO {r['po']} · GRN "
                  f"{r['grn']} · kampanye {r['tagihan_kampanye']} · kata [{r['kata_kunci']}] · sisa hutang "
                  f"Rp {r['sisa_hutang']:,.0f}".replace(",", ".") + (f" · PENAHAN: {r['penahan']}" if r["penahan"] else ""))
    print("Mode lapor: tidak ada yang ditulis ke basis data.")
    return 1 if any(r["usulan"] != "tetap_produk" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
