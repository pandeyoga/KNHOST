/**
 * GeminiIntegrationPanel — FB-01 · kunci Gemini untuk ilustrasi AI (Galeri Desain & varian produk): kunci, model, batas per hari,
 * hidup/mati, dan uji sambungan (G-3).
 */
import { useEffect, useState } from "react";
import { PlugZap } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime } from "../../utils/formatters";
import LayananBagian, { Isian } from "./LayananBagian";

const MODEL_BAWAAN = "gemini-3-pro-image-preview";
const NAMA_MODEL = { [MODEL_BAWAAN]: "Gemini 3 Pro Image", "gemini-3.1-flash-image-preview": "Gemini 3.1 Flash Image" };

export default function GeminiIntegrationPanel() {
  const [cfg, setCfg] = useState(null);
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState(MODEL_BAWAAN);
  const [enabled, setEnabled] = useState(true);
  const [dailyLimit, setDailyLimit] = useState(10);
  const [testing, setTesting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const terima = (gm = {}) => { setCfg(gm); setModel(gm.model || MODEL_BAWAAN); setEnabled(gm.enabled !== false); setDailyLimit(gm.daily_limit || 10); setApiKey(""); };

  async function load() {
    try { terima((await axios.get(`${API}/admin/integrations`)).data?.gemini); }
    catch (e) { setErr(apiErrorText(e, "Gagal memuat kunci Gemini.")); }
  }
  useEffect(() => { load(); }, []);
  async function testConnection() {   // G-3
    setTesting(true); setErr(""); setMsg("");
    try {
      const r = await axios.post(`${API}/admin/integrations/gemini/test`);
      setMsg(`Sambungan Gemini berhasil, ${r.data?.models_seen ?? 0} model terlihat.`);
    } catch (e) { setErr(apiErrorText(e, "Uji sambungan Gemini gagal.")); }
    finally { setTesting(false); load(); }
  }
  async function save({ clear = false } = {}) {
    if (clear && !(await askConfirm({ title: "Hapus kunci Gemini?", danger: true, confirmLabel: "Hapus kunci",
      message: "Ilustrasi AI tidak bisa dibuat sampai kunci baru diisi." }))) return;
    setBusy(true); setErr(""); setMsg("");
    const payload = { gemini_model: model, gemini_enabled: enabled, gemini_daily_limit: Number(dailyLimit) || 10 };
    if (clear) payload.gemini_clear_key = true;
    else if (apiKey.trim()) payload.gemini_api_key = apiKey.trim();
    try {
      terima((await axios.put(`${API}/admin/integrations`, payload)).data?.gemini);
      setMsg(clear ? "Kunci Gemini dihapus." : payload.gemini_api_key ? "Kunci tersimpan. Tekan Uji sambungan untuk memastikannya." : "Pengaturan Gemini tersimpan.");
    } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan pengaturan Gemini.")); }
    finally { setBusy(false); }
  }

  const punya = !!cfg?.has_key;
  const teruji = !!cfg?.verified_at;
  const cost = Number(cfg?.cost_per_image_usd || 0.134);
  const usd = (n, d) => `US$ ${n.toLocaleString("id-ID", { minimumFractionDigits: d, maximumFractionDigits: d })}`;
  const modelOpts = (cfg?.models_available || Object.keys(NAMA_MODEL)).map((m) => ({ value: m, label: NAMA_MODEL[m] || m }));

  return (
    <LayananBagian testId="gemini-integration-panel" judul="Gemini" guna="Membuat ilustrasi AI di Galeri Desain dan varian produk."
      keadaan={!enabled ? "Dimatikan" : !punya ? "Kunci belum diisi" : teruji ? `Berhasil diuji ${formatDateTime(cfg.verified_at)}` : "Kunci belum diuji"}
      tone={enabled && punya && teruji ? "success" : enabled && punya ? "warning" : "neutral"} keadaanTestId="gemini-status"
      loading={!cfg} err={err} onRetry={!cfg ? () => { setErr(""); load(); } : undefined} onTutupErr={() => setErr("")} errTestId="gemini-error"
      msg={msg} onTutupMsg={() => setMsg("")} msgTestId="gemini-msg">
      <label className="flex min-h-[40px] cursor-pointer items-center gap-2 text-fs-14">
        <input data-testid="gemini-enabled" type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        Ilustrasi AI boleh dipakai
      </label>
      <Isian label="Kunci Gemini" hint="Dari aistudio.google.com. Disimpan di server dan tidak pernah ditampilkan kembali.">
        <input data-testid="gemini-apikey" type="password" autoComplete="new-password" className="field" value={apiKey} onChange={(e) => setApiKey(e.target.value)}
          placeholder={punya ? "Sudah tersimpan. Isi untuk mengganti." : "Tempel kunci dari Google AI Studio"} />
      </Isian>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Isian label="Model"><KNSelect data-testid="gemini-model" value={model} onValueChange={setModel} options={modelOpts} className="field" /></Isian>
        <Isian label="Batas ilustrasi per desain atau SKU sehari" hintTestId="gemini-cost-estimate"
          hint={`Perkiraan ${usd(cost, 3)} per gambar, paling banyak ${usd(cost * (Number(dailyLimit) || 0), 2)} per desain sehari.`}>
          <input data-testid="gemini-daily-limit" type="number" min="1" max="200" className="field !w-28" value={dailyLimit} onChange={(e) => setDailyLimit(e.target.value)} />
        </Isian>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button jenis="utama" testId="gemini-save" sibuk={busy} onClick={() => save()}>Simpan</Button>
        {punya ? <Button icon={PlugZap} testId="gemini-test" sibuk={testing} disabled={busy} onClick={testConnection}>Uji sambungan</Button> : null}
        {punya ? <Button jenis="bahaya" testId="gemini-clear" disabled={busy} onClick={() => save({ clear: true })}>Hapus kunci</Button> : null}
      </div>
    </LayananBagian>
  );
}
