"""Kain Nusantara API — modular FastAPI application."""
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
import os

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

import angka_sah
angka_sah.pasang()   # sebelum skema mana pun dimuat: NaN dan tak hingga ditolak semua isian

from db import client
import bootstrap
from entity_write_guard import EntityWriteGuardMiddleware

# Import all routers
from routers import (
    auth, users, dashboard, katalog, products, customers, customer_addresses, warehouses, uoms,
    inventory, sales_orders_extra, sales_orders, invoices, wms, documents, admin,
    reporting, audit, cycle_count, label_printer, transfers,
    po_board,        # FASE P — papan PO per lini (urutan pendaftaran penting)

    purchase_orders_extra, purchase_orders, inbound_receiving_extra, inbound_receiving, inbound_scan_label, goods_receipts, ocr_samples, outbound_picking_extra, outbound_picking,
    entities, notifications, settings, price_approvals, pegging, tax_invoices,
    sales_returns, special_orders, approval_rules,
    suppliers, cash, purchase_returns, purchase_requisitions, vendor_bills,
    landed_cost, input_tax, rfq, qc_inspection, crm, home, categories,
    costing, ar_receipts, incentive_rates, ar_aging, bank, gl, pricelist, product_templates,
    stock_buckets, pos, so_approvals, so_release, hr, hr_attendance, hr_tracking, hr_payroll,
    hr_leave, hr_kpi, design_gallery, integrations, hr_analytics, tax_center,
    financial_statements, closing, finance_bi, crm_omnichannel, consolidation,
    rfid,
    warehouse_sites,   # FASE R0 — lokasi (site) gudang + seed blueprint
    putaway_orders,    # FASE R2 — Putaway Order (PA) + BTG
    fulfillment,       # FASE R7 — Fulfillment Wizard (S1–S8 terpandu)
    finance_analytics, budgets, color_library,
    makloons, process_recipes, makloon_orders,
    enums, uom_conversions, marketing,
    cash_advances, vehicle_logs, pdf, esign, deliveries, product_traceability,
    return_policies, store_credit, bank_reconciliation, fixed_assets, posting_failures,
    production, scheduler, lots, supplier_contracts, supplier_items,
    config,          # FASE G-0 — Pusat Pengaturan (registry + resolver + simulator)
    amendments,      # FASE G-1 — Amandemen dokumen (koreksi ber-alasan & ber-persetujuan)
    payment_plans,   # FASE G-2 — Rencana pembayaran fleksibel + denda sebagai dokumen
    payment_variance,  # FASE G-3 — Selisih pembayaran (lebih/kurang bayar) ber-keputusan
    finance_cases,   # FASE G-9 — Pusat Kasus Keuangan (uang nyangkut: 11 playbook)
    contra_bons,     # FASE G-7 — Kontrabon (siklus tukar faktur supplier)
    ap_payments,     # PK-05 — niat bayar hutang
    interco,         # FASE G-6 — Transaksi antar-entitas (jual-beli antar-PT + settlement)
    interco_loans,   # FASE E-7 (E7f) — Pinjaman uang antar-PT (dokumen kembar + eliminasi)
    interco_charges,  # KM-T4 — Tagihan insentif antar-PT (sales lintas PT dibayar gaji PT induk)
    internal_requests,  # FASE E-7 (E7d) — Permintaan Internal: sales minta barang dari PT lain
    design_requests,  # FASE D — Permintaan Desain (`<ENT>/DSR-#####`) + rapor desainer
    inspections,     # FASE I — Inspeksi & QC sebagai dokumen (`<ENT>/INS-#####`)
    period_unlocks,  # FASE G-5 — Unlock periode tertutup (dual-control + jendela waktu)
    rnd,             # FASE F  — R&D & Desain (spesifikasi · labdip/proofing · lifecycle produk)
    rnd_org,         # PS-17 — Divisi sebagai aktor R&D (divisi + matriks persetujuan)
    approvals_matrix,  # PS-20 — Matriks persetujuan MENGIKAT + antrean "Persetujuan Saya"
    customer_picker,   # PLB-T2 — pemilih toko di server (pemegang + belanja terakhir)
    customer_dormancy,   # PLB-T6 — keputusan kasus toko tanpa belanja
    customer_claims,   # PLB-T8 — permintaan pegang toko lepas
    customer_verification,   # PLB-T9 — verifikasi toko (foto + lokasi)
    customer_movement,   # PLB-T11 — laporan pergerakan pelanggan
    customer_prices,   # F1b — Daftar Harga per Pelanggan (harga langganan per pelanggan×produk)
    work_desks,        # FASE E-8 (E8.7/E8.13/E8.15/E8.20) — Meja Admin Sales & Meja Finance
    access_review,     # Utang migrasi (ii) E-8 — "Cek Kenyataan Peran" berbasis bukti
    live,              # DS-T4 — saluran SSE "data seketika" (`/api/live`, `/api/live/status`)
)

# ─── App factory ─────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    # AG-T2 — asisten memanggil endpoint aplikasi ini sendiri (di dalam proses) dengan sesi pengguna yang bertanya.
    from services.ai_self_api import set_app as _ai_self_api_app
    _ai_self_api_app(app)
    await bootstrap.run_bootstrap()
    from services.rfid_v2_service import ensure_indexes as ensure_rfid_v2_indexes
    await ensure_rfid_v2_indexes()
    # PERAN KUSTOM — muat ke registry sebelum request pertama.
    try:
        from services.custom_role_service import sync_registry
        await sync_registry()
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger("server").warning("[custom-roles] sync dilewati: %s", exc)
    from idempotency import ensure_indexes as _idem_idx
    await _idem_idx()
    # L01 LN-012 — master grade → registry sinkron (seed sekali, lalu refresh berkala).
    import asyncio as _asyncio
    from services import grade_master_service as _gm
    await _gm.seed()
    await _gm.load()
    from services import fabric_type_master_service as _fts
    await _fts.seed()
    await _fts.load()
    _grade_task = _asyncio.create_task(_gm.refresh_forever())
    try:  # G3 D4-CASH-01 — isi jenis kas rekening lama sekali (idempotent)
        from services.bank_service import backfill_cash_type
        await backfill_cash_type()
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger("server").warning("[cash_type] backfill dilewati: %s", exc)
    try:  # PM-T1 — benih master cara bayar (baris global yang belum ada) + kamus kata lama → kode kanonik
        from services.payment_method_service import ensure_seed as _pmt1_benih
        await _pmt1_benih()
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger("server").warning("[cara bayar] benih dilewati: %s", exc)
    try:  # F1 — catat waktu aktif kwitansi otomatis dari mutasi bank (ditulis sekali; mutasi lama tidak diproses)
        from services.bank_auto_receipt_service import ensure_aktif_sejak as _f1_aktif
        await _f1_aktif()
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger("server").warning("[F1] waktu aktif kwitansi mutasi dilewati: %s", exc)
    try:  # Kas & Bank 3 (§7.8.8) — catat waktu aktif pengingat opname kas (ditulis sekali; tidak ada yang langsung telat)
        from services.cash_count_service import ensure_aktif_sejak as _kb3_opname_aktif
        await _kb3_opname_aktif()
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger("server").warning("[KB3] waktu aktif pengingat opname kas dilewati: %s", exc)
    try:  # Kas & Bank 4 (C7) — catat waktu aktif tenggat LPJ (ditulis sekali; PD lama tidak langsung lewat tenggat)
        from services.cash_advance_service import ensure_tenggat_aktif_sejak as _kb4_tenggat_aktif
        await _kb4_tenggat_aktif()
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger("server").warning("[KB4] waktu aktif tenggat LPJ uang muka dilewati: %s", exc)
    # Sub-fase 1.7 — init object storage (best-effort; tak menggagalkan startup)
    try:
        from services.storage_service import init_storage
        await init_storage()
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger("server").warning("[storage] init dilewati: %s", exc)
    # FASE H2 — muat cache posisi terkini (live tracking) best-effort
    try:
        from services.tracking_service import hydrate_latest
        await hydrate_latest()
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger("server").warning("[tracking] hydrate dilewati: %s", exc)
    from services import tugas_otomatis as _oto
    _oto.pasang()   # G8-B — tugas otomatis ikut seketika sesudah dokumen berubah
    # R6.5 — Scheduler alert/notifikasi (APScheduler, zona Asia/Jakarta).
    # Guard single-instance via lock+heartbeat; nonaktifkan dgn KN_DISABLE_SCHEDULER=1.
    try:
        from services.scheduler_service import start_scheduler
        res = await start_scheduler()
        import logging
        logging.getLogger("server").info("[scheduler] %s", res)
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger("server").warning("[scheduler] start dilewati: %s", exc)
    from services.location_service import sapu_kode_rak_saat_menyala
    _rak_task = _asyncio.create_task(sapu_kode_rak_saat_menyala())   # GUDANG-2 — di latar: data lama puluhan ribu roll tidak menahan server
    yield
    _grade_task.cancel()
    _rak_task.cancel()
    try:
        from services.scheduler_service import shutdown as sched_shutdown
        sched_shutdown()
    except Exception:  # noqa: BLE001
        pass
    client.close()


app = FastAPI(title="Kain Nusantara API", lifespan=lifespan)

from services.pegangan import LingkupMiddleware  # noqa: E402 — G7-T: paling dalam, satu permintaan = satu lingkup kunci
app.add_middleware(LingkupMiddleware)
from services.mungkin_kembar import TetapCatatMiddleware  # noqa: E402 — PP-15: jawaban "tetap catat" untuk catatan yang mungkin kembar
app.add_middleware(TetapCatatMiddleware)
# FASE E-3/E-4 (user story 7) — pagar tulis mode "Semua Entitas".
# Dipasang SEBELUM CORS di daftar (Starlette menjalankan middleware terakhir-
# ditambahkan paling luar), sehingga respons 409-nya tetap membawa header CORS
# dan pesannya bisa ditampilkan layar. Alasan & daftar rute tingkat grup ada di
# `entity_write_guard.py`.
app.add_middleware(EntityWriteGuardMiddleware)
# Sesi 14 — Idempotency-Key untuk aksi gudang HP (antrean offline / klik ganda): kunci sama → balasan pertama.
from idempotency import IdempotencyMiddleware  # noqa: E402
app.add_middleware(IdempotencyMiddleware)
# AG-T3 — id kartu tindakan asisten (`X-Asisten-Kartu`) ke konteks permintaan, hanya untuk kartu `running` milik sesi.
from ai_card_context import AiCardMiddleware  # noqa: E402
app.add_middleware(AiCardMiddleware)
# G3-C (12-NM-07) — SATU middleware redaksi respons JSON di satu choke point (layar, API, ekspor JSON), menggantikan dua
# middleware lama dengan urutan langkah yang sama: L01 LN-012 grade/LOT/asal per izin `field_visibility.*` → UAT 24 Okt
# (P2.5) biaya kontrak/margin/supplier Pesanan Khusus tanpa `od_pricing.view_cost` → visibilitas nominal per kelompok
# (`nominal.*`, "Rp ••••"). Di luar `IdempotencyMiddleware`: balasan ulang ikut tersamar.
from services.redaksi_respons import RedaksiResponsMiddleware  # noqa: E402
app.add_middleware(RedaksiResponsMiddleware)
# DS-T3 — sinyal "data seketika" untuk tulis 2xx (PT pemilik berlapis §5.4a); di dalam CORS, di luar redaksi.
from live_middleware import LiveSignalMiddleware  # noqa: E402
app.add_middleware(LiveSignalMiddleware)

# G5-D — jawaban yang dihitung dari bacaan terpotong diberi kepala `X-Data-Terpotong` (layar memberi tahu pengguna).
from batas_baca import PenandaTerpotong  # noqa: E402
app.add_middleware(PenandaTerpotong)

# G5-B — barang yang bebas selama permintaan ini dibagikan ke pesanan yang menunggu sesudah jawabannya terkirim; jumlah
# pesanannya di kepala `X-Pending-Dibagikan`.
from services.pembagian import PembagianMiddleware  # noqa: E402
app.add_middleware(PembagianMiddleware)

# T-02 (audit 2026-09) — CORS gagal BERISIK, bukan diam-diam permisif: tanpa
# CORS_ORIGINS backend menolak start; '*' dilarang bersama allow_credentials=True.
_cors_raw = (os.environ.get("KN_ALLOWED_ORIGINS") or os.environ.get("CORS_ORIGINS", "")).strip()
_cors_origins = [o.strip() for o in _cors_raw.split(",") if o.strip()]
if not _cors_origins:
    raise RuntimeError(
        "CORS_ORIGINS wajib di-set (daftar asal dipisah koma). "
        "Contoh dev: CORS_ORIGINS=http://localhost:3000")
if "*" in _cors_origins:
    raise RuntimeError("CORS_ORIGINS='*' dilarang bersama allow_credentials=True.")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # KN-D25 — penanda daftar terpotong · G1-E — tagihan sales lain · G1-F — jawaban diputar ulang / keadaan sementara
    expose_headers=["X-Total-Count", "X-Truncated", "X-Held-By-Others", "X-Idempotent-Replay", "X-Idempotent-Doc",
                    "X-Idempotency-Retry", "X-Data-Terpotong", "X-Pending-Dibagikan"],
)

# Register all routers
for module in [
    auth, users, dashboard, katalog, products, customers, customer_addresses, warehouses, uoms,
    inventory, sales_orders_extra, sales_orders, invoices, wms, documents, admin,
    reporting, audit, cycle_count, label_printer, transfers,
    # FASE P — papan PO per lini. DIDAFTARKAN SEBELUM `purchase_orders` supaya
    # `GET /purchase-orders/board` tidak ditelan `GET /purchase-orders/{po_id}`
    # (pola yang sama dengan `purchase_orders_extra` untuk `/blanket`).
    po_board,

    purchase_orders_extra, purchase_orders, inbound_receiving_extra, inbound_receiving, inbound_scan_label, goods_receipts, ocr_samples, outbound_picking_extra, outbound_picking,
    entities, notifications, settings, price_approvals, pegging, tax_invoices,
    sales_returns, special_orders, approval_rules,
    suppliers, cash, purchase_returns, purchase_requisitions, vendor_bills,
    landed_cost, input_tax, rfq, qc_inspection, crm, home, categories,
    costing, ar_receipts, incentive_rates, ar_aging, bank, gl, pricelist, product_templates,
    stock_buckets, pos, so_approvals, so_release, hr, hr_attendance, hr_tracking, hr_payroll,
    hr_leave, hr_kpi, design_gallery, integrations, hr_analytics, tax_center,
    financial_statements, closing, finance_bi, crm_omnichannel, consolidation,
    rfid,
    warehouse_sites, putaway_orders, fulfillment,   # FASE R0/R2/R7
    finance_analytics, budgets,
    enums,          # Fase A (PS-01/02/03/09 · R7) — registry enum domain tekstil
    marketing,        # Marketing — sosial media & kalender konten
    uom_conversions,  # Fase B (D-06/D-07) — registry konversi satuan GLOBAL + toleransi
    posting_failures,  # P03 lanjutan — Panel Posting Gagal
    ap_payments,       # PK-05 — niat bayar hutang (status, rekening, lanjutkan, batalkan)
    live,              # DS-T4 — saluran SSE "data seketika"
]:
    app.include_router(module.router)
from routers import hr_compensation as _hr_compensation  # noqa: E402 — PY-T2 riwayat kompensasi & penugasan PT
app.include_router(_hr_compensation.router)
from routers import hr_pay_rules as _hr_pay_rules  # noqa: E402 — PY-T3 kalender libur, saldo awal pajak, dampak lembur
app.include_router(_hr_pay_rules.router)

app.include_router(color_library.router)
from routers import rfid_v2, rfid_v2_ops, rfid_v2_review  # noqa: E402 — gate U300 V2 (Kubus) + PREP-D1 + PREP-D2
app.include_router(rfid_v2.router)
app.include_router(rfid_v2_ops.router)
app.include_router(rfid_v2_review.router)
from routers import harga_pokok as _harga_pokok  # noqa: E402 — GUDANG-1 (U08) harga pokok roll diisi Keuangan
app.include_router(_harga_pokok.router)
from routers import payment_reports as _payment_reports  # noqa: E402 — LB-T1 lapor bayar CBD & DP
app.include_router(_payment_reports.router)
from routers import access_roles as _access_roles  # noqa: E402
app.include_router(_access_roles.router)
from routers import order_changes as _order_changes  # noqa: E402 — G6-B satu pintu "Permintaan perubahan" pesanan
from routers import sales_p04 as _sales_p04  # noqa: E402 — P04 Keep/Pending, grade pelanggan
app.include_router(_sales_p04.router)
from routers import restock_sources as _restock_sources  # noqa: E402 — P05 sumber restock artikel
app.include_router(_restock_sources.router)
from routers import product_routes as _product_routes  # noqa: E402 — MP-T1 rute produk
app.include_router(_product_routes.router)
from routers import stock_figures as _stock_figures  # noqa: E402 — FIX-2 dua angka stok (lokal + global) + rincian
app.include_router(_stock_figures.router)
from routers import movement_report as _movement_report  # noqa: E402 — ADAPTASI P2 laporan mutasi & kartu stok
app.include_router(_movement_report.router)
from routers import hp_gudang as _hp_gudang  # noqa: E402 — G3-B kartu roll & jumlah pekerjaan HP gudang
app.include_router(_hp_gudang.router)
app.include_router(_order_changes.router)
from routers import rencana_kirim as _rencana_kirim  # noqa: E402 — G4-A kiriman per pesanan (sisi sales)
app.include_router(_rencana_kirim.router)
from routers import qc_pesanan as _qc_pesanan  # noqa: E402 — GQ-1 permintaan QC satu pesanan (sisi sales)
app.include_router(_qc_pesanan.router)
from routers import gl_mappings as _gl_mappings  # noqa: E402 — GL-01 pemetaan akun terpusat
app.include_router(_gl_mappings.router)
from routers import kontrol as _kontrol  # noqa: E402 — KF-T6 aturan kontrol "harus dua orang" per PT
app.include_router(_kontrol.router)
from routers import payment_methods as _payment_methods  # noqa: E402 — PM-T1 daftar induk cara bayar
app.include_router(_payment_methods.router)
from routers import credit_profiles as _credit_profiles  # noqa: E402 — CR-T1 profil kredit pelanggan per PT
app.include_router(_credit_profiles.router)
from routers import customer_balances as _customer_balances  # noqa: E402 — CR-T2 jadwal tagihan & saldo piutang tersimpan
app.include_router(_customer_balances.router)
from routers import customer_card_lists as _customer_card_lists  # noqa: E402 — G4-A daftar kartu pelanggan berhalaman
app.include_router(_customer_card_lists.router)
from routers import supplier_card_lists as _supplier_card_lists  # noqa: E402 — G4-A daftar kartu pemasok berhalaman
app.include_router(_supplier_card_lists.router)
from routers import credit_desk as _credit_desk  # noqa: E402 — CR-T5 daftar kerja Kredit & Plafon, rekening koran pelanggan
app.include_router(_credit_desk.router)
from routers import incentive as _incentive  # noqa: E402 — KM-T1 Meja Insentif: target per PT, fakta, pencocokan
app.include_router(_incentive.router)
from routers import gr_ir as _gr_ir  # noqa: E402 — PK-28 sisa GR/IR per PO + kliring
app.include_router(_gr_ir.router)
from routers import approval_policies as _approval_policies  # noqa: E402 — KP-T4 satu tabel kebijakan persetujuan
app.include_router(_approval_policies.router)
from routers import doc_numbering as _doc_numbering  # noqa: E402 — KP-T5 tabel Penomoran Dokumen per PT
app.include_router(_doc_numbering.router)
from routers import product_media
app.include_router(product_media.router)
from routers import customer_feedback  # noqa: E402  — feedback/komplain pelanggan per SO (2026-09)
app.include_router(customer_feedback.router)
from routers import master_governance as _master_gov  # noqa: E402  — W2-REQ-02 preview/batch/rollback master
app.include_router(_master_gov.router)
from routers import push as _push  # noqa: E402  — Web Push PWA (notifikasi HP sales/Admin Sales)
app.include_router(_push.router)
from routers import saga_locks  # noqa: E402  — T-01 Opsi B: kunci saga menggantung (admin)
app.include_router(saga_locks.router)
from routers import wilayah  # noqa: E402  — wilayah & kode pos tervalidasi (2026-09)
app.include_router(wilayah.router)
from routers import repair_orders as _repair_orders  # noqa: E402  — UAT 24 Okt (P7) menu Perbaikan
app.include_router(_repair_orders.router)
from routers import ai_analytics  # noqa: E402  — Tanya KN F1: lapisan semantik & fakta penjualan
app.include_router(ai_analytics.router)
from routers import ai_assist  # noqa: E402  — Tanya KN: draf tindakan & peringatan anomali
app.include_router(ai_assist.router)
from routers import ai_finance_packs  # noqa: E402  — AG-T4: paket tutup buku Asisten Keuangan
app.include_router(ai_finance_packs.router)
from routers import data_hygiene  # noqa: E402  — Kebersihan Data (EYD/telepon otomatis) + peta giliran (2026-09)
app.include_router(data_hygiene.router)
from routers import sample_sales  # noqa: E402  — §3-C Jual Sample (2026-09)
app.include_router(sample_sales.router)
from routers import sample_orders  # noqa: E402  — REVISI SAMPEL: Pesanan Sample (SMP-) + Meja Admin Sample
app.include_router(sample_orders.router)
from routers import cutting  # noqa: E402  — L06 LN-061 Meja Cutting / Admin Cutting
app.include_router(cutting.router)
from routers import handheld as _handheld  # noqa: E402  — PREP-G API aplikasi handheld Chainway C72
app.include_router(_handheld.router)
from routers import saved_views as _saved_views  # noqa: E402  — FIX-8 (K-B4-12) tampilan tersimpan daftar gudang
app.include_router(_saved_views.router)
app.include_router(makloons.router)
app.include_router(process_recipes.router)
app.include_router(makloon_orders.router)
from routers import makloon_wip as _makloon_wip  # noqa: E402 — G2-F stok WIP di mitra (posisi, rantai, progres)
app.include_router(_makloon_wip.router)
from routers import perkiraan_selesai as _perkiraan_selesai  # noqa: E402 — G6-A perkiraan selesai yang diisi divisi
app.include_router(_perkiraan_selesai.router)
from routers import makloon_daftar_kirim as _makloon_daftar_kirim  # noqa: E402 — GRG saran roll utuh + daftar kirim
app.include_router(_makloon_daftar_kirim.router)
from routers import makloon_hasil as _makloon_hasil  # noqa: E402 — G5-D aturan hasil makloon + perkiraan hasil jadi
app.include_router(_makloon_hasil.router)
# Digitalisasi Formulir Sukacita — Cash Advance/Settlement + Kendaraan
app.include_router(cash_advances.router)
app.include_router(vehicle_logs.router)
# Document/PDF Platform — render PDF asli, template config, branding
app.include_router(pdf.router)
from routers import grade_master as _grade_master  # noqa: E402 — L01 master grade
app.include_router(_grade_master.router)
from routers import client_dataset as _client_dataset  # noqa: E402 — L01 LN-011 dataset client
app.include_router(_client_dataset.router)
from routers import fabric_type_master as _fabric_master  # noqa: E402 — L01 master jenis kain
app.include_router(_fabric_master.router)
# E-Sign — tanda tangan elektronik (OTP + verifikasi publik)
app.include_router(esign.router)
# Deliveries — pengiriman dokumen via WhatsApp (mode simulasi)
app.include_router(deliveries.router)
# Traceability asal barang — Kartu Asal Produk + retur presisi per roll/lot
app.include_router(product_traceability.router)
# R0 — Return Policy Engine (kebijakan retur jual: global/kategori/customer + eligibility)
app.include_router(return_policies.router)
# FASE E-4 (E4a/E4d) — MASTER BERLAPIS global → badan usaha (satu pintu untuk 6 master:
# syarat pembayaran, kategori biaya, template dokumen, kebijakan retur, tarif insentif,
# aturan persetujuan). Aturan & alasannya di services/entity_master_service.py.
from routers import entity_masters  # noqa: E402  (impor lokal: urutan router disengaja)
app.include_router(entity_masters.router)
# R5.2 — Store Credit (Saldo Kredit Pelanggan) ledger + redeem/adjust
app.include_router(store_credit.router)
# R6.1 — Bank Reconciliation otomatis (import statement + auto-match ↔ cash_transactions)
app.include_router(bank_reconciliation.router)
# FASE G-9 — Pusat Kasus Keuangan: antrean kasus uang + 11 playbook penyelesaian ber-dokumen
app.include_router(finance_cases.router)
# FASE G-7 — Kontrabon: gabung banyak faktur supplier satu siklus + potongan + bayar sekali
app.include_router(contra_bons.router)
# FASE G-6 — Transaksi antar-entitas (jual-beli antar-PT) + saldo pasangan + settlement/netting
from routers import interco_prices as _interco_prices  # noqa: E402 — 2026-10 harga internal antar-PT
app.include_router(_interco_prices.router)
app.include_router(interco.router)
app.include_router(interco_loans.router)       # FASE E-7 (E7f) — pinjaman antar-PT
app.include_router(interco_charges.router)     # KM-T4 — tagihan insentif antar-PT
app.include_router(internal_requests.router)  # FASE E-7 (E7d) — Permintaan Internal
app.include_router(design_requests.router)    # FASE D — Permintaan Desain + rapor desainer
from routers import design_studio as _design_studio  # noqa: E402 — Design Studio (lifecycle, nilai, colorway)
app.include_router(_design_studio.router)
from routers import logistics as _logistics_router   # noqa: E402
from routers import logistik_rencana as _logistik_rencana   # noqa: E402 — G4-A papan rencana kirim, perjalanan, batal SJ
app.include_router(_logistik_rencana.router)
from routers import alur_kirim as _alur_kirim   # noqa: E402 — ALUR-KIRIM picking list, bawaan ke Transit, siap dimuat
app.include_router(_alur_kirim.router)
from routers import logistik_ongkir as _logistik_ongkir   # noqa: E402 — G4-A ongkos kirim nyata dan penanggungnya
app.include_router(_logistik_ongkir.router)
from routers import logistik_ekspedisi as _logistik_ekspedisi   # noqa: E402 — C4 resi dan sampainya kiriman ekspedisi
app.include_router(_logistik_ekspedisi.router)
app.include_router(_logistics_router.router)  # FB-02 — Modul Logistik (pengiriman, foto muat/POD, posisi)
app.include_router(inspections.router)        # FASE I — Inspeksi & QC sebagai dokumen
app.include_router(period_unlocks.router)  # FASE G-5
# R6.2 — Fixed Assets & Depresiasi (straight-line) + disposal gain/loss (GL-safe, idempotent)
app.include_router(fixed_assets.router)
# R6.4 — Produksi In-House (BOM + Work Order): konsumsi roll bahan → produksi roll barang jadi (GL-safe)
app.include_router(production.router)
# R6.5 — Penjadwal (APScheduler) + Notifikasi/alert terjadwal + Outbox WhatsApp
app.include_router(scheduler.router)
# Fase C — Lot kelas satu (`inventory_lots`): identitas batch, silsilah, recall, label
app.include_router(lots.router)
app.include_router(supplier_contracts.router)
# Fase E — Barang Supplier (`supplier_items`): peta SKU/nama versi supplier + impor massal
app.include_router(supplier_items.router)
# FASE G-0 — Pusat Pengaturan: registry configurable + resolver berlapis + simulator +
# riwayat + berlaku-sejak.
app.include_router(config.router)
app.include_router(amendments.router)
app.include_router(payment_plans.router)   # FASE G-2
app.include_router(payment_variance.router)  # FASE G-3
# FASE F — R&D & Desain: spesifikasi produk (md_specs) + permintaan sample labdip/proofing
# (md_samples) + rilis lifecycle produk. Hulu dari kontrak harga (Fase E) → PR → PO.
app.include_router(rnd.router)
# PS-17 — Organisasi R&D: divisi sebagai aktor + matriks persetujuan (R&D-only, additif)
app.include_router(rnd_org.router)
# PS-20 (D-14) — Matriks persetujuan MENGIKAT: antrean "Persetujuan Saya" + jejak keputusan
app.include_router(approvals_matrix.router)
# PLB-T2 — pemilih toko di server (pemegang + belanja terakhir)
app.include_router(customer_picker.router)
app.include_router(customer_dormancy.router)   # PLB-T6
app.include_router(customer_claims.router)   # PLB-T8
app.include_router(customer_verification.router)   # PLB-T9
app.include_router(customer_movement.router)   # PLB-T11
# F1b — Daftar Harga per Pelanggan: harga langganan (pelanggan → PT → global) + impor/ekspor CSV
app.include_router(customer_prices.router)
# FASE E-8 (E8.7/E8.13/E8.15/E8.20) — MEJA KERJA berbasis antrean: Admin Sales & Finance.
# Tidak ada mesin baru di sini; router ini menyusun antrean dari mesin yang sudah terbukti
# (papan pending SO · backorder · retur · permintaan internal · penagihan · selisih · denda)
# lalu memberi SATU tindakan per baris. Alasan lengkap: `services/work_desk_service.py`.
app.include_router(work_desks.router)
# Utang migrasi (ii) FASE E-8 — "Cek Kenyataan Peran": daftar akun yang peran sistemnya
# lebih tinggi daripada pekerjaan nyatanya (mis. `manager` yang sebenarnya Admin Sales),
# dihitung dari jejak audit + field pembuat dokumen, bukan dari tebakan.
app.include_router(access_review.router)
from routers import export_center as _export_center  # noqa: E402 — L11 Pusat Export
app.include_router(_export_center.router)
from routers import sales_return_exceptions as _srx  # noqa: E402 — LN-083/LN-092
app.include_router(_srx.router)
from routers import return_disposition as _rdisp  # noqa: E402 — LN-093 / LN-091-T02
app.include_router(_rdisp.router)
from routers import cash_holdings as _cash_holdings  # noqa: E402 — PM-T4 titipan tunai sales & setorannya
app.include_router(_cash_holdings.router)
from routers import cash_account_cutover as _cash_account_cutover  # noqa: E402 — Kas & Bank 1 pindah saldo per PT
app.include_router(_cash_account_cutover.router)
from routers import supplier_advance_cutover as _supplier_advance_cutover  # noqa: E402 — Kas & Bank 4 uang muka pemasok
app.include_router(_supplier_advance_cutover.router)
from routers import fund_transfers as _fund_transfers  # noqa: E402 — Kas & Bank 1 Pindah Dana antar rekening
app.include_router(_fund_transfers.router)
from routers import cash_out_requests as _cash_out_requests  # noqa: E402 — Kas & Bank 2 pengajuan kas keluar manual
app.include_router(_cash_out_requests.router)
from routers import cash_counts as _cash_counts  # noqa: E402 — Kas & Bank 3 opname kas
app.include_router(_cash_counts.router)
from routers import petty_float as _petty_float  # noqa: E402 — Kas & Bank 3 dana tetap kas kecil & isi ulang
app.include_router(_petty_float.router)
from routers import petty_expenses as _petty_expenses  # noqa: E402 — G5-C (KK-1) pengeluaran kas kecil
app.include_router(_petty_expenses.router)
from routers import reimbursements as _reimbursements  # noqa: E402 — G5-C (KK-1) klaim reimbursement karyawan
app.include_router(_reimbursements.router)
from routers import cash_vouchers as _cash_vouchers  # noqa: E402 — G5-C (BK-1) Bukti Kas Keluar/Masuk (BKK/BKM)
app.include_router(_cash_vouchers.router)
from routers import tax_remittances as _tax_remittances  # noqa: E402 — G1-B Setor pajak (PPN, PPh 23, PPh 4(2))
app.include_router(_tax_remittances.router)
from routers import penjualan_saya as _penjualan_saya  # noqa: E402 — G4-E (N2-b) layar Penjualan Saya
app.include_router(_penjualan_saya.router)
from routers import dasbor_penjualan as _dasbor_penjualan  # noqa: E402 — G5-A Dasbor Penjualan
app.include_router(_dasbor_penjualan.router)
from routers import todo as _todo  # noqa: E402 — G4-E (N5-1) Tugas Saya (manual & berulang)
app.include_router(_todo.router)
from routers import kerja as _kerja  # noqa: E402 — G8-B Kotak Kerja: obrolan, kanal tim, asisten
app.include_router(_kerja.router)
from routers import expense_vendors as _expense_vendors  # noqa: E402 — G4-C (VB-1) vendor non-produk + ubah jenis
app.include_router(_expense_vendors.router)
from routers import expense_bills as _expense_bills  # noqa: E402 — G4-C (VB-2) tagihan biaya tanpa PO
app.include_router(_expense_bills.router)
from routers import recurring_templates as _recurring_templates  # noqa: E402 — G6-A (VB-3) templat berulang
app.include_router(_recurring_templates.router)
from routers import supplier_prepayments as _supplier_prepayments  # noqa: E402 — G5-B uang muka pemasok (E7+VB-4)
app.include_router(_supplier_prepayments.router)
from routers import subledger_check as _subledger_check  # noqa: E402 — G6-D cek harian buku pembantu (E8)
app.include_router(_subledger_check.router)
from routers import visit_plans as _visit_plans  # noqa: E402 — G6-D rencana kunjungan, papan tim, tindak lanjut
app.include_router(_visit_plans.router)
from routers import ekatalog as _ekatalog  # noqa: E402 — G8-A e-katalog (susun, perbarui, cabut, PDF, jejak)
app.include_router(_ekatalog.router)
from routers import ekatalog_publik as _ekatalog_publik  # noqa: E402 — G8-A halaman e-katalog untuk pelanggan
app.include_router(_ekatalog_publik.router)
from routers import etalase as _etalase  # noqa: E402 — gelombang besar G5-B bagian sorotan etalase kasir
app.include_router(_etalase.router)
from routers import bs as _bs  # noqa: E402 — BSK-T3 Barang BS: Stok BS, karung kiloan, jenis
app.include_router(_bs.router)
# RQC — retur QC dua tahap
from routers import sales_returns_qc2 as _sales_returns_qc2  # noqa: E402 — RQC-T1 pemeriksaan awal retur (HP sales)
app.include_router(_sales_returns_qc2.router)
from routers import sales_returns_form as _sales_returns_form  # noqa: E402 — G6-C form retur ringkas (komputer & HP)
app.include_router(_sales_returns_form.router)
from routers import return_manifests as _return_manifests  # noqa: E402 — RQC-T6 kiriman retur ke Rancamalang
app.include_router(_return_manifests.router)
from routers import return_claims as _return_claims  # noqa: E402 — RQC-T9 draf klaim retur ke pemasok/makloon
app.include_router(_return_claims.router)
# ADAPTASI — mode adaptasi inventory (stok tanpa PO/SO)
from routers import manual_receipt as _manual_receipt  # noqa: E402 — ADAPTASI P1a Barang Masuk Manual (BMM)
app.include_router(_manual_receipt.router)
from routers import manual_receipt_import as _manual_receipt_import  # noqa: E402 — BMM-IMPOR impor Excel opname
app.include_router(_manual_receipt_import.router)
from routers import manual_issue as _manual_issue  # noqa: E402 — ADAPTASI P1b Barang Keluar Manual (BKL)
app.include_router(_manual_issue.router)
from routers import pembatalan as _pembatalan  # noqa: E402 — PP-41 membatalkan uang yang sudah tercatat, dari dokumennya
app.include_router(_pembatalan.router)
from routers import penyimpanan_foto as _penyimpanan_foto  # G9-A — penyimpanan foto di Cloudflare (bawaan mati)
app.include_router(_penyimpanan_foto.router)


# PP-02: alamat lama yang sudah ditutup dijawab 410 dengan jalan penggantinya (tab yang belum dimuat ulang, antrean HP, skrip lama).
from starlette.exceptions import HTTPException as _GalatHttp  # noqa: E402
import alamat_ditutup  # noqa: E402
app.add_exception_handler(_GalatHttp, alamat_ditutup.jawab)
app.add_exception_handler(angka_sah.RequestValidationError, angka_sah.jawab_galat)
angka_sah.pasang_alamat(app)   # sesudah semua alamat terdaftar


@app.get("/api/")
async def root():
    return {"message": "Kain Nusantara API aktif"}


# ─── FASE H2 (HRD): Live Field Tracking via WebSocket (wss lewat ingress) ─────
# Manager/admin = subscriber (Live Map); karyawan lapangan = publisher posisi.
# Auth: ?token=<sess_token>  ·  ?mode=subscribe|publish (opsional; default by role).
import json  # noqa: E402
from fastapi import WebSocket, WebSocketDisconnect  # noqa: E402


@app.websocket("/api/ws/track")
async def ws_track(websocket: WebSocket):
    from services.tracking_service import (
        manager as track_manager, auth_ws_token, employee_for_user, store_track, subscriber_scope,
    )
    token = websocket.query_params.get("token", "")
    mode = websocket.query_params.get("mode", "")
    user = await auth_ws_token(token)
    await websocket.accept()
    if not user:
        await websocket.send_json({"type": "error", "msg": "unauthorized"})
        await websocket.close()
        return

    # G2-C1 Fase 0 (audit 06 R3) — bawaan mode bila klien tidak menyebutnya: berlangganan bagi pemegang izin langganan
    # (`hr.view`, sama dengan `subscriber_scope`), selain itu mengirim posisi. Dulu nama peran admin/manager.
    from dependencies import has_permission as _boleh
    pemantau = await _boleh(user, "hr", "view")
    subscribe = (mode == "subscribe") or (mode != "publish" and pemantau)

    if subscribe:
        # GN-02 — izin subscribe = hr.view (bukan pilihan klien), dan hanya entitas penugasan
        scope = await subscriber_scope(user)
        if scope is None:
            await websocket.send_json({"type": "error", "msg": "forbidden"})
            await websocket.close()
            return
        track_manager.add_subscriber(websocket, scope)
        await websocket.send_json({"type": "snapshot", "data": track_manager.snapshot(scope)})
        try:
            while True:
                await websocket.receive_text()  # keepalive/ping dari klien
                # GN-02 — sesi kedaluwarsa/dicabut atau izin dicabut → hentikan koneksi
                again = await auth_ws_token(token)
                fresh = await subscriber_scope(again) if again else None
                if fresh is None:
                    track_manager.remove_subscriber(websocket)
                    await websocket.send_json({"type": "error", "msg": "session-revoked"})
                    await websocket.close()
                    return
                track_manager.add_subscriber(websocket, fresh)
        except WebSocketDisconnect:
            track_manager.remove_subscriber(websocket)
        except Exception:  # noqa: BLE001
            track_manager.remove_subscriber(websocket)
        return

    # Publisher (karyawan lapangan) — kirim posisi sendiri
    emp = await employee_for_user(user["id"])
    if not emp:
        await websocket.send_json({"type": "error", "msg": "no-employee-profile"})
        await websocket.close()
        return
    await websocket.send_json({"type": "ready", "msg": "publishing", "employee_id": emp["id"]})
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                continue
            if msg.get("type") == "position" and msg.get("lat") is not None and msg.get("lon") is not None:
                pos = await store_track(emp, msg["lat"], msg["lon"],
                                        msg.get("accuracy", 0), msg.get("battery"), source="ws")
                await websocket.send_json({"type": "ack", "ts": pos["ts"]})
    except WebSocketDisconnect:
        return
    except Exception:  # noqa: BLE001
        return

    except WebSocketDisconnect:
        return
    except Exception:  # noqa: BLE001
        return
