# ERP Kain Nusantara (KNHOST) — PRD ringkas
Repo: github.com/pandeyoga/KNHOST (main). Stack: FastAPI + MongoDB + React (bundle statis, rebuild `bash scripts/rebuild_frontend.sh`).
Paket plan: docs/development/gelombang-lanjutan-pasca-p05-2026-10-16 (BACKLOG.json = SSOT, validator `scripts/validate_package.py`).

## Original problem statement (2026-10-19E)
"saya ingin anda lanjutkan development dari repo ini https://github.com/pandeyoga/KNHOST sebelumnya development berhenti disini [handoff sesi D: keputusan CUT-01 & GL-01 dicatat] ... di setiap akhir fasenya commit dan push ke github, jalankan scrip yang sudah ada" + jawaban owner: CUT-02 bisa dikonfigurasi default MD; CUT-03 BS bukan ROLL, KG atau yard menyesuaikan; CUT-04 setelah QC; CUT-05 surat jalan baru dengan referensi SJ dan SO original; GL-02 pakai yang sudah ada; GL-03 ketika awal pengiriman; GL-04 dipilih finance, semua tipe pembayaran; GL-05 customer ambil sendiri / armada KN (free atau customer bayar + nominal) / pihak ketiga (ditanggung KN atau customer bayar sendiri); GL-06 bisa dikonfigurasi; GL-07 bisa dipilih ketika mengirim; GL-08 finance, tanpa persetujuan kedua, hanya jurnal baru. ACC-KP-01: Sales boleh lihat saja.

## Architecture
FastAPI routers/services, MongoDB `test_database`, React feature folders, static FE bundle. Personas: admin, manager, sales, sales_admin, md, md_quality, warehouse, finance, driver.
GL-01: registri `services/gl_mapping_registry.py` (54 kebutuhan) → koleksi `gl_account_mappings` (+`gl_account_mapping_history`) → resolver `gl_mapping_service` (PT → global → bawaan); `_insert_entry` meng-remap baris jurnal otomatis; pembaca saldo memakai `known_codes`.

## Core requirements (static)
- Semua akun posting otomatis dapat dikonfigurasi per modul, Global/PT, alasan wajib, riwayat, berlaku ke jurnal baru.
- Ongkir retur dijurnal sesuai cara kirim & penanggung; cutloss memecah roll fisik dengan pilihan BS/Dibuang.

## Implemented
- 2026-10-19 (sesi B/C/D): lihat evidence/HANDOFF_SESI_2026-10-19B/C/D.md.
- 2026-10-19 (sesi E): Fase A registri+resolver+API Pemetaan Akun; Fase B UI `?view=gl-account-mappings` (Pengaturan → Keuangan); Fase C pembaca saldo (suspense, piutang denda, uang muka, selisih bayar, persediaan, AR aging) memakai akun pemetaan; Fase D jurnal ongkir retur (cara kirim, akun bayar Finance, PT pembeban, PPN via `returns.logistics_vat_enabled`, jurnal balik saat ubah/tolak); Fase E pemecahan roll cutloss (posisi cacat, BS/Dibuang oleh peran `returns.cutloss_treatment_roles`, pratinjau, SJ potongan baik merujuk SJ & SO asal); Fase F uji (iteration_244: 100%), ACC-KP-01, filter `?stage=` produk, judul/qty kartu tugas gudang Meja Saya. Detail: evidence/HANDOFF_SESI_2026-10-19E.md.

- 2026-11-13/14 (blueprint `docs/blueprint/`, laporan `docs/reviews/2026-11-13/hasil/`): PK-01 garis dasar gate + 256 temuan di tracker; PK-02 kerangka uji `backend/tests_mem/` (database tiruan); PK-05 bayar hutang lewat satu pintu niat bayar (`ap_payment_intents`): periksa tanpa tulis → niat → faktur → kas (rekening wajib, milik PT tagihan) → dokumen kontrabon berversi → jurnal tahan-gagal; kunci idempotensi pada bayar faktur/kontrabon; niat menggantung bisa dilanjutkan/dibatalkan dari form. PR-T9: izin peran bawaan tidak lagi ditimpa saat server start (cabut/atur ulang lama jadi migrasi sekali-jalan tercatat di `permission_settings.migrations_applied`); peran kustom ikut izin baru peran dasarnya bila modulnya belum diubah, selain itu tombol "Ikuti peran dasar". KF-T1: Pusat Pengaturan — ubah = izin kunci (`settings.manage`, `inventory/goods_receipt/makloon.configure`, `rnd.manage`, …; tanpa jalur nama peran), baca = `settings.view` atau yang boleh mengubah kunci itu; `GET /api/settings/effective` tanpa `settings.view` hanya memuat kunci `sensitif_baca=False`.
- AG-T2 (2026-11-14): **Asisten Keuangan** di Tanya KN — mode "Keuangan" (izin `ai_finance.view` + sakelar per akun `users.ai_finance.enabled` yang dinyalakan pemegang `ai.configure`, K-45). 22 alat baca `fin_*` (`services/ai_finance_tools.py`) memanggil endpoint layar lewat pintu aplikasi sendiri (`services/ai_self_api.py`, sesi & PT permintaan, baca-saja) sehingga angka dan hak akses = layar; jawaban tidak dialirkan: pemeriksa angka sebagai penghalang (satu putaran ulang, lalu kalimat baku); bagian Sumber (PT, periode, catatan, "Buka di layar") disusun server; nama pihak disamarkan ke penyedia model (`services/ai_privacy.py`, pengaturan `ai.samarkan_nama` per PT, K-43), gaji selalu dibuang; alat tindakan ditolak sesudah alat teks bebas pada giliran yang sama. Set evaluasi 60 pertanyaan `tools/ai_eval/questions_keuangan_v1.json` (`run_eval.py --set keuangan`). Serah-terima (b): laporan asisten `income_statement`/`cash_position`/`cashflow_forecast` membaca endpoint layarnya (gerbang nama peran dicabut), izin metrik piutang/uang masuk/hutang/pendapatan diakui = izin layarnya (Sales, Admin Sales, MD, Admin Gudang tidak lagi melihat piutang lewat asisten), penyamaran nama juga di mode umum dan narasi templat.
- 2026-11-14 PM-T3 (PM-02, PM-04; K-20, K-34, K-35 — kwitansi ber-rekening, terverifikasi bank): kwitansi menyimpan
  **rekening penerima** + potretnya (`account_id`, `account_snapshot`), cara bayar kanonik (`payment_method_code`), **No.
  referensi**, jatuh tempo giro, tautan bukti, dan tanda **Tidak sesuai instruksi** (`instruction_mismatch`, catatan alasan
  wajib ≥ 5 huruf bila rekening ≠ rekening tujuan pesanan yang dialokasi). PERIKSA sebelum tulisan
  (`ar_receipt_service.periksa_uang_masuk`): rekening = dikirim → rekening tujuan pesanan → bawaan PT untuk cara bayar
  (PM-T1) → rekening tunggal (PK-20) → 409; rekening PT lain 400; bukan penerimaan / tidak melayani cara bayar 400;
  referensi wajib bila `payment.wajib_nomor_referensi` (bawaan mati) menyala. Kas kwitansi lewat `create_cash` ke rekening
  itu, ber-`counterparty_name` + keterangan memuat referensi & kode bayar; `_cash_routing` dihapus. Status
  **Terverifikasi bank** (`bank_verified*`, `bank_line_ids`) diisi rekonsiliasi saat kas cocok penuh dan dicabut saat
  dilepas; kwitansi terverifikasi (atau sebagian cocok) tidak bisa dibatalkan (409). Rekonsiliasi: impor menyimpan
  `pay_code_hits` (kode bayar PM-T2 milik PT mutasi); skor — kode menunjuk pesanan kwitansi → nominal sama minimal ambang
  otomatis, nominal beda usulan saja ("Kode bayar cocok, nominal berbeda Rp …"); kandidat hanya kas rekening mutasi (kas
  lama tanpa rekening hanya di rekening tunggal PT-nya). Daftar `GET /api/ar-receipts?bank_verified=&older_than_days=&method=`
  (batas `payment.hari_wajar_verifikasi_bank`, bawaan 3 hari; tunai & titipan tidak pernah "belum terverifikasi"). Pagar
  kirim: `finance.tahan_kirim_dasar_bayar` = tercatat (bawaan) | terverifikasi. Layar: form kwitansi (desktop & HP)
  Rekening penerima / No. referensi / Jatuh tempo giro / Bukti (tautan) / peringatan instruksi + konfirmasi nominal · PT ·
  rekening; Riwayat Pembayaran kolom Rekening & No. referensi, lencana Tercatat · Terverifikasi bank · Tunai · Dianulir,
  saringan "Belum terverifikasi lebih dari N hari"; Rekonsiliasi Bank lencana "Kode bayar {kode}" + **Catat kwitansi dari
  mutasi ini** (form terisi, lalu mutasi ditautkan); cetakan kwitansi baru memuat Cara bayar, Rekening, No. referensi. Kas
  kwitansi lama tanpa rekening: `scripts/backfill_receipt_accounts.py` (bawaan lapor; `--terapkan` = H3).
- 2026-11-15 MN-T2 (K-18, K-46 — penyatuan layar keuangan): lima tempat menjadi satu layar masing-masing.
  **Kas & Bank › Kas Kecil** = satu daftar bertahap dari `GET /api/petty-cash/worklist?stage&q&page&page_size`
  (`cash_advance.view` atau `cash_settlement.view`; satu baris per PD + LPJ-nya; tahap turunan Diajukan · Dicairkan ·
  Dipertanggungjawabkan · Selesai, `stage_counts`; `settlement.reimburse_due` hanya bagi pemegang `cash_settlement.view`;
  cakupan PT = kueri daftar PD/LPJ yang sama, `cash_advance_query`/`settlement_query`); panel PD + LPJ dalam satu pop-up,
  Ajukan dana · Pertanggungjawabkan · Bayar per baris. **Piutang › Titipan & Saldo Kredit** = satu tabel per pelanggan
  (uang muka pesanan belum dikirim · deposit tanpa PT · saldo kredit per PT berriwayat · jumlah · umur tertua; sumber tidak
  digabung, D1), aksi Pakai saldo / Sesuaikan / Balik per PT (mati di Semua PT). **Tutup Buku** + seksi lipat Persediaan
  vs buku besar & Akun sementara (tab Jurnal & Buku Besar tinggal 3; preset lama dialihkan); tautan daftar periksa
  `suspense_nol`/`stok_cocok` = `{view: "closing", preset: {seksi}}`. **Beranda Keuangan › Perlu Tindakan** = satu daftar
  berkelompok menurut izin modul sumber (Meja Finance, papan hutang `/home/finance`, posting gagal); Beranda Admin &
  Dasbor Manajer: satu kartu Keuangan (Kas & bank, Piutang lewat jatuh tempo, Hutang belum dibayar — `/finance/tower`);
  lencana posting gagal di entri Tutup Buku. Layar daftar lama dihapus (`CashAdvancesView`, `SettlementsView`,
  `ReimbursePayablesView`, `AdvanceReportView`, `StoreCreditView`); id lama = alias + rute cadangan ke layar baru.
- 2026-11-15 PM-T4 (PM-06; K-36 — tunai yang diterima sales dicatat sebagai **titipan** sampai disetor): pengaturan per PT
  `pembayaran.sales_terima_tunai` = `kas_langsung` (bawaan, perilaku lama) · `titipan` · `dilarang` (403), batas titipan
  per orang `pembayaran.titipan_batas_nominal` (0 = tanpa batas, 409 bila terlewati) dan tenggat setor
  `pembayaran.titipan_tenggat_setor_hari` (0 = tanpa tenggat, hanya menandai). Berlaku untuk kwitansi tunai yang dicatat
  bukan pemegang `cash.create`; pemegang kas selalu kas langsung. Kwitansi titipan: piutang turun seperti biasa, TANPA kas,
  satu `cash_holdings` (`TTP-`) + jurnal Dr 1-1280 Piutang titipan karyawan / Cr sisi kredit kwitansi biasa
  (`gl_service.post_cash_holding`). Setoran `cash_deposits` (`STT-`): sales mengajukan (tertua dulu), kasir/Finance
  (`cash_holding.approve`, bukan pemegangnya) menerima ke rekening kas/bank → satu kas `ref_type: cash_deposit` (Dr kas /
  Cr 1-1280) lewat `create_cash`; tolak/batal tidak mengubah titipan. Batal kwitansi titipan: belum disetor → titipan batal
  + jurnal pembalik; sudah disetor/diajukan → 409. Panel Posting Gagal jenis `cash_holding` dan `cash_deposit`; invarian
  INV-TTP-01. Izin `cash_holding.view/create/approve`. Layar: tab **Keuangan › Kas & Bank › Titipan Sales**, kartu HP
  **Titipan Saya** (Setor), teks bantu titipan di form kwitansi, lencana "Titipan sales" di Riwayat Pembayaran. Menyalakan
  `titipan`/`dilarang` untuk PT nyata = keputusan pemilik (H5).
- 2026-11-14 PK-23 (FY-01, FY-03, FY-04, FY-05, FY-20 — aset tetap): **perolehan** = PERIKSA (akun aset tetap aktif PT,
  sumber dana, periode) → aset `pending` (id dari kunci idempotensi) → kas keluar lewat `cash_ledger.create_cash`
  (sumber kas, ber-rekening, `ref_type="fixed_asset"`) → jurnal `post_durable`. **Sumber dana wajib** (`funding_source`:
  kas · hutang · saldo_awal; `antar_pt` hanya dari pindah aset); akun kredit diturunkan, tidak diterima dari klien;
  hutang/saldo awal memakai dua kunci Pemetaan Akun baru `aset.sumber_hutang` / `aset.sumber_saldo_awal` (`remap=False`,
  `required=False`, hidup sesudah pemetaannya disimpan — H4). Aset `transferred`/`transferring`/`disposing`/belum berjurnal
  tidak bisa diubah, disusutkan, dilepas, atau dipindah. **Penyusutan**: bulan terakhir umur mengambil seluruh sisa; entri
  lahir `pending`, register diperbarui sesudah jurnal terbit; gagal → `failed[]` di jawaban + jenis Posting Gagal
  `asset_depreciation`. **Pelepasan** berklaim (`disposing`), jurnal gagal → status kembali + 409. **Pindah antar-PT**
  (`services/fixed_asset_transfer_service.py`): periksa periode & jurnal dua PT → klaim `transferring` + `transfer.intent`
  → aset pengganti `{id}_tr` → jurnal kembar `twin_journal.post_twin` (sisi boleh berkunci sendiri: `TwinSide.source_type`
  / `source_id`) → `transferred`; ulang meneruskan niat. **Bayar pindah**: pelaku wajib berwenang di PT pembayar (403),
  klaim `settle_status none → settling → settled`, kas kembar PK-20 + jurnal kembar PK-06. Layar: form Sumber Dana +
  Rekening; daftar `data-table head-wrap` bertoken, tombol mati beralasan tertulis, KPI tidak memotong angka.
- AG-T3 (2026-11-14): **Kartu tindakan asisten golongan A dan B lewat pintu aplikasi** (Asisten Keuangan, Tanya KN, K-44, K-45). Alat model `prepare_action` (mode Keuangan; tunduk aturan alat teks bebas; tidak ada alat untuk menyetujui) menyiapkan kartu `pending` lewat `services/ai_cards.py` — rencana "Hal · Sekarang · Sesudah" dan sidik potret data dibaca lewat GET baca-saja. Golongan A: catat tindak lanjut penagihan, janji bayar (tanggal wajib), tandai sudah diingatkan. Golongan B (izin `ai_finance.create` + sakelar akun `users.ai_finance.classes = ["B"]` + pengaturan PT `ai.tindakan_uang_masuk`, bawaan mati — H5): kwitansi piutang beserta alokasi (alasan + ketik ulang nominal), cocokkan mutasi bank, alokasikan titipan bank, ulang jurnal yang gagal. Disetujui di kartu (percakapan atau tab baru **Tindakan**): PT kartu = PT aktif, batas harian `ai.tindakan_maks_per_hari` (0 = tanpa batas), klaim atomik, sidik dibaca ulang (berubah → gagal "Data sudah berubah…"), lalu SATU panggilan ke endpoint layar dengan izin pengguna, `Idempotency-Key` = id kartu, dan header `X-Asisten-Kartu` (dokumen hasil ber-`ai_card_id`; header diabaikan bila kartu tidak `running` milik sesi). Satu kartu menunggu per percakapan (indeks unik `uq_pending_session`; kartu baru menggantikan yang lama). Tombol "Tanya soal layar ini" di rincian jurnal, rincian piutang pelanggan, baris mutasi bank, dan Tutup Buku (izin `ai_finance.view`). Lampiran bukti belum dibuka (belum ada endpoint). Serah-terima (b): draf PO kartu lama dijalankan lewat endpoint layar `POST /api/purchase-orders` (pintu aplikasi sendiri, kunci `<id kartu>:<urutan>` per PO, hasil sebagian tetap tercatat); pengingat ke sales tetap notifikasi langsung (satu-satunya pengecualian: tidak ada endpoint layarnya).
- AG-T5 (2026-11-15): **Kartu tindakan asisten uang keluar, orang kedua, daftar larangan** (Asisten Keuangan, K-17, K-44). Golongan C — bayar tagihan pemasok, bayar kontrabon, kas manual — lewat pintu layar yang sama (`POST /api/vendor-bills/{id}/pay`, `/api/contra-bons/{id}/pay`, `/api/cash-transactions`), selalu dengan alasan + ketik ulang nominal; rekening sumber hanya rekening aktif PT kartu. Butuh izin `ai_finance.pay` (bawaan Admin, Manajer, Finance), golongan akun `C` (Akun & Akses: "Baca saja · Uang masuk · Uang masuk, uang keluar, dan jurnal"), dan pengaturan PT `ai.tindakan_uang_keluar` (bawaan mati — H5). Kontrol dua orang `kontrol.asisten_uang_keluar.min_orang` / `.batas_nominal` (bawaan satu orang): bila berlaku, kartu yang disetujui pembuat menjadi "Menunggu orang kedua" (notifikasi ke pemegang `ai_finance.approve` di PT itu) dan baru dijalankan saat orang kedua menyetujuinya di Tanya KN › Tindakan › Menunggu orang lain — dengan sesi orang kedua, yang wajib memegang izin pintunya; pembuat tidak bisa menjadi orang kedua. Dokumen hasil ber-`ai_card_id` (kas, niat bayar, catatan bayar tagihan/kontrabon). Daftar larangan di kode (`services/ai_card_rules.py`): tutup buku, buka periode, bagan & pemetaan akun, penyesuaian persediaan/akun sementara, kredit, denda, konsolidasi, pengguna/peran/izin, pengaturan, asisten sendiri, dan hapus data — ditolak di pintu tulis asisten (semua golongan, juga draf PO lama), saat modul dimuat, dan saat kartu disiapkan. Serah-terima (b): kartu **jurnal manual** (`POST /api/gl/journal`; total debit = kredit dihitung di kartu, akun dari pengguna dan diperiksa pintu — akun kontrol ditolak PK-36; pintu yang menuntut dua orang menjawab "Usulan jurnal menunggu persetujuan di layar Jurnal") dan **balik jurnal** (ketik ulang nomor jurnal), izin `ai_finance.post` (Admin, Manajer); jurnal hasil ber-`ai_card_id`; Pusat Persetujuan mendapat baris "Tindakan asisten menunggu orang kedua" yang membuka Tanya KN › Tindakan › Menunggu orang lain.
- AG-T4 (2026-11-14): **Paket tutup buku** dan **ringkasan pagi keuangan** (Asisten Keuangan, Tanya KN). Tab Laporan › grup Keuangan: kartu "Paket tutup buku" (12 bulan yang sudah berakhir, satu PT; "Semua PT" ditolak) → `POST /api/ai/finance/closing-pack` menyusun 12 lembar (Ringkasan, Laba-Rugi, Neraca, Arus Kas, Umur Piutang, Umur Hutang, Pencocokan buku besar vs buku pembantu, Antar-PT, Kas & Bank, Posting Gagal, Jurnal Manual, Status Periode) dari endpoint layar lewat pintu baca-saja (`services/ai_finance_reports.py`) — lembar tanpa izin ditulis "Tidak disertakan"; selisih dihitung kode; akun kontrol dari Pemetaan Akun (tidak ditebak); ringkasan otomatis dari angka server, tulisan ulang model hanya bila lolos pemeriksa angka; unduh `tutup-buku-{kode PT}-{bulan}.xlsx`. Tab Jadwal: "Jadwalkan ringkasan pagi keuangan" (`ai_schedules.kind = finance_morning`, harian per PT): piutang & hutang jatuh tempo hari itu, uang masuk belum cocok dengan bank, posting gagal, selisih rekonsiliasi (plafon pelanggan: belum tersedia) → notifikasi; izin & sakelar pemilik diperiksa tiap kali jalan, sesi sementara selalu ditutup, hanya GET.
- 2026-11-14 PK-32 (FX-12, FX-13, FX-14, FX-15 — satu pembuat nota kredit/debit): semua `credit_notes` lahir lewat `services/credit_note_service.py` (`issue` → `settle`; `void`): batas total nota kredit per pesanan (Σ ≤ nilai tagihan, 409, di bawah kunci pesanan), status seragam `pending_finance · issued · posted · void` (`offset` lama = posted), penanda langkah `effects` + jurnal lewat `post_durable` (gagal → `issued` + Posting Gagal jenis Nota Kredit, ulang meneruskan). Nota retur (per barang & per roll) memakai **harga efektif** (`amendment_service.effective_order`: harga asal + koreksi nota yang sudah terbit). Nota amandemen/batal item hanya membalik **pendapatan yang sudah diakui** (porsi terkirim; sisanya tertangguh dan diakui surat jalan berikutnya lewat `gl_service.order_effective_totals`); kelebihan bayar tetap uang muka. **Nota debit** kenaikan harga (K-14) langsung menjadi tagihan tambahan `sales_orders.extra_billing_lines[]` (jatuh tempo = tanggal nota + termin) dan dijurnal `amendment_debit_note` untuk bagian yang terkirim; nilai tagihan = grand total + tagihan tambahan dibaca satu fungsi (`customer_service._order_grand_total`) di alokasi, umur piutang, status bayar, dan layar (bagian "Tagihan tambahan" di rincian pesanan). Nota debit lama `awaiting_billing_rule` → `scripts/migrasi_pk32_nota_debit_menunggu.py` (H3).
- 2026-11-15 PY-T5 (penggajian, K-37 — swalayan karyawan): **slip gaji di Profil Saya hanya setelah gaji dibayar**.
  Satu penentu `services/hr_payslip_self.py:slip_visible_to_owner` — status slip dan prosesnya termasuk daftar pengaturan
  PT slip itu `hr.slip_swalayan_sejak` ("Slip terlihat karyawan sejak": bawaan **Setelah gaji dibayar** = `paid`; "Sejak
  penggajian disahkan" = perilaku lama `approved`/`posted`/`paid`); draf, menunggu pengesahan, dibatalkan, sedang
  dianulir, dianulir selalu tertutup bagi pemiliknya. `GET /api/hr/payslips/me?year=&period=` → `{employee,
  visible_since, year, years, payslips}` (isian slip sendiri saja: nomor, periode, jenis proses, tanggal bayar, bruto,
  bersih, PPh 21, komponen, rekening). `GET /api/hr/payslips/{id}` dan `…/pdf`: pemilik tanpa akses melihat SDM → 404
  "Slip gaji ini belum terbit." untuk slip yang belum terbit; pemegang akses melihat SDM tidak berubah; slip orang lain
  tetap 403. Kartu **Slip Gaji Saya** (selebar halaman, di bawah kartu absen/cuti/KPI): ringkasan slip terakhir, riwayat
  per tahun (pilihan tahun), rincian komponen Pendapatan · Potongan · Gaji bersih per baris, PDF per baris; keadaan
  memuat, galat (dengan Coba lagi), dan kosong ("Slip muncul setelah gaji dibayar.") dibedakan.
- 2026-11-15 PY-T4 (PY-11 — penggajian, K-41, K-34): **bayar gaji dari rekening berperuntukan Gaji dengan daftar transfer
  per karyawan; Finance membayar dan menyetor**. Tab SDM › Penggajian › **Setoran & Pajak** (dulu Setoran Kewajiban):
  "Gaji siap dibayar" (antrean proses Diposting, `GET /api/hr/payroll/pay-queue`), pop-up **Bayar gaji** (rekening hanya
  yang ditandai Gaji — `GET …/pay-accounts`; tanggal bayar, bawaan hari ini dan tidak sebelum tanggal jurnal gaji;
  konfirmasi menyebut nominal, rekening, PT), **Daftar transfer** (diturunkan dari slip, Σ = gaji bersih; tunai bila
  tanpa rekening; "Unduh Excel" `transfer-gaji-<nomor>.xlsx`, pengunduhan tercatat di jejak audit tanpa nominal), setoran
  BPJS & PPh 21 dengan rekap setahun 12 masa per jenis dan tombol **Batalkan** setoran (`payroll.void`, alasan wajib;
  kas setoran dibalik bertanggal setor), tautan Rekap PPh 21 di Pusat Pajak. Bayar = satu kas keluar lewat pembuat kas
  (`ref_type="payroll_run"`, id kas tetap dari id proses) yang menjurnal Dr hutang gaji (pemetaan `sdm.hutang_gaji`) /
  Cr kas rekening itu bertanggal bayar; kode akun dari isi permintaan tidak dibaca lagi (`gl_service.pay_payroll_run`
  dihapus). Jurnal gagal → proses tetap Diposting, kas tampil di Posting Gagal; ulang (Bayar lagi atau dari panel)
  memakai kas dan jurnal yang sama. Finance bawaan mendapat `payroll.pay` (tanpa `hr.view`: tidak membuka karyawan, slip
  rinci, komponen; izin `payroll.*` saja tidak membuka menu SDM lain — `view_actions`); peran "HR" = peran kustom
  buatan Admin (modul SDM & Penggajian tanpa sahkan/posting/anulir/bayar).
  Rincian Proses Gaji: "Dibayar {tanggal} dari {rekening}" + Daftar transfer + Lihat jurnal. Layanan
  `services/hr_payroll_pay.py`; layar `features/hr/PayrollPayPanel.jsx`, `features/hr/TransferListPanel.jsx`.
- 2026-11-15 PY-T3 (PY-04, PY-07, PY-08, PY-12 — penggajian, K-38, K-39): **aturan hitung gaji dari Pengaturan per PT**
  (`services/hr_pay_rules.py:rules` satu-satunya pembaca; kalender kerja `services/hr_work_calendar.py`). Lembur: "Lembur
  dibayar berdasarkan" (`hr.overtime.sumber`, bawaan **pengajuan yang disetujui saja** — K-39; pilihan absensi = cara
  lama + "Lembur absensi minimal"), cara pengali bertingkat/flat, hari kerja seminggu 5/6, menit lembur absensi
  dari jam kerja lebih / lewat jam pulang; upah sejam = Σ komponen bertanda Dasar lembur; dasar BPJS = Σ komponen
  bertanda Dasar BPJS; simulator lembur memakai fungsi mesin; tautan "Lihat dampaknya" (`GET
  /api/hr/payroll/overtime-impact`). Tab baru **Pengaturan › SDM › Kalender Libur** (`hr_holidays`, tanpa isi awal).
  Kartu karyawan: **Saldo awal pajak {tahun}** (`hr_tax_opening_balances`) — ikut hitung ulang pajak masa terakhir.
  Prorata masuk/keluar (hari kalender / hari kerja), potongan tidak hadir / cuti tanpa gaji / terlambat (komponen bawaan
  `POT_ALPHA`, `POT_CUTI_TG`, `POT_TELAT`, mengurangi beban gaji & bruto pajak), pembulatan rupiah penuh — semua
  bawaan mati. Perbaikan: karyawan yang masuk sesudah akhir periode tidak ikut proses; baris Lembur & Komisi kembali
  masuk slip reguler (hilang sejak PY-T2).
- 2026-11-15 PY-T2 (PY-09 — penggajian, K-37, K-38): gaji pokok, komponen tetap (tunjangan), dan PT karyawan menjadi
  **riwayat bertanggal berlaku** yang diajukan lalu disahkan (`hr_compensation_history`, `hr_employee_assignments`;
  mengusulkan = `hr.update`, mengesahkan = `payroll.approve`, melihat = `hr.view_pii`). Master karyawan = nilai turunan
  baris yang berlaku hari ini (tugas terjadwal harian 00.10 + saat pengesahan; invarian INV-PY-2); `PATCH` master menolak
  gaji/tunjangan/PT, karyawan baru langsung mendapat baris pertama. Proses gaji membaca nilai yang berlaku pada periodenya
  dan memilih karyawan menurut penugasan PT; pengaturan **"Gaji berubah di tengah bulan"** (`hr.prorata_perubahan_gaji`,
  bawaan tanpa prorata = nilai akhir bulan; pilihan prorata hari kalender — karyawan pindah PT dibayar kedua PT). Hitung
  ulang PPh 21 tahunan per PT. Kenaikan berlaku mundur ke bulan yang sudah diposting → masukan **Rapel** (komponen bawaan
  baru) menunggu disahkan. Kartu karyawan: bagian **Riwayat Kompensasi** dan **Penugasan PT**; form ubah karyawan
  menampilkan gaji/tunjangan/PT hanya-baca. Data lama: `scripts/migrate_hr_compensation_py_t2.py` (bawaan baca-saja).
- 2026-11-14 PY-T1 (PY-01, PY-02, PY-13, PY-14 — penggajian, K-37, K-40): slip gaji = **daftar komponen per PT**
  (`hr_pay_components`: isi awal 14 komponen bawaan per PT; komponen masukan buatan pengguna, potongan wajib berakun) dan
  **antrean masukan** berstatus (`hr_pay_inputs`: isian manual → disahkan → terpakai / dibatalkan; kunci sumber unik untuk
  modul lain). Kolom lama slip diturunkan dari komponen (jurnal, PDF, ekspor, rekap pajak angkanya sama untuk komponen
  bawaan). **Jenis proses** Reguler · THR · Susulan (satu reguler hidup per PT per periode — indeks unik `active_key`);
  PPh 21 gabungan bulan (slip terdahulu bulan itu dikurangkan). Jurnal gaji dari komponen (potongan lain → Cr akun
  komponennya); PDF satu baris per komponen. Tab baru **Komponen & Masukan**; tab Slip Gaji diganti panel "Cari slip" di
  Proses Gaji (alias `hr-payslips`); ubah jam absen menghitung ulang lembur. Proses lama: `scripts/migrasi_pyt1_proses_gaji.py`.
- 2026-11-14 PK-22 (FY-02, FY-06, FY-07, FY-08, FY-09 — penggajian): jurnal gaji, penyusutan, dan akrual insentif
  bertanggal hari terakhir periodenya (pengaturan `gl.tanggal_jurnal_periodik` per PT, bawaan akhir periode; LPJ kas kecil
  = tanggal pengeluaran terakhir); periode yang belum dimulai ditolak; penyusutan menolak periode yang melompat. Proses
  gaji draf bisa **dihitung ulang** (slip diperbarui di tempat), yang belum diposting **dibatalkan**, yang sudah
  diposting **dianulir** (jurnal dibalik); proses batal/anulir tidak menghalangi proses baru. Kunci jurnal gaji = id
  proses; posting lewat `post_durable` (gagal tampil di Posting Gagal jenis Penggajian), akrual komisi diambil dari slip
  dan galatnya menggagalkan posting. Bayar gaji hanya dari akun pemetaan kas besar/kas kecil. Tab baru **Setoran
  Kewajiban** (hutang BPJS & PPh 21 per masa, Catat Setoran → kas keluar + jurnal; koleksi `hr_statutory_remittances`).
  Lima izin `payroll.create/approve/post/void/pay` (Admin, Manajer; peran yang memegang `hr.manage_payroll` diberi sekali
  lewat migrasi `pk22:izin-penggajian`). Tarif PPh 21 tetap dari PK-46 (H4).
- 2026-11-15 MN-T3 (K-17, K-18, K-34, K-46 — satu form pembayaran, kartu pelanggan, kartu pemasok, telusur angka):
  **form "Terima pembayaran pelanggan"** (`features/finance/payments/ReceivePaymentModal.jsx`, pengganti
  `crm/ARReceiptModal.jsx`; tanpa pelanggan → langkah Pilih pelanggan; `bankLineId` → kas kwitansi ditautkan ke mutasi)
  dari Perlu Tindakan, Piutang › Saldo & Umur (tombol baris) & Penagihan, kartu pelanggan, detail pesanan (panel bayar),
  gerbang kirim, Rekonsiliasi ("Catat sebagai kwitansi" di tiap mutasi masuk), HP sales; **form "Bayar pemasok"**
  (`PaySupplierModal.jsx`; tagihan & kontrabon, pintu PK-05) dari detail tagihan, daftar tagihan, detail kontrabon,
  Rekonsiliasi ("Bayar pemasok" → `bank/ReconPayablePicker.jsx`), kartu pemasok; form bayar lama di detail tagihan,
  `contrabon/PayModal.jsx` dan `bank/ReconContraBonModal.jsx` dihapus. **Kartu pelanggan/pemasok** (`Customer360Panel`/
  `Supplier360Panel` varian "card", dibuka `useAppNav().openCustomerCard/openSupplierCard` dari nama di Piutang,
  Perlu Tindakan, detail pesanan, Hutang › Tagihan & Kontrabon, detail PO): `GET /customers/{id}/360` + `sections_allowed`
  (angka kredit/piutang `null` tanpa izinnya, K-18); `GET /suppliers/{id}/360` + `payables`, `bills`, `contra_bons`,
  `payments`, `landed_costs`, `sections_allowed` (`services/party_card.py`; saldo hutang dari satu pembaca
  `vendor_bill_service.open_payables`); saringan baru `GET /vendor-bills?supplier_id`, `GET /finance-cases?customer_id`.
  **Telusur** (`features/finance/traceLedger.jsx`): Neraca Saldo (per tanggal) · Arus Kas · Perubahan Ekuitas · realisasi
  Anggaran → buku besar akun (preset PK-43); Konsolidasi → Laporan Keuangan PT itu / "Pindah ke … untuk menelusuri";
  Semua PT → "Pilih satu PT untuk menelusuri angka ini.". Tanpa endpoint tulis baru, koleksi atau izin baru.
- 2026-11-15 CR-T5 (CR-08, K-31 — daftar kerja "Kredit & Plafon", janji bayar, rekening koran pelanggan): tab
  Keuangan › Piutang › **Kredit & Plafon** (`CreditDeskView.jsx`, syarat tampil `credit_profile.view`, id menu pindah ke
  modul `ar`) = enam antrean berjumlah (`services/credit_desk_service.py`, `GET /api/credit-desk?queue=` +
  `/summary`): menunggu keputusan (izin kredit + pengajuan profil, tertua dulu, Setujui/Tolak menurut izin), ditahan
  (`credit_hold` + penolakan gerbang CR-T3 bila ada), jatuh tempo (baris jadwal ≤ hari ini + 3 per pelanggan; Salin
  pengingat, Catat janji bayar), janji bayar (status dihitung saat dibaca: menunggu · ditepati · ingkar), kaji ulang
  (plafon khusus / bebas denda berakhir ≤ 14 hari), denda draf (+ tanda jadwal tagihan void, usul CR-T4); cakupan PT +
  cakupan pelanggan peran; "Semua PT" = gabungan hanya-baca. Janji bayar: `collection_followups.promise_date` +
  `promise_amount` wajib untuk "Dijanjikan bayar". **Rekening koran** (`services/customer_statement_service.py`,
  `GET /api/customers/{id}/statement` + `.pdf` berkop PT) dari baris jurnal akun piutang yang sumbernya milik pelanggan
  (`customer_of_journal`), saldo = buku besar per tanggal; bagian denda (akun piutang denda) terpisah. Naskah pengingat
  `GET /api/customers/{id}/reminder-text` (templat unit + kode bayar/rekening PM-T2 bila ada). Kartu pelanggan: kotak
  **Eksposur** (K-31; `GET /api/customers/{id}/exposure`, baris tak dihitung = "tidak dihitung"; kunci `ar.eksposur_*`
  dibaca bila sudah terdaftar CR-T3), tab Pesanan · Dokumen · Harga Khusus · Sample · Penagihan (janji berlencana) ·
  Kredit (+ bagian Izin kredit) · Tagihan (jadwal + nota denda) · Rekening Koran. `GET /api/penalties` + `customer_id`.
- 2026-11-15 CR-T4 (CR-07, K-30 — denda berlapis PT → pelanggan → rencana, dari jadwal tagihan): usulan denda lahir
  untuk **semua** tagihan telat — job harian & tombol "Buat Nota Denda" umur piutang memindai semua jadwal hidup
  (`origin` `term` jadwal tagihan CR-T2 maupun rencana cicilan), jalur lama `accrue_order` (jatuh tempo = tanggal pesanan
  + termin) dihapus (D8; kasus keuangan memakai `accrue_for_order`). `penalty_service.penalty_policy` berlapis: aturan
  grup → PT (resolver, konteks PT saja) → profil kredit pelanggan di PT itu (`customer_credit_profiles.penalty_rule`:
  `khusus` menimpa unsur terisi; `bebas` beralasan & bertanggal → mode mati sampai tanggal itu, nota draf lama tidak
  disentuh) → aturan khusus rencana (`plan.penalty`, diperiksa 0–100 %); jawaban + `policy_snapshot.sources` nota memuat
  asal tiap unsur. Lima kunci denda (`payment.penalty_mode`/`_base`/`_cap_pct`, `ar.denda_rate_pct_per_month`,
  `ar.grace_days`) kehilangan lapisan `customer` (Pusat Pengaturan menolak 400; nilai lama dipindah
  `scripts/migrate_penalty_customer_layer.py`, H3). Taksiran umur piutang = nota (`penalty_service.estimate`: harian,
  tenggang, batas atas, minimum, mode; dulu dibulatkan per bulan). Endpoint `GET /api/customers/{id}/penalty-policy`
  (`penalty.view`). Layar: kartu pelanggan › Kredit › "Aturan denda" (asal "ikut PT"/"khusus pelanggan", lencana "Bebas
  denda s.d. …"), pop-up pengajuan perubahan kredit (Ikut PT · Khusus · Bebas denda), form rencana bayar (bagian lipat
  aturan denda khusus rencana), panel denda ("Aturan dari: PT · pelanggan · rencana", dikelompokkan per pelanggan).
- 2026-11-15 CR-T3 (CR-02, CR-04, CR-05; K-14, K-27–K-29, K-31 — gerbang kredit): **satu mesin gerbang kredit**
  `services/credit_gate.evaluate` di empat titik periksa, diatur per PT: pesanan dibuat (`create_order`, bawaan menyala;
  menggantikan `evaluate_credit_gate` & `check_credit_for_order` yang dihapus), nilai pesanan naik (override & amandemen,
  sesudah tersimpan), dilepas ke gudang (`confirm_core`), barang dikirim (`dispatch_guard`, sesudah gerbang bayar, sebelum
  pemeriksaan muat/RFID — logika gerbang RFID tidak diubah). Angka per (pelanggan, PT pesanan) dari saldo tersimpan
  CR-T2 + profil kredit CR-T1; eksposur = terkirim + belum dikirim + giro belum cair − titipan + pesanan ini (tiga
  sakelar `ar.eksposur_*`). Alasan berkode: `BLOKIR_MANUAL`, `TERMIN_TIDAK_DIIZINKAN` (400 `TERM_NOT_ALLOWED`),
  `LEWAT_PLAFON`, `TELAT`, `MENDEKATI_PLAFON`, `TELAT_RINGAN`, `PLAFON_KEDALUWARSA`. Pesanan baru yang ditahan = 409
  `CREDIT_BLOCKED` + satu dokumen `credit_gate_rejections` (`cgr_`, isi permintaan + potret eksposur); pesanan yang sudah
  ada = **Tahan kredit** (`credit_hold`, `credit_hold_info`, `credit_hold_history`, sub-status `tahan_kredit`), dilepas
  sendiri saat pembayaran tercatat (`customer_balance_service.refresh` → `recheck_holds`), saat izin kredit disetujui, atau
  tombol "Periksa ulang kredit" (`POST /api/sales-orders/{id}/credit-recheck`). K-27: pelanggan yang ditahan tetap boleh
  memesan bertermin bayar-penuh-dulu (`pay_before_ship`, gerbang bayar 100 %); `finance.tahan_kirim_tunai` (bawaan mati)
  menahan pesanan tunai sampai lunas dan menghitung tagihan tunai terkirim sebagai piutang & telat. **Izin kredit**
  (`credit_overrides`): `scope` pesanan/pelanggan, nominal > 0, `remaining_amount` (dipakai lewat pembaruan bersyarat
  — dua pesanan bersamaan, satu lolos), `valid_until` (`ar.izin_kredit_masa_berlaku_hari`, bawaan 0 = tanpa batas), alasan
  dari master (`cr_riwayat_baik`, `cr_jaminan`, `cr_lain`), `used_by[]`; diputus `credit_override.approve` + Aturan
  Persetujuan + kontrol dua orang `kontrol.lewat_batas_kredit.*` (label "Izin kredit"); izin baru `credit_override.view`
  (dulu `customer.view`) dan `.create` (dulu `order.create`). Layar: kotak kredit checkout & HP (empat baris eksposur,
  plafon, sisa, alasan, "Ajukan izin kredit"), termin hanya yang diizinkan, pop-up izin baku, panel Izin Kredit (lingkup,
  sisa, berlaku sampai, alasan), kartu kredit di detail pesanan. Menyalakan titik lain / masa berlaku / tahan-kirim tunai
  untuk PT nyata = H5. Skrip baca-saja `scripts/crt3_beda_gerbang_kredit.py` (pelanggan yang hasilnya berubah; H3).
- 2026-11-15 CR-T2 (CR-06, CR-09, K-16, K-31 — jadwal tagihan & saldo piutang tersimpan): **satu tempat jatuh tempo** =
  `payment_plans` (tanpa koleksi kedua): jadwal `origin: term` lahir otomatis (`services/billing_schedule_service.py`) —
  baris per NOMOR surat jalan berjurnal (nilai = Σ debit akun piutang jurnalnya; jatuh tempo = tanggal surat jalan +
  hari termin), baris uang muka saat konfirmasi untuk termin ber-DP (surat jalan sesudahnya × (100 − DP) %), baris nota
  debit (PK-32); rencana cicilan buatan orang (`origin: manual`) me-void jadwal term dan menghentikan pembuatan otomatis.
  Kait: `confirm_core`, sesudah jurnal surat jalan (gagal → `shipments.billing_status: failed`, panel Posting Gagal jenis
  "Jadwal Tagihan Surat Jalan"), `so_transition` status mati (void), nota debit. Satu rumus jatuh tempo
  `report_basis.jatuh_tempo` + `hari_termin` (`customer_service._term_days` dipindah). `open_lines` = satu-satunya pembaca
  jatuh tempo; `report_basis.baris_tagihan` (umur piutang, pengingat H-x, daftar tagih, proyeksi kas, Tanya KN) kini
  membaca baris jadwal (pesanan belum berjadwal: pembangun yang sama, tidak disimpan) + baris "belum dikirim"; baris uang
  muka & rencana cicilan ikut menentukan telat; `tercatat` per baris = bagian yang sudah di akun piutang. **Saldo piutang
  tersimpan** `customer_balances` per (pelanggan, PT) (`services/customer_balance_service.py`: hitung ulang penuh dari
  dokumen tiap alokasi/kwitansi/deposit/saldo kredit/nota denda/kait jadwal; sidik dokumen + job harian 00.10 WIB untuk
  yang basi); status kredit (`compute_customer_credit`) membacanya (pesanan tunai tanpa DP tetap dilewati — CR-T3).
  Endpoint `GET /api/customers/{id}/billing-schedule`, `GET /api/customers/{id}/balance`, `POST /api/ar/balances/rebuild`.
  Invarian INV-PAY-01 (jadwal term), INV-PAY-05 (WARN), INV-BAL-01/02; indeks wajib `payment_plans.uq_plan_live_doc`,
  `customer_balances.uq_customer_entity`. Skrip `scripts/build_billing_schedule.py` (`--dry-run` bawaan: rencana tulisan
  + daftar pelanggan yang status kreditnya berubah; `--apply` = data nyata, H3). Layar: rincian pelanggan Piutang bagian
  "Jadwal Tagihan" (Pesanan, Tagihan, Jatuh tempo, Nilai, Dibayar, Sisa, Telat (hari); pesanan & jurnal lewat Jejak
  Dokumen), galat muat dibedakan dari kosong.
- 2026-11-14 PK-41 (RP-01, RP-03, RP-05, RP-06, RP-07, RP-08, RP-09, RP-11, RP-12, K-16 — laporan pendukung): modul baru `services/report_basis.py` (satu penghitung hari `hari_antara` tanggal WIB; `baris_tagihan` = piutang per SURAT JALAN berjurnal, pembayaran per tanggal dialokasikan ke jatuh tempo tertua, sisa pesanan = baris "belum dikirim"; `kode_kas` dari pemetaan akun; `golongan_arus_kas` per jenis transaksi; `label_kelompok_umur`). **Umur piutang** (`GET /api/ar/aging`, rincian `…/{id}`): pelanggan & pesanan dibaca tanpa batas, kelompok umur/lewat tempo/denda per baris tagihan, `as_of` = posisi tanggal itu (pesanan yang kini lunas ikut dibaca), `bucket_labels` dari `ar.aging_buckets`, rincian `items[].lines[]`, `reconciliation` (piutang tercatat vs saldo akun piutang per tanggal). Status kredit, daftar tagih, pengingat H-x, Tanya KN, proyeksi kas memakai baris terkirim yang sama; `order_due`/`due_context` dihapus. **Ringkasan hutang**: kueri belum lunas tanpa batas, kelompok `not_due`/`1-30`/…/`>90` dari hari lewat jatuh tempo (kosong → tanggal tagihan + termin pemasok; buat tagihan tanpa jatuh tempo diisi otomatis), `reconciliation` (tagihan + biaya masuk − nota debit belum dipotong = saldo akun hutang). **Arus kas** metode langsung per jenis transaksi: saldo awal rekening → `opening_balance_additions`/`begin_cash_adjusted` (bukan pendanaan), pelepasan aset seluruhnya investasi, pinjaman antar-PT pendanaan/investasi. **Profitabilitas** dikurangi nota kredit (`totals.credit_notes`, `cogs_returned`) + `reconciliation` lima baris ke laba kotor Laba-Rugi (hanya pemegang `costing.view`). **Control Tower**: umur piutang bersaringan PT, `ar.ar_ledger`/`exposure`, modal kerja = kas + piutang tercatat − hutang. Penjaga data baca-saja INV-AR-03 (piutang tercatat per PT vs saldo akun piutang, WARN).
- 2026-11-14 PK-29 (IV-05, IV-09, GL-13, K-06 — rekonsiliasi persediaan per PT; true-up hanya untuk saldo awal): `gl_service.inventory_reconciliation(entity_ids)` membaca saldo buku besar dari SEMUA akun persediaan yang pernah dipetakan untuk PT itu (`gl_mapping_service.known_codes("persediaan.persediaan", PT)` + `accounts_balance_cents`, satu agregasi sen bulat), nilai roll lewat kursor tanpa batas (dulu `to_list(100000)`); tiap baris `reconciled`, `inventory_accounts`, `trueup_allowed`, `trueup_blocked_reason`; tingkat atas `reconciled` = SEMUA PT sinkron, `rows_out_of_sync`, `total_abs_difference` (`total_difference` tetap). Endpoint rekonsiliasi hanya baris PT dalam penugasan pengguna; penjelas selisih di luar penugasan → 403. **True-up** (`POST /api/gl/inventory-opening-balance`) kini hanya untuk PT aktif, alasan wajib ≥ 5 huruf, periode harus terbuka, dan bila pengaturan `inventory.trueup_hanya_saldo_awal` (bawaan ya, K-06, berlapis PT) aktif hanya PT yang belum punya jurnal persediaan selain saldo awal (409 "True-up persediaan hanya untuk pengisian saldo awal …"); fungsi layanan `post_inventory_opening_balance` (skrip impor stok awal, seed) tidak menegakkan aturan itu. Penjaga data GL-3 memanggil fungsi rekonsiliasi yang sama. Layar: banner "{n} PT belum sinkron: … Total selisih mutlak …", kolom Akun, lencana Sinkron / Tidak sinkron, tombol Posting Saldo Awal per PT aktif dengan alasan mati tertulis. Skrip `scripts/pk29_trueup_persediaan.py` (bawaan baca-saja + daftar true-up lama sesudah transaksi; `--apply --pt --alasan` true-up satu PT; data nyata = H3).
- 2026-11-14 PK-26 (IV-01, IV-10, K-05 — landed cost untuk roll yang sudah keluar): saat voucher biaya masuk disetujui,
  nominalnya dipecah menurut golongan roll SEBELUM biaya roll dinaikkan (`landed_cost_service.split_allocation`, murni):
  roll di gudang (status lain) → kenaikan nilai roll menambah persediaan (`persediaan.persediaan`), roll di mitra
  makloon (`subcon`) → persediaan dalam proses makloon (`makloon.wip_subcon`), sisanya (roll terkirim/diretur ke
  pemasok/antar-PT, bagian roll yang sudah susut, pembulatan) → beban periode berjalan: HPP (`persediaan.hpp`, bawaan K-05)
  atau akun biaya masuk pembelian (`pembelian.landed_cost`) menurut pengaturan baru **"Biaya masuk untuk barang yang sudah
  terjual"** (`inventory.landed_cost_porsi_terjual`, kelompok Pembelian › Tagihan pemasok, global/PT, izin
  `accounting.manage`, beralasan). Potret `capitalization` + `allocations[].treatment/capitalized_amount` ditulis bersama
  status `applied`; satu jurnal `landed_cost` (Dr persediaan / Dr WIP makloon / Dr beban / Cr hutang, akun dari Pemetaan
  Akun) lewat `post_durable`; ulang posting memakai potret tersimpan; voucher lama tanpa potret tetap seluruhnya ke
  persediaan (tanpa migrasi). Hitungan rusak → 409 tanpa tulisan. Rekonsiliasi persediaan tidak lagi tergeser (dulu porsi
  roll terjual mengendap di 1-1300). Susut potong dan potong uji mutu dinilai `unit_cost` roll (termasuk landed cost),
  `base_unit_cost` hanya bila biaya roll kosong. Layar rincian voucher: kolom **Perlakuan**, tiga baris ringkas
  pembukuan, dan kalimat peringatan sebelum disetujui bila ada roll yang sudah keluar.
- 2026-11-14 PK-24 (SL-09, FY-13, FY-14, FY-19, IA-05, K-17 — kas kecil): LPJ disetujui (hanya yang **diajukan**;
  draf ditolak 409) melewati NIAT `approved` + jurnal `post_durable` → `posted_to_gl` hanya bila jurnal terbit (gagal →
  Posting Gagal jenis `petty_cash_settlement`, ulang meneruskan dari langkah jurnal; PD induk tetap terklaim). Akun beban
  dari kategori **efektif PT LPJ** (lapisan PT menang atas global). Sisa uang muka disimpan `sisa_dikembalikan` (`open`)
  dan ditutup **Terima Pengembalian Sisa** (`POST …/return-remainder`, izin baru `cash_settlement.pay`): kas masuk lewat
  `cash_ledger.create_cash` (Dr kas / Cr `kas_bank.uang_muka_karyawan`) → saldo uang muka PD nol; klaim `open →
  returning` menjaga satu penerimaan. LPJ terkunci sesudah diajukan; LPJ ditolak dibuka lagi pembuatnya (`…/reopen`,
  "Perbaiki & Ajukan Lagi"); lampiran bukti (unggah/hapus saat draf) dan pengaturan `finance.lpj_wajib_lampiran` (bawaan
  mati, per PT). Bayar reimburse & laporan hutang reimburse kini berizin kas kecil (`cash_settlement.pay` / `.view`);
  Admin, Manajer, Finance memegang `pay`; mencairkan PD = `cash_advance.disburse` (Manajer & Finance, K-17) dengan kontrol
  dua orang `kontrol.cairkan_uang_muka.*` (bawaan satu orang). Layar: ringkasan "Sisa Harus Dikembalikan" / "Sisa
  Dikembalikan · {kas}" / "Kekurangan Dana", pop-up kas baku (Jenis kas · Rekening · Tanggal) di rincian LPJ dan tombol
  **Bayar** per baris di Hutang Reimburse, Periode LPJ = pilihan bulan, konfirmasi cairkan menyebut nominal & PT.
- 2026-11-14 PK-39 (FY-10, FY-11, FY-12, K-12 — angka anggaran, pagu terkunci, cakupan pemeriksaan): Anggaran vs
  Realisasi dihitung **per PT pemilik pagu** (mode gabungan: kolom PT + pita "belum dieliminasi"); komitmen PO = **sisa
  PO** (`po_open_value`, PO `partial` ikut, `receiving` tidak dihitung dua kali); realisasi akun persediaan = penerimaan
  barang − retur beli (HPP tidak lagi mengurangi belanja); LPJ dihitung pada bulan jurnalnya (teks `periode` tidak dibaca).
  Pagu unik (indeks wajib `budgets.uq_budget_key`, kembar → 409) dan setiap buat/ubah/hapus berbekas di `budget_history`
  (sebelum/sesudah, alasan opsional; pop-up "Riwayat Pagu"). Mode pemeriksaan = pengaturan `budget.mode` (mati ·
  peringatkan · tolak, global → PT; nilai lama `fin_budget_rules.mode` dipakai sampai lapisan PT diisi); pemeriksaan kini
  juga saat menyetujui tagihan tanpa PO (kampanye), mencatat kas keluar manual (akun lawan beban), mengajukan LPJ
  (tolak = peringatan) dan menyetujui LPJ. Hasil di dokumen `budget_check`; pratinjau anggaran di form kas.
- 2026-11-15 TX-T2 (TX-05, K-32 — pemicu faktur pajak, draf otomatis, "diganti", dokumen pajak retur, pencocokan PPN):
  pengaturan `tax.pemicu_faktur` per PT (Pengaturan › Keuangan & Pajak › Pajak; izin `accounting.manage`, beralasan):
  `pesanan` (bawaan = perilaku lama) · `surat_jalan` (draf faktur muncul sendiri sesudah jurnal tiap surat jalan; angka
  dari jurnal surat jalan: PPN = kredit akun PPN keluaran pemetaan PT, DPP = harga jual × faktor potret pesanan) ·
  `uang_muka` (ditolak saat disimpan, H4). Status `draf`/`diganti`; faktur asal yang diganti keluar dari rekap,
  pembatalan pengganti memulihkannya. Nota kredit ber-PPN (mesin PK-32) atas pesanan berfaktur terbit → draf dokumen
  pajak retur (`doc_kind: retur`) pengurang rekap. Faktur Keluaran: saringan Draf/Diganti, sakelar Faktur · Dokumen
  retur, kolom Sumber, Terbitkan/Buang draf, panel Pencocokan PPN keluaran per masa (faktur, retur, buku besar, selisih
  + sebabnya; INV-TAX-OUT-01 wajib "belum terjelaskan" 0). Job harian "Pulihkan Draf Faktur Pajak"; skrip data lama
  `scripts/migrate_tax_invoice_status.py` (H3). Mengubah pemicu PT nyata = H5 (sesudah konsultan pajak).
- 2026-11-14 TX-T1 (TX-06, K-33 — aturan pajak per PT bertanggal & data pajak pelanggan): satu pintu
  `services/tax_config_service.py` (`tax_settings(entity_id, at)`, `round_money`, `default_kode`) membaca tarif, DPP nilai
  lain, cara harga, dan **tujuh kunci baru** Pengaturan › Keuangan & Pajak (sub-judul Pajak; izin `accounting.manage`, beralasan, bisa dijadwalkan
  "berlaku sejak"): faktor DPP nilai lain pembilang/penyebut (11/12), "PPN dibulatkan per" (dokumen/baris), "PPN
  dibulatkan ke" (dua desimal/rupiah penuh), daftar kode transaksi faktur (01–09 tanpa 05, sama dengan daftar lama),
  kode bawaan 01 dan 04 saat DPP nilai lain — nilai bawaan = yang dulu ditulis mati (H4: tanpa tarif/kode baru). Pesanan,
  PO, tagihan pemasok, dan faktur menyimpan **potret `tax_snapshot`**; override, amandemen, batal baris, kekurangan
  ambil, dan pesanan khusus menghitung ulang DARI potret (dokumen lama = 11/12 · per dokumen · dua desimal, tanpa
  migrasi). Faktor antar-PT, "Coba dulu", PDF, dan pratinjau POS/PO dari tempat yang sama. Data pajak pelanggan
  `customers.tax_profile` (NPWP/NIK, nama & alamat pajak, status PKP, kode transaksi, selalu minta faktur; bentuk nomor
  = peringatan `tax_data_warnings`); faktur memuat `customer_tax` + `data_incomplete` (tidak menolak terbit). Checkout:
  "Pesanan tanpa PPN" + alasan untuk pemegang `order.tax_override` di PT PKP (`tax_override_by` tercatat). Faktur
  Keluaran: rincian "Aturan pajak saat terbit", lencana "Data pajak belum lengkap", kode dari daftar PT. Produk:
  "Perlakuan PPN" & "Kode barang pajak" (belum dipakai mesin).
- 2026-11-14 CR-T1 (K-27, K-28, K-29 — profil kredit per pelanggan per PT): plafon, berlaku-sampai, termin yang
  diizinkan, hari telat yang menahan pesanan, dan blokir manual disimpan per (pelanggan, PT pesanan) di
  `customer_credit_profiles` dan HANYA berubah lewat pengajuan `credit_profile_requests` (`{PT}/PKR-NNNNN`, satu terbuka
  per pelanggan per PT, potret kredit saat diajukan) yang diputus pemegang izin baru `credit_profile.approve` (bawaan
  Admin, Manajer; `view`/`update` juga Finance, Admin Sales, Sales — K-28); kontrol dua orang `kontrol.ubah_profil_kredit.*`
  (bawaan satu orang, nominal = plafon baru). Satu penentu status `credit_profile_service.status_from` dipakai kartu
  pelanggan, pemeriksaan kredit pesanan, umur piutang, dan beranda; plafon bawaan PT `ar.default_credit_limit` (0 = tanpa
  batas, izin `credit_profile.approve`). Layar: tab **Kredit** di kartu pelanggan (banner PT, pemilih PT, nilai berlaku
  bertanda "ikut PT"/"khusus", "Ajukan perubahan" / "Ajukan & setujui", "Menunggu keputusan", riwayat) dan antrean di
  Keuangan › Piutang › Kredit & Plafon. Jalur lama dimatikan: `PUT /api/customers/{id}/credit` → 410, izin
  `customer.manage_credit` dicabut (matriks tersimpan dibersihkan sekali, `crt1:izin-kredit`), form pelanggan tanpa plafon
  & tanpa "Diblokir" (PATCH status aktif/nonaktif kembali), plafon di pelanggan baru → pengajuan. Data lama dipindahkan
  `scripts/migrate_credit_profiles.py` (bawaan lapor, `--terapkan` = keputusan pemilik H3); sampai itu dijalankan,
  plafon/blokir lama dibaca sebagai cadangan "data lama".
- 2026-11-14 PK-43 (UX-08, UX-13, UX-15, UX-16 — empat alur layar keuangan tanpa pindah menu): (1) pop-up **Pelunasan
  Antar-PT** memuat kandidat dari `GET /api/interco/payment-schedule` untuk pasangan pembayar → penerima (dulu disaring
  dari daftar PT aktif, kosong bila PT aktif pembayar); penjaga pihak (403 bila kedua PT di luar penugasan), baris
  `outstanding` + `settleable`; isian tanggal (hari ini WIB) & rekening PT pembayar; server menolak rekening PT lain (400
  "Rekening bukan milik PT pembayar."). (2) Telusur: baris akun Laba-Rugi/Neraca → Buku Besar terfilter (`start`,
  `opening_balance`, `period`, `source_id` per baris), `GET /api/gl/journal?start&end`, rincian jurnal membawa
  `source_doc` (`doc_refs_service.journal_source_doc`) → **Buka Dokumen Sumber**; tombol kembali ke laporan dan ke buku
  besar terfilter. (3) Piutang: **Catat Pembayaran**/**Bayar** di rincian pelanggan (izin `ar_receipt.create`, mati di
  "Semua PT"). (4) `GET /api/finance/closing/checklist` (`services/closing_checklist.py`, `CHECKS` berurutan, 11 butir;
  tiga menghalangi, sisanya peringatan) + panel **Daftar Periksa Sebelum Tutup Buku** di Tutup Buku; aturan
  `close_period` tidak berubah.
- 2026-11-14 PK-44 (IA-04/IA-10/IA-11/IA-13/IA-14, K-18 — jejak dokumen membuka dokumennya): satu pembentuk tautan
  `doc_refs_service.link_of` (`view` · `tab` · `focus_type` · `focus_id`; tanpa `nav_id`) untuk Jejak Dokumen, panel
  Dokumen Terkait, dan linimasa proses; empat `view` tanpa layar diperbaiki (retur jual → `returns`, transfer/opname →
  Operasi Gudang ber-tab, transaksi kas → Pengelolaan Kas); surat jalan & tugas terima dibuka lewat pesanan/PO induknya.
  Jenis dokumen baru Penggajian, PD, LPJ (wajib berinduk PD, ditaut saat lahir; LPJ lama: `scripts/apply_pk44_lpj_refs.py`
  baca-saja, `--apply` = H3), Aset Tetap + 16 `source_type` jurnal (gaji lewat (PT, periode)); `perm` per jenis =
  sumber penyaring nominal PK-17. Layar: hook `hooks/useFocusDoc.js` (+ `FocusNotice` "Dokumen {nomor} tidak ditemukan
  di PT ini.") di 17 layar tujuan; bilah "← Kembali ke …" (`BackToOriginBar`, asal dari `openDocument`/`preset.from`);
  satu panel relasi "Dokumen Terkait" (garis tahapan di kepalanya, "Lihat seluruh jejak", tombol "Buka"); kartu Posisi
  Kas/Piutang/Hutang (Dasbor Keuangan) dan Penjualan/Tertagih (Control Tower) bertujuan; label peta "Tagihan Pemasok" dkk.
- 2026-11-14 PM-T2 (PM-01; K-34, K-35 — instruksi bayar): pesanan menyimpan **cara bayar** (daftar induk PM-T1) dan
  **rekening tujuan** + potretnya (`payment_method_code`, `receiving_account_id`, `receiving_account`); checkout
  (desktop & HP) dan Edit / Override SO memilihnya dari rekening penerimaan PT pesanan (terisi bawaan, rekening PT lain
  → 400). Pengaturan `payment.wajib_cara_bayar_di_pesanan` (bawaan mati) dan `payment.kode_bayar_awalan` ("KN", global).
  Pesanan bayar-dulu (termin tunai / ber-DP) yang dikonfirmasi mendapat **kode bayar** `KN-XXXXX` (koleksi
  `payment_codes`, unik lintas PT — indeks wajib `uq_pay_code`, `uq_pay_code_line`; `services/payment_code_service.py`:
  `ensure_for_order`, `ensure_for_line` untuk jadwal tagihan CR-T2, `find_in_text` untuk PM-T3). Konfirmasi Pesanan &
  Faktur mencetak kotak "Instruksi Pembayaran" (bagian template `payment_instruction`, hanya rekening ber-"Tampilkan di
  dokumen pelanggan"); detail pesanan menampilkan blok yang sama + tombol "Salin instruksi bayar"
  (`GET /api/sales-orders/{id}/payment-instruction`). Token naskah `{{rekening_bank}}` = rekening tujuan pesanan, lalu
  rekening bawaan transfer PT. Templat bernomor rekening ketikan: `scripts/blueprint/pmt2_rekening_ketikan_lapor.py`.
- 2026-11-14 PM-T1 (PM-03, PM-05; K-34, K-35 — cara bayar & rekening): satu daftar induk **cara bayar** (master
  berlapis `payment-methods`, koleksi `payment_methods`; benih transfer · tunai · giro · QRIS · titipan, VA/EDC mati) —
  semua form pembayaran mengambil pilihannya dari `GET /api/payment-methods` (`config/paymentMethods.js`) dan server
  menormalkan kata lama (`tunai`/`kontan` → `cash`) lewat `services/payment_method_service.py`; kata tak dikenal / cara
  bayar yang dimatikan untuk PT itu → 400 sebelum menulis; `is_cash` satu-satunya pembeda tunai. Rekening kas/bank punya
  atas nama, peruntukan, cara bayar yang dilayani, bawaan penerimaan per (PT, cara bayar) (indeks wajib
  `uq_default_receiving`), tanda tampil di dokumen pelanggan; `GET /api/bank-accounts/receiving` (tanpa saldo). Ubah
  field peka / buat rekening ikut `kontrol.ubah_rekening.min_orang` (bawaan satu orang) → `bank_account_changes`
  "Perubahan menunggu persetujuan" (izin baru `cash.approve`, Admin & Manajer). Rekening lama dibaca dengan nilai awal;
  `scripts/blueprint/pmt1_isi_rekening.py` (lapor bawaan) untuk menyimpannya. Penjaga `verify_payment_vocab.py`.
- 2026-11-14 PK-40 (SL-13, FY-16 — pajak): satu faktur pajak aktif per pesanan / transaksi antar-PT / tagihan pemasok
  dan satu NSFP per faktur aktif dijamin indeks unik wajib (`active_key`, `nsfp_key`; data lama:
  `scripts/blueprint/pk40_kunci_faktur.py`, baca-saja dulu); rekap PPN menjumlah semua faktur masa itu (masa WIB, tanpa
  batas 5.000) dan menampilkan pembanding buku besar + selisih; masa pajak bisa ditandai "Sudah dilaporkan" per PT
  (`tax_period_locks`, `GET/POST /api/tax/periods…`, izin `accounting.view`/`accounting.manage`) — sesudahnya terbit,
  ganti, batal, ubah NSFP, faktur masukan, faktur internal antar-PT, dan rekam/hapus PPh masa itu ditolak 409 sampai
  dibuka dengan alasan; rekap PPh 21 hanya penggajian terjurnal dengan dasar = bruto kena pajak slip + pembanding buku besar.
- 2026-11-14 PK-37 (GL-05, K-03 — satu tanggal buku WIB & kunci periode dokumen): `services/book_date.py`
  (`tanggal_buku`, `periode_buku`, `periksa_periode_dokumen`). Tanggal jurnal baru = tanggal buku WIB 10 huruf (stempel UTC
  tetap di `created_at`); penjaga periode, pemeriksa di muka, status periode per tanggal, "hari ini" antar-PT, dan bulan
  pajak berjalan memakai fungsi yang sama — transaksi 00.00–06.59 WIB tanggal 1 masuk bulan yang benar. Dokumen,
  pembayaran, dan mutasi stok di 20 titik (tagihan pemasok, biaya masuk, surat jalan, penerimaan, opname, hapus-buku roll,
  retur, nota kredit, makloon, denda, selisih bayar, produksi, rekonsiliasi bank, transfer antar-PT, bahan sample, klaim
  makloon, saldo kredit, kasus keuangan) ditolak di muka (409 "Periode … sudah ditutup, jadi … tidak bisa dicatat …")
  sebelum ada yang tersimpan; sakelar per PT `periode.kunci_dokumen` (bawaan menyala, izin `accounting.manage`). Jendela
  Buka Periode yang aktif tetap meloloskan. Skrip jurnal lama `scripts/blueprint/pk37_tanggal_buku_lama.py`
  (baca-saja; `--terapkan` menunggu pemilik, H3).
- 2026-11-14 PK-21 (rekonsiliasi bank satu mekanisme, SL-10): status "terekonsiliasi" transaksi kas hanya dari
  alokasi mutasi bank (`reconciled_amount`, pemilik `bank_recon_service`); `reconciled`/`matched_line_ids` turunan
  yang ditulis dalam satu pembaruan bersyarat. Lepas-cocok mengklaim baris (`match_lock`) lalu mengurangi bersyarat —
  dua pelepasan bersamaan tidak mengurangi dua kali (kalah klaim 409). **Tanda manual dihapus**: `POST
  /api/cash-transactions/{id}/reconcile` → 410; Rekening & Saldo menampilkan lencana baca-saja Terekonsiliasi /
  Sebagian {rupiah} / Belum + tautan "Cocokkan di Rekonsiliasi Bank" (rekening terpilih). Pembangun ulang
  `rebuild_reconciled`; INV-BNK-02 mencakup semua kas bertanda/berangka rekonsiliasi (tanda manual lama = peringatan;
  memulihkan/menghapusnya = paket perbaikan data, keputusan pemilik).
- 2026-11-14 PK-30 (antar-PT: panjang aktual, jalur lama, harga dan PPN; IC-02/IC-09/IC-10, K-07): roll antar-PT dikirim utuh dan **dokumen kembar mengikuti panjang roll yang benar-benar pindah** — saat tugas gudang disetujui, `quantity`/`subtotal`/`grand_total` kedua dokumen disesuaikan (`quantity_ordered` + `length_adjustment`) dan jurnal penyesuaian dua sisi `{pair}:adj:seller|buyer` terbit lewat jurnal kembar (`gl_status_adj`, panel Posting Gagal "Penyesuaian Panjang Antar-PT"); HPP penjual, penilaian ulang roll, dan penerimaan pembeli membaca nilai baru. Pemeriksaan panjang & jurnal (kedua PT, hari ini) sebelum kepemilikan pindah; pengaturan per PT penjual `antar_entitas.selisih_panjang` (sesuaikan · tolak, bawaan sesuaikan). Roll pilihan yang lebih pendek dari pesanan kini diterima (dulu 409). **Jalur transfer harga pokok kasir ditutup**: `POST /api/transfers/inter-company` → 410; transfer antar-PT tanpa dokumen antar-PT → 409 saat disetujui (tolak/batal tetap); keranjang kasir memakai "Buat Permintaan Internal". Harga baris / mode harga / mode PPN di luar kontrak & pengaturan PT penjual hanya dengan izin `interco.override_terms` (bawaan Admin & Manajer) + alasan ≥ 5 huruf (`terms_override`, jejak `interco_terms_overridden`; berlaku juga saat Permintaan Internal dikonversi); penjual non-PKP tidak boleh memungut PPN (400); pembeli non-PKP ditandai `tax_warning`. Laporan sisa jalur lama baca-saja `scripts/blueprint/pk30_transfer_lama_lapor.py` (perbaikan saldo lama = H3).
- 2026-11-14 PK-31 (eliminasi konsolidasi per periode; IC-03/IC-04/IC-07/RP-10, K-10): mesin baru `services/interco_elimination_engine.py` menghitung keadaan tiap pasangan antar-PT pada tanggal mana pun **hanya dari data bertanggal** (jurnal `{pair}:seller|adj:seller|cogs|receipt` + retur, tugas gudang, surat jalan, pelunasan & refund); entri eliminasi otomatis kini **satu per pasangan per bulan** (`period_key`, indeks unik `uq_pair_period`), bulan yang sudah ditutup di kedua PT disimpan **beku** dan tidak ditimpa (hitung ulang berbeda → `stale` + INV-IC-03). Laporan Konsolidasi Grup memakai `eliminations_for` (bulan berjalan dihitung sampai tanggal laporan) → konfirmasi 28 Des / barang pindah 5 Jan kini 0 dan 0 (dulu +M lalu −M); rugi antar-PT tidak dieliminasi; rapor margin satu rumus dengan eliminasi. **Rantai A→B→C**: `inventory_rolls.cost_basis.chain[]` (retur membuang unsur pasangan asal) — laba A→B tetap dieliminasi selama barang di PT ketiga; "terjual" = tercantum di surat jalan ke pelanggan. **Refund retur sesudah lunas**: `refund_due`/`refund_paid` di dokumen kembar, `interco_accounts.refund_outstanding`, `POST /api/interco/refunds` (izin `interco.settle`, mesin settlement PK-06: kas kembar + jurnal di kedua PT); layar Saldo Antar-PT kolom "Utang refund" + "Catat Refund". K-10: ringkasan konsolidasi membawa `ownership_pct` per PT dan bagian non-pengendali/pemilik induk (laba & ekuitas). INV-IC-04 = saldo 1-1250 arah dagang − (`outstanding` − `refund_outstanding`). Migrasi entri lama → per bulan `scripts/migrasi_pk31_eliminasi_per_periode.py` (baca-saja; `--apply` = H3).
- 2026-11-14 PK-38 (wewenang pengurang piutang, bayar kontrabon, nilai jasa makloon, ganti termin; FX-10/FX-16/IA-08/IA-12,
  K-11/K-14/K-17): satu pintu `services/ar_reduction_guard.py` untuk keputusan yang menurunkan piutang tanpa uang masuk
  (hapus sisa kurang bayar; kasus biaya bank, uang dipegang karyawan, salah PT) — satu batas
  `kontrol.pengurang_piutang.batas_nominal` (bawaan Rp 1.000.000; selama belum diisi memakai
  `payment.variance_writeoff_max_amount`), di atasnya pembuat dokumen ≠ pemutus (403, teks kontrol dua orang), jejak
  `ar_reduction_checked`; hapus sisa di atas batas kini "orang kedua", bukan "harus admin" (refund & tutup sisa hutang
  tetap "harus admin"); biaya bank otomatis hanya bila ≤ min(ambang otomatis, batas). Aksi kontrol dua orang baru
  `bayar_hutang` (bawaan satu orang; pembanding = penyetuju kontrabon); Finance bawaan `contra_bon` view + pay.
  Catat Jasa / Terima Hasil makloon: tanpa `vendor_bill.create` ongkos/PPN/no. faktur terisi atau biaya lain berbeda dari order → 403,
  tarif dari kontrak (tarif nol → 400), detail order membawa `service_value_editable`. Koreksi Pesanan: termin lebih
  longgar (DP % turun, atau sama dan tempo bertambah) butuh `order.release_unpaid` (403; baris amandemen `loosened`,
  jejak `so_term_loosened`; `override-context` membawa `can_loosen_term`, `current_term`).
- 2026-11-14 PK-36 (akun kontrol tertutup dari jurnal manual, IC-06/GL-10, K-02): akun piutang, hutang, persediaan,
  dan antar-PT (registri Pemetaan Akun `control` + `CONTROL_LEDGERS`; per PT = kode bawaan ∪ pemetaan efektif ∪ kode
  riwayat pemetaan, `gl_mapping_service.control_accounts`) hanya berubah lewat dokumennya. Jurnal manual (termasuk
  usulan dua orang dan saat disetujui), reklasifikasi suspense, dan pembalikan manual jurnal otomatis yang menyentuh
  akun itu → 422 dengan pesan yang menyebut dokumen penggantinya (`gl_service.assert_no_control_accounts`); jurnal
  manual lama ke akun kontrol tetap boleh dibalik; jurnal otomatis dokumen tidak diperiksa (P10). Pengaturan
  `gl.jurnal_manual_akun_kontrol` (Tolak · Izinkan, bawaan Tolak, per PT, izin `accounting.manage`). `GET
  /api/gl/accounts` menambah `is_control`, `control_ledger`, `control_ledger_label`, `manual_allowed`; layar jurnal
  manual & suspense tidak menawarkan akun kontrol, Bagan Akun berlencana "Akun kontrol". GL-10: akun khusus PT yang
  dipakai jurnal PT itu, atau akun yang masih dipetakan, tidak bisa dihapus (penimpa akun templat tetap boleh).
- 2026-11-14 PR-T4 (sifat peran yang bisa diatur, K-47): cakupan data (`data_scope`: milik sendiri · timnya ·
  semua), halaman awal (`home_view`, daftar `role_registry.HOME_CHOICES` bersyarat izin), kategori kerja
  (`kategori_kerja`: sales · sopir · desainer · gudang · pengawas) dan alamat notifikasi tambahan (`notify_like`) per
  peran bawaan & kustom, disimpan `permission_settings.role_traits` (nilai turunan = perilaku sebelumnya; peran kustom
  mengikuti peran dasarnya). Editor peran bagian "Sifat peran"; `PATCH/POST /api/access/roles` field `traits`
  (penjaga: tidak bisa memberi cakupan lebih luas dari milik sendiri); halaman awal layar dari `GET /api/roles`.
  Pembantu `services/data_scope.py` (`own_scoped`, `owner_ids`, `owns`); migrasi sekali `prt4:sifat-peran`.
  Pemakai lama dialihkan: 35 cek nama peran bermakna cakupan data (pesanan, pelanggan & tagihan, permohonan kredit,
  KPI/target/insentif, prospek & interaksi, pengajuan harga, sample, permintaan desain, ekspor, asisten, pagar sopir,
  lokasi kerja gudang, daftar seluruh gudang) dan 13 kueri `users.role` persis (daftar pilih sales/sopir/desainer,
  papan peringkat, komisi, akrual insentif) kini membaca sifat peran — peran kustom berdasar Sales/Sopir/Desainer ikut
  daftar pilih & hitungan. Izin baru `order.view_sales_kpi` "Lihat KPI & komisi sales lain" (bawaan Admin, Manajer,
  Admin Sales, Finance; migrasi `prt4:izin-kpi-sales`). Meja Saya dari kategori kerja (antrean berizin); notifikasi
  `audience_roles`/giliran/eskalasi dari `notify_addresses`/kategori. Empat kunci `role_home.*` → tidak dipakai.
- 2026-11-14 PR-T5 (katalog izin dirapikan, modul akses dipecah): 14 pasangan izin yang tidak pernah diperiksa server
  dihapus (antara lain `order.print`, `reports.export`, `inventory.create`, seluruh `sales_pov` beserta modul "Profil POV
  Sales Komersial"; migrasi sekali `prt5:katalog` pada matriks tersimpan); `reports.view` kini menjaga empat endpoint layar
  Ringkasan, `md_quality.view`/`qc.view` membuka empat endpoint baca inspeksi. Modul "Pengaturan, Pengguna & Hak Akses"
  dipecah lima (Akun Pengguna, Peran & Hak Akses, Badan Usaha (PT), Pusat Pengaturan, Penjadwal & Notifikasi Otomatis;
  id lama `admin` = alias). Editor peran: tingkat "Semua aksi", lencana "Sebagian (n dari m aksi)", tingkat yang tidak
  berlaku tidak ditawarkan (modul sakelar Mati/Nyala), konfirmasi "+aksi · −aksi" per halaman, aksi berisiko per aksi
  (`SENSITIVE_ACTIONS`). Satu kamus label `GET /api/access/labels` untuk editor, pesan penolakan, dan jejak audit; meja
  peran dan delapan tab di luar katalog masuk modul pemiliknya (meja tampil hanya bila aksinya dipegang, `view_actions`).
  Penjaga INV-PERM-01 `scripts/guardrails/verify_permission_checked.py`.
- 2026-11-14 PR-T6 (layar Peran & Hak Akses dan Akun & Akses, PR-09, K-47/K-50/K-51): pesan 403 untuk manusia
  (`dependencies.denied_message`: "Anda belum punya akses untuk {aksi} {halaman}. Minta Admin menambahkan akses '{modul}'.",
  kode izin hanya di header `X-Permission-Denied`) di `require_permission`/`require_any_permission` dan sembilan tempat yang
  menulis "Permission ditolak" sendiri. Ringkasan peran `GET /api/access/roles/{id}/summary` (izin `permission.view` atau
  `user.view`) dan `summary` + `nav_added` di pratinjau: halaman awal, data yang terlihat, kategori kerja, PT, batas
  persetujuan (`approval_policies` lapisan grup, atau "Mengikuti tingkat …"), per modul "bisa … tidak bisa …" per halaman,
  aksi berisiko, sifat yang mengikuti peran dasar. Peran dasar bisa diganti (`PATCH … base_role`, hanya peran kustom; izin
  dan lintas PT tetap) dan terpisah dari "Salin hak akses dari…"; menu peran bawaan boleh bertambah sebesar selisih izin
  sekarang terhadap izin bawaannya (`GET /api/roles` → `nav.add`, kosong saat pasang). Lintas PT: bawaan peran kustom =
  nilai efektif peran dasarnya, simpanan selalu eksplisit, `accounts_to_review` saat dimatikan; pelanggan/rekening/kas
  tingkat grup memakai `CROSS_ENTITY_ROLES` hidup. Akun: sandi wajib ≥ 8 (tanpa sandi bawaan), tautan karyawan lama
  dibersihkan, pindah akun massal lewat jalur ubah akun (PT dihitung ulang, audit per akun), "bisa dihapus" dari semua akun
  (+ `users_inactive`). Riwayat peran `GET /api/access/roles/{id}/history` dari potret `before`/`after` jejak audit. Layar:
  panel Ringkasan peran, mode baca "Lihat Hak Akses", tab Riwayat, "Atur rinci", dialog "Tinjau penugasan PT", formulir
  akun tanpa peran awal + ringkasan peran + kalimat lintas PT dari server, tab Badan Usaha & Akses mengikuti izin.
- 2026-11-14 KF-T6 (kontrol "harus dua orang" per PT): satu pembantu `services/dual_control.py`
  (`butuh_orang_kedua`, `pelaku_sama`, `tolak_bila_pelaku_sama`) membaca `kontrol.<aksi>.min_orang` ("1"/"2") dan
  `kontrol.<aksi>.batas_nominal` (35 aksi, katalog `config_catalog_kontrol.py`) plus `kontrol.admin_boleh_sendiri` /
  `kontrol.admin_tetap_dua_orang`; 12 larangan ditulis mati + 2 sakelar lama (`approval.matrix_sod`,
  `amendment.dual_control` → `not_used`, dipindah sekali jalan) + 17 pintu tanpa pemeriksaan kini lewat pembantu itu (403
  seragam). Nilai awal = perilaku hari ini (aksi yang dulu melarang "2"; buka periode dan aksi baru "1"). Tab Pengaturan ›
  Persetujuan › Kontrol dua orang (`GET /api/kontrol/aturan`, simpan lewat `PUT /api/config/values`, tombol "Tim kecil").
  GL-06: buka kembali tutup buku dan jurnal manual bisa dua orang — pengajuan 202 lalu dijalankan orang kedua
  (`period_closings.reopen_request`, koleksi `journal_proposals`, `/api/gl/journal-proposals`).
- 2026-11-14 PK-45 (penjaga cepat): izin baru `customer.manage_credit` (bawaan Admin, Manajer, Finance — Sales tidak, K-28) — plafon & status blokir pelanggan hanya lewat `PUT /api/customers/{id}/credit` beralasan (jejak `customer_credit_changed`), PATCH mengabaikan keduanya, form pelanggan menampilkannya hanya-baca tanpa izin; izin baru `order.tax_override` (bawaan Admin, Manajer, K-33) — pesanan tanpa PPN wajib izin + alasan ≥ 10 huruf (`sales_orders.tax_override_reason`); izin lewat-batas kredit disaring per PT dan wajib bernominal; rekap PPN tidak menghitung faktur yang sudah diganti; ubah NSFP/ganti/batal faktur hanya dari PT pemiliknya; faktur batal membuka kunci amandemen pesanan; penggajian membaca `separation_date` (karyawan keluar ikut gaji bulan terakhirnya); pratinjau gaji memakai PT penugasan.
- 2026-11-14 KP-T4 (satu tabel kebijakan persetujuan): koleksi `approval_policies` (satu baris = satu rentang nominal pada satu jenjang satu jenis dokumen, grup `all` atau PT; baris PT menggantikan grup) + katalog `backend/approval_kinds.py` (48 jenis: 38 antrean `QUEUES` + sub-jenis + pencairan pinjaman antar-PT; INV-APPR-01 aturan G). Satu penilai `services/approval_policy_service.py` (`required_levels`, `can_decide`/`assert_can_decide`, `who_can_decide`, `build_default_rows`) ditanya semua pintu: PO, tagihan pemasok (+kampanye), voucher biaya masuk kini izin `approve|reject` + peran tercantum (PR-05: dulu peringkat tanpa izin); SO (entri nilai/validasi/kredit/harga khusus/bayar sampel/makloon), PR, ACC desain/sample/rilis produk, pesanan khusus (jenjang dari tabel; tanpa jenjang = disetujui otomatis), uang muka (jenjang → status, jenjang tanpa baris dilewati), amandemen, antar-PT (+pencairan pinjaman), kontrabon, selisih bayar, klaim makloon, dan 24 pintu "izin saja". `evaluate_approval`/`build_approval_chain` = pembungkus. Tanpa baris tersimpan → baris bawaan dihitung dari sumber lama (keputusan sama; uji setara 14.670 kombinasi 0 selisih). 17 kunci registry → `not_used`; `POST/PATCH/DELETE /api/approval-rules` → 410; `APPROVER_MATRIX.levels` & `APPROVAL_THRESHOLD` dihapus. API `/api/approval-policies` (kinds, daftar, check, PUT, DELETE, `can-decide/me`). Layar Aturan Persetujuan menggantikan isi KP-T3; tombol setujui/tolak PO, tagihan, voucher, uang muka, pesanan khusus mati dengan petunjuk server. Migrasi `scripts/migrate_kpt4_kebijakan_persetujuan.py` (bawaan hanya-lapor; data nyata H3).
- 2026-11-14 KP-T7 (pengingat & penjadwal yang bisa diatur): **selang menit** — job penjadwal bersatuan menit (bawaan `interval_minutes`) kini diatur dalam menit (`JobConfig.interval_minutes` 1–1440, layar "tiap [n] menit"); satuan salah → 400 ("diatur dalam menit/jam", job harian "dengan jam dan menit harian"); dua job gerbang RFID (`rfid_reader_health_watch`, `rfid_gate_txn_retry`) terkunci "Jadwal teknis — tidak diubah dari layar."; `GET /api/scheduler/jobs` menambah `interval_unit`, `interval_value` (selang yang dipakai pemicu), `locked`, `recipients`, `thresholds` (untuk PT aktif) → kolom **Penerima** dan **Ambang** + tautan **Ubah**. **Penerima & ambang per PT** — `services/reminder_policy.py` (`recipients_for`, `notify`, `threshold`, `per_pt`): tabel `notif.reminder_recipients` (pengingat → "Peran yang dipilih" atau "Semua pemegang izin"; tabel PT menggantikan grup; bawaan = penerima lama, satu peran tetap `recipient_role` lama) untuk piutang lewat tempo/mendekati jatuh tempo, hutang, penyusutan, anggaran, perintah kerja, tugas gudang, barang PO datang (manajer/gudang), pendingan siap; 15 ambang (hutang ≤ 7 hari, WO dirilis 3/draf 7 hari, tugas gudang 2 hari, hari pengingat piutang [-3,-1,0,1], jendela barang PO 24 jam, maks 40 per jalan, giliran diam 7 hari, tayang konten 60/toleransi 60 menit, anggaran kampanye 80%, label tertahan 30 menit, selisih persediaan kritis 10×, 3 dokumen di pengingat persetujuan, tenggat desain 3 hari); rantai eskalasi `notif.escalation_chain`, peran siaran WhatsApp `notif.wa_broadcast_roles`, nomor PIC WhatsApp per PT `notif.wa_pic_number`. 19 kunci berizin `scheduler.configure` (bawaan Admin); editor baku tabel penerima (pilihan peran ganda). Skrip `scripts/migrate_kpt7_jadwal.py` (bawaan lapor; `--apply` membuang `interval_hours` sisa pada job bersatuan menit — tidak pernah dipakai; data nyata = keputusan pemilik).
- 2026-11-14 KP-T8 (rahasia & perangkat): **token mesin absen** disimpan hanya hash-nya (`hr_devices.device_token_hash` SHA-256, `device_token_hint`, `device_token_at`, `token_rotation_required`; indeks unik parsial `uq_device_token_hash`); token baru `at_`+32 heks tampil SEKALI (`shown_once`) saat buat dan lewat **Ganti token** (`POST /api/hr/devices/{id}/rotate-token`, `hr.manage_attendance`, cakupan PT seperti PATCH, jejak `hr_device_token_rotated` tanpa token); `GET /api/hr/devices` tidak pernah mengirim token/hash; ingest mencocokkan hash lalu bentuk lama polos (mesin terpasang tidak putus). Layar Perangkat: tombol "Salin token perangkat" dibuang → "Token berakhiran …", tanda "Disarankan ganti", pop-up **Token perangkat**. **Satu pembungkus rahasia** `services/secret_box.py` (`available`, `seal`, `open`, `hash_token`; `enc:v1:` + `KN_SECRETS_KEY` sama dengan sebelumnya): kunci penyedia AI dan token WhatsApp kedua pemakai disimpan terbungkus, token polos lama dibungkus saat pertama dibaca. **Satu koneksi WhatsApp** `services/wa_connection.py` (`system_settings{scope:"integrations"}.whatsapp`; `for_consumer("alerts"|"documents")`, sebelum ada = konfigurasi lama): kartu **WhatsApp** di Integrasi & Audit (`GET/PUT /api/admin/integrations/whatsapp`, `…/adopt` untuk dua koneksi lama berbeda dengan alasan wajib, `…/test`); setelah koneksi tunggal ada, field koneksi di `PUT /api/scheduler/settings` dan `PUT /api/deliveries/whatsapp/settings` ditolak ("Koneksi WhatsApp diatur di Pengaturan › Integrasi & Sistem.") dan dua layarnya menampilkan ringkasan + tautan. **Izin baru `integration.manage`** (modul Pusat Pengaturan, bawaan Admin) menjaga delapan endpoint integrasi (dulu `hr.manage_settings`). Hidup/mati & model pengenal gambar menjadi kunci registry `integrations.anthropic.enabled|model` (awalan `integrations` di `LEGACY_SCOPED_PREFIXES`, nilai tetap di dokumen yang sama; `PUT /api/admin/integrations` menolak `anthropic_enabled/model`). Peringatan layar bila `secrets_key_configured` salah. Skrip `scripts/migrate_kpt8_rahasia.py` (bawaan lapor; `--apply`: token mesin → hash, token WhatsApp dibungkus bila kunci terpasang, koneksi tunggal dari satu/dua konfigurasi sama — yang berbeda dilaporkan, peran pemegang `hr.manage_settings` diberi `integration.manage`; data nyata = keputusan pemilik, H3).
- 2026-11-14 KP-T5 (penomoran dokumen bisa diatur per PT, tanpa mengubah satu nomor pun saat dipasang): katalog jenis nomor `backend/doc_number_kinds.py` (65 jenis + nomor turunan faktur `inv`; awalan identitas = kunci deret lama, bawaan = bentuk nomor hari ini) dan tabel **Penomoran Dokumen** (koleksi `doc_number_formats`, hanya yang diubah; baris PT → baris grup `all` → bawaan; indeks unik wajib `uq_kind_entity`). `core_utils.next_doc_number` tetap satu-satunya pembuat nomor dan kini membaca format lewat `services/doc_numbering_service.py` (awalan tercetak, lebar 3–8, sisipan tanggal `YY`…`YYMMDD` WIB — lot tetap UTC, mulai lagi dari 1 tiap tahun/bulan/hari dengan deret periode yang disemai dari nomor tertinggi, deret per PT atau bersama — pilihan grup); tanpa baris format semua nomor identik dengan sebelumnya (uji setara tiap titik panggil × 5 PT × 3 keadaan data). Tiga deret "baca nomor terakhir + 1" (KP-35) kini atomik: tagihan jasa makloon `VBM-`, kode karyawan `EMP-`, pesanan khusus `SORD-YYMMDD-`. Sebelas titik panggil deret bersama mengirim PT dokumennya (siap bila grup memilih per PT). API `/api/doc-numbering` (daftar, pratinjau tanpa menaikkan penghitung, PUT beralasan + versi, DELETE; tolak: alasan kosong, awalan/lebar tidak sah, pengulangan tanpa sisipan, bentuk sama dengan jenis lain di koleksi yang sama, pilihan deret pada baris PT, jenis terkunci — RFID, kode master, nomor turunan); jejak `audit_logs`. Layar Pengaturan › Dokumen & Cetak › Penomoran Dokumen; pratinjau nomor wizard PT dan `provisioning.number_preview` dari tabel yang sama. Penomoran ulang dokumen lama tidak disediakan (H3).- 2026-11-14 KP-T2 (kesiapan PT lengkap, langkah "Lengkapi PT", pemeriksaan sebelum arsip): daftar kesiapan PT kini 16 butir berurutan seperti urutan mengisi — penyiapan awal, alamat lengkap, status pajak & NPWP, kode dokumen, pengguna, **pengguna keuangan** (pengguna aktif yang boleh bekerja di PT itu dan perannya berizin `cash.create` menurut matriks izin), gudang (→ Master Gudang, bukan "Integrasi & Audit"), **rekening bank** dan **akun kas** terpisah (milik PT saja, bukan tingkat grup), **pemetaan akun** wajib, **periode hari ini terbuka**, **termin bawaan** ada di daftar termin PT, harga jual, saldo awal, kop & logo (gambar/logo sungguhan), **penanda tangan** bernama; tiap baris membawa `view` + `tab` dan teks petunjuk menyebut menu yang ada. Komponen baru **Lengkapi PT** (`EntityCompletionSteps.jsx`: langkah bernomor, tombol **Lengkapi** mengganti PT aktif lalu membuka layar tujuan, **Ulangi penyiapan**) dipakai langkah ke-5 wizard (wizard tidak lagi menutup setelah simpan; **Selesai** membuka detail), bagian Kesiapan di detail PT, dan tab **Kesiapan PT**. Penyiapan PT: bagan akun bersama dipastikan **sebelum** PT disimpan (gagal → PT tidak lahir), lalu langkah yang aman diulang (penanda lapisan pengaturan, pemasok antar-PT) dicatat di `business_entities.provisioning`; `POST /api/entities/{id}/provisioning/retry` (izin `entity.update`). Arsip PT: dokumen terbuka juga menghitung uang muka & LPJ, SPK makloon, permintaan pembelian, pesanan khusus, penerimaan barang (tanpa potongan 2.000 baris); saldo dari buku pembantu — piutang dari umur piutang (pesanan batal tidak ikut), **hutang pemasok**, **saldo kas & bank**; **karyawan** yang masih terdaftar menahan arsip; dialog arsip menampilkan daftar centang **Sebelum mengarsipkan** yang sama dengan pemeriksaan server. Cara memaksa (alasan wajib) tidak berubah.
- 2026-11-14 KP-T6 (dokumen & cetak per PT): identitas kop surat (nama, alamat + kota, NPWP, telepon, email, slogan, situs) kini satu sumber = **Profil PT** — tiga isian baru `business_entities.print_name` ("Nama di kop surat", kosong = nama legal), `tagline` ("Slogan"), `website` ("Situs web"). `document_branding` hanya menyimpan logo, gambar kop/footer, cap, dan tanda tangan (`PUT /api/pdf/branding/{id}` berisi teks → 400 "Nama, alamat, NPWP, dan kontak diubah di Profil PT."); PT yang masih punya teks kop lama tetap mencetak teks itu (tidak berubah saat dipasang) dan jawaban kop memuat `identity_conflicts` sampai pemilik memilih lewat `POST /api/pdf/branding/{id}/identity` (`pakai_profil` / `salin_ke_profil` — validasi Profil PT KP-T1, alasan wajib, izin `pdf_template.manage` + `entity.update`, jejak `branding_identity_resolved`). Template cetak berlapis PT (`pdf_templates.entity_id` "all"/id PT; urutan bawaan kode → `__default__` grup → jenis grup → `__default__` PT → jenis PT; lapisan PT hanya teks pembuka/penutup/footer, tempat & tanggal, slot tanda tangan, tanda air — kunci lain → 400 "Bagian ini hanya bisa diatur untuk semua PT: …"; indeks unik wajib `uq_doctype_entity`; migrasi `scripts/migrate_kpt6_template_pt.py`, bawaan lapor, data nyata = H3). Token naskah `{{rekening_bank}}` (penyedia yang bisa diganti `register_token_provider`; bawaan: tepat satu rekening bank aktif PT → "{bank} {nomor} ({nama})", selain itu kosong — diganti PM-T2). Kop, contoh, pratinjau, dan cetak dokumen mengikuti penugasan PT pengguna (403 di luar penugasan; kop cetak = PT pemilik dokumen). Mesin cetak dasar (`render_order_html`) tanpa logo memakai logo & nama kop PT, bukan "Kain Nusantara". Layar: Template Dokumen › Desainer PDF — blok hanya-baca **Identitas di kop** + **Ubah di Profil PT**, kotak **Kop PT ini masih memakai teks lama** (**Pakai data Profil PT** / **Salin teks kop ke Profil PT**), pemilih **Berlaku untuk** (Semua PT / satu PT; tanda "khusus PT ini" + **Kembali ke aturan semua PT**); Profil PT — tiga isian baru.
- 2026-11-14 KP-T1 (profil PT jujur dan bisa diubah): isian master PT yang tidak dibaca mesin dibuang dari wizard, detail, skema, dan jawaban API (skema penomoran, penanggung insentif, templat bagan akun, induk grup, awal tahun fiskal, mata uang master). Tahun buku dan mata uang punya satu sumber — kunci Pusat Pengaturan `finance.fiscal_year_end_month` / `finance.base_currency` lapisan PT — tampil di detail PT (bagian **Tahun buku & mata uang**, sumber "mengikuti pengaturan grup"/"khusus PT ini", tombol Ubah = editor baku) dan dipilih di wizard (bawaan nilai grup). Tindakan **Ubah status PKP** (izin `entity.update`): status baru, tanggal berlaku (hari ini/mundur = langsung, maju = dijadwalkan; job harian `entity_tax_status_due` 00.05 + saat aplikasi menyala), alasan wajib, NPWP bila menjadi PKP, pratinjau dampak (pesanan berjalan tetap memakai hitungan pajak lama, dokumen sejak tanggal berlaku, faktur terbit, tarif PPN/e-faktur PT yang mulai/berhenti dipakai); jadwal bisa dibatalkan; riwayat `tax_status_history`. `PATCH` tidak lagi mengubah status PKP. Validasi: NPWP 15/16 digit, persen kepemilikan > 0 dan ≤ 100, PT induk ya/tidak — hanya isian yang dikirim dan berubah. Bagian **Grup & konsolidasi** (PT induk + persen kepemilikan, belum memengaruhi angka — PK-31). Skrip `scripts/migrate_kpt1_profil_pt.py` (bawaan lapor; `--apply` mengisi persen 100; data nyata = keputusan pemilik).
- 2026-11-14 KP-T3: Pengaturan › Persetujuan › Aturan Persetujuan hanya menawarkan pilihan yang dipakai mesin — jenis "Diskon (%)" dan peran "Owner" dibuang (server menolak, benih tanpa `discount`; data lama dirapikan `scripts/migrate_kpt3_aturan_persetujuan.py`, bawaan hanya-lapor). Bagian baru **Jenjang yang berlaku** per PT (`GET /api/approval-rules/effective`, izin `settings.view`): sumber aturan (grup / khusus PT / belum ada), jenjang tingkat 1 + jenjang tambahan (`approval.extra_levels`), aturan grup yang tidak dipakai, dan peringatan celah, tumpang tindih, aturan PT yang lebih longgar dari grup, peran tak dikenal; peringatan yang sama muncul setelah simpan. Isi `approval.extra_levels` diperiksa saat disimpan (peran harus ada, nilai minimal ≥ 0). Mesin persetujuan tidak berubah (pemilih aturan satu fungsi `config_service.approval_pool`).
- 2026-11-14 PK-46 (langkah 1–4; isi tabel menunggu pemilik, titik henti H4): tabel PPh 21 (tarif efektif bulanan A/B/C, kategori per status PTKP, PTKP setahun, tarif pasal 17, biaya jabatan) = enam pengaturan **bertanggal berlaku** di Pengaturan › SDM & Penggajian (`hr.pph21.*`, `hr.ptkp_table` kini aktif); slip dihitung dengan tabel yang berlaku pada akhir periode gajinya (`hr_payroll_service.aturan_pph21`), jadi slip periode sebelum tanggal berlaku tetap memakai tabel lama walau dihitung ulang. Sifat registry `bertanggal` (tidak diproyeksikan ke `system_settings`) dan format `tarif_berjenjang` (batas naik, baris terakhir tanpa batas, tarif 0–100, kategori A/B/C wajib). Bawaan = isi kode lama apa adanya (`backend/data/pph21_bawaan.py`, belum diverifikasi); pemuat berkas pemilik `scripts/muat_pph21_terverifikasi.py --dry-run|--apply`.
- 2026-11-14 KF-T3 (layar = nilai yang dipakai mesin): **penimpaan terdaftar** `services/config_overrides.py` (`PENIMPA`: PT bukan PKP → tarif PPN 0; “Wajib transfer sebelum menjual stok PT lain” → izin stok PT lain mati; batas poin Master Grade Mutu → ambang grade A/B) — `value_of`, `GET /api/config/effective` dan `/explain` kini sama dengan pembaca lama; jawabannya memuat `stored_value` + `overridden_by`, lapisan `override` menang di jejak lapisan. Kartu Pengaturan menampilkan lencana **Ditimpa**, “Ditimpa oleh: … Nilai yang tersimpan (…) tidak dipakai.” + **Buka sumbernya**. **Jadwal**: perubahan berjadwal diterapkan begitu jatuh tempo oleh pembaca lama (`config_resolver.ensure_due_applied`, nol kueri tanpa jadwal tertunda) dan job penjadwal `config_apply_due` (“Aktifkan Pengaturan Terjadwal”, 5 menit); **pembatalan jadwal** `POST /api/config/values/cancel-scheduled` (penanda `config_values.cancelled_*`, riwayat “dibatalkan”, tombol **Batalkan jadwal** + alasan untuk kunci berisiko tinggi; baris jadwal menyebut cakupan Global/nama PT). Nilai khusus PT kini dipakai: termin bawaan pesanan (`config_service.default_payment_term_code`), satuan bawaan produk baru (PT aktif pembuat), ambang tahap PO macet (per PT tiap PO), kebijakan penerimaan satuan pemasok & lebih-dari-sisa (PT tugas), toleransi konversi satuan (`load_engine`/`check_variance` ber-`entity_id`, PT dokumen), kebijakan lot saat inspeksi QC (PT pemilik roll). `notif.low_stock_division` hanya lapisan grup; `payment.plan_tolerance_rupiah` dan `case.holding_case_after_days` minimum 1 (0 tidak lagi diganti diam-diam); `tax.efaktur_enabled` tidak dipakai (e-Faktur Pusat Pajak = status PKP). Pemeriksa kesehatan pengaturan diperketat (`config_health._mentions(ref, key)`: fungsi rujukan wajib ada, hanya badannya yang dipindai, daun saja tidak cukup); 89 rujukan pemakai diarahkan ke pembaca nyata.
- 2026-11-14 KF-T2 (kunci pengaturan mati, ganda, tersembunyi): **batas retur umum** (`returns.customer_window_days`, `supplier_window_days`, `supplier_reminder_days`, `bill_first`, `grade_price_factors`; izin `sales_return.policy`) dan **aturan jadwal bayar antar-PT** (`interco_payment.allow_netting`, `require_full_payment`, `cutoff_day`, `payment_day`, `basis`, `reminder_days`; izin `entity.update`) kini kunci Pusat Pengaturan berlapis grup → PT dengan riwayat (dibaca semua pengguna, `sensitif_baca=False`); nilai lama di `system_settings` terbaca sebagai lapisan "pengaturan lama" tanpa migrasi. Layar Kebijakan Retur (bagian "Batas retur umum") dan Antar-PT › Jadwal Bayar ("Aturan jadwal bayar") memakai kartu Pusat Pengaturan; `PUT /api/settings` dimatikan (410). Akun titipan, biaya bank, dan bunga rekonsiliasi bank dibaca dari Pemetaan Akun (`kas_bank.titipan_dana`, `kas_bank.beban_bank`, entri baru `kas_bank.pendapatan_bunga`); tiga kunci `bank.*_account_code`, `contra_bon.qty_tolerance_percent`, dan `lot.number_format` berstatus tidak dipakai beserta alasannya; skrip pindahan `scripts/migrate_kft2_akun_bank.py` (bawaan lapor; `--apply` di data nyata = keputusan pemilik). Cadangan kode saat dokumen pengaturan tidak lengkap = bawaan registry (`config_registry.default_of`) untuk 10 baris KF-06.
- 2026-11-14 KF-T5 (aturan khusus per pelanggan dan per barang): bagian **Aturan khusus pelanggan ini** di detail pelanggan (sesudah Kontrol Kredit) dan **Aturan khusus barang ini** di ubah barang (Master Produk) — komponen `features/settings/config/ScopedRulesSection.jsx` — mengatur 8 kunci yang mesin baca per pelanggan (`ar.denda_rate_pct_per_month`, `ar.grace_days`, `payment.penalty_mode|base|cap_pct`, `payment.variance_tolerance_rupiah|underpay_default|overpay_default`) dan 3 kunci per barang (`cutting.remnant_threshold|remnant_grade|waste_limit_pct`): status "Mengikuti aturan PT" / "Khusus … ini", Atur khusus, Kembali ikut aturan PT; izin = izin kunci itu (`settings.manage`). Server: `_assert_scope_write` membuktikan pelanggan/barang ada (404) dan PT pelanggan dalam cakupan pelaku (403), lapisan pemasok/dokumen 400; `GET /api/config/effective?scope=customer|product` (`layer_value`, `inherited_value`); `GET /api/config/layers` (pelanggan/barang beraturan khusus, bernama, ≤ 200); riwayat menyebut nama sasaran. Kartu Pusat Pengaturan: "Bisa dibedakan per pelanggan — n pelanggan diatur khusus" (klik = daftar). `allocation.lot_mode` dan `allocation.dye_lot_strict` tidak lagi berlapis pelanggan — per pelanggan diatur di kartu pelanggan (Kebijakan lot).
- 2026-11-14 KF-T4 (Pengaturan berbahasa awam, berkelompok rapi, bereditor layak): registry **13 kelompok bersub-judul** (`config_registry.GROUPS[].sections`, `advanced` = "Lanjutan (teknis)"; `GROUP_ALIASES` menerima id lama di `E(group=…)`, `by_group`, `GET /api/config/effective?group=`, tautan layar); tiap kunci ber-`section`; tema lintas kelompok `themes_for` (Persetujuan · Pengingat & batas waktu · Toleransi selisih). Teks 383 kunci ditulis ulang (Lampiran A audit + glosarium `KN_32` §9.3; arti angka 0, satuan) dan dijaga **`scripts/guardrails/verify_config_text.py`** (INV-CFG-TXT, 0 pelanggaran, gate statik). Tombol "Default" dihapus: **Ikuti nilai grup** (cabut nilai PT) / **Pakai nilai bawaan sistem** (grup) / "… untuk PT ini", berdialog; `values/reset|clear` kunci berisiko tinggi tanpa alasan → 400 (tidak ada alasan otomatis). Editor tanpa mengetik kode (`items`: centang peran/pilihan, daftar berurutan, deret angka menaik, daftar teks; `ref`: syarat bayar/satuan/departemen dari master + validasi server; `grouped_list`; tanggal; teks berbaris; rupiah berpemisah ribuan; `edit_at` untuk kunci yang diubah di layar lain). Server memvalidasi isi daftar, pesan galat memakai label; pencarian mencakup contoh, sub-judul, dan padanan kata dua arah; `scope=global` = nilai grup + `entity_overrides`; riwayat bersaring kelompok/orang/tanggal/halaman (`total`). "Coba dulu" pajak & QC memakai rumus mesin (`config_service.ppn_breakdown`, `qc_inspection_service.thresholds_from`; PKP dari profil PT). Tautan langsung membaca `configKeyIndex.json` (`scripts/gen_config_key_index.py`); dua tab (Aturan Dokumen, Penerima Notifikasi) menjadi alias sub-judul Persetujuan.
- 2026-11-14 KF-T7 (nilai bisnis yang ditulis mati menjadi pengaturan): 26 kunci baru (`backend/config_catalog_nilai.py`, izin `settings.manage`, bawaan = nilai yang berjalan sebelumnya) dibaca mesin lewat `services/nilai_pengaturan.py:nilai` (galat baca = bawaan registry): **kredit** `ar.overdue_block_days` (14 hari) dan `ar.credit_warning_pct` (80 %) per PT pelanggan — satu pembaca `customer_service.credit_thresholds` + satu rumus `credit_status` untuk kartu pelanggan, umur piutang, dan pemeriksaan kredit pesanan; **penjualan** `sales.reservation_days` (3 hari, `inventory_service.reservation_expires_at`), `sales.group_sales_max_members` (2), `sales.special_order_margin_pct` (30 %; migrasi sekali dari `system_settings{scope:"special_order"}`, penanda `kft7_margin_pesanan_khusus`), `sales.special_order_multi_item_min` (2), `sales.sample_catalogue_base_qty`/`soft_qty` (1/2 yard); **stok** `inventory.low_stock_default_qty` (100; pemberitahuan stok menipis barang tanpa titik pesan ulang + "Stok rendah" K-04), `inventory.stock_analytics.trend_window_days`/`trend_band_pct` (30 hari/10 %), `inventory.split_roll_max_length` (150), `putaway.close_reason_min_chars` (10); `notif.reservation_expiry_warn_hours` (24 jam; juga kartu "segera berakhir" dasbor pesanan); **penerimaan** `receiving.dn_profile_min_confirmed`/`min_share_pct` (3/80 %); **mutu** `qc.inspection_interval_yard`/`min_points` (15 yard/10 titik per PT), `qc.hold_reason_min_chars` (15); **pembukuan** `finance.rounding_tolerance_rupiah` (Rp 1), `periode.suspense_reason_min_chars` (5); **tanda tangan** `esign.otp_ttl_minutes`/`max_attempts` (10 menit/5 kali). Kelompok baru **Keamanan akun & sesi** (`keamanan.maks_salah_sandi` 5, `lama_kunci_menit` 15, `umur_sesi_jam` 24; layar Integrasi & Sistem › AI & Tampilan) — umur sesi dicatat di sesi (`sessions.ttl_hours`) sehingga sesi lama tidak berubah. Sub-judul baru: "Peringatan & blokir kredit", "Pesanan khusus & katalog sample", "Tanda tangan elektronik". Ambang Rp10 jt pesanan khusus tidak didaftarkan (sudah di Aturan Persetujuan sejak KP-T4); cadangan kode `returns.*` (KF-T2) dihapus.
- 2026-11-13/14 (blueprint `docs/blueprint/`, laporan `docs/reviews/2026-11-13/hasil/`): PK-01 garis dasar gate + 256 temuan di tracker; PK-02 kerangka uji `backend/tests_mem/` (database tiruan); PK-05 bayar hutang lewat satu pintu niat bayar (`ap_payment_intents`): periksa tanpa tulis → niat → faktur → kas (rekening wajib, milik PT tagihan) → dokumen kontrabon berversi → jurnal tahan-gagal; kunci idempotensi pada bayar faktur/kontrabon; niat menggantung bisa dilanjutkan/dibatalkan dari form. PR-T9: izin peran bawaan tidak lagi ditimpa saat server start (cabut/atur ulang lama jadi migrasi sekali-jalan tercatat di `permission_settings.migrations_applied`); peran kustom ikut izin baru peran dasarnya bila modulnya belum diubah, selain itu tombol "Ikuti peran dasar". KF-T1: Pusat Pengaturan — ubah = izin kunci (`settings.manage`, `inventory/goods_receipt/makloon.configure`, `rnd.manage`, …; tanpa jalur nama peran), baca = `settings.view` atau yang boleh mengubah kunci itu; `GET /api/settings/effective` tanpa `settings.view` hanya memuat kunci `sensitif_baca=False`. PR-T2: wewenang yang dulu lewat nama peran (`require_role` dihapus, daftar peran di handler) kini izin; enam modul akses baru — Pengawasan Tim Sales & Kredit, HPP & Margin Produk, Beranda Manajer, Kebersihan Data & Alat Sistem, Perangkat RFID & Handheld, Asisten Tanya KN (izin per templat laporan) — plus aksi baru `rnd.manage_org/report/extend_rounds`, `warehouse.configure`, `accounting.reopen`, `inspection.release`, `product.retire`, `sales_return.treat_cutloss`, `od_pricing.unlock`; migrasi sekali `prt2:gerbang-peran` memberi izin setara kepada peran bawaan & kustom yang ada (jejak `role_gates_migrated`); kolom biaya/HPP mengikuti `costing.view`.
- 2026-11-14 PK-19 (SL-05, SL-06, SL-08, SL-14, FX-05, FX-06, FX-07, IA-07 — satu fungsi alokasi pembayaran pesanan): uang hanya menempel ke `sales_orders.payments[]` lewat `services/ar_allocation_service.py` (`validate_targets` → pelanggan sama 400, PT sama 403, status pesanan hidup 409, nominal ≤ sisa tagihan 400; `allocate` bersyarat Σ ≤ total + id baris tetap `pay_` SHA-1 sehingga aman diulang; kalah balapan 409) untuk kwitansi (porsi `kas` dulu lalu `deposit`), alih deposit, titipan bank, saldo kredit, nota kredit retur/per roll/amandemen, hapus sisa, dan kasus keuangan. Tiap baris berjenis (`kind`; baris lama dibaca `payment_kind` dari `method`). Pembatalan kwitansi, keputusan selisih, penebusan saldo kredit, dan nota kredit **menambah baris pembalik bertanggal** (`reverses`/`reversed_by`) — tidak menghapus; pembalik yang membuat terbayar negatif (sudah dipindah lewat kasus) → 409. Batal kwitansi memakai niat `void_intent` (langkah bertanda, kunci dilepas di `finally`, ulang meneruskan); keputusan selisih: niat dulu (`variance.decision_id` bersyarat masih kosong, keputusan `pending` → `done`/`failed`/`reversed`, ulang dengan pilihan sama meneruskan, berbeda 409), alih deposit per baris (gagal → deposit baris itu kembali), refund deposit-dulu lalu kas (kas gagal → deposit kembali); jurnal keputusan & pembaliknya lewat pintu tahan-gagal, jenis Posting Gagal baru **Keputusan Selisih Bayar**. Batal tutup sisa hutang kini membalik Dr 4-9000 / Cr 2-1100 dan membuka lagi fakturnya; sisa faktur (`bill_financials`) mengurangkan potongan pemasok. **"Simulasi Pembayaran" dimatikan**: `POST /api/sales-orders/{id}/simulate-payment` selalu 410 ("Catat pembayaran lewat kwitansi"), tombolnya di rincian pesanan dihapus.
- 2026-11-14 KM-T1 (a) (jalur baru; K-19, K-20, K-21, K-23, K-24 — data dasar Meja Insentif, pengalihan jalur lama di serah-terima b): **target per PT** (`sales_targets` berkunci PT × sales × jenis periode × periode, indeks unik `uq_target_pt_sales_periode`; triwulan & tahun = angka tersendiri mengikuti tahun buku PT; sales = akun aktif mana pun yang ditugaskan di PT), **komponen insentif** per PT (`incentive_components`, kode unik per PT), **definisi angka** berversi (`incentive_definitions`; empat kunci `insentif.dasar_omzet` · `isi_pencairan` · `pemilik_angka` · `harga_acuan`, izin `incentive.configure`), dua **fakta turunan** `fact_shipment_sales` (omzet terkirim per surat jalan/retur/koreksi/pesanan lama × baris × sales, nilai = aturan jurnal pendapatan per surat jalan, pembagian tim sampai sen) dan `fact_collections` (tiap baris `payments[]` × sales, jenis sumber dana dari `payment_kind` PK-19, pembatalan = pembalik di bulan batal) — `services/incentive_facts.py` (`rebuild`, `sync`, `ensure_fresh`; tugas `incentive_fact_sync` 5 menit & `incentive_fact_nightly` 02.30), **pencocokan** INV-KM-1 omzet = buku besar, INV-KM-2 pencairan + kas belum dialokasikan = kwitansi = kas masuk, INV-KM-3 fakta = bangun ulang (`verify_data_integrity.py` lapisan `incentive`); router `/api/incentive/*` (izin baru `incentive.view` Admin·Manajer·Finance, `incentive.configure` Admin·Manajer; modul akses "Kinerja & Insentif"); layar SDM › Kinerja & Insentif › **Target & Aturan** (`IncentiveSetupView`; tab lama `incentive-rates` kini "Komisi Otomatis").
- 2026-11-14 KM-T1 (b) (KM-01, KM-03, KM-06 — pengalihan jalur lama): `create_order` memotret **harga pembanding** di semua baris (`list_price` harga daftar PT/umum + `list_price_source`, `global_price`, `floor_price`/`floor_from` dari `price_guard_service.floor_for`) dan **pemilik angka** `sales_attribution` (K-21); `analytics_facts.build_rows` membaca potret itu (mode tim); serah-terima pelanggan mengganti PIC `customers.sales_team` dan hanya ke akun `sales_roster` PT pelanggan; `POST /api/sales-targets` lama diteruskan ke `incentive_targets.save_target` (`period_type = "month"`, PT konteks); skrip data lama `scripts/migrate_sales_targets_km_t1.py`, `scripts/backfill_order_price_refs.py` (baca-saja bawaan; data nyata = H3).
- 2026-11-15 KM-T2 (layar Capaian; K-19, K-20, K-21, K-23, K-24 — hanya baca, tanpa koleksi baru): `services/incentive_achievement.py` + `GET /api/incentive/achievement` (per sales/pelanggan/kategori/sumber harga; periode bulan·triwulan·tahun·rentang ≤ 366 hari, pembanding periode sebelumnya / tahun lalu, kumulatif tahun buku; target, omzet menurut `insentif.dasar_omzet`, retur, omzet bersih, % capaian, uang masuk menurut `insentif.isi_pencairan`, sisa piutang & lewat tempo per surat jalan, realisasi harga/potongan/di bawah acuan menurut `insentif.harga_acuan`, margin, pelanggan baru, pesanan, catatan data; pemilik angka menurut `insentif.pemilik_angka`; pencocokan INV-KM-1/2 per bulan; "Semua PT" → 400), `…/sources` (dokumen di balik satu sel, berhalaman, jumlah = angka sel), `…/export` (.xlsx Definisi · Capaian · Dokumen); izin baru `incentive.view_margin` (Admin, Manajer); tab pertama SDM › Kinerja & Insentif › **Capaian** (`CapaianView`, panel telusur `CapaianSourcesPanel`, bilah jumlah pilihan, tampilan tersimpan di peramban `kn.capaian.tampilan.<id>`).
- 2026-11-15 KM-T3 (KM-05, K-25 — Lembar Insentif, dokumen keputusan; belum menjurnal dan belum menyentuh gaji, KM-T4): koleksi `incentive_sheets` (satu lembar per PT per periode bayar, nomor `{KODE PT}/LIN-…`; baris per sales × komponen × periode dasar), **nominal diketik orang** (server tidak pernah mengisi), angka dasar tiap baris **dipotret** dari pengumpul Capaian (`incentive_achievement.angka_sales`) bersama versi definisi angka PT dan tidak dihitung ulang sesudah disahkan (`drift` = perbedaan dengan keadaan sekarang, bahan baris penyesuaian); status draf → diajukan → disahkan (pemutus boleh mengoreksi nominal dengan catatan; `amount_prepared`) · dikembalikan (alasan) · dibatalkan (alasan); satu (sales, komponen, periode dasar) sekali di lembar yang berlaku (indeks unik wajib `uq_isheet_active_key`); koreksi sesudah disahkan = baris penyesuaian (boleh negatif, wajib rujukan & catatan); kontrol dua orang `kontrol.lembar_insentif.min_orang` / `.batas_nominal` (bawaan satu orang) + Aturan Persetujuan jenis `incentive_sheet`; antrean Pusat Persetujuan "Lembar insentif menunggu pengesahan"; ekspor `.xlsx` Lembar · Potret; izin baru `incentive.prepare` (Admin, Manajer, Admin Sales, Finance) dan `incentive.approve` (Admin, Manajer); tab SDM › Kinerja & Insentif › **Lembar Insentif** (`IncentiveSheetsView`, rincian `IncentiveSheetDetail`) dan tombol "Buat lembar insentif dari tampilan ini" di Capaian; tab "Skema (Arsip)" tidak lagi tampil di bilah tab (batas enam tab), layarnya lewat tautan di Lembar Insentif.
- 2026-11-15 KM-T4 (KM-07, PY-06; K-13, K-22, K-26 — Lembar Insentif ke gaji & buku besar, komisi otomatis mati per PT): sakelar per PT `hr.payroll_commission_mode` mendapat pilihan **`sheet`** "Dari Lembar Insentif yang disahkan" (bawaan tetap `accrue_then_settle` = perilaku hari ini; H5: nilai PT nyata diubah pemilik), satu pembaca `hr_payroll_service.commission_mode`; `off`/`sheet` → komisi mesin 0 di slip (mesin tidak dipanggil), akrual manual 409. Di PT bermode `sheet` pengesahan lembar = PERIKSA (sales tertaut karyawan aktif, komponen gaji `INSENTIF` aktif di PT induk, tanggal jurnal = akhir bulan periode dasar paling akhir, periode terbuka) → NIAT `approving` → masukan gaji `INSENTIF` per baris (antrean PY-T1, PT induk karyawan) → jurnal Dr Beban Insentif / Cr Hutang Insentif lewat `post_durable` (gagal → Posting Gagal jenis `incentive_sheet`); jurnal gaji melunasi Dr Hutang Insentif sebesar baris lembar (bukan beban kedua); sesudah posting baris lembar `paid_run_id`, lembar lunas `paid`; anulir gaji melepasnya. Sales yang menjual di PT lain: **tagihan insentif antar-PT** `interco_charges` (`ICC-`, Dr Piutang antar-PT di jurnal gaji PT induk, jurnal PT lembar Dr Hutang Insentif / Cr Utang antar-PT lewat pembantu jurnal kembar; pelunasan `POST /api/interco/charges/{id}/settle` kas kembar + jurnal kembar; ikut saldo non-dagang & eliminasi). Invarian INV-KM-4 (hutang insentif = baris lembar belum dibayar) dan INV-KM-5 (sisa tagihan = piutang = utang antar-PT). `GET /api/incentive/switch-readiness` + kartu **Kesiapan beralih ke Lembar Insentif** di Target & Aturan (tanpa tombol alih). Layar: lencana jurnal + "Lihat jurnal" + "Dibayar lewat {proses gaji}" + pita PT belum dialihkan di rincian lembar; daftar "Tagihan insentif antar-PT" + pop-up "Catat pelunasan" di Antar-PT › Pinjaman Antar-PT; isian "Satuan" tarif komisi dicabut (`commission.incentive_unit` tidak dipakai).
- 2026-11-15 KM-T5 (K-22, K-46 — kartu "Capaian & Insentif Saya"; layar insentif lama dipindah/dihapus): `GET /api/incentive/me` (cukup login, data milik sendiri; PT aktif, sales = pelaku) — capaian bulan itu dari pengumpul Capaian (omzet bersih vs target, uang masuk vs target, realisasi harga; tanpa margin & piutang), baris lembar insentif **yang sudah disahkan** milik pelaku (periode bayar = bulan itu) + potret angka dasarnya, dan komisi berjalan hanya untuk PT yang masih bermode komisi otomatis. Kartu `MyIncentiveCard` di Beranda Sales, Profil Saya (di bawah slip, hanya bila berisi), HP Penagihan & Target › Target & Insentif, dan HP Beranda (PT Lembar Insentif). PT bermode `sheet`/`off`: Beranda Sales tanpa mesin komisi (`commission` null; kartu Komisi MTD/Proyeksi/Capaian Target Penagihan, rincian & tren komisi diganti kartu baru), `/api/sales/commission[-history]` 409, kartu "Insentif Sales" beranda admin = baris lembar disahkan belum dibayar ("Belum dibayar"). Daftar sales (`/api/sales-users`, papan peringkat, peringkat saya) = `sales_roster` PT. Layar lama: tab SDM › Kinerja & Insentif "Kinerja Sales", "Komisi Otomatis", "Skema (Arsip)" dicabut (alias ke Capaian / Target & Aturan); tarif per kategori, bawaan komisi, jenjang per sales, dan akrual bulanan pindah ke bagian **"Komisi otomatis (cara lama)"** di Target & Aturan — tampil hanya untuk PT yang belum beralih ke Lembar Insentif; `SalesForceDashboard`, `IncentiveSchemeEditor`, `IncentiveRatesEditor` dan `GET`/`POST /api/sales-targets` dihapus.

- 2026-11-16 MP-T1 (K-57, K-65, K-70, K-71, K-73 — Rute Produk): koleksi `product_routes` per artikel per PT (pengecualian per varian, satu rute utama); langkah beli dari pemasok · makloon per tahap · produksi sendiri, tahap asal/hasil dari Master Tahapan Proses dan rantai wajib bersambung; tab **Rute** di Master Produk (pilihan tahap/mitra/kontrak/bahan tersaring); izin `product_route.update` (Admin, MD, Manajer); putusan R&D pemenang pemasok melahirkan rute "Beli dari …"; rilis R&D wajib rute utama (`rnd.release_requires_route`); cek jalur PR/PO/SPK membaca rute lebih dulu, sumber restock hanya cadangan; skrip rute awal `backend/scripts/mpt1_rute_awal.py` (data nyata = H3).
- 2026-11-16 MP-T2 (K-57, K-59, K-61 — satu wizard SPK makloon membaca rute): pintu Pesanan Pembelian › Buat › makloon kini membuka wizard yang sama dengan tab Order Makloon (modal lama dihapus); "Isi dari rute utama" mengisi bahan, qty bahan (dihitung mundur dari resep/susut kontrak), langkah, mitra, kontrak, resep; pilihan tahap tiap langkah hanya yang menerima tahap bahan masuknya, hasil disaring tahap; server menolak SPK baru yang tahapnya tidak sambung; SPK draf boleh tanpa mitra, kirim bahan ditolak sampai mitra diisi lewat rincian SPK; prefill PR membaca rute lebih dulu.
- 2026-11-16 MP-T3 (K-65, K-68, K-70, K-72 — R&D tersambung ke mitra makloon): sample labdip/proofing/handfeel boleh dikirim ke mitra makloon yang mengerjakan prosesnya (labdip → celup, proofing → printing; daftar `GET /rnd/samples/{id}/partner-options`); pemenang mitra makloon melahirkan kontrak makloon (tarif per proses atau borongan) + rute utama "<tahap> di <mitra>" dengan bahan = varian kain dasar bertahap asal; sumber restock artikel "makloon"; kain dasar proofing wajib PFP & jenis kain sama dengan target (menyimpang dengan alasan); pesan desain "sudah disetujui tetapi berkas final belum diajukan"; produk membawa `color_id`.
- 2026-11-16 MP-T5c (K-77): izin `purchase_order.create_bahan` "Buat PO bahan" bawaan MD — PO hanya untuk barang bertahap di pengaturan `purchasing.material_purchase_stages` (bawaan greige/PFD/PFP); tab Pesanan Pembelian untuk MD dengan tombol "Buat PO bahan".
- 2026-11-16 MP-T4a (K-62, K-66, K-67, K-69 — mekanisme makloon tanpa jurnal baru): "Teruskan ke <mitra berikut>" di rincian SPK (MD) — hasil langkah dikirim langsung dari mitra ke mitra langkah berikut (roll di mitra, nilai WIP pindah langkah, jurnal terima+kirim yang sudah ada); rincian roll boleh kosong (satu roll gabungan); klaim divalidasi saat diajukan (hanya langkah diterima; potong bon ≤ sisa tagihan jasa); tolak pengajuan klaim = kembali perlu tindakan (SPK tetap Sebagian); tolak QC hasil makloon membuka klaim langkah itu. MP-T4b (jurnal: hutang jasa saat faktur dicocokkan, hasil klaim ke biaya roll, borongan per SPK) tahan H4/H5.
- 2026-11-16 MP-T5a/5b (K-74, K-75): surat jalan kirim bahan makloon `SJM-` per pengiriman (dari gudang atau diteruskan dari mitra) berisi daftar roll + peruntukan, cetak `makloon_sj`; SJ transfer dicetak per roll bila tersedia; SPK berbahan greige/PFD/PFP wajib peruntukan (pelanggan/toko/stok; pengaturan `makloon.peruntukan_wajib_tahap`).
- 2026-11-16 MP-T4b (K-78…K-81): sakelar per PT `makloon.jasa_jadi_hutang` (bawaan cara lama `saat_terima`) — mode `saat_faktur`: jasa makloon ke GR/IR 2-1150 saat hasil diterima, hutang lahir saat faktur mitra dicocokkan ("Cocokkan faktur" di rincian SPK); klaim mengurangi biaya roll yang masih di stok (Cr 1-1300), roll di mitra Cr 1-1350, roll terjual Cr 4-9200. Borongan: kontrak basis lot yang dipakai beberapa langkah ditagih sekali di langkah terakhir.
- 2026-11-16 MP-T4b K-82: semua PT memakai "jasa makloon jadi hutang saat faktur" (bawaan registri `saat_faktur`); Hutang › GR/IR kini juga berbaris per SPK makloon (tautan SPK, tagihan menunggu faktur, petunjuk "Cocokkan faktur"); potong tagihan susut di mitra boleh dari tagihan yang menunggu faktur (Dr GR/IR).
- 2026-11-23 KA-1…KA-11 (komisi per artikel; rancangan `docs/superpowers/specs/2026-11-23-komisi-per-artikel-design.md`, rencana + hasil `docs/superpowers/plans/2026-11-23-komisi-per-artikel*.md`; pemilik: pendekatan A, per artikel + pengecualian varian 1.a, aturan ikut tanggal pesanan 2.a): komisi otomatis kini bertarif **varian → artikel → kategori** (PT dulu lalu Semua PT; `incentive_rates` + `template_id`/`product_id`/`rate_key`, indeks `uq_incentive_rate_key`), dikalikan **pengali harga** (kunci PT `commission.price_basis` bawaan "Diskon baris (cara lama)" · `commission.price_bands` pita selisih dari harga acuan `insentif.harga_acuan` · `commission.price_source_rules` pengali tetap untuk harga khusus / harga pelanggan / pesanan khusus; artikel boleh berpita sendiri) dan **pengali capaian** opsional (`commission.achievement_*`, bawaan mati; target bulanan, bulan uang masuk, jenjang akhir bulan). Aturan tiap baris **dipotret saat pesanan dibuat** (`sales_orders.items[].commission_rule`; pesanan lama dipotret sekali saat aplikasi pertama menyala sesudah rilis); jenjang bulan **dibekukan sesudah jurnal akrual** (`commission_period_rules`, terikat `journal_id`). Mode gaji baru `hr.payroll_commission_mode` = `auto_and_sheet` "Komisi otomatis + Lembar Insentif (keduanya dibayar)". Satu tab **SDM › Kinerja & Insentif › Skema & Tarif** (sumber insentif, pohon tarif kategori → artikel → varian, ubah banyak, Excel unduh/pratinjau/terapkan, pengali harga & capaian, batas margin, akrual bulanan, simulasi "coba dulu"); bagian "Komisi otomatis (cara lama)" di Target & Aturan dicabut. Kartu "Capaian & Insentif Saya" & Beranda Sales menampilkan rincian faktor per artikel (tarif + asal, pengali harga + alasan, pengali capaian, "dibatasi batas margin" tanpa angka margin). PT yang tidak mengubah apa pun mendapat angka sama persis (bawaan = tanpa perubahan perilaku; H5: sakelar PT nyata diubah pemilik). Uji: `backend/tests_mem/test_KA1…KA8_*.py`, `test_KA12_*` (perbaikan tinjauan akhir: simulasi "Aturan sekarang" vs "Dengan perubahan" tanpa potret, validasi penuh tarif, tarif Semua PT hanya peran lintas PT, tarif baru ikut kunci diskon PT — rancangan §8 butir 25–32), jest `kaSkemaTarif`, `kaRincianSales`, `kaTinjauanAkhir`; bukti mesin lama = baru: `scripts/komisi/banding_mesin_komisi.py`.
- 2026-11-29 G1-E SJ per muatan (paket SJ-1 + SJ-2; keputusan pemilik §O13; rencana `docs/superpowers/plans/2026-11-29-g1-e-sj-muatan.md`): **muatan** = satu SO × satu gudang × satu kendaraan = satu nomor Surat Jalan (`services/shipment_load_service.py`: kunci PT + nomor, kepala = dokumen terawal, "Pengiriman ke-n", tahap dari status logistik; dokumen `shipments` per barang tidak berubah). Jenis cetak baru **Surat Jalan** (`shipment`, sumber = kepala nomor; kop PT, pelanggan, kendaraan/sopir dari LG, "Pengiriman ke-n · SO", total roll & jumlah, tanpa harga) dengan **lampiran Daftar Kemasan** "Lampiran x/y" (30 roll per lembar; no roll, lot, warna, grade & berat bila ada); jenis `delivery_note` tingkat SO kini **Rekap Pengiriman** (daftar SJ + sisa per barang + status per roll, tidak ditandatangani); Daftar Kemasan tingkat SO dicabut; **Manifest Kendaraan** (`delivery_manifest`) dokumen resmi. Satu nomor SJ hanya naik satu pengiriman (baris bernomor sama ikut), `shipment_nos` unik, daftar SJ belum diangkut & Perjalanan Pesanan satu baris per nomor; `GET /api/shipments/loads`. Layar: daftar SJ per muatan + cetak di rincian pesanan & Ambil & Kirim, "Kirim satu muatan" aksi utama, Buat Pengiriman per nomor SJ. Tiga cetakan SJ HTML lama dipensiunkan (307 ke cetakan baru; mesin lama `surat_jalan` 410). Uji `backend/tests_mem/test_G1E_sj_muatan.py`, jest `g1eSjMuatan`.
- 2026-11-29 G1-B TAX-S (14-RB-04, O5-3): dokumen **Setor pajak** per PT (`tax_remittances`, `STP-`) di tab Pajak › PPN &
  PPh › Setor pajak — jenis dari pengaturan `tax.setor_pajak_jenis` (PPN, PPh 23, PPh 4(2), bisa ditambah), draf →
  posting (kas keluar + jurnal Dr hutang pajak / Cr kas-bank; akun dari Pemetaan Akun `pajak.*` berbawaan kosong — H4,
  posting ditolak sampai dipetakan) → batal = jurnal balik; kewajiban per masa dari buku besar; NTPN & lampiran;
  izin `tax_remittance.view/create/post/void`. Kas manual keluar berkata setor pajak (`tax.setor_pajak_kata_kas_manual`)
  ditolak dan diarahkan ke Setor pajak (dulu jatuh ke 6-4000). Rencana `docs/superpowers/plans/2026-11-29-g1-b-setor-pajak.md`.
- 2026-11-29 G2-E rantai artikel (MK-3, N11-01…03; keputusan pemilik §O11; rencana `docs/superpowers/plans/2026-11-29-g2-e-rantai-artikel.md`): "A yang sama" = keluarga **kain dasar** (jadi ← PFD/PFP ← greige ← benang) + **kain dasar pengganti** terdaftar di induk (isian baru di Ubah induk › Deskripsi & kain dasar). Pengaturan per PT `makloon.rantai_artikel` (bawaan **Tidak diperiksa** = hari ini · Periksa dan beri peringatan · Menyimpang wajib alasan dan izin) menegakkan: rute (R11 bersambung, R12 sekeluarga, R13 hasil akhir milik artikel) dan setiap SPK baru dari semua pintu (urutan tahap = ekor rute terdaftar, bahan/hasil sekeluarga, data belum lengkap); menyimpang di mode tegas wajib alasan + izin baru `makloon_order.deviate_route` (Admin, Manajer, Finance), tercatat di SPK (`chain_check`), linimasa, dan jejak audit. `makloon.tolak_produk_tanpa_tahap` (bawaan mati) menolak SPK berbahan/berhasil tanpa tahap. R11 juga melengkapi hasil langkah yang kosong sehingga rute buatan layar terbaca rencana SPK. Wizard › Ringkasan memeriksa rantai sebelum simpan; Alat data master › **Data rantai artikel** (produk tanpa tahap, artikel makloon tanpa kain dasar/rute, rute tidak sesuai). Skrip lapor `scripts/cek_data_2026_11_29_mk3_rantai_artikel.py` (H3). Uji `backend/tests_mem/test_G2E_rantai_artikel.py`, jest `makloonWizardRantaiArtikel`, `chainGapsPanel`.
- 2026-11-29 G2-F stok WIP di mitra (MK-4 dimajukan; tambahan pemilik 4, O10-1/O10-2; rencana `docs/superpowers/plans/2026-11-29-g2-f-stok-wip-mitra.md`): tab **Gudang › Stok & ATP › Stok di Mitra** — kain/benang di mitra makloon per mitra × SPK × tahap (dikirim, kembali ditahan, sisa qty & roll, umur, tenggat, janji & progres, perkiraan tiba, estimasi hasil, rantai SPK; nilai = bahan + jasa yang sudah diterima, hanya untuk pemegang izin lihat HPP; informasi saldo WIP makloon per PT). Tenggat langkah = tanggal kirim + lead time langkah/kontrak/mitra (dipasang saat kirim/teruskan); pengingat harian mendekati (`makloon.peringatan_sebelum_tenggat_hari`, bawaan 2) & lewat tenggat ke pemegang izin `makloon_order.update` (penerima bisa diatur). Catat progres (persen, jumlah selesai, janji kirim baru → perkiraan tiba) oleh pemegang izin baru `makloon_order.update` (bawaan Admin, Manajer, MD, Admin Gudang; Finance setara Manajer). Rantai lintas SPK dari roll hasil yang dikirim ke SPK berikutnya. Skor mitra: tepat waktu.
- 2026-11-30 G5-D rumus hasil/susut makloon (MK-5; tambahan pemilik 3 "rumus bisa di set, beda per artikel dan supplier";
  O12-1…O12-4; rencana `docs/superpowers/plans/2026-11-29-g5-d-rumus-makloon.md`): tab **Pembelian › Master Pembelian ›
  Aturan Hasil Makloon** — susut, barang sisa, dan hasil per satuan per tahap, boleh per artikel hasil dan/atau per mitra,
  bertanggal mulai (tidak berlaku mundur; versi baru / akhiri aturan / batal versi mendatang beralasan; izin ubah
  `makloon.configure`), dengan pembanding **hasil nyata** N bulan (`makloon.realisasi_jendela_bulan`, bawaan 6). Satu
  penyelesai untuk SPK baru, rencana dari rute, pratinjau Wizard, dan perkiraan: urutan sumber = pengaturan
  `makloon.urutan_sumber_hasil` (bawaan kontrak ber-artikel > aturan mitra × artikel > kontrak > aturan mitra > aturan
  artikel > aturan tahap > resep > susut standar; tabel kosong = angka lama), SPK memotret sumbernya. Isian opsional
  **Yard per kg** di induk produk (`makloon.konversi_berat_utama`, bawaan gramasi × lebar dulu; O12-3 menunggu MD). Tab
  **Gudang › Stok & ATP › Perkiraan Hasil Jadi** (izin baru `makloon_estimate.view`): dari stok, kain di mitra/SPK berjalan,
  dan PO bahan — terpisah — plus HPP per satuan jadi bagi pemegang izin nominal harga pokok; arah balik dari bahan; Tanya KN
  daftar `makloon_perkiraan`. Skor mitra tidak lagi mencampur satuan. Tanpa jurnal.
- 2026-11-30 G4-D pemantauan makloon (sisa MK-4; tambahan pemilik 4; rencana `docs/superpowers/plans/2026-11-29-g4-d-pemantauan-makloon.md`): tab Stok di Mitra kini juga **per artikel** (tabel + saringan; satu fungsi pengelompok `agregat_posisi` yang nanti dipakai rekonsiliasi MK-1 dan hasil/susut MK-5), **Riwayat progres** per SPK (siapa, kapan, isi) dengan **lampiran opsional** foto/PDF (≤ 3 per catatan; izin `makloon_order.update`), **Rantai artikel** benang → greige → PFD/PFP → jadi dengan posisi tiap mata rantai (di gudang · di mitra · menuju; stok gudang butuh izin lihat stok, nilai butuh izin lihat HPP), dan Tanya KN `makloon_status` memuat posisi + tenggat. Tanpa jurnal, tanpa pengaturan/izin baru.
- 2026-11-29 G2-D fondasi pengaturan 4a–4c (prinsip pemilik "nilai aturan bisnis jangan di-hardcode"; rencana
  `docs/superpowers/plans/2026-11-29-g2-d-pengaturan.md`): **4a** nilai yang dulu tertulis di kode menjadi kunci Pusat
  Pengaturan dengan bawaan = perilaku lama — kelompok umur hutang & GR/IR `ap.aging_buckets` (Hutang › Tagihan, Hutang per
  Pemasok, kartu pemasok, Menara Keuangan, GR/IR; judul kolom dari server), umur uang muka pelanggan memakai
  `ar.aging_buckets` (D-12 B), umur stok `inventory.stock_analytics.age_buckets` (Analitik Stok + analitik/Tanya KN),
  piutang kritis `notif.ar_overdue_critical_days`, masa tenang tagih `ar.followup_cooldown_days`, jendela tagih meja
  `ar.collection_horizon_days`, jendela Meja Kredit `ar.meja_kredit_{jatuh_tempo,kaji_ulang,riwayat}_hari`, antrean Hutang
  jatuh tempo & "Jatuh tempo n hari" kartu pemasok = `notif.ap_due_soon_days` per PT, jendela "Ditolak / dibatalkan"
  `sales.meja_ditolak_hari`, warna umur kartu meja `desk.umur_{jingga,merah}_hari` (server mencap `age_tone`), batas
  "cocok sempurna" kwitansi otomatis `bank.kwitansi_otomatis_selisih_rp`, batas nilai sisa makloon
  `makloon.batas_nilai_sisa_pct` (O9-6, dipotret di langkah), batas total kas keluar manual per hari
  `kontrol.kas_keluar_manual.batas_harian` (bawaan mati), batas PD terbuka satu angka grup (M9 b); sembilan cadangan
  `or N` → bawaan registry. **4b** `DEFAULT_GLOBAL_SETTINGS`/`DEFAULT_HR_SETTINGS` dibangun dari registry (satu sumber;
  tarif tidak berubah). **4c** konvensi kunci baru (izin, lingkup, bertanggal; penjaga INV-CFG-KONV) dan potret keputusan
  "butuh orang kedua" (`dual_control.potret_keputusan`, `kontrol_potret` di pengajuan kas keluar). Ditahan: modal
  kembalian, batas saldo kasir, jenis kas berdana tetap (butuh lingkup lokasi 4e + paket showroom). Skrip lapor
  `scripts/blueprint/lapor_pd_terbuka_grup.py` (H3). Uji `backend/tests_mem/test_G2D_T*.py`, jest `g2dUmurHutang`,
  `g2dUmurUangMuka`, `g2dWarnaUmur`.
- 2026-11-29 G2-C1 izin putus sendiri + Fase 0 izin (keputusan pemilik M7, O0-1; rencana
  `docs/superpowers/plans/2026-11-29-g2-c1-putus-sendiri.md`): hak **memutuskan dokumen sendiri** = izin per aksi kontrol
  dua orang (`putus_sendiri.<aksi>`, modul "Memutuskan Dokumen Sendiri", bawaan Admin, bisa diberikan ke peran lain)
  menggantikan pengecualian nama peran Admin di `services/dual_control.py`; aturan **satu-satunya pemegang izin** di PT
  boleh memutus sendiri (`kontrol.satu_pemegang_boleh_sendiri`, izin memutus per aksi di `config_catalog_kontrol`); jejak
  menyebut jalannya. Paket **longgar** M7: kas keluar manual & pengecualian retur keluar dari "Aksi yang selalu dua orang";
  selisih opname sampai toleransi per PT (`kontrol.selisih_kas.batas_nominal`, bawaan Rp5.000) dibukukan penghitungnya
  sendiri; pindah saldo tetap dua orang; isian VPS lewat `scripts/blueprint/lapor_kontrol_longgar.py` (lapor; H3).
  Fase 0 audit 06: izin baru `inventory.override_grade`, `logistics.view_pickup_code`; Performa Saya, permintaan internal,
  PIC kampanye, pencari sales asisten, pratinjau ringkasan, WebSocket pelacakan dari izin; layar (lonceng, PO, amandemen,
  kampanye, kunjungan, pelanggan, HP sales) dari izin / jawaban server / sifat peran (gerbang layar 18 → 4, sisa RFID H7);
  ratchet backend baru `scripts/guardrails/verify_role_gate_api.py` (INV-ROLE-03).
- 2026-11-29 G3-E2 penyusutan aset lengkap (AT-1, N7; keputusan pemilik §O6; rencana
  `docs/superpowers/plans/2026-11-29-g3-e2-penyusutan.md`): satu mesin hitung murni `services/depreciation_methods.py`
  — **garis lurus** (identik per sen dengan rumus lama), **saldo menurun** (tarif %/tahun) & **saldo menurun ganda**
  (24/umur) dengan pindah ke garis lurus bila lebih besar, **jumlah angka tahun**, **unit produksi** (kapasitas total +
  pemakaian per periode `POST /fixed-assets/{id}/usage`; tanpa pemakaian = dilewati beralasan, 0 = entri tanpa jurnal).
  **Kategori aset** = pengaturan tabel per PT `aset.kategori` (bawaan = 4 kategori lama, garis lurus 60 bln) yang mengisi
  metode/umur/nilai sisa %/tarif di form (bisa ditimpa per aset; potret `category_policy`); akun aset/akumulasi/beban per
  **kelompok akun** dari Pemetaan Akun (`aset.akun.<k>`, `aset.akumulasi.<k>`, `aset.beban.<k>`; tanpa pemetaan = ikut akun
  umum, perilaku lama). **Bulan pertama** per PT `aset.bulan_pertama` (+ batas tanggal; bawaan bulan perolehan), dipotret
  ke aset. **Ubah estimasi** prospektif `POST /fixed-assets/{id}/estimate` (umur/nilai sisa/metode mulai periode
  berikutnya, ruas baru berbasis nilai buku, riwayat; klaim penyusutan bersyarat revisi estimasi). **Penyusutan otomatis**
  job `depreciation_auto` per PT (`aset.penyusutan_otomatis` bawaan mati, `aset.tanggal_penyusutan_otomatis` bawaan 1):
  bulan lalu lewat `run_depreciation` yang sama (idempoten, bertanggal akhir periode, periode tertutup ditolak, Posting
  Gagal). Pindah antar-PT meneruskan metode & sisa kapasitas. Layar Aset Tetap: isian metode + pratinjau server, pop-up
  Jadwal (metode, riwayat estimasi, perkiraan, Ubah Estimasi/Catat Pemakaian), status otomatis di kartu Jalankan
  Penyusutan. Uji `backend/tests_mem/test_G3E2_T1…T8_*.py`, jest `g3e2Penyusutan`.
- 2026-11-29 G3-C inti visibilitas nominal (permintaan pemilik 29 Nov "nominal SO disamarkan untuk Admin Sales, kolom
  tetap ada"; keputusan M36–M42; rencana `docs/superpowers/plans/2026-11-29-g3-c-nominal.md`): modul akses **Visibilitas
  Nominal** (`nominal.harga_jual`, `nominal.harga_pokok`; sakelar + "Atur rinci"); tanpa kelompok, angkanya tampil
  **"Rp ••••"** di daftar/rincian/ringkasan status SO, sample, harga khusus, Pesanan Khusus, dasbor, meja (Admin Sales,
  Saya, Keuangan, MD, Gudang, Sample), pelacak SO, kartu pelanggan, KPI/beranda penjualan, Pusat Persetujuan, Pusat
  Dokumen, cetak & WA (terbilang "—"), Pusat Export (kolom tetap, isi "••••", saring/urut kolom itu ditolak) dan Tanya KN
  ("nominal disembunyikan"); qty, satuan, status, status bayar, diskon %, tarif PPN, DP % tetap. Total meja hanya bila
  semua baris terlihat; urut menurut nilai dimatikan/diabaikan. `harga_pokok` = syarat tambahan izin biaya lama (M41 b);
  `harga_jual` = syarat izin setujui/ubah/ajukan harga jual (M39). Pemberian awal = yang hari ini melihat angkanya
  (migrasi `g3c:izin-nominal`, peran bawaan & kustom; Admin eksplisit). Satu registri `backend/nominal_registry.py`, satu
  redaktor `services/nominal.py`, satu middleware respons `services/redaksi_respons.py` (menggantikan middleware atribut
  stok + biaya OD). Kelompok harga beli, piutang, hutang, komisi & gaji, laporan keuangan, kas & bank: isiannya
  terdaftar, izinnya lahir bersama penegakannya (G9-A). Katalog/daftar harga/POS menunggu M38.
- 2026-11-30 G4-A Kartu pelanggan & pemasok Bagian 1 (E1–E4; pemilik "E: ya semua"; rencana
  `docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md` + "Revisi G4"): kartu pop-up **lebar penuh** (1.400 px);
  kartu pelanggan bagian baru **Pesanan & Surat Jalan** (pertama & bawaan) — barang langsung tampil di bawah baris,
  tim sales, SJ per **muatan** G1-E ("Pengiriman ke-n", tahap, roll, nilai tagihan, cetak per muatan & Rekap Pengiriman);
  semua daftar kartu **"Tampilkan: Semua | Terbuka"** (bawaan Semua, tersimpan per sesi) dan **berhalaman di server**
  (10 baris): jadwal tagihan, nota denda, kasus; rekening koran bawaan **12 bulan** + rentang cepat. Kartu pemasok: barang
  di baris tagihan/PO/retur, faktur di bawah kontrabon, bagian **Penerimaan** (GRN, ringkasan hitung; hitung buta tidak
  bocor), `/suppliers/{id}/360` tanpa larik penuh (+ `counts`). Pintu baca `GET /api/customers/{id}/card/{orders|
  shipments|penalties|cases}` dan `GET /api/suppliers/{id}/card/{tagihan|kontrabon|pembayaran|po|retur|biaya_masuk|
  penerimaan}` (izin = izin daftar sumber; tanpa izin baru, tanpa pengaturan baru). Satu cakupan pesanan untuk kartu &
  jadwal tagihan: milik sendiri + penanggung jawab tagih (M2, O1-6). Kolom uang terdaftar di redaktor nominal G3-C
  (kolom tetap, "Rp ••••"; kelompok piutang/hutang/harga beli masih `rencana`). Indeks `shipments (order_id, created_at)`,
  `goods_receipts (partner_id, created_at)`. Uji `test_KP1_kartu_pelanggan.py`, `test_KP1_kartu_pemasok.py`, jest
  `kartuPihak1*`.
- 2026-11-29 G4-C vendor biaya VB-1 + VB-2 (rencana `docs/superpowers/plans/2026-11-29-g4-c-vendor-biaya.md`; keputusan
  F2, F6, F7, F9, M17, M25 a): satu master pemasok berjenis (`suppliers.vendor_kind` produk | non_produk) — dokumen
  pembelian menolak pemasok non-produk, pemilih pembelian hanya pemasok produk; menu **Keuangan › Hutang › Pemasok
  Non-produk** (izin `vendor_biaya.*`, dipakai semua PT). **Tagihan biaya** (`vendor_bills.bill_type="expense"`, tanpa PO,
  baris uraian + akun beban, PPN masukan ≤ DPP × tarif pada tanggal tagihan, lampiran) dengan izin terpisah
  `expense_bill.*`; sakelar per PT `tagihan_biaya.aktif` (bawaan mati) dan `tagihan_biaya.wajib_lampiran`; kontrol dua
  orang `kontrol.tagihan_biaya.*` (bawaan satu orang sampai Rp 1.000.000, potret saat diajukan). Akun **2-1120 Hutang
  Biaya** (kebutuhan `hutang.biaya`, potret `ap_ledger` per tagihan & kontrabon, satu pembantu
  `gl_service.akun_hutang_dokumen`, penjaga INV-HB-01); bayar/kontrabon/selisih per jenis (izin `expense_bill.pay`;
  pemegang `vendor_bill.pay` tersimpan diberi sekali lewat migrasi `g4c:izin-bayar-tagihan-biaya`). Pembaca hutang per
  jenis (`by_ledger`, rekonsiliasi usaha tanpa tagihan biaya + rekonsiliasi biaya, `?ledger=`), antrean terpisah
  `expense_bill` (Pusat Persetujuan) dan `tagihan_biaya` (Meja Keuangan), unduhan `expense_bills`, invarian INV-VB-01/02.
- 2026-11-30 G5-A Kartu pelanggan & pemasok Bagian 2 (E5, E6; keputusan M1 titipan per PT; rencana
  `docs/superpowers/plans/2026-11-29-g5-a-kartu-bagian-2.md`): **titipan pelanggan per PT** (`customers.titipan_per_pt`,
  satu pintu `customer_deposit_service.ubah`; titipan lama dibaca milik PT pemilik data; skrip
  `backend/scripts/titipan_per_pt.py` mode lapor, `--apply` H3) — semua jalur titipan (kwitansi, batal, pesanan batal/tutup
  sisa, selisih bayar, kasus, saldo tersimpan, umur piutang, Laporan Uang Muka, form kwitansi) menyebut PT dokumennya.
  **Terima titipan** di kartu pelanggan (`POST /ar-receipts` + `jadikan_titipan`: tanpa alokasi/titipan lama/selisih;
  tunai D1 = titipan sampai disetor; transfer oleh bukan pemutus → **Lapor titipan** = laporan bayar tanpa pesanan
  `POST/GET /customers/{id}/payment-reports`, diputus di antrean Lapor bayar). Kwitansi titipan tunai bertanda belum/sudah
  disetor. **Posisi bersih** di kepala kedua kartu (`GET /customers|suppliers/{id}/net-position`, per PT, komponen titipan
  tanpa izin kwitansi "••••"), **rekening koran gabungan** pelanggan (`…/statement/combined[.pdf]`, Tampilan Gabungan |
  Piutang saja) dan **rekening koran pemasok** (`/suppliers/{id}/statement[.pdf]`, sama sebelum/sesudah pindah saldo uang
  muka). Satu pemeta jurnal → pihak `services/party_resolver.py`. Satu kartu pemasok produk & non-produk (`vendor_kind`,
  bawaan produk). Tanpa jurnal baru, tanpa akun, pengaturan, atau izin baru. Uji `test_G5A_T1…T6_*.py`, jest
  `g5aKartuBagian2`.
- 2026-11-30 G5-C kas kecil + bukti kas (KK-1, BK-1; N8, N13, N14, tambahan pemilik 1; keputusan O7-1…O7-6; O7-7 potong
  gaji MENUNGGU pemilik, tidak dibangun; rencana `docs/superpowers/plans/2026-11-29-g5-c-kas-kecil-bkk.md`). Kas & Bank ›
  Kas Kecil dua chip baru (tanpa menu baru):
  **Pengeluaran** — belanja kecil langsung dari rekening Kas Kecil (O7-6), berkategori master LPJ (O7-1), draf → bukti →
  Catat = kas keluar + jurnal Dr beban kategori / Cr kas kecil lewat `create_cash`; di atas batas **lokasi** rekening
  (`kontrol.pengeluaran_kas_kecil.batas_nominal`, berlapis grup → PT → lokasi, bawaan Rp 1.000.000, O7-2) atau jumlah
  orang "2" → menunggu orang kedua (Setujui/Tolak, pengaju tidak memutus sendiri, Aturan Persetujuan `petty_expense`,
  antrean Pusat Persetujuan); PPN di nota ditandai, nominal penuh ke beban; F8 & anggaran akun+kategori diperiksa; Anulir
  beralasan = jurnal balik + kas batal. **Reimbursement** — klaim karyawan tanpa uang muka (O7-5): baris berkategori,
  uang dikeluarkan oleh saya / karyawan HR, Ajukan → Setujui berjurnal Dr beban / Cr Hutang Reimburse (2-1650, pemetaan
  `kas_bank.hutang_reimburse`; Posting Gagal `reimbursement_claim`) → dibayar **Finance** (kas keluar Dr hutang / Cr kas)
  atau **lewat slip gaji** dipilih per klaim (masukan gaji disahkan ke komponen pendapatan ber-akun hutang reimburse yang
  dibuat HR; tanpa komponen → 409); Laporan Hutang Reimburse memuat klaim terbuka; Anulir beralasan. **Bukti Kas Keluar /
  Masuk** (O7-3/O7-4): dokumen bernomor `{KODE PT}/BKK-YYMM-NNNN` / `BKM-…` (Penomoran `bkk`/`bkm`) menunjuk 1…n kas satu
  rekening & arah, bawaan per transaksi, Finance boleh menggabung; tidak menjurnal; cetak registri PDF
  (`cash_voucher_out|in`); tombol di baris Transaksi Kas, bagian Bukti kas (daftar + Gabung), baris tercocok
  **Rekonsiliasi Bank**, rincian jurnal kas, rincian pengeluaran/klaim. Izin baru `petty_expense.*`,
  `reimbursement.*`, `cash_voucher.*` (migrasi `g5c:izin-kas-kecil` dari izin kas/LPJ lama); pengaturan baru
  `kas.pengeluaran_lampiran`, `kas.reimbursement_cara_bayar`, `kas.reimbursement_lampiran`, `kontrol.pengeluaran_kas_kecil.*`,
  `kontrol.reimbursement.*`. Koleksi `petty_expenses`, `reimbursement_claims`, `cash_vouchers`. Uji `test_G5C_T1…T5`,
  jest `g5cKasKecil`, `g5cBuktiKas`.
- 2026-11-30 G5-B uang muka satu paket (rencana `docs/superpowers/plans/2026-11-29-g5-b-uang-muka.md`; keputusan E7,
  VB-4, F8, O9-3, F10): dokumen **Uang Muka Pemasok** (`supplier_prepayments`, nomor `UMP-` per PT) ke pemasok produk,
  pemasok non-produk, atau mitra makloon tanpa PO — draf → ajukan (kontrol `kontrol.uang_muka_pemasok_langsung`, bawaan
  dua orang) → setujui → bayar (kas keluar + jurnal Dr akun uang muka per jenis hutang / Cr kas; bisa dari baris mutasi
  bank). Akun **1-1420 Uang Muka & Jaminan Vendor Biaya** (kebutuhan `hutang.uang_muka_vendor_biaya`) untuk pemasok
  non-produk; jenis **jaminan** (hanya vendor biaya) selesai dengan kembali (kas masuk) atau hangus (akun beban pilihan,
  persetujuan seperti tagihan biaya). Lebih bayar tagihan biaya kini menjadi uang muka 1-1420. Kolam uang muka per (PT,
  pihak, jenis hutang) dengan kunci berversi + pemakaian bernama (`uang_muka_pemakaian`): dipotong **otomatis** saat
  membayar tagihan berikutnya pihak itu di PT yang sama (`finance.potong_uang_muka_pemasok`, bawaan ya; form Bayar
  pemasok mengusulkan potongan, turun wajib beralasan), saat faktur jasa makloon dicocokkan (O9-3), atau lewat kontrabon.
  Izin `supplier_prepayment.*` (Hutang Usaha) / `expense_bill.*` (Hutang Biaya). **F8**: kas keluar manual berakun beban
  di PT yang memakai tagihan biaya dibatasi `kas.batas_biaya_tanpa_tagihan` (bawaan tanpa batas). **F10**: skrip
  `scripts/vendor_biaya/usulan_jenis_vendor.py` (lapor saja) + `terapkan_jenis_vendor.py` (bawaan uji-kering) — belum
  dijalankan di data nyata (keputusan pemilik). Layar: panel "Uang muka ke pemasok" di rincian Hutang per Pemasok,
  Pemasok Non-produk, dan Makloon 360.
- 2026-11-30 G6-D Kartu pihak Bagian 4 (E8; rencana `docs/superpowers/plans/2026-11-29-g6-d-kartu-bagian-4.md`;
  keputusan E8, M11, M46): setiap jurnal BARU di akun pihak (piutang, denda, titipan, saldo kredit; hutang usaha, uang
  muka pemasok, hutang biaya, uang muka vendor biaya; opsional 1-1400/hutang reimburse/piutang kekurangan kas) membawa
  `party_type`/`party_id`/`party_src`/`party_status` per baris, dicap di pintu posting dari SATU pemeta
  (`party_resolver`, kini juga UMP/pemakaian, makloon, saldo kredit, karyawan). Pengaturan `gl.pihak_wajib_akun_kontrol`
  (laporkan bawaan | tolak → Posting Gagal) dan `gl.cek_buku_pembantu_toleransi` (Rp 1). 2-1400, 2-1450, 1-1270 menjadi
  akun kontrol PK-36. Jurnal manual ke akun pihak wajib memilih pihak milik PT (`GET /gl/party-options`). **Cek harian**
  buku pembantu per PT per buku (`subledger_check_service`, job 00.40 WIB, `subledger_checks`, panel di Posting Gagal,
  pemberitahuan berizin, INV-SUB-01…03). Penjaga INV-PIHAK-01 (`verify_party_journal.py`). Jurnal lama: skrip
  `backend/scripts/isi_pihak_jurnal.py` (--cek / --apply --sidik / --batalkan) + kueri `cek_pihak_jurnal_vps.js` —
  disiapkan, TIDAK dijalankan (H3: menunggu cadangan K2 + izin tertulis).
- 2026-11-30 G6-B MK-2 makloon (rencana `docs/superpowers/plans/2026-11-29-g6-b-selisih-makloon.md`; keputusan O9-2 b,
  O9-4, O9-5, O9-7): **selisih faktur jasa** — faktur mitra yang nilainya berbeda dari nilai jasa diterima dicocokkan
  langsung bila ≤ `makloon.toleransi_selisih_faktur_pct` PT (bertanggal, bawaan 0 = hanya pembulatan Rp 1), di atasnya
  diajukan dengan alasan lalu diputus pemegang `vendor_bill.approve` (kontrol dua orang "Tagihan pemasok"); selisih
  menambah/mengurangi nilai roll hasil yang masih ada (1-1300 / 1-1350), bagian yang sudah keluar ke akun pemetaan
  `makloon.selisih_harga_jasa` (tanpa bawaan, H4). **Susut di atas toleransi tanpa klaim** — keputusan klaim "terima dengan
  catatan" dibebankan ke akun `makloon.beban_susut_abnormal` (tanpa bawaan) bila `makloon.susut_di_atas_toleransi` PT =
  ke beban (bawaan masuk nilai kain = perilaku lama). **Kiriman sebagian per kiriman** — `makloon.posting_kiriman_sebagian`
  PT = per kiriman (bawaan ditahan): kiriman GRN langsung jadi roll bernilai (bahan proporsional + jasa) dan tagihan jasa
  per kiriman; kiriman terakhir menyelesaikan sisa. Selisih harga benang di faktur PO tetap ke akun selisih pembelian (O9-7).
- 2026-12-12 PLG Tahap 1 (**pelanggan = toko jelas**, spec `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md`, hasil
  `docs/superpowers/plans/2026-12-11-pelanggan-toko-tahap1-hasil.md`, commit `79dea489..` `[PLG-T1…T14]`, belum di-push/produksi):
  `customers.name` = nama toko/brand (wajib, ≠ PIC; `name_key`, `phone` baku 62…, `npwp_digits`, status `active|inactive|merged`,
  segmen tertutup, `type`/`sales_pic`/`customer_group_id` usang). **Satu pintu tulis** `customer_write_service` (form, impor, konversi
  lead; cek kembar lintas PT, setelan `pelanggan.hp_kembar`/`npwp_kembar`) dan **satu pintu kepemilikan** `customer_ownership`
  (Pindah Sales/PT + riwayat bertanggal `customer_owner_history`, `owner_since`). Alamat per alamat, tepat satu utama
  (`customer_addresses`). **Satu definisi belanja** `customer_activity` (turunan di `customer_balances`: belanja pertama/terakhir,
  kirim terakhir; "pelanggan baru" = belanja pertama; gabung membekukan belanja pertama toko asal). **Atribusi bertanggal**
  `atribusi_sales` (angka lama tetap milik sales saat itu; piutang per pesanan; sales lama tetap menagih O1-6). **Penjaga pesanan**
  `customer_order_guard` (hanya di PT pengelola, hanya oleh pemegang: `BUKAN_PT_PENGELOLA`/`TOKO_SALES_LAIN`; pengganti retur &
  pesanan lanjutan dikecualikan); akses PT lama baca-saja (`can_access_customer(untuk=…)`). Gabung pelanggan menyeluruh
  (`customer_merge_refs`). Skrip pemilik `scripts/pelanggan_rapikan.py` (--cek/--terapkan, H3) + `scripts/integrity_pelanggan.py`
  (INV-PLG-01/02). Tahap 2 (kasus tanpa belanja, klaim toko lepas, verifikasi toko, laporan pergerakan): lihat entri 13 Des di bawah.
- 2026-12-13 PLB Tahap 2 (**pelanggan = toko, fitur klien T1–T5**, hasil `docs/superpowers/plans/2026-12-13-pelanggan-toko-tahap2-hasil.md`, commit
  `e31a05d4..` `[PLB-T0…T13]`, belum di-push/produksi): **pemilih toko di server** `GET /api/customer-picker` (pemegang + belanja terakhir; POS, checkout, pesanan
  khusus, sampel, HP) + `NAMA_TOKO_BELUM_SAH`; **toko tanpa belanja** (`customer_dormancy` satu-satunya penghitung, kasus `customer_dormancy_cases`, tugas harian
  `customer_dormancy_scan` 06.30 WIB, keputusan Pertahankan/Pindah/Lepas di meja Admin Sales); **pindah sales/PT dari layar** (`AssignSalesDialog`); **permintaan pegang**
  toko lepas (`customer_claim_requests`); **verifikasi toko** (`customers.verification`, izin `customer.verify`, aksi dual control `customer_verify`, pengunci pesanan opsional);
  **laporan pergerakan** `/api/customer-movement/*` + tab di hub CRM; Tanya KN diselaraskan. Pengaturan baru `pelanggan.hari_tanpa_belanja`,
  `pelanggan.tindakan_tanpa_belanja`, `pelanggan.hari_pengingat_sebelum`, `pelanggan.wajib_foto_lokasi`, `pelanggan.verifikasi_sebelum_order` — **semua bawaan mati / "Hanya laporan"**.
  Pintu `pindah_pengelola` + `harap_sales_id` (penjaga atomik). Langkah pemilik & yang ditunda ada di berkas hasil.
- 2026-12-17 GRG **greige keluar per yard** (spec `docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md`, hasil
  `docs/superpowers/plans/2026-12-16-greige-keluar-per-yard-hasil.md`, commit `c4b65a5d..` `[GRG-T1…T8]`, belum di-push/produksi):
  **toleransi kirim bahan makloon** per PT `makloon.toleransi_kirim_pct` (bawaan **3 %**, Pembelian › Makloon: kirim bahan) —
  semua kiriman dari gudang sendiri (jumlah, pilih roll, daftar kirim) di luar batas → 409 `DI_LUAR_TOLERANSI` kecuali disetujui
  pemegang izin baru `makloon_order.approve_issue_deviation` (bawaan admin/manager/finance) dengan alasan; persetujuan dipotret di
  `issue_deviation.persetujuan`. **Saran roll utuh** (subset-sum terdekat jumlah SPK, cadangan SPK ini → FIFO, greige tidak dipotong,
  roll tanpa tag/panjang tidak disarankan). **Daftar kirim** `makloon_issue_plans` (satu aktif per langkah, `rev`, setujui selisih,
  kirim idempoten, sinkron saat dibaca; tidak mengunci roll). **Cek muat C5** jenis tugas `outbound_makloon` (sesi
  `rfid_verify_sessions` kind `makloon_loading`): hanya roll daftar yang terbaca alat yang dicatat keluar, roll bukan daftar =
  KEMBALIKAN, roll tak terbaca = tidak dimuat; APK **0.3.0-lab** (kartu target), APK < 0.3.0 tidak melihat jenis baru. Layar web di
  kartu langkah Order Makloon + baris Radio C5 "Cek muat makloon". Perubahan perilaku sejak rilis + langkah uji alat pemilik di berkas hasil.
- 2026-12-17 BSK (**BS kiloan — barang sortir, karung, Pesanan BS, penghapusan**, spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md`, hasil
  `docs/superpowers/plans/2026-12-16-bs-kiloan-hasil.md`, commit `[BSK-T1…T12]`, belum di-push/produksi): **nilai BS** (`bs_nilai.turunkan_nilai` satu pintu turun mutu,
  koleksi `bs_penurunan_nilai`; roll BS hasil makloon bernilai 0 bila `inventory.bs_makloon_nilai_nol`); **karung BS kiloan** (`inventory_rolls.bentuk="karung"`, `KRG-…`,
  jenis `products.bs_kiloan`, label QR/RFID); **Turunkan ke BS** dan kait QC/koreksi grade; **BS dari PO** (klaim/terima di penerimaan barang); **Pesanan BS**
  (`sales_orders.quality_class="bs"`, akun Penjualan BS 4-1100, tanpa insentif, hanya pelanggan "menerima BS"); **Penghapusan BS** (`bs_penghapusan`, `HBS-…`, kontrol dua
  orang, beban 5-9500); layar **Stok & ATP › Barang BS** (Stok BS · Penghapusan). Izin `bs.*`; akun baru 5-9600 Beban Penurunan Mutu. Pengaturan baru
  `inventory.bs_makloon_nilai_nol`, `inventory.bs_nilai_sisa_pct`, `insentif.hitung_penjualan_bs`. "BS" = barang sortir (bukan barang sisa) — KN_32 §9.44.
  Tanya KN membaca 4-1000 saja (Penjualan BS tidak ikut). Langkah pemilik/Finance & yang ditunda ada di berkas hasil.
- 2026-12-17 RQC (**retur QC dua tahap**, spec `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md`, keputusan pemilik
  16 Des RQ-1…RQ-6, hasil `docs/superpowers/plans/2026-12-16-retur-qc-dua-tahap-hasil.md`, cabang `worktree-agent-a81b8354cd2254eb9`
  commit `d3fb09c5..` `[RQC-T1…T14]`, belum digabung/di-push/produksi): penanda `sales_returns.flow = "qc2"` dipotret saat retur dibuat
  bila `returns.alur_dua_tahap` nyala (bawaan **mati**; menyalakan global = langkah rilis). Alur: **pemeriksaan awal** sales di HP
  (pindai QR roll, foto wajib, hangtag/label, perkiraan sisa panjang roll dipotong; roll toko lain ditolak tanpa nama) → **putusan**
  pemegang `sales_return.approve` ("Sudah saya periksa" untuk roll bertanda, ubah perkiraan) → **Finance** (izin baru
  `sales_return.post`) memproses uang pelanggan per roll SEBELUM QC; barang **bernilai sejak nota kredit** (roll di gudang KN →
  1-1300, belum tiba → akun baru 1-1320 "Persediaan Retur Dalam Perjalanan" + buku pembantu `return_transit_values`; tiba = pendaratan,
  "Tandai hilang" = beban) → **pemegang barang** & tanda terima (cetak/WA) → **kiriman ke Rancamalang** `KRT-` (`return_manifests`,
  biaya dibagi per roll, ongkir alasan pelanggan dipotong dari pengembalian atau antre ditagih; kode keluhan `salah_pesan`, kolom
  `ongkir_ditanggung`) → **QC Rancamalang** lewat SPK QC retur (gerbang area QC, usulan nasib & penyebab) → **nasib barang** per roll
  (`return_roll_fates`: koreksi panjang, stok + penurunan nilai, potong, buang; `customer_return_findings` di kartu pelanggan; uang
  pelanggan tidak berubah) → **draf klaim pemasok/makloon** `KRP-` (`return_supplier_claims`, + bagian ongkir KN; Buat retur beli /
  teruskan manual). Retur lama (tanpa `flow`) tetap alur lama (M1/M6; endpoint lama menolak qc2 dengan `ALUR_QC2_JALUR_LAIN`).
  Tab hub Retur baru "Kiriman ke Rancamalang", "Klaim Pemasok"; tiga antrean Perlu Tindakan Finance; invarian INV-RQC-01/02.
- 2026-12-20 RFID-C (**layar Perangkat handheld C5**, spec `docs/superpowers/specs/2026-12-20-paket-rfid-abcd-design.md` paket C,
  cabang `rfid-c`, belum digabung/produksi): bagian "Perangkat handheld (C5)" di Pengaturan › Sistem › Perangkat RFID (alias
  palet `rfid-handheld`): status dari umur detak (ambang 300 dtk), area/gudang, operator, versi aplikasi, batch terakhir (jenis,
  preset, dBm), versi profil radio ERP vs yang terakhir diambil alat (`rfid_devices.handheld_profile_seen`); Daftarkan C5 /
  Ganti kunci & QR → QR pemasangan tampil sekali; Cabut (alasan ≥ 5); Aktifkan kembali → QR baru; tombol Radio tetap.

## Backlog
- P0: keputusan pending DATA-01, DES-02..04, HW-01/02, HR-01, UAT-01.
- P1: tagihan (invoice) terpisah untuk piutang ongkir customer; SJ potongan baik cutloss masuk alur dispatch logistik (armada/ekspedisi); consolidation/interco_margin masih membaca kode akun tetap; duplikasi D1–D8 (butuh persetujuan).
- P2: review & validasi terpisah (status validated butuh reviewer + owner).

## Next tasks
- Persetujuan D1–D8 lalu penggabungan duplikasi; UAT pemetaan akun oleh Finance.
