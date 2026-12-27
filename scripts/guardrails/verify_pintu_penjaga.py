#!/usr/bin/env python3
"""INV-PINTU-08: garis dasar dan buku daftar pekerjaan tidak dilonggarkan diam-diam (keputusan pemilik P1).

KENAPA. Cara tercepat menghijaukan pemeriksa adalah menambah garis dasar, kecualian, atau izin. Mesin tidak bisa tahu apakah pemilik setuju, tetapi bisa
menahan yang jelas dilarang dan menaruh sisanya di tempat yang pasti terbaca.

MENAHAN:
  · garis dasar yang bertambah dibanding versi mana pun di riwayat git cabang ini dan di cabang acuan (jumlah per kelompok, lihat `_satu_pintu.KELOMPOK`);
  · `izin`, `disetujui_pemilik`, `tidak_perlu` yang baru ditulis tanpa tanggal jawaban pemilik; pemakai luar baru tanpa keterangan siapa;
  · riwayat git tidak terbaca: tanpa itu kenaikan tidak bisa dilihat.
DITULIS PALING ATAS supaya dibaca pemilik (tidak menahan): pekerjaan baru, alamat simpan baru, pintu tambahan yang diizinkan, persetujuan baru, pekerjaan yang
dinyatakan tidak perlu dibatalkan, alamat baru di pintu resmi, pintu yang diganti sebutannya, penulis kolom yang ditambahkan, dan pemakai luar.

Pemeriksa yang diperluas dan menemukan lebih banyak masalah lama memakai nama garis dasar baru, supaya yang lama tetap hanya boleh turun.
TIDAK MENANGKAP: orang yang menulis tanggal dan "pemilik: setuju" padahal pemilik tidak pernah ditanya. Karena itu daftarnya ditulis paling atas.

Pakai: python scripts/guardrails/verify_pintu_penjaga.py [--acuan origin/main] [--self-test]
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from typing import Dict, List, Optional, Tuple

import _satu_pintu as D
from _satu_pintu import Hasil, Masalah, X, Y

TANGGAL = re.compile(r"^20\d\d-\d\d-\d\d\b.{6,}")
TANYA = "Tanya pemilik dengan kata sehari-hari, lalu tulis jawabannya diawali tanggal, mis. \"2026-12-30 pemilik: boleh, dipakai saat mati listrik\"."


def _git(*a: str, masuk: str = "") -> Optional[str]:
    try:
        r = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(D.AKAR), *a], input=masuk or None, capture_output=True, text=True, encoding="utf-8")
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def isi_git(alamat: List[str]) -> Dict[str, dict]:
    """{"<commit>:<berkas>": isi JSON}; yang tidak ada dilewati. Berkas yang isinya sama hanya dibaca sekali."""
    cek = (_git("cat-file", "--batch-check=%(objectname) %(objecttype)", masuk="\n".join(alamat) + "\n") or "").splitlines(); isi: Dict[str, dict] = {}; h = {}
    for a, c in zip(alamat, cek):
        sha, _, jenis = c.partition(" ")
        if jenis == "blob":
            if sha not in isi:
                isi[sha] = json.loads(_git("cat-file", "blob", sha) or "{}")
            h[a] = isi[sha]
    return h


def bertambah(nama: str, lama: Dict[str, str], kini: Dict[str, str]) -> List[str]:
    """Butir garis dasar yang tidak punya padanan di versi lama. Panggilan layar untuk alamat yang waktu itu belum ada bukan kenaikan."""
    kel = D.KELOMPOK.get(nama, lambda k: k); punya = Counter(kel(D.polos(k)) for k in lama); ada = {D.polos(k) for k in lama}; h = []
    for k in sorted(kini, key=lambda k: (D.polos(k) not in ada, k)):
        q = kel(D.polos(k))
        if nama == "pekerjaan_pemanggil" and q not in punya:
            continue
        if punya[q] <= 0:
            h.append(k)
        else:
            punya[q] -= 1
    return h


def nilai_dasar(kini: Dict[str, Dict[str, str]], versi: Dict[str, List[Dict[str, str]]]) -> List[Masalah]:
    h = []
    for nama, butir in sorted(kini.items()):
        naik = {k for v in versi.get(nama, ()) for k in bertambah(nama, v, butir)}
        for k in sorted(naik):
            h.append(Masalah(f"Garis dasar {nama} bertambah: {k}.", f"scripts/guardrails/baselines/satu_pintu/{nama}.json", "",
                             "Hapus baris itu dan perbaiki kodenya. Garis dasar mencatat masalah lama dan hanya boleh turun; yang memang harus dikecualikan ditulis di buku daftar dengan jawaban pemilik."))
    return h


def nilai_buku(lama: Dict[str, Optional[dict]], kini: Dict[str, dict]) -> Tuple[List[Masalah], List[str]]:
    """→ (yang menahan, yang perlu dibaca pemilik). Berkas yang belum ada di acuan = pemasangan pertama."""
    merah, kuning = [], []

    def jawaban(apa: str, isi: str, di: str) -> None:
        kuning.append(f"{apa}: {isi}")
        if not TANGGAL.match(isi or ""):
            merah.append(Masalah(f"{apa}, tetapi tidak mengutip jawaban pemilik dan tanggalnya (tertulis: '{isi}').", f"{D.BUKU}/{di}", "", TANYA))
    if lama.get("pekerjaan"):
        for i, p in kini.get("pekerjaan", {}).items():
            q = lama["pekerjaan"].get(i)
            if q is None:
                kuning.append(f"pekerjaan BARU: {p['nama']} [{i}], jawaban pemilik: {p.get('disetujui_pemilik') or 'BELUM ADA'}"); q = {}
            for k, v in (p.get("izin") or {}).items():
                if v != (q.get("izin") or {}).get(k):
                    jawaban(f"PINTU TAMBAHAN diizinkan untuk '{p['nama']}' lewat {k}", v, f"pekerjaan.json, baris {i}")
            if p.get("disetujui_pemilik") and p["disetujui_pemilik"] != q.get("disetujui_pemilik"):
                jawaban(f"ditulis disetujui pemilik: '{p['nama']}', pintunya {p.get('pintu_resmi')}", p["disetujui_pemilik"], f"pekerjaan.json, baris {i}")
            elif q.get("disetujui_pemilik") and p.get("pintu_resmi") != q.get("pintu_resmi"):
                merah.append(Masalah(f"Pintu resmi '{p['nama']}' diubah dari '{q.get('pintu_resmi')}' menjadi '{p.get('pintu_resmi')}', padahal yang lama sudah disetujui pemilik ({q['disetujui_pemilik']}).",
                                     f"{D.BUKU}/pekerjaan.json, baris {i}", q.get("pintu_resmi", ""), "Kembalikan. Kalau memang harus berubah: " + TANYA))
            tambah = sorted({D.polos(x) for x in p.get("rute_resmi", ())} - {D.polos(x) for x in q.get("rute_resmi", ())}) if q else []
            if tambah and p.get("disetujui_pemilik"):
                kuning.append(f"pintu resmi '{p['nama']}' ({p.get('pintu_resmi')}) mendapat alamat baru: {', '.join(tambah)}")
            alasan = (p.get("batal") or {}).get("tidak_perlu")
            if alasan and alasan != (q.get("batal") or {}).get("tidak_perlu"):
                jawaban(f"dinyatakan TIDAK PERLU bisa dibatalkan: '{p['nama']}'", alasan, f"pekerjaan.json, baris {i}")
    if lama.get("rute"):
        dulu = {D.polos(k): v for k, v in lama["rute"].items()}
        for k, r in kini.get("rute", {}).items():
            q = dulu.get(D.polos(k)); nama = ", ".join(kini.get("pekerjaan", {}).get(i, {}).get("nama", i) for i in r["pekerjaan"])
            if q is None:
                kuning.append(f"alamat simpan BARU {k} untuk '{nama}', didaftarkan sebagai {r['kelas']}")
            elif q["kelas"] != r["kelas"] and r["kelas"] in ("baca", "teknis", "langkah"):
                kuning.append(f"alamat simpan {k} untuk '{nama}' tadinya {q['kelas']}, sekarang disebut {r['kelas']} sehingga tidak dihitung sebagai pintu")
    if lama.get("pemakai_luar") is not None:
        for k, v in kini.get("pemakai_luar", {}).items():
            if lama["pemakai_luar"].get(k) != v:
                kuning.append(f"alamat {k} katanya dipanggil pihak luar: {v}")
                if len(v) < 20:
                    merah.append(Masalah(f"{k} disebut dipakai pihak luar tanpa keterangan siapa dan di mana buktinya.", f"{D.BUKU}/pemakai_luar.json", "", "Tulis siapa yang memanggil dan di mana buktinya."))
    if lama.get("kolom_penting"):
        for k, v in kini.get("kolom_penting", {}).items():
            tambah = sorted(set(v["pintu"]) - set((lama["kolom_penting"].get(k) or {}).get("pintu", ()))) if k in lama["kolom_penting"] else []
            if tambah:
                kuning.append(f"{', '.join(tambah)} kini boleh menulis {v.get('awam', k)}")
        hilang = sorted(set(lama["kolom_penting"]) - set(kini.get("kolom_penting", {})))
        if hilang:
            merah.append(Masalah(f"Kolom penting dicabut dari penjagaan: {', '.join(hilang)}.", f"{D.BUKU}/kolom_penting.json", "", "Kembalikan. Kolom yang tidak dijaga bisa ditulis dari mana saja."))
    return merah, kuning


def periksa(k: D.Keadaan = None, acuan: str = "") -> Hasil:
    folder = (D.DASAR_DIR, D.REG_DIR); kini = {n: {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(n.glob("*.json"))} for n in folder}
    dasar = {n: d["butir"] for n, d in kini[D.DASAR_DIR].items()}; buku = {n: d["isi"] for n, d in kini[D.REG_DIR].items()}
    jalur = {n: (f / f"{n}.json").relative_to(D.AKAR).as_posix() for f in folder for n in kini[f]}
    riwayat = _git("log", "-n", "80", "--format=%H", "HEAD", "--", *(f.relative_to(D.AKAR).as_posix() for f in folder)); salah: List[Masalah] = []
    if riwayat is None:
        salah.append(Masalah("Riwayat git tidak terbaca, jadi tidak bisa dipastikan garis dasarnya tidak bertambah.", str(D.AKAR), "", "Jalankan dari salinan repo yang lengkap (`git log` harus jalan)."))
    ref = next((r for r in ([acuan] if acuan else ["origin/main", "main"]) if _git("rev-parse", "--verify", "-q", r + "^{commit}")), "")
    if acuan and not ref:
        salah.append(Masalah(f"Cabang acuan '{acuan}' tidak ditemukan.", "", "", "Ambil dulu cabangnya (`git fetch origin main`), atau sebut acuan lain."))
    commit = (riwayat or "").split(); isi = isi_git([f"{c}:{jalur[n]}" for c in [*([ref] if ref else []), *commit] for n in jalur]) if ref or commit else {}
    versi = {n: [isi[a]["butir"] for c in [ref, *commit] for a in [f"{c}:{jalur[n]}"] if a in isi] for n in dasar}
    # Buku daftar dibandingkan dengan acuan; belum ada di sana (cabang yang memasangnya) → dengan versi terakhir yang tersimpan di git.
    lama = {n: next((isi[a]["isi"] for c in [ref, *commit[:1]] for a in [f"{c}:{jalur[n]}"] if a in isi), None) for n in buku}
    merah, kuning = nilai_buku(lama, buku)
    info = [f"dibandingkan dengan {ref or 'riwayat cabang ini saja'} dan {len(commit)} versi lama"] + ([f"{Y}PERLU DIBACA PEMILIK ({len(kuning)}):{X}"] + [f"{Y}!{X} {q}" for q in kuning] if kuning else [])
    h = Hasil("INV-PINTU-08", "garis dasar dan buku daftar tidak dilonggarkan", [], len(jalur), info, salah + nilai_dasar(dasar, versi) + merah, utang=0)
    h.kuning = kuning
    return h


def uji_diri() -> int:
    p = lambda **k: {"nama": "Retur", "pintu_resmi": "Form retur", **k}  # noqa: E731
    dasar = lambda n, lama, kini: len(nilai_dasar({n: dict.fromkeys(kini, "")}, {n: [dict.fromkeys(v, "") for v in lama]}))  # noqa: E731
    lama = {"pekerjaan": {"r": p(disetujui_pemilik="2026-12-28 A21: setuju")}, "rute": {"POST /r/{id}": {"kelas": "pintu", "pekerjaan": ["r"]}}, "pemakai_luar": {}, "kolom_penting": {"roll.grade": {"pintu": ["services.g"]}}}

    def buku(**k):
        m, q = nilai_buku(lama, {**lama, **k}); return len(m), len(q)
    ok = lama["pekerjaan"]["r"]
    return D.uji("INV-PINTU-08", "penjaga garis dasar (merah dan hijau)", [
        ("pemasangan pertama tidak dituduh", (dasar("a", [], ["x"]), nilai_buku({"pekerjaan": None}, {"pekerjaan": {"r": p(izin={"POST /x": "sebab"})}})), (0, ([], []))),
        ("garis dasar sama atau menyusut", dasar("a", [["x", "y"]], ["x"]), 0), ("garis dasar bertambah", dasar("a", [["x", "y"]], ["x", "z"]), 1),
        ("pernah turun lalu naik lagi", dasar("a", [["x", "y"], ["x"]], ["x", "y"]), 1),
        ("fungsi berganti nama", dasar("penulis_kolom", [["roll.grade|services.x.f"]], ["roll.grade|services.x.baru"]), 0),
        ("penulis kedua di modul yang sama", dasar("penulis_kolom", [["roll.grade|services.x.f"]], ["roll.grade|services.x.f", "roll.grade|services.x.g"]), 1),
        ("panggilan layar untuk alamat baru boleh dicatat, layar kedua untuk alamat lama tidak", (dasar("pekerjaan_pemanggil", [["POST /a|A.jsx"]], ["POST /a|A.jsx", "POST /b|B.jsx"]), dasar("pekerjaan_pemanggil", [["POST /a|A.jsx"]], ["POST /a|A.jsx", "POST /a|B.jsx"])), (0, 1)),
        ("tidak ada yang berubah", buku(), (0, 0)),
        ("izin bertanggal terlihat, tidak menahan", buku(pekerjaan={"r": {**ok, "izin": {"POST /x": "2026-12-30 pemilik: boleh"}}}), (0, 1)),
        ("izin tanpa jawaban pemilik menahan", buku(pekerjaan={"r": {**ok, "izin": {"POST /x": "perlu untuk HP"}}}), (1, 1)),
        ("pekerjaan baru terlihat", buku(pekerjaan={"r": ok, "s": p()}), (0, 1)),
        ("pintu resmi yang sudah disetujui diubah", buku(pekerjaan={"r": {**ok, "pintu_resmi": "Tombol lain"}}), (1, 0)),
        ("alamat baru di pintu resmi terlihat, tidak menahan", buku(pekerjaan={"r": {**ok, "rute_resmi": ["POST /r/kilat"]}}), (0, 1)),
        ("alamat pintu diam-diam disebut hanya membaca", buku(rute={"POST /r/{rid}": {"kelas": "baca", "pekerjaan": ["r"]}}), (0, 1)),
        ("alamat simpan baru terlihat", buku(rute={**lama["rute"], "POST /s": {"kelas": "langkah", "pekerjaan": ["r"]}}), (0, 1)),
        ("pemakai luar tanpa keterangan", buku(pemakai_luar={"POST /h": "luar"}), (1, 1)),
        ("penulis kolom ditambahkan", buku(kolom_penting={"roll.grade": {"pintu": ["services.g", "services.z"]}}), (0, 1)),
        ("kolom dicabut dari penjagaan", buku(kolom_penting={}), (1, 0))])


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(uji_diri())
    sys.exit(periksa(None, sys.argv[sys.argv.index("--acuan") + 1] if "--acuan" in sys.argv else "").cetak())
