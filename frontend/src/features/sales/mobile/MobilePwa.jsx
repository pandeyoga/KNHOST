/**
 * PWA untuk aplikasi HP sales / Admin Sales:
 *  - MobileInstallCard : pasang aplikasi ke layar utama (Android: prompt asli; iOS: panduan Bagikan →
 *                        Tambah ke Layar Utama). Disembunyikan bila sudah berjalan sebagai aplikasi.
 *  - MobilePushCard    : aktifkan notifikasi HP (Web Push). Izin diminta HANYA setelah pengguna
 *                        mengetuk tombol + penjelasan manfaat; status ditolak → panduan membuka
 *                        pengaturan situs (web tidak bisa membuka pengaturan langsung).
 *  - syncPushSubscription / dropPushSubscription : sinkron langganan dengan akun yang login.
 */
import { useEffect, useState } from "react";
import { BellRing, BellOff, Download, Share, PlusSquare, CheckCircle2, Send, Smartphone } from "lucide-react";
import axios, { API } from "../../../services/apiClient";

const ua = () => (typeof navigator !== "undefined" ? navigator.userAgent || "" : "");
export const isIOS = () => /iphone|ipad|ipod/i.test(ua()) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
export const isStandalone = () => window.matchMedia?.("(display-mode: standalone)")?.matches || window.navigator.standalone === true;
export const pushSupported = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

function b64ToUint8(b64) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
}

async function currentSubscription() {
  if (!pushSupported()) return null;
  const reg = await navigator.serviceWorker.getRegistration();
  return reg ? reg.pushManager.getSubscription() : null;
}

/** Pastikan langganan perangkat ini tercatat untuk akun yang sedang login (tanpa meminta izin). */
export async function syncPushSubscription() {
  try {
    if (!pushSupported() || Notification.permission !== "granted") return false;
    const sub = await currentSubscription();
    if (!sub) return false;
    await axios.post(`${API}/push/subscribe`, { ...sub.toJSON(), device_label: deviceLabel() });
    return true;
  } catch { return false; }
}

/** Saat keluar: lepas perangkat dari akun ini supaya HP bersama tidak menerima pesan orang lain. */
export async function dropPushSubscription() {
  try {
    const sub = await currentSubscription();
    if (sub) await axios.post(`${API}/push/unsubscribe`, { endpoint: sub.endpoint });
  } catch { /* sesi mungkin sudah habis */ }
}

function deviceLabel() {
  const u = ua();
  if (/android/i.test(u)) return "Android";
  if (isIOS()) return "iPhone/iPad";
  return "Browser";
}

export function MobileInstallCard() {
  const [prompt, setPrompt] = useState(() => window.__knInstallPrompt || null);
  const [installed, setInstalled] = useState(isStandalone());
  const [showIos, setShowIos] = useState(false);
  const [installMsg, setInstallMsg] = useState("");
  useEffect(() => {
    const onPrompt = () => setPrompt(window.__knInstallPrompt || null);
    const onInstalled = () => setInstalled(true);
    window.addEventListener("kn:install-available", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => { window.removeEventListener("kn:install-available", onPrompt); window.removeEventListener("appinstalled", onInstalled); };
  }, []);
  if (installed) {
    return (
      <div className="m-card flex items-center gap-3 p-3" data-testid="m-pwa-installed">
        <CheckCircle2 size={18} className="text-kn-success-text" />
        <p className="text-fs-14 text-kn-neutral">Berjalan sebagai aplikasi terpasang.</p>
      </div>
    );
  }
  // UAT 24 Okt (audit UI tahap 2) — G0-10: "Pasang sekarang" dulu diam saja bila prompt peramban gagal/ditutup.
  // Kini selalu ada umpan balik: langkah pemasangan manual dari menu peramban ditampilkan.
  const install = async () => {
    if (prompt) {
      let choice = null;
      try { await prompt.prompt(); choice = await prompt.userChoice.catch(() => null); } catch (_) { choice = null; }
      window.__knInstallPrompt = null; setPrompt(null);
      if (choice?.outcome === "accepted") { setInstalled(true); return; }
      setInstallMsg(choice?.outcome === "dismissed" ? "Pemasangan dibatalkan. Bisa juga dari menu peramban:"
        : "Peramban tidak menampilkan pemasangan otomatis. Pasang dari menu peramban:");
      setShowIos(true);
      return;
    }
    setShowIos((v) => !v);
  };
  return (
    <div className="m-card p-3" data-testid="m-pwa-install">
      <div className="flex items-center gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-kn-action"><Smartphone size={18} className="text-white" aria-hidden="true" /></span>
        <div className="min-w-0 flex-1">
          <p className="text-fs-14 font-semibold">Pasang aplikasi di HP</p>
          <p className="text-fs-14 m-muted">Buka dari layar utama, layar penuh, tetap bisa melihat data terakhir saat sinyal hilang.</p>
        </div>
      </div>
      <button className="primary-button mt-2.5 flex w-full items-center justify-center gap-2 py-2.5" onClick={install} data-testid="m-pwa-install-btn">
        <Download size={15} /> {prompt ? "Pasang sekarang" : "Cara memasang"}
      </button>
      {showIos && !prompt && installMsg && (
        <p className="mt-2 text-fs-14 text-kn-neutral" data-testid="m-pwa-install-msg">{installMsg}</p>
      )}
      {showIos && !prompt && (
        <ol className="mt-2 space-y-1.5 rounded-xl bg-kn-neutral-soft p-2.5 text-fs-14 text-kn-neutral" data-testid="m-pwa-install-steps">
          {isIOS() ? (
            <>
              <li className="flex items-center gap-1.5">1. Buka halaman ini di <b>Safari</b>.</li>
              <li className="flex items-center gap-1.5">2. Ketuk <Share size={13} /> <b>Bagikan</b> di bawah layar.</li>
              <li className="flex items-center gap-1.5">3. Pilih <PlusSquare size={13} /> <b>Tambah ke Layar Utama</b> → <b>Tambah</b>.</li>
            </>
          ) : (
            <>
              <li>1. Buka menu <b>⋮</b> di Chrome (kanan atas).</li>
              <li>2. Pilih <b>Instal aplikasi</b> / <b>Tambahkan ke layar utama</b>.</li>
            </>
          )}
        </ol>
      )}
    </div>
  );
}

export function MobilePushCard({ compact = false }) {
  const supported = pushSupported();
  const [perm, setPerm] = useState(supported ? Notification.permission : "unsupported");
  const [subscribed, setSubscribed] = useState(false);
  const [explain, setExplain] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const iosNeedsInstall = isIOS() && !isStandalone();

  useEffect(() => {
    if (!supported) return;
    currentSubscription().then((s) => { setSubscribed(!!s); if (s && Notification.permission === "granted") syncPushSubscription(); });
  }, [supported]);

  const enable = async () => {
    setBusy(true); setMsg(null);
    try {
      const p = Notification.permission === "granted" ? "granted" : await Notification.requestPermission();
      setPerm(p);
      // G0-10 — ditolak: cukup status "Diblokir" + satu panduan (tanpa penjelasan lama & galat merah ganda).
      if (p !== "granted") { setExplain(false); if (p !== "denied") setMsg({ ok: false, text: "Izin belum diberikan." }); return; }
      const { data } = await axios.get(`${API}/push/public-key`);
      if (!data?.public_key) throw new Error("Server belum siap mengirim notifikasi.");
      const reg = await navigator.serviceWorker.ready;
      let sub = await reg.pushManager.getSubscription();
      if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToUint8(data.public_key) });
      await axios.post(`${API}/push/subscribe`, { ...sub.toJSON(), device_label: deviceLabel() });
      setSubscribed(true); setExplain(false);
      setMsg({ ok: true, text: "Notifikasi HP aktif di perangkat ini." });
    } catch (e) {
      setMsg({ ok: false, text: e?.response?.data?.detail || e?.message || "Gagal mengaktifkan notifikasi." });
    } finally { setBusy(false); }
  };
  const disable = async () => {
    setBusy(true); setMsg(null);
    try {
      const sub = await currentSubscription();
      if (sub) { await axios.post(`${API}/push/unsubscribe`, { endpoint: sub.endpoint }).catch(() => {}); await sub.unsubscribe(); }
      setSubscribed(false); setMsg({ ok: true, text: "Notifikasi HP dimatikan untuk perangkat ini." });
    } finally { setBusy(false); }
  };
  const test = async () => {
    setBusy(true); setMsg(null);
    try { const { data } = await axios.post(`${API}/push/test`); setMsg({ ok: data.ok, text: data.ok ? "Notifikasi uji dikirim — cek bilah notifikasi HP." : "Belum terkirim — coba matikan lalu aktifkan lagi." }); }
    catch (e) { setMsg({ ok: false, text: e?.response?.data?.detail || "Gagal mengirim uji." }); } finally { setBusy(false); }
  };

  const active = supported && perm === "granted" && subscribed;
  if (compact && (active || (!supported && !iosNeedsInstall))) return null;
  return (
    <div className={`m-card p-3 ${compact ? "my-2 border-kn-divider bg-kn-action-soft" : ""}`} data-testid={compact ? "m-push-banner" : "m-push-card"}>
      <div className="flex items-center gap-3">
        <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${active ? "bg-kn-success-soft" : "bg-kn-action-soft"}`}>
          {active ? <BellRing size={18} className="text-kn-success-text" /> : <BellOff size={18} className="text-kn-action" />}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-fs-14 font-semibold">Notifikasi HP</p>
          <p className="text-fs-14 m-muted" data-testid="m-push-status">
            {!supported ? "Peramban ini belum mendukung notifikasi HP." : iosNeedsInstall && !active ? "Di iPhone: pasang aplikasi ke layar utama dulu (iOS 16.4+)." :
              active ? "Aktif — pesanan, persetujuan & giliran Anda muncul walau aplikasi ditutup." : perm === "denied" ? "Diblokir di pengaturan peramban." : "Belum aktif di perangkat ini."}
          </p>
        </div>
      </div>
      {supported && !active && perm !== "denied" && !iosNeedsInstall && !explain && (
        <button className="primary-button mt-2.5 w-full py-2.5" onClick={() => setExplain(true)} data-testid="m-push-enable">Aktifkan notifikasi</button>
      )}
      {explain && perm !== "denied" && (
        <div className="mt-2.5 rounded-xl border border-kn-divider bg-kn-action-soft p-2.5" data-testid="m-push-explain">
          <p className="text-fs-14 text-kn-text">Anda akan diberi tahu saat pesanan perlu ditindak, harga khusus diputus, permintaan internal diproses, atau ada tagihan jatuh tempo — tanpa harus membuka aplikasi. Setelah ini peramban akan meminta izin.</p>
          <div className="mt-2 flex gap-2">
            <button className="secondary-button flex-1 py-2 text-fs-14" onClick={() => setExplain(false)} data-testid="m-push-explain-later">Nanti</button>
            <button className="primary-button flex-1 py-2 text-fs-14" disabled={busy} onClick={enable} data-testid="m-push-explain-continue">{busy ? "Memproses…" : "Lanjutkan"}</button>
          </div>
        </div>
      )}
      {/* UAT 24 Okt (audit UI tahap 2) — G0-10: keadaan "diblokir" dulu menumpuk empat pesan (status, penjelasan lama +
          Nanti/Lanjutkan, tombol cara membuka pengaturan, galat merah) dan langkah 3 merujuk tombol yang sudah tidak ada.
          Kini satu panduan 3 langkah yang langkah terakhirnya menunjuk tombol yang memang tampil di bawahnya. */}
      {supported && perm === "denied" && (
        <div className="mt-2">
          <ol className="space-y-1 rounded-xl bg-kn-neutral-soft p-2.5 text-fs-14 text-kn-neutral" data-testid="m-push-settings-steps">
            {isIOS() ? (<><li>1. Buka <b>Pengaturan</b> iPhone → <b>Notifikasi</b>.</li><li>2. Pilih <b>Kain Nusantara</b> → aktifkan <b>Izinkan Notifikasi</b>.</li><li>3. Kembali ke sini lalu ketuk <b>Sudah diizinkan? Periksa lagi</b>.</li></>)
              : (<><li>1. Ketuk ikon gembok / ⓘ di sebelah alamat situs.</li><li>2. Pilih <b>Izin</b> / <b>Setelan situs</b> → <b>Notifikasi</b> → <b>Izinkan</b>.</li><li>3. Kembali ke sini lalu ketuk <b>Sudah diizinkan? Periksa lagi</b>.</li></>)}
          </ol>
          <button className="mt-2 min-h-touch w-full text-fs-14 font-semibold text-kn-action" data-testid="m-push-recheck"
            onClick={() => { const p = Notification.permission; setPerm(p); setMsg(null); if (p === "granted") enable(); }}>Sudah diizinkan? Periksa lagi</button>
        </div>
      )}
      {active && (
        <div className="mt-2.5 grid grid-cols-2 gap-2">
          <button className="secondary-button flex items-center justify-center gap-1 py-2 text-fs-14" disabled={busy} onClick={test} data-testid="m-push-test"><Send size={13} /> Kirim uji</button>
          <button className="secondary-button py-2 text-fs-14" disabled={busy} onClick={disable} data-testid="m-push-disable">Matikan</button>
        </div>
      )}
      {msg && perm !== "denied" && <div className={`notice-bar ${msg.ok ? "success" : "danger"} mt-2 text-fs-14`} data-testid="m-push-msg">{msg.text}</div>}
      {compact && iosNeedsInstall && !active && <div className="mt-2"><MobileInstallCard /></div>}
    </div>
  );
}

/** Ajakan ringkas mengaktifkan push — hilang sendiri bila sudah aktif/tidak didukung, bisa ditutup. */
export function MobilePushBanner() {
  const [hidden, setHidden] = useState(() => localStorage.getItem("kn_push_banner_hidden") === "1");
  const [open, setOpen] = useState(false);
  const iosInstall = isIOS() && !isStandalone();
  const needed = iosInstall || (pushSupported() && Notification.permission !== "granted");
  if (hidden || !needed) return null;
  if (!open) {
    return (
      <div className="my-2 flex items-center gap-2 rounded-xl border border-kn-divider bg-kn-action-soft px-3 py-2" data-testid="m-push-banner-wrap">
        <BellRing size={15} className="shrink-0 text-kn-action" />
        <p className="min-w-0 flex-1 text-fs-14 text-kn-text">{iosInstall ? "Pasang aplikasi ke layar utama agar notifikasi muncul di HP." : "Terima notifikasi di HP walau aplikasi ditutup."}</p>
        <button type="button" className="min-h-touch shrink-0 px-1 text-fs-14 font-semibold text-kn-action" onClick={() => setOpen(true)} data-testid="m-push-banner-open">Aktifkan</button>
        <button type="button" aria-label="Sembunyikan" data-testid="m-push-banner-hide" className="min-h-touch shrink-0 px-1 text-fs-14 font-semibold text-kn-text-2"
          onClick={() => { localStorage.setItem("kn_push_banner_hidden", "1"); setHidden(true); }}>Nanti</button>
      </div>
    );
  }
  return <div data-testid="m-push-banner-wrap"><MobilePushCard compact /></div>;
}
