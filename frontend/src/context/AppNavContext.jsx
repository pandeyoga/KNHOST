/**
 * AppNavContext (fase 3 · P1) — SATU jalur navigasi untuk tautan di dalam layar.
 *
 * KENAPA ADA: pola "gabung" (§1.1–1.2 rencana fase 3) mengganti tabel/form duplikat dengan
 * KARTU TAUTAN ke layar utama (`components/LinkCard.jsx`) dan tombol "Buka di …". Tautan itu harus
 * lewat jalur yang sama dengan sidebar (alias → layar utama, preset, sorotan menu, gerbang peran),
 * bukan `setActiveView` sendiri-sendiri. Konteks ini diberikan oleh `AppViewRouter.jsx`.
 *
 *   const { go, canOpen, openDocument } = useAppNav();
 *   if (canOpen("pdf-templates")) go("pdf-templates", { preset: { tab: "dasar" } });
 *   go("special-orders", { focus: { type: "special_order", id: so.id, number: so.number } });
 *
 *  · `go(view, { preset, tab, navId, focus })` — `view` boleh id lama (alias). `focus` → dokumen
 *    dibuka otomatis di layar tujuan (jalur `openDocument`/`focusDoc` yang sudah ada).
 *  · `canOpen(view)` — true bila peran aktif boleh membuka layar itu (menu + alias; SSOT
 *    `resolveDeepLinkTarget`). Server tetap penjaga terakhir.
 *  · `openDocument(link)` — jalur lama `{ view, nav_id, focus_type, focus_id, number, tab, preset }`.
 *
 * Di luar provider (mis. aplikasi HP): `go` tidak melakukan apa-apa dan `canOpen` selalu false —
 * LinkCard lalu tampil sebagai ringkasan baca-saja, bukan tombol mati.
 *
 * MN-T3 — pembuka bersama kartu: `openCustomerCard(id)` / `openSupplierCard(id)` menyimpan `card` = {type, id, nonce};
 * `PartyCardHost` (`features/finance/cards/partyCards.jsx`, dipasang di AppViewRouter) merendernya di atas layar mana
 * pun; `closeCard()` menutupnya. Di luar provider `cardsEnabled` = false (nama tampil sebagai teks biasa).
 */
import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import { resolveDeepLinkTarget } from "../config/navigationConfig";

const NOOP_NAV = {
  role: "",
  go: () => {},
  canOpen: () => false,
  openDocument: () => {},
  card: null,
  cardsEnabled: false,
  openCustomerCard: () => {},
  openSupplierCard: () => {},
  closeCard: () => {},
  pesanLagi: null,
  docPreview: null,
  previewsEnabled: false,
  openDocPreview: () => {},
  closeDocPreview: () => {},
  origin: null,
  goBack: () => {},
  detailBackCount: 0,
  registerDetailBack: () => () => {},
};

const AppNavContext = createContext(NOOP_NAV);

export function AppNavProvider({ role, onNavigateTo, onOpenDocument, origin = null, onGoBack, onPesanLagi, children }) {
  const [card, setCard] = useState(null);
  const [docPreview, setDocPreview] = useState(null);
  const seq = useRef(0);
  // Rincian dokumen yang sedang menampilkan tombol kembali sendiri (`DetailBack`). Selama ada, bilah layar asal
  // (`BackToOriginBar`) tidak dirender sendiri — rincian menggabungkan keduanya jadi SATU baris (cek layar 16 Nov:
  // dua "Kembali" bertumpuk membingungkan).
  const [detailBackCount, setDetailBackCount] = useState(0);
  const registerDetailBack = useCallback(() => {
    setDetailBackCount((n) => n + 1);
    return () => setDetailBackCount((n) => Math.max(n - 1, 0));
  }, []);
  const pesan = useRef(onPesanLagi);
  pesan.current = onPesanLagi;
  const bisaPesan = Boolean(onPesanLagi && resolveDeepLinkTarget("sales", role));
  const value = useMemo(() => ({
    role: role || "",
    origin: origin?.view ? origin : null,
    goBack: () => onGoBack?.(origin),
    detailBackCount,
    registerDetailBack,
    card,
    cardsEnabled: true,
    // Satu pembuka aktif (04_POLA_UI §4): membuka kartu menutup pratinjau dokumen. Sebaliknya pratinjau yang dibuka dari
    // dalam kartu tampil di atas kartu (digambar sesudahnya) dan menutupnya kembali ke kartu — `openDocPreview` tak menyentuh `card`.
    openCustomerCard: (id) => { if (id) { seq.current += 1; setDocPreview(null); setCard({ type: "customer", id, nonce: seq.current }); } },
    openSupplierCard: (id) => { if (id) { seq.current += 1; setDocPreview(null); setCard({ type: "supplier", id, nonce: seq.current }); } },
    closeCard: () => setCard(null),
    // G5-C (S15) — "Pesan lagi" di rincian pelanggan: Kasir terbuka untuk toko itu dengan barangnya sudah dicari. Kosong bila
    // akun ini tidak bisa membuka Kasir, supaya tombolnya tidak tampil sebagai tombol mati.
    pesanLagi: bisaPesan ? (customer, barang) => { setCard(null); setDocPreview(null); pesan.current?.(customer, barang); } : null,
    // Meja gelombang 2 — pratinjau dokumen di pop-up: `openDocPreview({docType, docId, number?, entityId?})`;
    // `DocPreviewHost` (`features/documents/preview/DocPreviewModal.jsx`, dipasang di AppViewRouter) merendernya.
    // Di luar penyedia `previewsEnabled` = false (`DocLink` tampil sebagai teks biasa).
    docPreview,
    previewsEnabled: true,
    openDocPreview: (target) => {
      if (target && target.docType && target.docId) { seq.current += 1; setDocPreview({ ...target, nonce: seq.current }); }
    },
    closeDocPreview: () => setDocPreview(null),
    canOpen: (view) => !!(role && view && resolveDeepLinkTarget(view, role)),
    openDocument: (link) => onOpenDocument?.(link),
    go: (view, opts = {}) => {
      if (!view) return;
      const focus = opts.focus;
      if (focus && (focus.id || focus.focus_id) && onOpenDocument) {
        onOpenDocument({
          view, nav_id: opts.navId, tab: opts.tab, preset: opts.preset,
          focus_type: focus.type || focus.focus_type, focus_id: focus.id || focus.focus_id,
          number: focus.number || "",
        });
        return;
      }
      onNavigateTo?.(view, { preset: opts.preset, tab: opts.tab, navId: opts.navId });
    },
  }), [role, onNavigateTo, onOpenDocument, card, docPreview, origin, onGoBack, detailBackCount, registerDetailBack, bisaPesan]);
  return <AppNavContext.Provider value={value}>{children}</AppNavContext.Provider>;
}

export const useAppNav = () => useContext(AppNavContext);

export default AppNavContext;
