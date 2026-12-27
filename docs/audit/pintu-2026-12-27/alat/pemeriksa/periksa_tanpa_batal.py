#!/usr/bin/env python3
"""(c) INV-PINTU-03 — uang atau stok yang bisa dicatat harus bisa dibatalkan.

KENAPA. 32 temuan (19 berat): pintu maju dibuat, pintu mundurnya tidak. Pesan penolakan kas berkata "batalkan lewat dokumen asalnya", padahal
dokumen asalnya tidak punya batal (PG-467, 472, 509, 551, 553, 555, 577). Orang lalu membuat catatan palsu supaya angkanya cocok.

TIGA PEMERIKSAAN:
  K  jenis kas (dibaca dari kode, tidak tergantung registri): setiap `create_cash(ref_type="X")` harus punya pembatal, yaitu fungsi yang memanggil
     `kas_void_klaim` di layanan yang membuat X atau yang menyebut "X". Layanan yang kasnya boleh dibatalkan langsung dari Transaksi Kas = "manual".
  P  pekerjaan: setiap baris registri ber-`uang_stok` harus mengisi `batal`: {"lewat": pekerjaan} yang punya alamat hidup, atau
     {"tidak_perlu": alasan} yang disetujui pemilik. {"tidak_ada": …} = utang yang harus turun.
  T  alamat simpan BARU yang menyentuh kas, jurnal, atau roll dan pekerjaannya belum bertanda `uang_stok` = merah, supaya pertanyaan "bagaimana
     membatalkannya" selalu dijawab saat lahir.

TIDAK MENANGKAP: pembatalan yang ada tetapi tidak mengembalikan semuanya (mis. PPN masukan tertinggal, PG-516), dan pembatalan yang ada di server tetapi
tidak punya tombol (PG-370; itu terlihat di (b) bila alamatnya tidak dipanggil layar). Keduanya butuh uji maju–mundur di basis data.

Pakai: python periksa_tanpa_batal.py [--daftar] [--awal] [--rapikan] [--json] [--self-test]
"""
from __future__ import annotations

import ast
import sys
from collections import defaultdict
from typing import Dict, List, Set, Tuple

import _dasar as D
from _dasar import Guard

VOID = {"batal_kas", "void_dokumen", "batalkan", "selama_dibalik", "tahan", "lanjutkan_batal"}
UANG = {"cash_transactions", "journal_entries", "inventory_rolls", "inventory_movements"}


def _impor(srv, k, nama):
    i = srv.imp[k[0]].get(nama) or srv._impor(srv.fn[k], k[0]).get(nama)
    return i[1] + ("." + i[2] if i and i[0] == "nama" else "") if i else ""


def jenis_kas(srv: D.Server) -> Tuple[Dict[str, List[str]], Dict[str, Set[str]], List[str]]:
    """→ (jenis → tempat lahirnya, layanan pembatal → teks yang disebutnya, tempat yang jenisnya tidak terbaca)."""
    lahir, pembatal, buta = defaultdict(list), defaultdict(set), []
    for k, node in srv.fn.items():
        for c in ast.walk(node):
            if not isinstance(c, ast.Call):
                continue
            f = getattr(c.func, "attr", getattr(c.func, "id", ""))
            if f == "create_cash":
                a = next((x.value for x in c.keywords if x.arg == "ref_type"), None); v = srv.teks_dari(a, k[0]) if a is not None else None
                tempat = f"{srv.pohon[k[0]][0]}:{c.lineno}"
                if v:
                    lahir[v].append(tempat)
                elif not k[0].endswith("cash_ledger"):
                    buta.append(f"{srv.pohon[k[0]][0]}:{k[1]}")
            elif f in VOID and "kas_void_klaim" in _impor(srv, k, c.func.value.id if isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name) else f):
                pembatal[k[0]] |= {n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    return lahir, pembatal, buta


def kas_tanpa_batal(srv: D.Server) -> Tuple[Dict[str, str], List[str]]:
    lahir, pembatal, buta = jenis_kas(srv); h = {}
    for x, tempat in lahir.items():
        asal = {t.split(":")[0].removeprefix("backend/").removesuffix(".py").replace("/", ".") for t in tempat}
        if x == "manual" or asal & set(pembatal) or any(x in teks for teks in pembatal.values()):
            continue
        h[f"kas|{x}"] = f"kas jenis '{x}' lahir di {', '.join(tempat)}, tidak ada pembatalnya"
    for t in buta:
        if t.split(":")[0].removeprefix("backend/").removesuffix(".py").replace("/", ".") not in pembatal:
            h[f"kas|?{t}"] = "jenis kasnya dirakit saat berjalan dan layanannya tidak punya pembatal; pastikan dengan tangan"
    return h, buta


def kerja_tanpa_batal(kerja: dict, rute: dict, hidup: Set[str]) -> Dict[str, str]:
    h = {}
    pintu = defaultdict(set)
    for k, r in rute.items():
        for i in r["pekerjaan"]:
            if k in hidup:
                pintu[i].add(k)
    for i, p in kerja.items():
        for d in p.get("pintu", ()):
            pintu[i] |= set(d["rute"]) & hidup
    for i, p in kerja.items():
        if not p.get("uang_stok"):
            continue
        b = p.get("batal") or {}
        if b.get("lewat"):
            if b["lewat"] not in kerja:
                h[f"kerja|{i}"] = f"'{p['nama']}' dibatalkan lewat '{b['lewat']}' yang tidak ada di registri"
            elif not pintu[b["lewat"]]:
                h[f"kerja|{i}"] = f"'{p['nama']}' dibatalkan lewat '{b['lewat']}', tetapi pekerjaan itu tidak punya alamat yang hidup"
        elif not b.get("tidak_perlu"):
            h[f"kerja|{i}"] = f"'{p['nama']}' tidak punya pembatalan" + (f" ({b['tidak_ada']})" if b.get("tidak_ada") else ": isi `batal`")
    return h


def dekat(srv: D.Server, k, n: int = 3) -> Set[Tuple[str, str]]:
    lihat, tepi = {k}, [k]
    for _ in range(n):
        tepi = [q for t in tepi for q in srv.panggil(t) if q not in lihat and not srv.PRASARANA.search(q[0])]; lihat |= set(tepi)
    return lihat


def tanpa_tanda(srv: D.Server, kerja: dict, rute: dict) -> Dict[str, str]:
    h, ingat = {}, {}
    for r in srv.rute():
        if r.metode == "GET" or any(kerja.get(i, {}).get("uang_stok") for i in rute.get(r.kunci, {}).get("pekerjaan", ())):
            continue
        kena = set()
        for q in dekat(srv, (r.modul, r.fungsi)):
            if q not in ingat:
                ingat[q] = {c for c, _, _ in srv.tulisan(q)} & UANG
            kena |= ingat[q]
        if kena:
            h[f"{r.kunci}"] = f"menulis {', '.join(sorted(kena))} ({r.berkas}:{r.baris})"
    return h


def jalan(arg: List[str]) -> int:
    srv = D.server(); kerja, rute = D.muat_registri("pekerjaan.json")["isi"], D.muat_registri("rute.json")["isi"]
    kas, buta = kas_tanpa_batal(srv); kini = {**kas, **kerja_tanpa_batal(kerja, rute, {r.kunci for r in srv.rute()})}; tanda = tanpa_tanda(srv, kerja, rute)
    g = Guard("INV-PINTU-03", "uang atau stok yang bisa dicatat harus bisa dibatalkan")
    n = sum(bool(p.get("uang_stok")) for p in kerja.values())
    if "--json" not in arg:
        print(f"  jenis kas {len(jenis_kas(srv)[0])}, tanpa pembatal {len(kas)} · pekerjaan uang/stok {n}, tanpa pembatalan {len(kini) - len(kas)} · jenis kas yang tidak terbaca {len(buta)}: {', '.join(buta)}")
    d = D.GarisDasar("tanpa_batal_tanda")
    if "--awal" in arg:
        d.tulis(tanda, "Alamat lama yang menyentuh uang/stok dan pekerjaannya belum dinilai cara batalnya.")
    elif not {"--json", "--rapikan"} & set(arg):
        for k in d.banding(tanda)[0]:
            g.add(f"BARU  {k} {tanda[k]}; isi `uang_stok: true` dan `batal` di pekerjaannya (registri/pekerjaan.json).")
    return D.jalankan(g, "tanpa_batal", kini, "Jenis kas dan pekerjaan uang/stok yang belum bisa dibatalkan. Hanya boleh menyusut.", arg,
                      "Tulis pembatalnya di perubahan yang sama: kembalikan semua yang ditulis saat maju, dengan alasan.", n + len(tanda))


def uji_diri() -> int:
    g = Guard("INV-PINTU-03 SELF-TEST", "tanpa pembatalan (dua arah)")
    srv = D.Server({
        "services/a.py": 'from services import cash_ledger\nfrom services import kas_void_klaim\nJ = "sewa"\nasync def bayar():\n    await cash_ledger.create_cash(ref_type=J)\nasync def batal():\n    await kas_void_klaim.batal_kas("x")\n',
        "services/b.py": 'from services.cash_ledger import create_cash\nasync def bayar():\n    await create_cash(ref_type="denda")\n',
        "services/c.py": 'from services import cash_ledger\nasync def bayar():\n    await cash_ledger.create_cash(ref_type="pajak")\nasync def lain(r):\n    await cash_ledger.create_cash(ref_type=r)\n',
        "services/d.py": 'from services import kas_void_klaim as kv\nasync def void():\n    q = {"ref_type": "pajak"}\n    await kv.void_dokumen(q)\n',
        "services/cash_ledger.py": "async def create_cash(**k): ...\n", "services/f.py": 'from services import cash_ledger\nfrom services.kas_void_klaim import batal_kas\nasync def bayar():\n    await cash_ledger.create_cash(ref_type="kecil")\nasync def batal():\n    await batal_kas("x")\n', "services/kas_void_klaim.py": "async def batal_kas(x): ...\nasync def void_dokumen(x): ...\n",
        "routers/r.py": 'from fastapi import APIRouter\nfrom services import e\nrouter = APIRouter(prefix="/api")\n@router.post("/jual")\nasync def j():\n    await e.jual()\n@router.post("/catatan")\nasync def c():\n    await db.catatan.insert_one({})\n',
        "services/e.py": "async def jual():\n    await db.cash_transactions.insert_one({})\n"})
    kas, buta = kas_tanpa_batal(srv)
    K = {"x.bayar": {"nama": "Bayar", "uang_stok": True, "batal": {"lewat": "x.batal"}}, "x.batal": {"nama": "Batal"}, "y.bayar": {"nama": "Y", "uang_stok": True, "batal": {}},
         "z.potong": {"nama": "Z", "uang_stok": True, "batal": {"tidak_perlu": "sudah dipotong"}}, "w.lihat": {"nama": "W"}}
    R = {"POST /x/batal": {"kelas": "pintu", "pekerjaan": ["x.batal"]}, "POST /api/jual": {"kelas": "pintu", "pekerjaan": ["w.lihat"]}}
    for n, dapat, harap in [
        ("kas tanpa pembatal", sorted(kas), ["kas|?backend/services/c.py:lain", "kas|denda"]), ("jenis yang tidak terbaca dilaporkan", len(buta), 1),
        ("pekerjaan tanpa batal", sorted(kerja_tanpa_batal(K, R, {"POST /x/batal"})), ["kerja|y.bayar"]),
        ("batalnya tidak punya alamat hidup", sorted(kerja_tanpa_batal(K, R, set())), ["kerja|x.bayar", "kerja|y.bayar"]),
        ("alamat uang tanpa tanda", sorted(tanpa_tanda(srv, K, R)), ["POST /api/jual"]),
        ("sesudah bertanda hijau", sorted(tanpa_tanda(srv, {**K, "w.lihat": {"nama": "W", "uang_stok": True}}, R)), [])]:
        g.bump()
        if dapat != harap:
            g.add(f"kasus '{n}': diharapkan {harap}, dapat {dapat}")
    return g.finish()


if __name__ == "__main__":
    sys.exit(uji_diri() if "--self-test" in sys.argv else jalan(sys.argv[1:]))
