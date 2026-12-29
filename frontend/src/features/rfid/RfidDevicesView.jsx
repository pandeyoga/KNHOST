/**
 * RfidDevicesView — perangkat RFID (pembaca / gerbang / printer) per gudang: Pengaturan › Sistem › Perangkat RFID
 * (`settings-devices`, `embedded`); alamat lama `cs-rfid-devices` = alias ke tab itu.
 *
 * G7-L6 — 27 kartu menjadi satu tabel yang bisa dicari dan disaring (gudang, jenis); kartu angka = saringan keadaan. Semua
 * aksi perangkat ada di jendela rincian (klik baris); kunci sambungan tampil sekali di jendelanya sendiri.
 * PREP-D1: "Setelan pembaca" (gerbang/pembaca tetap) membuka panel gate V2 di `DetailModal`.
 * RFID-C: pembaca genggam C5 ada di bagian "Pembaca genggam (C5)" (`HandheldDevicesPanel`), bukan di tabel ini.
 */
import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Copy, KeyRound, Plus, Power, RadioTower, RefreshCw, Trash2, Wifi } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import SaringanGudang from "../../components/SaringanGudang";
import FormModal from "../../components/FormModal";
import DetailModal from "../../components/DetailModal";
import DetailPopup from "../../components/DetailPopup";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import U300Operations from "./U300Operations";
import HandheldDevicesPanel from "./HandheldDevicesPanel";   // RFID-C — C5 (Radio DS-T21 ikut pindah ke sana)
import { canCurrent } from "../../config/roles";
import { HelpTip, PageHeader } from "../../components/ListPageParts";
import axios, { API } from "../../services/apiClient";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { fmtTime, useWarehouses } from "./rfidShared";
import { useLoadTurn } from "../../hooks/useLiveList";
import useListSearch from "../../hooks/useListSearch";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17 — data seketika
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import ListLimitNote from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import Rincian from "../settings/Rincian";

const EMPTY_FORM = { code: "", name: "", type: "gate", direction: "out", warehouse_id: "", location: "" };

const TYPE_LABEL = { gate: "Gerbang", fixed_reader: "Pembaca tetap", handheld: "Pembaca genggam", printer: "Printer RFID" };
const TYPE_OPTS = [
  { value: "gate", label: "Gerbang (pintu masuk/keluar)" },
  { value: "fixed_reader", label: "Pembaca tetap (zona)" },
  { value: "printer", label: "Printer RFID (cetak tag)" },
];
const DIR_OPTS = [{ value: "in", label: "Masuk" }, { value: "out", label: "Keluar" }];
const arah = (d) => (d.type === "gate" ? (d.direction === "in" ? "masuk" : d.direction === "out" ? "keluar" : d.direction || "") : "");
const jenisArah = (d) => [TYPE_LABEL[d.type] || "Perangkat lain", arah(d)].filter(Boolean).join(" ");
const PEMBACA = ["gate", "fixed_reader"];

/** Keadaan satu perangkat untuk kartu angka & lencana: nonaktif | menyala | mati. */
export const keadaan = (d) => (d.enabled === false ? "nonaktif" : d.status === "online" ? "menyala" : "mati");
const KEADAAN = { menyala: ["Menyala", "success"], mati: ["Mati", "neutral"], nonaktif: ["Nonaktif", "danger"] };
const LencanaKeadaan = ({ d }) => (
  <>
    <StatusBadge testId={`rfid-device-status-${d.id}`} tone={KEADAAN[keadaan(d)][1]} label={KEADAAN[keadaan(d)][0]} />
    {d.test_device && <StatusBadge testId={`rfid-device-test-${d.id}`} tone="special" label="Uji" title="Simulator gerbang boleh dijalankan di perangkat ini." />}
  </>
);
const Kunci = ({ d }) => (
  <span className="inline-flex flex-wrap items-center gap-1.5" data-testid={`rfid-apikey-hint-${d.id}`}>
    {d.has_api_key ? `Berakhiran …${d.api_key_hint || "????"}` : "Belum ada"}
    {d.key_rotation_required && <StatusBadge testId={`rfid-apikey-rotate-warn-${d.id}`} tone="danger" label="Wajib diganti" title="Kunci lama pernah terlihat di layar." />}
  </span>
);

/** Hasil "Buat perangkat bawaan" per gudang, termasuk gudang yang dilewati karena sudah punya. */
export function kabarBawaan({ created = 0, gudang = [] }) {
  const baru = gudang.filter((g) => g.dibuat.length).map((g) => `${g.nama} (${g.dibuat.join(", ")})`);
  const lewat = gudang.filter((g) => !g.dibuat.length).map((g) => g.nama);
  return [created ? `${created} perangkat bawaan dibuat: ${baru.join("; ")}.` : "Tidak ada perangkat baru, semua gudang sudah punya gerbang dan pembacanya.",
    created && lewat.length ? `Dilewati karena sudah punya: ${lewat.join(", ")}.` : ""].filter(Boolean).join(" ");
}

export default function RfidDevicesView({ currentUser, embedded = false }) {
  const { warehouses, whId, setWhId, whOpts } = useWarehouses();
  const [devices, setDevices] = useState([]);
  const [devMeta, setDevMeta] = useState(null);   // FIX-7 — jumlah sungguhan (badan respons server)
  const [simMode, setSimMode] = useState(false);   // FIX-3a (K-B3b-09) — detak manual hanya di mode simulasi RFID
  const [readerDevice, setReaderDevice] = useState(null); // PREP-D1 — panel Integrasi U300 (pop-up rincian)
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [msg, setMsg] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [jenis, setJenis] = useState("");
  const [saring, setSaring] = useState("");             // "" | menyala | mati | nonaktif | kunci
  const [bukaId, setBukaId] = useState("");
  const [copied, setCopied] = useState(false);
  const [revealed, setRevealed] = useState(null); // RF-12 — key tampil sekali, hanya di memori layar
  const [form, setForm] = useState(EMPTY_FORM);
  const [formErr, setFormErr] = useState("");
  // Aturan gudang: lokasi perangkat mengikuti master zona/rak/bin gudang — bukan ketik bebas.
  const locOpts = (() => {
    const wh = (warehouses || []).find((w) => w.id === form.warehouse_id);
    const out = [{ value: "", label: "Belum dipilih" }];
    const DOCKS = ["Dock Terima", "Dock Kirim", "Gate Utama"];
    DOCKS.forEach((d) => out.push({ value: d, label: `${d} (area)` }));
    (wh?.zones || []).forEach((z) => {
      out.push({ value: z.name || z.id, label: `Zona ${z.name || "tanpa nama"}` });
      (z.racks || []).forEach((r) => {
        const bins = (r.bins || []).concat(...(r.levels || []).map((lv) => lv.bins || []));
        bins.forEach((b) => { const code = b.code || b.id; out.push({ value: code, label: `${z.name || "Zona"} › ${r.name || r.code || "Rak"} › ${code}` }); });
      });
    });
    return out;
  })();
  // PRN-ERP K6 — wewenang dari izin `rfid_device.configure` (sama dengan backend), bukan nama peran (02_STANDAR §3 Z2).
  const isAdmin = canCurrent("rfid_device", "configure");

  // DS-T17 — `{quiet}` (sinyal `rfid`/`handheld`): tanpa spinner/banner galat; daftar lama tetap bila gagal.
  const loadTurn = useLoadTurn();
  const load = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) { setLoading(true); setError(null); }
    try {
      const params = whId ? { warehouse_id: whId } : {};
      const r = await axios.get(`${API}/rfid/devices`, { params });
      if (!turn.current()) return;
      setDevices(r.data.devices || []);
      setDevMeta(r.data.total !== undefined ? { total: r.data.total, truncated: !!r.data.truncated,
        shown: (r.data.devices || []).length, skip: 0 } : null);
      setSimMode(!!r.data.rfid_simulation);
    } catch (e) {
      if (!turn.current() || turn.quiet) return;
      setError(apiErrorText(e, "Gagal memuat perangkat RFID"));
    } finally { if (turn.end()) setLoading(false); }
  };
  useEffect(() => { load(); }, [whId]); // eslint-disable-line
  useRfidLive(RFID_TOPICS.devices, load);

  const flash = (m) => { setMsg(m); setTimeout(() => setMsg(""), 2500); };
  const issueKey = async (d) => {
    setBusy(true); setError(null);
    try {
      if (d.has_api_key && !(await askConfirm({
        title: `Ganti kunci ${d.code}?`, danger: true, confirmLabel: "Ganti kunci",
        message: "Kunci lama langsung tidak berlaku. Aplikasi penghubung harus diisi kunci baru.",
      }))) return;
      const r = await axios.post(`${API}/rfid/devices/${d.id}/api-key`, null, { params: { regenerate: !!d.has_api_key } });
      setBukaId(""); setCopied(false);
      setRevealed({ id: d.id, code: d.code, key: r.data.api_key });
      flash(d.has_api_key ? "Kunci diganti." : "Kunci dibuat.");
      await load();
    } catch (e) { setError(apiErrorText(e, "Gagal membuat kunci")); } finally { setBusy(false); }
  };
  // UAT 24 Okt (audit UI tahap 2) — dulu langsung POST sekali klik. Server membuat untuk SEMUA gudang (bukan hanya
  // gudang terpilih): 2 gerbang + 1 pembaca tetap per gudang yang belum punya (rfid_service.seed_default_devices).
  const seedDefaults = async () => {
    const n = (warehouses || []).length;
    if (!(await askConfirm({
      title: `Buat perangkat bawaan untuk ${n} gudang?`,
      message: `Untuk setiap gudang dibuat Gerbang Masuk, Gerbang Keluar, dan 1 Pembaca tetap bila gudangnya belum punya (paling banyak ${n * 3} perangkat). Perangkat yang sudah ada tidak diubah.`,
      confirmLabel: "Buat perangkat",
    }))) return;
    setBusy(true); setError(null);
    try { const r = await axios.post(`${API}/rfid/devices/seed-defaults`); flash(kabarBawaan(r.data)); await load(); }
    catch (e) { setError(apiErrorText(e, "Gagal membuat perangkat bawaan")); } finally { setBusy(false); }
  };
  const toggleStatus = async (d) => {
    setBusy(true); setError(null);
    try { await axios.patch(`${API}/rfid/devices/${d.id}`, { status: d.status === "online" ? "offline" : "online" }); await load(); }
    catch (e) { setError(apiErrorText(e, "Gagal mengubah status perangkat")); } finally { setBusy(false); }
  };
  const toggleEnabled = async (d) => {
    if (d.enabled && !(await askConfirm({
      title: `Nonaktifkan ${d.code}?`, danger: true,
      message: "Perangkat nonaktif ditolak sistem (sinyal, kiriman bacaan, dan tugas cetak) sampai diaktifkan lagi.",
    }))) return;
    setBusy(true); setError(null);
    try { await axios.patch(`${API}/rfid/devices/${d.id}`, { enabled: !d.enabled }); await load(); }
    catch (e) { setError(apiErrorText(e, "Gagal mengubah aktivasi perangkat")); } finally { setBusy(false); }
  };
  // FIX-3b (B2b RFID-1/4/9, K-B2b-09) — simulator gate hanya di perangkat bertanda UJI (dan PT bermode simulasi).
  const toggleTestDevice = async (d) => {
    if (!d.test_device && !(await askConfirm({
      title: `Tandai ${d.code} sebagai perangkat uji?`, danger: true,
      message: "Simulator gerbang boleh dijalankan di perangkat ini (hanya untuk PT yang mode simulasi RFID-nya menyala). Jangan tandai perangkat yang dipakai bekerja.",
    }))) return;
    setBusy(true); setError(null);
    try { await axios.patch(`${API}/rfid/devices/${d.id}`, { test_device: !d.test_device }); await load(); }
    catch (e) { setError(apiErrorText(e, "Gagal mengubah penanda perangkat uji")); } finally { setBusy(false); }
  };
  const remove = async (d) => {
    if (!(await askConfirm({
      title: `Hapus perangkat ${d.code}?`, danger: true, confirmLabel: "Hapus",
      message: `${d.name || d.code} di ${d.warehouse_name || "gudang ini"} dihapus dari daftar; kunci aksesnya ikut tidak berlaku.`,
    }))) return;
    setBusy(true); setError(null);
    try { await axios.delete(`${API}/rfid/devices/${d.id}`); setBukaId(""); flash("Perangkat dihapus."); await load(); }
    catch (e) { setError(apiErrorText(e, "Gagal menghapus perangkat")); } finally { setBusy(false); }
  };
  const formValid = !!(form.name.trim() && form.warehouse_id);
  const submit = async () => {
    if (!formValid) { setFormErr("Nama dan gudang wajib diisi"); return; }
    setBusy(true); setFormErr("");
    try {
      await axios.post(`${API}/rfid/devices`, { ...form, direction: form.type === "gate" ? form.direction : undefined });
      flash("Perangkat dibuat."); setShowForm(false);
      setForm(EMPTY_FORM);
      await load();
    } catch (e) { setFormErr(apiErrorText(e, "Gagal membuat perangkat")); } finally { setBusy(false); }
  };
  const closeForm = () => { setShowForm(false); setFormErr(""); };

  const cards = useMemo(() => devices.filter((d) => d.type !== "handheld"), [devices]);   // RFID-C — C5 di bagian Pembaca genggam
  const cocok = (d) => (!jenis || d.type === jenis) && (!saring || (saring === "kunci" ? !!d.key_rotation_required : keadaan(d) === saring));
  const srch = useListSearch(cards.filter(cocok), ["code", "name", "warehouse_name", "location"], { testId: "rfid-devices" });
  const buka = cards.find((d) => d.id === bukaId);
  const hitung = (k) => cards.filter((d) => (k === "kunci" ? d.key_rotation_required : keadaan(d) === k)).length;
  const kartu = (k, label, hint, testId, tone) => ({ label, value: loading ? "" : hitung(k), hint, testId, tone, active: saring === k,
    onClick: hitung(k) || saring === k ? () => setSaring(saring === k ? "" : k) : undefined });
  const whFormOpts = warehouses.map((w) => ({ value: w.id, label: w.name }));
  const kolom = [
    { key: "name", header: "Perangkat", mobile: "title", wrap: true, render: (d) => <><span className="font-semibold">{d.name || d.code}</span>{d.name && d.name !== d.code ? <span className="text-kn-text-2"> {d.code}</span> : null}</> },
    { key: "status", header: "Keadaan", mobile: "badge", render: (d) => <span className="inline-flex gap-1"><LencanaKeadaan d={d} /></span> },
    { key: "type", header: "Jenis", mobile: "subtitle", render: jenisArah },
    { key: "warehouse_name", header: "Gudang", mobile: "field", wrap: true, render: (d) => d.warehouse_name || "Belum dipilih" },
    { key: "location", header: "Letak", mobile: "field", wrap: true, render: (d) => d.location || "Belum diisi" },
    { key: "last_heartbeat", header: "Sinyal terakhir", mobile: "field", render: (d) => (d.last_heartbeat ? fmtTime(d.last_heartbeat) : "Belum pernah") },
  ];
  const setelan = (d, di = "") => (PEMBACA.includes(d.type)
    ? <Button kecil={!di} icon={RadioTower} testId={`rfid-u300-${d.id}${di}`} onClick={() => { setBukaId(""); setReaderDevice(d); }}>Setelan pembaca</Button> : null);
  const aksi = (d) => (
    <>
      {isAdmin && <Button jenis="teks" icon={Trash2} testId={`rfid-del-device-${d.id}`} disabled={busy} onClick={() => remove(d)}>Hapus</Button>}
      {isAdmin && <Button testId={`rfid-test-toggle-${d.id}`} disabled={busy} onClick={() => toggleTestDevice(d)}>{d.test_device ? "Bukan perangkat uji" : "Tandai uji"}</Button>}
      {isAdmin && <Button jenis={d.enabled ? "bahaya" : "utama"} testId={`rfid-enable-toggle-${d.id}`} disabled={busy} onClick={() => toggleEnabled(d)}>{d.enabled ? "Nonaktifkan" : "Aktifkan"}</Button>}
      {isAdmin && (d.status === "online" || simMode) && <Button icon={Power} testId={`rfid-toggle-${d.id}`} disabled={busy || !d.enabled} onClick={() => toggleStatus(d)}>{d.status === "online" ? "Matikan sementara" : "Nyalakan (simulasi)"}</Button>}
      {isAdmin && <Button icon={KeyRound} testId={`rfid-apikey-${d.id}`} disabled={busy} onClick={() => issueKey(d)}>{d.has_api_key ? "Ganti kunci" : "Buat kunci"}</Button>}
      {setelan(d, "-rincian")}
    </>
  );

  return (
    <div data-testid="rfid-devices-view">
      {!embedded && <PageHeader icon={Wifi} testId="rfid-devices-head" title="Perangkat RFID" />}
      <ErrorNotice message={buka ? "" : error} onRetry={load} onDismiss={() => setError(null)} testId="rfid-devices-error" />
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="rfid-devices-msg" />
      <MetricRow testId="rfid-dev-angka" items={[
        kartu("menyala", "Menyala", "Sinyal terakhir masih baru", "rfid-dev-online", "var(--kn-success-text)"),
        kartu("mati", "Mati", "Terdaftar, tidak mengirim sinyal", "rfid-dev-offline"),
        kartu("nonaktif", "Nonaktif", "Kirimannya ditolak", "rfid-dev-disabled"),
        kartu("kunci", "Kunci wajib diganti", "Pernah terlihat di layar", "rfid-dev-rotate", "var(--kn-danger-text)"),
      ]} />
      <ListToolbar testId="rfid-devices-bilah" count={loading ? "" : `${srch.shown.length} perangkat`} actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="rfid-dev-refresh" onClick={() => load()} disabled={loading} />
          <ExportMenu dataset="rfid_devices" label="perangkat-rfid" testId="rfid-devices-export" filters={[whId && ["warehouse_id", "eq", whId]]} />
          {isAdmin && <Button testId="rfid-seed-devices" disabled={busy} onClick={seedDefaults}>Buat perangkat bawaan</Button>}
          {isAdmin && <Button jenis="utama" icon={Plus} testId="rfid-add-device" onClick={() => { setFormErr(""); setShowForm(true); }}>Tambah perangkat</Button>}
        </>
      )}>
        <SaringanGudang testId="rfid-dev-wh" value={whId} onChange={setWhId} options={whOpts} />
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari nama, kode, atau letak" testId="rfid-devices-search" />
        <FilterSelect testId="rfid-dev-type" ariaLabel="Jenis" value={jenis} onChange={setJenis}
          options={[{ key: "", label: "Semua jenis" }, ...["gate", "fixed_reader", "printer"].map((k) => ({ key: k, label: TYPE_LABEL[k], count: cards.filter((d) => d.type === k).length }))]} />
        {!isAdmin && <HelpTip testId="rfid-devices-readonly" label="Hanya lihat" text="Anda dapat melihat, tetapi tidak dapat mengubah perangkat RFID." />}
      </ListToolbar>
      <ListLimitNote meta={devMeta} noun="perangkat" hint="pilih gudang untuk mempersempit." testId="rfid-devices-limit" />
      <ResponsiveTable testId="rfid-device" rows={srch.pageRows} columns={kolom} loading={loading && !devices.length} what="perangkat"
        rowTestId={(d) => `rfid-device-${d.id}`} onRowClick={(d) => setBukaId(d.id)} activeKey={bukaId} footer={srch.pager} actions={(d) => setelan(d)}
        filtered={!!(srch.q.trim() || jenis || saring || whId)} onReset={() => { srch.setQ(""); setJenis(""); setSaring(""); setWhId(""); }}
        empty={(srch.q.trim() || jenis || saring || whId) ? null : isAdmin ? "Belum ada perangkat. Pakai Buat perangkat bawaan untuk membuat gerbang tiap gudang sekaligus." : "Belum ada perangkat RFID terdaftar."} />

      <DetailPopup open={!!buka} onClose={() => setBukaId("")} error={error} onDismissError={() => setError(null)} title={buka?.name || buka?.code || ""} subtitle={buka?.code} testId="rfid-device-rincian"
        maxWidth="max-w-2xl" badges={buka ? <LencanaKeadaan d={buka} /> : null} footer={buka ? aksi(buka) : null}>
        {buka ? (
          <Rincian isi={[["Jenis", jenisArah(buka)], ["Gudang", buka.warehouse_name || "Belum dipilih"], ["Letak", buka.location || "Belum diisi"],
            ["Sinyal terakhir", buka.last_heartbeat ? fmtTime(buka.last_heartbeat) : "Belum pernah"], ["Kunci sambungan", <Kunci key="k" d={buka} />],
            PEMBACA.includes(buka.type) ? ["Cara kirim bacaan", buka.protocol === "v2" ? "Per lintasan (V2)" : "Per bacaan"] : null]} />
        ) : null}
      </DetailPopup>

      {/* RF-12 — kunci tampil sekali, hanya di ingatan layar. */}
      <FormModal open={!!revealed && isAdmin} onClose={() => setRevealed(null)} testId="rfid-apikey-modal" size="sm" dirty={false} title="Kunci sambungan"
        subtitle={revealed?.code || ""} footer={<div className="kn-modal-actions"><Button jenis="utama" testId={`rfid-apikey-dismiss-${revealed?.id}`} onClick={() => setRevealed(null)}>Sudah disimpan</Button></div>}>
        {revealed ? (
          <div className="grid gap-3" data-testid={`rfid-apikey-once-${revealed.id}`}>
            <p className="cfg-pita"><AlertTriangle size={14} className="shrink-0 text-kn-warning-text" aria-hidden="true" /><b>Kunci hanya ditampilkan sekali. Simpan sekarang.</b></p>
            <code data-testid={`rfid-apikey-val-${revealed.id}`} className="block break-all rounded-md bg-kn-neutral-soft px-3 py-2 text-fs-13 text-kn-text">X-Device-Key: {revealed.key}</code>
            <Button icon={copied ? CheckCircle2 : Copy} testId={`rfid-apikey-copy-${revealed.id}`}
              onClick={() => { navigator.clipboard?.writeText(revealed.key); setCopied(true); }}>{copied ? "Kunci disalin" : "Salin kunci"}</Button>
          </div>
        ) : null}
      </FormModal>

      <FormModal open={showForm && isAdmin} onClose={closeForm} testId="rfid-device-form" size="lg"
        title="Tambah perangkat RFID" subtitle="Pembaca genggam C5 didaftarkan di bagian Pembaca genggam di bawah tabel."
        onSubmit={submit} busy={busy} error={formErr} submitDisabled={!formValid} submitLabel="Simpan"
        submitTestId="rfid-form-submit" cancelTestId="rfid-form-cancel">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div><span className="form-label mb-1 block">Kode <span className="font-normal text-kn-text-2">(opsional)</span></span>
              <input data-testid="rfid-form-code" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })}
                className="field" placeholder="mis. GATE-JKT-OUT" /></div>
            <div><span className="form-label mb-1 block">Nama <span className="text-kn-danger-text">*</span></span>
              <input data-testid="rfid-form-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="field" placeholder="mis. Gerbang Keluar Jakarta" /></div>
            <div><span className="form-label mb-1 block">Jenis <span className="text-kn-danger-text">*</span></span>
              <KNSelect data-testid="rfid-form-type" value={form.type} onValueChange={(v) => setForm({ ...form, type: v })} options={TYPE_OPTS} className="field" /></div>
            {form.type === "gate" && (
              <div><span className="form-label mb-1 block">Arah <span className="text-kn-danger-text">*</span></span>
                <KNSelect data-testid="rfid-form-dir" value={form.direction} onValueChange={(v) => setForm({ ...form, direction: v })} options={DIR_OPTS} className="field" /></div>
            )}
            <div><span className="form-label mb-1 block">Gudang <span className="text-kn-danger-text">*</span></span>
              <KNSelect data-testid="rfid-form-wh" value={form.warehouse_id} onValueChange={(v) => setForm({ ...form, warehouse_id: v })} options={whFormOpts} className="field" placeholder="Pilih gudang" /></div>
            <div><span className="form-label mb-1 block">Letak <span className="font-normal text-kn-text-2">(opsional)</span></span>
              <KNSelect data-testid="rfid-form-loc" value={form.location} onValueChange={(v) => setForm({ ...form, location: v })}
                options={locOpts} searchable disabled={!form.warehouse_id} className="field"
                placeholder={form.warehouse_id ? "Pilih zona atau rak" : "Pilih gudang dulu"} /></div>
          </div>
      </FormModal>

      <DetailModal open={!!readerDevice} onClose={() => setReaderDevice(null)} framed size="xl"
        label="Setelan pembaca" testId="rfid-u300-modal">
        {readerDevice && <U300Operations device={readerDevice} isAdmin={isAdmin} />}
      </DetailModal>

      <div className="mt-6">
        <HandheldDevicesPanel whId={whId} warehouses={warehouses} onChanged={() => load({ quiet: true })} />
      </div>
    </div>
  );
}
