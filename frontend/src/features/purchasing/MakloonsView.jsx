/** MakloonsView (M1) — daftar mitra makloon. Klik baris membuka jendela rincian mitranya. */
import { useEffect, useState } from "react";
import { BarChart3, Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can, canSeeSupplier } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import useProcessTypes from "../../hooks/useProcessTypes";
import { askConfirm } from "../../services/confirmService";
import apiErrorText from "../../utils/apiError";
import { domainLabels } from "../../utils/statusVocab";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, PageHeader, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import Makloon360Panel from "./Makloon360Panel";
import MakloonFormModal from "./MakloonFormModal";
import { cakupan, useDaftarBerstatus } from "./daftarBagian";

export default function MakloonsView({ currentUser, selectedEntity }) {
  const { labelOf: namaProses } = useProcessTypes();   // FASE T (4a)
  const { canOpen, go } = useAppNav();
  const [entities, setEntities] = useState([]);
  const [terms, setTerms] = useState([]);
  const [cari, setCari] = useState("");
  const [status, setStatus] = useState("");
  const [form, setForm] = useState(null);     // null = tertutup · {target}
  const [rinci, setRinci] = useState(null);
  const [versi, setVersi] = useState(0);      // G4-16 — rincian dimuat ulang sesudah mitranya diubah
  const [notice, setNotice] = useState("");
  const [galat, setGalat] = useState("");
  const h = useDaftarBerstatus("/makloons", { params: cakupan(selectedEntity), status, search: cari });

  // Sisir gerbang peran (2026-10-20): buat/ubah/nonaktif = makloon.create/update/delete.
  const perms = currentUser?.permissions;
  const bolehUbah = can(perms, "makloon", "update"); const bolehNonaktif = can(perms, "makloon", "delete");
  useEffect(() => {
    axios.get(`${API}/entities`).then((r) => setEntities(Array.isArray(r.data) ? r.data : [])).catch(() => {});
    axios.get(`${API}/payment-terms`).then((r) => setTerms(Array.isArray(r.data) ? r.data.filter((t) => t.active !== false) : [])).catch(() => {});
  }, []);

  async function nonaktifkan(m) {
    if (!(await askConfirm({ title: `Nonaktifkan ${m.name}?`, message: "Mitra ini tidak bisa dipilih lagi untuk order makloon baru. Order yang sudah berjalan tetap dilanjutkan.",
      confirmLabel: "Nonaktifkan", danger: true }))) return;
    try { await axios.delete(`${API}/makloons/${m.id}`); setNotice(`${m.name} dinonaktifkan.`); h.refresh(); }
    catch (e) { setGalat(apiErrorText(e, "Mitra tidak bisa dinonaktifkan.")); }
  }

  const proses = (m) => (m.process_types || []).map(namaProses).join(", ");
  // KODE P-11 — pemasok tertaut (kode singkatnya = segmen pemasok kode artikel barang hasil makloon). Server hanya mengirim
  // `pemasok_tertaut` ke pemegang "Lihat pemasok barang" → tanpa kunci itu kolomnya tidak ada.
  const adaPemasok = h.items.some((m) => "pemasok_tertaut" in m);
  const kolom = [
    { key: "name", header: "Mitra", mobile: "title", lebar: 230, render: (m) => <span className="font-semibold">{m.name}</span> },
    { key: "code", header: "Kode", mobile: "subtitle" },
    { key: "proses", header: "Mengerjakan", priority: 1, lebar: 190, render: proses },
    { key: "city", header: "Kota", priority: 3, lebar: 150 },
    { key: "lead_time_days", header: "Lama kerja", align: "right", priority: 4, render: (m) => (m.lead_time_days ? `${m.lead_time_days} hari` : "—") },
    adaPemasok && { key: "pemasok", header: "Pemasok tertaut", priority: 5, lebar: 150, render: (m) => ("pemasok_tertaut" in m
      ? <span data-testid={`makloon-pemasok-${m.id}`}>{m.pemasok_tertaut ? `${m.pemasok_tertaut.name}, ${m.pemasok_tertaut.kode_singkat || "kode singkat belum diisi"}` : "Belum tertaut"}</span> : "") },
    { key: "status", header: "Status", mobile: "badge", render: (m) => <StatusBadge domain="mitra" status={m.status} /> },
  ];
  const CSV = [
    { key: "code", header: "Kode" }, { key: "name", header: "Nama" }, { header: "Mengerjakan", get: proses }, { key: "pic_name", header: "Kontak" },
    { key: "phone", header: "Telepon" }, { key: "city", header: "Kota" }, { key: "npwp", header: "NPWP" }, { header: "Lama Kerja (hari)", type: "int", get: (m) => m.lead_time_days || 0 },
    { header: "Kapasitas per Bulan", type: "num", get: (m) => m.capacity_per_month || 0 }, { key: "capacity_unit", header: "Satuan" },
    { header: "Status", get: (m) => domainLabels("mitra")[m.status] || m.status },
  ];
  const semua = h.jumlah("active,inactive");

  return (
    <div data-testid="makloons-view" className="view-container">
      <PageHeader title={<span data-testid="makloons-title">Mitra Makloon</span>}
        help="Pabrik atau pengrajin yang mengerjakan kain kita: tenun, rajut, celup, cetak, dan lainnya." />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="makloon-notice" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="makloon-error" />
      <ListToolbar testId="makloon-toolbar" count={`${h.total} mitra`}
        actions={<>
          {canOpen("makloon-claim-recap") && <Button icon={BarChart3} testId="makloons-recap-button" onClick={() => go("makloon-claim-recap")}>Rekap kinerja</Button>}
          {can(perms, "makloon", "create") && <Button jenis="utama" icon={Plus} testId="create-makloon-button" onClick={() => setForm({ target: null })}>Tambah mitra</Button>}
        </>}>
        <SearchInput testId="makloon-search" placeholder="Cari nama, kode, kota, atau kontak" value={cari} onChange={setCari} />
        <FilterSelect testId="makloon-status-filter" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")}
          options={[{ key: "", label: "Semua status", count: semua }, ...["active", "inactive"].map((k) => ({ key: k, label: domainLabels("mitra")[k], count: h.jumlah(k) }))]} />
      </ListToolbar>
      <ResponsiveTable testId="makloon-list" what="mitra makloon" rows={h.items} columns={kolom} loading={h.loading} error={h.error} onRetry={h.refresh}
        onRowClick={(m) => setRinci(m.id)} activeKey={rinci} rowTestId={(m) => `makloon-row-${m.id}`} filtered={Boolean(cari || status)} onReset={() => { setCari(""); setStatus(""); }}
        actionsHeader="" actions={bolehUbah || bolehNonaktif ? (m) => (
          <>
            {bolehUbah && <Button kecil testId={`edit-makloon-${m.id}`} aria-label={`Ubah ${m.name}`} onClick={() => setForm({ target: m })}>Ubah</Button>}
            {bolehNonaktif && m.status === "active" && <Button kecil jenis="teks" testId={`deactivate-makloon-${m.id}`} aria-label={`Nonaktifkan ${m.name}`} onClick={() => nonaktifkan(m)}>Nonaktifkan</Button>}
          </>
        ) : undefined}
        empty="Belum ada mitra makloon di badan usaha ini. Tambahkan mitra pertama."
        footer={<PaginationBar testId="makloon-pager" label="mitra" {...propHalaman(h)} exportConfig={{ filename: "mitra-makloon", columns: CSV, rows: h.items, fetchAll: h.fetchAll }} />} />

      {rinci && <Makloon360Panel makloonId={rinci} selectedEntity={selectedEntity} reloadKey={versi} currentUser={currentUser} onBack={() => setRinci(null)} onEdit={bolehUbah ? (m) => setForm({ target: m }) : undefined} />}
      {/* Kunci per sasaran: isian formulir diisi saat pertama dipasang. */}
      {form && <MakloonFormModal key={form.target?.id || "baru"} open editTarget={form.target} entities={entities} terms={terms} selectedEntity={selectedEntity}
        bolehPemasok={canSeeSupplier(currentUser)} onClose={() => setForm(null)}
        onSaved={() => { setNotice(form.target ? `Data ${form.target.name} disimpan.` : "Mitra makloon ditambahkan."); setForm(null); h.refresh(); setVersi((n) => n + 1); }} />}
    </div>
  );
}
