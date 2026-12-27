#!/usr/bin/env python3
"""(g) INV-PINTU-07 — pesan penolakan hanya menunjuk tombol, menu, atau pengaturan yang benar-benar ada di layar.

KENAPA. 54 temuan "buntu" (16 berat): server menolak dan menyuruh ke jalan yang tidak ada, orang berputar dari satu layar ke layar lain.

APA YANG DIPERIKSA. Semua kalimat di `raise …("…")` di server. Dari tiap kalimat diambil nama yang ditunjuk:
  · bertanda kutip: 'Selesaikan per roll', “Perlu diverifikasi”;
  · sesudah kata penunjuk: "buka Transaksi Kas", "tombol Terima", "di menu Pemasok", "lewat Kebersihan Data".
Nama itu harus tertulis di layar (`frontend/src`), di katalog izin, di label pengaturan, atau di label yang dikirim server ke layar.

TIDAK MENANGKAP, dan ini batas yang jujur: tombol yang ADA tetapi tidak tampil untuk peran atau status itu (PG-032, PG-138), tombol yang ada tetapi
selalu ditolak (PG-019, PG-457), dan kalimat tanpa nama ("batalkan lewat dokumen asalnya", PG-467). Mesin hanya bisa memastikan namanya ada.
Yang lengkap butuh uji peran di peramban: baca pesannya, buka yang disebut, kerjakan.

RATCHET per (nama, fungsi). Pakai: python periksa_pesan_penolakan.py [--daftar] [--awal] [--rapikan] [--json] [--self-test]
"""
from __future__ import annotations

import ast
import re
import sys
from collections import defaultdict
from typing import Dict, List, Set, Tuple

import _dasar as D
from _dasar import Guard

KUTIP = re.compile(r"[\"“‘«]([A-Z][^\"“”‘’»•]{2,70})[\"”’»]|(?<![\w])'([A-Z][^'•]{2,70})'(?!\w)")
KAPITAL = r"[A-Z][\w-]*(?:(?: & | / | )[A-Z][\w-]*)*"
TUNJUK = re.compile(r"\b(?:[Tt]ekan|[Tt]ombol|[Kk]lik|[Mm]enu|[Ll]ayar|[Tt]ab|[Jj]endela|[Ff]ormulir|[Ff]orm|[Bb]uka|[Ll]ewat|[Mm]elalui|[Pp]akai aksi)\s+(" + KAPITAL + r")")
#: kata berhuruf besar yang bukan nama tombol atau layar
UMUM = {"admin", "finance", "manajer", "gudang", "excel", "csv", "pdf", "pt", "po", "so", "pr", "sj", "sku", "qc", "bs", "rfid", "hp", "id", "erp", "epc", "wib", "ppn", "whatsapp", "md", "r&d", "roll", "u300", "kn", "bank",
        "spk", "grn", "sales", "npwp", "nik", "url", "https", "android", "chrome", "coretax", "bca", "anda", "indonesia", "lot", "cs", "wa", "api", "mode", "grade", "stok"}


def rapi(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w&]+", " ", s.lower())).strip()


def teks(n) -> str:
    if isinstance(n, ast.Constant):
        return n.value if isinstance(n.value, str) else "•"
    if isinstance(n, ast.JoinedStr):
        return "".join(teks(v) if isinstance(v, ast.Constant) else "•" for v in n.values)
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Mod)):
        return teks(n.left) + (teks(n.right) if isinstance(n.op, ast.Add) else "")
    if isinstance(n, ast.IfExp):
        return teks(n.body) + " " + teks(n.orelse)
    return "•"


def kalimat(srv: D.Server) -> List[Tuple[str, str, int, str]]:
    """Kalimat utuh di `raise` (bukan tiap potongan sambungannya)."""
    h = []
    for (m, f), node in srv.fn.items():
        for r in ast.walk(node):
            if isinstance(r, ast.Raise) and isinstance(r.exc, ast.Call):
                tumpuk = [*r.exc.args, *(k.value for k in r.exc.keywords)]
                while tumpuk:
                    x = tumpuk.pop()
                    if isinstance(x, ast.Dict):
                        tumpuk += x.values
                    elif isinstance(x, (ast.Constant, ast.JoinedStr, ast.BinOp, ast.IfExp)):
                        t = teks(x)
                        if t.count(" ") > 2:
                            h.append((m, f, r.lineno, t))
    return h


def ditunjuk(t: str) -> List[str]:
    h = [a or b for a, b in KUTIP.findall(t)] + TUNJUK.findall(t); keluar = []
    for q in h:
        q = re.split(r"[.:;(]| — | → ", q)[0].strip(" ,")
        w = rapi(q).split()
        if w and not all(x in UMUM for x in w) and not re.search(r"\d{2,}|/", q) and len(rapi(q)) > 3:
            keluar.append(q)
    return keluar


def tulisan_layar(srv: D.Server, layar: D.Layar) -> str:
    """Semua yang bisa terbaca orang: teks JSX dan string layar; label yang dikirim server (kamus label, katalog izin, pengaturan, status)."""
    b = []
    for t in layar.teks.values():
        b += [x[0] or x[1] or x[2] for x in re.findall(r"\"((?:\\.|[^\"\\\n])*)\"|'((?:\\.|[^'\\\n])*)'|`((?:\\.|[^`\\])*)`", t)]
        b += re.findall(r">([^<>{}]*[A-Za-z][^<>{}]*)<", t) + re.findall(r"[>}]([^<>{}=;()]*[A-Za-z][^<>{}=;()]*)[<{]", t)
    for m, (_, t) in srv.pohon.items():
        for n in ast.walk(t):
            if isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if isinstance(v, (ast.Constant, ast.JoinedStr)) and isinstance(k, ast.Constant):
                        b.append(teks(v))
            elif isinstance(n, ast.Call) and not isinstance(getattr(n, "func", None), type(None)):
                for w in n.keywords:
                    if w.arg in ("label", "nama", "name", "title", "judul", "tombol", "teks", "text") and isinstance(w.value, (ast.Constant, ast.JoinedStr)):
                        b.append(teks(w.value))
        for n in t.body:   # daftar label di tingkat modul: katalog pengaturan, pemetaan akun, jenis kasus, katalog izin
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                b += [x.value for x in ast.walk(n) if isinstance(x, ast.Constant) and isinstance(x.value, str) and 2 < len(x.value) < 90]
    return " | " + " | ".join(rapi(x) for x in b if x) + " | "


def nilai(srv: D.Server, layar: D.Layar) -> Tuple[Dict[str, str], int]:
    layar_teks = tulisan_layar(srv, layar); kini, n, ingat = {}, 0, {}
    for m, f, b, t in kalimat(srv):
        for q in ditunjuk(t):
            n += 1; r = rapi(q)
            if r not in ingat:
                w = r.split(); ingat[r] = any(re.search(r"(?<!\w)" + re.escape(" ".join(w[:i])) + r"(?!\w)", layar_teks) for i in range(len(w), max(0, len(w) - 2) if len(w) > 2 else len(w) - 1, -1))
            if not ingat[r]:
                kini[f"{q}|{m}.{f}"] = f"{srv.pohon[m][0]}:{b} “{t[:170].strip()}”"
    return kini, n


def jalan(arg: List[str]) -> int:
    kini, n = nilai(D.server(), D.layar())
    g = Guard("INV-PINTU-07", "pesan penolakan menunjuk tombol atau layar yang ada")
    if "--json" not in arg:
        print(f"  {len(kalimat(D.server()))} kalimat penolakan · {n} nama ditunjuk · {len(kini)} tidak ditemukan di layar")
    return D.jalankan(g, "pesan_penolakan", kini, "Pesan yang menunjuk nama yang tidak ada di layar. Hanya boleh menyusut.", arg,
                      "Sebut nama persis seperti di layar, atau ambil namanya dari kamus tombol. Pastikan orang yang membaca pesan ini bisa membukanya.", n)


def uji_diri() -> int:
    g = Guard("INV-PINTU-07 SELF-TEST", "pesan penolakan (dua arah)")
    src = ("async def f(n):\n"
           "    raise HTTPException(status_code=409, detail=\"Sudah lunas. Batalkan lewat Transaksi Kas.\")\n"
           "    raise HTTPException(409, f\"Pesanan {n} terkunci; tekan 'Ajukan ulang pesanan' dulu.\")\n"
           "    raise Galat(\"Buka menu Pemasok lalu \" + \"tekan Aktifkan Lagi.\")\n"
           "    raise Galat(\"Minta Admin membuka PO ini lewat Excel.\")\n")
    lay = D.Layar({"A.jsx": 'const a = <Button>Transaksi Kas</Button>; const m = { label: "Pemasok" };'})
    kini, n = nilai(D.Server({"services/x.py": src}), lay)
    for nama, dapat, harap in [("yang tidak ada di layar tertangkap", sorted(k.split("|")[0] for k in kini), ["Ajukan ulang pesanan", "Aktifkan Lagi"]), ("yang ada tidak dituduh, kata umum dilewati", n, 4)]:
        g.bump()
        if dapat != harap:
            g.add(f"kasus '{nama}': diharapkan {harap}, dapat {dapat}")
    return g.finish()


if __name__ == "__main__":
    sys.exit(uji_diri() if "--self-test" in sys.argv else jalan(sys.argv[1:]))
