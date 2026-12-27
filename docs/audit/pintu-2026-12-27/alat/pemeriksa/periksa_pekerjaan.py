#!/usr/bin/env python3
"""(a) INV-PINTU-01 — satu pekerjaan satu pintu: tidak ada alamat simpan, pekerjaan, pintu, atau pemanggil layar yang lahir tanpa didaftarkan.

KENAPA. 393 dari 717 temuan audit 27 Des lahir karena fitur baru menulis jalannya sendiri untuk pekerjaan yang sudah punya jalan. Aturan
"cari dulu, baru menulis" tidak bisa ditegakkan karena tidak ada daftar yang bisa dicari mesin. Sekarang ada: `registri/`.

MERAH bila:
  R1  ada alamat simpan (POST/PUT/PATCH/DELETE) di kode yang tidak ada di `registri/rute.json`, atau menunjuk pekerjaan yang tidak dikenal;
  R2  alamat di registri sudah tidak ada di kode (registri basi menyesatkan yang mencari);
  R3  sebuah pekerjaan mendapat alamat pintu yang belum ada di garis dasar = pintu tambahan. Hijau hanya bila barisnya di `pekerjaan.json`
      memuat `"izin": {"POST /alamat": "2026-12-30 pemilik: alasan"}`;
  R4  ada pekerjaan baru tanpa `disetujui_pemilik` dan `kartu` (berkas kartu pekerjaan). Pesannya menyebut pekerjaan yang mirip;
  R5  sebuah alamat simpan dipanggil dari LEBIH BANYAK berkas layar daripada sebelumnya. Memindahkan panggilan ke berkas lain atau memakai
      komponen formulir yang sama tidak merah.

TIDAK MENANGKAP: cabang kedua di dalam satu alamat (`if mode == …`), jalan lewat tugas terjadwal, Tanya KN, atau impor yang memanggil layanan langsung
(itu urusan (d) periksa_penulis_kolom), dan orang yang mendaftarkan pekerjaan lama dengan nama baru (R4 hanya memberi daftar yang mirip).

Pakai: python periksa_pekerjaan.py [--daftar] [--cari kata] [--awal] [--rapikan] [--self-test]
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple

import _dasar as D
from _dasar import Guard, X, Y

ABAIKAN = {"yang", "dari", "untuk", "atau", "dan", "di", "ke", "ini", "itu", "oleh", "satu", "dengan", "sesudah", "lewat", "baru", "data"}


def kata(s: str) -> Set[str]:
    return {re.sub(r"^(me|mem|men|meng|meny|pe|pem|pen|peng)(?=[a-z]{4})|(kan|an|nya|i)$", "", w) for w in re.findall(r"[a-z]{3,}", s.lower().replace("_", " "))} - ABAIKAN


def mirip(i: str, nama: str, kerja: dict, n: int = 4) -> List[str]:
    o, _, k = i.partition("."); a = kata(nama) | kata(o); h = []
    for j, p in kerja.items():
        if j == i:
            continue
        b = kata(p["nama"]) | kata(j.partition(".")[0]); s = len(a & b) / (len(a | b) or 1) + (0.35 if j.partition(".")[0] == o else 0) + (0.15 if j.endswith("." + k) else 0)
        if s >= 0.35:
            h.append((s, f"{j} ({p['nama']}; pintu resmi: {p['pintu_resmi'] or 'belum ditetapkan'})"))
    return [x for _, x in sorted(h, reverse=True)[:n]]


BAGIAN = ["1. Pekerjaannya", "2. Sudah ada?", "3. Pintu resminya", "4. Siapa lagi yang memanggil", "5. Yang ikut berubah", "6. Cara membatalkannya", "7. Cara lama yang ditutup",
          "8. Angka yang terpengaruh", "9. Jalur tidak lancar", "10. Yang belum pasti"]


def kartu_kurang(isi: str) -> List[str]:
    """Bagian kartu pekerjaan yang hilang, kosong, atau masih `(isi…)`."""
    bagian = {b.split("\n", 1)[0].strip(): b.partition("\n")[2].strip() for b in re.split(r"(?m)^## ", isi)[1:]}
    return [b for b in BAGIAN if not any(j.startswith(b) and t and "(isi" not in t for j, t in bagian.items())]


def kartu_sah(p: str) -> bool:
    q = D.AKAR / p
    return q.exists() and not kartu_kurang(q.read_text(encoding="utf-8"))


def pintu_kini(kerja: dict, rute: dict) -> Dict[str, Set[str]]:
    h = defaultdict(set)
    for k, r in rute.items():
        if r["kelas"] in ("pintu", "langkah", "tanpa_pemakai"):
            for i in r["pekerjaan"]:
                h[i].add(k)
    for i, p in kerja.items():
        for d in p.get("pintu", ()):
            h[i] |= {k for k in d["rute"] if k in rute}
    return h


def pemanggil(layar: D.Layar, rute_kode: List[D.Rute]) -> Dict[str, Set[str]]:
    """alamat → berkas layar yang memanggilnya. Hanya yang seluruh ruas tetapnya terbaca; alamat yang langkahnya dirakit saat berjalan
    (`/x/${id}/${langkah}`) tidak dihitung, supaya tidak menuduh dari tebakan."""
    c = D.Pencocok([r for r in rute_kode if r.metode != "GET"]); h = defaultdict(set)
    ruas = lambda a: [q for q in re.sub(r"^/api", "", a).strip("/").split("/") if q]  # noqa: E731
    for f, _, m, us in layar.panggilan():
        for u in us:
            for r in c.cari(m, u):
                if all(a.startswith("{") or a == b for a, b in zip(ruas(r.alamat), ruas(u))):
                    h[r.kunci].add(f)
    return h


def nilai(kode: Set[str], tempat: Dict[str, str], kerja: dict, rute: dict, panggil: Dict[str, Set[str]], dasar_pintu: Dict[str, str], dasar_kerja: Dict[str, str],
          dasar_panggil: Dict[str, str], ada_berkas=kartu_sah) -> List[Tuple[str, str]]:
    m: List[Tuple[str, str]] = []
    for k in sorted(kode - set(rute)):
        m.append(("R1", f"{k} ({tempat.get(k, '')}) belum terdaftar. Pekerjaan apa ini? Cari dulu: `--cari <kata>`. Bila pekerjaannya sudah ada, panggil pintu resminya, jangan buat alamat baru."))
    for k in sorted(set(rute) - kode):
        m.append(("R2", f"{k} sudah tidak ada di kode; hapus barisnya dari registri/rute.json dan dari pintu di pekerjaan.json."))
    for k, r in sorted(rute.items()):
        for i in r["pekerjaan"]:
            if i not in kerja:
                m.append(("R1", f"{k} menunjuk pekerjaan '{i}' yang tidak ada di registri/pekerjaan.json."))
        if not r["pekerjaan"] and r["kelas"] == "pintu":
            m.append(("R1", f"{k} berkelas pintu tetapi tanpa pekerjaan."))
    for i, p in sorted(kerja.items()):
        if i not in dasar_kerja and not (p.get("disetujui_pemilik") and p.get("kartu") and ada_berkas(p["kartu"])):
            s = mirip(i, p["nama"], kerja)
            m.append(("R4", f"pekerjaan baru '{i}' ({p['nama']}) belum punya kartu yang lengkap (`kartu`: berkas docs/kartu/….md) dan persetujuan pemilik." + (" Mirip dengan: " + " · ".join(s) if s else "")))
    for i, ks in sorted(pintu_kini(kerja, rute).items()):
        if i not in dasar_kerja:
            continue
        for k in sorted(ks):
            if f"{i}|{k}" not in dasar_pintu and k not in (kerja.get(i, {}).get("izin") or {}):
                p = kerja[i]
                m.append(("R3", f"pintu tambahan untuk '{p['nama']}' [{i}]: {k}. Pintu resminya: {p['pintu_resmi'] or 'belum ditetapkan, tanyakan pemilik'}; sudah ada {len(p.get('pintu', []))} pintu. Panggil yang resmi, atau tutup yang lama di perubahan yang sama."))
    lama = defaultdict(set)
    for b in dasar_panggil:
        k, f = b.split("|"); lama[k].add(f)
    for k, fs in sorted(panggil.items()):
        baru = fs - lama.get(k, set())
        if len(fs) > len(lama.get(k, ())) and k in rute and lama.get(k):
            m.append(("R5", f"{k} kini juga dipanggil dari {', '.join(sorted(baru))}; sebelumnya dari {', '.join(sorted(lama[k])[:3])}. Pakai komponen formulir atau pembantu kirim yang sudah ada, jangan menulis panggilan kedua."))
    return m


def jalan(argumen: List[str]) -> int:
    kerja, rute = D.muat_registri("pekerjaan.json")["isi"], D.muat_registri("rute.json")["isi"]
    if "--cari" in argumen:
        q = " ".join(argumen[argumen.index("--cari") + 1:]); w = kata(q)
        h = sorted(((len(w & (kata(p["nama"]) | kata(i) | {x for d in p.get("pintu", []) for x in kata(d["nama"])})), i) for i, p in kerja.items()), reverse=True)
        for n, i in h[:8]:
            if n:
                p = kerja[i]; print(f"{i}: {p['nama']}\n   pintu resmi: {p['pintu_resmi'] or '(belum ditetapkan)'} {' · '.join(p['rute_resmi'][:3])}\n   dibatalkan lewat: {(p.get('batal') or {}).get('lewat') or (p.get('batal') or {}).get('tidak_perlu') or ('BELUM ADA' if p.get('uang_stok') else '-')}")
                for d in p.get("pintu", []):
                    print(f"     - {d['nama']} [{d['layar']}] {' · '.join(d['rute'][:2])} → {d['inti']}")
        return 0
    srv = D.server(); r = srv.rute(); layar = D.layar(); pg = pemanggil(layar, r)
    kode = {x.kunci for x in r if x.metode != "GET"}; tempat = {x.kunci: f"{x.berkas}:{x.baris}" for x in r}
    dp, dk, dl = D.GarisDasar("pekerjaan_pintu"), D.GarisDasar("pekerjaan_id"), D.GarisDasar("pekerjaan_pemanggil")
    kini_p = {f"{i}|{k}": "" for i, ks in pintu_kini(kerja, rute).items() for k in ks}; kini_l = {f"{k}|{f}": "" for k, fs in pg.items() for f in fs}
    if "--awal" in argumen:
        dp.tulis(kini_p, "pekerjaan|alamat yang sudah ada saat dipasang; hanya boleh menyusut"); dk.tulis({i: "" for i in kerja}, "pekerjaan yang dikenal saat dipasang")
        dl.tulis(kini_l, "alamat|berkas layar yang memanggilnya saat dipasang"); print(len(kini_p), len(kerja), len(kini_l)); return 0
    if "--rapikan" in argumen:
        for d, kini in ((dp, kini_p), (dl, kini_l)):
            d.tulis({k: v for k, v in (d.butir if d is dp else kini).items() if k in kini}, "hanya boleh menyusut")
        return 0
    g = Guard("INV-PINTU-01", "satu pekerjaan satu pintu (registri pekerjaan)")
    g.bump(len(kode) + len(kerja) + len(kini_l))
    ganda = {i: p for i, p in kerja.items() if len(p.get("pintu", [])) > 1}
    rusak = {i: p for i, p in ganda.items() if p["nilai"] == "merusak"}
    print(f"  {len(kode)} alamat simpan · {len(kerja)} pekerjaan · {sum(len(v) for v in pg.values())} pasangan alamat–berkas layar")
    print(f"  pekerjaan berpintu lebih dari satu: {len(ganda)}; di antaranya aturannya berbeda (merusak): {len(rusak)}, kelebihan pintunya {sum(len(p['pintu']) - 1 for p in rusak.values())} ← angka yang harus turun")
    print(f"  pekerjaan yang pintu resminya sudah disetujui pemilik: {sum(bool(p['disetujui_pemilik']) for p in kerja.values())}")
    if "--daftar" in argumen:
        for i, p in sorted(rusak.items()):
            print(f"   {i} ×{len(p['pintu'])}: {p['nama']} → {Y}{p['pintu_resmi'] or '(belum ditetapkan)'}{X}")
    for kode_r, pesan in nilai(kode, tempat, kerja, rute, pg, dp.butir, dk.butir, dl.butir):
        g.add(f"[{kode_r}] {pesan}")
    return g.finish()


def uji_diri() -> int:
    g = Guard("INV-PINTU-01 SELF-TEST", "registri pekerjaan (bukti-merah dua arah)")
    p = lambda n, **k: {"nama": n, "nilai": "wajar", "pintu_resmi": "Form retur", "pintu": [], "disetujui_pemilik": "", **k}  # noqa: E731
    srv = D.Server({"routers/a.py": 'from fastapi import APIRouter\nBASE = "/x"\nrouter = APIRouter(prefix="/api")\n@router.post("/retur")\nasync def buat(): ...\n'
                                    '@router.post(f"{BASE}/{{id}}/batal")\nasync def batal(): ...\n@router.get("/retur")\nasync def daftar(): ...\n'})
    kode = {r.kunci for r in srv.rute() if r.metode != "GET"}
    lyr = D.Layar({"A.jsx": 'const go = () => axios.post(`${API}/retur`, b);\n// axios.post(`${API}/x/1/batal`)\n', "B.jsx": 'const u = ok ? `${API}/x/${id}/batal` : null; moneyPost(u, {}, k);'})
    pg = pemanggil(lyr, srv.rute())
    kerja = {"retur.buat": p("Mengajukan retur"), "retur.batal": p("Membatalkan retur")}
    rute = {"POST /api/retur": {"kelas": "pintu", "pekerjaan": ["retur.buat"]}, "POST /api/x/{id}/batal": {"kelas": "pintu", "pekerjaan": ["retur.batal"]}}
    dp = {"retur.buat|POST /api/retur": "", "retur.batal|POST /api/x/{id}/batal": ""}; dk = {i: "" for i in kerja}; dl = {"POST /api/retur|A.jsx": "", "POST /api/x/{id}/batal|B.jsx": ""}
    kasus = [
        ("rute terbaca dari penanda, termasuk f-string", kode == set(rute), True),
        ("panggilan terbaca, komentar tidak", pg == {"POST /api/retur": {"A.jsx"}, "POST /api/x/{id}/batal": {"B.jsx"}}, True),
    ]
    j = lambda **k: [x[0] for x in nilai(**{**dict(kode=kode, tempat={}, kerja=kerja, rute=rute, panggil=pg, dasar_pintu=dp, dasar_kerja=dk, dasar_panggil=dl, ada_berkas=lambda q: True), **k})]  # noqa: E731
    r2 = {**rute, "POST /api/retur-cepat": {"kelas": "pintu", "pekerjaan": ["retur.buat"]}}
    kasus += [
        ("keadaan sama = hijau", j(), []),
        ("alamat baru tak terdaftar", j(kode=kode | {"POST /api/retur-cepat"}), ["R1"]),
        ("terdaftar sebagai pintu kedua", j(kode=set(r2), rute=r2), ["R3"]),
        ("pintu kedua dengan izin pemilik", j(kode=set(r2), rute=r2, kerja={**kerja, "retur.buat": p("Mengajukan retur", izin={"POST /api/retur-cepat": "2026-12-30 pemilik"})}), []),
        ("alamat hilang, registri basi", j(kode=kode - {"POST /api/retur"}), ["R2"]),
        ("pekerjaan baru tanpa persetujuan", j(kerja={**kerja, "retur.ajukan": p("Mengajukan retur baru")}), ["R4"]),
        ("pekerjaan baru dengan kartu dan persetujuan", j(kerja={**kerja, "retur.ajukan": p("x", disetujui_pemilik="2026-12-30", kartu="k.md")}), []),
        ("layar kedua memanggil alamat yang sama", j(panggil={**pg, "POST /api/retur": {"A.jsx", "C.jsx"}}), ["R5"]),
        ("panggilan pindah berkas bukan pintu baru", j(panggil={**pg, "POST /api/retur": {"C.jsx"}}), []),
        ("kartu kosong ditolak", len(kartu_kurang("## 1. Pekerjaannya\nid: (isi)\n## 3. Pintu resminya\nservices/x.py:f\n")), 9),
        ("kartu lengkap diterima", kartu_kurang("".join(f"## {b}\nisi\n" for b in BAGIAN)), []),
        ("nama mirip disebut", "retur.buat" in " ".join(mirip("retur.ajukan", "Mengajukan retur baru", kerja)), True),
    ]
    for n, dapat, harap in kasus:
        g.bump()
        if dapat != harap:
            g.add(f"kasus '{n}': diharapkan {harap}, dapat {dapat}")
    return g.finish()


if __name__ == "__main__":
    sys.exit(uji_diri() if "--self-test" in sys.argv else jalan(sys.argv[1:]))
