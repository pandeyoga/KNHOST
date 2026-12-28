/**
 * Pola UI 16 Nov (M20, `docs/blueprint/04_POLA_UI.md` §4) — "Alat data master": alat admin/teknis data master produk
 * DIPINDAH dari layar kerja katalog. Dulu empat alat (Data SKU & impor, tata kelola master/preview legacy, lembar kerja
 * perbaikan, sumber restock) tampil terbuka di atas daftar katalog untuk siapa pun yang membuka Produk & Varian.
 *
 * Kini: tombol kecil "Alat data master ▾" di bilah daftar katalog → halaman admin tersendiri (satu alat sekaligus,
 * pilih alat lewat dropdown). Hanya untuk pemegang izinnya — syarat SAMA dengan yang dulu dipakai layar; server tetap
 * menegakkan izinnya sendiri:
 *  · Data SKU & impor, Tata kelola master → ubah produk (`product.update`, kemampuan katalog `update`)
 *  · Perbaikan master (lembar kerja) → ubah produk ATAU ekspor produk (`product.export`: unduh lembar saja)
 *  · Sumber restock → ubah produk (mengubah) ATAU ekspor produk (melihat saja). Dulu daftar ini terbuka (baca saja) bagi
 *    semua peran berizin lihat produk; kini tertutup bagi peran tanpa izin ubah/ekspor produk (arah pemilik M20).
 *  · Data rantai artikel (G2-E) → ubah ATAU ekspor produk (alat MD; server cukup izin lihat produk, tanpa nominal).
 */
import { ArrowLeft, Factory, FileSpreadsheet, GitBranch, ShieldCheck, Table2, Wrench } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import Button from "../../components/Button";
import { HelpTip, ListToolbar } from "../../components/ListPageParts";
import { MasterGovernancePanel } from "./MasterGovernancePanel";
import MasterCleanupPanel from "./MasterCleanupPanel";
import RestockSourcePanel from "./RestockSourcePanel";
import ChainGapsPanel from "./ChainGapsPanel";

export const MASTER_TOOLS = [
  { key: "legacy", label: "Data SKU & impor", testId: "catalog-legacy", icon: Table2,
    hint: "Tabel SKU lama · impor massal",
    help: "Tabel SKU lengkap dan impor massal (tampilan master lama). Perubahan di sini langsung berlaku di katalog.",
    allowed: ({ canUpdate, hasLegacy }) => canUpdate && hasLegacy },
  { key: "governance", label: "Tata kelola master", testId: "catalog-tool-governance", icon: ShieldCheck,
    hint: "Pratinjau data lama · eksekusi batch · rollback",
    help: "Pratinjau data master lama (isian kosong, tidak baku, konflik, kandidat duplikat SKU) tanpa mengubah data. "
      + "Usulan yang dicentang dieksekusi sebagai satu batch yang bisa di-rollback. SKU tidak pernah diubah.",
    allowed: ({ canUpdate }) => canUpdate },
  { key: "cleanup", label: "Perbaikan master (lembar kerja)", testId: "catalog-tool-cleanup", icon: FileSpreadsheet,
    hint: "Unduh lembar · unggah untuk pratinjau · terapkan/batalkan",
    help: "Perbaikan nama/kode/penggabungan produk lewat lembar kerja: unduh, isi kolom tindakan, unggah untuk pratinjau, "
      + "lalu terapkan sebagai batch yang bisa dibatalkan. Unduh butuh izin ekspor produk; unggah & terapkan butuh izin ubah.",
    allowed: ({ canUpdate, canExport }) => canUpdate || canExport },
  { key: "restock", label: "Sumber restock artikel", testId: "catalog-tool-restock", icon: Factory,
    hint: "Supplier / makloon, dipakai bila artikel belum punya rute",
    help: "Sumber restock per artikel barang jadi (supplier, makloon, atau keduanya). Dipakai PR/PO/Order Makloon bila "
      + "artikel belum punya rute produk di PT aktif. Mengubah butuh izin ubah produk; pemegang izin ekspor melihat saja.",
    allowed: ({ canUpdate, canExport }) => canUpdate || canExport },
  // G2-E (MK-3, O11-4) — daftar yang perlu dilengkapi MD sebelum PT menyalakan "SPK & rute wajib ikut rantai artikel".
  { key: "chain", label: "Data rantai artikel", testId: "catalog-tool-chain", icon: GitBranch,
    hint: "Tanpa tahap · tanpa kain dasar · tanpa rute · rute tidak sesuai",
    help: "Produk dan artikel yang rantainya (benang → greige → PFD/PFP → jadi) belum bisa diperiksa: produk tanpa tahap, "
      + "artikel makloon tanpa kain dasar atau tanpa rute di PT aktif, dan rute yang bahannya bukan kain dasar artikelnya. "
      + "Lengkapi sebelum PT menyalakan pengaturan rantai artikel. Baca saja; perbaikan di rincian artikel.",
    allowed: ({ canUpdate, canExport }) => canUpdate || canExport },
];

/** Alat yang boleh dibuka akun ini (urutan tetap). `access` = { canUpdate, canExport, hasLegacy }. */
export const availableTools = (access) => MASTER_TOOLS.filter((t) => t.allowed(access));

export default function MasterDataTools({ tool, access, legacyView, onTool, onBack, onOpenFamily }) {
  const tools = availableTools(access);
  const t = tools.find((x) => x.key === tool);
  if (!t) return null;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3" data-testid="catalog-tools-view">
      <ListToolbar testId="catalog-tools-heading" className="!mb-0" actions={tools.length > 1 && (
        <KNSelect data-testid="catalog-tools-select" aria-label="Pilih alat" className="field !w-auto min-w-[220px]" value={t.key} onValueChange={(v) => v && onTool(v)}
          options={tools.map((x) => ({ value: x.key, label: x.label }))} />
      )}>
        <Button jenis="teks" icon={ArrowLeft} testId="catalog-tools-back" onClick={onBack}>Kembali ke katalog</Button>
        <h2 className="flex items-center gap-1.5 text-fs-14 font-bold text-kn-text"><Wrench size={15} className="text-kn-action" aria-hidden="true" />Alat data master<HelpTip text={t.help} testId="catalog-tools-help" label={`Tentang ${t.label}`} /></h2>
      </ListToolbar>
      {t.key === "legacy" && <div data-testid="catalog-legacy-view">{legacyView}</div>}
      {t.key === "governance" && <MasterGovernancePanel />}
      {t.key === "cleanup" && <MasterCleanupPanel canExport={!!access.canExport} canUpdate={!!access.canUpdate} />}
      {t.key === "restock" && <RestockSourcePanel canEdit={!!access.canUpdate} />}
      {t.key === "chain" && <ChainGapsPanel onOpenFamily={onOpenFamily} />}
    </div>
  );
}
