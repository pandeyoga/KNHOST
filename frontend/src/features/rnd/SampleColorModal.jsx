/**
 * SampleColorModal — warna acuan labdip untuk permintaan yang belum dikirim (G7-L2). Permintaan dari pesanan khusus bisa lahir tanpa
 * acuan warna; pemasok butuh salah satu: warna dari pemilih, kode Pantone, warna Pustaka, atau foto pesanan. Isiannya sama dengan
 * pesanan khusus (`WarnaDiminta`, satu warna).
 */
import { useState } from "react";
import FormModal from "../../components/FormModal";
import WarnaDiminta, { adaAcuanWarna, susunWarna, warnaKosong } from "../sales/WarnaDiminta";

/** Warna tersimpan → satu baris isian. */
export function barisWarna(c) {
  if (c?.color_id) return { ...warnaKosong(), color_id: c.color_id, teks: [c.code, c.name].filter(Boolean).join(" · "), hex: c.hex || "" };
  return { ...warnaKosong(), teks: [c?.name, c?.pantone_code].filter((v, i, a) => v && a.indexOf(v) === i).join(" "), hex: c?.hex || "" };
}

export default function SampleColorModal({ sample, busy, error, onClose, onConfirm }) {
  const [rows, setRows] = useState(() => [barisWarna(sample.color_target)]);
  const kirim = () => onConfirm({ ...susunWarna(rows)[0], note: sample.color_target?.note || "" });
  return (
    <FormModal open size="sm" onClose={onClose} testId="sample-color-modal" title="Warna labdip" subtitle={sample.number} busy={busy} error={error}
      submitLabel="Simpan warna" submitDisabled={!adaAcuanWarna(rows)} onSubmit={kirim}>
      <span className="field-label">Warna *</span>
      <WarnaDiminta customerId={sample.exclusive_customer_id || ""} value={rows} onChange={setRows} satu testId="sample-color" />
      <p className="mt-2 text-fs-12 text-kn-text-2">Pilih warnanya, tulis kode Pantone, atau ambil dari Pustaka. Nama saja belum cukup untuk pemasok.</p>
    </FormModal>
  );
}
