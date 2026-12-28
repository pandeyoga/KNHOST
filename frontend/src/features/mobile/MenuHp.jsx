/**
 * MenuHp — semua menu yang boleh dibuka akun ini, di tab "Lainnya" (rancangan Des 2026: "semua menu punya pintu di HP").
 *
 * Daftarnya DITURUNKAN dari menu komputer (`buildNavGroups`), jadi menu baru otomatis punya pintu di HP dan hak aksesnya
 * tidak bisa berbeda. Dulu tiap aplikasi HP menulis daftarnya sendiri: 141 dari 169 menu tidak punya pintu.
 * Di atas: kotak cari dan menu kerja sehari-hari. Kelompok lain terlipat dengan jumlahnya.
 *
 * Props: `user` · `onOpenFull(nav, view, { tab, preset })` · `kecuali(view, tab)` = sudah punya layar HP di aplikasi ini ·
 * `kembar(view)` = versi komputer dari layar HP: hanya muncul di hasil cari, bertulis "Tampilan lengkap" · `menuHp`
 * [{ id, label, onOpen }] = layar HP milik aplikasi (ikut dicari) · `akhir` = isi sesudah kelompok terakhir · `testPrefix`.
 */
import { useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";
import EmptyState from "../../components/EmptyState";
import SearchInput from "../../components/SearchInput";
import { buildNavGroups, hubTabsForRole, hubTabsLebur, zoneOf } from "../../config/navigationConfig";
import MoreSection from "../sales/mobile/MoreSection";

const TERBUKA = ["kerja", "akun"];
/** Bentuk awal layar bila dibuka dari HP — Sample R&D (labdip, handfeel, proofing) tampil sebagai galeri. */
const PRESET_HP = { "rnd-samples": { mode: "gallery", type: "", purpose: "all" } };

/** `[{ id, label, terbuka, items: [{ nav, view, tab, label, induk }] }]` — kelompok sama dengan bilah sisi. */
export function menuLengkap(role, kecuali = null) {
  const atas = { id: "kerja", label: "Kerja saya", terbuka: true, items: [] };
  const kelompok = [];
  const isiDari = (item) => (item.hub
    // Di HP menunya daftar, bukan bilah: layar yang di komputer dibuka dari dalam tab lain (`lebur`) mendapat barisnya sendiri.
    ? [...hubTabsForRole(item.hub, role), ...hubTabsLebur(item.hub, role)].map((t) => ({ nav: item.id, view: t.view, tab: t.tab, label: t.label, induk: item.label }))
    : [{ nav: item.id, view: item.view ?? item.id, tab: item.tab, label: item.label, induk: "" }]);
  buildNavGroups(role, { showComingSoon: false }).forEach((g) => {
    const items = (g.type === "group" ? g.items : [g]).flatMap(isiDari)
      .filter((m) => !kecuali?.(m.view, m.tab)).map((m) => (m.induk === m.label ? { ...m, induk: "" } : m));
    if (!items.length) return;
    if (TERBUKA.includes(zoneOf(g)) && g.type !== "group") atas.items.push(...items);
    else kelompok.push({ id: g.groupId ?? g.id, label: g.label, terbuka: false, items });
  });
  return [atas, ...kelompok].filter((g) => g.items.length);
}

const Baris = ({ label, induk, onClick, testId }) => (
  <button type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={onClick} data-testid={testId}>
    <span className="min-w-0 flex-1">
      <span className="block kn-hp-info">{label}</span>
      {induk && <span className="block kn-hp-support">{induk}</span>}
    </span>
    <ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />
  </button>
);

export default function MenuHp({ user, onOpenFull, kecuali = null, kembar = null, menuHp = [], testPrefix = "mobile-full-", children = null, akhir = null }) {
  const [q, setQ] = useState("");
  const role = user?.role;
  const kelompok = useMemo(() => menuLengkap(role, kecuali), [role, user?.permissions]);   // eslint-disable-line react-hooks/exhaustive-deps
  const buka = (m) => {
    const preset = PRESET_HP[m.view];
    onOpenFull?.(m.nav, m.view, m.tab || preset ? { ...(m.tab && { tab: m.tab }), ...(preset && { preset }) } : undefined);
  };
  const kata = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const cocok = (teks) => kata.every((k) => teks.toLowerCase().includes(k));
  const hasil = kata.length ? [
    ...menuHp.filter((m) => cocok(m.label)).map((m) => ({ ...m, kunci: `hp-${m.id}` })),
    ...kelompok.flatMap((g) => g.items.filter((m) => cocok(`${m.label} ${m.induk} ${g.label}`))
      .map((m) => ({ ...m, kunci: `${m.view}-${m.tab || ""}`, induk: kembar?.(m.view) ? "Tampilan lengkap" : [g.label, m.induk].filter(Boolean).join(" › "), onOpen: () => buka(m) }))),
  ] : [];
  return (
    <div className="space-y-3" data-testid="menu-hp">
      <SearchInput value={q} onChange={setQ} placeholder="Cari menu" ariaLabel="Cari menu" testId="menu-hp-cari" className="kn-search-touch" />
      {kata.length > 0 ? (
        <div className="m-card px-4" data-testid="menu-hp-hasil">
          {hasil.length === 0 && <EmptyState title={`Tidak ada menu bernama "${q.trim()}".`} actionLabel="Hapus pencarian" onAction={() => setQ("")} testId="menu-hp-kosong" />}
          {hasil.map((m) => <Baris key={m.kunci} label={m.label} induk={m.induk} onClick={m.onOpen} testId={`menu-hp-hasil-${m.kunci}`} />)}
        </div>
      ) : (
        <>
          {children}
          {menuHp.length > 0 && !children && (
            <div className="m-card px-4">{menuHp.map((m) => <Baris key={m.id} label={m.label} onClick={m.onOpen} testId={`menu-hp-${m.id}`} />)}</div>
          )}
          {onOpenFull && kelompok.map((g) => ({ ...g, items: g.items.filter((m) => !kembar?.(m.view)) })).filter((g) => g.items.length).map((g) => (
            <MoreSection key={g.id} id={g.id} title={g.label} count={g.items.length} defaultOpen={g.terbuka}>
              {g.items.map((m) => <Baris key={`${m.nav}-${m.view}-${m.tab || ""}`} label={m.label} induk={m.induk} onClick={() => buka(m)} testId={`${testPrefix}${m.view}`} />)}
            </MoreSection>
          ))}
          {akhir}
        </>
      )}
    </div>
  );
}
