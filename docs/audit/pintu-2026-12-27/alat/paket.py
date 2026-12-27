#!/usr/bin/env python3
"""Bagi daftar induk menjadi paket kerja gelombang A (satu paket = satu modul). Pakai: python paket.py <folder keluaran>
Setiap aksi simpan, rute baca yang menghitung angka, tugas terjadwal, dan layar masuk tepat satu paket; yang tidak kebagian = galat."""
import json, re, sys
from collections import defaultdict
from pathlib import Path
A = Path(__file__).resolve().parents[1]; D = A / "daftar"
baca = lambda n: [json.loads(x) for x in (D / n).read_text(encoding="utf8").splitlines() if x.strip()]
PAKET = {
 "P01": ("Pelanggan, prospek, kunjungan", "customers customer_addresses customer_balances customer_card_lists customer_claims customer_dormancy customer_feedback customer_movement customer_picker customer_verification credit_profiles credit_desk crm crm_omnichannel visit_plans client_dataset initial_registration wilayah", r"features/(crm|kunjungan)/|CustomerCredit|MobileRegistration"),
 "P02": ("Pesanan penjualan, koreksi, POS, etalase", "sales_orders sales_orders_extra amendments order_changes so_approvals so_override so_release pos sales_p04 penjualan_saya dasbor_penjualan rencana_kirim perkiraan_selesai qc_pesanan fulfillment stock_buckets pegging internal_requests etalase ekatalog ekatalog_publik katalog", r"features/(orders|pos|sales/|sales_admin|internal_requests)|Amendment|SalesHome|Etalase|Ekatalog"),
 "P03": ("Barang, harga, dan data induk", "price_approvals pricelist customer_prices interco_prices products product_templates product_media product_routes product_traceability color_library categories grade_master fabric_type_master uom_conversions uoms enums master_governance data_hygiene restock_sources entity_masters movement_report stock_figures", r"features/(catalog|pricing|interco_prices|costing)/|uom|GradeMaster|AdminView|DomainRegistry|EntityMasters"),
 "P04": ("Pesanan khusus, sample, R&D", "special_orders sample_orders sample_sales rnd rnd_org", r"features/(rnd|samples)/|SpecialOrder"),
 "P05": ("Desain dan pemasaran", "design_requests design_gallery design_studio marketing", r"features/(design|designer|marketing)/"),
 "P06": ("Pembelian dan pemasok", "purchase_requisitions purchase_orders purchase_orders_extra po_board rfq supplier_contracts suppliers supplier_items supplier_card_lists purchase_returns gr_ir landed_cost", r"features/purchasing/(?!makloon)"),
 "P07": ("Penerimaan barang", "goods_receipts inbound_receiving inbound_receiving_extra inbound_scan_label ocr_samples manual_receipt manual_receipt_import putaway_orders", r"features/wms/(grn|inbound|manual)|features/mobile/gudang/(Masuk|Terima|SuratJalan|SuratJalanRinci|Rak)\.jsx|Putaway|MobileTaskActions"),
 "P08": ("Stok, lokasi, opname, pindah gudang, potong", "inventory lots bs cycle_count cutting transfers warehouses warehouse_sites wms manual_issue", r"features/(inventory|transfers)/|features/wms/|features/mobile/gudang/(Opname|Transfer|Potong|Bs|Stok|PilihGudang|TombolFoto)\.jsx"),
 "P09": ("Barang keluar dan pengiriman", "outbound_picking outbound_picking_extra logistics logistik_ongkir logistik_rencana vehicle_logs", r"features/logistics/|features/wms/outbound|features/mobile/(sopir|MobileDriverApp)|features/mobile/gudang/(Keluar|Ambil|Muat|Pengiriman|Kendaraan)\.jsx|wms-outbound|VehicleLog"),
 "P10": ("Mutu, perbaikan, makloon, produksi", "inspections qc_inspection repair_orders production process_recipes makloon_daftar_kirim makloon_hasil makloon_orders makloon_wip makloons", r"features/(inspections|production)/|features/purchasing/makloon|Repair|features/mobile/(mutu|MobileQualityApp)|features/mobile/gudang/Perbaikan|Makloon|ProcessRecipe"),
 "P11": ("Retur penjualan", "sales_returns sales_returns_form sales_returns_qc2 sales_return_exceptions return_claims return_disposition return_manifests return_policies store_credit", r"Return|Retur|StoreCredit"),
 "P12": ("Piutang, uang masuk, faktur", "ar_receipts ar_aging payment_plans payment_reports payment_variance payment_methods contra_bons invoices tax_invoices finance_cases customer_claims_ar", r"features/finance/(payments|cards|cases|contra|ar)|ARAging|PaymentPlan|ContraBon|TaxInvoice|TaxOutput|FinanceCase|CollectionWorklist|Settlement"),
 "P13": ("Hutang, uang keluar, aset", "vendor_bills ap_payments supplier_prepayments supplier_advance_cutover expense_bills expense_vendors recurring_templates input_tax fixed_assets", r"VendorBill|APBySupplier|ExpenseVendor|Recurring|FixedAsset|UangMukaPemasok|Prepayment"),
 "P14": ("Kas dan bank", "bank bank_reconciliation cash cash_account_cutover cash_advances cash_counts cash_holdings cash_out_requests cash_vouchers fund_transfers petty_expenses petty_float reimbursements", r"features/pettycash/|Bank|Cash|FundTransfer|Reimburse"),
 "P15": ("Buku besar, pajak, tutup buku, antar-PT", "gl gl_mappings closing consolidation period_unlocks posting_failures subledger_check tax_center tax_remittances budgets interco interco_charges interco_loans financial_statements finance_analytics finance_bi saga_locks", r"features/finance/|Interco|InterCompany"),
 "P16": ("SDM, gaji, insentif", "hr hr_analytics hr_attendance hr_compensation hr_kpi hr_leave hr_pay_rules hr_payroll hr_tracking incentive incentive_rates", r"features/(hr|incentive)/|bersama/Absen|gudang/Absen"),
 "P17": ("RFID, handheld, printer", "handheld rfid rfid_printers rfid_v2 rfid_v2_ops rfid_v2_review hp_gudang label_printer", r"features/rfid/|features/mobile/(pindai|gudang/Pindai)"),
 "P18": ("Pengaturan, akses, persetujuan, dokumen", "access_review access_roles admin approval_policies approval_rules auth config settings users entities doc_numbering documents pdf esign deliveries saved_views scheduler integrations onboarding penyimpanan_foto audit", r"features/(settings|admin|approvals|documents|pdf|notifications)/|MobileApproval|bersama"),
 "P19": ("Meja kerja, Kotak Kerja, Tanya KN, laporan", "work_desks kerja todo notifications push ai_analytics ai_assist ai_finance_packs export_center reporting dashboard home", r"."),
}
URUT_LAYAR = ["P11", "P07", "P09", "P17", "P10", "P12", "P13", "P14", "P16", "P04", "P05", "P01", "P06", "P03", "P02", "P15", "P08", "P18", "P19"]
PINDAH = {"purchasing": "P06", "purchase-returns": "P06", "color-library": "P03", "pricelist": "P03", "cs-price-list": "P03", "price-approvals": "P03", "price-corrections": "P03",
          "cs-design-gallery": "P05", "hr-visits": "P01", "customers-master": "P01", "client-dataset-import": "P01", "wms-outbound": "P09", "advance-report": "P14", "store-credit": "P11",
          "credit-overrides": "P02", "etalase": "P02", "admin-home": "P19", "manager-home": "P19", "input-tax": "P13", "cs-rfid-devices": "P17", "escalations": "P07"}
JOB = {"P01": "customer_dormancy_scan sales_followup_reminder", "P02": "reservation_expiry backorder_ready", "P04": "special_order_perkiraan rnd_sla_escalation", "P05": "content_reminder", "P06": "po_arrival", "P10": "makloon_tenggat_reminder grade_varian_sweep production_stalled", "P08": "ops_stalled inventory_drift_watch", "P11": "return_supplier_deadline_reminder", "P12": "ar_overdue ar_due_soon penalty_accrual contra_bon_reminder finance_case_scan customer_balance_overdue", "P13": "ap_due depreciation_due depreciation_auto recurring_drafts tax_draft_backfill", "P14": "lpj_tenggat_reminder", "P15": "budget_alert interco_settlement_reminder interco_payment_reminder period_unlock_auto_close cek_buku_pembantu entity_tax_status_due", "P16": "incentive_fact_sync incentive_fact_nightly hr_compensation_effective", "P17": "printer_stuck_watch rfid_reader_health_watch rfid_gate_txn_retry rfid_evidence_retention", "P18": "approval_backlog_reminder saga_lock_watch log_retention foto_awan_kirim foto_terhapus_buang config_apply_due"}
UMUM = {"audit_logs", "notifications", "number_sequences", "system_settings", "config_values", "doc_events", "period_closings", "period_unlock_requests", "material_reservation_locks", "order_work_locks", "document_deliveries"}

def bagi():
    router = {r: p for p, v in PAKET.items() for r in v[1].split()}; h = {p: {"aksi": [], "baca": [], "layar": [], "job": []} for p in PAKET}; sisa = []
    pang = defaultdict(list)
    for x in baca("panggilan.jsonl"):
        for i in x["aksi"]: pang[i].append(x)
    nama = lambda x: x["kode"].split("/")[-1].split(".py")[0]
    for x in baca("server_aksi.jsonl"):
        p = router.get(nama(x)); (h[p]["aksi"] if p else sisa).append({**x, "tulis": [k for k in x["tulis"] if k not in UMUM], "dipanggil_dari": [f'{q["berkas"]}:{q["baris"]}' + (" (disebut)" if q.get("hanya_disebut") else "") for q in pang[x["id"]]]})
    for x in baca("server_baca.jsonl"):
        if x["hitung"]:
            p = router.get(nama(x)); (h[p]["baca"] if p else sisa).append({k: x[k] for k in ("id", "alamat", "kode", "uraian", "layanan")})
    pj = {j: p for p, v in JOB.items() for j in v.split()}
    for x in baca("server_lain.jsonl"): h[pj.get(x["kunci"], "P19")]["job"].append(x)
    for x in baca("layar.jsonl"):
        t = " ".join(k["berkas"] for k in x.get("komponen", [])) or x["id"]
        p = PINDAH.get(x["id"]) or next(p for p in URUT_LAYAR if re.search(PAKET[p][2], t)); h[p]["layar"].append({"id": x["id"], "jenis": x["jenis"], "berkas": sorted({k["berkas"] for k in x.get("komponen", [])}), "menu": x.get("menu", [])[:3]})
    return h, sisa

if __name__ == "__main__":
    h, sisa = bagi()
    if sisa: sys.exit("TIDAK KEBAGIAN: " + ", ".join(sorted({s["kode"] for s in sisa})[:40]))
    if len(sys.argv) > 1:
        K = Path(sys.argv[1]); K.mkdir(parents=True, exist_ok=True)
        for p, v in h.items(): (K / f"{p}.json").write_text(json.dumps({"paket": p, "nama": PAKET[p][0], **v}, ensure_ascii=False, indent=1), encoding="utf8")
    for p, v in h.items(): print(p, PAKET[p][0], "| aksi", len(v["aksi"]), "| angka", len(v["baca"]), "| layar", len(v["layar"]), "| job", len(v["job"]))
    print("jumlah", {k: sum(len(v[k]) for v in h.values()) for k in ("aksi", "baca", "layar", "job")})
