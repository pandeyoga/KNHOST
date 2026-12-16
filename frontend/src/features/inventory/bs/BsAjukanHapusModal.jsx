/**
 * BsAjukanHapusModal (BSK-T11, spec §9) — Ajukan hapus: barang BS terpilih yang tidak laku diajukan untuk dihapus.
 *
 * Pop-up baku (`FormModal`): daftar barang terpilih + alasan wajib. Simpan = satu `POST /api/bs/penghapusan` ber-`kunci`
 * niat (`useIntentKey`); barang ditahan sampai pengajuan diputuskan (Barang BS › Penghapusan). Aturan (barang dipesan /
 * berubah, alasan terlalu pendek) dijaga server; galatnya `{code, message}` tampil lewat `apiErrorText`.
 */
import { useEffect, useRef, useState } from "react";
import { Trash2 } from "lucide-react";
import FormModal from "../../../components/FormModal";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { TEKS_BEDA_PT, ajukanHapus, ptTunggal } from "./bsApi";

export const TEKS_ALASAN_HAPUS = "Isi alasan penghapusan (minimal 5 huruf).";

export default function BsAjukanHapusModal({ open, onClose, entityId = "", items = [], onDone }) {
  const pt = ptTunggal(items, entityId);
  const [alasan, setAlasan] = useState("");
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [selesai, setSelesai] = useState(null);
  const kunci = useIntentKey("bshapus");
  const jalan = useRef(false);
  const idsKey = items.map((r) => r.id).join(",");

  useEffect(() => { if (open) { setAlasan(""); setGalat(""); setSelesai(null); } }, [open, idsKey]);

  async function simpan() {
    if (jalan.current) return;
    if (!pt) { setGalat(TEKS_BEDA_PT); return; }
    if (!items.length) { setGalat("Pilih barang BS yang mau dihapus."); return; }
    if (alasan.trim().length < 5) { setGalat(TEKS_ALASAN_HAPUS); return; }
    const body = { entity_id: pt, roll_ids: items.map((r) => r.id), alasan: alasan.trim() };
    jalan.current = true; setSibuk(true); setGalat("");
    try {
      const d = await kunci.send(body, (k) => ajukanHapus({ ...body, kunci: k }));
      setSelesai(d); onDone?.(d);
    } catch (e) { setGalat(apiErrorText(e, "Pengajuan hapus belum bisa dibuat.")); } finally { jalan.current = false; setSibuk(false); }
  }

  return (
    <FormModal open={open} onClose={onClose} title="Ajukan hapus barang BS" icon={Trash2} testId="bs-hapus-modal" size="md"
      subtitle="Barang yang tidak laku diajukan untuk dihapus; menunggu persetujuan."
      onSubmit={selesai ? null : simpan} submitLabel="Ajukan hapus" submitTestId="bs-hapus-simpan" busy={sibuk} error={galat}
      footer={selesai ? <button type="button" className="primary-button" onClick={onClose} data-testid="bs-hapus-selesai">Selesai</button> : null}>
      {selesai ? (
        <p className="text-fs-13" data-testid="bs-hapus-hasil">
          Pengajuan <b>{selesai.number}</b> dibuat untuk {selesai.jumlah_barang ?? items.length} barang. Barang ditahan sampai diputuskan.</p>
      ) : (
        <div className="grid gap-3">
          <ul className="grid gap-1" data-testid="bs-hapus-daftar">
            {items.map((r) => (
              <li key={r.id} className="text-fs-13" data-testid={`bs-hapus-barang-${r.id}`}>
                <b>{r.nomor}</b> · {r.produk || "—"} · {formatQty(r.qty)} {r.unit}{r.bentuk === "karung" ? " · karung" : ""}
              </li>))}
          </ul>
          {!pt && <p className="notice-bar" role="alert"><span>{TEKS_BEDA_PT}</span></p>}
          <label className="grid gap-1 text-fs-12">Alasan (wajib)
            <textarea className="field" rows={3} value={alasan} maxLength={1000} data-testid="bs-hapus-alasan" onChange={(e) => setAlasan(e.target.value)} />
          </label>
        </div>
      )}
    </FormModal>
  );
}
