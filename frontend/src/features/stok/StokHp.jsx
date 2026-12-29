/**
 * StokHp (STOK-1, W10) — layar Stok di HP, satu untuk semua peran: cari barang, tekan, lihat rollnya. Yang berbeda hanya yang boleh dilihat, dan itu
 * ditentukan server: orang gudang melihat rak di gudang tugasnya; sales melihat kota, tanpa rak, lot, mutu, dan toko sales lain.
 */
import { useEffect, useRef, useState } from "react";
import { ArrowLeftRight, ScanLine, ShoppingCart } from "lucide-react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import SearchInput from "../../components/SearchInput";
import { can, canCurrent } from "../../config/roles";
import useViewPreset from "../../hooks/useViewPreset";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { sebutPtLain } from "../../utils/ptLain";
import InternalRequestCreateModal from "../internal_requests/InternalRequestCreateModal";
import { Keadaan, MuatLagi, Subhalaman, TombolBawah, useMuat, useTunda } from "../mobile/bersama/bagian";
import { LIVE_TOPICS_WMS } from "../wms/liveWmsTopics";
import { AsalSiap, DaftarJumlah, idBarang, idGabung, useStokBarang, YangAkanDatang } from "./bagianStok";
import { banyakPanjang, banyakRoll, barangDariRoll, BELUM_BISA, berisi, janjiDulu, kakiSiap, KARTU, sisaStok } from "./kartuStok";
import LencanaKeadaan from "./LencanaKeadaan";

const HALAMAN = 30;
const SARING = [{ key: "", label: "Semua barang" }, ...[...KARTU, BELUM_BISA].map((k) => ({ key: k.key, label: k.label })), { key: "menipis", label: "Menipis" },
  { key: "empty", label: "Habis" }, { key: "short", label: "Ditunggu pesanan" }, { key: "interco", label: "Ada di PT lain" }];

const roll = (isi) => banyakRoll(isi) || "0 roll";

/** Kalimat kecil di bawah nama barang: dari berapa roll di sini, atau kenapa tidak ada yang tersedia. */
export function keteranganBarang(r, janji = false) {
  const tunggu = kakiSiap(r.siap, r.unit).join(", ");
  if (janji) return tunggu ? `Siap dijanjikan, ${tunggu}` : `Siap dijanjikan, tersedia ${roll(r.kartu.tersedia)}`;
  if (Number(r.kartu.tersedia.rolls) > 0) return r.di_gudang.rolls > r.kartu.tersedia.rolls ? `Tersedia, dari ${formatQty(r.di_gudang.rolls)} roll di sini` : "Tersedia";
  const pesanan = (Number(r.kartu.dipesan.rolls) || 0) + (Number(r.kartu.keep.rolls) || 0);
  if (pesanan > 0) return `${formatQty(pesanan)} roll sudah dipesan`;
  if (r.di_gudang.rolls > 0) return `${formatQty(r.di_gudang.rolls)} roll di sini belum bisa dipakai`;
  if (berisi(r.kartu.akan_datang)) return `${roll(r.kartu.akan_datang)} akan datang`;
  return r.other_entities_available > 0 ? "Ada di PT lain" : "Habis";
}

function Kotak({ label, isi, satuan, aktif = false, onTekan, testId }) {
  const Tag = onTekan ? "button" : "div";
  return (
    <Tag {...(onTekan ? { type: "button", onClick: onTekan, "aria-pressed": aktif } : {})} data-testid={testId}
      className={`m-press min-h-touch rounded-xl border p-2.5 text-left ${aktif ? "border-kn-action bg-kn-action-soft" : "border-kn-divider bg-white"}`}>
      <span className="block kn-hp-support">{label}</span>
      <span className="block kn-hp-title tabular-nums">{banyakRoll(isi) || banyakPanjang(isi, satuan)}</span>
      {banyakRoll(isi) && <span className="block kn-hp-support tabular-nums">{banyakPanjang(isi, satuan)}</span>}
    </Tag>
  );
}

/** Nilai menurut harga pokok roll; hanya bagi pemegang `costing.view`, server tidak mengirimnya ke yang lain. */
function Nilai({ isi, testId }) {
  return (
    <div className="m-card p-3.5" data-testid={testId}>
      <p className="kn-hp-support">Nilai di gudang</p>
      <p className="text-fs-24 font-bold tabular-nums">{formatCurrency(isi.di_gudang)}</p>
      <p className="kn-hp-support">{[`Di jalan dan Transit ${formatCurrency(isi.di_jalan)}`, isi.tanpa_harga > 0 && `${formatQty(isi.tanpa_harga)} roll belum diisi harganya`].filter(Boolean).join(", ")}</p>
    </div>
  );
}

function BarisRoll({ r, rak, onBuka, sorot = false }) {
  const ket = rak ? [r.bin_code ? `Rak ${r.bin_code}` : "Belum punya rak", r.untuk ? `untuk ${r.untuk}` : r.lot && `Lot ${r.lot}`] : [r.warehouse_city, r.untuk];
  const isi = (
    <>
      <span className="min-w-0 flex-1">
        <span className="block kn-hp-info font-semibold">{r.roll_no}</span>
        <span className="block kn-hp-support">{ket.filter(Boolean).join(", ")}</span>
        {r.sebagian && <span className="block kn-hp-support">{r.sebagian}</span>}
      </span>
      <span className="shrink-0 text-right"><span className="block kn-hp-info tabular-nums">{formatQty(r.length_remaining)} {r.unit}</span><LencanaKeadaan roll={r} testId={`hp-stok-keadaan-${r.id}`} /></span>
    </>
  );
  const kelas = `m-list-row w-full text-left ${sorot ? "bg-kn-action-soft" : ""}`;
  return onBuka ? <button type="button" className={`${kelas} m-press min-h-touch`} onClick={onBuka} data-testid={`hp-stok-roll-${r.id}`}>{isi}</button> : <div className={kelas} data-testid={`hp-stok-roll-${r.id}`}>{isi}</div>;
}

function Barang({ barang, entityId, janji, buka, onPesan, onMinta, onTutup }) {
  const rak = canCurrent("field_visibility", "rak");
  const { data, galat, muat } = useStokBarang(barang, { entityId });
  const [cari, setCari] = useState(barang.cariRoll || "");
  const cariRoll = useTunda(cari.trim());
  const [pilih, setPilih] = useState(barang.cariRoll ? "" : "tersedia");
  const id = idBarang(barang);
  const pt = entityId && entityId !== "all" ? { owner_entity_id: entityId } : {};
  const datang = pilih === "akan_datang";
  const rolls = useMuat(datang ? "" : "/inventory/rolls", { bertahap: HALAMAN, cara: "halaman", topik: LIVE_TOPICS_WMS.stock,
    params: { scope: "stok", product_id: id, ...(idGabung(barang).length ? { gabung: idGabung(barang).join(",") } : {}), ...(rak && pilih ? { keadaan: pilih } : {}), ...(cariRoll ? { q: cariRoll } : {}), ...pt } });
  const satuan = data?.unit || barang.unit || "";
  const nama = data?.product_name || barang.product_name || barang.name;
  const lain = (data?.by_entity || []).filter((e) => !e.own && Number(e.available_qty) > 0);
  const ptLain = { rolls: lain.reduce((n, e) => n + Number(e.available_rolls || 0), 0), qty: lain.reduce((n, e) => n + Number(e.available_qty || 0), 0) };
  const sisa = sisaStok(data?.sisa, satuan);
  // Kotak "Di jalan" untuk gudang hanya bila ada isinya: yang ditunggu di gudangnya biasanya PO.
  const kotak = KARTU.filter((k) => k.key !== "di_jalan" || berisi(data?.kartu?.di_jalan));
  return (
    <Subhalaman judul={nama} onTutup={onTutup} testId="hp-stok-barang">
      <ErrorNotice message={galat} onRetry={muat} testId="hp-stok-galat" />
      {!data && !galat && <div className="m-card h-24 animate-pulse" data-testid="hp-stok-memuat" />}
      {data?.nilai && <Nilai isi={data.nilai} testId="hp-stok-nilai-barang" />}
      {data && !rak && (
        <>
          <div className="m-card p-3.5" data-testid="hp-stok-tersedia">
            <p className="kn-hp-support">Tersedia, bisa dipesan sekarang</p>
            <p className="text-fs-24 font-bold tabular-nums">{roll(data.kartu.tersedia)}</p>
            <p className="kn-hp-info">{[banyakPanjang(data.kartu.tersedia, satuan), data.gudang.filter((g) => berisi(g.tersedia)).map((g) => `${g.nama_kota || "Kota belum diisi"} ${roll(g.tersedia)}`).join(", ")].filter(Boolean).join(": ")}</p>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <Kotak label="Di jalan" isi={data.kartu.di_jalan} satuan={satuan} testId="hp-stok-kotak-di_jalan" />
            <Kotak label="Akan datang" isi={data.kartu.akan_datang} satuan={satuan} aktif={datang} onTekan={() => setPilih(datang ? "" : "akan_datang")} testId="hp-stok-kotak-akan_datang" />
            <Kotak label="Di PT lain" isi={ptLain} satuan={satuan} testId="hp-stok-kotak-pt_lain" />
          </div>
        </>
      )}
      {data && rak && (
        <>
          {janji && <div className="m-card p-3.5"><AsalSiap siap={data.siap} satuan={satuan} testId="hp-stok-siap" /></div>}
          <div className="grid grid-cols-3 gap-2">
            {kotak.map((k) => <Kotak key={k.key} label={k.pendek || k.label} isi={data.kartu[k.key]} satuan={satuan} aktif={pilih === k.key} onTekan={() => setPilih(pilih === k.key ? "" : k.key)} testId={`hp-stok-kotak-${k.key}`} />)}
          </div>
          {sisa.rolls > 0 && <p className="kn-hp-support" data-testid="hp-stok-sisa">{formatQty(sisa.rolls)} roll lagi belum bisa dipakai{sisa.sebab}. <button type="button" className="font-semibold text-kn-action underline" onClick={() => setPilih("belum_bisa")} data-testid="hp-stok-lihat-sisa">Lihat rollnya</button></p>}
          {data.gudang_lain?.rolls > 0 && <p className="kn-hp-support" data-testid="hp-stok-gudang-lain">Gudang lain {banyakRoll(data.gudang_lain)}, {banyakPanjang(data.gudang_lain, satuan)}.</p>}
        </>
      )}
      {datang && data && !data.akan_datang.length ? <EmptyState compact title="Belum ada yang akan datang." testId="hp-stok-datang-kosong" /> : datang ? <div className="m-card p-3.5"><YangAkanDatang daftar={data?.akan_datang} satuan={satuan} testId="hp-stok-datang" judul="Belum berupa roll" /></div> : (
        <>
        <SearchInput value={cari} onChange={setCari} placeholder={rak ? "Cari nomor roll atau lot" : "Cari nomor roll"} ariaLabel="Cari roll barang ini" testId="hp-stok-cari-roll" className="kn-search-touch" />
        <Keadaan muat={rolls} apa="roll" jumlah={rolls.baris.length} saring={Boolean(cariRoll)} onReset={() => { setCari(""); setPilih(""); }} kosong={pilih && rak ? "Tidak ada roll di kotak ini." : "Belum ada rollnya."} testId="hp-stok-roll">
          <div className="m-card px-3" data-testid="hp-stok-roll-daftar">{rolls.baris.map((r) => <BarisRoll key={r.id} r={r} rak={rak} sorot={r.roll_no === barang.cariRoll} onBuka={buka && rak ? () => buka("scan", { kode: r.roll_no }) : undefined} />)}</div>
          <MuatLagi muat={rolls} apa="roll" testId="hp-stok-roll-lagi" />
        </Keadaan>
        </>
      )}
      {data && rak && data.gudang.length > 1 && <div className="m-card p-3.5"><DaftarJumlah judul="Tersedia per gudang" testId="hp-stok-per-gudang" isi={data.gudang.map((g) => ({ nama: g.name, nilai: roll(g.tersedia) }))} /></div>}
      {data && ptLain.qty > 0 && !berisi(data.kartu.tersedia) && (
        <p className="notice-bar info !mb-0" data-testid="hp-stok-pt-lain"><span>Bisa diminta dari {sebutPtLain({ unit: satuan, other_entities_available: ptLain.qty,
          pt_lain: lain.filter((e) => e.visible).map((e) => ({ entity_name: e.entity_name, available: e.available_qty })) })}.</span></p>
      )}
      {onMinta && ptLain.qty > 0 && !berisi(data?.kartu?.tersedia) && <Button className="btn-touch w-full" icon={ArrowLeftRight} onClick={() => onMinta({ product_id: id, qty: "" })} testId="hp-stok-minta">Minta dari PT lain</Button>}
      {onPesan && <TombolBawah testId="hp-stok-bawah"><Button jenis="utama" className="btn-touch" icon={ShoppingCart} onClick={() => onPesan(barang)} testId="hp-stok-pesan">Pesan barang ini</Button></TombolBawah>}
    </Subhalaman>
  );
}

/** `buka(layar, param)` = pembuka layar aplikasi HP gudang (pindai, kartu roll). `onPesan(barang)` = tombol pesan untuk yang berjualan. */
export default function StokHp({ user, selectedEntity = "all", buka, onPesan }) {
  const perms = user?.permissions || {};
  const janji = janjiDulu(perms, can);
  const [q, setQ] = useState("");
  const [saring, setSaring] = useState("");
  const [pilih, setPilih] = useState(null);
  const [minta, setMinta] = useState(null);
  const [kabar, setKabar] = useState("");
  const cari = useTunda(q.trim());
  useViewPreset("inventory-board", (p) => { if (p.saring !== undefined && SARING.some((s) => s.key === p.saring)) setSaring(p.saring); if (p.cari !== undefined) setQ(p.cari || ""); });
  const pt = selectedEntity && selectedEntity !== "all" ? { owner_entity_id: selectedEntity } : {};
  const barang = useMuat("/inventory/status-board", { params: { q: cari, tab: saring || (buka ? "ada" : ""), ...pt }, bertahap: HALAMAN, cara: "halaman", topik: LIVE_TOPICS_WMS.stock });
  const bolehMinta = can(perms, "internal_request", "create") && Boolean(pt.owner_entity_id);
  const ringkas = useMuat(can(perms, "costing", "view") ? "/inventory/status-board" : "", { params: { ringkas: true, ...pt } });
  const dariRoll = useRef("");   // nomor roll yang lengkap langsung membuka barangnya, sekali untuk tiap nomor
  const barisRoll = barangDariRoll(barang.data, cari);
  useEffect(() => {
    if (!cari) dariRoll.current = "";
    if (!barisRoll || dariRoll.current === barisRoll.cariRoll) return;
    dariRoll.current = barisRoll.cariRoll;
    setPilih(barisRoll);
  }, [barisRoll?.cariRoll, cari]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (pilih) return (
    <>
      <Barang barang={pilih} entityId={selectedEntity} janji={janji} buka={buka} onTutup={() => setPilih(null)} onPesan={onPesan} onMinta={bolehMinta ? setMinta : undefined} />
      <InternalRequestCreateModal open={Boolean(minta)} prefillProductId={minta?.product_id || ""} prefillQty={minta?.qty || ""} onClose={() => setMinta(null)}
        onCreated={(doc) => { setMinta(null); setPilih(null); setKabar(`Permintaan ${doc?.number || ""} terkirim ke PT lain.`); }} />
    </>
  );
  return (
    <div className="space-y-3" data-testid="hp-stok">
      <div className="sticky top-0 z-20 -mx-[14px] flex gap-2 bg-white px-[14px] py-2">
        <div className="min-w-0 flex-1"><SearchInput value={q} onChange={setQ} placeholder="Cari barang atau nomor roll" ariaLabel="Cari stok" testId="hp-stok-cari" className="kn-search-touch" /></div>
        <FilterSelect testId="hp-stok-saring" ariaLabel="Keadaan stok" value={saring} onChange={setSaring} options={SARING} />
      </div>
      {ringkas.data?.nilai && !cari && <Nilai isi={ringkas.data.nilai} testId="hp-stok-nilai" />}
      {kabar && <p className="notice-bar success" data-testid="hp-stok-kabar">{kabar}</p>}
      <Keadaan muat={barang} apa="barang" jumlah={barang.baris.length} saring={Boolean(cari || saring)} onReset={() => { setQ(""); setSaring(""); }} kosong={buka ? "Belum ada stok di gudang Anda." : "Belum ada barang."} testId="hp-stok-daftar">
        <div className="m-card px-3" data-testid="hp-stok-barang-daftar">
          {barang.baris.map((r) => {
            const angka = janji ? r.siap : r.kartu.tersedia;
            return (
              <button key={r.product_id} type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={() => setPilih(r)} data-testid={`hp-stok-${r.product_id}`}>
                <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{r.product_name || r.sku}</span><span className="block kn-hp-support">{keteranganBarang(r, janji)}</span></span>
                <span className="shrink-0 text-right"><span className="block kn-hp-info font-semibold tabular-nums">{banyakRoll(angka) || banyakPanjang(angka, r.unit)}</span><span className="block kn-hp-support tabular-nums">{banyakPanjang(angka, r.unit)}</span></span>
              </button>
            );
          })}
        </div>
        <MuatLagi muat={barang} apa="barang" testId="hp-stok-lagi" />
      </Keadaan>
      {buka && <TombolBawah testId="hp-stok-bawah"><Button jenis="utama" className="btn-touch" icon={ScanLine} onClick={() => buka("scan")} testId="hp-stok-pindai">Pindai roll</Button></TombolBawah>}
    </div>
  );
}
