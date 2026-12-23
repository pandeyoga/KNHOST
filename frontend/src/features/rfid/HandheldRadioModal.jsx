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

const CELL = "field text-fs-12 w-[72px] text-center";

function Num({ id, value, onChange, error }) {
  return (
    <div>
      <input data-testid={id} inputMode="numeric" value={value} onChange={(e) => onChange(e.target.value)}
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
      title={`Radio C5 · ${device?.code || ""}`} subtitle="Jarak baca per jenis tugas. Operator memilih Dekat / Normal / Jauh di alat."
      onSubmit={submit} busy={busy} error={error} submitDisabled={!form} submitLabel="Simpan" submitTestId="handheld-radio-save">
      {!form ? <div className="h-16 animate-pulse rounded bg-kn-neutral-soft" /> : (
        <div className="space-y-4">
          <p data-testid="handheld-radio-help" className="text-fs-12 text-kn-text-2">
            Daya pancar dalam dBm ({rf.min_power_dbm}–{rf.max_power_dbm}). Makin kecil dBm, makin pendek jarak baca. ±6 dB ≈ separuh jarak.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-fs-12" data-testid="handheld-radio-table">
              <thead><tr className="text-left text-fs-12 text-kn-text-2">
                <th className="py-1 pr-2">Jenis tugas</th>
                {PRESETS.map(([k, l]) => <th key={k} className="px-1 text-center">{l}</th>)}
                <th className="px-1">Preset bawaan</th><th className="px-1 text-center">Sinyal kuat (dBm)</th>
              </tr></thead>
              <tbody>
                {JOB_KINDS.filter(([k]) => form.rows[k]).map(([kind, label]) => (
                  <tr key={kind} className="align-top border-t border-kn-divider">
                    <td className="py-1.5 pr-2 font-semibold">{label}</td>
                    {PRESETS.map(([p]) => (
                      <td key={p} className="px-1 py-1"><Num id={`radio-${kind}-${p}`} value={form.rows[kind][p]}
                        onChange={(v) => setRow(kind, p, v)} error={pesan(`${kind}.${p}`)} /></td>
                    ))}
                    <td className="px-1 py-1">
                      <select data-testid={`radio-${kind}-default`} className="field text-fs-12" value={form.rows[kind].default_preset}
                        onChange={(ev) => setRow(kind, "default_preset", ev.target.value)}>
                        {PRESETS.map(([p, l]) => <option key={p} value={p}>{l}</option>)}
                      </select>
                    </td>
                    <td className="px-1 py-1 text-center">
                      {form.rows[kind].strong_rssi_dbm !== undefined
                        ? <Num id={`radio-${kind}-strong`} value={form.rows[kind].strong_rssi_dbm}
                          onChange={(v) => setRow(kind, "strong_rssi_dbm", v)} error={pesan(`${kind}.strong`)} />
                        : <span className="text-kn-text-2">—</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-fs-12 text-kn-text-2">
            Sinyal kuat (cek muat): roll asing dengan sinyal sekuat atau lebih kuat dari angka ini memblokir pengiriman; yang lebih lemah hanya dicatat sebagai &quot;roll di sekitar&quot;.
          </p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div><label className="text-fs-12 text-kn-text-2">Daya cari roll (dBm)</label>
              <Num id="radio-locate-power" value={form.locate_power_dbm} onChange={(v) => setTop("locate_power_dbm", v)} error={pesan("locate")} /></div>
            <div><label className="text-fs-12 text-kn-text-2">Jeda tahan cari roll (ms)</label>
              <Num id="radio-locate-hold" value={form.locate_hold_ms} onChange={(v) => setTop("locate_hold_ms", v)} error={pesan("hold")} /></div>
            <div><label className="text-fs-12 text-kn-text-2">Daya tulis tag (dBm)</label>
              <Num id="radio-write-power" value={form.write_power_dbm} onChange={(v) => setTop("write_power_dbm", v)} error={pesan("write")} /></div>
          </div>
        </div>
      )}
    </FormModal>
  );
}
