import ResponsiveTable from "../../components/ResponsiveTable";
import { fmtInt, fmtUsd } from "./tanyaFormat";

/** Rincian biaya per fitur / pengguna / model dalam rentang terpilih. */
export function TanyaCostTable({ title, nameLabel, rows, testId }) {
  return (
    <section className="tanya-cost-card section-card" data-testid={testId}>
      <h3 className="tanya-block-title">{title}</h3>
      <ResponsiveTable rows={rows || []} rowKey="key" what="pemakaian" rowTestId={(r) => `${testId}-row-${r.key}`} empty="Belum ada pemakaian pada rentang ini."
        columns={[
          { key: "label", header: nameLabel, mobile: "title", lebar: 260 },
          { key: "usd", header: "Biaya", align: "right", mobile: "amount", render: (r) => fmtUsd(r.usd) },
          { key: "share_pct", header: "Porsi", align: "right", render: (r) => (r.share_pct == null ? null : `${r.share_pct.toLocaleString("id-ID")}%`) },
          { key: "calls", header: "Panggilan", align: "right", render: (r) => fmtInt(r.calls) },
          { key: "tokens", header: "Token", align: "right", render: (r) => fmtInt(r.tokens) },
        ]} />
    </section>
  );
}
