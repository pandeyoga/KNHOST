/**
 * mobileTabs — SATU daftar tab bawah aplikasi HP (rancangan Des 2026, `unduhan/rencana-hp`).
 *
 * Cara kerja:
 *  · `KATALOG_TAB_HP` = isi yang mungkin menjadi tab. Dua macam:
 *      – layar HP sendiri (tanpa `buka`): isinya diberikan aplikasinya lewat `susunTab(user, isi)`; tampil bila akun
 *        memegang SALAH SATU `izin`;
 *      – layar bersama (`buka: { view }`): layar yang sama dengan komputer; tampil bila menunya boleh dibuka akun itu
 *        (`resolveDeepLinkTarget` — menu + izin server + menu tersembunyi, aturan yang sama dengan bilah sisi).
 *  · `TAB_PER_HALAMAN_AWAL` = urutan calon tab menurut halaman awal akun (sifat peran, bukan nama peran; peran kustom
 *    mewarisinya). Tab yang izinnya tidak dipegang gugur sendiri. Yang tidak punya baris memakai `TAB_UMUM`.
 *  · Paling banyak 4 + "Lainnya". Menambah tab = menambah satu baris di katalog lalu menyebut namanya di urutan.
 */
import { BarChart3, Boxes, ClipboardCheck, ClipboardList, FlaskConical, Gauge, Home, Images, Inbox, ListTodo, Package, PackageCheck,
  Palette, RotateCcw, ScanLine, SearchCheck, ShoppingCart, Sparkles, Store, Truck, Users, Wallet } from "lucide-react";
import { can } from "../../config/roles";
import { resolveDeepLinkTarget } from "../../config/navigationConfig";
import { homeViewOf, mobileAppKind } from "./mobileLayout";

export const MAX_TAB_KERJA = 4;

export const KATALOG_TAB_HP = {
  // Penjualan
  home: { label: "Beranda", icon: Home },
  catalog: { label: "Katalog", icon: Store, izin: [["product", "view"]] },
  cart: { label: "Keranjang", icon: ShoppingCart, izin: [["order", "create"]] },
  orders: { label: "Pesanan", icon: ClipboardList, izin: [["order", "view"]] },
  // Persetujuan, angka, tanya data
  queue: { label: "Persetujuan", icon: Inbox, izin: [["price_approval", "approve"], ["order", "approve"], ["approval", "view"]] },
  kpi: { label: "Ringkas", icon: Gauge },
  tanya: { label: "Tanya", icon: Sparkles, izin: [["ai", "view"]] },
  pesanan: { label: "Pesanan", icon: ClipboardList, buka: { view: "orders" } },
  // Gudang
  "meja-gudang": { label: "Meja", icon: ClipboardCheck, buka: { view: "warehouse-admin-desk" } },
  inbound: { label: "Masuk", icon: PackageCheck, izin: [["wms", "view"]] },
  outbound: { label: "Keluar", icon: ClipboardList, izin: [["wms", "view"]] },
  scan: { label: "Pindai", icon: ScanLine, izin: [["wms", "view"]] },
  stok: { label: "Stok", icon: Boxes, buka: { view: "operations", tab: "stok" } },
  // Mutu
  kedatangan: { label: "Kedatangan", icon: PackageCheck, buka: { view: "qc-inspection" } },
  spk: { label: "SPK", icon: SearchCheck, buka: { view: "inspections" } },
  retur: { label: "Retur", icon: RotateCcw, buka: { view: "returns" } },
  // Sopir
  delivery: { label: "Hari ini", icon: Truck, izin: [["logistics", "view"]] },
  kiriman: { label: "Semua", icon: ListTodo, buka: { view: "logistics" } },
  // MD, desain, sample
  desk: { label: "Meja", icon: ClipboardList },
  sample: { label: "Sample", icon: FlaskConical },
  design: { label: "Desain", icon: Palette },
  products: { label: "Produk", icon: Package },
  permintaan: { label: "Permintaan saya", icon: Palette, buka: { view: "design-requests" } },
  galeri: { label: "Galeri", icon: Images, buka: { view: "rnd-designs" } },
  "meja-sample": { label: "Meja sample", icon: FlaskConical, buka: { view: "sample-admin-desk" } },
  pelanggan: { label: "Pelanggan", icon: Users, buka: { view: "customers-crm" } },
  pengiriman: { label: "Pengiriman", icon: Truck, buka: { view: "logistics" } },
  // Keuangan
  "meja-keuangan": { label: "Hari ini", icon: BarChart3, buka: { view: "finance-desk" } },
  "uang-masuk": { label: "Uang masuk", icon: Wallet, buka: { view: "collection-worklist" } },
};

const TAB_UMUM = ["queue", "kpi", "pesanan", "tanya"];
export const TAB_PER_HALAMAN_AWAL = {
  "sales-home": ["home", "catalog", "cart", "orders"],
  "sales-admin-desk": [{ id: "home", label: "Meja", icon: ClipboardCheck }, "catalog", "cart", "orders"],
  "md-desk": ["desk", "sample", "design", "products"],
  operations: ["inbound", "outbound", "scan", "stok"],
  "warehouse-admin-desk": ["meja-gudang", "inbound", "outbound", "scan"],
  inspections: ["kedatangan", "spk", { id: "scan", izin: [["qc", "view"], ["md_quality", "view"], ["wms", "view"]] }, "retur"],
  logistics: ["delivery", "kiriman"],
  "design-requests": ["permintaan", "galeri"],
  "sample-admin-desk": ["meja-sample", "pelanggan", "pengiriman"],
  "finance-desk": ["meja-keuangan", "uang-masuk", "queue", "tanya"],
};
/** Peran di aplikasi umum yang memang memutus sesuatu (mis. peran kustom) selalu punya pintu Persetujuan. */
const IZIN_PEMUTUS = [["price_approval", "approve"], ["approval", "view"]];

/** Tab kerja (≤ 4, tanpa "Lainnya") milik satu akun: `[{ id, label, icon, buka? }]`; `buka` = `{ nav, view, tab? }`.
 *  Izin belum termuat → tab layar HP tetap tampil (server yang menjaga datanya). */
export function tabHp(user) {
  const { role, permissions: perms } = user || {};
  const pegang = (izin) => izin.some(([m, a]) => can(perms, m, a));
  const urut = (TAB_PER_HALAMAN_AWAL[homeViewOf(role)] || TAB_UMUM).map((t) => (typeof t === "string" ? { id: t } : t));
  if (urut.length < MAX_TAB_KERJA && !urut.some((t) => t.id === "queue") && mobileAppKind(role) === "ops" && perms && pegang(IZIN_PEMUTUS)) {
    urut.push({ id: "queue" });
  }
  return urut.map((t) => ({ ...KATALOG_TAB_HP[t.id], ...t })).map((t) => {
    if (!t.buka) return !t.izin || !perms || pegang(t.izin) ? t : null;
    const tuju = resolveDeepLinkTarget(t.buka.view, role);
    return tuju ? { ...t, buka: { nav: tuju.navId, tab: tuju.tab, ...t.buka } } : null;
  }).filter(Boolean).slice(0, MAX_TAB_KERJA);
}

/** Tab satu aplikasi HP: daftar di atas + isinya. `isi[id]` = `{ render, badge?, flush?, … }`; tab tanpa isi dan tanpa
 *  `buka` gugur. Isi yang tidak menjadi tab tetap bisa dibuka (`tersembunyi`), mis. Ringkas dari menu Lainnya.
 *  `tukar` = `{ dari, ke }`: satu tab diganti tab lain untuk tempat kerja tertentu (Transit: Keluar → Pengiriman; gudang yang mengirim langsung:
 *  Stok → Pengiriman), hanya bila layar gantinya memang boleh dibuka akun itu.
 *  Aplikasi yang memberi isi untuk tab layar bersama (mis. Stok di aplikasi gudang) memakai layarnya sendiri. */
export function susunTab(user, isi, tukar = null) {
  const pasang = (t) => { const { buka, ...sisa } = t; return isi[t.id] ? { ...sisa, ...isi[t.id] } : t; };
  const urut = tabHp(user);
  const pilih = tukar && isi[tukar.ke] && !urut.some((t) => t.id === tukar.ke) ? urut.map((t) => (t.id === tukar.dari ? { id: tukar.ke, ...KATALOG_TAB_HP[tukar.ke] } : t)) : urut;
  const tampil = pilih.filter((t) => t.buka || isi[t.id]).map(pasang);
  const ada = new Set(tampil.map((t) => t.id));
  return [...tampil, ...Object.keys(isi).filter((id) => !ada.has(id)).map((id) => ({ ...pasang({ id, ...KATALOG_TAB_HP[id] }), tersembunyi: true }))];
}
