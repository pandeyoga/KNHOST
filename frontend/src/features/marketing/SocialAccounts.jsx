/** SocialAccounts — daftar akun sosmed tiap badan usaha (satu PT boleh punya banyak akun). */
import { useEffect, useState } from "react";
import apiErrorText from "../../utils/apiError";
import { AtSign, Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import HelpTip from "../../components/HelpTip";
import { PageHeader } from "../../components/ListPageParts";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { Field, PilihSatu } from "../rnd/RndField";
import { PILIHAN_PLATFORM, fmtN, namaPlatform } from "./marketingShared";
import { can } from "../../config/roles";

const api = {
  list: (params) => axios.get(`${API}/marketing/accounts`, { params }).then((r) => r.data),
  create: (b) => axios.post(`${API}/marketing/accounts`, b).then((r) => r.data),
  update: (id, b) => axios.patch(`${API}/marketing/accounts/${id}`, b).then((r) => r.data),
};
const berisi = (nilai) => [...new Set(nilai.filter(Boolean))];

export default function SocialAccounts({ currentUser, selectedEntity = "all" }) {
  const [rows, setRows] = useState([]);
  const [memuat, setMemuat] = useState(true);
  const [galat, setGalat] = useState(null);
  const [meta, setMeta] = useState(null);
  const [rincian, setRincian] = useState(null);
  const [editing, setEditing] = useState(null);
  const [saring, setSaring] = useState({ q: "", pt: "", platform: "" });
  // Sisir gerbang peran (2026-10-20): tambah = marketing.create, ubah = marketing.update.
  const canCreate = can(currentUser?.permissions, "marketing", "create");
  const canEdit = can(currentUser?.permissions, "marketing", "update");
  const load = () => api.list(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : { entity_id: "all" })
    .then((d) => { setRows(d); setGalat(null); }).catch(setGalat).finally(() => setMemuat(false));
  useEffect(() => { load(); }, [selectedEntity]); // eslint-disable-line
  useEffect(() => { axios.get(`${API}/marketing/meta`).then((r) => setMeta(r.data)).catch(() => {}); }, []);

  const kata = saring.q.trim().toLowerCase();
  const tampil = rows.filter((a) => (!saring.pt || a.entity_name === saring.pt) && (!saring.platform || a.platform === saring.platform)
    && (!kata || `${a.handle} ${a.label || ""} ${a.entity_name || ""} ${namaPlatform(a.platform)}`.toLowerCase().includes(kata)))
    .sort((a, b) => String(a.entity_name).localeCompare(String(b.entity_name)));
  const daftarPt = berisi(rows.map((a) => a.entity_name)).sort();
  const pilih = (k) => (v) => setSaring((s) => ({ ...s, [k]: v }));

  return (
    <div className="grid grid-cols-1 gap-3" data-testid="mkt-accounts">
      <PageHeader icon={AtSign} title="Akun Sosmed" testId="mkt-accounts-head"
        actions={canCreate ? <Button jenis="utama" icon={Plus} onClick={() => setEditing({})} testId="mkt-new-account">Akun baru</Button> : null} />
      <section className="section-card" data-testid="mkt-accounts-card">
        <div className="section-body grid grid-cols-1 gap-3">
          <ListToolbar testId="mkt-accounts-bilah"
            count={<span data-testid="mkt-accounts-count">{tampil.length} akun · {berisi(tampil.map((a) => a.entity_name)).length} badan usaha</span>}
            actions={<HelpTip text={`Akun sosial media resmi tiap badan usaha. Akun baru dibuat untuk ${meta?.active_entity_name || "badan usaha aktif"}.`} />}>
            <SearchInput value={saring.q} onChange={pilih("q")} placeholder="Cari akun" testId="mkt-accounts-search" />
            {daftarPt.length > 1 && <FilterSelect value={saring.pt} onChange={pilih("pt")} ariaLabel="Badan usaha" testId="mkt-accounts-pt"
              options={[{ key: "", label: "Semua badan usaha" }, ...daftarPt.map((p) => ({ key: p, label: p, count: rows.filter((a) => a.entity_name === p).length }))]} />}
            <FilterSelect value={saring.platform} onChange={pilih("platform")} ariaLabel="Platform" testId="mkt-accounts-platform"
              options={[{ key: "", label: "Semua platform" }, ...berisi(rows.map((a) => a.platform)).map((p) => ({ key: p, label: namaPlatform(p) }))]} />
          </ListToolbar>
          <ResponsiveTable testId="mkt-accounts-tabel" rows={tampil} rowTestId={(a) => `mkt-account-${a.id}`} what="akun sosmed"
            loading={memuat} error={galat} onRetry={load} empty="Belum ada akun sosmed terdaftar."
            filtered={Boolean(kata || saring.pt || saring.platform)} onReset={() => setSaring({ q: "", pt: "", platform: "" })}
            onRowClick={setRincian} activeKey={rincian?.id} rowClassName={(a) => (a.active ? "" : "text-kn-text-2")}
            columns={[
              { key: "handle", header: "Akun", mobile: "title", render: (a) => <b>@{a.handle}</b> },
              { key: "platform", header: "Platform", mobile: "subtitle", render: (a) => namaPlatform(a.platform) },
              { key: "label", header: "Label", priority: 3 },
              { key: "entity_name", header: "Badan usaha", priority: 1 },
              { key: "followers", header: "Pengikut", align: "right", priority: 2, render: (a) => (a.followers ? fmtN(a.followers) : "") },
              { key: "posts_total", header: "Konten", align: "right", priority: 4, render: (a) => fmtN(a.posts_total) },
              { key: "active", header: "Status", mobile: "badge", render: (a) => <StatusBadge domain="akun_sosmed" status={a.active ? "active" : "inactive"} /> },
            ]} />
        </div>
      </section>
      {rincian && (
        <DetailPopup open onClose={() => setRincian(null)} title={`@${rincian.handle}`} testId="mkt-account-rincian" maxWidth="max-w-lg"
          subtitle={[namaPlatform(rincian.platform), rincian.entity_name].filter(Boolean).join(" · ")}
          badges={<StatusBadge domain="akun_sosmed" status={rincian.active ? "active" : "inactive"} />}
          footer={<>
            {rincian.url && <a className="secondary-button" href={rincian.url} target="_blank" rel="noreferrer">Buka profil</a>}
            {canEdit && <Button jenis="utama" onClick={() => { setEditing(rincian); setRincian(null); }} testId={`mkt-account-edit-${rincian.id}`}>Ubah</Button>}
          </>}>
          <dl className="grid grid-cols-[130px_1fr] gap-x-4 gap-y-2 text-fs-14">
            {[["Label", rincian.label], ["Pengikut", rincian.followers ? fmtN(rincian.followers) : ""], ["Jumlah konten", fmtN(rincian.posts_total)], ["Alamat profil", rincian.url], ["Catatan", rincian.notes]]
              .filter(([, v]) => v).map(([l, v]) => <div key={l} className="contents"><dt className="text-kn-text-2">{l}</dt><dd className="m-0 min-w-0 break-words">{v}</dd></div>)}
          </dl>
        </DetailPopup>
      )}
      {editing && <AccountForm account={editing.id ? editing : null} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />}
    </div>
  );
}

function AccountForm({ account, onClose, onSaved }) {
  const [f, setF] = useState({ platform: account?.platform || "instagram", handle: account?.handle || "", url: account?.url || "", label: account?.label || "", followers: account?.followers || "", active: account?.active ?? true, notes: account?.notes || "" });
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  const submit = async () => {
    setBusy(true); setErr("");
    try { const body = { ...f, followers: Number(f.followers || 0) }; if (account) { delete body.platform; await api.update(account.id, body); } else await api.create(body); onSaved(); }
    catch (e) { setErr(apiErrorText(e, "Gagal menyimpan akun.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open title={account ? `Ubah @${account.handle}` : "Akun sosmed baru"} icon={AtSign} onClose={onClose} onSubmit={submit} busy={busy} error={err} testId="mkt-account-form" submitTestId="mkt-account-submit">
      <div className="grid grid-cols-1 gap-3">
        {!account && <PilihSatu label="Platform *" options={PILIHAN_PLATFORM} value={f.platform} onChange={(c) => set("platform", c)} testId="mkt-a-platforms" awalan="mkt-a-platform" sebaris />}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Nama akun *"><input className="field w-full" value={f.handle} onChange={(e) => set("handle", e.target.value)} placeholder="kainnusantara.id" data-testid="mkt-a-handle" /></Field>
          <Field label="Label"><input className="field w-full" value={f.label} onChange={(e) => set("label", e.target.value)} placeholder="Akun utama / Akun grosir" data-testid="mkt-a-label" /></Field>
          <Field label="Alamat profil"><input className="field w-full" value={f.url} onChange={(e) => set("url", e.target.value)} placeholder="https://instagram.com/…" data-testid="mkt-a-url" /></Field>
          <Field label="Pengikut saat ini"><input type="number" min="0" className="field w-full" value={f.followers} onChange={(e) => set("followers", e.target.value)} data-testid="mkt-a-followers" /></Field>
        </div>
        {account && <label className="flex min-h-touch items-center gap-2 text-fs-14 sm:min-h-0"><input type="checkbox" className="h-4 w-4 accent-kn-action" checked={f.active} onChange={(e) => set("active", e.target.checked)} data-testid="mkt-a-active" /> Akun aktif</label>}
        <Field label="Catatan"><input className="field w-full" value={f.notes} onChange={(e) => set("notes", e.target.value)} data-testid="mkt-a-notes" /></Field>
      </div>
    </FormModal>
  );
}
