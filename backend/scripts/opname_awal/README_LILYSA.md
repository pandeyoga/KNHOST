# Runbook OPNAME-LILYSA — 48 roll LILYSA LOKAL 2/HITAM (PT Kanda) ke produksi

Perintah pemilik 18 Des 2026: "Langsung di produksi", "Semua 48", "pakai kode random dulu saja karena kode akan dibuat
lagi revisi", "Deploy sekarang lalu daftar 48". Data: `opname_lilysa.json` (48 roll, 9 lot, 2.531 yard, dari
`Opname_Gudang_Woven_dan_Woven_Print _batch1.xlsx` sheet Woven baris 4413–4421; sha256
`5ed5b4ac09d7e05b1083c2b164549dfade4b8b2f66ea546a809290c90286b7d3`).

Aturan yang dipegang skrip: semua aksi lewat endpoint resmi backend (`http://localhost:8001/api` dari dalam kontainer
`kn-backend`) sebagai akun yang sudah ada lewat **sesi sementara** (dokumen `sessions` bertanda `opname_lilysa_sesi`,
umur tetap 60 menit, dihapus per token di akhir — tanpa sandi). Tulisan langsung ke database hanya sesi sementara itu;
selebihnya baca. **Kontrol dua orang tidak diakali**: skrip berhenti sesudah langkah 1 "Setujui hitungan"; langkah 2
(Finance) dikerjakan pemilik di layar dengan akun LAIN. Kunci printer dan token tidak pernah dicetak.

| Berkas | Isi |
|---|---|
| `daftar_lilysa.py` | printer CP30EN-RCM-WOVEN-1 + profil + kunci → produk sementara → sesi pendaftaran 48 baris → ajukan → langkah 1 |
| `cetak_sesudah_setuju.py` | penunggu: sesudah langkah 2 cetak 1 label, lanjut 47 hanya bila chip label 1 terbukti baca balik `^HV` |
| `lilysa_umum.py` | bersama: data, klien HTTP + sesi sementara, bacaan keadaan |
| `opname_lilysa.json` | data berkas pemilik |
| `gladi_bukan_produksi.py` | **GLADI SAJA** (menolak berjalan bila `DB_NAME` bukan `kn_gladi_*`) — jangan disalin ke produksi |

## 0. Prasyarat

* Deploy selesai dan sehat (`deploy/backup.sh` → `deploy/update.sh`, cek pasca-deploy biasa). Backup **sebelum**
  mendaftar: `cd /opt/kainnusantara && bash deploy/backup.sh`.
* Label 6 baris (nama induk, "Warna 2 HITAM", "PT · kode · SKU", roll, lot | yard, EPC) ada di commit `111f3dac`
  (cabang `kesiapan-printer`). Bila kode yang dideploy belum memuatnya, label tercetak susunan 5 baris lama (nama
  produk "LILYSA LOKAL HITAM A", SKU, roll, lot | yard, EPC + grade) — isi tetap benar, hanya susunan.
* PC gudang + connector (`middleware/printer-connector`, `docs/rfid/LAB_CP30EN_LOKAL.md`) siap, **belum** dijalankan
  dengan kunci produksi.

## 1. Salin skrip ke kontainer backend

Dari laptop (folder repo, cabang `opname-prod`):

```bash
ssh kn-vps "mkdir -p /root/opname_awal"
scp backend/scripts/opname_awal/{__init__.py,lilysa_umum.py,daftar_lilysa.py,cetak_sesudah_setuju.py,opname_lilysa.json} \
    kn-vps:/root/opname_awal/
```

Di VPS (`ssh kn-vps`):

```bash
docker exec kn-backend mkdir -p /app/backend/scripts/opname_awal
for f in __init__.py lilysa_umum.py daftar_lilysa.py cetak_sesudah_setuju.py opname_lilysa.json; do
  docker cp /root/opname_awal/$f kn-backend:/app/backend/scripts/opname_awal/$f
done
docker exec kn-backend sha256sum /app/backend/scripts/opname_awal/opname_lilysa.json   # = 5ed5b4ac…86b7d3
```

Berkas hasil `docker cp` hilang bila kontainer dibangun ulang (deploy berikutnya) — salin lagi bila perlu menjalankan ulang.

## 2. Cek (tanpa menulis)

```bash
docker exec -w /app/backend kn-backend python scripts/opname_awal/daftar_lilysa.py --kunci-ke /root/kn-prn-rcm-woven-1.key
```

Yang harus terlihat: `DB kainnusantara`, gudang `RCM-WOVEN wh_84d3c289de81`, bin `A1-01 bin_d2ab05290636`,
**roll fisik di bin sekarang: 0**, akun admin aktif, rencana a1–a3, b1–b2, c1–c7. Galat izin / bin berisi roll /
produk LILYSA lain sudah ada → skrip berhenti sebelum menulis apa pun (STOP & tanya pemilik).

Pilihan: `--akun <email>` pelaksana (bawaan: admin aktif pertama), `--akun-hitung <email>` penyetuju hitungan bila
pemilik akan memakai akun admin itu untuk langkah 2 (mis. akun kepala gudang ber-izin `inventory.approve_count`),
`--printer-host <IP>` (catatan di ERP), `--lebar`/`--gramasi` (bawaan 1,48 m / 160 g/m² = PERKIRAAN, wajib untuk kain
jadi woven).

## 3. Terapkan

```bash
docker exec -w /app/backend kn-backend python scripts/opname_awal/daftar_lilysa.py --terapkan \
    --kunci-ke /root/kn-prn-rcm-woven-1.key | tee /root/kn-opname-lilysa-$(date +%Y%m%d-%H%M).log
```

Hasil yang diharapkan (gladi): printer `CP30EN-RCM-WOVEN-1` dibuat, profil 300 dpi/70×22/`hv`/1×/N/orientasi N,
kunci terbit ke berkas; induk `LILYSA LOKAL` kode `TMP-XXXX` (acak — **catat dari RINGKASAN**), varian
`TMP-XXXX-2HITAM-A` "LILYSA LOKAL HITAM A"; sesi `KANDA/REG-000NN` dibuat → mulai (bin A1-01 beku) → 48 baris →
rak A1 selesai → rekonsiliasi 1 kelompok/48 baru/0 lama/0 hilang/2.531 yard → diajukan → "Setujui hitungan".
Lalu blok **LANGKAH 2** dicetak.

Kunci printer — pindahkan ke luar kontainer dan kirim ke PC gudang lewat jalur aman (jangan lewat chat):

```bash
docker cp kn-backend:/root/kn-prn-rcm-woven-1.key /root/kn-prn-rcm-woven-1.key && chmod 600 /root/kn-prn-rcm-woven-1.key
docker exec kn-backend rm -f /root/kn-prn-rcm-woven-1.key
```

Di PC gudang: `keys\CP30EN-RCM-WOVEN-1.key` (ACL hanya akun layanan), `config.json` printer `name`
`CP30EN-RCM-WOVEN-1`, `host` IP CP30EN, `port` 9100, `status_mode` `hs` (atau `none` bila probe membuktikan printer
tidak menjawab `~HS`), `erp_url` `https://kainnusantara.cloud/api`. Jalankan `check` dulu, lalu layanan `run`.

**Jalan ulang aman**: printer/produk/sesi/baris dikenali dari penanda `OPNAME-LILYSA-2026-12-18` dan dilanjutkan dari
titik berhenti; kunci TIDAK diputar ulang (kecuali `--putar-kunci`, yang membuat connector lama ditolak).

## 4. Langkah 2 — pemilik (bukan skrip)

* Akun ber-izin `inventory.approve_value` **selain** penyetuju hitungan (bawaan skrip: admin aktif pertama,
  `admin@kainnusantara.id`) — mis. `finance@kainnusantara.id`. Orang yang sama ditolak 403 ("penyetuju nilai ≠
  penyetuju hitungan").
* Pilih PT **Kanda Fabric** → Gudang (WMS) › **Stok, Transfer & Opname** › tab **Stock Opname** → metode
  **Pendaftaran awal gedung (RFID)** → sesi "Opname LILYSA LOKAL 2/HITAM · PT Kanda · 18 Des 2026".
* Periksa rekonsiliasi (1 produk, 48 roll baru, 0 hilang, 2.531 yard) → **Setujui nilai & jurnal seluruh sesi** →
  alasan → muncul **Alasan biaya nol** (harga pokok produk 0, tidak ada rata-rata acuan) → isi alasan.
* Efek (gladi): 48 roll lahir di RCM-WOVEN A1-01 (PT Kanda, tag RFID `pending_print`), pembekuan bin dilepas, area
  "terverifikasi pendaftaran", **tanpa jurnal** (nilai 0 → `journal_id` kosong).

## 5. Penunggu cetak (jalankan sesudah langkah 3; boleh sebelum langkah 2 — ia menunggu)

```bash
docker exec -w /app/backend kn-backend python scripts/opname_awal/cetak_sesudah_setuju.py          # cek
nohup docker exec -w /app/backend kn-backend python scripts/opname_awal/cetak_sesudah_setuju.py --terapkan \
    > /root/kn-cetak-lilysa-$(date +%Y%m%d-%H%M).log 2>&1 &
tail -f /root/kn-cetak-lilysa-*.log          # juga /tmp/opname_lilysa_cetak.log di dalam kontainer
```

Alur: tunggu sesi Disetujui (periksa tiap 60 dtk, maks 72 jam; `--maks-jam`) → periksa 48 roll vs berkas → job cetak
label PERTAMA (`POST /api/rfid/print-jobs`) → tunggu final → hanya bila **terkonfirmasi dengan baca balik `^HV`**
(bukti `printer_readback`, EPC sama, tag aktif) → 47 job SATU label untuk roll sisa, dibuat berurutan menurut berkas
(printer mengklaim job menurut waktu dibuat; job berisi banyak roll diurutkan ERP menurut id roll = acak) → tunggu
final → ringkasan. Log memuat peta **lot berkas → LOT ERP** dan daftar urutan cetak (#01–#48: roll, LOT ERP, lot
berkas, yard, EPC akhir) untuk mencocokkan label ke roll fisik.

| Kode keluar | Arti |
|---|---|
| 0 | 48 label terbukti, 48 tag aktif |
| 3 | sesi DITOLAK — tidak mencetak |
| 4 | antrean printer RCM-WOVEN berisi job RFID lain yang belum selesai — selesaikan/batalkan, jalankan ulang |
| 5 | label pertama TIDAK terbukti (gagal/tidak pasti/dibatalkan/diputus manual) — tidak ada label lain |
| 6 | sebagian dari 47 label belum terbukti — putuskan di Antrean Printer › Perlu tindak lanjut |
| 7 | batas waktu tercapai · 8 berhenti atas permintaan · 1 galat lain (pesan di log) |

Kode 5: putuskan label itu di **Tag RFID › Antrean Printer › Perlu tindak lanjut** (musnahkan label fisiknya). Pilih
"Cetak ulang" → jalankan ulang perintah penunggu: job cetak ulang terbaru yang ditunggu; 47 sisanya tetap menunggu bukti.

Menghentikan: `docker exec kn-backend touch /tmp/opname_lilysa_cetak.STOP` (berhenti ≤ 5 dtk, kode 8). Sebelum
menjalankan lagi: `docker exec kn-backend rm -f /tmp/opname_lilysa_cetak.STOP`. Hanya satu penunggu boleh jalan
(kunci `/tmp/opname_lilysa_cetak.lock`). Jalan ulang tidak menggandakan job (roll yang sudah ber-job dilewati + kunci
idempotensi).

## 6. Membatalkan sebelum langkah 2

* **Kembalikan** (sesi kembali Berjalan, persetujuan hitungan gugur, baris bisa diubah) atau **Tolak** (final:
  pembekuan dilepas, 48 baris dibatalkan, stok tidak berubah) — tombol di layar sesi yang sama, akun ber-izin
  `inventory.approve_count` (Finance juga boleh "Kembalikan" saat menunggu Finance). Sesudah ditolak, skrip 1 tidak
  membuat sesi baru kecuali `--sesi-baru`.
* Produk sementara: hanya bila **tidak ada stok** (sesudah Tolak memang 0 roll) — Master Produk › varian
  `TMP-XXXX-2HITAM-A` › Nonaktifkan, lalu arsipkan induk `LILYSA LOKAL`. SKU tidak terhapus (riwayat), hanya nonaktif.
* Printer: Perangkat RFID › `CP30EN-RCM-WOVEN-1` › Nonaktifkan (kunci langsung ditolak) atau hapus.
* Sesudah langkah 2 tidak ada "undo" di runbook ini: stok sudah lahir; koreksi = keputusan pemilik (opname/penyesuaian).

## 7. Catatan & risiko

* **Kode sementara ada di SKU**, bukan `legacy_sku`: endpoint resmi tidak punya isian `legacy_sku` (hanya impor master
  langsung ke DB), dan SKU tidak bisa diganti. Revisi kode nanti = produk berkode benar + "digantikan oleh" (K-OPN-06).
* **Label mencetak LOT ERP** (`KANDA/LOT-2612-000N`, satu per lot berkas, urut baris Excel), bukan "LOT 1": lot berkas
  disimpan sebagai `dye_lot` + `registration.lot` (FASE C — setiap roll lahir dengan lot ERP). Pakai peta di log.
* Panjang = berkas opname, **belum terverifikasi** (K-OPN-04) — ikut ke roll (`length_verified: false`).
* Lebar/gramasi perkiraan (wajib validasi kain jadi woven) — lengkapi di Master Produk. Harga pokok & harga jual 0.
