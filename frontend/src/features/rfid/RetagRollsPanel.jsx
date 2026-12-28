/**
 * KODE Task 8: panel "Ganti tag". Cari roll yang punya tag RFID hidup (`GET /rfid/retag-candidates`; cakupan PT dan lokasi tugas
 * dijaga server), saring, pilih banyak, lalu dialog `PrintRfidDialog mode="retag"` → satu cetakan untuk semua roll terpilih.
 * Izin `wms.approve`, sama dengan ganti tag per roll. Urutan pilihan = urutan cetak.
 */
import { useEffect, useMemo, useState } from "react";
import { Search, Tag } from "lucide-react";
import Button from "../../components/Button";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import SaringanGudang from "../../components/SaringanGudang";
import SaringanPt from "../../components/SaringanPt";
import HelpTip from "../../components/HelpTip";
import { canCurrent } from "../../config/roles";
import axios, { API } from "../../services/apiClient";
import PrintRfidDialog from "./PrintRfidDialog";
import { selectionSummary, toggleAll } from "./printCandidateList";
import { q } from "./rfidShared";
import { useEntityScope } from "../../context/EntityScopeContext";

export const NO_RETAG_FILTER = { artikel: "", product: "", lot: "", warehouse: "" };
const KEYS = {
  artikel: [(r) => r.template_id || r.template_name || "", (r) => r.template_name || "Tanpa artikel"],
  product: [(r) => r.product_id || "", (r) => r.product_name || r.sku || "Tanpa nama"],
  lot: [(r) => r.lot || "", (r) => r.lot || "Tanpa lot"],
  warehouse: [(r) => r.warehouse_id || "", (r) => r.warehouse_name || "Tanpa gudang"],
};

/** Pilihan saringan (dengan jumlah) dari baris yang dimuat. Murni (teruji). */
export function retagFilterOptions(rows) {
  const out = {};
  Object.entries(KEYS).forEach(([name, [keyOf, labelOf]]) => {
    const m = new Map();
    rows.forEach((r) => {
      const k = keyOf(r) || "__none__";
      const cur = m.get(k) || { key: k, label: labelOf(r), count: 0 };
      cur.count += 1; m.set(k, cur);
    });
    out[name] = [...m.values()].sort((a, b) => a.label.localeCompare(b.label, "id"));
  });
  return out;
}

/** Baris yang lolos saringan (semua saringan sekaligus). Murni (teruji). */
export function filterRetagRows(rows, f) {
  return rows.filter((r) => Object.entries(KEYS).every(([name, [keyOf]]) => !f[name] || (keyOf(r) || "__none__") === f[name]));
}

export default function RetagRollsPanel({ whId }) {
  const canRetag = canCurrent("wms", "approve");
  const { saringPt } = useEntityScope() || {};
  const [term, setTerm] = useState("");
  const [rows, setRows] = useState([]);
  const [meta, setMeta] = useState(null);
  const [st, setSt] = useState({ loading: false, error: null });
  const [filter, setFilter] = useState(NO_RETAG_FILTER);
  const [selected, setSelected] = useState([]);
  const [open, setOpen] = useState(false);
  const [msg, setMsg] = useState("");
  const load = async (text) => {
    setSt({ loading: true, error: null });
    try {
      const t = (text ?? term).trim();
      const { data } = await axios.get(`${API}/rfid/retag-candidates`, {
        params: { ...(whId ? { warehouse_id: whId } : {}), ...(t ? { q: t } : {}) } });
      const got = data.rolls || [];
      const ids = new Set(got.map((r) => r.id));
      setRows(got);
      setMeta({ truncated: !!data.truncated, limit: data.limit });
      setSelected((s) => s.filter((id) => ids.has(id)));
      setSt({ loading: false, error: null });
    } catch (e) { setSt({ loading: false, error: e }); }
  };
  useEffect(() => {
    if (!canRetag) return;
    setTerm(""); setFilter(NO_RETAG_FILTER); setSelected([]); setMsg("");
    load("");
  }, [whId, canRetag, saringPt]);   // muat ulang hanya saat gudang / izin berubah (bukan tiap ketik pencarian)
  const opts = useMemo(() => retagFilterOptions(rows), [rows]);
  const shown = useMemo(() => filterRetagRows(rows, filter), [rows, filter]);
  if (!canRetag) return null;
  const pickable = shown.filter((r) => !r.blocked).map((r) => r.id);
  const selPos = new Map(selected.map((id, i) => [id, i + 1]));
  const allSel = pickable.length > 0 && pickable.every((id) => selPos.has(id));
  const toggle = (id) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const setF = (k) => (v) => setFilter((f) => ({ ...f, [k]: v || "" }));
  const filtering = Object.values(filter).some(Boolean);
  const cari = (e) => { e.preventDefault(); setFilter(NO_RETAG_FILTER); load(term); };
  return (
    <div className="space-y-2" data-testid="rfid-retag-panel">
      {msg && <div data-testid="rfid-retag-msg" role="status" className="text-fs-13 font-semibold text-kn-success-text">{msg}</div>}
      <ListToolbar testId="rfid-retag-toolbar" judul={<span data-testid="rfid-retag-card">Roll yang sudah bertag ({rows.length})</span>} actions={(<>
        <Button testId="rfid-retag-selectall" disabled={!pickable.length} onClick={() => setSelected((x) => toggleAll(x, pickable))}>{allSel ? "Batal pilih semua" : `Pilih semua hasil (${pickable.length})`}</Button>
        <Button jenis="utama" icon={Tag} testId="rfid-retag-open" disabled={!selected.length} onClick={() => { setMsg(""); setOpen(true); }}>Ganti tag ({selected.length})</Button>
      </>)} count={filtering ? `${shown.length} dari ${rows.length} roll` : `${rows.length} roll`}>
        <form onSubmit={cari} className="flex min-w-0 items-center gap-2" data-testid="rfid-retag-search-form">
          <SearchInput value={term} onChange={setTerm} testId="rfid-retag-search" placeholder="Cari artikel, produk, lot, atau nomor roll" />
          <SaringanPt />
          <Button type="submit" icon={Search} testId="rfid-retag-search-btn">Cari</Button>
        </form>
        {rows.length > 0 && [["artikel", "Saring artikel", "Semua artikel"], ["product", "Saring produk", "Semua produk"], ["lot", "Saring lot", "Semua lot"]].map(([k, aria, semua]) => (
          <FilterSelect key={k} testId={`rfid-retag-f-${k}`} ariaLabel={aria} clearable allLabel={semua} value={filter[k]} onChange={setF(k)} options={opts[k]} />))}
        {rows.length > 0 && <SaringanGudang testId="rfid-retag-f-warehouse" ariaLabel="Saring gudang" value={filter.warehouse} onChange={setF("warehouse")} options={opts.warehouse} />}
        <HelpTip testId="rfid-retag-hint" label="Tentang ganti tag" text="Label baru memakai kode tag baru. Tag lama berlaku sampai label barunya tercetak, lalu label lama dicabut." />
      <p className="basis-full text-fs-13 text-kn-text-2" data-testid="rfid-retag-summary">{selectionSummary(selected, rows)}
        {selected.length > 0 && <Button jenis="teks" kecil className="ml-2" testId="rfid-retag-clear" onClick={() => setSelected([])}>Kosongkan pilihan</Button>}</p>
      </ListToolbar>
      {meta?.truncated && <p className="text-fs-12 text-kn-warning-text" data-testid="rfid-retag-truncated">Hanya {meta.limit} roll pertama yang tampil. Persempit pencarian.</p>}
      <ResponsiveTable testId="rfid-retag-table" terpilih={(r) => selPos.has(r.id)} rows={shown} rowKey="id" rowTestId={(r) => `rfid-retag-row-${r.id}`} what="roll bertag" loading={st.loading} error={st.error} onRetry={() => load()}
        filtered={filtering} onReset={() => setFilter(NO_RETAG_FILTER)} empty="Tidak ada roll bertag yang cocok." columns={[
          { key: "pilih", header: "Pilih", mobile: "title", render: (r) => (
            <label className="inline-flex items-center gap-2"><input type="checkbox" checked={selPos.has(r.id)} disabled={!!r.blocked} onChange={() => toggle(r.id)} aria-label={`Pilih roll ${r.roll_no}`} />
              <b>{r.roll_no}</b>{selPos.has(r.id) && <span className="text-kn-action">#{selPos.get(r.id)}</span>}</label>) },
          { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 280 },
          { key: "lot", header: "Lot" },
          { key: "length_remaining", header: "Sisa", align: "right", mobile: "amount", render: (r) => `${q(r.length_remaining)} ${r.unit}` },
          { key: "warehouse_name", header: "Gudang" },
          { key: "epc_tail", header: "Kode tag", render: (r) => (r.epc_tail ? <span className="font-mono">…{r.epc_tail}</span> : null) },
          { key: "ket", header: "Keterangan", wrap: true, lebar: 230, mobileWrap: true, render: (r) => (r.blocked
            ? <span className="text-kn-warning-text" data-testid={`rfid-retag-blocked-${r.id}`}>{r.blocked.reason}</span> : r.kode_berubah ? "Kode produk berubah" : null) },
        ]} />
      {open && <PrintRfidDialog mode="retag" rollIds={selected} title="Ganti tag" defaultReason="print_issue"
        onClose={() => setOpen(false)}
        onCreated={(job) => {
          setMsg(`Cetakan ${job.job_number} dibuat, ${job.item_count} label menunggu printer. Cabut label lama, lalu tempel yang baru sesuai urutan.`);
          setSelected([]); load();
        }} />}
    </div>
  );
}
