/**
 * SettingsBrowser — tampilan daftar pengaturan: bilah satu baris, lalu satu baris per aturan yang diubah di tempat.
 *
 * Dipakai layar domain `settings-cfg-*`, "Semua pengaturan" (Riwayat & Kesehatan), hasil cari di atas semua halaman
 * Pengaturan (`cari/PengaturanCari.jsx`), Komisi & Insentif, Kebijakan Retur, dan Jadwal bayar antar-PT. Mesin datanya
 * `useSettingsBrowser` (SettingsHub.jsx).
 *
 * G7-L6 (gambar contoh pemilik) — kelompok dipilih dari daftar pilihan, "Semua kelompok" membuka semuanya dengan judul
 * tebal per sub-judul. Layar yang aturannya sangat banyak (> `BATAS_TERBUKA`, mis. Keuangan) membuka sub-judul pertama
 * saja; sisanya tertutup dengan jumlahnya. Aturan yang tidak dipakai sistem hanya tampil di "Semua pengaturan" dan di
 * hasil cari.
 *
 * KF-T4 — sub-judul "Lanjutan (teknis)" tertutup bawaan; saringan Semua · Sudah diubah · Risiko tinggi · tiga tema (di
 * "Semua pengaturan" tema berlaku lintas kelompok).
 *
 * KA-9 (R16) — `embedded` (awalan testid, mis. "scheme-price"): mode tertanam di layar domain yang memuat beberapa daftar
 * terkunci sekaligus (tab Skema & Tarif). Tanpa bilah, tanpa kepala kelompok; cakupan = PT dari pemilih PT halaman.
 * Tautan "PT dengan nilai sendiri" memanggil `onPickEntity`; aturan grup tanpa `caps.global_write` = hanya baca.
 */
import { useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronRight, ShieldCheck, SlidersHorizontal } from "lucide-react";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import LinkCard from "../../../components/LinkCard";
import SettingCard from "./SettingCard";
import SettingsScopeBar from "./SettingsScopeBar";
import { WhyThisValueDrawer, SimulatorPanel, ChangeHistoryDrawer } from "./ConfigDrawers";
import { CARD_FILTERS, cardFilterOk, idNum, weightSetSummaries } from "./configApi";
import { HelpTip } from "../../../components/ListPageParts";
import ListToolbar from "../../../components/ListToolbar";
import { CONFIG_GROUPS } from "./configDeepLink";
import { entityShortById } from "../../../utils/entityLabel";

/** Lebih dari sekian aturan sekaligus → sub-judul tertutup kecuali yang pertama. */
export const BATAS_TERBUKA = 90;

/** Susun butir menjadi [{ id, label, advanced, items }] menurut sub-judul kelompoknya (urutan registry). */
function bySection(items, sections) {
  const out = (sections || []).map((x) => ({ ...x, items: [] }));
  const idx = new Map(out.map((x) => [x.id, x]));
  const lain = { id: "_lain", label: "Lainnya", advanced: false, items: [] };
  items.forEach((it) => (idx.get(it.section) || lain).items.push(it));
  return [...out, lain].filter((x) => x.items.length);
}

function Section({ s, sec, entities, scopeName, defaultOpen, peers, tid = "cfg", pickEntity, readOnly = false, lipat = false }) {
  const [open, setOpen] = useState(defaultOpen);
  useEffect(() => { if (defaultOpen) setOpen(true); }, [defaultOpen]);
  const cards = (
    <div className="cfg-cards">
      {sec.items.map((item) => (
        // Pembungkus fokus deep-link — testid SENGAJA beda dari kartunya (`cfg-card-<key>` di SettingCard).
        <div key={item.key} ref={(el) => { s.cardRefs.current[item.key] = el; }}
          className={s.highlight === item.key ? "cfg-card-focus" : ""}
          data-testid={`cfg-card-wrap-${item.key}`} data-focused={s.highlight === item.key ? "1" : "0"}>
          <SettingCard item={item} scopeType={s.scopeType} scopeId={s.scopeId} scopeLabel={scopeName}
            wiring={s.health[item.key]} canEdit={item.can_edit !== false && !readOnly}
            onSave={s.onSave} onReset={s.onReset} onClearEntity={s.onClearEntity}
            onWhy={(it) => s.setWhy(it)} onSimulate={(it, draft) => s.setSim({ entry: it, draft })}
            onHistory={(it) => s.setHist({ entry: it })}
            onCancelScheduled={s.onCancelScheduled} entities={entities}
            collapsible open={s.openKeys.has(item.key)} onToggle={s.toggleOpen} onDirty={s.onDirty}
            onPickEntity={pickEntity} restore={s.restore} peers={peers} />
        </div>
      ))}
    </div>
  );
  const judul = sec.advanced ? `Lanjutan (teknis): ${sec.label}` : sec.label;
  if (!sec.advanced && !lipat) {
    return (
      <section className="cfg-section" data-testid={`${tid}-section-${sec.id}`}>
        <h4 className="cfg-section-title">{judul}{sec.help ? <HelpTip text={sec.help} label={`Isi ${sec.label}`} /> : null}</h4>
        {cards}
      </section>
    );
  }
  return (
    <section className="cfg-section" data-testid={`${tid}-section-${sec.id}`}>
      <button type="button" className="cfg-section-toggle" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        data-testid={`${tid}-section-toggle-${sec.id}`}>
        {open ? <ChevronDown size={16} aria-hidden="true" /> : <ChevronRight size={16} aria-hidden="true" />}
        <span>{judul}</span>
        <span className="cfg-section-count">{sec.items.length} aturan</span>
      </button>
      {open ? cards : null}
    </section>
  );
}

/** Bagian daftar yang sudah jadi: dipakai layar daftar dan hasil cari. */
export function DaftarAturan({ s, blocks, entities = [], tid = "cfg", pickEntity = undefined, readOnly = false, lipat = false }) {
  const scopeName = useMemo(
    () => (s.scopeType === "entity" && s.scopeId ? entityShortById(entities, s.scopeId) : "Semua PT"),
    [s.scopeType, s.scopeId, entities]);
  // PY-T3 — butir lain yang termuat (kunci → butir) untuk keterangan kunci pasangan di kartu (`SettingKeyExtra`).
  const peers = useMemo(() => Object.fromEntries(s.items.map((i) => [i.key, i])), [s.items]);
  return blocks.map((sec, n) => (
    <div key={sec.kunci || sec.id} className="contents">
      {sec.kepala ? (
        <ListToolbar className="!mb-0" judul={sec.kepala.label} testId={`cfg-group-head-${sec.kepala.id}`}>
          <HelpTip text={sec.kepala.question ? `Kelompok ini menjawab: ${sec.kepala.question}` : ""} label="Isi kelompok ini" />
        </ListToolbar>
      ) : null}
      <Section s={s} sec={sec} entities={entities} scopeName={scopeName} peers={peers} tid={tid} lipat={lipat}
        pickEntity={pickEntity || (tid === "cfg" ? s.pickEntity : undefined)} readOnly={readOnly}
        defaultOpen={(lipat && n === 0 && !sec.advanced && sec.id !== "tidak-dipakai") || s.section === sec.id || sec.items.some((i) => i.key === s.highlight)} />
    </div>
  ));
}

/** Jendela penjelas yang dibuka dari baris: kenapa, coba dulu, riwayat. */
export function JendelaAturan({ s, entities = [] }) {
  return (
    <>
      {s.why ? <WhyThisValueDrawer entry={s.why} ctx={s.ctx} onClose={() => s.setWhy(null)} /> : null}
      {s.sim ? <SimulatorPanel entry={s.sim.entry} ctx={s.ctx} draftValue={s.sim.draft} onClose={() => s.setSim(null)} /> : null}
      {s.hist ? (
        <ChangeHistoryDrawer entry={s.hist.entry} group={s.hist.group} tema={s.hist.tema} groupLabel={s.hist.label}
          entities={entities} onClose={() => s.setHist(null)}
          onRestore={s.hist.entry && s.hist.entry.can_edit !== false ? (row) => {
            s.setRestore({ key: s.hist.entry.key, value: row.value, nonce: Date.now() });
            s.setHist(null);
          } : null} />
      ) : null}
    </>
  );
}

/** Butir per kelompok (urutan registri), untuk hasil cari dan tema lintas kelompok. */
export function perKelompok(items) {
  return CONFIG_GROUPS.map((g) => ({ id: g.id, label: g.label, advanced: false, items: items.filter((i) => i.group === g.id) }))
    .filter((b) => b.items.length);
}

export default function SettingsBrowser({ s, entities = [], groupNav = "side", excludeLink = null, searchPlaceholder = "",
  embedded = "", onPickEntity = null, hasilTambahan = null, tanpaCari = false }) {
  const tid = embedded || "cfg";
  // R16 — tertanam: tautan "PT dengan nilai sendiri" tidak boleh memindah cakupan satu bagian diam-diam (tanpa pemilih
  // cakupan) — dikirim ke pemilih PT halaman (`onPickEntity`) atau tidak berbuat apa-apa. Aturan grup tanpa hak
  // `caps.global_write` = hanya baca (bilah menonaktifkan pilihan itu; di sini tidak ada bilahnya).
  const pickEntity = embedded ? (onPickEntity || undefined) : s.pickEntity;
  const readOnly = !!embedded && s.scopeType === "global" && !s.caps?.global_write;
  useEffect(() => { if (s.setEntities) s.setEntities(entities); }, [entities, s]);
  const { items, term, groups, group } = s;
  const activeGroup = s.semua ? (groups.length === 1 ? groups[0] : null) : groups.find((g) => g.id === group);
  const shown = items.filter((i) => cardFilterOk(i, s.filter));
  const aktif = shown.filter((i) => i.status !== "not_used");
  // G7-L6 — aturan yang tidak berlaku tidak lagi memenuhi layar domain; tetap ada di "Semua pengaturan" dan hasil cari.
  const domain = s.bolehSemua || !!s.tema;
  const tidakDipakai = domain && !term ? [] : shown.filter((i) => i.status === "not_used");
  const weightSets = useMemo(() => weightSetSummaries(items), [items]);
  const crossTheme = !s.locked && !term && ["persetujuan", "pengingat", "toleransi"].includes(s.filter);
  const sectionsOf = (gid) => (groups.find((g) => g.id === gid)?.sections
    || CONFIG_GROUPS.find((g) => g.id === gid)?.sections || []);
  // Hasil cari / tema lintas kelompok: per kelompok; "Semua kelompok": per kelompok lalu per sub-judul; selain itu per
  // sub-judul kelompok aktif.
  const semuaBlok = () => groups.flatMap((g) => bySection(aktif.filter((i) => i.group === g.id), sectionsOf(g.id))
    .map((sec, n) => ({ ...sec, kunci: `${g.id}|${sec.id}`, ...(n === 0 && groups.length > 1 && { kepala: g }) })));
  const blocks = term || crossTheme || s.tema ? perKelompok(aktif) : s.semua ? semuaBlok() : bySection(aktif, sectionsOf(group));
  const lipat = !term && s.semua && aktif.length > BATAS_TERBUKA;
  const kosong = !s.loading && !s.denied && !s.error && shown.length - (domain && !term ? shown.length - aktif.length : 0) === 0;
  const riwayat = () => s.setHist(s.tema ? { group, tema: s.tema, label: "Aturan di layar ini" }
    : activeGroup ? { group: activeGroup.id, label: activeGroup.label }
      : { group: groups.map((g) => g.id).join(","), label: "Aturan di layar ini" });

  return (
    <>
      {!embedded && (
        <SettingsScopeBar s={s} entities={entities} searchPlaceholder={searchPlaceholder} tanpaCari={tanpaCari}
          jumlah={s.loading && !items.length ? null : (domain && !term ? aktif.length : shown.length)}
          onRiwayat={groups.length && !tanpaCari ? riwayat : null} />
      )}

      <div className="cfg-body cfg-body-single" data-testid={groupNav === "side" ? "cfg-group-nav" : undefined}>
        <section className="cfg-list">
          {s.denied ? (
            <div className="cfg-notice info" data-testid={`${tid}-denied`}>
              <ShieldCheck size={15} />
              <span>{s.denied}</span>
            </div>
          ) : <ErrorNotice message={s.error} onRetry={s.load} testId={embedded ? `${tid}-error` : undefined} />}
          {term ? (
            <p className="cfg-pita" data-testid="cfg-search-result-head">
              <span>{shown.length} aturan cocok dengan “{term}” {s.locked && !s.cariSemua ? "di layar ini" : "di semua pengaturan"}.{" "}
                <button type="button" className="cfg-link-btn" onClick={() => s.setQ("")} data-testid="cfg-back-to-group">
                  Hapus pencarian</button></span>
            </p>
          ) : crossTheme ? (
            <p className="cfg-pita" data-testid="cfg-theme-head">
              {(CARD_FILTERS.find((f) => f.key === s.filter) || {}).label}: {shown.length} aturan dari semua kelompok.
            </p>
          ) : activeGroup && !embedded && !s.tema && groups.length > 1 ? (
            <ListToolbar className="!mb-0" judul={activeGroup.label} testId="cfg-group-head">
              <HelpTip text={activeGroup.question ? `Kelompok ini menjawab: ${activeGroup.question}` : ""}
                testId="cfg-group-question" label="Isi kelompok ini" />
            </ListToolbar>
          ) : null}
          {term && hasilTambahan}

          {s.loading ? <p className="cfg-hint" data-testid={`${tid}-loading`}>Memuat pengaturan…</p> : null}
          {kosong ? (
            term ? (
              <EmptyState kind="filtered" compact testId={`${tid}-empty`} title={`Tidak ada aturan yang cocok dengan “${term}”.`}
                text="Coba kata lain, misalnya “denda”, “PPN”, atau “lot”." onReset={() => s.setQ("")} />
            ) : s.filter !== "all" ? (
              <EmptyState kind="filtered" compact testId={`${tid}-empty`} title="Tidak ada aturan yang cocok dengan saringan ini."
                text="" onReset={() => s.setFilter("all")} />
            ) : <EmptyState compact testId={`${tid}-empty`} title="Belum ada aturan di kelompok ini." />
          ) : null}

          {/* Keputusan pemilik K-08 (26 Okt) — kelompok bobot ditampilkan sebagai porsi dari 100%. */}
          {!s.loading && weightSets.map((w) => (
            <div key={w.id} className={`cfg-notice info ${w.total === 100 ? "" : "cfg-notice-warn"}`}
              data-testid={`cfg-weight-total-${w.id}`}>
              <SlidersHorizontal size={15} />
              <span>
                <b>{w.label}:</b>{" "}
                {w.parts.map((p) => `${p.name} ${idNum(p.value)}%`).join(" + ")} ={" "}
                <b data-testid={`cfg-weight-total-${w.id}-sum`}>{idNum(w.total)}%</b>
                {w.total === 100 ? "."
                  : w.total > 0
                    ? ` — bukan 100%, jadi sistem menyetarakannya ke 100%: ${w.parts.map((p) => `${p.name} ${idNum(p.share, 1)}%`).join(" + ")}. Sesuaikan agar jumlahnya 100%.`
                    : " — semua bobot 0, nilai tidak bisa dihitung."}
              </span>
            </div>
          ))}

          {!s.loading ? (
            <DaftarAturan key={`${group}|${s.semua}|${term}|${lipat}`} s={s} blocks={blocks} entities={entities} tid={tid}
              pickEntity={pickEntity} readOnly={readOnly} lipat={lipat} />
          ) : null}
          {!s.loading && tidakDipakai.length ? (
            <DaftarAturan s={s} entities={entities} tid={tid} pickEntity={pickEntity} readOnly={readOnly} lipat={!term}
              blocks={[{ id: "tidak-dipakai", label: "Tidak dipakai sistem", advanced: false, items: tidakDipakai }]} />
          ) : null}
          {/* Pengaturan yang diatur di layar lain — di bawah daftar, tidak menghalangi isi (pola UI 16 Nov). */}
          {excludeLink && s.hiddenCount > 0 ? (
            <LinkCard {...excludeLink} summary={`${s.hiddenCount} pengaturan`} />
          ) : null}
        </section>
      </div>

      <JendelaAturan s={s} entities={entities} />
    </>
  );
}
