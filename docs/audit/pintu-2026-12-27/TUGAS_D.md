# Tugas gelombang D (jalur tidak lancar)

Lapangan jarang berjalan lurus. Tugasmu mencari apa yang terjadi ketika pekerjaan di paketmu berhenti di tengah, diulang, dibalik, atau dikerjakan orang dan alat lain,
**terutama ketika lanjutannya lewat pintu yang berbeda** dari pintu awalnya.

1. Siapkan jalur uji seperti di `$AUDIT/TUGAS_C.md` nomor 2, dan baca `$AUDIT/PANDUAN_PEMERIKSA.md` bagian 1 sampai 4, `$AUDIT/SKENARIO.md`,
   `$AUDIT/hasil/A/<P>.pekerjaan.jsonl`, serta `$AUDIT/hasil/C/<P>*.jsonl` bila sudah ada.
2. Ambil pekerjaan yang pintunya ≥2 dan nilainya bukan `wajar`, ditambah pekerjaan uang, stok, dan persetujuan yang berpintu satu. Bila lebih dari 9, dahulukan yang
   menyentuh uang dan stok, dan tulis yang belum diambil sebagai satu baris `{"pekerjaan":"…","kata":"LP","hasil":"belum","terjadi":"tidak diambil: …"}` per pekerjaan.
3. Untuk tiap pekerjaan, isi **semua** kata pandu di `$AUDIT/SKENARIO.md` bagian B. Jalankan yang menyentuh uang, stok, status, atau barang fisik; sisanya boleh dari
   membaca kode. Gabungkan kejadian bila wajar di lapangan (sebagian + pintu lain + dua orang).
4. Jalankan juga skenario bagian C (LP-…) yang menyangkut paketmu. Tulis nomornya.
5. "Dua orang bersamaan" dan "klik dua kali" dijalankan sungguhan (dua permintaan serentak). "Mati di tengah" boleh ditirukan dengan memutus di antara dua tulisan, atau
   dibaca dari kode bila sulit; sebut yang mana.

Keluaran `$AUDIT/hasil/D/<P>.jsonl`, satu baris per sel, ditulis segera:
```json
{"pekerjaan":"kiriman.buat","kata":"SEBAGIAN","lp":["LP-052"],"pintu":["Berangkatkan","HP sopir"],"hasil":"temuan","dijalankan":true,"terjadi":"Toko menerima 30 dari 40 roll: layar sopir hanya bisa Semua atau Gagal","seharusnya":"…","kunci":"kiriman.buat|hp_sopir|pintu_buntu:sebagian","berkas":"D/P09_07.txt"}
```
`kata` boleh daftar (`["DITOLAK","BEDA SATUAN"]`) **hanya** untuk `tidak_berlaku` dengan sebab yang sama. Skenario LP yang mencakup beberapa kata ditulis di baris kata yang paling menentukan; yang milik
paket lain dilewati saja.
`hasil`: `aman` (sebut apa yang menjaganya, dengan bukti) · `temuan` · `tidak_berlaku` (sebab) · `belum` (sebab). `kata` = salah satu kata pandu, atau `"LP"` untuk skenario
yang tidak cocok ke satu kata. Temuannya ditulis lengkap dengan format temuan di `$AUDIT/hasil/D/<P>.temuan.jsonl` (`kunci` yang sama); bila sudah ada di gelombang A atau C, cukup
sebut `kunci`nya.

Aturan jalur, akun, akses, dan larangan sama dengan `TUGAS_C.md`. Selesai bila `python $AUDIT/alat/status.py D <P>` menulis `LENGKAP`. Kembalikan ringkasan paling banyak 25
baris: temuan berat beserta angkanya, kejadian yang ternyata aman padahal dikira rawan, dan yang belum sempat.

Bekal dari percobaan: `from jalur import serentak`; `j.bunuh()`, `j.nyala()`, `j.sapu()` untuk server mati di tengah (penjadwal dimatikan di jalur uji, jadi pelanjutnya dijalankan dengan `sapu()`).
Contoh pembantu yang sudah jadi (menutup bulan, membuat kedatangan) ada di `$KERJA/bukti/D/P07/alat7.py` dan `u09x.py`. Petugas gudang tidak punya semua izin Admin Gudang; bila ditolak karena
izin, coba akun yang memang mengerjakannya dan catat bedanya. Perintah lama diberi `timeout` 300 detik, atau pecah menjadi beberapa skrip pendek; jalankan satu skrip pada satu waktu.
