/** Temuan lama #12 — roll stok awal yang belum punya harga pokok: satu baris pengingat, isiannya di jendela.
 *  ADAPTASI (B-5) — daftar server juga memuat roll Barang Masuk Manual (`acquired_via = manual_receipt`, HPP master
 *  kosong); asal tiap roll ditulis di barisnya. */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import MoneyInput from "../../../components/MoneyInput";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "./inventoryConstants";
import { parseDecimal } from "../../../utils/decimalInput";

export default function OpeningCostAlert({ refreshKey }) {
  const [data, setData] = useState({ total: 0, rows: [] });
  const [open, setOpen] = useState(false);
  const [vals, setVals] = useState({});
  const [galat, setGalat] = useState("");
  const load = () => axios.get(`${API}/inventory/rolls-without-cost`).then((r) => setData(r.data)).catch(() => {});
  useEffect(() => { load(); }, [refreshKey]);
  if (!data.total && !open) return null;
  const save = async (r) => {
    setGalat("");
    try {
      await axios.patch(`${API}/inventory/rolls/${r.id}/opening-cost`, { unit_cost: vals[r.id] });
      notifySuccess("Harga pokok tersimpan", `Roll ${r.roll_no}`);
      load();
    } catch (e) { setGalat(apiErrorText(e, "Gagal menyimpan harga pokok.")); }
  };
  return (
    <>
      <div data-testid="opening-cost-alert" className="flex flex-wrap items-center gap-2 text-fs-13">
        <span className="font-semibold text-kn-warning-text">{formatQty(data.total)} roll belum punya harga pokok, jadi laba dan nilai stoknya belum benar.</span>
        <Button kecil testId="opening-cost-toggle" onClick={() => setOpen(true)}>Lengkapi</Button>
      </div>
      <DetailPopup open={open} onClose={() => setOpen(false)} title="Roll tanpa harga pokok" subtitle={`${formatQty(data.total)} roll`} testId="opening-cost" maxWidth="max-w-3xl">
        <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="opening-cost-msg" />
        <ResponsiveTable testId="opening-cost-daftar" rows={data.rows || []} rowKey="id" rowTestId={(r) => `opening-cost-row-${r.id}`} empty="Semua roll sudah punya harga pokok."
          columns={[
            { key: "roll_no", header: "Roll", mobile: "subtitle" },
            { key: "product_name", header: "Barang", mobile: "title", lebar: 220, render: (r) => r.product_name || r.sku },
            { key: "quantity", header: "Jumlah", align: "right", mobile: "amount", render: (r) => `${formatQty(r.quantity)} ${r.unit || ""}` },
            { key: "asal", header: "Asal", render: (r) => (r.acquired_via === "manual_receipt" ? "Barang masuk manual" : "Stok awal") },
          ]}
          actions={(r) => (
            <span className="inline-flex items-center gap-2">
              <MoneyInput className="field !w-32 text-right" aria-label={`Harga pokok per ${r.unit || "satuan"}`} placeholder={`Rp per ${r.unit || "satuan"}`} value={vals[r.id] ?? ""}
                onChange={(v) => setVals({ ...vals, [r.id]: v })} testId={`opening-cost-input-${r.id}`} showPreview={false} />
              <Button kecil disabled={!(parseDecimal(vals[r.id]) > 0)} onClick={() => save(r)} testId={`opening-cost-save-${r.id}`}>Simpan</Button>
            </span>
          )} />
      </DetailPopup>
    </>
  );
}
