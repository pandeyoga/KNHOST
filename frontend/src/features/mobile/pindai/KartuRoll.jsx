/**
 * KartuRoll — kartu hasil pindai: apa rollnya, di mana, dan semua yang boleh dilakukan (rancangan Des 2026).
 *
 *   const { kartu, hasil, sibuk, cari, segarkan, tutup } = useKartuRoll();
 *   <KotakPindai onKode={cari} hasil={hasil} sibuk={sibuk} />
 *   {kartu && <KartuRoll kartu={kartu} onTindakan={jalankan} />}
 *
 * Tindakan datang dari server (`GET /wms/hp/kartu-roll`: izin + keadaan roll). Yang belum bisa dilakukan tetap tampil dengan
 * sebabnya. `utama` = kunci tindakan yang dijadikan tombol besar (bawaan: pekerjaan yang sedang menunggu roll ini).
 * `useKartuRoll({ untuk: "mutu" })` = tindakan untuk pemeriksa mutu (buka SPK, periksa acak).
 */
import { useCallback, useState } from "react";
import { ArrowLeftRight, ChevronRight, ClipboardCheck, ClipboardList, Hammer, Lock, MapPin, PackageCheck, PackageMinus, PencilLine, Printer, Route, Scissors, SearchCheck, Shuffle, Unlock } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import EntityBadge from "../../../components/EntityBadge";
import StatusBadge from "../../../components/StatusBadge";
import { apiErrorText } from "../../../utils/apiError";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import { isNetworkError, queueScan } from "../../../utils/offlineQueue";
import { tandaPindai } from "./tanda";

const IKON = { ambil: ClipboardList, terima: PackageCheck, terima_transfer: PackageCheck, potong: Scissors, potong_sample: Scissors, rak: MapPin,
  transfer: ArrowLeftRight, periksa: SearchCheck, tahan: Lock, lepas: Unlock, bs: PackageMinus, perbaikan: Hammer, koreksi: PencilLine,
  cetak: Printer, riwayat: Route, spk: ClipboardCheck, cek_acak: Shuffle };
/** Pekerjaan yang sedang menunggu roll ini = tombol paling atas. */
export const TINDAKAN_KERJA = ["ambil", "terima", "terima_transfer", "potong", "potong_sample", "lepas"];

export function useKartuRoll({ binId = "", untuk = "" } = {}) {
  const [kartu, setKartu] = useState(null);
  const [hasil, setHasil] = useState(null);
  const [sibuk, setSibuk] = useState(false);
  const muat = useCallback(async (kode, { catat = true, diam = false } = {}) => {
    if (!diam) { setSibuk(true); setHasil(null); }
    try {
      const { data } = await axios.get(`${API}/wms/hp/kartu-roll`, { params: { code: kode, record: catat, ...(binId ? { bin_id: binId } : {}), ...(untuk ? { untuk } : {}) } });
      rememberDocEntities((data.open_tasks || []).map((t) => ({ id: t.id, entity_id: t.entity_id })).filter((t) => t.entity_id));
      setKartu(data);
      if (!diam) { tandaPindai(true); setHasil({ jenis: "cocok", teks: `${data.roll?.roll_no || kode} ditemukan` }); }
      return data;
    } catch (e) {
      if (diam) return null;
      setKartu(null);
      if (isNetworkError(e)) {
        queueScan(kode, binId ? { bin_id: binId } : {});
        tandaPindai(true); setHasil({ jenis: "antre", teks: `${kode} tersimpan di HP`, rinci: "Belum ada sinyal. Pindaian ini dicatat begitu sinyal kembali; data roll baru bisa dilihat saat itu." });
      } else {
        tandaPindai(false); setHasil({ jenis: "gagal", teks: e.response?.status === 404 ? `${kode} tidak dikenal` : "Belum berhasil dipindai",
          rinci: apiErrorText(e, "Coba pindai sekali lagi.") });
      }
      return null;
    } finally { if (!diam) setSibuk(false); }
  }, [binId, untuk]);
  const kode = kartu?.roll?.id;   // server mengenali nomor, tag, dan id roll
  return { kartu, hasil, sibuk, setHasil, cari: muat, segarkan: useCallback(() => (kode ? muat(kode, { catat: false, diam: true }) : null), [kode, muat]),
    tutup: useCallback(() => { setKartu(null); setHasil(null); }, []) };
}

export default function KartuRoll({ kartu, onTindakan, utama = TINDAKAN_KERJA, testId = "kartu-roll" }) {
  const r = kartu.roll || {};
  const semua = kartu.tindakan || [];
  const kerja = semua.filter((t) => t.boleh && utama.includes(t.key));
  const lain = semua.filter((t) => !kerja.includes(t));
  const tempat = [kartu.gudang, kartu.rak ? `rak ${kartu.rak}` : "belum punya rak"].filter(Boolean).join(", ");
  const sebab = r.hold?.held ? r.hold.reason : r.inspection?.hold?.held ? r.inspection.hold.reason : "";
  return (
    <section className="space-y-3" data-testid={testId}>
      <div className="m-card space-y-2 p-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0"><p className="kn-hp-title break-words">{kartu.product_name || kartu.sku || "Produk tanpa nama"}</p>
            <p className="kn-hp-support">{r.roll_no}{r.lot ? ` · lot ${r.lot}` : ""}{r.grade ? ` · grade ${r.grade}` : ""}</p></div>
          <StatusBadge status={r.status} domain="roll" testId={`${testId}-status`} />
        </div>
        <p className="kn-hp-info"><b className="tabular-nums">{formatQty(r.length_remaining)} {r.unit || ""}</b> di {tempat}</p>
        <div className="flex flex-wrap items-center gap-1.5">
          {r.owner_entity_id && <EntityBadge entityId={r.owner_entity_id} />}
          {!kartu.tagged && <span className="kn-hp-tag">Belum bertag</span>}
        </div>
        {sebab && <p className="kn-hp-support" data-testid={`${testId}-sebab`}>Ditahan: {sebab}</p>}
        {kartu.last_scan?.at && <p className="kn-hp-support">Terakhir dipindai {formatDateTime(kartu.last_scan.at)}{kartu.last_scan.by ? ` oleh ${kartu.last_scan.by}` : ""}</p>}
      </div>
      {kerja.map((t) => { const I = IKON[t.key]; return (
        <button key={`${t.key}-${t.ref?.id || ""}`} type="button" className="primary-button btn-touch btn-primary-cta w-full !justify-start" onClick={() => onTindakan(t, kartu)}
          data-testid={`${testId}-${t.key}`}>{I && <I size={20} aria-hidden="true" />}<span className="min-w-0 truncate text-left">{t.label}{t.ref?.nama ? ` · ${t.ref.nama}` : ""}</span></button>); })}
      {lain.length > 0 && (
        <div className="m-card px-3">
          <h2 className="m-section-title pt-3">Lakukan pada roll ini</h2>
          {lain.map((t) => { const I = IKON[t.key]; return (
            <button key={`${t.key}-${t.ref?.id || ""}`} type="button" className="m-list-row m-press min-h-touch w-full text-left disabled:opacity-70" disabled={!t.boleh}
              onClick={() => onTindakan(t, kartu)} data-testid={`${testId}-${t.key}`}>
              {I && <I size={20} className={t.boleh ? "shrink-0 text-kn-action" : "shrink-0 text-kn-text-2"} aria-hidden="true" />}
              <span className="min-w-0 flex-1"><span className="block kn-hp-info">{t.label}</span>
                {!t.boleh && <span className="block kn-hp-support">{t.alasan}</span>}</span>
              {t.boleh && <ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />}
            </button>); })}
        </div>
      )}
    </section>
  );
}
