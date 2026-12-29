/**
 * WMS / Operations tour definitions (used by tourDefinitions.js).
 * See tourDefinitions.js for the step-schema documentation.
 */

export const processInbound = {
  id: "process-inbound",
  name: "Menerima barang masuk",
  description: "Cara menerima barang masuk dari supplier",
  roles: ["admin", "warehouse"],
  steps: [
    {
      before: "nav-operations-button",
      target: "nav-operations-button",
      title: "Buka Operasi Gudang",
      content: "Semua pekerjaan gudang ada di menu ini.",
      placement: "right",
    },
    {
      before: "hub-tab-goods-receipts",
      target: "hub-tab-goods-receipts",
      title: "Tab Barang Masuk",
      content: "Pilih tab Barang Masuk; tugas scan per PO (mode lama) ada di sub-tab Scan Terima PO.",
      placement: "bottom",
    },
    {
      target: "[data-testid^='inbound-task-']",
      title: "Pilih Tugas PO",
      content: "Klik PO yang barangnya sudah datang. Jendela penerimaannya terbuka.",
      placement: "right",
      optional: true,
    },
    {
      title: "Pindai dan simpan",
      content: "Isi jumlah yang diterima beserta lot dan rollnya, lalu simpan. Kamera bisa dipakai untuk memindai barcode.",
      placement: "center",
    },
  ],
};

export const processOutbound = {
  id: "process-outbound",
  name: "Mengambil dan mengirim barang",
  description: "Cara memenuhi pesanan penjualan dari gudang",
  roles: ["admin", "warehouse"],
  steps: [
    {
      before: "nav-operations-button",
      target: "nav-operations-button",
      title: "Buka Operasi Gudang",
      content: "Semua pekerjaan gudang ada di menu ini.",
      placement: "right",
    },
    {
      before: "hub-tab-wms-outbound",
      target: "hub-tab-wms-outbound",
      title: "Tab Barang Keluar",
      content: "Semua pesanan yang sudah disetujui dan perlu diambil dari rak ada di sini.",
      placement: "bottom",
    },
    {
      target: "[data-testid^='pl-wh']",
      title: "Pilih picking list",
      content: "Satu picking list berisi barang satu gudang untuk satu kiriman. Klik untuk melihat rollnya, urut menurut rak.",
      placement: "right",
      optional: true,
    },
    {
      title: "Ambil, lalu Bawa ke Transit",
      content: "Pindai roll yang diambil, lalu tekan Bawa ke Transit sebelum barangnya lewat gerbang. Di gudang yang mengirim langsung, barangnya tampil sendiri di Pengiriman, tab Siap dimuat.",
      placement: "center",
    },
  ],
};

export const inventoryManagement = {
  id: "inventory-management",
  name: "Mengecek stok",
  description: "Cara cek dan kelola stok persediaan",
  roles: ["admin", "warehouse", "manager"],
  steps: [
    {
      before: "nav-stock-atp-button",
      target: "nav-stock-atp-button",
      title: "Buka Stok Barang",
      content: "Semua stok dilihat dari menu ini, bagian Stok.",
      placement: "right",
    },
    {
      target: "stok-kartu",
      title: "Tujuh kartu stok",
      content: "Tersedia bisa dipesan sekarang. Dipesan dan Keep sudah untuk pesanan. Tekan satu kartu untuk menyaring daftarnya.",
      placement: "bottom",
    },
    {
      target: "stok-cari",
      title: "Cari barang",
      content: "Cari nama barang, kode, atau nomor roll. Tekan barangnya untuk melihat rollnya.",
      placement: "bottom",
    },
    {
      target: "location-scope-bar-trigger",
      title: "Pilih gudang",
      content: "Gudang dipilih di bilah atas. Semua daftar di menu ini mengikutinya.",
      placement: "bottom",
    },
  ],
};
