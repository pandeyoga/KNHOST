/**
 * OpnamePerPt — G3-A: satu sesi opname untuk satu gudang, hasilnya per PT pemilik barang. Petugas menghitung sekali; ringkasan
 * ini menunjukkan PT mana yang barangnya selisih (persetujuan, penyesuaian, dan jurnalnya memang dibuat per PT di server).
 * Sumber: `per_pt` dari server (`services/opname_per_pt.ringkas`) — layar tidak menghitung sendiri.
 */
import Button from "../../components/Button";
import ResponsiveTable from "../../components/ResponsiveTable";
import { useEntityScope } from "../../context/EntityScopeContext";
import { entityShortById } from "../../utils/entityLabel";
import { formatDateTime, formatQty, isMasked } from "../../utils/formatters";

const jumlah = (n) => (Number(n) > 0 ? formatQty(n) : "0");
const SEBUT = 20;   // nomor roll yang ditulis di catatan; hasil tiap roll ada di daftarnya

/** Keterangan sesi: penutupan yang terhenti di tengah (tombol untuk menuntaskannya), yang belum selesai beserta opname lanjutannya
 *  (`onBuka` = tombol membukanya), dan barang PT lain yang tidak ditampilkan untuk peran yang bekerja per PT. */
export function CatatanOpname({ session, onBuka, testId = "opname-catatan" }) {
  const { terhenti, barang_pt_lain: lain, tindak_lanjut: lanjut, lanjutan, hitung_ulang: ulang } = session || {};
  const dibuka = session?.status === "open" && session.reopened_at && session.roll_count;   // G7-T2
  if (!terhenti && !lain && !lanjut?.kalimat && !lanjutan && !dibuka && !ulang) return null;
  return (
    <div className="grid gap-1 text-fs-13" data-testid={testId}>
      {terhenti && (
        <p className="font-semibold text-kn-warning-text" data-testid={`${testId}-terhenti`}>
          Penutupannya terhenti di tengah: sebagian stok sudah disesuaikan, sisanya belum.
          {terhenti.sebab ? ` Sebabnya: ${terhenti.sebab}` : ""}
          {session.status === "submitted" ? " Setujui lagi untuk menuntaskan sisanya, atau Hitung ulang bila sisanya perlu dihitung lagi."
            : " Finalisasi lagi untuk menuntaskan sisanya."}
        </p>)}
      {ulang?.jumlah > 0 && <p className="break-words font-semibold text-kn-warning-text" data-testid={`${testId}-hitung-lagi`}>
        {formatQty(ulang.jumlah)} roll berubah sesudah dihitung dan harus dihitung lagi: {ulang.roll.slice(0, SEBUT).join(", ")}{ulang.jumlah > SEBUT ? `, dan ${formatQty(ulang.jumlah - SEBUT)} lagi` : ""}. Pindai lagi roll itu, lalu kirim lagi.</p>}
      {dibuka && !ulang && <p className="font-semibold text-kn-warning-text" data-testid={`${testId}-dibuka`}>
        Opname ini dibuka kembali untuk dihitung ulang. Pindai lagi roll yang salah dan ukur panjangnya: hitungan barunya menggantikan yang lama.</p>}
      {lanjut?.kalimat && <p className="font-semibold text-kn-warning-text" data-testid={`${testId}-tindak-lanjut`}>{lanjut.kalimat}</p>}
      {lanjutan && onBuka && (
        <Button className="justify-self-start" onClick={() => onBuka(lanjutan)} testId={`${testId}-buka`}>
          {lanjutan.status === "open" ? "Buka opname hitung ulang" : "Lihat opname hitung ulang"}</Button>)}
      {lain > 0 && <p className="text-kn-text-2">{formatQty(lain)} barang milik PT lain di sesi ini tidak ditampilkan.</p>}
    </div>
  );
}

/** Jumlah semua PT untuk satu kolom `per_pt`. */
export const jumlahPt = (rows, kolom) => (rows || []).reduce((n, r) => n + Number(r[kolom] || 0), 0);
/** Tulisan kolom selisih: "Cocok" hanya bila memang tidak ada yang berubah atau tertinggal. */
const tulisSelisih = (r) => (r.selisih > 0 ? `${formatQty(r.selisih)} selisih` : r.belum_ketemu > 0 || r.tertahan > 0 ? "Belum selesai" : r.dihitung > 0 ? "Cocok" : "Belum dihitung");

/** Kode yang ditutup sebagai bukan roll: tidak masuk stok, jadi selalu ditulis lengkap. Yang sempat diukur bertanda kuning. */
function KodeDitutup({ rows, testId }) {
  if (!rows?.length) return null;
  return (
    <div className="grid gap-1.5" data-testid={testId}>
      <h4 className="font-bold">Ditutup sebagai bukan roll ({formatQty(rows.length)})</h4>
      {rows.some((r) => r.diukur > 0) && <p className="text-fs-12 text-kn-warning-text">Yang kuning sempat diukur, jadi barangnya mungkin memang ada. Periksa dulu.</p>}
      {rows.map((r, i) => (
        <div key={`${r.kode}-${i}`} data-testid={`${testId}-${r.kode}`}
          className={`rounded border px-2.5 py-1.5 text-fs-12 ${r.diukur > 0 ? "border-kn-warning-text bg-kn-warning-soft" : "border-kn-divider"}`}>
          <p className="flex flex-wrap justify-between gap-x-3 font-semibold"><span className="break-all">{r.kode}</span>
            <span className={r.diukur > 0 ? "text-kn-warning-text" : "text-kn-text-2"}>{r.diukur > 0 ? `diukur ${formatQty(r.diukur)}` : "tidak diukur"}</span></p>
          <p className="break-words">{r.alasan || "Tanpa alasan"}</p>
          <p className="text-kn-text-2">Ditutup {[r.oleh, r.at && formatDateTime(r.at)].filter(Boolean).join(", ")}</p>
        </div>))}
    </div>
  );
}

/** `selalu` = tampil juga bila hanya satu PT (bawaan: ringkasan muncul hanya bila gudangnya berisi barang lebih dari satu PT).
 *  `ditutup` = `tindak_lanjut.ditutup` server, tampil di bawah tabelnya berapa pun PT-nya. */
export default function OpnamePerPt({ rows, ditutup, selalu = false, testId = "opname-per-pt" }) {
  const { entities } = useEntityScope() || {};
  const baris = Array.isArray(rows) ? rows : [];
  const tutup = <KodeDitutup rows={ditutup} testId={`${testId}-ditutup`} />;
  if (baris.length < (selalu ? 1 : 2)) return ditutup?.length ? tutup : null;
  const ada = (k) => baris.some((r) => r[k] > 0);
  const adaJurnal = baris.some((r) => (r.journal_ids || []).length > 0);
  return (
    <div className="grid gap-1.5" data-testid={testId}>
      <h4 className="font-bold">Hasil per PT</h4>
      <ResponsiveTable testId={`${testId}-tabel`} rows={baris} rowKey="entity_id" what="hasil per PT" empty="Belum ada barang yang dihitung." cardFields={12}
        columns={[
          { key: "entity_id", header: "PT", mobile: "title", render: (r) => <span className="font-semibold">{entityShortById(entities, r.entity_id)}</span> },
          { key: "dihitung", header: "Dihitung", align: "right", render: (r) => formatQty(r.dihitung || 0) },
          ada("belum_ketemu") && { key: "belum_ketemu", header: "Belum ketemu", align: "right", render: (r) => jumlah(r.belum_ketemu) },
          { key: "cocok", header: "Cocok", align: "right", render: (r) => formatQty(r.cocok || 0) },
          ada("salah_tempat") && { key: "salah_tempat", header: "Salah tempat", align: "right", render: (r) => jumlah(r.salah_tempat) },
          { key: "selisih", header: "Selisih", align: "right", mobile: "badge",
            render: (r) => <span className={r.selisih > 0 || r.belum_ketemu > 0 || r.tertahan > 0 ? "font-semibold text-kn-warning-text" : ""}>{tulisSelisih(r)}</span> },
          { key: "lebih", header: "Lebih", align: "right", render: (r) => jumlah(r.lebih) },
          { key: "kurang", header: "Kurang", align: "right", render: (r) => jumlah(r.kurang) },
          ada("hilang") && { key: "hilang", header: "Hilang", align: "right", render: (r) => jumlah(r.hilang) },
          ada("temuan") && { key: "temuan", header: "Roll temuan", align: "right", render: (r) => jumlah(r.temuan) },
          ada("tertahan") && { key: "tertahan", header: "Belum diterapkan", align: "right", render: (r) => jumlah(r.tertahan) },
          adaJurnal && { key: "jurnal", header: "Jurnal", render: (r) => ((r.journal_ids || []).length ? `${r.journal_ids.length} jurnal tercatat` : "Tidak ada") },
        ].filter(Boolean)} />
      {tutup}
    </div>
  );
}

const fmt = new Intl.NumberFormat("id-ID");
const rp = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 });

/** Hasil penyesuaian satu baris opname. Nilai rupiah & HPP tidak ditulis bila disembunyikan dari akun ini. */
export function AdjustmentLine({ adj, itemId }) {
  if (!adj) return null;
  if (adj.status === "proses") {
    return <div data-testid={`cc-adj-${itemId}`} className="text-fs-13 text-kn-warning-text">Belum tuntas diterapkan. Dituntaskan saat opname ini disetujui lagi.</div>;
  }
  const ok = adj.status === "applied";
  const tanpaNilai = isMasked(adj.value);
  return (
    <div data-testid={`cc-adj-${itemId}`}
      className={`text-fs-13 ${ok ? "text-kn-success-text" : "text-kn-warning-text"}`}>
      Diminta {fmt.format(adj.requested)} · diterapkan {fmt.format(adj.applied)}
      {!ok && <b> · belum terterapkan {fmt.format(adj.unresolved)}{adj.sebab ? `. ${adj.sebab}` : ""}</b>}
      {!tanpaNilai && <span>{" · "}nilai Rp {rp.format(Math.abs(adj.value || 0))}</span>}
      {adj.cost_basis && adj.unit_cost !== undefined && !isMasked(adj.unit_cost)
        && <span> (HPP {fmt.format(adj.unit_cost)}/unit · {adj.cost_basis})</span>}
      {adj.journal_id ? <span data-testid={`cc-adj-journal-${itemId}`}> · jurnal tercatat</span>
        : <span> · tanpa jurnal{adj.tanpa_jurnal ? " (mode adaptasi)" : tanpaNilai ? "" : " (nilai 0)"}</span>}
      {adj.zero_cost_reason && <span> · alasan biaya nol: {adj.zero_cost_reason}</span>}
    </div>
  );
}
