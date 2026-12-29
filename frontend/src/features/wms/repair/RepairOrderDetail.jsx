/** UAT 24 Okt (P7) — rincian Perbaikan: kirim (roll keluar dari stok jual), terima hasil (qty hasil = susut, grade &
 *  dye lot baru, biaya aktual dikapitalisasi), batal. */
import { useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "@/services/confirmService";
import { can } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import DecimalInput from "../../../components/DecimalInput";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { formatCurrency, formatDateTime, formatQty, isMasked } from "../../../utils/formatters";
import { angkaKirim } from "../../../utils/isianTertutup";
import { openTrace } from "../../documents/trace/traceDeepLink";
import { teksBaku } from "../../../utils/decimalInput";
import RepairBillSection from "./RepairBillSection";

const TONE = { draft: "neutral", sent: "warning", done: "success", cancelled: "danger", returning: "warning" };   // returning: FIX-3b (FLW-OUT-11), batal saat barang di luar
/** Grade awal kotak "Grade baru". Grade lama yang tidak tampil untuk akun ini dibiarkan kosong: server memakai grade lamanya. */
export const gradeAwal = (ln) => ("grade_before" in ln ? ln.grade_before || "A" : "");
export const PILIHAN_GRADE_TETAP = "Tidak berubah";
const BASIS = { per_unit: "per satuan", per_roll: "per roll", lumpsum: "borongan" };

export function StatusPill({ ro }) {
  return <StatusBadge tone={TONE[ro.status] || "neutral"} label={ro.status_label || "Status lain"} testId={`repair-status-${ro.id}`} />;
}

/** Nama barang satu dokumen: barang pertama, lalu berapa barang lain. */
export const barangPerbaikan = (ro) => {
  const nama = [...new Set((ro.lines || []).map((l) => l.product_name || l.sku).filter(Boolean))];
  return nama.length ? `${nama[0]}${nama.length > 1 ? ` dan ${nama.length - 1} barang lain` : ""}` : "Belum ada barang";
};
/** Jumlah yang dikirim, dipisah per satuan (kg dan yard tidak dijumlahkan). */
export const jumlahPerbaikan = (ro) => {
  const per = {};
  (ro.lines || []).forEach((l) => { const u = l.unit || ""; per[u] = (per[u] || 0) + Number(l.qty_sent || 0); });
  return Object.entries(per).map(([u, n]) => `${formatQty(n)} ${u}`.trim()).join(", ") || "0";
};
export const ringkasPerbaikan = (ro) => [ro.kind_label, ro.partner_name, ro.target?.color_name && `warna tujuan ${ro.target.color_name}`,
  ro.target?.product_sku && `menjadi ${ro.target.product_sku}`].filter(Boolean).join(" · ");

export default function RepairOrderDetail({ ro, currentUser, onChanged }) {
  const perms = currentUser?.permissions;
  const { options } = useDomainEnums();
  const [recv, setRecv] = useState(null);   // { roll_id: {qty_out, grade, dye_lot} }
  const [cost, setCost] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const run = async (fn) => {
    setBusy(true); setErr("");
    try { onChanged?.((await fn()).data); setRecv(null); } catch (e) { setErr(apiErrorText(e, "Belum tersimpan. Coba lagi.")); } finally { setBusy(false); }
  };
  const startRecv = () => {
    setCost(isMasked(ro.cost_estimate) ? "" : teksBaku(ro.cost_estimate || 0));   // kosong = memakai perkiraan yang tersimpan
    setRecv(Object.fromEntries(ro.lines.map((ln) => [ln.roll_id, { qty_out: teksBaku(ln.qty_sent), grade: gradeAwal(ln), dye_lot: ro.target?.dye_lot || "" }])));
  };
  const cancel = async () => {
    const reason = await askReason({ title: `Batalkan ${ro.number}?`, message: ro.status === "sent" ? "Barangnya masih di luar. Roll baru bisa dijual lagi sesudah diterima kembali." : "", danger: true });
    if (reason) run(() => axios.post(`${API}/repair-orders/${ro.id}/cancel`, { reason }));
  };
  const kirim = async () => {
    if (await askConfirm({ title: `Kirim ${ro.number}?`, message: `${formatQty(ro.lines.length)} roll keluar dari stok jual sampai hasilnya diterima.`, confirmLabel: "Kirim", testId: "repair-send-confirm" }))
      run(() => axios.post(`${API}/repair-orders/${ro.id}/send`));
  };
  const isi = (ln, k) => (e) => { const v = e?.target ? e.target.value : e; setRecv((x) => ({ ...x, [ln.roll_id]: { ...x[ln.roll_id], [k]: v } })); };
  const selesai = ro.status === "done";
  const boleh = (a) => can(perms, "repair_order", a);
  const angka = [["Roll", `${formatQty(ro.lines.length)} roll, ${jumlahPerbaikan(ro)}`],
    [ro.actual_cost == null ? "Perkiraan biaya" : "Biaya", formatCurrency(ro.actual_cost ?? ro.cost_estimate), [BASIS[ro.cost?.basis], ro.cost?.rate ? formatCurrency(ro.cost.rate) : ""].filter(Boolean).join(" ")],
    ro.total_shrink != null && ["Susut", formatQty(ro.total_shrink)], ro.journal_number && ["Jurnal", ro.journal_number]].filter(Boolean);
  return (
    <div className="grid gap-4" data-testid="repair-detail">
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="repair-error" />
      <dl className="grid grid-cols-2 gap-3 text-fs-14 sm:grid-cols-4">
        {angka.map(([l, v, k]) => <div key={l}><dt className="text-fs-13 text-kn-text-2">{l}</dt><dd className="font-semibold">{v}</dd>{k && <dd className="text-fs-13 text-kn-text-2">{k}</dd>}</div>)}
      </dl>
      {(ro.peringatan_mutu || []).map((p) => <p key={p} className="notice-bar warning" data-testid="repair-peringatan-mutu"><span>{p}</span></p>)}
      <ResponsiveTable testId="repair-lines" rows={ro.lines} rowKey="roll_id" rowTestId={(ln) => `repair-line-${ln.roll_id}`} cardFields={8} columns={[
        { key: "roll_no", header: "Roll", mobile: "subtitle", render: (ln) => <b>{ln.roll_no}</b> },
        { key: "product_name", header: "Barang", mobile: "title", lebar: 200, render: (ln) => <span title={ln.sku}>{ln.product_name || ln.sku}</span> },
        { key: "qty_sent", header: "Dikirim", align: "right", render: (ln) => `${formatQty(ln.qty_sent)} ${ln.unit || ""}` },
        { key: "awal", header: "Grade dan lot awal", lebar: 160, render: (ln) => [ln.grade_before && `Grade ${ln.grade_before}`, ln.lot_before].filter(Boolean).join(", ") || "Tidak dicatat" },
        ...(recv ? [
          { key: "qty_out", header: "Hasil", align: "right", render: (ln) => <DecimalInput min="0" className="field !w-24 text-right" aria-label={`Hasil ${ln.roll_no}`} value={recv[ln.roll_id].qty_out} data-testid={`repair-recv-qty-${ln.roll_id}`} onChange={isi(ln, "qty_out")} /> },
          { key: "grade", header: "Grade baru", render: (ln) => <KNSelect className="field !w-28" value={recv[ln.roll_id].grade} options={options("grade")} placeholder={PILIHAN_GRADE_TETAP} searchable={false} data-testid={`repair-recv-grade-${ln.roll_id}`} onValueChange={isi(ln, "grade")} /> },
          { key: "dye_lot", header: "Lot celup baru", render: (ln) => <input className="field !w-28" aria-label={`Lot celup ${ln.roll_no}`} value={recv[ln.roll_id].dye_lot} placeholder={ln.lot_before || "Lot"} data-testid={`repair-recv-lot-${ln.roll_id}`} onChange={isi(ln, "dye_lot")} /> },
        ] : selesai ? [
          { key: "qty_out", header: "Hasil", align: "right", mobile: "amount", render: (ln) => `${formatQty(ln.qty_out)} ${ln.unit || ""}` },
          { key: "shrink", header: "Susut", align: "right", render: (ln) => formatQty(ln.shrink) },
          { key: "grade_after", header: "Grade dan lot baru", lebar: 160, render: (ln) => [ln.grade_after && `Grade ${ln.grade_after}`, ln.lot_after].filter(Boolean).join(", ") },
          { key: "result_roll_no", header: "Roll hasil", render: (ln) => `${ln.result_roll_no || ""}${ln.result_product_id && ln.result_product_id !== ln.product_id ? " (SKU baru)" : ""}` },
        ] : []),
      ]} />
      {recv && (
        <div className="flex flex-wrap items-end gap-3" data-testid="repair-receive-form">
          <label><span className="mb-1 block text-fs-13 font-semibold">Biaya sebenarnya (Rp)</span>
            <MoneyInput className="field !w-44" value={cost} onChange={(v) => setCost(v)} placeholder={isMasked(ro.cost_estimate) ? "Kosong = sesuai perkiraan" : ""} testId="repair-recv-cost" showPreview={false} /></label>
          <Button onClick={() => setRecv(null)}>Batal</Button>
          <Button jenis="utama" sibuk={busy} testId="repair-receive-submit"
            onClick={() => run(() => axios.post(`${API}/repair-orders/${ro.id}/receive`, {
              actual_cost: cost === "" ? null : angkaKirim(cost),
              lines: ro.lines.map((ln) => ({ roll_id: ln.roll_id, qty_out: Number(recv[ln.roll_id].qty_out || 0), grade: recv[ln.roll_id].grade, dye_lot: recv[ln.roll_id].dye_lot })) }))}>
            Simpan dan kembalikan ke stok</Button>
          <p className="w-full text-fs-13 text-kn-text-2">Selisih dengan yang dikirim dicatat sebagai susut. Biayanya masuk ke nilai roll hasil.</p>
        </div>)}
      <RepairBillSection ro={ro} currentUser={currentUser} busy={busy} run={run} />
      <div data-testid="repair-timeline">
        <h4 className="mb-1 text-fs-14 font-bold">Riwayat</h4>
        <ol className="grid gap-1 text-fs-13">{[...(ro.timeline || [])].reverse().map((t, i) => (
          <li key={i} className="flex gap-2"><span className="w-36 shrink-0 text-kn-text-2">{formatDateTime(t.at)}</span><span>{[t.note, t.by].filter(Boolean).join(", ")}</span></li>))}</ol>
        {ro.notes && <p className="mt-2 text-fs-13">Catatan: {ro.notes}</p>}
      </div>
      {!recv && (
        <div className="flex flex-wrap justify-end gap-2 border-t border-kn-divider pt-3">
          <Button jenis="teks" onClick={() => openTrace({ docType: "repair_order", docId: ro.id, number: ro.number })}>Jejak dokumen</Button>
          {["draft", "sent"].includes(ro.status) && boleh("cancel") && <Button jenis="bahaya" disabled={busy} onClick={cancel} testId="repair-cancel">Batalkan</Button>}
          {ro.status === "draft" && boleh("send") && <Button jenis="utama" sibuk={busy} onClick={kirim} testId="repair-send">Kirim barang</Button>}
          {ro.status === "sent" && boleh("receive") && <Button jenis="utama" onClick={startRecv} testId="repair-receive-open">Terima hasil</Button>}
          {ro.status === "returning" && boleh("receive") && <Button jenis="utama" sibuk={busy} testId="repair-receive-back"
            onClick={() => run(() => axios.post(`${API}/repair-orders/${ro.id}/receive-back`, {}))}>Terima barang kembali</Button>}
        </div>)}
    </div>
  );
}
