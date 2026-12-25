import { useState } from "react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import { lotApi } from "./lotApi";
import { apiErrorText } from "../../../utils/apiError";

/** LN-014 — telusuri lot lewat nomor lot internal, lot pemasok, dye lot, atau alias; isi jendela "Telusuri lot". */
export default function LotIdentityTrace({ onOpen }) {
  const [code, setCode] = useState("");
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const run = async () => {
    setErr("");
    try { setData(await lotApi.identityTrace(code)); } catch (e) { setErr(apiErrorText(e, "Lot belum bisa ditelusuri.")); setData(null); }
  };
  return (
    <div className="grid gap-3" data-testid="lot-identity-trace">
      <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); run(); }}>
        <SearchInput testId="lot-trace-input" value={code} onChange={setCode} placeholder="Lot internal, lot pemasok, atau alias" />
        <Button jenis="utama" type="submit" testId="lot-trace-submit" disabled={!code.trim()}>Telusuri</Button>
      </form>
      <ErrorNotice message={err} testId="lot-trace-error" />
      {data && (
        <ResponsiveTable testId="lot-trace" rows={data.rows} rowKey="lot_id" empty={`Tidak ada lot dengan nomor ${data.code}.`} onRowClick={(r) => onOpen(r.lot_id)}
          footer={data.note ? <p className="mt-2 text-fs-13 text-kn-text-2">{data.note}</p> : null}
          columns={[
            { key: "lot_number", header: "Lot internal", mobile: "subtitle", render: (r) => <b className="whitespace-nowrap">{r.lot_number}</b> },
            { key: "product_name", header: "Barang", mobile: "title", lebar: 180 },
            { key: "supplier_lot", header: "Lot pemasok", render: (r) => <span title={r.supplier_name}>{r.supplier_lot || "Belum diisi"}</span> },
            { key: "dye_lot", header: "Dye lot, alias", render: (r) => [r.dye_lot, r.internal_alias].filter(Boolean).join(", ") || "Belum diisi" },
            { key: "matched_on", header: "Cocok di", render: (r) => r.matched_on.join(", ") },
            { key: "origin", header: "Asal", lebar: 170, render: (r) => [r.origin.po_number || r.origin.ref_number, r.origin.supplier_dn_numbers.length ? `surat jalan ${r.origin.supplier_dn_numbers.join(", ")}` : ""].filter(Boolean).join(", ") || "Belum tercatat" },
            { key: "roll_count", header: "Roll", align: "right", mobile: "amount", render: (r) => <span title={r.return_rolls.length ? `Retur: ${r.return_rolls.map((x) => x.roll_no).join(", ")}` : undefined}>{r.roll_count}{r.return_rolls.length ? `, ${r.return_rolls.length} retur` : ""}</span> },
          ]} />
      )}
    </div>
  );
}
