/** SpecialOrderItemsPanel — barang pesanan khusus: isi, warna, foto, dan tahapnya (G6-A), dipakai komputer dan HP.
 *  FE-01 lanjutan (keputusan owner 2026-10-21): batal per item — item batal tetap tampil (dicoret + alasan). */
import { useState } from "react";
import { Ban, GitBranch } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import AttachmentGallery from "../../components/AttachmentThumb";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import { Kotak } from "../../components/Kotak";
import { WantedColors } from "../../components/OrderBrief";   // G1-A
import { barisPesanan, docStatus } from "./SpecialOrderShared";
import { TahapBarang, tahapDari } from "./LacakPesanan";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";

const ITEM_CANCEL_BLOCKED = ["cancelled", "shipped", "done"];

const DIMINTA = { labdip: "warna khusus", printing: "motif", handfeel: "pegangan kain", proofing: "motif" };
const KAIN = { woven: "Woven", knit: "Knit" };
export const alamatFoto = (order, f) => ({ url: `${API}/special-orders/${order.id}/references/${f.id}`, filename: f.filename, content_type: f.content_type, caption: f.caption });
/** Foto milik satu barang. */
export const fotoBarang = (order, itemId) => (order.references || []).filter((r) => r.item_id && r.item_id === itemId);
/** Foto yang tidak tampil di barang mana pun. */
export const fotoLain = (order) => (order.references || []).filter((r) => !r.item_id || !(order.items || []).some((i) => i.id === r.item_id));

export default function SpecialOrderItemsPanel({ order, lacak = null, hp = false, canEdit, onCreated, canCancelItem = false, onItemCancelled }) {
  const [dlg, setDlg] = useState(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const items = order.chain?.items?.length ? order.chain.items : order.items || [];
  const legacyRedesign = !items.length && !!order.chain?.design;
  const ref = order.redesign_of || {};
  const nilai = Object.fromEntries((order.nilai ? barisPesanan(order, { batal: true }) : []).map((b) => [b.item_id, b]));   // G1-H — jumlah & nilai yang berlaku, dihitung server
  const activeCount = items.filter((it) => it.status !== "cancelled").length;
  // Sama dengan aturan server: OD belum batal/terkirim/selesai dan masih ada item aktif lain. Sesudah SO pun boleh
  // (keputusan owner) — syarat baris SO (barangnya belum dikirim) diperiksa server dan alasannya tampil di modal.
  // G1-H — data lama: telanjur "Dikirim" saat kiriman pertama, padahal pesanan penjualannya baru terkirim sebagian.
  const telanjur = order.status === "shipped" && order.chain?.so?.status === "partially_shipped";
  const cancelOpen = canCancelItem && (telanjur || !ITEM_CANCEL_BLOCKED.includes(order.status)) && activeCount > 1;
  const [cancelDlg, setCancelDlg] = useState(null);
  const [cancelReason, setCancelReason] = useState("");

  const submitCancel = async () => {
    setBusy(true); setErr("");
    try {
      const r = await axios.post(`${API}/special-orders/${order.id}/items/${cancelDlg.id}/cancel`, { reason: cancelReason.trim() });
      setCancelDlg(null); setCancelReason("");
      onItemCancelled && onItemCancelled(r.data);
    } catch (e) { setErr(e.response?.data?.detail || e.message); }
    finally { setBusy(false); }
  };

  const submit = async () => {
    setBusy(true); setErr("");
    try {
      const r = await axios.post(`${API}/special-orders/${order.id}/redesign`, { item_id: dlg.item_id || "", reason });
      setDlg(null); setReason(""); onCreated && onCreated(r.data);
    } catch (e) { setErr(e.response?.data?.detail || e.message); }
    finally { setBusy(false); }
  };

  const batal = items.filter((i) => i.status === "cancelled").length;
  if (!items.length && !legacyRedesign && !ref.number && !(order.redesigns || []).length) return null;
  return (
    <Kotak testId={hp ? "m-od-items" : "special-order-items-panel"} className={hp ? "" : "mb-3"}>
      {ref.number && (
        <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="special-order-redesign-of">
          Ubah motif dari <b className="text-kn-text">{ref.number}</b>, motif asal <b className="text-kn-text">{ref.design_code || "tanpa kode"}</b>{ref.reason ? `: ${ref.reason}` : ""}
        </p>
      )}
      {batal > 0 && <p className="mb-2 text-fs-12 text-kn-text-2">{items.length - batal} aktif, {batal} batal</p>}
      <div className="divide-y divide-kn-divider">
        {items.map((it, i) => <ItemLine key={it.id || i} it={it} order={order} nilai={nilai[it.id || ""]} tahap={it.status === "cancelled" ? null : tahapDari(lacak, it.id)}
          id={hp ? `m-od-item-${i}` : `special-order-item-${it.line_no}`} idWarna={hp ? `m-od-item-colors-${i}` : `special-order-item-colors-${it.line_no}`}
          canEdit={canEdit} onRedesign={() => { setDlg({ item_id: it.id, label: it.description }); setErr(""); }}
          canCancel={cancelOpen && it.status !== "cancelled"} onCancel={() => { setCancelDlg(it); setCancelReason(""); setErr(""); }} />)}
      </div>
      {!items.length && <TahapBarang tahap={tahapDari(lacak, "")} />}
      {legacyRedesign && canEdit && (
        <Button kecil icon={GitBranch} className="mt-1" testId="special-order-redesign-legacy" onClick={() => setDlg({ item_id: "", label: order.title })}>Ubah motif</Button>
      )}
      {(order.redesigns || []).length > 0 && (
        <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="special-order-redesigns">Pesanan ubah motif: {(order.redesigns || []).map((r) => r.number).join(", ")}</p>
      )}
      {dlg && (
        <FormModal open size="sm" icon={GitBranch} title="Ubah motif" error={err}
          subtitle={`${dlg.label || "Barang ini"}. Dibuat sebagai pesanan khusus baru dengan foto yang sama; pesanan ini tidak berubah.`}
          onClose={() => setDlg(null)} onSubmit={submit} busy={busy} submitDisabled={reason.trim().length < 5}
          submitLabel="Buat pesanan ubah motif" testId="redesign-modal" submitTestId="redesign-submit">
          <textarea className="textarea w-full" rows={3} data-testid="redesign-reason" value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder="Apa yang diubah dan alasannya" />
        </FormModal>
      )}
      {cancelDlg && (
        <FormModal open size="sm" icon={Ban} title={`Batalkan barang ${cancelDlg.line_no}`} error={err}
          subtitle={`${cancelDlg.description || "—"}, ${formatQty(cancelDlg.quantity)} ${cancelDlg.unit}. Desain, sample, dan pembelian barang ini yang belum berjalan ikut dibatalkan`
            + (order.linked_sales_order_id ? `, begitu juga barisnya di pesanan ${order.linked_sales_order_number || "penjualan"}` : "") + ". Barang lain tidak berubah."}
          onClose={() => setCancelDlg(null)} onSubmit={submitCancel} busy={busy} submitDisabled={cancelReason.trim().length < 5}
          submitLabel="Batalkan barang" testId="od-item-cancel-modal" submitTestId="od-item-cancel-submit">
          <textarea className="textarea w-full" rows={3} data-testid="od-item-cancel-reason" value={cancelReason}
            onChange={(e) => setCancelReason(e.target.value)} placeholder="Alasan pembatalan" />
        </FormModal>
      )}
    </Kotak>
  );
}

function ItemLine({ it, order, nilai, tahap, id, idWarna, canEdit, onRedesign, canCancel, onCancel }) {
  const dr = it.design_request;
  const off = it.status === "cancelled";
  const foto = fotoBarang(order, it.id);
  const kain = [KAIN[it.fabric_type], it.gramasi && `${formatQty(it.gramasi)} gsm`, it.lebar && `lebar ${formatQty(it.lebar)} cm`].filter(Boolean).join(", ");
  const minta = [...new Set((it.request_types || []).map((t) => DIMINTA[t] || t))].join(", ");
  const dokumen = [dr && `Desain ${dr.number} (${docStatus(dr.status)})`, ...(it.samples || []).map((s) => s.number)].filter(Boolean).join(" · ");
  return (
    <div className="py-3 first:pt-0 last:pb-0 lg:grid lg:grid-cols-2 lg:gap-x-10" data-testid={id}>
      <div className="min-w-0">
        <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
          <div className="min-w-0 flex-1">
            <p className={`break-words text-fs-14 font-semibold ${off ? "text-kn-text-2 line-through" : "text-kn-text"}`}>{it.line_no ? `${it.line_no}. ` : ""}{it.description || "—"}</p>
            <p className="text-fs-13 text-kn-text">{formatQty(off ? it.quantity : nilai?.quantity ?? it.quantity)} {nilai?.unit || it.unit}{minta && ` · ${minta}`}{Number(it.target_price) > 0 && ` · target ${formatCurrency(it.target_price)}/${it.unit}`}</p>
            {nilai && (off ? nilai.keterangan : nilai.line_total > 0) && (
              <p className="break-words text-fs-13 tabular-nums text-kn-text" data-testid={`${id}-value`}>
                {off ? nilai.keterangan : `${formatCurrency(nilai.line_total)}${nilai.keterangan ? ` · ${nilai.keterangan}` : ""}`}</p>
            )}
            {(it.source_label || kain) && <p className="break-words text-fs-12 text-kn-text-2" data-testid={`${id}-source`}>{[it.source_label, kain].filter(Boolean).join(" · ")}</p>}
            {it.notes && <p className="break-words text-fs-12 text-kn-text-2">{it.notes}</p>}
            {off && (
              <p className="text-fs-12 font-semibold text-kn-danger-text" data-testid={`special-order-item-cancelled-${it.line_no}`}>
                Dibatalkan{it.cancelled_by ? ` oleh ${it.cancelled_by}` : ""}{it.cancelled_at ? `, ${formatDate(it.cancelled_at)}` : ""}: {it.cancel_reason}
              </p>
            )}
          </div>
          <div className="flex items-center gap-1">
            {canEdit && it.can_redesign && <Button kecil icon={GitBranch} testId={`special-order-item-redesign-${it.line_no}`} onClick={onRedesign}>Ubah motif</Button>}
            {canCancel && <Button kecil icon={Ban} testId={`special-order-item-cancel-${it.line_no}`} onClick={onCancel}>Batalkan barang</Button>}
          </div>
        </div>
        <WantedColors colors={it.color_targets} testId={idWarna} className="mt-1.5" />
        {foto.length > 0 && <div className="mt-2"><AttachmentGallery size={64} testId={`${id}-foto`} items={foto.map((f) => alamatFoto(order, f))} /></div>}
      </div>
      {tahap ? <TahapBarang tahap={tahap} testId={`${id}-tahap`} /> : dokumen && <p className="mt-1 text-fs-12 text-kn-text-2" data-testid={`${id}-links`}>{dokumen}</p>}
    </div>
  );
}
