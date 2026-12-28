/**
 * Tab "Informasi produk" (T-15): satu kartu, tiga kelompok yang barisnya sejajar (Kain, Asal, Harga dan penjualan), lalu keterangan untuk
 * pelanggan di kakinya. Istilahnya sehari-hari dan sama di satu tempat (`catalogLabels`); warna tidak diulang di sini.
 *
 * Nama dan kode pemasok, asal barang, dan harga pokok hanya digambar bila server mengirimnya. "Belum diisi" selalu beserta jalan mengisinya
 * bagi yang boleh mengubah.
 */
import { useState } from "react";
import { Layers3, Pencil, Truck, Wallet } from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import { KolomPasangan } from "../../components/Kotak";
import { canSeeSupplier } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { entityShortById } from "../../utils/entityLabel";
import { formatCurrency, formatQty, isMasked } from "../../utils/formatters";
import { kodePemasokDariKode } from "../../utils/polaKode";
import FamilyDesignBar, { desainArtikel } from "./FamilyDesignBar";
import { asalLabel } from "./kodeProduk";
import { catalogApi, catalogError } from "./catalogApi";
import { axisLabel, useCatalogLabels } from "./catalogLabels";

const besar = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

/** Satu ukuran kain beserta tanda "perkiraan" (angka bawaan impor, belum diukur). */
export const ukuranKain = (family, kunci) => ({ teks: Number(family[kunci]) > 0 ? `${formatQty(family[kunci])} ${kunci === "lebar" ? "m" : "gsm"}` : "", perkiraan: (family.perkiraan || []).includes(kunci) });

export const FamilyInfoTab = ({ family, caps, onUbah, onChanged, summary = null, currentUser }) => {
  const { tahapPanjang, fabricShort } = useCatalogLabels();
  const { entities } = useEntityScope();
  const satuan = family.base_unit || "satuan";
  const [sibuk, setSibuk] = useState(""); const [galat, setGalat] = useState("");
  const diukur = async (k) => {
    if (sibuk) return;
    setSibuk(k); setGalat("");
    try { await catalogApi.save(family.id, { sudah_diukur: [k] }); await onChanged?.(); } catch (e) { setGalat(catalogError(e)); } finally { setSibuk(""); }
  };
  const kosong = (teks = "Belum diisi", tombol = "", bagian = "") => (
    <span className="inline-flex flex-wrap items-baseline gap-x-1.5"><span className="font-normal text-kn-text-2">{teks}</span>
      {caps.update && tombol && <button type="button" className="link-button -my-0.5" onClick={() => onUbah(bagian)}>{tombol}</button>}</span>);
  const ukuran = (k) => { const u = ukuranKain(family, k); return u.teks ? <>{u.teks}{u.perkiraan && <span className="text-kn-warning-text" title="Angka bawaan saat didaftarkan, belum diukur"> (perkiraan)</span>}
    {u.perkiraan && caps.update && <button type="button" className="link-button -my-0.5 ml-1.5" data-testid={`family-diukur-${k}`} title="Nilainya memang hasil ukur: tanda perkiraannya dilepas" disabled={!!sibuk} onClick={() => diukur(k)}>Sudah diukur</button>}</> : kosong("Belum diisi", "Isi", "bahan"); };
  const pemasok = canSeeSupplier(currentUser) ? (family.pemasok || []).map((p) => p.nama).join(", ") || family.supplier : "";
  const kodePemasok = canSeeSupplier(currentUser) ? (family.pemasok || []).map((p) => p.kode).filter(Boolean).join(", ") || kodePemasokDariKode(family.sku_prefix) : "";
  const pengganti = (family.base_fabric_alts || []).map((a) => a.name || "Induk tanpa nama").join(", ");
  const dasar = Number(family.base_price) || isMasked(family.base_price);
  const totals = summary?.totals || {};

  const kain = [
    { nama: "Kategori", nilai: family.category || null },
    { nama: "Jenis kain", nilai: fabricShort(family.fabric_type) || kosong() },
    { nama: "Tahap", nilai: tahapPanjang(family.stage) },
    { nama: "Motif", nilai: family.motif || kosong() },
    family.stage === "yarn" ? { nama: "Nomor benang", nilai: family.yarn_count ? `${family.yarn_count} ${family.yarn_count_system || ""}` : kosong("Belum diisi", "Isi", "bahan") } : { nama: "Gramasi", nilai: ukuran("gramasi"), testId: "family-gramasi" },
    family.stage !== "yarn" && { nama: "Lebar", nilai: ukuran("lebar"), testId: "family-lebar" },
    family.stage !== "yarn" && family.yarn_count && { nama: "Benang", nilai: `${family.yarn_count} ${family.yarn_count_system || ""}` },
    { nama: "Dibedakan oleh", testId: "family-axis-title", nilai: (family.axes || []).length ? family.axes.map((a) => `${axisLabel(a)} (${(a.options || []).length})`).join(", ") : "Satu varian saja" },
  ];
  const asal = [
    pemasok && { nama: "Pemasok", nilai: pemasok, testId: "family-pemasok" },
    kodePemasok && { nama: "Kode pemasok", nilai: kodePemasok },
    family.origin && { nama: "Asal barang", nilai: asalLabel(family.origin) },
    family.pt_pendaftar && { nama: "PT pendaftar", nilai: entityShortById(entities, family.pt_pendaftar, "") || null },
    { nama: "Kain dasar", testId: "family-base-fabric-text", nilai: family.base_fabric_name
      ? <>{family.base_fabric_name}{family.base_fabric_sku_prefix && <span className="font-normal text-kn-text-2"> {family.base_fabric_sku_prefix}</span>}{pengganti && <span className="block font-normal text-kn-text-2" data-testid="family-base-fabric-alts-text">Pengganti: {pengganti}</span>}</>
      : kosong("Tidak ada") },
    desainArtikel(family, !!caps.update && (family.variants || []).length > 0) && { nama: "Desain", nilai: <FamilyDesignBar family={family} canEdit={!!caps.update} onChanged={onChanged} /> },
  ];
  const harga = [
    { nama: "Harga jual dasar", testId: "family-harga-dasar", nilai: dasar ? <>{formatCurrency(family.base_price)} per {satuan}</> : kosong("Belum diisi", "Isi harga", "harga") },
    "hpp" in totals && { nama: "HPP rata-rata", testId: "family-hpp", nilai: totals.hpp != null
      ? <>{formatCurrency(totals.hpp)} per {satuan}<span className="block font-normal text-kn-text-2">dari {Number(totals.hpp_qty_costed || 0).toLocaleString("id-ID")} {satuan} yang bernilai</span></>
      : kosong("Belum ada roll yang bernilai") },
    "harga_pokok" in family && { nama: "HPP perkiraan", testId: "family-hpp-fallback", nilai: Number(family.harga_pokok) || isMasked(family.harga_pokok) ? formatCurrency(family.harga_pokok) : kosong() },
    { nama: "Satuan jual", nilai: besar(satuan) },
    Number(family.yard_per_kg) > 0 && { nama: "Yard per kg", nilai: formatQty(family.yard_per_kg) },
    family.line_code && { nama: "Lini produk", nilai: besar(family.line_code) },
    { nama: "Dijual ke", nilai: !family.exclusivity || family.exclusivity === "umum" ? "Semua pelanggan" : "Hanya lewat sales tertentu" },
  ];
  // Yang tidak boleh melihat pemasok hanya punya satu keterangan asal: pindah ke Kain, bukan satu kolom yang nyaris kosong.
  const adaAsal = asal.filter((x) => x && x.nilai !== null).length > 1;
  if (!adaAsal) kain.push(...asal);
  return (
    <KolomPasangan testId="catalog-info-tab" kolom={[{ judul: "Kain", ikon: Layers3, isi: kain }, adaAsal && { judul: "Asal", ikon: Truck, isi: asal }, { judul: "Harga dan penjualan", ikon: Wallet, isi: harga }]}>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="family-diukur-galat" />
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-fs-13">
        <b className="font-semibold" data-testid="family-description-title">Keterangan untuk pelanggan</b>
        <span data-testid="family-description-text" className={`min-w-0 max-w-[90ch] whitespace-pre-wrap break-words ${family.description ? "" : "text-kn-text-2"}`}>{family.description || "belum ditulis"}</span>
        {caps.update && <Tulis ada={!!family.description} onClick={() => onUbah("deskripsi")} />}
      </div>
    </KolomPasangan>
  );
};

const Tulis = ({ ada, onClick }) => <button type="button" className="link-button" data-testid="family-description-edit" onClick={onClick}><Pencil size={13} aria-hidden="true" />{ada ? "Ubah keterangan" : "Tulis keterangan"}</button>;
