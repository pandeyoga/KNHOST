/**
 * docLoaders (Meja gelombang 2) — pemuat dokumen untuk pratinjau, TANPA mengimpor isi (`bodies/*`) maupun registri.
 * Registri dan isi pratinjau yang perlu memuat dokumen lain (mis. kontrabon → faktur) sama-sama mengimpor modul ini,
 * sehingga urutan impor tidak lagi berpengaruh (tidak ada siklus registri ↔ isi).
 */
import axios, { API } from "../../../services/apiClient";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import { getSampleOrder } from "../../samples/sampleApi";

/** Pemuat standar: GET `${API}${path}/{id}` dengan PT dokumen diingat lebih dulu. */
export const loadDoc = (path) => async (id, { entityId } = {}) => {
  if (entityId) rememberDocEntities([{ id, entity_id: entityId }]);
  const res = await axios.get(`${API}${path}/${id}`);
  return res.data;
};

/** Dokumen pembelian/kas memakai nama kolom nomor sendiri (`bill_number`, `po_number`); judul pop-up membaca `number`. */
export const loadBernomor = (path, field) => {
  const muat = loadDoc(path);
  return async (id, opts) => {
    const d = await muat(id, opts);
    return d && !d.number && d[field] ? { ...d, number: d[field] } : d;
  };
};

export const loadSalesOrder = loadDoc("/sales-orders");
export const loadVendorBill = loadBernomor("/vendor-bills", "bill_number");
export const loadPurchaseOrder = loadBernomor("/purchase-orders", "po_number");
export const loadArReceipt = loadDoc("/ar-receipts");
export const loadContraBon = loadDoc("/contra-bons");
export const loadSalesReturn = loadDoc("/sales-returns");
// Meja gelombang 3 (T3) — pesanan sample: `GET /sample-orders/{id}` (izin `sample_order.view`; peran Sample tak perlu `order.view`).
// Satu pemuat dengan layar Sample: `samples/sampleApi.getSampleOrder` (arah ketergantungan pratinjau → API fitur).
export const loadSampleOrder = getSampleOrder;
export const loadSpecialOrder = loadDoc("/special-orders");
export const loadInternalRequest = loadDoc("/internal-requests");
// Kas & Bank bagian 1 (Tugas 6) — Pindah Dana: dokumen + kas-kasnya + penilaian kontrol untuk pembuka.
export const loadFundTransfer = loadDoc("/fund-transfers");
// Kas & Bank bagian 2 (Tugas 4) — pengajuan kas keluar manual: pengajuan + kas yang terbit + penilaian kontrol pembuka.
export const loadCashOutRequest = loadDoc("/cash-out-requests");
// Kas & Bank bagian 3 (Tugas 4b) — opname kas: opname + kas penyesuaian + penilaian kontrol pembuka.
export const loadCashCount = loadDoc("/cash-counts");
// Meja gelombang 3 · Tugas 2 — Meja MD (urut abjad): permintaan desain, SPK makloon, sample R&D, PR.
export const loadDesignRequest = loadDoc("/design-requests");
export const loadMakloonOrder = loadBernomor("/makloon-orders", "mko_number");
export const loadRndSample = loadDoc("/rnd/samples");
export const loadPurchaseRequisition = loadDoc("/purchase-requisitions");
// Meja gelombang 3 (Tugas 1) — persetujuan & gudang. Transfer memakai kolom nomor `code`; opname tak punya nomor (baris meja membawanya).
export const loadCycleCount = loadDoc("/cycle-count/sessions");
export const loadInspection = loadDoc("/inspections");
export const loadPriceApproval = loadDoc("/price-approvals");
export const loadPurchaseReturn = loadDoc("/purchase-returns");
export const loadWarehouseTransfer = loadBernomor("/transfers", "code");
// Meja Peran (tinjauan 28 Des) — rincian Meja Gudang: Surat Jalan per muatan, tugas barang keluar beserta rollnya, pengiriman beserta manifestnya.
export const loadShipmentLoad = async (id, { entityId } = {}) => {
  if (entityId) rememberDocEntities([{ id, entity_id: entityId }]);
  const [muatan] = (await axios.get(`${API}/shipments/loads`, { params: { shipment_id: id } })).data || [];
  return muatan ? { ...muatan, number: muatan.shipment_no } : null;
};
export const loadOutboundTask = async (id, { entityId } = {}) => {
  if (entityId) rememberDocEntities([{ id, entity_id: entityId }]);
  const d = (await axios.get(`${API}/outbound/tasks/${id}/pick-list`)).data;
  return { ...d, id, number: d?.tugas?.order_number || "" };
};
const muatPengiriman = loadDoc("/logistics/deliveries");
export const loadLogisticsDelivery = async (id, opsi) => {
  const [d, m] = await Promise.all([muatPengiriman(id, opsi), axios.get(`${API}/logistics/deliveries/${id}/manifest`)]);
  return { ...d, manifest: m.data };
};
