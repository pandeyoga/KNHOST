# Catatan tampilan dari pemilik, 28 Desember 2026

> Ditampung dulu, belum ada yang diubah. Versi yang dilihat pemilik: versi terpasang di server (tampilan Arah A), data hampir kosong. Pemilik masih mengirim catatan.

| No | Layar | Kata pemilik | Yang terlihat | Dugaan sumber |
|---|---|---|---|---|
| T-01 | Beranda, kotak "Sales teratas bulan ini" dan "Tagihan lewat tempo per sales" | "jika sales ada banyak apakah komposisinya akan berubah dan menjadi tidak rapih?" | Dua kotak berdampingan tingginya berbeda; kepala kotaknya juga beda tinggi karena satu punya tanda tanya | Kisi dua kolom memakai `items-start`; tinggi mengikuti isi masing-masing (`AdminHome.jsx`). Diuji 28 Des: server membatasi keduanya 5 baris, jadi tidak memanjang; tetapi 5 sales dengan 2 yang telat meninggalkan lubang 145 piksel, dan pada jumlah sama pun tabelnya tidak sejajar 7 piksel |
| T-02 | Pusat Persetujuan, daftar jenis di kiri | "tidak ada stylenya flat kosong, jelek" | Daftar menempel di latar abu-abu tanpa kartu, semua angka 0 sama rata | `ApprovalTypeList` tidak punya bingkai |
| T-03 | Kotak Kerja, semua tab | "tidak konsisten" | Kosongnya empat bentuk: melayang di latar tanpa kartu (Giliran saya, Saya minta), tabel berbaris (Tim saya), melayang dengan tombol (Kanal), tabel dengan teks abu kecil (Pantau pesanan). Batang alat kosong yang hanya berisi satu tombol | `EmptyState` dipakai di luar kartu; `ResponsiveTable` punya bentuk kosong sendiri |
| T-04 | Tanya KN, kotak pertanyaan | "terpotong" | Kotak isian terpotong di bawah pada layar setinggi kira-kira 900 piksel; halamannya ikut bergulir | Hanya terjadi di tab Laporan, yang daftar kirinya panjang; di tab Peringatan kotaknya utuh. Jadi daftar kiri yang mendorong tinggi `tanya-layout` melewati batasnya |
| T-05 | Tanya KN, daftar laporan di kiri | "flat dengan latar" | Warna panelnya hampir sama dengan latar halaman | Panel kiri memakai warna latar, bukan warna kartu |
| T-06 | Tanya KN, tab Tindakan | "tidak ada style" | Satu kalimat abu kecil di kotak putih yang besar | Kosongnya teks biasa, bukan bentuk kosong bersama |
| T-07 | Tanya KN, tab Peringatan | "buruk" | Panel kiri setinggi layar hampir kosong; judul huruf besar biru, tombol kecil bulat, dan teks abu yang menjorok sendiri; tidak satu pun sama dengan panel lain | Panel kiri digambar tersendiri di tiap tab |

Ditemukan sendiri di foto yang sama: judul berulang ("Kotak Kerja > Kotak Kerja", "Tanya KN > Tanya KN"), dan letak tab berbeda (menempel di kepala putih di Pusat Persetujuan, di latar abu-abu di Kotak Kerja dan Tanya KN).
