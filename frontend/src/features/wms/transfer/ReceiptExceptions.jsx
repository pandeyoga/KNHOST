/** P03 — masalah transfer (hilang, roll salah, rusak, aturan): lapor dengan alasan, pemegang izin wms.approve menyelesaikan. */
import { useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { askReason } from "../../../services/confirmService";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatDateTime } from "../../../utils/formatters";   // FIX-8 (G-OUT-01) — waktu WIB

const KIND = { missing: "Tidak tiba", wrong_roll: "Roll salah", damaged: "Rusak", rule_violation: "Aturan gudang", other: "Lainnya" };
const HASIL = { return_to_source: "Dikembalikan ke gudang asal", close_note: "Ditutup dengan catatan",
  received: "Rollnya ternyata tiba dan diterima", received_hold: "Diterima dengan pengecualian aturan" };

export default function ReceiptExceptions({ transfer, data, open, isSup, rolls = [], onDone }) {
  const [rollId, setRollId] = useState("");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const transit = rolls.filter((r) => r.state === "in_transit");

  const reportMissing = async () => {
    setErr("");
    try {
      const r = await axios.post(`${API}/transfers/${transfer.id}/exceptions`, { kind: "missing", roll_id: rollId, reason });
      setReason(""); setRollId(""); onDone(r.data.summary);
    } catch (e) { setErr(apiErrorText(e, "Laporan belum tersimpan.")); }
  };
  const resolve = async (exc, action) => {
    const why = await askReason({
      title: action === "return_to_source" ? "Kembalikan roll ke gudang asal?" : "Tutup masalah ini dengan catatan?",
      message: action === "return_to_source" ? "Roll keluar dari perjalanan dan kembali tercatat di gudang asal dan tetap disisihkan untuk pesanannya." : "Masalah ini ditutup dan catatannya tersimpan.",
      reasonLabel: "Alasan", confirmLabel: "Simpan", testId: `exc-resolve-confirm-${exc.id}` });
    if (why === null) return;
    setErr("");
    try {
      const r = await axios.post(`${API}/transfers/${transfer.id}/exceptions/${exc.id}/resolve`, { action, reason: why });
      onDone(r.data.summary);
    } catch (e) { setErr(apiErrorText(e, "Penyelesaian belum tersimpan.")); }
  };

  const daftar = data.exceptions || [];
  if (!daftar.length && !(open && transit.length)) return null;
  return (
    <div data-testid="transfer-exceptions" className="grid gap-2">
      <h4 className="font-bold">Masalah saat menerima{data.open_exceptions ? `, ${data.open_exceptions} belum selesai` : ""}</h4>
      {daftar.length > 0 && (
        <ResponsiveTable testId="transfer-exc" rows={daftar} rowKey="id" rowTestId={(e) => `transfer-exc-${e.id}`}
          actions={isSup && daftar.some((e) => e.status === "open") ? (e) => (e.status !== "open" ? null
            : !["missing", "rule_violation"].includes(e.kind) ? <Button kecil testId={`exc-close-${e.id}`} onClick={() => resolve(e, "close_note")}>Tutup dengan catatan</Button>
              : e.roll_id ? <Button kecil testId={`exc-return-${e.id}`} onClick={() => resolve(e, "return_to_source")}>Kembalikan ke gudang asal</Button> : null) : undefined}
          columns={[
            { key: "roll_no", header: "Roll", mobile: "title", render: (e) => <b>{e.roll_no || e.code}</b> },
            { key: "kind", header: "Masalah", mobile: "subtitle", render: (e) => KIND[e.kind] || "Lainnya" },
            { key: "reason", header: "Keterangan", wrap: true, mobileWrap: true },
            { key: "by", header: "Dilaporkan", render: (e) => [e.by, formatDateTime(e.at)].filter(Boolean).join(", ") },
            { key: "status", header: "Penyelesaian", wrap: true, mobileWrap: true, render: (e) => (e.status === "open" ? "Belum selesai" : [HASIL[e.resolution] || "Selesai", e.resolved_by, e.resolution_reason].filter(Boolean).join(", ")) },
          ]} />
      )}
      {open && transit.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <KNSelect data-testid="exc-missing-roll" value={rollId} onValueChange={setRollId} aria-label="Roll yang tidak tiba" className="field"
            options={[{ value: "", label: "Roll yang tidak tiba" }, ...transit.map((r) => ({ value: r.roll_id, label: r.roll_no }))]} />
          <input data-testid="exc-missing-reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Keterangan, wajib diisi" aria-label="Keterangan roll tidak tiba"
            className="field flex-1" />
          <Button testId="exc-missing-submit" disabled={!rollId || !reason.trim()} title={!reason.trim() ? "Isi keterangannya dulu" : undefined} onClick={reportMissing}>Laporkan hilang</Button>
        </div>
      )}
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="transfer-exc-error" />
    </div>
  );
}
