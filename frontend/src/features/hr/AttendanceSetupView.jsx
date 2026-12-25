/**
 * AttendanceSetupView — Pengaturan › SDM › **Shift & Lokasi Absen**, dan (`only="device"`) **Mesin Absen**.
 *
 *  · D-29 / KP-T9 — mesin absen punya tabnya sendiri; di layar ini tersisa tautan ke sana.
 *  · KP-T8 (KP-14) — kunci mesin absen tidak pernah ikut daftar. Kunci tampil SEKALI di jendela "Kunci mesin absen" sesudah
 *    mesin dibuat atau kuncinya diganti (`POST /hr/devices/{id}/rotate-token`); baris hanya menulis akhirannya dan tanda
 *    "Perlu diganti" untuk kunci lama yang pernah terlihat di layar.
 *  · G7-L6 — daftar berkepala kolom dan aksinya bernama; klik baris membuka rincian. Kata teknis diganti kata sehari-hari:
 *    geofence → lokasi absen, token → kunci, sync → terakhir mengirim absen.
 */
import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Copy, Cpu, Crosshair, KeyRound, Pencil, Plus, Power } from "lucide-react";
import KNTimePicker from "@/components/KNTimePicker";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ConfirmModal from "../../components/ConfirmModal";
import DetailPopup from "../../components/DetailPopup";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import LinkCard from "../../components/LinkCard";
import ListToolbar from "../../components/ListToolbar";
import OkNotice from "../../components/OkNotice";
import PageTabs from "../../components/PageTabs";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { can } from "../../config/roles";
import useListSearch from "../../hooks/useListSearch";
import apiErrorText from "../../utils/apiError";
import { formatDateTime, formatQty } from "../../utils/formatters";
import { tutupBilaBerhasil, hasilAksi } from "../../utils/tutupBilaBerhasil";
import Rincian from "../settings/Rincian";

const DAYS = [[1, "Sen"], [2, "Sel"], [3, "Rab"], [4, "Kam"], [5, "Jum"], [6, "Sab"], [7, "Min"]];
const KIND = { shift: "shift", geofence: "lokasi absen", device: "mesin absen" };
const CARI = { shift: "Cari nama shift", geofence: "Cari nama atau alamat", device: "Cari nama, nomor seri, atau lokasi" };
const KOSONG = {
  shift: "Belum ada shift. Tambahkan jam kerja pertama supaya keterlambatan bisa dihitung.",
  geofence: "Belum ada lokasi absen. Tanpa lokasi, absen dari HP tidak dibatasi tempatnya.",
  device: "Belum ada mesin absen. Tambahkan mesinnya untuk mendapat kunci yang dipasang di aplikasi penghubung.",
};
// Literal endpoint paths (statically verifiable FE↔BE contract — verify_api_contract gate)
const ENDPOINTS = {
  shift: { list: `${API}/hr/shifts`, item: (id) => `${API}/hr/shifts/${id}` },
  geofence: { list: `${API}/hr/geofences`, item: (id) => `${API}/hr/geofences/${id}` },
  device: { list: `${API}/hr/devices`, item: (id) => `${API}/hr/devices/${id}`,
    rotate: (id) => `${API}/hr/devices/${id}/rotate-token` },
};
const EMPTY = {
  shift: { name: "", code: "", jam_in: "08:00", jam_out: "17:00", grace_late_min: 10, break_min: 60, work_days: [1, 2, 3, 4, 5] },
  geofence: { name: "", lat: "", lon: "", radius_m: 150, address: "" },
  device: { name: "", code: "", location: "" },
};

const aktif = (r) => r.status !== "inactive";
/** Hari kerja sebagai kalimat pendek: "Sen sampai Jum" bila berurutan, selain itu disebut satu per satu. */
export function hariKerja(list) {
  const h = [...new Set(list || [])].sort((a, b) => a - b);
  if (!h.length) return "Belum dipilih";
  const nama = (d) => DAYS.find((x) => x[0] === d)?.[1] || "";
  const urut = h.length > 2 && h.every((d, i) => i === 0 || d === h[i - 1] + 1);
  return urut ? `${nama(h[0])} sampai ${nama(h[h.length - 1])}` : h.map(nama).join(", ");
}
const petaUrl = (r) => `https://www.google.com/maps?q=${Number(r.lat)},${Number(r.lon)}`;

// UAT 24 Okt (audit UI tahap 2) — G5-28: penanda wajib (*) / "(opsional)" seragam.
function Field({ label, required = false, optional = false, children }) {
  return (
    <div>
      <span className="form-label mb-1 block">{label}{required && <span className="text-kn-danger-text"> *</span>}{optional && <span className="font-normal text-kn-text-2"> (opsional)</span>}</span>
      {children}
    </div>
  );
}
const Status = ({ r }) => <StatusBadge testId={`setup-status-${r.id}`} tone={aktif(r) ? "success" : "neutral"} label={aktif(r) ? "Aktif" : "Nonaktif"} />;
const Kunci = ({ r }) => (
  <span className="inline-flex flex-wrap items-center gap-1.5">
    <span data-testid={`device-token-${r.id}`}>{r.device_token_hint ? `Berakhiran …${r.device_token_hint}` : "Belum ada kunci"}</span>
    {r.token_rotation_required && <StatusBadge testId={`device-token-warn-${r.id}`} tone="warning" label="Perlu diganti" title="Kunci lama pernah terlihat di layar." />}
  </span>
);

const KOLOM = {
  shift: [
    { key: "jam_in", header: "Jam kerja", mobile: "field", render: (r) => `${r.jam_in} sampai ${r.jam_out}` },
    { key: "work_days", header: "Hari kerja", mobile: "field", render: (r) => hariKerja(r.work_days) },
    { key: "grace_late_min", header: "Toleransi telat", align: "right", mobile: "field", render: (r) => `${r.grace_late_min ?? 0} menit` },
    { key: "break_min", header: "Istirahat", align: "right", mobile: "field", render: (r) => `${r.break_min ?? 0} menit` },
  ],
  geofence: [
    { key: "address", header: "Alamat", wrap: true, mobile: "field", render: (r) => r.address || "Belum diisi" },
    { key: "radius_m", header: "Jarak yang diizinkan", align: "right", mobile: "field", render: (r) => `${formatQty(r.radius_m)} meter` },
  ],
  device: [
    { key: "code", header: "Nomor seri", mobile: "field", render: (r) => r.code || "Belum diisi" },
    { key: "location", header: "Dipasang di", mobile: "field", render: (r) => r.location || "Belum diisi" },
    { key: "last_sync", header: "Terakhir mengirim absen", mobile: "field", render: (r) => (r.last_sync ? formatDateTime(r.last_sync) : "Belum pernah") },
    { key: "device_token_hint", header: "Kunci", mobile: "field", render: (r) => <Kunci r={r} /> },
  ],
};

export default function AttendanceSetupView({ currentUser, selectedEntity, only = "" }) {
  const canManage = can(currentUser?.permissions, "hr", "manage_attendance");   // Sisir gerbang peran (2026-10-20) — endpoint absensi/cuti/lembur/KPI
  const deviceOnly = only === "device";
  const [tab, setTab] = useState(deviceOnly ? "device" : "shift");
  const params = useMemo(() => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), [selectedEntity]);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [status, setStatus] = useState("");
  const [bukaId, setBukaId] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [form, setForm] = useState(EMPTY[deviceOnly ? "device" : "shift"]);
  const [editId, setEditId] = useState(null);
  const [saving, setSaving] = useState(false);
  const [deactivate, setDeactivate] = useState(null);
  const [copied, setCopied] = useState(false);
  const [rotate, setRotate] = useState(null);          // KP-T8 — mesin yang akan diganti kuncinya
  const [shownToken, setShownToken] = useState(null);  // KP-T8 — {name, token} tampil sekali
  const [formErr, setFormErr] = useState("");
  const jenis = KIND[tab];
  // G5-28: tombol simpan nonaktif sampai isian wajib terisi; galat simpan tampil DI DALAM pop-up.
  const missing = !form.name?.trim() ? "Nama"
    : tab === "shift" && (!form.jam_in || !form.jam_out) ? "Jam masuk dan jam keluar"
      : tab === "geofence" && (String(form.lat ?? "").trim() === "" || String(form.lon ?? "").trim() === "") ? "Titik lokasi"
        : "";

  useEffect(() => { setItems([]); setBukaId(""); load(); }, [tab, selectedEntity]); // eslint-disable-line

  async function load() {
    setLoading(true);
    try {
      const r = await axios.get(ENDPOINTS[tab].list, { params });
      setItems(Array.isArray(r.data) ? r.data : []); setError("");
    } catch (e) { setError(apiErrorText(e, `Gagal memuat ${jenis}.`)); }
    finally { setLoading(false); }
  }
  function openCreate() { setEditId(null); setForm({ ...EMPTY[tab] }); setFormErr(""); setDrawerOpen(true); }
  function openEdit(it) {
    setBukaId("");
    setEditId(it.id);
    setForm({ ...EMPTY[tab], ...it, lat: it.lat != null ? String(it.lat) : "", lon: it.lon != null ? String(it.lon) : "" });
    setFormErr("");
    setDrawerOpen(true);
  }
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const toggleDay = (d) => set("work_days", (form.work_days || []).includes(d) ? form.work_days.filter((x) => x !== d) : [...(form.work_days || []), d].sort());

  function useMyLocation() {
    if (!navigator.geolocation) { setFormErr("Peramban ini tidak bisa membaca lokasi."); return; }
    navigator.geolocation.getCurrentPosition(
      (pos) => setForm((f) => ({ ...f, lat: pos.coords.latitude.toFixed(6), lon: pos.coords.longitude.toFixed(6) })),
      () => setFormErr("Lokasi tidak terbaca. Pastikan izin lokasi menyala."), { enableHighAccuracy: true, timeout: 10000 });
  }

  async function submit() {
    if (missing) { setFormErr(`${missing} wajib diisi.`); return; }
    setSaving(true); setFormErr("");
    let payload = { ...form };
    if (tab === "geofence") payload = { ...payload, lat: parseFloat(form.lat) || 0, lon: parseFloat(form.lon) || 0, radius_m: parseInt(form.radius_m) || 150 };
    if (tab === "shift") payload = { ...payload, grace_late_min: parseInt(form.grace_late_min) || 0, break_min: parseInt(form.break_min) || 0 };
    if (selectedEntity && selectedEntity !== "all") payload.entity_id = selectedEntity;
    try {
      if (editId) await axios.patch(ENDPOINTS[tab].item(editId), { data: payload });
      else {
        const r = await axios.post(ENDPOINTS[tab].list, payload);
        if (tab === "device" && r.data?.device_token) showToken(r.data.name, r.data.device_token);
      }
      setNotice(editId ? `${form.name} disimpan.` : `${form.name} ditambahkan.`); setDrawerOpen(false); load();
    } catch (e) { setFormErr(apiErrorText(e, `Gagal menyimpan ${jenis}.`)); }
    finally { setSaving(false); }
  }
  async function doDeactivate(it) {
    return tutupBilaBerhasil(() => axios.delete(ENDPOINTS[tab].item(it.id)), () => {
      setDeactivate(null); setNotice(`${it.name} dinonaktifkan.`); setBukaId(""); load();
    }, "Gagal menonaktifkan.");
  }
  function showToken(name, token) { setCopied(false); setShownToken({ name, token }); }
  function copyToken() { navigator.clipboard?.writeText(shownToken?.token || ""); setCopied(true); }
  async function doRotate(it) {
    const r = await hasilAksi(() => axios.post(ENDPOINTS.device.rotate(it.id)), "Gagal mengganti kunci.");
    if (r.ok) { setRotate(null); setBukaId(""); showToken(it.name, r.hasil.data.device_token); load(); }
    return r;
  }

  const tersaring = useMemo(() => items.filter((r) => !status || (status === "aktif") === aktif(r)), [items, status]);
  const srch = useListSearch(tersaring, ["name", "code", "address", "location"], { testId: "setup" });
  const buka = items.find((r) => r.id === bukaId);
  const semuaPt = !selectedEntity || selectedEntity === "all";
  const kolom = [
    { key: "name", header: "Nama", mobile: "title", wrap: true, render: (r) => <span className="font-semibold">{r.name}</span> },
    ...(semuaPt ? [{ key: "entity_id", header: "PT", mobile: "field", render: (r) => <EntityBadge entityId={r.entity_id} /> }] : []),
    ...KOLOM[tab],
    { key: "status", header: "Status", mobile: "badge", render: (r) => <Status r={r} /> },
  ];
  const tombol = (r, di = "") => canManage && (
    <>
      <Button kecil={!di} icon={Pencil} testId={`setup-edit-${r.id}${di}`} onClick={() => openEdit(r)}>Ubah</Button>
      {tab === "device" && <Button kecil={!di} icon={KeyRound} testId={`device-rotate-${r.id}${di}`} onClick={() => setRotate(r)}>{r.device_token_hint ? "Ganti kunci" : "Buat kunci"}</Button>}
      {/* Mesin absen: kolomnya banyak, jadi Nonaktifkan cukup di rincian. */}
      {aktif(r) && (di || tab !== "device") && <Button jenis={di ? "bahaya" : "teks"} kecil={!di} icon={Power} testId={`setup-deactivate-${r.id}${di}`} onClick={() => setDeactivate(r)}>Nonaktifkan</Button>}
    </>
  );

  return (
    <div data-testid={deviceOnly ? "attendance-devices-view" : "attendance-setup-view"}>
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="setup-notice" />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="setup-error" />
      {!deviceOnly && (
        <PageTabs testId="setup-tabs" tabTestId={(k) => `setup-tab-${k}`} value={tab} onChange={setTab} ariaLabel="Shift dan lokasi absen"
          tabs={[{ key: "shift", label: "Shift" }, { key: "geofence", label: "Lokasi absen" }]} />
      )}
      <ListToolbar testId="setup-bilah" count={loading ? "" : `${srch.shown.length} ${jenis}`}
        actions={canManage ? <Button jenis="utama" icon={Plus} testId="setup-create-button" onClick={openCreate}>Tambah {jenis}</Button> : null}>
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder={CARI[tab]} testId="setup-search" />
        <FilterSelect testId="setup-status-filter" ariaLabel="Status" value={status} onChange={setStatus}
          options={[{ key: "", label: "Semua status" }, { key: "aktif", label: "Aktif" }, { key: "nonaktif", label: "Nonaktif" }]} />
      </ListToolbar>
      <ResponsiveTable testId="setup" rows={srch.pageRows} columns={kolom} loading={loading && !items.length} what={jenis}
        rowTestId={(r) => `setup-row-${r.id}`} onRowClick={(r) => setBukaId(r.id)} activeKey={bukaId} footer={srch.pager}
        actions={canManage ? (r) => tombol(r) : undefined}
        filtered={!!(srch.q.trim() || status)} onReset={() => { srch.setQ(""); setStatus(""); }}
        empty={(srch.q.trim() || status) ? null : <span data-testid="setup-empty">{KOSONG[tab]}</span>} />
      {/* D-29 — mesin absen dikelola di tab Mesin Absen. */}
      {!deviceOnly && <LinkCard testId="setup-devices-link" icon={Cpu} what="Mesin absen" className="mt-3"
        where="Pengaturan › SDM › Mesin Absen" view="settings-attendance-devices" />}

      <DetailPopup open={!!buka} onClose={() => setBukaId("")} title={buka?.name || ""} testId="setup-rincian" maxWidth="max-w-xl"
        badges={buka ? <Status r={buka} /> : null} footer={buka ? tombol(buka, "-rincian") : null}>
        {buka ? (
          <>
            <Rincian isi={[["PT", <EntityBadge key="pt" entityId={buka.entity_id} />],
              ...KOLOM[tab].map((k) => [k.header, k.render(buka)]),
              tab === "geofence" ? ["Titik di peta", <a key="peta" className="cfg-link-btn" data-testid="setup-peta" href={petaUrl(buka)} target="_blank" rel="noreferrer">{Number(buka.lat).toFixed(5)}, {Number(buka.lon).toFixed(5)}</a>] : null]} />
            {tab === "device" && buka.token_rotation_required ? (
              <p className="cfg-pita mt-3"><AlertTriangle size={14} className="shrink-0 text-kn-warning-text" aria-hidden="true" /><span>Kunci mesin ini pernah terlihat di layar. Ganti kuncinya, lalu pasang kunci baru di aplikasi penghubung.</span></p>
            ) : null}
          </>
        ) : null}
      </DetailPopup>

      <FormModal open={drawerOpen} onClose={() => setDrawerOpen(false)} testId="setup-drawer" size="md"
        title={editId ? `Ubah ${form.name || jenis}` : `Tambah ${jenis}`}
        onSubmit={submit} busy={saving} error={formErr} submitDisabled={!!missing}
        submitLabel="Simpan" submitTestId="setup-save" cancelTestId="setup-cancel">
        <div className="grid gap-3">
          <Field label="Nama" required><input data-testid="setup-name" value={form.name} onChange={(e) => set("name", e.target.value)} className="field" placeholder={tab === "shift" ? "mis. Shift Pagi" : tab === "geofence" ? "mis. Kantor Pusat" : "mis. Mesin absen pintu utama"} /></Field>

          {tab === "shift" && (<>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Jam masuk" required><KNTimePicker data-testid="setup-jam-in" clearable={false} value={form.jam_in} onChange={(v) => set("jam_in", v)} /></Field>
              <Field label="Jam keluar" required><KNTimePicker data-testid="setup-jam-out" clearable={false} value={form.jam_out} onChange={(v) => set("jam_out", v)} /></Field>
              <Field label="Toleransi telat (menit)"><input data-testid="setup-grace" type="number" min="0" value={form.grace_late_min} onChange={(e) => set("grace_late_min", e.target.value)} className="field tabular-nums" /></Field>
              <Field label="Istirahat (menit)"><input data-testid="setup-break" type="number" min="0" value={form.break_min} onChange={(e) => set("break_min", e.target.value)} className="field tabular-nums" /></Field>
            </div>
            <Field label="Hari kerja">
              <div className="flex flex-wrap gap-1.5">
                {DAYS.map(([d, lbl]) => {
                  const on = (form.work_days || []).includes(d);
                  return <Button key={d} kecil jenis={on ? "utama" : "biasa"} testId={`setup-day-${d}`} onClick={() => toggleDay(d)} aria-pressed={on}>{lbl}</Button>;
                })}
              </div>
            </Field>
          </>)}

          {tab === "geofence" && (<>
            <Button icon={Crosshair} testId="setup-use-location" onClick={useMyLocation}>Pakai lokasi saya sekarang</Button>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Garis lintang" required><input data-testid="setup-lat" inputMode="decimal" value={form.lat} onChange={(e) => set("lat", e.target.value)} className="field tabular-nums" placeholder="mis. -6.9" /></Field>
              <Field label="Garis bujur" required><input data-testid="setup-lon" inputMode="decimal" value={form.lon} onChange={(e) => set("lon", e.target.value)} className="field tabular-nums" placeholder="mis. 107.6" /></Field>
            </div>
            <Field label="Jarak yang diizinkan (meter)"><input data-testid="setup-radius" type="number" min="1" value={form.radius_m} onChange={(e) => set("radius_m", e.target.value)} className="field tabular-nums" /></Field>
            <Field label="Alamat" optional><input data-testid="setup-address" value={form.address} onChange={(e) => set("address", e.target.value)} className="field" placeholder="mis. Jl. Asia Afrika No. 1" /></Field>
          </>)}

          {tab === "device" && (<>
            <Field label="Nomor seri" optional><input data-testid="setup-code" value={form.code} onChange={(e) => set("code", e.target.value)} className="field" placeholder="Lihat label di mesin" /></Field>
            <Field label="Dipasang di" optional><input data-testid="setup-location" value={form.location} onChange={(e) => set("location", e.target.value)} className="field" placeholder="mis. Lobi kantor pusat" /></Field>
            {!editId && <p className="text-fs-13 text-kn-text-2">Sesudah disimpan, kunci mesin tampil sekali untuk dipasang di aplikasi penghubung mesin absen.</p>}
          </>)}
        </div>
      </FormModal>

      <ConfirmModal open={!!deactivate} title={`Nonaktifkan ${deactivate?.name || ""}?`}
        message={`Tidak dipakai lagi untuk absen baru. Catatan absen yang sudah ada tidak berubah.`} confirmLabel="Nonaktifkan" danger
        onConfirm={() => doDeactivate(deactivate)} onCancel={() => setDeactivate(null)} testId="setup-deactivate-modal" />

      {/* KP-T8 — ganti kunci: kunci lama langsung tidak berlaku. */}
      <ConfirmModal open={!!rotate} title={`Ganti kunci ${rotate?.name || ""}?`}
        message="Mesin yang masih memakai kunci lama berhenti mengirim absen sampai diisi kunci baru." confirmLabel="Ganti kunci"
        onConfirm={() => doRotate(rotate)} onCancel={() => setRotate(null)} testId="device-rotate-modal" />

      {/* KP-T8 — kunci tampil sekali (server hanya menyimpan sidik jarinya). */}
      <FormModal open={!!shownToken} onClose={() => setShownToken(null)} testId="device-token-modal" size="sm" dirty={false}
        title="Kunci mesin absen" subtitle={shownToken?.name || ""}
        footer={<div className="kn-modal-actions"><Button jenis="utama" testId="device-token-done" onClick={() => setShownToken(null)}>Selesai</Button></div>}>
        <div className="grid gap-3">
          <p className="cfg-pita"><AlertTriangle size={14} className="shrink-0 text-kn-warning-text" aria-hidden="true" /><b>Kunci hanya ditampilkan sekali. Simpan sekarang.</b></p>
          <code data-testid="device-token-value" className="block break-all rounded-md bg-kn-neutral-soft px-3 py-2 text-fs-13 text-kn-text">{shownToken?.token}</code>
          <Button icon={copied ? CheckCircle2 : Copy} testId="device-token-copy" onClick={copyToken}>{copied ? "Kunci disalin" : "Salin kunci"}</Button>
        </div>
      </FormModal>
    </div>
  );
}
