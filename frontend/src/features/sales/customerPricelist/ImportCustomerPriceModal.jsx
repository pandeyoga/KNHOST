/**
 * ImportCustomerPriceModal (F1b) — impor massal harga langganan dari CSV.
 *
 * CSV dikirim MENTAH ke server (`csv_text`) supaya pembacaan angka gaya Indonesia
 * ("126.540" = seratus dua puluh enam ribu lima ratus empat puluh, "126.540,50" =
 * dengan sen) hanya punya SATU implementasi — layar lain dulu memotong sendiri dengan
 * `split(",")` sehingga angka ber-titik terbaca 100× lebih besar.
 */
import { useRef, useState } from "react";
import { CheckCircle2, FileUp, Upload, X } from "lucide-react";
import axios, { API } from "../../../services/apiClient";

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
      setErr("Gagal membaca berkas CSV.");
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
      setErr(e.response?.data?.detail || "Impor gagal.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[130] flex items-center justify-center bg-black/40 p-4"
      data-testid="cpl-import-modal">
      <div className="flex max-h-[88vh] w-full max-w-xl flex-col rounded-xl bg-white shadow-xl">
        <div className="flex items-center gap-2 border-b border-kn-divider px-4 py-3">
          <Upload size={16} className="text-kn-action" />
          <h3 className="truncate text-fs-14 font-bold">Impor Harga · {customer.name}</h3>
          <button data-testid="cpl-import-close" className="icon-button ml-auto" onClick={onClose}
            aria-label="Tutup"><X size={15} /></button>
        </div>

        <div className="space-y-3 overflow-auto p-4 text-fs-12">
          <div className="rounded-md border border-kn-divider bg-kn-neutral-soft px-3 py-2">
            <p className="font-semibold text-kn-text">
              Format kolom (pemisah <b>;</b> atau <b>,</b>)
            </p>
            <code className="mt-1 block break-all text-fs-12 text-kn-action">{TEMPLATE}</code>
            <p className="mt-1 text-fs-12 text-kn-text-2">
              Angka boleh gaya Indonesia (<b>126.540</b>) maupun desimal titik
              (<b>126540.00</b>) dan koma (<b>126.540,50</b>). Tanggal ditulis <b>31/12/2026</b> atau{" "}
              <b>2026-12-31</b>. Isi yang tidak jelas ditolak per baris, bukan ditebak.
              Baris tanpa harga dilewati (harga lama tetap). Harga di bawah batas bawah
              masuk antrean persetujuan, bukan langsung berlaku.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input ref={fileRef} type="file" accept=".csv,text/csv" className="hidden"
              data-testid="cpl-import-file"
              onChange={(e) => { pickFile(e.target.files?.[0]); e.target.value = ""; }} />
            <button className="btn-secondary inline-flex items-center gap-1 px-3 py-1.5 text-fs-12"
              onClick={() => fileRef.current?.click()} data-testid="cpl-import-pick">
              <FileUp size={13} /> Pilih berkas CSV
            </button>
            {fileName && <span className="text-fs-12 text-kn-text-2">{fileName}</span>}
          </div>

          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
              Atau tempelkan isi CSV
            </label>
            <textarea data-testid="cpl-import-text" value={text}
              onChange={(e) => setText(e.target.value)}
              className="field min-h-[120px] w-full font-mono text-fs-12"
              placeholder={`${TEMPLATE}\nBTK-001;Batik Mega Mendung;126.540;;;kontrak 2026`} />
          </div>

          {err && (
            <div data-testid="cpl-import-error"
              className="rounded-md bg-kn-danger-soft px-3 py-2 text-fs-12 text-kn-danger-text">
              {err}
            </div>
          )}

          {result && (
            <div data-testid="cpl-import-result"
              className="rounded-md bg-kn-success-soft px-3 py-2 text-fs-12 text-kn-success-text">
              <p className="flex items-center gap-1.5 font-bold">
                <CheckCircle2 size={13} />
                {result.applied} harga langsung berlaku
                {result.pending > 0 && ` · ${result.pending} menunggu persetujuan`}
                {result.tidak_berubah > 0 && ` · ${result.tidak_berubah} tidak berubah`}
                {result.skipped > 0 && ` · ${result.skipped} dilewati`}
                {" "}dari {result.total_rows} baris
              </p>
              {(result.errors || []).length > 0 && (
                <ul className="mt-1 max-h-[140px] list-disc space-y-0.5 overflow-auto pl-5 text-kn-warning-text">
                  {result.errors.map((e, i) => <li key={i}>{e}</li>)}
                </ul>
              )}
            </div>
          )}
        </div>

        <div className="flex justify-end gap-2 border-t border-kn-divider px-4 py-3">
          <button className="btn-secondary px-4 py-1.5 text-fs-12" onClick={onClose}>
            {result ? "Tutup" : "Batal"}
          </button>
          <button data-testid="cpl-import-submit" onClick={submit} disabled={busy}
            className="btn-primary inline-flex items-center gap-1 px-4 py-1.5 text-fs-12 disabled:opacity-50">
            <Upload size={14} /> {busy ? "Mengimpor…" : "Impor Sekarang"}
          </button>
        </div>
      </div>
    </div>
  );
}
