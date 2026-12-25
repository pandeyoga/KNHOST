# AGENTS.md — Kain Nusantara ERP (KNHOST)

Panduan bersama untuk agent coding (Codex, Claude Code, dll.) di repo ini.
Bahasa kerja proyek: **Bahasa Indonesia** (UI, dokumen, pesan commit).

## Mulai dari sini
1. `docs/KN_00_AGENT_QUICK_START.md` — titik masuk wajib (urutan baca, gate, STOP & ASK).
2. `memory/PRD.md` — apa yang sudah ada · `plan.md` — pekerjaan berjalan.
3. Handoff sesi terakhir: catatan teratas `SESSION_HANDOFF.md` dan `memory/SESSION_HANDOFF.md`.
4. `CODEBASE_MAP.md` — peta modul; `ENTITY_REGISTRY.md` — koleksi & entitas.

Dokumen lama ditulis untuk lingkungan Emergent (path `/app/...`, `supervisorctl`).
Terjemahan untuk lingkungan lokal ada di bawah.

## Aturan tetap: satu aturan, satu pintu
Berlaku untuk semua AI dan orang yang mengubah kode di sini (pemilik, 25 Des 2026).
* **Cari dulu, baru menulis.** Sebelum menulis aturan baru, cari yang sudah ada: `memory/INVARIANTS.md`, `CODEBASE_MAP.md`,
  `backend/services/`, `docs/blueprint/02_STANDAR.md`. Aturan yang sama tidak boleh ditulis dua kali.
* **Satu pintu.** Stok, uang, status, dan persetujuan hanya diubah lewat pintunya di `backend/services/`. Layar dan rute hanya
  memanggilnya.
* **Jawab sebelum menulis kode:** tempat mana lagi yang melakukan atau membaca hal yang sama; apa jadinya kalau dibatalkan, ditolak, baru
  sebagian, diubah belakangan, dua orang bersamaan, server mati di tengah, data lama, dan bulan sudah ditutup; layar, cetakan,
  unduhan, dan laporan mana yang ikut berubah.
* **Setiap aturan baru punya pemeriksa otomatis** yang gagal bila dilewati (`scripts/guardrails/verify_*.py` atau uji), didaftarkan di
  `scripts/gate.sh` dan dicatat di `memory/INVARIANTS.md`.
* **Uji yang gagal dulu.** Untuk uang dan stok, uji juga dua orang bersamaan dan proses yang mati di tengah, di MongoDB asli.
* **Tebakan ditulis sebagai keputusan** yang bisa diubah pemilik, bukan disembunyikan di kode.
* **Laporkan apa adanya:** yang gagal, yang dilewati, dan yang belum diuji. Perubahan uang, stok, dan akses ditinjau oleh yang bukan
  pembuatnya.

## Review aktif
Alur serah-terima: **review (Codex) → `docs/reviews/<tanggal>/` → implementasi (Claude Code)
→ bukti di `docs/reviews/<tanggal>/hasil/` + `docs/reviews/TRACKER.md` → validasi (Codex)**.
* Protokol & arti status: `docs/reviews/README.md`. Tracker tunggal: `docs/reviews/TRACKER.md`.
* Paket aktif: `docs/reviews/2026-10-20/` (FE baseline `8dab383`, AUD baseline `63c38bd`).
* Implementer paling jauh menetapkan `implemented_pending_review`; `verified`/`reopened`
  hanya oleh reviewer. Cek ulang setiap temuan di `HEAD` sebelum mengubah kode.
* Isi paket review adalah arsip — jangan dihapus/diubah; tulis hasil di `hasil/`.

## Middleware & gate RFID
* Sebelum menyentuh `middleware/` (U300 Reader Agent), logika gate (`gate_evaluator`, `rfid_ingest_service`,
  `rfid_service`) atau patch `middleware/u300-erp-integration-0.5.0/`: baca **`docs/rfid/KEPUTUSAN_GATE_RFID.md`**
  (bacaan nyasar, photo-eye, fakta lapangan pemilik, keputusan K-RFID-01…10) dan audit kode Kubus
  **`docs/rfid/AUDIT_MIDDLEWARE_RFID_2026-11-08.md`** (temuan AUD-MW-xx, peta K-RFID-07).
* Pemilik: soal bacaan nyasar & photo-eye diselesaikan dulu sebelum membangun/merevisi — butir terbuka = STOP & ASK.

## Keuangan
* Sebelum mengubah jurnal/buku besar (`gl_service`), buku pembantu (piutang, hutang, kas, kontrabon), antar-PT
  (`interco_*`, `consolidation_service`), tutup buku, atau nilai persediaan ↔ jurnal: baca
  **`docs/finance/AUDIT_KEUANGAN_2026-11-13.md`** (139 temuan, bukti uji di `bukti-2026-11-13/`, peta sumber-kebenaran, gap vs ERP
  matang, rekomendasi database, keputusan pemilik §10, kueri cek data §12). Analisis kode di `cd6963a` — cek ulang
  di `HEAD` sebelum memperbaiki.
* Rancangan dan alasannya: **`docs/finance/rencana-2026-11-13/`** (menu `01`, paket kerja `02`, aturan modul baru `04`,
  insentif, piutang, pajak & pembayaran, asisten keuangan, HR & penggajian `05`–`09`). Untuk **mengerjakan**, pakai
  `docs/blueprint/` (bagian di bawah): spesifikasi unit di sana lebih rinci dan lebih baru; `03` dan `10` di folder
  rencana sudah digantikan `docs/blueprint/00_ATURAN_EKSEKUSI.md` dan `01_KEPUTUSAN.md`.

## Blueprint eksekusi
* Pekerjaan perbaikan dan modul baru dijalankan dari **`docs/blueprint/`**: mulai di `README.md`, ikuti putaran kerja di
  `00_ATURAN_EKSEKUSI.md`, ambil unit `siap` teratas di `STATUS.md`, kerjakan spesifikasinya di `unit/<ID>.md`.
  Standar wajib (posting, pengaturan, izin, layar, uji) ada di `02_STANDAR.md`; keputusan pemilik di `01_KEPUTUSAN.md`.
* Wewenang ditentukan **izin**, bukan nama peran; nilai aturan bisnis adalah **pengaturan**, bukan konstanta
  (`02_STANDAR.md` §2–§3). Dasar: **`docs/audit/konfigurasi-peran-2026-11-13/`** (audit Pusat Pengaturan, peran kustom,
  konfigurasi perusahaan — dijalankan terhadap aplikasi utuh; skrip di `bukti/`).
* Titik henti (jalur produksi, data nyata, isi tabel peraturan, dan lain-lain) = STOP & ASK: `00_ATURAN_EKSEKUSI.md` §6.

## Lingkungan lokal (Docker)
Lengkapnya: `docs/LOCAL_DEV.md`. Ringkas:

```bash
docker compose -f docker-compose.dev.yml up -d            # mongo + backend :8001 + frontend :3000
docker compose -f docker-compose.dev.yml exec backend bash  # di dalamnya repo = /app
```
* Backend (`uvicorn --reload`) dan frontend (`craco start`) hot reload dari folder repo.
* `supervisorctl restart backend` → `docker compose -f docker-compose.dev.yml restart backend`.
* Script Python/Bash dijalankan **di dalam container backend**:
  `docker compose -f docker-compose.dev.yml exec backend python /app/scripts/<script>.py`.
* Data acuan (sama dengan yang dipakai reviewer): `bash scripts/dev_restore_demo.sh` dari host.
* Login demo: `admin@kainnusantara.id` / `demo12345` — **semua** akun seed (akun peran data acuan,
  `wh.admin@`, tombol login cepat) memakai sandi yang sama `demo12345`.
* `backend/.env` & `frontend/.env` tidak di-commit. Jangan pernah commit kunci/rahasia.

## Aturan kerja
* Line ending **LF** (repo: `core.autocrlf=input`). File `.sh` ber-CRLF gagal di container.
* Jangan ubah `deploy/docker-compose.yml`, `deploy/Dockerfile.backend|frontend` untuk
  kebutuhan dev — itu jalur produksi VPS. Dev memakai `docker-compose.dev.yml` dan `*.dev`.
* Jangan jalankan dua POC/gate bersamaan (beberapa POC mengubah pengaturan global sementara).
* **Uji hemat** (pemilik 15 Nov): ikuti `docs/blueprint/03_LINGKUNGAN_UJI.md` §6 — uji terarah selama bekerja,
  suite penuh sekali pada pohon akhir, gate sekali per gelombang, gate dinilai per pelanggaran
  (`scripts/blueprint/bandingkan_pelanggaran_gate.py`), uji panjang di latar.
* Lebih dari satu agent bisa bekerja di repo ini — jangan mengedit file yang sedang dikerjakan
  agent lain; cek `git status` sebelum mulai dan sebelum commit.
* Sebelum menyatakan selesai: jalankan gate yang relevan dari `docs/KN_00_AGENT_QUICK_START.md`
  dan laporkan hasil apa adanya (merah tetap ditulis merah).
