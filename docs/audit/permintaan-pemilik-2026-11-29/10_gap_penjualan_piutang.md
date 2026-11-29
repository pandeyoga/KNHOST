# Gap A — Penjualan & Piutang (analisis celah, 29 Nov 2026)

Hanya baca. Tidak ada berkas repo yang diubah. Dasar: `main` HEAD `8ced36c` (kode sama dengan `0591943`; `8ced36c` hanya menambah draf rencana). Sejak jawaban pemilik 29 Nov hanya ada commit
dokumen (`git log`: kode terakhir `bb22199`, 28 Nov). Artinya **belum ada satu pun jawaban 29 Nov (C, D, E) yang dibangun**.
Rencana `docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md` = draf `8ced36c` ("ditahan menunggu analisis gap"); berkas itu kini sedang disunting pihak lain (git status `M`), nomor baris rencana di bawah = isi saat dibaca.
Path relatif ke `/home/user/KNHOST`.

Bacaan wajib yang dipakai: prinsip pemilik (1) izin, (2) nilai bisnis sebagai pengaturan bertanggal, (3) peta dampak
(`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md:67-122`), jawaban C1–C8, D1–D7, B (lanjutan), H, serta keputusan 25 Nov.
Butir yang sudah ada di audit `05` (A1-x … A6) dan `06` (S1-S8, P1-P9, F1-F8, W1-W6, D1-D5, H1-H6, R1-R5, X1-X3) **tidak
diulang**; bila perlu, hanya dirujuk ID-nya.

## 0. Ringkasan

| Jenis | Jumlah | Tinggi | Sedang | Rendah |
|---|---|---|---|---|
| G-IZIN | 4 | 0 | 2 | 2 |
| G-NILAI | 4 | 2 | 1 | 1 |
| G-DAMPAK | 11 | 3 | 7 | 1 |
| G-BARU | 11 | 3 | 5 | 3 |
| G-CACAT | 3 | 1 | 1 | 1 |
| **Total** | **33** | **9** | **16** | **8** |

Tiga temuan paling berat:
1. **Tunai yang masih di tangan sales dihitung "terverifikasi"** dan membuka tahan bayar CBD (CC-01). D1 ("semua PT memakai
   titipan sampai disetor") akan menyalakannya di semua PT.
2. **Titipan pelanggan tidak per PT** (DP-01). Pertanyaannya (P1) baru ada di rancangan kartu, belum masuk daftar keputusan,
   padahal D1, E5, E6, E8, BTP, dan kedaluwarsa CBD semuanya menambah titipan.
3. **Pindah sales dan co-sales**: penagihan, umur piutang, notifikasi, Lapor Bayar, dan kartu (rencana) memakai empat aturan
   kepemilikan yang berbeda (DP-02, DP-03).

## 1. Verifikasi fitur terpasang di HEAD (ringkas)

| Fitur | Laporan hasil | Diverifikasi di kode | Catatan |
|---|---|---|---|
| Lapor Bayar CBD | `docs/superpowers/plans/2026-11-25-lapor-bayar-cbd-hasil.md` | Pagar B3 satu pintu `backend/services/ar_receipt_service.py:593-614`; pengecualian tunai `:620-635`; buka tahan `:638-662`, dipanggil `:955`; buat laporan `backend/services/payment_report_service.py:150-216`; Terima `:428-470` | Sesuai laporan. D2/D3 belum ada (BR-08, BR-09). |
| Kwitansi otomatis F1 | `…/2026-11-27-kwitansi-otomatis-mutasi-hasil.md` | Penilai `backend/services/bank_auto_receipt_service.py:340-485`; harapan `:171-183`; pesanan mati hanya `DEAD_STATUSES` `:376` | Status kode bayar lunas/batal belum ditulis (diakui di hasil §6). Akibatnya lihat CC-02. |
| Batal/tutup sisa (BTP) | `…/2026-11-25-batal-tutup-sisa-pesanan-hasil.md` | Pagar "permintaan menunggu" hanya di gudang: `loading_check_service.py:321`, `routers/outbound_picking.py:220,400`, `routers/wms.py:291`, `so_line_cancel_service.py:39`; kelebihan uang → titipan `so_close_remaining_service.py:441-463` | Jalur uang tidak ikut ditahan (DP-06). Kode bayar tidak ikut nilai baru (CC-02). |
| Kas & Bank 3 (kwitansi tunai → kasir) | `…/2026-11-28-kas-bank-3-hasil.md` | `ar_receipt_service.py:150-181`, `_ada_kasir_penerima` `:183-193`; bidang kas `bank_service.py:456-496` | Kasir dipilih per PT, bukan per lokasi (sudah di audit `02` §6 celah 3). Dana tetap hanya untuk kas kecil (NL-03). |
| Titipan sampai disetor (PM-T4) | (unit lama) | `backend/config_catalog_payment.py:144-180`; `backend/services/cash_holding_service.py:1-21,95-113,343-425` | Sudah dibangun. Bawaannya `kas_langsung`, bertentangan dengan D1 (NL-01). |
| Meja Admin Sales / Keuangan (bagian uang masuk) | `…/2026-11-25-meja-gelombang-2-hasil.md`, `…-gelombang-3-hasil.md` | Antrean tagih & "pelanggan tanpa sales" `backend/services/work_desk_service.py:316-350` | Tidak ditemukan cacat baru. Jendela 7 hari = audit `05` A2-8/A2-10. |

## 2. G-IZIN — ketergantungan peran/izin yang belum ada di audit 06

**IZ-01 · sedang — `cash.create` dipakai untuk tiga makna sekaligus.**
- Bukti: `mode_tunai` membebaskan pemegang `cash.create` dari titipan (`backend/services/cash_holding_service.py:90-106`).
- Izin yang sama membuka kas manual (`backend/routers/cash.py:160-165`) dan ±20 endpoint rekonsiliasi bank
  (`backend/routers/bank_reconciliation.py:200-571`).
- Akibat untuk showroom (C3 "uang dipegang kasir"): peran kustom Kasir yang boleh menerima tunai langsung ke Kas Kasir
  harus diberi juga hak kas manual dan rekonsiliasi bank.
- Ini melanggar prinsip (1) butir 2: pembebasan dan pengecualian harus berupa izin sendiri.
- Rekomendasi: izin baru `ar_receipt.receive_cash` ("terima tunai langsung ke kas") yang dibaca `mode_tunai`. Bawaannya
  diberikan ke pemegang `cash.create` hari ini, sehingga perilaku tidak berubah. Dipakai juga di rancangan showroom.

**IZ-02 · sedang — `payment_report.decide` juga membebaskan pagar B3 di semua pintu uang.**
- Bukti: `ar_receipt_service.py:612-614`. Pintu yang terkena (`:600-604`): kwitansi, keputusan selisih, saldo kredit,
  titipan bank, dan kasus keuangan.
- Masalah: "boleh memutus laporan bayar" dan "boleh mengalokasikan uang ke pesanan tertahan" adalah dua wewenang berbeda.
  Kasir showroom (BR-11) atau Admin Sales tidak bisa diberi yang kedua tanpa yang pertama.
- Rekomendasi: izin `order.allocate_held` dengan bawaan = pemegang `payment_report.decide`.

**IZ-03 · rendah — pembulatan selisih bayar otomatis memakai identitas Admin.**
- Bukti: aktor ditempa menjadi `{**actor, "role": "admin"}` (`backend/services/payment_variance_service.py:1153`). Akibatnya
  pemeriksaan `role != "admin"` (`:781`, audit 06 F2) dan jejak keputusan ikut "admin".
- Rekomendasi: aktor sistem bertanda (`sistem: "pembulatan_selisih"`, pola `bank_auto_receipt_service.SUMBER`), dengan
  jejak yang jujur.

**IZ-04 · rendah — penanda validasi SO berbawaan `"manager"`.**
- Bukti: `backend/services/so_lifecycle_service.py:33,39`.
- Ini perluasan audit 06 P8/P9 (`required_approval_role`) yang belum terdaftar. Hanya label dan notifikasi.
- Rekomendasi: masukkan ke Fase 1 audit 06 bersama P9.

## 3. G-NILAI — nilai tertanam / tanpa tanggal berlaku (di luar audit 05)

**NL-01 · tinggi — bawaan tunai sales bertentangan dengan D1.**
- Bukti: `pembayaran.sales_terima_tunai` berbawaan `kas_langsung` (`backend/config_catalog_payment.py:148-159`). Komentar
  `:146-147` menunggu titik henti H5, yang kini dijawab D1: "semua memakai titipan sampai disetor".
- Rekomendasi:
  - bawaan registri diubah ke `titipan`;
  - kueri baca-saja VPS untuk melihat isian PT yang tersimpan;
  - angka `titipan_batas_nominal` dan `titipan_tenggat_setor_hari` (`:161-180`, bawaan 0 = tanpa batas) dimintakan ke
    pemilik sesuai C6 ("angkanya dijadikan pengaturan").
- Terkait: CC-01 (harus diperbaiki sebelum bawaan diubah).

**NL-02 · tinggi — mesin pengaturan tidak punya lingkup lokasi.**
- Bukti: `SCOPE_LEVELS = [global, entity, customer, supplier, product, document]` (`backend/config_registry.py:46`).
- Akibat: angka C6 (modal kembalian, batas saldo, setor harian), jarak opname kasir (`kas.opname_kasir_hari` per PT,
  `bank_service.py:498-500`), dan wajib-validasi SO (`sales.require_so_validation`, `so_approvals.py:223-229`) tidak bisa
  dibedakan per showroom. Showroom satu PT (C1) berbagi PT dengan gudang dan penjualan grosir.
- Rekomendasi: putuskan di rancangan showroom, salah satu dari:
  - (a) lingkup `site` baru di `config_resolver`;
  - (b) angka per showroom disimpan sebagai bidang rekening kasir/showroom, berjejak tanggal berlaku (NL-04).

**NL-03 · sedang — aturan jenis kas ditulis di kode.**
- Bukti: "dana tetap > 0 hanya kas kecil" (`backend/services/bank_service.py:477-478`) bertentangan dengan C6 "modal
  kembalian tetap" untuk kasir.
- Aturan "satu kas kecil aktif per lokasi per PT" (`:486-495`) juga tertanam. Untuk saat ini sesuai jawaban C4, tetapi
  belum pengaturan.
- Rekomendasi: modal kembalian sebagai bidang rekening kasir, atau pengaturan "jenis kas yang boleh berdana tetap".

**NL-04 · rendah — dana tetap tanpa riwayat dan tanggal berlaku.**
- Bukti: `dana_tetap` ditimpa saat buat/ubah rekening (`bank_service.py:646-651,722-730`). Posisi dana tetap atau modal
  kembalian pada tanggal lampau tidak bisa disusun ulang. Ini melanggar prinsip (2) butir 2.
- Rekomendasi: riwayat bertanggal (`berlaku_mulai`), dibaca oleh isi ulang, opname, dan rekap C7.

## 4. G-DAMPAK — fitur yang tidak ikut berubah bersama fitur terkait

**DP-01 · tinggi — titipan lintas PT (P1).**
- Bukti, titipan per pelanggan:
  - saldo hanya `customers.deposit_balance` (`backend/services/ar_receipt_service.py:360-362`);
  - diperiksa tanpa PT di kwitansi PT mana pun (`:674-678`);
  - dicerminkan ke "PT pemilik data" (`backend/services/customer_balance_service.py:98`).
- Saldo kredit justru per PT (`:99`, `store_credit_service.balance(customer_id, entity_id)`).
- Fitur yang menambah titipan, sehingga celah membesar:
  - kedaluwarsa CBD/batal (`ar_receipt_service.py:386-459`);
  - tutup sisa (`so_close_remaining_service.py:441-463`);
  - D1 (titipan tunai);
  - E6 "Terima titipan" (`docs/superpowers/specs/2026-11-29-kartu-pihak-design.md:160-165`);
  - D2 (kelebihan jadi titipan).
- P1 hanya ada di rancangan (`…kartu-pihak-design.md:370-372`), belum di daftar keputusan 29 Nov.
- Rekomendasi:
  - P1 masuk daftar pemilik sebelum Bagian 2 kartu dikerjakan;
  - bila "ya", buku titipan per (pelanggan, PT) seperti saldo kredit, dan form kwitansi hanya menawarkan titipan PT itu;
  - E5 dan E8 menunggu keputusan ini.

**DP-02 · tinggi — pindah sales vs penagihan, Lapor Bayar, kartu.**
- Bukti: `reassign_customer` hanya mengubah pelanggan dan PIC tim (`backend/routers/crm.py:86-123`). Pesanan lama tetap
  "milik" pembuat, `sales_id`, dan tim lama (`backend/services/sales_ownership.py:59-77,104-113`).
- Akibatnya:
  - penagihan PIC baru memuat semua pesanan terbuka pelanggan (`backend/services/customer_service.py:423-426`), dan umur
    piutang per `assigned_sales_id` (`backend/services/ar_aging_service.py:148-149`);
  - tetapi PIC baru ditolak membuka pesanan lama (`sales_ownership.py:115-129`), sehingga juga ditolak Lapor Bayar
    (`backend/routers/payment_reports.py:70`);
  - notifikasi bayar, H-1, dan F1 tetap ke `sales_id` lama (`backend/services/notification_service.py:359,414-420`;
    `payment_report_service.py:418-419`);
  - rencana kartu menyaring Pesanan dengan `sales_ownership.apply_scope` (`docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md:119`),
    sedangkan Tagihan & Jadwal hanya `can_access_customer` (`backend/routers/customer_balances.py:42-50`). Kartu PIC baru
    akan menampilkan tagihan tanpa pesanannya, dan DocLink-nya 403.
- Rekomendasi: satu aturan "penanggung jawab tagih" (pengaturan per PT: *ikut PIC pelanggan saat ini* | *ikut sales
  pesanan*), dipakai oleh penagihan, umur, notifikasi, Lapor Bayar, kartu, dan atribusi revenue komisi. Pertanyaan
  pemilik Q-A1.

**DP-03 · sedang — co-sales tidak konsisten di sisi piutang.**
- Sumber kepemilikan berbeda-beda:
  - kepemilikan pesanan memuat anggota tim (`sales_ownership.py:74,112`);
  - komisi dibagi per potret `sales_attribution` (`backend/routers/sales_orders.py:802`, `backend/services/incentive_facts.py:79-82`);
  - penagihan hanya `sales_id` (`customer_service.py:409,426`);
  - notifikasi hanya `sales_id` (`notification_service.py:359,414`);
  - umur piutang per PIC pelanggan (`ar_aging_service.py:148-149`).
- Akibat: co-sales mendapat porsi revenue/komisi dari pelunasan yang tidak bisa ia lihat di daftar tagih.
- Rekomendasi: pengaturan "anggota tim ikut menagih/diberi tahu" (Q-A2). Kartu menampilkan tim, bukan satu nama sales.

**DP-04 · sedang — tunai sales membuka tahan bayar CBD.**
- Bukti: B3 membebaskan uang tunai baru (`ar_receipt_service.py:620-635`). Kwitansi titipan tetap memanggil `buka_tahan_bayar`
  (`:955`), sehingga barang CBD bisa lepas ke gudang padahal uang belum sampai ke kasir.
- Dengan D1 hal ini berlaku di semua PT. Ini kebijakan, bukan hanya cacat; cacat terkait ada di CC-01.
- Rekomendasi: pengaturan per PT "tunai titipan dihitung terbayar untuk lepas gudang: ya/tidak" (Q-A3).

**DP-05 · sedang — amandemen sesudah instruksi bayar atau Lapor Bayar.**
- Bukti: `is_issued` mengunci amandemen hanya bila ada faktur pajak, pembayaran, kirim, atau jurnal
  (`backend/services/amendment_service.py:294-319`). Laporan bayar menunggu dan instruksi bayar yang sudah dikirim (B1:
  sejak disetujui) tidak dihitung.
- Sesudah amandemen menurunkan nilai, Terima menolak laporan (`payment_report_service.py:448-449`, R10-b) padahal
  pelanggan sudah mentransfer. F1 menjadi kartu `nominal_beda` (`bank_auto_receipt_service.py:435-441`).
- Rekomendasi:
  - amandemen pada pesanan berlaporan menunggu ditahan, atau wajib alasan;
  - sesudah amandemen: segarkan tahan bayar dan kode bayar (CC-02) dan beri tahu sales "instruksi bayar berubah";
  - D2 (kelebihan jadi titipan) menutup sisanya.
- Pertanyaan pemilik Q-A8.

**DP-06 · sedang — pesanan yang sedang diajukan batal tetap menerima uang dan lepas gudang.**
- Bukti: pagar BTP-3 hanya di jalur gudang (§1). F1 hanya menolak `DEAD_STATUSES` (`bank_auto_receipt_service.py:376`),
  Terima laporan juga (`payment_report_service.py:446`).
- `buka_tahan_bayar` → `auto_release` membuat tugas gudang yang langsung tertahan permintaan batal.
- Rekomendasi:
  - F1: alasan kartu baru "pesanan sedang diajukan batal/tutup sisa";
  - Terima laporan: peringatan;
  - lepas otomatis ditunda selama `cancel_request.status = pending` (Q-A9).

**DP-07 · sedang — DP pesanan dari Pesanan Khusus (OD) lolos B3.**
- Bukti: SO dari OD dikecualikan dari gerbang tahan dan juga dari pagar B3 (`backend/services/pay_hold_service.py:92-99,166-178`, R6).
  Sales tetap bisa mencatat kwitansi transfer DP OD sendiri, padahal B3/B5 bertujuan "jurnal hanya untuk uang yang sudah dicek Finance".
- R6 adalah keputusan pelaksana, bukan pemilik.
- Rekomendasi: Lapor Bayar untuk OD tanpa tahan gudang (pagar B3 dipisah dari gerbang tahan), atau konfirmasi pemilik (Q-A7).

**DP-08 · sedang — rancangan E6 "Terima titipan" melompati pemeriksaan Finance.**
- Bukti: `jadikan_titipan` meniadakan alokasi (`…kartu-pihak-design.md:160-165`). Pagar B3 hanya menilai pesanan yang
  dialokasi (`ar_receipt_service.py:631-635`), jadi transfer yang dicatat pemegang `ar_receipt.create` langsung berjurnal
  tanpa dicek.
- Rekomendasi:
  - non-tunai oleh bukan pemegang `payment_report.decide` atau `order.allocate_held` → laporan bayar tanpa pesanan
    (titipan), dicek Finance;
  - tunai mengikuti D1;
  - samakan bendera dengan D2.

**DP-09 · sedang — keputusan B ("lebih longgar") belum diturunkan ke bawaan dua orang.**
- Bukti:
  - jawaban B 29 Nov: "Admin boleh menyetujui buatannya sendiri secara bawaan" (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md:42-47`);
  - bawaan `kontrol.admin_tetap_dua_orang` masih memuat `kas_keluar_manual`, `selisih_kas`, `pengecualian_retur`,
    `pindah_uang_muka_pemasok` (`backend/config_catalog_kontrol.py:230-232,314`);
  - rancangan kartu E7 menambah aksi baru ke daftar itu (`…kartu-pihak-design.md:173-174`).
- Opname selisih kasir showroom (C6) dan D3 akan memakai pola ini.
- Rekomendasi: konfirmasi pemilik (Q-A10), lalu satu perubahan bawaan. D3 dibangun sebagai aksi `kontrol.lapor_bayar.min_orang`.

**DP-10 · rendah — plafon kredit tidak memperhitungkan titipan belum disetor.**
- Bukti: kwitansi titipan menurunkan piutang seketika (`cash_holding_service.py:3-6`). Tidak ada rujukan `cash_holding` di
  penilai eksposur (grep `credit_gate.py`, `customer_balance_service.py`, `credit_desk_service.py`: nol). Plafon bebas
  sebelum uang masuk.
- Rekomendasi: pengaturan opsional (gabung Q-A3).

**DP-11 · sedang — lokasi jual ≠ lokasi ambil (C2), dampak ke rancangan showroom.**
- Bukti: pesanan hanya membawa `fulfillment_site_id` (`backend/routers/sales_orders.py:762`). POS memilih "lokasi gudang"
  (`frontend/src/features/pos/PosStartGate.jsx:43-46`).
- C2: barang bisa dari gudang lain, pesanan tertunda, atau antar-PT. Kalau kasir, rekap C7, dan pagar C8 diturunkan dari
  `fulfillment_site_id`, penjualan Soreang yang barangnya dari Rancamalang tercatat di Rancamalang.
- Rekomendasi: bidang baru `sale_site_id` (lokasi transaksi/kasir) yang dipotret saat pesanan dan kwitansi dibuat, terpisah
  dari lokasi ambil (Q-A6).

## 5. G-BARU — permintaan 29 Nov yang belum tercakup rancangan atau rencana

**BR-01 · tinggi — rancangan showroom belum ada.**
- Bukti: tidak ada `showroom` di `docs/superpowers/` maupun `docs/blueprint/` (grep nol). C1–C8 sudah dijawab.
- Fakta dasar ada di audit `02` §6 celah 1–7; isi wajib rancangan ada di §8b di bawah.

**BR-02 · tinggi — C5(1) jual tunai kecil, barang langsung dibawa.**
- Alur hari ini: SO → validasi bila `sales.require_so_validation` (`so_lifecycle_service.py:26-41`) → "Periksa & lepas"
  Admin Sales (Lapor Bayar R4) → tugas gudang → ambil (kode ambil, audit 06 W2) → kwitansi kasir terpisah.
- Belum ada satu transaksi kasir yang memuat pesanan, kwitansi, dan serah terima.
- Rekomendasi: "Jual langsung showroom" dengan langkah opsional per pengaturan showroom (NL-02).

**BR-03 · tinggi — C6: modal kembalian, batas saldo, setor harian, kirim ke pusat.**
- Bukti: tidak ada bidang atau pengaturan (grep `batas_saldo|modal_kembalian`: nol). Dana tetap hanya untuk kas kecil (NL-03).
- Pemilik minta "solusi lengkap dengan beberapa opsi". Contoh opsi: setor harian lewat Pindah Dana + peringatan saldo >
  batas + modal kembalian sebagai sisa wajib saat opname; atau kirim ke kas pusat.

**BR-04 · sedang — C7 rekap kas & penjualan per lokasi.**
- Bukti: kwitansi, kas, opname, dan setoran tidak menyimpan lokasi (audit `02` celah 4). Setoran titipan hanya `account_id`
  (`cash_holding_service.py:317-318`).
- Rekomendasi: potret `site_id` saat dibuat (dari rekening + `sale_site_id`, DP-11).

**BR-05 · sedang — C8 pagar lokasi pengguna keuangan.**
- Bukti: pagar lokasi hanya untuk kategori gudang (audit 06 W1; `location_scope.py:30-52`).
- Rekomendasi: sifat atau izin "dibatasi lokasi" untuk rekening, kwitansi, opname, kartu Meja Keuangan, tanpa nama peran.

**BR-06 · sedang — C5(2) belanja kecil showroom yang barangnya bisa diambil di showroom.**
- Bukti: kas manual Operasional hanya mencatat beban. Kategori "Pembelian" sengaja ditutup (audit `02` §3, `cash_ledger.py:58-75`).
- Belum jelas apakah barangnya stok dagangan (perlu GR) atau perlengkapan. Tafsiran C5 "masih dikonfirmasi".
- Rekomendasi: rancangan showroom memuat dua opsi; tanyakan Q-A11.

**BR-07 · sedang — D1 penagihan tunai lapangan.**
- Mesin PM-T4 ada (`cash_holding_service.py`, HP `frontend/src/features/sales/mobile/MobileCashHoldingCard.jsx`). Yang belum:
  - bawaan (NL-01);
  - CC-01;
  - tujuan setoran: kasir lokasi (penerima setoran memilih rekening PT mana pun, `cash_holding_service.py:343-360`);
  - angka batas dan tenggat.

**BR-08 · rendah — D2 "Terima + kelebihan jadi titipan" belum dibangun.**
- Bukti: laporan di atas sisa masih ditolak (`payment_report_service.py:141-147,168`).

**BR-09 · rendah — D3 empat mata Lapor Bayar belum dibangun.**
- Bukti: Terima tidak membandingkan `created_by` dengan pemutus (`payment_report_service.py:428-470`). Harus mengikuti pola
  kontrol dan B (DP-09).

**BR-10 · rendah — D6 satu antrean SO-ACC dan harga khusus belum dibangun.**
- Bukti: tidak ada commit kode sesudah jawaban (`git log` `0591943..bb22199`).

**BR-11 · sedang — pembayaran non-tunai di kasir showroom (EDC/QRIS/transfer di tempat).**
- Bukti: kasir tanpa `payment_report.decide` tidak bisa mengalokasikan non-tunai ke pesanan tertahan (`ar_receipt_service.py:593-614`).
  Lapor Bayar menunggu Finance, padahal C5(1) mengharapkan barang langsung dibawa.
- Rekomendasi: Q-A4, lalu IZ-02.

## 6. G-CACAT — cacat di kode terpasang

**CC-01 · tinggi (sesudah D1) — kwitansi tunai titipan dihitung "terverifikasi".**
- Bukti: pada dasar `terverifikasi`, kwitansi bercara bayar tunai selalu dihitung terbayar, dengan asumsi "masuk rekening
  kas" (`backend/services/dispatch_payment_gate.py:79-80,95-103`).
- Padahal kwitansi titipan tidak membuat kas sampai setoran diterima (`cash_holding_service.py:1-10`;
  `ar_receipt_service.py:868-869` `cash_holding_id`, tanpa `cash_txn_id`).
- Akibatnya PT yang sengaja memilih `finance.tahan_kirim_dasar_bayar = terverifikasi` (`config_catalog_payment.py:131`)
  tetap melepas barang dengan uang di tangan sales.
- Rekomendasi: kwitansi ber-`cash_holding_id` dihitung terverifikasi hanya sesudah titipannya disetor penuh
  (`deposited_amount ≥ amount`). Pemicu buka tahan perlu ditambah di `terima_setoran`. Uji: PT terverifikasi + titipan →
  tertahan sampai setoran diterima.

**CC-02 · sedang — nominal kode bayar tidak ikut perubahan nilai pesanan.**
- Bukti:
  - `ensure_for_order` (pembetul nominal) hanya dipanggil saat tahan dimulai dan sesudah konfirmasi
    (`backend/services/pay_hold_service.py:154`, `backend/services/so_lifecycle_service.py:113`);
  - amandemen hanya memanggil gerbang kredit (`amendment_service.py:876-901`);
  - kode baris yang sudah ada dikembalikan apa adanya (`backend/services/payment_code_service.py:258-261`), padahal tutup
    sisa mengubah jadwal tagihan (BTP R9);
  - instruksi bayar, cetakan, dan WhatsApp memakai `c.amount` (`:385-389`).
- Akibat: pelanggan diminta membayar nominal lama, F1 menjadi kartu `nominal_beda`, dan sisa yang sudah terpenuhi bisa
  tetap tampil sebagai tagihan.
- Rekomendasi: satu pembetul nominal kode (pesanan + baris) dipanggil sesudah amandemen, tutup sisa, dan perubahan jadwal.
  Sekaligus tulis status `lunas`/`batal` (tunggakan F1 §6).

**CC-03 · rendah — alasan minimal tidak seragam.**
- Bukti: `ALASAN_MIN = 3` di titipan/setoran (`cash_holding_service.py:59`). Di tempat lain 5 (keputusan K-14;
  `payment_report_service.py:63`, `bank_auto_receipt_service.py:922`).
- Rekomendasi: satu konstanta bersama.

## 7. Interaksi dengan visibilitas nominal (catatan untuk agent pemetaan; tidak dianalisis tuntas)

- Rencana kartu sudah memasang `price_visible`/`amount_visible` (dari `order.view`/`payment_plan.view`,
  `…kartu-pihak-bagian-1.md:129`). Itu titik kait alami untuk izin "lihat nominal", tetapi baru dua daftar.
- Notifikasi berisi rupiah dikirim tanpa saring izin nominal:
  - Lapor Bayar diterima/ditolak (`payment_report_service.py:415-425`);
  - F1 "bayar masuk lewat mutasi" (`notification_service.py:414-420`);
  - titipan ke Finance (`ar_receipt_service.py:467-495`);
  - pengingat H-1 (`notification_service.py:338-360`).
- Kartu "Titipan Saya" di HP membaca `titipan_batas_nominal` (`sensitif_baca=False`, `config_catalog_payment.py:162-163`).
- Kasir showroom pasti melihat nominal. Pemisahan "lihat harga jual" vs "lihat nilai piutang" perlu disepakati sebelum
  rancangan showroom ditulis.

## 8a. Tabel gap berprioritas

| # | ID | Jenis | Sev. | Ringkas | Paket yang menanggung |
|---|---|---|---|---|---|
| 1 | CC-01 | CACAT | tinggi | Titipan tunai dihitung terverifikasi → barang lepas dengan uang di tangan sales | Perbaikan kecil sebelum NL-01 |
| 2 | NL-01 | NILAI | tinggi | Bawaan `kas_langsung` ≠ D1 | Bersama CC-01 (+ kueri VPS) |
| 3 | DP-01 | DAMPAK | tinggi | Titipan tidak per PT, P1 belum diputus | Kartu Bagian 2 / paket titipan |
| 4 | DP-02 | DAMPAK | tinggi | Pindah sales: tagih ≠ kepemilikan ≠ notifikasi ≠ kartu | Paket "penanggung jawab tagih" |
| 5 | BR-01 | BARU | tinggi | Rancangan showroom belum ada | Showroom |
| 6 | BR-02 | BARU | tinggi | Jual tunai langsung showroom | Showroom |
| 7 | BR-03 | BARU | tinggi | Modal kembalian, batas saldo, setor harian (C6) | Showroom |
| 8 | NL-02 | NILAI | tinggi | Pengaturan tanpa lingkup lokasi | Showroom (fondasi) |
| 9 | CC-02 | CACAT | sedang | Nominal kode bayar basi sesudah amandemen / tutup sisa | Perbaikan Lapor Bayar/F1 |
| 10 | DP-08 | DAMPAK | sedang | E6 melompati pemeriksaan Finance | Kartu (rancangan) |
| 11 | DP-11 | DAMPAK | sedang | Lokasi jual ≠ lokasi ambil | Showroom |
| 12 | DP-03 | DAMPAK | sedang | Co-sales tidak ikut tagih/notifikasi | Paket penanggung jawab tagih |
| 13 | DP-06 | DAMPAK | sedang | Pesanan diajukan batal tetap menerima uang dan lepas | Perbaikan F1/BTP |
| 14 | DP-05 | DAMPAK | sedang | Amandemen vs laporan bayar menunggu | Perbaikan Lapor Bayar |
| 15 | DP-09 | DAMPAK | sedang | B (longgar) vs daftar Admin tetap dua orang | Konfirmasi lalu ubah bawaan |
| 16 | IZ-01 | IZIN | sedang | `cash.create` = kas manual + rekonsiliasi + bebas titipan | Showroom / D1 |
| 17 | IZ-02 | IZIN | sedang | `payment_report.decide` = pembebas B3 | Showroom |
| 18 | DP-07 | DAMPAK | sedang | DP pesanan OD lolos B3 | Konfirmasi pemilik |
| 19 | DP-04 | DAMPAK | sedang | Tunai titipan membuka tahan (kebijakan) | Bersama CC-01 |
| 20 | BR-04 | BARU | sedang | Rekap per lokasi butuh potret lokasi | Showroom |
| 21 | BR-05 | BARU | sedang | Pagar lokasi pengguna keuangan | Showroom |
| 22 | BR-06 | BARU | sedang | Belanja kecil showroom berbarang | Showroom |
| 23 | BR-07 | BARU | sedang | D1: tujuan setoran ke kasir lokasi, angka batas | Showroom / D1 |
| 24 | BR-11 | BARU | sedang | Non-tunai di kasir showroom | Showroom |
| 25 | NL-03 | NILAI | sedang | Dana tetap hanya kas kecil (kode) | Showroom |
| 26 | DP-10 | DAMPAK | rendah | Plafon kredit vs titipan belum disetor | Opsional |
| 27 | BR-08 | BARU | rendah | D2 belum dibangun | Paket kecil D2/D3/D6 |
| 28 | BR-09 | BARU | rendah | D3 belum dibangun | Paket kecil D2/D3/D6 |
| 29 | BR-10 | BARU | rendah | D6 belum dibangun | Paket kecil D2/D3/D6 |
| 30 | NL-04 | NILAI | rendah | Dana tetap tanpa riwayat bertanggal | Showroom |
| 31 | IZ-03 | IZIN | rendah | Pembulatan menyamar Admin | Fase 1 audit 06 |
| 32 | IZ-04 | IZIN | rendah | Validasi SO bawaan "manager" | Fase 1 audit 06 |
| 33 | CC-03 | CACAT | rendah | Alasan minimal 3 vs 5 | Paket kecil |

Urutan kerja yang disarankan:
1. CC-01 → NL-01 (+ kueri VPS);
2. CC-02 + DP-05 + DP-06 (satu paket "nilai dan status pesanan berubah ↔ instruksi bayar");
3. putuskan P1, Q-A1, Q-A2 → paket titipan per PT + penanggung jawab tagih;
4. paket kecil D2/D3/D6;
5. rancangan showroom (§8b).

## 8b. Yang harus berubah di rancangan terencana

**Kartu pihak (`docs/superpowers/specs/2026-11-29-kartu-pihak-design.md`) dan rencana Bagian 1:**
1. **Tambah §"Peta dampak"** (prinsip 3; belum ada di rancangan). Isinya: Lapor Bayar, F1, titipan sampai disetor (D1),
   BTP/kedaluwarsa (penambah titipan), amandemen, pindah sales, co-sales, showroom/lokasi, visibilitas nominal, komisi
   (revenue = bayar, G10), retur/saldo kredit, antar-PT, cek harian. Tiap baris: status, perubahan, uji.
2. **Aturan cakupan satu untuk semua daftar kartu** (DP-02/DP-03). Hari ini rencana menyaring Pesanan dengan
   `apply_scope`, tetapi Tagihan & Jadwal, Denda, Kasus, dan rekening koran dengan cakupan pelanggan. Pilih salah satu:
   semua dengan cakupan pelanggan (barang milik sales lain hanya-baca), atau semua dengan kepemilikan pesanan. Angka kepala
   dan isi daftar tidak boleh bertentangan. Uji: PIC baru sesudah reassign, dan co-sales.
3. **E6 mengikuti B3 dan D1** (DP-08). Non-tunai oleh bukan pemutus → laporan titipan dicek Finance; tunai → titipan
   sampai disetor. Bendera yang sama dipakai D2.
4. **P1 diputus sebelum Bagian 2** (DP-01). E5 "deposit di PT pemilik data" dan E8 cek harian titipan bergantung padanya.
   Bila ya, Bagian 2 memuat buku titipan per PT.
5. **Bagian Pembayaran menandai kwitansi titipan "belum/sudah disetor"** (`cash_holding_id`), supaya Finance tahu uangnya
   belum di kas.
6. **Kolom Sales menampilkan tim (PIC + co-sales + porsi)**, bukan satu `sales_name`.
7. **Kolom lokasi** (lokasi ambil; lokasi jual sesudah DP-11) di baris Pesanan dan SJ, sebagai bahan C7.
8. **E7 dua orang** mengikuti keputusan B (DP-09). Jangan otomatis masuk `kontrol.admin_tetap_dua_orang`. Pengecualian
   berupa izin atau pengaturan (audit 06 P5).
9. **Koreksi teks**: §2 menyebut `strip_cost_fields` membaca nama peran, padahal HEAD menurunkannya dari `costing.view`
   (`backend/core_utils.py:429-432`, audit 06 R1).
10. **Visibilitas nominal**: semua angka uang kartu lewat satu kait (`price_visible`/`amount_visible` diperluas ke Pesanan,
    Tagihan, kepala), menunggu pemetaan agent nominal.

**Rancangan showroom (belum ditulis) wajib memuat:**
1. **Model lokasi:**
   - showroom = `warehouse_sites` berjenis "menjual" dan bertuan satu PT (C1), tanpa koleksi baru;
   - rekening Kas Kasir dan Kas Kecil dibuat otomatis saat showroom dibuat, atau ditautkan saat rekening ditambah (C1);
   - satu kas kecil (C4, sudah ditegakkan `bank_service.py:486-495`).
2. **Lokasi jual `sale_site_id`** terpisah dari lokasi ambil (DP-11, C2), dipotret di pesanan, kwitansi, kas, opname, dan
   setoran (BR-04). Aturan yang sama untuk ambil di tempat, gudang lain, pesanan tertunda, dan antar-PT (C2: "semuanya sama").
3. **Kwitansi tunai → kasir lokasi jual** secara bawaan (C3; audit 02 celah 3). Banyak kasir per lokasi tetap boleh. Setoran
   titipan sales showroom diterima kasir lokasi itu (BR-07).
4. **Jual langsung** (BR-02): satu layar pesanan + kwitansi + serah terima. Validasi SO, periksa & lepas, dan kode ambil
   menjadi pengaturan per showroom (NL-02). Batas nominal sebagai pengaturan.
5. **C6 lengkap dengan opsi** (BR-03): modal kembalian (bidang kasir, bertanggal, NL-03/NL-04), peringatan batas saldo, setor
   harian lewat Pindah Dana, opsi kirim ke kas pusat, opname harian, selisih ke orang kedua mengikuti B. Semua angka sebagai
   pengaturan berlingkup lokasi.
6. **C5 dua sisi**: (1) jual tunai kecil = butir 4; (2) belanja dari kas kecil: beban (LPJ yang ada) vs barang (GR cepat,
   BR-06).
7. **Izin, tanpa nama peran**: `ar_receipt.receive_cash` (IZ-01), `order.allocate_held` (IZ-02), pagar lokasi sebagai
   sifat/izin (BR-05, C8). Kasir hanya melihat kas lokasinya, pimpinan semua lokasi.
8. **Non-tunai di kasir** (BR-11) sesuai jawaban Q-A4.
9. **Rekap tahap 1 (C7)**: kas dan penjualan per lokasi, dari potret `site_id` (bukan dari rekening yang bisa dipindah).
10. **Peta dampak**: komisi (penjualan showroom dan walk-in `shared_walk_in`), plafon kredit (walk-in), retur tunai di
    showroom (refund dari kasir lokasi), F1 (tidak terdampak), Lapor Bayar, titipan per PT (P1), visibilitas nominal, HP
    sales, Meja Keuangan per lokasi, tutup buku.

## 8c. Pertanyaan untuk pemilik yang mengubah apa yang dibangun (belum pernah ditanyakan)

Wajib masuk daftar (sudah ditanya di rancangan, belum di daftar keputusan): **P1** titipan dibatasi ke PT penerimanya
(`…kartu-pihak-design.md:370-372`).

| No | Pertanyaan | Usul pelaksana | Mengubah |
|---|---|---|---|
| Q-A1 | Sesudah pelanggan pindah sales, pesanan lama yang belum lunas ditagih siapa: PIC baru atau sales pesanan? Siapa yang boleh membuka dan melapor bayar pesanan itu? | PIC baru menagih dan boleh melapor; komisi tetap sesuai potret pesanan | DP-02, kartu |
| Q-A2 | Co-sales ikut menerima daftar tagih dan notifikasi bayar, atau hanya PIC? | Hanya PIC menagih; co-sales diberi tahu | DP-03 |
| Q-A3 | Tunai yang masih di tangan sales (belum disetor) boleh membuka tahan bayar CBD/DP dan membebaskan plafon kredit? | Tidak untuk PT berdasar "terverifikasi"; boleh untuk "tercatat" | CC-01, DP-04, DP-10 |
| Q-A4 | Di kasir showroom, pembayaran EDC/QRIS/transfer di tempat boleh langsung diterima kasir supaya barang dibawa, atau tetap Lapor Bayar ke Finance? | Boleh oleh kasir berizin, dicocokkan mutasi kemudian | BR-11, IZ-02 |
| Q-A5 | Jual langsung di showroom tetap butuh validasi Admin/Manajer dan "Periksa & lepas" Admin Sales? Batas nominal tanpa validasi? | Tanpa keduanya di bawah batas per showroom | BR-02 |
| Q-A6 | Rekap per lokasi (C7) dihitung di lokasi transaksi/kasir atau di lokasi asal barang? | Lokasi transaksi | DP-11, BR-04 |
| Q-A7 | DP pesanan dari Pesanan Khusus juga wajib Lapor Bayar (sales tidak mencatat transfer sendiri)? | Ya, tanpa tahan gudang | DP-07 |
| Q-A8 | Harga/jumlah pesanan boleh diubah sesudah instruksi bayar dikirim atau ada laporan bayar menunggu? | Boleh dengan alasan; instruksi baru dikirim ulang otomatis | DP-05, CC-02 |
| Q-A9 | Uang masuk untuk pesanan yang sedang diajukan batal: diterima biasa atau ditahan jadi kartu Finance? | Jadi kartu, barang tidak dilepas | DP-06 |
| Q-A10 | "Admin boleh menyetujui buatannya sendiri" juga untuk kas keluar manual, selisih opname, pengecualian retur, dan pindah saldo (sekarang wajib dua orang, termasuk Admin)? | Tetap dua orang untuk selisih opname kasir; sisanya sesuai B | DP-09, C6, D3 |
| Q-A11 | Belanja kecil showroom (C5-2) yang barangnya diambil di showroom: barang dagangan yang masuk stok, atau perlengkapan (beban)? | Keduanya: beban lewat LPJ, stok lewat "beli tunai" cepat | BR-06 |

## Lampiran — cara cek ulang (tanpa server)

- Bawaan tunai: `sed -n 144,180p backend/config_catalog_payment.py`.
- Tunai dianggap terverifikasi: `sed -n 78,108p backend/services/dispatch_payment_gate.py`.
- Titipan per pelanggan: `sed -n 360,363p backend/services/ar_receipt_service.py`; `sed -n 98,99p backend/services/customer_balance_service.py`.
- Kepemilikan vs penagihan: `sed -n 59,129p backend/services/sales_ownership.py`; `sed -n 395,430p backend/services/customer_service.py`.
- Pemanggil pembetul kode bayar: `grep -rn "ensure_for_order(" backend --include=*.py | grep -v tests`.
- Pagar permintaan batal: `grep -rn "assert_not_pending\|held_orders(" backend --include=*.py | grep -v tests`.
- Lingkup pengaturan: `sed -n 46p backend/config_registry.py`.
- Admin tetap dua orang: `sed -n 228,234p backend/config_catalog_kontrol.py`.
