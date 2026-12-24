/** DaftarSpk — daftar SPK bersaringan dari server, dipakai tab SPK dan tab Retur. Mencari = di semua SPK, bukan hanya saringannya. */
import { useEffect, useState } from "react";
import Button from "../../../components/Button";
import SearchInput from "../../../components/SearchInput";
import { ChipSaring, Keadaan, useMuat } from "../bersama/bagian";
import { KartuSpk } from "./bagianMutu";

const LANGKAH = 50;

/** `saringan` = `[{ key, label, n?, params, kosong, kosongAksi? }]`; `dasar` = saringan yang selalu berlaku. */
export default function DaftarSpk({ saringan, nilai, onPilih, dasar = {}, cari, onCari, placeholder, onBuka, aksi, apa = "SPK", topik = ["inspections"], testId }) {
  const [q, setQ] = useState(cari.trim());
  const [banyak, setBanyak] = useState(LANGKAH);
  useEffect(() => { const t = setTimeout(() => setQ(cari.trim()), 300); return () => clearTimeout(t); }, [cari]);
  useEffect(() => { setBanyak(LANGKAH); }, [q, nilai]);
  const kini = saringan.find((s) => s.key === nilai) || saringan[0];
  const daftar = useMuat("/inspections", { params: { page: 1, page_size: banyak, ...dasar, ...(q ? { q } : kini.params) }, topik });
  return (
    <>
      <SearchInput value={cari} onChange={onCari} placeholder={placeholder} testId={`${testId}-cari`} className="kn-search-touch" />
      <ChipSaring testId={`${testId}-saring`} nilai={cari.trim() ? "" : kini.key} onPilih={(k) => { onCari(""); onPilih(k); }} pilihan={saringan} />
      <Keadaan muat={daftar} apa={apa} jumlah={daftar.baris.length} saring={Boolean(q)} onReset={() => onCari("")} kosong={kini.kosong} kosongAksi={kini.kosongAksi} testId={`${testId}-daftar`}>
        <div className="space-y-2" data-testid={`${testId}-isi`}>
          {daftar.baris.map((d) => <KartuSpk key={d.id} d={d} segar={daftar.segar(d.id)} onBuka={() => onBuka(d)} aksi={aksi?.(d)} />)}
          {daftar.data?.has_more && <Button className="btn-touch w-full" onClick={() => setBanyak((x) => x + LANGKAH)} testId={`${testId}-lagi`}>Tampilkan lagi, {daftar.data.total - daftar.baris.length} tersisa</Button>}
        </div>
      </Keadaan>
    </>
  );
}
