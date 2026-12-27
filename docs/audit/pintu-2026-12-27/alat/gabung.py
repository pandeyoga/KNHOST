#!/usr/bin/env python3
"""Gelombang B: menggabungkan keluaran semua paket menjadi satu daftar per pekerjaan. Boleh dijalankan ulang kapan saja.

Pakai: python gabung.py          tulis ulang hasil/B/{nama.json,pekerjaan.jsonl,temuan.jsonl,angka.jsonl,pola.md} lalu periksa
       python gabung.py periksa  hanya memeriksa keluaran yang ada
       python gabung.py usul     temuan yang belum dinilai penormal, beserta calon kembarnya

Penilaian manusia ada di hasil/B/putusan_*.json (tidak pernah ditulis skrip ini):
  putusan_nama.json    aturan {"nama@P12"|"nama@*": "nama_baku"}, bidang {objek: bidang}, nama_tampil {baku: kalimat}
  putusan_pintu.json   {baku: [["P02:nama_lama:nama pintu", ...pintu yang sama], ...]}; yang pertama menjadi nama pintunya
  putusan_nilai.json   {baku: {"nilai": .., "sebab": ..}} bila nilai terburuk antar paket tidak tepat
  putusan_temuan.json  gabung [[induk, anggota, ...]], mirip [[..]], pekerjaan {induk: baku}, tambahan [temuan baru gelombang B]
  putusan_angka.json   kelompok angka beserta beda rumusnya
  putusan_pola.json    sebab yang sama, kalimatnya, dan temuan mana masuk ke mana
nomor.json menyimpan nomor PG tiap temuan; nomor yang sudah dipakai tidak pernah berubah, temuan susulan mendapat nomor berikutnya.
Kode temuan: "P07:kunci" (gelombang A), "C/P07:kunci" dan seterusnya (gelombang C sampai F), "B:angka..." (gelombang B).
Sesudah ada temuan susulan: jalankan, baca `usul`, catat yang kembar di putusan_temuan.json (yang pertama = induk), jalankan lagi."""
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

A = Path(__file__).resolve().parents[1]; B = A / "hasil/B"
BIDANG = ("penjualan pelanggan barang_harga pesanan_khusus_rnd desain_pemasaran pembelian penerimaan stok pengiriman mutu_makloon retur piutang hutang "
          "kas_bank akuntansi_antar_pt sdm perangkat pengaturan_akses meja_laporan").split()
BERAT, YAKIN = ["berat", "sedang", "ringan"], ["tinggi", "sedang", "rendah"]
NILAI = ["merusak", "tanya_pemilik", "laten", "disengaja", "wajar", "satu_pintu"]
GAGAL = "batal sebagian ubah_belakangan bersamaan mati_di_tengah bulan_tutup data_lama".split()


def baca(f):
    d = []
    for i, x in enumerate(Path(f).read_text(encoding="utf8").splitlines(), 1):
        if x.strip():
            try: d.append(json.loads(x))
            except ValueError as e: sys.exit(f"{f}:{i} bukan JSON ({e})")
    return d

def putusan(n):
    f = B / f"putusan_{n}.json"
    return json.loads(f.read_text(encoding="utf8")) if f.exists() else {}

def semua(jenis, gel="A"):
    """Semua baris satu jenis berkas dari satu gelombang. Nama paketnya = nama berkas sebelum titik pertama."""
    return [{**x, "_p": f.name.split(".")[0], "_g": gel} for f in sorted(A.glob(f"hasil/{gel}/*.jsonl")) if f.name.split(".")[1:-1] == ([jenis] if jenis else []) for x in baca(f)]

def daftar(x):
    return x if isinstance(x, list) else [x] if x else []

def tulis(nama, baris):
    (B / nama).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in baris), encoding="utf8")

NAMA, TUJUAN, GEL = putusan("nama"), {}, "ACDEF"

def baku(k, p):
    """Aturan paketnya, lalu aturan semua paket; nama yang di semua aturan menuju satu tempat dan bukan nama baku dipakai juga untuk paket lain."""
    a = NAMA.get("aturan", {})
    if not TUJUAN:
        for x, t in a.items(): TUJUAN.setdefault(x.split("@")[0], set()).add(t)
        for x in semua("pekerjaan"):   # nama yang masih dipakai apa adanya oleh pemiliknya tidak ikut dialihkan
            if f'{x["id"]}@{x["_p"]}' not in a and f'{x["id"]}@*' not in a: TUJUAN.pop(x["id"], None)
    return a.get(f"{k}@{p}") or a.get(f"{k}@*") or (next(iter(TUJUAN[k])) if len(TUJUAN.get(k, ())) == 1 else k)

def bidang(k):
    return NAMA.get("bidang", {}).get(str(k).split(".")[0], "?")

def rujuk(x):
    return ("" if x["_g"] == "A" else x["_g"] + "/") + f'{x["_p"]}:{x["kunci"]}'

def unik(xs):
    return list(dict.fromkeys(x for x in xs if x))


# ── 1. nama ─────────────────────────────────────────────────────────────────
def buat_nama():
    ada = defaultdict(set)
    for g in GEL[:-1]:   # gelombang F (pembantahan, ukuran yang terlewat) tidak menamai pekerjaan
        for j in ("pekerjaan", "aksi", "layar", "isian", "temuan", "lintas", ""):
            for x in semua(j, g):
                nama = [x.get("id")] if j == "pekerjaan" else daftar(x.get("pekerjaan")) + daftar(x.get("juga"))
                for k in nama:
                    if k and k != "-": ada[k].add(x["_p"])
    peta = {f"{k}@{p}": baku(k, p) for k in sorted(ada) for p in sorted(ada[k])}
    (B / "nama.json").write_text(json.dumps(peta, ensure_ascii=False, indent=0) + "\n", encoding="utf8")
    return peta


# ── 2. pekerjaan ────────────────────────────────────────────────────────────
def gabung_pintu(k, baris):
    """Pintu dua paket dianggap satu hanya bila penormal menyatakannya di putusan_pintu.json (nama pintunya sering berbeda)."""
    urut = [(f'{x["_p"]}:{x["id"]}:{p["nama"]}', x["_p"], p) for x in baris for p in x["pintu"]]
    kelompok = {}
    for g in putusan("pintu").get(k, []):
        for c in g: kelompok[c] = g[0]
    hasil = {}
    for kode, paket, p in urut:
        q = hasil.setdefault(kelompok.get(kode, kode), {"nama": None, "layar": [], "aksi": [], "inti": [], "paket": [], "nama_lain": []})
        q["nama"] = p["nama"] if q["nama"] is None or kelompok.get(kode) == kode else q["nama"]
        q["layar"] += daftar(p.get("layar")); q["aksi"] += daftar(p.get("aksi")); q["inti"] += daftar(p.get("inti")); q["paket"].append(paket); q["nama_lain"].append(p["nama"])
    keluar = []
    for q in hasil.values():
        q = {a: unik(b) if isinstance(b, list) else b for a, b in q.items()}
        q["layar"], q["inti"] = ", ".join(map(str, q["layar"])), " | ".join(map(str, q["inti"])); q["nama_lain"] = [n for n in q["nama_lain"] if n != q["nama"]]
        if "(tautan)" in q["nama"]: q["tautan"] = True   # hanya membuka layar yang memutus; bukan pintu tersendiri, tidak dihitung
        keluar.append({a: b for a, b in q.items() if b or a in ("nama", "aksi")})
    return keluar

def buat_pekerjaan(temuan=()):
    kena = defaultdict(set)   # temuan yang pekerjaannya ini, atau yang salah satu anggotanya berasal dari pekerjaan ini
    asal = {x["ref"]: baku(x["pekerjaan"], x["_p"]) for x in semua_temuan()}
    for t in temuan:
        for k in {t["pekerjaan"], *(asal[r] for r in t["asal"])}: kena[k].add(t["no"])
    kumpul, aksi = defaultdict(list), defaultdict(dict)
    for x in semua("pekerjaan"): kumpul[baku(x["id"], x["_p"])].append(x)
    for x in semua("aksi"):
        for k in daftar(x.get("pekerjaan")) + daftar(x.get("juga")):
            if k != "-": aksi[baku(k, x["_p"])][x["id"]] = x
    for k, a in aksi.items():   # pintu yang hanya disebut di daftar aksi (kolom "juga")
        p = [x for x in a.values() if x["kelas"] == "pintu"]
        if k not in kumpul and p:
            kumpul[k] = [{"id": k, "_p": p[0]["_p"], "nama": p[0]["ket"], "nilai": "satu_pintu", "dari_aksi": True,
                          "pintu": [{"nama": x["ket"][:90], "layar": ", ".join(daftar(x.get("layar"))), "aksi": [x["id"]]} for x in p]}]
    timpa, keluar = putusan("nilai"), []
    for k, rows in kumpul.items():
        rows = sorted(rows, key=lambda x: (-len(x["pintu"]), x["id"] != k, x["_p"])); utama = next((x for x in rows if x["id"] == k), rows[0])
        pintu = gabung_pintu(k, rows); n = sum(not p.get("tautan") for p in pintu); nilai = min((x["nilai"] for x in rows), key=NILAI.index)
        if n == 1: nilai = "satu_pintu"
        elif nilai == "satu_pintu": nilai = "wajar"
        b = {"id": k, "nama": NAMA.get("nama_tampil", {}).get(k) or utama["nama"], "bidang": bidang(k), "paket": sorted({x["_p"] for x in rows}), "pintu": pintu, "jumlah_pintu": n,
             "nilai": timpa.get(k, {}).get("nilai", nilai)}
        if len({x["nilai"] for x in rows}) > 1: b["nilai_paket"] = {f'{x["_p"]}:{x["id"]}': x["nilai"] for x in rows}
        if k in timpa: b["sebab_nilai"] = timpa[k]["sebab"]
        for f in ("pintu_usulan", "alasan"):
            v = [(x["_p"], x[f]) for x in rows if x.get(f)]
            b[f] = v[0][1] if v else ""
            if len({t for _, t in v}) > 1: b[f + "_lain"] = [f"{p}: {t}" for p, t in v[1:] if t != v[0][1]]
        b["beda"] = [{**d, "paket": x["_p"]} for x in rows for d in x.get("beda") or [] if isinstance(d, dict)] + [{"baris": "-", "isi": d, "paket": x["_p"]} for x in rows for d in x.get("beda") or [] if isinstance(d, str)]
        jg = {}
        for s in GAGAL:
            v = [(x["_p"], str((x.get("jalur_gagal") or {}).get(s) or "").strip()) for x in rows]
            v = [(p, t) for p, t in v if t and not t.lower().startswith("belum tahu")]; t = unik(t for _, t in v)
            if t: jg[s] = t[0] if len(t) == 1 else " · ".join(f"{next(p for p, u in v if u == s_)}: {s_}" for s_ in t)
            elif n > 1: jg[s] = "belum tahu"
        if jg: b["jalur_gagal"] = jg
        lain = sorted(set(aksi.get(k, {})) - {a for p in pintu for a in p["aksi"]})
        if kena.get(k): b["temuan"] = sorted(kena[k], key=lambda n_: int(n_[3:]))
        if lain: b["aksi_lain"] = [f'{i} ({aksi[k][i]["kelas"]}): {aksi[k][i]["ket"]}' for i in lain]
        for x in rows:   # keterangan tambahan paket (antrean persetujuan, pertanyaan pemilik, dan lain-lain)
            for f, v in x.items():
                if f not in {"id", "nama", "pintu", "nilai", "beda", "alasan", "pintu_usulan", "jalur_gagal", "modul_lain", "istilah_baru", "_p", "_g"} and v not in (None, "", []): b.setdefault(f, v)
        keluar.append(b)
    keluar.sort(key=lambda x: (BIDANG.index(x["bidang"]) if x["bidang"] in BIDANG else 99, x["id"])); return keluar


# ── 3. temuan ───────────────────────────────────────────────────────────────
def semua_temuan():
    d = [x for g in GEL for x in semua("temuan", g)]
    for x in d: x["ref"] = rujuk(x)
    return d + [{**x, "_p": "B", "_g": "B", "ref": "B:" + x["kunci"]} for x in putusan("temuan").get("tambahan", [])]

def buat_temuan():
    P = putusan("temuan"); T = {x["ref"]: x for x in semua_temuan()}; induk = {}
    for g in P.get("gabung", []):
        g = [r for r in g if r in T]
        for r in g: induk[r] = g[0]
    kel = defaultdict(list)
    for r in T: kel[induk.get(r, r)].append(r)
    f = B / "nomor.json"; no = json.loads(f.read_text(encoding="utf8")) if f.exists() else {}; baris = []
    uji = defaultdict(list)
    for g in GEL[1:]:
        for x in semua("", g):
            if g == "F" and not x.get("putusan"): continue   # mis. recall.jsonl: ukuran yang terlewat, bukan pembuktian
            for k in daftar(x.get("kunci")): uji[k].append(x)
    for r, a in kel.items():
        a = [r] + [q for q in a if q != r]; x = T[r]; kerja = P.get("pekerjaan", {}).get(r) or baku(x["pekerjaan"], x["_p"]); ang = [T[q] for q in a]
        b = {"no": None, "bidang": bidang(kerja), "pekerjaan": kerja, "jenis": x["jenis"], "berat": min((t["berat"] for t in ang), key=BERAT.index), "judul": x["judul"],
             "pintu": unik(p for t in ang for p in daftar(t.get("pintu"))), "seharusnya": x["seharusnya"], "terjadi": x["terjadi"], "akibat": x["akibat"], "bukti": unik(str(e) for t in ang for e in t["bukti"]),
             "yakin": min((t["yakin"] for t in ang), key=YAKIN.index), "uji": unik(str(t.get("uji") or "") for t in ang), "asal": a}
        if len(a) > 1: b["anggota"] = [{"asal": q, **{s: T[q][s] for s in ("jenis", "berat", "judul", "terjadi", "akibat")}} for q in a[1:]]
        b["dibuktikan"] = [{"gelombang": u["_g"], "paket": u["_p"], "hasil": u.get("hasil") or u.get("putusan"), "nyata": u.get("nyata") or u.get("terjadi") or u.get("alasan") or ""} for q in a for u in uji.get(T[q]["kunci"], [])]
        b["_ada"] = sorted(no[q] for q in a if q in no); baris.append(b)
    urut = lambda x: (BIDANG.index(x["bidang"]) if x["bidang"] in BIDANG else 99, BERAT.index(x["berat"]), x["pekerjaan"], x["asal"][0])
    pakai = set(no.values()); terakhir = max([int(n[3:]) for n in pakai] or [0]); baru = []
    for x in sorted(baris, key=urut):
        ada = x.pop("_ada")
        if ada: x["no"] = ada[0]
        else: terakhir += 1; x["no"] = f"PG-{terakhir:03d}"; baru.append(x["no"])
    dobel = [n for n, c in Counter(x["no"] for x in baris).items() if c > 1]   # kelompok lama yang dipecah: pecahannya mendapat nomor baru
    for n in dobel:
        for x in [x for x in baris if x["no"] == n][1:]: terakhir += 1; x["no"] = f"PG-{terakhir:03d}"; baru.append(x["no"])
    for x in baris:
        for q in x["asal"]: no[q] = x["no"]
    f.write_text(json.dumps(no, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf8")
    mirip = defaultdict(set)
    for g in P.get("mirip", []):
        n = {no[r] for r in g if r in no}
        for i in n: mirip[i] |= n - {i}
    for x in baris:
        if mirip.get(x["no"]): x["mirip"] = sorted(mirip[x["no"]], key=lambda n: int(n[3:]))
    baris.sort(key=lambda x: int(x["no"][3:])); return baris, no, baru


# ── 4. angka ────────────────────────────────────────────────────────────────
def buat_angka(no):
    D = {x["id"]: x for x in semua("angka")}; keluar, dipakai = [], set()
    for k in putusan("angka").get("kelompok", []):
        g = {"nama": k["nama"], "anggota": [i for i in k["anggota"] if i in D or not re.match(r"^(B\d{4}|L-P\d\d-\d+)$", i)], "rumus_berbeda": k.get("rumus_berbeda", []), "sumber_usulan": k.get("sumber_usulan", ""),
             "temuan": sorted({no[r] for r in k.get("temuan", []) if r in no}, key=lambda n: int(n[3:]))}
        g["rincian"] = {i: {"paket": D[i]["_p"], "nama": D[i]["nama"], "rumus": D[i].get("rumus", ""), "fungsi": D[i].get("fungsi", ""), "beda": D[i].get("beda", "")} for i in g["anggota"] if i in D}
        dipakai |= set(g["anggota"]); keluar.append(g)
    for i, x in D.items():
        if i not in dipakai and x.get("nama") not in ("-", "", None):
            keluar.append({"nama": x["nama"], "anggota": [i], "rumus_berbeda": [], "sumber_usulan": x.get("fungsi", ""), "temuan": [], "tunggal": True,
                           "rincian": {i: {"paket": x["_p"], "nama": x["nama"], "rumus": x.get("rumus", ""), "fungsi": x.get("fungsi", ""), "beda": x.get("beda", ""), "kembar_dengan": x.get("kembar_dengan") or []}}})
    return keluar


# ── 5. pola ─────────────────────────────────────────────────────────────────
def buat_pola(temuan, no):
    P = putusan("pola"); milik = {no[r]: k for r, k in P.get("temuan", {}).items() if r in no}; kel = defaultdict(list)
    for x in temuan: x["pola"] = milik.get(x["no"]) or P["bawaan"][x["jenis"]]; kel[x["pola"]].append(x)
    hit = Counter(x["berat"] for x in temuan)
    b = ["# Mengapa ini terus terjadi: dua belas sebab", "", "> Dibuat skrip (`python alat/gabung.py`) dari `putusan_pola.json`; jangan diubah dengan tangan.", "",
         f'{len(temuan)} temuan ({hit["berat"]} berat, {hit["sedang"]} sedang, {hit["ringan"]} ringan) dikelompokkan menurut sebabnya. Satu temuan hanya masuk satu sebab, yaitu yang paling dekat. '
         "Memperbaiki sebabnya menutup banyak temuan sekaligus dan mencegah yang baru.", "",
         "| Sebab | Temuan | Berat |", "|---|---|---|"]
    urut = sorted(P["pola"], key=lambda p: (-sum(x["berat"] == "berat" for x in kel[p["kode"]]), -len(kel[p["kode"]])))
    b += [f'| {i}. {p["judul"]} | {len(kel[p["kode"]])} | {sum(x["berat"] == "berat" for x in kel[p["kode"]])} |' for i, p in enumerate(urut, 1)]
    for i, p in enumerate(urut, 1):
        d = kel[p["kode"]]; b += ["", f'## {i}. {p["judul"]}', "", p["sebab"], "", "**Contoh terkuat**", ""]
        b += [f'* {c} ({no[r]})' for r, c in p["contoh"] if r in no]
        b += ["", f'**Perbaikan di sumbernya:** {p["perbaikan"]}', ""]
        for s in BERAT:
            v = [x["no"][3:] for x in d if x["berat"] == s]
            if v: b += [f"**{s.capitalize()} ({len(v)}):** PG-" + ", ".join(v), ""]
        b.pop()
    (B / "pola.md").write_text("\n".join(b) + "\n", encoding="utf8")


# ── pemeriksa ───────────────────────────────────────────────────────────────
def periksa():
    g = []; T = semua_temuan(); hasil = baca(B / "temuan.jsonl"); asal = [r for x in hasil for r in x["asal"]]; c = Counter(asal)
    g += [f"temuan tidak masuk: {x['ref']}" for x in T if x["ref"] not in c] + [f"temuan dobel: {r}" for r, n in c.items() if n > 1] + [f"asal tidak dikenal: {r}" for r in c if r not in {x["ref"] for x in T}]
    g += [f"nomor dobel: {n}" for n, k in Counter(x["no"] for x in hasil).items() if k > 1] + [f'{x["no"]}: {f} kosong' for x in hasil for f in "pekerjaan jenis berat judul seharusnya terjadi akibat bukti yakin bidang".split() if not x.get(f)]
    peta = json.loads((B / "nama.json").read_text(encoding="utf8")); kerja = baca(B / "pekerjaan.jsonl"); id_ = [x["id"] for x in kerja]
    g += [f'nama belum terpeta: {x["id"]}@{x["_p"]}' for x in semua("pekerjaan") if f'{x["id"]}@{x["_p"]}' not in peta] + [f"pekerjaan dobel: {k}" for k, n in Counter(id_).items() if n > 1]
    g += [f"bidang tidak dikenal: {x['id']}" for x in kerja if x["bidang"] not in BIDANG] + [f'{x["no"]}: pekerjaan {x["pekerjaan"]} tidak ada di pekerjaan.jsonl' for x in hasil if x["pekerjaan"] not in id_]
    g += [f"aturan nama tidak terpakai: {k}" for k in NAMA.get("aturan", {}) if not k.endswith("@*") and k not in peta]
    ap = {f'{x["_p"]}:{x["id"]}:{p["nama"]}' for x in semua("pekerjaan") for p in x["pintu"]}; g += [f"putusan pintu tidak dikenal: {c}" for d in putusan("pintu").values() for s in d for c in s if c not in ap]
    r = {x["ref"] for x in T}; P = putusan("temuan"); g += [f"putusan temuan tidak dikenal: {q}" for d in P.get("gabung", []) + P.get("mirip", []) for q in d if q not in r]
    ag = baca(B / "angka.jsonl"); ada = {i for x in ag for i in x["anggota"]}; g += [f'angka tidak masuk: {x["id"]}' for x in semua("angka") if x.get("nama") not in ("-", "", None) and x["id"] not in ada]
    g += [f'angka "{x["nama"]}": rumus berbeda tanpa temuan' for x in ag if x["rumus_berbeda"] and not x["temuan"]]
    jp = sum(len(x["pintu"]) for x in semua("pekerjaan")); jg = sum(len(x["pintu"]) for x in kerja); jt = sum(bool(p.get("tautan")) for x in kerja for p in x["pintu"])
    print(f"temuan paket {len(T)} = asal {len(asal)}; temuan gabungan {len(hasil)} {dict(Counter(x['berat'] for x in hasil))}; nama@paket {len(peta)}; pekerjaan {len(kerja)}, pintu ganda {sum(x['jumlah_pintu'] > 1 for x in kerja)}; pintu paket {jp} -> {jg} (termasuk {jt} tautan); kelompok angka {sum(not x.get('tunggal') for x in ag)} + tunggal {sum(bool(x.get('tunggal')) for x in ag)}")
    print("COCOK" if not g else f"{len(g)} KEKURANGAN\n" + "\n".join(g[:60])); return not g

def usul():
    nilai = putusan("temuan"); sudah = {r for g in nilai.get("gabung", []) for r in g} | set(nilai.get("dinilai", [])); no = json.loads((B / "nomor.json").read_text(encoding="utf8")); T = semua_temuan()
    ev = lambda x: {(m[1], int(m[2])) for e in x["bukti"] for m in [re.match(r"([\w./@{}\[\]-]+\.\w+):(\d+)", str(e))] if m}
    kata = lambda x: set(re.findall(r"[a-z]{4,}", (x["judul"] + " " + str(x["terjadi"])).lower())); df = Counter(w for x in T for w in kata(x)); bobot = lambda s: sum(1 / df[w] for w in s)
    for x in T:
        if x["ref"] in sudah or x["_g"] == "B": continue
        s = sorted(((sum(any(f == f2 and abs(l - m) <= 6 for f2, m in ev(y)) for f, l in ev(x)) * .3 + bobot(kata(x) & kata(y)) / (bobot(kata(x)) or 1), y["ref"], y["judul"]) for y in T if y["ref"] != x["ref"]), reverse=True)[:3]
        print(f'{no.get(x["ref"], "?")} {x["ref"]} [{x["berat"]}] {x["judul"]}\n' + "\n".join(f"     {n:.2f} {no.get(r, '?')} {r} {j}" for n, r, j in s))

if __name__ == "__main__":
    apa = sys.argv[1] if len(sys.argv) > 1 else ""
    if apa == "periksa": sys.exit(not periksa())
    if apa == "usul": usul(); sys.exit()
    buat_nama(); t, no, baru = buat_temuan(); buat_pola(t, no); tulis("temuan.jsonl", t); tulis("pekerjaan.jsonl", buat_pekerjaan(t)); tulis("angka.jsonl", buat_angka(no))
    print("nomor baru:", len(baru), " ".join(baru[:20])); sys.exit(not periksa())
