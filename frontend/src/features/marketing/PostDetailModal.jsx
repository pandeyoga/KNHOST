/** PostDetailModal — rincian konten: status & aksi alur, lampiran, performa, riwayat. */
import { useEffect, useState } from "react";
import apiErrorText from "../../utils/apiError";
import { Upload, X } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import { askReason, askConfirm, askText } from "@/services/confirmService";
import { AttachmentThumb } from "../../components/AttachmentThumb";   // UAT 24 Okt (P17)
import MediaLightbox from "../../components/MediaLightbox";
import { Field } from "../rnd/RndField";
import PostFormModal from "./PostFormModal";
import DuplicatePostModal from "./DuplicatePostModal";
import { mktApi, NEXT_ACTIONS, namaKanal, StatusKonten, METRIC_LABEL, fmtN, fmtWhen } from "./marketingShared";
import { can } from "../../config/roles";

export default function PostDetailModal({ postId, meta, campaigns, currentUser, onClose, onChanged, onOpenPost }) {
  const [post, setPost] = useState(null);
  const [edit, setEdit] = useState(false);
  const [dup, setDup] = useState(false);
  const [catat, setCatat] = useState(false);
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [url, setUrl] = useState("");
  const [metrics, setMetrics] = useState({});
  const [attView, setAttView] = useState(-1);
  // Sisir lanjutan gerbang peran (2026-10-21): ubah/transisi/lampiran/metrik = marketing.update; hapus = marketing.delete.
  // PR-T7 (#15) — menyetujui = marketing.update (transisi) + marketing.approve (marketing_service, PR-T2; dulu nama peran).
  const canEdit = can(currentUser?.permissions, "marketing", "update");
  const canDelete = can(currentUser?.permissions, "marketing", "delete");
  const isApprover = canEdit && can(currentUser?.permissions, "marketing", "approve");

  const refresh = async () => { const p = await mktApi.post(postId); setPost(p); setUrl(p.published_url || ""); setMetrics(p.metrics || {}); };
  useEffect(() => { refresh().catch(() => setErr("Konten tidak ditemukan.")); }, [postId]); // eslint-disable-line

  const act = async (a) => {
    setErr("");
    let note = "";
    if (a.reason) { note = await askReason({ title: `${a.label} · alasan?`, testId: "mkt-reason" }); if (!note) return; }
    setBusy(true);
    try { setPost(await mktApi.transition(post.id, { to: a.to, note, published_url: a.url ? url : "" })); onChanged?.(); }
    catch (e) { setErr(apiErrorText(e, "Gagal mengubah status.")); } finally { setBusy(false); }
  };
  const saveMetrics = async () => {
    setBusy(true); setErr("");
    try { setPost(await mktApi.metrics(post.id, { metrics })); setCatat(false); onChanged?.(); }
    catch (e) { setErr(apiErrorText(e, "Gagal menyimpan performa.")); } finally { setBusy(false); }
  };
  const upload = async (files) => {
    setBusy(true); setErr("");
    try { let latest = post; for (const f of files) latest = (await mktApi.upload(post.id, f)).post; setPost(latest); }
    catch (e) { setErr(apiErrorText(e, "Unggah gagal.")); } finally { setBusy(false); }
  };
  const remove = async () => {
    const ok = await askConfirm({ title: `Hapus konten "${post.title}"?`, danger: true, testId: "mkt-delete-confirm" });
    if (!ok) return;
    try { await mktApi.deletePost(post.id); onChanged?.(); onClose(); } catch (e) { setErr(apiErrorText(e, "Gagal menghapus.")); }
  };

  const saveTemplate = async () => {
    const name = await askText({ title: "Simpan sebagai template", reasonLabel: "Nama template", message: "Caption, hashtag, platform, jenis konten, ajakan, dan catatan disimpan untuk dipakai lagi.", testId: "mkt-template-name" });
    if (!name) return;
    try {
      await mktApi.createTemplate({ name, title: post.title, caption: post.caption, hashtags: post.hashtags, platforms: post.platforms, content_type: post.content_type, cta: post.cta, notes: post.notes, source_post_id: post.id });
      setInfo(`Template "${name}" tersimpan. Pilih saat membuat konten baru.`);
    } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan template.")); }
  };

  if (!post) return <DetailPopup open title="Rincian konten" onClose={onClose} testId="mkt-post-detail-loading">{err ? <ErrorNotice message={err} /> : <EmptyState kind="loading" what="konten" compact />}</DetailPopup>;
  const actions = (NEXT_ACTIONS[post.status] || []).filter((a) => !a.approver || isApprover);
  const camp = campaigns?.find((c) => c.id === post.campaign_id);
  const lampiran = post.attachments || [];
  const belumTayang = post.status !== "published";
  const lain = [
    canEdit && { key: "edit", label: "Ubah", onClick: () => setEdit(true), hidden: !belumTayang },
    canEdit && { key: "duplicate", label: "Duplikat", onClick: () => setDup(true) },
    canEdit && { key: "template", label: "Simpan sebagai template", onClick: saveTemplate },
    canDelete && { key: "delete", label: "Hapus", onClick: remove, bahaya: true, hidden: !belumTayang },
  ].filter((x) => x && !x.hidden).map((x) => ({ ...x, testId: { edit: "mkt-edit-post", duplicate: "mkt-duplicate-post", template: "mkt-save-template", delete: "mkt-delete-post" }[x.key] }));
  const isi = [
    ["Tayang", post.publish_at ? fmtWhen(post.publish_at) : "Belum dijadwalkan"],
    ["Platform", namaKanal(post.platforms)],
    ["Akun", (post.accounts || []).map((a) => `@${a.handle}`).join(", ")],
    ["Badan usaha", post.entity_name && <span data-testid="mkt-detail-entity">{post.entity_name}</span>],
    ["Kampanye", camp?.name],
    ["Penanggung jawab", post.pic_name || "Belum ada"],
    ["Ajakan", post.cta],
    ["Bahan", (post.assets || []).map((a) => a.label).join(", ")],
    ["Catatan", post.notes],
    ["Tautan", post.published_url && <a href={post.published_url} target="_blank" rel="noreferrer" className="break-all text-kn-action underline" data-testid="mkt-published-link">{post.published_url}</a>],
  ].filter(([, v]) => v);

  return (
    <>
      <DetailPopup open title={post.title} subtitle={`Dibuat ${post.created_by || "tanpa nama"}`} onClose={onClose} testId="mkt-post-detail"
        badges={<StatusKonten status={post.status} testId="mkt-detail-status" />}
        actions={lain.length > 0 && <RowMenu label="Aksi lain" testId="mkt-detail-menu" items={lain} />}
        footer={canEdit && actions.length > 0 && actions.map((a) => (
          <Button key={a.to} jenis={a.primary ? "utama" : "biasa"} sibuk={busy} onClick={() => act(a)} testId={`mkt-action-${a.to}`}>{a.label}</Button>
        ))}>
        <div className="grid gap-5 text-fs-14">
          <ErrorNotice message={err} testId="mkt-detail-error" />
          {info && <div className="notice-bar success" data-testid="mkt-detail-info"><span>{info}</span></div>}
          {post.status === "scheduled" && canEdit && (
            <label className="block"><span className="field-label">Tautan konten (tempel sesudah diposting)</span>
              <input className="field w-full" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.instagram.com/p/…" data-testid="mkt-published-url" /></label>
          )}
          <div>
            <h4 className="m-0 mb-1 text-fs-14 font-bold">Caption</h4>
            <p className="m-0 whitespace-pre-wrap" data-testid="mkt-detail-caption">{post.caption || <span className="text-kn-text-2">Belum ada caption.</span>}</p>
            {post.hashtags?.length > 0 && <p className="m-0 mt-1 text-kn-text-2">{post.hashtags.map((h) => `#${h}`).join(" ")}</p>}
          </div>
          <dl className="m-0 grid grid-cols-[130px_1fr] gap-x-4 gap-y-2">
            {isi.map(([l, v]) => <div key={l} className="contents"><dt className="text-kn-text-2">{l}</dt><dd className="m-0 min-w-0 break-words">{v}</dd></div>)}
          </dl>
          <section>
            <div className="mb-2 flex items-center justify-between gap-2"><h4 className="m-0 text-fs-14 font-bold">Gambar dan video ({lampiran.length})</h4>
              {canEdit && <label className="secondary-button cursor-pointer" data-testid="mkt-upload-label"><Upload size={16} aria-hidden="true" /> Unggah<input type="file" multiple accept="image/*,video/*,.pdf" className="hidden" data-testid="mkt-upload" onChange={(e) => { const fs = Array.from(e.target.files || []); if (fs.length) upload(fs); e.target.value = ""; }} /></label>}
            </div>
            <div className="flex flex-wrap gap-2" data-testid="mkt-attachments">
              {lampiran.map((f, i) => <Thumb key={f.id} meta={f} url={mktApi.attachmentUrl(post.id, f.id)} onOpen={() => setAttView(i)} onRemove={canEdit && belumTayang ? async () => setPost(await mktApi.removeAttachment(post.id, f.id)) : null} />)}
              {attView >= 0 && <MediaLightbox items={lampiran.map((f) => ({ url: mktApi.attachmentUrl(post.id, f.id), filename: f.filename, content_type: f.content_type }))}
                index={attView} onClose={() => setAttView(-1)} testId="mkt-attachment-lightbox" />}
              {!lampiran.length && <p className="m-0 text-kn-text-2">Belum ada gambar atau video.</p>}
            </div>
          </section>

          {!belumTayang && (
            <section data-testid="mkt-metrics">
              <div className="mb-2 flex items-center justify-between gap-2"><h4 className="m-0 text-fs-14 font-bold">Performa</h4>
                {canEdit && <Button onClick={() => { setMetrics(post.metrics || {}); setCatat(true); }} testId="mkt-edit-metrics">{post.metrics?.recorded_at ? "Ubah performa" : "Catat performa"}</Button>}
              </div>
              {post.metrics?.recorded_at ? (
                <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-5">
                  {Object.entries(METRIC_LABEL).map(([k, l]) => <div key={k}><dt className="text-fs-12 text-kn-text-2">{l}</dt><dd className="m-0 font-bold">{fmtN(post.metrics[k])}</dd></div>)}
                </dl>
              ) : <p className="m-0 text-kn-text-2">Belum dicatat. Angkanya disalin dari laporan di platformnya.</p>}
              {post.metrics?.recorded_at && <p className="m-0 mt-2 text-fs-12 text-kn-text-2">Terakhir dicatat {fmtWhen(post.metrics.recorded_at)}, interaksi {fmtN((post.metrics.likes || 0) + (post.metrics.comments || 0) + (post.metrics.shares || 0) + (post.metrics.saves || 0))}</p>}
            </section>
          )}

          <section>
            <h4 className="m-0 mb-2 text-fs-14 font-bold">Riwayat</h4>
            <ResponsiveTable testId="mkt-history" rowKey="kunci" rows={[...(post.history || [])].reverse().map((h, i) => ({ ...h, kunci: i }))} empty="Belum ada riwayat."
              columns={[
                { key: "at", header: "Waktu", mobile: "subtitle", render: (h) => fmtWhen(h.at) },
                { key: "by", header: "Oleh", mobile: "title" },
                { key: "note", header: "Catatan", wrap: true, mobileWrap: true },
                { key: "status", header: "Status", mobile: "badge", render: (h) => <StatusKonten status={h.status} /> },
              ]} />
          </section>
        </div>
      </DetailPopup>
      {catat && (
        <FormModal open title="Performa konten" subtitle="Salin angkanya dari laporan di platformnya." onClose={() => setCatat(false)} onSubmit={saveMetrics} busy={busy} error={err}
          submitLabel="Simpan performa" testId="mkt-metrics-form" submitTestId="mkt-save-metrics">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {Object.entries(METRIC_LABEL).map(([k, l]) => (
              <Field key={k} label={l}><input type="number" min="0" className="field w-full" value={metrics[k] ?? ""} onChange={(e) => setMetrics((m) => ({ ...m, [k]: e.target.value }))} data-testid={`mkt-metric-${k}`} /></Field>
            ))}
          </div>
        </FormModal>
      )}
      {dup && <DuplicatePostModal post={post} onClose={() => setDup(false)} onDone={(p) => { setDup(false); onChanged?.(); onOpenPost?.(p.id); }} />}
      {edit && <PostFormModal meta={meta} campaigns={campaigns} post={post} currentUser={currentUser} onClose={() => setEdit(false)} onSaved={(p) => { setPost(p); setEdit(false); onChanged?.(); }} />}
    </>
  );
}

function Thumb({ meta, url, onRemove, onOpen }) {
  return (
    <div className="relative h-20 w-20" data-testid={`mkt-attachment-${meta.id}`} title={meta.filename}>
      {/* UAT 24 Okt (P17) — klik membuka lightbox di halaman ini (dulu URL mentah di tab baru). */}
      <AttachmentThumb item={{ url, filename: meta.filename, content_type: meta.content_type }} size={80} onOpen={onOpen} />
      {onRemove && <button type="button" onClick={onRemove} aria-label={`Hapus ${meta.filename}`} className="absolute right-0.5 top-0.5 rounded-full bg-white p-1 text-kn-text shadow max-sm:p-2" data-testid={`mkt-attachment-remove-${meta.id}`}><X size={12} /></button>}
    </div>
  );
}
