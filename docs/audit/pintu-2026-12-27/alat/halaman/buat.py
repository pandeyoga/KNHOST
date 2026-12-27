#!/usr/bin/env python3
"""Halaman laporan audit untuk pemilik. Pakai: python alat/halaman/buat.py <folder keluaran> [folder sumber]
Isi berasal dari hasil/B, SEMENTARA.md, dan hasil/L/L9_kembar.md; kalimat tetapnya di index.html. Boleh dijalankan ulang kapan saja:
nomor A, C, dan PP terkunci, jadi jawaban pemilik yang sudah tersimpan tetap menempel ke nomor yang sama."""
import json, re, sys
from collections import Counter
from pathlib import Path
SINI = Path(__file__).resolve().parent; A = Path(sys.argv[2]) if len(sys.argv) > 2 else SINI.parents[1]; K = Path(sys.argv[1]); K.mkdir(parents=True, exist_ok=True)
B = A / "hasil/B"; baris = lambda f: [json.loads(x) for x in (B / f).read_text("utf8").splitlines() if x.strip()]
P = json.loads((B / "putusan_pintu_resmi.json").read_text("utf8")); NOMOR = json.loads((B / "nomor_keputusan.json").read_text("utf8"))
kerja = {x["id"]: x for x in baris("pekerjaan.jsonl")}; semua = baris("temuan.jsonl"); paket = baris("paket_perbaikan.jsonl")
temuan = [t for t in semua if t.get("bukti_uji") not in ("terbantah", "disengaja")]; berat = {t["no"] for t in temuan if t["berat"] == "berat"}
isi = lambda s: re.sub(r"\{n:([\w.]+)\}", lambda m: str(kerja[m[1]]["jumlah_pintu"]), s or "")
NAMA = dict(penjualan="Penjualan", pelanggan="Pelanggan", barang_harga="Barang & harga", pesanan_khusus_rnd="Pesanan khusus & R&D", desain_pemasaran="Desain & pemasaran", pembelian="Pembelian", penerimaan="Barang datang", stok="Stok & opname", pengiriman="Pengiriman", mutu_makloon="QC & makloon", retur="Retur", piutang="Piutang", hutang="Hutang", kas_bank="Kas & bank", akuntansi_antar_pt="Buku besar & antar-PT", sdm="SDM & gaji", perangkat="RFID & printer", pengaturan_akses="Pengaturan", meja_laporan="Meja & laporan")
PG = [dict(no=f"P{i}", jenis="C", tanya=t, pilihan=p, saran=s, akibat=a, temuan=0, berat=0, lama="") for i, (t, p, s, a) in enumerate([
    ("Pemeriksa otomatis menahan kode yang membuat pintu kedua, atau cukup memperingatkan?", ["Menahan", "Memperingatkan saja"], "Menahan, tetapi hanya untuk masalah baru. Masalah lama dicatat dan jumlahnya hanya boleh turun.", "Aturan 25 Desember hanya tertulis. Sesudahnya tetap lahir 16 jalan simpan baru dan tidak ada yang lama ditutup."),
    ("Pintu lama wajib ditutup bersamaan dengan lahirnya pintu baru?", ["Ya, dalam pekerjaan yang sama", "Boleh menyusul"], "Ya. Fitur pengganti belum dianggap selesai sebelum yang lama ditutup.", "Dari 21 pasangan yang kembar atau belum selesai diganti, 15 terjadi karena yang lama ditinggalkan terbuka."),
    ("Mulai menyetujui pintu resmi dari pekerjaan mana?", ["Uang keluar, uang masuk, dan stok masuk", "Pengiriman", "Semua sekaligus"], "Uang keluar, uang masuk, dan stok masuk; sekitar 20 pekerjaan dulu.", "Penjaganya tidak tahu mana yang benar, jadi hanya bisa menahan pintu tambahan."),
    ("Kode aplikasi masih bisa dibaca siapa pun di internet. Dijadikan privat?", ["Ya, sesudah versi baru terpasang", "Ya, sekarang juga", "Tetap terbuka"], "Ya, sesudah versi baru terpasang. Setelah privat, server perlu kunci baca; langkahnya saya pandu.", "Kode, sandi akun contoh, dan daftar kelemahan ini terbaca orang luar.")], 1)]
SUDAH = 29   # C01-C29 dijawab pemilik 28 Des 2026 (hasil/B/jawaban_pemilik.json); sesudahnya tampil sebagai "Baru"
U = [dict(jenis="C", baru=True, temuan=0, berat=0, **x) for x in json.loads((B / "pertanyaan_tampilan.json").read_text("utf8"))]   # pertanyaan dari putaran lihat tampilan 28 Des
def rapi(t): return re.sub(r"\s+", " ", t).strip()
def keputusan():
    rinci = P["a_rinci"]
    for a in P["a"]:
        d = {k: isi(a.get(k)) for k in ("no", "tim", "judul", "sekarang", "usul", "lainnya", "pindahkan", "terdampak", "catatan")}
        if a["no"] == rinci["untuk"]: d["baris"] = rinci["baris"]
        yield {"jenis": "A", **d, "gabung": a["gabung"]}
    yield from U
    for c in sorted(P["c"], key=lambda c: NOMOR["C"][c["kunci"]]):
        t = [x for x in dict.fromkeys(c["temuan"])]
        yield dict(jenis="C", no=f"C{NOMOR['C'][c['kunci']]:02d}", tanya=c["tanya"], pilihan=c["pilihan"], saran=c["saran"], akibat=c["akibat"], lama=c["keputusan_lama"], baru=NOMOR["C"][c["kunci"]] > SUDAH, temuan=len(t), berat=len(berat & set(t)))
    yield from PG
def kembar():
    ke = {k: a["no"] for a in P["a"] for k in a["gabung"]}; teks = (A / "hasil/L/L9_kembar.md").read_text("utf8")
    for l in teks.splitlines():
        s = [rapi(x.replace("<br>", " · ")) for x in l.strip().strip("|").split(" | ")] if l.startswith("| ") else []
        if s and re.fullmatch(r"K\d\d", s[0]): yield dict(no=s[0], tutup=s[1].split(" · ")[0], pakai=s[2].split(" · ")[0], kenapa=s[2].split(" · ")[-1], pindah=s[3], asal=s[6], jawab=ke.get(s[0], ""))
        elif s and re.fullmatch(r"N\d\d", s[0]): yield dict(no=s[0], tutup=s[1], pakai="", kenapa="", pindah=s[2], asal=s[3], jawab=ke.get(s[0], ""))
def tulis(n, d): (K / n).write_text("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in d) + "\n]\n", "utf8")
di_paket = {t: p["no"] for p in paket for t in p["temuan"]}
tulis("keputusan.json", keputusan()); tulis("kembar.json", kembar())
tulis("paket.json", (dict(no=p["no"], tahap=p["tahap"], nama=p["nama"], sumber=p["sumber"], terasa=p["dirasakan"], jumlah=p["jumlah"], modul=p["modul_terdampak"], butuh=p["butuh"], tunggu=[x for x in p["menunggu_keputusan"] if x != "PENCEGAHAN"], besar=p["besar"], penjaga=p["pemeriksa"], temuan=p["temuan"]) for p in paket))
tulis("temuan.json", (dict(no=t["no"], bidang=NAMA[t["bidang"]], berat=t["berat"], judul=t["judul"], pintu=t.get("pintu") or [], seharusnya=t.get("seharusnya", ""), terjadi=t.get("terjadi", ""), akibat=t.get("akibat", ""), bukti={"terbukti": "Terbukti saat dijalankan", "terbukti_sebagian": "Terbukti sebagian"}.get(t.get("bukti_uji"), "Dibaca dari kode, belum dijalankan"), kapan=t.get("kelompok", ""), paket=di_paket.get(t["no"], "")) for t in sorted(temuan, key=lambda t: (["berat", "sedang", "ringan"].index(t["berat"]), int(t["no"][3:])))))
bagian, kini = [], None
for l in (A / "SEMENTARA.md").read_text("utf8").splitlines():
    if l.startswith("## "): kini = dict(judul=l[3:], butir=[]); bagian.append(kini)
    elif l.startswith("- ") and kini: kini["butir"].append(l[2:])
tulis("sementara.json", bagian)
b = Counter(t["berat"] for t in temuan); u = Counter(t.get("bukti_uji") for t in temuan); th = Counter(); [th.update({p["tahap"]: p["jumlah"]["berat"]}) for p in paket]
bid = Counter(NAMA[t["bidang"]] for t in temuan if t["berat"] == "berat"); rb = lambda n: f"{n:,}".replace(",", ".")
sumber = sum(1 for p in paket if p["jumlah"]["berat"])
v = dict(total=rb(len(temuan)), berat=b["berat"], sedang=b["sedang"], ringan=b["ringan"], terbukti=rb(u["terbukti"]), sebagian=u["terbukti_sebagian"], dibaca=u["belum_dijalankan"], dibaca_berat=sum(1 for t in temuan if t["berat"] == "berat" and t.get("bukti_uji") == "belum_dijalankan"), sumber=sumber, kerja=len(kerja), ganda=sum(1 for x in kerja.values() if x["jumlah_pintu"] > 1), t0=th[0], t1=th[1], t2=th[2], t34=th[3] + th[4], lapangan=sum(1 for t in temuan if t["berat"] == "berat" and t["kelompok"] == "kejadian_lapangan"), biasa=sum(1 for t in temuan if t["berat"] == "berat" and t["kelompok"] == "normal"), pintu=sum(1 for t in temuan if t["berat"] == "berat" and t["kelompok"] == "tergantung_pintu"))
v["dibaca_berat"] = f"{v['dibaca_berat']} di antaranya berat" if v["dibaca_berat"] else "tidak satu pun berat"
v["baru"] = sum(1 for n in NOMOR["C"].values() if n > SUDAH) + len(U)
v["bidang"] = json.dumps(bid.most_common(), ensure_ascii=False)
h = (SINI / "index.html").read_text("utf8")
h = re.sub(r"\{\{(\w+)\}\}", lambda m: str(v[m[1]]), h); (K / "index.html").write_text(h, "utf8")
print({k: x for k, x in v.items() if k != "bidang"}); print({f.name: f.stat().st_size for f in K.iterdir()})
