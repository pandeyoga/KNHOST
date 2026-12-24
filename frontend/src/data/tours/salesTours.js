/**
 * Sales & Order tour definitions (used by tourDefinitions.js).
 * See tourDefinitions.js for the step-schema documentation.
 */

export const createSalesOrder = {
  id: "create-sales-order",
  name: "Create Sales Order",
  description: "Panduan langkah demi langkah membuat pesanan penjualan dari POS",
  roles: ["admin", "sales"],
  steps: [
    {
      before: "nav-sales-button",
      target: "nav-sales-button",
      title: "Buka Sales POS",
      content: "Mulai dari menu Sales POS di sidebar. Tour akan otomatis membuka halaman ini.",
      placement: "right",
    },
    {
      target: "customer-select",
      title: "Pilih Pelanggan",
      content: "Pilih customer dari dropdown. Jika belum ada, gunakan form 'Buat Customer' di bawahnya.",
      placement: "left",
    },
    {
      target: "product-grid",
      title: "Pilih Produk",
      content: "Klik salah satu produk di grid POS untuk menambahkannya ke keranjang dengan qty default 1 meter.",
      placement: "top",
    },
    {
      target: "cart-panel",
      title: "Review Keranjang",
      content: "Keranjang menampilkan semua produk yang dipilih beserta total. Anda bisa adjust qty atau hapus item.",
      placement: "left",
    },
    {
      target: "submit-sales-order-button",
      title: "Kirim Pesanan",
      content: "Klik 'Reserve & Submit' untuk membuat sales order. Status awal: Waiting Approval.",
      placement: "top",
    },
  ],
};

export const approveOrder = {
  id: "approve-order",
  name: "Approve Sales Order",
  description: "Cara menyetujui pesanan penjualan yang masuk",
  roles: ["admin", "manager"],
  steps: [
    {
      before: "nav-orders-button",
      target: "nav-orders-button",
      title: "Buka Menu Orders",
      content: "Buka modul Orders dari sidebar untuk melihat semua sales order.",
      placement: "right",
    },
    {
      target: "orders-toolbar",
      title: "Saring daftar pesanan",
      content: "Pilih tahap untuk melihat pesanan yang masih perlu diproses.",
      placement: "bottom",
    },
    {
      target: "orders-search-input",
      title: "Cari Pesanan (Opsional)",
      content: "Gunakan search untuk filter cepat berdasarkan nomor order, customer, atau produk.",
      placement: "bottom",
    },
    {
      target: "[data-testid^='order-card-']",
      title: "Pilih Pesanan",
      content: "Klik salah satu order pada tabel untuk membuka detail di panel kanan.",
      placement: "right",
      optional: true,
    },
    {
      target: "order-detail-panel",
      title: "Tinjau & Setujui",
      content: "Cek detail order (customer, items, total). Jika status 'Waiting Approval', tombol Approve akan muncul di panel ini.",
      placement: "left",
      optional: true,
    },
  ],
};

export const orderDashboard = {
  id: "order-dashboard",
  name: "Dasbor Penjualan",
  description: "Cara membaca angka penjualan dan membandingkannya",
  roles: ["admin", "manager", "sales"],
  steps: [
    {
      before: "nav-sales-dashboard",
      target: "nav-sales-dashboard",
      title: "Buka Dasbor Penjualan",
      content: "Pilih Dasbor Penjualan di menu Penjualan.",
      placement: "right",
    },
    {
      target: "penjualan-saringan",
      title: "Pilih tanggal dan pembanding",
      content: "Pilih bulan ini, bulan lalu, kuartal, tahun, atau tanggal bebas. Tombol Saringan membatasi ke pelanggan, barang, kota, atau sales tertentu.",
      placement: "bottom",
    },
    {
      target: "penjualan-kartu",
      title: "Angka utama",
      content: "Pesanan adalah nilai pesanan tanpa PPN dan tanpa pesanan batal. Terkirim adalah nilai barang yang sudah dikirim, dikurangi retur. Klik kartu untuk melihat dokumen pembentuknya.",
      placement: "bottom",
    },
    {
      target: "penjualan-grafik",
      title: "Grafik",
      content: "Garis biru adalah periode yang dipilih, garis abu putus-putus adalah pembandingnya. Klik titik untuk melihat pesanan tanggal itu.",
      placement: "top",
    },
    {
      target: "penjualan-rincian",
      title: "Rincian",
      content: "Lihat penjualan menurut pelanggan, barang, kota, atau sales. Klik baris untuk melihat pesanannya.",
      placement: "top",
    },
  ],
};
