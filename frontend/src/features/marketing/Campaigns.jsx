/** Campaigns — kampanye/tema konten (masa, platform, target) + jumlah konten, performa, dan biayanya. */
import { useEffect, useMemo, useState } from "react";
import apiErrorText from "../../utils/apiError";
import { Flag, Plus } from "lucide-react";
import CampaignCostsModal from "./CampaignCostsModal";
import CampaignBudgetChart from "./CampaignBudgetChart";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import MoneyInput from "../../components/MoneyInput";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import TitikWarna from "../../components/TitikWarna";
import { Field, PilihBanyak } from "../rnd/RndField";
import { mktApi, fmtN, namaKanal, PILIHAN_PLATFORM, STATUS_KONTEN } from "./marketingShared";
import { can } from "../../config/roles";
import { formatDate, todayWib } from "../../utils/formatters";

const COLORS = [["#0058CC", "Biru"], ["#C13584", "Merah muda"], ["#1B7F4B", "Hijau"], ["#B45309", "Cokelat"], ["#6D28D9", "Ungu"], ["#C0392B", "Merah"], ["#0F766E", "Hijau laut"]];
const rp = (n) => `Rp ${fmtN(n)}`;
const masa = (c) => (c.start_date ? `${formatDate(c.start_date)} – ${c.end_date ? formatDate(c.end_date) : "…"}` : "");
/** Tahap kampanye yang terbaca orang: arsip dari server, sisanya dari tanggalnya (WIB). */
export const tahapKampanye = (c, kini = todayWib()) => {
  if (c.status === "archived") return "archived";
  if (c.end_date && c.end_date < kini) return "finished";
  return c.start_date && c.start_date > kini ? "upcoming" : "active";
};
const TAHAP = [["", "Semua status"], ["active", "Berjalan"], ["upcoming", "Belum mulai"], ["finished", "Selesai"], ["archived", "Arsip"]];
const lewat = (c) => c.budget > 0 && c.cost_realized > c.budget;

export default function Campaigns({ currentUser }) {
  const [rows, setRows] = useState([]);
  const [memuat, setMemuat] = useState(true);
  const [galat, setGalat] = useState(null);
  const [rincian, setRincian] = useState(null);
  const [editing, setEditing] = useState(null);
  const [costing, setCosting] = useState(null);
  const [q, setQ] = useState("");
  const [tahap, setTahap] = useState("");
  // Sisir gerbang peran (2026-10-20): buat = marketing.create; ubah & ajukan tagihan = marketing.update;
  // catat biaya = accounting.create; anulir biaya = accounting.void. G2-C1 Fase 0 (F7) — ACC tagihan = izin
  // `vendor_bill.approve` (server: Aturan Persetujuan `vendor_bill.kampanye`, izinnya `vendor_bill.approve`); dulu daftar
  // nama peran Finance/Manager/Admin.
  const perms = currentUser?.permissions;
  const canCreate = can(perms, "marketing", "create");
  const canEdit = can(perms, "marketing", "update");
  const canPostCost = can(perms, "accounting", "create");
  const canVoidCost = can(perms, "accounting", "void");
  const canApproveBill = can(perms, "vendor_bill", "approve");
  const load = () => mktApi.campaigns().then((d) => { setRows(d); setGalat(null); setRincian((r) => (r ? d.find((c) => c.id === r.id) || null : r)); })
    .catch(setGalat).finally(() => setMemuat(false));
  useEffect(() => { load(); }, []);

  const cocok = useMemo(() => {
    const kata = q.trim().toLowerCase();
    return rows.filter((c) => !kata || `${c.name || ""} ${c.theme || ""} ${c.title || ""} ${c.goal || ""} ${c.description || ""}`.toLowerCase().includes(kata));
  }, [rows, q]);
  const shown = tahap ? cocok.filter((c) => tahapKampanye(c) === tahap) : cocok;
  const jumlah = (k) => (k ? cocok.filter((c) => tahapKampanye(c) === k).length : cocok.length);
  const biaya = (c) => <Button kecil onClick={() => setCosting(c)} testId={`mkt-campaign-costs-${c.id}`}>Biaya</Button>;

  return (
    <div className="grid gap-3" data-testid="mkt-campaigns">
      <ListToolbar testId="mkt-campaigns-bilah" count={`${shown.length} kampanye`}
        actions={canCreate && <Button jenis="utama" icon={Plus} onClick={() => setEditing({})} testId="mkt-new-campaign">Kampanye baru</Button>}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari kampanye" testId="mkt-campaigns-search" />
        <FilterSelect value={tahap} onChange={setTahap} ariaLabel="Status kampanye" testId="mkt-campaigns-status"
          options={TAHAP.map(([key, label]) => ({ key, label, count: jumlah(key) }))} />
      </ListToolbar>
      <ResponsiveTable testId="mkt-campaigns-tabel" rows={shown} rowTestId={(c) => `mkt-campaign-${c.id}`} what="kampanye"
        loading={memuat} error={galat} onRetry={load} filtered={Boolean(q || tahap)} onReset={() => { setQ(""); setTahap(""); }}
        empty="Belum ada kampanye. Kampanye mengelompokkan konten dalam satu tema dan masa, misalnya Lebaran 2027."
        onRowClick={setRincian} activeKey={rincian?.id} actions={biaya} cardFields={3}
        columns={[
          { key: "name", header: "Kampanye", mobile: "title", render: (c) => <span className="inline-flex items-center gap-1.5"><TitikWarna hex={c.color || COLORS[0][0]} nama={`Warna penanda ${c.name}`} ukuran={10} /><b className="text-kn-text">{c.name}</b></span> },
          { key: "masa", header: "Masa", mobile: "subtitle", render: (c) => masa(c) || c.theme },
          { key: "platforms", header: "Platform", lebar: 180, priority: 4, render: (c) => namaKanal(c.platforms) },
          { key: "posts_total", header: "Konten", align: "right", priority: 1, render: (c) => fmtN(c.posts_total) },
          { key: "reach_total", header: "Jangkauan", align: "right", priority: 3, render: (c) => fmtN(c.reach_total) },
          { key: "engagement_total", header: "Interaksi", align: "right", priority: 5, render: (c) => fmtN(c.engagement_total) },
          { key: "cost_realized", header: "Biaya", align: "right", mobile: "amount",
            render: (c) => <span className={lewat(c) ? "font-bold text-kn-danger-text" : ""} data-testid={`mkt-campaign-realized-${c.id}`}>{rp(c.cost_realized)}</span> },
          { key: "budget", header: "Anggaran", align: "right", priority: 2, render: (c) => (c.budget ? rp(c.budget) : "Tanpa anggaran") },
          { key: "status", header: "Status", mobile: "badge", render: (c) => <StatusBadge domain="kampanye" status={tahapKampanye(c)} /> },
        ]} />
      <CampaignBudgetChart version={rows} />
      {rincian && (
        <DetailPopup open onClose={() => setRincian(null)} title={rincian.name} testId="mkt-campaign-rincian"
          subtitle={[rincian.theme, masa(rincian)].filter(Boolean).join(" · ")}
          badges={<StatusBadge domain="kampanye" status={tahapKampanye(rincian)} />}
          footer={<>
            <Button onClick={() => setCosting(rincian)} testId="mkt-rincian-biaya">Biaya kampanye</Button>
            {canEdit && <Button jenis="utama" onClick={() => setEditing(rincian)} testId={`mkt-campaign-edit-${rincian.id}`}>Ubah</Button>}
          </>}>
          <RincianKampanye c={rincian} />
        </DetailPopup>
      )}
      {costing && <CampaignCostsModal campaign={costing} canPost={canPostCost} canVoid={canVoidCost} canCreateBill={canEdit} canApproveBill={canApproveBill} currentUserId={currentUser?.id} onClose={() => setCosting(null)} onChanged={load} />}
      {editing && <CampaignForm campaign={editing.id ? editing : null} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />}
    </div>
  );
}

function RincianKampanye({ c }) {
  const perStatus = Object.entries(c.post_counts || {}).map(([k, v]) => `${STATUS_KONTEN[k] || k} ${v}`).join(", ");
  const baris = [["Tujuan", c.goal], ["Platform", namaKanal(c.platforms)], ["Konten per status", perStatus], ["Catatan", c.notes]].filter(([, v]) => v);
  return (
    <div className="grid gap-4">
      <MetricRow testId="mkt-rincian-angka" items={[
        { label: "Konten", value: fmtN(c.posts_total) },
        { label: "Jangkauan", value: fmtN(c.reach_total) },
        { label: "Interaksi", value: fmtN(c.engagement_total) },
        { label: "Realisasi biaya", value: rp(c.cost_realized), hint: c.budget ? `dari anggaran ${rp(c.budget)}` : "tanpa anggaran", tone: lewat(c) ? "var(--kn-danger-text)" : undefined },
      ]} />
      {baris.length > 0 && (
        <dl className="grid grid-cols-1 gap-x-4 gap-y-2 text-fs-14 sm:grid-cols-[160px_1fr]">
          {baris.map(([l, v]) => <div key={l} className="contents"><dt className="text-kn-text-2">{l}</dt><dd className="m-0">{v}</dd></div>)}
        </dl>
      )}
    </div>
  );
}

function CampaignForm({ campaign, onClose, onSaved }) {
  const [f, setF] = useState({ name: campaign?.name || "", theme: campaign?.theme || "", goal: campaign?.goal || "", start_date: campaign?.start_date || "", end_date: campaign?.end_date || "", platforms: campaign?.platforms || [], budget: campaign?.budget || "", color: campaign?.color || COLORS[0][0], status: campaign?.status || "active", notes: campaign?.notes || "" });
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  const submit = async () => {
    setBusy(true); setErr("");
    try { if (campaign) await mktApi.updateCampaign(campaign.id, { ...f, budget: Number(f.budget || 0) }); else await mktApi.createCampaign({ ...f, budget: Number(f.budget || 0) }); onSaved(); }
    catch (e) { setErr(apiErrorText(e, "Gagal menyimpan kampanye.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open title={campaign ? "Ubah kampanye" : "Kampanye baru"} icon={Flag} onClose={onClose} onSubmit={submit} busy={busy} error={err} testId="mkt-campaign-form" submitTestId="mkt-campaign-submit">
      <div className="grid gap-3">
        <Field label="Nama kampanye *"><input className="field w-full" value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="mis. Lebaran 2027" data-testid="mkt-c-name" /></Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Tema"><input className="field w-full" value={f.theme} onChange={(e) => set("theme", e.target.value)} placeholder="Koleksi warna hangat & motif klasik" data-testid="mkt-c-theme" /></Field>
          <Field label="Tujuan"><input className="field w-full" value={f.goal} onChange={(e) => set("goal", e.target.value)} placeholder="+500 pengikut, 50 prospek DM" data-testid="mkt-c-goal" /></Field>
          <Field label="Mulai"><KNDatePicker className="w-full" value={f.start_date} onChange={(v) => set("start_date", v)} data-testid="mkt-c-start" /></Field>
          <Field label="Selesai"><KNDatePicker className="w-full" value={f.end_date} min={f.start_date || undefined} onChange={(v) => set("end_date", v)} data-testid="mkt-c-end" /></Field>
          <Field label="Anggaran (Rp)"><MoneyInput className="field w-full" value={f.budget} onChange={(v) => set("budget", v)} testId="mkt-c-budget" placeholder="mis. 5.000.000" /></Field>
          <Field label="Status"><KNSelect className="field w-full" value={f.status} onValueChange={(v) => set("status", v)} data-testid="mkt-c-status" options={[{ value: "active", label: "Aktif" }, { value: "archived", label: "Arsip" }]} /></Field>
          <Field label="Warna penanda"><KNSelect className="field w-full" value={f.color} onValueChange={(v) => set("color", v)} data-testid="mkt-c-color" options={COLORS.map(([value, label]) => ({ value, label }))} /></Field>
        </div>
        <PilihBanyak label="Platform" options={PILIHAN_PLATFORM} value={f.platforms} awalan="mkt-c-platform" testId="mkt-c-platforms"
          onToggle={(c) => set("platforms", f.platforms.includes(c) ? f.platforms.filter((x) => x !== c) : [...f.platforms, c])} />
        <Field label="Catatan"><input className="field w-full" value={f.notes} onChange={(e) => set("notes", e.target.value)} data-testid="mkt-c-notes" /></Field>
      </div>
    </FormModal>
  );
}
