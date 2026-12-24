/** HistoryPanel — riwayat lengkap desain: saring per kelompok peristiwa, tampilkan aktor · waktu · detail (sebelum → sesudah). */
import { useMemo, useState } from "react";
import FilterSelect from "../../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import { DESIGN_EVENT_LABEL, DESIGN_HISTORY_GROUPS, DESIGN_STATUS_META, fmtScore, roundLabel } from "../rndMeta";
import { formatDateTime } from "../../../utils/formatters";

const fmtAt = (iso) => (iso ? formatDateTime(iso) : "");   // 23 Okt — baku WIB
const groupOf = (ev) => DESIGN_HISTORY_GROUPS.find((g) => g.events?.includes(ev))?.key || "lifecycle";
const fmtVal = (v) => {
  if (v === null || v === undefined || v === "") return "—";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "—";
  if (typeof v === "boolean") return v ? "ya" : "tidak";
  return String(v);
};

export default function HistoryPanel({ design }) {
  const [group, setGroup] = useState("");
  const [q, setQ] = useState("");
  const rows = useMemo(() => {
    const all = [...(design.timeline || [])].sort((a, b) => (a.at < b.at ? 1 : -1));
    const term = q.trim().toLowerCase();
    return all.filter((e) => (!group || groupOf(e.event) === group)
      && (!term || [DESIGN_EVENT_LABEL[e.event], e.note, e.by, e.sample_number, e.product_sku].some((v) => (v || "").toLowerCase().includes(term))));
  }, [design.timeline, group, q]);
  const counts = useMemo(() => {
    const c = {};
    (design.timeline || []).forEach((e) => { const g = groupOf(e.event); c[g] = (c[g] || 0) + 1; });
    return c;
  }, [design.timeline]);

  return (
    <div data-testid="design-history-panel" className="grid gap-3">
      <ListToolbar testId="design-history">
        <SearchInput value={q} onChange={setQ} placeholder="Cari di riwayat" testId="design-history-search" />
        <FilterSelect label="Jenis" value={group} onChange={setGroup} testId="design-history-filter"
          options={DESIGN_HISTORY_GROUPS.map((g) => ({ value: g.key, label: g.label, count: g.key ? counts[g.key] || 0 : (design.timeline || []).length }))} />
      </ListToolbar>
      {!rows.length ? <p className="text-fs-14 text-kn-text-2" data-testid="design-history-empty">Tidak ada riwayat yang cocok.</p>
        : <ol className="divide-y divide-kn-row text-fs-14" data-testid="design-history-list">{rows.map((e) => <HistoryRow key={e.id} e={e} />)}</ol>}
    </div>
  );
}

function HistoryRow({ e }) {
  const st = (k) => DESIGN_STATUS_META[k]?.label || k;
  const tambahan = [
    e.sample_number, e.product_sku,
    ["approve", "scored"].includes(e.event) && e.score !== null && e.score !== undefined && `nilai akhir ${fmtScore(e.score)}`,
    e.to_status && e.from_status && e.from_status !== e.to_status && `dari ${st(e.from_status)} ke ${st(e.to_status)}`,
  ].filter(Boolean).join(", ");
  return (
    <li className="py-2" data-testid={`design-history-${e.event}`}>
      {DESIGN_EVENT_LABEL[e.event] || e.event}{tambahan && <span className="text-kn-text-2">, {tambahan}</span>}{e.note && e.note !== DESIGN_EVENT_LABEL[e.event] && <span className="text-kn-text-2">: {e.note}</span>}
      {e.event === "release_hold" && e.hold_reason && <span className="block text-kn-text-2">Ditahan sejak {fmtAt(e.held_since)}: {e.hold_reason}</span>}
      {Array.isArray(e.changes) && e.changes.length > 0 && (
        <ul className="text-kn-text-2" data-testid="design-history-changes">{e.changes.map((c) => <li key={c.field}>{c.label}: dari {fmtVal(c.from)} menjadi <span className="text-kn-text">{fmtVal(c.to)}</span></li>)}</ul>
      )}
      <span className="block text-fs-12 text-kn-text-2">{[e.by || "Sistem", fmtAt(e.at), e.version && roundLabel(e.version)].filter(Boolean).join(", ")}</span>
    </li>
  );
}
