# C5 · Cari roll dengan radar (rancangan singkat, disetujui pemilik 19 Des 2026)

## Maksud
Staf gudang menemukan satu roll di antara banyak roll di rak lebih cepat: mengikuti ARAH titik di radar, bukan
menebak dari angka dekat/jauh yang naik-turun. Permintaan pemilik: "mode radar seperti radar maps dan ada titiknya,
tidak hanya indikator angka dekat atau jauh" → keputusan: "dua duanya saja, angka dikecilkan".

## Keadaan sekarang
`middleware/c72-app` (KN Handheld 0.2.0/0.3.0-lab): `LocateActivity` + `RingView` menampilkan satu angka 0–100 dari
`startLocation` SDK (atau cadangan RSSI pindai, `core/LocateMeter`), tahan picu = cari, bip makin cepat bila dekat.
SDK Chainway `DeviceAPI_ver20251103` juga punya `startRadarLocation(ctx, epc, bank, ptr, IUHFRadarLocationCallback)` /
`stopRadarLocation()`: callback `getAngleValue(int)` = arah hadap alat, `getLocationValue(List<RadarLocationEntity>)` =
per tag `getTag()`, `getAngle()`, `getValue()`. Belum pernah diuji di C5.

## Pendekatan
- Dipilih: **radar SDK Chainway** — arah alat & sudut tag dari SDK, digambar sendiri. Murah, tanpa perangkat tambahan.
- Ditolak: hitung arah sendiri dari sensor putar + RSSI (mengulang yang sudah ada di SDK, lebih lama); peta lokasi rak
  (butuh posisi rak/bin & reader tetap — bukan kemampuan handheld).

## Rancangan
- Satu layar Cari roll (tanpa pilihan mode): **radar** sebagai tampilan utama — lingkaran bercincin, arah depan C5
  selalu di atas (radar berputar mengikuti `getAngleValue`), **titik roll** di sudut tag relatif terhadap arah hadap;
  jarak dari tengah = 100 − kekuatan (makin kuat makin ke tengah), titik makin besar/terang saat kuat; jejak singkat
  (titik-titik sebelumnya memudar) supaya arah terbaca walau berganti-ganti.
- **Angka kekuatan tetap tampil, lebih kecil** (mis. di bawah radar/di tengah kecil), plus nomor roll & EPC akhir.
- Petunjuk teks: "Putar C5 pelan-pelan" bila belum ada sudut; "Roll di depan/kiri/kanan" sesuai sudut.
- Bip makin cepat saat dekat (seperti sekarang). Tahan picu = cari; lepas = berhenti (`stopRadarLocation`).
- Bila `startRadarLocation` ditolak/tidak menghasilkan sudut dalam beberapa detik → otomatis jatuh ke cara lama
  (`startLocation`/RSSI) dengan radar menampilkan cincin kekuatan saja (tanpa titik arah) + pesan singkat.
- Profil daya/jarak mengikuti preset mode Cari yang sudah ada (K-RFID-14).
- Versi aplikasi 0.4.0-lab; dipasang ke C5 lewat adb. ERP/produksi tidak berubah.

## Bukan tujuan
Peta rak/denah gudang, posisi dalam meter, banyak roll sekaligus di radar (satu roll per pencarian).

## Diserahkan ke pembangun
Tata letak & warna radar (gaya aplikasi HP ERP yang sudah dipakai), penghalusan sudut (rata-rata bergerak), ambang
waktu jatuh ke cara lama, uji host untuk pemetaan sudut→posisi titik dan penghalusan; uji alat oleh pemilik.
