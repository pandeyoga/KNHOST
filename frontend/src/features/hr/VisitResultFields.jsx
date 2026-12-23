/**
 * Hasil kunjungan sales — SATU sumber isian untuk komputer (`MyVisitsPanel`) dan HP (`MobileVisits`). G1-C: dulu HP selalu
 * mengirim "Lainnya" tanpa bertanya. Daftar hasil & warna lencana dari server (enum `visit_outcome`).
 *
 * `value` = { outcome, linked_so_id, notes } · `onChange(patch)` · `visit` = kunjungan yang sedang berjalan ·
 * `touch` = tombol besar untuk HP · `testIdPrefix`.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import useDomainEnums from "../../hooks/useDomainEnums";
import { formatCurrency, formatDate } from "../../utils/formatters";

export const HASIL_KOSONG = { outcome: "", linked_so_id: "", notes: "" };

/** Isian yang dikirim saat selesai; pesanan hanya ikut bila hasilnya memang pesanan. */
export const isiHasil = (v, items) => ({
  outcome: v.outcome, notes: v.notes.trim(),
  linked_so_id: items.find((x) => x.value === v.outcome)?.asks_order ? v.linked_so_id.trim() : "",
});

export function VisitOutcomePill({ visit }) {
  const { items } = useDomainEnums();
  const hit = items("visit_outcome").find((x) => x.value === visit.outcome);
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <span className={`status-pill ${hit?.pill || "pill-muted"}`}>{hit?.label || visit.outcome || "—"}</span>
      {visit.linked_so_id && <span className="text-[10.5px] text-[#6B6B73]">{visit.linked_so_number || visit.linked_so_id}</span>}
    </span>
  );
}

export default function VisitResultFields({ value, onChange, visit, touch = false, testIdPrefix = "checkout" }) {
  const { items, options, error, reload } = useDomainEnums();
  const [orders, setOrders] = useState(null);     // null = tidak bisa dimuat (sinyal, tanpa data pelanggan) → ketik nomor
  const tanyaPesanan = Boolean(items("visit_outcome").find((x) => x.value === value.outcome)?.asks_order);
  const cid = visit?.customer_id || "";
  useEffect(() => {
    setOrders(null);
    if (!tanyaPesanan || !cid) return undefined;
    let hidup = true;
    axios.get(`${API}/sales-orders`, { params: { customer_id: cid, page: 1, page_size: 50 } })
      .then((r) => { if (hidup) setOrders(r.data?.items || []); }).catch(() => {});
    return () => { hidup = false; };
  }, [tanyaPesanan, cid]);
  const kelas = touch ? "field min-h-[44px] w-full text-[16px]" : "field w-full";
  return (
    <div className="grid gap-2" data-testid={`${testIdPrefix}-result`}>
      <div role="group" aria-label="Hasil kunjungan" className="grid gap-1">
        <span className="field-label">Hasil kunjungan *</span>
        {error && <p className="text-[12px] text-[#C0392B]" data-testid={`${testIdPrefix}-outcome-error`}>Daftar hasil belum termuat. <button type="button" className="min-h-[44px] font-semibold underline" onClick={reload}>Muat ulang</button></p>}
        {touch ? (
          <div className="grid grid-cols-2 gap-1.5">
            {items("visit_outcome").map((o) => (
              <button type="button" key={o.value} aria-pressed={value.outcome === o.value} onClick={() => onChange({ outcome: o.value })}
                data-testid={`${testIdPrefix}-outcome-${o.value}`}
                className={`min-h-[44px] rounded-xl border px-3 text-[13px] font-semibold ${value.outcome === o.value ? "border-[#0058CC] bg-[#0058CC] text-white" : "border-[#E5E5EA] bg-white text-[#3A3A3C]"}`}>{o.label}</button>
            ))}
          </div>
        ) : (
          <KNSelect data-testid={`${testIdPrefix}-outcome`} aria-label="Hasil kunjungan" className={kelas} placeholder="Pilih hasil"
            value={value.outcome} onValueChange={(v) => onChange({ outcome: v })} options={options("visit_outcome")} />
        )}
      </div>
      {tanyaPesanan && (
        <label className="grid gap-1">
          <span className="field-label">Pesanan yang dihasilkan</span>
          {orders === null ? (
            <input className={kelas} value={value.linked_so_id} onChange={(e) => onChange({ linked_so_id: e.target.value })}
              placeholder="Nomor pesanan (boleh dikosongkan bila belum dibuat)" data-testid={`${testIdPrefix}-linked-so-text`} />
          ) : (
            <KNSelect data-testid={`${testIdPrefix}-linked-so`} aria-label="Pesanan yang dihasilkan" className={kelas} searchable
              value={value.linked_so_id} onValueChange={(v) => onChange({ linked_so_id: v })} emptyText="Belum ada pesanan pelanggan ini"
              options={[{ value: "", label: "Belum dibuat" }, ...orders.map((o) => ({ value: o.id,
                label: `${o.number} · ${formatDate(o.created_at)} · ${formatCurrency(o.grand_total ?? o.total_amount)}` }))]} />
          )}
        </label>
      )}
      <label className="grid gap-1">
        <span className="field-label">Catatan hasil</span>
        <textarea rows={2} className={kelas} value={value.notes} onChange={(e) => onChange({ notes: e.target.value })}
          placeholder="cth: minta contoh warna baru, dihubungi lagi Senin" data-testid={`${testIdPrefix}-notes`} />
      </label>
    </div>
  );
}
