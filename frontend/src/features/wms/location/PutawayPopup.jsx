/**
 * Jendela "Taruh di rak": satu roll, atau beberapa roll sekaligus ke satu kotak. Saran kotak langsung dimuat, kelayakan kotak yang dipilih diperiksa server,
 * dan kotak penuh hanya bisa dilewati dengan alasan oleh yang berizin. `binOptions` = [{ value, label, batas, roll }].
 */
import { useEffect, useMemo, useState } from "react";
import { Check } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import LoadingLine from "../../../components/LoadingLine";
import StatusBadge from "../../../components/StatusBadge";
import axios, { API } from "../../../services/apiClient";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { q } from "./locUtils";
import { taruhRoll } from "./taruhRoll";

export default function PutawayPopup({ roll, rolls, binOptions, canOverride, onClose, onDone }) {
  const semua = useMemo(() => rolls || [roll], [rolls, roll]);
  const acuan = semua[0];
  const [sisa, setSisa] = useState(semua);          // yang belum ditaruh; berkurang bila sebagian sudah berhasil
  const [bin, setBin] = useState("");
  const [sugg, setSugg] = useState(null);
  const [check, setCheck] = useState(null);
  const [err, setErr] = useState("");
  const [capFull, setCapFull] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [gagal, setGagal] = useState([]);
  const [maju, setMaju] = useState(0);              // roll yang sudah dikerjakan selama menyimpan
  const banyak = sisa.length > 1;

  useEffect(() => {
    axios.get(`${API}/inventory/putaway/suggest`, { params: { roll_id: acuan.id } }).then((r) => setSugg(r.data))
      .catch((e) => { setSugg({ suggestions: [], valid_count: 0 }); setErr(apiErrorText(e, "Saran kotaknya belum bisa dimuat. Pilih kotaknya sendiri, atau coba lagi.")); });
  }, [acuan.id]);

  const pick = async (b) => {
    setBin(b); setCheck(null); setCapFull(false); setErr(""); setGagal([]);
    if (!b) return;
    try { setCheck((await axios.get(`${API}/inventory/putaway/evaluate`, { params: { roll_id: acuan.id, bin: b } })).data); }
    catch (e) { setErr(apiErrorText(e, "Kotaknya belum bisa diperiksa. Coba lagi.")); }
  };
  const kodeBin = binOptions.find((o) => o.value === bin)?.kode || check?.bin_code || "";
  const place = async (dilihat) => {
    setBusy(true); setErr(""); setGagal([]); setMaju(0);
    const h = await taruhRoll(sisa, bin, { alasan: capFull ? reason : "", dilihat, kabar: setMaju });
    setBusy(false);
    if (!h.gagal.length) {
      notifySuccess(semua.length > 1 ? `${semua.length} roll ditaruh` : "Roll ditaruh", `${semua.length > 1 ? "Semuanya" : acuan.roll_no} sudah tercatat di ${kodeBin || "kotak yang dipilih"}.`);
      onDone?.();
      return;
    }
    const pertama = h.gagal[0];
    if (sisa.length === 1 && pertama.kode === "RAK_BERUBAH") {   // orang lain baru menaruhnya: yang memegang kainnya boleh memutuskan
      if (await askConfirm({ title: `Tetap taruh ${acuan.roll_no} di ${kodeBin}?`, message: pertama.pesan, confirmLabel: "Tetap taruh", cancelLabel: "Jangan dipindah" })) {
        await place({ [acuan.id]: pertama.detail.bin_id || "" });
      }
      return;
    }
    setSisa(h.gagal.map((g) => g.roll));
    setCapFull(pertama.kode === "BIN_CAPACITY_FULL");
    setErr(h.berhasil.length ? `${h.berhasil.length} roll sudah ditaruh, ${h.gagal.length} belum. ${pertama.pesan}` : pertama.pesan);
    setGagal(h.gagal.length > 1 && pertama.kode !== "BIN_CAPACITY_FULL" ? h.gagal : []);
  };
  const tutup = () => (sisa.length < semua.length ? onDone?.() : onClose());

  const blocked = check?.blocks?.length > 0;
  const c = check?.capacity || {};
  const tempat = c.limit ? Math.max(0, c.limit - c.count) : null;
  const override = capFull && canOverride;
  const siap = banyak || acuan.ready !== false;
  return (
    <DetailPopup open onClose={tutup} testId="lp-put" maxWidth="max-w-xl" busy={busy} title={banyak ? `Taruh ${sisa.length} roll di rak` : `Taruh ${sisa[0].roll_no} di rak`}
      subtitle={banyak ? sisa.slice(0, 4).map((r) => r.roll_no).join(", ") + (sisa.length > 4 ? `, dan ${sisa.length - 4} lagi` : "")
        : [acuan.product_name || acuan.sku, `${q(acuan.length_remaining)} ${acuan.unit || ""}`, acuan.bin_code && `sekarang di ${acuan.bin_code}`].filter(Boolean).join(", ")}
      footer={(
        <>
          {busy && banyak && <span className="mr-auto text-fs-13 text-kn-text-2" role="status" data-testid="lp-put-maju">{formatQty(maju)} dari {formatQty(sisa.length)} roll ditaruh</span>}
          <Button onClick={tutup} disabled={busy}>{sisa.length < semua.length ? "Tutup" : "Batal"}</Button>
          {override
            ? <Button jenis="bahaya" testId={`lp-override-submit-${acuan.id}`} disabled={reason.trim().length < 5} sibuk={busy} onClick={() => place()}>Taruh walau penuh</Button>
            : <Button jenis="utama" testId={`lp-assign-${acuan.id}`} disabled={!bin || !siap || blocked} sibuk={busy} onClick={() => place()}>{banyak ? `Taruh ${sisa.length} roll` : "Taruh di rak"}</Button>}
        </>
      )}>
      <div className="space-y-3 text-fs-13">
        <label className="block">
          <span className="field-label">Kotak tujuan</span>
          <KNSelect data-testid={`lp-bin-select-${acuan.id}`} value={bin} onValueChange={pick} options={binOptions.filter((o) => o.value !== acuan.bin_id)} searchable
            aria-label={banyak ? "Kotak tujuan" : `Kotak tujuan ${acuan.roll_no}`} className="field w-full" placeholder="Pilih atau pindai kotak" />
        </label>
        {!sugg ? <LoadingLine text="Mencari kotak yang cocok" testId="lp-suggest-loading" /> : (
          <div data-testid={`lp-suggestions-${acuan.id}`}>
            <p className="mb-1 text-kn-text-2">
              {sugg.suggestions.length ? `Saran${banyak ? ` untuk ${acuan.roll_no}` : ""}, ${formatQty(sugg.valid_count)} kotak cocok dan masih ada tempatnya:`
                : (sugg.warehouse_blocks || [])[0] || "Tidak ada kotak yang cocok dan masih ada tempatnya."}
            </p>
            <div className="grid gap-1.5">
              {sugg.suggestions.map((s) => (
                <Button key={s.bin_id} testId={`lp-suggestion-${acuan.id}-${s.bin_code}`} onClick={() => pick(s.bin_id)}
                  aria-pressed={bin === s.bin_id} icon={bin === s.bin_id ? Check : null} title={s.path}
                  className="!h-auto !justify-start !whitespace-normal text-left">
                  <span className="font-mono">{s.bin_code}</span>
                  <span className="font-normal text-kn-text-2">{s.reason}{s.capacity_rolls ? `, sisa ${s.free_rolls} tempat` : ""}</span>
                </Button>
              ))}
            </div>
          </div>
        )}
        {check && (blocked
          ? <StatusBadge tone="danger" testId={`lp-check-${acuan.id}`}>{check.blocks.join(", ")}</StatusBadge>
          : (
            <p data-testid={`lp-check-${acuan.id}`} className={c.over || (tempat != null && tempat < sisa.length) ? "text-kn-warning-text" : "text-kn-success-text"}>
              {check.path}. {!c.limit ? "Batas isi kotak ini belum diatur." : c.over ? `Isi ${c.count} dari ${c.limit} roll, sudah penuh.`
                : `Isi ${c.count} dari ${c.limit} roll${tempat < sisa.length ? `, jadi hanya ${tempat} roll yang muat` : ""}.`}
            </p>
          ))}
        {err && <ErrorNotice message={err} testId={`lp-queue-error-${acuan.id}`} />}
        {gagal.length > 0 && (
          <ul className="space-y-1 text-kn-danger-text" data-testid="lp-put-gagal">
            {gagal.slice(0, 8).map((g) => <li key={g.roll.id}><b>{g.roll.roll_no}</b>: {g.pesan}</li>)}
            {gagal.length > 8 && <li>dan {gagal.length - 8} roll lagi.</li>}
          </ul>
        )}
        {capFull && !canOverride && <p className="text-kn-text-2">Pilih kotak lain, atau minta Admin Gudang menaruhnya dengan alasan.</p>}
        {override && (
          <label className="block" data-testid={`lp-override-${acuan.id}`}>
            <span className="field-label">Alasan melebihi batas isi (wajib, tercatat)</span>
            <input value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`lp-override-reason-${acuan.id}`} className="field w-full" />
          </label>
        )}
      </div>
    </DetailPopup>
  );
}
