#!/usr/bin/env python3
"""G2-C2 (SW-03) — daftar 403 yang SAH di sapuan peran, sebagai DATA per izin pagar (bukan alasan bebas per layar).

Kunci `(layar, path)`; `("*", path)` = modul API bersama (berlaku di layar mana pun yang mengimpornya). Nilai
`sapuan_peran_lib.Pagar`:

* `pagar` — alternatif pasangan izin yang MEMBUKA pemanggil endpoint itu di kode (alternatif → semua pasangannya
  wajib). 403 dimaafkan hanya bila peran yang disapu TIDAK memegang satu alternatif pun (pagar tertutup → kode tidak
  memanggil). Peran yang memegang pagar tetapi ditolak endpoint = panel mati sungguhan → MERAH.
  `()` = struktural: pemanggil tidak pernah memanggil endpoint itu di layar tersebut (modul diimpor untuk konstanta).
* `alamat` + `cari` — berkas pagar (relatif `frontend/src`) dan cuplikan kodenya. `periksa_pagar_usang` memerahkan baris
  yang berkasnya hilang atau tak lagi memuat cuplikan itu (dulu alasan basi bertahan berbulan-bulan: 10 baris
  `purchasing` beralasan `user.role === 'finance'`, padahal pagarnya kini `can(purchase_order.create)`).

Dibuang saat konversi 29 Nov (G2-C2) karena basi — pemanggilnya tidak ada lagi:
  `("customers-crm", "/incentive-rates")`, `("customers-crm", "/sales/leaderboard")` (grep nol di `features/crm/`).
Dibuang 29 Nov karena `--periksa-pagar` menemukan layar itu tidak lagi memanggil path-nya: `("md-uoms",
"/admin/integrations")`, `("md-uoms", "/products/sales-owners")` (md-uoms kini UomConversionView), `("orders",
"/shipments")` (G1-E: daftar Surat Jalan per muatan), `("purchasing", "/process-recipes")` (pemanggil tidak ada lagi).
Dibuang 24 Des: `/admin/integrations*` di Master Produk & Kategori (G7-L6: integrasi punya layar sendiri), `/hr/visits`,
`/hr/visits/summary`, dan `/hr/employees` di Kunjungan (G6-D: satu layar kunjungan, sumbernya dipilih menurut izin).
Diperbaiki alamatnya: `("my-desk", "/inspections/*")` (pagar kini di `roleDeskActions.js`, bukan `spkInPlace`
RoleDesk), `("contra-bons", "/bank-accounts")` (`PayModal.jsx` sudah tidak ada; pagar `canPayCb`).
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from sapuan_peran_lib import Pagar, salah_satu, semua  # noqa: E402
from services import desk_queue_access as _dqa  # noqa: E402

_RD = "features/desks/RoleDesk.jsx"
_RDA = "features/desks/roleDeskActions.js"
_INBOX = 'import { CAN_DECIDE, KIND_META, SO_KIND_BY_TYPE } from "../approvals/approvalInboxData";'
_MATRIKS = 'import MyApprovalDecisionModal from "../approvals/MyApprovalDecisionModal";'
_KUNCI_JEST = "dikunci mejaG3SapuanPagar.test.js"
_POM = "features/admin/PurchaseOrderManagement.jsx"
_MANIFEST = "features/logistics/ManifestPanel.jsx"
_MANIFEST_CARI = 'const bolehDokumen = !currentUser?.permissions || can(currentUser.permissions, "document", "view");'
_PO_BUAT = salah_satu(("purchase_order", "create"), ("purchase_order", "create_bahan"))
_PO_CARI = "const canCreate = canCreateFull || canCreateBahan;"
_ADMIN = "features/admin/AdminView.jsx"
_PEMILIK = 'if (!can(currentUser?.permissions || {}, "product", "update")) {'

PAGAR_DI_KODE: Dict[Tuple[str, str], Pagar] = {
    # ── Meja Saya (`RoleDesk` → `roleDeskActions` → approvalInboxData / MyApprovalDecisionModal): modul diimpor untuk
    # konstanta & fungsi putus; pemuat kotak masuk & matriks TIDAK PERNAH dipanggil dari meja (struktural).
    **{("my-desk", p): Pagar(_RDA, _INBOX, f"pemuat kotak masuk approvalInboxData tak dipanggil di meja; {_KUNCI_JEST}")
       for p in ("/amendments", "/approvals/backlog", "/approvals/queue", "/credit-overrides", "/cycle-count/sessions",
                 "/price-approvals", "/purchase-orders", "/purchase-returns", "/sales-orders/cancel-requests",
                 "/sales-returns")},
    **{("my-desk", p): Pagar(_RD, _MATRIKS, f"matriks persetujuan (approvalsMatrixApi) tak dipanggil di meja; {_KUNCI_JEST}")
       for p in ("/approvals/matrix", "/approvals/matrix-log", "/approvals/my-queue")},
    ("my-desk", "/design-requests/meta"): Pagar(
        _RDA, 'can(perms, "design_request", "view") ? { ...row, action_kind: "work_design" }',
        "panel desain di tempat (`work_design`) hanya bila can(design_request.view)", salah_satu(("design_request", "view"))),
    **{("my-desk", p): Pagar(_RDA, 'can(perms, "design_request", "view") ? { ...row, action_kind: "work_design" }',
                             "laporan desain tidak dipanggil panel desain di tempat (struktural)")
       for p in ("/design/reports/by-designer", "/design/reports/mine")},
    # G3-A — baris `("my-desk", "/rnd/revalidation/*")` dibuang: `picQueue`/`revalPartners` pindah ke
    # `rnd/rndRevalidationApi.js`, jadi penutupan impor Meja Saya (lewat `rndApi.js`) tidak lagi memuat path itu.
    ("my-desk", "/pdf/doc-types"): Pagar(
        _MANIFEST, _MANIFEST_CARI,
        "DocumentActionsBar hanya di panel SPK di tempat (inspection.assign) dan manifest pengiriman di tempat "
        "(logistics.view → open_delivery, lalu bar manifest hanya bila can(document.view))",
        (*salah_satu(("inspection", "assign")), *semua(("logistics", "view"), ("document", "view")))),
    ("logistics", "/pdf/doc-types"): Pagar(
        _MANIFEST, _MANIFEST_CARI, "bar manifest (satu-satunya bar dokumen layar Logistik) hanya bila can(document.view)",
        salah_satu(("document", "view"))),
    **{("my-desk", p): Pagar(
        _RDA, 'return desk === "warehouse_admin" && can(perms, "inspection", "create") ? row',
        "Buat SPK QC di tempat hanya Meja Gudang (desk warehouse_admin); di Meja Saya tidak pernah dipanggil (struktural)")
       for p in ("/inspections/meta", "/inspections/meta/ref-docs", "/inspections/queue/qc-tasks")},
    ("my-desk", "/desks/so-tracker"): Pagar(_RD, 'const tracker = can(perms, "order", "view") && (',
                                            "SoTrackerCard hanya bila can(order.view)", salah_satu(("order", "view"))),
    ("my-desk", "/return-dispositions/summary"): Pagar(
        _RD, "const retSummary = useReturnDeskSummary(selectedEntity, {",
        "useReturnDeskSummary aktif hanya di Meja Gudang (cfg.returns); di Meja Saya tidak dipanggil (struktural)"),
    # ── Master & pengaturan
    **{(v, "/products/sales-owners"): Pagar(_ADMIN, _PEMILIK, "loadSalesOwners() dipagari can(product.update)",
                                            salah_satu(("product", "update")))
       for v in ("md-products", "md-categories")},
    **{("md-products", p): Pagar("features/catalog/MasterDataTools.jsx", "allowed: ({ canUpdate }) => canUpdate },",
                                 "alat 'governance' hanya bila canUpdate (product.update = izin server)",
                                 salah_satu(("product", "update")))
       for p in ("/master-governance/batches", "/master-governance/preview")},
    ("md-products", "/suppliers"): Pagar(
        "features/catalog/CatalogWorkspace.jsx", "const toolAccess = { canUpdate: !!caps.update, canExport, hasLegacy: !!legacyView };",
        "alat 'Data SKU & impor' (legacyView → useCatalogMasters) hanya bila caps.update (product.update)",
        salah_satu(("product", "update"))),
    # ── Gudang, penjualan, SDM
    ("operations", "/cycle-count/sessions"): Pagar(
        "features/wms/OperationsView.jsx", 'const TAB_PERMISSION = { cycle: ["inventory", "cycle_count"] };',
        "tab 'cycle' disaring izin inventory.cycle_count", salah_satu(("inventory", "cycle_count"))),
    ("makloon-orders", "/customers"): Pagar("features/purchasing/makloon/MakloonWizard.jsx",
                                            'const canPickCustomer = canCurrent("customer", "view");',
                                            "dipagari canCurrent(customer.view) (MP-T5b peruntukan)", salah_satu(("customer", "view"))),
    ("orders", "/tax-invoices"): Pagar("features/orders/OrderDetailPanel.jsx", 'can(perms, "tax_invoice", "view")',
                                       "dipagari can(tax_invoice.view)", salah_satu(("tax_invoice", "view"))),
    ("hr-employees", "/users"): Pagar("features/hr/EmployeesView.jsx", 'can(currentUser?.permissions, "user", "view")',
                                      "dipagari can(user.view) (K-SDM-01)", salah_satu(("user", "view"))),
    **{("inventory-board", p): Pagar("features/inventory/InventoryStatusBoard.jsx",
                                     'const bolehMinta = can(currentUser?.permissions || {}, "internal_request", "create")',
                                     "modal 'Minta dari PT lain' hanya bila can(internal_request.create)",
                                     salah_satu(("internal_request", "create")))
       for p in ("/internal-requests", "/internal-requests/meta")},
    ("design-requests", "/sales-orders"): Pagar("features/design/DesignRequestsView.jsx",
                                                '{canCreate && <Button jenis="utama" icon={Plus} testId="dsr-create-button"',
                                                "pesanan dicari di jendela Buat permintaan, yang hanya terbuka bila can(design_request.create)",
                                                salah_satu(("design_request", "create"))),
    ("design-requests", "/design/reports/by-designer"): Pagar(
        "features/design/DesignRequestsView.jsx", 'const canReport = can(currentUser?.permissions, "design_request", "report") && canOpen("designer-kpi");',
        "tombol 'Rapor desainer' (membuka layarnya) hanya bila can(design_request.report)", salah_satu(("design_request", "report"))),
    # ── Pembelian & hutang
    ("contra-bons", "/suppliers"): Pagar("features/purchasing/contrabon/ContraBonsView.jsx", "if (!canWrite) return;",
                                         "wizard Kontrabon baru hanya bila canWrite = can(contra_bon.create)",
                                         salah_satu(("contra_bon", "create"))),
    ("contra-bons", "/bank-accounts"): Pagar(
        "features/purchasing/contrabon/ContraBonDetailPanel.jsx", 'const canPayCb = can(currentUser?.permissions, "contra_bon", "pay");',
        "jadwal/bayar kontrabon (PaymentScheduleModal) hanya untuk pemegang contra_bon.pay", salah_satu(("contra_bon", "pay"))),
    ("purchase-returns", "/gl/cash-accounts"): Pagar("features/purchasing/ReturnDetailPanel.jsx",
                                                     "if (!canApprove) { setCashAccounts([]); return undefined; }",
                                                     "akun refund hanya bila canApprove (purchase_return.approve)",
                                                     salah_satu(("purchase_return", "approve"))),
    **{("purchasing", p): Pagar(_POM, _PO_CARI, "menu Buat (POCreateForm / MakloonWizard / master data) hanya bila "
                                                "can(purchase_order.create | create_bahan)", _PO_BUAT)
       for p in ("/finance/budget-keys", "/makloon-orders/claims", "/makloon-orders/claims/stats",
                 "/makloon-partners/scorecard", "/warehouses", "/supplier-contracts", "/supplier-contracts/policy",
                 "/supplier-contracts/stats", "/makloons", "/process-stages")},
    ("purchasing", "/rfid/labels"): Pagar("features/admin/po/PODetailPanel.jsx", 'can(perms, "wms", "view") && <PrintPoLabelsButton',
                                          "PrintPoLabelsButton hanya bila can(wms.view)", salah_satu(("wms", "view"))),
    # ── Kas kecil
    **{("petty-cash", p): Pagar("features/pettycash/PettyCashView.jsx", 'const lihatDanaTetap = can(perms, "cash", "view");',
                                "bagian dana tetap / uang muka terbuka hanya bila can(cash.view) (= izin rute)",
                                salah_satu(("cash", "view")))
       for p in ("/kas-kecil/dana-tetap", "/uang-muka/terbuka")},
    ("petty-cash", "/bank-accounts"): Pagar("features/pettycash/PettyCashView.jsx", 'const canPay = can(perms, "cash_settlement", "pay");',
                                            "CashAccountField hanya di Cairkan (cash_advance.disburse) & bayar LPJ (cash_settlement.pay)",
                                            salah_satu(("cash_advance", "disburse"), ("cash_settlement", "pay"))),
    # ── Modul API bersama meja kerja: dipanggil hanya dari layar mejanya; menu meja = pintu yang sama dengan router.
    ("*", "/finance/desk"): Pagar("features/finance/FinanceDesk.jsx", "const pakaiDesk = bolehPintuMeja(perms);",
                                  "Meja Keuangan memuat antrean hanya bila memegang pintunya (salah satu izin antrean, G2-C2)",
                                  salah_satu(*_dqa.pintu("finance"))),
    ("*", "/sales-admin/desk"): Pagar("features/sales_admin/workDeskApi.js", "export const salesAdminDesk = (params = {}) =>",
                                      "dipanggil hanya dari Meja Admin Sales (menu = pintu meja)", salah_satu(*_dqa.pintu("sales_admin"))),
    ("*", "/md/desk"): Pagar("features/sales_admin/workDeskApi.js", "export const mdDesk = (params) =>",
                             "dipanggil hanya dari RoleDesk desk='md' (menu md-desk = design_request.view)",
                             salah_satu(("design_request", "view"))),
    ("*", "/warehouse-admin/desk"): Pagar("features/sales_admin/workDeskApi.js", "export const warehouseAdminDesk = (params) =>",
                                          "dipanggil hanya dari RoleDesk desk='warehouse_admin' (menu = wms.view)",
                                          salah_satu(("wms", "view"))),
}

# ── Satu berkas `RoleDesk.jsx` dipakai TIGA layar (Meja Saya, Meja MD, Meja Gudang): baris struktural/berizin Meja Saya
# berlaku juga untuk dua layar lain (dulu hanya `my-desk` yang punya baris → sesudah md & warehouse_admin ikut disapu
# (SW-01), pagar yang sama di layar saudaranya terbaca sebagai panel mati palsu). Pengecualian: SPK QC di tempat dan
# ringkasan retur memang AKTIF di Meja Gudang — di sana berpagar izin, bukan struktural.
_SAUDARA_RD = ("md-desk", "warehouse-admin-desk")
for (_v, _p), _pg in list(PAGAR_DI_KODE.items()):
    if _v != "my-desk":
        continue
    for _s in _SAUDARA_RD:
        PAGAR_DI_KODE.setdefault((_s, _p), _pg)
# G8-B — hanya Kotak Kerja (sesudah penyalinan ke meja saudara di atas): pemuat formulir tugas & kanal berhenti sebelum
# memanggil bila izinnya tidak dipegang.
PAGAR_DI_KODE.update({
    ("my-desk", "/todo/people"): Pagar(
        "features/todo/TodoFormModal.jsx", "if (!bolehMenugaskan || tugas) return undefined;",
        "daftar orang hanya dimuat bila can(task.assign)", salah_satu(("task", "assign"))),
    **{("my-desk", p): Pagar("features/todo/TodoFormModal.jsx", "if (!bolehDokumen || tugas) return undefined;",
                             "pencarian dokumen hanya bila can(document.view); jenis dokumen (Jejak Dokumen) tidak dipanggil di sini",
                             salah_satu(("document", "view")))
       for p in ("/documents/trace-search", "/documents/ref-types")},
    ("my-desk", "/kerja/kanal/pilihan"): Pagar(
        "features/kerja/KanalPanel.jsx", "const buatBaru = data?.boleh_kelola ?",
        "formulir kanal hanya terbuka lewat tombol pengelola (`boleh_kelola` = task.template_manage)", salah_satu(("task", "template_manage"))),
})
for _p in ("/inspections/meta", "/inspections/meta/ref-docs", "/inspections/queue/qc-tasks"):
    PAGAR_DI_KODE[("warehouse-admin-desk", _p)] = Pagar(
        _RDA, 'return desk === "warehouse_admin" && can(perms, "inspection", "create") ? row',
        "Buat SPK QC di tempat (Meja Gudang) hanya bila can(inspection.create)", salah_satu(("inspection", "create")))
PAGAR_DI_KODE[("warehouse-admin-desk", "/return-dispositions/summary")] = Pagar(
    _RD, 'enabled: Boolean(cfg.returns) && (can(perms, "sales_return", "view") || can(perms, "interco", "view")),',
    "kartu retur internal Meja Gudang hanya bila can(sales_return.view | interco.view)",
    salah_satu(("sales_return", "view"), ("interco", "view")))

#: Panel/dialog di tempat `RoleDesk` → pagar izinnya di `roleDeskActions.js` (aksi baris ditukar hanya bila izinnya
#: dipegang; tanpa izin = pindah layar). Baris dibangkitkan dari GET literal di penutupan impor panel itu (1 tingkat =
#: kedalaman 2 dari layar), jadi panel yang menambah panggilan otomatis ikut terpagari — dan baris yang pagarnya hilang
#: dari `roleDeskActions.js` memerah lewat `cari`.
_PANEL_RD = (
    ("features/design/DesignRequestDetailPanel.jsx", 'can(perms, "design_request", "view") ? { ...row, action_kind: "work_design" }',
     "panel desain di tempat (`work_design`)", salah_satu(("design_request", "view"))),
    ("features/rnd/SampleDetailPanel.jsx", 'can(perms, "rnd", "view") ? { ...row, action_kind: "work_sample" }',
     "SampleDetailPanel di tempat (`work_sample`)", salah_satu(("rnd", "view"))),
    ("features/logistics/DeliveryDetailModal.jsx",
     'return can(perms, "logistics", "view") ? { ...row, action_kind: "open_delivery" } : undefined;',
     "rincian pengiriman di tempat (`open_delivery`)", salah_satu(("logistics", "view"))),
    ("features/logistics/DeliveryCreateModal.jsx",
     'return can(perms, "logistics", "manage") ? row : { ...row, action_kind: "open" };',
     "buat pengiriman di tempat (`create_delivery`)", salah_satu(("logistics", "manage"))),
    ("features/inspections/InspectionDetailPanel.jsx",
     'if (queueId === "spk" && row.ref_type === "inspection" && can(perms, "inspection", "assign")',
     "rincian SPK di tempat (`assign_inspection`)", salah_satu(("inspection", "assign"))),
)


def _jalur_literal(rel: str) -> set:
    """GET berpath literal di penutupan impor 1 tingkat berkas `rel` (relatif `frontend/src`)."""
    from sapuan_peran_lib import GET_ANY_RE, SRC, penutupan
    out = set()
    for f in penutupan([SRC / rel], SRC, depth=1):
        for m in GET_ANY_RE.finditer(f.read_text(encoding="utf-8")):
            path = m.group(1).split("?")[0]
            if "${" not in path:
                out.add(path.rstrip("/") or "/")
    return out


for _rel, _cari, _alasan, _pg in _PANEL_RD:
    for _p in sorted(_jalur_literal(_rel)):
        for _v in ("my-desk",) + _SAUDARA_RD:
            PAGAR_DI_KODE.setdefault((_v, _p), Pagar(_RDA, _cari, f"{_alasan} hanya bila izinnya dipegang "
                                                                  f"(dibangkitkan dari {_rel})", _pg))

# ── Meja Keuangan (G2-C2) — dialog di tempat dibuka dari baris antrean yang SUDAH disaring server per izin (tabel
# `desk_queue_access`), jadi pemanggil dialog = pemegang izin antrean itu. Baris dibangkitkan dari GET literal penutupan
# impor dialog (1 tingkat = kedalaman 2 dari layar); `cari` = cabang aksinya di `FinanceDesk.jsx`.
_FD = "features/finance/FinanceDesk.jsx"
_PANEL_FIN = (
    ("features/finance/payments/ReceivePaymentModal.jsx", 'if (row.action_kind === "receipt") {',
     "form Terima pembayaran (antrean uang masuk)", salah_satu(("ar_receipt", "create"))),
    ("features/finance/TaxIssueDialog.jsx", 'if (row.action_kind === "issue_tax") { setIssueRow({ row, qid }); return; }',
     "dialog terbit Faktur Pajak", salah_satu(("tax_invoice", "create"))),
    ("features/finance/payments/PaymentVarianceDecideDialog.jsx",
     'if (row.action_kind === "decide_variance") { setVariRow({ row, qid }); return; }',
     "dialog putus selisih bayar", salah_satu(("payment_variance", "decide"))),
    ("features/finance/payments/penaltyIssue.js", 'if (row.action_kind === "issue_penalty") {',
     "terbit denda", salah_satu(("penalty", "issue"))),
    ("features/samples/SamplePaymentApproveDialog.jsx", 'if (row.action_kind === "approve_payment") {',
     "dialog setujui bayar sample", salah_satu(("sample_order", "approve_payment"))),
    ("features/finance/cashcount/CashCountForm.jsx", 'if (row.action_kind === "hitung_opname") {',
     "form Hitung opname kas", salah_satu(("cash", "create"))),
    ("features/sales_admin/SoTrackerCard.jsx", 'const tracker = pantauTab && can(perms, "order", "view") && (',
     "Pelacak SO (tab Pantau)", salah_satu(("order", "view"))),
    ("features/home/ReturnDeskSummaryCard.jsx",
     'enabled: pantauTab && (can(perms, "sales_return", "view") || can(perms, "interco", "view")), refreshKey: tick,',
     "kartu retur internal (tab Pantau)", salah_satu(("sales_return", "view"), ("interco", "view"))),
)
for _rel, _cari, _alasan, _pg in _PANEL_FIN:
    for _p in sorted(_jalur_literal(_rel)):
        for _v in ("finance-desk", "finance-desk-pantau"):
            PAGAR_DI_KODE.setdefault((_v, _p), Pagar(_FD, _cari, f"{_alasan} hanya bagi pemegang izinnya (dibangkitkan dari "
                                                                 f"{_rel})", _pg))
for _v in ("finance-desk", "finance-desk-pantau"):
    PAGAR_DI_KODE.setdefault((_v, "/home/finance"), Pagar(
        _FD, 'const pakaiPapan = !pantauTab && (can(perms, "contra_bon", "view") || can(perms, "vendor_bill", "view"));',
        "papan hutang hanya bila can(contra_bon.view | vendor_bill.view)",
        salah_satu(("contra_bon", "view"), ("vendor_bill", "view"))))
    PAGAR_DI_KODE.setdefault((_v, "/finance/posting-failures"), Pagar(
        _FD, 'const pakaiPosting = !pantauTab && can(perms, "accounting", "view") && canOpen("posting-failures");',
        "posting gagal hanya bila can(accounting.view)", salah_satu(("accounting", "view"))))
    PAGAR_DI_KODE.setdefault((_v, "/cash-deposits"), Pagar(
        _FD, 'const pakaiSetoran = hp && can(perms, "cash_holding", "view");',
        "setoran sales (HP) hanya bila can(cash_holding.view)", salah_satu(("cash_holding", "view"))))

# GUDANG-1 (U08) — pengingat "roll belum punya harga pokok" memanggil ringkasannya hanya bila pemegangnya boleh melihat harga pokok.
for _v in ("finance-desk", "finance-desk-pantau"):
    PAGAR_DI_KODE.setdefault((_v, "/finance/harga-pokok/ringkas"), Pagar(
        "components/OpeningCostBanner.jsx", 'const boleh = canCurrent("costing", "view");',
        "pengingat harga pokok hanya bila can(costing.view)", salah_satu(("costing", "view"))))

# Meja Admin Sales — dialog pemenuhan mengimpor modul harga internal hanya untuk `internalPriceRequest` (POST); ringkasan
# harga internal tidak pernah dipanggil di meja (struktural).
PAGAR_DI_KODE[("sales-admin-desk", "/interco/prices/summary")] = Pagar(
    "features/sales_admin/FulfillmentDecisionDialog.jsx",
    'import { internalPriceRequest } from "../interco_prices/internalPriceApi";',
    "modul harga internal diimpor untuk internalPriceRequest saja; ringkasan tidak dipanggil di meja (struktural)")

#: Bentuk lama (layar, path) → alasan, untuk pemanggil yang belum menilai per izin (`gated_reason`, uji lama).
TERGATED_DI_KODE: Dict[Tuple[str, str], str] = {k: f"{p.alamat} — {p.alasan}" for k, p in PAGAR_DI_KODE.items()}

__all__ = ["PAGAR_DI_KODE", "TERGATED_DI_KODE", "semua"]
