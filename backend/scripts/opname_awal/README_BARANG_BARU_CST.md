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
