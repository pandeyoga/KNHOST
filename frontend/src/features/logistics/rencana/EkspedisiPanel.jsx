/** EkspedisiPanel (G4-A) — daftar ekspedisi: nama, layanan, kontak, dan pemasok terkait (tempat tagihan ongkirnya dicatat). */
import { useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { usePagedList } from "../../../hooks/usePagedList";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { simpanEkspedisi } from "./rencanaApi";

const layananTeks = (e) => (e.layanan || []).map((l) => [l.nama, l.perkiraan_hari].filter(Boolean).join(" ")).join(", ");
const KOLOM = [
  { key: "nama", header: "Ekspedisi", mobile: "title", render: (e) => <b>{e.nama}</b> },
  { key: "layanan", header: "Layanan", priority: 1, mobileWrap: true, value: layananTeks },
  { key: "kontak_nama", header: "Kontak", priority: 2, value: (e) => [e.kontak_nama, e.telepon].filter(Boolean).join(", ") },
  { key: "supplier_name", header: "Pemasok terkait", mobile: "subtitle" },
  { key: "aktif", header: "Status", mobile: "badge", render: (e) => <StatusBadge domain="mitra" status={e.aktif ? "active" : "inactive"} /> },
];
const UNDUH = [{ key: "nama", header: "Ekspedisi" }, { header: "Layanan", get: layananTeks }, { key: "kontak_nama", header: "Kontak" }, { key: "telepon", header: "Telepon" },
  { key: "supplier_name", header: "Pemasok terkait" }, { header: "Status", get: (e) => (e.aktif ? "Aktif" : "Nonaktif") }];

function EkspedisiForm({ e, onClose, onSaved }) {
  const [f, setF] = useState(() => ({ nama: e?.nama || "", kontak_nama: e?.kontak_nama || "", telepon: e?.telepon || "", supplier_id: e?.supplier_id || "", catatan: e?.catatan || "",
    layanan: (e?.layanan || []).map((l) => ({ ...l })), aktif: e?.aktif !== false }));
  const [pemasok, setPemasok] = useState([]);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/suppliers`, { params: { jenis: "semua" } }).then((r) => { if (hidup) setPemasok(Array.isArray(r.data) ? r.data : r.data?.items || []); }).catch(() => {});
    return () => { hidup = false; };
  }, []);
  const ubah = (k) => (x) => setF((s) => ({ ...s, [k]: x?.target ? x.target.value : x }));
  const layanan = (i, k, v) => setF((s) => ({ ...s, layanan: s.layanan.map((l, n) => (n === i ? { ...l, [k]: v } : l)) }));
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      const r = await simpanEkspedisi(e?.id, { ...f, layanan: f.layanan.filter((l) => l.nama.trim()) });
      notifySuccess(`${r.nama} tersimpan.`); onSaved(r);
    } catch (x) { setGalat(apiErrorText(x, "Ekspedisi belum tersimpan.")); setSibuk(false); }
  };
  return (
    <FormModal open onClose={onClose} title={e ? e.nama : "Ekspedisi baru"} testId="ekspedisi-form" busy={sibuk} error={galat} onSubmit={simpan}
      submitLabel="Simpan ekspedisi" submitDisabled={f.nama.trim().length < 2}>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block sm:col-span-2"><span className="field-label">Nama ekspedisi *</span><input className="field" value={f.nama} onChange={ubah("nama")} data-testid="ekspedisi-nama" /></label>
        <label className="block"><span className="field-label">Nama kontak</span><input className="field" value={f.kontak_nama} onChange={ubah("kontak_nama")} /></label>
        <label className="block"><span className="field-label">Telepon</span><input className="field" inputMode="tel" value={f.telepon} onChange={ubah("telepon")} /></label>
        <label className="block sm:col-span-2"><span className="field-label">Pemasok terkait</span>
          <KNSelect className="field" value={f.supplier_id} onValueChange={ubah("supplier_id")} data-testid="ekspedisi-pemasok" unknownLabel={() => e?.supplier_name || "Pemasok lama"}
            options={[{ value: "", label: "Belum dihubungkan" }, ...pemasok.map((s) => ({ value: s.id, label: s.name }))]} />
          <span className="text-fs-12 text-kn-text-2">Tagihan ongkir ekspedisi ini dicatat atas nama pemasok tersebut.</span></label>
        <div className="grid gap-2 sm:col-span-2">
          <span className="field-label">Layanan</span>
          {f.layanan.map((l, i) => (
            <div key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] items-center gap-2">
              <input className="field" aria-label={`Nama layanan ${i + 1}`} placeholder="Nama layanan" value={l.nama} onChange={(x) => layanan(i, "nama", x.target.value)} />
              <input className="field" aria-label={`Perkiraan sampai layanan ${i + 1}`} placeholder="Perkiraan sampai" value={l.perkiraan_hari || ""} onChange={(x) => layanan(i, "perkiraan_hari", x.target.value)} />
              <Button kecil jenis="teks" onClick={() => ubah("layanan")(f.layanan.filter((_, n) => n !== i))}>Hapus</Button>
            </div>))}
          <Button kecil icon={Plus} className="justify-self-start" onClick={() => ubah("layanan")([...f.layanan, { nama: "", perkiraan_hari: "" }])}>Tambah layanan</Button>
        </div>
        <label className="block sm:col-span-2"><span className="field-label">Catatan</span><input className="field" value={f.catatan} onChange={ubah("catatan")} /></label>
        {e && <label className="block"><span className="field-label">Status</span>
          <KNSelect className="field" value={f.aktif ? "ya" : "tidak"} onValueChange={(v) => ubah("aktif")(v === "ya")} data-testid="ekspedisi-aktif"
            options={[{ value: "ya", label: "Aktif" }, { value: "tidak", label: "Nonaktif, tidak bisa dipilih lagi" }]} /></label>}
      </div>
    </FormModal>
  );
}

export default function EkspedisiPanel({ canManage = false }) {
  const [cari, setCari] = useState("");
  const [form, setForm] = useState(null);
  const h = usePagedList("/logistics/ekspedisi", { params: useMemo(() => ({}), []), search: cari, pageSize: 25 });
  return (
    <div className="grid gap-3" data-testid="ekspedisi">
      <ListToolbar testId="ekspedisi-bilah" count={`${h.total} ekspedisi`}
        actions={canManage ? <Button jenis="utama" icon={Plus} onClick={() => setForm({})} testId="ekspedisi-baru">Tambah ekspedisi</Button> : null}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari nama, layanan, atau kontak" testId="ekspedisi-cari" />
      </ListToolbar>
      <ResponsiveTable testId="ekspedisi-tabel" columns={KOLOM} rows={h.items} loading={h.loading} error={h.error} onRetry={h.refresh} what="ekspedisi"
        filtered={Boolean(cari)} onReset={() => setCari("")} empty="Belum ada ekspedisi." onRowClick={canManage ? setForm : undefined}
        footer={<PaginationBar {...propHalaman(h)} label="ekspedisi" testId="ekspedisi-halaman" exportConfig={{ columns: UNDUH, rows: h.items, fetchAll: h.fetchAll, filename: "ekspedisi" }} />} />
      {form && <EkspedisiForm e={form.id ? form : null} onClose={() => setForm(null)} onSaved={() => { setForm(null); h.refresh(); }} />}
    </div>
  );
}
