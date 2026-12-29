/**
 * MejaGudang — tab pertama Admin Gudang. Atas: yang menunggu keputusannya (barang tidak sesuai, transfer, opname, barang yang ditahan) dan bisa
 * diputuskan langsung di kartunya. Bawah: antrean Meja Gudang, susunan yang sama dengan komputer (`desks/RoleDesk`): daftar antrean, isinya,
 * lalu rinciannya; pekerjaan yang butuh memindai dibuka di layar HP-nya.
 */
import { useState } from "react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { kirimMuatUlang } from "../../../utils/refreshSignal";
import RoleDesk from "../../desks/RoleDesk";
import JendelaKendala, { masuk, terhenti, teruskanTerhenti } from "../../manager/JendelaKendala";
import { putuskanOpname } from "./Opname";
import PutuskanTahanan from "./PutuskanTahanan";
import { putuskanTransfer } from "./Transfer";
import { Judul, KartuKerja, Keadaan, useMuat } from "./bagian";

/** Antrean meja → layar HP yang mengerjakannya (`lengkap` = layar bersama). `cari` = daftarnya disaring nomor dokumennya. */
const ANTREAN = {
  inbound: { layar: "inbound", cari: true }, outbound: { layar: "outbound", cari: true }, sj_belum_diangkut: { layar: "pengiriman", cari: true, bagian: "siap" }, logistik: { layar: "pengiriman" },
  retur_terima_qc: { layar: "terima-retur" }, retur_qc2_menunggu_kiriman: { layar: "kiriman-retur" }, retur_qc2_kembalikan: { lengkap: "returns" },
  qc_pesanan: { lengkap: "inspections" }, spk: { lengkap: "inspections" },
};

export default function MejaGudang({ user, buka, bukaLengkap }) {
  const papan = useMuat("/home/warehouse", { topik: ["transfers", "cycle-count", "inspections", "approvals", "inbound", "outbound"] });
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const [kendala, setKendala] = useState(null);   // barang tidak sesuai yang sedang diputus
  const [tahanan, setTahanan] = useState(null);   // pemeriksaan yang roll tertahannya sedang dipilih (PP-06)
  const perms = user?.permissions;
  const segarkan = async () => { kirimMuatUlang(); await papan.muat({ quiet: true }); };   // antrean di bawahnya mendengarkan sinyal yang sama
  const PUTUSAN = {
    // Satu tombol: lanjutannya (terima yang datang, tunggu sisanya, jumlah lain) dipilih di jendelanya.
    wms_escalation: { nama: "Barang tidak sesuai", boleh: can(perms, "wms", "approve"), satu: true, ya: "Putuskan",
      putus: async (_id, _v, r) => { if (!terhenti(r.tugas)) { setKendala(r.tugas); return false; } await teruskanTerhenti(r.tugas); return true; },
      buka: (r) => buka(masuk(r.tugas) ? "inbound" : "outbound", { ref: { id: r.id } }) },
    transfer: { nama: "Transfer", boleh: can(perms, "transfer", "approve"), ya: "Setujui", putus: (id, v) => putuskanTransfer(id, v, user), buka: (r) => buka("transfer", { ref: { id: r.id } }) },
    cycle_count: { nama: "Opname", boleh: can(perms, "inventory", "approve_count"), ya: "Setujui", putus: putuskanOpname, buka: (r) => buka("opname", { ref: { id: r.id } }) },
    inspection_hold: { nama: "Barang ditahan", boleh: can(perms, "md_quality", "decide") || (can(perms, "inspection", "decide") && can(perms, "inspection", "release")), ya: "Lepas", putus: async (id, lepas) => { setTahanan({ id, lepas }); return false; }, buka: () => bukaLengkap("inspections") },
  };
  const tunggu = (papan.data?.waiting_boards || []).filter((b) => PUTUSAN[b.key]).flatMap((b) => (b.rows || []).map((r) => ({ ...r, jenis: b.key })));
  const jalan = async (r, setuju) => {
    setSibuk(`${r.id}-${setuju}`); setGalat("");
    try { if (await PUTUSAN[r.jenis].putus(r.id, setuju, r)) await segarkan(); }
    catch (e) { setGalat(apiErrorText(e, "Keputusan belum tersimpan.")); } finally { setSibuk(""); }
  };
  const bukaBaris = (row, queue) => {
    const t = ANTREAN[queue?.id] || {};
    if (row.ref_type === "warehouse_transfer" || row.ref_type === "cycle_count") buka(row.ref_type === "cycle_count" ? "opname" : "transfer", { ref: { id: row.ref_id } });
    else if (t.layar) buka(t.layar, t.cari ? { cari: row.number || row.order_number || "", ...(t.bagian ? { bagian: t.bagian } : {}) } : { ref: { id: row.ref_id } });
    else bukaLengkap(t.lengkap || "warehouse-admin-desk");
  };
  const putusan = (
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
  );
  return (
    <div className="space-y-4" data-testid="hp-meja-gudang">
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-meja-galat" />
      <RoleDesk desk="warehouse_admin" currentUser={user} bukaBaris={bukaBaris} atas={putusan} />
      {tahanan && <PutuskanTahanan {...tahanan} onClose={() => { setTahanan(null); segarkan(); }} />}
      {kendala && <JendelaKendala task={kendala} onClose={() => setKendala(null)} onSelesai={() => { setKendala(null); segarkan(); }} />}
    </div>
  );
}
