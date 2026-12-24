/** OpenAiIntegrationPanel — GRN Fase 4 · kunci OpenAI untuk baca otomatis surat jalan. Kunci tidak pernah ditampilkan kembali. */
import { useEffect, useState } from "react";
import { PlugZap } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import LinkCard from "../../components/LinkCard";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime } from "../../utils/formatters";
import LayananBagian, { Isian } from "./LayananBagian";

export default function OpenAiIntegrationPanel() {
  const [cfg, setCfg] = useState(null);
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const load = () => axios.get(`${API}/admin/integrations`).then((r) => setCfg(r.data?.openai || {})).catch((e) => setErr(apiErrorText(e, "Gagal memuat kunci OpenAI.")));
  useEffect(() => { load(); }, []);
  const act = async (nama, fn) => {
    setBusy(nama); setErr(""); setMsg("");
    try { setMsg(await fn()); setApiKey(""); } catch (e) { setErr(apiErrorText(e, "Gagal diproses.")); } finally { setBusy(""); load(); }
  };
  const save = () => act("simpan", () => axios.put(`${API}/admin/integrations`, { openai_api_key: apiKey.trim() }).then(() => "Kunci tersimpan. Tekan Uji sambungan untuk memastikannya."));
  const clear = async () => {
    if (!(await askConfirm({ title: "Hapus kunci OpenAI?", danger: true, confirmLabel: "Hapus kunci",
      message: "Surat jalan tidak lagi dibaca otomatis sampai kunci baru diisi. Kedatangan tetap bisa diisi manual." }))) return;
    act("hapus", () => axios.put(`${API}/admin/integrations`, { openai_clear_key: true }).then(() => "Kunci OpenAI dihapus."));
  };
  const test = () => act("uji", () => axios.post(`${API}/admin/integrations/openai/test`).then((r) => `Sambungan OpenAI berhasil, ${r.data?.models_seen ?? 0} model terlihat.`));
  const punya = !!cfg?.has_key;
  const teruji = !!cfg?.verified_at;
  const server = cfg?.source === "env";
  return (
    <LayananBagian testId="openai-integration-panel" judul="OpenAI" guna="Membaca foto surat jalan di penerimaan barang. Foto dikirim ke OpenAI dan tidak disimpan di sana."
      keadaan={!punya ? "Kunci belum diisi" : teruji ? `Berhasil diuji ${formatDateTime(cfg.verified_at)}` : "Kunci belum diuji"}
      tone={punya && teruji ? "success" : punya ? "warning" : "neutral"} keadaanTestId="openai-status"
      loading={!cfg} err={err} onRetry={!cfg ? () => { setErr(""); load(); } : undefined} onTutupErr={() => setErr("")} errTestId="openai-error"
      msg={msg} onTutupMsg={() => setMsg("")} msgTestId="openai-msg">
      <Isian label="Kunci OpenAI" hint={server ? "Kunci yang dipakai berasal dari pengaturan server, jadi tidak bisa dihapus dari sini." : "Dari platform.openai.com. Disimpan di server dan tidak pernah ditampilkan kembali."}>
        <div className="flex flex-wrap gap-2">
          <input data-testid="openai-apikey" type="password" autoComplete="new-password" className="field min-w-[220px] flex-1" value={apiKey} onChange={(e) => setApiKey(e.target.value)}
            placeholder={punya ? "Sudah tersimpan. Isi untuk mengganti." : "Tempel kunci dari OpenAI"} />
          <Button jenis="utama" testId="openai-save" sibuk={busy === "simpan"} disabled={!!busy || !apiKey.trim()} onClick={save}>Simpan kunci</Button>
          {punya ? <Button icon={PlugZap} testId="openai-test" sibuk={busy === "uji"} disabled={!!busy} onClick={test}>Uji sambungan</Button> : null}
          {punya && !server ? <Button jenis="bahaya" testId="openai-clear" disabled={!!busy} onClick={clear}>Hapus kunci</Button> : null}
        </div>
      </Isian>
      <LinkCard testId="openai-ocr-link" what="Baca otomatis per PT, model, anggaran, dan tarif" where="Pengaturan › Gudang & RFID › Penerimaan Barang" view="settings-receiving-ocr" />
    </LayananBagian>
  );
}
