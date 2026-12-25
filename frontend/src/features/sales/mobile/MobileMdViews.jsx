/**
 * Layar HP untuk MD / Merchandiser:
 *  - MobileMdDesk            : Meja MD (/md/desk) — lima teratas per antrean; ketuk angkanya untuk semuanya.
 *  - MobileDesignRequests    : permintaan desain — ajukan, tugaskan desainer, ACC / minta revisi, batalkan.
 *  - MobileRndSamples        : sample & labdip — yang perlu tindakan dulu, Draf lewat saringan; nilai putaran, putuskan pemenang.
 *  - MobileMdProducts        : `MobileMdProducts.jsx` · permintaan pembelian & pantau PO: `MobileMdBeli.jsx`.
 * Endpoint & wewenang sama dengan layar komputer. G7-L2 — daftar memakai `ResponsiveTable`, kotak cari, dan satu tombol Saring.
 */
import { useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import AttachmentGallery from "../../../components/AttachmentThumb";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import { ListToolbar, MetricRow, SearchInput } from "../../../components/ListPageParts";
import { OrderBriefPhotos, WantedColors, sampleColors } from "../../../components/OrderBrief";   // G1-A
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import PerkiraanSelesai, { catatanRiwayat } from "../../../components/PerkiraanSelesai";   // G6-A
import ResponsiveTable from "../../../components/ResponsiveTable";
import SaringHp from "../../../components/SaringHp";
import StatusBadge from "../../../components/StatusBadge";
import MoneyInput from "../../../components/MoneyInput";
import DecimalInput from "../../../components/DecimalInput";
import { usePagedList } from "../../../hooks/usePagedList";
import usePagedRows from "../../../hooks/usePagedRows";
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "../../../services/confirmService";
import { formatCurrency, formatQty, todayWib, wibDate } from "../../../utils/formatters";
import DesignRequestCreateModal from "../../design/DesignRequestCreateModal";
import { referenceUrl } from "../../design/designRequestsApi";
import { cakupan, DaftarNilai } from "../../purchasing/daftarBagian";
import { adaTerlambat } from "../../rnd/SampleBoardCard";
import { nadaPil, sampleStatusMeta } from "../../rnd/rndMeta";
import { ageTone, badgeGroup, badgeLabel, mdDesk, rowLink } from "../../sales_admin/workDeskApi";
import { errText } from "./MobileSalesFlows";
import { useSubpageBack } from "./subpageBack";
import { Back, Field, fmtDate, fmtTgl, Kotak, list, NADA, Notice, Pill } from "./mdMobileParts";
import { KOLOM_UNDUH_DSR } from "../../design/kolomUnduh";

// Layar Produk & pembelian di berkas sendiri (batas 500 baris); diekspor ulang supaya impor lama tetap jalan.
export { MobileMdProducts } from "./MobileMdProducts";
export { MobilePoWatch, MobilePurchaseRequisitions, prCreatedText, prRealizationDocs, prRealizationText } from "./MobileMdBeli";

const Memuat = () => <p className="py-8 text-center text-fs-14 text-kn-text-2">Memuat…</p>;

/* ───────────── Meja MD ───────────── */

const TERATAS = 5;
const warnaUmur = (hari) => (Number(hari || 0) >= 7 ? "text-kn-danger-text" : Number(hari || 0) >= 3 ? "text-kn-warning-text" : "text-kn-text-2");

/** Baris antrean: judul & umur, lalu nomor & posisinya. */
function BarisMeja({ q, rows, onOpenRow }) {
  return (
    <ResponsiveTable mode="cards" testId={`m-md-daftar-${q.id}`} what="pekerjaan" rows={rows} rowKey={(r) => `${r.ref_type}-${r.ref_id}`} rowTestId={(r) => `m-md-row-${r.antrean?.id || q.id}-${r.ref_id}`}
      onRowClick={(r) => onOpenRow(r, r.antrean || q)} empty="Antrean bersih."
      columns={[
        { key: "title", header: "Pekerjaan", mobile: "title", render: (r) => (r.ref_type === "design_request" && r.subtitle) || r.title },   // permintaan desain: isinya, bukan "Internal · Motif"
        { key: "umur", header: "Umur", mobile: "amount", render: (r) => <span className={`font-semibold ${warnaUmur(r.age_days)}`}>{ageTone(r.age_days).label}</span> },
        { key: "nomor", header: "Nomor", mobile: "subtitle", render: (r) => r.number || r.subtitle },
        { key: "badge", header: "Posisi", mobile: "badge", render: (r) => (r.badge ? <StatusBadge tone={NADA[badgeGroup(r.badge)]} label={badgeLabel(r.badge)} /> : "") },
      ]} />
  );
}

export function MobileMdDesk({ selectedEntity, onOpenRow }) {
  const [desk, setDesk] = useState(null);
  const [err, setErr] = useState("");
  const [penuh, setPenuh] = useState("");   // antrean yang dibuka utuh ("semua" = seluruh antrean, tertua dulu)
  const load = () => mdDesk(cakupan(selectedEntity)).then((d) => { setDesk(d); setErr(""); }).catch((e) => setErr(errText(e, "Meja belum bisa dimuat.")));
  useEffect(() => { load(); }, [selectedEntity]); // eslint-disable-line react-hooks/exhaustive-deps
  const queues = desk?.queues || [];
  const total = queues.reduce((s, q) => s + (q.count || 0), 0);
  const semua = queues.flatMap((q) => (q.rows || []).map((r) => ({ ...r, antrean: q }))).sort((a, b) => (b.age_days || 0) - (a.age_days || 0));
  const tertua = semua[0];
  const dibuka = penuh === "semua" ? { id: "semua", label: "Semua pekerjaan", rows: semua } : queues.find((q) => q.id === penuh);
  const diKepala = useSubpageBack(() => setPenuh(""), !!dibuka, dibuka?.label || "");
  const { pageRows, pager } = usePagedRows(dibuka?.rows || [], { pageSize: 20, testId: "m-md-desk-halaman" });

  if (dibuka) {
    return (
      <div className="space-y-3" data-testid={`m-md-queue-penuh-${dibuka.id}`}>
        {!diKepala && <Back label="Meja" onClick={() => setPenuh("")} testId="m-md-desk-back" />}
        <BarisMeja q={dibuka} rows={pageRows} onOpenRow={onOpenRow} />
        {(dibuka.rows || []).length > 20 && pager}
      </div>
    );
  }
  return (
    <div className="space-y-4" data-testid="m-md-desk">
      <ErrorNotice message={err} onRetry={load} onDismiss={() => setErr("")} testId="m-md-desk-error" />
      {!desk && !err && <Memuat />}
      {desk && (
        <MetricRow testId="m-md-metrics" items={[
          { label: "Perlu ditindak", value: total, testId: "m-md-metric-open", onClick: total ? () => setPenuh("semua") : undefined },
          { label: "Paling lama", value: tertua ? ageTone(tertua.age_days).label : "Tidak ada", testId: "m-md-metric-oldest", onClick: tertua ? () => onOpenRow(tertua, tertua.antrean) : undefined },
        ]} />
      )}
      {queues.filter((q) => (q.count || 0) > 0).map((q) => {
        const buka = () => setPenuh(q.id);
        return (
          <section key={q.id} data-testid={`m-md-queue-${q.id}`}>
            <button type="button" className="flex min-h-touch w-full items-center gap-2 text-left" onClick={buka} data-testid={`m-md-queue-toggle-${q.id}`} title={q.hint || undefined}>
              <span className="min-w-0 flex-1 truncate text-fs-16 font-semibold">{q.label}</span>
              {q.value_kind === "money" && Number(q.total_value) > 0 && <span className="text-fs-12 tabular-nums text-kn-text-2">{formatCurrency(q.total_value)}</span>}
              <span className="shrink-0 text-fs-14 font-semibold text-kn-action" data-testid={`m-md-count-${q.id}`}>{q.count > TERATAS ? `Semua ${q.count}` : q.count}</span>
            </button>
            <BarisMeja q={q} rows={(q.rows || []).slice(0, TERATAS)} onOpenRow={onOpenRow} />
          </section>
        );
      })}
      {desk && queues.some((q) => !(q.count || 0)) && (
        <p className="text-fs-14 text-kn-text-2" data-testid="m-md-bersih">Tidak ada pekerjaan di: {queues.filter((q) => !(q.count || 0)).map((q) => q.label).join(", ")}.</p>
      )}
    </div>
  );
}
export const mdRowTarget = (row, queue) => {
  if (row.ref_type === "design_request") return { tab: "design", id: row.ref_id };
  if (row.ref_type === "md_sample" || row.ref_type === "rnd_sample") return { tab: "sample", id: row.ref_id };
  if (row.ref_type === "purchase_requisition") return { tab: "more", sub: "pr", id: row.ref_id };
  const l = rowLink(row, queue?.id, "md");
  return { full: l };
};

/* ───────────── Permintaan desain ───────────── */

const DSR_TONE = { submitted: "menunggu", assigned: "reserved", in_progress: "in_progress", delivered: "pending", revision: "partial", approved: "approved", cancelled: "cancelled", draft: "draft" };

function DesignDetail({ id, meta, onBack }) {
  const [d, setD] = useState(null);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [assign, setAssign] = useState({ assigned_to: "", due_date: "" });
  const load = () => axios.get(`${API}/design-requests/${id}`).then((r) => setD(r.data)).catch((e) => setMsg({ ok: false, text: errText(e, "Gagal memuat.") }));
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const act = async (path, body, okText) => {
    setBusy(true); setMsg(null);
    try { await axios.post(`${API}/design-requests/${id}/${path}`, body); await load(); setMsg({ ok: true, text: okText }); }
    catch (e) { setMsg({ ok: false, text: errText(e, "Aksi gagal.") }); } finally { setBusy(false); }
  };
  // G5-59 — dialog batal dulu bertombol generik "Konfirmasi"; "ACC desain" langsung menulis tanpa konfirmasi.
  const withReason = async (path, title, okText, confirmLabel) => { const reason = await askReason({ title, danger: path !== "approve", confirmLabel }); if (reason) act(path, { reason, note: reason }, okText); };
  const approve = async () => {
    if (!(await askConfirm({ title: `ACC desain ${d.number}?`, message: "Desain yang dikirim desainer disetujui dan permintaan ditutup.", confirmLabel: "ACC desain" }))) return;
    act("approve", { note: "" }, "Desain di-ACC.");
  };
  const kembali = <Back label="Permintaan desain" onClick={onBack} testId="m-dsr-back" judul={d?.number || "Permintaan desain"} />;
  if (!d) return <div className="space-y-3">{kembali}{msg ? <Notice msg={msg} /> : <Memuat />}</div>;
  const open = !["approved", "cancelled"].includes(d.status);
  return (
    <div className="space-y-3" data-testid="m-dsr-detail">
      {kembali}
      <Notice msg={msg} testId="m-dsr-msg" onDismiss={() => setMsg(null)} />
      <Kotak>
        <div className="mb-2 flex items-center justify-between gap-2"><b className="text-kn-action">{d.number}</b><Pill label={d.status_label || d.status} tone={DSR_TONE[d.status]} testId="m-dsr-status" /></div>
        <p className="whitespace-pre-wrap">{d.brief || "Belum ada isi permintaan."}</p>
        <div className="mt-2"><DaftarNilai kolom={1} isi={[
          ["Jenis", [d.target_label, d.category_name].filter(Boolean).join(", ")], d.customer_name && ["Pelanggan", d.customer_name], d.so_number && ["Untuk pesanan", d.so_number],
          ["Diminta", [d.requested_by, fmtDate(d.requested_at)].filter(Boolean).join(", ")], ["Desainer", d.assigned_name || "Belum ditugaskan"],
          d.due_date && ["Tenggat", <span key="t" className={d.is_overdue ? "text-kn-danger-text" : ""}>{fmtDate(d.due_date)}{d.is_overdue ? " terlambat" : ""}</span>],
          (d.designs || []).length > 0 && ["Desain terkirim", d.designs.map((x) => x.code || x.title).join(", ")], d.reject_reason && ["Catatan revisi", d.reject_reason],
        ]} /></div>
        <PerkiraanSelesai jenis="desain" dok={d} className="border-b border-kn-row py-1.5 max-sm:text-fs-14" testId="m-dsr-perkiraan" />
        {/* G1-A — warna lengkap (termasuk warna bebas) dan foto referensi tampil di HP (dulu hanya nama warna, tanpa foto). */}
        <WantedColors colors={d.color_targets} testId="m-dsr-colors" className="mt-3" />
        {(d.references || []).length > 0 && <div className="mt-3"><AttachmentGallery size={68} testId="m-dsr-ref"
          items={d.references.map((r) => ({ url: referenceUrl(d.id, r.id), filename: r.filename, content_type: r.content_type || "image/*", caption: r.caption }))} /></div>}
      </Kotak>
      {["submitted", "assigned", "revision"].includes(d.status) && (
        <Kotak judul={d.assigned_to ? "Ganti desainer" : "Tugaskan desainer"} testId="m-dsr-assign" className="space-y-3">
          <Field label="Desainer" req><KNSelect value={assign.assigned_to} onValueChange={(v) => setAssign({ ...assign, assigned_to: v })} options={(meta?.designers || []).map((x) => ({ value: x.id, label: x.name }))} placeholder="Pilih desainer" data-testid="m-dsr-assign-to" className="field" /></Field>
          <Field label="Tenggat"><KNDatePicker value={assign.due_date} onChange={(v) => setAssign({ ...assign, due_date: v || "" })} data-testid="m-dsr-assign-due" /></Field>
          <Button jenis="utama" className="w-full" disabled={busy || !assign.assigned_to} onClick={() => act("assign", assign, "Desainer ditugaskan.")} testId="m-dsr-assign-submit">Tugaskan</Button>
        </Kotak>
      )}
      {d.status === "delivered" && (
        <div className="grid grid-cols-2 gap-2" data-testid="m-dsr-decide">
          <Button disabled={busy} onClick={() => withReason("reject", "Apa yang perlu diubah?", "Dikembalikan untuk revisi.", "Minta revisi")} testId="m-dsr-reject">Minta revisi</Button>
          <Button jenis="utama" disabled={busy} onClick={approve} testId="m-dsr-approve">ACC desain</Button>
        </div>
      )}
      {d.status === "draft" && <Button jenis="utama" className="w-full" disabled={busy} onClick={() => act("submit", {}, "Diajukan.")} testId="m-dsr-submit-draft">Ajukan</Button>}
      {open && <Button jenis="teks" className="w-full !text-kn-danger-text" disabled={busy} onClick={() => withReason("cancel", `Batalkan ${d.number}?`, "Permintaan dibatalkan.", "Batalkan permintaan")} testId="m-dsr-cancel">Batalkan permintaan</Button>}
      {(d.history || []).length > 0 && (
        <Kotak judul="Riwayat" testId="m-dsr-history">
          <ul className="grid gap-2">{d.history.slice().reverse().slice(0, 12).map((h, i) => (
            <li key={i}><b>{h.label || badgeLabel(h.status || h.action)}</b> <span className="text-kn-text-2">{fmtDate(h.at || h.timestamp)}, {h.by || h.user}</span>{catatanRiwayat(h) && <span className="block">{catatanRiwayat(h)}</span>}</li>))}</ul>
        </Kotak>
      )}
    </div>
  );
}

export function MobileDesignRequests({ focusId, selectedEntity }) {
  const [meta, setMeta] = useState(null);
  const [status, setStatus] = useState("");
  const [cari, setCari] = useState("");
  const [sel, setSel] = useState(focusId || null);
  const [create, setCreate] = useState(false);
  const [msg, setMsg] = useState(null);
  const params = useMemo(() => ({ ...cakupan(selectedEntity), ...(status === "terlambat" ? { overdue: 1 } : status ? { status } : {}) }), [selectedEntity, status]);
  const h = usePagedList("/design-requests", { params, search: cari, pageSize: 20 });
  useEffect(() => { axios.get(`${API}/design-requests/meta`).then((r) => setMeta(r.data)).catch(() => {}); }, []);
  useEffect(() => { if (focusId) setSel(focusId); }, [focusId]);
  if (sel) return <DesignDetail id={sel} meta={meta} onBack={() => { setSel(null); h.refresh(); }} />;
  return (
    <div className="space-y-3" data-testid="m-design-requests">
      <Notice msg={msg} testId="m-dsr-list-msg" onDismiss={() => setMsg(null)} />
      <ListToolbar testId="m-dsr-toolbar" count={`${h.total} permintaan`}
        actions={<Button jenis="utama" icon={Plus} onClick={() => setCreate(true)} testId="m-dsr-new">Buat permintaan</Button>}>
        <SearchInput testId="m-dsr-cari" placeholder="Cari nomor, isi, pelanggan" value={cari} onChange={setCari} />
        <SaringHp testId="m-dsr-saring" aktif={status ? 1 : 0} onReset={() => setStatus("")}>
          <FilterSelect testId="m-dsr-filter" ariaLabel="Status permintaan" value={status} onChange={(v) => setStatus(v || "")}
            options={[{ key: "", label: "Semua status" }, { key: "terlambat", label: "Lewat tenggat" }, ...(meta?.statuses || []).map((s) => ({ key: s.id, label: s.label }))]} />
        </SaringHp>
      </ListToolbar>
      <ResponsiveTable testId="m-dsr" what="permintaan desain" rows={h.items} rowTestId={(r) => `m-dsr-${r.id}`} loading={h.loading} error={h.error} onRetry={h.refresh}
        filtered={Boolean(status || cari)} onReset={() => { setStatus(""); setCari(""); }} onRowClick={(r) => setSel(r.id)} empty="Belum ada permintaan desain."
        columns={[
          { key: "brief", header: "Permintaan", mobile: "title", lebar: 320, render: (r) => r.brief || r.target_label },
          { key: "tenggat", header: "Tenggat", mobile: "amount", render: (r) => (r.due_date ? <span className={r.is_overdue ? "font-semibold text-kn-danger-text" : "text-kn-text-2"}>{fmtTgl(r.due_date)}{r.is_overdue ? " lewat" : ""}</span> : "") },
          { key: "nomor", header: "Nomor", mobile: "subtitle", render: (r) => r.number },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <Pill label={r.status_label || r.status} tone={DSR_TONE[r.status]} /> },
        ]}
        footer={h.total > 20 && <PaginationBar testId="m-dsr-halaman" label="permintaan" {...propHalaman(h)}
          exportConfig={{ filename: "permintaan-desain", columns: KOLOM_UNDUH_DSR, rows: h.items, fetchAll: h.fetchAll }} />} />
      {/* D-27 — form yang sama dengan komputer (di HP tampil layar penuh satu kolom). */}
      <DesignRequestCreateModal open={create} meta={meta || undefined} testId="m-dsr-create" onClose={() => setCreate(false)}
        onCreated={(doc) => { setCreate(false); setMsg({ ok: true, text: `${doc?.number || "Permintaan desain"} diajukan.` }); h.refresh(); }} />
    </div>
  );
}

/* ───────────── Sample & labdip ───────────── */

const RESULT = { acc: ["ACC", "approved"], revisi: ["Revisi", "partial"], tolak: ["Tolak", "ditolak"] };
/** Bawaan daftar = yang masih harus dikerjakan. Urut: siap diputus, terlambat, lalu tenggat terdekat. */
const PERLU = "assessed,pending_pic,in_progress,sent";
const urutan = (s) => (["assessed", "pending_pic"].includes(s.status) ? 0 : adaTerlambat(s) ? 1 : 2);

function RoundAssess({ sample, round, onDone }) {
  const [f, setF] = useState({ result: "acc", score: "", note: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const submit = async () => {
    setBusy(true); setErr("");
    try { await axios.post(`${API}/rnd/samples/${sample.id}/rounds/${round.id}/assess`, { ...f, score: f.score === "" ? null : Number(f.score) }); onDone("Putaran dinilai."); }
    catch (e) { setErr(errText(e, "Gagal menilai putaran.")); } finally { setBusy(false); }
  };
  return (
    <div className="mt-3 space-y-3 border-t border-kn-row pt-3" data-testid={`m-smp-assess-${round.id}`}>
      <div className="grid grid-cols-3 gap-2" role="group" aria-label="Hasil penilaian">
        {Object.entries(RESULT).map(([k, [l]]) => (
          <Button key={k} jenis={f.result === k ? "utama" : undefined} aria-pressed={f.result === k} onClick={() => setF({ ...f, result: k })} testId={`m-smp-assess-${round.id}-${k}`}>{l}</Button>
        ))}
      </div>
      <Field label="Skor 0 sampai 100"><DecimalInput className="field" value={f.score} onChange={(v) => setF({ ...f, score: v })} data-testid={`m-smp-assess-${round.id}-score`} /></Field>
      <Field label="Catatan" req={f.result !== "acc"}><textarea className="field" rows={2} placeholder="Warna, rasa kain, tahan cuci" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} data-testid={`m-smp-assess-${round.id}-note`} /></Field>
      <ErrorNotice message={err} onDismiss={() => setErr("")} />
      <Button jenis="utama" className="w-full" sibuk={busy} disabled={f.result !== "acc" && !f.note.trim()} onClick={submit} testId={`m-smp-assess-${round.id}-submit`}>Simpan penilaian</Button>
    </div>
  );
}

function SampleDecide({ sample, reasons, onDone }) {
  const cands = (sample.participants || []).filter((p) => p.status === "acc" || p.last_result === "acc");
  const [f, setF] = useState({ supplier_id: cands[0]?.supplier_id || "", reason_code: "", note: "", price: "", moq: "", lead_time_days: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const submit = async () => {
    setBusy(true); setErr("");
    try {
      await axios.post(`${API}/rnd/samples/${sample.id}/decide`, { ...f, price: Number(f.price || 0), moq: Number(f.moq || 0), lead_time_days: Number(f.lead_time_days || 0), supplier_uom: sample.unit || "" });
      onDone("Pemenang sample diputus.");
    } catch (e) { setErr(errText(e, "Gagal memutus sample.")); } finally { setBusy(false); }
  };
  return (
    <Kotak judul="Putuskan pemenang" testId="m-smp-decide" className="space-y-3">
      {cands.length === 0 && <p className="text-kn-text-2" data-testid="m-smp-decide-none">Belum ada pemasok dengan hasil ACC. Nilai ronde atau minta ronde baru dulu.</p>}
      {cands.map((p) => (
        <button key={p.supplier_id} type="button" aria-pressed={f.supplier_id === p.supplier_id} onClick={() => setF({ ...f, supplier_id: p.supplier_id })} data-testid={`m-smp-decide-supplier-${p.supplier_id}`}
          className={`flex min-h-touch w-full items-center justify-between gap-3 rounded-lg border px-3 py-2 text-left ${f.supplier_id === p.supplier_id ? "border-kn-action bg-kn-action-soft" : "border-kn-divider"}`}>
          <b className="min-w-0">{p.supplier_name}</b><span className="shrink-0 text-fs-12 text-kn-text-2">skor {p.best_score ?? "-"}, {p.rounds} ronde</span>
        </button>
      ))}
      {cands.length > 0 && <>
        <Field label="Alasan memilih" req><KNSelect className="field" value={f.reason_code} onValueChange={(v) => setF({ ...f, reason_code: v })} options={(reasons || []).map((r) => ({ value: r.value, label: r.label }))} placeholder="Pilih alasan" data-testid="m-smp-decide-reason" /></Field>
        <Field label="Harga"><MoneyInput className="field" value={f.price} onChange={(v) => setF({ ...f, price: v })} testId="m-smp-decide-price" showPreview={false} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Minimal pesan"><DecimalInput className="field" value={f.moq} onChange={(v) => setF({ ...f, moq: v })} data-testid="m-smp-decide-moq" /></Field>
          <Field label="Lama kirim, hari"><input type="number" inputMode="numeric" className="field" value={f.lead_time_days} onChange={(e) => setF({ ...f, lead_time_days: e.target.value })} data-testid="m-smp-decide-lead" /></Field>
        </div>
        <Field label="Catatan"><textarea className="field" rows={2} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} data-testid="m-smp-decide-note" /></Field>
        <ErrorNotice message={err} onDismiss={() => setErr("")} testId="m-smp-decide-error" />
        <Button jenis="utama" className="w-full" sibuk={busy} disabled={!f.supplier_id || !f.reason_code} onClick={submit} testId="m-smp-decide-submit">Putuskan pemenang</Button>
      </>}
    </Kotak>
  );
}

function SampleDetail({ id, reasons, onBack }) {
  const [s, setS] = useState(null);
  const [msg, setMsg] = useState(null);
  const [assess, setAssess] = useState(null);
  const load = () => axios.get(`${API}/rnd/samples/${id}`).then((r) => setS(r.data)).catch((e) => setMsg({ ok: false, text: errText(e, "Gagal memuat sample.") }));
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const done = (t) => { setAssess(null); setMsg({ ok: true, text: t }); load(); };
  const kembali = <Back label="Sample & labdip" onClick={onBack} testId="m-smp-back" judul={s?.number || "Sample"} />;
  if (!s) return <div className="space-y-3">{kembali}{msg ? <Notice msg={msg} /> : <Memuat />}</div>;
  const status = sampleStatusMeta(s);
  return (
    <div className="space-y-3" data-testid="m-smp-detail">
      {kembali}
      <Notice msg={msg} testId="m-smp-msg" onDismiss={() => setMsg(null)} />
      <Kotak>
        <div className="mb-1 flex items-center justify-between gap-2"><b className="text-kn-action">{s.number}</b><StatusBadge status={s.status} tone={nadaPil(status.cls)} label={status.label} testId="m-smp-status" /></div>
        <p className="text-fs-16 font-semibold">{s.title}</p>
        {s.brief && <p className="mt-1 whitespace-pre-wrap" data-testid="m-smp-brief">{s.brief}</p>}
        <div className="mt-2"><DaftarNilai kolom={1} isi={[
          typeof s.spec_summary === "string" && s.spec_summary && ["Spesifikasi", s.spec_summary], s.qty_requested && ["Jumlah", `${formatQty(s.qty_requested)} ${s.unit || ""}`],
          ["Tenggat", fmtDate(s.target_date)], s.design_code && ["Desain", s.design_code], s.cost_total > 0 && ["Biaya", formatCurrency(s.cost_total)],
          s.decision?.supplier_name && ["Pemenang", [s.decision.supplier_name, s.decision.price && formatCurrency(s.decision.price)].filter(Boolean).join(", "), "m-smp-winner"],
        ]} /></div>
        <PerkiraanSelesai jenis="sample" dok={s} className="border-b border-kn-row py-1.5 max-sm:text-fs-14" testId="m-smp-perkiraan" />
        {/* G1-A — isi permintaan (warna, foto pesanan) terbaca di HP. */}
        <WantedColors colors={sampleColors(s)} testId="m-smp-colors" className="mt-3" />
        <div className="mt-2"><OrderBriefPhotos briefs={s.order_briefs} testId="m-smp-order" fileUrl={(fid) => `${API}/rnd/samples/${s.id}/order-references/${fid}`} /></div>
      </Kotak>
      <Kotak judul="Pemasok" testId="m-smp-participants">
        {(s.participants || []).length === 0 ? <p className="text-kn-text-2">Belum dikirim ke pemasok mana pun.</p>
          : <DaftarNilai kolom={1} isi={s.participants.map((p) => [p.supplier_name, `${p.rounds} ronde, skor ${p.best_score ?? "-"}`])} />}
      </Kotak>
      {(s.rounds || []).map((r) => {
        const canAssess = !["assessed", "cancelled"].includes(r.status) && !r.result && s.status !== "decided";
        return (
          <Kotak key={r.id} testId={`m-smp-round-${r.id}`}>
            <div className="flex items-center justify-between gap-2"><b className="min-w-0 truncate">{r.supplier_name}</b>
              {r.result ? <Pill label={(RESULT[r.result] || [r.result])[0]} tone={(RESULT[r.result] || [])[1]} /> : <Pill label={badgeLabel(r.status)} tone={r.status} />}</div>
            <p className="mt-0.5 text-kn-text-2">{r.type_code} ronde {r.round_no}, dikirim {fmtDate(r.sent_at)}{r.received_at ? `, diterima ${fmtDate(r.received_at)}` : ""}</p>
            {r.due_date && !r.result && <p className={r.overdue ? "font-semibold text-kn-danger-text" : "text-kn-text-2"}>Tenggat {fmtDate(r.due_date)}{r.overdue ? " terlambat" : ""}</p>}
            {r.score != null && <p className="text-kn-text-2">Skor {r.score}</p>}
            {r.measurements && Object.keys(r.measurements).length > 0 && <p>{Object.entries(r.measurements).map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join(", ")}</p>}
            {r.note && <p>{r.note}</p>}
            {(r.attachments || []).length > 0 && <div className="mt-2"><AttachmentGallery size={68} testId={`m-smp-proof-${r.id}`}
              items={r.attachments.map((a) => ({ url: `${API}/rnd/samples/${s.id}/rounds/${r.id}/attachments/${a.id}`, filename: a.filename, content_type: a.content_type }))} /></div>}
            {canAssess && (assess === r.id ? <RoundAssess sample={s} round={r} onDone={done} />
              : <Button className="mt-3 w-full" onClick={() => setAssess(r.id)} testId={`m-smp-assess-open-${r.id}`}>Nilai ronde ini</Button>)}
          </Kotak>
        );
      })}
      {["assessed", "in_progress", "sent"].includes(s.status) && <SampleDecide sample={s} reasons={reasons} onDone={(t) => { setMsg({ ok: true, text: t }); load(); }} />}
    </div>
  );
}

export function MobileRndSamples({ focusId, selectedEntity }) {
  const [rows, setRows] = useState(null);
  const [meta, setMeta] = useState(null);
  const [status, setStatus] = useState(PERLU);
  const [sel, setSel] = useState(focusId || null);
  const [q, setQ] = useState("");
  const [loadErr, setLoadErr] = useState(null);
  const load = () => axios.get(`${API}/rnd/samples`, { params: cakupan(selectedEntity) }).then((r) => { setRows(list(r.data)); setLoadErr(null); }).catch((e) => { setRows([]); setLoadErr(e); });
  useEffect(() => { axios.get(`${API}/rnd/meta`).then((r) => setMeta(r.data)).catch(() => {}); }, []);
  useEffect(() => { load(); }, [selectedEntity]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (focusId) setSel(focusId); }, [focusId]);
  const cocok = (r, st) => !st || st.split(",").includes(r.status);
  const shown = useMemo(() => (rows || []).filter((r) => cocok(r, status) && (!q.trim() || `${r.number} ${r.title}`.toLowerCase().includes(q.trim().toLowerCase())))
    .sort((a, b) => (status === PERLU ? urutan(a) - urutan(b) || String(a.target_date || "9").localeCompare(String(b.target_date || "9")) : 0)), [rows, status, q]);
  const { pageRows, pager } = usePagedRows(shown, { pageSize: 20, testId: "m-smp-halaman" });
  if (sel) return <SampleDetail id={sel} reasons={meta?.reasons} onBack={() => { setSel(null); load(); }} />;
  const jumlah = (st) => (rows || []).filter((r) => cocok(r, st)).length;
  return (
    <div className="space-y-3" data-testid="m-rnd-samples">
      <ListToolbar testId="m-smp-toolbar" count={`${shown.length} sample`}>
        <SearchInput testId="m-smp-search" placeholder="Cari nomor atau judul" value={q} onChange={setQ} />
        <SaringHp testId="m-smp-saring" aktif={status !== PERLU ? 1 : 0} onReset={() => setStatus(PERLU)}>
          <FilterSelect testId="m-smp-filter" ariaLabel="Status sample" value={status} onChange={(v) => setStatus(v || "")}
            options={[[PERLU, "Perlu tindakan"], ["assessed", "Ada yang ACC"], ["sent", "Terkirim ke pemasok"], ["in_progress", "Dikerjakan"], ["pending_pic", "Gagal, menunggu PIC"], ["draft", "Draf"], ["decided", "Pemenang dipilih"], ["cancelled", "Dibatalkan"], ["", "Semua status"]]
              .map(([key, label]) => ({ key, label, count: jumlah(key) }))} />
        </SaringHp>
      </ListToolbar>
      <ResponsiveTable testId="m-smp" what="sample" rows={pageRows} rowTestId={(r) => `m-smp-${r.id}`} loading={rows === null} error={loadErr} onRetry={load}
        filtered={Boolean(q || status !== PERLU)} onReset={() => { setQ(""); setStatus(PERLU); }} onRowClick={(r) => setSel(r.id)} empty="Tidak ada sample yang perlu ditindak. Draf ada di tombol Saring."
        columns={[
          { key: "title", header: "Judul", mobile: "title", lebar: 320 },
          { key: "tenggat", header: "Tenggat", mobile: "amount", render: (r) => (adaTerlambat(r) ? <span className="font-semibold text-kn-danger-text">Terlambat</span> : <span className={r.target_date && wibDate(r.target_date) < todayWib() ? "text-kn-warning-text" : "text-kn-text-2"}>{fmtTgl(r.target_date)}</span>) },
          { key: "nomor", header: "Nomor", mobile: "subtitle", render: (r) => r.number },
          { key: "status", header: "Status", mobile: "badge", render: (r) => { const m = sampleStatusMeta(r); return <StatusBadge status={r.status} tone={nadaPil(m.cls)} label={m.label} />; } },
        ]}
        footer={shown.length > 20 ? pager : null} />
    </div>
  );
}
