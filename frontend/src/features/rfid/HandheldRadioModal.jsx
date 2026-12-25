/**
 * HandheldRadioModal (DS-T21, spec §14) — layar "Radio C5": daya pancar (dBm) per jenis tugas untuk preset
 * Dekat / Normal / Jauh, preset bawaan, ambang sinyal kuat cek muat, daya & jeda tahan cari roll, daya tulis.
 * Simpan → `PUT /api/handheld/devices/{id}/profile` (izin `rfid_device.configure`; audit ditulis server).
 * Kunci profil lain (trigger, batch, …) tidak disentuh: layar menggabungkan ke penimpa yang tersimpan.
 */
import { useEffect, useState } from "react";
import { RadioTower } from "lucide-react";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { PRESETS, JOB_KINDS, effectiveRfid, formFromDevice, validateForm, buildProfile } from "./handheldRadioProfile";
import KNSelect from "../../components/KNSelect";
import ResponsiveTable from "../../components/ResponsiveTable";

const CELL = "field !w-[72px] text-center";

function Num({ id, value, onChange, error, label }) {
  return (
    <div>
      <input data-testid={id} aria-label={label} inputMode="numeric" value={value} onChange={(e) => onChange(e.target.value)}
        aria-invalid={!!error} className={`${CELL} ${error ? "!border-kn-danger" : ""}`} />
      {error && <p data-testid={`${id}-err`} className="mt-0.5 max-w-[150px] text-fs-12 text-kn-danger-text">{error}</p>}
    </div>
  );
}

export default function HandheldRadioModal({ device, open, onClose, onSaved }) {
  const [full, setFull] = useState(null);      // perangkat + profile_overrides dari /handheld/devices
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || !device) return undefined;
    let batal = false;
    setFull(null); setForm(null); setError("");
    axios.get(`${API}/handheld/devices`).then((r) => {
      if (batal) return;
      const d = (r.data.devices || []).find((x) => x.id === device.id) || device;
      setFull(d); setForm(formFromDevice(d));
    }).catch((e) => { if (!batal) setError(apiErrorText(e, "Gagal memuat profil perangkat")); });
    return () => { batal = true; };
  }, [open, device?.id]);

  const errs = form ? validateForm(form, full) : {};
  const rf = full ? effectiveRfid(full) : null;
  const setRow = (kind, key, v) => setForm((f) => ({ ...f, rows: { ...f.rows, [kind]: { ...f.rows[kind], [key]: v } } }));
  const setTop = (key, v) => setForm((f) => ({ ...f, [key]: v }));
  const pesan = (k) => errs[k];

  const submit = async () => {
    if (!form || Object.keys(errs).length) { setError("Periksa isian bertanda merah."); return; }
    setBusy(true); setError("");
    try {
      await axios.put(`${API}/handheld/devices/${device.id}/profile`, { profile: buildProfile(form, full) });
      onSaved?.(); onClose?.();
    } catch (e) { setError(apiErrorText(e, "Gagal menyimpan profil radio")); } finally { setBusy(false); }
  };

  return (
    <FormModal open={open} onClose={onClose} testId="handheld-radio" icon={RadioTower} size="lg"
      title={`Radio alat genggam ${device?.code || ""}`} subtitle="Jarak baca per jenis tugas. Petugas memilih Dekat, Normal, atau Jauh di alatnya."
      onSubmit={submit} busy={busy} error={error} submitDisabled={!form} submitLabel="Simpan" submitTestId="handheld-radio-save">
      {!form ? <div className="h-16 animate-pulse rounded bg-kn-neutral-soft" /> : (
        <div className="space-y-4">
          <p data-testid="handheld-radio-help" className="text-fs-12 text-kn-text-2">
            Daya pancar dalam dBm, dari {rf.min_power_dbm} sampai {rf.max_power_dbm}. Makin kecil angkanya, makin pendek jarak bacanya. Turun 6 dBm kira-kira separuh jarak.
          </p>
          <ResponsiveTable testId="handheld-radio-table" what="jenis tugas"
            rows={JOB_KINDS.filter(([k]) => form.rows[k]).map(([kind, label]) => ({ kind, label }))} rowKey="kind"
            columns={[
              { key: "label", header: "Jenis tugas", mobile: "title", render: (r) => <b>{r.label}</b> },
              ...PRESETS.map(([p, l]) => ({ key: p, header: l, render: (r) => (
                <Num id={`radio-${r.kind}-${p}`} value={form.rows[r.kind][p]} label={`${r.label}, ${l}`}
                  onChange={(v) => setRow(r.kind, p, v)} error={pesan(`${r.kind}.${p}`)} />) })),
              { key: "bawaan", header: "Pilihan awal", render: (r) => (
                <KNSelect data-testid={`radio-${r.kind}-default`} aria-label={`Pilihan awal ${r.label}`} className="field !w-28" searchable={false}
                  value={form.rows[r.kind].default_preset} onValueChange={(v) => setRow(r.kind, "default_preset", v)}
                  options={PRESETS.map(([value, label]) => ({ value, label }))} />) },
              { key: "kuat", header: "Sinyal kuat (dBm)", render: (r) => (form.rows[r.kind].strong_rssi_dbm !== undefined
                ? <Num id={`radio-${r.kind}-strong`} value={form.rows[r.kind].strong_rssi_dbm} label={`${r.label}, sinyal kuat`}
                  onChange={(v) => setRow(r.kind, "strong_rssi_dbm", v)} error={pesan(`${r.kind}.strong`)} /> : null) },
            ]} />
          <p className="text-fs-12 text-kn-text-2">
            Sinyal kuat (cek muat): roll asing dengan sinyal sekuat atau lebih kuat dari angka ini memblokir pengiriman; yang lebih lemah hanya dicatat sebagai &quot;roll di sekitar&quot;.
          </p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div><label className="field-label">Daya cari roll (dBm)</label>
              <Num label="Daya cari roll (dBm)" id="radio-locate-power" value={form.locate_power_dbm} onChange={(v) => setTop("locate_power_dbm", v)} error={pesan("locate")} /></div>
            <div><label className="field-label">Jeda tahan cari roll (ms)</label>
              <Num label="Jeda tahan cari roll (ms)" id="radio-locate-hold" value={form.locate_hold_ms} onChange={(v) => setTop("locate_hold_ms", v)} error={pesan("hold")} /></div>
            <div><label className="field-label">Daya tulis tag (dBm)</label>
              <Num label="Daya tulis tag (dBm)" id="radio-write-power" value={form.write_power_dbm} onChange={(v) => setTop("write_power_dbm", v)} error={pesan("write")} /></div>
          </div>
        </div>
      )}
    </FormModal>
  );
}
