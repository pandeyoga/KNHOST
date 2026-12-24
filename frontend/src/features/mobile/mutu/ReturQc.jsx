/** ReturQc — barang retur yang harus diperiksa: satu kartu per retur dengan tombol Periksa. Uang dan nasib barangnya diputus di layar retur. */
import { useEffect, useState } from "react";
import Button from "../../../components/Button";
import { SPK_BERJALAN, SPK_TERBUKA } from "../../inspections/aturanSpk";
import DaftarSpk from "./DaftarSpk";
import SpkRinci from "./SpkRinci";

export default function ReturQc({ user, bukaLengkap, muatan, selesaiMuatan, jumlah = {} }) {
  const [buka, setBuka] = useState(null);
  const [saring, setSaring] = useState("perlu");
  const [cari, setCari] = useState("");
  useEffect(() => { if (muatan?.cari) setCari(muatan.cari); if (muatan) selesaiMuatan?.(); }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (buka) return <SpkRinci {...buka} user={user} onTutup={() => setBuka(null)} />;
  const saringan = [
    { key: "perlu", label: "Perlu diperiksa", n: jumlah.retur, params: { status: SPK_TERBUKA.join(",") }, kosong: "Tidak ada retur yang menunggu diperiksa." },
    { key: "selesai", label: "Selesai", params: { status: "done,closed" }, kosong: "Belum ada retur yang selesai diperiksa." }];
  return (
    <div className="space-y-3" data-testid="hp-retur-qc">
      <DaftarSpk saringan={saringan} nilai={saring} onPilih={setSaring} dasar={{ kind: "return_customer" }} cari={cari} onCari={setCari} placeholder="Cari retur, roll, atau pelanggan" apa="retur"
        topik={["inspections", "sales-returns"]} onBuka={(d) => setBuka({ id: d.id })} testId="hp-retur-qc"
        aksi={(d) => SPK_TERBUKA.includes(d.status) && <Button jenis="utama" className="btn-touch" onClick={() => setBuka({ id: d.id, langsung: SPK_BERJALAN.includes(d.status) })} testId={`hp-retur-periksa-${d.number}`}>{d.summary?.inspected ? "Lanjut periksa" : "Periksa"}</Button>} />
      <Button jenis="teks" className="btn-touch w-full" onClick={() => bukaLengkap("returns")} testId="hp-retur-semua">Lihat semua dokumen retur</Button>
    </div>
  );
}
