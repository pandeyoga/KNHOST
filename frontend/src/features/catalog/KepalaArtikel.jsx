/** Kepala rincian artikel (T-12, T-13): foto, nama, kode, empat angka pokok, tombol, dan tab isinya dalam satu kartu. Warna tidak diulang. */
import { useState } from "react";
import { Archive, Camera, Link2, MoreHorizontal, Package, Pencil, Plus, Settings2 } from "lucide-react";
import Button from "../../components/Button";
import { KepalaKartu } from "../../components/DetailParts";
import { angka } from "../../components/Kotak";
import MediaLightbox from "../../components/MediaLightbox";
import PageTabs from "../../components/PageTabs";
import { mediaUrl } from "../../components/ProductGallery";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import { useAppNav } from "../../context/AppNavContext";
import { useSubpageBack } from "../sales/mobile/subpageBack";
import { onImageError } from "../../utils/productImage";
import { formatQty } from "../../utils/formatters";
import { isIndukKodeBaru } from "./kodeProduk";
import { useCatalogLabels } from "./catalogLabels";
import { ukuranKain } from "./FamilyInfoTab";
import { fotoVarian } from "./varianBaris";

/** Foto artikel = foto utama varian pertama yang punya, lalu foto varian mana pun yang disetujui, lalu gambar lama induknya. */
export function sampulArtikel(family) {
  const v = family.variants || [];
  const utama = v.map((x) => fotoVarian(x).find((m) => m.id === x.cover_media_id)).find(Boolean) || v.map((x) => fotoVarian(x)[0]).find(Boolean);
  const url = utama?.url || v.find((x) => x.image)?.image || family.image || "";
  return url ? { url: mediaUrl(url), filename: utama?.filename || family.name, content_type: utama?.content_type || "image/jpeg" } : null;
}

export default function KepalaArtikel({ family, caps, summary, jumlah, mutu, onBack, tab, onTab, tabs, onAksi }) {
  const { fabricShort, stageShort } = useCatalogLabels();
  const { canOpen } = useAppNav();
  const [besar, setBesar] = useState(false);
  const diKepala = useSubpageBack(onBack, true, family.name);
  const belum = <span className="text-fs-14 font-semibold text-kn-text-2">Belum diisi</span>;
  const n = (family.variants || []).length, sampul = sampulArtikel(family);
  const arsip = family.status === "archived", satuan = family.base_unit || "";
  const ukuran = (nama, kunci, testId) => {
    const u = ukuranKain(family, kunci);
    if (!u.teks && !caps.update) return null;
    return { nama, testId, nilai: u.teks || belum, awas: true,
      ket: u.teks ? u.perkiraan && "perkiraan" : <button type="button" className="link-button -mx-1 -my-0.5" onClick={() => onAksi("ubah", "bahan")}>Isi</button> };
  };
  return (
    <>
      <KepalaKartu testId="catalog-family-hero" onBack={diKepala ? undefined : onBack} backLabel="Semua produk" backTestId="catalog-back"
        gambar={sampul
          ? <button type="button" className="kn-kepala-gambar" aria-label="Perbesar foto artikel" data-testid="catalog-hero-image" onClick={() => setBesar(true)}><img src={sampul.url} alt={family.name} onError={onImageError} /></button>
          : caps.update && n > 0
            ? <button type="button" className="kn-kepala-gambar is-kosong" title="Tambah foto ke varian yang sedang dipilih" data-testid="catalog-hero-foto" onClick={() => onAksi("foto")}><Camera size={20} aria-hidden="true" /><span>Tambah<br />foto</span></button>
            : <div className="kn-kepala-gambar is-kosong" aria-hidden="true"><Package size={22} /></div>}
        title={family.name} titleTestId="catalog-title" kode={family.sku_prefix} kodeTestId="catalog-sku-prefix" ketTestId="catalog-subtitle"
        ket={[fabricShort(family.fabric_type), stageShort(family.stage), mutu.length > 1 && `Grade ${mutu.join(", ")}`].filter(Boolean).join(" · ")}
        badges={<StatusBadge testId="catalog-status" status={arsip ? "archived" : "active"} label={arsip ? "Diarsipkan" : "Aktif"} />}
        angkaTestId="catalog-hero-specs" angka={[
          { nama: "Total stok, semua PT", testId: "hero-fact-stock", nilai: angka(!summary, `${formatQty(jumlah.roll)} roll`), ket: summary ? `${formatQty(jumlah.jumlah)} ${satuan}` : " " },
          { nama: "Varian", testId: "hero-fact-sku", nilai: String(jumlah.varian), ket: summary ? `${jumlah.ada} ada stok` : " " },
          family.stage === "yarn" ? { nama: "Nomor benang", testId: "hero-fact-benang", nilai: family.yarn_count ? `${family.yarn_count} ${family.yarn_count_system || ""}` : belum } : ukuran("Gramasi", "gramasi", "hero-fact-gsm"),
          family.stage !== "yarn" && ukuran("Lebar", "lebar", "hero-fact-width"),
        ]}
        aksi={<>
          <RowMenu teks="Lainnya" icon={MoreHorizontal} sempit label="Lainnya" testId="catalog-more-button" items={[
            caps.create && (family.axes || []).length > 0 && { key: "satu", label: "Tambah satu varian", icon: Plus, testId: "catalog-add-single", ket: "Isi kode, harga, dan versi pemasoknya sekaligus", onClick: () => onAksi("satu") },
            // KODE — SKU lain tidak bisa ditautkan ke induk berkode baru (server 400 KODE_INDUK_BEDA): pilihan disembunyikan.
            caps.update && !isIndukKodeBaru(family) && { key: "tautkan", label: "Tautkan SKU lama", icon: Link2, testId: "catalog-link-existing", ket: "Masukkan SKU yang sudah ada ke artikel ini, dokumennya tetap", onClick: () => onAksi("tautkan") },
            caps.rnd_view && canOpen("settings-cfg-rnd") && { key: "kebijakan", label: "Kebijakan produk baru", icon: Settings2, testId: "catalog-rnd-policy", ket: "Aturan status barang yang baru dibuat", onClick: () => onAksi("kebijakan") },
            caps.delete && !arsip && { key: "arsip", label: "Arsipkan artikel", icon: Archive, bahaya: true, testId: "catalog-archive", disabled: n > 0, title: n > 0 ? "Hanya artikel tanpa varian yang bisa diarsipkan." : undefined, onClick: () => onAksi("arsip") },
          ]} />
          {caps.update && <Button icon={Pencil} testId="catalog-edit-family" title="Ubah induk" onClick={() => onAksi("ubah")}><span className="kn-teks-sedang">Ubah induk</span></Button>}
          {caps.create && <Button jenis="utama" icon={Plus} testId="catalog-generate" onClick={() => onAksi("tambah")}>Tambah varian</Button>}
        </>}
        tabs={<PageTabs className="kn-tab-kepala" ariaLabel="Isi artikel" testId="catalog-tabs" tabTestId={(k) => `catalog-tab-${k}`} value={tab} onChange={onTab} tabs={tabs} />} />
      {besar && sampul && <MediaLightbox items={[sampul]} onClose={() => setBesar(false)} testId="catalog-hero-besar" />}
    </>
  );
}
