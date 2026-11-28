# Hasil — Kas & Bank bagian 4: batas uang muka karyawan & tenggat LPJ (C7), akun uang muka pemasok terpisah (C8)

Tanggal: 28 Nov 2026 · Cabang: `claude/nifty-carson-jjx3c8` · Garis dasar: `730718e` (Kas & Bank 3 + rancangan/rencana
bagian 4) · Pohon kode akhir: `9f91196` (server `398656c`; layar `0dfb15c`; uji MongoDB `044a95c`).

- **Rancangan:** `docs/superpowers/specs/2026-11-28-kas-bank-4-uang-muka-design.md` (keputusan pemilik C7 & C8 "Ya", 25 Nov;
  builder check §7.9, enam jawaban).
- **Rencana:** `docs/superpowers/plans/2026-11-28-kas-bank-4-uang-muka.md`, 5 tugas (T2 ∥ T3 dan T4a ∥ T4b sejajar).
- **Tangkapan layar (data acuan):** `2026-11-28-kas-bank-4-hasil/tangkapan/` — 24 potret PT KSC
  (finance@ pembuat/penyiap, manager@ penyetuju): Pemegang uang + cari karyawan; PD kedua untuk pemegang sama → Ajukan mati
  berkalimat server, karyawan lain lolos; Batalkan PD (draf, disetujui-belum-cair) dan PD cair tanpa Batalkan; lencana tenggat
  LPJ di Kas Kecil, kartu Meja "LPJ uang muka lewat tenggat", pemberitahuan lewat tenggat; Uang muka terbuka sebelum/sesudah
  pindah; Pindah saldo uang muka pemasok: pratinjau tertahan kontrabon, siap, Siapkan, Setujui mati untuk penyiap, antrean
  Pusat Persetujuan, Setujui (hitung ulang) → jurnal Dr 1-1410 / Cr 1-1400 Rp 500.000, uang muka berikutnya ke 1-1410; butir
  tutup buku "Uang muka cocok". Skrip `tangkap_kb4.js` (id dicari dari nama), log `tangkap_kb4_log.txt`. Satu PD digeser
  tenggatnya ke masa lalu langsung di data acuan untuk memotret "lewat tenggat" (dicatat di log).

**Status: selesai, belum digabung ke `main`.** Pembaruan VPS tidak mengubah PD, uang muka, atau saldo.

## 1. Yang berubah untuk pengguna

| Keadaan dulu | Sekarang |
|---|---|
| Satu orang bisa memegang beberapa uang muka (PD) sekaligus; PD yang cair bisa menggantung tanpa batas waktu. | **Pemegang uang** di form PD (bawaan "Saya sendiri"; Finance/Admin bisa memilih karyawan HR PT itu, dengan pencarian). Selama pemegang masih punya PD terbuka (diajukan s.d. cair & belum tuntas, atau sisa belum dikembalikan) sebanyak batas PT (bawaan **1**, Pusat Pengaturan), PD baru **tidak bisa diajukan** — tombol Ajukan mati dengan kalimat ("Anda masih memegang uang muka PD-… (Rp …, LPJ jatuh tempo …). Selesaikan LPJ-nya dulu…"); PD di PT lain disebut tanpa rincian. Karyawan yang tertaut login dihitung satu orang dengan login itu. **Batalkan PD** (alasan) untuk PD yang belum cair. Saat **cair**, PD mencatat **tenggat LPJ** (bawaan **7 hari**); PD lama dihitung dari tanggal pembaruan + 7 hari (tidak ada yang langsung terlambat). Lencana "LPJ jatuh tempo …" / "Lewat N hari" di Kas Kecil, kartu Meja Keuangan **"LPJ uang muka lewat tenggat"**, pemberitahuan H-1 dan saat lewat ke pembuat PD (dan login karyawan pemegang). |
| Akun 1-1400 berisi uang muka karyawan, uang muka ke pemasok, dan biaya dibayar dimuka — saldonya tidak bisa dicocokkan ke satu daftar. | Akun baru **1-1410 Uang Muka Pemasok** (akun kontrol: jurnal manual ditolak). Tiap PT **memindah** saldo uang muka pemasoknya lewat layar **Pindah saldo uang muka pemasok**: pratinjau per pemasok (dari dokumen PT itu), penahan berkalimat (kontrabon berpotongan uang muka belum dibayar, jurnal tertunda, dll.), Finance **Siapkan** → **orang kedua** Setujui (Admin pun) → jurnal **Dr 1-1410 / Cr 1-1400**. Sesudahnya semua uang muka pemasok PT itu (lebih bayar tagihan, selisih bayar, kasus, potongan kontrabon, refund) memakai 1-1410; pembalikan dokumen lama ikut dialihkan. Sebelum PT pindah, semuanya **persis seperti sekarang**. Kas Kecil › **Uang muka terbuka**: daftar uang muka karyawan & pemasok dibanding saldo akunnya; butir tutup buku **"Uang muka cocok"** (peringatan: akun berselisih + PD lewat tenggat). |

**Pengaman:** dua pengajuan bersamaan untuk pemegang sama → satu lolos (kunci per pemegang); Batalkan × Setujui bersamaan →
tidak pernah keduanya; dua Setujui pindah saldo bersamaan → satu jurnal; data berubah antara Siapkan dan Setujui → ditolak;
PD yang uangnya sudah keluar tetapi jurnalnya gagal bisa dicairkan ulang (tanpa cek batas) dan tetap dihitung "dipegang".

## 2. Tugas → commit

| Tugas | Commit |
|---|---|
| T1 Fondasi: akun 1-1410 (akun kontrol), kunci `hutang.uang_muka_pemasok`, pembantu akun, pengaturan & kontrol, penjaga | `be8cb52`, `1558d55` |
| T2 C7: pemegang, batas PD terbuka, Batalkan PD, tenggat LPJ, pengingat, Meja | `a33c38c`, `ffa7002` (gabung `3f33e38`) |
| T3 C8: buku pembantu, pindah saldo per PT, pembalikan pra-pindah, uang muka terbuka, butir tutup buku | `272e3c7`, `4425c78` (gabung `f353cec`, `4af8657`) |
| T4a Layar PD | `3e8daff` (gabung `202acd0`) |
| T4b Layar uang muka & pindah saldo, antrean persetujuan | `7708340` (gabung `73e9775`) |
| Gelombang perbaikan akhir (server A, layar B, peringatan pratinjau) | `398656c`, `b6c21b3`, `f538934` |
| T5 Uji MongoDB sungguhan | `044a95c` |
| T5 Temuan tangkapan: lencana tenggat di Uang muka terbuka | `0dfb15c` |

Alur: T1–T3 (jalur uang) ditinjau per tugas + satu putaran perbaikan masing-masing; T4 (layar) tanpa tinjauan tugas
(perintah pemilik); tinjauan seluruh cabang → satu gelombang perbaikan (dua agen sejajar) → tinjauan ulang: semua
tertangani, tanpa temuan berat baru.

Temuan nyata yang tertangkap sebelum gabung:
- pembalikan uang muka pemasok yang dibuat **sebelum** PT pindah, bila dijalankan sesudah pindah, akan membuat 1-1400
  negatif dan 1-1410 lebih — T1 (tinjauan) → ditutup di T3;
- penanda per PT disalin baris demi baris dari Kas & Bank 1 — T1, disatukan;
- Batalkan PD bisa ditimpa Setujui/Tolak bersamaan (PD batal "hidup lagi" lalu cair); kalimat batas membocorkan PD PT lain;
  satu orang bisa memegang dua PD lewat akun login dan data karyawannya — T2, ditutup;
- dokumen kasus yang sedang dibalik/dibatalkan tidak menahan pindah saldo → selisih permanen — T3, ditutup;
- PD yang uangnya sudah keluar tetapi jurnalnya gagal bisa **buntu** (tidak bisa dicairkan ulang maupun dibatalkan bila
  karyawannya keluar) dan tidak dihitung "dipegang" (pemegang bisa dapat PD kedua); pemilih pemegang hanya 50 karyawan —
  tinjauan akhir, ditutup;
- seed pelatihan keuangan melanggar batas PD baru — tinjauan akhir, ditutup;
- Uang muka terbuka menulis tenggat PD lewat sebagai tanggal polos (tanpa lencana "Lewat N hari") — tangkapan, ditutup.

## 3. Uji (apa adanya)

- **Backend `tests_mem` penuh** pada kode server akhir (`398656c`): 3468 lulus, 2 dilewati, 3 xfail, **0 gagal**. Pohon
  gabungan sebelum gelombang akhir (`202acd0`): 3454 lulus, 0 gagal.
- **Jest penuh** (`202acd0` + perbaikan layar): 2302/2303 uji, 275/277 suite — `odItemCancel`, `phase4R2` (kendala
  lingkungan, sama dengan garis dasar). Sesudah `f538934`: jest terkait (kb4Pd, kb4UangMuka, tutup buku) lulus; sesudah `9f91196`: `kb3DanaTetap` 25/25.
- **Uji baru:** `test_KB4_1_fondasi` (20), `test_KB4_2_pd` (26+), `test_KB4_3_pindah_uang_muka_pemasok` (31+),
  `test_KB4_4_layar_server`, `test_KB4_4a_layar_server`, `test_latih_kas_pd_pemegang` + jest `kb4Pd.test.js`,
  `kb4UangMuka.test.js`.
- **MongoDB sungguhan** (`backend/tests/test_bp_KB4_bersamaan.py`, salinan data acuan + backend :8034, dibuang): (1) dua
  ajukan bersamaan pemegang sama ×3 → selalu satu 200 + satu 409, satu PD terbuka; (2) Batalkan × Setujui bersamaan ×5 (dua
  kali jalan) → tidak pernah keduanya (Batalkan menang 5/5 — cabang Setujui-menang tidak terjadi); (3) dua Setujui pindah
  saldo bersamaan ×2 PT → satu 200 + satu 409, penanda menyala — **total 0** (tanpa uang muka pemasok di data acuan), jadi
  "tepat satu jurnal reklas bernilai" hanya terbukti di uji mongomock.

### 3a. Gate

| Mode | FAIL (garis dasar) | Lebih merah | Pelanggaran baru (per pelanggaran) |
|---|---|---|---|
| `--quick` (pohon akhir) | 9 (11) | tidak | **0** — `guard:entity_label` 2→1, `guard:page_tabs` 1→0 |
| `--ci` (`744b3a4`) | 36 (43) | tidak | **2 → 0**: sapuan peran `sales` & `sales_admin` — Kas Kecil memanggil `/uang-muka/terbuka` (403) |

Dua pelanggaran baru `--ci` itu sekelas temuan KB-3: chip **Uang muka terbuka** sudah dipagari `can(perms,'cash','view')`
(preset bagian itu jatuh ke Pengajuan dana), tetapi sapuan membaca impor layar, bukan pagar. Ditutup di `9f91196`: uji jest
`kb3DanaTetap` mengunci pagar (bukti merah: pagar dicabut sementara → 1 gagal) dan alamatnya didaftarkan di
`TERGATED_DI_KODE`. Sapuan diulang sendiri sesudah pemulihan data acuan (`sapuan_peran_ulang_log.txt`, dibanding per
pelanggaran dengan garis dasar `--ci`): **tidak ada pelanggaran baru** — sales 3 (garis dasar 5), Admin Sales 4 (6). Gate
`--ci` penuh tidak diulang (uji hemat): perubahan `9f91196` hanya uji jest + daftar sapuan.

## 4. Keputusan pelaksanaan (periksa)

Keputusan builder rancangan §7 (1–8) dan §7.9 (enam jawaban builder check), ditambah ketetapan selama eksekusi:

1. **Pemegang** = pengguna pembuat PD, atau karyawan HR PT itu yang dipilih; karyawan yang tertaut login dihitung sebagai
   login itu; batas dihitung **lintas PT**; batas & tenggat = pengaturan PT dokumen.
2. **PD terbuka** = diajukan s.d. cair & belum tuntas + `settled` yang sisanya belum kembali + PD yang uangnya sudah keluar
   tetapi jurnal cairnya gagal; draf & dibatalkan tidak dihitung. Diperiksa saat ajukan dan saat cair (saat cair hanya PD
   yang uangnya dipegang); keadaan lama di VPS tidak dibatalkan.
3. **Batalkan PD** untuk draf/dalam persetujuan/disetujui/ditolak yang belum cair, oleh pembuat atau pemegang izin tolak PD;
   PD yang uangnya sudah keluar tidak bisa dibatalkan ("Cairkan ulang … lalu selesaikan lewat LPJ").
4. **Tenggat** dipotret saat cair; PD lama dari tanggal fitur aktif + 7; terpenuhi saat LPJ diajukan; hari jatuh tempo
   masih "aman", lewat mulai besoknya. Lewat tenggat = lencana + kartu Meja + pemberitahuan; tidak memblokir selain batas.
5. **Akun `1-1410` akun kontrol**; pemetaan dua kunci uang muka (karyawan/pemasok) tidak boleh saling silang.
6. **Pindah saldo**: angka dari dokumen PT (kas lebih bayar − potongan kontrabon terjurnal + kasus − refund);
   `suppliers.advance_balance` hanya keterangan; penahan: kontrabon berpotongan uang muka belum dibayar, jurnal
   gagal/tertunda/sedang dibalik, baris negatif, akun 1-1410 PT sudah bersaldo. Jurnal **susulan** sesudah penanda menyala
   menangkap uang muka yang terbukukan di sela hitung ulang dan penanda.
7. **Pembalikan dokumen pemasok pra-pindah** sesudah PT pindah diarahkan ke akun baru (satu aturan di jalur pembalik).
8. **Penanda per PT** satu pembantu bersama untuk Kas & Bank 1 dan 4 (bentuk data KB-1 tidak berubah).
9. **Seed pelatihan keuangan**: tiap peserta memakai akun sales latihan sendiri (`sales.latihNN@`, dibuat lewat API, bertanda
   latihan, dinonaktifkan `--nonaktifkan`) sebagai pemegang PD-nya.
10. Diparkir (tidak memblokir): pratinjau/Jejak dokumen pindah saldo (sama dengan Kas & Bank 1); dua fungsi `pd_terbuka`
    bernama sama berbeda arti; lencana "Cocok" memakai span mentah; pemilih pemegang mengingat kata cari terakhir; Uang muka
    terbuka belum menampilkan lencana tenggat; PD gagal cair yang jurnal kasnya diulang dari Posting Gagal membuat 1-1400 >
    daftar sampai dicairkan ulang (selisih sementara, terjelaskan). (Lencana tenggat di Uang muka terbuka kemudian diperbaiki
    sesudah tangkapan, `0dfb15c`.)

## 5. Untuk pemilik

1. **Kode akun `1-1410 Uang Muka Pemasok`** — setuju atau penomoran akuntan sendiri?
2. **Pindah saldo uang muka pemasok di PT nyata** dilakukan Finance di layar (orang kedua menyetujui) — kapan, sesudah Bapak
   setuju. Kueri `cek_kas4_vps.js` butir 5–6 menunjukkan uang muka pemasok dan penahan per PT.
3. **Refund uang muka pemasok lewat kasus** masih boleh dibukukan di PT mana pun — dibatasi ke PT asal uang muka?
4. **Sesudah pembaruan**: orang yang sedang memegang PD terbuka tidak bisa mengajukan PD baru sampai LPJ-nya selesai; PD
   lama yang sudah disetujui tetapi belum cair ikut menunggu (bisa dibatalkan). Kueri butir 3 menyebut siapa saja.
5. **Seed pelatihan** (bila dijalankan di VPS untuk sesi pelatihan) kini membuat akun login sales latihan per peserta
   (dinonaktifkan sesudahnya) — setuju?
6. Daftar "Admin tetap dua orang" yang sudah pernah disimpan di VPS tidak otomatis memuat aksi baru "Pindah saldo uang muka
   pemasok" (kueri butir 7).

## 6. Catatan kecil yang ditunda (tidak memblokir)

- Tangkapan: pembatalan PD tidak masuk "Riwayat Persetujuan" di rincian PD (hanya baris "Dibatalkan: alasan · oleh …" tanpa
  waktu; jejak audit server ada); pengingat H-1 tidak terpotret (tidak ada PD jatuh tempo besok di data acuan — teruji di
  mongomock); di luar paket: pembuat PD melihat tombol Setujui/Tolak pada PD-nya sendiri berstatus "Menunggu Atasan"
  (server menjaga lewat kontrol dua orang `uang_muka` sesuai pengaturan PT).
- Butir 4.10 di atas; uji balapan "Setujui menang" atas Batalkan tidak pernah terjadi di MongoDB sungguhan.
- Pindah saldo memakai batas waktu `created_at` jurnal dibanding penanda; dua kalimat penahan bisa muncul untuk satu kasus
  dalam keadaan langka (dirapikan sebagian); `cash_advance_service.py` membesar (±1.780 baris, kandidat modul sendiri).

## 7. Catatan pembaruan VPS

- **Tidak ada PD, uang muka, atau saldo yang diubah saat pembaruan.** Satu tulisan saat menyala: penanda waktu aktif tenggat
  LPJ (`system_settings.__migrations__.kb4_lpj_tenggat_aktif_sejak`, sekali tulis) — PD lama bertenggat tanggal itu + 7 hari.
- Akun templat `1-1410` ditambahkan pengisi bagan akun yang ada (hanya menambah). **Bila PT sudah punya akun sendiri berkode
  1-1410** (kueri butir 1), pindah saldo PT itu tertahan sampai diperiksa.
- Koleksi/indeks baru: `supplier_advance_cutovers`, `cash_advance_locks`; tugas penjadwal `lpj_tenggat_reminder` (harian
  07.50, bisa dimatikan di Penjadwal).
- Pengaturan baru dengan bawaan registri: `kas.pd_terbuka_maks` 1, `kas.lpj_tenggat_hari` 7,
  `kontrol.pindah_uang_muka_pemasok.min_orang` "2" (masuk bawaan `kontrol.admin_tetap_dua_orang`).
- Kueri cek data baca-saja: `2026-11-28-kas-bank-4-hasil/cek_kas4_vps.js` — (1) akun/jurnal 1-1410 yang sudah ada, (2)
  pemetaan akun uang muka, (3) pembuat PD dengan > 1 PD terbuka, (4) PD cair per PT, (5) uang muka pemasok per PT & saldo per
  pemasok, (6) kontrabon belum dibayar berpotongan uang muka, (7) pengaturan tersimpan.
