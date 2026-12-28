/**
 * VarianDaftar — daftar varian satu artikel di kiri rincian (T-11): satu baris per warna, bisa dicari, disaring, diurutkan, 12 per halaman.
 * Dulu 29 kartu 90 px berderet tanpa kotak cari; memilih warna ke-20 mengubah rincian yang tidak terlihat.
 *
 * Panah atas/bawah pada barisnya memindahkan pilihan. Keadaannya (cari, saringan, urutan, halaman) milik `ArtikelRincian`, jadi tetap saat
 * rinciannya dibuka di HP atau data dimuat ulang.
 */
import { useEffect, useRef } from "react";
import { Image, ImageOff, Lock } from "lucide-react";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SaringHp from "../../components/SaringHp";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import TitikWarna from "../../components/TitikWarna";
import { LEBAR_DUA_KARTU } from "../../components/DaftarRincian";
import useIsMobile from "../../hooks/useIsMobile";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { statusVarian, sumbuTambahan } from "./varianBaris";

export const PER_HALAMAN = 12;
export const SARING_AWAL = { cari: "", warna: "", keadaan: "", urut: "roll", naik: false, hal: 1 };

const kolomUnduh = (satuan, bernama) => [
  { header: "Kode", get: (b) => b.v.sku }, { header: "Warna", get: (b) => b.nama }, { header: "Grade", get: (b) => b.mutu },
  ...(bernama ? [{ header: "Pemasok", get: (b) => b.pemasok }] : []),
  { header: "Roll, semua PT", get: (b) => b.roll, type: "int" }, { header: `${satuan || "Jumlah"}, semua PT`, get: (b) => b.jumlah, type: "num" },
  { header: "Harga jual", get: (b) => (b.tanpaHarga ? "" : b.harga), type: "num" }, { header: "Foto", get: (b) => b.foto, type: "int" },
  { header: "Status", get: (b) => statusVarian(b.v)[0] },
];

const Huruf = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : "Jumlah");
export const Harga = ({ b, satuan = "" }) => (b.tanpaHarga ? <span className="text-kn-text-2">Belum diisi</span> : <>{formatCurrency(b.harga)}{satuan && ` per ${satuan}`}</>);

export default function VarianDaftar({ induk, semua, hasil, saring, onSaring, keadaan, terpilih, onPilih, memuat, satuan, bolehUnduh = false }) {
  const sempit = useIsMobile(LEBAR_DUA_KARTU);   // rinciannya belum tampil, jadi tidak ada baris yang disorot
  const wadah = useRef(null), fokus = useRef(false);
  const ubah = (x) => onSaring({ ...saring, hal: 1, ...x });
  const halaman = Math.max(1, Math.ceil(hasil.length / PER_HALAMAN)), hal = Math.min(saring.hal, halaman);
  const baris = hasil.slice((hal - 1) * PER_HALAMAN, hal * PER_HALAMAN);
  const banyakMutu = new Set(semua.map((b) => b.mutu).filter(Boolean)).size > 1;
  const adaPemasok = semua.some((b) => b.pemasok), bernama = adaPemasok && semua.some((b) => b.v.supplier);
  const warna = [...new Map(semua.map((b) => [b.nama, b])).keys()].sort((a, b) => a.localeCompare(b, "id", { numeric: true }));
  const berwarna = (induk.axes || []).some((a) => a.key === "color") || semua.some((b) => b.hex);
  const disaring = Boolean(saring.cari.trim() || saring.warna || saring.keadaan);

  const urut = { kunci: saring.urut, naik: saring.naik, ubah: (k) => ubah(saring.urut === k ? { naik: !saring.naik } : { urut: k, naik: k === "warna" }) };
  const panah = (e) => {
    const n = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (!n || !e.target.closest?.("tr.rt-clickable")) return;
    const i = hasil.findIndex((b) => b.id === terpilih) + n;
    if (i < 0 || i >= hasil.length) return;
    e.preventDefault(); fokus.current = true;
    onPilih(hasil[i].id, false);
    onSaring({ ...saring, hal: Math.floor(i / PER_HALAMAN) + 1 });
  };
  useEffect(() => { if (fokus.current) { fokus.current = false; wadah.current?.querySelector("tr.row-focus")?.focus(); } }, [terpilih, hal]);

  const kolom = [
    { key: "warna", header: berwarna ? "Warna" : "Varian", mobile: "title", tetap: true, bisaUrut: true, headerClassName: "min-w-[132px]", className: "w-[36%] !max-w-0", render: (b) => {
      const [label, nada] = statusVarian(b.v);
      return (
        <span className="flex min-w-0 items-center gap-2">
          <TitikWarna hex={b.hex} nama={b.nama} ukuran={16} />
          <b className="min-w-0 truncate font-semibold" title={b.nama}>{b.nama}</b>
          {label !== "Produksi" && <StatusBadge tone={nada} label={label} className="shrink-0" />}
          {b.v.exclusive_customer_id && <Lock size={13} className="shrink-0 text-kn-warning-text" role="img" aria-label={`Khusus ${b.v.exclusive_customer_name || "satu pelanggan"}`} data-testid={`catalog-customer-exclusive-${b.id}`} />}
        </span>
      );
    } },
    { key: "kode", header: "Kode", mobile: "subtitle", priority: 1, lebar: 170, render: (b) => <span className="text-kn-text-2" title={b.v.sku}>{b.kode}{b.termuat && <span className="sm:hidden">, {formatQty(b.jumlah)} {satuan}</span>}</span> },
    adaPemasok && { key: "pemasok", header: bernama ? "Pemasok" : "Versi", priority: 1, lebar: 120, render: (b) => <span data-testid={`catalog-variant-pemasok-${b.id}`}>{b.pemasok || "—"}</span> },
    banyakMutu && { key: "mutu", header: "Grade", priority: 2, mobile: "hidden", render: (b) => b.mutu || "—" },
    ...sumbuTambahan(induk, semua).map((s) => ({ key: `sumbu-${s.kunci}`, header: s.nama, priority: 4, lebar: 110, render: s.isi })),
    { key: "roll", header: "Roll", align: "right", mobile: "amount", tetap: true, bisaUrut: true, render: (b) => (b.termuat || !memuat
      ? <b className="font-semibold" data-testid={`catalog-variant-stock-${b.id}`}>{formatQty(b.roll)}<span className="sm:hidden"> roll</span></b> : "…") },
    { key: "jumlah", header: Huruf(satuan), align: "right", mobile: "hidden", bisaUrut: true, priority: 2, render: (b) => (b.termuat || !memuat ? formatQty(b.jumlah) : "…") },
    { key: "harga", header: `Harga per ${satuan || "satuan"}`, align: "right", bisaUrut: true, priority: 1, mobile: "badge", render: (b) => <span className="max-sm:text-fs-14"><Harga b={b} /></span> },
    { key: "foto", header: "Foto", align: "center", priority: 3, mobile: "hidden", render: (b) => (b.foto
      ? <span className="inline-flex items-center gap-1 text-kn-action" title={`${b.foto} foto`}><Image size={15} aria-hidden="true" />{b.foto}</span>
      : <span className="inline-flex text-kn-text-2" title="Tanpa foto"><ImageOff size={15} aria-hidden="true" /><span className="sr-only">Tanpa foto</span></span>) },
  ].filter(Boolean);

  return (
    <div className="contents" ref={wadah} onKeyDown={panah}>
      <ListToolbar testId="catalog-variant-toolbar" className="!flex-nowrap">
        <SearchInput testId="catalog-variant-search" value={saring.cari} onChange={(cari) => ubah({ cari })} placeholder={berwarna ? "Cari warna atau kode" : "Cari nama atau kode"} className="!min-w-0" />
        <SaringHp testId="catalog-variant-saring" aktif={[saring.warna, saring.keadaan].filter(Boolean).length} onReset={() => ubah({ warna: "", keadaan: "" })}>
          {warna.length > 1 && (
            <FilterSelect testId="catalog-variant-warna" ariaLabel="Saring warna" className="md:max-w-[180px] md:shrink-0" value={saring.warna} onChange={(v) => ubah({ warna: v || "" })}
              options={[{ key: "", label: "Semua warna", count: warna.length }, ...warna.map((n) => ({ key: n, label: n }))]} />
          )}
          <FilterSelect testId="catalog-variant-keadaan" ariaLabel="Saring stok dan kelengkapan" className="md:max-w-[200px] md:shrink-0" value={saring.keadaan} onChange={(v) => ubah({ keadaan: v || "" })} options={keadaan} />
        </SaringHp>
      </ListToolbar>
      <ResponsiveTable testId="catalog-varian" what="varian" columns={kolom} rows={baris} rowKey="id" halaman={false} aksiKosong={false} breakpoint={640} cardFields={2}
        rowTestId={(b) => `catalog-select-${b.id}`} rowClassName={(b) => (b.id === terpilih && !sempit ? "row-focus" : "")} onRowClick={(b) => onPilih(b.id, true)}
        filtered={disaring} onReset={() => ubah({ cari: "", warna: "", keadaan: "" })} urut={urut}
        footer={hasil.length > 0 && (
          <PaginationBar testId="catalog-variant-pager" label="varian" page={hal} pageSize={PER_HALAMAN} total={hasil.length} hasMore={hal < halaman}
            onPrev={() => onSaring({ ...saring, hal: hal - 1 })} onNext={() => onSaring({ ...saring, hal: hal + 1 })}
            onFirst={halaman > 3 ? () => onSaring({ ...saring, hal: 1 }) : undefined} onLast={halaman > 3 ? () => onSaring({ ...saring, hal: halaman }) : undefined}
            exportSpec={bolehUnduh ? { tabel: true } : null}
            exportConfig={bolehUnduh ? { columns: kolomUnduh(satuan, bernama), rows: baris, fetchAll: async () => hasil, filename: `varian-${induk.name}` } : undefined} />
        )} />
    </div>
  );
}
