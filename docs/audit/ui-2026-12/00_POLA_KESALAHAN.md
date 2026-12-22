# Pola kesalahan UI KNHOST (dari 13 masukan pemilik, 22 Des 2026)

> **Digantikan.** Kesimpulan dan sebagian angka di berkas ini dikoreksi oleh [`README.md`](README.md) (analisis ulang
> 22 Des 2026, diukur dari layar). Pakai README sebagai acuan; berkas ini disimpan sebagai riwayat.

**Tujuan pemilik:** mencari *pola* penyebab kesalahan, bukan menambal satu per satu. Setiap pola di bawah punya:
- daftar masukan yang dijelaskannya;
- luasnya di seluruh kode (diukur di `origin/main` `302c3e9f`);
- tempat perbaikan total;
- cara mendeteksinya saat semua halaman dan tab disapu nanti.

Bukti per masukan (gambar, letak kode) ada di `../metodologi/KONTEKS_AUDIT_KNHOST.md`, butir UI-P01 sampai UI-P13. Angka
di bawah adalah hitungan kode. Hitungan per layar baru didapat sesudah sapuan navigasi.

## Ringkasan

| Pola | Inti | Masukan yang dijelaskan | Perbaikan total di |
|---|---|---|---|
| **PL-1** | Tidak ada kerangka halaman tunggal | P03a–c, P05a–c, P07, P10, P13c–e | **1 tempat** (kerangka) + hapus duplikat di ±45 layar |
| **PL-2** | Komponen bersama ada, tetapi tidak diwajibkan: tiap layar merakit sendiri | P01, P02, P03e–f, P05d–f, P06, P09a/c, P11a, P13a–b | **7 komponen baku**, lalu pindahkan ±600 tempat |
| **PL-3** | Token desain dilewati | P02b, P04, P11b | **1 berkas token** + ganti nilai bebas (ribuan tempat, bisa semi-otomatis) |
| **PL-4** | Gaya global bergantung wadah dan ditimpa per tempat | P05e, P08a, P09b, P10, P12a, P13a | **CSS dasar** (beberapa aturan) + larangan timpaan |
| **PL-5** | Fitur setengah jadi: nama menjanjikan lebih dari isinya | P07, P08c–d, P11c, P12b–d | **Keputusan pemilik** per fitur, lalu lengkapi atau ganti nama |
| **PL-6** | Isi dan peran tidak menentukan tampilan | P08e, P09d, P12b, P13b/g | **Aturan tampil** di komponen baku + menu per izin |
| **PL-0** | Akar proses: tidak ada gerbang mutu visual | semua | **Gerbang otomatis** + sapuan berkala |

## PL-1 · Tidak ada kerangka halaman tunggal

**Gejala:**
- Judul tampil dua atau tiga kali dengan nama berbeda.
- Tab hub ada di atas judul pada satu layar dan di bawah judul pada layar lain.
- Ada layar tanpa kepala halaman.
- Pita "Angka untuk PT" muncul di layar yang tidak berisi angka.
- Bilah atas terlalu padat, sehingga judul dan remah roti terpotong atau tertimpa.

**Sebab teknis:**
- **Judul punya tiga sumber:** judul bilah atas dari `config/navMeta.js` (217 judul), label tab dari `config/hubTabs.js`, dan kepala halaman dari `PageHeader` yang ditulis tangan di 45 layar.
- **Urutan tab dan judul tidak tetap.** `AppViewRouter.jsx:143` merender `HubTabs` *sebelum* layar (38 hub), lalu layar merender judulnya sendiri.
- **Pita PT dipakai tanpa aturan.** `EntityScopeBanner` ada di 37 berkas: 21 keuangan, sisanya di luar keuangan (insentif 4, HR 3, pembelian 2, CRM 2, tugas 1, penjualan 1, kas kecil 1).
- **Remah roti mengorbankan bagian penting.** Nama PT diberi `flex-shrink: 0` (`styles/layout.css:330–337`), sehingga nama tab yang dipotong.

**Perbaikan total:**
1. Satu komponen kerangka halaman, yang menetapkan:
   - judul ditulis sekali, dengan satu sumber (`navMeta`);
   - posisi tab tetap: tab hub lalu tab tingkat dua dengan rupa berbeda;
   - slot tombol utama;
   - slot bilah saring;
   - slot isi.
2. `PageHeader` di 45 layar diganti atau dihapus.
3. Pita PT hanya untuk layar uang/laporan (whitelist).
4. Bilah atas dirampingkan (pindahkan pemilih dan tombol), dan PT dikeluarkan dari remah roti.

**Deteksi saat sapuan:**
- hitung judul yang tampil per layar (harus 1);
- posisi tab terhadap judul;
- pita PT di layar tanpa angka uang;
- teks bilah atas yang terpotong (`scrollWidth > clientWidth`).

## PL-2 · Komponen bersama ada, tetapi tidak diwajibkan

**Gejala:** kartu angka, tab, tabel, lencana status, penanda PT, bilah saring, dan tampilan kosong tampil berbeda di setiap layar.

**Sebab teknis (hitungan kode):**

| Unsur | Cara yang hidup berdampingan |
|---|---|
| Kartu angka | `.metric-card` (12 berkas) + `MetricRow` + **19 komponen lokal** (`Stat`, `StatCard`, `KPICard`, …) |
| Tab | `HubTabs`, `PageTabs` (43), `StatusTabs` (7), kelas `tab-button` mentah (28) |
| Tabel | `<table>` dirakit sendiri di **257 berkas**; `ResponsiveTable` hanya 31; `.data-table` 138; `OpsRow` (baris kartu) 4 |
| Lencana status | **lima cara**: `.status-pill` (171), `StatusBadge` (89), `StatusPill` (27), `Pill` (19), `Badge` (6) |
| Penanda PT | `EntityBadge` (52) dan lencana kode di `DocNumber`; keduanya kadang dipasang berdampingan |
| Bilah saring | `SearchInput` (abu tanpa bingkai) vs `KNSelect` (putih berbingkai); **62 dari 971** `KNSelect` ditimpa gayanya |
| Tampilan kosong | `EmptyState` dipakai 40 berkas, sedangkan **±324 berkas** menulis "Tidak ada…/Belum ada…" sebagai teks polos |

**Perbaikan total:**
1. Tetapkan **tujuh komponen baku**: `StatCard`, `DataTable` (jenis sel: kode, PT, status, angka+satuan, tanggal, aksi), `StatusBadge` (satu peta warna), `EntityTag`, `Tabs` (dua tingkat), `FilterBar`, dan `EmptyState`.
2. Pindahkan semua pemakaian, per gelombang.
3. Komponen lama dihapus sesudah pemakainya nol.

**Deteksi saat sapuan:**
- per layar, catat komponen yang dipakai (testid/kelas);
- tabel tanpa kepala kolom;
- kolom yang tidak sejajar antarbaris;
- lebih dari satu penanda PT per baris.

## PL-3 · Token desain dilewati

**Gejala:**
- latar bergradasi dan tiga lapis latar dalam satu layar;
- HURUF BESAR di label;
- ukuran huruf campur aduk;
- warna tab tidak aktif jatuh menjadi hitam.

**Sebab teknis:**
- `styles/tokens.css` ada, tetapi kode menulis nilai bebas:
  - **769 warna heksa berbeda**, dan **13.780 kali** heksa ditulis langsung di `className`;
  - 21 ukuran huruf `text-[Npx]`;
  - `uppercase` di **409 berkas**;
  - 11 gradasi, termasuk latar aplikasi (`styles/layout.css:1–7`).
- **±12 token dipakai tetapi tidak pernah didefinisikan**, dengan 96 pemakaian (di luar token runtime Radix). Contohnya `--text-muted`, `--text`, `--ink-2`, `--bg-subtle`, `--control-h-sm`, `--lh-12…16`, `--touch-primary`. Warna dan ukurannya jatuh ke nilai bawaan peramban.

**Perbaikan total:**
1. Susun **token baru mengikuti prinsip UI Claude** (UI-P04):
   - latar polos netral;
   - satu warna aksen;
   - 4–5 ukuran huruf, 2 ketebalan;
   - label huruf kalimat;
   - garis tipis.
2. Definisikan semua token yang hilang.
3. Ganti nilai bebas ke token secara semi-otomatis, dengan peta "heksa lama → token".
4. Hapus `uppercase` dari label.

**Deteksi:** sebagian besar bisa dari kode (pindai statis). Di layar: warna latar, dan jumlah ukuran huruf per layar.

## PL-4 · Gaya global bergantung wadah dan ditimpa per tempat

**Gejala:** kartu selebar layar, tab dua baris, kolom bergeser, teks tumpang tindih, nama terpotong di tengah kata.

**Sebab teknis:**

| Aturan | Akibat |
|---|---|
| `.metric-card { width: 100% }` (`components.css:206`) | Di wadah *flex*, setiap kartu selebar layar (Penjualan Saya) |
| `.tab-bar { flex-wrap: wrap }` (`components.css:494`) | Tab membungkus jadi dua baris (Pusat Persetujuan) |
| Dua aturan dasar kepala tabel bertumpuk (`components.css:757` dan `:895`) + 59 `<th>` yang digaya ulang | Kepala kolom berbeda antartabel |
| Setiap baris `OpsRow` adalah kisi sendiri dengan kolom `auto` (`features/wms/opsList.css:45`) | Kolom tidak sejajar antarbaris |
| **77 kolom ber-px terkunci** `grid-cols-[NNNpx…]`, misalnya 380 px di Jejak Dokumen | Isi tumpang tindih |
| 62 timpaan `!` di `KNSelect` | Kotak pilihan berbeda tinggi dan warna |
| 639 `truncate` | Banyak teks terpotong tanpa jalan melihat lengkapnya |

**Perbaikan total:**
1. Komponen baku mengatur tata letaknya sendiri, tidak bergantung wadah.
2. Larang `!`-override dan kolom px terkunci di layar.
3. Bilah tab tidak membungkus; yang tidak muat digulir dengan penanda, atau pindah ke daftar samping.
4. Daftar baris memakai satu kisi bersama.

**Deteksi saat sapuan (otomatis, di 360/768/1366 px):**
- elemen yang meluap atau terpotong;
- kotak yang saling tumpang tindih;
- bilah tab lebih dari satu baris;
- kolom tidak sejajar.

## PL-5 · Fitur setengah jadi: nama menjanjikan lebih dari isinya

**Gejala:**
- **Picking & Trip:** tidak ada dokumen trip; `/trip/*` hanya menghitung.
- **Cetak PDF & Label:** yang ada hanya label roll.
- **Pusat Persetujuan:** 7 dari 8 keputusan diputus di layar lain, dan ringkasan memakai kamus jenis berbeda dari tab. Hanya "Retur" yang sama.
- **Jejak Dokumen:** hanya 20 dokumen terbaru, tanpa jumlah total, halaman, atau saringan.
- **Nomor internal tampil sebagai nomor dokumen:** `pyp_…`, `PICK-…`.
- **Tab bukan antrean diselipkan di antara tab antrean:** "Matriks divisi".
- **Layar dengan sedikit isi:** satu panel kecil di pojok, sisa layar kosong.

**Sebab:**
- Fitur dirilis per langkah teknis, sedangkan nama menu dan tab ditulis untuk tujuan akhir.
- Tidak ada pola untuk layar berisi sedikit konten, maupun untuk daftar kerja (halaman + jumlah + saringan).

**Perbaikan total:**
1. Daftar **"nama vs isi" untuk setiap menu dan tab**, dari sapuan.
2. Per butir, keputusan pemilik: lengkapi fiturnya, atau ganti namanya.
3. Pola baku "layar satu tindakan" dan "daftar kerja".
4. Seri nomor bisnis untuk semua jenis dokumen yang tampil ke pengguna.

**Deteksi saat sapuan:**
- layar dengan area kosong di atas ambang (misalnya >60% tinggi layar tanpa isi);
- tab yang isinya hanya satu panel;
- id internal (pola `xxx_[0-9a-f]{8,}`) yang tampil sebagai teks.

## PL-6 · Isi dan peran tidak menentukan tampilan

**Gejala:**
- sembilan kartu bernilai 0 memenuhi setengah layar;
- tab berangka 0 sama mencoloknya dengan tab yang berisi;
- menu "Penjualan Saya" tampil untuk Admin, yang tidak punya penjualan sendiri;
- batang kemajuan oranye 100% untuk pesanan batal;
- "Nilai disembunyikan" diulang di setiap baris.

**Sebab:**
- Komponen tidak punya aturan tampil untuk keadaan nol atau tersembunyi.
- Menu "saya" tidak dikaitkan ke peran yang memegang datanya.
- Warna tidak diambil dari satu peta status.

**Perbaikan total:**
1. Aturan di komponen baku: kartu/tab nol diredupkan atau diringkas, dan keterangan "disembunyikan" ditaruh sekali di kepala daftar.
2. Satu peta warna status.
3. Menu "saya" hanya tampil untuk peran yang memegang datanya, atau diberi pilihan "lihat sebagai". **Butuh keputusan pemilik.**

**Deteksi saat sapuan:** layar yang semua angkanya 0; menu yang tampil untuk peran tanpa data atau tanpa izin aksi.

## PL-0 · Akar proses: tidak ada gerbang mutu visual

**Gejala:** pola PL-1 sampai PL-6 terus bertambah walau standar sudah ditulis.

**Sebab:**
- Standar UI sudah ditulis (`docs/KN_08_UI_UX_STANDARDS.md`, `docs/blueprint/04_POLA_UI.md`, `docs/KN_37_STANDAR_UI_GUDANG.md`), tetapi **tidak ditegakkan otomatis**.
- Perubahan diterima lewat uji fungsi (Playwright memakai testid) tanpa:
  - pemeriksaan visual;
  - uji di beberapa lebar layar;
  - pemeriksaan "komponen baku dipakai".
- Setiap fitur menambah varian baru.

**Perbaikan total:**
1. Gerbang otomatis bertahap (ratchet: jumlah pelanggaran hanya boleh turun). Gerbang ini menolak:
   - heksa, ukuran huruf bebas, dan `uppercase` baru;
   - `<table>` mentah baru;
   - kartu angka, lencana, atau tab lokal baru;
   - `!`-override;
   - kolom px terkunci;
   - `var(--…)` tanpa definisi.
2. Sapuan visual otomatis di setiap gelombang (bagian berikut).

## Urutan perbaikan (usulan)

Urutan ini disusun supaya satu perbaikan memperbaiki sebanyak mungkin layar sekaligus.

1. **PL-3 token + PL-0 gerbang.** Dasar semua yang lain; mencegah varian baru sejak awal.
2. **PL-1 kerangka halaman.** Satu komponen yang mengubah semua layar.
3. **PL-2 komponen baku dan PL-4 CSS dasar.** Bangun ketujuh komponen dengan tata letak yang benar, lalu pindahkan per gelombang, dimulai dari layar yang paling sering dipakai.
4. **PL-6 aturan tampil**, ikut masuk ke komponen baku.
5. **PL-5 fitur setengah jadi**, sesudah keputusan pemilik per butir.

## Rencana sapuan semua halaman dan tab (langkah berikutnya)

1. **Daftar layar dari kode:**
   - semua view di `navMeta` (217);
   - semua tab di `hubTabs` (38 hub);
   - tab tingkat dua di dalam layar (`PageTabs` / `StatusTabs`).
2. **Jalankan per peran:** Admin, Manajer, Finance, Admin Sales, Sales, Admin Gudang, dan Gudang. Masing-masing di tiga lebar layar (360, 768, 1366 px), dengan data acuan.
3. **Per layar dan tab:**
   - simpan tangkapan;
   - jalankan detektor otomatis untuk PL-1, PL-2, PL-4, PL-5, dan PL-6 di atas, ditambah axe-core (aksesibilitas);
   - tulis hasilnya sebagai satu baris matriks: layar × pola.
4. **Hasil sapuan:** matriks cakupan (berapa layar kena tiap pola) dan daftar butir khusus yang bukan pola.
5. **Perbaikan per pola, bukan per layar.** Sesudah setiap gelombang, sapuan diulang dan angkanya harus turun.
