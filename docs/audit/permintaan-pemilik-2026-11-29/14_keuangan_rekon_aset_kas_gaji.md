# 14 — Keuangan: rekonsiliasi bank, aset tetap, kas kecil & bukti kas, penggajian (N6, N7, N8 + N13 + N14, N15)

Riset saja. Kode tidak diubah. Analisis di `HEAD` `e116d76` (cabang kerja). Setiap klaim kode memakai `path:baris`; cek
ulang di `HEAD` sebelum memperbaiki (aturan `AGENTS.md`).

Bacaan pengikat: `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` (disingkat `DAFTAR…`: jawaban A–K dan M, tiga
"Prinsip pemilik" `:72-125`, bagian N `:429-450` — N6 `:440`, N7 `:441`, N8 `:442`, N13 `:447`, N14 `:448`, N15 `:449`);
`docs/finance/AUDIT_KEUANGAN_2026-11-13.md` §3.10 (FY-01…FY-20) dan §8; hasil Kas & Bank 1–4 dan F1
(`docs/superpowers/plans/2026-11-2*-kas-bank-*-hasil.md`, `2026-11-27-kwitansi-otomatis-mutasi-hasil.md`); `00_RINGKASAN_GAP.md`, `09`.

Nomor temuan: `14-RB-xx` (rekonsiliasi bank), `14-AT-xx` (aset tetap), `14-KK-xx` (kas kecil & reimbursement),
`14-BK-xx` (bukti kas BKK/BKM), `14-PY-xx` (penggajian). Ukuran: S ≤ 3 hari, M ≤ 2 minggu, L > 2 minggu.

## 0. Ringkasan

| Butir | Keadaan hari ini (singkat) | Gap terbesar | Ukuran |
|---|---|---|---|
| N6 | Mutasi keluar sudah punya 3 aksi di tempat: **Catat biaya bank**, **Bayar pemasok**, **Cocokkan**. Mutasi masuk punya Catat kwitansi (F1), Titipkan, dan Catat bunga. | Tidak ada "catat beban lain" dengan pilihan akun. Transfer antar-rekening sendiri, setor pajak, gaji, dan prive tidak bisa dicatat dari baris mutasi. Setor PPN sama sekali tidak punya dokumen. | M (tahap 1) + S (tahap 2 sesudah VB-2) |
| N7 | Hanya **garis lurus**. Penyusutan dihitung **sebulan penuh sejak bulan perolehan**. Jurnal per aset per periode lewat pintu tahan-gagal dan bertanggal akhir periode. Pelepasan (laba/rugi) dan pindah antar-PT sudah ada. | Penyusutan **tidak otomatis**: penjadwal hanya mengingatkan. Belum ada saldo menurun, jumlah angka tahun, unit produksi, kelompok harta fiskal, revaluasi, penurunan nilai, lokasi aset, pelepasan dengan dokumen kas/piutang, maupun aset dari tagihan pemasok. | M (AT-1) + M (AT-2) + L (AT-3) |
| N8/N14 | Tiga jalur: kas manual (langsung terjurnal), PD → LPJ (terjurnal saat LPJ disetujui), dan dana tetap (isi ulang lewat Pindah Dana). | Kas manual hanya punya 3 kategori, dan semuanya jatuh ke **satu akun beban 6-4000**. Reimbursement tanpa PD tidak ada. Belanja kecil showroom belum punya pintu satu layar. | M |
| N13 | Cetak "Bukti Kas Keluar/Masuk" sudah ada, tetapi hanya dari **rincian jurnal**, bernomor jurnal, di sisi browser. | Tidak ada dokumen BKK/BKM bernomor sendiri, tidak terdaftar di registri PDF dan naskah (N3), dan tidak bisa menggabung banyak transaksi. | M |
| N15 | Komponen per PT, riwayat kompensasi bertanggal, aturan prorata/potongan absensi/lembur di Pusat Pengaturan, PPh 21 bertanggal, hitung ulang/batal/void, setor BPJS & PPh 21: **sudah ada** (PY-T1…T5). | Belum ada aturan bersyarat (mis. tunjangan hadir gugur bila telat > N), tarif komponen per karyawan/golongan bertanggal, THR otomatis dari masa kerja, potongan cicilan pinjaman/kekurangan kas, dan BPJS bertanggal. Nilai bawaan masih ditulis di dua tempat. | M + M |

Temuan sampingan yang membuat **angka salah bila jalurnya dipakai**: **14-KK-03** kas manual keluar berkategori "Setoran
Modal" dijurnal sebagai beban 6-4000, bukan prive (§3.1; usul langkah 1 urutan 00 §(d)); **14-RB-04** setor PPN lewat kas
manual juga jatuh ke 6-4000, karena tidak ada dokumen setor PPN (§1.1).

## 1. N6 — Rekonsiliasi bank: menjurnal langsung dari halaman rekonsiliasi

### 1.1 Keadaan sekarang

**Aksi per baris mutasi** (`frontend/src/features/finance/bank/ReconLinesTable.jsx`):

| Arah | Aksi | Bukti | Jurnal yang terbit | Izin |
|---|---|---|---|---|
| Keluar/masuk | Cocokkan (ke kas yang sudah ada; pecah/gabung) | `:373-376`; server `backend/services/bank_recon_service.py:1185-1299` | tidak ada (menautkan saja) | `cash.create` (`backend/routers/bank_reconciliation.py:339-376`) |
| Keluar | **Catat biaya bank** | `:390-396` → `book_charge` | Dr `kas_bank.beban_bank` / Cr Bank | `cash.create` (`backend/routers/bank_reconciliation.py:487-502`) |
| Keluar | **Bayar pemasok** (kontrabon/tagihan) | `:399-404`, `frontend/src/features/finance/bank/ReconPayablePicker.jsx:1-10` | jurnal bayar hutang dari dokumen | `contra_bon.pay` / `vendor_bill.pay` (`ReconLinesTable.jsx:90-91`) |
| Masuk | **Catat sebagai kwitansi** (F1, satu permintaan atomik) | `:263-269`; `backend/routers/bank_reconciliation.py:401-435` | jurnal kwitansi | `cash.create` + `ar_receipt.create` (`:390-393`) |
| Masuk | Titipkan (pengirim belum dikenal) | `:379-383` | Dr Bank / Cr Titipan | `cash.create` |
| Masuk | Catat bunga bank | `:406-412` | Dr Bank / Cr `kas_bank.pendapatan_bunga` | `cash.create` |
| Keluar/masuk | Abaikan; Tanya asisten | `:414-424` | — | `cash.create` |

**Catat biaya bank** (`backend/services/bank_recon_service.py:1350-1437`): hanya `charge`/`interest` (`:1344-1347`);
akun tetap dari Pemetaan Akun per PT (`:98-99`, P9), tidak bisa dipilih; periode diperiksa (`:1392-1396`, P2) → klaim
atomik (`:1397-1400`) → kas satu pintu ber-id turunan baris (`:1401-1415`, P5/P4) → tautan 1:1 (`:1430`); pembalik lewat
`reverse_document` (`:1440-1462`, P7). **Tanpa** batas nominal, orang kedua, lampiran, dan pihak. Pola ini sama dengan
F1 `receipt_from_line` ("klaim → dokumen dari pintunya → tautkan; gagal → batal", `backend/routers/bank_reconciliation.py:401-435`),
jadi N6 cukup memperluasnya.

- **Meja:** hanya mutasi **masuk** berkode yang jadi kartu (`backend/services/work_desk_service.py:608-660`); mutasi
  **keluar** belum tercatat baru terlihat di butir tutup buku `bank_cocok` (`backend/services/closing_checklist.py:157`).
- **Aturan pembelajaran** hanya menambah skor cocok, tidak membuat kas/jurnal (`bank_recon_service.py:1467-1519`);
  pemberitahuannya ke nama peran `recipient_role="manager"` (`:1515`) — bertentangan dengan Prinsip 1 (`DAFTAR…:79-80`).
- **Kas manual** (pintu beban tanpa dokumen): kategori hanya Operasional, Setoran Modal, Lain-lain
  (`frontend/src/features/purchasing/cashCategories.js:13-17`); akun lawan dari **kata kunci** (`backend/services/gl_service.py:214-224`),
  sisanya `6-4000` (`:3789-3797`). Tidak ada kata kunci keluar "pajak/ppn/prive/bunga", jadi setor PPN, bunga pinjaman,
  dan prive lewat kas manual menjadi beban (14-RB-04, 14-KK-03). Pusat pajak tidak punya dokumen setor PPN, hanya rekap
  dan rekaman PPh (`backend/services/tax_center_service.py:133-174,390`).

### 1.2 Jenis baris yang butuh aksi di tempat

| Jenis mutasi | Pintu yang sudah ada | Dari baris mutasi hari ini | Usulan aksi di tempat (pakai ulang pintu) |
|---|---|---|---|
| Biaya admin/transfer bank | `book_charge` | **Ya** | Tetap. Tambah pilihan akun dari daftar yang diizinkan (mis. biaya bank vs biaya transfer) |
| Bunga/jasa giro | `book_charge(interest)` | **Ya** | Tetap. Tambah opsi bunga bruto + PPh final yang dipotong bank (Dr Bank neto + Dr Beban PPh final / Cr Pendapatan bunga bruto), bila akuntan memakainya |
| Beban ke vendor biaya (sewa, listrik, jasa) | kas manual (6-4000); tagihan biaya **direncanakan** (VB-2, `docs/superpowers/specs/2026-11-29-vendor-biaya-design.md:397`) | Tidak | **"Catat beban dari mutasi"**: nominal kecil → kas keluar berakun pilihan. Di atas batas F8 → "Buat tagihan biaya dari mutasi" (draf terisi, lalu dibayar dari baris yang sama) |
| Bayar tagihan pemasok produk | kontrabon/tagihan | **Ya** (Bayar pemasok) | Tetap |
| Pindah antar-rekening sendiri / setor tunai / isi kas kecil | Pindah Dana (`docs/superpowers/plans/2026-11-27-kas-bank-1-hasil.md:21`) | Tidak (buat di tab Pindah Dana, lalu Cocokkan dua sisi) | **"Ini pindah dana"**: pilih rekening lawan → PDN lahir dengan tanggal & nominal mutasi. Bila mutasi pasangannya ada di rekening lawan, keduanya langsung ditautkan |
| Setor PPh 21 / BPJS | Setoran & Pajak (`backend/services/hr_remittance_service.py:138-225`) | Tidak (buat di Penggajian, lalu Cocokkan) | **"Setor kewajiban gaji"**: pilih jenis & masa → setoran terisi dari mutasi |
| Setor PPN / PPh 23 / PPh 4(2) | **tidak ada dokumen** | Tidak | Dokumen "Setor pajak" kecil (Dr Hutang pajak / Cr Bank) atau tunggu TX-T3. Pertanyaan N6-Q3 |
| Transfer gaji | Bayar gaji (`backend/services/hr_payroll_pay.py`) | Tidak (Cocokkan) | Cukup Cocokkan + saran kandidat bertipe gaji. Tidak perlu pintu baru |
| Pencairan PD / reimburse karyawan | `disburse_cash_advance`, `pay_reimburse` (`backend/services/cash_advance_service.py:394,1469`) | Tidak (Cocokkan) | Cukup Cocokkan |
| Prive / setoran modal | kas manual "modal" (keluar → 6-4000, **salah**) | Tidak | Jenis "Ekuitas": Prive (keluar) / Setoran modal (masuk), akun dari pemetaan baru `ekuitas.prive` dan `ekuitas.setoran_modal` |
| Pinjaman bank: pencairan, angsuran pokok + bunga | **tidak ada** | Tidak | Jenis "Pinjaman": pecah pokok (Dr Hutang bank) + bunga (Dr Beban bunga). Akun dari pemetaan. Dokumen pinjaman = nanti |
| Refund ke pelanggan | `ar_refund` (`backend/services/gl_service.py:3767-3771`) | Tidak | Cukup Cocokkan |
| Pendapatan lain (klaim asuransi, jual barang bekas) | kas manual masuk (kata kunci) | Tidak | Jenis "Pendapatan lain" berakun pilihan (akun 4-9xxx/7-xxxx yang diizinkan) |

### 1.3 Gap

| ID | Gap | Bukti | Tingkat |
|---|---|---|---|
| 14-RB-01 | Mutasi keluar selain biaya bank dan bayar pemasok harus ditinggalkan: buat kas manual di tab lain, lalu kembali ke Cocokkan. Akunnya pun hanya bisa 6-4000 | `ReconLinesTable.jsx:386-412`; `cashCategories.js:13-17`; `gl_service.py:3789-3797` | Sedang |
| 14-RB-02 | "Catat biaya bank" tanpa batas nominal, orang kedua, lampiran, dan catatan wajib. Satu pemegang `cash.create` bisa membebankan berapa pun | `bank_recon_service.py:1350-1437`; `bank_reconciliation.py:487-502` | Sedang |
| 14-RB-03 | Pindah dana antar-rekening sendiri tidak bisa dibuat dari baris mutasi. Dua baris (rekening asal dan tujuan) dicocokkan manual satu per satu | `ReconLinesTable.jsx:373-424` (tidak ada aksi) | Rendah |
| 14-RB-04 | Setor PPN tidak punya dokumen. Lewat kas manual jatuh ke beban 6-4000, sehingga hutang PPN tidak pernah turun dan beban terlalu besar | `gl_service.py:214-224,3792`; `tax_center_service.py:133-174` | **Tinggi** (uang salah bila dipakai) |
| 14-RB-05 | Tidak ada kartu meja untuk mutasi keluar yang belum dicatat. Butir tutup buku baru muncul di akhir bulan | `work_desk_service.py:608-660`; `closing_checklist.py:157` | Rendah |
| 14-RB-06 | Aturan bank tidak bisa membawa "jenis pencatatan + akun" (mis. "PLN … → listrik 6-3000"), jadi pola rutin tetap diketik ulang. Pemberitahuannya ke nama peran | `bank_recon_service.py:1467-1519,1515` | Rendah |
| 14-RB-07 | Kas yang lahir dari `create_cash` (biaya bank) tidak dijaga batas F8 dalam rancangan VB. Bila beban umum lewat jalur yang sama, F8 bisa dilewati dari layar rekonsiliasi | `vendor-biaya-design.md:274-282` | Sedang (rancangan) |

### 1.4 Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| `book_charge` dan pembaliknya | ikut berubah | Diperluas menjadi `catat_dari_mutasi(jenis, akun, …)`. Uji: jenis lama `charge`/`interest` menghasilkan jurnal identik (rekaman jurnal lama) |
| Kas manual (`backend/routers/cash.py:160-230`) | ikut berubah | Daftar akun yang diizinkan dipakai bersama. Kategori "modal" keluar diperbaiki (14-KK-03) |
| Batas PKK `kontrol.kas_keluar_manual` (`backend/config_catalog_kontrol.py:110,171`) | ikut berubah | Diterapkan pada beban dari mutasi (lihat §1.6). Uji: di atas batas → baris "diajukan" tanpa kas |
| F8 / tagihan biaya (VB-2/VB-4) | ikut berubah | Satu fungsi batas untuk kas manual dan mutasi (`09-DP-08`). Uji: di atas F8 → tawarkan tagihan biaya, bukan kas |
| Pindah Dana | ikut berubah | Endpoint "dari mutasi" + tautan otomatis dua sisi. Uji balapan: dua klik → satu PDN |
| Setoran & Pajak gaji | cukup diverifikasi | Cocokkan + saran kandidat. Bila pintu "dari mutasi" dibuat: uji satu setoran per mutasi |
| Butir tutup buku `bank_cocok` | cukup diverifikasi | Hitungan tidak berubah |
| Meja Keuangan | ikut berubah | Kartu "Mutasi keluar belum dicatat" berizin `cash.create` |
| Visibilitas nominal (07, langkah 5) | ikut berubah | Isian nominal baru didaftarkan di redaktor |
| Asisten (AG-T5 kartu kas manual, `backend/services/ai_cards.py:22-29`) | cukup diverifikasi | Kartu kas manual memakai daftar akun yang sama |
| Arus kas (`backend/services/cash_flow_service.py`) | ikut berubah | Klasifikasi prive/pinjaman (pendanaan) dan pajak (operasi) dari akun |
| Pemetaan akun | ikut berubah | Kunci baru: `ekuitas.prive`, `ekuitas.setoran_modal`, `kas_bank.beban_bunga_pinjaman`, `hutang.pinjaman_bank` (P9) |

### 1.5 Usulan (pakai ulang dulu; izin + pengaturan)

1. **Satu tombol "Catat dari mutasi"** di baris belum cocok → pop-up "Jenis pencatatan" sesuai arah dan izin. Biaya bank
   dan bunga menjadi dua pilihannya (tombol lama boleh tetap sebagai pintasan). Tiap jenis memanggil **pintu dokumennya
   sendiri** dengan `bank_line_id`, mengikuti pola F1 (`bank_reconciliation.py:401-435`).
2. **Akun yang boleh dipilih = pengaturan per PT** `bank.akun_catat_mutasi_keluar` / `…_masuk`; bawaan akun beban 6-xxxx
   postable PT itu; akun kontrol selalu ditolak (P10, seperti usul `09-CC-02`).
3. Isian: akun, keterangan, pihak (opsional; vendor biaya bila VB ada). Lampiran wajib = pengaturan
   `bank.catat_mutasi_wajib_lampiran` (pola `finance.lpj_wajib_lampiran`, `cash_advance_service.py:1036`).
4. **Izin baru** `bank_line.book`, terpisah dari `cash.create`; pemegang `cash.create` hari ini otomatis mendapatkannya (M44).
5. **Tahap 2 (sesudah VB-2)**: "Buat tagihan biaya dari mutasi" — draf terisi, disahkan, dibayar dari baris yang sama;
   hutang biaya lahir dan langsung lunas, kartu vendor lengkap.
6. **Aturan bank (F3)** menyimpan "jenis + akun + pihak" sebagai **saran terisi**, bukan posting otomatis (prinsip "tidak
   ada perubahan senyap", `bank_recon_service.py:1470-1472`); pemberitahuan ke pemegang izin, bukan `manager`.

### 1.6 Catatan jalur uang (`docs/blueprint/02_STANDAR.md` §1)

- **P1/P5/P4**: kas lewat `cash_ledger.create_cash` (`ref_type="bank_statement_line"`, `seq=<jenis>`, `contra_account_code`
  tervalidasi), seperti `bank_recon_service.py:1410-1415`; satu kas per (baris, jenis), kas lama dipakai ulang (`:1404-1406`).
- **P2**: `periksa_periode_dokumen` + `preflight_posting` tanggal mutasi sebelum klaim (`:1392-1396`). **P3**: kas gagal
  berjurnal sudah di Posting Gagal "Transaksi Kas" (`backend/services/posting_registry.py:683`). **P7**: lepas tautan =
  batal kas + jurnal balik (`:1440-1462`), diperluas ke semua jenis. **P9/P10**: akun dari pemetaan/daftar izin.
- **Orang kedua**: uang sudah keluar dari bank, jadi yang disetujui adalah **pembebanannya**. Di atas
  `kontrol.catat_mutasi.batas_nominal` (keluarga `kontrol.*`, `02_STANDAR.md` §2.3) baris berstatus "diajukan" tanpa kas
  sampai disetujui (pola PKK). Aturan jumlah pemegang izin ("m5", `DAFTAR…:416-418`): bila hanya satu pemegang izin di PT
  itu, ia boleh menyetujui sendiri dan tercatat. Bawaan satu orang ("longgar dulu").
- **F8**: beban dari mutasi memakai fungsi batas yang sama dengan kas manual (14-RB-07); di atas batas ditawarkan tagihan
  biaya, bukan kas.

### 1.7 Pertanyaan pemilik

- **N6-Q1** Orang kedua untuk beban dari mutasi di atas batas berapa? Usul: batas PKK Rp1.000.000 per PT + aturan "m5".
- **N6-Q2** Di atas batas F8, wajib lewat tagihan biaya (vendor tercatat)? Usul: ya, sama dengan kas manual.
- **N6-Q3** Setor PPN/PPh 23/PPh 4(2): dokumen "Setor pajak" kecil sekarang, atau tunggu TX-T3? Usul: sekarang (14-RB-04).
- **N6-Q4** Ada pinjaman bank (angsuran pokok + bunga)? Bila ya, cukup pecah dua akun dulu?
- **N6-Q5** Lampiran (bukti transfer/nota) wajib untuk beban dari mutasi?

## 2. N7 — Aset tetap: metode penyusutan lengkap, terjurnal otomatis

### 2.1 Keadaan sekarang (`backend/services/fixed_asset_service.py`, kecuali disebut lain)

| Aspek | Keadaan | Bukti |
|---|---|---|
| Metode | Hanya **garis lurus**; `"method": "straight_line"` tetap | `:1,312` |
| Rumus | (perolehan − residu) / bulan masa manfaat; bulan terakhir = seluruh sisa | `:217-221,224-231` |
| Konvensi bulan | Mulai **bulan perolehan, sebulan penuh**, berapa pun tanggalnya. Bulan pelepasan tidak disusutkan otomatis; pelepasan hanya menolak bila ada penyusutan belum berjurnal | `:486,595-597`; `:194-198,776` |
| Residu & umur | Residu ≥ 0 dan < perolehan; umur diisi per aset dalam bulan, tanpa bawaan per kategori | `:282-287` |
| Kategori & akun | 4 kategori + akun aset **tertanam di kode** (melanggar Prinsip 2, `DAFTAR…:97-111`). Akun beban/akumulasi satu untuk semua kategori, dipotret dari konstanta; dipetakan per PT saat jurnal (`remap=True`), tidak per kategori | `:37-44,315-316`; `backend/services/gl_mapping_registry.py:195-198` |
| Perolehan | Sumber dana wajib `kas`/`hutang`/`saldo_awal` (+`antar_pt`). `hutang` mengkredit 2-1100 **tanpa pemasok/tagihan** — bertentangan dengan jawaban 15 Nov "aset secara hutang wajib lewat faktur pemasok" (`docs/blueprint/STATUS.md:151`), = `09-CC-02` | `:48-53`; `gl_mapping_registry.py:207-209` |
| Ubah | Umur/residu dikunci sesudah ada penyusutan; harga/tanggal dikunci sesudah kapitalisasi. Tidak ada ubah estimasi prospektif, revaluasi, penurunan nilai | `:445-451,462-464` |
| Menjalankan | **Manual** (tombol "Jalankan Penyusutan Bulanan", izin `fixed_asset.run`). Periode depan & melompat ditolak; tanggal jurnal = akhir periode (P8); idempoten per (aset, periode); `post_durable` + Posting Gagal | `frontend/src/features/finance/FixedAssetsView.jsx:196-202,301`; `backend/routers/fixed_assets.py:117-133`; `:566,577,613-635,638-642,527-534`; `backend/services/posting_registry.py:835` |
| Otomatis? | **Tidak.** Penjadwal hanya mengingatkan; butir tutup buku hanya peringatan | `backend/services/scheduler_service.py:113-116`; `backend/services/alert_service.py:179-204`; `backend/services/closing_checklist.py:289-307` |
| Pelepasan | Dr Akumulasi + Dr Kas + Dr Rugi / Cr Aset + Cr Laba. Hasil jual ke **akun kas lama tanpa dokumen kas/rekening** ("belum tertaut"); tanpa pembeli, piutang, PPN, kwitansi | `backend/services/gl_service.py:3316-3365,3339-3344` |
| Pindah | Antar-PT: atomik, berklaim, jurnal kembar (FY-04). **Antar-lokasi dalam PT tidak ada**: aset tanpa lokasi/pemegang | `backend/services/fixed_asset_transfer_service.py:1-7`; `:301-337` |

### 2.2 Gap untuk "opsi lengkap" (baris tanpa nama berkas = `fixed_asset_service.py`)

| ID | Kemampuan | Ada? | Catatan |
|---|---|---|---|
| 14-AT-01 | Garis lurus | Ya | `:217-231` |
| 14-AT-02 | Saldo menurun (tarif tetap) dan saldo menurun ganda (2 × garis lurus), dengan pindah ke garis lurus bila lebih besar | Tidak | Lazim untuk kendaraan dan mesin; PMK juga memakai saldo menurun |
| 14-AT-03 | Jumlah angka tahun (sum-of-years-digits) | Tidak | Jarang di Indonesia; cukup sebagai pilihan |
| 14-AT-04 | Unit produksi (jam mesin, meter kain) | Tidak | Butuh masukan pemakaian per periode (mis. dari produksi/makloon) |
| 14-AT-05 | Kelompok harta fiskal (Kelompok 1–4, bangunan permanen/non-permanen) dan penyusutan fiskal terpisah dari komersial | Tidak | Butuh buku kedua (register fiskal) + laporan koreksi fiskal. Tarif = tabel bertanggal |
| 14-AT-06 | Konvensi bulan: penuh bulan perolehan / mulai bulan berikutnya / setengah bulan / harian | Hanya "penuh bulan perolehan" | `:595-597`. Jadikan pengaturan per PT/kategori |
| 14-AT-07 | Bawaan per kategori (masa manfaat, metode, residu %, akun aset/akumulasi/beban) | Tidak; kategori tertanam | `:37-44,315-316` |
| 14-AT-08 | Ubah estimasi prospektif (umur/residu/metode) dengan tanggal berlaku | Tidak | `:462-464` menolak |
| 14-AT-09 | Revaluasi (model revaluasi; surplus revaluasi ekuitas) | Tidak | Jarang; tahap akhir |
| 14-AT-10 | Penurunan nilai | Tidak | Jurnal Dr Rugi penurunan nilai / Cr Akumulasi penurunan nilai; penyusutan sesudahnya dari nilai baru |
| 14-AT-11 | Pelepasan dengan pembeli, piutang/kwitansi, PPN, dan kas berekening; pelepasan sebagian | Tidak | `gl_service.py:3339-3344` |
| 14-AT-12 | Aset dari tagihan pemasok / GRN (kapitalisasi dari faktur), termasuk aset dalam penyelesaian | Tidak | Jawaban pemilik `STATUS.md:151`; `09-CC-02`; M22 |
| 14-AT-13 | Lokasi, pemegang, nomor seri, foto/label; pindah lokasi dalam PT | Tidak | Butuh `site_id` (lokasi sudah ada untuk gudang) |
| 14-AT-14 | Penyusutan **otomatis terjadwal** per PT (tanggal 1 untuk bulan lalu), dengan laporan hasil + Posting Gagal | Tidak; hanya pengingat | `alert_service.py:179-204` |
| 14-AT-15 | Komponen aset dan penambahan nilai (kapitalisasi perbaikan besar) | Tidak | Tahap akhir |
| 14-AT-16 | Penyusutan bulan pelepasan otomatis sebelum lepas | Tidak; pengguna harus menjalankan dulu | `:755-795` (tanpa langkah susut) |

### 2.3 Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| `run_depreciation`, `depreciation_schedule`, `_apply_dep_to_register` | ikut berubah | Rumus per metode dalam satu fungsi murni (sekarang disalin dua kali, audit §3.10). Uji: garis lurus lama identik per sen |
| Pindah antar-PT (`fixed_asset_transfer_service.py`) | ikut berubah | Membawa metode, nilai sisa, dan register fiskal. Uji: Σ penyusutan dua PT = nilai disusutkan |
| Pelepasan | ikut berubah | Dokumen kas/piutang + PPN keluaran (TX). Uji: laba/rugi sama dengan rumus lama bila tanpa PPN |
| Tutup buku butir `penyusutan` | ikut berubah | Membaca hasil jadwal otomatis. Uji: periode tertutup → job menolak sebelum klaim |
| Penjadwal (`scheduler_service.py:113`) | ikut berubah | Job baru `depreciation_run` per PT, dengan sakelar `aset.penyusutan_otomatis` (bawaan mati) |
| Neraca/arus kas (`cash_flow_service.py`) | cukup diverifikasi | Hasil jual aset tetap di investasi (RP-06) |
| Pusat pajak (koreksi fiskal) | ikut berubah bila AT-3 | Laporan koreksi fiskal = komersial − fiskal |
| Tagihan biaya/pemasok (VB-2, M22) | ikut berubah bila AT-2 | Baris tagihan "aset" → aset dalam penyelesaian / aset |
| Pemetaan akun | ikut berubah | Akun per kategori: `aset.akumulasi.<kategori>`, `aset.beban.<kategori>`, `aset.penurunan_nilai`, `aset.surplus_revaluasi` |
| Visibilitas nominal | ikut berubah | Nilai buku masuk kelompok nominal "aset" |
| Anggaran (`budget_service.py`) | cukup diverifikasi | Beban penyusutan bukan kas |

### 2.4 Usulan

- **AT-1 Kebijakan & metode (M)**:
  - Master "Kategori aset" per PT (pengaturan tabel bertanggal) menggantikan `CATEGORY_ACCOUNT` (`:37-44`). Isinya metode
    bawaan, masa manfaat, residu %, konvensi bulan, akun (lewat pemetaan), dan kelompok fiskal (opsional).
  - Metode: garis lurus, saldo menurun (tarif), saldo menurun ganda dengan pindah ke garis lurus, dan jumlah angka tahun.
    Unit produksi ditunda sampai ada sumber pemakaian.
  - Aset memotret kebijakannya saat dibuat. "Ubah estimasi" berlaku sejak periode X dengan alasan.
  - Penyusutan otomatis terjadwal per PT (sakelar + tanggal jalan), memakai `run_depreciation` yang sama.
- **AT-2 Siklus aset (M)**, sesudah VB-2: aset dari tagihan pemasok/biaya; lokasi + pemegang + pindah lokasi; pelepasan
  berdokumen (pembeli, kwitansi/piutang, rekening, PPN); penyusutan bulan lepas otomatis.
- **AT-3 Fiskal & nilai (L)**: register fiskal (kelompok harta, tarif PMK bertanggal), laporan koreksi fiskal, penurunan
  nilai, revaluasi.

### 2.5 Catatan jalur uang

- Jurnal penyusutan tetap satu pintu (`post_depreciation`, `gl_service.py:3290-3313`), `source_id` = `aset:periode` (P4).
  Register fiskal **tidak menjurnal** (laporan saja), supaya buku besar tetap komersial.
- Job otomatis memakai PERIKSA periode semua PT sebelum klaim yang sudah ada (`fixed_asset_service.py:575-578`, P2);
  galat satu aset tidak menghentikan yang lain (`:672-674`).
- Penurunan nilai/revaluasi = dokumen sendiri ber-`gl_status` + jalur ulang (P3) + pembalik (P7). Pelepasan berdokumen:
  kas lewat `create_cash` berekening (P5), menggantikan "akun kas lama belum tertaut" (`gl_service.py:3339-3344`).
- Nilai bertanggal (tarif PMK, kebijakan kategori) dibaca dengan "nilai pada tanggal X" (langkah 4d urutan 00).

### 2.6 Pertanyaan pemilik

- **N7-Q1** Metode yang dipakai akuntan grup sekarang: semua garis lurus, atau ada saldo menurun (kendaraan/mesin)?
- **N7-Q2** Buku fiskal (kelompok harta PMK) dikerjakan di sistem, atau tetap di konsultan pajak?
- **N7-Q3** Konvensi bulan pertama: penuh bulan perolehan (hari ini), atau mulai bulan berikutnya bila dibeli sesudah tanggal 15?
- **N7-Q4** Penyusutan dijalankan otomatis tiap tanggal 1 untuk bulan lalu (bawaan mati, dinyalakan per PT)?
- **N7-Q5** Aset dibeli secara hutang wajib lewat tagihan pemasok, sesuai jawaban 15 Nov? Bila ya, pilihan "Dibeli secara
  hutang" di form aset ditutup sesudah AT-2.

## 3. N8 + N13 + N14 — Pengeluaran kas kecil, bukti kas (BKK/BKM), reimbursement

### 3.1 Keadaan sekarang: cara mencatat pengeluaran kas kecil

| Jalur | Cara | Jurnal | Otomatis? | Bukti kode |
|---|---|---|---|---|
| A. Kas manual (Transaksi Kas, jenis Kas Kecil/Kasir/Besar) | Arah, nominal, kategori (3 pilihan), dan rekening | Dr akun dari kata kunci / Cr kas rekening. Keluar di atas batas PT → PKK menunggu orang kedua | **Ya, langsung** (di bawah batas) | `backend/routers/cash.py:160-230`; `cashCategories.js:13-17`; `gl_service.py:214-224,3789-3797`; `kontrol.kas_keluar_manual` `config_catalog_kontrol.py:110` |
| B. PD → LPJ | PD diajukan & dicairkan → LPJ berkategori diajukan & disetujui → sisa dikembalikan / kelebihan dibayar | Cair: Dr 1-1400 / Cr Kas. LPJ: Dr beban per kategori / Cr 1-1400; kelebihan → Cr 2-1650; sisa → Dr Kas / Cr 1-1400 | **Ya, saat LPJ disetujui**, bertanggal pengeluaran terakhir | `cash_advance_service.py:8-16,1342-1364,1366-1411` |
| C. Dana tetap (imprest) | Usulan isi ulang = dana tetap − saldo − panjar → Pindah Dana bernominal terkunci | Pindah Dana. Bebannya tetap dari A/B | Isi ulang saja | `2026-11-28-kas-bank-3-hasil.md:26` |
| D. Opname | Hitung fisik vs saldo buku | Selisih → 6-9200 atau piutang karyawan 1-1290 | Ya, sesudah orang kedua | `2026-11-28-kas-bank-3-hasil.md:27` |

Catatan:
- **Kategori LPJ kaya, kas manual miskin.** LPJ memakai master `expense_categories` (ATK 6-4100 … transportasi 6-4600,
  lain 6-4900; `cash_advance_service.py:94-104`), petanya per PT (`:165-169`). Kas manual tidak memakainya: "Operasional"
  dan "Lain-lain" sama-sama ke 6-4000 (`gl_service.py:220,3792`). N8 "langsung terjurnal" **sudah benar untuk jalur A,
  tetapi akunnya terlalu kasar**. Baris LPJ tanpa vendor/PPN (`backend/schemas_cash_advance.py:86-90`, FY-14 sebagian);
  lampiran di tingkat LPJ (`cash_advance_service.py:1277-1333`).
- **14-KK-03 (cacat)**: form kas manual menawarkan "Setoran Modal" untuk arah keluar
  (`frontend/src/features/purchasing/CashManagementView.jsx:486-494`). Kata kunci "modal" hanya ada di tabel MASUK
  (`gl_service.py:227`), sehingga keluar → 6-4000. Prive tercatat sebagai beban.

### 3.2 Reimbursement karyawan

- **Yang ada hanya "reimburse kelebihan LPJ"**: pengeluaran melebihi PD → 2-1650 → dibayar `pay_reimburse`
  (`cash_advance_service.py:1469-1518`); laporan umurnya `reimburse_payables` (`:1613-1650`).
- **Reimbursement tanpa PD tidak ada**: LPJ wajib menunjuk PD berstatus cair (`:1103-1113`). Karyawan yang membayar dulu
  (bensin, parkir, ongkir) harus diakali: PD dibuat sesudah uang keluar, atau kas manual atas nama Finance.
- Beda konsep: **panjar (PD/LPJ)** = uang perusahaan keluar dulu → dipertanggungjawabkan → sisa kembali.
  **Reimbursement** = uang karyawan keluar dulu → klaim berbukti → disetujui → hutang ke karyawan → dibayar (tunai,
  transfer, atau slip gaji).

### 3.3 Bukti Kas Keluar / Masuk (N13)

- Yang ada: cetak **"Bukti Kas Keluar/Masuk"** di rincian jurnal, sesuai arah baris kas 1-11xx
  (`frontend/src/features/finance/JournalDetailModal.jsx:71-76,190-196`), berisi baris jurnal, terbilang, dan lima kotak
  tanda tangan (`frontend/src/utils/docPrint.js:216-258`).
- Kurangnya: nomornya **nomor jurnal** (`docPrint.js:234`); dicetak di browser; tidak terdaftar di registri PDF
  (`backend/services/pdf_resolvers.py:1464-1497` tanpa kas/PD/LPJ), jadi naskah, TTD, dan tanda air per PT
  (`backend/services/pdf_service.py:8,40,73`) tidak berlaku dan N3 tidak mencakupnya; satu jurnal = satu bukti.
- Nomor kas satu deret `CASH-` untuk masuk dan keluar (`backend/services/cash_ledger.py:150-151`;
  `backend/doc_number_kinds.py:83`). Penomoran Dokumen sudah bisa diatur per jenis/PT (`backend/core_utils.py:20-60`), jadi
  deret BKK/BKM cukup menambah jenis. Cetak PD, tanda terima pencairan, dan LPJ sudah ada (`docPrint.js:93,138,160-205`).

### 3.4 Menu: perlu menu khusus kas kecil? (N14)

Yang mengikat:
- showroom = satu PT, uang dipegang kasir, satu kas kecil (C1/C3/C4, `DAFTAR…:15-21`);
- C5 dua sisi: jual kecil tunai dan belanja kecil dari kas kecil (`:53-55`);
- C6 setor harian + batas saldo + modal kembalian (`:56`);
- M15/M16 belum dijawab (`:355-356`);
- hub Kas & Bank sudah 6 tab, batas L3 (`frontend/src/config/hubTabs.js:172-195`);
- pemilik minta BKK/BKM di menu yang ada (N13).

Usul **tanpa menu baru**:
- **Kas Kecil** (tab yang ada) mendapat dua chip baru di samping Pengajuan dana, Dana tetap, dan Uang muka terbuka:
  - **"Pengeluaran"**: belanja langsung dari kas kecil/kasir, berkategori master `expense_categories`, pihak opsional,
    lampiran;
  - **"Reimbursement"**: klaim karyawan tanpa PD.
- **Transaksi Kas** mendapat chip **"Bukti kas"** (daftar BKK/BKM, gabung, cetak).
- Uang masuk showroom tetap lewat kwitansi/kasir. Belanja kecil showroom = chip Pengeluaran dengan rekening kas kecil
  lokasi itu (C4).
- Kasir hanya membayar dari kas kecil (usul M15b). Bila dibolehkan, sumber "Kas Kasir" menjadi pengaturan.
- **Meja Saya** (M43a) mendapat antrean berizin: klaim reimbursement menunggu, pengeluaran di atas batas, bukti kas belum
  ditandatangani.


### 3.5 Gap

| ID | Gap | Bukti | Tingkat |
|---|---|---|---|
| 14-KK-01 | Pengeluaran kas kecil langsung hanya bisa ke 6-4000. Kategori master LPJ tidak dipakai kas manual | `cashCategories.js:13-17`; `gl_service.py:3792`; `cash_advance_service.py:94-104` | Sedang |
| 14-KK-02 | Reimbursement karyawan tanpa PD tidak ada | `cash_advance_service.py:1103-1113` | Sedang |
| 14-KK-03 | "Setoran Modal" keluar → beban (cacat) | `CashManagementView.jsx:486-494`; `gl_service.py:214-227` | Sedang (uang salah) |
| 14-KK-04 | Baris pengeluaran tanpa vendor, PPN masukan, dan lampiran per baris | `schemas_cash_advance.py:86-90` | Rendah–sedang |
| 14-KK-05 | Kekurangan kas (1-1290) dan PD lewat tenggat tidak bisa dipotong dari gaji | `gl_mapping_registry.py:81`; `hr_pay_components.py:79-121` (tidak ada komponen) | Sedang |
| 14-KK-06 | Belanja kecil showroom (M16) belum punya pintu satu layar; "Beli tunai" stok belum ada | `02_showroom_kas_lokasi.md:113`; `00_RINGKASAN_GAP.md` c4-9 | Sedang |
| 14-BK-01 | BKK/BKM bukan dokumen: nomor jurnal, cetak browser, tidak ada di registri PDF/naskah | `docPrint.js:216-258`; `pdf_resolvers.py:1464-1497` | Sedang |
| 14-BK-02 | Satu bukti untuk banyak transaksi (mis. belanja harian kas kecil) tidak bisa | `JournalDetailModal.jsx:190-196` | Sedang |

### 3.6 Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| Kas manual + PKK + F8 (VB-4) | ikut berubah | Satu pintu "pengeluaran berkategori": akun dari master kategori, batas PKK dan F8 tetap berlaku. Uji: jurnal = akun kategori PT itu |
| Master kategori pengeluaran | ikut berubah | Dipakai kas manual, LPJ, reimbursement, dan "Catat dari mutasi". Tetap per PT (`cash_advance_service.py:165-169`) |
| PD/LPJ, dana tetap | cukup diverifikasi | Usulan isi ulang ikut menghitung pengeluaran baru. Uji: rumus `dana tetap − saldo − panjar` tetap |
| Anggaran (PK-39 `enforce_budget`) | ikut berubah | Pengeluaran dan reimbursement diperiksa terhadap anggaran akun kategorinya |
| Penggajian | ikut berubah bila reimbursement lewat slip | Komponen "Reimbursement" (bukan kena pajak) dan potongan "Piutang karyawan" |
| Penomoran Dokumen | ikut berubah | Jenis `bkk` dan `bkm` per PT, bertanggal (mis. `BKK/KSC/2611/0001`) |
| Registri PDF + naskah (N3) | ikut berubah | Dua jenis dokumen baru, dengan TTD dan tanda air per PT |
| Jejak Dokumen (IA-10) | ikut berubah | BKK/BKM ↔ kas ↔ jurnal |
| Showroom (langkah 14) | ikut berubah | Rekening kas kecil lokasi; potret lokasi pada pengeluaran dan BKK |
| Tutup buku | ikut berubah | Butir "Klaim reimbursement disetujui belum dibayar" dan "Kas keluar tanpa bukti kas" (opsional) |
| Visibilitas nominal (M41a: kas & bank kelompok sendiri) | ikut berubah | Isian baru didaftarkan |
| Asisten (AG-T5) | cukup diverifikasi | Kartu kas manual memakai kategori master |

### 3.7 Usulan

- **KK-1 Pengeluaran & reimbursement (M)**:
  - Dokumen **"Pengeluaran kas"** (`EXP-`, per PT): baris tanggal, kategori master, uraian, nominal, pihak dan PPN masukan
    opsional; lampiran wajib = pengaturan; sumber dana kas kecil/kasir/bank. Di bawah batas → langsung terjurnal; di atas
    batas PKK → orang kedua (aturan "m5"); di atas F8 → arahkan ke tagihan biaya.
  - **Reimbursement** = dokumen yang sama dengan sumber dana "uang karyawan". Saat disetujui: Dr beban / Cr 2-1650 Hutang
    Reimburse, lalu dibayar lewat `pay_reimburse` yang sudah ada, atau lewat komponen gaji. Pilihan cara bayar = pengaturan.
  - Perbaiki 14-KK-03: "Setoran Modal" hanya arah masuk, dan Prive menjadi kategori keluar berakun `ekuitas.prive`.
- **BK-1 Bukti kas BKK/BKM (M)**:
  - Dokumen "Bukti kas" yang **menunjuk 1…n transaksi kas** dengan rekening, arah, dan PT yang sama. Nomornya dari
    Penomoran Dokumen (jenis `bkk`/`bkm`).
  - Pengaturan per PT `kas.bukti_kas_mode`: `per_transaksi` (bawaan; nomor lahir otomatis untuk setiap kas) atau
    `gabung` (Finance memilih beberapa kas lalu "Buat bukti kas"). Satu kas hanya boleh ada di satu bukti aktif.
  - Cetak lewat registri PDF server (jenis `cash_voucher_out`/`cash_voucher_in`), memakai naskah, TTD, dan tanda air per
    PT. Tombol cetak di rincian jurnal tetap ada dan memanggil bukti kas bila sudah ada.
  - Bukti kas **tidak menjurnal**: dokumen pengelompok dan cetak saja, sehingga tidak ada jalur uang baru.

### 3.8 Catatan jalur uang

- Pengeluaran: PERIKSA (izin, PT, periode, akun kategori aktif bukan akun kontrol, anggaran) → NIAT `pending` ber-id
  kunci idempotensi → kas `create_cash` (P5) → jurnal `post_cash_durable` (P1) → `gl_status` (P3).
- Reimbursement: pengakuan Dr beban / Cr 2-1650 ber-`source_id` dokumen; bayarnya kas `reimburse_payable` yang ada
  (`gl_service.py:3787-3788`), P4 per kejadian bayar. Lewat gaji: komponen tidak kena pajak, jurnal gaji mendebit 2-1650
  (akun per komponen, `hr_pay_components.py:506`); uji supaya tidak terbeban dua kali.
- BKK/BKM tidak mengubah buku. Batal kas yang sudah masuk bukti → bukti bertanda "batal sebagian" atau ditolak (pengaturan).

### 3.9 Pertanyaan pemilik

- **N8-Q1** Pengeluaran kas kecil langsung memakai daftar kategori yang sama dengan LPJ (ATK, konsumsi, transportasi, dst.)?
- **N8-Q2** Batas pengeluaran kas kecil langsung per transaksi: ikut PKK Rp1.000.000, atau angka sendiri per lokasi?
- **N13-Q1** BKK/BKM: bawaan satu nomor per transaksi, atau Finance menggabung (mis. satu BKK untuk belanja harian)?
  Format nomor (contoh `BKK/KSC/2611/0001`)?
- **N13-Q2** BKK/BKM juga untuk transaksi bank (transfer), atau hanya tunai (kas kecil/kasir/kas besar)?
- **N14-Q1** Reimbursement dibayar tunai/transfer oleh Finance, lewat slip gaji, atau keduanya (dipilih per klaim)?
- **N14-Q2** Kasir showroom boleh membayar belanja kecil dari uang pelanggan (M15b), atau hanya dari kas kecil?
- **N14-Q3** Kekurangan kas dan PD lewat tenggat boleh dipotong dari gaji (dengan persetujuan karyawan)?

## 4. N15 — Penggajian: komponen, tunjangan, aturan potongan & tambahan

### 4.1 Keadaan sekarang (sudah jauh lebih maju dari dugaan audit 05)

| Aspek | Keadaan | Bukti |
|---|---|---|
| Komponen per PT (PY-T1) | Jenis pendapatan/potongan/tanggungan perusahaan. Cara hitung `tetap_bulanan`, `per_jam`, `masukan`, `undang_undang`, `absensi`, `per_hari_hadir`, `persen_dasar`; pengguna boleh membuat yang bercara `masukan`, `per_hari_hadir`, `persen_dasar` | `backend/services/hr_pay_components.py:29-35` |
| Isi awal | Gaji Pokok, Tunjangan, Lembur, Komisi (mesin), Insentif (lembar), THR (masukan, khusus proses THR), Rapel, 3 potongan BPJS karyawan, 3 potongan absensi, PPh 21, 5 tanggungan BPJS perusahaan | `hr_pay_components.py:79-121` |
| Penanda komponen | Kena pajak, dasar BPJS, dasar lembur, prorata, akun, jenis proses | `hr_pay_components.py:64-77` |
| Riwayat kompensasi (PY-T2) | Gaji pokok & tunjangan tetap dari riwayat bertanggal; potongan periode; rapel untuk perubahan mundur | `backend/services/hr_compensation_service.py:182-300`; `hr_pay_components.py:11-12,92-94` |
| Aturan (PY-T3) | Pusat Pengaturan: prorata masuk/keluar & perubahan gaji; potongan alpha, cuti tanpa gaji, telat/menit; lembur (sumber, ambang, mode, pengali, pembagi, hari kerja, cara hitung absensi); pembulatan | `backend/services/hr_pay_rules.py:25-39`; `backend/config_catalog_ops.py:653-743,812` |
| PPh 21 | TER, PTKP, pasal 17 **bertanggal**; tabel bawaan belum diverifikasi (K4/PK-46) | `config_catalog_ops.py:581-650` |
| BPJS | Tarif + plafon per PT, **tidak bertanggal** | `config_catalog_ops.py:513-540` (`scopes=G`) |
| Proses | Reguler, THR, susulan; hitung ulang, batal, void + jurnal balik (FY-06 tertutup); dua orang `kontrol.proses_gaji`; bayar gaji + setor BPJS/PPh 21 (PY-T4) | `hr_pay_components.py:39`; `backend/services/hr_payroll_service.py:891,966,1119,1050-1057`; `backend/config_catalog_kontrol.py:67`; `backend/services/hr_remittance_service.py:138-225` |
| Komisi ke gaji | Mesin dipanggil **hanya bila kategori peran = `sales`** (`06-H1`); galat **ditelan** jadi 0; mode per PT | `hr_payroll_service.py:350-351,360-361,322-334` |
| Bawaan ganda | `DEFAULT_HR_SETTINGS` menulis BPJS/PTKP/lembur lalu di-*merge* dengan `system_settings.hr`, padahal kunci `hr.bpjs.*`/`hr.overtime.*` ada (`05-A5-2`) | `backend/services/hr_service.py:23-48,108-119` |


### 4.2 Gap terhadap "komponen, tunjangan, rules based … bisa dikonfigurasi"

| ID | Gap | Bukti | Tingkat |
|---|---|---|---|
| 14-PY-01 | **Aturan bersyarat** belum ada: tunjangan hadir/transport gugur bila alpha ≥ N atau telat > N kali, tunjangan per jabatan/golongan/lokasi, bonus target. Cara hitung hanya tujuh pola tetap | `hr_pay_components.py:30-35,322-340` | Tinggi (inti permintaan) |
| 14-PY-02 | Tarif komponen buatan pengguna **satu angka per PT**, tidak per karyawan/golongan dan **tidak bertanggal** (hitung ulang draf memakai tarif baru) | `hr_pay_components.py:332-336` (`comp["rate"]`); tidak ada riwayat di `update_component` | Sedang |
| 14-PY-03 | **THR otomatis** tidak ada: THR = masukan manual. Rumus masa kerja (≥ 12 bulan = 1 × upah; < 12 bulan = prorata) dan dasar upah (pokok + tunjangan tetap) belum menjadi aturan | `hr_pay_components.py:91`; `hr_payroll_service.py:702-703` | Sedang |
| 14-PY-04 | BPJS (tarif + plafon) tidak bertanggal; menghitung ulang slip lama memakai tarif baru | `config_catalog_ops.py:513-540`; `05` §D (`:136`) | Sedang |
| 14-PY-05 | Potongan **cicilan pinjaman/kasbon karyawan**, kekurangan kas (1-1290), dan PD lewat tenggat tidak ada | tidak ada komponen di `hr_pay_components.py:79-121`; `gl_mapping_registry.py:81` | Sedang |
| 14-PY-06 | Reimbursement lewat slip (bukan kena pajak, Dr 2-1650) tidak ada | §3.2 | Rendah |
| 14-PY-07 | Komisi di gaji bergantung pada kategori peran `sales`, dan galatnya ditelan | `hr_payroll_service.py:350-351,360-361`; `06-H1`; `11` c3-3/7 | Tinggi (sudah di langkah 2b/13) |
| 14-PY-08 | Nilai bawaan HR ditulis di dua tempat | `hr_service.py:23-48`; `05-A5-1/A5-2` | Rendah (langkah 4b) |
| 14-PY-09 | Bonus/insentif tahunan dan pesangon/uang pisah (pemutusan) tanpa jenis proses atau aturan | `hr_pay_components.py:39` (`regular`, `thr`, `susulan`) | Rendah–sedang |
| 14-PY-10 | Tabel PPh 21 bawaan belum diverifikasi (K4) | `DAFTAR…:294` | Tinggi (ditahan berkas pemilik) |

### 4.3 Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| `compute_payslip` (`hr_payroll_service.py:418-605`) | ikut berubah | Penilai aturan dipanggil sesudah absensi, sebelum pajak. Uji: slip tanpa aturan baru identik per rupiah (rekaman slip lama) |
| Komponen & Masukan (layar) | ikut berubah | Editor aturan (syarat + aksi) dengan tanggal berlaku dan pratinjau dampak (`overtime_impact` pola `:1192`) |
| Absensi, cuti, lembur | cukup diverifikasi | Sumber fakta aturan (`hr_pay_rules.hitung_kehadiran`) |
| PPh 21 / bukti potong / rekap pajak | ikut berubah | Bruto pajak = Σ komponen kena pajak (`hr_pay_components.py:76-78`). Uji: komponen aturan mengikuti penanda pajak |
| BPJS & setoran | ikut berubah | Dasar BPJS mengikuti penanda `in_bpjs_base`. Tarif bertanggal (4d) |
| Jurnal gaji & akun per komponen (`:506`) | ikut berubah | Potongan pinjaman → Cr Piutang karyawan (akun kontrol, pemilik buku pembantu = modul pinjaman; P10) |
| Komisi (KB-0…KB-2) | ikut berubah | Slip berkomponen terpisah (c3-7), penerima dari izin/pengaturan (c3-8) |
| Swalayan slip (PY-T5), PDF slip (`hr_payroll_pdf.py`) | cukup diverifikasi | Baris aturan tampil dengan label |
| Riwayat kompensasi (PY-T2) | ikut berubah | Golongan/jabatan sebagai dimensi tarif bertanggal |
| Tutup buku butir `gaji` (`closing_checklist.py:309-323`) | cukup diverifikasi | — |
| Visibilitas nominal (langkah 16, komisi/gaji) | ikut berubah | Nominal aturan masuk kelompok "gaji" |

### 4.4 Usulan (pakai ulang dulu)

- **PY-6a Aturan & tarif bertanggal (M)**:
  - Cara hitung baru **`aturan`** untuk komponen buatan pengguna: **syarat** atas fakta yang sudah ada (hari hadir, alpha,
    menit/kali telat, cuti tanpa gaji, masa kerja, jenis karyawan, golongan/jabatan, lokasi) + satu **aksi** (tambah
    nominal, persen dasar, × hari hadir, nol-kan komponen lain, potong nominal). Penilai deklaratif, tanpa rumus bebas.
  - Tarif komponen = **tabel bertanggal** per PT dengan baris per golongan/jabatan/karyawan (karyawan > golongan > PT).
    BPJS bertanggal (4d) dan satu sumber bawaan HR (4b).
- **PY-6b THR & potongan (M)**:
  - Aturan THR per PT (pengaturan bertanggal): dasar upah (pokok/pokok + tunjangan tetap), ambang masa kerja (1 bulan),
    prorata < 12 bulan, dan tanggal acuan (H-7 hari raya). Tombol "Hitung THR" melahirkan masukan THR yang sudah disahkan
    ke antrean (`hr_pay_inputs.enqueue_input`, `hr_pay_inputs.py:70-104`), sehingga proses THR tetap memakai jalur yang ada.
  - Pinjaman/kasbon: dokumen pinjaman (pokok, cicilan, mulai periode) → potongan `CICILAN` per periode; kekurangan kas
    1-1290 dan PD lewat tenggat bisa masuk jadwal potongan. Komponen "Reimbursement" (dari KK-1).
- **Komisi** tetap di paket komisi (langkah 2b/13): penerima dari izin/pengaturan, galat tidak ditelan.

### 4.5 Catatan jalur uang

- Jurnal gaji tetap satu pintu (`post_run_gl`, `hr_payroll_service.py:1059`), bertanggal akhir periode (P8).
- Potongan cicilan mengkredit **piutang karyawan** (akun kontrol; pemiliknya modul pinjaman, P10); Σ pinjaman terbuka =
  saldo akun diperiksa di tutup buku (pola `uang_muka_cocok`, `closing_checklist.py:204`).
- Aturan bertanggal dipotret di slip (versi + nilai), supaya hitung ulang draf lama tidak berubah diam-diam (Prinsip 2.2,
  `DAFTAR…:108-109`). Void proses gaji membatalkan potongan cicilan periode itu (jadwal kembali); wajib diuji.

### 4.6 Pertanyaan pemilik

- **N15-Q1** Tunjangan apa saja yang dipakai, dan mana yang bersyarat? Contoh: transport/makan per hari hadir, tunjangan
  kehadiran gugur bila telat > 3 kali, tunjangan jabatan tetap.
- **N15-Q2** THR dihitung dari gaji pokok saja, atau pokok + tunjangan tetap? Karyawan < 12 bulan prorata (aturan pemerintah)?
- **N15-Q3** Ada kasbon/pinjaman karyawan yang dicicil dari gaji? Berapa maksimum cicilan per bulan (% gaji)?
- **N15-Q4** Tarif tunjangan berbeda per golongan/jabatan/lokasi, atau per orang?
- **N15-Q5** Bonus tahunan dan uang pisah/pesangon diproses di sistem?
- **N15-Q6** (lama, K4) Berkas tabel PPh 21 terverifikasi.

## 5. Tabel gabungan

| ID paket | Isi | Butir | Ukuran | Bergantung | Pertanyaan penahan |
|---|---|---|---|---|---|
| FIX-14 | "Setoran Modal" hanya arah masuk; kategori keluar "Prive" berakun pemetaan `ekuitas.prive` (14-KK-03) | N8 | S | — | — |
| RB-1 | "Catat dari mutasi" tahap 1: jenis berakun pilihan, ekuitas, pindah dana dari mutasi, kartu meja mutasi keluar, izin `bank_line.book`, pengaturan daftar akun/lampiran/batas | N6 | M | 3b (putus sendiri), 4a/4c (konvensi kunci), 5 (redaktor) | N6-Q1, N6-Q5 |
| RB-2 | Tagihan biaya dari mutasi | N6 | S | VB-2 (langkah 9), F8 (langkah 10) | N6-Q2 |
| TAX-S | Dokumen setor PPN/PPh 23/4(2) | N6 | S | 4d (PPN bertanggal) | N6-Q3 |
| KK-1 | Pengeluaran kas berkategori + reimbursement + chip Kas Kecil | N8, N14 | M | 3b, 4, 5; batas F8 (langkah 10) | N8-Q1/Q2, N14-Q1 |
| BK-1 | Bukti kas BKK/BKM (dokumen pengelompok + PDF registri + penomoran) | N13 | M | 5 (nominal di cetak, M37), KK-1 | N13-Q1/Q2 |
| AT-1 | Kategori aset per PT, metode lengkap, konvensi, ubah estimasi, penyusutan otomatis | N7 | M | 4 (bertanggal) | N7-Q1/Q3/Q4 |
| AT-2 | Aset dari tagihan, lokasi, pelepasan berdokumen, susut bulan lepas | N7 | M | VB-2 (9), showroom lokasi (4e) | N7-Q5 |
| AT-3 | Register fiskal, koreksi fiskal, penurunan nilai, revaluasi | N7 | L | AT-1, TX-T3 | N7-Q2 |
| PY-6a | Aturan bersyarat + tarif bertanggal + BPJS bertanggal + satu sumber bawaan HR | N15 | M | 4b, 4d | N15-Q1/Q4 |
| PY-6b | THR otomatis, pinjaman/cicilan, potongan kekurangan kas & PD, reimbursement lewat slip | N15, N14 | M | PY-6a, KK-1 | N15-Q2/Q3, N14-Q3 |

## 6. Usulan penempatan di urutan 00 §(d)

Syarat 00 §(d) tetap berlaku untuk semua paket ini: Peta dampak, izin tanpa nama peran, konvensi kunci (langkah 4), dan
isian uang terdaftar di redaktor (sesudah langkah 5).

| Sisip di | Paket | Alasan |
|---|---|---|
| Langkah **1** (perbaikan cepat) | FIX-14 | Uang salah bila dipakai hari ini, perbaikannya kecil, tanpa keputusan baru |
| Sesudah langkah **4d** (PPN bertanggal), atau langkah 1 bila pemilik memilih "sekarang" | TAX-S | Menutup 14-RB-04; bila pemilik memilih menunggu, ikut TX-T3 |
| Langkah **4** (fondasi pengaturan), sub 4d | BPJS bertanggal (bagian PY-6a), satu sumber bawaan HR (4b = 14-PY-08) | Sudah tercantum di c7-2/c7-3; dicatat di sini supaya PY-6 tidak membangunnya ulang |
| Sesudah langkah **8** (paket kecil) | **RB-1** dan **AT-1** (boleh sejajar; domain terpisah) | RB-1 butuh 3b ("longgar", "m5") dan redaktor 5. AT-1 hanya butuh pengaturan bertanggal (4). Keduanya tidak menunggu VB |
| Sesudah langkah **10** (uang muka + F8) | **KK-1**, lalu **BK-1**, lalu **RB-2** | KK-1 memakai satu fungsi batas F8/PKK (`09-DP-08`). BK-1 mengelompokkan kas dari KK-1. RB-2 butuh tagihan biaya |
| Sejajar langkah **11** (VB-3 + tutup buku) | Butir tutup buku dari paket ini (reimbursement disetujui belum dibayar, mutasi keluar belum dicatat) | Satu kali menyentuh daftar periksa (alasan baris "Butir tutup buku" 00 §(d)) |
| Sebelum langkah **14** (showroom) | KK-1 dan BK-1 wajib selesai | Showroom butuh belanja kecil (M16) dan bukti kas kasir |
| Sesudah langkah **9** + 4e | **AT-2** | Aset dari tagihan memakai VB-2; lokasi aset memakai lingkup lokasi |
| Sesudah langkah **13** (komisi KB-1/KB-2) | **PY-6a**, lalu **PY-6b** | Slip berkomponen dari komisi (c3-7) dan penerima komisi dari izin (c3-8) mendahului editor aturan gaji, supaya slip tidak dirombak dua kali |
| Bersama **TX-T3** (ditahan H8) | **AT-3** | Fiskal satu paket pajak |

## 7. Pertanyaan pemilik teratas (usul dimasukkan ke daftar keputusan sebagai lanjutan N)

1. **N6-Q3** Setor PPN/PPh 23/PPh 4(2) dibuatkan dokumen sekarang (menutup 14-RB-04), atau menunggu TX-T3?
2. **N6-Q1/Q2** Beban dari mutasi: batas orang kedua = PKK? Di atas F8 wajib lewat tagihan biaya?
3. **N13-Q1/Q2** BKK/BKM per transaksi (bawaan) atau digabung? Format nomor? Bank juga atau hanya tunai?
4. **N14-Q1** Reimbursement dibayar Finance, lewat slip gaji, atau keduanya?
5. **N7-Q1/Q2/Q4** Metode penyusutan akuntan; buku fiskal di sistem; penyusutan otomatis tiap tanggal 1?
6. **N15-Q1/Q2/Q3 (+N14-Q3)** Tunjangan bersyarat, dasar THR, kasbon/kekurangan kas/PD lewat tenggat dipotong dari gaji?
