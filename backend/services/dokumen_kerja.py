"""Pagar dokumen untuk Kotak Kerja (G8-B): bolehkah ORANG INI membuka dokumen ini?

SATU ATURAN: boleh membaca obrolan, menerima tugas, atau disebut tentang sebuah dokumen = boleh membuka dokumennya lewat pintu
dokumen itu sendiri. `PINTU` mencatat izin, alamat, dan pagar PT pintunya per jenis; `_syarat_khusus` mencatat syarat lain yang
diperiksanya (lini, lokasi kerja, tahap retur, pemilik, …). Jenis yang tidak tercatat di sini TERTUTUP: jenis dokumen baru
didaftarkan dulu. `tests_mem/test_GB_G8B_pintu.py` dan `test_GB_G8B_jangkauan.py` menyapu semua jenis, peran, dan jangkauan akun,
lalu membandingkannya dua arah dengan pintu dokumennya.

JANGKAUAN AKUN DIHITUNG DARI PINTU DOKUMENNYA, bukan dari alamat obrolannya: akun yang bekerja per gudang melihat PT lain hanya
untuk dokumen yang pintunya memang pintu gudang (`lingkup_gudang.pintu_gudang`). `konteks_sesi` = akun yang sedang membuka, dengan
pilihan PT di layarnya; `konteks` = akun lain (penerima tugas, yang disebut), dengan pilihan PT mana pun yang ia punya.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, Request

import doc_status_registry as kamus
from db import db

#: Pagar PT pintu dokumennya (kolom ketiga `PINTU`; tidak ditulis = `PENUGASAN`, yang paling ketat).
#:   PENUGASAN  PT yang ditugaskan (`assert_entity_access`)       DOKUMEN  `guard_doc(strict=False)`
#:   BARANG     + barang di gudangnya, kiriman yang diantarnya (`pastikan_akses`)
#:   AKTIF      hanya PT yang sedang dipilih (`guard_doc`)        CAKUPAN  salah satu PT dokumennya di cakupan yang dipilih
#:   PIHAK      salah satu PT yang bertransaksi (`guard_party`)   SENDIRI  aturan modulnya, di `_syarat_khusus`
PENUGASAN, DOKUMEN, BARANG, AKTIF, CAKUPAN, PIHAK, SENDIRI = "penugasan", "dokumen", "barang", "aktif", "cakupan", "pihak", "sendiri"
#: Bukan jenis dokumen berstatus, tetapi tugas menagih bertaut ke tokonya.
PELANGGAN = "customer"

#: Jenis dokumen → (izin pintunya, dipisah "|" = salah satu cukup; alamat pintunya). Alamat tanpa `{id}` = dokumennya dibaca
#: dari daftar itu; kosong = dokumennya hanya tampil di dalam dokumen lain. Surat rekap = cetakan perjalanan, dan nota ongkir =
#: `credit_note`: keduanya bukan jenis tersendiri.
PINTU: Dict[str, Tuple[str, ...]] = {
    # penjualan
    "sales_order": ("order.view", "/api/sales-orders/{id}", BARANG), "special_order": ("order.view", "/api/special-orders/{id}"),
    "sales_return": ("sales_return.view|wms.scan|qc.inspect", "/api/sales-returns/{id}", BARANG),
    "credit_note": ("sales_return.view", "/api/credit-notes/{id}", BARANG),
    "doc_amendment": ("finance_amendment.propose|finance_amendment.approve|order.override|order.approve_price_edit",
                      "/api/amendments/{id}", DOKUMEN),
    "internal_request": ("internal_request.view", "/api/internal-requests/{id}"),
    "lead": ("customer.view", "/api/crm/leads/{id}", AKTIF), "visit": ("customer.view", "/api/sales-visits/{id}", DOKUMEN),
    "visit_plan": ("customer.view", "/api/visit-plans", SENDIRI), PELANGGAN: ("customer.view", ""),
    # gudang dan pengiriman
    "grn": ("wms.view", "/api/wms/tasks", DOKUMEN), "picking_task": ("wms.view", "/api/wms/tasks", DOKUMEN),
    "shipment": ("wms.view", "/api/shipments/{id}/surat-jalan", DOKUMEN),
    "logistics_delivery": ("logistics.view", "/api/logistics/deliveries/{id}", BARANG),
    "perjalanan_kirim": ("logistics.view", "/api/logistics/perjalanan/{id}", SENDIRI),
    "biaya_kirim": ("logistics.view", "/api/logistics/ongkir/{id}", SENDIRI),
    "warehouse_transfer": ("transfer.view", "/api/transfers/{id}", CAKUPAN), "goods_receipt": ("goods_receipt.view", "/api/goods-receipts/{id}", AKTIF),
    "manual_receipt": ("inventory.view", "/api/inventory/manual-receipts/{id}", AKTIF),
    "manual_issue": ("inventory.view", "/api/inventory/manual-issues/{id}", AKTIF), "roll_correction": ("inventory.view", ""),
    "cycle_count": ("inventory.cycle_count", "/api/cycle-count/sessions/{id}", DOKUMEN),
    "inspection": ("inspection.view|md_quality.view|qc.view", "/api/inspections/{id}", AKTIF),
    "repair_order": ("repair_order.view", "/api/repair-orders/{id}", DOKUMEN), "bs_penghapusan": ("bs.view", "/api/bs/penghapusan/{id}", BARANG),
    # pembelian, produksi, desain
    "purchase_requisition": ("purchase_requisition.view", "/api/purchase-requisitions/{id}"),
    "purchase_order": ("purchase_order.view", "/api/purchase-orders/{id}", BARANG),
    "purchase_return": ("purchase_return.view", "/api/purchase-returns/{id}", AKTIF), "rfq": ("rfq.view", "/api/rfqs/{id}"),
    "supplier_contract": ("supplier_contract.view", "/api/supplier-contracts/{id}", BARANG),
    "landed_cost": ("landed_cost.view", "/api/landed-costs/{id}"), "makloon_order": ("makloon_order.view", "/api/makloon-orders/{id}"),
    "design_request": ("design_request.view", "/api/design-requests/{id}"), "md_sample": ("rnd.view", "/api/rnd/samples/{id}"),
    "md_spec": ("rnd.view", "/api/rnd/specs/{id}"),
    # keuangan
    "ar_receipt": ("ar_receipt.view", "/api/ar-receipts/{id}", DOKUMEN), "tax_invoice": ("tax_invoice.view", "/api/tax-invoices/{id}", BARANG),
    "input_tax_invoice": ("input_tax.view", "/api/input-tax-invoices/{id}"),
    "vendor_bill": ("vendor_bill.view|expense_bill.view", "/api/vendor-bills/{id}"), "contra_bon": ("contra_bon.view", "/api/contra-bons/{id}", CAKUPAN),
    "payment_plan": ("payment_plan.view", "/api/payment-plans", CAKUPAN), "payment_variance": ("payment_variance.view", "/api/payment-variances/{id}", DOKUMEN),
    "penalty": ("penalty.view", "/api/penalties/{id}", DOKUMEN), "finance_case": ("finance_case.view", "/api/finance-cases/{id}", CAKUPAN),
    "cash_advance": ("cash_advance.view", "/api/cash-advances/{id}", AKTIF),
    "cash_settlement": ("cash_settlement.view", "/api/cash-advance-settlements/{id}", AKTIF),
    "cash_transaction": ("cash.view", "/api/cash-transactions", CAKUPAN), "cash_count": ("cash.view", "/api/cash-counts/{id}", DOKUMEN),
    "cash_out_request": ("cash.view", "/api/cash-out-requests/{id}", DOKUMEN), "fund_transfer": ("cash.view", "/api/fund-transfers/{id}", DOKUMEN),
    "journal_entry": ("accounting.view", "/api/gl/journal/{id}"), "bs_penurunan_nilai": ("accounting.view", ""),
    "pengisian_harga_pokok": ("costing.view", ""),   # GUDANG-1
    "fixed_asset": ("fixed_asset.view", "/api/fixed-assets/{id}", AKTIF), "payroll_run": ("hr.view", "/api/hr/payroll/runs/{id}"),
    # antar PT
    "interco_transaction": ("interco.view", "/api/interco/transactions/{id}", PIHAK), "interco_return": ("interco.view", "/api/interco/returns/{id}", PIHAK),
    "interco_loan": ("interco_finance.view", "/api/interco/loans/{id}"),
    "interco_settlement": ("interco_finance.view", "/api/interco/settlements/{id}", PIHAK),
}
#: Isinya gaji orang: tidak dikirim ke penyedia asisten.
BERISI_GAJI = ("payroll_run",)
#: Jenis yang pintunya memeriksa lini kerja akun.
_BERLINI = ("inspection", "design_request", "md_sample", "md_spec", "grn", "picking_task")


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


# ─── Jangkauan akun seolah berdiri di depan pintu dokumennya ─────────────────────────────────────────────────────────
def _alamat(jenis: str) -> str:
    return PINTU[jenis][1].replace("{id}", "x") or "/"      # "/" = tanpa pintu sendiri: PT penugasan saja


async def konteks_sesi(request: Request, jenis: str) -> Any:
    """`EntityContext` permintaan ini, dengan lingkup PT pintu DOKUMENNYA. Alamat obrolan sendiri terbuka untuk semua PT bagi
    orang gudang, karena obrolan tugas dan dokumen gudang lewat situ juga."""
    from entity_scope import entity_ctx
    request.state.pintu_dokumen = _alamat(jenis)
    return await entity_ctx(request)


async def konteks(orang: Dict[str, Any], jenis: str) -> Any:
    """Sama, untuk akun mana pun di luar permintaannya sendiri: PT yang bisa ia pilih, semuanya."""
    from entity_scope import EntityContext, penugasan_pt
    from services.lingkup_gudang import pintu_gudang, semua_pt
    from services.location_scope import warehouse_ids_for
    tugas = await penugasan_pt(orang)
    gudang = await semua_pt(orang) if pintu_gudang(_alamat(jenis)) else []
    pts = gudang or tugas
    return EntityContext(user=orang, active_entity_id=next(iter(tugas), ""), allowed_entity_ids=pts, view_all=True,
                         warehouse_ids=await warehouse_ids_for(orang), lintas_pt_gudang=bool(gudang), pt_tugas=tugas)


# ─── Pagar pintunya ──────────────────────────────────────────────────────────────────────────────────────────────────
def _tolak(kode: int = 403, pesan: str = "Dokumen ini di luar wewenang Anda.") -> HTTPException:
    return HTTPException(status_code=kode, detail=pesan)


async def _pagar_pt(ctx: Any, jenis: str, dok: Dict[str, Any]) -> None:
    import entity_scope as es
    from services import location_scope as lok
    pagar = PINTU[jenis][2] if len(PINTU[jenis]) > 2 else PENUGASAN
    coll = koleksi(jenis)
    if pagar == SENDIRI:
        return
    if pagar == BARANG or (ctx.lintas_pt_gudang and pagar in (DOKUMEN, AKTIF)):
        await es.pastikan_akses(dok, coll, ctx)
    elif pagar in (PENUGASAN, DOKUMEN):
        es.assert_entity_access(dok, coll, ctx)
    elif pagar == AKTIF:
        es.assert_active_entity_access(dok, coll, ctx)
    else:
        if pagar == PIHAK:
            pihak, cakupan = es.doc_parties(await _berpasangan(jenis, dok)), set(ctx.allowed_entity_ids)
        else:
            pihak = {dok.get(k) for k in ("entity_id", "source_entity_id", "dest_entity_id")} - {None, "", "all"}
            cakupan = set(es.resolve_scope_ids(ctx))
            if not lok.doc_in_scope(coll, dok, ctx.warehouse_ids):   # pagar lain sudah memeriksanya di `entity_scope`
                raise _tolak(404, "Data di luar lokasi tugas Anda")
        if (pihak or pagar == PIHAK) and not pihak & cakupan:
            raise _tolak(404, "Data tidak ditemukan untuk entitas ini")


async def _berpasangan(jenis: str, dok: Dict[str, Any]) -> Dict[str, Any]:
    """Dokumen antar-PT beserta pasangannya di PT lawan: kedua pihaknya boleh membuka."""
    if jenis == "interco_transaction":
        from services.interco_service import get_one
    elif jenis == "interco_return":
        from services.interco_return_service import get_one
    else:
        return dok
    return await get_one(dok["id"]) or dok


async def _syarat_khusus(ctx: Any, jenis: str, dok: Dict[str, Any]) -> None:
    """Yang diperiksa pintunya di luar izin, PT, dan pemilik."""
    from dependencies import has_permission
    from services import line_scope, location_scope as lok, owner_scope
    from services.data_scope import own_scoped, owner_ids, owns
    orang = ctx.user
    if jenis in _BERLINI:
        line_scope.assert_can_touch(orang, dok)
    if jenis == "design_request" and own_scoped(orang) and dok.get("assigned_to") not in (await owner_ids(orang) or []):
        raise _tolak()
    if jenis == "internal_request" and dok.get("requested_by_id") != orang.get("id") and not await has_permission(orang, "internal_request", "convert"):
        raise _tolak()
    if jenis == "sales_order":
        from services.lingkup_gudang import pagari_baca_pesanan
        await pagari_baca_pesanan(ctx, dok)
    elif jenis == "sales_return":
        from services import return_operator_view as opv
        if await opv.is_operator(orang):
            opv.assert_open_for_operator(dok)
    elif jenis == "vendor_bill":
        from services import vendor_kind as vk
        if vk.ledger_tagihan(dok) not in await vk.jenis_terlihat(orang):
            raise _tolak(404, "Vendor Bill tidak ditemukan")
    elif jenis in ("grn", "picking_task"):
        if ctx.warehouse_ids is not None and dok.get("warehouse_id") not in ctx.warehouse_ids:
            raise _tolak(404, "Data di luar lokasi tugas Anda")   # daftarnya tidak menampilkan tugas tanpa gudang
    elif jenis == "inspection":
        await lok.assert_inspection(orang, dok)
    elif jenis == "logistics_delivery":
        await lok.assert_delivery(orang, dok)
    elif jenis == "perjalanan_kirim":
        from services import perjalanan_service
        await perjalanan_service.pagari(dok, ctx)
    elif jenis == "biaya_kirim":
        from services import ongkir_service
        await ongkir_service.pagari(dok, ctx)
    elif jenis == "doc_amendment" and dok.get("doc_type") == "sales_order":
        pesanan = await db.sales_orders.find_one({"id": dok.get("doc_id")}, {"_id": 0})
        if not pesanan:
            raise _tolak(404, "Pesanan tidak ditemukan.")
        await owner_scope.pagari(pesanan, "sales_orders", ctx, ubah=True)
    elif jenis == "visit_plan":
        from services.kunjungan_rencana import sales_dituju
        await sales_dituju(orang, dok.get("sales_id") or "", list(ctx.allowed_entity_ids))
    elif jenis == "visit":
        from services.kunjungan_service import akun_kunjungan
        if not await owns(orang, await akun_kunjungan(dok)):
            raise _tolak()
    elif jenis == "lead" and not await owns(orang, dok.get("owner_id")):
        raise _tolak()


async def periksa(ctx: Any, jenis: str, dok: Optional[Dict[str, Any]]) -> None:
    """`HTTPException` bila pintu dokumennya menolak akun konteks ini: izin, PT, syarat khusus, lalu pemilik."""
    from dependencies import has_permission
    from services import owner_scope
    if not dok or jenis not in PINTU:
        raise _tolak(404, "Dokumen tidak ditemukan")
    if not any([await has_permission(ctx.user, *i) for i in izin(jenis)]):
        raise _tolak()
    await _pagar_pt(ctx, jenis, dok)
    await _syarat_khusus(ctx, jenis, dok)
    await owner_scope.pagari_dokumen(ctx.user, koleksi(jenis), dok)


async def boleh_lihat(orang: Dict[str, Any], jenis: str, dok: Optional[Dict[str, Any]]) -> bool:
    """Akun ini bisa membuka dokumennya, dengan pilihan PT mana pun yang ia punya. Dipakai untuk penerima tugas, yang disebut, dan
    pembuat tautan."""
    if not dok or jenis not in PINTU:
        return False
    try:
        await periksa(await konteks(orang, jenis), jenis, dok)
    except HTTPException:
        return False
    return True
