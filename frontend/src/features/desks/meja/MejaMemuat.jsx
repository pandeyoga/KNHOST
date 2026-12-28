/** Kerangka Meja Peran selama memuat pertama kali: dua kartu berdenyut di letak daftar antrean dan isinya. */
import { Kotak } from "../../../components/Kotak";

const Garis = ({ n }) => Array.from({ length: n }, (_, i) => (
  <div key={i} className="flex h-14 items-center border-b border-kn-divider px-3.5"><div className="h-4 w-full animate-pulse rounded bg-kn-neutral-soft" /></div>
));

export default function MejaMemuat({ testId }) {
  return (
    <div data-testid={testId} aria-busy="true" className="grid gap-3 lg:grid-cols-[300px_minmax(0,1fr)]">
      <span className="sr-only" role="status">Memuat antrean…</span>
      <Kotak tepi><Garis n={7} /></Kotak>
      <Kotak tepi className="max-lg:hidden"><Garis n={9} /></Kotak>
    </div>
  );
}
