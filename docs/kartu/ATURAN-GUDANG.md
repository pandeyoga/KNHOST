# Kartu pekerjaan: gudang menolak barang yang tidak boleh disimpan di sana

> Paket ATURAN-GUDANG (pemilik, 29 Des 2026). Tidak ada tombol simpan, alamat, atau catatan baru: hanya satu pemeriksaan yang kini dipanggil semua jalan masuk, sebelum ada yang ditulis.

## 1. Pekerjaannya
id: `gudang.ubah` (aturannya); yang memeriksa: semua pekerjaan yang membawa barang masuk gudang, terdaftar di `scripts/guardrails/baselines/aturan_gudang.json`
Kejadian usahanya: barang datang atau dipindah ke gudang yang hanya untuk barang tertentu, misalnya hanya woven. Barang lain ditolak, dan orangnya diberi tahu gudang mana yang menerimanya.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari gudang`
Yang ditemukan dan mengapa bukan pekerjaan yang sama: aturannya (`storage_rules`) dan pemeriksanya (`placement_rules`) sudah ada dan dipakai. Yang kurang hanya pemanggilnya: dulu hanya Pindah Gudang dan penempatan yang memeriksa. Pemeriksa kedua di `warehouse_profile_service` (tidak dipakai siapa pun) dihapus.

## 3. Pintu resminya
Fungsi di server: `services/placement_rules.py` (`tolak_bila_melanggar` menolak, `sebab_ditolak` untuk peringatan dini). Keduanya membaca aturan yang sama.
Layar yang mengisi formulirnya: Data Gudang, Ubah profil, "Barang yang boleh disimpan".

## 4. Siapa lagi yang memanggil
Komputer, HP, dan alat pindai lewat pintu yang sama. Impor Barang Masuk Manual ikut, karena drafnya lewat pintu itu. Pusat Persetujuan, lonceng, Tanya KN, tugas otomatis: tidak ada.

## 5. Yang ikut berubah
Bawaan semua gudang: semua barang, termasuk gudang bawaan aplikasi. Penolakan baru terasa di gudang yang aturannya diisi.

| Jalan masuk | Kapan ditolak | Jalan keluarnya |
|---|---|---|
| Penerimaan PO | saat mulai dihitung; peringatannya sudah muncul waktu PO dibuat atau direvisi | ganti lokasi kirim lewat Revisi PO |
| Hasil makloon | saat mulai dihitung di Kedatangan, atau saat diterima di order makloon; peringatannya waktu ordernya dibuat | pilih gudang lain |
| Barang Masuk Manual, stok awal, karung BS | saat disimpan, dan sekali lagi saat diposting | pilih gudang lain di dokumennya |
| Retur pelanggan | saat dipindai diterima, atau saat dikirim ke gudang lain | terima di gudang lain |
| Retur yang ditolak pemasok | saat memilih gudang kembalinya | gudang lain, atau gudang asalnya (selalu boleh) |
| Hasil potong ke Admin Cutting, pindah gudang | saat dibuat | pilih tujuan lain |
| Produksi | saat perintah kerjanya dibuat | pilih gudang lain |

Tidak ditolak: gudang transit, penerimaan, dan inspeksi, karena hanya disinggahi. Gedung yang menerima sekaligus menyimpan boleh disinggahi selama ada gudang simpan lain di lokasi itu yang menerima barangnya.
Tidak diusir: barang yang sudah ada di gudang itu, dibelah, dihitung opname, didaftarkan awal, atau diperbaiki di sana. Jumlahnya disebut di rincian gudang.
Data Gudang: daftarnya menampilkan barang yang boleh; aturan yang dipilih tanpa isi ditolak saat disimpan. Data lama yang kosong ditulis "Belum diisi, menerima semua barang".

## 6. Cara membatalkannya
Lewat: `gudang.ubah`, pilih Semua barang.
Yang dikembalikan: tidak ada, karena penolakan tidak menulis apa pun.

## 7. Cara lama yang ditutup di perubahan yang sama
`warehouse_profile_service.check_storage_rules` (pemeriksa kedua, tanpa pemanggil). Empat pilihan cara membatasi diganti dua: Semua barang, atau Hanya barang tertentu dengan semua kelompoknya sekaligus.

## 8. Angka yang terpengaruh
Baru: `roll_di_luar_aturan` di isi gudang (`GET /api/warehouses/{id}/occupancy`), jumlah roll yang tidak sesuai aturan gudangnya. Hanya dibaca.

## 9. Jalur tidak lancar
Aturan dipasang selagi dokumennya berjalan: yang sudah mulai dihitung, PO yang sebagiannya sudah diterima di sana, dan retur yang sudah di jalan tetap selesai. Pindah gudang yang sudah berangkat memakai keputusan pengawas yang sudah ada.
Ditolak, sebagian, data lama: `tests_mem/test_ATURAN_GUDANG.py`. Dua orang bersamaan dan mati di tengah: tidak ada tulisan baru. Bulan sudah ditutup: tidak berhubungan.

## 10. Yang belum pasti
Keputusan yang diambil dan bisa diubah pemilik:
1. Grade tidak dinilai saat barang dari pemasok, mitra, atau pelanggan datang, karena baru diketahui sesudah dihitung. Barangnya diterima, lalu dipindah ke gudang yang menerima gradenya.
2. Hasil samping makloon ikut barang utamanya; tidak ditolak sendiri.
3. Tidak ada pengecualian. Yang perlu masuk harus lewat perubahan aturan gudangnya.
4. "Jumlah saja, tanpa tag" di profil gudang masih hanya catatan bagi gerbang dan putaway; belum diubah di paket ini.
