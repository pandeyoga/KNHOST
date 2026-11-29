#!/usr/bin/env python3
"""G1-D MK-0 (N9-01) — LAPOR SAJA: tagihan jasa makloon yang telanjur dibatalkan dari Hutang › Tagihan.

Sebelum pagar N9-01 (`makloon_ap_service.alasan_tolak_batal`), tagihan jasa makloon berstatus "menunggu faktur" bisa
dibatalkan dari Hutang › Tagihan tanpa membalik jurnal GR/IR-nya (Dr 1-1350 / Cr 2-1150, `subcon_service`). Akibatnya
sisa GR/IR SPK menggantung, faktur mitra tidak bisa dicocokkan lagi, dan hutang tidak pernah lahir.

Skrip ini HANYA MEMBACA (tidak ada `--apply`, tidak menulis apa pun): daftar tagihan `makloon_service` `cancelled` yang
masih punya jurnal `subcon_service` aktif tanpa jurnal pembalik dan tanpa jurnal faktur (`subcon_service_invoice`), per
baris: PT, nomor tagihan, SPK, langkah, nilai jasa, tanggal batal, sisa GR/IR SPK (sama dengan Hutang › GR/IR).
Cara memulihkan (mis. mengembalikan tagihan ke "menunggu faktur" supaya faktur mitra bisa dicocokkan) adalah keputusan
pemilik/Finance (titik henti H3) — tidak dikerjakan di sini.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_11_29_mk0_tagihan_makloon_batal.py
    python /app/scripts/cek_data_2026_11_29_mk0_tagihan_makloon_batal.py --db kainnusantara --json
Kode keluar: 0 = tidak ada temuan · 1 = ada temuan.
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

BACKEND = Path(__file__).resolve().parents[1] / "backend"


async def cari(db=None) -> List[Dict[str, Any]]:
    """Baris temuan (lihat docstring modul). `db` kosong → koneksi aplikasi (`db.db`)."""
    if db is None:
        from db import db as _db
        db = _db
    from services import gl_service as gl
    from services.vendor_bill_service import MKO_KEY, grir_by_po
    out: List[Dict[str, Any]] = []
    sisa_pt: Dict[str, Dict[str, Any]] = {}
    nomor_spk: Dict[str, str] = {}
    async for b in db.vendor_bills.find({"bill_type": "makloon_service", "status": "cancelled"}, {"_id": 0}):
        je = await db.journal_entries.find_one({"source_type": "subcon_service", "source_id": b.get("id"),
                                                "status": {"$ne": "void"}}, {"_id": 0})
        if not je or await gl.reversal_of(je):
            continue
        if await db.journal_entries.find_one({"source_type": "subcon_service_invoice", "source_id": b.get("id"),
                                              "status": {"$ne": "void"}}, {"_id": 1}):
            continue
        eid = b.get("entity_id") or je.get("entity_id") or ""
        if eid not in sisa_pt:
            sisa_pt[eid] = await grir_by_po(eid)
        mko = b.get("makloon_order_id") or ""
        if mko and mko not in nomor_spk:
            nomor_spk[mko] = ((await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "mko_number": 1})) or {}
                              ).get("mko_number", "")
        kredit = round(sum(float(ln.get("credit") or 0) - float(ln.get("debit") or 0)
                           for ln in je.get("lines") or [] if ln.get("account_code") == gl.ACC_GRIR), 2)
        out.append({"entity_id": eid, "bill_id": b.get("id"), "bill_number": b.get("bill_number", ""),
                    "makloon_order_id": mko, "mko_number": nomor_spk.get(mko, ""), "step_seq": b.get("step_seq"),
                    "net_amount": round(float(b.get("net_amount") or 0), 2), "grir_kredit_jurnal": kredit,
                    "journal_number": je.get("number", ""), "cancelled_at": b.get("cancelled_at", ""),
                    "cancelled_by": b.get("cancelled_by", ""), "cancel_reason": b.get("cancel_reason", ""),
                    "grir_sisa_spk": round(float((sisa_pt[eid].get(f"{MKO_KEY}{mko}") or {}).get("balance") or 0), 2)})
    out.sort(key=lambda r: (r["entity_id"], r["mko_number"], r["bill_number"]))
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
        print("OK — tidak ada tagihan jasa makloon batal yang GR/IR-nya menggantung.")
    else:
        print(f"TEMUAN: {len(rows)} tagihan jasa makloon batal dengan GR/IR belum dibalik")
        for r in rows:
            print(f"  {r['entity_id']} · {r['bill_number']} · SPK {r['mko_number'] or r['makloon_order_id']} "
                  f"langkah {r['step_seq']} · jasa Rp {r['net_amount']:,.0f} · jurnal {r['journal_number']} · "
                  f"batal {str(r['cancelled_at'])[:10]} oleh {r['cancelled_by'] or '-'} · "
                  f"sisa GR/IR SPK Rp {r['grir_sisa_spk']:,.0f}".replace(",", "."))
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
