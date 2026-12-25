/**
 * MejaGudang — tab pertama Admin Gudang. Atas: yang menunggu keputusannya (barang tidak sesuai, transfer, opname, barang yang ditahan) dan bisa
 * diputuskan langsung di kartunya. Bawah: pekerjaan gudang hari ini dengan jumlahnya, ketuk untuk membuka layarnya.
 */
import { useState } from "react";
import { ChevronRight } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askReason } from "../../../services/confirmService";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import JendelaKendala, { masuk, terhenti, teruskanTerhenti } from "../../manager/JendelaKendala";
import { putuskanOpname } from "./Opname";
import { putuskanTransfer } from "./Transfer";
import { Judul, KartuKerja, Keadaan, useMuat } from "./bagian";

/** Antrean meja → layar HP yang mengerjakannya (`lengkap` = layar bersama). Nama pendek supaya muat satu baris. */
const ANTREAN = {
  inbound: { nama: "Barang yang harus diterima", layar: "inbound" }, outbound: { nama: "Barang yang harus diambil", layar: "outbound" },
  sj_belum_diangkut: { nama: "Surat jalan belum dikirim", layar: "pengiriman" }, logistik: { nama: "Pengiriman gagal atau belum ditutup", layar: "pengiriman" },
  retur_terima_qc: { nama: "Retur yang harus diterima atau diperiksa", layar: "terima-retur" }, retur_qc2_menunggu_kiriman: { nama: "Retur menunggu dikirim ke Rancamalang", layar: "kiriman-retur" },
  retur_qc2_kembalikan: { nama: "Retur ditolak, kembalikan ke pelanggan", lengkap: "returns" }, qc_pesanan: { nama: "Pesanan minta diperiksa mutunya", lengkap: "inspections" },
  spk: { nama: "Pemeriksaan belum ditugaskan", lengkap: "inspections" },
};

/** Lepas atau tolak barang yang ditahan pemeriksa mutu: satu alasan untuk semua roll di satu pemeriksaan. */
export async function putuskanTahanan(id, lepas) {
  const { data: d } = await axios.get(`${API}/inspections/${id}`);
  const baris = (d.lines || []).filter((l) => l.hold && l.md_quality_decision?.action !== "reject");
  if (!baris.length) return true;
  const reason = await askReason({ title: lepas ? "Lepas barang yang ditahan?" : "Tolak barang ini?", message: baris.map((l) => [l.roll_no, l.article || l.product_name].filter(Boolean).join(", ")).join("; "),
    reasonLabel: lepas ? "Kenapa boleh dilepas?" : "Kenapa ditolak?", confirmLabel: lepas ? "Lepas" : "Tolak", danger: !lepas });
  if (!reason) return false;
  for (const l of baris) await axios.post(`${API}/inspections/${id}/lines/${l.id}/${lepas ? "release-hold" : "reject-hold"}`, { reason });
  notifySuccess(lepas ? "Tahanan dilepas" : "Barang ditolak", `${baris.length} roll`);
  return true;
}

export default function MejaGudang({ user, buka, bukaLengkap }) {
  const papan = useMuat("/home/warehouse", { topik: ["transfers", "cycle-count", "inspections", "approvals", "inbound", "outbound"] });
  const meja = useMuat("/warehouse-admin/desk", { topik: ["wms", "transfers", "cycle-count", "logistics", "sales-returns", "inspections", "inbound"] });
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const [kendala, setKendala] = useState(null);   // barang tidak sesuai yang sedang diputus
  const perms = user?.permissions;
  const segarkan = () => Promise.all([papan.muat({ quiet: true }), meja.muat({ quiet: true })]);
  const PUTUSAN = {
    // Satu tombol: lanjutannya (terima yang datang, tunggu sisanya, jumlah lain) dipilih di jendelanya.
    wms_escalation: { nama: "Barang tidak sesuai", boleh: can(perms, "wms", "approve"), satu: true, ya: "Putuskan",
      putus: async (_id, _v, r) => { if (!terhenti(r.tugas)) { setKendala(r.tugas); return false; } await teruskanTerhenti(r.tugas); return true; },
      buka: (r) => buka(masuk(r.tugas) ? "inbound" : "outbound", { ref: { id: r.id } }) },
    transfer: { nama: "Transfer", boleh: can(perms, "transfer", "approve"), ya: "Setujui", putus: (id, v) => putuskanTransfer(id, v, user), buka: (r) => buka("transfer", { ref: { id: r.id } }) },
    cycle_count: { nama: "Opname", boleh: can(perms, "inventory", "approve_count"), ya: "Setujui", putus: putuskanOpname, buka: (r) => buka("opname", { ref: { id: r.id } }) },
    inspection_hold: { nama: "Barang ditahan", boleh: can(perms, "inspection", "decide"), ya: "Lepas", putus: putuskanTahanan, buka: () => bukaLengkap("inspections") },
  };
  const tunggu = (papan.data?.waiting_boards || []).filter((b) => PUTUSAN[b.key]).flatMap((b) => (b.rows || []).map((r) => ({ ...r, jenis: b.key })));
  const jalan = async (r, setuju) => {
    setSibuk(`${r.id}-${setuju}`); setGalat("");
    try { if (await PUTUSAN[r.jenis].putus(r.id, setuju, r)) await segarkan(); }
    catch (e) { setGalat(apiErrorText(e, "Keputusan belum tersimpan.")); } finally { setSibuk(""); }
  };
  const antre = (meja.data?.queues || []).filter((a) => ANTREAN[a.id] && a.count > 0);
  return (
    <div className="space-y-4" data-testid="hp-meja-gudang">
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-meja-galat" />
      <section className="space-y-2" data-testid="hp-meja-putusan">
        <Judul>Menunggu keputusan Anda</Judul>
        <Keadaan muat={papan} apa="keputusan" jumlah={tunggu.length} kosong="Tidak ada yang menunggu keputusan." testId="hp-meja-papan">
          {tunggu.map((r) => {
            const p = PUTUSAN[r.jenis];
            return (
              <KartuKerja key={r.id} testId={`hp-meja-${r.id}`} judul={r.rute || r.title} pt={r.entity_id} lencana={<StatusBadge tone="info" label={p.nama} />}
                keterangan={[r.rute && r.title, r.note, [r.jumlah_roll > 0 && `${r.jumlah_roll} roll`, r.number !== r.id && r.number, r.days_waiting > 0 && `menunggu ${r.days_waiting} hari`].filter(Boolean).join(", ")]}
                aksi={<>
                  <Button className="btn-touch" onClick={() => p.buka(r)} testId={`hp-meja-lihat-${r.id}`}>Lihat</Button>
                  {p.boleh && !p.satu && <Button jenis="bahaya" className="btn-touch" sibuk={sibuk === `${r.id}-false`} disabled={Boolean(sibuk)} onClick={() => jalan(r, false)} testId={`hp-meja-tolak-${r.id}`}>Tolak</Button>}
                  {p.boleh && <Button jenis="utama" className="btn-touch" sibuk={sibuk === `${r.id}-true`} disabled={Boolean(sibuk)} onClick={() => jalan(r, true)} testId={`hp-meja-setujui-${r.id}`}>{r.tugas && terhenti(r.tugas) ? "Teruskan putusan" : p.ya}</Button>}
                </>} />);
          })}
        </Keadaan>
      </section>
      <section className="space-y-2" data-testid="hp-meja-antrean">
        <Judul>Pekerjaan gudang</Judul>
        <Keadaan muat={meja} apa="pekerjaan" jumlah={antre.length} kosong="Semua pekerjaan gudang sudah selesai." testId="hp-meja-pekerjaan">
          <div className="m-card px-3">
            {antre.map((a) => {
              const t = ANTREAN[a.id];
              return <button key={a.id} type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={() => (t.layar ? buka(t.layar) : bukaLengkap(t.lengkap))} data-testid={`hp-meja-antrean-${a.id}`}>
                <span className="min-w-0 flex-1 kn-hp-info">{t.nama}</span><b className="tabular-nums kn-hp-info">{a.count}</b><ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" /></button>;
            })}
          </div>
        </Keadaan>
      </section>
      {kendala && <JendelaKendala task={kendala} onClose={() => setKendala(null)} onSelesai={() => { setKendala(null); segarkan(); }} />}
    </div>
  );
}
