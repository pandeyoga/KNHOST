# Uji meja & uji lab reader U300 dengan ERP lokal (runbook)

Berlaku untuk aplikasi **KN U300 Agent 0.5.1-lab** (build debug dari sumber, `middleware/u300-agent/`) dan ERP lokal
(`docker-compose.dev.yml`). Disusun 10 Des 2026 setelah audit pra-perangkat (rencana
`docs/superpowers/plans/2026-12-10-kesiapan-u300.md`). Keputusan yang mengikat: `docs/rfid/KEPUTUSAN_GATE_RFID.md`.

Dua tahap, jangan dibalik:
1. **Uji meja K-RFID-03** — membuktikan SDK di unit ini (nomor antena, RSSI, daya per port, region, laju baca, GPIO,
   layanan bawaan). Tanpa ERP.
2. **Uji lab ERP** — U300 → ERP lokal di laptop: lintasan, keputusan hijau/kuning/merah, antrean periksa.

## 0. Yang disiapkan

| Barang | Catatan |
|---|---|
| U300 + adaptor 24 V | Soket DC bulat di panel belakang (kedua dari kanan). |
| Antena + kabel (konektor RP-TNC) | Minimal 1. Catat port mana yang tersambung. Port yang tidak dipakai: biarkan kosong — aplikasi hanya memancar di port yang dicentang. |
| Monitor HDMI + mouse USB | U300 tidak punya layar sentuh. PIN diketik lewat papan angka di layar. |
| 2 tag RFID | EPC 24 hex (96-bit). |
| Laptop | Docker (ERP lokal), adb (`C:\Users\abc\android-build\sdk\platform-tools\adb.exe`). |

**Jangan:** menyambung apa pun ke terminal hijau (GPIO, maks 12 V / 50 mA) sebelum ada wiring photo-eye/relay;
melepas/memasang kabel antena saat uji berjalan; berdiri < 1 m di depan muka antena saat butir pemancar berjalan.

## 1. Sambungan laptop ↔ U300 (adb)

Pilih satu:
- **A. WiFi lewat hotspot laptop (disarankan, tanpa kabel).** WiFi kantor memblokir komunikasi antarperangkat
  (10 Des terbukti: alamat U300 tidak terjangkau). Laptop: *Settings → Network & internet → Mobile hotspot → On*.
  U300: *Settings → Network & internet → Wi-Fi* → sambung ke hotspot laptop. Lalu U300: *System → Developer options →
  Wireless debugging* → *Pair device with pairing code* → kirim IP:port + kode ke operator laptop:
  `adb pair <ip>:<port> <kode>` lalu `adb connect <ip>:<port-utama>` (port utama tampil di halaman Wireless debugging).
- **B. Kabel LAN.** Debugging nirkabel Android 11 biasanya hanya aktif saat tersambung WiFi; bila di U300 ada opsi
  "ADB over network"/port 5555 di Ethernet, pakai `adb connect <ip>:5555`. Bila tidak ada, kabel LAN dipakai untuk
  jalur ERP (§4 alternatif) dan aplikasi dipasang lewat flashdisk (C).
- **C. Flashdisk.** Salin `app-debug.apk` ke flashdisk → colok ke USB U300 → buka dengan pengelola berkas → pasang.
  Tanpa adb, hasil uji diambil lewat *Ekspor* ke flashdisk.

Developer options: *About device* → klik **Build number** 7–10× cepat.

## 2. Pasang aplikasi

```powershell
adb install -r middleware\u300-agent\app\build\outputs\apk\debug\app-debug.apk
adb shell getprop ro.product.model; adb shell getprop ro.build.fingerprint; adb shell getprop sys.uhf.service.enable
adb shell pm list packages | findstr /i cw
```
Catat hasilnya (model, firmware, status layanan UHF bawaan, paket `cn.cw.uhf.tcpserver`). Buka **KN U300 Agent · LAB**.
Tindakan pertama meminta pembuatan PIN pemeliharaan 6–12 angka — **pemilik yang membuat dan menyimpan PIN**.
Setelah PIN benar ada sesi pemeliharaan (bawaan 5 menit sejak tindakan terakhir; *Ubah PIN* selalu minta PIN lama).

## 3. Uji meja K-RFID-03

Layanan agent **berhenti** selama uji meja. Menu: **Uji meja K-RFID-03 (mode diagnostik)**.

1. **Reboot U300**, lalu jalankan **butir 9 paling dulu** (layanan UHF bawaan; setiap `init()` SDK mematikan layanan itu,
   jadi butir 9 hanya bersih bila pertama setelah boot — hasil menandai `contaminated`).
2. Ganti mode ke **PERANGKAT** (baris *Mode: …* paling atas di menu uji meja; konfirmasi). *Mulai sesi baru* membuat
   sesi (run id) baru; hasil lama tetap tersimpan. Judul dialog selalu menampilkan **PERANGKAT** atau
   **SIMULASI** besar — data SIMULASI bukan bukti.
3. Urutan anjuran (tertulis di menu): **9 → 5 → 6 → 4 → 1 → 2 → 3 → 8 → 7**.
4. Di dialog setiap butir pemancar: daftar port + status "antena terdeteksi / TIDAK terdeteksi" dari SDK. Status SDK
   **belum terbukti** di unit ini: cocokkan dengan kabel nyata, lalu centang **konfirmasi pencocokan kabel** (berlaku hanya
   untuk mode + sesi + boot ini). Centang **hanya port yang berantena**. Setelah memindahkan antena (pemetaan port butir 1):
   *Batalkan konfirmasi kabel* lalu cocokkan ulang.
5. **Daya uji** bawaan **15 dBm** (5–20). Aplikasi menyetel daya port terpilih, membaca balik, dan menolak memancar bila
   baca-balik di atas isian. Setelan asal (antena, daya, Gen2, region) dipulihkan sesudah butir — RF dimatikan (`free`)
   dulu sebelum pemulihan.
6. Catatan per butir (1 antena, 2 tag):
   - **5 Region:** jalankan dulu **tanpa** "izinkan set region" (baca saja). Dengan izin: kode 63 diset, lalu inventory
     2 dtk di satu port mencatat **frekuensi nyata (MHz)** — bukti pita 920–923 MHz ada di situ, bukan di `accepted`.
   - **6 Daya:** tidak memancar; menyapu 5…33 dBm per port lalu memulihkan. Catat batas & langkah nyata.
   - **4 Gen2:** tanpa "terapkan profil" (belum ada profil ERP).
   - **1/2/3:** pemetaan port & format RSSI/antena/fase/frekuensi. Cap waktu SDK = jam Android saat parse (bukan jam
     reader); `count` SDK selalu 1.
   - **8 GPIO:** tanpa sensor hanya level idle & latensi berarti; biarkan "uji GPO" tidak dicentang.
   - **7 Laju:** isi "jumlah tag di depan antena" (2) → hasil ditandai **tidak representatif** (perlu ≥ 20 tag; ulangi saat
     tag tersedia). Session diset 0 lalu dipulihkan.
7. **Hasil:** tiap butir tersimpan; *Lihat hasil terakhir* di menu. Berkas per sesi:
   `/sdcard/Android/data/id.kubusteknologi.kn.u300.agent/files/bench/KN-U300-uji-meja-<sesi>.json`
   → `adb pull <path> .` Logcat satu baris per butir: `adb logcat -s KNBench`.
8. Bila layar macet di "Uji meja berjalan…" (> 45 dtk muncul petunjuk): `adb shell am force-stop
   id.kubusteknologi.kn.u300.agent`, lalu buka dialog butir 1 atau 6 (baca daya per port, tidak memancar) untuk memastikan
   setelan asal; nilai asal juga tercatat di logcat `KNBench` sebelum diubah.

Kesimpulan K-RFID-03 (RSSI per bacaan ada?, satuan, basis nomor antena, batas daya, region) = keputusan tim, dicatat di
`KEPUTUSAN_GATE_RFID.md` dengan berkas hasil sebagai lampiran.

## 4. Uji lab ERP

### 4.1 ERP lokal & data uji
```bash
docker compose -f docker-compose.dev.yml up -d
B="docker compose -f docker-compose.dev.yml exec backend python /app/scripts/uji_seketika"
D=/app/.work/lab_u300/data.json   # berisi device key — rahasia; .work/ tidak di-commit
```
1. **2 EPC tag nyata tidak boleh terdaftar dua kali.** Bila masih dipakai data uji C5 (SO-UJI-HH-01):
   `$B/seed_cekmuat_uji.py clean` (data uji C5 bisa dibuat lagi dengan `seed`).
2. `$B/rfid_data_uji.py siapkan --data $D` → gudang + perangkat gate uji + device key (di berkas data).
3. `$B/rfid_data_uji.py sj --data $D --epc <EPC1> --epc <EPC2>` → SJ uji berisi 2 roll ber-tag nyata.
4. `$B/rfid_data_uji.py profil-lab --data $D --antena 1 --daya 15 --region 63 --grup 1 --review-rf true`
   - `--antena` = port yang **benar-benar** berantena (mis. `1,2`); profil menolak port tanpa antena saat start.
   - `--review-rf true` (bawaan) → tanpa photo-eye semua lintasan **kuning** (`RF_FALLBACK`); `false` → **hijau** — hanya
     untuk menguji jalur hijau di lab, jangan dibawa ke pemakaian nyata.
   - Daya di atas batas konduksi (bawaan 16 dBm, ±15–16 dBm untuk antena 12 dBi) ditolak ERP dan agent. Antena lain/
     batas lain: `--batas-daya <dBm>` (0–33) menulis batas itu ke profil — keputusan sadar, catat alasannya.
   - **Wajib sebelum** U300 diprovision ke perangkat ini. Ubah apa pun = `profil-lab` lagi (versi baru, identitas tetap).

### 4.2 Sambung U300 ke ERP
Jalur disarankan: **`adb reverse`** lewat sambungan adb §1 — U300 memanggil `http://127.0.0.1:8001`, diteruskan ke ERP
laptop. Tanpa ubah firewall/compose.
```powershell
adb reverse tcp:8001 tcp:8001
```
Di U300: **Konfigurasi & provisioning** → origin `http://127.0.0.1:8001` (build debug menerima HTTP hanya ke loopback/
jaringan lokal; build release tetap HTTPS) → *Logical gate ID* `G1` (dicetak `profil-lab`) → device key dari berkas data
(`device.key`) → matikan *Mode simulasi* → Simpan → **Mulai layanan**.
Alternatif lewat kabel LAN tanpa adb: perlu port backend terbuka ke LAN (override compose tak di-commit
`0.0.0.0:18001:8001` + aturan firewall masuk profil Private) — keputusan pemilik karena mengubah setelan sistem.

Cek di ERP (`http://localhost:3000`, admin): *Monitor Gerbang* → perangkat uji tampil; kartu *Kesehatan reader* →
telemetry ≤ 30 dtk, radio `ready`. Di U300: bila port profil tidak terdeteksi antena → layanan menolak start (pesan
menyebut port); bila modul UHF diambil aplikasi lain → fault "Modul UHF dilepas…", tutup aplikasi lain lalu
*Lanjutkan capture*. Jangan membuka aplikasi demo vendor saat layanan jalan.

### 4.3 Lintasan
- Simpan tag di kotak logam/aluminium foil atau > beberapa meter dari antena di antara lintasan (tag diam di medan
  antena = lintasan terbuka 30 dtk → kuning `PASSAGE_TIMEOUT` berulang).
- Bawa kedua tag melewati antena ±1–2 dtk, jauhkan lagi, tunggu ≥ 3 dtk.
- Harapan: kuning `RF_FALLBACK` (bawaan) atau hijau (`--review-rf false`); riwayat berisi INFO `GATE_NOT_PAIRED`/
  `HANDHELD_MODE` (gudang uji = bukti saja, stok tidak berubah).
- Ulang tag sama < 120 dtk → kuning `PREVIOUS_PASSAGE_RECENT`; > 120 dtk → **merah `REPLAY_EXIT` + gate terkunci**.
  Reset: `$B/rfid_data_uji.py reset --data $D [--oleh <email>]` (lepas klaim + buka kunci, beralasan, teraudit).
- Merah sengaja: tag tak terdaftar bersinyal kuat → `UNKNOWN_EPC` + kunci → *Monitor Gerbang › Antrean periksa*.

### 4.4 Selesai
1. Tunggu antrean U300 terkirim semua (status antrean 0), lalu **Hentikan layanan**.
2. `$B/rfid_data_uji.py bersihkan --data $D` lalu `$B/rfid_data_uji.py jejak --data $D` (sisa wajar: `audit_logs`).
   `siapkan` berikutnya memakai ulang identitas lab yang sama (U300 tidak perlu provision ulang).
3. `adb reverse --remove tcp:8001`. Bila perlu uji C5 lagi: `$B/seed_cekmuat_uji.py seed`.

## 5. Gangguan

| Gejala | Tindakan |
|---|---|
| Status "Layanan masih berhenti…" tidak hilang | thread lama tertahan di SDK → `adb shell am force-stop id.kubusteknologi.kn.u300.agent` atau reboot U300 |
| PIN terkunci | tunggu 1 menit (5× salah) |
| Agent `contract_block` | profil ditolak agent — lihat pesan; terbitkan `profil-lab` yang benar → *Pemulihan koneksi / kontrak* |
| Layanan ditolak start karena layanan UHF bawaan | lihat hasil butir 9; matikan layanan bawaan lewat antarmuka vendor atau pakai `builtin_service.action` `block_after_init` di profil |
| Hasil uji meja tidak tampil | *Lihat hasil terakhir* atau berkas di `/sdcard/Android/data/…/files/bench/` |
