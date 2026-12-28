/**
 * FASE G-6b — Tab **RETUR ANTAR-PT**: daftar + aksi siklus.
 *
 * Siklus yang terlihat di layar: Draf → Disetujui (jurnal pembalik terbit di dua
 * buku) → Barang Sudah Kembali (tugas gudang arah balik selesai; roll dinilai ulang
 * ke harga perolehan asli penjual).
 *
 * Klik baris membuka rincian: barang, roll, dan jejak retur (sama dengan retur pelanggan).
 * 23 Okt — "Rincian roll": alasan, kondisi, checklist & foto PER ROLL + Terima/Tolak per roll selama draf (izin
 * `interco.decide_rolls`; PT penjual tidak bisa menolak retur WAJIB TERIMA, R-10). Batal draf memakai ConfirmModal
 * standar (dulu overlay buatan sendiri yang tertutup bila diklik di luar kartu).
 */
import { useState } from "react";
import { API } from "../../../services/apiClient";
import { formatCurrency, formatQty, formatDecimal } from "../../../utils/formatters";
import { tutupBilaBerhasil } from "../../../utils/tutupBilaBerhasil";
import { fmtDate, perluTugasGudang, RETURN_STATUS_LABEL, RETURN_STATUS_LOOK } from "./intercoApi";
import IntercoReturnRollsModal from "./IntercoReturnRollsModal";
import ReturnChainPanel from "../../sales/ReturnChainPanel";
import ReturnRollsPanel from "../../sales/ReturnRollsPanel";
import ConfirmModal from "../../../components/ConfirmModal";
import ExportMenu from "../../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";

/** Baris retur antar-PT → bentuk baris panel roll (sama dengan retur pelanggan). */
const toPanelItems = (r) => (r.items || []).map((it) => ({
  ...it, quantity_returned: it.quantity, unit_price_est: it.unit_price, line_total_est: it.line_subtotal,
}));

const PERAN = { returner: "Mengembalikan", receiver: "Menerima kembali" };
const selisihBarang = (r) => r.status === "completed" && Math.abs(Number(r.goods_value_gap || 0)) > 0.01;
const TUGAS = { completed: "sudah kembali", rejected: "ditolak gudang", cancelled: "ditutup" };
const barangFisik = (r) => [
  r.warehouse_transfer_code && `${r.warehouse_transfer_code}, ${TUGAS[r.warehouse_transfer_status] || "menunggu gudang"}`,
  perluTugasGudang(r) && (r.tahanan_transfer_id ? "Roll ditahan, belum dikirim balik" : "Roll belum ditahan, belum dikirim balik"),
].filter(Boolean).join(". ") || (r.status === "cancelled" ? "Tidak jadi dikirim balik" : "Belum dikirim balik");
const StatusRetur = ({ r }) => <StatusBadge {...RETURN_STATUS_LOOK[r.status]} label={RETURN_STATUS_LABEL[r.status] || "Lainnya"} />;

const KOLOM = [
  { key: "number", header: "Nomor", render: (r) => <><b>{r.number}</b><span className="block text-fs-12 font-normal text-kn-text-2">{PERAN[r.role] || PERAN.receiver}</span></> },
  { key: "barang", header: "Barang", mobile: "subtitle", wrap: true, render: (r) => (r.items || []).map((it) => `${it.product_name || it.sku} ${formatQty(it.quantity)} ${it.unit}`).join(", ") },
  { key: "origin", header: "Atas transaksi", render: (r) => <>{r.origin_number}<span className="block text-fs-12 font-normal text-kn-text-2">{fmtDate(r.doc_date)}</span></> },
  { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (r) => (
    <>{formatCurrency(r.grand_total)}{selisihBarang(r) && <span className="block text-fs-12 font-normal text-kn-warning-text">nilai barang berbeda</span>}</>
  ) },
  { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusRetur r={r} /> },
  { key: "fisik", header: "Barang fisik", wrap: true, render: (r) => <span className={r.status === "approved" ? "text-kn-warning-text" : ""}>{barangFisik(r)}</span> },
];

export default function IntercoReturnsPanel({ rows, canWrite, canDecideRolls, canCancelApproved = false, canChangeRolls = false, activeEntityId, onApprove, onTask, onCancel, onChanged, error = "", onDismissError,
  onRollsChanged, focusId = "", loading = false }) {
  const [buka, setBuka] = useState("");
  const [askCancel, setAskCancel] = useState(null);
  const [gantiRoll, setGantiRoll] = useState(null);
  const rinci = rows.find((x) => x.id === buka);
  const aksi = (r, rinci = false) => {   // baris daftar: satu aksi; Batalkan dan Ganti roll retur yang disetujui ada di rinciannya
    if (r.role !== "returner") return null;
    if (r.status === "draft") return (
      <span className="inline-flex flex-wrap items-center gap-1.5">
        <Button kecil jenis="teks" testId={`interco-ret-cancel-${r.id}`} onClick={() => setAskCancel(r)}>Batalkan</Button>
        <Button kecil title="Pembuat retur tidak bisa menyetujuinya sendiri" testId={`interco-ret-approve-${r.id}`} onClick={() => onApprove?.(r)}>Setujui</Button>
      </span>
    );
    if (r.status === "approved") return (   // P1-A — barangnya belum berangkat: masih bisa dibatalkan atau diganti rollnya
      <span className="inline-flex flex-wrap items-center gap-1.5">
        {rinci && canCancelApproved && !(r.mandatory_accept && activeEntityId === r.seller_entity_id) && (
          <Button kecil jenis="teks" testId={`interco-ret-cancel-${r.id}`} onClick={() => setAskCancel(r)}>Batalkan</Button>)}
        {rinci && canChangeRolls && <Button kecil jenis="teks" testId={`interco-ret-ganti-${r.id}`} onClick={() => setGantiRoll(r)}>Ganti roll</Button>}
        {perluTugasGudang(r) && <Button kecil title="Kirim barangnya kembali lewat gudang" testId={`interco-ret-task-${r.id}`} onClick={() => onTask?.(r)}>Buat tugas gudang</Button>}
      </span>
    );
    return null;
  };

  return (
    <div className="space-y-3">
      <ListToolbar testId="interco-returns-bilah" count={`${rows.length} retur`} actions={(
        <ExportMenu dataset="interco_returns" label="retur-antar-pt" testId="interco-returns-export" requires={["interco_finance", "view"]} sort={[{ key: "created_at", dir: "desc" }]} />
      )}>
        <p className="text-fs-12 text-kn-text-2">Untuk barang yang sudah berpindah. Nota retur di PT pembeli dan nota kredit di PT penjual dibuat bersamaan.</p>
      </ListToolbar>

      <ResponsiveTable testId="interco-returns-table" what="retur antar-PT" loading={loading} rows={rows} rowTestId={(r) => `interco-ret-${r.id}`} activeKey={focusId || undefined}
        empty="Belum ada retur antar-PT. Retur dibuat dari Transaksi Antar-PT, tombol Retur pada transaksi yang barangnya sudah berpindah."
        columns={KOLOM} onRowClick={(r) => setBuka(r.id)} actions={canWrite ? (r) => aksi(r) : undefined} />

      <DetailPopup open={!!rinci} onClose={() => setBuka("")} error={error} onDismissError={onDismissError} testId="interco-ret-rincian" maxWidth="max-w-4xl" title={rinci?.number || ""}
        subtitle={rinci ? `Atas transaksi ${rinci.origin_number}, ${fmtDate(rinci.doc_date)}` : ""} badges={rinci && <StatusRetur r={rinci} />} footer={rinci && canWrite ? aksi(rinci, true) : null}>
        {rinci && (
          <div className="space-y-4">
            <dl className="grid grid-cols-1 gap-3 text-fs-14 sm:grid-cols-2">
              <div><dt className="field-label">Dokumen pasangan</dt><dd>{rinci.counterpart_number || "—"}</dd></div>
              <div><dt className="field-label">Nilai retur</dt><dd className="tabular-nums">{formatCurrency(rinci.grand_total)}{rinci.tax_apply ? `, termasuk PPN ${formatDecimal(rinci.tax_rate)}%` : ""}</dd></div>
              {rinci.reason && <div><dt className="field-label">Alasan</dt><dd>{rinci.reason}</dd></div>}
              {/* E9.6: sambungan ke retur pelanggan yang memicu retur ini. */}
              {rinci.source_sales_return_number && <div data-testid={`interco-ret-source-sr-${rinci.id}`}><dt className="field-label">Dari retur pelanggan</dt><dd>{rinci.source_sales_return_number}</dd></div>}
              <div><dt className="field-label">Barang fisik</dt><dd>{barangFisik(rinci)}</dd></div>
            </dl>
            {/* E9.4: nilai uang retur bisa berbeda dari nilai barang yang berpindah (barang rusak sudah dihapus-bukukan). */}
            {selisihBarang(rinci) && (
              <p className="notice-bar warning" data-testid={`interco-ret-gap-${rinci.id}`}>
                Nilai barang yang berpindah {formatCurrency(rinci.goods_out_value || 0)}, beda {formatCurrency(rinci.goods_value_gap)} dari nilai retur karena
                barangnya sudah dihapus-bukukan saat retur pelanggan.
              </p>
            )}
            <div data-testid={`interco-ret-rolls-row-${rinci.id}`}>
              <ReturnRollsPanel ret={rinci} items={toPanelItems(rinci)} fullView
                title="Roll retur" testId={`interco-ret-rolls-panel-${rinci.id}`}
                estimatedValue={rinci.subtotal}
                canDecide={rinci.status === "draft" && !!canDecideRolls}
                canReject={!(rinci.mandatory_accept && activeEntityId === rinci.seller_entity_id)}
                decideUrl={`${API}/interco/returns/${rinci.id}/roll-decisions`}
                attachmentHref={(a) => `${API}/interco/returns/${rinci.id}/attachments/${a.id}/download`}
                hint="Roll yang ditolak keluar dari kedua dokumen dan tetap di gudang PT pembeli. Roll tanpa keputusan ikut disetujui."
                valueLabel="Nilai retur sebelum PPN (harga internal antar-PT)"
                onChanged={onChanged} />
            </div>
            <div data-testid={`interco-ret-chain-row-${rinci.id}`}><ReturnChainPanel docId={rinci.id} /></div>
          </div>
        )}
      </DetailPopup>

      <ConfirmModal
        open={!!askCancel}
        title={`Batalkan ${askCancel?.status === "approved" ? "retur" : "draf retur"} ${askCancel?.number || ""}`}
        message={askCancel?.status === "approved"
          ? `Jurnal retur dibalik di buku kedua PT, rollnya kembali tersedia di PT pembeli${perluTugasGudang(askCancel) ? "" : `, dan tugas gudang ${askCancel.warehouse_transfer_code} ditutup`}.`
          : "Drafnya belum berjurnal. Barangnya tetap di PT pembeli."}
        confirmLabel="Batalkan Retur"
        danger
        withReason
        reasonMinLength={5}
        reasonLabel="Alasan pembatalan"
        reasonPlaceholder="Alasan pembatalan (minimal 5 huruf)"
        onConfirm={(reason) => tutupBilaBerhasil(() => onCancel?.(askCancel, (reason || "").trim()), () => setAskCancel(null))}
        onCancel={() => setAskCancel(null)}
        testId="interco-ret-cancel-modal"
      />
      {gantiRoll && <IntercoReturnRollsModal ret={gantiRoll} onClose={() => setGantiRoll(null)}
        onDone={(hasil) => { setGantiRoll(null); onRollsChanged?.(gantiRoll, hasil); }} />}
    </div>
  );
}
