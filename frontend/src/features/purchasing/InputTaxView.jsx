import { apiErrorText } from "../../utils/apiError";
import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import KNMonthPicker from "@/components/KNMonthPicker";
import { can } from "../../config/roles";
import { Plus, Ban, Landmark } from "lucide-react";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import EntityGatedButton from "../../components/EntityGatedButton";   // PK-42 (UX-05)
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import LinkCard from "../../components/LinkCard";
import ListToolbar from "../../components/ListToolbar";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { angkaRp } from "../finance/ReportTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { PageHeader } from "../../components/ListPageParts";
import useViewPreset from "../../hooks/useViewPreset";
import { usePagedList } from "../../hooks/usePagedList";
import InputTaxCreateModal from "./InputTaxCreateModal";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import useFocusDoc from "../../hooks/useFocusDoc";
import FocusNotice from "../../components/FocusNotice";
import DocLink from "../documents/preview/DocLink";

/**
 * InputTaxView (Fase 5.5 — P0-3) — Faktur Pajak Masukan (Input VAT).
 * Catat Faktur Pajak Masukan dari Vendor Bill ber-PPN (NSFP + dedupe).
 *
 * Fase 3 · P4 (D-20) — rekap PPN Masukan vs Keluaran dulu tampil DUA kali di layar ini (4 kartu ringkasan di atas +
 * tab "Rekap PPN" dengan urutan terbalik) dan sekali lagi di Pajak › Pajak (PPN & PPh). Kini rekap/posisi PPN hanya di
 * `cs-pajak`; layar ini = DAFTAR faktur masukan + satu baris "Posisi PPN periode ini" yang menautkan ke sana
 * (baca-saja bila peran tidak boleh membuka). Daftar bisa disaring per masa pajak — tautan dari Pajak membawa
 * periodenya (preset `{ period }`).
 * L-03: dialog Batal (`.modal-card`) → FormModal. Daftar grid lebar → ResponsiveTable (kartu di HP 390 px).
 *
 * G7-L5 — SATU pemilih masa untuk posisi PPN dan daftarnya (dulu dua). Kosong = semua masa; posisi PPN lalu memakai bulan
 * berjalan dan bulannya tertulis. Baris / nomor diklik membuka rincian (tagihan & pesanan pembeliannya bisa dibuka).
 * Daftar, pencarian, dan jumlah per status dari server.
 */
const STATUS = [
  { key: "", label: "Semua status" },
  { key: "recorded", label: "Tercatat" },
  { key: "cancelled", label: "Batal" },
];

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
function fmtPeriod(p) {
  if (!p || p.length !== 7) return p || "—";
  const [y, m] = p.split("-");
  return `${MONTHS[Number(m) - 1] || m} ${y}`;
}

// Masa pajak bawaan = bulan berjalan WIB (bukan zona perangkat).
const currentPeriod = () => todayWib().slice(0, 7);

const KOLOM_CSV = [
  { key: "number", header: "Nomor" }, { key: "status", header: "Status" }, { key: "nsfp", header: "NSFP" },
  { key: "supplier_name", header: "Supplier" }, { key: "period", header: "Masa" }, { key: "dpp", header: "DPP", type: "num" },
  { key: "ppn_amount", header: "PPN", type: "num" }, { key: "bill_number", header: "Tagihan" }, { key: "po_number", header: "Pesanan pembelian" },
];

export default function InputTaxView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const [bills, setBills] = useState([]);
  const [summary, setSummary] = useState(null);
  // "" = semua masa pajak; tautan dari Pajak (PPN & PPh) mengisi masa yang sama.
  const preset = useViewPreset("input-tax", (p) => { if (p.period) setPeriod(p.period); });
  const [period, setPeriod] = useState(() => preset?.period || "");
  const masaPosisi = period || currentPeriod();
  const [notice, setNotice] = useState("");
  const [status, setStatus] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [detail, setDetail] = useState(null);
  const [cancelTarget, setCancelTarget] = useState(null);
  const [cancelReason, setCancelReason] = useState("");
  const [cancelErr, setCancelErr] = useState("");
  const [busy, setBusy] = useState(false);
  // PK-12 — batal faktur masukan ber-Idempotency-Key.
  const cancelIntent = useIntentKey("itxc");
  const [q, setQ] = useState("");
  const entity = selectedEntity && selectedEntity !== "all" ? selectedEntity : "";
  const params = useMemo(() => ({ ...(entity ? { entity_id: entity } : {}), ...(period ? { period } : {}), ...(status ? { status } : {}) }),
    [entity, period, status]);
  const daftar = usePagedList("/input-tax-invoices", { params, search: q, pageSize: 20 });
  const counts = daftar.raw?.counts;
  const semua = Object.values(counts || {}).reduce((n, x) => n + Number(x || 0), 0);
  // PK-44 (IA-04) — tautan dokumen: saring ke nomornya dan buka rinciannya.
  const fokus = useFocusDoc(focusDoc, "input_tax_invoice", async (id) => {
    const r = await axios.get(`${API}/input-tax-invoices/${id}`);
    setStatus(""); setPeriod(""); setQ(r.data?.number || r.data?.nsfp || ""); setDetail(r.data || null);
  }, onClearFocus);

  // FASE E-8 — pajak MASUKAN ada di sisi HUTANG: tetap manajer/admin (keputusan
  // pemilik: jangan diperluas ke Finance sendiri), tapi diputuskan oleh IZIN.
  const canCreate = can(currentUser?.permissions || {}, "input_tax", "create");

  const entParams = entity ? { entity_id: entity } : {};
  async function loadBills() {
    try {
      const r = await axios.get(`${API}/input-tax-invoices/eligible-bills`, { params: entParams });
      setBills(Array.isArray(r.data) ? r.data : []);
    } catch { setBills([]); }
  }
  async function loadSummary() {
    try {
      const r = await axios.get(`${API}/tax/vat-summary`, { params: { period: masaPosisi, ...entParams } });
      setSummary(r.data);
    } catch { setSummary(null); }
  }
  useEffect(() => { loadBills(); }, [entity]); // eslint-disable-line
  useEffect(() => { loadSummary(); }, [masaPosisi, entity]); // eslint-disable-line
  const loadAll = () => { daftar.refresh(); loadBills(); };

  function onCreated(v) {
    setShowCreate(false);
    setNotice(`Faktur Masukan ${v.number} dicatat (NSFP ${v.nsfp}).`);
    loadAll(); loadSummary();
  }

  async function doCancel() {
    if (!cancelTarget || !cancelReason.trim()) return;
    setBusy(true); setCancelErr("");
    try {
      const body = { reason: cancelReason.trim() };
      const r = await cancelIntent.send({ id: cancelTarget.id, aksi: "cancel", ...body },
        (k) => moneyPost(`${API}/input-tax-invoices/${cancelTarget.id}/cancel`, body, k));
      setNotice(`${r.data.number}: faktur masukan dibatalkan.`);
      setCancelTarget(null); setCancelReason(""); setDetail(null);
      loadAll(); loadSummary();
    } catch (e) {
      setCancelErr(apiErrorText(e, "Gagal membatalkan."));
    } finally { setBusy(false); }
  }

  const positionText = summary
    ? `${summary.position_label || (summary.position === "kurang_bayar" ? "Kurang Bayar" : summary.position === "lebih_bayar" ? "Lebih Bayar" : "Nihil")} ${formatCurrency(Math.abs(summary.net_ppn || 0))}`
    : "memuat…";

  const mintaBatal = (v) => { setCancelTarget(v); setCancelReason(""); setCancelErr(""); };
  const columns = [
    { key: "number", header: "Nomor", mobile: "subtitle", render: (v) => <b className="text-kn-action">{v.number}</b> },
    { key: "nsfp", header: "NSFP", priority: 1,
      render: (v) => <span className="tabular-nums" data-testid={`it-nsfp-${v.id}`}>{v.nsfp_display || v.nsfp || "—"}</span> },
    { key: "supplier_name", header: "Supplier", mobile: "title", lebar: 210 },
    { key: "period", header: "Masa", priority: 2, render: (v) => fmtPeriod(v.period) },
    { key: "bill", header: "Tagihan", priority: 4, render: (v) => (
      <DocLink docType="vendor_bill" docId={v.bill_id || v.vendor_bill_id} number={v.bill_number} entityId={v.entity_id}
        perms={currentUser?.permissions} testId={`it-bill-${v.id}`} />) },
    { key: "dpp", header: "DPP (Rp)", align: "right", priority: 3, render: (v) => angkaRp(v.dpp) },
    { key: "ppn_amount", header: "PPN (Rp)", align: "right", mobile: "amount", render: (v) => <b>{angkaRp(v.ppn_amount)}</b> },
    { key: "status", header: "Status", mobile: "badge", render: (v) => <StatusBadge domain="input_tax" status={v.status} /> },
  ];
  const disaring = Boolean(q || status || period);
  const bersihkan = () => { setQ(""); setStatus(""); setPeriod(""); };

  return (
    <div data-testid="input-tax-view">
      <PageHeader title="Faktur Pajak Masukan" testId="input-tax-title"
        help="Faktur pajak dari supplier, dicatat dari tagihan supplier ber-PPN supaya PPN-nya bisa dikreditkan." />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="it-notice" />
      <FocusNotice {...fokus} testId="it-focus-notice" />

      {/* D-20 — SATU baris posisi PPN + tautan ke rekap PPN (Pajak › Pajak (PPN & PPh)). */}
      <div className="mb-3" data-testid="it-ppn-position">
        <LinkCard testId="it-ppn-link" icon={Landmark} view="cs-pajak" preset={{ tab: "ppn", period: masaPosisi }}
          what="Rekap PPN Masukan vs Keluaran" where="Pajak › Pajak (PPN & PPh)" label="Buka rekap"
          summary={<span data-testid="it-ppn-position-text">Posisi PPN {fmtPeriod(masaPosisi)}: <b className="tabular-nums">{positionText}</b></span>}
          readOnlyText={<>Rekap PPN dikelola di <b>Pajak › Pajak (PPN &amp; PPh)</b></>} />
      </div>

      <ListToolbar testId="it-bilah" count={`${daftar.total} faktur`}
        actions={canCreate && (
          <EntityGatedButton selectedEntity={selectedEntity} what="mencatat faktur pajak masukan"
            data-testid="it-create-button" onClick={() => setShowCreate(true)} className="primary-button">
            <Plus size={16} aria-hidden="true" /> Catat faktur
          </EntityGatedButton>
        )}>
        <SearchInput testId="it-search" value={q} onChange={setQ} placeholder="Cari nomor, NSFP, supplier, atau tagihan" />
        <KNMonthPicker data-testid="it-period-input" value={period} placeholder="Semua masa" onChange={(v) => setPeriod(v || "")} className="!w-[160px]" />
        {period && <Button jenis="teks" kecil onClick={() => setPeriod("")} testId="it-period-clear">Semua masa</Button>}
        <FilterSelect testId="it-status" ariaLabel="Status faktur" value={status} onChange={setStatus}
          options={STATUS.map((t) => ({ ...t, count: counts ? (t.key ? counts[t.key] || 0 : semua) : undefined }))} />
      </ListToolbar>
      <ResponsiveTable testId="it-table" rows={daftar.items} loading={daftar.loading} error={daftar.error} onRetry={loadAll}
        rowTestId={(v) => `it-row-${v.id}`} columns={columns} onRowClick={setDetail} activeKey={detail?.id}
        filtered={disaring} onReset={bersihkan} what="faktur masukan"
        empty={(
          <EmptyState testId="it-empty" title={`Tidak ada faktur pajak masukan${period ? ` pada ${fmtPeriod(period)}` : ""}.`}
            text="Faktur dicatat dari tagihan supplier ber-PPN."
            {...(disaring ? { actionLabel: "Hapus saringan", onAction: bersihkan }
              : canCreate && entity ? { actionLabel: "Catat faktur", onAction: () => setShowCreate(true) } : {})} />
        )}
        actions={canCreate ? (v) => (v.status === "recorded" ? (
          <Button kecil onClick={() => mintaBatal(v)} testId={`it-cancel-${v.id}`}>Batalkan</Button>
        ) : null) : undefined}
        footer={<PaginationBar {...propHalaman(daftar)} label="faktur" testId="it-pager"
          exportConfig={{ columns: KOLOM_CSV, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "faktur-masukan" }} />} />

      <DetailPopup open={Boolean(detail)} onClose={() => setDetail(null)} testId="it-detail" title={detail?.number || ""}
        subtitle={detail?.supplier_name || ""} badges={detail && <StatusBadge domain="input_tax" status={detail.status} />}
        footer={detail && canCreate && detail.status === "recorded" && (
          <div className="flex justify-end">
            <Button jenis="bahaya" icon={Ban} onClick={() => mintaBatal(detail)} testId="it-detail-cancel">Batalkan faktur</Button>
          </div>
        )}>
        {detail && (
          <dl className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)] gap-x-3 gap-y-1.5 text-fs-13">
            {[
              ["NSFP", <span key="n" className="tabular-nums">{detail.nsfp_display || detail.nsfp || "—"}</span>],
              ["Masa pajak", fmtPeriod(detail.period)],
              ["Tanggal faktur", formatDate(detail.faktur_date || detail.tax_date)],
              ["DPP", <span key="d" className="tabular-nums">{formatCurrency(detail.dpp)}</span>],
              ["PPN", <b key="p" className="tabular-nums">{formatCurrency(detail.ppn_amount)}</b>],
              ["Tagihan supplier", <DocLink key="b" docType="vendor_bill" docId={detail.bill_id || detail.vendor_bill_id} number={detail.bill_number}
                entityId={detail.entity_id} perms={currentUser?.permissions} testId="it-detail-bill" />],
              ["Pesanan pembelian", <DocLink key="o" docType="purchase_order" docId={detail.po_id} number={detail.po_number}
                entityId={detail.entity_id} perms={currentUser?.permissions} testId="it-detail-po" />],
              detail.notes && ["Catatan", detail.notes],
              detail.cancel_reason && ["Alasan batal", detail.cancel_reason],
            ].filter(Boolean).map(([l, v]) => (
              <div className="contents" key={l}><dt className="text-kn-text-2">{l}</dt><dd className="min-w-0 break-words">{v}</dd></div>
            ))}
          </dl>
        )}
      </DetailPopup>

      <InputTaxCreateModal
        open={showCreate}
        bills={bills}
        onClose={() => setShowCreate(false)}
        onCreated={onCreated}
      />

      <FormModal open={!!cancelTarget} onClose={() => !busy && setCancelTarget(null)} size="sm" icon={Ban}
        testId="it-cancel-modal" title={`Batalkan faktur masukan ${cancelTarget?.number || ""}`}
        subtitle="NSFP dilepas & bisa dipakai ulang; tagihan supplier-nya kembali dapat dicatat."
        onSubmit={doCancel} submitLabel={busy ? "Memproses…" : "Batalkan faktur"} cancelLabel="Kembali"
        submitTestId="it-cancel-confirm" busy={busy} submitDisabled={!cancelReason.trim()} error={cancelErr}>
        <p className="mb-2 text-fs-13 text-kn-text-2">NSFP {cancelTarget?.nsfp}</p>
        <label className="field-label" htmlFor="it-cancel-reason">
          Alasan pembatalan<span className="text-kn-danger"> *</span>
        </label>
        <textarea id="it-cancel-reason" data-testid="it-cancel-reason" value={cancelReason} onChange={(e) => setCancelReason(e.target.value)}
          className="field" rows={3} placeholder="mis. NSFP salah ketik" />
      </FormModal>
    </div>
  );
}
