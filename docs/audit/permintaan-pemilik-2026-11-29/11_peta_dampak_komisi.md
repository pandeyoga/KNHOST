# Peta dampak — aturan komisi baru (29 Nov 2026)

Tanggal: 29 Nov 2026 · kode dianalisis di `0591943` (HEAD kini `5cd32e7`, beda hanya berkas rencana) · **riset saja**: tidak ada
berkas repo yang diubah, tidak ada server dijalankan.
Pemicu: prinsip pemilik 29 Nov "setiap perubahan wajib menelusuri dampak lintas fitur"
(`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md:113-126`), dengan contoh co-sales.
Aturan yang dipetakan: bagian G, jawaban pemilik dan lanjutannya, serta dua prinsip (izin, nilai bertanggal) di dokumen
yang sama (`:11-112`, `:228-263`), ditambah pemetaan ke sistem KA di `docs/audit/permintaan-pemilik-2026-11-29/03_komisi_final.md`.

Status: **ikut berubah** = dikerjakan dalam paket komisi · **cukup diverifikasi** = kode tidak diubah, dibuktikan dengan
uji · **tidak terdampak**. Ukuran S/M/L mengikuti skala `03_komisi_final.md` §6.


## 0. Ringkasan

1. **Co-sales sudah ada.** Pelanggan dan pesanan punya `sales_team`, yaitu 1 PIC, co-sales, dan `split_pct` dengan
   Σ = 100 (`backend/schemas.py:64-67`, `:115`, `:554`). Pesanan memotret tim dari checkout, dengan cadangan tim pelanggan
   (`backend/routers/sales_orders.py:749-751`). Mesin komisi mengalikan komisi per baris dengan porsi anggota
   (`backend/services/sales_force_service.py:616-627`, `backend/services/commission_rules.py:344-347`).
   **Yang belum ada:** aturan bulanan. Omzet per kelompok, komisi tambahan, insentif revenue, dan penalti belum punya cara
   membagi omzet atau revenue pesanan bersama.
2. **Atribusi sudah bercabang sebelum aturan baru masuk.** Ada lima jalur yang tidak sepakat soal siapa pemilik angka
   dan uang mana yang dihitung (§1). Akibatnya komisi per satuan dan jenjang bulanan akan dihitung dari dua dunia berbeda.
3. **Tiga cacat sekarang yang akan membesar** (dibereskan sebelum, atau bersama, lapisan bulanan): (a) mesin menghitung
   **semua** baris `payments[]` sebagai "dibayar", termasuk nota kredit retur/amandemen, hapus sisa, saldo kredit, dan kasus
   (`sales_force_service.py:636-639`), sehingga retur dan retur tukar bisa memberi komisi ganda (D-15, D-16); (b) pesanan
   walk-in atau tanpa tim **tidak berkomisi** di mesin, tetapi **masuk omzet** di Capaian (D-09); (c) KPI dan papan
   peringkat memakai pemilik pelanggan **saat ini** tanpa split (D-05).
4. **Pembekuan bulan baru membekukan jenjang capaian, belum hasilnya** (`commission_rules.py:816-872`). Lapisan baru wajib
   membekukan omzet per kelompok, revenue, jenjang, dan penalti.

## 1. Peta atribusi hari ini (sumber kebenaran yang bercabang)

| # | Jalur | Siapa pemilik angka | Uang yang dihitung · tanggal | Pemakai |
|---|---|---|---|---|
| A | Mesin komisi per baris `_compute_commission_per_sku` | `SO.sales_team` × `split_pct`; SO tanpa tim → pemegang pelanggan **saat ini** (`sales_force_service.py:595-627`) | semua `payments[]` · `created_at` lalu `date` (`:636-639`) | slip gaji, akrual, kartu, HP, beranda |
| B | `sales_kpi`, `leaderboard`, `base_amount`/`achievement_pct` keluaran mesin | pemegang pelanggan saat ini, **tanpa split, tanpa co-sales** (`:100-122`, `:717-718`, `:794-819`) | semua `payments[]` · `created_at` dulu (`:118-122`) | papan peringkat, "peringkat saya", strategi arsip (`:315-343`) |
| C | Fakta insentif & Capaian (`fact_shipment_sales`, `fact_collections`, `fact_sales_lines`) | potret `sales_attribution` + split (`backend/services/incentive_facts.py:78-82`, `backend/services/analytics_facts.py:63-72`); mode `pemilik_pelanggan` → pemilik saat ini (`backend/services/incentive_achievement.py:323-326`) | hanya `kas`/`deposit`/`titipan_bank` (`incentive_achievement.py:57`, `:400-404`) · `date` dulu (`incentive_facts.py:276`) | pengali capaian (`commission_rules.py:553-556`), Capaian, Lembar Insentif, Insentif Saya, daftar sales akrual |
| D | Ekspor "Rapor Sales (atribusi split)" | `sales_team.split_pct` (`backend/services/export_registry_more.py:77-98`) | `ar_receipts.allocations` (`:85`) | ekspor staf |
| E | Tanya KN `fact_sales_lines` | `ai.sales_attribution` `team_split`/`customer_owner` (`backend/config_catalog_ai.py:15`, `analytics_facts.py:204`) | — | asisten AI |

Potret `sales_attribution` ditulis saat SO dibuat (`sales_orders.py:797-803`, `analytics_facts.py:41-60`), dengan urutan:
tim → `sales_id` pesanan → pembuat berkategori sales → pemilik pelanggan. Mesin (A) **tidak** membaca potret ini.


## 2. Butir dampak

### 2.1 Co-sales / komisi bersama

**D-01 · Tim sales & split pada pesanan dan pelanggan** — ikut berubah · M · risiko tinggi
- Kini: validasi SO hanya memeriksa id tidak kosong, maksimal anggota, tepat 1 PIC, dan Σ 100 (`backend/services/sales_order_helpers.py:24-58`); tidak
  ada izin khusus untuk menambah co-sales atau mengubah split saat checkout (`sales_orders.py:750`), dan tidak ada pemeriksaan bahwa anggota adalah
  akun sales aktif di PT itu; FE mengunci `MAX_GROUP_SALES = 2` (`frontend/src/features/pos/SalesTeamEditor.jsx:7`, `:18`, `:74`), padahal BE membaca
  `sales.group_sales_max_members` (`backend/config_catalog_nilai.py:94`, `backend/services/customer_service.py:24-28`); split kosong dibagi rata
  otomatis (`customer_service.py:38-42`).
- Dampak: split kini menggerakkan empat lapisan uang. Sales bisa memasukkan dirinya 50% ke pesanan pelanggan orang lain.
- Ubah: izin baru, misalnya `order.set_sales_team`; tanpa izin itu, tim = tim pelanggan; anggota wajib ada di `incentive_targets.sales_roster` PT
  pesanan; FE membaca pengaturan; tim terkunci sesudah ada bayar atau sesudah bulannya final (D-07); jejak audit.
- Uji: checkout oleh aktor tanpa izin → tim pelanggan yang dipakai; anggota bukan sales → 400; batas anggota = nilai pengaturan PT;
  `scripts/audit_sales_roles_ux.py` hijau.

**D-02 · Komisi per satuan × porsi split** — cukup diverifikasi (+ kecil) · S · sedang
- Kini: `bobot = split_pct/100` dikalikan **sesudah** batas margin (`sales_force_service.py:616-621`,
  `commission_rules.py:344-347`). Jenjang selisih per baris sama untuk semua anggota.
- Dampak: tarif toko "khusus sales tertentu" (G16, `03_komisi_final.md` §4 #10) bertabrakan dengan potret, yang dibuat
  per baris, bukan per anggota (`commission_rules.py:212-232`).
- Ubah: potret menyimpan kandidat tarif per anggota, atau mesin memilih tarif per anggota saat menghitung (Q-03).
- Uji: SO 1.000 yd, split 60/40, selisih 1.600/yd → tarif 100 → 60.000 / 40.000; lalu kasus yang sama dengan tarif toko
  khusus PIC.

**D-03 · Omzet bulanan & komisi tambahan untuk SO bersama** — ikut berubah · M · tinggi
- Kini: lapisan ini belum ada; fakta sudah membagi nilai per anggota sampai sen (`analytics_facts.py:75-91`; `incentive_facts.py:108-129`, `qty_base ×
  split` di `:129`); basis "saat pesanan dibuat" sudah tersedia: `insentif.dasar_omzet = pesanan` → `fact_sales_lines.net_alloc`
  (`incentive_achievement.py:12-13`, `:288-293`).
- Dampak: SO 2 M dibagi 50/50 bisa dihitung per porsi (1 M + 1 M, bisa tidak ada yang mencapai ambang 2 M) atau penuh
  (keduanya mendapat +50/yd atas yard porsinya). Selisih uangnya besar.
- Ubah: omzet per (sales, PT, bulan, kelompok) dari satu pengumpul, yaitu fakta ber-split. "+50 untuk seluruh satuan bulan
  itu" = Σ qty dasar porsi anggota.
- Uji: dua sales, SO bersama + SO sendiri, ambang tepat di batas; bandingkan dengan hitung tangan per porsi dan penuh.

**D-04 · Insentif revenue & penalti untuk SO bersama** — ikut berubah · M · tinggi
- Kini: `fact_collections` sudah dibagi per anggota (`incentive_facts.py:280-292`). Penalti dan insentif belum ada.
- Dampak: co-sales minor bisa jatuh di bawah 300 jt dan **seluruh** komisinya hangus (G12); PIC bisa naik ke jenjang 3 jt; urutan potongan 500 rb
  terhadap saldo potongan BTP-5 belum ditentukan (D-33).
- Ubah: revenue per porsi (usul), penalti per orang per PT, ambang sebagai kunci bertanggal (D-40).
- Uji: tiga sales, porsi 70/30 di 4 SO → jenjang dan penalti tiap orang; Σ slip = Σ akrual.

**D-05 · Satu atribusi untuk semua lapisan** — ikut berubah · L · tinggi
- Kini: lima jalur di §1. Mesin (A) memakai tim SO; KPI (B) memakai pemilik saat ini tanpa co-sales; Capaian (C) memakai potret; Satu respons mesin
  memuat dua angka "capaian": `achievement_pct` dari KPI (`sales_force_service.py:717-718`) dan `achievement_multiplier.info.capaian_pct` dari fakta
  (`:764`).
- Dampak: jenjang dari B atau C tidak cocok dengan qty per satuan dari A, dan papan peringkat menyalahi slip.
- Ubah: satu pemilik angka = potret `sales_attribution`, dengan cadangan tim SO; mesin, `sales_kpi`, dan `leaderboard` memakainya; ekspor D
  diselaraskan atau diberi catatan.
- Uji: `scripts/komisi/banding_mesin_komisi.py` (lama vs baru) di data acuan. Beda hanya boleh di pesanan tanpa tim dan
  walk-in, dan tiap beda dilaporkan. Mengubah angka bulan lalu = STOP & ASK.

### 2.2 Perubahan atribusi

**D-06 · Pindah sales pelanggan (`sales_force.assign`)** — cukup diverifikasi + keputusan · S · sedang
- Kini: reassign mengganti PIC tim pelanggan; pendamping tetap; tujuan yang sudah pendamping digabung ke PIC (`backend/routers/crm.py:84-121`); SO
  lama tetap memegang tim dan potretnya, **kecuali** SO tanpa tim. SO tanpa tim mengikuti pemilik baru di mesin (`sales_force_service.py:622-625`) dan
  di KPI (`:102-113`); mode Capaian `pemilik_pelanggan` ikut memindahkan pesanan lama (`incentive_achievement.py:16-17`).
- Dampak: bayar sesudah pindah atas SO lama masuk ke sales lama, termasuk revenue untuk insentif dan penalti.
- Ubah: tidak ada bila pemilik setuju "potret menang"; mode `pemilik_pelanggan` dilarang untuk lapisan bulanan.
- Uji: perluas `backend/tests_mem/test_KMT1_pengalihan.py`: pindah di tengah bulan, bayar SO lama sesudahnya → komisi,
  omzet, dan revenue tetap milik sales lama.

**D-07 · Mengubah tim pada SO yang sudah ada** — ikut berubah (bila disetujui) · M · sedang
- Kini: **tidak ada jalur**. Tim SO hanya ditulis saat dibuat (`sales_orders.py:750`); skrip data lama menulis langsung
  (`backend/scripts/uat24_f0_data.py:50-51`).
- Dampak: salah pilih co-sales hanya bisa dikoreksi dengan batal lalu buat ulang, yang memicu koreksi BTP-5 dan mengubah
  omzet.
- Ubah: aksi ber-izin "Ubah tim pesanan" (alasan + audit) → tulis ulang `sales_attribution` → `incentive_facts.rebuild`
  SO itu. Ditolak bila bulan bayarnya sudah final, atau koreksinya masuk bulan berjalan.
- Uji: ubah sebelum bayar → pindah; ubah sesudah final → ditolak atau dikoreksi; INV-KM-3 (`incentive_facts.py:707`) = 0.

**D-08 · Sales keluar / akun dinonaktifkan** — ikut berubah · M · tinggi (uang tertahan)
- Kini: nonaktif hanya mengubah status (`backend/routers/users.py:223-230`); pelanggan tetap milik sales lama; antrean "Pelanggan tanpa sales" hanya
  menangkap pemilik kosong (`backend/services/work_desk_service.py:338-345`); akrual memuat akun nonaktif yang punya fakta
  (`backend/services/incentive_targets.py:79-96`), sedangkan gaji hanya memuat karyawan keluar di bulan keluarnya
  (`backend/services/hr_payroll_service.py:638-645`). Diakru, tidak pernah dibayar; SO baru mewarisi PIC nonaktif (`customer_service.py:93-101`).
- Ubah: antrean "pelanggan milik sales nonaktif"; checkout menolak anggota nonaktif; komisi sesudah keluar sesuai Q-05; akrual hanya untuk penerima
  yang bisa dibayar.
- Uji: nonaktifkan sales ber-SO berpiutang, bayar bulan berikutnya → sesuai keputusan; `incentive_payroll.cek_hutang_insentif`
  (`backend/services/incentive_payroll.py:409`) tanpa selisih.

**D-09 · Pelanggan tanpa sales, walk-in showroom, house account** — ikut berubah · M · tinggi
- Kini: walk-in dibuat tanpa pemilik dan tanpa tim (`uat24_f0_data.py:62-66`); checkout mengisi tim kosong
  (`frontend/src/features/pos/SalesTeamEditor.jsx:30-42`); mesin melewati SO tanpa tim yang pelanggannya bukan milik sales itu
  (`sales_force_service.py:622-625`), jadi **penjualan showroom tidak berkomisi**; potret dan fakta mengatribusikannya ke pembuat berkategori sales
  (`sales_orders.py:787`, `analytics_facts.py:56-60`), jadi **masuk omzet dan revenue**; konsep house account tidak ada.
- Ubah: SO walk-in memotret tim pembuat bila pembuatnya sales. Selain itu SO ditandai "tanpa sales": tidak berkomisi dan
  tidak masuk omzet siapa pun (Q-06, Q-07).
- Uji: walk-in oleh sales S → mesin dan Capaian sama-sama milik S (atau sama-sama tidak); pelanggan tanpa sales → masuk
  antrean, tidak berkomisi.

### 2.3 Siklus hidup pesanan

**D-10 · Amandemen qty / tambah baris (override)** — ikut berubah · M · sedang
- Kini: baris tambahan tidak memotret `commission_rule` maupun harga pembanding (`backend/services/so_override_service.py:219-241`); baris itu
  dihitung dengan aturan saat hitung (`commission_rules.py:455-461`), lalu diisi saat aplikasi menyala berikutnya dengan aturan **hari itu**
  (`backend/bootstrap.py:1184-1194`); qty yang diubah langsung menulis `base_quantity` (`so_override_service.py:338-346`).
- Dampak: dengan tarif bertanggal, baris tambahan memakai tarif tanggal restart. Omzet "nilai SO saat dibuat" (G10) perlu
  memilih nilai awal atau nilai sesudah amandemen (Q-09).
- Ubah: `_new_item` memanggil `potret_pesanan` dengan waktu pesanan, dan ikut memotret harga beli komisi.
- Uji: SO dibuat sebelum ganti tarif, baris ditambah sesudahnya → tarif lama.

**D-11 · Amandemen harga sesudah terbit → nota kredit/debit** — ikut berubah · M · tinggi
- Kini: SO yang sudah dibayar atau berfaktur memakai nota, `items` tidak diubah (`backend/services/amendment_service.py:20-26`, `:294-297`, `:412`);
  nota kredit masuk `payments[]` `kind="nota_kredit"` (`backend/services/credit_note_service.py:440-466`), dan mesin menghitungnya sebagai uang masuk
  (`sales_force_service.py:636-639`); jenjang tetap dihitung dari `line_total` lama (`commission_rules.py:338-339`).
- Ubah: mesin hanya menghitung jenis uang yang disepakati (D-26); harga bersih per satuan dikurangi bagian nota kredit per baris; nota debit tetap
  menambah tagihan (`customer_service.py:133-139`).
- Uji: SO 10 jt lunas, nota kredit harga 1 jt → jenjang mengikuti harga baru; revenue tidak naik.

**D-12 · Kirim sebagian** — cukup diverifikasi · S · rendah
- Kini: komisi mengikuti fraksi bayar, bukan kiriman (`sales_force_service.py:631-641`). Capaian bawaan memakai omzet
  `terkirim` (`backend/config_catalog_insentif.py:15`).
- Ubah: lapisan omzet membaca dasar `pesanan` (kunci sendiri), bukan definisi Capaian PT.
- Uji: SO 100.000 yd, kirim 40% → omzet bulan pesanan = 100%.

**D-13 · Tutup sisa (BTP-4/5)** — ikut berubah · M · sedang
- Kini: dasar asli disimpan di `closed_short.commission_basis` (`backend/services/so_close_remaining_service.py:427`);
  koreksi negatif masuk bulan peristiwa (`sales_force_service.py:443-511`); omzet fakta `pesanan` membaca baris sekarang.
- Dampak: omzet bulan asal turun mundur, sehingga +50/yd yang sudah dibayar bisa "tidak tercapai".
- Ubah: hasil bulanan beku (D-30); pengurangan omzet sesudah final dikoreksi di bulan peristiwa atau diabaikan (Q-08).
- Uji: perluas `backend/tests_mem/test_BTP5_komisi_koreksi.py`: omzet bulan lalu 2,05 M, tutup sisa 0,1 M bulan ini →
  bulan lalu tetap.

**D-14 · Pembatalan (sebelum / sesudah bayar)** — ikut berubah · M · tinggi
- Kini: batal mencap `cancelled_at` dan memindah uang muka ke titipan (`backend/services/so_cancel_service.py:177-188`); fakta `is_live=False`
  (`analytics_facts.py:116`), jadi omzet bulan pesanan turun saat fakta dibangun ulang; co-sales boleh mengajukan batal
  (`so_cancel_service.py:77-86`).
- Ubah: omzet beku per bulan; koreksi di bulan batal lewat saldo potongan.
- Uji: SO bulan M (lunas DP) final, batal di M+1 → M tetap; M+1 berkoreksi; penalti M+1 dari revenue bersih.

**D-15 · Retur & nota kredit retur** — ikut berubah · L · tinggi
- Kini: nota kredit retur dialokasikan ke SO asal sebagai `nota_kredit` (`backend/services/return_service.py:448`, `credit_note_service.py:459`);
  mesin menghitungnya sebagai bayar, jadi barang yang diretur **ikut berkomisi**. SO yang sudah lunas → nota menjadi saldo kredit, dan komisi asal
  tidak turun; Capaian mencatat retur negatif di bulan retur (`incentive_achievement.py:375-378`); belum ada uji komisi untuk retur
  (`backend/tests_mem/test_KA5_mesin.py`, `test_KA6_capaian.py`).
- Ubah: qty retur jadi baris koreksi seperti BTP-5, lewat saldo potongan (`commission_rules.py:701-778`); `nota_kredit` keluar dari "dibayar"; omzet
  dan revenue sesuai Q-08.
- Uji: SO 1.000 yd lunas, retur 200 yd bulan berikutnya → −200 × tarif; SO belum lunas + retur → fraksi tidak naik.

**D-16 · Retur tukar (pesanan pengganti)** — ikut berubah · M · tinggi
- Kini: pengganti = SO baru dengan harga asal (`special_approval`), tanpa tim di payload, sehingga mewarisi tim pelanggan **saat ini**
  (`backend/services/return_replacement_service.py:120-158`); pengganti dilunasi saldo retur `saldo_kredit` (`return_replacement_service.py:194-205`,
  `backend/services/store_credit_service.py:275`), dan mesin menghitungnya sebagai bayar; komisi asal tetap (D-15) dan pengganti berkomisi lagi.
  **Komisi ganda.**.
- Ubah: SO bertanda `replacement_for_return` (`return_replacement_service.py:161`) tidak berkomisi dan tidak masuk omzet,
  atau berkomisi sebagai pengganti tim asal (Q-08).
- Uji: retur tukar 100 yd atas SO lunas → Σ komisi asal + pengganti = komisi 100 yd sekali.

**D-17 · Pesanan khusus (OD → SO)** — cukup diverifikasi + keputusan · S · sedang
- Kini: konversi membuat SO tanpa `sales_team`, jadi mewarisi tim pelanggan; nama sales OD diabaikan (`backend/routers/special_orders.py:1402-1423`);
  asal harga `special_order` bisa diberi pengali tetap (`commission_rules.py:15`, `:295-299`); biaya MTO sering 0 saat SO lahir
  (`sales_orders.py:385-395`).
- Ubah: tim OD dibawa ke SO; aturan "harga beli tidak diketahui" disepakati.
- Uji: OD oleh X untuk pelanggan milik Y → sesuai keputusan.

**D-18 · Sample (berbayar / gratis)** — cukup diverifikasi · S · rendah
- Kini: `order_type=sample` dan `sample_billing` (`sales_orders.py:230-234`, `:780-782`). Sample gratis bernilai 0 dan
  dilewati mesin (`sales_force_service.py:631-633`); sample berbayar berkomisi biasa.
- Ubah: saring `order_type` bila pemilik memutuskan begitu (Q-14).
- Uji: SOS berbayar → masuk atau tidak sesuai keputusan.

**D-19 · POS/showroom tunai** — ikut berubah (bersama D-09) · S · sedang
- Kini: jalur SO yang sama; pelanggan tunai = walk-in (`docs/audit/permintaan-pemilik-2026-11-29/02_showroom_kas_lokasi.md:31-45`).
  Ubah: lihat D-09; paket showroom C5 wajib memakai aturan atribusi yang sama.

**D-20 · Antar-PT & stok PT lain** — cukup diverifikasi · S · sedang
- Kini: penjualan antar-PT tidak lewat SO pelanggan (`backend/services/group_partner_service.py:1-30`); SO yang barangnya dari PT lain memotret WAC PT
  penjual (`sales_orders.py:385-395`). Roll dinilai ulang ke harga beli internal (`backend/services/roll_cost_history.py:31`), jadi harga beli komisi
  memuat margin PT lain.
- Ubah: harga beli komisi baris lintas-PT sesuai G1.
- Uji: SO KSC dengan stok Kanda → jenjang sama dengan stok sendiri pada harga beli yang sama.

### 2.4 Harga

**D-21 · Basis "selisih harga jual − harga beli", sebelum PPN** — ikut berubah · M · tinggi
- Kini: pengali harga hanya mengenal `diskon_baris`/`pricelist` (`commission_rules.py:286-315`). Harga bersih =
  `line_total/base_qty` (`:338`), dan `line_total` termasuk PPN bila PT `included` (`backend/services/config_service.py:718-727`).
- Ubah: basis `selisih_beli` dengan pita Rp per satuan yang memberi tarif tetap 75/100/150 dan 300/400/600 (G3/G4, bisa diatur); PPN dikeluarkan dari
  harga jual; jual rugi → 0 per satuan, tetap ikut omzet dan revenue (G5).
- Uji: batas tepat 1.500 dan 1.499,99; PT `included` vs `excluded` memberi jenjang sama; jual rugi → komisi 0, omzet tetap.

**D-22 · Sumber harga beli** — ikut berubah · M · tinggi
- Kini: potret `unit_cost` = WAC saat SO, atau `harga_pokok` (`sales_orders.py:385-395`); mesin memakai cadangan WAC **kini**
  (`sales_force_service.py:578-593`), sehingga jenjang bisa bergeser; daftar harga beli pemasok hanya untuk PO (`03_komisi_final.md` §3).
- Ubah: isian "harga beli komisi awal = daftar harga rata-rata", lalu HPP nyata (G1); potret menang; cadangan "saat hitung" dilarang untuk jenjang.
- Uji: WAC berubah sesudah SO → jenjang tetap; SO tanpa biaya → tarif sesuai keputusan.

**D-23 · Harga khusus, harga pelanggan, aturan asal harga** — cukup diverifikasi · S · sedang
- Kini: harga khusus lewat persetujuan yang ada (G19), baris `special_approval` (`sales_orders.py:340-360`).
  `price_source_rules` `pengali_tetap` bisa memotong lagi (`commission_rules.py:295-299`).
- Ubah: pada basis baru, aturan asal harga = "ikut pita" supaya tidak dipotong dua kali.
- Uji: harga khusus 17.000, harga beli 15.500 → tarif 100 tanpa pengali tambahan.

**D-24 · Diskon, batas margin, pembulatan** — ikut berubah (kecil) · S · sedang
- Kini: diskon manual 0 (`sales_orders.py:350`); diskon pesanan 0 saat dibuat (`:372`) tetapi dipakai saat amandemen
  (`so_override_service.py:373-376`); batas margin 50% → komisi 0 bila margin ≤ 0 (`commission_rules.py:344-347`); mesin memakai float, Capaian
  memakai sen bulat (`incentive_achievement.py:20-21`).
- Ubah: batas margin dilewati pada basis baru; harga bersih per satuan dibulatkan sekali sebelum memilih jenjang; uang
  dalam sen.
- Uji: selisih 1.499,995 → jenjang konsisten; Σ rincian = total.

**D-25 · Satuan & kelompok woven/knitting/printing** — ikut berubah · S · sedang
- Kini: `base_unit` bawaan "meter" (`sales_orders.py:376-377`); kategori dan satuan dari master (`03_komisi_final.md`
  §2.2); printing bisa yard atau kg.
- Ubah: kelompok omzet = pengaturan (kategori → kelompok, atau satuan dasar → kelompok); cek master data.
- Uji: printing kg masuk kelompok sesuai pengaturan; produk "meter" ditolak atau dikonversi.

### 2.5 Pembayaran → revenue

**D-26 · Jenis uang yang dihitung "dibayar"** — ikut berubah · M · tinggi
- Kini: mesin dan KPI menjumlah semua `payments[]` (`sales_force_service.py:118-122`, `:636-639`), termasuk: `nota_kredit`; `hapus_sisa`
  (`backend/services/payment_variance_service.py:612`); `saldo_kredit` dan `kasus` (`backend/services/ar_allocation_service.py:50-59`).
  Capaian hanya menghitung `kas`, `deposit`, dan `titipan_bank` (`incentive_achievement.py:57`).
- Ubah: satu daftar jenis "uang dari klien" sebagai pengaturan, dibaca mesin, KPI, dan Capaian.
- Uji: hapus sisa 100 rb, nota kredit 1 jt, saldo kredit 500 rb → tidak menambah komisi maupun revenue.

**D-27 · Bulan pembayaran** — cukup diverifikasi + keputusan · S · sedang
- Kini: mesin membaca `created_at` dulu (`sales_force_service.py:638`); fakta membaca `date` dulu (`incentive_facts.py:276`); baris baru menulis
  keduanya sama (`ar_allocation_service.py:230-234`), jadi bedanya hanya di baris lama; lapor bayar dan F1 memakai tanggal transfer atau mutasi
  (`backend/services/payment_report_service.py:287`, `:301`), sehingga bayar bertanggal bulan final bisa masuk mundur.
- Ubah: satu pembaca tanggal. Bayar bertanggal bulan final dihitung di bulan berjalan (usul, Q-10).
- Uji: kwitansi 31 Okt dicatat 2 Nov sesudah Oktober final → masuk November; Oktober tetap.

**D-28 · DP, titipan, kelebihan bayar, pembalik, lintas-PT** — cukup diverifikasi · S · sedang
- Kini: DP dihitung saat dibayar (sesuai contoh G11); titipan dihitung saat dialokasikan (`deposit`, `backend/services/ar_receipt_service.py:422`);
  pembalik negatif di bulan batal (`incentive_facts.py:19-21`); kelebihan bayar → titipan; SO dikelompokkan per PT pesanan
  (`sales_force_service.py:628`, `:727-740`).
- Ubah: tidak ada, selain D-26 dan D-27.
- Uji: titipan Okt dipakai Nov → revenue Nov; pembalik Nov atas bayar Okt → revenue Nov turun, Oktober tetap.

### 2.6 Periode bulanan, gaji, PT

**D-30 · Pembekuan bulan (KA-6)** — ikut berubah · L · tinggi
- Kini: hanya jenjang capaian yang beku; `sales[]` hanya catatan (`commission_rules.py:816-872`). Hasil dibaca ulang dari
  data.
- Ubah: dokumen beku per (PT, bulan, sales) berisi omzet per kelompok, qty, revenue, jenjang, tambahan, insentif, penalti,
  dan versi aturan. Bulan final dibaca dari dokumen beku; perubahan sesudahnya = koreksi bulan berjalan.
- Uji: akrual Oktober, lalu batal/retur/bayar mundur di November → Oktober identik, rincian dan totalnya.

**D-31 · Akrual & daftar penerima komisi (H1/H2)** — ikut berubah · M · tinggi
- Kini: akrual memakai `sales_roster`, yaitu fakta ∪ peran acuan atau kategori sales (`backend/services/gl_service.py:4172-4189`,
  `incentive_targets.py:66-70`); slip hanya untuk kategori `sales` (`hr_payroll_service.py:350-352`); galat mesin ditelan menjadi 0 (`:360-361`);
  co-sales berperan non-sales diakru tetapi tidak dibayar; karyawan PT A yang berjualan di PT B tidak punya slip PT B; audit peran H1/H2
  (`docs/audit/permintaan-pemilik-2026-11-29/06_asumsi_nama_peran.md:99-100`).
- Ubah: satu penentu "berkomisi" berupa izin atau pengaturan bertanggal, dipakai checkout (D-01), akrual, dan slip;
  galat tidak ditelan.
- Uji: peran kustom ber-izin berkomisi → diakru = dibayar; galat mesin → proses gaji berhenti dengan pesan.

**D-32 · Slip gaji, jurnal, mode insentif** — ikut berubah · M · sedang
- Kini: lima mode `hr.payroll_commission_mode` (`backend/config_catalog_ops.py:793-807`); slip hanya punya satu angka komisi
  (`hr_payroll_service.py:482-483`, `:601-603`); posting membaca `commission_parts` (`backend/services/posting_registry.py:285-297`); mode
  `auto_and_sheet` berisiko bayar ganda bila insentif bulanan juga diketik di Lembar.
- Ubah: komponen terpisah (satuan, tambahan omzet, insentif, penalti); jurnal akrual dan pelunasan memakai Σ yang sama;
  Lembar dilarang memuat komponen otomatis.
- Uji: perluas `backend/tests_mem/test_KMT4_insentif_gaji.py`: Σ slip = akrual = jurnal; `auto_and_sheet` tanpa ganda.

**D-33 · Koreksi sesudah beku, saldo potongan, penalti tidak dibawa** — ikut berubah · M · tinggi
- Kini: total = max(0, mentah + saldo masuk), sisa negatif dibawa (`sales_force_service.py:727-740`;
  `commission_rules.py:603`, `:701-778`). G12: potongan 500 rb **tidak** dibawa; hangus = seluruh komisi bulan itu.
- Ubah: urutan tetap: mentah + saldo koreksi → hangus/potong → insentif; penalti dijepit di 0 dan tidak masuk `commission_carry_balances`; nasib saldo
  koreksi di bulan hangus sesuai Q-11.
- Uji: komisi 300 rb, revenue 500 jt → 0 tanpa saldo; koreksi −200 rb + hangus → saldo sesuai keputusan.

**D-34 · Per sales per PT (G14)** — cukup diverifikasi · S · rendah
- Kini: saldo per PT; "Semua PT" = Σ per PT (`sales_force_service.py:727-740`); capaian "Semua PT" ×1
  (`commission_rules.py:571-572`).
- Ubah: jenjang dihitung per PT; "Semua PT" menjumlahkan hasil per PT, tidak menghitung jenjang dari omzet gabungan.
- Uji: sales di dua PT, masing-masing 1,2 M → tidak ada tambahan 2 M.

### 2.7 Tampilan & visibilitas

**D-35 · Rincian faktor sales (KA-10)** — ikut berubah · M · tinggi
- Kini: daftar putih kunci rincian (`backend/services/incentive_me.py:89-100`); layar tidak menampilkan margin/HPP
  (`frontend/src/features/incentive/rincianKomisi.js:1-12`).
- Dampak: label "selisih Rp X dari harga beli" membuka harga beli kepada sales.
- Ubah: kode baris baru (jenjang tanpa angka, tambahan omzet, insentif, penalti, tarif toko, porsi co-sales). Angka selisih
  hanya untuk pemegang `incentive.view_margin` (`backend/permissions_config.py:1021-1031`).
- Uji: sales melihat "Jenjang 2 · 100/yd" tanpa harga beli; manajer ber-izin melihat selisih.

**D-36 · API komisi, HP sales, beranda** — ikut berubah · M · sedang
- Kini: `/sales/commission` mengembalikan respons mesin utuh, termasuk `kpi` (`crm.py:461-466`); HP memanggil `/sales/commission`,
  `/commission-history`, dan `/my-rank` (`frontend/src/features/sales/mobile/MobileCollectionTargets.jsx`); beranda dan estimasi memanggil mesin
  (`backend/services/home_service.py:69-71`, `:471-482`).
- Ubah: bidang baru dari lapisan bulanan; satu angka capaian (D-05); kartu HP menampilkan jarak ke jenjang berikutnya.
- Uji: tangkapan layar HP; Σ kartu = slip.

**D-37 · Papan peringkat & peringkat saya** — ikut berubah · S · sedang
- Kini: diurutkan dari `sales_kpi.total_sales` pemilik pelanggan saat ini (`sales_force_service.py:794-819`, `crm.py:422-447`).
- Ubah: memakai omzet dari D-05.
- Uji: SO 50/50 → peringkat memakai porsi.

**D-38 · Capaian, Lembar Insentif, ekspor** — cukup diverifikasi · S · sedang
- Kini: route di `backend/routers/incentive.py:266-311`, `:371-545`. Ekspor Rapor Sales memakai
  `ar_receipts.allocations` (`export_registry_more.py:85`), yaitu definisi uang ketiga.
- Ubah: kolom omzet dan revenue sama dengan lapisan bulanan; ekspor diselaraskan atau diberi keterangan.
- Uji: rekonsiliasi Capaian ↔ slip per sales per bulan.

**D-39 · Izin visibilitas nominal (permintaan baru)** — ikut berubah · S · sedang
- Kini: belum ada rancangan di repo (pencarian "samarkan/sembunyikan/lihat nominal" di `docs/` tidak menemukan unit untuk
  harga). Izin yang ada:
  - `od_pricing.view_cost` (`permissions_config.py:646-656`);
  - `incentive.view_margin`;
  - `boleh_lihat_komisi_sales` + `order.view_sales_kpi` (`sales_force_service.py:220-235`);
  - kartu pelanggan menyembunyikan angka kredit tanpa izin (`crm.py:79-81`).
- Dampak: SO bersama memperlihatkan nominal SO dan porsi rekan.
- Ubah: satu izin per jenis nominal (harga beli, margin, komisi rekan), dibaca rincian komisi, HP, dan ekspor.

### 2.8 Pengaturan & izin

**D-40 · Nilai bertanggal berlaku** — ikut berubah · L · tinggi
- Kini: hanya 9 kunci bertanggal (`docs/audit/permintaan-pemilik-2026-11-29/05_nilai_aturan_tertanam.md:123-130`); `incentive_rates` tanpa tanggal,
  unik per (PT, `rate_key`) (`backend/indexes.py:1217-1219`); jejak hanya audit (`backend/services/commission_rate_service.py:359-364`).
- Ubah: kunci `bertanggal=True` untuk pita selisih, kelompok, ambang omzet + tambahan, jenjang insentif, penalti, dan jenis uang dibayar; tarif toko
  (+sales) berversi `berlaku_mulai`/`sampai`; indeks unik memuat tanggal; satuan dibaca pada tanggal pesanan, lapisan bulanan pada akhir bulan.
- Uji: jadwal "mulai 1 Des" tidak mengubah November; pesanan 30 Nov memakai tarif lama.

**D-41 · Jenis sales dalam/luar** — ikut berubah (sebagian) · S · rendah
- Kini: tidak ada pembeda (`03_komisi_final.md` §2.11); sales luar ditunda (G7/G8). Ubah: penanda "jenis sales" (bawaan: dalam)
  disiapkan sekarang bersama D-31.

**D-42 · Persetujuan tarif toko / override** — cukup diverifikasi + keputusan · S · sedang
- Kini: ubah tarif cukup dengan `sales_force.update` (`backend/routers/incentive_rates.py:149`), tanpa empat mata. Ubah: bila
  diminta, pakai Aturan Persetujuan yang ada dengan bawaan longgar (jawaban B).

### 2.9 Migrasi & bulan lalu

**D-43 · Potret lama & bulan peralihan** — ikut berubah · M · tinggi
- Kini: pesanan lama memegang potret v1 (`commission_rules.py:226`). G21: aturan baru hanya untuk pesanan sesudah rilis.
  Backfill saat menyala memakai aturan hari ini (`bootstrap.py:1184-1194`).
- Dampak: revenue bulan peralihan bercampur, berisi bayar pesanan v1 dan pesanan baru.
- Ubah: mesin bercabang per versi potret; lapisan bulanan mulai bulan X untuk seluruh revenue (usul, Q-15).
- Uji: `banding_mesin_komisi.py` identik untuk PT tanpa aturan baru; bulan final tetap. Data nyata = STOP & ASK.

### 2.10 Konsumen lain

**D-45 · Gate & skrip** — cukup diverifikasi · S · rendah
- `scripts/audit_sales_roles_ux.py`, `scripts/komisi/banding_mesin_komisi.py`, INV-KM-1…3 (`incentive_facts.py:687-707`). Daftar
  tutup bulan hanya punya butir gaji (`backend/services/closing_checklist.py:309-323`): tambah butir "komisi bulan dibekukan".

**D-46 · Seed, data acuan, pelatihan, AI, notifikasi** — sebagian ikut berubah · S · rendah
- Tarif seed 2.500 (`bootstrap.py:1358-1374`) diganti contoh 150/600 + pita. Data acuan mengisi tim lewat skrip
  (`uat24_f0_data.py:50-51`): tambah SO co-sales. Pelatihan belum punya materi co-sales (materi komisi:
  `docs/pelatihan/2026-11-18_keuangan/src/skenario/K09.json`). Tanya KN (jalur E) bisa berbeda dari komisi. Notifikasi
  komisi tidak ada; override hanya memberi tahu tim (`so_override_service.py:473-481`).

**D-47 · Strategi arsip `achievement_tiered`** — cukup diverifikasi · S · rendah
- Membaca KPI pemilik pelanggan (`sales_force_service.py:315-343`). Dihapus, atau dikunci bersama aturan baru.


## 3. (a) Tabel ringkas

| Butir | Fitur | Status | Ukuran |
|---|---|---|---|
| D-01 | Tim sales & split di checkout/pelanggan | ikut berubah | M |
| D-02 | Komisi per satuan × split; tarif toko per anggota | cukup diverifikasi (+kecil) | S |
| D-03 | Omzet bulanan & tambahan untuk SO bersama | ikut berubah | M |
| D-04 | Insentif revenue & penalti untuk SO bersama | ikut berubah | M |
| D-05 | Satu atribusi (mesin, KPI, peringkat, Capaian, ekspor) | ikut berubah | L |
| D-06 | Pindah sales pelanggan | cukup diverifikasi | S |
| D-07 | Ubah tim SO yang ada | ikut berubah (bila disetujui) | M |
| D-08 | Sales keluar / nonaktif | ikut berubah | M |
| D-09 | Walk-in, tanpa sales, house account | ikut berubah | M |
| D-10 | Amandemen qty / tambah baris | ikut berubah | M |
| D-11 | Amandemen harga → nota | ikut berubah | M |
| D-12 | Kirim sebagian | cukup diverifikasi | S |
| D-13 | Tutup sisa | ikut berubah | M |
| D-14 | Pembatalan | ikut berubah | M |
| D-15 | Retur & nota kredit retur | ikut berubah | L |
| D-16 | Retur tukar | ikut berubah | M |
| D-17 | Pesanan khusus OD | cukup diverifikasi | S |
| D-18 | Sample | cukup diverifikasi | S |
| D-19 | POS/showroom | ikut berubah (dengan D-09) | S |
| D-20 | Antar-PT / stok PT lain | cukup diverifikasi | S |
| D-21 | Basis selisih jual−beli, sebelum PPN | ikut berubah | M |
| D-22 | Sumber harga beli | ikut berubah | M |
| D-23 | Harga khusus / aturan asal harga | cukup diverifikasi | S |
| D-24 | Diskon, batas margin, pembulatan | ikut berubah | S |
| D-25 | Kelompok woven/knitting/printing | ikut berubah | S |
| D-26 | Jenis uang "dibayar" | ikut berubah | M |
| D-27 | Bulan pembayaran | cukup diverifikasi | S |
| D-28 | DP, titipan, pembalik, lintas-PT | cukup diverifikasi | S |
| D-30 | Pembekuan bulan | ikut berubah | L |
| D-31 | Akrual & penerima komisi (H1/H2) | ikut berubah | M |
| D-32 | Slip, jurnal, mode insentif | ikut berubah | M |
| D-33 | Koreksi, saldo potongan, penalti | ikut berubah | M |
| D-34 | Per sales per PT | cukup diverifikasi | S |
| D-35 | Rincian faktor KA-10 | ikut berubah | M |
| D-36 | API komisi, HP, beranda | ikut berubah | M |
| D-37 | Papan peringkat | ikut berubah | S |
| D-38 | Capaian, Lembar, ekspor | cukup diverifikasi | S |
| D-39 | Izin visibilitas nominal | ikut berubah | S |
| D-40 | Nilai bertanggal (kunci + tarif toko berversi) | ikut berubah | L |
| D-41 | Jenis sales dalam/luar | ikut berubah (sebagian) | S |
| D-42 | Persetujuan tarif toko | cukup diverifikasi | S |
| D-43 | Potret lama & bulan peralihan | ikut berubah | M |
| D-45 | Gate, skrip, daftar tutup bulan | cukup diverifikasi | S |
| D-46 | Seed, data acuan, pelatihan, AI, notifikasi | ikut berubah (sebagian) | S |
| D-47 | Strategi arsip | cukup diverifikasi | S |
| — | Dokumen antar-PT, konsinyasi (tidak ada di kode), notifikasi gudang · (D-29/D-44 tidak dipakai: tercakup D-14/D-28, D-30/D-43) | tidak terdampak | — |

## 4. (b) Keputusan pemilik yang dibutuhkan

**Co-sales**
- **Q-01 Porsi untuk jenjang.** Omzet dan revenue pesanan bersama dihitung **per porsi split** (usul), **penuh** untuk
  tiap anggota, atau **hanya PIC**?
- **Q-02 Penalti & insentif co-sales.** Per orang atas porsinya (usul)? Co-sales minor yang di bawah 300 jt karena porsi
  kecil ikut hangus, atau perlu ambang minimal porsi atau pembebas?
- **Q-03 Tarif toko pada SO bersama.** Co-sales memakai tarif khusus PIC, tarifnya sendiri, atau tarif normal?
- **Q-04 Siapa boleh menambah co-sales dan mengubah split.** Lewat izin baru? Bolehkah diubah sesudah pesanan dibuat, dan
  sampai kapan?

**Atribusi**
- **Q-05 Pindah sales & sales keluar.** Pesanan lama tetap milik sales lama, termasuk bayar sesudah pindah (usul: ya)?
  Komisi atas bayar sesudah sales keluar: hangus, diberikan ke penerus, atau dilunasi di slip akhir?
- **Q-06 Pesanan tanpa sales / house account.** Tidak berkomisi dan tidak masuk omzet siapa pun (usul)?
- **Q-07 Walk-in showroom.** Komisi untuk sales pembuat, kasir, atau tidak ada?

**Siklus**
- **Q-08 Batal, retur, retur tukar, tutup sisa sesudah dibayar.** Komisi per satuan dipotong di bulan peristiwa lewat saldo potongan (usul)? Omzet
  bulan asal tidak dibuka lagi (usul)? Pesanan pengganti retur tukar tidak berkomisi (usul)?
- **Q-09 Amandemen.** "Nilai SO saat dibuat" = nilai awal (usul) atau nilai sesudah amandemen?

**Dasar**
- **Q-10 Dasar komisi per satuan.** Yard/kg dari **SO bulan itu** (contoh G11: 100.000 yd × 150), atau yard/kg **terbayar** (mesin sekarang)? Bila
  SO-bulan: kapan dibayar bila SO belum lunas atau batal? Bayar bertanggal bulan final masuk bulan berjalan (usul)?
- **Q-11 Penalti & saldo koreksi.** Saat bulan hangus, apakah saldo potongan BTP-5 bulan itu tetap dibawa?
- **Q-12 Uang "dibayar klien".** Hanya kas, titipan yang dipakai, dan titipan bank (usul)? Nota kredit, hapus sisa, saldo
  kredit retur, dan kasus tidak dihitung?
- **Q-13 Kelompok omzet.** Woven/knitting menurut kategori atau satuan dasar? Printing masuk mana?
- **Q-14 Sample berbayar & pesanan khusus.** Masuk komisi dan omzet?
- **Q-15 Bulan peralihan.** Lapisan bulanan mulai bulan X untuk seluruh revenue bulan itu, termasuk bayar pesanan lama
  (usul)?

## 5. (c) Usulan pembagian paket dan urutan

Fitur "ikut berubah" dikerjakan dalam paket yang sama (`DAFTAR_PERTANYAAN_TERBUKA.md:119-126`), jadi tiap paket utuh sendiri.

0. **Jawab keputusan** Q-01, Q-04, Q-05, Q-08, Q-10, dan Q-12 sebelum kode. Q-10 menentukan bentuk mesin.
1. **KB-0 · Fondasi sumber kebenaran** (M–L), tanpa aturan baru; mengubah angka hari ini → banding mesin + STOP & ASK:
   D-26 jenis uang · D-27 tanggal · D-05 satu atribusi (mesin, KPI, peringkat) · D-09/D-19 walk-in · D-15/D-16 retur
   tanpa komisi ganda · D-01 izin dan validasi tim · D-31 satu penentu penerima komisi, galat tidak ditelan.
2. **KB-1 · Jenjang selisih & harga beli** (M): D-21, D-22, D-23, D-24, D-25, D-10 (potret baris amandemen), D-02,
   D-35 (baris jenjang tanpa harga beli), D-40 (pita bertanggal). Setara P1 di `03_komisi_final.md` §6.
3. **KB-2 · Lapisan bulanan + co-sales + beku** (L): D-03, D-04, D-30, D-33, D-34 · D-32, D-36, D-37, D-38 ·
   D-13/D-14 (omzet beku) · D-40 (ambang bertanggal), D-43, D-45 (butir tutup bulan).
4. **KB-3 · Tarif per toko bertanggal (+sales)** (L): D-40 (tarif berversi), D-02 (tarif per anggota), D-42, D-11.
   Setara P2 di `03_komisi_final.md`.
5. **KB-4 · Atribusi lanjutan** (M): D-07, D-08, D-06 (uji), D-17, D-18, D-20.
6. **KB-5 · Visibilitas & penyelesaian** (S–M): D-39 (bila rancangannya ada), D-41, D-46, D-47.

Uji hemat (`AGENTS.md`): uji terarah per butir, suite penuh sekali di pohon akhir, `banding_mesin_komisi.py` sekali per
paket di data acuan, gate sekali per gelombang. Tinjauan akhir tiap paket memeriksa tabel §3, bukan hanya diff.
