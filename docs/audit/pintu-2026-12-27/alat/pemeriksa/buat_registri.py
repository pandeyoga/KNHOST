#!/usr/bin/env python3
"""Sekali jalan: mengubah hasil audit menjadi registri yang dibaca pemeriksa. Sesudah dipasang, registrinya disunting orang/agen, bukan dibuat ulang.

  registri/pekerjaan.json  id pekerjaan → nama, bidang, penilaian audit, pintu resmi (usulan audit), pintu yang ada, pembatalannya
  registri/rute.json       "METODE /alamat" → pekerjaannya dan kelasnya (pintu · langkah · baca · teknis · tanpa_pemakai)
"""
import collections
import glob
import json
import sys

import _dasar as D

A = D.SINI.parents[1]
baca = lambda p: [json.loads(x) for x in open(A / p, encoding="utf-8")]  # noqa: E731

def tulis(nama, data, catatan):
    D.REG_DIR.mkdir(exist_ok=True)
    isi = ",\n".join(f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(data.items()))
    (D.REG_DIR / nama).write_text('{\n "_catatan": ' + json.dumps(catatan, ensure_ascii=False) + ',\n "isi": {\n' + isi + "\n }\n}\n", encoding="utf-8")
    print(nama, len(data))


def main():
    kode = {x["id"]: f"{x['metode']} {x['alamat']}" for x in baca("daftar/server_aksi.jsonl")}
    padan = json.load(open(A / "hasil/B/nama.json", encoding="utf-8"))
    P = {p["id"]: p for p in baca("hasil/B/pekerjaan.jsonl")}
    rute = {}
    for f in sorted(glob.glob(str(A / "hasil/A/P??.aksi.jsonl"))):
        pk = f.split("/")[-1][:3]
        for x in (json.loads(b) for b in open(f, encoding="utf-8")):
            if x["id"] in kode:
                ids = [padan.get(f"{i}@{pk}") or i for i in [x["pekerjaan"], *x.get("juga", [])] if i and i != "-"]
                rute[kode[x["id"]]] = {"kelas": x["kelas"], "pekerjaan": sorted(set(ids), key=ids.index)}
    kerja = {}
    for i, p in P.items():
        pintu = [{"nama": d["nama"], "layar": d.get("layar", ""), "rute": sorted({kode[a] for a in d["aksi"] if a in kode}), "inti": d.get("inti", "")} for d in p["pintu"]]
        u = (p.get("pintu_usulan") or "").lower()
        resmi = next((d for d in pintu if d["nama"].lower() == u), None) or next((d for d in pintu if u and (d["nama"].lower() in u or u in d["nama"].lower())), None)
        kerja[i] = {"nama": p["nama"], "bidang": p["bidang"], "nilai": p["nilai"], "pintu_resmi": p.get("pintu_usulan") or (pintu[0]["nama"] if len(pintu) == 1 else ""),
                    "rute_resmi": (resmi or {}).get("rute", []) if len(pintu) > 1 else (pintu[0]["rute"] if pintu else []), "disetujui_pemilik": "", "pintu": pintu}
    # setiap rute yang disebut dengan nama pekerjaan di luar daftar B tetap harus punya entri
    for k, r in rute.items():
        for i in r["pekerjaan"]:
            kerja.setdefault(i, {"nama": i.replace(".", ": ").replace("_", " "), "bidang": "lain", "nilai": "belum_dinilai", "pintu_resmi": "", "rute_resmi": [], "disetujui_pemilik": "", "pintu": []})
    kur = json.load(open(D.REG_DIR / "_kurasi_batal.json", encoding="utf-8"))
    for i, p in kerja.items():
        p["uang_stok"] = any(i in kur[x] for x in ("tidak_ada", "tidak_perlu", "lewat"))
        p["batal"] = ({"lewat": kur["lewat"][i]} if i in kur["lewat"] else {"tidak_ada": kur["tidak_ada"][i]} if i in kur["tidak_ada"]
                      else {"tidak_perlu": kur["tidak_perlu"][i]} if i in kur["tidak_perlu"] else {})
    tulis("pekerjaan.json", kerja, "Satu pekerjaan usaha = satu baris. pintu_resmi masih USULAN audit sampai disetujui_pemilik terisi (tanggal). Menambah baris = memperkenalkan pekerjaan baru: wajib kartu pekerjaan dan persetujuan pemilik.")
    tulis("rute.json", rute, "Setiap alamat simpan wajib ada di sini dan menunjuk pekerjaan yang ada di pekerjaan.json.")


if __name__ == "__main__":
    sys.exit(main())
