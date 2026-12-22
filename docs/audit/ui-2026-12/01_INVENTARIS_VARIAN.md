# Inventaris varian komponen UI: berapa gaya yang sebenarnya ada

> **Digantikan.** Kesimpulan dan sebagian angka di berkas ini dikoreksi oleh [`README.md`](README.md) (analisis ulang
> 22 Des 2026, diukur dari layar). Pakai README sebagai acuan; berkas ini disimpan sebagai riwayat.

**Pertanyaan pemilik (22 Des):** tidak mau mulai ulang. Dari gaya-gaya yang sudah ada, pilih yang paling baik, lalu
seragamkan. Ketidakkonsistenan ada berapa banyak, dan ada berapa gaya yang sebenarnya hidup?

**Cara menghitung:** skrip memindai semua berkas `frontend/src` di `origin/main` `302c3e9f`, kecuali berkas uji.
- Untuk komponen bersama, yang dihitung adalah setiap pemakaian `<Nama…>`.
- Untuk kelas CSS, yang dihitung adalah setiap pemakaian kelasnya.
- Untuk elemen yang digaya sendiri (`<th>`, `<button>`, `<input>`, lencana `<span rounded-full …>`), yang dihitung adalah kombinasi kelas visual yang berbeda: ukuran/warna huruf, latar, bingkai, sudut, jarak dalam.

Skripnya `scratchpad/skrip/inventaris_varian.py`; hasil mentah di `inventaris_varian.json`. Angka bertanda ≈ adalah perkiraan
kasar dari pola teks, jadi dipakai sebagai urutan besaran, bukan angka pasti.

## Ringkasan: hampir setiap jenis sudah punya "pemenang alami"

| Jenis komponen | Cara/gaya yang hidup | Yang paling banyak dipakai (calon standar) | Yang harus dipindah |
|---|---|---|---|
| **Tabel** | **6 cara membangun**. Kepala kolom: **49 gaya kelas** + 2 aturan dasar; ukuran huruf tabel 6 macam (11, 11,5, 12, 12,5, 14 px, `fs-12`); jarak dalam kepala ±10 macam | `.data-table` (138 berkas, 207 tabel) | ±120 berkas `<table>` tanpa `.data-table`; 34 `ResponsiveTable`; 21 `PagedRows`; 4 `OpsRow` |
| **Kartu angka** | **8 komponen/gaya**: `Stat` (55), `MetricRow` (37), `KpiCard` (33), `KPICard` (26), `StockFigures` (8), `.metric-card` (8), `SummaryCard` (7), `MetricCard` (3) | Gaya **`Stat` RFID, sudah dipilih pemilik** (UI-P01) | 7 gaya lain, ±120 pemakaian |
| **Tab** | **7 cara**: `PageTabs` (44), kelas `.tab-button` mentah (38), `FilterChips` (31), `StatusTabs` (7), `role="tablist"` buatan sendiri (7), `HubTabs` (1), Radix `Tabs` (1) | **`PageTabs` dengan gaya tebal `HubTabs`, sudah dipilih pemilik** (UI-P02) | 38 tab mentah, 7 `StatusTabs`, 7 tablist buatan sendiri, 1 Radix |
| **Lencana status** | **12 cara**: `.status-pill` (288), lencana `<span>` buatan sendiri (253 pemakaian dengan **179 gaya berbeda**), `StatusBadge` (156), `Pill` (52), `StatusPill` (32), `Badge` (20), dan 6 lencana khusus domain | `StatusBadge` (komponen) dengan rupa `.status-pill` | 253 lencana buatan sendiri, `Pill`, `StatusPill`, `Badge` |
| **Tombol** | 6 kelas baku + `<Button>` shadcn (19) + **121 gaya tombol buatan sendiri** (138 tombol) | 6 kelas baku: `.secondary-button` 1.009, `.primary-button` 659, `.icon-button` 336, `.link-button` 220, `.danger-button` 54, `.ghost-button` 23. **Sudah cukup seragam.** | 138 tombol buatan sendiri + 19 shadcn |
| **Isian & pilihan** | **12 cara**, termasuk **36 gaya `<input>` buatan sendiri** (131 pemakaian), `<select>` bawaan (12), dan `<input type="date">` bawaan (15) | `KNSelect` (963), `KNDatePicker` (160), `MoneyInput` (124) | `<input>` buatan sendiri, `<select>`/tanggal bawaan, `FilterSelect` (45, disamakan rupa), `SearchInput` (38, disamakan dengan `KNSelect`), `Input` shadcn (5) |
| **Tampilan kosong** | 2 cara | `EmptyState` (55 pemakaian, 40 berkas) | ≈300–450 berkas menulis "Tidak ada…/Belum ada…" sebagai teks polos |
| **Panel / kepala seksi** | **8 cara** | kelas `.section-card` / `.section-head` / `.section-body` (305 berkas) | `SectionCard` (31), `FormSection` (30), `Card` shadcn (12), `RfidHeader` (3); kepala halaman `PageHeader` (46) ditata ulang lewat kerangka (PL-1) |
| **Jendela / laci** | **8 cara**, termasuk **71 berkas** dengan lapisan `fixed inset-0` buatan sendiri | `FormModal` (280), `DetailModal` (70), `ConfirmModal` (36) | 71 lapisan sendiri, `Dialog` (5), `DetailPopup` (4), `SeeAllModal` (4), `DetailDrawer` (1) |
| **Penanda PT / nomor** | 5 cara | `EntityBadge` (57) + `DocNumber` (5) | Larangan dipasang berdampingan; `EntityScopeBanner` (44) dibatasi (PL-1) |
| **Pemberitahuan** | 5 cara | `ErrorNotice` (413) + `toast()` (60) | `alert()`/`confirm()` bawaan peramban (3) |
| **Halaman daftar** | 3 cara | `ListToolbar` (43) | Pilih satu: `PaginationBar` (37) **atau** `KNPager` (24) |

**Kesimpulan untuk pemilik:**
- **Kita tidak mulai ulang.** Di 11 dari 12 jenis, sudah ada satu cara yang dipakai mayoritas. Pekerjaannya adalah memilih rupa terbaik, menjadikannya komponen standar, lalu memindahkan minoritasnya.
- **Tiga jenis yang paling kacau**, jadi perlu dipilih pemilik lebih dulu:
  1. **Lencana status:** 12 cara, 179 gaya buatan sendiri.
  2. **Tabel:** 6 cara, 49 gaya kepala kolom.
  3. **Kartu angka:** 8 gaya. Pilihannya sudah ada, yaitu `Stat` RFID.
- **Tombol sudah relatif seragam.** Hanya sisa ±157 tombol yang digaya sendiri.

## Rincian yang perlu dipilih pemilik

### Tabel: 6 cara membangun, ±50 rupa kepala kolom

| Cara | Pemakaian | Catatan |
|---|---|---|
| `<table className="data-table …">` | 207 tabel / 138 berkas | Kepala kolom `position: sticky`, latar `#FAFBFC` (`styles/components.css:757`) |
| `<table>` mentah tanpa `.data-table` | ±140 tabel / ±120 berkas | Jatuh ke aturan `:where(#root table thead) th` (HURUF BESAR 12 px tebal, `components.css:895`) |
| `ResponsiveTable` | 34 / 31 berkas | Di HP berubah menjadi kartu (`rt-card`). **Satu-satunya yang ramah HP.** |
| `PagedRows` | 21 / 21 berkas | Baris berhalaman (`kn-pager-row`) |
| `OpsRow` (baris kartu gudang) | 4 / 4 berkas | Tanpa kepala kolom (UI-P09) |
| `Table` shadcn | 1 | sisa |

**Kepala kolom:** 1.855 sel `<th>`, dengan 49 kombinasi kelas berbeda. Yang terbanyak:

| Pemakaian | Kombinasi kelas |
|---|---|
| 260 | `px-3 py-2` |
| 88 | `px-2 py-1.5` |
| 53 | `px-2 py-2` |
| 36 | `font-bold px-3 py-2.5` |
| 34 | `font-medium px-4 py-3` |
| 21 | `font-bold px-3 py-2 text-[#6B6B73] text-[10px] tracking-wide uppercase` |

Ukuran huruf di `<table>`: `text-[12px]` 74, `text-[11px]` 25, `text-[11.5px]` 24, `text-fs-12` 17, `text-sm` 11, `text-[12.5px]` 3.

**Usulan standar:**
- Struktur dari `ResponsiveTable`, karena sudah punya mode kartu untuk HP.
- Rupa dari `.data-table`, dengan kepala huruf kalimat (UI-P04), satu ukuran huruf, dan satu kepadatan.
- Pemilik cukup memilih rupa baris dari contoh: kepadatan, garis antarbaris, dan kolom aksi.

### Lencana status: 12 cara

- **Calon standar:** komponen `StatusBadge` (89 berkas), yang sudah punya nada dan ikon.
- **Rupa:** dipilih pemilik dari contoh, yaitu `.status-pill` polos (seperti "Draf" di makloon) atau lencana berikon (seperti "Habis" dan "Aktif").
- **Peta warna status** dibuat satu kali dan dipakai semua lencana (PL-6).

### Kartu angka: sudah dipilih

- Gaya `Stat` dari `features/rfid/rfidShared.jsx:40` (UI-P01) dijadikan `StatCard`.
- `StockFigures` (dua angka stok lokal/grup) tetap komponen khusus, tetapi rupanya disamakan.

### Tab: sudah dipilih

- `PageTabs` dengan gaya tebal hub (UI-P02).
- `FilterChips` (saringan berbentuk lencana, 26 berkas) adalah pola berbeda, yaitu saringan, bukan pindah halaman. **Pemilik perlu memutuskan** apakah tetap dipakai, dengan rupa disamakan, atau dilebur ke tab.

## Langkah berikutnya yang diusulkan

1. **Galeri visual untuk memilih.** Satu halaman berisi tangkapan layar setiap varian per jenis, diambil dari layar aplikasi yang memakainya, lengkap dengan jumlah pemakaian. Pemilik cukup menandai pemenangnya.
2. Pemenang dijadikan komponen standar, dengan rupa mengikuti token baru (PL-3).
3. Pindahkan minoritas per jenis. Urutannya: lencana, tabel, kartu, tab, isian, jendela, tampilan kosong.
4. Pasang gerbang otomatis yang menolak varian baru (PL-0), lalu jalankan sapuan layar untuk memastikan angkanya turun.
