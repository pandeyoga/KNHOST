/**
 * CostingView (EPIC3A) — Margin & HPP (WAC) per produk.
 * Akses admin/manager (sales dicabut dari HPP). Sumber: GET /api/costing/wac.
 *
 * Fase 3 · P4 (D-11) — layar ini kini juga PANEL tab "Margin katalog (HPP/WAC)" di Profitabilitas & Margin
 * (`ProfitabilityView`, layar utama margin). Tautan "Profitabilitas per pelanggan/sales →" dihapus (sudah satu layar);
 * `costing` menjadi alias `profitability` {tab:"katalog"} saat P8 mengaktifkan menu.
 *
 * G7-L5 — kartu "Margin rendah" dan "Tanpa biaya" = saringan cepat, jadi barang bermasalah langsung terlihat; pilihan
 * yang sama ada di bilah daftar bersama kategori.
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, CircleSlash, Layers, RefreshCw, TrendingUp } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { HelpTip, ListToolbar, MetricRow, SearchInput } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import usePagedRows from "@/hooks/usePagedRows";
import { angkaRp } from "../finance/ReportTable";
import { formatPct, formatQty } from "../../utils/formatters";

// UAT 24 Okt (audit UI tahap 2) — G1-52/G1-14: warna peringatan hanya di bawah ambang "Margin Rendah" (<15%, sama
// dengan KPI); dulu 15–29% oranye seolah bermasalah. Persen id-ID ("28%", "12,5%").
const LOW_MARGIN_PCT = 15;

const SOURCE_LABEL = {
  roll: "Biaya roll", roll_partial: "Biaya roll (sebagian)", harga_pokok: "Harga pokok diisi manual", none: "Belum ada biaya",
};
// Barang bermasalah: penyaring yang sama dipakai kartu angka dan pilihan di bilah daftar.
const MASALAH = {
  rendah: (r) => r.margin_pct != null && r.margin_pct < LOW_MARGIN_PCT,
  tanpa: (r) => r.source === "none",
};

export default function CostingView({ selectedEntity }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [masalah, setMasalah] = useState("");
  const [kategori, setKategori] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const res = await axios.get(`${API}/costing/wac`, { params });
      setRows(Array.isArray(res.data) ? res.data : []);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data costing (WAC)."));
    } finally {
      setLoading(false);
    }
  }, [selectedEntity]);

  useEffect(() => { load(); }, [load]);

  const kategoris = useMemo(() => [...new Set(rows.map((r) => r.category).filter(Boolean))].sort(), [rows]);
  const view = useMemo(() => {
    const term = q.trim().toLowerCase();
    return rows.filter((r) => (!term || `${r.name} ${r.sku} ${r.category}`.toLowerCase().includes(term))
      && (!kategori || r.category === kategori) && (!masalah || MASALAH[masalah](r)));
  }, [rows, q, kategori, masalah]);
  const { pageRows, pager } = usePagedRows(view, { pageSize: 25, testId: "costing-pager" });
  const disaring = Boolean(q || kategori || masalah);

  const summary = useMemo(() => {
    const withMargin = rows.filter((r) => r.margin_pct != null);
    const avg = withMargin.length
      ? Math.round(withMargin.reduce((s, r) => s + r.margin_pct, 0) / withMargin.length)
      : null;
    return {
      products: rows.length,
      avgMargin: avg,
      lowMargin: rows.filter(MASALAH.rendah).length,
      noCost: rows.filter(MASALAH.tanpa).length,
    };
  }, [rows]);

  const pilih = (k) => setMasalah((m) => (m === k ? "" : k));
  return (
    <div data-testid="costing-view">
      <div className="mb-3"><MetricRow testId="costing-kpi" items={[
        { label: "Semua produk", value: summary.products, icon: Layers, onClick: () => setMasalah(""), active: !masalah },
        { label: "Rata-rata margin", value: summary.avgMargin != null ? formatPct(summary.avgMargin, 1, { trim: true }) : "—", icon: TrendingUp },
        { label: `Margin rendah (di bawah ${LOW_MARGIN_PCT}%)`, value: summary.lowMargin, icon: AlertTriangle, tone: "var(--kn-danger-text)", onClick: () => pilih("rendah"), active: masalah === "rendah" },
        { label: "Belum ada biaya", value: summary.noCost, icon: CircleSlash, tone: "var(--kn-warning-text)", onClick: () => pilih("tanpa"), active: masalah === "tanpa" },
      ]} /></div>
      <ListToolbar testId="costing-toolbar" count={loading ? null : `${view.length} produk`}
        actions={<IconButton icon={RefreshCw} label="Muat ulang" testId="costing-refresh" onClick={load} />}>
        <SearchInput testId="costing-search" placeholder="Cari nama, SKU, atau kategori" value={q} onChange={setQ} />
        <FilterSelect testId="costing-masalah" ariaLabel="Keadaan margin" value={masalah} onChange={(v) => setMasalah(v || "")} options={[
          { key: "", label: "Semua produk" }, { key: "rendah", label: "Margin rendah", count: summary.lowMargin }, { key: "tanpa", label: "Belum ada biaya", count: summary.noCost }]} />
        {kategoris.length > 1 && <FilterSelect testId="costing-kategori" ariaLabel="Kategori" value={kategori} onChange={(v) => setKategori(v || "")}
          options={[{ key: "", label: "Semua kategori" }, ...kategoris.map((k) => ({ key: k, label: k }))]} />}
        <HelpTip label="Margin katalog" text="HPP rata-rata = rata-rata tertimbang biaya roll (termasuk biaya masuk) per satuan, bobot panjang sisa. Margin = harga jual katalog dikurangi HPP rata-rata, belum memperhitungkan diskon atau harga khusus pelanggan. Margin sebenarnya ada di tab Realisasi." />
      </ListToolbar>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="costing-error" />
      <ResponsiveTable testId="costing-table" rows={pageRows} rowKey="product_id" rowTestId={(r) => `costing-row-${r.product_id}`} loading={loading}
        what="produk" filtered={disaring} onReset={() => { setQ(""); setKategori(""); setMasalah(""); }} empty={disaring ? undefined : "Belum ada produk."}
        columns={[
          { key: "name", header: "Produk", mobile: "title", lebar: 300, render: (r) => <b>{r.name}</b> },
          { key: "sku", header: "SKU", mobile: "subtitle" },
          { key: "category", header: "Kategori", priority: 5 },
          { key: "qty", header: "Stok", align: "right", priority: 4, render: (r) => `${formatQty(r.qty_on_hand)} ${r.base_unit || ""}` },
          { key: "wac", header: "HPP rata-rata (Rp)", align: "right", priority: 1, render: (r) => angkaRp(r.wac) },
          { key: "price", header: "Harga jual (Rp)", align: "right", priority: 2, render: (r) => angkaRp(r.price) },
          { key: "margin", header: "Margin (Rp)", align: "right", priority: 3, render: (r) => (r.margin_amount != null ? angkaRp(r.margin_amount) : "—") },
          { key: "pct", header: "Margin", align: "right", mobile: "amount", render: (r) => (
            <span data-testid={`costing-margin-${r.product_id}`} className={MASALAH.rendah(r) ? "font-bold text-kn-danger-text" : ""}>
              {r.margin_pct == null ? "—" : formatPct(r.margin_pct, 1, { trim: true })}</span>) },
          { key: "source", header: "Asal HPP", mobile: "badge", render: (r) => (r.source === "none"
            ? <StatusBadge tone="warning" icon="alert" label={SOURCE_LABEL.none} /> : SOURCE_LABEL[r.source] || r.source) },
        ]}
        footer={pager} />
    </div>
  );
}
