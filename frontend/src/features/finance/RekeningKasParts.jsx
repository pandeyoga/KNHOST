/**
 * RekeningKasParts — Kas & Bank bagian 3 (Tugas 4a): bagian kartu rekening di Rekening & Saldo untuk jenis kas, dana
 * tetap, lokasi, dan aksi kartu (rancangan §5.4: "kartu rekening menampilkan jenis, dana tetap, lokasi; aksi Isi ulang
 * di rekening kas kecil berdana tetap").
 *
 * G7-L4 — kartu menjadi baris tabel: aksinya di kolom Aksi (klik aksi tidak membuka buku rekening). SATU wadah per baris untuk semua aksi (Isi ulang dari 4a + Opname dari 4b — tinjauan akhir Minor 1).
 * Izin, bukan nama peran: Isi ulang = `cash.create` (`jenisKas.bolehIsiUlang`); alasan server lain (isi ulang terbuka,
 * tidak perlu) tampil di pop-up Isi ulang yang menonaktifkan tombol kirimnya. Opname = `cash.create` + rekening tunai
 * aktif + layar Opname Kas bisa dibuka (`cashcount/OpnameKartuAksi`).
 */
import Button from "../../components/Button";
import StatusBadge from "../../components/StatusBadge";
import { useAppNav } from "../../context/AppNavContext";
import { formatCurrency } from "../../utils/formatters";
import OpnameKartuAksi, { tampilOpname } from "./cashcount/OpnameKartuAksi";
import { bolehIsiUlang, jenisKasRekening, labelJenisKas, pakaiDanaTetap } from "./jenisKas";

/** Rekening yang memakai lencana jenis kas (rekening bank biasa tidak). */
export const tampilJenisKas = (a) => a?.account_type !== "bank" || jenisKasRekening(a) === "kas_kecil";

/** Lencana jenis kas: rekening tunai selalu (kas kasir / kas kecil / kas besar), rekening bank hanya bila berjenis kas
 *  kecil (data lama yang janggal — ditulis terang, seperti dulu). */
export function JenisKasPill({ a }) {
  const ct = jenisKasRekening(a);
  if (!tampilJenisKas(a)) return null;
  return <StatusBadge tone="info" icon="tag" label={labelJenisKas(ct)} testId={`bank-cash-type-${a.id}`} />;
}

/** Dana tetap (kas kecil berdana tetap) dan lokasi kerja (bila ada). */
export function RekeningKasInfo({ a }) {
  const dana = pakaiDanaTetap(a);
  const lokasi = a?.location_id ? a.location_name || "lokasi tidak dikenal" : "";
  if (!dana && !lokasi) return null;
  return (
    <span className="text-kn-text-2">
      {dana && (
        <span data-testid={`bank-dana-tetap-${a.id}`}>Dana tetap <b className="tabular-nums">{formatCurrency(a.dana_tetap)}</b></span>
      )}
      {dana && lokasi ? " · " : ""}
      {lokasi && <span data-testid={`bank-location-${a.id}`} title={lokasi}>Lokasi {lokasi}</span>}
    </span>
  );
}

/** Aksi baris rekening: SEMUA aksi per rekening (Isi ulang, Opname) dalam satu wadah ber-testid unik. Tanpa aksi → tidak
 *  dirender (kartu tetap satu tombol). Opname paling kanan supaya letaknya sama di setiap kartu tunai. */
export function RekeningKartuAksi({ a, perms, onIsiUlang }) {
  const { canOpen } = useAppNav();
  const isiUlang = bolehIsiUlang(a, perms) && typeof onIsiUlang === "function";
  const opname = tampilOpname(a, perms, canOpen);
  if (!isiUlang && !opname) return null;
  return (
    <div className="inline-flex items-center justify-end gap-2" data-testid={`bank-card-actions-${a.id}`}>
      {isiUlang && <Button kecil testId={`bank-refill-${a.id}`} onClick={() => onIsiUlang(a)}>Isi ulang</Button>}
      {opname && <OpnameKartuAksi a={a} perms={perms} />}
    </div>
  );
}
