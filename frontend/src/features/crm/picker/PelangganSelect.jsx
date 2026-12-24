/**
 * PelangganSelect (G5-D) — pemilih pelanggan untuk formulir yang menyimpan ID pelanggan (bukan pembuatan pesanan).
 * Pembungkus tipis `TokoPicker`: cari di server lewat daftar pelanggan biasa (`GET /customers`, termasuk yang nonaktif);
 * nama pelanggan yang sudah terpilih ditanyakan sendiri per id. Dulu layar-layar ini memuat 500 pelanggan pertama saja,
 * jadi pelanggan ke-501 tidak pernah bisa dipilih.
 *   value    = id pelanggan · onSelect(pelanggan | null) · daftar = saringan tambahan (mis. {entity_id})
 *   kosong   = teks saat tidak ada pilihan yang juga sah (mis. "Semua pelanggan"); `wajib` = tanpa tombol kosongkan
 * JANGAN ditaruh di dalam <label> (di dalamnya ada tombol dan kotak cari).
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import TokoPicker from "./TokoPicker";

const SEMUA = {};

export async function pelangganPerId(ids = []) {
  const unik = [...new Set(ids.filter(Boolean))];
  if (!unik.length) return [];
  const r = await axios.get(`${API}/customers`, { params: { with_credit: false, ids: unik.slice(0, 200).join(",") } });
  return Array.isArray(r.data) ? r.data : r.data?.items || [];
}

export default function PelangganSelect({ value = "", onSelect, label = "Pilih pelanggan", testId = "pelanggan-select",
  daftar = SEMUA, disabled = false, wajib = false, compact = false }) {
  const [dikenal, setDikenal] = useState(null);
  const cocok = value && dikenal?.id === value ? dikenal : null;
  useEffect(() => {
    if (!value || cocok) return undefined;
    let live = true;
    pelangganPerId([value]).then((rows) => {
      if (live) setDikenal(rows.find((c) => c.id === value) || { id: value, name: "Pelanggan tidak ditemukan" });
    }).catch(() => { if (live) setDikenal({ id: value, name: "Nama pelanggan belum terbaca" }); });
    return () => { live = false; };
  }, [value, cocok]);
  return (
    <TokoPicker daftar={daftar} testId={testId} label={label} disabled={disabled} compact={compact}
      value={value ? cocok || { id: value, name: "Memuat…" } : null}
      onPick={(c) => { setDikenal(c); onSelect(c); }} onClear={wajib ? undefined : () => onSelect(null)} />
  );
}
