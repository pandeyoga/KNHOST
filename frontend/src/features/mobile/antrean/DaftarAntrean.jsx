import { useEffect, useState } from "react";
import { AlertTriangle, Clock, Pencil, RefreshCw, Trash2 } from "lucide-react";
import { askConfirm } from "../../../services/confirmService";
import { bentrok, kirimLagi, milikSaya, tetapKirim, pending, removePending, subscribe, tertahan, usang } from "../../../utils/offlineQueue";
import { formatDateTime } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import AntreanIsianModal from "./AntreanIsianModal";
import { jawabanLabel, jawabLabel, jawabLantaiAntrean, mintaLantai, sebabGalat } from "./isianAntrean";

/** Isi antrean kirim yang selalu segar. */
export function useAntrean() {
  const [q, setQ] = useState(pending());
  useEffect(() => { setQ(pending()); return subscribe(() => setQ(pending())); }, []);
  return q;
}

/** G1-F (UANG-04) — daftar aksi yang belum terkirim. Tidak ada yang hilang sendiri: butir yang ditolak server berlabel
 *  "Perlu diperbaiki" dan pengguna memilih Buka (lihat/perbaiki isian), Kirim lagi, atau Hapus. */
export default function DaftarAntrean({ q }) {
  const [buka, setBuka] = useState("");
  const [sibuk, setSibuk] = useState("");
  const saya = q.filter(milikSaya);
  const lain = q.length - saya.length;
  const tunggu = tertahan(saya);
  const terbuka = saya.find((it) => it.key === buka);
  const [galat, setGalat] = useState("");
  const sambil = async (it, fn) => { setSibuk(it.key); setGalat(""); try { await fn(); } catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); } finally { setSibuk(""); } };
  const ulang = (it) => sambil(it, () => (bentrok(it) ? tetapKirim : kirimLagi)(it.key));
  const hapus = async (it) => {
    if (await askConfirm({ title: `Hapus "${it.label || "aksi ini"}"?`, confirmLabel: "Ya, hapus", danger: true,
      message: "Isiannya hilang dari HP ini dan tidak dikirim ke server." })) removePending(it.key);
  };
  return (
    <div className="space-y-2" data-testid="antrean-daftar">
      {saya.map((it) => (
        <div key={it.key} className="rounded-lg border border-kn-divider bg-white p-3 text-fs-14" data-testid={`antrean-${it.key}`}>
          <div className="flex items-start gap-2">
            {it.galat ? <AlertTriangle size={16} className="mt-0.5 shrink-0 text-kn-danger-text" /> : <Clock size={16} className="mt-0.5 shrink-0 text-kn-warning-text" />}
            <div className="min-w-0 flex-1">
              <b className="block break-words">{it.label || "Aksi tanpa nama"}</b>
              <span className="kn-hp-support">Disimpan {formatDateTime(it.queued_at)}</span>
            </div>
            {it.galat && <StatusBadge tone="danger" icon="alert" size="md" className="shrink-0" label={bentrok(it) ? "Perlu diperiksa ulang" : usang(it) ? "Perlu dihitung lagi" : jawabanLabel(it).length || mintaLantai(it) ? "Perlu dijawab" : "Perlu diperbaiki"} testId={`antrean-label-${it.key}`} />}
          </div>
          {it.galat && <p className="mt-1 text-kn-danger-text" data-testid={`antrean-galat-${it.key}`}>{sebabGalat(it)}</p>}
          {!it.galat && (tunggu.has(it.key) || it.catatan) && (
            <p className="mt-1 kn-hp-support">{tunggu.has(it.key) ? "Menunggu aksi sebelumnya pada tugas yang sama diperbaiki." : it.catatan}</p>
          )}
          <div className="mt-2 flex flex-wrap gap-2">
            <button type="button" className="secondary-button btn-touch" onClick={() => setBuka(it.key)} data-testid={`antrean-buka-${it.key}`}><Pencil size={16} /> Buka</button>
            {jawabanLabel(it).map((o) => <button key={o.key} type="button" className="primary-button btn-touch" disabled={sibuk === it.key} onClick={() => sambil(it, () => jawabLabel(it, o.isi))} data-testid={`antrean-jawab-${o.key}-${it.key}`}>{o.label}</button>)}
            {mintaLantai(it) && <button type="button" className="primary-button btn-touch" disabled={sibuk === it.key} onClick={() => sambil(it, () => jawabLantaiAntrean(it))} data-testid={`antrean-lantai-${it.key}`}>Jawab</button>}
            {it.galat && !it.galat.tercatat && !usang(it) && !jawabanLabel(it).length && !mintaLantai(it) && <button type="button" className="secondary-button btn-touch" disabled={sibuk === it.key} onClick={() => ulang(it)} data-testid={`antrean-ulang-${it.key}`}><RefreshCw size={16} className={sibuk === it.key ? "animate-spin" : ""} /> {bentrok(it)?.ya || "Kirim lagi"}</button>}
            <button type="button" className="ghost-button btn-touch" onClick={() => hapus(it)} data-testid={`antrean-hapus-${it.key}`}><Trash2 size={16} className="text-kn-danger-text" /> <span className="text-kn-danger-text">Hapus</span></button>
          </div>
        </div>
      ))}
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="antrean-gagal" />
      {lain > 0 && <p className="kn-hp-support" data-testid="antrean-milik-lain">{lain} aksi milik pengguna lain di perangkat ini menunggu pemiliknya masuk lagi.</p>}
      {terbuka && <AntreanIsianModal item={terbuka} onClose={() => setBuka("")} />}
    </div>
  );
}
