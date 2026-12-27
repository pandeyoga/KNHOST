# Usulan entri memory/INVARIANTS.md

Ditempel di akhir berkas, sesudah pemeriksa dipasang di `scripts/guardrails/satu_pintu/`. Angka = utang saat dipasang (27 Des 2026) dan hanya boleh turun.

---8<--- mulai tempel ---8<---

## 27 Des 2026: satu pekerjaan, satu pintu (audit pintu ganda)
Semua dijalankan `scripts/guardrails/satu_pintu/jalankan_semua.py` sebelum push. Garis dasarnya per pelanggaran, bukan per jumlah. Aturan baru di berkas ini wajib punya
pemeriksa yang bisa memerah (`--self-test`) dan didaftarkan di `scripts/gate.sh`.
- **INV-PINTU-01: setiap alamat simpan terdaftar pada satu pekerjaan, dan pekerjaan yang sudah punya pintu tidak mendapat pintu lagi.** Registri `registri/pekerjaan.json` dan
  `rute.json`. Pintu tambahan dan pekerjaan baru butuh `izin` atau `disetujui_pemilik` yang mengutip jawaban pemilik. Pemeriksa: `periksa_pekerjaan.py`. Utang: 252 pekerjaan
  berpintu ganda dengan aturan berbeda.
- **INV-PINTU-02: tidak ada alamat simpan tanpa pemakai.** Pintu lama ditutup di perubahan yang melahirkan penggantinya. Pemeriksa: `periksa_alamat_yatim.py`. Utang: 117.
- **INV-PINTU-03: uang dan stok yang bisa dicatat bisa dibatalkan.** Jenis kas baru wajib punya pembatal lewat `kas_void_klaim`; pekerjaan baru mengisi `batal`. Pemeriksa:
  `periksa_tanpa_batal.py`. Utang: 16 jenis kas dan 41 pekerjaan. Isi pembatalnya (semua yang ditulis kembali) dibuktikan uji maju–mundur di `tests_mem`.
- **INV-PINTU-04: kolom penting hanya ditulis pintunya** (`registri/kolom_penting.json`: panjang, grade, gudang, pemilik, harga pokok, kelahiran roll; status dan sisa tagihan
  pemasok; harga barang; tahap). Titipan `roll_state.transition(extra_set=…)` dihitung sebagai tulisan pemanggilnya. Pemeriksa: `periksa_penulis_kolom.py`. Utang: 109 fungsi.
- **INV-PINTU-05: pengaturan yang tampil dibaca fungsi yang benar-benar dipanggil.** Lebih ketat dari `audit_config_wiring.py`, yang hanya memastikan namanya tertulis. Pemeriksa:
  `periksa_pengaturan.py`. Utang: 5.
- **INV-PINTU-06: satu nama angka, satu hasil di semua tempat.** Tabel banding `registri/angka.json`. Pemeriksa: `uji_angka_sama.py` (kelengkapan, statik; `--jalankan` di server uji).
  Utang: 73 angka tanpa pembanding.
- **INV-PINTU-07: pesan penolakan menyebut nama yang ada di layar.** Pemeriksa: `periksa_pesan_penolakan.py`. Utang: 10. Bahwa pembacanya boleh membukanya dibuktikan uji peran.
- **INV-PINTU-08: garis dasar dan registri tidak dilonggarkan diam-diam.** Garis dasar yang bertambah = merah; izin baru ditulis paling atas untuk dibaca pemilik. Pemeriksa:
  `periksa_penjaga.py`.
- **INV-STATUS-01, catatan:** hijau 0 hanya untuk 25 koleksi di `doc_status_registry`. Tagihan pemasok, kontrabon, opname kas, dan antar-PT belum terdaftar di sana.

---8<--- akhir tempel ---8<---
