/**
 * Draf perintah simpan yang disiapkan sistem sesudah pemeriksaan lulus atau barang diterima (PREP-C, keputusan pemilik 8 Nov 2026).
 * Petugas mengecek isi dan tujuannya lalu menerbitkan. Draf tidak mengunci stok; roll yang tag/labelnya belum dicek ditandai
 * belum siap. Yang siap bisa diterbitkan dulu, sisanya tetap draf.
 */
import { useState } from "react";
import { Send, Trash2, Wand2 } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import ExportMenu from "../../components/ExportMenu";   // FIX-4: tombol baku Unduh (Excel/CSV, Pusat Export)
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import LoadingLine from "../../components/LoadingLine";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import axios, { API } from "../../services/apiClient";
import { askReason, askConfirm } from "../../services/confirmService";
import { notifySuccess } from "../../utils/feedback";
import { formatQty } from "../../utils/formatters";
import { draftReadiness, purposeLabel } from "./putawayUtils";

export default function PutawayDraftsPanel({ drafts = [], whId, onChanged }) {
  const [openId, setOpenId] = useState("");
  const [detail, setDetail] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const run = async (fn, ok) => {
    setBusy(true); setError(null);
    try { const r = await fn(); if (ok) notifySuccess("Tersimpan", ok(r)); await onChanged?.(); return r; }
    catch (e) { setError(e); return null; } finally { setBusy(false); }
  };
  const loadDetail = async (id) => {
    const r = await run(() => axios.get(`${API}/putaway-orders/${id}`).then((x) => x.data));
    if (r) setDetail(r);
  };
  const buka = async (d) => { setOpenId(d.id); setDetail(null); await loadDetail(d.id); };
  const tutup = () => { setOpenId(""); setDetail(null); setError(null); };
  const prepare = () => run(() => axios.post(`${API}/putaway-orders/auto-draft`, { from_warehouse_id: whId }).then((x) => x.data),
    (r) => (r.drafts.length ? `${r.drafts.length} draf disiapkan.` : "Tidak ada roll baru untuk dibuatkan draf.")
      + ((r.unrouted || []).length ? ` ${r.unrouted.length} roll tanpa tujuan yang cocok.` : ""));
  const patch = async (id, body) => {
    const r = await run(() => axios.patch(`${API}/putaway-orders/${id}/draft`, body).then((x) => x.data), () => "Draf diperbarui.");
    if (r) setDetail(r);
  };
  const publish = async (d, split) => {
    const r = await run(() => axios.post(`${API}/putaway-orders/${d.id}/publish`, { split_unready: split }).then((x) => x.data),
      (o) => `${o.pa_number} diterbitkan, ${o.item_count} roll siap dikirim.`);
    if (r) tutup();
  };
  const cancel = async (d) => {
    const why = await askReason({ title: `Batalkan draf ${d.pa_number}?`, message: "Roll tetap di gudang asal dan bisa dibuatkan perintah lagi.",
      confirmLabel: "Batalkan draf", reasonMinLength: 5, testId: "pa-draft-cancel-dialog" });
    if (!why) return;
    if (await run(() => axios.post(`${API}/putaway-orders/${d.id}/cancel-draft`, { reason: why.trim() }), () => "Draf dibatalkan.")) tutup();
  };
  const removeRoll = async (d, it) => {
    if (await askConfirm({ title: `Keluarkan ${it.roll_no} dari draf?`, confirmLabel: "Keluarkan", testId: "pa-draft-remove-dialog" })) {
      await patch(d.id, { remove_roll_ids: [it.roll_id] });
    }
  };

  const belumSiap = error?.response?.status === 409 && error?.response?.data?.detail?.code === "PA_DRAFT_NOT_READY" ? error.response.data.detail : null;
  const galat = error && (belumSiap
    ? <ErrorNotice testId="pa-drafts-not-ready" onDismiss={() => setError(null)}
        message={`${belumSiap.message} ${(belumSiap.rolls || []).slice(0, 6).map((x) => `${x.roll_no}: ${x.reason}`).join(". ")}`} />
    : <ErrorNotice message={error} onDismiss={() => setError(null)} testId="pa-drafts-error" />);
  const d = drafts.find((x) => x.id === openId);
  const rd = detail ? draftReadiness(detail) : { ready: 0, notReady: 0, inspection: 0 };
  return (
    <section className="space-y-2" data-testid="pa-drafts">
      <ListToolbar testId="pa-drafts-bar" actions={(
        <>
          {whId && <Button icon={Wand2} testId="pa-drafts-prepare" sibuk={busy && !openId} onClick={prepare}>Siapkan draf</Button>}
          <ExportMenu dataset="putaway_orders" label="draf-putaway" scope="work" testId="pa-drafts-export"
            filters={[["status", "eq", "draft"], whId && ["from_warehouse_id", "eq", whId]]} sort={[{ key: "created_at", dir: "desc" }]} />
        </>
      )}>
        <h3 className="text-fs-14 font-bold">Draf otomatis ({formatQty(drafts.length)})</h3>
      </ListToolbar>
      {!openId && galat}
      <ResponsiveTable testId="pa-drafts-list" rows={drafts} rowTestId={(x) => `pa-draft-${x.id}`} what="draf" onRowClick={buka} activeKey={openId}
        empty="Belum ada draf. Draf dibuat otomatis sesudah pemeriksaan lulus atau barang diterima; bisa dimatikan di Pengaturan."
        actions={(x) => <Button kecil testId={`pa-draft-toggle-${x.id}`} onClick={() => buka(x)}>Cek</Button>}
        columns={[
          { key: "pa_number", header: "Nomor", render: (x) => <b>{x.pa_number}</b> },
          { key: "rute", header: "Dari dan ke", mobile: "subtitle", lebar: 320, render: (x) => `${x.from_warehouse_name || ""} → ${x.to_warehouse_name || ""}` },
          { key: "rolls", header: "Roll", align: "right", mobile: "amount", render: (x) => `${formatQty(x.item_count)} roll` },
          { key: "purpose", header: "Tujuan", render: (x) => purposeLabel(x.purpose) },
          { key: "asal", header: "Asal", render: (x) => x.auto?.trigger?.number },
        ]} />
      {d && (
        <DetailPopup open onClose={tutup} testId="pa-draft-detail" title={d.pa_number}
          badges={detail && <StatusBadge tone={rd.notReady ? "warning" : "success"} testId={`pa-draft-readiness-${d.id}`}>{rd.notReady ? `${rd.ready} siap, ${rd.notReady} belum` : `${rd.ready} siap`}</StatusBadge>}
          subtitle={`Dari ${d.from_warehouse_name || "gudang asal"}, ${d.item_count} roll`}
          footer={detail && (
            <>
              <Button jenis="bahaya" testId={`pa-draft-cancel-${d.id}`} disabled={busy} onClick={() => cancel(d)}>Batalkan draf</Button>
              {rd.notReady > 0
                ? <Button jenis="utama" icon={Send} testId={`pa-draft-publish-ready-${d.id}`} disabled={rd.ready === 0} sibuk={busy} onClick={() => publish(d, true)}>Terbitkan {rd.ready} yang siap</Button>
                : <Button jenis="utama" icon={Send} testId={`pa-draft-publish-${d.id}`} disabled={rd.ready === 0} sibuk={busy} onClick={() => publish(d, false)}>Terbitkan</Button>}
            </>
          )}>
          {galat}
          {!detail ? !error && <LoadingLine testId="pa-draft-loading" /> : (
            <div className="space-y-3 text-fs-13" data-testid={`pa-draft-detail-${d.id}`}>
              {detail.inspection_warning && <p className="text-kn-warning-text">{detail.inspection_warning}</p>}
              <label className="block"><span className="field-label">Gudang tujuan</span>
                <KNSelect data-testid={`pa-draft-dest-${d.id}`} value={detail.to_warehouse_id} className="field w-full"
                  options={(detail.destination_options || []).map((o) => ({ value: o.warehouse_id, label: o.warehouse_name }))}
                  onValueChange={(v) => v && v !== detail.to_warehouse_id && patch(d.id, { to_warehouse_id: v })} />
              </label>
              {rd.notReady > 0 && <p className="text-kn-text-2">Roll yang belum siap tetap di draf ini sesudah yang siap diterbitkan.</p>}
              <ResponsiveTable testId="pa-draft-items" rows={detail.items || []} rowKey="roll_id" rowTestId={(i) => `pa-draft-item-${i.roll_id}`} what="roll" empty="Draf ini kosong."
                actions={(i) => <IconButton kecil icon={Trash2} label={`Keluarkan ${i.roll_no}`} testId={`pa-draft-remove-${i.roll_id}`} disabled={busy} onClick={() => removeRoll(d, i)} />}
                columns={[
                  { key: "roll_no", header: "Roll", render: (i) => <b>{i.roll_no}</b> },
                  { key: "sku", header: "Barang", mobile: "subtitle", lebar: 240, render: (i) => i.product_name || i.sku },
                  { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (i) => `${formatQty(i.qty)} ${i.unit || ""}` },
                  { key: "ready", header: "Kesiapan", mobile: "badge", render: (i) => <StatusBadge tone={i.ready ? "success" : "warning"}>{i.ready ? "Siap" : "Belum siap"}</StatusBadge> },
                  { key: "ket", header: "Keterangan", wrap: true, mobileWrap: true, render: (i) => [i.inspection_requested && "Minta inspeksi", !i.ready && i.block_reason].filter(Boolean).join(". ") },
                ]} />
            </div>
          )}
        </DetailPopup>
      )}
    </section>
  );
}
