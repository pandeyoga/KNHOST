/**
 * PerjalananForm — jendela mengubah pengiriman yang belum berangkat, membawa ulang kiriman yang gagal, dan menjemput barang retur. Pengiriman baru
 * dibuat dari Siap dimuat (`SiapDimuat`), dengan isian yang sama (`isianPengiriman`).
 */
import { useEffect, useState } from "react";
import { Plus, Truck } from "lucide-react";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import { ukuranRoll } from "../../wms/alur/alurKirim";
import { IsianPengiriman, keMuatan, kunciMuatan, usePengiriman } from "./isianPengiriman";
import { siapDimuat } from "./rencanaApi";

/** Kurir dan layanan satu kiriman di pengiriman ini, sebagai pembanding bila diganti. */
export const kurirKini = (p, m) => (p.mode === "expedition" ? { jenis: "ekspedisi", ekspedisi_id: p.ekspedisi_id, layanan: m.layanan || "" } : { jenis: "armada" });
const asalMuatan = (p) => (p.muatan || []).map((m) => keMuatan({ ...m, muatan_id: m.id, kurir: kurirKini(p, m), surat_lama: m.surat?.lama ? m.surat.nomor : "", baris: m.semua_barang || m.barang }));

export default function PerjalananForm({ kiriman = [], perjalanan: p = null, gudangId = "", alasanAwal = "", onClose, onSaved }) {
  const [muatan, setMuatan] = useState(() => (p ? asalMuatan(p) : kiriman.map((k) => keMuatan(k, []))));
  const [siap, setSiap] = useState([]);        // kiriman lain di tempat muat yang sama, dan roll yang menyusul untuk kiriman di pengiriman ini
  const s = usePengiriman({ muatan, setMuatan, perjalanan: p, gudangId, alasanAwal, onSaved });
  useEffect(() => {
    if (!p?.warehouse_id || p.mode === "diambil") return undefined;
    let hidup = true;
    siapDimuat({ gudang: p.warehouse_id }).then((r) => {
      if (!hidup) return;
      const semua = (r.tempat || []).filter((t) => t.warehouse_id === p.warehouse_id).flatMap((t) => t.kiriman);
      const ini = new Map(semua.map((k) => [`${k.order_id}:${k.rencana_id || ""}`, k]));
      const punya = new Set((p.muatan || []).map((m) => `${m.order_id}:${m.rencana_id || ""}`));
      setSiap(semua.filter((k) => k.boleh && k.cara !== "ambil" && (k.surat_lama || !punya.has(`${k.order_id}:${k.rencana_id || ""}`))));
      // Roll yang baru tiba untuk kiriman yang sudah di pengiriman ini bisa dicentang; yang sudah tertulis di suratnya tetap terpilih.
      setMuatan((x) => x.map((m) => {
        const tambahan = m.surat_lama ? [] : (ini.get(`${m.order_id}:${m.rencana_id}`)?.rolls || []).filter((q) => !m.rolls.some((r2) => r2.roll_id === q.roll_id));
        return tambahan.length ? { ...m, rolls: [...m.rolls, ...tambahan], dipilih: m.rolls.length ? m.dipilih || m.rolls.map((r2) => r2.roll_id) : null } : m;
      }));
    }).catch(() => {});
    return () => { hidup = false; };
  }, [p?.id]);   // eslint-disable-line react-hooks/exhaustive-deps
  const bisa = siap.filter((k) => !muatan.some((m) => m.kunci === kunciMuatan(k)));
  return (
    <FormModal open onClose={onClose} icon={Truck} title={p ? `Ubah ${p.number}` : kiriman.length ? "Kirim ulang" : "Jemput barang retur"} testId="perjalanan-form" busy={s.sibuk} error={s.galat}
      onSubmit={s.simpan} submitLabel={p ? "Simpan pengiriman" : kiriman.length ? "Buat pengiriman ulang" : "Buat penjemputan"} submitDisabled={Boolean(s.kurang) || !s.adaIsi} dirty={!p}>
      <IsianPengiriman s={s} />
      {bisa.length > 0 && (
        <section className="mt-4 border-t border-kn-divider pt-3" aria-label="Kiriman lain yang siap dimuat" data-testid="perjalanan-tambah">
          <h4 className="text-fs-14 font-semibold text-kn-text">Siap dimuat di {p.gudang_asal || "tempat yang sama"}</h4>
          <ul className="mt-1 max-h-64 overflow-y-auto">{bisa.map((k) => (
            <li key={kunciMuatan(k)} className="flex items-center gap-2 border-t border-kn-divider py-2 text-fs-13 first:border-t-0"><span className="min-w-0 flex-1"><b className="block">{k.customer_name}</b><span className="text-kn-text-2">{[k.order_number, `${k.siap.roll} roll`, ukuranRoll(k.rolls)].filter(Boolean).join(", ")}</span></span>
              <Button kecil icon={Plus} testId={`perjalanan-tambah-${kunciMuatan(k)}`} onClick={() => setMuatan((x) => [...x, keMuatan(k)])}>Tambahkan</Button></li>))}</ul>
        </section>)}
      {!p && !muatan.length && !s.titik.length && <p className="text-fs-13 text-kn-text-2" data-testid="perjalanan-tanpa-jemput">Tidak ada barang retur yang menunggu dijemput.</p>}
      {s.kurang && <p className="mt-3 text-fs-13 text-kn-warning-text" role="alert" data-testid="perjalanan-kurang">{s.kurang}</p>}
    </FormModal>
  );
}
