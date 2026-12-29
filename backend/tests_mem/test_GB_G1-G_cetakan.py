"""G1-G — SEMUA jenis cetakan memuat nilai, alamat, dan tanggal yang sama dengan dokumennya.

Setiap kunci `DOC_REGISTRY` wajib punya satu kasus di `KASUS`; jenis cetakan baru tanpa kasus membuat uji ini merah. Bentuk
dokumennya mengikuti kolom yang ditulis layanan pembuatnya (diambil dari dokumen nyata di database uji), BUKAN kolom yang
dibaca pencetaknya: di situlah voucher biaya masuk Rp 1,5 jt dulu tercetak Rp 0 dan surat jalan keluar tanpa alamat.

    python -m pytest "backend/tests_mem/test_GB_G1-G_cetakan.py" -n 0 -q
"""
import html as _html
import re

import pytest

pytestmark = pytest.mark.anyio
PT = "ent_ksc"
T0 = "2026-12-02T03:00:00+00:00"   # 02 Des 2026 WIB; tanggal dokumen di bawah sengaja berbeda
BY = "Rina Pembuat"
ALAMAT = {"id": "addr_g1g", "label": "Toko", "recipient_name": "Bu Mirna", "phone": "6281311112222",
          "address": "Jl. Cihampelas No. 8", "city": "Kota Bandung", "province": "Jawa Barat", "is_primary": True}
ALAMAT_TEKS = "Jl. Cihampelas No. 8, Kota Bandung"
PEMASOK_TEKS = "Jl. Pabrik No. 5, Majalaya"

BARANG = {"product_id": "prod_g1g", "sku": "G1G-01", "product_name": "Katun Uji G1G", "unit": "yard"}


def _so(sid, **ubah):
    return {"id": sid, "number": f"KSC/SO-{sid[-3:]}", "entity_id": PT, "customer_id": "cust_g1g", "order_date": "2026-12-05",
            "customer_name": "Toko Mirna", "customer_phone": "6281311112222", "customer_city": "Kota Bandung",
            "shipping_address": dict(ALAMAT), "status": "confirmed", "payment_status": "pending", "created_by": BY,
            "sales_name": "Ayu", "payment_term": {"code": "NET30", "name": "Kredit NET 30 Hari", "type": "credit", "net_days": 30},
            "items": [{**BARANG, "quantity": 40.0, "base_quantity": 40.0, "base_unit": "yard", "price": 30000.0, "qty_rolls": 1,
                       "discount_percent": 0, "line_total": 1200000.0, "subtotal": 1200000.0}],
            "total_amount": 1200000.0, "net_subtotal": 1200000.0, "ppn_mode": "non_ppn", "ppn_rate": 0, "ppn_amount": 0,
            "grand_total": 1200000.0, "created_at": "2026-12-05T03:00:00+00:00", **ubah}


def _po(pid, **ubah):
    return {"id": pid, "po_number": f"KSC/PO-{pid[-3:]}", "entity_id": PT, "supplier_id": "sup_g1g", "supplier_name": "CV Pemasok G1G",
            "supplier_contact": "Pak Dadan | 62811999", "warehouse_id": "wh_g1g", "warehouse_name": "Gudang G1G",
            "items": [{**BARANG, "quantity": 60.0, "quantity_base": 60.0, "base_unit": "yard", "price": 20000.0,
                       "subtotal": 1200000.0, "line_total": 1200000.0}],
            "total_amount": 1200000.0, "net_subtotal": 1200000.0, "ppn_mode": "excluded", "ppn_rate": 0, "ppn_amount": 0,
            "grand_total": 1200000.0, "tax_mode": "non_ppn", "expected_delivery_date": "2026-12-19", "status": "pending",
            "approval_status": "not_required", "created_by": BY, "created_at": "2026-12-06T03:00:00+00:00", **ubah}


def _roll(rid, no, panjang, **ubah):
    return {"id": rid, "roll_no": no, "product_id": "prod_g1g", "owner_entity_id": PT, "entity_id": PT, "warehouse_id": "wh_g1g",
            "lot": "LOT-G1G", "grade": "A", "unit": "yard", "length_initial": panjang, "length_remaining": panjang,
            "status": "available", "created_at": T0, **ubah}


def _sj(sid, no, oid, **ubah):
    return {"id": sid, "shipment_no": no, "entity_id": PT, "order_id": oid, "warehouse_id": "wh_g1g",
            "warehouse_name": "Gudang G1G", **BARANG, "qty": 40.0, "qty_rolls": 1,
            "rolls": [{"roll_id": "roll_g1g_1", "lot": "LOT-G1G", "length": 40.0, "unit": "yard"}],
            "status": "dispatched", "created_by": BY, "created_at": "2026-12-08T03:00:00+00:00", **ubah}


#: (koleksi, dokumen) yang disiapkan sekali. Yang tidak punya id sendiri di KASUS adalah data pendamping.
DATA = [
    ("customers", {"id": "cust_g1g", "code": "CUST-G1G", "name": "Toko Mirna", "entity_id": PT, "pic_name": "Bu Mirna",
                   "phone": "6281311112222", "status": "active", "addresses": [dict(ALAMAT)], "created_at": T0}),
    ("suppliers", {"id": "sup_g1g", "code": "SUP-G1G", "name": "CV Pemasok G1G", "entity_id": "all", "phone": "62222333",
                   "address": "Jl. Pabrik No. 5", "city": "Majalaya", "npwp": "09.111.222.3-444.000", "status": "active"}),
    ("products", {"id": "prod_g1g", "sku": "G1G-01", "name": "Katun Uji G1G", "color": "Merah Bata", "base_unit": "yard"}),
    ("warehouses", {"id": "wh_g1g", "name": "Gudang G1G", "code": "G1G", "zones": [{"id": "z1", "name": "Zona", "code": "Z", "racks": [
        {"id": "r1", "name": "Rak", "code": "R", "bins": [{"id": "bin_g1g", "code": "R1-07", "name": "Rak R1-07"}]}]}]}),
    ("warehouses", {"id": "wh_g1g_2", "name": "Gudang Tujuan G1G", "code": "G1G2", "zones": []}),
    ("inventory_rolls", _roll("roll_g1g_1", "RL-G1G-1", 40.0, bin_id="bin_g1g", status="reserved",
                              reserved_ref={"type": "sales_order", "id": "so_g1g_101"})),
    ("inventory_rolls", _roll("roll_g1g_2", "RL-G1G-2", 60.0, po_id="po_g1g_102", bin_id="bin_g1g",
                              acquired={"via": "inbound", "ref_id": "po_g1g_102"})),
    ("sales_orders", _so("so_g1g_101")),
    ("purchase_orders", _po("po_g1g_101")),
    ("purchase_orders", _po("po_g1g_102", status="completed", last_received_at="2026-12-15T03:00:00+00:00", items=[
        {**BARANG, "quantity": 60.0, "quantity_base": 60.0, "base_unit": "yard", "price": 20000.0, "subtotal": 1200000.0,
         "line_total": 1200000.0, "received_qty": 60.0, "received_rolls": 1}])),
    ("wms_tasks", {"id": "wms_g1g_in", "entity_id": PT, "flow_type": "inbound", "source_type": "purchase_order",
                   "po_id": "po_g1g_102", "po_number": "KSC/PO-102", **BARANG, "expected_qty": 60.0,
                   "warehouse_id": "wh_g1g", "warehouse_name": "Gudang G1G", "status": "completed", "created_at": T0}),
    ("wms_tasks", {"id": "wms_g1g_out", "entity_id": PT, "flow_type": "outbound", "order_id": "so_g1g_101",
                   "order_number": "KSC/SO-101", **BARANG, "quantity": 40.0, "warehouse_id": "wh_g1g",
                   "warehouse_name": "Gudang G1G", "status": "waiting_pick",
                   "scan_log": [], "created_at": T0}),   # belum dipindai: roll & rak dari yang dicadangkan
    ("vendor_bills", {"id": "vb_g1g", "bill_number": "VB-G1G-1", "entity_id": PT, "supplier_id": "sup_g1g", "supplier_name": "CV Pemasok G1G",
                      "supplier_npwp": "09.111.222.3-444.000", "supplier_invoice_no": "INV/PMS/77", "po_id": "po_g1g_101",
                      "po_number": "KSC/PO-101", "bill_date": "2026-12-07", "due_date": "2027-01-06", "status": "posted",
                      "payment_status": "unpaid", "items": [{**BARANG, "billed_qty": 60.0, "quantity": 60.0, "price": 20000.0,
                                                             "subtotal": 1200000.0, "line_total": 1200000.0}],
                      "total_amount": 1200000.0, "net_subtotal": 1200000.0, "tax_mode": "non_ppn", "ppn_amount": 0,
                      "grand_total": 1200000.0, "outstanding": 1200000.0, "created_by": BY, "created_at": T0}),
    ("contra_bons", {"id": "cb_g1g", "number": "KSC/CB-G1G", "entity_id": PT, "supplier_id": "sup_g1g", "supplier_name": "CV Pemasok G1G",
                     "cycle_date": "2026-12-15", "due_date": "2026-12-26", "status": "submitted", "bills": [
                         {"bill_id": "vb_g1g", "bill_number": "VB-G1G-1", "supplier_invoice_no": "INV/PMS/77", "po_number": "KSC/PO-101",
                          "bill_date": "2026-12-07", "due_date": "2027-01-06", "grand_total": 1200000.0,
                          "outstanding_at_pick": 1200000.0, "applied_amount": 1200000.0}],
                     "totals": {"bills": 1200000.0, "deductions": 0, "net_payable": 1200000.0}, "deductions": [],
                     "created_by": BY, "created_at": T0}),
    ("ar_receipts", {"id": "ar_g1g", "number": "KSC/AR-G1G", "entity_id": PT, "customer_id": "cust_g1g", "customer_name": "Toko Mirna",
                     "receipt_date": "2026-12-16", "method": "cash", "amount": 650000.0, "total_funds": 650000.0,
                     "applied_total": 650000.0, "allocations": [{"order_id": "so_g1g_101", "order_number": "KSC/SO-101",
                                                                 "applied": 650000.0}],
                     "status": "posted", "created_by_name": BY, "created_at": T0}),
    ("sales_returns", {"id": "sret_g1g", "number": "SRET-G1G", "order_id": "so_g1g_101", "order_number": "KSC/SO-101",
                       "customer_id": "cust_g1g", "customer_name": "Toko Mirna", "entity_id": PT, "return_type": "retur",
                       "status": "approved", "items": [{**BARANG, "quantity_returned": 12.5, "reason": "Belang", "condition": "ok",
                                                        "roll_ids": ["roll_g1g_1"], "qty_rolls": 1}],
                       "created_by": BY, "created_at": "2026-12-11T03:00:00+00:00"}),
    ("purchase_returns", {"id": "pret_g1g", "number": "PRET-G1G", "supplier_id": "sup_g1g", "supplier_name": "CV Pemasok G1G",
                          "po_id": "po_g1g_101", "po_number": "KSC/PO-101", "entity_id": PT, "warehouse_id": "wh_g1g",
                          "warehouse_name": "Gudang G1G", "items": [{**BARANG, "quantity": 9.5, "price": 20000.0, "subtotal": 190000.0,
                                                                     "reason": "Belang", "roll_ids": ["roll_g1g_2"], "qty_rolls": 1}],
                          "grand_total": 190000.0, "reason": "Cacat produksi", "status": "approved", "approved_by": "Dewi",
                          "supplier_status": "shipped_supplier", "shipped_at": "2026-12-20T03:00:00+00:00", "ship_method": "expedition",
                          "carrier": "Indah Cargo", "tracking_no": "IC-998877", "ship_date": "2026-12-18",
                          "ship_notes": "Titip kernet Pak Ujang", "created_by": BY, "created_at": "2026-12-12T03:00:00+00:00"}),
    ("interco_returns", {"id": "icr_g1g", "number": "KSC/ICR-G1G", "role": "returner", "entity_id": PT, "origin_number": "CST/IC-G1G",
                         "seller_entity_name": "CV Penjual Grup", "buyer_entity_name": "PT Pembeli Grup", "counterpart_number": "CST/ICR-G1G",
                         "items": [{**BARANG, "quantity": 20.0, "unit_price": 27500.0, "line_subtotal": 550000.0}],
                         "subtotal": 550000.0, "tax_apply": False, "tax_amount": 0, "grand_total": 550000.0,
                         "reason": "Salah motif", "doc_date": "2026-12-13", "status": "draft", "created_by": BY, "created_at": T0}),
    ("makloon_orders", {"id": "mko_g1g", "mko_number": "KSC/MKO-G1G", "entity_id": PT, "mode": "process_only", "material_name": "Grey G1G",
                        "material_qty": 600.0, "material_unit": "yard", "final_output_name": "PFP G1G", "status": "in_process",
                        "steps": [{"seq": 1, "process_type": "pre_treatment", "stage_label": "PFP", "makloon_name": "CV Celup G1G",
                                   "input_qty": 600.0, "input_unit": "yard", "tariff": 1500.0, "tariff_basis": "yard"}],
                        "created_by": BY, "created_at": "2026-12-14T03:00:00+00:00"}),
    ("makloon_shipments", {"id": "msj_g1g", "number": "KSC/SJM-G1G", "entity_id": PT, "kind": "kirim", "mko_id": "mko_g1g",
                           "mko_number": "KSC/MKO-G1G", "step_seq": 1, "stage_label": "PFP", "status": "",
                           "from": {"kind": "gudang", "id": "wh_g1g", "name": "Gudang G1G"},
                           "to": {"makloon_id": "mak_g1g", "name": "CV Celup G1G", "address": "Jl. Industri Cimahi 9", "phone": "62227654321"},
                           "product": {"id": "prod_g1g", "sku": "G1G-01", "name": "Katun Uji G1G", "color": "Merah Bata"},
                           "rolls": [{"roll_id": "roll_g1g_1", "roll_no": "RL-G1G-1", "lot": "LOT-G1G", "length": 40.0, "unit": "yard"}],
                           "total_rolls": 1, "total_qty": 40.0, "unit": "yard", "created_by": BY, "created_at": "2026-12-14T03:00:00+00:00"}),
    ("special_orders", {"id": "sord_g1g", "number": "SORD-G1G", "entity_id": PT, "status": "confirmed", "title": "Batik dua motif",
                        "customer_id": "cust_g1g", "customer_name": "Toko Mirna", "shipping_address": dict(ALAMAT), "items": [
                            {"line_no": 1, "description": "Motif Bunga", "request_types": ["printing"], "quantity": 300.0, "unit": "yard",
                             "target_price": 30000.0, "subtotal": 9000000.0},
                            {"line_no": 2, "description": "Motif Parang", "request_types": ["printing"], "quantity": 100.0, "unit": "yard",
                             "target_price": 25000.0, "subtotal": 2500000.0}],
                        "total_amount": 11500000.0, "expected_delivery": "2027-02-15", "created_by": BY,
                        "created_at": "2026-12-09T03:00:00+00:00"}),
    ("warehouse_transfers", {"id": "trn_g1g", "code": "KSC/TRF-G1G", "entity_id": PT, "source_warehouse_id": "wh_g1g",
                             "dest_warehouse_id": "wh_g1g_2", "status": "approved", "items": [
                                 {**BARANG, "qty": 40.0, "roll_ids": ["roll_g1g_1"], "qty_rolls": 1, "lots": ["LOT-G1G"],
                                  "rolls": [{"roll_id": "roll_g1g_1", "roll_no": "RL-G1G-1", "length": 40.0, "lot": "LOT-G1G"}]}],
                             "requested_by": BY, "created_at": "2026-12-10T03:00:00+00:00"}),
    ("cycle_count_sessions", {"id": "cc_g1g", "name": "Opname rak G1G", "entity_id": PT, "warehouse_id": "wh_g1g",
                              "warehouse_name": "Gudang G1G", "status": "open", "created_by": BY,
                              "created_at": "2026-12-10T03:00:00+00:00", "items": [
                                  {**BARANG, "expected_qty": 100.0, "actual_qty": 97.5, "status": "counted"},
                                  {**BARANG, "sku": "G1G-02", "product_name": "Belum Dihitung", "expected_qty": 250.0,
                                   "actual_qty": None, "status": "pending"}]}),
    ("shipments", _sj("shp_g1g", "KSC/SJ-G1G", "so_g1g_101", ship_to=dict(ALAMAT))),
    ("manual_issues", {"id": "bkl_g1g", "number": "BKL-G1G-1", "entity_id": PT, "warehouse_id": "wh_g1g", "date": "2026-12-17",
                       "tujuan": "dijual_luar", "tujuan_label": "Dijual di luar sistem", "customer_id": "cust_g1g",
                       "recipient_name": "Toko Mirna", "vehicle": "D 1234 G", "driver": "Pak Asep", "status": "posted",
                       "issued": [{"roll_id": "roll_g1g_1", "roll_no": "RL-G1G-1", "qty": 40.0, "unit": "yard"}],
                       "created_by": BY, "created_at": T0}),
    ("logistics_deliveries", {"id": "lgs_g1g", "number": "KSC/LG-G1G", "entity_id": PT, "order_ids": ["so_g1g_101"],
                              "order_id": "so_g1g_101", "orders": [{"order_id": "so_g1g_101", "order_number": "KSC/SO-101",
                                                                    "customer_name": "Toko Mirna", "destination": f"Bu Mirna, {ALAMAT_TEKS}",
                                                                    "shipment_ids": ["shp_g1g"], "shipment_nos": ["KSC/SJ-G1G"]}],
                              "customer_name": "Toko Mirna", "shipment_ids": ["shp_g1g"], "shipment_nos": ["KSC/SJ-G1G"], "mode": "expedition",
                              "courier_name": "JNE Trucking", "tracking_no": "JTR-G1G", "eta": "2026-12-21", "destination": f"Bu Mirna, {ALAMAT_TEKS}",
                              "status": "on_delivery", "created_by": BY, "created_at": "2026-12-08T03:00:00+00:00"}),
    ("md_samples", {"id": "smp_g1g", "number": "KSC/SMP-G1G", "entity_id": PT, "sample_types": ["labdip"], "status": "sent", "title": "Labdip bata",
                    "color_target": {"code": "KN-RED-09", "name": "Merah Bata", "hex": "#aa3322"}, "target_date": "2027-01-15",
                    "participants": [{"supplier_id": "sup_g1g", "supplier_name": "CV Pemasok G1G", "invited_at": "2026-12-13T03:00:00+00:00"}],
                    "rounds": [{"supplier_id": "sup_g1g", "due_date": "2027-01-10"}], "created_by": BY, "created_at": T0}),
    ("goods_receipts", {"id": "grn_g1g", "entity_id": PT, "number": "KSC/GRN-G1G", "status": "reconcile", "partner_type": "supplier",
                        "partner_name": "CV Pemasok G1G", "warehouse_id": "wh_g1g", "dn": {"number": "SJP-77", "date": "2026-12-20",
                                                                                              "po_refs": ["KSC/PO-101"]},
                        "lines": [{"line_no": 1, "declared": {"qty": 120.0, "unit": "yard", "rolls": 2},
                                   "target": {"type": "po_task", "po_number": "KSC/PO-101", "product_name": "Katun Uji G1G",
                                              "sku": "G1G-01", "unit": "yard"}, "counted": {"qty": 118.0, "rolls": 2},
                                   "converted": {"qty": 120.0, "unit": "yard"}, "role": "output"}],
                        "counted_by": ["Eko", "Sari"], "created_by": BY, "created_at": "2026-12-20T03:00:00+00:00"}),
    ("purchase_requisitions", {"id": "pr_g1g", "number": "PR-G1G", "entity_id": PT, "warehouse_name": "Gudang G1G", "items": [
        {**BARANG, "line_no": 1, "quantity": 80.0, "est_price": 21000.0, "subtotal": 1680000.0}], "total_est_amount": 1680000.0,
        "preferred_supplier_name": "CV Pemasok G1G", "reason": "Persiapan lebaran", "status": "pending_approval", "created_by": BY,
        "created_at": "2026-12-04T03:00:00+00:00"}),
    ("tax_invoices", {"id": "fkt_g1g", "number": "KSC/FKT-G1G", "entity_id": PT, "kode_transaksi": "04", "status": "draf", "doc_kind": "retur",
                      "order_number": "KSC/SO-101", "seller_name": "Sukacita", "customer_id": "cust_g1g", "customer_name": "Toko Mirna",
                      "customer_address": ALAMAT_TEKS, "items": [{"product_name": "Katun Uji G1G", "quantity": 50.0, "unit": "yard",
                                                                  "line_total": 1250000.0}],
                      "total_amount": 1250000.0, "net_subtotal": 1250000.0, "dpp": 1250000.0, "ppn_rate": 11.0, "ppn_mode": "excluded",
                      "ppn_amount": 137500.0, "grand_total": 1387500.0, "credit_note_number": "CN-G1G", "created_by": BY,
                      "created_at": "2026-12-11T03:00:00+00:00"}),
    ("rfqs", {"id": "rfq_g1g", "rfq_number": "RFQ-G1G", "entity_id": PT, "status": "open", "items": [{**BARANG, "line_id": "L1", "quantity": 800.0}],
              "suppliers": [{"supplier_id": "sup_g1g", "supplier_name": "CV Pemasok G1G"}], "due_date": "2026-12-28", "created_by": BY,
              "created_at": "2026-12-03T03:00:00+00:00"}),
    ("landed_cost_vouchers", {"id": "lcv_g1g", "voucher_number": "LCV-G1G", "provider_name": "CV Angkut G1G", "supplier_invoice_no": "EKS-1",
                              "po_ids": ["po_g1g_101"], "po_numbers": ["KSC/PO-101"], "entity_id": PT, "basis": "value",
                              "effective_basis": "value", "cost_lines": [
                                  {"category": "freight", "description": "Truk engkel", "amount": 1300000.0},
                                  {"category": "other", "description": "Tol dan parkir", "amount": 200000.0}],
                              "total_cost": 1500000.0, "voucher_date": "2026-12-18", "due_date": "2027-01-12", "status": "posted",
                              "created_by": BY, "created_at": T0}),
    ("credit_notes", {"id": "cn_g1g", "number": "CN-G1G", "kind": "credit_note", "source": "sales_return", "entity_id": PT,
                      "order_number": "KSC/SO-101", "customer_name": "Toko Mirna", "status": "posted", "lines": [
                          {**BARANG, "quantity": 12.5, "unit_price": 30000.0, "line_total": 375000.0, "reason": "Belang"}],
                      "net_amount": 375000.0, "ppn_amount": 41250.0, "gross_amount": 416250.0, "created_by": BY,
                      "created_at": "2026-12-12T03:00:00+00:00"}),
    ("penalties", {"id": "pnl_g1g", "number": "KSC/DN-DENDA-G1G", "entity_id": PT, "doc_type": "sales_order", "doc_number": "KSC/SO-101",
                   "customer_name": "Toko Mirna", "line_label": "Cicilan 1", "due_date": "2026-12-01", "base_amount": 1200000.0,
                   "amount": 24000.0, "status": "issued", "status_label": "Terbit", "explain": [], "created_by": BY,
                   "created_at": "2026-12-19T03:00:00+00:00"}),
    ("journal_entries", {"id": "je_g1g", "number": "KSC/JE-G1G", "date": "2026-12-14", "description": "Servis AC", "source_label": "KSC/CASH-1",
                         "lines": [{"account_code": "6-4000", "account_name": "Beban Lain", "debit": 420000.0, "credit": 0},
                                   {"account_code": "1-1110", "account_name": "Kas Kecil", "debit": 0, "credit": 420000.0}],
                         "total_debit": 420000.0, "total_credit": 420000.0, "status": "posted", "entity_id": PT, "created_by": BY,
                         "created_at": T0}),
    ("fund_transfers", {"id": "pdn_g1g", "number": "KSC/PDN-G1G", "entity_id": PT, "status": "selesai", "rekening_asal_nama": "BCA G1G",
                        "rekening_tujuan_nama": "Kas Kecil G1G", "nominal": 2968500.0, "tanggal_kirim": "2026-12-21", "created_by": BY,
                        "created_at": T0}),
    ("cash_vouchers", {"id": "bkk_g1g", "number": "KSC/BKK-G1G", "entity_id": PT, "jenis": "bkk", "direction": "out", "account_name": "Kas Kecil G1G",
                       "cash_type": "kas_kecil", "items": [{"cash_id": "c1", "number": "KSC/CASH-1", "txn_date": "2026-12-14",
                                                            "description": "Servis AC", "amount": 420000.0}],
                       "total": 420000.0, "tanggal": "2026-12-14", "status": "aktif", "dibuat_oleh": BY, "created_at": T0}),
    ("cash_vouchers", {"id": "bkm_g1g", "number": "KSC/BKM-G1G", "entity_id": PT, "jenis": "bkm", "direction": "in", "account_name": "BCA G1G",
                       "cash_type": "kas_besar", "items": [{"cash_id": "c2", "number": "KSC/CASH-2", "txn_date": "2026-12-23",
                                                            "description": "Penerimaan", "amount": 975000.0}],
                       "total": 975000.0, "tanggal": "2026-12-23", "status": "aktif", "dibuat_oleh": BY, "created_at": T0}),
    ("payment_plans", {"id": "pyp_g1g", "number": "", "entity_id": PT, "doc_type": "sales_order", "doc_id": "so_g1g_101",
                       "doc_number": "KSC/SO-101", "customer_name": "Toko Mirna", "mode": "term", "mode_label": "Mengikuti termin",
                       "status": "active", "lines": [{"seq": 1, "label": "Surat jalan 1", "due_date": "2027-01-07", "amount": 1200000.0,
                                                      "status": "pending"}],
                       "total_amount": 1200000.0, "note": "Disepakati lewat telepon", "created_by": BY,
                       "created_at": "2026-12-08T03:00:00+00:00"}),
    ("inspections", {"id": "ins_g1g", "number": "KSC/INS-G1G", "entity_id": PT, "kind": "po_receipt", "ref_doc_number": "KSC/PO-101",
                     "supplier_name": "CV Pemasok G1G", "spk_date": "2026-12-07", "assigned_name": "Mulyadi", "status": "done", "lines": [
                         {"roll_id": "roll_g1g_2", "roll_no": "RL-G1G-2", "article": "Katun Uji G1G", "qty_rolls": 1, "quantity": 60.0,
                          "unit": "yard", "grade_before": "A", "color_result": "sesuai"}],
                     "decision_label": "Diterima seluruhnya", "created_by": BY, "created_at": T0}),
    ("perjalanan_kirim", {"id": "pjl_g1g", "number": "JLN-G1G", "entity_ids": [PT], "status": "disusun", "mode": "own_fleet",
                          "tanggal": "2026-12-22", "vehicle_plate": "D 8451 XY", "driver_name": "Kurniawan", "catatan": "Lewat tol",
                          "muatan": [{"id": "m1", "urut": 1, "order_id": "so_g1g_109", "order_number": "KSC/SO-109", "rencana_id": "rk1",
                                      "customer_name": "Toko Mirna", "kota": "Kota Bandung", "entity_id": PT}],
                          "jemput": [], "photos": [], "created_by": BY, "created_at": T0}),
    ("shipments", _sj("shp_g1g_9", "KSC/SJ-G1G9", "so_g1g_109", perjalanan_id="pjl_g1g", rencana_id="rk1", order_number="KSC/SO-109",
                      customer_name="Toko Mirna", ship_to=dict(ALAMAT))),
    # ALUR-KIRIM — surat jalan yang sudah bernomor, dicetak sebelum truknya berangkat
    ("perjalanan_kirim", {"id": "pjl_g1g_siap", "number": "JLN-G1G-S", "entity_ids": [PT], "warehouse_id": "wh_g1g", "status": "disusun", "mode": "own_fleet",
                          "tanggal": "2026-12-23", "vehicle_plate": "D 9001 SP", "driver_name": "Asep",
                          "muatan": [{"id": "muat_g1g_siap", "urut": 1, "order_id": "so_g1g_101", "order_number": "KSC/SO-101", "rencana_id": "rk_so_g1g_101",
                                      "customer_name": "Toko Mirna", "entity_id": PT, "roll": {"wh_g1g": [{"roll_id": "roll_g1g_1"}]},
                                      "surat": {"nomor": "KSC/SJ-G1G-S", "batch_id": "bat_g1g_siap", "cetakan": 1, "dibuat_pada": "2026-12-23T03:00:00+00:00", "oleh": BY}}],
                          "jemput": [], "photos": [], "created_by": BY, "created_at": T0}),
]

#: jenis cetakan → (id dokumen, isi yang WAJIB tercetak: nomor · pihak/alamat · tanggal · nilai/jumlah).
KASUS = {
    "sales_order": ("so_g1g_101", ["KSC/SO-101", "05 Des 2026", ALAMAT_TEKS, "6281311112222", "Rp 1.200.000"]),
    "quotation": ("so_g1g_101", ["KSC/SO-101", "05 Des 2026", ALAMAT_TEKS, "Rp 1.200.000"]),
    "invoice": ("so_g1g_101", ["KSC/INV-101", ALAMAT_TEKS, "Rp 1.200.000"]),
    "picking_list": ("so_g1g_101", ["KSC/SO-101", ALAMAT_TEKS, "RL-G1G-1", "40 yard", "R1-07"]),
    "delivery_note": ("so_g1g_101", ["KSC/SO-101", ALAMAT_TEKS, "KSC/SJ-G1G", "08 Des 2026", "RL-G1G-1", "40 yard"]),
    "purchase_order": ("po_g1g_101", ["KSC/PO-101", "06 Des 2026", "CV Pemasok G1G", PEMASOK_TEKS, "19 Des 2026", "Rp 1.200.000"]),
    "vendor_bill": ("vb_g1g", ["VB-G1G-1", "07 Des 2026", "06 Jan 2027", "INV/PMS/77", PEMASOK_TEKS, "Rp 1.200.000"]),
    "contra_bon": ("cb_g1g", ["KSC/CB-G1G", "15 Des 2026", "26 Des 2026", PEMASOK_TEKS, "INV/PMS/77", "Rp 1.200.000"]),
    "ar_receipt": ("ar_g1g", ["KSC/AR-G1G", "16 Des 2026", "Toko Mirna", "KSC/SO-101", "Rp 650.000"]),
    "sales_return": ("sret_g1g", ["SRET-G1G", "11 Des 2026", "Toko Mirna", "KSC/SO-101", "Belang", "12,5 yard"]),
    "purchase_return": ("pret_g1g", ["PRET-G1G", "12 Des 2026", "CV Pemasok G1G", PEMASOK_TEKS, "Cacat produksi", "9,5 yard",
                                     "Ekspedisi", "Indah Cargo", "IC-998877", "18 Des 2026", "Titip kernet Pak Ujang"]),
    "interco_return": ("icr_g1g", ["KSC/ICR-G1G", "13 Des 2026", "CV Penjual Grup", "Rp 550.000"]),
    "makloon_spk": ("mko_g1g", ["KSC/MKO-G1G", "14 Des 2026", "CV Celup G1G", "600 yard"]),
    "makloon_sj": ("msj_g1g", ["KSC/SJM-G1G", "14 Des 2026", "Jl. Industri Cimahi 9", "RL-G1G-1", "40 yard"]),
    "special_order": ("sord_g1g", ["SORD-G1G", "09 Des 2026", ALAMAT_TEKS, "Motif Bunga", "Motif Parang", "300 yard", "100 yard",
                                   "Rp 9.000.000", "Rp 2.500.000", "Rp 11.500.000", "15 Feb 2027"]),
    "transfer": ("trn_g1g", ["KSC/TRF-G1G", "10 Des 2026", "Gudang G1G", "Gudang Tujuan G1G", "RL-G1G-1", "40 yard"]),
    "cycle_count": ("cc_g1g", ["Opname rak G1G", "10 Des 2026", "Gudang G1G", "97,5", "-2,5", "250"]),
    "shipment": ("shp_g1g", ["KSC/SJ-G1G", "08 Des 2026", "Bu Mirna", ALAMAT_TEKS, "RL-G1G-1", "Merah Bata", "40 yard"]),
    "surat_jalan_siap": ("muat_g1g_siap", ["KSC/SJ-G1G-S", "23 Des 2026", "KSC/SO-101", "Bu Mirna", ALAMAT_TEKS, "RL-G1G-1", "40 yard", "D 9001 SP"]),
    "manual_issue": ("bkl_g1g", ["BKL-G1G-1", "17 Des 2026", "Toko Mirna", ALAMAT_TEKS, "6281311112222", "RL-G1G-1", "40 yard"]),
    "delivery_manifest": ("lgs_g1g", ["KSC/LG-G1G", "08 Des 2026", ALAMAT_TEKS, "JNE Trucking", "JTR-G1G", "RL-G1G-1", "40 yard"]),
    "trip_recap": ("pjl_g1g", ["Surat Rekap Perjalanan", "JLN-G1G", "22 Des 2026", "D 8451 XY", "Kurniawan", "KSC/SJ-G1G9", "Toko Mirna",
                               "Kota Bandung", "40 yard", "Lewat tol"]),
    "put_away": ("po_g1g_102", ["KSC/PO-102", "CV Pemasok G1G", "RL-G1G-2", "R1-07", "60 yard"]),
    "po_receipt": ("po_g1g_102", ["KSC/PO-102", "15 Des 2026", "CV Pemasok G1G", "60 yard"]),
    "goods_receipt": ("grn_g1g", ["KSC/GRN-G1G", "20 Des 2026", "CV Pemasok G1G", "SJP-77", "120", "118", "Eko, Sari"]),
    "md_sample_work_order": ("smp_g1g", ["KSC/SMP-G1G", "13 Des 2026", "CV Pemasok G1G", PEMASOK_TEKS, "KN-RED-09", "10 Jan 2027"]),
    "purchase_requisition": ("pr_g1g", ["PR-G1G", "04 Des 2026", "CV Pemasok G1G", "80 yard", "Rp 1.680.000"]),
    "tax_invoice": ("fkt_g1g", ["KSC/FKT-G1G", "11 Des 2026", ALAMAT_TEKS, "Rp 25.000", "Rp 1.250.000", "Rp 1.387.500", "CN-G1G"]),
    "rfq": ("rfq_g1g", ["RFQ-G1G", "03 Des 2026", "CV Pemasok G1G", "28 Des 2026", "800 yard"]),
    "landed_cost": ("lcv_g1g", ["Voucher Biaya Masuk", "LCV-G1G", "18 Des 2026", "12 Jan 2027", "KSC/PO-101", "CV Angkut G1G",
                                "Truk engkel", "Rp 1.300.000", "Rp 200.000", "Rp 1.500.000", "Satu juta lima ratus ribu rupiah"]),
    "credit_note": ("cn_g1g", ["CN-G1G", "12 Des 2026", "Toko Mirna", "12,5 yard", "Rp 416.250"]),
    "penalty": ("pnl_g1g", ["KSC/DN-DENDA-G1G", "19 Des 2026", "Toko Mirna", "01 Des 2026", "Rp 24.000"]),
    "journal_entry": ("je_g1g", ["KSC/JE-G1G", "14 Des 2026", "Beban Lain", "Rp 420.000"]),
    "fund_transfer": ("pdn_g1g", ["KSC/PDN-G1G", "21 Des 2026", "BCA G1G", "Kas Kecil G1G", "Rp 2.968.500"]),
    "cash_voucher_out": ("bkk_g1g", ["Bukti Kas Keluar", "KSC/BKK-G1G", "14 Des 2026", "Servis AC", "Rp 420.000"]),
    "cash_voucher_in": ("bkm_g1g", ["Bukti Kas Masuk", "KSC/BKM-G1G", "23 Des 2026", "Rp 975.000"]),
    "payment_plan": ("pyp_g1g", ["Jadwal tagihan KSC/SO-101", "08 Des 2026", "Toko Mirna", "07 Jan 2027", "Rp 1.200.000",
                                 "Disepakati lewat telepon"]),
    "inspection_spk": ("ins_g1g", ["KSC/INS-G1G", "07 Des 2026", "CV Pemasok G1G", "RL-G1G-2", "60 yard", "Diterima seluruhnya"]),
}


def _teks(h: str) -> str:
    isi = re.sub(r"<(style|script)\b.*?</\1>", " ", h, flags=re.S | re.I)
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", isi)).replace("\u00a0", " "))


async def _cetak(klien, h, jenis, sid) -> str:
    r = await klien.get(f"/api/pdf/render/{jenis}/{sid}", headers=h, params={"format": "html"})
    assert r.status_code == 200, f"{jenis}: {r.status_code} {r.text[:300]}"
    return _teks(r.text)


@pytest.fixture(scope="module")
async def data(db):
    for koleksi, dok in DATA:
        await db[koleksi].insert_one(dict(dok))
    return True


def test_setiap_jenis_cetakan_punya_kasus():
    from services.pdf_resolvers import DOC_REGISTRY
    assert set(KASUS) == set(DOC_REGISTRY), "jenis cetakan baru wajib diberi kasus isi (nilai, alamat, tanggal) di KASUS"


@pytest.mark.parametrize("jenis", sorted(KASUS))
async def test_isi_cetakan_sama_dengan_dokumen(jenis, klien, kepala_admin, data):
    sid, wajib = KASUS[jenis]
    teks = await _cetak(klien, kepala_admin, jenis, sid)
    kurang = [x for x in wajib if x not in teks]
    assert not kurang, f"{jenis}: tidak tercetak {kurang}\n{teks[:1500]}"
    for sampah in ("None", "undefined", "{'", "[{", "NaN"):
        assert sampah not in teks, f"{jenis}: ada tulisan mentah {sampah!r}\n{teks[:1500]}"


@pytest.mark.parametrize("jenis", ["shipment", "surat_jalan_siap", "manual_issue"])
async def test_surat_jalan_selalu_menyebut_jumlah_roll(jenis, klien, kepala_admin, data):
    """Permintaan pemilik: jumlah roll selalu ada. Kolomnya sendiri di samping jumlah kain, dan totalnya di bawah."""
    sid = KASUS[jenis][0]
    teks = await _cetak(klien, kepala_admin, jenis, sid)
    assert re.search(r"Kode Brg Roll Jumlah", teks) and re.search(r"\b1 40 yard\b", teks), f"kolom Roll tidak tercetak\n{teks[:1500]}"
    assert re.search(r"Total Roll\s*:?\s*1\b", teks), f"jumlah roll tidak tercetak\n{teks[:1500]}"


async def test_surat_pengambilan_tanpa_tugas_yang_dibatalkan(klien, db, kepala_admin, data):
    await db.wms_tasks.insert_one({"id": "wms_g1g_batal", "entity_id": PT, "flow_type": "outbound", "order_id": "so_g1g_101",
                                   **BARANG, "product_name": "Barang Dibatalkan", "quantity": 99.0, "status": "cancelled",
                                   "warehouse_id": "wh_g1g", "warehouse_name": "Gudang G1G", "created_at": T0})
    teks = await _cetak(klien, kepala_admin, "picking_list", "so_g1g_101")
    assert "Barang Dibatalkan" not in teks and "Total Kuantitas 40 yard" in teks, teks[:900]


async def test_barang_yang_belum_dihitung_tidak_tercetak_kurang(klien, kepala_admin, data):
    teks = await _cetak(klien, kepala_admin, "cycle_count", "cc_g1g")
    assert "-250" not in teks, teks[:900]


async def test_rfq_ke_beberapa_pemasok_tidak_menyebut_nama_pesaing(klien, db, kepala_admin, data):
    await db.rfqs.insert_one({"id": "rfq_g1g_2", "rfq_number": "RFQ-G1G-2", "entity_id": PT, "status": "open", "items": [], "suppliers": [
        {"supplier_id": "sup_g1g", "supplier_name": "CV Pemasok G1G"}, {"supplier_id": "sup_x", "supplier_name": "PT Saingan"}],
        "created_at": T0})
    teks = await _cetak(klien, kepala_admin, "rfq", "rfq_g1g_2")
    assert "2 pemasok yang diundang" in teks and "PT Saingan" not in teks


# ── alamat: satu sumber, dan surat yang sudah jalan tidak berubah ───────────────────────────────────────────────────
async def test_surat_jalan_memakai_alamat_saat_berangkat(klien, db, kepala_admin, data):
    """Alamat pesanan dan pelanggan diganti SESUDAH barang berangkat → surat jalan tetap memakai alamat saat berangkat."""
    baru = {**ALAMAT, "address": "Jl. Pindah Baru No. 99", "city": "Kota Cimahi", "phone": "628999"}
    await db.sales_orders.insert_one(_so("so_g1g_201", shipping_address=baru, customer_id="cust_g1g_pindah"))
    await db.customers.insert_one({"id": "cust_g1g_pindah", "name": "Toko Mirna", "entity_id": PT, "phone": "628999", "addresses": [baru]})
    await db.shipments.insert_one(_sj("shp_g1g_2", "KSC/SJ-G1G-2", "so_g1g_201", ship_to=dict(ALAMAT)))
    teks = await _cetak(klien, kepala_admin, "shipment", "shp_g1g_2")
    assert ALAMAT_TEKS in teks and "Pindah Baru" not in teks and "628999" not in teks, teks[:900]


async def test_surat_jalan_lama_tanpa_potret_tetap_beralamat(klien, db, kepala_admin, data):
    await db.sales_orders.insert_one(_so("so_g1g_202", shipping_address=None))
    await db.shipments.insert_one(_sj("shp_g1g_3", "KSC/SJ-G1G-3", "so_g1g_202"))
    teks = await _cetak(klien, kepala_admin, "shipment", "shp_g1g_3")
    assert ALAMAT_TEKS in teks, teks[:900]


async def test_surat_jalan_kirim_balik_retur_lengkap(klien, db, kepala_admin, data):
    """Kirim balik barang retur: `order_id` kosong, barang tidak disebut, jumlahnya di `quantity` (bukan `qty`)."""
    await db.shipments.insert_one({
        "id": "shp_g1g_balik", "shipment_no": "KSC/SJ-G1G-RB", "kind": "return_back", "entity_id": PT, "order_id": "",
        "return_id": "sret_g1g", "return_number": "SRET-G1G", "ref_order_id": "so_g1g_101", "ref_order_number": "KSC/SO-101",
        "customer_id": "cust_g1g", "customer_name": "Toko Mirna", "warehouse_id": "wh_g1g", "warehouse_name": "Gudang G1G",
        "quantity": 12.5, "status": "dispatched", "created_by": BY,   # tanpa barang & satuan: diambil dari rollnya
        "rolls": [{"roll_id": "roll_g1g_1", "qty": 12.5}], "created_at": "2026-12-22T03:00:00+00:00"})
    teks = await _cetak(klien, kepala_admin, "shipment", "shp_g1g_balik")
    for isi in ("KSC/SJ-G1G-RB", "22 Des 2026", "Bu Mirna", ALAMAT_TEKS, "SRET-G1G", "KSC/SO-101", "Katun Uji G1G", "12,5 yard",
                "RL-G1G-1"):
        assert isi in teks, (isi, teks[:1200])


async def test_potret_alamat_disimpan_saat_barang_keluar_manual_dibuat(db, data):
    from services.alamat_cetak import potret_kiriman
    p = await potret_kiriman("", "cust_g1g")
    assert (p["address"], p["city"], p["phone"]) == ("Jl. Cihampelas No. 8", "Kota Bandung", "6281311112222")
    p = await potret_kiriman("so_g1g_101")
    assert p["address"] == "Jl. Cihampelas No. 8" and p["recipient_name"] == "Bu Mirna"
    assert await potret_kiriman("", "") == {}


def test_teks_alamat_satu_bentuk():
    from services.alamat_cetak import alamat_cetak, alamat_pelanggan, alamat_pemasok, teks_alamat
    assert teks_alamat({"address": "Jl. A 1, Jakarta", "city": "Jakarta"}) == "Jl. A 1, Jakarta"   # kota tidak digandakan
    assert teks_alamat({"address": "Jl. A 1", "city": "Solo"}) == "Jl. A 1, Solo"
    assert teks_alamat("Jl. Lama 3") == "Jl. Lama 3" and teks_alamat(None) == ""
    assert alamat_pelanggan({"addresses": [{"address": "Lama", "city": "X"}, ALAMAT]}) == ALAMAT_TEKS
    assert alamat_pemasok({"address": "Jl. Pabrik No. 5", "city": "Majalaya"}) == PEMASOK_TEKS
    assert alamat_cetak({"shipping_address": ALAMAT, "ship_to": {"address": "Jl. Kiriman 1"}})["alamat"] == "Jl. Kiriman 1"


def test_tidak_ada_pembaca_kolom_alamat_pelanggan_yang_tidak_pernah_diisi():
    """`customers` tidak punya kolom `address`/`shipping_address` di tingkat atas. Pembacanya selalu menghasilkan kosong."""
    from pathlib import Path
    akar = Path(__file__).resolve().parents[1]
    pola = re.compile(r"""\b(?:cust|customer|pelanggan)\b(?:\s+or\s+\{\}\))?\.get\(\s*["'](?:address|shipping_address)["']"""
                      r"""|\b(?:cust|customer|pelanggan)\[["'](?:address|shipping_address)["']\]""")
    kena = [f"{p.relative_to(akar)}:{i}" for sub in ("services", "routers") for p in (akar / sub).rglob("*.py")
            for i, b in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if pola.search(b)]
    assert not kena, f"pakai services.alamat_cetak: {kena}"


# ── daftar Pusat Dokumen ────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("jenis,sid,nomor,pihak,nilai", [
    ("vendor_bill", "vb_g1g", "VB-G1G-1", "CV Pemasok G1G", 1200000.0),   # dulu tampil bernomor PO
    ("landed_cost", "lcv_g1g", "LCV-G1G", "CV Angkut G1G", 1500000.0),
    ("rfq", "rfq_g1g", "RFQ-G1G", "CV Pemasok G1G", None),
    ("transfer", "trn_g1g", "KSC/TRF-G1G", "Gudang Tujuan G1G", None),
    ("contra_bon", "cb_g1g", "KSC/CB-G1G", "CV Pemasok G1G", 1200000.0),
    ("special_order", "sord_g1g", "SORD-G1G", "Toko Mirna", 11500000.0),
])
async def test_daftar_pusat_dokumen(jenis, sid, nomor, pihak, nilai, klien, kepala_admin, data):
    r = await klien.get(f"/api/pdf/documents/{jenis}", headers=kepala_admin, params={"limit": 100})
    assert r.status_code == 200, r.text
    isi = r.json()
    baris = next(x for x in isi["documents"] if x["source_id"] == sid)
    assert baris["number"] == nomor and baris["party"] == pihak, baris
    if nilai is not None:
        assert baris["amount"] == nilai, baris
