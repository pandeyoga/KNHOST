/**
 * LinkedDesignsPanel — hasil desain untuk satu permintaan.
 * Desainer mengunggah hasilnya langsung di sini (G7-L2): unggahan pertama membuat desainnya (kode dan kategori ikut permintaan),
 * berikutnya masuk ke ronde yang sedang berjalan, lalu diajukan. Desain yang sudah ada bisa ditautkan. Status permintaan
 * mengikuti desainnya (diajukan, diminta revisi, disetujui).
 */
import { useEffect, useState } from "react";
import { Upload } from "lucide-react";
import Button from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { Bagian, Isian } from "../purchasing/daftarBagian";
import { openRnd } from "../rnd/rndDeepLink";
import { designFileUrl, designLifecycle, uploadDesignKindFile } from "../rnd/rndApi";
import DesignImage from "../rnd/design/DesignImage";
import { DESIGN_STATUS_META, fmtScore, nadaPil } from "../rnd/rndMeta";
import { createDesignFromRequest, getDesignRequest, linkDesignToRequest, linkableDesigns } from "./designRequestsApi";
import { useTerbaru } from "../../hooks/useSaatBuka";

/** Desain yang ronde berjalannya masih bisa diisi berkas. */
const BISA_DIISI = ["draft", "revision"];

export function DesignMiniCard({ d, testId, children }) {
  const meta = DESIGN_STATUS_META[d.status] || DESIGN_STATUS_META.draft;
  return (
    <div data-testid={testId} className="flex flex-wrap items-center gap-3 border-b border-kn-row py-2.5 last:border-b-0">
      <div className="h-14 w-14 shrink-0 overflow-hidden rounded-md bg-kn-neutral-soft">
        {d.cover_file_id
          ? <DesignImage src={designFileUrl(d.id, d.cover_file_id)} alt={d.title} compact className="h-full w-full object-cover" loading="lazy" data-testid={`${testId}-cover`} />
          : <span className="flex h-full items-center justify-center px-1 text-center text-fs-12 text-kn-text-2">Belum ada</span>}
      </div>
      <div className="min-w-0 flex-1 basis-40">
        <p className="flex flex-wrap items-center gap-2 text-fs-14"><b>{d.code || "Tanpa kode"}</b><StatusBadge tone={nadaPil(meta.cls)} label={meta.label} /></p>
        <p className="truncate text-fs-14">{d.title}</p>
        <p className="text-fs-12 text-kn-text-2">{[d.round_label, `${d.artwork_count || 0} berkas`, d.final_score != null && `nilai ${fmtScore(d.final_score)}`, d.created_by].filter(Boolean).join(", ")}</p>
      </div>
      <div className="flex flex-wrap gap-2 max-sm:w-full">
        <Button testId={`${testId}-open`} onClick={() => openRnd({ view: "rnd-designs", designId: d.id })}>Buka desain</Button>
        {children}
      </div>
    </div>
  );
}

const KELAS = { utama: "primary-button", biasa: "secondary-button" };

/** Tombol pilih berkas; `utama` = satu-satunya langkah berikutnya. */
function PilihBerkas({ onPick, sibuk, disabled, utama = false, testId, children }) {
  const mati = sibuk || disabled;
  return (
    <label className={`${KELAS[utama ? "utama" : "biasa"]} ${mati ? "pointer-events-none opacity-60" : "cursor-pointer"}`} aria-disabled={mati || undefined}>
      <Upload size={16} aria-hidden="true" /> {sibuk ? "Mengunggah…" : children}
      <input type="file" className="sr-only" accept="image/*,.pdf" multiple disabled={mati} data-testid={testId}
        onChange={(e) => { const list = Array.from(e.target.files || []); e.target.value = ""; if (list.length) onPick(list); }} />
    </label>
  );
}

export default function LinkedDesignsPanel({ doc, canWork, onChanged, onError }) {
  const designs = doc.designs || [];
  const canStart = canWork && ["assigned", "in_progress", "revision"].includes(doc.status);
  const [title, setTitle] = useState((doc.brief || "").slice(0, 80));
  const [pick, setPick] = useState("");
  const [choices, setChoices] = useState(null);
  const [busy, setBusy] = useState("");
  const [menautkan, setMenautkan] = useState(false);
  const hasCats = !!doc.category_code && !!doc.design_category_code;

  const galatInduk = useTerbaru(onError);
  useEffect(() => {
    if (!menautkan || choices) return;
    linkableDesigns().then((rows) => setChoices(rows.map((g) => ({
      value: g.id, label: [g.code || "Tanpa kode", g.title, (DESIGN_STATUS_META[g.status] || {}).label || g.status].filter(Boolean).join(", ") }))))
      .catch((e) => { setChoices([]); galatInduk.current?.(e); });
  }, [menautkan, choices, galatInduk]);

  /** Jalankan satu langkah lalu muat permintaan terbaru; galat ditampilkan di jendela, yang sudah tersimpan tetap tampil. */
  async function run(nama, fn) {
    setBusy(nama);
    try { const pesan = await fn(); onChanged?.(await getDesignRequest(doc.id), pesan); }
    catch (e) { onError?.(e); } finally { setBusy(""); }
  }
  /** Unggah berkas satu per satu ke ronde berjalan. */
  async function kirimBerkas(designId, list) {
    let ok = 0;
    for (const f of list) {
      try { await uploadDesignKindFile(designId, "artwork", f); ok += 1; }   // eslint-disable-line no-await-in-loop
      catch (e) { onError?.(`${f.name} belum terunggah. ${apiErrorText(e, "Coba lagi.")}`); }
    }
    return ok;
  }
  const unggah = (list, design) => {
    setBusy("unggah");
    (async () => {
      let id = design?.id;
      try {
        if (!id) id = (await createDesignFromRequest(doc.id, title.trim()))?.design?.id;
        const ok = await kirimBerkas(id, list);
        onChanged?.(await getDesignRequest(doc.id), ok ? `${ok} berkas terunggah. Periksa, lalu ajukan.` : "Desain dibuat, berkasnya belum terunggah.");
      } catch (e) { onError?.(e); } finally { setBusy(""); }
    })();
  };
  const ajukan = async (d) => {
    setBusy("ajukan");
    try {
      await designLifecycle(d.id, "submit", { note: "" });
      onChanged?.(await getDesignRequest(doc.id), "Desain diajukan, menunggu keputusan.");
    } catch (e) { onError?.(e); } finally { setBusy(""); }
  };

  return (
    <Bagian judul="Hasil desain" testId="dsr-linked-designs">
      {designs.length > 0 ? (
        <div className="border-t border-kn-divider">
          {designs.map((d) => {
            const isi = canStart && d.studio && BISA_DIISI.includes(d.status);
            return (
              <DesignMiniCard key={d.id} d={d} testId={`dsr-design-${d.id}`}>
                {isi && <PilihBerkas testId={`dsr-unggah-${d.id}`} sibuk={busy === "unggah"} disabled={!!busy} utama={!d.artwork_count} onPick={(list) => unggah(list, d)}>Unggah hasil</PilihBerkas>}
                {isi && d.artwork_count > 0 && <Button jenis="utama" testId={`dsr-ajukan-${d.id}`} sibuk={busy === "ajukan"} disabled={!!busy} onClick={() => ajukan(d)}>Ajukan</Button>}
              </DesignMiniCard>
            );
          })}
        </div>
      ) : (
        <p data-testid="dsr-designs-empty" className="text-fs-14 text-kn-text-2">
          {canStart ? (hasCats ? "Belum ada hasil." : "Kategori permintaan ini belum diisi. Minta MD melengkapinya dulu.")
            : doc.status === "submitted" ? "Belum ada hasil. Desainer bisa mulai sesudah ditugaskan." : "Belum ada hasil dari desainer."}
        </p>
      )}

      {canStart && (
        <div className="mt-2 grid gap-3" data-testid="dsr-start-work">
          {designs.length === 0 && hasCats && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-end">
              <Isian label="Judul desain"><input data-testid="dsr-new-design-title" className="field" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Contoh: Salur pelangi senja" /></Isian>
              <PilihBerkas testId="dsr-unggah-hasil" utama sibuk={busy === "unggah"} disabled={!!busy || !title.trim()} onPick={(list) => unggah(list)}>Unggah hasil</PilihBerkas>
              <Button testId="dsr-create-design-button" sibuk={busy === "buat"} disabled={!!busy || !title.trim()} title="Buat desainnya dulu, berkasnya menyusul"
                onClick={() => run("buat", async () => { const r = await createDesignFromRequest(doc.id, title.trim()); if (r?.design?.id) openRnd({ view: "rnd-designs", designId: r.design.id }); return "Desain dibuat."; })}>Buat tanpa berkas</Button>
            </div>
          )}
          {menautkan ? (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
              <Isian label="Desain yang belum punya permintaan"><KNSelect data-testid="dsr-link-design-select" value={pick} onValueChange={setPick} options={choices || []}
                className="field" placeholder={!choices ? "Memuat…" : choices.length ? "Pilih desain" : "Tidak ada desain yang bisa ditautkan"} searchable /></Isian>
              <Button testId="dsr-link-design-button" sibuk={busy === "taut"} disabled={!!busy || !pick} onClick={() => run("taut", async () => { await linkDesignToRequest(doc.id, pick); setPick(""); setMenautkan(false); return "Desain ditautkan."; })}>Tautkan</Button>
            </div>
          ) : (
            <div><button type="button" className="link-button" data-testid="dsr-mode-link" onClick={() => setMenautkan(true)}>Tautkan desain yang sudah ada</button></div>
          )}
        </div>
      )}
    </Bagian>
  );
}
