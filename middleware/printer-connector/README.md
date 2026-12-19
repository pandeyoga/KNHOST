# KN Printer Connector — printer label RFID Chainway CP30EN (PREP-F, kesiapan 18 Des 2026)

Layanan kecil di **PC gudang** (Windows) yang menghubungkan ERP Kain Nusantara (VPS) dengan printer label RFID
**Chainway CP30EN** di LAN gudang. Ia menarik antrean cetak dari ERP memakai *device key* per printer, mengirim
ZPL ke printer lewat **TCP 9100**, membaca status/hasil printer, mencatat semuanya di **ledger SQLite lokal**, lalu
melaporkan **hasil per label** ke ERP.

> **Status (versi `0.2.0-kesiapan`).** Uji alat 18 Des 2026: CP30EN (firmware V20.00.17, 300 dpi) **menjawab `~HI`,
> `~HS` (tiga bingkai Zebra) dan `~HQES`** lewat TCP 9100, dan connector menafsirkannya `ready` dengan benar → mode
> **`status_mode: "hs"` = jalur utama**. Perintah RFID ZPL (`^RS`, `^RFW,H`, `^RFR`+`^HV`) didukung SDK resmi Chainway
> tetapi **balasan `^HV` di unit ini belum terbukti**. Uji meja: **`docs/rfid/LAB_CP30EN_LOKAL.md`**. Mode
> `"none"` hanya cadangan. **Urutan produksi: deploy ERP baru dulu, baru connector 0.2.0** (connector ini mengikuti
> kontrak ERP baru: 404 `JOB_NOT_FOUND`, revisi di status attempt; terhadap ERP lama hasil job gudang lain dianggap
> "perangkat ditolak" dan antrean tertahan).

## Cara kerja (singkat)

```
ERP (VPS)  ⇄ HTTPS (X-Device-Key) ⇄  Connector di PC gudang  ⇄ TCP 9100 ⇄  CP30EN
                                       └ ledger SQLite per printer
```

Per label: **niat dicatat → ERP menerima "mulai" (start) → status "sedang dikirim" ditulis ke disk → ZPL dikirim →
connector menunggu printer selesai + balasan RFID → hasil dicatat → hasil dilaporkan ke ERP.** Satu label per
langkah; langkah yang tidak mencetak apa pun selalu diikuti jeda ≥ `poll_interval_s` (tidak ada loop klaim tanpa jeda).
**0.2.1 (Paket A, 20 Des 2026):** sesudah job selesai, job berikutnya di antrean langsung diklaim (dulu menunggu
`poll_interval_s` ±5 dtk per job); jeda poll hanya saat antrean kosong. Label dalam satu job dicetak menurut urutan item
job (= urutan dokumen/pilihan di ERP). Start barrier, ledger, lease dan aturan `^HV` tidak berubah.

Prinsip keselamatan:

- **Tidak ada cetak ulang otomatis.** Label yang sudah/sedang dikirim tetapi hasilnya tidak diketahui (timeout,
  koneksi putus, PC mati, galat connector di tengah label) dilaporkan **"tidak pasti"** dan diputuskan operator di ERP
  (*Tag RFID → Antrean Printer → Perlu tindak lanjut*) dengan bukti pindai C5.
- **Tanpa izin ERP, tidak ada label baru dimulai** (start barrier). Internet putus atau perangkat ditolak ERP
  (key salah / dinonaktifkan) → antrean **tertahan**; hasil yang sudah ada **tetap disimpan** di ledger dan dikirim
  ulang (id hasil sama) saat tersambung / aktif lagi.
- **Socket terkirim ≠ tercetak.** Cetak terkonfirmasi hanya bila printer terlihat sibuk lalu diam (atau balasan `^HV`
  label itu datang). **Chip terkonfirmasi HANYA bila baca balik `^HV` sama dengan EPC ERP** — `^RVE` (`_+,n_`) tidak
  membawa EPC sehingga tidak pernah mengonfirmasi (hanya `_-,n_` yang menurunkan ke gagal), dan "anggap tertulis" di
  profil diabaikan untuk label RFID. Selain itu → gagal / tidak pasti.
- **Printer tidak siap → tidak mengklaim job** (job tetap tersedia untuk printer lain). Tidak siap lebih dari
  `not_ready_release_s` (bawaan 5 menit) sebelum label pertama job dimulai → klaim dilepas.
- **Satu instance per printer**: kunci berkas lokal + ERP menolak klaim baru dari instance kedua dengan key sama
  (`instance_blocked`) — connector kedua hanya menulis peringatan dan tidak mencetak.
- Status **printer** (siap / kertas habis / kepala terbuka / tidak terjangkau) dilaporkan **terpisah** dari heartbeat
  **connector**, termasuk mode status printer (`status_mode`).

## Kebutuhan

- Windows 10/11 64-bit, **Python 3.11** (64-bit, *Install for all users*) dari python.org — hanya pustaka standar,
  tidak ada `pip install`.
- PC dan printer di LAN yang sama; printer ber-IP tetap (DHCP reservation) dan port 9100 terbuka.
- PC menjangkau ERP lewat **HTTPS** (`http://` hanya diterima untuk lab: localhost / 127.0.0.1 / IP LAN 10.x,
  172.16–31.x, 192.168.x). Jam Windows tersinkron (TLS gagal bila jam meleset).
- (Untuk layanan) [NSSM](https://nssm.cc) atau Task Scheduler.

## Konfigurasi (`config.json`)

| Kunci | Arti |
|---|---|
| `erp_url` | `https://<domain ERP>/api` (alamat akhir — pengalihan 3xx **tidak** diikuti dan dilaporkan sebagai galat) |
| `verify_tls` | `true` (jangan dimatikan di produksi) |
| `data_dir` | folder ledger + log (bawaan `<folder config>\data`) — **jangan dihapus/diganti** saat update |
| `printers[].name` | nama unik (huruf/angka `. _ -`, maks 40) — juga nama folder ledger |
| `printers[].host`, `port` | IP printer, 9100 |
| `printers[].device_key_env` / `device_key_file` | key printer dari variabel lingkungan / berkas ber-ACL (`device_key` langsung hanya untuk uji) |
| `printers[].status_mode` | `"hs"` (bawaan, **jalur utama** — CP30EN terbukti menjawab): `~HS`/`~HQES` sebelum & selama cetak. `"none"` (cadangan): printer TIDAK ditanya status apa pun (`~HS/~HQES/~HI`); kesiapan = port TCP terbuka; sesudah kirim, balasan dibaca selama `settle_s`; **chip terkonfirmasi hanya bila balasan `^HV` cocok EPC**, dan **cetak hanya DISIMPULKAN dari baca balik itu** (label fisik belum tentu keluar, mis. ribbon habis); tanpa bukti apa pun → cetak & chip **tidak pasti**. Label teks/QR pada mode `none` selalu tidak pasti. Connector tidak melihat jeda/kertas habis — lihat `none_max_silent` |
| `printers[].settle_s` | jeda tetap per label pada mode `none` (bawaan 4 dtk) |
| `printers[].none_max_silent` | pemutus mode `none`: sesudah sekian label RFID berturut **tanpa balasan apa pun** (bawaan 2) job dihentikan lokal dan **tidak ada label/klaim baru sampai connector di-restart**; alasannya tampil di log, `last_error` dan kartu printer ERP. Sebelum restart: periksa printer dan kosongkan buffernya (matikan-nyalakan) |
| `printers[].not_ready_release_s` | lepas klaim bila printer tidak siap selama ini dan belum ada label job itu dimulai (bawaan 300 dtk) |
| `printers[].connect_timeout_s`, `io_timeout_s` | batas waktu TCP (bawaan 3 / 5 dtk) |

Galat konfigurasi **satu** printer (key kosong, mode salah, nama ganda) tidak menghentikan printer lain: printer itu
dilewati dan galatnya ditulis di log dan di `check`.

## Perintah

Dari folder `printer-connector` (di repo tambahkan `-B` supaya tidak ada `__pycache__`):

| Perintah | Isi |
|---|---|
| `python -m kn_printer_connector check --config …` | ERP (GET config **dan** POST telemetri), status tiap printer, `~HI` — tanpa mencetak. Bila connector sedang jalan untuk printer itu, printer **tidak** dihubungi (satu koneksi saja) |
| `python -m kn_printer_connector run --config …` | jalankan connector (dipakai layanan). **Jangan** dijalankan manual bersamaan dengan layanan |
| `python -m kn_printer_connector ledger --config …` | ringkasan ledger + 30 kejadian terakhir per printer (tidak butuh key) |
| `python -m kn_printer_connector probe --config … --perintah "~HS"` | kirim SATU perintah ke printer, cetak balasan mentah (`repr` + heksa) + tafsiran format Zebra (termasuk dpi dari `~HI` dan panjang label terukur dari `~HS`). `--berkas uji.zpl` mengirim berkas ZPL; isi yang menulis/mengubah chip atau setelan RFID (`^RFW`, `^WT`, `^RZ`/`^RL` password & kunci memori — bisa permanen, `^RB`, `^RW`) **ditolak** kecuali `--izinkan-tulis-chip`. `--tunggu 10` untuk balasan RFID. Ditolak bila connector sedang memegang printer itu — juga dengan `--host IP` bila config memuat printer ber-IP itu; tanpa config yang cocok `--host` memberi peringatan |
| `python -m kn_printer_connector version` | versi |

`check`/`ledger` terhadap ledger layanan (milik SYSTEM di ProgramData) dijalankan dari **PowerShell Administrator**.
Variabel key NSSM hanya berlaku untuk layanan: untuk `check` di jendela PowerShell, isi dulu
`$env:KN_PRN_RCM1_KEY = "<key>"` di jendela itu.

## Pasang

1. Salin folder `middleware/printer-connector` ke PC gudang, mis. `C:\KN\printer-connector`.
2. Di ERP (admin): **Pengaturan → Perangkat RFID → Perangkat Baru**, tipe *Printer RFID (cetak tag)*, gudang yang
   benar → **Buat Kunci**. Key **hanya tampil sekali** — catat langsung ke tempat aman. Satu perangkat ERP per printer
   fisik; key hilang = **Ganti Kunci**, bukan perangkat baru. Atur **Kemampuan** printer di profil (RFID saja untuk
   media 70 × 22 berinlay).
3. Simpan key **di luar berkas konfigurasi**: variabel lingkungan layanan (NSSM `AppEnvironmentExtra`) **atau** berkas
   `keys\<nama-printer>.key` yang aksesnya dibatasi (Properties → Security: hanya SYSTEM + Administrators).
4. Buat `C:\ProgramData\KN-Printer-Connector\config.json` dari `config.example.json`.
5. Periksa tanpa mencetak (PowerShell Administrator, key diisi di jendela itu):
   ```
   cd C:\KN\printer-connector
   $env:KN_PRN_RCM1_KEY = "<key>"
   python -m kn_printer_connector check --config C:\ProgramData\KN-Printer-Connector\config.json
   ```
   Harus: `ERP ok — device …`, `ERP telemetri (POST) ok`, `printer: ready` (mode `hs`) atau `printer: unknown
   status_mode none …` (mode `none`). `check` juga memperingatkan bila dpi printer (`~HI`) atau panjang label terukur
   (`~HS`) tidak cocok dengan profil ERP.
6. Atur **profil printer** di ERP (*Tag RFID → Antrean Printer → Profil & kalibrasi*, admin): dpi, geser, posisi
   inlay (`^RS`), laporan encode. Jangan menyalakan "tanpa laporan encode, anggap tertulis".

### Sebagai layanan Windows (NSSM, disarankan)

PowerShell *Run as Administrator* dari folder connector:

```
.\install\install-service-nssm.ps1 -Python "C:\Program Files\Python311\python.exe" -Nssm "C:\Tools\nssm.exe"
C:\Tools\nssm.exe set KNPrinterConnector AppEnvironmentExtra KN_PRN_RCM1_KEY=<key-1> KN_PRN_SOR1_KEY=<key-2>
Start-Service KNPrinterConnector
```

- Skrip membaca `data_dir` dari config dan **membuat** folder `<data_dir>\logs` (log layanan `service-stdout.log` /
  `service-stderr.log` di sana, di samping `connector.log`) sebelum layanan pertama kali jalan.
- **Semua key dalam SATU perintah `AppEnvironmentExtra`** — perintah kedua **menimpa** yang pertama (printer yang
  key-nya hilang dilewati dan tercatat di log, printer lain tetap jalan). Skrip mencetak perintah lengkapnya dari
  daftar `device_key_env` di config.
- Layanan mulai otomatis saat PC menyala dan dimulai ulang bila berhenti. Saat dihentikan (`Stop-Service`), label yang
  sedang dicetak **ditunggu selesai dan dicatat** (≤ `outcome_timeout_s`, bawaan 45 dtk; NSSM memberi 75 dtk).
- **Jangan menjalankan `run` manual bersamaan dengan layanan** (dua instance = instance kedua diblokir ERP dan
  berulang menulis peringatan). Untuk uji manual: `Stop-Service KNPrinterConnector` dulu.

### Alternatif: Task Scheduler

Buat tugas "At startup", akun SYSTEM, *Run whether user is logged on or not*, aksi:
`C:\KN\printer-connector\install\run-connector.cmd` (atur `PYTHON` dan `KN_CONNECTOR_CONFIG` di berkas itu atau
di variabel lingkungan sistem). Skrip mengulang connector bila berhenti.

## Berkas & log

| Lokasi | Isi |
|---|---|
| `<data_dir>\<printer>\ledger.sqlite3` | ledger per printer (niat, start, kirim, hasil, laporan) — **jangan dihapus** saat update |
| `<data_dir>\<printer>\connector.lock` | kunci satu-instance |
| `<data_dir>\logs\connector.log` | log berotasi (5 MB × 10); device key disamarkan |
| `<data_dir>\logs\service-*.log` | keluaran layanan NSSM |

## Operasi harian & gangguan

| Kejadian | Perilaku connector | Tindakan orang |
|---|---|---|
| Kertas/ribbon habis, kepala terbuka | job baru tidak diklaim; label yang sedang tertahan ditunggu sampai 10 menit dengan **lease diperpanjang** (tidak muncul "klaim habis"); status printer dilaporkan | pasang media / tutup kepala — cetak lanjut sendiri |
| Printer tidak siap lama (> 5 menit) sebelum label pertama job | klaim job dilepas (tidak diperpanjang) supaya printer lain bisa mengambil | periksa printer |
| Printer mati / kabel LAN lepas | tidak ada label baru dimulai; label yang terputus di tengah → "tidak pasti" | nyalakan printer; tinjau label "tidak pasti" di ERP |
| Internet gudang putus | antrean tertahan; hasil disimpan lokal; dicoba ulang dengan jeda bertahap (maks 60 dtk) | tidak perlu apa-apa; cek internet cadangan |
| Perangkat dinonaktifkan / key dirotasi di ERP | tidak ada label baru; hasil **disimpan** dan dikirim ulang setelah aktif / key benar | **untuk menghentikan printer, hentikan connector** (`Stop-Service`), jangan menonaktifkan perangkat |
| Operator membatalkan label yang belum dicetak (**Batalkan** di ERP) | connector menerima perubahan revisi, label yang dibatalkan dilewati, sisa job lanjut | — |
| PC mati/restart di tengah cetak | saat hidup lagi: label yang terkirim tanpa hasil → "tidak pasti", **tidak dicetak ulang** | tinjau di ERP (pindai label dengan C5) |
| Encode gagal (VOID) | label dilaporkan **gagal** | musnahkan label VOID; di ERP pilih *Cetak ulang dengan EPC baru* |
| Dua connector memakai key sama | instance kedua mendapat `instance_blocked`: peringatan "Instance lain memakai key printer ini …", tidak mencetak dan **tidak menghubungi printer** | hentikan salah satu |
| Mode `none`: printer tidak membalas apa pun (2 label RFID berturut) | job dihentikan, tidak ada label baru sampai restart; kartu printer ERP menulis alasannya | periksa printer (kertas/ribbon/jeda), **kosongkan buffer printer** (matikan-nyalakan) **sebelum** memilih "Cetak ulang EPC baru" di ERP, lalu restart connector |
| Job dihentikan saat label sudah di-start tetapi belum dikirim | label itu dilaporkan **gagal, `never_sent`** (chip tidak ditulis) | cetak ulang dengan EPC baru |

**Cetak ulang teks** (teks rusak, chip baik) dan **ganti tag** (EPC baru) dibuat di ERP; connector hanya menjalankan
job yang diterbitkan ERP — ia tidak pernah membuat EPC atau memutuskan cetak ulang sendiri.

## Simulator printer (tanpa perangkat)

```
python -B simulator/zpl_printer_sim.py --port 9100 --encode-fail 3,6 --paper-out-after 5
```

Lalu arahkan `host` printer di config ke `127.0.0.1`. Gangguan lain: `--hang 9` (label macet), `--drop-at 4`
(koneksi putus), `--duplicate-results`, `--status-mute` (tidak menjawab `~HS`; gladi `status_mode: "none"`),
`--readback-mute` (tidak menjawab `^HV`), `--never-busy`. Simulator meniru bahasa ZPL, **bukan** bukti perilaku
CP30EN.

## Uji

```
python -m pytest -q tests                 # connector + simulator + ERP tiruan (tanpa backend), ±2 menit
```
Uji ujung-ke-ujung dengan ERP sungguhan: `backend/tests/test_prep_f_connector_e2e.py` (jalankan di kontainer backend).

## Update & copot

- Update: hentikan layanan, ganti folder kode, **biarkan `data_dir`** (ledger) apa adanya, jalankan lagi.
- Copot: `nssm remove KNPrinterConnector confirm`. Simpan `data_dir` bila masih ada hasil yang belum terlapor
  (`ledger` → `pending_results` harus 0).
