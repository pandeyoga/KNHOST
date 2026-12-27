#!/usr/bin/env python3
"""Papan kemajuan dan pemeriksa format. Pakai: python status.py            semua gelombang → STATUS.md
                                       python status.py A P07 [folder]  periksa satu paket gelombang A ("LENGKAP" atau daftar kekurangan)"""
import json, os, re, sys
from collections import Counter, defaultdict
from pathlib import Path
A = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(Path(__file__).parent))
import paket as pk
JENIS = "hasil_beda aturan_beda batal_beda tidak_saling_tahu cara_lama angka_beda aturan_kembar isian_ulang pintu_buntu nama_beda".split()
KELAS, NILAI, BERAT = "pintu langkah baca teknis tanpa_pemakai".split(), "wajar laten disengaja merusak tanya_pemilik satu_pintu".split(), "berat sedang ringan".split()
BUKTI = re.compile(r"^[\w./@{}\[\]-]+\.(py|jsx?|json|md|java|sh)(:\d+(-\d+)?)?")

def baca(f, galat):
    d = []
    if not f.exists(): galat.append(f"tidak ada {f.name}"); return d
    for i, x in enumerate(f.read_text(encoding="utf8").splitlines(), 1):
        if x.strip():
            try: d.append(json.loads(x))
            except Exception as e: galat.append(f"{f.name}:{i} bukan JSON ({e})")
    return d

def bukti_ada(b, akar=A.parents[2]):
    m = BUKTI.match(str(b).strip()); return bool(m) and (akar / str(b).split(":")[0].split(" ")[0]).exists()

def periksa_a(p, folder=None):
    h, _ = pk.bagi(); h = h[p]; D = Path(folder) if folder else A / "hasil/A"; g = []; r = {k: baca(D / f"{p}.{k}.jsonl", g) for k in "aksi layar pekerjaan angka isian temuan lintas".split()}
    def cakup(jenis, mau, isi):
        c = Counter(x.get("id") for x in isi); kurang = [i for i in mau if i not in c]; g.extend([f"{jenis}: belum ada {len(kurang)}: {' '.join(kurang[:12])}"] if kurang else []); g.extend([f"{jenis}: dobel {i}" for i, n in c.items() if n > 1][:8])
    cakup("aksi", [x["id"] for x in h["aksi"] + h["job"]], r["aksi"]); cakup("layar", [x["id"] for x in h["layar"]], r["layar"])
    ada = {x.get("id") for x in r["angka"]}; ku = [x["id"] for x in h["baca"] if x["id"] not in ada]; g.extend([f"angka: belum ada {len(ku)}: {' '.join(ku[:12])}"] if ku else [])
    kerja = {x.get("id") for x in r["pekerjaan"]}; pola = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
    for x in r["aksi"]:
        if x.get("kelas") not in KELAS: g.append(f'aksi {x.get("id")}: kelas "{x.get("kelas")}"')
        if x.get("kelas") in ("pintu", "langkah") and not pola.match(str(x.get("pekerjaan"))): g.append(f'aksi {x.get("id")}: nama pekerjaan "{x.get("pekerjaan")}"')
        elif x.get("kelas") == "pintu" and x["pekerjaan"] not in kerja: g.append(f'aksi {x["id"]}: pekerjaan {x["pekerjaan"]} belum ada di pekerjaan.jsonl')
    for x in r["pekerjaan"]:
        if x.get("nilai") not in NILAI: g.append(f'pekerjaan {x.get("id")}: nilai "{x.get("nilai")}"')
        if not x.get("pintu"): g.append(f'pekerjaan {x.get("id")}: tanpa pintu')
        if len(x.get("pintu") or []) > 1 and not x.get("jalur_gagal"): g.append(f'pekerjaan {x.get("id")}: jalur_gagal kosong')
        if len(x.get("pintu") or []) > 1 and x.get("nilai") == "satu_pintu": g.append(f'pekerjaan {x.get("id")}: pintunya {len(x["pintu"])} tetapi nilai satu_pintu')
        if x.get("nilai") == "merusak" and not x.get("beda"): g.append(f'pekerjaan {x.get("id")}: merusak tanpa beda')
    for i, x in enumerate(r["temuan"], 1):
        k = x.get("kunci") or f"baris {i}"
        for f in "kunci pekerjaan jenis berat judul seharusnya terjadi akibat bukti yakin".split():
            if not x.get(f): g.append(f"temuan {k}: {f} kosong")
        if x.get("jenis") not in JENIS: g.append(f'temuan {k}: jenis "{x.get("jenis")}"')
        if x.get("berat") not in BERAT: g.append(f'temuan {k}: berat "{x.get("berat")}"')
        if not any(bukti_ada(b) for b in x.get("bukti") or []): g.append(f"temuan {k}: tidak ada bukti berkas yang ditemukan di repo")
    n = Counter(x.get("kunci") for x in r["temuan"]); g.extend(f"temuan dobel: {k}" for k, v in n.items() if v > 1)
    return g, r, h

def papan():
    b = ["# Papan kemajuan audit pintu ganda", "", "> Dibuat skrip (`python alat/status.py`); jangan diubah dengan tangan.", "", "## Gelombang A: memetakan setiap aksi ke pekerjaan", "",
         "| Paket | Modul | Aksi | Angka | Layar | Pekerjaan | Pintu ganda | Temuan (berat) | Keadaan |", "|---|---|---|---|---|---|---|---|---|"]; t = Counter()
    for p in pk.PAKET:
        g, r, h = periksa_a(p); na, nb, nl = len(h["aksi"]) + len(h["job"]), len(h["baca"]), len(h["layar"]); id_ = lambda k, m: len({x.get("id") for x in r[k]} & {x["id"] for x in m})
        a, k, l = id_("aksi", h["aksi"] + h["job"]), id_("angka", h["baca"]), id_("layar", h["layar"]); gd = sum(len(x.get("pintu") or []) > 1 for x in r["pekerjaan"]); br = sum(x.get("berat") == "berat" for x in r["temuan"])
        t.update(a=a, na=na, k=k, nk=nb, l=l, nl=nl, p=len(r["pekerjaan"]), g=gd, t=len(r["temuan"]), b=br)
        b.append(f'| {p} | {pk.PAKET[p][0]} | {a}/{na} | {k}/{nb} | {l}/{nl} | {len(r["pekerjaan"])} | {gd} | {len(r["temuan"])} ({br}) | {"lengkap" if not g else "belum" if a + k + l == 0 else f"{len(g)} kekurangan"} |')
    b.append(f'| **Jumlah** | | **{t["a"]}/{t["na"]}** | **{t["k"]}/{t["nk"]}** | **{t["l"]}/{t["nl"]}** | **{t["p"]}** | **{t["g"]}** | **{t["t"]} ({t["b"]})** | |')
    for judul, pola in (("Gelombang B dan C: menjalankan lewat tiap pintu", "hasil/C/*.jsonl"), ("Gelombang D: jalur tidak lancar", "hasil/D/*.jsonl"), ("Gelombang E: lintas modul", "hasil/E/*.jsonl"), ("Gelombang F: dibantah pemeriksa lain", "hasil/F/*.jsonl")):
        d = [json.loads(x) for f in sorted(A.glob(pola)) for x in f.read_text(encoding="utf8").splitlines() if x.strip()]
        b += ["", f"## {judul}", "", f"{len(d)} catatan. " + ", ".join(f"{k}: {v}" for k, v in Counter(str(x.get("hasil") or x.get("putusan") or "-") for x in d).most_common())] if d else ["", f"## {judul}", "", "Belum mulai."]
    (A / "STATUS.md").write_text("\n".join(b) + "\n", encoding="utf8"); print("\n".join(b))

if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "A":
        g, r, h = periksa_a(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
        print("LENGKAP" if not g else f"{len(g)} KEKURANGAN\n" + "\n".join(g[:60])); print({k: len(v) for k, v in r.items()})
    else: papan()
