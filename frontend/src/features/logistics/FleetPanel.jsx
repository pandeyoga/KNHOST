/** Armada: kendaraan (tersedia, di jalan, perawatan) dan sopir yang bisa ditugaskan. */
import { useEffect, useState } from "react";
import { Pencil, Plus, Wrench } from "lucide-react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import PemilikBarang, { usePemilikBarang } from "../../components/PemilikBarang";   // G3-A
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import SaringanPt from "../../components/SaringanPt";
import StatusBadge from "../../components/StatusBadge";
import useListSearch from "../../hooks/useListSearch";
import { askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { createVehicle, fleetAvailability, setVehicleStatus, updateVehicle } from "./logisticsApi";

const NADA = { available: "success", on_trip: "warning", maintenance: "danger" };
const EMPTY = { plate: "", type: "pickup", name: "", capacity_note: "", default_driver_user_id: "", notes: "" };

export default function FleetPanel({ params, canManage, onOpen, refreshKey }) {
  const [d, setD] = useState(null);
  const srch = useListSearch(d?.vehicles || [], null, { testId: "fleet", pageSize: 20 });
  const [err, setErr] = useState("");
  const [galatForm, setGalatForm] = useState("");
  const [form, setForm] = useState(null);   // null | {…} (baru) | {id,…} (ubah)
  const [busy, setBusy] = useState(false);
  const pemilik = usePemilikBarang();   // kendaraan baru milik satu PT

  async function load() {
    try { setD(await fleetAvailability(params)); setErr(""); }
    catch (e) { setErr(apiErrorText(e, "Gagal memuat armada.")); }
  }
  useEffect(() => { load(); }, [params, refreshKey]); // eslint-disable-line

  async function save() {
    if (!form.id && pemilik.kurang) { setGalatForm("Pilih dulu kendaraan ini milik PT mana."); return; }
    setBusy(true); setGalatForm("");
    try {
      if (form.id) { const { id, ...rest } = form; await updateVehicle(id, rest); notifySuccess("Kendaraan diperbarui"); }
      else { await createVehicle({ ...form, ...pemilik.isian("entity_id") }); notifySuccess("Kendaraan ditambahkan"); }
      setForm(null); await load();
    } catch (e) { setGalatForm(apiErrorText(e, "Gagal menyimpan kendaraan.")); }
    finally { setBusy(false); }
  }
  async function toggleStatus(v) {
    const toMaint = v.status === "available";
    const note = toMaint ? await askReason({ title: `Tandai ${v.plate} sedang perawatan?`, description: "Kendaraan tidak bisa dipilih untuk pengiriman sampai ditandai tersedia lagi.", confirmLabel: "Tandai perawatan", reasonPlaceholder: "Contoh: servis rutin atau ganti ban" }) : "kembali tersedia";
    if (!note) return;
    setBusy(true); setErr("");
    try { await setVehicleStatus(v.id, { status: toMaint ? "maintenance" : "available", note }); notifySuccess(`${v.plate} ${toMaint ? "ditandai perawatan" : "tersedia lagi"}`); await load(); }
    catch (e) { setErr(apiErrorText(e, "Gagal mengubah status.")); }
    finally { setBusy(false); }
  }

  if (err && !d) return <ErrorNotice message={err} onRetry={load} testId="fleet-error" />;
  if (!d) return <EmptyState kind="loading" what="armada" testId="fleet-loading" />;
  const types = Object.entries(d.vehicle_types || {}).map(([value, label]) => ({ value, label }));
  const driverOpts = [{ value: "", label: "Tanpa sopir tetap" }, ...(d.drivers || []).map((u) => ({ value: u.id, label: u.name }))];
  const driverName = (id) => (d.drivers || []).find((u) => u.id === id)?.name || "";

  const kend = d.vehicle_summary || {};
  const buka = (isi) => { setGalatForm(""); setForm(isi); };
  const isian = (k) => ({ className: "field w-full", value: form[k], onChange: (e) => setForm({ ...form, [k]: e.target.value }) });

  return (
    <div className="space-y-5" data-testid="fleet-panel">
      {err && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="fleet-error" />}
      <section className="space-y-2" data-testid="fleet-vehicles">
        <ListToolbar testId="fleet-toolbar" count={`${srch.shown.length} kendaraan: ${kend.available ?? 0} tersedia, ${kend.on_trip ?? 0} di jalan, ${kend.maintenance ?? 0} perawatan`}
          actions={canManage && <Button icon={Plus} testId="fleet-add-button" onClick={() => buka({ ...EMPTY })}>Tambah kendaraan</Button>}>
          <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari plat, jenis, atau sopir" testId="fleet-search" />
          <SaringanPt />
        </ListToolbar>
        <ResponsiveTable testId="fleet" rows={srch.pageRows} rowKey="id" rowTestId={(v) => `fleet-vehicle-${v.id}`} footer={srch.pager} what="kendaraan" filtered={!!srch.q} onReset={() => srch.setQ("")}
          empty={canManage ? "Belum ada kendaraan. Tambahkan supaya bisa dipilih saat membuat pengiriman." : "Belum ada kendaraan."} columns={[
            { key: "plate", header: "Plat", render: (v) => <b>{v.plate}</b> },
            { key: "type_label", header: "Jenis", mobile: "subtitle", render: (v) => [v.type_label, v.name].filter(Boolean).join(", ") },
            { key: "capacity_note", header: "Kapasitas" },
            { key: "driver", header: "Sopir tetap", render: (v) => (v.default_driver_user_id ? driverName(v.default_driver_user_id) || "Ada" : null) },
            { key: "status", header: "Keadaan", mobile: "badge", render: (v) => <><StatusBadge tone={NADA[v.status]} label={v.status_label} testId={`fleet-vehicle-status-${v.id}`} />{v.status === "maintenance" && v.status_note && <span className="block text-fs-12 text-kn-text-2">{v.status_note}</span>}</> },
          ]} actions={(v) => (
            <div className="flex items-center justify-end gap-1">
              {v.status === "on_trip" && v.current_delivery_id && <Button kecil testId={`fleet-vehicle-open-${v.id}`} onClick={() => onOpen(v.current_delivery_id)}>Lihat pengiriman</Button>}
              {v.sumber === "aset" ? <span className="text-fs-12 text-kn-text-2">Diubah di daftar aset</span> : canManage && (
                <RowMenu label={`Aksi ${v.plate}`} testId={`fleet-vehicle-menu-${v.id}`} items={[
                  { key: "ubah", label: "Ubah", icon: Pencil, testId: `fleet-vehicle-edit-${v.id}`, onClick: () => buka({ id: v.id, plate: v.plate, type: v.type, name: v.name || "", capacity_note: v.capacity_note || "", default_driver_user_id: v.default_driver_user_id || "", notes: v.notes || "" }) },
                  v.status !== "on_trip" && { key: "status", label: v.status === "available" ? "Tandai perawatan" : "Tersedia lagi", icon: Wrench, disabled: busy, testId: `fleet-vehicle-toggle-${v.id}`, onClick: () => toggleStatus(v) },
                ]} />)}
            </div>)} />
      </section>

      <section className="space-y-2" data-testid="fleet-drivers">
        <ListToolbar judul="Sopir" />
        <ResponsiveTable testId="fleet-sopir" rows={d.drivers || []} rowKey="id" rowTestId={(u) => `fleet-driver-${u.id}`} what="sopir" empty="Belum ada akun sopir. Tambahkan lewat Pengguna dan Peran." columns={[
          { key: "name", header: "Nama", render: (u) => <b>{u.name}</b> },
          { key: "phone", header: "Telepon", mobile: "subtitle" },
          { key: "status", header: "Keadaan", mobile: "badge", render: (u) => <StatusBadge tone={NADA[u.status]} label={u.status_label} testId={`fleet-driver-status-${u.id}`} /> },
          { key: "delivery", header: "Pengiriman", render: (u) => (u.current_delivery_id ? <button type="button" className="link-button" onClick={() => onOpen(u.current_delivery_id)}>{u.current_delivery_no}</button> : null) },
        ]} />
      </section>

      {form && (
        <FormModal open onClose={() => setForm(null)} title={form.id ? `Ubah kendaraan ${form.plate}` : "Tambah kendaraan"} testId="fleet-form" size="sm" busy={busy} error={galatForm}
          footer={({ tutup }) => (<><Button onClick={tutup} disabled={busy}>Batal</Button><Button jenis="utama" testId="fleet-save" sibuk={busy} disabled={form.plate.trim().length < 3} onClick={save}>Simpan</Button></>)}>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block"><span className="field-label">Plat <span className="req">*</span></span><input data-testid="fleet-plate" placeholder="B 1234 XYZ" {...isian("plate")} /></label>
            {!form.id && <PemilikBarang pemilik={pemilik} label="Milik PT" testId="fleet-pemilik" className="block" labelClassName="field-label" />}
            <label className="block"><span className="field-label">Jenis</span><KNSelect data-testid="fleet-type" value={form.type} onValueChange={(v) => setForm({ ...form, type: v })} className="field w-full" options={types} /></label>
            <label className="block"><span className="field-label">Nama atau merek</span><input data-testid="fleet-name" placeholder="mis. Hino Dutro" {...isian("name")} /></label>
            <label className="block"><span className="field-label">Kapasitas</span><input data-testid="fleet-capacity" placeholder="mis. 2 ton atau 40 roll" {...isian("capacity_note")} /></label>
            <label className="block"><span className="field-label">Sopir tetap</span><KNSelect data-testid="fleet-driver" value={form.default_driver_user_id} onValueChange={(v) => setForm({ ...form, default_driver_user_id: v })} className="field w-full" options={driverOpts} /></label>
            <label className="block sm:col-span-2"><span className="field-label">Catatan</span><input data-testid="fleet-notes" {...isian("notes")} /></label>
          </div>
        </FormModal>
      )}
    </div>
  );
}
