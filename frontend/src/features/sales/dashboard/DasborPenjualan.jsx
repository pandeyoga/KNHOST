/**
 * DasborPenjualan (G5-A) — satu layar penjualan untuk komputer dan HP: enam kartu angka, grafik dengan pembanding,
 * rincian menurut pelanggan/barang/kota/sales, daftar pesanan pembentuk angka, dan unduhan Excel/PDF. Semua bagian
 * memakai saringan yang sama. "Pesanan" dan "Terkirim" = `services/definisi_penjualan.py`; layar ini tidak menghitung.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import ExportMenu from "../../../components/ExportMenu";
import { useAppNav } from "../../../context/AppNavContext";
import { API } from "../../../services/apiClient";
import { can } from "../../../config/roles";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import { kirimMuatUlang } from "../../../utils/refreshSignal";
import DokumenPenjualan from "./DokumenPenjualan";
import GrafikPenjualan from "./GrafikPenjualan";
import KartuPenjualan from "./KartuPenjualan";
import KeadaanPesanan from "./KeadaanPesanan";
import RincianPenjualan from "./RincianPenjualan";
import SaringanPenjualan from "./SaringanPenjualan";
import { FORMAT_UNDUH, SARINGAN_AWAL, galatTanggal, kueri, rupiah, ubahSaringan, useAmbil } from "./penjualanApi";

// Pilihan terakhir pengguna ini selama aplikasi terbuka: membuka pesanan lalu kembali tidak mengulang saringan.
const INGAT = { pengguna: null, isi: null };
export const lupakanSaringan = () => { INGAT.pengguna = null; INGAT.isi = null; };

const AWAL = { saringan: SARINGAN_AWAL, ukuran: "pesanan", butir: "", belah: "pelanggan" };

export default function DasborPenjualan({ user, onOpenOrder }) {
  const { previewsEnabled, openDocPreview, canOpen, go } = useAppNav();
  const [st, setSt] = useState(() => (INGAT.pengguna === (user?.id || "") && INGAT.isi) || AWAL);
  const [buka, setBuka] = useState(null);
  const rincianRef = useRef(null);
  const ubah = useCallback((u) => setSt((s) => {
    const baru = { ...s, ...u };
    INGAT.pengguna = user?.id || ""; INGAT.isi = baru;
    return baru;
  }), [user?.id]);
  const { saringan } = st;
  const galat = galatTanggal(saringan);
  // Tanggal bebas yang belum lengkap: angka terakhir tetap tampil sampai tanggalnya sah.
  const sah = useRef(saringan);
  if (!galat) sah.current = saringan;
  const pakai = sah.current;
  const { data: d, loading, error, muatUlang } = useAmbil(`ringkasan?${kueri(pakai)}`);
  const { data: dPt } = useAmbil("opsi?jenis=pt&entity_id=all&periode=bulan_ini");
  const daftarPt = (dPt?.items || []).map((p) => ({ id: p.value, nama: p.label }));

  const bukaPesanan = (r) => {
    if (onOpenOrder) { setBuka(null); onOpenOrder(r.so_id); return; }
    if (previewsEnabled) openDocPreview({ docType: "sales_order", docId: r.so_id, number: r.nomor_pesanan || r.nomor });
  };
  const keRincian = (belah) => { ubah({ belah }); rincianRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" }); };
  const saringKe = (b) => {
    setBuka(null);
    ubah({ saringan: ubahSaringan(saringan, b.belah === "pt" ? { pt: b.kunci } : { [b.belah]: [{ value: b.kunci, label: b.nama }] }) });
  };
  const tanpaSales = Boolean(d?.cakupan?.milik_sendiri) && !d?.cakupan?.tim;
  const teksPeriode = d ? d.periode.teks : "";

  return (
    <div className="flex flex-col gap-4 max-sm:pt-1" data-testid="dasbor-penjualan">
      <SaringanPenjualan saringan={saringan} onSaringan={(s) => ubah({ saringan: s })} daftarPt={daftarPt} tanpaSales={tanpaSales}
        aksi={d?.bisa_unduh && (
          <ExportMenu label="laporan penjualan" disabled={Boolean(galat)} testId="penjualan-unduh"
            sumber={{ formats: Object.values(FORMAT_UNDUH), url: (format) => `${API}/penjualan/unduh?${kueri(pakai, { format, belah: st.belah, butir: st.butir })}` }} />
        )} />
      {error && <ErrorNotice message={error} onRetry={muatUlang} />}
      {!d && loading && <div className="h-28 animate-pulse rounded-lg bg-kn-neutral-soft" aria-label="Memuat angka penjualan" />}
      {d && (
        <>
          <div className={`flex flex-col gap-2 ${loading ? "opacity-60 transition-opacity" : ""}`} aria-busy={loading}>
            <p className="text-fs-13 text-kn-text-2" data-testid="penjualan-periode-teks">
              <b className="text-kn-text">{teksPeriode}</b>
              {d.pembanding && <> dibanding {d.pembanding.teks}</>}. {d.cakupan.teks}
            </p>
            <TandaData data={d.data} />
            <KartuPenjualan data={d} onBelah={keRincian}
              onBuka={(ukuran) => setBuka({ ukuran, judul: (u) => `Pembentuk angka ${namaUkuran(u)}`, keterangan: teksPeriode })} />
            <TidakDihitung d={d} onBuka={(x) => setBuka({ ukuran: "pesanan", sebab: x.kunci, judul: `Tidak dihitung: ${x.label}`, keterangan: teksPeriode })} />
          </div>
          <GrafikPenjualan saringan={pakai} ukuran={st.ukuran} onUkuran={(v) => ubah({ ukuran: v })} butir={st.butir} onButir={(v) => ubah({ butir: v })}
            nominalTampil={d.nominal_tampil}
            onBukaTanggal={(t, ukuran) => setBuka({ ukuran, dari: t.dari, sampai: t.sampai, judul: (u) => `${namaUkuran(u)} ${t.label_panjang}`, keterangan: "" })} />
          <div ref={rincianRef} className="scroll-mt-4">
            <RincianPenjualan saringan={pakai} belah={st.belah} onBelah={(v) => ubah({ belah: v })} nominalTampil={d.nominal_tampil}
              bisaUnduh={d.bisa_unduh} banyakPt={d.pt.length > 1} tanpaSales={tanpaSales}
              onBuka={(b) => setBuka({ ...b, ukuran: "pesanan", judul: b.nama, keterangan: teksPeriode })} />
          </div>
          {can(user?.permissions, "order", "view") && (
            <KeadaanPesanan milikSendiri={d.cakupan.milik_sendiri} onPesanan={bukaPesanan}
              onTahap={canOpen("orders") ? (preset) => go("orders", { preset }) : undefined} />
          )}
          <ArtiAngka d={d} />
        </>
      )}
      {buka && (
        <DokumenPenjualan key={JSON.stringify(buka)} buka={buka} saringan={pakai} nominalTampil={Boolean(d?.nominal_tampil)}
          bisaUnduh={Boolean(d?.bisa_unduh)} onTutup={() => setBuka(null)}
          onPesanan={onOpenOrder || previewsEnabled ? bukaPesanan : undefined} onSaring={saringKe} />
      )}
    </div>
  );
}

const namaUkuran = (u) => (u === "terkirim" ? "Terkirim" : "Pesanan");

/** Angka belum lengkap atau tertinggal: dikatakan di atas kartu, dan seluruh layar memuat ulang sendiri sampai tersusul. */
function TandaData({ data }) {
  const belum = !data.siap || Boolean(data.disusul);
  useEffect(() => {
    if (!belum) return undefined;
    const t = window.setInterval(kirimMuatUlang, 30000);
    return () => window.clearInterval(t);
  }, [belum]);
  if (!belum) return null;
  return (
    <p className="notice-bar warning" role="status" data-testid="penjualan-tanda-data">
      <span>{data.siap
        ? `Angka sedang disusul. Perubahan sesudah ${formatDateTime(data.per)} belum terhitung; layar ini memperbarui sendiri.`
        : "Angka sedang disiapkan dan bisa belum lengkap. Layar ini memperbarui sendiri."}</span>
    </p>
  );
}

/** "Tidak dihitung: 3 pesanan batal (Rp …)" — supaya selisih dengan daftar Pesanan bisa ditelusuri. */
function TidakDihitung({ d, onBuka }) {
  const isi = (d.tidak_dihitung || []).filter((x) => x.jumlah > 0);
  if (!isi.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-fs-13 text-kn-text-2" data-testid="penjualan-tidak-dihitung">
      <span>Tidak dihitung:</span>
      {isi.map((x) => (
        <Button key={x.kunci} jenis="teks" kecil onClick={() => onBuka(x)} testId={`penjualan-sebab-${x.kunci}`}>
          {formatQty(x.jumlah)} {x.label.toLowerCase()}{d.nominal_tampil && x.nilai ? ` (${rupiah(x.nilai)})` : ""}
        </Button>
      ))}
    </div>
  );
}

function ArtiAngka({ d }) {
  return (
    <footer className="border-t border-kn-divider pt-3 text-fs-12 text-kn-text-2" data-testid="penjualan-arti">
      <p><b>Pesanan:</b> {d.definisi.pesanan}</p>
      <p><b>Terkirim:</b> {d.definisi.terkirim}{d.nominal_tampil && d.sample_terkirim ? ` Termasuk sample berbayar ${rupiah(d.sample_terkirim)}.` : ""}</p>
      {d.data.siap && d.data.per && <p>Data sampai {formatDateTime(d.data.per)}.</p>}
    </footer>
  );
}
