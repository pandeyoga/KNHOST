import { useEffect, useState } from "react";
import { Printer } from "lucide-react";
import axios, { API } from "../services/apiClient";
import { apiErrorText } from "../utils/apiError";
import Button from "./Button";
import ErrorNotice from "./ErrorNotice";
import FormModal from "./FormModal";
import KNSelect from "./KNSelect";
import { formatQty } from "../utils/formatters";

/**
 * LabelPrinterModal
 * 
 * Membuat perintah cetak label (ZPL atau ESC/POS) yang bisa disalin atau diunduh sebagai berkas teks.
 * 
 * Props:
 * - product: object dengan id, sku, name
 * - warehouse: gudang yang terpilih lebih dulu (boleh kosong)
 * - onClose: callback untuk close modal
 */
export default function LabelPrinterModal({ product, warehouse = null, onClose }) {
  const [format, setFormat] = useState("zpl");
  const [qty, setQty] = useState(1);
  const [loading, setLoading] = useState(false);
  const [labelData, setLabelData] = useState(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  // PG-766 — nama gudang di label dipilih di sini (dulu selalu kosong); kosong = labelnya tanpa lokasi
  const [gudang, setGudang] = useState([]);
  const [gudangId, setGudangId] = useState(warehouse?.id || "");
  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/warehouses`).then((r) => { if (hidup) setGudang(Array.isArray(r.data) ? r.data : r.data?.items || []); }).catch(() => {});
    return () => { hidup = false; };
  }, []);

  const handleGenerate = async () => {
    setLoading(true);
    setError("");
    setLabelData(null);
    setCopied(false);

    try {
      const payload = {
        product_id: product.id,
        warehouse_id: gudangId,
        format: format,
        qty: parseInt(qty, 10),
        barcode_value: ""
      };

      const response = await axios.post(`${API}/labels/generate`, payload);
      setLabelData(response.data);
    } catch (err) {
      setError(apiErrorText(err, "Label gagal dibuat."));
    } finally {
      setLoading(false);
    }
  };

  const handleCopy = () => {
    if (!labelData?.content) return;
    
    navigator.clipboard.writeText(labelData.content).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }).catch(() => {
      setError("Isi label gagal disalin.");
    });
  };

  const handleDownload = () => {
    if (!labelData?.content) return;

    const blob = new Blob([labelData.content], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `label_${product.sku}_${format}_${Date.now()}.txt`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  return (
    <FormModal open onClose={onClose} testId="label-printer-modal" icon={Printer} dirty={false} title="Cetak label barcode"
      subtitle={`${product.sku}, ${product.name}`}
      footer={(
        <div className="kn-modal-actions">
          <Button onClick={onClose} testId="label-printer-modal-cancel">Tutup</Button>
          <Button jenis="utama" sibuk={loading} onClick={handleGenerate} testId="generate-button">Buat label</Button>
        </div>
      )}>
      <div className="space-y-4 text-fs-13">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="block"><span className="field-label">Jenis printer</span>
            <KNSelect data-testid="format-select" value={format} onValueChange={setFormat} className="field w-full"
              options={[{ value: "zpl", label: "Zebra (ZPL)" }, { value: "escpos", label: "Printer thermal (ESC/POS)" }]} /></label>
          <label className="block"><span className="field-label">Jumlah label</span>
            <input data-testid="qty-input" type="number" min="1" max="100" value={qty} onChange={(e) => setQty(e.target.value)} className="field w-full tabular-nums" /></label>
          {gudang.length > 0 && <label className="block sm:col-span-2"><span className="field-label">Gudang di label (boleh kosong)</span>
            <KNSelect data-testid="label-gudang" value={gudangId} onValueChange={setGudangId} className="field w-full"
              options={[{ value: "", label: "Tanpa nama gudang" }, ...gudang.map((g) => ({ value: g.id, label: [g.name, g.code].filter(Boolean).join(", ") }))]} /></label>}
        </div>
        <p className="text-fs-12 text-kn-text-2">Harga dan nama di label mengikuti PT yang sedang dipilih di kepala aplikasi.</p>
        <ErrorNotice message={error} testId="error-message" />
        {labelData && (
          <div data-testid="label-result" className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-kn-text-2">{formatQty(labelData.meta.qty)} label {labelData.meta.sku}, ukuran {labelData.meta.label_size}, barcode {labelData.meta.barcode_type}</span>
              <span className="flex gap-2">
                <Button kecil testId="copy-button" onClick={handleCopy}>{copied ? "Tersalin" : "Salin"}</Button>
                <Button kecil testId="download-button" onClick={handleDownload}>Unduh .txt</Button>
              </span>
            </div>
            <pre data-testid="label-command-content" className="overflow-x-auto whitespace-pre-wrap rounded-md bg-kn-neutral-soft p-3 font-mono text-fs-12">{labelData.content}</pre>
          </div>
        )}
      </div>
    </FormModal>
  );
}
