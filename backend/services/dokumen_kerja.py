"""Pagar dokumen untuk Kotak Kerja (G8-B): bolehkah ORANG INI membuka dokumen ini?

SATU ATURAN: boleh membaca obrolan, menerima tugas, atau disebut tentang sebuah dokumen = boleh membuka dokumennya lewat pintu
dokumen itu sendiri. `PINTU` mencatat izin pintunya per jenis; `_syarat_khusus` mencatat syarat lain yang diperiksa pintunya
(lini, lokasi kerja, tahap retur, …). Jenis yang tidak tercatat di sini TERTUTUP: jenis dokumen baru didaftarkan dulu
(`tests_mem/test_GB_G8B_pintu.py` menyapu semua jenis dan peran, dan membandingkannya dengan pintu dokumennya).

Pintu permintaan (`routers/kerja._ruang`) menambah pagar PT dan pemilik untuk sesi yang sedang berjalan; `boleh_lihat` menjawab
juga untuk akun LAIN (penerima tugas, yang disebut).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import doc_status_registry as kamus
from db import db

#: Jenis di luar Jejak Dokumen: linimasanya memakai izin modulnya (jenis lain `document.view`).
IZIN_JENIS: Dict[str, Tuple[str, str]] = {
    "logistics_delivery": ("logistics", "view"), "visit_plan": ("customer", "view"), "visit": ("customer", "view"),
    "lead": ("customer", "view")}
#: Bukan jenis dokumen berstatus, tetapi tugas menagih bertaut ke tokonya.
PELANGGAN = "customer"

#: Jenis dokumen → (izin pintunya, dipisah "|" = salah satu cukup; alamat pintunya). Alamat tanpa `{id}` = dokumennya dibaca
#: dari daftar itu; kosong = dokumennya hanya tampil di dalam dokumen lain.
PINTU: Dict[str, Tuple[str, str]] = {
    # penjualan
    "sales_order": ("order.view", "/api/sales-orders/{id}"), "special_order": ("order.view", "/api/special-orders/{id}"),
    "sales_return": ("sales_return.view|wms.scan|qc.inspect", "/api/sales-returns/{id}"),
    "credit_note": ("sales_return.view", "/api/credit-notes/{id}"),
    "doc_amendment": ("finance_amendment.propose|finance_amendment.approve|order.override|order.approve_price_edit",
                      "/api/amendments/{id}"),
    "internal_request": ("internal_request.view", "/api/internal-requests/{id}"),
    "lead": ("customer.view", "/api/crm/leads/{id}"), "visit": ("customer.view", "/api/sales-visits/{id}"),
    "visit_plan": ("customer.view", "/api/visit-plans"), PELANGGAN: ("customer.view", ""),
    # gudang dan pengiriman
    "grn": ("wms.view", "/api/wms/tasks"), "picking_task": ("wms.view", "/api/wms/tasks"),
    "shipment": ("wms.view", "/api/shipments/{id}/surat-jalan"),
    "logistics_delivery": ("logistics.view", "/api/logistics/deliveries/{id}"),
    "warehouse_transfer": ("transfer.view", "/api/transfers/{id}"), "goods_receipt": ("goods_receipt.view", "/api/goods-receipts/{id}"),
    "manual_receipt": ("inventory.view", "/api/inventory/manual-receipts/{id}"),
    "manual_issue": ("inventory.view", "/api/inventory/manual-issues/{id}"), "roll_correction": ("inventory.view", ""),
    "cycle_count": ("inventory.cycle_count", "/api/cycle-count/sessions/{id}"),
    "inspection": ("inspection.view|md_quality.view|qc.view", "/api/inspections/{id}"),
    "repair_order": ("repair_order.view", "/api/repair-orders/{id}"), "bs_penghapusan": ("bs.view", "/api/bs/penghapusan/{id}"),
    # pembelian, produksi, desain
    "purchase_requisition": ("purchase_requisition.view", "/api/purchase-requisitions/{id}"),
    "purchase_order": ("purchase_order.view", "/api/purchase-orders/{id}"),
    "purchase_return": ("purchase_return.view", "/api/purchase-returns/{id}"), "rfq": ("rfq.view", "/api/rfqs/{id}"),
    "supplier_contract": ("supplier_contract.view", "/api/supplier-contracts/{id}"),
    "landed_cost": ("landed_cost.view", "/api/landed-costs/{id}"), "makloon_order": ("makloon_order.view", "/api/makloon-orders/{id}"),
    "design_request": ("design_request.view", "/api/design-requests/{id}"), "md_sample": ("rnd.view", "/api/rnd/samples/{id}"),
    "md_spec": ("rnd.view", "/api/rnd/specs/{id}"),
    # keuangan
    "ar_receipt": ("ar_receipt.view", "/api/ar-receipts/{id}"), "tax_invoice": ("tax_invoice.view", "/api/tax-invoices/{id}"),
    "input_tax_invoice": ("input_tax.view", "/api/input-tax-invoices/{id}"),
    "vendor_bill": ("vendor_bill.view|expense_bill.view", "/api/vendor-bills/{id}"), "contra_bon": ("contra_bon.view", "/api/contra-bons/{id}"),
    "payment_plan": ("payment_plan.view", "/api/payment-plans"), "payment_variance": ("payment_variance.view", "/api/payment-variances/{id}"),
    "penalty": ("penalty.view", "/api/penalties/{id}"), "finance_case": ("finance_case.view", "/api/finance-cases/{id}"),
    "cash_advance": ("cash_advance.view", "/api/cash-advances/{id}"),
    "cash_settlement": ("cash_settlement.view", "/api/cash-advance-settlements/{id}"),
    "cash_transaction": ("cash.view", "/api/cash-transactions"), "cash_count": ("cash.view", "/api/cash-counts/{id}"),
    "cash_out_request": ("cash.view", "/api/cash-out-requests/{id}"), "fund_transfer": ("cash.view", "/api/fund-transfers/{id}"),
    "journal_entry": ("accounting.view", "/api/gl/journal/{id}"), "bs_penurunan_nilai": ("accounting.view", ""),
    "fixed_asset": ("fixed_asset.view", "/api/fixed-assets/{id}"), "payroll_run": ("hr.view", "/api/hr/payroll/runs/{id}"),
    # antar PT
    "interco_transaction": ("interco.view", "/api/interco/transactions/{id}"), "interco_return": ("interco.view", "/api/interco/returns/{id}"),
    "interco_loan": ("interco_finance.view", "/api/interco/loans/{id}"),
    "interco_settlement": ("interco_finance.view", "/api/interco/settlements/{id}"),
}
#: Isinya gaji orang: tidak dikirim ke penyedia asisten.
BERISI_GAJI = ("payroll_run",)
#: Jenis yang pintunya memeriksa lini kerja akun.
_BERLINI = ("inspection", "design_request", "md_sample", "md_spec")


def terdaftar(jenis: str) -> bool:
    """Jenis dokumen yang punya obrolan. Toko bukan dokumen: hanya tautan tugas."""
    return jenis in PINTU and jenis != PELANGGAN


def izin(jenis: str) -> List[Tuple[str, str]]:
    """Izin pintu dokumennya (salah satu cukup); jenis tak tercatat = tidak ada yang membukanya."""
    return [tuple(x.split(".", 1)) for x in PINTU[jenis][0].split("|")] if jenis in PINTU else []


def koleksi(jenis: str) -> str:
    if jenis == PELANGGAN:
        return "customers"
    if jenis in kamus.JENIS:
        return kamus.JENIS[jenis]["koleksi"]
    from services.doc_refs_service import DOC_TYPES
    return (DOC_TYPES.get(jenis) or {}).get("collection") or ""


def label(jenis: str) -> str:
    if jenis in kamus.JENIS:
        return kamus.JENIS[jenis]["label"]
    from services.doc_refs_service import DOC_TYPES
    return (DOC_TYPES.get(jenis) or {}).get("label") or "Dokumen"


def nomor(jenis: str, dok: Dict[str, Any]) -> str:
    if jenis in kamus.JENIS:
        return kamus.nomor(jenis, dok)
    return str(dok.get("number") or dok.get("name") or dok.get("id") or "")


async def muat(jenis: str, doc_id: str) -> Optional[Dict[str, Any]]:
    """Dokumennya, atau `None` bila jenisnya tidak dikenal / dokumennya tidak ada."""
    coll = koleksi(jenis)
    if not coll or not doc_id:
        return None
    saring = kamus.JENIS[jenis]["saring"] if jenis in kamus.JENIS else {}
    return await db[coll].find_one({"id": doc_id, **saring}, {"_id": 0})


async def _syarat_khusus(orang: Dict[str, Any], jenis: str, dok: Dict[str, Any]) -> bool:
    """Yang diperiksa pintu dokumennya di luar izin, PT, dan pemilik."""
    from fastapi import HTTPException

    from dependencies import has_permission
    from services import line_scope, location_scope as lok
    from services.data_scope import own_scoped, owner_ids
    if not lok.doc_in_scope(koleksi(jenis), dok, await lok.warehouse_ids_for(orang)):
        return False
    if jenis in _BERLINI and not line_scope.can_touch(orang, dok):
        return False
    if jenis == "design_request":
        return not own_scoped(orang) or dok.get("assigned_to") in (await owner_ids(orang) or [])
    if jenis == "internal_request":
        return dok.get("requested_by_id") == orang.get("id") or await has_permission(orang, "internal_request", "convert")
    if jenis == "sales_return":
        from services import return_operator_view as opv
        return opv.detail_allowed(dok) or not await opv.is_operator(orang)
    if jenis == "vendor_bill":
        from services import vendor_kind as vk
        return vk.ledger_tagihan(dok) in await vk.jenis_terlihat(orang)
    try:
        if jenis == "inspection":
            await lok.assert_inspection(orang, dok)
        elif jenis == "logistics_delivery":
            await lok.assert_delivery(orang, dok)
        elif jenis == "doc_amendment" and dok.get("doc_type") == "sales_order":
            from services.sales_ownership import assert_may_open
            assert_may_open(await db.sales_orders.find_one({"id": dok.get("doc_id")}, {"_id": 0}) or {}, orang)
    except HTTPException:
        return False
    return True


async def boleh_isinya(orang: Dict[str, Any], jenis: str, dok: Optional[Dict[str, Any]]) -> bool:
    """`boleh_lihat` tanpa pagar PT: untuk pintu yang sudah memeriksa PT sesinya sendiri."""
    from dependencies import has_permission
    from services import owner_scope
    from services.data_scope import own_scoped, owner_ids
    if not dok or not any([await has_permission(orang, *i) for i in izin(jenis)]) or not await _syarat_khusus(orang, jenis, dok):
        return False
    if jenis in IZIN_JENIS:
        if not own_scoped(orang):
            return True
        from services.kunjungan_service import akun_kunjungan
        pemegang = await akun_kunjungan(dok) if jenis == "visit" else kamus.pemegang(jenis, dok)["pic_id"]
        return bool(pemegang) and pemegang in (await owner_ids(orang) or [])
    return await owner_scope.milik_jejak(orang, koleksi(jenis), dok)


async def boleh_lihat(orang: Dict[str, Any], jenis: str, dok: Optional[Dict[str, Any]]) -> bool:
    from entity_scope import allowed_entities_for
    if not dok:
        return False
    pt = {e for e in (dok.get("entity_id"), dok.get("owner_entity_id"), dok.get("source_entity_id"),
                      dok.get("dest_entity_id")) if e}
    if pt and not pt & set(await allowed_entities_for(orang) or []):
        return False
    return await boleh_isinya(orang, jenis, dok)
