# Uji meja & uji lab reader U300 dengan ERP lokal (runbook)

Berlaku untuk aplikasi **KN U300 Agent 0.5.2-lab** (build debug dari sumber, `middleware/u300-agent/`) dan ERP lokal
(`docker-compose.dev.yml`). Disusun 10 Des 2026 setelah audit pra-perangkat (rencana
`docs/superpowers/plans/2026-12-10-kesiapan-u300.md`); diperbarui 18 Des 2026 sesudah audit kesiapan ulang (B1 urutan &
titik henti region, K1–K12). Keputusan yang mengikat: `docs/rfid/KEPUTUSAN_GATE_RFID.md`.

Dua tahap, jangan dibalik:
1. **Uji meja K-RFID-03** — membuktikan SDK di unit ini (nomor antena, RSSI, daya per port, region, laju baca, GPIO,
   layanan bawaan). Tanpa ERP.
2. **Uji lab ERP** — U300 → ERP lokal di laptop: lintasan, keputusan hijau/kuning/merah, antrean periksa.

Semua perintah laptop di bawah dijalankan di **PowerShell** (kecuali disebut Git Bash) dari **folder checkout yang kodenya
akan diuji** — cabang/worktree yang akan dideploy, bukan sembarang checkout. `docker-compose.dev.yml` me-mount folder
tempat `docker compose` dijalankan (`.:/app`), jadi backend dan skrip lab memakai kode folder itu; semua checkout memakai
DB dev yang sama (`name: kn-dev`). Build APK (§2) juga dari folder yang sama. Cek dulu: `git branch --show-current` dan
`git log -1 --oneline`. Variabel `$adb`, `KN`, `$U`, `$D` hanya berlaku di jendela PowerShell tempat dibuat — jendela
baru: jalankan lagi barisnya.

## 0. Yang disiapkan

| Barang | Catatan |
|---|---|
| U300 + adaptor 24 V | Soket DC bulat di panel belakang (kedua dari kanan). |
| Antena + kabel (konektor RP-TNC) | Minimal 1. Catat port mana yang tersambung. Aplikasi hanya memancar di port yang dicentang & dikonfirmasi. |
| Monitor HDMI + mouse USB | U300 tidak punya layar sentuh. PIN diketik lewat papan angka di layar. Keyboard USB di port USB kedua memudahkan (opsional). |
| 2 tag RFID | EPC 24 hex (96-bit). **Semua label RFID lain** (label hasil uji printer CP30EN, label uji C5, roll bertag) disimpan di kotak logam atau di ruang lain selama uji — U300 ikut membacanya: uji meja kotor, dan di uji lab ERP jadi merah (`WRONG_WAREHOUSE`/`NO_DOCUMENT`/`UNKNOWN_EPC`) + gate uji terkunci. |
| Laptop | Docker (ERP lokal) + adb. **Pakai satu adb saja**: `$adb="C:\Users\abc\android-build\sdk\platform-tools\adb.exe"` lalu `& $adb …`. Jangan bergantian dengan `adb` lain di PATH (beda versi → server adb saling membunuh → sambungan & `adb reverse` putus diam-diam). |

**Jangan:** menyambung apa pun ke terminal hijau (GPIO, maks 12 V / 50 mA) sebelum ada wiring photo-eye/relay;
melepas/memasang kabel antena saat uji berjalan; berdiri < 1 m di depan muka antena saat butir pemancar berjalan;
membuka aplikasi demo vendor saat uji meja/layanan berjalan, atau **sebelum memeriksa daya per port** (dialog butir 1
atau 6 menampilkan *daya saat ini*, lalu Batal — aplikasi yang mati di tengah butir 6 bisa meninggalkan daya sampai
33 dBm dan aplikasi vendor mewarisinya; > 16 dBm → turunkan dulu di aplikasi vendor sebelum memulai inventory di sana).

## 1. Sambungan laptop ↔ U300 (adb)

Pilih satu:
- **A. WiFi lewat hotspot laptop (disarankan, tanpa kabel).** WiFi kantor memblokir komunikasi antarperangkat
  (10 Des terbukti: alamat U300 tidak terjangkau). Laptop: *Settings → Network & internet → Mobile hotspot → On*.
  U300: *Settings → Network & internet → Wi-Fi* → sambung ke hotspot laptop. U300: *System → Developer options →
  Wireless debugging* → *Pair device with pairing code* → IP:port + kode 6 angka. Laptop:
  ```powershell
  & $adb pair <ip>:<port-pairing> <kode>
  & $adb connect <ip>:<port-utama>      # port utama tampil di halaman Wireless debugging (beda dari port pairing)
  & $adb devices
  ```
- **B. Kabel LAN langsung.** Tidak ada DHCP di kabel langsung: beri IP statis jaringan lokal di kedua sisi (mis. laptop
  `192.168.50.1/24`, U300 `192.168.50.2/24` di *Settings → Network & internet → Ethernet*), atau Windows ICS
  (laptop `192.168.137.1`). Debugging nirkabel Android 11 biasanya hanya aktif di WiFi; bila U300 punya "ADB over
  network" pakai `& $adb connect 192.168.50.2:5555`. Bila tidak ada, pasang aplikasi lewat flashdisk (C) dan jalur ERP
  memakai alternatif §4.2.
- **C. Flashdisk.** Salin `app-debug.apk` ke flashdisk → colok ke USB U300 → buka dengan pengelola berkas → pasang.
  Tanpa adb, hasil uji diambil lewat *Ekspor* ke flashdisk.

Developer options: *About device* → klik **Build number** 7–10× cepat.

**Sambung ulang** (setiap reboot U300, ganti WiFi/hotspot, atau `& $adb devices` kosong): buka lagi *Wireless debugging*
di U300 (port utama berganti; pairing tidak perlu diulang) → `& $adb connect <ip>:<port-utama-baru>` → bila uji lab ERP:
`& $adb reverse tcp:8001 tcp:8001` → `& $adb reverse --list`.

## 2. Bangun & pasang aplikasi

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File middleware\u300-agent\build-debug.ps1 -ToolRoot C:\Users\abc\android-build -Offline
& $adb install -r middleware\u300-agent\app\build\outputs\apk\debug\app-debug.apk
& $adb shell getprop ro.product.model; & $adb shell getprop ro.build.fingerprint; & $adb shell getprop sys.uhf.service.enable
& $adb shell pm list packages | findstr /i cw
```
Catat hasilnya (model, firmware, status layanan UHF bawaan, paket `cn.cw.uhf.tcpserver`). Buka **KN U300 Agent · LAB**.
Tindakan pertama meminta pembuatan PIN pemeliharaan 6–12 angka — **pemilik yang membuat dan menyimpan PIN**.
Setelah PIN benar ada sesi pemeliharaan (bawaan 5 menit sejak tindakan terakhir; *Ubah PIN* selalu minta PIN lama).
Di *Konfigurasi & provisioning* biarkan **Mulai otomatis setelah reboot tidak dicentang** selama uji meja/lab (bila
dicentang, layanan agent jalan saat boot dan mengotori butir 9).

## 3. Uji meja K-RFID-03

Layanan agent **berhenti** selama uji meja. Menu: **Uji meja K-RFID-03 (mode diagnostik)**.

1. Ganti mode ke **PERANGKAT** (baris *Mode: …* paling atas di menu uji meja; konfirmasi; tidak memanggil SDK). Judul
   dialog selalu menampilkan **PERANGKAT** atau **SIMULASI** besar — data SIMULASI bukan bukti. *Mulai sesi baru* membuat
   sesi (run id) baru; hasil lama tetap tersimpan.
2. **Reboot U300** → buka aplikasi → jalankan **butir 9 paling dulu** (layanan UHF bawaan; setiap `init()` SDK mematikan
   layanan itu, jadi butir 9 hanya bersih bila pertama setelah boot — hasil menandai `contaminated`). Sesudah reboot,
   sambung ulang adb (§1).
3. Urutan anjuran (tertulis di menu): **9 → 5 baca saja → 5 dengan izin + tag → 6 → 4 → 1 → 2 → 3 → 8 → 7**.
   - **5 baca saja** (tanpa centang "izinkan set region"; tidak memancar): catat `region_before` (= region pabrik), versi
     firmware & hardware.
   - **5 dengan izin + tag** — satu tag tepat di depan antena port terkecil yang dicentang, kode region **63** (bawaan
     isian). Isian kode hanya menerima **kandidat tercatat** (sekarang: 63); kode lain ditolak (tidak memancar) kecuali
     dicentang *Kode di luar daftar kandidat* + alasan ≥ 10 huruf (tercatat di hasil `region_code_override`) — keputusan
     tim, bukan coba-coba: salah ketik (2 = China2, 8 = FCC) memancar di luar pita. Ini **satu-satunya pancaran sebelum
     region terbukti**: **15 dtk**, satu port, daya uji. Aplikasi menyetel region, membaca balik, lalu mencatat
     **frekuensi nyata (MHz)** setiap bacaan — bukti pita ada di situ, bukan di `accepted`.
     - **Terbukti hanya bila cakupan cukup**: ≥ 30 bacaan berfrekuensi, ≥ 5 frekuensi berbeda, sebaran maks − min
       ≥ 1,0 MHz, **dan** semuanya 920–923 MHz (ambang di `core/BenchRegion.java`, dicatat di hasil `band_proof.thresholds`).
       Layar: *"Region 63 terbukti 920–923 MHz dan dibiarkan terpasang (N bacaan berfrekuensi, D frekuensi berbeda,
       min–maks MHz; …)"*. Region **tetap terpasang** ke kode itu sesudahnya (tidak dikembalikan ke region pabrik) dan
       tercatat terbukti untuk **mode + sesi + boot ini**. Butir pemancar berikutnya hanya jalan selama region aktif = kode
       itu; `profil-lab --region` (§4.1) memakai kode yang sama.
     - **Tidak terbukti** — cakupan kurang (`band_within_920_923: null`, termasuk tanpa bacaan; layar menyebut kekurangannya),
       ada frekuensi di luar 920–923 (`false`; layar menyebut frekuensinya), atau region tidak diterima → region asal
       dikembalikan, layar: *"Pita belum terbukti / di luar 920–923 MHz — STOP …"*. **STOP**: jangan jalankan butir
       1/2/3/7/8, jangan `profil-lab`. Cakupan kurang: pastikan tag tepat di depan antena (± 30 cm, tidak tertutup logam) lalu
       ulangi butir 5 dengan izin; bila jumlah frekuensi berbeda tetap < 5 walau bacaan banyak, firmware mungkin memakai
       tabel kanal lebih sempit — catat dan putuskan bersama tim (ambang hanya diubah di kode dengan alasan). Di luar pita:
       catat region pabrik, kode yang dicoba, dan `band_proof` (bacaan, frekuensi berbeda, min/maks, daftar, di luar pita) di
       `KEPUTUSAN_GATE_RFID.md` K-RFID-05, lalu tanya pemilik/PT Kubus (kode region lain, atau setel lewat aplikasi demo
       vendor = keputusan teknis yang dicatat di KEPUTUSAN). Butir 5 dengan izin yang tidak terbukti juga **menghapus**
       bukti sebelumnya.
     - **Kesimpulan pita = keputusan tim**, bukan kelulusan otomatis: walau layar *terbukti*, catat di K-RFID-05 — kode
       region, `band_proof.reads_with_frequency`, `distinct`, `min_mhz`–`max_mhz`, `frequencies_mhz`, nama penguji, berkas
       hasil — **sebelum §4**.
   - Butir pemancar tanpa bukti di mode + sesi + boot ini **ditolak sebelum memancar** (pesan menyuruh menjalankan butir 5
     dengan izin + tag). Tidak ada sakelar pengecualian. **Ganti mode, *Mulai sesi baru*, atau reboot U300 membatalkan
     bukti** (walau region 63 mungkin masih terpasang) → jalankan lagi butir 5 dengan izin + tag (sesudah reboot: butir 9
     dulu). Mode SIMULASI memakai syarat yang sama (kode 63 = terbukti; kode lain hanya dengan sakelar + alasan = STOP).
4. Di dialog setiap butir pemancar: daftar port + status "antena terdeteksi / TIDAK terdeteksi" dari SDK. Status SDK
   **belum terbukti** di unit ini: cocokkan dengan kabel nyata, lalu centang **konfirmasi pencocokan kabel** (berlaku hanya
   untuk mode + sesi + boot ini). Centang **hanya port yang berantena**. Setelah memindahkan antena (pemetaan port butir 1):
   *Batalkan konfirmasi kabel* lalu cocokkan ulang. Dialog juga menampilkan status bukti region sesi ini.
5. **Daya uji** bawaan **15 dBm**, isian **5–16** — dengan antena 12 dBi **maks 16 dBm** (±26 dBm EIRP; 16 = batas daya
   konduksi bawaan agent, isian di atasnya ditolak). Aplikasi menyetel daya port terpilih, membaca balik, dan menolak
   memancar bila baca-balik di atas isian. Setelan asal (antena, daya, Gen2, region) dipulihkan sesudah butir — RF
   dimatikan (`free`) dulu sebelum pemulihan — kecuali region yang baru terbukti di butir 5 (dibiarkan, lihat langkah 3).
6. Catatan per butir (1 antena, 2 tag):
   - **5 Region:** lihat langkah 3 (baca saja dulu, lalu dengan izin + tag 15 dtk; STOP bila tidak terbukti; kesimpulan
     dicatat di K-RFID-05).
   - **6 Daya:** tidak memancar; menyapu 5…33 dBm per port lalu memulihkan. Catat batas & langkah nyata.
   - **4 Gen2:** tanpa "terapkan profil" (belum ada profil ERP). Catat apakah TagFocus/FastID terbaca 0/1.
   - **1/2/3:** pemetaan port, keandalan status "antena terdeteksi", format RSSI/antena/fase/frekuensi. Catat rentang RSSI
     2 tag pada 15 dBm (dipakai untuk `--rssi-kuat` §4.1) dan **EPC kedua tag yang terbaca di butir 2/3** (dipakai `sj --epc`
     §4.1). Cap waktu SDK = jam Android saat parse (bukan jam reader); `count` SDK selalu 1.
   - **8 GPIO:** tanpa sensor hanya level idle & latensi berarti; biarkan "uji GPO" tidak dicentang.
   - **7 Laju:** isi "jumlah tag di depan antena" (2) → hasil ditandai **tidak representatif** (perlu ≥ 20 tag; ulangi saat
     tag tersedia). Session diset 0 lalu dipulihkan.
7. **Hasil:** tiap butir tersimpan; *Lihat hasil terakhir* di menu. Dialog hasil menyebut path berkasnya (*Berkas hasil*).
   Ambil semuanya:
   ```powershell
   & $adb pull /sdcard/Android/data/id.kubusteknologi.kn.u300.agent/files/bench .\hasil-uji-meja-u300
   & $adb logcat -d -s KNBench | Out-File -Encoding utf8 .\hasil-uji-meja-u300\knbench.log
   ```
8. Bila layar macet di "Uji meja berjalan…" (> 45 dtk muncul petunjuk): `& $adb shell am force-stop
   id.kubusteknologi.kn.u300.agent`, lalu buka dialog butir 1 atau 6 (baca daya per port, tidak memancar) untuk memastikan
   setelan asal; nilai asal juga tercatat di logcat `KNBench` sebelum diubah. **Sebelum membuka aplikasi demo vendor**
   (untuk memulihkan atau membandingkan) selalu periksa dulu daya per port dengan cara itu: aplikasi yang mati di tengah
   butir 6 bisa meninggalkan daya sampai 33 dBm, dan aplikasi vendor mewarisinya.

Kesimpulan K-RFID-03 (RSSI per bacaan ada?, satuan, basis nomor antena, keandalan status antena, batas daya, region,
layanan bawaan) = keputusan tim, dicatat di `KEPUTUSAN_GATE_RFID.md` dengan berkas hasil sebagai lampiran. Hasil butir 9,
1 dan 4 menentukan opsi `--layanan-bawaan`, `--cek-antena`, `--tag-focus/--fast-id` di §4.1; hasil butir 5 menentukan
`--region` (hanya kode yang terbukti 920–923 MHz — belum terbukti = §4 tidak dijalankan).

## 4. Uji lab ERP

### 4.1 ERP lokal & data uji
Syarat: butir 5 uji meja sudah **membuktikan** kode region 920–923 MHz (§3 langkah 3) **dan** kesimpulan pita tim
(jumlah bacaan, frekuensi berbeda, min–maks) sudah dicatat di `KEPUTUSAN_GATE_RFID.md` K-RFID-05; belum = STOP, jangan
lanjut §4. PowerShell (folder checkout yang diuji, lihat atas):
```powershell
docker compose -f docker-compose.dev.yml up -d
function KN { docker compose -f docker-compose.dev.yml exec backend python @args }
$U="/app/scripts/uji_seketika"; $D="/app/.work/lab_u300/data.json"   # di laptop: .work\lab_u300\data.json (rahasia, tidak di-commit)
```
(Git Bash: jalankan `export MSYS_NO_PATHCONV=1` dulu — tanpa itu `/app/...` diubah menjadi path Windows dan perintah gagal.)

1. **EPC tag = EPC yang terbaca di uji meja butir 2/3** (string mentah di hasil butir itu), bukan catatan lama — sejak 9 Des
   C5 bisa menulis ulang EPC tag. **2 EPC tag nyata tidak boleh terdaftar dua kali**: bila `sj --epc` menolak karena EPC
   pernah terbit di data uji C5 (`UJI_HH`, SO-UJI-HH-01), jalankan `KN $U/seed_cekmuat_uji.py clean` dulu (data uji C5
   bisa dibuat lagi dengan `seed`); pesan tolaknya menyebut sumber EPC itu.
2. `KN $U/rfid_data_uji.py siapkan --data $D` → gudang + perangkat gate uji + device key (di berkas data). Gudang uji
   ditempatkan di situs **Rancamalang** yang dicari per nama (id situs acak tiap seed); situs tidak ada → pulihkan data
   acuan dulu (`bash scripts/dev_restore_demo.sh`). Roll uji memakai produk kain reguler (meter/yard; bukan BS kiloan/greige).
3. `KN $U/rfid_data_uji.py sj --data $D --epc <EPC1> --epc <EPC2>` → SJ uji berisi 2 roll ber-tag nyata.
   Ingin menguji **merah tag tak terdaftar** dengan hanya 2 tag: daftarkan satu saja (`--epc <EPC1>`); tag kedua menjadi
   "tak terdaftar".
4. `KN $U/rfid_data_uji.py profil-lab --data $D --antena 1 --daya 15 --region 63 --grup 1 --review-rf true`
   - `--region` = kode yang **terbukti** di butir 5 (bawaan 63) — jangan kode lain.
   - **Daftar berkoma wajib dikutip di PowerShell**: `--antena "1,2"`, `--daya "15,15"`. Tanpa kutip PowerShell memecah
     `1,2` menjadi dua argumen → skrip berhenti `unrecognized arguments: 2` (tidak menulis apa pun).
   - `--antena` = port yang **benar-benar** berantena (mis. `"1,2"`); agent menolak start bila port profil tidak terdeteksi
     berantena (`--cek-antena block`, bawaan). Bila butir 1 membuktikan status SDK tidak andal: `--cek-antena warn
     --alasan-cek-antena "<alasan>"` (keputusan sadar).
   - **`--alasan "<≥ 10 huruf>"`** (aturan radio pemilik, sama dengan form ERP; tercatat di riwayat & audit): wajib bila
     profil memicu peringatan — daya > 16 dBm, region selain 63, batas daya berubah/naik, photo-eye/sensor berubah
     (mis. menimpa profil ber-photo-eye dari form ERP atau `run_erp_local_v2.py`), `apply` berubah. Tanpa itu skrip
     berhenti `REASON_REQUIRED`. `--alasan-cek-antena` hanya menjelaskan cek antena, bukan peringatan lain.
   - `--review-rf true` (bawaan) → tanpa photo-eye semua lintasan **kuning** (`RF_FALLBACK`); `false` → **hijau** — hanya
     untuk menguji jalur hijau di lab, jangan dibawa ke pemakaian nyata.
   - Daya di atas batas konduksi (bawaan 16 dBm, ±15–16 dBm untuk antena 12 dBi) ditolak ERP dan agent. Dengan antena
     12 dBi **maks 16 dBm**. Antena lain/batas lain: `--batas-daya <dBm>` (0–33) — keputusan sadar, catat alasannya.
   - `--rssi-kuat <dBm>` (bawaan −65): bila RSSI 2 tag di butir 2 lebih lemah dari −65, lintasan tidak pernah terbuka —
     turunkan sesuai hasil butir 2.
   - `--layanan-bawaan block|block_after_init|warn` (bawaan `block`): bila butir 9 menunjukkan layanan UHF bawaan menyala
     setelah boot dan `init()` menutupnya, pakai `block_after_init`.
   - `--tag-focus`/`--fast-id true|false`: bawaan tidak disentuh. Lihat butir 4: bila TagFocus/FastID terbaca **1**
     (mis. pernah dinyalakan aplikasi demo vendor — FastID membuat bacaan membawa TID sehingga EPC tidak cocok), pakai
     `--tag-focus false --fast-id false`. Bila terbaca −1 (tidak didukung), biarkan bawaan.
   - **Wajib sebelum** U300 diprovision ke perangkat ini. Ubah apa pun = `profil-lab` lagi (versi baru, identitas tetap).
   - Urutan tolak `profil-lab`: pelanggaran aturan radio (tabel di bawah, 400 berkode aslinya) dilaporkan **lebih dulu**;
     `REASON_REQUIRED` baru muncul bila profil bebas pelanggaran.

**Kontrak `PUT /api/rfid/v2/ops/devices/{device_id}/config` mentah** (skrip/teknisi tanpa layar; izin
`rfid_device.configure`). Layar ERP memakai `POST …/radio` (pratinjau dulu); jalur mentah menegakkan aturan yang sama.

| Bagian | Aturan |
|---|---|
| Badan | Profil DeviceConfig mentah (ber-`schema_version`, seperti dulu) **atau** pembungkus `{"config": {…profil…}, "reason": "…"}`. Hanya pembungkus yang bisa membawa alasan. |
| Alasan | Wajib ≥ 10 huruf (maks 500, tercatat di riwayat versi & `audit_logs`) bila profil memicu peringatan: daya > 16 dBm, region selain 63, batas daya berubah/naik, `warn`, photo-eye/sensor/`apply` berubah. Kurang → **400 `REASON_REQUIRED`**. Profil mentah tanpa pembungkus = tanpa alasan → profil berperingatan selalu ditolak. |
| Region | Harus ada di tabel kode SDK reader (`rfid_v2_radio.REGIONS`; terbukti hanya 63). Di luar tabel → **400 `REGION_UNKNOWN`** (alasan tidak menolong). |
| Daya | Port > 30 dBm (plafon pemilik) → **400 `POWER_ABOVE_OWNER_MAX`** (alasan tidak menolong). 16 < dBm ≤ 30 = peringatan → alasan wajib. |
| Versi | Terbit hanya bila versi aktif perangkat masih sama dengan saat dibaca. Berganti di tengah jalan (layar/skrip lain terbit lebih dulu) → **409 `CONFIG_CHANGED`** — muat ulang versi aktif, ulangi. |
| Pemeriksaan lain | Galat pemeriksaan terbit lama (skema, gudang, identitas) tetap 400 seperti sebelumnya dan diperiksa lebih dulu. |

### 4.2 Sambung U300 ke ERP
Jalur disarankan: **`adb reverse`** lewat sambungan adb §1 — U300 memanggil `http://127.0.0.1:8001`, diteruskan ke ERP
laptop. Tanpa ubah firewall/compose. Hilang setiap sambungan adb putus → ulangi (§1 *Sambung ulang*).
```powershell
& $adb reverse tcp:8001 tcp:8001; & $adb reverse --list
```
Di U300: **Konfigurasi & provisioning** (layanan harus berhenti) → matikan *Mode simulasi* → isi:
- *Origin ERP*: `http://127.0.0.1:8001` (build debug menerima HTTP hanya ke 127.0.0.1/jaringan lokal; build release
  tetap HTTPS);
- *Logical gate ID*: `G1` (dicetak `profil-lab`);
- *Device key*: nilai `device.key` di `.work\lab_u300\data.json` (laptop). Isian key tersamar dan panjang (47 karakter):
  jangan diketik dengan mouse — klik isiannya di U300, lalu dari laptop `& $adb shell input text <key>` (key hanya berisi
  huruf, angka dan `_`). Cara yang sama untuk origin.

→ Simpan → **Mulai layanan**.

Alternatif lewat kabel LAN tanpa adb: origin `http://<IP laptop>:18001`, butuh port backend terbuka ke LAN (override
compose tak di-commit `0.0.0.0:18001:8001` + aturan firewall masuk profil Private) — keputusan pemilik karena mengubah
setelan sistem.

Cek di ERP (`http://localhost:3000`, admin): *Monitor Gerbang* → pilih gudang **Uji DS RFID … (UJI_DS_RFID)** dan gate
**UJI-DS-RFID-OUT-…** → tab **Operasional Gate** → kartu **Kesehatan reader**: telemetry ≤ 30 dtk, radio `ready`.
Di U300: bila port profil tidak terdeteksi antena → layanan menolak start (pesan menyebut port); bila modul UHF diambil
aplikasi lain → fault "Modul UHF dilepas…", tutup aplikasi lain lalu *Lanjutkan capture*.

### 4.3 Lintasan
- Simpan tag di kotak logam/aluminium foil atau > beberapa meter dari antena di antara lintasan (tag diam di medan
  antena = lintasan terbuka 30 dtk → kuning `PASSAGE_TIMEOUT` berulang).
- Bawa tag melewati antena ±1–2 dtk, jauhkan lagi, tunggu ≥ 3 dtk.
- Harapan: kuning `RF_FALLBACK` (bawaan) atau hijau (`--review-rf false`); riwayat berisi INFO `GATE_NOT_PAIRED`/
  `HANDHELD_MODE` (gudang uji = bukti saja, stok tidak berubah).
- Ulang tag sama < 120 dtk → kuning `PREVIOUS_PASSAGE_RECENT`; > 120 dtk → **merah `REPLAY_EXIT` + gate terkunci**.
  Reset: `KN $U/rfid_data_uji.py reset --data $D [--oleh <email>]` (lepas klaim + buka kunci, beralasan, teraudit).
- Merah sengaja: tag tak terdaftar (lihat §4.1 langkah 3) bersinyal kuat → `UNKNOWN_EPC` + kunci → *Monitor Gerbang ›
  Antrean periksa*.

### 4.4 Selesai
1. Tunggu antrean U300 terkirim semua (status antrean 0) **dengan layanan masih berjalan dan tersambung** — tunggu ±30 dtk
   lagi supaya telemetry terakhir ke ERP juga melaporkan 0 — lalu **Hentikan layanan**.
2. `KN $U/rfid_data_uji.py bersihkan --data $D` lalu `KN $U/rfid_data_uji.py jejak --data $D` (sisa wajar: `audit_logs`).
   `siapkan` berikutnya memakai ulang identitas lab yang sama (U300 tidak perlu provision ulang).
   `bersihkan` **menolak** bila telemetry terakhir perangkat lab melaporkan antrean > 0 (jumlah event/byte ditampilkan):
   profil yang dihapus saat antrean belum habis membuat agent buntu (§5). Mulai lagi layanan, tunggu antrean 0, ulangi.
   Layar U300 sudah 0 tetapi telemetry belum terbarui → `bersihkan --data $D --paksa` (tercatat di berkas `.selesai-*`).
3. `& $adb reverse --remove tcp:8001`. Bila perlu uji C5 lagi: `KN $U/seed_cekmuat_uji.py seed`.

## 5. Gangguan

| Gejala | Tindakan |
|---|---|
| ERP "belum tersambung" / telemetry berhenti di kartu Kesehatan reader | `& $adb devices` → bila kosong: sambung ulang (§1) → `& $adb reverse tcp:8001 tcp:8001`; cek ERP hidup (`http://127.0.0.1:8001/api/` di laptop). Antrean U300 aman, terkirim sendiri setelah tersambung. |
| Status "Layanan masih berhenti…" tidak hilang > 30 dtk | thread lama tertahan di SDK → `& $adb shell am force-stop id.kubusteknologi.kn.u300.agent` atau reboot U300 |
| PIN terkunci | tunggu 1 menit (5× salah). Reboot hanya memberi satu percobaan; salah lagi langsung terkunci 1 menit. |
| Agent `contract_block` | profil ditolak agent — lihat pesan; terbitkan `profil-lab` yang benar → *Pemulihan koneksi / kontrak* → *Lanjutkan capture* |
| `AUTH_BLOCK` (key ditolak) | provisioning ulang dengan key yang benar (§4.2, lewat `adb shell input text`) |
| Layanan ditolak start karena layanan UHF bawaan | lihat hasil butir 9; `profil-lab … --layanan-bawaan block_after_init`, atau matikan layanan bawaan lewat antarmuka vendor |
| "Setelan radio gagal: tag_focus/fast_id …" | `profil-lab` tanpa `--tag-focus/--fast-id` (bawaan tidak disentuh) |
| Lintasan tidak pernah terbuka | RSSI tag lebih lemah dari ambang → `profil-lab … --rssi-kuat <lebih rendah>`; pastikan tag dibawa dekat antena |
| Hasil uji meja tidak tampil | *Lihat hasil terakhir* atau berkas di `/sdcard/Android/data/…/files/bench/` |
| Butir pemancar uji meja "DITOLAK … region belum terbukti / ≠ region terbukti" | jalankan butir 5 dengan *izinkan set region* + tag di depan antena (mode, sesi dan boot yang sama); tetap tidak terbukti → STOP (§3 langkah 3) |
| Agent buntu sesudah `bersihkan`/`profil-lab` baru: antrean tidak pernah turun, `CONFIG_REQUIRED` berulang, profil baru tidak diterapkan | batch lama membawa versi profil yang sudah dihapus. Ambil dulu hasil uji meja (§3 langkah 7) — tindakan ini menghapus SEMUA data aplikasi (PIN, histori, antrean, hasil uji meja): `& $adb shell pm clear id.kubusteknologi.kn.u300.agent` → buka aplikasi → **buat PIN baru** (pemilik) → *Konfigurasi & provisioning* ulang (origin, gate `G1`, device key, §4.2) → `profil-lab` bila belum terbit → *Mulai layanan* |
