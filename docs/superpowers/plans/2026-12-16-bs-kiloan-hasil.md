# BS kiloan — hasil pelaksanaan

Rencana: `docs/superpowers/plans/2026-12-16-bs-kiloan.md` · Spec: `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md`
Cabang `worktree-agent-af0926f620575c47e`, basis `938d1bd6` (BSK-T0). Belum di-push, belum ke produksi.

## 1. Ringkasan

BS (barang sortir) kini punya nilai yang benar, wadah, jalur jual, dan jalan keluar:

- **Nilai** (T1, T2, T4, T5): roll BS hasil makloon bernilai 0 dan biaya langkah ditanggung roll bagus; satu pintu turun mutu
  `bs_nilai.turunkan_nilai` (dokumen `bs_penurunan_nilai`, beban 5-9600).
- **Karung** (T3, T4): BS kiloan = `inventory_rolls` `bentuk: "karung"` (kg, `KRG-…`), label QR/RFID, jenis `products.bs_kiloan`.
- **Masuk** (T4, T5): turunkan roll ke BS atau ke karung, kait QC/koreksi grade, BS dari PO (`bs_po`: klaim atau terima).
- **Jual** (T6–T8): Pesanan BS (`quality_class: "bs"`), karung utuh, akun Penjualan BS 4-1100, tanpa insentif; roll BS tidak lagi
  teralokasi ke pesanan reguler.
- **Hapus** (T10): `bs_penghapusan` (`HBS-…`), ajukan lalu setujui (izin `bs.approve`, kontrol dua orang), beban 5-9500.
- **Layar** (T9, T11): Stok & ATP › Barang BS (Stok BS · Penghapusan), Jual BS, aksi BS di penerimaan barang.
- **Dokumen/peta** (T12): glosarium KN_32 §9.43, KN_13, KN_15/16, ENTITY_REGISTRY, PRD, CODEBASE_MAP.

## 2. Commit per tugas

| Tugas | Commit |
|---|---|
| T1 Fondasi nilai BS | `e4088aa8` · perbaikan `678745c5`, `1f58a888` |
| T2 Hasil makloon | `4e6aae37` |
| T3 Karung | `b0410d89` · perbaikan `fecc2049` |
| T4 Turunkan ke BS | `514d5296` · perbaikan `129fef30` |
| T5 BS dari PO | `46a250b8` · perbaikan `af731125` |
| T6 Pesanan BS | `9fef76e5` · perbaikan `dfc2a559` |
| T7 Akun Penjualan BS | `128a76ee` · `19e3ac35` (klasifikasi pihak jurnal) |
| T8 Insentif | `6f381dcb` · perbaikan `0c905198`, `f5def675` |
| T9 Layar Barang BS | `35f95bf8` · perbaikan `fd6a2953` |
| T10 Penghapusan | `ebdf3aed` · lanjutan `22f98868` |
| T11 Jual BS, Penghapusan, aksi PO | `9b55cc58` · perbaikan `359bfade` |
| T12 Dokumen | `0dd6453c` · `d9dc5c7b` (penjaga INV-REF-04) · `3fe4c637` (hitungan KPT5) · commit dokumen + hasil ini |

Tiap tugas ditinjau terpisah; semua bersih sesudah paling banyak 2 putaran perbaikan. Peninjauan lintas topik (retur, greige)
dilakukan pengendali sesudah penggabungan, bukan di sini.

## 3. Angka uji

### tests_mem penuh (sekali, `-n 0`, kode `359bfade`, 41:41 menit)
**29 gagal**, 5817 lulus, 3 dilewati, 3 xfail. Garis dasar main 15 Des: 25 gagal; **ke-25 masih gagal sama** (G3C_FX_I4_U1;
G4E_T6 lewat_tenggat; G6A_T8_*; G6A_T9_*; G6C_T8_U4; KB3_1_U13; PYT3_aturan_hitung U9a/U10/U12; PYT3_setara 2;
tz_dini_hari_wib TZ17) — bukan urusan BS. Empat gagal tambahan, dianalisis:

1. `test_PMT2_token_rekening_bank_dari_rekening_tujuan` — juga gagal di main `938d1bd6` (dijalankan terpisah dari `git archive`). Lama.
2. `test_G4C_T8_U8_rekonsiliasi_per_jenis` — lulus sendiri di main dan di HEAD; gagal di sapuan penuh sekitar 06.30 WIB (23.30 UTC).
   Tes memakai `due_date = now_iso()[:10]` (tanggal UTC) sedangkan umur piutang tanggal WIB → rapuh antara 00.00–07.00 WIB. Lama.
3. `test_KPT5b_pengaturan::test_KPT5_U14_izin` dan 4. `::test_KPT5_daftar_lengkap_dan_contoh_berikutnya` — jumlah jenis nomor
   dokumen 83→84 karena seri `HBS-` (T10). **Disengaja**; hitungan diperbarui di `3fe4c637` (`BSK10_JENIS = 1`); KPT5b+KPT5a+G3D 37 lulus.

Sesudah sapuan: `d9dc5c7b` dan `3fe4c637` diuji terarah (BSK1+BSK10 32 lulus; KPT5b+KPT5a+G3D 37 lulus). Hasil bersih:
**0 kegagalan baru karena BS**. `test_G3A_T6_panel_403` dan `test_G2C2_T5_sapuan_alat` lulus di sapuan penuh.

### Jest (sekali, FE di HEAD)
50 suite, 708 tes, semua **lulus** (`src/config/__tests__`, `barangBs`, `barangBsJualHapus`, `grn`/`Grn`, `CustomerGradeRules`,
`rollLabel`, dan 37 suite lain yang membaca fixture/konfigurasi berubah).

### Gate `scripts/gate.sh --quick --no-parallel` — **MERAH (EXIT 1)**
- Putaran 1 (`359bfade`) vs `docs/blueprint/garis-dasar-gate/2026-12-09_DS_RFID_gate_quick.log`: baru = `guard:ref_unlink` 2
  (`bs_nilai.py` `_teruskan`, `bs_penghapusan.py` `_tahan` menghapus dokumen tanpa `safe_unlink_all`) + ringkasan `audit_i18n_id`.
- Diperbaiki `d9dc5c7b`. Putaran 2 (HEAD): satu-satunya "baru" = ringkasan `audit_i18n_id` 105 temuan di 60 berkas —
  **identik di main `938d1bd6`**, tak ada temuan di berkas BS. Jadi 0 pelanggaran baru karena BS.
- Gate tetap merah karena penjaga lama yang juga merah di garis dasar (auth_coverage, to_list_bound, config_wiring, ux_audit,
  create_modal, entity_label, `ref_unlink` 5 lama, numeric_bounds, dan lain-lain). Lapis runtime/DB dilewati (mode `--quick`).

### Lain
`scripts/verify_contract.py` dan `--all`: **CONTRACT OK**. `petaEndpointIzin.json` dibangkitkan di T3/T9/T10; T12 tidak mengubahnya.

## 4. Keputusan pelaksana

Format: apa — alasan — biaya bila salah.

**Pra-pelaksanaan**
- P1: fungsi baru yang disebut rencana di berkas besar (`gl_service.post_bs_*`, `_sum_lines_any`, entri `posting_registry` + `_retry_*`)
  boleh sebagai blok `# BSK` ringkas — spec §16 menyebut dua `post_*` baru — beberapa puluh baris dipindah nanti.
- P3: pesanan BS berisi roll bukan-BS → 409 memakai teks `grade_block_reason`, atau "Pesanan BS hanya berisi barang BS" — satu string.
- P4: jest = pola berkas yang disentuh topik ini (bukan seluruh `__tests__`) — regresi FE tak terkait ketahuan di tinjauan gabungan.
  Catatan: pada akhirnya 50 suite berjalan.
- P5: uji lingkungan A dan gate hanya bila bisa tanpa server hidup — selisih lingkungan A ketahuan saat tinjauan gabungan.

**T1**
- Izin pengaturan BS = `accounting.manage` (pola PK-37), karena `accounting.configure` pada rencana tidak ada — pemilik mau izin baru: ubah satu baris per kunci.
- Alasan riwayat biaya `bs_turun_mutu` "Turun mutu ke BS" ditambah — hanya label.
- Dua kode galat di luar §14: `ROLL_TIDAK_DITEMUKAN` (404), `PERIODE_ATAU_AKUN` (409) — belum ada pola galat berkode untuk preflight — ganti nama kode.

**T3**
- Nomor karung dari deret sendiri `ROLL_KARUNG` lewat `bs_karung.nomor_karung()` (bukan `next_roll_no(prefix="KRG")`) — `uq_entity_doctype` hanya mengizinkan satu deret ROLL — penghitung terpisah, format tampil sama.
- Modul `barang_bs` awalnya navigasi `["gudang"]`, dilengkapi di T9 — penjaga katalog menolak hub tanpa tab.
- Format id `krg_{kunci}_{i}` dipertahankan; karung lengkap tidak di-`$set` ulang; beda PT/produk/berat/jumlah → 409 `KUNCI_BENTROK` (kode baru) — satu kode galat tambahan.

**T4**
- Hook grade melewati roll yang menunggu QC PO (`qc_task_id`/karantina), QC menurunkan nilai saat terima — mencegah kredit ganda (nilai turun + retur beli) — sebagian koreksi grade tak diturunkan (tertangkap di "Masih bernilai").
- `turunkan_nilai` mendapat `cek_akses=False` untuk kait — semantik `ketat=False` tak berubah.
- `terima_karung` menerima karung yang sudah ada sebagai awalan `krg_{kunci}_0..k-1` (sembuhkan setengah jadi, buat sisanya) — jalur karung bisa dilanjutkan sesudah henti di tengah; non-awalan → `KUNCI_BENTROK`.

**T5**
- Gerbang BS dari PO di jalur SPK QC: sebelum tulisan apa pun, alasan hanya dari catatan pengguna, fungsi bersama `bs_po.gerbang_spk` — tanpa tulisan sebagian, tanpa duplikasi.

**T6**
- Jumlah baris kiloan ≠ Σ berat karung (±0,005 kg) → 422 `JUMLAH_KARUNG_BEDA` (kode baru); Ganti Roll kiloan hanya dengan Σ berat sama — layar mengirim Σ sendiri.
- `line_is_bs` ditambah `item.required_grade == "BS"` (menimpa rumus rencana) — sasaran-anti "alur berjalan terkunci" mengikat — baris pengganti retur atas BS lama bisa mengambil roll BS di pesanan reguler (pendapatan 4-1000, sama seperti §19).

**T7**
- `party_resolver.KLASIFIKASI["bs_penurunan_mutu"] = "tanpa"` (celah T1; INV-PIHAK-01), `bs_penghapusan` ditambahkan di T10 — satu entri kamus; `verify_party_journal` PASS 163/0.

**T8**
- Sisa piutang dan lewat tempo Capaian/pencairan juga tanpa pesanan BS — spec §8 "dikecualikan utuh" — satu tambalan ke fakta insentif.

**T10**
- Tindak lanjut Minor 1–4 dikerjakan langsung: `failed_query` `disetujui`; kirim ulang tak menghapus permintaan bernomor; CAS tahan memeriksa pemesanan; barang menunggu hapus dikeluarkan dari "Masih bernilai" dan turun nilai manual.

**T11**
- Kolom/CSV "Total nilai" hanya `costing.view` — spec: nilai buku hanya untuk `costing.view` — kolom terlihat kosong bagi lainnya.
- Opsi yard hanya dengan `order.exact_cut`; kelompok sebagian mengirim `exact_cut`, selain itu roll utuh — roll BS sebagian ditolak 422 tanpa izin itu.

**T12**
- `safe_unlink_all` sebelum dua penghapusan rollback (`d9dc5c7b`) — penjaga INV-REF-04 — nol (tak ada biaya).

## 5. Perubahan perilaku yang disengaja

- Roll BS tidak lagi teralokasi atau terpilih ke pesanan reguler (R8), walau pelanggan `accept_bs`; BS dijual lewat Pesanan BS.
  Pengecualian: baris pengganti retur ber-`required_grade "BS"` tetap boleh.
- Roll BS hasil makloon lahir bernilai 0 (bila `inventory.bs_makloon_nilai_nol`), dan biaya langkah ditanggung roll non-BS.
- Klaim/selisih penerimaan makloon kini dinilai dengan biaya satuan non-BS × selisih (konsekuensi spec §7.1) — lapor ke pemilik.
- Pesanan BS keluar dari komisi, omzet, uang masuk, sisa piutang, dan lewat tempo sales (bawaan; sakelar `insentif.hitung_penjualan_bs`).
- Pendapatan pesanan BS ke 4-1100 (pembaca pendapatan membaca kedua akun); pesanan lama tetap 4-1000, tanpa jurnal berubah mundur.
- Jumlah jenis nomor dokumen 83→84 (seri `HBS-`); produk bawaan "BS Kiloan Campur" muncul di master produk (snapshot PRT3 5→6).
- BS dari PO selalu menahan penerimaan hingga diputuskan; dengan QC kedatangan bawaan, keputusan "terima" menunda turun mutu ke QC.

## 6. Temuan kecil yang ditunda

**T1** — M2 kejadian identik serentak: yang kedua bisa `DuplicateKeyError` → 500, dokumen macet (jurnal tetap satu) · M3 roll `unit_cost` 0/None
dengan `base_unit_cost` > 0: riwayat biaya hilang/tanda salah · M4 kiloan dengan `pct=None` memakai pengaturan (T4 mengirim `pct=0`) · M5 cabang
CAS kalah dan `_hitung_ulang not_required` tanpa uji · M6 mode kait melewati roll yang tak boleh diakses aktor · M7 batch ketat tulis sebagian saat CAS kalah
(kirim ulang menuntaskan) · M8 `PendingDeprecationWarning` multipart (pihak ketiga) · dokumen `pending` sesudah proses mati tak tampil di Posting Gagal ·
roll yang diturunkan lagi ke BS menyimpan penanda lama.

**T2** — nilai roll meleset beberapa sen (pembulatan 4 desimal, lama) · biaya per unit di order vs langkah beda untuk penerimaan BS-nol (tampilan) ·
tak ada uji kiriman + penerimaan akhir keduanya BS-nol / lanjut sesudah ganti pengaturan · pengaturan dibaca saat `now` (bukan `hari_ini`) ·
agregasi 6 baris di `makloon_order_service` bisa jadi helper `bs_nilai`.

**T3** — `POST /bs/jenis` tanpa `kunci` (nama kembar serentak lolos) · Tulisan POST serentak bergantung middleware idempotensi · `step_seq`/`roll_asal` tak divalidasi ·
tanda `bernilai`/saringan terlihat tanpa `costing.view` · uji kurang (isolasi PT `/bs/stok`, gudang PT lain, peran tanpa configure) ·
produk "BS Kiloan Campur" tampil di pemilih produk biasa (server menolak `BS_HANYA_PESANAN_BS`) · `GET /bs/karung` memakai `allowed_entity_ids`, `/stok` memakai `resolve_list_scope`.

**T4** — jalur karung menurunkan nilai sebelum konsumsi (CAS kalah → roll bukan-BS bernilai 0 dengan jurnal; jendela sempit) · `hasil` default "roll" di router
(harusnya wajib; salah = regrade tak terbalik) · `_menunggu_qc` juga melewati karantina tanpa `qc_task_id` (mis. retur penjualan) · kirim ulang kunci sama dengan
awalan lebih panjang menambah karung · roll yang jadi karung masih punya tag RFID aktif (gerbang OUT: konsumsi + tag hidup = merah) · pergerakan
`bs_jadi_kiloan` tanpa label linimasa.

**T5** — `bs_po.oleh`/aktor turun mutu = penutup GRN, bukan penyetuju · jalur ulang: klaim GRN bisa menimpa "terima" QC · `_klaim` menandai walau transisi karantina gagal ·
U2 lewat fungsi privat bukan API · `_alasan` duplikat `bs_regrade._wajib` · rincian `bs_po` memuat semua nomor roll tanpa batas · roll diklaim lalu QC lama
diterima sebagai A masih bertanda klaim (regrade ditolak `BARANG_BERUBAH`) · alasan kosong lewat HTTP = 422 skema, bukan 400.

**T6** — karung PT lain/bukan karung di baris kiloan → `BARANG_BERUBAH` menyesatkan; `product_id` tak cocok & id roll tak dikenal gagal sesudah nomor terambil ·
`saring_alokasi` memanggil `find_one` pesanan percuma per pembuatan reguler · kolam per grade: penjaga makloon mengurangi reservasi tak terkunci per kolam (konservatif) ·
cek stok POS (`classify_lines`, pratinjau alokasi) masih menghitung roll BS tersedia untuk pesanan reguler (tampilan) · `GRADE_DITOLAK` terstruktur di checkout vs string di Ganti Roll ·
`periksa_ganti_roll` mengabaikan `keep_pend` (bisa menolak tukar sah) · auto-isi backorder baris pengganti non-BS tak dibatasi grade (lama).

**T7** — `order_revenue_recognized` satu `find_one` tambahan bila pesanan tak dioper · `AKUN_TERPISAH` tanpa pasangan (`pendapatan`, `pendapatan_bs`) sehingga PT bisa memetakan
BS ke 4-1000 · `incentive_facts.REVENUE_KEY` konstanta mati · `_sum_lines_any` menggandakan `_sum_lines` (diwajibkan rencana) · U1 hanya halaman 1 DB bersama; U8 mengembalikan pemicu faktur lewat nilai entitas.

**T8** — `hitung_penjualan_bs` dengan entitas kosong membaca nilai global.

**T9** — `turunNilai` klik ganda bisa membuka dua konfirmasi (server idempoten) · uji menggantikan `KNSelect` dan tak menguji kirim ulang kunci sama sesudah 5xx ·
modal Turunkan memakai `/rfid/lookup` (perlu `wms.view`; Finance dengan `bs.create` mungkin tak punya) · Cetak label dikunci `wms.scan` · ringkasan "paling banyak Rp X" tanpa persen PT.

**T10** — henti di tengah penolakan meninggalkan barang `hold` + `bs_hapus_id` (pemulihan hanya putuskan ulang, tak tampil) · U9 konkurensi kemungkinan berjalan berurutan di mongomock ·
`_hapus_satu` menganggap roll `consumed` ber-id ini terhapus oleh permintaan ini · pergerakan tanpa lot · baris 137 panjang · `_tolak` menjaga `bs_hapus_id` hanya untuk sumber manual.

**T11** — guard klik ganda dipasang sesudah `await askConfirm` (Jual BS, Setujui) · `fokusHapus`/`awalHapus` tak dibersihkan (pop-up rincian muncul lagi sesudah ganti chip) ·
`shipping_address_id` "" terkirim bila toko tanpa alamat · maksimum yard memakai qty baris (server memeriksa sisa bebas).

## 7. Langkah pemilik / Finance

Spec §15 (sesudah deploy):
1. Isi harga per kg BS kiloan di Daftar Harga PT.
2. Tandai pelanggan/pengepul pembeli BS "menerima BS".
3. Cek Pemetaan Akun 4-1100 dan 5-9600 per PT.
4. Tinjau "Masih bernilai" lalu turunkan nilai bila setuju.
5. SOP: lepas label RFID sebelum barang BS dibuang (karung hasil turunan juga masih punya tag aktif — lihat §6 T4).

Catatan pelaksana untuk pemilik:
- **STOP & ASK sebelum deploy:** cek data per PT — bila ada akun 4-1100 dengan arti lain, `seed_default_coa` (periksa akun global) bertabrakan.
- **T6 dan T7 harus dideploy bersama** (pesanan BS terkirim sebagian di T6 saja akan terhitung ganda pada pengiriman penutup). Satu cabang, aman.
- **Celah API `required_grade "BS"`:** `POST /sales-orders` menerima `required_grade` dari klien (`schemas.py:530`; layar tak pernah mengirim). Pesanan hasil
  rakitan API bisa mengambil roll BS ke pesanan reguler. Perlu dibatasi ke jalur pengganti retur.
- **QC kedatangan dua kali minta `bs.approve`:** dengan QC kedatangan bawaan, keputusan "terima" di penerimaan barang tak mengubah uang; penurunan nilai terjadi saat QC.
- **Tidak ada pengecualian untuk BS yang sengaja dibeli lewat PO:** setiap penerimaan BS menahan; diterima = nilai turun ke persen pengaturan.
- **Nilai klaim** selisih memakai biaya satuan non-BS (spec §7.1).
- Pemilik: pasangan akun `AKUN_TERPISAH` (4-1000 vs 4-1100) belum dipaksa.
- Kontrol dua orang `hapus_bs` bawaan satu orang: pemohon boleh menyetujui sendiri sampai pengaturan dinaikkan.

## 8. Sakelar kembali ke cara lama

- Makloon: `inventory.bs_makloon_nilai_nol` = mati (roll BS memikul nilai seperti dulu).
- Insentif: `insentif.hitung_penjualan_bs` = nyala (pesanan BS dihitung komisi/omzet lagi).
- `inventory.bs_nilai_sisa_pct` mengatur nilai roll sesudah turun (bawaan 0).
- Pesanan BS tidak punya sakelar: tanpa `quality_class` perilaku lama tetap; field baru absen = perilaku lama. Tanpa migrasi data.

## 9. Keterbatasan dan yang ditunda (spec §19)

- Retur penjualan dan nota koreksi atas pesanan BS tetap mendebit 4-1000, sehingga pembagian 4-1000/4-1100 meleset sedikit; insentif tetap benar.
- Tanya KN / analitik pendapatan membaca 4-1000 saja (`analytics_catalog.REVENUE_ACCOUNT`); Penjualan BS tidak ikut (dicatat di KN_32 §9.43).
- Lencana "Pesanan BS" di daftar pesanan, aplikasi sales HP, dan impor hasil timbang ditunda.
- Retur LN-091 memakai 5-9500 untuk turun grade retur; penyatuan ke `persediaan.penurunan_mutu` diserahkan ke topik retur.
- Landed cost yang datang sesudah BS PO diturunkan tetap dibagi per panjang (IV-01, aturan lama).
- Tambahan dari pelaksanaan: roll BS dari PO yang dibeli sengaja tak punya pengecualian; POS masih menghitung roll BS sebagai tersedia di pratinjau stok; temuan kecil §6.

## 10. Sambungan untuk topik retur

- `bs_nilai.turunkan_nilai(..., sumber="retur")` tersedia (enum `sumber` memuat `retur`); `set_roll_grade` sumber `quarantine_release` sengaja tak memicu turun mutu.
- Ganti akun pendapatan retur/nota koreksi atas pesanan BS ke `bs_penjualan.akun_pendapatan(order)` agar balik ke 4-1100.
- Retur LN-091 (5-9500) → `persediaan.penurunan_mutu` bila ingin disatukan.
- Baris pengganti retur ber-`required_grade "BS"` tetap boleh memegang roll BS (ruling T6); `return_*` tidak disentuh.

## 11. Yang tidak dijalankan

- `scripts/verify_data_integrity.py` (`--only INV-KM,INV-APPR,INV-BAL`): butuh Mongo hidup (localhost:27017 ditolak di kontainer uji); kunci `INV-APPR` juga tak dikenal
  versi skrip ini. Jalankan di lingkungan dengan DB sebelum deploy.
- Lingkungan A `backend/tests/test_p03_p04_e2e.py` dan `test_l01_grade_visibility.py`: butuh server hidup. Perubahan yang mungkin tampak: roll BS tak lagi masuk baris reguler (R8).
- Lapis runtime/DB gate (mode `--quick`).
