/** PostFormModal — buat / ubah konten: judul, caption, hashtag, platform, jadwal, PIC, kampanye, bahan (desain/produk/OD). */
import { useEffect, useState } from "react";
import apiErrorText from "../../utils/apiError";
import { Megaphone, X } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNDateTimePicker from "../../components/KNDateTimePicker";
import { KNSelect } from "../../components/KNSelect";
import { IconButton } from "../../components/Button";
import SearchInput from "../../components/SearchInput";
import { Field, PilihBanyak } from "../rnd/RndField";
import axios, { API } from "../../services/apiClient";
import { mktApi, namaPlatform, PILIHAN_PLATFORM } from "./marketingShared";
import { roleLabel } from "../../config/roles";
import { formatDate } from "../../utils/formatters";
import TemplatePicker from "./TemplatePicker";

export default function PostFormModal({ meta, campaigns = [], initial = {}, post = null, currentUser, onClose, onSaved }) {
  const [f, setF] = useState({
    title: post?.title || "", caption: post?.caption || "", hashtags: (post?.hashtags || []).map((h) => `#${h}`).join(" "),
    platforms: post?.platforms || [], content_type: post?.content_type || "foto", publish_at: post?.publish_at || initial.publish_at || "",
    campaign_id: post?.campaign_id || "", pic_user_id: post?.pic_user_id || "", cta: post?.cta || "", notes: post?.notes || "", assets: post?.assets || [],
    account_ids: (post?.accounts || []).map((a) => a.id),
  });
  const [accounts, setAccounts] = useState([]);
  useEffect(() => { axios.get(`${API}/marketing/accounts`).then((r) => setAccounts((r.data || []).filter((a) => a.active))).catch(() => {}); }, []);
  const [templateId, setTemplateId] = useState("");
  const applyTemplate = (t) => {
    setTemplateId(t?.id || "");
    if (!t) return;
    setF((s) => ({ ...s, title: t.title || s.title, caption: t.caption || "", hashtags: (t.hashtags || []).map((h) => `#${h}`).join(" "),
      platforms: t.platforms?.length ? t.platforms : s.platforms, content_type: t.content_type || s.content_type, cta: t.cta || "", notes: t.notes || "" }));
  };
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [q, setQ] = useState("");
  const [found, setFound] = useState(null);
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  const toggle = (c) => set("platforms", f.platforms.includes(c) ? f.platforms.filter((x) => x !== c) : [...f.platforms, c]);

  useEffect(() => {
    if (q.length < 2) { setFound(null); return undefined; }
    const t = setTimeout(() => mktApi.assets(q).then(setFound).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [q]);

  const addAsset = (ref_type, item) => {
    const label = ref_type === "design" ? `${item.code} · ${item.title || ""}` : ref_type === "product" ? `${item.sku} · ${item.name}` : `${item.number} · ${item.title || item.customer_name}`;
    if (f.assets.some((a) => a.ref_id === item.id)) return;
    set("assets", [...f.assets, { ref_type, ref_id: item.id, label }]); setQ(""); setFound(null);
  };

  const submit = async () => {
    setBusy(true); setErr("");
    try {
      const body = { ...f, hashtags: f.hashtags };
      const saved = post ? await mktApi.updatePost(post.id, body) : await mktApi.createPost(body);
      if (!post && templateId) mktApi.useTemplate(templateId).catch(() => {});
      onSaved?.(saved);
    } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan konten.")); } finally { setBusy(false); }
  };

  const capLen = f.caption.length;
  const akunCocok = accounts.filter((a) => f.platforms.includes(a.platform));
  return (
    <FormModal open title={post ? `Ubah konten · ${post.title}` : "Konten baru"}  icon={Megaphone} size="lg"
      onClose={onClose} onSubmit={submit} busy={busy} error={err} submitLabel={post ? "Simpan perubahan" : "Simpan sebagai ide"} testId="mkt-post-form" submitTestId="mkt-post-submit" cancelTestId="mkt-post-cancel">
      <div className="grid gap-3">
        {!post && <TemplatePicker value={templateId} onApply={applyTemplate} currentUser={currentUser} />}
        <Field label="Judul konten *"><input className="field w-full" value={f.title} onChange={(e) => set("title", e.target.value)} placeholder="mis. Koleksi Batik Mega Mendung, warna baru Navy" data-testid="mkt-f-title" /></Field>
        <PilihBanyak label="Platform *" options={PILIHAN_PLATFORM} value={f.platforms} onToggle={toggle} testId="mkt-f-platforms" awalan="mkt-f-platform" />
        {akunCocok.length > 0 && (
          <PilihBanyak label="Akun yang memposting" testId="mkt-f-accounts" awalan="mkt-f-account" value={f.account_ids}
            options={akunCocok.map((a) => ({ key: a.id, label: `@${a.handle}${a.label ? ` · ${a.label}` : ""}`, hint: namaPlatform(a.platform) }))}
            onToggle={(id) => set("account_ids", f.account_ids.includes(id) ? f.account_ids.filter((x) => x !== id) : [...f.account_ids, id])} />
        )}
        {!post && meta?.active_entity_name && <p className="m-0 text-fs-12 text-kn-text-2" data-testid="mkt-f-entity-note">Konten ini dibuat untuk badan usaha <b>{meta.active_entity_name}</b>.</p>}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Field label="Jenis konten"><KNSelect data-testid="mkt-f-type" className="field" value={f.content_type} onValueChange={(v) => set("content_type", v)} options={(meta?.content_types || ["foto"]).map((t) => ({ value: t, label: String(t).charAt(0).toUpperCase() + String(t).slice(1).replace(/_/g, " ") }))} /></Field>
          <Field label="Tanggal & jam tayang"><KNDateTimePicker className="w-full" value={f.publish_at} onChange={(v) => set("publish_at", v)} data-testid="mkt-f-publish-at" /></Field>
          <Field label="Penanggung jawab"><KNSelect data-testid="mkt-f-pic" className="field" value={f.pic_user_id} onValueChange={(v) => set("pic_user_id", v)} options={[{ value: "", label: "Belum dipilih" }, ...(meta?.pic_options || []).map((u) => ({ value: u.id, label: u.role ? `${u.name} (${roleLabel(u.role)})` : u.name }))]} /></Field>
        </div>
        <Field label="Kampanye"><KNSelect data-testid="mkt-f-campaign" className="field" value={f.campaign_id} onValueChange={(v) => set("campaign_id", v)} options={[{ value: "", label: "Tanpa kampanye" }, ...campaigns.filter((c) => c.status !== "archived").map((c) => ({ value: c.id, label: `${c.name}${c.start_date ? ` (${formatDate(c.start_date)} – ${c.end_date ? formatDate(c.end_date) : "…"})` : ""}` }))]} /></Field>
        <Field label={`Caption · ${capLen} karakter${capLen > 2200 ? " (melebihi batas Instagram 2.200)" : ""}`}>
          <textarea className="field w-full" rows={5} value={f.caption} onChange={(e) => set("caption", e.target.value)} placeholder="Tulis caption lengkap di sini…" data-testid="mkt-f-caption" />
        </Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Hashtag (pisahkan spasi)"><input className="field w-full" value={f.hashtags} onChange={(e) => set("hashtags", e.target.value)} placeholder="#kainnusantara #batik #kainpremium" data-testid="mkt-f-hashtags" /></Field>
          <Field label="Ajakan (CTA)"><input className="field w-full" value={f.cta} onChange={(e) => set("cta", e.target.value)} placeholder="mis. DM untuk katalog / Klik link di bio" data-testid="mkt-f-cta" /></Field>
        </div>
        <Field label="Bahan konten">
          <SearchInput value={q} onChange={setQ} placeholder="Cari kode desain, SKU, nama produk, nomor pesanan khusus" testId="mkt-f-asset-search" />
        </Field>
        {found && (
          <div className="-mt-2 max-h-56 overflow-auto rounded-lg border border-kn-divider p-1" data-testid="mkt-f-asset-results">
            {found.designs.map((d) => <Hasil key={d.id} onClick={() => addAsset("design", d)} jenis="Desain" teks={`${d.code} · ${d.title || ""}`} />)}
            {found.products.map((p) => <Hasil key={p.id} onClick={() => addAsset("product", p)} jenis="Produk" teks={`${p.sku} · ${p.name}`} />)}
            {found.special_orders.map((o) => <Hasil key={o.id} onClick={() => addAsset("special_order", o)} jenis="Pesanan khusus" teks={`${o.number} · ${o.title || o.customer_name}`} />)}
            {!found.designs.length && !found.products.length && !found.special_orders.length && <p className="m-0 p-2 text-fs-13 text-kn-text-2">Tidak ada hasil.</p>}
          </div>
        )}
        {f.assets.length > 0 && (
          <ul className="m-0 -mt-1 grid list-none gap-1 p-0 text-fs-13" data-testid="mkt-f-assets">
            {f.assets.map((a) => (
              <li key={a.ref_id} className="flex items-center justify-between gap-2 border-b border-kn-divider py-1" data-testid={`mkt-f-asset-${a.ref_id}`}>
                <span className="min-w-0 break-words">{a.label}</span>
                <IconButton kecil icon={X} label={`Lepas ${a.label}`} onClick={() => set("assets", f.assets.filter((x) => x.ref_id !== a.ref_id))} />
              </li>
            ))}
          </ul>
        )}
        <Field label="Catatan internal"><input className="field w-full" value={f.notes} onChange={(e) => set("notes", e.target.value)} placeholder="brief untuk desainer / referensi visual" data-testid="mkt-f-notes" /></Field>
      </div>
    </FormModal>
  );
}

function Hasil({ onClick, jenis, teks }) {
  return (
    <button type="button" onClick={onClick} className="flex min-h-touch w-full items-center gap-2 rounded-md px-2 py-1 text-left text-fs-13 hover:bg-kn-action-soft sm:min-h-0">
      <span className="w-28 shrink-0 text-kn-text-2">{jenis}</span><span className="min-w-0 truncate">{teks}</span>
    </button>
  );
}
