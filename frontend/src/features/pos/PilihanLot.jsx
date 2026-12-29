import { Layers, MapPin } from "lucide-react";
import { askChoice, askText } from "../../services/confirmService";
import { formatQty } from "../../utils/formatters";

/**
 * G1-D (keputusan pemilik 7) — toko "wajib satu lot" dan tidak ada satu lot yang cukup: pembuat pesanan memilih dulu
 * (bagi kiriman / toko setuju campur / tunggu). Pilihan & penjelasannya datang dari server supaya kalimatnya satu.
 */
export const PENYETUJU_MIN = 3;
const cukupHuruf = (v) => (String(v || "").match(/\p{L}/gu) || []).length >= PENYETUJU_MIN;
export const pilihanLotLengkap = (v) => Boolean(v?.key) && (v.key !== "approved_mix" || cukupHuruf(v.approved_by));

/** Pilihan layar → isian pesanan yang dikirim ke server. */
export const isianLot = (v) => ({ lot_choice: v.key,
  lot_approval: v.key === "approved_mix" ? { approved_by: v.approved_by.trim() } : null });

/** "Kain A 500 m: lot terbesar LOT-1 (300 m)" — nomor lot tidak dikirim server bila pengguna tidak boleh melihatnya. */
const kalimat = (l) => `${l.product_name} ${formatQty(l.requested_qty)} ${l.unit || ""}: lot terbesar ${l.largest_lot
  ? `${l.largest_lot} (${formatQty(l.largest_lot_qty)} ${l.unit || ""})` : `${formatQty(l.largest_lot_qty)} ${l.unit || ""}`}`;

/** Asal kota barang (kalimat server): diambil dari kota lain, atau ambil sendiri dan kota itu kurang. */
export function AsalKota({ lines = [], testId = "checkout-city-note" }) {
  const isi = lines.filter((l) => l.city_note);
  if (!isi.length) return null;
  return (
    <div data-testid={testId} className="mb-2 rounded-md border border-kn-divider bg-white p-2.5">
      {isi.map((l) => (
        <p key={l.product_id} className="flex items-start gap-1.5 text-fs-12 text-kn-text">
          <MapPin size={13} className="mt-0.5 shrink-0 text-kn-action" aria-hidden="true" />
          <span data-testid={`${testId}-${l.product_id}`}><b>{l.product_name}</b>: {l.city_note}</span>
        </p>
      ))}
    </div>
  );
}

/** `note` = kalimat bagi yang tidak boleh mencatat persetujuan toko (pilihannya tidak dikirim server). `judul`, `sebutan`, dan `teks` tiap baris
 *  diisi pemakai lain dengan pertanyaan yang sama bentuknya (VP-3: versi warna). */
export default function PilihanLot({ lines = [], options = [], note = "", value, onChange, testId = "checkout-lot-choice", sebutan = "Pilihan lot",
  judul = "Toko ini wajib satu lot per kiriman, tetapi belum ada satu lot yang cukup." }) {
  const v = value || {};
  return (
    <fieldset data-testid={testId} className="rounded-md border border-kn-divider bg-white p-3">
      <legend className="sr-only">{sebutan}</legend>
      <p className="flex items-start gap-2 text-fs-13 font-semibold text-kn-text">
        <Layers size={15} className="mt-0.5 shrink-0 text-kn-warning-text" aria-hidden="true" /> {judul}
      </p>
      <ul className="mt-1.5 space-y-0.5 text-fs-12 text-kn-text-2">
        {lines.map((l) => <li key={l.product_id} data-testid={`${testId}-line-${l.product_id}`}>{l.teks || kalimat(l)}</li>)}
      </ul>
      <div className="mt-2 space-y-1.5" role="radiogroup" aria-label={sebutan}>
        {options.map((o) => (
          <label key={o.key} className={`flex min-h-[44px] cursor-pointer items-start gap-2 rounded-md border px-2.5 py-2 ${v.key === o.key ? "border-kn-action bg-kn-action-soft" : "border-kn-divider"}`}>
            <input type="radio" name={testId} data-testid={`${testId}-${o.key}`} className="mt-1" checked={v.key === o.key}
              onChange={() => onChange({ ...v, key: o.key })} />
            <span><span className="block text-fs-13 font-semibold text-kn-text">{o.label}</span>
              <span className="block text-fs-12 text-kn-text-2">{o.help}</span></span>
          </label>
        ))}
      </div>
      {note && <p data-testid={`${testId}-note`} className="mt-2 text-fs-12 text-kn-text-2">{note}</p>}
      {v.key === "approved_mix" && (
        <label className="mt-2 block">
          <span className="field-label">Nama orang toko yang setuju *</span>
          <input data-testid={`${testId}-approved-by`} className="field w-full" value={v.approved_by || ""}
            onChange={(e) => onChange({ ...v, approved_by: e.target.value })} />
        </label>
      )}
    </fieldset>
  );
}

/** Nama orang toko yang setuju lot berbeda. null = batal. */
export const tanyaPenyetuju = (message = "", { title = "Toko setuju lot berbeda?", testId = "lot-approver" } = {}) => askText({
  title, message, reasonLabel: "Nama orang toko yang setuju", reasonMinLength: PENYETUJU_MIN,
  confirmLabel: "Catat persetujuan", testId,
});

/** Penolakan aturan lot dari server (409 ber-`options`) → isian untuk dikirim ulang, atau null bila batal. */
export async function tanyaPilihanLot(detail) {
  const opsi = detail?.options || [];
  const key = await askChoice({ title: "Satu lot tidak cukup", message: detail?.message, testId: "lot-choice",
    choices: opsi.map((o) => ({ key: o.key, label: o.label, description: o.help })) });
  if (!key) return null;
  if (key !== "approved_mix") return isianLot({ key });
  const approved_by = await tanyaPenyetuju();
  return approved_by === null ? null : isianLot({ key, approved_by });
}
