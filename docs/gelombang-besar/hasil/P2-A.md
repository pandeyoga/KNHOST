# P2-A — Retur beli dan uang pemasok

Status: selesai dengan catatan, menunggu ulasan. Cabang `kerja/P2-A`; menutup temuan R3b butir 1, 4, 5, 6, 10, 11, 13.

## Yang berubah untuk pengguna
- **Potongan kontrabon (1).** Retur yang terjadi sebelum barangnya ditagih tidak lagi ditawarkan sebagai potongan, dan ditolak dengan sebabnya:
  jumlahnya sudah dikurangkan dari yang ditagih pemasok. Dulu terpotong dua kali. Retur tanpa PO mengurangi hutang ke pemasok.
- **Roll ditahan sejak retur lewat pemasok disetujui (4, 5).** Roll yang sama tidak bisa diretur lagi, dipesan, diputus QC, atau dibuang; pesannya
  menyebut nomor roll dan dokumen pemakainya. Satu roll tidak bisa ditahan → returnya tidak jadi disetujui dan roll lainnya bebas lagi.
  "Barang kembali" hanya memindahkan roll yang dipegang retur itu; yang tidak dipindahkan disebut di catatannya.
- Pesanan yang terdampak kini disebut saat menyetujui. Pemilih roll menyebut roll yang sudah ada di retur lain.
- **Tolak retur (6)** dan **pemasok menerima sebagian (10)** selesai utuh walau server mati di tengah. Rekening yang salah tidak lagi mengubah isi retur.
- **Batal retur dari tolak QC (11).** Rollnya kembali ke karantina dan tugas QC-nya muncul lagi di antrean; putusan tolak yang lama tetap tercatat.
- **Retur lewat pemasok tanpa memilih roll (13)** ditolak bila barangnya ber-roll. Retur langsung per jumlah tetap boleh.

## Keputusan (bawaan, bisa diubah pemilik)
- Retur lewat pemasok yang disetujui dan belum dikirim bisa dibatalkan (tombol "Batalkan retur" yang sudah ada), supaya roll yang ditahan punya jalan
  keluar. Belum ada nota debit atau jurnal, jadi yang berubah hanya rollnya.
- Retur lama yang sudah disetujui: rollnya ditahan saat dikirim. Bila sudah dipakai dokumen lain, kirimnya ditolak dan returnya bisa dibatalkan.
- Kontrabon lama yang terlanjur memotong retur seperti butir 1 hanya dilaporkan pemeriksa data (INV-CB-04), tidak dibetulkan otomatis.
- Roll yang sudah dijanjikan ke pesanan tetap boleh diretur karena cacat; pesanannya diberi tahu.

## Satu pintu
`services/retur_beli_roll.py` memegang dan melepas roll. Penolakannya di `roll_state.transition`, jadi pintu lain tidak bisa memindahkannya.
Aksi berkunci baru: `purchase_return_approve_rma`, `purchase_return_cancel_rma`, `purchase_return_reject`; ketiganya diteruskan `niat.py`.

## Uji
- 41 uji unit baru lulus (35 merah di kode sebelum masing-masing perbaikan), 3 uji layar, dan 7 berkas uji tetangga ditambah 5 berkas uji layar lulus.
- MongoDB asli, server mati lalu menyala lagi, paling banyak 6 titik per aksi: 5 aksi P2-A dan 14 aksi retur beli lama, semua utuh; tolak
  retur dari QC di semua 13 titiknya. Dua orang, 6 kali per pasangan: 5 aksi P2-A, dua retur atas satu roll, setujui lawan pesanan, kirim lawan batal.
- Skrip R3b `e1`, `e2`, `e3`, `e4`, `e4b`, `e5`, `e7`, `e7b`, `e8b`, `e12`, `e17`, `e22` dijalankan ulang: semua temuannya tertutup. `e2` dan `e5`
  berhenti di tengah karena langkah salahnya kini ditolak; paruh kedua `e2` (roll dipesan sebagian) karena itu tidak jalan.
- Uji lama disesuaikan karena aturannya berubah: `test_GB_G7-T2_retur_beli` (retur lewat pemasok memilih roll) dan `test_GB_G5-B_pintu` (janji
  pesanan pindah saat disetujui, bukan saat dikirim).
- **Belum diuji:** suite penuh, `gate.sh`, klik di peramban dan HP, nasib QC retur jual atas roll yang dipegang (pemeriksaannya sama dengan
  dua pintu yang diuji). Merah sejak pohon dasar: `verify_ui_standard` (110, bukan berkas unit ini).

## Ditampung
- Dari membaca kode, belum dicoba: roll yang dipegang retur masih bisa dipotong contohnya; jumlahnya lalu kurang saat diterima pemasok.
- Retur jual tetap tertaut ke retur belinya sesudah retur beli itu ditolak atau dibatalkan (perilaku lama).
- Kontrabon draf lama yang terlanjur memotong retur seperti butir 1 tidak dicegat saat dibayar.
- **Integrator:** `services/retur_beli_roll.py` di peta kode; aturan "dipegang retur ke pemasok" di INV-ROLL-02.
