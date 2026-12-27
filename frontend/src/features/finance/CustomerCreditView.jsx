/**
 * CustomerCreditView (MN-T2) — Keuangan › Piutang › **Titipan & Saldo Pelanggan**: SATU tabel per pelanggan (dulu dua layar:
 * Uang Muka Pelanggan dan Saldo Pelanggan, dibungkus chip oleh MN-T1).
 *
 * Sumber (tidak digabung di server — `02` D1, satu angka satu pemilik; label sumber di kepala kolom):
 *  · `GET /api/ar/advance-report` (`accounting.view` / `penalty.issue`) → "Uang muka pesanan belum dikirim" (+ pesanan
 *    penyumbangnya) dan "Deposit" (titipan pelanggan PER PT cakupan — G5-A T1, keputusan M1; tanpa riwayat);
 *  · `GET /api/store-credit` (`ar_receipt.view`) → "Saldo pelanggan" per PT (buku saldo pelanggan, ada riwayat
 *    `GET /api/store-credit/ledger`).
 * Kolom yang sumbernya tidak boleh dibaca peran ini tidak ditampilkan (keterangan di atas tabel), bukan diisi 0.
 * Klik baris = jendela rincian: pesanan penyumbang uang muka, asal deposit (kwitansi yang uangnya menjadi titipan), dan
 * saldo pelanggan per PT beserta riwayatnya.
 * Aksi saldo pelanggan — "Pakai saldo" (`ar_receipt.create`), "Sesuaikan" & "Balik" (`ar_receipt.void`) — per PT, pop-up
 * baku `StoreCreditModals.jsx`. Mode Semua PT: aksi mati dengan petunjuk "Pilih satu PT untuk mengubah saldo." (N3).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowDownCircle, Loader2, RefreshCw, RotateCcw, TicketPercent } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate, formatDateTime } from "../../utils/formatters";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import EntityBadge from "../../components/EntityBadge";
import EmptyState from "../../components/EmptyState";
import useViewPreset from "../../hooks/useViewPreset";
import DocLink from "../documents/preview/DocLink";
import { Angka, useHalaman } from "./tabelUang";
import { can } from "../../config/roles";
import { AdjustModal, RedeemModal, ReverseModal } from "./StoreCreditModals";
import { bucketForDays, bucketMeta } from "./agingBuckets";

export const TEKS_KOSONG = "Tidak ada titipan maupun saldo pelanggan.";
export const PETUNJUK_SATU_PT = "Pilih satu PT untuk mengubah saldo.";
export const SARINGAN = [
  { key: "semua", label: "Semua" },
  { key: "uang_muka", label: "Punya uang muka", test: (r) => r.uang_muka > 0 },
  { key: "deposit", label: "Punya deposit", test: (r) => r.deposit > 0 },
  { key: "saldo_kredit", label: "Punya saldo pelanggan", test: (r) => r.saldo_kredit > 0 },
];
/** `preset.bagian` alias lama (MN-T1) → saringan. */
export const BAGIAN_KE_SARINGAN = { titipan: "uang_muka", saldo: "saldo_kredit" };
const STATUS_PESANAN = {
  draft: "Draf", waiting_approval: "Menunggu persetujuan", approved: "Disetujui", confirmed: "Terkonfirmasi",
  partially_picked: "Sebagian diambil", picked: "Diambil", partially_shipped: "Dikirim sebagian",
};
const JENIS_MUTASI = {
  issue: { label: "Terbit", tone: "success" }, redeem: { label: "Pakai", tone: "info" },
  adjust: { label: "Sesuai", tone: "warning" }, reversal: { label: "Pembalikan", tone: "neutral" },
};
const r2 = (v) => Math.round((Number(v) || 0) * 100) / 100;

/**
 * Gabung dua sumber menjadi satu baris per pelanggan. `adv` = `rows` laporan uang muka (atau null bila tidak berizin);
 * `sc` = ringkasan saldo pelanggan per (pelanggan, PT) (atau null). Jumlah = uang muka + deposit + saldo pelanggan.
 */
export function gabungPelanggan(adv, sc) {
  const peta = new Map();
  const ambil = (id, nama) => {
    if (!peta.has(id)) {
      peta.set(id, { customer_id: id, customer_name: nama || "—", uang_muka: 0, deposit: 0, saldo_kredit: 0, jumlah: 0,
        oldest_days: 0, orders: [], saldo_pt: [] });
    }
    const r = peta.get(id);
    if (nama && (!r.customer_name || r.customer_name === "—")) r.customer_name = nama;
    return r;
  };
  for (const c of adv || []) {
    const r = ambil(c.customer_id, c.customer_name);
    r.uang_muka = r2(r.uang_muka + (Number(c.advance_orders) || 0));
    r.deposit = r2(r.deposit + (Number(c.deposit_balance) || 0));
    r.oldest_days = Math.max(r.oldest_days, Number(c.oldest_days) || 0);
    r.orders = r.orders.concat(c.orders || []);
  }
  for (const s of sc || []) {
    const r = ambil(s.customer_id, s.customer_name);
    r.saldo_kredit = r2(r.saldo_kredit + (Number(s.balance) || 0));
    r.saldo_pt.push(s);
  }
  return [...peta.values()].map((r) => ({ ...r, jumlah: r2(r.uang_muka + r.deposit + r.saldo_kredit) }))
    .sort((a, b) => b.jumlah - a.jumlah || String(a.customer_name).localeCompare(String(b.customer_name)));
}

export default function CustomerCreditView({ currentUser, selectedEntity = "all", onOpenDocument, saringanAwal = "" }) {
  const perms = currentUser?.permissions || {};
  const bacaTitipan = can(perms, "accounting", "view") || can(perms, "penalty", "issue");
  const bacaSaldo = can(perms, "ar_receipt", "view");
  const bolehPakai = can(perms, "ar_receipt", "create");
  const bolehUbah = can(perms, "ar_receipt", "void");
  const semuaPt = !selectedEntity || selectedEntity === "all";

  const [pilihan, setPilihan] = useState(null);
  const preset = useViewPreset("customer-credit", (p) => {
    if (p.saringan || p.bagian) { setPilihan(p.saringan || BAGIAN_KE_SARINGAN[p.bagian] || "semua"); }
  });
  const saringan = pilihan || preset?.saringan || BAGIAN_KE_SARINGAN[preset?.bagian] || saringanAwal || "semua";
  const [adv, setAdv] = useState(null);
  const [sc, setSc] = useState(null);
  const [state, setState] = useState("loading");
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState("");       // pelanggan yang rinciannya terbuka
  const [redeemFor, setRedeemFor] = useState(null);
  const [adjustFor, setAdjustFor] = useState(null);
  const [reverseFor, setReverseFor] = useState(null);
  const [mutasi, setMutasi] = useState({});   // `${customer}|${entity}` → {state, rows}
  const [advBatas, setAdvBatas] = useState(null);

  const load = useCallback(async () => {
    if (!bacaTitipan && !bacaSaldo) return;
    setState("loading");
    const params = semuaPt ? {} : { entity_id: selectedEntity };
    try {
      const [a, s] = await Promise.all([
        bacaTitipan ? axios.get(`${API}/ar/advance-report`, { params }) : Promise.resolve(null),
        bacaSaldo ? axios.get(`${API}/store-credit`, { params }) : Promise.resolve(null),
      ]);
      setAdv(a ? (a.data?.rows || []) : null);
      setAdvBatas(a ? (a.data?.totals?.aging_batas || null) : null);   // G2-D — batas `ar.aging_buckets` dari server
      setSc(s ? (Array.isArray(s.data) ? s.data : []) : null);
      setError(""); setState("ready"); setMutasi({});
    } catch (e) {
      setError(apiErrorText(e, "Titipan & saldo pelanggan tidak bisa dimuat.")); setState("error");
    }
  }, [bacaTitipan, bacaSaldo, semuaPt, selectedEntity]);
  useEffect(() => { load(); }, [load]);

  const muatMutasi = useCallback(async (row) => {
    const k = `${row.customer_id}|${row.entity_id || ""}`;
    setMutasi((m) => ({ ...m, [k]: { state: "loading", rows: [] } }));
    try {
      const r = await axios.get(`${API}/store-credit/ledger`, { params: { customer_id: row.customer_id,
        entity_id: row.entity_id || undefined } });
      setMutasi((m) => ({ ...m, [k]: { state: "ready", rows: Array.isArray(r.data) ? r.data : [] } }));
    } catch (e) {
      setMutasi((m) => ({ ...m, [k]: { state: "error", rows: [], error: apiErrorText(e, "Riwayat tidak bisa dimuat.") } }));
    }
  }, []);

  const semua = useMemo(() => gabungPelanggan(adv, sc), [adv, sc]);
  const cari = q.trim().toLowerCase();
  const cocokCari = useMemo(() => semua.filter((r) => !cari || String(r.customer_name || "").toLowerCase().includes(cari)),
    [semua, cari]);
  const aturan = SARINGAN.find((x) => x.key === saringan) || SARINGAN[0];
  const rows = cocokCari.filter((r) => !aturan.test || aturan.test(r));
  const h = useHalaman(rows);
  const total = (k) => r2(cocokCari.reduce((s, r) => s + r[k], 0));
  const banyak = (k) => cocokCari.filter((r) => r[k] > 0).length;

  if (!bacaTitipan && !bacaSaldo) {
    return (
      <EmptyState kind="forbidden" testId="customer-credit-no-access" title="Anda belum punya akses untuk melihat titipan maupun saldo pelanggan."
        text="Minta Admin menambahkan akses 'Uang Masuk, Piutang & Faktur Pajak'." />
    );
  }

  const buka = (r) => {
    setOpen(r.customer_id);
    r.saldo_pt.forEach((p) => { if (!mutasi[`${p.customer_id}|${p.entity_id || ""}`]) muatMutasi(p); });
  };
  const sesudahUbah = (row) => { load().then(() => row && muatMutasi(row)); };
  const rinci = semua.find((r) => r.customer_id === open) || null;
  const saring = (k) => () => setPilihan(saringan === k ? "semua" : k);
  const filtered = !!cari || saringan !== "semua";
  const kartu = (label, k, testId) => ({ label, value: formatCurrency(total(k)), hint: `${banyak(k)} pelanggan`, testId,
    onClick: saring(k), active: saringan === k });

  return (
    <div className="[&>.kn-metrics]:mb-3" data-testid="customer-credit-view">
      <MetricRow testId="cc-kpi" items={[
        { label: "Uang pelanggan dipegang", value: formatCurrency(total("jumlah")), hint: `${cocokCari.length} pelanggan`,
          testId: "cc-kpi-jumlah", onClick: () => setPilihan("semua"), active: saringan === "semua" },
        bacaTitipan && kartu("Uang muka pesanan", "uang_muka", "cc-kpi-uang-muka"),
        bacaTitipan && kartu("Deposit", "deposit", "cc-kpi-deposit"),
        bacaSaldo && kartu("Saldo pelanggan", "saldo_kredit", "cc-kpi-saldo"),
      ]} />
      <ListToolbar testId="cc-toolbar" count={<span data-testid="cc-total">{rows.length} pelanggan</span>} actions={
        <IconButton icon={state === "loading" ? Loader2 : RefreshCw} label="Muat ulang" testId="cc-refresh" onClick={load} />}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari pelanggan" testId="cc-search" />
        <FilterSelect testId="cc-filter" ariaLabel="Saring titipan" value={saringan} onChange={setPilihan}
          options={SARINGAN.filter((x) => (x.key === "saldo_kredit" ? bacaSaldo : x.key === "semua" || bacaTitipan))
            .map((x) => ({ key: x.key, label: x.label,
              count: state === "ready" ? cocokCari.filter((r) => !x.test || x.test(r)).length : undefined }))} />
        <HelpTip testId="cc-help" text={"Uang pelanggan yang dipegang perusahaan: uang muka pesanan yang barangnya belum dikirim, deposit "
          + "(kelebihan bayar yang belum dipakai), dan saldo pelanggan (misalnya dari retur)."} />
      </ListToolbar>
      {(!bacaTitipan || !bacaSaldo) && (
        <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="cc-partial-note">
          {!bacaTitipan ? "Kolom uang muka dan deposit tidak ditampilkan: butuh akses laporan piutang (akuntansi)."
            : "Kolom saldo pelanggan tidak ditampilkan: butuh akses lihat penerimaan pembayaran."}</p>
      )}

      <ResponsiveTable testId="cc-table" rows={h.pageRows} rowKey="customer_id" rowTestId={(r) => `cc-row-${r.customer_id}`}
        onRowClick={buka} activeKey={open} loading={state === "loading" && !adv && !sc} error={state === "error" ? error : null}
        onRetry={load} what="titipan" filtered={filtered} onReset={() => { setQ(""); setPilihan("semua"); }} cardFields={4}
        empty={filtered ? "Tidak ada pelanggan yang cocok dengan saringan ini." : TEKS_KOSONG}
        columns={[
          { key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 280,
            render: (r) => <b className="font-semibold">{r.customer_name}</b> },
          bacaTitipan && { key: "oldest_days", header: "Umur tertua", mobile: "subtitle", priority: 4,
            render: (r) => (r.oldest_days > 0 ? `${r.oldest_days} hari` : r.orders.length ? "< 1 hari" : "") },
          bacaTitipan && { key: "uang_muka", header: "Uang muka pesanan (Rp)", mobileLabel: "Uang muka", align: "right", priority: 1,
            render: (r) => <Angka v={r.uang_muka} testId={`cc-advance-${r.customer_id}`} /> },
          bacaTitipan && { key: "deposit", header: "Deposit (Rp)", mobileLabel: "Deposit", align: "right", priority: 2,
            render: (r) => <Angka v={r.deposit} testId={`cc-deposit-${r.customer_id}`} /> },
          bacaSaldo && { key: "saldo_kredit", header: "Saldo pelanggan (Rp)", mobileLabel: "Saldo pelanggan", align: "right", priority: 3,
            render: (r) => <Angka v={r.saldo_kredit} testId={`cc-credit-${r.customer_id}`} /> },
          { key: "jumlah", header: "Jumlah (Rp)", align: "right", mobile: "amount",
            render: (r) => <Angka v={r.jumlah} tebal testId={`cc-total-${r.customer_id}`} /> },
        ]}
        footer={rows.length > 0 ? <PaginationBar {...h.bar} testId="cc-pager" label="pelanggan" exportConfig={{ columns: [
          { key: "customer_name", header: "Pelanggan" }, ...(bacaTitipan ? [{ key: "uang_muka", header: "Uang muka pesanan", type: "num" },
            { key: "deposit", header: "Deposit", type: "num" }, { key: "oldest_days", header: "Umur tertua (hari)", type: "num" }] : []),
          ...(bacaSaldo ? [{ key: "saldo_kredit", header: "Saldo pelanggan", type: "num" }] : []), { key: "jumlah", header: "Jumlah", type: "num" }],
        ...h.unduh, filename: "titipan-dan-saldo-pelanggan" }} /> : null} />

      {rinci && (
        <DetailPopup open onClose={() => setOpen("")} title={rinci.customer_name} testId="cc-detail" maxWidth="max-w-4xl"
          subtitle={`Uang yang dipegang ${formatCurrency(rinci.jumlah)}`}>
          <div className="grid gap-5" data-testid={`cc-detail-${rinci.customer_id}`}>
            {bacaTitipan && <PesananUangMuka orders={rinci.orders} batas={advBatas} onOpenDocument={onOpenDocument} />}
            {bacaTitipan && rinci.deposit > 0 && (
              <AsalDeposit key={rinci.customer_id} customerId={rinci.customer_id} deposit={rinci.deposit} perms={perms}
                params={semuaPt ? {} : { entity_id: selectedEntity }} bolehLihat={bacaSaldo} />
            )}
            {bacaSaldo && (
              <SaldoKreditPerPt baris={rinci.saldo_pt} mutasi={mutasi} semuaPt={semuaPt}
                bolehPakai={bolehPakai} bolehUbah={bolehUbah} onRetry={muatMutasi}
                onRedeem={setRedeemFor} onAdjust={setAdjustFor} onReverse={setReverseFor} />
            )}
          </div>
        </DetailPopup>
      )}

      {redeemFor && (
        <RedeemModal row={redeemFor} onClose={() => setRedeemFor(null)}
          onDone={() => { const row = redeemFor; setRedeemFor(null); sesudahUbah(row); }} />
      )}
      {adjustFor && (
        <AdjustModal row={adjustFor} onClose={() => setAdjustFor(null)}
          onDone={() => { const row = adjustFor; setAdjustFor(null); sesudahUbah(row); }} />
      )}
      {reverseFor && (
        <ReverseModal entry={reverseFor.entry} typeLabel={JENIS_MUTASI[reverseFor.entry.type]?.label}
          onClose={() => setReverseFor(null)}
          onDone={() => { const row = reverseFor.row; setReverseFor(null); sesudahUbah(row); }} />
      )}
    </div>
  );
}

const Judul = ({ children }) => <h4 className="mb-2 text-fs-14 font-semibold">{children}</h4>;

export function PesananUangMuka({ orders, batas, onOpenDocument }) {
  return (
    <div data-testid="cc-orders">
      <Judul>Pesanan penyumbang uang muka</Judul>
      <ResponsiveTable testId="cc-orders-table" rows={orders} rowKey="order_id" rowTestId={(o) => `cc-order-${o.order_id}`}
        empty="Tidak ada pesanan belum dikirim yang sudah dibayar di muka."
        columns={[
          { key: "order_number", header: "Pesanan", mobile: "title", render: (o) => (
            <button type="button" className="kn-tautan" data-testid={`cc-order-open-${o.order_id}`}
              title={(o.receipts || []).length ? `Kwitansi ${(o.receipts || []).map((x) => x.receipt_number).filter(Boolean).join(", ")}` : undefined}
              onClick={() => onOpenDocument?.({ view: "orders", nav_id: "sales-orders", focus_type: "sales_order",
                focus_id: o.order_id, number: o.order_number })}>{o.order_number}</button>) },
          { key: "status", header: "Status", mobile: "subtitle", render: (o) => STATUS_PESANAN[o.status] || "Belum dikirim" },
          { key: "receipts", header: "Kwitansi", lebar: 170, priority: 3,
            render: (o) => (o.receipts || []).map((x) => x.receipt_number).filter(Boolean).join(", ") },
          { key: "grand_total", header: "Nilai pesanan (Rp)", align: "right", priority: 2, render: (o) => <Angka v={o.grand_total} /> },
          { key: "advance_unrecognized", header: "Uang muka (Rp)", align: "right", mobile: "amount",
            render: (o) => <Angka v={o.advance_unrecognized} tebal /> },
          { key: "age", header: "Umur", mobile: "badge", render: (o) => {
            const b = bucketMeta(bucketForDays(o.age_days, batas), batas);
            return <StatusBadge status="waiting" tone={o.age_days > 60 ? "danger" : o.age_days > 0 ? "warning" : "success"} label={b.label}
              title={`${o.age_days} hari, sejak ${formatDate(o.oldest_receipt_date) || "—"}`} />;
          } },
        ]} />
    </div>
  );
}

/** Dari mana deposit pelanggan berasal: kwitansi yang kelebihan bayarnya (atau seluruhnya) menjadi titipan. */
function AsalDeposit({ customerId, deposit, params, perms, bolehLihat }) {
  const [data, setData] = useState({ state: "loading", rows: [] });
  const muat = useCallback(async () => {
    setData({ state: "loading", rows: [] });
    try {
      const r = await axios.get(`${API}/ar-receipts`, { params: { ...params, customer_id: customerId } });
      const list = Array.isArray(r.data) ? r.data : (r.data?.items || []);
      setData({ state: "ready", rows: list.filter((x) => x.status !== "void" && Math.abs(Number(x.deposit_delta || 0)) > 0.005) });
    } catch (e) { setData({ state: "error", rows: [], error: apiErrorText(e, "Asal titipan tidak bisa dimuat.") }); }
  }, [customerId, params.entity_id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (bolehLihat) muat(); }, [muat, bolehLihat]);
  if (!bolehLihat) return null;
  return (
    <div data-testid="cc-deposit-asal">
      <Judul>Asal deposit {formatCurrency(deposit)}</Judul>
      <ResponsiveTable testId="cc-deposit-table" rows={data.rows} loading={data.state === "loading"} error={data.error} onRetry={muat}
        what="kwitansi" empty="Tidak ada kwitansi yang menambah deposit ini. Deposit berasal dari uang muka pesanan yang batal atau saldo awal."
        columns={[
          { key: "number", header: "Kwitansi", mobile: "title", render: (r) => (
            <DocLink docType="ar_receipt" docId={r.id} number={r.number} entityId={r.entity_id} perms={perms} testId={`cc-deposit-asal-${r.id}`} />) },
          { key: "receipt_date", header: "Tanggal", mobile: "subtitle", render: (r) => formatDate(r.receipt_date) },
          { key: "amount", header: "Diterima (Rp)", align: "right", render: (r) => <Angka v={r.amount} /> },
          { key: "deposit_delta", header: "Jadi deposit (Rp)", align: "right", mobile: "amount", render: (r) => <Angka v={r.deposit_delta} tebal /> },
        ]} />
    </div>
  );
}

function SaldoKreditPerPt({ baris, mutasi, semuaPt, bolehPakai, bolehUbah, onRetry, onRedeem, onAdjust, onReverse }) {
  return (
    <div data-testid="cc-credit-detail">
      <Judul>Saldo pelanggan per PT dan riwayatnya</Judul>
      {baris.length === 0 && <p className="text-fs-13 text-kn-text-2">Pelanggan ini tidak punya saldo pelanggan.</p>}
      {semuaPt && baris.length > 0 && (bolehPakai || bolehUbah) && (
        <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="cc-one-pt-hint">{PETUNJUK_SATU_PT}</p>)}
      {baris.map((p) => {
        const m = mutasi[`${p.customer_id}|${p.entity_id || ""}`] || { state: "loading", rows: [] };
        const kosong = (Number(p.balance) || 0) <= 0;
        return (
          <div key={p.entity_id || "x"} className="mb-3" data-testid={`cc-credit-pt-${p.entity_id || "x"}`}>
            <div className="mb-2 flex flex-wrap items-center gap-2">
              {p.entity_id && <EntityBadge entityId={p.entity_id} />}
              <span className="text-fs-13">Saldo <b className="tabular-nums">{formatCurrency(p.balance)}</b></span>
              <span className="text-fs-13 text-kn-text-2">{p.entries || 0} transaksi, terakhir {formatDateTime(p.last_at) || "—"}</span>
              <span className="ml-auto inline-flex flex-wrap items-center gap-2">
                {bolehUbah && (
                  <Button icon={TicketPercent} testId={`cc-adjust-${p.customer_id}`} disabled={semuaPt}
                    title={semuaPt ? PETUNJUK_SATU_PT : undefined} onClick={() => onAdjust(p)}>Sesuaikan</Button>)}
                {bolehPakai && (
                  <Button jenis="utama" icon={ArrowDownCircle} testId={`cc-redeem-${p.customer_id}`} disabled={semuaPt || kosong}
                    title={semuaPt ? PETUNJUK_SATU_PT : kosong ? "Saldo pelanggan tidak positif." : undefined}
                    onClick={() => onRedeem(p)}>Pakai saldo</Button>)}
              </span>
            </div>
            <ResponsiveTable testId={`cc-ledger-${p.customer_id}`} rows={m.rows} rowTestId={(e) => `cc-ledger-row-${e.id}`}
              loading={m.state === "loading"} error={m.state === "error" ? m.error : null} onRetry={() => onRetry(p)} what="riwayat"
              empty="Belum ada transaksi." rowClassName={(e) => (e.status === "void" || e.reversed ? "opacity-60" : "")}
              columns={[
                { key: "created_at", header: "Waktu", mobile: "subtitle", render: (e) => formatDateTime(e.created_at) },
                { key: "type", header: "Jenis", mobile: "title", render: (e) => {
                  const j = JENIS_MUTASI[e.type] || { label: "Lainnya", tone: "neutral" };
                  return (<>
                    <StatusBadge status={e.type} label={j.label} tone={j.tone} />
                    {(e.status === "void" || e.reversed) && <StatusBadge status="cancelled" className="ml-1" />}
                  </>);
                } },
                { key: "note", header: "Keterangan", lebar: 220, priority: 1, render: (e) => [e.ref_number, e.note].filter(Boolean).join(" · ") },
                { key: "amount", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (e) => (
                  <span className={e.status === "void" || e.reversed ? "line-through" : ""}>
                    {(Number(e.amount) || 0) >= 0 ? "+" : ""}<Angka v={e.amount} tebal /></span>) },
                { key: "balance_after", header: "Saldo (Rp)", align: "right", priority: 2, render: (e) => <Angka v={e.balance_after} /> },
              ]}
              actions={bolehUbah ? (e) => {
                const batal = e.status === "void" || e.reversed;
                if (["adjust", "redeem"].includes(e.type) && !batal) {
                  return (
                    <Button kecil icon={RotateCcw} testId={`cc-reverse-${e.id}`} disabled={semuaPt}
                      title={semuaPt ? PETUNJUK_SATU_PT : undefined} onClick={() => onReverse({ entry: e, row: p })}>Balik</Button>);
                }
                return e.type === "issue" && !batal ? <span className="text-fs-12 text-kn-text-2">lewat retur</span> : null;
              } : undefined} />
          </div>
        );
      })}
    </div>
  );
}
