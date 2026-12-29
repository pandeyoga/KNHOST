/** Bagian jendela stok yang dipakai komputer dan HP (STOK-1): memuat angkanya, asal Siap dijanjikan, dan yang akan datang. */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { useLive } from "../../hooks/useLive";
import { apiErrorText } from "../../utils/apiError";
import { formatDateShort, formatQty, todayWib } from "../../utils/formatters";
import { LIVE_TOPICS_WMS } from "../wms/liveWmsTopics";
import { banyakPanjang, banyakRoll } from "./kartuStok";

/** Semua versi yang tampil sebagai satu barang (dua pemasok satu warna, bagi yang tidak melihat pemasoknya). */
export const idBarang = (b) => b?.product_id || b?.id || "";
export const idGabung = (b) => (b?.versi_ids || (b?.merged_members || []).map((m) => m.id)).filter((id) => id && id !== idBarang(b));

/** Angka satu barang dari `GET /stock/figures/{id}`; dimuat ulang diam-diam saat stoknya berubah. → { data, galat, muat } */
export function useStokBarang(barang, { entityId = "", city = "", customerId = "" } = {}) {
  const id = idBarang(barang);
  const gabung = idGabung(barang).join(",");
  const pt = entityId === "all" ? "" : entityId;
  const [st, setSt] = useState({ kunci: "", data: null, galat: "" });
  const kunci = [id, gabung, pt, city, customerId].join("|");
  const muat = useCallback(() => (id ? axios.get(`${API}/stock/figures/${id}`, { params: { sales: 0, entity_id: pt || undefined, gabung: gabung || undefined, city: city || undefined, customer_id: customerId || undefined } })
    .then((r) => setSt({ kunci, data: r.data, galat: "" }))
    .catch((e) => setSt((s) => ({ kunci, data: s.kunci === kunci ? s.data : null, galat: apiErrorText(e, "Stok barang ini tidak bisa dimuat.") }))) : null), [id, gabung, pt, city, customerId, kunci]);
  useEffect(() => { muat(); }, [muat]);
  useLive(LIVE_TOPICS_WMS.stock, muat, { enabled: Boolean(id), anyEntity: true });
  return st.kunci === kunci ? { ...st, muat } : { data: null, galat: "", muat };
}

const BARIS = [["tersedia", "Tersedia"], ["di_jalan", "Di jalan, belum dipesan"], ["akan_datang", "Akan datang"], ["menunggu", "Pesanan yang menunggu"]];

/** Dari mana angka Siap dijanjikan (W11). Disaring per gudang: yang gudangnya belum ditentukan ditulis sendiri. */
export function AsalSiap({ siap, satuan, testId = "asal-siap" }) {
  if (!siap) return null;
  const lepas = siap.tanpa_gudang;
  return (
    <section data-testid={testId}>
      <h3 className="mb-1.5 text-fs-14 font-semibold text-kn-text">Siap dijanjikan</h3>
      <dl className="space-y-1 text-fs-13">
        {BARIS.map(([k, label]) => (
          <div key={k} className="flex justify-between gap-3">
            <dt className="text-kn-text-2">{k === "akan_datang" ? `Akan datang ${siap.hari} hari ini` : label}</dt>
            <dd className="tabular-nums font-semibold" data-testid={`${testId}-${k}`}>{k === "menunggu" && siap[k].qty > 0 ? "−" : ""}{formatQty(siap[k].qty)}</dd>
          </div>
        ))}
        <div className="flex justify-between gap-3 border-t border-kn-divider pt-1.5 text-fs-14 font-semibold">
          <dt>{banyakRoll({ rolls: siap.rolls, kira: siap.kira }) || "Jumlah"}</dt>
          <dd className={`tabular-nums ${siap.qty < 0 ? "text-kn-danger-text" : ""}`} data-testid={`${testId}-jumlah`}>{formatQty(siap.qty)} {satuan}</dd>
        </div>
      </dl>
      {lepas && (
        <p className="mt-1.5 text-fs-12 text-kn-text-2" data-testid={`${testId}-tanpa-gudang`}>
          Belum ditentukan gudangnya, jadi tidak dihitung di sini: {[lepas.akan_datang.qty > 0 && `${formatQty(lepas.akan_datang.qty)} ${satuan} akan datang`,
            lepas.menunggu.qty > 0 && `${formatQty(lepas.menunggu.qty)} ${satuan} ditunggu pesanan`].filter(Boolean).join(", ")}.
        </p>
      )}
    </section>
  );
}

const SUMBER = { po: "Pembelian", interco: "Dari PT lain", makloon: "Hasil makloon", return: "Retur" };

/** "tiba 5 Jan" · "terlambat dari 2 Jan" · "tanggalnya belum ada" */
export function teksTiba(r) {
  if (!r.eta) return "tanggalnya belum ada";
  const tgl = String(r.eta).slice(0, 10);
  if (tgl < todayWib()) return `terlambat dari ${formatDateShort(tgl)}`;
  return `${r.eta_basis === "perkiraan_lead_time" ? "kira-kira " : ""}tiba ${formatDateShort(tgl)}`;
}

export function YangAkanDatang({ daftar = [], satuan, testId = "akan-datang", judul = "Yang akan datang" }) {
  if (!daftar.length) return null;
  return (
    <section data-testid={testId}>
      <h3 className="mb-1 text-fs-14 font-semibold text-kn-text">{judul}</h3>
      <ul className="divide-y divide-kn-divider text-fs-13">
        {daftar.map((r, i) => (
          <li key={`${r.source}-${r.doc_id}-${i}`} className="py-1.5">
            <p className="font-semibold">{[r.number || SUMBER[r.source] || r.label, banyakRoll(r)].filter(Boolean).join(", ")}</p>
            <p className="text-kn-text-2">{[banyakPanjang(r, satuan), teksTiba(r), r.number ? SUMBER[r.source] : "", r.warehouse_name || r.kota].filter(Boolean).join(", ")}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Baris "nama … angka" dalam satu daftar pendek. */
export function DaftarJumlah({ judul, isi = [], testId }) {
  const ada = isi.filter(Boolean);
  if (!ada.length) return null;
  return (
    <section data-testid={testId}>
      <h3 className="mb-1.5 text-fs-14 font-semibold text-kn-text">{judul}</h3>
      <dl className="space-y-1 text-fs-13">
        {ada.map((x) => <div key={x.nama} className="flex justify-between gap-3"><dt className="min-w-0 text-kn-text-2">{x.nama}</dt><dd className="shrink-0 tabular-nums font-semibold">{x.nilai}</dd></div>)}
      </dl>
    </section>
  );
}
