/**
 * OpnamePerPt — G3-A: satu sesi opname untuk satu gudang, hasilnya per PT pemilik barang. Petugas menghitung sekali; ringkasan
 * ini menunjukkan PT mana yang barangnya selisih (persetujuan, penyesuaian, dan jurnalnya memang dibuat per PT di server).
 * Sumber: `per_pt` dari server (`services/opname_per_pt.ringkas`) — layar tidak menghitung sendiri.
 */
import ResponsiveTable from "../../components/ResponsiveTable";
import { useEntityScope } from "../../context/EntityScopeContext";
import { entityShortById } from "../../utils/entityLabel";
import { formatQty, isMasked } from "../../utils/formatters";

const jumlah = (n) => (Number(n) > 0 ? formatQty(n) : "—");

/** Keterangan sesi: penutupan yang terhenti di tengah (tombol untuk menuntaskannya) dan barang PT lain yang tidak ditampilkan
 *  untuk peran yang bekerja per PT. */
export function CatatanOpname({ session, testId = "opname-catatan" }) {
  const { terhenti, barang_pt_lain: lain } = session || {};
  if (!terhenti && !lain) return null;
  return (
    <div className="grid gap-1 text-fs-12" data-testid={testId}>
      {terhenti && (
        <p className="font-semibold text-kn-warning-text" data-testid={`${testId}-terhenti`}>
          Penutupannya terhenti di tengah: sebagian stok sudah disesuaikan, sisanya belum.
          {terhenti.sebab ? ` Sebabnya: ${terhenti.sebab}` : ""}
          {session.status === "submitted" ? " Setujui lagi untuk menuntaskan sisanya, atau Hitung ulang bila sisanya perlu dihitung lagi."
            : " Finalisasi lagi untuk menuntaskan sisanya."}
        </p>)}
      {lain > 0 && <p className="text-kn-text-2">{formatQty(lain)} barang milik PT lain di sesi ini tidak ditampilkan.</p>}
    </div>
  );
}

/** `selalu` = tampil juga bila hanya satu PT (bawaan: ringkasan muncul hanya bila gudangnya berisi barang lebih dari satu PT). */
export default function OpnamePerPt({ rows, selalu = false, testId = "opname-per-pt" }) {
  const { entities } = useEntityScope() || {};
  const baris = Array.isArray(rows) ? rows : [];
  if (baris.length < (selalu ? 1 : 2)) return null;
  const adaSalahTempat = baris.some((r) => r.salah_tempat > 0);
  const adaHilang = baris.some((r) => r.hilang > 0);
  const adaJurnal = baris.some((r) => (r.journal_ids || []).length > 0);
  return (
    <div className="grid gap-1.5" data-testid={testId}>
      <h3 className="text-fs-13 font-bold">Hasil per PT</h3>
      <ResponsiveTable testId={`${testId}-tabel`} rows={baris} rowKey="entity_id" what="hasil per PT" empty="Belum ada barang yang dihitung."
        columns={[
          { key: "entity_id", header: "PT", mobile: "title", render: (r) => <span className="font-semibold">{entityShortById(entities, r.entity_id)}</span> },
          { key: "dihitung", header: "Dihitung", align: "right", render: (r) => formatQty(r.dihitung || 0) },
          { key: "cocok", header: "Cocok", align: "right", render: (r) => formatQty(r.cocok || 0) },
          adaSalahTempat && { key: "salah_tempat", header: "Salah tempat", align: "right", render: (r) => jumlah(r.salah_tempat) },
          { key: "selisih", header: "Selisih", align: "right", mobile: "badge",
            render: (r) => <span className={r.selisih > 0 ? "font-semibold text-kn-warning-text" : ""}>{r.selisih > 0 ? `${formatQty(r.selisih)} selisih` : "Cocok"}</span> },
          { key: "lebih", header: "Lebih", align: "right", render: (r) => jumlah(r.lebih) },
          { key: "kurang", header: "Kurang", align: "right", render: (r) => jumlah(r.kurang) },
          adaHilang && { key: "hilang", header: "Roll tidak ditemukan", align: "right", render: (r) => jumlah(r.hilang) },
          adaJurnal && { key: "jurnal", header: "Jurnal", render: (r) => ((r.journal_ids || []).length ? `${r.journal_ids.length} jurnal tercatat` : "—") },
        ].filter(Boolean)} />
    </div>
  );
}

const fmt = new Intl.NumberFormat("id-ID");
const rp = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 });

/** Hasil penyesuaian satu baris opname. Nilai rupiah & HPP tidak ditulis bila disembunyikan dari akun ini. */
export function AdjustmentLine({ adj, itemId }) {
  if (!adj) return null;
  if (adj.status === "proses") {
    return <div data-testid={`cc-adj-${itemId}`} className="mt-1.5 text-fs-12 font-semibold text-kn-warning-text">Belum tuntas diterapkan. Dituntaskan saat opname ini disetujui lagi.</div>;
  }
  const ok = adj.status === "applied";
  const tanpaNilai = isMasked(adj.value);
  return (
    <div data-testid={`cc-adj-${itemId}`}
      className={`mt-1.5 rounded border px-2 py-1 text-fs-12 ${ok ? "border-green-200 bg-white text-green-800" : "border-orange-300 bg-orange-50 text-orange-800"}`}>
      Diminta {fmt.format(adj.requested)} · diterapkan {fmt.format(adj.applied)}
      {!ok && <b> · belum terterapkan {fmt.format(adj.unresolved)}</b>}
      {!tanpaNilai && <span>{" · "}nilai Rp {rp.format(Math.abs(adj.value || 0))}</span>}
      {adj.cost_basis && adj.unit_cost !== undefined && !isMasked(adj.unit_cost)
        && <span> (HPP {fmt.format(adj.unit_cost)}/unit · {adj.cost_basis})</span>}
      {adj.journal_id ? <span data-testid={`cc-adj-journal-${itemId}`}> · jurnal tercatat</span>
        : <span> · tanpa jurnal{adj.tanpa_jurnal ? " (mode adaptasi)" : tanpaNilai ? "" : " (nilai 0)"}</span>}
      {adj.zero_cost_reason && <span> · alasan biaya nol: {adj.zero_cost_reason}</span>}
    </div>
  );
}
