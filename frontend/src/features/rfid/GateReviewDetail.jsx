/**
 * PREP-D2 — rincian satu kasus antrean periksa gate (dibuka di DetailModal dari GateReviewQueue).
 * Bukti per roll: antena, RSSI puncak, waktu pertama/terakhir terbaca, dokumen, alasan (istilah Indonesia).
 * Tindakan (izin approve, alasan wajib, beraudit di server): terima sebagai lewat/tiba · tolak · abaikan ·
 * minta pindai ulang handheld · akui kunci gate · tutup kasus · ulangi transaksi yang gagal.
 */
import { useCallback, useEffect, useState } from "react";
import { Lock, X } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import ResponsiveTable from "../../components/ResponsiveTable";
import FormModal from "../../components/FormModal";
import ErrorNotice from "../../components/ErrorNotice";
import axios, { API } from "../../services/apiClient";
import { canCurrent } from "../../config/roles";
import { Pill, fmtTime } from "./rfidShared";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17 — data seketika
import {
  ACTION_LABEL, CASE_KIND, DIRECTION, ROLL_STATE, TXN_MODE, VERDICT, codesText, errorText, fmtRssi, reasonText,
} from "./u300Labels";

const ACTIONS = {
  accept: { title: "Terima roll sebagai lewat/tiba", label: "Alasan menerima (hasil cek fisik)", submit: "Terima",
    hint: "Transaksi dicatat lewat jalur yang sama dengan gerbang: tiba di rak, terima pindah gudang, atau bukti keluar." },
  reject: { title: "Tolak roll", label: "Alasan menolak", submit: "Tolak",
    hint: "Roll dianggap tidak sah lewat dan tanda lewatnya dilepas. Stok tidak berubah." },
  ignore: { title: "Abaikan roll", label: "Alasan mengabaikan", submit: "Abaikan", hint: "Tidak ada perubahan data roll." },
  rescan: { title: "Minta pindai ulang dengan handheld", label: "Catatan untuk petugas gudang", submit: "Kirim permintaan",
    hint: "Petugas gudang mendapat notifikasi; roll selesai otomatis bila handheld melengkapinya." },
  dismiss: { title: "Tutup kasus", label: "Catatan hasil pemeriksaan", submit: "Tutup kasus",
    hint: "Roll yang masih terbuka ditandai diabaikan." },
  latch: { title: "Akui kunci gerbang", label: "Catatan pemeriksaan fisik & dokumen", submit: "Buka kunci gerbang",
    hint: "Membuka kunci tidak mengubah hasil lintasan menjadi hijau dan tidak mengubah stok." },
};

function Evidence({ ev }) {
  if (!ev) return <span className="text-fs-12 text-kn-text-2">tanpa bacaan</span>;
  return (
    <div className="text-fs-12 text-kn-neutral">
      <div>puncak {fmtRssi(ev.peak_rssi)}, {ev.count} kali terbaca</div>
      <div className="text-kn-text-2">{(ev.antennas || []).map((a) => `antena ${a.antenna}: ${fmtRssi(a.peak_rssi)}`).join(", ")}</div>
      <div className="text-kn-text-2">{fmtTime(ev.first_seen)} sampai {fmtTime(ev.last_seen)}</div>
    </div>
  );
}

export default function GateReviewDetail({ caseId, onClose, onChanged }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");   // galat MUAT: dihapus muat yang berhasil (juga muat diam per sinyal)
  const [aksiError, setAksiError] = useState("");   // ulasan akhir I3 — "Ulangi transaksi" gagal: sampai ditutup/diulang
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState([]);
  const [modal, setModal] = useState(null);
  const [text, setText] = useState("");
  const [modalError, setModalError] = useState("");
  const approver = canCurrent("wms", "approve");
  const url = `${API}/rfid/v2/ops/reviews/${encodeURIComponent(caseId)}`;
  // DS-T17 — `{quiet}` (sinyal `rfid`): rincian dimuat ulang diam, hanya bila id-nya ada di sinyal (atau sinyal tanpa ids);
  // galat muat ulang diam tidak menimpa rincian yang tampil.
  const load = useCallback(async (opts) => {
    try { setData((await axios.get(url)).data); setError(""); }
    catch (e) { if (!(opts && opts.quiet === true)) setError(errorText(e)); }
  }, [url]);
  useEffect(() => { load(); }, [load]);
  // Ulasan akhir I2 — id kasus (hash) tidak pernah dibawa sinyal: cocokkan juga id lintasan kasus dan id dokumen sumbernya
  // (sinyal transaksi gerbang, pindai ulang handheld). `useLive` membaca `ids` terbaru tiap sinyal.
  const idsSinyal = [String(caseId), data?.passage,
    ...(data?.sources || []).flatMap((s) => [s?.source_id, s?.doc_id])].filter(Boolean);
  useRfidLive(RFID_TOPICS.review, load, { ids: idsSinyal });
  const open = data?.status === "open";
  const actionable = (data?.rolls || []).filter((r) => ["open", "rescan"].includes(r.state));
  const toggle = (key) => setPicked((p) => (p.includes(key) ? p.filter((k) => k !== key) : [...p, key]));
  const ask = (kind) => { setModal(kind); setText(""); setModalError(""); };
  const submit = async () => {
    setBusy(true); setModalError("");
    try {
      const body = { roll_keys: picked };
      if (modal === "accept") await axios.post(`${url}/rolls/accept`, { ...body, reason: text });
      else if (modal === "reject" || modal === "ignore") await axios.post(`${url}/rolls/reject`, { ...body, reason: text, mode: modal });
      else if (modal === "rescan") await axios.post(`${url}/rolls/rescan`, { ...body, note: text });
      else if (modal === "dismiss") await axios.post(`${url}/dismiss`, { reason: text });
      else if (modal === "latch") await axios.post(`${url}/acknowledge-latch`, { note: text });
      setModal(null); setPicked([]); await load(); onChanged?.();
    } catch (e) { setModalError(errorText(e)); } finally { setBusy(false); }
  };
  const retry = async () => {
    setBusy(true); setAksiError("");
    try { await axios.post(`${url}/retry`, {}); await load(); onChanged?.(); } catch (e) { setAksiError(errorText(e)); } finally { setBusy(false); }
  };
  const v = VERDICT[data?.verdict] || VERDICT.UNKNOWN;
  const docs = (data?.sources || []).map((s) => s.display_ref || "dokumen").join(", ");
  const failed = (data?.rolls || []).some((r) => (r.codes || []).includes("TXN_FAILED") && ["open", "rescan"].includes(r.state));
  const cfg = ACTIONS[modal] || {};
  return (
    <section className="section-card" data-testid="gate-review-detail">
      <div className="section-head flex-wrap">
        <h2>{CASE_KIND[data?.kind] || "Kasus antrean periksa"}{data?.device_name ? `, ${data.device_name}` : ""}</h2>
        <span className="flex items-center gap-2">
          <Pill color={v.color} testId="gate-review-verdict">{v.short}</Pill>
          <Pill color={open ? "orange" : "green"}>{open ? "Terbuka" : "Selesai"}</Pill>
          <IconButton icon={X} label="Tutup rincian" onClick={onClose} />
        </span>
      </div>
      <div className="section-body space-y-3">
        {error && <ErrorNotice message={error} onRetry={load} />}
        {aksiError && <ErrorNotice message={aksiError} onDismiss={() => setAksiError("")} testId="gate-review-detail-action-error" />}
        {data && (
          <>
            <p className="text-fs-13" data-testid="gate-review-meta">
              {[fmtTime(data.created_at), DIRECTION[data.direction] && `arah ${DIRECTION[data.direction].toLowerCase()}`, docs ? `dokumen ${docs}` : "tanpa dokumen"].filter(Boolean).join(", ")}
              {TXN_MODE[data.txn_mode] && <span className="block text-kn-text-2">{TXN_MODE[data.txn_mode]}</span>}
            </p>
            {data.latch_open && (
              <div className="flex flex-wrap items-center gap-2 rounded-lg bg-kn-danger-soft p-3 text-fs-13 text-kn-danger-text" data-testid="gate-review-latch">
                <Lock size={14} aria-hidden="true" /> <span>Gerbang TERKUNCI oleh lintasan merah ini. Periksa barangnya dulu, lalu buka kuncinya.</span>
                {approver && <Button kecil testId="gate-review-ack" disabled={busy} onClick={() => ask("latch")}>Akui kunci gerbang</Button>}
              </div>
            )}
            {(data.reasons || []).length > 0 && (
              <ul className="space-y-0.5" data-testid="gate-review-reasons">
                {data.reasons.map((r) => (
                  <li key={r.code} className="text-fs-12"><Pill color={r.level === "RED" ? "red" : "orange"}>{r.level === "RED" ? "pelanggaran" : "periksa"}</Pill>{" "}
                    <b>{reasonText(r.code)}</b>{r.message ? `. ${r.message}` : ""}</li>
                ))}
              </ul>
            )}
            <ResponsiveTable testId="gate-review-rolls" rows={data.rolls || []} rowKey="key" rowTestId={(x) => `gate-review-roll-${x.key}`} what="roll" empty="Tidak ada roll dalam kasus ini." columns={[
              ...(open && approver ? [{ key: "pilih", header: "Pilih", lebar: 56, mobileLabel: "Pilih", render: (x) => (["open", "rescan"].includes(x.state) ? (
                <input type="checkbox" className="h-5 w-5" aria-label={`Pilih roll ${x.roll_no || x.epc || ""}`} checked={picked.includes(x.key)} onChange={() => toggle(x.key)} />) : null) }] : []),
              { key: "roll_no", header: "Roll", mobile: "title", render: (x) => <><b>{x.roll_no || "Tag tak dikenal"}</b>
                <span className="block text-fs-12 text-kn-text-2">{x.source_ref?.display_ref || "tanpa dokumen"}</span>
                {!x.roll_no && x.epc && <span className="block font-mono text-fs-12 text-kn-text-2">{x.epc}</span>}</> },
              { key: "codes", header: "Alasan", wrap: true, mobileWrap: true, lebar: 230, render: (x) => <>{codesText(x.codes)}
                {(x.messages || []).slice(0, 2).map((m) => <span key={m} className="block text-fs-12 text-kn-text-2">{m}</span>)}</> },
              { key: "evidence", header: "Bukti bacaan", wrap: true, mobileWrap: true, lebar: 230, render: (x) => <Evidence ev={x.evidence} /> },
              { key: "state", header: "Status", mobile: "badge", wrap: true, lebar: 210, render: (x) => { const st = ROLL_STATE[x.state] || ROLL_STATE.open; return <><Pill color={st.color}>{st.label}</Pill>
                {(x.actions || []).slice(-2).map((a) => (
                  <span key={`${a.type}-${a.at}`} className="block text-fs-12 text-kn-text-2">
                    {ACTION_LABEL[a.type] || "Tindakan"} oleh {a.by || "Sistem"}, {fmtTime(a.at)}{a.reason ? `. ${a.reason}` : ""}</span>))}</>; } },
            ]} />
            {open && approver && (
              <div className="flex flex-wrap gap-2" data-testid="gate-review-actions">
                <Button jenis="utama" testId="gate-review-accept" disabled={busy || !picked.length} onClick={() => ask("accept")}>Terima sebagai lewat/tiba</Button>
                <Button testId="gate-review-reject" disabled={busy || !picked.length} onClick={() => ask("reject")}>Tolak</Button>
                <Button disabled={busy || !picked.length} onClick={() => ask("ignore")}>Abaikan</Button>
                <Button testId="gate-review-rescan" disabled={busy || !picked.length} onClick={() => ask("rescan")}>Minta pindai ulang</Button>
                {failed && <Button disabled={busy} onClick={retry}>Ulangi transaksi</Button>}
                <Button testId="gate-review-dismiss" disabled={busy || data.latch_open} title={data.latch_open ? "Buka kunci gerbangnya dulu" : undefined} onClick={() => ask("dismiss")}>Tutup kasus</Button>
              </div>
            )}
            {open && !approver && actionable.length > 0 && (
              <p className="text-fs-12 text-kn-text-2">Tindak lanjut antrean butuh izin persetujuan gudang (Admin Gudang / Manajer).</p>
            )}
          </>
        )}
      </div>
      <FormModal open={!!modal} onClose={() => setModal(null)} title={cfg.title || ""} subtitle={cfg.hint || ""}
        onSubmit={submit} submitLabel={cfg.submit || "Simpan"} busy={busy} error={modalError}
        submitDisabled={text.trim().length < 5} testId="gate-review-form" size="sm">
        <label className="block"><span className="field-label">{cfg.label}</span>
          <textarea className="field w-full" rows={3} value={text} data-testid="gate-review-reason"
            onChange={(e) => setText(e.target.value)} placeholder="Minimal 5 huruf" />
        </label>
        {["accept", "reject", "ignore", "rescan"].includes(modal) && (
          <p className="mt-1 text-fs-12 text-kn-text-2">{picked.length} roll dipilih.</p>
        )}
      </FormModal>
    </section>
  );
}
