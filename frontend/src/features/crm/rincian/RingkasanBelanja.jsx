/**
 * RingkasanBelanja (G5-C, S15) — ringkasan belanja satu pelanggan, sama di komputer dan HP: nilai 12 bulan terakhir,
 * kapan terakhir beli, rata-rata, jatuh tempo berikutnya, belanja per bulan, dan barang yang sering dibeli dengan tombol
 * "Pesan lagi". Isinya dari `GET /customers/{id}/card/summary`; bagian tanpa izin tiba kosong dan tidak digambar.
 * Nilai yang disembunyikan tiba sebagai "••••" → batangnya memakai jumlah pesanan, nilainya tetap "Rp ••••".
 */
import { useCallback, useEffect, useState } from "react";
import { RotateCcw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { AngkaPendukung, Kotak, Pesan } from "../../../components/Kotak";
import useIsMobile from "../../../hooks/useIsMobile";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import Perubahan from "../../sales/dashboard/Perubahan";

const hariLalu = (n) => (n <= 0 ? "hari ini" : `${formatQty(n)} hari lalu`);
const angkaAsli = (v) => typeof v === "number";

/** Belanja per bulan: satu batang per bulan; batang yang ditekan (bawaan: bulan terakhir yang ada pesanannya) dibacakan di
 *  atasnya, jadi angkanya terbaca juga di HP. Di komputer cukup diarahkan; saat keluar kembali ke yang ditekan. */
function BelanjaBulanan({ bulan }) {
  const akhir = bulan.reduce((n, b, i) => (b.jumlah ? i : n), bulan.length - 1);
  const [tekan, setTekan] = useState(akhir);
  const [sorot, setSorot] = useState(null);
  const pilih = sorot ?? tekan;
  const ukur = (b) => (angkaAsli(b.nilai) ? b.nilai : b.jumlah);
  const maks = Math.max(...bulan.map(ukur), 1);
  const b = bulan[pilih] || bulan[bulan.length - 1];
  return (
    <div data-testid="customer-belanja-bulanan">
      <p className="text-fs-13 text-kn-text" aria-live="polite" data-testid="customer-belanja-bulan-terpilih">
        <b>{b.label}</b> · {b.jumlah ? `${formatCurrency(b.nilai)} dari ${formatQty(b.jumlah)} pesanan` : "tidak ada pesanan"}
      </p>
      <div className="mt-1 flex h-28 items-stretch border-b border-kn-divider" onMouseLeave={() => setSorot(null)}>
        {bulan.map((x, i) => (
          <button key={x.bulan} type="button" onClick={() => { setTekan(i); setSorot(null); }} onMouseEnter={() => setSorot(i)}
            aria-pressed={i === pilih} data-testid={`customer-belanja-bulan-${x.bulan}`}
            aria-label={`${x.label}: ${x.jumlah ? `${formatCurrency(x.nilai)}, ${x.jumlah} pesanan` : "tidak ada pesanan"}`}
            className="flex min-w-0 flex-1 items-end justify-center px-px">
            <span className={`block w-full max-w-8 rounded-t bg-kn-action ${i === pilih ? "" : "opacity-40"}`}
              style={{ height: x.jumlah ? `${Math.max((ukur(x) / maks) * 100, 3)}%` : 0 }} />
          </button>
        ))}
      </div>
      <div className="flex text-fs-12 text-kn-text-2" aria-hidden="true">
        {bulan.map((x) => <span key={x.bulan} className="min-w-0 flex-1 text-center">{x.label.slice(0, 3)}</span>)}
      </div>
    </div>
  );
}

export function BarangSering({ rows, onPesanLagi, testId = "customer-belanja-barang" }) {
  return (
    <ul className="divide-y divide-kn-divider" data-testid={testId}>
      {rows.map((r) => (
        <li key={r.product_id} className="flex min-w-0 items-center gap-2 py-2" data-testid={`${testId}-${r.product_id}`}>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-fs-13 font-semibold text-kn-text" title={r.product_name}>{r.product_name || r.sku}</span>
            <span className="block text-fs-12 text-kn-text-2">
              {formatQty(r.kali)} kali · {formatQty(r.jumlah)} {r.satuan} · terakhir {formatDate(r.terakhir)}
            </span>
          </span>
          {onPesanLagi && (r.bisa_dipesan
            ? <Button kecil icon={RotateCcw} testId={`${testId}-pesan-${r.product_id}`} onClick={() => onPesanLagi(r)}>Pesan lagi</Button>
            : <span className="shrink-0 text-fs-12 text-kn-text-2">Sudah tidak dijual</span>)}
        </li>
      ))}
    </ul>
  );
}

export default function RingkasanBelanja({ customerId, selectedEntity, onPesanLagi, onLihatBarang }) {
  const hp = useIsMobile(640);
  const pt = selectedEntity && selectedEntity !== "all" ? selectedEntity : "";
  const [st, setSt] = useState({ data: null, error: "" });
  const muat = useCallback(async () => {
    try {
      const r = await axios.get(`${API}/customers/${customerId}/card/summary`, { params: pt ? { entity_id: pt } : {} });
      setSt({ data: r.data || {}, error: "" });
    } catch (e) { setSt({ data: null, error: apiErrorText(e, "Ringkasan belanja belum bisa dimuat.") }); }
  }, [customerId, pt]);
  useEffect(() => { muat(); }, [muat]);
  if (st.error) return <ErrorNotice message={st.error} onRetry={muat} testId="customer-belanja-galat" />;
  if (!st.data) return <Kotak judul="Belanja" testId="customer-belanja"><Pesan>Memuat ringkasan belanja…</Pesan></Kotak>;
  const { belanja: b, tagihan: t, barang = [] } = st.data;
  if (!b && !t?.lewat_sejak && !t?.berikutnya) return null;
  const banding = b && angkaAsli(b.nilai) && Number(b.nilai_sebelumnya) > 0
    ? ((b.nilai - b.nilai_sebelumnya) / b.nilai_sebelumnya) * 100 : undefined;
  const adaBulan = (b?.bulan || []).some((x) => x.jumlah);
  return (
    <Kotak judul="Belanja" bantuan={b?.keterangan} testId="customer-belanja">
      <AngkaPendukung testId="customer-belanja-angka" items={[
        b && { nama: "12 bulan terakhir", nilai: formatCurrency(b.nilai), testId: "customer-belanja-nilai",
          ket: <>{formatQty(b.jumlah)} pesanan{banding !== undefined && <> · <Perubahan pct={banding} /></>}</> },
        b && { nama: "Terakhir beli", nilai: b.terakhir ? formatDate(b.terakhir.tanggal) : "Belum pernah", testId: "customer-belanja-terakhir",
          ket: b.terakhir ? `${hariLalu(b.terakhir.hari)} · ${b.terakhir.number}` : "" },
        b && b.jumlah > 0 && { nama: "Rata-rata per pesanan", nilai: formatCurrency(b.rata_rata), testId: "customer-belanja-rata" },
        // Jumlah belum lunas tidak diulang di sini: kepala kartu sudah menulisnya (termasuk pesanan yang jadwalnya belum terbit).
        t?.lewat_sejak && { nama: "Lewat tempo sejak", nilai: <span className="text-kn-danger-text">{formatDate(t.lewat_sejak)}</span>,
          ket: formatCurrency(t.lewat), testId: "customer-belanja-lewat" },
        t?.berikutnya && { nama: "Jatuh tempo berikutnya", nilai: formatDate(t.berikutnya), ket: formatCurrency(t.berikutnya_jumlah),
          testId: "customer-belanja-tempo" },
      ]} />
      {b && (
        <div className="mt-4 grid gap-x-8 gap-y-4 lg:grid-cols-2">
          <div className="min-w-0">
            <h3 className="mb-1 text-fs-13 font-semibold text-kn-text">Belanja per bulan</h3>
            {adaBulan ? <BelanjaBulanan bulan={b.bulan} /> : <Pesan>Belum ada pesanan dalam 12 bulan terakhir.</Pesan>}
          </div>
          <div className="min-w-0">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-fs-13 font-semibold text-kn-text">Barang yang sering dibeli</h3>
              {onLihatBarang && st.data.barang_semua > barang.length && (
                <Button jenis="teks" kecil onClick={onLihatBarang} testId="customer-belanja-semua-barang">Lihat semua ({st.data.barang_semua})</Button>
              )}
            </div>
            {barang.length ? <BarangSering rows={hp ? barang.slice(0, 3) : barang} onPesanLagi={onPesanLagi} /> : <Pesan>Belum ada barang yang dibeli.</Pesan>}
          </div>
        </div>
      )}
    </Kotak>
  );
}
