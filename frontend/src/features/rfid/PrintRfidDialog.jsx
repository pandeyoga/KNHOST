/**
 * Paket A + B (20 Des 2026, rancangan `docs/superpowers/specs/2026-12-20-paket-rfid-abcd-design.md`) — "Cetak label RFID".
 *
 * `PrintRfidDialog` = dialog KONFIRMASI sebelum job dibuat. Isinya dari simulasi tanpa efek
 * `POST /rfid/print-jobs/preview` (roll terpilih ATAU roll satu dokumen dalam urutan dokumen): jumlah label, gudang &
 * printer tujuan + statusnya (siap / connector mati / tidak ada printer RFID / jeda-kertas habis), antrean di depan, roll
 * yang dilewati beserta alasannya (chip sudah terbukti → Ganti tag; masih di antrean; bukan stok fisik), urutan cetak,
 * pratinjau label pertama (v3, profil printer), dan catatan "EPC baru dibuat & ditulis ke chip". Sesudah "Cetak N label
 * RFID" dialog berganti menjadi PANEL PROGRES job itu (tercetak x/N, gagal, perlu tindak lanjut; seketika).
 * `PrintRfidButton` = tombol di dokumen (PO, penerimaan, lot, sesi pendaftaran awal, roll potong) + tautan job terakhir
 * dokumen itu ("Label RFID: PJ00052 · 18/45") untuk membuka ulang panel progres. Tombol hanya untuk izin `wms.scan`.
 * KODE Task 8 (pemilik 22 Des) — `mode="retag"`: dialog yang sama untuk "Ganti tag (EPC baru)" MASSAL — simulasi
 * `POST /rfid/rolls/replace-tag/preview`, alasan + catatan wajib, `POST /rfid/rolls/replace-tag` = SATU job untuk semua
 * roll pilihan (satu tugas "Cek label cetak" di C5); catatan "EPC baru ditulis ke chip, label lama dicabut". Izin
 * `wms.approve` (sama dengan Ganti tag per roll).
 * G1-B (pemilik 23 Des) — "Printer tujuan": printer gudang mana pun; pratinjau dan job memakai printer yang dipilih.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, ListOrdered, Radio } from "lucide-react";
import DetailModal from "../../components/DetailModal";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import axios, { API } from "../../services/apiClient";
import { canCurrent } from "../../config/roles";
import LabelPreview from "./LabelPreview";
import PilihPrinter, { usePrinterTujuan } from "./PilihPrinter";
import { PrintJobDetail, PrintJobModal } from "./PrinterQueuePanel";
import { Pill, SectionCard, q } from "./rfidShared";
import { PRINTER_READINESS, PRINTER_STATE, PRINT_ACTION, REPLACE_REASONS, ageText, progressOf } from "./printerLabels";

function PrinterLine({ p }) {
  const [c, l] = !p.online ? ["red", "Connector tidak aktif"] : PRINTER_STATE[p.printer_state] || PRINTER_STATE.unknown;
  return (
    <li className="flex flex-wrap items-center gap-1.5" data-testid={`print-rfid-printer-${p.id}`}>
      <span className="font-semibold">{p.name || p.code}</span><Pill color={c}>{l}</Pill>
      <span className="text-[10.5px] text-[#6B6B73]">connector terlihat {ageText(p.last_heartbeat)}</span>
    </li>
  );
}

export default function PrintRfidDialog({ source = "", rollIds = null, title = "Cetak label RFID", onClose, onCreated,
  mode = "print", defaultReason = "damaged" }) {
  const retag = mode === "retag";   // KODE Task 8 — ganti tag (EPC baru) massal
  const [pv, setPv] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [jobId, setJobId] = useState(null);
  const [list, setList] = useState(false);
  const [reason, setReason] = useState(defaultReason);
  const [note, setNote] = useState("");
  const key = JSON.stringify(rollIds || []);
  const tujuan = usePrinterTujuan({ warehouseId: pv?.warehouse?.id || "", kind: "rfid_tag" });
  const { siap: printerSiap, printerId } = tujuan;
  const [memuat, setMemuat] = useState(true);
  const giliran = useRef(0);   // printer diganti cepat: hanya jawaban pratinjau terakhir yang dipakai
  const load = useCallback(async () => {
    const my = ++giliran.current;
    setErr(null); setMemuat(true);
    const ke = printerId ? { printer_id: printerId } : {};
    try {
      const { data } = retag ? await axios.post(`${API}/rfid/rolls/replace-tag/preview`, { roll_ids: JSON.parse(key), ...ke })
        : await axios.post(`${API}/rfid/print-jobs/preview`, { roll_ids: JSON.parse(key), source, ...ke });
      if (my === giliran.current) setPv(data);
    } catch (e) { if (my === giliran.current) { setPv(null); setErr(e); } }
    finally { if (my === giliran.current) setMemuat(false); }
  }, [key, source, retag, printerId]);
  useEffect(() => { if (printerSiap) load(); }, [load, printerSiap]);
  const create = async () => {
    setBusy(true); setErr(null);
    const ke = printerId ? { printer_id: printerId } : {};
    try {
      if (retag) {   // satu permintaan = SATU job berisi semua roll yang lolos (urutan pilihan)
        const { data } = await axios.post(`${API}/rfid/rolls/replace-tag`, { roll_ids: pv.print_roll_ids,
          reason_code: reason, note: note.trim(), ...ke });
        setJobId(data.job.id);
        onCreated?.(data.job);
      } else {
        const { data } = await axios.post(`${API}/rfid/print-jobs`, { roll_ids: pv.print_roll_ids, kind: "rfid_tag",
          source: source || pv.source || "", ...ke });
        setJobId(data.id);
        onCreated?.(data);
      }
    } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  if (jobId) {
    return (
      <DetailModal open onClose={onClose} size="xl" label="Progres cetak label RFID" testId="print-rfid-progress" showClose={false}>
        <PrintJobDetail jobId={jobId} onClose={onClose} />
      </DetailModal>
    );
  }
  const pr = pv?.printer || {};
  const [rc, rl] = PRINTER_READINESS[pr.state] || ["gray", "—"];
  const rows = (pv?.rows || []).filter((r) => r.action !== "skip");
  const canScan = canCurrent("wms", "scan");
  const canApprove = canCurrent("wms", "approve");
  const allowed = retag ? canApprove : canScan;
  const noteOk = !retag || note.trim().length >= 5;
  return (
    <DetailModal open onClose={onClose} size="lg" label={title} testId="print-rfid-dialog" showClose={false}>
      <SectionCard testId="print-rfid-confirm" title={`${title}${pv?.source_label ? ` — ${pv.source_label}` : ""}`}
        right={<button type="button" className="secondary-button btn-sm btn-hp" onClick={onClose} data-testid="print-rfid-close">Tutup</button>}>
        {err && <ErrorNotice message={err} onRetry={pv ? undefined : load} onDismiss={pv ? () => setErr(null) : undefined} testId="print-rfid-error" />}
        {!pv && !err && <p className="text-[12px] text-[#6B6B73]" data-testid="print-rfid-loading">Memeriksa roll, chip & printer…</p>}
        {pv && (
          <div className="space-y-2 text-[12px]">
            <div className="grid grid-cols-1 gap-1.5 rounded-lg bg-[#F7F7F9] p-2.5 sm:grid-cols-[90px_1fr]">
              <span className="text-[#6B6B73]">Gudang</span>
              <span className="font-semibold" data-testid="print-rfid-warehouse">{pv.warehouse ? `${pv.warehouse.name}${pv.warehouse.code ? ` (${pv.warehouse.code})` : ""}` : "—"}</span>
              <span className="text-[#6B6B73]">Printer</span>
              {tujuan.printer ? <PilihPrinter tujuan={tujuan} testId="print-rfid-tujuan" disabled={busy} /> : (
                <span><Pill color={rc} testId="print-rfid-printer-state">{rl}</Pill>
                  {(pr.printers || []).length > 0 && <ul className="mt-1 space-y-0.5">{pr.printers.map((p) => <PrinterLine key={p.id} p={p} />)}</ul>}</span>)}
              <span className="text-[#6B6B73]">Antrean</span>
              <span data-testid="print-rfid-queue">{pv.queue?.ahead_jobs ? `${pv.queue.ahead_jobs} job di depan · ${pv.queue.ahead_labels} label` : "Tidak ada job lain di depan"}</span>
            </div>
            {pr.warning && (!tujuan.printer || tujuan.printer.siap) && (   /* printer mati sudah diterangkan di pilihannya */
              <p className="flex items-start gap-1 rounded-lg bg-[#FFF4E5] px-2.5 py-1.5 font-semibold text-[#8C4A00]" data-testid="print-rfid-printer-warning">
                <AlertTriangle size={13} className="mt-0.5 shrink-0" /> {pr.warning} Job tetap boleh dibuat — label menunggu di antrean.</p>)}
            <div data-testid="print-rfid-summary">
              <p className="font-bold">{pv.requested} roll · {pv.print_count} label RFID akan dicetak</p>
              {pv.truncated && (
                <p className="font-semibold text-[#8C4A00]" data-testid="print-rfid-truncated">
                  {pv.requested} dari {pv.total} roll yang masih perlu label — cetak bertahap: sesudah job ini dibuat, buka lagi
                  untuk roll berikutnya.</p>)}
              {pv.scan_capped && (
                <p className="font-semibold text-[#C0341D]" data-testid="print-rfid-scan-capped">
                  Dokumen terlalu besar — hanya {pv.scan_cap} roll/baris pertama yang diperiksa; sisanya tidak tampil di
                  sini. Cetak bertahap atau dari Tag RFID › Cetak & Verifikasi.</p>)}
              {(pv.labelled > 0 || pv.in_queue > 0) && (
                <p className="text-[#6B6B73]" data-testid="print-rfid-doc-rest">
                  Roll lain dokumen ini tidak ditampilkan: {pv.labelled || 0} sudah berlabel RFID / chip terbukti
                  {pv.in_queue ? ` · ${pv.in_queue} masih di antrean cetak` : ""}.</p>)}
              {pv.print_count > 0 && !retag && <p className="text-[#1B7E3B]">✓ {pv.new_epc} EPC baru dibuat sistem · {pv.write_epc} EPC yang sudah ada ditulis ke chip
                {pv.retag > 0 && <span data-testid="print-rfid-retag"> · {pv.retag} roll kode produk diganti: ganti tag (EPC baru, label lama dicabut — dibuat sebagai job “Ganti tag”)</span>}</p>}
              {pv.print_count > 0 && retag && (
                <p className="text-[#1B7E3B]" data-testid="print-rfid-retag-summary">✓ {pv.retag} roll mendapat tag baru; tag lamanya berlaku sampai label barunya tercetak
                  {pv.new_epc > 0 ? ` · ${pv.new_epc} roll tanpa tag hidup mendapat EPC baru` : ""} · satu job, satu tugas cek di C5</p>)}
              {(pv.skip_groups || []).map((g) => (
                <p key={g.code} className="text-[#8C4A00]" data-testid={`print-rfid-skip-${g.code}`}>
                  – {g.count} dilewati: {g.label} ({g.roll_nos.join(", ")}{g.count > g.roll_nos.length ? ", …" : ""}) — {g.reason}</p>))}
            </div>
            {pv.blocked && <p className="rounded-lg bg-[#FBE9E7] px-2.5 py-1.5 font-semibold text-[#C0341D]" data-testid="print-rfid-blocked">{pv.blocked}</p>}
            {rows.length > 0 && (
              <div>
                <button type="button" className="flex items-center gap-1 text-[11.5px] font-semibold text-[#0058CC]" onClick={() => setList((x) => !x)}
                  data-testid="print-rfid-order-toggle"><ListOrdered size={12} /> Urutan cetak = urutan {rollIds?.length ? "pilihan" : "dokumen"} ({rows.length}) {list ? "▴" : "▾"}</button>
                {list && (
                  <ol className="mt-1 max-h-48 space-y-0.5 overflow-y-auto rounded border border-[#EFF0F2] p-1.5 text-[11.5px]" data-testid="print-rfid-order">
                    {rows.map((r, i) => (
                      <li key={r.roll_id} className="flex gap-2"><span className="w-6 text-right tabular-nums text-[#6B6B73]">{i + 1}</span>
                        <span className="font-semibold">{r.roll_no}</span>
                        <span className="min-w-0 flex-1 truncate text-[#6B6B73]">{r.product_name} · {q(r.qty)} {r.unit} · {r.lot}</span>
                        <span className="text-[10.5px] text-[#0058CC]">{PRINT_ACTION[r.action]}{r.epc_tail
                          ? (r.action === "retag" ? ` · lama …${r.epc_tail}` : ` …${r.epc_tail}`) : ""}</span></li>))}
                  </ol>)}
              </div>)}
            {pv.label_preview && (
              <div className="rounded-lg border border-[#EFF0F2] p-2" data-testid="print-rfid-label-preview">
                <div className="mb-1 text-[11.5px] font-semibold">Pratinjau label #1 {pv.label_preview.roll_no}
                  <span className="font-normal text-[#6B6B73]"> · profil {pv.label_preview.printer_name || "bawaan"} {pv.label_preview.dpi} dpi
                    {pv.label_preview.epc_pending ? " · EPC dibuat saat job dibuat" : ""}</span></div>
                <LabelPreview layout={pv.label_preview.layout} testId="print-rfid-label" />
              </div>)}
            <p className="text-[11px] text-[#6B6B73]" data-testid="print-rfid-note">{pv.note}</p>
            {retag && pv.can_create && (
              <div className="grid grid-cols-1 gap-2 rounded-lg border border-[#EFF0F2] p-2 sm:grid-cols-2" data-testid="print-rfid-retag-form">
                <label className="block">Alasan
                  <KNSelect data-testid="print-rfid-retag-reason" value={reason} onValueChange={setReason} options={REPLACE_REASONS} />
                </label>
                <label className="block">Catatan alasan (wajib)
                  <textarea className="field h-14 w-full" data-testid="print-rfid-retag-note" value={note} maxLength={500}
                    onChange={(e) => setNote(e.target.value)} placeholder="Mis. label LILYSA dicetak ulang per batch" />
                </label>
              </div>)}
            <div className="flex justify-end gap-1.5 pt-1">
              <button type="button" className="secondary-button btn-sm btn-hp" onClick={onClose} data-testid="print-rfid-cancel">Batal</button>
              <button type="button" className="primary-button btn-sm btn-hp" disabled={!pv.can_create || busy || memuat || !allowed || !noteOk} onClick={create}
                data-testid="print-rfid-confirm-btn"
                title={!allowed ? (retag ? "Butuh izin persetujuan gudang (wms.approve)" : "Butuh izin pindai gudang (wms.scan)")
                  : !noteOk ? "Isi catatan alasan (min. 5 huruf)" : undefined}>
                <Radio size={13} /> {busy ? "Membuat job…" : retag ? `Ganti tag ${pv.print_count} label` : `Cetak ${pv.print_count} label RFID`}</button>
            </div>
          </div>
        )}
      </SectionCard>
    </DetailModal>
  );
}

/** Tombol "Cetak label RFID" di dokumen + tautan job RFID terakhir dokumen itu (buka ulang panel progres). */
/** `lastJob` diberi (objek / null) = job terakhir sudah dimuat layar induk untuk banyak tombol sekaligus (review M-10:
 *  satu kueri `source_in` per layar) — tombol tidak memuat sendiri. `onCreated` = layar induk memuat ulang. */
export function PrintRfidButton({ source = "", rollIds = null, label = "Cetak label RFID", testId = "print-rfid",
  className = "secondary-button text-[11px]", disabled = false, title = "Cetak label RFID", lastJob, onCreated }) {
  const canScan = canCurrent("wms", "scan");
  const [open, setOpen] = useState(false);
  const [own, setLast] = useState(null);
  const [openJob, setOpenJob] = useState(null);
  const shared = lastJob !== undefined;
  const last = shared ? lastJob : own;
  useEffect(() => {
    if (shared || !source || !canScan || open) return undefined;
    let alive = true;
    axios.get(`${API}/rfid/print-jobs`, { params: { source, kind: "rfid_tag", limit: 1 } })
      .then((r) => { if (alive) setLast((r.data.jobs || [])[0] || null); }).catch(() => {});
    return () => { alive = false; };
  }, [source, canScan, open, shared]);
  if (!canScan) return null;
  const lp = last ? progressOf(last) : null;
  return (
    <>
      <button type="button" className={className} disabled={disabled} onClick={() => setOpen(true)} data-testid={testId}
        title="Konfirmasi dulu: jumlah label, printer tujuan, roll yang dilewati, pratinjau">
        <span className="flex items-center gap-1"><Radio size={11} /> {label}</span>
      </button>
      {last && (
        <button type="button" className="text-[10.5px] font-semibold text-[#0058CC] underline" onClick={() => setOpenJob(last.id)}
          data-testid={`${testId}-last`}>Label RFID: {last.job_number} · {lp.done}/{lp.total}</button>)}
      {open && <PrintRfidDialog source={source} rollIds={rollIds} title={title} onClose={() => setOpen(false)}
        onCreated={(j) => { setLast(j); onCreated?.(j); }} />}
      {openJob && <PrintJobModal jobId={openJob} onClose={() => setOpenJob(null)} />}
    </>
  );
}
