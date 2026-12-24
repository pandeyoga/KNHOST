import { useEffect, useState } from "react";
import { Lock, Search, X } from "lucide-react";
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
    <li data-testid={`${testId}-row-${r.id}`} className="flex items-center justify-between gap-2 border-b border-[#EFF0F2] px-2.5 py-1.5 last:border-b-0">
      <div className="min-w-0">
        <p className="truncate text-[12.5px] font-semibold">{r.name}{r.city ? ` · ${r.city}` : ""}<VerificationBadge status={r.verification_status} testId={`${testId}-badge-${r.id}`} /></p>
        <p className="truncate text-[11px] text-[#6B6B73]">{r.relasi ? `${relasiTeks(r)} · ${belanjaTeks(r)}`
          : [r.code, r.assigned_sales_name, r.status === "inactive" ? "Nonaktif" : ""].filter(Boolean).join(" · ")}</p>
      </div>
      {pakai && (
        <button type="button" className="primary-button !py-1 text-[11.5px]" data-testid={`${testId}-pick-${r.id}`}
          onClick={() => { onPick?.(r); onTutup(); }}>Pilih</button>
      )}
      {lepasKunci && !r.permintaan_pegang && (
        <button type="button" className="secondary-button !py-1 text-[11.5px]" data-testid={`${testId}-ajukan-${r.id}`}
          onClick={() => onAjukanPegang(r)}>Ajukan pegang</button>
      )}
      {lepasKunci && r.permintaan_pegang && !r.permintaan_pegang.milik_anda && (
        <button type="button" disabled title={`Diajukan ${r.permintaan_pegang.requested_by_name || "sales lain"}`}
          className="secondary-button !py-1 text-[11.5px] opacity-60" data-testid={`${testId}-menunggu-${r.id}`}>Menunggu keputusan</button>
      )}
      {lepasKunci && r.permintaan_pegang?.milik_anda && (
        <button type="button" className="secondary-button !py-1 text-[11.5px]" data-testid={`${testId}-batalkan-${r.id}`}
          onClick={() => onBatalkan(r)}>Batalkan permintaan</button>
      )}
      {!pakai && !lepasKunci && (
        <button type="button" disabled title={pesanTokoSalesLain(r)} className="secondary-button !py-1 text-[11.5px] opacity-60"
          data-testid={`${testId}-pick-${r.id}`}><Lock size={11} /> terkunci</button>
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
    <div data-testid={testId} className={`relative ${compact ? "text-[12px]" : ""}`}>
      {value && !buka ? (
        <div className="flex items-center justify-between gap-2 rounded-md border border-[#E5E5EA] bg-white px-2.5 py-1.5">
          <span data-testid={`${testId}-value`} className="truncate text-[12.5px] font-semibold">{value.name}{value.city ? ` · ${value.city}` : ""}</span>
          <span className="flex shrink-0 items-center gap-1.5">
            {!disabled && <button type="button" className="link-button text-[11.5px]" data-testid={`${testId}-change`} onClick={() => setBuka(true)}>Ganti</button>}
            {onClear && !disabled && <button type="button" aria-label="Kosongkan pelanggan" className="text-[#8E8E93]" data-testid={`${testId}-clear`} onClick={onClear}><X size={13} /></button>}
          </span>
        </div>
      ) : !buka ? (
        <button type="button" disabled={disabled} data-testid={`${testId}-open`} onClick={() => setBuka(true)}
          className="field flex w-full items-center gap-2 text-left text-kn-text-2 disabled:opacity-50"><Search size={13} /> {label}</button>
      ) : (
        <div className={`rounded-md border border-[#E5E5EA] bg-white ${compact ? "absolute left-0 top-0 z-30 w-[380px] shadow-lg" : ""}`}>
          <div className="flex items-center gap-1.5 border-b border-[#EFF0F2] px-2.5 py-1.5">
            <Search size={13} className="text-[#8E8E93]" />
            <input data-testid={`${testId}-search`} autoFocus={Boolean(label)} className="w-full bg-transparent text-[12.5px] outline-none" value={q} autoComplete="off"
              placeholder="Cari nama toko, kode, kota, atau HP" onChange={(e) => setQ(e.target.value)} />
            {(value || label) && <button type="button" className="link-button text-[11.5px]" data-testid={`${testId}-close`} onClick={tutup}>Tutup</button>}
          </div>
          {error && <p role="alert" className="px-2.5 py-1.5 text-[11.5px] text-[#B23B14]" data-testid={`${testId}-error`}>{error}</p>}
          <ul className="max-h-64 overflow-auto" data-testid={`${testId}-list`}>
            {items.map((r) => <Baris key={r.id} r={r} testId={testId} onPick={onPick} onAjukanPegang={onAjukanPegang || setAjukan} onBatalkan={batalkan} onTutup={tutup} />)}
          </ul>
          {!loading && !error && items.length === 0 && <p className="px-2.5 py-2 text-[11.5px] text-[#6B6B73]" data-testid={`${testId}-empty`}>Tidak ada toko yang cocok.</p>}
          {info && <p role="status" className="px-2.5 py-1.5 text-[11.5px] text-[#1E7B3F]" data-testid={`${testId}-info`}>{info}</p>}
          {loading && <p className="px-2.5 py-1.5 text-[11px] text-[#8E8E93]">Memuat…</p>}
          {hasMore && !loading && (
            <button type="button" className="link-button w-full py-1.5 text-[11.5px]" data-testid={`${testId}-more`} onClick={muatLagi}>Muat lagi</button>
          )}
        </div>
      )}
      {ajukan && (
        <ClaimRequestDialog toko={ajukan} testId={`${testId}-claim`} onClose={() => setAjukan(null)}
          onStale={muatUlang} onDone={(msg) => { setAjukan(null); setInfo(msg); muatUlang(); }} />
      )}
    </div>
  );
}
