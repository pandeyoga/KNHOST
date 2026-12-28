/**
 * docPreviewRegistry (Meja gelombang 2) — daftar jenis dokumen yang punya pratinjau pop-up.
 *
 * Satu entri per `docType`:
 *   · `label` — nama jenis untuk judul pop-up;
 *   · `perm`  — [resource, action] izin baca (`can(perms, ...perm)`); tanpa izin `DocLink` hanya teks. Bila server menerima
 *     SALAH SATU dari beberapa izin, `perm` = larik pasangan ([[resource, action], ...]) dan cukup satu yang dipegang;
 *   · `load(id, { entityId })` — memuat dokumen lewat endpoint baca yang sudah ada. Bila `entityId` (PT dokumen, mode
 *     "Semua PT") diberikan, PT itu diingat di `docEntityRegistry`; interseptor `apiClient` lalu mengirim `X-Entity-Id`
 *     PT dokumen HANYA bila PT itu ada di penugasan akun, dan server tetap memeriksa;
 *   · `Body`  — komponen isi `{ doc, push(target), canPush(docType), currentUser }`; `push` mengabaikan jenis tanpa izin,
 *     `canPush(docType)` dipakai Body untuk memilih tombol (`canPush` benar) atau teks biasa; dipakai di `DocPreviewModal` maupun mandiri
 *     (mis. di pop-up meja — `push` boleh no-op);
 *   · `trace` — nama jenisnya di Jejak Dokumen bila berbeda dari kuncinya di sini ("" = tidak punya jejak);
 *   · `full(doc)` — tautan navigasi untuk "Buka layar penuh" (`null` = tombol tidak ditampilkan).
 */
import { can } from "../../../config/roles";
import { ROLE_DESK_TARGET, ROW_TARGET } from "../../sales_admin/workDeskApi";
import {
  loadDoc, loadSalesOrder, loadVendorBill, loadPurchaseOrder, loadArReceipt, loadContraBon,
  loadSalesReturn, loadSpecialOrder, loadInternalRequest, loadFundTransfer, loadCashOutRequest,
  loadCashCount, loadDesignRequest, loadMakloonOrder, loadPurchaseRequisition, loadRndSample,
  loadCycleCount, loadInspection, loadPriceApproval, loadPurchaseReturn, loadWarehouseTransfer,
  loadSampleOrder, loadShipmentLoad, loadOutboundTask, loadLogisticsDelivery,
} from "./docLoaders";
import SalesOrderPreview from "./bodies/SalesOrderPreview";
import VendorBillPreview from "./bodies/VendorBillPreview";
import PurchaseOrderPreview from "./bodies/PurchaseOrderPreview";
import ArReceiptPreview from "./bodies/ArReceiptPreview";
import ContraBonPreview from "./bodies/ContraBonPreview";
import SalesReturnPreview from "./bodies/SalesReturnPreview";
import SpecialOrderPreview from "./bodies/SpecialOrderPreview";
import InternalRequestPreview from "./bodies/InternalRequestPreview";
import FundTransferPreview from "./bodies/FundTransferPreview";
import CashOutRequestPreview from "./bodies/CashOutRequestPreview";
import CashCountPreview from "./bodies/CashCountPreview";
import DesignRequestPreview from "./bodies/DesignRequestPreview";
import MakloonOrderPreview from "./bodies/MakloonOrderPreview";
import PurchaseRequisitionPreview from "./bodies/PurchaseRequisitionPreview";
import RndSamplePreview from "./bodies/RndSamplePreview";
import CycleCountPreview from "./bodies/CycleCountPreview";
import InspectionPreview from "./bodies/InspectionPreview";
import PriceApprovalPreview from "./bodies/PriceApprovalPreview";
import PurchaseReturnPreview from "./bodies/PurchaseReturnPreview";
import WarehouseTransferPreview from "./bodies/WarehouseTransferPreview";
import SampleOrderPreview from "./bodies/SampleOrderPreview";
import ShipmentLoadPreview from "./bodies/ShipmentLoadPreview";
import OutboundTaskPreview from "./bodies/OutboundTaskPreview";
import LogisticsDeliveryPreview from "./bodies/LogisticsDeliveryPreview";

// Pemuat tinggal di `docLoaders.js` (bebas siklus); `loadDoc` tetap diekspor dari sini untuk pemakai lama.
export { loadDoc };

export const DOC_PREVIEWS = {
  sales_order: {
    label: "Pesanan penjualan",
    perm: ["order", "view"],
    load: loadSalesOrder,
    Body: SalesOrderPreview,
    full: (doc) => ({ ...ROW_TARGET.sales_order, focus_id: doc.id, number: doc.number }),
  },
  // Tagihan pemasok, kwitansi, kontrabon: belum ada tujuan navigasi baku di `ROW_TARGET`/`waitingBoards` → tanpa "Buka layar penuh".
  // G4-C T8/T9 — tagihan biaya (pemasok non-produk) dibaca dengan `expense_bill.view`; server menyaring per jenis hutang.
  vendor_bill: {
    label: "Tagihan pemasok",
    perm: [["vendor_bill", "view"], ["expense_bill", "view"]],
    load: loadVendorBill,
    Body: VendorBillPreview,
    full: () => null,
  },
  purchase_order: {
    label: "Purchase order",
    perm: ["purchase_order", "view"],
    load: loadPurchaseOrder,
    Body: PurchaseOrderPreview,
    full: (doc) => ({ ...ROW_TARGET.purchase_order, focus_id: doc.id, number: doc.number }),
  },
  ar_receipt: {
    label: "Kwitansi",
    perm: ["ar_receipt", "view"],
    load: loadArReceipt,
    Body: ArReceiptPreview,
    full: () => null,
  },
  contra_bon: {
    label: "Kontrabon",
    perm: ["contra_bon", "view"],
    load: loadContraBon,
    Body: ContraBonPreview,
    full: () => null,
  },
  // Retur, pesanan khusus, permintaan internal: `full` memakai `ROW_TARGET` (sama dengan baris meja).
  sales_return: {
    label: "Retur penjualan",
    perm: ["sales_return", "view"],
    load: loadSalesReturn,
    Body: SalesReturnPreview,
    full: (doc) => ({ ...ROW_TARGET.sales_return, focus_id: doc.id, number: doc.number }),
  },
  // Rute `GET /special-orders/{id}` memeriksa izin `order.view` (tidak ada sumber daya `special_order`).
  special_order: {
    label: "Pesanan khusus",
    perm: ["order", "view"],
    load: loadSpecialOrder,
    Body: SpecialOrderPreview,
    full: (doc) => ({ ...ROW_TARGET.special_order, focus_id: doc.id, number: doc.number }),
  },
  internal_request: {
    label: "Permintaan internal",
    perm: ["internal_request", "view"],
    load: loadInternalRequest,
    Body: InternalRequestPreview,
    full: (doc) => ({ ...ROW_TARGET.internal_request, focus_id: doc.id, number: doc.number }),
  },
  // Meja gelombang 3 (T3) — pesanan sample (`GET /sample-orders/{id}` = `sample_order.view`). Layar penuh = Pesanan Sample
  // dengan pesanan terfokus (sama dengan `sampleLink` Meja Sample). Aksi (setujui bayar / teruskan / batalkan) tidak di pratinjau.
  sample_order: {
    label: "Pesanan sample",
    perm: ["sample_order", "view"],
    load: loadSampleOrder,
    Body: SampleOrderPreview,
    full: (doc) => ({ view: "sample-orders", nav_id: "sample-orders", focus_type: "sample_order", focus_id: doc.id, number: doc.number }),
  },
  // Kas & Bank bagian 1 (Tugas 6) — Pindah Dana (`GET /fund-transfers/{id}` = `cash.view`); label sama dengan
  // `cash_ledger.REF_LABEL["fund_transfer"]`. Layar penuh = Kas & Bank › Pindah Dana (aksi Setujui / Terima / Batal).
  fund_transfer: {
    label: "Pindah Dana",
    perm: ["cash", "view"],
    load: loadFundTransfer,
    Body: FundTransferPreview,
    full: (doc) => ({ view: "fund-transfers", nav_id: "cash-bank", focus_type: "fund_transfer", focus_id: doc.id,
      number: doc.number }),
  },
  // Kas & Bank bagian 2 (Tugas 4) — pengajuan kas keluar manual di atas batas (`GET /cash-out-requests/{id}` = `cash.view`).
  // Layar penuh: pengajuan menunggu → Transaksi Kas bagian "Menunggu persetujuan" (baris disorot; aksi Setujui / Tolak /
  // Batal di sana); disetujui → baris kas yang terbit di Transaksi Kas; ditolak/dibatalkan → tanpa tombol (tidak ada kerja).
  cash_out_request: {
    label: "Pengajuan kas keluar",
    perm: ["cash", "view"],
    load: loadCashOutRequest,
    Body: CashOutRequestPreview,
    full: (doc) => {
      if (doc.status === "disetujui" && doc.cash_id) {
        return { view: "cash-management", nav_id: "cash-bank", focus_type: "cash_transaction", focus_id: doc.cash_id,
          number: doc.cash_number || "" };
      }
      if (doc.status === "menunggu_persetujuan") {
        return { view: "cash-management", nav_id: "cash-bank", preset: { status: "menunggu_persetujuan", sorot: doc.id } };
      }
      return null;
    },
  },
  // Kas & Bank bagian 3 (Tugas 4b) — opname kas `OPK-` (`GET /cash-counts/{id}` = `cash.view`); label sama dengan
  // `cash_ledger.REF_LABEL["cash_count"]`. Layar penuh = Kas & Bank › Opname Kas (tab tersembunyi; aksi Setujui / Tolak):
  // menunggu → saringan "Menunggu persetujuan"; selain itu → riwayat opname rekening itu; barisnya disorot.
  cash_count: {
    label: "Opname kas",
    perm: ["cash", "view"],
    load: loadCashCount,
    Body: CashCountPreview,
    full: (doc) => ({ view: "cash-counts", nav_id: "cash-bank", preset: doc.status === "menunggu_persetujuan"
      ? { status: "menunggu_persetujuan", sorot: doc.id }
      : { status: "", account_id: doc.account_id || "", sorot: doc.id } }),
  },
  // Meja gelombang 3 · Tugas 2 — Meja MD. Layar penuh = tujuan baris Meja MD (`ROLE_DESK_TARGET`, sama dengan baris meja).
  design_request: {
    label: "Permintaan desain",
    perm: ["design_request", "view"],
    load: loadDesignRequest,
    Body: DesignRequestPreview,
    full: (doc) => ({ ...ROLE_DESK_TARGET.design_request, focus_id: doc.id, number: doc.number }),
  },
  // Rute `GET /rnd/samples/{id}` memeriksa izin `rnd.view`.
  md_sample: {
    label: "Sample R&D",
    perm: ["rnd", "view"],
    load: loadRndSample,
    Body: RndSamplePreview,
    full: (doc) => ({ ...ROLE_DESK_TARGET.md_sample, focus_id: doc.id, number: doc.number }),
  },
  purchase_requisition: {
    label: "Permintaan pembelian",
    perm: ["purchase_requisition", "view"],
    load: loadPurchaseRequisition,
    Body: PurchaseRequisitionPreview,
    full: (doc) => ({ ...ROLE_DESK_TARGET.purchase_requisition, focus_id: doc.id, number: doc.number }),
  },
  // Nomor SPK = `mko_number` (`loadMakloonOrder` juga mengisi `number`); antrean `makloon_faktur` memakai ref_type yang sama.
  makloon_order: {
    label: "SPK makloon",
    perm: ["makloon_order", "view"],
    load: loadMakloonOrder,
    Body: MakloonOrderPreview,
    full: (doc) => ({ ...ROLE_DESK_TARGET.makloon_order, focus_id: doc.id, number: doc.mko_number || doc.number }),
  },
  // Meja gelombang 3 (Tugas 1) — persetujuan & gudang. Semua hanya-baca; aksi tetap di layar asal ("Buka layar penuh").
  // Opname (`GET /cycle-count/sessions/{id}` = `inventory.cycle_count`) → Operasi Gudang tab Opname.
  cycle_count: {
    label: "Opname stok",
    perm: ["inventory", "cycle_count"],
    load: loadCycleCount,
    Body: CycleCountPreview,
    full: (doc) => ({ ...ROLE_DESK_TARGET.cycle_count, focus_id: doc.id, number: doc.name || "" }),
  },
  // SPK inspeksi: server menerima salah satu `inspection.view` / `md_quality.view` / `qc.view` (`inspections.py` `_VIEW_ANY`).
  inspection: {
    label: "SPK inspeksi",
    perm: [["inspection", "view"], ["md_quality", "view"], ["qc", "view"]],
    load: loadInspection,
    Body: InspectionPreview,
    full: (doc) => ({ ...ROLE_DESK_TARGET.inspection, focus_id: doc.id, number: doc.number }),
  },
  // Harga khusus (`GET /price-approvals/{id}` = `price_approval.view`); dokumen tak punya nomor — nomor dari baris meja.
  price_approval: {
    label: "Persetujuan harga",
    perm: ["price_approval", "view"],
    load: loadPriceApproval,
    Body: PriceApprovalPreview,
    full: (doc) => ({ ...ROLE_DESK_TARGET.price_approval, focus_id: doc.id }),
  },
  // Retur pembelian (`GET /purchase-returns/{id}` = `purchase_return.view`).
  purchase_return: {
    label: "Retur pembelian",
    perm: ["purchase_return", "view"],
    load: loadPurchaseReturn,
    Body: PurchaseReturnPreview,
    full: (doc) => ({ ...ROLE_DESK_TARGET.purchase_return, focus_id: doc.id, number: doc.number }),
  },
  // Transfer gudang (`GET /transfers/{id}` = `transfer.view`; nomor = `code`) → Operasi Gudang tab Transfer.
  warehouse_transfer: {
    label: "Transfer gudang",
    perm: ["transfer", "view"],
    load: loadWarehouseTransfer,
    Body: WarehouseTransferPreview,
    full: (doc) => ({ ...ROLE_DESK_TARGET.warehouse_transfer, focus_id: doc.id, number: doc.number }),
  },
  // Meja Peran (tinjauan 28 Des) — Meja Gudang. Layar penuhnya diurus meja (Logistik, Operasi Gudang), jadi `full` kosong.
  shipment: { label: "Surat Jalan", perm: ["wms", "view"], load: loadShipmentLoad, Body: ShipmentLoadPreview, full: () => null },
  outbound_task: { label: "Barang keluar", trace: "picking_task", perm: ["wms", "view"], load: loadOutboundTask, Body: OutboundTaskPreview, full: () => null },
  logistics_delivery: { label: "Pengiriman", trace: "", perm: ["logistics", "view"], load: loadLogisticsDelivery, Body: LogisticsDeliveryPreview, full: () => null },
  // Retur yang barangnya dikerjakan gudang atau QC: `GET /sales-returns/{id}` menerima salah satu izin ini (`return_operator_view.READ_PERMS`)
  // dan mengirim dokumennya tanpa uang. Entri `sales_return` tetap untuk pembaca retur biasa.
  sales_return_gudang: { label: "Retur penjualan", trace: "sales_return", perm: [["sales_return", "view"], ["wms", "scan"], ["qc", "inspect"]], load: loadSalesReturn, Body: SalesReturnPreview, full: () => null },
};

export const previewFor = (docType) => (docType && Object.prototype.hasOwnProperty.call(DOC_PREVIEWS, docType) ? DOC_PREVIEWS[docType] : null);

export const canPreview = (perms, docType) => {
  const entry = previewFor(docType);
  if (!entry) return false;
  // Bentuk lama [resource, action]; bentuk "salah satu" = larik pasangan.
  return Array.isArray(entry.perm[0]) ? entry.perm.some((p) => can(perms, ...p)) : can(perms, ...entry.perm);
};
