/**
 * SaringanPenjualan — satu baris: periode, tanggal bebas, pembanding, lalu tombol "Saringan" yang membuka pilihan
 * pelanggan, barang, kategori, warna, kota, sales, saluran, dan PT. Yang aktif ditulis di bawahnya dan bisa dilepas.
 */
import { useState } from "react";
import { SlidersHorizontal, X } from "lucide-react";
import Button from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import KNDatePicker from "../../../components/KNDatePicker";
import KNMultiSelect from "../../../components/KNMultiSelect";
import KNSelect from "../../../components/KNSelect";
import { todayWib } from "../../../utils/formatters";
import { DIMENSI, PERIODE, galatTanggal, jumlahSaringan, kueri, pilihanBanding, ubahSaringan, useAmbil, useTunda } from "./penjualanApi";

function PilihDimensi({ d, saringan, onUbah }) {
  const [buka, setBuka] = useState(false);
  const [cari, setCari] = useState("");
  const q = useTunda(cari);
  const { data, loading } = useAmbil(buka ? `opsi?${kueri({ periode: "bulan_ini", banding: "tidak", pt: saringan.pt }, { jenis: d.key, q: d.cari ? q : "" })}` : "");
  return (
    <label className="flex min-w-0 flex-col gap-1">
      <span className="text-fs-12 text-kn-text-2">{d.label}</span>
      <KNMultiSelect label={d.label} semua={d.semua} value={saringan[d.key]} onChange={(v) => onUbah({ [d.key]: v })}
        options={data?.items || []} loading={loading} onOpen={() => setBuka(true)} onSearch={d.cari ? setCari : undefined}
        testId={`penjualan-saring-${d.key}`} />
    </label>
  );
}

export default function SaringanPenjualan({ saringan, onSaringan, daftarPt = [], tanpaSales = false, aksi }) {
  const [buka, setBuka] = useState(false);
  const ubah = (u) => onSaringan(ubahSaringan(saringan, u));
  const n = jumlahSaringan(saringan);
  const dimensi = DIMENSI.filter((d) => !(tanpaSales && d.key === "sales"));
  const galat = galatTanggal(saringan);
  const kosongkan = () => ubah({ pt: "", ...Object.fromEntries(DIMENSI.map((d) => [d.key, []])) });
  const ptTerpilih = daftarPt.find((p) => p.id === saringan.pt)?.nama || (saringan.pt === "all" ? "Semua PT" : "");

  return (
    <div className="flex flex-col gap-2" data-testid="penjualan-saringan">
      <div className="flex flex-wrap items-center gap-2">
        <FilterSelect ariaLabel="Periode" testId="penjualan-periode" className="max-sm:!w-[calc(50%-4px)] max-sm:!min-w-0" value={saringan.periode} options={PERIODE}
          onChange={(v) => ubah(v === "bebas" && !saringan.dari ? { periode: v, dari: `${todayWib().slice(0, 8)}01`, sampai: todayWib() } : { periode: v })} />
        {saringan.periode === "bebas" && (
          <>
            <KNDatePicker value={saringan.dari} onChange={(v) => ubah({ dari: v })} max={saringan.sampai || undefined}
              placeholder="Dari tanggal" clearable={false} data-testid="penjualan-dari" className="w-[170px] max-sm:w-[calc(50%-4px)]" />
            <KNDatePicker value={saringan.sampai} onChange={(v) => ubah({ sampai: v })} min={saringan.dari || undefined}
              placeholder="Sampai hari ini" data-testid="penjualan-sampai" className="w-[170px] max-sm:w-[calc(50%-4px)]" />
          </>
        )}
        <FilterSelect ariaLabel="Pembanding" testId="penjualan-banding" className="max-sm:!w-[calc(50%-4px)] max-sm:!min-w-0" value={saringan.banding} options={pilihanBanding(saringan)}
          onChange={(v) => ubah({ banding: v })} />
        <Button icon={SlidersHorizontal} onClick={() => setBuka(!buka)} aria-expanded={buka} testId="penjualan-saringan-buka">
          Saringan{n ? ` (${n})` : ""}
        </Button>
        {aksi && <div className="ml-auto flex items-center gap-2">{aksi}</div>}
      </div>
      {galat && <p className="text-fs-13 text-kn-danger-text" role="alert" data-testid="penjualan-tanggal-galat">{galat}</p>}
      {buka && (
        <div className="grid grid-cols-1 gap-3 rounded-lg border border-kn-divider p-3 sm:grid-cols-2 lg:grid-cols-4" data-testid="penjualan-saringan-isi">
          {daftarPt.length > 1 && (
            <label className="flex min-w-0 flex-col gap-1">
              <span className="text-fs-12 text-kn-text-2">PT</span>
              <KNSelect className="field" aria-label="PT" data-testid="penjualan-saring-pt" value={saringan.pt} onValueChange={(v) => ubah({ pt: v })}
                options={[{ value: "", label: "Sesuai pilihan PT di atas" }, { value: "all", label: "Semua PT" }, ...daftarPt.map((p) => ({ value: p.id, label: p.nama }))]} />
            </label>
          )}
          {dimensi.map((d) => <PilihDimensi key={d.key} d={d} saringan={saringan} onUbah={ubah} />)}
        </div>
      )}
      {n > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-fs-13" data-testid="penjualan-saringan-aktif">
          <span className="text-kn-text-2">Hanya:</span>
          {ptTerpilih && <Lepas teks={`PT ${ptTerpilih}`} onClick={() => ubah({ pt: "" })} />}
          {DIMENSI.flatMap((d) => saringan[d.key].map((v) => (
            <Lepas key={`${d.key}-${v.value}`} teks={`${d.label}: ${v.label}`} testId={`penjualan-lepas-${d.key}-${v.value}`}
              onClick={() => ubah({ [d.key]: saringan[d.key].filter((x) => x.value !== v.value) })} />
          )))}
          <Button jenis="teks" kecil onClick={kosongkan} testId="penjualan-saringan-hapus">Hapus saringan</Button>
        </div>
      )}
    </div>
  );
}

function Lepas({ teks, onClick, testId }) {
  return (
    <button type="button" className="filter-chip active max-w-full max-sm:min-h-11"
      onClick={onClick} aria-label={`Lepas saringan ${teks}`} data-testid={testId}>
      <span className="truncate">{teks}</span><X size={13} className="shrink-0" aria-hidden="true" />
    </button>
  );
}
