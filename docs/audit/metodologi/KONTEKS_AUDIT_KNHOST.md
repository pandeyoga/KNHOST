# Konteks audit KNHOST (draf, menunggu prompt lanjutan pemilik)

**Status: konteks sedang dikumpulkan. Audit belum dimulai.** Pemilik (22 Des 2026) menyampaikan bahwa permintaannya
akan datang dalam lebih dari satu prompt. Berkas ini menampung apa yang sudah diterima, supaya tidak hilang bila
percakapan diringkas.

## Permintaan pemilik

Pesan 22 Des 2026, disalin apa adanya:

> lakukan audit dan buat laporan lengkap untuk ditindak lanjuti membuat plan perbaikan dengan cara ini, selain itu
> lakukan audit penuh juga terhadap ui ux dan ui komponen karena saya melihat masih banyak cacat tampung dulu
> kontenksnya ini akan lebih dari satu promnt

Dari pesan itu ada tiga keluaran:

1. **Audit data penuh** dengan metode di folder ini: `metodologi-audit-data.md` dan `prompt-audit-data.md`.
   Isinya dua putaran, verifikasi adversarial, dan konsolidasi.
2. **Audit penuh UI/UX dan komponen UI.** Pemilik melihat masih banyak cacat. Metodenya belum diberikan; mungkin
   menyusul di prompt berikutnya.
3. **Laporan lengkap yang bisa ditindaklanjuti**, sebagai dasar menyusun rencana perbaikan.

## Berkas yang diterima

| Berkas | Isi |
|---|---|
| `metodologi-audit-data.md` | Metode audit dua putaran (gejala lalu sebab dan standar), rubrik severity, FMEA, templat temuan |
| `prompt-audit-data.md` | Prompt 0 (orkestrator), Prompt 1–13, dan prompt tindak lanjut T1/T2 |

Kedua berkas diunggah dua kali dengan isi identik (md5 sama). Masing-masing hanya disimpan satu salinan.

## Usulan isi placeholder

Semua butir di bawah masih usulan dan bisa dikoreksi pemilik.

| Placeholder | Usulan untuk KNHOST | Dasar |
|---|---|---|
| `{{PROYEK}}` | Kain Nusantara ERP (KNHOST): ERP distribusi dan produksi kain multi-PT (Kanda, Sukacita, …) di Indonesia. Cakupannya penjualan/POS/CRM, gudang/roll/RFID, pembelian/makloon, keuangan (GL/AR/AP/pajak/kas-bank/antar-PT/tutup buku), dan HR-gaji. | `AGENTS.md`, `CODEBASE_MAP.md` |
| `{{REPO}}` | Worktree baca-saja dari `origin/main`; per 22 Des HEAD = `302c3e9f` | `git log origin/main` |
| `{{STACK}}` | FastAPI + MongoDB 7 (motor), React (CRA/craco, Tailwind) | `backend/`, `frontend/` |
| `{{BACKEND}}` / `{{FRONTEND}}` | `backend/` (±2.270 berkas .py) / `frontend/src` (±1.250 berkas .jsx/.tsx) | hitung `git ls-tree` |
| `{{KERJA}}` | Folder di luar repo, di scratchpad sesi | aturan metodologi §3.1 |
| `{{DB_URL}}` | `mongodb://127.0.0.1:27017` (kontainer Mongo lokal) | lingkungan sesi |
| `{{DB_TERLARANG}}` | `test_database` (DB data acuan/demo lokal) dan DB produksi VPS | `AGENTS.md` |
| `{{CARA_BOOT}}` | `backend/tests/conftest.py` + startup `server:app`; data acuan lewat `scripts/dev_restore_demo.sh` / `restore_local_demo.sh --seed-only` | `docs/LOCAL_DEV.md` |
| `{{DOMAIN_1..3}}` | Tiga domain: (1) penjualan/POS/CRM/pelanggan/harga/komisi/retur/sampel; (2) keuangan GL/AR/AP/pajak/kas-bank/antar-PT/tutup buku/HR-gaji; (3) persediaan dan produksi: gudang/roll/lot/RFID/handheld, pembelian, makloon, BS | luas kode; metodologi membolehkan 2–3 subagen statis |
| `{{FITUR_RENCANA}}` | Unit `docs/blueprint/` yang belum selesai dan spek `docs/superpowers/specs/` yang belum dibangun. Daftar persisnya perlu dikonfirmasi pemilik. | `docs/blueprint/STATUS.md` |
| `{{REGULASI}}` | UU KUP dan UU HPP 7/2021 (PPN, e-Faktur), PMK faktur pajak, PSAK pendapatan dan persediaan, UU 8/1997 Dokumen Perusahaan (retensi), UU PDP 27/2022, PP 35/2021 / BPJS / PPh 21 (penggajian) | perlu dikonfirmasi pemilik/konsultan |
| `{{BAHASA}}` / `{{TANGGAL}}` | Indonesia / 2026-12-22 | |
| `{{KELUARAN}}` | `docs/audit/data-2026-12/` (gabungan di root folder itu, rincian di `rincian/`) | Prompt 0 langkah 9 |

## Fakta topologi produksi

Dibaca dari `deploy/` di `origin/main`; bisa mengubah severity.

- MongoDB 7 berjalan **standalone**, tanpa replica set. Akibatnya transaksi multi-dokumen tidak tersedia (`deploy/docker-compose.yml`).
- Backend berjalan dengan **satu proses uvicorn**, tanpa `--workers` (`deploy/Dockerfile.backend:25`).
- Semua PT ada dalam **satu DB**. Pemisah tenant adalah `entity_id` (PT) dan lingkup data per peran. Ada pula alur antar-PT (`interco_*`).

## Bahan yang sudah ada dan wajib dibaca auditor

- **Keuangan:** `docs/finance/AUDIT_KEUANGAN_2026-11-13.md` (139 temuan) beserta bukti.
- **Pengaturan dan peran:** `docs/audit/konfigurasi-peran-2026-11-13/`, `docs/audit/permintaan-pemilik-2026-11-29/` (365 temuan analisis).
- **Pelanggan:** `docs/audit/skema-pelanggan-2026-12-11/`.
- **Sales:** `docs/audit/uji-jalan-sales-2026-12-17/` (34 temuan uji jalan Sales: izin, teks, tata letak, retur, data). Saat ini baru ada di cabang `claude/nifty-carson-jjx3c8`.
- **UI/UX:**
  - standar: `docs/KN_08_UI_UX_STANDARDS.md`, `docs/UX_USABILITY_STANDARD.md`, `docs/KN_37_STANDAR_UI_GUDANG.md`, `docs/blueprint/04_POLA_UI.md`;
  - audit sebelumnya: `docs/audit/ux-2026-10-05/`, `docs/audit/ia/`, `docs/audit/2026-11-09-wms-rfid/B1-UI-MENU-PERAN.md` dan `B4-RISET-STANDAR-UI.md`, `docs/blueprint/masukan-pemilik/2026-11-17_AUDIT_POLA_UI.md`.
- **Protokol review:** `docs/reviews/README.md`, `docs/reviews/TRACKER.md`. Status `verified`/`reopened` hanya boleh ditetapkan reviewer.

## Usulan cakupan audit UI/UX dan komponen

Belum ada metode dari pemilik. Usulan ini menunggu prompt lanjutan.

1. Inventaris komponen (`frontend/src/components`, `features/*`), dengan pemakaian dan duplikasi pola yang sama.
2. Uji di layar per peran, pada tiga lebar: 360 px (HP), 768 px, dan 1366 px. Cari konten terpotong, luapan, tombol buntu, teks mentah atau berbahasa Inggris, format angka/tanggal/persen, dan pemberitahuan yang tertutup.
3. Kesesuaian dengan standar internal (KN_08, 04_POLA_UI, glosarium KN_32) dan dengan WCAG 2.2 AA: kontras, fokus, label, dan target sentuh 44 px.
4. Pengukuran otomatis, seperti alat ukur kartu katalog HP pada audit uji jalan Sales: overflow per elemen, axe-core, dan tangkapan per layar.
5. Keluaran dengan pola sama: temuan ber-ID, bukti, akar masalah (komponen bersama vs layar), peta jalan perbaikan.

## Keputusan yang nanti perlu pemilik

- Izin menjalankan kueri agregat baca-saja di produksi (Prompt 12). **Produksi tidak disentuh tanpa izin.**
- Daftar fitur rencana yang ikut diaudit.
- Metode atau cakupan audit UI/UX bila berbeda dari usulan di atas.
- Izin commit laporan ke repo, dan cabang tujuannya.
