/**
 * KeadaanPesanan — pekerjaan yang sedang berjalan: berapa pesanan di tiap tahap dan mana yang perlu ditindaklanjuti.
 * Hitungannya sama dengan daftar Pesanan (semua tanggal, tanpa pesanan sample), jadi TIDAK mengikuti tanggal di atas.
 */
import { useEffect, useState } from "react";
import { ChevronRight } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { formatQty } from "../../../utils/formatters";
import { ORDER_STAGES } from "../../orders/orderListParts";
import { rupiah } from "./penjualanApi";

function useGet(url, aktif) {
  const [st, setSt] = useState({ data: null, error: null });
  const [ulang, setUlang] = useState(0);
  useEffect(() => {
    if (!aktif) return undefined;
    let hidup = true;
    axios.get(`${API}${url}`).then((r) => { if (hidup) setSt({ data: r.data, error: null }); })
      .catch((e) => { if (hidup) setSt({ data: null, error: e }); });
    return () => { hidup = false; };
  }, [url, aktif, ulang]);
  return { ...st, muatUlang: () => setUlang((n) => n + 1) };
}

function Tahap({ label, n, maks, onClick, testId }) {
  const isi = (
    <>
      <span className="w-24 shrink-0 text-left text-fs-13 text-kn-text">{label}</span>
      <span className="h-3 min-w-0 flex-1" aria-hidden="true">
        <span className="block h-full rounded-r bg-kn-action" style={{ width: `${maks ? Math.max(n ? 1 : 0, (n / maks) * 100) : 0}%` }} />
      </span>
      <b className="w-14 shrink-0 text-right text-fs-13 tabular-nums text-kn-text">{formatQty(n)}</b>
      {onClick && <ChevronRight size={14} className="shrink-0 text-kn-text-2" aria-hidden="true" />}
    </>
  );
  return onClick
    ? <button type="button" className="kn-baris-klik" onClick={onClick} data-testid={testId}>{isi}</button>
    : <div className="flex min-h-9 items-center gap-2 px-1" data-testid={testId}>{isi}</div>;
}

export default function KeadaanPesanan({ milikSendiri = false, onTahap, onPesanan }) {
  const { data: d, error, muatUlang } = useGet("/sales-orders/stats/summary", true);
  const { data: t } = useGet("/sales/order-dashboard", milikSendiri);
  if (error) return <ErrorNotice message={error} onRetry={muatUlang} />;
  if (!d) return null;
  const by = d.by_status || {};
  const tahap = ORDER_STAGES.filter((s) => s.key !== "all")
    .map((s) => ({ ...s, n: s.statuses.reduce((n, k) => n + Number(by[k]?.count || 0), 0) }));
  const maks = Math.max(0, ...tahap.map((s) => s.n));
  const perlu = t?.action_needed || [];
  return (
    <section className="grid gap-4 border-t border-kn-divider pt-4 lg:grid-cols-2" aria-label="Keadaan pesanan" data-testid="penjualan-keadaan">
      <div className="min-w-0">
        <h2 className="text-fs-15 font-semibold text-kn-text">Keadaan pesanan sekarang</h2>
        <p className="mb-2 text-fs-12 text-kn-text-2">Semua tanggal, tanpa pesanan sample. Sama dengan daftar Pesanan.</p>
        {tahap.map((s) => (
          <Tahap key={s.key} label={s.label} n={s.n} maks={maks} testId={`penjualan-tahap-${s.testKey}`}
            onClick={onTahap ? () => onTahap({ stage: s.key }) : undefined} />
        ))}
      </div>
      <div className="min-w-0">
        <h2 className="text-fs-15 font-semibold text-kn-text">Perlu tindakan</h2>
        <div className="mt-2 flex flex-col">
          <Perlu label="Menunggu persetujuan" n={Number(d.pending_count || 0)} testId="penjualan-perlu-persetujuan"
            onClick={onTahap ? () => onTahap({ stage: ORDER_STAGES[1].key, status: "waiting_approval" }) : undefined} />
          <Perlu label={`Barang yang ditahan lepas dalam ${d.expiring_soon_hours ?? 24} jam`} n={Number(d.expiring_soon_count || 0)}
            testId="penjualan-perlu-lepas" onClick={onTahap ? () => onTahap({ stage: ORDER_STAGES[1].key, status: "reserved" }) : undefined} />
        </div>
        {perlu.length > 0 && (
          <ul className="mt-2 flex flex-col" data-testid="penjualan-perlu-daftar">
            {perlu.map((a) => (
              <li key={a.order_id} className="border-t border-kn-divider">
                <button type="button" className="kn-baris-klik"
                  onClick={() => onPesanan?.({ so_id: a.order_id, nomor: a.number })} data-testid={`penjualan-perlu-${a.order_id}`}>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-fs-13 font-semibold text-kn-text">{a.number} {a.customer_name}</span>
                    <span className="block text-fs-12 text-kn-text-2">{a.reason}, {rupiah(a.amount)} termasuk PPN</span>
                  </span>
                  <ChevronRight size={14} className="shrink-0 text-kn-text-2" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
        {t && t.action_total > perlu.length && (
          <p className="mt-1 text-fs-12 text-kn-text-2">{formatQty(perlu.length)} dari {formatQty(t.action_total)} pesanan milik Anda.</p>
        )}
      </div>
    </section>
  );
}

function Perlu({ label, n, onClick, testId }) {
  return (
    <div className="flex min-h-9 items-center gap-2 px-1 text-fs-13 text-kn-text" data-testid={testId}>
      <span className="min-w-0 flex-1">{label}</span>
      <b className="tabular-nums">{formatQty(n)}</b>
      {onClick && n > 0 && <Button jenis="teks" kecil onClick={onClick} testId={`${testId}-buka`}>Lihat</Button>}
    </div>
  );
}
