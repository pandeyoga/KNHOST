/**
 * Rincian satu Permintaan Internal (PIN), dipakai komputer dan HP: barang yang diminta, pilihan PT sumber (bagi yang
 * berwenang) dengan bukti stok dan kesiapan harga, keputusan, dan riwayat. Di Meja Admin Sales isinya tampil di panel pekerjaan
 * (`PermintaanInternalKerja`); `onGagal(e)` = keputusannya ditolak server.
 */
import { useCallback, useEffect, useState } from "react";
import { Ban, XCircle } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import QtyDual from "../../components/QtyDual";      // FASE U — dua satuan
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { useFormDiPanel } from "../../context/FormDiPanelContext";
import { askReason } from "../../services/confirmService";
import { actorLabel } from "../../utils/actorLabel";
import { formatCurrency, formatDate, formatDateTime, formatQty } from "../../utils/formatters";
import { PRICING_MODES } from "../finance/interco/intercoApi";
import {
  apiText, cancelInternalRequest, convertInternalRequest, internalRequestSources, PIN_STATUS_LABEL, PIN_STATUS_TONE, rejectInternalRequest,
} from "./internalRequestsApi";

export function PinStatus({ status }) {
  return <StatusBadge status={status} tone={PIN_STATUS_TONE[status]} label={PIN_STATUS_LABEL[status] || status} testId={`pin-status-${status}`} />;
}

function Isi({ label, value, testId, hint }) {
  return (
    <div data-testid={testId}>
      <dt className="text-fs-12 text-kn-text-2">{label}</dt>
      <dd className="text-fs-14">{value}</dd>
      {hint && <dd className="text-fs-12 text-kn-text-2">{hint}</dd>}
    </div>
  );
}

function PtSumber({ c, dipilih, onPilih, satuan }) {
  return (
    <label data-testid={`pin-candidate-${c.entity_id}`}
      className={`flex min-h-touch cursor-pointer items-start gap-3 px-3 py-3 ${dipilih ? "bg-kn-info-soft" : ""}`}>
      <input type="radio" name="pin-source" className="mt-1 h-4 w-4" checked={dipilih} onChange={onPilih} />
      <span className="min-w-0 flex-1 text-fs-14">
        <span className="flex flex-wrap items-center gap-2">
          <b>{c.entity_name}</b>
          <StatusBadge tone={c.can_fulfill ? "success" : "warning"}
            label={c.can_fulfill ? "Bisa dipenuhi" : c.stock_enough === false ? "Stok kurang" : "Harga belum siap"} />
          {!c.active && <span className="text-kn-danger-text">PT tidak aktif</span>}
        </span>
        {(c.lines || []).map((l) => (
          <span key={l.product_id} className="block tabular-nums text-kn-text-2">
            {l.product_name || l.sku}: diminta {formatQty(l.needed)} {satuan(l.product_id)}, ada {formatQty(l.available)} {satuan(l.product_id)}
            {!l.enough && <b className="text-kn-danger-text"> (kurang)</b>}
          </span>
        ))}
        {c.price_hidden
          ? <span className="block text-kn-text-2">Perkiraan nilai mengikuti harga modal PT ini, tidak ditampilkan untuk akun Anda.</span>
          : <span className="block text-kn-text-2">Perkiraan nilai <b className="tabular-nums text-kn-text">{formatCurrency(c.price_preview || 0)}</b> ({PRICING_MODES.find((m) => m.value === c.pricing_mode)?.label || "harga antar-PT"})</span>}
        {(c.price_issues || []).map((msg, i) => (
          <span key={i} data-testid={`pin-price-issue-${c.entity_id}-${i}`} className="block text-kn-warning-text">{msg}</span>
        ))}
      </span>
    </label>
  );
}

export default function PermintaanInternalRincian({ req, canDecide, currentUser, onClose, onChanged, onGagal }) {
  const panel = useFormDiPanel();
  // UAT 24 Okt (audit UI tahap 2) — kolom Diminta/Stok di sana dulu tanpa satuan.
  const unitOf = (pid) => ((req.items || []).find((i) => i.product_id === pid) || {}).unit || "";
  const [sources, setSources] = useState(null);
  const [loadingSrc, setLoadingSrc] = useState(false);
  const [pickedEntity, setPickedEntity] = useState(req.source_entity_id || "");
  const [submitNow, setSubmitNow] = useState(false);
  const [busy, setBusy] = useState("");
  const [diubah, setDiubah] = useState(false);   // PT sumber atau cara konfirmasinya sudah dipilih orangnya, bukan bawaan
  const [err, setErr] = useState("");

  const isOpen = req.status === "submitted";
  const isOwner = req.requested_by_id && req.requested_by_id === currentUser?.id;
  const bolehTindak = canDecide && isOpen;

  const loadSources = useCallback(async () => {
    if (!bolehTindak) return;
    setLoadingSrc(true);
    try {
      const d = await internalRequestSources(req.id);
      setSources(d);
      const siap = (d.candidates || []).find((c) => c.can_fulfill)?.entity_id;
      if (siap) setPickedEntity((x) => x || siap);
    } catch (e) { setErr(apiText(e, "Daftar PT sumber gagal dimuat.")); }
    finally { setLoadingSrc(false); }
  }, [bolehTindak, req.id]);
  useEffect(() => { loadSources(); }, [loadSources]);

  const candidates = sources?.candidates || [];
  const picked = candidates.find((c) => c.entity_id === pickedEntity) || null;

  const jalankan = async (nama, kerja, gagal) => {
    setBusy(nama); setErr("");
    try { await kerja(); setDiubah(false); } catch (e) { setErr(apiText(e, gagal)); onGagal?.(e); } finally { setBusy(""); }
  };
  const doConvert = () => jalankan("convert", async () => {
    const res = await convertInternalRequest(req.id, { source_entity_id: pickedEntity, submit_now: submitNow });
    onChanged?.(`${req.number} menjadi transaksi antar-PT ${res.request.interco_number_buyer} dan ${res.request.interco_number_seller}.`, res.request);
  }, "Permintaan gagal dijadikan transaksi antar-PT.");
  const doReject = async () => {
    const alasan = await askReason({ title: `Tolak ${req.number}?`, message: "Alasan ini dibaca peminta. Tulis langkah berikutnya, misalnya beli ke supplier atau tunggu barang datang.", danger: true });
    if (!alasan) return;
    await jalankan("reject", async () => { onChanged?.(`${req.number} ditolak.`, await rejectInternalRequest(req.id, alasan)); }, "Permintaan gagal ditolak.");
  };
  const doCancel = async () => {
    const alasan = await askReason({ title: `Batalkan ${req.number}?`, danger: true });
    if (!alasan) return;
    await jalankan("cancel", async () => { onChanged?.(`${req.number} dibatalkan.`, await cancelInternalRequest(req.id, alasan)); }, "Permintaan gagal dibatalkan.");
  };

  const snap = (pid) => (req.availability_snapshot || []).find((s) => s.product_id === pid);
  const kolom = [
    { key: "product_name", header: "Barang", mobile: "title", wrap: true, render: (it) => (
      <><b>{it.product_name}</b><span className="block text-fs-12 text-kn-text-2">{it.sku}{it.notes ? ` · ${it.notes}` : ""}</span></>) },
    { key: "quantity", header: "Diminta", align: "right", render: (it) => <QtyDual rolls={it.qty_rolls} measure={it.quantity} unit={it.unit} /> },
    { key: "di_pt_lain", header: "Stok PT lain saat diajukan", align: "right",
      render: (it) => (snap(it.product_id) ? `${formatQty(snap(it.product_id).other_entities_available)} ${it.unit || ""}`.trim() : "Belum tercatat") },
    { key: "est_value", header: "Perkiraan nilai", align: "right", render: (it) => formatCurrency(it.est_value) },
  ];

  return (
    <DetailPopup open onClose={onClose} title={req.number} badges={<PinStatus status={req.status} />} testId="pin-detail" maxWidth="max-w-4xl" busy={Boolean(busy)} dirty={diubah}
      footer={isOpen && (isOwner || canDecide) ? (<>
        {(!panel || isOwner) && <Button testId="pin-cancel-btn" icon={Ban} disabled={Boolean(busy)} onClick={doCancel}>Batalkan</Button>}
        {canDecide && <Button jenis={panel ? "biasa" : "bahaya"} className={panel ? "!text-kn-danger-text" : ""} testId="pin-reject-btn" icon={panel ? null : XCircle} disabled={Boolean(busy)} onClick={doReject}>Tolak</Button>}
        {canDecide && (
          <Button jenis="utama" data-kerja-utama testId="pin-convert-btn" sibuk={busy === "convert"} disabled={Boolean(busy) || !pickedEntity || (picked && !picked.can_fulfill)}
            title={picked && !picked.can_fulfill ? "Stok atau harga antar-PT dari PT ini belum siap" : undefined} onClick={doConvert}>{panel ? "Setujui sumbernya" : "Jadikan transaksi antar-PT"}</Button>)}
      </>) : null}>
      <div className="grid gap-5">
        <ErrorNotice message={err} onDismiss={() => setErr("")} testId="pin-detail-error" />
        <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Isi label="Peminta" value={`${actorLabel(req.requested_by)} (${req.requester_entity_name})`} testId="pin-f-requester" />
          <Isi label="Dibutuhkan" value={req.needed_date ? formatDate(req.needed_date) : "Tidak ditentukan"} testId="pin-f-needed" />
          <Isi label="Untuk pesanan" value={req.source_order_number || "Bukan untuk pesanan"} testId="pin-f-order" />
          <Isi label="PT sumber" value={req.source_entity_name || "Belum ditentukan"} testId="pin-f-source" />
          <Isi label="Perkiraan nilai" value={formatCurrency(req.est_value)} testId="pin-f-est" hint="Harga akhir mengikuti kontrak antar-PT" />
          <div className="col-span-2"><Isi label="Alasan" value={req.reason} testId="pin-f-reason" /></div>
          {req.interco_number_buyer && <div className="col-span-2"><Isi label="Transaksi antar-PT" testId="pin-f-interco" value={`${req.interco_number_buyer} dan ${req.interco_number_seller}`} /></div>}
          {req.decision_reason && <div className="col-span-2"><Isi label="Alasan keputusan" value={req.decision_reason} testId="pin-f-decision" /></div>}
        </dl>

        <section>
          <h4 className="mb-2 text-fs-16 font-bold">Barang yang diminta</h4>
          <ResponsiveTable testId="pin-items-table" rows={req.items || []} rowKey="product_id" rowTestId={(it) => `pin-item-${it.product_id}`} columns={kolom} what="barang" />
        </section>

        {bolehTindak && (
          <section data-testid="pin-sources">
            <div className="mb-2 flex items-center justify-between">
              <h4 className="text-fs-16 font-bold">Ambil dari PT mana?</h4>
              <Button jenis="teks" onClick={loadSources} sibuk={loadingSrc}>Periksa ulang stok</Button>
            </div>
            {loadingSrc && !candidates.length ? <EmptyState kind="loading" what="stok dan harga antar-PT" compact />
              : candidates.length === 0 ? <EmptyState compact title="Tidak ada PT lain yang bisa dipilih" />
                : (
                  <div className="divide-y divide-kn-divider rounded-lg border border-kn-divider">
                    {candidates.map((c) => <PtSumber key={c.entity_id} c={c} dipilih={pickedEntity === c.entity_id} onPilih={() => { setPickedEntity(c.entity_id); setDiubah(true); }} satuan={unitOf} />)}
                  </div>)}
            <label className="mt-2 flex min-h-touch items-center gap-2 text-fs-14">
              <input type="checkbox" className="h-4 w-4" data-testid="pin-submit-now" checked={submitNow} onChange={(e) => { setSubmitNow(e.target.checked); setDiubah(true); }} />
              <span>Langsung konfirmasi transaksinya. Jurnal dan saldo antar-PT dibuat sekarang; di atas batas persetujuan, transaksi menunggu yang berwenang.</span>
            </label>
          </section>
        )}

        <section>
          <h4 className="mb-1 text-fs-16 font-bold">Riwayat</h4>
          <ol className="divide-y divide-kn-divider" data-testid="pin-timeline">
            {(req.timeline || []).map((t, i) => (
              <li key={i} className="py-2 text-fs-14">
                {t.label || t.event}
                <span className="block text-fs-12 text-kn-text-2">{[formatDateTime(t.at || t.timestamp), t.actor && actorLabel(t.actor), t.note].filter(Boolean).join(" · ")}</span>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </DetailPopup>
  );
}
