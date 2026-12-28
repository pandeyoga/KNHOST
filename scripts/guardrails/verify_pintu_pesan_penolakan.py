#!/usr/bin/env python3
"""INV-PINTU-07: pesan penolakan hanya menunjuk tombol, menu, atau pengaturan yang benar-benar ada di layar.

KENAPA. 54 temuan audit 27 Des 2026 (16 berat): server menolak dan menyuruh ke jalan yang tidak ada, orang berputar dari satu layar ke layar lain.

APA YANG DIPERIKSA. Semua kalimat di `raise …("…")` di server, dan jalan pengganti tiap alamat yang ditutup. Dari tiap kalimat diambil nama yang ditunjuk:
  · bertanda kutip: 'Selesaikan per roll', “Perlu diverifikasi”;
  · sesudah kata penunjuk: "buka Transaksi Kas", "tombol Terima", "di menu Pemasok", "lewat Kebersihan Data".
Nama itu harus tertulis di layar (`frontend/src`), di katalog izin, di label pengaturan, atau di label yang dikirim server ke layar.

TIDAK MENANGKAP, dan ini batas yang jujur: tombol yang ADA tetapi tidak tampil untuk peran atau status itu (PG-032, PG-138), tombol yang ada tetapi
selalu ditolak (PG-019, PG-457), dan kalimat tanpa nama ("batalkan lewat dokumen asalnya", PG-467). Mesin hanya bisa memastikan namanya ada.
Yang lengkap butuh uji peran di peramban: baca pesannya, buka yang disebut, kerjakan.

MENAHAN per (nama, modul). Pakai: python scripts/guardrails/verify_pintu_pesan_penolakan.py [--daftar] [--rapikan] [--self-test]
"""
from __future__ import annotations

import ast
import difflib
import re
from typing import Dict, List, Optional, Tuple

import _satu_pintu as D
from _satu_pintu import Bagian, Hasil, Masalah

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


def _kalimat_di(node: ast.AST) -> List[Tuple[int, str]]:
    h = []
    for r in D.simpul(node):
        if isinstance(r, ast.Raise) and isinstance(r.exc, ast.Call):
            tumpuk = [*r.exc.args, *(k.value for k in r.exc.keywords)]
            while tumpuk:
                x = tumpuk.pop()
                if isinstance(x, ast.Dict):
                    tumpuk += x.values
                elif isinstance(x, (ast.Constant, ast.JoinedStr, ast.BinOp, ast.IfExp)):
                    t = teks(x)
                    if t.count(" ") > 2:
                        h.append((r.lineno, t))
    return h


def kalimat(srv: D.Server) -> List[Tuple[str, str, int, str]]:
    """Kalimat utuh di `raise` (bukan tiap potongan sambungannya), ditambah jalan pengganti tiap alamat yang ditutup (`alamat_ditutup.py`)."""
    h = [(m, f, *x) for (m, f), node in srv.fn.items() for x in D.ingat(node, "kalimat", _kalimat_di)]
    return h + [("alamat_ditutup", "_PENGGANTI", 0, x) for x in dict.fromkeys(D.ditutup(srv).values())]


def ditunjuk(t: str) -> List[str]:
    h = [a or b for a, b in KUTIP.findall(t)] + TUNJUK.findall(t); keluar = []
    for q in h:
        q = re.split(r"[.:;(]| — | → ", q)[0].strip(" ,")
        w = rapi(q).split()
        if w and not all(x in UMUM for x in w) and not re.search(r"\d{2,}|/", q) and len(rapi(q)) > 3:
            keluar.append(q)
    return keluar


def _teks_layar(t: str) -> List[str]:
    b = [x[0] or x[1] or x[2] for x in re.findall(r"\"((?:\\.|[^\"\\\n])*)\"|'((?:\\.|[^'\\\n])*)'|`((?:\\.|[^`\\])*)`", t)]
    return b + re.findall(r">([^<>{}]*[A-Za-z][^<>{}]*)<", t) + re.findall(r"[>}]([^<>{}=;()]*[A-Za-z][^<>{}=;()]*)[<{]", t)


def _teks_server(t: ast.Module) -> List[str]:
    b = []
    for n in D.simpul(t):
        if isinstance(n, ast.Dict):
            b += [teks(v) for q, v in zip(n.keys, n.values) if isinstance(v, (ast.Constant, ast.JoinedStr)) and isinstance(q, ast.Constant)]
        elif isinstance(n, ast.Call):
            b += [teks(w.value) for w in n.keywords if w.arg in ("label", "nama", "name", "title", "judul", "tombol", "teks", "text") and isinstance(w.value, (ast.Constant, ast.JoinedStr))]
    for n in t.body:   # daftar label di tingkat modul: katalog pengaturan, pemetaan akun, jenis kasus, katalog izin
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            b += [x.value for x in D.simpul(n) if isinstance(x, ast.Constant) and isinstance(x.value, str) and 2 < len(x.value) < 90]
    return b


_rapi_ingat: Dict[str, str] = {}


def tulisan_layar(srv: D.Server, layar: D.Layar) -> str:
    """Semua yang bisa terbaca orang: teks JSX dan string layar; label yang dikirim server (kamus label, katalog izin, pengaturan, status)."""
    gabung = lambda b: " | ".join(rapi(x) for x in b if x)  # noqa: E731
    h = []
    for t in layar.teks.values():
        if t not in _rapi_ingat:
            _rapi_ingat[t] = gabung(_teks_layar(t))
        h.append(_rapi_ingat[t])
    return " | " + " | ".join(h + [D.ingat(t, "teks_layar", lambda t: gabung(_teks_server(t))) for _, t in srv.pohon.values()]) + " | "


def ada_di_layar(nama: str, layar_teks: str) -> bool:
    """Nama utuh, atau tanpa kata terakhirnya bila lebih dari dua kata: "Transaksi Kas Besar" menunjuk layar Transaksi Kas."""
    w = rapi(nama).split()
    return any(f" {' '.join(w[:i])} " in layar_teks for i in range(len(w), max(0, len(w) - 2) if len(w) > 2 else len(w) - 1, -1))


def nilai(srv: D.Server, layar: D.Layar) -> Tuple[Dict[str, Masalah], int, int, str]:
    layar_teks = tulisan_layar(srv, layar); kini, n, ingat = {}, 0, {}; semua = kalimat(srv)
    for m, f, b, t in semua:
        for q in ditunjuk(t):
            n += 1
            if q not in ingat:
                ingat[q] = ada_di_layar(q, layar_teks)
            if not ingat[q]:
                kini[f"{q}|{m}.{f}"] = Masalah(f"Pesan penolakan menyuruh ke '{q}', padahal nama itu tidak ada di layar mana pun.", f"{srv.pohon[m][0]}:{b} “{t[:170].strip()}”", "",
                                               "Tulis namanya persis seperti di layar, dan pastikan orang yang membaca pesan ini boleh membukanya.", catat=t[:170].strip())
    return kini, n, len(semua), layar_teks


def periksa(k: D.Keadaan, dasar: Optional[Dict[str, str]] = None) -> Hasil:
    kini, n, kal, layar_teks = nilai(k.srv, k.layar)
    b = Bagian("pesan_penolakan", kini, "Pesan yang menunjuk nama yang tidak ada di layar. Hanya boleh menyusut.", dasar)
    if b.baru:
        label = sorted({x for x in layar_teks.split(" | ") if 3 < len(x) < 40})
        for q in b.baru:
            dekat = difflib.get_close_matches(rapi(q.split("|")[0]), label, 3, 0.6)
            kini[q].pintu = "nama di layar yang mirip: " + (", ".join(dekat) or "tidak ada; tanyakan dulu layar mana yang dimaksud")
    return Hasil("INV-PINTU-07", "pesan penolakan menunjuk tombol atau layar yang ada", [b], n, [f"{kal} kalimat penolakan · {n} nama ditunjuk · {len(kini)} tidak ditemukan di layar"])


def uji_diri() -> int:
    src = ("async def f(n):\n"
           "    raise HTTPException(status_code=409, detail=\"Sudah lunas. Batalkan lewat Transaksi Kas.\")\n"
           "    raise HTTPException(409, f\"Pesanan {n} terkunci; tekan 'Ajukan ulang pesanan' dulu.\")\n"
           "    raise Galat(\"Buka menu Pemasok lalu \" + \"tekan Aktifkan Barang.\")\n"
           "    raise Galat(\"Minta Admin membuka PO ini lewat Excel.\")\n")
    k = D.Keadaan(D.Server({"services/x.py": src}), D.Layar({"A.jsx": 'const a = <Button>Transaksi Kas</Button>; const m = { label: "Pemasok" }; const b = <Button>Aktifkan lagi mitra</Button>;'}), {})
    kini, n, _, _ = nilai(k.srv, k.layar); baru = periksa(k, {"Ajukan ulang pesanan|services.x.nama_lama": ""}).baru
    return D.uji("INV-PINTU-07", "pesan penolakan (merah dan hijau)", [
        ("yang tidak ada di layar tertangkap", sorted(q.split("|")[0] for q in kini), ["Ajukan ulang pesanan", "Aktifkan Barang"]),
        ("yang ada tidak dituduh, kata umum dilewati", n, 4),
        ("pesan lama yang fungsinya berganti nama tidak menahan; yang baru menahan dan menyebut nama yang mirip", [("Aktifkan Barang" in m.apa, "aktifkan lagi mitra" in m.pintu) for m in baru], [(True, True)])])


if __name__ == "__main__":
    D.utama(periksa, uji_diri)
