/**
 * ArtikelRincian — rincian satu artikel (T-11 sampai T-15, U12): kartu kepala, lalu isi tabnya. Tab pertama = daftar varian di kiri dan
 * rincian varian yang dipilih di kanan (`DaftarRincian`); satu varian memakai selebar halaman; tanpa varian ada ajakan membuatnya.
 *
 * Yang dipilih mengikuti pencarian: mengetik "6c" langsung menampilkan rinciannya. Bila hasilnya kosong, rincian terakhir tetap terbaca.
 * R&D dan Riwayat berlaku per varian, jadi variannya dipilih di kepala kartunya; Riwayat juga menyediakan perubahan artikelnya sendiri.
 */
import { useEffect, useMemo, useState } from "react";
import AuditHistoryPanel from "../../components/AuditHistoryPanel";
import DaftarRincian from "../../components/DaftarRincian";
import EmptyState from "../../components/EmptyState";
import KNSelect from "../../components/KNSelect";
import { Kotak } from "../../components/Kotak";
import { can } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { entityShortById } from "../../utils/entityLabel";
import { openRnd } from "../rnd/rndDeepLink";
import FamilyRoutesTab from "./FamilyRoutesTab";
import CatatanPendaftaran from "./CatatanPendaftaran";
import { FamilyInfoTab } from "./FamilyInfoTab";
import KepalaArtikel from "./KepalaArtikel";
import { ProductRelations } from "./ProductRelations";
import VarianDaftar, { PER_HALAMAN, SARING_AWAL } from "./VarianDaftar";
import VarianRincian from "./VarianRincian";
import { judulVarian, jumlahArtikel, pilihanKeadaan, saringBaris, susunBaris } from "./varianBaris";

const INDUK = "artikel";

function PilihVarian({ semua, nilai, onPilih, induk = false }) {
  if (semua.length < 2 && !induk) return null;
  return (
    <KNSelect data-testid="catalog-pilih-varian" aria-label="Varian yang dilihat" className="field !w-auto min-w-[200px] max-w-full" searchable value={nilai} onValueChange={onPilih}
      options={[...(induk ? [{ value: INDUK, label: "Artikel ini" }] : []), ...semua.map((b) => ({ value: b.id, label: [b.nama, b.kode].filter(Boolean).join(" · ") }))]} />
  );
}

export default function ArtikelRincian({ family, summary, meta, currentUser, selectedEntity, tab, onTab, selectedId, onPilih, canPurge, onBack, onAksi, onChanged, tuju = null }) {
  const caps = meta?.permissions || {};
  const { entities } = useEntityScope();
  const canAudit = can(currentUser?.permissions, "audit", "view");
  const [saring, setSaring] = useState(SARING_AWAL);
  const [lihat, setLihat] = useState(false);          // HP: rincian sedang menggantikan daftarnya
  const [mintaFoto, setMintaFoto] = useState(0);
  const [riwayat, setRiwayat] = useState("");
  useEffect(() => { setSaring(SARING_AWAL); setLihat(false); setRiwayat(""); setMintaFoto(0); }, [family.id]);
  // Layar lain menunjuk satu varian: di layar sempit langsung rinciannya, bukan daftarnya dulu.
  useEffect(() => { if (tuju?.productId && tuju.templateId === family.id) setLihat(true); }, [tuju, family.id]);

  const pt = selectedEntity && selectedEntity !== "all" ? entityShortById(entities, selectedEntity, "PT ini") : "";
  const semua = useMemo(() => susunBaris(family, summary), [family, summary]);
  const keadaan = useMemo(() => pilihanKeadaan(semua, pt), [semua, pt]);
  const hasil = useMemo(() => saringBaris(semua, saring, keadaan), [semua, saring, keadaan]);
  const jumlah = useMemo(() => jumlahArtikel(semua), [semua]);
  const mutu = useMemo(() => [...new Set(semua.map((b) => b.mutu).filter(Boolean))].sort(), [semua]);

  const dipilih = semua.find((b) => b.anggota.some((a) => a.id === selectedId)) || null;
  const b = (dipilih && (hasil.includes(dipilih) || !hasil.length) && dipilih) || hasil[0] || semua[0] || null;
  // Dibuka dari layar lain, atau varian baru saja dibuat: halaman daftarnya ikut ke barisnya. Mengganti halaman sendiri tidak ditarik balik.
  const termuat = !!summary;
  useEffect(() => {
    const i = selectedId ? hasil.findIndex((x) => x.anggota.some((a) => a.id === selectedId)) : -1;
    if (i >= 0) setSaring((s) => ({ ...s, hal: Math.floor(i / PER_HALAMAN) + 1 }));
  }, [selectedId, termuat, family.id]);
  const satuan = b?.v.base_unit || family.base_unit || "";

  const aksi = (k, isi) => {
    if (k === "foto") { onTab("variants"); setLihat(true); setMintaFoto((n) => n + 1); return; }
    onAksi(k, isi);
  };
  const tabs = [
    { key: "variants", label: "Varian & galeri", count: semua.length || undefined }, { key: "info", label: "Informasi produk" }, { key: "routes", label: "Rute" },
    { key: "rnd", label: "R&D & asal desain", hidden: !caps.rnd_view }, { key: "history", label: "Riwayat Perubahan", hidden: !canAudit },
  ];
  const kini = tabs.some((t) => t.key === tab && !t.hidden) ? tab : "variants";
  const rincian = b && (
    <VarianRincian family={family} b={b} meta={meta} currentUser={currentUser} canPurge={canPurge} onUbah={(bagian) => onAksi("ubah-varian", bagian, b.id)} onChanged={onChanged} sendirian={semua.length === 1} tulisMutu={mutu.length > 1} mintaFoto={mintaFoto} cakupan={summary?.scope} />
  );
  const kosong = (
    <EmptyState testId="catalog-detail-empty" title="Artikel ini belum punya varian." text="Tambahkan warnanya dulu. Stok, harga, dan foto dicatat per varian."
      actionLabel={caps.create ? "Tambah varian" : undefined} onAction={caps.create ? () => onAksi("tambah") : undefined} />
  );

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3" data-testid="catalog-artikel">
      <KepalaArtikel family={family} caps={caps} summary={summary} jumlah={jumlah} mutu={mutu} onBack={onBack} tab={kini} onTab={onTab} tabs={tabs} onAksi={aksi} />
      {kini === "variants" && (!b ? kosong : semua.length === 1 ? <section className="section-card">{rincian}</section> : (
        <DaftarRincian testId="catalog-varian-panel" buka={lihat} onTutup={() => setLihat(false)} judul={judulVarian(b.v)} labelKembali="Semua varian" rincian={rincian}
          daftar={<VarianDaftar induk={family} semua={semua} hasil={hasil} saring={saring} onSaring={setSaring} keadaan={keadaan} terpilih={b.id} memuat={!summary} satuan={satuan}
            bolehUnduh={can(currentUser?.permissions, "product", "export")} onPilih={(id, buka) => { onPilih(id); if (buka) setLihat(true); }} />} />
      ))}
      {kini === "info" && <FamilyInfoTab family={family} caps={caps} summary={summary} currentUser={currentUser} onUbah={(bagian) => onAksi("ubah", bagian)} onChanged={onChanged} />}
      {kini === "routes" && <FamilyRoutesTab family={family} currentUser={currentUser} selectedEntity={selectedEntity} />}
      {kini === "rnd" && (b ? (
        <Kotak testId="catalog-rnd" judul={semua.length > 1 ? "R&D dan asal desain" : `R&D dan asal desain ${judulVarian(b.v)}`} kanan={<PilihVarian semua={semua} nilai={b.id} onPilih={onPilih} />} tepi>
          <ProductRelations product={b.v} caps={caps} onCreate={() => openRnd({ view: "rnd-specs", create: true, templateId: family.id, productId: b.id })} />
        </Kotak>
      ) : kosong)}
      {kini === "history" && (() => {
        const pilih = riwayat || (b ? b.id : INDUK), induk = pilih === INDUK || !semua.some((x) => x.id === pilih);
        return (
          <Kotak testId="catalog-riwayat" judul="Riwayat perubahan" kanan={<PilihVarian induk semua={semua} nilai={induk ? INDUK : pilih} onPilih={(v) => { setRiwayat(v); if (v !== INDUK) onPilih(v); }} />}>
            {induk && family.catatan_kerja && <CatatanPendaftaran teks={family.catatan_kerja} testId="catalog-catatan-kerja" className="mb-3" />}
            <AuditHistoryPanel key={pilih} entityType={induk ? "product_template" : "product"} entityId={induk ? family.id : pilih} testIdPrefix="catalog-history" />
          </Kotak>
        );
      })()}
    </div>
  );
}
