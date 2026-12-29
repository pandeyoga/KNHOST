"""R6.5 — Scheduler (APScheduler) untuk alert & notifikasi terjadwal.

DESAIN
- **AsyncIOScheduler** zona **Asia/Jakarta** (WIB) → jadwal harian 08:00 WIB benar-benar
  08:00 WIB, bukan UTC.
- **Guard single-instance**: uvicorn `--reload` menjalankan proses reloader + worker;
  hanya worker yang menjalankan lifespan. Untuk aman ganda, dipakai LOCK dengan
  heartbeat di `system_settings` scope='alerts' (field `lock`). Proses lain yang
  melihat lock masih segar (<180s) TIDAK menjalankan scheduler-nya.
- **Registry job** dideklarasikan sekali (`JOBS`); jadwal & on/off dapat diubah user
  lewat API tanpa mengubah kode.
- Setiap eksekusi dicatat di `sys_scheduler_runs` (histori: durasi, status, jumlah
  notifikasi dibuat, pesan WA ter-antre, error).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from pymongo.errors import DuplicateKeyError

import request_context
from db import db
from core_utils import new_id, now_iso
from services.book_date import awal_hari
from services import alert_service as alerts
from services import export_schedule as _expsched   # L11 — export terjadwal
from services import interco_service as _ic_remind   # LN-024 — pengingat bayar antar-PT
from services import alert_ops_service as ops        # PS-21 — job operasional
from services import digest_service as digest
from services import escalation_service as escalation
from services import marketing_service as _mkt
from services import penalty_service as penalties      # FASE G-2 — akrual denda
from services import finance_case_scan as cases        # FASE G-9 — pemindai kasus keuangan
from services import contra_bon_reminder as contrabon  # FASE G-7 — pengingat tukar faktur
from services import interco_reminder as icreminder    # FASE G-6b — pengingat settlement antar-PT
from services import period_unlock_service as punlock   # FASE G-5 — auto-tutup jendela unlock periode
from services import rnd_sla_service as rndsla          # PS-18 — eskalasi SLA sample R&D
from services import approval_reminder as aprem          # 2026-08-15 — pengingat antrean persetujuan
from services import turn_notification_service as _turn  # 2026-09 — giliran Anda
from services import inventory_drift_watch as invdrift   # 2026-06 — pemantau drift persediaan
from services import customer_dormancy_job as _dormjob   # PLB-T5 — toko tanpa belanja
from services import saga_lock_watch as sagawatch         # 2026-09 — kunci saga menggantung (T-01 Opsi B)
from services import printer_stuck_watch as prstuck       # Sesi 15 — label tertahan tanpa printer online
from services import rfid_v2_health as rfidhealth         # PREP-D1 — kesehatan reader gate U300 V2 (AUD-MW-17)
from services import gate_txn_service as gatetxn          # PREP-H — ulang transaksi gate tertunda/gagal
from services import rfid_v2_retention as rfidretention   # PREP-H — masa simpan bukti gate (arsip → hapus)
from services import log_retention as logretention         # FIX-7 — masa simpan log teknis (runs/outbox)
from services import penyimpanan_foto as _foto_awan      # G9-A — kirim & bersihkan foto di Cloudflare
from services import wa_alert_service as wa
from services import analytics_facts as _facts           # Tanya KN F1 — fakta penjualan
from services import incentive_facts as _incentive_facts  # KM-T1 — fakta insentif (omzet terkirim & pencairan)
from services import pembagian                          # G5-B — barang yang baru bebas → pesanan yang menunggu
from services import customer_balance_service as _cbal    # CR-T2 — saldo piutang tersimpan per pelanggan per PT
from services import subledger_check_service as _slc      # G6-D — cek harian buku pembantu (E8)
from services import ai_schedules as _aisched            # Tanya KN F4 — laporan terjadwal
from services import analytics_snapshots as _snaps       # Tanya KN F5 — snapshot stok & piutang
from services import ai_chat_service as _aichat          # Tanya KN §7.3 — prewarm cache prompt
from services import ai_insights as _aiins               # Tanya KN — peringatan anomali harian
from services import pegangan
from services import config_resolver as _cfgres          # KF-T3 — pengaturan terjadwal yang jatuh tempo
from services.doc_events import oleh_sistem

logger = logging.getLogger("scheduler")

SETTINGS_SCOPE = "alerts"
TZ = "Asia/Jakarta"
LOCK_TTL_SECONDS = 180
HEARTBEAT_SECONDS = 60
LOCK_RETRY_SECONDS = 30    # coba ambil-alih lock berkala bila sedang dipegang proses lain
_OWNER = f"{os.uname().nodename}:{os.getpid()}"

_scheduler = None          # AsyncIOScheduler | None


async def _reservation_expiry_job():
    from services.inventory_service import expire_old_reservations   # FIX-3b — dulu dipicu GET (STK-11)
    n = await expire_old_reservations()
    return {"created": n, "scanned": n, "expired": n,   # G1-I (X1-15) — dulu tampil 0/0
            "detail": f"{n} pesanan dilepas karena lewat batas" if n else "tidak ada pesanan yang lewat batas"}


async def _supplier_deadline_job():
    from services import return_disposition_service as _rds   # LN-093 (impor malas, hindari siklus)
    return await _rds.job_supplier_deadline_reminder()


async def _entity_tax_status_job():
    from services import entity_lifecycle_service as _lc   # KP-T1 — status PKP terjadwal (impor malas)
    return await _lc.job_entity_tax_status_due()


async def _hr_compensation_effective_job():
    from services import hr_compensation_service as _hc   # PY-T2 — riwayat kompensasi bertanggal (impor malas)
    return await _hc.job_apply_effective()


async def _lpj_tenggat_job():
    """Kas & Bank 4 (C7) — pengingat tenggat LPJ uang muka (impor tunda: modul PD memuat layanan kas & buku besar)."""
    from services.cash_advance_service import job_lpj_tenggat_reminder
    return await job_lpj_tenggat_reminder()


async def _makloon_tenggat_job():
    """G2-F (O10-1) — pengingat tenggat langkah makloon (impor tunda: layanan makloon memuat layanan stok & buku besar)."""
    from services.makloon_wip_service import job_tenggat_reminder
    return await job_tenggat_reminder()


async def _ekspedisi_job():
    """C4 — resi, tanda sampai, dan biaya kiriman ekspedisi yang belum diisi (impor tunda: tanpa siklus)."""
    from services.kirim_ekspedisi import job_pengingat
    return await job_pengingat()


async def _todo_recurring_job():
    """G4-E (N5-1) — tugas berulang + pemberitahuan lewat tenggat (impor tunda: layanan tugas memuat pengaturan & notifikasi)."""
    from services.todo_berulang_service import job_todo_recurring
    return await job_todo_recurring()


async def _tugas_otomatis_job():
    """G8-B — samakan tugas otomatis dengan pekerjaan dokumennya (impor tunda: tanpa siklus)."""
    from services.tugas_otomatis import job_sapuan
    return await job_sapuan()


async def _sales_followup_job():
    """G6-D — pengingat tindak lanjut sales yang jatuh hari ini (impor tunda: tanpa siklus)."""
    from services.tindak_lanjut import job_pengingat
    return await job_pengingat()


async def _recurring_drafts_job():
    """G6-A (VB-3) — draf tagihan & jurnal berulang (impor tunda: layanan memuat tagihan biaya & usulan jurnal)."""
    from services.recurring_template_service import job_recurring_drafts
    return await job_recurring_drafts()


async def _depreciation_auto_job():
    """G3-E2 (O6-4) — penyusutan otomatis bulan lalu per PT (impor tunda: layanan aset memuat buku besar)."""
    from services.fixed_asset_service import job_depreciation_auto
    return await job_depreciation_auto()


async def _tax_draft_backfill_job():
    from services import tax_invoice_service as _tis   # TX-T2 — pemulih draf faktur pajak (impor malas)
    return await _tis.job_tax_draft_backfill()


async def _grade_varian_sweep_job():
    """KODE perbaikan M-3 — penanda pindah varian grade yang macet (proses mati) diselesaikan (impor tunda: layanan grade
    memuat layanan stok, lot & katalog)."""
    from services.grade_variant_service import sapu_ganti_varian_macet
    return await sapu_ganti_varian_macet()


async def _kode_rak_selaras_job():
    """GUDANG-2 — kode rak di roll yang belum mengikuti susunannya (server mati sesudah kodenya diganti)."""
    from services.location_service import sapu_kode_rak
    return await sapu_kode_rak()


async def _perkiraan_pesanan_khusus_job() -> Dict[str, Any]:
    """G6-A — tahap pesanan khusus yang lewat tanggalnya."""
    from services.special_order_perkiraan import job_harian
    return await job_harian()

_owns_lock = False


# ═══ Registry job ═══════════════════════════════════════════════════════════
JOBS: List[Dict[str, Any]] = [
    {"id": "ar_overdue", "label": "Piutang Jatuh Tempo (AR)",
     "description": "Pindai piutang pelanggan yang lewat jatuh tempo (umur piutang) → notifikasi manager & sales pemegang akun.",
     "kind": "daily", "hour": 8, "minute": 0, "fn": alerts.job_ar_overdue,
     "link": "ar-aging"},
    {"id": "ap_due", "label": "Hutang Supplier Jatuh Tempo (AP)",
     "description": "Tagihan supplier terposting yang jatuh tempo dalam batas hari yang diatur (bawaan 7 hari) atau sudah lewat (berdasarkan termin pembayaran supplier).",  # KP-T7
     "kind": "daily", "hour": 8, "minute": 5, "fn": alerts.job_ap_due,
     "link": "vendor-bills"},
    {"id": "depreciation_due", "label": "Reminder Penyusutan Aset",
     "description": "Ingatkan bila penyusutan bulan lalu belum dijalankan untuk aset tetap aktif.",
     "kind": "daily", "hour": 8, "minute": 10, "fn": alerts.job_depreciation_due,
     "link": "fixed-assets"},
    # ── G3-E2 (O6-4) ─────────────────────────────────────────────────────
    {"id": "depreciation_auto", "label": "Penyusutan Aset Otomatis",
     "description": "Tiap hari memeriksa PT yang menyalakan penyusutan otomatis (Pengaturan › Pajak, pembukuan & "
                    "antar-PT › Aset tetap & penyusutan; bawaan mati). Mulai tanggal jalan yang diatur (bawaan tanggal "
                    "1), penyusutan bulan lalu dijurnal bertanggal akhir bulan itu — sama dengan tombol Jalankan "
                    "Penyusutan. Idempotent: satu kali per aset per periode; periode yang sudah ditutup ditolak; jurnal "
                    "gagal masuk Posting Gagal dan dicoba lagi besok.",
     "kind": "daily", "hour": 1, "minute": 20, "fn": _depreciation_auto_job,
     "link": "fixed-assets"},
    {"id": "budget_alert", "label": "Peringatan Anggaran",
     "description": "Anggaran yang TERLAMPAUI atau mendekati batas (realisasi + komitmen PO) per entitas.",
     "kind": "daily", "hour": 8, "minute": 15, "fn": alerts.job_budget_alert,
     "link": "budget"},
    {"id": "production_stalled", "label": "Perintah Kerja Produksi Tertunda",
     "description": "WO dirilis melewati batas hari yang diatur (bawaan 3) belum selesai, WO draf melewati batasnya (bawaan 7), atau WO dengan bahan kurang.",  # KP-T7
     "kind": "daily", "hour": 8, "minute": 20, "fn": alerts.job_production_stalled,
     "link": "production"},
    {"id": "ops_stalled", "label": "Tugas Gudang Tertunda",
     "description": "Tugas barang masuk/keluar terbuka melewati batas hari yang diatur (bawaan 2), diringkas per gudang & arah.",  # KP-T7
     "kind": "interval", "interval_hours": 4, "fn": alerts.job_ops_stalled,
     "link": "operations"},
    # ── FIX-3b (B3a STK-11, B2b ANOM-06 / K-B2b-12) ─────────────────────────
    {"id": "reservation_expiry", "label": "Kedaluwarsa Reservasi Pesanan",
     "description": "Pesanan yang BELUM diajukan (Dipesan) dan masa reservasinya (menurut pengaturan masa reservasi) "
                    "lewat dibuat Kedaluwarsa; roll yang dicadangkan dilepas kembali ke stok. Yang masih menunggu "
                    "keputusan manajer tidak gugur: lewat batas menunggunya hanya rollnya yang dilepas, pesanannya tetap "
                    "ada sebagai Pending. Pesanan yang sudah disetujui atau menunggu barang (Pending) tidak kedaluwarsa "
                    "karena masa reservasi; pesanan "
                    "yang wajib bayar dulu kedaluwarsa bila batas bayarnya lewat (uang yang sudah masuk menjadi "
                    "titipan pelanggan). Pesanan dengan laporan bayar yang masih menunggu dicek Finance tidak "
                    "dikedaluwarsakan — Finance diberi tahu; laporan bayar yang tertinggal di pesanan batal/"
                    "kedaluwarsa ditutup otomatis. Dulu dijalankan diam-diam saat daftar pesanan/dasbor dibuka.",
     "kind": "interval", "interval_minutes": 30, "fn": _reservation_expiry_job,
     "link": "orders"},
    {"id": "special_order_perkiraan", "label": "Perkiraan Selesai Pesanan Khusus",
     "description": "Hitung ulang perkiraan selesai pesanan khusus yang berjalan. Tahap yang lewat tanggalnya memundurkan "
                    "perkiraan, dan sales pembuat pesanan diberi tahu sebabnya (sekali per kejadian).",
     "kind": "daily", "hour": 7, "minute": 10, "fn": _perkiraan_pesanan_khusus_job,
     "link": "special-orders"},
    {"id": "event_scan", "label": "Pindai Event Sistem",
     "description": "Stok menipis, reservasi mendekati kedaluwarsa, dan pesanan/PO menunggu persetujuan.",
     "kind": "interval", "interval_hours": 4, "fn": alerts.job_event_scan,
     "link": "operations"},
    # ── R6.6 ──────────────────────────────────────────────────────────────
    {"id": "escalation_scan", "label": "Eskalasi Alert Belum Ditindak",
     "description": "Peringatan penting yang belum dibaca melewati batas waktu dinaikkan otomatis ke atasan (sales/gudang → manager → admin).",
     "kind": "interval", "interval_hours": 2, "fn": escalation.job_escalation_scan,
     "link": ""},
    {"id": "content_reminder", "label": "Pengingat Tayang Konten Sosial Media",
     "description": "Post terjadwal yang tayang dalam jarak menit yang diatur (bawaan 60) atau terlambat → ingatkan PIC (in-app & WA) agar diposting dan ditandai Tayang.",  # KP-T7
     "kind": "interval", "interval_minutes": 15, "fn": _mkt.job_content_reminder,
     "link": "mkt-calendar"},
    {"id": "daily_digest", "label": "Ringkasan Harian (WhatsApp)",
     "description": "Gabungkan seluruh alert sejak ringkasan terakhir menjadi SATU pesan ringkas per penerima — mencegah staf kebanjiran notifikasi.",
     "kind": "daily", "hour": 8, "minute": 30, "fn": digest.job_daily_digest,
     "link": ""},
    # ── PS-21 (quick win operasional) ─────────────────────────────────────
    {"id": "po_arrival", "label": "Barang PO Datang",
     "description": "Penerimaan barang PO (GR) yang selesai dalam jendela jam yang diatur (bawaan 24) → beri tahu MD/manager, gudang, dan sales yang pesanannya Pending atas barang itu.",  # KP-T7
     "kind": "interval", "interval_hours": 2, "fn": ops.job_po_arrival,
     "link": "purchasing"},
    {"id": "backorder_ready", "label": "Barang Pending Siap",
     "description": "Pesanan Pending yang barangnya sudah ada di gudang → beri tahu sales pesanan dan pemegang tokonya agar bisa mengabari pelanggan. Barang yang tiba saat pesanannya sedang disimpan orang lain juga dicoba diisi lagi di sini.",
     "kind": "interval", "interval_hours": 2, "fn": ops.job_backorder_ready,
     "link": "orders"},
    {"id": "ar_due_soon", "label": "Piutang Mendekati Jatuh Tempo",   # KP-T7 — hari pengingat kini pengaturan
     "description": "Ingatkan piutang tepat pada hari yang diatur (bawaan H-3, H-1, hari-H, dan H+1; melengkapi 'Piutang Jatuh Tempo' yang memindai umur piutang lama). Penyaringan ganda harian mencegah pesan dobel.",
     "kind": "daily", "hour": 7, "minute": 55, "fn": ops.job_ar_due_soon,
     "link": "ar-aging"},
    {"id": "customer_dormancy_scan", "label": "Toko tanpa belanja",   # PLB-T5
     "description": "Hitung toko yang melewati batas hari tanpa belanja dan jalankan tindakan sesuai pengaturan PT",
     "kind": "daily", "hour": 6, "minute": 30, "fn": _dormjob.job_customer_dormancy_scan, "link": "sales-admin-desk"},
    # ── FASE G-2 ──────────────────────────────────────────────────────────
    {"id": "penalty_accrual", "label": "Hitung Denda Keterlambatan",
     "description": "Pindai seluruh jadwal tagihan dan rencana pembayaran aktif; tagihan yang melewati jatuh tempo + masa tenggang dibuatkan USULAN nota denda (draft, tanpa jurnal) menurut aturan PT, pelanggan, atau rencana, agar masih bisa dinegosiasikan. Pelanggan bebas denda dilewati. Idempotent: satu nota per baris per bulan.",
     "kind": "daily", "hour": 7, "minute": 45, "fn": penalties.job_penalty_accrual,
     "link": "payment-plans"},
    # ── FASE G-9 ──────────────────────────────────────────────────────────
    {"id": "finance_case_scan", "label": "Pindai Kasus Keuangan",
     "description": "Cari uang yang nyangkut lalu buatkan kasusnya sendiri: titipan dana tak dikenal yang menganggur lebih lama dari batas, dan pembayaran pelanggan yang terlihat dobel. Kasus yang melewati batas waktu (SLA) dinaikkan ke manager lalu admin. Idempotent: dijalankan berkali-kali tidak menggandakan kasus.",
     "kind": "daily", "hour": 8, "minute": 25, "fn": cases.job_finance_case_scan,
     "link": "finance-cases"},
    # ── FASE G-7 ──────────────────────────────────────────────────────────
    {"id": "contra_bon_reminder", "label": "Pengingat Tukar Faktur (Kontrabon)",
     "description": "Ingatkan H-n sebelum jadwal tukar faktur tiap supplier, berisi jumlah penerimaan barang yang belum ditagih dan tagihan yang siap dikontrabon. Sekaligus menaikkan kontrabon yang menunggu verifikasi/persetujuan lebih lama dari batas waktunya. Idempotent: satu notifikasi per hari per supplier/kontrabon.",
     "kind": "daily", "hour": 7, "minute": 30, "fn": contrabon.job_contra_bon_reminder,
     "link": "contra-bons"},
    # ── Kas & Bank 4 (C7) ────────────────────────────────────────────────
    {"id": "lpj_tenggat_reminder", "label": "Pengingat Tenggat LPJ Uang Muka",
     "description": "Ingatkan pembuat pengajuan dana (PD) yang uangnya sudah cair sehari sebelum LPJ jatuh tempo dan saat "
                    "LPJ lewat tenggat tanpa diajukan. Tenggat dicatat saat PD cair (Pengaturan › Bank & uang yang "
                    "nyangkut › Uang muka karyawan (PD) & LPJ). Idempotent: satu pemberitahuan per PD per jenis "
                    "(H-1, lewat), jadi boleh dijalankan berkali-kali.",
     "kind": "daily", "hour": 7, "minute": 50, "fn": _lpj_tenggat_job,
     "link": "petty-cash"},
    # ── G2-F (O10-1) ─────────────────────────────────────────────────────
    {"id": "makloon_tenggat_reminder", "label": "Pengingat Tenggat Makloon",
     "description": "Ingatkan pemegang izin catat progres makloon bila kain di mitra mendekati tenggat langkahnya "
                    "(tenggat = tanggal kirim + lead time kontrak/mitra; berapa hari sebelumnya diatur di Pengaturan › "
                    "Pembelian, makloon & tagihan pemasok › Makloon, bawaan 2 hari) dan saat tenggat lewat. Penerima "
                    "bisa diatur di tabel penerima pengingat. Idempotent: satu pemberitahuan per langkah per jenis "
                    "(mendekati, lewat) per orang, jadi boleh dijalankan berkali-kali.",
     "kind": "daily", "hour": 7, "minute": 25, "fn": _makloon_tenggat_job,
     "link": "makloon-wip"},
    # ── C4 ───────────────────────────────────────────────────────────────
    {"id": "ekspedisi_pengingat", "label": "Pengingat Kiriman Ekspedisi",
     "description": "Mengingatkan admin logistik tiap pagi bila kiriman yang dibawa ekspedisi belum diisi nomor resinya, belum ditandai sampai "
                    "padahal perkiraan harinya sudah lewat, atau biaya kirimnya belum dicatat. Berapa hari menunggunya diatur per PT di Pengaturan › Stok & "
                    "gudang › Kiriman lewat ekspedisi. Penerimanya bisa diatur di tabel penerima pengingat. Satu pemberitahuan per PT per hari, jadi boleh "
                    "dijalankan berkali-kali.",
     "kind": "daily", "hour": 7, "minute": 20, "fn": _ekspedisi_job, "link": "logistics"},
    # ── G4-E (N5-1) ──────────────────────────────────────────────────────
    {"id": "todo_recurring", "label": "Tugas Berulang & Tugas Lewat Tenggat",
     "description": "Membuat tugas dari templat tugas berulang (harian, mingguan, bulanan) untuk periode berjalan dan memberi "
                    "tahu pemberi tugas bila tugas melewati tenggat (Pengaturan › Persetujuan, pengingat & dokumen › Meja kerja: "
                    "tenggat bawaan, pemberitahuan lewat tenggat, harian hanya hari kerja). Idempotent: satu tugas per templat "
                    "per periode per penerima dan satu pemberitahuan per tugas, jadi boleh dijalankan berkali-kali.",
     "kind": "daily", "hour": 5, "minute": 35, "fn": _todo_recurring_job, "link": "todo-tasks"},
    # ── G8-B ─────────────────────────────────────────────────────────────
    {"id": "tugas_otomatis", "label": "Tugas Otomatis dari Dokumen",
     "description": "Memastikan setiap pekerjaan dokumen (ambil barang, labdip ditolak, retur siap diperiksa, tagihan lewat jatuh "
                    "tempo, dan lain-lain) punya tugas di Kotak Kerja, dan menutup tugas yang pekerjaannya sudah selesai. Tugas "
                    "biasanya sudah dibuat seketika; sapuan ini menyusulkan yang terlewat. Aturannya di Pengaturan › Persetujuan, "
                    "pengingat & dokumen › Meja kerja. Aman dijalankan berkali-kali.",
     "kind": "interval", "interval_minutes": 5, "fn": _tugas_otomatis_job, "link": "my-desk"},
    # ── G6-D ─────────────────────────────────────────────────────────────
    {"id": "sales_followup_reminder", "label": "Pengingat Tindak Lanjut Sales",
     "description": "Memberi tahu sales tindak lanjut yang jatuh hari ini (dari kunjungan, prospek, dan catatan interaksi). "
                    "Satu pemberitahuan per tindak lanjut per tanggal; bila tanggalnya diundur, pengingat baru terbit pada "
                    "harinya. Idempotent: boleh dijalankan berkali-kali.",
     "kind": "daily", "hour": 7, "minute": 10, "fn": _sales_followup_job, "link": "hr-visits"},
    # ── G6-A (VB-3; keputusan F7, M23) ───────────────────────────────────────────────────────────────────────────
    {"id": "recurring_drafts", "label": "Draf Tagihan & Jurnal Berulang",
     "description": "Melahirkan DRAF tagihan biaya dan usulan jurnal dari templat berulang yang tanggal terbitnya sudah "
                    "tiba (Keuangan › Hutang › Tagihan Berulang; Akuntansi › Buku Besar › Jurnal Berulang). Draf tidak "
                    "pernah terposting sendiri — diperiksa, diubah bila perlu, lalu diajukan dan disetujui seperti "
                    "dokumen biasa. Periode yang terlewat (server mati) dilahirkan satu per bulan; tanggal di periode "
                    "yang sudah ditutup dipindah ke tanggal terbuka pertama dengan jejak. Mengingatkan pembuat templat "
                    "sebelum templat berakhir. Idempotent: satu draf per templat per bulan, jadi boleh dijalankan "
                    "berkali-kali.",
     "kind": "daily", "hour": 6, "minute": 40, "fn": _recurring_drafts_job, "link": "recurring-bills"},
    # ── FASE G-6b ─────────────────────────────────────────────────────────
    {"id": "interco_settlement_reminder", "label": "Pengingat Settlement Antar-PT",
     "description": "Ingatkan Keuangan bila saldo satu pasangan PT tidak bergerak lebih lama dari batas di Pusat Pengaturan (antar_entitas.settlement_reminder_days). MENGINGATKAN, bukan memaksa — netting tetap dijalankan manual lewat tombol 'Buat Pelunasan' (keputusan pemilik). Umur saldo dihitung dari aktivitas NYATA (dokumen & settlement terakhir), bukan dari kapan barisnya terakhir dihitung ulang. Idempotent: satu notifikasi per hari per pasangan PT.",
     "kind": "daily", "hour": 7, "minute": 40, "fn": icreminder.job_interco_settlement_reminder,
     "link": "interco-transactions"},
    # ── FASE G-5 ──────────────────────────────────────────────────────────
    {"id": "period_unlock_auto_close", "label": "Tutup Otomatis Jendela Buka Periode",
     "description": "Tutup sendiri jendela 'Buka Periode (Unlock)' yang sudah lewat batas waktu (config periode.unlock_window_hours). Jendela yang sempat dipakai memposting jurnal mundur ditandai 'reclosed' + closing-nya jadi 'basi' agar admin bisa Tutup Ulang; yang tak terpakai jadi 'expired'. Idempotent: hanya menyentuh unlock yang benar-benar sudah lewat.",
     "kind": "interval", "interval_hours": 1, "fn": punlock.job_period_unlock_auto_close,
     "link": "period-unlock"},
    # ── PS-18 ─────────────────────────────────────────────────────────────
    {"id": "rnd_sla_escalation", "label": "Eskalasi SLA Sample R&D",     "description": "Round sample labdip/proofing yang masih berjalan tetapi sudah lewat tenggat diberitahukan ke manager setiap hari; bila keterlambatannya sudah mencapai batas di Pusat Pengaturan (rnd.sla_escalate_admin_days, bawaan 3 hari) notifikasi ikut dinaikkan ke admin/pemilik. Permintaan yang sudah diputus atau dibatalkan dilewati. Idempotent: satu notifikasi per hari per round, jadi boleh dijalankan berkali-kali.",
     "kind": "daily", "hour": 7, "minute": 35, "fn": rndsla.job_rnd_sla_escalation,
     "link": "rnd-reports"},
    # ── PENGINGAT ANTREAN PERSETUJUAN (permintaan pemilik 2026-08-15) ──────
    {"id": "approval_backlog_reminder", "label": "Pengingat Keputusan yang Menunggu",
     "description": "Ingatkan manajer setiap pagi tentang dokumen yang menunggu "
                    "KEPUTUSANNYA paling lama — bukan sekadar jumlah, tetapi nomor "
                    "dokumen, jenis, dan sudah berapa hari menunggu (mis. 'PO-00010 · "
                    "Palembang Silk House — menunggu 12 hari'). Sumber angkanya SAMA "
                    "dengan KPI beranda & Pusat Persetujuan (services/"
                    "approval_backlog_service.py) sehingga tidak mungkin berbeda. "
                    "Ambang umur diatur pemilik di Pusat Pengaturan "
                    "(approval.reminder_min_days, bawaan 2 hari); bila umur dokumen "
                    "sudah ≥ 2× ambang, notifikasi ikut dinaikkan ke admin/pemilik "
                    "karena antreannya bukan menumpuk lagi tetapi MANDEK. Idempotent: "
                    "satu notifikasi per hari per badan usaha.",
     "kind": "daily", "hour": 7, "minute": 45, "fn": aprem.job_approval_backlog_reminder,
     "link": "approval-inbox"},
    # ── INV-GL-DRIFT (lanjutan 2026-06) ───────────────────────────────────
    {"id": "inventory_drift_watch", "label": "Pantau Selisih Persediaan (GL vs Fisik)",
     "description": "Bandingkan nilai fisik roll (subledger) dengan saldo GL "
                    "Persediaan 1-1300 tiap buku, lalu beri tahu yang berwenang "
                    "memposting true-up (izin accounting.manage) bila selisihnya "
                    "melewati ambang di Pusat Pengaturan "
                    "(inventory.drift_alert_rupiah, bawaan Rp 1.000). Selisih "
                    "persediaan tidak pernah memunculkan galat — sebelum job ini ia "
                    "hanya terlihat kalau seseorang menjalankan alat pengembang, "
                    "sehingga neraca bisa berselisih berhari-hari tanpa ada yang "
                    "tahu. Pesannya menyebut nilai fisik, saldo GL, arah selisih, "
                    "dan true-up terakhir beserta dasarnya. Idempotent: satu "
                    "notifikasi per hari per badan usaha; job ini TIDAK memposting "
                    "jurnal apa pun.",
     "kind": "daily", "hour": 6, "minute": 40,
     "fn": invdrift.job_inventory_drift_watch, "link": "general-ledger"},
    # ── T-01 Opsi B (2026-09) ─────────────────────────────────────────────
    {"id": "saga_lock_watch", "label": "Kunci Saga Menggantung",
     "description": "Aksi multi-koleksi yang diklaim lalu mati di tengah meninggalkan "
                    "`saga_lock` pada dokumen induk: aksi ulang ditolak 409 sampai admin "
                    "melepasnya. Sebelum job ini kunci hanya terlihat bila admin kebetulan "
                    "membuka Pusat Pengaturan → Kunci Saga. Job ini memindai semua koleksi "
                    "induk yang dikunci dan memberi tahu admin bila umur kunci melewati "
                    "ambang di Pusat Pengaturan (saga.stuck_lock_minutes, bawaan 10 menit) — "
                    "menyebut dokumen, aksi, siapa, sejak kapan, dan alasan gagal bila ada. "
                    "Job ini TIDAK melepas kunci. Idempotent: satu notifikasi per hari per kunci. "
                    "Proses yang mati di tengah dan menyimpan niatnya (kirim, terima, kwitansi, "
                    "gaji, batal kas, dan sejenisnya) diteruskan lebih dulu sampai tuntas; yang "
                    "tidak bisa diteruskan tampil di Posting Gagal atau Kunci Saga.",
     "kind": "interval", "interval_minutes": 10, "fn": sagawatch.job_saga_lock_watch,
     "link": "settings-config"},
    # ── KODE perbaikan M-3 (22 Des) — pindah varian grade yang terhenti di tengah ──────────────────────────────
    {"id": "grade_varian_sweep", "label": "Selesaikan Ganti Grade yang Terhenti",
     "description": "Ganti grade roll memindah roll ke varian grade-nya dalam dua langkah; bila proses terhenti sesudah "
                    "langkah pertama (server mati / galat), roll membawa penanda dan saldo, mutasi, tag RFID & tanda label "
                    "belum diperbarui sampai roll itu dibuka lagi. Job ini meneruskan penanda yang lebih tua dari 2 menit "
                    "(sekali jalan, tanpa mencatat dua kali). Job ini TIDAK mengubah grade atau memindah roll lain.",
     "kind": "interval", "interval_minutes": 10, "fn": _grade_varian_sweep_job, "link": "operations"},
    {"id": "kode_rak_selaras", "label": "Samakan Kode Rak di Roll",
     "description": "Mengganti kode rak yang berisi ikut mengganti kode yang tercatat di rollnya. Bila server mati di tengahnya, tugas ini meneruskannya, "
                    "supaya HP, daftar kirim, dan opname menyebut kode yang sama dengan label raknya. Tidak memindah roll dan tidak mengubah stok.",
     "kind": "interval", "interval_minutes": 10, "fn": _kode_rak_selaras_job, "link": "wms-locations"},
    # ── Sesi 15 — label tertahan ─────────────────────────────────────────
    {"id": "printer_stuck_watch", "label": "Label Tertahan di Printer",
     "description": "Antrean label (QR/RFID) yang menunggu melewati batas menit yang diatur (bawaan 30) di gudang tanpa printer "  # KP-T7
                    "online (heartbeat > 5 menit) diberitahukan ke kepala gudang & manager: "
                    "jumlah label, umur antrean, gudang. Satu notifikasi per gudang sampai "
                    "antrean bersih (dedupe unread). Job ini TIDAK mengubah antrean.",
     "kind": "interval", "interval_minutes": 10, "fn": prstuck.job_printer_stuck_watch,
     "link": "operations"},
    # ── PREP-D1 — kesehatan reader gate U300 V2 ──────────────────────────
    {"id": "rfid_reader_health_watch", "label": "Kesehatan Reader Gate RFID",
     "description": "Reader gate U300 V2 yang berhenti membaca, laporannya (telemetry) terlambat, atau antreannya "
                    "menumpuk diberitahukan ke kepala gudang & manager — satu notifikasi per reader per aturan saat "
                    "aturan berubah aktif. Ambang = titik awal kalibrasi. Job ini TIDAK mengubah reader/lintasan.",
     "kind": "interval", "interval_minutes": 5, "fn": rfidhealth.job_rfid_reader_health_watch,
     "link": "settings-devices"},
    # ── PREP-H — transaksi gate di pekerja latar + masa simpan bukti ──────
    {"id": "rfid_gate_txn_retry", "label": "Ulang Transaksi Gate RFID",
     "description": "Jaring pengaman pekerja latar transaksi gate (tiba putaway, terima transfer, bukti keluar per "
                    "trip): lintasan yang transaksinya masih menunggu, gagal (diulang bertahap 30 dtk → 1 jam), atau "
                    "pemrosesnya mati di tengah dikerjakan ulang. Idempoten — tidak menggandakan tiba/terima. Sesudah "
                    "7 kali gagal berhenti dan menunggu tombol 'Ulangi transaksi' di Antrean periksa.",
     "kind": "interval", "interval_minutes": 2, "fn": gatetxn.job_rfid_gate_txn_retry,
     "link": "settings-devices"},
    {"id": "rfid_evidence_retention", "label": "Masa Simpan Bukti Gate RFID",
     "description": "Bukti mentah lintasan gate (bacaan per tag × antena, sinar photo-eye) yang lebih tua dari "
                    "masa simpan diarsipkan ke berkas terkompresi di server lalu dihapus dari database; bacaan gate "
                    "jalur lama juga. Keputusan lintasan, klaim lewat, sesi dokumen, antrean periksa & buku transaksi "
                    "TIDAK pernah dihapus. Mode uji coba hanya menghitung. Setelan: rfid.evidence_retention_*.",
     "kind": "daily", "hour": 2, "minute": 30, "fn": rfidretention.job_rfid_evidence_retention,
     "link": "settings-config"},
    # ── FIX-7 (butir 5) — riwayat job ini sendiri tumbuh ±700–2.000 baris/hari (produksi 9 Nov: 73 ribu) ──
    {"id": "log_retention", "label": "Masa Simpan Log Teknis",
     "description": "Riwayat job penjadwal (berhasil > 30 hari, gagal > 90 hari), kotak keluar WhatsApp (> 90 hari) "
                    "dan klaim ringkasan harian (> 30 hari) dihapus bertahap tiap malam. Baris terakhir tiap job "
                    "selalu disimpan. Jejak audit, riwayat status dokumen, jurnal dan mutasi stok TIDAK pernah "
                    "dihapus. Mode uji coba hanya menghitung. Setelan: ops.log_retention_* / ops.*_retention_days.",
     "kind": "daily", "hour": 3, "minute": 40, "fn": logretention.job_log_retention,
     "link": "settings-config"},
    # ── G9-A — penyimpanan foto di Cloudflare (tidak melakukan apa pun selama belum dihidupkan) ──
    {"id": "foto_awan_kirim", "label": "Kirim Foto ke Cloudflare",
     "description": "Mengirim foto yang masih di server ke Cloudflare: foto lama yang dipindahkan lewat tombol, dan foto baru "
                    "yang terpaksa disimpan di server saat Cloudflare tidak bisa dihubungi. Setiap foto dicocokkan isinya "
                    "sebelum salinan di server boleh dihapus.",
     "kind": "interval", "interval_minutes": 10, "fn": _foto_awan.tugas_kirim, "link": "admin"},
    {"id": "foto_terhapus_buang", "label": "Buang Foto Terhapus di Cloudflare",
     "description": "Foto yang dihapus pengguna disimpan dulu di Cloudflare selama masa simpannya (Pengaturan: masa simpan "
                    "foto terhapus), lalu dibuang.",
     "kind": "daily", "hour": 3, "minute": 50, "fn": _foto_awan.tugas_buang_terhapus, "link": "admin"},
    # ── 2026-09 — giliran Anda ───────────────────────────────────────────
    {"id": "turn_scan", "label": "Pemberitahuan Giliran Anda",
     "description": "Menyapu SO, PO, retur penjualan/pembelian, dan permintaan sample: setiap dokumen "
                    "yang berpindah tahap memberi tahu peran yang harus bertindak berikutnya (lonceng), "
                    "dan menutup pemberitahuan tahap sebelumnya. Jaring pengaman untuk transisi yang "
                    "tidak lewat jejak audit; satu pemberitahuan per (dokumen, tahap, orang).",
     "kind": "interval", "interval_minutes": 5, "fn": _turn.job_turn_scan,
     "link": "notifications"},
    # Tanya KN F1.1 — tabel fakta penjualan untuk asisten analitik.
    {"id": "ai_fact_sync", "label": "Fakta Penjualan Analitik (inkremental)",
     "description": "Memperbarui tabel fakta penjualan (fact_sales_lines) dari pesanan yang berubah sejak "
                    "sinkron terakhir. Dipakai asisten Tanya KN & template laporan.",
     "kind": "interval", "interval_minutes": 5, "fn": _facts.job_fact_sync, "link": "notifications"},
    {"id": "ai_fact_nightly", "label": "Fakta Penjualan Analitik (bangun ulang 90 hari)",
     "description": "Membangun ulang fakta penjualan 90 hari terakhir setiap malam sebagai jaring pengaman.",
     "kind": "daily", "hour": 2, "minute": 0, "fn": _facts.job_fact_nightly, "link": "notifications"},
    # KM-T1 — fakta insentif (omzet terkirim & pencairan) untuk Meja Insentif.
    {"id": "incentive_fact_sync", "label": "Fakta Insentif (inkremental)",
     "description": "Memperbarui fakta omzet terkirim dan pencairan per sales (fact_shipment_sales, fact_collections) "
                    "dari pesanan, surat jalan, nota kredit, dan kwitansi yang berubah sejak sinkron terakhir, lalu "
                    "mencatat versi definisi angka insentif tiap PT. Dipakai Kinerja & Insentif.",
     "kind": "interval", "interval_minutes": 5, "fn": _incentive_facts.job_incentive_fact_sync,
     "link": "notifications"},
    # CR-T2 — pergantian hari mengubah lewat tempo tanpa dokumen baru: saldo yang dihitung untuk tanggal lain dihitung ulang
    # G6-D (kartu pihak Bagian 4, E8) — sesudah saldo piutang tersimpan (00.10) dihitung ulang.
    {"id": "cek_buku_pembantu", "label": "Cek Buku Pembantu (Buku Besar vs Rincian per Pihak)",
     "description": "Tiap PT: saldo akun piutang, piutang denda, titipan pelanggan, saldo kredit, hutang usaha, hutang "
                    "biaya, uang muka pemasok, dan uang muka vendor biaya dibanding jumlah rinciannya per pelanggan / "
                    "pemasok. Hasil disimpan per PT per hari (panel di Posting Gagal); bila kuning atau merah, pemegang "
                    "izin lihat akuntansi diberi tahu. Tidak mengubah jurnal. Setelan: gl.cek_buku_pembantu_toleransi.",
     "kind": "daily", "hour": 0, "minute": 40, "fn": _slc.job_cek_buku_pembantu, "link": "posting-failures"},
    {"id": "customer_balance_overdue", "label": "Saldo Piutang Pelanggan (lewat tempo harian)",
     "description": "Menghitung ulang saldo piutang tersimpan per pelanggan per PT yang dihitung untuk tanggal lain atau "
                    "ditandai basi, supaya angka lewat jatuh tempo di kartu kredit dan daftar tagih mengikuti hari ini.",
     "kind": "daily", "hour": 0, "minute": 10, "fn": _cbal.job_refresh_overdue, "link": "ar-aging"},
    {"id": "incentive_fact_nightly", "label": "Fakta Insentif (bangun ulang 90 hari)",
     "description": "Membangun ulang fakta insentif 90 hari terakhir setiap malam sebagai jaring pengaman, lalu mencocokkan "
                    "tiga bulan pesanan secara bergiliran sampai seluruh riwayat diperiksa. Dipakai juga angka Terkirim di "
                    "Dasbor Penjualan.",
     "kind": "daily", "hour": 2, "minute": 30, "fn": _incentive_facts.job_incentive_fact_nightly,
     "link": "notifications"},
    {"id": "ai_schedule_dispatch", "label": "Laporan Terjadwal Tanya KN",
     "description": "Menjalankan laporan template yang dijadwalkan pengguna (harian/mingguan) dengan hak akses "
                    "pemilik jadwal, lalu mengirim ringkasannya sebagai notifikasi aplikasi.",
     "kind": "interval", "interval_minutes": 5, "fn": _aisched.job_ai_schedule_dispatch, "link": "tanya-kn"},
    {"id": "ai_snapshot_daily", "label": "Snapshot Harian Stok & Piutang (analitik)",
     "description": "Menyimpan posisi stok (per entitas × gudang × produk) dan piutang (per pelanggan × umur) "
                    "setiap malam agar asisten bisa menjawab posisi per tanggal lampau.",
     "kind": "daily", "hour": 23, "minute": 55, "fn": _snaps.job_snapshot_daily, "link": "tanya-kn"},
    {"id": "ai_maintenance", "label": "Pemeliharaan Tanya KN (retensi riwayat)",
     "description": "Menghapus sesi chat & riwayat laporan terjadwal yang lebih tua dari ai.chat_retention_days.",
     "kind": "daily", "hour": 3, "minute": 15, "fn": _aisched.job_ai_maintenance, "link": "tanya-kn"},
    {"id": "ai_prewarm", "label": "Pemanasan Cache Prompt Tanya KN",
     "description": "Hari kerja pagi: mengirim prefix statis ke OpenAI agar pertanyaan pertama lebih murah. "
                    "Diam bila ai.prewarm_enabled mati, tanpa kunci, atau mode uji.",
     "kind": "daily", "hour": 6, "minute": 55, "fn": _aichat.job_ai_prewarm, "link": "tanya-kn"},
    {"id": "interco_payment_reminder", "label": "Pengingat Bayar Antar-PT",
     "description": "Memberi tahu finance PT pembayar beberapa hari sebelum tanggal bayar antar-PT sesuai cutoff yang "
                    "diatur (tidak berjalan selama cutoff KLX-03 belum dikonfigurasi).",
     "kind": "interval", "interval_minutes": 60, "fn": _ic_remind.job_interco_payment_reminder,
     "link": "interco-transactions"},
    {"id": "return_supplier_deadline_reminder", "label": "Pengingat Batas Retur Supplier (Antar-PT)",
     "description": "Memberi tahu gudang/admin & finance PT pemasok (mis. CST) N hari (returns.supplier_reminder_days) "
                    "sebelum masa retur supplier roll hasil retur internal habis.",
     "kind": "daily", "hour": 7, "minute": 30, "fn": _supplier_deadline_job, "link": "interco-transactions"},
    {"id": "export_schedule_dispatch", "label": "Export Terjadwal (Pusat Export)",
     "description": "Menjalankan template export yang dijadwalkan mingguan/bulanan dengan hak akses pemilik saat itu; "
                    "file siap diunduh di Pusat Export, tab Riwayat unduhan dan pemilik diberi notifikasi.",
     "kind": "interval", "interval_minutes": 5, "fn": _expsched.job_export_schedule_dispatch, "link": "export-center"},
    # ── KP-T1 — status PKP bertanggal berlaku (KP-02) ─────────────────────────────────────────────────────
    {"id": "entity_tax_status_due", "label": "Terapkan Perubahan Status PKP Terjadwal",
     "description": "Perubahan status PKP PT yang dijadwalkan (Pengaturan › Perusahaan (PT) › Profil PT › Ubah status PKP) "
                    "diterapkan pada tanggal berlakunya: status berubah, riwayat bertambah, jadwal dihapus. Dokumen "
                    "yang sudah ada tidak dihitung ulang. Idempoten — juga dijalankan saat aplikasi menyala.",
     "kind": "daily", "hour": 0, "minute": 5, "fn": _entity_tax_status_job, "link": "entities-access"},
    # ── PY-T2 — gaji pokok, tunjangan, dan PT karyawan bertanggal berlaku (PY-09) ───────────────────────────────
    {"id": "hr_compensation_effective", "label": "Terapkan Gaji & Penugasan PT Bertanggal",
     "description": "Perubahan gaji pokok, tunjangan tetap, dan PT karyawan yang sudah disahkan di Riwayat Kompensasi "
                    "kartu karyawan disalin ke data karyawan pada tanggal berlakunya. Proses gaji tetap membaca nilai "
                    "yang berlaku pada periodenya sendiri. Idempoten — juga dijalankan saat perubahan disahkan.",
     "kind": "daily", "hour": 0, "minute": 10, "fn": _hr_compensation_effective_job, "link": "hr-employees"},
    {"id": "ai_anomaly_scan", "label": "Peringatan Anomali Tanya KN",
     "description": "Tiap pagi memindai penjualan turun per sales, piutang mulai macet, stok yang akan habis, dan PO "
                    "supplier terlambat; hasilnya tampil di tab Peringatan Tanya KN dan dikirim ke lonceng. Tanpa biaya AI.",
     "kind": "daily", "hour": 7, "minute": 0, "fn": _aiins.job_ai_anomaly_scan, "link": "tanya-kn"},
    # ── TX-T2 (TX-05) — pemulih kait draf faktur per surat jalan & dokumen pajak retur ────────────────────────────
    {"id": "tax_draft_backfill", "label": "Pulihkan Draf Faktur Pajak",
     "description": "Membuat draf faktur pajak untuk surat jalan berjurnal yang belum punya dokumen pajak (PT yang memilih "
                    "faktur per surat jalan) dan draf dokumen pajak retur untuk nota kredit ber-PPN yang belum punya. "
                    "Jaring pengaman bila pembuatan draf saat barang keluar gagal. Draf yang dibuang tidak dibuat ulang.",
     "kind": "daily", "hour": 1, "minute": 40, "fn": _tax_draft_backfill_job, "link": "tax-invoices"},
    # ── KF-T3 (KF-09) — dulu nilai berjadwal hanya disalin ke penyimpanan lama saat layar Pengaturan dibuka ──
    {"id": "config_apply_due", "label": "Aktifkan Pengaturan Terjadwal",
     "description": "Menerapkan perubahan pengaturan yang tanggal berlakunya sudah tiba.",
     "kind": "interval", "interval_minutes": 5, "fn": _cfgres.job_config_apply_due, "link": "settings-config"},
]
JOB_MAP: Dict[str, Dict[str, Any]] = {j["id"]: j for j in JOBS}


def job_defaults(job: Dict[str, Any]) -> Dict[str, Any]:
    if job["kind"] == "daily":
        return {"enabled": True, "hour": job["hour"], "minute": job["minute"]}
    if job.get("interval_minutes"):
        return {"enabled": True, "interval_minutes": job["interval_minutes"]}
    return {"enabled": True, "interval_hours": job["interval_hours"]}


# ── KP-T7 (KP-09) — satuan selang per job, job teknis terkunci, penerima & ambang tiap pengingat ─────────────────────
# Dulu pemicu memilih `interval_minutes` lebih dulu dan nilai itu selalu ada dari bawaan job, sehingga `interval_hours`
# yang dikirim layar untuk job bersatuan menit tersimpan tetapi tidak pernah dipakai. Kini satuan job menentukan field.
#: Job gerbang RFID: selangnya tidak diubah dari layar (titik henti H7 — ASUMSI spesifikasi KP-T7). Perilaku job tetap.
LOCKED_JOBS = ("rfid_reader_health_watch", "rfid_gate_txn_retry")

#: Pengingat (`reminder_policy.PENGINGAT`) yang dikirim tiap job → kolom "Penerima".
JOB_REMINDERS: Dict[str, tuple] = {
    "ar_overdue": ("ar_overdue",), "ap_due": ("ap_due",), "depreciation_due": ("depreciation_due",),
    "budget_alert": ("budget_alert",), "production_stalled": ("production_stalled",), "ops_stalled": ("ops_stalled",),
    "po_arrival": ("po_arrival", "po_arrival_gudang"), "backorder_ready": ("backorder_ready",),
    "ar_due_soon": ("ar_due_soon",),
    "makloon_tenggat_reminder": ("makloon_tenggat",),   # G2-F
    "ekspedisi_pengingat": ("ekspedisi_belum_lengkap",),   # C4
}
#: Kunci pengaturan yang menjadi ambang tiap job → kolom "Ambang" (kunci yang tidak terdaftar dilewati).
JOB_THRESHOLDS: Dict[str, tuple] = {
    "ar_overdue": ("notif.max_alerts_per_run",),
    "ap_due": ("notif.ap_due_soon_days", "notif.max_alerts_per_run"),
    "budget_alert": ("notif.max_alerts_per_run",),
    "production_stalled": ("notif.wo_released_stale_days", "notif.wo_draft_stale_days", "notif.max_alerts_per_run"),
    "ops_stalled": ("notif.warehouse_task_stale_days",),
    "po_arrival": ("notif.po_arrival_lookback_hours", "notif.max_alerts_per_run"),
    "backorder_ready": ("notif.max_alerts_per_run",),
    "ar_due_soon": ("notif.ar_due_soon_offsets", "notif.max_alerts_per_run"),
    "escalation_scan": ("notif.max_alerts_per_run",),
    "content_reminder": ("notif.content_reminder_window_minutes",),
    "turn_scan": ("notif.turn_stale_days",),
    "printer_stuck_watch": ("notif.printer_stuck_minutes",),
    "inventory_drift_watch": ("inventory.drift_alert_rupiah", "inventory.drift_critical_multiplier"),
    "cek_buku_pembantu": ("gl.cek_buku_pembantu_toleransi",),   # G6-D
    "approval_backlog_reminder": ("approval.reminder_min_days", "approval.reminder_max_listed"),
    "saga_lock_watch": ("saga.stuck_lock_minutes",),
    "rnd_sla_escalation": ("rnd.sla_escalate_admin_days",),
    "interco_settlement_reminder": ("antar_entitas.settlement_reminder_days",),
    "period_unlock_auto_close": ("periode.unlock_window_hours",),
    "return_supplier_deadline_reminder": ("returns.supplier_reminder_days",),
    "interco_payment_reminder": ("interco_payment.reminder_days",),
    "contra_bon_reminder": ("contra_bon.reminder_days_before",),
    "lpj_tenggat_reminder": ("kas.lpj_tenggat_hari",),
    "makloon_tenggat_reminder": ("makloon.peringatan_sebelum_tenggat_hari",),   # G2-F
    "ekspedisi_pengingat": ("logistik.ingatkan_resi_hari", "logistik.ingatkan_sampai_hari", "logistik.ingatkan_biaya_hari"),   # C4
    "depreciation_auto": ("aset.tanggal_penyusutan_otomatis",),   # G3-E2 (O6-4)
    "tugas_otomatis": ("tugas.aturan_otomatis",),   # G8-B
    "todo_recurring": ("tugas.berulang_hari_kerja", "tugas.lewat_tenggat_beri_tahu"),   # G4-E (N5-1)
}


def interval_unit(job: Dict[str, Any]) -> str:
    """"menit" bila bawaan job `interval_minutes`, "jam" untuk job berselang lain, "" untuk job harian."""
    if job["kind"] == "daily":
        return ""
    return "menit" if job.get("interval_minutes") else "jam"


def interval_value(job: Dict[str, Any], cfg: Dict[str, Any]) -> Optional[int]:
    """Selang yang DIPAKAI pemicu (satuan `interval_unit`); None untuk job harian."""
    unit = interval_unit(job)
    if unit == "menit":
        return int(cfg.get("interval_minutes") or job["interval_minutes"])
    if unit == "jam":
        return int(cfg.get("interval_hours") or job.get("interval_hours") or 4)
    return None


def job_patch_error(job: Dict[str, Any], patch: Dict[str, Any]) -> str:
    """Pesan 400 bila selang yang dikirim tidak cocok dengan satuan job ("" = sah)."""
    menit, jam = patch.get("interval_minutes") is not None, patch.get("interval_hours") is not None
    if not (menit or jam):
        return ""
    label = job["label"]
    if job["id"] in LOCKED_JOBS:
        return f"Jadwal “{label}” tidak bisa diubah dari layar."
    unit = interval_unit(job)
    if not unit:
        return f"Jadwal “{label}” diatur dengan jam dan menit harian."
    if unit == "menit" and jam:
        return f"Jadwal “{label}” diatur dalam menit."
    if unit == "jam" and menit:
        return f"Jadwal “{label}” diatur dalam jam."
    return ""


def _teks_ambang(key: str, entry: Dict[str, Any], value: Any) -> str:
    unit = entry.get("unit") or ""
    if key == "notif.ar_due_soon_offsets":
        return ", ".join(("H" if int(o) == 0 else f"H{int(o):+d}") for o in (value or [])) or "tidak ada"
    if entry.get("type") == "money":
        return "Rp" + f"{float(value or 0):,.0f}".replace(",", ".")
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return f"{value} {unit}".strip()


async def job_policy(job_id: str, entity_id: str) -> Dict[str, Any]:
    """`recipients` (ringkasan penerima efektif) + `thresholds` (`[{key, label, value, unit, text, group}]`) untuk PT
    `entity_id` ("" = nilai grup)."""
    import config_registry as registry
    from services import reminder_policy
    reminders = JOB_REMINDERS.get(job_id) or ()
    recipients = await reminder_policy.ringkasan_penerima(reminders, entity_id) if reminders else ""
    thresholds: List[Dict[str, Any]] = []
    for key in JOB_THRESHOLDS.get(job_id) or ():
        entry = registry.get(key)
        if not entry or entry.get("status") != "active":
            continue
        value = await reminder_policy.threshold(key, entity_id)
        thresholds.append({"key": key, "label": entry["label"], "value": value, "unit": entry.get("unit") or "",
                           "text": _teks_ambang(key, entry, value), "group": entry["group"]})
    return {"recipients": recipients, "recipient_key": reminder_policy.KUNCI_PENERIMA if reminders else "",
            "thresholds": thresholds}


async def effective_config() -> Dict[str, Dict[str, Any]]:
    """Gabungan default kode + override tersimpan (per job)."""
    st = await wa.raw_settings()
    saved = st.get("jobs") or {}
    out: Dict[str, Dict[str, Any]] = {}
    for job in JOBS:
        cfg = {**job_defaults(job), **(saved.get(job["id"]) or {})}
        out[job["id"]] = cfg
    return out


def schedule_label(job: Dict[str, Any], cfg: Dict[str, Any]) -> str:
    if job["kind"] == "daily":
        return f"Harian {int(cfg.get('hour', 0)):02d}:{int(cfg.get('minute', 0)):02d} WIB"
    # KP-T7 — label = selang yang dipakai pemicu, menurut satuan job
    return f"Setiap {interval_value(job, cfg)} {interval_unit(job)}"


# ═══ Histori eksekusi ═══════════════════════════════════════════════════════
def jumlah_gagal(res: Dict[str, Any]) -> int:
    """G1-I (X1-15) — butir yang gagal menurut hasil tugas: `gagal` / `failed` / `errors` (angka atau daftar)."""
    total = 0
    for k in ("gagal", "failed", "errors"):
        v = res.get(k)
        if isinstance(v, (list, tuple, set, dict)):
            total += len(v)
        elif isinstance(v, (int, float)):
            total += int(v)
    return total


async def _kunci_milik_lain() -> str:
    """Pemegang kunci penjadwal bila bukan proses ini (kosong = milik proses ini / belum ada kunci)."""
    doc = await db.system_settings.find_one({"scope": SETTINGS_SCOPE}, {"_id": 0, "lock.owner": 1}) or {}
    owner = (doc.get("lock") or {}).get("owner") or ""
    return owner if owner != _OWNER else ""


async def run_job(job_id: str, trigger: str = "schedule",
                  actor: str = "System") -> Dict[str, Any]:
    """Jalankan 1 job + catat histori. Tidak pernah raise (kecuali job_id tak dikenal).

    G1-I — tugas TERJADWAL hanya jalan di proses yang masih memegang kunci: proses yang sempat membeku melewati masa
    kunci tidak menjalankan tugas yang sudah dijalankan pemegang barunya (`status: "dilewati"`, tanpa histori)."""
    job = JOB_MAP.get(job_id)
    if not job:
        raise ValueError(f"Job '{job_id}' tidak dikenal.")
    if trigger == "schedule":   # jadwal yang disetel ulang lewat layar mewarisi akun penyetelnya; ia bukan pelaku tugasnya
        request_context.reset()
    started = time.perf_counter()
    doc: Dict[str, Any] = {
        "id": new_id("srun"), "job_id": job_id, "job_label": job["label"],
        "trigger": trigger, "actor": actor, "started_at": now_iso(),
        "status": "running", "created": 0, "scanned": 0, "gagal": 0, "wa_queued": 0,
        "detail": "", "error": "", "duration_ms": 0, "finished_at": "",
    }
    lain = await _kunci_milik_lain() if trigger == "schedule" else ""
    if lain:
        logger.warning("[scheduler] job %s dilewati — kunci penjadwal dipegang %s.", job_id, lain)
        return {**doc, "status": "dilewati", "finished_at": now_iso(),
                "detail": "Penjadwal sudah dijalankan proses lain."}
    wa_before = await db.sys_wa_outbox.count_documents({})
    try:
        # G7-T — kunci yang tertinggal tidak ikut didetakkan sesudah pekerjaannya selesai.
        # G2-B — "Jalankan sekarang": pelakunya Sistem, penekannya pemicu.
        with pegangan.lingkup(), oleh_sistem(job["label"]):
            async with pembagian.kumpulkan():   # G5-B — barang yang bebas selama tugasnya dibagikan sekali di akhir
                res = await job["fn"]()
        wa_after = await db.sys_wa_outbox.count_documents({})
        gagal, galat = jumlah_gagal(res), str(res.get("semua_gagal") or "")
        doc.update({
            # G1-I (X1-15) — sebagian butir gagal (galatnya ditelan per butir supaya yang lain jalan) bukan "sukses";
            # `semua_gagal` = pesan galat tugas yang tidak satu butir pun berhasil → "failed" (jumlahnya tetap ikut)
            "status": "failed" if galat else "sebagian" if gagal else "success", "gagal": gagal, "error": galat,
            "created": int(res.get("created", 0) or 0),
            "scanned": int(res.get("scanned", 0) or 0),
            "detail": str(res.get("detail", "") or ""),
            "wa_queued": max(0, wa_after - wa_before),
        })
    except Exception as exc:  # noqa: BLE001 — job gagal tidak boleh mematikan scheduler
        logger.warning("[scheduler] job %s gagal: %s", job_id, exc)
        doc.update({"status": "failed", "error": str(exc)})
    doc["duration_ms"] = int((time.perf_counter() - started) * 1000)
    doc["finished_at"] = now_iso()
    await db.sys_scheduler_runs.insert_one(dict(doc))
    return doc


async def last_runs() -> Dict[str, Dict[str, Any]]:
    """Run terakhir per job (untuk kolom 'Terakhir jalan')."""
    out: Dict[str, Dict[str, Any]] = {}
    for job in JOBS:
        row = await db.sys_scheduler_runs.find_one(
            {"job_id": job["id"]}, {"_id": 0}, sort=[("started_at", -1)])
        if row:
            out[job["id"]] = row
    return out


async def runs_history(job_id: Optional[str] = None, limit: int = 60) -> List[Dict[str, Any]]:
    q: Dict[str, Any] = {}
    if job_id:
        q["job_id"] = job_id
    return await db.sys_scheduler_runs.find(q, {"_id": 0}).sort("started_at", -1).to_list(int(limit))


# ═══ Lock single-instance ═════════════════════════════════════════════════
def _epoch() -> float:
    return datetime.now(timezone.utc).timestamp()


def _owner_alive(owner: str) -> bool:
    """Apakah proses pemegang lock masih hidup?

    Uvicorn `--reload` mematikan worker lama tanpa membersihkan lock, sehingga
    heartbeat bisa terlihat "segar" padahal prosesnya sudah tidak ada → scheduler
    tidak pernah menyala lagi. Untuk owner di NODE INI kita cek `/proc/<pid>`;
    owner dari node lain dianggap hidup (hanya TTL heartbeat yang berlaku).
    """
    try:
        node, pid = str(owner).rsplit(":", 1)
    except ValueError:
        return True
    if node != os.uname().nodename:
        return True
    return os.path.exists(f"/proc/{pid}")


async def _try_acquire_lock() -> bool:
    """Ambil kunci penjadwal. G1-I (K4) — atomik: putusan dibuat dari kunci yang terbaca, lalu ditulis HANYA bila kunci
    itu belum berubah; dari beberapa proses yang mulai bersamaan tepat satu yang mendapatkannya (dulu baca lalu tulis,
    dua proses bisa sama-sama merasa mendapat kunci dan semua tugas jalan dua kali)."""
    doc = await db.system_settings.find_one({"scope": SETTINGS_SCOPE}, {"_id": 0, "lock": 1})
    if doc is None:
        # `_id` tetap: dua proses di basis data baru tidak melahirkan dua dokumen pengaturan
        try:
            await db.system_settings.insert_one({"_id": f"system_settings:{SETTINGS_SCOPE}", "id": new_id("set"),
                                                 "scope": SETTINGS_SCOPE, "created_at": now_iso()})
        except DuplicateKeyError:
            logger.info("[scheduler] dokumen pengaturan baru saja dibuat proses lain.")
        doc = {}
    lock = doc.get("lock") or {}
    fresh = (_epoch() - float(lock.get("heartbeat", 0) or 0)) < LOCK_TTL_SECONDS
    owner = lock.get("owner") or ""
    if fresh and owner != _OWNER and _owner_alive(owner):
        logger.info("[scheduler] lock dipegang %s — instance ini tidak menjadwalkan job.",
                    owner)
        return False
    if fresh and owner != _OWNER:
        # Heartbeat masih segar tetapi PROSES pemegangnya sudah mati (mis. akibat
        # hot-reload uvicorn) → ambil alih sekarang, jangan tunggu TTL habis.
        logger.info("[scheduler] lock basi (proses %s mati) — diambil alih %s.", owner, _OWNER)
    res = await db.system_settings.update_one(
        {"scope": SETTINGS_SCOPE, "lock.owner": lock.get("owner"), "lock.heartbeat": lock.get("heartbeat")},
        {"$set": {"lock": {"owner": _OWNER, "heartbeat": _epoch(), "since": now_iso()}}})
    if not res.matched_count:
        logger.info("[scheduler] lock baru saja diambil proses lain — instance ini tidak menjadwalkan job.")
    return bool(res.matched_count)


async def _heartbeat() -> None:
    """Perpanjang kunci milik sendiri. Kunci sudah pindah (proses ini sempat membeku melewati TTL) → berhenti
    menjadwalkan dan antre lagi; dulu kuncinya direbut balik sehingga dua proses menjalankan semua tugas."""
    global _owns_lock, _scheduler
    res = await db.system_settings.update_one(
        {"scope": SETTINGS_SCOPE, "lock.owner": _OWNER}, {"$set": {"lock.heartbeat": _epoch()}})
    if res.matched_count:
        return
    logger.warning("[scheduler] lock tidak lagi dipegang %s — penjadwal proses ini dihentikan, antre lagi.", _OWNER)
    _owns_lock = False
    if _scheduler is not None and _scheduler.running:
        _scheduler.pause()   # tugas yang sedang jalan dibiarkan selesai (`shutdown` memotongnya)
    _scheduler = None
    asyncio.create_task(_lock_retry_loop())  # noqa: RUF006 — task siklus hidup app


# ═══ Start / reschedule ══════════════════════════════════════════════════
async def _apply_jobs() -> int:
    """(Re)daftarkan semua job sesuai konfigurasi efektif. Return jumlah job aktif."""
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger
    if _scheduler is None:
        return 0
    cfg_all = await effective_config()
    active = 0
    for job in JOBS:
        jid = job["id"]
        cfg = cfg_all[jid]
        try:
            _scheduler.remove_job(jid)
        except Exception as exc:  # noqa: BLE001 — belum terdaftar
            logger.warning("[_apply_jobs] efek samping gagal diabaikan: %s", exc)  # KN-C10
        if not cfg.get("enabled", True):
            continue
        if job["kind"] == "daily":
            trigger = CronTrigger(hour=int(cfg.get("hour", 8)),
                                  minute=int(cfg.get("minute", 0)), timezone=TZ)
        elif interval_unit(job) == "menit":   # KP-T7 — satuan job menentukan field yang dipakai
            trigger = IntervalTrigger(minutes=interval_value(job, cfg), timezone=TZ)
        else:
            trigger = IntervalTrigger(hours=interval_value(job, cfg), timezone=TZ)
        _scheduler.add_job(run_job, trigger=trigger, id=jid, args=[jid],
                           kwargs={"trigger": "schedule"}, replace_existing=True,
                           max_instances=1, coalesce=True, misfire_grace_time=3600)
        active += 1
    return active


async def _boot_scheduler() -> Dict[str, Any]:
    """Buat & jalankan AsyncIOScheduler (dipakai saat startup maupun saat ambil-alih lock)."""
    global _scheduler
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.interval import IntervalTrigger
    _scheduler = AsyncIOScheduler(timezone=TZ)
    active = await _apply_jobs()
    # G7-T — server baru menyala: teruskan proses yang mati bersama server lama, tanpa menunggu jadwal berikutnya.
    if (await effective_config()).get("saga_lock_watch", {}).get("enabled", True):
        _scheduler.add_job(run_job, trigger="date", run_date=datetime.now(timezone.utc) + timedelta(seconds=60), id="__saat_menyala__",
                           args=["saga_lock_watch"], kwargs={"trigger": "startup"}, replace_existing=True)
    _scheduler.add_job(_heartbeat, trigger=IntervalTrigger(seconds=HEARTBEAT_SECONDS),
                       id="__heartbeat__", replace_existing=True, max_instances=1)
    _scheduler.start()
    logger.info("[scheduler] aktif (%s job) zona %s · owner=%s", active, TZ, _OWNER)
    return {"started": True, "jobs": active, "timezone": TZ, "owner": _OWNER}


async def _lock_retry_loop() -> None:
    """Coba ambil-alih lock berkala sampai scheduler benar-benar menyala.

    Tanpa loop ini, satu kali gagal ambil lock (mis. worker lama baru mati) membuat
    scheduler MATI PERMANEN sampai service di-restart manual.
    """
    global _owns_lock
    while True:
        await asyncio.sleep(LOCK_RETRY_SECONDS)
        if _scheduler is not None and _scheduler.running:
            return
        try:
            if await _try_acquire_lock():
                _owns_lock = True
                await _boot_scheduler()
                return
        except Exception as exc:  # noqa: BLE001 — retry berikutnya
            logger.warning("[scheduler] retry lock gagal: %s", exc)


async def start_scheduler() -> Dict[str, Any]:
    """Dipanggil dari lifespan server. Aman bila dipanggil ulang (idempotent)."""
    global _scheduler, _owns_lock
    if _scheduler is not None and _scheduler.running:
        return {"started": True, "already": True, "owner": _OWNER}
    if os.environ.get("KN_DISABLE_SCHEDULER") == "1":
        logger.info("[scheduler] dinonaktifkan via KN_DISABLE_SCHEDULER=1")
        return {"started": False, "reason": "disabled_by_env"}
    _owns_lock = await _try_acquire_lock()
    if not _owns_lock:
        asyncio.create_task(_lock_retry_loop())  # noqa: RUF006 — task siklus hidup app
        return {"started": False, "reason": "lock_held_by_other",
                "retry_in_seconds": LOCK_RETRY_SECONDS}
    return await _boot_scheduler()


async def reschedule() -> Dict[str, Any]:
    """Terapkan ulang jadwal setelah pengaturan diubah user."""
    if _scheduler is None or not _scheduler.running:
        return {"rescheduled": False, "reason": "scheduler_not_running"}
    active = await _apply_jobs()
    return {"rescheduled": True, "jobs": active}


def shutdown() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        try:
            _scheduler.shutdown(wait=False)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[shutdown] efek samping gagal diabaikan: %s", exc)  # KN-C10
    _scheduler = None


def _next_run(job_id: str) -> str:
    if _scheduler is None:
        return ""
    try:
        j = _scheduler.get_job(job_id)
    except Exception:  # noqa: BLE001
        return ""
    if not j or not getattr(j, "next_run_time", None):
        return ""
    return j.next_run_time.isoformat()


async def engine_state() -> Dict[str, Any]:
    """G7-L6 — keadaan mesin pengingat yang sebenarnya. `running` hanya melihat proses INI; di server berproses banyak
    pengingat bisa dipegang proses lain, jadi layar membaca tanda hidup di `lock`. `last_auto_run_at` = terakhir kali
    pengingat jalan sendiri (bukan lewat tombol)."""
    here = bool(_scheduler is not None and _scheduler.running)
    lock = (await db.system_settings.find_one({"scope": SETTINGS_SCOPE}, {"_id": 0, "lock": 1}) or {}).get("lock") or {}
    beat = float(lock.get("heartbeat", 0) or 0)
    other = (_epoch() - beat) < LOCK_TTL_SECONDS and _owner_alive(lock.get("owner") or "")
    last = await db.sys_scheduler_runs.find_one({"trigger": {"$ne": "manual"}}, {"_id": 0, "started_at": 1}, sort=[("started_at", -1)])
    return {"engine_alive": here or other, "engine_seen_at": datetime.fromtimestamp(beat, timezone.utc).isoformat() if beat else "",
            "last_auto_run_at": (last or {}).get("started_at", "")}


async def jobs_status(entity_id: str = "") -> Dict[str, Any]:
    """Status lengkap untuk UI admin: jadwal, on/off, run terakhir, run berikutnya.

    KP-T7 — `entity_id` = PT aktif layar ("" = nilai grup) untuk ringkasan penerima & ambang."""
    cfg_all = await effective_config()
    lasts = await last_runs()
    rows: List[Dict[str, Any]] = []
    for job in JOBS:
        jid = job["id"]
        cfg = cfg_all[jid]
        last = lasts.get(jid) or {}
        rows.append({
            "id": jid, "label": job["label"], "description": job["description"],
            "kind": job["kind"], "link": job.get("link", ""),
            "enabled": bool(cfg.get("enabled", True)),
            "hour": cfg.get("hour"), "minute": cfg.get("minute"),
            "interval_hours": cfg.get("interval_hours"),
            # KP-T7 — satuan + selang yang DIPAKAI pemicu, kunci job teknis, penerima & ambang untuk PT aktif
            "interval_unit": interval_unit(job), "interval_value": interval_value(job, cfg),
            "locked": jid in LOCKED_JOBS, **(await job_policy(jid, entity_id)),
            "schedule_label": schedule_label(job, cfg),
            "next_run": _next_run(jid),
            "last_run_at": last.get("started_at", ""),
            "last_status": last.get("status", ""),
            "last_created": last.get("created", 0), "last_gagal": last.get("gagal", 0),
            "last_detail": last.get("detail", ""),
            "last_error": last.get("error", ""),
            "last_duration_ms": last.get("duration_ms", 0),
        })
    return {
        "running": bool(_scheduler is not None and _scheduler.running),
        "owner": _OWNER if _owns_lock else "",
        **(await engine_state()),
        "timezone": TZ,
        "jobs": rows,
        "generated_at": now_iso(),
    }


async def summary() -> Dict[str, Any]:
    """KPI ringkas untuk header view admin."""
    day = awal_hari()   # G1-I (X1-13) — "hari ini" mulai 00.00 WIB, bukan 07.00 (dulu tanggal UTC)
    runs_today = await db.sys_scheduler_runs.count_documents({"started_at": {"$gte": day}})
    failed_today = await db.sys_scheduler_runs.count_documents(
        {"started_at": {"$gte": day}, "status": "failed"})
    partial_today = await db.sys_scheduler_runs.count_documents(
        {"started_at": {"$gte": day}, "status": "sebagian"})
    notif_today = await db.notifications.count_documents({"created_at": {"$gte": day}})
    unread = await db.notifications.count_documents(
        {"read": {"$ne": True}, "read_by.0": {"$exists": False}})
    cfg_all = await effective_config()
    enabled = sum(1 for c in cfg_all.values() if c.get("enabled", True))
    return {
        "jobs_total": len(JOBS), "jobs_enabled": enabled,
        "runs_today": runs_today, "failed_today": failed_today, "partial_today": partial_today,
        "notifications_today": notif_today, "notifications_unread": unread,
        "wa": await wa.outbox_stats(),
        "delivery_mode": (await wa.raw_settings())["wa"].get("delivery_mode", "instant"),
        "escalation": await escalation.escalation_stats(),
        "running": bool(_scheduler is not None and _scheduler.running),
        "generated_at": now_iso(),
    }


async def run_all(trigger: str = "manual", actor: str = "System") -> Dict[str, Any]:
    """Jalankan SEMUA job aktif berurutan (tombol 'Jalankan Semua')."""
    cfg_all = await effective_config()
    results = []
    for job in JOBS:
        if not cfg_all[job["id"]].get("enabled", True):
            continue
        results.append(await run_job(job["id"], trigger=trigger, actor=actor))
        await asyncio.sleep(0)  # beri ruang event loop
    return {"runs": results, "created": sum(r.get("created", 0) for r in results),
            "failed": sum(1 for r in results if r.get("status") == "failed"),
            "partial": sum(1 for r in results if r.get("status") == "sebagian")}
