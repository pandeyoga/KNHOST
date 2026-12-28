/**
 * KirimMuatan — jendela tombol Kirim di Barang Keluar (PP-03): roll yang sudah diambil tercentang per barang, truk dan sopir terakhir
 * gudang ini sudah terpilih, lalu satu tombol "Kirim N roll" yang menyusun perjalanan, mencatat isinya, dan menerbitkan surat jalannya.
 *
 * Perjalanan yang sudah disusun logistik dipakai apa adanya. Gudang yang wajib cek muat: yang tercentang hanya roll yang sudah dicek.
 * Barang yang diambil sendiri tidak punya truk. Server mati di tengah: tombolnya melanjutkan surat jalan yang sama. Pemanggilnya menutup
 * jendela tugasnya selagi jendela ini terbuka, dan `onSelesai` menutup semuanya sesudah surat jalannya terbit.
 */
import { useState } from "react";
import { ScanLine, Send } from "lucide-react";
import axios from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import { Bagian } from "../../../components/Kotak";
import LoadingLine from "../../../components/LoadingLine";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { can } from "../../../config/roles";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import { openLogistics } from "../../logistics/logisticsDeepLink";
import LoadingCheckPanel from "../LoadingCheckPanel";
import { sebabBelumBolehKirim } from "../outbound/sebabKirim";
import { kirimanTugas } from "../SaringanKerja";
import DaftarRollMuat from "./DaftarRollMuat";
import TrukKirim from "./TrukKirim";
import useKirim from "./useKirim";
import { kelompokBarang, lingkupMuat, panjangRoll } from "./muatTruk";

/** Yang terjadi sesudah Kirim: nomor surat jalannya, dan apa yang dikerjakan berikutnya. */
export function langkahBerikutnya(hasil) {
  const s = hasil?.surat_jalan?.[0];
  if (!s?.perjalanan_id) return "Berikutnya: serahkan barangnya, lalu catat penyerahannya di Pengiriman.";
  const jln = s.perjalanan_nomor || "ini";
  if (s.cara === "expedition") return `Berikutnya: isi nomor resinya bila belum, ambil foto muatnya, lalu tekan Berangkat di perjalanan ${jln}.`;
  if (s.ikut > 0) return `Ikut perjalanan ${jln} bersama ${s.ikut} pesanan lain. Berikutnya: ambil foto muat sesudah semuanya naik, lalu tekan Berangkat sekali untuk satu truk itu.`;
  return `Berikutnya: ambil foto muatnya, lalu tekan Berangkat di perjalanan ${jln}.`;
}

/** Surat jalan yang baru terbit: cetak, unduh, atau kirim lewat WhatsApp. Dipakai komputer dan HP. */
export function AksiSuratJalan({ hasil, user, hp = false }) {
  const s = hasil?.shipments?.[0];
  return s ? <DocumentActionsBar cetakDulu hp={hp} docType="shipment" sourceId={s.id} entityId={s.entity_id} number={hasil.shipment_no} label="Surat jalan" currentUser={user} /> : null;
}

export default function KirimMuatan({ task, user, namaBarang = {}, onClose, onTerkirim, onSelesai = onClose }) {
  const [st, setSt] = useState(null);
  const [pj, setPj] = useState("");            // truk yang dipilih; kosong = server memakai satu-satunya truk kiriman ini
  const [versi, setVersi] = useState(0);
  const [bukaCek, setBukaCek] = useState(false);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const [hasil, setHasil] = useState(null);
  const segar = () => setVersi((n) => n + 1);
  const lingkup = lingkupMuat(task.warehouse_id, kirimanTugas(task), pj);
  const k = useKirim({ st, orderId: task.order_id, lingkup, user, onBerubah: segar });
  const sendiri = task.cara_kirim === "ambil";      // A08: "Kirim satu muatan" hanya untuk yang diambil sendiri
  const sebab = st ? sebabBelumBolehKirim({ task, cekMuat: st, naik: k.naik, isian: k.isian, user }) : "";
  const naik = new Set(k.naik.map((r) => r.id));
  const perluCek = bukaCek || Boolean(st && !st.terhenti && (st.wajib_cek || st.open_session || (st.last_result && !["clean", "override"].includes(st.last_result.result)) || st.roll_susulan?.length || st.untagged_rolls?.length || st.ditolak?.length));
  const kirim = async () => {
    setSibuk(true); setGalat("");
    try {
      const m = k.permintaan();
      const { data } = await axios.post(m.url, m.data, { params: m.params });
      setHasil(data); onTerkirim?.(data);
    } catch (e) { setGalat(apiErrorText(e, "Barang belum terkirim. Coba lagi.")); segar(); }
    setSibuk(false);
  };
  if (hasil) {
    const s = hasil.surat_jalan?.[0];
    const jumlah = (hasil.shipments || []).reduce((n, x) => n + (x.rolls?.length || 0), 0);
    return (
      <DetailPopup open onClose={onSelesai} testId="kirim-selesai" maxWidth="max-w-2xl" title={`Surat jalan ${hasil.shipment_no} terbit`} subtitle={[task.order_number, task.customer_name].filter(Boolean).join(" · ")}
        footer={<>{s?.perjalanan_id && can(user?.permissions, "logistics", "view") && <Button onClick={() => { onSelesai(); openLogistics({ perjalananId: s.perjalanan_id }); }} testId="kirim-buka-perjalanan">Buka {s.perjalanan_nomor || "perjalanan"}</Button>}
          <Button onClick={onSelesai} testId="kirim-tutup">Tutup</Button></>}>
        <div className="grid gap-4 text-fs-14">
          <p data-testid="kirim-isi-surat"><b>{jumlah} roll, {formatQty(hasil.qty)} {hasil.unit}</b></p>
          <AksiSuratJalan hasil={hasil} user={user} />
          <div className="grid gap-1 border-t border-kn-divider pt-3">
            <p data-testid="kirim-berikutnya">{langkahBerikutnya(hasil)}</p>
            {hasil.sisa?.length > 0 && <p className="text-kn-text-2" data-testid="kirim-sisa">{hasil.sisa.length} roll yang sudah diambil tetap di gudang. Buka tugasnya dan tekan Kirim lagi; ia bisa ikut truk yang sama selama belum berangkat.</p>}
          </div>
        </div>
      </DetailPopup>
    );
  }
  const n = k.naik.length;
  return (
    <DetailPopup open onClose={onClose} testId="kirim-muatan" title={sendiri ? "Kirim satu muatan" : "Kirim"} subtitle={[task.order_number, task.customer_name, task.warehouse_name].filter(Boolean).join(" · ")}
      footer={<><span className={`mr-auto min-w-0 text-fs-13 ${sebab ? "text-kn-warning-text" : "text-kn-text-2"}`} data-testid={sebab ? "kirim-sebab" : "kirim-ringkas"} role={sebab ? "status" : undefined}>{!st ? "" : sebab || (k.lanjut ? "" : `${panjangRoll(k.naik)}, satu surat jalan.`)}</span>
        <Button jenis="utama" icon={Send} sibuk={sibuk} disabled={!st || Boolean(sebab) || !n || k.sibuk} onClick={kirim} testId={`dispatch-batch-${task.id}`}>{k.lanjut ? `Lanjutkan surat jalan ${n} roll` : `Kirim ${n ? `${n} roll` : ""}`.trim()}</Button></>}>
      <div className="grid gap-4 text-fs-14">
        <ErrorNotice message={galat || k.galat} onDismiss={() => { setGalat(""); k.setGalat(""); }} testId="kirim-galat" />
        {!st && <LoadingLine />}
        {k.lanjut && <p className="notice-bar warning" data-testid="kirim-terhenti"><span>Surat jalan untuk {n} roll ini berhenti di tengah, jadi rollnya sudah tercatat keluar tetapi suratnya belum lengkap. Tekan Lanjutkan untuk menyelesaikannya.</span></p>}
        {st && !k.lanjut && !sendiri && (st.susun || st.perlu_truk || st.truk?.length > 0) && <Bagian judul={st.pilih_truk || st.truk?.filter((t) => !t.terbit).length > 1 ? "Truk yang sedang dimuat" : st.susun ? "Dikirim dengan" : "Truk"} testId="kirim-truk-bagian" className="order-1"><TrukKirim st={st} isian={k.isian} setIsian={k.setIsian} orderId={task.order_id} lingkup={lingkup} user={user} onTruk={(id) => { setPj(id); segar(); }} /></Bagian>}
        {st && !st.pilih_truk && <div className="order-3">{k.semua.length ? <DaftarRollMuat kelompok={kelompokBarang(k.lanjut ? { rolls: k.semua, jatah: {} } : st, naik, namaBarang)} onUbah={k.ubah} kunci={k.terkunci || k.sibuk || sibuk} belumDicek={k.belumDicek} testId="kirim-isi" /> : <EmptyState title="Belum ada roll yang diambil." text="Ambil dan pindai rollnya dulu." testId="kirim-kosong" />}</div>}
        {/* Yang harus dicek dulu tampil di atas daftar rollnya; panelnya tetap terpasang karena jawabannya mengisi seluruh jendela ini. */}
        <div className={k.lanjut || !perluCek ? "hidden" : bukaCek ? "order-4" : "order-2"} data-testid="kirim-cek">
          <LoadingCheckPanel orderId={task.order_id} warehouseId={task.warehouse_id} rencanaId={kirimanTugas(task)} perjalananId={pj} versi={versi} naik={k.naik} onStatus={setSt} /></div>
        {st && !k.lanjut && !perluCek && !st.pilih_truk && k.semua.length > 0 && <div className="order-4"><Button jenis="teks" kecil icon={ScanLine} className="!px-0" onClick={() => setBukaCek(true)} testId="kirim-buka-cek">Cek muat dengan alat pindai</Button></div>}
      </div>
    </DetailPopup>
  );
}
