/**
 * EntityMasterKindPanel — tabel master BERLAPIS (global → badan usaha) untuk SATU jenis master (fase 3 · P2).
 *
 * KENAPA DIEKSTRAK: keputusan pemilik 26 Okt (D-01/D-02) — data yang sama dulu diedit di DUA layar:
 *   · Template Dokumen Dasar (AdminView) dan Master per Badan Usaha kind `document-templates` (koleksi sama);
 *   · Kategori Beban (editor akun COA) dan Master per Badan Usaha kind `expense-categories`.
 * Layar utamanya kini merender panel INI (lapisan global/khusus PT + baris baru) dengan form terlengkap dari layar
 * lamanya (`renderForm` / `fieldOptions`); Master per Badan Usaha cukup menautkan. Satu aturan lapisan, satu tempat.
 *
 * Yang dijaga (sama seperti sejak FASE E-4): setiap baris berlencana asal (Global / Badan usaha ini); baris global
 * yang ditimpa diredupkan; "Buat khusus <PT>" menyalin baris global; "Ikuti semua PT" melepas salinan; baris
 * global hanya bisa diubah di mode Semua Badan Usaha (server menolak 409). Hak tulis per jenis dihitung SERVER
 * (`data.can`). G7-L6 — satu bilah; klik baris membuka rinciannya; "Global" ditulis "Semua PT". L-03/L-06: ubah baris = pop-up `FormModal` (dulu sel tabel diketik langsung); tabel = `ResponsiveTable`
 * (kolom aksi menempel kanan, kartu di HP). PP-02 — ubah baris hanya mengirim isian yang diubah beserta nilai yang dilihat
 * (`useSimpanUsang`), jadi simpanan rekan yang lebih dulu masuk tidak tertimpa.
 *
 * Props: `kind` · `entities` · `selectedEntity` · `fieldOptions` ({ field: options } untuk isian `select`) ·
 *   `renderForm({ mode, values, setValues })` (isi form khusus; bawaan = isian `CREATE_FIELDS[kind]`) ·
 *   `rowActions(row, diRincian)` (aksi tambahan, mis. Pratinjau) · `notice` (node di atas tabel) · `onChanged()` · `testId`
 *   · `selKolom` ({ field: (row) => node } pengganti isi sel) · `saringBaris(row)` + `onLepasSaring()` · `bilahAwal` (isian di awal bilah, mis. pemilih jenis master) · `includeInactive` (baris nonaktif ikut tampil supaya bisa diaktifkan lagi) · `showRibbon` · `hintOverride`.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Copy, Pencil, Plus, RefreshCw, RotateCcw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button, { IconButton } from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import FormModal from "../../../components/FormModal";
import ListToolbar from "../../../components/ListToolbar";
import { HelpTip } from "../../../components/ListPageParts";
import OkNotice from "../../../components/OkNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import DecimalInput from "../../../components/DecimalInput";
import Rincian from "../Rincian";
import useSimpanUsang from "../../../hooks/useSimpanUsang";
import useUomConversions from "../../../hooks/useUomConversions";   // FASE U
import { uomSelectOptions } from "../../../utils/uomCatalog";        // FASE U
import { entityShortById } from "../../../utils/entityLabel";
import { formatCurrency } from "../../../utils/formatters";
import { stripInternalCodes } from "../../../utils/cleanText";
import { apiErrorText } from "../../../utils/apiError";
import { BELUM_BERUBAH } from "../../../utils/simpanUsang";
import { askConfirm } from "../../../services/confirmService";
import { COLUMNS, CREATE_FIELDS, cellText, defaultsFor, parseFieldValue, toInputValue } from "./masterFieldsConfig";

export const cleanHint = (t) => stripInternalCodes(String(t || "").replace(/`([^`]+)`/g, "$1"));
const errText = (e, fb) => apiErrorText(e, fb) || fb;
const BERURUT = ["stage_sequence", "section_order", "columns"];   // urutan isinya ikut berarti

/** Satu kalimat "sedang mengubah milik siapa" (G7-L6; dulu pita berwarna selebar layar). Rinciannya di ikon ? bilah. */
export function EntityScopeRibbon({ groupMode, entityLabel, testId = "em-scope-ribbon" }) {
  return (
    <p className="cfg-pita" data-testid={testId}>
      <span>{groupMode ? <>Yang diubah di sini berlaku untuk <b>semua PT</b>.</>
        : <>Berlaku untuk <b>{entityLabel}</b>. Baris milik semua PT tidak bisa diubah dari sini.</>}</span>
    </p>
  );
}
const bantuanLapisan = (groupMode, entityLabel) => (groupMode
  ? "Baris di sini dipakai semua PT yang tidak punya baris sendiri."
  : `Baris “Semua PT” dipakai ${entityLabel} selama belum punya baris sendiri. “Buat khusus ${entityLabel}” menyalin satu baris `
    + "supaya bisa diubah tanpa memengaruhi PT lain; “Ikuti semua PT” melepas salinan itu.");

/** Isian bawaan (dari `CREATE_FIELDS[kind]`). */
export function MasterFields({ kind, values, setValues, fieldOptions = {} }) {
  useUomConversions();
  const optionsOf = (f) => fieldOptions[f.key]
    || (f.optionsFrom === "uom" ? uomSelectOptions({ dimensions: ["length", "weight", "count"] }) : (f.options || []));
  return (
    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
      {(CREATE_FIELDS[kind] || []).map((f) => {
        const type = fieldOptions[f.key] ? "select" : f.type;
        return (
          <label key={f.key} className="grid content-start gap-1">
            <span className="form-label">{f.label}{f.required && <span className="text-kn-danger-text"> *</span>}</span>
            {type === "select" ? (
              <KNSelect data-testid={`em-form-${f.key}`} value={values[f.key] ?? ""} searchable={optionsOf(f).length > 12}
                onValueChange={(v) => setValues({ ...values, [f.key]: v })} options={optionsOf(f)} placeholder="Pilih…" />
            ) : type === "checkbox" ? (
              <input data-testid={`em-form-${f.key}`} type="checkbox" checked={Boolean(values[f.key])}
                onChange={(e) => setValues({ ...values, [f.key]: e.target.checked })} className="h-4 w-4" />
            ) : type === "number" ? (
              <DecimalInput data-testid={`em-form-${f.key}`} value={toInputValue(f, values[f.key]) ?? ""} placeholder={f.placeholder || ""}
                onChange={(v) => setValues({ ...values, [f.key]: parseFieldValue(f, v) })} />
            ) : (
              <input data-testid={`em-form-${f.key}`} type="text" className="field"
                value={toInputValue(f, values[f.key]) ?? ""} placeholder={f.placeholder || ""}
                onChange={(e) => setValues({ ...values, [f.key]: parseFieldValue(f, e.target.value) })} />
            )}
            {f.hint && <span className="text-fs-12 text-kn-text-2" data-testid={`em-form-hint-${f.key}`}>{cleanHint(f.hint)}</span>}
          </label>
        );
      })}
    </div>
  );
}

export default function EntityMasterKindPanel({
  kind, entities = [], selectedEntity = "all", fieldOptions = {}, renderForm = null, rowActions = null,
  notice: topNotice = null, onChanged, testId = "em-panel", showRibbon = false, hintOverride = "", headerExtra = null,
  includeInactive = false, bilahAwal = null, selKolom = {}, saringBaris = null, onLepasSaring,
}) {
  const activeList = useMemo(
    () => (entities || []).filter((e) => e.status !== "inactive" && e.status !== "archived"), [entities]);
  const groupMode = !selectedEntity || selectedEntity === "all";
  const entityLabel = groupMode ? "Semua PT" : entityShortById(activeList, selectedEntity);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [busyId, setBusyId] = useState("");
  const [form, setForm] = useState(null);           // { mode: "create"|"edit", id, row, values, global }
  const [formErr, setFormErr] = useState("");
  const [buka, setBuka] = useState(null);           // baris yang rinciannya terbuka

  // Keputusan owner 2026-10-21 — hak tulis per jenis master dihitung SERVER: data.can.{create,update,override,revert}.
  const canOp = (op) => !!data?.can?.[op];
  const manage = data?.manage !== false;

  const loadRows = useCallback(async () => {
    setLoading(true);
    try {
      const res = await axios.get(`${API}/entity-masters/${kind}`, { params: { include_inactive: includeInactive } });
      setData(res.data || null);
      setError("");
    } catch (e) {
      setData(null);
      setError(errText(e, "Gagal memuat baris master."));
    } finally { setLoading(false); }
  }, [kind, includeInactive]);
  useEffect(() => { loadRows(); }, [loadRows, selectedEntity]);

  const flash = (msg) => { setNotice(msg); setBuka(null); setTimeout(() => setNotice(""), 6000); };
  const changed = async () => { await loadRows(); onChanged?.(); };

  const rows = useMemo(() => {
    const all = data?.rows || [];
    const q = search.trim().toLowerCase();
    return all.filter((r) => (!saringBaris || saringBaris(r)) && (!q || JSON.stringify(r).toLowerCase().includes(q)));
  }, [data, search, saringBaris]);
  const columns = COLUMNS[kind] || [{ key: data?.name_field || "name", label: "Nama" }];
  const fields = CREATE_FIELDS[kind] || [];
  const nameOf = (row) => row.name || row.label || row.code || row.doc_type || row.document_type || "ini";

  async function doOverride(row) {
    // G5-26 — dulu satu klik langsung POST salinan.
    if (!(await askConfirm({
      title: `Buat salinan khusus ${entityLabel}?`,
      message: `Baris “${nameOf(row)}” milik semua PT disalin menjadi milik ${entityLabel}. `
        + `Sesudah itu perubahan baris semua PT tidak lagi berlaku untuk ${entityLabel} sampai salinannya dilepas.`,
      confirmLabel: "Buat salinan",
    }))) return;
    setBusyId(row.id); setError("");
    try {
      await axios.post(`${API}/entity-masters/${kind}/${row.id}/override`);
      flash(`Salinan khusus ${entityLabel} dibuat — sekarang bisa diubah tanpa memengaruhi PT lain.`);
      await changed();
    } catch (e) { setError(errText(e, "Gagal membuat salinan khusus PT.")); } finally { setBusyId(""); }
  }

  async function doRevert(row) {
    if (!(await askConfirm({
      title: "Ikuti baris semua PT?",
      message: `Salinan khusus “${nameOf(row)}” dilepas; PT ini kembali memakai baris semua PT.`,
      confirmLabel: "Ikuti semua PT",
    }))) return;
    setBusyId(row.id); setError("");
    try {
      const res = await axios.delete(`${API}/entity-masters/${kind}/${row.id}`);
      flash(res.data?.fell_back_to_global
        ? "Salinan dilepas; nilainya kembali mengikuti baris semua PT."
        : "Salinan dilepas. Tidak ada baris semua PT untuk hal ini, jadi nilainya kini tidak diatur.");
      await changed();
    } catch (e) { setError(errText(e, "Gagal melepas salinan khusus.")); } finally { setBusyId(""); }
  }

  const openCreate = () => { setFormErr(""); setForm({ mode: "create", values: defaultsFor(kind), global: false }); };
  const openEdit = (row) => { setFormErr(""); setForm({ mode: "edit", id: row.id, row, values: { ...row } }); };
  const usang = useSimpanUsang(form?.row, { kunci: form?.id || "", berurut: BERURUT,
    terapkan: (p) => setForm((f) => (f ? { ...f, values: { ...f.values, ...p } } : f)) });
  const setValues = (values) => setForm((f) => ({ ...f, values }));
  const missing = fields.filter((f) => f.required && !String(form?.values?.[f.key] ?? "").trim());

  async function saveForm() {
    if (!form) return;
    if (missing.length) { setFormErr(`Lengkapi dulu: ${missing.map((m) => m.label).join(", ")}.`); return; }
    if (form.mode === "create" && form.global && !groupMode && !(await askConfirm({
      title: "Simpan untuk semua PT?",
      message: `Baris ini akan berlaku untuk SEMUA PT, bukan hanya ${entityLabel}.`,
      confirmLabel: "Simpan untuk semua PT", danger: true,
    }))) return;
    const ubah = form.mode === "edit" ? usang.susun(form.values) : null;
    if (ubah && !ubah.ada) { setFormErr(BELUM_BERUBAH); return; }
    setBusyId("form"); setFormErr("");
    try {
      if (ubah) {
        await axios.patch(`${API}/entity-masters/${kind}/${form.id}`, { data: ubah.isi, dilihat: ubah.dilihat });
        flash("Perubahan tersimpan.");
      } else {
        const body = { ...form.values };
        if (form.global || groupMode) body.entity_id = "all";
        await axios.post(`${API}/entity-masters/${kind}`, body);
        flash(form.global || groupMode ? "Baris baru dibuat untuk semua PT."
          : `Baris baru dibuat khusus ${entityLabel}.`);
      }
      setForm(null);
      await changed();
    } catch (e) { if (!usang.tangkap(e)) setFormErr(errText(e, "Gagal menyimpan baris master.")); } finally { setBusyId(""); }
  }

  const asal = (r) => (r.entity_scope === "global" ? "Semua PT" : r.source_label || r.owner_label || entityLabel);
  const lencanaAsal = (r) => (
    <span title={r.is_overridden ? `${entityLabel} memakai baris khususnya sendiri` : undefined}>
      <span data-testid={`em-source-${r.id}`} className={r.entity_scope === "global" ? "badge-muted" : "badge-purple"}>{asal(r)}</span>
      {r.is_overridden && (
        <span data-testid={`em-overridden-${r.id}`} className="badge-orange ml-1">tidak dipakai {entityLabel}</span>
      )}
    </span>
  );
  const judulHp = columns[0]?.key === "code" && columns[1] ? 1 : 0;   // di HP yang dibaca lebih dulu namanya, bukan kodenya
  const tableCols = [
    ...columns.map((c, i) => ({
      key: c.key, header: c.label, align: c.align, mobile: i === judulHp ? "title" : i < 2 ? "subtitle" : undefined, priority: i,
      wrap: !!(c.list || c.wrap), render: (r) => (selKolom[c.key] ? selKolom[c.key](r) : cellText(c, r, formatCurrency)),
    })),
    { key: "_source", header: "Milik", mobile: "badge", render: lencanaAsal },
  ];
  // Aksi satu baris. `di` = akhiran testid tombol yang sama di jendela rincian.
  const tombol = (r, kecil, di = "") => {
    const isGlobal = r.entity_scope === "global";
    return (
      <>
        {manage && canOp("override") && isGlobal && !groupMode && !r.is_overridden && (
          <Button kecil={kecil} icon={Copy} testId={`em-override-${r.id}${di}`} disabled={busyId === r.id}
            title={`Salin baris ini menjadi milik ${entityLabel}`} onClick={() => doOverride(r)}>
            {kecil ? "Buat khusus" : `Buat khusus ${entityLabel}`}
          </Button>
        )}
        {manage && canOp("revert") && !isGlobal && (
          <Button kecil={kecil} icon={RotateCcw} testId={`em-revert-${r.id}${di}`} disabled={busyId === r.id}
            title="Lepas salinan, kembali mengikuti baris semua PT" onClick={() => doRevert(r)}>Ikuti semua PT</Button>
        )}
        {manage && canOp("update") && r.can_edit_here && (
          <Button jenis={kecil ? "biasa" : "utama"} kecil={kecil} icon={Pencil} testId={`em-edit-${r.id}${di}`}
            onClick={() => { setBuka(null); openEdit(r); }}>Ubah</Button>
        )}
      </>
    );
  };
  const actions = (r) => (
    <span className="inline-flex flex-wrap justify-end gap-1.5 md:flex-nowrap">{rowActions ? rowActions(r) : null}{tombol(r, true)}</span>
  );

  const hint = hintOverride || cleanHint(data?.hint);
  const ringkas = data?.summary && !loading ? [`${rows.length} baris`,
    data.summary.entity > 0 ? `${data.summary.entity} khusus PT` : ""].filter(Boolean).join(" · ") : "";
  return (
    <div className="grid gap-2" data-testid={testId}>
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="em-notice" />
      <ErrorNotice message={error} onRetry={loadRows} onDismiss={() => setError("")} testId="em-error" />
      <ListToolbar testId="em-bilah" count={ringkas}
        actions={(
          <>
            <IconButton icon={RefreshCw} label="Muat ulang" testId="em-refresh-rows" onClick={loadRows} disabled={loading} />
            {manage && canOp("create") && (
              <Button jenis="utama" icon={Plus} testId="em-toggle-create" onClick={openCreate}>Baris baru</Button>
            )}
          </>
        )}>
        {bilahAwal}
        <SearchInput value={search} onChange={setSearch} placeholder="Cari baris" testId="em-search" />
        {headerExtra}
        <HelpTip testId="em-hint" label={`Tentang ${data?.label || "master ini"}`}
          text={[hint, bantuanLapisan(groupMode, entityLabel)].filter(Boolean).join(" ")} />
      </ListToolbar>
      {showRibbon && <EntityScopeRibbon groupMode={groupMode} entityLabel={entityLabel} />}
      {topNotice}
      <ResponsiveTable testId="em" rows={rows} rowKey="id" columns={tableCols} actions={actions} stickyActions what="baris"
        loading={loading} onRowClick={setBuka} activeKey={buka?.id} rowClassName={(r) => (r.is_overridden ? "opacity-55" : "")}
        filtered={!!search.trim() || !!saringBaris} onReset={() => { setSearch(""); onLepasSaring?.(); }}
        empty={(search.trim() || saringBaris) ? null : <span data-testid="em-empty">Belum ada {data?.label || "master"} untuk {entityLabel}.</span>} />

      <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka ? String(nameOf(buka)) : ""} testId="em-rincian"
        subtitle={data?.label || ""} badges={buka ? lencanaAsal(buka) : null} maxWidth="max-w-xl"
        footer={buka ? <>{rowActions ? rowActions(buka, true) : null}{tombol(buka, false, "-rincian")}</> : null}>
        {buka ? (
          <Rincian isi={(fields.length ? fields : columns).map((f) => {
            const kolom = columns.find((c) => c.key === f.key);
            if (kolom) return [kolom.label, selKolom[f.key] ? selKolom[f.key](buka) : cellText(kolom, buka, formatCurrency)];
            const v = buka[f.key];
            const pilihan = (fieldOptions[f.key] || f.options || []).find((o) => String(o.value) === String(v));
            return [f.label, v === true ? "Ya" : v === false ? "Tidak" : Array.isArray(v) ? v.join(", ") : pilihan?.label ?? v];
          })} />
        ) : null}
      </DetailPopup>

      <FormModal open={!!form} onClose={() => setForm(null)} testId="em-create-form" icon={form?.mode === "edit" ? Pencil : Plus}
        size={renderForm ? "lg" : "md"}
        title={`${form?.mode === "edit" ? "Ubah" : "Baris Baru"} · ${data?.label || "Master"}`}
        subtitle={form?.mode === "edit"
          ? (form?.values?.entity_scope === "global" ? "Berlaku untuk semua PT." : `Khusus ${form?.values?.owner_label || entityLabel}.`)
          : (groupMode || form?.global ? "Berlaku untuk semua PT." : `Khusus ${entityLabel}.`)}
        onSubmit={saveForm} submitLabel={busyId === "form" ? "Menyimpan…" : "Simpan baris"} busy={busyId === "form"}
        submitDisabled={missing.length > 0} error={formErr} usang={usang} submitTestId="em-form-save" cancelTestId="em-form-cancel">
        {form && (renderForm
          ? renderForm({ mode: form.mode, values: form.values, setValues })
          : <MasterFields kind={kind} values={form.values} setValues={setValues} fieldOptions={fieldOptions} />)}
        {form?.mode === "create" && !groupMode && (
          <label data-testid="em-form-global-toggle" className="mt-3 flex min-h-[44px] cursor-pointer items-center gap-2 text-fs-13">
            <input type="checkbox" checked={!!form.global} onChange={(e) => setForm((f) => ({ ...f, global: e.target.checked }))} />
            <span>Berlaku untuk <b>semua PT</b>, bukan hanya {entityLabel}.</span>
          </label>
        )}
      </FormModal>
    </div>
  );
}
