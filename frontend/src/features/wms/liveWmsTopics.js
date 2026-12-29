// DS-T9 — topik "data seketika" per layar gudang (spec §5.8 baris Tugas gudang; putusan 13). Topik dipilih dari endpoint
// TULIS yang benar-benar mengubah data layar itu (peta server: backend/services/live_topics.py — topik dasar = segmen
// pertama path, ditambah IMPACT). `wms` sangat sibuk (hampir semua tulis gudang), jadi hanya dipakai bila data layar
// diubah oleh /api/wms/… atau oleh konfirmasi SO yang melahirkan tugas keluar (sales-orders → wms). Penerimaan lewat
// gerbang RFID tidak bersinyal (putusan 6) — layar itu terkejar muat ulang berikutnya.
// Semua layar gudang di bawah memakai `useLive(..., {anyEntity: true})` (ulasan akhir B2): daftar kerjanya lintas PT
// (tanpa parameter PT), jadi sinyal `exact` PT lain tidak dibuang di klien — datanya tetap disaring API.
export const LIVE_TOPICS_WMS = {
  // warehouse_transfers: /api/transfers (+ /api/handheld → transfers), transfer antar-PT & pembatalannya /api/interco,
  // serah-terima potong lintas gedung (cutting_service membuat TRF) /api/cutting, tinjauan gerbang /api/rfid yang
  // menerima transfer (alasan sama dengan putaway). Server kini juga menambah `transfers` + `wms` pada
  // /api/interco/transactions & /api/cutting (ulasan akhir B1, untuk C5); `interco`/`cutting` tetap didengar.
  transfers: ["transfers", "interco", "cutting", "rfid"],
  // putaway_orders + saran "siap simpan": /api/putaway-orders (+ handheld), draf otomatis dari penyelesaian barang masuk
  // /api/inbound dan SPK inspeksi /api/inspections, tinjauan gerbang & tag /api/rfid, roll transit dari terima transfer.
  putaway: ["putaway-orders", "inbound", "inspections", "rfid", "transfers"],
  // tugas keluar (wms_tasks flow outbound): /api/outbound (+ handheld), /api/wms/tasks…, SO dikonfirmasi → tugas
  // (sales-orders → wms), paket sampel diterima Admin Cutting /api/cutting, tahan bayar CBD/DP (`payment_hold`) berubah
  // lewat penerimaan pembayaran /api/ar-receipts, terima bukti bayar /api/payment-reports/{id}/terima, dan penerimaan
  // otomatis rekonsiliasi bank /api/bank-reconciliation (ulasan akhir C1).
  // DS-T17 — `rfid`: gate OUT memvalidasi SJ/tugas keluar dan mengisi bukti keluar (inventaris RFID G9).
  // C5 — izin kredit yang diputus melepas pesanan yang ditahan karena menunggak: /api/credit-overrides.
  outbound: ["outbound", "wms", "cutting", "ar-receipts", "payment-reports", "bank-reconciliation", "rfid", "credit-overrides"],
  // cek muat akhir: /api/outbound/…/loading-check (+ cek muat handheld → outbound), tag roll /api/rfid. PP-03: perjalanan yang disusun
  // logistik (/api/logistics) menyalakan tombol Kirim orang gudang yang menunggunya.
  loadingCheck: ["outbound", "rfid", "logistics"],
  // roll yang harus diambil: alokasi SO (sales-orders → wms), ambil /api/outbound (+ handheld), potong reservasi
  // /api/inventory/rolls/…/cut.
  pickList: ["outbound", "wms", "inventory"],
  // sesi opname: /api/cycle-count (+ opname handheld → cycle-count). /api/wms/… tidak menyentuh sesi opname.
  cycleCount: ["cycle-count"],
  // saldo, roll, mutasi: `inventory` (/api/inventory + dampak inbound/outbound/wms/transfers/putaway/cycle-count/rfid/
  // handheld) + keluarga yang memindah/mengubah roll tanpa topik inventory (reservasi SO & sampel, retur jual/beli,
  // inspeksi/potong MDQ, produksi, perbaikan, ember stok).
  stock: ["inventory", "sales-orders", "sample-orders", "sales-returns", "purchase-returns", "inspections",
    "production", "repair-orders", "stock"],
};

// HP gudang — daftar tugas per jenis dari /api/wms/tasks (`wms` wajar di sini: datanya memang tugas gudang).
// Jenis + `wms` (= semua /api/inbound|outbound|wms|handheld, SO → tugas, sampel → tugas), ditambah penulis wms_tasks
// tanpa topik wms: GRN & PO disetujui melahirkan tugas terima, SPK inspeksi mengubah status tugas QC, serah-terima
// potong sampel /api/cutting (server kini menambah `wms`, ulasan akhir B1), tahan bayar tugas keluar lewat
// /api/ar-receipts, /api/payment-reports (terima bukti bayar), /api/bank-reconciliation (ulasan akhir C1).
export const LIVE_TOPICS_MOBILE_TASKS = {
  inbound: ["inbound", "wms", "goods-receipts", "purchase-orders", "inspections"],
  outbound: ["outbound", "wms", "ar-receipts", "payment-reports", "bank-reconciliation", "credit-overrides"],
  sample_cut: ["wms", "cutting"],
};

// Pendaftaran awal gedung (sesi `cycle_count_sessions` mode registration). Daftar sesi: status/pembekuan hanya diubah
// rute web /api/registration/sessions/… (buat, mulai, ajukan, setujui, kembalikan, tolak). Rincian (progres per rak,
// rekonsiliasi): juga diisi tim HP — HP web lewat /api/registration/… dan C5 lewat /api/handheld/(batch|registration/…)
// (topik dasar `handheld`); disaring `ids` = id sesi supaya tulisan handheld dokumen lain tidak memuat ulang rincian.
// Server kini juga menambah `handheld` pada /api/registration (ulasan akhir B1, supaya C5 mendengar perubahan web);
// daftar tetap hanya `registration`, jadi tulisan C5 tidak memuat ulang daftar.
export const LIVE_TOPICS_REGISTRATION = {
  list: ["registration"],
  detail: ["registration", "handheld"],
};

// HP gudang — roll belum bertag (/api/rfid/untagged-rolls): roll baru & tag baru selalu lewat topik inventory
// (/api/inbound, /api/handheld/tag-writes, /api/rfid, /api/inventory).
export const LIVE_TOPICS_UNTAGGED = ["inventory"];
