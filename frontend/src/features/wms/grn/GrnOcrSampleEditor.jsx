import { useEffect, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import { errText, sampleApi } from "./grnApi";
import KNSelect from "../../../components/KNSelect";
import KNDatePicker from "../../../components/KNDatePicker";
import DecimalInput from "../../../components/DecimalInput";
import useUomConversions from "../../../hooks/useUomConversions";
import { uomSelectOptions } from "../../../utils/uomCatalog";

// Fase 3 · P5 (INV-UOM-02) — daftar satuan dulu diketik di kode ("yard/meter/kg/pcs"): satuan yang ditambah pemilik di
// Master Data → UOM tidak pernah muncul. Kini dari katalog bersama (`uomSelectOptions`), satuan yang sudah tersimpan
// di baris sample tetap ikut (`extra`).
const blank = () => ({ description: "", qty: "", unit: "yard", rolls: "", po_ref: "", is_non_stock: false });

/** Ubah kunci jawaban sample: nomor & tanggal SJ + baris (qty, satuan, roll, PO).
 *  Fase 4 · R3 (L-03) — lapisan buatan sendiri → FormModal (layar penuh di HP, Esc berlapis, galat di kaki pop-up).
 *  Testid `ocr-sample-editor`, `ocr-sample-editor-close`, `ocr-sample-save` tetap. */
/** Foto halaman pertama surat jalan, supaya jawaban diisi sambil melihat aslinya. */
function Foto({ id }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    let obj = "";
    sampleApi.fileBlob(id, 1).then((b) => { obj = URL.createObjectURL(b); setUrl(obj); }).catch(() => {});
    return () => { if (obj) URL.revokeObjectURL(obj); };
  }, [id]);
  if (!url) return null;
  return (
    <a href={url} target="_blank" rel="noreferrer" className="block" data-testid="ocr-sample-foto" title="Buka foto ukuran penuh">
      <img src={url} alt="Foto surat jalan" className="max-h-56 w-full rounded-lg object-contain" /></a>
  );
}

export default function GrnOcrSampleEditor({ sample, onClose, onSaved }) {
  const a = sample.answer || {};
  const [label, setLabel] = useState(sample.label || "");
  const [dn, setDn] = useState(a.dn_number || "");
  const [date, setDate] = useState(a.dn_date || "");
  const [lines, setLines] = useState((a.lines || []).map((l) => ({ ...blank(), ...l, qty: l.qty ?? "", rolls: l.rolls ?? "", po_ref: l.po_ref || "" })));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useUomConversions();          // memuat & membagikan katalog satuan ke penyimpan modul
  const unitOptions = uomSelectOptions({ extra: ["yard", ...lines.map((l) => l.unit)] });
  const set = (i, k, v) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, [k]: v } : l)));
  const save = async () => {
    setBusy(true); setErr("");
    try { onSaved(await sampleApi.patch(sample.id, { label, answer: { dn_number: dn, dn_date: date, supplier_name: a.supplier_name, lines } })); } catch (e) { setErr(errText(e)); } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="lg" title="Apa yang benar tertulis di surat jalan ini?"
      subtitle="Jawaban ini dibandingkan dengan hasil baca saat diuji" testId="ocr-sample-editor" onSubmit={save} busy={busy} error={err}
      submitLabel="Simpan jawaban" submitTestId="ocr-sample-save">
      <div className="grid gap-3 text-fs-13">
        <Foto id={sample.id} />
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <label className="grid gap-1 sm:col-span-3"><span className="form-label">Nama contoh</span><input data-testid="ocr-sample-label" className="field" value={label} onChange={(e) => setLabel(e.target.value)} /></label>
          <label className="grid gap-1 sm:col-span-2"><span className="form-label">Nomor surat jalan</span><input data-testid="ocr-sample-dn" className="field" value={dn} onChange={(e) => setDn(e.target.value)} /></label>
          <div className="grid gap-1"><span className="form-label">Tanggal surat jalan</span><KNDatePicker data-testid="ocr-sample-date" value={date || ""} onChange={setDate} placeholder="Kosong bila tidak jelas" /></div>
        </div>
        <div className="grid gap-2" data-testid="ocr-sample-lines">
          <div className="hidden grid-cols-[minmax(0,1fr)_90px_110px_70px_150px_70px_36px] gap-2 sm:grid"><span className="form-label">Barang</span><span className="form-label">Jumlah</span><span className="form-label">Satuan</span><span className="form-label">Roll</span><span className="form-label">Nomor PO</span><span className="form-label">Bukan stok</span><span /></div>
          {lines.map((l, i) => (
            <div key={i} data-testid={`ocr-sample-line-${i}`} className="cfg-ed-level grid grid-cols-2 gap-2 sm:grid-cols-[minmax(0,1fr)_90px_110px_70px_150px_70px_36px] sm:items-center sm:border-0 sm:p-0">
              <input className="field col-span-2 sm:col-span-1" placeholder="Barang" aria-label={`Barang baris ${i + 1}`} value={l.description} onChange={(e) => set(i, "description", e.target.value)} />
              <DecimalInput data-testid={`ocr-sample-line-qty-${i}`} placeholder="Jumlah" aria-label={`Jumlah baris ${i + 1}`} className="field" value={l.qty} onChange={(v) => set(i, "qty", v)} />
              <KNSelect data-testid={`ocr-sample-line-unit-${i}`} className="field" value={l.unit} onValueChange={(v) => set(i, "unit", v)} aria-label="Satuan"
                options={unitOptions} />
              <input type="number" inputMode="numeric" placeholder="Roll" aria-label={`Roll baris ${i + 1}`} className="field" value={l.rolls} onChange={(e) => set(i, "rolls", e.target.value)} />
              <input className="field" value={l.po_ref} placeholder="Nomor PO" aria-label={`Nomor PO baris ${i + 1}`} onChange={(e) => set(i, "po_ref", e.target.value)} />
              <label className="flex min-h-[32px] items-center gap-2 sm:justify-center"><input type="checkbox" checked={l.is_non_stock} onChange={(e) => set(i, "is_non_stock", e.target.checked)} /><span className="sm:hidden">Bukan stok</span></label>
              <IconButton kecil icon={Trash2} label={`Hapus baris ${i + 1}`} testId={`ocr-sample-line-remove-${i}`} onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))} />
            </div>
          ))}
        </div>
        <div><Button kecil icon={Plus} testId="ocr-sample-line-add" onClick={() => setLines((ls) => [...ls, blank()])}>Tambah baris</Button></div>
        <p className="text-fs-12 text-kn-text-2">Isi nomor PO hanya bila tertulis di baris itu. Isian yang kosong tidak dinilai.</p>
      </div>
    </FormModal>
  );
}
