/**
 * Stok per rak: baris dan nomor rak dari saldo roll; tingkat dan kotaknya hanya di rak yang memang dibagi. Angka induk = jumlah anaknya, dipisah per
 * satuan. Mencari kode atau memilih keadaan rak (kosong, penuh) mengganti pohonnya dengan daftar raknya.
 */
import { useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import FilterSelect from "../../../components/FilterSelect";
import HelpTip from "../../../components/HelpTip";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import axios, { API } from "../../../services/apiClient";
import { formatQty } from "../../../utils/formatters";
import { entityShortFromCtx } from "../../../utils/entityLabel";
import BinOccupancyGrid, { KEADAAN } from "./BinOccupancyGrid";
import { namaTingkat, q } from "./locUtils";
import SaringanPt from "../../../components/SaringanPt";
import { useEntityScope } from "../../../context/EntityScopeContext";

const KIND = { zone: "Baris", lemari: "Rak", rak: "Tingkat", bin: "Kotak" };
const NAMA = { orphan: "Alamat tak terdaftar", unassigned: "Belum punya rak" };
const COLS = [["available", "Tersedia"], ["reserved", "Dipesan"], ["qc_hold", "Ditahan"], ["wip", "Diproses"], ["in_transit", "Di jalan"], ["total", "Total"]];

/** Satu angka per satuan, satu baris per satuan. */
function Units({ byUnit, field }) {
  const units = Object.entries(byUnit || {}).filter(([, v]) => v[field]);
  return units.length ? units.map(([u, v]) => <span key={u} className="block whitespace-nowrap">{q(v[field])} {u}</span>) : null;
}
const kolomAngka = COLS.map(([key, header]) => ({ key, header, align: "right", mobile: key === "total" ? "amount" : "field",
  render: (n) => <Units byUnit={n.by_unit} field={key} /> }));

const alamat = (n) => (n.kind === "bin" ? 1 : (n.children || []).reduce((t, x) => t + alamat(x), 0));
/** Pohon menjadi baris; anak hanya ikut bila induknya terbuka. */
function baris(node, depth, terbuka, out = []) {
  const kids = node.kind === "lemari" && alamat(node) <= 1 ? [] : node.children || [];   // rak tanpa tingkat = satu alamat
  const buka = kids.length > 0 && terbuka(node, depth);
  out.push({ ...node, depth, kids: kids.length, buka });
  if (buka) kids.forEach((c) => baris(c, depth + 1, terbuka, out));
  return out;
}

export default function StockTreePanel({ whId, ownerOptions = [], owner: pt = "", bins = [], milikPt, namaPt, segar = 0 }) {
  const { menuGudang } = useEntityScope() || {};
  const [owner, setOwner] = useState(pt);
  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  const [cari, setCari] = useState("");
  const [isi, setIsi] = useState("");     // keadaan rak: "" | terisi | kosong | penuh
  const [ubah, setUbah] = useState({});   // id → dibuka/ditutup oleh pengguna; bawaan: gudang terbuka
  useEffect(() => { setOwner(pt); }, [pt]);
  const load = (diam) => {
    if (!whId) return;
    if (diam !== true) setData(null);
    setErr(null);
    axios.get(`${API}/warehouses/${whId}/stock-tree`, { params: { owner } }).then((r) => setData(r.data)).catch(setErr);
  };
  useEffect(() => { load(); }, [whId, owner]); // eslint-disable-line
  useEffect(() => { if (segar > 1) load(true); }, [segar]); // eslint-disable-line
  const t = cari.trim().toLowerCase();
  const rak = useMemo(() => (t || isi ? bins.filter((b) => (!isi || KEADAAN[isi](b)) && (!t || `${b.code} ${b.path}`.toLowerCase().includes(t))) : null), [bins, t, isi]);
  const batas = useMemo(() => {   // per alamat, dan per rak bila raknya hanya satu alamat
    const n = {};
    bins.forEach((b) => { n[b.rack_id] = (n[b.rack_id] || 0) + 1; });
    return Object.fromEntries(bins.filter((b) => b.capacity_rolls).flatMap((b) => [[b.bin_id, b.capacity_rolls], ...(n[b.rack_id] === 1 ? [[b.rack_id, b.capacity_rolls]] : [])]));
  }, [bins]);
  const banyak = (k) => bins.filter(KEADAAN[k]).length;
  const rows = useMemo(() => (data?.tree ? baris(data.tree, 0, (n, d) => ubah[n.id] ?? d < 1) : []), [data, ubah]);
  const owners = data?.tree?.by_owner || [];
  return (
    <div className="space-y-2" data-testid="stock-tree-panel">
      <ListToolbar testId="stock-tree-bar" count={rak ? `${formatQty(rak.length)} rak` : ""}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari kode atau alamat rak" testId="lp-bin-search" />
        <FilterSelect value={isi} onChange={setIsi} ariaLabel="Keadaan rak" testId="lp-bin-filter" options={[
          { key: "", label: "Semua rak" }, { key: "terisi", label: "Terisi", count: banyak("terisi") },
          { key: "kosong", label: "Kosong", count: banyak("kosong") }, { key: "penuh", label: "Penuh", count: banyak("penuh") }]} />
        {menuGudang ? <SaringanPt testId="stock-tree-owner" /> : (
          <FilterSelect value={owner} onChange={setOwner} ariaLabel="PT pemilik" testId="stock-tree-owner"
            options={[{ key: "", label: "Semua PT" }, ...ownerOptions.map((o) => ({ key: o.value, label: o.label }))]} />
        )}
        <HelpTip testId="stock-tree-help" text="Dihitung dari saldo roll. Angka baris dan rak adalah jumlah isinya. Kain yang ditahan pemeriksaan tidak dihitung tersedia. Ketuk nama untuk membuka isinya." />
      </ListToolbar>
      {rak ? <BinOccupancyGrid bins={rak} milikPt={milikPt} namaPt={namaPt} onReset={() => { setCari(""); setIsi(""); }} />
        : <ResponsiveTable halaman={false} testId="stock-tree" rows={rows} rowTestId={(n) => `st-node-${n.id}`} what="stok per rak" loading={!data && !err} error={err} onRetry={load}
        cardFields={6} columns={[
          { key: "name", header: "Alamat", mobile: "title", lebar: 340, render: (n) => (
            <span className="inline-flex items-center gap-1" style={{ paddingLeft: n.depth * 16 }} title={n.address || undefined}>
              {n.kids > 0 ? (
                <button type="button" className="inline-flex items-center gap-1 text-left font-semibold" data-testid={`st-toggle-${n.id}`}
                  aria-expanded={n.buka} onClick={() => setUbah((u) => ({ ...u, [n.id]: !n.buka }))}>
                  {n.buka ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                  {n.kind === "rak" ? namaTingkat(n.name) : n.name}
                </button>
              ) : <span className={n.depth ? "pl-[18px]" : "font-semibold"}>{NAMA[n.kind] || n.name}</span>}
            </span>
          ) },
          { key: "kind", header: "Jenis", mobile: "badge", render: (n) => <span className="text-kn-text-2">{KIND[n.kind] || ""}</span> },
          { key: "rolls", header: "Roll", align: "right", mobile: "subtitle", render: (n) => <span data-testid={`st-rolls-${n.id}`}>{formatQty(n.rolls)}{!owner && batas[n.id] ? ` dari ${formatQty(batas[n.id])}` : ""} roll</span> },
          ...kolomAngka,
        ]} />}
      {!rak && owners.length > 1 && (
        <div data-testid="stock-tree-owners">
          <h3 className="mb-1 mt-4 text-fs-14 font-bold">Per PT pemilik</h3>
          <ResponsiveTable testId="stock-tree-pt" rows={owners} rowKey={(o) => o.owner_entity_id || "none"} rowTestId={(o) => `stock-tree-owner-${o.owner_entity_id || "none"}`}
            cardFields={6} columns={[
              { key: "pt", header: "PT", mobile: "title", render: (o) => ownerOptions.find((x) => x.value === o.owner_entity_id)?.label || entityShortFromCtx(o.owner_entity_id, "Tanpa PT") },
              { key: "rolls", header: "Roll", align: "right", mobile: "subtitle", render: (o) => `${formatQty(o.rolls)} roll` },
              ...kolomAngka,
            ]} />
        </div>
      )}
    </div>
  );
}
