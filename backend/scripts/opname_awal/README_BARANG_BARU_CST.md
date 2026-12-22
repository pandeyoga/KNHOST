# Runbook BARANG-BARU-CST — barang baru opname Gudang Woven PT Cipta Sandang (22 Des 2026)

Perintah pemilik 22 Des 2026: daftarkan SESUDAH deploy "Kode Produk Baru", pemasok JHY (MR. JAE HYUN) & BAG
(PT. BUDI AGUNG), gudang Rancamalang · Gudang Woven, **JANGAN dicetak** (pemilik mencetak sendiri dari ERP).
Sumber: `Persiapan_Barang_Baru_CST_Woven_2026-12-22.xlsx` (sha256 `b3138044…bc05ab`, 134 roll, 10.235 yd).

Skrip: `daftar_barang_baru_cst_2026_12_22.py` — 2 pemasok → 2 induk kode baru (`CS-WV26NNNNNN-L-JHY|BAG`) → 5 varian
(`-001…`, urut warna berkas, grade A) → 2 Barang Masuk Manual (lot `000000`, yard, tanpa HPP) diposting. Lewat lapisan
layanan yang sama dengan router (klaim kode pemasok atomik, nomor urut, mutasi per roll, audit); tanpa job cetak, tanpa
jurnal (mode adaptasi). Rencana yang disetujui tertanam di skrip; berkas harus cocok persis, panjang roll dibaca dari berkas.

```bash
# VPS — sesudah deploy sehat + backup (`cd /opt/kainnusantara && bash deploy/backup.sh`)
docker cp /root/barang_baru_cst.xlsx kn-backend:/tmp/barang_baru_cst.xlsx
docker exec -i -w /app/backend kn-backend python -m scripts.opname_awal.daftar_barang_baru_cst_2026_12_22 \
    --cek --berkas /tmp/barang_baru_cst.xlsx                 # hanya membaca: rencana + penghalang
docker exec -i -w /app/backend kn-backend python -m scripts.opname_awal.daftar_barang_baru_cst_2026_12_22 \
    --terapkan --berkas /tmp/barang_baru_cst.xlsx --backup-ok
```

* Kode keluar: 0 selesai · 2 penghalang (tidak ada yang ditulis; STOP & tanya) · 1 gagal di tengah (jalankan ulang).
* Aman diulang: yang sudah ada dikenali (pemasok nama+PT+kode, induk nama+PT+pemasok, varian induk+warna, BMM catatan
  `[BARANG-BARU-CST-2026-12-22] [JHY|BAG]`); sesudah sukses jalan ulang membuat 0; sesudah gagal melanjutkan.
* Lebar/gramasi induk wajib untuk kain jadi woven tetapi tidak ada di berkas → PERKIRAAN 1,48 m / 160 g/m² (tertulis di
  deskripsi induk; `--lebar`/`--gramasi` bila pemilik memberi angka). Nama "PT. BUDI AGUNG" tersimpan "PT. BUDI Agung"
  (ejaan baku otomatis layar Pemasok).

## Batch 2 (22 Des 2026) — `daftar_barang_baru_cst_batch2_2026_12_22.py`

Sumber: `Opname_Woven_4.xlsx` lembar Woven → `Persiapan_Barang_Baru_CST_Woven_Batch2_2026-12-22.xlsx` (hanya baris BARU;
5 baris batch 1 — BMM-2612-0001/0002 — dilewati). CERUTY ULTRAFINE L · SURITEX (SRT) · HITAM · 137 roll / 8.202 yd (36 panjang
di kolom tanpa judul sesudah "Yard Roll 101" ikut terbaca) dan CERUTY · GISTEX (GST) · 29 warna · 213 roll / 11.840 yd;
total 350 roll / 20.042 yd. Lembar sama dengan batch 1; rencana dibaca dari berkas (diperiksa silang antar-lembar), bukan
tertanam. Kode singkat pemasok wajib per pemasok lewat `--kode-pemasok`. Pembuatan memakai fungsi skrip batch 1 (jalur
layanan sama), penanda BMM `[BARANG-BARU-CST-2026-12-22-B2] [SRT|GST]`; tanpa job cetak, tanpa HPP, tanpa jurnal.

```bash
docker cp /root/barang_baru_cst_b2.xlsx kn-backend:/tmp/barang_baru_cst_b2.xlsx
docker exec -i -w /app/backend kn-backend python -m scripts.opname_awal.daftar_barang_baru_cst_batch2_2026_12_22 \
    --cek --berkas /tmp/barang_baru_cst_b2.xlsx --kode-pemasok "SURITEX=SRT" --kode-pemasok "GISTEX=GST" \
    --harap-roll 350 --harap-yard 20042
docker exec -i -w /app/backend kn-backend python -m scripts.opname_awal.daftar_barang_baru_cst_batch2_2026_12_22 \
    --terapkan --berkas /tmp/barang_baru_cst_b2.xlsx --kode-pemasok "SURITEX=SRT" --kode-pemasok "GISTEX=GST" \
    --harap-roll 350 --harap-yard 20042 --backup-ok
```

* Opsional `--sha256 <awalan>` mengunci berkas yang disetujui. Kode keluar sama dengan batch 1 (0 / 2 penghalang / 1 gagal).
* Nama "SURITEX"/"GISTEX" tersimpan "Suritex"/"Gistex" (ejaan baku `nama_usaha`; kata > 4 huruf kapital → huruf judul).
* Pemeriksaan tambahan: pemasok yang namanya MEMUAT nama berkas (mis. "PT GISTEX …") di buku CS → penghalang; di PT lain → catatan.
