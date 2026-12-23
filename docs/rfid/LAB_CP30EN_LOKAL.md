# Uji meja & uji lab printer label RFID Chainway CP30EN dengan ERP lokal (runbook)

Berlaku untuk **KN Printer Connector 0.2.0-kesiapan** (`middleware/printer-connector/`) dan ERP lokal
(`docker-compose.dev.yml`). Disusun 18 Des 2026 dari audit pra-perangkat (`audit-printer.md` §3 & §5) dan riset
CP30EN. Latar: `docs/rfid/hasil/PREP-F-PRINTER-CP30EN.md` (§8 asumsi A1–A6, §11 daftar uji meja) dan README connector.
Keputusan pemilik yang mengikat: `docs/rfid/KEPUTUSAN_GATE_RFID.md` §1 (CP30EN × 2, label 70 × 22 mm, LAN ke PC
gudang, EPC dibuat sistem lalu ditulis ke chip).

**Sudah terbukti (uji alat pemilik 18 Des 2026)** — CP30EN firmware **V20.00.17**, **300 dpi**, lewat TCP 9100:

| Perintah | Balasan nyata (bingkai STX…ETX) | Arti |
|---|---|---|
| `~HI` | `CP30,V20.00.17,12,63552KB` | model CP30, firmware V20.00.17, **12 titik/mm = 300 dpi**, memori 63552 KB |
| `~HS` | `412,0,0,0241,000,0,0,0,000,0,0,0` · `001,0,0,0,1,2,6,0,00000000,1,000` · `0000,0` | tiga bingkai format Zebra: kertas ada, tidak jeda, **panjang label terukur 241 titik (≈ 20,4 mm @300 dpi)**, 0 format di buffer, kepala tertutup, ribbon ada, sisa label 0 |
| `~HQES` | `PRINTER STATUS` / `ERRORS: 0 00000000 00000000` / `WARNINGS: 0 00000000 00000000` | tanpa galat/peringatan |

Connector menafsirkan balasan ini `ready` dengan benar (uji `test_parse_real_cp30en_replies`) → **`status_mode: "hs"`
adalah jalur utama**; `"none"` hanya cadangan. **Belum terbukti:** balasan `^HV` (`EPC[…]`) lewat soket, penulisan chip
`^RFW`, VOID, posisi inlay — itu isi uji meja di bawah. Manual SDK Chainway resmi memuat padanan `^RFW`, `^RFR`+`^HV`
(baca balik dikirim ke host lewat koneksi yang sama), `^RS`, `^RW`, `^HR` (lihat §13), jadi A2 kemungkinan besar
berlaku — tetap dibuktikan di meja.

Tiga tahap, jangan dibalik:
1. **Probe mentah** (§3) — perintah satu per satu ke printer dengan `probe`, tanpa connector dan tanpa ERP. Mengulang
   `~HI/~HS/~HQES` di unit ini (bandingkan dengan tabel di atas) lalu menguji label teks dan blok RFID.
2. **Gladi dengan simulator** (§5, opsional) — alur ERP lokal ↔ connector tanpa printer.
3. **Uji lab ERP** (§6–§8) — connector ↔ ERP lokal ↔ CP30EN, satu label per job.

Semua perintah laptop di bawah dijalankan di **PowerShell** dari **root repo** kecuali disebut lain. Fungsi `PRB` dan
variabel `$env:KN_PRN_LAB_KEY` hanya berlaku di jendela tempat dibuat — jendela baru: jalankan lagi barisnya.
`-B` di setiap `python` supaya tidak ada `__pycache__` di repo.

## 0. Yang disiapkan & yang tidak boleh

| Barang | Catatan |
|---|---|
| CP30EN + adaptor daya | Unit uji: firmware V20.00.17, **300 dpi**. Catat juga serial, modul RFID dan **varian frekuensi** (Indonesia: 920–925 MHz) dari label/menu. |
| Gulungan label 70 × 22 mm berinlay + ribbon | Label berinlay umumnya *thermal transfer* (ber-ribbon). 22 mm hanya 2 mm di atas panjang minimum printer — kalibrasi gap bisa rewel. Uji 18 Des: printer mengukur **241 titik ≈ 20,4 mm** — bila gulungan memang 22 mm, kalibrasi gap ulang (§2) sampai `~HS` kolom ke-4 ≈ **260** titik; bila gulungan ternyata 20 mm, STOP & ASK (templat 70 × 22). |
| Kabel LAN | Laptop ↔ printer langsung. CP30EN unit kita tanpa WiFi. |
| Laptop | Port Ethernet (atau adaptor USB-LAN), Docker (ERP lokal), **Python 3.11+** (`python --version`). |
| Chainway C5 | Aplikasi KN terpasang & login ke ERP lokal — untuk membaca chip dan verifikasi. |
| 3–5 roll uji tanpa tag | Di gudang lab ERP lokal. |
| Daftar EPC uji | 24 hex, **unik**, awalan `FFFF` (ERP selalu membuat `E2…`, jadi tidak pernah bentrok): `FFFF261218` + 14 digit urut, mis. `FFFF26121800000000000001`, `…02`, … Satu EPC = satu label, jangan dipakai ulang. |

**Jangan:**
- **"Unduh ZPL"** job ERP lalu mengirimnya manual — job yang sama juga akan dicetak connector → EPC sama di dua chip.
  Jangan pula mengirim "ZPL contoh" profil (EPC contoh `E2000…12345678`) berkali-kali. Untuk blok RFID pakai EPC uji
  `FFFF…` di atas.
- Menyalakan **"Tanpa laporan encode: anggap chip tertulis"** di profil printer — label VOID dinyatakan sukses.
- Menjalankan `probe`/`check` ke printer saat `run` sedang mencetak. Connector menolaknya sendiri bila memakai
  `--config`; jangan memaksa lewat `--host`.
- Menonaktifkan perangkat di ERP untuk menghentikan cetak — **hentikan connector** (Ctrl+C). Hasil yang belum terkirim
  tetap disimpan, tetapi label baru tidak dimulai sampai perangkat aktif lagi.
- Menghapus ledger / mengganti `data_dir` / memakai config lain di tengah uji: itu instance connector baru, dan ERP
  menolak klaim instance baru selama instance lama masih terlihat (≤ 2 menit, `instance_blocked`). Pakai **satu config
  yang sama** untuk `check`, `run`, `ledger`, `probe`.
- Dua jendela `run` untuk printer yang sama, atau `run` manual bersamaan dengan layanan NSSM.
- Lebih dari satu perangkat ERP untuk satu printer fisik. Key hilang = **Ganti Kunci**, bukan perangkat baru.
- Membawa label uji ke gudang. Semua label uji (teks, `FFFF…`, VOID, tidak pasti) dimusnahkan sesudah dicatat.

## 1. Jaringan laptop ↔ printer (LAN langsung, IP statis)

Kabel langsung tidak punya DHCP, jadi kedua sisi diberi IP statis jaringan lokal.

Laptop (**PowerShell Administrator**):
```powershell
Get-NetAdapter                                     # nama adaptor kabel, mis. "Ethernet" atau "Ethernet 2"
New-NetIPAddress -InterfaceAlias "Ethernet" -IPAddress 192.168.50.1 -PrefixLength 24
```
Printer (layar sentuh): menu antarmuka/jaringan → Ethernet → IP statis **192.168.50.2**, mask **255.255.255.0**,
gateway kosong atau 192.168.50.1. Nama menu persis belum diketahui (utilitas Chainway menyebut
*Printer Interface → ETH → Config*) — catat jalurnya di lembar §9.

Cek dari laptop:
```powershell
Test-NetConnection 192.168.50.2 -Port 9100        # TcpTestSucceeded : True
```
**STOP S1:** `False` → periksa kabel, IP kedua sisi, antarmuka ETH di menu printer. Jangan lanjut.

## 2. Kalibrasi di menu printer (label + RFID)

Menurut panduan pihak ketiga (belum dicek di unit ini), urutannya:
1. *Settings → Printer Setup*: metode cetak **TT** (ber-ribbon) atau DT sesuai media. Catat rotasi bawaan (panduan
   menyebut **180°** — bisa membalik tata letak).
2. Bila ada pilihan bahasa/emulasi: **ZPL** (catat nilai asal).
3. *Settings → Label Setup*: tipe **GAP LABEL** → **Label Calibration**.
4. *Settings → RFID Setup → Calibration* — **ulangi setiap ganti gulungan tag**.
5. Cetak halaman uji mandiri dari menu (identitas, firmware, IP).
6. Cek panjang label terukur: `PRB --perintah "~HS"` (§3) → bingkai pertama kolom ke-4 (`0241` pada uji 18 Des).
   Media 22 mm @300 dpi ≈ **260** titik (@203 dpi ≈ 176). Selisih > ±12 titik (±1 mm) → ulangi Label Calibration
   / periksa sensor gap; `check` connector juga memperingatkannya.

## 3. Probe mentah (sebelum connector)

Dari folder connector, satu perintah per langkah, jangan digabung. Salin keluaran `repr` dan heksa **apa adanya** ke
lembar §9 (tafsiran "format Zebra" di bawahnya hanya bantuan — yang mengikat adalah bita mentahnya).
```powershell
cd middleware\printer-connector
function PRB { python -B -m kn_printer_connector probe --host 192.168.50.2 @args }
New-Item -ItemType Directory -Force C:\KN\printer-lab | Out-Null
```

| # | Perintah | Yang dicari |
|---|---|---|
| 3.1 | `PRB --perintah "~HI"` | Zebra: satu bingkai STX…ETX `model,versi,dpi,memori` |
| 3.2 | `PRB --perintah "~HS"` | Zebra: **tiga** bingkai STX…ETX (kertas habis, jeda, format di buffer, kepala terbuka, sisa label) |
| 3.3 | `PRB --perintah "~HQES"` | `PRINTER STATUS … ERRORS: … WARNINGS: …` (boleh tidak ada bila 3.2 menjawab) |
| 3.4 | label teks **tanpa RFID** (berkas di bawah) | label keluar; ukuran 70 mm, arah (rotasi?), posisi, QR terbaca HP & C5 |
| 3.5 | label teks + `~HS` dalam satu kiriman | apakah `~HS` langsung menunjukkan format di buffer / sisa label ≠ 0 (A3) |
| 3.6 | blok RFID dengan EPC uji, `--tunggu 10` | label keluar, chip berisi EPC uji (cek C5), `EPC[…]` kembali di soket? |
| 3.7 | (A6) dua koneksi bersamaan | koneksi kedua diterima? koneksi pertama diputus? |

Berkas untuk 3.4 dan 3.5 (**300 dpi** = unit uji; 203 dpi: `^PW559^LL176`):
```powershell
Set-Content -Encoding ascii -Path C:\KN\printer-lab\uji_teks.zpl -Value '^XA^CI28^PW827^LL260^FO30,30^A0N,44,36^FDUJI TEKS 1^FS^FO30,100^BQN,2,6^FDMA,RL-UJI-0001^FS^PQ1^XZ'
Set-Content -Encoding ascii -Path C:\KN\printer-lab\uji_teks_hs.zpl -Value '^XA^CI28^PW827^LL260^FO30,30^A0N,44,36^FDUJI TEKS 2^FS^PQ1^XZ~HS'
PRB --berkas C:\KN\printer-lab\uji_teks.zpl --tunggu 5
PRB --berkas C:\KN\printer-lab\uji_teks_hs.zpl --tunggu 5
```
Varian tata letak penuh: salin **ZPL contoh** dari *Profil & kalibrasi* ke berkas, **hapus** baris `^RS…`, `^RFW…`,
`^RFR…`, `^HV…`, lalu kirim dengan `--berkas`. `probe` menolak berkas yang masih berisi `^RFW` (tulis chip).

Berkas untuk 3.6 — ganti `<EPC uji>` dengan EPC `FFFF…` berikutnya dari daftar, **satu label baru tiap kali**:
```powershell
$EPC = "FFFF26121800000000000001"
Set-Content -Encoding ascii -Path C:\KN\printer-lab\uji_rfid.zpl -Value "^XA^CI28^PW827^LL260^RS8,,,1,N^RFW,H^FD$EPC^FS^RFR,H^FN9^FS^FH_^HV9,24,EPC[,]_0D_0A,L^FS^FO30,30^A0N,44,36^FDRFID $($EPC.Substring(16))^FS^PQ1^XZ"
PRB --berkas C:\KN\printer-lab\uji_rfid.zpl --tunggu 10 --izinkan-tulis-chip
```
Baca chip label itu dengan C5 (mis. sesi *Stock Opname RFID* di gudang lab — EPC uji muncul sebagai tak dikenal —
atau alat baca bawaan C5) dan catat EPC yang terbaca **persis** (24 hex? ada PC bits di depan? terpotong?). Uji juga
satu label **tanpa chip / inlay rusak** (bila ada) untuk melihat VOID dan balasannya. Menurut manual SDK, `^RS` mode
**N** *membuang* format yang gagal encode lalu lanjut ke label berikut — label gagal bisa **tidak keluar sama sekali**
(bukan pasti tercetak VOID); catat yang terjadi.

Untuk 3.7: jendela 1 `PRB --perintah "~HS" --tunggu 20` (koneksi dibiarkan terbuka), segera jendela 2
`PRB --perintah "~HS"`. Catat apakah jendela 2 tersambung & dijawab, dan apakah jendela 1 terputus.

**Titik STOP:**
- **S2 — `~HS` tidak dijawab / bukan 2–3 bingkai STX…ETX** (3.2) — **tidak terjadi pada unit uji 18 Des** (lihat tabel
  di atas). Bila terjadi pada unit lain / firmware lain: connector bawaan (`status_mode: "hs"`) **tidak akan pernah
  mencetak** dan tidak mengklaim job (aman, tetapi buntu). Lanjut dengan `"status_mode": "none"` di config §6 —
  **jangan mengubah kode**. Pada mode `none` printer tidak ditanya status apa pun, cetak hanya **disimpulkan** dari
  balasan `^HV` (label fisik belum tentu keluar), label teks selalu "tidak pasti", dan connector berhenti sendiri
  sesudah 2 label RFID berturut tanpa balasan apa pun (§12).
- **S3 — label teks 3.4 tidak keluar / isi berupa teks ZPL mentah / sampah**: printer tidak memakai emulasi ZPL.
  **STOP & ASK** (arsitektur TSPL/driver Windows = keputusan pemilik).
- **S4 — 3.6: label keluar tetapi C5 tidak membaca EPC uji** (EPC pabrik / kosong): perintah RFID ZPL tidak berlaku.
  Ulangi sekali sesudah RFID Calibration; tetap gagal → **STOP & ASK**.
- **S5 — 3.6: `EPC[…]` tidak pernah kembali dalam 10 dtk** (tetapi C5 membaca EPC uji dengan benar): connector tetap
  bisa dipakai, tetapi **setiap label RFID akan "tidak pasti"** (chip tidak terbukti oleh printer). Label diverifikasi
  dengan C5 lewat jalur tindak lanjut ERP (§8). Catat; **jangan** menyalakan "anggap tertulis".
- **S6 — EPC yang dibaca C5 / balasan `EPC[…]` berbeda dari EPC uji** (PC bits, terpotong, terbalik): connector akan
  menilai **semua** label "gagal". **STOP & ASK**.

## 4. ERP lokal & perangkat printer

```powershell
docker compose -f docker-compose.dev.yml up -d
```
Backend dev terikat **`127.0.0.1:8001`** (`docker-compose.dev.yml`) → **connector harus jalan di laptop yang sama**,
`erp_url` `http://localhost:8001/api` (connector menerima `http://` hanya untuk localhost/IP LAN). Login web
`http://localhost:3000` sebagai admin (sandi akun demo: `docs/LOCAL_DEV.md`).

1. **Antrean bersih dulu.** Begitu `run` jalan dengan ledger kosong, connector langsung mengklaim job terbuka
   **tertua** di gudang printer — termasuk job lama sisa uji. Pilih gudang lab tanpa job terbuka (*Tag RFID →
   Antrean Printer*, saringan "Sedang berjalan" = 0), atau batalkan job/label yang masih menunggu dengan tombol
   **Batalkan** di Antrean Printer, atau pulihkan data acuan (`bash scripts/dev_restore_demo.sh` di Git Bash —
   **menghapus DB lokal**, keputusan pemilik).
2. **Daftarkan printer**: *Pengaturan → Perangkat RFID → Perangkat Baru* → tipe *Printer RFID (cetak tag)*, gudang
   lab → **Buat Kunci** → salin key (tampil sekali) ke pengelola sandi.
3. **Kemampuan RFID saja**: *Tag RFID → Antrean Printer → kartu printer → Profil & kalibrasi* → **Kemampuan**: centang
   hanya **RFID** (tanpa QR — job Label QR 58 × 40 tidak boleh ke media 70 × 22). Bila ERP lokal belum punya kotak
   centang itu, pakai API (PowerShell; tambah header `X-Entity-Id` bila ditolak karena entitas):
   ```powershell
   $api = "http://localhost:8001/api"
   $tok = (Invoke-RestMethod -Method Post "$api/auth/login" -ContentType "application/json" -Body (@{email="admin@kainnusantara.id"; password="<sandi akun demo>"} | ConvertTo-Json)).token
   $h = @{ Authorization = "Bearer $tok" }
   (Invoke-RestMethod "$api/rfid/devices" -Headers $h).devices | ? type -eq printer | select id, code, name, warehouse_id
   $dev = "<id printer>"; $cur = Invoke-RestMethod "$api/rfid/printers/$dev/profile" -Headers $h
   $body = @{ profile = $cur.profile; connection = $cur.connection; capabilities = @("rfid") } | ConvertTo-Json -Depth 6
   Invoke-RestMethod -Method Put "$api/rfid/printers/$dev/profile" -Headers $h -ContentType "application/json" -Body $body
   ```
4. **Profil & kalibrasi**: dpi **300** (unit uji 18 Des; `check` memperingatkan bila profil ≠ `~HI`); tinggi label
   22 mm; laporan encode **`hv`** (satu-satunya jalur yang bisa mengonfirmasi chip — `rv` saja selalu "tidak pasti");
   percobaan encode **1**; mode galat **N**; posisi inlay kosong (bawaan printer) sampai RFID Calibration terbukti;
   "anggap tertulis" **mati** (connector juga mengabaikannya untuk label RFID). Perubahan profil hanya berlaku untuk
   job yang belum diklaim.

## 5. Gladi dengan simulator (opsional, tanpa printer)

Jendela 1 (dari `middleware\printer-connector`):
```powershell
python -B simulator\zpl_printer_sim.py --port 9101            # tambah --status-mute untuk gladi mode none
```
Config gladi = config §6 dengan `"host": "127.0.0.1", "port": 9101` (dan `"status_mode": "none"` bila
`--status-mute`), `data_dir` **terpisah** (mis. `C:\KN\printer-lab\gladi`). Membuktikan alur ERP lokal ↔ connector
sebelum perangkat. Simulator bukan bukti perilaku CP30EN. Hapus folder gladi sesudahnya; jangan dipakai untuk §6.

## 6. Connector di laptop

Config di luar repo, `C:\KN\printer-lab\config.json` (`status_mode` **`"hs"`** — terbukti pada unit uji; `"none"` hanya
bila 3.2 pada unit lain tidak menjawab tiga bingkai):
```json
{"erp_url": "http://localhost:8001/api", "data_dir": "C:\\KN\\printer-lab\\data", "log_level": "INFO",
 "http_timeout_s": 15,
 "printers": [{"name": "CP30EN-LAB-1", "host": "192.168.50.2", "port": 9100, "status_mode": "hs",
               "device_key_env": "KN_PRN_LAB_KEY"}]}
```
```powershell
cd middleware\printer-connector
$env:KN_PRN_LAB_KEY = "<key>"
python -B -m kn_printer_connector check  --config C:\KN\printer-lab\config.json
python -B -m kn_printer_connector run    --config C:\KN\printer-lab\config.json     # jendela sendiri; Ctrl+C berhenti
```
`check` harus menulis `ERP ok — device … kemampuan ['rfid']`, `ERP telemetri (POST) ok`, lalu `printer: ready`
(mode `hs`) atau `printer: unknown status_mode none …` (mode `none`), dan `~HI: CP30,V20.00.17,12,63552KB`. Baris
`PERINGATAN: printer 300 dpi (~HI), profil ERP 203 dpi` atau `PERINGATAN: panjang label terukur … ≈ 20.4 mm, profil
22.0 mm` → perbaiki profil / kalibrasi gap dulu. `printer: unknown … tidak menjawab ~HS` pada mode `hs` = S2 → ganti
ke `none`.

Jendela lain (jangan `check`/`probe` ke printer selama `run` mencetak — `check` otomatis melewati printer):
```powershell
python -B -m kn_printer_connector ledger --config C:\KN\printer-lab\config.json
Get-Content C:\KN\printer-lab\data\logs\connector.log -Tail 50 -Wait
```
Ledger: `C:\KN\printer-lab\data\CP30EN-LAB-1\ledger.sqlite3`. Perilaku yang wajar:
- Printer tidak siap (mode `hs`) → tidak mengklaim job (log `status printer: …`); job tetap "Antre".
- Peringatan `Instance lain memakai key printer ini …` → ada `run` lain / config lain untuk key ini: hentikan.
- `Perangkat printer ditolak ERP (401/403 …)` → key salah atau perangkat nonaktif: label baru tidak dimulai, hasil
  disimpan; perbaiki key / aktifkan perangkat, connector lanjut sendiri.

## 7. Job uji — satu label per job selama kalibrasi

*Tag RFID → Cetak & Verifikasi* → gudang lab → centang **1 roll** → **Cetak label RFID (1)** → periksa dialog konfirmasi
(printer tujuan & statusnya, pratinjau label) → **Cetak 1 label RFID**. Satu label per job supaya tiap
perubahan profil diuji di job baru. Amati di *Antrean Printer*: status job, bukti per label (sumber, EPC baca balik,
detail), kartu kesehatan printer/connector; di log connector: `klaim job …`, `label …: cetak=… encode=…`. Catat waktu
dari klaim sampai hasil (mode `hs` dengan `^HV`: ± 1–3 dtk; tanpa `^HV`: ± 3,5 dtk "tidak pasti"; mode `none`:
`settle_s` 4 dtk).

Hasil yang mungkin per label RFID:

| Keadaan printer | Hasil di ERP |
|---|---|
| `^HV` kembali dengan EPC label itu | **Tercetak & chip terkonfirmasi** |
| `^HV` kembali kosong / EPC lain, atau `^RVE` melaporkan `-` | **Gagal** (VOID / tidak keluar) — musnahkan |
| Hanya `^RVE` `+` (tanpa `^HV`) | **Tidak pasti** — `^RVE` tidak membawa EPC, bukan bukti chip |
| Mode `none`: `^HV` cocok | chip terkonfirmasi; cetak **disimpulkan** dari baca balik (periksa label fisik) |
| `^HV` tidak pernah kembali (S5) | **Tidak pasti** → verifikasi C5 (§8) |
| Hanya balasan basi label sebelumnya | **Tidak pasti** (ditandai "basi" di bukti), bukan gagal |
| Koneksi putus / connector dihentikan paksa / galat connector sesudah kirim | **Tidak pasti**, tidak pernah dicetak ulang otomatis |
| Mode `hs`: printer tidak pernah terlihat sibuk dan tanpa balasan | cetak **tidak pasti** |

## 8. Tindak lanjut & verifikasi C5

- Job yang semua labelnya terkonfirmasi → C5 *Verifikasi cetak* → pilih job → pindai label → selesai.
- Label **tidak pasti** (S5 atau gangguan): dengan perbaikan ERP kesiapan-printer, job ber-label tindak lanjut RFID
  juga muncul di C5 *Verifikasi cetak*; label itu tampil sebagai **periksa**. Pindai dengan C5 → EPC yang terbaca
  perangkat menjadi bukti → di web *Antrean Printer → Perlu tindak lanjut → Tinjau* → **Tercetak & chip terbaca**
  (keputusan operator, tidak otomatis). EPC yang diketik/ditempel manual **bukan** bukti.
- **"Tandai Tercetak" (aturan baru, paket RFID A–D 20 Des 2026):** untuk job **tag RFID** hanya dengan izin
  persetujuan gudang (`wms.approve`), dengan konfirmasi + alasan, dan **ditolak `409 PRINTER_ACTIVE`** selama printer RFID
  gudang itu ber-connector aktif (terlihat ≤ 5 mnt) — biarkan printer mencetak & membaca balik chip; untuk menghentikan
  label pakai *Batalkan label menunggu*. Hanya bila connector mati (mis. dicetak di printer lain) tombol muncul; tag tetap
  `pending_print` sampai EPC terbaca C5. Job Label QR / cetak ulang teks: izin pindai seperti dulu.
- Label **gagal** / VOID → musnahkan; di ERP *Cetak ulang dengan EPC baru* bila roll masih butuh label. Label yang
  buktinya `never_sent` ("label TIDAK dikirim ke printer") memang tidak pernah sampai ke printer — chip tidak ditulis.
- **Mode `none`: sebelum "Cetak ulang dengan EPC baru", kosongkan buffer printer** (matikan-nyalakan printer, atau
  batalkan semua format dari panel). Tanpa itu format lama yang masih antre di printer ikut tercetak begitu kertas
  dipasang → label ber-EPC pensiun + label pengganti (merah `UNKNOWN_EPC` di gerbang bila tertempel). `~JA` (Zebra:
  batalkan semua format) boleh dicoba lewat `PRB --perintah "~JA"` — belum terbukti di CP30EN.

## 9. Lembar catat per asumsi

Isi satu baris per pengamatan; lampirkan keluaran `probe` (repr + heksa) dan potongan `connector.log`.

| # | Asumsi | Diuji di | Hasil mentah | Kesimpulan |
|---|---|---|---|---|
| A1 | ZPL lewat TCP 9100; `~HS`/`~HQES`/`~HI` berformat Zebra | §1, 3.1–3.3 | **18 Des: terbukti** (tabel di awal) | `status_mode` = **hs** |
| A2 | `^RS8`, `^RFW,H`, `^RFR,H`+`^HV` (balasan `EPC[…]` di soket yang sama); gagal encode = VOID | 3.6, §7 | | `encode_report` = hv / tidak pasti |
| A3 | `~HS` langsung menunjukkan format yang baru diterima | 3.5, §7 (bukti `busy_observed`) | | |
| A4 | Lebar huruf font 0 ≈ 0,62 × lebar; QR v1–2 terbaca di 15–16 mm; `^CI28` & `^FDMA,` diterima | 3.4, §7 | | |
| A5 | Media 70 × 22 berinlay, satu label per item; posisi inlay `^RS p`; rotasi | §2, 3.4, 3.6 | | |
| A6 | Satu koneksi TCP sekaligus cukup; perilaku koneksi kedua | 3.7 | | |

Catat juga: identitas unit (model, serial, firmware, dpi, varian frekuensi, modul RFID), jalur menu IP & kalibrasi,
waktu per label, label VOID, EPC terbaca C5 per label uji, keterbacaan QR/teks, dan butir PREP-F §11. Bandingkan
dengan tabel perilaku di audit (`audit-printer.md` §3).

## 10. Berhenti & bersih

1. **Ctrl+C** di jendela `run`. Label yang sedang dicetak ditunggu selesai dan dicatat (≤ 45 dtk) — tunggu sampai log
   menulis `selesai`. Menutup jendela paksa di tengah label = label itu "tidak pasti" saat start berikut.
2. `ledger` → `pending_results` harus **0** (bila belum: jalankan `run` lagi sebentar sampai terkirim).
3. Job/label lab yang masih menunggu: **Batalkan** di Antrean Printer.
4. Musnahkan semua label uji. Simpan `C:\KN\printer-lab\` (ledger + log = bukti uji) sampai lembar §9 selesai.
5. Kembalikan adaptor laptop ke DHCP (PowerShell Administrator):
   ```powershell
   Remove-NetIPAddress -InterfaceAlias "Ethernet" -IPAddress 192.168.50.1 -Confirm:$false
   Set-NetIPInterface -InterfaceAlias "Ethernet" -Dhcp Enabled
   ```

## 11. Produksi (PC gudang) — ringkas

- **Urutan deploy: ERP baru (perbaikan kesiapan printer) DULU, baru connector 0.2.0.** Connector ini mengikuti kontrak
  ERP baru (404 `JOB_NOT_FOUND`, `revision` di status attempt, `instance_blocked`). Terhadap ERP lama: hasil job yang
  dijawab 403 "bukan milik gudang" dianggap perangkat ditolak (semua label baru tertahan) dan status attempt tanpa
  `revision` membuat job dilepas sesudah 5× `VERSION_CONFLICT`.
- **Python 3.11+ "Install for all users"** (`C:\Program Files\Python311\python.exe`); folder kode mis.
  `C:\KN\printer-connector`; config `C:\ProgramData\KN-Printer-Connector\config.json`.
- `erp_url` **`https://<domain VPS>/api`** — `http://` ke domain ditolak connector (Caddy mengalihkan dan semua POST
  gagal); `verify_tls: true`; **jam Windows tersinkron** (`w32tm /query /status` — TLS gagal bila jam meleset); bila
  ada proksi: `HTTPS_PROXY` di lingkungan layanan.
- IP printer lewat DHCP reservation di router gudang; `status_mode` sesuai hasil uji meja.
- Pasang layanan (PowerShell Administrator, dari folder kode):
  ```powershell
  .\install\install-service-nssm.ps1 -Python "C:\Program Files\Python311\python.exe" -Nssm "C:\Tools\nssm.exe"
  C:\Tools\nssm.exe set KNPrinterConnector AppEnvironmentExtra KN_PRN_RCM1_KEY=<key-1> KN_PRN_SOR1_KEY=<key-2>
  Start-Service KNPrinterConnector
  ```
  Skrip membuat folder `<data_dir>\logs` sendiri. **Semua key dalam satu perintah** `AppEnvironmentExtra` (perintah
  kedua menimpa yang pertama).
- `check`/`ledger` dari **PowerShell Administrator** (isi `$env:<variabel key>` di jendela itu untuk `check`).
- **Jangan pernah** menjalankan `run` manual bersamaan dengan layanan. Menghentikan printer = `Stop-Service`, bukan
  menonaktifkan perangkat. Update = hentikan layanan, ganti folder kode, `data_dir` dibiarkan, jalankan lagi.

## 12. Gangguan

| Gejala | Tindakan |
|---|---|
| `check`: `ERP GAGAL … REDIRECT … mengalihkan` | `erp_url` salah skema/alamat — pakai alamat akhir `https://…/api` |
| `check`: `ERP GAGAL (POST telemetri)` padahal GET ok | proksi/firewall menolak POST — periksa proksi, `HTTPS_PROXY` |
| `check`: `printer: offline … tidak tersambung` | §1 (kabel, IP, `Test-NetConnection … -Port 9100`) |
| `check` (mode hs): `printer: unknown … tidak menjawab ~HS` | S2 → `"status_mode": "none"` |
| `run` tidak pernah mengklaim job | printer tidak siap (mode hs), kemampuan printer tidak cocok jenis job, atau gudang printer ≠ gudang job |
| Log: `Instance lain memakai key printer ini` | ada connector lain dengan key sama (jendela lain / layanan / config lain) — hentikan salah satu |
| Log: `Perangkat printer ditolak ERP (401 …)` / `(403 …)` | key salah (Ganti Kunci → perbarui `$env:…`) / perangkat nonaktif (Aktifkan) |
| Semua label "tidak pasti" | S5 (`^HV` tidak kembali), profil laporan encode hanya `rv`, atau printer tidak pernah terlihat sibuk — verifikasi C5 (§8) |
| Log: `mode status none: 2 label RFID berturut tanpa balasan … pengiriman DIHENTIKAN` | printer jeda / kertas / ribbon habis (mode none tidak melihatnya). Periksa printer, **kosongkan buffer** (matikan-nyalakan), lalu restart connector (Ctrl+C → `run` lagi / `Restart-Service`) |
| `check`: `PERINGATAN: printer 300 dpi … profil ERP 203 dpi` | ubah dpi di *Profil & kalibrasi* |
| `check`: `PERINGATAN: panjang label terukur …` | kalibrasi gap (§2 langkah 3 & 6) atau periksa ukuran gulungan |
| Semua label "gagal" | S6 (EPC baca balik berbeda) — STOP & ASK |
| `ledger`/`check`: ledger tidak terbuka | jalankan PowerShell sebagai Administrator (ledger layanan milik SYSTEM) |

## 13. Catatan dari manual "ZPL Windows SDK" Chainway (v1.4.2.4)

Dibaca 18 Des 2026 (hanya `Doc/ZPL Windows SDK Manual.pdf`; DLL/contoh tidak dijalankan). Manual disusun dari ZPL
Programming Guide Zebra; perintah mentahnya tidak selalu disebut.
- Koneksi `NET,<ip>,9100` (port bawaan 9100) — sesuai connector.
- Tulis chip `ZPL_RfidWrite` ≈ `^RFW,<A/H/E>,…` (blok 1 = EPC, `A` = EPC + atur PC bits); baca `ZPL_RfidRead` ≈ `^RFR`
  + `^HV`, dan hasil baca **dikirim ke host lewat koneksi yang sama** sesudah format selesai → `encode_report: hv`
  paling mungkin bekerja (A2).
- `ZPL_RfidSetParameters(jumlah tag 1–10, aksi galat N/P/E)` ≈ `^RS`: **N = format yang gagal dibuang, lanjut label
  berikut** (label gagal bisa tidak keluar), P = jeda, E = mode galat.
- `^RR` jumlah percobaan, **`^RW` daya baca/tulis** (antena 1/2), **`^HR` kalibrasi posisi transponder** (F0…/B0…B30,
  otomatis/manual), `^HL` log ke host, `^RB` struktur data, `^RZ`/`^RL` password/kunci chip. `probe` menolak `^RW`,
  `^RB`, `^RZ`, `^RL` (dan `^RFW`, `^WT`) tanpa `--izinkan-tulis-chip`; kalibrasi tetap lewat menu layar (§2) kecuali
  diputus lain.
- `ZPL_GetPrinterStatus` memakai kode SDK sendiri (0 siaga, 1 kertas habis, 2 tutup terbuka, 4 timeout, 8 suhu tinggi,
  16 ribbon habis) — connector tidak memakainya; connector memakai `~HS`/`~HQES` yang terbukti dijawab unit ini.
