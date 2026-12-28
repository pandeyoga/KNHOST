/**
 * MobileShell — SATU kerangka untuk semua aplikasi HP (Sales, MD, Gudang, Sopir, Umum).
 *
 * Bentuk (rancangan Des 2026):
 *  · kepala PUTIH: nama layar yang sedang dibuka · tombol PT (+ gudang) · lonceng → `NotifSheet`. Di subhalaman/rincian muncul
 *    panah kembali di kiri; tombol Kembali HP menjalankan langkah yang sama (`riwayatKembali`);
 *  · tab bawah ≤ 5, TERKENDALI (`tab`/`onTabChange`) atau mandiri (`initialTab`), lencana per tab (`badge`). Tab ber-`buka`
 *    membuka layar bersama (sama dengan komputer) lewat `onOpenFull`; tab `tersembunyi` tidak digambar di bilah;
 *  · tab terakhir selalu "Lainnya" (`moreTab` dari aplikasi, bawaan = `MobileAccountMenu`);
 *  · satu-satunya tempat sinkron push (`syncPushSubscription`), muat-ulang lonceng (60 dtk, 5 menit selama "Langsung" /
 *    kembali ke aplikasi / pesan service worker), dan banner offline — supaya tidak dobel per aplikasi.
 *
 * Props utama: `user` · `entities` · `selectedEntity` · `onSelectEntity` · `locationChoice`/`onLocationChange` · `tabs`
 *   (`susunTab(user, isi)` dari `mobileTabs.js`: [{id, label, icon, render({setTab}) | buka, badge?, badgeTestId?, flush?}])
 *   · `tab`/`onTabChange` | `initialTab` · `onTabHp(id)` (tab yang sedang tampil, dicatat App) · `moreTab` ({label?, render})
 *   · `notifications`, `unreadCount`, `notifProps`, `onMarkAllRead`, `onMarkRead`, `onPollNotifications`, `onOpenNotif(n)`
 *   (kembalikan `false` bila lembar tetap terbuka), `notifDecideOf(n)`, `initialNotifOpen` · `onOpenFull(nav, view, opts)`
 *   · `onForceDesktop` · `onLogout` · `topSlot` · `testId` · `ids` (penimpa testid MD: tab/tabbar/view/notif).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Bell } from "lucide-react";
import { can } from "../../config/roles";
import { LIVE_FALLBACK_MS, useLiveStatus } from "../../hooks/useLive";
import EntitySwitcher from "../../components/EntitySwitcher";
import LiveStatusDot from "../../components/LiveStatusDot";
import { showsLocationScope } from "../../components/LocationScopeBar";
import { daftarTempatTab } from "../../hooks/useTempatTab";
import { tinggalkan } from "../../utils/penjagaIsian";
import { daftarKembali } from "../../utils/riwayatKembali";
import { NotifSheet } from "../sales/mobile/MobileNotifSheet";
import { syncPushSubscription } from "../sales/mobile/MobilePwa";
import { SubpageBackContext } from "../sales/mobile/subpageBack";
import BilahTabHp, { TAB_LAINNYA, angkaLencana } from "./BilahTabHp";
import MobileAccountMenu from "./MobileAccountMenu";
import OfflineBanner from "./OfflineBanner";
import PeringatanTerpotong from "../../components/PeringatanTerpotong";
import { MAX_TAB_KERJA } from "./mobileTabs";

export const MAX_MOBILE_TABS = MAX_TAB_KERJA + 1;
const DEFAULT_IDS = { tab: "mobile-tab-btn-", tabbar: "mobile-tabbar", view: "mobile-view-", notif: "mobile-notif-btn", count: "mobile-notif-count" };

/** DS-T8 (spec §5.10) — irama polling lonceng: 60 dtk; selama saluran seketika "live" cadangan saja (`LIVE_FALLBACK_MS`). */
export const NOTIF_POLL_MS = 60000;
export const notifPollInterval = (status) => (status === "live" ? LIVE_FALLBACK_MS : NOTIF_POLL_MS);

/** Lonceng HP: muat ulang berkala saat terlihat (irama di atas), saat kembali ke aplikasi, dan seketika saat push masuk. */
function useNotifPolling(onPoll, onPushOpen) {
  const every = notifPollInterval(useLiveStatus());
  useEffect(() => {
    if (!onPoll) return undefined;
    const tick = () => { if (document.visibilityState === "visible") onPoll(); };
    tick();
    document.addEventListener("visibilitychange", tick);
    const onMsg = (e) => {
      if (!String(e.data?.type || "").startsWith("kn-push")) return;
      onPoll();
      if (e.data.type === "kn-push-open") onPushOpen();
    };
    navigator.serviceWorker?.addEventListener?.("message", onMsg);
    return () => { document.removeEventListener("visibilitychange", tick); navigator.serviceWorker?.removeEventListener?.("message", onMsg); };
  }, [onPoll]);   // eslint-disable-line react-hooks/exhaustive-deps
  // Timer terpisah: status saluran berganti hanya mengganti irama, tanpa muat ulang seketika (resync saat tersambung
  // ulang sudah memuat lonceng lewat `useLiveAppSlices`).
  useEffect(() => {
    if (!onPoll) return undefined;
    const id = setInterval(() => { if (document.visibilityState === "visible") onPoll(); }, every);
    return () => clearInterval(id);
  }, [onPoll, every]);
}

/** Lapisan subhalaman/rincian yang sedang terbuka: judul & panah kepala layar + satu langkah tombol Kembali HP per lapis. */
function useLapisan() {
  const [lapisan, setLapisan] = useState([]);
  const isi = useRef([]);
  const ctx = useMemo(() => {
    const daftar = (l) => {
      l.cabut = daftarKembali(() => {
        // Masih bertanya "Buang isian?": langkahnya tetap di tempatnya, jadi Kembali berikutnya menutup pertanyaannya.
        if (l.jalan() === false) return false;
        // Aksi kembali yang hanya mundur satu langkah di dalam lapis yang sama (mis. langkah form) tetap punya langkah lagi.
        setTimeout(() => { if (isi.current.includes(l)) daftar(l); }, 0);
        return true;
      });
    };
    return {
      push: (l) => { isi.current = [...isi.current, l]; daftar(l); setLapisan(isi.current); },
      pop: (l) => { l.cabut?.(); isi.current = isi.current.filter((x) => x !== l); setLapisan(isi.current); },
    };
  }, []);
  return { lapisan, ctx, isi };
}

/** Tab yang sudah dilewati: tombol Kembali HP = tab sebelumnya, lalu tab pertama, baru keluar aplikasi. */
function useJejakTab(tab, pertama, pilih) {
  const jejak = useRef([]);
  const lalu = useRef(null);
  const pilihRef = useRef(pilih);
  pilihRef.current = pilih;
  useEffect(() => {
    const dari = lalu.current ?? (tab === pertama ? null : pertama);
    lalu.current = tab;
    const i = jejak.current.findIndex((j) => j.tab === tab);
    if (i >= 0) { jejak.current.splice(i).forEach((j) => j.cabut()); return; }   // kembali ke tab yang pernah dilewati
    if (dari && dari !== tab) jejak.current.push({ tab: dari, cabut: daftarKembali(() => pilihRef.current(dari)) });
  }, [tab, pertama]);
  useEffect(() => () => jejak.current.forEach((j) => j.cabut()), []);
  return jejak;
}

export default function MobileShell({
  user, entities = [], lingkupGudang = false, selectedEntity, onSelectEntity, locationChoice = "", onLocationChange,
  tabs = [], tab: tabProp, onTabChange, onTabHp, initialTab, moreTab,
  notifications = [], unreadCount = 0, notifProps = {}, onMarkAllRead, onMarkRead, onPollNotifications, onOpenNotif,
  notifDecideOf, initialNotifOpen = false, onOpenFull, onForceDesktop, onLogout, topSlot = null,
  testId = "mobile-shell", ids: idsProp,
}) {
  const ids = { ...DEFAULT_IDS, ...(idsProp || {}) };
  const more = {
    ...TAB_LAINNYA, label: moreTab?.label || TAB_LAINNYA.label, badge: moreTab?.badge,
    render: moreTab?.render || (() => <MobileAccountMenu user={user} onOpenFull={onOpenFull} onForceDesktop={onForceDesktop} onLogout={onLogout} />),
  };
  // Tab terakhir baku "Lainnya"; bilah dipotong ke 5 (aplikasi yang memberi lebih dari 4 tab kerja = galat desain).
  const diBilah = [...tabs.filter((t) => t.id !== "more" && !t.tersembunyi).slice(0, MAX_MOBILE_TABS - 1), more];
  const semua = [...diBilah, ...tabs.filter((t) => t.tersembunyi)];
  const layarSendiri = (t) => t && !t.buka;
  const awal = semua.find((t) => t.id === initialTab && layarSendiri(t)) || diBilah.find(layarSendiri);
  const [ownTab, setOwnTab] = useState(awal.id);
  useEffect(() => { if (initialTab) setOwnTab(initialTab); }, [initialTab]);
  const controlled = tabProp !== undefined;
  const active = semua.find((t) => t.id === (controlled ? tabProp : ownTab) && layarSendiri(t)) || awal;
  const { lapisan, ctx, isi } = useLapisan();
  const setTab = useCallback((id) => tinggalkan(() => {   // isian yang belum disimpan ditanya dulu
    const t = semua.find((x) => x.id === id);
    if (t?.buka) { onOpenFull?.(t.buka.nav, t.buka.view, t.buka.tab ? { tab: t.buka.tab } : undefined); return; }
    if (!controlled) setOwnTab(id);
    onTabChange?.(id);
  }), [semua, controlled, onOpenFull, onTabChange]);   // eslint-disable-line react-hooks/exhaustive-deps
  const jejak = useJejakTab(active.id, diBilah[0].id, setTab);
  useEffect(() => { onTabHp?.(active.id); }, [active.id]);   // eslint-disable-line react-hooks/exhaustive-deps
  // Tab yang sedang aktif ditekan lagi → kembali ke halaman utamanya (semua rincian ditutup, daftar ke atas).
  const mainRef = useRef(null);
  const pilih = (t) => {
    if (t.id !== active.id) { setTab(t.id); return; }
    tinggalkan(() => { [...isi.current].reverse().forEach((l) => l.jalan()); mainRef.current?.scrollTo?.(0, 0); });
  };

  const [notifOpen, setNotifOpen] = useState(!!initialNotifOpen);
  useNotifPolling(onPollNotifications, () => setNotifOpen(true));
  // Push: SATU sinkron per akun untuk semua aplikasi HP (dulu Sales & MD memanggil sendiri-sendiri).
  useEffect(() => { syncPushSubscription(); }, [user?.id]);
  const openNotif = (n) => {
    if (!n.read) onMarkRead?.(n.id);
    if (onOpenNotif?.(n) === false) return;
    setNotifOpen(false);
  };

  // PT di kepala: yang boleh dipilih akun ini. Satu PT → hanya nama (tanpa pilihan). Akun gudang (G3-A) → hanya lokasinya.
  const boleh = user?.allowed_entity_ids || [];
  const pilihan = entities.filter((e) => !boleh.length || boleh.includes(e.id));
  const judul = [...lapisan].reverse().find((l) => l.judul)?.judul || active.judul || active.label;
  const kembali = lapisan.length > 0 || active.tersembunyi;
  const mundur = () => { const atas = isi.current[isi.current.length - 1]; if (atas) atas.jalan(); else setTab(jejak.current[jejak.current.length - 1]?.tab || "more"); };
  return (
    <div className="m-shell" data-testid={testId}>
      <header className="m-appbar" data-testid="mobile-appbar">
        {kembali && (
          <button type="button" className="m-act" data-testid="mobile-sub-back" onClick={mundur} aria-label="Kembali"><ArrowLeft size={22} aria-hidden="true" /></button>
        )}
        <h1 className={`m-title${String(judul).length > 18 || /\S{10}/.test(judul) ? " judul-panjang" : ""}`} data-testid="mobile-appbar-title">{judul}</h1>
        {pilihan.length > 0 && onSelectEntity && (
          <EntitySwitcher entities={pilihan} value={selectedEntity} onChange={onSelectEntity} canSwitch={pilihan.length > 1 && !lingkupGudang} hanyaLokasi={lingkupGudang}
            homeEntityId={user?.home_entity_id || ""}
            lokasi={onLocationChange && showsLocationScope(user)
              ? { value: locationChoice, onChange: onLocationChange, entityKey: selectedEntity, quiet: !can(user?.permissions, "wms", "view") } : null} />
        )}
        <LiveStatusDot className="shrink-0" />
        <button type="button" className="m-act" data-testid={ids.notif} onClick={() => setNotifOpen(true)} aria-label="Notifikasi">
          <Bell size={22} aria-hidden="true" />
          {unreadCount > 0 && <span className="m-badge" data-testid={ids.count}>{angkaLencana(unreadCount)}</span>}
        </button>
      </header>

      {notifOpen && (
        <NotifSheet {...notifProps} unreadCount={unreadCount} notifications={notifications} onClose={() => setNotifOpen(false)}
          onMarkAll={onMarkAllRead} onMarkRead={onMarkRead} onOpen={openNotif} decideOf={notifDecideOf} />
      )}

      <main ref={mainRef} className={`m-main ${active.flush ? "m-flush" : ""}`} data-testid={`${ids.view}${active.id}`}>
        <div ref={daftarTempatTab} className="hub-tabs-wrap no-print" />
        <OfflineBanner />
        <PeringatanTerpotong kunci={active.id} />
        {topSlot}
        <SubpageBackContext.Provider value={ctx}>{active.render?.({ setTab })}</SubpageBackContext.Provider>
      </main>

      <BilahTabHp tabs={diBilah} aktif={active.tersembunyi ? "more" : active.id} onPilih={pilih} ids={ids} />
    </div>
  );
}
