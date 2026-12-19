# Radar Cari roll C5 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Layar Cari roll C5 menampilkan radar dengan titik arah roll (dari radar SDK Chainway) dan angka kekuatan kecil bersamaan.

**Architecture:** Logika murni (sudut relatif, jarak titik, penghalusan, petunjuk, kapan jatuh ke cara lama) di `core/RadarModel` (teruji host). Antarmuka perangkat `C72HardwareAdapter` mendapat `startRadar/stopRadar`; `ChainwayC72Adapter` memanggil `startRadarLocation`, `SimulatedHardware` menirunya. UI: `RadarView` baru + `LocateActivity` memakai radar, jatuh ke `startLocate` lama bila radar tidak menghasilkan sudut.

**Tech Stack:** Android Java (minSdk 30), Chainway `DeviceAPI_ver20251103` (`startRadarLocation`, `IUHFRadarLocationCallback`, `RadarLocationEntity`), uji host `test-host.ps1` (javac + `check(...)`).

**Spec:** `docs/superpowers/specs/2026-12-19-c5-radar-cari-roll-design.md`

## Global Constraints

- Satu layar tanpa pilihan mode: radar utama + angka kekuatan KECIL tetap tampil (keputusan pemilik "dua duanya saja angka dikecilkan").
- Arah depan C5 selalu di atas radar; titik roll di sudut relatif; makin kuat makin ke tengah, makin besar/terang; jejak memudar.
- Tahan picu = cari, lepas = berhenti; bip makin cepat bila dekat (`LocateMeter.beepIntervalMs` yang ada).
- Radar ditolak SDK / tanpa sudut ≤ 4 dtk → cara lama (`startLocate`/RSSI) + radar hanya cincin kekuatan + pesan singkat.
- Profil daya/jarak mode Cari yang ada (K-RFID-14) tidak berubah. ERP/produksi tidak berubah.
- Versi aplikasi `0.4.0-lab`, `versionCode 4`. Teks UI bahasa Indonesia sehari-hari, gaya aplikasi HP ERP yang dipakai sekarang.

## Review Focus

- Sudut melintasi 0°/360° (mis. 350° dan 10°) — rata-rata harus ~0°, bukan 180°.
- SDK melaporkan entitas tag LAIN (EPC berbeda) di daftar — hanya EPC yang dicari yang dipakai.
- Callback SDK dari utas radio — UI hanya diperbarui di utas UI; tidak ada crash saat layar ditutup ketika callback datang.
- Layar dijeda/kembali/keluar saat mencari — `stopRadar` dipanggil, radio tidak tertinggal sibuk.
- Arah hadap berubah tapi tag diam — titik berputar ke posisi relatif yang benar (titik bergerak berlawanan arah putar).

---

### Task 1: `RadarModel` (logika murni, teruji host)

**Files:**
- Create: `middleware/c72-app/app/src/main/java/id/kainnusantara/handheld/core/RadarModel.java`
- Test: `middleware/c72-app/tests/RadarTest.java`; Modify: `middleware/c72-app/test-host.ps1` (tambah `RadarTest` ke daftar kompilasi & jalankan)

**Interfaces — Produces:**
- `public RadarModel(long fallbackAfterMs)` (bawaan aplikasi 4000), `void start(long nowMs)`
- `void onHeading(int deg, long nowMs)`, `void onTag(int angleDeg, int value, long nowMs)` (value 0–100)
- `Double relativeBearing(long nowMs)` — sudut tag relatif arah hadap, 0 = depan, searah jarum jam, `null` bila belum ada sudut ≤ 3 dtk
- `double radiusFraction(long nowMs)` — 0 (tengah, terkuat) … 1 (tepi), = (100 − value halus)/100, dijepit 0…1
- `List<double[]> trail(long nowMs)` — maks 8 titik {relBearing, radiusFraction, alpha 0…1}, umur ≤ 2 dtk
- `String hint(long nowMs)` — "Putar C5 pelan-pelan" (belum ada sudut) · "Roll di depan" (|rel| ≤ 30) · "Roll di kanan"/"Roll di kiri" (30 < rel ≤ 150 / 210 ≤ rel < 330) · "Roll di belakang"
- `boolean shouldFallback(long nowMs)` — true bila sejak `start` ≥ fallbackAfterMs tanpa satu pun `onTag`
- Penghalusan sudut: rata-rata vektor (sin/cos) 5 bacaan terakhir ≤ 2 dtk; nilai: `LocateMeter` α 0.4.

- [ ] **Step 1: Write the failing tests** (`RadarTest.main`, gaya `check(cond, label)` seperti `CoreTest`):
  - heading 0, tag 90 → `relativeBearing` ≈ 90 (±1); heading 90, tag 90 → ≈ 0; heading 350, tag 10 → ≈ 20.
  - tag 350 lalu 10 (heading 0) → rata-rata ≈ 0 (±2), BUKAN ≈ 180.
  - value 100 → `radiusFraction` ≈ 0; value 0 → 1; value 150 / −5 dijepit.
  - tanpa onTag → `hint` = "Putar C5 pelan-pelan", `relativeBearing` = null; rel 20 → "Roll di depan"; 90 → "Roll di kanan"; 270 → "Roll di kiri"; 180 → "Roll di belakang".
  - `shouldFallback`: start(0), tanpa onTag → false di 3999, true di 4000; ada onTag di 1000 → false di 9000.
  - `trail` membuang titik > 2 dtk; maks 8.
- [ ] **Step 2: Run** `powershell -NoProfile -ExecutionPolicy Bypass -File middleware\c72-app\test-host.ps1 -ToolRoot C:\Users\abc\android-build` → Expected: RadarTest gagal kompilasi / FAIL.
- [ ] **Step 3: Implement `RadarModel`** sesuai Interfaces (synchronized; tanpa API Android).
- [ ] **Step 4: Run** test-host.ps1 → Expected: semua lulus termasuk RadarTest.
- [ ] **Step 5: Commit** `[C5-RADAR] RadarModel: sudut relatif, jarak titik, penghalusan, petunjuk, jatuh ke cara lama`

### Task 2: Perangkat — `startRadar/stopRadar`

**Files:**
- Modify: `core/C72HardwareAdapter.java` (antarmuka), `ChainwayC72Adapter.java`, `core/SimulatedHardware.java`
- Test: `tests/RadarTest.java` (tambahan untuk simulasi)

**Interfaces — Produces:**
- `interface RadarListener { void onHeading(int deg); void onTag(int angleDeg, int value); }` di `C72HardwareAdapter`
- `boolean startRadar(String epc, RadarListener l)`; `boolean stopRadar()`
- Chainway: `uhf.startRadarLocation(context, epc, IUHF.Bank_EPC, 32, cb)`; `getAngleValue(int)` → `onHeading`; `getLocationValue(list)` → `onTag` HANYA untuk entitas yang `getTag()` sama dengan EPC dicari (bandingkan kanonik/huruf besar); `stopRadarLocation()`. Callback tidak melakukan I/O (pola adaptor yang ada).
- Simulasi: heading berputar pelan; tag pada sudut tetap (mis. 120°) dengan value dari RSSI tag simulasi; EPC tak dikenal → tanpa onTag.

- [ ] **Step 1: Test simulasi** — `SimulatedHardware.startRadar(epcDikenal)` dalam 1 dtk memanggil onHeading & onTag(angle 120, value 0–100); EPC tak dikenal → tidak ada onTag; `stopRadar` menghentikan callback.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** ketiga berkas. **Step 4: Run** test-host.ps1 + `build-debug.ps1 -ToolRoot C:\Users\abc\android-build -Offline` (kompilasi adaptor Chainway) → lulus.
- [ ] **Step 5: Commit** `[C5-RADAR] Perangkat: startRadar/stopRadar (SDK radar Chainway + simulasi)`

### Task 3: Layar — `RadarView` + `LocateActivity`, versi 0.4.0-lab

**Files:**
- Create: `middleware/c72-app/app/src/main/java/id/kainnusantara/handheld/RadarView.java`
- Modify: `LocateActivity.java`, `app/build.gradle` (versionName `0.4.0-lab`, versionCode 4), README / docs aplikasi yang mendaftar versi & layar

**Interfaces — Consumes:** `RadarModel` (Task 1), `startRadar/stopRadar` (Task 2), `LocateMeter` & `RingView` yang ada.

- [ ] **Step 1: `RadarView`** — `void render(Double relBearing, double radiusFraction, List<double[]> trail, int value, boolean arahAda)`: 3 cincin, garis depan (atas), titik roll (diameter & opasitas naik dengan value), jejak memudar, angka kekuatan KECIL di tengah bawah; bila `arahAda=false` hanya cincin terisi sesuai kekuatan (mode cara lama). Warna dari palet aplikasi (`Ui`).
- [ ] **Step 2: `LocateActivity`** — tahan picu/tombol Mulai: `model.start`, `hw.startRadar`; gagal → langsung cara lama (`startLocate`). Callback → `runOnUiThread` (cek `isFinishing`/`isDestroyed`). Tiap ±100 ms: `radarView.render(...)`, teks `model.hint`, bip `LocateMeter.beepIntervalMs`. `model.shouldFallback` → `stopRadar`, `startLocate`, pesan "Arah belum terbaca di alat ini — memakai kekuatan sinyal saja". Lepas picu/onPause/onDestroy → `stopRadar` + `stopLocate`. Nomor roll & EPC akhir tetap tampil; angka besar lama diganti angka kecil.
- [ ] **Step 3: Run** test-host.ps1 + `build-debug.ps1 -Offline` → BUILD SUCCESSFUL, versi 0.4.0-lab.
- [ ] **Step 4: Commit** `[C5-RADAR] Layar Cari roll: radar + angka kecil, jatuh ke cara lama; versi 0.4.0-lab`

### Task 5: Daftar roll di layar pindai — minimal 5 roll terlihat (permintaan pemilik 19 Des)

Pemilik: di cek muat "hanya 2 roll saja yang muncul di cards, terlalu sedikit, perbanyak misalkan 5 biar mudah cek".
Sebab: `ScanActivity` memberi daftar (`ListView` di `listCard`, bobot 1) hanya sisa ruang di bawah hero + jangkauan +
chip + banner; baris adaptor tinggi.

**Files:** Modify `middleware/c72-app/app/src/main/java/id/kainnusantara/handheld/ScanActivity.java` (+ adaptor baris
di berkas yang sama/terkait, `Ui.java` bila perlu ukuran baru).

- [ ] **Step 1:** Baris roll ringkas: satu baris utama (nomor roll tebal · lot · panjang+satuan) + status kecil di
  kanan, tombol/ikon Cari tetap; tinggi baris ≤ ±60 dp. Hero (penghitung) dan panel jangkauan/chip dibuat lebih
  ringkas di layar pindai (mis. hero satu baris angka besar + label, jangkauan jadi baris tipis yang bisa diketuk untuk
  membuka pilihan). Kartu target makloon (`LoadTargetCard`) tetap tampil.
- [ ] **Step 2:** Uji host bila ada logika baru (mis. format baris); build `build-debug.ps1 -Offline` lulus.
- [ ] **Step 3:** Bukti visual: tangkapan layar C5 (adb `exec-out screencap`) layar cek muat / pindai dengan ≥ 6
  roll di daftar memperlihatkan ≥ 5 baris utuh tanpa gulir (pengendali saat C5 tersambung; bila tidak, hitung tinggi
  dari tata letak dp pada 1080×2160 @ 3x dan laporkan).
- [ ] **Step 4: Commit** `[C5-RADAR] Layar pindai: daftar roll ringkas, ≥ 5 roll terlihat`

### Task 4: Pasang ke C5 (pengendali)

- [ ] `adb devices` → `HC500DA261000114`; `adb install -r app/build/outputs/apk/debug/app-debug.apk` (data aplikasi — provisioning produksi & login — tetap).
- [ ] Buka aplikasi → beranda tanpa provisioning ulang; tab Cari roll memperlihatkan radar. Uji radio nyata oleh pemilik (titik muncul & mengikuti arah).
