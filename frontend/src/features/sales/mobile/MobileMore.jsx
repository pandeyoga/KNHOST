import { Users, RotateCcw, FileStack, Tags, ChevronRight, ArrowLeft, Target, Sparkles, BarChart3, Scissors, Wallet, FileEdit } from "lucide-react";
import { isSalesAdminLayout, salesMenuRole } from "../../mobile/mobileLayout";
import TanyaKnView from "../../tanya/TanyaKnView";
import MobileAmendments from "./MobileAmendments";
import { useEffect, useLayoutEffect } from "react";
import { useSubhalaman } from "./subpageBack";
import MoreSection from "./MoreSection";
import { menuLengkap } from "../../mobile/MenuHp";
import { can } from "../../../config/roles";

// Posisi scroll daftar Lainnya diingat selama aplikasi terbuka (kembali dari sub-halaman / pindah tab).
const MORE_SCROLL = { y: 0 };
const scroller = () => document.querySelector(".m-main");
import MobileCustomers from "./MobileCustomers";
import MobileLeads from "./MobileLeads";
import { MobileReturns, MobileSpecialOrders, MobilePricelist } from "./MobileSalesNative";
import MobilePendingQueue from "./MobilePendingQueue";
import { BadgePercent, MapPin, Boxes, ArrowLeftRight, ShieldQuestion, Images } from "lucide-react";
import { MobileVisits } from "./MobileFieldViews";
import StokHp from "../../stok/StokHp";
import MobileCollectionTargets from "./MobileCollectionTargets";
import DasborPenjualan from "../dashboard/DasborPenjualan";
import InternalRequestsView from "../../internal_requests/InternalRequestsView";
import MobileAccountMenu from "../../mobile/MobileAccountMenu";
import { MobileSampleOrders, MobileApprovalWatch } from "./MobileExtraViews";
import PriceApprovals from "../PriceApprovals";
import EkatalogView from "../ekatalog/EkatalogView";

const MENU = [
  { id: "tanya", label: "Tanya KN", desc: "Laporan instan & tanya data penjualan Anda", icon: Sparkles },
  { id: "visits", label: "Kunjungan Sales", desc: "Rencana mingguan, masuk/keluar toko, tindak lanjut", icon: MapPin, izin: ["customer", "view"] },
  { id: "internal", label: "Permintaan Internal (PIN)", desc: "Minta barang dari PT lain saat stok kurang", icon: ArrowLeftRight },
  { id: "price-status", label: "Harga khusus", desc: "Ajukan harga nego dan lihat keputusannya", icon: BadgePercent },
  { id: "sample-orders", label: "Pesanan Sample", desc: "Sample kain gratis / berbayar & statusnya", icon: Scissors },
  { id: "approvals", label: "Pantau Persetujuan", desc: "Dokumen menunggu keputusan manajer (hanya-lihat)", icon: ShieldQuestion, roles: ["sales_admin"] },
  { id: "stock", label: "Stok", desc: "Yang tersedia, di jalan, dan akan datang", icon: Boxes },
  // G5-A — id lama dipertahankan (tautan & tombol "Dasbor" di tab Pesanan); isinya = layar Dasbor Penjualan yang sama dengan komputer.
  { id: "order-dashboard", label: "Dasbor Penjualan", desc: "Grafik, pembanding, per pelanggan & barang, unduh Excel/PDF", icon: BarChart3, izin: ["sales_dashboard", "view"] },
  { id: "collection", label: "Penagihan & Target", desc: "Pengingat tagih, follow-up, target, komisi & peringkat", icon: Wallet },
  { id: "ekatalog", label: "E-katalog", desc: "Kirim pilihan kain ke pelanggan lewat tautan atau PDF", icon: Images, izin: ["ekatalog", "view"] },
  { id: "leads", label: "Prospek (Lead)", desc: "Catat calon pelanggan, geser tahap, jadikan pelanggan", icon: Target },
  { id: "crm", label: "Pelanggan (CRM)", desc: "Kelola pelanggan & insentif", icon: Users },
  { id: "returns", label: "Retur Penjualan", desc: "Pengajuan & status retur", icon: RotateCcw },
  { id: "special", label: "Pesanan khusus", desc: "Warna, motif, atau kain yang belum ada di katalog", icon: FileStack },
  // UAT 24 Okt (audit UI tahap 2) — G2-30: deskripsi sesuai isi layar (pilih pelanggan → harga efektif).
  { id: "pricelist", label: "Daftar Harga", desc: "Harga efektif per pelanggan", icon: Tags },
  { id: "amendments", label: "Ubah pesanan", desc: "Ganti barang, warna, jumlah, alamat, atau tanggal, dan lihat riwayatnya", icon: FileEdit },
];

const GROUPS = [
  { id: "assist", label: "Asisten & laporan", items: ["tanya"], open: true },
  { id: "admin", label: "Admin Sales", items: ["approvals", "internal"], open: true, roles: ["sales_admin"] },
  { id: "orders", label: "Pesanan & harga", items: ["amendments", "special", "sample-orders", "returns", "price-status", "pricelist"], open: true },
  { id: "customers", label: "Pelanggan & lapangan", items: ["order-dashboard", "crm", "ekatalog", "collection", "leads", "visits"], open: true },
  { id: "stock", label: "Stok & pemenuhan", items: ["stock", "internal"], open: true },
];
// Menu & grup layar HP sales (MENU/GROUPS) tidak punya `nav` — cukup cek peran. Dulu ikut disaring `allowed`
// (yang mewajibkan `nav` di sidebar) sehingga SEMUA menu HP sales hilang (Retur, Pesanan Sample, Pesanan Khusus,
// Minta Harga Khusus, …) — cek UI UAT v3 (2026-10-22).
// PR-T7 — `roles:` di MENU/GROUPS = rancangan menu HP (seperti navStructure), dicocokkan dengan peran
// RANCANGAN dari halaman awal peran (Admin Sales / Sales), supaya peran kustom berperan dasar ikut mendapat menunya.
const roleOk = (item, role) => !item.roles || item.roles.includes(salesMenuRole(role));   // tata-letak: menu HP sales per rancangan peran
const TITLES = { tanya: "Tanya KN", amendments: "Ubah pesanan", leads: "Prospek (Lead)", crm: "Pelanggan (CRM)", returns: "Retur Penjualan", special: "Pesanan khusus", pricelist: "Daftar Harga",
  visits: "Kunjungan Sales", stock: "Stok Barang", collection: "Penagihan & Target", "order-dashboard": "Dasbor Penjualan", internal: "Permintaan Internal", "price-status": "Harga khusus",
  "sample-orders": "Pesanan Sample", approvals: "Pantau Persetujuan", ekatalog: "E-katalog" };

// Fase 3 · P7 (D-26) — layar yang SUDAH punya layar HP di menu ini tidak diulang di daftar menu lengkap.
// view hub → id layar HP (MENU) atau "tab" (tab bawah aplikasi HP); hanya dibuang bila layar HP itu tampil untuk peran.
const HP_EQUIV = { orders: "tab", amendments: "amendments", "internal-requests": "internal", "customers-crm": "crm", "crm-leads": "leads",
  "sales-dashboard": "order-dashboard", "hr-visits": "visits", "cs-price-list": "pricelist", "inventory-board": "stock", "stock-atp": "stock", "tanya-kn": "tanya", ekatalog: "ekatalog", "price-approvals": "price-status" };
// S-14 — layar komputer untuk pekerjaan yang sudah punya layar HP: tidak diulang di daftar, tetapi tetap ketemu lewat "Cari menu".
const VERSI_KOMPUTER = { sales: "tab", "special-orders": "special", "sample-orders": "sample-orders", returns: "returns" };
const tampilDiHp = (id, role) => {
  if (!id) return false;
  if (id === "tab") return true;
  const m = MENU.find((x) => x.id === id);
  return !!m && roleOk(m, role);
};
export const hasHpScreen = (view, role) => {
  return tampilDiHp(HP_EQUIV[view], role);
};
const versiKomputer = (view, role) => tampilDiHp(VERSI_KOMPUTER[view], role);
/** Menu komputer peran ini yang belum punya layar HP sales → dibuka sebagai layar bersama. */
export const fullViewsFor = (role) => menuLengkap(role, (v) => hasHpScreen(v, role)).flatMap((g) => g.items);

export default function MobileMore({ onOpenOrder, user, selectedEntity, entities, onLogout, onForceDesktop, sub, setSub, onOpenFull, orders, onRefresh, subParam, onStartOrder, onPesanBarang, onCatalog, onSampel }) {
  useLayoutEffect(() => {
    const el = scroller();
    if (!el) return undefined;
    if (sub) { el.scrollTo(0, 0); return undefined; }
    el.scrollTo(0, MORE_SCROLL.y);
    const raf = requestAnimationFrame(() => el.scrollTo(0, MORE_SCROLL.y));   // sesudah grup terbuka ter-render
    return () => cancelAnimationFrame(raf);
  }, [sub]);
  useEffect(() => {
    if (sub) return undefined;
    const el = scroller();
    const save = () => { MORE_SCROLL.y = el?.scrollTop || 0; };
    el?.addEventListener("scroll", save, { passive: true });
    return () => el?.removeEventListener("scroll", save);
  }, [sub]);
  const kembali = () => setSub(null);
  const diKepala = useSubhalaman(TITLES[sub] || "", kembali, !!sub);   // judul & panah kembali di kepala layar HP
  const role = user?.role;
  const berizin = (m) => !m.izin || can(user?.permissions, ...m.izin);
  const shownIds = new Set();
  if (sub) {
    return (
      <div data-testid={`mobile-sub-${sub}`} className="-mx-3.5 -mt-3.5">
        {!diKepala && (
          <div className="m-subpage-head">
            <button type="button" className="m-subpage-back" data-testid="mobile-sub-back" onClick={kembali}><ArrowLeft size={17} /> Kembali</button>
            <span className="m-subpage-title">{TITLES[sub]}</span>
          </div>
        )}
        <div className="m-subpage-body">
          {sub === "tanya" && <TanyaKnView selectedEntity={selectedEntity} entities={entities} />}
          {sub === "amendments" && <MobileAmendments orders={orders} user={user} onRefresh={onRefresh} />}
          {sub === "visits" && <MobileVisits user={user} selectedEntity={selectedEntity} />}
          {sub === "collection" && <MobileCollectionTargets selectedEntity={selectedEntity} />}
          {sub === "order-dashboard" && <DasborPenjualan key={selectedEntity} user={user} onOpenOrder={onOpenOrder} />}
          {sub === "stock" && <StokHp user={user} selectedEntity={selectedEntity} onPesan={onPesanBarang} />}
          {sub === "leads" && <MobileLeads user={user} />}
          {sub === "crm" && <MobileCustomers selectedEntity={selectedEntity} user={user} onRefresh={onRefresh} onStartOrder={onStartOrder} />}
          {sub === "returns" && <MobileReturns user={user} initialOrder={subParam?.order || null} focusId={subParam?.id || null} />}
          {sub === "internal" && <InternalRequestsView currentUser={user} selectedEntity={selectedEntity} focusId={subParam?.id || ""} />}
          {sub === "price-status" && <div className="m-price-approvals"><PriceApprovals currentUser={user} /></div>}
          {sub === "sample-orders" && <MobileSampleOrders canCancel={(user?.permissions?.sample_order || []).includes("cancel")} onBuat={onSampel || onCatalog} />}
          {sub === "approvals" && <MobileApprovalWatch />}
          {sub === "ekatalog" && <EkatalogView currentUser={user} selectedEntity={selectedEntity} bukaForm={subParam?.customer ? { customer: subParam.customer } : null} />}
          {sub === "special" && <MobileSpecialOrders user={user} focusId={subParam?.id || null} />}
          {sub === "pricelist" && <MobilePricelist selectedEntity={selectedEntity} />}
        </div>
      </div>
    );
  }

  return (
    <div data-testid="mobile-more">
      {/* L-09 — menu lengkap, profil, push/pasang, SATU "Tampilan desktop" (D-26) & Keluar = MobileAccountMenu. */}
      <MobileAccountMenu user={user} onOpenFull={onOpenFull} onForceDesktop={onForceDesktop} onLogout={onLogout} header={<MobilePendingQueue />}
        kecuali={(v) => hasHpScreen(v, role)} kembar={(v) => versiKomputer(v, role)}
        menuHp={MENU.filter((m) => roleOk(m, role) && berizin(m)).map((m) => ({ id: m.id, label: m.label, onOpen: () => setSub(m.id) }))}
        footer={`Kain Nusantara Mobile ${isSalesAdminLayout(role) ? "Admin Sales" : "Sales"}`}>
        {GROUPS.filter((g) => roleOk(g, role)).map((g) => {
          // Satu menu hanya tampil sekali (grup pertama yang memuatnya) — testid tetap unik.
          const items = g.items.map((id) => MENU.find((m) => m.id === id)).filter((m) => m && roleOk(m, role) && berizin(m) && !shownIds.has(m.id));
          items.forEach((m) => shownIds.add(m.id));
          if (!items.length) return null;
          return (
            <MoreSection key={g.id} id={g.id} title={g.label} count={items.length} defaultOpen={g.open}>
              {items.map((m) => {
                const Icon = m.icon;
                return (
                  <button key={m.id} data-testid={`mobile-more-${m.id}`} onClick={() => setSub(m.id)} className="m-list-row m-press min-h-touch w-full text-left">
                    <Icon size={20} className="shrink-0 text-kn-action" aria-hidden="true" />
                    <div className="min-w-0 flex-1">
                      <p className="kn-hp-info">{m.label}</p>
                      <p className="kn-hp-support">{m.desc}</p>
                    </div>
                    <ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />
                  </button>
                );
              })}
            </MoreSection>
          );
        })}
      </MobileAccountMenu>
    </div>
  );
}
