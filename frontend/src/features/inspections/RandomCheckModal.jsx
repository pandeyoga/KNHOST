/** P05 IMP-16 — random check QC: N roll Tersedia diambil acak & DITAHAN selama dicek. */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { Angka, Isian } from "../purchasing/daftarBagian";
import { apiText, createRandomCheck } from "./inspectionsApi";
import useIntentKey from "../../hooks/useIntentKey";

export default function RandomCheckModal({ open, onClose, meta, onCreated }) {
  const [warehouses, setWarehouses] = useState([]);
  const [form, setForm] = useState({ warehouse_id: "", count: 3, assigned_to: "", remark: "", scan_code: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey("cek-acak");

  useEffect(() => {
    if (!open) return;
    setErr("");
    axios.get(`${API}/warehouses`)
      .then((r) => setWarehouses((Array.isArray(r.data) ? r.data : r.data?.items || [])
        .map((w) => ({ value: w.id, label: [w.code, w.name].filter(Boolean).join(", ") }))))
      .catch(() => setWarehouses([]));
  }, [open]);

  const set = (patch) => setForm((f) => ({ ...f, ...patch }));

  async function simpan() {
    setBusy(true); setErr("");
    try {
      const isi = { ...form, count: Number(form.count) || 3 };
      const doc = await intent.send(isi, (kunci) => createRandomCheck(isi, kunci));
      onCreated?.(doc);
    } catch (e) {
      setErr(apiText(e, "Pemeriksaan acak belum dibuat. Coba lagi."));
    } finally { setBusy(false); }
  }

  const scan = form.scan_code.trim();
  return (
    <FormModal open={open} onClose={onClose} title="Periksa stok acak" subtitle="Roll yang terambil ditahan sampai pemeriksaannya diputuskan."
      testId="ins-random-modal" onSubmit={simpan} submitLabel={scan ? "Periksa roll ini" : "Ambil roll"}
      busy={busy} error={err} submitTestId="ins-random-submit"
      // UAT 24 Okt (audit UI tahap 2) — dulu aktif walau gudang belum dipilih (lalu ditolak server).
      submitDisabled={!scan && !form.warehouse_id}>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <Isian label="Scan roll">
            <input data-testid="ins-random-scan" className="field" autoComplete="off" value={form.scan_code}
              onChange={(e) => set({ scan_code: e.target.value })} placeholder="Kosongkan untuk mengambil acak dari gudang" />
          </Isian>
          {scan && <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="ins-random-scan-note">Gudang dan lokasinya diambil dari hasil scan.</p>}
        </div>
        {!scan && (
          <>
            <Isian label="Gudang *"><KNSelect data-testid="ins-random-warehouse" value={form.warehouse_id} onValueChange={(v) => set({ warehouse_id: v })} options={warehouses} className="field" placeholder="Pilih gudang" /></Isian>
            <Isian label="Jumlah roll, 1 sampai 30 *"><Angka penuh label="Jumlah roll" testId="ins-random-count" min="1" max="30" value={form.count} onChange={(v) => set({ count: v })} /></Isian>
          </>
        )}
        <Isian label="Petugas"><KNSelect data-testid="ins-random-assignee" value={form.assigned_to} onValueChange={(v) => set({ assigned_to: v })} options={meta?.officers || []} className="field" placeholder="Boleh kosong" /></Isian>
        <Isian label="Catatan" className="sm:col-span-2"><textarea data-testid="ins-random-remark" className="field" rows={2} value={form.remark} onChange={(e) => set({ remark: e.target.value })} placeholder="Boleh kosong" /></Isian>
      </div>
    </FormModal>
  );
}
