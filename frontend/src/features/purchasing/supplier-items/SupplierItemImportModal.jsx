/**
 * SupplierItemImportModal (FASE E · E-01/E-02) — impor daftar barang pemasok dari CSV/XLSX.
 * Periksa dulu (tidak menulis apa pun, baris yang salah diberi sebab), baru impor. Berkas yang sama diimpor dua kali tidak
 * menggandakan data: barisnya dikenali dari pemasok dan kodenya.
 */
import { useRef, useState } from "react";
import { Download, FileSpreadsheet } from "lucide-react";
import Button from "../../../components/Button";
import KNSelect from "../../../components/KNSelect";
import {
  downloadImportTemplate, importSupplierItems, importSupplierItemsFile,
} from "./supplierItemsApi";
import FormModal from "../../../components/FormModal";
import HasilImpor, { KAIDAH_IMPOR, ringkasImpor } from "../../../components/HasilImpor";
import PageTabs from "../../../components/PageTabs";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatQty, isMasked } from "../../../utils/formatters";
import { Bagian, Isian } from "../daftarBagian";

export default function SupplierItemImportModal({ suppliers, selectedEntity, onClose, onDone }) {
  const [supplierId, setSupplierId] = useState("");
  const [mode, setMode] = useState("file");        // file | paste
  const [csvText, setCsvText] = useState("");
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const fileRef = useRef(null);

  const entityParam = selectedEntity && selectedEntity !== "all" ? selectedEntity : "";

  async function run(dryRun) {
    if (!supplierId) { setErr("Pilih pemasoknya dulu."); return; }
    if (mode === "file" && !file) { setErr("Pilih berkas CSV atau XLSX."); return; }
    if (mode === "paste" && !csvText.trim()) { setErr("Tempel isi CSV dulu."); return; }
    setBusy(true); setErr("");
    try {
      const res = mode === "file"
        ? await importSupplierItemsFile(file, { supplier_id: supplierId, entity_id: entityParam, dry_run: dryRun })
        : await importSupplierItems({ supplier_id: supplierId, entity_id: entityParam, csv_text: csvText, dry_run: dryRun });
      setPreview(res);
      if (!dryRun) onDone?.(res);
    } catch (e) {
      setErr(apiErrorText(e, "Berkas belum bisa diproses."));
    } finally { setBusy(false); }
  }

  const canCommit = Boolean(preview) && (preview?.valid || 0) > 0;

  const ganti = (m) => { setMode(m); setPreview(null); setErr(""); };
  const ringkas = preview && (preview.dry_run
    ? `${preview.total ?? 0} baris: ${ringkasImpor(preview)}`
    : `Selesai: ${preview.created ?? 0} barang baru, ${preview.berubah ?? preview.updated ?? 0} berubah${preview.tidak_berubah ? `, ${preview.tidak_berubah} tidak berubah` : ""}`);

  return (
    <FormModal open onClose={onClose} size="lg" icon={FileSpreadsheet} testId="supplier-item-import-modal" busy={busy}
      error={err} title="Impor barang pemasok"
      footer={(
        <div className="kn-modal-actions">
          <Button disabled={busy} onClick={onClose}>Tutup</Button>
          <Button jenis={canCommit && preview.dry_run ? undefined : "utama"} testId="import-preview-button" onClick={() => run(true)} disabled={busy}>Periksa berkas</Button>
          {canCommit && preview.dry_run && <Button jenis="utama" testId="import-commit-button" onClick={() => run(false)} sibuk={busy}>Impor {preview.valid} baris</Button>}
        </div>
      )}>
      <div className="grid gap-4">
        <Isian label="Pemasok *"><KNSelect data-testid="import-supplier" className="field" value={supplierId} onValueChange={(v) => { setSupplierId(v); setPreview(null); }}
          placeholder="Pilih pemasok" options={suppliers.map((s) => ({ value: s.id, label: s.name }))} /></Isian>
        <PageTabs testId="import-mode" value={mode} onChange={ganti} ariaLabel="Cara impor" tabs={[{ key: "file", label: "Unggah berkas" }, { key: "paste", label: "Tempel isi CSV" }]} />
        {mode === "file" ? (
          <Isian label="Berkas CSV atau XLSX *"><input ref={fileRef} type="file" accept=".csv,.xlsx" data-testid="import-file-input" className="field"
            onChange={(e) => { setFile(e.target.files?.[0] || null); setPreview(null); }} /></Isian>
        ) : (
          <Isian label="Isi CSV *"><textarea data-testid="import-csv-text" className="field font-mono" rows="6" value={csvText} onChange={(e) => { setCsvText(e.target.value); setPreview(null); }}
            placeholder={"supplier_sku,supplier_item_name,sku,supplier_uom,conv_factor,last_price\nTX-COT-30S,Cotton Combed 30s,BNG-KTN-001,cone,1.89,94500"} /></Isian>
        )}
        <div className="flex flex-wrap items-center gap-3 text-fs-12 text-kn-text-2">
          <Button icon={Download} testId="import-download-template" onClick={() => downloadImportTemplate().catch((e) => setErr(apiErrorText(e, "Contoh berkas belum bisa diunduh.")))}>Unduh contoh berkas</Button>
          <span className="min-w-0 flex-1 basis-60">Nama kolomnya ada di contoh. Yang wajib: supplier_sku, dan sku untuk barang baru. <span data-testid="import-kaidah">{KAIDAH_IMPOR}</span></span>
        </div>

        {preview && (
          <div className="grid gap-4" data-testid="import-preview">
            <p className={`notice-bar ${preview.dry_run ? "info" : "success"}`}><span data-testid="import-effect">{ringkas}</span></p>
            {(preview.errors || []).length > 0 && (
              <Bagian judul={`${preview.invalid ?? preview.errors.length} baris tidak ikut`}>
                <ul className="max-h-48 divide-y divide-kn-row overflow-y-auto text-fs-14">
                  {preview.errors.map((e, i) => (
                    <li key={i} data-testid={`import-error-${i}`} className="py-1.5">Baris {e.row}{e.supplier_sku ? `, ${e.supplier_sku}` : ""}: <span className="text-kn-warning-text">{e.error}</span></li>
                  ))}
                </ul>
              </Bagian>
            )}
            <HasilImpor data={preview} testId="import-ubah" />
            {(preview.preview || []).length > 0 && (
              <Bagian judul="Yang diimpor">
                <div className="max-h-72 overflow-y-auto">
                  <ResponsiveTable testId="import" what="baris" rows={preview.preview.map((r, i) => ({ ...r, id: i }))} rowTestId={(r) => `import-row-${r.id}`}
                    columns={[
                      { key: "supplier_sku", header: "Kode pemasok", mobile: "title", render: (r) => <b>{r.supplier_sku}</b> },
                      { key: "product_name", header: "Barang kita", mobile: "subtitle", lebar: 200, render: (r) => r.product_name || r.sku },
                      { key: "conv", header: "Isi satuan", render: (r) => `1 ${r.supplier_uom} = ${formatQty(r.conv_factor)} ${r.base_unit}` },
                      { key: "last_price", header: "Harga", align: "right", mobile: "amount", render: (r) => (isMasked(r.last_price) || Number(r.last_price) ? formatCurrency(r.last_price) : "—") },
                      { key: "action", header: "Hasil", mobile: "badge", render: (r) => <StatusBadge tone={r.action === "create" ? "success" : "info"} label={r.action === "create" ? "Baru" : (r.berubah || []).length ? "Berubah" : "Tidak berubah"} /> },
                    ]} />
                </div>
              </Bagian>
            )}
          </div>
        )}
      </div>
    </FormModal>
  );
}
