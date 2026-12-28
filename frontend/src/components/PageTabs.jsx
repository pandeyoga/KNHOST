/**
 * PageTabs — pindah isi halaman atau isi jendela. Bentuk dan letaknya mengikuti SATU aturan (pemilik 28 Des, U09; T-42):
 * di halaman tanpa tab menu ia mengisi bilah putih paling atas (sama dengan `HubTabs`); di layar yang sudah punya tab menu ia menjadi
 * kepala kartu isinya; di dalam jendela atau kartu ia tampil di tempatnya. Layar tidak memilih: `hooks/useTempatTab.js` membacanya
 * dari halaman. Paling banyak dua tingkat dan tujuh tab (INV-UI-13, INV-UI-14). Kartu angka selalu di bawah tab atas.
 *
 * Saringan BUKAN tab: pakai `FilterSelect` atau `FilterChips` di bilah daftarnya. Pil bulat tidak pernah memindah isi halaman.
 *
 *   <PageTabs testId="orders-tabs" value={tab} onChange={setTab} aksi={<Button …>Buat</Button>} tabs={[
 *     { key: "dashboard", label: "Dasbor", icon: BarChart3, testId: "tab-dashboard" },
 *     { key: "list", label: "Daftar Pesanan", count: 12, testId: "tab-list" },
 *   ]} />
 *
 * Props: `tabs` [{ key, label, count?, icon?, testId?, disabled?, hidden?, title? }] · `value` · `onChange(key)`
 *        · `testId` (bilah; bawaan testid tab = `${testId}-${key}`) · `tabTestId(key)` · `ariaLabel` · `className`
 *        · `aksi` = tombol yang berlaku untuk semua tab, di ujung kanan bilah yang sama (tidak melayang di samping tab).
 * `count` 0 tidak ditampilkan kecuali `showZero: true` pada tab itu.
 */
import { useRef } from "react";
import { createPortal } from "react-dom";
import useTabTerlihat from "../hooks/useTabTerlihat";
import useTempatTab from "../hooks/useTempatTab";

export default function PageTabs({
  tabs = [], value, onChange, testId, tabTestId, ariaLabel = "Tab halaman", className = "", aksi = null,
}) {
  const barRef = useRef(null);
  const jangkar = useRef(null);
  const visible = (tabs || []).filter((t) => t && !t.hidden);
  const activeIdx = visible.findIndex((t) => t.key === value);

  const { jenis, el, jarak } = useTempatTab(jangkar, visible.length > 0);
  useTabTerlihat(barRef, '[aria-selected="true"]', value, visible.length, jenis);

  if (visible.length === 0) return aksi ? <div className="kn-tab-baris">{aksi}</div> : null;

  const tidOf = (t) => t.testId || (tabTestId ? tabTestId(t.key) : (testId ? `${testId}-${t.key}` : undefined));
  const select = (t) => { if (!t.disabled && t.key !== value) onChange?.(t.key); };

  // Papan tombol (pola WAI-ARIA tabs): ←/→ pindah tab, Home/End ke ujung.
  const onKeyDown = (e, idx) => {
    const enabled = visible.map((t, i) => (t.disabled ? -1 : i)).filter((i) => i >= 0);
    if (!enabled.length) return;
    const pos = enabled.indexOf(idx);
    let next = null;
    if (e.key === "ArrowRight") next = enabled[(pos + 1) % enabled.length];
    else if (e.key === "ArrowLeft") next = enabled[(pos - 1 + enabled.length) % enabled.length];
    else if (e.key === "Home") next = enabled[0];
    else if (e.key === "End") next = enabled[enabled.length - 1];
    if (next === null) return;
    e.preventDefault();
    select(visible[next]);
    barRef.current?.querySelectorAll('[role="tab"]')[next]?.focus();
  };

  const bilah = (jenis === "setempat" || visible.length > 1) && (
    <div ref={(n) => { barRef.current = n; if (jenis === "setempat" && !aksi) jangkar.current = n; }} role="tablist" aria-label={ariaLabel} data-testid={testId}
      className={`tab-bar page-tabs ${jenis === "atas" ? "hub-tabs" : ""} ${aksi || jenis !== "setempat" ? "" : className}`.replace(/\s+/g, " ").trim()}>
      {visible.map((t, i) => {
        const active = i === activeIdx;
        const Icon = t.icon;
        const showCount = t.count !== undefined && t.count !== null && t.count !== ""
          && (Number(t.count) !== 0 || t.showZero);
        return (
          <button key={t.key} type="button" role="tab" aria-selected={active}
            tabIndex={active || (activeIdx < 0 && i === 0) ? 0 : -1}
            data-testid={tidOf(t)} disabled={t.disabled} title={t.title}
            className={`tab-button ${active ? "active" : ""}`.trim()}
            onClick={() => select(t)} onKeyDown={(e) => onKeyDown(e, i)}>
            {Icon ? <Icon size={14} className="tab-icon" aria-hidden="true" /> : null}
            <span>{t.label}</span>
            {showCount ? <span className="tab-badge">{t.count}</span> : null}
          </button>
        );
      })}
    </div>
  );
  if (jenis !== "setempat" && !bilah && !aksi) return <span ref={jangkar} hidden />;   // satu tab saja: tidak perlu bilah
  if (jenis === "atas") {
    return <><span ref={jangkar} hidden />{createPortal(<div className="kn-tab-baris">{bilah}{aksi && <div className="kn-tab-aksi">{aksi}</div>}</div>, el)}</>;
  }
  if (jenis === "kartu") {
    return <div ref={jangkar} className="kn-tab-baris kn-tab-kartu" style={{ "--jarak": `${jarak}px` }}>{bilah}{aksi && <div className="kn-tab-aksi">{aksi}</div>}</div>;
  }
  return aksi ? <div ref={jangkar} className={`kn-tab-baris ${className}`.trim()}>{bilah}<div className="kn-tab-aksi">{aksi}</div></div> : bilah;
}
