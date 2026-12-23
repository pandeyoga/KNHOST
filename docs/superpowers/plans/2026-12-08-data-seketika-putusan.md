# Data seketika tahap 1a — putusan yang diambil selama pengerjaan

Rencana: `2026-12-08-data-seketika.md` · Rancangan: `../specs/2026-12-08-data-seketika-design.md` ·
Bukti: `2026-12-08-data-seketika-bukti.md`.

Selama pengerjaan, beberapa hal tidak dijawab rancangan atau rencana, atau rencananya keliru. Putusan di bawah diambil
koordinator atas nama pemilik, berurutan, masing-masing dengan **biaya bila salah**. Bila ada yang tidak sesuai
keinginan pemilik, sebut nomornya dan bagian itu dikerjakan ulang.

| # | Putusan | Alasan | Biaya bila salah |
|---|---|---|---|
| 1 | Data uji handheld `UJI_HH` (SO-UJI-HH-01) tidak dibersihkan di awal; dipakai untuk uji alat C5 (Task 13), dibersihkan sesudahnya | C5 belum tersambung | Data uji tertinggal lebih lama di DB dev |
| 2 | Konstanta `HANDHELD_PREFIX = "/api/handheld/"` di `live_signal`; uji mengganti konstanta itu ke awalan rute uji | Rute uji sementara tak boleh menyamar di bawah `/api/handheld` | Kecil |
| 3 | Uji dua sesi langkah 6 memakai data gudang PT KSC, bukan SO | SO baru seketika di 1b | Kecil |
| — | Antrean pelanggan penuh → sinyal kosong (sentinel) agar pembaca aliran tahu harus resync | Dibutuhkan pembaca SSE | Kecil |
| 4 | Tidak bersinyal: `…/telemetry`, `…/heartbeat`, `/api/rfid/v2/events`, `/api/rfid/v2/ops/health/check` (masukan mesin berfrekuensi tinggi) | Cegah badai muat ulang | Perubahan akibat bacaan gerbang tidak seketika (tetap lewat polling) |
| 5 | Topik tambahan dari `mark(topics)` digabung dengan topik dari jalur | Sesuai docstring | Kecil |
| — | Balasan idempoten (`x-idempotent-replay`) tidak bersinyal; `origin` dibatasi 64 huruf | Cegah siaran palsu ke semua PT & data klien tak terbatas | Kecil |
| — | Tambalan `handle_exit` uvicorn di `live_stream.py` (bukan ubah compose/Dockerfile) agar restart tidak menunggu aliran | Jalur produksi tak boleh disentuh | Restart tetap menunggu SIGKILL |
| — | Penjaga `verify_auth_coverage` mengenali `core.context`/`core.kind_context` sebagai penegak izin (hanya di `handheld.py`) | Pelanggaran palsu handheld | Penjaga terlalu longgar (dijaga uji-diri) |
| — | Sapuan izin melewati dua jalur aliran (persis); handheld re-login hanya pada 401/403 | Aliran tak berujung | Kecil |
| 6 | Penerimaan putaway/transfer lewat **gerbang RFID** (`gate_txn_service`) **tidak** bersinyal di 1a | Rancangan §11-10: gerbang tak disentuh | Penerimaan via gerbang tidak seketika (polling seperti sekarang) |
| 7 | Web (Task 6) dan handheld (Task 12) dikerjakan sejajar, commit per jalur | Berkas tak beririsan; pemilik izinkan beberapa subagen | Satu commit memuat berkas tugas lain (dapat dipisah) |
| 8 | Sambung ulang setelah gagal/mati → muat ulang sekali (resync); jeda percobaan direset setelah ping pertama | Data basi & badai muat ulang | Satu muat ulang ekstra setelah pemulihan |
| — | Satu sambungan per peramban: tab pemimpin + pengawas pengikut; kunci per identitas login | Kebocoran antar-akun di satu peramban | Kecil |
| 9 | Daftar tugas handheld juga bereaksi ke topik `wms`; `/api/sample-orders` → `wms` | Lebih baik lebar daripada terlewat | Daftar dimuat ulang lebih sering |
| 10 | Jendela 600 ms dengan batas tunggu maksimum = 600 ms | Topik sibuk tak boleh menunda muat ulang selamanya | Satu muat ulang per 600 ms per layar di topik sibuk |
| 11 | Muat ulang data WMS di App induk dihapus (layar Operasi memuat datanya sendiri) | Data itu tidak dirender | Tidak ada |
| 12 | Lonceng: muat ulang mempertahankan halaman yang sudah dibuka (≤200 baris) | Pengguna tidak terlempar ke halaman 1 | Satu permintaan lebih besar |
| — | Polling cadangan saat tersambung: 5 menit | — | Kecil |
| 13 | Topik per layar dipilih dari endpoint yang benar-benar mengubah datanya | `wms` sangat sibuk | Satu jenis perubahan tak seketika (terkejar polling) |
| 14 | Verifikasi dipecah: uji dua sesi + beban dulu; suite penuh + gate sekali di pohon akhir | Uji hemat | Kecil |
| — | Pembangkit `CODEBASE_MAP` memakai jalur bergaya POSIX | Peta dibangkitkan di Windows | Kecil |
| 15 | Batas "Langsung" setelah restart diukur dari backend siap (≤ 38 dtk), bukan 40 dtk sejak restart | Jeda percobaan rancangan 1/2/5/10/30 dtk | Setelah restart lama, layar menunggu ≤36 dtk (polling cadangan aktif) |
| 16 | Klaim/perpanjangan konektor printer & POST baca-saja tidak bersinyal; uji penjaga rute perangkat | Poll 5 dtk memicu muat ulang di semua PT | Satu rute perangkat sah tak bersinyal |
| 17 | Dampak tambahan: interco/transactions & cutting → transfer+wms; registration → handheld | Layar terkait tidak ikut berubah | Muat ulang sedikit lebih sering |
| 18 | Layar gudang mendengar perubahan **semua PT** (daftar kerja lintas PT); lonceng tetap per PT | Baris lintas PT terbuang | Muat ulang ekstra (data tetap disaring server) |
| 19 | Layar stok: muat ulang hanya tab yang tampil, minimal jarak 5 dtk | Layar berat | Stok bisa tertinggal ≤5 dtk saat sibuk |
| 20 | Topik pembayaran & rekonsiliasi bank untuk layar keluar; catatan pin uvicorn | — | Kecil |
| P1 | **Ditunda ke 1b:** kartu ringkasan stok di atas tab basi saat tab Roll/Mutasi tampil | Ikut putusan 19 | Angka kartu tertinggal saat pengguna di tab lain |
| P2 | **Ditunda ke 1b:** hasil stok rendah bisa terbuang tanpa tanda; jarak memakai jam lokal; mode Kelompok belum bersinyal; `/hr/attendance/ingest` bersinyal umum | Tak ada layar 1a yang terdampak berat | Kecil |
| 21 | Gate `--ci` hanya dijalankan di tumpukan uji sementara terpisah, **tidak** di DB dev bersama | `seed_realistic` mengosongkan ±60 koleksi (setara restore tanpa izin) | Kecil |
| 22 | `/api/live` & `/api/handheld/live` dikecualikan (jalur persis) dari sapuan rute di uji/gate; peta izin dibangkitkan ulang | Aliran memang tak berujung → sapuan macet | Dua rute aliran lolos dari sapuan 5xx/bocor (ditutup uji DS1–5 & `test_prep_g_handheld`) |
| P3 | **Tidak diubah:** skrip bukti arsip `docs/audit/konfigurasi-peran-2026-11-13/bukti/` (`t2_roles`, `t9_tulis_tanpa_izin`, `route_sweep_round4`, `get_contract_sweep`) menyapu semua GET tanpa batas waktu | Arsip audit, tidak dipanggil `gate.sh` | Bila dijalankan ulang, skrip itu macet di `/api/live` dan perlu pengecualian yang sama |
| 23 | Folder kerja koordinator dipertahankan sampai uji C5 dan produksi selesai | Catatan kemajuan dibutuhkan untuk melanjutkan | Folder scratch (git-ignored) tertinggal sementara |

### Perluasan 9 Des — semua alur RFID seketika (spec §13, Task 16–19)

| # | Putusan | Alasan | Biaya bila salah |
|---|---|---|---|
| 24 | Perluasan langsung dikerjakan tanpa menunggu persetujuan dokumen rancangan tambahan | Arah pemilik eksplisit; pendekatan sama dengan rancangan yang disetujui | Rework bila pemilik menolak sebagian layar |
| 25 | Polling layar gerbang yang ada **tidak** dihapus/dikendurkan; perangkat jatuh offline tidak berkejadian; printer ambil job tetap 5 dtk | Kios = pemeriksa tersambung; bacaan tag tak bersinyal; perangkat mati tak mengirim apa pun | Beban polling tetap; offline terlihat ≤ umur basi (5 mnt), bukan seketika |
| 26 | `/rfid/roll-scans` → topik sempit `roll-scans` (tanpa pendengar); `label-preview` tidak bersinyal | Satu sinyal per pindai HP memicu semua layar gudang | Waktu pindai terakhir roll tidak seketika di layar mana pun |
| 27 | Sinyal gerbang/perangkat/kasus/insiden = umum (tanpa PT, tanpa id); transaksi gerbang memakai PT dokumen + id dokumen | Gudang dipakai semua PT | PT lain di layar RFID gudang yang sama ikut memuat ulang (data tetap disaring server) |
| 28 | Server, web, C5 dikerjakan sejajar, commit per jalur | Berkas tak beririsan | Kecil |
| 29 | Batas uji beban: ≤3 sinyal per lintasan (dibuka, ditutup, transaksi) + 1 per dokumen tambahan | Sinyal "lintasan dibuka" diwajibkan §13 | Kecil (terukur 0,9–3 per lintasan, overflow 0) |
| 30 | Gelombang perbaikan ikut memuat: jeda 3 dtk muat ulang C5, roll baru dari potong/stok awal/retur/perbaikan bertopik `rfid`, rincian job cocok sesi verifikasi, gangguan printer bersinyal saat status berubah, U300 berjarak minimum 5 dtk | "Semua alur RFID seketika" + APK C5 dibangun sekali | Gelombang perbaikan lebih besar |
| 31 | **Sirine alarm gerbang merah tetap berbunyi walau "Pantau langsung" mati** (tombol bisu tetap ada) — **mohon konfirmasi pemilik** | Alarm merah lebih aman berbunyi | Bunyi di tab lain bila pemilik tak menghendaki |
| P4 | **Ditunda ke 1b:** roll baru dari alur jarang (pecah reservasi saat SO dikonfirmasi, settle retur, roll-settlement, cut-loss, retur beli, retur antar-PT, putusan QC, jual sample, pindah bucket stok) belum memberi topik `rfid` | Di lokasi sibuk daftar "belum bertag" tetap termuat ulang oleh sinyal lain dalam hitungan detik | Roll baru dari alur itu bisa tertinggal sampai sinyal berikutnya (≤5 mnt) |
| P5 | **Ditunda:** lencana jumlah antrean periksa bagi pengguna PT lain berubah di poll 30 dtk; duplikasi pencari PT dokumen; widget printer bisa sesaat menampilkan gudang lama; layar sesaat basi setelah ganti gudang/PT | Kecil, pulih sendiri | Kecil |
| P6 | Mode pekerja gerbang terpisah (`KN_GATE_TXN_INPROCESS=0`) memutus sinyal transaksi gerbang — diberi peringatan di `docs/rfid/hasil/PREP-H-GATE-PERFORMA.md` | Produksi masih satu proses | Bila mode itu dinyalakan tanpa jembatan sinyal, penerimaan lewat gerbang kembali ke polling 5 mnt |

**Temuan di luar pekerjaan ini (tidak diubah):**
- `repair_order_service.py` (±baris 337): anak celup ulang menyalin `rfid_tag_id` induk → dua roll bisa berbagi satu tag.
- Notifikasi kasus periksa gerbang tidak ber-PT → manajer semua PT menerimanya (perilaku lama).

Catatan non-DS dari gate `--ci` 8 Des: `guard:approval_queues` +2 (makloon service-invoice approve/reject, commit
`0c3142c1`, 30 Nov) — bukan bagian pekerjaan ini, tidak diubah. 25 uji `tests_mem` merah juga di pohon sebelum DS
(`d2ae06ff`), kebanyakan bergantung tanggal kalender.
