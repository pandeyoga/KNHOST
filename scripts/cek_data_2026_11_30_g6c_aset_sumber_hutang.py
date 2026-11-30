#!/usr/bin/env python3
"""G6-C (O6-5 = N7-Q5) — LAPOR SAJA: aset tetap bersumber dana "Dibeli secara hutang" (`funding_source="hutang"`) per PT.

Keputusan pemilik O6-5 (dikukuhkan lead, putaran perbaikan 1): pilihan "Dibeli secara hutang" di form aset DITUTUP secara
bawaan (`aset.sumber_hutang_tanpa_tagihan` = mati) — aset yang dibeli secara hutang dicatat lewat tagihan biaya berbaris
aset. Perilaku ini berubah untuk PT yang dulu memakainya. Skrip ini menghitung pemakaian lama supaya dampaknya terlihat
SEBELUM rilis: per PT jumlah & nilai aset bersumber hutang, per status, aset terbaru (tanggal dibuat & perolehan), dan
apakah PT memetakan akun `aset.sumber_hutang` (PT yang memetakannya = PT yang bisa memakai pilihan itu sebelum G6-C).

Aset hutang yang sudah ada TIDAK terdampak (posting & ulang memakai `funding_account` yang tersimpan); yang berubah hanya
pembuatan aset baru. PT yang masih membutuhkan pilihan itu: pemegang izin kelola pengaturan menyalakan
`aset.sumber_hutang_tanpa_tagihan` untuk PT tersebut (Pengaturan › Pajak & pembukuan › Aset tetap).

Skrip ini HANYA MEMBACA (tidak ada opsi menerapkan). Menjalankannya pada data nyata/VPS adalah keputusan pemilik/lead (titik
henti H3).

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_11_30_g6c_aset_sumber_hutang.py
    python /app/scripts/cek_data_2026_11_30_g6c_aset_sumber_hutang.py --db kainnusantara --json
Kode keluar: 0 = tidak ada aset bersumber hutang · 1 = ada (perlu dilihat sebelum rilis).
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

BACKEND = Path(__file__).resolve().parents[1] / "backend"
SUMBER = "hutang"
KUNCI_PEMETAAN = "aset.sumber_hutang"


async def cari(db=None) -> List[Dict[str, Any]]:
    """Satu baris per aset bersumber hutang (urut PT, tanggal dibuat). `db` kosong → koneksi aplikasi. Tidak menulis."""
    if db is None:
        from db import db as _db
        db = _db
    out: List[Dict[str, Any]] = []
    async for a in db.fin_fixed_assets.find({"funding_source": SUMBER}, {"_id": 0}):
        out.append({"entity_id": a.get("entity_id") or "", "id": a.get("id", ""), "nomor": a.get("number", ""),
                    "nama": a.get("name", ""), "status": a.get("status") or "", "nilai":
                    round(float(a.get("acquisition_cost") or 0), 2), "akun_hutang": a.get("funding_account") or "",
                    "tanggal_perolehan": a.get("acquisition_date") or "", "dibuat": a.get("created_at") or ""})
    out.sort(key=lambda r: (r["entity_id"], r["dibuat"], r["nomor"]))
    return out


async def pemetaan(db=None) -> Dict[str, str]:
    """`{PT: kode akun}` pemetaan `aset.sumber_hutang` per PT ("" = pemetaan global). Tidak menulis."""
    if db is None:
        from db import db as _db
        db = _db
    return {(m.get("entity_id") or ""): m.get("account_code") or ""
            async for m in db.gl_account_mappings.find({"key": KUNCI_PEMETAAN}, {"_id": 0})}


async def nama_pt(db=None) -> Dict[str, str]:
    if db is None:
        from db import db as _db
        db = _db
    return {e["id"]: e.get("short_name") or e.get("name") or e["id"]
            async for e in db.business_entities.find({}, {"_id": 0, "id": 1, "short_name": 1, "name": 1})}


def ringkas(rows: List[Dict[str, Any]], petakan: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """`{PT: {"jumlah", "nilai", "per_status": {status: jumlah}, "terbaru_dibuat", "terbaru_perolehan",
    "dipetakan"}}` — PT yang memetakan `aset.sumber_hutang` tanpa aset ikut tercantum (jumlah 0)."""
    out: Dict[str, Dict[str, Any]] = {}

    def _pt(eid: str) -> Dict[str, Any]:
        return out.setdefault(eid, {"jumlah": 0, "nilai": 0.0, "per_status": {}, "terbaru_dibuat": "",
                                    "terbaru_perolehan": "", "dipetakan": petakan.get(eid, "")})
    for r in rows:
        p = _pt(r["entity_id"])
        p["jumlah"] += 1
        p["nilai"] = round(p["nilai"] + r["nilai"], 2)
        p["per_status"][r["status"] or "-"] = p["per_status"].get(r["status"] or "-", 0) + 1
        p["terbaru_dibuat"] = max(p["terbaru_dibuat"], r["dibuat"])
        p["terbaru_perolehan"] = max(p["terbaru_perolehan"], r["tanggal_perolehan"])
    for eid in petakan:
        if eid:
            _pt(eid)
    return out


async def _kumpulkan():
    return await cari(), await pemetaan(), await nama_pt()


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
    rows, petakan, nama = asyncio.run(_kumpulkan())
    per_pt = ringkas(rows, petakan)
    if args.json:
        print(json.dumps({"per_pt": per_pt, "baris": rows, "pemetaan_global": petakan.get("", "")},
                         ensure_ascii=False, indent=1))
    elif not rows:
        print("OK — tidak ada aset bersumber \"Dibeli secara hutang\"; menutup pilihan itu tidak mengubah data lama.")
    else:
        print(f"DAMPAK O6-5: {len(rows)} aset bersumber \"Dibeli secara hutang\"")
        if petakan.get(""):
            print(f"  Pemetaan global {KUNCI_PEMETAAN}: {petakan['']}")
        for pt, p in sorted(per_pt.items()):
            st = ", ".join(f"{k} {v}" for k, v in sorted(p["per_status"].items())) or "-"
            rp = f"Rp {p['nilai']:,.0f}".replace(",", ".")
            print(f"  PT {nama.get(pt, pt) or '-'} ({pt or '-'}): {p['jumlah']} aset · {rp} · {st} · "
                  f"terbaru dibuat {p['terbaru_dibuat'][:10] or '-'} (perolehan {p['terbaru_perolehan'] or '-'}) · "
                  f"pemetaan {KUNCI_PEMETAAN}: {p['dipetakan'] or 'tidak'}")
    print("Mode lapor: tidak ada yang ditulis.")
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
