/**
 * FASE G-8 — ReconFormatsPanel: kelola TEMPLATE pembacaan rekening koran.
 *
 * Tujuannya menghapus ketergantungan pada developer: kalau bank mengubah susunan
 * kolom (atau Anda memakai bank lain), template baru bisa dibuat sendiri di sini —
 * pemetaan kolom, format tanggal, gaya desimal, dan penanda arah dana.
 *
 * G7-L6 — tabel baku; jenis berkas, angka, dan tanggal ditulis namanya (dulu kode "auto", "dd/mm/yyyy"); klik baris membuka.
 *
 * Fase 4 · R2 (L-03) — pop-up template `.modal-card` buatan sendiri → `FormModal` baku (kaki Simpan menempel, layar
 * penuh di HP). "Nonaktifkan" template kini dikonfirmasi dulu (`askConfirm`). Testid tetap.
 */
import { useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import { KNSelect } from "../../../components/KNSelect";
import FormModal from "../../../components/FormModal";
import { HelpTip } from "../../../components/ListPageParts";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import useListSearch from "../../../hooks/useListSearch";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";

const KIND_OPTS = [
  { value: "csv", label: "CSV" },
  { value: "mt940", label: "MT940" },
  { value: "ofx", label: "OFX" },
];
const DEC_OPTS = [
  { value: "auto", label: "Kenali otomatis" },
  { value: "id", label: "Indonesia: 1.234.567,89" },
  { value: "en", label: "Inggris: 1,234,567.89" },
];
const DATE_OPTS = [
  { value: "auto", label: "Kenali otomatis" },
  { value: "dd/mm/yyyy", label: "31/07/2026" },
  { value: "dd-mm-yyyy", label: "31-07-2026" },
  { value: "yyyy-mm-dd", label: "2026-07-31" },
  { value: "yyyymmdd", label: "20260731" },
  { value: "yymmdd", label: "260731" },
];
const COLS = [
  ["date", "Kolom tanggal"],
  ["description", "Kolom keterangan"],
  ["ref", "Kolom nomor referensi"],
  ["amount", "Kolom nominal (satu kolom)"],
  ["direction", "Kolom penanda arah (DB/CR)"],
  ["amount_in", "Kolom nominal masuk (kredit)"],
  ["amount_out", "Kolom nominal keluar (debet)"],
  ["balance", "Kolom saldo"],
  ["external_id", "Kolom nomor unik dari bank"],
];

const EMPTY = {
  name: "", bank_code: "custom", file_kind: "csv", delimiter: ",", has_header: true,
  skip_rows: 0, decimal_style: "auto", date_format: "auto",
  columns: {}, in_markers: ["cr", "kredit"], out_markers: ["db", "debet"], note: "",
};

const nama = (opsi, v) => opsi.find((o) => o.value === v)?.label || v || "Belum diatur";
const namaBank = (f) => (f.bank_code === "custom" ? "Bank lain" : String(f.bank_code || "").toUpperCase());

export default function ReconFormatsPanel({ formats, onReload, onNotify }) {
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState("");
  // INV-UI-03 — modal WAJIB menampilkan penolakannya sendiri: bilah error layar
  // induk berada di belakang lapisan modal ini, jadi tak terlihat pengguna.
  const [mErr, setMErr] = useState("");

  const set = (k, v) => setDraft((d) => ({ ...d, [k]: v }));
  const setCol = (k, v) => setDraft((d) => ({ ...d, columns: { ...(d.columns || {}), [k]: v } }));

  async function save() {
    setBusy("save");
    try {
      const body = {
        ...draft,
        skip_rows: Number(draft.skip_rows) || 0,
        in_markers: typeof draft.in_markers === "string"
          ? draft.in_markers.split(",").map((s) => s.trim()).filter(Boolean) : draft.in_markers,
        out_markers: typeof draft.out_markers === "string"
          ? draft.out_markers.split(",").map((s) => s.trim()).filter(Boolean) : draft.out_markers,
      };
      const r = await axios.post(`${API}/bank-reconciliation/formats`, body);
      // Menyimpan template BAWAAN menghasilkan SALINAN milik entitas (preset dipakai
      // bersama semua PT), jadi nama yang dikonfirmasi diambil dari jawaban server.
      onNotify(`Cara baca “${r.data?.name || draft.name}” tersimpan.`);
      setDraft(null);
      await onReload();
    } catch (e) { setMErr(apiErrorText(e)); } finally { setBusy(""); }
  }

  async function remove(f) {
    if (!(await askConfirm({
      title: `Nonaktifkan “${f.name}”?`,
      message: "Tidak ditawarkan lagi saat mengunggah berkas bank. Mutasi yang sudah masuk tidak berubah.",
      confirmLabel: "Nonaktifkan",
      danger: true,
    }))) return;
    setBusy(f.id);
    try {
      await axios.delete(`${API}/bank-reconciliation/formats/${f.id}`);
      setDraft(null);
      onNotify(`Cara baca “${f.name}” dinonaktifkan.`);
      await onReload();
    } catch (e) { setMErr(apiErrorText(e)); } finally { setBusy(""); }
  }

  const srch = useListSearch(formats || [], ["name", "bank_code", "note"], { testId: "recon-formats" });
  const buka = (f) => { setMErr(""); setDraft(f ? { ...f } : { ...EMPTY }); };
  const kolom = [
    { key: "name", header: "Nama", mobile: "title", render: (f) => <span className="font-semibold">{f.name}</span> },
    { key: "bank_code", header: "Bank", mobile: "subtitle", render: namaBank },
    { key: "file_kind", header: "Jenis berkas", mobile: "field", render: (f) => nama(KIND_OPTS, f.file_kind) },
    { key: "decimal_style", header: "Cara menulis angka", mobile: "field", render: (f) => nama(DEC_OPTS, f.decimal_style) },
    { key: "date_format", header: "Contoh tanggal", mobile: "field", render: (f) => nama(DATE_OPTS, f.date_format) },
    { key: "builtin", header: "Asal", mobile: "badge", render: (f) => <StatusBadge tone={f.builtin ? "neutral" : "info"} label={f.builtin ? "Bawaan" : "Buatan sendiri"} /> },
  ];
  return (
    <div data-testid="recon-formats-panel">
      <ListToolbar testId="recon-formats-bilah" count={formats ? `${srch.shown.length} cara baca` : ""}
        actions={<Button jenis="utama" icon={Plus} testId="recon-format-new" onClick={() => buka(null)}>Tambah cara baca</Button>}>
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari nama atau bank" testId="recon-formats-search" />
        <HelpTip testId="recon-formats-help" label="Tentang cara baca berkas bank"
          text="Menentukan kolom mana di berkas bank yang berisi tanggal, nilai, dan arah uang. Yang bawaan bisa dijadikan contoh: buka, ubah kolomnya, lalu simpan sebagai salinan Anda." />
      </ListToolbar>
      <ResponsiveTable testId="recon-formats-table" rows={srch.pageRows} columns={kolom} loading={!formats} what="cara baca"
        rowTestId={(f) => `recon-format-${f.id}`} onRowClick={buka} activeKey={draft?.id} footer={srch.pager}
        actions={(f) => (
          <>
            <Button kecil icon={Pencil} testId={`recon-format-edit-${f.id}`} onClick={() => buka(f)}>{f.builtin ? "Salin" : "Ubah"}</Button>
            {!f.builtin && <Button jenis="teks" kecil icon={Trash2} testId={`recon-format-delete-${f.id}`} disabled={busy === f.id} onClick={() => remove(f)}>Nonaktifkan</Button>}
          </>
        )}
        filtered={!!srch.q.trim()} onReset={() => srch.setQ("")} empty={srch.q.trim() ? null : "Belum ada cara baca. Tambahkan satu supaya berkas bank bisa diunggah."} />

      {draft && (
        <FormModal open onClose={() => setDraft(null)} size="lg" testId="recon-format-modal" busy={busy === "save"} error={mErr}
          title={draft.id ? (draft.builtin ? `Salin “${draft.name}”` : `Ubah “${draft.name}”`) : "Tambah cara baca berkas bank"}
          subtitle={draft.note || "Kolom ditulis dengan nama judulnya (mis. Keterangan), atau nomornya mulai dari 0 bila berkas tanpa judul."}
          onSubmit={save} submitLabel={draft.builtin ? "Simpan sebagai salinan" : "Simpan"} submitTestId="recon-format-save" submitDisabled={!draft.name?.trim()}>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="md:col-span-2">
              <span className="form-label mb-1 block">Nama</span>
              <input data-testid="recon-format-name" className="field"
                value={draft.name} onChange={(e) => set("name", e.target.value)}
                placeholder="mis. BCA Giro" />
            </div>
            <div>
              <span className="form-label mb-1 block">Bank</span>
              <input data-testid="recon-format-bank" className="field"
                value={draft.bank_code} onChange={(e) => set("bank_code", e.target.value)} />
            </div>
            <div>
              <span className="form-label mb-1 block">Jenis berkas</span>
              <KNSelect data-testid="recon-format-kind" value={draft.file_kind}
                onValueChange={(v) => set("file_kind", v)} options={KIND_OPTS} />
            </div>
            <div>
              <span className="form-label mb-1 block">Cara menulis angka</span>
              <KNSelect data-testid="recon-format-decimal" value={draft.decimal_style}
                onValueChange={(v) => set("decimal_style", v)} options={DEC_OPTS} />
            </div>
            <div>
              <span className="form-label mb-1 block">Cara menulis tanggal</span>
              <KNSelect data-testid="recon-format-date" value={draft.date_format}
                onValueChange={(v) => set("date_format", v)} options={DATE_OPTS} />
            </div>
            <div>
              <span className="form-label mb-1 block">Pemisah kolom</span>
              <input data-testid="recon-format-delimiter" className="field"
                value={draft.delimiter} onChange={(e) => set("delimiter", e.target.value)}
                placeholder="Contoh: , atau ;" />
            </div>
            <div>
              <span className="form-label mb-1 block">Baris awal yang dilewati</span>
              <input data-testid="recon-format-skip" type="number" min={0} max={20}
                className="field" value={draft.skip_rows}
                onChange={(e) => set("skip_rows", e.target.value)} />
            </div>
            <div className="flex items-end">
              <label className="flex min-h-[40px] items-center gap-2 text-fs-13">
                <input data-testid="recon-format-header" type="checkbox"
                  checked={!!draft.has_header}
                  onChange={(e) => set("has_header", e.target.checked)} />
                Baris pertama berisi judul kolom
              </label>
            </div>
          </div>

          <h4 className="cfg-section-title mt-4">Letak kolom</h4>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2 mt-1">
            {COLS.map(([key, label]) => (
              <div key={key}>
                <span className="form-label mb-1 block">{label}</span>
                <input data-testid={`recon-format-col-${key}`} className="field"
                  value={(draft.columns || {})[key] ?? ""}
                  onChange={(e) => setCol(key, e.target.value)} />
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3">
            <div>
              <span className="form-label mb-1 block">Penanda uang masuk (dipisah koma)</span>
              <input data-testid="recon-format-in" className="field"
                value={Array.isArray(draft.in_markers) ? draft.in_markers.join(", ") : draft.in_markers}
                onChange={(e) => set("in_markers", e.target.value)} />
            </div>
            <div>
              <span className="form-label mb-1 block">Penanda uang keluar (dipisah koma)</span>
              <input data-testid="recon-format-out" className="field"
                value={Array.isArray(draft.out_markers) ? draft.out_markers.join(", ") : draft.out_markers}
                onChange={(e) => set("out_markers", e.target.value)} />
            </div>
          </div>
        </FormModal>
      )}
    </div>
  );
}
