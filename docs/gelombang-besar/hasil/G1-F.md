# G1-F — Uang: satu klaim untuk dokumen bersama, kirim ulang aman

Status: **SELESAI DENGAN CATATAN**. Dasar `0f05c380`, cabang `kerja/G1-F`. Jalur uang, menunggu tinjauan.

## Yang berubah bagi pengguna
1. **Saldo kredit toko** tidak bisa minus walau dipakai bersamaan; pembatalan dihitung sekali (UANG-01).
2. **Nota retur beli** dipotong di satu kontrabon saja dan tidak bisa dibatalkan selama masih memotong (KB-01, KB-14).
3. **Antar-PT:** dua draf retur untuk barang yang sama hanya satu yang disetujui; batal, konfirmasi, kirim, dan pelunasan tidak
   bisa berjalan bersamaan (KB-02, KB-03).
4. **LPJ** yang disetujui dua orang sekaligus: uang mukanya tetap tertutup, dulu macet "dicairkan" (GJ-06).
5. **Pemetaan Akun** diikuti komisi, rekap PPh 21, pendapatan diakui, dan ringkasan grup (SSOT-08, SSOT-11).
6. **Ganti nama kategori** ikut memperbarui tarif komisi, aturan simpan, kebijakan retur, dan laporan (SSOT-09). **Kode termin** yang
   masih dipakai tidak bisa diubah diam-diam; pesanan menyimpan hari terminnya sendiri (SSOT-10).
7. **Uang muka** tetap tampil di laporan dan kartu pelanggan sesudah reservasi dilepas (AC-01).
8. **Batas nominal retur jual** menilai nilai Nota Kredit termasuk PPN; dulu selalu nol sehingga batasnya tidak pernah berlaku (RT-03).
9. **Kirim ulang aman:** jaringan putus lalu menekan simpan lagi tidak membuat kwitansi kedua, juga sesudah form ditutup dan dibuka
   lagi. "Masih diproses" ditunggu sampai ±20 detik, bukan ditampilkan sebagai galat (UANG-02).
10. **Antrean HP tidak pernah membuang isian.** Server mati → tetap antre dan dicoba lagi. Ditolak → berlabel "Perlu diperbaiki" dengan
    Buka, Kirim lagi, Hapus. Tampil juga di komputer (UANG-04).

## Bukti di MongoDB asli (sebelum → sesudah)
| Butir | Sebelum | Sesudah |
|---|---|---|
| UANG-01, 20 pakai serentak pada saldo 450 rb | 20 berhasil, saldo −7.550.000 | 1 berhasil, saldo 50.000, selisih buku besar 0 |
| KB-01, 20 potong serentak | 1 nota di 4 kontrabon | 1 kontrabon |
| KB-02, 20 setujui serentak | nilai retur 4× | 1× (5 putaran) |
| KB-03, 40 putaran batal vs konfirmasi | 4× batal masih berjurnal | 0 |
| GJ-06, 2 serentak ×15 dan 20 serentak ×3 | 18 dari 18 uang muka macet | 18 dari 18 tertutup, satu jurnal |
| AC-01, reservasi dilepas | selisih 717.754 | 0 |
| UANG-02, putus lalu tekan lagi ×6 | 6 dari 6 menjadi 2 kwitansi | 6 dari 6 satu kwitansi |

SSOT-08/09/10 dan RT-03 bukan balapan: dibuktikan dengan uji aplikasi utuh di DB tiruan yang gagal pada kode dasar.
UANG-04 dijalankan di peramban (HP 390 px): putus → 502 → ditolak → diperbaiki → terkirim; di database tepat satu prospek.

## Uji
* Baru: 55 uji backend dalam 10 berkas `test_GB_G1F_*.py` dan 17 uji layar (`g1fKirimUlang`, `g1fAntreanHp`), semua lulus.
* Uji lama terkait lulus: backend saldo kredit, kontrabon, antar-PT, LPJ, komisi, kategori, retur, kunci kirim ulang; layar 61 berkas.
* 1 uji lama gagal sama pada kode dasar: `test_PMT2_instruksi_bayar` token rekening bank.
* Jest dijalankan dengan peta modul tambahan di baris perintah: tanpa itu berkas yang memuat `KNSelect` gagal dimuat
  (`@radix-ui/utils/dom`), sama pada kode dasar.
* Semua penjaga statis dibandingkan dengan dasar: tidak ada pelanggaran baru. Suite penuh dan `gate.sh` tidak dijalankan (aturan unit).
* Tidak dijalankan: `test_PK25_U12` (terlalu lambat di DB tiruan). Potong sampel saat antre diubah tanpa uji khusus.

## Dampak ke fitur lain
* `useIntentKey` dipakai ±130 layar. Tanda tangannya tetap; tambahan `settle()` untuk pemakai `keyFor` langsung.
* Server: kunci yang terputus lebih dari 10 menit → kirim ulang pertama meminta pengguna memeriksa dulu, berikutnya dijalankan sekali.
* Prospek (`/api/crm/leads`) kini mengenali kunci kirim ulang; uji baru menjaga semua pintu antrean HP dikenali server.
* Kolom baru `product_categories.nama_lama`, `sales_orders.payment_term_days`; data lama tanpa kolom itu tetap terbaca.

## Keputusan
* Ditolak server karena isinya = kunci baru; hasil belum pasti (putus, 5xx, masih diproses, sesi berakhir) = kunci tetap.
* Aksi berikutnya pada tugas gudang yang sama menunggu bila aksi sebelumnya perlu diperbaiki.
* Koreksi panjang saat menyetujui retur dinilai dengan angka terbesar (sebelum atau sesudah koreksi).

## Belum / di luar unit
* Data yang terlanjur salah tidak diperbaiki otomatis: uang muka macet akibat GJ-06, saldo kredit minus, tarif atau termin yang putus.
* Kode daftar induk lain (lini produk, jenis sampling, cara bayar, kategori biaya) belum dijaga seperti termin.
* Termin nonaktif masih diterima pada pesanan baru (perilaku lama).
