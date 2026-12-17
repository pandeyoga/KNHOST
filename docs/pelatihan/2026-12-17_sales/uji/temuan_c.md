# Temuan agen C — uji jalan S3 (harga khusus) & S6 (menagih)

Lingkungan: build produksi `main` db0c7fd7 di http://localhost:3000, API :8001, data acuan demo + toko latihan
`Latihan C · …` (PT Sukacita). Uji 17 Des 2026. Kode aplikasi tidak diubah; temuan hanya dicatat.

| # | Tingkat | Ringkas |
|---|---|---|
| C-1 | **Sedang–tinggi** (cakupan data) | Sales melihat kwitansi (Riwayat Pembayaran AR) toko milik sales lain |
| C-2 | Sedang (teks menyesatkan) | Sesudah "Lanjut harga normal", entri harga khusus berlencana "DIBATALKAN — BARIS DIHAPUS" padahal baris tidak dihapus |
| C-3 | Rendah (tata letak) | Pemberitahuan SO + harga khusus terpotong di bilah atas (tidak membungkus) |
| C-4 | Rendah (format angka) | Persen memakai titik desimal ("-7.5%", "0.7%") di samping format Indonesia ("0,7 %") |
| C-5 | Rendah (bahasa) | Hasil "Tandai sudah diingatkan" tampil mentah "Reminded" di kartu toko › Tindak Lanjut |
| C-6 | Info | Janji bayar tidak terlihat di daftar Penagihan; hanya di kartu toko |
| C-7 | Info | Tahap SO beda: harga khusus disetujui → "Disetujui"; lanjut harga normal → "Dipesan · Siap disahkan" |
| C-8 | Info (data demo) | Komisi berjalan Rp 0: tarif komisi artikel HANAMI 12986 belum diisi |
| C-9 | Info (riset) | Koreksi riset: status SO saat menunggu harga khusus = `reserved` + sub-status, bukan `waiting_approval` |

---

## C-1 · Sales melihat kwitansi toko milik sales lain (cakupan "milik sendiri" bocor)
- **Langkah:** login `sales@` (Ayu Marketing, peran sales, cakupan data milik sendiri) → Keuangan › Piutang › Penagihan &
  Penerimaan → kartu **Riwayat Pembayaran (AR)** di bawah daftar tagih.
- **Terlihat:** kwitansi `KSC/AR-00001…00003` untuk **Latihan B · Toko Kain Cahaya** — toko ini dipegang `sales2@`
  (Bima Saputra, `user_5e7875845f32`), pesanannya `KSC/SO-00002/00003/00012` juga milik Bima (`sales_team` hanya Bima).
- **API:** `GET /api/ar-receipts?limit=50` dengan token `sales@` (X-Entity-Id `ent_ksc`) mengembalikan 4 kwitansi, 3 di
  antaranya toko `sales2@`. Router `backend/routers/ar_receipts.py` (GET `/ar-receipts`) hanya memakai
  `resolve_list_scope("ar_receipts", …)` (lingkup PT), tanpa saringan pemilik seperti daftar tagih/pesanan.
- **Harapan wajar:** Sales bercakupan "milik sendiri" hanya melihat kwitansi toko/pesanannya sendiri (sama dengan daftar
  Penagihan yang hanya memuat SO-nya). Nama toko, nominal, rekening, dan nomor referensi transfer toko sales lain terbuka.
- **Bukti:** `uji/hasil/S6/01-sales-daftar-tagih.png` (bagian bawah: baris Latihan B · Toko Kain Cahaya).

## C-2 · Lencana "DIBATALKAN — BARIS DIHAPUS" sesudah Sales memilih "Lanjut harga normal"
- **Langkah:** Manajer menolak harga khusus SO `KSC/SO-00020` → Sales klik **[Lanjut harga normal (Rp 20.000)]**.
- **Terlihat:** pesan hijau benar ("Lanjut dengan harga normal — pesanan lanjut …"), tetapi entri Persetujuan Harga Khusus
  berubah lencana **"DIBATALKAN — BARIS DIHAPUS"**. Barisnya **tidak** dihapus — barang tetap di pesanan dengan harga normal
  (keterangan kecil di bawahnya: "Sales lanjut dengan harga normal · Ayu Marketing").
- **Sebab (kode):** `frontend/src/features/orders/SoApprovalsPanel.jsx` `STATUS_META.cancelled` berlabel tetap
  "Dibatalkan — baris dihapus" (dibuat untuk kasus baris produk dihapus), sedangkan jalur lanjut-harga-normal juga
  menyimpan entri berstatus `cancelled`.
- **Akibat di kelas:** Sales/toko bisa mengira barangnya hilang dari pesanan. Usul: label sesuai `cancel_reason`
  (mis. "Ditutup — lanjut harga normal").
- **Bukti:** `uji/hasil/S3/07-sales-lanjut-harga-normal.png`.

## C-3 · Pemberitahuan pembuatan SO dengan harga khusus terpotong di bilah atas
- **Langkah:** Checkout dengan harga khusus → [Buat Sales Order].
- **Terlihat:** teks "KSC/SO-00019 dibuat (Dipesan · Menunggu approval harga khusus) · PPN 110.066. Grand total Rp 1.110.666
  (harga normal) — harga khusus diminta untuk pesanan ini; belum masuk gudang sampai Manajer memutuskan." satu baris tanpa
  bungkus di bilah atas (lebar 1366 px): ujung kalimat (bagian terpenting: "belum masuk gudang sampai Manajer memutuskan")
  dan tombol **Tutup** terdorong ke luar layar. Isinya meluap mendatar: pada jalan pertama skrip, menggulir teks itu ke
  tampilan menggeser seluruh halaman ke kanan (menu samping hilang dari layar).
- **Bukti:** `uji/hasil/S3/02-sales-so-dibuat-menunggu-harga.png` (bandingkan pemberitahuan pendek di `uji/hasil/S5/01-…`
  yang masih muat bersama tombol Tutup).

## C-4 · Format persen campur titik & koma
- "Minta harga khusus untuk pesanan ini": **"-7.5% dari harga normal"** (`S3/01`); jendela keputusan Manajer: **"(-7.5%)"**
  (`S3/04`); Beranda Sales kartu "Capaian Target Penagihan" **"0.7%"** dan "2.2% dari target" sementara kartu "Capaian &
  Insentif Saya" di layar yang sama **"0,7 %"** (`S6/07`). Harapan: format Indonesia (koma desimal) seragam.

## C-5 · "Reminded" mentah di kartu toko › Tindak Lanjut
- Catatan yang lahir dari ikon **Tandai sudah diingatkan** (outcome `reminded`) tampil berlencana **"Reminded"** (bahasa
  Inggris). `frontend/src/features/crm/crmUtils.jsx` `OutcomePill` tidak punya pemetaan `reminded` (yang lain: Lunas,
  Dijanjikan, Dihubungi, Tak Respon, Eskalasi). Bukti: `uji/hasil/S6/06-sales-janji-ditepati.png`.

## C-6 · Janji bayar tidak terlihat di daftar Penagihan (info)
- Sesudah janji dicatat, baris di Penagihan & Penerimaan tidak berubah (hanya "· diingatkan"); tanggal/nominal/status janji
  hanya terlihat di kartu toko › Tindak Lanjut. Riset (`S6-L3`) mengira ada lencana "Janji Rp … · tgl" di baris daftar.
  Sales yang memegang banyak toko perlu membuka kartu satu per satu untuk tahu janji mana jatuh hari ini.

## C-7 · Tahap SO berbeda untuk keadaan yang sama (info)
- SO harga khusus **disetujui** (`KSC/SO-00019`) → status `approved` ("Disetujui"), masih "Menunggu diperiksa Admin Sales".
- SO harga khusus **ditolak lalu lanjut harga normal** (`KSC/SO-00020`) → status `reserved`, sub-status `siap_disahkan`
  ("Dipesan · Siap disahkan"), juga "Menunggu diperiksa Admin Sales". Dua label tahap untuk posisi yang sama (menunggu
  Admin Sales) bisa membingungkan peserta saat membaca daftar Pesanan.

## C-8 · Komisi berjalan Rp 0 (data demo)
- Kartu "Capaian & Insentif Saya" menampilkan Omzet dan Uang masuk, tetapi "Komisi berjalan (hitungan otomatis) Rp 0".
  `sales_orders.items[0].commission_rule.tarif = null` untuk artikel HANAMI 12986 (strategi komisi per artikel) — tarif belum
  diisi di data acuan, bukan cacat kode. Untuk peragaan komisi pilih artikel bertarif atau isi tarif di Skema & Tarif Komisi.

## C-9 · Koreksi bahan riset (bukan cacat aplikasi)
- Saat menunggu harga khusus SO berstatus `reserved` dengan `sub_status: ["menunggu_approval_harga"]` (layar: "Dipesan ·
  Menunggu approval harga khusus"), bukan `waiting_approval` seperti tertulis di riset §S3.4 langkah 4.
- Pemutusan di Pusat Persetujuan terjadi di jendela "Tinjau & Putuskan" (keputusan di tempat), bukan tautan ke detail SO;
  tombol [Tolak] mati sampai *Catatan keputusan* diisi.
- Kartu toko dibuka dari Penjualan › Pelanggan; bagian janji = chip **Tindak Lanjut** (`customer-360-tab-tindak_lanjut`).
