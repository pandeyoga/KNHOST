// Asisten di obrolan (G8-B): merangkum percakapan dan mengusulkan tugas. Usulan hanya mengisi formulir; tugas baru ada setelah
// orangnya menekan Simpan. Tampil hanya bila server menyatakan mesin Tanya KN hidup dan pelaku memegang izinnya (`asisten`).
import { useState } from "react";
import { Plus, Sparkles } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatDate } from "../../utils/formatters";
import TodoFormModal from "../todo/TodoFormModal";
import { ringkasObrolan } from "./kerjaApi";

export default function AsistenObrolan({ tipe, id, bolehMenugaskan, dokumen }) {
  const [hasil, setHasil] = useState(null);
  const [sibuk, setSibuk] = useState(false);
  const [err, setErr] = useState("");
  const [buat, setBuat] = useState(-1);      // nomor usulan yang formulirnya terbuka
  const [jadi, setJadi] = useState([]);      // usulan yang sudah menjadi tugas

  async function ringkas() {
    setSibuk(true); setErr("");
    try { setHasil(await ringkasObrolan(tipe, id)); setJadi([]); }
    catch (e) { setErr(apiErrorText(e, "Asisten belum bisa menjawab.")); } finally { setSibuk(false); }
  }
  const usulan = hasil?.usulan[buat];
  return (
    <div className="grid gap-2" data-testid="asisten">
      <div><Button kecil icon={Sparkles} sibuk={sibuk} onClick={ringkas} testId="asisten-ringkas">{hasil ? "Ringkas ulang" : "Ringkas obrolan"}</Button></div>
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="asisten-error" />
      {hasil && (
        <div className="max-h-72 overflow-y-auto rounded-lg bg-kn-neutral-soft p-3 text-fs-14" data-testid="asisten-hasil">
          <p className="whitespace-pre-wrap">{hasil.ringkasan}</p>
          {hasil.usulan.length > 0 && <h5 className="mt-3 text-fs-13 font-semibold">Usulan tugas</h5>}
          <ul className="divide-y divide-kn-divider">
            {hasil.usulan.map((u, i) => (
              <li key={i} className="flex items-center gap-2 py-2">
                <span className="min-w-0 flex-1">{u.title}
                  <span className="block text-fs-12 text-kn-text-2">{[u.assignee_name, u.due_date && `tenggat ${formatDate(u.due_date)}`].filter(Boolean).join(" · ")}</span></span>
                <Button kecil icon={jadi.includes(i) ? null : Plus} disabled={jadi.includes(i)} testId={`asisten-buat-${i}`} onClick={() => setBuat(i)}>
                  {jadi.includes(i) ? "Sudah dibuat" : "Buat tugas"}</Button>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-fs-12 text-kn-text-2">Ditulis asisten dari isi obrolan. Periksa lagi sebelum dipakai.</p>
        </div>
      )}
      {usulan && (
        <TodoFormModal bolehMenugaskan={bolehMenugaskan} bolehDokumen={Boolean(dokumen)}
          awal={{ title: usulan.title, note: usulan.note, due_date: usulan.due_date, assignee_id: bolehMenugaskan ? usulan.assignee_id : "", doc_ref: dokumen }}
          onClose={() => setBuat(-1)} onDone={() => { setJadi([...jadi, buat]); setBuat(-1); notifySuccess("Tugas dibuat."); }} />
      )}
    </div>
  );
}
