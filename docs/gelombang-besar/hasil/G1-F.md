# G1-F — Uang: satu klaim untuk dokumen bersama, kirim ulang aman

Status: **SELESAI DENGAN CATATAN**. Dasar `0f05c380`, cabang `kerja/G1-F`. Jalur uang; perbaikan P1, P2, K1, K2 menunggu tinjauan.

## Yang berubah bagi pengguna
1. **Saldo kredit toko** tidak bisa minus walau dipakai bersamaan; pembatalan dihitung sekali (UANG-01).
2. **Nota retur beli** dipotong di satu kontrabon saja dan tidak bisa dibatalkan selama masih memotong (KB-01, KB-14).
3. **Antar-PT:** dua draf retur untuk barang yang sama hanya satu yang disetujui; perubahan status tidak berjalan bersamaan (KB-02, KB-03).
4. **LPJ** yang disetujui dua orang sekaligus: uang mukanya tetap tertutup, dulu macet "dicairkan" (GJ-06).
5. **Pemetaan Akun** diikuti komisi, rekap PPh 21, pendapatan diakui, dan ringkasan grup (SSOT-08, SSOT-11).
6. **Ganti nama kategori** ikut ke komisi, aturan simpan, retur, dan laporan (SSOT-09). **Kode termin** yang dipakai tidak bisa diubah (SSOT-10).
7. **Uang muka** tetap tampil di laporan dan kartu pelanggan sesudah reservasi dilepas (AC-01).
8. **Batas nominal retur jual** menilai nilai Nota Kredit termasuk PPN; dulu selalu nol sehingga batasnya tidak pernah berlaku (RT-03).
9. **Kirim ulang aman:** putus lalu menekan simpan lagi di form yang sama tidak membuat kwitansi kedua (UANG-02).
10. **Antrean HP tidak pernah membuang isian.** Ditolak → berlabel "Perlu diperbaiki" dengan Buka, Kirim lagi, Hapus (UANG-04).
11. **Form dibuka baru dengan isian yang sama** (P1): layar bertanya "Pembayaran ini sudah tercatat sebagai … pukul …": Buka yang sudah
    ada, atau Ini pembayaran lain. Berlaku di semua layar berkunci. Dokumen lama yang sudah batal dicatat ulang sungguhan.
12. **Batal antar-PT** ditolak sebelum apa pun berubah bila bulan salah satu PT terkunci (P2).
13. **Proses yang mati di tengah** (batal dan retur antar-PT, pakai saldo kredit) tampil di Posting Gagal dan dilanjutkan dari sana (K1).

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
| P1, putus, dibatalkan, dicatat ulang | dijawab nomor lama yang batal | kwitansi baru |
| P2, batal saat bulan PT penjual/pembeli terkunci | 500, status batal, pembalik separuh | 409, tidak ada yang berubah |
| K1, pakai saldo Rp 50.000,25 mati, diulang | tagihan berkurang dua kali | sekali, satu jurnal |

SSOT-08/09/10 dan RT-03 bukan balapan: dibuktikan dengan uji aplikasi utuh di DB tiruan yang gagal pada kode dasar.
Di peramban: UANG-04 (390 px) tepat satu prospek; P1 (1366 dan 390 px) hanya form baru yang bertanya, kedua pilihan bekerja.

## Uji
* Baru: 87 uji backend dalam 13 berkas `test_GB_G1F_*.py` dan 31 uji layar dalam 4 berkas `g1f*.test.js`, semua lulus.
* Uji lama terkait lulus: backend saldo kredit, kontrabon, antar-PT, LPJ, komisi, kategori, retur, kunci kirim ulang; layar 61 berkas.
* Gagal sama pada kode dasar: `test_PMT2_instruksi_bayar` (token rekening bank) dan jest yang memuat `KNSelect` tanpa peta
  modul `@radix-ui/utils/dom` (peta itu diberikan di baris perintah).
* Semua penjaga statis dibandingkan dengan dasar: tidak ada pelanggaran baru. Suite penuh dan `gate.sh` tidak dijalankan (aturan unit).
* Tidak dijalankan: `test_PK25_U12` (terlalu lambat). Potong sampel saat antre diubah tanpa uji khusus.

## Dampak ke fitur lain
* `useIntentKey` dipakai ±130 layar. Tanda tangannya tetap. Pemakai `keyFor` langsung wajib memanggil `settle(e)`; dijaga uji (K2).
* Header baru: `X-Idempotent-Doc` (nomor, jam, tautan dokumen lama) dan `X-Idempotency-Auto` (antrean HP; dokumen lama batal → 409
  `IDEMPOTENT_DOC_CANCELLED`, tidak dicatat ulang diam-diam). Pintu baru ikut tanpa daftar: dokumennya dikenali dari registri yang ada.
* Kunci yang terputus lebih dari 10 menit → kirim ulang pertama meminta pengguna memeriksa dulu, berikutnya dijalankan sekali.
* Prospek kini mengenali kunci kirim ulang. Kolom baru `product_categories.nama_lama`, `sales_orders.payment_term_days` (data lama terbaca).

## Keputusan
* Ditolak server karena isinya = kunci baru; hasil belum pasti (putus, 5xx, masih diproses, sesi berakhir) = kunci tetap.
* Aksi gudang berikutnya menunggu bila aksi sebelumnya pada tugas itu perlu diperbaiki; koreksi panjang retur dinilai angka terbesar.

## Belum / di luar unit
* Data yang terlanjur salah tidak diperbaiki otomatis: uang muka macet (GJ-06), saldo kredit minus, tarif
  atau termin yang putus, dan transaksi antar-PT yang dulu batal dengan jurnal pembalik separuh (P2).
* Kode daftar induk lain (lini produk, jenis sampling, cara bayar, kategori biaya) belum dijaga; termin nonaktif masih diterima.
