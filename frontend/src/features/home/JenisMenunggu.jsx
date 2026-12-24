/**
 * JenisMenunggu — "Pekerjaan yang menunggu keputusan" di beranda pemilik & manajer: satu baris per jenis dokumen beserta
 * jumlahnya, terbanyak dulu; klik membuka jenis itu. Paling banyak 12 jenis; sisanya disebut jumlahnya dan ada di Pusat Persetujuan.
 */
import ErrorNotice from "../../components/ErrorNotice";
import { BarisKerja, Kotak, Pesan } from "../../components/Kotak";
import { namaAntrean } from "../approvals/queueActions";

const PALING_BANYAK = 12;

export default function JenisMenunggu({
  judul = "Pekerjaan yang menunggu keputusan", items = [], total = 0, memuat = false, gagal = false, onBuka, onSemua, onCoba,
  kosong = "Tidak ada dokumen yang menunggu keputusan.", testId, rowTestId, gotoTestId, listTestId, kolom = "sm:grid-cols-2 xl:grid-cols-3", children,
}) {
  const urut = items.slice().sort((a, b) => b.count - a.count);
  const tampil = urut.slice(0, PALING_BANYAK);
  const sisa = urut.length - tampil.length;
  return (
    <Kotak judul={judul} jumlah={memuat || gagal ? undefined : total} testId={testId}
      buka={{ label: sisa > 0 ? `Pusat Persetujuan (${sisa} jenis lagi)` : "Pusat Persetujuan", onClick: onSemua, testId: gotoTestId }}>
      {memuat ? (
        <div role="status" aria-label="Memuat pekerjaan" data-testid={`${testId}-loading`} className={`grid gap-x-6 gap-y-2 ${kolom}`}>
          {[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="h-8 animate-pulse rounded bg-kn-neutral-soft" />)}
        </div>
      ) : gagal ? (
        <ErrorNotice testId={`${testId}-unreadable`} onRetry={onCoba}
          message="Pekerjaan yang menunggu tidak bisa dibaca karena data gagal dimuat. Ini bukan berarti tidak ada yang menunggu." />
      ) : tampil.length === 0 ? (
        <Pesan testId={`${testId}-empty`}>{kosong}</Pesan>
      ) : (
        <div className={`grid gap-x-6 ${kolom}`} data-testid={listTestId}>
          {tampil.map((a) => (
            <BarisKerja key={a.key} testId={`${rowTestId}-${a.key}`} title={`Buka ${a.label}`} nama={namaAntrean(a.label)}
              nilai={a.count} onClick={() => onBuka(a)} />
          ))}
        </div>
      )}
      {!memuat && !gagal && children}
    </Kotak>
  );
}
