/**
 * notifDocTarget — buka DOKUMEN yang dituju notifikasi, bukan hanya layarnya (fase 4 · R6, G5-09).
 *
 * Server kini menambahkan `doc = { ref_type, ref_id, number, label }` pada notifikasi yang dokumennya bisa
 * dikenali (nota kredit batal item → SO yang dikoreksi; notifikasi desain → rincian desain). Bentuknya sama dengan
 * hasil `/documents/resolve`, jadi tujuan layarnya memakai peta yang sudah ada (`docLinkTarget`); desain dibuka
 * lewat kanal R&D (`openRnd`) karena layar Desain & Pattern menerima fokus dari sana.
 *
 * Dipakai penangan klik notifikasi (desktop: `App.js` onNavigate; HP: lembar notifikasi):
 *   if (openNotifDocument(n, openDocument)) return;   // dokumen dibuka
 *   navigateTo(n.link);                                // selain itu: layar saja, seperti dulu
 */
import { docLinkTarget } from "../sales_admin/workDeskApi";
import { openRnd } from "../rnd/rndDeepLink";

/** { link } untuk `openDocument`, { rnd } untuk `openRnd`, atau null bila notifikasi tak menunjuk dokumen. */
// Notifikasi Lapor Bayar (LB-T3..T5) membawa `link = "/?view=orders&id=<id pesanan>"` — bukan id layar, jadi dibaca sebagai
// dokumen pesanan (rincian pesanan tempat Lapor bayar / Terima / Tolak berada).
const LINK_PESANAN = /^\/?\?(?:[^#]*&)?view=orders&(?:[^#]*&)?id=([^&#]+)/;
// F1 — notifikasi tanpa dokumen yang menunjuk LAYAR (bukan id layar polos): ringkasan impor mutasi → Meja Keuangan
// (antrean "Mutasi berkode perlu dicek"). `bayar_masuk_mutasi` membawa tautan pesanan (`LINK_PESANAN`) seperti Lapor Bayar.
const LAYAR_JENIS = { ringkasan_mutasi_otomatis: "finance-desk" };
// Kas & Bank 2 (Tugas 4) — pengajuan kas keluar diajukan/diputus. Server melampirkan `doc` (`notification_doc_ref`); bila
// tidak (lookup gagal), id pengajuan diambil dari `ref` (`<id>` · `<id>:<hasil>`, tanpa akhiran `#<penerima>`).
// Kas & Bank 3 (Tugas 4b) — opname kas menunggu keputusan / diputus → opnamenya (`ref` = `<id>#…` · `<id>:<hasil>#…`).
// Kas & Bank 4 (Tugas 4a) — tenggat LPJ uang muka (H-1 / lewat) → rincian PD-nya (`ref` = `<id PD>:<h-1|lewat>`).
const JENIS_PENGAJUAN_KAS = { kas_keluar_diajukan: "cash_out_request", kas_keluar_diputus: "cash_out_request",
  opname_kas_menunggu: "cash_count", opname_kas_diputus: "cash_count", lpj_uang_muka_tenggat: "cash_advance" };
// Kotak Kerja (G8-B) — kabar tugas (`todo_*`, `ref` memuat id tugasnya) membuka jendela tugasnya; disebut di obrolan (`obrolan_sebut`)
// membuka tempat obrolannya: Jejak Dokumen, tugas, atau kanal (`ref` = `obrolan:<tipe>:<id>:<penerima>`).
const ID_TUGAS = /(?:^|:)(tdo_[0-9a-f]+)(?::|#|$)/;
function ruangKerja(n) {
  const [, tipe, id] = /^obrolan:([a-z_]+):([^:#]+)/.exec(n?.ref || "") || [];
  if (n?.type === "obrolan_sebut" && id && tipe !== "tugas" && tipe !== "kanal") return { view: "doc-trace", nav_id: "document-center", trace: { docType: tipe, docId: id } };
  if (n?.type === "obrolan_sebut" && tipe === "kanal") return { view: "my-desk", nav_id: "my-desk", focus_type: "kerja_kanal", focus_id: id };
  const tugas = /^(?:todo_|obrolan_sebut)/.test(n?.type || "") && ID_TUGAS.exec(n?.ref || "");
  return tugas ? { view: "my-desk", nav_id: "my-desk", focus_type: "todo_task", focus_id: tugas[1] } : null;
}
const idDariRef = (ref) => String(ref || "").split("#", 1)[0].split(":", 1)[0];

export function notifDocTarget(n) {
  const kerja = ruangKerja(n);
  if (kerja) return { link: kerja };
  if (!n?.doc && LAYAR_JENIS[n?.type]) return { link: { view: LAYAR_JENIS[n.type] } };
  let d = n?.doc;
  if (!d && typeof n?.link === "string") {
    const m = LINK_PESANAN.exec(n.link);
    if (m) d = { ref_type: "sales_order", ref_id: decodeURIComponent(m[1]), number: "" };
  }
  if (!d && JENIS_PENGAJUAN_KAS[n?.type] && idDariRef(n.ref)) {
    d = { ref_type: JENIS_PENGAJUAN_KAS[n.type], ref_id: idDariRef(n.ref), number: "" };
  }
  if (!d && n?.type === "posisi_retur" && idDariRef(n.ref)) {   // G4-B — barang retur berpindah: buka returnya
    d = { ref_type: idDariRef(n.ref).startsWith("pret_") ? "purchase_return" : "sales_return", ref_id: idDariRef(n.ref), number: "" };
  }
  if (!d || !d.ref_id || !d.ref_type) return null;
  if (d.ref_type === "design") return { rnd: { view: "rnd-designs", designId: d.ref_id } };
  const link = docLinkTarget(d);
  return link ? { link } : null;
}

/** Buka dokumennya bila bisa. true = sudah ditangani (pemanggil tidak perlu navigasi ke layar). */
export function openNotifDocument(n, openDocument) {
  const t = notifDocTarget(n);
  if (!t) return false;
  if (t.rnd) { openRnd(t.rnd); return true; }
  if (typeof openDocument !== "function") return false;
  openDocument(t.link);
  return true;
}
