# Panduan pemeriksa: audit pintu ganda

Baca berkas ini sampai habis sebelum mulai. Semua angka cakupan dihitung skrip dari keluaranmu, jadi satu baris yang hilang = belum selesai.

## 1. Yang dicari

**Pekerjaan** = satu kejadian usaha dengan hasil akhir yang jelas: "barang datang dari pemasok", "membatalkan pesanan", "mencatat uang masuk".
**Pintu** = setiap cara menyelesaikan atau mengubah hasil pekerjaan itu: layar komputer, layar HP, alat pindai, jendela di layar lain, kartu Tanya KN,
Kotak Kerja, Pusat Persetujuan, impor berkas, tugas terjadwal, rute server tanpa layar, akibat samping dokumen lain.

| Jenis (`jenis`) | Artinya |
|---|---|
| `hasil_beda` | Lewat pintu A dan B, keadaan akhirnya berbeda: stok, uang, jurnal, status, dokumen turunan, kabar ke orang lain |
| `aturan_beda` | Syarat, batas, persetujuan, kunci periode, atau pengaman klik ganda ada di satu pintu, tidak ada atau berbeda di pintu lain |
| `batal_beda` | Pembatalan atau koreksi lewat satu pintu tidak mengembalikan semua yang ditulis pintu lain |
| `tidak_saling_tahu` | Pekerjaan yang diubah di satu pintu tidak terlihat atau tidak ikut berubah di pintu lain |
| `cara_lama` | Cara lama masih bisa dipakai sesudah ada cara baru, termasuk rute server yang tidak dipakai layar mana pun |
| `angka_beda` | Angka dengan nama yang sama dihitung dengan rumus, saringan, atau batas yang berbeda |
| `aturan_kembar` | Aturan atau rumus yang sama ditulis di dua tempat atau lebih; hari ini masih sama (bahaya laten) |
| `isian_ulang` | Isian yang sama diminta lagi, atau isian satu pekerjaan tersebar di layar yang berjauhan |
| `pintu_buntu` | Pintu yang tidak bisa menyelesaikan pekerjaannya, atau sesudahnya tidak menunjukkan langkah berikut |
| `nama_beda` | Pekerjaan, status, atau angka yang sama memakai nama berbeda sehingga orang tidak tahu itu hal yang sama |

## 2. Membedakan yang wajar dan yang merusak

Jawab berurutan untuk setiap pekerjaan yang pintunya lebih dari satu, tulis hasilnya di `nilai`:

1. Hasil usahanya memang berbeda → itu dua pekerjaan. Pisahkan, jangan dilaporkan.
2. Semua pintu berakhir di **satu fungsi layanan** yang memeriksa seluruh aturan → `wajar`. Banyak tombol ke satu pintu itu baik.
3. Aturannya ditulis lebih dari sekali tetapi isinya masih sama → `laten`.
4. Beda, dan bedanya tertulis sebagai keputusan (komentar kode dengan alasan, `memory/INVARIANTS.md`, `docs/blueprint/01_KEPUTUSAN.md`) → `disengaja`, sebut sumbernya.
5. Hasil akhir atau aturannya berbeda tanpa keputusan tertulis → `merusak`.
6. Kamu tidak bisa memastikan mana yang seharusnya → `tanya_pemilik`, tulis pertanyaannya dengan kata sehari-hari.

Duplikasi kode yang tidak menyentuh aturan, angka, atau isian bukan temuan.

## 3. Tabel pembanding

Untuk tiap pekerjaan dengan ≥2 pintu, bandingkan baris ini di setiap pintu. Isi `beda` hanya dengan baris yang benar-benar berbeda, tetapi periksa semuanya:
izin dan lingkup PT/gudang · status awal yang diterima · syarat tiap isian · nilai bawaan · batas dan toleransi · persetujuan · perpindahan status · stok ·
jurnal, piutang, hutang · kunci bulan tertutup · penomoran · catatan siapa/kapan · kabar ke orang lain · klik ganda dan kirim ulang · dua orang bersamaan ·
cara batal · cetakan, unduhan, dan laporan yang ikut berubah.

Aturan sering berada di lapisan dalam. **Telusuri sampai tulisan ke basis data** sebelum menyatakan "tidak ada". Tempat aturan yang sering terlewat:
`backend/dependencies.py`, `entity_scope.py`, `idempotency.py`, `services/owner_scope.py`, `services/lingkup_gudang.py`, `services/pintu_status.py`,
`services/atomic_claim.py`, `services/saga_lock.py`, `services/book_date.py`, dan skema pydantic.

## 4. Aturan kerja

* **Hanya membaca kode aplikasi.** Jangan mengubah berkas di luar folder keluaranmu, jangan commit, jangan push, jangan menyentuh server atau basis data
  selain jalur ujimu (bila diberi).
* **Jangan membaca temuan lama** selama memetakan: `docs/gelombang-besar/`, `docs/audit/` selain folder ini, `docs/reviews/`, `docs/finance/`, dan berkas
  hasil pemeriksa lain. Hasilmu dipakai untuk mengukur berapa yang terlewat, jadi harus murni dari kode.
* Setiap temuan punya bukti `berkas:baris` yang kamu buka sendiri. Tanpa bukti, jangan ditulis.
* Tidak yakin = tulis `yakin: "rendah"` dan apa yang belum kamu periksa. Jangan menebak dan jangan membulatkan.
* **Tulis hasil sedikit demi sedikit** (tiap satu router selesai), supaya tidak hilang bila terputus. Jalankan pemeriksa format sebelum selesai.
* Celah izin atau kebocoran data (orang tanpa hak bisa melihat atau mengubah) **jangan** ditulis di folder repo. Tulis ke berkas akses yang disebut di
  tugasmu; di keluaran biasa cukup pakai `jenis: "aturan_beda"` tanpa merinci celahnya bila memang juga menyangkut pintu ganda.
* Jangan menulis kata sandi, token, atau nama akun pemilik.
* Bahasa Indonesia yang sederhana. Tulis seperti menjelaskan ke pemilik toko, bukan ke pemrogram; istilah teknis hanya di `bukti`.

## 5. Keluaran gelombang A (memetakan)

Satu baris JSON per catatan, di folder keluaranmu. Contoh isinya:

`<P>.aksi.jsonl`, **satu baris untuk setiap id di `aksi` dan `job` paketmu**
```json
{"id":"A0665","pekerjaan":"perjalanan.berangkatkan","kelas":"pintu","ket":"Truk berangkat; menerbitkan surat jalan bila belum","layar":["logistics","hp:gudang/Muat"]}
```
`kelas`: `pintu` (menyelesaikan atau mengubah hasil pekerjaan) · `langkah` (bagian dari pekerjaan, mis. unggah foto, simpan draf) · `baca` (POST yang hanya
membaca atau menghitung) · `teknis` (perawatan sistem) · `tanpa_pemakai` (tidak ada layar, alat, atau integrasi yang memanggilnya; sebut cara kamu memeriksanya).

`<P>.layar.jsonl`, satu baris untuk setiap id di `layar`
```json
{"id":"logistics","pekerjaan":["perjalanan.susun","kiriman.buat","ongkir.isi"],"ket":"Tujuh tab; tombol Buat pengiriman ada di semua tab"}
```

`<P>.pekerjaan.jsonl`, satu baris per pekerjaan yang pintunya ada di paketmu
```json
{"id":"kiriman.buat","nama":"Mengirim barang ke pelanggan","pintu":[{"nama":"Tombol Buat pengiriman","layar":"logistics","aksi":["A0601"],"inti":"logistics_service.buat"},{"nama":"Susun perjalanan","layar":"logistics","aksi":["A0660"],"inti":"perjalanan_service.susun"}],"nilai":"merusak","beda":[{"baris":"jadwal kendaraan","isi":"Hanya Susun perjalanan yang memesan kendaraan","bukti":["backend/services/logistics_service.py:210","backend/services/perjalanan_service.py:88"]}],"pintu_usulan":"Susun perjalanan","alasan":"Satu-satunya yang mengenal isi tiap mobil","jalur_gagal":{"batal":"…","sebagian":"…","ubah_belakangan":"…","bersamaan":"…","mati_di_tengah":"…","bulan_tutup":"…","data_lama":"…"}}
```
`inti` = fungsi layanan tempat aturannya ditegakkan. `jalur_gagal` wajib untuk pekerjaan dengan ≥2 pintu: satu kalimat apa yang terjadi, atau `"belum tahu"`.

`<P>.angka.jsonl`, satu baris per id di `baca` (angka yang dihitung server) dan per angka yang dihitung ulang di layar
```json
{"id":"B0412","nama":"Piutang jatuh tempo","rumus":"sisa faktur, tanggal jatuh tempo < hari ini WIB, tanpa kontrabon","fungsi":"ar_aging_service.hitung","tampil_di":["ar-aging","finance-desk"],"kembar_dengan":["B0533"],"beda":"B0533 memakai tanggal UTC","bukti":["backend/services/ar_aging_service.py:40"]}
```
Rute yang ternyata hanya daftar atau hitungan halaman: `{"id":"B0413","nama":"-","ket":"daftar biasa"}`.

`<P>.isian.jsonl`, isian yang diminta lebih dari sekali atau tersebar
```json
{"isian":"Nomor surat jalan pemasok","pekerjaan":"barang_datang.terima","diminta_di":["Kedatangan baru","Tagihan pemasok"],"sudah_diketahui_sejak":"Kedatangan baru","masalah":"Diketik ulang di tagihan, tidak dicocokkan","bukti":["…"]}
```

`<P>.temuan.jsonl`, satu baris per temuan
```json
{"kunci":"kiriman.buat|A0601~A0660|hasil_beda","pekerjaan":"kiriman.buat","jenis":"hasil_beda","berat":"berat","judul":"Kiriman dari tombol Buat pengiriman tidak masuk jadwal kendaraan","pintu":["Tombol Buat pengiriman","Susun perjalanan"],"seharusnya":"…","terjadi":"…","akibat":"…","bukti":["berkas:baris"],"uji":"Langkah singkat membuktikannya lewat dua pintu","yakin":"tinggi"}
```
`berat`: `berat` (uang, stok, barang salah kirim, pajak, atau kerja terhenti) · `sedang` (angka atau status membingungkan, kerja berulang) · `ringan`.

`<P>.lintas.jsonl`, pekerjaan milik modul lain yang menulis data yang sama atau bergantung padanya
```json
{"pekerjaan":"pesanan.ubah","modul_lain":"P02","hubungan":"Ubah pesanan mengganti cara kirim tanpa mengeluarkan barang dari truk","bukti":["…"]}
```

**Nama pekerjaan** = `objek.kerja`, huruf kecil dengan garis bawah, dari `daftar/kosakata.json`. Bila tidak ada yang cocok, buat sendiri dengan pola yang sama dan
tandai di baris pekerjaannya `"istilah_baru":true`. Pakai nama kejadian usahanya, bukan nama layar atau rute.

## 6. Selesai bila

1. `python $AUDIT/alat/status.py A <P>` menulis `LENGKAP`.
2. Kamu sudah membaca ulang setiap temuan `berat` dan mencoba membantahnya sekali.
3. Kamu mengembalikan ringkasan **paling banyak 25 baris**: jumlah pekerjaan, jumlah yang pintunya ganda, temuan berat (satu baris masing-masing), hal yang
   tidak bisa dipastikan, dan bagian daftar induk yang menurutmu salah atau kurang.
