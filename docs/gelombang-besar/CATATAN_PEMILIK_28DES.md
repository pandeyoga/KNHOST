# Catatan pemilik 28 Des 2026: rencana kerja tanpa tabrakan

Sumber: lembar tulis pemilik (13 catatan + 4 catatan tambahan). Keadaan kode dibaca di `e7000236`. Setiap catatan dicocokkan
dengan berkas yang sudah diubah paket yang sedang berjalan, supaya tidak ada pekerjaan yang dibangun dua kali.

## Catatan, tabrakan, dan tempatnya

| Catatan pemilik | Berkas yang sama dengan | Masuk paket |
|---|---|---|
| Layar surat jalan dan hitung, yard sudah terisi | PO dan tagihan, daftar besar | A |
| Kamus pemasok: nama, warna, lot | PO dan tagihan | A |
| LAK disiapkan, mati | PO dan tagihan, daftar besar, varian | A |
| Packing list impor diunggah MD (PDF, Excel) | daftar besar | A |
| MD Quality tanpa SPK, QC Inspeksi dengan SPK | daftar besar | B (sesudah A: keduanya menyentuh `inbound_complete_service`) |
| Cutting: hanger, katalog, standar | daftar besar, varian | B |
| Picking list, pindah ke transit, surat jalan saat dikirim | paket Kirim (dijeda), varian, daftar besar | C |
| Ekspedisi beda dari armada sendiri, kurir dan layanan dari daftar, 3 penanggung ongkir | paket Kirim, daftar besar | C |
| Sisa kiriman terlihat jelas | paket Kirim | C |
| Syarat bayar di semua jalur | daftar besar | C |
| Stok satu layar, jumlah roll, roll per varian, kartu dipesan/reserve/keep | daftar besar; rencana audit PP-52, K04, S01 | D |
| Label dan tag RFID satu cara | daftar besar | D |
| Denah rak, alamat baris + nomor, banyak roll sekaligus | menu gudang 2 | sudah dikerjakan di menu gudang 2 |
| Jendela tertutup kolom Aksi | menu gudang 2 | sudah dikerjakan di menu gudang 2 |

## Yang berlawanan dengan rancangan lama

* **Kirim satu tombol dari gudang mana pun** (paket Kirim) berlawanan dengan alur penyimpanan ke transit. Paket itu dijeda; dasarnya
  (surat jalan berisi roll yang benar-benar dimuat) dipakai, layar dan alurnya disusun ulang di paket C.
* **Status Stok dan Saldo Stok tetap dua layar** (S01 di rencana audit) berlawanan dengan catatan pemilik. Menunggu jawaban nomor 8.
* **Hitung tanpa melihat angka surat jalan** (pengaturan bawaan) berlawanan dengan yard yang sudah terisi. Menunggu jawaban nomor 1.

## Urutan

1. **Selesaikan yang sedang jalan**, tinjau, gabung: daftar besar, PO dan tagihan, varian, menu gudang 2.
2. **Baru paket catatan**, paling banyak tiga sekaligus: A, C, D; sesudah A selesai baru B. Satu berkas hanya dipegang satu paket.
3. **Uji di akhir, sekali**: pohon gabungan didorong ke cabang kerja; GitHub menjalankan seluruh uji server, seluruh uji layar, penjaga
   satu pintu, dan gate statik per pelanggaran. Di mesin kerja hanya uji dua orang bersamaan dan server mati di tengah untuk uang dan stok.
4. **Gate dengan data dan server** (`gate.sh --ci`, lalu `--full`) sekali sebelum rilis.

Selama membangun, tiap paket hanya menjalankan uji yang menyentuh berkasnya.

## Usul yang dipakai bila belum dijawab

Pertanyaan 1, 2, 3, 5, dan 6 di lembar tulis dibuat sebagai pengaturan dengan nilai usulan, jadi bisa diubah tanpa membangun ulang.
Pertanyaan 4 (arti "gate"), 7 (persiapan tiga jenis cutting), dan 8 (stok satu layar) menunggu jawaban pemilik.
