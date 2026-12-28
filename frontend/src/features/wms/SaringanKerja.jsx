/**
 * SaringanKerja — saringan pekerjaan gudang yang dikerjakan server (G3-A, keputusan pemilik G2), sama di komputer dan HP.
 *
 *   const kerja = useSaringanKerja("keluar", { warehouseId });          // "keluar" | "masuk"
 *   axios.get(url, { params: { ...kerja.param } });                       // {} bila tidak menyaring
 *   <SaringanKerja kerja={kerja} testId="outbound-kerja" />
 *
 * Barang mau dikirim: Tanggal kirim ▾ (Terlambat, Hari ini, …, Pilih tanggal) · Kota tujuan ▾ · Pengantar ▾ (kurir, armada,
 * ambil sendiri, belum ditentukan). Barang mau datang: Tanggal datang ▾ · Pemasok ▾. Pilihan dan jumlahnya dari
 * `GET /outbound|inbound/filter-options` (gudang tempat kerja pembaca, semua PT). Menyaring = hanya tugas yang belum selesai,
 * yang paling mendesak di atas.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import KNDatePicker, { formatDateId } from "../../components/KNDatePicker";
import StatusBadge from "../../components/StatusBadge";
import { useEntityScope } from "../../context/EntityScopeContext";

const ALAMAT = { keluar: "outbound", masuk: "inbound" };
const KOSONG = { kapan: "", dari: "", sampai: "", kota: "", pengantar: "", pemasok: "" };
const RENTANG = "rentang";

/** Parameter server dari pilihan; kosong bila tidak menyaring. */
export function paramKerja(nilai) {
  const isi = Object.fromEntries(Object.entries(nilai || {}).filter(([k, v]) => v && k in KOSONG && v !== RENTANG));
  return Object.keys(isi).length ? { ...isi, terbuka: 1, urut: "tanggal" } : {};
}

export function useSaringanKerja(arah, { warehouseId = "", versi = 0 } = {}) {
  const [nilai, setNilai] = useState(KOSONG);
  const [pilihan, setPilihan] = useState(null);
  const { saringPt } = useEntityScope() || {};   // T-41 — PT pemilik disaring server lewat kepala permintaan; di sini hanya pemicu muat
  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/${ALAMAT[arah]}/filter-options`, { params: warehouseId ? { warehouse_id: warehouseId } : {} })
      .then((r) => { if (hidup) setPilihan(r?.data || null); }).catch(() => { if (hidup) setPilihan(null); });
    return () => { hidup = false; };
  }, [arah, warehouseId, versi, saringPt]);
  const ubah = useCallback((x) => setNilai((n) => ({ ...n, ...x })), []);
  const kosongkan = useCallback(() => setNilai(KOSONG), []);
  const param = useMemo(() => paramKerja(nilai), [nilai, saringPt]);   // eslint-disable-line react-hooks/exhaustive-deps
  return { arah, nilai, ubah, setNilai, kosongkan, pilihan, param, aktif: Object.keys(param).length > 0,
    jumlahSaringan: ["kapan", "kota", "pengantar", "pemasok"].filter((k) => nilai[k]).length };
}

const isiOpsi = (semua, list) => [{ value: "", label: semua }, ...(list || []).map((o) => ({ value: o.key, label: `${o.label} (${o.count})` }))];

export default function SaringanKerja({ kerja, hp = false, testId = "saringan-kerja" }) {
  const { arah, nilai, ubah, pilihan } = kerja;
  if (!pilihan?.kapan) return null;
  const kelas = hp ? "kn-input-touch text-left" : "field !w-auto min-w-[150px]";
  const Pilih = (kunci, label, semua, list) => (list || []).length > 0 && (
    <KNSelect key={kunci} data-testid={`${testId}-${kunci}`} aria-label={label} className={kelas} value={nilai[kunci]}
      onValueChange={(v) => ubah({ [kunci]: v ?? "" })} options={isiOpsi(semua, list)} searchable={(list || []).length > 9} />
  );
  const tanggal = arah === "keluar" ? "Tanggal kirim" : "Tanggal datang";
  return (
    <>
      <KNSelect data-testid={`${testId}-kapan`} aria-label={tanggal} className={kelas} value={nilai.kapan}
        onValueChange={(v) => ubah({ kapan: v ?? "", ...(v === RENTANG ? {} : { dari: "", sampai: "" }) })}
        options={[...isiOpsi(`Semua ${tanggal.toLowerCase()}`, pilihan.kapan), { value: RENTANG, label: "Pilih tanggal" }]} />
      {nilai.kapan === RENTANG && (
        <>
          <KNDatePicker className={hp ? "w-full" : "w-[170px]"} value={nilai.dari} onChange={(v) => ubah({ dari: v })} max={nilai.sampai || undefined}
            placeholder="Dari tanggal" data-testid={`${testId}-dari`} />
          <KNDatePicker className={hp ? "w-full" : "w-[170px]"} value={nilai.sampai} onChange={(v) => ubah({ sampai: v })} min={nilai.dari || undefined}
            placeholder="Sampai tanggal" data-testid={`${testId}-sampai`} />
        </>
      )}
      {arah === "keluar" && Pilih("kota", "Kota tujuan", "Semua kota", pilihan.kota)}
      {arah === "keluar" && Pilih("pengantar", "Kurir atau armada", "Semua pengantar", pilihan.pengantar)}
      {arah === "masuk" && Pilih("pemasok", "Pemasok", "Semua pemasok", pilihan.pemasok)}
    </>
  );
}

/** Id kiriman sebuah tugas untuk server; "" bila pesanannya hanya satu kiriman. */
export const kirimanTugas = (t) => (t?.kiriman_ke ? t.rencana_id || "" : "");

/** Tujuan satu kiriman (tugas gudang atau baris daftar ambil) → `[[label, isi]]`, supaya dua kiriman satu pesanan tidak tertukar. */
export function rincianKirim(t) {
  const ambil = (t.cara_kirim || t.cara) === "ambil";
  const tgl = t.tanggal_kirim ?? t.tanggal;
  return [["Kiriman", t.kiriman_ke ? `Ke-${t.kiriman_ke}` : ""], ["Kirim ke", ambil ? "Diambil sendiri" : t.alamat_tujuan || t.kota_tujuan || "Alamat belum diisi"],
    ["Penerima", t.penerima], [ambil ? "Tanggal ambil" : "Tanggal kirim", tgl ? formatDateId(tgl) : "Belum ditentukan"],
    ["Kurir", ambil ? "" : t.pengantar || t.kurir_rencana || t.kurir || "Belum ditentukan"]].filter(([, v]) => v);
}

/** Tujuan dalam satu kalimat pendek: "Kiriman 2, Gudang Cimahi, Jl. Cimahi No. 9, Pak Dadang, Sen, 28 Des 2026, Armada sendiri". */
export const ringkasKirim = (t) => rincianKirim(t).map(([k, v]) => (k === "Kiriman" ? `Kiriman ${t.kiriman_ke}` : v)).join(" · ");

/** Keterangan satu tugas: tanggal, kota (alamatnya bila pesanannya beberapa kiriman), pengantar + tanda terlambat. `null` bila tidak ada yang bisa ditulis. */
export function KeteranganKerja({ task, arah = "keluar" }) {
  const tgl = arah === "keluar" ? task.tanggal_kirim : task.tanggal_datang;
  const awal = arah === "masuk" ? "Datang" : task.cara_kirim === "ambil" ? "Diambil" : "Kirim";
  const isi = [arah === "keluar" && task.kiriman_ke ? `Kiriman ${task.kiriman_ke}` : "", tgl ? `${awal} ${formatDateId(tgl, "dd MMM yyyy")}` : "",
    arah === "keluar" && task.cara_kirim === "ambil" ? "ambil sendiri" : "",
    arah === "keluar" ? (task.kiriman_ke && task.alamat_tujuan) || task.kota_tujuan : "", arah === "keluar" ? task.pengantar || task.kurir_rencana : ""].filter(Boolean);
  if (!isi.length) return null;
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5" data-testid={`kerja-ket-${task.id}`}>
      <span>{isi.join(" · ")}</span>
      {task.terlambat && <StatusBadge tone="danger" icon="clock" testId={`kerja-terlambat-${task.id}`}>Terlambat</StatusBadge>}
    </span>
  );
}
