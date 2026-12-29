"""G7-T — tahan mati di tengah transaksi: niat ditulis dulu, langkahnya bisa diulang, dan yang terhenti dilanjutkan.

MongoDB satu simpul tanpa transaksi: satu perbuatan menulis banyak dokumen, dan proses bisa mati di antaranya (server
dinyalakan ulang, listrik padam). Dua bentuk niat, dua-duanya dilanjutkan oleh `sapu()` (saat menyala dan berkala) atau
lewat tombol Lanjutkan:

1. Perbuatan pada dokumen yang SUDAH ada (kirim, terima, tutup kedatangan, makloon) — niatnya di `saga_lock` dokumen itu
   (`atomic_claim.claim(..., niat=…)`); aksi yang bisa dilanjutkan ada di `PELANJUT_KUNCI`.
2. Perbuatan yang MELAHIRKAN dokumen (kwitansi, pesanan) — belum ada dokumen untuk dikunci, jadi niatnya satu baris di
   koleksi `niat_transaksi`; pelanjutnya ada di `PELANJUT_NIAT`. Baris ini juga menyimpan kunci kirim ulang: permintaan
   yang sama sesudah proses mati meneruskan dokumen pertama, bukan membuat dokumen kedua.

Pelanjut menjalankan perbuatan yang sama dari awal; tiap langkahnya harus aman diulang (id tetap, `$setOnInsert`, tulisan
bersyarat). Proses yang masih berjalan tidak disentuh: umur di bawah `BASI_MENIT` dianggap hidup, dan yang hidup lebih
lama dari itu memperpanjang umurnya sendiri. Proses beku yang bangun sesudah diteruskan berhenti menulis
(`services/pegangan`).
"""
from __future__ import annotations

import hashlib
import json
import logging
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from importlib import import_module
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, now_iso
from db import db
from idempotency import PUTUS_MENIT
from services import pegangan, saldo_tertinggal

logger = logging.getLogger(__name__)
COLL = "niat_transaksi"
#: Permintaan web selesai jauh sebelum ini; yang lebih tua berarti prosesnya sudah tidak ada. Batas teknis, sama dengan
#: kunci kirim ulang.
BASI_MENIT = PUTUS_MENIT
#: Batas yang lebih pendek bila orangnya sendiri sudah mengirim ulang. Tetap di atas `pegangan.BATAS`: proses beku yang
#: bangun lebih cepat dari ini belum bertanya apakah pegangannya masih miliknya.
PAKSA_MENIT = 3
#: Yang lebih tua dari ini tidak dilanjutkan otomatis (keadaannya mungkin sudah dibereskan orang): tetap tampil di layar.
OTOMATIS_HARI = 7

#: aksi `saga_lock` → pelanjut `(dokumen, aktor)`.
PELANJUT_KUNCI: Dict[str, str] = {
    "batal_uang": "services.pembatalan:lanjutkan",   # PP-41 — semua pembatalan uang dari dokumennya
    "pd_kembali_utuh": "services.cash_advance_service:lanjutkan_kembali_utuh",   # PP-41
    "pelunasan_kurang_kas": "services.cash_count_service:lanjutkan_pelunasan",   # PP-41
    "dispatch": "services.shipment_service:lanjutkan_kirim",   # UANG-06
    "inbound_complete": "services.inbound_complete_service:lanjutkan_terima",   # UANG-05
    "grn_close": "services.goods_receipt_close_service:lanjutkan_tutup",   # KB-04
    "mko_issue_step": "services.makloon_order_service:lanjutkan_kirim_bahan",   # KB-06
    "makloon_receive_step": "services.makloon_order_service:lanjutkan_terima_hasil",   # KB-06
    "makloon_record_service": "services.makloon_order_service:lanjutkan_catat_jasa",   # KB-06
    "mko_setujui": "services.makloon_persetujuan:lanjutkan_setujui",   # G1-H, order makloon yang disetujui (PO bahan, cadangan)
    "mko_po_bahan": "services.makloon_po_bahan:lanjutkan",   # T-26, order Beli + Proses yang tersimpan sebelum PO bahannya jadi
    "rnd_catalog_approve": "services.rnd_spec_service:lanjutkan_acc",   # T-31, barang lahir → status → sample pemenangnya terikat
    "sample_decide": "services.rnd_sample_service:lanjutkan_putusan",   # T-31, pemenang yang sekaligus meng-ACC spesifikasinya
    "mko_claim_approve": "services.makloon_claim_service:lanjutkan_setuju",   # G2-C, tagihan dipotong sebelum ordernya tersimpan
    "order_cancel": "services.so_cancel_service:lanjutkan_batal",   # SKM-01
    "rencana_ubah": "services.rencana_ubah:lanjutkan",   # G4-A
    "cancel_request_submit": "services.so_cancel_service:lepas_pengajuan",
    "amendment_apply": "services.amendment_service:lanjutkan_penerapan",   # G6-B, dari putusan sampai turunannya
    **{a: "services.amendment_service:lanjutkan_lewat_pesanan"   # G6-B, kunci pesanan milik penerapan yang sama
       for a in ("so_override", "so_amendment")},
    "so_line_cancel": "services.so_line_cancel_service:lanjutkan_batal_baris",   # G6-B
    "so_line_reallocate": "services.so_override_service:lanjutkan_ganti_roll",   # G6-B, roll semula dipegang lagi
    "so_rolls_release_partial": "services.lepas_reservasi:lanjutkan",   # G5-B
    "release_reservation": "services.lepas_reservasi:lanjutkan_lepas_semua",   # G7-T2, kembali ke draf
    "reservation_expire": "services.inventory_service:lanjutkan_kedaluwarsa",   # G7-T2
    "outbound_tasks_from_order": "services.fulfillment_status:lanjutkan_tugas",   # G7-T2
    "order_confirm": "services.so_lifecycle_service:lanjutkan_lepas",   # P2-B, statusnya beserta semua tugas ambilnya
    "sample_cut": "services.sample_sale_service:lanjutkan_potong",   # G7-T2
    "complete": "services.production_service:lanjutkan_selesai",   # G7-T2, hasil produksi
    "initial_registration_approve": "services.initial_registration_approve:lanjutkan",   # G7-T2
    "order_close_remaining": "services.so_close_remaining_service:lanjutkan",   # G7-T2, kunci pesanan dan tugas gudangnya
    "outbound_escalation_resolve": "services.kendala_ambil:lanjutkan",   # G6-B, putusan barang kurang di gudang
    "roll_ditolak": "services.roll_ditolak_pesanan:lanjutkan",   # G3-C, roll pesanan yang ditahan diganti
    "backorder_fill": "services.backorder_service:lanjutkan_isi",   # G5-B, roll dipegang sebelum pesanannya tersimpan
    "qc_decision": "services.qc_service:lanjutkan_qc",   # KB-12
    "transfer_approve": "routers.transfers:lanjutkan_setujui",   # KB-05
    **{a: "routers.transfers:lanjutkan_pindahan" for a in ("transfer_reject", "transfer_status", "transfer_cancel")},   # G7-T2
    "transfer_return": "services.transfer_receipt_service:lanjutkan_kembali",   # PINDAH-1, roll yang tidak tiba kembali ke gudang asal
    **{a: "services.putaway_order_service:lanjutkan"   # G7-T2, perintah putaway: kirim, tiba, pengecualian
       for a in ("putaway_dispatch", "putaway_confirm_arrival", "putaway_resolve_exception")},
    **{a: "services.putaway_arrival_service:lanjutkan" for a in ("putaway_arrival_trip", "putaway_close_remaining")},
    "putaway_publish": "services.putaway_draft_service:lanjutkan_terbit",
    **{a: "services.purchase_return_service:lanjutkan" for a in (   # G7-T2, retur beli
        "purchase_return_finalize_stock", "purchase_return_ship_to_supplier", "purchase_return_partial_goods_back",
        "purchase_return_goods_back", "purchase_return_reverse", "purchase_return_approve_rma", "purchase_return_cancel_rma",
        "purchase_return_reject",   # P2-A
        "purchase_return_ajukan")},   # PP-06, rollnya dipegang sejak diajukan
    "purchase_return_po": "services.purchase_return_service:lanjutkan_dari_po",   # PP-12, kunci PO selama returnya dibukukan atau dibatalkan
    "sales_return_create_purchase_return": "services.purchase_return_service:lanjutkan_dari_retur_jual",
    **{a: "services.return_manifest_service:lanjutkan" for a in (   # G7-T2, kiriman retur
        "return_manifest_rolls", "return_manifest_roll_remove", "return_manifest_cancel", "return_manifest_dispatch",
        "return_manifest_receive", "return_manifest_cost")},
    "return_supplier_claim_forward": "services.return_supplier_claim_service:lanjutkan",
    "cycle_count_approve": "routers.cycle_count:lanjutkan_opname",   # G3-A — opname per barang
    "cycle_count_roll_finalize": "routers.cycle_count:lanjutkan_opname",   # G3-A — opname per roll
    "cash_advance_disburse": "services.cash_advance_service:lanjutkan_cair",
    "reimburse_pay": "services.cash_advance_service:lanjutkan_reimburse",   # GJ-07
    "pr_realize_to_po": "services.pr_sourcing_service:lanjutkan_realisasi",   # KB-11
    "pr_realize_to_makloon": "services.pr_sourcing_service:lanjutkan_realisasi_makloon",
    "pr_sesuaikan_realisasi": "services.pr_sourcing_service:lanjutkan_penyesuaian",
    "pr_pisah_baris": "services.pr_pisah_service:lanjutkan",   # G1-H
    "rfq_award": "services.rfq_service:lanjutkan_award",   # G7-T3, kunci RFQ dan kunci PR asalnya
    "po_penolakan": "services.po_penolakan:teruskan",   # G7-T3, akibat menolak PO (tiga hasil)
    **{a: "routers.purchase_orders_extra:lanjutkan_akibat" for a in ("po_tutup_kurang", "po_batal")},   # G7-T3
    "mko_batal": "services.makloon_order_service:lanjutkan_batal",   # G7-T3, cadangan bahan, PR, dan janjinya ikut
    "return_material": "services.makloon_order_service:lanjutkan_bahan_kembali",   # G7-T3
    "material_loss": "services.makloon_loss_service:lanjutkan",   # G7-T3, susut bahan di mitra
    "supplier_prepayment_pay": "services.supplier_prepayment_service:lanjutkan",   # KB-08
    "supplier_prepayment_return": "services.supplier_prepayment_service:lanjutkan",   # KB-08
    "supplier_prepayment_forfeit": "services.supplier_prepayment_service:lanjutkan",   # KB-08
    # ── G7-T3 ── rekening dan jurnal saldo awalnya, bayar hutang dan pembatalannya, faktur masukan, biaya masuk
    "saldo_awal_rekening": "services.bank_service:lanjutkan_saldo_awal",
    **{a: "services.ap_payment_service:lanjutkan_kunci" for a in ("ap_pay_vendor_bill", "ap_pay_contra_bon")},
    "potong_uang_muka_faktur": "services.ap_payment_service:lanjutkan_potong_faktur",
    **{a: "services.bill_payment_void_service:lanjutkan" for a in ("vendor_bill_payment_void", "uang_muka_potongan_batal")},
    "contra_bon_payment_void": "services.contra_bon_service:lanjutkan_batal_bayar",
    "contra_bon_potongan_tarik": "services.contra_bon_service:lanjutkan_tarik_potongan",   # PP-13
    "vendor_bill_cancel": "routers.vendor_bills:lanjutkan_batal",
    "vendor_bill_buat_kirim": "routers.vendor_bills:lanjutkan_buat",   # PP-12, tersimpan sebagai draf sebelum menjadi hutang
    "input_tax_record": "routers.input_tax:lanjutkan_catat",
    "input_tax_cancel": "routers.input_tax:lanjutkan_batal",
    "landed_cost_approve": "routers.landed_cost:lanjutkan_setujui",
    "landed_cost_pay": "routers.landed_cost:lanjutkan_bayar",
    "cash_deposit_receive": "services.cash_holding_service:lanjutkan_terima",
    **{f"fund_transfer_{a}": "services.fund_transfer_service:lanjutkan" for a in ("issue", "receive", "cancel")},
    **{f"cash_count_{a}": "services.cash_count_service:lanjutkan" for a in ("approve", "cancel")},
    "cash_out_request_issue": "services.cash_out_request_service:lanjutkan_setujui",
    **{f"petty_expense_{a}": "services.petty_expense_service:lanjutkan" for a in ("catat", "setujui")},
    **{f"reimbursement_{a}": "services.reimbursement_service:lanjutkan" for a in ("bayar", "anulir", "pembalik")},
    "mkt_cost_void": "services.marketing_cost_service:lanjutkan_batal",
    **{f"closing_{a}": "services.closing_service:lanjutkan" for a in ("reopen", "reclose")},
    **{f"penalty_{a}": "services.penalty_service:lanjutkan" for a in ("issue", "waive", "adjust")},
    **{a: "services.bank_recon_service:lanjutkan_titipan" for a in ("to_holding", "allocate_holding", "cancel_holding")},
    "variance_decide": "services.payment_variance_service:lanjutkan_keputusan",   # UANG-07, bagian selisih bayar
    "variance_reverse": "services.payment_variance_service:lanjutkan_batal_keputusan",   # UANG-07, bagian batal kwitansi
    "ar_receipt_void": "services.ar_receipt_service:lanjutkan_batal_kwitansi",   # UANG-07
    **{f"interco_loan_{a}": "services.interco_loan_service:lanjutkan" for a in ("disburse", "repay", "cancel")},   # G2-C
    **{f"interco_{a}": "services.interco_service:lanjutkan_pasangan"   # KB-09, kunci pasangan transaksi antar-PT
       for a in ("confirm", "repost", "cancel", "cancel_repost", "ship", "receive", "invoice", "warehouse_task")},
    "internal_request_convert": "services.internal_request_service:lanjutkan_konversi",   # permintaan antar-PT yang transaksinya sudah lahir
    "interco_return_approve": "services.interco_return_service:lanjutkan_kunci_retur",   # KB-09
    "interco_return_repost": "services.interco_return_service:lanjutkan_kunci_retur",
    **{f"interco_return_{a}": "services.interco_return_service:lanjutkan_kunci_retur"   # P1-A
       for a in ("ganti_roll", "batal_setuju", "tahan_lagi")},
    **{a: "services.return_roll_settlement_service:lanjutkan"   # G6-C, uang retur per roll (sama dengan "Lengkapi")
       for a in ("sales_return_roll_settle", "sales_return_roll_settle_complete")},
    "sales_return_settle": "services.return_service:lanjutkan_selesai",   # G6-C, retur gaya lama
    "sales_return_replacement_order": "services.return_replacement_service:lanjutkan",   # G6-C, pesanan pengganti
    "sales_return_reverse": "services.return_service:lanjutkan_balik",   # G6-C, pembalikan uang retur
    "sales_return_roll_reverse": "services.return_service:lanjutkan_balik",
    **{a: "services.return_cutloss_split_service:lanjutkan"   # G7-T2, pecah roll cacat dan surat jalan potongan baiknya
       for a in ("sales_return_cutloss_split", "sales_return_cutloss_sj")},
    "sales_return_quarantine_release": "services.return_service:lanjutkan_lepas_karantina",   # G7-T2
    "sales_return_reverse_writeoff": "services.return_service:lanjutkan_batal_buang",   # G7-T2
    "transfer_ownership": "services.return_service:lanjutkan_pindah_pt",   # G7-T2
    "sales_return_qc2_fate": "services.return_qc2_nasib:lanjutkan",   # G7-T2
    "sales_return_qc2_lost": "services.return_qc2_transit:lanjutkan_hilang",   # G7-T2
    "sales_return_qc2_found": "services.return_qc2_transit:lanjutkan_ketemu",   # P2-C
    "return_back_shipment": "services.return_roll_settlement_service:lanjutkan_kirim_balik",   # G7-T2
    "store_credit_return_reverse": "services.store_credit_service:lepas_terbitan",
    "lot_pindah_roll": "services.lot_service:lanjutkan_pindah",   # PP-06, pisahkan, gabungkan, dan tautkan roll ke lot
    "repair_receive": "services.repair_order_service:lanjutkan",   # G7-T3 bagian kedua
    "repair_bill_create": "services.repair_tagihan_service:lanjutkan",   # P1-A
    "special_order_create_sku": "services.special_order_service:lanjutkan_sku",
    "special_order_convert_to_so": "services.special_order_service:lanjutkan_jadi_pesanan",
    "putus_rekening": "services.bank_account_change_service:lanjutkan",
    "makloon_kiriman": "services.makloon_kiriman_service:lanjutkan_kiriman",   # KB-06, lewat kedatangannya
    **{a: "services.varian_pemasok_migrasi:lanjutkan" for a in ("pindah_pemasok_varian", "pindah_pemasok_varian_balik")},   # VP-2
}
#: G7-T2 — kunci yang melepasnya merusak data begitu langkah tertentu tertulis: pemeriksanya mengembalikan sebabnya (kosong =
#: boleh dilepas). Hanya untuk aksi yang punya pelanjut.
TAHAN_LEPAS: Dict[str, str] = {"order_close_remaining": "services.so_close_remaining_service:alasan_jangan_lepas",
                               "pindah_pemasok_varian": "services.varian_pemasok_migrasi:alasan_jangan_lepas",   # VP-2, artikel setengah dipindahkan
                               "pindah_pemasok_varian_balik": "services.varian_pemasok_migrasi:alasan_jangan_lepas"}
#: G7-T3 — kunci tanpa niat yang cukup DILEPAS bila prosesnya mati. Syaratnya salah satu: hanya ada satu tulisan akhir yang
#: sekaligus melepas kuncinya, jadi yang tertinggal berarti belum ada yang berubah; atau sisanya sudah dituntaskan pintu lain
#: (disebut di sini) yang selama ini justru tertahan kunci ini. Aksi yang memindahkan uang atau barang tidak boleh di sini.
LEPAS_OTOMATIS: Dict[str, str] = {
    "mko_cancel": "statusnya belum tertulis; sesudah tertulis kuncinya `mko_batal`",
    "mko_claim_qc": "satu tulisan akhir",
    "mko_claim_propose": "satu tulisan akhir",
    "sample_kontrak": "kontrak yang sudah tertulis dipakai lagi saat tombolnya ditekan ulang",
    "mko_claim_reject": "satu tulisan akhir",
    "lock_price": "satu tulisan akhir; harga ke barangnya disamakan penyapu berkala",
    "vendor_bill_create": "draf yang sudah tersimpan atau belum lahir; yang langsung dikirim: `vendor_bill_buat_kirim`",
    "vendor_bill_submit": "status tagihan berpindah sekali",
    "vendor_bill_cancel_po": "pembatalannya diteruskan kunci tagihannya sendiri (`vendor_bill_cancel`)",
    "contra_bon_deduction": "potongannya tercatat sekali di kontrabon",
    "reimbursement_ajukan": "satu tulisan akhir",
    "reimbursement_setujui": "jurnalnya diteruskan dari Posting Gagal",
    "reimbursement_jurnal": "jurnalnya diteruskan dari Posting Gagal",
    "reimbursement_ke_gaji": "Setujui lagi mengirim ulang",
    "cash_out_request_reject": "satu tulisan akhir",
    "cash_out_request_cancel": "satu tulisan akhir",
    "cash_count_reject": "satu tulisan akhir",
    "case_resolve": "niatnya di kasus, diteruskan dari Posting Gagal",
    "case_intent_cancel": "satu tulisan akhir",
    "catat_mutasi": "dokumennya tertanda di baris mutasi, Catat lagi meneruskan yang sama",
    "cabut_ajuan": "satu tulisan akhir",
    "hr_leave_submit": "pengajuan cutinya sudah tersimpan atau belum lahir",
    "special_order_create_pr": "PR yang sudah lahir tercatat di barangnya",
    "interco_return_decide_rolls": "satu tulisan untuk kedua sisi",
    "interco_return_cancel": "satu tulisan untuk kedua sisi",
    "po_tugas_gudang": "dilengkapi putaran penyapu berikutnya",
    "kontrak_tarik": "PO-nya sudah tersimpan atau belum lahir; sisa kontraknya selalu dihitung dari PO",   # PP-07
    # G7-T2 — gudang dan pesanan
    "cycle_count_complete": "satu tulisan akhir",
    "loading_check_complete": "satu tulisan akhir",
    "verify_complete": "satu tulisan akhir",
    "makloon_loading_complete": "daftar kirimnya sudah tertanda, Selesai lagi menutup sesinya",
    "sales_return_intake_repair": "stoknya diteruskan niat `pindai_retur`",
    "return_manifest_cost_retry": "jurnalnya diteruskan dari Posting Gagal",
    "convert": "kunci lama permintaan antar-PT; yang baru membawa niatnya (`internal_request_convert`)",
    "order_submitted": "satu tulisan akhir",
    "so_approve": "Setujui lagi menuntaskan; pelepasan ke gudang memeriksa ulang",
    "so_approval_decide": "Setujui lagi menuntaskan",
    "so_approval_evidence": "satu tulisan akhir",
    "so_lanjut_harga_normal": "satu tulisan akhir",
    "so_lot_approval": "satu tulisan akhir",
    "so_special_price_request": "satu tulisan akhir",
    "warna_varian_pemasok": "satu tulisan akhir",   # VP-1 — warna baru di artikel
    "so_request_credit_approval": "izin yang sempat lahir tampil di Meja Kredit",
    "sample_approve_payment": "satu tulisan akhir",
    "sample_resubmit_payment": "satu tulisan akhir",
}
#: jenis niat → (sebutan di layar, pelanjut `(niat, aktor)`).
PELANJUT_NIAT: Dict[str, tuple] = {
    "ar_receipt": ("Penerimaan pembayaran", "services.ar_receipt_service:lanjutkan_kwitansi"),   # UANG-07
    "sales_order": ("Pesanan", "services.sales_order_niat:lanjutkan_pesanan"),   # UANG-08
    "terbit_sj": ("Surat jalan", "services.terbit_sj:lanjutkan"),   # G4-A
    "batal_sj": ("Pembatalan surat jalan", "services.batal_sj:lanjutkan"),   # G4-A
    "bagi_pending": ("Pembagian barang ke pesanan yang menunggu", "services.pembagian:lanjutkan"),   # G5-B
    "pindai_retur": ("Pindai barang retur", "services.return_journey_service:lanjutkan_pindai"),   # G6-C, stoknya menyusul
    "tolak_retur": ("Penolakan retur", "services.return_intake_service:lanjutkan_tolak"),   # G6-C, karantinanya menyusul
    "tagih_ongkir": ("Tagihan ongkir", "services.ongkir_nota:lanjutkan_tagih"),   # G4-A
    "batal_tagih_ongkir": ("Pembatalan tagihan ongkir", "services.ongkir_nota:lanjutkan_batal"),   # G4-A
    "ongkir_retur": ("Ongkir retur", "services.ongkir_retur_niat:lanjutkan"),   # G4-B
    "buat_pindah": ("Pembuatan pindah gudang", "services.pindah_gudang:lanjutkan_buat"),   # PINDAH-1, rollnya ditahan sebelum dokumennya lahir
    "lepas_tertahan": ("Melepas roll yang tertahan", "services.pindah_gudang:lanjutkan_lepas"),
    "terima_pindah": ("Penerimaan pindah gudang", "services.transfer_receipt_service:lanjutkan_terima"),   # P2-B
    "bawa_transit": ("Barang dibawa ke Transit", "services.bawa_transit:lanjutkan"),   # ALUR-KIRIM
    "kembali_bawaan": ("Barang kembali ke gudang asal", "services.bawa_transit:lanjutkan_kembali"),   # ALUR-KIRIM
    "rencana_pemenuhan": ("Rencana pemenuhan pesanan", "services.fulfillment_plan_service:lanjutkan"),   # transaksi antar-PT dan PR lahir sebelum tercatat
    "jemput_retur": ("Perjalanan barang retur", "services.jemput_niat:lanjutkan"),   # G4-B
    "turun_bs": ("Turunkan ke BS", "services.bs_regrade:lanjutkan"),   # PP-06, nilainya turun sebelum karungnya jadi
}

#: jenis niat → pembatalnya `(niat, aktor)`, untuk jenis yang bisa dibatalkan sebelum tuntas.
PEMBATAL_NIAT: Dict[str, str] = {"ar_receipt": "services.ar_receipt_service:batalkan_kwitansi_terhenti",
                                 "rencana_pemenuhan": "services.fulfillment_plan_service:batalkan",
                                 "buat_pindah": "services.pindah_gudang:batalkan_buat"}
#: Kalimat konfirmasinya di Posting Gagal, bila akibatnya bukan "yang sempat tercatat dibatalkan".
PESAN_BATAL: Dict[str, str] = {"rencana_pemenuhan": (
    "Rencana pemenuhan pesanan ini tidak diteruskan. Transaksi antar-PT atau permintaan beli yang sudah jadi tetap ada dan dicatat di pesanannya. "
    "Yang belum jadi tidak dibuat, dan kekurangannya bisa diputuskan lagi di Meja Admin Sales."),
    "buat_pindah": "Pindah gudang ini tidak dibuat. Roll yang sempat ditahan untuknya dilepas lagi di gudang asalnya."}

#: Kunci kirim ulang permintaan yang sedang berjalan: `{kunci, ke}` (diisi `idempotency.IdempotencyMiddleware`).
KUNCI_KIRIM: ContextVar[Optional[Dict[str, Any]]] = ContextVar("kunci_kirim", default=None)

SISTEM = {"id": "system", "name": "System", "role": "system"}


def pelaku(actor: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Pelaku yang disimpan bersama niatnya: kelanjutannya dinilai dan dicatat atas nama orang yang memulainya."""
    return {k: (actor or {}).get(k) for k in ("id", "name", "role", "email") if (actor or {}).get(k)}


def batas_basi(menit: int = BASI_MENIT) -> str:
    """Waktu ISO (UTC) sebelum yang dianggap terhenti; sebanding dengan `core_utils.now_iso()`."""
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


def _fungsi(alamat: str) -> Callable[..., Any]:
    modul, nama = alamat.split(":")
    return getattr(import_module(modul), nama)


# ── Bentuk 2: niat dokumen yang baru lahir ───────────────────────────────────────────────────────────────────────────
def kunci_niat(jenis: str, penanda: Any) -> str:
    """Kunci satu dokumen di permintaan ini; "" bila permintaannya tanpa kunci kirim ulang. Satu permintaan bisa
    melahirkan beberapa dokumen sejenis, jadi isinya (`penanda`) dan urutannya ikut. Panggil sekali per dokumen."""
    k = KUNCI_KIRIM.get()
    if not k:
        return ""
    sidik = hashlib.sha256(json.dumps(penanda, sort_keys=True, default=str).encode()).hexdigest()[:16]
    ke = k["ke"][(jenis, sidik)] = k["ke"].get((jenis, sidik), 0) + 1
    return f"{k['kunci']}|{sidik}|{ke}"


async def kiriman_ulang(jenis: str, kunci: str) -> Optional[Dict[str, Any]]:
    """Niat dari permintaan yang SAMA (`kunci_niat` sama) yang tidak dibatalkan, bila ada."""
    if not kunci:
        return None
    return await db[COLL].find_one({"kunci": kunci, "jenis": jenis, "gl_status": {"$ne": "not_required"}}, {"_id": 0},
                                   sort=[("created_at", -1)])


async def mulai(jenis: str, doc_id: str, *, entity_id: str, isi: Dict[str, Any], actor: Dict[str, Any],
                number: str = "", amount: float = 0.0, kunci: str = "") -> Dict[str, Any]:
    """Tulis niat SEBELUM efek pertama. `gl_status`: pending → posted (tuntas) | failed (gagal, menunggu) |
    not_required (dibatalkan tanpa sisa) — nama yang sama dengan dokumen lain supaya terbaca panel Posting Gagal."""
    n = {"id": new_id("niat"), "jenis": jenis, "label": PELANJUT_NIAT[jenis][0], "doc_id": doc_id, "number": number,
         "entity_id": entity_id, "amount": amount, "isi": isi, "langkah": {}, "kunci": kunci,
         "actor": {k: actor.get(k) for k in ("id", "name", "role") if actor.get(k)}, "gl_status": "pending",
         "gl_error": "", "created_at": now_iso(), "updated_at": now_iso()}
    await db[COLL].insert_one(dict(n))
    pegangan.pegang_niat(COLL, n)
    return n


def _milik(niat: Dict[str, Any]) -> Dict[str, Any]:
    """Hanya percobaan ini: proses yang ternyata masih hidup sesudah niatnya diteruskan proses lain tidak ikut menulis."""
    return {"id": niat["id"], "percobaan": niat.get("percobaan")}


async def catat(niat: Dict[str, Any], **langkah: Any) -> None:
    """Catat langkah yang sudah jalan (dibaca pelanjut dan layar). 409 bila niatnya sudah diteruskan proses lain."""
    niat.setdefault("langkah", {}).update(langkah)
    res = await db[COLL].update_one(_milik(niat), {"$set": {
        **{f"langkah.{k}": v for k, v in langkah.items()}, "updated_at": now_iso()}})
    if not res.matched_count:
        raise pegangan.terputus()


async def tutup(niat: Dict[str, Any], *, batal: bool = False) -> bool:
    """→ False bila niatnya sudah diteruskan proses lain (yang menutupnya)."""
    res = await db[COLL].update_one(_milik(niat), {"$set": {
        "gl_status": "not_required" if batal else "posted", "gl_error": "", "updated_at": now_iso()}})
    pegangan.lepas(COLL, niat["id"])
    return bool(res.matched_count)


async def gagal(niat: Dict[str, Any], galat: Any) -> None:
    with pegangan.di_luar_pagar():
        res = await db[COLL].update_one({**_milik(niat), "gl_status": "pending"}, {"$set": {   # yang sudah ditutup batal tetap batal
            "gl_status": "failed", "gl_error": str(galat)[:300] or galat.__class__.__name__, "gl_failed_at": now_iso(),
            "updated_at": now_iso()}})
    pegangan.selesai(COLL, niat["id"], bool(res.matched_count))


async def _ambil(niat_id: str, paksa: bool = False, mati: bool = False) -> Dict[str, Any]:
    basi = [{"gl_status": "failed"},
            {"gl_status": "pending", **({} if mati else {"updated_at": {"$lt": batas_basi(PAKSA_MENIT) if paksa else batas_basi()}})}]
    kini = now_iso()
    dulu = await db[COLL].find_one_and_update({"id": niat_id, "$or": basi}, {
        "$set": {"gl_status": "pending", "updated_at": kini}, "$inc": {"percobaan": 1}},
        projection={"_id": 0}, return_document=ReturnDocument.BEFORE)
    if not dulu:
        raise HTTPException(status_code=409, detail="Proses ini masih berjalan atau sudah tuntas. Muat ulang sebentar lagi.")
    n = {**dulu, "gl_status": "pending", "updated_at": kini, "percobaan": int(dulu.get("percobaan") or 0) + 1, "_sejak": dulu.get("updated_at")}
    pegangan.pegang_niat(COLL, n)
    await saldo_tertinggal.cocokkan(n.get("created_at"))
    return n


async def ambil(niat_id: str, *, paksa: bool = False, mati: bool = False) -> Dict[str, Any]:
    """Ambil alih niat yang terhenti tanpa meneruskannya: untuk pintu yang menutupnya sendiri. `mati` = lihat `lanjutkan`."""
    return await _ambil(niat_id, paksa, mati)


async def lanjutkan(niat_id: str, actor: Optional[Dict[str, Any]] = None, *, paksa: bool = False, mati: bool = False) -> Any:
    """Teruskan niat yang terhenti; tepat satu pemanggil. `paksa` = kunci kirim ulangnya sudah dinyatakan terputus: cukup
    tanpa detak selama `PAKSA_MENIT`. `mati` = pemanggil memegang kunci pesanan yang juga wajib dipegang pemilik niat ini, jadi
    pemiliknya pasti sudah mati: umurnya tidak dilihat."""
    from services import uang_dobel
    from services.doc_events import atas_nama
    n = await _ambil(niat_id, paksa, mati)
    try:
        await uang_dobel.periksa_niat(n)
        if n.get("minta_batal") and (actor or SISTEM).get("id") == SISTEM["id"]:   # orangnya menekan Batalkan selagi dokumennya dipakai: itu yang diteruskan
            return await _fungsi(PEMBATAL_NIAT[n["jenis"]])(n, n["minta_batal"])
        if n.get("minta_batal"):                       # orang menekan Lanjutkan sesudahnya: keputusan yang lebih baru
            await db[COLL].update_one(_milik(n), {"$unset": {"minta_batal": ""}})
        with atas_nama(n.get("actor")):
            return await _fungsi(PELANJUT_NIAT[n["jenis"]][1])(n, actor or n.get("actor") or SISTEM)
    except Exception as exc:
        await belum_jadi(n, exc)
        raise


async def belum_jadi(n: Dict[str, Any], exc: Exception) -> None:
    """Kelanjutan atau pembatalan yang belum jadi. Dokumen lain sedang dipakai: bukan ditolak aturan, jadi tetap menunggu dan dicoba lagi penyapu
    (sama dengan `teruskan`); selain itu, juga bila dokumen lain itu terkunci proses yang gagal, tercatat gagal beserta sebabnya.

    Yang menunggu tidak dihitung bergerak: waktunya kembali ke tulisan terakhirnya, jadi barisnya tetap tampil di Posting Gagal beserta sebabnya
    dan batas `OTOMATIS_HARI` penyapu tidak mundur sendiri."""
    from services.atomic_claim import sedang_dipakai
    if sedang_dipakai(exc):
        await _menunggu(n, {"$set": {"gl_error": _pesan(exc)[:300]}})
    else:
        await gagal(n, _pesan(exc))


async def _menunggu(n: Dict[str, Any], isi: Dict[str, Any]) -> None:
    pegangan.lepas(COLL, n["id"])
    with pegangan.di_luar_pagar():
        await db[COLL].update_one({**_milik(n), "gl_status": "pending"}, {**isi, "$set": {**isi.get("$set", {}), "updated_at": n.get("_sejak") or n["created_at"]}})


async def batalkan(niat_id: str, actor: Dict[str, Any]) -> None:
    """Orang memutuskan niat yang terhenti tidak diteruskan (uangnya sudah dicatat lagi): yang sempat tertulis dibatalkan."""
    n = await _ambil(niat_id)
    await db[COLL].update_one(_milik(n), {"$set": {"minta_batal": pelaku(actor)}})
    try:
        await _fungsi(PEMBATAL_NIAT[n["jenis"]])(n, actor)
    except Exception as exc:
        if getattr(exc, "belum_berubah", False):      # pembatalannya ditolak sebelum ada yang ditulis: niatnya menunggu diteruskan seperti semula
            await _menunggu(n, {"$unset": {"minta_batal": ""}})
        else:
            await belum_jadi(n, exc)
        raise


# ── Bentuk 1: niat di kunci dokumen ──────────────────────────────────────────────────────────────────────────────────
def pelanjut_kunci(aksi: Any) -> str:
    return PELANJUT_KUNCI.get(str(aksi or "").split(":")[0], "")


async def alasan_jangan_lepas(collection: str, doc_id: str) -> str:
    """Sebab kunci dokumen ini tidak boleh dilepas orang (`TAHAN_LEPAS`); kosong = boleh. Kunci tanpa niat tidak punya jalan
    lanjut, jadi tetap boleh dilepas."""
    from services.atomic_claim import LOCK
    doc = await db[collection].find_one({"id": doc_id, f"{LOCK}.niat": {"$exists": True}}, {"_id": 0}) or {}
    alamat = TAHAN_LEPAS.get(str((doc.get(LOCK) or {}).get("action") or ""))
    return await _fungsi(alamat)(doc) if alamat else ""


async def lanjutkan_kunci(collection: str, doc_id: str, actor: Optional[Dict[str, Any]] = None) -> Any:
    from services.atomic_claim import LOCK, sedang_dipakai, terhenti
    doc = await db[collection].find_one({"id": doc_id, LOCK: {"$exists": True}}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Tidak ada proses tertahan pada dokumen ini.")
    alamat = pelanjut_kunci(doc[LOCK].get("action"))
    if not alamat:
        raise HTTPException(status_code=409, detail="Proses ini tidak punya jalan lanjut. Periksa efeknya, lalu lepas kuncinya.")
    from services import uang_dobel
    from services.doc_events import atas_nama
    await uang_dobel.periksa_kunci(collection, doc)
    with atas_nama((doc[LOCK].get("niat") or {}).get("pelaku") or doc[LOCK].get("by")):
        try:
            hasil = await _fungsi(alamat)(doc, actor or {**SISTEM, "name": doc[LOCK].get("by") or SISTEM["name"]})
        except HTTPException as exc:
            if sedang_dipakai(exc) and terhenti(doc[LOCK]):   # pelanjutnya terbentur kunci pesanan sebelum mengambil alih: sebabnya terbaca di Kunci Saga
                await db[collection].update_one({"id": doc_id, f"{LOCK}.token": doc[LOCK].get("token"), f"{LOCK}.started_at": doc[LOCK].get("started_at"),
                                                 f"{LOCK}.failed_at": None}, {"$set": {f"{LOCK}.error": _pesan(exc)[:300]}})
            raise
        await _catat_status(collection, doc_id)
    return hasil


async def _catat_status(koleksi: str, doc_id: str) -> None:
    """Prosesnya bisa mati di antara status dan catatan kejadiannya (`doc_events`, G2-B): yang hilang dicatat sekarang."""
    import doc_status_registry as kamus
    from services import doc_events
    if koleksi not in kamus.KOLEKSI:
        return
    try:
        await doc_events.selaraskan(koleksi, doc_id)
    except Exception as exc:  # noqa: BLE001 — catatan kejadian tidak boleh menggagalkan kelanjutannya
        logger.warning("[niat] kejadian %s %s belum tercatat: %s", koleksi, doc_id, exc)


async def ambil_kunci(collection: str, doc: Dict[str, Any], aksi: str) -> Dict[str, Any]:
    """Untuk pelanjut: ambil alih kunci terhenti `aksi`; kalah (masih berjalan / sudah tuntas) → 409."""
    from services.atomic_claim import ambil_alih
    lk = await ambil_alih(collection, doc["id"], aksi)
    if not lk:
        raise HTTPException(status_code=409, detail="Proses ini masih berjalan atau sudah tuntas. Muat ulang sebentar lagi.")
    return lk


async def teruskan(collection: str, doc: Dict[str, Any], aksi: str,
                   kerja: Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[Any]]) -> Any:
    """G7-T3 — bentuk pelanjut yang paling umum: pintu aslinya dijalankan lagi dari awal dengan isian dan pelaku yang tersimpan,
    di bawah kunci yang sama. `kerja(dokumen, niat)`; tiap langkah pintu itu harus aman diulang. Ditolak aturan → kuncinya
    tetap terpasang beserta sebabnya dan menunggu orang."""
    from services import atomic_claim as saga
    lk = await ambil_kunci(collection, doc, aksi)
    token = lk[saga.LOCK]["token"]
    try:
        with saga.meneruskan(collection, lk, aksi):
            hasil = await kerja(lk, lk[saga.LOCK]["niat"])
    except Exception as exc:
        if getattr(exc, "belum_berubah", False):   # G7-T2 — belum ada yang tertulis: tidak ada yang perlu diteruskan
            await saga.release(collection, lk["id"], token)
        elif saga.sedang_dipakai(exc):   # dokumen lain sedang dipakai: bukan ditolak aturan, dicoba lagi putaran berikutnya
            await saga.menunggu_lagi(collection, lk, _pesan(exc))
            raise
        else:
            await saga.mark_failed(collection, lk["id"], _pesan(exc), token)
        if isinstance(exc, ValueError) and not isinstance(exc, HTTPException):   # galat bisnis layanan: kalimatnya untuk layar
            raise HTTPException(status_code=409, detail=_pesan(exc)) from exc
        raise
    await saga.release(collection, lk["id"], token)   # sudah tuntas sebelum mati, tinggal kuncinya
    return hasil


def belum_berubah(exc: Exception) -> Exception:
    """G7-T2 — tandai galat yang datang sebelum ada satu pun tulisan: kuncinya dilepas, dokumennya utuh, orangnya bisa mencoba lagi."""
    exc.belum_berubah = True   # type: ignore[attr-defined]
    return exc


async def jalankan(collection: str, doc: Dict[str, Any], kerja: Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[Any]]) -> Any:
    """G7-T2 — percobaan pertama `kerja` yang sama dengan yang dijalankan `teruskan`, di bawah kunci `doc` (hasil `claim(niat=…)`).
    Tuntas → kunci lepas; gagal sesudah ada yang tertulis → sebabnya tercatat di kuncinya dan bisa diteruskan."""
    from services import atomic_claim as saga
    token = doc[saga.LOCK]["token"]
    try:
        hasil = await kerja(doc, doc[saga.LOCK]["niat"])
    except Exception as exc:
        if getattr(exc, "belum_berubah", False):
            await saga.release(collection, doc["id"], token)
        else:
            await saga.mark_failed(collection, doc["id"], _pesan(exc), token)
        raise
    await saga.release(collection, doc["id"], token)
    return hasil


async def teruskan_rencana(collection: str, doc: Dict[str, Any], aksi: str, kerja: Callable[..., Awaitable[Any]]) -> Any:
    """G7-T3 — pelanjut pintu yang menyimpan rencananya dulu (`atomic_claim.rencanakan`): tanpa rencana belum ada yang berubah,
    jadi kuncinya cukup dilepas; dengan rencana → `kerja(dokumen, rencana, lanjut=True)`."""
    async def jalan(lk: Dict[str, Any], _n: Dict[str, Any]) -> Any:
        rencana = (lk["saga_lock"].get("langkah") or {}).get("rencana")
        return await kerja(lk, rencana, lanjut=True) if rencana else None
    return await teruskan(collection, doc, aksi, jalan)


async def akibat(collection: str, doc: Dict[str, Any], kerja: Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[Any]]) -> bool:
    """G7-T3 — akibat sebuah status yang sudah tertulis BERSAMA kuncinya (`atomic_claim.kunci_baru` di tulisan yang sama):
    `kerja(dokumen, niat)` dijalankan lalu kuncinya lepas. Yang gagal tidak membatalkan statusnya: kuncinya dibiarkan, jadi
    penyapu meneruskannya lewat `teruskan` dengan `kerja` yang sama. → False bila masih ada yang menyusul."""
    from services import atomic_claim as saga
    pegangan.pegang_kunci(collection, doc)   # G7-T — menggantikan kunci aksinya; didetakkan selama akibatnya dikerjakan
    try:
        await kerja(doc, doc[saga.LOCK]["niat"])
    except Exception:  # noqa: BLE001 — keputusannya sudah berlaku; sisanya diteruskan penyapu dan terlihat di Kunci Saga
        logger.exception("[niat] akibat %s pada %s %s menyusul", doc[saga.LOCK]["action"], collection, doc["id"])
        return False
    await saga.release(collection, doc["id"], doc[saga.LOCK]["token"])
    return True


# ── Penyapu: saat menyala dan berkala ────────────────────────────────────────────────────────────────────────────────
def _pesan(exc: Exception) -> str:
    d = getattr(exc, "detail", None)
    d = (d() if callable(d) else d) or str(exc) or exc.__class__.__name__   # beberapa galat layanan punya `detail()`, bukan isian
    return str(d.get("message") if isinstance(d, dict) else d)[:300]


async def sapu() -> Dict[str, Any]:
    """Lanjutkan semua yang terhenti lebih dari `BASI_MENIT` (dan belum lebih tua dari `OTOMATIS_HARI`). Hanya yang
    TERHENTI: yang gagal karena ditolak aturan menunggu orang. Satu kegagalan tidak menghentikan sisanya. Sesudahnya jumlah
    PO yang belum sempat tercatat di PR-nya disamakan."""
    from routers.saga_locks import LOCKED_COLLECTIONS
    from services import posting_registry as reg
    from services import uang_dobel
    from services.atomic_claim import LOCK, lepas_terhenti
    from services.roll_service import lanjutkan_belah
    basi, tua = batas_basi(), batas_basi(OTOMATIS_HARI * 24 * 60)
    jalan: List[tuple] = [("belah_roll", "", lanjutkan_belah)] if await db.inventory_rolls.find_one(
        {"belah_tertunda.at": {"$lt": basi}}, {"_id": 1}) else []
    lepas: List[tuple] = []   # kunci yang tinggal dilepas: didahulukan, karena bisa menahan kelanjutan dokumen lain
    for coll in LOCKED_COLLECTIONS:
        async for d in db[coll].find({f"{LOCK}.started_at": {"$lt": basi, "$gt": tua}, f"{LOCK}.failed_at": None},
                                     {"_id": 0, "id": 1, LOCK: 1}):
            if "niat" in d[LOCK] and pelanjut_kunci(d[LOCK].get("action")):
                jalan.append((coll, d["id"], lambda c=coll, i=d["id"]: lanjutkan_kunci(c, i)))
            elif "niat" not in d[LOCK] and str(d[LOCK].get("action")).split(":")[0] in LEPAS_OTOMATIS:   # `so_approval_decide:<id>`
                lepas.append((coll, d["id"], lambda c=coll, i=d["id"], t=d[LOCK].get("token"): lepas_terhenti(c, i, t)))
    for kind, spec in reg.KINDS.items():
        q = {"$and": [reg.terhenti(kind), reg.sesudah(kind, tua)]}
        async for d in db[spec["collection"]].find(q, {"_id": 0}).limit(200):
            if await uang_dobel.niat_induk(kind, d):   # dituntaskan bersama kwitansinya, di jenis `niat_transaksi`
                continue
            for baris in reg.rows_of(kind, d):
                if baris.get("terhenti"):
                    jalan.append((kind, baris["id"], lambda s=spec, x=d, b=baris["id"]: s["retry"]({**x, "_baris": b}, SISTEM)))
    beres, sisa = 0, []
    jalan = lepas + jalan
    for jenis, ref, kerja in jalan:
        try:
            with pegangan.lingkup():
                await kerja()
            beres += 1
        except HTTPException as exc:
            if exc.status_code == 404:   # sudah dituntaskan pelanjut lain di putaran yang sama
                beres += 1
                continue
            sisa.append({"jenis": jenis, "id": ref, "galat": _pesan(exc)})
        except Exception as exc:  # noqa: BLE001 — tetap tampil di layar untuk dilanjutkan orang
            sisa.append({"jenis": jenis, "id": ref, "galat": _pesan(exc)})
            logger.warning("[niat] %s %s belum bisa dilanjutkan: %s", jenis, ref, _pesan(exc))
    from routers.purchase_orders import sapu_tugas_po
    from services.ap_payment_service import sapu_putusan_selisih
    from services.closing_service import sapu_terputus
    from services.interco_return_roll_service import sapu_tugas_gugur
    from services.makloon_ap_service import sapu_cocok_faktur
    from services.pr_sourcing_service import sapu_realisasi
    from services.so_cancel_service import sapu_putusan
    from services.special_order_beli import sapu_tautan
    from services.special_order_phase2 import sapu_harga
    from services.syarat_kirim import sapu as sapu_syarat
    from services.bs_penghapusan import sapu as sapu_hapus_bs
    from services.inspection_service import sapu_tahan
    gagal_qc, hapus_bs = await sapu_tahan(tua, basi), await sapu_hapus_bs(tua, basi)
    return {"ditemukan": len(jalan), "beres": beres, "sisa": sisa, "realisasi_disamakan": await sapu_realisasi(tua),   # G6-A
            "pesanan_khusus_disamakan": await sapu_tautan(tua), "harga_khusus_diteruskan": await sapu_harga(tua),
            "tugas_po_dilengkapi": await sapu_tugas_po(tua, basi),
            "faktur_jasa_dituntaskan": await sapu_cocok_faktur(tua, basi), "tutup_buku_dibereskan": await sapu_terputus(basi),   # G7-T3
            "putusan_batal_dicatat": await sapu_putusan(tua, basi),   # G7-T2
            "selisih_bayar_diputus": await sapu_putusan_selisih(tua, basi),   # PP-13
            "retur_antar_pt_ditahan_lagi": await sapu_tugas_gugur(tua, basi),   # P1-A
            "gagal_qc_ditahan": gagal_qc, "hapus_bs_dituntaskan": hapus_bs,   # PP-06
            "tugas_gudang_diturunkan": await sapu_syarat(),   # C5
            "saldo_dihitung_ulang": await saldo_tertinggal.sapu()}   # PP-06 — terakhir: juga sesudah semua kelanjutan di atas
