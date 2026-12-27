#!/usr/bin/env python3
"""Usulan pintu resmi dan urutan perbaikan, dari penilaian di hasil/B/putusan_*.json. Boleh dijalankan ulang kapan saja.

Pakai: python pintu_resmi.py          tulis PINTU_RESMI.md, PAKET_PERBAIKAN.md, hasil/B/pintu_resmi.jsonl, hasil/B/paket_perbaikan.jsonl, lalu periksa
       python pintu_resmi.py periksa  hanya memeriksa, tidak menulis
Keluar 1 bila ada pekerjaan berpintu ganda tanpa usul, temuan berat tanpa paket, atau putusan yang menunjuk hal yang tidak ada.

Penilaian manusia (tidak pernah ditulis skrip ini):
  putusan_pintu_resmi.json
    kerja   {id pekerjaan: {bagian: "A01".."A30" | "B", resmi, aturan, tutup: [awal nama pintu], pintas: [awal nama pintu], beri_tombol: [awal nama pintu], syarat}}
            Yang tidak tercantum dan nilainya "wajar" memakai pintu_usulan dari pekerjaan.jsonl.
    kerja_menyusul  sama dengan kerja, untuk pekerjaan yang baru ada sesudah keluaran yang ditunda masuk; dilewati selama pekerjaannya belum ada
    nasib   pola nama pintu untuk nasib bawaan: tutup, otomatis, pintas (dicoba berurutan sesudah `tutup` dan `pintas` milik pekerjaannya)
    a       baris Bagian A; {n:id} diganti jumlah pintu pekerjaan itu; gabung = nomor K, N, S di hasil/L/L9_kembar.md
    a_rinci, sudah, satukan, c, lama   isi tabel lainnya; c diurutkan skrip menurut temuan berat yang ditahannya
  putusan_paket.json
    paket   urutan = urutan pengerjaan; temuan = nomor PG; butuh = kunci paket yang harus lebih dulu; tunggu = nomor A, kunci c, atau PENCEGAHAN;
            masalah_lama = awal nomor masalah lama di luar audit
    menyusul  {kode temuan: kunci paket} untuk temuan yang belum bernomor saat putusan ditulis; dipakai begitu nomornya ada
    bawaan  {bidang: kunci paket} untuk temuan sedang dan ringan yang tidak disebut di paket mana pun
Nomor C dan PP disimpan di nomor_keputusan.json dan tidak berubah saat dijalankan ulang.
Jawaban pemilik dibaca dari jawaban_pemilik.json {nomor: {jawab, isi, soal, catatan}}. Teks pertanyaan yang nomornya sudah ada di sana tidak boleh diubah lagi;
yang ingin ditambahkan menjadi pertanyaan baru. Kolom "Menunggu" di PAKET_PERBAIKAN.md hanya memuat nomor yang belum ada jawabannya.
Sesudah temuan susulan masuk: jalankan gabung.py, lalu skrip ini; yang dilaporkan kurang ditambahkan ke putusan_*.json."""
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

A = Path(__file__).resolve().parents[1]; B = A / "hasil/B"
BIDANG = {"penjualan": "Penjualan", "pelanggan": "Pelanggan", "barang_harga": "Barang dan harga", "pesanan_khusus_rnd": "Pesanan khusus dan R&D", "desain_pemasaran": "Desain dan pemasaran",
          "pembelian": "Pembelian", "penerimaan": "Penerimaan barang", "stok": "Stok", "pengiriman": "Pengiriman", "mutu_makloon": "Mutu, makloon, produksi", "retur": "Retur pelanggan",
          "piutang": "Piutang dan faktur", "hutang": "Hutang dan aset", "kas_bank": "Kas dan bank", "akuntansi_antar_pt": "Pembukuan, pajak, antar-PT", "sdm": "SDM",
          "perangkat": "RFID, alat pindai, printer", "pengaturan_akses": "Pengaturan, akun, dokumen", "meja_laporan": "Meja kerja dan laporan"}
TAHAP = {0: ("Penjaga supaya tidak bertambah", "Dikerjakan paling dulu. Tanpa ini, setiap perbaikan bisa melahirkan pintu baru."),
         1: ("Stok dan uang yang salah walau dipakai biasa", "Salahnya terjadi tanpa kejadian khusus, atau cukup karena memilih tombol yang lain."),
         2: ("Kejadian lapangan yang paling sering", "Barang kurang, toko berubah pikiran, truk gagal, transfer salah, orang pindah."),
         3: ("Menutup pintu ganda per modul", "Dikerjakan sesudah pintu resminya benar. Di sini tombol lamanya dicabut, dan temuan sedang serta ringan modulnya dibereskan."),
         4: ("Sisanya", "Angka, kabar, nama, dan masalah lama yang bukan soal pintu ganda.")}
NASIB = {"ditutup": "ditutup", "jalan_pintas": "jalan pintas ke pintu resmi", "tetap": "tetap, aturannya sama"}
NOMOR = {}
JAWAB = json.loads((B / "jawaban_pemilik.json").read_text(encoding="utf8")) if (B / "jawaban_pemilik.json").exists() else {}
LUAR = {"terbantah", "disengaja"}   # sama dengan gabung.py: ada di daftar, tidak dihitung
TANPA_BEDA = "Aturannya sudah satu; semua pintunya boleh tetap"


def baca(f):
    return [json.loads(x) for x in Path(f).read_text(encoding="utf8").splitlines() if x.strip()]

def putusan(n):
    return json.loads((B / f"putusan_{n}.json").read_text(encoding="utf8"))

def no(xs):
    """PG-001, 006, 008: awalannya sekali saja."""
    xs = sorted(set(xs), key=lambda n: int(n[3:]))
    return "PG-" + ", ".join(x[3:] for x in xs) if xs else "-"

def sel(x):
    return str(x).replace("|", "/").replace("\n", " ")

def awam(x):
    """Nama pintu dari pemeriksa kode memakai kata teknis; di dokumen untuk pemilik ditulis sehari-hari."""
    for a, b in ((r"\bcara lama put /\S+", "Setelan cara lama"), (r"\b(rute|alamat) (lama|kembar)\b", r"Jalan \2"), (r"\((alamat lama, )?(rute |hanya )?(tanpa layar|tanpa tombol|di server|server saja)[^)]*\)", "(tanpa tombol)"),
                 (r"\((server saja|di server)[^)]*\)", "(tanpa tombol)"), (r"\(rute server tanpa layar\)", "(tanpa tombol)"), (r"\blewat rute\b", "lewat jalan"), (r"\brute (server|tugas|baris|pola)\b", r"jalan \1"), (r"\s*/\S+$", "")):
        x = re.sub(a, b, x, flags=re.I)
    return x[:1].upper() + x[1:]

def jawaban(n, saran=""):
    """Jawaban pemilik untuk satu nomor, siap ditulis; kosong bila belum dijawab. Isinya diulang hanya bila tidak sama dengan sarannya."""
    j = JAWAB.get(n)
    if not j: return ""
    pokok = {"setuju": "Setuju", "ikut saran": "Ikut saran", "catatan": "Dengan catatan"}.get(j["jawab"], j["jawab"]); isi = j.get("isi") or ""
    b = pokok + "." if j["jawab"] in ("setuju", "ikut saran") or isi in ("", j["jawab"], saran) else f"{pokok}. {isi}"
    return b + (f' Catatan Anda: "{j["catatan"].strip()}"' if j.get("catatan") else "")

def berbeda(n):
    """Jawaban yang bukan sekadar setuju atau ikut saran: isinya ikut ditulis di paketnya."""
    j = JAWAB.get(n, {}); return (j.get("isi") or j["jawab"]) if j and j["jawab"] not in ("setuju", "ikut saran") else ""

def kata(x):
    return [w for w in re.findall(r"[a-z0-9]+", x.lower()) if w not in ("di", "ke", "dan", "atau", "dari", "yang", "untuk", "lewat", "satu", "per", "dengan")]


# ── 1. pintu resmi ───────────────────────────────────────────────────────────
def susun_pintu(kerja, temuan, P):
    milik = defaultdict(list); galat = []
    for t in temuan:
        if t["bukti_uji"] not in LUAR: milik[t["pekerjaan"]].append(t)
    pola = {k: re.compile(v, re.I) for k, v in P["nasib"].items()}; keluar = []
    ganda = {k["id"]: k for k in kerja if k["jumlah_pintu"] > 1}
    P["kerja"].update({i: v for i, v in P.get("kerja_menyusul", {}).items() if i in ganda and i not in P["kerja"]})
    galat += [f"putusan untuk pekerjaan yang tidak dikenal atau pintunya tinggal satu: {i}" for i in P["kerja"] if i not in ganda]
    for i, k in ganda.items():
        u = P["kerja"].get(i, {}); resmi = u.get("resmi") or ("" if k["nilai"] != "wajar" else (k["pintu_usulan"] or "").strip())
        if not resmi:
            galat.append(f"pekerjaan berpintu ganda tanpa usul: {i} ({k['nama']}, {k['jumlah_pintu']} pintu, {k['nilai']})"); resmi = "BELUM ADA USUL"
        tutup, pintas, tombol = u.get("tutup", []), u.get("pintas", []), u.get("beri_tombol", [])
        for c in tutup + pintas + tombol:
            if not any(p["nama"].startswith(c) for p in k["pintu"]): galat.append(f"{i}: tidak ada pintu yang namanya berawal '{c}'")
        w = set(kata(resmi)); skor = {p["nama"]: len(w & set(kata(p["nama"]))) / max(1, min(4, len(kata(p["nama"])))) for p in k["pintu"] if not any(p["nama"].startswith(c) for c in tutup + pintas) and not pola["tutup"].search(p["nama"])}
        atas = max(skor.values(), default=0); pilih = {n for n, s in skor.items() if s >= max(0.5, atas if atas < 1 else 1)}; lain = []
        for p in k["pintu"]:
            n, l = p["nama"], str(p.get("layar") or "")
            if n in pilih: continue
            if any(n.startswith(c) for c in tutup): s = "ditutup"
            elif any(n.startswith(c) for c in pintas): s = "jalan_pintas"
            elif pola["otomatis"].search(n) or pola["otomatis"].search(l): s = "tetap"
            elif pola["tutup"].search(n): s = "ditutup"
            elif pola["pintas"].search(n): s = "jalan_pintas"
            else: s = "tetap"
            if any(n.startswith(c) for c in tombol): lain.append({"nama": n, "nasib": "tetap", "catatan": "diberi tombol di layar"})
            else: lain.append({"nama": n, "nasib": s})
        keluar.append({"id": i, "nama": k["nama"], "bidang": k["bidang"], "nilai": k["nilai"], "jumlah_pintu": k["jumlah_pintu"], "bagian": (u.get("bagian") or "B")[0], "baris": u.get("bagian") or "B",
                       "pintu_resmi": resmi, "aturan": u.get("aturan") or TANPA_BEDA, "pintu_lain": lain, "syarat_pindah": u.get("syarat") or "",
                       "temuan": sorted((t["no"] for t in milik[i]), key=lambda n: int(n[3:])), "berat": sum(t["berat"] == "berat" for t in milik[i])})
    return keluar, galat


def periksa_l9(P):
    """Setiap nomor K, N, dan S di L9 disebut tepat sekali: di Bagian A, di yang sudah diputuskan, atau di penyatuan aturan."""
    pakai = Counter(x for a in P["a"] for x in a["gabung"]) + Counter(x["kode"] for x in P["sudah"]) + Counter(list(P["satukan"]))
    ada = set(re.findall(r"^\| ([KNS]\d\d) \|", (A / "hasil/L/L9_kembar.md").read_text(encoding="utf8"), re.M))
    return [f"L9 {x} belum masuk keputusan mana pun" for x in sorted(ada - set(pakai))] + [f"L9 {x} disebut {n} kali" for x, n in pakai.items() if n > 1] + [f"L9 {x} tidak dikenal" for x in pakai if x not in ada]


def nomori(jenis, kunci, awalan):
    """Nomor yang sudah pernah tampil tidak berubah, supaya jawaban pemilik ("C03 setuju") tetap menunjuk hal yang sama. Yang baru mendapat nomor berikutnya."""
    f = B / "nomor_keputusan.json"
    if not NOMOR and f.exists(): NOMOR.update(json.loads(f.read_text(encoding="utf8")))   # sekali saja: membacanya lagi untuk PP akan menghapus nomor C yang baru
    m = NOMOR.setdefault(jenis, {})
    for k in kunci: m.setdefault(k, max([0, *m.values()]) + 1)
    return {k: f"{awalan}{m[k]:02d}" for k in kunci}


def nomori_c(P, T):
    c = [{**x, "berat": sum(T[t]["berat"] == "berat" for t in x["temuan"] if t in T)} for x in P["c"]]
    c.sort(key=lambda x: (-x["berat"], -len(x["temuan"]))); m = nomori("C", [x["kunci"] for x in c], "C")
    return sorted(({**x, "no": m[x["kunci"]]} for x in c), key=lambda x: x["no"])


PENJAGA = ("P1", "P2", "P3", "P4")

def rentang(xs):
    """A01, C30 sampai C43"""
    xs, b = sorted(xs), []
    for x in xs:
        if b and b[-1][-1][0] == x[0] and int(b[-1][-1][1:]) + 1 == int(x[1:]): b[-1].append(x)
        else: b.append([x])
    return ", ".join(k[0] if len(k) == 1 else f"{k[0]} dan {k[1]}" if len(k) == 2 else f"{k[0]} sampai {k[-1]}" for k in b)

def tulis_pintu(pintu, P, T, C):
    tunggu_a, tunggu_c = [a["no"] for a in P["a"] if a["no"] not in JAWAB], [x["no"] for x in C if x["no"] not in JAWAB]
    tinggal_c = f"Tinggal {len(tunggu_c)}: {rentang(tunggu_c)}" if tunggu_c else "Sudah Anda jawab semua"
    penjaga = " Keempatnya sudah Anda jawab: " + ", ".join(p + " " + jawaban(p)[:-1].lower() for p in PENJAGA) + "." if all(p in JAWAB for p in PENJAGA) else ""
    n = {x["id"]: x["jumlah_pintu"] for x in pintu}; isi = lambda s: re.sub(r"\{n:([\w.]+)\}", lambda m: str(n[m[1]]), s)
    per = defaultdict(list)
    for x in pintu: per[x["baris"]].append(x)
    H = Counter(p["nasib"] for x in pintu for p in x["pintu_lain"]); jb = sum(x["bagian"] == "B" for x in pintu)
    b = ["# Pintu resmi tiap pekerjaan", "", "> Dibuat skrip (`python alat/pintu_resmi.py`) dari `hasil/B/putusan_pintu_resmi.json`; jangan diubah dengan tangan.", "",
         f"Ada **{len(pintu)} pekerjaan** yang bisa dilakukan dari lebih dari satu tempat. Usulnya untuk semua sudah ditulis. " + (f"{len(JAWAB)} pertanyaan sudah Anda jawab (`KEPUTUSAN_PEMILIK.md`), dan jawabannya ditulis di nomornya masing-masing. " if JAWAB else "")
         + (f"Yang masih perlu Anda jawab: {rentang(tunggu_a + tunggu_c)}." if tunggu_a + tunggu_c else "Tidak ada lagi yang perlu Anda jawab."), "",
         "| Bagian | Isi | Yang diminta dari Anda |", "|---|---|---|",
         f"| **A** | {len(P['a'])} hal yang mengubah cara kerja orang ({len(pintu) - jb} pekerjaan) | {'Jawab per nomor: setuju, tidak, atau ubah' if tunggu_a else 'Sudah Anda jawab semua'} |",
         f"| **B** | {jb} pekerjaan yang layarnya boleh tetap, aturannya disatukan | Tidak perlu dijawab |",
         f"| **C** | {len(C)} pertanyaan usaha lain | {tinggal_c} |", "",
         "**Arti nasib pintu lain.** *Ditutup*: tombolnya hilang, alamat lamanya mengantar ke yang baru. *Jalan pintas*: tombolnya tetap, tetapi membuka jendela yang sama. *Tetap*: layarnya sendiri, aturannya satu.",
         f"Dari pintu yang bukan pintu resmi: {H['ditutup']} ditutup, {H['jalan_pintas']} menjadi jalan pintas, {H['tetap']} tetap. Data lama tidak dihapus.", "",
         *(["Contoh jawaban: *\"" + (tunggu_c + tunggu_a)[0] + " ikut saran.\"*", ""] if tunggu_a + tunggu_c else []),
         "Empat pertanyaan tentang penjaganya ada di `PENCEGAHAN.md` dan tidak diulang di sini." + penjaga, "",
         f"## Bagian A. {'Yang perlu Anda putuskan' if tunggu_a else 'Cara kerja yang sudah Anda putuskan'} ({len(P['a'])})", "",
         "Huruf dan angka dalam kurung (K, S, N) adalah nomor di daftar fitur kembar. Menyetujui sebuah baris berarti menyetujui nomor itu juga.", "",
         *(["Bila ingin bertahap, mulai dari A01, A07, A08, dan A10 (dipakai tiap hari), lalu A25, A26, dan A27 (uang).", ""] if tunggu_a else [])]
    for tim in dict.fromkeys(a["tim"] for a in P["a"]):
        b += [f"### {tim}", ""]
        for a in (x for x in P["a"] if x["tim"] == tim):
            t = {y for x in per[a["no"]] for y in x["temuan"]}; br = sum(T[y]["berat"] == "berat" for y in t)
            b += [f"**{a['no']}. {a['judul']}**" + (f" ({', '.join(a['gabung'])})" if a["gabung"] else ""), "", "| | |", "|---|---|", f"| Sekarang | {sel(isi(a['sekarang']))} |", f"| Usul pintu resmi | {sel(isi(a['usul']))} |",
                  f"| Cara lainnya | {sel(a['lainnya'])} |", f"| Dipindahkan dulu | {sel(a['pindahkan'])} |", f"| Yang terdampak | {sel(a['terdampak'])} |"]
            b += [f"| Catatan | {sel(a['catatan'])} |"] if a["catatan"] else []
            b += [f"| **Jawaban Anda** | {sel(jawaban(a['no']))} |"] if a["no"] in JAWAB else []
            b += [f"| Temuan | {len(t)}, {br} berat |"] if t else []
            b.append("")
            if a["no"] == P["a_rinci"]["untuk"]:
                b += ["| No | Ditutup | Pindah ke | Pindahkan dulu |", "|---|---|---|---|"] + ["| " + " | ".join(map(sel, r)) + " |" for r in P["a_rinci"]["baris"]] + [""]
    b += ["## Bagian B. Tidak perlu diputuskan", "", "### Sudah pernah Anda putuskan, tinggal dijalankan", "", "| No | Yang dijalankan | Keputusan Anda | Syaratnya | Temuan |", "|---|---|---|---|---|"]
    b += [f"| {x['kode']} | {sel(x['hal'])} | {sel(x['keputusan'])} | {sel(x['syarat'])} | {no(x['temuan'])} |" for x in P["sudah"]]
    b += ["", "### Temuan yang bertentangan dengan keputusan Anda", "", "Tidak ada pertanyaan di sini. Aturannya sudah Anda tetapkan, tetapi ada pintu yang melewatinya. Perbaikannya mengikuti keputusan itu.", "",
          "| Keputusan | Isinya | Yang terjadi | Temuan |", "|---|---|---|---|"] + [f"| {sel(x[0])} | {sel(x[1])} | {sel(x[3])} | {no('PG-%03d' % int(y) for y in x[2].split())} |" for x in P["lama"]]
    b += ["", "### Layarnya tetap, aturannya disatukan", "", "Hanya yang aturannya sekarang berbeda. Kolom Ditutup menyebut pintu yang hilang; selain itu semua tetap atau menjadi jalan pintas. Rincian tiap pintu ada di `hasil/B/pintu_resmi.jsonl`.", ""]
    for k, nama in BIDANG.items():
        x = [y for y in pintu if y["bidang"] == k and y["bagian"] == "B"]; beda = [y for y in x if y["nilai"] not in ("wajar", "disengaja") or y["temuan"] and y["aturan"] != TANPA_BEDA]; sama = [y for y in x if y not in beda]
        if not x: continue
        b += [f"#### {nama} ({len(x)})", ""]
        if beda:
            b += ["| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |", "|---|---|---|---|---|"]
            b += [f"| {sel(y['nama'])} | {y['jumlah_pintu']} | {sel(y['pintu_resmi'])} | {sel(y['aturan'])} | {sel('; '.join(dict.fromkeys(awam(p['nama']) for p in y['pintu_lain'] if p['nasib'] == 'ditutup'))) or '-'} |" for y in beda] + [""]
        if sama: b += [f"Aturannya sudah sama atau bedanya memang disengaja ({len(sama)}): " + "; ".join(y["nama"][0].lower() + y["nama"][1:] if not y["nama"][:2].isupper() else y["nama"] for y in sama) + ".", ""]
    b += [f"## Bagian C. Pertanyaan usaha lain ({len(C)})", ""]
    for judul, ket, isi_c in (("Yang masih perlu Anda jawab", "Boleh dijawab per nomor, tidak harus sekaligus. Perbaikan yang menunggunya boleh mulai dengan saran sebagai isian awal yang bisa Anda ubah, kecuali yang menyangkut data nyata.", [x for x in C if x["no"] not in JAWAB]),
                             ("Yang sudah Anda jawab", "Teks pertanyaannya tidak diubah lagi. Perbaikannya mengikuti jawaban, bukan sarannya.", [x for x in C if x["no"] in JAWAB])):
        if not isi_c: continue
        b += [f"### {judul} ({len(isi_c)})", "", ket, ""]
        for x in isi_c:
            b += [f"**{x['no']}. {x['tanya']}**", ""] + ([f"* **Jawaban Anda:** {jawaban(x['no'], x['saran'])}"] if x["no"] in JAWAB else [])
            b += [f"* Pilihan: {'; '.join(x['pilihan'])}.", f"* Saran: {x['saran']}", f"* Kalau dibiarkan seperti sekarang: {x['akibat']}"]
            b += [f"* Keputusan lama yang berhubungan: {x['keputusan_lama']}."] if x["keputusan_lama"] else []
            b += [f"* Menahan {len(x['temuan'])} temuan, {x['berat']} berat: {no(x['temuan'])}", ""] if x["temuan"] else [""]
    b += ["Pertanyaan lama di luar audit ini yang masih menunggu Anda (PPN ongkir, data pribadi, cadangan di luar server, titik pesan bawaan, dan lain-lain) tetap di `docs/gelombang-besar/KEPUTUSAN.md`, `docs/gelombang-besar/LOG.md`, dan `docs/rfid/KEPUTUSAN_GATE_RFID.md`.", ""]
    return "\n".join(b)


# ── 2. paket perbaikan ───────────────────────────────────────────────────────
def susun_paket(temuan, lama, P, R, C, pintu):
    T = {t["no"]: t for t in temuan if t["bukti_uji"] not in LUAR}; galat, isi = [], [dict(x) for x in P["paket"]]; ke = {}
    kunci = {x["kunci"]: x for x in isi}; ka = {a["no"] for a in R["a"]}; kc = {x["kunci"]: x["no"] for x in C}
    m = nomori("PP", [x["kunci"] for x in isi], "PP-")
    for x in isi: x["no"] = m[x["kunci"]]
    nomor = json.loads((B / "nomor.json").read_text(encoding="utf8"))
    for r, k in P.get("menyusul", {}).items():
        if nomor.get(r) in T and k in kunci and not any(nomor[r] in x["temuan"] for x in isi): kunci[k]["temuan"] = kunci[k]["temuan"] + [nomor[r]]
    for x in isi:
        for t in x["temuan"]:
            if t not in T: galat.append(f"{x['kunci']}: {t} tidak ada di daftar temuan, atau tidak dihitung (terbantah, disengaja)"); continue
            if t in ke: galat.append(f"{t} masuk dua paket: {ke[t]} dan {x['kunci']}")
            ke[t] = x["kunci"]
    for n, t in T.items():
        if n in ke: continue
        if t["berat"] == "berat": galat.append(f"temuan berat tanpa paket: {n} ({t['pekerjaan']}) {t['judul']}")
        k = P["bawaan"].get(t["bidang"])
        if k not in kunci: galat.append(f"{n}: bidang {t['bidang']} belum punya paket bawaan"); continue
        ke[n] = k
    sisa = {m["sumber"]: m for m in lama if m["putusan"] == "di_luar_audit"}; milik = {}
    for x in isi:
        for m in sisa:
            if any(m == a or a.endswith("-") and m.startswith(a) for a in x["masalah_lama"]):
                if m in milik: galat.append(f"masalah lama {m} masuk dua paket")
                milik[m] = x["kunci"]
    galat += [f"masalah lama di luar audit tanpa paket: {m} ({v['berat_lama'] or 'tanpa berat'}) {v['masalah']}" for m, v in sisa.items() if m not in milik]
    urut = {x["kunci"]: i for i, x in enumerate(isi)}; keluar = []
    galat += [f"tahap mundur di {b['kunci']}" for a, b in zip(isi, isi[1:]) if b["tahap"] < a["tahap"]]
    for x in isi:
        for b in x["butuh"]:
            if b not in kunci: galat.append(f"{x['kunci']}: butuh paket {b} yang tidak ada")
            elif urut[b] >= urut[x["kunci"]]: galat.append(f"{x['kunci']}: butuh {b}, tetapi {b} dikerjakan sesudahnya")
        galat += [f"{x['kunci']}: menunggu {w} yang tidak ada" for w in x["tunggu"] if w not in ka and w not in kc and w != "PENCEGAHAN"]
        nomornya = [n for w in x["tunggu"] for n in (PENJAGA if w == "PENCEGAHAN" else [kc.get(w, w)])]
        ts = sorted((t for t, k in ke.items() if k == x["kunci"]), key=lambda n: int(n[3:])); h = Counter(T[t]["berat"] for t in ts); ml = [m for m, k in milik.items() if k == x["kunci"]]
        keluar.append({"no": x["no"], "kunci": x["kunci"], "tahap": x["tahap"], "nama": x["nama"], "sumber": x["sumber"], "sumber_kode": x["sumber_kode"], "dirasakan": x["dirasakan"], "temuan": ts,
                       "berat": [t for t in ts if T[t]["berat"] == "berat"], "jumlah": {k: h[k] for k in ("berat", "sedang", "ringan")}, "bidang": sorted({T[t]["bidang"] for t in ts}), "modul_terdampak": x["dampak"],
                       "butuh": [kunci[b]["no"] for b in x["butuh"] if b in kunci], "menunggu_keputusan": sorted(w for w in nomornya if w not in JAWAB), "keputusan_dipakai": sorted(w for w in nomornya if w in JAWAB), "pemeriksa": x["pemeriksa"], "pemeriksa_kode": x["pemeriksa_kode"], "besar": x["besar"],
                       "masalah_lama": ml, "masalah_lama_berat": [m for m in ml if sisa[m]["berat_lama"] == "berat"]})
    tunggu = {w for x in isi for w in x["tunggu"]}
    galat += [f"{a} tidak ditunggu paket mana pun" for a in sorted(ka - tunggu)] + [f"pertanyaan {k} tidak ditunggu paket mana pun" for k in kc if k not in tunggu]
    nyata = {k["baris"] for k in pintu if k["bagian"] == "A"}; galat += [f"{a['no']} tidak punya pekerjaan" for a in R["a"] if a["no"] not in nyata and not a.get("tanpa_pekerjaan")] + [f"bagian {b} tidak ada barisnya" for b in nyata - ka]
    return keluar, galat


def tulis_paket(paket, T, lama):
    JB = sum(t["berat"] == "berat" for t in T.values()); L = {m["sumber"]: m for m in lama}; inti = [p for p in paket if p["berat"]]; lanjut = [p for p in paket if p["tahap"] >= 3]
    tiap = sorted({t for p in paket if p["tahap"] == 2 for t in p["berat"] if T[t]["kelompok"] == "normal"}, key=lambda n: int(n[3:]))
    b = ["# Urutan perbaikan", "", "> Dibuat skrip (`python alat/pintu_resmi.py`) dari `hasil/B/putusan_paket.json`; jangan diubah dengan tangan.", "",
         f"Audit menemukan {len(T)} masalah, {JB} di antaranya berat. Semua yang berat tertutup oleh **{len(inti)} paket** di Tahap 0 sampai 2. Satu paket di sana adalah satu **sumber**: satu aturan yang bila dibetulkan menutup banyak masalah sekaligus.", "",
         f"Tahap 3 dan 4 ({len(lanjut)} paket) mengumpulkan sisanya menurut modul. Isinya masih banyak perbaikan kecil yang berdiri sendiri, jadi jangan dibaca sebagai {len(lanjut)} perbaikan.", "",
         "| Tahap | Isi | Paket | Berat | Sedang | Ringan |", "|---|---|---|---|---|---|"]
    for k, (n, _) in TAHAP.items():
        x = [p for p in paket if p["tahap"] == k]; b.append(f"| {k} | {n} | {len(x)} | " + " | ".join(str(sum(p["jumlah"][j] for p in x)) for j in ("berat", "sedang", "ringan")) + " |")
    kecil = [p for p in paket if p["besar"] == "kecil" and p["berat"]]
    b += ["", "**Cara membaca**", "", "* **Menunggu** hanya memuat nomor di `PINTU_RESMI.md` yang belum Anda jawab. Paketnya tetap boleh mulai, dengan saran sebagai isian awal yang bisa diubah.",
          "* **Keputusan Anda yang dipakai** memuat nomor yang sudah dijawab. Isinya ditulis bila jawabannya berbeda dari saran.",
          "* **Sesudah** menyebut paket yang harus selesai lebih dulu.", "* **Semua** menghitung temuan audit ini dan masalah lama yang dikerjakan di paket yang sama.", "* **Besar** adalah besar pekerjaannya: kecil, sedang, besar. Bukan perkiraan waktu.",
          f"* {len(tiap)} temuan berat di Tahap 2 juga terasa di hari biasa ({no(tiap)}). Letaknya di sana karena sumbernya sama dengan kejadian lapangan, dan kebanyakan berupa tombol buntu, bukan angka yang salah.",
          "* Setiap paket dipasang bersama pemeriksa otomatisnya. Tanpa itu paketnya belum dianggap selesai.",
          f"* Pekerjaan kecil yang menutup temuan berat dan boleh diselipkan lebih dulu: {', '.join(p['no'] for p in kecil)}.",
          "* Sampai paketnya terpasang, tim memakai cara di `SEMENTARA.md`. Untuk gaji Desember dan pergantian tahun, bagian gaji di sana penting dibaca sekarang.", "", "## Ringkasan urutan", "", "| No | Paket | Berat | Semua | Besar | Sesudah | Menunggu |", "|---|---|---|---|---|---|---|"]
    j = lambda xs: ", ".join(xs) or "-"
    pakai = lambda xs: "; ".join(f"{x}: {berbeda(x).rstrip('.')}" for x in xs if berbeda(x))
    b += [f"| {p['no']} | {sel(p['nama'])} | {len(p['berat'])} | {len(p['temuan']) + len(p['masalah_lama'])} | {p['besar']} | {j(p['butuh'])} | {j(p['menunggu_keputusan'])} |" for p in paket] + [""]
    for k, (n, ket) in TAHAP.items():
        b += [f"## Tahap {k}. {n}", "", ket, ""]
        for p in (x for x in paket if x["tahap"] == k):
            h = p["jumlah"]; b += [f"### {p['no']}. {p['nama']}", "", f"* **Sumbernya:** {p['sumber']}", f"* **Yang dirasakan sesudahnya:** {p['dirasakan']}"]
            if p["temuan"]:
                lain = [t for t in p["temuan"] if t not in p["berat"]]
                b.append(f"* **Menutup {len(p['temuan'])} temuan** ({h['berat']} berat, {h['sedang']} sedang, {h['ringan']} ringan).")
                if p["berat"]: b.append(f"  * Berat: {no(p['berat'])}")
                if lain: b.append(f"  * Sedang dan ringan: {no(lain)}")
            if p["masalah_lama"]:
                b.append(f"* **Masalah lama di luar audit ini:** {len(p['masalah_lama'])}, {len(p['masalah_lama_berat'])} di antaranya berat." )
                b += [f"  * {m}: {L[m]['masalah']}" for m in p["masalah_lama_berat"]]
                s = [m for m in p["masalah_lama"] if m not in p["masalah_lama_berat"]]
                if s: b.append(f"  * Lainnya: {', '.join(s)}")
            b += [f"* **Modul lain yang ikut terdampak:** {p['modul_terdampak']}", f"* **Sesudah:** {j(p['butuh'])}. **Menunggu keputusan:** {j(p['menunggu_keputusan'])}. **Besar:** {p['besar']}",
                  *([f"* **Keputusan Anda yang dipakai:** {j(p['keputusan_dipakai'])}." + (f" {pakai(p['keputusan_dipakai'])}." if pakai(p["keputusan_dipakai"]) else "")] if p["keputusan_dipakai"] else []), f"* **Pemeriksa otomatisnya:** {p['pemeriksa']}", ""]
    return "\n".join(b)


def utama(tulis=True):
    kerja, temuan, lama = (baca(B / f"{n}.jsonl") for n in ("pekerjaan", "temuan", "masalah_lama")); R, P = putusan("pintu_resmi"), putusan("paket")
    T = {t["no"]: t for t in temuan if t["bukti_uji"] not in LUAR}; C = nomori_c(R, T); kc = {x["kunci"]: x["no"] for x in C}
    R = json.loads(re.sub(r"\{c:(\w+)\}", lambda m: kc[m[1]], json.dumps(R)))     # {c:kunci} di putusan menjadi nomor pertanyaannya
    pintu, g1 = susun_pintu(kerja, temuan, R); paket, g2 = susun_paket(temuan, lama, P, R, C, pintu)
    kunci_soal = [f"teks {n} berubah, padahal sudah dijawab pemilik: {q!r}" for n, q in [(a["no"], a["judul"]) for a in R["a"]] + [(x["no"], x["tanya"]) for x in C] if n in JAWAB and JAWAB[n]["soal"] != q]
    kunci_soal += [f"jawaban {n} tidak punya pertanyaan" for n in JAWAB if n not in {a["no"] for a in R["a"]} | {x["no"] for x in C} | set(PENJAGA)]
    sebut = {t for x in R["c"] + R["sudah"] for t in x["temuan"]} | {"PG-%03d" % int(y) for x in R["lama"] for y in x[2].split()}
    g = g1 + periksa_l9(R) + g2 + kunci_soal + [f"putusan menyebut {t} yang tidak ada" for t in sorted(sebut - set(T))] + ([f"Bagian A {len(R['a'])} baris, paling banyak 30"] if len(R["a"]) > 30 else [])
    if tulis:
        (B / "nomor_keputusan.json").write_text(json.dumps(NOMOR, indent=1) + "\n", encoding="utf8")
        (B / "pintu_resmi.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in pintu), encoding="utf8")
        (B / "paket_perbaikan.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in paket), encoding="utf8")
        (A / "PINTU_RESMI.md").write_text(tulis_pintu(pintu, R, T, C), encoding="utf8"); (A / "PAKET_PERBAIKAN.md").write_text(tulis_paket(paket, T, lama), encoding="utf8")
    print(f"pekerjaan berpintu ganda {len(pintu)}: A {sum(x['bagian'] == 'A' for x in pintu)} (dalam {len(R['a'])} keputusan), B {sum(x['bagian'] == 'B' for x in pintu)}; C {len(C)} pertanyaan; paket {len(paket)}; "
          f"temuan {len(T)}, berat {sum(t['berat'] == 'berat' for t in T.values())}, berat di dalam paket {sum(len(p['berat']) for p in paket)}")
    print("\n".join(g) or "lengkap: semua pekerjaan berpintu ganda punya usul, semua temuan berat punya paket")
    return 1 if g else 0


if __name__ == "__main__":
    sys.exit(utama(tulis="periksa" not in sys.argv[1:]))
