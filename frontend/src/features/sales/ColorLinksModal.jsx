/** ColorLinksModal — detail keterkaitan satu warna: Warna internal ↔ Versi supplier (dilabeli supplier) ↔ Master produk ↔ Sample R&D. */
import { useEffect, useState } from "react";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import LoadingLine from "../../components/LoadingLine";
import ResponsiveTable from "../../components/ResponsiveTable";
import axios, { API } from "../../services/apiClient";
import { openRnd } from "../rnd/rndDeepLink";
import { formatDate } from "../../utils/formatters";
import { lifecycleMeta, SAMPLE_STATUS_META } from "../rnd/rndMeta";

export default function ColorLinksModal({ colorId, focusSupplierId = "", onClose }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    axios.get(`${API}/color-library/${colorId}/links`).then((r) => setD(r.data))
      .catch((e) => setErr(e.response?.data?.detail || "Gagal memuat keterkaitan warna."));
  }, [colorId]);
  const c = d?.color;
  const goSample = (id, number) => { openRnd({ view: "rnd-samples", sampleId: id, sampleNumber: number }); onClose?.(); };

  return (
    <DetailPopup open onClose={onClose} testId="color-links" title={c ? `${c.code} ${c.name}` : "Keterkaitan warna"}
      subtitle={c ? [c.family, `Hex ${c.hex}`, c.factory_name && `nama di pabrik ${c.factory_name}`].filter(Boolean).join(", ") : ""}>
      <ErrorNotice message={err} testId="color-links-error" />
      {!d ? (err ? null : <LoadingLine testId="color-links-loading" />) : (
        <div className="space-y-5 text-fs-14" data-testid="color-links-panel">
          <div className="h-14 w-full rounded-lg border border-kn-divider" style={{ background: c.hex }} aria-hidden="true" />
          <Bagian judul={`Versi pemasok (${d.supplier_variants.length})`} testId="color-links-suppliers">
            <ResponsiveTable testId="color-links-supplier-tabel" rowKey="supplier_id" activeKey={focusSupplierId || undefined} rows={d.supplier_variants} rowTestId={(v) => `color-links-supplier-${v.supplier_id}`}
              empty="Belum ada. Terisi saat labdip warna ini disetujui." columns={[
                { key: "supplier_name", header: "Pemasok" },
                { key: "warna", header: "Nama dan kode warna", mobile: "subtitle", render: (v) => [v.supplier_color_name, v.supplier_color_code].filter(Boolean).join(", ") || "—" },
                { key: "asal", header: "Asal sample", render: (v) => <button type="button" className="link-button" data-testid={`color-links-sample-${v.supplier_id}`} onClick={() => goSample(v.sample_id, v.sample_number)}>{v.sample_number}</button> },
                { key: "at", header: "Disetujui", render: (v) => formatDate(v.at) || "—" },
                { key: "produk", header: "Produk", wrap: true, render: (v) => v.products.map((p) => p.sku).join(", ") || "—" },
              ]} />
          </Bagian>
          <Bagian judul={`Produk (${d.products.length})`} testId="color-links-products">
            <ResponsiveTable testId="color-links-produk-tabel" rows={d.products} rowTestId={(p) => `color-links-product-${p.id}`} empty="Belum ada produk dengan warna ini." columns={[
              { key: "name", header: "Produk", wrap: true, render: (p) => <>{p.name}<span className="block text-fs-12 font-normal text-kn-text-2">{p.sku}</span></> },
              { key: "template_name", header: "Induk", render: (p) => p.template_name || "—" },
              { key: "spec_number", header: "Dari", render: (p) => p.spec_number || "—" },
              { key: "warna", header: "Warna pemasok", render: (p) => {
                const via = d.supplier_variants.find((v) => v.products.some((x) => x.id === p.id));
                return via ? `${via.supplier_name}, ${via.supplier_color_name}` : "—";
              } },
              { key: "lifecycle", header: "Tahap", mobile: "badge", render: (p) => lifecycleMeta(p.lifecycle).label },
            ]} />
          </Bagian>
          <Bagian judul={`Permintaan sample (${d.samples.length})`} testId="color-links-samples">
            <ResponsiveTable testId="color-links-sample-tabel" rows={d.samples} rowTestId={(x) => `color-links-sample-row-${x.id}`} onRowClick={(x) => goSample(x.id, x.number)} empty="Belum ada permintaan sample." columns={[
              { key: "number", header: "Nomor" },
              { key: "title", header: "Judul", mobile: "subtitle", wrap: true },
              { key: "pemenang", header: "Pemenang", render: (x) => [x.decision?.supplier_name, x.decision?.product_sku].filter(Boolean).join(", ") || "—" },
              { key: "status", header: "Status", mobile: "badge", render: (x) => SAMPLE_STATUS_META[x.status]?.label || "Lainnya" },
            ]} />
          </Bagian>
        </div>
      )}
    </DetailPopup>
  );
}

function Bagian({ judul, children, testId }) {
  return <section data-testid={testId}><h4 className="mb-2 font-semibold">{judul}</h4>{children}</section>;
}
