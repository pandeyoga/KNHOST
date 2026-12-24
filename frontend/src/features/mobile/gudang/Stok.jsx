/** Stok — cari barang atau nomor roll, lihat berapa dan di gudang mana. Harga pokok tidak ditampilkan. */
import { useEffect, useMemo, useState } from "react";
import { ChevronRight, ScanLine } from "lucide-react";
import Button from "../../../components/Button";
import EntityBadge from "../../../components/EntityBadge";
import SearchInput from "../../../components/SearchInput";
import { formatQty } from "../../../utils/formatters";
import { rollStatusLabel } from "../../wms/inventory/inventoryConstants";
import { LIVE_TOPICS_WMS } from "../../wms/liveWmsTopics";
import { Judul, KartuKerja, Keadaan, Subhalaman, useMuat } from "./bagian";

const HALAMAN = 30;
/** Pencarian dikirim sesudah jari berhenti mengetik. */
function useTunda(nilai, jeda = 300) {
  const [v, setV] = useState(nilai);
  useEffect(() => { const t = setTimeout(() => setV(nilai), jeda); return () => clearTimeout(t); }, [nilai, jeda]);
  return v;
}

function Barang({ barang, buka, onTutup }) {
  const saldo = useMuat("/inventory/balances", { params: { product_id: barang.product_id }, topik: LIVE_TOPICS_WMS.stock });
  const [gudang, setGudang] = useState(null);
  const [batas, setBatas] = useState(HALAMAN);
  const rolls = useMuat(gudang ? "/inventory/rolls" : "", { params: { product_id: barang.product_id, warehouse_id: gudang?.id, scope: "physical", page: 1, page_size: batas } });
  const per = useMemo(() => {
    const peta = new Map();
    saldo.baris.filter((b) => Number(b.on_hand_qty) > 0).forEach((b) => {
      const g = peta.get(b.warehouse_id) || { id: b.warehouse_id, nama: b.warehouse_name || "Gudang", ada: 0, bisa: 0, roll: 0, pt: [] };
      g.ada += Number(b.on_hand_qty) || 0; g.bisa += Number(b.available_qty) || 0; g.roll += Number(b.on_hand_roll_count ?? b.roll_count) || 0; g.pt.push(b);
      peta.set(b.warehouse_id, g);
    });
    return [...peta.values()].sort((a, b) => b.ada - a.ada);
  }, [saldo.baris]);
  const satuan = barang.base_unit || barang.unit || "";
  if (gudang) {
    return (
      <Subhalaman judul={gudang.nama} onTutup={() => { setGudang(null); setBatas(HALAMAN); }} testId="hp-stok-roll">
        <p className="kn-hp-title">{barang.product_name}</p>
        <Keadaan muat={rolls} apa="roll" jumlah={rolls.baris.length} kosong="Tidak ada roll di gudang ini." testId="hp-stok-roll-daftar">
          <div className="m-card px-3">
            {rolls.baris.map((r) => <button key={r.id} type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={() => buka("scan", { kode: r.roll_no })} data-testid={`hp-stok-roll-${r.roll_no}`}>
              <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{r.roll_no}</span><span className="block kn-hp-support">{[r.bin_code ? `Rak ${r.bin_code}` : "Belum punya rak", r.lot && `lot ${r.lot}`, rollStatusLabel(r.status)].filter(Boolean).join(" · ")}</span></span>
              <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(r.length_remaining)} {r.unit}</span><ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" /></button>)}
          </div>
          {(rolls.data?.total || 0) > rolls.baris.length && <Button className="btn-touch w-full" onClick={() => setBatas((n) => n + HALAMAN)} testId="hp-stok-roll-lagi">Tampilkan {HALAMAN} lagi</Button>}
        </Keadaan>
      </Subhalaman>
    );
  }
  return (
    <Subhalaman judul="Stok barang" onTutup={onTutup} testId="hp-stok-barang">
      <div className="m-card p-3"><p className="kn-hp-title">{barang.product_name}</p><p className="kn-hp-support">{barang.sku}</p></div>
      <Keadaan muat={saldo} apa="stok" jumlah={per.length} kosong="Barang ini tidak ada di gudang Anda." testId="hp-stok-gudang">
        <div className="space-y-2">
          {per.map((g) => (
            <KartuKerja key={g.id} testId={`hp-stok-gudang-${g.id}`} judul={g.nama} onBuka={() => setGudang(g)} lencana={<b className="tabular-nums kn-hp-info">{formatQty(g.ada)} {satuan}</b>}
              keterangan={[`${g.roll} roll. Bisa dijual ${formatQty(g.bisa)} ${satuan}`]}>
              {g.pt.length > 1 ? g.pt.map((b) => <span key={b.id} className="mt-1 flex items-center justify-between gap-2"><EntityBadge entityId={b.owner_entity_id} /><span className="tabular-nums kn-hp-support">{formatQty(b.on_hand_qty)} {satuan}</span></span>)
                : <EntityBadge entityId={g.pt[0].owner_entity_id} />}
            </KartuKerja>))}
        </div>
      </Keadaan>
    </Subhalaman>
  );
}

export default function Stok({ buka }) {
  const [q, setQ] = useState("");
  const cari = useTunda(q.trim());
  const [batas, setBatas] = useState(HALAMAN);
  const [pilih, setPilih] = useState(null);
  const barang = useMuat("/inventory/roll-groups", { params: { level: "product", q: cari, page: 1, page_size: batas }, topik: LIVE_TOPICS_WMS.stock, saring: (d) => ({ ...d, items: d.groups || [] }) });
  const mungkinRoll = /\d/.test(cari) && cari.length >= 3;
  const rolls = useMuat(mungkinRoll ? "/inventory/rolls" : "", { params: { q: cari, scope: "physical", page: 1, page_size: 8 } });
  const kena = mungkinRoll ? rolls.baris.filter((r) => String(r.roll_no).toLowerCase().includes(cari.toLowerCase())) : [];
  if (pilih) return <Barang barang={pilih} buka={buka} onTutup={() => setPilih(null)} />;
  return (
    <div className="space-y-3" data-testid="hp-stok">
      <div className="sticky top-0 z-20 -mx-[14px] flex gap-2 bg-kn-surface px-[14px] py-2">
        <div className="min-w-0 flex-1"><SearchInput value={q} onChange={(v) => { setQ(v); setBatas(HALAMAN); }} placeholder="Cari barang atau nomor roll" ariaLabel="Cari stok" testId="hp-stok-cari" className="kn-search-touch" /></div>
        <Button className="btn-touch shrink-0" icon={ScanLine} onClick={() => buka("scan")} testId="hp-stok-pindai">Pindai</Button>
      </div>
      {kena.length > 0 && (
        <div className="m-card px-3" data-testid="hp-stok-kena"><Judul><span className="block pt-3">Roll</span></Judul>
          {kena.map((r) => <button key={r.id} type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={() => buka("scan", { kode: r.roll_no })} data-testid={`hp-stok-kena-${r.roll_no}`}>
            <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{r.roll_no}</span><span className="block kn-hp-support">{[r.product_name, r.warehouse_name].filter(Boolean).join(", ")}</span></span>
            <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(r.length_remaining)} {r.unit}</span><ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" /></button>)}
        </div>)}
      <Keadaan muat={barang} apa="barang" jumlah={barang.baris.length} saring={Boolean(cari)} onReset={() => setQ("")} kosong="Belum ada stok di gudang Anda." testId="hp-stok-daftar">
        <div className="m-card px-3" data-testid="hp-stok-barang-daftar">
          {barang.baris.map((b) => <button key={b.product_id} type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={() => setPilih(b)} data-testid={`hp-stok-${b.product_id}`}>
            <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{b.product_name || b.sku}</span><span className="block kn-hp-support">{b.roll_count} roll{b.warehouse_count > 1 ? ` di ${b.warehouse_count} gudang` : ""}</span></span>
            <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(b.total_length)} {b.unit}</span><ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" /></button>)}
        </div>
        {barang.data?.has_more && <Button className="btn-touch w-full" onClick={() => setBatas((n) => Math.min(200, n + HALAMAN))} testId="hp-stok-lagi">Tampilkan {HALAMAN} lagi</Button>}
      </Keadaan>
    </div>
  );
}
