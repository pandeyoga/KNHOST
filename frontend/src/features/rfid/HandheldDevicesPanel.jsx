/**
 * HandheldDevicesPanel (RFID-C, rancangan paket C 20 Des 2026) — bagian **"Perangkat handheld (C5)"** di Pengaturan ›
 * Sistem › Perangkat RFID. Layar provisioning C5 menunjuk ke sini ("Di ERP: menu Perangkat handheld → buat atau rotasi
 * key → QR tampil sekali"); palet Ctrl+K "Perangkat handheld" = alias `rfid-handheld` (viewAliases, gulir ke bagian ini).
 *
 * Daftar `GET /api/handheld/devices` (izin `wms.view`, saringan gudang + cakupan lokasi): kode, gudang & jangkauan,
 * status dari UMUR DETAK (dihitung ulang tiap 15 dtk, daftar dimuat ulang tiap 60 dtk + sinyal `rfid`/`handheld`),
 * operator yang sedang masuk, versi aplikasi, batch terakhir (jenis tugas, preset, dBm), versi profil radio ERP vs yang
 * terakhir diambil alat. Aksi (izin, bukan nama peran — 02_STANDAR §3 Z2):
 *   · `rfid_device.configure` — Daftarkan C5 (QR sekali tampil), Ganti kunci & QR, Aktifkan kembali, Radio.
 *   · `rfid_device.revoke`    — Cabut (alasan ≥ 5 huruf; kunci dibuang; operator yang masuk dikeluarkan).
 * Kunci/QR hanya ada di `grant` selama pop-up QR terbuka (lihat HandheldQrModal).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Ban, KeyRound, Plus, Power, RadioTower, RefreshCw, Smartphone } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import StatusBadge from "../../components/StatusBadge";
import ErrorNotice from "../../components/ErrorNotice";
import axios, { API, BACKEND_URL } from "../../services/apiClient";
import { askConfirm, askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { canCurrent } from "../../config/roles";
import useViewPreset from "../../hooks/useViewPreset";
import usePolling from "./usePolling";
import { EmptyBox, SectionCard, fmtTime } from "./rfidShared";
import { RFID_TOPICS, useRfidLive, useTurnLoader } from "./useRfidLive";
import HandheldRadioModal from "./HandheldRadioModal";   // DS-T21 — layar Radio C5 (tetap)
import HandheldQrModal from "./HandheldQrModal";
import {
  REVOKE_MIN, SCOPE_OPTS, STALE_AFTER_SEC, apiBaseUrl, baseUrlError, lastBatchText, profileInfo, registerErrors,
  scopeText, statusOf,
} from "./handheldDevices";

const EMPTY_REG = { name: "", code: "", warehouse_id: "", scope_level: "site", base_url: "" };
const PROFILE_TONE = { same: "success", different: "warning", unreported: "neutral" };
const defaultBaseUrl = () => apiBaseUrl(BACKEND_URL, typeof window !== "undefined" ? window.location.origin : "");

function Field({ label, error, children, testId }) {
  return (
    <div>
      <label className="text-fs-12 text-kn-text-2">{label}</label>
      <div className="mt-1">{children}</div>
      {error && <p data-testid={testId} className="mt-0.5 text-fs-12 text-kn-danger-text">{error}</p>}
    </div>
  );
}

export default function HandheldDevicesPanel({ whId = "", warehouses = [], onChanged }) {
  const canConfigure = canCurrent("rfid_device", "configure");
  const canRevoke = canCurrent("rfid_device", "revoke");
  const [rows, setRows] = useState([]);
  const [meta, setMeta] = useState({ fetchedAt: 0, staleAfterSec: STALE_AFTER_SEC });
  const [now, setNow] = useState(() => Date.now());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [actionErr, setActionErr] = useState(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [reg, setReg] = useState(null);          // isian "Daftarkan C5" (null = tertutup)
  const [regErr, setRegErr] = useState("");
  const [rotate, setRotate] = useState(null);    // { device, base_url, afterEnable }
  const [rotateErr, setRotateErr] = useState("");
  const [grant, setGrant] = useState(null);      // jawaban sekali tampil (QR + kunci) — dibuang saat pop-up ditutup
  const [radioDevice, setRadioDevice] = useState(null);
  const anchor = useRef(null);

  const ambil = useCallback(async () => {
    const r = await axios.get(`${API}/handheld/devices`, { params: whId ? { warehouse_id: whId } : {} });
    return r.data || {};
  }, [whId]);
  const load = useTurnLoader(ambil, (data) => {
    const t = Date.now();
    setRows(data.devices || []);
    setMeta({ fetchedAt: t, staleAfterSec: Number(data.stale_after_sec) || STALE_AFTER_SEC });
    setNow(t);
  }, { setBusy: setLoading, setError });
  useEffect(() => { load(); }, [load]);
  useRfidLive(RFID_TOPICS.devices, load);
  // Detak alat tidak bersinyal → muat ulang diam tiap 60 dtk; umur detak dihitung ulang tiap 15 dtk.
  usePolling(() => load({ quiet: true }), { intervalMs: 60000, immediate: false }, [load]);
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 15000); return () => clearInterval(t); }, []);
  useViewPreset("settings-devices", (p) => {
    if (p.section === "handheld") setTimeout(() => anchor.current?.scrollIntoView?.({ behavior: "smooth", block: "start" }), 50);
  });

  const flash = (m) => { setMsg(m); setTimeout(() => setMsg(""), 3000); };
  const changed = async () => { await load({ quiet: true }); onChanged?.(); };
  const whOpts = (warehouses || []).map((w) => ({ value: w.id, label: w.name || w.code || "Gudang tanpa nama" }));

  // ── Daftarkan C5 ──
  const openRegister = () => { setRegErr(""); setReg({ ...EMPTY_REG, warehouse_id: whId || "", base_url: defaultBaseUrl() }); };
  const regErrors = reg ? registerErrors(reg) : {};
  const submitRegister = async () => {
    if (Object.keys(regErrors).length) { setRegErr("Periksa isian bertanda merah."); return; }
    setBusy(true); setRegErr("");
    try {
      const r = await axios.post(`${API}/handheld/devices`, {
        name: reg.name.trim(), code: reg.code.trim(), warehouse_id: reg.warehouse_id, scope_level: reg.scope_level,
        base_url: reg.base_url.trim(),
      });
      setReg(null);
      setGrant({ title: "C5 terdaftar. Pindai QR ini dengan alatnya sekarang.", device: r.data.device,
        provisioning: r.data.provisioning, api_key: r.data.api_key });
      await changed();
    } catch (e) { setRegErr(apiErrorText(e, "Gagal mendaftarkan C5")); } finally { setBusy(false); }
  };

  // ── Ganti kunci & QR ──
  const openRotate = (d, afterEnable = false) => { setRotateErr(""); setRotate({ device: d, base_url: defaultBaseUrl(), afterEnable }); };
  const rotateUrlErr = rotate ? baseUrlError(rotate.base_url) : "";
  const submitRotate = async () => {
    if (rotateUrlErr) { setRotateErr(rotateUrlErr); return; }
    setBusy(true); setRotateErr("");
    try {
      const r = await axios.post(`${API}/handheld/devices/${rotate.device.id}/rotate-key`, null,
        { params: { base_url: rotate.base_url.trim() } });
      const d = rotate.device;
      setRotate(null);
      setGrant({ title: "Kunci baru diterbitkan — kunci lama sudah tidak berlaku. Pindai QR ini dengan alatnya.",
        device: r.data.device || d, provisioning: r.data.provisioning, api_key: r.data.api_key });
      await changed();
    } catch (e) { setRotateErr(apiErrorText(e, "Gagal mengganti kunci")); } finally { setBusy(false); }
  };
  const closeGrant = () => setGrant(null);

  // ── Cabut & aktifkan kembali ──
  const revoke = async (d) => {
    const reason = await askReason({
      title: `Cabut ${d.code}?`, danger: true, confirmLabel: "Cabut perangkat", reasonLabel: "Alasan pencabutan",
      reasonPlaceholder: "mis. unit hilang / rusak", reasonMinLength: REVOKE_MIN,
      message: `${d.name || d.code} dinonaktifkan, kuncinya dibuang, dan operator yang sedang masuk dikeluarkan. `
        + "Untuk memakainya lagi: Aktifkan kembali lalu pindai QR baru.",
    });
    if (reason === null) return;
    setBusy(true); setActionErr(null);
    try {
      await axios.post(`${API}/handheld/devices/${d.id}/revoke`, { reason: reason.trim() });
      flash(`${d.code} dicabut.`);
      await changed();
    } catch (e) { setActionErr(apiErrorText(e, "Gagal mencabut perangkat")); } finally { setBusy(false); }
  };
  const enable = async (d) => {
    if (!(await askConfirm({
      title: `Aktifkan kembali ${d.code}?`, confirmLabel: "Aktifkan",
      message: d.revoked_at ? "Kunci lama sudah dibuang saat dicabut. Sesudah diaktifkan, buat QR baru lalu pindai dengan alatnya."
        : "Alat boleh tersambung lagi dengan kuncinya yang sekarang.",
    }))) return;
    setBusy(true); setActionErr(null);
    try {
      const r = await axios.post(`${API}/handheld/devices/${d.id}/enable`);
      await changed();
      if (r.data?.needs_new_key) openRotate(r.data, true);
      else flash(`${d.code} aktif kembali.`);
    } catch (e) { setActionErr(apiErrorText(e, "Gagal mengaktifkan perangkat")); } finally { setBusy(false); }
  };

  return (
    <div ref={anchor} id="perangkat-handheld" data-testid="handheld-devices">
      <SectionCard title="Perangkat handheld (C5)" testId="handheld-devices-card" right={(
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="secondary-button btn-sm" data-testid="hh-refresh" onClick={() => load()}>
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} /> Muat ulang
          </button>
          {canConfigure && (
            <button type="button" className="primary-button btn-sm" data-testid="hh-register-open" onClick={openRegister}>
              <Plus size={13} /> Daftarkan C5
            </button>
          )}
        </div>
      )}>
        <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="hh-intro">
          Pembaca genggam Chainway C5. Status dihitung dari laporan terakhir alat: tersambung bila melapor dalam
          {" "}{Math.round(meta.staleAfterSec / 60)} menit terakhir. QR pemasangan hanya tampil sekali, saat C5 didaftarkan
          atau kuncinya diganti.
        </p>
        {msg && <p data-testid="hh-msg" className="mb-2 rounded-lg bg-kn-success-soft px-3 py-2 text-fs-12 font-semibold text-kn-success-text">{msg}</p>}
        {actionErr && <ErrorNotice message={actionErr} onDismiss={() => setActionErr(null)} testId="hh-action-error" />}
        {error && rows.length > 0 && <ErrorNotice message={error} onRetry={() => load()} testId="hh-load-error" />}
        {rows.length === 0 ? (
          <EmptyBox icon={Smartphone} loading={loading} error={error} onRetry={() => load()} what="perangkat handheld"
            text={canConfigure ? "Belum ada C5 terdaftar. Klik Daftarkan C5." : "Belum ada C5 terdaftar."} testId="hh-empty" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-fs-12" data-testid="hh-table">
              <thead>
                <tr className="border-b border-kn-divider text-left text-kn-text-2">
                  <th className="py-1.5 pr-2">Kode</th><th className="pr-2">Gudang · jangkauan</th><th className="pr-2">Status</th>
                  <th className="pr-2">Operator</th><th className="pr-2">Versi aplikasi</th><th className="pr-2">Batch terakhir</th>
                  <th className="pr-2">Profil radio (ERP / alat)</th><th className="text-right">Aksi</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((d) => {
                  const st = statusOf(d, { fetchedAt: meta.fetchedAt, now, staleAfterSec: meta.staleAfterSec });
                  const pi = profileInfo(d);
                  const revoked = st.code === "revoked";
                  return (
                    <tr key={d.id} data-testid={`hh-row-${d.id}`} className="border-b border-kn-divider align-top">
                      <td className="py-2 pr-2">
                        <p className="font-mono font-semibold">{d.code}</p>
                        <p className="text-kn-text-2">{d.name}</p>
                      </td>
                      <td className="py-2 pr-2" data-testid={`hh-wh-${d.id}`}>
                        <p>{d.warehouse_name || "Gudang tanpa nama"}</p>
                        <p className="text-kn-text-2">{scopeText(d)}</p>
                      </td>
                      <td className="py-2 pr-2">
                        <StatusBadge tone={st.tone} icon={st.icon} label={st.label} testId={`hh-status-${d.id}`} />
                        {revoked ? (
                          <p className="mt-0.5 text-kn-text-2" data-testid={`hh-revoked-${d.id}`}>
                            {d.revoked_reason}{d.revoked_at ? ` · ${fmtTime(d.revoked_at)}` : ""}{d.revoked_by ? ` · ${d.revoked_by}` : ""}
                          </p>
                        ) : d.last_heartbeat ? <p className="mt-0.5 text-kn-text-2">laporan terakhir {fmtTime(d.last_heartbeat)}</p> : null}
                      </td>
                      <td className="py-2 pr-2" data-testid={`hh-operator-${d.id}`}>
                        {d.operator ? (
                          <><p>{d.operator.user_name}</p><p className="text-kn-text-2">sejak {fmtTime(d.operator.started_at)}</p></>
                        ) : <span className="text-kn-text-2">—</span>}
                      </td>
                      <td className="py-2 pr-2" data-testid={`hh-app-${d.id}`}>
                        {d.app_version ? <span className="font-mono">{d.app_version}</span> : <span className="text-kn-text-2">belum dilaporkan</span>}
                      </td>
                      <td className="py-2 pr-2" data-testid={`hh-batch-${d.id}`}>
                        {d.last_batch ? (
                          <><p>{fmtTime(d.last_batch.at)}</p><p className="text-kn-text-2">{lastBatchText(d.last_batch)}</p></>
                        ) : <span className="text-kn-text-2">belum ada batch</span>}
                      </td>
                      <td className="py-2 pr-2" data-testid={`hh-profile-${d.id}`}>
                        <p className="font-mono">{pi.erp || "—"} / {pi.device || "belum dilaporkan"}</p>
                        <StatusBadge tone={PROFILE_TONE[pi.state]} icon={pi.state === "same" ? "check" : pi.state === "different" ? "alert" : "circle"}
                          label={pi.text} testId={`hh-profile-state-${d.id}`} />
                        {d.profile_seen?.at && <p className="mt-0.5 text-kn-text-2">diambil alat {fmtTime(d.profile_seen.at)}</p>}
                      </td>
                      <td className="py-2 text-right">
                        <div className="flex flex-wrap justify-end gap-1">
                          {canConfigure && (
                            <button type="button" className="secondary-button btn-sm" data-testid={`rfid-radio-${d.id}`} onClick={() => setRadioDevice(d)}>
                              <RadioTower size={12} /> Radio
                            </button>
                          )}
                          {canConfigure && d.enabled !== false && (
                            <button type="button" className="secondary-button btn-sm" data-testid={`hh-rotate-${d.id}`} disabled={busy}
                              onClick={() => openRotate(d)} title="Terbitkan kunci baru + QR pemasangan; kunci lama langsung mati">
                              <KeyRound size={12} /> {d.has_api_key === false ? "Buat kunci & QR" : "Ganti kunci & QR"}
                            </button>
                          )}
                          {canConfigure && d.enabled === false && (
                            <button type="button" className="secondary-button btn-sm" data-testid={`hh-enable-${d.id}`} disabled={busy}
                              onClick={() => enable(d)}>
                              <Power size={12} /> Aktifkan kembali
                            </button>
                          )}
                          {canRevoke && !revoked && (
                            <button type="button" className="danger-button btn-sm" data-testid={`hh-revoke-${d.id}`} disabled={busy}
                              onClick={() => revoke(d)} title="Cabut akses perangkat (unit hilang/rusak)">
                              <Ban size={12} /> Cabut
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="hh-profile-note">
              Profil radio alat = versi yang terakhir diambil alat dari ERP (saat aplikasi dibuka, sesudah operator masuk,
              dan saat layar pindai dibuka). Setelan lokal ber-PIN di alat tidak dilaporkan ke ERP; daya yang benar-benar
              dipakai tercatat per batch.
            </p>
          </div>
        )}
      </SectionCard>

      <FormModal open={!!reg && canConfigure} onClose={() => !busy && setReg(null)} testId="hh-register" icon={Smartphone}
        title="Daftarkan C5" subtitle="QR pemasangan langsung tampil sesudah disimpan — siapkan alatnya."
        onSubmit={submitRegister} busy={busy} error={regErr} submitLabel="Daftarkan & tampilkan QR" submitTestId="hh-register-submit">
        {reg && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Nama *" error={regErr ? regErrors.name : ""} testId="hh-reg-name-err">
              <input data-testid="hh-reg-name" className="field text-fs-12" value={reg.name} placeholder="mis. C5 Gudang Woven 1"
                onChange={(e) => setReg({ ...reg, name: e.target.value })} />
            </Field>
            <Field label="Kode (opsional)">
              <input data-testid="hh-reg-code" className="field text-fs-12" value={reg.code} placeholder="mis. C5-RCM-01"
                onChange={(e) => setReg({ ...reg, code: e.target.value })} />
            </Field>
            <Field label="Gudang *" error={regErr ? regErrors.warehouse_id : ""} testId="hh-reg-wh-err">
              <KNSelect data-testid="hh-reg-wh" value={reg.warehouse_id} options={whOpts} placeholder="Pilih gudang"
                onValueChange={(v) => setReg({ ...reg, warehouse_id: v })} className="field text-fs-12" />
            </Field>
            <Field label="Jangkauan gudang alat">
              <KNSelect data-testid="hh-reg-scope" value={reg.scope_level} options={SCOPE_OPTS}
                onValueChange={(v) => setReg({ ...reg, scope_level: v })} className="field text-fs-12" />
            </Field>
            <div className="sm:col-span-2">
              <Field label="Alamat server untuk alat *" error={regErrors.base_url} testId="hh-reg-url-err">
                <input data-testid="hh-reg-url" className="field font-mono text-fs-12" value={reg.base_url}
                  onChange={(e) => setReg({ ...reg, base_url: e.target.value })} />
              </Field>
              <p className="mt-0.5 text-fs-12 text-kn-text-2">
                Alamat ERP yang dibuka C5 lewat WiFi gudang. Ikut di QR; tidak disimpan di ERP.
              </p>
            </div>
          </div>
        )}
      </FormModal>

      <FormModal open={!!rotate && canConfigure} onClose={() => !busy && setRotate(null)} testId="hh-rotate" icon={KeyRound}
        title={rotate?.afterEnable ? `${rotate?.device?.code} aktif — buat QR baru` : `Ganti kunci ${rotate?.device?.code || ""}`}
        subtitle="Kunci lama langsung tidak berlaku; alat harus memindai QR baru."
        onSubmit={submitRotate} busy={busy} error={rotateErr}
        submitLabel={rotate?.afterEnable ? "Buat kunci & tampilkan QR" : "Ganti kunci & tampilkan QR"} submitTestId="hh-rotate-submit">
        {rotate && (
          <div className="space-y-2">
            {rotate.afterEnable && (
              <p className="text-fs-12 text-kn-text" data-testid="hh-rotate-after-enable">
                Perangkat sudah aktif kembali, tetapi kuncinya dibuang saat dicabut. Buat kunci baru supaya alat bisa tersambung.
              </p>
            )}
            <Field label="Alamat server untuk alat *" error={rotateUrlErr} testId="hh-rotate-url-err">
              <input data-testid="hh-rotate-url" className="field font-mono text-fs-12" value={rotate.base_url}
                onChange={(e) => setRotate({ ...rotate, base_url: e.target.value })} />
            </Field>
          </div>
        )}
      </FormModal>

      <HandheldQrModal grant={grant} onClose={closeGrant} />

      <HandheldRadioModal device={radioDevice} open={!!radioDevice} onClose={() => setRadioDevice(null)}
        onSaved={() => { flash("Profil radio disimpan. Alat memakai nilai baru saat mengambil profil berikutnya."); changed(); }} />
    </div>
  );
}
