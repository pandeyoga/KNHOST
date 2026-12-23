/**
 * KODE Task 8 (pengendali 22 Des — pemilik mencetak ulang 48 roll LILYSA sesudah deploy, SEBELUM ganti kode) — panel
 * "Ganti tag (EPC baru)": cari roll yang PUNYA tag RFID hidup (`GET /rfid/retag-candidates`; cakupan PT & lokasi tugas
 * dijaga server), saring artikel · produk · lot · gudang, pilih banyak ("Pilih semua hasil"), lalu dialog konfirmasi gaya
 * Paket A (`PrintRfidDialog mode="retag"`: jumlah label, printer tujuan & statusnya, pratinjau label pertama, catatan "EPC
 * baru ditulis ke chip, label lama dicabut") → `POST /rfid/rolls/replace-tag` = SATU job (satu tugas "Cek label cetak" di
 * C5). Izin `wms.approve` (sama dengan Ganti tag per roll). Urutan pilihan = urutan cetak.
 */
import { useEffect, useMemo, useState } from "react";
import { Search, Tag } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { canCurrent } from "../../config/roles";
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import FilterSelect from "../../components/FilterSelect";
import PrintRfidDialog from "./PrintRfidDialog";
import { EmptyBox, Pill, SectionCard, q } from "./rfidShared";
import { selectionSummary, toggleAll } from "./printCandidateList";

export const NO_RETAG_FILTER = { artikel: "", product: "", lot: "", warehouse: "" };
const KEYS = {
  artikel: [(r) => r.template_id || r.template_name || "", (r) => r.template_name || "Tanpa artikel"],
  product: [(r) => r.product_id || "", (r) => `${r.product_name || "—"}${r.sku ? ` · ${r.sku}` : ""}`],
  lot: [(r) => r.lot || "", (r) => r.lot || "Tanpa lot"],
  warehouse: [(r) => r.warehouse_id || "", (r) => r.warehouse_name || r.warehouse_id || "—"],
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
  }, [whId, canRetag]);   // muat ulang hanya saat gudang / izin berubah (bukan tiap ketik pencarian)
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
    <div className="space-y-3" data-testid="rfid-retag-panel">
      {msg && <div data-testid="rfid-retag-msg" className="rounded-lg bg-[#E7F7EC] px-3 py-2 text-[12px] font-semibold text-[#1B7E3B]">{msg}</div>}
      <SectionCard testId="rfid-retag-card" title={`Ganti Tag (EPC baru) — roll bertag RFID (${rows.length})`} right={
        <div className="flex gap-1.5">
          <button type="button" data-testid="rfid-retag-selectall" className="secondary-button text-[11px]" disabled={!pickable.length}
            onClick={() => setSelected((s) => toggleAll(s, pickable))}>
            {allSel ? "Batal pilih semua" : `Pilih semua hasil (${pickable.length})`}</button>
          <button type="button" data-testid="rfid-retag-open" disabled={!selected.length} onClick={() => { setMsg(""); setOpen(true); }}
            className="flex items-center gap-1 rounded-lg bg-[#0058CC] px-3 py-1.5 text-[12px] font-semibold text-white disabled:opacity-40"
            title="Satu job untuk semua roll terpilih: tag baru ditulis ke chip, tag lama berlaku sampai label barunya tercetak">
            <Tag size={13} /> Ganti tag (EPC baru) ({selected.length})</button>
        </div>}>
        <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="rfid-retag-hint">
          Untuk mencetak ulang label RFID roll yang sudah bertag (mis. tata letak label berubah): EPC BARU ditulis ke chip,
          tag lama tetap berlaku sampai label barunya tercetak — tempel label baru sesuai urutan, lalu cabut label lama. Semua roll terpilih
          masuk SATU job (satu tugas cek di C5).</p>
        <form onSubmit={cari} className="mb-2 flex flex-wrap items-center gap-1.5" data-testid="rfid-retag-search-form">
          <SearchInput value={term} onChange={setTerm} testId="rfid-retag-search" className="min-w-[220px] flex-1"
            placeholder="Cari artikel / produk / SKU / lot / nomor roll (mis. LILYSA)" />
          <button type="submit" className="secondary-button text-[11px]" data-testid="rfid-retag-search-btn">
            <span className="flex items-center gap-1"><Search size={12} /> Cari</span></button>
        </form>
        {rows.length > 0 && (
          <ListToolbar testId="rfid-retag-toolbar" count={filtering ? `${shown.length} dari ${rows.length} roll` : `${rows.length} roll`}>
            <FilterSelect testId="rfid-retag-f-artikel" ariaLabel="Saring artikel" clearable allLabel="Semua artikel"
              value={filter.artikel} onChange={setF("artikel")} options={opts.artikel} />
            <FilterSelect testId="rfid-retag-f-product" ariaLabel="Saring produk" clearable allLabel="Semua produk"
              value={filter.product} onChange={setF("product")} options={opts.product} />
            <FilterSelect testId="rfid-retag-f-lot" ariaLabel="Saring lot" clearable allLabel="Semua lot"
              value={filter.lot} onChange={setF("lot")} options={opts.lot} />
            <FilterSelect testId="rfid-retag-f-warehouse" ariaLabel="Saring gudang" clearable allLabel="Semua gudang"
              value={filter.warehouse} onChange={setF("warehouse")} options={opts.warehouse} />
          </ListToolbar>)}
        <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="rfid-retag-summary">{selectionSummary(selected, rows)}
          {selected.length > 0 && <button type="button" className="link-button ml-2" data-testid="rfid-retag-clear"
            onClick={() => setSelected([])}>Kosongkan pilihan</button>}</p>
        {meta?.truncated && (
          <p className="mb-2 text-[11px] text-[#8C4A00]" data-testid="rfid-retag-truncated">
            Hasil dibatasi {meta.limit} roll pertama — persempit pencarian (mis. nama artikel atau lot).</p>)}
        {st.error ? <EmptyBox icon={Tag} error={st.error} onRetry={() => load()} what="roll bertag" />
          : rows.length === 0 ? <EmptyBox icon={Tag} loading={st.loading} what="roll bertag" text="Tidak ada roll bertag RFID yang cocok." />
            : (
              <div className="max-h-96 space-y-1 overflow-y-auto">
                {shown.map((r) => (
                  <label key={r.id} data-testid={`rfid-retag-row-${r.id}`}
                    className={`flex items-center gap-2 rounded-lg px-2 py-1.5 ${r.blocked ? "bg-[#F7F7F9] opacity-70" : "cursor-pointer bg-[#FAFAFB] hover:bg-[#F0F4FA]"}`}>
                    <input type="checkbox" checked={selPos.has(r.id)} disabled={!!r.blocked} onChange={() => toggle(r.id)} />
                    <span className="min-w-0 flex-1">
                      <span className="block text-[12px] font-semibold">{r.roll_no} · {r.sku || "—"}
                        {r.kode_berubah && <span className="ml-1 rounded bg-[#E8F0FE] px-1 text-[9.5px] font-bold text-[#0B4BA8]">kode berubah</span>}
                        {selPos.has(r.id) && <span className="ml-1 text-[10px] font-normal text-[#0058CC]">#{selPos.get(r.id)}</span>}</span>
                      <span className="block truncate text-[11px] text-[#6B6B73]">{r.product_name}{r.template_name ? ` · ${r.template_name}` : ""} — {q(r.length_remaining)} {r.unit} · Lot {r.lot || "—"} · {r.warehouse_name || "—"} · Tag …{r.epc_tail}</span>
                    </span>
                    {r.blocked && <Pill color="orange" testId={`rfid-retag-blocked-${r.id}`}>{r.blocked.reason}</Pill>}
                  </label>))}
                {shown.length === 0 && (
                  <div data-testid="rfid-retag-filter-empty" className="rounded-lg bg-[#FAFAFB] px-3 py-4 text-center text-fs-12 text-kn-text-2">
                    Tidak ada roll yang cocok dengan saringan.{" "}
                    <button type="button" className="link-button" onClick={() => setFilter(NO_RETAG_FILTER)}>Hapus saringan</button></div>)}
              </div>)}
      </SectionCard>
      {open && <PrintRfidDialog mode="retag" rollIds={selected} title="Ganti tag (EPC baru)" defaultReason="print_issue"
        onClose={() => setOpen(false)}
        onCreated={(job) => {
          setMsg(`Job ${job.job_number} dibuat — ${job.item_count} label EPC baru menunggu printer. Cabut label lama, tempel label baru sesuai urutan.`);
          setSelected([]); load();
        }} />}
    </div>
  );
}
