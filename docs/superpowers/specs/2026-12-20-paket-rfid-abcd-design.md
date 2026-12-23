# Paket RFID A–D: cetak cepat & dari dokumen, perangkat C5, pengaturan U300 (rancangan, disetujui pemilik 20 Des 2026)

Pemilik memilih keempat paket ("A. Cetak cepat + konfirmasi", "B. Cetak RFID dari dokumen", "C. Layar Perangkat
handheld C5", "D. Form Pengaturan reader U300") dan aturan radio U300 "Bebas sampai 30 dBm dengan peringatan".
Dasar temuan & usulan rinci: `.superpowers/sdd/2026-12-18-kesiapan-printer-reader/audit-ux-cetak.md` (§3 alur ideal,
set perubahan minimal) dan `audit-ux-reader.md` (§3 form U300 & layar handheld), ringkasan
`TEMUAN_TERBUKA_RFID_2026-12-20.md`.

## Maksud
Petugas gudang mencetak label RFID langsung dari dokumen kerjanya, tahu apa yang akan terjadi sebelum mencetak, melihat
progres sampai selesai, dan 48 label selesai ±3 menit (bukan ±8). Admin mengatur C5 dan U300 dari layar ERP, bukan
skrip/JSON/kabel.

## Paket A — cetak cepat + konfirmasi
- Job menyimpan URUTAN roll sesuai permintaan (urutan dokumen/pilihan), bukan id roll; satu permintaan = satu job N label.
- Connector: bila langkah barusan mencetak/menyelesaikan job, klaim job berikutnya SEGERA (tanpa jeda poll); jeda poll
  hanya saat antrean kosong. Tidak mengubah pengaman (start barrier, ledger, ^HV).
- Dialog konfirmasi sebelum job dibuat: jumlah label, gudang & printer tujuan + statusnya (siap / offline / tidak ada
  printer RFID), pratinjau label pertama (v3), catatan "EPC baru dibuat & ditulis ke chip".
- Peringatan bila tidak ada printer RFID / connector offline / printer jeda/kertas habis (dialog & rincian job), posisi
  antrean.
- Panel progres job (tercetak x/N, gagal, perlu tindak lanjut) yang bisa dibuka dari mana pun job dibuat; asal dokumen
  disimpan di job dan tampil di Antrean Printer & C5.
- "Tandai Tercetak": konfirmasi + izin approve, tidak untuk job RFID ber-printer.

## Paket B — cetak RFID dari dokumen
- Tombol "Cetak label RFID" di PO / penerimaan (GRN) / lot / sesi pendaftaran awal / roll potong: roll yang butuh label
  = belum bertag ATAU bertag tetapi chip belum pernah tertulis terkonfirmasi; roll yang chip-nya sudah terkonfirmasi
  disaring (cegah EPC ganda) dengan alasan tampil.
- Daftar cetak di Tag RFID ikut memuat "tag belum dicetak".
- Job Label QR: peringatan bila gudang tanpa printer berkemampuan QR (tidak menunggu diam).
- TIDAK mengubah tag otomatis saat penerimaan (menyentuh logika gerbang → keputusan pemilik terpisah).

## Paket C — layar Perangkat handheld C5
- Daftar C5: kode, gudang/situs, status terakhir terlihat (bukan "menyala" statis), operator login, versi aplikasi, batch
  terakhir, versi profil radio yang dipakai alat (bila dilaporkan).
- Daftarkan C5 baru → QR pemasangan TAMPIL SEKALI di layar (dipindai C5), putar kunci (QR baru), cabut (unit hilang),
  aktifkan kembali. Profil radio per mode tetap di tombol "Radio" yang sudah ada.
- Endpoint backend sudah ada (`/api/handheld/devices`, rotate-key, revoke, …); tambah yang kurang saja.

## Paket D — form Pengaturan reader U300
- Form per perangkat gate: tiap antena (port 1–4) aktif + dBm; region dari daftar kode bernama (63 = terbukti
  920–923 MHz, lainnya berlabel & diperingatkan); cek antena / layanan bawaan / Gen2 / sensor / indikator tanpa JSON.
- Aturan radio pemilik: dBm 0–30 diizinkan; di atas batas aman bawaan (16 dBm untuk antena 12 dBi) tampil PERINGATAN
  dengan perkiraan EIRP (dBm + gain antena − rugi kabel), wajib alasan, dan tercatat di audit.
- Alur: ubah → pratinjau perbedaan → terapkan (terbit versi baru) → tampil nilai aktual dari baca-balik agent
  (diminta / terpasang / ok) berdampingan + tanda bila beda.
- Riwayat versi profil + pulihkan versi sebelumnya. Unggah JSON tetap ada untuk teknisi (dengan pratinjau).

## Bukan tujuan
Mengubah logika keputusan gerbang; tag otomatis penerimaan; APK U300 (agent tidak berubah di tahap ini).

## Diserahkan ke pembangun
Tata letak (gaya layar RFID yang ada), nama endpoint baru, struktur data riwayat; uji tests_mem/HTTP/jest/connector;
gate --quick tanpa pelanggaran baru.
