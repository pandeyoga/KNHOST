/**
 * MkoDaftarKirimSlot — tempat "Daftar kirim roll utuh" di kartu langkah SPK makloon (GRG-T6, spec §10).
 *
 * Dipasang SATU baris di `MakloonOrderDetailPanel.jsx`. Tampil hanya untuk langkah `pending` yang kainnya berpindah
 * (bukan jasa murni). Isinya: tombol pembuka pop-up (izin `makloon_order.issue`), panel daftar aktif, dan pop-up
 * saran/ubah daftar. Mendengar sinyal seketika `makloon-orders` (C5 memindai/menyelesaikan cek muat → panel berubah).
 *
 * `onChanged` = muat ulang SPK induk: dipanggil sesudah bahan terkirim, saat server membatalkan/menandai daftar karena
 * langkah sudah dikirim lewat jalur lain, dan saat aksi daftar ditolak 404/409 (keadaan di server sudah lain).
 * `onAktif(seq, ada)` = langkah ini punya daftar yang belum dikirim: tombol kirim langsung disembunyikan (PP-03, A23).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ListChecks } from "lucide-react";
import ErrorNotice from "../../../components/ErrorNotice";
import { can } from "../../../config/roles";
import { useLive } from "../../../hooks/useLive";
import { apiErrorText } from "../../../utils/apiError";
import { fetchIssuePlan } from "./makloonApi";
import MkoDaftarKirimModal from "./MkoDaftarKirimModal";
import MkoDaftarKirimPanel from "./MkoDaftarKirimPanel";

const AKTIF = ["draft", "loading", "checked"];

export default function MkoDaftarKirimSlot(props) {
  const { step } = props;
  if (!step || step.status !== "pending" || step.material_flow === "service_only") return null;
  return <IsiSlot {...props} />;
}

function IsiSlot({ mkoId, step, warehouses = [], defaultWh = "", perms, onChanged, onAktif }) {
  const seq = step.seq;
  const [plan, setPlan] = useState(null);
  const [dimuat, setDimuat] = useState(false);
  const [galatMuat, setGalatMuat] = useState("");
  const [galat, setGalat] = useState("");
  const [modal, setModal] = useState(null);          // null | "baru" | "ubah"
  const minta = useRef(0);
  const induk = useRef(onChanged);
  useEffect(() => { induk.current = onChanged; });
  const canIssue = can(perms, "makloon_order", "issue");
  const canApprove = can(perms, "makloon_order", "approve_issue_deviation");

  const muat = useCallback(async () => {
    const no = ++minta.current;
    try {
      const d = await fetchIssuePlan(mkoId, seq);
      if (no !== minta.current) return;
      const p = d?.plan || null;
      setPlan(p); setGalatMuat("");
      // Sinkron server: langkah sudah dikirim (jalur lain / lanjut aman) atau SPK batal → SPK induk ikut dimuat ulang.
      if (p && (p.status === "issued" || p.cancel?.otomatis)) induk.current?.();
    } catch (e) {
      if (no === minta.current) setGalatMuat(apiErrorText(e, "Daftar kirim gagal dimuat."));
    } finally {
      if (no === minta.current) setDimuat(true);
    }
  }, [mkoId, seq]);
  useEffect(() => { muat(); }, [muat]);
  useLive(["makloon-orders"], () => muat(), { ids: [mkoId, plan?.id].filter(Boolean) });

  /** Daftar baru dari jawaban aksi; tanpa daftar (galat 404/409) → baca ulang dari server. */
  const terapkan = (p) => {
    if (p === undefined) { muat(); return; }
    minta.current += 1;                                // jawaban baca yang masih berjalan sudah basi
    setPlan(p || null); setDimuat(true);
  };
  const muatUlangSemua = () => { muat(); induk.current?.(); };

  const aktif = Boolean(plan) && AKTIF.includes(plan.status);
  useEffect(() => { onAktif?.(seq, aktif); }, [seq, aktif]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (!plan && !canIssue && !galatMuat) return null;
  return (
    <div className="mt-2 space-y-2" data-testid={`mko-dk-slot-${seq}`}>
      {galatMuat && <ErrorNotice message={galatMuat} onRetry={muat} testId="mko-dk-muat-error" />}
      {galat && <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="mko-dk-galat" />}
      {plan && (
        <MkoDaftarKirimPanel mkoId={mkoId} seq={seq} plan={plan} perms={perms} onEdit={() => setModal("ubah")}
          onReload={terapkan} onChanged={() => induk.current?.()} onGalat={setGalat} />
      )}
      {canIssue && dimuat && !aktif && (
        <div>
          <button type="button" className="secondary-button btn-sm" data-testid={`mko-dk-open-${seq}`}
            onClick={() => { setGalat(""); setModal("baru"); }}>
            <ListChecks size={12} /> Daftar kirim roll utuh
          </button>
          <p className="mt-1 text-fs-12 text-kn-text-2">
            Saran roll utuh yang jumlahnya paling dekat jumlah SPK (greige tidak dipotong); muatan truk bisa dicek di
            handheld sebelum bahan dicatat keluar.
          </p>
        </div>
      )}
      {modal && (
        <MkoDaftarKirimModal mkoId={mkoId} step={step} warehouses={warehouses} defaultWh={defaultWh}
          plan={modal === "ubah" && aktif ? plan : null} canApprove={canApprove} onClose={() => setModal(null)}
          onSaved={(p, opsi) => { terapkan(p); if (!opsi?.tetapBuka) setModal(null); }}
          onIssued={() => { setModal(null); muatUlangSemua(); }}
          onStale={muatUlangSemua} />
      )}
    </div>
  );
}
