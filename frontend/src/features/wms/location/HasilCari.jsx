/** Hasil mencari letak barang: di kotak mana saja, berapa roll, dan yang belum punya rak. Dari server (`roll-groups` tingkat `address`), semua PT. */
import { ChevronRight } from "lucide-react";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatQty } from "../../../utils/formatters";
import { q } from "./locUtils";
import { bagianDi } from "./susunan";

export default function HasilCari({ teks, hasil, galat, onUlang, binOf, binKode, onBuka }) {
  const letak = (hasil?.groups || []).map((g) => ({ ...g, bin: g.bin_id ? binOf(g.bin_id) : null }));
  // Kode kotak yang cocok ikut tampil walau kosong.
  const kodeSaja = binKode.filter((b) => !letak.some((g) => g.bin_id === b.id)).slice(0, 25).map((b) => ({ bin_id: b.id, bin: b, roll_count: b.roll, isiBin: true }));
  const rows = [...kodeSaja, ...letak];
  const belum = letak.find((g) => !g.bin_id)?.roll_count || 0, diRak = (hasil?.roll_total || 0) - belum;
  return (
    <div data-testid="lp-hasil-cari">
      <ListToolbar testId="lp-hasil-bilah" judul={`Letak “${teks}”`}
        count={hasil ? bagianDi([diRak > 0 && `${formatQty(diRak)} roll di ${formatQty(hasil.total - (belum ? 1 : 0))} kotak`, belum > 0 && `${formatQty(belum)} roll belum punya rak`]) || "" : ""} />
      <ResponsiveTable testId="lp-hasil-tabel" rows={rows} rowKey={(r) => r.bin_id || "belum"} rowTestId={(r) => `lp-hasil-${r.bin_id || "belum"}`} what="letak barang" aksiKosong={false}
        loading={!hasil && !galat} error={galat || null} onRetry={onUlang} kolomPemilik={false} onRowClick={(r) => onBuka(r)}
        empty={{ title: `Tidak ada roll, barang, atau kotak “${teks}” di gudang ini.`, text: "Periksa ejaannya, atau pilih gudang lain di bilah atas." }}
        columns={[
          { key: "letak", header: "Letak", mobile: "title", render: (r) => (!r.bin_id ? <b>Belum punya rak</b> : <b className="font-mono">{r.bin?.kode || r.bin_code || "Alamat tak terdaftar"}</b>) },
          { key: "alamat", header: "Zona, rak, tingkat", mobile: "subtitle", wrap: true, lebar: 300, render: (r) => (r.bin ? r.bin.path.join(", ") : r.bin_id ? "Kotaknya tidak ada lagi di susunan gudang" : "Menunggu ditaruh") },
          { key: "roll", header: "Roll", align: "right", mobile: "amount", render: (r) => (r.isiBin ? `${formatQty(r.roll_count)} roll, semua isinya` : `${formatQty(r.roll_count)} roll`) },
          { key: "jumlah", header: "Jumlah", align: "right", priority: 2, render: (r) => (r.isiBin || r.unit === "campuran" ? null : `${q(r.total_length)} ${r.unit || ""}`) },
        ]} actions={() => <ChevronRight size={16} className="text-kn-text-2" aria-hidden="true" />} actionsHeader="" />
      {hasil?.has_more && <p className="border-t border-kn-divider px-3.5 py-2 text-fs-13 text-kn-text-2">Baru {formatQty(hasil.groups.length)} kotak dengan isi terbanyak yang tampil. Persempit kata carinya.</p>}
    </div>
  );
}
