/** Dua sumber foto selain unggahan, masing-masing satu jendela: mockup buatan AI dari foto acuan, dan berkas desain R&D yang sudah disetujui. */
import { useEffect, useState } from "react";
import { Link2, Wand2 } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import axios, { API } from "../../services/apiClient";
import { catalogError } from "./catalogApi";

/** `onKirim(data)` → { ok, error }: jendelanya tertutup hanya bila berhasil. */
function useKirimMedia(onKirim, onClose) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const kirim = async (data) => {
    setBusy(true); setError("");
    const r = await onKirim(data);
    if (r.ok) { onClose(); return; }
    setBusy(false); setError(r.error || "");
  };
  return { busy, error, setError, kirim };
}

export function BuatMockup({ items, ai, onClose, onKirim }) {
  const [source, setSource] = useState("");
  const [prompt, setPrompt] = useState("");
  const { busy, error, kirim } = useKirimMedia(onKirim, onClose);
  const acuan = items.filter((m) => !m.ai);
  const siap = ai?.enabled && acuan.length > 0;
  return (
    <FormModal open onClose={onClose} title="Buat mockup dengan AI" subtitle="Hasilnya masuk daftar foto dan menunggu ditinjau." icon={Wand2} testId="media-ai-form" busy={busy} error={error}
      submitLabel={busy ? "Membuat mockup…" : "Buat mockup"} submitTestId="media-ai-generate" submitDisabled={!siap || !source || prompt.trim().length < 3}
      onSubmit={() => kirim({ source_media_id: source, prompt: prompt.trim() })}>
      {!ai?.enabled ? <p data-testid="media-ai-disabled" className="notice-bar warning !mb-0">{ai?.reason || "Pembuat gambar belum disambungkan. Foto tetap bisa diunggah sendiri."}</p>
        : !acuan.length ? <p data-testid="media-ai-tanpa-acuan" className="notice-bar info !mb-0">Unggah satu foto atau artwork dulu. Mockup dibuat dari gambar itu.</p>
          : (
            <div className="grid gap-3">
              <label className="field-label">Foto acuan<KNSelect data-testid="media-ai-source" className="field mt-1" value={source} onValueChange={setSource} placeholder="Pilih foto atau artwork varian ini" options={acuan.map((m) => ({ value: m.id, label: m.filename }))} /></label>
              <label className="field-label">Gambaran yang diinginkan<textarea data-testid="media-ai-prompt" className="textarea mt-1" placeholder="Contoh: model mengenakan kemeja dari kain ini, tampak depan, pencahayaan studio" value={prompt} onChange={(e) => setPrompt(e.target.value)} maxLength={1500} /></label>
            </div>
          )}
    </FormModal>
  );
}

export function AmbilDesain({ product, onClose, onKirim }) {
  const [designs, setDesigns] = useState(null);
  const [designId, setDesignId] = useState(product.design_id || "");
  const [fileId, setFileId] = useState("");
  const { busy, error, setError, kirim } = useKirimMedia(onKirim, onClose);
  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/design-gallery`).then((r) => { if (hidup) setDesigns((r.data || []).filter((d) => d.status === "approved")); })
      .catch((e) => { if (hidup) { setDesigns([]); setError(catalogError(e)); } });
    return () => { hidup = false; };
  }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  const design = (designs || []).find((d) => d.id === designId);
  const berkas = (design?.files || []).filter((f) => !f.ai?.demo && f.content_type?.startsWith("image/"));
  return (
    <FormModal open onClose={onClose} title="Ambil foto dari desain R&D" subtitle="Hanya desain yang sudah disetujui." icon={Link2} testId="media-design-form" busy={busy} error={error}
      submitLabel={busy ? "Menambahkan…" : "Tambahkan ke foto varian"} submitTestId="media-design-import" submitDisabled={!design || !fileId}
      onSubmit={() => kirim({ design_id: designId, file_id: fileId, version: design.version || 1 })}>
      <div className="grid gap-3">
        <label className="field-label">Desain<KNSelect data-testid="media-design-select" className="field mt-1" searchable placeholder={designs ? "Pilih desain" : "Memuat desain…"} emptyText="Belum ada desain yang disetujui" value={designId} onValueChange={(v) => { setDesignId(v); setFileId(""); }}
          options={(designs || []).map((d) => ({ value: d.id, label: `${d.code || d.title} · v${d.version || 1}` }))} /></label>
        <label className="field-label">Berkas<KNSelect data-testid="media-design-file" className="field mt-1" placeholder="Pilih berkas gambar" emptyText="Desain ini tidak punya berkas gambar" disabled={!design} value={fileId} onValueChange={setFileId} options={berkas.map((f) => ({ value: f.id, label: f.filename }))} /></label>
      </div>
    </FormModal>
  );
}
