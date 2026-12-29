# KN_32 — GLOSARIUM & KEBIJAKAN BAHASA ANTARMUKA

**Berlaku sejak:** 2026-07-29 · **Status:** ditegakkan oleh gate (bukan imbauan)
**Keputusan pemilik:** seluruh antarmuka memakai **Bahasa Indonesia**.

---

## 1. Masalah yang diselesaikan

Aplikasi ini dipakai bersama tim gudang, sales, dan keuangan yang bekerja dalam
Bahasa Indonesia. Sebelum sesi ini, "sudah Bahasa Indonesia" hanyalah **klaim prosa**:

* satu berkas diterjemahkan, berkas berikutnya kembali berbahasa Inggris;
* tidak ada satu pun alat yang bisa **GAGAL** ketika label Inggris masuk lagi;
* sebagian teks yang dilihat pengguna ternyata lahir di **backend**
  (`routers/onboarding.py`, judul dokumen cetak, pesan penjadwal) — bagian ini
  tidak pernah ikut diperiksa.

Akibat nyata di lapangan: operator gudang melihat `Available`, `Picked`,
`Quarantine`, `Putaway` — dan keraguan di gudang berujung salah kirim.

## 2. Bentuk penegakan (executable guardrail)

| Alat | Peran |
|---|---|
| `scripts/audit_i18n_id.py --strict` | **MEMERAH** bila ada istilah Inggris pada teks yang dilihat pengguna (FE **dan** BE) |
| `scripts/audit_i18n_id.py --self-test` | **bukti-merah**: 12 skenario membuktikan audit benar-benar bisa memerah, dan tidak salah-lapor pada `data-testid` / `className` / kunci objek / URL |
| `scripts/fix_i18n_id.py --apply` | codemod: menerjemahkan **hanya rentang teks pengguna** memakai pemindai yang sama |
| `scripts/fix_i18n_id.py --self-test` | **bukti-merah**: 11 skenario membuktikan codemod TIDAK menyentuh kunci objek, nilai status backend, `data-testid`, `className`, atau jalur impor |
| `scripts/i18n_table_id.py` | tabel terjemahan tingkat-frasa (data, bisa di-review seperti daftar kata) |

Ketiganya masuk `scripts/gate.sh` (blok STATIK) sehingga `bash scripts/gate.sh`
memerah bila ada regresi bahasa.

### 2.1 Yang dipindai (dan yang TIDAK)

**Dipindai** — hanya yang benar-benar tampil:

* teks JSX antar-tag `>Tersedia<`
* teks di **sekitar interpolasi** `>Onboarding — {peran}<` · `>{n}× pesanan<`
  (celah nyata yang pernah meloloskan 60+ label)
* potongan **template literal** `` sub={`${n} pesanan`} ``
* nilai prop teks: `label` · `title` · `placeholder` · `sub` · `description` · dst.
* di **backend**: nilai kunci `label` · `description` · `title` · `message` · `detail` · `note`

**Tidak dipindai** (supaya nol temuan palsu): `data-testid`, `className`, kunci
objek, nama field API, jalur impor, URL, komentar, dan berkas uji/POC/seed.

## 3. Kata yang WAJIB diterjemahkan (kamus)

134 istilah. Cetak lengkap: `python scripts/audit_i18n_id.py --list`. Contoh inti:

| Inggris | Indonesia | | Inggris | Indonesia |
|---|---|---|---|---|
| Available | Tersedia | | Pending | Menunggu |
| Reserved | Dipesan | | Approved | Disetujui |
| Committed | Dialokasikan | | Rejected | Ditolak |
| Picked | Sudah Diambil | | Cancelled | Dibatalkan |
| Packed | Sudah Dikemas | | Overdue | Lewat Jatuh Tempo |
| Quarantine | Karantina | | Outstanding | Belum Lunas |
| Blocked | Diblokir | | Inbound | Barang Masuk |
| Damaged | Rusak | | Outbound | Barang Keluar |
| Sold | Terjual | | Receiving | Penerimaan |
| Putaway | Penempatan Rak | | Picking | Pengambilan |
| In-Transit | Dalam Perjalanan | | Packing | Pengemasan |
| Draft | Draf | | Dispatch | Pengiriman |
| Order | Pesanan | | On Hand | Stok Fisik |
| Customer | Pelanggan | | Ledger | Mutasi |
| Invoice | Faktur | | Void | Anulir |
| Approval | Persetujuan | | Reversal | Pembalikan |
| Warehouse | Gudang | | Refund | Pengembalian Dana |
| Work Order | Perintah Kerja | | Cycle Count | Stock Opname |

## 4. Kata yang SENGAJA dibiarkan (43 istilah)

Menerjemahkan istilah berikut **memperburuk** kejelasan, bukan memperbaikinya.

### 4.1 Singkatan dokumen yang dipakai lisan sehari-hari
`PO` · `SO` · `PR` · `GR` · `RFQ` · `SKU` · `UOM` · `QC` · `WMS` · `CRM` · `POS` · `HPP` · `RFID`

### 4.2 Istilah tekstil / bahasa kerja industri
`Lot` · `Roll` · `Grade` · `Makloon` · `Finishing` · `Batch` · `Stock Opname` ·
`Landed Cost` · `Supplier` · `Item`

### 4.3 Kata yang memang Bahasa Indonesia / serapan baku
`Total` · `Status` · `Detail` · `Info` · `Transfer` · `Filter` · `Reset` ·
`Bank` · `Debit` · `Target` · `Email` · `Password` · `Scan` · `No.` · `Log` · `CSV`

### 4.4 Dua keputusan yang perlu penjelasan
| Kata | Alasan tetap Inggris |
|---|---|
| **Sales** | dalam praktik Indonesia berarti **orang/tim penjualan** ("tim sales", "kunjungan sales"). Menerjemahkan jadi "Penjualan" mengubah maknanya dari *orang* menjadi *proses*. |
| **Stage** | **enum domain tekstil** (`yarn → grey → finished`) yang divalidasi server (`domain_registry`, aturan transisi). Layar sengaja menyebut nama enumnya supaya cocok dengan pesan penolakan server. |
| **Unit** | sah dalam Bahasa Indonesia (unit organisasi/kerja). Untuk **satuan ukur** dipakai kata "Satuan". |

### 4.5 Istilah keuangan yang sudah jadi nama akun/laporan
`Store Credit` · `Petty Cash` · `Cash Advance` · `AR/AP Aging` · `Weighted Average Cost` ·
`Backorder` — menerjemahkannya memutus kaitan layar dengan nama akun GL & laporan
yang dipakai tim keuangan.

## 5. Izin khusus per-kalimat (`IZIN_KHUSUS`)

Beberapa kalimat **sengaja** memuat kata Inggris karena kata itu adalah **nilai
sistem**, bukan kalimat untuk dibaca. Contoh paling jelas: nama peran RBAC.

> "Hanya `manager/admin` yang dapat menyetujui."

Kalau layar menulis "manajer" sementara nilai di server `manager`, pengguna
mencari "manajer" di matriks izin dan tidak menemukannya. Karena itu setiap
pengecualian **wajib mencantumkan alasan** di `IZIN_KHUSUS` — daftarnya sengaja
pendek agar tidak berubah menjadi tempat sampah.

## 6. Cara menambah istilah baru

```bash
# 1) lihat apa yang masih Inggris
python scripts/audit_i18n_id.py

# 2) tambahkan pasangan istilah ke KAMUS (scripts/audit_i18n_id.py)
#    atau kalimat utuh ke TABEL (scripts/i18n_table_id.py)

# 3) terapkan + buktikan
python scripts/fix_i18n_id.py --apply
python scripts/audit_i18n_id.py --strict     # harus 0 temuan
python scripts/fix_i18n_id.py --self-test    # codemod tetap aman
bash scripts/rebuild_frontend.sh             # preview = bundel statis, WAJIB rebuild
```

## 7. Catatan operasional

* **Tidak ada hot-reload frontend** (lihat `memory/PREVIEW_STABLE_MODE.md`).
  Setiap perubahan `frontend/src` wajib `bash scripts/rebuild_frontend.sh`.
* Codemod **tidak** menyentuh `data-testid`, jadi seluruh skrip uji tetap jalan.
  Satu kasus khusus diperbaiki manual: `LoginScreen` dulu memakai satu nilai
  untuk label DAN testid (`demo-login-${role}`), kini dipisah `key` vs `label` (`config/akunContoh.js`).
* Angka acuan sesi ini: **757 penggantian** di **±230 berkas** (FE + BE),
  audit akhir **0 temuan**.

## 8. Istilah cakupan PT di laporan & form uang (PK-16 · K-15)

Laporan keuangan, form uang, dan berkas unduhan selalu menyebut PT yang angkanya ditampilkan
(`frontend/src/components/EntityScopeBanner.jsx`, field `scope_meta` di jawaban server). Kalimatnya baku —
jangan diganti sinonim di layar lain, supaya pengguna mengenali keadaan yang sama di semua laporan.

| Istilah | Arti | Dipakai di |
|---|---|---|
| **Penjumlahan semua PT** | Mode "Semua PT": angka laporan = jumlah buku tiap PT dalam cakupan pengguna, **bukan** angka grup. Selalu diikuti nama pendek PT-nya dalam kurung. | banner laporan mode gabungan; baris `Cakupan:` di unduhan CSV/XLSX |
| **belum dieliminasi** | Transaksi antar-PT (jual/beli, pinjaman, pelunasan antar-PT) masih ikut terhitung di kedua sisi; angka grup yang sudah dieliminasi hanya ada di **Konsolidasi Grup** (Akuntansi & Pajak › Laporan). Kalimat lengkap: "transaksi antar-PT **belum** dieliminasi". | banner laporan mode gabungan; label `scope_meta.label` |
| **Angka untuk {PT}** | Laporan satu PT; nama lengkap PT (bukan id, bukan singkatan). | banner laporan satu PT |
| **Dicatat di buku {PT}** | Form uang menyimpan ke buku PT di kepala aplikasi (bukan pilihan lokal di form). | form "Catat Transaksi Kas", form jurnal manual |
| **gabungan** | Penanda mode "Semua PT" pada **nama berkas** unduhan (`laba-rugi_gabungan_…csv`); satu PT memakai nama pendeknya (`laba-rugi_KSC_…csv`). | nama berkas CSV/XLSX laporan |

Mode gabungan memakai mesin konsolidasi (angka sudah dieliminasi) baru menyusul di PK-31; saat itu kalimat
"belum dieliminasi" diganti.

## 9. Istilah baku dari unit blueprint (PK-17)

Istilah yang lahir di unit `docs/blueprint/unit/<ID>.md`. Satu istilah untuk satu hal; teks layar dan pesan server
memakai kalimat persis di kolom "Teks".

| Istilah | Teks | Arti | Unit · tempat |
|---|---|---|---|
| Nilai disembunyikan | "Nilai disembunyikan" + petunjuk "Peran Anda tidak punya akses lihat modul dokumen ini." | Nominal dokumen yang modul sumbernya tidak boleh dilihat peran pembaca. Server mengirim `amount: null`, `amount_hidden: true`; nomor, jenis, status, dan tanggal tetap tampil, tombol buka dan cetak simpul itu mati. Kartu ringkasan yang nilainya disembunyikan menulis "—" | PK-17 · Jejak Dokumen (graf, pencarian, cetak), Referensi Dokumen, Kontrabon, kartu saldo Antar-PT ("Saldo antar-PT hanya untuk peran berizin keuangan antar-PT.") |
| Kelola rekening kas & bank | "Kelola rekening kas & bank" | Izin `cash.configure` (modul "Kas, Bank & Kasus Keuangan"): membuat dan mengubah rekening kas/bank. Terpisah dari mencatat transaksi kas (`cash.create`). Pesan 403: "Anda belum punya akses untuk mengelola rekening kas dan bank. Minta Admin menambahkan akses 'Kas, Bank & Kasus Keuangan'." | PK-17 · Peran & Hak Akses (label aksi), Kas & Bank › Rekening |
| Cara bayar | Label isian "Cara bayar" (kwitansi, bayar tagihan, kontrabon, biaya masuk, uang muka, pengembalian, pelunasan antar-PT) · master "Cara Bayar" (Pengaturan › Keuangan & Pajak › Master per Badan Usaha) · pesan "Cara bayar tidak dikenal: {kata}." / "Cara bayar {nama} tidak aktif untuk PT ini." / "Cara bayar {nama} tidak dipakai untuk penerimaan." / "… untuk pembayaran keluar." | **Dibayar lewat apa**: Transfer bank, Tunai, Giro / cek, QRIS, Titipan / saldo kredit, … — satu daftar untuk semua layar, bisa dimatikan per PT. **Bukan** syarat bayar (termin: tunai/kredit/DP/bertahap = KAPAN dibayar) dan bukan profil bayar pelanggan. Jangan memakai "metode" untuk teks baru | PM-T1 · semua form pembayaran |
| Atas nama | "Atas nama" (isian rekening) · "a.n. {nama}" (kartu rekening) | Nama pemilik rekening seperti tercetak di buku tabungan/rekening koran; wajib bila rekening tampil di dokumen pelanggan | PM-T1 · Kas & Bank › Rekening & Saldo |
| Peruntukan rekening | Bagian "Dipakai untuk" · centang "Penerimaan pelanggan" · "Pembayaran pemasok" · "Gaji" · "Operasional" | Untuk apa rekening boleh ditawarkan; rekening yang tidak dicentang "Penerimaan pelanggan" tidak muncul di daftar rekening penerima pelanggan. Pakai "peruntukan"/"dipakai untuk", bukan "purpose" | PM-T1 · Kas & Bank › Rekening & Saldo |
| Bawaan penerimaan | Bagian "Jadikan bawaan penerimaan untuk" · lencana "Bawaan: {cara bayar}" | Rekening yang dipilih otomatis untuk menerima uang pelanggan lewat satu cara bayar di satu PT; satu cara bayar hanya punya satu rekening bawaan per PT | PM-T1 · Kas & Bank › Rekening & Saldo |
| Tampilkan di dokumen pelanggan | Sakelar "Tampilkan di dokumen pelanggan" · alasan mati "Isi atas nama dan nomor rekening lebih dulu." / "Hanya rekening bank yang bisa tampil di dokumen pelanggan." · pesan 400 "Rekening yang tampil di dokumen wajib punya atas nama dan nomor rekening." | Rekening bank yang boleh dicetak di instruksi bayar / kwitansi (dipakai PM-T2, PM-T3) | PM-T1 · Kas & Bank › Rekening & Saldo |
| Perubahan menunggu persetujuan | Bagian "Perubahan menunggu persetujuan" · lencana "{n} menunggu" · pemberitahuan "Perubahan disimpan sebagai pengajuan dan berlaku setelah disetujui orang lain." · tombol "Setujui" / "Tolak" · "Anda yang mengajukan — rekan lain yang memutus." · pesan 409 "Perubahan rekening ini sudah diputus atau datanya sudah berubah. Ajukan ulang." | Perubahan nomor, bank, atas nama, peruntukan, cara bayar, bawaan, tampil di dokumen, aktif/nonaktif, atau rekening baru yang belum berlaku karena aturan "Ubah rekening kas/bank" PT itu = "Harus dua orang". Izin "Setujui" pada modul "Kas, Bank & Kasus Keuangan" | PM-T1 · Kas & Bank › Rekening & Saldo |
| Rekening tujuan | Isian "Rekening tujuan" (checkout, Ubah pesanan) · pilihan "{bank} {nomor} a.n. {atas nama}" · "Satu-satunya rekening penerimaan PT ini untuk cara bayar ini." · kosong "Belum ada rekening penerimaan untuk cara bayar ini — minta Finance mengaturnya di Kas & Bank." · baris detail pesanan "Rekening tujuan" · pesan 400 "Rekening tujuan bukan milik PT pesanan ini." / "Rekening ini tidak bisa menerima pembayaran pelanggan lewat {cara bayar}." · cara bayar wajib "Pilih cara bayar untuk pesanan ini." | Rekening PT pesanan yang harus dituju pelanggan saat membayar; diambil dari rekening ber-peruntukan "Penerimaan pelanggan" yang melayani cara bayar itu (terisi dari bawaan penerimaan). Pesanan menyimpan potretnya — dokumen lama tetap menyebut rekening saat itu. Jangan memakai "rekening penerima"/"akun bank" di teks baru | PM-T2 · Checkout, detail pesanan, override SO |
| Kode bayar | "Kode bayar: {kode}" (detail pesanan) · baris "Berita/kode   : {kode}" (instruksi bayar) · pengaturan "Awalan kode bayar" | Kode pendek `{awalan}-{5 karakter}` (mis. KN-7F3K2; tanpa 0, 1, I, O) yang ditulis pelanggan di berita transfer, unik lintas PT; dipakai mencocokkan mutasi bank (PM-T3). Lahir saat pesanan bayar-dulu dikonfirmasi, atau per baris tagihan. G2-A: nominal ikut nilai pesanan/baris tagihan; status aktif · lunas · batal ditulis otomatis | PM-T2, G2-A · detail pesanan, Konfirmasi Pesanan, Faktur |
| Instruksi bayar | Kotak "Instruksi Pembayaran" (Konfirmasi Pesanan & Faktur, kartu detail pesanan) · lima baris "Pembayaran untuk pesanan …" / "Jumlah        : Rp …" / "Jatuh tempo   : …" (atau "sebelum barang dikirim") / "Transfer ke   : …" / "Berita/kode   : …" · tombol "Salin instruksi bayar" · pemberitahuan "Instruksi bayar disalin." · kosong "Instruksi bayar tersedia setelah pesanan dikonfirmasi." / "…setelah barang dikirim." · bagian template "Instruksi pembayaran (rekening tujuan & kode bayar)" | Petunjuk ke rekening mana dan dengan kode apa pelanggan membayar, satu blok per tagihan berkode yang belum lunas; dicetak hanya bila cara bayar ber-rekening bank dan rekening tujuan ditandai "Tampilkan di dokumen pelanggan". Teks yang disalin = teks di dokumen = teks WhatsApp. G2-A: "Jumlah" = sisa yang belum dibayar. Selama instruksi CBD/DP berlaku (belum dibayar) dan barang belum dilepas ke gudang, harga, jumlah, dan termin pesanan tidak bisa diubah (tagihan surat jalan pesanan tempo tidak mengunci; nominalnya ikut koreksi) ("Instruksi bayar pesanan … sudah dikirim ke pelanggan (kode … Rp …). Harga, jumlah, dan termin tidak bisa diubah selama instruksi itu belum dibayar …"; pengaturan "Ubah harga/jumlah sesudah instruksi bayar"); nominal yang berubah → pemberitahuan sales "Instruksi bayar … berubah" | PM-T2, G2-A · detail pesanan, dokumen cetak, Koreksi Pesanan |
| Rekening penerima | Isian "Rekening penerima" (form kwitansi desktop & HP) · pilihan "{nama rekening} · {bank} {nomor} a.n. {atas nama}" · "Satu-satunya rekening penerimaan PT ini untuk cara bayar ini." · kolom "Rekening" (Riwayat Pembayaran) · baris cetak "Rekening" · pesan 400 "Rekening penerima bukan milik PT kwitansi ini." / "Rekening ini tidak bisa menerima pembayaran pelanggan lewat {cara bayar}." | Rekening PT kwitansi tempat uang pelanggan BENAR-BENAR masuk (bisa berbeda dari rekening tujuan pesanan). Terisi dari rekening tujuan pesanan yang dialokasi, lalu bawaan PT; kwitansi menyimpan potretnya. Untuk pesanan (ke mana pelanggan harus membayar) tetap "Rekening tujuan" | PM-T3 · form kwitansi, Riwayat Pembayaran, cetakan kwitansi |
| No. referensi | Isian "No. referensi" (bertanda "*" bila wajib) · kolom "No. referensi" · pengaturan "Wajibkan nomor referensi di kwitansi" · pesan 400 "Nomor referensi wajib diisi untuk {cara bayar}." · alasan tombol mati "Isi nomor referensi (wajib untuk {cara bayar})." | Nomor transaksi di bukti transfer/giro/QRIS pelanggan; dulu diketik di kolom catatan. Wajib hanya bila cara bayar butuh referensi DAN pengaturan PT menyala | PM-T3 · form kwitansi, Riwayat Pembayaran |
| Tidak sesuai instruksi | Peringatan "Tidak sesuai instruksi bayar pesanan {nomor} ({rekening instruksi})" · isian wajib "Catatan alasan" · lencana "Tidak sesuai instruksi" (Riwayat Pembayaran) · pesan 400 "Rekening penerima berbeda dari instruksi bayar pesanan. Isi catatan alasannya." | Uang diterima di rekening lain dari rekening tujuan salah satu pesanan yang dialokasi; boleh disimpan dengan catatan alasan (minimal 5 huruf) | PM-T3 · form kwitansi, Riwayat Pembayaran |
| Tercatat | Lencana status "Tercatat" (Riwayat Pembayaran) · pilihan pengaturan "Tercatat (cukup ada kwitansi)" | Kwitansi non-tunai yang dicatat berdasarkan bukti pelanggan dan BELUM dicocokkan dengan mutasi bank di rekening yang sama | PM-T3 · Riwayat Pembayaran, pengaturan tahan kirim |
| Terverifikasi bank | Lencana status "Terverifikasi bank" · saringan "Belum terverifikasi lebih dari {N} hari" · pengaturan "Kwitansi wajar belum terverifikasi (hari)", "Bayar-dulu boleh dikirim setelah pembayaran" ("Terverifikasi bank (cocok dengan mutasi)") · pesan 409 "Kwitansi sudah terverifikasi bank. Lepaskan pencocokan mutasinya dulu." | Kas kwitansi sudah cocok PENUH dengan mutasi bank di rekening penerima yang sama (diisi Rekonsiliasi Bank; hilang lagi bila pencocokannya dilepas). Kwitansi tunai tidak pernah menunggu status ini (lencana "Tunai") | PM-T3 · Riwayat Pembayaran, Rekonsiliasi Bank, pagar kirim |
| Kode bayar (mutasi) | Lencana "Kode bayar {kode}" di baris mutasi · tombol "Catat kwitansi dari mutasi ini" · alasan skor "Kode bayar {kode} cocok dengan pesanan {nomor}" / "Kode bayar cocok, nominal berbeda {Rp}" | Kode bayar pesanan yang ditemukan di berita transfer mutasi; nominal sama → dicocokkan otomatis, nominal berbeda → hanya usulan. Bila pesanan belum punya kwitansi, form kwitansi dibuka terisi dari mutasi | PM-T3 · Rekonsiliasi Bank |
| Kontrol dua orang | "Kontrol dua orang" (tab Pengaturan › Persetujuan) · pilihan "Cukup satu orang" / "Harus dua orang" · kolom "Dua orang di atas (Rp)" · sumber "Aturan PT ini" / "Mengikuti semua PT" / "Aturan semua PT" / "Bawaan" | Aturan "pengaju tidak boleh memutuskan dokumennya sendiri", per aksi dan per PT. "Harus dua orang" = keputusan wajib oleh orang selain pengajunya; di atas batas nominal selalu dua orang. Pesan 403: "{Aksi} harus diputuskan orang lain: Anda yang mengajukannya. Minta rekan yang berwenang. Admin dapat mengubah aturan ini di Pengaturan › Persetujuan › Kontrol dua orang." Jangan memakai "SoD", "segregation of duties", "dual control" di layar | KF-T6 · Pengaturan › Persetujuan › Kontrol dua orang, semua titik setuju/putus |
| Memutuskan dokumen sendiri | Modul akses "Memutuskan Dokumen Sendiri" (Peran & Hak Akses, satu centang per aksi) · bagian "Memutuskan dokumen sendiri" di Kontrol dua orang: "Izin memutuskan dokumen sendiri berlaku", "Satu-satunya pemegang izin di PT boleh memutus", "Aksi yang selalu dua orang" · jejak "diputuskan sendiri — izin putus sendiri" / "diputuskan sendiri — satu-satunya pemegang izin" | Pengaju boleh memutus dokumennya sendiri walau aksi itu "Harus dua orang": karena perannya diberi izin untuk aksi itu (bawaan Admin), atau karena di PT itu tidak ada orang lain yang berizin memutusnya. Tidak berlaku untuk aksi di daftar "Aksi yang selalu dua orang". Jangan menulis "pengecualian Admin" — wewenangnya dari izin, bukan nama peran | G2-C1 · Kontrol dua orang, Peran & Hak Akses, semua titik setuju/putus |
| Jenjang | "Jenjang 1 · Persetujuan", "Jenjang 2 · Direksi" · kolom "Jenjang", "Mulai dari (Rp)", "Sampai di bawah (Rp)", "Yang boleh menyetujui", "Siapa saja yang lolos" · lencana "Aturan grup" / "Aturan khusus PT ini" / "Aturan bawaan (belum disimpan)" · pilihan "Semua pemegang akses" · tombol "Ubah", "Buat aturan khusus PT ini", "Kembali ke aturan grup", "Coba nilai" | Urutan keputusan satu dokumen; tiap jenjang punya rentang nominal (batas atas eksklusif: "sampai di bawah") dan daftar peran yang boleh memutus. Yang lolos = peran tercantum DAN memegang izin setujui modulnya. Pesan 403: "Anda belum punya akses untuk menyetujui {jenis}. Minta Admin menambahkan akses '{modul}'." atau "{Jenis} senilai {Rp} pada jenjang {n} diputus oleh {peran}. Peran Anda belum tercantum di Aturan Persetujuan." Jangan memakai "tier", "level", "approver", "role", "threshold" di layar | KP-T4 · Pengaturan › Persetujuan › Aturan Persetujuan, semua pintu setuju/putus |
| Menunggu orang kedua | "Menunggu orang kedua" · "{n} jurnal manual menunggu orang kedua" · "Menunggu orang kedua — diajukan {nama}" | Pengajuan (jurnal manual, buka kembali tutup buku) sudah tercatat tetapi belum dijalankan; orang lain yang berwenang yang menjalankannya | KF-T6 · Buku Besar › Jurnal, Tutup Buku |
| PT induk (konsolidasi) | "PT induk (konsolidasi)" (sakelar di wizard & detail PT) · keterangan "PT induk tidak ikut dijumlahkan sebagai baris di laporan konsolidasi dan tidak muncul di pilihan PT pada tutup buku." | PT pemegang saham grup (`is_group`). Laporan konsolidasi menjumlahkan PT anggota, bukan PT induk; PT induk juga tidak ditawarkan di pemilih PT Tutup Buku, Buka Periode, Suspense, Eliminasi. Jangan memakai "holding" atau "parent" untuk teks baru | KP-T1 · Pengaturan › Perusahaan (PT) › Profil PT |
| Persen kepemilikan | "Persen kepemilikan (%)" · keterangan "Dipakai Konsolidasi Grup: bagian non-pengendali = laba dan ekuitas PT ini × (100 % − persen ini)." · kepala kolom Konsolidasi Grup "Kepemilikan {n} %" | Persen saham grup atas PT ini (> 0 sampai 100, bawaan 100; K-10). Mati bila PT induk. Sejak PK-31 dipakai laporan Konsolidasi Grup (bagian non-pengendali). Jangan memakai "ownership" | KP-T1 · Pengaturan › Perusahaan (PT) › Profil PT; PK-31 · Konsolidasi Grup |
| Bagian non-pengendali | Baris "Bagian non-pengendali" · kolom "Laba bersih {tahun}" / "Ekuitas per {tanggal}" | Bagian laba dan ekuitas PT anggota yang BUKAN milik grup: laba & ekuitas buku PT × (100 % − persen kepemilikan). Tidak tampil bila semua PT 100 %. Jangan memakai "NCI", "minority interest" | PK-31 · Keuangan › Laporan › Konsolidasi Grup |
| Bagian pemilik induk | Baris "Bagian pemilik induk" | Laba & ekuitas konsolidasi dikurangi bagian non-pengendali (eliminasi antar-PT seluruhnya ditanggung pemilik induk) | PK-31 · Konsolidasi Grup |
| Eliminasi per bulan · Beku | Judul "Eliminasi otomatis antar-PT per bulan" · lencana "Beku" (gembok) · lencana "Bulan berjalan" · peringatan "Eliminasi bulan {bulan} berbeda dari hitung ulang karena ada jurnal mundur. Periksa sebelum memakai laporan ini." | Eliminasi transaksi antar-PT dihitung per bulan dari data bertanggal. "Beku" = bulan sudah ditutup di PT penjual dan pembeli; angkanya tidak dihitung ulang. "Bulan berjalan" = dihitung sampai tanggal laporan | PK-31 · Konsolidasi Grup › Eliminasi |
| Pengembalian dana (antar-PT) | Kolom "Pengembalian dana" · "Harus dikembalikan ke {PT}" (sisi penjual) · "Akan diterima dari {PT}" (sisi pembeli) · tombol & dialog "Catat Pengembalian Dana" · konfirmasi "Pengembalian dana Rp {nominal} dari {PT penjual} kepada {PT pembeli} akan dicatat dan dijurnal di kedua PT." · lencana "Pengembalian Dana" di daftar Settlement · pesan "Transaksi {nomor} tidak punya sisa pengembalian dana." / "Nilai pengembalian dana {rupiah} melebihi sisa pengembalian dana transaksi {nomor} ({rupiah})." / "Pilih PT yang mengembalikan dana dan PT penerima yang berbeda." / 403 "Anda belum punya akses untuk mencatat pengembalian dana atas nama PT ini. Minta Admin menambahkan akses 'Transaksi Antar Badan Usaha'." | Retur atas transaksi antar-PT yang sudah (sebagian) lunas: kelebihan bayar = utang PT penjual kepada PT pembeli; dilunasi lewat kas/bank (bukan saling hapus); tidak termasuk "Sisa". Spesifikasi PK-31 menulis "utang refund"/"Catat Refund" — di layar ditulis "pengembalian dana" (KAMUS `audit_i18n_id.py`: refund → Pengembalian Dana; `02` §4 L1). Nama teknis tetap `refund_*`, `/api/interco/refunds` | PK-31 · Antar-PT › Saldo Antar-PT, Settlement |
| Ubah status PKP | Tombol "Ubah status PKP" · pop-up "Ubah Status PKP" ("Status baru", "Berlaku mulai", "NPWP", "Alasan", panel "Dampak") · "Akan menjadi {status} mulai {tanggal}" + "Batalkan jadwal" | Tindakan bertanggal berlaku dan beralasan untuk mengubah status PKP PT (PKP = memungut PPN, Non-PKP = tanpa PPN). Tanggal hari ini/lampau langsung berlaku; tanggal mendatang dijadwalkan. Dokumen yang sudah ada tidak dihitung ulang. Status PKP tidak diubah lewat "Simpan Perubahan" profil | KP-T1 · detail PT, bagian Pajak |
| Tahun buku & mata uang | "Tahun buku: {bulan awal}–{bulan akhir}" · "Mata uang pembukuan: {label}" · sumber "mengikuti pengaturan grup" / "khusus PT ini" · wizard "Tahun buku berakhir pada bulan" | Nilai yang dipakai laporan dan tutup buku tahunan (kunci Pusat Pengaturan, lapisan PT). Pakai "tahun buku", bukan "tahun fiskal"/"awal tahun fiskal", dan "mata uang pembukuan", bukan "mata uang" saja | KP-T1 · detail PT & wizard Tambah Badan Usaha |
| Nama di kop surat | "Nama di kop surat" (Profil PT) · keterangan "Kosongkan untuk memakai nama legal." | Nama dagang yang dicetak di kop dokumen bila berbeda dari nama legal (`print_name`). Nama legal tetap dipakai faktur pajak dan dokumen hukum. Jangan memakai "print name"/"nama cetak" | KP-T6 · Pengaturan › Perusahaan (PT) › Profil PT |
| Slogan | "Slogan" (Profil PT) · tercetak miring di bawah nama pada kop | Kalimat pendek di bawah nama PT pada kop surat (`tagline`). Jangan memakai "tagline" di teks layar | KP-T6 · Pengaturan › Perusahaan (PT) › Profil PT |
| Identitas di kop | Blok "Identitas di kop" (hanya-baca) · "Diambil dari Profil PT." · tombol "Ubah di Profil PT" · kotak kuning "Kop PT ini masih memakai teks lama" (kolom "Yang tercetak sekarang" / "Di Profil PT"; tombol "Pakai data Profil PT" / "Salin teks kop ke Profil PT") | Nama, alamat, NPWP, telepon, email, slogan, dan situs yang tercetak di kop dokumen PT — satu sumber Profil PT. Teks kop lama (dari layar perancang dulu) tetap tercetak sampai pemilik memilih salah satu tombol | KP-T6 · Pengaturan › Dokumen & Notifikasi › Template Dokumen › Desainer PDF |
| Berlaku untuk (template dokumen) | Pemilih "Berlaku untuk": "Semua PT" / "Hanya {PT}" · tanda "khusus PT ini" · tombol "Kembali ke aturan semua PT" · keterangan "Diatur untuk semua PT." | Lapisan aturan cetak yang disunting. Untuk satu PT hanya teks pembuka, teks penutup, teks footer, tempat & tanggal sebelum tanda tangan, tempat, slot tanda tangan, dan tanda air; tata letak, huruf, warna, dan kolom tetap satu untuk semua PT. Jangan memakai "override"/"scope" | KP-T6 · Pengaturan › Dokumen & Notifikasi › Template Dokumen › Desainer PDF |
| Lengkapi PT / Kesiapan PT | Langkah "Lengkapi PT" (langkah 5 wizard, bagian Kesiapan detail PT, tab "Kesiapan PT") · "{siap} dari {total} hal sudah siap" · tombol "Lengkapi" · "Ulangi penyiapan" · "Langkah ini bisa dilanjutkan kapan saja dari tab Kesiapan." | Daftar hal yang membuat PT siap bertransaksi dan tutup buku (16 butir, dihitung server). "Lengkapi" mengganti PT aktif ke PT itu lalu membuka layar pengisiannya. "Penyiapan awal" = bagan akun bersama + lapisan pengaturan PT; "Ulangi penyiapan" menjalankannya lagi dengan aman. Jangan memakai "readiness", "onboarding", atau "provisioning" | KP-T2 · Pengaturan › Perusahaan (PT) › Kesiapan PT |
| Pengguna keuangan | Butir kesiapan "Pengguna keuangan" · "Belum ada pengguna yang bisa mencatat kas untuk PT ini" | Pengguna aktif yang boleh bekerja di PT itu dan perannya punya akses mencatat Kas & Bank (dibaca dari izin peran, bukan nama peran) | KP-T2 · tab Kesiapan |
| Sebelum mengarsipkan | Daftar centang "Sebelum mengarsipkan" di pop-up arsip PT (pengguna, dokumen terbuka, saldo yang masih hidup, karyawan terdaftar, tutup buku) | Hal yang sama dengan yang diperiksa server sebelum PT diarsipkan; baris yang belum beres menyebut jumlah dan contohnya. Arsip bukan hapus | KP-T2 · Badan Usaha › Arsipkan |
| Batas retur umum | "Batas retur umum" (judul bagian) · baris hanya-baca "Batas retur umum: pelanggan {n} hari sejak surat jalan · pemasok {m} hari sejak barang diterima." | Batas hari retur yang berlaku bila kebijakan retur per kategori/pelanggan tidak menimpanya: pelanggan dihitung dari tanggal surat jalan, pemasok dari tanggal barang diterima gudang; plus pengingat ke pemasok, potong tagihan pesanan asal, dan harga per grade. Diatur di Pusat Pengaturan (kunci `returns.*`), bukan form sendiri. Jangan memakai "asumsi retur" di layar | KF-T2 · Penjualan › Retur › Kebijakan Retur |
| Aturan jadwal bayar | "Aturan jadwal bayar" (judul bagian) · "Tanggal tutup tagihan antar-PT" · "Tanggal bayar antar-PT" · "Tanggal acuan jadwal bayar antar-PT" · "Izinkan saling hapus hutang antar-PT" | Aturan yang menentukan periode dan tanggal bayar tiap transaksi antar-PT, pengingatnya, serta boleh-tidaknya saling hapus dan pelunasan sebagian — untuk semua PT atau satu PT pembayar. Pakai "saling hapus", bukan "netting", dan "tanggal tutup", bukan "cutoff", untuk teks baru | KF-T2 · Keuangan › Antar-PT › Jadwal Bayar |
| Aturan khusus | "Aturan khusus pelanggan ini" / "Aturan khusus barang ini" (judul bagian) · "Mengikuti aturan PT: {nilai}" · "Khusus pelanggan ini: {nilai} (aturan PT: {nilai})" · tombol "Atur khusus" / "Kembali ikut aturan PT" · "Bisa dibedakan per pelanggan — {n} pelanggan diatur khusus" | Nilai aturan Pusat Pengaturan yang berlaku hanya untuk satu pelanggan atau satu barang dan menang atas aturan PT-nya (mis. masa tenggang denda, toleransi selisih bayar, batas susut potong). Kosong = mengikuti aturan PT. Pakai "aturan khusus", bukan "override"/"lapisan pelanggan"; "barang" untuk teks baru (menu tetap "Produk") | KF-T5 · Penjualan › Pelanggan & CRM › detail pelanggan; Produk & Harga › Master Produk › ubah barang; kartu Pusat Pengaturan |
| Status rekonsiliasi transaksi kas | Lencana "Terekonsiliasi" · "Sebagian {rupiah}" (keterangan "Sudah dicocokkan {rupiah} dari {rupiah}") · "Belum" · tautan "Cocokkan di Rekonsiliasi Bank" · pesan 410 "Tanda rekonsiliasi manual sudah tidak dipakai. Cocokkan transaksi dengan mutasi bank di Keuangan › Rekonsiliasi Bank." · pesan 409 "Mutasi bank ini baru saja dilepas atau diubah proses lain. Muat ulang." | Seberapa jauh transaksi kas sudah dicocokkan dengan mutasi rekening koran: penuh, sebagian (angka yang sudah dicocokkan), atau belum sama sekali. Hanya lahir dari pencocokan di Rekonsiliasi Bank — tidak ada lagi tombol "Tandai". Pakai "Sebagian", bukan "parsial" | PK-21 · Keuangan › Kas & Bank › Rekening & Saldo (buku rekening), Rekonsiliasi Bank |
| Penerima & ambang pengingat | Kolom "Penerima" (mis. "Manajer", "Pemegang izin Tagihan Supplier — Bayar") dan "Ambang" (mis. "7 hari · 40 peringatan") + tautan "Ubah" di Penjadwal & Notifikasi · tabel "Penerima tiap pengingat" (kolom "Pengingat", "Cara menentukan": "Peran yang dipilih" / "Semua pemegang izin", "Peran", "Izin") | Siapa yang menerima tiap pengingat terjadwal dan batas kapan pengingat dikirim, untuk PT aktif (tabel PT menggantikan tabel grup). "Semua pemegang izin" = setiap akun aktif yang perannya memegang izin itu dan bertugas di PT dokumen. Pakai "ambang" (bukan "threshold") | KP-T7 · Pengaturan › Dokumen & Notifikasi › Pengingat Otomatis |
| Akun kontrol | Lencana "Akun kontrol" + petunjuk "Hanya berubah lewat dokumen {buku pembantu}" (Bagan Akun) · keterangan "Akun piutang, hutang, persediaan, dan antar-PT tidak ada di daftar ini karena saldonya dijaga dokumen. Koreksi lewat dokumennya." (Jurnal Manual Baru) · pesan 422 "Akun {kode} · {nama akun} adalah akun kontrol {buku pembantu} dan tidak menerima jurnal manual. Koreksi lewat {dokumen pengganti}." dan "Jurnal {nomor} berasal dari {sumber} dan menyentuh akun kontrol {buku pembantu}. Batalkan atau koreksi dokumen sumbernya; pembalikan manual ditolak." · pengaturan "Jurnal manual ke akun kontrol" (Tolak / Izinkan) | Akun buku besar yang saldonya dimiliki buku pembantu — piutang usaha, hutang usaha, persediaan, antar-PT — menurut Pemetaan Akun PT itu (termasuk akun lama di riwayat pemetaan). Hanya berubah lewat dokumennya; jurnal manual, reklasifikasi suspense, dan pembalikan manual jurnal otomatis ke akun itu ditolak kecuali pengaturan PT "Izinkan". Jangan memakai "control account" atau "akun rekonsiliasi" di layar | PK-36 · Jurnal & Buku Besar (Jurnal Manual Baru, Suspense, rincian jurnal), Bagan Akun, Pengaturan › Keuangan & Pajak |
| Jadwal teknis | "Jadwal teknis — tidak diubah dari layar." · "tiap [n] menit" / "tiap [n] jam" | Job penjadwal gerbang RFID yang selangnya dikunci (titik henti RFID); job lain diatur dalam satuan bawaannya (menit atau jam) | KP-T7 · Penjadwal & Notifikasi |
| Permintaan Internal (dari keranjang) | Tombol "Buat Permintaan Internal ({jumlah} {satuan})" di keranjang · berhasil "Permintaan Internal {nomor} dibuat — menunggu Admin Sales." · gagal "Permintaan gagal dibuat: {pesan}" | Stok PT sendiri kurang dan tersedia di PT lain: kasir mengajukan Permintaan Internal; Admin Sales menjadikannya transaksi antar-PT berharga kontrak. Menggantikan "Minta Transfer dari {PT}" (jalur transfer harga pokok, ditutup — 410 "Transfer antar-PT lewat jalur ini sudah ditutup. …"). Jangan memakai "transfer inter-company" di layar | PK-30 · Kasir (keranjang/checkout) |
| Panjang roll aktual (antar-PT) | Pengaturan "Bila panjang roll beda dari pesanan antar-PT" (pilihan "Dokumen menyesuaikan panjang roll yang dikirim" / "Tolak bila panjang roll tidak sama dengan pesanan") · rincian "Disesuaikan ke panjang roll aktual: {dari} → {ke} {satuan}, nilai {rupiah} → {rupiah}." · jurnal "Jurnal Penyesuaian Panjang Roll" · panel Posting Gagal "Penyesuaian Panjang Antar-PT" | Roll antar-PT dikirim utuh; jumlah & nilai dokumen kembar mengikuti panjang roll yang benar-benar pindah | PK-30 · Pengaturan › Pajak & pembukuan › Jual-beli antar-PT, rincian transaksi Antar-PT |
| Harga/PPN di luar kontrak | Label aksi "Ubah harga/PPN di luar kontrak" (izin `interco.override_terms`, modul "Transaksi Antar Badan Usaha") · isian "Alasan mengubah harga/PPN" · rincian "Harga/PPN di luar kontrak oleh {nama}: {alasan}" · "PT pembeli bukan PKP: PPN masukan {rupiah} tidak dapat dikreditkan." | Harga baris, mode harga, atau mode PPN yang berbeda dari kontrak internal & pengaturan PT penjual. Pesan 403: "Anda belum punya akses untuk mengubah harga atau PPN antar-PT di luar kontrak. Minta Admin menambahkan akses 'Transaksi Antar Badan Usaha'." Jangan memakai "override" di layar | PK-30 · form Transaksi Antar-PT Baru, rincian |
| Plafon (kredit) | "Plafon kredit" · "Plafon bawaan pelanggan baru" (Pengaturan) · pilihan "Ikut plafon bawaan PT" / "Plafon khusus pelanggan ini" / "Tanpa batas" · "Berlaku sampai" · "Plafon khusus berakhir {tanggal} — sekarang memakai bawaan PT" · lencana "ikut PT" / "khusus" | Batas piutang seorang pelanggan di SATU PT yang dipakai pemeriksaan kredit (status awas/diblokir). "Ikut PT" = plafon bawaan PT (0 = tanpa batas); "khusus" = angka pelanggan ini; "Tanpa batas" pilihan tersendiri, bukan angka 0. Pakai "plafon", bukan "limit"/"credit limit" untuk teks baru | CR-T1 · kartu pelanggan › Kredit, ringkasan kredit, Pengaturan › Pembayaran pelanggan |
| Profil kredit | Tab "Kredit" (kartu pelanggan) · judul "Profil kredit yang berlaku" · "Profil kredit di PT" · baris "Termin yang diizinkan", "Termin bawaan", "Tahan pesanan bila telat lebih dari", "Status kredit" ("Normal" / "Diblokir manual"), "Alasan blokir" · "belum dipakai saat pesanan dibuat" (termin) · memuat "Memuat profil kredit…" | Nilai kredit seorang pelanggan per PT: plafon, berlaku sampai, termin, hari telat yang menahan pesanan, dan blokir manual. Hanya berubah lewat pengajuan perubahan kredit. Pakai "profil kredit", bukan "credit profile"/"setelan kredit" | CR-T1 · kartu pelanggan › Kredit |
| Pengajuan perubahan kredit | Tombol "Ajukan perubahan" · "Ajukan & setujui" · pop-up "Ajukan perubahan kredit" (isian "Alasan pengajuan", "Lampiran (tautan)") · blok "Menunggu keputusan" · tombol "Setujui" / "Tolak" / "Batalkan pengajuan" · "Riwayat perubahan kredit" (kosong: "Belum ada perubahan kredit.") · antrean "Pengajuan perubahan kredit" (Kredit & Plafon) · nomor `{PT}/PKR-NNNNN` · pesan 409 "Masih ada pengajuan perubahan kredit yang menunggu keputusan untuk pelanggan ini." / "Pengajuan ini sudah diputus." / "Profil kredit sudah berubah sejak pengajuan dibuat. Buat pengajuan baru." · 400 "Isian tidak sah: {isian} — {sebab}." / "Alasan pengajuan wajib diisi (minimal 5 huruf)." · 410 "Plafon dan blokir kredit diubah lewat pengajuan perubahan kredit." | Dokumen usulan perubahan profil kredit (nilai lama → baru + alasan) yang diputus pemegang akses memutus pengajuan kredit (bawaan Admin & Manajer; Sales mengajukan saja). Satu pengajuan terbuka per pelanggan per PT; aturan "Ubah profil kredit pelanggan" di Kontrol dua orang menentukan boleh-tidaknya pengaju memutus sendiri | CR-T1 · kartu pelanggan › Kredit, Keuangan › Piutang › Kredit & Plafon |
| Perlakuan (alokasi biaya masuk) | Kolom "Perlakuan" (tabel alokasi voucher biaya masuk) berisi "Persediaan" · "Di makloon" · "Sudah keluar" · baris ringkas "Menambah nilai persediaan", "Menambah nilai barang di makloon", "Dibebankan ke HPP" / "Dicatat sebagai biaya masuk pembelian" · kalimat "Roll yang sudah terkirim ke pelanggan tidak menambah nilai persediaan; bagiannya langsung menjadi beban." · pengaturan "Biaya masuk untuk barang yang sudah terjual" | Ke mana bagian biaya angkut/bea satu roll dibukukan saat voucher disetujui: roll di gudang menambah nilai persediaan, roll di mitra makloon menambah nilai barang di makloon, roll yang sudah terkirim/diretur ke pemasok/dikirim antar-PT langsung menjadi beban (HPP, atau akun biaya masuk pembelian sesuai pengaturan PT). Bukan "treatment"/"HPP baru" | PK-26 · Pembelian › Hutang Pemasok › Landed Cost (HPP), Pengaturan › Aturan Pembelian & Makloon |
| Nilai buku roll | Baris "Nilai buku roll" dan "Selisih terhadap nota" (rincian retur beli yang disetujui) · keterangan "Selisih ini belum masuk jurnal karena akun \"Selisih nilai retur beli\" belum diatur di Pemetaan Akun." · kebutuhan akun "Selisih nilai retur beli" (Pemetaan Akun) | Nilai persediaan roll yang benar-benar keluar = panjang diretur × biaya roll (termasuk biaya masuk). Persediaan dikurangi sebesar nilai ini, bukan sebesar nota debit; beda keduanya (tanpa PPN) masuk akun selisih bila sudah dipetakan untuk PT. Bukan "HPP retur"/"book value" | PK-27 · Pembelian › Retur Beli, Pengaturan › Keuangan & Pajak › Pemetaan Akun |
| Roll berbiaya 0 | Bagian "Roll berbiaya 0" di tab rekonsiliasi persediaan · daftar "Masih di gudang" (Roll, Barang, PT, Sisa, Status) dan "Sudah terkirim" (Surat Jalan, Pesanan, Roll, Panjang, Tanggal) · "Memuat roll berbiaya 0…" · "Tidak ada roll berbiaya 0." | Roll tanpa biaya: di gudang tidak menambah nilai persediaan; yang terkirim keluar dengan HPP 0 (laba kotor terlihat lebih tinggi). Alat menemukan data biaya yang perlu dikoreksi; roll yang sudah dihapus-buku (scrap) tidak termasuk karena memang bernilai 0 | PK-27 · Keuangan › Jurnal & Buku Besar › Rekonsiliasi Persediaan |
| True-up persediaan | Tombol "Posting Saldo Awal" (tab rekonsiliasi persediaan) · dialog "GL Persediaan {PT} akan disamakan dengan nilai fisik roll ({rupiah}), dengan lawan akun Ekuitas Saldo Awal. Jurnalnya nyata dan masuk buku besar." · petunjuk mati "Pilih satu PT untuk memposting saldo awal." · pesan "True-up persediaan hanya untuk pengisian saldo awal. PT {nama} sudah punya transaksi persediaan; …" · pengaturan "True-up persediaan hanya untuk saldo awal" | Jurnal yang menyamakan saldo buku besar persediaan SATU PT dengan nilai roll, berlawan akun Ekuitas Saldo Awal. Hanya untuk pengisian saldo awal (K-06); selisih sesudah PT bertransaksi ditelusuri lewat "Jelaskan selisih" lalu dikoreksi di dokumennya. Bukan "penyesuaian stok" (itu stock opname) | PK-29 · Keuangan › Jurnal & Buku Besar › Rekonsiliasi Persediaan |
| Saldo awal persediaan | Jurnal bersumber "Saldo Awal Persediaan" · "True-up terakhir" · baris rekonsiliasi "Sinkron" / "Tidak sinkron" · banner "{n} PT belum sinkron: {nama PT}. Total selisih mutlak {rupiah}." | Nilai persediaan yang dibukukan saat PT mulai memakai aplikasi (impor stok awal). "Masa saldo awal" = PT belum punya jurnal persediaan selain jurnal saldo awal itu sendiri. "Sinkron" dinilai per PT: PT A lebih dan PT B kurang dengan jumlah sama tetap dua PT belum sinkron | PK-29 · Keuangan › Jurnal & Buku Besar › Rekonsiliasi Persediaan |

### 9.1 Modul akses & aksi pengganti nama peran (PR-T2)

Wewenang yang dulu ditentukan nama peran kini izin yang tampil di **Peran & Hak Akses** (`backend/access_modules.py`).
Label modul/sumber daya/aksi di bawah adalah teks layar editor peran; pesan 403 dipetakan pusat di PR-T6.

| Modul (grup) | Sumber daya — label | Aksi baru (label) |
|---|---|---|
| **Pengawasan Tim Sales & Kredit** (Penjualan) | `sales_force` — "Tim Sales: Target, Insentif & Penugasan"; `credit_override` — "Izin Kredit" | `sales_force.post` "Catat akrual ke buku besar", `sales_force.assign` "Pindahkan pelanggan ke sales lain" |
| **HPP & Margin Produk** (Alat, sensitif) | `costing` — "HPP & Margin Produk" | `view` — juga menentukan kolom biaya/HPP di jawaban server |
| **Beranda Manajer** (Alat) | `manager_home` — "Beranda Manajer" | `view` |
| **Kebersihan Data & Alat Sistem** (Organisasi, sensitif) | `system_tools` — "Kebersihan Data & Alat Sistem" | `configure` "Jalankan & kembalikan pembersihan, lepas kunci proses" |
| **Perangkat RFID & Handheld** (Gudang, sensitif) | `rfid_device` — "Perangkat RFID & Handheld" | `configure` "Daftarkan & atur perangkat", `revoke` "Cabut akses perangkat" |
| **Asisten Tanya KN** (Alat) | `ai` — "Asisten Tanya KN"; `ai_template` — "Templat Laporan Tanya KN" | `view_margin` "Lihat margin & laba kotor", `view_stock_value` "Lihat nilai persediaan", `ai.manage` "Lihat pemakaian & atur aturan asisten", `ai.configure` "Pengaturan teknis asisten & buka riwayat pengguna lain"; satu aksi per templat (label = judul templat) |

Aksi baru pada sumber daya lama: `rnd.manage_org` "Kelola divisi R&D", `rnd.report` "Laporan penilaian desainer & papan
SLA", `rnd.extend_rounds` "Buka ronde di atas batas", `goods_receipt.configure` "Ganti mode penerimaan",
`warehouse.configure` "Ubah struktur & profil gudang", `accounting.reopen` "Buka kembali periode & tembus blokir akun
sementara", `inspection.release` "Lepas / tolak tahanan barang", `product.retire` "Nonaktifkan / hapus permanen master",
`sales_return.treat_cutloss` "Pilih potongan cacat: masuk BS atau dibuang", `od_pricing.unlock` "Buka kunci harga final".
Pengaturan yang digantikan izin ini berstatus "tidak dipakai" dengan alasan "Diatur di Peran & Hak Akses › …"
(`ai.enabled_roles`, `ai.margin_roles`, `ai.stock_value_roles`, `returns.cutloss_treatment_roles`).

**Tingkat akses & modul organisasi (PR-T5).** Satu kamus label (`GET /api/access/labels`, sumber `access_modules.py`)
dipakai editor peran, pesan penolakan, dan jejak audit; perbaikan kata per label di PR-T6.

| Istilah | Teks layar | Arti |
|---|---|---|
| Tingkat akses | **Tidak ada** · **Lihat saja** · **Semua aksi** (dulu "Kelola penuh") | Hanya tingkat yang berlaku untuk modul itu yang ditawarkan. Modul tanpa aksi lihat = sakelar **Mati** · **Nyala** (mis. "Melihat grade, nomor lot & asal barang", "Perangkat RFID & Handheld"); modul yang satu-satunya aksinya lihat tidak punya "Semua aksi" (mis. "Pusat Persetujuan", "Beranda Manajer", "HPP & Margin Produk", "Laporan & Analitik"). Pesan 400: "Tingkat “{tingkat}” tidak berlaku untuk modul “{modul}”." |
| Sebagian | Lencana **"Sebagian ({n} dari {m} aksi)"** di kanan nama modul; tidak ada tombol tingkat yang menyala | Peran memegang sebagian aksi modul (diatur di **"Atur rinci"**, PR-T6; dulu "Menu, tab & aktivitas"). Kartu peran: "{n} semua aksi · {n} sebagian · {n} lihat · {n} tidak ada" |
| Tidak termasuk pada Lihat saja | "Tidak termasuk pada Lihat saja: {halaman}." | Halaman yang tidak punya aksi lihat ikut tercabut pada "Lihat saja" (mis. Periode & Tutup Buku, Amandemen Keuangan, Harga Pesanan Khusus) |
| Aksi berisiko | Ikon peringatan + petunjuk "Peran ini bisa {akibat}." · dialog simpan: "Perhatian — peran ini akan bisa: {akibat}; {akibat}." | Daftar `SENSITIVE_ACTIONS` (membuka periode, membayar pemasok, mengelola akun orang lain, …); hanya peringatan, izin tidak berubah |
| Modul organisasi | **Akun Pengguna** · **Peran & Hak Akses** · **Data PT** (KP-T9; dulu "Badan Usaha (PT)") · **Pusat Pengaturan** · **Penjadwal & Notifikasi Otomatis** | Pengganti modul gabungan "Pengaturan, Pengguna & Hak Akses": memberi "kelola akun" tidak lagi ikut memberi ubah peran, kelola PT, ubah pengaturan, dan penjadwal. Pesan 403 menyebut modul pemilik izinnya, mis. "Minta Admin menambahkan akses 'Pusat Pengaturan'." |

### 9.2 Sifat peran (PR-T4)

Empat hal yang dulu melekat pada nama peran dasar kini isian **Sifat peran** di editor Peran & Hak Akses
(`RoleTraitsPanel.jsx`; disimpan `permission_settings.role_traits`). Isian yang tidak diubah Admin tampil
"Mengikuti {peran dasar}" atau "Mengikuti bawaan sistem".

| Istilah | Teks layar | Arti |
|---|---|---|
| Cakupan data | Label isian **"Data yang terlihat"** · pilihan "Milik sendiri" / "Milik sendiri dan timnya" / "Semua di PT yang boleh dibuka" · keterangan "Berlaku untuk pelanggan, pesanan, pengajuan harga, prospek, pengiriman, dan permintaan desain." | Dokumen ber-pemilik siapa yang terlihat dan bisa diubah pemegang peran, di dalam PT yang boleh dibuka. "Timnya" = akun yang karyawannya berada di unit organisasi yang dikepalai karyawan pelaku. Pesan 403 bila diberi lebih luas: "Anda tidak bisa memberi cakupan data lebih luas dari cakupan peran Anda sendiri." Jangan memakai "scope" / "row-level" di layar |
| Halaman awal | Label **"Halaman awal"** · keterangan "Layar pertama setelah masuk." · pilihan yang izinnya belum dimiliki: "{layar} · Butuh akses yang belum dimiliki peran ini" | Layar pertama setelah masuk. Bila izin layar tersimpan dicabut, akun mendarat di Profil Saya. Pesan 400: "Halaman awal “{layar}” butuh akses yang belum dimiliki peran ini." |
| Kategori kerja | Label **"Kategori kerja"** · pilihan "Tidak ada" / "Sales" / "Sopir" / "Desainer" / "Petugas gudang" / "Pengawas" · kalimat akibat di bawah isian | Jenis pekerjaan pemegang peran: menentukan siapa yang muncul di daftar pilih sales/sopir/desainer, ikut papan peringkat, komisi dan akrual insentif, dibatasi lokasi kerja, dan **tata letak bawaan** Meja Saya. Peran tanpa kategori: Meja Saya berisi antrean yang izin kerjanya dipegang peran itu (G3-A); tanpa satu pun izin kerja antrean: "Peran Anda belum punya meja kerja. Buka menu yang tersedia di samping." |
| Ikut menerima notifikasi | Label **"Ikut menerima notifikasi untuk"** · keterangan "Notifikasi giliran tetap mengikuti izin." | Notifikasi yang dialamatkan ke peran bawaan yang dicentang ikut sampai ke pemegang peran ini |
| KPI & komisi sales lain | Label aksi "Lihat KPI & komisi sales lain" (modul Pesanan Penjualan) | Izin `order.view_sales_kpi`: memilih sales lain di dasbor Tim Sales. Tanpa izin ini (dan untuk peran bercakupan "milik sendiri") permintaan KPI sales lain menampilkan KPI dirinya |

### 9.3 Bahasa kartu Pengaturan (KF-T4)

Satu istilah untuk teks registry Pengaturan (label, penjelasan, dampak, contoh, pilihan) dan layar `settings-cfg-*` /
"Semua pengaturan". Ditegakkan penjaga `scripts/guardrails/verify_config_text.py` (INV-CFG-TXT, aturan T1–T7, 0
pelanggaran): label ≤ 45 huruf, tanpa label kembar, tanpa kata teknis/id/kode HTTP/kode keputusan, kunci angka
bersatuan, arti angka 0 ditulis, dan kata di kolom "Menggantikan" tidak dipakai (label juga tanpa "ambang", "SJ", "GRN";
frasa yang persis label menu dikecualikan). Singkatan PO, QC, HPP, RFID tetap.

| Dipakai | Menggantikan |
|---|---|
| **PT**; "grup" = semua PT; "Semua PT" · **antar-PT** · **pelanggan** (nama dagangnya boleh berlabel "nama toko / brand", PLG Tahap 1 — "toko" bukan pengganti kata pelanggan untuk orangnya) · **pemasok** ("mitra makloon" khusus makloon) · "PO kita" | entitas, badan usaha, perusahaan (badan hukum) · antar entitas · customer, pembeli · supplier, vendor · klien |
| **persetujuan / disetujui** · **penyetuju** · **pengaju** | ACC (kecuali nama status tercetak di layar R&D), approval, disahkan · approver · pengusul |
| **Manajer** · **Admin (Direksi)** saat pertama disebut, lalu "Admin" · **peran** · **bawaan** | manager · Direksi, pemilik, owner · role · default |
| **toleransi** (selisih yang dimaafkan) · **batas** (angka tertinggi/terendah) · "**mulai** (nilai)" untuk persetujuan | ambang |
| **Biarkan / Beri peringatan / Tolak** (atau **Tahan** untuk barang); **ditolak** = aksi dibatalkan, **ditahan** = menunggu keputusan · **aktif / mati** | enam susunan kata lama; blokir, blok keras, block · hidup, nyala, OFF, nonaktif |
| **pesanan** · **PO**, **permintaan pembelian** · **jumlah** | SO, order, Sales Order · Purchase Order, PR, Purchase Requisition · qty |
| **tagihan** · **Faktur Pajak** (hanya pajak) · **kwitansi** · **surat jalan** (ditulis lengkap) · **penerimaan barang** | invoice, bill, faktur (bukan pajak) · SJ · GRN, GR, Barang Masuk (kecuali nama menu) |
| **syarat bayar**; "tempo" = lama kredit · **koreksi dokumen** · **pengembalian dana** · **saldo pelanggan** (nama akun Store Credit tetap, §4.5) · **biaya pokok (HPP)** | term, termin · amandemen · refund · deposit · WAC |
| **peringatan** (muncul saat itu) · **pengingat** (kiriman terjadwal) · "dalam … hari" · **dinaikkan ke atasan** · **tingkat** | warn · jendela, rentang, horizon · eskalasi · jenjang, level |
| **putaran** · **sample** · **departemen** (SDM; "divisi" hanya matriks R&D) · **penggajian / slip gaji** · **stok** / "persediaan" (nilai di pembukuan) · "**dicatat di pembukuan**" · **produk** (master) / **barang** (fisik) | round, ronde · sampel · payroll · jurnal, GL, Dr/Cr, posting · SKU, artikel (di label; "artikel" = induk produk tetap dipakai, §9.35–§9.36) |
| **Pengaturan** (menu), **pengaturan** (satu kartu), "Semua pengaturan" · "**Berlaku untuk**" | Pusat Pengaturan, setting, konfigurasi, setelan · cakupan, level, lapisan |

Teks layar baku:

| Istilah | Teks | Arti |
|---|---|---|
| Berlaku untuk | "Semua PT (aturan grup)" / "Satu PT" + "Pilih PT…" · pita "Anda sedang mengubah aturan grup — berlaku untuk semua PT yang tidak punya nilai sendiri." / "Anda sedang mengubah nilai khusus {PT}. PT lain tidak terpengaruh." / "Pilih PT dulu supaya perubahan tersimpan pada PT yang benar." | Lapisan yang diubah. Pada aturan grup kartu menampilkan nilai grup dan "PT dengan nilai sendiri: {PT} = {nilai}" |
| Asal nilai | lencana "Bawaan sistem" · "Aturan grup" · "Khusus {nama PT}" · "Mengikuti nilai grup" | Dari mana nilai yang berlaku datang |
| Ikuti nilai grup | tombol "Ikuti nilai grup" · dialog "'{label}' untuk {PT} kembali mengikuti nilai grup ({nilai grup}). Nilai khusus {PT} ({nilai sekarang}) dicabut." | Mencabut nilai khusus PT (`POST /api/config/values/clear`); alasan bawaan "Kembali mengikuti nilai grup" |
| Pakai nilai bawaan sistem | "Pakai nilai bawaan sistem" (aturan grup) / "Pakai nilai bawaan sistem untuk PT ini" · dialog menyebut nilai bawaan dan akibatnya | Menulis nilai bawaan pada lapisan itu (`/values/reset`); untuk PT, PT itu tidak lagi mengikuti grup. Alasan bawaan "Dikembalikan ke nilai bawaan sistem". Kunci berisiko tinggi tanpa alasan → "'{label}' berisiko tinggi — alasan wajib diisi." Jangan menulis "Default" |
| Lanjutan (teknis) | blok tertutup "Lanjutan (teknis): {sub-judul}" · tombol kartu "Detail teknis" | Sub-judul `advanced` (model & anggaran AI, baca surat jalan otomatis, RFID & proses macet) dan kunci/berkas pemakai |
| Kesehatan Pengaturan | tab "Kesehatan Pengaturan" · kolom "Tersambung ke sistem?" | Pengganti "Kesehatan Konfigurasi", "Status wiring" |
### 9.3 Peran dasar, ringkasan peran, dan pesan penolakan (PR-T6)

| Istilah | Teks layar | Arti |
|---|---|---|
| Peran dasar | Isian **"Peran dasar"** (hanya peran kustom; pilihan "Tanpa peran dasar" + peran bawaan selain Admin) · keterangan "Menentukan nilai awal halaman awal, data yang terlihat, kategori kerja, dan menu warisan. Tidak menyalin hak akses." · konfirmasi "Ganti peran dasar ke {peran}?" | Sumber nilai awal sifat peran dan menu warisan; bisa diganti kapan saja tanpa mengubah izin. Lintas PT tidak ikut berganti. Pengganti istilah lama **"peran acuan"** / **"template"**. Pesan 400: "Peran dasar hanya bisa diatur pada peran kustom." · "Peran Admin tidak bisa dijadikan peran dasar." · "Peran dasar tidak dikenal." |
| Salin hak akses dari… | Isian **"Salin hak akses dari…"** · keterangan "Hanya menyalin centang; boleh diubah setelahnya." | Menyalin centang izin peran lain ke peran yang sedang disunting; tidak mengubah peran dasar maupun lintas PT |
| Ringkasan peran | Panel **"Ringkasan peran"** di editor: "Halaman awal: …" · "Data yang terlihat: …" · "Kategori kerja: …" · "PT: semua PT aktif" / "PT: hanya yang ditugaskan per akun" · "Batas persetujuan: {jenis dokumen} — {jenjang}, sampai Rp … / tanpa batas" atau "Mengikuti tingkat {peran}; diatur di Aturan Persetujuan." · "**{modul}** — {halaman}: bisa {aksi}; tidak bisa {aksi}." · "Perhatian — peran ini bisa: …" · "Mengikuti peran dasar: …" | Jawaban "peran ini akhirnya bisa apa" sebelum disimpan (`POST /api/access/roles/preview` → `summary`; `GET /api/access/roles/{id}/summary`). Formulir akun menampilkan versi pendeknya + tautan **"Lihat hak peran ini"** |
| Mode baca | Judul **"Lihat Hak Akses · {peran}"** · tombol **"Tutup"** | Pemegang `permission.view` tanpa `permission.update`: semua isian mati, tanpa simpan, hapus, kembalikan, dan pindah akun |
| Riwayat peran | Tab **"Riwayat"** di editor: Waktu (WIB) · Oleh · Perubahan · Akun terdampak; kosong "Belum ada perubahan tercatat." | Dari jejak audit (`role_access_updated`, `role_access_reset`, `custom_role_created` "Peran dibuat", `custom_role_deleted` "Peran dihapus", `role_users_moved` "Akun dipindahkan ke peran lain") |
| Tinjau penugasan PT | Dialog **"Tinjau penugasan PT"** + tombol **"Buka Akun & Akses"** | Sesudah lintas PT sebuah peran dimatikan: akun peran itu yang masih ditugaskan ke lebih dari satu PT. Penugasan tidak diubah otomatis |
| Pesan penolakan (Z6) | "Anda belum punya akses untuk {melihat/membuat/mengubah/menghapus/menyetujui/menolak/mencatat ke buku besar/membayar/membatalkan/mengekspor/mengatur/melepas} {halaman}. Minta Admin menambahkan akses '{modul}'." · aksi lain: "… untuk melakukan “{aksi}” pada {halaman}. …" · beberapa izin: "Anda belum punya akses ke layar ini. Minta Admin menambahkan salah satu akses: '{modul}', '{modul}'." | Pengganti "Permission ditolak: x.y" (`dependencies.denied_message`). Kode izin hanya di header `X-Permission-Denied` untuk alat uji |
| Peran berubah | Pemberitahuan "Peran Anda berubah menjadi {peran}." · alasan cabut sesi "peran berubah" (dulu "role berubah") | Peran akun diganti di tengah sesi → layar pindah ke halaman awal peran baru |

Label kamus server yang diganti (lampiran B §7): halaman `marketing` "Marketing & Sosial Media" (dulu "Pemasaran"),
`goods_receipt` "Kedatangan Barang" (dulu "… (GRN)"), `internal_request` "Permintaan Internal Antar PT" (dulu "… (PIN)"),
`sample_order` "Pesanan Sample" (dulu "… (SOS)"), `rfq` "Permintaan Penawaran Harga" (dulu "RFQ / Penawaran"),
`landed_cost` "Biaya Masuk Barang" (dulu "Landed Cost"), `wms` "Operasi Gudang" (dulu "… (WMS)"); aksi `close` "Tutup
penerimaan", `count` "Hitung fisik", `review` "Periksa hasil hitung", `set` "Tetapkan harga internal", `pegging` "Kaitkan
stok ke pesanan", `dispatch` "Berangkatkan kiriman", `generate` "Buat label", `void` "Batalkan (void)", `override` "Ubah
pesanan yang sudah terkunci", `hold` "Tahan", `random_check` "Cek acak", `scan` "Pindai", `manage_bom` "Kelola resep
produksi", `manage_payroll` "Kelola gaji", `release` "Lepas / rilis"; modul `warehouse_ops` "Operasi Gudang", `rnd`
"Pengembangan Produk & Sample", `petty_cash` "Kas Kecil (pengajuan dana & pertanggungjawaban)". Teks tombol editor
"Menu, tab & aktivitas" → **"Atur rinci"**.

### 9.4 Menu keuangan & SDM (MN-T1)

Label menu dan tab baru sesudah penggabungan menu (`docs/blueprint/unit/MN-T1.md`; susunan lengkap: KN_13 bagian
"MENU KEUANGAN, AKUNTANSI & PAJAK, DAN SDM"). Istilah baku tetap: **PT** (bukan "Entitas"/"Badan Usaha" di menu
keuangan — "Antar Entitas (Grup)" → **Antar-PT**) dan **pemasok** (bukan "supplier" — "Tagihan Supplier" → **Tagihan**
di bawah menu **Hutang**; label izin server `vendor_bill` tetap "Tagihan Supplier" sampai kamus izin diganti).

| Label baru | Dulu | Tempat |
|---|---|---|
| **Beranda Keuangan** › **Perlu Tindakan** · **Posisi** · **Analisis** | Dasbor Keuangan (Posisi & Kontrol · BI Keuangan) + menu lepas "Meja Finance" | Keuangan |
| **Piutang** › **Saldo & Umur** · **Penagihan & Penerimaan** · **Rencana & Denda** · **Titipan & Saldo Kredit** · **Kredit & Plafon** · **Kasus** | Piutang, sub-tab CRM "Penagihan" & "Persetujuan Kredit", Rencana Bayar, Uang Muka Pelanggan, Saldo Kredit, Kasus Keuangan | Keuangan |
| Chip **Titipan pelanggan** · **Saldo kredit** | menu "Uang Muka Pelanggan" · "Saldo Kredit" | Piutang › Titipan & Saldo Kredit |
| **Hutang** › **Tagihan** · **Kontrabon** | Pembelian › Hutang Pemasok › Tagihan Supplier · Kontrabon (Tukar Faktur) | Keuangan |
| **Kas & Bank** › … · **Rekonsiliasi** · **Kas Kecil** | Rekonsiliasi Bank; Kas & Aset › Kas Kecil | Keuangan |
| Chip **Pengajuan dana** · **Pertanggungjawaban** · **Hutang reimburse** | tab Pengajuan Dana (PD) · Pertanggungjawaban · Hutang Reimburse | Kas & Bank › Kas Kecil |
| **Antar-PT** | Antar Entitas (Grup) | Keuangan |
| **Buku Besar** › **Jurnal** · **Bagan Akun** | Jurnal & Buku Besar · Chart of Accounts | Akuntansi & Pajak |
| **Tutup Buku** › **Daftar Periksa & Tutup** · **Buka Periode** · **Posting Gagal** | tiga entri terpisah | Akuntansi & Pajak |
| **Laporan** › … · **Profitabilitas** · **Proyeksi Kas** · **Anggaran** · **Konsolidasi** | Profitabilitas & Margin · Proyeksi Arus Kas · Anggaran vs Realisasi · Konsolidasi Grup | Akuntansi & Pajak |
| **Pajak** › … · **PPN & PPh** | Pajak (PPN & PPh) | Akuntansi & Pajak |
| **Penggajian** › **Proses Gaji** | Payroll Run | SDM |
| **Kinerja & Insentif** › **Capaian** · **Lembar Insentif** · **Skema & Tarif** · **Target Sales** · **Aturan Insentif** · **KPI Karyawan** | SDM › KPI (KPI Karyawan (manual)); sub-tab CRM "Kinerja Sales" & "Skema (Arsip)"; Pengaturan › Penjualan › Komisi & Insentif | SDM |

Nama lama tetap bisa dicari di palet Ctrl+K ("{nama lama} → kini di {menu} › {tab}", `config/viewAliases.js`).
Jangan memakai "Dashboard", "BI", "Payroll Run", "Chart of Accounts", "Store Credit" pada label menu baru.

### 9.5 Menu Pengaturan sembilan hub & satu istilah "PT" (KP-T9)

Susunan lengkap: KN_13 bagian "MENU PENGATURAN (KP-T9)". Istilah baku **PT** di tiga berkas menu (`navStructure.js`,
`hubTabs.js`, `navMeta.js` — dijaga `scripts/check_nav_map.py` CHECK 6), katalog modul akses, dan pemilih PT; satu-satunya
pengecualian nama hub **"Perusahaan (PT)"**. Teks letak di layar ditulis "Pengaturan › {hub} › {tab}".

| Label baru | Dulu | Tempat |
|---|---|---|
| **Perusahaan (PT)** › **Profil PT** · **Kesiapan PT** · **Master per PT** | Perusahaan & Akun › Badan Usaha & Akses (tab dalam Badan Usaha, Kesiapan) · Master Data › Master per Badan Usaha | Pengaturan |
| **Pengguna & Hak Akses** › **Akun** · **Peran & Hak Akses** · **Cek Peran** | tab dalam Badan Usaha & Akses (Akun & Akses, Peran & Hak Akses, Cek Peran) | Pengaturan |
| **Persetujuan** › … · **Persetujuan R&D** | Divisi & Persetujuan R&D | Pengaturan |
| **Penjualan** › … · **Alasan Koreksi** | Label Alasan Amandemen | Pengaturan |
| **Gudang, Pembelian & Produksi** › … · **Penerimaan Barang** · **Grade Mutu** · **Aturan Pembelian & Makloon** · **R&D & Desain** | Gudang & Mutu (Penerimaan & OCR, Master Grade Mutu) · hub Pembelian & Produksi · hub R&D | Pengaturan |
| **Keuangan & Pajak** › … · **Bank** | Aturan & Template Bank | Pengaturan |
| **SDM** › **Aturan SDM & Penggajian** · **Shift & Lokasi Absen** · **Mesin Absen** | SDM & Penggajian · Shift & Geofence · Integrasi & Sistem › Perangkat (tab dalam Mesin absen) | Pengaturan |
| **Dokumen & Notifikasi** › **Template Dokumen** · **Pengingat Otomatis** · **WhatsApp** · **Penomoran Dokumen** | Dokumen & Cetak · Notifikasi & Penjadwal › Penjadwal & Notifikasi (tab dalam Job/Riwayat, WhatsApp) | Pengaturan |
| **Sistem** › **Integrasi & Audit** · **Perangkat RFID** · **Kamus Aturan Kain** · **Impor Data Awal** · **AI & Tampilan** · **Cari Semua Pengaturan** | Integrasi & Sistem (Perangkat, Semua pengaturan) · Master Data (Registri Domain, Impor Dataset Klien) | Pengaturan |
| **Semua PT** (pemilih PT, mode hanya lihat) · teks cadangan **PT** | "Semua Entitas" · "Badan usaha" | kepala aplikasi |
| **Transaksi Antar-PT** · **Data PT** · sumber daya izin **PT** | "Transaksi Antar Badan Usaha" · "Badan Usaha (PT)" · "Badan Usaha" | katalog modul akses (editor peran, pesan 403) |
| **Harga per PT** · **Transfer Antar-PT** · **Akun Sosmed · per PT** · kicker **Antar-PT** | Harga per Badan Usaha · Transfer Antar-Entitas · … per Badan Usaha · Antar Entitas | menu & judul halaman |

Nama hub/tab lama tetap bisa dicari di palet Ctrl+K: "Badan Usaha & Akses", "Pembelian & Produksi", "Master Data",
"Notifikasi & Penjadwal" (`config/viewAliases.js`, `since: "KP-T9"`). Kata "entitas"/"badan usaha" **di dalam** layar
(selain menu dan pemilih PT) diganti unit pemilik layarnya.

### 9.6 Nama dokumen & panel relasi (PK-44)

Satu dokumen satu nama — di peta Jejak Dokumen (`services/doc_refs_service.py::DOC_TYPES`), bilah aksi dokumen, dan teks
baru. Menu & layar lain yang masih memakai nama lama diganti unit pemilik layarnya (MN-T1 untuk menu).

| Istilah | Teks | Arti · bedakan dari | Unit · tempat |
|---|---|---|---|
| Tagihan Pemasok | "Tagihan Pemasok" | Faktur/tagihan yang diterima dari pemasok dan menjadi hutang usaha (`vendor_bill`). Jangan memakai "Tagihan Supplier", "Vendor Bill", "Faktur Supplier" pada teks baru | PK-44 · Jejak Dokumen, bilah aksi rincian tagihan |
| Kontrabon | "Kontrabon (Tukar Faktur)" | Dokumen tukar faktur: banyak tagihan pemasok satu siklus digabung jadi satu tanda terima dan satu pembayaran. **Bukan** tagihan — jangan menulis "Tagihan … (Kontrabon)" | PK-44 · Jejak Dokumen, Hutang › Kontrabon |
| Uang Muka Pelanggan | "Titipan pelanggan" / "Uang Muka Pelanggan" | Uang PELANGGAN yang diterima lebih dulu (titipan, belum dialokasikan ke tagihan). Bedakan dari Pengajuan Dana (PD) | PK-44 · Piutang › Titipan & Saldo Kredit |
| Uang Muka Pemasok · Jaminan · Potong uang muka | Dokumen "Uang Muka Pemasok" (nomor `UMP-`) · panel "Uang muka ke pemasok" / "Uang muka & jaminan" (pemasok non-produk) · tombol "Beri uang muka", "Ajukan", "Setujui", "Bayar", "Catat pengembalian", "Hanguskan" · status "Draf · Diajukan · Disetujui · Dibayar · Habis · Ditolak · Dibatalkan" · form Bayar pemasok "Dipotong uang muka" + alasan wajib bila potongan diturunkan | Uang PERUSAHAAN yang dibayar lebih dulu ke PEMASOK / mitra makloon tanpa PO atau tagihan. **Uang muka** dipotong otomatis saat membayar tagihan berikutnya pihak itu di PT yang sama (atau saat faktur jasa makloon dicocokkan, atau lewat kontrabon); **jaminan** (deposit sewa, jaminan jasa — hanya pemasok non-produk) tidak pernah dipotong otomatis: selesai dengan **pengembalian** (kas masuk) atau **hangus** (dibebankan ke akun beban pilihan, persetujuan seperti tagihan biaya). Bedakan dari Uang Muka Pelanggan (uang pelanggan) dan Pengajuan Dana (kasbon karyawan) | G5-B · rincian Hutang per Pemasok, Pemasok Non-produk, Makloon 360, form Bayar pemasok |
| Pengajuan Dana (PD) · Pertanggungjawaban Dana (LPJ) | "Pengajuan Dana (PD)" · "Pertanggungjawaban Dana (LPJ)" | Kasbon KARYAWAN (uang perusahaan yang dicairkan ke karyawan) dan laporan pemakaiannya. LPJ selalu berinduk PD. Bedakan dari Uang Muka Pelanggan | PK-44 · Jejak Dokumen, Kas & Bank › Kas Kecil |
| Pengembalian sisa (uang muka) | Ringkasan LPJ "Sisa Harus Dikembalikan" (sisa terbuka) · "Sisa Dikembalikan · {nomor kas}" (sudah diterima) · "Sisa Uang Muka" (LPJ belum disetujui) · "Kekurangan Dana" · tombol & pop-up "Terima Pengembalian Sisa {rupiah}" (Jenis kas · Rekening · Tanggal) · konfirmasi "Terima {rupiah} dari {karyawan} ke {rekening} · {PT}?" · pesan "LPJ {nomor} tidak punya sisa uang muka yang belum dikembalikan." | Uang muka KARYAWAN yang tidak terpakai dan dikembalikan ke kas perusahaan sesudah LPJ disetujui (kas masuk, menutup uang muka PD sampai nol). **Bukan** "pengembalian dana" (refund ke pelanggan/antar-PT) dan bukan hutang reimburse (kelebihan pengeluaran yang dibayar ke karyawan) | PK-24 · Kas & Bank › Kas Kecil |
| LPJ terkunci · Perbaiki & Ajukan Lagi | 409 "LPJ {nomor} sudah diajukan, jadi isinya tidak bisa diubah. Minta penyetuju menolaknya bila perlu diperbaiki." · 409 "LPJ {nomor} belum diajukan." · tombol "Perbaiki & Ajukan Lagi" (LPJ ditolak, hanya pembuatnya) · status "Menunggu jurnal" (disetujui, jurnal belum terbit) · 400 "Lampirkan minimal satu bukti pengeluaran sebelum mengajukan LPJ." | Isi & lampiran LPJ hanya bisa diubah selagi draf; LPJ yang ditolak dibuka lagi oleh pembuatnya | PK-24 · Kas Kecil › Pertanggungjawaban |
| Pelunasan Antar-PT | "Pelunasan Antar-PT" | Dokumen pelunasan saldo antar-PT (termasuk saling hapus). Jangan memakai "Settlement Antar-PT (Netting)" pada teks baru | PK-44 · Jejak Dokumen, Antar-PT |
| Dokumen Terkait | Judul panel "Dokumen Terkait" · tombol "Lihat seluruh jejak" · tombol "Buka" · "Tanpa akses lihat" · garis tahapan ("{tahap} · {n}" / "{tahap} · belum") | Satu-satunya panel relasi di rincian dokumen: dokumen asal ("Berasal dari") dan turunan ("Menurunkan"), plus garis tahapan pesanan/PO. "Tanpa akses lihat" = peran tidak memegang izin lihat modul dokumen itu (PK-17) | PK-44 · rincian pesanan, PO, tagihan pemasok, kontrabon, penerimaan barang |
| Cetak Dokumen | Judul panel "Cetak Dokumen · …" | Daftar dokumen cetak turunan (surat pengambilan, daftar kemasan, surat jalan, bukti terima). Bukan panel relasi | PK-44 · rincian pesanan & PO |
| Muatan · Surat Jalan per muatan · Pengiriman ke-n | "Kirim {n} roll" · "· Pengiriman ke-{n}" · meta cetak "Pengiriman ke-{n} · {nomor SO}" · "Belum diangkut logistik" | Muatan = barang satu pesanan dari satu gudang yang naik satu kendaraan; satu muatan = satu Surat Jalan bernomor sendiri (keputusan pemilik O13), berisi roll yang tercentang saat Kirim ditekan (PP-03, A08). "Pengiriman ke-n" = urutan Surat Jalan pesanan itu menurut waktu terbit. Satu nomor Surat Jalan hanya naik satu pengiriman | G1-E · Ambil & Kirim, rincian pesanan, Logistik |
| Dikirim dengan · Ikut perjalanan · Susulan | "Truk sendiri" · "Ekspedisi" · "Diambil pelanggan" · "Ikut JLN-00316, 1 pesanan sudah di truk ini." · "Buat perjalanan baru" | Pilihan pertama di layar Kirim. Ekspedisi tidak meminta truk atau sopir; Diambil pelanggan tidak meminta apa pun. Truk dan sopir yang sama hari itu dan belum berangkat = satu perjalanan. Barang susulan pesanan yang sama ikut truk itu dengan surat jalannya sendiri | PP-03 · Barang Keluar, HP gudang |
| Minta izin kirim · Beri izin | Tombol "Minta izin kirim" · "Izin sudah diminta …" · "Ingatkan lagi" · tombol lonceng "Beri izin" | Untuk roll yang belum bertag atau belum dicek muat. Diminta petugas gudang, diberikan pemegang izin menyetujui di Gudang beserta alasannya, hanya untuk roll yang disebut. Jangan memakai "override" atau "Final Loading Check" di layar | PP-03 · Barang Keluar, HP gudang, lonceng |
| Lampiran · Daftar Kemasan | "Lampiran {x}/{y} · Daftar Kemasan {nomor SJ}" · "Roll {a}–{b} dari {n}" · meta "Lampiran: {y} lembar daftar kemasan · {n} roll" | Halaman lampiran Surat Jalan berisi roll yang benar-benar dimuat (no roll, kode, nama, warna, lot, grade & berat bila ada); bukan dokumen bernomor sendiri | G1-E · cetak Surat Jalan |
| Rekap Pengiriman | Jenis cetak "Rekap Pengiriman" · tabel "Per barang", "Status per roll" · total "Dipesan · Terkirim · Diterima pelanggan · Belum dikirim" | Ringkasan per pesanan: daftar Surat Jalan (ke-1 … ke-n), sisa per barang, dan status setiap roll. **Bukan** Surat Jalan; pengganti "Surat Jalan Pengiriman" & "Daftar Kemasan" tingkat pesanan | G1-E · Cetak Dokumen pesanan, Pusat Dokumen |
| Manifest Kendaraan | Jenis cetak "Manifest Kendaraan" · tabel "Roll per Surat Jalan" · tanda tangan "Petugas Gudang" & "Sopir / Pengangkut" | Satu lembar per pengiriman logistik (nomor LG): semua Surat Jalan yang naik kendaraan itu (bisa beberapa pesanan) + jumlah roll per Surat Jalan | G1-E · Logistik › rincian pengiriman |
| Kembali ke … | Bilah "← Kembali ke {layar asal}" (mis. "Kembali ke Jejak Dokumen", "Kembali ke Dasbor Keuangan") | Muncul sesudah melompat ke dokumen dari Jejak Dokumen, panel Dokumen Terkait, atau kartu angka; membawa kembali ke layar asal (jejak yang sama). Hilang saat memilih menu lain | PK-44 · semua layar tujuan tautan dokumen |
| Dokumen tidak ditemukan | "Dokumen {nomor} tidak ditemukan di PT ini." | Tautan dokumen menunjuk dokumen yang tidak ada atau di luar PT aktif; layar tujuan menulis ini (bukan layar kosong) | PK-44 · layar tujuan tautan dokumen |

### 9.7 Pajak keluaran: aturan pajak per PT dan data pajak pelanggan (TX-T1)

Istilah layar Pengaturan › Keuangan & Pajak › Aturan Keuangan & Pajak (sub-judul Pajak), form pelanggan (bagian "Data pajak"), checkout, Faktur Keluaran, dan detail pesanan
(`docs/blueprint/unit/TX-T1.md`, K-33). Hal peraturan (faktor, daftar kode) menunggu konfirmasi konsultan pajak.

| Istilah | Teks layar | Arti |
|---|---|---|
| **DPP nilai lain** | "Pakai DPP nilai lain" · "Faktor DPP nilai lain — pembilang / penyebut" · baris rincian "DPP nilai lain (11/12)" | Dasar pengenaan pajak = pecahan × harga jual (bawaan 11/12, sehingga PPN efektif 11 % walau tarif 12 %). Pecahan ditulis dari aturan dokumennya, bukan dari pengaturan hari ini. Jangan menulis "DPP Nilai Lain" berhuruf besar di label baru |
| **kode transaksi** | "Kode transaksi faktur yang dipakai" · "Kode transaksi bawaan" · "Kode transaksi bawaan saat DPP nilai lain" · pilihan "Ikut PT" di data pelanggan · galat "Kode transaksi {kode} tidak dipakai PT ini." | Dua angka di depan nomor seri Faktur Pajak (01, 04, …). Daftar per PT; bawaan faktur = kode pelanggan, lalu bawaan PT menurut DPP nilai lain |
| **aturan pajak saat terbit** | Rincian faktur "Aturan pajak saat terbit" (tarif, DPP nilai lain, pembulatan, harga, "Aturan berlaku pada") · detail pesanan "Aturan pajak: …" · faktur lama "Faktur ini terbit sebelum aturan pajak disimpan bersama faktur: …" | Potret aturan yang dipakai saat dokumen dibuat. Mengubah atau menjadwalkan pengaturan pajak tidak mengubah dokumen yang sudah ada |
| **pembulatan PPN** | "PPN dibulatkan per" [Per dokumen · Per baris] · "PPN dibulatkan ke" [Dua angka di belakang koma · Rupiah penuh] | Per dokumen = dari total; per baris = tiap baris lalu dijumlah |
| **Data pajak** (pelanggan) | "Identitas pajak" [NPWP · NIK] · "Nama di faktur pajak" · "Alamat di faktur pajak" · "Status PKP pelanggan" [Belum diisi · PKP · Bukan PKP] · "Selalu minta faktur pajak" · peringatan "{NPWP/NIK} berisi {n} angka; biasanya … angka." | NPWP tetap disimpan di data pelanggan; nama/alamat kosong = nama toko dan alamat utama. Peringatan bentuk tidak menghalangi simpan |
| **Data pajak belum lengkap** | lencana ikon + "Data pajak belum lengkap" · "Identitas pajak (NPWP/NIK) belum diisi" · "Alamat pajak belum diisi" | Faktur tetap terbit; kekurangan ditandai di faktur |
| **Pesanan tanpa PPN** | sakelar "Pesanan tanpa PPN" + isian wajib "Alasan tanpa PPN" (checkout) · detail pesanan "Pesanan tanpa PPN — dibuat {nama}. Alasan: …" | Hanya pemegang akses pesanan tanpa PPN di PT PKP; alasan minimal 10 huruf |
| **belum dipakai mesin** | lencana di form produk: "Perlakuan PPN" [Kena PPN · Dibebaskan · Tidak dipungut] · "Kode barang pajak" | Disimpan untuk persiapan; PPN per barang belum dihitung (L5) |

### 9.8 Asisten Keuangan di Tanya KN (AG-T2, AG-T3)

Istilah mode Keuangan di Tanya KN, sakelar akun di Pengaturan › Akun & Akses, dan pengaturan penyamaran nama
(`docs/blueprint/unit/AG-T2.md`, K-15, K-43, K-45).

| Istilah | Teks layar | Arti |
|---|---|---|
| **Asisten Keuangan** | pilihan Mode "Umum" · "Keuangan" di kotak tanya · kicker jawaban "Asisten Keuangan" · sakelar akun "Asisten Keuangan" + "Mati = akun ini tidak bisa bertanya soal keuangan lewat Tanya KN." · akses peran "Asisten Keuangan" ("Bertanya soal keuangan lewat Tanya KN") | Mode Tanya KN yang menjawab soal jurnal, laporan keuangan, piutang, hutang, kas, periode, antar-PT, pajak, dan anggaran dengan membaca layar yang sama dengan pengguna. Butuh akses peran **dan** sakelar akun yang dinyalakan pemilik |
| **Menjawab untuk** | banner "Menjawab untuk: {nama PT}" · gabungan "Semua PT — angka gabungan belum dieliminasi" | PT yang angkanya dipakai jawaban (PT aktif di kepala aplikasi). Pada Semua PT angkanya penjumlahan tanpa eliminasi antar-PT (K-15) |
| **Memeriksa angka** | status "Memeriksa angka…" · lencana "Angka diperiksa: semua cocok dengan data" / "Angka tidak bisa dipastikan" · kalimat "Saya tidak bisa memastikan angka untuk pertanyaan ini. Data yang berhasil diambil ada di tabel di bawah." | Jawaban mode Keuangan baru ditampilkan sesudah setiap angkanya cocok dengan data yang diambil; bila tetap tidak cocok, teks diganti kalimat baku dan tabel datanya tetap tampil |
| **Sumber** | bagian "Sumber": "{judul} · {PT} · {periode}", catatan di bawahnya, tombol "Buka di layar" | Data yang dipakai jawaban, disusun server (bukan ditulis asisten); tombol membuka layar laporannya |
| **Samarkan nama pihak** | pengaturan "Samarkan nama pihak yang dikirim ke asisten" | Nama pelanggan, pemasok, dan karyawan diganti kode (mis. "PLG-001") sebelum dikirim ke penyedia model, lalu dikembalikan ke nama asli di layar. Nominal dan nama PT tetap dikirim. Diatur per PT |
| **Paket tutup buku** | kartu "Paket tutup buku" (grup Keuangan tab Laporan) · "Bulan" · tombol "Buat paket" · "Menyusun paket… (i dari 12)" · lembar "Disertakan" / "Tidak disertakan — {alasan}" · "Unduh Excel" (AG-T4) | Satu berkas Excel satu bulan untuk satu PT: laporan utama, umur piutang dan hutang, pencocokan, antar-PT, kas & bank, posting gagal, jurnal manual, status periode — angka sama dengan layarnya. Lembar yang layarnya tidak boleh Anda buka ditulis "Tidak disertakan" |
| **Pencocokan** | lembar "Pencocokan": kolom "Hal" · "Buku besar" · "Buku pembantu" · "Selisih" · "Akun kontrol belum dipetakan" (AG-T4) | Saldo akun kontrol buku besar dibanding total buku pembantunya (umur piutang, umur hutang, nilai roll); selisih dihitung sistem |
| **Ringkasan pagi keuangan** | tombol "Jadwalkan ringkasan pagi keuangan" · isian "Jam kirim (WIB)" · baris jadwal "Ringkasan pagi keuangan · {nama PT}" (AG-T4) | Notifikasi harian satu PT: piutang dan hutang yang jatuh tempo hari itu, uang masuk yang belum cocok dengan bank, posting gagal, dan selisih rekonsiliasi |
| **kartu tindakan** | kepala "Kartu tindakan · {tindakan}" · baris "PT: {nama PT} · berlaku sampai {tanggal, jam} WIB" · tabel "Rencana" ("Hal" · "Sekarang" · "Sesudah") · "Jurnal dibuat sistem saat disimpan." · isian "Alasan" ("Mengapa tindakan ini dilakukan?") dan "Ketik ulang nominal" · tombol "Setujui dan jalankan" / "Abaikan" · pop-up "Jalankan {tindakan} sebesar Rp {nominal} untuk {nama PT}?" ("Ya, jalankan" · "Batal") · hasil "Berhasil — {jenis dokumen} {nomor}", "Jurnal: terposting" / "Jurnal gagal — lihat Posting Gagal", "Gagal: {pesan}", "Kedaluwarsa", "Diganti kartu yang lebih baru", "Diabaikan" · status Menunggu · Sedang diproses · Berhasil · Gagal · Diabaikan · Kedaluwarsa · Diganti (AG-T3) | Rencana tindakan yang disiapkan asisten (tindak lanjut penagihan, janji bayar, tanda sudah diingatkan, kwitansi, pencocokan mutasi bank, alokasi titipan, ulang jurnal gagal). Tidak ada yang tertulis sebelum pengguna menyetujui kartunya; sesudah disetujui, kartu menjalankan tombol layar yang sama dengan izin pengguna, tepat sekali. Kartu baru di percakapan yang sama menggantikan kartu yang belum disetujui |
| **Tindakan** (tab Tanya KN) | tab "Tindakan" · saringan "Menunggu saya" · "Menunggu orang lain" · "Selesai" · "Gagal" · kolom "Tindakan" · "PT" · "Nominal" · "Dibuat" · "Berlaku sampai" · "Status" · "Belum ada kartu tindakan." (AG-T3) | Daftar kartu tindakan milik Anda. "Menunggu orang lain" = kartu uang keluar yang menunggu persetujuan orang kedua di PT aktif (AG-T5) |
| **tindakan uang masuk** | pengaturan "Izinkan asisten mencatat uang masuk" · "Batas kartu disetujui per orang per hari" · sakelar akun "Boleh menyetujui kartu uang masuk" · akses peran "Siapkan dan setujui tindakan" · galat "Tindakan uang masuk lewat asisten belum dinyalakan untuk akun Anda." / "…untuk {nama PT}." (AG-T3) | Kartu golongan uang masuk (kwitansi, pencocokan bank, alokasi titipan, ulang jurnal gagal) butuh tiga hal: akses peran, sakelar akun, dan pengaturan PT yang menyala (bawaan mati) |
| **Tanya soal layar ini** | tombol "Tanya soal layar ini" di rincian jurnal (Buku Besar), rincian piutang pelanggan, Tutup Buku; "Tanya asisten" di baris mutasi Kas & Bank (AG-T3) | Membuka Tanya KN mode Keuangan dengan konteks layar itu; tampil bila akun punya akses Asisten Keuangan |

### 9.9 Sisa GR/IR, selisih harga faktur, dan kliring (PK-28)

Istilah tab Keuangan › Hutang › GR/IR (Diterima Belum Ditagih), rincian tagihan pemasok, dan rekonsiliasi tutup-kurang PO
(`docs/blueprint/unit/PK-28.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **GR/IR** | Tab "GR/IR (Diterima Belum Ditagih)" · kolom "Sisa GR/IR" · kaki tabel "Total sisa GR/IR" dan "Saldo akun GR/IR di buku besar" | Akun "Barang diterima belum ditagih" (2-1150): naik saat barang PO diterima, turun saat pemasok menagih atau barang diretur sebelum ditagih. Sisa positif = barang sudah diterima, faktur belum datang; sisa negatif = sudah ditagih lebih dari nilai terima. Singkatan dipertahankan (bahasa kerja keuangan), selalu bersama penjelasnya |
| **kliring** (GR/IR) | Tombol "Kliring" · dialog "Kliring sisa GR/IR?" · isian wajib "Alasan" · tindak lanjut tutup-kurang "Sisa GR/IR PO ini tidak akan tertagih — kliring di Keuangan › Hutang › GR/IR." | Memindahkan sisa GR/IR satu PO yang tidak akan tertagih ke akun selisih harga pembelian; menerbitkan jurnal. Hanya untuk PO yang sudah selesai, ditutup-kurang, atau dibatalkan. Bukan pembatalan faktur dan bukan pembayaran |
| **selisih harga pembelian** | Pemetaan Akun "Selisih harga pembelian" · rincian faktur "Selisih harga terhadap PO" · "Selisih ini masih berada di akun GR/IR karena akun "Selisih harga pembelian" belum diatur di Pemetaan Akun." | Neto faktur pemasok dikurangi nilai GR/IR menurut harga neto baris PO (positif = faktur lebih mahal). Akunnya dipilih pemilik; selama belum dipilih, selisih tetap di GR/IR |
| **jurnal tidak terhubung ke PO** | Kaki tabel merah "Rp {nominal} berasal dari jurnal yang tidak terhubung ke PO." | Bagian saldo akun GR/IR yang bukan dari penerimaan/tagihan/retur/kliring sebuah PO (mis. jurnal manual, potongan kontrabon) |

### 9.10 Aset tetap: sumber dana, pindah antar-PT, penyusutan (PK-23)

Istilah form **Tambah Aset Tetap**, daftar aset, dan Posting Gagal (`docs/blueprint/unit/PK-23.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **sumber dana** (perolehan aset) | Isian wajib "Sumber Dana *" tanpa bawaan: "Dibayar dari kas/bank" · "Dibeli secara hutang" · "Saldo awal (aset lama)"; pilihan mati berketerangan "Akun lawannya belum ditetapkan di Pemetaan Akun."; pesan 400 "Pilih sumber dana perolehan aset." · 409 "Sumber dana \"{label}\" belum bisa dipakai karena akun lawannya belum ditetapkan di Pemetaan Akun." · keterangan form "Perolehan dijurnal otomatis: debit akun aset, kredit sesuai sumber dana." | Dari mana harga perolehan aset dibayar; menentukan akun kredit jurnal perolehan (kas: akun kas rekening terpilih + kas keluar di rekening itu; hutang/saldo awal: akun Pemetaan Akun "Lawan perolehan aset yang dibeli secara hutang" / "Lawan aset lama yang dicatat sebagai saldo awal", hidup sesudah pemetaannya disimpan). Bukan "funding" dan bukan "akun kredit" |
| **Sedang Dipindah / Sedang Dilepas** | Status aset "Sedang Dipindah" · "Sedang Dilepas"; pesan 409 "Aset {nomor} sedang diproses. Muat ulang." | Pindah antar-PT atau pelepasan yang sudah diklaim tetapi belum selesai (mis. jurnal salah satu PT belum terbit). Aset tidak bisa diubah, disusutkan, dilepas, atau dipindah lagi sampai selesai; Ulang Posting meneruskannya |
| **sudah dipindahkan** | Status "Pindah PT" · keterangan tombol mati "Aset ini sudah dipindahkan ke {PT}." · pesan 409 "Aset {nomor} sudah dipindahkan ke {PT}, jadi tidak bisa diubah, disusutkan, atau dilepas di sini." | Hak atas aset sudah berpindah ke PT lain; yang aktif adalah aset penggantinya di PT itu |
| **belum berjurnal perolehan** | Pesan 409 "Aset {nomor} belum punya jurnal perolehan. Ulangi posting di Posting Gagal dulu." · alasan lewat penyusutan "belum berjurnal perolehan" · keterangan tombol mati "Jurnal perolehan belum terbit — ulangi di Keuangan › Posting Gagal." | Aset tersimpan tetapi jurnal perolehannya gagal/diproses; tidak disusutkan, dilepas, atau dipindah sampai jurnalnya terbit |
| **Penyusutan Aset / Pelepasan Aset / Pindah Aset Antar-PT / Bayar Pindah Aset** (Posting Gagal) | Jenis di panel Posting Gagal | Entri penyusutan per aset & periode, pelepasan yang macet, sisi pengirim jurnal pindah aset, dan dua sisi jurnal pembayarannya yang belum terbit — Ulang Posting menerbitkan yang kurang tepat sekali |

### 9.11 Penggajian: hitung ulang, batal, anulir, setoran kewajiban (PK-22)

Istilah SDM › Penggajian (`docs/blueprint/unit/PK-22.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **setoran kewajiban** | Tab "Setoran Kewajiban" · tombol "Catat Setoran" · kartu "Kewajiban · Sudah disetor · Sisa" | Pembayaran hutang BPJS dan PPh 21 yang dipotong/ditanggung dari gaji suatu masa ke BPJS atau kas negara. Satu setoran = satu kas keluar (rekening wajib) yang mengurangi hutangnya; tanggal setor = tanggal jurnal. Batasnya sisa kewajiban masa itu |
| **hitung ulang** (penggajian) | Tombol "Hitung Ulang" (draf) · "Dihitung ulang {n}×" | Slip gaji draf dihitung lagi dari data karyawan, lembur, dan komisi terbaru; nomor slip tetap |
| **batalkan** (penggajian) | Tombol "Batalkan" · lencana "Dibatalkan" | Membatalkan penggajian yang belum diposting (draf, diajukan, disahkan) beserta slipnya; tanpa jurnal. Proses baru periode itu boleh dibuat |
| **anulir** (penggajian) | Tombol "Anulir" · lencana "Dianulir" | Membatalkan penggajian yang sudah diposting dengan membalik jurnal gajinya (bertanggal sama dengan jurnal asal). Gaji yang sudah dibayar tidak bisa dianulir (koreksi lewat proses susulan) |
| **tanggal buku** (jurnal periodik) | "Jurnal gaji: … · tanggal buku 31 Okt 2026" · pengaturan "Tanggal jurnal gaji, penyusutan, dan insentif" | Tanggal jurnal gaji, penyusutan, dan akrual insentif: hari terakhir periodenya (bawaan) atau hari jurnal dibuat |

### 9.12 Daftar periksa tutup buku, telusur laporan, pelunasan antar-PT (PK-43)

| Istilah | Teks | Arti · bedakan dari | Unit · tempat |
|---|---|---|---|
| **daftar periksa** (tutup buku) | Panel "Daftar Periksa Sebelum Tutup Buku" · ringkasan "{n} beres · {m} perlu dilihat · {k} harus diselesaikan" · status "Beres" / "Perlu dilihat" / "Harus diselesaikan" / "Tidak terbaca" · tombol "Buka" | Butir pemeriksaan yang angkanya diambil dari sistem sebelum periode ditutup. Hanya "Harus diselesaikan" yang menghalangi (aturan server); "Perlu dilihat" ikut ditulis di konfirmasi Tutup Buku. Bedakan dari Pratinjau (jurnal penutup) | PK-43 · Tutup Buku |
| **saldo awal** (buku besar) | Baris pertama "Saldo awal" bila isian "Dari" diisi · "Saldo awal Rp … · Saldo akhir Rp …" | Saldo akun sebelum tanggal "Dari" (tanda mengikuti saldo normal akun); saldo berjalan berangkat dari sini | PK-43 · Buku Besar |
| **dokumen sumber** (jurnal) | Bilah "Dokumen sumber {jenis} {nomor}" · tombol "Buka Dokumen Sumber" · "{jenis} {nomor} — di luar PT Anda" / "— Anda belum punya akses untuk membukanya" | Dokumen yang melahirkan jurnal otomatis. Jurnal manual, penutup, pembalik, dan reklas penampung tidak punya dokumen sumber | PK-43 · rincian jurnal |
| **Pelunasan Antar-PT** (tombol) | Tombol "Buat Pelunasan" · pop-up "Pelunasan Antar-PT" · isian "Tanggal pelunasan", "Rekening {PT pembayar}" · tombol "Terbitkan Pelunasan" | Satu nama untuk tombol, pop-up, dan pengingat saldo menganggur (dulu "Buat Settlement"/"Settlement Antar-PT") | PK-43 · Antar-PT |

### 9.13 Kasus keuangan: penyelesaian tertunda dan titipan salah transfer (PK-25)

Istilah Keuangan › Kasus Keuangan, Antar Entitas › Pinjaman Antar-PT, dan Posting Gagal (`docs/blueprint/unit/PK-25.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **titipan salah transfer** | Lencana "Titipan salah transfer" di daftar Pinjaman Antar-PT · tautan "Kasus {nomor}: pelanggan membayar ke PT yang salah" · dokumen turunan kasus "Dokumen antar-PT {nomor}" | Dokumen antar-PT yang lahir saat kasus "Pelanggan bayar ke PT yang salah" diselesaikan: PT penerima uang berutang kepada PT pemilik tagihan sebesar uang yang salah masuk. Statusnya langsung "Sudah dicairkan" (uangnya memang sudah di PT penerima), saldonya tampil di Saldo Antar-PT sebagai saldo non-dagang, dan dilunasi lewat tombol "Angsur" seperti pinjaman. Bukan pinjaman yang disengaja |
| **penyelesaian tersimpan, jurnalnya gagal** | Pita rincian kasus "Penyelesaian tersimpan, tetapi jurnalnya gagal: {galat}. Perbaiki penyebabnya lalu ulangi dari Posting Gagal." · keterangan tombol mati "Penyelesaian sebelumnya belum tuntas — lanjutkan dari Posting Gagal." · pesan 409 "Kasus {nomor} punya penyelesaian \"{nama aksi}\" yang belum tuntas. Lanjutkan penyelesaian itu dari Posting Gagal." · jenis Posting Gagal "Kasus Keuangan" | Pelunasan/kas/titipan kasus sudah tercatat, tetapi jurnalnya belum terbit (mis. akun nonaktif). Kasus tetap terbuka; Ulang Posting meneruskan penyelesaian yang sama (tanpa pelunasan kedua) lalu menutup kasusnya. Penyelesaian dengan isi lain ditolak sampai yang tertunda tuntas |

### 9.14 Meja Insentif: omzet terkirim, pencairan, harga acuan (KM-T1)

Istilah SDM › Kinerja & Insentif › Target Sales dan Aturan Insentif (dulu satu tab "Target & Aturan"; `docs/blueprint/unit/KM-T1.md`, keputusan K-19 … K-24).

| Istilah | Teks layar | Arti |
|---|---|---|
| **omzet terkirim** | "Omzet vs buku besar" · "Omzet terkirim (semua sales)" · pengaturan "Omzet insentif dihitung saat" | Nilai barang yang sudah dikirim, tanpa PPN, dikurangi retur dan nota kredit koreksi — sama dengan pendapatan penjualan di buku besar pada bulan yang sama. Pesanan yang belum dikirim tidak menaikkan omzet |
| **pencairan** | "Pencairan vs kas masuk" · "Dialokasikan ke pesanan" · "Kas belum dialokasikan" · pengaturan "Yang dihitung sebagai pencairan" | Uang pelanggan yang benar-benar masuk dan sudah dialokasikan ke pesanan (tunai, transfer, QRIS, giro, deposit, titipan bank). Hapus sisa, nota kredit, saldo kredit, dan kasus bukan pencairan pada pilihan bawaan. Kwitansi yang dibatalkan mengurangi pencairan pada bulan batal, bukan bulan asalnya |
| **harga acuan** | Pengaturan "Harga pembanding kualitas harga" (Harga daftar PT · Harga umum · Batas bawah harga) | Harga pembanding untuk menilai apakah sales menjual di bawah harga; dipotret di tiap baris pesanan saat pesanan dibuat |
| **target per PT** | Bagian "Target" · "Jenis periode" (Bulan · Triwulan · Tahun) · "Salin dari periode sebelumnya" | Target omzet dan pencairan per sales di PT yang sedang dibuka. Triwulan dan tahun mengikuti tahun buku PT dan adalah angka tersendiri, tidak dijumlah dari target bulanan |
| **komponen insentif** | Bagian "Komponen insentif" · "Tambah komponen" | Jenis insentif yang dipakai PT (mis. Insentif Bulanan, Insentif Triwulan): kode, periode dasar, dan angka yang ditampilkan. Nominalnya diputuskan di lembar insentif |
| **definisi angka** | Bagian "Definisi angka" · "Berlaku sejak {tanggal} (versi {n})" · "Ubah di Pusat Pengaturan" | Empat pilihan PT yang menentukan arti angka insentif; tiap perubahan dicatat sebagai versi baru |
| **pencocokan angka** | Kartu "Pencocokan angka" · "Cocok" · "Selisih Rp …" · "Penyebab selisih" | Pemeriksaan bulanan: omzet = pendapatan buku besar; pencairan + kas belum dialokasikan = kwitansi = kas masuk |

### 9.15 Nota kredit & nota debit pesanan (PK-32)

Istilah Keuangan › Koreksi & Amandemen, jejak koreksi di rincian pesanan, nota batal item, dan rincian retur
(`docs/blueprint/unit/PK-32.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **status nota** | Lencana "Menunggu Finance" · "Terbit" · "Selesai" · "Batal" (ikon + teks + warna), di samping nomor nota lencana jurnal PK-18 | Menunggu Finance = nota batal item belum ditinjau; Terbit = nota sudah lahir, efeknya (potong tagihan, saldo kredit, jurnal) belum semua tuntas — mis. jurnal gagal, ulang di Posting Gagal; Selesai = semua efek tuntas; Batal = dibatalkan sebelum berefek |
| **tagihan tambahan** | Bagian "Tagihan tambahan" di rincian pesanan (kolom Nota Debit · Keterangan · Nilai · Jatuh tempo) · baris "Tagihan tambahan (nota debit)" dan "Total tagihan" di Ringkasan Harga | Tagihan dari nota debit kenaikan harga/qty pesanan yang sudah terbit (K-14). Total pesanan asal tidak diubah; **total tagihan** = total pesanan + tagihan tambahan, dan sisa tagihan dihitung dari angka ini. Jatuh tempo = tanggal nota + termin pesanan |
| **belum mengurangi pendapatan** | "Rp {nominal} belum mengurangi pendapatan karena barangnya belum dikirim." (nota debit: "belum menambah") | Bagian nota yang barangnya belum dikirim: tidak dijurnal saat nota terbit, melainkan ikut nilai efektif saat surat jalan berikutnya |
| **kelebihan bayar** (nota) | "Kelebihan bayar Rp {nominal} tetap sebagai uang muka pelanggan." | Uang pelanggan di atas nilai pesanan sesudah koreksi; tetap uang muka pelanggan (dikembalikan/dipakai lewat Uang Masuk), bukan saldo kredit |
| **melebihi nilai pesanan** | 409 "Nota kredit {rupiah} akan membuat total nota kredit pesanan {nomor} menjadi {rupiah}, melebihi nilai pesanan {rupiah}. Periksa nota yang sudah terbit." | Total nota kredit (retur + koreksi) satu pesanan tidak boleh melebihi nilai tagihannya |
| **tidak bisa dibatalkan** (nota) | 409 "Nota {nomor} sudah mengurangi tagihan atau sudah dijurnal, jadi tidak bisa dibatalkan." · 400 "Alasan pembatalan nota wajib (minimal 5 huruf)." | Nota hanya bisa dibatalkan sebelum satu efek pun tuntas |

### 9.16 Laporan pendukung: umur piutang per surat jalan, umur hutang, arus kas, profitabilitas (PK-41)

Istilah Keuangan › Piutang, Keuangan › Hutang (Tagihan), Laporan Keuangan › Arus Kas, Profitabilitas, dan Control
Tower (`docs/blueprint/unit/PK-41.md`, keputusan K-16).

| Istilah | Teks layar | Arti |
|---|---|---|
| **piutang tercatat** | "Piutang tercatat (buku besar)" · baris di bawah total Piutang "Piutang tercatat {Rp} · Saldo akun piutang {Rp} · Selisih {Rp}" · kartu Control Tower "tercatat {Rp} · belum dikirim {Rp}" · Modal Kerja "Kas + piutang tercatat − hutang" | Nilai surat jalan yang sudah dijurnal dikurangi pembayaran yang dialokasikan ke surat jalan itu (jatuh tempo tertua dulu). Inilah yang dicocokkan dengan saldo akun piutang; selisihnya biasanya jurnal manual ke akun piutang, nota denda, atau jurnal pendapatan yang gagal |
| **belum dikirim** | Baris rincian pesanan "Belum dikirim" · status umur "Belum dikirim" · "belum dikirim {Rp}" | Bagian nilai pesanan yang barangnya belum keluar lewat surat jalan (dikurangi uang muka yang melebihi nilai terkirim). Belum punya jatuh tempo, tidak pernah telat, dan belum masuk buku besar piutang |
| **belum jatuh tempo** | Kolom pertama umur piutang dan umur hutang "Belum jatuh tempo" · status umur "Belum jatuh tempo" | Tagihan yang jatuh temponya hari ini atau sesudahnya (hari lewat ≤ 0), dihitung per tanggal kalender WIB. Umur piutang: jatuh tempo = tanggal surat jalan + termin; umur hutang: jatuh tempo tagihan, atau tanggal tagihan + termin pemasok bila kosong. Pengganti kata "Lancar" di dua laporan ini |
| **hari lewat jatuh tempo** | Kolom "Hari Lewat" (rincian surat jalan) · kolom "Hari lewat jatuh tempo" (lembar Umur Hutang) · "{n} hari lagi" | Selisih tanggal hari ini (atau tanggal posisi laporan) dengan jatuh tempo; positif = sudah lewat, "n hari lagi" = belum jatuh tempo |
| **saldo awal rekening yang didaftarkan periode ini** | Baris Arus Kas di bawah "Kas Awal Periode" | Saldo awal rekening bank/kas baru yang dicatat dalam periode laporan. Menambah kas awal, bukan arus pendanaan |
| **pencocokan ke Laba-Rugi** | Panel Profitabilitas "Pencocokan ke Laba-Rugi" (lima baris) | Jembatan dari marjin layar Profitabilitas (barang terkirim dikurangi nota kredit) ke laba kotor Laba-Rugi: penghapusan/penyesuaian persediaan dan penjualan antar-PT tidak dihitung di layar Profitabilitas |
| **nota debit belum dipotong** | Kartu pencocokan hutang "− Nota debit belum dipotong {Rp}" | Retur beli yang sudah menurunkan akun hutang tetapi belum mengurangi sisa tagihan mana pun (potongannya baru mengurangi tagihan saat kontrabon yang memuatnya lunas) |

### 9.17 Penggajian: komponen gaji, masukan, jenis proses gaji (PY-T1)

Istilah SDM › Penggajian (`docs/blueprint/unit/PY-T1.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **proses gaji** | Tab "Proses Gaji" · "Jenis proses: Reguler · THR · Susulan" | Satu kali penghitungan gaji satu PT untuk satu periode (dokumen "Penggajian", nomor `PAY-`). Reguler = gaji bulanan semua karyawan (satu per PT per periode); THR = hanya yang punya masukan THR; susulan = masukan yang belum terpakai sesudah proses reguler |
| **komponen gaji** | Tab "Komponen Gaji" (G7-L5; dulu "Komponen & Masukan") · tombol "Tambah komponen" | Satu jenis baris di slip gaji (gaji pokok, tunjangan, lembur, komisi, THR, BPJS, PPh 21, bonus, potongan) — daftarnya per PT. Komponen bawaan tidak bisa dihapus atau diganti jenisnya |
| **masukan** (gaji) | Bagian "Masukan" · tombol "Tambah masukan", "Sahkan", "Batalkan" · status "Menunggu disahkan · Disahkan · Terpakai · Dibatalkan" | Nilai satu komponen untuk satu karyawan pada satu periode bayar (mis. bonus Rp 2.000.000), dari isian manual atau modul lain. Ikut dihitung di proses gaji periode itu sesudah disahkan; "Terpakai" = sudah masuk sebuah proses gaji |
| **tanggungan perusahaan** | Jenis komponen · bagian slip "Tanggungan perusahaan (informasi)" | Iuran yang dibayar perusahaan untuk karyawan (BPJS bagian perusahaan); tidak mengurangi gaji bersih |

### 9.18 Penggajian: riwayat kompensasi, penugasan PT, rapel (PY-T2)

Istilah kartu karyawan (SDM › Karyawan › buka karyawan) dan proses gaji (`docs/blueprint/unit/PY-T2.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **riwayat kompensasi** | Bagian "Riwayat Kompensasi" · tombol "Ajukan perubahan", "Sahkan", "Tolak" · lencana "Menunggu disahkan · Berlaku · Akan berlaku · Berakhir · Ditolak" | Daftar gaji pokok dan komponen tetap (tunjangan) karyawan menurut tanggal berlakunya. Perubahan gaji tidak lagi diketik di data karyawan: diajukan sebagai baris baru, berlaku sesudah disahkan. Proses gaji memakai baris yang berlaku pada periodenya |
| **penugasan PT** | Bagian "Penugasan PT" · tombol "Pindahkan ke PT lain" | PT (dan departemen, jabatan) tempat karyawan digaji menurut tanggal berlaku. PT pada hari terakhir bulan yang menggaji sebulan itu, kecuali pengaturan "Gaji berubah di tengah bulan" = prorata |
| **berlaku sejak** | Kolom & isian "Berlaku sejak" | Tanggal pertama nilai baru dipakai. Baris sebelumnya otomatis berakhir sehari sebelumnya |
| **rapel** | Komponen "Rapel" · baris slip "Rapel gaji September 2026" | Kekurangan gaji untuk bulan yang sudah dibayar karena kenaikan yang berlaku mundur. Dibuat otomatis sebagai masukan "Menunggu disahkan" di bulan berjalan; ikut proses gaji sesudah disahkan |
| **prorata** (gaji) | Pengaturan "Gaji berubah di tengah bulan" · baris slip "Gaji Pokok (1–15 Nov)" | Gaji bulan itu dibagi menurut jumlah hari tiap nilai (atau tiap PT) berlaku: nilai × hari ÷ jumlah hari bulan itu |

### 9.19 Faktur pajak: draf faktur, diganti, dokumen pajak retur, pencocokan PPN (TX-T2)

Istilah Akuntansi & Pajak › Pajak › Faktur Keluaran (`docs/blueprint/unit/TX-T2.md`). Nama dan bentuk resmi dokumen retur
menunggu konfirmasi konsultan pajak.

| Istilah | Teks layar | Arti |
|---|---|---|
| **pemicu faktur** | Pengaturan "Faktur pajak dibuat saat" · Per pesanan · Per surat jalan · Per uang muka (belum bisa dipakai) | Kapan faktur pajak lahir di PT itu. Per pesanan = diterbitkan orang untuk seluruh pesanan (bawaan); per surat jalan = draf muncul sendiri tiap barang keluar |
| **draf faktur** | Status "Draf" · tombol "Terbitkan", "Buang draf" · "Lihat draf faktur (n)" · "Tidak ada draf faktur." | Faktur yang disiapkan sistem dari jurnal surat jalan (atau nota kredit) dan belum terbit; tidak dihitung rekap PPN sampai diterbitkan. Draf yang dibuang tidak dibuat ulang otomatis |
| **diganti** | Status "Diganti" | Faktur asal yang sudah punya faktur pengganti; keluar dari rekap PPN. Bila penggantinya dibatalkan, faktur asal kembali ke status semula |
| **dokumen pajak retur** | Sakelar "Dokumen retur" · "Terbitkan Dokumen Pajak Retur" · "Nota … atas …" | Dokumen pajak atas nota kredit ber-PPN (retur/koreksi) yang mengurangi PPN keluaran; menunjuk faktur asalnya |
| **pencocokan PPN keluaran** | Panel "Pencocokan PPN keluaran" · "PPN di faktur", "PPN di dokumen retur", "PPN di buku besar", "Selisih", "Surat jalan tanpa faktur", "Faktur tanpa jurnal", "Retur tanpa dokumen pajak", "Belum terjelaskan" | Perbandingan satu PT satu masa antara dokumen pajak terbit dan akun PPN keluaran di buku besar; "Belum terjelaskan" = PPN di jurnal yang sumbernya tidak dikenal (mis. jurnal manual) dan wajib 0 |

### 9.20 Asisten: kartu uang keluar dan orang kedua (AG-T5)

Istilah Tanya KN › Tindakan untuk kartu golongan uang keluar (`docs/blueprint/unit/AG-T5.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **tindakan uang keluar** | pengaturan "Izinkan asisten untuk uang keluar dan jurnal" · pilihan akun "Uang masuk, uang keluar, dan jurnal" · akses peran "Tindakan uang keluar" · galat "Tindakan uang keluar dan jurnal lewat asisten belum dinyalakan untuk akun Anda." / "…untuk {nama PT}." | Kartu bayar tagihan pemasok, bayar kontrabon, dan kas manual yang disiapkan asisten. Butuh akses peran, pilihan akun, dan pengaturan PT yang menyala (bawaan mati) |
| **orang kedua** (kartu asisten) | status "Menunggu orang kedua" · "Menunggu orang kedua · disetujui {nama}, {tanggal jam} WIB" · "Kartu ini akan menunggu persetujuan orang kedua sebelum dijalankan." · tombol "Setujui dan jalankan" / "Tolak" · akses peran "Menyetujui sebagai orang kedua" | Bila PT mewajibkan dua orang (Pengaturan › Persetujuan › Kontrol dua orang, "Kartu asisten uang keluar"), kartu yang disetujui pembuatnya baru dijalankan sesudah rekan lain yang berwenang menyetujuinya; pembuat tidak bisa menjadi orang kedua |
| **kartu jurnal** (asisten) | tindakan "Catat jurnal manual" · "Balik jurnal" · isian "Ketik ulang nomor jurnal" · akses peran "Tindakan jurnal" · galat "Jurnal tidak seimbang: debit {x} ≠ kredit {y}." · hasil "Usulan jurnal menunggu persetujuan di layar Jurnal" · baris Pusat Persetujuan "Tindakan asisten menunggu orang kedua" | Jurnal manual dan balik jurnal yang disiapkan asisten; akun selalu dari pengguna dan diperiksa pintu jurnal (akun kontrol ditolak). Bila jurnal manual PT itu wajib dua orang, kartu berakhir sebagai usulan yang diputus di layar Jurnal |
| **daftar larangan** (asisten) | galat alat: "Tutup buku dan membukanya kembali hanya dilakukan di layar Tutup Buku." · "Pengguna, peran, dan izin hanya diatur di Pengaturan." · "Asisten tidak menghapus data." dan lainnya | Hal yang tidak pernah bisa dilakukan lewat asisten, apa pun permintaannya; dikerjakan di layarnya masing-masing |

### 9.21 Jadwal tagihan dan saldo piutang pelanggan (CR-T2)

Istilah Keuangan › Piutang (`docs/blueprint/unit/CR-T2.md`, keputusan K-16).

| Istilah | Teks layar | Arti |
|---|---|---|
| **jadwal tagihan** | Rincian pelanggan › bagian "Jadwal Tagihan" | Daftar baris tagihan satu pesanan yang disimpan sistem: lahir otomatis mengikuti termin (tiap surat jalan, uang muka saat pesanan dikonfirmasi, nota debit), atau rencana cicilan yang dibuat orang (rencana itu menggantikan jadwal termin) |
| **baris tagihan** | Kolom "Tagihan": "Surat jalan SJ-…", "Uang muka", "Cicilan 1", "Nota debit …" · kolom "Jatuh tempo", "Nilai", "Dibayar", "Sisa", "Telat (hari)" | Satu tagihan bertanggal jatuh tempo sendiri. Umur piutang, status kredit, pengingat, dan proyeksi kas menghitung telat per baris, bukan per pesanan. Catatan kaki: "Umur dihitung per tagihan: surat jalan, uang muka, atau baris rencana." |
| **belum dikirim** | Baris "Belum dikirim" di rincian pesanan | Bagian nilai pesanan yang belum menjadi baris tagihan (barang belum dikirim). Tidak punya jatuh tempo dan tidak pernah telat |
| **uang muka** (jadwal) | Baris "Uang muka 50%" | Untuk termin ber-DP: persen nilai pesanan yang jatuh tempo pada tanggal pesanan dikonfirmasi (sebelum kirim); baris surat jalan sesudahnya hanya memuat sisanya |
| **saldo piutang pelanggan** | (dibaca kartu kredit pelanggan dan pemeriksaan kredit pesanan) | Ringkasan tersimpan per pelanggan per PT: piutang barang terkirim, pesanan belum dikirim, lewat jatuh tempo, giro belum cair, titipan, saldo kredit, denda terbit. Dihitung ulang penuh dari dokumen tiap ada pembayaran, surat jalan, atau perubahan pesanan, dan setiap pergantian hari |

### 9.22 Titipan tunai sales dan setoran (PM-T4)

Istilah Keuangan › Kas & Bank › Titipan Sales, kartu HP "Titipan Saya", dan form kwitansi (`docs/blueprint/unit/PM-T4.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **titipan tunai** | Tab "Titipan Sales" · kartu HP "Titipan Saya" · lencana "Titipan sales" di Riwayat Pembayaran · teks bantu kwitansi "Uang tunai ini dicatat sebagai titipan di tangan Anda sampai disetor ke kasir atau bank." · status "Dipegang · Sebagian disetor · Disetor · Batal" · penanda "Lewat tenggat" · pengaturan "Tunai yang diterima sales dicatat sebagai", "Batas tunai yang boleh dipegang satu sales", "Tunai harus disetor dalam (hari)" | Uang tunai dari pelanggan yang diterima orang yang bukan pemegang kas (biasanya sales) di PT yang memilih "Titipan". Piutang pelanggan sudah turun dan pelanggan menerima kwitansi bernomor, tetapi uangnya belum masuk kas kantor — tercatat sebagai piutang titipan karyawan sampai setorannya diterima. Bedakan dari "Titipan pelanggan" (uang muka/deposit pelanggan) dan "titipan dana" (mutasi bank belum dikenali) |
| **setoran** (titipan) | Tombol "Setor" · pop-up "Setor titipan tunai" ("Jumlah disetor", "Catatan") · pemberitahuan "Setoran diajukan. Serahkan uangnya ke kasir." · bagian "Setoran menunggu diterima" · tombol "Terima setoran" (pop-up "Masuk ke rekening") dan "Tolak" · status "Diajukan · Diterima · Ditolak · Dibatalkan" · galat "Setoran melebihi tunai yang Anda pegang (Rp …).", "Setoran tidak bisa diterima oleh pemegang titipannya sendiri." | Penyerahan tunai titipan ke kasir/Finance. Diajukan pemegang titipan (dialokasikan ke titipan tertua lebih dulu); diterima orang lain yang berwenang ke rekening kas/bank PT — saat itu kas kantor bertambah dan titipan berkurang. Ditolak/dibatalkan tidak mengubah titipan. Bukan "setoran kewajiban" (BPJS/PPh 21, §9.11) |

### 9.23 Meja Insentif: capaian, omzet bersih, realisasi harga (KM-T2)

Istilah SDM › Kinerja & Insentif › Capaian (`docs/blueprint/unit/KM-T2.md`, keputusan K-19 … K-24). Layar hanya membaca;
nominal insentif diputuskan di lembar insentif.

| Istilah | Teks layar | Arti |
|---|---|---|
| **capaian** | Tab "Capaian" · kolom "% capaian" (kelompok Omzet dan Pencairan) · "Memuat capaian…" · "Capaian gagal dimuat." | Angka dasar insentif per sales di satu PT dan satu periode: target dan hasilnya. % capaian omzet = omzet bersih ÷ target omzet; % capaian pencairan = uang masuk ÷ target pencairan; satu desimal dengan koma ("86,2 %"); target belum diisi tampil "—" |
| **omzet bersih** | Kolom "Omzet bersih" · bilah "Omzet bersih: jumlah Rp … · rata-rata Rp …" · "+Rp … dari {periode}" | Omzet (menurut definisi PT — bawaan: barang terkirim tanpa PPN) dikurangi retur dan nota koreksi dalam periode yang sama |
| **realisasi harga** | Kolom "Realisasi harga" · "Rata-rata potongan" · "Di bawah harga acuan" (kelompok Kualitas harga) | Nilai jual barang terkirim dibagi nilai pada harga acuan PT (bawaan: harga daftar PT), hanya baris yang harga acuannya tercatat. Rata-rata potongan = 100 % − realisasi harga; di bawah harga acuan = porsi nilai jual yang harganya di bawah acuan |
| **uang masuk** (capaian) | Kolom "Uang masuk" · panel "Uang masuk — {sales} — {periode}" | Pencairan menurut definisi PT (bawaan: hanya uang yang benar-benar masuk dan dialokasikan ke pesanan); kwitansi yang dibatalkan mengurangi periode batalnya |
| **sisa piutang** (capaian) | Kolom "Sisa piutang" · "Lewat tempo" | Piutang pelanggan yang kini dipegang sales itu per akhir periode (paling jauh hari ini), dihitung per surat jalan seperti Umur Piutang; lewat tempo = bagian yang sudah lewat jatuh tempo |
| **telusur** | Klik angka Omzet, Retur, atau Uang masuk → panel "{kolom} — {sales} — {periode}" · "Jumlah Rp … dari {n} dokumen" | Daftar dokumen (surat jalan, nota kredit, kwitansi, pesanan) di balik satu angka; jumlahnya sama dengan angka sel. Nomor dokumen membuka dokumennya |
| **jumlah pilihan** | Bilah "{n} baris dipilih · … · rata-rata Rp …" · "{n} dokumen dipilih · jumlah Rp …" | Jumlah dan rata-rata baris yang dicentang, dihitung di layar dari angka yang sedang tampil |
| **catatan data** | Kolom "Catatan data" · "{n} catatan data" di bawah nama | Baris yang tidak ikut dihitung atau belum pasti: tanpa harga acuan, tanpa biaya (tidak ikut margin), kwitansi giro belum dipastikan cair, kasus keuangan yang bukan uang masuk |
| **tampilan tersimpan** | Tombol "Simpan tampilan" · "Tampilan disimpan di peramban ini." | Pilihan jenis periode, pembanding, kumulatif, pengelompokan, kolom, dan cari yang dibuka lagi otomatis — hanya di peramban itu, per pengguna |

### 9.24 Penggajian: aturan hitung — prorata masuk/keluar, hari kerja, potongan, lembur, saldo awal pajak (PY-T3)

Istilah Pengaturan › SDM (Aturan SDM & Penggajian, Kalender Libur), kartu karyawan, dan slip gaji
(`docs/blueprint/unit/PY-T3.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **prorata** (masuk/keluar) | Pengaturan "Gaji karyawan masuk/keluar tengah bulan" · baris slip "Gaji Pokok (16–30 Nov)" · tanda komponen "Diprorata" | Gaji bulan pertama dan terakhir dibayar sebanding hari bekerja: menurut hari kalender (hari ÷ jumlah hari bulan itu) atau hari kerja (hari kerja ÷ hari kerja bulan itu). Hanya komponen bertanda Diprorata yang dibagi. Bawaan: tidak diprorata (sebulan penuh) |
| **hari kerja** | Pengaturan "Hari kerja seminggu" · "Prorata menurut hari kerja" | Senin–Jumat (atau Senin–Sabtu pada pola enam hari) yang bukan hari libur PT. Dipakai prorata, potongan harian, dan jenis hari lembur |
| **kalender libur** | Tab "Kalender Libur" · "Tambah hari libur" · jenis "Nasional · Cuti bersama · Perusahaan" | Daftar hari libur PT yang diisi dari keputusan resmi. Sistem tidak mengisinya sendiri. Lembur pada hari libur memakai pengali hari libur |
| **upah sehari** (potongan) | "Potongan tidak hadir (2 hari)" · "Potongan cuti tanpa gaji (1 hari)" | Σ komponen bertanda Diprorata ÷ hari kerja bulan itu. Hari tidak hadir = hari kerja tanpa absensi dan tanpa cuti disetujui |
| **potongan terlambat** | Pengaturan "Potongan terlambat per menit (Rp)" · baris slip "Potongan terlambat (45 menit)" | Σ menit terlambat di absensi × tarif per menit. Potongan absensi mengurangi beban gaji dan bruto pajak |
| **lembur dari pengajuan** | Pengaturan "Lembur dibayar berdasarkan" · tautan "Lihat dampaknya" | Bawaan: lembur hanya dibayar bila pengajuan lemburnya disetujui. Pilihan absensi juga membayar menit lebih di absensi pada tanggal tanpa pengajuan (di atas "Lembur absensi minimal") |
| **saldo awal pajak** | Bagian kartu karyawan "Saldo awal pajak {tahun}" · "Jumlah masa di luar sistem", "Bruto", "Iuran pensiun", "PPh 21 sudah dipotong" | Penghasilan dan PPh 21 tahun berjalan yang dibayar di luar sistem sebelum penggajian dipakai. Ditambahkan saat pajak setahun dihitung ulang di masa pajak terakhir; terkunci sesudah slip masa terakhir diposting |

### 9.25 Layar keuangan yang disatukan: tahap kas kecil, titipan & saldo kredit, Perlu Tindakan (MN-T2)

Istilah Keuangan › Kas & Bank › Kas Kecil, Piutang › Titipan & Saldo Kredit, Akuntansi & Pajak › Tutup Buku, dan Beranda
Keuangan › Perlu Tindakan (`docs/blueprint/unit/MN-T2.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **tahap kas kecil** | Chip & kolom "Tahap": **Diajukan · Dicairkan · Dipertanggungjawabkan · Selesai** (+ "Semua") · kosong "Belum ada pengajuan dana." | Letak satu pengajuan dana (PD) di alurnya, diturunkan dari status PD dan pertanggungjawabannya (LPJ): *Diajukan* = belum dicairkan (draf, menunggu persetujuan, disetujui, ditolak — status rinciannya ditulis di bawah pil); *Dicairkan* = uang sudah keluar, LPJ belum diajukan; *Dipertanggungjawabkan* = LPJ diajukan/disetujui, atau sudah dijurnal tetapi sisa uang muka belum kembali / hutang reimburse belum dibayar; *Selesai* = tidak ada sisa di kedua arah |
| **sisa kembali / hutang reimburse** | Kolom "Pertanggungjawaban": "Sisa kembali Rp …" · "Hutang reimburse Rp …" · tombol baris "Bayar" | Selisih LPJ terhadap uang muka: uang muka lebih besar → karyawan mengembalikan sisa ("Terima sisa" di rincian LPJ); pengeluaran lebih besar → perusahaan berhutang reimburse ke karyawan. Sebelum LPJ dijurnal angkanya perkiraan dari pengeluaran yang diajukan |
| **pertanggungjawabkan** | Tombol "Pertanggungjawabkan" di panel PD yang sudah dicairkan · "Dana sudah dicairkan dan belum dipertanggungjawabkan." | Membuat LPJ untuk PD itu (pop-up form LPJ dengan PD terpilih) |
| **titipan & saldo kredit** | Tab "Titipan & Saldo Kredit" · kolom "Uang muka pesanan belum dikirim" · "Deposit" (keterangan "Satu angka per pelanggan, tanpa PT") · "Saldo kredit" ("Per PT, ada riwayat") · "Jumlah" · "Umur tertua" · saringan "Punya uang muka / Punya deposit / Punya saldo kredit" · kosong "Tidak ada titipan maupun saldo kredit." · petunjuk "Pilih satu PT untuk mengubah saldo." | Uang pelanggan yang dipegang perusahaan, dari dua buku yang tidak digabung: laporan uang muka (uang muka pesanan + deposit kelebihan bayar) dan buku saldo kredit per PT (mis. dari retur). Jumlah = penjumlahan ketiganya. Bedakan dari "titipan tunai" sales (§9.22) |
| **daftar periksa** (tutup buku) | Panel "Daftar Periksa Sebelum Tutup Buku" · tombol "Buka" · seksi lipat "Persediaan vs buku besar" dan "Akun sementara" | Butir yang dicek sebelum menutup periode (§9.12). Butir akun penampung dan persediaan kini membuka seksinya di layar Tutup Buku itu sendiri; Posting Gagal dan Buka Periode adalah tab di hub yang sama |
| **akun sementara** | Seksi "Akun sementara" · "Saldo akun penampung (Suspense 1-9999) harus nol sebelum tutup buku; reklasifikasi di sini." | Akun penampung (Suspense) untuk mutasi yang belum dikenali; dulu tab "Suspense" di Jurnal & Buku Besar |
| **perlu tindakan** | Tab "Perlu Tindakan" · kelompok "Uang masuk perlu dicatat · Selisih bayar perlu diputus · Faktur pajak perlu terbit · Nota kredit perlu ditinjau · Hutang jatuh tempo · Kontrabon menunggu · Posting gagal · Denda perlu diterbitkan · Piutang lewat jatuh tempo · Sample berbayar menunggu ACC bayar · Retur selesai QC — putuskan nilai" · kosong "Tidak ada yang perlu ditindak hari ini." | Satu daftar pekerjaan uang berkelompok. Kelompok hanya tampil bila pengguna berhak atas modul sumbernya dan ada isinya; tiap baris satu tombol ke layar penanganannya |
| **kartu Keuangan** (beranda) | Kartu "Keuangan": "Kas & bank" · "Piutang lewat jatuh tempo" · "Hutang belum dibayar" · tautan "Buka Beranda Keuangan" | Ringkasan tiga angka di Beranda Admin dan Dasbor Manajer, dari sumber yang sama dengan tab Beranda Keuangan › Posisi |

### 9.26 Aturan denda berlapis: PT, pelanggan, rencana (CR-T4)

Istilah kartu pelanggan › Kredit › "Aturan denda", pop-up "Ajukan perubahan kredit", form rencana bayar, dan panel denda
(`docs/blueprint/unit/CR-T4.md`, keputusan K-30).

| Istilah | Teks layar | Arti |
|---|---|---|
| **aturan denda** | Bagian "Aturan denda" (Perlakuan denda · Tarif denda · Dasar hitung · Batas atas · Hari tenggang · Denda paling kecil yang dibuatkan nota) · lencana asal "ikut PT" / "khusus pelanggan" | Aturan yang dipakai usulan denda keterlambatan seorang pelanggan di satu PT. Dibaca berlapis: aturan PT (Pusat Pengaturan) → aturan khusus pelanggan (profil kredit) → aturan khusus rencana bayar (paling khusus) |
| **ikut PT** · **khusus** (aturan denda) | Pilihan "Aturan denda": "Ikut PT · Khusus · Bebas denda" · isian "Tarif denda (% per bulan)", "Dasar hitung" ("Sisa tagihan yang telat" · "Seluruh sisa pesanan"), "Batas atas (% dari dasar)", "Hari tenggang" · keterangan "Kosong = ikut aturan PT." | Khusus = pelanggan ini punya tarif/tenggang/batas sendiri; isian kosong tetap ikut PT. Diubah hanya lewat pengajuan perubahan kredit yang diputus pemegang akses memutus |
| **bebas denda** | Lencana "Bebas denda s.d. {tanggal}" · isian "Alasan", "Berlaku sampai" · galat "Bebas denda wajib beralasan dan punya tanggal berakhir." · kalimat "Bebas denda berakhir {tanggal} — sekarang ikut PT." | Pelanggan tidak dibuatkan usulan denda baru sampai tanggal itu (usulan yang sudah ada tidak diubah). Wajib beralasan dan bertanggal; tidak ada bebas selamanya |
| **aturan denda khusus rencana** | Form rencana bayar › bagian lipat "Aturan denda khusus rencana ini" · keterangan "Kosong = mengikuti aturan pelanggan atau PT." | Tarif/dasar/batas/tenggang untuk satu rencana cicilan; menimpa aturan pelanggan dan PT untuk pesanan itu saja |
| **aturan dari** (nota denda) | Panel denda: "Aturan dari: PT · pelanggan · rencana" | Asal unsur aturan yang dipakai nota itu (tercatat di potret aturan nota) |
| **taksiran denda** | Kolom "Denda" umur piutang, angka *est.* | Denda yang akan lahir bila dibuatkan nota sekarang — rumus dan aturannya sama dengan nota denda (harian, 30 hari = 1 bulan), bukan lagi dibulatkan per bulan penuh |

### 9.27 Gerbang kredit: tahan kredit, izin kredit, eksposur (CR-T3)

Istilah checkout, keranjang HP, detail pesanan, kartu pelanggan, dan Keuangan › Piutang › Kredit & Plafon
(`docs/blueprint/unit/CR-T3.md`, keputusan K-27, K-29, K-31). Nomor bagian dirapikan integrator bila bentrok.

| Istilah | Teks layar | Arti |
|---|---|---|
| **eksposur** | Kotak kredit checkout: "Piutang barang terkirim", "Pesanan belum dikirim", "Giro belum cair", "Titipan pelanggan (mengurangi)", "Pesanan ini", "Eksposur", "Plafon", "Sisa plafon" · pesan "Eksposur Rp … melewati plafon Rp …." · "Eksposur sudah … % dari plafon." · pengaturan "Hitung pesanan belum dikirim dalam eksposur", "Hitung giro belum cair dalam eksposur", "Titipan pelanggan mengurangi eksposur" | Risiko kredit pelanggan di SATU PT yang dibandingkan dengan plafon: piutang barang terkirim + pesanan belum dikirim + giro belum cair − titipan + pesanan yang sedang dibuat. Komponen yang dimatikan pengaturan PT ditulis "tidak dihitung". Pesanan tunai tanpa DP tidak dihitung, kecuali PT menahan pengiriman pesanan tunai sampai lunas |
| **Tahan kredit** | Lencana "Tahan kredit" (ikon perisai, merah) di detail pesanan dan sub-status pesanan · alasan · tombol "Periksa ulang kredit" · pesan "Pesanan … ditahan kredit — … Ajukan izin kredit atau catat pembayaran dulu." · pengaturan "Periksa kredit saat nilai pesanan naik", "Periksa kredit saat pesanan dilepas ke gudang", "Periksa kredit saat barang dikirim" | Pesanan yang SUDAH ada dan gagal diperiksa kredit (nilai naik, saat dilepas ke gudang, atau saat akan dikirim) ditahan, bukan dibatalkan: tidak bisa dilepas ke gudang atau dikirim. Lepas sendiri saat pembayaran tercatat membuat kredit kembali memenuhi syarat, saat izin kredit disetujui, atau lewat "Periksa ulang kredit". Bedakan dari "Tertahan pembayaran" (termin bayar dulu belum dibayar) |
| **izin kredit** | Tombol "Ajukan izin kredit" · pop-up ("Lingkup" Pesanan ini · Pelanggan ini, "Nominal", "Alasan", "Catatan") · panel "Izin Kredit" (kolom "Lingkup", "Nominal", "Sisa", "Berlaku sampai", "Alasan", "Keputusan") · "Izin kredit dipakai: …" · pengaturan "Izin kredit berlaku selama (hari)" · kontrol dua orang "Izin kredit: jumlah orang" | Pengecualian bernominal yang melepas tahanan kredit (lewat plafon atau telat) — bukan blokir manual dan bukan termin yang tidak diizinkan. Lingkup "Pesanan ini" hanya untuk satu pesanan; "Pelanggan ini" untuk pesanan mana pun pelanggan itu di PT itu sampai sisanya habis. Bisa bermasa berlaku sejak disetujui. Dulu disebut "override kredit" |
| **bayar penuh sebelum kirim** | "Bayar penuh sebelum kirim (pelanggan sedang ditahan)" di detail pesanan · catatan checkout "Pelanggan sedang ditahan kredit — pesanan bayar-dulu ini boleh dibuat, barang dikirim sesudah dibayar penuh." · pengaturan "Tahan pengiriman pesanan tunai sampai lunas" | Pelanggan yang tertahan kredit tetap boleh membeli dengan termin bayar-dulu (tunai/CBD); barangnya baru keluar sesudah lunas 100 % |
| **termin tidak diizinkan** | "Termin … tidak diizinkan untuk pelanggan ini. Termin yang diizinkan: …." · tombol "Termin Tidak Diizinkan" · catatan "Hanya termin yang diizinkan untuk pelanggan ini." | Profil kredit pelanggan membatasi termin; pesanan dengan termin lain ditolak (izin kredit tidak melepasnya) |

### 9.28 Slip gaji di Profil Saya: slip terbit, riwayat slip (PY-T5)

Istilah kartu "Slip Gaji Saya" (Profil Saya) dan Pengaturan › Gaji & SDM (`docs/blueprint/unit/PY-T5.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **slip terbit** | Kosong "Belum ada slip gaji yang terbit." · "Slip muncul setelah gaji dibayar." (atau "…setelah penggajian disahkan.") · pesan "Slip gaji ini belum terbit." · Pengaturan "Slip terlihat karyawan sejak": "Setelah gaji dibayar · Sejak penggajian disahkan" | Slip yang sudah boleh dilihat pemiliknya di Profil Saya. Bawaan: setelah penggajiannya dibayar. Slip draf, menunggu pengesahan, dibatalkan, atau dianulir tidak pernah terlihat oleh pemiliknya. Bagian SDM (akses melihat SDM) tetap melihat semua slip |
| **slip gaji saya** | Kartu "Slip Gaji Saya" · "Periode {bulan tahun}" · "Gaji bersih diterima" · "Dibayar {tanggal}" · tombol "Lihat slip (PDF)" | Ringkasan slip terakhir yang terbit milik akun yang sedang masuk (karyawan yang tertaut akun itu) |
| **riwayat slip** | Bagian "Riwayat slip" · pilihan tahun · kolom "Periode · Jenis · Dibayar · Gaji bersih" · tombol "Rincian", "PDF" · "Belum dibayar" (pengaturan "Sejak penggajian disahkan") | Semua slip terbit satu tahun, terbaru di atas. "Rincian" membuka komponen slip berkelompok Pendapatan dan Potongan lalu Gaji bersih; jenis = Reguler · THR · Susulan |

### 9.29 Penggajian: bayar gaji, daftar transfer, rekening pembayaran, batal setoran (PY-T4)

Istilah SDM › Penggajian › Setoran & Pajak dan rincian Proses Gaji (`docs/blueprint/unit/PY-T4.md`).

| Istilah | Teks layar | Arti |
|---|---|---|
| **rekening pembayaran** (gaji) | Pop-up "Bayar gaji" › "Rekening pembayaran" · "Hanya rekening yang ditandai untuk pembayaran gaji." · "Belum ada rekening berperuntukan Gaji di PT ini…" | Rekening aktif PT yang di Rekening & Saldo diberi peruntukan **Gaji**. Gaji hanya dibayar dari rekening seperti itu; bila PT punya tepat satu, rekening itu dipakai tanpa dipilih |
| **daftar transfer** | Tombol "Daftar transfer" · kolom "No. · Nama penerima · Bank · Nomor rekening · Nominal · Slip" · kaki "Total Rp … · {n} penerima" · "Unduh Excel" | Daftar penerima gaji satu penggajian, diturunkan dari slip setiap kali dibuka (tidak disimpan terpisah), jadi jumlahnya selalu sama dengan total gaji bersih. Berkas Excel memuat kolom "Berita" ("Gaji {bulan tahun} {PT}") untuk diunggah ke bank |
| **tanpa rekening — bayar tunai** | Penanda baris daftar transfer · ringkasan "({m} tanpa rekening, dibayar tunai)" | Karyawan yang slipnya tidak memuat nomor rekening. Gajinya ikut kas keluar yang sama; penyerahan tunainya di luar sistem |
| **gaji siap dibayar** | Bagian "Gaji siap dibayar" · "Tidak ada penggajian yang menunggu dibayar." | Penggajian yang sudah diposting dan belum dibayar |
| **bayar gaji** | Tombol "Bayar" · konfirmasi "Bayar gaji {nomor} — {bulan tahun}? Rp … dari {rekening} · {PT}." · "Dibayar {tanggal} dari {rekening}" | Satu kas keluar sebesar total gaji bersih dari rekening pembayaran pada tanggal bayar (bawaan hari ini; tidak boleh sebelum tanggal jurnal gaji). Jurnalnya: hutang gaji berkurang, kas berkurang |
| **batalkan setoran** | Tombol "Batalkan" di riwayat setoran · status "Dibatalkan" | Membatalkan setoran BPJS/PPh 21 yang salah catat (alasan wajib): kas setoran dibatalkan dan jurnalnya dibalik pada tanggal setornya, sehingga kewajiban masa itu kembali menjadi sisa |
| **rekap setoran setahun** | Bagian "Rekap setoran setahun" · kolom "Masa · Kewajiban · Sudah disetor · Sisa" | Kewajiban BPJS dan PPh 21 dari gaji yang sudah diposting, setoran yang tercatat (tanpa yang dibatalkan), dan sisanya untuk 12 masa satu tahun |

### 9.30 Daftar kerja kredit, janji bayar, rekening koran pelanggan (CR-T5)

Istilah Keuangan › Piutang › tab "Kredit & Plafon" dan kartu pelanggan (`docs/blueprint/unit/CR-T5.md`, keputusan K-31).

| Istilah | Teks layar | Arti |
|---|---|---|
| **daftar kerja kredit** | Tab "Kredit & Plafon" · chip "Menunggu keputusan", "Ditahan", "Jatuh tempo", "Janji bayar", "Kaji ulang", "Denda" · kosong "Tidak ada pekerjaan di antrean ini." | Enam antrean pekerjaan pengendali kredit di satu PT (atau gabungan semua PT, hanya-baca, "belum dieliminasi"); tiap baris punya "Buka kartu pelanggan" |
| **janji bayar** | Hasil tindak lanjut "Dijanjikan bayar" · isian wajib "Tanggal janji", "Nominal janji" · tombol "Catat janji bayar" · lencana "Menunggu" / "Ditepati" / "Ingkar" · galat "Tanggal janji bayar wajib diisi.", "Nominal janji bayar wajib lebih dari nol.", "Tanggal janji bayar tidak boleh di masa lalu." | Janji pelanggan membayar sejumlah uang sampai tanggal tertentu. Statusnya dihitung saat dibaca: ditepati bila kwitansi pelanggan itu di PT itu sejak janji dicatat sampai tanggal janji ≥ nominal; ingkar bila tanggalnya lewat dan belum terpenuhi |
| **kaji ulang** | Chip "Kaji ulang" · kolom "Jenis" ("Plafon" · "Bebas denda"), "Berakhir", "Keadaan" ("Mendekati" · "Lewat"), "Penolakan 90 hari" | Plafon khusus atau bebas denda pelanggan yang berakhir dalam 14 hari atau sudah lewat — perlu diputuskan diperpanjang atau dikembalikan ke aturan PT |
| **ditahan** (antrean) | Chip "Ditahan" · tombol "Periksa ulang kredit" | Pesanan yang tertahan kredit (menunggu izin kredit) atau ditolak saat dibuat |
| **salin pengingat** | Tombol "Salin pengingat" · naskah "Yth. …, Berikut tagihan … yang sudah atau akan jatuh tempo: …" | Naskah tagihan siap tempel ke pesan pelanggan: tagihan yang sudah atau akan jatuh tempo (hari ini + 3 hari), total, kode bayar & rekening tujuan bila ada. Tidak terkirim otomatis |
| **kotak Eksposur** (kartu pelanggan) | Kotak "Eksposur": "Piutang barang terkirim", "Pesanan belum dikirim", "Giro belum cair", "Titipan & saldo kredit", "Eksposur", "Plafon", "Sisa plafon", "Denda belum dibayar (tidak mengurangi plafon)" · keterangan "tidak dihitung" | Beban kredit pelanggan di satu PT yang dibandingkan dengan plafon. Baris yang tidak dihitung mesin ditulis "tidak dihitung"; denda tampil terpisah dan tidak mengurangi sisa plafon. Angkanya = gerbang kredit (lihat **eksposur** §9.27) |
| **rekening koran** (pelanggan) | Tab "Rekening Koran" · isian "Dari", "Sampai" · tombol "Tampilkan", "Cetak PDF", "Salin pengingat" · kolom "Tanggal", "Dokumen", "Keterangan", "Tagihan", "Pembayaran / Kredit", "Saldo" · baris "Saldo awal", "Saldo akhir" · bagian "Denda" · PDF "Rekening Koran Pelanggan" | Mutasi piutang seorang pelanggan di satu PT dari buku besar (surat jalan, kwitansi, nota kredit, penyesuaian) dengan saldo berjalan — saldonya sama dengan buku besar per tanggal mana pun. Titipan dan uang muka ada di kotak Eksposur |
| **tagihan** (tab kartu pelanggan) | Tab "Tagihan": "Jadwal tagihan" (Pesanan · Tagihan · Jatuh tempo · Nilai · Dibayar · Sisa · Telat (hari)) + "Nota denda" | Baris jadwal tagihan terbuka pelanggan di satu PT dan nota dendanya |
| **izin kredit** (kartu pelanggan) | Tab "Kredit" › bagian "Izin kredit" (dulu tab "Override Kredit") | Riwayat izin lewat batas kredit pelanggan |

### 9.31 Meja Insentif: lembar insentif, periode bayar, periode dasar, penyesuaian (KM-T3)

Istilah SDM › Kinerja & Insentif › Lembar Insentif dan tombol di Capaian (`docs/blueprint/unit/KM-T3.md`, keputusan K-25).
Nominal diketik orang; sistem tidak mengusulkan angka.

| Istilah | Teks layar | Arti |
|---|---|---|
| **lembar insentif** | Tab "Lembar Insentif" · "Buat lembar" · "Buat lembar insentif dari tampilan ini" · "Lembar insentif {nomor}" · lencana Draf · Diajukan · Disahkan · Dibayarkan · Dibatalkan | Dokumen keputusan insentif satu PT untuk satu periode bayar: satu baris per sales dan komponen berisi angka dasar yang dipotret dan nominal yang diketik. Penyiap mengajukan; pemutus mengesahkan (boleh mengoreksi nominal dengan catatan) atau mengembalikan dengan alasan. Lembar yang disahkan tidak bisa diubah |
| **periode bayar** | Saringan & isian "Periode bayar" | Bulan penggajian yang akan memuat lembar itu (mis. lembar Insentif Oktober dibayar dengan gaji November) |
| **periode dasar** | Kolom & isian "Periode dasar" ("Okt 2026", "Triwulan III 2026") | Bulan, triwulan, atau tahun buku yang angkanya dinilai untuk baris itu — mengikuti periode dasar komponen insentifnya |
| **dipotret** (angka dasar) | "Dipotret {tanggal jam} WIB · definisi versi {n}" · "Segarkan angka dasar" | Target, omzet, retur, uang masuk, dan kualitas harga disalin saat baris dibuat bersama versi definisi angka PT. Selagi draf bisa disegarkan; sesudah disahkan tidak berubah walau data sumber berubah |
| **berubah sejak dipotret** | "Berubah sejak dipotret: Omzet bersih −Rp 50.000.000" | Angka dasar yang kini berbeda dari potret (mis. ada retur sesudah lembar disahkan). Bahan baris penyesuaian di lembar berikutnya, bukan perubahan otomatis |
| **penyesuaian** | Tombol "Tambah penyesuaian" · "Penyesuaian atas {nomor}" | Baris koreksi atas baris lembar yang sudah disahkan untuk sales yang sama, dengan catatan wajib. Nominalnya boleh negatif (mengurangi insentif yang sudah disahkan) |
| **koreksi pemutus** | Isian nominal saat mengesahkan · "penyiap Rp …" · "Catatan pemutus: …" | Pemutus mengubah nominal satu baris saat mengesahkan; catatan wajib dan nominal penyiap tetap tercatat |

### 9.32 Satu form pembayaran, kartu pelanggan, kartu pemasok, telusur angka (MN-T3)

Istilah form uang masuk/keluar, kartu pihak, dan telusur laporan (`docs/blueprint/unit/MN-T3.md`, keputusan K-17, K-18,
K-34, K-46).

| Istilah | Teks layar | Arti |
|---|---|---|
| **terima pembayaran** (form) | Tombol "Terima pembayaran" · judul "Terima pembayaran pelanggan" · langkah "Pelanggan" (tanpa pelanggan) · isian "Nominal diterima", "Tanggal terima", "Cara bayar", "Rekening penerima", "Pakai titipan", "Alokasi ke tagihan" ("Tertua dulu" · "Atur sendiri"), "Catatan" · banner "PT: …" · tombol "Simpan kwitansi" · konfirmasi "Catat penerimaan Rp … dari … ke … untuk …?" ("Ya, simpan" / "Batal") · Semua PT "Pilih satu PT untuk mencatat pembayaran." | SATU form untuk mencatat uang masuk dari pelanggan menjadi kwitansi, dari titik masuk mana pun (Perlu Tindakan, Piutang, kartu pelanggan, detail pesanan, gerbang kirim, Rekonsiliasi, HP sales) |
| **catat sebagai kwitansi** | Rekonsiliasi Bank, baris mutasi masuk belum cocok · tombol "Catat sebagai kwitansi" | Membuka form Terima pembayaran berisi nominal, tanggal, dan rekening mutasi; sesudah tersimpan mutasinya tertaut ke kas kwitansi (kwitansi terverifikasi bank) |
| **bayar pemasok** (form) | Tombol "Bayar" · judul "Bayar pemasok" · isian "Pemasok", "Dokumen", "Sisa hutang" (hanya-baca), "Nominal dibayar", "Tanggal bayar", "Cara bayar", "Rekening sumber", "Catatan" · konfirmasi "Bayar Rp … ke … dari … untuk …?" ("Ya, bayar" / "Batal") · Rekonsiliasi "Bayar pemasok" · Transaksi Kas "Membayar tagihan pemasok? Pakai form Bayar pemasok" | SATU form untuk membayar tagihan pemasok atau kontrabon (pintu bayar hutang yang sama), dari detail tagihan, detail kontrabon, mutasi bank keluar, Perlu Tindakan, atau kartu pemasok |
| **kartu pelanggan** | Pop-up/halaman dari nama pelanggan · angka "Eksposur", "Plafon", "Lewat jatuh tempo", "Titipan & saldo kredit" · bagian "Tagihan & Jadwal", "Pembayaran", "Denda & Kasus", "Tindak Lanjut", "Rekening Koran", "Riwayat Lain" (chip Pesanan · Dokumen · Harga Khusus · Sample) · galat "Bagian ini tidak bisa dimuat. Coba lagi." · kosong "Belum ada data." | Seluruh posisi uang seorang pelanggan di satu tempat. Bagian yang izinnya tidak dipegang tidak tampil; tanpa izin keuangan tidak ada nominal (K-18). Di halaman Pelanggan CRM ditambah bagian "Kredit" dan "Riwayat Perubahan" |
| **kartu pemasok** | Pop-up/halaman dari nama pemasok · angka "Saldo hutang", "Jatuh tempo 7 hari", "Uang muka ke pemasok" · bagian "Tagihan", "Kontrabon", "Pembayaran", "Retur", "PO & Biaya Masuk", "Lainnya" (chip Daftar harga · Dokumen · Skor · Riwayat perubahan) | Seluruh posisi hutang seorang pemasok; baris tagihan/kontrabon bersisa punya tombol "Bayar". Semua PT: angka per PT, tidak dijumlah |
| **dokumen sumber** | Rincian jurnal › "Buka Dokumen Sumber" (PK-43) · angka laporan bertautan "Lihat mutasi akun ini di buku besar" | Dokumen yang melahirkan jurnal. Dari angka laporan (Laba-Rugi, Neraca, Neraca Saldo, Arus Kas, Perubahan Ekuitas, realisasi Anggaran, Konsolidasi) → buku besar akun → jurnal → dokumen sumber |
| **telusuri angka** | Petunjuk "Pilih satu PT untuk menelusuri angka ini." · "Pindah ke … untuk menelusuri angka ini." | Telusur hanya di satu PT: di Semua PT atau angka milik PT lain, layar menyebut PT yang harus dipilih |

### 9.33 Lembar Insentif ke gaji: cara insentif masuk penggajian, tagihan insentif antar-PT (KM-T4)

Istilah sambungan Lembar Insentif ke gaji dan buku besar (`docs/blueprint/unit/KM-T4.md`, keputusan K-22, K-26). Sakelar
per PT diubah di Pusat Pengaturan; layar Target & Aturan hanya menampilkan kesiapannya.

| Istilah | Teks layar | Arti |
|---|---|---|
| **cara insentif sales masuk penggajian** | Pengaturan "Cara insentif sales masuk penggajian": "Komisi otomatis: dicadangkan, dilunasi lewat gaji" · "Dibayar saat faktur terbit" · "Tidak ada komisi di gaji" · "Dari Lembar Insentif yang disahkan" · "Komisi otomatis + Lembar Insentif (keduanya dibayar)" (KA-7) | Sakelar per PT. Pada pilihan Lembar Insentif, komisi otomatis berhenti masuk slip PT itu; lembar yang disahkan menjadi beban insentif dan baris slip gaji bulan bayarnya. Pada pilihan keduanya, slip memuat komisi otomatis (dicadangkan tiap bulan) **dan** baris lembar yang disahkan. Di layar Skema & Tarif sakelar ini tampil sebagai "Sumber insentif" (§9.36) |
| **kesiapan beralih** | Kartu "Kesiapan beralih ke Lembar Insentif" · lencana Siap / Belum · "Ubah di Pusat Pengaturan" | Daftar periksa sebelum PT dialihkan: pencocokan angka dua bulan terakhir, saldo hutang insentif nol, sales tertaut karyawan, tidak ada proses gaji belum diposting yang memuat komisi otomatis |
| **masuk gaji** (baris lembar) | Konfirmasi Sahkan "Beban insentif Rp … dibukukan per {tanggal} dan {n} baris masuk gaji {bulan tahun}" · "Dibayar lewat {nomor penggajian}" | Baris lembar yang disahkan di PT bermode Lembar Insentif menjadi baris Insentif di slip gaji bulan bayarnya; sesudah gajinya diposting baris itu ditandai dibayar |
| **keputusan saja** | Pita "PT ini masih memakai komisi otomatis. Lembar ini tercatat sebagai keputusan dan tidak masuk gaji." | Lembar di PT yang belum dialihkan: disahkan tanpa jurnal dan tanpa baris gaji |
| **tagihan insentif antar-PT** | Daftar "Tagihan insentif antar-PT" (Nomor, Dari PT, Kepada PT, Nominal, Sisa, Status) · lencana Menunggu jurnal gaji · Belum lunas · Lunas · Dibatalkan · tombol "Catat pelunasan" | Tagihan PT yang menggaji sales (penagih) kepada PT pemilik Lembar Insentif (tertagih) untuk insentif yang dibayar lewat gajinya. Lahir saat gaji diposting; dilunasi dengan kas keluar di PT tertagih dan kas masuk di PT penagih |
| **satuan dasar** (tarif komisi) | Kolom "Tarif" "/satuan dasar" · isian "Tarif (Rp per satuan dasar)" · rincian komisi "Rp …/yard" (satuan dasar barang baris itu; cadangan "/satuan", KA-10) | Tarif komisi otomatis dikalikan jumlah satuan dasar barang; isian "Satuan" di tarif tidak ada lagi. Jangan menulis "meter" tetap |

### 9.34 Kartu Capaian & Insentif Saya, komisi otomatis (cara lama) (KM-T5)

Istilah kartu milik sales dan bagian sisa komisi otomatis di Target & Aturan (`docs/blueprint/unit/KM-T5.md`, keputusan
K-22, K-46). Sales hanya melihat angkanya sendiri; nominal tampil setelah lembar disahkan. **Diperbarui KA-9/KA-10
(23 Nov 2026):** catatan kartu tidak lagi menyebut "sampai PT ini beralih"; bagian "Komisi otomatis (cara lama)" pindah
ke tab Skema & Tarif (§9.36).

| Istilah | Teks layar | Arti |
|---|---|---|
| **Capaian & Insentif Saya** | Kartu "Capaian & Insentif Saya — {bulan tahun}" · pemilih "Bulan" · baris "Omzet" ("Rp … dari target Rp … ({persen} %)"), "Uang masuk", "Realisasi harga" · "target belum diisi" · "Data per pukul {jam} WIB" · memuat "Memuat capaian…" · galat "Capaian belum bisa dimuat." + "Coba lagi" | Kartu di Beranda Sales, Profil Saya (di bawah slip, hanya bila berisi), dan HP (Penagihan & Target › Target & Insentif; Beranda HP di PT Lembar Insentif). Angka capaian = angka Capaian (KM-T2) untuk sales itu sendiri, tanpa margin dan tanpa piutang |
| **insentif yang sudah disahkan** | Bagian "Insentif yang sudah disahkan" · baris "{komponen} — {periode dasar}" + nominal · lencana Disahkan · Dibayarkan · "Dibayar bersama gaji {bulan tahun}" · "Sudah dibayar (gaji {bulan tahun})" · "Jumlah" · tombol "Angka dasar" ("Omzet Rp … / target Rp …", "Uang masuk Rp … / target Rp …", "Realisasi harga … %") · tanda "Penyesuaian" + catatan · kosong "Belum ada insentif yang disahkan untuk Anda." · catatan "Nominal insentif diputuskan pimpinan dengan melihat capaian. Tidak ada rumus otomatis." | Baris lembar insentif milik sales yang sudah disahkan dengan periode bayar = bulan kartu, beserta angka dasar yang dipotret saat baris dibuat. Lembar draf dan diajukan tidak terlihat oleh sales |
| **komisi berjalan (hitungan otomatis)** | Baris "Komisi berjalan (hitungan otomatis)" · catatan "Nominal di lembar insentif diputuskan pimpinan dengan melihat capaian. Komisi berjalan dihitung otomatis dari tarif komisi PT ini." · PT keduanya: "PT ini membayar keduanya: komisi berjalan dihitung otomatis dari tarif komisi, dan nominal di lembar insentif diputuskan pimpinan dengan melihat capaian." · daftar "Rincian komisi otomatis" (§9.36) | PT yang komisi otomatisnya berjalan (komisi otomatis saja, atau keduanya dibayar): komisi mesin bulan itu (dulu kartu "Komisi MTD"). Kalimat lama "… sampai PT ini beralih ke Lembar Insentif." dicabut KA-9 karena tidak cocok untuk PT keduanya |
| **komisi otomatis (cara lama)** | *(KM-T5; dicabut dari Target & Aturan oleh KA-9)* Target & Aturan kini hanya kartu tautan "Sumber insentif, tarif komisi, pengali, dan akrual komisi kini dikelola di SDM › Kinerja & Insentif › Skema & Tarif". "Akrual komisi bulanan" + tombol "Bukukan akrual komisi {bulan}" / "Bukukan koreksi akrual komisi {bulan}" dan "Jenjang komisi per sales" pindah ke tab Skema & Tarif; "Tarif komisi per PT × kategori" diganti pohon tarif (§9.36); "Cara menghitung komisi sales" ("Per SKU (tarif per barang)" · "Berjenjang dari pencapaian target") di bagian tertutup "Lanjutan" tab itu | Sisa layar komisi mesin (dulu tab "Komisi Otomatis" dan "Skema (Arsip)", serta kartu akrual di "Kinerja Sales") |
| **Insentif Sales** (beranda admin) | Kartu "Insentif Sales" · sub-teks "Belum dibayar" · "Estimasi bulan ini" | PT Lembar Insentif: jumlah baris lembar disahkan yang belum dibayar lewat gaji; PT komisi otomatis: estimasi komisi bulan berjalan |

### 9.35 Rute Produk (MP-T1)

Istilah tab Rute di Master Produk (`docs/blueprint/unit/MP-T1.md`, keputusan K-57, K-65, K-70, K-71, K-73).

| Istilah | Teks layar | Arti |
|---|---|---|
| **Rute** | Tab "Rute" · judul "Rute di PT ini" · tombol "Buat rute", "Usulkan dari data lama" | Urutan langkah dari bahan sampai barang di PT aktif: beli dari pemasok, makloon per tahap, atau produksi sendiri |
| **Rute utama** | Lencana "Utama" · tombol "Jadikan utama" | Rute yang dipakai pembelian dan SPK makloon; satu per artikel (atau per varian bila ada pengecualian). Produk hasil R&D baru bisa dirilis bila punya rute utama |
| **Langkah** | "Langkah 1", "Jenis langkah": "Beli dari pemasok" · "Makloon" · "Produksi sendiri" · "Tahap" · "Mitra makloon (boleh menyusul)" · "Kontrak (boleh menyusul)" · "Bahan masuk" | Satu proses dalam rute; tahap asal → hasil dibaca dari Master Tahapan Proses, sehingga pilihan tahap hanya yang menerima hasil langkah sebelumnya |
| **Khusus varian** | Lencana "Khusus varian {SKU}" · pilihan "Berlaku untuk": "Semua varian artikel ini" / "Khusus {SKU}" | Rute pengecualian untuk satu varian; mengalahkan rute artikel untuk varian itu |
| **Rute awal (data lama)** | Keterangan kartu "Rute awal (data lama)" · "Dari R&D" | Asal rute: dibuat dari resep proses/BOM/sumber restock lama, atau lahir dari putusan sample R&D |
| **Isi dari rute utama** | Kotak "Isi dari rute produk (disarankan)" di pop-up "Buat Order Makloon" · "Barang yang dibuat (hasil akhir)" · "Jumlah hasil" · tombol "Isi dari rute utama" | Mengisi bahan, jumlah bahan, langkah, mitra, kontrak, resep dari rute utama barang hasil (MP-T2) |
| **Mitra belum diisi** | Rincian SPK: "Mitra langkah ini belum diisi — bahan belum bisa dikirim." · "Pilih mitra…" | SPK draf boleh tanpa mitra (K-61); kirim bahan baru bisa sesudah mitra dipilih (MP-T2) |
| **Tujuan kirim sample** | Pop-up kirim sample: "Cari pemasok atau mitra makloon…" · baris "Pemasok · …" / "Mitra makloon · …" | Pemasok atau mitra makloon yang mengerjakan proses jenis sample (labdip → celup, proofing → printing) (MP-T3) |
| **Cara tarif mitra makloon** | Form putus pemenang: "Per proses (harga per satuan kain)" · "Borongan (satu harga per lot)" · "Harga borongan per lot (Rp)" | Bentuk kontrak makloon yang lahir dari putusan sample (K-68, MP-T3) |
| **Kain dasar menyimpang** | Form permintaan proofing: "Alasan bila kain dasar menyimpang (tahap bukan PFP atau jenis kain beda dari target)" | Proofing di atas kain dasar yang bukan PFP atau jenis kainnya beda boleh dengan alasan tercatat (K-72, MP-T3) |
| **Teruskan ke mitra berikut** | Rincian SPK: tombol "Teruskan ke {mitra langkah berikut}" · pop-up "Jumlah diteruskan", "Rincian roll dari surat jalan mitra (boleh kosong…)" · catatan "Diteruskan langsung ke {mitra} · {jumlah} oleh {nama}" | Kain hasil satu langkah dikirim langsung dari mitranya ke mitra langkah berikut tanpa masuk gudang; dicatat MD (K-62, K-66, MP-T4a) |
| **Pengajuan klaim ditolak** | Panel klaim: "Pengajuan terakhir ditolak oleh {nama}: {alasan}. Ajukan keputusan baru." · "Ditolak QC: {jumlah} ({alasan})" | Penolakan pengajuan tidak menutup selisih; klaim kembali perlu tindakan (MP-T4a) |
| **Stok di mitra** | Tab "Stok di Mitra" (Gudang › Stok Barang) · kolom "Di mitra" · "dikirim … · kembali … (ditahan)" · "Nilai di mitra" · "termasuk jasa …" · ringkasan "Per mitra" | Kain/benang milik PT yang sedang dikerjakan mitra makloon, per mitra × SPK × tahap. Nilainya = nilai bahan yang dikirim + jasa langkah sebelumnya yang sudah diterima (bukan menunggu dibayar) (G2-F) |
| **Tenggat langkah** | Lencana "Lewat tenggat" · "Mendekati tenggat" · "Dalam tenggat" · "Tanpa tenggat" · "Tenggat {tanggal} (lead time kontrak 5 hari) · 2 hari lagi" · pengaturan "Ingatkan sebelum tenggat makloon (hari)" · pemberitahuan "Makloon mendekati tenggat / lewat tenggat — {SPK} langkah {n}" | Tanggal kain seharusnya kembali dari mitra: tanggal kirim + lead time langkah, kontrak, atau mitra. Langkah tanpa lead time tidak bertenggat (G2-F) |
| **Catat progres · janji kirim** | Tombol "Catat progres" · pop-up "Persen selesai (%)", "Sudah selesai", "Janji kirim baru", "Catatan" · Riwayat "progres 60% · janji kirim …" | Kabar mitra di tengah jalan; janji kirim baru menggeser perkiraan tiba barang (tenggat tidak berubah) (G2-F) |
| **Rantai proses** | Tombol "Rantai" · pop-up "Rantai proses — {SPK}" · "Tahap 1", "Tahap 2" · "bahan dari {SPK}" / "hasil ke {SPK}" | SPK yang hasilnya menjadi bahan SPK berikutnya (benang → greige → PFD/PFP → jadi), ditelusuri dari roll (G2-F) |
| **Surat jalan kirim bahan makloon** | Rincian SPK: "Surat jalan {nomor} · {n} roll · {jumlah}" · cetak "Surat Jalan Kirim Bahan Makloon" (Dikirim dari, Peruntukan, daftar roll) | Dokumen tiap pengiriman bahan ke mitra (dari gudang atau diteruskan dari mitra), memuat daftar roll (K-75, MP-T5a) |
| **Peruntukan** | Wizard: "Peruntukan bahan" — "Untuk pelanggan" · "Untuk toko" · "Stok" | Untuk siapa bahan greige/PFD/PFP dikeluarkan (K-74, MP-T5b) |
| **Menunggu faktur** | Rincian SPK › Tagihan jasa: lencana "Menunggu faktur" · tombol "Cocokkan faktur" · pop-up "No. faktur mitra", "Nilai jasa di faktur (tanpa PPN)", "PPN di faktur", "Total hutang" | Jasa makloon sudah diterima tetapi belum menjadi hutang sampai faktur mitra dicocokkan (PT bersakelar "Jasa makloon menjadi hutang" = saat faktur; K-78, MP-T4b). Pakai "faktur mitra", bukan "invoice" |
| **Borongan (SPK)** | Langkah SPK: catatan "Borongan {no. kontrak}: ditagih sekali di langkah {n}." | Satu kontrak borongan yang dipakai beberapa langkah ditagih satu kali di langkah terakhirnya (K-81, MP-T4b) |
| **GR/IR jasa makloon** | Hutang › GR/IR: kolom "PO / SPK", "Pemasok / mitra", "Diretur / klaim"; status "Makloon · {status}"; "menunggu faktur: VBM-…"; aksi "Cocokkan faktur di rincian SPK" | Jasa makloon yang hasilnya sudah diterima tetapi faktur mitranya belum dicocokkan, per SPK (K-82, MP-T4b) |
| **Kembali (satu baris)** | Rincian dokumen yang dibuka dari layar lain: "← Kembali ke {layar asal}" · tautan kecil "Daftar {…}" di baris yang sama | Satu tombol kembali utama ke layar asal; daftar dokumen tetap terjangkau lewat tautan kecil. Dulu dua "Kembali" bertumpuk (cek layar pemilik 16 Nov) |
| **Rantai artikel** | Pengaturan "SPK & rute wajib ikut rantai artikel" · Wizard › Ringkasan: "Rantai artikel sesuai rute “…”", "SPK ini menyimpang dari rantai artikel — wajib alasan", "Data rantai artikel belum lengkap (belum diperiksa di PT ini)" | Benang A → greige A → PFD/PFP A → jadi A: bahan tiap langkah sekeluarga dengan barang hasilnya lewat kain dasar, dan urutan tahap SPK sama dengan rute terdaftar (G2-E, O11-1/O11-3) |
| **Aturan hasil** | Tab "Aturan Hasil Makloon" (Master Pembelian) · "Versi baru" · "Akhiri aturan" · tingkat "Tahap / Artikel / Mitra / Mitra × artikel" · sumber susut "aturan hasil Celup · Jadi Lurik sejak …" | Susut, barang sisa, dan hasil per satuan bahan satu tahap makloon, boleh khusus satu artikel hasil dan/atau satu mitra, berlaku sejak tanggal mulai; kontrak mitra tetap menimpa (G5-D, O12-1) |
| **Hasil nyata** | Kolom "Hasil nyata (pembanding)" di Aturan Hasil dan Perkiraan Hasil Jadi · pengaturan "Hasil nyata makloon dihitung dari (bulan)" | Susut yang benar-benar terjadi pada penerimaan hasil makloon beberapa bulan terakhir, per satuan; hanya pembanding (G5-D) |
| **Perkiraan hasil jadi** | Tab "Perkiraan Hasil Jadi" (Pembelian › Pengadaan) · "Stok tersedia · Di mitra / SPK berjalan · PO bahan belum datang" · "Faktor ke jadi" · "HPP / yard jadi" | Berapa barang jadi yang bisa dihasilkan dari benang, greige, atau PFD yang ada lewat rute utama artikel, dengan rumus SPK; tiga sumber ditampilkan terpisah (G5-D, O12-2) |
| **Yard per kg** | Induk produk › "Yard per kg (opsional, estimasi makloon)" · pengaturan "Hitung kg ke yard makloon memakai" | Angka panjang kain per kg yang biasa dipakai MD untuk estimasi benang (kg) → kain (yard), pengganti gramasi × lebar bila dipilih (G5-D, O12-3) |
| **Kain dasar pengganti** | Ubah induk › "Kain dasar pengganti" · tab Informasi "Pengganti terdaftar: …" | Induk lain yang sah menjadi bahan artikel ini selain kain dasar utamanya, mis. greige pengganti bila greige utama habis (O11-2) |
| **Menyimpang dari rute artikel** | Izin "Menyimpang dari rute artikel (alasan wajib)" · isian "Alasan menyimpang dari rute *" · linimasa SPK "Menyimpang dari rute artikel — alasan: …" | SPK yang bahan/tahapnya di luar rantai artikel; di PT bermode tegas wajib alasan dan izin ini, tercatat di SPK dan jejak (O11-3) |
| **Data rantai artikel** | Alat data master › "Data rantai artikel": "Produk tanpa tahap" · "Artikel makloon tanpa kain dasar" · "Artikel makloon tanpa rute" · "Rute tidak sesuai kain dasar" · tombol "Buka artikel" | Daftar yang perlu dilengkapi MD sebelum PT menyalakan pengaturan rantai artikel (O11-4) |


### 9.36 Komisi per artikel: Skema & Tarif, pengali harga, pengali capaian, keduanya dibayar (KA-1…KA-10)

Istilah tab **SDM › Kinerja & Insentif › Skema & Tarif** dan rincian komisi sales (rancangan
`docs/superpowers/specs/2026-11-23-komisi-per-artikel-design.md`, keputusan pemilik 23 Nov 2026: per artikel dengan
pengecualian varian, aturan ikut tanggal pesanan dibuat). **"artikel"** di sini = induk produk (warna/grade = varian), sama
dengan Rute Produk (§9.35) — larangan "artikel (di label)" di §9.3 (Bahasa kartu Pengaturan) berlaku untuk menyebut satu produk/barang, bukan induk.
Kunci pengali tampil di Pusat Pengaturan sub-judul "Komisi sales: pengali" dengan label yang sama.

| Istilah | Teks layar | Arti |
|---|---|---|
| **Skema & Tarif** | Tab "Skema & Tarif" (sesudah Lembar Insentif) · bagian "1. Sumber insentif", "2. Tarif komisi", "3. Pengali harga", "4. Pengali capaian", "5. Batas margin", "Lanjutan" (tertutup), "Akrual komisi bulanan", "Simulasi"; mode "Semua PT": kartu "Tarif Semua PT" | Satu tempat semua aturan komisi PT. Bagian 3–5 = kartu Pusat Pengaturan tertanam (berlaku mulai, alasan, "Riwayat perubahan"). Mode "Semua PT": hanya tarif Semua PT dan aturan grup bagian 3–5 |
| **Sumber insentif** | Pilihan "Komisi otomatis" · "Lembar Insentif" · "Keduanya dibayar" · tombol "Simpan sumber insentif" · peringatan "Insentif dari dua sumber dibayar bersama." · konfirmasi dari "Dibayar saat faktur terbit": "Cara pembukuan berubah menjadi dicadangkan tiap bulan." | Wajah layar sakelar "Cara insentif sales masuk penggajian" (§9.33). "Keduanya dibayar" = komisi otomatis + lembar yang disahkan sama-sama masuk gaji. Pilihan "Tidak ada komisi di gaji"/"Dibayar saat faktur terbit" tampil apa adanya + "Ubah di Pusat Pengaturan" |
| **keduanya dibayar** | Pilihan "Keduanya dibayar" · keterangan "Komisi otomatis dan Lembar Insentif sama-sama masuk gaji." · catatan kartu sales "PT ini membayar keduanya: …" | Mode `auto_and_sheet` (KA-7): slip memuat komisi otomatis dan baris Insentif lembar sebagai baris terpisah; jurnal akrual komisi dan beban lembar terpisah. Jangan menulis "double" |
| **tarif komisi** (tiga tingkat) | Kolom "Kategori / artikel / varian" · "Tarif per satuan dasar" · "Batas margin" · teks "tarif kategori" · "tarif sendiri" · "tarif Semua PT" · "ikut kategori Rp …" · "ikut artikel Rp …" · "{n} artikel · {m} bertarif sendiri" · "{n} varian bertarif sendiri" · tombol "Atur tarif", "Atur tarif kategori", "Ubah", "Hapus tarif", "Riwayat" | Rp per satuan dasar barang (yard). Urutan pencarian: tarif varian → tarif artikel → tarif kategori, tiap tingkat PT ini dulu lalu Semua PT. Tanpa tarif di ketiganya = baris pesanan tidak berkomisi. Varian/warna baru otomatis ikut artikelnya |
| **belum ada tarif** | "Belum ada tarif — sales tidak mendapat komisi untuk kategori ini" · "Belum ada tarif — kategorinya belum bertarif" · petunjuk "Mulai dari tarif kategori: cukup atur tarif tiap kategori. Tarif artikel dan varian boleh menyusul …" | Kategori/artikel tanpa tarif di tingkat mana pun. Pengguna baru cukup mengisi tarif kategori |
| **pengecualian varian** | Baris varian "tarif sendiri" · hapus: "Varian ini kembali ikut tarif artikelnya (atau kategorinya bila artikel tidak bertarif)." | Tarif khusus satu varian (warna/grade) yang mengalahkan tarif artikelnya |
| **Berlaku untuk** (tarif) | Pop-up tarif: "Berlaku untuk" "PT ini ({PT})" / "Semua PT" · peringatan "Tarif Semua PT berlaku untuk setiap PT yang tidak punya tarif sendiri di tingkat ini." · "Mengubah tarif ini berlaku untuk semua PT." | Lapisan tarif. Mengubah tarif Semua PT dari dalam satu PT berawal "PT ini"; tarif grup diubah bila dipilih sendiri |
| **tarif berlaku ke depan** | "Tarif berlaku untuk pesanan yang dibuat sesudah disimpan; pesanan lama memakai tarif saat pesanan dibuat." | Aturan komisi tiap baris dipotret saat pesanan dibuat; tarif baru tidak berlaku mundur. Pesanan sebelum rilis dipotret sekali saat aplikasi pertama menyala sesudah rilis |
| **Ubah banyak** | Tombol "Ubah banyak ({n})" (pilih beberapa artikel) · isian tarif + "Alasan perubahan" | Satu tarif untuk beberapa artikel sekaligus di PT ini (beralasan, tercatat di Jejak Audit) |
| **Unduh / Unggah Excel** | Tombol "Unduh Excel", "Unggah Excel" · kolom "Kode artikel", "Nama artikel", "Kategori", "Kode varian", "Tarif per satuan dasar", "Batas margin %", "Asal tarif", "ID artikel", "ID varian" · lencana pratinjau "Baru" · "Diubah" · "Sama" · "Galat" · saringan "Yang berubah & galat" / "Galat saja" / "Semua baris" · tombol "Terapkan {n} perubahan" · "Perbaiki baris bergalat di Excel lalu unggah ulang." | Tarif artikel + pengecualian varian lewat lembar kerja; pratinjau tidak menyimpan apa pun. Kolom ID mengenali baris dengan pasti (kode artikel bisa kembar) — jangan diubah |
| **pengali harga** | Bagian "3. Pengali harga" · "Dasar menilai harga jual untuk komisi": "Diskon baris (cara lama)" · "Selisih dari harga acuan" | Faktor yang mengalikan komisi menurut harga jual. Bawaan "Diskon baris (cara lama)" (angka PT yang tidak disentuh tidak berubah) |
| **pita harga** (pita pengali) | Pengaturan "Pita pengali menurut selisih harga" · kolom "Sampai selisih (%)", "Pengali komisi" · baris terakhir kosong = sisanya · rincian "{selisih}% di bawah harga acuan" | Basis "Selisih dari harga acuan": selisih% = (harga acuan − harga bersih) / harga acuan × 100; baris pertama yang batasnya ≥ selisih dipakai (batas termasuk). Harga ≥ acuan selalu ×1,0 ("Harga jual tidak di bawah harga acuan"). Acuan mengikuti "harga acuan" Meja Insentif (§9.14). Artikel boleh punya pita sendiri di pop-up tarifnya. Pakai "pita", bukan "band"/"rentang" |
| **aturan harga khusus** | Pengaturan "Aturan harga khusus & pesanan khusus" · kolom "Asal harga" ("Harga khusus" · "Harga pelanggan" · "Pesanan khusus"), "Cara" ("Ikut cara harga" · "Pengali tetap"), "Pengali komisi" · rincian "Harga khusus, memakai pengali tetap" | Baris berharga khusus (persetujuan Manajer), harga pelanggan, atau pesanan khusus memakai pengali tetap walau harganya = acuan, atau ikut basis PT. Harga PT/umum selalu ikut cara harga |
| **tanpa harga acuan** | Rincian "Harga acuan belum ada, komisi tidak dikurangi" · "Diskon baris di bawah ambang" · "Diskon baris melewati ambang" | Baris tanpa harga pembanding (pesanan lama sebelum KM-T1) memakai cara diskon baris lama |
| **pengali capaian** | Bagian "4. Pengali capaian" · "Kalikan komisi dengan pengali capaian target" (bawaan mati) · "Capaian target dihitung dari": "Omzet bersih" · "Uang masuk" · "Jenjang pengali menurut capaian" (kolom "Capaian mulai (%)", "Pengali komisi"; wajib ada baris 0) | Komisi bulan itu dikalikan menurut capaian target **bulanan** sales pada bulan uang masuk; jenjang = nilai yang berlaku akhir bulan itu, dibekukan saat akrual dibukukan. Tanpa target bulanan / "Semua PT" / mati → ×1,0. "Jenjang" dipakai karena nama pengaturannya; arti = tingkat capaian |
| **batas margin** | Bagian "5. Batas margin" ("Batas komisi terhadap margin", bawaan untuk tarif baru) · kolom tarif "Batas margin" ("tidak dibatasi" bila 0) · rincian sales "dibatasi batas margin" | Komisi satu baris paling banyak X% margin barisnya (hanya bila biaya pokok diketahui). Sales tidak pernah melihat angka margin/biaya pokok |
| **Simulasi** | Bagian "Simulasi" · "Pilih sales", bulan, "Tarif percobaan per satuan dasar" · tombol "Hitung simulasi" · kolom "Artikel", "Yard / satuan dasar", "Tarif", "Pengali harga", "Pengali capaian", "Aturan sekarang", "Dengan perubahan", "Selisih" · "Hasil untuk {sales} · {bulan}" · baris info "Komisi bulan ini menurut aturan saat pesanan dibuat: Rp …" · peringatan "Draf tidak berpengaruh: PT ini memakai cara hitung berjenjang." / "Komisi otomatis tidak dibayar di PT ini." · yard/tarif/pengali yang berbeda ditulis "kiri → kanan" (mis. "179,59 → 1.981,78") | Coba dulu tanpa menyimpan: komisi sales sebulan, kedua kolom dihitung dengan aturan hari ini (kiri) dan dengan tarif percobaan (kanan) seakan pesanan bulan itu dibuat dengan aturan itu, jadi selisihnya murni akibat perubahan. Angka yang akan dibayar (aturan saat pesanan dibuat) ada di baris info |
| **Rincian komisi** (sales) | Kartu "Capaian & Insentif Saya" › "Rincian komisi otomatis" · Beranda Sales "Rincian Komisi per Artikel" (kolom Tarif · Pengali harga · Pengali capaian) · "Rp …/yard" · asal tarif "Tarif artikel (PT ini)" / "Tarif varian (PT ini)" / "Tarif kategori (Semua PT)" (kartu: dalam kurung sesudah tarif; beranda: baris kedua sel Tarif) · "×0,8 · 2% di bawah harga acuan" · "dibatasi batas margin" | Penjelasan angka komisi per artikel untuk sales: tarif + asalnya, pengali harga + alasannya, pengali capaian. Pengali "—" = tidak berlaku pada periode itu |

### 9.37 Setor pajak: PPN, PPh 23, PPh 4(2) (G1-B, TAX-S)

| Istilah | Tampil di layar | Arti |
|---|---|---|
| **setor pajak** | Tab "Setor pajak" (Pajak › PPN & PPh) · tombol "Buat setor pajak", "Posting", "Batalkan" · status "Draf · Sedang diposting · Jurnal gagal · Diposting · Dibatalkan" · pesan kas manual "Kas keluar ini tampak seperti setor pajak (kata …)" | Pembayaran hutang pajak (PPN, PPh 23, PPh 4(2), atau jenis tambahan) satu masa ke kas negara. Draf belum mengubah kas; posting = satu kas keluar dari rekening sumber + jurnal hutang pajak berkurang / kas berkurang (akun dari Pemetaan Akun PT). Batal membalik jurnalnya. Bukan "setoran kewajiban" gaji (BPJS/PPh 21, §9.11) dan bukan "setoran" titipan tunai (§9.22) |
| **kewajiban (buku besar)** | Kartu jenis "Kewajiban (buku besar) · Sudah disetor · Sisa" · form "Sisa kewajiban (buku besar): Rp …" · "Lebih/Kurang Rp … dari sisa kewajiban. Boleh, tetap bisa diposting." | Mutasi akun hutang pajak jenis itu di masa itu menurut buku besar (kredit − debit, tanpa jurnal setor). Bantuan mengisi nominal; setoran boleh berbeda dan selisihnya ditulis |
| **NTPN / nomor bukti setor** | Isian "Nomor bukti setor (NTPN)" · "Boleh diisi nanti" · bagian "Lampiran bukti setor" | Nomor bukti penerimaan negara dari bank/kas negara. Boleh diisi atau dilampirkan sesudah diposting |
| **jenis setor pajak** | Pengaturan "Jenis setor pajak" (Aktif · Kode · Nama jenis · Akun hutang) · kartu "Akun … belum diatur untuk PT ini — posting setor … akan ditolak" | Daftar pajak yang bisa disetor; tiap jenis menunjuk satu akun hutang di Pemetaan Akun (modul Pajak). Akun kosong = posting ditolak sampai Finance memetakannya |

### 9.37 Tunai belum disetor, Prive, komisi gagal dihitung (G1-A, 29 Nov)

| Istilah | Teks | Arti | Unit · tempat |
|---|---|---|---|
| **tunai belum disetor** | Pengaturan "Tunai belum disetor dihitung sudah dibayar" · kalimat tahan "Tunai Rp … masih di tangan sales (belum disetor) — barang dilepas sesudah setorannya diterima kasir/Finance." · notifikasi "Lewat batas bayar, tunai belum disetor — {nomor}" | Kwitansi tunai yang dicatat sales sebagai titipan dan titipannya belum disetor penuh. Uangnya belum sampai di kasir, jadi tidak membuka tahan bayar CBD/DP (keputusan M3); barang dilepas saat setoran diterima. Bedakan dari **titipan pelanggan** (uang pelanggan untuk pesanan berikutnya) | G1-A T1 · Kas & Bank › Titipan Sales, detail pesanan |
| **Prive** | Kategori kas "Prive (diambil pemilik)" (hanya arah keluar) · kebutuhan akun "Prive (diambil pemilik)" di Pemetaan Akun · pesan "Akun Prive belum ditetapkan untuk {PT}. …" · "Setoran Modal hanya untuk uang masuk. …" | Uang perusahaan yang diambil pemilik; dijurnal ke akun ekuitas dari Pemetaan Akun, bukan beban. "Setoran Modal" hanya untuk uang masuk dari pemilik | G1-A T4 · Kas & Bank › Transaksi Kas |
| **komisi gagal dihitung** | Slip "Komisi gagal dihitung: {galat}. Hitung ulang penggajian ini sesudah penyebabnya diperbaiki." · petunjuk proses "Komisi {nama} gagal dihitung — perbaiki penyebabnya lalu hitung ulang sebelum diajukan." · pesan 409 "Komisi {nama} gagal dihitung saat penggajian {nomor} dihitung, jadi belum bisa diajukan/disahkan/diposting. …" | Mesin komisi galat saat slip dihitung. Komisi slip itu 0 dan proses gaji tertahan (tidak bisa diajukan, disahkan, atau diposting) sampai dihitung ulang tanpa galat | G1-A T5 · SDM › Proses Gaji |

### 9.38 Visibilitas nominal (G3-C, 29 Nov)

| Istilah | Teks | Arti | Unit · tempat |
|---|---|---|---|
| **nominal tersamar** | "Rp ••••" (layar, cetak, WA), "••••" (ekspor, data) · terbilang "—" · Tanya KN "Nominal disembunyikan untuk peran Anda" | Angka uang yang tidak boleh dilihat peran pembaca. Daftar dan kolomnya tetap ada; yang disamarkan hanya angkanya. Angka satu rantai ikut tersamar (total, DPP, PPN, sisa tagihan, pembayaran per pesanan); jumlah, satuan, status, diskon %, tarif PPN, DP % tetap terlihat (M36). Bukan "kosong" dan bukan "Rp 0" | G3-C · semua layar pesanan, meja, cetak, ekspor |
| **Visibilitas Nominal** | Modul akses "Visibilitas Nominal" · "Lihat harga jual & nilai penjualan" · "Lihat HPP, biaya, nilai stok & margin" · ringkasan peran "Angka tampil “Rp ••••”: …" · "Perhatian — “Setujui” … tidak berlaku tanpa “Lihat harga jual & nilai penjualan”" | Izin per kelompok angka uang di peran (kustom). Tanpa izin lihat harga jual, izin menyetujui/mengubah/mengajukan harga jual tidak berlaku (M39); tanpa izin harga pokok, izin biaya lama (HPP, biaya Pesanan Khusus, margin) tidak berlaku (M41 b) | G3-C · Pengaturan › Peran & Hak Akses |


### 9.39 Pemasok non-produk, tagihan biaya, Hutang Biaya (G4-C, 29 Nov)

| Istilah | Teks | Arti | Unit · tempat |
|---|---|---|---|
| **pemasok non-produk** | Menu "Pemasok Non-produk" (Keuangan › Hutang) · keterangan "Dipakai semua PT; tagihannya per PT." · pesan tolak dokumen pembelian "“…” terdaftar sebagai pemasok non-produk (pemasok biaya), jadi tidak dipakai di {dokumen}. …" | Pemasok BIAYA (ATK, sewa, listrik, jasa, kurir) di master pemasok yang sama (`suppliers.vendor_kind="non_produk"`); tanpa PO, stok, harga pemasok, retur beli. Lawannya **pemasok produk**. Jangan "vendor", "vendor biaya", "supplier non-produk" pada teks baru (glosarium INV-CFG-TXT: "vendor" → "pemasok") | G4-C T1–T3 · master pemasok, pemilih pemasok pembelian |
| **tagihan biaya** | Tombol "Buat tagihan biaya" · pop-up "Buat tagihan biaya" · saringan Jenis "Tagihan biaya (Hutang Biaya)" · antrean "Tagihan biaya menunggu ACC" / kelompok Meja Keuangan "Tagihan biaya menunggu" · pratinjau "Tagihan biaya (pemasok non-produk)" | Tagihan dari pemasok non-produk tanpa PO: baris uraian + akun beban + nilai, PPN masukan opsional (≤ DPP × tarif PPN PT pada tanggal tagihan). `vendor_bills.bill_type="expense"`, izin modul "Pemasok Non-produk & Tagihan Biaya" (`expense_bill.*`). Sampai batas `kontrol.tagihan_biaya.batas_nominal` dicatat saat diajukan; di atasnya disetujui orang lain | G4-C T5–T10 · Hutang › Tagihan, Meja Keuangan, Pusat Persetujuan |
| **Hutang Biaya** | Akun "2-1120 Hutang Biaya" · kebutuhan akun "Hutang biaya" (Pemetaan Akun) · rekonsiliasi "Tagihan biaya belum lunas … · Saldo akun Hutang Biaya" · label jenis "Hutang Biaya" | Akun & buku pembantu hutang tagihan biaya (jenis hutang `ap_ledger="biaya"`); terpisah dari **Hutang Usaha** (tagihan pemasok produk). Pembayaran, kontrabon, dan selisih bayarnya mendebit akun ini | G4-C T4, T8 · jurnal, ringkasan hutang |
| **Ajukan** (tagihan biaya) | Tombol "Ajukan" di rincian tagihan biaya | Kirim draf tagihan biaya: di bawah batas langsung dicatat sebagai hutang; di atasnya menunggu orang kedua (bukan pengaju atau pengubah draf). Tagihan pemasok produk tetap "Kirim" | G4-C T6, T10 |

### 9.40 Titipan pelanggan per PT, Terima titipan, posisi bersih, rekening koran gabungan (G5-A, 30 Nov)

| Istilah | Teks | Arti | Unit · tempat |
|---|---|---|---|
| **titipan pelanggan** | Kotak "Titipan pelanggan" + "Titipan hanya bisa dipakai di PT tempat uangnya diterima." · isian kwitansi "Pakai titipan (tersedia Rp …)" (titipan PT kwitansi) · galat "Titipan pelanggan di PT ini tidak cukup (tersedia Rp …)." | Uang PELANGGAN yang disimpan untuk pesanan berikutnya (2-1400), **per PT** (keputusan M1): hanya bisa dipakai, dikembalikan, atau dialokasikan di PT yang menerimanya. Titipan lama dibaca milik PT pemilik data pelanggan. Bedakan dari **tunai belum disetor** (uang tunai yang masih di tangan pencatat, §9.37) — satu kwitansi tunai "Terima titipan" oleh sales melahirkan keduanya (M6) | G5-A T1 · kartu pelanggan, form kwitansi |
| **Terima titipan** | Tombol kartu pelanggan "Terima titipan" · pop-up "Terima titipan · {pelanggan}" · "Seluruh uang menjadi titipan pelanggan di {PT} (tanpa pesanan)." · tombol "Simpan titipan" · konfirmasi "… Seluruh uang menjadi titipan pelanggan di {PT}." · kwitansi berlabel "Titipan (tanpa pesanan)" | Uang pelanggan diterima tanpa dialokasikan ke pesanan mana pun (juga bila ada tagihan terbuka) | G5-A T2/T7 · kartu pelanggan |
| **Lapor titipan** | Tombol "Lapor titipan" · pop-up "Lapor titipan" ("Uang ini menjadi titipan pelanggan di PT ini setelah Finance memeriksa buktinya (tanpa pesanan).") · alasan tombol mati "Transfer titipan dicek Finance dulu — pakai “Lapor titipan” dengan bukti transfernya." · antrean "Lapor bayar menunggu dicek" berbaris "Titipan (tanpa pesanan) · transfer …" | Laporan bayar TANPA pesanan untuk transfer pelanggan yang dititipkan, dicatat oleh orang tanpa izin memutus laporan bayar; Finance menerimanya → kwitansi titipan (B3) | G5-A T2/T7 · kartu pelanggan, Meja Keuangan |
| **titipan siap pakai / menunggu kepastian** | Form kwitansi "Pakai titipan (siap pakai Rp …)" · "Rp … titipan menunggu kepastian (tunai belum disetor, giro belum cair, transfer belum cocok mutasi bank) — belum bisa dipakai sampai uangnya pasti diterima." · kartu pelanggan "Siap pakai Rp …" · kepala kartu "Titipan siap pakai Rp … · menunggu kepastian Rp …" · galat "Titipan pelanggan di PT ini yang siap dipakai Rp …; Rp … lagi menunggu kepastian (…) dan baru bisa dipakai sesudah …" | Titipan dari uang yang BELUM PASTI (tunai belum disetor, giro belum cair, transfer belum cocok mutasi bank di PT berdasar "terverifikasi") boleh dicatat tetapi belum bisa dialokasikan, dikembalikan, atau mengurangi eksposur kredit sampai sumbernya pasti (keputusan lead, sejalan M3). Posisi bersih tetap memuatnya (uangnya milik pelanggan) | G5-A R1 · form kwitansi, kartu pelanggan |
| **Terima laporan ini dengan mutasi ini (titipan)** | Kotak "Lapor titipan menunggu — mungkin uang mutasi ini" · tombol "Terima laporan ini dengan mutasi ini" · galat "Ada Lapor titipan {nomor} yang menunggu dengan nominal & tanggal yang sama. Terima laporan itu dulu bila uangnya sah (bisa bersama mutasi banknya di Rekonsiliasi), lalu catat kwitansi ini bila uangnya lain." · galat sebaliknya "Sudah ada kwitansi {nomor} dari mutasi bank bernominal & bertanggal sama untuk pelanggan ini. Bila uang laporan ini mutasi lain, terima laporan ini bersama mutasinya di Rekonsiliasi; bila uangnya sama, uang itu sudah tercatat — tolak laporan ini." | Lapor titipan diterima dengan mutasi bank sebagai buktinya (kwitansi titipan langsung terverifikasi); selama laporan itu menunggu, kwitansi NON-TUNAI lain untuk pelanggan itu (manual, Terima titipan, dari mutasi) dengan nominal cocok & tanggal dalam jendela bank ditolak; laporan tidak bisa diterima biasa bila kwitansi dari mutasi yang cocok sudah ada | G5-A R1/R2 · kwitansi, kwitansi dari mutasi, Terima laporan |
| **belum disetor / sudah disetor** | Tanda kwitansi "Belum disetor" · "Sebagian disetor" · "Sudah disetor" | Kwitansi tunai yang uangnya masih titipan di tangan pencatat (D1) sampai setorannya diterima kasir/Finance | G5-A T2/T7 · kartu pelanggan › Pembayaran |
| **posisi bersih** | Kartu angka "Posisi bersih" · kalimat "Pelanggan masih harus membayar Rp …" / "Titipan pelanggan lebih besar Rp …" / "Kita masih harus membayar Rp …" / "Uang muka & potongan lebih besar Rp … — siap dipotong." / "Tidak ada sisa di PT ini." · rincian "Piutang Rp … − uang muka pesanan Rp … − titipan Rp … − saldo kredit Rp …" · "Semua PT: posisi bersih per PT, tidak dijumlah lintas PT." | Pelanggan: piutang − (uang muka pesanan + titipan + saldo kredit) di satu PT; pemasok: hutang − (nota debit belum dipotong + uang muka pemasok). Angka buku pembantu; selisih dengan buku besar dilaporkan cek harian (kartu pihak Bagian 4) | G5-A T6/T7 · kepala kartu pelanggan & pemasok |
| **rekening koran gabungan** | Dropdown "Tampilan": "Gabungan" · "Piutang saja" · kolom "Piutang" · "Titipan & kredit" · "Posisi bersih" (pemasok: "Hutang" · "Uang muka" · "Posisi bersih") · PDF "Rekening Koran Gabungan Pelanggan" / "Rekening Koran Pemasok" | Buku besar akun piutang + titipan & saldo kredit (pemasok: hutang + uang muka) milik pihak itu di satu PT, satu baris per jurnal | G5-A T4/T5/T7 · kartu pelanggan & pemasok › Rekening koran |
| **vendor non-produk** | Kepala kartu pemasok "· Vendor non-produk" | Pemasok jasa/biaya (sewa, listrik, ATK); kartunya tanpa bagian barang (retur, PO & biaya masuk, penerimaan). Jenis diisi paket vendor biaya (VB-1); bawaan "Pemasok produk" | G5-A T6/T7 · kartu pemasok |

### 9.41 Kas kecil: pengeluaran, reimbursement, bukti kas keluar/masuk (G5-C, 30 Nov)

| Istilah | Teks | Arti | Unit · tempat |
|---|---|---|---|
| **pengeluaran kas kecil** | Chip "Pengeluaran" (Kas Kecil) · tombol "Catat pengeluaran", "Catat", "Ajukan", "Setujui", "Tolak", "Batalkan", "Anulir" · status "Draf · Menunggu persetujuan · Dicatat · Ditolak · Dibatalkan · Dianulir" · catatan form "Sampai Rp … langsung dicatat; di atasnya menunggu persetujuan orang kedua." · "Di atas Rp … untuk lokasi rekening ini — pengeluaran menunggu persetujuan orang kedua." · isian "PPN di nota (opsional) — Ditandai saja; nominal penuh tetap dicatat sebagai beban." | Belanja kecil yang langsung dibayar dari rekening Kas Kecil (bukan uang muka/PD): berkategori (kategori yang sama dengan LPJ), dicatat = kas keluar + jurnal beban kategori. Di atas batas lokasi rekening menunggu orang kedua. Kasnya dianulir dari dokumennya ("Anulir lewat Pengeluaran EXP-…" di Transaksi Kas) | KK-1 · Kas & Bank › Kas Kecil |
| **reimbursement** (klaim) | Chip "Reimbursement" · "Klaim reimbursement" · tombol "Buat klaim", "Ajukan", "Setujui", "Tolak", "Bayar", "Anulir" · isian "Uang dikeluarkan oleh" ("Saya sendiri (…)" · karyawan HR) · "Cara bayar": "Dibayar Finance" · "Lewat slip gaji" + "Periode slip gaji" · saringan "Belum dibayar" · rincian "Slip gaji {periode}: {status masukan gaji}" | Penggantian uang pribadi karyawan yang dipakai untuk keperluan kantor TANPA uang muka. Disetujui = beban dijurnal dan Hutang Reimburse Karyawan terbuka; dibayar Finance (kas keluar) atau masuk slip gaji periode pilihan. Bedakan dari "hutang reimburse" LPJ (kelebihan pengeluaran atas PD) — keduanya di akun yang sama | KK-1 · Kas & Bank › Kas Kecil |
| **Bukti Kas Keluar (BKK) · Bukti Kas Masuk (BKM)** | Tombol "Bukti kas" (baris Transaksi Kas, baris tercocok Rekonsiliasi Bank, rincian jurnal kas, rincian pengeluaran/klaim) · bagian "Bukti kas" · "Gabung transaksi" · "Buat bukti kas" · "Batalkan bukti" · isi "Per transaksi" · "Gabungan n transaksi" · "Dari mutasi bank" · nomor `{KODE PT}/BKK-YYMM-NNNN` | Dokumen cetak bernomor yang membuktikan uang keluar/masuk untuk SATU atau BEBERAPA transaksi kas satu rekening & arah (bawaan per transaksi; Finance boleh menggabung). Tidak menjurnal — transaksi kas & jurnalnya tetap milik dokumen asalnya. Dibatalkan = transaksinya bebas dibuatkan bukti baru (nomor berikutnya) | BK-1 · Kas & Bank › Transaksi Kas, Rekonsiliasi Bank |

### 9.42 Pelanggan = toko: pemilih toko, tanpa belanja, pegang, verifikasi, pergerakan (PLB Tahap 2, 13 Des)

| Istilah | Teks | Arti | Unit · tempat |
|---|---|---|---|
| **toko** · **pemegang** | "Nama toko / brand" · "Dipegang: {sales}" · "Belanja terakhir" · baris toko "Lepas" (belum dipegang) | Toko = pelanggan yang membeli atas nama usahanya; pemegang = sales yang memegang toko itu (satu per toko). "Pemegang" dipakai di layar, bukan "owner" atau "assigned sales". Toko tanpa pemegang disebut "lepas" | PLB-T2/T3 · pemilih toko (POS, checkout, pesanan khusus, sampel, HP sales) |
| **tanpa belanja** | "Tanpa belanja {n} hari" · "Toko tanpa belanja" (antrean) · pengaturan "Batas hari toko tanpa belanja", "Tindakan untuk toko tanpa belanja" [Hanya laporan · Masuk antrean keputusan manajer · Lepas dari sales otomatis], "Pengingat ke sales sebelum batas (hari)" · tombol "Pertahankan" · "Pindah sales" · "Lepas" | Toko yang tidak belanja (belanja = pesanan nyata, bukan walk-in/sampel/pengganti) selama batas hari, dihitung dari belanja terakhir di PT mana pun atau tanggal toko diserahkan ke pemegangnya bila lebih baru. "Pertahankan" menunda penilaian N hari tanpa mengubah pemegang. Bukan "dormant"/"nonaktif" (nonaktif = status toko) | PLB-T5/T6 · meja Admin Sales, kartu 360, Pengaturan › Penjualan › Pelanggan |
| **permintaan pegang** | Tombol "Ajukan pegang" · "Ajukan pegang toko" · antrean "Permintaan pegang" · tombol "Kirim permintaan", "Setujui" / "Tolak" | Sales mengajukan diri memegang toko yang belum dipegang; Admin Sales yang memutus. Sales tidak bisa mengambil toko yang sudah dipegang sales lain | PLB-T8 · pemilih toko, meja Admin Sales |
| **verifikasi toko** | Lencana "Terverifikasi" · "Menunggu verifikasi" · tombol "Kirim foto toko" · antrean "Verifikasi toko" · pengaturan "Wajib foto toko + lokasi saat daftar", "Toko baru wajib terverifikasi sebelum order" · pesan "Ambil foto depan toko dan izinkan lokasi HP dulu." | Bukti foto depan toko + lokasi HP, disetujui orang lain (Admin Sales/manajer, izin "customer.verify"). Pengunci order hanya berlaku bagi toko yang didaftarkan sesudah tanggal berlaku, selama pengaturan masih menyala. Bukan "verifikasi pesanan" (itu pemeriksaan pesanan Admin Sales) dan bukan "terverifikasi bank" (kwitansi) | PLB-T9/T10 · form daftar toko, kartu 360, meja Admin Sales |
| **pergerakan pelanggan** | Tab "Pergerakan Pelanggan" · bagian "Ringkasan per sales" (kolom "Toko dipegang", "Belanja di periode", "Tanpa belanja", "Baru", "Pindah masuk", "Pindah keluar"), "Daftar toko", "Riwayat pindah toko" | Laporan perpindahan toko per sales dalam satu periode. "Toko dipegang" = pemegang pada akhir periode; "Belanja di periode" = sales pesanannya. "Pindah" = pemegang sales berubah; pindah PT dengan sales yang sama tidak dihitung | PLB-T11/T12 · CRM & Pelanggan |

### 9.43 Kirim bahan makloon per roll (GRG, 17 Des)

| Istilah | Teks | Arti | Unit · tempat |
|---|---|---|---|
| **daftar kirim** | Tombol "Daftar kirim roll utuh" · pop-up "Daftar kirim roll utuh" · tombol "Simpan daftar (cek muat di handheld)" · status "Siap dicek di handheld" · "Sedang dicek di handheld ({m}/{e})" · "Sudah dicek" · "Terkirim" · "Dibatalkan" · tombol "Ubah daftar", "Batalkan daftar", "Kirim bahan sesuai daftar" · nomor "{SPK}/L{langkah}" | Dokumen roll UTUH yang akan dikirim ke mitra untuk satu langkah SPK makloon (`makloon_issue_plans`); satu daftar aktif per langkah, simpan ulang membawa versi (`rev`) supaya dua admin tidak saling menimpa diam-diam. Daftar TIDAK mengunci roll — roll yang diambil dokumen lain sebelum kirim ditolak dengan nomor rollnya. Bukan "surat jalan" (surat jalan lahir saat Kirim bahan) | GRG-T3/T6 · Order Makloon › kartu langkah |
| **saran roll utuh** | Tabel saran di pop-up daftar kirim (roll tercentang) · lencana "tambahan" untuk roll di luar saran · kotak "Tidak disarankan ({n})" + alasan per roll · tombol "Tambah roll lain (pindai/centang)" | Kombinasi roll utuh yang jumlahnya PALING DEKAT dengan jumlah SPK (seri → yang ≥ SPK), roll cadangan SPK ini dulu, lalu yang tertua (FIFO). Greige tidak dipotong. Roll tanpa tag aktif, panjang belum terverifikasi/kosong, atau satuan berbeda tidak disarankan (dan tidak ditebak) | GRG-T2/T6 · pop-up daftar kirim |
| **toleransi kirim** | Ringkasan "Target SPK {T} {unit} · batas {bawah}–{atas} ({p}%) · terpilih {n} roll = {total} {unit} (selisih ±x {unit} / ±p%)" · cip "Di dalam toleransi" · "Di luar toleransi — perlu persetujuan" · "Stok kurang" · "Tidak ada roll yang bisa disarankan" · pengaturan "Batas selisih kirim bahan tanpa persetujuan" (Pembelian › Makloon: kirim bahan) · izin "Setujui kirim bahan di luar toleransi" · tombol "Setujui selisih" · isian "Alasan selisih (wajib bila kiriman di luar toleransi)" | Batas selisih jumlah bahan yang dikirim dibanding jumlah SPK (bawaan 3 %, per PT). Di dalam batas kiriman langsung tercatat; di luar batas ditahan (409 "Kiriman … di luar toleransi …") sampai pemegang izin menyetujui dengan alasan ≥ 5 huruf. Berlaku untuk semua kiriman dari gudang sendiri (jumlah, pilih roll, daftar kirim); terusan dari mitra tidak dinilai. Bedakan dari **toleransi hasil** langkah (`tolerance_pct`, susut di mitra) | GRG-T1/T6 · Pusat Pengaturan, Order Makloon |
| **cek muat makloon** | Ubin C5 "Kirim makloon" (ikon truk) · jenis tugas "Keluar · Makloon" · status tugas "Siap muat" · "Sedang dicek" · "Sudah dicek · tunggu kirim di ERP" · kartu target "Terpindai {x} / {T} yard · {n} roll · batas {B}–{A}" · hasil "Cek muat BERSIH — {n} roll · {qty} {unit}. Admin menekan Kirim bahan di ERP." / "Cek muat TIDAK BERSIH: kembalikan roll merah ke rak, keluarkan dengan alasan, lalu Ulang cek muat." · tombol web "Kirim bahan sesuai cek muat", "Batalkan cek muat" · baris Radio C5 "Cek muat makloon" | Pemindaian truk dengan handheld C5 terhadap daftar kirim. Hanya roll daftar yang TERBACA alat yang dicatat keluar saat admin menekan Kirim bahan; ketikan manual bukan bukti. Opsional — bila dijalankan, hasilnya mengikat (tidak bersih/simulasi → kirim ditolak) | GRG-T4/T5/T6/T7 · C5 0.3.0-lab, Order Makloon |
| **kembalikan (roll bukan daftar)** | Baris C5 merah "Bukan daftar kirim · KEMBALIKAN ke rak" · kepala "Bukan daftar kirim ({n}) · KEMBALIKAN ke rak" · alasan Keluarkan "Sudah dikembalikan / dikeluarkan dari truk" · panel web "Kembalikan ke rak ({n}): …" | Roll ber-tag yang terbaca kuat di truk tetapi bukan anggota daftar (atau pengecualiannya ditolak ERP). Membuat hasil TIDAK BERSIH sampai rollnya dikembalikan ke rak dan dikeluarkan dengan alasan, lalu cek muat diulang. Roll asing lemah (jauh) tetap abu-abu "Roll di sekitar" dan tidak dihitung | GRG-T4/T7 · C5, panel daftar kirim |
| **tidak dimuat** | Panel web "Tidak dimuat ({n}): …" · dialog Selesaikan C5 "{n} roll daftar belum terbaca → dianggap tidak dimuat" | Roll daftar yang tidak terbaca alat (atau hanya diketik manual, atau tanpa tag aktif) saat cek muat. TIDAK mengotori hasil — roll itu hanya tidak ikut terkirim dan tetap Tersedia; kekurangannya terlihat di total vs toleransi | GRG-T4/T6/T7 · panel daftar kirim, C5 |

### 9.44 BS (barang sortir), BS kiloan, karung, Pesanan BS, penghapusan (BSK, 17 Des)

Spec: `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §1. Teks layar baru menulis "BS (barang sortir)" pada penyebutan pertama.

| Istilah | Teks | Arti | Unit · tempat |
|---|---|---|---|
| **BS (barang sortir)** | "BS (barang sortir)" · tab "Barang BS" · grade `BS` | Kain mutu terendah hasil sortir (grade `BS`, `domain_registry.GRADES`). Bisa berbentuk roll atau karung kiloan. BUKAN barang sisa | BSK · Gudang & Logistik › Stok Barang › Barang BS |
| **BS kiloan** | "BS Kiloan Campur" · jenis BS kiloan | BS berupa potongan/campuran, disimpan per karung dan dihitung kg; nilai di buku selalu 0; harga jual per kg dari Daftar Harga PT | BSK-T3 · Terima karung, Daftar Harga |
| **Karung BS** | "Karung" menggantikan "Roll" · "Karung KRG-… · 25,5 kg · BS Kiloan Campur" · tombol "Terima karung" | Wadah BS kiloan (`inventory_rolls`, `bentuk: "karung"`, satuan kg, nomor `KRG-…`). Tidak pernah dipotong; berat dikoreksi lewat stok opname | BSK-T3 · Stok BS, label QR/RFID |
| **Barang sisa** | "Barang sisa" (bukan "BS") | Sisa bahan masuk makloon (benang/greige) yang kembali, dan sisa potongan roll; dihitung sebagai barang sendiri dengan nilai paling tinggi sebesar batas persen nilai sisa makloon. Berbeda dari BS | KN_15 · makloon, potong · kode: lot `SISA-…`, `byproduct`, `makloon.batas_nilai_sisa_pct`, remnant |
| **Pesanan BS** · **Penjualan BS** | Tombol baris "Jual" · pop-up "Jual BS (Pesanan BS)" · "Pelanggan menerima BS — boleh membeli lewat Pesanan BS" · akun "Penjualan BS" (4-1100) | Pesanan khusus BS (`sales_orders.quality_class: "bs"`), izin `order.create`, hanya untuk pelanggan yang ditandai "menerima BS"; pendapatan ke akun Penjualan BS (`penjualan.pendapatan_bs`) dan tidak ikut insentif sales (kecuali `insentif.hitung_penjualan_bs` dinyalakan) | BSK-T6/T7 · Barang BS, kartu aturan grade pelanggan |
| **Turun mutu** · **beban penurunan mutu** | "Turunkan ke BS" · "Turunkan nilai" · akun "Beban Penurunan Mutu Persediaan" (5-9600) | Roll yang sudah punya harga pokok diturunkan jadi BS; selisih nilai (sesudah persen sisa `inventory.bs_nilai_sisa_pct`) dicatat di pembukuan sebagai beban penurunan mutu lewat satu pintu `bs_nilai.turunkan_nilai` | BSK-T1/T4 · Barang BS, Posting Gagal |
| **Penghapusan BS** | Chip "Penghapusan" · nomor `HBS-…` · "Ajukan hapus" · "Setujui" / "Tolak" | BS yang tidak laku dihapus lewat pengajuan dan persetujuan orang kedua (`bs.approve`); barang ditahan sejak diajukan; nilai (bila ada) dicatat beban penghapusan persediaan (5-9500). SOP: lepas label RFID sebelum barang dibuang | BSK-T10/T11 · Barang BS › Penghapusan, Pusat Persetujuan |

Catatan Tanya KN: Tanya KN / analitik pendapatan membaca akun 4-1000 saja (`analytics_catalog.REVENUE_ACCOUNT`), sehingga Penjualan BS (4-1100) tidak ikut angka pendapatan Tanya KN. Ini disengaja dan dicatat sebagai keterbatasan (spec §19).

### 9.45 Retur QC dua tahap: pemeriksaan awal, pemegang barang, kiriman ke Rancamalang, nasib barang, klaim pemasok (RQC, 17 Des)

Spec `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` (§5, §10, §12). Hanya retur `flow = "qc2"` (dibuat saat
pengaturan `returns.alur_dua_tahap` nyala); retur lama tidak memakai satu pun istilah di bawah.

| Istilah | Teks | Arti | Unit · tempat |
|---|---|---|---|
| **pemeriksaan awal** | Form "Ajukan retur" (G6-C, komputer dan HP) · bagian "Barang yang dikembalikan" · "Alasan" ("Alasan sama untuk semua barang") · "Foto barang" · "Permintaan toko" ("Ganti barang" · "Nota kredit" · "Perbaikan") · "Cara barang kembali" ("Dijemput" · "Dikirim toko" · "Diantar sales") · tanda "Hangtag atau label hilang" · pindai/ketik nomor roll · galat `PERIKSA_AWAL_BELUM_LENGKAP` "Roll {roll}: {kurang}. Lengkapi pemeriksaan awal dulu." | Isian sales SEBELUM retur diputus, satu kali kirim: roll dicocokkan dengan Surat Jalan ke toko itu, foto wajib untuk seluruh barang (bukan per roll), tanda label hilang diputus pemegang izin. Panjang per roll = sisa Surat Jalan kecuali diubah. Bukan "QC awal" — QC tetap di Rancamalang. Layar "Pemeriksaan awal" yang lama sudah tidak ada | RQC-T1/T11, G6-C · Ajukan retur |
| **permintaan toko** · **cara barang kembali** | "Permintaan toko" · "Cara barang kembali" di form, rincian retur, dan Pusat Persetujuan | Permintaan toko = keinginan pelanggan, bukan keputusan; hasil akhirnya tetap ditentukan pemutus dan Finance. Cara barang kembali = rencana dari sales beserta tanggal dan alamat jemput; kejadian sebenarnya dicatat saat barang diambil/diterima | G6-C · Ajukan retur |
| **Sudah saya periksa** | Centang "Sudah saya periksa" + catatan (dialog Pusat Persetujuan & detail retur) · galat `TANDA_BELUM_DIPERIKSA` | Pemutus (izin `sales_return.approve`) menyatakan sudah melihat roll bertanda hangtag hilang / label hilang-rusak sebelum menyetujui; disimpan sebagai `approval_ack` | RQC-T2/T12 · Persetujuan retur |
| **pemegang barang** | Kolom/pil "Pemegang barang" · tahap "Dibawa {pemegang}" · pilihan "Saya sendiri" · "Armada KN" · "Ekspedisi" · tombol "Ambil barang", "Catat diambil", "Kembalikan ke pelanggan" | Orang yang membawa roll retur sejak "diambil dari pelanggan" sampai roll tiba di gudang KN (sales / armada KN / ekspedisi). Bukan "pemegang" toko (§9.42) — selalu ditulis "pemegang barang" bila bisa tertukar | RQC-T3/T11 · HP sales, detail retur |
| **tanda terima retur** | "Tanda terima retur {nomor}" · tombol "Cetak" · "Kirim WA" · "Barang sudah dicatat diambil. Berikan tanda terima ini ke pelanggan." | Bukti untuk pelanggan bahwa roll returnya sudah diambil KN (roll + panjang/perkiraan, pemegang, waktu WIB); salurannya (cetak/WA) dicatat. Bukan nota kredit — uang belum diproses | RQC-T3/T11 · HP sales |
| **kiriman ke Rancamalang** (manifes) | Tab hub Retur "Kiriman ke Rancamalang" · nomor `KRT-…` · tombol "Kiriman baru", "Berangkatkan", "Catat diterima di gudang ini", "Catat biaya", "Batalkan kiriman" · status "Draf · Berangkat · Tiba sebagian · Tiba · Dibatalkan" · galat `ROLL_SUDAH_DI_KIRIMAN` "Roll {roll} sudah masuk kiriman {nomor}." | Satu dokumen pengiriman roll retur (dari toko/pemegang atau gudang) ke Gedung Retur Rancamalang; memuat banyak retur. Biaya kiriman (Finance, `post_logistics`) dibagi per roll ke tiap retur; bagian retur beralasan pelanggan = ongkir pelanggan. Di layar ditulis "kiriman", bukan "manifes" | RQC-T6/T13 · Retur › Kiriman ke Rancamalang |
| **ongkir pelanggan** | Baris penyelesaian "Dipotong ongkir retur (ditanggung pelanggan)" · antrean Finance "Ongkir retur perlu ditagih" · label alasan "Ongkir ditanggung KN/pelanggan" | Bagian biaya kiriman untuk retur yang alasannya dari pelanggan (master alasan keluhan, kolom "Ongkir ditanggung"); dipotong dari pengembalian (tunai → saldo → potong piutang), sisanya antre ditagih lewat nota debit | RQC-T6/T12 · dialog penyelesaian per roll, Perlu Tindakan |
| **persediaan retur dalam perjalanan** | Akun "Persediaan Retur Dalam Perjalanan" (1-1320) · Pemetaan Akun "Persediaan retur dalam perjalanan" · tombol "Tandai hilang" ("Nilai dalam perjalanan roll ini dihapus ke beban sekali; SPK tidak lagi menunggu roll ini.") | Nilai roll retur yang sudah dinota-kredit Finance tetapi belum tiba di gudang KN. Pindah ke Persediaan saat roll dipindai tiba; dihapus ke beban bila ditandai hilang. Buku pembantunya `return_transit_values`; jurnal manual ke akun ini ditolak | RQC-T4/T5 · Pemetaan Akun, detail retur |
| **uang pelanggan selesai** | Label status retur qc2 `*_settled` "Uang pelanggan selesai" · antrean Finance "Retur disetujui — proses uang pelanggan" | Finance sudah memproses sisi pelanggan (nota kredit, pengembalian dana, saldo, tukar, diskon) memakai klaim yang disetujui; barangnya bisa masih di jalan (lihat tahap barang). Hasil QC Rancamalang tidak mengubah angka ini | RQC-T4/T12 · daftar & detail retur, Perlu Tindakan |
| **tahap barang** | Pil "Barang: …" · "Masih di pelanggan" · "Dibawa {pemegang}" · "Di gudang {nama}" · "Dalam kiriman ke Rancamalang" · "Tiba di Rancamalang — menunggu QC" · "Sudah QC — menunggu nasib barang" · "Tuntas" · "Dikembalikan ke pelanggan" · "Barang tidak kembali (diskon)" · "Hilang di perjalanan" | Posisi barang retur qc2 (roll paling belakang), terpisah dari status uang | RQC-T3/T12 · daftar & detail retur |
| **nasib barang** | Panel "Nasib barang" · usulan "Masuk stok" · "Potong bagian cacat" · "Dibuang" · penyebab "Cacat dari pemasok" · "Cacat dari makloon" · "Kesalahan pelanggan" · "Rusak di pengiriman" · "Tidak cacat" · "Belum diketahui" · tombol "Terapkan nasib" · "Belum tuntas — tekan Terapkan nasib lagi untuk meneruskan" | Keputusan per roll sesudah QC Rancamalang (SPK QC retur) dan sesudah uang pelanggan diproses: koreksi panjang, masuk stok dengan grade (penurunan nilai bila B/BS), dipotong, atau dibuang. Tidak mengubah uang pelanggan | RQC-T7/T8/T13 · SPK QC retur, detail retur |
| **temuan QC retur** | Daftar "Temuan QC retur" di kartu pelanggan · catatan temuan wajib untuk penyebab "Kesalahan pelanggan" | Catatan kesalahan pelanggan yang ditemukan QC Rancamalang (mis. roll dipakai/dipotong lebih dari klaim). Hanya catatan di data pelanggan — uang retur tidak berubah | RQC-T8/T12 · kartu pelanggan |
| **draf klaim pemasok** | Tab hub Retur "Klaim Pemasok & Mitra", jenis "Barang cacat" · nomor `KRP-…` · status "Draf · Diperiksa · Diteruskan · Dibatalkan" · pihak "Pemasok · Makloon · Belum diketahui" · tombol "Periksa", "Buat retur beli", "Tandai diteruskan manual", "Batalkan klaim" · antrean Finance "Draf klaim pemasok menunggu diperiksa" | Draf tagihan klaim ke pemasok/mitra makloon yang lahir otomatis saat nasib roll bertanda cacat dari pemasok/makloon diterapkan; memuat nilai per roll + bagian ongkir KN. Finance memeriksa lalu meneruskan lewat retur beli yang ada atau manual (rujukan wajib) | RQC-T9/T13 · Retur › Klaim Pemasok, Perlu Tindakan |

## Nama menu gudang (T-37, 28 Des 2026)

| Nama di layar | Dulu | Isi | Alamat (tetap) |
|---|---|---|---|
| **Stok Barang** | Stok & ATP | Menu kelima daftar stok | `stock-atp` |
| **Stok Tersedia** | Status Stok & ATP | Fisik, dipesan, tersedia, dan akan datang tiap barang | `inventory-board` |
| **Stok per Keadaan** | Stok Multi-Bucket · Stok Multi-Kantong | Stok menurut keadaannya: tersedia, diproses, ditahan, dalam perjalanan | `stock-buckets` |
| **Lot & Asal Barang** | Lot & Silsilah | Lot, dari mana asalnya, dan menjadi apa | `inventory-lots` |
| **Produksi Sendiri** | BOM Produksi In-House | Perintah kerja dan daftar bahan di pabrik sendiri (bawaan tidak tampil, `ui.menu_produksi_sendiri`) | `production` |

"ATP", "bucket", "silsilah", "in-house", dan "WIP" tidak dipakai di nama menu dan judul layar (`scripts/check_nav_map.py`, butir 6).

## Barang pesanan keluar gudang (ALUR-KIRIM, 29 Des 2026)

Satu alur: Picking list → Bawa ke Transit → Sudah tiba → Siap dimuat → Buat pengiriman → Berangkat. Rinciannya `docs/kartu/ALUR-KIRIM.md`.

| Istilah | Teks | Arti |
|---|---|---|
| **Picking list** | Menu dan judul "Picking list" · tombol "Ambil", "Bawa ke Transit" | Daftar barang satu kiriman yang harus diambil satu gudang. Satu gudang satu picking list; stafnya hanya melihat gudangnya |
| **Bawa ke Transit** | Tombol "Bawa ke Transit" · "Batalkan" · "Sudah kembali" | Barang keluar dari gudang penyimpanan menuju gedung Transit. Bukan "Pindah gudang", yang memindahkan stok tanpa pesanan |
| **Dibawa ke Transit** | Tab "Dibawa ke Transit" di Barang Keluar · tombol "Sudah tiba", "Jumlahnya beda" di Pengiriman | Barang pesanan yang sedang di jalan antara gudang asal dan Transit |
| **Siap dimuat** | "Siap dimuat" · "Menunggu {gudang}" · "Minta izin" | Barang pesanan yang sudah di tempat muatnya dan belum punya pengiriman |
| **Pengiriman** | Tombol "Buat pengiriman", "Berangkat", "Diserahkan ke kurir", "Serahkan dengan kode" | Satu truk, satu serahan ke kurir, atau satu pengambilan. Surat jalannya bisa dicetak sebelum berangkat dan berlaku saat Berangkat |
| **Terbitkan surat jalan** | Tombol "Terbitkan surat jalan", lalu "Berangkat" | Hanya di gudang bergerbang yang mengirim langsung (Soreang): surat jalannya berlaku dulu supaya gerbangnya hijau |
| **Barang pesanan dikirim lewat** | Pengaturan gudang "Barang pesanan dikirim lewat" · "Gedung Transit" · "Langsung dari gudang ini" | Ditentukan per gudang di profil gudangnya. Kosong = mengikuti: gudang yang punya gedung Transit di lokasinya lewat sana |
