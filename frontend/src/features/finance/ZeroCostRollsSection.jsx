/**
 * ZeroCostRollsSection (PK-27 · IV-07) — "Roll berbiaya 0" di tab rekonsiliasi persediaan.
 * Roll yang masih di gudang tanpa biaya (nilai persediaan 0) dan roll berbiaya 0 yang sudah terkirim (HPP surat jalan 0).
 * Alat menemukan data biaya yang perlu dikoreksi; layar ini hanya membaca. Roll yang sudah dihapus-buku (scrap) tidak
 * muncul karena memang bernilai 0.
 * Sumber: GET /api/gl/zero-cost-rolls?page&page_size (PT dari konteks; "Semua PT" = PT dalam cakupan pengguna).
 * Tiga keadaan dibedakan: memuat · galat (kotak merah + Coba lagi) · kosong (hanya sesudah muat berhasil).
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import KNPager from "../../components/KNPager";
import { SearchBox } from "../../components/ListPageParts";
import { apiErrorText } from "../../utils/apiError";
import { docStatusLabel } from "../../utils/docStatus";
import { formatDate, formatQty } from "../../utils/formatters";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";

const PAGE_SIZE = 50;
export const TEKS_MEMUAT = "Memuat roll berbiaya 0…";
export const TEKS_KOSONG = "Tidak ada roll berbiaya 0.";
export const TEKS_GALAT = "Daftar roll berbiaya 0 tidak bisa dimuat.";
/** Status roll persediaan yang belum ada di peta label bersama. */
const LABEL_ROLL = { wip: "Dalam proses", blocked: "Diblokir", damaged: "Rusak",
  in_transit_transfer: "Dalam transfer gudang" };
/** Status → [nada, ikon] lencana baku. */
const NADA_ROLL = {
  available: ["success", "check"],
  reserved: ["info", "dot"], committed: ["info", "dot"], picked: ["info", "dot"], packed: ["info", "dot"], wip: ["info", "dot"],
  in_transit_transfer: ["info", "truck"], quarantine: ["warning", "pause"], hold: ["warning", "pause"], blocked: ["warning", "pause"],
  damaged: ["danger", "x"],
};

function RollStatus({ status }) {
  const [tone, icon] = NADA_ROLL[status] || ["neutral", "circle"];
  return <StatusBadge tone={tone} icon={icon} label={docStatusLabel(status, LABEL_ROLL)} />;
}

const KOSONG = { in_stock: { items: [], total: 0 }, shipped: { items: [], total: 0 } };

export default function ZeroCostRollsSection({ refreshKey }) {
  const [stok, setStok] = useState(KOSONG.in_stock);
  const [kirim, setKirim] = useState(KOSONG.shipped);
  const [pageStok, setPageStok] = useState(1);
  const [pageKirim, setPageKirim] = useState(1);
  const [state, setState] = useState("loading");   // loading | error | ready
  const [err, setErr] = useState("");
  // Cek layar 15 Nov (KN_37 butir cari) — daftar bisa puluhan baris: cari nomor roll / barang / surat jalan di server.
  const [cari, setCari] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const t = setTimeout(() => { setQ(cari.trim()); setPageStok(1); setPageKirim(1); }, 300);
    return () => clearTimeout(t);
  }, [cari]);

  const load = useCallback(async () => {
    setState("loading");
    try {
      const ambil = (page) => axios.get(`${API}/gl/zero-cost-rolls`, { params: { page, page_size: PAGE_SIZE, ...(q ? { q } : {}) } });
      const a = await ambil(pageStok);
      const b = pageKirim === pageStok ? a : await ambil(pageKirim);
      setStok(a.data?.in_stock || KOSONG.in_stock);
      setKirim(b.data?.shipped || KOSONG.shipped);
      setErr("");
      setState("ready");
    } catch (e) {
      setErr(apiErrorText(e) || "");
      setState("error");
    }
  }, [pageStok, pageKirim, q]);
  useEffect(() => { load(); }, [load, refreshKey]);

  const kosongSemua = state === "ready" && !stok.total && !kirim.total && !q;
  return (
    // Bagian di dalam kartu Jurnal & Buku Besar (sejajar "True-up terakhir"): garis pemisah, bukan kartu bersarang.
    <div className="mt-4 border-t border-kn-divider pt-3" data-testid="zero-cost-rolls">
      <h3 className="mb-1.5 text-fs-14 font-bold text-kn-text" data-testid="zc-title">Roll berbiaya 0</h3>
      <div className="space-y-3">
        <p className="text-fs-12 text-kn-text-2" data-testid="zc-keterangan">
          Roll tanpa biaya tidak menambah nilai persediaan dan keluar dengan HPP 0, jadi laba kotor terlihat lebih
          tinggi sampai biayanya diperbaiki. Harganya diisi di Buku Besar, Harga Pokok Stok; roll dari pembelian, makloon, dan produksi
          mengikuti harga dokumennya. Roll yang sudah dihapus-buku, dan roll retur yang belum diputus, tidak ditampilkan.
        </p>
        {(q || stok.total + kirim.total > 0) && (
          <SearchBox value={cari} onChange={setCari} placeholder="Cari nomor roll, barang, atau surat jalan…" testId="zc-search" />
        )}
        {state === "loading" && (
          <p className="text-fs-13 text-kn-text-2" role="status" data-testid="zc-loading">{TEKS_MEMUAT}</p>
        )}
        {state === "error" && (
          <ErrorNotice testId="zc-error" message={`${TEKS_GALAT} ${err}`.trim()} onRetry={load} />
        )}
        {kosongSemua && (
          <p className="text-fs-13 text-kn-text-2" data-testid="zc-empty">{TEKS_KOSONG}</p>
        )}
        {state === "ready" && !kosongSemua && (
          <>
            <div data-testid="zc-stock">
              <p className="mb-1 text-fs-12 font-semibold text-kn-text" data-testid="zc-stock-title">
                Masih di gudang, {stok.total} roll</p>
              {stok.total === 0 ? (
                <p className="text-fs-12 text-kn-text-2" data-testid="zc-stock-none">Semua roll di gudang sudah berbiaya.</p>
              ) : (
                <ResponsiveTable testId="zc-stock-table" rows={stok.items} rowKey="roll_id" rowTestId={(r) => `zc-stock-row-${r.roll_id}`} what="roll" columns={[
                  { key: "roll_no", header: "Roll", mobile: "title" },
                  { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 300 },
                  { key: "pt", header: "PT", render: (r) => (r.entity_id ? <EntityBadge entityId={r.entity_id} /> : null) },
                  { key: "length_remaining", header: "Sisa", align: "right", mobile: "amount", render: (r) => formatQty(r.length_remaining) },
                  { key: "status", header: "Status", mobile: "badge", render: (r) => <RollStatus status={r.status} /> },
                ]} footer={<KNPager page={pageStok} pageSize={PAGE_SIZE} total={stok.total} onChange={setPageStok} testId="zc-stock-pager" />} />
              )}
            </div>
            <div data-testid="zc-shipped">
              <p className="mb-1 text-fs-12 font-semibold text-kn-text" data-testid="zc-shipped-title">
                Sudah terkirim, {kirim.total} roll</p>
              {kirim.total === 0 ? (
                <p className="text-fs-12 text-kn-text-2" data-testid="zc-shipped-none">Tidak ada surat jalan dengan roll berbiaya 0.</p>
              ) : (
                <ResponsiveTable testId="zc-shipped-table" rows={kirim.items} rowKey={(s, i) => `${s.shipment_no}-${s.roll_no}-${i}`} rowTestId={(s, i) => `zc-shipped-row-${i}`} what="roll" columns={[
                  { key: "shipment_no", header: "Surat jalan", mobile: "title" },
                  { key: "order_number", header: "Pesanan", mobile: "subtitle" },
                  { key: "roll_no", header: "Roll" },
                  { key: "length", header: "Panjang", align: "right", mobile: "amount", render: (s) => formatQty(s.length) },
                  { key: "shipped_at", header: "Tanggal", render: (s) => formatDate(s.shipped_at) },
                ]} footer={<KNPager page={pageKirim} pageSize={PAGE_SIZE} total={kirim.total} onChange={setPageKirim} testId="zc-shipped-pager" />} />
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
