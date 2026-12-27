# Usulan bagian AGENTS.md

Naskah di bawah **mengganti seluruh** bagian "Aturan tetap: satu aturan, satu pintu". Yang bisa diperiksa mesin ditulis sebagai perintah, bukan
imbauan. Templat kartu (`KARTU_PEKERJAAN.md`) dipasang sebagai `docs/kartu/TEMPLAT.md`. Pemetaan aturan lama ada di akhir berkas ini.

---8<--- mulai tempel ---8<---

## Aturan tetap: satu pekerjaan, satu pintu
Berlaku untuk semua AI dan orang. Daftar resmi: `scripts/guardrails/satu_pintu/registri/`; pemeriksanya menahan commit dan push.

1. **Cari dulu:** `python scripts/guardrails/satu_pintu/periksa_pekerjaan.py --cari <kata>`. Sudah ada = panggil pintunya dan buka formulir yang sama.
2. **Isi kartu** `docs/kartu/<id>.md` (templat di folder itu) sebelum menambah tombol simpan, isian, alamat simpan, tugas otomatis, impor, kartu Tanya KN, atau angka.
3. **Aturan di pintunya:** syarat dan semua akibat di satu fungsi `backend/services/`; layar dan rute hanya memanggil.
4. **Pintu baru menutup pintu lama di perubahan yang sama.** Belum bisa = tanya pemilik.
5. **Ada catat, ada batal,** diuji bersamaan, mengembalikan semua yang ditulis saat maju.
6. **Jangan melonggarkan penjaga.** Garis dasar tidak bertambah; `izin`, `disetujui_pemilik`, `tidak_perlu` mengutip jawaban pemilik dan tanggalnya.
7. **Uji yang gagal dulu.** Uang dan stok: juga dua orang bersamaan dan mati di tengah, di MongoDB asli.
8. **Laporkan apa adanya.** Tebakan ditulis sebagai keputusan. Perubahan uang, stok, dan akses ditinjau bukan pembuatnya, termasuk "apakah ini pintu kedua?"

---8<--- akhir tempel ---8<---

## Aturan lama yang digantikan

| Aturan lama | Nasibnya |
|---|---|
| AGENTS.md "Cari dulu, baru menulis" (INVARIANTS, CODEBASE_MAP, services, 02_STANDAR) | **Diganti** butir 1. Empat tempat mencari menjadi satu perintah |
| AGENTS.md "Satu pintu" | **Diganti** butir 3, sekarang ada daftarnya |
| AGENTS.md "Jawab sebelum menulis kode" | **Diganti** butir 2. Pertanyaannya sama, tetapi jawabannya kini berkas yang diperiksa |
| AGENTS.md "Setiap aturan baru punya pemeriksa otomatis" | **Dipindah** ke memory/INVARIANTS.md (kepala dokumen); berlaku untuk pembuat aturan, bukan pembuat fitur |
| AGENTS.md "Uji yang gagal dulu", "Tebakan ditulis", "Laporkan apa adanya" | **Tetap**, diringkas di butir 7 dan 8 |
| `docs/blueprint/02_STANDAR.md` §5 D1 "Satu angka satu pemilik" | **Tetap**, tambah rujukan: daftar angkanya `registri/angka.json` |
| `docs/blueprint/02_STANDAR.md` §5 D8 "Jalur lama dimatikan … atau diberi tanggal mati" | **Ubah**: hapus "atau diberi tanggal mati". Sejak 30 Nov tidak ada satu pun alamat yang ditutup |
| `docs/blueprint/00_ATURAN_EKSEKUSI.md` §7 butir 3 "Dilarang menghapus endpoint … sebelum pemanggilnya dialihkan" | **Tetap**, tambah: "dan pengalihannya wajib selesai di unit yang sama". Sendirian, larangan ini membuat semua orang membiarkan |
| `docs/blueprint/00_ATURAN_EKSEKUSI.md` §8 "dua serah-terima: (a) jalur baru, (b) pengalihan dan pematian" | **Ubah**: unit belum `selesai` sebelum (b); (a) sendirian merah di pemeriksa alamat yatim atau pintu tambahan |
| `docs/blueprint/03_LINGKUNGAN_UJI.md` §6 "gate sekali per gelombang" | **Tetap** untuk gate penuh. Pemeriksa satu pintu tidak ikut hemat: berjalan tiap push |
| CLAUDE.md | Tambah satu baris: "Pengait git dipasang otomatis; bila `git config core.hooksPath` kosong, jalankan `bash scripts/install_hooks.sh`." |
