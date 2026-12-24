/**
 * SettingsGroupView — satu halaman aturan per urusan (`settings-cfg-*`, peta di `config/configGroupViews.js`).
 *
 * Fase 3 · P2 (P16-K1) — mesinnya SAMA untuk semua halaman (`useSettingsBrowser` + `SettingsBrowser`); tidak ada form
 * kedua. G7-L6 (gambar contoh pemilik) — semua aturan halaman ini tampil sekaligus, satu baris per aturan dan diubah di
 * tempat; kotak carinya mencari di SEMUA pengaturan (dulu hanya di kelompok ini, dan ada layar "Cari Semua Pengaturan"
 * tersendiri). Penempatan tim R&D pindah ke Pengguna & Hak Akses › Tim R&D.
 * KP-T9 (KP-29) — di bawah daftar: tautan ke pengaturan yang tinggal di layar lain (`SettingsLinkCards`).
 *
 * Deep link `openConfig({ key, group })` mendarat di sini bila kelompoknya milik layar ini (hooks/useDeepLinks.js).
 */
import { useState } from "react";
import useViewPreset from "../../../hooks/useViewPreset";
import { COMMISSION_LINK, SettingsBrowser, SettingsNotice, useSettingsBrowser } from "../config/SettingsHub";
import { CONFIG_GROUP_VIEWS } from "../config/configGroupViews";
import HalamanCocok from "../cari/HalamanCocok";
import SettingsLinkCards from "./SettingsLinkCards";

/** Layar lama yang kini alias (`config/viewAliases.js`): rute cadangan merender layar tujuannya pada sub-judul yang dulu
 *  jadi isinya. */
export const CFG_VIEW_ALIASES = {
  "settings-cfg-notify": { view: "settings-cfg-documents", section: "pemberitahuan" },
};

export default function SettingsGroupView({
  view: viewProp, selectedEntity, entities = [],
  focusKey = "", focusGroup = "", focusNonce = 0, onFocusConsumed,
}) {
  const alias = CFG_VIEW_ALIASES[viewProp] || null;
  const view = alias ? alias.view : viewProp;
  const cfg = CONFIG_GROUP_VIEWS[view] || { groups: [] };
  // KF-T4 — preset `{ section }` (alias / tautan) membuka sub-judul yang dituju.
  const [presetSection, setPresetSection] = useState(alias ? alias.section : "");
  const [presetNonce, setPresetNonce] = useState(alias ? 1 : 0);
  useViewPreset(view, (p) => { if (p.section) { setPresetSection(p.section); setPresetNonce((n) => n + 1); } });
  const s = useSettingsBrowser({
    selectedEntity, groupIds: cfg.groups, excludeKeys: cfg.excludeKeys || null, tema: cfg.tema || "",
    semuaKelompok: true, cariSemua: true, focusWithoutSearch: true,
    focusKey, focusGroup, focusSection: focusKey || focusGroup ? "" : presetSection,
    focusNonce: focusNonce || (presetNonce ? -presetNonce : 0), onFocusConsumed,
  });

  return (
    <div className="cfg-hub cfg-group-view" data-testid={`settings-group-${view}`}>
      <SettingsNotice s={s} />
      <SettingsBrowser s={s} entities={entities} groupNav="chips"
        excludeLink={cfg.excludeLink || (cfg.excludeKeys ? COMMISSION_LINK : null)}
        hasilTambahan={<HalamanCocok term={s.term} />} />
      {s.term ? null : <SettingsLinkCards view={view} />}
    </div>
  );
}
