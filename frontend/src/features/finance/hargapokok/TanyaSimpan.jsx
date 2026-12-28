/** TanyaSimpan (GUDANG-1) — yang dibaca sebelum harga pokok disimpan: berapa roll dan nilainya, akibatnya pada buku, dan bagian yang sudah keluar. */
import FormModal from "../../../components/FormModal";
import useKirim from "../../../hooks/useKirim";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { namaKelompok } from "./kelompok";

const TAMPIL = 5;

export function ringkasSimpan(pilihan) {
  return {
    roll: pilihan.reduce((s, x) => s + x.k.roll, 0),
    nilai: pilihan.reduce((s, x) => s + x.k.panjang * Number(x.harga), 0),
    keluar: pilihan.map((x) => x.k).filter((k) => k.keluar > 0).sort((a, b) => b.keluar - a.keluar),
  };
}

const Angka = ({ label, children }) => (
  <div className="min-w-0"><dt className="text-fs-13 text-kn-text-2">{label}</dt><dd className="m-0 text-fs-20 font-bold tabular-nums text-kn-text">{children}</dd></div>
);

export default function TanyaSimpan({ open, pilihan, dijurnal, onSimpan, onClose }) {
  const { busy, error, kirim } = useKirim();
  if (!open) return null;
  const r = ringkasSimpan(pilihan);
  return (
    <FormModal open onClose={onClose} size="sm" title="Simpan harga pokok?" testId="stock-cost-confirm" busy={busy} error={error}
      onSubmit={() => kirim(onSimpan, onClose, "Harga pokok belum tersimpan.")}
      submitLabel="Simpan harga" submitTestId="stock-cost-confirm-ok">
      <div className="grid gap-4">
        <dl className="m-0 flex flex-wrap gap-x-8 gap-y-3">
          <Angka label={`Roll, dari ${pilihan.length} barang`}>{formatQty(r.roll)}</Angka>
          <Angka label="Nilai">{formatCurrency(r.nilai)}</Angka>
        </dl>
        <p className="m-0 text-fs-14">{dijurnal ? "Persediaan di buku besar bertambah sebesar nilai ini hari ini." : "Nilai ini dihitung saat saldo awal persediaan dicatat. Hari ini belum ada jurnal."}</p>
        {r.keluar.length > 0 && (
          <section data-testid="stock-cost-confirm-keluar">
            <h4 className="m-0 text-fs-14 font-bold">Sudah keluar sebelum ada harganya</h4>
            <p className="m-0 mb-1 text-fs-13 text-kn-text-2">Yang dinilai hanya sisa rollnya. Laba bagian yang sudah keluar tidak berubah.</p>
            <ul className="m-0 list-none divide-y divide-kn-divider p-0 text-fs-13">
              {r.keluar.slice(0, TAMPIL).map((k) => (
                <li key={k.id} className="flex justify-between gap-3 py-1"><span className="min-w-0">{namaKelompok(k)}</span>
                  <span className="shrink-0 tabular-nums">{formatQty(k.keluar)} {k.satuan}</span></li>
              ))}
              {r.keluar.length > TAMPIL && <li className="py-1 text-kn-text-2">dan {r.keluar.length - TAMPIL} barang lain</li>}
            </ul>
          </section>
        )}
      </div>
    </FormModal>
  );
}
