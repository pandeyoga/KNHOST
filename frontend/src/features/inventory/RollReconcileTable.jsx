/** L10 LN-101 — ringkasan rekonsiliasi opname per roll; tiap keadaan dibedakan dan bisa disaring. */
import { useEffect, useState } from "react";
import Button from "../../components/Button";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import usePagedList from "../../hooks/usePagedList";
import { formatQty } from "../../utils/formatters";
import { kalimatTemuan, kodeTakDikenal } from "./temuanOpname";

const TONE = {
  matched: "text-kn-success-text", missing: "text-kn-danger-text", wrong_address: "text-kn-warning-text", qty_diff: "text-kn-warning-text",
  tag_damaged: "text-kn-warning-text", unreadable: "text-kn-text-2", foreign: "text-kn-danger-text", unknown: "text-kn-danger-text",
  moved_after_cutoff: "text-kn-action", delta_in: "text-kn-action", tercatat_keluar: "text-kn-danger-text",
};

/** Nama keadaan dalam bahasa gudang; yang belum ada di sini memakai label server. */
const NAMA = { matched: "Cocok", missing: "Belum ketemu", wrong_address: "Salah rak", qty_diff: "Panjangnya beda", tag_damaged: "Label rusak", unreadable: "Label tidak terbaca",
  foreign: "Dari rak lain", unknown: "Kode tidak dikenal", moved_after_cutoff: "Bergerak sesudah hitung dimulai", delta_in: "Baru masuk sesudah hitung dimulai",
  tercatat_keluar: "Tercatat sudah keluar" };

/** Kolom unduhan opname besar: baris mentah dari server (`asal` = lines | missing | moved_after_cutoff). */
const UNDUH = [{ key: "roll_no", header: "Roll", get: (r) => r.roll_no || r.code }, { key: "kinds", header: "Keadaan", get: (r) => (r.kinds || [r.asal]).map((k) => NAMA[k] || k).join(", ") },
  { key: "sistem", header: "Di sistem", type: "num", get: (r) => r.live_qty ?? r.qty }, { key: "measured_qty", header: "Diukur", type: "num" }, { key: "unit", header: "Satuan" }];

/** PP-18 (PG-930) — hitungan sebelum yang terakhir, supaya penyetuju melihat bedanya. */
export const kalimatRiwayat = (s, namaRak) => (s.riwayat?.length ? `Dihitung ${s.riwayat.length + 1} kali. Sebelumnya ${s.riwayat.map((x) => [x.measured_qty != null ? formatQty(x.measured_qty) : "tidak diukur",
  x.bin_id !== s.bin_id && namaRak?.(x.bin_id) && `di rak ${namaRak(x.bin_id)}`, x.by && `oleh ${x.by}`].filter(Boolean).join(" ")).join(", lalu ")}.` : "");

export default function RollReconcileTable({ sid = "", rec: hasil, open, onRecount, onBuang, binName, owners = [] }) {
  const [jenis, setJenis] = useState("");
  // PP-05 (PG-913) — opname besar: angkanya sudah dihitung server atas semua roll, barisnya diminta per halaman.
  const besar = Boolean(sid && hasil.baris?.has_more);
  const [cari, setCari] = useState("");
  const hal = usePagedList(`/cycle-count/sessions/${sid}/roll-reconcile`, { enabled: besar, search: cari, params: jenis ? { keadaan: jenis } : {} });
  const { refresh } = hal;
  useEffect(() => { if (besar) refresh({ quiet: true }); }, [hasil]);   // eslint-disable-line react-hooks/exhaustive-deps
  const ambil = (asal) => hal.items.filter((x) => x.asal === asal);
  const rec = besar ? { ...hasil, lines: ambil("lines"), missing: ambil("missing"), moved_after_cutoff: ambil("moved_after_cutoff") } : hasil;
  const entities = owners.map((o) => ({ id: o.value, short_name: o.label }));
  const L = rec.labels || {};
  const ukuran = (n, unit) => `${formatQty(n)} ${unit || ""}`.trim();
  const sesudah = (s) => {
    const adj = s.adjustment;
    if (!adj) return kodeTakDikenal(s) ? kalimatTemuan(s, entities) || "belum diisi produk dan PT-nya" : "";
    if (adj.status === "proses") return "belum tuntas, selesaikan lagi";
    if (adj.status !== "applied") return adj.message;
    return [adj.new_roll_no && `menjadi roll ${adj.new_roll_no}, ${ukuran(adj.qty, s.unit)}`,
      adj.relocated && `dipindah ke rak ${binName?.(adj.relocated.to) || "tujuan"}`,
      adj.qty_diff && `panjang ${adj.qty_diff > 0 ? "+" : ""}${formatQty(adj.qty_diff)}`].filter(Boolean).join(", ") || "stok sudah disesuaikan";
  };
  const semua = [
    ...(rec.lines || []).map((s) => ({ key: `l-${s.id}`, tid: `roll-line-${s.roll_id || s.code}`, roll: s.roll_no || s.code, kinds: s.kinds || [],
      sistem: s.roll_id ? ukuran(s.live_qty, s.unit) : "", fisik: s.measured_qty != null ? formatQty(s.measured_qty) : "",
      ket: <span data-testid={`roll-line-adj-${s.roll_id || s.code}`}>{[sesudah(s), kalimatRiwayat(s, binName)].filter(Boolean).join(" ")}
        {open && onBuang && !["applied", "proses"].includes(s.adjustment?.status) && <Button kecil jenis="teks" testId={`roll-line-buang-${s.roll_id || s.code}`} onClick={() => onBuang(s)}>Buang pindaian</Button>}</span> })),
    ...(rec.missing || []).map((e) => ({ key: `m-${e.roll_id}`, tid: `roll-missing-${e.roll_id}`, roll: e.roll_no, kinds: ["missing"], fisik: "",
      sistem: `${ukuran(e.qty, e.unit)}, ${e.bin_id ? `rak ${binName?.(e.bin_id) || "di luar daftar"}` : "belum punya rak"}`,
      ket: <span data-testid={`roll-missing-state-${e.roll_id}`}>{e.adjustment ? `dikeluarkan dari stok (${ukuran(e.adjustment.written_off, e.unit)})`
        : e.recount ? `sudah dicari ulang oleh ${e.recount.by}, keluar dari stok saat diselesaikan`
          : open ? <Button kecil testId={`roll-missing-recount-${e.roll_id}`} onClick={() => onRecount(e.roll_id)}>Sudah dicari, tetap tidak ada</Button>
            : "belum dicari ulang, jadi tidak dihapus"}</span> })),
    ...(rec.moved_after_cutoff || []).map((e) => ({ key: `p-${e.roll_id}`, tid: `roll-moved-${e.roll_id}`, roll: e.roll_no, kinds: ["moved_after_cutoff"],
      sistem: `${formatQty(e.qty)} menjadi ${ukuran(e.live_qty, e.unit)}`, fisik: "", ket: "sudah tercatat, tidak diulang" })),
  ];
  const nama = (k) => NAMA[k] || L[k] || "Lainnya";
  const pilihan = Object.entries(rec.counts || {}).filter(([, n]) => n > 0).map(([k, n]) => ({ key: k, label: nama(k), count: n }));
  return (
    <div className="grid gap-2" data-testid="roll-reconcile">
      <div className="flex flex-wrap items-center gap-3">
        {pilihan.length > 1 && <FilterSelect testId="roll-kind" ariaLabel="Keadaan roll" value={jenis} onChange={setJenis} options={[{ key: "", label: "Semua keadaan", count: rec.baris?.total ?? semua.length }, ...pilihan]} />}
        {besar && <SearchInput value={cari} onChange={setCari} placeholder="Cari nomor roll" testId="roll-reconcile-cari" />}
        <span className="text-kn-text-2" data-testid="roll-reconcile-scanned">{formatQty(rec.scanned_rolls)} dari {formatQty(rec.expected_rolls)} roll sudah dipindai{rec.duplicates > 0 ? `, ${rec.duplicates} pindaian ganda tidak dihitung` : ""}</span>
        <HelpTip testId="roll-policy" text="Roll yang hilang dicari ulang dulu, baru keluar dari stok saat opname disetujui. Roll dari rak lain di gudang yang sama dipindah ke rak tempat ditemukan. Kode yang tidak dikenal menjadi roll baru sesudah barang dan PT pemiliknya diisi; yang belum diisi dilanjutkan di opname hitung ulang." />
      </div>
      <ResponsiveTable testId="roll-reconcile-table" rows={jenis && !besar ? semua.filter((r) => r.kinds.includes(jenis)) : semua} rowKey="key" rowTestId={(r) => r.tid}
        {...(besar ? { loading: hal.loading, error: hal.error, onRetry: refresh, footer: <PaginationBar {...propHalaman(hal)} label="roll" testId="roll-reconcile-halaman" exportSpec={{ tabel: true }}
          exportConfig={{ columns: UNDUH, rows: hal.items, fetchAll: hal.fetchAll, filename: "hasil-opname" }} /> } : {})}
        empty="Belum ada roll yang dipindai." filtered={!!jenis || !!cari} onReset={() => { setJenis(""); setCari(""); }}
        columns={[
          { key: "roll", header: "Roll", mobile: "title", render: (r) => <b>{r.roll}</b> },
          { key: "kinds", header: "Keadaan", mobile: "subtitle", render: (r) => r.kinds.map((k, i) => <span key={k} className={TONE[k] || ""}>{i ? ", " : ""}{nama(k)}</span>) },
          { key: "sistem", header: "Di sistem", align: "right" },
          { key: "fisik", header: "Diukur", align: "right" },
          { key: "ket", header: "Hasil", wrap: true, mobileWrap: true },
        ]} />
    </div>
  );
}
