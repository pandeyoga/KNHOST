/**
 * RFID-D — pop-up "Pengaturan reader" U300: ubah → pratinjau perbedaan (dihitung server) → terbitkan versi baru.
 * Tiga sumber, satu alur pratinjau & pemeriksaan: isian form (tanpa JSON), unggah JSON teknisi, pulihkan versi lama.
 * Server (`POST …/radio/preview`, `POST …/radio`, izin `rfid_device.configure`) membentuk profil, memberi nama versi,
 * memeriksa kontrak + aturan agent + aturan radio pemilik ("Bebas sampai 30 dBm dengan peringatan": di atas 16 dBm
 * peringatan EIRP & alasan wajib, di atas 30 ditolak) dan mencatat jejak audit lama → baru.
 */
import { useEffect, useState } from "react";
import { RadioTower } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import axios, { API } from "../../services/apiClient";
import { errorText } from "./u300Labels";
import {
  ACTIVE_OPTIONS, BUILTIN_OPTIONS, CHECK_OPTIONS, DIRECTION_LABEL, GPI_OPTIONS, OPTIONAL_OUTPUT_OPTIONS, OUTPUTS,
  OUTPUT_OPTIONS, POSITION_OPTIONS, SESSION_OPTIONS, TARGET_OPTIONS, localReview, regionOptions, stateFromForm,
  toPayload, validateState,
} from "./u300RadioProfile";

const TITLE = { form: "Pengaturan reader", config: "Unggah profil JSON (teknisi)", restore: "Pulihkan versi profil" };
const INPUT = "field text-fs-12 w-[72px] text-center";

function Err({ id, text }) {
  if (!text) return null;
  return <p data-testid={id} className="mt-0.5 text-fs-12 text-kn-danger-text">{text}</p>;
}

function Box({ tone, title, items, testId }) {
  if (!items?.length) return null;
  const cls = tone === "danger" ? "border-kn-danger bg-kn-danger-soft text-kn-danger-text"
    : "border-kn-warning-text bg-kn-warning-soft text-kn-warning-text";
  return (
    <div data-testid={testId} role={tone === "danger" ? "alert" : "status"} className={`rounded-lg border px-3 py-2 ${cls}`}>
      <p className="text-fs-12 font-semibold">{title}</p>
      <ul className="mt-1 list-disc pl-4 text-fs-12">{items.map((w, i) => <li key={`${w.code}-${i}`}>{w.message}</li>)}</ul>
    </div>
  );
}

function Check({ id, checked, onChange, children }) {
  return (
    <label className="inline-flex items-center gap-2 text-fs-12">
      <input type="checkbox" data-testid={id} checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{children}</span>
    </label>
  );
}

function Pick({ id, label, value, options, onChange, wide }) {
  return (
    <div>
      <p className="text-fs-12 text-kn-text-2">{label}</p>
      <KNSelect data-testid={id} value={value} onValueChange={onChange} options={options}
        className={`field text-fs-12 ${wide ? "w-full" : "w-auto"}`} />
    </div>
  );
}

function EditStep({ st, setSt, limits, errs, initial }) {
  const lr = localReview(st, limits, initial);
  const set = (key, v) => setSt((s) => ({ ...s, [key]: v }));
  const setPort = (port, key, v) => setSt((s) => ({ ...s, ports: s.ports.map((p) => (p.port === port ? { ...p, [key]: v } : p)) }));
  const region = (limits?.regions || []).find((r) => String(r.code) === st.region);
  return (
    <div className="space-y-4">
      <p className="text-fs-12 text-kn-text-2" data-testid="u300-radio-identity">
        Gate {st.gateId || "—"} · arah {DIRECTION_LABEL[st.direction] || "—"}. Arah dan gudang mengikuti registri perangkat.
        Nilai di bawah = profil yang sedang diterbitkan.
      </p>
      <div>
        <Pick id="u300-radio-region" label="Region (pita frekuensi)" value={st.region} options={regionOptions(limits, st.region)}
          onChange={(v) => set("region", v)} wide />
        <Err id="u300-radio-region-err" text={errs.region} />
        {region && !region.proven && (
          <p data-testid="u300-radio-region-warning" className="mt-1 text-fs-12 font-semibold text-kn-warning-text">
            Kode ini belum terbukti untuk Indonesia — reader bisa memancar di luar pita 920–923 MHz. Wajib alasan.</p>
        )}
      </div>
      <div className="space-y-1 rounded-lg border border-kn-divider p-2">
        <Check id="u300-radio-apply" checked={st.apply} onChange={(v) => set("apply", v)}>
          Reader menyetel radio ke alat (region, daya per port, Gen2) lalu membaca ulang saat mulai</Check>
        {!st.apply && (
          <p data-testid="u300-radio-apply-note" className="text-fs-12 text-kn-text-2">
            Mode hanya memeriksa: reader membandingkan nilai di alat dengan profil dan berhenti bila berbeda. Ubah nilai di
            sini hanya bila sudah dipasang di alat (mis. lewat aplikasi vendor) — wajib alasan.</p>
        )}
        {st.legacy && (
          <p data-testid="u300-radio-legacy-note" className="text-fs-12 text-kn-warning-text">
            Profil lama format 0.4 (hanya memeriksa). Terbit dari form menyimpannya sebagai format baru; reader tetap hanya
            memeriksa kecuali kotak di atas dicentang.</p>
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-fs-12" data-testid="u300-radio-ports">
          <thead><tr className="text-left text-kn-text-2">
            <th className="py-1 pr-2">Port</th><th className="px-1">Aktif</th><th className="px-1">Posisi</th>
            <th className="px-1 text-center">Daya (dBm)</th><th className="px-1">EIRP perkiraan</th>
          </tr></thead>
          <tbody>
            {st.ports.map((p) => {
              const est = lr.ports.find((x) => x.port === p.port);
              return (
                <tr key={p.port} className="border-t border-kn-divider align-top">
                  <td className="py-1.5 pr-2 font-semibold">{p.port}</td>
                  <td className="px-1 py-1"><input type="checkbox" aria-label={`Port ${p.port} aktif`}
                    data-testid={`u300-radio-port-${p.port}-enabled`} checked={p.enabled}
                    onChange={(e) => setPort(p.port, "enabled", e.target.checked)} /></td>
                  <td className="px-1 py-1">{p.enabled ? (
                    <KNSelect data-testid={`u300-radio-port-${p.port}-position`} value={p.position}
                      onValueChange={(v) => setPort(p.port, "position", v)} options={POSITION_OPTIONS}
                      className="field text-fs-12 w-auto" />) : <span className="text-kn-text-2">—</span>}</td>
                  <td className="px-1 py-1 text-center">{p.enabled ? (
                    <>
                      <input data-testid={`u300-radio-port-${p.port}-dbm`} inputMode="numeric" value={p.dbm}
                        aria-label={`Daya port ${p.port} (dBm)`} aria-invalid={!!errs[`port.${p.port}.dbm`]}
                        onChange={(e) => setPort(p.port, "dbm", e.target.value)}
                        className={`${INPUT} ${errs[`port.${p.port}.dbm`] ? "!border-kn-danger" : ""}`} />
                      <Err id={`u300-radio-port-${p.port}-dbm-err`} text={errs[`port.${p.port}.dbm`]} />
                    </>) : <span className="text-kn-text-2">—</span>}</td>
                  <td className="px-1 py-1" data-testid={`u300-radio-port-${p.port}-eirp`}>
                    {p.enabled && est ? (
                      <span className={est.aboveSafe || est.aboveHint ? "font-semibold text-kn-warning-text" : ""}>
                        ≈ {est.eirp ?? "?"} dBm{est.aboveSafe ? " · di atas batas aman" : ""}</span>) : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <Err id="u300-radio-ports-err" text={errs.ports} />
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div>
          <p className="text-fs-12 text-kn-text-2">Gain antena (dBi)</p>
          <input data-testid="u300-radio-gain" inputMode="decimal" value={st.gain} onChange={(e) => set("gain", e.target.value)}
            className={INPUT} aria-label="Gain antena (dBi)" />
          <Err id="u300-radio-gain-err" text={errs.gain} />
        </div>
        <div>
          <p className="text-fs-12 text-kn-text-2">Rugi kabel (dB)</p>
          <input data-testid="u300-radio-loss" inputMode="decimal" value={st.loss} onChange={(e) => set("loss", e.target.value)}
            className={INPUT} aria-label="Rugi kabel (dB)" />
          <Err id="u300-radio-loss-err" text={errs.loss} />
        </div>
        <div>
          <p className="text-fs-12 text-kn-text-2">Batas daya konduksi (otomatis)</p>
          <p className="text-fs-14 font-semibold" data-testid="u300-radio-cap">{lr.cap} dBm</p>
        </div>
      </div>
      <p className="text-fs-12 text-kn-text-2">
        Batas aman bawaan {limits?.safe_cap_dbm ?? 16} dBm (antena {limits?.default_gain_dbi ?? 12} dBi ≈ ±{limits?.eirp_hint_dbm ?? 26} dBm
        EIRP). Di atasnya boleh sampai {limits?.owner_max_dbm ?? 30} dBm dengan peringatan dan alasan. EIRP ≈ daya + gain antena − rugi
        kabel; isi gain & rugi kabel terukur.</p>
      <Box tone="warning" title="Peringatan — wajib alasan saat terbit" items={lr.warnings} testId="u300-radio-local-warnings" />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Pick id="u300-radio-check" label="Cek sambungan antena" value={st.check} options={CHECK_OPTIONS}
          onChange={(v) => set("check", v)} wide />
        <Pick id="u300-radio-builtin" label="Layanan UHF bawaan" value={st.builtin} options={BUILTIN_OPTIONS}
          onChange={(v) => set("builtin", v)} wide />
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Pick id="u300-radio-session" label="Gen2 session" value={st.session} options={SESSION_OPTIONS}
          onChange={(v) => set("session", v)} />
        <Pick id="u300-radio-target" label="Gen2 target" value={st.target} options={TARGET_OPTIONS}
          onChange={(v) => set("target", v)} />
        <div>
          <p className="text-fs-12 text-kn-text-2">Gen2 Q awal (0–15, kosong = bawaan alat)</p>
          <input data-testid="u300-radio-startq" inputMode="numeric" value={st.startQ} onChange={(e) => set("startQ", e.target.value)}
            className={INPUT} aria-label="Gen2 Q awal" />
          <Err id="u300-radio-startq-err" text={errs.startQ} />
        </div>
      </div>
      <div className="space-y-2 rounded-lg border border-kn-divider p-2">
        <Check id="u300-radio-photo" checked={st.photo.enabled} onChange={(v) => set("photo", { ...st.photo, enabled: v })}>
          Pakai photo-eye (tanpa photo-eye = mode cadangan RF, lintasan wajib diperiksa)</Check>
        {st.photo.enabled && (
          <div className="flex flex-wrap gap-3">
            <Pick id="u300-radio-photo-a" label="Sensor A (mulut masuk)" value={st.photo.a} options={GPI_OPTIONS}
              onChange={(v) => set("photo", { ...st.photo, a: v })} />
            <Pick id="u300-radio-photo-b" label="Sensor B (mulut keluar)" value={st.photo.b} options={GPI_OPTIONS}
              onChange={(v) => set("photo", { ...st.photo, b: v })} />
            <Pick id="u300-radio-photo-active" label="Aktif saat" value={st.photo.active} options={ACTIVE_OPTIONS}
              onChange={(v) => set("photo", { ...st.photo, active: v })} />
          </div>
        )}
        <Err id="u300-radio-photo-err" text={errs.photo} />
      </div>
      <div className="space-y-2 rounded-lg border border-kn-divider p-2">
        <Check id="u300-radio-ind" checked={st.ind.enabled} onChange={(v) => set("ind", { ...st.ind, enabled: v })}>
          Pasang indikator lampu &amp; buzzer</Check>
        {st.ind.enabled && (
          <div className="flex flex-wrap gap-3">
            {OUTPUTS.map(([key, label, optional]) => (
              <Pick key={key} id={`u300-radio-ind-${key}`} label={label} value={st.ind[key]}
                options={optional ? OPTIONAL_OUTPUT_OPTIONS : OUTPUT_OPTIONS}
                onChange={(v) => set("ind", { ...st.ind, [key]: v })} />
            ))}
          </div>
        )}
        <Err id="u300-radio-ind-err" text={errs.ind} />
      </div>
      <Check id="u300-radio-commissioned" checked={st.commissioned} onChange={(v) => set("commissioned", v)}>
        Region, daya per port, dan peta antena sudah dibuktikan di unit ini (tanpa centang profil ditolak agent)</Check>
    </div>
  );
}

function PreviewStep({ pv, reason, setReason }) {
  const fields = pv.changes?.fields || [];
  const technical = pv.changes?.technical || [];
  const rev = pv.review || {};
  const none = !fields.length && !technical.length;
  return (
    <div className="space-y-3">
      <p className="text-fs-12" data-testid="u300-radio-version">
        Versi baru <b>{pv.config_version}</b> (nama ini dipakai saat terbit) menggantikan {pv.base_version || "— (profil pertama)"}
        {pv.restored_from ? ` · isi dari versi ${pv.restored_from}` : ""}.</p>
      {none ? (
        <p className="text-fs-12 text-kn-text-2" data-testid="u300-radio-no-change">Tidak ada perubahan dibanding versi aktif.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-fs-12" data-testid="u300-radio-changes">
            <thead><tr className="text-left text-kn-text-2"><th className="py-1 pr-2">Pengaturan</th>
              <th className="px-1">Sebelum</th><th className="px-1">Sesudah</th></tr></thead>
            <tbody>
              {fields.map((c) => (
                <tr key={c.key} className="border-t border-kn-divider">
                  <td className="py-1 pr-2">{c.label}</td><td className="px-1 text-kn-text-2">{c.old}</td>
                  <td className="px-1 font-semibold">{c.new}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {technical.length > 0 && (
            <details className="mt-2 text-fs-12" data-testid="u300-radio-technical">
              <summary className="cursor-pointer text-kn-text-2">Perubahan teknis lain ({technical.length})</summary>
              <ul className="mt-1 space-y-0.5">
                {technical.map((t) => <li key={t.path}><code>{t.path}</code>: {t.old} → <b>{t.new}</b></li>)}
              </ul>
            </details>
          )}
        </div>
      )}
      <Box tone="danger" title="Tidak bisa diterbitkan" items={rev.errors} testId="u300-radio-errors" />
      <Box tone="warning" title="Peringatan radio (diperiksa server)" items={rev.warnings} testId="u300-radio-warnings" />
      {rev.ports?.length > 0 && (
        <p className="text-fs-12 text-kn-text-2" data-testid="u300-radio-eirp">
          Perkiraan EIRP (gain {rev.antenna_gain_dbi} dBi, rugi kabel {rev.cable_loss_db} dB):{" "}
          {rev.ports.map((p) => `port ${p.port} ≈ ${p.eirp_dbm} dBm`).join(" · ")} · batas daya konduksi {rev.max_conducted_dbm} dBm.
        </p>
      )}
      <div>
        <p className="text-fs-12 text-kn-text-2">
          Alasan perubahan {pv.needs_reason ? `(wajib, minimal ${pv.reason_min} huruf — tercatat di jejak audit)` : "(opsional)"}</p>
        <textarea data-testid="u300-radio-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)}
          className="field w-full text-fs-12" aria-label="Alasan perubahan" />
      </div>
      <p className="text-fs-12 text-kn-text-2">Alat menerapkan profil baru saat gate kosong (tidak ada lintasan berjalan) —
        terbitkan saat tidak ada muatan lewat, lalu periksa "nilai aktual dari alat".</p>
    </div>
  );
}

export default function U300RadioForm({ device, radio, baseVersion, source, open, onClose, onPublished }) {
  const limits = radio?.limits;
  const mode = source?.mode || "form";
  const [step, setStep] = useState("edit");
  const [st, setSt] = useState(null);
  const [init, setInit] = useState(null);   // isian saat dibuka (versi aktif) — dasar peringatan perubahan
  const [pv, setPv] = useState(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const base = `${API}/rfid/v2/ops/devices/${encodeURIComponent(device.id)}`;
  const sourceBody = (state) => (mode === "form" ? { form: toPayload(state) }
    : mode === "config" ? { config: source.config } : { restore: source.version });

  useEffect(() => {
    if (!open) return undefined;
    let batal = false;
    setError(""); setReason(""); setPv(null);
    if (mode === "form") {
      setSt(radio?.form ? stateFromForm(radio.form) : null);
      setInit(radio?.form ? stateFromForm(radio.form) : null);
      setStep("edit");
      return undefined;
    }
    setStep("preview"); setBusy(true);
    axios.post(`${base}/radio/preview`, { ...sourceBody(null), base_version: baseVersion || null })
      .then((r) => { if (!batal) setPv(r.data); })
      .catch((e) => { if (!batal) setError(errorText(e)); })
      .finally(() => { if (!batal) setBusy(false); });
    return () => { batal = true; };
  }, [open, source]); // eslint-disable-line react-hooks/exhaustive-deps

  const errs = st && mode === "form" ? validateState(st, limits) : {};
  const runPreview = async () => {
    if (Object.keys(errs).length) { setError("Periksa isian bertanda merah."); return; }
    setBusy(true); setError("");
    try {
      const r = await axios.post(`${base}/radio/preview`, { ...sourceBody(st), base_version: baseVersion || null });
      setPv(r.data); setReason(""); setStep("preview");
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  };
  const publish = async () => {
    setBusy(true); setError("");
    try {
      // M-8 — nama versi dari pratinjau ikut dikirim; server memeriksanya ulang (409 bila ada versi lain terbit).
      const r = await axios.post(`${base}/radio`, { ...sourceBody(st), base_version: baseVersion || null,
        config_version: pv?.config_version, reason: reason.trim() || undefined });
      onPublished?.(r.data);
      onClose?.();
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  };
  const noChange = pv && !(pv.changes?.fields?.length || pv.changes?.technical?.length);
  const reasonShort = pv?.needs_reason && reason.trim().length < (pv?.reason_min || 10);
  const blocked = !pv || busy || (pv.review?.errors || []).length > 0 || noChange || reasonShort;

  const footer = (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {step === "preview" && mode === "form" && (
        <button type="button" className="secondary-button" data-testid="u300-radio-back" disabled={busy}
          onClick={() => { setStep("edit"); setError(""); }}>Kembali ubah</button>
      )}
      <button type="button" className="secondary-button" data-testid="u300-radio-cancel" disabled={busy}
        onClick={() => onClose?.()}>Batal</button>
      {step === "edit" ? (
        <button type="button" className="primary-button" data-testid="u300-radio-preview" disabled={busy || !st}
          onClick={runPreview}>Pratinjau perubahan</button>
      ) : (
        <button type="button" className="primary-button" data-testid="u300-radio-publish" disabled={blocked}
          onClick={publish}>Terbitkan versi baru</button>
      )}
    </div>
  );

  return (
    <FormModal open={open} onClose={onClose} testId="u300-radio-form" icon={RadioTower} size="lg" busy={busy}
      title={`${TITLE[mode]} · ${device?.name || ""}`} error={error} footer={footer}
      subtitle={step === "edit" ? "Ubah nilai lalu periksa pratinjau perbedaan sebelum terbit." : "Periksa perbedaan lama → baru sebelum terbit."}>
      {step === "edit" && st && <EditStep st={st} setSt={setSt} limits={limits} errs={errs} initial={init} />}
      {step === "edit" && !st && <p className="text-fs-12 text-kn-text-2">Profil aktif belum bisa dibaca sebagai form.</p>}
      {step === "preview" && !pv && <div className="h-16 animate-pulse rounded bg-kn-neutral-soft" />}
      {step === "preview" && pv && <PreviewStep pv={pv} reason={reason} setReason={setReason} />}
    </FormModal>
  );
}
