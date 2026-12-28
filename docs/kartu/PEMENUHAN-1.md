# Kartu pekerjaan: barang yang kurang diambil dari PT lain, tidak pernah dua kali

> Perbaikan 28 Des 2026, ditemukan saat menguji VP-3. Bukan pekerjaan baru: pintunya tetap "Atur pemenuhan" di Meja Admin Sales.

## 1. Pekerjaannya
id: `kekurangan_pesanan.putuskan` (dan `transaksi_antar_pt.buat`, `permintaan_beli.buat` yang lahir darinya)
Kejadian usahanya: 60 yard diambil dari PT lain, server mati sesudah transaksinya lahir tetapi sebelum tercatat di pesanan, rencananya dikirim lagi, dan yang terambil menjadi 120.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari pemenuhan` dan pencarian `niat.mulai` di `backend/services`.
Yang ditemukan dan mengapa bukan pekerjaan yang sama: pola niat (`services/niat.py`) sudah dipakai pesanan, kwitansi, dan surat jalan. Rencana pemenuhan belum memakainya; sekarang ikut, tanpa pola baru.

## 3. Pintu resminya
Fungsi di server: `services/fulfillment_plan_service.py:decide_plan`. Niatnya `rencana_pemenuhan`, ditulis sebelum dokumen pertama lahir. Permintaan antar-PT dan PR membawa penandanya sejak lahir (`rencana_ref`),
keputusan di pesanan membawa `rencana_id`, amandemennya `penanda`.
Layar yang mengisi formulirnya: tidak berubah (`FulfillmentDecisionDialog.jsx`).

## 4. Siapa lagi yang memanggil
Komputer dan HP sales: dialog yang sama. Penyapu saat server menyala dan tiap putaran: `lanjutkan`. Posting Gagal, jenis Proses Terhenti: tombol Lanjutkan yang sudah ada.
Di sana juga ada Batalkan proses: yang sudah lahir tetap ada dan dicatat, yang belum tidak dibuat. Pusat Persetujuan, alat pindai, Tanya KN, impor: tidak ada.
Jalan lain yang melahirkan dokumennya dulu, diperiksa dengan server dimatikan (`scripts/uji_mati/dokumen_dulu.py`):

| Jalan | Sebelumnya | Sekarang |
| --- | --- | --- |
| Transaksi antar-PT langsung (menu Antar-PT) | dikirim ulang = transaksi kedua; saldo antar-PT dan eliminasi grup bisa hilang | kiriman yang sama memakai pasangan yang sudah lahir (`kunci_kirim`); saldo dan eliminasi ditulis di dalam kuncinya, jadi diteruskan penyapu |
| Permintaan antar-PT dijadikan transaksi | tidak kembar, tetapi permintaannya tetap "diajukan" dan bisa ditolak | transaksinya sudah lahir: diteruskan penyapu (`internal_request_convert`); belum lahir: kuncinya dilepas, tidak ada yang dibuat tanpa orangnya |
| Repeat/Restock di rincian pesanan | tidak kembar, tetapi catatan di pesanan dan kabar ke MD hilang | dituntaskan saat dikirim ulang |
| PR menjadi PO, PR menjadi order makloon, tugas gudang antar-PT | sudah memakai niat (KB-06, KB-09, KB-11) | tidak diubah |
| **Pindah gudang (`POST /api/transfers`)** | rollnya ditahan dulu, dokumennya menyusul: mati di antaranya = roll tertahan tanpa dokumen; dua tekanan = dua dokumen | **belum dibetulkan**, lihat bagian 10 |

## 5. Yang ikut berubah
Dokumen: satu permintaan, satu pasangan transaksi, satu PR, satu keputusan, satu amandemen. Stok dan jurnal kedua PT: sama dengan yang tidak pernah mati, sampai barangnya sampai di truk (`rencana_pemenuhan.py tuntas`).
Kabar ke orang: sekali per dokumen. Cetakan: tidak ada.

## 6. Cara membatalkannya
Lewat: Batalkan di menu Antar-PT dan di PR, tidak berubah.
Yang dikembalikan: sama dengan sebelumnya. Permintaan yang dibatalkan orang sebelum rencananya diteruskan tidak dibuat lagi.

## 7. Cara lama yang ditutup di perubahan yang sama
`POST /api/sales-admin/orders/{order_id}/fulfillment-decision`: tidak dipakai layar, HP, atau alat; ditekan dua kali membuat dua transaksi. Dijawab 410 (`backend/alamat_ditutup.py`). Pemakainya hanya satu skrip data contoh,
satu POC, dan dua berkas uji lama; semuanya dipindah ke pintunya.

## 8. Angka yang terpengaruh
Tidak ada rumus yang berubah.

## 9. Jalur tidak lancar
Ditolak (akun antar-PT belum ada, bulannya ditutup, harga antar-PT berakhir, stok PT lain keburu diambil): layarnya menyebut sebab dan tempat membetulkannya, permintaannya ditutup, dan cara lain langsung bisa dipilih.
Orangnya memilih cara lain selagi rencana lama terhenti: rencana lama tidak pernah dijalankan atas namanya. Yang belum lahir ditutup; yang sudah lahir dicatat dulu dan orangnya diberi tahu.
Pesanannya dibatalkan, dikurangi, atau barangnya datang selagi server mati: yang belum menjadi transaksi atau PR tidak pernah dibuat (`rencana_pemenuhan.py sela`), dan permintaannya ditutup dengan sebabnya. Yang diteruskan
penyapu lolos pemeriksaan yang sama dengan rencana baru. Baru sebagian: yang sudah jalan tercatat sebagai "Sebagian".
Dua orang bersamaan: jeda -250 sampai +250 ms, satu berhasil dan satu diberi tahu siapa yang mendahului (`rencana_pemenuhan.py serentak`).
Mati di tengah: `rencana_pemenuhan.py pt|campur|segera|tuntas|sela`, bulan yang benar-benar ditutup `rencana_pemenuhan.py bulan`, `versi_warna_utuh.py titip mati`, dan `tests_mem/test_rencana_pemenuhan_terhenti.py`.
Data lama: tidak diubah. `scripts/cek_data_2026_12_28_antar_pt_kembar.py` hanya membaca; "pasti kembar" dipisah dari "perlu dilihat orang", dan permintaan sales yang sah tidak disebut.

## 10. Yang belum pasti
* Pindah gudang (bagian 4) perlu paketnya sendiri: niat sebelum roll ditahan, dan kunci tekanan di kedua layarnya.
* Yang disebut "perlu dilihat" belum tentu salah. Pemilik memutuskan mana yang dibatalkan.
* Pesanan yang batal sesudah transaksi antar-PT atau PR-nya lahir: dokumennya tetap ada dan dibatalkan orang, sama seperti sebelumnya.
