// Kotak Kerja — antrean server menjadi SATU daftar baris: yang lewat tenggat dulu, lalu yang paling lama menunggu.
import { FLOW_LABEL } from "../desks/deskText";

const lewat = (r) => (r.age_kind === "overdue" ? 1 : 0);

const gabung = (...x) => x.filter(Boolean).join(" · ");

/** Dua teks satu baris: apa yang harus dikerjakan, lalu dokumen dan pihaknya. */
export function teksBaris(r, q) {
  if (r.ref_type === "todo_task") return { kerja: r.title, ket: gabung(r.number && !String(r.title).includes(r.number) && r.number, r.subtitle) };
  if (r.ref_type === "meja") return { kerja: r.title, ket: gabung(r.number, r.subtitle) };
  if (q.id === "giliran_saya" && !r._kerja) return { kerja: r.title, ket: gabung(r.number, r.subtitle) };
  const kerja = r._kerja || (q.id === "tugas_wms" && FLOW_LABEL[r.flow_type]) || q.label;
  return { kerja, ket: gabung(r.number, r.title !== kerja && r.title) };
}

export function gabungBaris(queues) {
  const baris = [];
  for (const q of queues || []) for (const r of q.rows || []) {
    const { kerja, ket } = teksBaris(r, q);
    baris.push({ ...r, _queue: q, _kunci: `${q.id}:${r.ref_type}:${r.ref_id}`, _kerja: kerja, _ket: ket });
  }
  return baris.map((r, i) => ({ r, i }))
    .sort((a, b) => lewat(b.r) - lewat(a.r) || (Number(b.r.age_days) || 0) - (Number(a.r.age_days) || 0) || a.i - b.i)
    .map((x) => x.r);
}

/** Pilihan saringan "Jenis": hanya antrean yang berisi. */
export const pilihanJenis = (queues) => (queues || []).filter((q) => (q.rows || []).length > 0)
  .map((q) => ({ key: q.id, label: q.id === "giliran_saya" ? "Dokumen di giliran saya" : q.label, count: Number(q.count) || q.rows.length }));

/** Saring menurut jenis antrean dan kata cari (nomor, judul, keterangan, jenis). */
export function saringBaris(baris, { jenis = "", cari = "" }) {
  const q = cari.trim().toLowerCase();
  return baris.filter((r) => (!jenis || r._queue.id === jenis)
    && (!q || [r._kerja, r.number, r.title, r.subtitle, r._queue.label].join(" ").toLowerCase().includes(q)));
}

export const jumlahAntrean = (queues) => (queues || []).reduce((n, q) => n + (Number(q.count) || 0), 0);
