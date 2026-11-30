# Gelombang perbaikan tinjauan akhir G6 — aturan bersama

Basis: cabang sesi `claude/nifty-carson-jjx3c8` @ `a4061bc` (G2–G6 lengkap). Anda bekerja di worktree sendiri.
Aturan repo: `AGENTS.md` + `CLAUDE.md` (Bahasa Indonesia untuk UI/pesan/commit; LF; tanpa nama model di repo; jangan sentuh
`deploy/`, `middleware/`, gate RFID; jangan commit `backend/.env`, `frontend/.env`, `memory/GATE_RECEIPT.*`, `frontend/yarn.lock`,
`backend/uploads/**`, `.superpowers/`).

Kendala mengikat: wewenang hanya dari izin (bukan nama peran); nilai aturan bisnis = pengaturan; jurnal lewat `gl_service`
(P1–P10, preflight, idempotensi, gl_status, pembalik menandai asal, akun dari pemetaan — H4 tanpa tebakan akun); tulisan uang =
klaim dulu lalu periksa dokumen yang diklaim, atau satu tulisan bersyarat berversi; nominal lewat registri
`backend/services/nominal_registry.py` + redaktor; data nyata tidak disentuh (skrip hanya mode lapor).

Cara kerja:
- TDD: setiap butir mulai dari uji MERAH (angkat probe peninjau bila ada) → perbaikan → hijau. Satu commit per butir,
  pesan `[G6-fix] <butir>: <ringkas>` + trailer:
  trailer commit sesi (lihat AGENTS.md).
- Harapan uji lama hanya boleh diubah dengan hitungan pembenar di pesan commit.
- Uji penutup: berkas uji baru + tetangga berkas yang Anda sentuh (`$S/venv311/bin/python -m pytest <berkas> -n 0 -q -p no:cacheprovider`,
  dengan S=/tmp/claude-0/-home-user-KNHOST/eae71b8b-a870-5a6b-a6d8-0d7c84ba5037/scratchpad), penjaga statik yang relevan
  (`scripts/guardrails/`: `verify_role_gate_api.py`, `verify_config_convention.py`, `verify_atomic_claim.py`, `verify_posting_coverage.py`,
  `verify_akun_hutang_satu_pintu.py`, `verify_money_idempotency.py`, `verify_party_journal.py`, `verify_home_kpi.py --self-test`), jest untuk layar yang diubah (`cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=1 <pola>`;
  pasang node_modules bila belum ada dengan cara repo). JANGAN jalankan gate runtime, `dev_restore_demo.sh`, server, atau suite penuh.
- Jangan push, jangan merge, jangan dispatch subagen.
- Laporan lengkap ke berkas laporan Anda: tabel butir → commit → uji (perintah + keluaran ringkas), keputusan pelaksana, kekhawatiran.
  Balas ke pengirim HANYA: status, rentang commit, satu baris hasil uji, kekhawatiran.
