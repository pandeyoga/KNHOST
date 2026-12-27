#!/usr/bin/env python3
"""INV-PINTU-01: satu pekerjaan satu pintu. Tidak ada alamat simpan, pekerjaan, atau pemanggil layar yang lahir tanpa dicocokkan dengan buku daftarnya.

KENAPA. 393 dari 717 temuan audit 27 Des 2026 lahir karena fitur baru menulis jalannya sendiri untuk pekerjaan yang sudah punya jalan. "Cari dulu, baru
menulis" tidak bisa ditegakkan selama tidak ada daftar yang bisa dicari mesin. Sekarang ada: `data/satu_pintu/pekerjaan.json` dan `rute.json`.

MENAHAN bila:
  R1  ada alamat simpan (POST/PUT/PATCH/DELETE) di kode yang belum terdaftar, atau terdaftar pada pekerjaan yang tidak dikenal;
  R3  sebuah pekerjaan mendapat pintu tambahan. Tidak ditahan: pintu pertama pekerjaan yang belum punya pintu, pintu baru yang menggantikan pintu lama di
      perubahan yang sama, alamat pintu resmi yang sudah disetujui pemilik (`rute_resmi`), langkah tambahan pada dokumen yang sama (`kelas: langkah`),
      dan yang barisnya di pekerjaan.json memuat `"izin": {"POST /alamat": "2026-12-30 pemilik: alasan"}`;
  R4  ada pekerjaan baru tanpa `disetujui_pemilik` (diawali tanggal) dan `kartu` (berkas docs/kartu/….md yang terisi);
  R5  sebuah alamat simpan dipanggil dari LEBIH BANYAK berkas layar daripada sebelumnya: formulir kedua untuk pekerjaan yang sama.
MENGINGATKAN SAJA: alamat yang sudah ditutup masih tertulis di buku daftar; `--rapikan` mencabutnya supaya tidak bisa dibuka lagi diam-diam.

TIDAK MENANGKAP: cabang kedua di dalam satu alamat (`if mode == …`), jalan lewat tugas terjadwal, Tanya KN, atau impor yang memanggil layanan langsung
(dijaga verify_pintu_penulis_kolom), dan orang yang mendaftarkan pekerjaan lama dengan nama baru (R4 hanya menyebut yang mirip).

Pakai: python scripts/guardrails/verify_pintu_pekerjaan.py [--cari kata] [--daftar] [--rapikan] [--self-test]
"""
from __future__ import annotations

import ast
import re
import sys
from collections import defaultdict
from typing import Dict, List, Set

import _satu_pintu as D
from _satu_pintu import Bagian, Hasil, Masalah

ABAIKAN = {"yang", "dari", "untuk", "atau", "dan", "di", "ke", "ini", "itu", "oleh", "satu", "dengan", "sesudah", "lewat", "baru", "data", "api"}
PINTU = ("pintu", "langkah", "tanpa_pemakai")
TANGGAL = re.compile(r"^20\d\d-\d\d-\d\d\b.{6,}")
CARI = "python scripts/guardrails/verify_pintu_pekerjaan.py --cari <kata>"
BAGIAN = ["1. Pekerjaannya", "2. Sudah ada?", "3. Pintu resminya", "4. Siapa lagi yang memanggil", "5. Yang ikut berubah", "6. Cara membatalkannya", "7. Cara lama yang ditutup",
          "8. Angka yang terpengaruh", "9. Jalur tidak lancar", "10. Yang belum pasti"]


def kata(s: str) -> Set[str]:
    return {re.sub(r"^(me|mem|men|meng|meny|pe|pem|pen|peng)(?=[a-z]{4})|(kan|an|nya|i)$", "", w) for w in re.findall(r"[a-z]{3,}", re.sub(r"\{\w+\}", " ", s.lower()).replace("_", " "))} - ABAIKAN


def dokumen(k: str) -> str:
    """Dokumen yang disentuh sebuah alamat: `POST /api/goods-receipts/{id}/close` dan `/api/goods-receipts/arrival` → `goods-receipts`."""
    r = [q for q in re.sub(r"^\w+ /api", "", k).strip("/").split("/") if q]; n = next((i for i, q in enumerate(r) if q.startswith("{")), max(1, len(r) - 1))
    return "/".join(r[:n])


def satu_dokumen(q: str, lama: Set[str]) -> bool:
    """`…/trip/picking-list/cetak` adalah langkah di `…/trip/picking-list`; awalan satu ruas (`hr`) terlalu umum untuk disebut satu dokumen."""
    a = dokumen(q)
    return any(a == b or min(a, b, key=len).count("/") > 0 and max(a, b, key=len).startswith(min(a, b, key=len) + "/") for b in lama)


def mirip(k: D.Keadaan, i: str, nama: str, n: int = 3) -> List[str]:
    """Pekerjaan yang namanya mirip `nama`, dengan pintu resminya."""
    o, _, aksi = i.partition("."); a = kata(nama) | kata(o); h = []
    for j, p in k.kerja.items():
        if j != i:
            b = kata(p["nama"]) | kata(j.partition(".")[0])
            s = len(a & b) / (len(a | b) or 1) + (0.35 if o and j.partition(".")[0] == o else 0) + (0.15 if aksi and j.endswith("." + aksi) else 0)
            if s >= 0.3:
                h.append((s, j))
    return [f"{k.kerja[j]['nama']}: {k.pintu_resmi(j)}" for _, j in sorted(h, reverse=True)[:n]]


def mirip_alamat(k: D.Keadaan, r: D.Rute, n: int = 3) -> List[str]:
    """Pekerjaan yang alamatnya menyentuh dokumen yang sama atau katanya mirip alamat, nama fungsi, dan uraian fungsinya."""
    doc = ast.get_docstring(k.srv.fn[(r.modul, r.fungsi)]) or ""; a = kata(r.alamat.replace("-", " ") + " " + r.fungsi + " " + doc.split("\n")[0]); nilai: Dict[str, float] = defaultdict(float)
    for q, isi in k.rute.items():
        s = (1.0 if dokumen(q) == dokumen(r.kunci) else 0) + len(a & kata(q.replace("-", " "))) / (len(a) or 1)
        for j in isi["pekerjaan"]:
            nilai[j] = max(nilai[j], s + 0.8 * len(a & kata(k.kerja.get(j, {}).get("nama", ""))) / (len(a) or 1))
    atas = sorted(((s, j) for j, s in nilai.items() if s >= 0.4 and j in k.kerja), reverse=True)[:n]
    return [f"{k.kerja[j]['nama']}: {k.pintu_resmi(j)}" for _, j in atas]


def kartu_kurang(isi: str) -> List[str]:
    """Bagian kartu pekerjaan yang hilang, kosong, atau masih `(isi…)`."""
    bagian = {b.split("\n", 1)[0].strip(): b.partition("\n")[2].strip() for b in re.split(r"(?m)^## ", isi)[1:]}
    return [b for b in BAGIAN if not any(j.startswith(b) and t and "(isi" not in t for j, t in bagian.items())]


def kartu_sah(p: str) -> bool:
    q = D.AKAR / p
    return q.exists() and not kartu_kurang(q.read_text(encoding="utf-8"))


def pintu_kini(k: D.Keadaan) -> Dict[str, Set[str]]:
    """pekerjaan → alamat simpan yang masih hidup di kode."""
    h = defaultdict(set)
    for q, r in k.rute.items():
        if q in k.simpan and r["kelas"] in PINTU:
            for i in r["pekerjaan"]:
                h[i].add(q)
    for i, p in k.kerja.items():
        h[i] |= {q for d in p["pintu"] for q in d["rute"] if q in k.simpan and q in k.rute}
    return h


def pemanggil(k: D.Keadaan) -> Dict[str, Set[str]]:
    """alamat → berkas layar yang memanggilnya. Hanya yang seluruh ruas tetapnya terbaca; alamat yang langkahnya dirakit saat berjalan
    (`/x/${id}/${langkah}`) tidak dihitung, supaya tidak menuduh dari tebakan."""
    c = D.Pencocok(k.simpan.values()); h = defaultdict(set)
    ruas = lambda a: [q for q in re.sub(r"^/api", "", a).strip("/").split("/") if q]  # noqa: E731
    for f, _, m, us in k.layar.panggilan():
        for u in us:
            for r in c.cari(m, u):
                if all(a.startswith("{") or a == b for a, b in zip(ruas(r.alamat), ruas(u))):
                    h[r.kunci].add(f)
    return h


def periksa(k: D.Keadaan, dasar: Dict[str, Dict[str, str]] = None, ada_kartu=kartu_sah) -> Hasil:
    d = lambda n: D.baca_dasar(n) if dasar is None else dasar.get(n, {})  # noqa: E731
    salah: List[Masalah] = []; tempat = {q: f"{r.berkas}:{r.baris} {r.fungsi}" for q, r in k.simpan.items()}
    tertutup = [q for q in k.rute if q not in k.simpan]
    for q in sorted(set(k.simpan) - set(k.rute)):
        s = mirip_alamat(k, k.simpan[q]); lama = [t for t in tertutup if dokumen(t) == dokumen(q)]
        salah.append(Masalah(f"Alamat simpan baru {q} belum ada di buku daftar pekerjaan.", tempat[q], " | ".join(s) or f"belum ketemu yang mirip; cari dengan {CARI}",
                             (f"Kalau ini hanya {lama[0]} yang berganti nama, ganti namanya di {D.BUKU}/rute.json. " if lama else "")
                             + "Bila pekerjaannya sudah ada, hapus alamat ini dan panggil pintu resminya. Bila ini hanya langkah di dalam pintu itu, daftarkan di "
                             f"{D.BUKU}/rute.json dengan kelas langkah. Bila pekerjaannya benar-benar baru, tanya pemilik dulu, lalu isi kartunya di docs/kartu/."))
    for q, r in sorted(k.rute.items()):
        asing = [i for i in r["pekerjaan"] if i not in k.kerja]
        if asing or (not r["pekerjaan"] and r["kelas"] == "pintu"):
            salah.append(Masalah(f"{q} terdaftar pada pekerjaan yang tidak dikenal: {', '.join(asing) or '(kosong)'}.", f"{D.BUKU}/rute.json", "", f"Tulis id pekerjaan yang ada di pekerjaan.json. Cari dengan {CARI}."))
    kerja = Bagian("pekerjaan_id", {i: Masalah(f"Pekerjaan baru '{p['nama']}' [{i}] belum disetujui pemilik.", f"{D.BUKU}/pekerjaan.json", catat="") for i, p in k.kerja.items()},
                   "Pekerjaan yang dikenal saat dipasang. Yang baru butuh jawaban pemilik dan kartu.", d("pekerjaan_id"),
                   sah=lambda i: bool(TANGGAL.match(k.kerja[i].get("disetujui_pemilik") or "")) and bool(k.kerja[i].get("kartu")) and ada_kartu(k.kerja[i]["kartu"]))
    for i in kerja.baru:
        m = kerja.kini[i]; m.pintu = "yang mirip: " + (" | ".join(mirip(k, i, k.kerja[i]["nama"])) or "tidak ada")
        m.lakukan = "Kalau sama dengan yang mirip itu, pakai pintunya dan hapus baris ini. Kalau memang baru: tanya pemilik dengan kata sehari-hari, tulis jawabannya di `disetujui_pemilik` " \
                    "(diawali tanggal), dan isi kartunya di docs/kartu/ (`kartu`)."
    hidup = pintu_kini(k); lama_pintu = d("pekerjaan_pintu"); butir = {}; dok_lama: Dict[str, Set[str]] = defaultdict(set)
    for b in lama_pintu:
        i, q = b.split("|"); dok_lama[i].add(dokumen(q))
    for i, qs in hidup.items():
        if i in k.kerja:
            p = k.kerja[i]
            for q in qs:
                butir[f"{i}|{q}"] = Masalah(f"Pintu tambahan untuk pekerjaan '{p['nama']}': {q}. Pekerjaan ini sudah punya {max(1, len(p['pintu']))} cara.", tempat[q], k.pintu_resmi(i),
                                            "Panggil pintu resminya, bukan membuat jalan baru. Bila yang baru ini penggantinya, tutup pintu lamanya di perubahan yang sama. "
                                            + (f"Bila ini hanya langkah di dokumen yang sama, tulis kelas langkah di {D.BUKU}/rute.json. " if satu_dokumen(q, dok_lama[i]) else "")
                                            + "Bila dua-duanya perlu ada, tanya pemilik, lalu tulis jawabannya di `izin` pekerjaan ini.", catat="")

    def pintu_sah(b: str) -> bool:
        i, q = b.split("|"); p = k.kerja[i]
        if TANGGAL.match(p["izin"].get(q) or ""):
            return True
        if i in kerja.dasar and not dok_lama[i] and len({dokumen(x) for x in hidup[i]}) == 1:   # pintu pertama pekerjaan yang sudah dikenal
            return True
        if q in p.get("rute_resmi", ()) and TANGGAL.match(p.get("disetujui_pemilik") or "") or i in kerja.baru:   # pintu resminya; pekerjaan baru yang belum disetujui sudah ditahan R4
            return True
        return k.rute.get(q, {}).get("kelas") == "langkah" and satu_dokumen(q, dok_lama[i])
    pintu = Bagian("pekerjaan_pintu", butir, "pekerjaan|alamat yang sudah ada saat dipasang. Hanya boleh menyusut.", lama_pintu, sah=pintu_sah)
    per_alamat: Dict[str, List[str]] = defaultdict(list)   # satu alamat yang menyentuh beberapa pekerjaan cukup ditahan sekali
    for b in pintu.baru:
        per_alamat[b.split("|")[1]].append(b)
    for q, bs in per_alamat.items():
        utama = pintu.kini[bs[0]]
        for b in bs[1:]:
            i = b.split("|")[0]; utama.pintu += f" | {k.kerja[i]['nama']}: {k.pintu_resmi(i)}"; pintu.baru.remove(b)
    pg = pemanggil(k); awal = d("pekerjaan_pemanggil"); per: Dict[str, List[str]] = {}
    for b in awal:
        q, f = b.split("|"); per.setdefault(D.polos(q), []).append(f)
    panggil = Bagian("pekerjaan_pemanggil", {f"{q}|{f}": Masalah(
        f"Layar kedua mengirim {q} sendiri.", f"frontend/src/{f}", "formulir atau pembantu kirim yang sudah ada: " + (", ".join(sorted(per.get(D.polos(q), ()))[:3]))
        + "".join(f"; pekerjaannya {k.kerja[i]['nama']}, pintunya {k.pintu_resmi(i)}" for i in k.rute.get(q, {}).get("pekerjaan", ())[:1] if i in k.kerja),
        "Buka formulir yang sama atau pindahkan kirimannya ke satu pembantu yang dipakai keduanya; jangan menulis panggilan kedua.", catat="") for q, fs in pg.items() for f in fs},
        "alamat|berkas layar yang memanggilnya. Boleh pindah berkas, tidak boleh bertambah.", awal, sah=lambda b: D.polos(b.split("|")[0]) not in per)
    ganda = {i: p for i, p in k.kerja.items() if len(p["pintu"]) > 1}; rusak = {i: p for i, p in ganda.items() if p["nilai"] == "merusak"}
    info = [f"{len(k.simpan)} alamat simpan · {len(k.kerja)} pekerjaan · {len(panggil.kini)} pasangan alamat dan berkas layar · pintu resmi yang sudah disetujui pemilik: {sum(bool(p.get('disetujui_pemilik')) for p in k.kerja.values())}",
            f"pekerjaan yang pintunya lebih dari satu: {len(ganda)}; aturannya berbeda (merusak): {len(rusak)}, kelebihan pintunya {sum(len(p['pintu']) - 1 for p in rusak.values())}"]
    if tertutup:
        info.append(f"{D.G}↓{D.X} {len(tertutup)} alamat sudah ditutup tetapi masih tertulis di buku daftar: {', '.join(sorted(tertutup)[:3])}. Cabut supaya tidak bisa dibuka lagi diam-diam: {D.RAPIKAN}")
    return Hasil("INV-PINTU-01", "satu pekerjaan satu pintu (buku daftar pekerjaan)", [pintu, kerja, panggil], len(k.simpan) + len(k.kerja) + len(panggil.kini), info, salah, utang=len(rusak))


def rapikan_buku(k: D.Keadaan) -> int:
    """Cabut alamat yang sudah tidak ada di kode dari rute.json dan dari pintu di pekerjaan.json. Pintu yang semua alamatnya tertutup ikut dicabut."""
    mati = {D.polos(q) for q in k.rute if q not in k.simpan}
    if not mati:
        return 0
    rute, kerja = D.muat_registri("rute.json"), D.muat_registri("pekerjaan.json"); hidup = lambda q: D.polos(q) not in mati  # noqa: E731
    for p in kerja["isi"].values():
        p["rute_resmi"] = [q for q in p.get("rute_resmi", ()) if hidup(q)]
        p["pintu"] = [{**d, "rute": [q for q in d["rute"] if hidup(q)]} for d in p.get("pintu", ()) if not d["rute"] or any(map(hidup, d["rute"]))]
    D.tulis_registri("rute.json", {q: r for q, r in rute["isi"].items() if hidup(q)}, rute["_catatan"]); D.tulis_registri("pekerjaan.json", kerja["isi"], kerja["_catatan"])
    return len(mati)


def cari(q: str) -> int:
    kerja = D.muat_registri("pekerjaan.json")["isi"]; w = kata(q)
    skor = lambda i, p: len(w & (kata(p["nama"]) | kata(i.replace(".", " ")))) + 0.5 * len(w & {x for d in p.get("pintu", []) for x in kata(d["nama"])})  # noqa: E731
    h = sorted(((skor(i, p), i) for i, p in kerja.items()), key=lambda x: (-x[0], x[1]))
    for n, i in h[:8]:
        if n:
            p, b = kerja[i], kerja[i].get("batal") or {}
            print(f"{i}: {p['nama']}\n   pintu resmi: {p['pintu_resmi'] or '(belum ditetapkan)'} {' · '.join(p['rute_resmi'][:3])}"
                  f"\n   persetujuan pemilik: {p.get('disetujui_pemilik') or 'belum, masih usulan audit'}\n   dibatalkan lewat: {b.get('lewat') or b.get('tidak_perlu') or ('BELUM ADA' if p.get('uang_stok') else '-')}")
            for d in p.get("pintu", []):
                print(f"     - [{d.get('nasib', '')}] {d['nama']} ({d['layar'] or 'tanpa layar'}) {' · '.join(d['rute'][:2])} → {d['inti']}")
    if not h or not h[0][0]:
        print("Tidak ada yang cocok. Coba kata lain: nama dokumennya, atau kata kerjanya (terima, bayar, batal, retur, pindah).")
    return 0


def uji_diri() -> int:
    P = lambda n, *q, **x: {"nama": n, "nilai": "wajar", "pintu_resmi": "Form retur", "rute_resmi": list(q), "pintu": [{"nama": "Form retur", "rute": list(q)}] if q else [], **x}  # noqa: E731
    dasar_py = ('from fastapi import APIRouter\nBASE = "/retur"\nrouter = APIRouter(prefix="/api")\n@router.post("/retur")\nasync def buat(): ...\n'
                '@router.post(f"{BASE}/{{id}}/batal")\nasync def batal(): ...\n@router.get("/retur")\nasync def daftar(): ...\n')
    layar = {"A.jsx": 'const go = () => axios.post(`${API}/retur`, b);\n// axios.post(`${API}/retur/1/batal`)\n', "B.jsx": 'const u = ok ? `${API}/retur/${id}/batal` : null; moneyPost(u, {}, k);'}
    kerja = {"retur.buat": P("Mengajukan retur", "POST /api/retur"), "retur.batal": P("Membatalkan retur", "POST /api/retur/{id}/batal")}
    rute = {"POST /api/retur": {"kelas": "pintu", "pekerjaan": ["retur.buat"]}, "POST /api/retur/{id}/batal": {"kelas": "pintu", "pekerjaan": ["retur.batal"]}}
    dasar = {"pekerjaan_pintu": {"retur.buat|POST /api/retur": "", "retur.batal|POST /api/retur/{id}/batal": ""}, "pekerjaan_id": {i: "" for i in kerja},
             "pekerjaan_pemanggil": {"POST /api/retur|A.jsx": "", "POST /api/retur/{id}/batal|B.jsx": ""}}

    def j(py=dasar_py, lay=layar, kerja=kerja, rute=rute, penuh=False, dikenal=()):
        h = periksa(D.Keadaan(D.Server({"routers/a.py": py}), D.Layar(lay), {"pekerjaan": kerja, "rute": rute}), {**dasar, "pekerjaan_id": {**dasar["pekerjaan_id"], **dict.fromkeys(dikenal, "")}}, ada_kartu=lambda q: True)
        return h if penuh else [re.match(r"Alamat|Pintu|Pekerjaan|Layar|\S+ \S+ terdaftar", m.apa).group(0).split()[0] for m in h.baru]
    kilat = dasar_py + '@router.post("/retur-kilat")\nasync def kilat():\n    """Mengajukan retur cepat"""\n'; foto = dasar_py + '@router.post("/retur/{id}/foto")\nasync def foto(): ...\n'
    daftar = lambda q, i, kls="pintu": {**rute, q: {"kelas": kls, "pekerjaan": [i]}}  # noqa: E731
    pesan = str(j(kilat, penuh=True).baru[0])
    pindah = dasar_py.replace('"/retur")\nasync def buat', '"/retur/ajukan")\nasync def buat')
    lengkap = P("Menukar retur", "POST /api/retur-kilat", disetujui_pemilik="2026-12-30 pemilik: boleh", kartu="k.md")
    return D.uji("INV-PINTU-01", "buku daftar pekerjaan (merah dan hijau)", [
        ("keadaan sama = hijau; rute f-string dan komentar terbaca benar", j(), []),
        ("alamat baru yang belum terdaftar", j(kilat), ["Alamat"]),
        ("pesannya menyebut pintu resmi dan yang harus dilakukan", all(x in pesan for x in ("Form retur (POST /api/retur) [retur.buat]", "routers/a.py", "tanya pemilik")), True),
        ("terdaftar sebagai pintu kedua", j(kilat, rute=daftar("POST /api/retur-kilat", "retur.buat")), ["Pintu"]),
        ("disebut langkah padahal dokumennya lain", j(kilat, rute=daftar("POST /api/retur-kilat", "retur.buat", "langkah")), ["Pintu"]),
        ("langkah pada dokumen yang sama tidak ditahan", j(foto, rute=daftar("POST /api/retur/{id}/foto", "retur.buat", "langkah")), []),
        ("tombol untuk langkah baru itu tidak disangka layar kedua", j(foto, lay={**layar, "F.jsx": "axios.post(`${API}/retur/${id}/foto`, b)"}, rute=daftar("POST /api/retur/{id}/foto", "retur.buat", "langkah")), []),
        ("satu alamat untuk dua pekerjaan ditahan sekali", j(kilat, rute={**rute, "POST /api/retur-kilat": {"kelas": "pintu", "pekerjaan": ["retur.buat", "retur.batal"]}}), ["Pintu"]),
        ("alamat baru pintu resmi yang sudah disetujui pemilik", j(kilat, rute=daftar("POST /api/retur-kilat", "retur.buat"), kerja={**kerja, "retur.buat": P("Mengajukan retur", "POST /api/retur", "POST /api/retur-kilat", disetujui_pemilik="2026-12-28 A21: setuju")}), []),
        ("disebut pintu resmi tanpa jawaban pemilik tetap ditahan", j(kilat, rute=daftar("POST /api/retur-kilat", "retur.buat"), kerja={**kerja, "retur.buat": P("Mengajukan retur", "POST /api/retur", "POST /api/retur-kilat")}), ["Pintu"]),
        ("pintu pertama pekerjaan yang sudah dikenal tetapi belum punya pintu", j(kilat, rute=daftar("POST /api/retur-kilat", "retur.cetak"), kerja={**kerja, "retur.cetak": P("Mencetak retur")}, dikenal=["retur.cetak"]), []),
        ("dua dokumen sekaligus untuk pekerjaan yang belum punya pintu", j(kilat + foto[len(dasar_py):], rute={**daftar("POST /api/retur-kilat", "retur.cetak"), "POST /api/retur/{id}/foto": {"kelas": "pintu", "pekerjaan": ["retur.cetak"]}}, kerja={**kerja, "retur.cetak": P("Mencetak retur")}, dikenal=["retur.cetak"]), ["Pintu", "Pintu"]),
        ("pintu kedua dengan izin pemilik", j(kilat, rute=daftar("POST /api/retur-kilat", "retur.buat"), kerja={**kerja, "retur.buat": {**kerja["retur.buat"], "izin": {"POST /api/retur-kilat": "2026-12-30 pemilik: boleh"}}}), []),
        ("izin tanpa tanggal tidak berlaku", j(kilat, rute=daftar("POST /api/retur-kilat", "retur.buat"), kerja={**kerja, "retur.buat": {**kerja["retur.buat"], "izin": {"POST /api/retur-kilat": "perlu"}}}), ["Pintu"]),
        ("pintu baru yang menggantikan pintu lama tidak ditahan", j(pindah, lay={"B.jsx": layar["B.jsx"]}, rute=daftar("POST /api/retur/ajukan", "retur.buat")), []),
        ("alamat yang ditutup hanya diingatkan", (j(dasar_py.split("@router.post(f")[0]), "sudah ditutup" in " ".join(j(dasar_py.split("@router.post(f")[0], penuh=True).info)), ([], True)),
        ("nama isian yang berganti bukan alamat baru", j(dasar_py.replace("{{id}}", "{{retur_id}}")), []),
        ("terdaftar pada pekerjaan yang tidak dikenal", j(kilat, rute=daftar("POST /api/retur-kilat", "retur.entah")), ["POST"]),
        ("pekerjaan baru tanpa jawaban pemilik", j(kerja={**kerja, "retur.tukar": P("Menukar retur")}), ["Pekerjaan"]),
        ("pekerjaan baru dengan jawaban dan kartu", j(kilat, kerja={**kerja, "retur.tukar": lengkap}, rute=daftar("POST /api/retur-kilat", "retur.tukar")), []),
        ("pintu kedua untuk pekerjaan yang baru disetujui", j(foto, kerja={**kerja, "retur.tukar": lengkap}, rute=daftar("POST /api/retur/{id}/foto", "retur.tukar")), ["Pintu"]),
        ("layar kedua mengirim alamat yang sama", j(lay={**layar, "C.jsx": layar["A.jsx"]}), ["Layar"]),
        ("kiriman pindah berkas bukan layar kedua", j(lay={"C.jsx": layar["A.jsx"], "B.jsx": layar["B.jsx"]}), []),
        ("satu dokumen: alamat bertingkat ya, sekadar satu modul tidak", [satu_dokumen("POST /api/logistics/trip/picking-list/cetak", {"logistics/trip"}), satu_dokumen("POST /api/hr/leave/{id}/x", {"hr"}), satu_dokumen("POST /api/hr/leave/{id}/x", {"hr/leave"})], [True, False, True]),
        ("kartu kosong ditolak", len(kartu_kurang("## 1. Pekerjaannya\nid: (isi)\n## 3. Pintu resminya\nservices/x.py:f\n")), 9),
        ("kartu lengkap diterima", kartu_kurang("".join(f"## {b}\nisi\n" for b in BAGIAN)), []),
    ])


if __name__ == "__main__":
    if "--cari" in sys.argv:
        sys.exit(cari(" ".join(sys.argv[sys.argv.index("--cari") + 1:])))
    if {"--rapikan", "--update"} & set(sys.argv):
        print(f"  buku daftar: {rapikan_buku(D.kini())} alamat yang sudah ditutup dicabut")
    D.utama(periksa, uji_diri)
