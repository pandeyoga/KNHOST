/**
 * HandheldDevicesPanel (RFID-C, rancangan paket C 20 Des 2026) — bagian **"Pembaca genggam (C5)"** di Pengaturan ›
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
import { Ban, KeyRound, Plus, Power, RadioTower, RefreshCw } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import StatusBadge from "../../components/StatusBadge";
import ErrorNotice from "../../components/ErrorNotice";
import { HelpTip } from "../../components/ListPageParts";
import ListToolbar from "../../components/ListToolbar";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import axios, { API, BACKEND_URL } from "../../services/apiClient";
import { askConfirm, askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { canCurrent } from "../../config/roles";
import useViewPreset from "../../hooks/useViewPreset";
import usePolling from "./usePolling";
import Rincian from "../settings/Rincian";
import { fmtTime } from "./rfidShared";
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
      <span className="form-label mb-1 block">{label}</span>
      {children}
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
  const [bukaId, setBukaId] = useState("");
  const [cari, setCari] = useState("");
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

  const keadaan = (d) => statusOf(d, { fetchedAt: meta.fetchedAt, now, staleAfterSec: meta.staleAfterSec });
  const dicabut = (d) => keadaan(d).code === "revoked";
  const Status = ({ d }) => { const st = keadaan(d); return <StatusBadge tone={st.tone} icon={st.icon} label={st.label} testId={`hh-status-${d.id}`} />; };
  const profil = (d) => {
    const pi = profileInfo(d);
    return (
      <span data-testid={`hh-profile-${d.id}`} className="inline-flex flex-wrap items-center gap-1.5">
        <span>{pi.erp || "belum ada"} / {pi.device || "belum dilaporkan"}</span>
        <StatusBadge tone={PROFILE_TONE[pi.state]} icon={pi.state === "same" ? "check" : pi.state === "different" ? "alert" : "circle"} label={pi.text} testId={`hh-profile-state-${d.id}`} />
      </span>
    );
  };
  const kolom = [
    { key: "name", header: "Alat", mobile: "title", render: (d) => <><span className="font-semibold">{d.name || d.code}</span>{d.name ? <span className="text-kn-text-2"> {d.code}</span> : null}</> },
    { key: "warehouse_name", header: "Gudang", mobile: "subtitle", render: (d) => <span data-testid={`hh-wh-${d.id}`}>{d.warehouse_name || "Gudang tanpa nama"}, {scopeText(d)}</span> },
    { key: "operator", header: "Sedang dipakai", mobile: "field", render: (d) => <span data-testid={`hh-operator-${d.id}`}>{d.operator ? `${d.operator.user_name}, sejak ${fmtTime(d.operator.started_at)}` : "Tidak ada"}</span> },
    { key: "last_batch", header: "Pekerjaan terakhir", mobile: "field", render: (d) => <span data-testid={`hh-batch-${d.id}`}>{d.last_batch ? `${lastBatchText(d.last_batch)}, ${fmtTime(d.last_batch.at)}` : "belum ada batch"}</span> },
    { key: "app_version", header: "Versi aplikasi", mobile: "field", render: (d) => <span data-testid={`hh-app-${d.id}`}>{d.app_version || "belum dilaporkan"}</span> },
    { key: "profile", header: "Setelan radio (ERP / alat)", mobile: "field", render: profil },
    { key: "status", header: "Keadaan", mobile: "badge", render: (d) => (
      <><Status d={d} />{dicabut(d) && d.revoked_reason ? <span className="text-kn-text-2" data-testid={`hh-revoked-${d.id}`}> {d.revoked_reason}</span> : null}</>) },
  ];
  const cocok = rows.filter((d) => `${d.code} ${d.name} ${d.warehouse_name}`.toLowerCase().includes(cari.trim().toLowerCase()));
  const buka = rows.find((d) => d.id === bukaId);
  const tutupLalu = (fn) => () => { setBukaId(""); fn(); };
  const aksi = (d, di = "") => (
    <>
      {canConfigure && <Button kecil={!di} icon={RadioTower} testId={`rfid-radio-${d.id}${di}`} onClick={tutupLalu(() => setRadioDevice(d))}>Radio</Button>}
      {canConfigure && d.enabled !== false && <Button kecil={!di} icon={KeyRound} testId={`hh-rotate-${d.id}${di}`} disabled={busy} onClick={tutupLalu(() => openRotate(d))}>{d.has_api_key === false ? "Buat kunci" : "Ganti kunci"}</Button>}
      {canConfigure && d.enabled === false && <Button jenis="utama" kecil={!di} icon={Power} testId={`hh-enable-${d.id}${di}`} disabled={busy} onClick={tutupLalu(() => enable(d))}>Aktifkan kembali</Button>}
      {canRevoke && !dicabut(d) && <Button jenis={di ? "bahaya" : "teks"} kecil={!di} icon={Ban} testId={`hh-revoke-${d.id}${di}`} disabled={busy} onClick={tutupLalu(() => revoke(d))}>Cabut</Button>}
    </>
  );

  return (
    <div ref={anchor} id="perangkat-handheld" data-testid="handheld-devices">
      <h3 className="cfg-section-title">Pembaca genggam (C5)</h3>
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="hh-msg" />
      <ErrorNotice message={actionErr} onDismiss={() => setActionErr(null)} testId="hh-action-error" />
      {error && rows.length > 0 && <ErrorNotice message={error} onRetry={() => load()} testId="hh-load-error" />}
      <ListToolbar testId="hh-bilah" count={loading ? "" : `${cocok.length} alat`} actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="hh-refresh" onClick={() => load()} disabled={loading} />
          {canConfigure && <Button jenis="utama" icon={Plus} testId="hh-register-open" onClick={openRegister}>Daftarkan C5</Button>}
        </>
      )}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari nama, kode, atau gudang" testId="hh-search" />
        <HelpTip testId="hh-intro" label="Tentang pembaca genggam" text={`Keadaan dihitung dari laporan terakhir alat: tersambung bila melapor dalam ${Math.round(meta.staleAfterSec / 60)} menit terakhir. `
          + "Kode QR pemasangan hanya tampil sekali, saat alat didaftarkan atau kuncinya diganti. Setelan radio alat adalah versi yang terakhir diambilnya dari ERP."} />
      </ListToolbar>
      <ResponsiveTable testId="hh-table" rows={cocok} columns={kolom} loading={loading && !rows.length} error={rows.length ? null : error} onRetry={() => load()}
        what="pembaca genggam" rowTestId={(d) => `hh-row-${d.id}`} onRowClick={(d) => setBukaId(d.id)} activeKey={bukaId} stickyActions
        actions={canConfigure || canRevoke ? (d) => aksi(d) : undefined} filtered={!!cari.trim()} onReset={() => setCari("")}
        empty={cari.trim() ? null : <span data-testid="hh-empty">{canConfigure ? "Belum ada C5 terdaftar. Pakai Daftarkan C5 untuk mendapat kode QR pemasangannya." : "Belum ada C5 terdaftar."}</span>} />

      <DetailPopup open={!!buka} onClose={() => setBukaId("")} title={buka?.name || buka?.code || ""} subtitle={buka?.code} testId="hh-rincian" maxWidth="max-w-2xl"
        badges={buka ? <StatusBadge tone={keadaan(buka).tone} icon={keadaan(buka).icon} label={keadaan(buka).label} /> : null} footer={buka ? aksi(buka, "-rincian") : null}>
        {buka ? (
          <Rincian isi={[["Gudang", buka.warehouse_name || "Gudang tanpa nama"], ["Jangkauan", scopeText(buka)],
            ["Laporan terakhir", buka.last_heartbeat ? fmtTime(buka.last_heartbeat) : "Belum pernah"],
            buka.revoked_reason ? ["Dicabut", `${buka.revoked_reason}${buka.revoked_by ? `, oleh ${buka.revoked_by}` : ""}${buka.revoked_at ? `, ${fmtTime(buka.revoked_at)}` : ""}`] : null,
            ...kolom.slice(2, 5).map((k) => [k.header, k.render(buka)]),
            ["Setelan radio di ERP", profileInfo(buka).erp || "Belum ada"],
            ["Setelan radio di alat", `${profileInfo(buka).device || "Belum dilaporkan"}${buka.profile_seen?.at ? `, diambil ${fmtTime(buka.profile_seen.at)}` : ""}`]]} />
        ) : null}
      </DetailPopup>

      <FormModal open={!!reg && canConfigure} onClose={() => !busy && setReg(null)} testId="hh-register"
        title="Daftarkan C5" subtitle="Kode QR pemasangan langsung tampil sesudah disimpan. Siapkan alatnya."
        onSubmit={submitRegister} busy={busy} error={regErr} submitLabel="Daftarkan & tampilkan QR" submitTestId="hh-register-submit">
        {reg && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Nama *" error={regErr ? regErrors.name : ""} testId="hh-reg-name-err">
              <input data-testid="hh-reg-name" className="field" value={reg.name} placeholder="mis. C5 Gudang Woven 1"
                onChange={(e) => setReg({ ...reg, name: e.target.value })} />
            </Field>
            <Field label="Kode (opsional)">
              <input data-testid="hh-reg-code" className="field" value={reg.code} placeholder="mis. C5-RCM-01"
                onChange={(e) => setReg({ ...reg, code: e.target.value })} />
            </Field>
            <Field label="Gudang *" error={regErr ? regErrors.warehouse_id : ""} testId="hh-reg-wh-err">
              <KNSelect data-testid="hh-reg-wh" value={reg.warehouse_id} options={whOpts} placeholder="Pilih gudang"
                onValueChange={(v) => setReg({ ...reg, warehouse_id: v })} className="field" />
            </Field>
            <Field label="Jangkauan gudang alat">
              <KNSelect data-testid="hh-reg-scope" value={reg.scope_level} options={SCOPE_OPTS}
                onValueChange={(v) => setReg({ ...reg, scope_level: v })} className="field" />
            </Field>
            <div className="sm:col-span-2">
              <Field label="Alamat server untuk alat *" error={regErrors.base_url} testId="hh-reg-url-err">
                <input data-testid="hh-reg-url" className="field" value={reg.base_url}
                  onChange={(e) => setReg({ ...reg, base_url: e.target.value })} />
              </Field>
              <p className="mt-0.5 text-fs-12 text-kn-text-2">
                Alamat ERP yang dibuka C5 lewat WiFi gudang. Ikut di kode QR, tidak disimpan di ERP.
              </p>
            </div>
          </div>
        )}
      </FormModal>

      <FormModal open={!!rotate && canConfigure} onClose={() => !busy && setRotate(null)} testId="hh-rotate"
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
              <input data-testid="hh-rotate-url" className="field" value={rotate.base_url}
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
