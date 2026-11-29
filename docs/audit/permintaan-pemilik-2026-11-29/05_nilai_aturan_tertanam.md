# Audit nilai bisnis tertanam (hardcode) vs Pengaturan — HEAD, 29 Nov 2026

Prinsip pemilik (29 Nov): "konfigurasi rule bisnis ... nilainya jangan ada yang di hardcode."
Dasar: `docs/blueprint/02_STANDAR.md:42` (§2 "Pengaturan — setiap nilai yang bersifat aturan bisnis"; catatan: di dokumen itu
bagian pengaturan = §2, §3 = Izin dan peran). Metode: baca + grep (tanpa menjalankan server). Registry dimuat lewat impor
`config_registry` saja: **527 kunci, 490 aktif, 9 kunci `bertanggal`**.
Audit lama `docs/audit/konfigurasi-peran-2026-11-13/` (72 nilai tertulis mati, KP-11/20/27/28/36, Lampiran H) sudah dicek
ulang di HEAD: hampir semuanya SUDAH diperbaiki (lihat bagian C), tidak dilaporkan lagi.

## 0. Kesimpulan singkat

1. **Mesin komisi bersih dari angka tertanam.** Tarif per satuan, batas margin, ambang diskon, faktor diskon, pita harga,
   jenjang capaian semuanya dibaca dari `incentive_rates` atau `config_values`. Batas margin 50 % di
   `commission_rules.py:344-347` adalah rumus `cap_pct` dari tarif/PT, BUKAN literal; 50,0 hanya bawaan registry
   (`backend/config_catalog_core.py:412`).
2. **Sisa hardcode bisnis ada di tepi:** pita umur hutang/GRIR/uang muka/stok (30/60/90), batas "kritis" 30 hari,
   nilai sisa makloon 95 %, tier komisi arsip, jendela antrean kredit, dan **salinan ganda nilai bawaan** (kode vs registry).
3. **Riwayat tanggal-berlaku HANYA 9 dari 490 kunci.** Tarif PPN, denda, BPJS, plafon BPJS, lembur, pita harga komisi, batas
   margin PT, TIDAK bertanggal (lihat bagian D). Untuk komisi, masa lalu aman karena **potret per baris pesanan (KA-4)**, bukan
   karena pengaturan bertanggal.

## A. Kinds (a) — aturan bisnis yang masih tertulis di kode (harus jadi pengaturan)

Format: file:baris · nilai · aturan · kunci yang sudah ada (bila dilewati) · usulan kunci/lingkup · ukuran · risiko bila diubah.

### A1. Komisi / insentif
| # | file:baris | Nilai | Mengatur | Kunci ada? | Usulan | Uk. | Risiko |
|---|---|---|---|---|---|---|---|
| A1-1 | `backend/services/sales_force_service.py:24-29` (dipakai `:92`, `:323`) | tier `0→1,0 / 80→1,5 / 100→2,5 / 120→3,5` (% basis pencairan) | tarif berjenjang strategi arsip `achievement_tiered` bila skema sales kosong | Strategi dipilih lewat `commission.strategy` (`config_catalog_core.py:389`), tetapi tier bawaannya tidak punya kunci; skema per sales di `db.sales_incentives` (`:192-198`) | `commission.tier_default` (tabel, global/PT, bertanggal) atau hapus strategi arsip | S | Rendah bila strategi tak dipakai; bila dipakai PT lama berubah hasilnya |
| A1-2 | `backend/bootstrap.py:1145-1146` + `:1367-1370` | tarif seed per kategori Batik 3000, Tenun 3500, Lurik 2000, Songket 6000, Ulos 4500, Jumputan 2500, Endek 4000, cadangan **2500**/yard; seed `discount_threshold 10`, `discount_factor 0.5`, `margin_cap_pct 50` | nilai awal `incentive_rates` hanya bila koleksi kosong | Salinan dari bawaan registry (`config_catalog_core.py:412,433,455`) tetapi ditulis ulang di kode | Seed membaca `default_of(...)`; tarif contoh pindah ke fixture demo | S | Rendah (hanya instalasi baru); data produksi tidak tersentuh |
| A1-3 | `backend/services/sales_force_service.py:326` | `bonus_new_customer` dari skema DB, cadangan 0 | bonus pelanggan baru | Berasal dari DB, bukan literal | (tidak perlu) | - | - |
| A1-4 | `backend/services/incentive_facts.py:513` | `timedelta(days=90)` | jendela bangun ulang fakta insentif malam | Tidak ada | Lihat B (teknis); tapi pesanan yang berubah > 90 hari tak ikut dibangun ulang | S | Sedang: koreksi pesanan lama tidak tercermin di lembar insentif |

Catatan komisi lain yang diperiksa dan BERSIH: `commission_rules.py` (pita, jenjang capaian, sumber harga lewat
`default_of("commission.price_bands")` `:307`, `:296`), `commission_rate_service.py:28` (5 MB berkas Excel = teknis, B), frontend
`features/incentive/*` (`RateFormModal.jsx:152` batas margin ikut bawaan PT, tidak ada angka Rp/%).

### A2. Keuangan / kas
| # | file:baris | Nilai | Mengatur | Kunci ada? | Usulan | Uk. | Risiko |
|---|---|---|---|---|---|---|---|
| A2-1 | `backend/services/finance_tower_service.py:56` | umur hutang 30/60/90 | kolom umur hutang di Menara Keuangan | `ar.aging_buckets` (`config_catalog_core.py:263`) hanya untuk PIUTANG | `ap.aging_buckets` (list, global/PT) dipakai ketiganya | S | Rendah: label kolom berubah; uji snapshot |
| A2-2 | `backend/services/advance_report_service.py:31-36` | 30/60/90 | umur uang muka karyawan/pemasok | sama | `ap.aging_buckets` atau `kas.advance_aging_buckets` | S | Rendah |
| A2-3 | `backend/services/grir_service.py:40-45` | 30/60/90 | umur GR/IR | sama | `ap.aging_buckets` | S | Rendah |
| A2-4 | `backend/services/stock_analytics_service.py:186-189` | 0-30, 31-60, 61-90, 91-180, >180 | pita umur persediaan | Tidak ada (kunci `inventory.stock_analytics.*` lain ada, `:40`) | `inventory.stock_analytics.age_buckets` | S | Rendah |
| A2-5 | `backend/services/alert_service.py:78` | `days > 30` = "critical" | tingkat peringatan piutang jatuh tempo | `notif.*` ada (ambang lain sudah `reminder_policy`, `:23-26`) tapi tidak yang ini | `notif.ar_overdue_critical_days` | S | Rendah |
| A2-6 | `backend/services/penalty_service.py:218,231` | basis bulan = 30 hari | denda = pokok × % × hari/30 | `ar.denda_rate_pct_per_month` ada (`config_service.py:144`) | konvensi; cukup dokumentasikan atau `ar.denda_basis_hari` | S | Tinggi bila diubah (menggeser seluruh denda) |
| A2-7 | `backend/services/bank_auto_receipt_service.py:118,222,243` | `SELISIH_COCOK = Rp1,0` | selisih nominal yang masih dianggap cocok otomatis | `bank.amount_tolerance` ada (`config_catalog_bank.py:81`) | pakai `bank.amount_tolerance` | S | Sedang: mengubah cakupan auto-receipt |
| A2-8 | `backend/services/customer_service.py:475` | 7 hari | masa tenang setelah penagihan "reminded" (tak ditagih ulang) | Tidak ada | `ar.followup_cooldown_days` (PT) | S | Rendah |
| A2-9 | `backend/services/credit_desk_service.py:44-47` | 3 / 14 / 90 / 90 hari | jendela antrean Meja Kredit (jatuh tempo, kaji ulang, janji, penolakan) | H-3 diduplikasi dari `notif.ar_due_soon_offsets` (komentar `:44`) | `credit_desk.window_*` atau baca `notif.ar_due_soon_offsets` | S | Rendah (tampilan antrean) |
| A2-10 | `backend/services/work_desk_service.py:316,507,717` | `days_ahead=30`, horizon 7 hari | cakupan pengingat tagih & tugas di Meja Kerja | Tidak ada | `desk.collection_horizon_days` | S | Rendah |

PPN/PPh/BPJS/denda/ambang persetujuan Rp1.000.000/PD/float kas/deposit/plafon kredit: tidak ada literal di jalur mesin;
semuanya `E(...)` registry (lihat C). Nilai uang tertanam hanya di `config_simulator.py` (contoh isian layar simulasi, B).

### A3. Penjualan / pesanan
| # | file:baris | Nilai | Mengatur | Kunci ada? | Usulan | Uk. | Risiko |
|---|---|---|---|---|---|---|---|
| A3-1 | `frontend/src/features/crm/CustomerFormModal.jsx:89` | `term_days ?? 30`, `dp_percent ?? 30` | isian awal profil bayar pelanggan | `payment.default_dp_percent` (`config_catalog_payment.py:55`, 30,0), `finance.default_payment_term_code` (`config_catalog_core.py:200`) | ambil dari `/settings/effective` | S | Rendah |
| A3-2 | `frontend/src/features/sales/ReturnPoliciesView.jsx:56` | `useState(30)` | jendela retur bawaan form kebijakan | Batas umum pelanggan ada di panel (komentar `:53-55`) | ikuti nilai panel | S | Rendah |
| A3-3 | `frontend/src/features/admin/po/POCreateForm.jsx:58,68` | PPN 12 (cadangan) | tampilan PPN PO sebelum konfigurasi termuat | `tax.ppn_rate` | tampilkan kosong sampai termuat | S | Rendah |
| A3-4 | `backend/services/config_service.py:386-387` | migrasi `11.0 → 12.0` + `dpp_nilai_lain` | rezim PPN 2025 ditulis sebagai migrasi menimpa nilai | `tax.ppn_rate` | jadikan kunci bertanggal (lihat D) | M | Tinggi: dokumen lintas 1 Jan 2025 |

Bersih: reservasi pesanan (`inventory_service.py:38` sudah pengaturan), potong minimum `routers/sales_orders.py:75`
(`inventory.min_cut_qty`), diskon sales, kedaluwarsa sample/OD (`rnd.*`).

### A4. Gudang / produksi / makloon
| # | file:baris | Nilai | Mengatur | Kunci ada? | Usulan | Uk. | Risiko |
|---|---|---|---|---|---|---|---|
| A4-1 | `backend/services/makloon_order_service.py:1393` | `wip_total * 0.95` | batas nilai barang sisa makloon = maks 95 % nilai WIP (sisanya pasti ke output) | Ada `makloon.variance_tolerance_pct`, `makloon.default_shrinkage_pct` (`config_catalog_ops.py:387,461`) tapi bukan ini | `makloon.byproduct_value_cap_pct` (PT) | S | Tinggi: mengubah HPP output & sisa (jurnal) |
| A4-2 | `backend/services/home_service.py:340-341` | tugas gudang macet > 2 hari, WO rilis macet > 3 hari | angka "perlu tindakan" di Beranda | `notif.po_stage_stuck_days` ada, ini beda | `notif.wms_stalled_days`, `notif.wo_stalled_days` | S | Rendah |
| A4-3 | `backend/services/hr_leave_service.py:31,81` | jatah cuti 12 hari (cadangan) | jatah cuti tahunan bila hr doc kosong | `leave.annual_entitlement` di dokumen HR (`hr_leave_service.py:81`) | cadangan = `default_of` | S | Rendah |

Bersih: horizon ATP (`atp_policy.py:27` = bawaan, nilai efektif `stock.atp_horizon_days`), cutting
(`cutting_service.py:71-72` baca `cutting.wait_*`), ambang grade QC (`qc.grade_thresholds.*`), sampling QC (`inspection_service.py:208`
parameter), toleransi makloon.

### A5. Salinan ganda nilai bawaan (kode vs registry) — sumber kebenaran ganda
| # | file:baris | Nilai | Masalah | Usulan | Uk. | Risiko |
|---|---|---|---|---|---|---|
| A5-1 | `backend/services/config_service.py:27-144` (`DEFAULT_GLOBAL_SETTINGS`) | PPN 12, PPh 23 2,0, denda 2,0 %/bln, dll. | bawaan di dua tempat; dipakai `get_global_settings` `:282` bila dokumen kosong | satu sumber: `default_of` | M | Sedang |
| A5-2 | `backend/services/hr_service.py:22-40` (`DEFAULT_HR_SETTINGS`) | BPJS kes 1/4 %, JHT 2/3,7, JP 1/2, JKM 0,3, plafon kes 12.000.000, plafon JP 10.042.300, PTKP TK0 54.000.000…, lembur 1,5 / 173 | ditulis ulang walau `hr.bpjs.*`, `hr.ptkp_table`, `hr.overtime.*` ada di registry | hapus; baca registry | M | Sedang: slip lama bila dihitung ulang |
| A5-3 | cadangan `or N`: `rnd_sample_service.py:913,994`, `special_order_routing.py:190` (7), `rnd_kpi_service.py:214-215` (3,7), `period_unlock_service.py:147` (7), `interco_service.py:1073` (30), `bank_recon_service.py:94` (7), `finance_case_service.py:85` (7), `ai_insights.py:116` (14) | 3-30 hari | kunci ada, tetapi `or N` mengubah nilai 0 yang sah menjadi N | pakai `default_of` + `is None` | S | Rendah |
| A5-4 | `backend/services/integrations_service.py:30-31`, `frontend/.../GeminiIntegrationPanel.jsx:13` | batas 10 gambar/hari, USD 0,134 | batas biaya AI per desain | `integrations.*` | S | Rendah |

### A6. Layar (frontend, tampilan aturan)
| file:baris | Nilai | Usulan |
|---|---|---|
| `frontend/src/features/finance/payments/PaymentVarianceQueue.jsx:187` | umur > 7 hari = merah | ikuti `payment.variance_*` |
| `frontend/src/features/finance/bank/ReconHoldingPanel.jsx:164` | cadangan 7 hari | tanpa cadangan (server mengirim `max_age_days`, `bank_recon_service.py:94`) |

## B. Kinds (b) — konstanta teknis (tidak perlu jadi pengaturan)
Ukuran halaman/batas baris: `export_engine.py:26-27` (2.000.000 / 1.000.000 baris), `master_cleanup_validate.py:31`,
`handheld_tasks.py:33`, `incentive_sheet_service.py:74` (500 baris/lembar), `work_desk_service.py:37`, `cutting_service.py:76`.
Toleransi pembulatan: `tolerances.py:7-8` (`MONEY_EPS 0.01`, `QTY_EPS 0.001`) dan ±30 berkas `EPS` per modul (`gl_service.py:37` dst).
TTL cache / kunci / lease: `costing_service.py:26`, `gl_mapping_service.py:14`, `rfid_v2_core.py:131`, `incentive_payroll.py:64`,
`cash_advance_service.py:497-498`, `closing_service.py:348`. RFID teknis: `rfid_ingest_service.py:90-92` (jendela passage 10 dtk, dwell 120 dtk;
catatan: aturan gate RFID punya dokumen keputusan sendiri `docs/rfid/KEPUTUSAN_GATE_RFID.md`). Faktor satuan fisik:
`mdq_cut_service.py:19` (yard→m 0,9144), `goods_receipt_service.py:890`, `uom_rules_service.py:97-103`. Jendela analitik: `analytics_time.py:148-205`,
`analytics_facts.py:299` (90 hr), `rnd_kpi_service.py:122-124`, `hr_analytics_service.py:97-98`, `ai_forecast.py:90`. Alasan minimal 5 huruf
(`cash_count_service.py:70`, `ar_receipt_service.py:58`, `hr_payroll_service.py:47`; keputusan K-14, seragam). Kode OTP 6 digit `esign_service.py:29`.
Angka contoh di layar simulasi `config_simulator.py:44,74,107,128,144,411-413,512,542` (isian awal, bukan aturan). Jadwal penjadwal
(`scheduler_service.py:127-202`, `hour`/`interval_*`): waktu mesin, bukan aturan nilai; kunci `scheduler.configure` ada (`config_catalog_core.py:1242`) — apakah selang kini
terbaca (temuan KP-09 lama) tidak saya verifikasi ulang. Terbilang `pdf_engine.py:80`, `docPrint.js:16-19`.
Frontend: `use-toast.js:6`, `U300Operations.jsx:124` (1 MB), `UKURAN_HALAMAN` di `CapaianSourcesPanel.jsx:23`, `ArticleRatesTable.jsx:38`.

## C. Kinds (c) — sudah dapat dikonfigurasi (verifikasi di HEAD)
Registry 490 kunci aktif; menurut kelompok yang dicari:
* **Komisi** — 17 kunci (`config_catalog_core.py:389-548`): `commission.strategy`, `incentive_unit`, `default_margin_cap_pct` (50,0 `:412`),
  `discount_threshold_type/threshold/mechanic/factor/potong_rp` (`:423-465`), `price_basis/price_bands/price_source_rules` (`:489-510`),
  `achievement_multiplier/basis/tiers` (`:526-541`); tarif per satuan per varian/artikel/kategori/PT di koleksi `incentive_rates`
  (`commission_rules.py:117-122`, `muat_indeks_tarif`); definisi insentif ber-versi `incentive_definitions.py:5-48`.
* **Audit lama sudah selesai:** blokir kredit 14 hari & peringatan 80 % → `ar.overdue_block_days`, `ar.credit_warning_pct` (`customer_service.py:12-15`,
  `ar_aging_service.py:34-36`; KF-T7/CR-03); termin bawaan per PT (KP-11, `config_service.py:316`); reservasi 3 hari (KP-28, `inventory_service.py:38`); penerima
  & ambang notifikasi (KP-20, `alert_service.py:23-26`, `reminder_policy`); PTKP/TER/pasal 17 (KP-36) → 6 kunci `bertanggal`
  (`hr_payroll_service.py:46-54`); cadangan beda registry (Lampiran H) → `default_of` (`so_approvals.py:225-229`, `customer_service`).
* **Keuangan:** ambang persetujuan (`config_catalog_approval_matrix.py:82`, `kontrol.*` `config_catalog_kontrol.py:252-295`), kontrabon
  (`config_catalog_contrabon.py:62`), kas/kasus (`config_catalog_case.py:71`), bank (`config_catalog_bank.py:81`), selisih bayar
  (`config_catalog_payment.py:314`, Rp1.000.000), DP bawaan 30 % (`:55`), antar-PT (`config_catalog_interco.py:73`), PPN/pajak
  (`tax_config_service.py:28-35`), denda (`penalty_service.py` baca `rate` dari kebijakan), pita umur piutang (`ar.aging_buckets` `:263`).
* **Penjualan/gudang:** `inventory.min_cut_qty`, `stock.atp_horizon_days`, `cutting.wait_*`, `qc.grade_thresholds.*`,
  `makloon.*`, `inventory.reorder.safety_days`, `inventory.stock_analytics.trend_*`.

## D. Riwayat / tanggal berlaku — dukungan dan celah
**Mesin pengaturan MENDUKUNG "berlaku mulai tanggal".** `config_values` append-only dengan `value`, `prev_value`, `effective_from`,
`effective_to`, alasan, pelaku (`services/config_resolver.py:6-18,575-576`); baca historis `resolve(key, ctx, at=…)` (`:354,390`);
perubahan berjadwal diterapkan oleh `ensure_due_applied` (`:796-799`). **Namun pembacaan historis hanya berlaku untuk kunci
`bertanggal=True`** (`config_registry.py:382-384`): kunci biasa diproyeksikan ke `system_settings` tanpa tanggal
(`config_resolver.py:605-620`), sehingga nilai yang dijadwalkan ikut terbaca untuk tanggal lampau bila mesin membaca lapisan lama.
Kunci bertanggal saat ini (9): `commission.achievement_multiplier/basis/tiers` (`config_catalog_core.py:482-487`) dan 6 kunci PPh 21
(`config_catalog_ops.py:589`, `hr_payroll_service.py:46-54`).

**Belum bertanggal tetapi lazimnya berubah menurut waktu/regulasi:**
| Kunci | Bukti | Dampak |
|---|---|---|
| `tax.ppn_rate`, `tax.dpp_nilai_lain`, `tax.ppn_mode` | tidak bertanggal; rezim 11→12 diterapkan migrasi menimpa (`config_service.py:380-387`); `tax_config_service.py:42-43` hanya memotret `berlaku_pada` per dokumen | dokumen lama aman (potret per dokumen), laporan pajak bulanan dihitung ulang memakai nilai sekarang bila membaca pengaturan |
| `hr.bpjs.*` (tarif + plafon 12.000.000 / 10.042.300) | tidak bertanggal; `hr_service.py:25-27` | hitung ulang slip lama memakai tarif baru |
| `hr.overtime.*`, `ar.denda_rate_pct_per_month` | tidak bertanggal | denda/lembur periode lalu berubah saat dihitung ulang |
| `commission.price_bands`, `price_basis`, `price_source_rules`, `default_margin_cap_pct`, `discount_*` | tidak bertanggal (`config_catalog_core.py:489-510`, `:412-465`) | **aman untuk pesanan** (potret), tetapi simulasi "aturan sekarang" bergeser |
| Tarif per satuan (`incentive_rates`) | satu dokumen per sasaran, tanpa `effective_from`/versi; hanya jejak audit `before/after` (`commission_rate_service.py:359-364`) | pesanan baru memakai tarif baru; tak ada jadwal "mulai 1 Des" |

**Apakah komisi mengubah bulan lalu?** Tidak, lewat tiga pengaman:
1. **Potret per baris pesanan (KA-4):** `commission_rules.potret_pesanan` (`:391-411`) menulis `items[].commission_rule` (tarif, batas margin, pita,
   aturan diskon) saat pesanan dibuat, dipanggil di `routers/sales_orders.py:397`; satu-satunya `insert_one` pesanan ada di `:804`.
   Pesanan lama diisi `backfill_so_line_commission_rule` (`bootstrap.py:1184`, sumber `isi_awal`); mesin membaca potret `aturan_baris` (`commission_rules.py:451-455`).
   **Celah:** baris tanpa potret memakai aturan HARI INI (`sumber="saat_hitung"`, `:441-448`) — mis. pesanan yang dibuat jalur lain bila ada, atau backfill belum jalan.
2. **Pengali capaian bertanggal + beku:** dibaca pada akhir bulan komisi (`aturan_capaian(at=…)` `:175-182`, `config_catalog_core.py:482-484`) dan
   dibekukan per bulan di `commission_period_rules` saat akrual (`commission_rules.py:525-541`, `:866-869`; dianulir bila jurnal akrual dianulir).
3. **Saldo potongan terbawa** `commission_carry_balances` (`:548-551`).

**Celah yang perlu keputusan:** (i) tarif per satuan tidak bisa dijadwalkan ("berlaku mulai tanggal"); perubahan berlaku seketika untuk pesanan BARU;
(ii) `commission.default_margin_cap_pct` PT hanya diambil saat potret (`:331-345` via `potret`), tidak bertanggal; (iii) simulasi (`CATATAN_SIMULASI`,
`sales_force_service.py:20-22`) menyatakan hal ini apa adanya.

## E. Rekomendasi urutan
1. S (1 hari): A2-1…A2-5 (pita umur & ambang kritis), A4-1 (makloon 0,95, perlu keputusan pemilik: bawaan 95), A5-3 (`or N`).
2. M: A5-1/A5-2 satu sumber nilai bawaan; jadikan `tax.ppn_rate`, `hr.bpjs.*`, `ar.denda_rate_pct_per_month` kunci `bertanggal` (perlu pembaca `at=`
   di `get_effective_settings`; risiko: semua pembaca lama).
3. M: tarif komisi per satuan ber-versi (`effective_from`, riwayat) atau kunci registry bertanggal untuk tarif kategori; sebelum itu pastikan tidak ada pesanan tanpa potret.
4. Putuskan nasib strategi arsip `achievement_tiered` (A1-1): hapus atau jadikan tabel pengaturan.
