#!/usr/bin/env python3
"""G4-C (VB-2) — LAPOR SAJA: rujukan hutang YATIM (menunjuk tagihan/kontrabon yang tidak ada), per PT.

`gl_service.akun_hutang_rujukan(ref_type, ref_id)` memilih akun hutang dari potret `ap_ledger` dokumen yang dirujuk
(usaha 2-1100 / biaya 2-1120). Bila dokumennya tidak ada, ia JATUH ke 2-1100 (perilaku sebelum G4-C). Keputusan lead
putaran perbaikan 2: jatuhan itu dipertahankan (menolak rujukan tanpa dokumen menyusul); skrip ini menghitung berapa
banyak rujukan semacam itu di data supaya keputusan menolak bisa diambil dengan angka.

Sumber yang dibaca (semua pemanggil `akun_hutang_rujukan`):
* `cash_transactions` ber-`ref_type` `vendor_bill` / `contra_bon` (bayar tagihan / kontrabon, `_lawan_kas_keluar`);
* `payment_variance_decisions` `ap_writeoff` / `ap_rounding_writeoff` (tutup sisa hutang, `posting_registry`);
* jurnal `contra_bon_deduction` (potongan kontrabon, `post_contra_bon_deduction`; `source_id` = `<kontrabon>:<potongan>`).
Rujukan dengan id kosong juga dihitung yatim. Per baris: PT, sumber, nomor, jenis rujukan, id rujukan, nilai, status,
dan nomor jurnal aktifnya (bila sudah dijurnal — jurnal itu memakai 2-1100).

Skrip ini HANYA MEMBACA (tidak ada opsi menerapkan). Menjalankannya pada data nyata/VPS dan tindak lanjutnya (menolak rujukan
yatim, memperbaiki data) adalah keputusan pemilik/Finance (titik henti H3).

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_11_30_g4c_rujukan_hutang_yatim.py
    python /app/scripts/cek_data_2026_11_30_g4c_rujukan_hutang_yatim.py --db kainnusantara --json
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
DOKUMEN = {"vendor_bill": "vendor_bills", "contra_bon": "contra_bons"}   # = gl_service._DOKUMEN_HUTANG
WRITEOFF = ("ap_writeoff", "ap_rounding_writeoff")


async def _ada(db, ref_type: str, ref_id: str, cache: Dict[tuple, bool]) -> bool:
    if not ref_id:
        return False
    k = (ref_type, ref_id)
    if k not in cache:
        cache[k] = bool(await db[DOKUMEN[ref_type]].find_one({"id": ref_id}, {"_id": 1}))
    return cache[k]


async def _jurnal(db, source_type: str, source_id: str) -> str:
    je = await db.journal_entries.find_one({"source_type": source_type, "source_id": source_id,
                                            "status": {"$ne": "void"}}, {"_id": 0, "number": 1, "id": 1})
    return (je or {}).get("number") or (je or {}).get("id") or ""


async def cari(db=None) -> List[Dict[str, Any]]:
    """Baris temuan (lihat docstring modul). `db` kosong → koneksi aplikasi (`db.db`). Tidak menulis."""
    if db is None:
        from db import db as _db
        db = _db
    cache: Dict[tuple, bool] = {}
    out: List[Dict[str, Any]] = []
    async for t in db.cash_transactions.find({"ref_type": {"$in": list(DOKUMEN)}}, {"_id": 0}):
        rt, rid = t.get("ref_type") or "", t.get("ref_id") or ""
        if await _ada(db, rt, rid, cache):
            continue
        out.append({"entity_id": t.get("owner_entity_id") or t.get("entity_id") or "", "sumber": "kas",
                    "doc_id": t.get("id", ""), "nomor": t.get("number", ""), "ref_type": rt, "ref_id": rid,
                    "nilai": round(float(t.get("amount") or 0), 2), "status": t.get("status", ""),
                    "jurnal": await _jurnal(db, "cash_transaction", t.get("id", ""))})
    async for d in db.payment_variance_decisions.find({"kind": {"$in": list(WRITEOFF)}}, {"_id": 0}):
        rid = d.get("bill_id") or ""
        if await _ada(db, "vendor_bill", rid, cache):
            continue
        out.append({"entity_id": d.get("entity_id") or "", "sumber": "tutup_sisa_hutang", "doc_id": d.get("id", ""),
                    "nomor": d.get("bill_number", ""), "ref_type": "vendor_bill", "ref_id": rid,
                    "nilai": round(float(d.get("amount") or 0), 2), "status": d.get("status", ""),
                    "jurnal": await _jurnal(db, "ap_variance_writeoff", d.get("id", ""))})
    async for je in db.journal_entries.find({"source_type": "contra_bon_deduction", "status": {"$ne": "void"}},
                                            {"_id": 0}):
        src = str(je.get("source_id") or "")
        cb_id = src.split(":", 1)[0]
        if await _ada(db, "contra_bon", cb_id, cache):
            continue
        out.append({"entity_id": je.get("entity_id") or "", "sumber": "potongan_kontrabon", "doc_id": src,
                    "nomor": je.get("number", ""), "ref_type": "contra_bon", "ref_id": cb_id,
                    "nilai": round(sum(float(ln.get("debit") or 0) for ln in je.get("lines") or []), 2),
                    "status": je.get("status", ""), "jurnal": je.get("number") or je.get("id") or ""})
    out.sort(key=lambda r: (r["entity_id"], r["sumber"], r["nomor"], r["doc_id"]))
    return out


def ringkas(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """`{PT: {"jumlah", "nilai", "terjurnal", "per_sumber": {sumber: jumlah}}}`."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        p = out.setdefault(r["entity_id"], {"jumlah": 0, "nilai": 0.0, "terjurnal": 0, "per_sumber": {}})
        p["jumlah"] += 1
        p["nilai"] = round(p["nilai"] + r["nilai"], 2)
        p["terjurnal"] += 1 if r["jurnal"] else 0
        p["per_sumber"][r["sumber"]] = p["per_sumber"].get(r["sumber"], 0) + 1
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
    per_pt = ringkas(rows)
    if args.json:
        print(json.dumps({"per_pt": per_pt, "baris": rows}, ensure_ascii=False, indent=1))
    elif not rows:
        print("OK — tidak ada rujukan hutang yatim (semua rujukan tagihan/kontrabon menunjuk dokumen yang ada).")
    else:
        print(f"TEMUAN: {len(rows)} rujukan hutang yatim (akun hutang jatuh ke 2-1100)")
        for pt, p in sorted(per_pt.items()):
            rinci = ", ".join(f"{k} {v}" for k, v in sorted(p["per_sumber"].items()))
            print(f"  PT {pt or '-'}: {p['jumlah']} rujukan · Rp {p['nilai']:,.0f} · {p['terjurnal']} sudah dijurnal "
                  f"· {rinci}".replace(",", "."))
        for r in rows:
            print(f"    {r['entity_id'] or '-'} · {r['sumber']} {r['nomor'] or r['doc_id']} → {r['ref_type']} "
                  f"{r['ref_id'] or '(kosong)'} · Rp {r['nilai']:,.0f} · {r['status'] or '-'} · "
                  f"jurnal {r['jurnal'] or '-'}".replace(",", "."))
    print("Mode lapor: tidak ada yang ditulis.")
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
