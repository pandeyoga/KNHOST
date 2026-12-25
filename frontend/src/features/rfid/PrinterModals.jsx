/**
 * PREP-F — pop-up printer label RFID (semua lewat `FormModal` baku):
 *  · ResolvePrintItemModal — keputusan atas label tidak pasti/gagal/bertentangan (izin approve, alasan + bukti wajib)
 *  · RollTagActionModal    — "Cetak ulang label" (izin cetak) vs "Ganti tag" (izin persetujuan). KODE Task 8 (ruling
 *                            R-T8a): keduanya menulis EPC BARU ke chip (label RFID = satu stiker berchip; teks saja =
 *                            chip kosong → bacaan nyasar). G1-B: tag lama tetap berlaku sampai label barunya tercetak,
 *                            baru dipensiunkan & tidak pernah dipakai ulang; printer tujuan boleh di gudang mana pun
 *  · PrinterProfileModal   — profil printer (dpi, offset, posisi inlay, laporan encode, orientasi, jenis label yang
 *                            diklaim) + pratinjau langsung. Ubah = izin `rfid_device.configure` (bukan nama peran).
 *  · CancelPrintItemsModal — PRN-ERP K-A: batalkan label yang BELUM dimulai printer (pembuatnya atau izin approve, alasan wajib)
 */
import { useEffect, useState } from "react";
import { Ban, ClipboardCheck, Printer, Settings2, Tag } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import axios, { API } from "../../services/apiClient";
import { canCurrent } from "../../config/roles";
import LabelPreview from "./LabelPreview";
import PilihPrinter, { usePrinterTujuan } from "./PilihPrinter";
import {
  EVIDENCE_TYPES, FOLLOW_UP_REASON, PRINTER_CAPABILITIES, REPLACE_REASONS,
  REPRINT_REASONS, RESOLVE_ACTIONS, RESULT_TEXT, actionsFor, cancellableItems, deviceReadText, epcTail, evidenceRequired,
} from "./printerLabels";

const errText = (e, f) => {
  const d = e?.response?.data?.detail;
  return (d && (d.message || (typeof d === "string" ? d : ""))) || f;
};

export function ResolvePrintItemModal({ row, onClose, onDone }) {
  const options = actionsFor(row).map((a) => ({ value: a, label: RESOLVE_ACTIONS[a] }));
  const [action, setAction] = useState(options[0]?.value || "");
  const [evidence, setEvidence] = useState(evidenceRequired(row?.kind, options[0]?.value) || "visual_check");
  const [ref, setRef] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const forced = evidenceRequired(row?.kind, action);
  useEffect(() => { if (forced) setEvidence(forced); }, [forced]);
  if (!row) return null;
  const submit = async () => {
    if (note.trim().length < 5) { setErr("Catatan alasan wajib diisi (min. 5 huruf)."); return; }
    setBusy(true); setErr("");
    try {
      const { data } = await axios.post(`${API}/rfid/print-jobs/${row.job_id}/items/${row.item_id}/resolve`,
        { action, note: note.trim(), evidence_type: evidence, evidence_ref: ref.trim() });
      onDone?.(data);
    } catch (e) { setErr(errText(e, "Gagal menyimpan keputusan.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} title={`Tinjau label ${row.roll_no || ""}`} icon={ClipboardCheck}
      subtitle={`${FOLLOW_UP_REASON[row.reason] || row.reason}, cetakan ${row.job_number}`} testId="print-resolve"
      onSubmit={submit} submitLabel="Simpan keputusan" busy={busy} error={err} submitTestId="print-resolve-submit"
      submitDisabled={note.trim().length < 5 || !action}>
      <div className="space-y-3 text-fs-12">
        <div className="text-fs-13" data-testid="print-resolve-facts">
          Kode tag <span className="font-mono">{row.epc || "belum ada"}</span>. Cetak {RESULT_TEXT[row.print_status] || "belum"}, chip {RESULT_TEXT[row.encode_status] || "belum"}.
          {row.evidence?.detail ? <div className="mt-1 text-kn-text-2">Bukti printer: {row.evidence.detail}</div> : null}
          {row.chip_written && (
            <div className="mt-1 font-semibold text-kn-danger-text" data-testid="print-resolve-chip-written">
              Chip sudah tertulis walau cetaknya gagal. Label fisiknya harus dimusnahkan supaya kode tag ini tidak beredar.</div>)}
          {row.kind === "rfid_tag" && row.reason !== "failed" && "device_read" in row && (
            <div className={`mt-1 ${row.device_read ? "text-kn-success-text" : "text-kn-warning-text"}`} data-testid="print-resolve-device-read">
              {deviceReadText(row)}</div>)}
        </div>
        <label className="block"><span className="field-label">Keputusan</span>
          <KNSelect className="field w-full" data-testid="print-resolve-action" value={action} onValueChange={setAction} options={options} />
        </label>
        <p className="text-fs-12 text-kn-text-2" data-testid="print-resolve-hint">
          {action === "confirm_success" && "Tag diaktifkan. Label RFID harus sudah terbaca alat: pindai di C5, menu Verifikasi cetak. Kode yang diketik/ditempel tidak dihitung."}
          {action === "confirm_failed" && "Label tidak sah dan kode tagnya tidak dipakai lagi. Roll kembali tanpa tag."}
          {action === "reprint" && "Label lama tidak sah dan kode tagnya tidak dipakai lagi. Cetakan baru dengan kode tag baru dibuat untuk roll ini."}
          {action === "close" && "Ditutup tanpa cetak ulang, misalnya rollnya sudah ditangani dengan cara lain."}
        </p>
        <label className="block"><span className="field-label">Bukti</span>
          <KNSelect className="field w-full" data-testid="print-resolve-evidence" value={evidence} onValueChange={setEvidence}
            options={forced ? EVIDENCE_TYPES.filter((o) => o.value === forced) : EVIDENCE_TYPES} />
        </label>
        <label className="block"><span className="field-label">Rujukan bukti (opsional)</span>
          <input className="field w-full" data-testid="print-resolve-ref" value={ref} maxLength={120}
            placeholder="No. sesi verifikasi / foto / catatan printer" onChange={(e) => setRef(e.target.value)} />
        </label>
        <label className="block"><span className="field-label">Catatan alasan</span>
          <textarea className="field h-16 w-full" data-testid="print-resolve-note" value={note} maxLength={500}
            onChange={(e) => setNote(e.target.value)} placeholder="Apa yang dicek dan hasilnya" />
        </label>
      </div>
    </FormModal>
  );
}

export function RollTagActionModal({ roll, mode: initialMode = "reprint", onClose, onDone }) {
  const canReplace = canCurrent("wms", "approve");
  const canReprint = canCurrent("wms", "print");
  const [mode, setMode] = useState(initialMode === "replace" && canReplace ? "replace" : canReprint ? "reprint" : "replace");
  const reasons = mode === "replace" ? REPLACE_REASONS : REPRINT_REASONS;
  const [reason, setReason] = useState(reasons[0].value);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [result, setResult] = useState(null);
  const tujuan = usePrinterTujuan({ warehouseId: roll?.warehouse_id || "", kind: "rfid_tag" });
  useEffect(() => { setReason((mode === "replace" ? REPLACE_REASONS : REPRINT_REASONS)[0].value); }, [mode]);
  if (!roll) return null;
  const modeOpts = [
    ...(canReprint ? [{ value: "reprint", label: "Cetak ulang label" }] : []),
    ...(canReplace ? [{ value: "replace", label: "Ganti tag" }] : []),
  ];
  const submit = async () => {
    if (note.trim().length < 5) { setErr("Catatan alasan wajib diisi (min. 5 huruf)."); return; }
    setBusy(true); setErr("");
    try {
      const url = mode === "replace" ? `${API}/rfid/rolls/${roll.roll_id || roll.id}/replace-tag`
        : `${API}/rfid/rolls/${roll.roll_id || roll.id}/reprint-label`;
      const { data } = await axios.post(url, { reason_code: reason, note: note.trim(),
        ...(tujuan.printerId ? { printer_id: tujuan.printerId } : {}) });
      const lama = (data.replaced || [])[0]?.old_epc;   // KODE Task 8 — cetak ulang roll ber-tag = ganti tag
      setResult(mode === "replace"
        ? `Cetakan ${data.job?.job_number} dibuat dengan kode tag baru ${data.new_tag?.epc}.${data.old_tag ? ` Tag lama ${data.old_tag.epc} berlaku sampai label baru tercetak.` : ""}`
        : `Cetakan ${data.job_number} dibuat. Kode tag baru ${epcTail((data.items || [])[0]?.epc)} ditulis ke chip.${lama ? ` Tag lama ${epcTail(lama)} berlaku sampai label baru tercetak.` : ""} Tempel label baru, lalu cabut label lama.`);
      onDone?.(data);
    } catch (e) { setErr(errText(e, "Gagal mengirim ke printer.")); } finally { setBusy(false); }
  };
  if (!modeOpts.length) return null;
  return (
    <FormModal open onClose={onClose} title={`Label & tag roll ${roll.roll_no || ""}`} icon={mode === "replace" ? Tag : Printer}
      subtitle={roll.epc ? `Kode tag sekarang ${roll.epc}` : "Roll belum punya tag aktif"} testId="roll-tag-action"
      onSubmit={result ? null : submit} submitLabel={mode === "replace" ? "Ganti tag" : "Cetak ulang label"}
      busy={busy} error={err} submitTestId="roll-tag-action-submit" cancelLabel={result ? "Tutup" : "Batal"}
      submitDisabled={note.trim().length < 5}>
      <div className="space-y-3 text-fs-12">
        <label className="block"><span className="field-label">Jenis tindakan</span>
          <KNSelect className="field w-full" data-testid="roll-tag-action-mode" value={mode} onValueChange={setMode} options={modeOpts} />
        </label>
        <p className="text-fs-13 text-kn-text-2" data-testid="roll-tag-action-hint">
          {mode === "replace"
            ? "Untuk tag yang rusak, hilang, atau salah tempel. Label baru memakai kode tag baru; tag lama berlaku sampai label barunya tercetak. Sesudah ditempel, cek lagi dengan alat genggam. Stok dan pemilik roll tidak berubah."
            : "Untuk tulisan label yang rusak, hilang, atau berubah. Labelnya satu stiker dengan chip, jadi kode tag baru ikut ditulis dan tag lama berlaku sampai label barunya tercetak. Tempel label baru, cabut label lama, lalu cek di C5, menu Cek label cetak. Stok dan pemilik roll tidak berubah."}
        </p>
        <PilihPrinter tujuan={tujuan} testId="roll-tag-action-printer" disabled={busy || Boolean(result)} />
        <label className="block"><span className="field-label">Alasan</span>
          <KNSelect className="field w-full" data-testid="roll-tag-action-reason" value={reason} onValueChange={setReason} options={reasons} />
        </label>
        <label className="block"><span className="field-label">Catatan alasan</span>
          <textarea className="field h-16 w-full" data-testid="roll-tag-action-note" value={note} maxLength={500}
            onChange={(e) => setNote(e.target.value)} />
        </label>
        {result && <div className="rounded-lg bg-kn-success-soft p-2 font-semibold text-kn-success-text" data-testid="roll-tag-action-result">{result}</div>}
      </div>
    </FormModal>
  );
}

export function CancelPrintItemsModal({ job, onClose, onDone }) {
  const pending = cancellableItems(job);
  // PRN-ERP M7 — job lama (item tanpa id/status) dibatalkan utuh: server melengkapi item lalu membatalkan semua yang menunggu.
  const legacy = pending.some((i) => !i.item_id);
  const [picked, setPicked] = useState(() => pending.map((i, n) => i.item_id || `lama-${n}`));
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [result, setResult] = useState(null);
  if (!job) return null;
  const all = picked.length === pending.length;
  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const submit = async () => {
    if (reason.trim().length < 5) { setErr("Alasan pembatalan wajib diisi (min. 5 huruf)."); return; }
    if (!picked.length) { setErr("Pilih minimal satu label."); return; }
    setBusy(true); setErr("");
    try {
      const { data } = await axios.post(`${API}/rfid/print-jobs/${job.id}/cancel`,
        { reason: reason.trim(), item_ids: all || legacy ? null : picked });
      const skip = (data.rejected || []).length;
      setResult(`${(data.cancelled || []).length} label dibatalkan${(data.retired_epcs || []).length ? `, ${data.retired_epcs.length} kode tag baru tidak dipakai lagi` : ""}${skip ? `, ${skip} label tidak bisa dibatalkan (sudah mulai dicetak)` : ""}.`);
      onDone?.(data);
    } catch (e) { setErr(errText(e, "Gagal membatalkan label.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} title={`Batalkan label ${job.job_number || ""}`} icon={Ban} testId="print-cancel"
      subtitle={`${pending.length} label belum dimulai printer`} onSubmit={result ? null : submit} submitLabel="Batalkan label"
      busy={busy} error={err} submitTestId="print-cancel-submit" cancelLabel={result ? "Tutup" : "Kembali"}
      submitDisabled={reason.trim().length < 5 || !picked.length}>
      <div className="space-y-3 text-fs-12">
        <p className="text-fs-13 text-kn-text-2" data-testid="print-cancel-hint">
          Label yang sedang dicetak atau sudah ada hasilnya tidak bisa dibatalkan. Roll yang punya tag lama tetap memakai tag lamanya;
          roll tanpa tag bisa dicetak lagi kapan saja.</p>
        <div className="max-h-48 space-y-1 overflow-y-auto" data-testid="print-cancel-items">
          {legacy && <p className="text-fs-12 text-kn-warning-text" data-testid="print-cancel-legacy">Cetakan lama: semua label yang menunggu dibatalkan sekaligus.</p>}
          {pending.map((i, n) => (
            <label key={i.item_id || `lama-${n}`} className="flex items-center gap-2 py-1">
              <input type="checkbox" checked={picked.includes(i.item_id || `lama-${n}`)} disabled={legacy}
                onChange={() => toggle(i.item_id || `lama-${n}`)} data-testid={`print-cancel-item-${i.item_id || `lama-${n}`}`} />
              <span className="font-semibold">{i.roll_no}</span>
              <span className="font-mono text-fs-12 text-kn-text-2">{epcTail(i.epc)}</span>
            </label>))}
        </div>
        <label className="block"><span className="field-label">Alasan pembatalan</span>
          <textarea className="field h-16 w-full" data-testid="print-cancel-reason" value={reason} maxLength={500}
            onChange={(e) => setReason(e.target.value)} placeholder="Mis. salah pilih roll" />
        </label>
        {result && <div className="rounded-lg bg-kn-success-soft p-2 font-semibold text-kn-success-text" data-testid="print-cancel-result">{result}</div>}
      </div>
    </FormModal>
  );
}

const DPI = [{ value: "203", label: "203 dpi (8 dot/mm)" }, { value: "300", label: "300 dpi (11,8 dot/mm)" }];
const ERROR_MODES = [{ value: "N", label: "Lanjut ke label berikut (N)" }, { value: "P", label: "Jeda printer (P)" },
  { value: "E", label: "Mode galat (E)" }];
// PRN-ERP I1 — "^RVE saja" tidak tersedia: tanpa EPC, balasan basi label sebelumnya bisa "mengonfirmasi" label VOID.
const REPORTS = [{ value: "hv", label: "Kode tag dibaca ulang (^RFR + ^HV)" },
  { value: "hv+rv", label: "Kode tag dibaca ulang + laporan tulis chip (^HV + ^RVE)" },
  { value: "none", label: "Tanpa laporan (chip selalu 'tidak pasti')" }];
// PRN-ERP K5 — ^PO (riset: CP30 bawaan rotasi 180°); kosong = setelan printer, tanpa ^PO di ZPL.
const ORIENTATIONS = [{ value: "", label: "Bawaan printer (tanpa ^PO)" }, { value: "N", label: "Normal (^PON)" },
  { value: "I", label: "Terbalik 180° (^POI)" }];
const NUM_FIELDS = [
  ["label_width_mm", "Lebar label (mm)"], ["label_height_mm", "Tinggi label (mm)"],
  ["offset_x_dots", "Geser kanan (dot, ^LH)"], ["offset_y_dots", "Geser bawah (dot, ^LH)"],
  ["label_top", "Label top (−120..120, ^LT)"], ["rfid_tries", "Percobaan encode (1–10)"],
  // PRN-ERP M13 — kalibrasi di layar (kosong = setelan printer); geser kiri negatif = ke kanan
  ["darkness", "Kehitaman (−30..30, ^MD; kosong = printer)"], ["print_speed", "Kecepatan (1–14, ^PR; kosong = printer)"],
  ["label_shift_dots", "Geser kiri (dot, ^LS −200..200)"],
];

export function PrinterProfileModal({ deviceId, canConfigure = false, onClose, onSaved }) {
  const [data, setData] = useState(null);
  const [p, setP] = useState(null);
  const [conn, setConn] = useState({ host: "", port: 9100, note: "" });
  const [caps, setCaps] = useState(["rfid"]);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    axios.get(`${API}/rfid/printers/${deviceId}/profile`).then((r) => {
      setData(r.data); setP(r.data.profile); setConn({ host: "", port: 9100, note: "", ...(r.data.connection || {}) });
      setCaps(r.data.capabilities && r.data.capabilities.length ? r.data.capabilities : ["rfid"]);
    }).catch((e) => setErr(errText(e, "Gagal memuat profil printer.")));
  }, [deviceId]);
  useEffect(() => {
    if (!p) return undefined;
    const t = setTimeout(() => {
      axios.post(`${API}/rfid/printers/label-preview`, { profile: p })
        .then((r) => { setPreview(r.data); setErr(""); })
        .catch((e) => setErr(errText(e, "Profil tidak valid.")));
    }, 300);
    return () => clearTimeout(t);
  }, [p]);
  const set = (k, v) => setP((x) => ({ ...x, [k]: v }));
  const setErrorMode = (v) => setP((x) => ({ ...x, rfid_error_mode: v, confirm_without_readback: false }));
  const toggleCap = (c) => setCaps((x) => (x.includes(c) ? x.filter((y) => y !== c) : [...x, c]));
  const save = async () => {
    if (!caps.length) { setErr("Pilih minimal satu jenis label yang dicetak printer ini."); return; }
    setBusy(true); setErr("");
    try {
      const { data: d } = await axios.put(`${API}/rfid/printers/${deviceId}/profile`,
        { profile: { ...p, confirm_without_readback: false }, connection: { ...conn, port: Number(conn.port) || 9100 },
          capabilities: caps });
      setData(d); onSaved?.(d);
    } catch (e) { setErr(errText(e, "Gagal menyimpan profil.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="lg" icon={Settings2} testId="printer-profile"
      title={`Profil printer ${data?.name || ""}`} subtitle={data ? `Nomor profil ${data.profile_key}` : "Memuat…"}
      onSubmit={canConfigure && p ? save : null} submitLabel="Simpan profil" busy={busy} error={err}
      submitTestId="printer-profile-save">
      {!p ? <div className="text-fs-12 text-kn-text-2">Memuat profil…</div> : (
        <div className="grid gap-3 text-fs-12 sm:grid-cols-2">
          {!canConfigure && <p className="sm:col-span-2 text-fs-12 text-kn-warning-text" data-testid="printer-profile-readonly">
            Mengubah profil butuh izin konfigurasi perangkat RFID; Anda melihat pratinjau.</p>}
          <fieldset className="sm:col-span-2 rounded-lg border border-kn-divider p-2" data-testid="printer-profile-caps">
            <legend className="px-1 text-fs-12 font-semibold">Jenis label yang dicetak printer ini</legend>
            {PRINTER_CAPABILITIES.map((c) => (
              <label key={c.value} className="flex items-start gap-2 py-0.5">
                <input type="checkbox" className="mt-0.5" data-testid={`printer-profile-cap-${c.value}`}
                  checked={caps.includes(c.value)} disabled={!canConfigure} onChange={() => toggleCap(c.value)} />
                <span>{c.label}<span className="block text-fs-12 text-kn-text-2">{c.hint}</span></span>
              </label>))}
          </fieldset>
          <label className="block"><span className="field-label">Resolusi</span>
            <KNSelect className="field w-full" data-testid="printer-profile-dpi" value={String(p.dpi)} onValueChange={(v) => set("dpi", Number(v))}
              options={DPI} disabled={!canConfigure} />
          </label>
          <label className="block"><span className="field-label">Laporan encode dari printer</span>
            <KNSelect className="field w-full" data-testid="printer-profile-report" value={p.encode_report} onValueChange={(v) => set("encode_report", v)}
              options={REPORTS} disabled={!canConfigure} />
          </label>
          {NUM_FIELDS.map(([k, label]) => (
            <label key={k} className="block"><span className="field-label">{label}</span>
              <input type="number" className="field w-full" data-testid={`printer-profile-${k}`} value={p[k] ?? ""}
                disabled={!canConfigure} onChange={(e) => set(k, e.target.value === "" ? "" : Number(e.target.value))} />
            </label>
          ))}
          <label className="block"><span className="field-label">Posisi inlay (^RS, kosong = bawaan printer)</span>
            <input className="field w-full" data-testid="printer-profile-rfid_position" value={p.rfid_position || ""}
              disabled={!canConfigure} placeholder="mis. F0 / B4 / 0" onChange={(e) => set("rfid_position", e.target.value)} />
          </label>
          <label className="block"><span className="field-label">Bila encode gagal</span>
            <KNSelect className="field w-full" data-testid="printer-profile-error-mode" value={p.rfid_error_mode} disabled={!canConfigure}
              onValueChange={setErrorMode} options={ERROR_MODES} />
          </label>
          <label className="block"><span className="field-label">Orientasi cetak</span>
            <KNSelect className="field w-full" data-testid="printer-profile-orientation" value={p.orientation || ""} disabled={!canConfigure}
              onValueChange={(v) => set("orientation", v)} options={ORIENTATIONS} />
          </label>
          {/* PRN-ERP M5 — "anggap chip tertulis tanpa laporan encode" DIHAPUS untuk label RFID (mode galat apa pun). */}
          <p className="sm:col-span-2 rounded-lg bg-kn-neutral-soft p-2 text-fs-12 text-kn-neutral" data-testid="printer-profile-chip-rule">
            Chip dianggap tertulis hanya bila printer membaca ulang kode tag yang sama. Tanpa itu, label tercatat "tidak pasti" dan
            diputuskan lewat Tinjau dengan pindaian C5.</p>
          <label className="flex items-center gap-2">
            <input type="checkbox" data-testid="printer-profile-media-rfid" checked={!!p.media_rfid} disabled={!canConfigure}
              onChange={(e) => set("media_rfid", e.target.checked)} />
            Media berinlay RFID
          </label>
          <label className="block"><span className="field-label">IP printer (catatan saja, PC printer memakai setelannya sendiri)</span>
            <input className="field w-full" data-testid="printer-profile-host" value={conn.host} disabled={!canConfigure}
              onChange={(e) => setConn((c) => ({ ...c, host: e.target.value }))} placeholder="192.168.x.x" />
          </label>
          <label className="block"><span className="field-label">Port (catatan)</span>
            <input type="number" className="field w-full" data-testid="printer-profile-port" value={conn.port} disabled={!canConfigure}
              onChange={(e) => setConn((c) => ({ ...c, port: e.target.value }))} />
          </label>
          <div className="sm:col-span-2">
            <LabelPreview layout={preview?.layout} testId="printer-profile-preview" />
            {preview?.zpl && (
              <details className="mt-1 text-fs-12"><summary className="cursor-pointer text-kn-action">ZPL contoh (tanpa blok chip RFID)</summary>
                {preview.zpl_note && <p className="mt-1 text-fs-12 text-kn-warning-text" data-testid="printer-profile-zpl-note">{preview.zpl_note}</p>}
                <pre className="max-h-40 overflow-auto rounded bg-kn-neutral-soft p-2 font-mono text-fs-12" data-testid="printer-profile-zpl">{preview.zpl}</pre>
              </details>)}
          </div>
        </div>
      )}
    </FormModal>
  );
}
