# Uji handheld C5 di produksi — Opname, Cari roll, Cek muat (UJI-HH, 18 Des 2026)

Permintaan pemilik: "buatkan test case yang di handheld … opname, cari dan muat". Bahan uji: 48 roll
**LILYSA LOKAL HITAM A** (`TMP-SY6T-2HITAM-A`, PT Kanda) **RL-46582…RL-46629** di gudang **RCM-WOVEN**, bin **A1-01**,
semua bertag RFID aktif (label #01 = RL-46582 … #48 = RL-46629). Alat: **C5-RCM-WOVEN-1** (gudang induk RCM-WOVEN,
cakupan site Rancamalang = 5 gudang).

| Berkas | Isi |
|---|---|
| `siapkan_uji_muat.py` | kasus C: toko uji + SO PT Kanda 3 roll, sampai dipick (siap muat). Bawaan CEK; `--terapkan` |
| `bersihkan_uji_muat.py` | sesudah uji C: batalkan sesi cek muat terbuka + SO, roll dicatat kembali ke A1-01, toko nonaktif |
| `lilysa_umum.py` | bersama (klien HTTP endpoint resmi + sesi sementara tanpa sandi) |

Kasus A dan B **tidak butuh persiapan data**.

## Akun login di C5

**`wh.admin@kainnusantara.id`** (Admin Gudang, peran `warehouse_admin`, sandi akun itu di produksi).

* Izin `wms.scan` (Stock opname, Cari roll) dan `wms.update` (Cek muat SO) — keduanya ada.
* PT yang boleh: PT Sukacita + **PT Kanda** (penugasan `allowed_entity_ids`; peran admin/manager saja yang otomatis
  semua PT). Lokasi kerja tidak dibatasi (`wms.location_scope_enforced` mati) → semua gudang alat, termasuk RCM-WOVEN.
* Akun ini TIDAK memegang PT Cipta Sandang, jadi opname RCM-WOVEN berisi tepat 48 roll LILYSA (lihat A).
* Alternatif: `warehouse.soreang@` (hanya PT Kanda, juga 48). `warehouse.rancamalang@` / `whadmin@` memegang 3 PT →
  opname RCM-WOVEN 49 roll. `warehouse@` hanya PT Sukacita → SO PT Kanda tidak tampil. Akun sales tidak punya izin gudang.

## 0. Provisioning C5 (hanya bila C5 belum tersambung ke produksi)

Di salinan produksi 18 Des, C5-RCM-WOVEN-1 dibuat 13:24 WIB dan **belum pernah tersambung** (status offline, tanpa
detak). Bila C5 sudah tersambung dan bisa login, lewati.

1. ERP web: menu **Perangkat handheld** → C5-RCM-WOVEN-1 → **rotasi key** → QR tampil sekali (key lama tidak berlaku).
2. C5: tab bawah **Lainnya** → **Diagnostik** (PIN pemeliharaan) → **Provisioning ulang (antrean tetap)** → Lanjut.
3. **Pindai QR dari ERP** → "QR terbaca untuk alat C5-RCM-WOVEN-1" → **Uji & simpan**.
4. Login `wh.admin@kainnusantara.id`.

## A. Stock opname (tanpa persiapan)

1. C5 **Beranda** → ubin **Stock opname** → baris **RCM-WOVEN** "Opname RFID · Rancamalang · Gudang Woven" — terbaca
   "Belum dimulai · **48 roll bertag**".
2. **Mulai sesi** → sapu rak A1 (bin A1-01) dengan tombol picu ditahan, pelan, dari dua sisi.
3. **Kirim** → **Selesaikan dokumen**.

Hasil yang diharapkan: **48 dari 48 ditemukan**, 0 kurang, 0 asing. Opname **tidak mengubah stok** (hasil saja).

* Login dengan akun yang juga memegang **PT Cipta Sandang** (`warehouse.rancamalang@`, `whadmin@`): diharapkan
  **49** — tambahan 1 roll bertag milik PT Cipta Sandang di RCM-WOVEN (**RL-46549**, tercatat TANPA bin). Bila roll itu
  tidak berada di dekat rak yang disapu, hasilnya "48 ditemukan · 1 kurang" — wajar, bukan galat LILYSA.
* Bila kasus C sedang berjalan, 3 roll SO tetap terhitung (status `committed` = masih fisik di gudang).

## B. Cari roll (tanpa persiapan)

1. C5 tab bawah **Cari roll** → isi "Nomor roll atau kode tag": **RL-46600** (label #19, LOT KANDA/LOT-2612-0003,
   43 yard) — atau EPC dari labelnya.
2. **Mulai cari** → tahan tombol picu, arahkan ke rak A1.

Hasil yang diharapkan: cincin + angka 0–100 (RELATIF, bukan meter) **naik** dan bunyi makin rapat saat C5 mendekati
roll #19; menjauh → angka turun. Roll lain tidak memengaruhi angka. Ulangi dengan roll lain bila perlu.

## C. Cek muat SO

### C1. Persiapan (pengendali, di VPS)

Salin skrip ke kontainer (dari laptop, folder repo):

```bash
scp backend/scripts/opname_awal/{__init__.py,lilysa_umum.py,siapkan_uji_muat.py,bersihkan_uji_muat.py} kn-vps:/root/opname_awal/
ssh kn-vps
docker exec kn-backend mkdir -p /app/backend/scripts/opname_awal
for f in __init__.py lilysa_umum.py siapkan_uji_muat.py bersihkan_uji_muat.py; do
  docker cp /root/opname_awal/$f kn-backend:/app/backend/scripts/opname_awal/$f
done
docker exec -w /app/backend kn-backend python scripts/opname_awal/siapkan_uji_muat.py              # CEK
docker exec -w /app/backend kn-backend python scripts/opname_awal/siapkan_uji_muat.py --terapkan
```

CEK harus menampilkan: produk `TMP-SY6T-2HITAM-A`, 3 roll `available · bin A1-01` dengan EPC, "akun & izin OK",
akun C5 `wh.admin@kainnusantara.id PT ['ent_ksc', 'ent_kanda']". Berhenti dengan "BERHENTI (kontrol dua orang)" bila
persetujuan nilai pesanan PT Kanda atau verifikasi toko ternyata wajib dua orang.

`--terapkan` (tiap langkah oleh perannya, lewat endpoint resmi):
1. toko **"TOKO UJI HANDHELD · LILYSA (UJI)"** (ERP menyimpannya "Toko UJI Handheld · Lilysa (UJI)") dibuat
   `sales.kanda@`, pemegang = sales itu, tag `UJI-HH-LILYSA-2026-12-18`, tempo NET30;
2. SO PT Kanda oleh `sales.kanda@`: RL-46582 (38 yd), RL-46583 (47 yd), RL-46584 (65 yd) = 150 yard, LOT
   KANDA/LOT-2612-0001, kirim hari ini dari RCM-WOVEN. **Harga = harga daftar produk = Rp 0** (produk sementara TMP
   belum berharga). Harga uji lain = "harga khusus", yang di PT Kanda wajib dua orang — skrip tidak memainkan dua orang;
3. periksa `salesadmin.kanda@` → setujui nilai `manager@` (PT Kanda: satu orang cukup) → konfirmasi
   `salesadmin.kanda@` → scan-pick 3 roll `wh.admin@`. **Tidak dikirim.**

Hasil: `SO KANDA/SO-xxxxx · status picked` dan baris `C5 (...): 'KANDA/SO-xxxxx' · Rancamalang · Gudang Woven ·
Siap muat · siap=True · 3 roll diharapkan`. Jalan ulang aman (melanjutkan / tidak menggandakan).

### C2. Di C5 (pemilik)

Semua 48 roll ada di satu rak — roll lain di dekatnya terbaca sebagai "asing". Maka:

1. Ambil roll **#01, #02, #03** (RL-46582/83/84) dari rak A1-01, taruh di area muat/meja **≥ 3 m dari rak A1**.
2. C5 **Beranda** → ubin **Cek muat SO** → pilih **KANDA/SO-xxxxx** ("Toko UJI Handheld · Lilysa (UJI)", label
   **Siap muat**, "1 baris · 3 roll dialokasikan") → **Mulai sesi** → 3 baris Belum. Pilih jangkauan **Dekat**.
3. Tahan picu dekat 3 roll itu → **3 cocok · 0 kurang · 0 asing**.
4. **Uji negatif**: dekatkan roll **#04 (RL-46585)** → baris merah **"Bukan daftar kirim · KEMBALIKAN ke rak"**, bunyi
   tet-tet; tombol Selesaikan akan memberi hasil TIDAK BERSIH. Jauhkan #04, tekan **Ulangi pindai**, pindai lagi 3 roll
   → 3 cocok · 0 asing. (Roll di rak yang terbaca lemah tampil abu-abu "Roll di sekitar" — tidak dihitung.)
5. **Kirim** → **Selesaikan dokumen** → hasil **BERSIH**. Ini hanya mencatat hasil cek muat; **jangan** menekan
   kirim/dispatch/surat jalan di ERP web.

### C3. Bersihkan (pengendali, sesudah uji)

Kembalikan fisik roll #01–#03 (dan #04) ke rak A1-01 dulu, lalu:

```bash
docker exec -w /app/backend kn-backend python scripts/opname_awal/bersihkan_uji_muat.py              # CEK
docker exec -w /app/backend kn-backend python scripts/opname_awal/bersihkan_uji_muat.py --terapkan
```

Yang dikerjakan: sesi cek muat yang masih terbuka dibatalkan (`wh.admin@`, alasan) → SO dibatalkan (`manager@`) →
ERP mengosongkan bin roll yang sudah dipick (antrean "kembalikan ke rak") → 3 roll dicatat kembali ke **A1-01**
(`POST /inventory/putaway`, `wh.admin@`) → toko uji dinonaktifkan (ERP tidak punya hapus pelanggan). Tag RFID tidak
disentuh. Hasil harus `OK … status available · bin A1-01 · EPC …` untuk ketiganya dan "sesi cek muat terbuka 0".
Bila pembatalan menunggu persetujuan orang lain (202), skrip berhenti dan melapor — diputus di Pusat Persetujuan.
Untuk mengulang uji C: jalankan `siapkan_uji_muat.py --terapkan` lagi (toko diaktifkan lagi, SO baru).

Jejak yang tertinggal (wajar): SO batal + toko nonaktif berpenanda UJI, riwayat status roll, mutasi putaway,
penanda `return_to_rack` pada 3 roll (informasi saja).
