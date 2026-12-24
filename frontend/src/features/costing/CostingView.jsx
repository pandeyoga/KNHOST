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
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CircleSlash, Layers, RefreshCw, TrendingUp } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { HelpTip, ListToolbar, MetricRow, SearchInput } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import { usePagedList } from "../../hooks/usePagedList";
import { angkaRp } from "../finance/ReportTable";
import { formatPct, formatQty } from "../../utils/formatters";

// UAT 24 Okt (audit UI tahap 2) — G1-52/G1-14: warna peringatan hanya di bawah ambang "Margin Rendah" (<15%, sama
// dengan KPI); dulu 15–29% oranye seolah bermasalah. Persen id-ID ("28%", "12,5%").
const LOW_MARGIN_PCT = 15;

const SOURCE_LABEL = {
  roll: "Biaya roll", roll_partial: "Biaya roll (sebagian)", harga_pokok: "Harga pokok diisi manual", none: "Belum ada biaya",
};
const rendah = (r) => r.margin_pct != null && r.margin_pct < LOW_MARGIN_PCT;
const KOSONG = { products: 0, avg_margin: null, rendah: 0, tanpa: 0, kategori: [] };

export default function CostingView({ selectedEntity }) {
  const [ringkas, setRingkas] = useState(null);
  const [galatRingkas, setGalatRingkas] = useState("");
  const [q, setQ] = useState("");
  const [masalah, setMasalah] = useState("");
  const [kategori, setKategori] = useState("");
  const pt = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
  const kunciPt = pt.entity_id || "";

  // G5-D — barisnya sehalaman demi sehalaman dari server; kartu angka (semua barang) menyusul lewat permintaan sendiri, jadi
  // daftar tidak menunggu hitungan puluhan ribu barang.
  const daftar = usePagedList("/costing/wac", { pageSize: 25, search: q,
    params: { ...pt, batas_rendah: LOW_MARGIN_PCT, ...(kategori ? { kategori } : {}), ...(masalah ? { masalah } : {}) } });
  const { items: rows, loading, refresh } = daftar;
  const urutan = useRef(0);   // jawaban PT sebelumnya yang datang terlambat diabaikan
  const muatRingkas = useCallback((segar) => {
    const ke = ++urutan.current;
    return axios.get(`${API}/costing/wac`, {
      params: { ringkas: true, batas_rendah: LOW_MARGIN_PCT, ...(segar ? { segar: true } : {}), ...(kunciPt ? { entity_id: kunciPt } : {}) } })
      .then((r) => { if (ke === urutan.current) { setRingkas({ ...KOSONG, ...(r.data || {}) }); setGalatRingkas(""); } })
      .catch((e) => { if (ke === urutan.current) setGalatRingkas(apiErrorText(e, "Ringkasan margin tidak bisa dimuat.")); });
  }, [kunciPt]);
  useEffect(() => { setRingkas(null); muatRingkas(false); }, [muatRingkas]);
  const load = () => { refresh(); muatRingkas(true); };

  const summary = ringkas || KOSONG;
  const kategoris = summary.kategori || [];
  const angka = (n) => (ringkas ? n : "…");
  const error = daftar.error || galatRingkas;
  const disaring = Boolean(q || kategori || masalah);

  const pilih = (k) => setMasalah((m) => (m === k ? "" : k));
  return (
    <div data-testid="costing-view">
      <div className="mb-3"><MetricRow testId="costing-kpi" items={[
        { label: "Semua produk", value: angka(summary.products), icon: Layers, onClick: () => setMasalah(""), active: !masalah },
        { label: "Rata-rata margin", value: angka(summary.avg_margin != null ? formatPct(summary.avg_margin, 1, { trim: true }) : "—"), icon: TrendingUp },
        { label: `Margin rendah (di bawah ${LOW_MARGIN_PCT}%)`, value: angka(summary.rendah), icon: AlertTriangle, tone: "var(--kn-danger-text)", onClick: () => pilih("rendah"), active: masalah === "rendah" },
        { label: "Belum ada biaya", value: angka(summary.tanpa), icon: CircleSlash, tone: "var(--kn-warning-text)", onClick: () => pilih("tanpa"), active: masalah === "tanpa" },
      ]} /></div>
      <ListToolbar testId="costing-toolbar" count={loading ? null : `${daftar.total} produk`}
        actions={<IconButton icon={RefreshCw} label="Muat ulang" testId="costing-refresh" onClick={load} />}>
        <SearchInput testId="costing-search" placeholder="Cari nama, SKU, atau kategori" value={q} onChange={setQ} />
        <FilterSelect testId="costing-masalah" ariaLabel="Keadaan margin" value={masalah} onChange={(v) => setMasalah(v || "")} options={[
          { key: "", label: "Semua produk" }, { key: "rendah", label: "Margin rendah", count: summary.rendah }, { key: "tanpa", label: "Belum ada biaya", count: summary.tanpa }]} />
        {kategoris.length > 1 && <FilterSelect testId="costing-kategori" ariaLabel="Kategori" value={kategori} onChange={(v) => setKategori(v || "")}
          options={[{ key: "", label: "Semua kategori" }, ...kategoris.map((k) => ({ key: k, label: k }))]} />}
        <HelpTip label="Margin katalog" text="HPP rata-rata = rata-rata tertimbang biaya roll (termasuk biaya masuk) per satuan, bobot panjang sisa. Margin = harga jual katalog dikurangi HPP rata-rata, belum memperhitungkan diskon atau harga khusus pelanggan. Margin sebenarnya ada di tab Realisasi." />
      </ListToolbar>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setGalatRingkas("")} testId="costing-error" />
      <ResponsiveTable testId="costing-table" rows={rows} rowKey="product_id" rowTestId={(r) => `costing-row-${r.product_id}`} loading={loading}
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
            <span data-testid={`costing-margin-${r.product_id}`} className={rendah(r) ? "font-bold text-kn-danger-text" : ""}>
              {r.margin_pct == null ? "—" : formatPct(r.margin_pct, 1, { trim: true })}</span>) },
          { key: "source", header: "Asal HPP", mobile: "badge", render: (r) => (r.source === "none"
            ? <StatusBadge tone="warning" icon="alert" label={SOURCE_LABEL.none} /> : SOURCE_LABEL[r.source] || r.source) },
        ]}
        footer={<PaginationBar {...propHalaman(daftar)} pageSizeOptions={[25, 50, 100]} label="produk" testId="costing-pager" />} />
    </div>
  );
}
