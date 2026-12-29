/**
 * DaftarRollMuat — roll satu muatan, dikelompokkan per barang dengan jumlahnya di kepala kelompok (PP-03). Tercentang = ikut surat jalan.
 *
 *   <DaftarRollMuat kelompok={kelompokBarang(st, new Set(ids), namaBarang)} onUbah={(ids, ya) => …} kunci={terkunci} hp testId="kirim-isi" />
 */
import { useState } from "react";
import Button from "../../../components/Button";
import { Bagian } from "../../../components/Kotak";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatQty } from "../../../utils/formatters";
import { jumlahKelompok } from "./muatTruk";

const SEKALI = 40;

const Centang = ({ r, kunci, belumDicek, onUbah, hp, testId }) => (
  <input type="checkbox" className={hp ? "h-5 w-5 shrink-0" : ""} checked={r.naik} disabled={kunci || belumDicek?.(r)} onClick={(e) => e.stopPropagation()} onChange={(e) => onUbah([r.id], e.target.checked)}
    aria-label={`Roll ${r.roll_no} ikut dikirim`} data-testid={`${testId}-centang-${r.roll_no}`} />);

/** Centang seluruh kelompok; setengah bila baru sebagian. */
const CentangSemua = ({ k, kunci, belumDicek, onUbah, hp, testId }) => {
  const bisa = k.rolls.filter((r) => !belumDicek?.(r));
  return <input type="checkbox" className={hp ? "h-5 w-5 shrink-0" : ""} disabled={kunci || !bisa.length} checked={k.jumlah > 0 && k.jumlah === k.rolls.length} aria-label={`Semua roll ${k.nama}`} data-testid={`${testId}-semua-${k.pid}`}
    ref={(el) => { if (el) el.indeterminate = k.jumlah > 0 && k.jumlah < k.rolls.length; }} onChange={() => { const ya = k.jumlah < k.rolls.length; onUbah(bisa.filter((r) => r.naik !== ya).map((r) => r.id), ya); }} />;
};

function KelompokHp({ k, ...p }) {
  const [tampil, setTampil] = useState(SEKALI);
  return (
    <section className="m-card px-3 pb-1" data-testid={`${p.testId}-barang-${k.pid}`}>
      <label className="flex min-h-touch items-center gap-3 border-b border-kn-divider py-2">
        <CentangSemua k={k} {...p} hp />
        <span className="min-w-0 flex-1"><span className="block break-words font-semibold kn-hp-info">{k.nama}</span><span className="block kn-hp-support tabular-nums" data-testid={`${p.testId}-jumlah-${k.pid}`}>{jumlahKelompok(k)}</span></span>
      </label>
      {k.rolls.slice(0, tampil).map((r) => (
        <label key={r.id} className="m-list-row min-h-touch" data-testid={`${p.testId}-roll-${r.roll_no}`} data-naik={r.naik}>
          <Centang r={r} {...p} hp />
          <span className="min-w-0 flex-1"><span className="block whitespace-nowrap kn-hp-info">{r.roll_no}</span>{r.lot && <span className="block truncate kn-hp-support">Lot {r.lot}</span>}</span>
          <span className="shrink-0 whitespace-nowrap tabular-nums kn-hp-info">{formatQty(r.panjang)} {r.satuan}</span>
        </label>))}
      {k.rolls.length > tampil && <Button jenis="teks" className="btn-touch w-full" onClick={() => setTampil((n) => n + SEKALI * 5)} testId={`${p.testId}-lagi-${k.pid}`}>Tampilkan {Math.min(k.rolls.length - tampil, SEKALI * 5)} roll lagi</Button>}
    </section>
  );
}

export default function DaftarRollMuat({ kelompok, onUbah, kunci = false, belumDicek, hp = false, testId = "daftar-roll" }) {
  const p = { onUbah, kunci, belumDicek, testId };
  if (hp) return <div className="space-y-3" data-testid={testId}>{kelompok.map((k) => <KelompokHp key={k.pid} k={k} {...p} />)}</div>;
  return (
    <div className="grid gap-3" data-testid={testId}>
      {kelompok.map((k) => (
        <Bagian key={k.pid} judul={k.nama} kanan={<span className="text-fs-13 tabular-nums text-kn-text" data-testid={`${testId}-jumlah-${k.pid}`}>{jumlahKelompok(k)}</span>} testId={`${testId}-barang-${k.pid}`}>
          <ResponsiveTable testId={`${testId}-tabel-${k.pid}`} rows={k.rolls} rowKey="id" rowTestId={(r) => `${testId}-roll-${r.roll_no}`} terpilih={(r) => r.naik} empty="Belum ada roll yang diambil."
            columns={[
              { key: "naik", header: <CentangSemua k={k} {...p} />, mobileLabel: "Ikut", className: "w-12", headerClassName: "w-12", tetap: true, mobile: "badge", render: (r) => <Centang r={r} {...p} /> },
              { key: "roll_no", header: "Roll", mobile: "title", className: "w-44", headerClassName: "w-44", tetap: true, render: (r) => <b>{r.roll_no}</b> },
              { key: "lot", header: "Lot", mobile: "subtitle", render: (r) => r.lot || "Belum diisi" },
              { key: "panjang", header: "Panjang", align: "right", mobile: "amount", className: "w-36", headerClassName: "w-36", tetap: true, render: (r) => `${formatQty(r.panjang)} ${r.satuan}` },
            ]} />
        </Bagian>))}
    </div>
  );
}
