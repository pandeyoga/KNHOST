/**
 * RollGroupView — FIX-5 (B4 §3.8 "penampil ribuan roll", pertanyaan pemilik 9 Nov: "roll bisa sangat banyak — ada
 * cara lebih mudah melihatnya?"). Roll dikelompokkan DI SERVER (`/inventory/roll-groups`):
 *   Produk  ›  Lot  ›  Lokasi (gudang · alamat bin)  ›  Roll (berhalaman, 50 per muat)
 * Semua tingkat tertutup bawaan; tiap kelompok menyebut jumlah roll, total panjang, min–maks panjang, jumlah
 * lot/lokasi dan jumlah roll per STATUS roll (bukan angka "Tersedia" — itu tetap satu layanan angka stok, FIX-2).
 * Saringan = saringan tab Roll yang sama (PT, lokasi kerja, gudang, lini, status cek, kata cari).
 */
import { useCallback, useEffect, useState } from "react";
import { ChevronRight, ChevronDown, Package, Layers, MapPin } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty, RollStatusBadge, rollStatusLabel, MakloonLockBadge } from "./inventoryConstants";
import ErrorNotice from "../../../components/ErrorNotice";
import Button from "../../../components/Button";
import ResponsiveTable from "../../../components/ResponsiveTable";
import EmptyState from "../../../components/EmptyState";

const PAGE = 50;
const fmtLen = (v, unit) => `${formatQty(v)} ${unit === "campuran" ? "(satuan campuran)" : unit || ""}`.trim();

function StatusSummary({ counts }) {
  const parts = Object.entries(counts || {}).sort((a, b) => b[1] - a[1]);
  if (!parts.length) return null;
  return (
    <span className="text-fs-12 text-kn-text-2">
      {parts.slice(0, 4).map(([st, n]) => `${rollStatusLabel(st)} ${formatQty(n)}`).join(", ")}
      {parts.length > 4 ? `, +${parts.length - 4} status lain` : ""}
    </span>
  );
}

function useGroups(params, enabled) {
  const [state, setState] = useState({ rows: [], total: 0, page: 1, loading: false, error: "", meta: {} });
  const load = useCallback(async (page = 1, append = false) => {
    setState((s) => ({ ...s, loading: true, error: "" }));
    try {
      const { data } = await axios.get(`${API}/inventory/roll-groups`, { params: { ...params, page, page_size: PAGE } });
      setState((s) => ({ rows: append ? [...s.rows, ...data.groups] : data.groups, total: data.total, page,
        loading: false, error: "", meta: { roll_total: data.roll_total, length_total: data.length_total, scope: data.scope } }));
    } catch (e) {
      setState((s) => ({ ...s, loading: false, error: apiErrorText(e, "Gagal memuat kelompok roll") }));
    }
  }, [JSON.stringify(params)]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (enabled) load(1); }, [enabled, load]);
  return { ...state, more: () => load(state.page + 1, true), reload: () => load(1) };
}

function MoreButton({ shown, total, loading, onClick, testId }) {
  if (shown >= total) return null;
  return (
    <Button kecil className="mt-1" testId={testId} sibuk={loading} onClick={onClick}>
      {`Tampilkan ${formatQty(Math.min(PAGE, total - shown))} lagi (${formatQty(shown)} dari ${formatQty(total)})`}
    </Button>
  );
}

function RollRows({ base, product, lot, loc }) {
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const load = async (p) => {
    setLoading(true); setError("");
    try {
      const params = { ...base, product_id: product, lot: lot || "__none__", warehouse_id: loc.warehouse_id,
        bin_id: loc.bin_id || "", scope: "physical", page: p, page_size: PAGE };
      delete params.location_view;
      const { data } = await axios.get(`${API}/inventory/rolls`, { params });
      setRows((prev) => (p === 1 ? data.items : [...prev, ...data.items]));
      setTotal(data.total); setPage(p);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat roll")); } finally { setLoading(false); }
  };
  useEffect(() => { load(1); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="mb-2 ml-6 mt-1 max-sm:ml-0" data-testid={`rg-rolls-${loc.warehouse_id}-${loc.bin_id || "none"}`}>
      <ResponsiveTable halaman={false} testId={`rg-tabel-${loc.warehouse_id}-${loc.bin_id || "none"}`} rows={rows} rowTestId={(r) => `rg-roll-${r.id}`} what="roll"
        loading={loading && !rows.length} error={error} onRetry={() => load(1)} empty="Tidak ada roll di tempat ini."
        columns={[
          { key: "roll_no", header: "Nomor roll", mobile: "title", render: (r) => <b>{r.roll_no}</b> },
          { key: "length_remaining", header: "Panjang", align: "right", mobile: "amount", render: (r) => `${formatQty(r.length_remaining)} ${r.unit}` },
          { key: "grade", header: "Grade" },
          { key: "dye_lot", header: "Dye lot", mobile: "subtitle" },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <><RollStatusBadge status={r.status} /> <MakloonLockBadge roll={r} /></> },
        ]}
        footer={<MoreButton shown={rows.length} total={total} loading={loading} onClick={() => load(page + 1)}
          testId={`rg-rolls-more-${loc.warehouse_id}-${loc.bin_id || "none"}`} />} />
    </div>
  );
}

function LocationRows({ base, product, lot }) {
  const g = useGroups({ ...base, level: "location", product_id: product, lot: lot ?? "" }, true);
  const [open, setOpen] = useState({});
  return (
    <div className="ml-6 border-l border-kn-divider pl-3 max-sm:ml-2 max-sm:pl-2" data-testid={`rg-locations-${product}-${lot || "none"}`}>
      {g.error && <ErrorNotice message={g.error} onRetry={g.reload} />}
      {g.rows.map((loc) => {
        const k = `${loc.warehouse_id}|${loc.bin_id}`;
        return (
          <div key={k}>
            <button type="button" onClick={() => setOpen((o) => ({ ...o, [k]: !o[k] }))}
              data-testid={`rg-loc-${loc.warehouse_id}-${loc.bin_id || "none"}`}
              className="ghost-button w-full flex-wrap justify-start gap-x-3 gap-y-0.5 text-left text-kn-text">
              {open[k] ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
              <MapPin size={13} className="text-kn-text-2" />
              <span className="text-fs-13 font-semibold">{loc.warehouse_name || "Gudang tanpa nama"}</span>
              <span className="text-fs-12 text-kn-text">{loc.bin_id ? `Rak ${loc.bin_code || "tanpa kode"}` : "Belum ditempatkan di rak"}</span>
              <span className="text-fs-12 tabular-nums">{formatQty(loc.roll_count)} roll, {fmtLen(loc.total_length, loc.unit)}</span>
              <StatusSummary counts={loc.status_counts} />
            </button>
            {open[k] && <RollRows base={base} product={product} lot={lot} loc={loc} />}
          </div>
        );
      })}
      {g.loading && !g.rows.length && <p className="py-1 text-fs-12 text-kn-text-2">Memuat lokasi…</p>}
      <MoreButton shown={g.rows.length} total={g.total} loading={g.loading} onClick={g.more}
        testId={`rg-locations-more-${product}-${lot || "none"}`} />
    </div>
  );
}

function LotRows({ base, product }) {
  const g = useGroups({ ...base, level: "lot", product_id: product }, true);
  const [open, setOpen] = useState({});
  return (
    <div className="ml-6 border-l border-kn-divider pl-3 max-sm:ml-2 max-sm:pl-2" data-testid={`rg-lots-${product}`}>
      {g.error && <ErrorNotice message={g.error} onRetry={g.reload} />}
      {g.rows.map((lt) => {
        const k = lt.lot || "";
        return (
          <div key={k || "__none__"}>
            <button type="button" onClick={() => setOpen((o) => ({ ...o, [k]: !o[k] }))}
              data-testid={`rg-lot-${product}-${k || "none"}`}
              className="ghost-button w-full flex-wrap justify-start gap-x-3 gap-y-0.5 text-left text-kn-text">
              {open[k] ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
              <Layers size={13} className="text-kn-text-2" />
              <span className="text-fs-13 font-semibold">Lot {lt.lot || "(tanpa lot)"}</span>
              <span className="text-fs-12 tabular-nums">{formatQty(lt.roll_count)} roll, {fmtLen(lt.total_length, lt.unit)}</span>
              <span className="text-fs-12 text-kn-text-2 tabular-nums">panjang {formatQty(lt.min_length)}–{formatQty(lt.max_length)}</span>
              <span className="text-fs-12 text-kn-text-2">{formatQty(lt.location_count || 0)} lokasi{lt.grades?.length ? `, grade ${lt.grades.join("/")}` : ""}</span>
              <StatusSummary counts={lt.status_counts} />
            </button>
            {open[k] && <LocationRows base={base} product={product} lot={k} />}
          </div>
        );
      })}
      {g.loading && !g.rows.length && <p className="py-1 text-fs-12 text-kn-text-2">Memuat lot…</p>}
      <MoreButton shown={g.rows.length} total={g.total} loading={g.loading} onClick={g.more} testId={`rg-lots-more-${product}`} />
    </div>
  );
}

export default function RollGroupView({ params, search }) {
  const base = { ...params, ...(search ? { q: search } : {}) };
  const g = useGroups({ ...base, level: "product" }, true);
  const [open, setOpen] = useState({});
  return (
    <div data-testid="roll-group-view">
      <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="rg-summary">
        {g.loading && !g.rows.length ? "Memuat kelompok roll…" : (
          <>Stok fisik di gudang: <b>{formatQty(g.meta.roll_total || 0)} roll</b> dalam <b>{formatQty(g.total)} barang</b>.
            {" "}Buka barang, lalu lot, lalu lokasinya untuk melihat rollnya.</>
        )}
      </p>
      {g.error && <ErrorNotice message={g.error} onRetry={g.reload} testId="rg-error" />}
      {!g.loading && !g.error && g.rows.length === 0 && (
        <EmptyState compact kind="filtered" testId="rg-empty" title="Tidak ada roll fisik untuk saringan ini." text="" />
      )}
      <div className="divide-y divide-kn-divider">
        {g.rows.map((p) => (
          <div key={p.product_id}>
            <button type="button" onClick={() => setOpen((o) => ({ ...o, [p.product_id]: !o[p.product_id] }))}
              data-testid={`rg-product-${p.product_id}`}
              className="ghost-button w-full flex-wrap justify-start gap-x-3 gap-y-0.5 text-left text-kn-text">
              {open[p.product_id] ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
              <Package size={14} className="text-kn-action" />
              <span className="text-fs-13 font-semibold">{p.product_name || p.sku || "Barang tanpa nama"}</span>
              <span className="text-fs-12 text-kn-text-2">{p.sku}</span>
              <span className="text-fs-13 tabular-nums font-semibold">{formatQty(p.roll_count)} roll</span>
              <span className="text-fs-12 tabular-nums">{fmtLen(p.total_length, p.unit)}</span>
              <span className="text-fs-12 text-kn-text-2">{formatQty(p.lot_count)} lot, {formatQty(p.warehouse_count)} gudang</span>
              <StatusSummary counts={p.status_counts} />
            </button>
            {open[p.product_id] && <LotRows base={base} product={p.product_id} />}
          </div>
        ))}
      </div>
      <MoreButton shown={g.rows.length} total={g.total} loading={g.loading} onClick={g.more} testId="rg-products-more" />
    </div>
  );
}
