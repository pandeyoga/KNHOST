/**
 * LacakPesanan — perjalanan satu pesanan khusus (G6-A), komputer dan HP memakai komponen yang sama:
 *  · useLacak(order)   — ambil `GET /special-orders/{id}/lacak` (tahap tiap barang, pemegang, target, perkiraan);
 *  · RingkasLacak      — kapan selesai, dibutuhkan kapan, sedang di siapa;
 *  · TahapBarang       — urutan tahap satu barang: pemegang, dokumen, tanggal, dan tanda merah bila terlambat;
 *  · PerkiraanTeks     — satu baris untuk daftar (dari `order.perkiraan`).
 * Perkiraannya diisi divisi di layar kerjanya masing-masing; di sini hanya dibaca.
 */
import { useEffect, useState } from "react";
import { CheckCircle2, Circle, CircleDot } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatDate } from "../../utils/formatters";

const TANPA_LACAK = ["cancelled", "rejected"];

export function useLacak(order) {
  const [lacak, setLacak] = useState(null);
  const id = order?.id, versi = order?.updated_at, mati = TANPA_LACAK.includes(order?.status);
  useEffect(() => {
    let jalan = true;
    if (!id || mati) { setLacak(null); return undefined; }
    // Gagal memuat perkiraan tidak menutup rincian pesanannya.
    axios.get(`${API}/special-orders/${id}/lacak`).then((r) => { if (jalan) setLacak(Array.isArray(r?.data?.barang) ? r.data : null); }).catch(() => {});
    return () => { jalan = false; };
  }, [id, versi, mati]);
  return lacak;
}

/** Tahap satu barang; barang tanpa id = pesanan lama yang belum punya daftar barang. */
export const tahapDari = (lacak, itemId) => (lacak?.barang || []).find((b) => (b.id || "") === (itemId || ""))?.tahap || null;

const selisihHari = (a, b) => Math.round((new Date(b) - new Date(a)) / 86400000);
const lewat = (t) => { const n = t.target && t.perkiraan ? selisihHari(t.target, t.perkiraan) : 0; return n > 0 ? `Terlambat ${n} hari` : "Terlambat"; };

export function RingkasLacak({ lacak, status, className = "" }) {
  if (!lacak) return null;
  const selesai = lacak.barang.every((b) => b.tahap.every((t) => t.keadaan === "selesai"));
  const belum = ["draft", "pending_approval"].includes(status);
  return (
    <div className={`grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 ${className}`} data-testid="od-lacak">
      <Butir label={selesai ? "Selesai" : belum ? "Perkiraan selesai bila disetujui hari ini" : "Perkiraan selesai"}>
        <b className={`text-fs-16 ${lacak.lewat_hari && !selesai ? "text-kn-danger-text" : "text-kn-text"}`} data-testid="od-lacak-tanggal">{formatDate(lacak.tanggal)}</b>
      </Butir>
      <Butir label="Dibutuhkan">
        <span className="text-fs-16 text-kn-text">{lacak.dibutuhkan ? formatDate(lacak.dibutuhkan) : "—"}</span>
        {lacak.lewat_hari > 0 && !selesai && <span className="block text-fs-12 font-semibold text-kn-danger-text" data-testid="od-lacak-lewat">Perkiraan lewat {lacak.lewat_hari} hari</span>}
      </Butir>
      {!selesai && !belum && (
        <Butir label="Sekarang" className="col-span-2 sm:col-span-1">
          <span className="text-fs-16 text-kn-text" data-testid="od-lacak-sekarang">{lacak.nama_tahap}</span>
          <span className="block text-fs-12 text-kn-text-2">di {lacak.pemegang}</span>
        </Butir>
      )}
    </div>
  );
}

function Butir({ label, children, className = "" }) {
  return <div className={`min-w-0 ${className}`}><p className="text-fs-12 text-kn-text-2">{label}</p>{children}</div>;
}

const TANDA = {
  selesai: <CheckCircle2 size={16} className="text-kn-success-text" aria-label="Selesai" />,
  berjalan: <CircleDot size={16} className="text-kn-action" aria-label="Berjalan" />,
  menunggu: <Circle size={16} className="text-kn-divider" aria-label="Belum mulai" />,
};

export function TahapBarang({ tahap, testId = "od-tahap" }) {
  if (!tahap?.length) return null;
  return (
    <ol className="mt-2 lg:mt-0" data-testid={testId}>
      {tahap.map((t, i) => (
        <li key={t.tahap} className="relative flex gap-2.5 pb-2.5" data-testid={`${testId}-${t.tahap}`} data-keadaan={t.keadaan} data-terlambat={t.terlambat || undefined}>
          {i < tahap.length - 1 && <span className="absolute bottom-0 left-[7.5px] top-5 w-px bg-kn-divider" aria-hidden="true" />}
          <span className="mt-px shrink-0">{TANDA[t.keadaan] || TANDA.menunggu}</span>
          <div className="min-w-0 flex-1">
            <p className={`text-fs-13 ${t.keadaan === "berjalan" ? "font-semibold text-kn-text" : t.keadaan === "selesai" ? "text-kn-text" : "text-kn-text-2"}`}>{t.nama}</p>
            <p className="break-words text-fs-12 text-kn-text-2">{[t.keadaan !== "selesai" && t.pemegang, t.dokumen?.nomor].filter(Boolean).join(" · ")}</p>
            {t.keadaan !== "selesai" && t.sebab && <p className="break-words text-fs-12 text-kn-text-2" data-testid={`${testId}-${t.tahap}-sebab`}>{t.sebab}</p>}
          </div>
          <div className="shrink-0 text-right">
            <p className={`text-fs-13 tabular-nums ${t.terlambat ? "font-semibold text-kn-danger-text" : t.keadaan === "menunggu" ? "text-kn-text-2" : "text-kn-text"}`}>
              {t.perkiraan ? formatDate(t.perkiraan) : "—"}</p>
            {t.terlambat && <p className="text-fs-12 text-kn-danger-text">{lewat(t)}</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}

/** Untuk daftar: tanggal perkiraan, merah bila terlambat, dan tahap yang sedang berjalan. */
export function PerkiraanTeks({ order }) {
  const p = order?.perkiraan;
  if (!order || [...TANPA_LACAK, "draft", "pending_approval", "done"].includes(order.status)) return "—";
  if (!p?.tanggal) return <span className="text-kn-text-2" data-testid={`od-perkiraan-${order.id}`}>Belum dihitung</span>;   // bukan "tidak terlambat"
  return <span className={p.terlambat ? "font-semibold text-kn-danger-text" : ""} data-testid={`od-perkiraan-${order.id}`}>{formatDate(p.tanggal)}</span>;
}
