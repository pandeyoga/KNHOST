/**
 * useTampilanHp — apa yang tampil di layar HP: aplikasi HP (tab bawah) atau layar bersama yang sama dengan komputer.
 *
 *  · Bilah tab bawah sama di keduanya (`mobileTabs.tabHp`); menekan tab membuka aplikasi HP di tab itu atau layar bersamanya.
 *  · Tombol **Kembali** HP dan panah di kepala = layar SEBELUMNYA (dulu keluar dari aplikasi / kembali ke tab pertama). Tiap
 *    pindah layar menitipkan satu langkah mundur (`riwayatKembali`); pindah tab di dalam aplikasi HP dicatat `MobileShell`.
 *  · Pindah layar dari layar bersama tetap di layar bersama: `pindah()` dipanggil SATU pintu navigasi (`useAppNavigation.
 *    handleNavSelect`), bukan oleh tiap tombol. Dulu halaman awal yang berupa layar bersama (Meja Keuangan, Permintaan desain)
 *    tidak tercatat, jadi ketukan pertamanya mendarat di tab aplikasi HP (P1-E, K-1).
 *  · "Tampilan desktop" (`kn_force_desktop`) = pintu keluar ke susunan komputer, diingat di perangkat.
 */
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import useIsMobile from "./useIsMobile";
import { defaultViewForRole } from "../config/navigationConfig";
import { layarHpUntuk } from "../features/mobile/layarHp";
import { tabHp } from "../features/mobile/mobileTabs";
import { tinggalkan } from "../utils/penjagaIsian";
import { daftarKembali, jumlahLangkah } from "../utils/riwayatKembali";

/** Layar yang di HP langsung tampil sebagai layar bersama walau dibuka lewat alamat (halamannya memang menyesuaikan lebar). */
const LAYAR_BERSAMA = ["md-products", "product-templates", "rnd-specs", "goods-receipts", "makloon-orders", "inspections"];

export default function useTampilanHp({ user, rolesVersion, activeView, activeNavId, handleNavSelect }) {
  const isMobile = useIsMobile();
  const [forceDesktop, setForceDesktop] = useState(() => localStorage.getItem("kn_force_desktop") === "1");
  // Test affordance (default OFF): localStorage kn_force_mobile="1" menampilkan aplikasi HP di lebar berapa pun.
  const [forceMobile] = useState(() => localStorage.getItem("kn_force_mobile") === "1");
  const hp = (isMobile || forceMobile) && !forceDesktop;
  const tabs = useMemo(() => (user ? tabHp(user) : []), [user, rolesVersion]);   // eslint-disable-line react-hooks/exhaustive-deps

  const [bersama, setBersama] = useState(false);   // layar bersama dibuka dari aplikasi HP
  const [tabApp, setTabApp] = useState("");        // tab aplikasi HP yang dipilih pengguna ("" = belum memilih)
  const tabTerakhir = useRef("");
  const akar = user ? defaultViewForRole(user.role) : "";
  // Tab pertama yang berupa layar bersama (mis. Hari ini Keuangan) = halaman awal akun itu di HP.
  const akarBersama = tabs[0]?.buka?.view === activeView && !layarHpUntuk(user, activeView, tabs[0].buka.tab);
  const layarBersama = LAYAR_BERSAMA.includes(activeView) && !layarHpUntuk(user, activeView);   // G3-C: SPK inspeksi pemeriksa mutu = aplikasinya
  const tampilApp = hp && !bersama && (Boolean(tabApp) || !(layarBersama || akarBersama));

  const keBersama = () => { setBersama(true); setTabApp(""); };
  const menujuApp = useRef(false);   // perpindahan ini memang ke aplikasi HP
  const pindah = () => { if (hp && !tampilApp && !menujuApp.current) keBersama(); };
  const keApp = (tab) => tinggalkan(() => {
    menujuApp.current = true;
    try { handleNavSelect("home"); } finally { menujuApp.current = false; }
    setBersama(false); setTabApp(tab || tabTerakhir.current || "");
  });
  // Layar yang punya layar HP sendiri dibuka di aplikasi HP; `opts.lengkap` = sengaja meminta tampilan lengkapnya.
  const bukaLayar = (navId, view, opts = {}) => {
    const milikHp = opts.lengkap ? null : layarHpUntuk(user, view, opts.tab);
    if (milikHp) { keApp(milikHp.id); return; }
    tinggalkan(() => { keBersama(); handleNavSelect(navId, view, opts.tab, opts); });
  };
  const pilihTab = (t) => { if (t.buka) bukaLayar(t.buka.nav, t.buka.view, { tab: t.buka.tab }); else keApp(t.id); };

  // ─── Langkah mundur antar layar ───
  const kini = { app: tampilApp, navId: activeNavId, view: activeView, tab: tabTerakhir.current };
  const kunci = !hp || !user ? "" : tampilApp ? "app" : `${activeNavId}|${activeView}`;
  const lalu = useRef(null);
  const mundur = useRef(false);
  useLayoutEffect(() => {
    const dari = lalu.current;
    lalu.current = kunci ? { kunci, ...kini } : null;
    if (!kunci || !dari || dari.kunci === kunci) return;
    if (mundur.current) { mundur.current = false; return; }
    const cabut = daftarKembali(() => tinggalkan(() => {
      cabut();
      mundur.current = true;
      setTimeout(() => { mundur.current = false; }, 400);   // jaga-jaga bila tujuannya ternyata layar yang sama
      if (dari.app) keAppRef.current(dari.tab);
      else { bukaRef.current(dari.navId, dari.view, { lengkap: true }); }
    }));
  }, [kunci]);   // eslint-disable-line react-hooks/exhaustive-deps
  const keAppRef = useRef(keApp); keAppRef.current = keApp;
  const bukaRef = useRef(bukaLayar); bukaRef.current = bukaLayar;
  const kembali = () => { if (jumlahLangkah() > 0) window.history.back(); else keApp(); };

  const tabBersama = tabs.find((t) => t.buka?.view === activeView);
  return {
    isMobile, hp, tampilApp, tabs, tabAktif: tabBersama?.id || "more",
    tabApp: tabApp || undefined,
    // Tab yang sedang tampil dicatat juga di `tabApp`, supaya membuka tab yang dulu dipilih (mis. dari notifikasi) tetap berpindah.
    catatTab: (id) => { tabTerakhir.current = id; if (lalu.current?.app) lalu.current.tab = id; setTabApp((t) => (t ? id : t)); },
    bukaLayar, keBersama, pindah, pilihTab,
    // Layar yang menjadi tab tidak punya panah kembali (bilah bawah pintunya); layar lain punya.
    kembali: hp && !tabBersama ? kembali : null,
    bukaDariAlamat: (navId, view, tab, opts) => {
      const milikHp = hp ? layarHpUntuk(user, view, tab) : null;
      if (milikHp && (view !== akar || tab)) { keApp(milikHp.id); return; }
      if (hp && view && view !== akar && view !== "tanya-kn") keBersama();
      menujuApp.current = view === "tanya-kn";   // Tanya punya tab sendiri di aplikasi HP
      try { handleNavSelect(navId, view, tab, opts); } finally { menujuApp.current = false; }
    },
    keDesktop: () => tinggalkan(() => { localStorage.setItem("kn_force_desktop", "1"); setForceDesktop(true); }),
    keHp: () => tinggalkan(() => { localStorage.removeItem("kn_force_desktop"); setForceDesktop(false); setBersama(false); }),
    terkunciDesktop: isMobile && forceDesktop,
  };
}
