/** JemputSopir (G4-A) — satu titik jemput barang retur: foto barang yang dibawa, atau alasan bila tidak terambil. G4-B — returnya ditolak
 * selagi barangnya di truk: foto penyerahannya kembali ke pelanggan. */
import { useState } from "react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import PosisiRetur from "../../../components/PosisiRetur";
import StatusBadge from "../../../components/StatusBadge";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { barangTeks, catatJemput, kembalikanJemput } from "../../logistics/rencana/rencanaApi";
import TombolFoto from "../gudang/TombolFoto";
import { Rinci, Subhalaman, TombolBawah } from "../gudang/bagian";
import { Hubungi } from "./TujuanSopir";

/** Yang masih di truk ini, dihitung server per roll (`di_truk`): untuk gudang, atau harus kembali ke toko karena returnya ditolak. */
export const keGudang = (j) => (j.di_truk?.gudang || 0) > 0;
export const keToko = (j) => (j.di_truk?.toko || 0) > 0;

export default function JemputSopir({ perjalananId, j, onTutup, onBerubah }) {
  const [catatan, setCatatan] = useState("");
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const catat = async (hasil, isi, kabar) => {
    setSibuk(hasil); setGalat("");
    try { await (hasil === "kembali" ? kembalikanJemput : catatJemput)(perjalananId, j.return_id, { hasil, ...isi }); notifySuccess(kabar); await onBerubah?.(); onTutup(); }
    catch (e) { setGalat(apiErrorText(e, "Belum tersimpan. Coba lagi.")); setSibuk(""); }
  };
  const gagal = async () => {
    const alasan = await askReason({ title: "Barang retur tidak terambil?", description: "Logistik bisa menjadwalkan jemputan lain. Salesnya diberi tahu.", confirmLabel: "Catat tidak terambil",
      reasonPlaceholder: "Contoh: toko tutup, barang belum siap", danger: true });
    if (alasan) await catat("gagal", { catatan: alasan }, "Tercatat. Lanjut ke tujuan berikutnya.");
  };
  const tunggu = j.status === "rencana"; const pulang = keToko(j);
  const isianCatatan = (contoh) => (
    <label className="block"><span className="field-label">Catatan (bila ada)</span>
      <input className="kn-input-touch" value={catatan} maxLength={300} onChange={(e) => setCatatan(e.target.value)} placeholder={contoh} data-testid="sopir-jemput-catatan" /></label>);
  return (
    <Subhalaman judul={pulang ? "Kembalikan barang retur" : "Jemput barang retur"} onTutup={onTutup} testId="sopir-jemput">
      <div className="m-card space-y-2 p-3">
        <div className="flex items-start justify-between gap-2"><p className="kn-hp-title min-w-0 break-words">{j.customer_name}</p>{pulang ? <StatusBadge tone="warning" label="Harus dikembalikan" /> : <StatusBadge domain="jemput_retur" status={j.status} />}</div>
        <p className="kn-hp-info">{j.alamat || "Alamat belum diisi. Tanya logistik."}</p>
        <Rinci isi={[["Temui", [j.penerima, j.telepon].filter(Boolean).join(", ")], ["Retur", j.return_number], ["Barang", barangTeks(j.barang)], ["Roll", (j.barang || []).reduce((n, b) => n + (b.rolls || 0), 0) || ""], ["Catatan", j.catatan]]} />
        <Hubungi alamat={j.alamat} telepon={j.telepon} pesan={pulang ? `Halo, saya sopir yang membawa barang retur ${j.return_number} dari ${j.customer_name}. Barangnya akan saya antar kembali.`
          : `Halo, saya sopir yang akan menjemput barang retur ${j.return_number} dari ${j.customer_name}. Mohon barangnya disiapkan.`} />
      </div>
      {pulang && <p className="notice-bar warning" data-testid="sopir-jemput-ditolak">Retur ini ditolak. Kembalikan barangnya ke {j.customer_name}, atau serahkan dulu ke gudang.</p>}
      <PosisiRetur posisi={j.posisi} />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="sopir-jemput-galat" />
      {tunggu && (<>
        {isianCatatan("Contoh: 2 roll, bungkus sobek")}
        <Button jenis="teks" className="btn-touch w-full" sibuk={sibuk === "gagal"} onClick={gagal} testId="sopir-jemput-gagal">Tidak terambil</Button>
        <TombolBawah testId="sopir-jemput-bawah">
          <TombolFoto testId="sopir-jemput-foto" onFoto={([f]) => catat("dibawa", { catatan, file: f }, "Barang retur sudah dibawa. Serahkan ke gudang saat kembali.")}>{sibuk === "dibawa" ? "Menyimpan…" : "Foto dan bawa barang"}</TombolFoto>
        </TombolBawah>
      </>)}
      {pulang && (<>
        {isianCatatan("Contoh: diterima Pak Dadang")}
        <TombolBawah testId="sopir-jemput-bawah">
          <TombolFoto testId="sopir-kembalikan-foto" onFoto={([f]) => catat("kembali", { catatan, file: f }, "Barang sudah dikembalikan ke pelanggan.")}>{sibuk === "kembali" ? "Menyimpan…" : "Foto dan serahkan ke pelanggan"}</TombolFoto>
        </TombolBawah>
      </>)}
    </Subhalaman>
  );
}
