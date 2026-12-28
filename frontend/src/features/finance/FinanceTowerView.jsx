/**
 * FinanceTowerView (FINANCE) — Dashboard Keuangan terpadu (Control Tower).
 * KPI posisi kas/AR/AP/modal kerja + Laba-Rugi MTD/YTD + tren + aging + rasio.
 * Sumber: /api/finance/tower. Panel dipisah ke FinanceTowerParts.jsx.
 * PK-16 — banner PT (`scope_meta`); gagal memuat → data dikosongkan (bukan "belum ada data").
 * PK-41 (RP-09) — kartu Piutang memecah "tercatat · belum dikirim"; Modal Kerja = kas + piutang TERCATAT − hutang
 * (keterangan dari server `working_capital_basis`).
 * Pola UI 16 Nov (masukan pemilik M32) — SEMUA kartu angka bertujuan: Modal Kerja → Neraca, rasio → Laba-Rugi/Neraca,
 * umur & terbesar → Piutang / Tagihan Pemasok (nama → kartu pelanggan/pemasok), rincian kas → Rekening & Saldo.
 * Kalimat dasar perhitungan (dulu paragraf kaki halaman) pindah ke ikon ? di baris periode.
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useState } from "react";
import { RefreshCw, Wallet, Users, Truck, Coins } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import { useAppNav } from "../../context/AppNavContext";
import { IconButton } from "../../components/Button";
import { HelpTip } from "../../components/ListPageParts";
import ListToolbar from "../../components/ListToolbar";
import { formatDate } from "../../utils/formatters";
import { FC, entityParam, KpiCard, EmptyState, formatCurrency } from "./financeShared";
import {
  MonthlyTrendPanel, RatiosStrip, ArAgingPanel, ApAgingPanel,
  TopArPanel, TopApPanel, CashPanel, PlYtdCard,
} from "./FinanceTowerParts";

// Dulu paragraf permanen di kaki dasbor (pola UI §1.4: penjelasan di ikon ?).
export const TEKS_DASAR_DASBOR = "Semua angka dihitung sampai hari ini dengan cara yang sama seperti Laporan Keuangan, tanpa "
  + "jurnal penutup tahun. Rincian laba rugi, neraca, dan arus kas ada di Laporan Keuangan. Klik kartu atau tautan panel "
  + "untuk membuka daftar sumber angkanya.";

export default function FinanceTowerView({ selectedEntity, currentUser }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const res = await axios.get(`${API}/finance/tower`, { params: { ...entityParam(selectedEntity) } });
      setData(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat dashboard keuangan."));
      setData(null);   // PK-16 (RP-04) — tidak ada angka dari permintaan sebelumnya
    } finally { setLoading(false); }
  }, [selectedEntity]);

  useEffect(() => { load(); }, [load]);

  const ytd = data?.pl?.ytd || {};
  const mtd = data?.pl?.mtd || {};
  // PK-44 (IA-11) — kartu angka membuka layar sumbernya; bilah "← Kembali ke Dasbor Keuangan" lewat `preset.from`.
  // Tautan hanya bila peran boleh membuka layarnya. M32 — Modal Kerja kini juga bertautan (Neraca: aset & kewajiban
  // lancar), begitu pula rasio & panel di bawahnya.
  const { go, canOpen } = useAppNav();
  const tujuan = (view, preset = {}) => (canOpen(view)
    ? () => go(view, { preset: { ...preset, from: { view: "finance-tower" } } }) : undefined);
  const laporan = (tab) => tujuan("financial-statements", { tab });
  const perms = currentUser?.permissions;

  return (
    <div data-testid="finance-tower-view">
      <ListToolbar actions={<IconButton icon={RefreshCw} label="Muat ulang" testId="tower-refresh" onClick={load} />}>
        <div className="flex items-center gap-1 text-fs-13 text-kn-text-2" data-testid="tower-period">
          <span>{data?.as_of ? <>Sampai <b className="text-kn-text">{formatDate(data.as_of)}</b></>
            : data?.period?.year ? <>Tahun <b className="text-kn-text">{data.period.year}</b></> : "Tahun berjalan"}</span>
          <HelpTip text={TEKS_DASAR_DASBOR} testId="tower-help" label="Dasar angka dasbor" />
        </div>
      </ListToolbar>
      <EntityScopeBanner meta={data?.scope_meta} />

      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="tower-error" />

      {loading ? (
        <div className="grid gap-3" data-testid="tower-loading">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">{[0, 1, 2, 3].map((i) => <div key={i} className="h-20 bg-kn-neutral-soft rounded-xl animate-pulse" />)}</div>
          <div className="h-[280px] bg-kn-neutral-soft rounded-xl animate-pulse" />
        </div>
      ) : !data && error ? null /* PK-16 — gagal memuat: hanya galat + "Coba lagi" */ : !data ? (
        /* FASE P5 — dulu `null`: seluruh dasbor keuangan menjadi HALAMAN KOSONG tanpa
           satu kalimat pun. Pengguna tak bisa membedakan "belum ada data" dari "gagal
           memuat" — padahal bilah galat di atas hanya muncul bila ada exception. */
        <EmptyState icon={Wallet} testId="tower-empty"
          title="Belum ada data keuangan untuk badan usaha ini"
          hint="Angka muncul setelah ada jurnal, kas, piutang, atau hutang tercatat pada periode berjalan." />
      ) : (
        <>
          {/* Baris KPI likuiditas */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-3">
            {/* Keputusan pemilik K-01/K-02 (26 Okt) — label sumber di tiap kartu: kas = saldo buku besar akun kas+bank
                (angka utama "Kas & Bank"); piutang = sub-buku dokumen belum lunas, semua pelanggan (= layar Piutang). */}
            <KpiCard testId="tower-kpi-cash" label="Kas dan bank" value={formatCurrency(data.cash?.total)} icon={Wallet} accent={FC.cash} tone="text-kn-action" sub="Saldo buku besar"
              onClick={tujuan("bank-accounts")} actionLabel="Buka Rekening & Saldo" />
            <KpiCard testId="tower-kpi-ar" label="Piutang" value={formatCurrency(data.ar?.outstanding)} icon={Users} accent={FC.revenue} tone="text-kn-success-text" sub={`tercatat ${formatCurrency(data.ar?.ar_ledger || 0)} · belum dikirim ${formatCurrency(data.ar?.exposure || 0)}`}
              onClick={tujuan("ar-aging")} actionLabel="Buka Piutang" />
            <KpiCard testId="tower-kpi-ap" label="Hutang" value={formatCurrency(data.ap?.outstanding)} icon={Truck} accent={FC.expense} tone="text-kn-danger-text"
              onClick={tujuan("vendor-bills")} actionLabel="Buka Tagihan Pemasok" />
            <KpiCard testId="tower-kpi-wc" label="Modal kerja" value={formatCurrency(data.working_capital)} icon={Coins} accent={FC.purple} tone={(data.working_capital ?? 0) >= 0 ? "text-kn-action" : "text-kn-danger-text"} sub={data.working_capital_basis || "Kas + piutang tercatat − hutang"}
              onClick={laporan("bs")} actionLabel="Buka Neraca" />
          </div>

          {/* Fase 3 · P4 (D-10) — dulu 4 kartu KPI Laba-Rugi (Pendapatan/Laba/Marjin Bersih/Pendapatan bulan ini);
              Marjin Bersih juga tampil di Rasio dan Posisi Kas juga di panel kas → angka ganda di satu layar.
              Kini satu kartu ringkas + "Rincian di Laporan Keuangan →"; Marjin Bersih hanya di Rasio. */}
          <div className="mb-3"><PlYtdCard ytd={ytd} mtd={mtd} year={data?.period?.year} /></div>

          <div className="grid lg:grid-cols-3 gap-3 mb-3">
            <div className="lg:col-span-2"><MonthlyTrendPanel monthly={data.monthly} /></div>
            <CashPanel cash={data.cash} onOpen={tujuan("bank-accounts")} />
          </div>

          <div className="mb-3"><RatiosStrip ratios={data.ratios} openReport={laporan} /></div>

          <div className="grid lg:grid-cols-2 gap-3 mb-3">
            <ArAgingPanel ar={data.ar} onOpen={tujuan("ar-aging")} />
            <ApAgingPanel ap={data.ap} onOpen={tujuan("vendor-bills")} />
          </div>

          <div className="grid lg:grid-cols-2 gap-3">
            <TopArPanel ar={data.ar} onOpen={tujuan("ar-aging")} perms={perms} />
            <TopApPanel ap={data.ap} onOpen={tujuan("vendor-bills")} perms={perms} />
          </div>
        </>
      )}
    </div>
  );
}
