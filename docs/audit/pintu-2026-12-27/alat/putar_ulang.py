#!/usr/bin/env python3
"""Seandainya pemeriksa satu pintu sudah terpasang: commit mana yang akan ditahan? Dipakai mencari salah tuduh sebelum dipasang, dan sesudah pemeriksanya diubah.

Tiap commit dibandingkan dengan induknya: garis dasar dan buku daftar diambil dari keadaan induknya, lalu keadaan sesudah commit diperiksa. Dua kali:
  mentah     alamat baru belum didaftarkan (keadaan orang yang lupa)
  terdaftar  alamat baru didaftarkan seperti di buku daftar sekarang (keadaan orang yang patuh); yang masih tertahan di sini memang pintu tambahan
Kode dibaca dari git; folder kerja tidak disentuh. Aplikasi alat (`middleware/`) memakai versi sekarang.

Pakai: python docs/audit/pintu-2026-12-27/alat/putar_ulang.py [jumlah=20] [--sampai HEAD] [--commit a,b,c] [--dasar cabang] [--json berkas]
--dasar: seluruh cabang diperiksa sekaligus terhadap titik cabangnya, mis. sebelum digabung: --commit kerja/X --dasar main
"""
import gc
import json
import subprocess
import sys
import time
from pathlib import Path

AKAR = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(AKAR / "scripts" / "guardrails"))
import _satu_pintu as D  # noqa: E402
import verify_satu_pintu as V  # noqa: E402

git = lambda *a, **k: subprocess.run(["git", "-C", str(AKAR), *a], capture_output=True, check=True, **k).stdout  # noqa: E731
_isi = {}


def sumber(rev):
    """→ (berkas server, berkas layar) pada `rev`."""
    be, fe, cari = {}, {}, []
    for b in git("ls-tree", "-r", rev, "--", "backend", "frontend/src").decode().splitlines():
        info, p = b.split("\t"); sha = info.split()[2]
        if p.startswith("backend/") and p.endswith(".py") and not D.LEWATI.search(p[8:]):
            be[p[8:]] = sha
        elif p.startswith("frontend/src/") and p.endswith((".js", ".jsx")) and D.bukan_uji(p[13:]):
            fe[p[13:]] = sha
        else:
            continue
        if sha not in _isi:
            cari.append(sha)
    if cari:
        o = git("cat-file", "--batch", input=("\n".join(dict.fromkeys(cari)) + "\n").encode()); i = 0
        while i < len(o):
            j = o.index(b"\n", i); sha, _, n = o[i:j].decode().split(); n = int(n); _isi[sha] = o[j + 1: j + 1 + n].decode("utf-8", "ignore"); i = j + n + 2
    return {k: _isi[s] for k, s in be.items()}, {k: _isi[s] for k, s in fe.items()}


def keadaan(rev, buku, alat, dikenal=None):
    """`dikenal` = alamat yang sudah terdaftar; None = semua alamat di `rev` (induk) dianggap sudah terdaftar."""
    be, fe = sumber(rev); srv, layar = D.Server(be), D.Layar(fe); peta = {D.polos(k): v for k, v in buku["rute"].items()}
    hidup = {D.polos(r.kunci) for r in srv.rute() if r.metode != "GET"}
    asing = {"kelas": "pintu", "pekerjaan": ["lama.tidak_dikenal"]}
    buat = lambda boleh: D.Keadaan(srv, layar, {**buku, "rute": {k: peta.get(k, asing) for k in boleh},  # noqa: E731
                                                "pekerjaan": {**buku["pekerjaan"], "lama.tidak_dikenal": {"nama": "Pekerjaan lama", "nilai": "wajar", "pintu": []}}}, alat)
    return buat(hidup if dikenal is None else dikenal), hidup, buat


def periksa(k, dasar):
    h = {}
    for n, _, m in V.SEMUA:
        if n != "penjaga":
            d = (dasar or {}).get(n, {}); h[n] = m.periksa(k, d if n in ("pekerjaan", "batal") else next(iter(d.values()), {}))
    return h


def main():
    arg = sys.argv[1:]; n = next((a for a in arg if a.isdigit()), "20"); sampai = arg[arg.index("--sampai") + 1] if "--sampai" in arg else "HEAD"
    buku, alat = D.buku(), D.pemakai_alat(); keluar = []
    for rev in arg[arg.index("--commit") + 1].split(",") if "--commit" in arg else git("log", "-n", n, "--no-merges", "--format=%h", sampai, "--", "backend", "frontend/src").decode().split():
        t = time.time(); judul = git("log", "-1", "--format=%cd %s", "--date=format:%d %b %H.%M", rev).decode().strip()
        asal = arg[arg.index("--dasar") + 1] if "--dasar" in arg else rev + "^"; induk, dikenal, _ = keadaan(asal, buku, alat); dasar = {x: {b.nama: dict.fromkeys(b.kini, "") for b in h.bagian} for x, h in periksa(induk, None).items()}; del induk
        kini, hidup, buat = keadaan(rev, buku, alat, dikenal); mentah = periksa(kini, dasar); daftar = periksa(buat(dikenal | hidup), dasar) if hidup - dikenal else mentah
        r = {"commit": rev, "judul": judul, "alamat_baru": sorted(hidup - dikenal), "alamat_tutup": sorted(dikenal - hidup),
             "mentah": {x: [str(m) for m in h.baru] for x, h in mentah.items() if h.baru}, "terdaftar": {x: [str(m) for m in h.baru] for x, h in daftar.items() if h.baru},
             "beres": {x: h.beres for x, h in mentah.items() if h.beres}}
        keluar.append(r); print(f"{rev} {judul[:100]}  [{time.time() - t:.0f} detik]", flush=True)
        print(f"   alamat baru {len(r['alamat_baru'])}, ditutup {len(r['alamat_tutup'])} · ditahan (mentah) {sum(map(len, r['mentah'].values()))} · ditahan (sesudah didaftarkan) {sum(map(len, r['terdaftar'].values()))} · beres {sum(map(len, r['beres'].values()))}", flush=True)
        for x, ms in r["terdaftar"].items():
            for m in ms:
                print(f"   ✗ {x}: {m}", flush=True)
        del kini, mentah, daftar, buat
        be, fe = sumber(asal); pakai = {(r, t) for r, t in be.items()}   # simpan hanya keadaan induknya: commit berikutnya biasanya induk ini juga
        for q in [q for q in D._urai_ingat if q not in pakai]:
            del D._urai_ingat[q]
        for ingatan in (D._nama_ingat, V.verify_pintu_pesan_penolakan._rapi_ingat):
            ingatan.clear()
        isi = {*be.values(), *fe.values()}
        for sha in [h for h, t in _isi.items() if t not in isi]:
            del _isi[sha]
        gc.collect()
    if "--json" in arg:
        Path(arg[arg.index("--json") + 1]).write_text(json.dumps(keluar, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
