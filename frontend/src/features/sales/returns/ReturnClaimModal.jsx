/** RQC-T13 — satu klaim pemasok/makloon (KRP-): Periksa (ubah harga baris & ongkir) → Teruskan (Buat retur beli / Tandai
 *  diteruskan manual + rujukan) · Batalkan (alasan). Tulis butuh `sales_return.post` (retur beli juga `purchase_return.create`).
 *  "Teruskan" baru aktif sesudah "Periksa" (status `diperiksa`); klaim makloon / pihak belum diketahui hanya "diteruskan manual"
 *  (spec §5.5(7), §12 `KLAIM_SUDAH_DIPUTUS`). Galat server tampil lewat `apiErrorText`. */
import { useEffect, useRef, useState } from "react";
import { ClipboardCheck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import { can } from "../../../config/roles";
import useIntentKey from "../../../hooks/useIntentKey";
import { moneyPost } from "../../../utils/moneyRequest";
import { apiErrorText } from "../../../utils/apiError";
import { askConfirm, askReason } from "../../../services/confirmService";
import { formatCurrency, isMasked } from "../../../utils/formatters";
import { angkaKirim } from "../../../utils/isianTertutup";
import { CLAIM_PARTY_LABEL, CLAIM_STATUS_LABEL } from "./qc2Labels";

const BASIS = { harga_po: "Harga PO", nilai_buku: "Nilai buku" };
const MIN_RUJUKAN = 3;

export default function ReturnClaimModal({ open, claimId, currentUser, onClose, onChanged, onOpenReturn }) {
  const perms = currentUser?.permissions;
  const canPost = can(perms, "sales_return", "post");
  const canBuy = can(perms, "purchase_return", "create");
  const [k, setK] = useState(null);
  const [prices, setPrices] = useState({});
  const [ongkir, setOngkir] = useState("");
  const [mode, setMode] = useState("");
  const [reference, setReference] = useState("");
  const [warehouse, setWarehouse] = useState("");
  const [warehouses, setWarehouses] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const lock = useRef(false);
  const intent = useIntentKey("klaim");

  const terapkan = (doc) => {
    setK(doc);
    setPrices(Object.fromEntries((doc.lines || []).map((l) => [l.roll_id, l.unit_price ?? ""])));
    setOngkir(doc.ongkir_amount ?? "");
  };
  useEffect(() => {
    setErr(""); setK(null); setReference(""); setMode("");
    if (!open || !claimId) return;
    axios.get(`${API}/sales-returns-claims/${claimId}`).then((r) => terapkan(r.data)).catch((e) => setErr(apiErrorText(e)));
  }, [open, claimId]);
  const perluGudang = open && canPost;
  useEffect(() => {
    if (!perluGudang) return;
    axios.get(`${API}/warehouses`).then((r) => setWarehouses(Array.isArray(r.data) ? r.data : r.data?.items || []))
      .catch((e) => setErr(apiErrorText(e)));
  }, [perluGudang]);

  async function aksi(kind, body, pre) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setErr("");
    try {
      if (pre && !(await pre())) return;
      const res = await intent.send({ kind, claim: k.id, body }, (key) => moneyPost(`${API}/sales-returns-claims/${k.id}/${kind}`, body, key));
      terapkan(res.data); onChanged?.(res.data);
    } catch (e) { setErr(apiErrorText(e)); } finally { lock.current = false; setBusy(false); }
  }
  const periksa = () => aksi("check", { lines: (k.lines || []).map((l) => ({ roll_id: l.roll_id, unit_price: angkaKirim(prices[l.roll_id]) })),
    ...(ongkir !== "" ? { ongkir_amount: angkaKirim(ongkir) } : {}), note: "" });
  const modeAktif = (doc) => (doc?.party_type === "pemasok" && !!doc?.party_id && canBuy ? (mode || "retur_beli") : "manual");
  const teruskan = () => aksi("forward", { mode: modeAktif(k), reference: reference.trim(), warehouse_id: modeAktif(k) === "retur_beli" ? warehouse : "" },
    () => askConfirm({ title: modeAktif(k) === "retur_beli" ? `Buat retur beli untuk klaim ${k.number}?` : `Tandai klaim ${k.number} diteruskan manual?`,
      description: modeAktif(k) === "retur_beli" ? "Roll cacat dikembalikan ke pemasok lewat retur beli (nota debit)." : `Rujukan: ${reference.trim()}`, confirmLabel: "Teruskan" }));
  const batal = async () => {
    const alasan = await askReason({ title: `Batalkan klaim ${k.number}?`, danger: true, reasonLabel: "Alasan pembatalan", confirmLabel: "Batalkan klaim" });
    if (alasan !== null) aksi("cancel", { reason: alasan });
  };

  const money = k && k.total !== undefined;
  const open_ = k && ["draf", "diperiksa"].includes(k.status);
  const edit = open_ && canPost && money;
  const bisaBeli = k?.party_type === "pemasok" && !!k?.party_id && canBuy;
  const opsiMode = bisaBeli ? [{ value: "retur_beli", label: "Buat retur beli" }, { value: "manual", label: "Tandai diteruskan manual" }] : [{ value: "manual", label: "Tandai diteruskan manual" }];
  const effMode = bisaBeli ? (mode || "retur_beli") : "manual";
  const rujukanOk = effMode === "retur_beli" || reference.trim().length >= MIN_RUJUKAN;
  return (
    <FormModal open={open} onClose={onClose} size="lg" icon={ClipboardCheck} testId="krp-modal"
      title={k ? `Klaim ${k.number}` : "Klaim pemasok"}
      subtitle={k ? `${CLAIM_PARTY_LABEL[k.party_type] || ""}${k.party_name ? ` · ${k.party_name}` : ""} · retur ${k.return_number}` : ""}>
      {err && <p className="mb-2 rounded-md bg-[#FDECEA] px-3 py-2 text-[12px] text-[#A8221A]" role="alert" data-testid="krp-error">{err}</p>}
      {k && (
        <div className="space-y-3" data-testid="krp-detail">
          <div className="flex flex-wrap items-center gap-2 text-[12px]">
            <span className="status-pill pill-info" data-testid="krp-status">{CLAIM_STATUS_LABEL[k.status] || k.status}</span>
            {money && <span className="font-semibold" data-testid="krp-total">Total {formatCurrency(k.total)}</span>}
            {onOpenReturn && <button type="button" className="link-button" data-testid="krp-open-return" onClick={() => { onClose?.(); onOpenReturn(k.return_id, k.return_number); }}>Buka retur {k.return_number} →</button>}
          </div>
          <div className="table-wrap"><table className="data-table" data-testid="krp-lines">
            <thead><tr><th>Roll</th><th className="text-right">Qty</th>{money && <><th>Dasar harga</th><th className="text-right">Harga satuan</th><th className="text-right">Jumlah</th></>}</tr></thead>
            <tbody>{(k.lines || []).map((l) => (
              <tr key={l.roll_id} data-testid={`krp-line-${l.roll_no}`}>
                <td className="font-mono font-semibold">{l.roll_no}</td><td className="text-right tabular-nums">{l.qty} {l.unit}</td>
                {money && <><td>{BASIS[l.basis] || l.basis || "—"}</td>
                  <td className="text-right">{edit && !isMasked(l.unit_price) ? <input type="number" min="0" className="field w-28 text-right tabular-nums" data-testid={`krp-price-${l.roll_no}`} value={prices[l.roll_id] ?? ""} onChange={(e) => setPrices({ ...prices, [l.roll_id]: e.target.value })} /> : formatCurrency(l.unit_price)}</td>
                  <td className="text-right tabular-nums">{formatCurrency(l.amount)}</td></>}
              </tr>))}</tbody></table></div>
          {money && (<label className="block text-[11px] font-semibold text-[#6B6B73]">Ongkir ditagihkan (Rp)
            {edit && !isMasked(k.ongkir_amount) ? <input type="number" min="0" className="field mt-1 w-40 text-right tabular-nums" data-testid="krp-ongkir" value={ongkir} onChange={(e) => setOngkir(e.target.value)} />
              : <span className="ml-2 tabular-nums">{formatCurrency(k.ongkir_amount)}</span>}</label>)}
          {open_ && canPost && (
            <div className="space-y-2 border-t border-[#EFF0F2] pt-3" data-testid="krp-actions">
              <div className="flex flex-wrap gap-2">
                <button type="button" className="secondary-button" disabled={busy} data-testid="krp-check" onClick={periksa}>Periksa</button>
                <button type="button" className="secondary-button" disabled={busy} data-testid="krp-cancel" onClick={batal}>Batalkan klaim</button>
              </div>
              <div className="grid gap-2 sm:grid-cols-3" data-testid="krp-forward">
                <label className="block text-[10.5px] font-semibold uppercase tracking-wide text-[#6B6B73]">Teruskan
                  <KNSelect data-testid="krp-mode" searchable={false} className="field mt-1" value={effMode} onValueChange={(v) => setMode(v || "")} options={opsiMode} /></label>
                {effMode === "retur_beli"
                  ? <label className="block text-[10.5px] font-semibold uppercase tracking-wide text-[#6B6B73]">Gudang asal roll<KNSelect data-testid="krp-warehouse" className="field mt-1" value={warehouse} onValueChange={setWarehouse} placeholder="Pilih gudang" options={warehouses.map((w) => ({ value: w.id, label: [w.code, w.name].filter(Boolean).join(" · ") }))} /></label>
                  : <label className="block text-[10.5px] font-semibold uppercase tracking-wide text-[#6B6B73] sm:col-span-2">Rujukan (nomor surat ke pihak)<input className="field mt-1" data-testid="krp-reference" value={reference} onChange={(e) => setReference(e.target.value)} placeholder="min. 3 huruf" /></label>}
              </div>
              {!bisaBeli && <p className="text-[11px] text-muted" data-testid="krp-manual-only">{k.party_type === "pemasok" ? "Retur beli butuh pemasok yang diketahui dan izin retur beli — teruskan manual." : "Klaim ini belum punya jalur retur beli — pakai Tandai diteruskan manual dengan rujukan suratnya."}</p>}
              <button type="button" className="primary-button" data-testid="krp-forward-go" disabled={busy || k.status !== "diperiksa" || !rujukanOk} title={k.status !== "diperiksa" ? "Periksa klaim dulu sebelum diteruskan." : ""} onClick={teruskan}>
                {effMode === "retur_beli" ? "Buat retur beli" : "Tandai diteruskan manual"}</button>
            </div>
          )}
          {k.forwarded && Object.keys(k.forwarded).length > 0 && <p className="text-[11.5px] text-muted" data-testid="krp-forwarded">Diteruskan{k.forwarded.reference ? `: ${k.forwarded.reference}` : ""}{k.forwarded.purchase_return_number ? ` · retur beli ${k.forwarded.purchase_return_number}` : ""}</p>}
        </div>
      )}
    </FormModal>
  );
}
