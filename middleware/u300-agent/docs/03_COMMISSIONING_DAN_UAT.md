# Commissioning, uji meja, dan pengujian penerimaan (0.5.0-lab)

ERP Kain Nussantara · PT Kubus Teknologi Indonesia

Dokumen ini adalah daftar uji yang **harus dijalankan**; bukan pernyataan bahwa perangkat sudah lulus. Sampai 9 November
2026 belum ada U300, photo-eye, maupun emulator yang dipakai untuk menguji versi ini.

## 1. Peralatan dan informasi

- U300 + firmware/Android tercatat, catu daya, jaringan, **3 antena (atas/kiri/kanan)** + kabel RF (panjang/jenis
  dicatat — K-RFID-05), tag uji (50–100 untuk butir 7), tag tidak dikenal, barang uji beberapa roll.
  **Uji meja pertama boleh dengan 1 antena dan sedikit tag** (0.5.1-lab): butir pemancar hanya memakai port yang dicentang
  dan dikonfirmasi berantena; butir 7 dengan < 20 tag ditandai tidak representatif dan diulang saat tag tersedia.
  Runbook lab lengkap: `docs/rfid/LAB_U300_LOKAL.md`.
- **Photo-eye through-beam 2 pasang** (A mulut masuk, B mulut keluar, ±1,5 m, tinggi 40–60 cm, Dark-ON) — K-RFID-01.
  Input U300 = optocoupler maks **12 V / 50 mA** [S] → sensor 24 VDC **wajib lewat relay/interface**.
- Indikator: lampu hijau, kuning, merah, buzzer pada GPO1–4 (open-collector [S]) lewat relay sesuai rating.
- ERP staging: perangkat terdaftar + device key, profil 2.1 diterbitkan, dokumen uji (SJ/transfer/putaway) dengan roll bertag.
- Laptop hanya untuk build/ADB/debug; layanan agent berjalan di U300.

## 2. Urutan commissioning

1. Cocokkan hash AAR; catat model, firmware, Android, versi APK.
2. **Layanan UHF bawaan** (§4) dimatikan; jalankan **uji meja K-RFID-03** (§5) dengan layanan agent berhenti.
   Ekspor hasil; tim memutuskan nilai profil (region, daya, Gen2, format antena, polaritas sensor).
3. Susun profil dari `docs/device-config.template.json`: `radio` (apply=true), `antenna_positions`, sensor A/B,
   indikator (mula-mula `enabled=false`), `passage_parameters` (`calibration_status: initial`). Terbitkan di ERP.
4. Mulai layanan: periksa audit "Inventory dimulai … setelan radio" — setiap butir `ok=true`.
5. Uji antena satu per satu (tag di depan satu antena → ringkasan hanya port itu). Uji tag rak (daftar latar).
6. Uji photo-eye: polaritas (`active_state`), A lalu B, mundur, muatan kecil, celah garpu/kaki stacker (`min_clear_ms`),
   dua muatan rapat, orang lewat, cahaya matahari. Bandingkan `beam_times` lintasan dengan pengamatan.
7. Sambungkan indikator (`enabled=true`, versi profil baru). Uji hijau/kuning/merah/buzzer tanpa barang lebih dulu.
8. Kasus ERP positif/negatif (trip penuh, trip parsial, roll asing, karantina, mundur, kosong).
9. Gangguan: jaringan putus di tengah lintasan, reboot saat lintasan, jam berubah, penyimpanan penuh, sensor dicabut
   (→ cadangan RF), admin menonaktifkan perangkat sementara (→ pulih sendiri).
10. Soak ≥ 24 jam inventory menyala terus (suhu, memori, `dropped_reads`, `ring_evicted`, ukuran DB).

## 3. Kalibrasi lokasi (titik awal → nilai terukur)

| Parameter | Awal | Cara mengukur |
|---|---|---|
| `pre_buffer_ms` | 3000 | `first_seen_mono` label depan vs `beam_times.a_blocked` pada 20 lintasan |
| `tail_ms` | 1500 | `last_seen_mono` roll belakang vs `b_cleared` |
| `min_block_ms` / `min_clear_ms` | 50 / 200 | celah garpu/kaki stacker dari rekaman tepi (uji meja butir 8) |
| `entry_timeout_ms` / `between_timeout_ms` | 10000 / 5000 | kecepatan terlambat yang masih wajar (≤ 5 km/jam) |
| `rssi_strong_dbm` per antena | −65 | puncak roll di gate vs tag rak terdekat (selisih ±15 dB menurut model) |
| `background_*` | 3 baca / 2 s / 10 dB | tag rak yang terbaca saat gate kosong; lonjakan saat stacker logam lewat |
| `rf_fallback_*` / `stable_interval_ms` | 3 EPC / 1,5 s / 3 s | lintasan dengan photo-eye dicabut |

Ubah = terbitkan `config_version` baru; setelah terukur set `calibration_status: calibrated`.

## 4. Layanan UHF bawaan U300

U300 punya layanan UHF bawaan (TCP 9160 raw, 9260 JSON, web 8080, MQTT) yang **memegang modul UHF** [S]; selama aktif
`init()` APK bisa gagal. Fakta dari AAR: `init()` SDK membaca properti `sys.uhf.service.enable` (`readTcpServiceState()`)
dan bila "1" mengirim broadcast `com.cw.reader.TcpServiceDisable` ke paket `cn.cw.uhf.tcpserver`, menunggu 2 s, lalu
membuka UART. Agent 0.5:

- Sebelum `init()`: mencatat properti, ada tidaknya paket `cn.cw.uhf.tcpserver`, port 9160/9260 terbuka.
- `agent_tuning.builtin_service.action = block` (bawaan): port terbuka sebelum **atau sesudah** `init()` → capture
  tidak dimulai, pesan di layar; `block_after_init`: port yang terbuka sebelum `init()` hanya dicatat, `init()` dicoba
  (broadcast SDK), port **masih** terbuka sesudah `init()` → capture tidak dimulai (dipakai bila butir 9 membuktikan
  broadcast menutup port); `warn` → hanya dicatat. Port diperiksa sesudah `init()` dan **sebelum** perintah radio/
  inventory. `init()` gagal → pesan menyebut kemungkinan layanan bawaan.
- Selama capture, tiap ±1 dtk agent memeriksa modul masih dipegangnya (`isPowerOn()`/`isInventorying()`). `init()` oleh
  aplikasi demo vendor atau layanan lain membuat SDK di proses agent mem-`free()` modul → capture berhenti, radio
  `error`, pesan "Modul UHF dilepas aplikasi/layanan lain". **Tutup aplikasi itu dulu, baru Lanjutkan capture**: bila
  masih terbuka, `free()` terlambat dari aplikasi itu bisa mematikan modul sesudah agent mengambilnya lagi tanpa
  terdeteksi (belum dibuktikan di unit). Layanan bawaan yang tidak memakai SDK ini tidak terdeteksi lewat jalur ini.
- Sambungan antena (`agent_tuning.antenna_connect_check`): `block` menolak start bila port `antenna_ids` tidak terdeteksi
  tersambung, lalu **mengembalikan mask antena asal** (setANT kemungkinan tersimpan di flash; `free()` tidak
  membatalkannya). `warn` tetap memancar ke port yang dilaporkan tidak tersambung; peringatannya tampil di layar
  ("PERINGATAN radio") dan dikirim di telemetry.
- Berhenti layanan saat start masih berjalan (mis. `init()` ±2 dtk): layar "Layanan masih berhenti…" sampai thread lama
  melepas modul; layanan yang dimulai lagi menunggu sendiri, uji meja jangan dijalankan selama pesan itu tampil. Bila
  pesan tidak hilang > 30 dtk (panggilan SDK menggantung): Force stop aplikasi atau reboot U300; antrean tetap tersimpan.
- `init()` agent ikut dihitung di "init() sejak boot" butir 9 uji meja (agent juga mematikan layanan bawaan).

Langkah commissioning (konfirmasi di unit, uji meja butir 9): (1) catat apakah layanan bawaan mulai sendiri setelah
reboot dan sebelum `BootReceiver` agent; (2) matikan permanen lewat antarmuka vendor (web 8080 / pengaturan) bila
tersedia, lalu reboot dan ulangi butir 9; (3) bila web 8080 tetap aktif, **ganti sandi bawaan**; (4) bila layanan
tidak bisa dimatikan permanen, nilai bersama vendor apakah broadcast SDK cukup (port harus tertutup setelah `init()`).
Agent tidak memanggil API lain di luar AAR untuk mematikan layanan.

## 5. Uji meja K-RFID-03 (mode diagnostik di aplikasi)

Pengaman uji meja diperbaiki 10 Des 2026 (audit pra-perangkat RB-01…RB-11, RL-03/04/05). Semua butir dijalankan dengan
**layanan agent berhenti** (modul UHF dipakai eksklusif).

### 5.1 Sebelum menyalakan

- **Larangan: jangan pernah memancar ke port tanpa antena.** Ketahui port mana yang terpasang antena atau terminator
  50 Ω; port lain jangan dicentang. Jangan memasang/mencabut kabel antena selama butir berjalan.
- Jaga orang ±1 m dari muka antena selama butir pemancar. Jangan menyambung apa pun ke terminal GPIO hijau sebelum
  butir 8 (input optocoupler maks **12 V / 50 mA**).
- **Reboot U300**, jangan memulai layanan agent, lalu jalankan **butir 9 pertama** (lihat urutan).

### 5.2 Alur di layar (monitor HDMI + mouse)

1. **Uji meja K-RFID-03 (mode diagnostik)** → PIN. PIN diisi dengan **papan angka 3×4 di dialog** (klik dengan mouse;
   keyboard tidak wajib). Setelah PIN benar ada **sesi pemeliharaan** 5 menit sejak tindakan terakhir (ubah durasi
   0–30 menit / **Kunci sekarang** lewat tombol *Sesi pemeliharaan* di dasbor).
2. Baris pertama menu = **mode uji meja**: **SIMULASI** (bawaan; data tiruan, `simulation-v1.db`) atau **PERANGKAT**
   (modul UHF nyata, `production-v1.db`). Mode ini terpisah dari provisioning agent — tidak perlu origin/gate/key
   palsu. Judul menu, dialog butir, progres dan hasil menampilkan **PERANGKAT** (merah) atau **SIMULASI** dengan huruf
   besar; data simulasi tidak pernah bercampur dengan data perangkat.
3. Pilih **Langkah n**; menu sudah urut anjuran dan menandai butir yang sudah punya hasil di sesi ini (✓).
4. Butir yang memakai port (1, 2, 3, 5, 6, 7, 8) lebih dulu membaca status port (`init()` +
   `getAntennaConnectState()` + daftar daya; **tidak memancar**). Dialog menampilkan port 1..N dengan *antena
   terdeteksi* / *TIDAK terdeteksi* dan daya saat ini. Status *terdeteksi* berasal dari SDK dan **belum terbukti di unit
   ini**, jadi:
   - **Sebelum butir pemancar pertama di setiap sesi: cocokkan label setiap port dengan kabel nyata.** Bila cocok,
     centang *Status terdeteksi setiap port sudah saya cocokkan …* (butir pemancar menolak jalan tanpa konfirmasi ini).
     Mulai dialog berikutnya, port *terdeteksi* dicentang otomatis. Konfirmasi berlaku hanya untuk **mode + sesi + boot**
     itu: konfirmasi di SIMULASI tidak berlaku di PERANGKAT, dan ganti mode, sesi baru atau reboot membatalkannya.
   - **Setelah memindahkan antena** (pemetaan port butir 1): pilih **Batalkan konfirmasi kabel** di menu uji meja (atau
     **Mulai sesi uji meja baru**), lalu cocokkan ulang di dialog berikutnya.
   - Sebelum konfirmasi **tidak ada port yang dicentang otomatis** — centang sendiri port berantena/terminator.
   - Bila port **terbuka** tampil *terdeteksi* (atau port berantena tampil *TIDAK terdeteksi*): status SDK **tidak
     andal**. Jangan centang port terbuka, tulis "status SDK tidak andal" di pengamatan butir 1, dan sejak itu centang
     port secara manual di setiap dialog (pakai *Abaikan status sambungan SDK* hanya untuk port yang sudah dipastikan
     terpasang).
   Isi **daya uji** (5–16 dBm, bawaan **15**; maks 16 = batas konduksi bawaan agent untuk antena 12 dBi agar ≤ ±26 dBm
   EIRP — 0.5.2-lab, dulu 20) → **Jalankan**.
5. Baca dialog hasil (status, `DITOLAK` beserta alasan, pemulihan setelan asal, lokasi berkas). **Catat pengamatan
   operator** (verdict + catatan + nama penguji) untuk butir itu.

### 5.3 Pengaman butir pemancar (1, 2, 3, 7; 5 bila set region; 8 bila port dicentang)

- **Region terbukti dulu (0.5.2-lab, B1 audit 18 Des).** Butir pemancar 1/2/3/7 (8 bila port dicentang) **ditolak sebelum
  inventory apa pun** bila region aktif yang dibaca dari SDK di awal butir ≠ region yang **terbukti 920–923 MHz** oleh butir 5
  di mode + sesi + boot ini (`region_check`). Bukti = butir 5 dengan *izinkan set region* + tag di depan antena pada kode
  **kandidat tercatat** (63; kode lain hanya dengan sakelar sadar + alasan ≥ 10 huruf, `region_code_override`): inventory
  **15 dtk** dan **cakupan cukup** — ≥ 30 bacaan berfrekuensi, ≥ 5 frekuensi berbeda, sebaran ≥ 1,0 MHz (ambang di
  `core/BenchRegion`, dicatat di `band_proof`) — **dan** semuanya 920–923 MHz → region **dibiarkan terpasang**
  (`region_proven`/`region_kept` = true, `restore.region.kept`). Cakupan kurang (`band_within_920_923` null, termasuk tanpa
  bacaan), ada frekuensi di luar pita (false) atau region tidak diterima → region asal dikembalikan, bukti lama dihapus,
  layar menampilkan **STOP** dengan angkanya (catat di KEPUTUSAN K-RFID-05). Ganti mode, sesi baru atau reboot membatalkan
  bukti (pola konfirmasi kabel). Bukti pita butir 5 sendiri = satu-satunya pancaran sebelum bukti (15 dtk, satu port, daya
  uji). Tidak ada sakelar pengecualian untuk butir lain. Mode SIMULASI memakai syarat yang sama (kode 63 = 48 bacaan di 6
  kanal → terbukti; kode lain dengan sakelar = di luar pita → STOP). Kesimpulan pita tetap keputusan tim (K-RFID-05).
- Tanpa port dicentang → **ditolak**. Status *terdeteksi* belum dikonfirmasi cocok dengan kabel di sesi ini →
  **ditolak** (`connect_state_confirmed`). Port yang tidak terdeteksi tersambung → **ditolak**, kecuali kotak *Abaikan status
  sambungan SDK* dicentang — hanya bila port itu sudah dipastikan terpasang antena/terminator dan status SDK terbukti
  keliru (keandalan `getAntennaConnectState()` di unit ini **belum terbukti**; catat di pengamatan butir 1).
- Di awal butir dicatat status asal: `connect_state`, `antennas_before`, `radio_at_start` (region + daya port
  terpilih) — juga satu baris logcat `asal butir n …` untuk pemulihan manual.
- **Hanya port terpilih yang aktif**: `setANT` lalu baca-balik wajib cocok (port terpilih aktif, 15 port lain mati);
  tidak cocok → ditolak. **Daya uji** diterapkan ke port terpilih lalu dibaca balik; baca-balik di atas isian atau tidak
  terbaca → **ditolak, tidak memancar**. Region & daya aktif dicatat di `radio_active`.
- Butir 3 & 7: **session 0 / target A** disetel + dibaca balik sebelum putaran (`gen2_before`/`gen2_after`); Gen2 asal
  juga dicatat di logcat (`asal gen2 butir n …`).
- Setelah `stopInventory()` (SDK selalu `true`) aplikasi menunggu **callback sunyi ≥ 1 dtk (maks 3 dtk)** di setiap
  putaran (`stop_to_quiet_ms`, `callbacks_in_round`, `callbacks_after_stop`). Sunyi hanya **membuktikan** berhenti bila
  putaran itu menerima callback; tanpa tag di medan sunyi juga terjadi saat RF masih menyala → `stop_confirmed` =
  *tidak terbukti*. Callback masih datang setelah 3 dtk → modul di-`free()` (RF mati) dan butir gagal.
- Penutupan butir: bila inventory pernah dimulai, modul **di-`free()` dulu (catu modul mati = RF mati)**
  (`rf_off_before_restore`), lalu `init()` ulang hanya untuk memulihkan (`reinit_for_restore`) — setelan asal (bisa 30 dBm,
  semua port aktif) tidak pernah ditulis saat RF mungkin menyala.
- Sesudah butir (juga bila gagal/ditolak) status antena, daya, Gen2 dan region asal **dikembalikan** + dibaca balik
  (`restore`, `restore_ok`) — kecuali region yang baru terbukti di butir 5 (dibiarkan; dibaca ulang sesudah `free()`+`init()`,
  `region_persisted_after_reinit`). `restore_ok=false` → periksa tanpa memancar (§5.7).
- Butir 4 dengan *terapkan profil* sengaja **tidak** dikembalikan (setelan profil ERP).

### 5.4 Urutan anjuran

| Langkah | Butir | Memancar? | Catatan |
|---|---|---|---|
| 1 | 9 Layanan bawaan | tidak | **WAJIB pertama setelah reboot**: setiap `init()` (butir lain, agent) ikut mematikan layanan bawaan. Hasil mencatat `bench_inits_since_boot` / `contaminated` |
| 2 | 5 Region & firmware | tidak, kecuali *izinkan set region* | jalankan dulu **tanpa** set: catat `region_before` & versi; lalu **dengan** izin + tag (bukti pita 15 dtk, satu port, daya uji; ≥ 30 bacaan, ≥ 5 frekuensi, sebaran ≥ 1,0 MHz, semua 920–923): terbukti → region dibiarkan; tidak terbukti → **STOP**, jangan lanjut butir pemancar |
| 3 | 6 Daya per port | tidak | **centang semua port yang ingin dicatat**; menyapu daya sampai **33 dBm** per port terpilih (tidak memancar) lalu mengembalikan nilai asal (`antennas[].original`) |
| 4 | 4 Gen2 / TagFocus / FastID | tidak | pertama kali **tanpa** *terapkan profil* |
| 5 | 1 Format `getAnt()` | ya | pemetaan port: pindahkan antena antar-port hanya saat butir berhenti, ulangi per port |
| 6 | 2 Format `getRssi()` | ya | |
| 7 | 3 count / phase / frekuensi / cap waktu | ya | |
| 8 | 8 GPI/GPO | hanya bila port dicentang | tanpa sensor/lampu: level idle & latensi saja; *uji GPO* hanya dengan meter + pull-up |
| 9 | 7 Laju callback | ya | < 20 tag di depan antena = **uji asap** (`representative=false`) |

Butir pemancar (langkah 5–9) hanya jalan pada region yang terbukti di langkah 2 (mode + sesi + boot yang sama); buktinya
adalah frekuensi terukur, bukan `accepted`.

### 5.5 Yang dicatat

| Butir | Yang dicatat aplikasi | Pengamatan operator |
|---|---|---|
| 1 Format `getAnt()` | port terpilih, string mentah + jumlah per string, hasil parse agent, status sambungan & antena sebelum/sesudah | port fisik ↔ string; 1-based? (`antenna_index_base`); status sambungan SDK sesuai kenyataan? |
| 2 Format `getRssi()` | locale, string mentah, jumlah N/A, desimal koma, rusak; min/maks **hanya dari bacaan sah** (tanpa bacaan sah = `null`, `no_reads`) | nilai selalu negatif dBm? |
| 3 `getCount()`, phase, frequency, timestamp | per putaran: count min/maks/rata-rata, phase & frekuensi min/maks/distinct, selisih jam callback − `getTimestamp()`; `timestamp_source` (jam Android saat parse SDK — **bukan jam reader**), `count_note` (SDK selalu 1) | jangan mencatat "waktu reader tersedia" di K-RFID-03 |
| 4 Gen2 / TagFocus / FastID | `getGen2` (14 field), TagFocus, FastID, RF link, FastInventory, region — sebelum & sesudah `free()/init()`; opsi terapkan profil + baca-balik | jalankan sebelum & sesudah aplikasi demo vendor |
| 5 Region & firmware | `getVersion`, `getHardwareVersion`, `region_before`; opsi: set kode isian (kandidat tercatat 63; lain hanya dengan sakelar + alasan) → baca-balik → inventory 15 dtk di SATU port (port terkecil yang dicentang) dengan frequency point → `band` (min/maks/distinct MHz), `band_proof` (bacaan berfrekuensi, frekuensi berbeda, min/maks, daftar, di luar pita, kekurangan, ambang), `band_within_920_923` (vonis cakupan) → terbukti: region dibiarkan (`region_proven`, `region_kept`, `region_proven_code`, `region_proof_scope`); tidak terbukti: region asal dikembalikan + `region_message` STOP. Region asal tak terbaca (< 0) → set dilewati | frekuensi seluruhnya 920–923 MHz? (`null` = tanpa bacaan, belum bukti) |
| 6 Daya per port | hanya port terpilih yang daya asalnya terbaca: set 5/10/15/16/20/25/26/30/33 → baca-balik; nilai asal dikembalikan di `restore` (juga bila gagal di tengah); port tak terbaca di `skipped` | langkah & batas nyata |
| 7 Laju callback | `tags_present`, `representative`; 3 × 10 dtk: callback kosong / SQLite per bacaan / antrean 0.5 → bacaan/s, unik, terbuang, lama INSERT, jeda sunyi per putaran | jumlah & posisi tag |
| 8 GPI/GPO | level idle GPI1–4, latensi `inputStatus()` p50/p95/maks (inventory mati; menyala hanya bila port dicentang), tepi 15 dtk; opsi siklus GPO 1–4 | terminal ↔ GPI/GPO, lampu yang menyala, level saat sinar terhalang |
| 9 Layanan bawaan | properti, paket, port 9160/9260/8080 sebelum, sesaat, 1 dtk & 5 dtk sesudah `init()`, lama `init()`, `connect_status`/`power_on` SDK, boot id & jumlah `init()` uji meja sejak boot; `contaminated` = `null` (tidak diketahui) bila identitas boot hanya dari jam dinding | perilaku setelah reboot |

Status hasil: `butuh_pengamatan_operator` / `selesai_otomatis` / `ditolak` (pengaman; tidak memancar) / `gagal`.

### 5.6 Mengambil hasil

- **Di layar:** menu **Lihat hasil terakhir** (30 baris terbaru, hasil & catatan) — tetap ada walau dialog hasil
  terlewat.
- **Berkas otomatis per sesi** (ditulis ulang setiap selesai butir/catatan):
  `/sdcard/Android/data/id.kubusteknologi.kn.u300.agent/files/bench/KN-U300-uji-meja-<run>.json` (mode simulasi:
  `KN-U300-uji-meja-SIMULASI-<run>.json`). Ambil semuanya:
  `adb pull /sdcard/Android/data/id.kubusteknologi.kn.u300.agent/files/bench/ .`
- **Ekspor seluruh hasil uji meja (JSON)** menulis `KN-U300-uji-meja-semua.json` di folder yang sama, lalu membuka
  pemilih berkas Android bila tersedia (bila tidak, aplikasi menyebut jalur `adb pull`; tidak crash).
- **Logcat:** satu baris per butir, plus nilai asal sebelum diubah dan hasil pemulihan: `adb logcat -s KNBench`.
- **Sesi** (`run`) bertahan sampai **Mulai sesi uji meja baru**; hasil & catatan satu sesi memakai id yang sama.
- Cadangan (APK debug): `adb exec-out run-as id.kubusteknologi.kn.u300.agent cat databases/production-v1.db > prod.db`
  (salin juga `-wal` dan `-shm`), lalu `sqlite3 prod.db "SELECT body FROM bench ORDER BY id"`.

Lampirkan berkas sesi + catatan operator ke keputusan K-RFID-03 (hasil = bahan keputusan tim, bukan kelulusan otomatis).

### 5.7 Bila macet atau ada masalah

- Dialog progres menampilkan detik berjalan; lebih dari 45 dtk tanpa kemajuan → `adb shell am force-stop
  id.kubusteknologi.kn.u300.agent`.
- Memeriksa setelan sesudah force-stop atau `restore_ok=false` **tanpa memancar**: buka dialog butir 1 atau 6 (menampilkan
  *daya saat ini* per port dan status antena) lalu **Batal**; region dibaca butir 5 **tanpa** set. Bandingkan dengan
  logcat `asal butir n …` / `asal gen2 butir n …` (`adb logcat -s KNBench`). Aplikasi ini tidak punya tombol "set manual";
  pulihkan dengan aplikasi demo vendor. **Jangan** memakai butir 6 sebagai alat periksa: butir itu menyapu daya port
  terpilih sampai 33 dBm (tidak memancar) dan "mengembalikan" ke nilai yang sedang terpasang.
- Catatan operator berupa teks bebas: tanpa keyboard, klik isian lalu `adb shell input text "teks%scatatan"`
  (`%s` = spasi).
- `init() gagal` → modul dipegang layanan bawaan: §4 dan butir 9.

Mode simulasi menghasilkan data bertanda `SIMULASI` hanya untuk mencoba alur layar & ekspor (port 1 = tersambung,
port lain tidak — pengaman port tetap diuji).

## 6. Matriks penerimaan

Semua baris **BELUM DIJALANKAN di Android/perangkat nyata**. Isi tanggal, perangkat, hasil, bukti log/ekspor, penanggung jawab.

| ID | Skenario | Hasil yang harus dibuktikan |
|---|---|---|
| U01–U04 | Instal; PIN salah 5×; layanan tetap aktif; reboot + autostart | tanpa crash; PIN terkunci; tidak memberi izin lama |
| U05 | SDK init gagal / layanan bawaan aktif | radio tidak ready; pesan jelas; tidak ada hijau |
| U06 | Setelan radio tidak cocok (region/daya/Gen2/TagFocus) | capture tidak dimulai; laporan per butir |
| U07 | Antena benar/salah/format "ANT1"/"01" | port dipetakan benar; antena di luar peta dikarantina ERP, capture tetap jalan |
| U08–U10 | EPC berulang; EPC sama di lintasan baru; EPC rusak | count ringkasan benar; summary baru per lintasan; EPC mentah tetap terkirim |
| U11–U16 | ACK parsial; timeout; non-durable; karantina; 413; 429 | sama dengan 0.4 (ID tetap, backoff); 413 dipecah adaptif |
| U17 | AUTH_REQUIRED/AUTH_INVALID | blokir transport, antrean utuh |
| U18 | ADMIN_DISABLED / CONFIG_REQUIRED / 403 proxy | polling lambat, pulih sendiri tanpa ke lokasi |
| U19–U21 | Offline sebelum/di tengah lintasan; restart saat OPEN | backfill tanpa hijau; kehilangan izin; ABORTED tidak lengkap |
| U22–U27 | Keputusan salah konteks/basi/REVIEW/RED/acknowledge | hijau hanya keputusan valid; kuning untuk REVIEW; merah sampai diakui |
| U28 | **Lewat normal** A↓ B↓ A↑ B↑ | `BEAM_A`/`EXITED`, `pre_buffer` memuat label depan, latensi lampu ≤ 3 s setelah B↑ (M10) |
| U29 | **Mundur** sebelum/sesudah B | `ABORTED`/`REVERSED`, tanpa transaksi; kuning bila ada roll dokumen |
| U30 | **Muatan kecil** 1–3 roll (A bebas sebelum B) | satu lintasan `EXITED` |
| U31 | **Orang / forklift kosong** | CANCELLED, tanpa alarm |
| U32 | **Dua muatan rapat** | digabung → kuning; tidak merah palsu |
| U33 | **Stacker berhenti di gate** | TIMEOUT → kuning |
| U34 | **Photo-eye dicabut / sinar macet / B sebelum A** | cadangan RF, laporan kesehatan, pulih setelah 2 lintasan sah |
| U35 | **Tag rak / tag diam** | daftar latar; tidak membuka/memperpanjang lintasan; `in_background=true` |
| U36 | **Logam memantulkan sinyal ke rak** (stacker lewat) | tag rak tetap latar/lemah; terburuk kuning, bukan merah |
| U37 | **Trip parsial** dokumen (K-RFID-10) | hijau tiap trip; sisa dinilai saat dokumen ditutup |
| U38 | Locale perangkat Bahasa Indonesia | RSSI terbaca (`rssi_missing` ≈ 0) |
| U39 | Beban 100 roll × 3 antena, session 0 | `dropped_reads` = 0, antrean habis dalam satu siklus multi-batch, keputusan segar |
| U40 | Jam Android dimajukan/dimundurkan | tidak memperpanjang hijau/kuning |
| U41 | Indikator 4 GPO + buzzer, power loss, GPO error | fisik sesuai; fail-safe dibuktikan, bukan diasumsikan |
| U42 | Soak 24 jam | tanpa ANR; suhu; DB & antrean terukur |

## 7. Titik selesai menuju produksi

Release produksi baru dapat disetujui setelah: uji meja K-RFID-03 diputuskan; seluruh kasus wajib lulus; parameter
lintasan terkalibrasi (`calibration_status: calibrated`); profil/wiring dicatat; SOP lintasan disepakati (K-RFID-06);
target M1–M11 diputuskan (K-RFID-08); signing produksi; backup/recovery, monitoring dan retensi diputuskan; bukti uji
ditandatangani tim. Build atau simulasi yang lulus bukan bukti perangkat siap.
