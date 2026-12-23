/**
 * RFID-D — seksi "Radio & antena" panel U300: nilai yang DITERBITKAN berdampingan dengan NILAI AKTUAL DARI ALAT (baca-
 * balik agent di telemetry `platform_health.radio_setup`: diminta / terpasang / ok per port, region, sambungan antena),
 * lencana sesuai / beda / menunggu alat mengambil profil. Data dari `GET /rfid/v2/ops/devices/{id}` blok `radio`
 * (dihitung server, `rfid_v2_radio.status`). Tombol ubah/unggah hanya untuk izin `rfid_device.configure`.
 */
import { History, RadioTower, Upload } from "lucide-react";
import StatusBadge from "../../components/StatusBadge";
import { fmtTime } from "./rfidShared";
import { BUILTIN_LABEL, CHECK_LABEL, READBACK_STATE } from "./u300RadioProfile";

const dash = (v) => (v === null || v === undefined ? "—" : String(v));

function Result({ row, pending }) {
  if (pending || row?.match === null || row?.match === undefined) return <span className="text-kn-text-2">—</span>;
  return row.match
    ? <StatusBadge tone="success" icon="check" label="sesuai" />
    : <StatusBadge tone="danger" icon="alert" label="beda" />;
}

function connectedText(v) {
  if (v === true) return "tersambung";
  if (v === false) return "TIDAK";
  return "—";
}

function gen2Text(g) {
  if (!g) return "—";
  const s = g.query_session === null || g.query_session === undefined ? "bawaan" : `S${g.query_session}`;
  const t = g.query_target === null || g.query_target === undefined ? "bawaan" : ({ 0: "A", 1: "B" }[g.query_target] ?? g.query_target);
  const q = g.start_q === null || g.start_q === undefined ? "bawaan" : g.start_q;
  return `session ${s} · target ${t} · Q awal ${q}`;
}

export default function U300RadioStatus({ radio, isAdmin, busy, onEdit, onUpload, onHistory }) {
  const form = radio?.form;
  const rb = radio?.readback || {};
  const rev = radio?.review;
  const state = READBACK_STATE[rb.state] || READBACK_STATE.no_report;
  const pending = rb.state === "pending";
  const rows = new Map((rb.ports || []).map((p) => [p.port, p]));
  const eirps = new Map((rev?.ports || []).map((p) => [p.port, p]));
  const uploadInput = isAdmin && (
    <label className="secondary-button cursor-pointer" data-testid="u300-radio-upload-label">
      <Upload size={12} /> Unggah JSON (teknisi)
      <input type="file" accept=".json,application/json" disabled={busy} onChange={onUpload} className="hidden"
        data-testid="u300-upload" />
    </label>
  );
  if (!form) {
    return (
      <div className="space-y-2" data-testid="u300-radio">
        <p className="text-fs-12 text-kn-text-2" data-testid="u300-radio-no-profile">
          Profil V2 belum diterbitkan — teknisi mengunggah profil commissioning (JSON) dulu; sesudah itu pengaturan reader
          bisa diubah lewat form.</p>
        <div className="flex flex-wrap gap-2">{uploadInput}</div>
      </div>
    );
  }
  return (
    <div className="space-y-2" data-testid="u300-radio">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge tone={state.tone} icon={state.icon} label={state.label} testId="u300-radio-state" size="md" />
        <span className="text-fs-12 text-kn-text-2" data-testid="u300-radio-versions">
          Diterbitkan: <b>{dash(rb.published_version)}</b> · dipakai alat: <b>{dash(rb.agent_version)}</b>
          {" "}· laporan alat {fmtTime(rb.reported_at)}{rb.radio_state ? ` · radio ${rb.radio_state}` : ""}
          {rb.simulation ? " · MODE SIMULASI (bukan radio nyata)" : ""}</span>
      </div>
      {pending && (
        <p className="text-fs-12 text-kn-warning-text" data-testid="u300-radio-pending">
          Menunggu alat mengambil profil — alat masih memakai versi {dash(rb.agent_version)}; profil baru diterapkan saat gate
          kosong. Nilai "terpasang" di bawah masih dari versi lama.</p>
      )}
      <p className="text-fs-12" data-testid="u300-radio-region">
        Region diterbitkan: <b>{rb.region?.requested_label || "—"}</b> · alat: <b>{rb.region?.installed_label || "—"}</b>{" "}
        <Result row={rb.region} pending={pending} /></p>
      <p className="text-fs-12 text-kn-text-2">
        Batas daya konduksi {form.max_conducted_dbm} dBm ({form.max_conducted_source === "profil" ? "profil" : "bawaan agent"}) ·
        gain antena {form.antenna_gain_dbi} dBi · rugi kabel {form.cable_loss_db} dB
        {rb.power_cap !== null && rb.power_cap !== undefined ? ` · batas di alat ${rb.power_cap} dBm` : ""}</p>
      <div className="overflow-x-auto">
        <table className="w-full text-fs-12" data-testid="u300-radio-table">
          <thead><tr className="text-left text-kn-text-2">
            <th className="py-1 pr-2">Port</th><th className="px-1">Posisi</th><th className="px-1">Aktif</th>
            <th className="px-1">Diterbitkan</th><th className="px-1">EIRP ≈</th><th className="px-1">Diminta alat</th>
            <th className="px-1">Terpasang</th><th className="px-1">Sambungan</th><th className="px-1">Hasil</th>
          </tr></thead>
          <tbody>
            {form.ports.map((p) => {
              const r = rows.get(p.port);
              const e = eirps.get(p.port);
              return (
                <tr key={p.port} className="border-t border-kn-divider" data-testid={`u300-radio-row-${p.port}`}>
                  <td className="py-1 pr-2 font-semibold">{p.port}</td>
                  <td className="px-1">{p.enabled ? p.position : "—"}</td>
                  <td className="px-1">{p.enabled ? "ya" : "tidak"}</td>
                  <td className="px-1">{p.enabled ? `${dash(p.dbm)} dBm` : "—"}</td>
                  <td className={`px-1 ${e?.above_safe || e?.above_hint ? "font-semibold text-kn-warning-text" : ""}`}>
                    {p.enabled && e ? `${e.eirp_dbm} dBm` : "—"}</td>
                  <td className="px-1">{r ? dash(r.wanted) : "—"}</td>
                  <td className="px-1" data-testid={`u300-radio-row-${p.port}-installed`}>{r ? dash(r.installed) : "—"}</td>
                  <td className="px-1">{r ? connectedText(r.connected) : "—"}</td>
                  <td className="px-1">{p.enabled ? <Result row={r} pending={pending} /> : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {rb.state === "mismatch" && rb.mismatches?.length > 0 && (
        <div className="rounded-lg border border-kn-danger bg-kn-danger-soft px-3 py-2 text-fs-12 text-kn-danger-text"
          role="alert" data-testid="u300-radio-mismatch">
          <p className="font-semibold">Nilai alat berbeda dengan profil — agent tidak memulai pembacaan bila setelan gagal
            (fail-closed).</p>
          <ul className="list-disc pl-4">{rb.mismatches.map((m) => <li key={m.item}>{m.message}</li>)}</ul>
        </div>
      )}
      {rev?.warnings?.length > 0 && (
        <div className="rounded-lg border border-kn-warning-text bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text"
          data-testid="u300-radio-active-warnings">
          <p className="font-semibold">Profil aktif di luar batas aman bawaan (sudah dengan alasan tercatat):</p>
          <ul className="list-disc pl-4">{rev.warnings.map((w, i) => <li key={`${w.code}-${i}`}>{w.message}</li>)}</ul>
        </div>
      )}
      <p className="text-fs-12 text-kn-text-2" data-testid="u300-radio-summary">
        Cek antena: {CHECK_LABEL[form.antenna_connect_check] || "—"} · layanan bawaan: {BUILTIN_LABEL[form.builtin_action] || "—"}
        {" "}· Gen2 {gen2Text(form.gen2)} · photo-eye: {form.photo_eye?.enabled ? `${form.photo_eye.a} → A, ${form.photo_eye.b} → B (aktif ${form.photo_eye.active_state})` : "tidak (cadangan RF)"}
        {" "}· indikator: {form.indicators?.enabled ? "dipasang" : "tidak"} · dikomisikan: {form.commissioned ? "ya" : "BELUM"}
        {" "}· reader menyetel radio: {form.radio_apply ? "ya" : "tidak (hanya memeriksa)"}{form.legacy_04 ? " · profil format 0.4" : ""}</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="secondary-button" onClick={onHistory} data-testid="u300-radio-history">
          <History size={12} /> Riwayat versi</button>
        {isAdmin && (
          <button type="button" className="primary-button" disabled={busy || !form.supported} onClick={onEdit}
            data-testid="u300-radio-edit"><RadioTower size={12} /> Ubah pengaturan</button>
        )}
        {uploadInput}
      </div>
      {isAdmin && !form.supported && (
        <p className="text-fs-12 text-kn-text-2">Profil ini bukan profil agent U300 — ubah lewat unggah JSON (teknisi).</p>
      )}
    </div>
  );
}
