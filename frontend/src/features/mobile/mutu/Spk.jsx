/** Spk — SPK pemeriksaan: tugas saya lebih dulu; yang belum ditugaskan, yang ditahan, dan yang selesai lewat saringan. */
import { useEffect, useState } from "react";
import { ScanLine, Shuffle } from "lucide-react";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import { SPK_BERJALAN, SPK_TERBUKA } from "../../inspections/aturanSpk";
import { TombolBawah } from "../bersama/bagian";
import CekAcak from "./CekAcak";
import DaftarSpk from "./DaftarSpk";
import SpkRinci from "./SpkRinci";

export default function Spk({ user, buka: pindah, muatan, selesaiMuatan, jumlah = {} }) {
  const [buka, setBuka] = useState(null);
  const [acak, setAcak] = useState(false);
  const [saring, setSaring] = useState("saya");
  const [cari, setCari] = useState("");
  useEffect(() => {
    if (!muatan) return;
    if (muatan.ref?.id) setBuka({ id: muatan.ref.id, lineId: muatan.ref.line_id || "", langsung: Boolean(muatan.langsung) });
    if (muatan.cari) setCari(muatan.cari);
    selesaiMuatan?.();
  }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (buka) return <SpkRinci {...buka} user={user} onTutup={() => setBuka(null)} />;
  if (acak) return <CekAcak user={user} onTutup={() => setAcak(false)} />;
  const saringan = [
    { key: "saya", label: "Tugas saya", n: jumlah.saya, params: { assigned_to: user?.id, status: SPK_TERBUKA.join(",") }, kosong: "Belum ada SPK atas nama Anda.",
      ...(jumlah.belum ? { kosongAksi: { actionLabel: `Lihat ${jumlah.belum} yang belum ditugaskan`, onAction: () => setSaring("belum") } } : {}) },
    { key: "belum", label: "Belum ditugaskan", n: jumlah.belum, params: { status: "draft" }, kosong: "Semua SPK sudah punya petugas." },
    { key: "berjalan", label: "Semua berjalan", params: { status: SPK_BERJALAN.join(",") }, kosong: "Tidak ada SPK yang sedang dikerjakan." },
    { key: "ditahan", label: "Ditahan", n: jumlah.ditahan, params: { hold_only: true }, kosong: "Tidak ada roll yang ditahan." },
    { key: "selesai", label: "Selesai", params: { status: "done,closed" }, kosong: "Belum ada SPK yang selesai." }];
  return (
    <div className="space-y-3" data-testid="hp-spk">
      <DaftarSpk saringan={saringan} nilai={saring} onPilih={setSaring} cari={cari} onCari={setCari} placeholder="Cari SPK, roll, atau pelanggan" onBuka={(d) => setBuka({ id: d.id })} testId="hp-spk" />
      <TombolBawah testId="hp-spk-tab-bawah">
        <Button className="btn-touch btn-primary-cta" icon={ScanLine} onClick={() => pindah("scan")} testId="hp-spk-pindai">Pindai</Button>
        {can(user?.permissions, "qc", "random_check") && <Button className="btn-touch btn-primary-cta" icon={Shuffle} onClick={() => setAcak(true)} testId="hp-spk-acak">Periksa acak stok</Button>}
      </TombolBawah>
    </div>
  );
}
