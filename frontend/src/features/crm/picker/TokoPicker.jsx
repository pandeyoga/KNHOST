import { useEffect, useState } from "react";
import { Lock, Search, X } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import useTokoPicker from "./useTokoPicker";
import ClaimRequestDialog from "../claims/ClaimRequestDialog";
import { batalkanPermintaan } from "../claims/claimsApi";
import { apiErrorText } from "../../../utils/apiError";
import VerificationBadge from "../verification/VerificationBadge";

const BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const tgl = (iso) => { const [y, m, d] = String(iso || "").split("-"); return y && m && d ? `${Number(d)} ${BULAN[Number(m) - 1] || m} ${y}` : ""; };

/** Teks pesan penjaga pesanan `TOKO_SALES_LAIN` (Tahap 1) — dipakai sebagai tooltip tombol terkunci. */
export const pesanTokoSalesLain = (r) =>
  `Toko ${r.name} dipegang ${r.assigned_sales_name || "-"}. Pesanan hanya bisa dibuat oleh sales pemegangnya.`;

export function relasiTeks(r) {
  if (r.relasi === "milik") return "Milik Anda";
  if (r.relasi === "tim") return "Tim Anda";
  if (r.relasi === "umum") return "Pelanggan umum";
  if (r.relasi === "lepas") return "Lepas";
  return `Dipegang: ${r.assigned_sales_name || "-"}`;   // akses · lain
}
export const belanjaTeks = (r) => (r.last_order_at
  ? `Belanja terakhir ${tgl(r.last_order_at)}${r.hari_sejak_belanja == null ? "" : ` (${r.hari_sejak_belanja} hr)`}`
  : "Belum pernah belanja");

function Baris({ r, testId, onPick, onAjukanPegang, onBatalkan, onTutup }) {
  const pakai = r.bisa_pilih;
  const lepasKunci = !pakai && r.kunci === "TOKO_LEPAS";
  return (
    <li data-testid={`${testId}-row-${r.id}`} className="flex min-h-touch items-center justify-between gap-2 border-b border-kn-divider px-3 py-2 last:border-b-0">
      <div className="min-w-0">
        <p className="truncate text-fs-14 font-semibold">{r.name}{r.city ? ` · ${r.city}` : ""}<VerificationBadge status={r.verification_status} testId={`${testId}-badge-${r.id}`} /></p>
        <p className="text-fs-14 text-kn-text-2">{r.relasi ? `${relasiTeks(r)} · ${belanjaTeks(r)}`
          : [r.code, r.assigned_sales_name, r.status === "inactive" ? "Nonaktif" : ""].filter(Boolean).join(" · ")}</p>
      </div>
      {pakai && (
        <Button kecil jenis="utama" testId={`${testId}-pick-${r.id}`} onClick={() => { onPick?.(r); onTutup(); }}>Pilih</Button>
      )}
      {lepasKunci && !r.permintaan_pegang && (
        <Button kecil testId={`${testId}-ajukan-${r.id}`} onClick={() => onAjukanPegang(r)}>Ajukan pegang</Button>
      )}
      {lepasKunci && r.permintaan_pegang && !r.permintaan_pegang.milik_anda && (
        <Button kecil disabled title={`Diajukan ${r.permintaan_pegang.requested_by_name || "sales lain"}`} testId={`${testId}-menunggu-${r.id}`}>Menunggu keputusan</Button>
      )}
      {lepasKunci && r.permintaan_pegang?.milik_anda && (
        <Button kecil testId={`${testId}-batalkan-${r.id}`} onClick={() => onBatalkan(r)}>Batalkan permintaan</Button>
      )}
      {!pakai && !lepasKunci && (
        <Button kecil icon={Lock} disabled title={pesanTokoSalesLain(r)} testId={`${testId}-pick-${r.id}`}>terkunci</Button>
      )}
    </li>
  );
}

/**
 * PLB-T3 (spec §6.1, §6.4) — pemilih toko dengan pencarian di server. `onPick(row)` hanya untuk baris `bisa_pilih`
 * (baris itu membawa phone/addresses/sales_team/… sehingga checkout tidak perlu daftar pelanggan dasbor).
 * `value` = toko terpilih (objek `{id, name, …}`). Baris lepas terkunci (PLB-T8): `Ajukan pegang` membuka `ClaimRequestDialog`
 * (bawaan; `onAjukanPegang(row)` opsional menggantinya), `Menunggu keputusan` bila sudah ada permintaan, `Batalkan permintaan`
 * bila permintaan itu milik pengguna.
 * G5-D — `daftar` = pilih dari daftar pelanggan biasa (lihat `useTokoPicker`); `label` = mulai tertutup dengan teks itu
 * (dipakai di dalam formulir); `disabled` = tidak bisa diganti.
 */
export default function TokoPicker({ entityId = "", value = null, onPick, onClear, onAjukanPegang, compact = false, testId = "toko-picker",
  daftar = null, label = "", disabled = false }) {
  const [buka, setBuka] = useState(!value && !label);
  useEffect(() => { if (value?.id) setBuka(false); }, [value?.id]);   // nilai tiba dari luar (mis. dimuat terlambat)
  const { q, setQ, items, hasMore, loading, error, muatLagi, muatUlang } = useTokoPicker({ entityId, aktif: buka, daftar });
  const [ajukan, setAjukan] = useState(null);   // toko yang sedang diajukan pegang (dialog bawaan)
  const [info, setInfo] = useState("");
  const tutup = () => setBuka(false);
  const batalkan = async (r) => {
    try { await batalkanPermintaan(r.permintaan_pegang.id); setInfo("Permintaan pegang dibatalkan."); }
    catch (e) { setInfo(apiErrorText(e, "Permintaan belum bisa dibatalkan.")); }
    muatUlang();
  };
  return (
    <div data-testid={testId} className="relative text-fs-14">
      {value && !buka ? (
        <div className="flex min-h-touch items-center justify-between gap-2 rounded-lg border border-kn-divider bg-kn-surface py-1 pl-3 pr-1">
          <span data-testid={`${testId}-value`} className="truncate font-semibold">{value.name}{value.city ? ` · ${value.city}` : ""}</span>
          <span className="flex shrink-0 items-center">
            {!disabled && <Button jenis="teks" kecil testId={`${testId}-change`} onClick={() => setBuka(true)}>Ganti</Button>}
            {onClear && !disabled && <IconButton icon={X} label="Kosongkan pelanggan" testId={`${testId}-clear`} onClick={onClear} />}
          </span>
        </div>
      ) : !buka ? (
        <button type="button" disabled={disabled} data-testid={`${testId}-open`} onClick={() => setBuka(true)}
          className="field flex w-full items-center gap-2 text-left text-kn-text-2 disabled:opacity-50"><Search size={16} aria-hidden="true" /> {label}</button>
      ) : (
        <div className={`rounded-lg border border-kn-divider bg-kn-surface ${compact ? "absolute left-0 top-0 z-30 w-[380px] max-w-[calc(100vw-32px)] shadow-lg" : ""}`}>
          <div className="flex min-h-touch items-center gap-2 border-b border-kn-divider pl-3 pr-1">
            <Search size={16} className="shrink-0 text-kn-text-2" aria-hidden="true" />
            <input data-testid={`${testId}-search`} aria-label="Cari toko" autoFocus={Boolean(label)} className="min-h-touch w-full min-w-0 bg-transparent text-fs-16 outline-none md:text-fs-14" value={q} autoComplete="off"
              placeholder="Cari nama toko, kode, kota, atau HP" onChange={(e) => setQ(e.target.value)} />
            {(value || label) && <Button jenis="teks" kecil testId={`${testId}-close`} onClick={tutup}>Tutup</Button>}
          </div>
          <ErrorNotice message={error} onRetry={muatUlang} testId={`${testId}-error`} />
          <ul className="max-h-72 overflow-auto" data-testid={`${testId}-list`}>
            {items.map((r) => <Baris key={r.id} r={r} testId={testId} onPick={onPick} onAjukanPegang={onAjukanPegang || setAjukan} onBatalkan={batalkan} onTutup={tutup} />)}
          </ul>
          {!loading && !error && items.length === 0 && <p className="px-3 py-3 text-kn-text-2" data-testid={`${testId}-empty`}>Tidak ada toko yang cocok.</p>}
          {info && <p role="status" className="px-3 py-2 text-kn-success-text" data-testid={`${testId}-info`}>{info}</p>}
          {loading && <p className="px-3 py-2 text-kn-text-2">Memuat…</p>}
          {hasMore && !loading && <Button jenis="teks" className="w-full" testId={`${testId}-more`} onClick={muatLagi}>Muat lagi</Button>}
        </div>
      )}
      {ajukan && (
        <ClaimRequestDialog toko={ajukan} testId={`${testId}-claim`} onClose={() => setAjukan(null)}
          onStale={muatUlang} onDone={(msg) => { setAjukan(null); setInfo(msg); muatUlang(); }} />
      )}
    </div>
  );
}
