/**
 * VarianRincian — rincian satu varian (T-14): kepala, stok menurut pemiliknya, harga dan keterangan, lalu fotonya; semuanya di dalam satu kartu.
 *
 *  · Stok ditulis sekali. Barang yang adanya di PT lain bukan "0 merah": disebut milik siapa, dan yang berhak bisa langsung memintanya.
 *  · Yang belum diisi ditulis "Belum diisi" dengan jalan mengisinya; warna pemasok dan warna pelanggan tampil hanya bila ada isinya.
 *  · Nama pemasok, mutu, dan asal disamarkan server; yang tidak dikirim tidak digambar sebagai kolom kosong.
 * `sendirian` = artikelnya hanya punya satu varian: bagiannya dibagi dua kolom selebar halaman.
 */
import { useState } from "react";
import { ChevronRight, Copy, Info, Pencil, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { AngkaSebaris, Blok, Pasangan, angka } from "../../components/Kotak";
import PilihRoll from "../../components/PilihRoll";
import ProductColorChip from "../../components/ProductColorChip";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import { StockFiguresDetail } from "../../components/StockFigures";
import TitikWarna from "../../components/TitikWarna";
import { can, canSeeSupplier } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { useEntityScope } from "../../context/EntityScopeContext";
import { notifySuccess } from "../../utils/feedback";
import { entityShortById } from "../../utils/entityLabel";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { copyText } from "../../utils/salinTeks";
import { canSeeSourcing } from "../../utils/sourcingVisibility";
import InternalRequestCreateModal from "../internal_requests/InternalRequestCreateModal";
import GantiHargaBarang from "../sales/GantiHargaBarang";
import { MasterUsageText, useMasterUsage } from "./MasterUsagePanel";
import { VariantMedia } from "./VariantMedia";
import useStokVarian, { dipesan, pemilikStok } from "./useStokVarian";
import { judulVarian, statusVarian } from "./varianBaris";

const roll = (n) => `${formatQty(n)} roll`;

function BlokStok({ b, satuan, cakupan, currentUser, className }) {
  const { selectedEntity, entities } = useEntityScope();
  const satu = b.anggota.length === 1;
  const { data, galat } = useStokVarian(satu ? b.id : "");
  const [rincian, setRincian] = useState(false);
  const [minta, setMinta] = useState(false);
  const pt = selectedEntity !== "all" ? entityShortById(entities, selectedEntity, "PT Anda") : "";
  const bernama = canSeeSourcing(currentUser);
  const memuat = satu && !data && !galat;
  const sel = (nama, r, n, ket) => ({ nama, nilai: angka(memuat, roll(r)), ket: memuat ? " " : ket || `${formatQty(n)} ${satuan}` });
  const pemilik = bernama ? pemilikStok(data) : [];
  const lain = pemilik.find((e) => !e.own), milikPt = pt && pemilik.some((e) => e.own);
  const pesan = dipesan(data);
  // Milik PT = semua gudangnya. Yang bekerja di satu kota juga diberi tahu berapa yang ada di kotanya (INV-PRODUK-02).
  const kota = pt && cakupan?.site_ids?.length > 0 && b.rollSendiri > 0 ? `${roll(b.rollKota)} di ${(cakupan.site_names || []).join(", ") || "kota Anda"}` : "";
  const ketPt = (n) => <>{formatQty(n)} {satuan}, PT Anda{kota && <span className="block" data-testid="catalog-stok-kota">{kota}</span>}</>;
  const items = bernama && satu && !galat ? [
    ...pemilik.map((e) => ({ ...sel(`Milik ${entityShortById(entities, e.entity_id, e.entity_name)}`, e.available_rolls, e.available_qty, e.own && pt ? ketPt(e.available_qty) : ""), testId: `catalog-stok-${e.entity_id}` })),
    // PT yang sedang dilihat tetap disebut walau belum pernah punya barangnya.
    pt && !milikPt && { ...sel(`Milik ${pt}`, b.rollSendiri, b.jumlahSendiri, ketPt(b.jumlahSendiri)), testId: "catalog-stok-sendiri" },
    !pt && !pemilik.length && sel("Semua PT", b.roll, b.jumlah),
  ] : [
    pt && { nama: `Milik ${pt}`, nilai: roll(b.rollSendiri), ket: ketPt(b.jumlahSendiri), testId: "catalog-stok-sendiri" },
    { nama: pt ? "Semua PT" : "Tersedia", nilai: roll(b.roll), ket: `${formatQty(b.jumlah)} ${satuan}`, testId: "catalog-stok-semua" },
  ];
  if (satu && !galat) items.push({ nama: "Dipesan pelanggan", nilai: angka(memuat, roll(pesan.roll)), ket: memuat ? " " : pesan.jumlah > 0 ? `${formatQty(pesan.jumlah)} ${satuan}, belum dikirim` : "tidak ada", testId: "catalog-stok-dipesan" });
  const ajak = pt && !(b.jumlahSendiri > 0) && b.jumlah > 0 && can(currentUser?.permissions, "internal_request", "create");
  return (
    <Blok judul="Stok" testId="catalog-selected-stock" className={className}
      kanan={<Button jenis="teks" kecil testId="catalog-selected-figures" onClick={() => setRincian(true)}>{b.roll > 0 ? `Lihat ${roll(b.roll)}` : "Lihat rincian"}<ChevronRight size={14} aria-hidden="true" /></Button>}>
      <AngkaSebaris items={items} testId="catalog-stok" />
      <PilihRoll data={b.pilihRoll} satuan={satuan} awalan={pt ? "Semua PT: " : ""} className="mt-2 text-fs-13" testId="catalog-stok-pilih-roll" />
      {galat && <ErrorNotice message={galat} testId="catalog-stok-galat" />}
      {ajak && (
        <div className="notice-bar info !mb-0 mt-3" data-testid="catalog-minta-barang">
          <Info size={16} aria-hidden="true" />
          <span>{pt} belum punya {b.v.variant_attrs?.color ? "warna" : "barang"} ini. Barangnya bisa diminta ke {lain ? entityShortById(entities, lain.entity_id, lain.entity_name) : "PT lain"}.</span>
          <span className="kn-notice-actions"><button type="button" data-testid="catalog-minta-barang-buka" onClick={() => setMinta(true)}>Minta barang</button></span>
        </div>
      )}
      {rincian && <StockFiguresDetail productIds={b.anggota.map((a) => a.id)} productLabels={Object.fromEntries(b.anggota.map((a) => [a.id, a.sku]))} onClose={() => setRincian(false)} testId="catalog-stok-rincian" />}
      {minta && <InternalRequestCreateModal open prefillProductId={b.id} onClose={() => setMinta(false)}
        onCreated={(doc) => { setMinta(false); notifySuccess(`${doc?.number || "Permintaan"} diajukan, menunggu ditindak.`); }} />}
    </Blok>
  );
}

function BlokKeterangan({ b, satuan, usage, bolehUbah, bolehWarna, currentUser, artikel, onHarga, className, kelas }) {
  const { canOpen, go } = useAppNav();
  const v = b.v, pemasokTampak = canSeeSupplier(currentUser);
  const alias = pemasokTampak ? (v.supplier_codes || []).map((c) => [c.supplier_item_name, c.supplier_color, c.supplier_sku && `kode ${c.supplier_sku}`, c.supplier_name && `dari ${c.supplier_name}`].filter(Boolean).join(", ")).filter(Boolean) : [];
  const versi = alias.length ? alias.join("; ") : pemasokTampak ? [v.source_name, v.source_color].filter(Boolean).join(", ") : "";
  const cocokkan = bolehWarna && canOpen("color-library")
    ? () => go("color-library", { preset: { tab: "cocok", cari: /^\d+[A-Z]?$/i.test(b.nama) ? artikel : b.nama } }) : null;
  return (
    <Blok judul="Harga dan keterangan" testId="catalog-selected-info" className={className}>
      <Pasangan kelas={kelas} isi={[
        { nama: "Harga jual", testId: "catalog-selected-price", nilai: b.tanpaHarga
          ? <span className="inline-flex flex-wrap items-baseline gap-x-1.5"><span className="font-semibold text-kn-warning-text">Belum diisi</span><GantiHargaBarang productId={b.id} permissions={currentUser?.permissions} jenis="tautan" teks="Isi harga" testId="catalog-isi-harga" onSaved={onHarga} /></span>
          : <span className="inline-flex flex-wrap items-baseline gap-x-1.5"><span><b className="font-bold">{formatCurrency(b.harga)}</b> per {satuan}</span><GantiHargaBarang productId={b.id} permissions={currentUser?.permissions} jenis="tautan" teks="Ganti" testId="catalog-ganti-harga" onSaved={onHarga} /></span> },
        { nama: "Dipakai di", nilai: bolehUbah && <MasterUsageText kind="product" info={usage.info} err={usage.err} /> },
        { nama: "Pustaka Warna", testId: "catalog-selected-colors", nilai: v.color_ref ? <ProductColorChip product={v} />
          : (v.variant_attrs?.color || b.hex) && (b.hex ? "Sudah dicocokkan"
            : <span className="inline-flex flex-wrap items-baseline gap-x-1.5">Belum dicocokkan{cocokkan && <button type="button" className="link-button -my-0.5" data-testid="catalog-cocokkan" onClick={cocokkan}>Cocokkan</button>}</span>) },
        { nama: "Pemasok", testId: "catalog-selected-pemasok", nilai: b.pemasok },
        { nama: "Versi pemasok", testId: "catalog-selected-supplier-alias", nilai: versi },
        { nama: "Pemenang R&D", nilai: pemasokTampak && v.rnd_supplier && [v.rnd_supplier.name, v.rnd_supplier.contract_number && `kontrak ${v.rnd_supplier.contract_number}`].filter(Boolean).join(", ") },
        { nama: "Warna pelanggan", nilai: v.customer_color },
        { nama: "Khusus untuk", nilai: v.exclusive_customer_id && (v.exclusive_customer_name || "satu pelanggan") },
      ]} />
    </Blok>
  );
}

export default function VarianRincian({ family, b, meta, currentUser, canPurge, onUbah, onChanged, sendirian = false, tulisMutu = false, mintaFoto = 0, cakupan = null }) {
  const caps = meta?.permissions || {};
  const bolehUbah = !!caps.update;
  const usage = useMasterUsage("product", b.id, bolehUbah);
  const [label, nada] = statusVarian(b.v);
  const satuan = b.v.base_unit || family.base_unit || "";
  const salin = async () => { if (await copyText(b.v.sku)) notifySuccess("Kode disalin."); };
  return (
    <div data-testid="catalog-variant-detail" data-varian={b.id}>
      <header className="section-head !py-2.5">
        <div className="flex min-w-0 items-center gap-3">
          <TitikWarna hex={b.hex} nama={b.nama} ukuran={28} />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <h3 className="kn-modal-title min-w-0 break-words" data-testid="catalog-selected-name">{judulVarian(b.v)}</h3>
              {tulisMutu && b.mutu && <span className="text-fs-13 text-kn-text-2" data-testid="catalog-selected-grade">Grade {b.mutu}</span>}
              <StatusBadge tone={nada} label={label} testId="catalog-selected-status" />
            </div>
            <p className="flex items-center gap-1 text-fs-12 text-kn-text-2">
              <code className="min-w-0 break-all font-mono" data-testid="catalog-selected-sku">{b.v.sku}</code>
              <button type="button" className="link-button max-sm:min-h-8 max-sm:min-w-8 max-sm:justify-center" aria-label="Salin kode" title="Salin kode" data-testid="catalog-salin-kode" onClick={salin}><Copy size={13} aria-hidden="true" /></button>
            </p>
          </div>
        </div>
        {bolehUbah && (
          <div className="flex shrink-0 items-center gap-2 max-sm:self-start">
            <Button kecil icon={Pencil} testId="catalog-edit-variant" className="max-sm:!hidden" onClick={() => onUbah("")}>Ubah SKU</Button>
            <IconButton icon={Pencil} label="Ubah SKU" testId="catalog-edit-variant-hp" className="sm:!hidden" onClick={() => onUbah("")} />
            <RowMenu label="Lainnya" testId="catalog-variant-more-button" items={[canPurge && usage.info && {
              key: "purge", label: "Hapus permanen SKU", icon: Trash2, bahaya: true, testId: "master-purge-product", disabled: !usage.info.can_delete,
              ket: "SKU belum pernah dipakai, dihapus selamanya", title: usage.info.can_delete ? undefined : "Sudah dipakai dokumen atau stok. Nonaktifkan lewat Ubah SKU.",
              onClick: () => usage.purge(onChanged) }]} />
          </div>
        )}
      </header>
      <div className={sendirian ? "lg:grid lg:grid-cols-2" : ""}>
        <BlokStok b={b} satuan={satuan} cakupan={cakupan} currentUser={currentUser} />
        <BlokKeterangan b={b} satuan={satuan} usage={usage} bolehUbah={bolehUbah} bolehWarna={can(currentUser?.permissions, "color", "update")} currentUser={currentUser} artikel={family.name}
          onHarga={onChanged} className={sendirian ? "lg:border-l lg:!border-t-0" : ""} kelas={sendirian ? "gap-y-2" : undefined} />
        <VariantMedia key={b.id} product={b.v} kembar={b.anggota.filter((a) => a.id !== b.id)} meta={meta} onChanged={onChanged} minta={mintaFoto} className={sendirian ? "lg:col-span-2" : ""} />
      </div>
    </div>
  );
}
