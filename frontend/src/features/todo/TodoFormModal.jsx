// Buat atau ubah tugas (G4-E, G8-B): untuk diri sendiri (`task.create`) atau orang lain (`task.assign`), dengan daftar periksa,
// tautan dokumen, dan lampiran. `awal` = isian awal (mis. dari jendela dokumen atau usulan asisten); `tugas` = mode ubah.
import { useEffect, useRef, useState } from "react";
import { ListChecks, Paperclip, X } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import { apiErrorText } from "../../utils/apiError";
import { nomorDok, searchDocs } from "../documents/trace/traceApi";
import { kirimPesan } from "../kerja/kerjaApi";
import { buatTugas, daftarOrang, PRIORITAS, ubahTugas } from "./todoApi";

const KOSONG = { title: "", note: "", due_date: "", priority: "normal", assignee_id: "", perlu_periksa: false, periksa: "" };
const BATAS_BERKAS = 5;
const kunciBaru = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
const opsiDok = (n) => ({ value: `${n.doc_type}|${n.doc_id}`, label: [nomorDok(n), n.title].filter(Boolean).join(" · ") });

export default function TodoFormModal({ bolehMenugaskan, bolehDokumen = false, awal, tugas = null, onClose, onDone }) {
  const lama = tugas?.daftar_periksa || [];
  const [form, setForm] = useState(() => (tugas
    ? { ...KOSONG, title: tugas.title, note: tugas.note, due_date: tugas.due_date, priority: tugas.priority, periksa: lama.map((b) => b.teks).join("\n") }
    : { ...KOSONG, title: awal?.title || "", note: awal?.note || "", due_date: awal?.due_date || "", assignee_id: awal?.assignee_id || "" }));
  const [orang, setOrang] = useState([]);
  const [dok, setDok] = useState(awal?.doc_ref ? `${awal.doc_ref.type}|${awal.doc_ref.id}` : "");
  const [pilihanDok, setPilihanDok] = useState(awal?.doc_ref ? [{ value: `${awal.doc_ref.type}|${awal.doc_ref.id}`, label: awal.doc_ref.number }] : []);
  const [cariDok, setCariDok] = useState("");
  const [berkas, setBerkas] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const kunci = useRef(kunciBaru());   // kirim ulang (klik dua kali, sambungan putus) = tugas yang sama
  const pilihBerkas = useRef(null);
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  useEffect(() => {
    if (!bolehMenugaskan || tugas) return undefined;
    let hidup = true;
    daftarOrang().then((j) => { if (hidup) setOrang(j.items || []); }).catch((e) => { if (hidup) setErr(apiErrorText(e, "Daftar orang gagal dimuat.")); });
    return () => { hidup = false; };
  }, [bolehMenugaskan, tugas]);
  useEffect(() => {
    if (!bolehDokumen || tugas) return undefined;
    let hidup = true;
    const t = setTimeout(() => searchDocs(cariDok.trim()).then((x) => {
      if (hidup) setPilihanDok((p) => [...p.filter((o) => o.value === dok), ...x.map(opsiDok).filter((o) => o.value !== dok)]);
    }).catch(() => {}), 300);
    return () => { hidup = false; clearTimeout(t); };
  }, [bolehDokumen, tugas, cariDok]); // eslint-disable-line react-hooks/exhaustive-deps

  function tambahBerkas(e) {
    const baru = [...e.target.files]; e.target.value = "";
    if (berkas.length + baru.length > BATAS_BERKAS || baru.some((b) => b.size > 10 * 1024 * 1024)) { setErr(`Paling banyak ${BATAS_BERKAS} berkas, masing-masing 10 MB.`); return; }
    setErr(""); setBerkas([...berkas, ...baru]);
  }

  const submit = async () => {
    setErr("");
    if (!form.title.trim()) { setErr("Judul tugas wajib diisi."); return; }
    const { periksa, ...isi } = { ...form, title: form.title.trim() };
    const sisa = [...lama];
    const daftar = periksa.split("\n").map((x) => x.trim()).filter(Boolean).map((teks) => {
      const i = sisa.findIndex((b) => b.teks === teks);   // butir yang tidak diubah tetap membawa centangnya
      return i >= 0 ? { id: sisa.splice(i, 1)[0].id, teks } : { teks };
    });
    setBusy(true);
    try {
      if (tugas) {
        const { assignee_id: _a, perlu_periksa: _p, ...ubah } = isi;
        onDone?.(await ubahTugas(tugas.id, { ...ubah, daftar_periksa: daftar }));
        return;
      }
      const [type, id] = dok.split("|");
      const t = await buatTugas({ ...isi, client_key: kunci.current, daftar_periksa: daftar, ...(id ? { doc_ref: { type, id } } : {}) });
      if (berkas.length) await kirimPesan("tugas", t.id, { teks: "", berkas });
      onDone?.(t);
    } catch (e) { setErr(apiErrorText(e, tugas ? "Tugas belum bisa diubah." : "Tugas belum bisa dibuat.")); } finally { setBusy(false); }
  };

  return (
    <FormModal open onClose={onClose} size="md" icon={ListChecks} testId="todo-form" busy={busy} error={err} dirty={berkas.length > 0 || undefined}
      title={tugas ? "Ubah tugas" : "Buat tugas"} subtitle={bolehMenugaskan || tugas ? "" : "Tugas untuk diri sendiri."}
      onSubmit={submit} submitLabel="Simpan tugas" submitTestId="todo-form-save">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-fs-12 font-semibold sm:col-span-2">Judul
          <input className="field mt-1" maxLength={200} data-testid="todo-form-title" value={form.title}
            onChange={(e) => set("title", e.target.value)} placeholder="mis. Telepon Toko Sumber Rejeki" />
        </label>
        {bolehMenugaskan && !tugas && (
          <div className="text-fs-12 font-semibold sm:col-span-2">Dikerjakan oleh
            <KNSelect data-testid="todo-form-assignee" aria-label="Dikerjakan oleh" className="field mt-1" value={form.assignee_id}
              options={[{ value: "", label: "Diri sendiri" }, ...orang.map((o) => ({ value: o.id, label: o.name }))]}
              onValueChange={(v) => set("assignee_id", v || "")} />
          </div>
        )}
        <div className="text-fs-12 font-semibold">Tenggat
          <KNDatePicker data-testid="todo-form-due" className="mt-1" value={form.due_date} onChange={(v) => set("due_date", v || "")} />
        </div>
        <div className="text-fs-12 font-semibold">Prioritas
          <KNSelect data-testid="todo-form-priority" aria-label="Prioritas" className="field mt-1" value={form.priority}
            options={PRIORITAS} onValueChange={(v) => set("priority", v || "normal")} />
        </div>
        <label className="text-fs-12 font-semibold sm:col-span-2">Catatan
          <textarea className="textarea mt-1" rows={2} maxLength={2000} data-testid="todo-form-note" value={form.note}
            onChange={(e) => set("note", e.target.value)} />
        </label>
        <label className="text-fs-12 font-semibold sm:col-span-2">Daftar periksa
          <textarea className="textarea mt-1" rows={3} data-testid="todo-form-periksa-butir" value={form.periksa}
            onChange={(e) => set("periksa", e.target.value)} placeholder="Satu butir per baris" />
        </label>
        {bolehDokumen && !tugas && (
          <div className="text-fs-12 font-semibold sm:col-span-2">Dokumen terkait
            <KNSelect data-testid="todo-form-dokumen" aria-label="Dokumen terkait" className="field mt-1" value={dok} searchable
              placeholder="Cari nomor, pelanggan, atau pemasok" options={[{ value: "", label: "Tanpa dokumen" }, ...pilihanDok]}
              onSearchChange={setCariDok} onValueChange={(v) => setDok(v || "")} />
          </div>
        )}
        {!tugas && (
          <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
            <input ref={pilihBerkas} type="file" multiple hidden accept="image/*,.pdf" data-testid="todo-form-file" onChange={tambahBerkas} />
            <Button kecil icon={Paperclip} onClick={() => pilihBerkas.current?.click()} testId="todo-form-lampir">Lampirkan berkas</Button>
            {berkas.map((b, i) => (
              <span key={`${b.name}-${i}`} className="inline-flex max-w-full items-center gap-1 text-fs-12"><span className="truncate">{b.name}</span>
                <IconButton kecil icon={X} label={`Lepas ${b.name}`} onClick={() => setBerkas(berkas.filter((_, k) => k !== i))} /></span>
            ))}
          </div>
        )}
        {bolehMenugaskan && form.assignee_id && (
          <label className="flex items-center gap-2 text-fs-13 sm:col-span-2">
            <input type="checkbox" data-testid="todo-form-periksa" checked={form.perlu_periksa} onChange={(e) => set("perlu_periksa", e.target.checked)} />
            Saya periksa hasilnya sebelum tugas dianggap selesai
          </label>
        )}
      </div>
    </FormModal>
  );
}
