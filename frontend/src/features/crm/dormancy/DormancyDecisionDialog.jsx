import { useState } from "react";
import { Store } from "lucide-react";
import FormModal from "../../../components/FormModal";
import { apiErrorText } from "../../../utils/apiError";
import SalesTujuanFields from "../SalesTujuanFields";
import { ALASAN_MIN_HURUF, CONTOH_ALASAN, alasanCukup, hitungHuruf } from "../customerReassign";
import { AKSI_KASUS, hariIniWib, keepUntil, putuskanKasus, teksDampak } from "./dormancyDecision";

const KODE_BASI = ["KASUS_SUDAH_DIPUTUS", "KASUS_TIDAK_BERLAKU", "GANTI_BERSAING"];

/**
 * DormancyDecisionDialog — manajer memutus satu kasus toko tanpa belanja (PLB-T6, spec §6.5): Pertahankan · Pindah sales ·
 * Pindah PT · Lepas. `kasus` = `{ id, customer_name, entity_id, owner_sales_name, owner_sales_id, days_without_order,
 * batas }`. Alasan wajib ≥ 5 huruf (penghitung); tujuan pindah lewat `SalesTujuanFields`. Galat (mis. 409
 * `KASUS_TIDAK_BERLAKU`) tampil di dalam pop-up; sukses → `onDone(pesan)`. `onStale()` dipanggil pada 409 `KASUS_SUDAH_DIPUTUS`/`KASUS_TIDAK_BERLAKU`/`GANTI_BERSAING` (muat ulang meja). `hariIni` hanya untuk uji.
 */
export default function DormancyDecisionDialog({ kasus, onClose, onDone, onStale, hariIni, testId = "dormancy-decision" }) {
  const [aksi, setAksi] = useState("pertahankan");
  const [tujuan, setTujuan] = useState({ entityId: "", salesId: "", salesName: "" });
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const pemegang = kasus?.owner_sales_name || "pemegang";
  const sampai = keepUntil(hariIni || hariIniWib(), kasus?.batas || 0);
  const pindah = aksi === "pindah_sales" || aksi === "pindah_pt";
  const tujuanLengkap = !pindah || (!!tujuan.salesId && (aksi !== "pindah_pt" || !!tujuan.entityId));
  const alasanOk = alasanCukup(reason);

  const pilih = (k) => { setAksi(k); setTujuan({ entityId: "", salesId: "", salesName: "" }); setErr(""); };
  const kirim = async () => {
    if (busy || !alasanOk || !tujuanLengkap) return;
    setBusy(true); setErr("");
    try {
      await putuskanKasus(kasus.id, { aksi, reason: reason.trim(), to_sales_id: pindah ? tujuan.salesId : "",
        to_entity_id: aksi === "pindah_pt" ? tujuan.entityId : "" });
      onDone?.(`Keputusan untuk ${kasus.customer_name || "toko"} disimpan.`);
    } catch (e) {
      setErr(apiErrorText(e, "Keputusan belum tersimpan."));
      // Kasus sudah diputus / basi / pemegang bersaing: daftar meja basi → minta pemanggil memuat ulang (baris hilang).
      if (e?.response?.status === 409 && KODE_BASI.includes(e?.response?.data?.detail?.code)) onStale?.();
    }
    finally { setBusy(false); }
  };

  return (
    <FormModal open onClose={onClose} size="sm" icon={Store} title="Putuskan toko tanpa belanja" testId={testId}
      subtitle={`${kasus?.customer_name || ""} · ${kasus?.days_without_order ?? 0} hari tanpa belanja (batas ${kasus?.batas ?? 0})`}
      busy={busy} error={err} submitLabel={busy ? "Menyimpan…" : "Simpan keputusan"} submitDisabled={!alasanOk || !tujuanLengkap}
      onSubmit={kirim}>
      <div className="space-y-3">
        <div role="radiogroup" aria-label="Keputusan" className="grid grid-cols-2 gap-2">
          {AKSI_KASUS.map((a) => (
            <label key={a.key} className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-fs-13 ${aksi === a.key ? "border-kn-primary bg-kn-primary-soft font-semibold" : "border-kn-divider"}`}>
              <input type="radio" name={`${testId}-aksi`} value={a.key} checked={aksi === a.key}
                data-testid={`dormancy-aksi-${a.key}`} onChange={() => pilih(a.key)} onClick={() => pilih(a.key)} />
              {a.label}
            </label>
          ))}
        </div>
        {pindah && (
          <SalesTujuanFields asalEntityId={kasus?.entity_id || ""} pilihPt={aksi === "pindah_pt"} ptWajib
            value={tujuan} onChange={setTujuan} excludeSalesId={kasus?.owner_sales_id || ""} testId="dormancy-tujuan"
            onError={setErr} />
        )}
        <p data-testid={`${testId}-impact`} className="rounded-md bg-kn-surface-2 px-3 py-2 text-fs-12 text-kn-text-2">
          {teksDampak(aksi, { sales: pemegang, keepUntil: sampai })}
        </p>
        <div>
          <label className="mb-1 block text-fs-12 font-medium text-kn-text-2" htmlFor={`${testId}-reason`}>Alasan keputusan</label>
          <input id={`${testId}-reason`} data-testid={`${testId}-reason`} value={reason} onChange={(e) => setReason(e.target.value)}
            className="field" placeholder={CONTOH_ALASAN} />
          <p data-testid={`${testId}-reason-count`} className="mt-1 text-fs-12 text-kn-text-2">
            {Math.min(hitungHuruf(reason), ALASAN_MIN_HURUF)}/{ALASAN_MIN_HURUF} huruf
          </p>
        </div>
      </div>
    </FormModal>
  );
}
