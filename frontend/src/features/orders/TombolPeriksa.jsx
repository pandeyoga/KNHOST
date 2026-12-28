import { useEffect, useState } from "react";
import { can } from "../../config/roles";
import { SYARAT_PERIKSA, kalimatPemeriksa } from "../../utils/periksaPesanan";
import { verificationPreview } from "../sales_admin/workDeskApi";

/**
 * Tempat tombol "Periksa & lepas ke gudang" (PP-02): yang berhak melihat tombolnya (`children`), yang tidak berhak melihat siapa yang
 * berhak, bukan tombol yang pasti ditolak. Jawaban server yang berlaku (izin, Aturan Persetujuan, sudah diperiksa atau belum); selama
 * belum datang, izinnya dibaca di layar.
 */
export default function TombolPeriksa({ order, perms, testId, children }) {
  const [w, setW] = useState(null);
  const id = order?.id;
  useEffect(() => {
    let hidup = true;
    setW(null);
    Promise.resolve().then(() => verificationPreview(id)).then((d) => { if (hidup) setW(d?.wewenang || null); }).catch(() => {});
    return () => { hidup = false; };
  }, [id]);
  if (w ? w.boleh : SYARAT_PERIKSA.every(([r, a]) => can(perms, r, a))) return children;
  const kalimat = kalimatPemeriksa(w);
  return kalimat ? <p className="w-full text-fs-12 text-kn-text-2" data-testid={`${testId}-siapa`}>{kalimat}</p> : null;
}
