# KOMPONEN — katalog tampilan baku (kontrak untuk semua layar)

Berlaku untuk semua unit yang menyentuh layar. Dasar: rancangan yang disetujui (`unduhan/rencana-tampilan`, `unduhan/rencana-hp`)
dan `docs/blueprint/04_POLA_UI.md`. **Satu jenis = satu berkas** di `frontend/src/components/`; layar memakainya, tidak
menyalinnya. Bila sebuah komponen kurang, tambahkan prop di berkasnya (jangan membuat kembaran) dan tulis di laporan unit.
Komponen yang sama melayani komputer dan HP — tidak perlu cabang `if (hp)` untuk hal di bawah ini.

## 0. Aturan singkat
- Satu tombol **utama** per layar. Tebal hanya untuk judul, nomor dokumen, dan angka utama.
- Tabel satu baris teks; **klik baris = jendela rincian yang sama**, di mana pun dokumen itu muncul.
- Saringan = dropdown di bilah daftar; bukan deret chip atau tab.
- Judul layar ditulis kerangka (bilah atas / kepala HP). Layar tidak menulis judul yang sama lagi; `PageHeader` menyembunyikan judul kembar.
- Tidak ada tombol muat ulang di bilah atas: data disegarkan sendiri, atau dengan menekan menu yang sedang aktif.
- Kalimat biasa ("Buat pesanan"), bukan HURUF BESAR atau Huruf Besar Tiap Kata. Huruf paling kecil 12 px.
- Dilarang di layar: `<table>`, `<select>`, `<input type="date">`, tombol/pop-up berwarna buatan sendiri, warna hex. Dijaga
  `scripts/guardrails/verify_ui_baku.py`: jumlah lama dicatat per berkas dan hanya boleh **turun**.

## 1. Tombol — `Button`, `IconButton`
```jsx
import Button, { IconButton } from "@/components/Button";
<Button jenis="utama" icon={Plus} onClick={buat} testId="so-buat">Buat pesanan</Button>
<Button onClick={batal}>Batal</Button>                       {/* biasa = bawaan */}
<Button jenis="bahaya" onClick={hapus}>Batalkan pesanan</Button>
<Button jenis="teks" kecil onClick={lihat}>Lihat semua</Button>
<IconButton icon={Printer} label="Cetak" onClick={cetak} />
```
`utama` biru, satu per layar · `biasa` putih bergaris · `bahaya` hanya untuk membatalkan/menghapus · `teks` tautan kecil.
`kecil` di dalam baris tabel/kartu · `sibuk={menyimpan}` mengunci + ikon berputar. Di HP tingginya otomatis ≥ 44 px.
Kelas `primary-button` / `secondary-button` / `danger-button` / `ghost-button` = rupa yang sama untuk kode lama.

## 2. Tabel — `ResponsiveTable`
```jsx
<ResponsiveTable testId="retur" rows={baris} rowKey="id" what="retur"
  loading={memuat} error={galat} onRetry={muatUlang} filtered={adaSaringan} onReset={hapusSaringan}
  empty="Belum ada retur." onRowClick={bukaRincian} activeKey={terbuka?.id}
  columns={[
    { key: "number", header: "Nomor", render: (r) => <b className="text-kn-action">{r.number}</b>, mobile: "subtitle" },
    { key: "customer_name", header: "Pelanggan", mobile: "title" },
    { key: "total", header: "Nilai", align: "right", render: (r) => formatCurrency(r.total), mobile: "amount" },
    { key: "status", header: "Status", render: (r) => <StatusBadge domain="sales_return" status={r.status} />, mobile: "badge" },
    { key: "created_at", header: "Tanggal", render: (r) => formatDate(r.created_at), priority: 1 },
  ]}
  footer={<PaginationBar … />} />
```
- Kepala tabel selalu ada; memuat/kosong/saringan kosong/galat sudah ditangani — jangan menulis "Memuat…" sendiri.
- `empty` = satu teks. Kalimat pertamanya ditebalkan, sisanya menjadi penjelasan. Boleh juga `{ title, text, actionLabel, onAction }`. Tombol buat yang ada di
  bilah atau kepala layar itu ikut tampil di bawah kalimatnya tanpa ditulis lagi (`aksiKosong={false}` bila tidak diinginkan). Jangan menyembunyikan bilah atau
  tabel saat datanya kosong.
- **Halaman otomatis:** daftar yang dimuat semua dan lebih dari 25 baris dibagi halaman sendiri, kecuali `footer` sudah berisi pager. Unduhan, jumlah, dan pilihan tetap
  memakai semua baris. Tulis `halaman={false}` hanya untuk: pager di luar tabel, laporan berlajur, dan daftar bertingkat. Daftar bercentang: `terpilih={(r) => …}`
  supaya "3 dipilih, 2 di halaman lain" tertulis. Tabel isian dan cetakan tidak dibagi.
- Baris yang membuka rincian: nomor atau namanya otomatis biru; jangan memberi tanda sendiri.
- Kolom angka **wajib** `align: "right"`. Satu sel satu baris; keterangan panjang `wrap: true` (paling banyak satu kolom).
- Sel paling lebar 260 px, sisanya "…" dan teks utuh saat disorot. Kolom yang boleh lebih sempit/lebar: `lebar: 210` (px). Di kartu HP kolom keterangan yang perlu terbaca utuh (alasan, pesan galat): `mobileWrap: true` = selebar baris dan turun baris.
- Usahakan muat 1.094 px (layar 1366 dengan bilah sisi): gabungkan kolom yang jarang berisi, jangan mengandalkan geser samping.
- Tabel yang tetap lebih lebar dari tempatnya (tablet, 1366) menyesuaikan diri (`useKolomMuat`): teks dirapatkan, lalu kolom kurang
  penting dilipat dan namanya disebut di atas tabel ("Kolom dilipat: … Tampilkan semua"), lalu teks turun baris, baru kemudian digeser dengan tanda. Yang dilipat
  lebih dulu: `mobile: "hidden"`, lalu `priority` terbesar. Kolom pertama, `title`/`amount`/`badge`, status, isian, dan Aksi tidak pernah
  dilipat; kolom lain yang wajib tampak: `tetap: true`. Tulis `priority` supaya urutannya bukan tebakan.
- HP: `title` + `amount` di baris pertama, `subtitle` + `badge` di baris kedua; sisanya `field` (urut `priority`) atau `hidden`.
- Tombol per baris: `actions={(r) => …}`, paling banyak dua, `kecil`. Aksi lain ada di jendela rincian.
- Lebih dari dua aksi: satu `Button kecil` + `RowMenu label testId items=[{key,label,icon?,onClick,bahaya?,disabled?,title?}]` (titik tiga);
  `title` pada butir mati = alasannya, tertulis di bawah nama butir. `teks="…"` = pemicu bertulisan untuk bilah atas.
- Daftar bertingkat (bagan akun, struktur organisasi): `useTreeRows(rows,{idOf,parentOf})` + `TreeCell` di kolom pertama.
- Laporan berlajur (laba rugi, neraca, arus kas): `features/finance/ReportTable`; baris jurnal: `features/finance/TabelJurnal`.
- Tabel lebar bergulir di dalam wadahnya sendiri; jangan memberi `min-w-[…]` pada halaman.

## 3. Kartu angka — `MetricRow`
```jsx
<MetricRow testId="so-angka" items={[
  { label: "Menunggu disahkan", value: 12, hint: "Rp 340 jt", icon: Clock, onClick: () => setTahap("reserved"), active: tahap === "reserved" }]} />
```
Paling banyak **4** kartu, isinya hal yang perlu dikerjakan, dan diklik = menyaring daftar. Bukan hiasan.

## 4. Isian
| Kebutuhan | Pakai | Catatan |
|---|---|---|
| Pilih satu | `KNSelect value onValueChange options=[{value,label}]` | 6 pilihan atau lebih otomatis bisa dicari |
| Pilih banyak + cari | `KNMultiSelect value=[{value,label}] onChange options onSearch semua="Semua kota"` | saringan dengan banyak pilihan (pelanggan, barang, kota) |
| Pilih saringan | `FilterSelect options=[{key,label,count}] onChange ariaLabel` | di dalam `ListToolbar`; lini barang = `LineFilter` |
| Cari di daftar | `SearchInput value onChange(teks) placeholder testId` | isian cari di dalam form tidak dihitung "sudah diisi" |
| Tanggal / bulan / jam | `KNDatePicker` · `KNMonthPicker` · `KNTimePicker` · `KNDateTimePicker` | nilai `YYYY-MM-DD`; `KNDatePicker tanpaHari` untuk isian sempit |
| Rentang tanggal | `DateRangeFilter start end onChange({start,end}) testId` | dua `KNDatePicker` yang saling membatasi; di dalam `ListToolbar` |
| Rupiah | `MoneyInput value onChange(teksKanonik)` | "3.374.122,50" terbaca benar |
| Jumlah berdesimal | `DecimalInput` | meter/yard/kg/persen; "1.400,5" = 1400,5, hasil baca yang bisa dua arti ditulis di bawah isian; nilai awal dari angka → `teksBaku(n)`, hitungan dari ketikan → `parseDecimal` |
| Angka tampil | `formatQty`, `formatPct`, `formatDecimal` | "233,37 yard", "0,8%"; `toFixed` dan angka mentah di teks dilarang pemeriksa (`verify_isian_angka.py`) |
| Kirim lalu tutup | `useKirim`, `tutupBilaBerhasil` | jendela tertutup hanya bila berhasil; galat tampil di dalamnya (`verify_jendela_aman.py`) |
| Alasan tombol mati | `AlasanTombolMati` | tulisan di bawah tombol; `title` tidak terbaca di HP |
| Pemilik barang (PT) untuk orang gudang | `usePemilikBarang()` + `<PemilikBarang pemilik testId>` | tampil hanya bila akunnya bekerja per gudang dan PT-nya lebih dari satu; kirim `...pemilik.isian()` |
| Saringan pekerjaan gudang | `useSaringanKerja("kirim" / "masuk")` + `<SaringanKerja kerja>` · `SaringanRoll` | disaring server; sama di komputer dan HP; pasang `params={{ ...kerja.param }}` |
| Teks | `<input className="field">`, `<textarea className="textarea">` | selalu dengan `<label>` |
Tinggi 36 px (HP 44 px, huruf 16 px) datang dari kelasnya; jangan menulis tinggi atau warna tepi sendiri.

## 5. Bilah daftar & halaman — `ListToolbar`, `PaginationBar`
```jsx
<ListToolbar testId="so-bilah" count={`${total} pesanan, ${formatCurrency(nilai)}`}
  actions={<Button jenis="utama" icon={Plus} onClick={buat}>Buat pesanan</Button>}>
  <SearchInput … /> <FilterSelect … />
</ListToolbar>
<PaginationBar {...propHalaman(h)} label="pesanan" testId="so-halaman" exportConfig={…} />   {/* h = usePagedList(…) */}
```
Urutan tetap: cari → saringan → jumlah … → tombol utama. Halaman & pencarian dikerjakan server (`usePagedList`).
Unduh ada di satu tempat saja: di `PaginationBar` (`exportConfig={{ filename, columns }}`, wajib, dijaga `verify_list_export.py`);
daftar tanpa halaman memakai `ExportMenu` di `actions`. Penjelasan panjang = `<HelpTip text="…" />` di `actions`, bukan paragraf atau kotak berwarna.

**Satu daftar = satu kartu** (28 Des, INV-UI-19): saringan, isian, tombol, dan judul daftar tidak pernah tampil langsung di latar halaman.
- Daftar berjudul (dua tabel di satu layar): `<ListToolbar judul="Tagihan insentif antar-PT" …>`, langsung di atas tabelnya; jangan menulis judul sendiri di atas tabel.
- Isi yang bukan daftar: `Kotak` (berjudul, `kanan` = isian kecil) atau `Bagian`. Penjelasan lebih dari dua baris masuk `HelpTip` di judulnya.
- Tombol yang hanya membawa ke menu lain tidak dipasang, kecuali orang di layar ini membutuhkannya untuk menyelesaikan pekerjaannya.

## 6. Tab — `PageTabs`
`<PageTabs value={tab} onChange={setTab} tabs={[{ key, label, count }]} aksi={<Button …/>} testId="…" />` — hanya untuk **isi yang berbeda** di
satu layar (Daftar · Analitik). Status dokumen adalah saringan (butir 5), bukan tab.
- Satu aturan (U09, INV-UI-14): di layar tanpa tab menu, tabnya otomatis mengisi bilah putih paling atas; di layar yang sudah punya tab menu ia menjadi
  kepala kartu isinya; di jendela dan di dalam kartu ia tampil di tempatnya. Jangan mengatur letaknya sendiri. Paling banyak dua tingkat, tujuh tab.
- Letakkan `PageTabs` tepat sebelum bilah daftar atau kartu isinya, sesudah kartu angka. Tombol yang berlaku untuk semua tab: `aksi`; yang hanya untuk satu
  tab: bilah daftarnya. Pil bulat (`FilterChips`) tidak pernah memindah isi.

## 6b. Rincian selebar halaman — `KepalaKartu`, `DaftarRincian`, `KolomPasangan`
Susunan yang disetujui pemilik untuk Produk & Varian (U12) dan layar lain yang sejenis. Contoh jadi: `features/catalog/ArtikelRincian.jsx`.
- `<KepalaKartu gambar onBack backLabel title badges kode ket angka={[{ nama, nilai, ket, awas }]} aksi tabs />` (`DetailParts.jsx`): nama, angka pokok, tombol, dan tabnya satu kartu.
  Tabnya `<PageTabs className="kn-tab-kepala" …/>`. Paling banyak empat angka; nama lebih dari dua baris dilipat dengan tombol "Nama lengkap"; tombol jarang masuk `RowMenu teks="Lainnya" sempit`.
- `<DaftarRincian daftar rincian buka onTutup judul labelKembali />`: daftar di kiri, rincian di kanan yang tetap terlihat selama daftarnya digulir; di layar sempit
  bergantian dengan jalan kembali. Isi rincian: `Blok` (bagian bergaris), `AngkaSebaris`, `Pasangan`, semuanya di `Kotak.jsx`.
- `<KolomPasangan kolom={[{ judul, ikon, isi: [{ nama, nilai }] }]}>kaki</KolomPasangan>`: dua atau tiga kelompok keterangan yang barisnya sejajar, dalam satu kartu.
- Yang belum diisi ditulis "Belum diisi" beserta tombol mengisinya; yang tidak boleh dilihat tidak digambar.
- Daftar yang diurutkan dari judul kolomnya: `ResponsiveTable urut={{ kunci, naik, ubah }}` dan kolom `bisaUrut: true`.

## 7. Status — `StatusBadge` + `utils/statusVocab.js`
`<StatusBadge domain="sales_order" status={o.stage} />`. Lima warna: abu belum mulai · biru berjalan · hijau beres · oranye perlu
perhatian · merah batal/ditolak. Label dan warna **hanya** dari `statusVocab.js`; ranah baru (`DOMAIN_LABELS`, `DOMAIN_TONE`)
ditambahkan di sana. Satu lencana per baris; alasan ("menunggu stok") = teks di sampingnya (oranye bila perlu perhatian), bukan
lencana kedua. Di tabel pesanan, status bayar ditulis sebagai teks: `<PaymentBadge order={o} teks />`.

## 8. Kosong, galat, berhasil
- Di luar tabel: `<EmptyState title="Belum ada retur." text="Retur dibuat dari pesanan yang sudah dikirim." actionLabel="Buat retur" onAction={buat} />` — sebab + **satu** tombol.
  Bentuknya sama dengan di tabel; di luar kartu ia menggambar kartunya sendiri. `compact` untuk pemilih dan kotak kecil. Jangan menulis "Belum ada …" di `<p>`.
- Gagal menyimpan/memuat: `<ErrorNotice message={galat} onRetry={ulang} />` (menempel di layar; objek galat boleh langsung dikirim).
- Berhasil: `notifySuccess("Pesanan disimpan")`. Tidak ada `alert`/toast untuk galat.

## 9. Jendela — tiga jenis saja
| Untuk | Pakai |
|---|---|
| Mengisi/mengubah | `FormModal` |
| Melihat rincian (klik baris) | `DetailPopup` (`title`, `subtitle`, `badges`, `actions` = tombol dokumen di kepala, `footer` = aksi di kaki) |
| Bertanya | `askConfirm` · `askReason` · `askText` · `askChoice` dari `services/confirmService` |

`DetailModal` hanya untuk panel lama yang sudah punya kepala sendiri; layar baru memakai `DetailPopup`.
Panel yang muncul karena baris dipilih dibungkus **di layar yang menampilkannya**: `{terpilih && (<DetailPopup …><IsiPanel /></DetailPopup>)}`.
Jangan menaruh pembungkusnya di dalam berkas panel (`{terpilih && <XxxDetailPanel />}`): `verify_detail_modal.py` tidak membaca berkas
anak dan akan menganggapnya panel di bawah daftar.
```jsx
<FormModal open={buka} title="Pelanggan baru" onClose={tutup} onSubmit={simpan} busy={menyimpan} error={galat}
  submitLabel="Simpan pelanggan" testId="pelanggan-form"> … </FormModal>
```
- **Isian tidak hilang**: Esc, klik luar, tombol tutup, Batal, dan Kembali di HP pada form yang sudah diisi bertanya "Buang isian?".
  Otomatis — jangan membuat pertanyaan sendiri. `onClose` hanya dipanggil bila boleh ditutup.
- Isian yang tidak tampak sebagai isian (hasil pindai, baris yang ditambahkan lewat tombol): kirim `dirty={baris.length > 0}`.
- Tombol Batal buatan layar: `footer={({ tutup }) => <><Button onClick={tutup}>Batal</Button>…</>}`. Jangan memanggil `onClose` langsung.
- Sesudah berhasil menyimpan, panggil penutup milik layar sendiri (bukan `tutup`) supaya tidak bertanya.
- Lapisan melayang lain (panel, lembar) wajib `useEscapeClose(buka, tutup)`; dengan itu Kembali di HP ikut menutup lapisan teratas.
- Urutan tumpukan dihitung sendiri (`useZLapis` di `utils/lapisan.js`): yang dibuka belakangan di atas, juga jendela bawaan pustaka (`ui/dialog`). Jangan menulis `z-[…]` pada jendela (`verify_satu_lapisan.py`).

## 9b. Layar langkah dan layar pengaturan
- Urutan kerja bernomor (tutup buku): `LangkahList langkah=[{key,judul,keadaan,ringkas,aksi,isi}]`; `keadaan` "" | "success" | "warning" | "danger".
- Aturan yang diubah di tempat (skema insentif, aturan pajak): `AturanList` + `AturanBaris judul nilai help asal` dengan isian sebagai
  `children`; tertutup bawaan, isian yang belum disimpan tidak hilang. `malas` = isian baru dimuat saat dibuka.

## 10. Warna, huruf, jarak
Nilai hanya di `frontend/src/styles/tokens.css`; di JSX lewat Tailwind: `text-kn-text`, `text-kn-text-2`, `text-kn-action`,
`bg-kn-action-soft`, `bg-kn-neutral-soft`, `text-kn-success-text`, `text-kn-warning-text`, `text-kn-danger-text` (+ `-soft`),
`border-kn-divider`. Huruf: `text-fs-12` (keterangan) · `-13` (tabel, isian) · `-14` (isi) · `-16` (judul jendela) · `-20` (judul layar, angka).
Jarak antarbagian 12–16 px (`gap-3`/`gap-4`). Bagian dipisah garis tipis, bukan kotak di dalam kotak.

## 10b. Satu bentuk untuk layar, jendela, dan HP (INV-UI-18)
- Kepala tabel biru tua hanya dari `ResponsiveTable`; kotak "Cari …" hanya `SearchInput`; kepala jendela digambar cangkangnya (`title`),
  jadi isi jendela tidak menulis judul atau tombol × sendiri; kepala layar HP digambar `styles/mobile.css`.
- Bagian di dalam layar atau jendela: `Bagian` (berpita) atau `Kotak` (kartu dengan judul dan tombol). Bilah, tabel, dan nomor halaman
  menempel jadi satu kartu dengan sendirinya.
- Kosong bukan alasan menghilangkan kerangka: tabel tetap berkepala, `Papan` tetap berkolom, meja tetap menampilkan kartunya.
- Grafik hanya lewat `components/Grafik.jsx` (`Grafik`, `GrafikPorsi`); warnanya dari `utils/warnaGrafik.js`. Jangan mengimpor recharts.
  `<Grafik data x="bulan" seri={[{ key, nama, jenis: "batang" | "garis" | "luas", ringkas: "jumlah" }]} label="…" testId="…" />`
- Tanggal hanya lewat `KNDatePicker`, `KNDateTimePicker`, `DateRangeFilter`.
- `<table>` telanjang tidak diwarnai: kepala biru tua hanya untuk `.data-table`. Warna `components/ui/` (kalender, saklar, menu) merujuk token `--kn-*` di `src/index.css`.
- Papan: sepuluh kartu teratas per kolom, sisanya lewat "Lihat semua" dan bergulir di kolomnya.
- Pemeriksa: `verify_ui_satu_bentuk.py` (kode) dan `scripts/ui/ukur_bentuk.js` (ukuran nyata di peramban).

## 10c. Rapi saat kosong dan saat banyak (INV-UI-19)
Layar baru dilihat pada tiga keadaan data dan tiga ukuran sebelum dinyatakan selesai:
```bash
docker exec -i kn-mongo mongosh --quiet --eval 'var DB="uji_x", MODE="kosong"' --file /dev/stdin < scripts/ui/data_keadaan.js   # atau MODE="banyak"
ALAMAT=http://127.0.0.1:3000 SANDI=… node scripts/ui/ukur_keadaan.js --keadaan kosong --layar process-recipes --foto /tmp/foto
```
Yang diukur: letak dan bentuk tab, tulisan atau tombol yang melayang di latar halaman (butir "di dalam kartu"), bentuk kosong, daftar tanpa batas, judul berulang, tab yang ditunjuk, tanda baris, stok 0 merah, koma desimal, isian terpotong, dan kontras 4,5:1 di layar
**dan** di semua yang muncul sesudah diklik. Penjaga kodenya `scripts/guardrails/verify_ui_keadaan.py`.

## 11. HP
- Semua layar komputer harus bisa dibuka di 390 px tanpa geser samping. Tabel, bilah, dan jendela sudah menyesuaikan diri.
- Target tekan ≥ 44 px, isian 16 px, satu tombol utama menempel di bawah bila layarnya panjang.
- Fitur yang ada di komputer ada juga di HP, dan sebaliknya. Menu baru di `navigationConfig` otomatis punya pintu di tab "Lainnya".
- Judul dan panah kembali digambar kepala layar. Subhalaman mendaftar: `useSubhalaman("Tambah pelanggan", tutup)`; rincian di dalamnya:
  `useSubpageBack(tutup, terbuka, "SO-00033")` (`features/sales/mobile/subpageBack.js`). Jangan menggambar tombol kembali sendiri.
- Tab bawah hanya diatur di `features/mobile/mobileTabs.js`: satu baris di `KATALOG_TAB_HP` (izin atau layar yang dibuka), lalu sebut
  namanya di urutan. Paling banyak 4 + "Lainnya"; tab yang izinnya tidak dipegang hilang sendiri. Tidak ada nama peran di sana.
- Tombol Kembali HP = lapisan atau layar sebelumnya, lewat `utils/riwayatKembali.js`; jangan memakai `history.pushState` sendiri.

## 12. Contoh layar daftar utuh
```jsx
export default function ReturLayar() {
  const [cari, setCari] = useState(""); const [status, setStatus] = useState("");
  const h = usePagedList("/sales-returns", { params: status ? { status } : {}, search: cari, pageSize: 20 });
  const [terbuka, setTerbuka] = useState(null);
  return (<>
    <ListToolbar testId="retur-bilah" count={`${h.total} retur`} actions={<Button jenis="utama" icon={Plus} onClick={buat}>Buat retur</Button>}>
      <SearchInput value={cari} onChange={setCari} placeholder="Cari nomor atau pelanggan" testId="retur-cari" />
      <FilterSelect value={status} onChange={setStatus} ariaLabel="Status retur" options={STATUS} testId="retur-status" />
    </ListToolbar>
    <ResponsiveTable testId="retur" columns={KOLOM} rows={h.items} loading={h.loading} error={h.error} onRetry={h.refresh}
      filtered={Boolean(cari || status)} onReset={() => { setCari(""); setStatus(""); }} onRowClick={setTerbuka} what="retur"
      footer={<PaginationBar {...propHalaman(h)} label="retur" testId="retur-halaman" exportConfig={UNDUH} />} />
    <DetailPopup open={Boolean(terbuka)} onClose={() => setTerbuka(null)} title={terbuka?.number}>…</DetailPopup>
  </>);
}
```
Contoh jadi: `features/orders/OrdersView.jsx` + `OrderWindow.jsx`, `features/sales/SalesReturns.jsx`, `features/wms/inventory/RollsTable.jsx`.
Uji layar yang wajib untuk tiap layar yang diubah: kepala tabel ada saat kosong, klik baris membuka rincian, form terisi bertanya sebelum ditutup.
