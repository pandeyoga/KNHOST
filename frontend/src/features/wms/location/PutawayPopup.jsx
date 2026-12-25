/** Jendela "Tempatkan roll": saran bin langsung dimuat, cek kelayakan tiap bin yang dipilih, pengecualian kapasitas beralasan. */
import { useEffect, useState } from "react";
import { Check } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import LoadingLine from "../../../components/LoadingLine";
import StatusBadge from "../../../components/StatusBadge";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { q } from "./locUtils";

export default function PutawayPopup({ roll, binOptions, canOverride, onClose, onDone }) {
  const [bin, setBin] = useState("");
  const [sugg, setSugg] = useState(null);
  const [check, setCheck] = useState(null);
  const [err, setErr] = useState("");
  const [capFull, setCapFull] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    axios.get(`${API}/inventory/putaway/suggest`, { params: { roll_id: roll.id } }).then((r) => setSugg(r.data))
      .catch((e) => { setSugg({ suggestions: [], valid_count: 0 }); setErr(apiErrorText(e, "Gagal memuat saran bin")); });
  }, [roll.id]);

  const pick = async (b) => {
    setBin(b); setCheck(null); setCapFull(false); setErr("");
    if (!b) return;
    try { setCheck((await axios.get(`${API}/inventory/putaway/evaluate`, { params: { roll_id: roll.id, bin: b } })).data); }
    catch (e) { setErr(apiErrorText(e, "Gagal memeriksa bin")); }
  };
  const place = async () => {
    setBusy(true); setErr("");
    try {
      await axios.post(`${API}/inventory/putaway`, { roll_id: roll.id, bin_id: bin, ...(capFull ? { override_reason: reason } : {}) });
      notifySuccess("Roll ditempatkan", `${roll.roll_no} sudah tercatat di bin yang dipilih.`);
      onDone?.();
    } catch (e) {
      setCapFull(e.response?.data?.detail?.code === "BIN_CAPACITY_FULL");
      setErr(apiErrorText(e, "Gagal menempatkan roll"));
    } finally { setBusy(false); }
  };

  const blocked = check?.blocks?.length > 0;
  const c = check?.capacity || {};
  const override = capFull && canOverride;
  return (
    <DetailPopup open onClose={onClose} testId="lp-put" maxWidth="max-w-xl" title={`Tempatkan ${roll.roll_no}`}
      subtitle={`${roll.product_name || roll.sku}, ${q(roll.length_remaining)} ${roll.unit || ""}`}
      footer={(
        <>
          <Button onClick={onClose}>Batal</Button>
          {override
            ? <Button jenis="bahaya" testId={`lp-override-submit-${roll.id}`} disabled={reason.trim().length < 5} sibuk={busy} onClick={place}>Tempatkan dengan pengecualian</Button>
            : <Button jenis="utama" testId={`lp-assign-${roll.id}`} disabled={!bin || !roll.ready || blocked} sibuk={busy} onClick={place}>Tempatkan</Button>}
        </>
      )}>
      <div className="space-y-3 text-fs-13">
        <label className="block">
          <span className="field-label">Bin tujuan</span>
          <KNSelect data-testid={`lp-bin-select-${roll.id}`} value={bin} onValueChange={pick} options={binOptions} searchable
            aria-label={`Bin tujuan ${roll.roll_no}`} className="field w-full" placeholder="Pilih atau pindai bin" />
        </label>
        {!sugg ? <LoadingLine text="Mencari bin yang cocok" testId="lp-suggest-loading" /> : (
          <div data-testid={`lp-suggestions-${roll.id}`}>
            <p className="mb-1 text-kn-text-2">
              {sugg.suggestions.length ? `Saran, ${sugg.valid_count} bin lolos aturan dan kapasitas:`
                : (sugg.warehouse_blocks || [])[0] || "Tidak ada bin yang lolos aturan dan kapasitas."}
            </p>
            <div className="grid gap-1.5">
              {sugg.suggestions.map((s) => (
                <Button key={s.bin_id} testId={`lp-suggestion-${roll.id}-${s.bin_code}`} onClick={() => pick(s.bin_id)}
                  aria-pressed={bin === s.bin_id} icon={bin === s.bin_id ? Check : null} title={s.path}
                  className="!h-auto !justify-start !whitespace-normal text-left">
                  <span className="font-mono">{s.bin_code}</span>
                  <span className="font-normal text-kn-text-2">{s.reason}{s.capacity_rolls ? `, sisa ${s.free_rolls} roll` : ""}</span>
                </Button>
              ))}
            </div>
          </div>
        )}
        {check && (blocked
          ? <StatusBadge tone="danger" testId={`lp-check-${roll.id}`}>{check.blocks.join(", ")}</StatusBadge>
          : (
            <p data-testid={`lp-check-${roll.id}`} className={c.over ? "text-kn-warning-text" : "text-kn-success-text"}>
              {check.path}. {c.limit ? `Isi ${c.count} dari ${c.limit} roll${c.over ? ", sudah penuh" : ""}.` : "Kapasitas bin ini belum diatur."}
            </p>
          ))}
        {err && <ErrorNotice message={err} testId={`lp-queue-error-${roll.id}`} />}
        {override && (
          <label className="block" data-testid={`lp-override-${roll.id}`}>
            <span className="field-label">Alasan melebihi kapasitas (wajib, tercatat)</span>
            <input value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`lp-override-reason-${roll.id}`} className="field w-full" />
          </label>
        )}
      </div>
    </DetailPopup>
  );
}
