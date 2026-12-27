# Kartu pekerjaan: <nama pekerjaan dalam kata sehari-hari>

> Disalin ke `docs/kartu/<id-pekerjaan>.md` **sebelum** menulis kode. Wajib bila perubahan menambah tombol simpan, layar isian, alamat simpan, tugas otomatis,
> kartu Tanya KN, impor, atau angka baru. Pemeriksa menolak kartu yang bagiannya hilang atau masih berisi `(isi)`. Satu kartu paling banyak satu layar.

## 1. Pekerjaannya
id: (isi, `objek.kerja` dari buku daftar)
Kejadian usahanya: (isi, satu kalimat; bukan nama layar)

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari (isi)`
Yang ditemukan dan mengapa bukan pekerjaan yang sama: (isi)

## 3. Pintu resminya
Fungsi di server: (isi, `services/x.py:fungsi`)
Layar yang mengisi formulirnya: (isi)

## 4. Siapa lagi yang memanggil
Komputer, HP, alat pindai, Pusat Persetujuan, lonceng, Tanya KN, impor, tugas otomatis: (isi, atau "tidak ada" per alat)

## 5. Yang ikut berubah
Dokumen, stok, uang, jurnal, kabar ke orang, dan cetakan yang bergantung: (isi, masing-masing: ikut berubah / ikut batal / menahan)

## 6. Cara membatalkannya
Lewat: (isi, id pekerjaan pembatalan; atau alasan mengapa tidak perlu)
Yang dikembalikan: (isi, daftar yang sama dengan yang ditulis saat maju)

## 7. Cara lama yang ditutup di perubahan yang sama
Alamat, tombol, dan layar yang dihapus: (isi; bila tidak ada cara lama, tulis "tidak ada" dan bukti pencariannya)

## 8. Angka yang terpengaruh
Nama angka dari `scripts/guardrails/data/satu_pintu/angka.json` dan uji bandingnya: (isi)

## 9. Jalur tidak lancar
Dibatalkan, ditolak, baru sebagian, diubah belakangan, dua orang bersamaan, mati di tengah, data lama, bulan sudah ditutup: (isi, satu baris masing-masing atau nama ujinya)

## 10. Yang belum pasti
Tebakan yang perlu keputusan pemilik: (isi, atau "tidak ada")
