#!/usr/bin/env python3
"""Sekali jalan: mengubah hasil audit menjadi buku daftar pekerjaan yang dibaca pemeriksa `scripts/guardrails/verify_pintu_*.py` (PP-01).

Sudah dijalankan 28 Des 2026. Sesudah itu buku daftarnya disunting orang atau agen, BUKAN dibuat ulang: menjalankan skrip ini lagi menghapus
suntingan itu, jadi ia menolak kecuali diberi `--timpa`.

  scripts/guardrails/data/satu_pintu/pekerjaan.json  id pekerjaan → nama, bidang, penilaian audit, pintu resmi, pintu yang ada, pembatalannya
  scripts/guardrails/data/satu_pintu/rute.json       "METODE /alamat" → pekerjaannya dan kelasnya (pintu · langkah · baca · teknis · tanpa_pemakai)

`disetujui_pemilik` hanya diisi untuk pekerjaan Bagian A (A01–A30), karena hanya itu yang dijawab pemilik. Pintu resmi Bagian B tetap usulan audit.
"""
import glob
import json
import sys
from pathlib import Path

A = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(A.parents[2] / "scripts" / "guardrails"))
import _satu_pintu as D  # noqa: E402

baca = lambda p: [json.loads(x) for x in open(A / p, encoding="utf-8") if x.strip()]  # noqa: E731


def main():
    if (D.REG_DIR / "pekerjaan.json").exists() and "--timpa" not in sys.argv:
        print("buku daftar pekerjaan sudah ada dan sekarang disunting tangan; tidak ditimpa."); return 1
    kode = {x["id"]: f"{x['metode']} {x['alamat']}" for x in baca("daftar/server_aksi.jsonl")}
    padan = json.load(open(A / "hasil/B/nama.json", encoding="utf-8"))
    P = {p["id"]: p for p in baca("hasil/B/pekerjaan.jsonl")}
    resmi = {p["id"]: p for p in baca("hasil/B/pintu_resmi.jsonl")}
    jawab = json.load(open(A / "hasil/B/jawaban_pemilik.json", encoding="utf-8"))
    rute = {}
    for f in sorted(glob.glob(str(A / "hasil/A/P??.aksi.jsonl"))):
        pk = f.split("/")[-1][:3]
        for x in (json.loads(b) for b in open(f, encoding="utf-8")):
            if x["id"] in kode:
                ids = [padan.get(f"{i}@{pk}") or i for i in [x["pekerjaan"], *x.get("juga", [])] if i and i != "-"]
                rute[kode[x["id"]]] = {"kelas": x["kelas"], "pekerjaan": sorted(set(ids), key=ids.index)}
    kerja = {}
    for i, p in P.items():
        u = resmi.get(i); nasib = {d["nama"]: d["nasib"] for d in (u or {}).get("pintu_lain", ())}
        pintu = [{"nama": d["nama"], "layar": d.get("layar") or "", "rute": sorted({kode[a] for a in d["aksi"] if a in kode}), "inti": d.get("inti") or "",
                  "nasib": nasib.get(d["nama"], "resmi")} for d in p["pintu"]]
        j = jawab.get(u["baris"]) if u and u["bagian"] == "A" else None
        kerja[i] = {"nama": p["nama"], "bidang": p["bidang"], "nilai": p["nilai"], "pintu_resmi": u["pintu_resmi"] if u else p.get("pintu_usulan") or (pintu[0]["nama"] if len(pintu) == 1 else ""),
                    "rute_resmi": sorted({r for d in pintu if d["nasib"] == "resmi" for r in d["rute"]}),
                    "disetujui_pemilik": f"2026-12-28 {u['baris']}: {j['jawab']}" if j else "", "pintu": pintu}
    # setiap rute yang disebut dengan nama pekerjaan di luar daftar B tetap harus punya entri
    for k, r in rute.items():
        for i in r["pekerjaan"]:
            kerja.setdefault(i, {"nama": i.replace(".", ": ").replace("_", " "), "bidang": "lain", "nilai": "belum_dinilai", "pintu_resmi": "", "rute_resmi": [], "disetujui_pemilik": "", "pintu": []})
    kur = json.load(open(A / "alat/kurasi_batal.json", encoding="utf-8"))
    asing = [i for x in ("tidak_ada", "tidak_perlu", "lewat") for i in kur[x] if i not in kerja]
    if asing:
        print("kurasi_batal.json menyebut pekerjaan yang tidak dikenal:", ", ".join(asing)); return 1
    for i, p in kerja.items():
        p["uang_stok"] = any(i in kur[x] for x in ("tidak_ada", "tidak_perlu", "lewat"))
        p["batal"] = ({"lewat": kur["lewat"][i]} if i in kur["lewat"] else {"tidak_ada": kur["tidak_ada"][i]} if i in kur["tidak_ada"]
                      else {"tidak_perlu": kur["tidak_perlu"][i]} if i in kur["tidak_perlu"] else {})
    lama_k, lama_r = (D.muat_registri(n).get("isi", {}) for n in ("pekerjaan.json", "rute.json"))
    D.tulis_registri("pekerjaan.json", kerja, "Buku daftar pekerjaan: satu pekerjaan usaha = satu baris. pintu_resmi masih usulan audit sampai disetujui_pemilik terisi (tanggal dan nomor jawabannya). "
                     "Menambah baris = memperkenalkan pekerjaan baru: wajib kartu pekerjaan dan jawaban pemilik. nasib pintu: resmi, tetap, jalan_pintas, ditutup.")
    D.tulis_registri("rute.json", rute, "Setiap alamat simpan wajib ada di sini dan menunjuk pekerjaan yang ada di pekerjaan.json. kelas: pintu (menyelesaikan pekerjaan), langkah (bagian dari pintu yang sudah ada), "
                     "baca (POST yang hanya menghitung), teknis (perawatan sistem), tanpa_pemakai (tidak dipanggil siapa pun).")
    print(f"pekerjaan {len(lama_k)} → {len(kerja)} · rute {len(lama_r)} → {len(rute)}, berubah {sum(lama_r.get(k) != v for k, v in rute.items())} · disetujui pemilik {sum(bool(p['disetujui_pemilik']) for p in kerja.values())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
