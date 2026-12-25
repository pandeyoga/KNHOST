/**
 * ImportCustomerPriceModal (F1b) — impor massal harga langganan dari CSV.
 *
 * CSV dikirim MENTAH ke server (`csv_text`) supaya pembacaan angka gaya Indonesia
 * ("126.540" = seratus dua puluh enam ribu lima ratus empat puluh, "126.540,50" =
 * dengan sen) hanya punya SATU implementasi — layar lain dulu memotong sendiri dengan
 * `split(",")` sehingga angka ber-titik terbaca 100× lebih besar.
 */
import { useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";

const TEMPLATE = "sku;nama_produk;harga_pelanggan;berlaku_dari;berlaku_sampai;catatan";

export default function ImportCustomerPriceModal({ customer, entityId, onClose, onDone }) {
  const [text, setText] = useState("");
  const [fileName, setFileName] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [err, setErr] = useState("");
  const fileRef = useRef(null);

  const pickFile = async (file) => {
    if (!file) return;
    setFileName(file.name);
    setErr("");
    try {
      setText(await file.text());
    } catch {
      setErr("Berkas CSV gagal dibaca.");
    }
  };

  const submit = async () => {
    if (!text.trim()) { setErr("Tempelkan isi CSV atau pilih berkas lebih dulu."); return; }
    setBusy(true); setErr(""); setResult(null);
    try {
      const res = await axios.post(`${API}/customer-prices/import`, {
        customer_id: customer.id, entity_id: entityId, csv_text: text,
      });
      setResult(res.data);
      onDone(res.data);
    } catch (e) {
      setErr(apiErrorText(e, "Harga gagal diimpor."));
    } finally {
      setBusy(false);
    }
  };

  const ringkas = result && [`${result.applied} harga langsung berlaku`, result.pending > 0 && `${result.pending} menunggu persetujuan`,
    result.sudah_diajukan > 0 && `${result.sudah_diajukan} sudah diajukan sebelumnya`,
    result.tidak_berubah > 0 && `${result.tidak_berubah} tidak berubah`, result.skipped > 0 && `${result.skipped} dilewati`].filter(Boolean).join(", ");

  return (
    <FormModal open onClose={onClose} testId="cpl-import-modal" title={`Impor harga ${customer.name}`} busy={busy}
      footer={({ tutup }) => (
        <>
          {err && <p data-testid="cpl-import-error" role="alert" className="kn-modal-error">{err}</p>}
          <div className="kn-modal-actions">
            <Button onClick={result ? onClose : tutup} testId="cpl-import-cancel">{result ? "Tutup" : "Batal"}</Button>
            <Button jenis="utama" sibuk={busy} onClick={submit} testId="cpl-import-submit">Impor</Button>
          </div>
        </>
      )}>
      <div className="space-y-4 text-fs-13">
        {result && (
          <div data-testid="cpl-import-result" className="notice-bar success block">
            <p>{ringkas}, dari {result.total_rows} baris.</p>
            {(result.errors || []).length > 0 && (
              <ul className="mt-1 max-h-[140px] list-disc space-y-0.5 overflow-auto pl-5 text-kn-warning-text">
                {result.errors.map((e, i) => <li key={i}>{e}</li>)}
              </ul>
            )}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <input ref={fileRef} type="file" accept=".csv,text/csv" className="hidden"
            data-testid="cpl-import-file"
            onChange={(e) => { pickFile(e.target.files?.[0]); e.target.value = ""; }} />
          <Button onClick={() => fileRef.current?.click()} testId="cpl-import-pick">Pilih berkas CSV</Button>
          {fileName && <span className="text-kn-text-2">{fileName}</span>}
        </div>
        <label className="block"><span className="field-label">Atau tempelkan isi CSV</span>
          <textarea data-testid="cpl-import-text" value={text}
            onChange={(e) => setText(e.target.value)}
            className="textarea min-h-[120px] w-full font-mono"
            placeholder={`${TEMPLATE}\nBTK-001;Batik Mega Mendung;126.540;;;kontrak 2026`} />
        </label>
        <div className="text-kn-text-2">
          <p>Urutan kolom, dipisah titik koma atau koma:</p>
          <code className="mb-2 block break-all text-fs-12 text-kn-text">{TEMPLATE}</code>
          <p>
            Angka boleh ditulis 126.540 atau 126.540,50, tanggal 31/12/2026 atau 2026-12-31. Baris yang tidak jelas ditolak, bukan ditebak.
            Baris tanpa harga dilewati dan harga lamanya tetap. Harga di bawah batas bawah menunggu persetujuan dulu.
          </p>
        </div>
      </div>
    </FormModal>
  );
}
