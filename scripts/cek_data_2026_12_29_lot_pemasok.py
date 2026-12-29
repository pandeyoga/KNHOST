#!/usr/bin/env python3
"""LAPOR SAJA: kartu lot yang nomor lot pemasoknya bukan nomor di roll-rollnya sendiri.

Sebabnya (sudah dibetulkan 29 Des 2026, BM-1): satu kedatangan berisi beberapa lot, tetapi semua kartu lotnya diberi nomor lot pemasok yang pertama.
Nomor di rollnya benar, jadi yang dicek kartunya terhadap rollnya. Klaim ke pemasok, pencarian lot, dan telusur asal memakai nomor di kartu.

Tiga golongan:
  nomor lot lain     rollnya sepakat satu nomor, kartunya menulis nomor lain. Yang seharusnya disebut.
  rollnya campur     roll di satu kartu berasal dari beberapa nomor (lot digabung, atau digabung sebelum nomornya dicatat). Diputus orang.
  roll ikut-ikutan   rollnya dihitung tanpa nomor lot, lalu diberi nomor lot lain di kedatangan yang sama. Belum tentu salah (bisa memang
                     diketik orang begitu); dicocokkan ke surat jalannya.

Lot hasil gabungan dan lot yang nomornya diganti orang (ada di riwayat identitasnya) tidak dilaporkan sebagai salah.

Skrip ini HANYA MEMBACA (tidak ada pilihan menerapkan). Membetulkannya lewat Ubah identitas di rincian lot, dengan alasan. Menjalankannya pada data nyata
adalah keputusan pemilik.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_12_29_lot_pemasok.py [--db nama] [--json]
Kode keluar: 0 = tidak ada · 1 = ada."""
import argparse
import asyncio
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BACKEND = Path(__file__).resolve().parents[1] / "backend"
GOLONGAN = ("nomor lot lain", "rollnya campur", "roll ikut-ikutan")


def _teks(v: Any) -> str:
    return str(v or "").strip()


def nilai(lot: Dict[str, Any], rolls: List[Dict[str, Any]], saudara: Dict[str, set], baris: Dict[Tuple[str, int], str]) -> Optional[Tuple[str, str]]:
    """→ (golongan, nomor yang seharusnya) satu kartu lot, atau None. `saudara` = {tugas terima: nomor lot pemasok yang dihitung di sana};
    `baris` = {(kedatangan, nomor baris): lot yang tertulis di surat jalan}."""
    kartu, milik = _teks(lot.get("supplier_lot")), {_teks(r.get("supplier_lot")) for r in rolls} - {""}
    if lot.get("source") == "merge" or any(h.get("field") == "supplier_lot" for h in lot.get("identity_history") or []):
        return None
    if kartu and milik and kartu not in milik:
        return ("nomor lot lain", next(iter(milik))) if len(milik) == 1 else ("rollnya campur", "")
    if len(milik) > 1:
        return "rollnya campur", ""
    tertulis = {k: v for r in rolls if (v := baris.get(k := (_teks(r.get("grn_id")), r.get("grn_line_no") or 0)))}
    beda = {v for (g, _n), v in tertulis.items() if kartu and v != kartu and kartu in {x for (gg, _m), x in baris.items() if gg == g}}
    if beda:
        return "roll ikut-ikutan", ", ".join(sorted(set(tertulis.values())))
    # Roll hitungan memakai lotnya sebagai dye lot. Dye lot bawaan (bukan nomor pemasok) + nomor yang dimiliki lot lain di tugas yang sama = pemberian.
    tugas = _teks((lot.get("source_ref") or {}).get("id"))
    if kartu and lot.get("source") == "receiving" and _teks(lot.get("dye_lot")) != kartu and kartu in saudara.get(tugas, set()):
        return "roll ikut-ikutan", ""
    return None


async def periksa(db=None) -> List[Dict[str, Any]]:
    if db is None:
        from db import db
    lots = await db.inventory_lots.find({}, {"_id": 0, "id": 1, "lot_number": 1, "supplier_lot": 1, "dye_lot": 1, "source": 1, "source_ref": 1, "identity_history": 1,
                                             "supplier_name": 1, "product_name": 1, "owner_entity_id": 1, "supplier_dn_numbers": 1}).to_list(None)
    isi: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    async for r in db.inventory_rolls.find({"lot_id": {"$nin": [None, ""]}}, {"_id": 0, "lot_id": 1, "roll_no": 1, "supplier_lot": 1, "grn_id": 1,
                                                                                     "grn_line_no": 1}):
        isi[r["lot_id"]].append(r)
    saudara: Dict[str, set] = defaultdict(set)
    for x in lots:
        if x.get("source") == "receiving" and _teks(x.get("dye_lot")):
            saudara[_teks((x.get("source_ref") or {}).get("id"))].add(_teks(x["dye_lot"]))
    per_kedatangan: Dict[str, Dict[Tuple[str, int], str]] = {}
    async for g in db.goods_receipts.find({"lines.declared.lot": {"$nin": [None, ""]}}, {"_id": 0, "id": 1, "lines.line_no": 1, "lines.declared.lot": 1}):
        per_kedatangan[g["id"]] = {(g["id"], ln["line_no"]): _teks((ln.get("declared") or {}).get("lot")) for ln in g.get("lines") or []}
    out = []
    for x in lots:
        baris = {k: v for r in isi.get(x["id"], []) for k, v in per_kedatangan.get(_teks(r.get("grn_id")), {}).items()}
        if hasil := nilai(x, isi.get(x["id"], []), saudara, baris):
            out.append({"golongan": hasil[0], "lot": x.get("lot_number") or x["id"], "tercatat": _teks(x.get("supplier_lot")), "seharusnya": hasil[1],
                        "roll": [f"{r.get('roll_no') or '?'} ({_teks(r.get('supplier_lot')) or 'tanpa nomor'})" for r in isi.get(x["id"], [])],
                        "barang": x.get("product_name") or "", "pemasok": x.get("supplier_name") or "", "surat_jalan": x.get("supplier_dn_numbers") or [],
                        "pt": x.get("owner_entity_id") or ""})
    return sorted(out, key=lambda r: (GOLONGAN.index(r["golongan"]), r["lot"]))


def cetak(rows: List[Dict[str, Any]]) -> None:
    for g in GOLONGAN:
        isi = [r for r in rows if r["golongan"] == g]
        print(f"\n{g[0].upper()}{g[1:]}: {len(isi)} lot")
        for r in isi:
            roll = ", ".join(r["roll"][:6]) + (f", dan {len(r['roll']) - 6} lagi" if len(r["roll"]) > 6 else "")
            print(f"  {r['lot']} · tercatat {r['tercatat'] or 'kosong'}{', seharusnya ' + r['seharusnya'] if r['seharusnya'] else ''} · {r['barang']} · {r['pemasok']} · "
                  f"surat jalan {', '.join(r['surat_jalan']) or '-'} · {r['pt']} · {roll}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--db", default="", help="nama database (bawaan: DB_NAME di backend/.env)")
    ap.add_argument("--json", action="store_true", help="cetak JSON, bukan daftar")
    args = ap.parse_args()
    sys.path.insert(0, str(BACKEND))
    try:
        from dotenv import load_dotenv
        load_dotenv(BACKEND / ".env")
    except ImportError:
        pass
    if args.db:
        os.environ["DB_NAME"] = args.db
    print(f"Basis data: {os.environ.get('DB_NAME', '?')} (hanya membaca)", file=sys.stderr)
    rows = asyncio.run(periksa())
    print(json.dumps(rows, ensure_ascii=False, indent=1)) if args.json else cetak(rows)
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
