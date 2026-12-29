/**
 * JendelaStok (STOK-1) — satu barang: tujuh kartu, daftar rollnya, dan asal angka Siap dijanjikan. Satu jendela untuk layar Stok, Produk & Varian, kasir,
 * dan katalog; yang boleh dilihat tiap orang ditentukan server (rak dan gudang: `field_visibility.rak`, nilai: `costing.view`).
 */
import { useState } from "react";
import { ArrowLeftRight, BookOpen } from "lucide-react";
import Button from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterChips from "../../components/FilterChips";
import FilterSelect from "../../components/FilterSelect";
import MetricRow from "../../components/MetricRow";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import { canCurrent } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { usePagedList } from "../../hooks/usePagedList";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { sebutPtLain } from "../../utils/ptLain";
import RollJourneyPopup from "../wms/RollJourneyPopup";
import StockCardPanel from "../wms/inventory/StockCardPanel";
import { LIVE_TOPICS_WMS } from "../wms/liveWmsTopics";
import { AsalSiap, DaftarJumlah, idBarang, idGabung, useStokBarang, YangAkanDatang } from "./bagianStok";
import { banyakPanjang, banyakRoll, berisi, KARTU, KEADAAN_ROLL, sisaStok } from "./kartuStok";
import LencanaKeadaan from "./LencanaKeadaan";

const nilaiRoll = (r) => Number(r.length_remaining || 0) * Number(r.unit_cost || r.base_unit_cost || 0);

function kolomRoll({ rak, nilai }) {
  return [
    { key: "roll_no", header: "Roll", mobile: "title", lebar: 130, render: (r) => <b className={rak ? "text-kn-action" : ""}>{r.roll_no}</b> },
    rak ? { key: "gudang", header: "Gudang", mobile: "subtitle", lebar: 150, render: (r) => r.warehouse_name } : { key: "kota", header: "Kota", mobile: "subtitle", render: (r) => r.warehouse_city },
    rak && { key: "rak", header: "Rak", priority: 2, render: (r) => r.bin_code || <span className="text-kn-text-2">Belum punya rak</span> },
    rak && { key: "lot", header: "Lot", priority: 3, lebar: 110, render: (r) => r.lot },
    { key: "panjang", header: "Panjang", align: "right", mobile: "amount", render: (r) => (
      <span>{formatQty(r.length_remaining)} {r.unit}{r.sebagian && <span className="block text-fs-12 text-kn-text-2">{r.sebagian}</span>}</span>) },
    nilai && { key: "nilai", header: "Nilai", align: "right", priority: 5, render: (r) => (r.tanpa_harga ? <span className="text-kn-warning-text">Harga belum diisi</span> : formatCurrency(nilaiRoll(r))) },
    { key: "keadaan", header: "Keadaan", mobile: "badge", render: (r) => <LencanaKeadaan roll={r} testId={`jendela-stok-keadaan-${r.id}`} /> },
    { key: "untuk", header: "Untuk", priority: 1, wrap: true, lebar: 230, render: (r) => <span>{r.untuk || ""}</span> },
  ].filter(Boolean);
}

/** `barang` = baris layar Stok atau barang katalog. `pilihan` = [{ id, label }] barang lain yang bisa dibuka dari jendela ini (varian satu kartu, atau
 *  versi per pemasok). `onMinta(barang)` = tombol "Minta dari PT lain" (hanya bila PT lain punya). */
export default function JendelaStok({ pilihan = [], ...props }) {
  const [id, setId] = useState(idBarang(props.barang));
  if (pilihan.length < 2) return <Isi {...props} />;
  return <Isi key={id} {...props} barang={id === idBarang(props.barang) ? props.barang : { id }} atas={(
    <FilterChips ariaLabel="Barang" value={id} onChange={setId} options={pilihan.map((p) => ({ key: p.id, label: p.label }))} testId={`${props.testId || "jendela-stok"}-pilihan`} />)} />;
}

function Isi({ barang, entityId = "", city = "", customerId = "", keadaanAwal = "", onMinta, onClose, atas = null, testId = "jendela-stok" }) {
  const rak = canCurrent("field_visibility", "rak");
  const nilai = canCurrent("costing", "view");
  const { data, galat, muat } = useStokBarang(barang, { entityId, city, customerId });
  const [keadaan, setKeadaan] = useState(keadaanAwal);
  const [cari, setCari] = useState(barang.cariRoll || "");
  const [kartuBuku, setKartuBuku] = useState(false);
  const [roll, setRoll] = useState("");
  const { go, canOpen } = useAppNav();
  const id = idBarang(barang);
  const pt = entityId && entityId !== "all" ? entityId : "";
  const rolls = usePagedList("/inventory/rolls", { pageSize: 20, search: cari, live: LIVE_TOPICS_WMS.stock, liveAnyEntity: true, enabled: keadaan !== "akan_datang",
    // Yang hanya memegang pesanannya sendiri melihat satu keadaan untuk Dipesan, Keep, dan Disisihkan, sama dengan yang ditulis di barisnya.
    params: { scope: "stok", product_id: id, ...(idGabung(barang).length ? { gabung: idGabung(barang).join(",") } : {}), ...(keadaan ? { keadaan } : {}), ...(pt ? { owner_entity_id: pt } : {}) } });
  const saringan = (k) => (!rak && ["keep", "disisihkan"].includes(k) ? "dipesan" : k);
  const satuan = data?.unit || barang.unit || barang.base_unit || "";
  const nama = data?.product_name || barang.product_name || barang.name || "";
  const kode = data?.sku || barang.sku || "";
  const versi = barang.versi || (idGabung(barang).length ? idGabung(barang).length + 1 : 0);
  const sisa = sisaStok(data?.sisa, satuan);
  const lain = (data?.by_entity || []).filter((e) => !e.own && Number(e.available_qty) > 0);
  const diPtLain = lain.reduce((n, e) => n + Number(e.available_qty), 0);
  const semuaRoll = data ? (data.di_gudang.rolls || 0) + KARTU.filter((k) => k.key === "di_jalan" || k.key === "ke_transit").reduce((n, k) => n + (data.kartu[k.key].rolls || 0), 0) : 0;
  return (
    <DetailPopup open onClose={onClose} testId={testId} maxWidth="max-w-[1320px]" title={nama}
      subtitle={[kode, versi > 1 && `${versi} versi warna`, satuan && `dihitung dalam ${satuan}`].filter(Boolean).join(", ")}
      actions={(
        <>
          {onMinta && diPtLain > 0 && <Button kecil icon={ArrowLeftRight} onClick={() => onMinta({ product_id: id, qty: diPtLain })} testId={`${testId}-minta`}>Minta dari PT lain</Button>}
          {rak && canCurrent("inventory", "view") && <Button kecil icon={BookOpen} onClick={() => setKartuBuku(true)} testId={`${testId}-kartu-buku`}>Kartu stok</Button>}
        </>
      )}>
      <div className="space-y-4">
        {atas}
        <ErrorNotice message={galat} onRetry={muat} testId={`${testId}-galat`} />
        {data?.nilai && (
          <p className="text-fs-13 text-kn-text-2" data-testid={`${testId}-nilai`}>
            Nilai di gudang <b className="text-fs-16 text-kn-text">{formatCurrency(data.nilai.di_gudang)}</b>, di jalan dan Transit <b className="text-kn-text">{formatCurrency(data.nilai.di_jalan)}</b>
            {data.nilai.tanpa_harga > 0 && <span className="text-kn-warning-text">, {formatQty(data.nilai.tanpa_harga)} roll belum diisi harganya</span>}
          </p>
        )}
        {data && diPtLain > 0 && !berisi(data.kartu.tersedia) && (
          // T-43 — kosong di sini bukan berarti tidak ada: PT lain yang punya disebut, dengan namanya bagi yang berhak.
          <p className="notice-bar info !mb-0" data-testid={`${testId}-pt-lain`}>
            <span>{data.di_gudang.rolls === 0 && <b>PT ini belum punya stok. </b>}Bisa diminta dari {sebutPtLain({ unit: satuan, other_entities_available: diPtLain,
              pt_lain: lain.filter((e) => e.visible).map((e) => ({ entity_name: e.entity_name, available: e.available_qty })) })}.
              {!onMinta && canCurrent("internal_request", "create") && !pt && " Pilih satu PT dulu, lalu tekan Minta dari PT lain."}</span>
          </p>
        )}
        <MetricRow testId={`${testId}-kartu`} items={KARTU.map((k) => {
          const x = data?.kartu?.[k.key];
          return { label: k.label, title: k.arti, testId: `${testId}-kartu-${k.key}`, value: !data ? "…" : banyakRoll(x) || banyakPanjang(x, satuan), hint: berisi(x) && banyakRoll(x) ? banyakPanjang(x, satuan) : undefined,
            active: keadaan === saringan(k.key), onClick: () => setKeadaan(keadaan === saringan(k.key) ? "" : saringan(k.key)) };
        })} />
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_280px]">
          <div className="min-w-0 space-y-2">
            {keadaan === "akan_datang" ? <YangAkanDatang daftar={data?.akan_datang} satuan={satuan} testId={`${testId}-datang-daftar`} judul="Belum berupa roll" /> : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-fs-13 text-kn-text-2" data-testid={`${testId}-jumlah`}>
                    <b className="text-fs-14 text-kn-text">{formatQty(keadaan || cari.trim() ? rolls.total || 0 : semuaRoll)} roll</b>
                    {!keadaan && sisa.rolls > 0 && ` ${formatQty(sisa.rolls)} di antaranya belum bisa dipakai${sisa.sebab}`}
                    {!keadaan && sisa.tanpaRoll && `. ${sisa.tanpaRoll}, rollnya belum dipilih`}
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="w-56"><SearchInput value={cari} onChange={setCari} placeholder={rak ? "Cari nomor roll atau lot" : "Cari nomor roll"} ariaLabel="Cari roll barang ini" testId={`${testId}-cari`} /></div>
                    <FilterSelect testId={`${testId}-keadaan`} ariaLabel="Keadaan roll" value={keadaan} onChange={setKeadaan} options={[{ key: "", label: "Semua keadaan" },
                      ...KEADAAN_ROLL.filter((k) => saringan(k.key) === k.key).map((k) => ({ key: k.key, label: k.key === "dipesan" && !rak ? "Sudah dipesan" : k.label }))]} />
                  </div>
                </div>
                <ResponsiveTable testId={`${testId}-roll`} rows={rolls.items} columns={kolomRoll({ rak, nilai })} what="roll" loading={rolls.loading} error={rolls.error || null} onRetry={rolls.refresh}
                  filtered={Boolean(keadaan || cari.trim())} onReset={() => { setKeadaan(""); setCari(""); }} empty="Belum ada rollnya." onRowClick={rak && canCurrent("inventory", "view") ? (r) => setRoll(r.id) : undefined} activeKey={roll || rolls.items.find((r) => r.roll_no === barang.cariRoll)?.id}
                  footer={<PaginationBar {...propHalaman(rolls)} pageSizeOptions={[20, 50, 100]} label="roll" testId={`${testId}-halaman`}
                    exportSpec={rak ? { dataset: "inventory_rolls", label: "roll", locationView: true, entityId: pt || undefined, filters: [["product_id", "eq", id], ["length_remaining", "gt", 0]], search: cari,
                      unsupported: keadaan ? "Saringan keadaan belum bisa diikuti berkasnya. Pilih Semua keadaan, lalu unduh." : "" } : null} />} />
                {rak && canCurrent("inventory", "view") && (
                  <p className="text-fs-12 text-kn-text-2">Tekan satu roll untuk kartunya.
                    {canOpen("stock-rolls") && <> Menahan dan menyisihkan roll ada di bagian Roll. <Button jenis="teks" kecil testId={`${testId}-ke-roll`}
                      onClick={() => { onClose?.(); go("stock-rolls", { preset: { cari: kode, keadaan } }); }}>Buka di Roll</Button></>}
                  </p>
                )}
              </>
            )}
          </div>
          {data && (
            <aside className="space-y-4" data-testid={`${testId}-samping`}>
              <AsalSiap siap={data.siap} satuan={satuan} testId={`${testId}-siap`} />
              {keadaan !== "akan_datang" && <YangAkanDatang daftar={data.akan_datang} satuan={satuan} testId={`${testId}-datang`} />}
              <DaftarJumlah judul={rak ? "Tersedia per gudang" : "Tersedia per kota"} testId={`${testId}-gudang`} isi={[
                ...data.gudang.filter((g) => berisi(g.tersedia)).map((g) => ({ nama: g.name || g.nama_kota || "Kota belum diisi", nilai: banyakRoll(g.tersedia) })),
                data.gudang_lain?.rolls > 0 && { nama: "Semua roll di gudang lain", nilai: banyakRoll(data.gudang_lain) }]} />
              {data.by_entity.length > 1 && <DaftarJumlah judul="Tersedia per PT" testId={`${testId}-pt`} isi={data.by_entity.filter((e) => e.own || Number(e.available_qty) > 0)
                .map((e) => ({ nama: e.entity_name, nilai: banyakRoll({ rolls: e.available_rolls }) }))} />}
            </aside>
          )}
        </div>
      </div>
      {kartuBuku && (
        <DetailModal open framed onClose={() => setKartuBuku(false)} size="lg" label="Kartu stok" testId={`${testId}-buku`}>
          <StockCardPanel productId={id} sku={kode} productName={nama} entityId={pt} onClose={() => setKartuBuku(false)} />
        </DetailModal>
      )}
      {roll && <RollJourneyPopup rollId={roll} onClose={() => { setRoll(""); rolls.refresh({ quiet: true }); muat(); }} />}
    </DetailPopup>
  );
}
