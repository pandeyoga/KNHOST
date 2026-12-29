#!/usr/bin/env bash
###############################################################################
# gate.sh — ORKESTRATOR GATE TUNGGAL (Kain Nusantara · Guardrail v2)
# Menjalankan gate berurutan lalu menulis memory/GATE_RECEIPT.md.
# Aturan: "Selesai" hanya sah bila receipt HIJAU. Klaim tanpa receipt = void.
#
# ─── TINGKATAN ──────────────────────────────────────────────────────────────
#   bash scripts/gate.sh --quick    ~7 s   STATIK saja — untuk iterasi cepat
#                                          (tanpa DB, tanpa backend, tanpa seed)
#   bash scripts/gate.sh            ~25 s  DEFAULT — statik + seed + invarian +
#                                          runtime IDOR/race/state + sweep +
#                                          health + ANTI-RESIDU
#                                          + config_roundtrip (KF-T8, lingkungan B, ±90 s tambahan)
#   bash scripts/gate.sh --ci       ~25 s  Cakupan = DEFAULT, tapi TANPA warna +
#                                          receipt JSON (memory/GATE_RECEIPT.json)
#                                          → dipakai CI / pre-commit / robot.
#   bash scripts/gate.sh --full     ~95 s  DEFAULT + POC fase (G-0..G-4, F, F-1, D)
#                                          + guard:matriks_izin (PR-T8, lingkungan B, ±75 s tambahan)
#
#   Opsi: --no-parallel (paksa berurutan)  ·  --jobs N (jumlah pekerja statik)
#         --json (tulis receipt JSON juga, di mode apa pun)
#
# ─── KENAPA BERTINGKAT ──────────────────────────────────────────────────────
# Gate lama SELALU menjalankan semuanya. Padahal saat mengedit frontend/dokumen,
# 90% gate tak relevan. Tingkat --quick membuat pemeriksaan murah bisa
# dijalankan sesering mungkin.
#
# ─── EFISIENSI: ANGKA TERUKUR (bukan klaim) ─────────────────────────────────
# 2026-07-26  audit_endpoint_sweep      24.5 s -> 2.4 s   (paralel; RSS 122->41 MB)
# 2026-07-26  total gate default        34 s   -> ~12 s
# 2026-07-29  gate --full               272 s  -> ~95 s   lewat 3 perbaikan:
#   1. `audit_config_wiring.hits()` men-regex-scan 719 berkas SETIAP setting
#      (105 setting × 3 korpus = 315 scan penuh) → `build_rows` 6.2 s. Diganti
#      index token sekali-jalan → 0.07 s (89×). Dampaknya besar karena lapisan
#      config dipanggil di SETIAP eksekusi `verify_data_integrity.py`, dan POC
#      fase memanggil skrip itu 8–10× → `verify_data_integrity` 8.4 s -> 2.0 s.
#      Kesetaraan hasil index vs regex DIBUKTIKAN di `--self-test` bagian [6]
#      (315/315 identik) supaya optimasi tak menghilangkan temuan.
#   2. POC fase memakai `--only <lapisan>` untuk blok BUKTI-MERAH (yang memang
#      hanya menguji satu keluarga invarian). Klaim GLOBAL ("invarian global
#      hijau", "nol residu") TETAP memakai eksekusi LENGKAP 211 invarian.
#   3. Gate STATIK (analisis kode, read-only) dijalankan PARALEL sebagai kolam
#      pekerja DAN menumpang jalan bersama blok DB/runtime — kuota CPU kontainer
#      2 inti, jadi ini penghematan nyata, bukan hiasan.
# CAKUPAN TIDAK BERKURANG: jumlah gate & jumlah invarian tetap (bandingkan
# receipt sebelum/sesudah: 36 gate · 211 invarian).
#
# Gate STATIK selalu jalan (analisis kode, tak butuh backend).
# Gate RUNTIME (butuh backend + auth) di-SKIP rapi bila backend belum hidup.
#
# CATATAN: `guard:numeric_bounds` SENGAJA tidak masuk kolam paralel — ia memukul
# API (login admin + probe POST) sehingga harus berjalan SEBELUM seed & tidak
# boleh berbarengan dengan seed yang menghapus user.
#
# Diadaptasi dari metodologi Guardrail v2 proyek Rahaza Travel
# (github.com/akugendutkayababi/travel) → disesuaikan ke stack & skrip KN.
#
# Usage: cd /app && bash scripts/gate.sh [--quick|--ci|--full] [--no-parallel] [--jobs N] [--json]
###############################################################################
set -uo pipefail
CYAN='\033[96m'; GREEN='\033[92m'; RED='\033[91m'; YEL='\033[93m'; BOLD='\033[1m'; RST='\033[0m'
cd "$(dirname "$0")/.." || exit 1
ROOTDIR="$PWD"

###############################################################################
# KUNCI TUNGGAL — dua gate TIDAK BOLEH berjalan bersamaan.
#
# Terukur 2026-08-23 (dan mahal): satu perintah latar belakang yang diulang oleh
# alat pemanggil menyalakan `gate.sh --full` DUA KALI. Keduanya menulis ke log
# yang sama dan — karena gate memulai dengan MENGHAPUS + menyemai ulang data uji
# — keduanya saling menarik lantai. Hasilnya **30+ gate merah palsu**: sidik jari
# anti-residu terekam saat basis data sedang KOSONG ("sales_orders: 0 -> 11"),
# saldo stok bergeser, dan dokumen demo hilang di tengah POC lain. Nol dari
# kegagalan itu adalah bug kode; membacanya sebagai bug akan menghabiskan satu
# sesi penuh.
#
# Karena itu: gate kedua BERHENTI BERISIK di sini, dengan menyebut PID yang
# sedang berjalan. Lebih baik menolak jalan daripada menghasilkan receipt yang
# tidak bisa dipercaya siapa pun.
###############################################################################
GATE_LOCK="${KN_GATE_LOCK:-/tmp/kn_gate.lock}"
if [ -e "$GATE_LOCK" ]; then
  OLD_PID="$(cat "$GATE_LOCK" 2>/dev/null || echo '')"
  if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    echo "FATAL: gate lain SEDANG BERJALAN (PID $OLD_PID)."
    echo "       Dua gate bersamaan saling menghapus data uji → receipt palsu."
    echo "       Tunggu sampai selesai, atau hentikan: kill $OLD_PID"
    exit 3
  fi
  echo "(kunci gate basi dari PID ${OLD_PID:-?} dibuang — prosesnya sudah tidak ada)"
  rm -f "$GATE_LOCK"
fi
echo $$ > "$GATE_LOCK"
trap 'rm -f "$GATE_LOCK"' EXIT INT TERM

RECEIPT="memory/GATE_RECEIPT.md"
RECEIPT_JSON="memory/GATE_RECEIPT.json"
TS="$(date '+%Y-%m-%d %H:%M:%S')"
T_START=$SECONDS
declare -a NAMES RESULTS SNAMES SRESULTS
OVERALL=0

MODE="default"; PARALLEL=1; WRITE_JSON=0; JOBS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --quick) MODE="quick" ;;
    --full)  MODE="full" ;;
    --ci)    MODE="ci"; WRITE_JSON=1
             CYAN=''; GREEN=''; RED=''; YEL=''; BOLD=''; RST='' ;;
    --json)  WRITE_JSON=1 ;;
    --no-parallel) PARALLEL=0 ;;
    --jobs)  shift; JOBS="${1:-}" ;;
    -h|--help) sed -n '2,50p' "$0"; exit 0 ;;
  esac
  shift
done

# Jumlah pekerja statik: ikuti KUOTA cgroup (bukan `nproc`, yang melaporkan
# seluruh inti node dan membuat kita over-subscribe lalu justru lebih lambat).
if [ -z "$JOBS" ]; then
  JOBS=2
  if [ -r /sys/fs/cgroup/cpu.max ]; then
    read -r _q _p < /sys/fs/cgroup/cpu.max || true
    if [ "${_q:-max}" != "max" ] && [ -n "${_p:-}" ] && [ "${_p}" -gt 0 ]; then
      JOBS=$(( _q / _p )); [ "$JOBS" -lt 1 ] && JOBS=1
    fi
  fi
  [ "$JOBS" -gt 4 ] && JOBS=4
fi

# --- Env Mongo dari backend/.env bila belum diset ---
if [ -z "${MONGO_URL:-}" ] && [ -f backend/.env ]; then
  export MONGO_URL="$(grep -E '^MONGO_URL=' backend/.env | head -1 | cut -d= -f2- | tr -d '\"')"
fi
if [ -z "${DB_NAME:-}" ]; then
  if [ -f backend/.env ] && grep -qE '^DB_NAME=' backend/.env; then
    export DB_NAME="$(grep -E '^DB_NAME=' backend/.env | head -1 | cut -d= -f2- | tr -d '\"')"
  else
    export DB_NAME="test_database"
  fi
fi

run_gate () {  # $1=label  $2..=command
  local label="$1"; shift
  local t0=$SECONDS
  echo -e "\n${CYAN}${BOLD}▶ ${label}${RST}"
  bash -c "$*"
  local rc=$?
  local dt=$((SECONDS-t0))
  if [ $rc -eq 0 ]; then
    echo -e "  ${GREEN}✓ ${label} PASS${RST} (${dt}s)"; NAMES+=("$label"); RESULTS+=("PASS (${dt}s)")
  else
    echo -e "  ${RED}✗ ${label} FAIL (rc=$rc)${RST} (${dt}s)"; NAMES+=("$label"); RESULTS+=("FAIL (${dt}s)"); OVERALL=1
  fi
  # PELACAK RESIDU (opsional, `KN_GATE_PROBE=1`): merekam jumlah dokumen + hasil
  # audit relasi dokumen SESUDAH setiap langkah, supaya "gate mana yang mengotori
  # data" terjawab dengan bukti, bukan tebakan. Lihat scripts/gate_probe.py.
  if [ "${KN_GATE_PROBE:-}" = "1" ]; then
    python scripts/gate_probe.py --after "$label" 2>&1 | tail -1
  fi
}

skip_gate () { echo -e "\n${YEL}▶ $1 — SKIP ($2)${RST}"; NAMES+=("$1"); RESULTS+=("SKIP"); }

echo -e "${CYAN}${BOLD}\n=============================================================="
echo "  GATE ORCHESTRATOR (Kain Nusantara)  —  $TS   [mode: $MODE]"
echo -e "==============================================================${RST}"

# ============ DAFTAR GATE STATIK (read-only: hanya membaca kode) ============
# Format "label|perintah". Semuanya bebas DB & bebas HTTP → aman paralel.
STATIK=(
  "guard:auth_coverage (INV-AUTH-01)|python scripts/guardrails/verify_auth_coverage.py"
  # Bukti-merah penjaga auth. Ditambahkan 2026-08-15 setelah gate ini MENUDUH PALSU
  # `GET /sales-return-policies/{policy_id}` — endpoint yang menegakkan auth dengan
  # benar lewat `require_any_permission` (enforcer "salah satu dari", E-9). Daftar
  # enforcer keras di penjaga hanya mengenal `require_permission`/`require_role`, dan
  # `"require_permission("` bukan substring `"require_any_permission("`. Dua arah
  # bahayanya: gate merah pada kode benar (lalu penjaganya dimatikan orang), DAN
  # sebaliknya endpoint yang hanya memakai enforcer itu dulu lolos karena kebetulan
  # memanggil `entity_ctx` (LUNAK) — begitu `entity_ctx` dihapus, endpoint tanpa auth
  # pun tetap dinilai lolos. Self-test menjaga kedua arah itu tetap terkunci.
  "guard:auth_coverage SELF-TEST (bukti-merah penjaga auth)|python scripts/guardrails/verify_auth_coverage.py --self-test"
  # PP-01 (keputusan pemilik P1–P4, 28 Des 2026) — INV-PINTU-01…08. Satu pekerjaan satu pintu: alamat simpan, pekerjaan, dan
  # layar pengirim dicocokkan dengan buku daftar `scripts/guardrails/data/satu_pintu/`. MENAHAN hanya masalah baru; masalah lama
  # tercatat di `baselines/satu_pintu/` dan hanya boleh turun. Delapan pemeriksa dalam satu proses (±27 s, kode dibaca sekali),
  # diletakkan di awal supaya jalan bersamaan dengan yang lain. Satu saja: `verify_pintu_<nama>.py`.
  "guard:satu_pintu SELF-TEST (INV-PINTU-01…08, tiap pemeriksa bisa memerah dan tidak salah tuduh)|python scripts/guardrails/verify_satu_pintu.py --self-test"
  "guard:satu_pintu (INV-PINTU-01…08, satu pekerjaan satu pintu)|python scripts/guardrails/verify_satu_pintu.py"
  "validate_compliance (file/naming/docs/api/env)|python scripts/validate_compliance.py"
  "check_nav_map (navigasi vs SSOT)|python scripts/check_nav_map.py"
  "guard:modal_dismiss (INV-UI-01, modal auto-close)|python scripts/guardrails/verify_modal_dismiss.py"
  "guard:nama_layar SELF-TEST (bukti-merah nama yang lupa diimpor)|python scripts/guardrails/verify_nama_layar.py --self-test"
  "guard:nama_layar (INV-NAMA-01, nama yang dipakai layar ada)|python scripts/guardrails/verify_nama_layar.py"
  # FE-02 (review 2026-10-20) — KNSelect hanya menerima onValueChange; onChange dibuang diam-diam.
  "guard:knselect_contract (FE-02, pilihan wajib onValueChange)|python scripts/guardrails/verify_knselect_contract.py"
  # FE-03 — katalog modul akses (menu peran kustom) wajib selaras dengan menu/hub/tab frontend.
  "guard:access_catalog_nav (FE-03, katalog modul ↔ menu)|python scripts/guardrails/verify_access_catalog_nav.py"
  # KP-T9 — aturan (3) tab Pengaturan bermodul & (4) modul memuat hub induk + settings-hub; bukti-merah empat aturan.
  "guard:access_catalog_nav SELF-TEST (KP-T9, bukti-merah aturan 1–4)|python scripts/guardrails/verify_access_catalog_nav.py --self-test"
  # FE-06 — target lompatan antrean (Meja Saya/baris/dokumen) wajib menunjuk layar yang dirender.
  "guard:desk_targets (FE-06, target antrean ke layar nyata)|python scripts/guardrails/verify_desk_targets.py"
  # FASE P4 — konsistensi tombol "Buat": WAJIB pop-up, bukan form yang menyelip di tengah
  # halaman (form inline mendorong daftar data ke bawah lipatan sehingga pengguna sering
  # tak sadar formnya terbuka lalu menyimpulkan "tombolnya tidak berfungsi"). Penjaga ini
  # juga menangkap TOMBOL MATI (state dinyalakan tetapi tak pernah dirender) dan menuntut
  # setiap pengecualian (inline / pindah halaman) punya ALASAN tertulis.
  "guard:create_modal SELF-TEST (bukti-merah penjaga create pop-up)|python scripts/audit_create_modal.py --self-test"
  "guard:create_modal (INV-UI-05, tombol Buat = pop-up konsisten)|python scripts/audit_create_modal.py"
  # FASE P5 — dialog BAWAAN PERAMBAN dilarang. Terukur pada kode sebelum P5:
  # `alert()` 36× · `confirm()` 21× · `prompt()` 4× = **61 dialog di 21 berkas**.
  # Kotak itu memblokir seluruh halaman (operator gudang menyimpulkan aplikasi hang lalu
  # menekan tombol dua kali), tak bisa diberi konteks/nominal, tak bisa MENUNTUT ALASAN
  # untuk aksi yang membalik uang/stok, bisa dibungkam permanen oleh peramban (sesudah
  # itu `confirm()` mengembalikan false TANPA bertanya → tombol tampak mati), dan tak
  # terlihat oleh agen uji sehingga alur kritis tak bisa diverifikasi otomatis.
  # Penjaga juga memastikan `<ConfirmHost/>` ter-mount di root — tanpa itu penggantinya
  # (`askConfirm`) gagal SENYAP dan semua tombol hapus/batalkan tampak mati.
  "guard:blocking_dialogs SELF-TEST (bukti-merah + anti tuduh palsu)|python scripts/guardrails/verify_blocking_dialogs.py --self-test"
  "guard:blocking_dialogs (INV-UI-06, alert/confirm/prompt dilarang)|python scripts/guardrails/verify_blocking_dialogs.py"
  # FASE P6 — daftar berhalaman WAJIB bisa dibawa ke Excel, dan berkasnya wajib BENAR.
  # Sebelum P6 ada 12 daftar berhalaman dan NOL yang bisa diunduh — pemilik yang ingin
  # merekap harus menyalin layar 20 baris sekali angkat. Dua mode busuk yang dijaga:
  #  (A) daftar berhalaman BARU lupa diberi `exportConfig` (pasti terjadi: `PaginationBar`
  #      dipasang karena tanpa itu halaman 2 tak bisa dibuka, `exportConfig` tidak);
  #  (B) CSV-nya rusak SENYAP — pemisah `,` membuat Excel wilayah Indonesia menumpuk
  #      semua kolom di kolom A; sel bermuatan `;`/kutip yang tak dibungkus MENGGESER
  #      kolom di kanannya (angka pindah kolom: tetap bisa di-SUM, hasilnya salah);
  #      desimal titik dibaca sebagai teks; sel diawali `=`/`+`/`@` DIEKSEKUSI Excel.
  # Karena (B) soal PERILAKU (bukan pola teks), penjaga ini MENJALANKAN
  # `utils/csvExport.js` dengan Node dan menguji keluarannya — 20 kasus.
  "guard:list_export SELF-TEST (bukti-merah + CSV rusak harus memerah)|python scripts/guardrails/verify_list_export.py --self-test"
  "guard:list_export (INV-UI-07, daftar berhalaman wajib bisa diunduh)|python scripts/guardrails/verify_list_export.py"
  # PK-12 — form uang wajib lewat utils/moneyRequest.js ber-Idempotency-Key (klik ganda = satu dokumen).
  "guard:money_idempotency SELF-TEST (bukti-merah axios langsung ke jalur uang)|python scripts/guardrails/verify_money_idempotency.py --self-test"
  "guard:money_idempotency (INV-MONEY-IDEM-01, form uang ber-Idempotency-Key)|python scripts/guardrails/verify_money_idempotency.py"
  # FASE P7 — PANEL RINCIAN wajib pop-up. `INV-UI-05` hanya menjaga tombol "Buat", jadi
  # kelas bug yang SAMA masih hidup untuk panel rincian dan lolos berkali-kali:
  # terukur 9 layar merender panel detail sebagai SAUDARA di bawah tabelnya. Pada
  # `ar-aging` urutannya [tabel] → [baris TOTAL] → [catatan kaki] → [panel], sehingga
  # setelah mengklik baris TIDAK ADA perubahan yang terlihat — pengguna menyimpulkan
  # kliknya tak berfungsi lalu mengklik baris lain, dan panel di bawah berganti isi
  # tanpa dia tahu. Penjaga menelusuri ke berkas ANAK (panel yang overlay-nya ada di
  # berkas lain) dan MENGENALI master-detail 2 kolom sebagai sah (rincian di SAMPING
  # daftar tetap dalam pandangan). Bukti-merah pada kode sebelum P7: 9 pelanggaran.
  "guard:detail_modal SELF-TEST (bukti-merah + anti tuduh palsu)|python scripts/guardrails/verify_detail_modal.py --self-test"
  "guard:detail_modal (INV-UI-08, panel rincian wajib pop-up)|python scripts/guardrails/verify_detail_modal.py"
  # FASE T (penutupan) — INV-UI-09. Kelas bug yang tak terlihat gate mana pun: komponen
  # PEMILIH (pemicu + pop-up dalam satu komponen: ProductSelect · MakloonSelect ·
  # PantoneFinder) dipakai di dalam `<Field>` yang merender `<label>`. Aktivasi `<label>`
  # DITERUSKAN peramban ke tombol pemicunya, jadi begitu pengguna memilih satu baris,
  # pop-upnya TERBUKA KEMBALI (kotak cari kosong) dan menutupi tombol berikutnya.
  # Terukur 2026-08-19 di peramban: 3 komponen × 9 tempat pakai, tanpa satu pun galat.
  # `e.stopPropagation()` tidak menolong (React memasang pendengarnya di akar dokumen,
  # label sudah dilewati lebih dulu) — obatnya struktural: `createPortal` ke body.
  "guard:picker_portal SELF-TEST (bukti-merah + anti tuduh palsu, 16 kasus)|python scripts/guardrails/verify_picker_portal.py --self-test"
  "guard:picker_portal (INV-UI-09, pemilih wajib ber-portal · pop-up bukan anak <label>)|python scripts/guardrails/verify_picker_portal.py"
  # FASE U (penutupan) — INV-UI-10. Kembaran INV-UI-01 di jalur PAPAN TOMBOL: tiap
  # pop-up memasang pendengar `keydown`+`Escape` SENDIRI, sementara dropdown Radix
  # juga menutup dirinya saat Esc. Satu tekan Esc dijawab DUA lapisan, dan yang
  # hilang adalah isian pengguna. Terukur 2026-08-20 di peramban: sesudah satu Esc
  # di dalam pemilih satuan, `[role=option]`=0 DAN `create-po-form`=0 — pemasok,
  # gudang, "12 roll · 540 yard" yang sudah diketik hangus tanpa satu pun galat.
  # Obatnya struktural: satu tumpukan lapisan (`utils/escapeLayers.useEscapeClose`),
  # fase capture, dan mengalah bila ada lapisan Radix terbuka.
  "guard:escape_layers SELF-TEST (bukti-merah + anti tuduh palsu, 13 kasus)|python scripts/guardrails/verify_escape_layers.py --self-test"
  "guard:escape_layers (INV-UI-10, Esc menutup lapisan teratas saja)|python scripts/guardrails/verify_escape_layers.py"
  # Des 2026 (T-29) — pemilih kain dasar muncul di belakang form karena ada dua pengatur lapisan ditambah angka tetap. Sekarang satu:
  # `utils/lapisan.useZLapis`, juga untuk jendela bawaan pustaka. Bukti di peramban: `scripts/ui/uji_lapisan.js` (komputer dan `--hp`).
  "guard:satu_lapisan SELF-TEST (dua arah, 15 kasus)|python scripts/guardrails/verify_satu_lapisan.py --self-test"
  "guard:satu_lapisan (INV-UI-20, jendela yang dibuka terakhir selalu di atas)|python scripts/guardrails/verify_satu_lapisan.py"
  # FASE 3 · P1 (26 Okt 2026) — penggabungan layar duplikat & rombakan tata letak (audit UI tahap 2).
  # INV-UI-11/12 = RATCHET: pop-up buatan sendiri (`modal-card`/`fixed inset-0`) dan tab/pil buatan sendiri
  # per berkas hanya boleh TURUN (baseline di scripts/guardrails/baselines/*.json; P8 mengencangkan `--update`).
  # INV-NAV-02 = registri alias layar (config/viewAliases.js): tujuan nyata, rute cadangan, hak peran tidak hilang.
  "guard:custom_modals SELF-TEST (ratchet dua arah, 9 kasus)|python scripts/guardrails/verify_custom_modals.py --self-test"
  "guard:custom_modals (INV-UI-11, pop-up buatan sendiri hanya boleh berkurang)|python scripts/guardrails/verify_custom_modals.py"
  # MN-T1 — berkas yang sama kini juga menjaga INV-UI-13 (maks 7 tab tampak per hub, baseline hub_tab_limit.json) dan
  # INV-UI-14 (satu bentuk tab: bilah atas, lalu kepala kartu; U09).
  "guard:page_tabs SELF-TEST (ratchet dua arah + batas tab hub + tab tingkat ketiga, 20 kasus)|python scripts/guardrails/verify_page_tabs.py --self-test"
  "guard:page_tabs (INV-UI-12/13/14, tab maks 2 tingkat · maks 7 tab per hub · satu bentuk tab)|python scripts/guardrails/verify_page_tabs.py"
  # GUDANG-1 (T-41, U08) — menu gudang menurut gudang: PT pemilik = saringan; tidak ada isian harga pokok di layar gudang.
  "guard:harga_roll SELF-TEST (9 kasus)|python scripts/guardrails/verify_harga_roll.py --self-test"
  "guard:harga_roll (INV-HPP-ROLL-02, panjang roll berubah hanya bila harga yang dibaca masih sama)|python scripts/guardrails/verify_harga_roll.py"
  "guard:menu_gudang SELF-TEST (19 kasus)|python scripts/guardrails/verify_menu_gudang.py --self-test"
  "guard:menu_gudang (INV-GUDANG-MENU-01, menu gudang menurut gudang · harga pokok lewat satu pintu)|python scripts/guardrails/verify_menu_gudang.py"
  "guard:susunan_gudang SELF-TEST (18 kasus)|python scripts/guardrails/verify_susunan_gudang.py --self-test"
  "guard:susunan_gudang (INV-RAK-01, susunan gudang tidak saling menimpa · Lokasi Rak satu bentuk)|python scripts/guardrails/verify_susunan_gudang.py"
  # Des 2026 (unit U1) — layar memakai komponen baku (docs/gelombang-besar/KOMPONEN.md): tabel, isian, pop-up, tombol
  # berwarna, dan hex buatan sendiri per berkas hanya boleh TURUN (baselines/ui_baku.json).
  "guard:ui_baku SELF-TEST (ratchet dua arah, 13 kasus)|python scripts/guardrails/verify_ui_baku.py --self-test"
  "guard:ui_baku (INV-UI-15, layar memakai komponen baku)|python scripts/guardrails/verify_ui_baku.py"
  # Des 2026 (unit P1-D) — "120,5" terbaca 1205 di peramban berbahasa Inggris: isian berkoma lewat DecimalInput/MoneyInput,
  # `type="number"` hanya untuk bilangan bulat yang terdaftar beserta alasannya.
  "guard:isian_angka SELF-TEST (dua arah, 16 kasus)|python scripts/guardrails/verify_isian_angka.py --self-test"
  "guard:isian_angka (INV-UI-16, isian berkoma tidak memakai type=number)|python scripts/guardrails/verify_isian_angka.py"
  # Des 2026 (unit P1-D) — ketikan orang tidak hilang: jendela yang mengirim tertutup hanya bila berhasil, dan isinya tidak
  # dipasang ulang setiap layar induknya digambar ulang.
  "guard:jendela_aman SELF-TEST (dua arah, 15 kasus)|python scripts/guardrails/verify_jendela_aman.py --self-test"
  "guard:jendela_aman (INV-UI-17, jendela tertutup hanya bila berhasil & tidak mengosongkan diri)|python scripts/guardrails/verify_jendela_aman.py"
  # Des 2026 (pemilik: kepala tabel biru tua, "ke semua halaman termasuk pop up") — tabel, kepala tabel, kotak cari, cangkang jendela,
  # kepala layar HP, dan grafik digambar di satu tempat. Tanpa garis dasar: satu pelanggaran = merah.
  "guard:ui_satu_bentuk SELF-TEST (dua arah, 24 kasus)|python scripts/guardrails/verify_ui_satu_bentuk.py --self-test"
  "guard:ui_satu_bentuk (INV-UI-18, satu bentuk untuk layar, jendela, dan HP)|python scripts/guardrails/verify_ui_satu_bentuk.py"
  # 28 Des 2026 (pemilik: "flat kosong", "panjang kebawah tidak ada paginasi", nama hari kalender tidak terbaca) — satu bentuk kosong, daftar panjang
  # dibagi halaman sekali saja, dan pesan kosong berupa teks biasa hanya boleh TURUN (baselines/ui_kosong_teks.json). Ukuran nyata: scripts/ui/ukur_keadaan.js.
  "guard:ui_keadaan SELF-TEST (dua arah, 15 kasus)|python scripts/guardrails/verify_ui_keadaan.py --self-test"
  "guard:ui_keadaan (INV-UI-19, rapi saat kosong dan saat banyak)|python scripts/guardrails/verify_ui_keadaan.py"
  # VP-1 (U01, 28 Des 2026) — satu artikel, pemasok berbeda = varian berbeda: pola kode produk, daftar pemasok artikel, dan sakelarnya satu pintu.
  "guard:varian_pemasok SELF-TEST (dua arah, 13 kasus)|python scripts/guardrails/verify_varian_pemasok.py --self-test"
  "guard:varian_pemasok (INV-VP-01, satu artikel beberapa pemasok)|python scripts/guardrails/verify_varian_pemasok.py"
  # VP-3 (keputusan pemilik 28 Des 2026) — satu pesanan tidak mencampur versi warna tanpa persetujuan toko, dan warnanya satu bagi sales.
  "guard:versi_warna SELF-TEST (dua arah, 22 kasus)|python scripts/guardrails/verify_versi_warna.py --self-test"
  "guard:versi_warna (INV-VP-03, versi warna tidak tercampur diam-diam)|python scripts/guardrails/verify_versi_warna.py"
  "guard:catatan_artikel SELF-TEST (dua arah, 10 kasus)|python scripts/guardrails/verify_catatan_artikel.py --self-test"
  "guard:catatan_artikel (INV-PRODUK-01, catatan pendaftaran barang tidak terkirim)|python scripts/guardrails/verify_catatan_artikel.py"
  # 28 Des 2026 (T-08, U12, U13) — kelompok antrean Meja Peran satu tabel, keempat meja satu susunan, dan "perlu diperiksa" satu saringan.
  "guard:kelompok_antrean SELF-TEST (dua arah, 13 kasus)|python scripts/guardrails/verify_kelompok_antrean.py --self-test"
  "guard:kelompok_antrean (INV-MEJA-01, kelompok dan susunan Meja Peran di satu tempat)|python scripts/guardrails/verify_kelompok_antrean.py"
  # Des 2026 (layar masuk) — akun contoh hanya lewat penanda `REACT_APP_KN_DEMO_DATA` (bawaan mati); sandinya tidak ikut ke hasil build.
  "guard:akun_contoh SELF-TEST (dua arah, 14 kasus)|python scripts/guardrails/verify_akun_contoh.py --self-test"
  "guard:akun_contoh (INV-MASUK-01, sandi akun contoh tidak ikut ke versi yang dipasang)|python scripts/guardrails/verify_akun_contoh.py"
  # Des 2026 (unit G5-A) — satu definisi angka penjualan: penjumlahan nilai pesanan/terkirim baru di luar
  # `services/definisi_penjualan.py` ditolak; yang bukan angka penjualan terdaftar dengan alasannya.
  "guard:definisi_penjualan SELF-TEST (dua arah, 17 kasus)|python scripts/guardrails/verify_definisi_penjualan.py --self-test"
  "guard:definisi_penjualan (INV-JUAL-01, angka penjualan dari satu modul)|python scripts/guardrails/verify_definisi_penjualan.py"
  "guard:view_aliases SELF-TEST (bukti-merah dua arah, 8 kasus)|python scripts/guardrails/verify_view_aliases.py --self-test"
  "guard:view_aliases (INV-NAV-02, alias layar tidak memutus pintu/hak)|python scripts/guardrails/verify_view_aliases.py"
  # KF-T4 — teks Pengaturan berbahasa awam: label ≤ 45, satuan, arti 0, glosarium, sub-judul ≤ 14 (0 pelanggaran,
  # bukan garis dasar). Indeks kunci layar (`configKeyIndex.json`) harus sama dengan keluaran skripnya.
  "guard:config_text SELF-TEST (bukti-merah satu kasus per aturan T1–T7)|python scripts/guardrails/verify_config_text.py --self-test"
  "guard:config_text (INV-CFG-TXT, teks Pengaturan awam & bersub-judul)|python scripts/guardrails/verify_config_text.py"
  "config_key_index (KF-T4, indeks kunci layar selaras registry)|python scripts/gen_config_key_index.py --check"
  # G2-D (4c) — kunci BARU menulis izin pengubah, lingkup, dan bertanggal-tidaknya di `E(...)`; kunci lama di garis
  # dasar `scripts/guardrails/data/konvensi_kunci_lama.json` (hanya menyusut).
  "guard:config_convention SELF-TEST (bukti-merah tujuh kasus)|python scripts/guardrails/verify_config_convention.py --self-test"
  "guard:config_convention (INV-CFG-KONV, kunci baru menyebut izin, lingkup, bertanggal)|python scripts/guardrails/verify_config_convention.py"
  # PM-T1 — kosakata cara bayar hanya dari daftar induk: layar lewat `config/paymentMethods.js`, server lewat
  # `services/payment_method_service.py` (pengecualian beralasan: termin, kategori kas, jenis pengembalian retur/rekening).
  "guard:payment_vocab SELF-TEST (bukti-merah dua arah, 18 kasus)|python scripts/guardrails/verify_payment_vocab.py --self-test"
  "guard:payment_vocab (INV-PAY-VOCAB-01, pilihan cara bayar dari daftar induk)|python scripts/guardrails/verify_payment_vocab.py"
  # AUDIT 2026-09 T-03 — INV-PERF-01. `to_list(n>20000)` memuat seluruh koleksi ke memori
  # (63 lokasi, beberapa lalu menyaring di Python). Ratchet: angka hanya boleh turun;
  # kejadian baru wajib alasan tertulis di ALLOWLIST skrip.
  "guard:to_list_bound SELF-TEST (bukti-merah dua arah, 11 kasus)|python scripts/guardrails/verify_to_list_bound.py --self-test"
  "guard:to_list_bound (INV-PERF-01, to_list(n>20000) dilarang)|python scripts/guardrails/verify_to_list_bound.py"
  # PP-05 (28 Des 2026) — INV-BACA-01: hitungan dan putusan membaca semua baris. `to_list(n)` tanpa urutan sudah dijaga saat berjalan
  # (`backend/batas_baca.py`); penjaga ini menolak bacaan baru yang sengaja memotong koleksi stok, uang, atau persetujuan tanpa tanda.
  "guard:bacaan_lengkap SELF-TEST (bukti-merah + anti tuduh palsu, 22 kasus)|python scripts/guardrails/verify_bacaan_lengkap.py --self-test"
  "guard:bacaan_lengkap (INV-BACA-01, hitungan membaca semua baris, halaman berpemecah seri)|python scripts/guardrails/verify_bacaan_lengkap.py"
  # G2-D (24 Des 2026) — INV-HARI-WIB-01: "hari ini" selalu hari WIB (`services/book_date.py`); antara 00.00 dan 07.00 WIB
  # tanggal UTC masih kemarin. INV-NAMA-MODUL-01: `modul.nama` yang sudah tidak ada baru ketahuan sebagai galat 500.
  "guard:hari_wib SELF-TEST (bukti-merah + anti tuduh palsu, 26 kasus)|python scripts/guardrails/verify_hari_wib.py --self-test"
  "guard:hari_wib (INV-HARI-WIB-01, hari ini = hari WIB)|python scripts/guardrails/verify_hari_wib.py"
  # G5-D (25 Des 2026) — INV-CARI-01: kotak cari mencocokkan kode dan nama barang seperti terlihat pembaca, lewat satu pintu
  # (`cari_dokumen`, `katalog_service.lewat_cari`). Dua tinjauan berturut-turut menemukan layar yang masih mencocokkan teks tersimpan.
  "guard:pintu_cari SELF-TEST (bukti-merah + anti tuduh palsu, 16 kasus)|python scripts/guardrails/verify_pintu_cari.py --self-test"
  "guard:pintu_cari (INV-CARI-01, kode/nama barang dicari seperti terlihat)|python scripts/guardrails/verify_pintu_cari.py"
  # INV-SAMAR-BERKAS-01: unduhan (CSV, Excel, PDF) dan halaman cetak sama dengan layarnya, lewat `services/samar_berkas.py`.
  "guard:samar_berkas SELF-TEST (bukti-merah + anti tuduh palsu, 11 kasus)|python scripts/guardrails/verify_samar_berkas.py --self-test"
  "guard:samar_berkas (INV-SAMAR-BERKAS-01, unduhan dan cetakan seperti terlihat)|python scripts/guardrails/verify_samar_berkas.py"
  "guard:nama_modul SELF-TEST (bukti-merah + anti tuduh palsu, 15 kasus)|python scripts/guardrails/verify_nama_modul.py --self-test"
  "guard:nama_modul (INV-NAMA-MODUL-01, modul.nama benar-benar ada)|python scripts/guardrails/verify_nama_modul.py"
  # AUDIT 2026-09 T-07 — INV-DOC-01. CODEBASE_MAP.md adalah bacaan TIER 0 tiap sesi;
  # versi tulisan tangan menyimpang 10x (25 vs 123 router). Kini dihasilkan
  # `scripts/gen_codebase_map.py` dan memerah bila menyimpang >10% dari kode.
  "guard:codebase_map SELF-TEST (bukti-merah dua arah, 6 kasus)|python scripts/guardrails/verify_codebase_map.py --self-test"
  "guard:codebase_map (INV-DOC-01, CODEBASE_MAP.md selaras kode)|python scripts/guardrails/verify_codebase_map.py"
  # AUDIT 2026-09 T-01 Opsi B — INV-ATOMIC-01. Tanpa replica set/transaksi: endpoint tulis
  # multi-koleksi wajib klaim atomik (`atomic_claim.claim`) atau CAS berprasyarat status.
  # Ratchet: jumlah "BELUM DITINJAU" hanya boleh turun (BASELINE_UNREVIEWED di skrip).
  # PK-33 (DB-01) — pencacah menghubungkan pemanggilan lewat impor nyata (bukan nama polos), kunci REVIEWED =
  # "METODE /path persis", pola di pembantu modul router yang sama, mekanisme `unit` (ID di INDEKS_UNIT, belum selesai).
  "guard:atomic_claim SELF-TEST (bukti-merah dua arah, 64 kasus)|python scripts/guardrails/verify_atomic_claim.py --self-test"
  "guard:atomic_claim (INV-ATOMIC-01, saga/CAS endpoint multi-koleksi)|python scripts/guardrails/verify_atomic_claim.py"
  # PK-18 (GL-02, IV-04) — INV-POST-01. Jurnal dokumen lewat `gl_service.post_durable` dan jenisnya terdaftar di
  # `services/posting_registry.py` (panel Posting Gagal). Ratchet ber-pemilik: garis dasar
  # `baselines/posting_coverage.json` hanya boleh turun; unit pemilik menghapus barisnya.
  "guard:posting_coverage SELF-TEST (bukti-merah dua arah, 13 kasus)|python scripts/guardrails/verify_posting_coverage.py --self-test"
  "guard:posting_coverage (INV-POST-01, jurnal dokumen lewat pintu tahan-gagal)|python scripts/guardrails/verify_posting_coverage.py"
  # PK-20 (SL-11) — INV-CASH-01. Kas hanya lahir dari `services/cash_ledger.create_cash` (rekening wajib, id tetap,
  # jurnal tahan-gagal); sisipan `cash_transactions`, pintu jurnal kas lama, dan salinan pemberi nomor kas = MERAH.
  "guard:cash_single_door SELF-TEST (bukti-merah dua arah, 15 kasus)|python scripts/guardrails/verify_cash_single_door.py --self-test"
  "guard:cash_single_door (INV-CASH-01, kas lewat satu pembuat)|python scripts/guardrails/verify_cash_single_door.py"
  "guard:uang_mundur SELF-TEST (bukti-merah dua arah, 15 kasus)|python scripts/guardrails/verify_uang_mundur.py --self-test"
  "guard:uang_mundur (INV-CASH-03, batal kas satu pintu + titipan bertanda langkah)|python scripts/guardrails/verify_uang_mundur.py"
  "guard:pembatal_kas SELF-TEST (bukti-merah dua arah, 14 kasus)|python scripts/guardrails/verify_pembatal_kas.py --self-test"
  "guard:pembatal_kas (INV-CASH-04, tiap jenis kas punya pembatal dan tombolnya)|python scripts/guardrails/verify_pembatal_kas.py"
  # Kas & Bank 1 (§5.1) — INV-CASH-02. Akun kas di baris jurnal hanya dari `gl_service.akun_kas` (sub-akun rekening
  # bila PT memakai akun per rekening); kode 1-1100/1-1110 harfiah, ACC_KAS_BESAR/KECIL, dan kunci pemetaan kas_bank.*
  # di luar daftar pengecualian berkomentar (bagan akun, katalog pemetaan, pembaca) = MERAH; pengecualian basi = MERAH.
  "guard:akun_kas_satu_pintu SELF-TEST (bukti-merah dua arah, 13 kasus)|python scripts/guardrails/verify_akun_kas_satu_pintu.py --self-test"
  "guard:akun_kas_satu_pintu (INV-CASH-02, akun kas jurnal lewat satu pembantu)|python scripts/guardrails/verify_akun_kas_satu_pintu.py"
  # Kas & Bank 4 (C8, §5.3) — INV-UMP-01. Akun uang muka pemasok di jalur pemasok (bayar hutang, selisih bayar, kasus
  # lebih bayar & pengembalian dana, potongan kontrabon, lawan kas `ap_advance`) hanya dari `gl_service.akun_uang_muka_
  # pemasok` (1-1400 sampai PT pindah saldo, sesudahnya 1-1410); 1-1400/1-1410 harfiah, ACC_UANG_MUKA(_PEMASOK), dan
  # kunci pemetaannya di cakupan itu = MERAH; lokasi cakupan yang hilang = MERAH.
  "guard:akun_uang_muka_pemasok SELF-TEST (bukti-merah dua arah, 19 kasus)|python scripts/guardrails/verify_akun_uang_muka_pemasok.py --self-test"
  "guard:akun_uang_muka_pemasok (INV-UMP-01, uang muka pemasok lewat satu pembantu)|python scripts/guardrails/verify_akun_uang_muka_pemasok.py"
  # G4-C (VB-2, rancangan vendor biaya §5.2) — INV-HB-01. Akun hutang di jalur tagihan, bayar tagihan/kontrabon,
  # potongan kontrabon, hapus sisa hutang & pembaliknya hanya dari `gl_service.akun_hutang_dokumen` (potret `ap_ledger`:
  # usaha 2-1100 / biaya 2-1120); kode harfiah, ACC_HUTANG(_BIAYA), dan kunci pemetaannya di cakupan itu = MERAH.
  "guard:pesanan_ke_gudang SELF-TEST (bukti-merah dua arah, 13 kasus)|python scripts/guardrails/verify_pesanan_ke_gudang.py --self-test"
  "guard:pesanan_ke_gudang (INV-KE-GUDANG-01, lepas ke gudang + terima pindah + saldo satu pintu)|python scripts/guardrails/verify_pesanan_ke_gudang.py"
  # C5 (catatan pemilik 28 Des 2026) — INV-SYARAT-KIRIM-01. Tugas gudang atau surat jalan yang lahir tanpa `services/syarat_kirim.py`
  # (CBD lunas, DP masuk, tidak menunggak) = MERAH, di jalur mana pun.
  "guard:jalan_pesanan SELF-TEST (bukti-merah dua arah, 11 kasus)|python scripts/guardrails/verify_jalan_pesanan.py --self-test"
  "guard:jalan_pesanan (INV-JALAN-PESANAN-01, tiap keadaan pesanan punya jalan maju dan jalan batal)|python scripts/guardrails/verify_jalan_pesanan.py"
  "guard:syarat_kirim SELF-TEST (bukti-merah dua arah, 22 kasus)|python scripts/guardrails/verify_syarat_kirim.py --self-test"
  "guard:syarat_kirim (INV-SYARAT-KIRIM-01, syarat bayar sebelum tugas gudang dan surat jalan)|python scripts/guardrails/verify_syarat_kirim.py"
  # PP-08/PP-09 — INV-HARGA-JUAL-01. Harga jual yang ditulis di luar pintunya, urutan harga kedua, atau pengganti harga yang menulis pesanan = MERAH.
  "guard:harga_jual SELF-TEST (bukti-merah dua arah, 12 kasus)|python scripts/guardrails/verify_harga_jual.py --self-test"
  "guard:harga_jual (INV-HARGA-JUAL-01, harga yang disimpan adalah harga yang dipakai)|python scripts/guardrails/verify_harga_jual.py"
  # PP-10 — INV-SYARAT-TOKO-01. Pintu pesanan yang tidak membaca termin dan PPN tokonya = MERAH.
  "guard:syarat_toko SELF-TEST (bukti-merah dua arah, 5 kasus)|python scripts/guardrails/verify_syarat_toko.py --self-test"
  "guard:syarat_toko (INV-SYARAT-TOKO-01, termin dan PPN pesanan dari tokonya)|python scripts/guardrails/verify_syarat_toko.py"
  # PP-12 — INV-ISI-TAGIHAN-01. Cara mencatat tagihan yang baru (foto, Tanya KN, impor) tidak boleh punya pemeriksaan sendiri.
  "guard:isi_tagihan SELF-TEST (tiap aturan bisa memerah, kode benar tidak dituduh)|python scripts/guardrails/verify_isi_tagihan.py --self-test"
  "guard:isi_tagihan (INV-ISI-TAGIHAN-01, isi tagihan pemasok satu pemeriksa)|python scripts/guardrails/verify_isi_tagihan.py"
  # PP-22 — INV-HUTANG-01. Layar atau laporan baru tidak boleh punya hitungan hutang, nota debit, atau harga PO sendiri.
  "guard:hutang_terbuka SELF-TEST (tiap aturan bisa memerah, kode benar tidak dituduh)|python scripts/guardrails/verify_hutang_terbuka.py --self-test"
  "guard:hutang_terbuka (INV-HUTANG-01, satu daftar hutang + potongan + harga PO sah)|python scripts/guardrails/verify_hutang_terbuka.py"
  # PP-14 — INV-UANG-KELUAR-01. Kode baru yang mengeluarkan kas tanpa bertanya ke aturan orang kedua = MERAH.
  "guard:ubah_pesanan SELF-TEST (tiap aturan bisa memerah, 10 kasus)|python scripts/guardrails/verify_ubah_pesanan.py --self-test"
  "guard:ubah_pesanan (INV-UBAH-PESANAN-01, pesanan bisa diubah sampai yang sudah diambil gudang)|python scripts/guardrails/verify_ubah_pesanan.py"
  "guard:uang_keluar SELF-TEST (tiap aturan bisa memerah, kode benar tidak dituduh)|python scripts/guardrails/verify_uang_keluar.py --self-test"
  "guard:uang_keluar (INV-UANG-KELUAR-01, orang kedua sebelum kas keluar)|python scripts/guardrails/verify_uang_keluar.py"
  # PP-15 — INV-SATU-FAKTUR-01. Pintu tagihan, ongkir, atau barang masuk yang tidak bertanya "sudah pernah dicatat?" = MERAH.
  "guard:satu_faktur SELF-TEST (tiap aturan bisa memerah, kode benar tidak dituduh)|python scripts/guardrails/verify_satu_faktur.py --self-test"
  "guard:satu_faktur (INV-SATU-FAKTUR-01, faktur dan surat jalan dicatat sekali)|python scripts/guardrails/verify_satu_faktur.py"
  "guard:akun_hutang_satu_pintu SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_akun_hutang_satu_pintu.py --self-test"
  "guard:akun_hutang_satu_pintu (INV-HB-01, akun hutang lewat satu pembantu)|python scripts/guardrails/verify_akun_hutang_satu_pintu.py"
  # G6-D (kartu pihak Bagian 4, E8) — INV-PIHAK-01. Setiap jenis jurnal di pemanggil pintu posting terklasifikasi di
  # `party_resolver.KLASIFIKASI` dan dikenal pemeta jenis pihaknya; jenis baru tanpa klasifikasi = MERAH (jurnalnya bisa
  # menulis akun piutang/hutang/uang muka/titipan tanpa ID pihak).
  "guard:party_journal SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_party_journal.py --self-test"
  "guard:party_journal (INV-PIHAK-01, jenis jurnal terklasifikasi di pemeta pihak)|python scripts/guardrails/verify_party_journal.py"
  # FIX-10 (audit 2026-11-09 B3a SSOT-1) — INV-ROLL-02. Status roll dulu ditulis 63+ panggilan di 18 berkas tanpa
  # tabel transisi; kini satu pintu `services/roll_state.transition()` (daftar-izin + CAS + jejak + saldo). Ratchet:
  # penulis `status` inventory_rolls di luar roll_state hanya boleh turun (baseline 0); berkas baru = MERAH.
  "guard:roll_status_writer SELF-TEST (bukti-merah dua arah, 14 kasus + ratchet)|python scripts/guardrails/verify_roll_status_writer.py --self-test"
  "guard:roll_status_writer (INV-ROLL-02, satu penulis status roll)|python scripts/guardrails/verify_roll_status_writer.py"
  # G1-D (keputusan pemilik 7) — INV-LOT-01. Roll pesanan hanya dicadangkan lewat `services/alokasi_pesanan.py`, yang
  # wajib menerima konteks pesanan (aturan lot toko); memanggil mesin roll langsung dari router/layanan lain = MERAH.
  "guard:alokasi_pesanan SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_alokasi_pesanan.py --self-test"
  "guard:alokasi_pesanan (INV-LOT-01, pencadangan roll pesanan satu pintu)|python scripts/guardrails/verify_alokasi_pesanan.py"
  # P1-G — INV-BARIS-01. Barang yang sama boleh ada di dua baris pesanan: jumlah dan nilainya milik barisnya, lewat
  # `services/baris_pesanan.py`. Fungsi yang melepas roll pesanan juga mengenal roll yang dipesan sebagian panjangnya.
  "guard:baris_pesanan SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_baris_pesanan.py --self-test"
  "guard:baris_pesanan (INV-BARIS-01, angka pesanan per baris + pelepas roll)|python scripts/guardrails/verify_baris_pesanan.py"
  # PP-07 — INV-PO-BELI-01. PO dari pintu mana pun disusun `services/po_susun.py` dan harga belinya dicari `services/harga_beli.py`;
  # harga jual barang tidak pernah menjadi harga beli, dan PO hanya lahir dari form Buat PO.
  "guard:susun_po SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_susun_po.py --self-test"
  "guard:susun_po (INV-PO-BELI-01, satu penyusun PO + satu pencari harga beli)|python scripts/guardrails/verify_susun_po.py"
  "guard:angka_gudang SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_angka_gudang.py --self-test"
  "guard:angka_gudang (INV-UANG-GUDANG-01, angka baru dinyatakan uang atau bukan)|python scripts/guardrails/verify_angka_gudang.py"
  # G5-B putaran 5 — INV-JANJI-01. Barang yang sudah tiba untuk pesanan yang menunggu tetap `available`; setiap fungsi yang
  # mengubah roll bebas menjadi terpakai/tertahan/keluar bertanya ke `services/hak_roll.py`, memindahkan janjinya sesudah
  # keadaan barangnya berubah, atau terdaftar beralasan di `baselines/hak_roll.json` (alasan basi = MERAH).
  "guard:hak_roll SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_hak_roll.py --self-test"
  "guard:hak_roll (INV-JANJI-01, roll bebas menghormati janji ke pesanan)|python scripts/guardrails/verify_hak_roll.py"
  # ALUR-KIRIM (29 Des 2026) — INV-KIRIM-01/02. Surat jalan hanya berlaku dari Berangkat atau Serahkan, dan barang pesanan hanya sampai di Transit
  # lewat picking list gudangnya.
  "guard:alur_kirim SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_alur_kirim.py --self-test"
  "guard:alur_kirim (INV-KIRIM-01..04, satu jalan dari rak sampai berangkat, satu hitungan terkirim, resi dan ongkir ekspedisi)|python scripts/guardrails/verify_alur_kirim.py"
  "guard:pemegang_roll SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_pemegang_roll.py --self-test"
  "guard:pemegang_roll (INV-PEMEGANG-01, satu roll satu pemegang)|python scripts/guardrails/verify_pemegang_roll.py"
  "guard:aturan_gudang SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_aturan_gudang.py --self-test"
  "guard:aturan_gudang (INV-ATURAN-GUDANG-01, barang masuk gudang lewat satu pemeriksa aturan)|python scripts/guardrails/verify_aturan_gudang.py"
  "guard:mutu_roll SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_mutu_roll.py --self-test"
  "guard:mutu_roll (INV-MUTU-ROLL-01, mutu roll lewat satu pintu)|python scripts/guardrails/verify_mutu_roll.py"
  # FASE P5 — baseline UX (loading/empty/chart) akhirnya jadi GATE. Sebelum ini
  # `ux_audit.py` hanya dijalankan manual, tak punya `--self-test`, dan angkanya tak
  # pernah dibuktikan: dari 22 "ERROR" yang dilaporkannya, 17 ternyata TUDUHAN PALSU
  # (komponen penampil yang datanya dari props dituduh "tanpa loading"; penjaga
  # `length > 0` & pesan kosong di komponen anak tak dikenali; kata "posting"/"loading"
  # di kalimat JSX dihitung sebagai bukti adanya indikator). Detektornya dibuat
  # SADAR-RUJUKAN + diberi self-test dua arah, lalu 5 gap NYATA diperbaiki
  # (halaman keuangan kosong tanpa kalimat, matriks izin kosong, grafik ekuitas kosong,
  # kartu buka-periode yang melompat masuk) → sekarang 0 ERROR dan dikunci di sini.
  # FASE P6 — aturan W2 (`<select>` bawaan peramban) DINAIKKAN jadi E4/ERROR setelah 13
  # dropdown bawaan terakhir dikonversi ke `KNSelect`: angkanya 0, jadi bisa ditegakkan
  # keras. Detektornya lebih dulu dibuat membaca kode TERSTRIP — versi teks-mentah
  # menuduh palsu `components/KNSelect.jsx` sendiri, berkas yang justru penggantinya.
  "ux_audit SELF-TEST (bukti-merah baseline UX + anti tuduh palsu)|python scripts/ux_audit.py --self-test"
  "ux_audit --strict (INV-UX-01, loading/empty/chart baseline)|python scripts/ux_audit.py --strict"
  # FASE G-0 — satu sumber kebenaran konfigurasi. `--strict` memerah bila ada setting
  # tersembunyi/tombol palsu/mati ATAU ada layar lain yang menulis konfigurasi.
  "config_wiring (INV-CFG-01/04, satu sumber kebenaran)|python scripts/audit_config_wiring.py --strict"
  # Bukti-merah (aturan repo #6): guardrail-nya sendiri harus terbukti bisa memerah.
  # Bagian [6] self-test juga membuktikan optimasi index == hasil regex lama.
  "config_wiring SELF-TEST (bukti-merah guardrail)|python scripts/audit_config_wiring.py --self-test"
  # KF-T8 — INV-CFG-09: cadangan kode untuk kunci registry = bawaan registry (`.get("<daun>", x)`, `<baca> or x`,
  # konstanta). INV-CFG-10: kunci berlapis PT dibaca `value_of` dengan PT dokumennya. Pengecualian beralasan + garis
  # dasar di `scripts/guardrails/config_fallback_allow.json`; butir basi = merah (daftar hanya bisa berkurang).
  "guard:config_fallback SELF-TEST (bukti-merah cadangan ≠ bawaan, konstanta, pengecualian basi)|python scripts/guardrails/verify_config_fallback.py --self-test"
  "guard:config_fallback (INV-CFG-09, cadangan = bawaan registry)|python scripts/guardrails/verify_config_fallback.py"
  "guard:config_entity SELF-TEST (bukti-merah value_of tanpa PT dokumen)|python scripts/guardrails/verify_config_fallback.py --entity --self-test"
  "guard:config_entity (INV-CFG-10, nilai PT diteruskan)|python scripts/guardrails/verify_config_fallback.py --entity"
  # FASE G-4 — hook penautan relasi WAJIB ada di titik lahir tiap dokumen turunan
  # (statik: baca kode). Self-test membuktikan audit ini benar-benar bisa memerah.
  "audit_doc_refs SELF-TEST (bukti-merah relasi dokumen)|python scripts/audit_doc_refs.py --self-test"
  # INV-REF-04 — `link()` menulis relasi DUA ARAH, jadi siapa pun yang MENGHAPUS
  # dokumen wajib menyapu tautan baliknya. Kewajiban itu tak pernah ditulis, dan
  # terukur 2026-08-21 ada LIMA titik penghapusan PRODUKSI tanpa sapuan: amandemen
  # PO menghapus inbound `wms_tasks` (doc_type `grn`) yang sudah bertaut ke PO-nya ·
  # hapus retur beli draf · hapus kontrak supplier · 2× rollback transfer saat SO
  # gagal. Gejalanya muncul lewat residu POC E-7 (`audit_doc_refs --strict` MERAH
  # "Tautan menggantung: 2 temuan") — dan hanya pada gate BERIKUTNYA, karena audit
  # data berjalan SEBELUM POC. Penjaga statik ini menutup SUMBERNYA.
  "guard:ref_unlink SELF-TEST (bukti-merah dua arah, 12 kasus)|python scripts/guardrails/verify_ref_unlink.py --self-test"
  "guard:ref_unlink (INV-REF-04, hapus dokumen wajib sapu tautan balik)|python scripts/guardrails/verify_ref_unlink.py"
  # FASE N — INV-NOTIF-02. Dua kelas cacat alamat notifikasi, keduanya SENYAP:
  #  (K1) peristiwa ber-PEMILIK JELAS disiarkan ke `recipient_role="all"` — terukur
  #       11 dari 35 notifikasi data demo (low_stock 9 · order_approval 1 ·
  #       internal_request_decided 1), sehingga Finance membuka kotaknya dan menemukan
  #       SEMBILAN pesan stok kain yang tak bisa ia tindaklanjuti. Kotak yang isinya
  #       bukan urusan kita adalah kotak yang berhenti dibaca — dan sesudah itu
  #       peringatan pertama yang sungguh penting pun ikut tak terbaca.
  #  (K2) `recipient_role` ditulis BERSAMA `recipient_user`. Ini yang paling menipu:
  #       penyaring pembaca memakai OR, jadi `recipient_role="sales"` +
  #       `recipient_user=<pemegang akun>` BUKAN menyempitkan alamat melainkan
  #       menyiarkan ke SELURUH sales. Penulisnya yakin sedang mempersempit. Terukur
  #       di 5 titik PRODUKSI (job piutang · barang pendingan datang · AR overdue ·
  #       2× persetujuan harga: "Aturan harga ANDA diganti" dikirim ke semua sales).
  # Gate memeriksa KODE (ast) DAN DATA (dokumen hidup ber-alamat "all"), karena kode
  # bisa sudah benar sementara dokumen warisan masih menyiarkan (utang D5).
  "guard:notif_audience SELF-TEST (bukti-merah dua arah, 14 kasus)|python scripts/guardrails/verify_notification_audience.py --self-test"
  "guard:notif_audience (INV-NOTIF-02, alamat notifikasi dari WEWENANG)|python scripts/guardrails/verify_notification_audience.py"
  # BAHASA — antarmuka WAJIB Bahasa Indonesia. Sebelum ini "sudah Indonesia" hanya
  # klaim prosa: satu berkas diterjemahkan, berkas berikutnya kembali Inggris tanpa
  # ada yang memerah. `--strict` memerah bila ADA label Inggris yang dilihat pengguna.
  "audit_i18n_id (label antarmuka Bahasa Indonesia)|python scripts/audit_i18n_id.py --strict"
  "audit_i18n_id SELF-TEST (bukti-merah guardrail bahasa)|python scripts/audit_i18n_id.py --self-test"
  "fix_i18n_id SELF-TEST (codemod tak boleh sentuh kode)|python scripts/fix_i18n_id.py --self-test"
  # INV-UI-02 — id teknis entitas (`ent_ksc`) TIDAK boleh tampil ke pengguna.
  # Terukur 2026-07-29: 5 layar membaca `entity.name` padahal `/api/entities` hanya
  # punya `legal_name`/`short_name`, sehingga POS/Pengaturan/Insentif menampilkan
  # `ent_ksc` dan pilihan entitas Payroll KOSONG. Self-test = bukti-merah.
  "guard:entity_label (INV-UI-02, id entitas tak boleh tampil)|python scripts/guardrails/verify_entity_label.py --self-test"
  # INV-UI-03 — kegagalan backend TIDAK boleh hilang tanpa jejak di layar.
  # Terukur 2026-07-30 (penutupan G-9): 2 layar keuangan terbaru mengirim objek error
  # axios lewat prop `error=` padahal <ErrorNotice> menerima `message=` → komponen
  # `return null`, sehingga SEMUA penolakan backend (alasan wajib · bukti wajib · kasus
  # kembar · 403 entitas lain) tak terlihat sama sekali. Uji backend tetap 100% hijau,
  # jadi hanya penjaga di lapisan UI yang bisa menangkapnya. Self-test = bukti-merah.
  "guard:error_notice (INV-UI-03, error tak boleh senyap)|python scripts/guardrails/verify_error_notice.py --self-test"
  # DP-02 (audit 22 Des) — INV-UI-LUAR-01: halaman aplikasi tidak memuat skrip, gaya, atau huruf dari pihak luar (dulu ada
  # perekam sesi peninggalan alat pembuat awal). Self-test = bukti-merah.
  "guard:tanpa_skrip_luar (INV-UI-LUAR-01, tanpa berkas pihak luar)|python scripts/guardrails/verify_tanpa_skrip_luar.py --self-test"
  "guard:pemilih_alamat (INV-ALAMAT-01, satu pemilih alamat pelanggan)|python scripts/guardrails/verify_pemilih_alamat.py --self-test"
  # INV-ROLE-01 — peran hanya dari REGISTRY & wewenang hanya dari IZIN.
  # Terukur 2026-08-14 (FASE E-8): dua peran baru membongkar 3 kebiasaan lama —
  # (a) peta label peran lokal berisi 4 peran → layar menampilkan "Sales_admin";
  # (b) `["manager","admin"].includes(role)` di layar Faktur Pajak → Finance melihat
  #     layarnya TANPA tombol walau server mengizinkan; sebaliknya tombol uang/pajak
  #     tetap muncul untuk sales lalu ditolak 403 di belakang;
  # (c) registry peran bercabang di 3 berkas (server · layar · beranda).
  # Self-test = bukti-merah (menyuntik pelanggaran → wajib tertangkap).
  "guard:role_label (INV-ROLE-01, peran dari registry & izin)|python scripts/guardrails/verify_role_label.py --self-test"
  # PR-T7 — INV-ROLE-02: tombol & panggilan data di SELURUH layar dari izin, bukan nama peran (ratchet per berkas:
  # `roleIs(`, `roleSatisfies(`, `.includes(…role)`, `role === "<id>"`). Sisa garis dasar = milik unit lain (catatan
  # `pemegang` di baselines/role_gate_ui.json). Self-test menyisipkan dua gerbang nama peran → wajib memerah.
  "guard:role_gate_ui SELF-TEST (bukti-merah sisipan roleIs/includes(role))|python scripts/guardrails/verify_role_gate_ui.py --self-test"
  "guard:role_gate_ui (INV-ROLE-02, tombol dari izin)|python scripts/guardrails/verify_role_gate_ui.py"
  # G2-C1 — INV-ROLE-03: wewenang di BACKEND dari izin (ratchet per berkas: `role_in(…)`, `category_of(…)`,
  # `== / != "admin"`; audit 06 §6 Fase 0). Self-test menyisipkan dua gerbang nama peran → wajib memerah.
  "guard:role_gate_api SELF-TEST (bukti-merah sisipan role_in/== admin)|python scripts/guardrails/verify_role_gate_api.py --self-test"
  "guard:role_gate_api (INV-ROLE-03, wewenang backend dari izin)|python scripts/guardrails/verify_role_gate_api.py"
  # G1-E — INV-SCOPE-02: pintu yang mengambil dokumen terdaftar wajib memeriksa badan usaha & pemiliknya lewat
  # `services/owner_scope` (atau pagar cakupan lain). Ratchet per berkas: garis dasar hanya boleh menyusut.
  "guard:doc_fence SELF-TEST (bukti-merah dua arah)|python scripts/guardrails/verify_doc_fence.py --self-test"
  "guard:doc_fence (INV-SCOPE-02, dokumen lewat pagar PT & pemilik)|python scripts/guardrails/verify_doc_fence.py"
  # PR-T5 — INV-PERM-01: tiap pasangan izin di katalog diperiksa server (literal, katalog persetujuan, atau daftar
  # "diperiksa dinamis" bertanda berkas pemeriksanya); tiap sumber daya tepat satu modul & berlabel; tiap aksi berlabel.
  "guard:permission_checked SELF-TEST (bukti-merah sisipan izin tanpa pemeriksa)|python scripts/guardrails/verify_permission_checked.py --self-test"
  "guard:permission_checked (INV-PERM-01, izin di katalog diperiksa server)|python scripts/guardrails/verify_permission_checked.py"
  "guard:izin_layar SELF-TEST (bukti-merah hak yang tidak ada di katalog)|python scripts/guardrails/verify_izin_layar.py --self-test"
  "guard:izin_layar (INV-PERM-03, hak yang ditanyakan layar ada di katalog)|python scripts/guardrails/verify_izin_layar.py"
  # INV-UI-04 — field TURUNAN (hanya ada di respons DETAIL) tak boleh dibaca dari
  # objek hasil DAFTAR. Terukur 2026-08-15 (penutupan E-6, ditemukan uji LAYAR):
  # pita "Dipenuhi dari Badan Usaha Lain" (E9.2 · US23/US24 — "diambil dari CV Kanda
  # Suka lewat KSC/IC-00006") TIDAK PERNAH tampil. Backend benar & POC E-9 hijau
  # 44/44 karena keduanya memeriksa `GET /sales-orders/{id}`; yang salah adalah dari
  # mana LAYAR mengambilnya — `OrderDetailPanel` membaca `sel.interco_supply`
  # sedangkan `sel` berasal dari `GET /dashboard` → `orders[]` yang TIDAK memuat
  # field turunan itu. Akibatnya `(sel.interco_supply || []).length > 0` selalu 0:
  # blok JSX di-skip tanpa error, tanpa layar merah, tanpa jejak konsol.
  # Risiko nyata: orang menerbitkan permintaan beli KEDUA untuk barang yang sudah
  # di jalan dari PT saudara. Hanya penjaga di lapisan aliran-data UI yang bisa
  # menangkap kelas bug ini.
  "guard:derived_fields (INV-UI-04, field turunan tak boleh dari respons daftar)|python scripts/guardrails/verify_derived_fields.py"
  # FASE E-0 (E0.9/E0.10) — PAGAR ANTI-REGRESI ISOLASI ENTITAS.
  # Lapisan statik saja di kolam paralel (tanpa DB/HTTP tidak berlaku, jadi ini
  # memakai DB tapi read-only & cepat). Sapuan runtime penuh dijalankan di blok
  # runtime di bawah. Self-test = bukti-merah bahwa pagar ini benar-benar memerah.
  "audit_entity_isolation SELF-TEST (bukti-merah pagar isolasi)|python scripts/audit_entity_isolation.py --self-test"
  # FASE E-3 (user story 7) — PAGAR TULIS MODE "SEMUA ENTITAS".
  # Terukur 2026-08-10: POST /api/customers dengan header `X-Entity-Id: all`
  # mengembalikan 200 dan dokumennya mendarat di badan usaha HOME pengguna —
  # admin membuat dokumen sambil melihat gabungan, sistem memilih bukunya
  # diam-diam. Keputusan tabel rute ada di `backend/entity_write_guard.py`;
  # self-test ini membuktikan pagar bisa MEMERAH (tanpa butuh DB/HTTP).
  "guard:write_scope SELF-TEST (INV-ENTITY-02, mode gabungan hanya-lihat)|cd backend && python -m entity_write_guard --self-test"
  # FASE E-4 (E4.1) — PAGAR PEMAKAIAN GUDANG PER BADAN USAHA.
  # Aturan "gudang khusus" hanya sekuat titik terlemahnya: satu endpoint tulis baru
  # yang menerima `warehouse_id` tanpa memanggil `assert_usable` sudah cukup untuk
  # menaruh barang di gudang badan usaha lain. Gate statik ini menyapu SELURUH
  # router (AST, tanpa server) dan MEMERAH bila ada endpoint tulis pemilih gudang
  # yang tak berpagar; pembebasan wajib ditulis eksplisit beserta alasannya.
  "guard:warehouse_scope SELF-TEST (E4.1, gudang khusus badan usaha)|python scripts/audit_warehouse_scope.py --self-test"
)

STATIK_TMP="$(mktemp -d /tmp/kn_gate_statik.XXXXXX)"
trap 'rm -rf "$STATIK_TMP"' EXIT

statik_pool () {  # jalankan semua gate statik dgn maksimal $JOBS pekerja
  local i=0 spec label cmd
  for spec in "${STATIK[@]}"; do
    label="${spec%%|*}"; cmd="${spec#*|}"
    (
      s=$SECONDS
      out="$(cd "$ROOTDIR" && bash -c "$cmd" 2>&1)"; rc=$?
      printf '%s' "$out" > "$STATIK_TMP/$i.out"
      printf '%s %s\n' "$rc" "$((SECONDS-s))" > "$STATIK_TMP/$i.rc"
    ) &
    while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do sleep 0.2; done
    i=$((i+1))
  done
  wait
}

collect_statik () {  # baca hasil kolam → cetak berurutan + isi SNAMES/SRESULTS
  local i=0 spec label rc dt
  echo -e "\n${CYAN}${BOLD}══ HASIL GATE STATIK (kolam paralel · ${JOBS} pekerja) ══${RST}"
  for spec in "${STATIK[@]}"; do
    label="${spec%%|*}"
    read -r rc dt < "$STATIK_TMP/$i.rc" 2>/dev/null || { rc=1; dt=0; }
    echo -e "\n${CYAN}${BOLD}▶ ${label}${RST}"
    cat "$STATIK_TMP/$i.out" 2>/dev/null
    if [ "$rc" -eq 0 ]; then
      echo -e "  ${GREEN}✓ ${label} PASS${RST} (${dt}s)"; SNAMES+=("$label"); SRESULTS+=("PASS (${dt}s)")
    else
      echo -e "  ${RED}✗ ${label} FAIL (rc=$rc)${RST} (${dt}s)"; SNAMES+=("$label"); SRESULTS+=("FAIL (${dt}s)"); OVERALL=1
    fi
    i=$((i+1))
  done
}

# Mulai gate statik. Di mode ber-DB ia menumpang jalan bersama blok DB/runtime —
# TETAPI TIDAK BOLEH menumpang bersama `seed_realistic`.
#
# RACE NYATA (terukur 2026-08-21 — 1 dari 7 jalan `--full`, jadi ia memang jarang
# dan justru itu bahayanya): `seed_realistic` MENGHAPUS ±60 koleksi lalu mengisinya
# ulang selama ~15 s. Sebagian gate di kolam statik menyentuh Mongo/API SUNGGUHAN
# (`audit_config_wiring` memakai `MongoClient`; `audit_entity_isolation --self-test`
# MENULIS lalu memulihkan fixture dua entitas). Kalau salah satunya jatuh tepat di
# JENDELA KOSONG itu, ia membaca/memulihkan keadaan kosong sehingga sesudah seed
# selesai koleksinya TETAP kosong.
#
# Gejalanya sudah pernah terlihat dan sangat menyesatkan: tepat sesudah
# "seed_realistic PASS", `verify_data_integrity` melapor `suppliers`,
# `payment_terms`, `approval_rules`, `purchase_requisitions` **KOSONG**, lalu 15
# gate berikutnya memerah beruntun (cakupan relasi dokumen jatuh ke 0–17%, lima POC
# FASE G mati) — semuanya BUKAN bug, semuanya sesat. Satu jalan berikutnya hijau
# lagi tanpa ada kode yang berubah, dan gate yang "kadang merah tanpa sebab" adalah
# gate yang akhirnya diabaikan orang.
#
# Pengecualian dengan alasan yang SAMA sudah ada di berkas ini untuk
# `numeric_bounds` ("WAJIB berurutan & SEBELUM seed") — kolam statiknya saja yang
# belum. Biaya menundanya ~nol: kolam statik ±40 s, blok runtime sesudah seed ±250 s.
STATIK_PID=""
STATIK_STARTED=0
start_statik () {
  [ "$STATIK_STARTED" -eq 1 ] && return 0
  STATIK_STARTED=1
  if [ "$PARALLEL" -eq 1 ]; then
    echo -e "${YEL}  Gate STATIK dijalankan di latar belakang (${#STATIK[@]} gate · ${JOBS} pekerja).${RST}"
    statik_pool & STATIK_PID=$!
  else
    # Berurutan: hasilnya dicetak langsung oleh `run_gate`, jadi `STATIK_PID`
    # DIBIARKAN kosong supaya `collect_statik` (pembaca berkas kolam) tidak jalan
    # dan tidak melaporkan 34 gate "FAIL" karena berkasnya memang tak pernah ada.
    for spec in "${STATIK[@]}"; do run_gate "${spec%%|*}" "${spec#*|}"; done
  fi
}
# Tanpa Mongo atau mode --quick: tidak ada seed yang bisa ditabrak → mulai sekarang.
if [ "$MODE" = "quick" ] || [ -z "${MONGO_URL:-}" ]; then start_statik; fi

# --- Deteksi backend + auth ---
BACKEND_UP=0; AUTH_READY=0
if [ "$MODE" != "quick" ]; then
  if curl -s -o /dev/null -w "%{http_code}" http://localhost:8001/api/ 2>/dev/null | grep -qE "^[2-4]"; then
    BACKEND_UP=1; echo -e "${GREEN}  Backend RUNNING${RST}"
    AC=$(curl -s -o /dev/null -w "%{http_code}" -X POST http://localhost:8001/api/auth/login -H "Content-Type: application/json" -d '{}' 2>/dev/null)
    if [ "$AC" != "404" ] && [ "$AC" != "000" ]; then AUTH_READY=1; echo -e "${GREEN}  Auth tersedia (HTTP $AC) — gate runtime dijalankan${RST}"; else echo -e "${YEL}  Auth belum ada (HTTP $AC) — gate runtime di-SKIP${RST}"; fi
  else
    echo -e "${YEL}  Backend down — gate runtime di-SKIP (Phase 0).${RST}"
  fi
else
  echo -e "${YEL}  Mode --quick: hanya gate STATIK (tanpa DB/backend/seed).${RST}"
fi

# numeric_bounds: statik + RUNTIME (login admin + probe POST). WAJIB berurutan &
# SEBELUM seed — kalau berbarengan dgn seed, user admin sedang dihapus/ditulis.
run_gate "guard:numeric_bounds SELF-TEST (bukti-merah tanda minus-sah)" "python scripts/guardrails/verify_numeric_bounds.py --self-test"
run_gate "guard:numeric_bounds (INV-NUM-01, statik+runtime)" "python scripts/guardrails/verify_numeric_bounds.py"

if [ "$MODE" = "quick" ]; then
  skip_gate "seed_realistic" "mode --quick"
  skip_gate "verify_data_integrity" "mode --quick"
  skip_gate "gate runtime (IDOR/race/state/sweep/health)" "mode --quick"
  skip_gate "config_roundtrip (INV-CFG-08, tiap kunci tulis→baca tiga jalur)" "mode --quick"   # KF-T8
  skip_gate "INV-GATE-01 anti-residu" "mode --quick"
else

# ============ SEED + DATA (butuh Mongo) ============
if [ -n "${MONGO_URL:-}" ]; then
  run_gate "seed_realistic (data uji bersih)" "python seed_realistic.py >/dev/null 2>&1"
  # Seed SUDAH selesai → aman menyalakan kolam statik (lihat catatan RACE di atas).
  start_statik
  run_gate "verify_data_integrity (229 invarian domain/GL/alert/ledger/config/relasi/pembayaran/selisih/bank/kasus/kontrabon/antar-entitas)" "python scripts/verify_data_integrity.py"
  # F0-C — kepatuhan multi-entity: (1) DB tanpa dokumen SCOPED tanpa field entitas,
  # (2) STATIK: router yang query koleksi SCOPED WAJIB memakai `entity_scope`.
  # Dulu hanya dijalankan lewat seed_reset.sh sehingga `gate.sh` bisa HIJAU
  # padahal ada 5 kebocoran lintas-PT. Sekarang gate utama juga memeriksanya.
  run_gate "verify_entity_scoping (F0-C, DB + STATIK anti-kebocoran PT)" "cd backend && python -m scripts.verify_entity_scoping"
  # FASE G-4 — cakupan & kesehatan relasi dokumen pada DATA (bukan hanya kode):
  # surat yang punya sumber WAJIB menaut sumbernya; tak ada tautan menggantung.
  run_gate "audit_doc_refs (INV-REF cakupan data + kesehatan tautan)" "python scripts/audit_doc_refs.py --strict"
  # INV-ROLL-01 — IDENTITAS ROLL (statik KODE + DATA). Nomor roll adalah identitas kain
  # di dunia nyata (dicetak di label, dipindai di rak, dicari di layar). Ternyata ia
  # dibuat di 9 tempat dengan 4 cara dan tak pernah dijaga. Terukur 2026-08-18:
  #   · `return_service` menulis ke `roll_number` (bukan `roll_no`) → SETIAP roll hasil
  #     retur pelanggan tampil TANPA nomor & tak bisa dicari (1 dari 59 roll, juga
  #     tanpa `unit`). Drift-nya bertahan karena field salah itu punya PEMBACANYA
  #     SENDIRI (`ReturnQuarantinePanel` + 2 service ber-`roll_no or roll_number`),
  #     jadi satu layar tampak benar sementara layar lain kosong.
  #   · 3 nomor dipakai 10 roll (`RL-00002` dipegang DUA badan usaha; `RL-00042` oleh
  #     4 roll) karena penghitung LOKAL yang selalu mulai dari 1, `count_documents()+1`,
  #     dan potongan roll yang menyalin nomor induk lewat `dict(roll)`.
  # Bukti-merah pada kode SEBELUM perbaikan: 19 pelanggaran (7 K1 · 8 K2 · 4 K3);
  # lapisan DATA dibuktikan memerah untuk keempat pemeriksaannya (D1–D4) dengan nol residu.
  run_gate "guard:roll_identity SELF-TEST (bukti-merah + anti tuduh palsu)" "python scripts/guardrails/verify_roll_identity.py --self-test"
  run_gate "guard:roll_identity (INV-ROLL-01, satu nomor untuk satu roll)" "python scripts/guardrails/verify_roll_identity.py"
  # INV-RFID-01 (P-1 gelombang 2026-09) — potongan roll dulu MEWARISI rfid_tag_id induk
  # (dua benda fisik, satu tag; terukur 3 tag kembar di data demo). Pintu tunggal
  # insert_child_roll() kini me-reset tag; lapisan DATA menolak tag yang dipakai >1 roll aktif.
  run_gate "guard:rfid_tag_unique SELF-TEST (bukti-merah dua arah, 7 kasus)" "python scripts/guardrails/verify_rfid_tag_unique.py --self-test"
  run_gate "guard:rfid_tag_unique (INV-RFID-01, satu tag untuk satu roll aktif)" "python scripts/guardrails/verify_rfid_tag_unique.py"
else
  skip_gate "seed_realistic" "MONGO_URL tak tersedia"
  skip_gate "verify_data_integrity" "MONGO_URL tak tersedia"
  skip_gate "audit_doc_refs" "MONGO_URL tak tersedia"
fi

# ============ KF-T8 — INV-CFG-08: putaran pengaturan (lingkungan B, tanpa backend & tanpa MongoDB asli) ============
# Tiap kunci registry: tulis grup → baca `GET /api/config/effective` + `value_of` + pembaca lama → lapisan PT → cabut →
# nilai tak sah 400 → tanpa alasan 400 → pulihkan (P1–P8, `backend/tests_mem/test_KFT8_putaran_pengaturan.py`, ±90 dtk).
# Tanpa mongomock-motor gate ini MERAH, bukan dilewati.
if python -c "import mongomock_motor" 2>/dev/null; then
  run_gate "config_roundtrip (INV-CFG-08, tiap kunci tulis→baca tiga jalur)" "python -m pytest backend/tests_mem/test_KFT8_putaran_pengaturan.py -n 0 -q"
else
  run_gate "config_roundtrip (INV-CFG-08, tiap kunci tulis→baca tiga jalur)" "echo 'pasang mongomock-motor (lihat 03_LINGKUNGAN_UJI §3)'; exit 1"
fi

# ============ T-31/T-26 — kontrak pemenang sample dan PO bahan makloon (lingkungan B, tanpa backend & tanpa MongoDB asli) ============
# INV-RND-KONTRAK-01, INV-RND-WARNA-01, INV-MKO-PO-01, INV-BELI-TUTUP-01: kontrak tidak pernah hilang diam-diam (masa berlaku lewat, server mati di
# tengah ACC, handfeel), dan bahan makloon tidak dibeli dua kali. Di sini karena POC FASE F berhenti di TEST 5, sebelum bagian kontraknya. ±60 dtk.
if python -c "import mongomock_motor" 2>/dev/null; then
  run_gate "kontrak_pemenang (INV-RND-KONTRAK-01, INV-RND-WARNA-01)" "python -m pytest backend/tests_mem/test_T31_kontrak_pemenang.py backend/tests_mem/test_T31_warna_tegas_dan_kontrak.py backend/tests_mem/test_T31_warna_labdip_varian.py -n 0 -q"
  run_gate "angka_sah (INV-NUM-03, NaN dan tak hingga ditolak semua isian)" "python -m pytest backend/tests_mem/test_GB_ANGKA_SAH.py -n 0 -q"
  run_gate "isi_tagihan (INV-ISI-TAGIHAN-01, faktur yang sama lewat semua pintu)" "python -m pytest backend/tests_mem/test_GB_PP12_satu_pemeriksa.py backend/tests_mem/test_GB_PP12_tagihan_po.py backend/tests_mem/test_GB_PP12_tinjauan.py backend/tests_mem/test_GB_PP12_retur_dibukukan.py -n 0 -q"
  run_gate "versi_warna (INV-VP-03)" "python -m pytest backend/tests_mem/test_VP3_pesan_versi.py backend/tests_mem/test_VP3_sesudah_pesan.py backend/tests_mem/test_VP3_pembaca_jual.py -n 0 -q"
  run_gate "varian_pemasok (INV-VP-01, INV-VP-02)" "python -m pytest backend/tests_mem/test_VP1_varian_pemasok.py backend/tests_mem/test_VP2_pemasok_antar_pt.py backend/tests_mem/test_VP2_sakelar_dan_kunci.py -n 0 -q"
  run_gate "po_bahan_makloon (INV-MKO-PO-01, INV-BELI-TUTUP-01)" "python -m pytest backend/tests_mem/test_T26_po_bahan_makloon.py backend/tests_mem/test_T26_po_bahan_lanjut.py -n 0 -q"
  run_gate "angka_gudang (INV-UANG-GUDANG-01, semua jawaban dibaca sebagai petugas gudang)" "python -m pytest backend/tests_mem/test_GB_PP07_gudang_angka_dikenal.py -n 0 -q"
  run_gate "stok_satu_layar (INV-STOK-KEADAAN-01, INV-STOK-JANJI-01, kartu = daftarnya dan satu rumus siap dijanjikan)" "python -m pytest backend/tests_mem/test_STOK1_satu_dunia.py backend/tests_mem/test_STOK2_tinjauan.py -n 0 -q"
  run_gate "mutu_dan_batas_retur (INV-LOT-01 mutu toko, INV-RETUR-BATAS-01, INV-EKSPOR-UANG-01 izin kolom)" "python -m pytest backend/tests_mem/test_OKT1_unduhan_izin.py backend/tests_mem/test_OKT1_mutu_toko.py backend/tests_mem/test_OKT1_batas_retur.py backend/tests_mem/test_OKT1_lembar_inspeksi.py -n 0 -q"
else
  run_gate "kontrak_pemenang (INV-RND-KONTRAK-01, INV-RND-WARNA-01)" "echo 'pasang mongomock-motor (lihat 03_LINGKUNGAN_UJI §3)'; exit 1"
fi

# ============ RUNTIME (butuh backend + auth) ============
if [ $AUTH_READY -eq 1 ]; then
  # Sidik jari SEBELUM gate runtime → dipakai gate anti-residu di bawah.
  python scripts/gate_residue.py --save || true

  run_gate "guard:cross_entity (INV-ENTITY-01, IDOR multi-PT)" "python scripts/guardrails/verify_cross_entity.py"
  run_gate "guard:nonfinancial_sweep (INV-ENTITY-01+, IDOR non-finansial)" "python scripts/guardrails/verify_nonfinancial_sweep.py"
  # AUDIT 2026-09-21 (KN-A01..A07, A08, C03, C05) — penjaga entitas jalur TULIS + isolasi
  # pesanan sampel (R-3a; menggantikan uji lama yang menunjuk /sample-requests yang mati)
  # + konstanta bersama (GREEN gate RFID · status fisik roll · PO terbuka). Masuk gate
  # DEFAULT supaya regresi kelas "penjaga dipasang di GET lalu terlewat di aksi" memerah.
  run_gate "audit_2026_09_21 (penjaga entitas aksi tulis · R-3a sampel · konstanta bersama)" \
    "cd backend && python -m pytest tests/test_kn_audit_2026_09_21.py -q"
  run_gate "ekspor_uang (INV-EKSPOR-UANG-01, kolom uang Pusat Export = layarnya)" "cd backend && python -m pytest tests/test_okt1_ekspor_uang_mongo.py -q"
  # F0-C — bukti PERILAKU (bukan statik) untuk 3 endpoint yang pernah bocor lintas-PT:
  # kartu asal produk · roll retur · jejak konversi satuan. Memakai BUKTI-MERAH
  # (fixture di PT lain dibuat lebih dulu) supaya "0 kebocoran" tidak bisa palsu.
  run_gate "POC F0-C (isolasi lintas-entitas: kartu asal · roll retur · jejak UoM)" "python backend/test_f0c_scoping_leak_poc.py"
  # FASE E-0 — PAGAR ANTI-REGRESI ISOLASI ENTITAS (E0.9 + E0.10). Inilah gate yang
  # mencegah 21 kebocoran yang baru ditutup kembali muncul lewat router baru:
  #   [1] SAPUAN 301 endpoint GET × 2 sales beda entitas → MERAH bila ada `ent_*` asing
  #   [2] IDOR dokumen PT lain (15 endpoint by-id) → wajib 403/404
  #   [3] STATIK: registry lengkap · router ter-scope · nol dokumen tanpa entitas
  run_gate "audit_entity_isolation (E0.9/E0.10 — 0 kebocoran lintas-entitas)" "python scripts/audit_entity_isolation.py"
  # FASE E-0 — POC bukti-merah 21 kebocoran L1–L21 (satu berkas, self-cleanup).
  run_gate "POC FASE E-0 (bukti-merah L1–L21: notifikasi·denda·audit·lot·AR·transfer·dokumen·pratinjau)" "python backend/test_core_e0_isolation_poc.py"
  # FASE E-3 (user story 7) — POC runtime pagar tulis mode gabungan (self-cleanup).
  run_gate "POC FASE E-3 (mode “Semua Entitas” hanya-lihat: 409 menuntun · master bersama tetap boleh)" "python backend/test_core_e3_write_guard_poc.py"
  # FASE E-4 (E4.1 + E4.7) — POC runtime gudang bersama/khusus & harga per badan
  # usaha (self-cleanup, nol residu). Menjaga dua hal yang mudah rusak diam-diam:
  # (a) gudang khusus badan usaha lain tidak boleh dipakai/terlihat,
  # (b) satu produk boleh berbeda harga per badan usaha, dan harga TERBARU-lah
  #     yang dipakai (bug hari-sama yang ditemukan POC ini).
  run_gate "POC FASE E-4 (gudang bersama/khusus · harga per badan usaha · CSV)" "python backend/test_core_e4_poc.py"
  # FASE E-4 (E4.2/E4.3) — POC master BERLAPIS global → badan usaha (self-cleanup).
  # Menjaga tiga hal yang paling mudah rusak diam-diam saat koleksi master pindah
  # SHARED → SCOPED: (a) baris global TIDAK boleh hilang dari layar, (b) daftar
  # efektif tidak boleh kembar (dropdown pesanan/POS), (c) mengubah baris global
  # dari konteks satu badan usaha harus DITOLAK, bukan mengubah nilai seluruh grup.
  run_gate "POC FASE E-4 master berlapis (global→badan usaha · override · kop surat per PT)" "python backend/test_core_e4_master_layers_poc.py"
  # FASE E-5 — POC VISIBILITAS STOK (Keputusan #1 pemilik). Menjaga empat hal yang
  # mudah rusak diam-diam begitu ada router/enrichment stok baru:
  #   (a) papan stok peran non-lintas: rincian HANYA badan usaha sendiri, angka grup
  #       tetap ada sebagai `global_total` (agregat, tanpa rincian gudang PT lain);
  #   (b) `/pegging/rolls` ter-scope `owner_entity_id`;
  #   (c) mutasi pindah-kepemilikan tetap TERLIHAT (jejak wajib) tetapi badan usaha
  #       lawan hanya boleh muncul sebagai NAMA SINGKAT — bukan id teknis `ent_*`,
  #       bukan nama badan hukum;
  #   (d) Kartu Riwayat Produk `/history/{id}` ter-scope (dulu sama sekali tidak,
  #       sales PT-A ikut membaca mutasi PT-B lengkap dengan lot & gudangnya).
  run_gate "POC FASE E-5 (papan stok agregat · pegging · mutasi lintas-PT nama singkat · kartu riwayat)" "python backend/test_core_e5_visibility_poc.py"
  run_gate "POC FASE E-7 (pagar entitas grup · HPP taksiran berlabel · permintaan internal · kas grup dihapus · pinjaman & pindah aset antar-PT)" "python backend/test_core_e7_interco_poc.py"
  # FASE E-8 GELOMBANG 1 — DUA PERAN BARU (`sales_admin` · `finance`). Menjaga enam hal
  # yang mudah rusak diam-diam begitu ada endpoint/peran/menu baru:
  #   (a) registry peran IDENTIK di server · layar · beranda (peran baru tak boleh
  #       mendarat di layar kosong);
  #   (b) pemisahan tugas E8.2: sales kehilangan faktur pajak, kwitansi AR, keputusan
  #       selisih bayar, pegging & "tandai diterima" — tetapi tetap boleh MELIHAT;
  #   (c) Admin Sales boleh Konfirmasi/Tandai-diterima/PR/ambil-dari-PT-lain, TIDAK
  #       boleh menyentuh uang, pajak, settlement, maupun menyetujui nilai;
  #   (d) Finance boleh uang masuk & pajak keluaran, TIDAK boleh membuat pesanan;
  #   (e) penugasan banyak badan usaha + mode gabungan yang benar-benar menggabungkan
  #       (dan tetap HANYA-LIHAT), isolasi peran 1-penugasan tak berubah;
  #   (f) peran bukan teks bebas: salah ketik ditolak dengan menyebut pilihan sah.
  run_gate "POC FASE E-8 G1 (peran sales_admin & finance · pemisahan tugas · penugasan entitas)" "python backend/test_core_e8_roles_poc.py"
  # FASE E-8 GELOMBANG 2 & 3 — MEJA KERJA · VERIFIKASI · KEPUTUSAN PEMENUHAN.
  # POC ini sudah 92/92 sejak sesi 2026-08-14 tetapi BELUM terdaftar sebagai pagar,
  # jadi seluruh Meja Admin Sales & Meja Finance bisa memerah diam-diam. Yang dijaga:
  #   (a) US11 kepemilikan data sales berpagar sampai ke DETAIL (membuka pesanan rekan
  #       lewat id langsung harus 403 — membatasi daftar saja hanyalah kosmetik);
  #   (b) US12 perjalanan pesanan read-only menjawab "pesanan saya di mana?" tanpa
  #       membuka layar gudang (`/api/wms/tasks` tetap 403 untuk sales);
  #   (c) US15 Meja Admin Sales = 8 antrean berjumlah, dan faktur pajak / uang masuk
  #       TIDAK boleh nyasar ke meja ini (itu wewenang Finance);
  #   (d) US16/US22 tiga pilihan pemenuhan beserta KELAYAKAN + alasan bila mati, lalu
  #       "ambil dari PT lain" jalan ujung-ke-ujung (PIN → transaksi antar-PT kembar →
  #       jejak dua arah ke pesanannya, E8.12) dan ambang rupiah benar-benar menahan;
  #   (e) US17 verifikasi administratif terpisah dari persetujuan manajer, dan
  #       sakelarnya bawaan MATI (instalasi lama tak berubah perilaku);
  #   (f) US20 Meja Finance = 5 antrean; Finance tak bisa membuat/mengonfirmasi pesanan.
  run_gate "POC FASE E-8 G2/G3 (meja admin sales & finance · verifikasi · keputusan pemenuhan)" "python backend/test_core_e8_desk_poc.py"
  # FASE E-9 — RANTAI JUAL → BELI INTERNAL ANTAR-PT → RETUR BERANTAI (skenario pemilik).
  # Satu skrip menjalankan rantai penuh lewat HTTP nyata dan menjaga enam sambungan
  # yang dulu putus/berbahaya (`ANALISIS_FLOW_RETUR_BERANTAI.md`):
  #   R1 penerimaan barang antar-PT MEMICU pemenuhan pesanan yang menunggu stok
  #      (+ pemberitahuan ke Admin Sales yang menyebut nomor pesanannya);
  #   R2 transaksi antar-PT tertaut pesanan pemicunya (layar pesanan & Papan Pending SO);
  #   R3 jalur pindah-kepemilikan at-cost DITOLAK untuk barang asal pembelian internal,
  #      dengan kalimat yang menuntun ke Retur Antar-PT;
  #   R4 yang dikirim balik adalah roll HASIL RETUR PELANGGAN — roll bagus tetap tinggal
  #      (dijaga dua mekanisme: `roll_ids` pilihan manusia + prioritas `origin_type`);
  #   R5 jejak asal (supplier/PO) & riwayat perolehan SELAMAT melewati retur pelanggan +
  #      dua kali pindah kepemilikan — tanpa membocorkan id teknis badan usaha (E5.3);
  #   R6 ketiga retur saling tertaut, terbaca dari dokumen MANA PUN, dan rincian
  #      badan usaha lain diringkas untuk peran non-lintas-PT.
  # Self-cleanup: memakai produk `prod_e9_*` sendiri lalu menghapus seluruh jejaknya.
  run_gate "POC FASE E-9 (rantai jual→beli internal antar-PT→retur berantai · 41 pemeriksaan)" "python backend/test_core_rantai_retur_poc.py"
  # UTANG MIGRASI (ii) FASE E-8 — "CEK KENYATAAN PERAN". Menjaga janji bahwa daftar
  # "akun `manager` yang sebenarnya Admin Sales/Finance" dihitung dari JEJAK NYATA:
  #   R1 akun warisan ditemukan (kuasa berlebih → Admin Sales) DENGAN bukti per izin;
  #   R2 manajer sungguhan TIDAK ikut dituduh (tanpa cek ini "temuan" tak ada artinya);
  #   R3 akun tanpa jejak tidak ditebak · R4 admin tidak dinilai dari aktivitas;
  #   R5 satu orang mengerjakan pesanan DAN uang/pajak → usulan DUA akun (SD2);
  #   R6 jejak di luar izin peran sekarang ditandai per baris;
  #   R7 laporan wewenang hanya untuk yang berhak (sales/sales_admin/finance → 403);
  #   R8 terap HANYA menerima peran usulan (salah-klik tidak memindahkan wewenang);
  #   R9 terap mencabut sesi + menyimpan POTRET BUKTI di jejak audit;
  #   R10 BUKTI-MERAH: mencabut `order.verify` dari matriks izin yang BERLAKU harus
  #       mengubah usulan — membuktikan tidak ada tabel kedua yang bisa bercabang.
  run_gate "POC Cek Kenyataan Peran (utang migrasi ii E-8 · usulan peran dari jejak nyata)" "python backend/test_core_role_reality_poc.py"
  # AUDIT SALES vs ADMIN SALES (item yang diparkir di plan.md §8, dibuka 2026-08-15).
  # Menutup kelas cacat yang tak dilihat gate mana pun: **menu terlihat, datanya 403**.
  # `check_nav_map` menilai navigasi terhadap dirinya sendiri; gate isolasi menilai
  # kebocoran antar-PT; tidak ada yang menilai "menu ini benar-benar bisa dipakai oleh
  # peran yang melihatnya". Audit ini menyilangkan navigasi NYATA (sidebar + tab hub,
  # termasuk overlay ROLE_NAV) dengan HTTP nyata memakai token tiap peran.
  # Ada `--self-test` (bukti-merah) supaya penilaiannya sendiri bisa dipercaya.
  run_gate "audit_sales_roles_ux SELF-TEST (bukti-merah penilaian layar mati)" "python scripts/audit_sales_roles_ux.py --self-test"
  # Diperluas 2026-08-15 ke SEMUA peran + "panel mati" (403 di satu panel) kini TEMUAN,
  # bukan peringatan kuning. Sebelumnya 11 kasus nyata hidup di bawah warna kuning itu,
  # termasuk finance yang kehilangan SELURUH referensi layar "Kasus Keuangan" hanya
  # karena satu `GET /suppliers` 403 ikut di dalam `Promise.all` yang sama.
  run_gate "audit_sales_roles_ux (SEMUA peran: nol layar & panel mati)" "python scripts/audit_sales_roles_ux.py"
  # POC F-2 — izin baca yang diberikan TERBUKTI bekerja, pagar TIDAK ikut longgar,
  # KPI beranda tidak berbohong, tombol lahir dari izin. Termasuk BUKTI-MERAH:
  # mencabut izinnya dari matriks yang BERLAKU harus membuat POC ini memerah.
  run_gate "POC F-2 Akses & UI/UX per peran (izin baca · pagar · KPI jujur · bukti-merah)" "python backend/test_core_role_access_poc.py"
  # POC F-1b — UTANG MIGRASI (i): kas tingkat grup → per badan usaha (E7e).
  # Data demo hari ini NOL baris tingkat grup, jadi menjalankan alat migrasinya di data
  # bersih hanya mencetak "tidak ada yang perlu dimigrasikan" — itu kebetulan, bukan bukti.
  # POC ini MEMBUAT ULANG keadaan warisan (1 rekening "Kas Besar Grup" + 13 transaksi
  # dengan 4 lapis bukti + 2 baris tak terbuktikan), menjalankan alatnya sungguhan, lalu
  # memeriksa baris demi baris; semuanya dipulihkan (nol residu). POC ini menemukan &
  # menutup cacat nyata: baris yang pemiliknya diputuskan ORANG lewat kasus keuangan
  # tetap menunjuk rekening GRUP, sehingga rekening itu tak pernah bisa dinonaktifkan.
  run_gate "POC F-1b Migrasi kas tingkat grup (utang migrasi i · 4 lapis bukti · idempotent)" "python backend/test_core_group_cash_migration_poc.py"
  # PENGINGAT ANTREAN PERSETUJUAN (permintaan pemilik 2026-08-15). KPI yang benar hanya
  # bekerja kalau orangnya membuka layar; pengingat menutup celah itu — dan pengingat
  # adalah fitur yang paling mudah "hijau tapi bohong" (angka basi · mengabaikan ambang
  # pemilik · menggandakan diri tiap penjadwal jalan). Ketiganya diuji dengan job NYATA,
  # termasuk BUKTI-MERAH: ambang dinaikkan lewat API Pusat Pengaturan → pengingat wajib
  # berhenti menyebut dokumen yang lebih muda dari ambang.
  run_gate "POC Pengingat Antrean Persetujuan (umur tunggu · eskalasi · idempotent · ambang pemilik)" "python backend/test_core_approval_reminder_poc.py"
  # FASE F-6 — keputusan pemilik atas §F-5 no.1: mesin persetujuan generik DICABUT
  # (nol produsen · nol pemakai di layar · akan jadi jalur penulisan status kedua ·
  # endpointnya tak berscope PT) lalu digantikan 14 ANTREAN NYATA yang selama ini tak
  # terhitung. POC membuktikan kedua sisinya + BUKTI-MERAH: suntik satu transfer
  # menunggu → KPI wajib bergerak; dihapus → kembali.
  run_gate "POC FASE F-6 (pensiun mesin generik · 14 antrean nyata · anti dobel-hitung)" "python backend/test_core_f6_approval_coverage_poc.py"
  # FASE F-6.7 — UTANG ALUR DIBAYAR. F-6 membebaskan 4 pintu keputusan dari INV-APPR-01
  # dengan alasan bertanda "UTANG ALUR": payroll & desain disahkan langsung dari `draft`
  # (draf yang masih dikerjakan tak bisa dibedakan dari yang siap disahkan), keputusan
  # selisih pembayaran dianggap tak bisa dihitung tanpa menebak, dan verifikasi
  # administratif SO belum punya baris antrean (terukur: 4 pesanan menunggu, KPI
  # menghitung 0). POC ini menjaga alur barunya: draf TIDAK BISA disahkan · "Ajukan"
  # memindahkannya ke antrean · tolak menuntut ALASAN yang tersimpan di dokumen ·
  # angka antrean naik/turun mengikuti kenyataan · dan nol pembebasan "UTANG ALUR" sisa.
  run_gate "POC FASE F-6.7 (langkah Ajukan payroll & desain · selisih bayar · verifikasi SO)" "python backend/test_core_f67_workflow_poc.py"
  # INV-HOME-01 — angka KPI beranda WAJIB sama dengan kenyataan di basis data.
  # Terukur 2026-08-15: KPI "Persetujuan Menunggu" 0 (menghitung koleksi
  # `approval_requests` yang NOL pemanggil) sementara rincian di layar yang sama 6 dan
  # kenyataan 16. Angka yang berbohong tidak memicu error apa pun — hanya penjaga
  # seperti ini yang bisa menangkapnya.
  run_gate "guard:home_kpi SELF-TEST (bukti-merah penjaga KPI beranda)" "python scripts/guardrails/verify_home_kpi.py --self-test"
  run_gate "guard:home_kpi (INV-HOME-01, KPI beranda = antrean nyata)" "python scripts/guardrails/verify_home_kpi.py"
  # INV-AGING-01 (2026-08-25) — "FIELD DITEBAK". `AGING_META` menyebut dari mana umur
  # tunggu dihitung; baris `special_order` menyebut `submitted_at`/`approval_requested_at`
  # yang NOL jalur tulis, jadi umurnya diam-diam jatuh ke `created_at` DAN pengurutan
  # papan memakai field null (yang tertua bisa terpotong). Mongo tak protes untuk field
  # yang tak ada — hanya penjaga ini yang bisa menangkap seluruh KELASNYA. Saat pertama
  # dijalankan ia langsung menemukan 3 field tebakan lain (`submitted_for_approval_at`,
  # dua `*_warehouse_name` yang ternyata field TURUNAN saat dibaca).
  run_gate "guard:aging_fields SELF-TEST (bukti-merah field umur ditebak)" "python scripts/guardrails/verify_aging_fields.py --self-test"
  run_gate "guard:aging_fields (INV-AGING-01, field umur tunggu wajib nyata)" "python scripts/guardrails/verify_aging_fields.py"
  # INV-HIST-01 (2026-06) — `status_history[]` hanya boleh punya SATU bentuk. Dulu
  # `special_orders` menulis `{"timestamp","user"}` sementara `inventory_lots` menulis
  # `{"at","actor"}`: pembaca lintas koleksi mendapat `None` tanpa galat lalu jatuh ke
  # `created_at` — kelas cacat B1 lewat pintu belakang.
  run_gate "guard:status_history SELF-TEST (bukti-merah bentuk riwayat ke-dua)" "python scripts/guardrails/verify_status_history.py --self-test"
  run_gate "guard:status_history (INV-HIST-01, satu bentuk riwayat status)" "python scripts/guardrails/verify_status_history.py"
  # INV-STATUS-01 (G2-B, 24 Des 2026) — status dokumen ditulis lewat `services/pintu_status.py` supaya kejadiannya tercatat;
  # penulis lama di luar pintu dihitung per berkas dan hanya boleh berkurang. Label status layar = kamus server.
  run_gate "guard:pintu_status SELF-TEST (bukti-merah penulis status di luar pintu)" "python scripts/guardrails/verify_pintu_status.py --self-test"
  run_gate "guard:pintu_status (INV-STATUS-01, status dokumen lewat pintunya)" "python scripts/guardrails/verify_pintu_status.py"
  # INV-PUTUS-01 (G2-C, 24 Des 2026) — setujui/tolak/batal/kirim menulis hanya bila statusnya masih seperti yang diperiksa;
  # tulisan lama yang belum begitu dihitung per berkas dan hanya boleh berkurang.
  run_gate "guard:keputusan_sekali SELF-TEST (bukti-merah dua arah)" "python scripts/guardrails/verify_keputusan_sekali.py --self-test"
  run_gate "guard:keputusan_sekali (INV-PUTUS-01, keputusan hanya berhasil sekali)" "python scripts/guardrails/verify_keputusan_sekali.py"
  # INV-USANG-01 (P1-C, 25 Des 2026) — layar ubah yang memuat uang atau rekening menyebut nilai yang dilihatnya; yang sudah diganti
  # orang lain ditolak, bukan ditimpa. Rute yang belum memakai pintunya terdaftar beralasan dan jumlahnya hanya boleh berkurang.
  run_gate "guard:simpan_usang SELF-TEST (bukti-merah, 14 kasus)" "python scripts/guardrails/verify_simpan_usang.py --self-test"
  run_gate "guard:simpan_usang (INV-USANG-01, simpanan orang lain tidak tertimpa)" "python scripts/guardrails/verify_simpan_usang.py"
  # INV-MUAT-01 (P1-B, 25 Des 2026) — cek muat, label, dan izin dihitung dari roll yang sudah diambil per kiriman, dan diulang di
  # dalam kunci pesanan saat surat jalan terbit.
  run_gate "guard:cek_muat SELF-TEST (bukti-merah dua arah)" "python scripts/guardrails/verify_cek_muat.py --self-test"
  run_gate "guard:cek_muat (INV-MUAT-01, roll yang naik truk diperiksa per kiriman)" "python scripts/guardrails/verify_cek_muat.py"
  # INV-QC-PESANAN-01 (GQ-1, 27 Des 2026) — QC yang diminta sales: SPK lahir dan mengikuti pesanannya, roll yang tidak lolos ditahan
  # dan diganti, barangnya menunggu hasil sebelum dimuat.
  run_gate "guard:qc_pesanan SELF-TEST (bukti-merah dua arah)" "python scripts/guardrails/verify_qc_pesanan.py --self-test"
  run_gate "guard:qc_pesanan (INV-QC-PESANAN-01, QC permintaan sales satu pintu)" "python scripts/guardrails/verify_qc_pesanan.py"
  # D2 (2026-08-25) — POC PERILAKU untuk Papan PO Custom. Papan ini lahir sesi
  # 2026-08-24 dan hijau di seluruh gate, lalu audit mandiri menemukan 6 cacat yang
  # tak satu pun tertangkap: buktinya hanya penjaga statik/HTTP terhadap data demo
  # yang KEBETULAN ada. POC ini MEMBUAT dokumen berumur (2 · 15 · 60 hari), mengukur
  # papannya, lalu membersihkannya — bukti-merah untuk B1/B2/B3/B4 + nol residu.
  run_gate "POC Papan PO Custom (umur tunggu bukan tebakan · yang tertua ikut · jujur saat dipotong · nol residu)" "python backend/test_core_papan_po_custom_poc.py"
  # SESI 2026-06 — true-up persediaan tak terkunci kalender (INV-GL-DRIFT) · papan
  # antrean mahal juga di Dasbor Manajer · lencana umur tunggu dipakai ulang untuk
  # kontrabon bersengketa & retur antar-PT · satu bentuk `status_history` (INV-HIST-01).
  run_gate "POC Sesi 2026-06 (true-up persediaan · papan manajer · umur tunggu antrean lain · satu bentuk riwayat)" "python backend/test_core_sesi_2026_06_poc.py"
  # FASE F-6 — pintu keputusan tanpa antrean = KPI yang berbohong dengan selisih kecil.
  # Sapuan KODE (endpoint approve/reject/verify/decide) + sapuan DATA (status menunggu),
  # jadi antrean baru mustahil lahir tanpa yang menghitungnya.
  run_gate "guard:approval_queues SELF-TEST (bukti-merah penjaga antrean keputusan)" "python scripts/guardrails/verify_approval_queues.py --self-test"
  run_gate "guard:approval_queues (INV-APPR-01, tiap pintu keputusan punya antrean)" "python scripts/guardrails/verify_approval_queues.py"
  run_gate "guard:concurrency (INV-CONC-01, race/TOCTOU uang)" "python scripts/guardrails/verify_concurrency.py"
  run_gate "guard:state_machine (INV-STATE-01, transisi SO)" "python scripts/guardrails/verify_state_machine.py"
  # ── FASE L — LINI PRODUK (pembagian kerja MD: woven/knit/printing, bisa ditambah).
  # Tiga cara gagal yang semuanya SENYAP: kode lini asing (baris tak pernah cocok chip
  # apa pun → pekerjaan tak terlihat), turunan `line_codes[]` yang berbohong terhadap
  # `items[].line_code`, dan jalur tulis yang lupa menstempel (dokumen lahir tanpa lini
  # padahal produknya berlini). INV-LINE-02 menjaga lini tidak bertentangan dengan
  # fisika kain (`fabric_type`) — lini `woven`/`knit` mengikat, `printing` sengaja bebas.
  run_gate "guard:line_scope SELF-TEST (bukti-merah pagar lini, 15 kasus dua arah)" "python scripts/guardrails/verify_line_scope.py --self-test"
  run_gate "guard:line_scope (INV-LINE-01/02, kode dikenal · turunan jujur · snapshot lengkap)" "python scripts/guardrails/verify_line_scope.py"
  # POC FASE L — bukti bahwa lini benar-benar bisa ditambah pemilik TANPA ubah kode,
  # pagarnya keras (403 di API, bukan hanya UI disaring), snapshot riwayat tidak ikut
  # berpindah papan, dan dokumen lama tanpa lini TETAP terlihat (anti layar kosong).
  run_gate "POC FASE L (lini produk: master bertambah · pagar keras · snapshot · isolasi PT)" "python backend/test_core_lini_poc.py"
  # ── FASE T — TAHAPAN PROSES (termasuk SCREEN/kasa). Lima kegagalan senyap: tahap
  # yang masih dipakai dokumen dinonaktifkan · `process_type`/`stage` asing · tahap
  # pengubah kain tanpa pasangan di STAGE_TRANSITIONS (papan menawarkan langkah yang
  # mesin PASTI tolak) · `needs_vendor` tanpa satu pun mitra terdaftar (form SPK jadi
  # jalan buntu, dan karena keputusan 3b hanya MEMPERINGATKAN, di sinilah satu-satunya
  # tempat kelalaian itu terlihat) · aliran kain tidak tegas (mesin harus menebak apakah
  # stok bergerak).
  run_gate "guard:master_stages SELF-TEST (bukti-merah tahapan proses, 20 kasus dua arah)" "python scripts/guardrails/verify_master_stages.py --self-test"
  run_gate "guard:master_stages (INV-DOMAIN-06, master tahapan vs registry domain)" "python scripts/guardrails/verify_master_stages.py"
  # POC FASE T — bukti bahwa tahap baru bisa ditambah pemilik TANPA ubah kode, tahap
  # Screen tidak mengubah kain (qty keluar = qty masuk) & biayanya tetap masuk buku,
  # tahap terpakai tidak bisa dinonaktifkan, dan SPK lama dihitung ulang IDENTIK.
  run_gate "POC FASE T (tahapan proses: master bertambah · screen tak ubah kain · regresi identik)" "python backend/test_core_tahapan_poc.py"
  # ── FASE U — DUA SATUAN (jumlah roll + yard/kg/panel) di semua dokumen.
  # INV-UOM-02: kosakata satuan dokumen ⊆ master `uoms` (kode ∪ nama ∪ alias). Kelas
  # bug D1: dokumen menyimpan KATA (`yard`,`kg`,`meter`), master menyimpan KODE
  # (`YRD`,`MTR`) — tak satu pun cocok, sehingga pemilik yang menambah baris `KG` di
  # master TIDAK melihat perubahan apa pun di layar, dan satuan salah ketik (`hasta`)
  # tersimpan tanpa pernah ditolak sampai konversinya gagal jauh di kemudian hari.
  run_gate "guard:uom_vocab SELF-TEST (bukti-merah kosakata satuan, 23 kasus dua arah)" "python scripts/guardrails/verify_uom_vocab.py --self-test"
  run_gate "guard:uom_vocab (INV-UOM-02, satuan dokumen ⊆ master uoms · alias tak kembar · pemilih satuan dari master)" "python scripts/guardrails/verify_uom_vocab.py"
  # INV-QTY-01: satu fakta ("12 roll · 540 yard") muncul di ENAM tampilan (layar,
  # panel rincian, PDF, CSV, papan PO, kartu stok). Tiga cara gagal yang senyap:
  # (a) dokumen lama tanpa `qty_rolls` dicetak "0 roll" — pernyataan yang SALAH;
  # (b) satuan diketik keras di JSX (benar untuk woven, salah untuk knit/printing);
  # (c) dua cara menghitung satu angka (`roll_ids.length` vs `qty_rolls`).
  # Penjaga ini tidak hanya membaca pola: ia MENJALANKAN `utils/qtyDualCsv.js` dengan
  # Node dan `core_utils.qty_dual`/`pdf_resolvers._rolls_cell` dengan Python, lalu
  # menuntut keduanya sepakat — kalau layar dan PDF beda aturan, selisihnya baru
  # terlihat di depan pelanggan.
  run_gate "guard:qty_dual SELF-TEST (bukti-merah dua satuan, 32 kasus dua arah)" "python scripts/guardrails/verify_qty_dual.py --self-test"
  run_gate "guard:qty_dual (INV-QTY-01, dua satuan satu arti di layar · PDF · CSV)" "python scripts/guardrails/verify_qty_dual.py"
  # POC FASE U — bukti bahwa satu angka yang diketik admin sales muncul SAMA di enam
  # tampilan, turun serentak saat retur, dan dokumen lama tetap tampil "—".
  run_gate "POC FASE U (dua satuan: PO→terima→PDF/CSV · retur turun serentak · satuan lini · dokumen lama \"—\")" "python backend/test_core_dua_satuan_poc.py"
  # ── P-0 (prasyarat FASE P) — ASAL DOKUMEN PO: rantai PO→PR→SO & kolom Nama Sales.
  # PO lahir dari EMPAT pintu (realisasi PR · award RFQ · PO manual/call-off · blanket).
  # Tiga cara fitur ini membusuk, semuanya SENYAP: pintu ke-5 lahir tanpa asal dokumen
  # (papan benar untuk SEBAGIAN dokumen saja) · daftar field disalin lalu menyimpang
  # (papan tak bisa bedakan "tidak ada sales-nya" dari "field-nya tidak ada") · nama
  # sales diturunkan dari PEMBUAT PO (papan berbohong dengan tenang tentang siapa yang
  # menjual). INV-ORIG-01 menjaga ketiganya + menuntut refs PO↔PR dua arah, dan
  # SENGAJA tidak menuduh 14 PO lama yang `pr_id`-nya kosong (keputusan pemilik
  # 2026-08-21: dokumen lama dibiarkan, tanpa backfill).
  run_gate "guard:doc_origin SELF-TEST (bukti-merah asal dokumen PO, 26 kasus dua arah)" "python scripts/guardrails/verify_doc_origin.py --self-test"
  run_gate "guard:doc_origin (INV-ORIG-01, satu definisi asal PO · sales dirunut bukan diketik · refs dua arah)" "python scripts/guardrails/verify_doc_origin.py"
  # POC P-0 — bukti PERILAKU (bukan pola kode): tiga pintu lahirnya PO menulis asal
  # dokumen yang sama, Nama Sales dirunut dari pesanan walau yang menekan tombol adalah
  # admin, PO rutin tetap kosong-jujur, refs dua arah, dan data demo punya rantainya.
  run_gate "POC P-0 (asal dokumen PO: PO→PR→SO · Nama Sales dirunut · PO rutin kosong-jujur · nol residu)" "python backend/test_core_p0_poc.py"
  # ── FASE P — PAPAN PO PER LINI (kertas kerja MD). Lima kegagalan senyap yang
  # dijaga `INV-STAGE-01`: urutan tahap menunjuk kode yang TIDAK ADA di master
  # (papan menampilkan label hasil menebak, dan master yang diubah pemilik tidak
  # berpengaruh) · tahap `inspect` bisa ditandai tangan (papan mengaku sudah
  # diinspeksi tanpa dokumen inspeksi) · pintu ke-5 lahirnya PO tanpa field papan ·
  # tanda tahap tanpa siapa/kapan · tanda tahap di luar urutan lini dokumen.
  run_gate "guard:po_board SELF-TEST (bukti-merah papan PO, 22 kasus dua arah)" "python scripts/guardrails/verify_po_board.py --self-test"
  run_gate "guard:po_board (INV-STAGE-01, tahap dari master · inspect turunan · tanda tahap ber-jejak)" "python scripts/guardrails/verify_po_board.py"
  # POC FASE P — bukti PERILAKU: urutan tahap DIBACA dari master (POC mengubah master
  # lalu mengukur papan), Nama Sales dirunut PO→PR→SO, tahap inspeksi ditolak 409,
  # tanggal masuk & qty terima berubah SENDIRI sesudah penerimaan gudang yang nyata,
  # pagar lini & badan usaha keras di server, kartu ringkasan == hitung-ulang mandiri.
  run_gate "POC FASE P (papan PO per lini: tahap dari master · sales dirunut · inspect turunan · terima dihitung · nol residu)" "python backend/test_core_po_board_poc.py"
  # ── FASE D (rencana MD-ERP) — PERMINTAAN DESAIN `<ENT>/DSR-#####` + peran ke-7
  # `designer`. JANGAN keliru dengan "POC FASE D (makloon rantai proses)" di blok POC
  # di bawah: itu fase lain dari penomoran lama (`test_fase_d_makloon_poc.py`).
  # Kenapa POC ini ada di blok yang butuh backend hidup: seluruh buktinya adalah
  # PERILAKU (mesin keadaan, pagar izin, angka rapor vs hitung-ulang), bukan pola kode.
  # Ia juga menjalankan `check_nav_map` + `INV-APPR-01` + `INV-HOME-01` sungguhan dan
  # menuntut daftar peran DIBACA dari registry — kelas cacat yang pernah membuat
  # `check_nav_map` CRASH `KeyError: 'designer'` begitu peran ke-7 lahir.
  run_gate "POC FASE D · PERMINTAAN DESAIN (DSR) (tugas→serah→revisi ber-alasan→ACC · rapor = hitung-ulang · peran ke-7 sempit tapi jujur)" "python backend/test_core_design_request_poc.py"
  # ── FASE S — SAMPLING SUPPLIER (labdip · handfeel · proofing, BOLEH LEBIH DARI SATU).
  # `INV-SAMPLE-01` menjaga tujuh kegagalan senyap yang dibuka fase ini: jenis terpakai
  # dihapus/dinonaktifkan (lencana tanpa nama) · DUA SUMBER jenis (`sample_type` lama
  # menempel di samping `sample_types[]`) · round tanpa/salah `type_code` (skor warna
  # dibandingkan dengan skor rasa kain seolah setara) · `measurement_fields` menyebut
  # field yang tak punya kamus (form meminta kolom tanpa label & tanpa batas) · hasil
  # ukur round menyimpang dari jenisnya · jenis ber-`requires_design` dipakai tanpa
  # kode desain (aturan yang dulu dijaga `if` di kode) · urutan pelaksanaan
  # jadi→kirim + tujuan wajib, termasuk penjagaan STATIK bahwa `finish`/`deliver`
  # tetap PELAKSANAAN (izin `rnd.submit`) — begitu izinnya naik jadi keputusan, gate
  # menuntut antreannya didaftarkan. Plus anti-regresi D7: nomor `<ENT>/SMP-#####`
  # wajib berpola & UNIK (seeder yang menomori sendiri pernah membuat 5 nomor kembar).
  run_gate "guard:sample_types SELF-TEST (bukti-merah jenis sampling, 37 kasus dua arah)" "python scripts/guardrails/verify_sample_types.py --self-test"
  run_gate "guard:sample_types (INV-SAMPLE-01, jenis dari master · satu sumber · hasil ukur dinamis · jadi→kirim)" "python scripts/guardrails/verify_sample_types.py"
  # POC FASE S — bukti PERILAKU (bukan pola kode): satu permintaan menempuh DUA jenis
  # dengan dua rangkaian round yang riwayatnya tidak tercampur, hasil ukur wajib
  # DIBACA dari master (POC mengubah master lalu mengukur penolakan server), kuota
  # round dihitung per (supplier × jenis), tautan SO muncul di jejak dokumen, dan
  # "jadi → kirim" menolak urutan yang mustahil. Nol residu (stok & dokumen).
  run_gate "POC FASE S (sampling: dua jenis paralel · ukur dari master · jadi→kirim · nol residu)" "python backend/test_core_sampling_poc.py"
  # ── FASE I — INSPEKSI & QC SEBAGAI DOKUMEN (SPK · tahanan warna · grade).
  # `INV-QC-01..03` (lapisan `inspection` di verify_data_integrity) menjaga inti fase
  # ini: dokumen inspeksi TIDAK boleh menjadi pintu ke-3 untuk grade. POC di bawah
  # membuktikan PERILAKUNYA, bukan pola kode: SPK lahir OTOMATIS & idempotent dari
  # penerimaan PO · poin/grade dihitung mesin 4-point lama (grade_history bertambah
  # TEPAT SATU) · warna beda menahan roll sampai MANAJER melepasnya ber-alasan
  # (putaway dijawab 400 ber-pesan menuntun, gudang 403) · retur pelanggan punya SPK
  # + tonggak perjalanan tanpa menduplikasi hasil returnya · `tolak`/`reopen` wajib
  # ber-alasan yang tersimpan DI DOKUMEN · IDOR lintas PT · dan invarian INV-QC
  # DIBUKTIKAN BISA MEMERAH lalu hijau lagi. Nol residu (stok · jurnal · dokumen).
  run_gate "POC FASE I (inspeksi & QC: SPK otomatis · grade dari mesin lama · tahanan warna dilepas manajer · nol residu)" "python backend/test_core_inspeksi_poc.py"
  # FASE N — alamat notifikasi. POC ini membuktikan PERILAKUnya, bukan hanya polanya:
  # kotak Finance benar-benar bersih dari pesan stok, Finance benar-benar masuk daftar
  # penerima piutang, PO custom yang diajukan benar-benar memberi tahu pemegang
  # keputusan, dedupe berjalan PER ORANG (job dua kali → tiap orang tetap satu pesan),
  # dan mencabut izin dari layar Matriks Izin benar-benar mengubah daftar penerima
  # tanpa satu baris kode diubah. Nol residu (koleksi notifikasi dipulihkan PERSIS).
  run_gate "POC FASE N (notifikasi beralamat: izin & divisi · dedupe per orang · nol siaran 'all')" "python backend/test_core_notifikasi_alamat_poc.py"
  run_gate "audit_endpoint_sweep (semua GET → 5xx · paralel)" "python scripts/audit_endpoint_sweep.py"
  run_gate "health_check (isi endpoint kritis)" "python scripts/health_check.py"

  # ANTI-RESIDU: gate tidak boleh mengubah data. Dulu SO-0006 dibatalkan,
  # 2 balance bergeser, +2 mutasi & +10 audit_logs setiap gate — tanpa terdeteksi.
  run_gate "INV-GATE-01 anti-residu (gate tak boleh merusak data)" "python scripts/gate_residue.py --check"
else
  skip_gate "guard:cross_entity (INV-ENTITY-01)" "auth belum ada / backend down"
  skip_gate "guard:nonfinancial_sweep (INV-ENTITY-01+)" "auth belum ada / backend down"
  skip_gate "guard:concurrency (INV-CONC-01)" "auth belum ada / backend down"
  skip_gate "guard:state_machine (INV-STATE-01)" "auth belum ada / backend down"
  skip_gate "audit_endpoint_sweep" "auth belum ada / backend down"
  skip_gate "health_check" "auth belum ada / backend down"
  skip_gate "INV-GATE-01 anti-residu" "auth belum ada / backend down"
fi

# ============ POC FASE (hanya --full) ============
if [ "$MODE" = "full" ]; then
  # PR-T8 — INV-PERM-02: matriks izin BERJALAN. Aplikasi utuh di database tiruan (lingkungan B, tanpa backend :8001
  # dan tanpa MongoDB asli); tiap rute /api × lima akun uji (tanpa sesi · tanpa izin · semua izin · "Manajer Kosong" ·
  # Sopir). Merah: rute terbuka tanpa login/izin, menolak pemegang izin, terbuka karena peran dasar, gerbang tak teruji,
  # daftar basi, sesi mati (M0–M8, `backend/tests_mem/sapuan_izin.py`). Daftar pengecualian beralasan:
  # `backend/tests_mem/sapuan_izin_harapan.json`. Mode `--penuh` (13 peran bawaan) dijalankan dengan tangan.
  run_gate "guard:matriks_izin SELF-TEST (bukti-merah penilai M0–M8)" "python backend/tests_mem/sapuan_izin.py --uji-diri"
  if python -c "import mongomock_motor" 2>/dev/null; then
    run_gate "guard:matriks_izin (INV-PERM-02, peran × endpoint)" "python backend/tests_mem/sapuan_izin.py"
  else
    skip_gate "guard:matriks_izin (INV-PERM-02, peran × endpoint)" "mongomock-motor belum terpasang (backend/tests_mem/requirements.txt)"
  fi
  if [ $AUTH_READY -eq 1 ]; then
    # Sidik jari KEDUA — khusus fase POC. Sebelumnya anti-residu hanya mengukur
    # blok guardrail runtime, sedangkan POC fase berjalan SESUDAHNYA sehingga
    # residunya tak pernah terdeteksi (terukur 2026-07-29: +22 mutasi
    # reservation/release_reservation yatim menunjuk SO yang sudah dihapus,
    # muncul sebagai baris sampah di layar Gudang → Mutasi).
    KN_RESIDUE_FILE=/tmp/kn_gate_residue_poc.json python scripts/gate_residue.py --save || true

    run_gate "POC FASE G-0 (fondasi konfigurasi)" "python backend/test_g0_config_poc.py"
    run_gate "POC FASE G-1 (amandemen ber-alasan)" "python backend/test_g1_amendment_poc.py"
    run_gate "POC FASE G-4 (relasi dokumen · referensi cetak · tanda tangan)" "python backend/test_g4_refs_poc.py"
    run_gate "POC FASE G-2 (rencana pembayaran & denda)" "python backend/test_g2_payment_poc.py"
    run_gate "POC FASE G-3 (selisih pembayaran lebih/kurang bayar)" "python backend/test_g3_variance_poc.py"
    run_gate "POC FASE F-1 (penerimaan satuan supplier)" "python backend/test_fase_f1_receiving_uom_poc.py"
    # FASE F — R&D: spesifikasi → labdip/proofing ber-bukti → keputusan pemenang →
    # kontrak harga, plus gating lifecycle produk (barang belum sah tidak bisa dijual).
    run_gate "POC FASE F (R&D · labdip/proofing · lifecycle produk)" "python backend/test_fase_f_rnd_poc.py"
    # FASE F user story yang dulu belum terverifikasi (US3 gating jual · US11 mutasi
    # bahan sample terbaca gudang · US12 jejak dokumen kontrak → sample → spesifikasi).
    run_gate "POC FASE F US3/US11/US12 (gating jual · mutasi sample · jejak dokumen)" "python backend/test_fase_f_us3_us11_us12_poc.py"
    run_gate "POC FASE D (makloon rantai proses)" "python backend/test_fase_d_makloon_poc.py"
    # FASE G-8 — rekonsiliasi bank: parser multi-bank · skor berbobot 3 pita · split 1:N &
    # gabung N:1 · aturan hasil pembelajaran (ditawarkan, tidak dipaksakan) · titipan dana
    # belum teridentifikasi (kas + jurnal) · isolasi lintas-PT (celah nyata sebelum fase ini).
    run_gate "POC FASE G-8 (rekonsiliasi bank · titipan dana · isolasi PT)" "python backend/test_g8_bank_poc.py"
    # FASE G-9 — pusat kasus keuangan: 11 playbook (setiap aksi melahirkan dokumen nyata) ·
    # kasus dibuat SENDIRI dari titipan dana menganggur & pembayaran dobel · SLA + eskalasi ·
    # wajib alasan berlabel + bukti + persetujuan sesuai ambang · isolasi lintas-PT.
    run_gate "POC FASE G-9 (pusat kasus keuangan · 11 playbook · SLA · dokumen turunan)" "python backend/test_g9_case_poc.py"
    # FASE G-7 — kontrabon: satu siklus tukar faktur supplier = 1 tanda terima + 1
    # pembayaran untuk banyak faktur · 5 jenis potongan yang menunjuk dokumen nyata ·
    # 3-way match bertoleransi CONFIG dengan keputusan berlabel wajib · jadwal tukar
    # faktur + pengingat H-n · bayar dari baris mutasi bank (jembatan ke G-8).
    run_gate "POC FASE G-7 (kontrabon · potongan · toleransi config · bayar sekali)" "python backend/test_g7_contrabon_poc.py"
    # FASE G-6 — transaksi antar entitas (JUAL-BELI antar-PT, bukan pindah gudang):
    # harga internal dari kontrak · dokumen kembar 2 buku · saldo pasangan PT ·
    # settlement/netting · eliminasi unrealized profit OTOMATIS di konsolidasi ·
    # jembatan gudang (perpindahan fisik TANPA jurnal at-cost dobel + roll pembeli
    # dinilai ulang) · pembatalan ber-alasan yang MEMBALIK jurnal · bukti-merah
    # INV-IC-01..06. Dijalankan lewat pytest (11 user story + invarian).
    run_gate "POC FASE G-6 (antar entitas · dokumen kembar · netting · eliminasi margin)" \
      "cd backend && python -m pytest tests/test_g6_poc.py -q"
    # FASE G-6b — 4 lanjutan antar entitas: FAKTUR PAJAK INTERNAL berpasangan
    # (keluaran penjual == masukan pembeli, masuk rekap PPN tiap PT) · RETUR
    # antar-PT (dual-control, jurnal pembalik dua buku, roll dinilai ulang ke harga
    # perolehan asli) · PENGINGAT settlement (notifikasi nyata, umur dari aktivitas
    # nyata) · RAPOR MARGIN grup (realized vs unrealized dari sisa roll nyata).
    # Bukti-merah INV-IC-03 (rasio), INV-IC-07 (pajak), INV-IC-08 (retur).
    run_gate "POC FASE G-6b (faktur pajak internal · retur antar-PT · pengingat · margin)" \
      "cd backend && python -m pytest tests/test_g6b_poc.py -q"

    # Residu FASE POC — checkpoint KEDUA (BARU 2026-07-29). Sebelumnya anti-residu
    # hanya mengukur blok guardrail runtime, sedangkan POC fase berjalan SESUDAHNYA
    # sehingga residunya tak pernah terdeteksi. Terukur saat ditambahkan:
    # `inventory_rolls` 53→75 (+22 roll potongan) dan saldo `prod_batik_mega`
    # bergeser (reserved 50→173 · available 435→307) setiap satu kali gate --full.
    # Akar masalah: POC mengonfirmasi SO (memotong & mereservasi roll) lalu menghapus
    # SO langsung dari DB. Ditutup lewat `backend/poc_stock_guard.py`
    # (snapshot→restore EKSAK koleksi stok). Detail: BUG_REGISTRY POC-RESIDU-01.
    # Jejak append-only (audit_logs/notifications) DIABAIKAN dengan sengaja: POC
    # menjalankan alur nyata, dan menghapus jejak audit justru merusak bukti.
    run_gate "INV-GATE-01 anti-residu FASE POC (POC tak boleh menggeser stok/dokumen)" \
      "KN_RESIDUE_FILE=/tmp/kn_gate_residue_poc.json python scripts/gate_residue.py --check --ignore-trails"
    run_gate "seed_realistic (pulihkan data demo setelah FASE POC)" "python seed_realistic.py >/dev/null 2>&1"
    run_gate "verify_data_integrity (ulang, pasca pemulihan data)" "python scripts/verify_data_integrity.py >/dev/null 2>&1"
  else
    skip_gate "POC fase (--full)" "auth belum ada / backend down"
  fi
fi

fi  # end non-quick

# Tunggu kolam statik lalu cetak hasilnya (buffered supaya tidak berbaur).
if [ -n "$STATIK_PID" ]; then
  wait "$STATIK_PID" 2>/dev/null || true
  collect_statik
fi

T_TOTAL=$((SECONDS-T_START))

# ============ TULIS RECEIPT ============
{
  echo "# 🧾 GATE RECEIPT — Kain Nusantara"
  echo ""
  echo "> Bukti verifikasi otomatis. Dihasilkan \`scripts/gate.sh\`. JANGAN edit manual."
  echo ""
  echo "- **Waktu:** $TS"
  echo "- **Mode:** \`$MODE\`  ·  **Durasi total:** ${T_TOTAL}s  ·  **Pekerja statik:** ${JOBS}"
  if [ $AUTH_READY -eq 1 ]; then echo "- **Backend:** RUNNING + auth siap (gate runtime dijalankan)"; elif [ $BACKEND_UP -eq 1 ]; then echo "- **Backend:** RUNNING tanpa auth (gate runtime di-skip)"; else echo "- **Backend:** DOWN / tidak diperiksa (mode quick atau Phase 0)"; fi
  echo ""
  echo "| Gate | Hasil |"
  echo "|------|-------|"
  for i in "${!SNAMES[@]}"; do echo "| ${SNAMES[$i]} | ${SRESULTS[$i]} |"; done
  for i in "${!NAMES[@]}"; do echo "| ${NAMES[$i]} | ${RESULTS[$i]} |"; done
  echo ""
  if [ $OVERALL -eq 0 ]; then
    echo "## ✅ VERDICT: HIJAU — boleh lanjut / klaim selesai (cakupan non-skip)."
  else
    echo "## ❌ VERDICT: MERAH — ADA GATE GAGAL. Lihat memory/BUG_REGISTRY.md. Perbaiki lalu jalankan ulang."
  fi
  echo ""
  echo "**Tingkatan:** \`--quick\` (statik ~7s) · default (~25s) · \`--ci\` (default + receipt JSON) · \`--full\` (+POC fase ~95s)."
  echo ""
  echo "_Catatan: SKIP bukan PASS. Gate runtime harus dijalankan ulang saat backend hidup._"
} > "$RECEIPT"

if [ "$WRITE_JSON" -eq 1 ]; then
  {
    echo "{"
    echo "  \"timestamp\": \"$TS\","
    echo "  \"mode\": \"$MODE\","
    echo "  \"duration_seconds\": $T_TOTAL,"
    echo "  \"statik_workers\": $JOBS,"
    echo "  \"backend_ready\": $AUTH_READY,"
    echo "  \"verdict\": \"$([ $OVERALL -eq 0 ] && echo HIJAU || echo MERAH)\","
    echo "  \"gates\": ["
    first=1
    for i in "${!SNAMES[@]}"; do
      [ $first -eq 0 ] && echo ","; first=0
      printf '    {"name": "%s", "result": "%s"}' "${SNAMES[$i]//\"/\\\"}" "${SRESULTS[$i]}"
    done
    for i in "${!NAMES[@]}"; do
      [ $first -eq 0 ] && echo ","; first=0
      printf '    {"name": "%s", "result": "%s"}' "${NAMES[$i]//\"/\\\"}" "${RESULTS[$i]}"
    done
    echo ""
    echo "  ]"
    echo "}"
  } > "$RECEIPT_JSON"
  echo -e "  Receipt JSON: $RECEIPT_JSON"
fi

echo -e "\n${CYAN}${BOLD}==============================================================${RST}"
if [ $OVERALL -eq 0 ]; then echo -e "  ${GREEN}${BOLD}✓ SEMUA GATE (non-skip) HIJAU.${RST}  ${T_TOTAL}s · mode $MODE · Receipt: $RECEIPT"; else echo -e "  ${RED}${BOLD}✗ ADA GATE MERAH.${RST}  ${T_TOTAL}s · Lihat detail di atas & $RECEIPT"; fi
echo -e "${CYAN}${BOLD}==============================================================${RST}\n"
exit $OVERALL
