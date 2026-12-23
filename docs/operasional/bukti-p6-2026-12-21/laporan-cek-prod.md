# Laporan pembersihan stok latihan (mode cek)

Dibuat 2026-12-21T02:50:59.614288+00:00 · database `kainnusantara` · cek (hanya baca)

## Ringkasan

- Roll total: 46634 · `initial`: 46549
- Layak dihapus: **46502** (mutasi `initial_stock` ikut: 46488, tag ikut: 0, lot menjadi kosong: 359)
- Dirujuk dokumen / tidak bersih (tidak dihapus): **47** — per alasan: {'status': 38, 'reserved_ref': 6, 'mutasi_lain': 43, 'dokumen': 15, 'panjang_berubah': 11}
- Dijaga (bukan `initial`): **85** — per asal: {'transfer': 2, 'inbound': 25, 'subcon_receipt': 10, 'initial_registration': 48}

## Per gudang

| Gudang | Layak hapus | Dirujuk | Dijaga |
|---|---:|---:|---:|
| Gudang Utama Sukacita | 22908 | 14 | 3 |
| Rancamalang · Gudang Retur (grade B/BS/C) | 70 | 0 | 0 |
| Rancamalang · Gudang Knitting | 10338 | 19 | 12 |
| Rancamalang · Gudang Woven | 10002 | 13 | 49 |
| Rancamalang · Gudang Printing | 54 | 0 | 0 |
| Soreang · Gudang Kanda | 2902 | 0 | 6 |
| Jakarta · Gudang Sukacita | 228 | 1 | 15 |

## Per gudang dan PT (yang akan dihapus; saldo = hanya segmen berkandidat)

| Gudang | PT | Roll | Qty | Mutasi | Tag | Lot kosong | Saldo tersedia sekarang → sesudah (perkiraan) | Saldo fisik sekarang → sesudah |
|---|---|---:|---|---:|---:|---:|---|---|
| Gudang Utama Sukacita | Sukacita | 22908 | {'kg': 56968.45, 'yard': 1311541.38} | 22908 | 0 | 94 | 1368913.96 → 404.13 | 1369016.88 → 507.05 |
| Rancamalang · Gudang Retur (grade B/BS/C) | Cipta Sandang | 23 | {'kg': 407.8} | 23 | 0 | 4 | 407.8 → 0.0 | 407.8 → 0.0 |
| Rancamalang · Gudang Retur (grade B/BS/C) | Kanda Fabric | 20 | {'kg': 327.73} | 20 | 0 | 4 | 327.73 → 0.0 | 327.73 → 0.0 |
| Rancamalang · Gudang Retur (grade B/BS/C) | Sukacita | 27 | {'kg': 454.73} | 27 | 0 | 4 | 454.73 → 0.0 | 454.73 → 0.0 |
| Rancamalang · Gudang Knitting | Cipta Sandang | 10338 | {'kg': 249436.98} | 10338 | 0 | 90 | 249681.98 → 245.0 | 249681.98 → 245.0 |
| Rancamalang · Gudang Woven | Cipta Sandang | 10002 | {'yard': 1143970.4, 'kg': 3478.72} | 10002 | 0 | 103 | 1147949.12 → 500.0 | 1147949.12 → 500.0 |
| Rancamalang · Gudang Printing | Cipta Sandang | 54 | {'yard': 2719.09} | 54 | 0 | 1 | 2719.09 → 0.0 | 2719.09 → 0.0 |
| Soreang · Gudang Kanda | Kanda Fabric | 2902 | {'kg': 70727.75, 'yard': 3537.54} | 2902 | 0 | 44 | 74985.29 → 720.0 | 74985.29 → 720.0 |
| Jakarta · Gudang Sukacita | Sukacita | 228 | {'yard': 4787.74, 'kg': 3747.91} | 214 | 0 | 15 | 9035.65 → 500.0 | 9235.65 → 700.0 |

## Per produk (25 terbanyak dari 369 segmen produk; lengkap di laporan.json)

| Produk | Gudang | PT | Roll | Qty | Saldo tersedia sekarang → sesudah |
|---|---|---|---:|---|---|
| DENIM TENCEL TAUPE A | wh_013e46c612c4 | ent_ksc | 667 | {'yard': 79938.96} | 79938.96 → 0.0 |
| RAYON MILANO 3876 CAPPUCCINO A | wh_013e46c612c4 | ent_ksc | 627 | {'yard': 31332.25} | 31332.25 → 0.0 |
| DOBBY 630561 DARK PEACH A | wh_013e46c612c4 | ent_ksc | 577 | {'yard': 28761.04} | 28812.51 → 51.47 |
| HANAMI 12986 COKSU A | wh_013e46c612c4 | ent_ksc | 575 | {'yard': 28717.76} | 28818.31 → 100.55 |
| MAXMARA 19853 / RDZ 085 DUSTY PINK A | wh_013e46c612c4 | ent_ksc | 567 | {'yard': 28355.23} | 28355.23 → 0.0 |
| LINEN STRIPE DENIM PREMIUM 6036 NAVY A | wh_013e46c612c4 | ent_ksc | 564 | {'yard': 28289.41} | 28289.41 → 0.0 |
| DENIM TENCEL HITAM A | wh_013e46c612c4 | ent_ksc | 544 | {'yard': 65209.46} | 65334.7 → 125.24 |
| MAXMARA 19853 / RDZ 085 ABU A | wh_013e46c612c4 | ent_ksc | 537 | {'yard': 26897.01} | 26897.01 → 0.0 |
| RAYON MILANO 3876 DUSTY PINK A | wh_013e46c612c4 | ent_ksc | 527 | {'yard': 26342.67} | 26342.67 → 0.0 |
| LABUBU 1825 / EPN 1871 BGA PINK A | wh_013e46c612c4 | ent_ksc | 510 | {'yard': 25549.03} | 25549.03 → 0.0 |
| HANAMI 12986 HIJAU A | wh_013e46c612c4 | ent_ksc | 493 | {'yard': 24639.72} | 24639.72 → 0.0 |
| MAXMARA 19853 / RDZ 085 KHAKI A | wh_013e46c612c4 | ent_ksc | 474 | {'yard': 23704.98} | 23704.98 → 0.0 |
| ALICE KNIT (94139 - 45) 14 A | wh_7ce6bafdb319 | ent_6ebaa8f9768c | 467 | {'kg': 9339.17} | 9339.17 → 0.0 |
| ALICE KNIT (94139 - 45) 8 A | wh_7ce6bafdb319 | ent_6ebaa8f9768c | 464 | {'kg': 9261.63} | 9261.63 → 0.0 |
| DOBBY 630561 OLIVE A | wh_013e46c612c4 | ent_ksc | 460 | {'yard': 23001.49} | 23001.49 → 0.0 |
| ALICE KNIT (94139 - 45) 10 A | wh_7ce6bafdb319 | ent_6ebaa8f9768c | 448 | {'kg': 8961.74} | 8961.74 → 0.0 |
| CHARITY EMBRO PRINT 18398 / ST 04 CREAM A | wh_013e46c612c4 | ent_ksc | 433 | {'yard': 21671.75} | 21671.75 → 0.0 |
| BABY CRUSH 1922 HIJAU A | wh_013e46c612c4 | ent_ksc | 429 | {'yard': 21453.56} | 21453.56 → 0.0 |
| ALICE KNIT (94139 - 45) 13 A | wh_7ce6bafdb319 | ent_6ebaa8f9768c | 429 | {'kg': 8596.37} | 8596.37 → 0.0 |
| RAYON MILANO 3876 HITAM A | wh_013e46c612c4 | ent_ksc | 416 | {'yard': 20810.81} | 20810.81 → 0.0 |
| DOBBY 630561 BLUE A | wh_013e46c612c4 | ent_ksc | 407 | {'yard': 20349.42} | 20349.42 → 0.0 |
| HANAMI 12986 BIRU A | wh_013e46c612c4 | ent_ksc | 400 | {'yard': 20064.47} | 20064.47 → 0.0 |
| DENIM TENCEL BLUE BLACK GARMENT A | wh_013e46c612c4 | ent_ksc | 395 | {'yard': 47486.31} | 47486.31 → 0.0 |
| CHARITY EMBRO PRINT 18398 / ST 04 BIRU A | wh_013e46c612c4 | ent_ksc | 391 | {'yard': 19561.26} | 19561.26 → 0.0 |
| CHARITY EMBRO PRINT 18398 / ST 04 PINK A | wh_013e46c612c4 | ent_ksc | 385 | {'yard': 19248.42} | 19248.42 → 0.0 |

## Dirujuk dokumen / tidak bersih (47 roll — TIDAK dihapus)

| Roll | Gudang | Status | Alasan | Rujukan |
|---|---|---|---|---|
| RL-00008 | wh_jakarta | delivered | status:delivered, reserved_ref, mutasi_lain:outbound_ship,reservation, dokumen | sales_orders:KSC/SO-00033; sales_returns:SRET-00003; shipments:shp_194d3746fd81; wms_tasks:wms_0eabe5e4d27b |
| RL-04992 | wh_013e46c612c4 | available | mutasi_lain:release_reservation, dokumen | sales_orders:KSC/SO-00034 |
| RL-04993 | wh_013e46c612c4 | available | mutasi_lain:release_reservation, dokumen | sales_orders:KSC/SO-00034 |
| RL-04994 | wh_013e46c612c4 | available | mutasi_lain:release_reservation, dokumen | sales_orders:KSC/SO-00034 |
| RL-04995 | wh_013e46c612c4 | available | mutasi_lain:release_reservation, dokumen | sales_orders:KSC/SO-00034 |
| RL-04996 | wh_013e46c612c4 | available | dokumen | sales_orders:KSC/SOS-00005 |
| RL-21204 | wh_013e46c612c4 | available | mutasi_lain:release_reservation,reservation, dokumen | sales_orders:KSC/SO-00027 |
| RL-22642 | wh_013e46c612c4 | available | mutasi_lain:release_reservation, dokumen | sales_orders:KSC/SO-00028 |
| RL-22643 | wh_013e46c612c4 | available | mutasi_lain:release_reservation, dokumen | sales_orders:KSC/SO-00028 |
| RL-26149 | wh_013e46c612c4 | in_transit_sales | status:in_transit_sales, reserved_ref, mutasi_lain:outbound_ship,reservation, dokumen | sales_orders:KSC/SO-00030; shipments:shp_698c2994a0fd; wms_tasks:wms_f4c74c9f26c7 |
| RL-26714 | wh_013e46c612c4 | delivered | status:delivered, reserved_ref, mutasi_lain:outbound_ship,reservation, dokumen | sales_orders:KSC/SO-00031; shipments:shp_f90f60e0d528; wms_tasks:wms_ced4fe8b3701 |
| RL-27252 | wh_013e46c612c4 | committed | status:committed, reserved_ref, dokumen | sales_orders:KSC/SO-00029; wms_tasks:wms_b9c2237caaf1 |
| RL-27253 | wh_013e46c612c4 | committed | status:committed, reserved_ref, dokumen | sales_orders:KSC/SO-00029; wms_tasks:wms_b9c2237caaf1 |
| RL-29563 | wh_013e46c612c4 | delivered | status:delivered, reserved_ref, mutasi_lain:outbound_ship,reservation, dokumen | sales_orders:KSC/SO-00032; shipments:shp_dbac35b1d83e; wms_tasks:wms_46df6842a7ca |
| RL-35759 | wh_013e46c612c4 | available | dokumen | sales_orders:KSC/SOS-00004; wms_tasks:wms_a506b7dcd716 |
| RL-45451 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45452 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45453 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45454 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45455 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45456 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45457 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45458 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45459 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45460 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45461 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45462 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45582 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45583 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45584 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45585 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45586 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45587 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45588 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45589 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45590 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45591 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45793 | wh_7ce6bafdb319 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45794 | wh_7ce6bafdb319 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45795 | wh_7ce6bafdb319 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45796 | wh_7ce6bafdb319 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45797 | wh_7ce6bafdb319 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45798 | wh_7ce6bafdb319 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45799 | wh_7ce6bafdb319 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45463-1 | wh_84d3c289de81 | subcon | status:subcon, mutasi_lain:subcon_issue | - |
| RL-45592-1 | wh_7ce6bafdb319 | consumed | status:consumed, panjang_berubah, mutasi_lain:subcon_consume,subcon_issue | - |
| RL-45800-1 | wh_7ce6bafdb319 | subcon | status:subcon, mutasi_lain:subcon_issue | - |

## Dijaga — bukan `initial` (85 roll)

| Asal | Jumlah |
|---|---:|
| inbound | 25 |
| initial_registration | 48 |
| subcon_receipt | 10 |
| transfer | 2 |

## Jurnal per PT dan source_type (informasi untuk spec §9; belum ada yang diubah)

| PT | source_type | Jumlah | Total debit | Dibuat oleh |
|---|---|---:|---:|---|
| ent_6ebaa8f9768c | bank_opening_balance | 2 | 775000000.0 | {'system': 2} |
| ent_6ebaa8f9768c | cash_transaction | 4 | 18030000.0 | {'Admin': 3, 'Budi Santoso': 1} |
| ent_6ebaa8f9768c | goods_receipt | 1 | 26000000.0 | {'system': 1} |
| ent_6ebaa8f9768c | interco_transaction | 2 | 2619993.6 | {'Budi Santoso': 2} |
| ent_6ebaa8f9768c | inventory_opening | 2 | 25391099763.04 | {'Demo Lengkap': 1, 'Import Stok Awal': 1} |
| ent_6ebaa8f9768c | subcon_issue | 3 | 34960000.0 | {'system': 3} |
| ent_6ebaa8f9768c | subcon_receipt | 1 | 11600000.0 | {'system': 1} |
| ent_6ebaa8f9768c | vendor_bill | 1 | 28860000.0 | {'system': 1} |
| ent_kanda | bank_opening_balance | 2 | 775000000.0 | {'system': 2} |
| ent_kanda | cash_transaction | 6 | 12812000.0 | {'Budi Santoso': 2, 'Admin': 3, 'seed': 1} |
| ent_kanda | goods_receipt | 5 | 10297000.0 | {'system': 5} |
| ent_kanda | inventory_opening | 2 | 2226190647.04 | {'Demo Lengkap': 1, 'Import Stok Awal': 1} |
| ent_kanda | purchase_return | 2 | 2430000.0 | {'system': 2} |
| ent_kanda | purchase_return_reversal | 1 | 2025000.0 | {'Budi Santoso': 1} |
| ent_kanda | vendor_bill | 5 | 10297000.0 | {'system': 5} |
| ent_ksc | bank_opening_balance | 2 | 775000000.0 | {'system': 2} |
| ent_ksc | cash_transaction | 8 | 131667500.0 | {'Sri Mulyani': 1, 'Admin': 3, 'seed': 4} |
| ent_ksc | goods_receipt | 10 | 75980000.0 | {'system': 10} |
| ent_ksc | interco_transaction | 2 | 2552256.0 | {'Budi Santoso': 2} |
| ent_ksc | inventory_opening | 2 | 22381668633.76 | {'Demo Lengkap': 1, 'Import Stok Awal': 1} |
| ent_ksc | payroll_run | 2 | 101443012.0 | {'Dewi Manager': 2} |
| ent_ksc | purchase_return | 1 | 310800.0 | {'system': 1} |
| ent_ksc | shipment_cogs | 3 | 2080044.0 | {'system': 3} |
| ent_ksc | shipment_revenue | 4 | 19024234.5 | {'system': 4} |
| ent_ksc | vendor_bill | 4 | 8191800.0 | {'system': 4} |
