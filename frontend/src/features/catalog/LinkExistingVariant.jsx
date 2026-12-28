import { useState } from "react";
import { Link2 } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import ProductSelect from "../../components/ProductSelect";
import { useKirim } from "../../hooks/useKirim";
import { catalogApi } from "./catalogApi";

/** SKU lama dimasukkan ke artikel ini: hanya pengelompokan katalognya yang pindah. */
export const LinkExistingVariant = ({ template, onClose, onSaved }) => {
  const [barang, setBarang] = useState(null); const id = barang?.id || ""; const [options, setOptions] = useState({});
  const { busy, error, kirim } = useKirim();
  const kurang = !id || (template.axes || []).some(a => !options[a.key]);
  return <FormModal open onClose={onClose} busy={busy} error={error} title="Tautkan SKU lama" subtitle={template.name} icon={Link2} testId="link-variant" submitTestId="link-variant-save"
    submitLabel={busy ? "Menyimpan…" : "Tautkan SKU"} submitDisabled={kurang} dirty={!!id || undefined}
    onSubmit={() => kirim(() => catalogApi.product(id, { template_id: template.id, variant_options: options, variant_attrs: {} }), () => onSaved(id), "SKU belum tertaut. Coba lagi.")}>
    <div className="space-y-4">
      <ProductSelect triggerTestId="link-variant-product" label="Pilih SKU yang sesuai jenis kain, tahap, dan satuannya" value={id} valueName={barang ? `${barang.sku} · ${barang.name}` : ""} onSelect={setBarang}
        stage={template.stage || ""} params={{ bukan_induk: template.id, tanpa_rnd: true, fabric_type: template.fabric_type || "", base_unit: template.base_unit || "" }} />
      {(template.axes || []).map(a => <label key={a.key} className="field-label">{a.label}<KNSelect data-testid={`link-variant-axis-${a.key}`} className="field mt-1" value={options[a.key] || ""} onValueChange={v => setOptions(p => ({ ...p, [a.key]: v }))} options={a.options.map(o => ({ value: o.code, label: o.label }))} /></label>)}
      <p data-testid="link-variant-warning" className="notice-bar warning !mb-0">Kode, stok, harga, dan dokumennya tetap sama. Pilih atribut yang benar-benar sesuai barangnya: hanya pengelompokan katalog yang pindah. SKU dari spesifikasi R&D tidak bisa dipindahkan di sini.</p>
    </div>
  </FormModal>;
};
