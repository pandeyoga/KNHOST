import { useState } from "react";
import Button from "../../components/Button";
import { Bagian, Isian } from "../purchasing/daftarBagian";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { formatQty } from "../../utils/formatters";
import DecimalInput from "../../components/DecimalInput";
import { parseDecimal } from "../../utils/decimalInput";

/** L04 LN-042 — potong uji MD Quality (default 0,25 yard) = mutasi pemakaian; roll kg wajib berat aktual. */
export default function MdqCutBox({ doc, line, onDone }) {
  const [yard, setYard] = useState("0,25");
  const [kg, setKg] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [done, setDone] = useState(null);
  const isKg = (line.unit || "").toLowerCase() === "kg";
  if (!line.roll_id) return null;
  const cutInfo = line.mdq_cut || done;
  if (cutInfo) {
    return <p className="text-fs-14 text-kn-text-2" data-testid="mdq-cut-done">Sudah dipotong untuk contoh {formatQty(cutInfo.qty)} {cutInfo.unit} oleh {cutInfo.by}.</p>;
  }
  const submit = async () => {
    setBusy(true); setMsg("");
    try {
      const { data } = await axios.post(`${API}/inspections/${doc.id}/lines/${line.id}/mdq-cut`, {
        cut_yard: parseDecimal(yard) || 0.25,
        weight_kg: isKg && kg ? parseDecimal(kg) : null,
      });
      setDone(data);
      onDone?.();
    } catch (e) { setMsg(apiErrorText(e, "Potongan belum tercatat. Coba lagi.")); }
    finally { setBusy(false); }
  };
  return (
    <Bagian judul="Potong untuk contoh" testId="mdq-cut-box">
      <div className="flex flex-wrap items-end gap-3">
        <Isian label="Panjang, yard"><DecimalInput className="field !w-28 text-right" value={yard} onChange={setYard} data-testid="mdq-cut-yard" /></Isian>
        {isKg && <Isian label="Berat ditimbang, kg"><DecimalInput className="field !w-28 text-right" value={kg} onChange={setKg} data-testid="mdq-cut-kg" /></Isian>}
        <Button sibuk={busy} testId="mdq-cut-submit" onClick={submit}>Catat potongan</Button>
      </div>
      <p className="mt-1 text-fs-12 text-kn-text-2">Stok roll berkurang sebanyak ini. Jumlah penerimaan tidak berubah.</p>
      {msg && <p className="mt-1 text-fs-12 text-kn-danger-text" data-testid="mdq-cut-msg">{msg}</p>}
    </Bagian>
  );
}
