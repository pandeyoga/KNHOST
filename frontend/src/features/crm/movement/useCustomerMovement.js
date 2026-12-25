import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { usePagedList } from "../../../hooks/usePagedList";
import { LABEL_JENIS_PEMEGANG } from "../customerReassign";

/** Label status toko (field `status` daftar toko `GET /customer-movement/stores`). */
export const LABEL_STATUS_TOKO = {
  lepas: "Lepas", baru: "Baru", aktif: "Aktif belanja", tanpa_belanja: "Tanpa belanja", diam: "Diam",
};
export const OPSI_STATUS = [{ value: "", label: "Semua" },
  ...["baru", "aktif", "tanpa_belanja", "diam", "lepas"].map((v) => ({ value: v, label: LABEL_STATUS_TOKO[v] }))];

const LABEL_KASUS = { terbuka: "Terbuka", dipertahankan: "Dipertahankan", dilepas: "Dilepas", dipindah: "Dipindah", batal: "Batal" };

/** Tanggal buku WIB `YYYY-MM-DD` hari ini. */
export const hariIniWib = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jakarta" }).format(new Date());
/** Bulan berjalan: [tanggal 1, hari ini]. */
export const bulanBerjalan = () => { const h = hariIniWib(); return [`${h.slice(0, 7)}-01`, h]; };

const ptNama = (r) => r.entity_name || "";

/** Kolom CSV daftar toko — nama berkas `pergerakan-pelanggan-{periode}.csv`. */
export const KOLOM_TOKO = [
  { key: "name", header: "Nama toko / brand" },
  { key: "code", header: "Kode" },
  { key: "city", header: "Kota" },
  { header: "Sales", get: (r) => r.sales_name || "" },
  { header: "PT", get: ptNama },
  { header: "Belanja terakhir", type: "date", get: (r) => (r.last_order_at ? r.last_order_at : "") },
  { header: "Hari tanpa belanja", type: "int", get: (r) => Number(r.hari_tanpa_belanja || 0) },
  { header: "Nilai belanja periode", type: "num", get: (r) => Number(r.nilai_belanja_periode || 0) },
  { header: "Status", get: (r) => LABEL_STATUS_TOKO[r.status] || r.status || "" },
  { header: "Kasus", get: (r) => LABEL_KASUS[r.kasus_status] || r.kasus_status || "" },
];

/** Kolom CSV riwayat pindah — nama berkas `riwayat-pindah-toko-{periode}.csv`. */
export const KOLOM_PINDAH = [
  { header: "Tanggal", type: "date", get: (r) => r.tanggal || "" },
  { header: "Nama toko / brand", get: (r) => r.name || "" },
  { header: "Dari sales", get: (r) => r.dari_sales || "" },
  { header: "Ke sales", get: (r) => r.ke_sales || "" },
  { header: "Dari PT", get: (r) => r.dari_pt || "" },
  { header: "Ke PT", get: (r) => r.ke_pt || "" },
  { header: "Jenis", get: (r) => LABEL_JENIS_PEMEGANG[r.kind] || r.kind || "" },
  { header: "Alasan", get: (r) => r.reason || "" },
  { header: "Oleh", get: (r) => r.by_name || "" },
];

/** Galat usePagedList bisa berupa objek `detail` server → teks. */
export const teksGalat = (e) => (e && typeof e === "object" ? apiErrorText({ data: { detail: e } }) : e || "");

/**
 * PLB-T12 — data layar Pergerakan Pelanggan: ringkasan per sales + dua daftar berhalaman (toko, riwayat pindah) dengan
 * saringan yang sama. Server memaksa sales ber-cakupan sendiri ke datanya sendiri; `salesId` hanya dikirim bila ada.
 */
export function useCustomerMovement({ entityId, dateFrom, dateTo, salesId, status, search }) {
  const [summary, setSummary] = useState([]);
  const [summaryError, setSummaryError] = useState("");
  const [summaryLoading, setSummaryLoading] = useState(false);

  const base = useMemo(() => {
    const p = {};
    if (entityId && entityId !== "all") p.entity_id = entityId;
    if (dateFrom) p.date_from = dateFrom;
    if (dateTo) p.date_to = dateTo;
    if (salesId) p.sales_id = salesId;
    return p;
  }, [entityId, dateFrom, dateTo, salesId]);
  const storeParams = useMemo(() => (status ? { ...base, status } : base), [base, status]);

  // Penjaga urutan jawaban (review akhir T12): ringkasan = panggilan paling lambat; saat saringan cepat berganti, jawaban
  // permintaan lama yang datang belakangan tidak boleh menimpa angka periode yang sedang dipilih.
  const urutRingkasan = useRef(0);
  const loadSummary = useCallback(async () => {
    const nomor = ++urutRingkasan.current;
    setSummaryLoading(true);
    try {
      const r = await axios.get(`${API}/customer-movement/summary`, { params: base });
      if (nomor !== urutRingkasan.current) return;
      const d = r.data;
      setSummary(Array.isArray(d) ? d : (d?.items || []));
      setSummaryError("");
    } catch (e) {
      if (nomor !== urutRingkasan.current) return;
      setSummary([]);
      setSummaryError(apiErrorText(e, "Gagal memuat ringkasan."));
    } finally {
      if (nomor === urutRingkasan.current) setSummaryLoading(false);
    }
  }, [base]);
  useEffect(() => { loadSummary(); }, [loadSummary]);

  const stores = usePagedList("/customer-movement/stores", { pageSize: 20, params: storeParams, search });
  const moves = usePagedList("/customer-movement/moves", { pageSize: 20, params: base });
  return { summary, summaryError, summaryLoading, reloadSummary: loadSummary, stores, moves };
}
