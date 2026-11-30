"""Banding mesin komisi — bukti anti-tujuan 1 komisi per artikel ("komisi PT yang tidak disentuh tidak berubah angka").

Rancangan `docs/superpowers/specs/2026-11-23-komisi-per-artikel-design.md` §3 (anti-tujuan 1). Skrip ini menjalankan
`services.sales_force_service.compute_commission` dari SATU pohon kode backend (lama atau baru) atas basis data yang
sedang dikonfigurasi (`MONGO_URL` + `DB_NAME`, atau `backend/.env` pohon itu), untuk setiap PT × sales daftar PT
(`incentive_targets.sales_roster`) × bulan dalam N bulan terakhir (ditambah triwulan dan tahun yang memuat bulan-bulan
itu), lalu menulis satu baris JSON per hitungan:
`{entity_id, sales_id, period, total_incentive, projection_full, strategy}` (galat hitung → `{…, galat}`).

HANYA MEMBACA: mesin komisi tidak menulis ke basis data selama pengali capaian mati (bawaan; bila menyala, pengumpul
Capaian menyegarkan fakta insentif). Skrip tidak menulis apa pun ke basis data.

Pemakaian (dari akar repo, lingkungan Python backend; `MONGO_URL`/`DB_NAME` terisi):

  # 1) kode LAMA (mis. worktree sementara di d7b367b) — SEBELUM kode baru pernah menyala di basis data itu
  python scripts/komisi/banding_mesin_komisi.py hitung --backend /tmp/wt_lama/backend --keluaran lama.jsonl --akhir 2026-11

  # 2) kode BARU sesudah aplikasi menyala sekali (isi awal potret pesanan selesai) — daftar hitungan sama dengan (1)
  python scripts/komisi/banding_mesin_komisi.py hitung --backend backend --keluaran baru.jsonl --daftar lama.jsonl

  # 3) banding: keluar 0 bila setiap baris sama persis (total_incentive & projection_full), 1 bila ada beda/hilang
  python scripts/komisi/banding_mesin_komisi.py banding lama.jsonl baru.jsonl

Pilihan `hitung`: `--bulan N` (bawaan 12) · `--akhir YYYY-MM` (bawaan bulan ini, WIB) · `--pt ent_a,ent_b` (bawaan semua
PT) · `--tanpa-triwulan` · `--daftar berkas.jsonl` (pakai pasangan PT·sales·periode dari keluaran sebelumnya — daftar
sales tidak dihitung ulang, jadi fakta yang berubah di antara dua jalan tidak mengubah apa yang dibandingkan).

G2-B (paket komisi KB-0) — dua tambahan:

* `hitung` menulis `beku` = total yang DIFINALKAN untuk (PT, sales, bulan) bila bulan itu punya catatan finalisasi
  (`commission_carry_balances`, hanya dibaca); `banding` mencetak "BULAN BEKU BERUBAH" bila hasil baru ≠ angka beku dan
  keluar 1. Untuk data nyata (H3, MODE LAPOR — hanya membaca, tidak dijalankan agen):

    python scripts/komisi/banding_mesin_komisi.py hitung --backend /tmp/wt_lama/backend --keluaran lama.jsonl --akhir 2026-11
    python scripts/komisi/banding_mesin_komisi.py hitung --backend backend --keluaran baru.jsonl --daftar lama.jsonl
    python scripts/komisi/banding_mesin_komisi.py banding lama.jsonl baru.jsonl     # beda = perubahan KB-0, dilaporkan

* `skenario` — DATA UJI: menyalakan aplikasi pohon `--backend` di basis data TIRUAN (`backend/tests_mem/boot_app.py`
  pohon itu), mengisi `skenario_kb0.py` (satu skenario per butir peta dampak), menghitung komisi & akrual, dan menulis
  JSONL per (butir, sales, periode). `banding-skenario lama.jsonl baru.jsonl` mencetak tabel per butir dan memeriksa bulan
  beku (hasil baru = angka beku). Contoh: `git archive a75ae29 backend | tar -x -C /tmp/lama` lalu
  `python scripts/komisi/banding_mesin_komisi.py skenario --backend /tmp/lama/backend --keluaran lama.jsonl`.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Tuple

WIB = timezone(timedelta(hours=7))


def _bulan_mundur(akhir: str, n: int) -> List[str]:
    y, m = int(akhir[:4]), int(akhir[5:7])
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


async def _hitung(args: argparse.Namespace) -> int:
    backend = os.path.abspath(args.backend)
    keluaran = os.path.abspath(args.keluaran)
    daftar = os.path.abspath(args.daftar) if args.daftar else ""
    sys.path.insert(0, backend)
    os.chdir(backend)                                    # modul backend membaca berkas relatif ke akarnya
    from db import db                                    # noqa: E402 — sesudah sys.path diarahkan ke pohon pilihan
    from services import sales_force_service as sf       # noqa: E402
    from services.incentive_targets import sales_roster  # noqa: E402

    pasangan: List[Tuple[str, str, str]] = []
    if daftar:
        with open(daftar, encoding="utf-8") as f:
            for baris in f:
                if baris.strip():
                    r = json.loads(baris)
                    pasangan.append((r["entity_id"], r["sales_id"], r["period"]))
    else:
        akhir = args.akhir or datetime.now(WIB).strftime("%Y-%m")
        bulan = _bulan_mundur(akhir, args.bulan)
        pts = [p for p in (args.pt or "").split(",") if p] or sorted(
            {e["id"] async for e in db.business_entities.find({}, {"_id": 0, "id": 1}) if e.get("id") not in ("", "all")})
        for ent in pts:
            for b in bulan:
                for u in await sales_roster(ent, "month", b):
                    pasangan.append((ent, u["id"], b))
        if not args.tanpa_triwulan:   # triwulan & tahun yang memuat bulan itu (jalur jumlah per bulan / proyeksi)
            for ent, sid, b in list(pasangan):
                pasangan += [(ent, sid, f"{b[:4]}-Q{(int(b[5:7]) - 1) // 3 + 1}"), (ent, sid, b[:4])]
    mulai = time.time()
    n_galat = 0
    beku = await _angka_beku(db)
    with open(keluaran, "w", encoding="utf-8") as out:
        for ent, sid, per in sorted(set(pasangan)):
            r: Dict[str, Any] = {"entity_id": ent, "sales_id": sid, "period": per}
            if (ent, sid, per) in beku:
                r["beku"] = beku[(ent, sid, per)]
            try:
                c = await sf.compute_commission(sid, per, entity_id=ent)
                r.update(total_incentive=c.get("total_incentive"), projection_full=c.get("projection_full"),
                         strategy=c.get("strategy"))
            except Exception as exc:  # noqa: BLE001 — dicatat per baris, banding menandainya
                n_galat += 1
                r["galat"] = f"{type(exc).__name__}: {exc}"
            out.write(json.dumps(r, sort_keys=True) + "\n")
    print(f"mesin: {sf.__file__}")
    print(f"{len(set(pasangan))} hitungan ({n_galat} galat) dari {backend} → {keluaran} "
          f"dalam {time.time() - mulai:.1f} dtk")
    return 0


async def _angka_beku(db) -> Dict[Tuple[str, str, str], float]:
    """G2-B — `{(PT, sales, bulan): total difinalkan}` dari `commission_carry_balances` (hanya membaca). Putaran 1 —
    hanya catatan yang finalisasinya MASIH berlaku (`commission_rules.catatan_berlaku`: jurnalnya tidak dianulir/dibalik);
    bulan yang finalisasinya batal dihitung ulang aturan kini dan bukan "bulan beku". Bulan yang final hanya lewat
    cadangan R25 (jurnal tanpa catatan) tidak punya angka beku di sini — dibandingkan dengan kolom lama saja."""
    from services.commission_rules import catatan_berlaku
    out: Dict[Tuple[str, str, str], float] = {}
    async for d in db.commission_carry_balances.find({}, {"_id": 0, "entity_id": 1, "sales_id": 1, "period": 1,
                                                          "total": 1, "journal_id": 1}):
        if not await catatan_berlaku(d):
            continue
        out[(d.get("entity_id") or "", d.get("sales_id") or "", d.get("period") or "")] = float(d.get("total") or 0)
    return out


async def _skenario(args: argparse.Namespace) -> int:
    """G2-B — hitung skenario data uji KB-0 dengan satu pohon kode di basis data tiruan."""
    import contextlib
    import io
    backend = os.path.abspath(args.backend)
    keluaran = os.path.abspath(args.keluaran)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # skenario_kb0 (data uji, tidak bergantung pohon)
    sys.path.insert(0, os.path.join(backend, "tests_mem"))
    sys.path.insert(0, backend)
    os.environ["KN_REQUIRED_INDEX_MODE"] = "warn"
    import boot_app  # noqa: F401,E402 — HARUS sebelum modul aplikasi: klien MongoDB diganti tiruan
    import logging
    import server  # noqa: E402
    import db as _dbmod  # noqa: E402
    from mongomock_motor import AsyncMongoMockClient  # noqa: E402
    if not isinstance(_dbmod.client, AsyncMongoMockClient):
        raise SystemExit("skenario hanya boleh berjalan di database tiruan")
    logging.disable(logging.CRITICAL)
    awal = server.lifespan(server.app)
    with contextlib.redirect_stdout(io.StringIO()):
        await awal.__aenter__()
    try:
        import skenario_kb0
        from services import sales_force_service as sf
        from services.gl_service import incentive_accrual_rincian
        daftar = await skenario_kb0.isi(_dbmod.db)
        with open(keluaran, "w", encoding="utf-8") as out:
            for h in daftar["hitung"]:
                r: Dict[str, Any] = dict(h)
                try:
                    c = await sf.compute_commission(h["sales_id"], h["period"], entity_id=h["entity_id"])
                    r.update(total_incentive=c.get("total_incentive"), projection_full=c.get("projection_full"),
                             commission_raw=c.get("commission_raw"), carry_out=c.get("carry_out"))
                except Exception as exc:  # noqa: BLE001
                    r["galat"] = f"{type(exc).__name__}: {exc}"
                out.write(json.dumps(r, sort_keys=True) + "\n")
            from services.gl_service import post_incentive_accrual
            for a in daftar["akrual"]:
                # putaran 1 (b2-C1) — rincian akrual pertama, lalu akrual DIBUKUKAN dan rincian dihitung ULANG
                for jenis in ("akrual", "akrual_ulang"):
                    if jenis == "akrual_ulang":
                        await post_incentive_accrual(a["entity_id"], a["period"], "skenario banding")
                    _t, rincian = await incentive_accrual_rincian(a["entity_id"], a["period"])
                    per = {x["sales_id"]: x.get("total") for x in rincian}
                    for sid in a["sales_ids"]:
                        out.write(json.dumps({"butir": a["butir"], "entity_id": a["entity_id"], "sales_id": sid,
                                              "period": a["period"], "jenis": jenis,
                                              "total_incentive": per.get(sid), "diakru": sid in per},
                                             sort_keys=True) + "\n")
    finally:
        await awal.__aexit__(None, None, None)
    print(f"mesin: {os.path.join(backend, 'services', 'sales_force_service.py')} → {keluaran}")
    return 0


def _banding_skenario(args: argparse.Namespace) -> int:
    """G2-B — tabel per butir (lama vs baru) + periksa bulan beku: hasil BARU wajib = angka beku."""
    def _kunci(r: Dict[str, Any]) -> Tuple[str, str, str, str]:
        return (r["butir"], r["sales_id"], r["period"], r.get("jenis", "komisi"))

    def _baca(path: str) -> Dict[Tuple[str, str, str, str], Dict[str, Any]]:
        with open(path, encoding="utf-8") as f:
            return {_kunci(r): r for r in (json.loads(b) for b in f if b.strip())}

    lama, baru = _baca(args.lama), _baca(args.baru)
    salah = 0
    print("butir | sales | periode | jenis | lama | baru | beku | catatan")
    for k in sorted(set(lama) | set(baru)):
        a, b = lama.get(k, {}), baru.get(k, {})
        catatan = []
        if "galat" in a or "galat" in b:
            catatan.append(f"galat lama={a.get('galat', '')} baru={b.get('galat', '')}")
            salah += 1
        beku = b.get("beku", a.get("beku"))
        if beku is not None:
            if float(b.get("total_incentive") or 0) != float(beku):
                catatan.append("BULAN BEKU BERUBAH (baru ≠ beku)")
                salah += 1
            else:
                catatan.append("beku tetap")
            if a and float(a.get("total_incentive") or 0) != float(beku):
                catatan.append("mesin LAMA mengubah bulan beku (lama ≠ beku)")
        if k[3].startswith("akrual"):
            catatan.append(f"diakru lama={a.get('diakru')} baru={b.get('diakru')}")
        beda = a.get("total_incentive") != b.get("total_incentive")
        if k[3] == "komisi" and a.get("commission_raw") != b.get("commission_raw"):
            catatan.append(f"mentah {a.get('commission_raw')} → {b.get('commission_raw')}")
            beda = True
        print(f"{k[0]} | {k[1]} | {k[2]} | {k[3]} | {a.get('total_incentive')} | {b.get('total_incentive')} | "
              f"{'' if beku is None else beku} | {'BEDA; ' if beda else 'sama; '}{'; '.join(catatan)}")
    print(f"{len(set(lama) | set(baru))} baris · pelanggaran bulan beku/galat: {salah}")
    return 1 if salah else 0


def _muat(path: str) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
    out = {}
    with open(path, encoding="utf-8") as f:
        for baris in f:
            if baris.strip():
                r = json.loads(baris)
                out[(r["entity_id"], r["sales_id"], r["period"])] = r
    return out


def _banding(args: argparse.Namespace) -> int:
    lama, baru = _muat(args.lama), _muat(args.baru)
    beda, hilang = [], sorted(set(lama) ^ set(baru))
    bukan_nol = 0
    for k in sorted(set(lama) & set(baru)):
        a, b = lama[k], baru[k]
        if any(float(a.get(f) or 0) != 0 for f in ("total_incentive", "projection_full")):
            bukan_nol += 1
        if "galat" in a or "galat" in b or any(a.get(f) != b.get(f) for f in ("total_incentive", "projection_full")):
            beda.append((k, a, b))
    per_pt: Dict[str, List[int]] = {}
    for k in set(lama) & set(baru):
        s = per_pt.setdefault(k[0], [0, 0, 0])
        s[0] += 1
        s[1] += 1 if any(float(lama[k].get(f) or 0) for f in ("total_incentive", "projection_full")) else 0
        s[2] += 1 if any(x[0] == k for x in beda) else 0
    print(f"Baris dibandingkan: {len(set(lama) & set(baru))} (bukan nol: {bukan_nol}) · beda: {len(beda)} · "
          f"hanya di satu sisi: {len(hilang)}")
    print("PT | baris | bukan nol | beda")
    for pt in sorted(per_pt):
        print(f"{pt} | {per_pt[pt][0]} | {per_pt[pt][1]} | {per_pt[pt][2]}")
    for k, a, b in beda[:50]:
        print(f"BEDA {k}: lama total={a.get('total_incentive')} proyeksi={a.get('projection_full')} {a.get('galat', '')}"
              f" · baru total={b.get('total_incentive')} proyeksi={b.get('projection_full')} {b.get('galat', '')}")
    for k in hilang[:50]:
        print(f"HANYA {'LAMA' if k in lama else 'BARU'} {k}")
    # G2-B — bulan yang sudah difinalkan: hasil baru wajib sama dengan angka yang difinalkan
    beku_berubah = [k for k in sorted(set(baru)) if "beku" in baru[k] and "galat" not in baru[k]
                    and float(baru[k].get("total_incentive") or 0) != float(baru[k]["beku"])]
    for k in beku_berubah[:50]:
        print(f"BULAN BEKU BERUBAH {k}: beku={baru[k]['beku']} baru={baru[k].get('total_incentive')} "
              f"lama={lama.get(k, {}).get('total_incentive')}")
    print(f"Bulan beku yang berubah (baru ≠ angka difinalkan): {len(beku_berubah)}")
    return 0 if not beda and not hilang and not beku_berubah else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Banding mesin komisi lama vs baru (anti-tujuan 1 komisi per artikel).")
    sub = ap.add_subparsers(dest="perintah", required=True)
    h = sub.add_parser("hitung", help="hitung komisi semua PT × sales × bulan dengan satu pohon kode backend")
    h.add_argument("--backend", required=True, help="folder backend pohon kode yang dipakai (mis. worktree lama)")
    h.add_argument("--keluaran", required=True, help="berkas JSON lines hasil")
    h.add_argument("--bulan", type=int, default=12, help="jumlah bulan ke belakang (bawaan 12)")
    h.add_argument("--akhir", default="", help="bulan terakhir YYYY-MM (bawaan bulan ini WIB)")
    h.add_argument("--pt", default="", help="daftar PT dipisah koma (bawaan semua PT)")
    h.add_argument("--daftar", default="", help="pakai pasangan PT·sales·bulan dari keluaran sebelumnya")
    h.add_argument("--tanpa-triwulan", action="store_true", help="hanya bulan (tanpa triwulan & tahun yang memuatnya)")
    b = sub.add_parser("banding", help="bandingkan dua keluaran `hitung`")
    b.add_argument("lama")
    b.add_argument("baru")
    sk = sub.add_parser("skenario", help="G2-B — hitung skenario data uji KB-0 di basis data tiruan (satu pohon kode)")
    sk.add_argument("--backend", required=True, help="folder backend pohon kode (lama/baru)")
    sk.add_argument("--keluaran", required=True, help="berkas JSON lines hasil")
    bs = sub.add_parser("banding-skenario", help="G2-B — tabel per butir + periksa bulan beku")
    bs.add_argument("lama")
    bs.add_argument("baru")
    args = ap.parse_args()
    if args.perintah == "hitung":
        return asyncio.run(_hitung(args))
    if args.perintah == "skenario":
        return asyncio.run(_skenario(args))
    if args.perintah == "banding-skenario":
        return _banding_skenario(args)
    return _banding(args)


if __name__ == "__main__":
    sys.exit(main())
