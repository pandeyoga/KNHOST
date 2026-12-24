/**
 * LeadsPipeline (CRM › Prospek) — daftar prospek per tahap (G6-D). Tab tahap dari server (enum `lead_stage`), prospek diam
 * ditandai, klik baris = rincian (riwayat tahap, tindak lanjut, kunjungan, catatan). Saring, cari, halaman dikerjakan server.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PageTabs from "../../components/PageTabs";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { can, dataScopeOf } from "../../config/roles";
import useDomainEnums from "../../hooks/useDomainEnums";
import { usePagedList } from "../../hooks/usePagedList";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { notifySuccess } from "../../utils/feedback";
import { ProspekForm } from "./ProspekForm";
import ProspekRincian from "./ProspekRincian";

const DIAM = "diam";

/** Lama tidak ada kabar: "Hari ini", "5 hari", atau lencana bila sudah lewat batas pengaturan. */
export function KabarTerakhir({ l }) {
  if (l.silent) return <StatusBadge tone="warning" label={`Diam ${l.silent_days} hari`} />;
  return l.silent_days ? `${l.silent_days} hari lalu` : "Hari ini";
}
export const lanjutTeks = (l) => (l.next_follow_up ? `${formatDate(l.next_follow_up.date)}: ${l.next_follow_up.note}` : "");

export default function LeadsPipeline({ currentUser, selectedEntity }) {
  const { items, labelOf } = useDomainEnums();
  const bolehTulis = !currentUser?.permissions || can(currentUser.permissions, "customer", "update");
  const lihatTim = dataScopeOf(currentUser?.role) !== "milik_sendiri";
  const entity = selectedEntity && selectedEntity !== "all" ? selectedEntity : "";
  const [tahap, setTahap] = useState("");
  const [cari, setCari] = useState("");
  const [pemilik, setPemilik] = useState("");
  const [angka, setAngka] = useState(null);
  const [diam, setDiam] = useState(0);
  const [sales, setSales] = useState([]);
  const [form, setForm] = useState(false);
  const [buka, setBuka] = useState("");
  const params = useMemo(() => ({ ...(entity ? { entity_id: entity } : {}), ...(tahap === DIAM ? { silent: true } : tahap ? { stage: tahap } : {}), ...(pemilik ? { owner_id: pemilik } : {}) }),
    [entity, tahap, pemilik]);
  const h = usePagedList("/crm/leads", { params, search: cari, pageSize: 20 });

  const muatAngka = useCallback(() => {
    const p = { ...(entity ? { entity_id: entity } : {}) };
    axios.get(`${API}/crm/pipeline-stats`, { params: p }).then((r) => setAngka(r.data)).catch(() => setAngka(null));
    axios.get(`${API}/crm/leads`, { params: { ...p, silent: true, page: 1, page_size: 1 } }).then((r) => setDiam(r.data?.total || 0)).catch(() => setDiam(0));
  }, [entity]);
  useEffect(() => { muatAngka(); }, [muatAngka]);
  useEffect(() => { axios.get(`${API}/sales-users`).then((r) => setSales(Array.isArray(r.data) ? r.data : [])).catch(() => {}); }, []);
  const segar = () => { h.refresh({ quiet: true }); muatAngka(); };

  const kolom = [
    { key: "name", header: "Nama", mobile: "title", render: (l) => <b>{l.name}</b> },
    { key: "company", header: "Toko atau perusahaan", mobile: "subtitle", render: (l) => l.company || "—" },
    { key: "phone", header: "Nomor HP", priority: 3, render: (l) => l.phone || "—" },
    { key: "stage", header: "Tahap", mobile: "badge", render: (l) => labelOf("lead_stage", l.stage) },
    { key: "est_value", header: "Nilai perkiraan", align: "right", mobile: "amount", render: (l) => (l.est_value ? formatCurrency(l.est_value) : "—") },
    { key: "next", header: "Tindak lanjut", wrap: true, priority: 0, render: (l) => lanjutTeks(l) || "Belum ada" },
    { key: "silent_days", header: "Kabar terakhir", priority: 1, render: (l) => <KabarTerakhir l={l} /> },
    { key: "source", header: "Asal", priority: 4, render: (l) => labelOf("lead_source", l.source) },
    ...(lihatTim ? [{ key: "owner_name", header: "Sales", priority: 2 }] : []),
  ];
  const csv = [
    { key: "name", header: "Nama" }, { key: "company", header: "Toko atau perusahaan" }, { key: "phone", header: "Nomor HP" }, { key: "email", header: "Email" },
    { key: "stage", header: "Tahap", get: (l) => labelOf("lead_stage", l.stage) }, { key: "est_value", header: "Nilai perkiraan", type: "money" },
    { key: "source", header: "Asal", get: (l) => labelOf("lead_source", l.source) }, { key: "owner_name", header: "Sales" },
    { key: "lanjut", header: "Tindak lanjut", get: lanjutTeks }, { key: "silent_days", header: "Hari tanpa kabar", type: "int" },
    { key: "lost_reason", header: "Alasan gagal", get: (l) => (l.lost_reason ? labelOf("lead_lost_reason", l.lost_reason) : "") }, { key: "lost_note", header: "Keterangan gagal" },
    { key: "created_at", header: "Dicatat", type: "date" },
  ];
  const n = angka?.by_stage || {};
  return (
    <>
      <div className="space-y-3" data-testid="leads-pipeline">
        <MetricRow testId="lead-angka" items={[
          { label: "Prospek berjalan", value: angka?.open_count ?? 0, hint: `Perkiraan ${formatCurrency(angka?.open_value)}`, testId: "lead-kpi-open" },
          { label: "Diam terlalu lama", value: diam, hint: "Tanpa kabar dan tanpa rencana tindak lanjut", onClick: () => setTahap((t) => (t === DIAM ? "" : DIAM)), active: tahap === DIAM, testId: "lead-kpi-diam" },
          { label: "Menjadi pelanggan", value: n.won?.count ?? 0, hint: `Perkiraan ${formatCurrency(angka?.won_value)}`, testId: "lead-kpi-wonval" },
          { label: "Persentase berhasil", value: `${Math.round(angka?.win_rate ?? 0)}%`, hint: "Dari prospek yang sudah selesai", testId: "lead-kpi-win" },
        ]} />
        <PageTabs testId="lead-tahap" value={tahap} onChange={setTahap} ariaLabel="Tahap prospek"
          tabs={[{ key: "", label: "Semua", testId: "lead-tahap-semua" }, ...items("lead_stage").map((t) => ({ key: t.value, label: t.label, count: n[t.value]?.count })),
            ...(tahap === DIAM ? [{ key: DIAM, label: "Diam", count: diam }] : [])]} />
        <ListToolbar testId="lead-bilah" count={`${h.total} prospek`}
          actions={bolehTulis && <Button jenis="utama" icon={Plus} onClick={() => setForm(true)} testId="lead-add-btn">Catat prospek</Button>}>
          <SearchInput value={cari} onChange={setCari} placeholder="Cari nama, toko, atau nomor HP" testId="lead-cari" />
          {lihatTim && <FilterSelect value={pemilik} onChange={setPemilik} ariaLabel="Sales pemilik" testId="lead-pemilik" options={[{ key: "", label: "Semua sales" }, ...sales.map((u) => ({ key: u.id, label: u.name }))]} />}
        </ListToolbar>
        <ResponsiveTable testId="lead" columns={kolom} rows={h.items} rowKey="id" what="prospek" loading={h.loading} error={h.error} onRetry={h.refresh} activeKey={buka}
          filtered={Boolean(cari || pemilik || tahap)} onReset={() => { setCari(""); setPemilik(""); setTahap(""); }} onRowClick={(l) => setBuka(l.id)}
          empty="Belum ada prospek. Catat calon pelanggan yang baru Anda temui."
          footer={<PaginationBar {...propHalaman(h)} label="prospek" testId="lead-halaman" exportConfig={{ columns: csv, rows: h.items, fetchAll: h.fetchAll, filename: "prospek" }}
            exportSpec={{ dataset: "crm_leads", label: "prospek", search: cari, sort: [{ key: "updated_at", dir: "desc" }],
              filters: [["stage", "eq", tahap === DIAM ? "" : tahap], ["owner_id", "eq", pemilik]], screenFilter: tahap === DIAM ? "prospek_diam" : "" }} />} />
      </div>
      {form && <ProspekForm sales={lihatTim ? sales : []} entityId={entity} onClose={() => setForm(false)} onSaved={(pesan) => { setForm(false); notifySuccess(pesan); segar(); }} />}
      {buka && <ProspekRincian id={buka} userId={currentUser?.id} sales={lihatTim ? sales : []} bolehTulis={bolehTulis} onClose={() => setBuka("")} onBerubah={segar} onPesan={notifySuccess} />}
    </>
  );
}
