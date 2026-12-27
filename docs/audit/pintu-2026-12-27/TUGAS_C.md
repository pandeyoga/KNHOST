# Tugas gelombang C (menjalankan lewat tiap pintu)

Gelombang A memetakan pintu dari membaca kode. Tugasmu membuktikan atau membantahnya dengan **menjalankan** pekerjaan yang sama lewat tiap pintu di salinan data
contoh, lalu membandingkan keadaan akhirnya. Anggap temuan gelombang A belum tentu benar.

1. Jalankan berkas lingkungan di perintahmu, baca `$AUDIT/PANDUAN_PEMERIKSA.md` bagian 1 sampai 4, lalu `$AUDIT/hasil/A/<P>.pekerjaan.jsonl`, `<P>.temuan.jsonl`,
   dan `<P>.lintas.jsonl`. Boleh juga membuka hasil gelombang A paket lain yang bersinggungan.
2. Nyalakan jalur ujimu: `$AUDIT/alat/jalur.sh nyala <n>` (server API) atau `… nyala <n> ui` bila butuh layar (Playwright sudah terpasang; layar jadi disajikan di
   port 92n0). Pakai `from jalur import Jalur, banding, ringkas` (dokumentasinya di kepala `$AUDIT/alat/jalur.py`): `pulih()` mengembalikan data ke awal dalam satu
   detik, `jejak()` memberi semua yang berubah, `banding(a, b)` memberi bedanya, `titik(nama)` menyimpan titik awal sendiri. Sesudah `pulih()` masuk ulang
   (`j.masuk(...)`), karena sesi ikut kembali. Pengaturan di-cache beberapa detik oleh server; bila mengubah pengaturan, tunggu atau nyalakan ulang jalurnya.
3. Untuk **setiap pekerjaan yang pintunya ≥2 dan nilainya bukan `wajar`**, jalankan lewat tiap pintu dari titik awal yang sama dengan isi yang setara, memakai akun peran
   yang sebenarnya mengerjakannya (bukan admin, kecuali memang admin). Bandingkan: status, stok per roll, jurnal/piutang/hutang, dokumen turunan, kabar, catatan kejadian,
   dan apakah pintu lain melihat hasilnya. Untuk yang `wajar`, cukup satu uji cepat bahwa hasilnya memang sama (boleh pilih sepertiganya, sebut mana yang dilewati).
4. Untuk **setiap temuan berat** dan sebanyak mungkin yang `sedang`: buktikan atau bantah dengan menjalankannya. Catat angka nyata (berapa roll, berapa yard, berapa rupiah,
   nomor dokumen contoh).
5. Kirim juga isi yang tidak sah ke tiap pintu (jumlah nol, lebih dari sisa, PT salah, gudang salah, bulan tertutup): apakah semuanya sama-sama menolak?
6. Temuan baru yang muncul saat menjalankan ditulis dengan format temuan biasa ke `$AUDIT/hasil/C/<P>.temuan.jsonl`.

Keluaran `$AUDIT/hasil/C/<P>.jsonl`, satu baris per uji, ditulis segera sesudah ujinya selesai:
```json
{"pekerjaan":"kiriman.buat","kunci":"kiriman.buat|A0601~A0660|hasil_beda","pintu":["Buat pengiriman","Susun perjalanan"],"akun":["wh.admin"],"langkah":"…singkat, bisa diulang…","hasil":"terbukti","nyata":"Lewat Buat pengiriman kendaraan B 9123 KNT tetap 'tersedia'; lewat Susun perjalanan 'dipesan'","beda":["fleet_vehicles.status"],"berkas":"C/P09_03.txt"}
```
`hasil`: `terbukti` · `terbantah` (sebut apa yang salah dari temuannya) · `sama` (kedua pintu setara) · `beda` (berbeda, belum ada temuannya) · `tidak_bisa` (sebab wajib).
Bila temuannya terbukti tetapi beratnya, syaratnya, atau statusnya perlu diubah, isi `"koreksi":{"berat":"sedang","sebab":"…"}` atau `{"disengaja":"sumber keputusan"}` supaya ikut terbaca saat digabung.
`kunci` kosong bila ujinya bukan untuk temuan tertentu. Skrip dan keluaran mentah disimpan di `$KERJA/bukti/C/<P>/`, bukan di repo.

Aturan: hanya menyentuh basis data jalurmu (`uji_pg<n>` dan titiknya); jangan menyentuh `pg_dasar`, basis data lain, atau kode aplikasi; jangan commit; jangan memanggil
agen lain; blokir alamat luar di peramban. Celah akses ke `$KERJA/akses/<P>.md`. Pilih akun dari: admin, manager, warehouse, warehouse.soreang, warehouse.rancamalang,
wh.admin, driver, mdquality, qc, sales, sales2, salesadmin, finance, designer. PT: `ent_ksc` (Sukacita), `ent_kanda` (Kanda), `ent_47fee513bc4b` (Cipta Sandang).

Selesai bila `python $AUDIT/alat/status.py C <P>` menulis `LENGKAP`. Matikan jalurmu (`jalur.sh mati <n>`). Kembalikan ringkasan paling banyak 25 baris: temuan berat yang
terbukti beserta angkanya, yang terbantah, temuan baru, dan yang tidak bisa dijalankan.

Bekal dari percobaan: pembantu jadi (alur kedatangan, membuat PO, mengubah pengaturan) ada di `$KERJA/bukti/C/dasar.py`; menutup bulan di `$KERJA/bukti/D/P07/u09x.py`. Playwright tersedia untuk Node (`require('playwright')`),
contoh masuk dan memotret di `/tmp/claude-0/s/750330381627/scratchpad/gel/lapor/potret.js`. Barang Masuk Manual dan stok awal hanya hidup dalam mode adaptasi; semua PT contoh sudah bersaldo awal, jadi hapus dulu jurnal saldo
awalnya di jalurmu bila perlu mengujinya, dan sebutkan. `banding(a, b, inti=True)` melewati catatan pendamping. Jalankan satu skrip pada satu waktu, `timeout` 300 detik.
