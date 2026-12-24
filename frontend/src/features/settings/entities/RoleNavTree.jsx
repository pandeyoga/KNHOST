/** L01 LN-015 — tingkat Menu → Tab dalam satu modul: centang = tampil untuk peran ini.
 *  Menyembunyikan tab tidak memberi/mencabut izin aktivitas; server tetap menjaga API. */
import { HUB_TABS } from "../../../config/hubTabs";
import { PAGE_META } from "../../../config/navMeta";
import { NAV_STRUCTURE } from "../../../config/navStructure";
import { resolveAlias } from "../../../config/viewAliases";

const NAV_LABEL = (() => {
  const out = {};
  const walk = (list) => (list || []).forEach((e) => {
    if (e.id && e.label) out[e.id] = e.label;
    if (e.groupId && e.label) out[e.groupId] = e.label;
    walk(e.items);
  });
  walk(NAV_STRUCTURE);
  Object.values(HUB_TABS).flat().forEach((t) => { if (!out[t.view]) out[t.view] = t.label; });
  return out;
})();
export const titleOf = (id) => NAV_LABEL[id] || PAGE_META[id]?.title || id;

// KP-T9 — tab hub yang dinaikkan dari bagian layar wadah lama ikut tersembunyi bila id wadahnya disembunyikan
// (`inheritsHiddenFrom`, navigationConfig.hubTabsForRole). Editor menulisnya apa adanya: centang mati + alasan di samping.
const INHERITS = Object.fromEntries(Object.values(HUB_TABS).flat()
  .filter((t) => t.inheritsHiddenFrom).map((t) => [t.view, [].concat(t.inheritsHiddenFrom)]));
export const inheritedHiddenBy = (tabId, hidden) => (INHERITS[tabId] || []).find((id) => hidden.has(id)) || "";
const sourceLabel = (id) => resolveAlias(id)?.label || titleOf(id);

// PR-T6 (PR-UX-…) — id GRUP sidebar (mis. Pengaturan, Penjualan) dan id menu hub dimiliki bersama banyak modul: dulu
// tampil sebagai centang biasa di "Menu lain" dan satu centang menyembunyikan seluruh grup. Kini tidak ditampilkan.
const SHARED_IDS = (() => {
  const out = new Set(Object.keys(HUB_TABS));
  const walk = (list) => (list || []).forEach((e) => {
    if (e.groupId) out.add(e.groupId);
    if (e.hub && e.id) out.add(e.id);
    walk(e.items);
  });
  walk(NAV_STRUCTURE);
  return out;
})();

export function navTree(module) {
  const nav = new Set(module.nav || []);
  const menus = [];
  const used = new Set();
  Object.entries(HUB_TABS).forEach(([hub, tabs]) => {
    const inMod = tabs.filter((t) => nav.has(t.view) && !t.hidden);
    if (!inMod.length) return;
    inMod.forEach((t) => used.add(t.view));
    used.add(hub);
    menus.push({ id: hub, label: titleOf(hub), tabs: inMod.map((t) => ({ id: t.view, label: t.label })) });
  });
  const single = [...nav].filter((v) => !used.has(v) && !SHARED_IDS.has(v));
  if (single.length) menus.push({ id: `${module.id}-lain`, label: "Menu lain", tabs: single.map((v) => ({ id: v, label: titleOf(v) })) });
  return menus;
}

export default function RoleNavTree({ module, hidden, original, disabled, off, onToggle, onSetMany }) {
  const menus = navTree(module);
  if (!menus.length) return null;
  return (
    <div className="space-y-1.5" data-testid={`role-nav-tree-${module.id}`}>
      <p className="text-fs-12 font-semibold text-kn-text">Menu & tab yang tampil {off && <span className="font-normal text-kn-danger-text">· modul “Tidak ada”: semua tersembunyi</span>}</p>
      <p className="text-fs-12 text-kn-text-2" data-testid={`role-nav-tree-note-${module.id}`}>Menyembunyikan hanya merapikan menu; izin tetap berlaku.</p>
      {menus.map((m) => {
        const shown = m.tabs.filter((t) => !hidden.has(t.id) && !inheritedHiddenBy(t.id, hidden)).length;
        const state = shown === 0 ? "none" : shown === m.tabs.length ? "all" : "partial";
        return (
          <div key={m.id} className="rounded-md border border-kn-divider bg-white px-2.5 py-1.5" data-testid={`role-nav-menu-${module.id}-${m.id}`}>
            <label className="flex items-center gap-1.5 text-fs-13 font-bold">
              <input type="checkbox" disabled={disabled || off} data-testid={`role-nav-menu-check-${module.id}-${m.id}`}
                     checked={state === "all"} ref={(el) => { if (el) el.indeterminate = state === "partial"; }}
                     onChange={() => onSetMany(m.tabs.map((t) => t.id), state !== "all")} />
              {m.label} <span className="font-normal text-kn-neutral">{shown}/{m.tabs.length} tab</span>
            </label>
            <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 pl-5">
              {m.tabs.map((t) => {
                const changed = original.has(t.id) !== hidden.has(t.id);
                const ikut = inheritedHiddenBy(t.id, hidden);
                return (
                  <label key={t.id} className={`flex items-center gap-1 text-fs-12 ${changed ? "font-semibold text-kn-warning-text" : "text-kn-text"}`}>
                    <input type="checkbox" disabled={disabled || off || !!ikut} data-testid={`role-nav-tab-${module.id}-${t.id}`}
                           checked={!hidden.has(t.id) && !ikut} onChange={() => onToggle(t.id)} />
                    {t.label}
                    {ikut && (
                      <span className="text-fs-12 font-normal text-kn-text-2" data-testid={`role-nav-tab-inherited-${module.id}-${t.id}`}>
                        (ikut disembunyikan bersama {sourceLabel(ikut)})
                      </span>
                    )}
                  </label>
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}
