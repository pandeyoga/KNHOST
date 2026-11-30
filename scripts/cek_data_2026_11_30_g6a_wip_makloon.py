#!/usr/bin/env python3
"""G6-A (MK-1; laporan `docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` §2.6, N9-03, N9-08) — LAPOR
SAJA: keadaan data WIP makloon & GR/IR sebelum/sesudah 1-1350 dan 2-1150 menjadi akun kontrol.

Tiga kueri, HANYA MEMBACA (tidak ada pilihan tulis; memperbaiki data = keputusan pemilik, titik henti H3):
  1. `tagihan_batal_menggantung` — tagihan jasa makloon `cancelled` yang jurnal GR/IR-nya (`subcon_service`) belum
     dibalik dan belum difakturkan (kueri §2.6 (1); satu sumber dengan skrip MK-0
     `cek_data_2026_11_29_mk0_tagihan_makloon_batal.py`).
  2. `wip_per_pt` — per PT yang punya saldo 1-1350 atau roll di mitra: saldo akun vs barang di mitra + jasa murni
     tertunda, roll yatim, dan selisih GR/IR (kueri §2.6 (2); rumus `services/makloon_rekon_service.py`, angka yang SAMA
     dengan Tutup Buku › WIP makloon & GR/IR).
  3. `klaim_cara_lama` — klaim potong bon / ganti rugi atas tagihan cara lama (`ap_mode` `saat_terima` atau kosong) yang
     dibukukan ke Pendapatan Klaim (N9-08): nilai roll hasilnya mungkin masih terlalu tinggi; untuk diperiksa Finance.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_11_30_g6a_wip_makloon.py
    python /app/scripts/cek_data_2026_11_30_g6a_wip_makloon.py --db kainnusantara --json
Kode keluar: 0 = tidak ada temuan · 1 = ada temuan.
"""
import argparse
import asyncio
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"


def _skrip_mk0():
    spec = importlib.util.spec_from_file_location("cek_mk0_batal", ROOT / "scripts" /
                                                  "cek_data_2026_11_29_mk0_tagihan_makloon_batal.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def _pt_wip(db) -> List[str]:
    from services.gl_mapping_service import known_codes
    pts = set()
    async for r in db.inventory_rolls.find({"status": "subcon"}, {"_id": 0, "owner_entity_id": 1}):
        if r.get("owner_entity_id"):
            pts.add(r["owner_entity_id"])
    codes = [c for c in await known_codes("makloon.wip_subcon") if c]
    async for je in db.journal_entries.find({"status": {"$ne": "void"}, "lines.account_code": {"$in": codes}},
                                            {"_id": 0, "entity_id": 1}):
        if je.get("entity_id"):
            pts.add(je["entity_id"])
    return sorted(pts)


async def _klaim_cara_lama(db) -> List[Dict[str, Any]]:
    from services.gl_mapping_service import known_codes
    lama = {}
    async for b in db.vendor_bills.find({"bill_type": "makloon_service", "ap_mode": {"$ne": "saat_faktur"}},
                                        {"_id": 0, "makloon_order_id": 1, "step_seq": 1, "bill_number": 1,
                                         "ap_mode": 1, "entity_id": 1}):
        lama[f"{b.get('makloon_order_id')}:{b.get('step_seq')}"] = b
    if not lama:
        return []
    kode = set(c for c in await known_codes("makloon.pendapatan_klaim") if c)
    out: List[Dict[str, Any]] = []
    async for je in db.journal_entries.find({"source_type": "makloon_claim", "status": {"$ne": "void"}}, {"_id": 0}):
        kunci = ":".join(str(je.get("source_id") or "").split(":")[:2])
        b = lama.get(kunci)
        if not b:
            continue
        kredit = round(sum(float(ln.get("credit") or 0) for ln in je.get("lines") or []
                           if ln.get("account_code") in kode), 2)
        if kredit > 0:
            out.append({"entity_id": je.get("entity_id") or b.get("entity_id") or "", "spk_langkah": kunci,
                        "bill_number": b.get("bill_number", ""), "ap_mode": b.get("ap_mode") or "(kosong)",
                        "journal_number": je.get("number", ""), "tanggal": str(je.get("date") or "")[:10],
                        "pendapatan_klaim": kredit})
    out.sort(key=lambda r: (r["entity_id"], r["spk_langkah"]))
    return out


async def cari(db=None) -> Dict[str, Any]:
    if db is None:
        from db import db as _db
        db = _db
    from services import makloon_rekon_service as mrs
    wip = []
    for eid in await _pt_wip(db):
        r = await mrs.rekonsiliasi(eid)
        wip.append({"entity_id": eid, "akun": r["wip"]["akun"], "saldo_akun": r["wip"]["saldo_akun"],
                    "buku_pembantu": r["wip"]["buku_pembantu"], "roll_yatim": r["wip"]["roll_yatim"],
                    "selisih": r["wip"]["selisih"], "grir_tak_terhubung": r["gr_ir"]["tak_terhubung"],
                    "grir_selisih_makloon": r["gr_ir"]["selisih_makloon"]})
    return {"tagihan_batal_menggantung": await _skrip_mk0().cari(db), "wip_per_pt": wip,
            "klaim_cara_lama": await _klaim_cara_lama(db)}


def _ada_temuan(h: Dict[str, Any]) -> bool:
    return bool(h["tagihan_batal_menggantung"] or h["klaim_cara_lama"]
                or any(abs(x["selisih"]) > 0.005 or abs(x["grir_tak_terhubung"]) > 0.005
                       or abs(x["grir_selisih_makloon"]) > 0.005 for x in h["wip_per_pt"]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--db", default="", help="nama database (bawaan: DB_NAME di backend/.env)")
    ap.add_argument("--json", action="store_true", help="cetak JSON, bukan ringkasan")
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
    h = asyncio.run(cari())
    if args.json:
        print(json.dumps(h, ensure_ascii=False, indent=1))
    else:
        print(f"1) Tagihan jasa batal dengan GR/IR menggantung: {len(h['tagihan_batal_menggantung'])}")
        print("2) WIP makloon per PT (saldo akun · buku pembantu · selisih · roll yatim · GR/IR tak terhubung):")
        for x in h["wip_per_pt"]:
            print(f"   {x['entity_id']} · {x['akun']} · {x['saldo_akun']:,.0f} · {x['buku_pembantu']:,.0f} · "
                  f"{x['selisih']:,.0f} · {x['roll_yatim']:,.0f} · {x['grir_tak_terhubung']:,.0f}".replace(",", "."))
        print(f"3) Klaim cara lama ke Pendapatan Klaim: {len(h['klaim_cara_lama'])}")
        for x in h["klaim_cara_lama"]:
            print(f"   {x['entity_id']} · {x['spk_langkah']} · {x['bill_number']} · {x['journal_number']} · "
                  f"Rp {x['pendapatan_klaim']:,.0f}".replace(",", "."))
    return 1 if _ada_temuan(h) else 0


if __name__ == "__main__":
    sys.exit(main())
