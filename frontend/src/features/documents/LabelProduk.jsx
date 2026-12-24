/**
 * LabelProduk — "Buat label produk" di Pusat Dokumen (dulu tab Cetak PDF & Label): pilih produk, lihat labelnya, cetak.
 * Label dibuat server (`POST /documents/barcode`, izin `document.create`), ukuran 80 x 50 mm. Label roll dicetak dari
 * Operasi Gudang karena menyebut lot dan rollnya.
 */
import { useMemo, useRef, useState } from "react";
import { Barcode, Printer } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { apiErrorText } from "../../utils/apiError";

const UKURAN = "80x50mm";

export default function LabelProduk({ products = [], onClose }) {
  const [produk, setProduk] = useState("");
  const [label, setLabel] = useState(null);
  const [sibuk, setSibuk] = useState(false);
  const [err, setErr] = useState("");
  const bingkai = useRef(null);
  const pilihan = useMemo(() => products.map((p) => ({ value: p.id, label: `${p.sku} ${p.name}` })), [products]);

  const buat = async () => {
    setErr("");
    if (!produk) { setErr("Pilih produk dulu."); return; }
    setSibuk(true);
    try {
      const r = await axios.post(`${API}/documents/barcode`, { target_type: "product", target_id: produk, label_size: UKURAN });
      setLabel({ html: r.data?.label_html || "", kode: products.find((p) => p.id === produk)?.sku || "" });
    } catch (e) { setErr(apiErrorText(e, "Label belum bisa dibuat.")); } finally { setSibuk(false); }
  };
  const cetak = () => { const w = bingkai.current?.contentWindow; w?.focus(); w?.print(); };

  return (
    <FormModal open onClose={onClose} size="sm" icon={Barcode} testId="label-produk" title="Buat label produk"
      subtitle="Ukuran 80 x 50 mm. Label roll dicetak dari Operasi Gudang." busy={sibuk} error={err}
      footer={(
        <div className="flex justify-end gap-2">
          {label && <Button icon={Printer} onClick={cetak} testId="label-produk-cetak">Cetak label</Button>}
          <Button jenis="utama" icon={Barcode} sibuk={sibuk} disabled={!produk} onClick={buat} testId="generate-demo-barcode-button">Buat label</Button>
        </div>
      )}>
      <div className="text-fs-12 font-semibold">Produk
        <KNSelect data-testid="label-product-selector" aria-label="Produk" className="field mt-1" searchable value={produk}
          onValueChange={(v) => { setProduk(v || ""); setLabel(null); }} placeholder="Pilih produk" options={pilihan} />
      </div>
      {label && (
        <div className="mt-3" data-testid="last-barcode-label">
          <p className="mb-1 text-fs-12 text-kn-text-2">Label <span className="font-semibold text-kn-text" data-testid="last-barcode-code">{label.kode}</span></p>
          <iframe ref={bingkai} title={`Label ${label.kode}`} srcDoc={label.html} sandbox="allow-same-origin allow-modals"
            className="h-[210px] w-full rounded-lg border border-kn-divider bg-white" />
        </div>
      )}
    </FormModal>
  );
}
