/**
 * IsiTruk — memilih roll satu truk dari rincian perjalanannya (PP-03). Daftarnya milik truk itu dan sama dengan yang tampil di layar Kirim.
 *
 *   <IsiTruk st={status} orderId={id} lingkup={lingkupMuat(gudang, kiriman, pj)} user={user} onBerubah={muatUlang} namaBarang={…} />
 */
import Button from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import DaftarRollMuat from "./DaftarRollMuat";
import { kelompokBarang, panjangRoll } from "./muatTruk";
import useKirim from "./useKirim";

export default function IsiTruk({ st, orderId, lingkup, user, onBerubah, namaBarang = {}, testId = "isi-truk" }) {
  const k = useKirim({ st, orderId, lingkup, user, onBerubah });
  if (!st) return null;
  if (st.sj_terbit?.length) return <p data-testid={`${testId}-terbit`}>Surat jalan {st.sj_terbit.join(", ")} untuk truk ini sudah terbit, jadi isinya tidak berubah lagi.</p>;
  if (!k.semua.length) return <EmptyState title="Belum ada roll yang diambil untuk truk ini." text="Ambil dan pindai rollnya dulu di Barang Keluar." testId={`${testId}-kosong`} />;
  const naik = new Set(k.naik.map((r) => r.id));
  return (
    <div className="grid gap-3 text-fs-14" data-testid={testId} data-sumber={st.sumber}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p data-testid={`${testId}-ringkas`}>{naik.size ? <><b>{naik.size} roll naik truk ini</b>, {panjangRoll(k.naik)}.{k.semua.length > naik.size ? ` ${k.semua.length - naik.size} roll lain tetap di gudang.` : ""}</>
          : `Centang roll yang naik truk ini, dari ${k.semua.length} roll yang sudah diambil.`}</p>
        {!k.terkunci && st.sumber === "dipilih" && naik.size > 0 && <Button jenis="teks" kecil disabled={k.sibuk} onClick={() => k.ubah([...naik], false)} testId={`${testId}-kosongkan`}>Kosongkan</Button>}
      </div>
      <ErrorNotice message={k.galat} onDismiss={() => k.setGalat("")} testId={`${testId}-galat`} />
      <DaftarRollMuat kelompok={kelompokBarang(st, naik, namaBarang)} onUbah={k.ubah} kunci={k.terkunci || k.sibuk} belumDicek={k.belumDicek} testId={testId} />
    </div>
  );
}
