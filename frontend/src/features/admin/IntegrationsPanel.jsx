/**
 * IntegrationsPanel — FASE H5 · kunci Anthropic (tanda otomatis pada gambar galeri).
 *
 * Kunci TIDAK pernah ditampilkan kembali; layar hanya tahu "tersimpan". KP-T8 — wewenang = izin `integration.manage`
 * (prop `canManage`). Hidup/mati dan model (KP-31) ada di Pusat Pengaturan (`integrations.anthropic.*`); layar ini
 * menampilkan nilai yang dipakai mesin.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import LinkCard from "../../components/LinkCard";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import LayananBagian, { Isian } from "./LayananBagian";

export default function IntegrationsPanel({ canManage = true }) {
  const [cfg, setCfg] = useState(null);
  const [secretsOk, setSecretsOk] = useState(true);
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const terima = (d) => { setCfg(d?.anthropic || {}); setSecretsOk(d?.secrets_key_configured !== false); setApiKey(""); };

  async function load() {
    setErr("");
    try { terima((await axios.get(`${API}/admin/integrations`)).data); }
    catch (e) { setErr(apiErrorText(e, "Gagal memuat kunci Anthropic.")); }
  }
  useEffect(() => { load(); }, []);

  async function save({ clear = false } = {}) {
    if (clear && !(await askConfirm({ title: "Hapus kunci Anthropic?", danger: true, confirmLabel: "Hapus kunci",
      message: "Gambar galeri tidak lagi diberi tanda otomatis sampai kunci baru diisi." }))) return;
    setBusy(true); setErr(""); setMsg("");
    try {
      terima((await axios.put(`${API}/admin/integrations`, clear ? { anthropic_clear_key: true } : { anthropic_api_key: apiKey.trim() })).data);
      setMsg(clear ? "Kunci Anthropic dihapus." : "Kunci Anthropic tersimpan.");
    } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan kunci Anthropic.")); }
    finally { setBusy(false); }
  }

  const punya = !!cfg?.has_key;
  const aktif = punya && !!cfg?.enabled;
  return (
    <LayananBagian testId="integrations-panel" judul="Anthropic" guna="Memberi tanda otomatis pada gambar galeri desain."
      keadaan={aktif ? "Dipakai" : punya ? "Dimatikan di pengaturan" : "Kunci belum diisi"} tone={aktif ? "success" : "neutral"} keadaanTestId="integrations-status"
      loading={!cfg} err={err} onRetry={!cfg ? load : undefined} onTutupErr={() => setErr("")} errTestId="integrations-error"
      msg={msg} onTutupMsg={() => setMsg("")} msgTestId="integrations-msg">
      {!secretsOk ? (
        <p className="cfg-pita warn" data-testid="integrations-secrets-warning">Kunci enkripsi server belum dipasang. Rahasia yang disimpan sekarang belum terenkripsi.</p>
      ) : null}
      {canManage ? (
        <Isian label="Kunci Anthropic" hint="Disimpan di server dan tidak pernah ditampilkan kembali.">
          <div className="flex flex-wrap gap-2">
            <input data-testid="integrations-apikey" type="password" autoComplete="new-password" className="field min-w-[220px] flex-1" value={apiKey} onChange={(e) => setApiKey(e.target.value)}
              placeholder={punya ? "Sudah tersimpan. Isi untuk mengganti." : "Tempel kunci dari Anthropic"} />
            <Button jenis="utama" testId="integrations-save" sibuk={busy} disabled={!apiKey.trim()} onClick={() => save()}>Simpan kunci</Button>
            {punya ? <Button jenis="bahaya" testId="integrations-clear" disabled={busy} onClick={() => save({ clear: true })}>Hapus kunci</Button> : null}
          </div>
        </Isian>
      ) : null}
      <LinkCard testId="integrations-registry-link" what="Hidup atau mati, dan model pengenal gambar" where="Pengaturan › Sistem › AI & Tampilan" view="settings-cfg-system"
        summary={<span data-testid="integrations-model-used">model dipakai {cfg?.model || "belum dipilih"}</span>} />
    </LayananBagian>
  );
}
