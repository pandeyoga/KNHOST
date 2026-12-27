/**
 * Saran Beli — produk yang proyeksi stoknya (tersedia + dipesan + diminta) sudah di bawah titik restock.
 * Kekurangan dan saran beli bersebelahan, semua jumlah bersatuan. Centang → bilah "Buat permintaan pembelian".
 * Klik baris → rincian hitungan + ubah titik restock.
 */
import { useEffect, useMemo, useState } from "react";
import { ShoppingCart } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatDateShort, formatQty, isMasked, sumMoney } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { LIFECYCLE_LABEL } from "../../utils/lifecycle";
import usePagedRows from "../../hooks/usePagedRows";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import SiteSelect from "../../components/SiteSelect";
import useIntentKey from "../../hooks/useIntentKey";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import { Angka, CentangBaris, DaftarNilai, Isian, Samping, cakupan } from "./daftarBagian";
import { AlasanLebih, useAlasanLebih } from "./AlasanLebih";

const BANTUAN = "Proyeksi = tersedia + dipesan (PO terbuka) + diminta (permintaan terbuka). Tersedia sama dengan papan stok: roll siap "
  + "jual di gudang terdaftar, dikurangi yang sudah dipesan pelanggan dan cadangan makloon. Barang muncul bila proyeksinya tidak "
  + "melebihi titik restock, jadi barang yang sudah dipesan atau diminta tidak dibeli dua kali.";
const kurang = (r) => Math.max(0, Number(r.reorder_point || 0) - Number(r.projected || 0));
const dgSatuan = (n, r) => `${formatQty(n || 0)} ${r.unit || ""}`.trim();

export default function ReorderSuggestions({ selectedEntity = "all" }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [galatAksi, setGalatAksi] = useState("");
  const lebih = useAlasanLebih();   // G1-H — barang pesanan khusus yang sudah cukup dibeli atau diminta
  const [toast, setToast] = useState("");
  const [checked, setChecked] = useState({});       // product_id -> bool
  const [editQty, setEditQty] = useState({});       // product_id -> jumlah yang diubah
  const [siteId, setSiteId] = useState("");        // PP-07 — dipilih orangnya; dulu gudang pertama di daftar terpilih sendiri
  const [alasanJalur, setAlasanJalur] = useState("");
  const niat = useIntentKey("saran-beli");
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState("");
  const [saring, setSaring] = useState("");         // "" | belum | pilih
  const [rinci, setRinci] = useState(null);

  useEffect(() => { load(); }, [selectedEntity]);    // eslint-disable-line react-hooks/exhaustive-deps

  async function load() {
    setLoading(true);
    try {
      const res = await axios.get(`${API}/purchase-requisitions/reorder-suggestions`, { params: cakupan(selectedEntity) });
      const items = res.data?.items || [];
      setRows(items);
      setEditQty(Object.fromEntries(items.map((r) => [r.product_id, r.suggested_qty])));
      setChecked({});
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat saran beli."));
    } finally { setLoading(false); }
  }

  const diminta = (r) => Array.isArray(r.existing_prs) && r.existing_prs.length > 0;
  const terpilih = useMemo(() => rows.filter((r) => checked[r.product_id]), [rows, checked]);
  const perluAlasan = terpilih.filter((r) => r.route_reason_needed);   // barang yang biasanya dimakloon: membeli jadi butuh alasan
  const nilai = sumMoney(terpilih.map((r) => (isMasked(r.est_price) ? r.est_price : (Number(editQty[r.product_id]) || 0) * (r.est_price || 0))));
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    return rows.filter((r) => (saring === "belum" ? !diminta(r) : saring === "pilih" ? checked[r.product_id] : true)
      && (!t || `${r.sku} ${r.product_name} ${r.preferred_supplier_name || ""}`.toLowerCase().includes(t)));
  }, [rows, q, saring, checked]);
  const { pageRows, pager } = usePagedRows(shown, { pageSize: 25, testId: "reorder-pager" });
  const semua = shown.length > 0 && shown.every((r) => checked[r.product_id]);
  const centangSemua = () => setChecked((c) => ({ ...c, ...Object.fromEntries(shown.map((r) => [r.product_id, !semua])) }));

  async function createPR() {
    if (!siteId) { setGalatAksi("Pilih dulu barangnya dikirim ke lokasi mana."); return; }
    if (perluAlasan.length && !alasanJalur.trim()) { setGalatAksi(`Isi alasan membeli jadi: ${perluAlasan.map((r) => r.product_name).slice(0, 3).join(", ")} biasanya dibuat di makloon.`); return; }
    setBusy(true); setGalatAksi("");
    try {
      // Tanggal dibutuhkan = perkiraan tiba terjauh di antara barang terpilih; pemasok diisi bila semuanya sama.
      const tiba = terpilih.map((r) => r.expected_arrival_date).filter(Boolean).sort();
      const pemasok = [...new Set(terpilih.map((r) => r.preferred_supplier_id).filter(Boolean))];
      const isi = {
        items: terpilih.map((r) => ({
          product_id: r.product_id, quantity: Number(editQty[r.product_id]) || r.suggested_qty, unit: r.unit,
          est_price: 0,   // taksirannya dihitung server dari pemasoknya, dengan asal harganya; bukan ketikan orang
        })),
        ship_to_site_id: siteId, route_reason: alasanJalur.trim(),
        entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "",
        needed_by_date: tiba.length ? tiba[tiba.length - 1] : "",
        preferred_supplier_id: pemasok.length === 1 ? pemasok[0] : "",
        source: "reorder", over_reason: lebih.kirim, reason: "Replenishment otomatis (di bawah reorder point)",
        submit_now: true,
      };
      const res = await niat.send(isi, (kunci) => axios.post(`${API}/purchase-requisitions`, isi, { headers: { "Idempotency-Key": kunci } }));
      setToast(`${res.data.number} dibuat (${terpilih.length} barang). Lihat di Permintaan Pembelian.`);
      setSaring(""); lebih.kosongkan(); setAlasanJalur("");
      load();
    } catch (e) {
      setGalatAksi(lebih.galat(e, "Permintaan pembelian tidak bisa dibuat."));
    } finally { setBusy(false); }
  }

  const kolom = [
    { key: "pilih", mobile: "amount",
      header: <CentangBaris testId="reorder-check-all" label="Pilih semua" checked={semua} onChange={centangSemua} />,
      render: (r) => <CentangBaris testId={`reorder-check-${r.product_id}`} label={`Pilih ${r.product_name}`}
        checked={!!checked[r.product_id]} onChange={() => setChecked((c) => ({ ...c, [r.product_id]: !c[r.product_id] }))} /> },
    { key: "product_name", header: "Barang", mobile: "title", lebar: 300,
      render: (r) => <><b title={r.product_name}>{r.product_name}</b><span className="max-sm:hidden"><Samping>{r.sku}</Samping></span>
        {r.lifecycle_warning && <Samping perlu testId={`reorder-lifecycle-badge-${r.product_id}`}>tahap {LIFECYCLE_LABEL[r.lifecycle] || r.lifecycle}</Samping>}</> },
    { key: "available", header: "Tersedia", align: "right", priority: 3, render: (r) => dgSatuan(r.available, r) },
    { key: "on_order", header: "Dipesan", align: "right", priority: 4, render: (r) => dgSatuan(r.on_order, r) },
    { key: "on_request", header: "Diminta", align: "right", priority: 5,
      render: (r) => <span data-testid={`reorder-onrequest-${r.product_id}`}>{dgSatuan(r.on_request, r)}
        {diminta(r) && <Samping perlu testId={`reorder-pr-badge-${r.product_id}`}>{r.existing_prs.join(", ")}</Samping>}</span> },
    { key: "kurang", header: "Kekurangan", align: "right", priority: 1, render: (r) => <b>{dgSatuan(kurang(r), r)}</b> },
    { key: "saran", header: "Saran beli", align: "right", priority: 2,
      render: (r) => (
        <span className="inline-flex items-center justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
          <Angka testId={`reorder-qty-${r.product_id}`} label={`Jumlah beli ${r.product_name}`}
            value={editQty[r.product_id] ?? r.suggested_qty} onChange={(v) => setEditQty((s) => ({ ...s, [r.product_id]: v }))} />
          <span>{r.unit}</span>
        </span>) },
    { key: "eta", header: "Perkiraan tiba", align: "right", priority: 6,
      render: (r) => <span data-testid={`reorder-eta-${r.product_id}`}>{r.expected_arrival_date
        ? <>{formatDateShort(r.expected_arrival_date)}<Samping>{r.lead_time_days} hari</Samping></> : "—"}</span> },
    { key: "preferred_supplier_name", header: "Pemasok", priority: 7, lebar: 160, render: (r) => r.preferred_supplier_name || <span className="text-kn-text-2">Belum ada</span> },
  ];

  return (
    <div data-testid="reorder-suggestions-view" className="view-container">
      <PageHeader title="Saran Beli" testId="reorder-header" help={BANTUAN} />
      <MetricRow testId="reorder-angka" items={[
        { label: "Perlu dibeli", value: rows.length, testId: "reorder-metric-count", active: !saring, onClick: () => setSaring("") },
        { label: "Belum diminta", value: rows.filter((r) => !diminta(r)).length, testId: "reorder-metric-belum",
          active: saring === "belum", onClick: () => setSaring(saring === "belum" ? "" : "belum") },
        { label: "Dipilih", value: terpilih.length, hint: `Perkiraan ${formatCurrency(nilai)}`, testId: "reorder-metric-selected",
          active: saring === "pilih", onClick: () => setSaring(saring === "pilih" ? "" : "pilih") },
      ]} />
      <OkNotice message={toast} onDismiss={() => setToast("")} testId="reorder-toast" />
      <ErrorNotice message={galatAksi} onDismiss={() => setGalatAksi("")} testId="reorder-error" />
      {terpilih.length > 0 && <AlasanLebih lebih={lebih} testId="reorder-over-reason" className="mb-3" />}
      <ListToolbar testId="reorder-bilah" count={`${shown.length} barang`}
          actions={terpilih.length > 0 && (
            <div className="flex flex-wrap items-center gap-2" data-testid="reorder-pr-target">
              {perluAlasan.length > 0 && <input data-testid="reorder-route-reason" className="field w-56" value={alasanJalur} onChange={(e) => setAlasanJalur(e.target.value)}
                aria-label="Alasan membeli jadi" placeholder="Alasan membeli jadi" title={`${perluAlasan.map((r) => r.product_name).join(", ")} biasanya dibuat di makloon`} />}
              <SiteSelect label="" testId="reorder-site" value={siteId} onChange={setSiteId} entityId={selectedEntity !== "all" ? selectedEntity : ""} showReceiving={false} />
              <Button jenis="utama" icon={ShoppingCart} testId="reorder-create-pr" sibuk={busy} onClick={createPR}>
                Buat permintaan ({terpilih.length})
              </Button>
            </div>
          )}>
          <SearchInput value={q} onChange={setQ} placeholder="Cari kode, nama barang, atau pemasok" testId="reorder-search" />
      </ListToolbar>
      <ResponsiveTable testId="reorder-tabel" columns={kolom} rows={pageRows} rowKey="product_id" loading={loading && !rows.length}
        error={error} onRetry={load} onRowClick={setRinci} activeKey={rinci?.product_id} rowTestId={(r) => `reorder-row-${r.product_id}`}
        what="saran beli" filtered={Boolean(q || saring)} onReset={() => { setQ(""); setSaring(""); }}
        empty={q || saring ? "Tidak ada barang yang cocok." : "Semua stok masih di atas titik restock."} footer={shown.length > 0 && pager} />
      {rinci && <RincianSaran r={rinci} onClose={() => setRinci(null)}
        onSaved={(pesan) => { setRinci(null); setToast(pesan); load(); }} />}
    </div>
  );
}

/** Rincian satu saran: dari mana kekurangannya, dan ubah titik restock serta jumlah pesan produk itu. */
function RincianSaran({ r, onClose, onSaved }) {
  const [titik, setTitik] = useState(r.reorder_point ?? 0);
  const [pesan, setPesan] = useState(r.reorder_qty ?? 0);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  async function simpan() {
    setSibuk(true); setGalat("");
    try {
      await axios.patch(`${API}/products/${r.product_id}`, { data: {   // P1-C — hanya yang diubah
        ...(Number(titik) !== Number(r.reorder_point) ? { reorder_point: Number(titik) } : {}),
        ...(Number(pesan) !== Number(r.reorder_qty) ? { reorder_qty: Number(pesan) } : {}) } });
      onSaved(`Titik restock ${r.sku} diperbarui.`);
    } catch (e) { setGalat(apiErrorText(e, "Titik restock tidak tersimpan.")); setSibuk(false); }
  }
  const berubah = Number(titik) !== Number(r.reorder_point) || Number(pesan) !== Number(r.reorder_qty);
  return (
    <DetailPopup open onClose={onClose} title={r.product_name} subtitle={r.sku} testId="reorder-rincian" maxWidth="max-w-xl"
      footer={<Button jenis="utama" testId={`reorder-save-${r.product_id}`} sibuk={sibuk} disabled={!berubah} onClick={simpan}>Simpan titik restock</Button>}>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="reorder-rincian-galat" />
      <DaftarNilai kolom={1} isi={[
        ["Tersedia", dgSatuan(r.available, r)], ["Dipesan (PO terbuka)", dgSatuan(r.on_order, r)],
        [`Diminta${r.existing_prs?.length ? ` (${r.existing_prs.join(", ")})` : ""}`, dgSatuan(r.on_request, r)],
        ["Proyeksi stok", dgSatuan(r.projected, r)], ["Titik restock", dgSatuan(r.reorder_point, r), `reorder-rp-${r.product_id}`],
        ["Kekurangan", dgSatuan(kurang(r), r)], ["Perkiraan harga", r.est_price ? `${formatCurrency(r.est_price)} / ${r.unit}` : ""],
        ["Pemasok", r.preferred_supplier_name || "Belum ada"],
      ]} />
      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Isian label={`Titik restock (${r.unit})`}>
          <Angka penuh testId={`reorder-rp-input-${r.product_id}`} label="Titik restock" value={titik} onChange={setTitik} /></Isian>
        <Isian label={`Jumlah sekali pesan (${r.unit})`}>
          <Angka penuh testId={`reorder-rq-input-${r.product_id}`} label="Jumlah sekali pesan" value={pesan} onChange={setPesan} /></Isian>
      </div>
    </DetailPopup>
  );
}
