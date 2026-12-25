import { useEffect, useState } from "react";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatQty } from "../../utils/formatters";

/** §D — induk = katalog & agregasi: varian + stok tersedia/dipesan + roll (bertag) per varian. */
export default function TemplateFamilySummary({ templateId }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!templateId) return;
    setD(null);
    axios.get(`${API}/product-templates/${templateId}/summary`).then((r) => setD(r.data))
      .catch((e) => setErr(e.response?.data?.detail || "Ringkasan induk tidak bisa dimuat."));
  }, [templateId]);
  if (err) return <ErrorNotice message={err} testId="tpl-family-error" />;
  if (!d) return <EmptyState compact kind="loading" what="ringkasan induk" />;
  const t = d.totals || {};
  return (
    <div className="mt-2" data-testid="tpl-family-summary">
      <p className="mb-2 text-fs-14 text-kn-text-2">
        {[["Varian", t.variants], ["Tersedia", t.available], ["Dipesan", t.reserved], ["Roll", t.rolls]].map(([l, v], i) => (
          <span key={l}>{i ? ", " : ""}{l} <b className="tabular-nums text-kn-text" data-testid={`tpl-family-${l.toLowerCase()}`}>{formatQty(v ?? 0)}</b></span>
        ))}
      </p>
      <ResponsiveTable testId="tpl-variants" rows={d.variants || []} rowTestId={(v) => `tpl-variant-${v.id}`} what="varian"
        empty={<EmptyState title="Belum ada varian" text='Buat varian (warna atau grade) lewat tombol "Buat Varian".' testId="tpl-family-empty" />} columns={[
          { key: "varian", header: "Varian", mobile: "title", render: (v) => v.variant_label || v.name },
          { key: "sku", header: "SKU", mobile: "subtitle" },
          { key: "harga", header: "Harga", align: "right", mobile: "amount", render: (v) => formatCurrency(v.price || 0) },
          { key: "available", header: "Tersedia", align: "right", render: (v) => formatQty(v.available) },
          { key: "reserved", header: "Dipesan", align: "right", render: (v) => formatQty(v.reserved) },
          { key: "rolls", header: "Roll (bertag)", align: "right", render: (v) => `${formatQty(v.rolls)} (${formatQty(v.rolls_tagged)})` },
        ]} />
    </div>
  );
}
