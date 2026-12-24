/** Rincian satu kebutuhan akun: dipakai kapan, fitur pemakainya, akun bawaan, dan contoh jurnalnya (dulu baris yang dibuka). */
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatCurrency, formatDateTime } from "../../../utils/formatters";
import Rincian from "../../settings/Rincian";

export function MappingDetail({ row }) {
  const contoh = [{ id: "debit", akun: row.example.debit, debit: 100000 }, { id: "credit", akun: row.example.credit, credit: 100000 }];
  return (
    <div className="grid gap-4" data-testid={`glmap-detail-${row.key}`}>
      <Rincian isi={[
        ["Akun yang dipakai", row.account_code ? `${row.account_name || "Akun tanpa nama"} (${row.account_code})` : "Belum dipilih"],
        ["Dipakai saat", row.used_when], ["Fitur pemakai", row.used_by.join(", ")], ["Jenis akun yang boleh", row.allowed_type_labels.join(", ")],
        ["Akun bawaan", row.default || "Tidak ada, dipilih pemilik"],
        row.source === "entity" ? ["Aturan semua PT", row.global_code || "Belum dipilih"] : null,
        row.updated_by ? ["Terakhir diubah", `${row.updated_by}, ${formatDateTime(row.updated_at)}`] : null,
      ]} />
      <section>
        <h4 className="cfg-section-title">Contoh jurnal</h4>
        <ResponsiveTable testId="glmap-contoh" rows={contoh} what="baris jurnal" columns={[
          { key: "akun", header: "Akun", mobile: "title" },
          { key: "debit", header: "Debit", align: "right", mobile: "field", render: (r) => (r.debit ? formatCurrency(r.debit) : "") },
          { key: "credit", header: "Kredit", align: "right", mobile: "field", render: (r) => (r.credit ? formatCurrency(r.credit) : "") },
        ]} />
      </section>
    </div>
  );
}
