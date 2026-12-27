import { can } from "../../config/roles";
import { homeViewOf } from "./mobileLayout";
import { susunTab } from "./mobileTabs";
import { useCallback, useEffect, useState } from "react";
import { BarChart3 } from "lucide-react";
import Button from "../../components/Button";
import axios, { API } from "../../services/apiClient";
import TanyaKnView from "../tanya/TanyaKnView";
import MobileShell from "./MobileShell";
import MobileAccountMenu from "./MobileAccountMenu";
import MobileApprovalInbox, { usePendingApprovals } from "./MobileApprovalInbox";
import MobileRoleSummary, { roleSummaryKind } from "./MobileRoleSummary";
import { apiErrorText, isForbiddenError } from "../../utils/apiError";
import { canSeeMatrix } from "../approvals/inboxTabs";
import { resolveDeepLinkTarget } from "../../config/navigationConfig";
import RingkasHp from "./RingkasHp";
import { tautanBaris, useAntreanHp } from "./persetujuanHp";
import { decisionTarget, linkView } from "./notifText";
import { notifDocTarget } from "../notifications/notifDocTarget";
import { useLive } from "../../hooks/useLive";   // DS-T9 — antrean lintas tahap seketika

/**
 * Fase 3 · P7 (D-06 HP) — antrean lintas tahap (`/approvals/my-queue`: ACC desain, ACC sample, PR, PO custom, klaim
 * makloon) TANPA dokumen yang sudah tampil di daftar keputusan HP di atasnya (PO custom yang ada di daftar pesanan
 * khusus). Tiap dokumen punya "Buka layar lengkap": Pusat Persetujuan › Matriks divisi (peran yang dulu membuka
 * Persetujuan Saya) atau layar kerja tahapnya.
 */
export const dedupQueue = (items, specials) => {
  const shown = new Set((specials || []).map((s) => s.id));
  return (items || []).filter((it) => !(it.stage === "po_custom" && shown.has(it.id)));
};
// Fase 4 · R5 — `/approvals/my-queue` mengirim SEMUA dokumen tertunda ke pemegang `approval.view` beserta `can_decide`
// per butir. HP dulu menampilkan semuanya sebagai "menunggu keputusan Anda" (Finance melihat PR & PO custom yang tak
// boleh ia putus). Kini hanya butir yang BISA diputus peran ini (`can_decide !== false`; server lama tanpa field →
// tampil); jumlah yang menunggu peran lain disebut di catatan, dan lencana tab ikut angka yang sama.
export const decidableQueue = (items, specials) => dedupQueue(items, specials).filter((it) => it.can_decide !== false);

/** Satu pengambil `/approvals/my-queue` untuk tab Persetujuan (daftar) DAN lencananya; `reload` = "Coba lagi".
 *  DS-T9 — ikut sinyal `approvals`: muat ulang sudah diam (data lama tetap tampil; galat hanya bila belum ada data). */
function useCrossStageQueue(enabled) {
  const [state, setState] = useState({ data: null, err: "" });
  const reload = useCallback(() => {
    if (!enabled) return undefined;
    setState((s) => (s.err ? { ...s, err: "" } : s));
    return axios.get(`${API}/approvals/my-queue`).then((r) => setState({ data: r.data, err: "" }))
      // G5-08 — galat memakai kalimat Indonesia (dulu "Permission ditolak: approval.view" mentah).
      .catch((e) => setState((s) => ({ ...s, err: isForbiddenError(e) ? "Anda tidak punya akses ke antrean persetujuan."
        : apiErrorText(e, "Antrean tidak bisa dimuat.") })));
  }, [enabled]);
  useEffect(() => { reload(); }, [reload]);
  useLive(["approvals"], () => reload(), { enabled });
  return { ...state, reload };
}
export const queueFullTarget = (it, role) => (canSeeMatrix(role)
  ? { nav: "approval-inbox", view: "approval-inbox", preset: { tab: "matrix" } }
  : { nav: it.view, view: it.view });
// Verifikasi crawl fase 3: Finance tercatat pemutus satu tahap PR tetapi tanpa izin `purchase_requisition.view` →
// "Buka layar lengkap" mendarat di "Permission ditolak". Tombol hanya tampil bila layar tujuan boleh dibuka peran
// ini (aturan menu yang sama: peran + izin server + hidden_views).
export const canOpenFull = (to, role) => !!(to?.view && role && resolveDeepLinkTarget(to.view, role));

// PR-T7 — tab Tanya = izin `ai.view` (dulu daftar enam nama peran). Keputusan pesanan khusus (SORD) di HP = izin
// `order.approve` (= `POST /special-orders/{id}/approve`). Keputusan pemilik K-11 (26 Okt) — Admin Sample TIDAK memutus
// SORD di HP apa pun izin yang termuat — adalah TATA LETAK aplikasi HP-nya: kini dibaca dari halaman awal peran
// (`sample-admin-desk`, ikut peran kustom berperan dasar Admin Sample), bukan dari daftar id peran.
const NO_SORD_HOME = "sample-admin-desk";

export default function MobileOpsApp(props) {
  // UAT 24 Okt (audit UI tahap 2, G5-08) — tab dibentuk dari IZIN (sumber yang sama dengan penjaga server). Dulu
  // Persetujuan & Antrean diberikan ke SEMUA peran: desainer/admin sample melihat "Permission ditolak:
  // approval.view" dan 403 harga khusus disamarkan jadi "Tidak ada … yang menunggu". Izin belum termuat → tampil.
  const { user, onOpenFull } = props;
  const perms = user?.permissions;
  const allow = (m, a) => !perms || can(perms, m, a);
  const canPrice = allow("price_approval", "approve");
  const canSpecial = allow("order", "approve") && homeViewOf(user?.role) !== NO_SORD_HOME;
  const canQueue = allow("approval", "view");
  // Satu daftar keputusan HP untuk tab Persetujuan, dedup antrean & lencana "Putuskan di HP" di lonceng.
  const pending = usePendingApprovals({ canPrice, canSpecial });
  const queue = useCrossStageQueue(canQueue);
  // Jumlah per jenis + isinya (sumber yang sama dengan Pusat Persetujuan): lencana tab, daftar, dan angka Ringkas.
  const antrean = useAntreanHp(canQueue || canSpecial);
  const [focus, setFocus] = useState("");
  const [tab, setTab] = useState(props.initialTab);
  useEffect(() => { if (props.initialTab) setTab(props.initialTab); }, [props.initialTab]);
  // Fitur tanpa layar HP → "tampilan penuh" SEMENTARA (tombol kembali ke aplikasi HP), bukan mode desktop menetap.
  const openFull = (navId, view, opts) => {
    if (onOpenFull) { onOpenFull(navId, view, opts); return; }
    props.onNavigate?.(navId, view); props.onForceDesktop?.();
  };
  /** Layar tempat satu baris Persetujuan diputus: dokumennya sendiri bila bisa, selain itu layarnya. `null` = bukan menu akun ini. */
  const bukaLayar = (b) => {
    if (!antrean.ringkas && b.row?.stage) {
      const ke = queueFullTarget(b.row, user?.role);
      return canOpenFull(ke, user?.role) ? () => openFull(ke.nav, ke.view, ke.preset ? { preset: ke.preset } : undefined) : null;
    }
    const link = tautanBaris(b);
    if (link && props.onOpenDocument && resolveDeepLinkTarget(link.view, user?.role)) return () => props.onOpenDocument(link);
    const ke = b.view ? resolveDeepLinkTarget(b.view, user?.role) : null;
    return ke ? () => openFull(ke.navId, ke.view, ke.tab || b.preset ? { ...(ke.tab && { tab: ke.tab }), ...(b.preset && { preset: b.preset }) } : undefined) : null;
  };
  // Lonceng (L-09): dokumen yang ada di daftar Persetujuan HP → tab Persetujuan terfokus; tautan lain → layar penuh.
  const decideOf = (n) => decisionTarget(n, pending.prices, pending.specials);
  const openNotif = (n) => {
    const target = decideOf(n);
    if (target) { setFocus(target); setTab("queue"); return true; }
    // Fase 4 · R6 (G5-09) — notifikasi yang menunjuk dokumen (nota kredit → SO) membuka dokumennya di layar penuh.
    // Desain tetap lewat layar Desain & Pattern (kanal R&D hanya didengar tampilan desktop).
    const doc = notifDocTarget(n);
    if (doc?.link && props.onOpenDocument) { props.onOpenDocument(doc.link); return true; }
    const view = linkView(n);
    if (!view) return false;
    openFull(view, view);
    return true;
  };

  // Isi layar HP milik aplikasi ini; urutan & hak tab dari `mobileTabs.js` (Des 2026 — tab "Pintasan" & "QC" dihapus: isinya
  // ada di Lainnya, tempatnya dipakai tab Pesanan / layar kerja peran itu).
  const isi = {
    // K-12 (26 Okt) — Ringkas per peran: Desainer & Admin Sample melihat angka pekerjaannya; peran lain panel umum.
    kpi: { render: () => (roleSummaryKind(user?.role)
      ? <MobileRoleSummary kind={roleSummaryKind(user?.role)} selectedEntity={props.selectedEntity} onOpen={openFull} />
      : (
        <>
          {/* G5-A — angka penjualan rinci satu ketukan dari Ringkas; menunya juga ada di Lainnya. */}
          {can(perms, "sales_dashboard", "view") && (
            <div className="mb-3">
              <Button className="btn-touch w-full" icon={BarChart3} onClick={() => openFull("sales-dashboard", "sales-dashboard")}
                testId="mobile-open-sales-dashboard">Dasbor Penjualan</Button>
            </div>
          )}
          <RingkasHp selectedEntity={props.selectedEntity} role={user?.role} ringkas={antrean.ringkas} onOpen={openFull} />
        </>
      )) },
  };
  if (canPrice || canSpecial || canQueue) {
    // Lencana = jumlah yang sama dengan daftarnya. Ringkasan tidak terbaca → harga & pesanan khusus + butir lintas tahap yang
    // bisa diputus akun ini (`decidableQueue`); yang menunggu orang lain disebut di catatan bawah daftar.
    const semua = queue.data?.items || queue.data?.queue || [];
    const tahap = decidableQueue(semua, pending.specials);
    const waiting = antrean.ringkas ? antrean.ringkas.total : (pending.prices || []).length + (pending.specials || []).length + tahap.length;
    const orangLain = dedupQueue(semua, pending.specials).length - tahap.length;
    isi.queue = { badge: !antrean.ringkas && antrean.memuat ? 0 : waiting, render: () => (
      <div data-testid="mo-approvals">
        <MobileApprovalInbox user={user} canPrice={canPrice} canSpecial={canSpecial} focusId={focus} pending={pending} antrean={antrean}
          tahap={tahap} gagalTahap={queue.data ? "" : queue.err} onUlangTahap={queue.reload} bukaLayar={bukaLayar}
          catatan={!antrean.ringkas && orangLain > 0 ? `${orangLain} dokumen lintas tahap menunggu peran lain.` : ""} />
      </div>) };
  }
  if (can(perms, "ai", "view")) {
    isi.tanya = { render: () => (
      <div className="m-tanya" data-testid="mo-tanya"><TanyaKnView selectedEntity={props.selectedEntity} entities={props.entities} /></div>) };
  }
  const tabs = susunTab(user, isi);
  const moreTab = { render: ({ setTab: ke }) => (
    <MobileAccountMenu user={user} onOpenFull={openFull} onForceDesktop={props.onForceDesktop} onLogout={props.onLogout}
      menuHp={tabs.filter((t) => t.tersembunyi).map((t) => ({ id: t.id, label: t.label, onOpen: () => ke(t.id) }))} />) };
  return (
    <MobileShell {...props} tabs={tabs} moreTab={moreTab} tab={tab} onTabChange={setTab} testId="mobile-ops-app"
      onOpenNotif={openNotif} notifDecideOf={decideOf} />
  );
}
