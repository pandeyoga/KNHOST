/** CustomerColorsTab — sub-tab "Warna Pelanggan": warna milik pelanggan + warna produk eksklusif, dikelompokkan per pelanggan. */
import { useEffect, useMemo, useState } from "react";
import { FileDown } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import axios, { API } from "../../services/apiClient";
import { lifecycleMeta } from "../rnd/rndMeta";
import ColorUseRequestModal from "./ColorUseRequestModal";
import ColorUseRequestsPanel from "./ColorUseRequestsPanel";
import { blobError, downloadColorCard } from "./colorCard";

export default function CustomerColorsTab({ onOpenLinks, reloadKey, canApprove }) {
  const [groups, setGroups] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [customer, setCustomer] = useState("");
  const [asking, setAsking] = useState(null); // {color, ownerId, ownerName}
  const [notice, setNotice] = useState("");
  const [bump, setBump] = useState(0);

  const load = () => {
    setLoading(true);
    axios.get(`${API}/color-library/customer-colors`).then((r) => { setGroups(Array.isArray(r.data) ? r.data : []); setError(""); })
      .catch((e) => setError(e.response?.data?.detail || "Gagal memuat warna pelanggan.")).finally(() => setLoading(false));
  };
  useEffect(load, [reloadKey, bump]);

  const shown = useMemo(() => {
    const s = q.trim().toLowerCase();
    return groups.filter((g) => !customer || g.customer_id === customer).map((g) => ({
      ...g, colors: g.colors.filter((c) => !s || `${c.code} ${c.name} ${c.factory_name || ""} ${g.customer_name} ${c.products.map((p) => p.sku).join(" ")}`.toLowerCase().includes(s)),
    })).filter((g) => g.colors.length);
  }, [groups, q, customer]);
  const total = shown.reduce((n, g) => n + g.colors.length, 0);

  const saring = Boolean(q.trim() || customer);

  return (
    <div data-testid="customer-colors-tab">
      <ListToolbar testId="customer-color-bilah" count={loading ? null : <span data-testid="customer-color-count">{total} warna dari {shown.length} pelanggan</span>}>
        <SearchInput testId="customer-color-search" value={q} onChange={setQ} placeholder="Cari warna, pelanggan, atau SKU" />
        <KNSelect data-testid="customer-color-customer-filter" aria-label="Pelanggan" className="field sm:w-60" value={customer} onValueChange={setCustomer} searchable
          options={[{ value: "", label: "Semua pelanggan" }, ...groups.map((g) => ({ value: g.customer_id, label: g.customer_name }))]} />
      </ListToolbar>
      <div className="space-y-4">
        <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="customer-color-error" />
        {notice && <p className="notice-bar success" role="status" data-testid="customer-color-notice">{notice}</p>}
        <ColorUseRequestsPanel canApprove={canApprove} reloadKey={`${reloadKey}-${bump}`} onChanged={() => setBump((b) => b + 1)} />
        {loading && !groups.length ? <EmptyState kind="loading" what="warna pelanggan" testId="customer-color-loading" />
          : shown.length === 0 ? (error ? null : <EmptyState kind={saring ? "filtered" : "empty"} what="warna pelanggan" onReset={() => { setQ(""); setCustomer(""); }} testId="customer-color-empty"
            text={saring ? undefined : "Warna muncul di sini saat ditandai milik pelanggan atau dipakai produk eksklusif."} />)
            : shown.map((g) => <CustomerGroup key={g.customer_id} group={g} onOpenLinks={onOpenLinks} onError={setError}
              onAsk={(color) => setAsking({ color, ownerId: g.customer_id, ownerName: g.customer_name })} />)}
      </div>
      {asking && <ColorUseRequestModal {...asking} onClose={() => setAsking(null)}
        onDone={(msg) => { setAsking(null); setNotice(msg); setBump((b) => b + 1); }} />}
    </div>
  );
}

function CustomerGroup({ group, onOpenLinks, onAsk, onError }) {
  const [busy, setBusy] = useState(false);
  const [buka, setBuka] = useState("");
  const download = async () => {
    setBusy(true);
    try { await downloadColorCard(group.customer_id, group.customer_name); } catch (e) { onError(await blobError(e, "Gagal membuat kartu warna.")); }
    setBusy(false);
  };
  const c = group.colors.find((x) => x.id === buka);
  return (
    <section data-testid={`customer-color-group-${group.customer_id}`}>
      <header className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="mr-auto text-fs-16 font-semibold">{group.customer_name} <span className="text-fs-14 font-normal text-kn-text-2">{group.colors.length} warna</span></h3>
        <Button kecil icon={FileDown} sibuk={busy} testId={`customer-color-card-pdf-${group.customer_id}`} onClick={download}>Kartu warna PDF</Button>
      </header>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
        {group.colors.map((w) => (
          <button key={w.id} type="button" data-testid={`customer-color-card-${group.customer_id}-${w.id}`} onClick={() => setBuka(w.id)}
            className="kn-row-button block w-full overflow-hidden rounded-lg border border-kn-divider bg-white text-left hover:border-kn-action">
            <span className="block h-16 w-full" style={{ backgroundColor: w.hex }} aria-hidden="true" />
            <span className="block p-3">
              <span className="block truncate text-fs-14 font-semibold">{w.code}</span>
              <span className="block truncate text-fs-14 text-kn-text-2">{w.name}</span>
              <span className="block text-fs-12 text-kn-text-2">{w.owned ? "Milik pelanggan" : `${w.products.length} produk eksklusif`}{w.pending_requests_count ? `, ${w.pending_requests_count} izin menunggu` : ""}</span>
            </span>
          </button>
        ))}
      </div>
      <DetailPopup open={!!c} onClose={() => setBuka("")} testId="customer-color-detail" maxWidth="max-w-xl" title={c ? `${c.code} ${c.name}` : ""} subtitle={group.customer_name}
        badges={c?.owned ? <StatusBadge tone="warning" label="Terkunci" testId={`customer-color-locked-${c.id}`} /> : null} footer={c && (
          <>
            <Button testId={`customer-color-links-${group.customer_id}-${c.id}`} onClick={() => onOpenLinks(c.id, "")}>Pemasok dan produk</Button>
            {c.owned && <Button jenis="utama" testId={`customer-color-ask-${c.id}`} onClick={() => { setBuka(""); onAsk(c); }}>Minta izin pakai{c.pending_requests_count ? ` (${c.pending_requests_count} menunggu)` : ""}</Button>}
          </>
        )}>
        {c && <RincianWarnaPelanggan c={c} />}
      </DetailPopup>
    </section>
  );
}

function RincianWarnaPelanggan({ c }) {
  return (
    <div className="space-y-3 text-fs-14">
      <div className="h-24 w-full rounded-lg border border-kn-divider" style={{ backgroundColor: c.hex }} />
      <p>Hex {c.hex}{c.factory_name ? `, nama di pabrik ${c.factory_name}` : ""}</p>
      {c.owned && <p data-testid={`customer-color-owned-${c.id}`}>Milik pelanggan ini. Produk umum atau pelanggan lain butuh izin untuk memakainya.</p>}
      {c.exclusive_source?.kind === "auto" && (
        <p data-testid={`customer-color-auto-${c.id}`}>Ditandai otomatis saat labdip {c.exclusive_source.sample_number || ""} disetujui{c.exclusive_source.special_order_number ? `, pesanan khusus ${c.exclusive_source.special_order_number}` : ""}.</p>
      )}
      {c.general_products_count > 0 && <p data-testid={`customer-color-shared-${c.id}`}>Juga dipakai {c.general_products_count} produk umum, jadi tetap tampil di Warna internal.</p>}
      {c.owned && (c.grants || []).length > 0 && (
        <p data-testid={`customer-color-grants-${c.id}`}>Diizinkan untuk {c.grants.map((g) => g.target_customer_name || "produk umum").join(", ")}</p>
      )}
      {c.products.length > 0 && (
        <div>
          <p className="field-label">Produk eksklusif ({c.products.length})</p>
          {c.products.map((p) => (
            <div key={p.id} className="border-b border-kn-divider py-2 last:border-0" data-testid={`customer-color-product-${p.id}`}>
              <b>{p.sku}</b> <span className="text-kn-text-2">{lifecycleMeta(p.lifecycle).label}{p.special_order_number ? `, ${p.special_order_number}` : ""}</span>
              {(p.supplier_colors || []).map((s) => <span key={s.supplier_name} className="block text-fs-12 text-kn-text-2">{s.supplier_name}: {s.supplier_color_name} {s.supplier_color_code}</span>)}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
