/**
 * PREP-D1 — riwayat lintasan gate U300 V2: hasil berwarna (Hijau/Kuning/Merah/Batal), daftar alasan (reason_codes,
 * istilah Indonesia), hitungan cocok/sisa/lain/lemah/latar, tindak lanjut & unduh bukti. Antrean periksa lengkap
 * (PREP-D2) = `GateReviewQueue` di Monitor Gerbang; lintasan merah hanya bisa diakui pemegang izin approve.
 * PREP-H — status transaksi gudang lintasan (pekerja latar: menunggu/diproses/selesai/gagal + jadwal ulang).
 */
import { useState } from "react";
import { canCurrent } from "../../config/roles";
import Button from "../../components/Button";
import ResponsiveTable from "../../components/ResponsiveTable";
import EmptyState from "../../components/EmptyState";
import { Pill } from "./rfidShared";
import { LEVEL_COLOR, reasonText, txnStateInfo, verdictInfo } from "./u300Labels";
import { formatDateTime, formatTime } from "../../utils/formatters";   // FIX-8 (G-OUT-01) — waktu WIB

function Reasons({ decision }) {
  const items = (decision?.reasons || []).filter((r) => r.level !== "INFO" || decision.verdict === "CANCELLED");
  const codes = items.length ? items : (decision?.reason_codes || []).map((code) => ({ code, level: "INFO" }));
  const seen = new Set();
  return (
    <ul className="space-y-0.5" data-testid="u300-reasons">
      {codes.filter((r) => (seen.has(r.code) ? false : seen.add(r.code))).slice(0, 6).map((r) => (
        <li key={r.code} className="flex items-center gap-1">
          <Pill color={LEVEL_COLOR[r.level] || "gray"}>{r.level === "RED" ? "pelanggaran" : r.level === "REVIEW" ? "periksa" : "info"}</Pill>
          <span className="text-fs-12 text-kn-neutral">{reasonText(r.code)}</span>
        </li>
      ))}
    </ul>
  );
}

function Counts({ c }) {
  if (!c) return null;
  return (
    <span className="text-fs-12 text-kn-neutral">
      cocok {c.matched}, sisa dokumen {c.pending}
      {c.extra ? `, di luar dokumen ${c.extra}` : ""}{c.unknown ? `, asing ${c.unknown}` : ""}
      {c.weak ? `, lemah ${c.weak}` : ""}{c.background ? `, latar ${c.background}` : ""}
    </span>
  );
}

export default function U300PassageList({ passages, busy, onAcknowledge, onEvidence, page }) {
  const [notes, setNotes] = useState({});
  if (!passages?.length) {
    return <EmptyState compact testId="u300-passages-empty" title="Belum ada lintasan tercatat." />;
  }
  return (
    <div className="space-y-2">
      <ResponsiveTable testId="u300-passages" rows={passages} rowKey="local_passage_id" rowTestId={(p) => `u300-passage-${p.local_passage_id}`} what="riwayat lintasan" columns={[
        { key: "created_at", header: "Waktu", mobile: "title", render: (p) => <><b>{formatDateTime(p.created_at)}</b>
          {p.simulated && <span className="block"><Pill color="purple">simulasi</Pill></span>}
          {p.decision?.sources?.length > 0 && <span className="block text-fs-12 text-kn-text-2">{p.decision.sources.map((s) => s.display_ref).join(", ")}</span>}</> },
        { key: "verdict", header: "Hasil", mobile: "badge", wrap: true, lebar: 180, render: (p) => {
          const v = verdictInfo(p.decision, p.state); const t = txnStateInfo(p);
          return <><Pill color={v.color} testId={`u300-verdict-${p.local_passage_id}`}>{v.short}</Pill>
            {p.decision?.verdict === "REVIEW" && <span className="block text-fs-12 text-kn-warning-text">barang jalan · gate tidak terkunci</span>}
            {p.decision?.binding_mode === "auto" && <span className="block text-fs-12 text-kn-text-2">dokumen cocok otomatis</span>}
            {t && <span className="mt-0.5 block" data-testid={`u300-txn-${p.local_passage_id}`}><Pill color={t.color}>{t.label}</Pill>
              {p.gate_txn_state === "error" && !p.gate_txn_gave_up && p.gate_txn_next_at && (
                <span className="block text-fs-12 text-kn-text-2">diulang {formatTime(p.gate_txn_next_at)}{p.gate_txn_attempts ? `, percobaan ${p.gate_txn_attempts}` : ""}</span>)}
            </span>}</>;
        } },
        { key: "reasons", header: "Alasan", wrap: true, mobileWrap: true, lebar: 260, render: (p) => <Reasons decision={p.decision} /> },
        { key: "counts", header: "Roll", wrap: true, mobileWrap: true, lebar: 170, render: (p) => <Counts c={p.decision?.counts} /> },
        { key: "tindak", header: "Tindak lanjut", wrap: true, mobileWrap: true, lebar: 230, render: (p) => {
          const id = p.local_passage_id;
          const canAck = p.decision && p.decision.verdict !== "GREEN" && p.decision.verdict !== "CANCELLED" && !p.acknowledged
            && (p.decision.verdict !== "RED" || canCurrent("wms", "approve"));
          return (
            <div className="space-y-1">
              {canAck && <>
                <input aria-label={`Catatan pemeriksaan ${id}`} placeholder="Hasil pemeriksaan" value={notes[id] || ""}
                  onChange={(e) => setNotes({ ...notes, [id]: e.target.value })} className="field w-full" />
                <Button kecil testId={`u300-ack-${id}`} disabled={busy || (notes[id] || "").trim().length < 5} onClick={() => onAcknowledge(p, notes[id])}>Catat pemeriksaan</Button></>}
              {p.acknowledged && <span className="block text-kn-success-text">Sudah diperiksa</span>}
              {p.latch_release && !p.acknowledged && <span className="block text-kn-text-2">Kunci gerbang sudah dilepas</span>}
              <Button jenis="teks" kecil disabled={busy} onClick={() => onEvidence(p)}>Unduh bukti</Button>
            </div>
          );
        } },
      ]} />
      <div className="flex flex-wrap gap-2">
        <Button kecil disabled={busy || !page.canPrev} onClick={page.prev}>Lebih baru</Button>
        <Button kecil disabled={busy || !page.canNext} onClick={page.next}>Lebih lama</Button>
        {page.canPrev && <Button kecil jenis="teks" disabled={busy} onClick={page.reset}>Kembali ke terbaru</Button>}
      </div>
    </div>
  );
}
