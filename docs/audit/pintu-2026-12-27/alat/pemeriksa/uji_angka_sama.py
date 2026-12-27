#!/usr/bin/env python3
"""(f) INV-PINTU-06 — satu nama angka, satu hasil di semua tempat. KERANGKA: bagian statiknya jalan sekarang; bagian bandingnya butuh server uji.

KENAPA. 83 temuan: tiap layar, unduhan, kabar, dan Tanya KN menulis rumusnya sendiri.

DUA BAGIAN:
  S  statik (tanpa server): setiap angka di `registri/angka.json` yang tampil di dua tempat atau lebih harus punya isian `uji`; alamat yang disebut masih
     ada di kode. Jumlah angka tanpa pembanding hanya boleh turun.
  B  banding (`--jalankan`, server uji menyala dengan data acuan): alamat dipanggil sebagai orang yang sama, PT yang sama, lalu hasilnya dibandingkan.
     Dijalankan SESUDAH data acuan melewati jalur sulit (batal, retur, bayar sebagian, koreksi, bulan tertutup); di data yang rapi angka yang salah pun sama.

TIDAK MENANGKAP: tempat yang tidak didaftarkan, angka di layar yang dihitung peramban (`tempat_layar`; butuh uji peramban), dan dua angka yang
namanya sama tetapi memang berbeda arti (itu urusan kamus nama).

Pakai:
  python uji_angka_sama.py [--daftar] [--awal] [--rapikan] [--self-test]
  KN_URL=http://127.0.0.1:8001 KN_AKUN=… KN_SANDI=… KN_PT=… KN_BARANG=… python uji_angka_sama.py --jalankan [nama angka]
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from typing import Any, Callable, Dict, List, Tuple

import _dasar as D
from _dasar import G, Guard, R, X

TOLERANSI = 0.01


def jalur(data: Any, p: str) -> float:
    """`totals.outstanding` · `jumlah(rows[].outstanding)` · `jumlah([].qty)` · `a.x + b.x`."""
    if "+" in p:
        return round(sum(jalur(data, q.strip()) for q in p.split("+")), 6)
    m = re.fullmatch(r"jumlah\((.*?)\[\]\.(.+)\)", p.strip())
    if m:
        baris = _turun(data, m.group(1)) if m.group(1) else data
        if not isinstance(baris, list):
            raise KeyError(f"'{m.group(1) or 'akar'}' bukan daftar")
        return round(sum(float(_turun(b, m.group(2)) or 0) for b in baris), 6)
    v = _turun(data, p.strip())
    if v is None or isinstance(v, (dict, list, str, bool)):
        raise KeyError(f"'{p}' bukan angka: {str(v)[:60]}")
    return float(v)


def _turun(d: Any, p: str) -> Any:
    for q in p.split("."):
        if not isinstance(d, dict) or q not in d:
            raise KeyError(f"tidak ada '{q}' (di {p})")
        d = d[q]
    return d


def bandingkan(uji: List[Dict[str, str]], ambil: Callable[[str], Any]) -> Tuple[bool, List[str]]:
    hasil, galat = [], []
    for u in uji:
        try:
            hasil.append((u, jalur(ambil(u["alamat"]), u["ambil"])))
        except Exception as e:  # noqa: BLE001 — satu tempat yang tidak terbaca = belum terbukti sama
            galat.append(f"tidak terbaca: {u['alamat']} [{u['ambil']}]: {e}")
    sama = bool(hasil) and not galat and len(hasil) > 1 and max(v for _, v in hasil) - min(v for _, v in hasil) <= TOLERANSI
    return sama, [f"{v:>18,.2f}  {u['alamat']} [{u['ambil']}]" for u, v in hasil] + galat


def statik(angka: dict, alamat_kode: set) -> Dict[str, str]:
    h = {}
    for n, a in angka.items():
        if len(a["tempat"]) + len(a["tempat_layar"]) > 1 and len(a.get("uji") or []) < 2:
            h[f"tanpa_pembanding|{n}"] = f"tampil di {len(a['tempat']) + len(a['tempat_layar'])} tempat, belum ada uji banding" + (f"; audit sudah menemukan bedanya ({', '.join(a['temuan'])})" if a["temuan"] else "")
        for u in a.get("uji") or []:
            k = re.sub(r"\{barang\}", "{product_id}", u["alamat"].split("?")[0])
            if not any(re.fullmatch(re.sub(r"\\\{[^}]*\\\}", r"\\{[^}]*\\}", re.escape(k)), x) for x in alamat_kode):
                h[f"alamat_hilang|{n}|{u['alamat']}"] = "alamat di tabel uji sudah tidak ada di kode"
    return h


def pengambil() -> Callable[[str], Any]:
    dasar = os.environ["KN_URL"].rstrip("/"); simpan: Dict[str, Any] = {}

    def minta(metode, u, isi=None, token=""):
        r = urllib.request.Request(dasar + u, method=metode, data=json.dumps(isi).encode() if isi else None,
                                   headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {}), **({"X-Entity-Id": os.environ.get("KN_PT", "")} if os.environ.get("KN_PT") else {})})
        with urllib.request.urlopen(r, timeout=60) as j:
            return json.load(j)
    masuk = minta("POST", "/api/auth/login", {"email": os.environ["KN_AKUN"], "password": os.environ["KN_SANDI"]}); token = masuk.get("token") or masuk.get("access_token")

    def ambil(alamat: str) -> Any:
        u = alamat.split(" ", 1)[1].replace("{barang}", os.environ.get("KN_BARANG", ""))
        if u not in simpan:
            simpan[u] = minta("GET", u, token=token)
        return simpan[u]
    return ambil


def jalan(arg: List[str]) -> int:
    angka = D.muat_registri("angka.json")["isi"]
    if "--jalankan" in arg:
        cari = " ".join(arg[arg.index("--jalankan") + 1:]).lower(); g = Guard("INV-PINTU-06", "angka yang sama di semua tempat (banding)"); ambil = pengambil()
        for n, a in angka.items():
            if len(a.get("uji") or []) > 1 and cari in n.lower():
                g.bump(); sama, rinci = bandingkan(a["uji"], ambil); print(f"  {(G + 'SAMA') if sama else (R + 'BEDA')}{X}  {n}"); [print("      " + x) for x in rinci]
                if not sama:
                    g.add(f"{n}: hasilnya berbeda atau tidak terbaca. Sumber resminya: {a['sumber']}")
        return g.finish()
    kini = statik(angka, {r.kunci for r in D.server().rute()})
    g = Guard("INV-PINTU-06", "satu nama angka, satu hasil (kelengkapan pembanding)")
    if "--json" not in arg:
        ganda = [a for a in angka.values() if len(a["tempat"]) + len(a["tempat_layar"]) > 1]
        print(f"  {len(angka)} nama angka · tampil di lebih dari satu tempat {len(ganda)} · sudah punya pembanding {sum(len(a.get('uji') or []) > 1 for a in ganda)} · audit menemukan beda {sum(bool(a['temuan']) for a in ganda)}")
    return D.jalankan(g, "angka_tanpa_pembanding", kini, "Angka yang tampil di banyak tempat tanpa uji banding. Hanya boleh menyusut.", arg,
                      "Isi `uji` di registri/angka.json, atau pakai fungsi sumbernya sehingga tempatnya tinggal satu.", len(angka))


def uji_diri() -> int:
    g = Guard("INV-PINTU-06 SELF-TEST", "pembanding angka (dua arah)")
    palsu = {"GET /a": {"total": 100.0, "rows": [{"v": 60}, {"v": 40}]}, "GET /b": {"ap": {"x": 90.0, "y": 10}}, "GET /c": {"total": 99}}
    u = lambda *p: [{"alamat": a, "ambil": j} for a, j in p]  # noqa: E731
    ang = {"Hutang": {"tempat": [1, 2], "tempat_layar": [], "temuan": ["PG-1"], "uji": []}, "Kas": {"tempat": [1, 2], "tempat_layar": [], "temuan": [], "uji": u(("GET /api/a/{barang}/s", "x"), ("GET /api/hilang", "x"))}, "Satu": {"tempat": [1], "tempat_layar": [], "temuan": []}}
    for n, dapat, harap in [
        ("sama lewat tiga cara membaca", bandingkan(u(("GET /a", "total"), ("GET /a", "jumlah(rows[].v)"), ("GET /b", "ap.x + ap.y")), palsu.__getitem__)[0], True),
        ("beda satu rupiah memerah", bandingkan(u(("GET /a", "total"), ("GET /c", "total")), palsu.__getitem__)[0], False),
        ("jalur yang salah tidak dianggap sama", bandingkan(u(("GET /a", "total"), ("GET /a", "totl")), palsu.__getitem__)[0], False),
        ("satu tempat saja bukan bukti", bandingkan(u(("GET /a", "total")), palsu.__getitem__)[0], False),
        ("statik", sorted(statik(ang, {"GET /api/a/{pid}/s"})), ["alamat_hilang|Kas|GET /api/hilang", "tanpa_pembanding|Hutang"])]:
        g.bump()
        if dapat != harap:
            g.add(f"kasus '{n}': diharapkan {harap}, dapat {dapat}")
    return g.finish()


if __name__ == "__main__":
    sys.exit(uji_diri() if "--self-test" in sys.argv else jalan(sys.argv[1:]))
