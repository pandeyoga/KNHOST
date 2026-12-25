/**
 * recurringShared (G6-A, VB-3) — teks & hitungan murni untuk Tagihan Berulang / Jurnal Berulang (tanpa React).
 *
 *   labelPeriode("2026-12") → "Des 2026"
 *   labelBerulang({recurring_template_id: "rtpl_1", period: "2026-12"}) → "Berulang · Des 2026"
 *   totalJurnal([{debit: 500000}, {credit: 500000}]) → {debit: 500000, credit: 500000, seimbang: true}
 */
import { parseMoney } from "../../../utils/parseMoney";

const BULAN = ["", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

export function labelPeriode(p) {
  const m = /^(\d{4})-(\d{2})$/.exec(String(p || ""));
  return m ? `${BULAN[Number(m[2])] || m[2]} ${m[1]}` : "";
}

/** Label draf yang lahir dari templat berulang (daftar Hutang › Tagihan & usulan jurnal). */
export function labelBerulang(doc) {
  if (!doc?.recurring_template_id) return "";
  const p = labelPeriode(doc.period);
  return p ? `Berulang · ${p}` : "Berulang";
}

const sen = (v) => Math.round((parseMoney(v) || 0) * 100);

export function totalJurnal(lines) {
  const d = (lines || []).reduce((s, l) => s + sen(l.debit), 0);
  const c = (lines || []).reduce((s, l) => s + sen(l.credit), 0);
  return { debit: d / 100, credit: c / 100, seimbang: d > 0 && d === c };
}

export function totalTagihan(lines) {
  return (lines || []).reduce((s, l) => s + sen(l.amount), 0) / 100;
}

export const STATUS_TEMPLAT = [
  { key: "aktif", label: "Aktif" }, { key: "jeda", label: "Dijeda" }, { key: "selesai", label: "Selesai" },
  { key: "", label: "Semua" },
];

/** Jenis templat → jalur API, izin layar (sumber daya + aksi), dan teks. Wewenang dari izin, bukan nama peran. */
export const JENIS_TEMPLAT = {
  tagihan: {
    endpoint: "/recurring-bills", res: "expense_bill", buat: "create", ubah: "update", view: "recurring-bills",
    dataset: "recurring_bills",
    title: "Tagihan Berulang", what: "templat tagihan berulang",
    help: "Sewa, listrik, dan jasa rutin dari pemasok non-produk. Tiap bulan pada tanggal terbitnya lahir DRAF tagihan "
      + "biaya; nominalnya bisa disesuaikan, lalu diajukan seperti tagihan biaya biasa. Berhenti sendiri pada tanggal "
      + "berakhir kontrak.",
  },
  jurnal: {
    endpoint: "/recurring-journals", res: "accounting", buat: "create", ubah: "create", view: "recurring-journals",
    dataset: "recurring_journals",
    title: "Jurnal Berulang", what: "templat jurnal berulang",
    help: "Akrual atau pembebanan biaya dibayar di muka yang berulang tiap bulan. Tiap bulan lahir DRAF usulan jurnal "
      + "bertanggal akhir bulan; periksa lalu setujui di Jurnal (Menunggu persetujuan).",
  },
};

/** Kalimat ringkas draf terakhir sebuah templat: "VB-00012 · Des 2026 · draf". */
const STATUS_DRAF = { draft: "draf", pending_approval: "menunggu persetujuan", pending: "menunggu persetujuan",
  posted: "terposting", paid: "lunas", cancelled: "dibatalkan", rejected: "ditolak" };
export function teksDrafTerakhir(d) {
  if (!d) return "—";
  return [d.nomor || "", labelPeriode(d.period), STATUS_DRAF[d.status] || d.status].filter(Boolean).join(" · ");
}
